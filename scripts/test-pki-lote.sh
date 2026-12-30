#!/usr/bin/env bash
# Lokální zkouška PKI a LoTE bez clusteru. Privátní klíče nevypisuje.
set -euo pipefail
set +x

repo_root=$(git rev-parse --show-toplevel)
cd -- "$repo_root"

mkdir -p "$HOME/.cache"
workdir=$(mktemp -d "$HOME/.cache/wallet-sandbox-pki-lote.XXXXXX")
cleanup() {
  rm -rf "$workdir"
}
trap cleanup EXIT

export PKI_DIR="$workdir/pki"
export LOTE_OUT="$workdir/publish"
export LOTE_SEQUENCE=1

bash scripts/pki-generate.sh >/dev/null
# Druhý běh nesmí přepsat existující klíče.
root_sum=$(sha256sum "$PKI_DIR/private/root.key" | awk '{print $1}')
bash scripts/pki-generate.sh >/dev/null
root_sum_again=$(sha256sum "$PKI_DIR/private/root.key" | awk '{print $1}')
if [[ $root_sum != "$root_sum_again" ]]; then
  printf 'Opakované generování změnilo kořenový klíč.\n' >&2
  exit 1
fi

if [[ ! -f lote/package-lock.json ]]; then
  printf 'Chybí lote/package-lock.json.\n' >&2
  exit 1
fi
npm ci --prefix lote --silent
node lote/generate.mjs >/dev/null
node lote/verify.mjs

# WRPACProviders bez EJBCA certifikátů má jen bootstrap entitu; s nimi druhou
# entitu EJBCA CA s oběma certifikáty v Issuance i Revocation (issue #102).
wrpac_entities() {
  python3 - "$LOTE_OUT/WRPACProviders.jwt" <<'PY'
import base64, json, pathlib, sys
payload = pathlib.Path(sys.argv[1]).read_text().strip().split(".")[1]
payload += "=" * (-len(payload) % 4)
lote = json.loads(base64.urlsafe_b64decode(payload))["LoTE"]
entities = lote["TrustedEntitiesList"]
print(len(entities))
for entity in entities:
    names = [n["value"] for n in entity["TrustedEntityInformation"]["TEName"]]
    counts = [len(s["ServiceInformation"]["ServiceDigitalIdentity"]["X509Certificates"])
              for s in entity["TrustedEntityServices"]]
    print(names[0], *counts)
PY
}
if [[ $(wrpac_entities | head -n 1) != 1 ]]; then
  printf 'WRPACProviders bez EJBCA certifikátů nemá právě jednu entitu.\n' >&2
  exit 1
fi
for name in ejbca-cz-ca ejbca-eu-ca; do
  openssl req -x509 -newkey rsa:2048 -nodes -keyout "$workdir/$name.key" \
    -out "$PKI_DIR/public/$name.crt" -days 2 \
    -subj "/C=CZ/O=Wallet Sandbox/CN=Test $name" \
    -addext 'basicConstraints=critical,CA:TRUE' >/dev/null 2>&1
done
node lote/generate.mjs >/dev/null
node lote/verify.mjs
entities=$(wrpac_entities)
if [[ $(printf '%s\n' "$entities" | head -n 1) != 2 ]] \
  || ! printf '%s\n' "$entities" | grep -qx 'Wallet Sandbox EJBCA WRPAC CA 2 2'; then
  printf 'WRPACProviders s EJBCA certifikáty nemá druhou entitu s oběma certifikáty.\n' >&2
  exit 1
fi
rm -f "$PKI_DIR/public/ejbca-cz-ca.crt" "$PKI_DIR/public/ejbca-eu-ca.crt"

# S certifikátem access-ca má WRPACProviders druhou entitu Wallet Sandbox
# Access CA s jedním certifikátem v Issuance i Revocation (issue #162).
openssl req -x509 -newkey rsa:2048 -nodes -keyout "$workdir/access-ca.key" \
  -out "$PKI_DIR/public/access-ca.crt" -days 2 \
  -subj "/C=CZ/O=Wallet Sandbox/CN=Wallet Sandbox Access CA" \
  -addext 'basicConstraints=critical,CA:TRUE' >/dev/null 2>&1
node lote/generate.mjs >/dev/null
node lote/verify.mjs
entities=$(wrpac_entities)
if [[ $(printf '%s\n' "$entities" | head -n 1) != 2 ]] \
  || ! printf '%s\n' "$entities" | grep -qx 'Wallet Sandbox Access CA 1 1'; then
  printf 'WRPACProviders s certifikátem access-ca nemá druhou entitu access-ca.\n' >&2
  exit 1
