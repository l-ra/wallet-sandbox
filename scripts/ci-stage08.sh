#!/usr/bin/env bash
# Zálohuje provozní sandbox a obnoví ho do izolovaného namespace. Tajné hodnoty nevypisuje.
set +x
set -euo pipefail

fail() {
  printf '%s\n' "$1" >&2
  exit 1
}

operational=${OPERATIONAL_NAMESPACE:-edw-sbx}
restore=${RESTORE_NAMESPACE:-edw-sbx-restore}
repo_root=$(git rev-parse --show-toplevel)
cd -- "$repo_root"

[[ $operational == edw-sbx ]] || fail 'Provozní namespace musí zůstat edw-sbx.'
[[ $restore == edw-sbx-restore ]] || fail 'Zkouška obnovy smí použít jen edw-sbx-restore.'
[[ $restore != "$operational" ]] || fail 'Obnova nesmí zapisovat do provozního namespace.'

command -v kubectl >/dev/null || fail 'Chybí kubectl.'
command -v helm >/dev/null || fail 'Chybí helm.'
command -v python3 >/dev/null || fail 'Chybí python3.'
command -v ssh >/dev/null || fail 'Chybí ssh.'
command -v scp >/dev/null || fail 'Chybí scp.'

for name in TARGET_SERVER_HOST TARGET_SERVER_USER TARGET_SERVER_SSH_KEY POSTGRES_HOST POSTGRES_PORT MARIADB_HOST MARIADB_PORT; do
  [[ -n ${!name:-} ]] || fail "Chybí $name. Hodnota se nevypisuje."
done
[[ $TARGET_SERVER_USER =~ ^[A-Za-z_][A-Za-z0-9_-]*$ ]] || fail 'TARGET_SERVER_USER má neplatný tvar. Hodnota se nevypisuje.'

workdir=$(mktemp -d)
cleanup() {
  rm -rf "$workdir"
}
trap cleanup EXIT
umask 077

BACKUP_DIR=$workdir/backup
export BACKUP_DIR
mkdir -p "$BACKUP_DIR"
chmod 700 "$BACKUP_DIR"

python3 scripts/ci-stage08.py backup

stamp=$(date -u +%Y%m%dT%H%M%SZ)
remote_dir="wallet-sandbox/backups/sandbox/${stamp}"
ssh_key_path=$workdir/target_ssh_key
printf '%s\n' "$TARGET_SERVER_SSH_KEY" >"$ssh_key_path"
chmod 600 "$ssh_key_path"
ssh_opts=(-i "$ssh_key_path" -o BatchMode=yes -o IdentitiesOnly=yes -o StrictHostKeyChecking=accept-new -o ConnectTimeout=15)

tar -C "$BACKUP_DIR" -cf "$workdir/sandbox-backup.tar" .
chmod 600 "$workdir/sandbox-backup.tar"
ssh "${ssh_opts[@]}" -- "${TARGET_SERVER_USER}@${TARGET_SERVER_HOST}" \
  "mkdir -p \"\$HOME/${remote_dir}\" && chmod 700 \"\$HOME/wallet-sandbox\" \"\$HOME/wallet-sandbox/backups\" \"\$HOME/wallet-sandbox/backups/sandbox\" \"\$HOME/${remote_dir}\""
scp "${ssh_opts[@]}" -- "$workdir/sandbox-backup.tar" \
  "${TARGET_SERVER_USER}@${TARGET_SERVER_HOST}:${remote_dir}/sandbox-backup.tar"
ssh "${ssh_opts[@]}" -- "${TARGET_SERVER_USER}@${TARGET_SERVER_HOST}" \
  "chmod 600 \"\$HOME/${remote_dir}/sandbox-backup.tar\" && test -s \"\$HOME/${remote_dir}/sandbox-backup.tar\""
printf 'Záloha je v $HOME/%s na cílovém serveru. Tajné hodnoty se nevypsaly.\n' "$remote_dir"

NAMESPACE=$restore python3 scripts/ci-bootstrap-app-db.py
python3 scripts/ci-stage08.py dumps
python3 scripts/ci-stage08.py secrets

have_secret() {
  [[ -n $(kubectl -n "$restore" get secret "$1" --ignore-not-found -o name) ]]
}

helm_restore() {
  local chart=$1
  local release=$2
  shift 2
  helm upgrade --install "$release" "$chart" --namespace "$restore" --create-namespace "$@"
}

if have_secret eudiplo-env; then
  helm_restore eudiplo default --set ingress.enabled=false
else
  printf 'EUDIPLO se v restore namespace nenasadí: chybí Secret eudiplo-env.\n'
fi
if have_secret trust-validator-truststore; then
  helm_restore trust-validator trust-validator
