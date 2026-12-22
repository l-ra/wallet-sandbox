#!/usr/bin/env bash
# Vytvoří nebo ponechá Kubernetes Secret eudiplo-env. Hodnoty bere z prostředí, nevypisuje je.
set -euo pipefail

namespace=edw-sbx
secret=eudiplo-env

if [[ -z $(kubectl get namespace "$namespace" --ignore-not-found -o name) ]]; then
  kubectl create namespace "$namespace"
fi

if [[ -n $(kubectl -n "$namespace" get secret "$secret" --ignore-not-found -o name) ]]; then
  printf 'Secret %s/%s už existuje; ponechávám beze změny.\n' "$namespace" "$secret"
  exit 0
fi

if [[ -z ${EUDIPLO_MASTER_SECRET:-} || -z ${EUDIPLO_AUTH_CLIENT_ID:-} || -z ${EUDIPLO_AUTH_CLIENT_SECRET:-} ]]; then
  printf 'Secret %s/%s v clusteru není a chybí GitHub secrets EUDIPLO_MASTER_SECRET, EUDIPLO_AUTH_CLIENT_ID nebo EUDIPLO_AUTH_CLIENT_SECRET.\n' "$namespace" "$secret" >&2
  exit 1
fi

# Hodnoty jdou do clusteru přes stdin, ne přes argv a ne do logu.
printf 'MASTER_SECRET=%s\nAUTH_CLIENT_ID=%s\nAUTH_CLIENT_SECRET=%s\n' \
  "$EUDIPLO_MASTER_SECRET" "$EUDIPLO_AUTH_CLIENT_ID" "$EUDIPLO_AUTH_CLIENT_SECRET" |
  kubectl -n "$namespace" create secret generic "$secret" --from-env-file=/dev/stdin
printf 'Secret %s/%s je vytvořený. Hodnoty se nevypisují.\n' "$namespace" "$secret"
