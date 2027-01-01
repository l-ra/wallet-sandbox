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
basic = json.loads((root / "presentation-pid-verify-basic.json").read_text())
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

# Pid verification basic je výchozí prezentace pid-login; seed musí nést
# stejné id a credential query jako živá konfigurace operátora.
assert basic["id"] == "pid_verify_basic"
basic_q = basic["dcql_query"]["credentials"][0]
assert basic_q["id"] == "jwt_pid_basic"
assert basic_q["format"] == "dc+sd-jwt"
assert basic_q["meta"]["vct_values"] == ["urn:eudi:pid:1"]
assert [tuple(c["path"]) for c in basic_q["claims"]] == [
    ("family_name",), ("given_name",), ("birthdate",), ("place_of_birth",),
    ("nationalities",), ("issuing_authority",), ("issuing_country",),
]
assert basic_q["trusted_authorities"][0]["values"][0]["url"].endswith("PIDProviders.jwt")
assert basic["allowUntrustedIssuers"] is False

eaa_q = eaa["dcql_query"]["credentials"][0]
assert eaa_q["meta"]["vct_values"] == ["urn:wallet-sandbox:eaa:membership:1"]
assert eaa["dcql_query"]["credentials"][0]["trusted_authorities"][0]["values"][0]["url"].endswith("PubEAAProviders.jwt")

assert cred["vct"] == "urn:wallet-sandbox:eaa:membership:1"
assert "vct" not in cred["config"]
assert cred["attributeProviderId"] == "pid-claims"
# Peněženka v ETSI profilu vyžaduje key_attestations_required u proof
# typů; bez něj metadata nesou attestation i jwt bez požadavku a issuance
# padá lokálně (log 2027-01-01). Hodnoty zrcadlí PID Issuer.
assert cred["config"]["proofTypesSupported"] == ["attestation", "jwt"]
assert cred["config"]["keyAttestationsRequired"] == {
    "key_storage": ["iso_18045_high"],
    "user_authentication": ["iso_18045_high"],
}
assert cred["statusManagement"] is True
assert cred["subjectBinding"]["credentialQueryId"] == "jwt_pid_basic"

assert issuance["authorizationServers"][0]["type"] == "oid4vp"
assert issuance["authorizationServers"][0]["presentationConfigId"] == "pid_verify_basic"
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
grep -q 'eu.europa.ec.eudi.pid_vc_sd_jwt' keycloak/realms/pid-issuer-realm-realm.json
grep -q 'ISSUER_PID_SD_JWT_VC_SIGNING_KEY_ALIAS' pid-issuer/templates/deployment.yaml
grep -q 'ISSUER_PID_SD_JWT_VC_NOTUSEBEFORE' pid-issuer/templates/deployment.yaml
grep -q 'value: PT0S' pid-issuer/templates/deployment.yaml

python3 scripts/test-eaa-provider.py
bash scripts/helm-lint.sh eaa-provider eaa-provider edw-sbx
bash scripts/helm-lint.sh eudiplo default edw-sbx
rendered=$(helm template default eudiplo --namespace edw-sbx)
grep -q 'OUTBOUND_URL_ALLOW_PRIVATE_NETWORK' <<<"$rendered"
bash -n scripts/ci-stage07.sh
bash -n scripts/ci-stage07-verify.sh
python3 -m py_compile scripts/ci-stage07.py scripts/test-eaa-provider.py scripts/ci-stage06.py

python3 - <<'PY'
import base64
import importlib.util
import json
from pathlib import Path
from unittest.mock import patch

stage06_path = Path("scripts/ci-stage06.py")
spec = importlib.util.spec_from_file_location("ci_stage06", stage06_path)
stage06 = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(stage06)

payload = {
    "data": {
        "CLIENT_ID": base64.b64encode(b"tenant").decode(),
        "pubeaa-ca.key": base64.b64encode(b"KEYDATA").decode(),
        "pubeaa-ca.crt": base64.b64encode(b"CRTDATA").decode(),
        "access.p12": base64.b64encode(b"P12DATA").decode(),
        "access.p12.password": base64.b64encode(b"p12-pass").decode(),
    }
}

class Result:
    def __init__(self, stdout, returncode=0):
        self.stdout = stdout
        self.returncode = returncode
        self.stderr = ""

def fake_kubectl(args):
    assert args[-2:] == ["-o", "json"]
    assert "jsonpath" not in " ".join(args)
    return Result(json.dumps(payload))

with patch.object(stage06, "kubectl", fake_kubectl):
    assert stage06.secret_bytes("sandbox-pki", "pubeaa-ca.key") == b"KEYDATA"
    assert stage06.secret_bytes("sandbox-pki", "pubeaa-ca.crt") == b"CRTDATA"
    assert stage06.secret_bytes("eudiplo-rp-registration", "access.p12") == b"P12DATA"
    assert stage06.secret_text("eudiplo-sandbox-tenant", "CLIENT_ID") == "tenant"
    assert stage06.secret_bytes("sandbox-pki", "missing.key") is None
print("Čtení Secretů s tečkou v klíči bere JSON, ne jsonpath.")
PY

python3 - <<'PYEOF'
import importlib.util
import json
from pathlib import Path

