#!/usr/bin/env bash
# Lokální kontrola multiplatformní publikace GHCR bez sestavení image a bez clusteru.
set -euo pipefail

fail() {
  printf '%s\n' "$1" >&2
  exit 1
}

repo_root=$(git rev-parse --show-toplevel)
cd -- "$repo_root"

workflow=".github/workflows/ghcr-publish.yaml"
grep -q 'linux/amd64,linux/arm64' "$workflow" || fail 'Workflow ghcr-publish nestaví linux/amd64 a linux/arm64.'
grep -q 'docker/setup-qemu-action' "$workflow" || fail 'Workflow ghcr-publish nepřipravuje QEMU.'
grep -q 'docker/setup-buildx-action' "$workflow" || fail 'Workflow ghcr-publish nepřipravuje Buildx.'
grep -q 'docker buildx build' "$workflow" || fail 'Workflow ghcr-publish nepoužívá docker buildx build.'

images=(
  keycloak-abca
  rp-registrar
  rprc-signer
  trust-validator
  pid-issuer
  wallet-provider
  rp-verifier
  sandbox-tsa
  rozcestnik
  rp-registrar-ui
  eudiplo-mcp
  access-ca
)

for image in "${images[@]}"; do
  [[ -f "images/${image}/Dockerfile" ]] || fail "Chybí Dockerfile images/${image}/Dockerfile."
  grep -q "$image)" "$workflow" || fail "Workflow ghcr-publish nezná image ${image}."
done

grep -q 'maven:3.9-eclipse-temurin-17-alpine' images/keycloak-abca/Dockerfile && fail 'Keycloak ABCA stále používá amd64 builder maven alpine.'
grep -q 'FROM --platform=$BUILDPLATFORM maven:3.9-eclipse-temurin-17 ' images/keycloak-abca/Dockerfile || fail 'Keycloak ABCA nemá multiplatformní Maven builder.'
grep -q -- '--health-enabled=true' images/keycloak-abca/Dockerfile || fail 'Keycloak ABCA nestaví health endpointy.'
grep -q -- '--db=postgres' images/keycloak-abca/Dockerfile || fail 'Keycloak ABCA při sestavení nezapíná PostgreSQL.'
grep -q -- '--features=dpop,passkeys' images/keycloak-abca/Dockerfile || fail 'Keycloak ABCA při sestavení nezapíná dpop a passkeys.'
grep -q 'FROM --platform=$BUILDPLATFORM maven:3.8.5-eclipse-temurin-17 ' images/rprc-signer/Dockerfile || fail 'RC signer nemá builder na BUILDPLATFORM.'
for image in trust-validator pid-issuer wallet-provider rp-verifier; do
  grep -q 'cp -a "$src"/. /src/' "images/${image}/Dockerfile" || fail "Dockerfile ${image} nekopíruje zdroj do /src."
  grep -q 'mv "$src"/. /src' "images/${image}/Dockerfile" && fail "Dockerfile ${image} stále přesouvá WORKDIR /src."
done

