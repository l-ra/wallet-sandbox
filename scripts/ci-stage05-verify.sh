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

health_url="https://rp-verifier.sandbox.walletmap.eu/actuator/health"
health_ok=false
for attempt in 1 2 3 4 5 6; do
  body=$(curl --silent --show-error --max-time 30 "$health_url" || true)
  code=$(http_code "$health_url" || true)
  if [[ $code == 200 ]] && printf '%s' "$body" | python3 -c 'import json,sys; data=json.load(sys.stdin); assert data.get("status")=="UP"'; then
    printf 'HTTPS %s vrátilo 200 a status UP.\n' "$health_url"
    health_ok=true
    break
  fi
  sleep 10
done
if [[ $health_ok != true ]]; then
  fail "HTTPS $health_url nevrátilo 200 se statusem UP."
fi
root_code=$(http_code "https://rp-verifier.sandbox.walletmap.eu/" || true)
if [[ $root_code == 200 || $root_code == 307 || $root_code == 302 ]]; then
  printf 'HTTPS kořen verifieru odpověděl HTTP %s.\n' "$root_code"
else
  fail "HTTPS kořen verifieru nevrátilo očekávaný kód (HTTP ${root_code:-none})."
fi
code=$(http_code "https://rp-registry.sandbox.walletmap.eu/" || true)
if [[ $code == 200 || $code == 301 || $code == 302 ]]; then
  printf 'HTTPS registrátoru odpovědělo HTTP %s.\n' "$code"
  auth_url="https://rp-registry.sandbox.walletmap.eu/authentication"
  auth_body=$(curl --silent --show-error --max-time 30 "$auth_url" || true)
  auth_code=$(http_code "$auth_url" || true)
  if [[ $auth_code == 500 ]]; then
    fail "HTTPS $auth_url vrátilo 500; intended use registrátoru a verifieru se neshoduje."
  fi
  if [[ $auth_code == 200 || $auth_code == 301 || $auth_code == 302 || $auth_code == 303 || $auth_code == 307 ]]; then
    if [[ $auth_code == 200 ]] && ! printf '%s' "$auth_body" | python3 -c 'import json,sys; data=json.load(sys.stdin); url=data.get("QR_code_url",""); assert url.startswith("eudi-openid4vp://")'; then
      fail "HTTPS $auth_url nevrátilo výzvu peněženky."
    fi
    printf 'HTTPS %s vrátilo HTTP %s bez chyby intended use.\n' "$auth_url" "$auth_code"
  else
    fail "HTTPS $auth_url vrátilo neočekávaný kód HTTP ${auth_code:-none}."
  fi
else
  printf 'Registrátor na veřejném HTTPS zatím neodpovídá; instalace čeká na klientský P12 z EJBCA.\n'
fi
printf 'Veřejné HTTPS etapy 05 je ověřené v dostupném rozsahu.\n'
