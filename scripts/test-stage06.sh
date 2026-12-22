#!/usr/bin/env bash
# Lokální kontrola etapy 06 bez clusteru a bez výpisu tajných hodnot.
set +x
set -euo pipefail

fail() {
  printf '%s\n' "$1" >&2
  exit 1
}

repo_root=$(git rev-parse --show-toplevel)
cd -- "$repo_root"

command -v python3 >/dev/null || fail 'Chybí python3.'
command -v openssl >/dev/null || fail 'Chybí openssl.'
command -v helm >/dev/null || fail 'Chybí helm.'

python3 - <<'PY'
import json
from pathlib import Path

root = Path("eudiplo/config/sandbox")
main = json.loads((root / "presentation-mdoc-pid.json").read_text())
overask = json.loads((root / "presentation-mdoc-pid-overask.json").read_text())
key = json.loads((root / "key-chain-access.template.json").read_text())

assert main["id"] == "mdoc-pid-name"
assert main["allowUntrustedIssuers"] is False
assert main["allowOverasking"] is False
assert main["statusCheckMode"] == "strict"
assert main["accessKeyChainId"] == "eudiplo-access"
cred = main["dcql_query"]["credentials"][0]
assert cred["format"] == "mso_mdoc"
assert cred["meta"]["doctype_value"] == "eu.europa.ec.eudi.pid.1"
paths = [tuple(claim["path"]) for claim in cred["claims"]]
assert paths == [
    ("eu.europa.ec.eudi.pid.1", "given_name"),
    ("eu.europa.ec.eudi.pid.1", "family_name"),
]
url = cred["trusted_authorities"][0]["values"][0]["url"]
assert url == "https://trust.sandbox.walletmap.eu/PIDProviders.jwt"
assert "jwt" not in main.get("registration_cert", {})

over_paths = [tuple(claim["path"]) for claim in overask["dcql_query"]["credentials"][0]["claims"]]
assert ("eu.europa.ec.eudi.pid.1", "birth_date") in over_paths
assert overask["allowOverasking"] is False

assert key["id"] == "eudiplo-access"
assert key["usageType"] == "access"
assert "keyPem" not in key
assert "crt" not in key

blob = ""
for path in root.glob("*.json"):
    blob += path.read_text()
for needle in ("BEGIN PRIVATE", "BEGIN RSA PRIVATE", "eyJ"):
    assert needle not in blob, needle
print("Šablony etapy 06 neobsahují tajné hodnoty a žádají jen jméno a příjmení.")
PY

bash -n scripts/ci-stage06.sh
bash -n scripts/ci-stage06-verify.sh
python3 -m py_compile scripts/ci-stage06.py scripts/eudiplo-p12-to-import.py

workdir=$(mktemp -d)
cleanup() { rm -rf "$workdir"; }
trap cleanup EXIT
chmod 700 "$workdir"
export P12_PASSWORD
P12_PASSWORD=$(python3 - <<'PY'
import secrets
print(secrets.token_urlsafe(18))
PY
)
openssl req -new -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes \
  -keyout "$workdir/leaf.key" -out "$workdir/leaf.csr" \
  -subj "/CN=Wallet Sandbox EUDIPLO Access Test" >/dev/null 2>&1
openssl x509 -req -in "$workdir/leaf.csr" -signkey "$workdir/leaf.key" \
  -out "$workdir/leaf.crt" -days 2 >/dev/null 2>&1
openssl pkcs12 -export -inkey "$workdir/leaf.key" -in "$workdir/leaf.crt" \
  -out "$workdir/access.p12" -passout env:P12_PASSWORD >/dev/null
python3 scripts/eudiplo-p12-to-import.py --p12 "$workdir/access.p12" --out-dir "$workdir/import"
grep -q 'BEGIN PRIVATE KEY' "$workdir/import/key.pem"
grep -q 'BEGIN CERTIFICATE' "$workdir/import/chain.pem"
printf 'Převod PKCS#12 prošel bez výpisu tajných hodnot.\n'

bash scripts/helm-lint.sh eudiplo default edw-sbx
printf 'Lokální kontrola etapy 06 prošla.\n'
