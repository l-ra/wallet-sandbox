#!/usr/bin/env bash
# Lokální kontrola etapy 08 bez clusteru a bez výpisu tajných hodnot.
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

python3 scripts/test-app-db-bootstrap.py
python3 -m py_compile scripts/ci-bootstrap-app-db.py scripts/ci-stage08.py
bash -n scripts/ci-stage08.sh
bash -n scripts/test-stage08.sh

python3 - <<'PY'
from pathlib import Path
import re

runbook = Path("docs/sandbox/08-runbook.md").read_text()
handover = Path("docs/sandbox/08-predavaci-test.md").read_text()
stage = Path("docs/sandbox/08-provozni-predani.md").read_text()
plan = Path("docs/plan.md").read_text()
versions = Path("docs/versions.md").read_text()
hosts = [
    "eudiplo.sandbox.walletmap.eu",
    "eudiplo-api.sandbox.walletmap.eu",
    "pid.sandbox.walletmap.eu",
    "idp.sandbox.walletmap.eu",
    "wallet-provider.sandbox.walletmap.eu",
    "rp-registry.sandbox.walletmap.eu",
    "rp-verifier.sandbox.walletmap.eu",
    "status.sandbox.walletmap.eu",
    "trust.sandbox.walletmap.eu",
]
blob = "\n".join((runbook, handover, stage))
for host in hosts:
    assert host in blob, host
assert "edw-sbx-restore" in runbook
assert "wallet_sandbox_restore_" in runbook
assert "edw-sbx" in runbook
assert "etapa 09" in plan.lower() or "Etapa 09" in plan
assert "přeskočen" in Path("docs/sandbox/09-xml-lotl.md").read_text()
assert "11.3.0" in versions
for needle in ("BEGIN PRIVATE", "BEGIN RSA PRIVATE", "password="):
    assert needle not in blob, needle
urls = re.findall(r"https://[A-Za-z0-9._:-]+", blob)
for url in urls:
    host = url.split("://", 1)[1]
    if host.endswith("sandbox.walletmap.eu") or host in {"github.com", "www.github.com"}:
        continue
    if "github.com" in host:
        continue
    raise SystemExit(f"Veřejná adresa mimo sandbox: {url}")
print("Runbook etapy 08 pokrývá veřejné sandboxové adresy a izolovanou obnovu.")
PY

rendered=$(helm template default eudiplo --namespace edw-sbx)
grep -q 'kind: Ingress' <<<"$rendered"
restore_render=$(helm template default eudiplo --namespace edw-sbx-restore --set ingress.enabled=false)
if grep -q 'kind: Ingress' <<<"$restore_render"; then
  fail 'Restore render EUDIPLO nesmí obsahovat Ingress.'
fi
bash scripts/helm-lint.sh eudiplo default edw-sbx
grep -q 'workflow_dispatch' .github/workflows/stage-08.yaml
if grep -q 'pull_request:' .github/workflows/stage-08.yaml; then
  fail 'Workflow etapy 08 se nesmí spouštět z pull requestu.'
fi
printf 'Lokální kontrola etapy 08 prošla.\n'
