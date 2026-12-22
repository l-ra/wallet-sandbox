#!/usr/bin/env bash
# Připraví ověření mdoc PID v EUDIPLO. Tajné hodnoty nevypisuje.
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
command -v curl >/dev/null || fail 'Chybí curl.'
command -v openssl >/dev/null || fail 'Chybí openssl.'
command -v python3 >/dev/null || fail 'Chybí python3.'

if [[ -z $(kubectl -n "$namespace" get secret eudiplo-sandbox-tenant --ignore-not-found -o name) ]]; then
  fail 'Chybí Secret eudiplo-sandbox-tenant. Nejprve spusťte workflow eudiplo-accept.yaml.'
fi

python3 scripts/ci-stage06.py apply
printf 'Etapa 06 je připravená v dostupném rozsahu. Tajné hodnoty se nevypisují.\n'