fi
if have_secret status-list-config && have_secret status-list-keys; then
  helm_restore status-list status-list --set ingress.enabled=false
fi
helm_restore trust trust --set ingress.enabled=false
helm_restore rozcestnik rozcestnik --set ingress.enabled=false
if have_secret keycloak-db && have_secret keycloak-admin; then
  helm_restore keycloak keycloak --set ingress.enabled=false \
    --set-string "database.host=${POSTGRES_HOST}" \
    --set-string "database.port=${POSTGRES_PORT}" \
    --set-string "database.name=wallet_sandbox_restore_keycloak"
fi
if have_secret wallet-provider-db && have_secret wallet-provider-keys; then
  helm_restore wallet-provider wallet-provider --set ingress.enabled=false \
    --set-string "database.host=${POSTGRES_HOST}" \
    --set-string "database.port=${POSTGRES_PORT}" \
    --set-string "database.name=wallet_sandbox_restore_wallet_provider"
fi
if have_secret pid-issuer-db && have_secret pid-issuer-keys; then
  helm_restore pid-issuer pid-issuer --set ingress.enabled=false \
    --set-string "database.host=${POSTGRES_HOST}" \
    --set-string "database.port=${POSTGRES_PORT}" \
    --set-string "database.name=wallet_sandbox_restore_pid_issuer"
fi
if have_secret sandbox-tsa; then
  helm_restore sandbox-tsa sandbox-tsa
  helm_restore rprc-signer rprc-signer
fi
if have_secret rp-verifier-env && have_secret rp-verifier-keys; then
  helm_restore rp-verifier rp-verifier --set ingress.enabled=false
fi
if have_secret ejbca-db && have_secret ejbca-env; then
  helm_restore ejbca ejbca \
    --set-string "database.host=${MARIADB_HOST}" \
    --set-string "database.port=${MARIADB_PORT}" \
    --set-string "database.name=wallet_sandbox_restore_ejbca"
fi
helm_restore eaa-provider eaa-provider
if have_secret rp-registrar-ejbca && have_secret rp-registrar-db; then
  helm_restore rp-registrar rp-registrar --set ingress.enabled=false \
    --set-string "database.host=${MARIADB_HOST}" \
    --set-string "database.port=${MARIADB_PORT}" \
    --set-string "database.name=wallet_sandbox_restore_rp_registrar"
fi

for deploy in eudiplo-api eudiplo-web trust-validator status-list trust rozcestnik keycloak wallet-provider pid-issuer sandbox-tsa rprc-signer rp-verifier ejbca eaa-provider; do
  if kubectl -n "$restore" get deployment "$deploy" >/dev/null 2>&1; then
    kubectl -n "$restore" rollout status "deployment/${deploy}" --timeout=10m
  fi
done

python3 scripts/ci-stage08.py volumes

for deploy in eudiplo-api keycloak pid-issuer wallet-provider; do
  if kubectl -n "$restore" get deployment "$deploy" >/dev/null 2>&1; then
    kubectl -n "$restore" rollout restart "deployment/${deploy}"
    kubectl -n "$restore" rollout status "deployment/${deploy}" --timeout=10m
  fi
done

python3 scripts/ci-stage08.py verify

if kubectl -n "$restore" get deployment eudiplo-api >/dev/null 2>&1; then
  kubectl -n "$restore" exec deploy/eudiplo-api -c api -- curl -fsS http://127.0.0.1:3000/health >/dev/null
  printf 'EUDIPLO v %s po restartu odpovídá na /health.\n' "$restore"
fi
if kubectl -n "$restore" get deployment keycloak >/dev/null 2>&1; then
  kubectl -n "$restore" exec deploy/keycloak -c keycloak -- \
    bash -c 'exec 3<>/dev/tcp/127.0.0.1/9000' >/dev/null 2>&1 || true
  kubectl -n "$restore" get pod -l app.kubernetes.io/name=keycloak -o jsonpath='{.items[0].status.containerStatuses[0].ready}' | grep -qx true
  printf 'Keycloak v %s je po restartu Ready.\n' "$restore"
fi

if kubectl -n "$operational" get ingress eudiplo >/dev/null 2>&1; then
  printf 'Provozní Ingress v %s zůstal beze změny touto zkouškou.\n' "$operational"
fi
if kubectl -n "$restore" get ingress >/dev/null 2>&1; then
  if [[ -n $(kubectl -n "$restore" get ingress -o name) ]]; then
    fail "Restore namespace nesmí mít veřejný Ingress."
  fi
fi

printf 'Zkouška obnovy etapy 08 doběhla. Tajné hodnoty se nevypsaly.\n'
