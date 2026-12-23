#!/usr/bin/env bash
# Ověří veřejné HTTPS etapy 04. Na adresu Ingress nečeká. Tajné hodnoty nevypisuje.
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

expect_not_public() {
  local url=$1
  local code
  code=$(http_code "$url" || true)
  if [[ $code == 200 ]]; then
    fail "Veřejná cesta $url nemá být dostupná bez omezení."
  fi
  printf 'HTTPS %s není veřejně otevřené (HTTP %s).\n' "$url" "$code"
}

expect_ok "https://idp.sandbox.walletmap.eu/realms/pid-issuer-realm/.well-known/openid-configuration"
expect_ok "https://pid.sandbox.walletmap.eu/.well-known/openid-credential-issuer"

wallet_ok=false
for url in \
  "https://wallet-provider.sandbox.walletmap.eu/swagger" \
  "https://wallet-provider.sandbox.walletmap.eu/"; do
  code=$(http_code "$url" || true)
  if [[ $code == 200 || $code == 404 ]]; then
    printf 'HTTPS %s odpovědělo HTTP %s.\n' "$url" "$code"
    wallet_ok=true
    break
  fi
done
if [[ $wallet_ok != true ]]; then
  fail 'Wallet Provider na veřejném HTTPS neodpověděl.'
fi
expect_not_public "https://status.sandbox.walletmap.eu/token_status_list/take"

body=$(curl --silent --show-error --max-time 30 "https://idp.sandbox.walletmap.eu/realms/pid-issuer-realm/.well-known/openid-configuration")
printf '%s' "$body" | python3 -c 'import json,sys; data=json.load(sys.stdin); assert "challenge_endpoint" in data, "chybi challenge_endpoint"; assert data.get("issuer","").startswith("https://idp.sandbox.walletmap.eu/")'
printf 'OIDC metadata Keycloaku obsahují challenge_endpoint.\n'

issuer=$(curl --silent --show-error --max-time 30 -H 'Accept: application/json' "https://pid.sandbox.walletmap.eu/.well-known/openid-credential-issuer")
printf '%s' "$issuer" | python3 -c '
import base64, json, sys
raw = sys.stdin.read().strip()
if raw.startswith("{"):
    data = json.loads(raw)
else:
    payload = raw.split(".")[1]
    payload += "=" * (-len(payload) % 4)
    data = json.loads(base64.urlsafe_b64decode(payload))
assert data.get("credential_issuer") == "https://pid.sandbox.walletmap.eu"
'
printf 'Metadata PID Issueru uvádějí sandboxové issuer ID.\n'
printf 'Veřejné HTTPS etapy 04 je ověřené.\n'
