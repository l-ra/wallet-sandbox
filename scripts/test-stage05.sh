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
bash scripts/helm-lint.sh sandbox-tsa sandbox-tsa edw-sbx
python3 -m py_compile scripts/ci-stage05.py images/sandbox-tsa/server.py
bash -n scripts/ci-stage05.sh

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

rendered=$(helm template rprc-signer rprc-signer --namespace edw-sbx)
grep -q 'TIMESTAMP_AUTHORITY_CERTIFICATE_FILEPATH' <<<"$rendered"
grep -q '/etc/rprc-signer/tsa.crt' <<<"$rendered"
grep -q 'http://sandbox-tsa:3161' <<<"$rendered"
grep -q '2.16.840.1.101.3.4.2.1' <<<"$rendered"
grep -q 'secretName: "sandbox-tsa"' <<<"$rendered"

rendered=$(helm template sandbox-tsa sandbox-tsa --namespace edw-sbx)
grep -q 'ghcr.io/l-ra/wallet-sandbox/sandbox-tsa:0.1.0' <<<"$rendered"
grep -q 'sandbox-tsa' <<<"$rendered"
if grep -q 'kind: Ingress' <<<"$rendered"; then
  printf 'Chart sandbox-tsa nesmí mít veřejný Ingress.\n' >&2
  exit 1
fi
printf 'Charty etapy 05 prošly lokální kontrolou.\n'

if command -v openssl >/dev/null && command -v curl >/dev/null; then
  mkdir -p "$HOME/.cache"
  tsa_dir=$(mktemp -d "$HOME/.cache/wallet-sandbox-tsa.XXXXXX")
  tsa_pid=""
  cleanup_tsa() {
    if [[ -n ${tsa_pid:-} ]]; then
      kill "$tsa_pid" >/dev/null 2>&1 || true
      wait "$tsa_pid" >/dev/null 2>&1 || true
    fi
    rm -rf "$tsa_dir"
  }
  trap cleanup_tsa EXIT
  openssl ecparam -name prime256v1 -genkey -noout -out "$tsa_dir/root.key"
  openssl req -new -x509 -key "$tsa_dir/root.key" -sha256 -days 2 \
    -subj "/C=CZ/O=Wallet Sandbox/CN=Wallet Sandbox Root CA" \
    -out "$tsa_dir/root.crt" >/dev/null 2>&1
  openssl ecparam -name prime256v1 -genkey -noout -out "$tsa_dir/tsa.key"
  openssl req -new -key "$tsa_dir/tsa.key" -sha256 \
    -subj "/C=CZ/O=Wallet Sandbox/CN=Wallet Sandbox TSA" \
    -out "$tsa_dir/tsa.csr" >/dev/null 2>&1
  cat >"$tsa_dir/tsa.ext" <<'EOF'
basicConstraints = critical, CA:FALSE
keyUsage = critical, digitalSignature, nonRepudiation
extendedKeyUsage = critical, timeStamping
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid:always,issuer
EOF
  openssl x509 -req -in "$tsa_dir/tsa.csr" -sha256 -days 2 \
    -CA "$tsa_dir/root.crt" -CAkey "$tsa_dir/root.key" -CAcreateserial \
    -extfile "$tsa_dir/tsa.ext" -out "$tsa_dir/tsa.crt" >/dev/null 2>&1
  cat "$tsa_dir/tsa.crt" "$tsa_dir/root.crt" >"$tsa_dir/chain.pem"
  mkdir -p "$tsa_dir/work"
  printf '01\n' >"$tsa_dir/work/tsa-serial"
  cat >"$tsa_dir/tsa.cnf" <<EOF
[ tsa ]
default_tsa = tsa_config

[ tsa_config ]
dir = $tsa_dir/work
serial = \$dir/tsa-serial
crypto_device = builtin
signer_cert = $tsa_dir/tsa.crt
certs = $tsa_dir/chain.pem
signer_key = $tsa_dir/tsa.key
default_policy = 1.2.3.4.1
other_policies = 1.2.3.4.1
signer_digest = sha256
digests = sha256, sha384, sha512
accuracy = secs:1
clock_precision_digits = 0
ordering = yes
tsa_name = yes
ess_cert_id_chain = no
ess_cert_id_alg = sha256
EOF
  TSA_WORKDIR="$tsa_dir/work" TSA_CNF="$tsa_dir/tsa.cnf" TSA_CERT="$tsa_dir/tsa.crt" \
    TSA_KEY="$tsa_dir/tsa.key" TSA_CHAIN="$tsa_dir/chain.pem" TSA_PORT=13161 \
    python3 images/sandbox-tsa/server.py >/dev/null 2>&1 &
  tsa_pid=$!
  ready=0
  for _ in $(seq 1 40); do
    if curl --silent --fail --max-time 1 http://127.0.0.1:13161/health >/dev/null; then
      ready=1
      break
    fi
    sleep 0.1
  done
  [[ $ready -eq 1 ]] || fail 'Lokální TSA nenastartovala.'
  printf 'sandbox-tsa\n' >"$tsa_dir/data.txt"
  openssl ts -query -data "$tsa_dir/data.txt" -sha256 -cert -out "$tsa_dir/query.tsq" >/dev/null
  curl --silent --show-error --fail --max-time 10 \
    -H 'Content-Type: application/timestamp-query' \
    --data-binary @"$tsa_dir/query.tsq" \
    --output "$tsa_dir/reply.tsr" \
    http://127.0.0.1:13161/
  openssl ts -verify -in "$tsa_dir/reply.tsr" -queryfile "$tsa_dir/query.tsq" \
    -CAfile "$tsa_dir/root.crt" -untrusted "$tsa_dir/tsa.crt" >/dev/null
  cleanup_tsa
  trap - EXIT
  printf 'Lokální RFC 3161 odpověď sandboxové TSA prošla.\n'
fi
