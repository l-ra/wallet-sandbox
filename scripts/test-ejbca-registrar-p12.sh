#!/usr/bin/env bash
# Lokální kontrola automatizace klientského P12 bez clusteru a bez výpisu tajných hodnot.
set +x
set -euo pipefail

fail() {
  printf '%s\n' "$1" >&2
  exit 1
}

repo_root=$(git rev-parse --show-toplevel)
cd -- "$repo_root"

command -v python3 >/dev/null || fail 'Chybí python3.'
command -v bash >/dev/null || fail 'Chybí bash.'

bash -n scripts/ci-ejbca-registrar-p12.sh
bash -n scripts/ci-ejbca-registrar-p12-pod.sh
bash -n scripts/test-ejbca-registrar-p12.sh
python3 -m py_compile scripts/ci-ejbca-registrar-p12.py scripts/ci-stage05.py

python3 - <<'PY'
from pathlib import Path

files = [
    Path("scripts/ci-ejbca-registrar-p12.sh"),
    Path("scripts/ci-ejbca-registrar-p12-pod.sh"),
    Path("scripts/ci-ejbca-registrar-p12.py"),
    Path(".github/workflows/ejbca-registrar-p12.yaml"),
]
text = "\n".join(path.read_text() for path in files)
for needle in (
    "rp-registrar-ejbca",
    "rp-registrar-env",
    "client.p12",
    "management-ca.pem",
    "CLIENTP12_ARCHIVE_PASSWORD",
    "EJBCA_USERNAME",
    "EJBCA_PASSWORD",
    "PID Issuer CA - CZ 02",
    "WRPAC",
    "REST_CERTIFICATE_MANAGEMENT",
    "TLS_SETUP_ENABLED",
):
    assert needle in text, needle

workflow = Path(".github/workflows/ejbca-registrar-p12.yaml").read_text()
assert "workflow_dispatch:" in workflow
assert "helm upgrade" not in workflow
assert "rp-registrar rp-registrar" not in workflow
assert "stage-05.yaml" not in workflow

pod = Path("scripts/ci-ejbca-registrar-p12-pod.sh").read_text()
assert "findendentity" in pod
assert "set +x" in pod
assert "config protocols enable --name REST_CERTIFICATE_MANAGEMENT" in pod
assert "--protocol REST" not in pod
assert "ca init" in pod
assert "ca importprofiles" in pod
assert "TLS_SETUP_ENABLED=true" not in pod

runner = Path("scripts/ci-ejbca-registrar-p12.sh").read_text()
assert "helm upgrade" not in runner
assert "kubectl -n \"$namespace\" logs" not in runner
assert "set +x" in runner

for path in files:
    body = path.read_text()
    assert "echo \"$P12_PASSWORD\"" not in body
    assert "echo $P12_PASSWORD" not in body
    assert "print(password" not in body
print("Názvy Secretů, profilů a zákaz výpisu tajných hodnot sedí.")
PY

if command -v helm >/dev/null; then
  bash scripts/helm-lint.sh rp-registrar rp-registrar edw-sbx
  bash scripts/helm-lint.sh ejbca ejbca edw-sbx
  rendered=$(helm template rp-registrar rp-registrar --namespace edw-sbx)
  # Registrátor od issue #162 vydává přes access-ca a P12 nemountuje;
  # P12 workflow zatím slouží jen hub shimu UI registrátoru.
  grep -q 'ACCESS_CA_URL' <<<"$rendered"
  grep -q 'access-ca-auth' <<<"$rendered"
  rendered=$(helm template ejbca ejbca --namespace edw-sbx)
  grep -q 'TLS_SETUP_ENABLED' <<<"$rendered"
  grep -q 'simple' <<<"$rendered"
fi

printf 'Lokální kontrola automatizace klientského P12 prošla.\n'
