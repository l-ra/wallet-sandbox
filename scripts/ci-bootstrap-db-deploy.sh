#!/usr/bin/env bash
# Actions nebo potvrzený lokální bootstrap; SQL a hesla pouze přes stdin.
set +x
set -euo pipefail

kubectl_cmd=(kubectl)
if [[ ${GITHUB_ACTIONS:-} != true ]]; then
  if [[ ${1:-} != --local-approved || -z ${BOOTSTRAP_CONTEXT:-} ]]; then
    printf 'Použijte Actions nebo lokální bootstrap s potvrzeným kontextem.\n' >&2
    exit 1
  fi
  kubectl_cmd+=(--context "$BOOTSTRAP_CONTEXT")
fi
required=(KUBECONFIG POSTGRES_NAMESPACE POSTGRES_CONTAINER
  POSTGRES_ADMIN_USER POSTGRES_ADMIN_PASSWORD POSTGRES_BOOTSTRAP_PASSWORD
  MARIADB_NAMESPACE MARIADB_CONTAINER MARIADB_ADMIN_USER
  MARIADB_ADMIN_PASSWORD MARIADB_BOOTSTRAP_PASSWORD MARIADB_ACCOUNT_HOST)
for name in "${required[@]}"; do
  if [[ -z ${!name:-} ]]; then
    printf 'Chybí %s; databáze se nemění.\n' "$name"
    exit 0
  fi
done
[[ -r $KUBECONFIG ]] || { printf 'Kubeconfig nelze číst.\n' >&2; exit 1; }
command -v kubectl >/dev/null
command -v python3 >/dev/null
script_dir=$(cd -- "$(dirname -- "$0")" && pwd)
resolver="$script_dir/resolve-statefulset-pod.py"

resolve_pod() {
  local engine=$1
  local ns_var="${engine}_NAMESPACE" sts_var="${engine}_STATEFULSET" pod_var="${engine}_POD"
  if [[ -n ${!sts_var:-} ]]; then
    local resolved
    local resolver_args=(--namespace "${!ns_var}" --statefulset "${!sts_var}")
    if [[ -n ${KUBECONFIG:-} ]]; then
      resolver_args+=(--kubeconfig "$KUBECONFIG")
    fi
    if [[ ${GITHUB_ACTIONS:-} != true && -n ${BOOTSTRAP_CONTEXT:-} ]]; then
      resolver_args+=(--context "$BOOTSTRAP_CONTEXT")
    fi
    if ! resolved=$(python3 "$resolver" "${resolver_args[@]}"); then
      printf 'Pod StatefulSetu pro %s není dostupný.\n' "$engine" >&2
      exit 1
    fi
    printf -v "$pod_var" '%s' "$resolved"
  elif [[ ${GITHUB_ACTIONS:-} != true && -n ${!pod_var:-} ]]; then
    # Jen opakování staršího lokálního env s hotovým názvem podu.
    :
  else
    printf 'Chybí %s; databáze se nemění.\n' "$sts_var"
    exit 0
  fi
}

# Pevný název účtu; omezená abeceda hesel umožní bezpečné SQL v obou enginech.
for name in POSTGRES_BOOTSTRAP_PASSWORD MARIADB_BOOTSTRAP_PASSWORD; do
  if [[ ! ${!name} =~ ^[A-Za-z0-9_-]{24,128}$ ]]; then
    printf '%s musí mít 24–128 znaků A–Z, a–z, 0–9, _ nebo -.\n' "$name" >&2
    exit 1
  fi
done
for name in POSTGRES_ADMIN_PASSWORD MARIADB_ADMIN_PASSWORD; do
  if [[ ${!name} == *$'\n'* || ${!name} == *$'\r'* ]]; then
    printf '%s nesmí obsahovat nový řádek.\n' "$name" >&2
    exit 1
  fi
done
# Účet se zakládá s hostitelem %. Starší MARIADB_ACCOUNT_HOST se jen ověří
# jako bezpečný řetězec; SQL ho už k omezení zdroje nepoužívá.
if [[ ! $MARIADB_ACCOUNT_HOST =~ ^[a-zA-Z0-9.%:/_-]+$ ]]; then
  printf 'Neplatný MARIADB_ACCOUNT_HOST.\n' >&2
  exit 1
fi

# Pod se bere z pojmenovaného StatefulSetu. Starší env s hotovým názvem podu zůstává.
# Preflight obou podů ještě před první změnou. Výstup API se záměrně neloguje.
for engine in POSTGRES MARIADB; do
  resolve_pod "$engine"
  ns="${engine}_NAMESPACE"; pod="${engine}_POD"
  if ! "${kubectl_cmd[@]}" -n "${!ns}" get pod "${!pod}" -o name >/dev/null 2>&1; then
    printf 'Pod pro %s není dostupný.\n' "$engine" >&2
    exit 1
  fi
done