fi
rm -f "$PKI_DIR/public/access-ca.crt"
node lote/generate.mjs >/dev/null
node lote/verify.mjs

# PubEAAProviders má vedle Pub-EAA Providera i entitu PID Issueru, protože
# mDL a learning credential podepisuje list pod PID Issuer CA; bez ní by
# peněženka řetěz těchto Pub-EAA proti LoTE neověřila.
pubeaa_entities=$(python3 - "$LOTE_OUT/PubEAAProviders.jwt" <<'PY'
import base64, json, pathlib, sys
payload = pathlib.Path(sys.argv[1]).read_text().strip().split(".")[1]
payload += "=" * (-len(payload) % 4)
lote = json.loads(base64.urlsafe_b64decode(payload))["LoTE"]
entities = lote["TrustedEntitiesList"]
print(len(entities))
for entity in entities:
    names = [n["value"] for n in entity["TrustedEntityInformation"]["TEName"]]
    types = [s["ServiceInformation"]["ServiceTypeIdentifier"].rsplit("/", 1)[-1]
             for s in entity["TrustedEntityServices"]]
    print(names[0], *types)
PY
)
if [[ $(printf '%s\n' "$pubeaa_entities" | head -n 1) != 2 ]] \
  || ! printf '%s\n' "$pubeaa_entities" | grep -qx 'Wallet Sandbox PID Issuer Issuance Revocation'; then
  printf 'PubEAAProviders nemá entitu PID Issueru s Issuance a Revocation.\n' >&2
  exit 1
fi

# Cizí podepisovatel nesmí ověřit sandboxový seznam.
foreign="$workdir/foreign"
mkdir -p "$foreign/public"
openssl ecparam -name prime256v1 -genkey -noout -out "$foreign/foreign.key"
openssl req -new -x509 -key "$foreign/foreign.key" -sha256 -days 2 \
  -subj "/C=CZ/O=Foreign/CN=Foreign LoTE" -out "$foreign/public/lote-signer.pem"
if PKI_DIR="$foreign" LOTE_OUT="$LOTE_OUT" node lote/verify.mjs >/dev/null 2>&1; then
  printf 'Cizí certifikát neměl ověřit sandboxový podpis.\n' >&2
  exit 1
fi

# Truststore přijme Wallet Provider CA i Wallet Status CA.
pass=$(openssl rand -hex 16)
keytool -importcert -noprompt -alias wallet-ca \
  -file "$PKI_DIR/public/wallet-ca.crt" \
  -keystore "$workdir/truststore.jks" -storetype JKS -storepass "$pass" >/dev/null
keytool -importcert -noprompt -alias wallet-status-ca \
  -file "$PKI_DIR/public/wallet-status-ca.crt" \
  -keystore "$workdir/truststore.jks" -storetype JKS -storepass "$pass" >/dev/null
keytool -list -keystore "$workdir/truststore.jks" -storepass "$pass" | grep -q wallet-ca
keytool -list -keystore "$workdir/truststore.jks" -storepass "$pass" | grep -q wallet-status-ca
openssl verify -partial_chain -CAfile "$PKI_DIR/public/wallet-status-ca.crt" "$PKI_DIR/public/wallet-status.crt" >/dev/null

# Přístupové certifikáty mají očekávané SAN.
openssl x509 -in "$PKI_DIR/public/pid-access.crt" -noout -text | grep -q 'DNS:pid.sandbox.walletmap.eu'
openssl x509 -in "$PKI_DIR/public/rp-verifier-access.crt" -noout -text | grep -q 'DNS:rp-verifier.sandbox.walletmap.eu'

# OpenSSL 3 ověří podpis jen proti veřejnému klíči vytaženému z certifikátu.
openssl x509 -in "$PKI_DIR/public/lote-signer.pem" -pubkey -noout -out "$workdir/lote-signer.pub.pem"
grep -q 'BEGIN PUBLIC KEY' "$workdir/lote-signer.pub.pem"
printf 'lote-verify' >"$workdir/lote-verify.txt"
openssl dgst -sha256 -sign "$PKI_DIR/private/lote-signer.key" -out "$workdir/lote-verify.sig" "$workdir/lote-verify.txt"
openssl dgst -sha256 -verify "$workdir/lote-signer.pub.pem" -signature "$workdir/lote-verify.sig" "$workdir/lote-verify.txt" >/dev/null
bash -n scripts/ci-pki-verify.sh
bash -n scripts/ci-pki-lote.sh
bash -n scripts/ci-rollout-diagnose.sh

printf 'Lokální PKI a LoTE prošly.\n'
