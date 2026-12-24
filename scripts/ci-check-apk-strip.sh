#!/usr/bin/env bash
# Ověří, že sandboxová APK obsahují čtyři ABI a stripped libpodofo.so.
# Tajné hodnoty nečte a nevypisuje.
set -euo pipefail

apk_dir=${1:-dist/apk}
ndk_ver=28.2.13676358
abis=(arm64-v8a armeabi-v7a x86 x86_64)

sdk_root=${ANDROID_HOME:-${ANDROID_SDK_ROOT:-}}
readelf_bin=
if [[ -n $sdk_root ]]; then
  candidate="$sdk_root/ndk/$ndk_ver/toolchains/llvm/prebuilt/linux-x86_64/bin/llvm-readelf"
  if [[ -x $candidate ]]; then
    readelf_bin=$candidate
  fi
fi
if [[ -z $readelf_bin ]]; then
  if command -v llvm-readelf >/dev/null 2>&1; then
    readelf_bin=$(command -v llvm-readelf)
  elif command -v readelf >/dev/null 2>&1; then
    readelf_bin=$(command -v readelf)
  else
    printf 'Chybí llvm-readelf i readelf; strip APK nelze ověřit.\n' >&2
    exit 1
  fi
fi

check_apk() {
  local apk=$1
  local tmp abi so listing
  test -f "$apk"
  tmp=$(mktemp -d)
  listing=$(unzip -Z1 "$apk")
  for abi in "${abis[@]}"; do
    if ! grep -qx "lib/${abi}/libpodofo.so" <<<"$listing"; then
      printf 'V %s chybí lib/%s/libpodofo.so.\n' "$apk" "$abi" >&2
      rm -rf "$tmp"
      exit 1
    fi
    unzip -qo "$apk" "lib/${abi}/libpodofo.so" -d "$tmp"
    so="$tmp/lib/${abi}/libpodofo.so"
    if "$readelf_bin" -S "$so" | grep -q '\.debug_info'; then
      printf 'V %s je lib/%s/libpodofo.so stále s .debug_info.\n' "$apk" "$abi" >&2
      rm -rf "$tmp"
      exit 1
    fi
    if ! file "$so" | grep -q 'stripped'; then
      printf 'V %s není lib/%s/libpodofo.so stripped.\n' "$apk" "$abi" >&2
      rm -rf "$tmp"
      exit 1
    fi
  done
  rm -rf "$tmp"
  printf 'APK %s má čtyři ABI a stripped libpodofo.so.\n' "$apk"
}

check_apk "$apk_dir/app-sandbox-debug.apk"
if [[ -f $apk_dir/app-sandbox-release.apk ]]; then
  check_apk "$apk_dir/app-sandbox-release.apk"
fi
