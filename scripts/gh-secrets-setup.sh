#!/usr/bin/env bash
# Projede očekávané názvy GitHub secrets. Hodnoty bere z prostředí nebo z výzvy.
# Přeskočí název, který v prostředí není a skript neběží na terminálu.
set -euo pipefail

script_dir=$(cd -- "$(dirname -- "$0")" && pwd)
setter="$script_dir/gh-secret-set.sh"

names=(
  KUBECONFIG
  TARGET_SERVER_HOST
  TARGET_SERVER_USER
  TARGET_SERVER_SSH_KEY
  EUDIPLO_MASTER_SECRET
  EUDIPLO_AUTH_CLIENT_ID
  EUDIPLO_AUTH_CLIENT_SECRET
  POSTGRES_HOST
  POSTGRES_PORT
  POSTGRES_ADMIN_USER
  POSTGRES_ADMIN_PASSWORD
  POSTGRES_BOOTSTRAP_USER
  POSTGRES_BOOTSTRAP_PASSWORD
  MARIADB_HOST
  MARIADB_PORT
  MARIADB_ADMIN_USER
  MARIADB_ADMIN_PASSWORD
  MARIADB_BOOTSTRAP_USER
  MARIADB_BOOTSTRAP_PASSWORD
)

if [[ ${1:-} == "-h" || ${1:-} == "--help" ]]; then
  printf 'Použití: %s\n' "${0##*/}"
  printf 'Nastaví GitHub secrets uvedené v docs/github-secrets.md.\n'
  printf 'Hodnota každého názvu: stejnojmenná proměnná prostředí, jinak výzva na terminálu.\n'
  exit 0
fi

if [[ ! -x $setter ]]; then
  printf 'Chybí spustitelný %s.\n' "$setter" >&2
  exit 1
fi

for name in "${names[@]}"; do
  if [[ -n ${!name+x} && -n ${!name} ]]; then
    "$setter" "$name"
  elif [[ -t 0 ]]; then
    printf 'Nastavit %s? [y/N] ' "$name" >&2
    IFS= read -r answer
    if [[ $answer == "y" || $answer == "Y" ]]; then
      "$setter" "$name"
    else
      printf 'Přeskočeno: %s\n' "$name"
    fi
  else
    printf 'Přeskočeno (není v prostředí): %s\n' "$name"
  fi
done
