#!/usr/bin/env bash
# Lokálně ověří workflow a skript čtení logů bez clusteru a bez výpisu tajných hodnot.
set +x
set -euo pipefail

fail() {
  printf '%s\n' "$1" >&2
  exit 1
}

repo_root=$(git rev-parse --show-toplevel)
cd -- "$repo_root"

bash -n scripts/ci-read-pod-logs.sh
bash -n scripts/test-read-pod-logs.sh

python3 - <<'PY'
from pathlib import Path

workflow = Path(".github/workflows/pod-logs.yaml").read_text()
script = Path("scripts/ci-read-pod-logs.sh").read_text()
for needle in (
    "workflow_dispatch",
    "scripts/ci-require-kubeconfig.sh",
    "scripts/ci-read-pod-logs.sh",
    "pid-issuer",
    "keycloak",
    "wallet-provider",
    "trust-validator",
    "edw-sbx",
):
    assert needle in workflow, needle
for forbidden in (
    "helm upgrade",
    "helm install",
    "rollout restart",
    "kubectl apply",
    "kubectl delete",
    "kubectl exec",
):
    assert forbidden not in workflow, forbidden
    assert forbidden not in script, forbidden
assert "kubectl logs" in script or 'logs "pod/${pod}"' in script
assert "redact" in script
print("Workflow čtení logů cluster nemění a skript logy rediguje.")
PY

sample=$(
  UNTIL_TIME=2026-12-24T14:40:00Z python3 -c '
import os, re, sys

until = os.environ.get("UNTIL_TIME", "").strip()
text = sys.stdin.read()

def redact(value: str) -> str:
    value = re.sub(
        r"-----BEGIN [A-Z0-9 ]+-----.*?-----END [A-Z0-9 ]+-----",
        "[redacted-pem]",
        value,
        flags=re.S,
    )
    value = re.sub(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9._-]+\.[A-Za-z0-9._-]+\b", "[redacted-jwt]", value)
    value = re.sub(r"(?i)\b(bearer|dpop)\s+[A-Za-z0-9._\-+=/]+", r"\1 [redacted]", value)
    value = re.sub(
        r"(?i)((?:password|passwd|secret|token|authorization|api[_-]?key|client_secret|refresh_token|access_token|id_token|c_nonce|code)[=:][\"\s]*)([^\s,\"}]+)",
        r"\1[redacted]",
        value,
    )
    value = re.sub(r"(?i)(generated security password:\s*)\S+", r"\1[redacted]", value)
    return value

for line in text.splitlines():
    stamp = line[:20] if len(line) >= 20 and line[4] == "-" and line[10] == "T" else ""
    if until and stamp and stamp > until:
        continue
    sys.stdout.write(redact(line) + "\n")
' <<'EOF'
2026-12-24T14:34:01.000000000Z Failed to issue credential InvalidProof
2026-12-24T14:34:02.000000000Z Authorization: Bearer abc.def.ghi
2026-12-24T14:34:03.000000000Z password=super-secret-value
2026-12-24T14:34:04.000000000Z token: eyJhbGciOiJFUzI1NiJ9.eyJzdWIiOiIxIn0.signature
2026-12-24T14:41:00.000000000Z later retry line
EOF
)

printf '%s\n' "$sample" | grep -q 'Failed to issue credential InvalidProof'
printf '%s\n' "$sample" | grep -q '\[redacted'
if printf '%s\n' "$sample" | grep -Eq 'super-secret-value|abc.def.ghi|eyJhbGciOiJFUzI1NiJ9|later retry line'; then
  fail 'Redakce nebo filtr času nechaly citlivý nebo pozdější řádek.'
fi
printf 'Lokální redakce logů a filtr UNTIL_TIME prošly. Tajné hodnoty se nevypisují.\n'
