#!/usr/bin/env bash
# Založí testovací tenant EUDIPLO, restartuje gateway a uloží zálohu na cílový server.
# Tajné hodnoty, tokeny, Client Secret ani MASTER_SECRET nevypisuje.
set +x
set -euo pipefail

fail() {
  printf '%s\n' "$1" >&2
  exit 1
}

namespace=${NAMESPACE:-edw-sbx}
api_host=${API_HOST:-eudiplo-api.sandbox.walletmap.eu}
web_host=${WEB_HOST:-eudiplo.sandbox.walletmap.eu}
tenant_id=${TENANT_ID:-sandbox}
tenant_name=${TENANT_NAME:-Sandbox}
tenant_secret_name=${TENANT_SECRET_NAME:-eudiplo-sandbox-tenant}

command -v kubectl >/dev/null || fail 'Chybí kubectl.'
command -v curl >/dev/null || fail 'Chybí curl.'
command -v python3 >/dev/null || fail 'Chybí python3.'
command -v ssh >/dev/null || fail 'Chybí ssh.'
command -v scp >/dev/null || fail 'Chybí scp.'

for name in TARGET_SERVER_HOST TARGET_SERVER_USER TARGET_SERVER_SSH_KEY; do
  [[ -n ${!name:-} ]] || fail "Chybí $name. Hodnota se nevypisuje."
done
[[ $TARGET_SERVER_USER =~ ^[A-Za-z_][A-Za-z0-9_-]*$ ]] || fail 'TARGET_SERVER_USER má neplatný tvar. Hodnota se nevypisuje.'

workdir=$(mktemp -d)
cleanup() {
  rm -rf "$workdir"
}
trap cleanup EXIT
umask 077

ssh_key_path=$workdir/target_ssh_key
printf '%s\n' "$TARGET_SERVER_SSH_KEY" >"$ssh_key_path"
chmod 600 "$ssh_key_path"
ssh_opts=(-i "$ssh_key_path" -o BatchMode=yes -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new -o ConnectTimeout=15)

http_code() {
  local url=$1
  curl --silent --show-error --output /dev/null --write-out '%{http_code}' --max-time 30 "$url"
}

expect_code() {
  local url=$1
  local expected=$2
  local label=$3
  local attempt code
  for attempt in 1 2 3 4 5 6 7 8 9 10; do
    code=$(http_code "$url" || true)
    if [[ $code == "$expected" ]]; then
      printf '%s: HTTP %s.\n' "$label" "$code"
      return 0
    fi
    sleep 6
  done
  fail "$label: očekáván HTTP $expected, naposledy ${code:-bez odpovědi}."
}

verify_public() {
  expect_code "https://${web_host}/" 200 "UI https://${web_host}/"
  expect_code "https://${api_host}/health" 200 "API /health"
  expect_code "https://${api_host}/api/docs" 200 "API /api/docs"
  expect_code "https://${api_host}/docs" 200 "API /docs"
  expect_code "https://${api_host}/api/tenant" 401 "Anonymní GET /api/tenant"
}

root_token() {
  local client_id client_secret
  client_id=$(kubectl -n "$namespace" get secret eudiplo-env -o jsonpath='{.data.AUTH_CLIENT_ID}' | base64 -d)
  client_secret=$(kubectl -n "$namespace" get secret eudiplo-env -o jsonpath='{.data.AUTH_CLIENT_SECRET}' | base64 -d)
  [[ -n $client_id && -n $client_secret ]] || fail 'Secret eudiplo-env nemá AUTH_CLIENT_ID nebo AUTH_CLIENT_SECRET. Hodnoty se nevypisují.'
  API_HOST="$api_host" AUTH_CLIENT_ID="$client_id" AUTH_CLIENT_SECRET="$client_secret" python3 - <<'PY'
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

api_host = os.environ["API_HOST"]
body = urllib.parse.urlencode(
    {
        "grant_type": "client_credentials",
        "client_id": os.environ["AUTH_CLIENT_ID"],
        "client_secret": os.environ["AUTH_CLIENT_SECRET"],
    }
).encode()
req = urllib.request.Request(f"https://{api_host}/api/oauth2/token", data=body, method="POST")
try:
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.load(resp)
except Exception:
    print("Root klient se nepřihlásil. Token se nevypisuje.", file=sys.stderr)
    sys.exit(1)
token = payload.get("access_token") or ""
if not token:
    print("Root klient se nepřihlásil. Token se nevypisuje.", file=sys.stderr)
    sys.exit(1)
print(token)
PY
}

