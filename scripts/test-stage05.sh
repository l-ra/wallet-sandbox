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
python3 -m py_compile scripts/ci-stage05.py scripts/ci-stage04.py images/sandbox-tsa/server.py
bash -n scripts/ci-stage05.sh
bash -n scripts/ci-stage05-verify.sh
grep -q 'actuator/health' scripts/ci-stage05-verify.sh
grep -q 'status UP' scripts/ci-stage05-verify.sh
grep -q '/authentication' scripts/ci-stage05-verify.sh
grep -q 'eudi-openid4vp://' scripts/ci-stage05-verify.sh

rendered=$(helm template rp-registrar rp-registrar --namespace edw-sbx)
grep -q 'ACCESS_CA_URL' <<<"$rendered"
grep -q 'http://access-ca:8080' <<<"$rendered"
grep -q 'access-ca-auth' <<<"$rendered"
if grep -q 'ejbca:8443' <<<"$rendered"; then
  printf 'Chart registrátoru stále odkazuje na EJBCA.\n' >&2
  exit 1
fi
grep -q 'build_payload' images/rp-registrar/Dockerfile
grep -q 'COPY access_ca.py' images/rp-registrar/Dockerfile
grep -q 'rp-verifier.sandbox.walletmap.eu' <<<"$rendered"
grep -q 'imagePullPolicy: Always' <<<"$rendered"
grep -q 'ghcr.io/l-ra/wallet-sandbox/rp-registrar:v0.2.2' <<<"$rendered"
grep -q 'new = '"'"'"intended_use_id": "rp-verifier-1"'"'" images/rp-registrar/Dockerfile
grep -q 'x509.DNSName(_host)' images/rp-registrar/Dockerfile
grep -q 'old = '"'"'"intended_use_id": "TEST-01"'"'" images/rp-registrar/Dockerfile
grep -q 'replace(old, new, 1)' images/rp-registrar/Dockerfile

rendered=$(helm template rp-verifier rp-verifier --namespace edw-sbx)
grep -q 'x509_san_dns' <<<"$rendered"
grep -q 'file:///keys/verifier.jks' <<<"$rendered"
grep -q 'VERIFIER_INTENDEDUSES_0_ID' <<<"$rendered"
grep -q 'key: VERIFIER_INTENDEDUSES_0_ID' <<<"$rendered"
grep -q 'VERIFIER_INTENDEDUSES_0_REGISTRATIONCERTIFICATE' <<<"$rendered"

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

mkdir -p "$HOME/.cache"
pki_work=$(mktemp -d "$HOME/.cache/wallet-sandbox-stage05-pki.XXXXXX")
cleanup_pki() {
  rm -rf "$pki_work"
}
trap cleanup_pki EXIT
PKI_DIR="$pki_work/pki" bash scripts/pki-generate.sh >/dev/null
python3 - "$pki_work/pki" <<'PY'
import base64
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

