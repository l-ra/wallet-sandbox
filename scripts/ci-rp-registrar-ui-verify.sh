#!/usr/bin/env bash
# Po nasazení ověří veřejné HTTPS UI registrátoru přímým requestem.
set +x
set -euo pipefail

fail() {
  printf '%s\n' "$1" >&2
  exit 1
}

command -v curl >/dev/null || fail 'Chybí curl.'
base="https://registrator.sandbox.walletmap.eu"

for attempt in 1 2 3 4 5 6; do
  code=$(curl --silent --show-error --output /dev/null --write-out '%{http_code}' --max-time 30 "${base}/health" || true)
  if [[ $code == 200 ]]; then
    break
  fi
  if [[ $attempt == 6 ]]; then
    fail "HTTPS ${base}/health nevrátilo 200."
  fi
  sleep 10
done

curl --silent --show-error --fail --max-time 30 "${base}/" \
  | grep -q 'Registrátor RP' || fail 'Živá stránka nemá nadpis Registrátor RP.'
printf 'Veřejné HTTPS UI registrátoru odpovídá.\n'
