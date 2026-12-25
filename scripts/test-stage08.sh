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
python3 - <<'PY'
import importlib.util
from pathlib import Path
from unittest.mock import patch

spec = importlib.util.spec_from_file_location("ci_stage08", "scripts/ci-stage08.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

class Result:
    returncode = 0
    stdout = b""
    stderr = b""

with patch.object(mod.subprocess, "run", return_value=Result()) as run:
    mod.kubectl(["version"], stdin="secret\n", binary=True)
    kwargs = run.call_args.kwargs
    assert kwargs["input"] == b"secret\n"
    assert kwargs["text"] is False
print("Binární kubectl stdin se předá jako bajty.")
source = Path("scripts/ci-stage08.py").read_text()
assert "source.read_bytes()" in source
assert "source.read_text()" not in source.split("def restore_postgres", 1)[1].split("def backup", 1)[0]
print("Obnova databází čte dump jako bajty.")
assert "--clean --if-exists" in source
print("Dump PostgreSQL je opakovatelný přes --clean --if-exists.")
assert ".wallet-sandbox-restore" in source
assert "lost+found" in source
assert "index.html" in source
assert "[ ! -w " in source
assert "rm -f" in source
print("Obnova svazku rozbalí archiv mimo přípojný bod.")

import subprocess
import tempfile
from pathlib import Path as P

workdir = P(tempfile.mkdtemp())
src = workdir / "src"
src.mkdir()
(src / "service.db").write_bytes(b"sqlite")
(src / "uploads").mkdir()
(src / "uploads" / "a.txt").write_text("x")
(src / "lote.jwt").write_text("jwt")
(src / "index.html").write_text("from-backup")
archive = workdir / "data.tar"
subprocess.check_call(["tar", "-C", str(src), "-cf", str(archive), "."])
dest = workdir / "dest"
dest.mkdir()
(dest / "service.db").write_bytes(b"old")
(dest / "index.html").write_text("from-configmap")
(dest / "index.html").chmod(0o444)
(src / "secrets").mkdir()
(src / "secrets" / "server.storepasswd").write_text("new-store")
(src / "secrets" / "server.keystore").write_text("new-keystore")
(dest / "secrets").mkdir()
(dest / "secrets" / "server.storepasswd").write_text("old-store")
(dest / "secrets" / "server.storepasswd").chmod(0o400)
(dest / "secrets" / "server.keystore").write_text("old-keystore")
archive = workdir / "data.tar"
subprocess.check_call(["tar", "-C", str(src), "-cf", str(archive), "."])
restored = subprocess.run(["sh", "-c", mod.VOLUME_RESTORE_SCRIPT, "sh", str(dest)], input=archive.read_bytes(), capture_output=True)
assert restored.returncode == 0, restored.stderr
assert (dest / "service.db").read_bytes() == b"sqlite"
assert (dest / "uploads" / "a.txt").read_text() == "x"
assert (dest / "lote.jwt").read_text() == "jwt"
assert (dest / "secrets" / "server.storepasswd").read_text() == "new-store"
assert (dest / "secrets" / "server.keystore").read_text() == "new-keystore"
lote_src = workdir / "lote-src"
lote_src.mkdir()
stamp = lote_src / "..2026_12_22_21_02_59.3223962285"
stamp.mkdir()
(stamp / "PIDProviders.jwt").write_text("pid")
(stamp / "PubEAAProviders.jwt").write_text("eaa")
(lote_src / "..data").symlink_to(stamp.name)
(lote_src / "PIDProviders.jwt").symlink_to("..data/PIDProviders.jwt")
(lote_src / "PubEAAProviders.jwt").symlink_to("..data/PubEAAProviders.jwt")
lote_archive = workdir / "lote.tar"
subprocess.check_call(["tar", "-C", str(lote_src), "-cf", str(lote_archive), "."])
lote_dest = workdir / "lote-dest"
lote_dest.mkdir()
lote_restored = subprocess.run(
    ["sh", "-c", mod.VOLUME_RESTORE_SCRIPT, "sh", str(lote_dest)],
    input=lote_archive.read_bytes(),
    capture_output=True,
)
assert lote_restored.returncode == 0, lote_restored.stderr
assert (lote_dest / "PIDProviders.jwt").read_text() == "pid"
assert (lote_dest / "PubEAAProviders.jwt").read_text() == "eaa"
assert (lote_dest / "PIDProviders.jwt").is_symlink()
assert not (dest / ".wallet-sandbox-restore").exists()
import os
if not os.access(dest / "index.html", os.W_OK):
    assert (dest / "index.html").read_text() == "from-configmap"
print("Obnova svazku zkopíruje obsah z podadresáře cíle.")

class Detail:
    stderr = b"cp: can't create '/usr/share/nginx/html/index.html': Read-only file system\ncommand terminated with exit code 1\n"

assert "Read-only file system" in mod.command_detail(Detail())

class PathDetail:
    stderr = b"tar: ./keystore/secret: Cannot open: Permission denied\ncommand terminated with exit code 1\n"

assert "Permission denied" in mod.command_detail(PathDetail())
print("Chyba obnovy svazku bere vzdálený důvod, ne jen kód kubectl.")
PY
grep -q 'status-list-config' scripts/ci-stage08.sh
grep -q 'curl -fsS http://127.0.0.1:3000/health' scripts/ci-stage08.sh
if grep -q 'wget' scripts/ci-stage08.sh; then
  fail 'Ověření EUDIPLO v restore namespace nesmí volat wget; image má curl.'
fi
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
    "rozcestnik.sandbox.walletmap.eu",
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
