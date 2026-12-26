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

if [[ -z $(kubectl -n "$namespace" get secret sandbox-tsa --ignore-not-found -o name) ]]; then
  fail 'Chybí Secret sandbox-tsa.'
fi

rollout_or_diagnose() {
  local deploy=$1
  local timeout=$2
  if ! kubectl -n "$namespace" rollout status "deployment/${deploy}" --timeout="$timeout"; then
    bash scripts/ci-rollout-diagnose.sh "$namespace" "deployment/${deploy}" || true
    fail "Rollout ${deploy} selhal. Stav a ne-tajné logy jsou výše."
  fi
}

helm upgrade --install sandbox-tsa sandbox-tsa --namespace "$namespace"
rollout_or_diagnose sandbox-tsa 5m

helm upgrade --install ejbca ejbca --namespace "$namespace" \
  --set-string "database.host=${MARIADB_HOST}" \
  --set-string "database.port=${MARIADB_PORT}"
# EJBCA přijímá klientské certifikáty jen od CA známých při startu podu;
# ManagementCA vznikla až po prvním startu, proto restart při každé etapě 05.
kubectl -n "$namespace" rollout restart deployment/ejbca
helm upgrade --install rprc-signer rprc-signer --namespace "$namespace"
helm upgrade --install rp-verifier rp-verifier --namespace "$namespace"
# Secrets verifieru se při každém běhu znovu připravují; pod je musí načíst znovu.
kubectl -n "$namespace" rollout restart deployment/rp-verifier

failed=0
if ! kubectl -n "$namespace" rollout status deployment/ejbca --timeout=10m; then
  bash scripts/ci-rollout-diagnose.sh "$namespace" deployment/ejbca || true
  failed=1
fi
if ! kubectl -n "$namespace" rollout status deployment/rprc-signer --timeout=5m; then
  bash scripts/ci-rollout-diagnose.sh "$namespace" deployment/rprc-signer || true
  failed=1
fi
if ! kubectl -n "$namespace" rollout status deployment/rp-verifier --timeout=5m; then
  bash scripts/ci-rollout-diagnose.sh "$namespace" deployment/rp-verifier || true
  failed=1
fi
if [[ $failed -ne 0 ]]; then
  fail 'Rollout etapy 05 selhal. Stav a ne-tajné logy jsou výše.'
fi

if python3 scripts/ci-stage05.py registrar-ready; then
  helm upgrade --install rp-registrar rp-registrar --namespace "$namespace" \
    --set-string "database.host=${MARIADB_HOST}" \
    --set-string "database.port=${MARIADB_PORT}"
  # Tag image registrátoru se nemění, patch je v image; pod se musí vytvořit znovu,
  # aby imagePullPolicy Always stáhla nový image.
  kubectl -n "$namespace" rollout restart deployment/rp-registrar
  rollout_or_diagnose rp-registrar 5m
else
  printf 'Registrátor se nenasadil: chybí klientský P12 z EJBCA. P12 lze vydat workflow ejbca-registrar-p12.yaml a potom znovu spustit etapu 05.\n'
fi

printf 'Služby etapy 05 jsou připravené v rozsahu dostupných Secretů. Tajné hodnoty se nevypisují.\n'
