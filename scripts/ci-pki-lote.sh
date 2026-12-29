#!/usr/bin/env bash
# V Actions založí nebo znovu použije sandboxovou PKI, podepíše LoTE a publikuje je na trust PVC.
# Tajné hodnoty, privátní klíče ani obsah Secretů nevypisuje.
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
command -v node >/dev/null || fail 'Chybí node.'

if [[ -z ${RUNNER_TEMP:-} ]]; then
  mkdir -p "$HOME/.cache"
fi
work=${RUNNER_TEMP:-$(mktemp -d "$HOME/.cache/wallet-sandbox-pki.XXXXXX")}
pki_dir="$work/pki"
publish_dir="$work/publish"
mkdir -p "$pki_dir" "$publish_dir"
chmod 0700 "$work" "$pki_dir"

if [[ -z $(kubectl get namespace "$namespace" --ignore-not-found -o name) ]]; then
  kubectl create namespace "$namespace"
fi

helm lint trust
helm lint trust-validator
helm upgrade --install trust trust --namespace "$namespace"
kubectl -n "$namespace" wait --for=jsonpath='{.status.phase}'=Bound pvc/trust-data --timeout=5m
kubectl -n "$namespace" rollout status deployment/trust --timeout=5m

secret=sandbox-pki
if [[ -n $(kubectl -n "$namespace" get secret "$secret" --ignore-not-found -o name) ]]; then
  printf 'Secret %s/%s už existuje; klíče se znovu použijí.\n' "$namespace" "$secret"
  mkdir -p "$pki_dir/private" "$pki_dir/public"
  chmod 0700 "$pki_dir/private"
  # Obnova jen do pracovního adresáře runneru. Obsah se nevypisuje.
  python3 - "$namespace" "$secret" "$pki_dir" <<'PY'
import base64, json, os, pathlib, subprocess, sys
namespace, secret, pki_dir = sys.argv[1:]
raw = subprocess.check_output(["kubectl", "-n", namespace, "get", "secret", secret, "-o", "json"])
data = json.loads(raw)["data"]
private = pathlib.Path(pki_dir) / "private"
public = pathlib.Path(pki_dir) / "public"
private.mkdir(parents=True, exist_ok=True)
public.mkdir(parents=True, exist_ok=True)
os.chmod(private, 0o700)
for key, value in data.items():
    target_dir = private if key.endswith(".key") else public
    path = target_dir / key
    path.write_bytes(base64.b64decode(value))
    os.chmod(path, 0o600 if key.endswith(".key") else 0o644)
for src, dest in (
    ("root.crt", "root.pem"),
    ("lote-signer.crt", "lote-signer.pem"),
    ("wallet-ca.crt", "wallet-provider-ca.pem"),
    ("pid-ca.crt", "pid-ca.pem"),
):
    source = public / src
    target = public / dest
    if source.exists() and not target.exists():
        target.write_bytes(source.read_bytes())
PY
  python3 scripts/ci-wallet-status.py prepare-pki
