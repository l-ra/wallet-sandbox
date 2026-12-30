#!/usr/bin/env bash
# Odstraní deployment EJBCA a její pozůstatky z clusteru po přepnutí
# vydávání na access-ca a přeregistraci verifieru i PID Issueru
# (issue #162, krok 6). Idempotentní: opakované spuštění nic nemění.
# Maže jen vyjmenované EJBCA objekty: Secrets ejbca-db, ejbca-env,
# rp-registrar-ejbca a rp-registrar-env, ConfigMap ejbca-ca-certs,
# PVC ejbca-data a MariaDB databázi wallet_sandbox_ejbca s účtem.
# Tajné hodnoty nevypisuje.
set +x
set -euo pipefail

fail() {
  printf '%s\n' "$1" >&2
  exit 1
}

namespace=${NAMESPACE:-edw-sbx}
[[ $namespace == edw-sbx ]] || fail 'Odstranění EJBCA smí běžet jen v namespace edw-sbx.'

command -v kubectl >/dev/null || fail 'Chybí kubectl.'
command -v helm >/dev/null || fail 'Chybí helm.'
command -v curl >/dev/null || fail 'Chybí curl.'

# Předpoklad: vydávání už běží přes access-ca. Bez ní EJBCA neodstraňuj.
healthy=0
for _ in 1 2 3 4 5; do
  if curl -fsS --max-time 15 https://access-ca.sandbox.walletmap.eu/health >/dev/null; then
    healthy=1
    break
  fi
  sleep 5
done
[[ $healthy == 1 ]] || fail 'Veřejné health access-ca neodpovídá; EJBCA se neodstraňuje.'

for deploy in access-ca rp-registrar rp-registrar-ui; do
  kubectl -n "$namespace" rollout status "deployment/${deploy}" --timeout=5m >/dev/null \
    || fail "Deployment ${deploy} není Ready; EJBCA se neodstraňuje."
done
printf 'access-ca, registrátor i UI registrátoru jsou Ready.\n'

# Inventura pozůstatků před úklidem; jen názvy, hodnoty se nečtou.
printf 'Inventura EJBCA pozůstatků v namespace %s:\n' "$namespace"
for kind in secret configmap pvc service deployment ingress; do
  kubectl -n "$namespace" get "$kind" -o name 2>/dev/null \
    | grep -i ejbca | sed "s/^/  ${kind}\//" || true
done

# Bezpečnostní pojistka: žádný běžící deployment nesmí odkazovat na
# Secrets určené ke smazání, jinak by úklid rozbil službu.
for secret in ejbca-db ejbca-env rp-registrar-ejbca rp-registrar-env; do
  if kubectl -n "$namespace" get deployments -o json \
      | grep -q "\"name\": \"${secret}\""; then
    fail "Deployment odkazuje na Secret ${secret}; úklid se neprovádí."
  fi
done
printf 'Žádný deployment neodkazuje na EJBCA Secrets.\n'

if helm status ejbca --namespace "$namespace" >/dev/null 2>&1; then
  helm uninstall ejbca --namespace "$namespace" --wait --timeout 5m
  printf 'Helm release ejbca odinstalován.\n'
else
  printf 'Helm release ejbca neexistuje.\n'
fi

# Případné zbytky mimo Helm (ruční nasazení) smaž taky.
kubectl -n "$namespace" delete deployment ejbca --ignore-not-found --wait=true --timeout=5m
kubectl -n "$namespace" delete service ejbca --ignore-not-found

[[ -z $(kubectl -n "$namespace" get deployment ejbca --ignore-not-found -o name) ]] \
  || fail 'Deployment ejbca po odstranění stále existuje.'
[[ -z $(kubectl -n "$namespace" get service ejbca --ignore-not-found -o name) ]] \
  || fail 'Service ejbca po odstranění stále existuje.'
printf 'Deployment ani Service ejbca v clusteru nejsou.\n'

# Finální úklid pozůstatků po přeregistraci na access-ca.
for secret in ejbca-db ejbca-env rp-registrar-ejbca rp-registrar-env; do
  kubectl -n "$namespace" delete secret "$secret" --ignore-not-found >/dev/null
  printf 'Secret %s smazán (nebo neexistoval).\n' "$secret"
done
kubectl -n "$namespace" delete configmap ejbca-ca-certs --ignore-not-found >/dev/null
printf 'ConfigMap ejbca-ca-certs smazán (nebo neexistoval).\n'
kubectl -n "$namespace" delete pvc ejbca-data --ignore-not-found --wait=true --timeout=5m >/dev/null
printf 'PVC ejbca-data smazáno (nebo neexistovalo).\n'

script_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
python3 "${script_dir}/ci-ejbca-db-drop.py"

# Ověření: žádné EJBCA objekty nezůstaly a klíčové služby běží.
leftovers=$(
  for kind in secret configmap pvc service deployment ingress; do
    kubectl -n "$namespace" get "$kind" -o name 2>/dev/null | grep -i ejbca || true
  done
)
[[ -z $leftovers ]] || fail "V namespace zůstaly EJBCA objekty: ${leftovers}"
printf 'Žádné EJBCA objekty v namespace %s nezůstaly.\n' "$namespace"

for deploy in access-ca rp-registrar rp-registrar-ui pid-issuer rp-verifier; do
  kubectl -n "$namespace" rollout status "deployment/${deploy}" --timeout=5m >/dev/null \
    || fail "Deployment ${deploy} po úklidu není Ready."
done
curl -fsS --max-time 15 https://access-ca.sandbox.walletmap.eu/health >/dev/null \
  || fail 'Veřejné health access-ca po úklidu neodpovídá.'
curl -fsS --max-time 15 https://registrator.sandbox.walletmap.eu/health >/dev/null \
  || fail 'Veřejné health UI registrátoru po úklidu neodpovídá.'
printf 'access-ca, registrátor, UI, PID Issuer i verifier po úklidu běží.\n'
