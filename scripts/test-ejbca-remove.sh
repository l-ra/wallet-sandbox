#!/usr/bin/env bash
# Lokální test odstranění EJBCA bez clusteru (issue #162, krok 6).
set -euo pipefail

repo_root=$(git rev-parse --show-toplevel)
cd -- "$repo_root"

fail() {
  printf '%s\n' "$1" >&2
  exit 1
}

# Chart a stará EJBCA workflow/skripty jsou pryč.
[[ ! -d ejbca ]] || fail 'Chart ejbca/ stále existuje.'
for path in \
  .github/workflows/ejbca-registrar-p12.yaml \
  .github/workflows/ejbca-diagnose.yaml \
  .github/workflows/ejbca-cleanup.yaml \
  scripts/ci-ejbca-cleanup.sh \
  scripts/ci-ejbca-diagnose.sh \
  scripts/ci-ejbca-registrar-p12.sh \
  scripts/ci-ejbca-registrar-p12.py \
  scripts/ci-ejbca-registrar-p12-pod.sh \
  scripts/test-ejbca-cleanup.sh \
  scripts/test-ejbca-registrar-p12.sh; do
  [[ ! -e $path ]] || fail "Starý EJBCA soubor $path stále existuje."
done

# Etapa 05, záloha/obnova a bootstrap DB už EJBCA nenasazují ani nezálohují.
if grep -q 'helm upgrade --install ejbca' scripts/ci-stage05.sh; then
  fail 'Etapa 05 stále nasazuje EJBCA.'
fi
if grep -q 'ejbca' scripts/ci-stage08.py scripts/ci-bootstrap-app-db.py; then
  fail 'Záloha/obnova nebo bootstrap DB stále odkazuje na EJBCA.'
fi
if grep -q 'helm_restore ejbca' scripts/ci-stage08.sh; then
  fail 'Obnova stále nasazuje EJBCA.'
fi
grep -q 'access-ca-data.tar' scripts/ci-stage08.py \
  || fail 'Záloha svazků nemá access-ca.'
grep -q 'helm_restore access-ca' scripts/ci-stage08.sh \
  || fail 'Obnova nenasazuje access-ca.'

# Odstraňovací skript: předpoklady, inventura, pojistka odkazů,
# idempotentní uninstall a finální úklid pozůstatků.
script=scripts/ci-ejbca-remove.sh
bash -n "$script"
grep -q 'access-ca.sandbox.walletmap.eu/health' "$script" \
  || fail 'Odstranění nekontroluje health access-ca.'
grep -q 'Inventura EJBCA pozůstatků' "$script" \
  || fail 'Odstranění nedělá inventuru pozůstatků.'
grep -q 'delete secret' "$script" \
  || fail 'Úklid nemaže EJBCA Secrets.'
grep -q 'delete configmap ejbca-ca-certs' "$script" \
  || fail 'Úklid nemaže ConfigMap ejbca-ca-certs.'
grep -q 'delete pvc ejbca-data' "$script" \
  || fail 'Úklid nemaže PVC ejbca-data.'
grep -q 'ci-ejbca-db-drop.py' "$script" \
  || fail 'Úklid nemaže MariaDB databázi EJBCA.'
grep -q 'DROP DATABASE IF EXISTS' scripts/ci-ejbca-db-drop.py \
  || fail 'Smazání databáze EJBCA není idempotentní.'
grep -q 'wallet_sandbox_ejbca' scripts/ci-ejbca-db-drop.py \
  || fail 'Smazání databáze necílí na wallet_sandbox_ejbca.'
grep -q 'helm uninstall ejbca' "$script" \
  || fail 'Odstranění neodinstalovává Helm release ejbca.'
# Mažou se jen vyjmenované objekty, žádný hromadný delete podle labelu.
if grep -Eq 'delete [a-z]+ (-l|--all)' "$script"; then
  fail 'Úklid maže hromadně podle labelu nebo vše.'
fi

workflow=.github/workflows/ejbca-remove.yaml
grep -q 'workflow_dispatch' "$workflow" || fail 'Workflow odstranění není ruční.'
grep -q 'ci-ejbca-remove.sh' "$workflow" || fail 'Workflow nevolá odstraňovací skript.'
grep -q 'ci-require-kubeconfig.sh' "$workflow" || fail 'Workflow nekontroluje KUBECONFIG.'

printf 'Test odstranění EJBCA prošel.\n'
