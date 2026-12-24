#!/usr/bin/env bash
# Lokálně ověří Wallet Status list, oddělený podpis stavových seznamů a workflow bez clusteru.
set +x
set -euo pipefail

fail() {
  printf '%s\n' "$1" >&2
  exit 1
}

repo_root=$(git rev-parse --show-toplevel)
cd -- "$repo_root"

command -v python3 >/dev/null || fail 'Chybí python3.'
command -v openssl >/dev/null || fail 'Chybí openssl.'
command -v helm >/dev/null || fail 'Chybí helm.'
command -v keytool >/dev/null || fail 'Chybí keytool.'

python3 -m py_compile scripts/ci-wallet-status.py
python3 -m py_compile scripts/ci-stage04.py
bash -n scripts/test-wallet-status.sh
bash -n scripts/ci-pki-lote.sh

mkdir -p "$HOME/.cache"
work=$(mktemp -d "$HOME/.cache/wallet-sandbox-wallet-status.XXXXXX")
cleanup() { rm -rf "$work"; }
trap cleanup EXIT
chmod 0700 "$work"

PKI_DIR="$work/pki" bash scripts/pki-generate.sh >/dev/null
[[ -f $work/pki/public/wallet-status.crt ]] || fail 'Chybí wallet-status.crt.'
[[ -f $work/pki/private/wallet-status.key ]] || fail 'Chybí wallet-status.key.'
openssl verify -partial_chain -CAfile "$work/pki/public/wallet-status-ca.crt" "$work/pki/public/wallet-status.crt" >/dev/null
openssl x509 -in "$work/pki/public/wallet-status.crt" -noout -subject | grep -q 'CN *= *Wallet Sandbox Wallet Status$'
openssl x509 -in "$work/pki/public/wallet-status.crt" -noout -issuer | grep -q 'CN *= *Wallet Sandbox Wallet Status CA$'
openssl verify -partial_chain -CAfile "$work/pki/public/pid-status-ca.crt" "$work/pki/public/pid-status.crt" >/dev/null

# Opakovaný běh Wallet Status list nepřepíše.
sum=$(sha256sum "$work/pki/private/wallet-status.key" | awk '{print $1}')
PKI_DIR="$work/pki" bash scripts/pki-generate.sh >/dev/null
sum_again=$(sha256sum "$work/pki/private/wallet-status.key" | awk '{print $1}')
[[ $sum == "$sum_again" ]] || fail 'Opakované generování změnilo klíč Wallet Status.'

python3 - "$work/pki" "$work" <<'PY'
import importlib.util
import sys
from pathlib import Path

pki = Path(sys.argv[1])
work = Path(sys.argv[2])
spec = importlib.util.spec_from_file_location("ci_stage04", "scripts/ci-stage04.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)
cz_pem, cz_der = mod.write_country_signer(pki, work, "CZ", "pid-status", "pid-status")
ws_pem, ws_der = mod.write_country_signer(pki, work, "WS", "wallet-status", "wallet-status")
assert cz_pem.is_file() and cz_der.is_file()
assert ws_pem.is_file() and ws_der.is_file()
assert cz_der.read_bytes() != ws_der.read_bytes()
config = mod.status_config_text("x" * 48)
assert "CZ.pem" in config and "WS.pem" in config
assert mod.status_config_has_wallet_country(config)
assert not mod.status_config_has_wallet_country("countries:\n  CZ:\n    private_key_path: /etc/statuslist_keys/CZ.pem\n")
print("Podpis CZ zůstává pid-status a podpis WS je Wallet Status list. Tajné hodnoty se nevypisují.")
PY

pass=$(openssl rand -hex 16)
keytool -importcert -noprompt -alias wallet-ca \
  -file "$work/pki/public/wallet-ca.crt" \
  -keystore "$work/truststore.jks" -storetype JKS -storepass "$pass" >/dev/null
keytool -importcert -noprompt -alias wallet-status-ca \
  -file "$work/pki/public/wallet-status-ca.crt" \
  -keystore "$work/truststore.jks" -storetype JKS -storepass "$pass" >/dev/null
keytool -list -keystore "$work/truststore.jks" -storepass "$pass" | grep -q wallet-status-ca

rendered_wp=$(helm template wallet-provider wallet-provider --namespace edw-sbx)
grep -q 'TOKENSTATUSLISTSERVICE_COUNTRY' <<<"$rendered_wp"
grep -A1 'TOKENSTATUSLISTSERVICE_COUNTRY' <<<"$rendered_wp" | grep -q 'WS'
rendered_pi=$(helm template pid-issuer pid-issuer --namespace edw-sbx)
grep -q 'ISSUER_PID_ISSUINGCOUNTRY' <<<"$rendered_pi"
grep -A1 'ISSUER_PID_ISSUINGCOUNTRY' <<<"$rendered_pi" | grep -q 'CZ'

workflow=$(cat .github/workflows/helm-install.yaml)
grep -q 'scripts/ci-wallet-status.py prepare-status-list' <<<"$workflow"
grep -q 'scripts/ci-wallet-status.py prepare-truststore' <<<"$workflow"
grep -q 'scripts/ci-wallet-status.py verify-status' <<<"$workflow"
grep -q 'scripts/ci-wallet-status.py verify-trust' <<<"$workflow"
grep -q 'scripts/ci-wallet-status.py verify-wallet-country' <<<"$workflow"
grep -q 'rollout restart deployment/status-list' <<<"$workflow"
grep -q 'rollout restart deployment/trust-validator' <<<"$workflow"
grep -q 'prepare-truststore' scripts/ci-pki-lote.sh
grep -q 'wallet-status' scripts/pki-generate.sh
grep -q 'write_status_list_keys' scripts/ci-stage04.py
grep -q 'WalletOrKeyStorageStatus' scripts/ci-wallet-status.py
grep -q 'oauth-client-attestation+jwt' scripts/ci-wallet-status.py

printf 'Lokální kontrola Wallet Status prošla. Tajné hodnoty se nevypisují.\n'
