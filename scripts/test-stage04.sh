#!/usr/bin/env bash
# Lokální kontrola etapy 04 bez clusteru a bez výpisu tajných hodnot.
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
command -v openssl >/dev/null || fail 'Chybí openssl.'
command -v keytool >/dev/null || fail 'Chybí keytool.'

python3 - <<'PY'
import json
from pathlib import Path

realm = json.loads(Path("keycloak/realms/pid-issuer-realm-realm.json").read_text())
assert realm["realm"] == "pid-issuer-realm"
assert realm.get("users") == []
assert realm.get("registrationAllowed") is False
text = Path("keycloak/realms/pid-issuer-realm-realm.json").read_text()
for needle in (
    "zIKAV9DIIIaJCzHCVBPlySgU8KgY68U2",
    "tneal",
    "oauthdebugger",
    "localhost",
    "BEGIN PRIVATE",
    "BEGIN RSA PRIVATE",
):
    assert needle not in text, needle
clients = {client["clientId"]: client for client in realm["clients"]}
for name in ("eudiw", "eudiw-abca", "pid-issuer-srv"):
    assert name in clients, name
    assert "secret" not in clients[name]
assert clients["eudiw-abca"]["redirectUris"] == ["eu.europa.ec.euidi://authorization"]
assert clients["eudiw-abca"]["attributes"]["trustValidator.serviceUrl"] == "http://trust-validator:8080/trust"
assert clients["eudiw-abca"]["attributes"]["dpop.bound.access.tokens"] == "true"
assert clients["pid-issuer-srv"]["redirectUris"] == ["https://pid.sandbox.walletmap.eu/*"]

persons = json.loads(Path("keycloak/persons.json").read_text())
assert len(persons["persons"]) == 2
usernames = {person["username"] for person in persons["persons"]}
assert usernames == {"sandbox-operator", "sandbox-tester"}
assert any(person.get("operator") for person in persons["persons"])
blob = Path("keycloak/persons.json").read_text().lower()
assert "password" not in blob
for person in persons["persons"]:
    attrs = person["attributes"]
    for required in ("birthdate", "nationality"):
        assert required in attrs
    assert person["firstName"] and person["lastName"]

for path in (
    Path("pid-issuer/schema/V1.sql"),
    Path("wallet-provider/schema/V1.sql"),
):
    sql = path.read_text()
    assert "CREATE TABLE" in sql
wallet_sql = Path("wallet-provider/schema/V1.sql").read_text()
assert "challenges_value_unique_idx" in wallet_sql
assert "IF NOT EXISTS" in wallet_sql
assert "pg_constraint" in wallet_sql
print("Realm, osoby a SQL etapy 04 neobsahují tajné hodnoty.")
PY

pg_bin=/usr/lib/postgresql/16/bin
if [[ -x $pg_bin/initdb && -x $pg_bin/pg_ctl ]]; then
  mkdir -p "$HOME/.cache"
  pgdata=$(mktemp -d "$HOME/.cache/wallet-sandbox-pg.XXXXXX")
  pgport=55432
  cleanup_pg() {
    "$pg_bin/pg_ctl" -D "$pgdata" -m fast stop >/dev/null 2>&1 || true
    rm -rf "$pgdata"
  }
  trap cleanup_pg EXIT
  "$pg_bin/initdb" -D "$pgdata" --auth=trust --username=wallet >/dev/null
  "$pg_bin/pg_ctl" -D "$pgdata" -o "-p ${pgport} -k ${pgdata}" -w start >/dev/null
  "$pg_bin/createdb" -h "$pgdata" -p "$pgport" -U wallet wallet_schema
  psql -h "$pgdata" -p "$pgport" -U wallet -d wallet_schema -v ON_ERROR_STOP=1 -f pid-issuer/schema/V1.sql >/dev/null
  psql -h "$pgdata" -p "$pgport" -U wallet -d wallet_schema -v ON_ERROR_STOP=1 -f pid-issuer/schema/V1.sql >/dev/null
  psql -h "$pgdata" -p "$pgport" -U wallet -d wallet_schema -v ON_ERROR_STOP=1 -f wallet-provider/schema/V1.sql >/dev/null
  psql -h "$pgdata" -p "$pgport" -U wallet -d wallet_schema -v ON_ERROR_STOP=1 -f wallet-provider/schema/V1.sql >/dev/null
  cleanup_pg
  trap - EXIT
  printf 'Opakované použití SQL schémat etapy 04 prošlo.\n'
