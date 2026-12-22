#!/usr/bin/env bash
# Ověří dosažitelnost a oprávnění přístupů ze secretů. Hodnoty nevypisuje.
# Databázové účty ověří přes kubectl exec v podu pojmenovaného StatefulSetu.
# Nic nenasazuje.
set +x
set -euo pipefail

fail() {
  printf '%s\n' "$1" >&2
  exit 1
}

# Na pull requestu cíl ještě nemusí mít nový grant. Nesoulad se vypíše a běh neselže.
# Na main a při ručním spuštění stejný nesoulad kontrolu ukončí.
mariadb_grant_pending=0
mariadb_grant_issue() {
  local text=$1
  if [[ ${GITHUB_EVENT_NAME:-} == pull_request ]]; then
    printf 'WARN: %s\n' "$text"
    mariadb_grant_pending=1
  else
    fail "FAIL: $text"
  fi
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
  POSTGRES_NAMESPACE
  POSTGRES_STATEFULSET
  POSTGRES_CONTAINER
  MARIADB_NAMESPACE
  MARIADB_STATEFULSET
  MARIADB_CONTAINER
)
for name in "${required[@]}"; do
  need "$name"
done
if ((${#missing[@]})); then
  printf 'Chybí povinné GitHub secrets nebo variables:\n' >&2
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
need_can_i get ingresses.networking.k8s.io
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

if command -v helm >/dev/null; then
  if helm status default --namespace edw-sbx >/dev/null 2>&1; then
    helm status default --namespace edw-sbx | awk '/^NAME:|^LAST DEPLOYED:|^NAMESPACE:|^STATUS:|^REVISION:/'
  else
    printf 'Helm release default v namespace edw-sbx zatím není.\n'
  fi
else
  printf 'Helm není k dispozici; stav release default se neověřil.\n'
fi

if kubectl -n edw-sbx get ingress eudiplo >/dev/null 2>&1; then
  ingress_addr=$(kubectl -n edw-sbx get ingress eudiplo -o jsonpath='{range .status.loadBalancer.ingress[*]}{.ip}{" "}{.hostname}{" "}{end}' | awk '{$1=$1; print}')
  if [[ -n $ingress_addr ]]; then
    printf 'Ingress eudiplo má adresu: %s\n' "$ingress_addr"
  else
    printf 'Ingress eudiplo zatím nemá adresu ve status.loadBalancer.\n'
  fi
else
  printf 'Ingress eudiplo v namespace edw-sbx zatím není.\n'
fi

ssh_opts=(-i "$ssh_key_path" -o BatchMode=yes -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new -o ConnectTimeout=15)
if ! ssh "${ssh_opts[@]}" -- "${TARGET_SERVER_USER}@${TARGET_SERVER_HOST}" true >/dev/null 2>"$workdir/ssh.err"; then
  fail 'Cílový server není dosažitelný přes SSH s dodaným klíčem, nebo účet nemá přístup.'
fi
printf 'SSH na cílový server uspělo.\n'

script_dir=$(cd -- "$(dirname -- "$0")" && pwd)
resolver="$script_dir/resolve-statefulset-pod.py"

resolve_db_pod() {
  local namespace=$1 statefulset=$2
  python3 "$resolver" --kubeconfig "$kubeconfig_path" --namespace "$namespace" --statefulset "$statefulset"
}

run_db_exec() {
  local engine=$1 namespace=$2 statefulset=$3 container=$4
  local pod out
  if ! pod=$(resolve_db_pod "$namespace" "$statefulset"); then
    fail "Pod StatefulSetu pro $engine není dostupný."
  fi
  printf '%s: StatefulSet %s/%s, pod %s.\n' "$engine" "$namespace" "$statefulset" "$pod"
  if ! kubectl -n "$namespace" auth can-i create pods/exec | grep -qx yes; then
    fail "KUBECONFIG nemá oprávnění exec v namespace databáze $engine."
  fi
  if [[ $engine == POSTGRES ]]; then
    if ! out=$(printf '%s\n' "$POSTGRES_BOOTSTRAP_PASSWORD" | kubectl -n "$namespace" exec -i "$pod" -c "$container" -- \
      sh -c 'set +x; IFS= read -r PGPASSWORD; export PGPASSWORD; exec psql -X -w -h 127.0.0.1 -U "$1" -d postgres -Atqc "SELECT concat(rolcanlogin::int, rolcreatedb::int, rolcreaterole::int, rolsuper::int, rolreplication::int, rolbypassrls::int) FROM pg_roles WHERE rolname = current_user"' \
      sh "$POSTGRES_BOOTSTRAP_USER" 2>/dev/null); then
      fail 'FAIL: PostgreSQL bootstrap účet se nepřihlásil v podu StatefulSetu.'
    fi
    if [[ $out != 111000 ]]; then
      fail 'FAIL: PostgreSQL bootstrap účet nemá LOGIN CREATEDB CREATEROLE bez SUPERUSER REPLICATION BYPASSRLS.'
    fi
    printf 'OK: PostgreSQL bootstrap účet je v podu StatefulSetu a má požadovaná privilegia.\n'
  else
    if ! out=$(printf '%s\n' "$MARIADB_BOOTSTRAP_PASSWORD" | kubectl -n "$namespace" exec -i "$pod" -c "$container" -- \
      sh -c 'set +x; IFS= read -r MYSQL_PWD; export MYSQL_PWD; exec mariadb --protocol=TCP --host=127.0.0.1 --user="$1" --batch --skip-column-names -e "SELECT CURRENT_USER(); SHOW GRANTS FOR CURRENT_USER()"' \
      sh "$MARIADB_BOOTSTRAP_USER" 2>/dev/null); then
      fail 'FAIL: MariaDB bootstrap účet se nepřihlásil v podu StatefulSetu.'
    fi
    printf '%s\n' "$out" | grep -Eq "^'?wallet_sandbox_deploy'?@'?%'?$" || fail 'FAIL: MariaDB bootstrap účet nemá hostitele %.'
    printf '%s\n' "$out" | grep -q "CREATE USER" || fail 'FAIL: MariaDB bootstrap účet nemá CREATE USER.'
    if printf '%s\n' "$out" | grep -Fq 'wallet\\_sandbox\\_%'; then
      mariadb_grant_issue 'MariaDB bootstrap účet má escapovaný grant wallet_sandbox_, který GRANT na sandboxové databáze nepovolí.'
    fi
    printf '%s\n' "$out" | grep -F 'ON `wallet_sandbox_%`.*' | grep -q 'GRANT OPTION' || mariadb_grant_issue 'MariaDB bootstrap účet nemá GRANT OPTION na wallet_sandbox_*.'
    printf '%s\n' "$out" | grep -F 'ON `wallet_sandbox_%`.*' | grep -q 'CREATE' || mariadb_grant_issue 'MariaDB bootstrap účet nemá CREATE pro sandboxové databáze.'
    if printf '%s\n' "$out" | grep -q "SUPER"; then
      fail 'FAIL: MariaDB bootstrap účet má SUPER, které bootstrap nepotřebuje.'
    fi
    if [[ $mariadb_grant_pending == 1 ]]; then
      printf 'OK: MariaDB bootstrap účet je v podu StatefulSetu. Grant wallet_sandbox_%% na cíli ještě není srovnaný; pull request proto neselže.\n'
    else
      printf 'OK: MariaDB bootstrap účet je v podu StatefulSetu a má požadovaná privilegia.\n'
    fi
  fi
}

run_db_exec POSTGRES "$POSTGRES_NAMESPACE" "$POSTGRES_STATEFULSET" "$POSTGRES_CONTAINER"
run_db_exec MARIADB "$MARIADB_NAMESPACE" "$MARIADB_STATEFULSET" "$MARIADB_CONTAINER"

printf 'Kontrola přístupů doběhla. Tajné hodnoty se nevypisují. Služby se nenasazují.\n'
