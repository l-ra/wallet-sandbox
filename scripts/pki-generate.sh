#!/usr/bin/env bash
# Vygeneruje nebo znovu použije sandboxovou PKI. Privátní klíče nevypisuje.
set -euo pipefail
set +x

repo_root=$(git rev-parse --show-toplevel)
cnf="$repo_root/pki/openssl.cnf"
pki_dir=${PKI_DIR:-"$HOME/.local/share/wallet-sandbox/pki"}

umask 077
mkdir -p "$pki_dir/private" "$pki_dir/public" "$pki_dir/csr"
chmod 0700 "$pki_dir" "$pki_dir/private"

have_key() {
  [[ -f $pki_dir/private/$1.key && -f $pki_dir/public/$1.crt ]]
}

gen_key() {
  local name=$1
  if [[ -f $pki_dir/private/$name.key ]]; then
    return 0
  fi
  openssl ecparam -name prime256v1 -genkey -noout -out "$pki_dir/private/$name.key"
  chmod 0600 "$pki_dir/private/$name.key"
}

issue_self() {
  local name=$1
  local cn=$2
  local days=$3
  gen_key "$name"
  if have_key "$name"; then
    return 0
  fi
  openssl req -new -x509 -key "$pki_dir/private/$name.key" -sha256 -days "$days" \
    -subj "/C=CZ/O=Wallet Sandbox/CN=$cn" \
    -config "$cnf" -extensions v3_root \
    -out "$pki_dir/public/$name.crt" >/dev/null 2>&1
}

issue_cert() {
  local name=$1
  local cn=$2
  local issuer=$3
  local days=$4
  local ext=$5
  local san=${6:-}
  gen_key "$name"
  if have_key "$name"; then
    return 0
  fi
  openssl req -new -key "$pki_dir/private/$name.key" -sha256 \
    -subj "/C=CZ/O=Wallet Sandbox/CN=$cn" \
    -out "$pki_dir/csr/$name.csr" >/dev/null 2>&1
  local extfile="$pki_dir/csr/$name.ext"
  {
    printf '[ v3_issued ]\n'
    case "$ext" in
      v3_intermediate)
        printf 'basicConstraints = critical, CA:TRUE, pathlen:0\n'
        printf 'keyUsage = critical, keyCertSign, cRLSign\n'
        ;;
      v3_access)
        printf 'basicConstraints = critical, CA:FALSE\n'
        printf 'keyUsage = critical, digitalSignature\n'
        printf 'extendedKeyUsage = clientAuth\n'
        ;;
      *)
        printf 'basicConstraints = critical, CA:FALSE\n'
        printf 'keyUsage = critical, digitalSignature\n'
        ;;
    esac
    printf 'subjectKeyIdentifier = hash\n'
    printf 'authorityKeyIdentifier = keyid:always,issuer\n'
    if [[ -n $san ]]; then
      printf 'subjectAltName = %s\n' "$san"
    fi
  } >"$extfile"
  openssl x509 -req -in "$pki_dir/csr/$name.csr" -sha256 -days "$days" \
    -CA "$pki_dir/public/$issuer.crt" -CAkey "$pki_dir/private/$issuer.key" -CAcreateserial \
    -extfile "$extfile" -extensions v3_issued \
    -out "$pki_dir/public/$name.crt" >/dev/null 2>&1
  rm -f "$extfile" "$pki_dir/csr/$name.csr"
}

issue_self root "Wallet Sandbox Root CA" 3650

issue_cert pid-ca "Wallet Sandbox PID Issuer CA" root 1825 v3_intermediate
issue_cert pid-status-ca "Wallet Sandbox PID Status CA" root 1825 v3_intermediate
issue_cert pid-issuer "Wallet Sandbox PID Issuer" pid-ca 825 v3_leaf
issue_cert pid-status "Wallet Sandbox PID Status" pid-status-ca 825 v3_leaf

issue_cert wrpac-ca "Wallet Sandbox WRPAC CA" root 1825 v3_intermediate
issue_cert wrpac-status-ca "Wallet Sandbox WRPAC Status CA" root 1825 v3_intermediate
issue_cert pid-access "Wallet Sandbox PID Issuer Access" wrpac-ca 825 v3_access "DNS:pid.sandbox.walletmap.eu,URI:urn:wallet-sandbox:pid-issuer"
issue_cert rp-verifier-access "Wallet Sandbox RP Verifier Access" wrpac-ca 825 v3_access "DNS:rp-verifier.sandbox.walletmap.eu,URI:urn:wallet-sandbox:rp-verifier"

issue_cert wrprc-ca "Wallet Sandbox WRPRC CA" root 1825 v3_intermediate
issue_cert wrprc-status-ca "Wallet Sandbox WRPRC Status CA" root 1825 v3_intermediate
issue_cert wrprc-signer "Wallet Sandbox WRPRC Signer" wrprc-ca 825 v3_leaf
issue_cert wrprc-status "Wallet Sandbox WRPRC Status" wrprc-status-ca 825 v3_leaf

issue_cert wallet-ca "Wallet Sandbox Wallet Provider CA" root 1825 v3_intermediate
issue_cert wallet-status-ca "Wallet Sandbox Wallet Status CA" root 1825 v3_intermediate
issue_cert wallet-provider "Wallet Sandbox Wallet Provider" wallet-ca 825 v3_leaf
issue_cert wallet-status "Wallet Sandbox Wallet Status" wallet-status-ca 825 v3_leaf

issue_cert pubeaa-ca "Wallet Sandbox Pub-EAA CA" root 1825 v3_intermediate
issue_cert pubeaa-status-ca "Wallet Sandbox Pub-EAA Status CA" root 1825 v3_intermediate

issue_cert lote-signer "Wallet Sandbox LoTE Signer" root 825 v3_leaf

# Veřejné PEM kopie pro publikaci a APK. Privátní klíče se nekopírují.
cp "$pki_dir/public/root.crt" "$pki_dir/public/root.pem"
cp "$pki_dir/public/lote-signer.crt" "$pki_dir/public/lote-signer.pem"
cp "$pki_dir/public/wallet-ca.crt" "$pki_dir/public/wallet-provider-ca.pem"
cp "$pki_dir/public/pid-ca.crt" "$pki_dir/public/pid-ca.pem"

printf 'PKI je v %s. Privátní klíče se nevypisují.\n' "$pki_dir"
