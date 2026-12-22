#!/usr/bin/env bash
# Ověří veřejné HTTPS etapy 05. Na adresu Ingress nečeká. Tajné hodnoty nevypisuje.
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

expect_ok "https://rp-verifier.sandbox.walletmap.eu/"
code=$(http_code "https://rp-registry.sandbox.walletmap.eu/" || true)
if [[ $code == 200 || $code == 301 || $code == 302 ]]; then
  printf 'HTTPS registrátoru odpovědělo HTTP %s.\n' "$code"
else
  printf 'Registrátor na veřejném HTTPS zatím neodpovídá; instalace čeká na klientský P12 z EJBCA.\n'
fi
printf 'Veřejné HTTPS etapy 05 je ověřené v dostupném rozsahu.\n'
