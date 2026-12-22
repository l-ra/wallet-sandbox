#!/usr/bin/env bash
# Nasadí služby etapy 05 do namespace edw-sbx. Tajné hodnoty nevypisuje.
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

if [[ -z ${MARIADB_HOST:-} || -z ${MARIADB_PORT:-} ]]; then
  fail 'Chybí MARIADB_HOST nebo MARIADB_PORT. Cíl se nemění.'
fi
if [[ -z $(kubectl -n "$namespace" get secret sandbox-pki --ignore-not-found -o name) ]]; then
  fail 'Chybí Secret sandbox-pki. Nejprve spusťte workflow etapy 03.'
fi

python3 scripts/ci-bootstrap-app-db.py
python3 scripts/ci-stage05.py prepare-secrets
python3 scripts/ci-stage05.py schema

helm upgrade --install ejbca ejbca --namespace "$namespace" \
  --set-string "database.host=${MARIADB_HOST}" \
  --set-string "database.port=${MARIADB_PORT}"
helm upgrade --install rprc-signer rprc-signer --namespace "$namespace"
helm upgrade --install rp-verifier rp-verifier --namespace "$namespace"

kubectl -n "$namespace" rollout status deployment/ejbca --timeout=10m
kubectl -n "$namespace" rollout status deployment/rprc-signer --timeout=5m
kubectl -n "$namespace" rollout status deployment/rp-verifier --timeout=5m

if python3 scripts/ci-stage05.py registrar-ready; then
  helm upgrade --install rp-registrar rp-registrar --namespace "$namespace" \
    --set-string "database.host=${MARIADB_HOST}" \
    --set-string "database.port=${MARIADB_PORT}"
  kubectl -n "$namespace" rollout status deployment/rp-registrar --timeout=5m
else
  printf 'Registrátor se nenasadil: chybí klientský P12 z EJBCA. Profily a P12 doplní operátor po prvním startu EJBCA.\n'
fi

printf 'Služby etapy 05 jsou připravené v rozsahu dostupných Secretů. Tajné hodnoty se nevypisují.\n'
