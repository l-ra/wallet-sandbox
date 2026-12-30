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
metadata=$(curl --silent --show-error --max-time 30 "https://eudiplo-api.sandbox.walletmap.eu/.well-known/openid-credential-issuer/issuers/sandbox" || true)
if [[ $metadata == *'"authorization_servers":["https://eudiplo-api.sandbox.walletmap.eu/issuers/sandbox/authorization-servers/pid-login"]'* ]]; then
  printf 'Issuer metadata EUDIPLO nesou oid4vp autorizační server pid-login.\n'
else
  fail 'Issuer metadata EUDIPLO nenesou oid4vp autorizační server pid-login; issuance by běžela bez prezentace PID.'
fi
printf 'Veřejné HTTPS etapy 07 je ověřené v dostupném rozsahu.\n'
