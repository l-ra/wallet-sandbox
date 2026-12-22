#!/usr/bin/env bash
# Nastaví jednu GitHub variable přes gh. Hodnotu nedává na argv a nevypisuje ji.
set -euo pipefail

usage() {
  printf 'Použití: %s NÁZEV_VARIABLE\n' "${0##*/}" >&2
  printf 'Hodnota: proměnná prostředí stejného názvu, jinak výzva na terminálu.\n' >&2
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
  printf 'Neplatný název variable.\n' >&2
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
  printf 'Hodnota pro %s: ' "$name" >&2
  IFS= read -r value
else
  printf 'Chybí hodnota: nastavte proměnnou %s, nebo spusťte skript na terminálu.\n' "$name" >&2
  exit 1
fi

if [[ -z $value ]]; then
  printf 'Prázdná hodnota se neukládá.\n' >&2
  exit 1
fi

printf '%s' "$value" | gh variable set "$name" --repo "$repo"
printf 'Variable %s v %s je nastavená. Hodnota se nevypisuje.\n' "$name" "$repo"
