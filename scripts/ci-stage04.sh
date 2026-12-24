#!/usr/bin/env bash
# Nasadí služby etapy 04 do namespace edw-sbx. Tajné hodnoty nevypisuje.
set +x
set -euo pipefail

fail() {
  printf '%s\n' "$1" >&2
  exit 1
}

namespace=${NAMESPACE:-edw-sbx}
repo_root=$(git rev-parse --show-toplevel)
cd -- "$repo_root"

command -v kubectl >/dev/null || fail 'Chybí kubectl.'
command -v helm >/dev/null || fail 'Chybí helm.'
command -v openssl >/dev/null || fail 'Chybí openssl.'
command -v keytool >/dev/null || fail 'Chybí keytool.'
command -v python3 >/dev/null || fail 'Chybí python3.'

if [[ -z ${POSTGRES_HOST:-} || -z ${POSTGRES_PORT:-} ]]; then
  fail 'Chybí POSTGRES_HOST nebo POSTGRES_PORT. Cíl se nemění.'
fi

if [[ -z $(kubectl -n "$namespace" get secret sandbox-pki --ignore-not-found -o name) ]]; then
  fail 'Chybí Secret sandbox-pki. Nejprve spusťte workflow etapy 03.'
fi
if [[ -z $(kubectl -n "$namespace" get secret trust-validator-truststore --ignore-not-found -o name) ]]; then
  fail 'Chybí Secret trust-validator-truststore. Nejprve spusťte workflow etapy 03.'
fi

python3 scripts/ci-bootstrap-app-db.py
python3 scripts/ci-stage04.py prepare-secrets

for secret in keycloak-db pid-issuer-db wallet-provider-db keycloak-admin; do
  if [[ -z $(kubectl -n "$namespace" get secret "$secret" --ignore-not-found -o name) ]]; then
    fail "Chybí Kubernetes Secret $secret."
  fi
done

python3 scripts/ci-wallet-status.py prepare-truststore
helm upgrade --install trust-validator trust-validator --namespace "$namespace"
helm upgrade --install status-list status-list --namespace "$namespace"
kubectl -n "$namespace" rollout restart deployment/trust-validator
kubectl -n "$namespace" rollout restart deployment/status-list
helm upgrade --install keycloak keycloak --namespace "$namespace" \
  --set-string "database.host=${POSTGRES_HOST}" \
  --set-string "database.port=${POSTGRES_PORT}"
rollout_or_diagnose() {
  local deploy=$1
  local timeout=$2
  if ! kubectl -n "$namespace" rollout status "deployment/${deploy}" --timeout="$timeout"; then
    bash scripts/ci-rollout-diagnose.sh "$namespace" "deployment/${deploy}" || true
    fail "Rollout ${deploy} selhal. Stav a ne-tajné logy jsou výše."
  fi
}

rollout_or_diagnose trust-validator 5m
rollout_or_diagnose status-list 5m
rollout_or_diagnose keycloak 10m
kubectl -n "$namespace" wait --for=condition=Ready certificate/idp-sandbox-tls --timeout=10m || true

python3 scripts/ci-stage04.py realm
python3 scripts/ci-stage04.py schema

helm upgrade --install wallet-provider wallet-provider --namespace "$namespace" \
  --set-string "database.host=${POSTGRES_HOST}" \
  --set-string "database.port=${POSTGRES_PORT}"
helm upgrade --install pid-issuer pid-issuer --namespace "$namespace" \
  --set-string "database.host=${POSTGRES_HOST}" \
  --set-string "database.port=${POSTGRES_PORT}"
kubectl -n "$namespace" rollout restart deployment/wallet-provider
kubectl -n "$namespace" rollout restart deployment/pid-issuer

failed=0
if ! kubectl -n "$namespace" rollout status deployment/wallet-provider --timeout=5m; then
  bash scripts/ci-rollout-diagnose.sh "$namespace" deployment/wallet-provider || true
  failed=1
fi
if ! kubectl -n "$namespace" rollout status deployment/pid-issuer --timeout=5m; then
  bash scripts/ci-rollout-diagnose.sh "$namespace" deployment/pid-issuer || true
  failed=1
fi
if [[ $failed -ne 0 ]]; then
  fail 'Rollout Wallet Provideru nebo PID Issueru selhal. Stav a ne-tajné logy jsou výše.'
fi
printf 'Služby etapy 04 jsou nasazené. Tajné hodnoty se nevypisují.\n'
