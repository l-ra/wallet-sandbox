#!/usr/bin/env bash
# Připraví SD-JWT PID a testovací EAA. Tajné hodnoty nevypisuje.
set +x
set -euo pipefail

fail() {
  printf '%s\n' "$1" >&2
  exit 1
}

namespace=${NAMESPACE:-edw-sbx}
repo_root=$(git rev-parse --show-toplevel)
cd -- "$repo_root"

command -v kubectl >/dev/null || fail 'Chybí kubectl.'
command -v helm >/dev/null || fail 'Chybí helm.'
command -v python3 >/dev/null || fail 'Chybí python3.'

if [[ -z $(kubectl -n "$namespace" get secret eudiplo-sandbox-tenant --ignore-not-found -o name) ]]; then
  fail 'Chybí Secret eudiplo-sandbox-tenant. Nejprve spusťte workflow eudiplo-accept.yaml.'
fi
if [[ -z $(kubectl -n "$namespace" get secret sandbox-pki --ignore-not-found -o name) ]]; then
  fail 'Chybí Secret sandbox-pki. Nejprve spusťte workflow etapy 03.'
fi

helm upgrade --install eaa-provider eaa-provider --namespace "$namespace"
kubectl -n "$namespace" rollout status deployment/eaa-provider --timeout=5m
helm upgrade --install default eudiplo --namespace "$namespace"
kubectl -n "$namespace" rollout status deployment/eudiplo-api --timeout=5m

python3 scripts/ci-stage07.py
printf 'Etapa 07 je připravená v dostupném rozsahu. Tajné hodnoty se nevypisují.\n'
