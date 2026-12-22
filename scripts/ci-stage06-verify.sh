#!/usr/bin/env bash
# Ověří veřejné HTTPS etapy 06. Na adresu Ingress nečeká. Tajné hodnoty nevypisuje.
set +x
set -euo pipefail

fail() {
  printf '%s\n' "$1" >&2
  exit 1
}

command -v curl >/dev/null || fail 'Chybí curl.'

http_code() {
  curl --silent --show-error --output /dev/null --write-out '%{http_code}' --max-time 30 "$1"
}

expect_ok() {
  local url=$1
  local attempt code
  for attempt in 1 2 3 4 5 6; do
    code=$(http_code "$url" || true)
    if [[ $code == 200 ]]; then
      printf 'HTTPS %s vrátilo 200.\n' "$url"
      return 0
    fi
    sleep 10
  done
  fail "HTTPS $url nevrátilo 200."
}

expect_ok "https://eudiplo.sandbox.walletmap.eu/"
expect_ok "https://eudiplo-api.sandbox.walletmap.eu/health"
code=$(http_code "https://trust.sandbox.walletmap.eu/PIDProviders.jwt" || true)
if [[ $code == 200 ]]; then
  printf 'HTTPS PIDProviders.jwt vrátilo 200.\n'
else
  printf 'PIDProviders.jwt zatím není veřejně dostupné; důvěra LoTE se doplní po publikaci etapy 03.\n'
fi
printf 'Veřejné HTTPS etapy 06 je ověřené v dostupném rozsahu.\n'