pki = Path(sys.argv[1])
spec = importlib.util.spec_from_file_location("ci_stage05", "scripts/ci-stage05.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
jwt = mod.sign_verifier_wrprc(pki)
parts = jwt.split(".")
assert len(parts) == 3
header = json.loads(base64.urlsafe_b64decode(parts[0] + "=="))
assert header["alg"] == "ES256"
assert header["typ"] == "rc-wrp+jwt"
assert len(header["x5c"]) == 1, "WRPRC musí nést jen listový certifikát"
payload = json.loads(base64.urlsafe_b64decode(parts[1] + "=="))
assert payload["sub"] == "urn:wallet-sandbox:rp-verifier"
mdoc_claims = {
    tuple(claim["path"])
    for cred in payload["credentials"] if cred["format"] == "mso_mdoc"
    for claim in cred["claim"]
}
for attr in ("family_name", "given_name", "birth_date", "issuing_authority", "issuing_country"):
    assert ("eu.europa.ec.eudi.pid.1", attr) in mdoc_claims, attr
sig = base64.urlsafe_b64decode(parts[2] + "==")
assert len(sig) == 64
r = int.from_bytes(sig[:32], "big")
s = int.from_bytes(sig[32:], "big")

def der_int(n: int) -> bytes:
    raw = n.to_bytes((n.bit_length() + 7) // 8 or 1, "big")
    if raw[0] & 0x80:
        raw = b"\x00" + raw
    return b"\x02" + bytes([len(raw)]) + raw

body = der_int(r) + der_int(s)
der = b"\x30" + bytes([len(body)]) + body
with tempfile.NamedTemporaryFile() as sigfile, tempfile.NamedTemporaryFile() as datafile, tempfile.NamedTemporaryFile() as pubfile:
    subprocess.check_call(
        ["openssl", "x509", "-in", str(pki / "public" / "wrprc-signer.crt"), "-pubkey", "-noout", "-out", pubfile.name],
        stdout=subprocess.DEVNULL,
    )
    sigfile.write(der)
    sigfile.flush()
    datafile.write(f"{parts[0]}.{parts[1]}".encode())
    datafile.flush()
    subprocess.check_call(
        ["openssl", "dgst", "-sha256", "-verify", pubfile.name, "-signature", sigfile.name, datafile.name],
        stdout=subprocess.DEVNULL,
    )
print("Bootstrap WRPRC verifieru má typ rc-wrp+jwt a platný podpis. Hodnota se nevypisuje.")

# Registrovaná cesta: P12 s řetězem -> jen listový certifikát, SAN kontrola.
import os
with tempfile.TemporaryDirectory() as tmp:
    work = Path(tmp)
    def sh(*args):
        subprocess.check_call(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    sh("openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
       "-keyout", str(work / "ca.key"), "-out", str(work / "ca.crt"),
       "-days", "2", "-subj", "/CN=Test EJBCA CA",
       "-addext", "basicConstraints=critical,CA:TRUE")
    sh("openssl", "req", "-newkey", "rsa:2048", "-nodes",
       "-keyout", str(work / "leaf.key"), "-out", str(work / "leaf.csr"),
       "-subj", "/CN=RP Verifier sandbox,O=Wallet Sandbox,C=CZ")
    (work / "leaf.ext").write_text(
        "subjectAltName=DNS:rp-verifier.sandbox.walletmap.eu,"
        "URI:https://rp-verifier.sandbox.walletmap.eu/\n")
    sh("openssl", "x509", "-req", "-in", str(work / "leaf.csr"),
       "-CA", str(work / "ca.crt"), "-CAkey", str(work / "ca.key"),
       "-CAcreateserial", "-out", str(work / "leaf.crt"), "-days", "2",
       "-extfile", str(work / "leaf.ext"))
    sh("openssl", "pkcs12", "-export", "-inkey", str(work / "leaf.key"),
       "-in", str(work / "leaf.crt"), "-certfile", str(work / "ca.crt"),
       "-name", "rp-verifier-access", "-out", str(work / "access.p12"),
       "-passout", "pass:test-access-password")
    leaf, key = mod.extract_leaf_and_key(
        (work / "access.p12").read_bytes(), "test-access-password", work)
    assert leaf.read_text().count("BEGIN CERTIFICATE") == 1, "řetěz CA nesmí zůstat"
    mod.check_verifier_san(leaf)
    try:
        mod.check_verifier_san(work / "ca.crt")
    except SystemExit:
        pass
    else:
        raise AssertionError("SAN kontrola musí odmítnout certifikát bez DNS SAN")
    if subprocess.run(["which", "keytool"], capture_output=True).returncode == 0:
        jks = mod.build_keystore(leaf, key, "test-access-password", work)
        listing = subprocess.check_output(
            ["keytool", "-list", "-v", "-keystore", str(jks),
             "-storepass", "test-access-password",
             "-alias", "rp-verifier-access"], text=True)
        assert "Certificate chain length: 1" in listing, listing
print("Registrovaná cesta verifieru: jen listový certifikát a SAN kontrola prošly.")
PY
cleanup_pki
trap - EXIT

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
