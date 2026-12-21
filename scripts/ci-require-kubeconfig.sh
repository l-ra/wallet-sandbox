#!/usr/bin/env bash
# Zapíše KUBECONFIG ze secretu do souboru. Hodnotu nevypisuje.
# Bez hodnoty nastaví output ready=false a skončí úspěchem (cluster se nemění).
set -euo pipefail

out=${GITHUB_OUTPUT:-}
ready=false

if [[ -z ${KUBECONFIG_CONTENT:-} ]]; then
  printf 'GitHub secret KUBECONFIG není nastavený; cluster se nemění.\n'
else
  kubeconfig_path=${RUNNER_TEMP:-/tmp}/kubeconfig
  umask 077
  printf '%s\n' "$KUBECONFIG_CONTENT" >"$kubeconfig_path"
  printf 'KUBECONFIG=%s\n' "$kubeconfig_path" >>"${GITHUB_ENV:-/dev/null}"
  ready=true
  printf 'Kubeconfig je připravený v souboru; obsah se nevypisuje.\n'
fi

if [[ -n $out ]]; then
  printf 'ready=%s\n' "$ready" >>"$out"
fi