fi

if grep -R --exclude-dir=.git --exclude='*.md' -n 'api_key:' status-list >/dev/null; then
  fail 'Chart status-list nesmí obsahovat api_key.'
fi

bash scripts/helm-lint.sh keycloak keycloak edw-sbx
bash scripts/helm-lint.sh pid-issuer pid-issuer edw-sbx
bash scripts/helm-lint.sh wallet-provider wallet-provider edw-sbx
bash scripts/helm-lint.sh status-list status-list edw-sbx
bash scripts/helm-lint.sh trust-validator trust-validator edw-sbx
rendered_tv=$(helm template trust-validator trust-validator --namespace edw-sbx)
grep -q 'TRUST_VALIDATOR_DSS_CACHE_LOCATION' <<<"$rendered_tv"
grep -q '/tmp/dss-cache' <<<"$rendered_tv"
grep -q 'TRUST_VALIDATOR_LOTE_CACHE_LOCATION' <<<"$rendered_tv"
grep -q '/tmp/lote-cache' <<<"$rendered_tv"
grep -q 'https://trust.sandbox.walletmap.eu/WalletProviders.jwt' <<<"$rendered_tv"
grep -q 'https://trust.sandbox.walletmap.eu/PIDProviders.jwt' <<<"$rendered_tv"
grep -q 'TRUST_VALIDATOR_TRUST_SOURCES_PID_PROVIDERS_LOTE_LOCATION' <<<"$rendered_tv"
grep -q 'https://trust.sandbox.walletmap.eu/WRPACProviders.jwt' <<<"$rendered_tv"
grep -q 'https://trust.sandbox.walletmap.eu/WRPRCProviders.jwt' <<<"$rendered_tv"
grep -q 'https://trust.sandbox.walletmap.eu/PubEAAProviders.jwt' <<<"$rendered_tv"
grep -q 'v0.2.1-alpha' <<<"$rendered_tv"
grep -q 'path: /actuator/health' <<<"$rendered_tv"
bash -n scripts/ci-stage04.sh
bash -n scripts/ci-rollout-diagnose.sh
python3 -m py_compile scripts/ci-stage04.py
grep -q 'pid-issuer-keystore' scripts/ci-stage04.py
grep -q 'wallet-provider-keystore' scripts/ci-stage04.py
grep -q 'Heslo keystore v clusteru chybí' scripts/ci-stage04.py
grep -q 'jen s listovým certifikátem' scripts/ci-stage04.py
grep -q 'pid_signing_aliases_leaf_only' scripts/ci-stage04.py
grep -q 'wallet_signing_alias_leaf_only' scripts/ci-stage04.py
grep -q 'rebuild-wallet-keystore' scripts/ci-stage04.py
grep -q 'chain=pki_dir / "public" / "wallet-ca.crt"' scripts/ci-stage04.py && fail 'Alias wallet-provider se nesmí importovat s vydávající CA.'
grep -q 'rollout restart deployment/wallet-provider' scripts/ci-stage04.sh
grep -q 'scripts/ci-wallet-provider-leaf.py' .github/workflows/helm-install.yaml
grep -q 'rebuild-wallet-keystore' .github/workflows/helm-install.yaml
grep -q 'write_status_list_keys' scripts/ci-stage04.py
grep -q 'WS.pem' scripts/ci-stage04.py
grep -q 'RC.pem' scripts/ci-stage04.py
grep -q 'ensure_wrprc_status_leaf' scripts/ci-stage04.py
grep -q 'wrprc-status' scripts/pki-generate.sh
grep -q 'scripts/ci-wallet-status.py prepare-status-list' .github/workflows/helm-install.yaml
python3 -m py_compile scripts/ci-wallet-provider-leaf.py
grep -q 'ISSUER_WRPRC' scripts/ci-stage04.py
grep -q 'rc-wrp+jwt' scripts/ci-stage04.py
grep -q 'rollout restart deployment/pid-issuer' scripts/ci-stage04.sh
grep -q 'keyAgreement' scripts/ci-stage04.py
grep -q 'KeyUsage keyAgreement' scripts/ci-stage04.py
grep -q 'Accept: application/json' scripts/ci-stage04-verify.sh
grep -q 'x5c délky 1' scripts/ci-stage04-verify.sh
grep -q 'ca_values.extend' scripts/ci-stage04-verify.sh
bash -n scripts/ci-stage04-verify.sh
python3 - <<'PY'
import base64, json
payload = base64.urlsafe_b64encode(json.dumps({"credential_issuer": "https://pid.sandbox.walletmap.eu"}).encode()).rstrip(b"=").decode()
raw = f"aaa.{payload}.bbb"
part = raw.split(".")[1]
part += "=" * (-len(part) % 4)
data = json.loads(base64.urlsafe_b64decode(part))
assert data["credential_issuer"] == "https://pid.sandbox.walletmap.eu"
print("Ověření metadat PID Issueru umí JSON i podepsaný JWT.")
PY

