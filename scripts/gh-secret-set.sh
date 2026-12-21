#!/usr/bin/env bash
# Nastaví jeden GitHub secret přes gh. Hodnotu neobsahuje, nevypisuje a nedává na argv.
set -euo pipefail

usage() {
  printf 'Použití: %s NÁZEV_SECRETU\n' "${0##*/}" >&2
  printf 'Hodnota: proměnná prostředí stejného názvu, jinak výzva bez echa.\n' >&2
  exit 2
}

if [[ ${1:-} == "-h" || ${1:-} == "--help" ]]; then
  usage
fi
if [[ $# -ne 1 ]]; then
  usage
fi

name=$1
if [[ ! $name =~ ^[A-Za-z_][A-Za-z0-9_]*$ ]]; then
  printf 'Neplatný název secretu.\n' >&2
  exit 2
fi

if ! command -v gh >/dev/null 2>&1; then
  printf 'Chybí příkaz gh.\n' >&2
  exit 1
fi

repo=${GH_REPO:-}
if [[ -z $repo ]]; then
  repo=$(gh repo view --json nameWithOwner -q .nameWithOwner)
fi

value=""
cleanup() {
  value=""
  unset value || true
}
trap cleanup EXIT

if [[ -n ${!name+x} && -n ${!name} ]]; then
  value=${!name}
elif [[ -t 0 ]]; then
  printf 'Hodnota pro %s (nevypíše se): ' "$name" >&2
  IFS= read -r -s value
  printf '\n' >&2
else
  printf 'Chybí hodnota: nastavte proměnnou %s, nebo spusťte skript na terminálu.\n' "$name" >&2
  exit 1
fi

if [[ -z $value ]]; then
  printf 'Prázdná hodnota se neukládá.\n' >&2
  exit 1
fi

# stdin, ne --body: hodnota není v argv.
printf '%s' "$value" | gh secret set "$name" --repo "$repo"
printf 'Secret %s v %s je nastavený. Hodnota se nevypisuje.\n' "$name" "$repo"
