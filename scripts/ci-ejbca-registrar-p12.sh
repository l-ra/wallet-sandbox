#!/usr/bin/env bash
# Vydá klientský P12 registrátoru přes EJBCA CLI v podu. Registrátor nenasazuje.
# Tajné hodnoty nevypisuje. Cluster mění jen s kubeconfigem.
set +x
set -euo pipefail

fail() {
  printf '%s\n' "$1" >&2
  exit 1
}

namespace=${NAMESPACE:-edw-sbx}
repo_root=$(git rev-parse --show-toplevel)
cd -- "$repo_root"

[[ $namespace == edw-sbx ]] || fail 'Namespace musí zůstat edw-sbx.'
command -v kubectl >/dev/null || fail 'Chybí kubectl.'
command -v python3 >/dev/null || fail 'Chybí python3.'

if [[ -z ${P12_WORKDIR:-} ]]; then
  if [[ -n ${RUNNER_TEMP:-} ]]; then
    P12_WORKDIR=$RUNNER_TEMP/rp-registrar-p12
  else
    P12_WORKDIR=$HOME/.cache/wallet-sandbox-p12
  fi
fi
export P12_WORKDIR
umask 077
mkdir -p "$P12_WORKDIR"
chmod 700 "$P12_WORKDIR"

cleanup_local() {
  rm -f "$P12_WORKDIR/job.env" "$P12_WORKDIR/client.p12" "$P12_WORKDIR/management-ca.pem" \
    "$P12_WORKDIR/ejbca-cz-ca.pem" "$P12_WORKDIR/ejbca-eu-ca.pem"
}
trap cleanup_local EXIT

pod=""
while IFS= read -r candidate; do
  [[ -n $candidate ]] || continue
  ready=$(kubectl -n "$namespace" get pod "$candidate" -o jsonpath='{.status.conditions[?(@.type=="Ready")].status}' || true)
  if [[ $ready == True ]]; then
    pod=$candidate
    break
  fi
done < <(kubectl -n "$namespace" get pods -l app.kubernetes.io/name=ejbca -o jsonpath='{range .items[*]}{.metadata.name}{"\n"}{end}')
[[ -n $pod ]] || fail 'V namespace edw-sbx není Ready pod EJBCA. Nejprve spusťte workflow etapy 05.'

python3 scripts/ci-ejbca-registrar-p12.py prepare >/dev/null
issue=$(python3 - <<'PY'
from pathlib import Path
import os
text = Path(os.environ["P12_WORKDIR"], "job.env").read_text()
for line in text.splitlines():
    if line.startswith("ISSUE_P12="):
        print(line.split("=", 1)[1])
        break
else:
    raise SystemExit("Chybí ISSUE_P12. Hodnota se nevypisuje.")
PY
)

remote=/tmp/rp-registrar-p12
kubectl -n "$namespace" exec "$pod" -c ejbca -- sh -c "rm -rf '$remote' && mkdir -p '$remote/out' && chmod 700 '$remote'"
kubectl -n "$namespace" exec -i "$pod" -c ejbca -- sh -c "umask 077; cat > '$remote/job.env'" <"$P12_WORKDIR/job.env"
kubectl -n "$namespace" exec -i "$pod" -c ejbca -- sh -c "cat > '$remote/pod.sh' && chmod 700 '$remote/pod.sh'" \
  < scripts/ci-ejbca-registrar-p12-pod.sh
if ! kubectl -n "$namespace" exec "$pod" -c ejbca -- bash "$remote/pod.sh"; then
  kubectl -n "$namespace" exec "$pod" -c ejbca -- sh -c "rm -rf '$remote'" >/dev/null 2>&1 || true
  fail 'Konfigurace EJBCA nebo vydání P12 selhalo. Tajné hodnoty se nevypisují.'
fi

if [[ $issue == 1 ]]; then
  kubectl -n "$namespace" exec "$pod" -c ejbca -- cat "$remote/out/client.p12" >"$P12_WORKDIR/client.p12"
  chmod 600 "$P12_WORKDIR/client.p12"
fi
kubectl -n "$namespace" exec "$pod" -c ejbca -- cat "$remote/out/management-ca.pem" >"$P12_WORKDIR/management-ca.pem"
kubectl -n "$namespace" exec "$pod" -c ejbca -- cat "$remote/out/ejbca-cz-ca.pem" >"$P12_WORKDIR/ejbca-cz-ca.pem"
kubectl -n "$namespace" exec "$pod" -c ejbca -- cat "$remote/out/ejbca-eu-ca.pem" >"$P12_WORKDIR/ejbca-eu-ca.pem"
kubectl -n "$namespace" exec "$pod" -c ejbca -- sh -c "rm -rf '$remote'"

# Jen veřejné certifikáty EJBCA CA; publikace LoTE je z ConfigMapu přečte (issue #102).
grep -q 'BEGIN CERTIFICATE' "$P12_WORKDIR/ejbca-cz-ca.pem" \
  || fail 'Exportovaný certifikát EJBCA CA CZ není PEM certifikát.'
grep -q 'BEGIN CERTIFICATE' "$P12_WORKDIR/ejbca-eu-ca.pem" \
  || fail 'Exportovaný certifikát EJBCA CA EU není PEM certifikát.'
kubectl -n "$namespace" create configmap ejbca-ca-certs \
  --from-file=ejbca-cz-ca.pem="$P12_WORKDIR/ejbca-cz-ca.pem" \
  --from-file=ejbca-eu-ca.pem="$P12_WORKDIR/ejbca-eu-ca.pem" \
  --dry-run=client -o yaml | kubectl apply -f - >/dev/null
printf 'Veřejné certifikáty EJBCA CA jsou v ConfigMapu ejbca-ca-certs.\n'

python3 scripts/ci-ejbca-registrar-p12.py apply
printf 'Klientský materiál EJBCA pro registrátor je v Secretech. Registrátor se v tomto workflow nenasazuje. Tajné hodnoty se nevypisují.\n'
