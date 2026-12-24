#!/usr/bin/env bash
# Lokálně ověří URL Trust Validatoru v Gitu a ve workflow bez clusteru.
set +x
set -euo pipefail

fail() {
  printf '%s\n' "$1" >&2
  exit 1
}

repo_root=$(git rev-parse --show-toplevel)
cd -- "$repo_root"

python3 -m py_compile scripts/ci-trust-validator-url.py
bash -n scripts/test-trust-validator-url.sh

python3 - <<'PY'
import json
from pathlib import Path

realm = json.loads(Path("keycloak/realms/pid-issuer-realm-realm.json").read_text())
clients = {client["clientId"]: client for client in realm["clients"]}
url = clients["eudiw-abca"]["attributes"]["trustValidator.serviceUrl"]
assert url == "http://trust-validator:8080/trust", url

deployment = Path("pid-issuer/templates/deployment.yaml").read_text()
assert 'value: "http://trust-validator:8080/trust"' in deployment
assert 'value: "http://trust-validator:8080"' not in deployment

verifier = Path("rp-verifier/templates/deployment.yaml").read_text()
assert 'value: "http://trust-validator:8080/trust"' in verifier

workflow = Path(".github/workflows/helm-install.yaml").read_text()
script = Path("scripts/ci-trust-validator-url.py").read_text()
for needle in (
    "scripts/ci-trust-validator-url.py",
    "rollout status deployment/keycloak",
    "rollout status deployment/pid-issuer",
    "rollout status deployment/trust-validator",
    "scripts/ci-trust-validator-url.py trust-validator",
):
    assert needle in workflow, needle
for needle in (
    "http://trust-validator:8080/trust",
    "trustValidator.serviceUrl",
    "ISSUER_TRUST_SERVICE_URL",
    "ISSUER_PID_SD_JWT_VC_NOTUSEBEFORE",
    "PT0S",
    "POST /trust",
    "port-forward",
    "WalletProviderAttestation",
    "WalletOrKeyStorageStatus",
    "https://trust.sandbox.walletmap.eu/wallet-provider-ca.pem",
    "trust-validator",
):
    assert needle in script, needle
print("Git a workflow drží Trust Validator URL http://trust-validator:8080/trust.")
PY
