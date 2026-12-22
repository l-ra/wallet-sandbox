#!/usr/bin/env bash
# Ověří dosažitelnost a oprávnění přístupů ze secretů. Hodnoty nevypisuje.
# Nic nenasazuje. Dočasný kontrolní pod a Secret po sobě uklidí.
set +x
set -euo pipefail

fail() {
  printf '%s\n' "$1" >&2
  exit 1
}

need() {
  local name=$1
  if [[ -z ${!name:-} ]]; then
    missing+=("$name")
  fi
}

missing=()
required=(
  KUBECONFIG_CONTENT
  TARGET_SERVER_HOST
  TARGET_SERVER_USER
  TARGET_SERVER_SSH_KEY
  EUDIPLO_MASTER_SECRET
  EUDIPLO_AUTH_CLIENT_ID
  EUDIPLO_AUTH_CLIENT_SECRET
  POSTGRES_HOST
  POSTGRES_PORT
  POSTGRES_BOOTSTRAP_USER
  POSTGRES_BOOTSTRAP_PASSWORD
  MARIADB_HOST
  MARIADB_PORT
  MARIADB_BOOTSTRAP_USER
  MARIADB_BOOTSTRAP_PASSWORD
)
for name in "${required[@]}"; do
  need "$name"
done
if ((${#missing[@]})); then
  printf 'Chybí povinné GitHub secrets:\n' >&2
  printf '  %s\n' "${missing[@]}" >&2
  printf 'Kontrola přístupů se nespouští a hodnoty se nevypisují.\n' >&2
  exit 1
fi

if [[ ! $POSTGRES_PORT =~ ^[0-9]+$ || ! $MARIADB_PORT =~ ^[0-9]+$ ]]; then
  fail 'Port databáze není číslo. Hodnota se nevypisuje.'
fi
if [[ ! $POSTGRES_BOOTSTRAP_USER =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]]; then
  fail 'POSTGRES_BOOTSTRAP_USER má neplatný tvar. Hodnota se nevypisuje.'
fi
if [[ ! $MARIADB_BOOTSTRAP_USER =~ ^[A-Za-z0-9_]+$ ]]; then
  fail 'MARIADB_BOOTSTRAP_USER má neplatný tvar. Hodnota se nevypisuje.'
fi
if [[ ! $TARGET_SERVER_USER =~ ^[A-Za-z_][A-Za-z0-9_-]*$ ]]; then
  fail 'TARGET_SERVER_USER má neplatný tvar. Hodnota se nevypisuje.'
fi

workdir=$(mktemp -d)
cleanup() {
  if [[ ${kube_ready:-} == true ]]; then
    kubectl -n edw-sbx delete pod,secret -l app.kubernetes.io/name=wallet-sandbox-access-check --ignore-not-found --wait=false >/dev/null 2>&1 || true
  fi
  rm -rf "$workdir"
}
trap cleanup EXIT

umask 077
kubeconfig_path=$workdir/kubeconfig
printf '%s\n' "$KUBECONFIG_CONTENT" >"$kubeconfig_path"
export KUBECONFIG=$kubeconfig_path
ssh_key_path=$workdir/target_ssh_key
printf '%s\n' "$TARGET_SERVER_SSH_KEY" >"$ssh_key_path"
chmod 600 "$ssh_key_path"

command -v kubectl >/dev/null || fail 'Chybí kubectl.'
command -v ssh >/dev/null || fail 'Chybí ssh.'
kube_ready=true

if ! kubectl get --raw=/readyz >/dev/null 2>"$workdir/kube.err"; then
  fail 'Kubernetes API není dosažitelné s dodaným KUBECONFIG.'
fi
printf 'Kubernetes API je dosažitelné.\n'

if ! kubectl auth can-i create namespaces | grep -qx yes; then
  fail 'KUBECONFIG nemá oprávnění create namespaces.'
fi
if kubectl get namespace edw-sbx >/dev/null 2>&1; then
  printf 'Namespace edw-sbx existuje.\n'
else
  printf 'Namespace edw-sbx zatím není; kontrola oprávnění použije auth can-i.\n'
fi

need_can_i() {
  local verb=$1 resource=$2
  if ! kubectl auth can-i "$verb" "$resource" -n edw-sbx | grep -qx yes; then
    fail "KUBECONFIG nemá oprávnění $verb $resource v namespace edw-sbx."
  fi
}
need_can_i create secrets
need_can_i get secrets
need_can_i create pods
need_can_i get pods
need_can_i create deployments.apps
need_can_i create services
need_can_i create persistentvolumeclaims
need_can_i create ingresses.networking.k8s.io
if ! kubectl auth can-i get ingressclasses | grep -qx yes; then
  fail 'KUBECONFIG nemá oprávnění get ingressclasses.'
fi
if ! kubectl get ingressclass nginx >/dev/null 2>&1; then
  fail 'IngressClass nginx není dostupná.'
fi
if ! kubectl get clusterissuer letsencrypt-issuer >/dev/null 2>&1; then
  fail 'ClusterIssuer letsencrypt-issuer není dostupný.'
fi
printf 'Oprávnění Kubernetes pro namespace edw-sbx a Ingress/TLS předpoklady jsou v pořádku.\n'

ssh_opts=(-i "$ssh_key_path" -o BatchMode=yes -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new -o ConnectTimeout=15)
if ! ssh "${ssh_opts[@]}" -- "${TARGET_SERVER_USER}@${TARGET_SERVER_HOST}" true >/dev/null 2>"$workdir/ssh.err"; then
  fail 'Cílový server není dosažitelný přes SSH s dodaným klíčem, nebo účet nemá přístup.'
fi
printf 'SSH na cílový server uspělo.\n'

if ! kubectl get namespace edw-sbx >/dev/null 2>&1; then
  kubectl create namespace edw-sbx >/dev/null
  printf 'Pro kontrolu z clusteru byl vytvořen namespace edw-sbx.\n'
fi

secret_file=$workdir/db.env
{
  printf 'POSTGRES_HOST=%s\n' "$POSTGRES_HOST"
  printf 'POSTGRES_PORT=%s\n' "$POSTGRES_PORT"
  printf 'POSTGRES_BOOTSTRAP_USER=%s\n' "$POSTGRES_BOOTSTRAP_USER"
  printf 'POSTGRES_BOOTSTRAP_PASSWORD=%s\n' "$POSTGRES_BOOTSTRAP_PASSWORD"
  printf 'MARIADB_HOST=%s\n' "$MARIADB_HOST"
  printf 'MARIADB_PORT=%s\n' "$MARIADB_PORT"
  printf 'MARIADB_BOOTSTRAP_USER=%s\n' "$MARIADB_BOOTSTRAP_USER"
  printf 'MARIADB_BOOTSTRAP_PASSWORD=%s\n' "$MARIADB_BOOTSTRAP_PASSWORD"
} >"$secret_file"
kubectl -n edw-sbx delete secret wallet-sandbox-access-check --ignore-not-found >/dev/null
kubectl -n edw-sbx create secret generic wallet-sandbox-access-check --from-env-file="$secret_file" >/dev/null
kubectl -n edw-sbx label secret wallet-sandbox-access-check app.kubernetes.io/name=wallet-sandbox-access-check --overwrite >/dev/null

run_check_pod() {
  local name=$1 image=$2 script=$3
  kubectl -n edw-sbx delete pod "$name" --ignore-not-found --wait=true >/dev/null
  kubectl -n edw-sbx run "$name" --restart=Never --image="$image" \
    --labels=app.kubernetes.io/name=wallet-sandbox-access-check \
    --overrides="$(python3 - "$name" "$image" "$script" <<'PY'
import json, sys
name, image, script = sys.argv[1], sys.argv[2], sys.argv[3]
print(json.dumps({
  "apiVersion": "v1",
  "spec": {
    "restartPolicy": "Never",
    "containers": [{
      "name": name,
      "image": image,
      "command": ["sh", "-c", script],
      "envFrom": [{"secretRef": {"name": "wallet-sandbox-access-check"}}],
    }],
  },
}))
PY
)" >/dev/null
  local phase=""
  for _ in $(seq 1 60); do
    phase=$(kubectl -n edw-sbx get pod "$name" -o jsonpath='{.status.phase}' 2>/dev/null || true)
    if [[ $phase == Succeeded || $phase == Failed ]]; then
      break
    fi
    sleep 2
  done
  local logs reason exit_code
  logs=$(kubectl -n edw-sbx logs "$name" 2>/dev/null || true)
  reason=$(kubectl -n edw-sbx get pod "$name" -o jsonpath='{.status.containerStatuses[0].state.terminated.reason}{.status.containerStatuses[0].state.waiting.reason}' 2>/dev/null || true)
  exit_code=$(kubectl -n edw-sbx get pod "$name" -o jsonpath='{.status.containerStatuses[0].state.terminated.exitCode}' 2>/dev/null || true)
  kubectl -n edw-sbx delete pod "$name" --ignore-not-found --wait=false >/dev/null
  if [[ $phase != Succeeded ]]; then
    printf '%s\n' "$logs" | grep -E '^(OK|FAIL):' || true
    if ! printf '%s\n' "$logs" | grep -q '^FAIL:'; then
      printf 'Kontrolní pod %s: fáze %s, důvod %s, exit %s. Výstup klienta se nevypisuje.\n' \
        "$name" "${phase:-neznámá}" "${reason:-neznámý}" "${exit_code:-neznámý}" >&2
    fi
    fail "Kontrolní pod $name neskončil úspěchem."
  fi
  printf '%s\n' "$logs" | grep -E '^(OK|FAIL):' || true
  if printf '%s\n' "$logs" | grep -q '^FAIL:'; then
    fail "Kontrola v podu $name našla chybějící oprávnění."
  fi
}

postgres_script='
set -eu
export PGPASSWORD="$POSTGRES_BOOTSTRAP_PASSWORD"
if ! out=$(psql -X -w -h "$POSTGRES_HOST" -p "$POSTGRES_PORT" -U "$POSTGRES_BOOTSTRAP_USER" -d postgres -Atqc "SELECT rolcanlogin::int||rolcreatedb::int||rolcreaterole::int||rolsuper::int||rolreplication::int||rolbypassrls::int FROM pg_roles WHERE rolname = current_user" 2>/dev/null); then
  echo "FAIL: PostgreSQL bootstrap účet se nepřihlásil nebo databáze není dosažitelná."
  exit 1
fi
if [ "$out" != "111000" ]; then
  echo "FAIL: PostgreSQL bootstrap účet nemá LOGIN CREATEDB CREATEROLE bez SUPERUSER REPLICATION BYPASSRLS."
  exit 1
fi
echo "OK: PostgreSQL bootstrap účet je dosažitelný a má požadovaná privilegia."
'

mariadb_script='
set -eu
export MYSQL_PWD="$MARIADB_BOOTSTRAP_PASSWORD"
if ! grants=$(mariadb --protocol=TCP --host="$MARIADB_HOST" --port="$MARIADB_PORT" --user="$MARIADB_BOOTSTRAP_USER" --batch --skip-column-names -e "SHOW GRANTS FOR CURRENT_USER()" 2>/dev/null); then
  echo "FAIL: MariaDB bootstrap účet se nepřihlásil nebo databáze není dosažitelná."
  exit 1
fi
printf "%s\n" "$grants" | grep -q "CREATE USER" || { echo "FAIL: MariaDB bootstrap účet nemá CREATE USER."; exit 1; }
printf "%s\n" "$grants" | grep -q "GRANT OPTION" || { echo "FAIL: MariaDB bootstrap účet nemá GRANT OPTION."; exit 1; }
printf "%s\n" "$grants" | grep -Eq "CREATE.*wallet" || { echo "FAIL: MariaDB bootstrap účet nemá CREATE pro sandboxové databáze."; exit 1; }
if printf "%s\n" "$grants" | grep -q "SUPER"; then
  echo "FAIL: MariaDB bootstrap účet má SUPER, které bootstrap nepotřebuje."
  exit 1
fi
echo "OK: MariaDB bootstrap účet je dosažitelný a má požadovaná privilegia."
'

run_check_pod access-check-postgres postgres:16 "$postgres_script"
run_check_pod access-check-mariadb mariadb:11 "$mariadb_script"

printf 'Kontrola přístupů doběhla. Tajné hodnoty se nevypisují. Služby se nenasazují.\n'