ensure_tenant() {
  local token=$1
  local existing
  existing=$(
    API_HOST="$api_host" ROOT_TOKEN="$token" TENANT_ID="$tenant_id" python3 - <<'PY'
import json
import os
import sys
import urllib.error
import urllib.request

req = urllib.request.Request(
    f"https://{os.environ['API_HOST']}/api/tenant",
    headers={"Authorization": f"Bearer {os.environ['ROOT_TOKEN']}"},
)
try:
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.load(resp)
except urllib.error.HTTPError as exc:
    print(f"GET /api/tenant vrátil HTTP {exc.code}.", file=sys.stderr)
    sys.exit(1)
ids = []
if isinstance(payload, list):
    ids = [item.get("id") for item in payload if isinstance(item, dict)]
elif isinstance(payload, dict):
    items = payload.get("items") or payload.get("tenants") or []
    ids = [item.get("id") for item in items if isinstance(item, dict)]
print("yes" if os.environ["TENANT_ID"] in ids else "no")
PY
  )
  if [[ $existing == yes ]]; then
    printf 'Testovací tenant %s už existuje.\n' "$tenant_id"
    if kubectl -n "$namespace" get secret "$tenant_secret_name" >/dev/null 2>&1; then
      printf 'Secret %s s klientem tenantu už existuje. Hodnoty se nevypisují.\n' "$tenant_secret_name"
    else
      printf 'Tenant existuje, ale Secret %s chybí. Client Secret se znovu nevydává a nevypisuje.\n' "$tenant_secret_name"
    fi
    return 0
  fi

  if kubectl -n "$namespace" get secret "$tenant_secret_name" >/dev/null 2>&1; then
    fail "Secret $tenant_secret_name už existuje, ale tenant $tenant_id ne. Hodnoty se nevypisují."
  fi

  API_HOST="$api_host" ROOT_TOKEN="$token" TENANT_ID="$tenant_id" TENANT_NAME="$tenant_name" \
    NAMESPACE="$namespace" TENANT_SECRET_NAME="$tenant_secret_name" python3 - <<'PY'
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request

body = json.dumps(
    {
        "id": os.environ["TENANT_ID"],
        "name": os.environ["TENANT_NAME"],
        "roles": ["tenant:admin"],
    }
).encode()
req = urllib.request.Request(
    f"https://{os.environ['API_HOST']}/api/tenant",
    data=body,
    method="POST",
    headers={
        "Authorization": f"Bearer {os.environ['ROOT_TOKEN']}",
        "Content-Type": "application/json",
    },
)
try:
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.load(resp)
except urllib.error.HTTPError as exc:
    print(f"POST /api/tenant vrátil HTTP {exc.code}. Secret se nevypisuje.", file=sys.stderr)
    sys.exit(1)

client = payload.get("client") if isinstance(payload, dict) else None
secret = ""
client_id = ""
if isinstance(client, dict):
    secret = client.get("clientSecret") or client.get("secret") or ""
    client_id = client.get("clientId") or client.get("id") or ""
if not secret:
    print("Tenant vznikl, ale odpověď neobsahuje Client Secret. Hodnota se nevypisuje.", file=sys.stderr)
    sys.exit(1)
if not client_id:
    client_id = f"{os.environ['TENANT_ID']}-admin"

subprocess.run(
    [
        "kubectl",
        "-n",
        os.environ["NAMESPACE"],
        "create",
        "secret",
        "generic",
        os.environ["TENANT_SECRET_NAME"],
        f"--from-literal=CLIENT_ID={client_id}",
        f"--from-literal=CLIENT_SECRET={secret}",
        f"--from-literal=TENANT_ID={os.environ['TENANT_ID']}",
    ],
    check=True,
    stdout=subprocess.DEVNULL,
)
print(f"Testovací tenant {os.environ['TENANT_ID']} a klient {client_id} jsou založené. Secret je v Kubernetes Secretu; hodnota se nevypisuje.")
PY
}

