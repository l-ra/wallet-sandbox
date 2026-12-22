#!/usr/bin/env bash
# Ověří veřejné HTTPS etapy 07. Na adresu Ingress nečeká. Tajné hodnoty nevypisuje.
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

expect_ok "https://eudiplo-api.sandbox.walletmap.eu/health"
expect_ok "https://pid.sandbox.walletmap.eu/.well-known/openid-credential-issuer"
code=$(http_code "https://eudiplo-api.sandbox.walletmap.eu/.well-known/openid-credential-issuer/issuers/sandbox" || true)
if [[ $code == 200 ]]; then
  printf 'HTTPS issuer metadata EUDIPLO vrátilo 200.\n'
else
  printf 'Issuer metadata EUDIPLO zatím neodpovídají; konfigurace čeká na LoTE a registraci.\n'
fi
printf 'Veřejné HTTPS etapy 07 je ověřené v dostupném rozsahu.\n'
