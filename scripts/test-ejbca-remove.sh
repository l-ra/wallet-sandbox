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

# Odstraňovací skript: předpoklady, keep PVC, idempotentní uninstall,
# zákaz mazání ConfigMapu pro LoTE a zbylých Secretů.
script=scripts/ci-ejbca-remove.sh
bash -n "$script"
grep -q 'access-ca.sandbox.walletmap.eu/health' "$script" \
  || fail 'Odstranění nekontroluje health access-ca.'
grep -q 'helm.sh/resource-policy=keep' "$script" \
  || fail 'Odstranění neponechává PVC ejbca-data.'
grep -q 'helm uninstall ejbca' "$script" \
  || fail 'Odstranění neodinstalovává Helm release ejbca.'
if grep -Eq 'delete (secret|configmap|pvc)' "$script"; then
  fail 'Odstranění maže Secret, ConfigMap nebo PVC; ty mají zůstat do přeregistrace.'
fi
grep -q 'ejbca-ca-certs' "$script" \
  || fail 'Odstranění nezmiňuje ConfigMap ejbca-ca-certs pro LoTE.'

workflow=.github/workflows/ejbca-remove.yaml
grep -q 'workflow_dispatch' "$workflow" || fail 'Workflow odstranění není ruční.'
grep -q 'ci-ejbca-remove.sh' "$workflow" || fail 'Workflow nevolá odstraňovací skript.'
grep -q 'ci-require-kubeconfig.sh' "$workflow" || fail 'Workflow nekontroluje KUBECONFIG.'

printf 'Test odstranění EJBCA prošel.\n'