# Administrátor musí mít oprávnění spravovat role. Existující nebezpečnou roli
# nepřebíráme. Heslo existující vyhovující role srovnáme se zdrojovým secretem.
postgres_sql() {
  python3 - <<'PY'
import os
password = os.environ['POSTGRES_BOOTSTRAP_PASSWORD']
print("""BEGIN;
DO $bootstrap$
BEGIN
  IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'wallet_sandbox_deploy'
             AND (rolsuper OR rolreplication OR rolbypassrls)) THEN
    RAISE EXCEPTION 'Nebezpecna existujici role';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'wallet_sandbox_deploy') THEN
    CREATE ROLE wallet_sandbox_deploy;
  END IF;
END
$bootstrap$;""")
print("ALTER ROLE wallet_sandbox_deploy WITH LOGIN CREATEDB CREATEROLE "
      "NOSUPERUSER NOREPLICATION NOBYPASSRLS PASSWORD '" + password + "';")
print('COMMIT;')
PY
}
mariadb_sql() {
  python3 - <<'PY'
import os
account = "'wallet_sandbox_deploy'@'%'"
password = os.environ['MARIADB_BOOTSTRAP_PASSWORD']
print(f"CREATE USER IF NOT EXISTS {account} IDENTIFIED BY '{password}';")
print(f"ALTER USER {account} IDENTIFIED BY '{password}';")
print(f"GRANT CREATE USER ON *.* TO {account};")
# Starší grant `wallet\_sandbox\_%` MariaDB uloží, ale GRANT na
# wallet_sandbox_* skončí ERROR 1044. Odstraní se jen pokud existuje.
print("""SET @has_old_mariadb_grant = IFNULL((
  SELECT 1 FROM mysql.db
  WHERE User = 'wallet_sandbox_deploy' AND Host = '%'
    AND Db = 'wallet\\\\_sandbox\\\\_%'
  LIMIT 1
), 0);
SET @revoke_old_grant_option = IF(@has_old_mariadb_grant = 1,
  'REVOKE GRANT OPTION ON `wallet\\\\_sandbox\\\\_%`.* FROM ''wallet_sandbox_deploy''@''%''',
  'DO 0');
SET @revoke_old_grant = IF(@has_old_mariadb_grant = 1,
  'REVOKE ALL PRIVILEGES ON `wallet\\\\_sandbox\\\\_%`.* FROM ''wallet_sandbox_deploy''@''%''',
  'DO 0');
PREPARE revoke_old_grant_option FROM @revoke_old_grant_option;
EXECUTE revoke_old_grant_option;
DEALLOCATE PREPARE revoke_old_grant_option;
PREPARE revoke_old_grant FROM @revoke_old_grant;
EXECUTE revoke_old_grant;
DEALLOCATE PREPARE revoke_old_grant;""")
# MariaDB bere `_` v názvu databázového grantu jako zástupný znak jednoho znaku.
# Vzor `wallet_sandbox_%` povolí GRANT na databáze wallet_sandbox_*.
print("GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, DROP, INDEX, ALTER, "
      "REFERENCES, LOCK TABLES, CREATE VIEW, SHOW VIEW, TRIGGER, CREATE ROUTINE, "
      "ALTER ROUTINE, EXECUTE, EVENT, CREATE TEMPORARY TABLES "
      f"ON `wallet_sandbox_%`.* TO {account} WITH GRANT OPTION;")
PY
}

mariadb_admin() {
  "${kubectl_cmd[@]}" -n "$MARIADB_NAMESPACE" exec -i "$MARIADB_POD" -c "$MARIADB_CONTAINER" -- \
    sh -c 'set +x; IFS= read -r MYSQL_PWD; export MYSQL_PWD; exec mariadb --protocol=TCP --host=127.0.0.1 --user="$1" --batch --skip-column-names' \
    sh "$MARIADB_ADMIN_USER"
}

# Existující účet se stejným jménem a jiným hostitelem se převede na %.
# Heslo zůstává v prostředí. Výstup klienta se neloguje.
convert_mariadb_hosts() {
  local hosts host
  if ! hosts=$(printf '%s\n%s\n' "$MARIADB_ADMIN_PASSWORD" \
      "SELECT Host FROM mysql.user WHERE User = 'wallet_sandbox_deploy' AND Host <> '%';" |
      mariadb_admin 2>/dev/null); then
    return 1
  fi
  while IFS= read -r host; do
    [[ -z $host ]] && continue
    if [[ ! $host =~ ^[a-zA-Z0-9.%:/_-]+$ ]]; then
      return 1
    fi
    if ! printf '%s\n%s\n' "$MARIADB_ADMIN_PASSWORD" \
        "DROP USER IF EXISTS 'wallet_sandbox_deploy'@'${host}';" |
        mariadb_admin >/dev/null 2>&1; then
      return 1
    fi
  done <<<"$hosts"
}

# Heslo administrátora přečte shell uvnitř podu. Klienti se připojí TCP na localhost.
# Potlačen je i stderr klientů: chyba může obsahovat SQL s heslem.
if ! { printf '%s\n' "$POSTGRES_ADMIN_PASSWORD"; postgres_sql; } |
  "${kubectl_cmd[@]}" -n "$POSTGRES_NAMESPACE" exec -i "$POSTGRES_POD" -c "$POSTGRES_CONTAINER" -- \
    sh -c 'set +x; IFS= read -r PGPASSWORD; export PGPASSWORD; exec psql -X -w -h 127.0.0.1 -U "$1" -d postgres -v ON_ERROR_STOP=1' \
    sh "$POSTGRES_ADMIN_USER" >/dev/null 2>&1; then
  printf 'Bootstrap PostgreSQL selhal; tajný výstup byl potlačen.\n' >&2
  exit 1
fi
printf 'Účet PostgreSQL byl připraven.\n'
if ! { printf '%s\n' "$MARIADB_ADMIN_PASSWORD"; mariadb_sql; } |
  mariadb_admin >/dev/null 2>&1; then
  printf 'Bootstrap MariaDB selhal; PostgreSQL už mohl být změněn. Opakujte se stejnými secrety.\n' >&2
  exit 1
fi
if ! convert_mariadb_hosts; then
  printf 'Převod MariaDB účtu na hostitele %% selhal; opakujte se stejnými secrety.\n' >&2
  exit 1
fi
printf 'Účet MariaDB byl připraven.\n'
