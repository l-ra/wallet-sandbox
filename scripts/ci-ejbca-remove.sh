#!/usr/bin/env bash
# Odstraní deployment EJBCA z clusteru po přepnutí vydávání na access-ca
# (issue #162, krok 6). Idempotentní: opakované spuštění nic nemění.
# Záměrně nemaže ConfigMap ejbca-ca-certs (LoTE z něj dál čte EJBCA CA,
# dokud Lu nepřeregistruje verifier a PID Issuer), zbylé EJBCA Secrets,
# PVC ejbca-data ani MariaDB databázi wallet_sandbox_ejbca; jejich úklid
# patří až po přeregistraci. Tajné hodnoty nevypisuje.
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

# PVC ponech i při helm uninstall; data EJBCA zůstávají pro případ návratu.
if [[ -n $(kubectl -n "$namespace" get pvc ejbca-data --ignore-not-found -o name) ]]; then
  kubectl -n "$namespace" annotate pvc ejbca-data helm.sh/resource-policy=keep --overwrite >/dev/null
  printf 'PVC ejbca-data ponecháno (resource-policy=keep).\n'
fi

if helm status ejbca --namespace "$namespace" >/dev/null 2>&1; then
  helm uninstall ejbca --namespace "$namespace" --wait --timeout 5m
  printf 'Helm release ejbca odinstalován.\n'
else
  printf 'Helm release ejbca neexistuje.\n'
fi

# Případné zbytky mimo Helm (ruční nasazení) smaž taky; PVC a Secrets ne.
kubectl -n "$namespace" delete deployment ejbca --ignore-not-found --wait=true --timeout=5m
kubectl -n "$namespace" delete service ejbca --ignore-not-found

[[ -z $(kubectl -n "$namespace" get deployment ejbca --ignore-not-found -o name) ]] \
  || fail 'Deployment ejbca po odstranění stále existuje.'
[[ -z $(kubectl -n "$namespace" get service ejbca --ignore-not-found -o name) ]] \
  || fail 'Service ejbca po odstranění stále existuje.'
printf 'Deployment ani Service ejbca v clusteru nejsou.\n'

# Jen názvy toho, co záměrně zůstává do přeregistrace; hodnoty se nečtou.
for secret in ejbca-db ejbca-env rp-registrar-ejbca rp-registrar-env; do
  if [[ -n $(kubectl -n "$namespace" get secret "$secret" --ignore-not-found -o name) ]]; then
    printf 'Zůstává Secret %s (úklid až po přeregistraci).\n' "$secret"
  fi
done
if [[ -n $(kubectl -n "$namespace" get configmap ejbca-ca-certs --ignore-not-found -o name) ]]; then
  printf 'Zůstává ConfigMap ejbca-ca-certs pro entitu EJBCA CA v LoTE.\n'
fi
if [[ -n $(kubectl -n "$namespace" get pvc ejbca-data --ignore-not-found -o name) ]]; then
  printf 'Zůstává PVC ejbca-data.\n'
fi
printf 'MariaDB databáze wallet_sandbox_ejbca se nemaže.\n'
printf 'Další krok je přeregistrace verifieru, PID Issueru a EUDIPLO podle docs/sandbox/preregistrace-access-ca.md.\n'
