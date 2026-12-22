#!/usr/bin/env bash
# Při selhání rolloutu vypíše stav workloadu a ne-tajné logy. Secret, kubeconfig ani hesla nevypisuje.
set +x
set -euo pipefail

fail() {
  printf '%s\n' "$1" >&2
  exit 1
}

namespace=${1:-}
kind_name=${2:-}
[[ -n $namespace && -n $kind_name ]] || fail 'Použití: ci-rollout-diagnose.sh NAMESPACE KIND/NAME'
command -v kubectl >/dev/null || fail 'Chybí kubectl.'

redact() {
  # Logy aplikace mohou obsahovat výchozí vygenerované heslo Spring Security nebo jiné hodnoty.
  sed -E \
    -e 's/(generated security password: ).*/\1[redacted]/I' \
    -e 's/((password|passwd|secret|token|authorization)[=:][[:space:]]*)[^[:space:]]+/\1[redacted]/Ig'
}

name=${kind_name#*/}
selector="app.kubernetes.io/name=${name}"

printf 'Diagnostika rolloutu %s/%s v namespace %s. Tajné hodnoty se nevypisují.\n' "$namespace" "$kind_name" "$namespace"
kubectl -n "$namespace" get "$kind_name" -o wide || true
kubectl -n "$namespace" get pods -l "$selector" -o wide || true
kubectl -n "$namespace" describe "$kind_name" | redact || true

mapfile -t pods < <(kubectl -n "$namespace" get pods -l "$selector" -o jsonpath='{range .items[*]}{.metadata.name}{"\n"}{end}')
if [[ ${#pods[@]} -eq 0 || -z ${pods[0]:-} ]]; then
  printf 'Pro selektor %s nejsou pody.\n' "$selector"
else
  for pod in "${pods[@]}"; do
    [[ -n $pod ]] || continue
    printf 'Popis podu %s:\n' "$pod"
    kubectl -n "$namespace" describe "pod/${pod}" | redact || true
    printf 'Logy podu %s:\n' "$pod"
    kubectl -n "$namespace" logs "pod/${pod}" --all-containers --tail=200 | redact || true
    printf 'Předchozí logy podu %s:\n' "$pod"
    kubectl -n "$namespace" logs "pod/${pod}" --all-containers --previous --tail=200 | redact || true
  done
fi

printf 'Události namespace %s:\n' "$namespace"
kubectl -n "$namespace" get events --sort-by=.lastTimestamp | redact || true