tenant_present() {
  local token=$1
  API_HOST="$api_host" ROOT_TOKEN="$token" TENANT_ID="$tenant_id" python3 - <<'PY'
import json
import os
import sys
import urllib.request

req = urllib.request.Request(
    f"https://{os.environ['API_HOST']}/api/tenant",
    headers={"Authorization": f"Bearer {os.environ['ROOT_TOKEN']}"},
)
with urllib.request.urlopen(req, timeout=30) as resp:
    payload = json.load(resp)
ids = []
if isinstance(payload, list):
    ids = [item.get("id") for item in payload if isinstance(item, dict)]
elif isinstance(payload, dict):
    items = payload.get("items") or payload.get("tenants") or []
    ids = [item.get("id") for item in items if isinstance(item, dict)]
if os.environ["TENANT_ID"] not in ids:
    print(f"Tenant {os.environ['TENANT_ID']} po restartu chybí.", file=sys.stderr)
    sys.exit(1)
print(f"Tenant {os.environ['TENANT_ID']} je po kontrole dostupný.")
PY
}

backup_instance() {
  local stamp backup_root remote_dir pod members
  stamp=$(date -u +%Y%m%dT%H%M%SZ)
  backup_root='wallet-sandbox/backups/eudiplo'
  remote_dir="${backup_root}/${stamp}"
  pod=$(kubectl -n "$namespace" get pod -l app.kubernetes.io/name=eudiplo-api -o jsonpath='{.items[0].metadata.name}')
  [[ -n $pod ]] || fail 'Pod gateway EUDIPLO není dostupný.'

  mkdir -p "$workdir/backup"
  # EUDIPLO vytvoří /app/data/uploads až při prvním nahrání. service.db musí být vždy.
  members=(service.db)
  if kubectl -n "$namespace" exec "$pod" -c api -- tar -C /app/data -cf /dev/null uploads >/dev/null 2>&1; then
    members+=(uploads)
    printf 'Adresář uploads na PVC existuje a půjde do zálohy.\n'
  else
    printf 'Adresář uploads na PVC zatím není; záloha obsahuje SQLite.\n'
  fi
  kubectl -n "$namespace" exec "$pod" -c api -- tar -C /app/data -cf - "${members[@]}" >"$workdir/backup/eudiplo-data.tar"
  kubectl -n "$namespace" get secret eudiplo-env -o jsonpath='{.data.MASTER_SECRET}' | base64 -d >"$workdir/backup/MASTER_SECRET"
  [[ -s $workdir/backup/eudiplo-data.tar ]] || fail 'Záloha SQLite a uploads je prázdná.'
  tar -tf "$workdir/backup/eudiplo-data.tar" | grep -qx 'service.db' || fail 'V záloze chybí service.db.'
  [[ -s $workdir/backup/MASTER_SECRET ]] || fail 'MASTER_SECRET v záloze chybí. Hodnota se nevypisuje.'
  chmod 600 "$workdir/backup/MASTER_SECRET" "$workdir/backup/eudiplo-data.tar"

  ssh "${ssh_opts[@]}" -- "${TARGET_SERVER_USER}@${TARGET_SERVER_HOST}" \
    "mkdir -p \"\$HOME/${remote_dir}\" && chmod 700 \"\$HOME/wallet-sandbox\" \"\$HOME/wallet-sandbox/backups\" \"\$HOME/${backup_root}\" \"\$HOME/${remote_dir}\""
  scp "${ssh_opts[@]}" -- "$workdir/backup/eudiplo-data.tar" "$workdir/backup/MASTER_SECRET" \
    "${TARGET_SERVER_USER}@${TARGET_SERVER_HOST}:wallet-sandbox/backups/eudiplo/${stamp}/"
  ssh "${ssh_opts[@]}" -- "${TARGET_SERVER_USER}@${TARGET_SERVER_HOST}" \
    "chmod 600 \"\$HOME/${remote_dir}/MASTER_SECRET\" \"\$HOME/${remote_dir}/eudiplo-data.tar\" && test -s \"\$HOME/${remote_dir}/eudiplo-data.tar\" && test -s \"\$HOME/${remote_dir}/MASTER_SECRET\""
  printf 'Záloha je v $HOME/%s na cílovém serveru. Tajné hodnoty se nevypsaly.\n' "$remote_dir"
}

verify_public
token=$(root_token)
printf 'Root klient se přihlásil.\n'
ensure_tenant "$token"
tenant_present "$token"

printf 'Restartuji gateway a znovu ověřím HTTPS, přihlášení a tenant.\n'
kubectl -n "$namespace" rollout restart deployment/eudiplo-api
kubectl -n "$namespace" rollout status deployment/eudiplo-api --timeout=5m
verify_public
token=$(root_token)
tenant_present "$token"

backup_instance
printf 'Akceptace EUDIPLO doběhla. Tajné hodnoty se nevypsaly.\n'