grep -q 'repository: ghcr.io/l-ra/wallet-sandbox/trust-validator' trust-validator/values.yaml || fail 'Chart trust-validator neukazuje na sandboxový image.'
grep -q 'tag: "v0.2.1-alpha"' trust-validator/values.yaml || fail 'Chart trust-validator změnil připnutou verzi.'
grep -q 'trust-validator) tag="v0.2.1-alpha"' "$workflow" || fail 'Workflow ghcr-publish nepřipíná Trust Validator na v0.2.1-alpha.'
grep -q 'repository: ghcr.io/l-ra/wallet-sandbox/pid-issuer' pid-issuer/values.yaml || fail 'Chart pid-issuer neukazuje na sandboxový image.'
grep -q 'tag: "v0.11.3"' pid-issuer/values.yaml || fail 'Chart pid-issuer změnil připnutou verzi.'
grep -q 'repository: ghcr.io/l-ra/wallet-sandbox/wallet-provider' wallet-provider/values.yaml || fail 'Chart wallet-provider neukazuje na sandboxový image.'
grep -q 'tag: "v0.2.2"' wallet-provider/values.yaml || fail 'Chart wallet-provider změnil připnutou verzi.'
grep -q 'repository: ghcr.io/l-ra/wallet-sandbox/rp-verifier' rp-verifier/values.yaml || fail 'Chart rp-verifier neukazuje na sandboxový image.'
grep -q 'tag: "v0.12.3"' rp-verifier/values.yaml || fail 'Chart rp-verifier změnil připnutou verzi.'
grep -q 'repository: ghcr.io/l-ra/wallet-sandbox/sandbox-tsa' sandbox-tsa/values.yaml || fail 'Chart sandbox-tsa neukazuje na sandboxový image.'
grep -q 'tag: "0.1.0"' sandbox-tsa/values.yaml || fail 'Chart sandbox-tsa změnil připnutou verzi.'
grep -q 'FROM python:3.15.3-alpine3.25' images/sandbox-tsa/Dockerfile || fail 'Dockerfile sandbox-tsa nemá připnutý Python image.'
grep -q 'repository: ghcr.io/l-ra/wallet-sandbox/rozcestnik' rozcestnik/values.yaml || fail 'Chart rozcestnik neukazuje na sandboxový image.'
grep -q 'tag: "0.4.11"' rozcestnik/values.yaml || fail 'Chart rozcestnik změnil připnutou verzi.'
grep -q 'FROM nginxinc/nginx-unprivileged:1.30.6-alpine' images/rozcestnik/Dockerfile || fail 'Dockerfile rozcestnik nemá připnutý NGINX image.'
grep -q 'rozcestnik) tag="0.4.11"' "$workflow" || fail 'Workflow ghcr-publish nepřipíná rozcestník na 0.4.11.'
grep -q 'repository: ghcr.io/l-ra/wallet-sandbox/rp-registrar' rp-registrar/values.yaml || fail 'Chart rp-registrar neukazuje na sandboxový image.'
grep -q 'tag: "v0.2.2"' rp-registrar/values.yaml || fail 'Chart rp-registrar změnil připnutou verzi.'
grep -q 'replace(old, new, 1)' images/rp-registrar/Dockerfile || fail 'Dockerfile registrátoru nesrovnává intended_use_id na sandboxovou hodnotu rp-verifier-1.'

grep -q 'repository: ghcr.io/l-ra/wallet-sandbox/rp-registrar-ui' rp-registrar-ui/values.yaml || fail 'Chart rp-registrar-ui neukazuje na sandboxový image.'
grep -q 'rp-registrar-ui) tag="0.3.21"' "$workflow" || fail 'Workflow ghcr-publish nepřipíná UI registrátoru na 0.3.21.'
grep -q '"country":"RC"' images/rp-registrar/Dockerfile || fail 'Registrátor nebere stav WRPRC ze země RC.'
grep -q 'FROM python:3.15.3-alpine3.25' images/rp-registrar-ui/Dockerfile || fail 'Dockerfile rp-registrar-ui nemá připnutý Python image.'

printf 'Kontrola multiplatformní publikace GHCR prošla.\n'

grep -q 'repository: ghcr.io/l-ra/wallet-sandbox/eudiplo-mcp' eudiplo-mcp/values.yaml || fail 'Chart eudiplo-mcp neukazuje na sandboxový image.'
grep -q 'eudiplo-mcp) tag="0.2.1"' "$workflow" || fail 'Workflow ghcr-publish nepřipíná MCP EUDIPLO na 0.2.1.'
grep -q 'repository: ghcr.io/l-ra/wallet-sandbox/access-ca' access-ca/values.yaml || fail 'Chart access-ca neukazuje na sandboxový image.'
grep -q 'access-ca) tag="0.1.1"' "$workflow" || fail 'Workflow ghcr-publish nepřipíná access-ca na 0.1.1.'
grep -q 'cryptography==51.0.1' images/access-ca/Dockerfile || fail 'Dockerfile access-ca nemá připnutou cryptography.'

