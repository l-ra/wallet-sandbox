#!/usr/bin/env bash
# Přečte logy vybraných podů v namespace. Cluster nemění, služby nerestartuje
# a tajné hodnoty, tokeny, hesla ani klíče nevypisuje.
set +x
set -euo pipefail

fail() {
  printf '%s\n' "$1" >&2
  exit 1
}

namespace=${NAMESPACE:-edw-sbx}
since_time=${SINCE_TIME:-}
until_time=${UNTIL_TIME:-}
tail_lines=${TAIL_LINES:-400}
deployments=${DEPLOYMENTS:-"pid-issuer keycloak wallet-provider trust-validator"}

command -v kubectl >/dev/null || fail 'Chybí kubectl.'
command -v python3 >/dev/null || fail 'Chybí python3.'

if [[ ! $tail_lines =~ ^[0-9]+$ ]] || ((tail_lines < 1 || tail_lines > 5000)); then
  fail 'TAIL_LINES musí být celé číslo od 1 do 5000.'
fi

if [[ -n $since_time && ! $since_time =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$ ]]; then
  fail 'SINCE_TIME musí být UTC ve tvaru YYYY-MM-DDTHH:MM:SSZ.'
fi
if [[ -n $until_time && ! $until_time =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z$ ]]; then
  fail 'UNTIL_TIME musí být UTC ve tvaru YYYY-MM-DDTHH:MM:SSZ.'
fi

if ! kubectl get namespace "$namespace" >/dev/null; then
  fail "Namespace $namespace není dostupný."
fi
if ! kubectl -n "$namespace" auth can-i get pods >/dev/null; then
  fail "KUBECONFIG nemá oprávnění get pods v namespace $namespace."
fi
if ! kubectl -n "$namespace" auth can-i get pods/log >/dev/null; then
  fail "KUBECONFIG nemá oprávnění get pods/log v namespace $namespace."
fi

redact_and_filter() {
  python3 -c '
import os, re, sys

until = os.environ.get("UNTIL_TIME", "").strip()
log_filter = os.environ.get("LOG_FILTER", "").strip()
pattern = re.compile(log_filter, re.I) if log_filter else None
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
    value = re.sub(
        r"(?i)((?:family_name|given_name|birth_date|issuing_authority|issuing_country|hash_pid)[\"=:\s]+)([^\s,\"}]+)",
        r"\1[redacted]",
        value,
    )
    value = re.sub(r"\b[A-Za-z0-9+/=_-]{120,}\b", "[redacted-long]", value)
    return value

for line in text.splitlines():
    stamp = line[:20] if len(line) >= 20 and line[4] == "-" and line[10] == "T" else ""
    if until and stamp and stamp > until:
        continue
    if pattern and not pattern.search(line):
        continue
    sys.stdout.write(redact(line) + "\n")
'
}

printf 'Čtení logů v namespace %s. Cluster se nemění. Tajné hodnoty se nevypisují.\n' "$namespace"
if [[ -n $since_time ]]; then
  printf 'Okno od %s' "$since_time"
  if [[ -n $until_time ]]; then
    printf ' do %s' "$until_time"
  fi
  printf '.\n'
else
  printf 'Bez SINCE_TIME se čte posledních %s řádků.\n' "$tail_lines"
fi

found=0
for deploy in $deployments; do
  printf '\n== Deployment %s ==\n' "$deploy"
  if ! kubectl -n "$namespace" get "deployment/${deploy}" >/dev/null 2>&1; then
    printf 'Deployment %s v namespace %s není.\n' "$deploy" "$namespace"
    continue
  fi
  kubectl -n "$namespace" get "deployment/${deploy}" -o custom-columns='NAME:.metadata.name,READY:.status.readyReplicas,AVAILABLE:.status.availableReplicas,UPDATED:.status.updatedReplicas'
  mapfile -t pods < <(kubectl -n "$namespace" get pods -l "app.kubernetes.io/name=${deploy}" -o jsonpath='{range .items[*]}{.metadata.name}{"\n"}{end}')
  if [[ ${#pods[@]} -eq 0 || -z ${pods[0]:-} ]]; then
    printf 'Pro selektor app.kubernetes.io/name=%s nejsou pody.\n' "$deploy"
    continue
  fi
  for pod in "${pods[@]}"; do
    [[ -n $pod ]] || continue
    found=1
    kubectl -n "$namespace" get "pod/${pod}" -o custom-columns='NAME:.metadata.name,PHASE:.status.phase,RESTARTS:.status.containerStatuses[0].restartCount,START:.status.startTime'
    log_args=(logs "pod/${pod}" --all-containers --timestamps)
    if [[ -n $since_time ]]; then
      log_args+=(--since-time="$since_time")
    else
      log_args+=(--tail="$tail_lines")
    fi
    printf 'Logy podu %s:\n' "$pod"
    kubectl -n "$namespace" "${log_args[@]}" | redact_and_filter || true
    restarts=$(kubectl -n "$namespace" get "pod/${pod}" -o jsonpath='{.status.containerStatuses[0].restartCount}' || true)
    if [[ ${restarts:-0} =~ ^[1-9][0-9]*$ ]]; then
      printf 'Předchozí logy podu %s:\n' "$pod"
      kubectl -n "$namespace" logs "pod/${pod}" --all-containers --previous --timestamps --tail="$tail_lines" | redact_and_filter || true
    fi
  done
done

if [[ $found -eq 0 ]]; then
  fail 'Nenašel se žádný pod vybraných služeb.'
fi

printf '\nČtení logů doběhlo. Cluster se neměnil. Tajné hodnoty se nevypsaly.\n'