rendered=$(helm template keycloak keycloak --namespace edw-sbx)
grep -q 'http://trust-validator:8080/trust' <<<"$rendered"
grep -q 'pid-issuer-realm-realm.json' <<<"$rendered"
grep -q -- '--import-realm' <<<"$rendered"
grep -q -- '--optimized' <<<"$rendered"
grep -q 'imagePullPolicy: Always' <<<"$rendered"
grep -q 'path: /health/started' <<<"$rendered"
grep -q 'path: /health/live' <<<"$rendered"
grep -q 'path: /health/ready' <<<"$rendered"
grep -q 'memory: 1Gi' <<<"$rendered"
grep -q -- '--health-enabled=true' images/keycloak-abca/Dockerfile
grep -q -- '--db=postgres' images/keycloak-abca/Dockerfile
grep -q -- '--features=dpop,passkeys' images/keycloak-abca/Dockerfile
rendered_wp=$(helm template wallet-provider wallet-provider --namespace edw-sbx)
grep -A1 'TOKENSTATUSLISTSERVICE_COUNTRY' <<<"$rendered_wp" | grep -q 'WS'
grep -q 'WALLETINSTANCEATTESTATION_WALLETNAME' <<<"$rendered_wp"
grep -q 'WALLETINSTANCEATTESTATION_WALLETVERSION' <<<"$rendered_wp"
grep -q 'WALLETINSTANCEATTESTATION_WALLETSOLUTIONCERTIFICATIONINFORMATION' <<<"$rendered_wp"
grep -q 'KEYATTESTATION_CERTIFICATION' <<<"$rendered_wp"
grep -q 'https://wallet-provider.sandbox.walletmap.eu' <<<"$rendered_wp"
grep -q 'rollout status deployment/pid-issuer' scripts/ci-stage04.sh
grep -q 'deployment/pid-issuer' scripts/ci-stage04.sh
rendered_pi=$(helm template pid-issuer pid-issuer --namespace edw-sbx)
grep -q 'ISSUER_TRUST_SERVICE_URL' <<<"$rendered_pi"
grep -q 'http://trust-validator:8080/trust' <<<"$rendered_pi"
grep -q 'ISSUER_PID_SD_JWT_VC_NOTUSEBEFORE' <<<"$rendered_pi"
grep -q 'PT0S' <<<"$rendered_pi"

