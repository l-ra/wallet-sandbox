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

metadata_jwt=$(curl --silent --show-error --max-time 30 -H 'Accept: application/jwt' "https://pid.sandbox.walletmap.eu/.well-known/openid-credential-issuer")
wrpac_jwt=$(curl --silent --show-error --max-time 30 "https://trust.sandbox.walletmap.eu/WRPACProviders.jwt")
python3 -c '
import base64, json, subprocess, sys, tempfile
from pathlib import Path

def b64url(part: str) -> bytes:
    part += "=" * (-len(part) % 4)
    return base64.urlsafe_b64decode(part)

def pem_from_b64(value: str) -> str:
    der = base64.b64decode(value)
    body = base64.b64encode(der).decode("ascii")
    lines = "\n".join(body[i:i + 64] for i in range(0, len(body), 64))
    return f"-----BEGIN CERTIFICATE-----\n{lines}\n-----END CERTIFICATE-----\n"

metadata_jwt = sys.argv[1].strip()
wrpac_jwt = sys.argv[2].strip()
header = json.loads(b64url(metadata_jwt.split(".")[0]))
x5c = header.get("x5c") or []
assert len(x5c) == 1, f"metadata x5c length {len(x5c)}"
lote = json.loads(b64url(wrpac_jwt.split(".")[1]))["LoTE"]
# Všechny vydavatelské CA z LoTE: bootstrap WRPAC CA i podřízená
# Access CA. List PID Issueru může být pod kteroukoli z nich, proto se
# ověřuje proti celému svazku jako trust anchorům (partial chain).
ca_values = []
for entity in lote.get("TrustedEntitiesList") or []:
    for service in entity.get("TrustedEntityServices") or []:
        info = service.get("ServiceInformation") or {}
        if info.get("ServiceTypeIdentifier") == "http://uri.etsi.org/19602/SvcType/WRPAC/Issuance":
            certs = ((info.get("ServiceDigitalIdentity") or {}).get("X509Certificates") or [])
            ca_values.extend(cert["val"] for cert in certs if cert.get("val"))
assert ca_values, "WRPAC Issuance CA missing"
with tempfile.TemporaryDirectory() as tmp:
    leaf = Path(tmp) / "leaf.pem"
    ca = Path(tmp) / "ca.pem"
    leaf.write_text(pem_from_b64(x5c[0]))
    ca.write_text("".join(pem_from_b64(value) for value in ca_values))
    verified = subprocess.run(
        ["openssl", "verify", "-partial_chain", "-CAfile", str(ca), str(leaf)],
        capture_output=True,
        text=True,
    )
    assert verified.returncode == 0, "leaf does not validate against WRPACProviders LoTE CAs"
print("Podepsaná metadata PID Issueru mají x5c délky 1 a list ověřuje některá CA z LoTE WRPACProviders.")
' "$metadata_jwt" "$wrpac_jwt"
printf 'Veřejné HTTPS etapy 04 je ověřené.\n'
