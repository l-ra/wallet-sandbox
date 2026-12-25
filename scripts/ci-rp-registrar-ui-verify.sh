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

workdir="${HOME}/.cache/wallet-sandbox-rp-registrar-ui"
mkdir -p "$workdir"
curl --silent --show-error --fail --max-time 30 "${base}/" -o "${workdir}/index.html"
grep -q 'wallet sandbox' "${workdir}/index.html" || fail 'Živá stránka nemá očekávaný nadpis.'
printf 'Veřejné HTTPS UI registrátoru odpovídá.\n'