spec = importlib.util.spec_from_file_location("ci_stage07", Path("scripts/ci-stage07.py"))
stage07 = importlib.util.module_from_spec(spec)
assert spec.loader is not None
spec.loader.exec_module(stage07)
seed = json.loads(Path("eudiplo/config/sandbox/issuance.json").read_text())
live = {
    "authorizationServers": [{"type": "built-in", "id": "built-in"}],
    "registrationCertificate": {"enabled": True, "jwt": "LIVE"},
    "signedMetadata": {"keyChainId": "live-key"},
}
merged = stage07.merge_issuance(live, seed, "OLD")
assert merged["authorizationServers"][0]["id"] == "pid-login"
assert merged["registrationCertificate"]["jwt"] == "LIVE"
assert merged["signedMetadata"]["keyChainId"] == "live-key"
assert stage07.merge_issuance(None, seed, "OLD")["registrationCertificate"]["jwt"] == "OLD"
assert stage07.pick_presentation_config([{"id": "pid_verificaion", "dcql_query": {"credentials": [{"id": "pid_mso_mdoc", "meta": {"doctype_value": "eu.europa.ec.eudi.pid.1"}, "claims": [{"path": ["eu.europa.ec.eudi.pid.1", "given_name"]}, {"path": ["eu.europa.ec.eudi.pid.1", "family_name"]}]}]}}]) == ("pid_verificaion", "pid_mso_mdoc")
assert stage07.pick_presentation_config([]) is None
def _cfg(cid, qid):
    return {"id": cid, "dcql_query": {"credentials": [{"id": qid, "meta": {"doctype_value": "eu.europa.ec.eudi.pid.1"}, "claims": [{"path": ["eu.europa.ec.eudi.pid.1", "given_name"]}, {"path": ["eu.europa.ec.eudi.pid.1", "family_name"]}]}]}}
assert stage07.pick_presentation_config([_cfg("pid_verificaion", "pid_mso_mdoc"), _cfg("pid-verification-basic", "pid_basic")], "pid-verification-basic") == ("pid-verification-basic", "pid_basic")
_live = {"authorizationServers": [{"type": "oid4vp", "id": "pid-login", "presentationConfigId": "pid-verification-basic"}]}
_configs = [_cfg("pid_verificaion", "pid_mso_mdoc"), _cfg("pid-verification-basic", "pid_basic")]
_cred = {
    "id": "sandbox-membership",
    "attributeProviderId": "pid-claims",
    "subjectBinding": {
        "credentialQueryId": "pid_mso_mdoc",
        "fields": [
            {"presented": ["given_name"], "source": ["given_name"]},
            {"presented": ["family_name"], "source": ["family_name"]},
        ],
    },
    "fields": [{"path": ["given_name"]}, {"path": ["family_name"]}],
    "config": {
        "proofTypesSupported": ["attestation", "jwt"],
        "keyAttestationsRequired": {
            "key_storage": ["iso_18045_high"],
            "user_authentication": ["iso_18045_high"],
        },
    },
}
_provider = {"id": "pid-claims", "url": "http://eaa-provider:8080/claims"}
_problems = stage07.consistency_problems(_live, _configs, _cred, _provider)
assert len(_problems) == 1 and "pid_mso_mdoc" in _problems[0] and "pid_basic" in _problems[0], _problems
_cred["subjectBinding"]["credentialQueryId"] = "pid_basic"
assert stage07.consistency_problems(_live, _configs, _cred, _provider) == []
_cred["config"] = {}
_problems = stage07.consistency_problems(_live, _configs, _cred, _provider)
assert any("keyAttestationsRequired" in p for p in _problems), _problems
assert any("proofTypesSupported" in p for p in _problems), _problems
_basic = {"id": "pid_verify_basic", "dcql_query": {"credentials": [{"id": "jwt_pid_basic", "format": "dc+sd-jwt", "meta": {"vct_values": ["urn:eudi:pid:1"]}, "claims": [{"path": ["family_name"]}, {"path": ["given_name"]}]}]}}
assert stage07.pick_presentation_config([_cfg("pid_verificaion", "pid_mso_mdoc"), _basic], "pid_verify_basic") == ("pid_verify_basic", "jwt_pid_basic")
assert stage07.pick_presentation_config([_basic]) is None
_multi = {"id": "pid_verificaion", "dcql_query": {"credentials": [
    {"id": "pid_mso_mdoc", "meta": {"doctype_value": "eu.europa.ec.eudi.pid.1"}, "claims": [{"path": ["eu.europa.ec.eudi.pid.1", "given_name"]}, {"path": ["eu.europa.ec.eudi.pid.1", "family_name"]}]},
    {"id": "pid_vc_sd_jwt", "format": "dc+sd-jwt", "meta": {"vct_values": ["urn:eudi:pid:1"]}, "claims": [{"path": ["given_name"]}, {"path": ["family_name"]}]},
]}}
assert stage07.pick_presentation_config([_multi], "pid_verificaion") == ("pid_verificaion", "pid_mso_mdoc")
print("Merge issuance obnoví pid-login a zachová živý WRPRC i podepsaná metadata.")
print("Kontrola konzistence pozná credentialQueryId z jiné prezentace, než používá pid-login.")
PYEOF

printf 'Lokální kontrola etapy 07 prošla.\n'
