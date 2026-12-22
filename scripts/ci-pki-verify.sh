#!/usr/bin/env bash
# Ověří veřejné LoTE přímými HTTPS requesty. Na adresu Ingress nečeká.
set +x
set -euo pipefail

fail() {
  printf '%s\n' "$1" >&2
  exit 1
}

host=${TRUST_HOST:-trust.sandbox.walletmap.eu}
command -v curl >/dev/null || fail 'Chybí curl.'
command -v openssl >/dev/null || fail 'Chybí openssl.'

verify_root=${RUNNER_TEMP:-$HOME/.cache}
mkdir -p "$verify_root"
workdir=$(mktemp -d "$verify_root/wallet-sandbox-lote-verify.XXXXXX")
cleanup() { rm -rf "$workdir"; }
trap cleanup EXIT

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

expect_ok "https://${host}/"
expect_ok "https://${host}/lote-signer.pem"
curl --silent --show-error --fail --max-time 30 "https://${host}/lote-signer.pem" >"$workdir/lote-signer.pem"
# OpenSSL 3 neumí číst veřejný klíč z PEM certifikátu přes dgst -verify.
openssl x509 -in "$workdir/lote-signer.pem" -pubkey -noout -out "$workdir/lote-signer.pub.pem"

for file in PIDProviders.jwt WRPACProviders.jwt WRPRCProviders.jwt WalletProviders.jwt PubEAAProviders.jwt; do
  expect_ok "https://${host}/${file}"
  curl --silent --show-error --fail --max-time 30 "https://${host}/${file}" >"$workdir/$file"
  python3 - "$workdir/$file" "$workdir/lote-signer.pub.pem" <<'PY'
import base64, json, pathlib, subprocess, sys, tempfile
jwt_path, pubkey_path = sys.argv[1:]
jws = pathlib.Path(jwt_path).read_text().strip()
parts = jws.split(".")
if len(parts) != 3:
    raise SystemExit(f"{jwt_path} není kompaktní JWS.")
header = json.loads(base64.urlsafe_b64decode(parts[0] + "=="))
if header.get("alg") != "ES256" or header.get("typ") != "trustlist+jwt":
    raise SystemExit(f"{jwt_path} má neočekávanou hlavičku.")
payload = json.loads(base64.urlsafe_b64decode(parts[1] + "=="))
info = payload["LoTE"]["ListAndSchemeInformation"]
if not info.get("LoTESequenceNumber") or not info.get("NextUpdate"):
    raise SystemExit(f"{jwt_path} nemá číslo vydání nebo NextUpdate.")
# Podpis ověří openssl přes veřejný klíč vytažený z certifikátu podepisovatele.
sig = base64.urlsafe_b64decode(parts[2] + "==")
# Převod IEEE P1363 na DER pro openssl.
if len(sig) != 64:
    raise SystemExit(f"{jwt_path} má neočekávanou délku podpisu.")
r = int.from_bytes(sig[:32], "big")
s = int.from_bytes(sig[32:], "big")
def der_int(n):
    b = n.to_bytes((n.bit_length() + 7) // 8 or 1, "big")
    if b[0] & 0x80:
        b = b"\x00" + b
    return b"\x02" + bytes([len(b)]) + b
body = der_int(r) + der_int(s)
der = b"\x30" + bytes([len(body)]) + body
with tempfile.NamedTemporaryFile() as sigfile, tempfile.NamedTemporaryFile() as datafile:
    sigfile.write(der); sigfile.flush()
    datafile.write(f"{parts[0]}.{parts[1]}".encode()); datafile.flush()
    subprocess.check_call(["openssl", "dgst", "-sha256", "-verify", pubkey_path, "-signature", sigfile.name, datafile.name], stdout=subprocess.DEVNULL)
print(f"{jwt_path} má platný podpis a použitelné údaje vydání.")
PY
done

printf 'Veřejné LoTE na %s odpovídají a podpisy sedí.\n' "$host"
