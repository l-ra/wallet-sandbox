#!/usr/bin/env bash
# Lokální kontrola etapy 07 bez clusteru a bez výpisu tajných hodnot.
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
import json
from pathlib import Path

root = Path("eudiplo/config/sandbox")
sdjwt = json.loads((root / "presentation-sdjwt-pid.json").read_text())
eaa = json.loads((root / "presentation-eaa-membership.json").read_text())
cred = json.loads((root / "credential-eaa-membership.json").read_text())
issuance = json.loads((root / "issuance.json").read_text())
provider = json.loads((root / "attribute-provider-pid-claims.json").read_text())
attest = json.loads((root / "key-chain-attestation.template.json").read_text())

cred_q = sdjwt["dcql_query"]["credentials"][0]
assert cred_q["format"] == "dc+sd-jwt"
assert cred_q["meta"]["vct_values"] == ["urn:eudi:pid:1"]
assert [tuple(c["path"]) for c in cred_q["claims"]] == [("given_name",), ("family_name",)]
assert sdjwt["allowUntrustedIssuers"] is False

eaa_q = eaa["dcql_query"]["credentials"][0]
assert eaa_q["meta"]["vct_values"] == ["urn:wallet-sandbox:eaa:membership:1"]
assert eaa["dcql_query"]["credentials"][0]["trusted_authorities"][0]["values"][0]["url"].endswith("PubEAAProviders.jwt")

assert cred["config"]["vct"] == "urn:wallet-sandbox:eaa:membership:1"
assert cred["attributeProviderId"] == "pid-claims"
assert cred["statusManagement"] is True
assert cred["subjectBinding"]["credentialQueryId"] == "pid"

assert issuance["authorizationServers"][0]["type"] == "oid4vp"
assert issuance["authorizationServers"][0]["presentationConfigId"] == "mdoc-pid-name"
assert issuance["walletAttestationRequired"] is True
assert provider["url"] == "http://eaa-provider:8080/claims"
assert attest["type"] == "internalChain"
assert "keyPem" not in attest

blob = ""
for path in root.glob("*.json"):
    blob += path.read_text()
for needle in ("BEGIN PRIVATE", "BEGIN RSA PRIVATE"):
    assert needle not in blob, needle
print("Šablony etapy 07 pokrývají SD-JWT PID a testovací EAA bez tajných hodnot.")
PY

grep -q 'urn:eudi:pid:1' wallet/android/core-logic/src/sandbox/java/eu/europa/ec/corelogic/config/WalletCoreConfigImpl.kt || true
grep -q 'https://eudiplo-api.sandbox.walletmap.eu/issuers/sandbox' \
  wallet/android/core-logic/src/sandbox/java/eu/europa/ec/corelogic/config/WalletCoreConfigImpl.kt
grep -q 'eu.europa.ec.eudi.pid_vc_sd_jwt' keycloak/realms/pid-issuer-realm.json
grep -q 'ISSUER_PID_SD_JWT_VC_SIGNING_KEY_ALIAS' pid-issuer/templates/deployment.yaml

python3 scripts/test-eaa-provider.py
bash scripts/helm-lint.sh eaa-provider eaa-provider edw-sbx
bash scripts/helm-lint.sh eudiplo default edw-sbx
rendered=$(helm template default eudiplo --namespace edw-sbx)
grep -q 'OUTBOUND_URL_ALLOW_PRIVATE_NETWORK' <<<"$rendered"
bash -n scripts/ci-stage07.sh
bash -n scripts/ci-stage07-verify.sh
python3 -m py_compile scripts/ci-stage07.py scripts/test-eaa-provider.py
printf 'Lokální kontrola etapy 07 prošla.\n'