else
  printf 'Secret %s/%s zatím není; PKI se vygeneruje v pracovním adresáři runneru.\n' "$namespace" "$secret"
  PKI_DIR="$pki_dir" bash scripts/pki-generate.sh >/dev/null
  args=()
  for file in "$pki_dir"/private/*.key "$pki_dir"/public/*.crt "$pki_dir"/public/*.pem; do
    args+=(--from-file="$(basename "$file")=$file")
  done
  kubectl -n "$namespace" create secret generic "$secret" "${args[@]}"
  printf 'Kubernetes Secret %s/%s je založený. Obsah se nevypisuje.\n' "$namespace" "$secret"
fi

# Veřejné certifikáty EJBCA CA z etapy 05 patří do LoTE WRPACProviders (issue #102).
# Bez ConfigMapu ejbca-ca-certs se LoTE generuje jako dřív, jen s bootstrap CA.
if kubectl -n "$namespace" get configmap ejbca-ca-certs >/dev/null 2>&1; then
  mkdir -p "$pki_dir/public"
  python3 - "$namespace" "$pki_dir" <<'PY'
import json, pathlib, subprocess, sys
namespace, pki_dir = sys.argv[1:]
raw = subprocess.check_output(
    ["kubectl", "-n", namespace, "get", "configmap", "ejbca-ca-certs", "-o", "json"])
data = json.loads(raw).get("data") or {}
public = pathlib.Path(pki_dir) / "public"
for key, dest in (("ejbca-cz-ca.pem", "ejbca-cz-ca.crt"),
                  ("ejbca-eu-ca.pem", "ejbca-eu-ca.crt")):
    pem = data.get(key) or ""
    if "BEGIN CERTIFICATE" not in pem:
        raise SystemExit(f"ConfigMap ejbca-ca-certs nemá platný certifikát {key}.")
    (public / dest).write_text(pem)
print("Veřejné certifikáty EJBCA CA se přidají do LoTE WRPACProviders.")
PY
else
  printf 'ConfigMap ejbca-ca-certs zatím není; LoTE WRPACProviders bude jen s bootstrap CA.\n'
fi

# Veřejný certifikát access-ca patří do LoTE WRPACProviders (issue #162).
# Bere se z veřejného /ca.crt a ověří se subject i řetěz pod bootstrap
# WRPAC CA; bez něj publikace selže, aby důvěryhodná entita tiše nezmizela.
mkdir -p "$pki_dir/public"
access_ca_ok=false
for attempt in 1 2 3 4 5 6; do
  if curl --silent --show-error --fail --max-time 30 \
      https://access-ca.sandbox.walletmap.eu/ca.crt \
      -o "$pki_dir/public/access-ca.crt"; then
    access_ca_ok=true
    break
  fi
  sleep 10
done
if [[ $access_ca_ok != true ]]; then
  fail 'Veřejný certifikát access-ca z https://access-ca.sandbox.walletmap.eu/ca.crt se nepodařilo stáhnout.'
fi
subject=$(openssl x509 -in "$pki_dir/public/access-ca.crt" -noout -subject -nameopt RFC2253)
if [[ $subject != *"CN=Wallet Sandbox Access CA"* ]]; then
  fail "Veřejný certifikát access-ca má neočekávaný subject: ${subject}"
fi
if ! openssl verify -CAfile "$pki_dir/public/root.crt" \
    -untrusted "$pki_dir/public/wrpac-ca.crt" \
    "$pki_dir/public/access-ca.crt" >/dev/null; then
  fail 'Certifikát access-ca neověřil řetěz pod bootstrap WRPAC CA a kořenem.'
fi
printf 'Veřejný certifikát access-ca se přidá do LoTE WRPACProviders; řetěz pod WRPAC CA sedí.\n'

sequence=1
if kubectl -n "$namespace" get configmap lote-publication >/dev/null 2>&1; then
  current=$(kubectl -n "$namespace" get configmap lote-publication -o jsonpath='{.data.sequence}')
  if [[ $current =~ ^[0-9]+$ ]]; then
    sequence=$((current + 1))
  fi
fi

npm ci --prefix lote --silent
PKI_DIR="$pki_dir" LOTE_OUT="$publish_dir" LOTE_SEQUENCE="$sequence" node lote/generate.mjs >/dev/null
PKI_DIR="$pki_dir" LOTE_OUT="$publish_dir" node lote/verify.mjs

kubectl -n "$namespace" create configmap trust-lote-files --from-file="$publish_dir" --dry-run=client -o yaml |
  kubectl apply -f -

job="trust-lote-publish-${sequence}"
kubectl -n "$namespace" delete job "$job" --ignore-not-found >/dev/null
cat <<EOF | kubectl -n "$namespace" apply -f -
apiVersion: batch/v1
kind: Job
metadata:
  name: ${job}
spec:
  backoffLimit: 1
  template:
    spec:
      restartPolicy: Never
      automountServiceAccountToken: false
      securityContext:
        runAsNonRoot: true
        runAsUser: 101
        fsGroup: 101
        seccompProfile:
          type: RuntimeDefault
      containers:
        - name: publish
          image: nginxinc/nginx-unprivileged:1.30.6-alpine
          command: ["sh", "-c", "cp -R /publish/. /data/"]
          securityContext:
            allowPrivilegeEscalation: false
            capabilities:
              drop: [ALL]
          volumeMounts:
            - name: data
              mountPath: /data
            - name: publish
              mountPath: /publish
      volumes:
        - name: data
          persistentVolumeClaim:
            claimName: trust-data
        - name: publish
          configMap:
            name: trust-lote-files
EOF
kubectl -n "$namespace" wait --for=condition=complete "job/${job}" --timeout=5m

kubectl -n "$namespace" create configmap lote-publication \
  --from-literal=sequence="$sequence" --dry-run=client -o yaml |
  kubectl apply -f -

python3 scripts/ci-wallet-status.py prepare-truststore

helm upgrade --install trust-validator trust-validator --namespace "$namespace"
kubectl -n "$namespace" rollout restart deployment/trust-validator
if ! kubectl -n "$namespace" rollout status deployment/trust-validator --timeout=5m; then
  bash scripts/ci-rollout-diagnose.sh "$namespace" deployment/trust-validator || true
  fail 'Rollout Trust Validatoru selhal. Stav a ne-tajné logy jsou výše.'
fi
printf 'PKI a LoTE jsou připravené k ověření HTTPS. Cílové ověření provede další krok workflow.\n'
