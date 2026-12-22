#!/usr/bin/env bash
# Projede očekávané názvy GitHub secrets a variables.
# Hodnoty bere z prostředí nebo z výzvy.
# Přeskočí název, který v prostředí není a skript neběží na terminálu.
set -euo pipefail

script_dir=$(cd -- "$(dirname -- "$0")" && pwd)
secret_setter="$script_dir/gh-secret-set.sh"
variable_setter="$script_dir/gh-variable-set.sh"

secrets=(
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
  ANDROID_KEYSTORE_BASE64
  ANDROID_KEY_ALIAS
  ANDROID_KEY_PASSWORD
)

variables=(
  POSTGRES_NAMESPACE
  POSTGRES_STATEFULSET
  POSTGRES_CONTAINER
  MARIADB_NAMESPACE
  MARIADB_STATEFULSET
  MARIADB_CONTAINER
  MARIADB_ACCOUNT_HOST
)

if [[ ${1:-} == "-h" || ${1:-} == "--help" ]]; then
  printf 'Použití: %s\n' "${0##*/}"
  printf 'Nastaví GitHub secrets a variables uvedené v docs/github-secrets.md.\n'
  printf 'Hodnota každého názvu: stejnojmenná proměnná prostředí, jinak výzva na terminálu.\n'
  exit 0
fi

if [[ ! -x $secret_setter || ! -x $variable_setter ]]; then
  printf 'Chybí spustitelný gh-secret-set.sh nebo gh-variable-set.sh.\n' >&2
  exit 1
fi

offer() {
  local kind=$1 setter=$2 name=$3
  if [[ -n ${!name+x} && -n ${!name} ]]; then
    "$setter" "$name"
  elif [[ -t 0 ]]; then
    printf 'Nastavit %s %s? [y/N] ' "$kind" "$name" >&2
    IFS= read -r answer
    if [[ $answer == "y" || $answer == "Y" ]]; then
      "$setter" "$name"
    else
      printf 'Přeskočeno: %s\n' "$name"
    fi
  else
    printf 'Přeskočeno (není v prostředí): %s\n' "$name"
  fi
}

for name in "${secrets[@]}"; do
  offer secret "$secret_setter" "$name"
done
for name in "${variables[@]}"; do
  offer variable "$variable_setter" "$name"
done
