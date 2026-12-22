#!/usr/bin/env bash
# Po Helm instalaci EUDIPLO počká na PVC, rollout a certifikáty a ověří veřejné HTTPS.
# Tajné hodnoty, tokeny ani obsah Secretů nevypisuje.
set +x
set -euo pipefail

fail() {
  printf '%s\n' "$1" >&2
  exit 1
}

namespace=${NAMESPACE:-edw-sbx}
api_host=${API_HOST:-eudiplo-api.sandbox.walletmap.eu}
web_host=${WEB_HOST:-eudiplo.sandbox.walletmap.eu}
api_tls_secret=${API_TLS_SECRET:-eudiplo-api-tls}
web_tls_secret=${WEB_TLS_SECRET:-eudiplo-web-tls}

command -v kubectl >/dev/null || fail 'Chybí kubectl.'
command -v curl >/dev/null || fail 'Chybí curl.'
command -v python3 >/dev/null || fail 'Chybí python3.'

resolve_a() {
  local host=$1
  getent ahostsv4 "$host" | awk '{print $1}' | sort -u
}

printf 'Čekám na PVC eudiplo-data, rollout a certifikáty v namespace %s.\n' "$namespace"
kubectl -n "$namespace" wait --for=jsonpath='{.status.phase}'=Bound pvc/eudiplo-data --timeout=5m
kubectl -n "$namespace" rollout status deployment/eudiplo-api --timeout=5m
kubectl -n "$namespace" rollout status deployment/eudiplo-web --timeout=5m
kubectl -n "$namespace" wait --for=condition=Ready "certificate/${api_tls_secret}" --timeout=10m
kubectl -n "$namespace" wait --for=condition=Ready "certificate/${web_tls_secret}" --timeout=10m
printf 'PVC je Bound, oba Deploymenty jsou dostupné a certifikáty pro jednotlivé hosty jsou Ready.\n'

printf 'Čekám na adresu Ingress eudiplo.\n'
ingress_ips=
for attempt in $(seq 1 50); do
  ingress_ips=$(kubectl -n "$namespace" get ingress eudiplo -o jsonpath='{range .status.loadBalancer.ingress[*]}{.ip}{"\n"}{.hostname}{"\n"}{end}' | awk 'NF' | sort -u)
  [[ -n $ingress_ips ]] && break
  sleep 6
done
resolved_ingress_ips=()
if [[ -n $ingress_ips ]]; then
  printf 'Ingress eudiplo má adresu.\n'
  while IFS= read -r item; do
    if [[ $item =~ ^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$ ]]; then
      resolved_ingress_ips+=("$item")
    else
      while IFS= read -r ip; do
        [[ -n $ip ]] && resolved_ingress_ips+=("$ip")
      done < <(resolve_a "$item")
    fi
  done <<<"$ingress_ips"
  [[ ${#resolved_ingress_ips[@]} -gt 0 ]] || fail 'Adresu Ingress eudiplo nelze přeložit.'
else
  printf 'Ingress eudiplo nemá adresu ve status.loadBalancer. DNS se ověří překladem veřejných hostů.\n'
fi

check_host_points_to_ingress() {
  local host=$1
  local host_ips
  host_ips=$(resolve_a "$host")
  [[ -n $host_ips ]] || fail "DNS jméno $host se nepřekládá."
  if [[ ${#resolved_ingress_ips[@]} -eq 0 ]]; then
    printf 'DNS %s se překládá.\n' "$host"
    return 0
  fi
  local host_ip ingress_ip
  local matched=false
  while IFS= read -r host_ip; do
    for ingress_ip in "${resolved_ingress_ips[@]}"; do
      if [[ $host_ip == "$ingress_ip" ]]; then
        matched=true
        break 2
      fi
    done
  done <<<"$host_ips"
  $matched || fail "DNS jméno $host nesměřuje na Ingress clusteru."
  printf 'DNS %s směřuje na Ingress clusteru.\n' "$host"
}

check_host_points_to_ingress "$web_host"
check_host_points_to_ingress "$api_host"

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

login_root() {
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
client_id = os.environ["AUTH_CLIENT_ID"]
client_secret = os.environ["AUTH_CLIENT_SECRET"]
token_url = f"https://{api_host}/api/oauth2/token"
body = urllib.parse.urlencode(
    {
        "grant_type": "client_credentials",
        "client_id": client_id,
        "client_secret": client_secret,
    }
).encode()
req = urllib.request.Request(token_url, data=body, method="POST")
try:
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.load(resp)
except urllib.error.HTTPError as exc:
    print(f"Root klient se nepřihlásil: HTTP {exc.code}. Token se nevypisuje.", file=sys.stderr)
    sys.exit(1)
except Exception:
    print("Root klient se nepřihlásil. Token se nevypisuje.", file=sys.stderr)
    sys.exit(1)

token = payload.get("access_token") or ""
if not token:
    print("Root klient se nepřihlásil. Token se nevypisuje.", file=sys.stderr)
    sys.exit(1)

tenant_req = urllib.request.Request(
    f"https://{api_host}/api/tenant",
    headers={"Authorization": f"Bearer {token}"},
)
try:
    with urllib.request.urlopen(tenant_req, timeout=30) as resp:
        code = resp.getcode()
except urllib.error.HTTPError as exc:
    print(f"Autorizovaný GET /api/tenant vrátil HTTP {exc.code}.", file=sys.stderr)
    sys.exit(1)

if code != 200:
    print(f"Autorizovaný GET /api/tenant vrátil HTTP {code}.", file=sys.stderr)
    sys.exit(1)
print("Root klient se přihlásil a autorizovaný GET /api/tenant uspěl.")
PY
  client_id=
  client_secret=
}

verify_public
login_root

printf 'Restartuji gateway a znovu ověřím dostupnost a přihlášení.\n'
kubectl -n "$namespace" rollout restart deployment/eudiplo-api
kubectl -n "$namespace" rollout status deployment/eudiplo-api --timeout=5m
verify_public
login_root

printf 'Ověření EUDIPLO doběhlo. Tajné hodnoty se nevypsaly.\n'
