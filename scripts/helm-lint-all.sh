#!/usr/bin/env bash
# Lint a render všech sandboxových chartů bez připojení ke clusteru.
set -euo pipefail

repo_root=$(git rev-parse --show-toplevel)
cd -- "$repo_root"

charts=(
  eudiplo
  keycloak
  pid-issuer
  wallet-provider
  rp-registrar
  rp-verifier
  status-list
  trust
  trust-validator
  rprc-signer
  sandbox-tsa
  ejbca
  eaa-provider
  rozcestnik
  rp-registrar-ui
  access-ca
)

for chart in "${charts[@]}"; do
  release=$chart
  if [[ $chart == eudiplo ]]; then
    release=default
  fi
  bash scripts/helm-lint.sh "$chart" "$release" edw-sbx
done
