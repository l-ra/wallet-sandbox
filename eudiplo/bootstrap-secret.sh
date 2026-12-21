#!/usr/bin/env bash
set -euo pipefail

cd -- "$(dirname -- "$0")"
kube=(kubectl --cache-dir "$PWD/.cache/kube")
namespace=eudiplo
secret=eudiplo-env

if [[ -z $("${kube[@]}" get namespace "$namespace" --ignore-not-found -o name) ]]; then
  "${kube[@]}" create namespace "$namespace"
fi
if [[ -n $("${kube[@]}" -n "$namespace" get secret "$secret" --ignore-not-found -o name) ]]; then
  printf 'Secret %s/%s již existuje; ponechávám beze změny.\n' "$namespace" "$secret"
  exit 0
fi

master=$(openssl rand -base64 48)
client=$(openssl rand -hex 32)
printf 'MASTER_SECRET=%s\nAUTH_CLIENT_ID=eudiplo-admin\nAUTH_CLIENT_SECRET=%s\n' "$master" "$client" |
  "${kube[@]}" -n "$namespace" create secret generic "$secret" --from-env-file=/dev/stdin
