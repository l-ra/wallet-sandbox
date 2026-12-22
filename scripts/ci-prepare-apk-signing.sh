#!/usr/bin/env bash
# Připraví podpisový keystore z GitHub secrets. Klíč negeneruje a hodnoty nevypisuje.
set -euo pipefail

out=${GITHUB_OUTPUT:-}
ready=false
root=$(git rev-parse --show-toplevel)
keystore="$root/wallet/android/sign"

if [[ -z ${ANDROID_KEYSTORE_BASE64:-} || -z ${ANDROID_KEY_ALIAS:-} || -z ${ANDROID_KEY_PASSWORD:-} ]]; then
  printf 'Chybí GitHub secrets ANDROID_KEYSTORE_BASE64, ANDROID_KEY_ALIAS nebo ANDROID_KEY_PASSWORD; podepsané APK se nesestaví a klíč se nevytváří.\n'
else
  umask 077
  printf '%s' "$ANDROID_KEYSTORE_BASE64" | base64 -d >"$keystore"
  ready=true
  printf 'Podpisový keystore je připravený v souboru sign; obsah se nevypisuje.\n'
fi

if [[ -n $out ]]; then
  printf 'ready=%s\n' "$ready" >>"$out"
fi