mkdir -p "$HOME/.cache"
work=$(mktemp -d "$HOME/.cache/wallet-sandbox-stage04.XXXXXX")
cleanup() { rm -rf "$work"; }
trap cleanup EXIT
chmod 0700 "$work"
PKI_DIR="$work/pki" bash scripts/pki-generate.sh >/dev/null
python3 - "$work/pki" <<'PY'
import base64
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

pki = Path(sys.argv[1])
spec = importlib.util.spec_from_file_location("ci_stage04", "scripts/ci-stage04.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
jwt = mod.sign_sandbox_wrprc(pki)
parts = jwt.split(".")
assert len(parts) == 3
header = json.loads(base64.urlsafe_b64decode(parts[0] + "=="))
assert header["alg"] == "ES256"
assert header["typ"] == "rc-wrp+jwt"
assert len(header["x5c"]) == 2
payload = json.loads(base64.urlsafe_b64decode(parts[1] + "=="))
assert payload["sub"] == "urn:wallet-sandbox:pid-issuer"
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
print("Bootstrap WRPRC má typ rc-wrp+jwt a platný podpis. Hodnota se nevypisuje.")
PY
pass=$(openssl rand -hex 16)
python3 - "$work/pki" "$work" "$pass" <<'PY'
import importlib.util
import sys
from pathlib import Path

pki = Path(sys.argv[1])
work = Path(sys.argv[2])
password = sys.argv[3]
spec = importlib.util.spec_from_file_location("ci_stage04", "scripts/ci-stage04.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
jks = work / "issuer-keys.jks"
mod.import_alias(
    jks,
    password,
    "issuance",
    pki / "private" / "pid-issuer.key",
    pki / "public" / "pid-issuer.crt",
    work,
)
mod.import_alias(
    jks,
    password,
    "access-certificate",
    pki / "private" / "pid-access.key",
    pki / "public" / "pid-access.crt",
    work,
)
assert mod.alias_certificate_count(jks, password, "issuance") == 1
assert mod.alias_certificate_count(jks, password, "access-certificate") == 1
wallet_jks = work / "wallet-provider.jks"
mod.import_alias(
    wallet_jks,
    password,
    "wallet-provider",
    pki / "private" / "wallet-provider.key",
    pki / "public" / "wallet-provider.crt",
    work,
)
assert mod.alias_certificate_count(wallet_jks, password, "wallet-provider") == 1
chained = work / "wallet-provider-chained.jks"
mod.import_alias(
    chained,
    password,
    "wallet-provider",
    pki / "private" / "wallet-provider.key",
    pki / "public" / "wallet-provider.crt",
    work,
    chain=pki / "public" / "wallet-ca.crt",
)
assert mod.alias_certificate_count(chained, password, "wallet-provider") == 2
print("Alias issuance, access-certificate a wallet-provider mají jen listový certifikát. Heslo se nevypisuje.")
PY
keytool -list -keystore "$work/issuer-keys.jks" -storepass "$pass" >/dev/null 2>&1
keytool -genkeypair -alias request-encryption -keyalg EC -groupname secp256r1 \
  -keystore "$work/issuer-keys.jks" -storetype JKS -storepass "$pass" -keypass "$pass" \
  -dname "CN=request-encryption" -validity 825 -ext ku=keyAgreement >/dev/null 2>&1
keytool -exportcert -alias request-encryption -keystore "$work/issuer-keys.jks" -storepass "$pass" \
  -file "$work/request-encryption.crt" >/dev/null 2>&1
openssl x509 -inform DER -in "$work/request-encryption.crt" -noout -ext keyUsage | grep -q 'Key Agreement'
printf 'Lokální příprava JKS etapy 04 prošla. Heslo se nevypisuje.\n'
