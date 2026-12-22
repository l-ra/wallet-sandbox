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
print("SQL registrátoru neobsahuje CREATE DATABASE ani USE wrp.")
PY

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
