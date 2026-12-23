#!/usr/bin/env bash
# Lokální kontrola etapy 05 bez clusteru a bez výpisu tajných hodnot.
set +x
set -euo pipefail

fail() {
  printf '%s\n' "$1" >&2
  exit 1
}

repo_root=$(git rev-parse --show-toplevel)
cd -- "$repo_root"

command -v python3 >/dev/null || fail 'Chybí python3.'
command -v helm >/dev/null || fail 'Chybí helm.'

python3 - <<'PY'
from pathlib import Path
sql = Path("rp-registrar/schema/relying_party_reg.sql").read_text()
assert "CREATE TABLE IF NOT EXISTS `user`" in sql
assert "CREATE DATABASE" not in sql
assert "USE `wrp`" not in sql
assert "@OLD_FOREIGN_KEY_CHECKS" not in sql
assert "@OLD_SQL_NOTES" not in sql
print("SQL registrátoru neobsahuje CREATE DATABASE ani USE wrp.")
PY

if command -v mariadbd >/dev/null && command -v mariadb >/dev/null && command -v mariadb-install-db >/dev/null; then
  mkdir -p "$HOME/.cache"
  mdb=$(mktemp -d "$HOME/.cache/wallet-sandbox-mdb.XXXXXX")
  sock="$mdb/mysql.sock"
  cleanup_mdb() {
    mariadb-admin --socket="$sock" shutdown >/dev/null 2>&1 || true
    rm -rf "$mdb"
  }
  trap cleanup_mdb EXIT
  mariadb-install-db --datadir="$mdb" --auth-root-authentication-method=normal --skip-test-db >/dev/null
  mariadbd --datadir="$mdb" --socket="$sock" --pid-file="$mdb/mysqld.pid" --skip-networking >/dev/null 2>&1 &
  ready=0
  for _ in $(seq 1 40); do
    if mariadb --socket="$sock" -uroot -e 'SELECT 1' >/dev/null 2>&1; then
      ready=1
      break
    fi
    sleep 0.25
  done
  [[ $ready -eq 1 ]] || fail 'Lokální MariaDB pro schéma registrátoru nenastartovala.'
  mariadb --socket="$sock" -uroot -e 'CREATE DATABASE wallet_sandbox_rp_registrar;'
  mariadb --socket="$sock" -uroot wallet_sandbox_rp_registrar < rp-registrar/schema/relying_party_reg.sql
  mariadb --socket="$sock" -uroot wallet_sandbox_rp_registrar < rp-registrar/schema/relying_party_reg.sql
  cleanup_mdb
  trap - EXIT
  printf 'Opakované použití SQL schématu registrátoru prošlo.\n'
fi

bash scripts/helm-lint.sh rp-registrar rp-registrar edw-sbx
bash scripts/helm-lint.sh rp-verifier rp-verifier edw-sbx
bash scripts/helm-lint.sh ejbca ejbca edw-sbx
bash scripts/helm-lint.sh rprc-signer rprc-signer edw-sbx

rendered=$(helm template rp-registrar rp-registrar --namespace edw-sbx)
grep -q 'CA_HOST' <<<"$rendered"
grep -q 'ejbca:8443' <<<"$rendered"
grep -q 'rp-verifier.sandbox.walletmap.eu' <<<"$rendered"

rendered=$(helm template rp-verifier rp-verifier --namespace edw-sbx)
grep -q 'x509_san_dns' <<<"$rendered"
grep -q 'file:///keys/verifier.jks' <<<"$rendered"

rendered=$(helm template ejbca ejbca --namespace edw-sbx)
grep -q 'TLS_SETUP_ENABLED' <<<"$rendered"
grep -q '8443' <<<"$rendered"
printf 'Charty etapy 05 prošly lokální kontrolou.\n'
