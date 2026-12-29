#!/usr/bin/env bash
# Lokálně ověří úklid testovacího certifikátu EJBCA bez clusteru.
set -euo pipefail

fail() {
  printf '%s\n' "$1" >&2
  exit 1
}

workflow=.github/workflows/ejbca-cleanup.yaml
cleanup=scripts/ci-ejbca-cleanup.sh
diagnose=scripts/ci-ejbca-diagnose.sh

bash -n "$cleanup" "$diagnose"
grep -q 'workflow_dispatch' "$workflow" || fail 'Workflow úklidu není ruční.'
grep -q 'ci-ejbca-cleanup.sh' "$workflow" || fail 'Workflow nespouští skript úklidu.'
grep -q 'CN=Diagnostika WRPAC' "$cleanup" || fail 'Skript necílí na testovací certifikát.'
grep -q '/v1/certificate/search' "$cleanup" || fail 'Skript nehledá certifikáty přes REST.'
grep -q 'reason=CESSATION_OF_OPERATION' "$cleanup" \
  || fail 'Skript nerevokuje konkrétní certifikát podle sériového čísla.'
grep -q 'revocationstatus' "$cleanup" || fail 'Skript neověřuje stav po revokaci.'
# End entity rp-registrar sdílí reálné vydávání, nesmí se mazat ani revokovat celá.
if grep -qiE 'delendentity|revokeendentity|setendentitystatus|endentity/.*/revoke' "$cleanup"; then
  fail 'Skript úklidu sahá na celou end entity, to je zakázané.'
fi
# Diagnostika už nesmí vydávat další testovací certifikát ani měnit profily.
if grep -q '"enroll-real"' "$diagnose"; then
  fail 'Diagnostika pořád obsahuje enroll-real.'
fi
if grep -q 'subj.*CN=Diagnostika WRPAC' "$diagnose"; then
  fail 'Diagnostika pořád vytváří CSR testovacího certifikátu.'
fi
if grep -q 'editcertificateprofile WRPAC --allowDNOverride' "$diagnose"; then
  fail 'Diagnostika pořád mění certifikátový profil.'
fi
printf 'Kontrola úklidu EJBCA prošla.\n'
