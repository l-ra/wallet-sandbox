#!/usr/bin/env bash
# Diagnostika spojení registrátor -> EJBCA REST. Jen čte, nic nemění a
# nevydává certifikáty; dřívější enroll-real testovací certifikát
# CN=Diagnostika WRPAC revokuje workflow ejbca-cleanup.yaml.
# Tajné hodnoty se nevypisují; heslo P12 se předává jen přes env podu.
set -u
namespace="${NAMESPACE:-edw-sbx}"
pod="$(kubectl -n "$namespace" get pod -l app.kubernetes.io/name=rp-registrar -o jsonpath='{.items[0].metadata.name}')"
printf 'Pod registrátoru: %s\n' "$pod"
kubectl -n "$namespace" exec -i "$pod" -- python3 - <<'PY'
import os, ssl, socket, subprocess, tempfile
from pathlib import Path

def probe(label, ctx):
    try:
        with socket.create_connection(("ejbca", 8443), timeout=10) as raw:
            with ctx.wrap_socket(raw, server_hostname="ejbca") as tls:
                print(label, "TLS OK", tls.version(), tls.getpeercert().get("subject"))
                tls.sendall(b"GET /ejbca/ejbca-rest-api/v1/certificate/status HTTP/1.1\r\nHost: ejbca\r\nConnection: close\r\n\r\n")
                data = tls.recv(4096)
                print(label, "HTTP:", data[:200].decode(errors="replace").splitlines()[:3])
    except Exception as e:
        print(label, "CHYBA:", type(e).__name__, str(e)[:300])

probe("bez-klientskeho-certu", ssl._create_unverified_context())

p12 = Path("/etc/registrar/ejbca/client.p12")
print("client.p12 existuje:", p12.exists(), "velikost:", p12.stat().st_size if p12.exists() else None)
print("management-ca.pem existuje:", Path("/etc/registrar/ejbca/management-ca.pem").exists())
pw = os.environ.get("CLIENTP12_ARCHIVE_PASSWORD", "")
print("heslo P12 v env:", bool(pw))
with tempfile.TemporaryDirectory() as td:
    pem = Path(td) / "client.pem"
    env = dict(os.environ, P12PW=pw)
    r = subprocess.run(["openssl", "pkcs12", "-in", str(p12), "-out", str(pem),
                        "-nodes", "-passin", "env:P12PW"],
                       capture_output=True, text=True, env=env)
    print("openssl pkcs12 rc:", r.returncode, r.stderr.strip()[:200])
    if r.returncode == 0:
        out = subprocess.run(["openssl", "x509", "-in", str(pem), "-noout",
                              "-subject", "-issuer", "-dates"],
                             capture_output=True, text=True)
        print(out.stdout.strip())
        ctx = ssl._create_unverified_context()
        ctx.load_cert_chain(str(pem))
        probe("s-klientskym-certem", ctx)

        # Replika volání registrátoru s neplatným CSR: ukáže chybu EJBCA bez vydání certifikátu.
        import json, urllib.request
        ctx = ssl._create_unverified_context()
        try:
            ctx.load_cert_chain(str(pem))
        except Exception:
            pass
        body = json.dumps({
            "certificate_request": "-----BEGIN CERTIFICATE REQUEST-----\ninvalid\n-----END CERTIFICATE REQUEST-----",
            "certificate_profile_name": "WRPAC",
            "end_entity_profile_name": "WRPAC",
            "certificate_authority_name": "PID Issuer CA - CZ 02",
            "username": os.environ.get("EJBCA_USERNAME", ""),
            "password": os.environ.get("EJBCA_PASSWORD", ""),
            "include_chain": True,
        }).encode()
        for path in ("/ejbca/ejbca-rest-api/v1/certificate/pkcs10enroll/certificate/pkcs10enroll",
                     "/ejbca/ejbca-rest-api/v1/certificate/pkcs10enroll"):
            req = urllib.request.Request("https://ejbca:8443" + path, data=body,
                                         headers={"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, context=ctx, timeout=15) as r:
                    print("enroll", path.rsplit("/",1)[-1], r.status, r.read()[:300])
            except urllib.error.HTTPError as e:
                print("enroll", path, e.code, e.read()[:500].decode(errors="replace"))
            except Exception as e:
                print("enroll", path, "CHYBA:", type(e).__name__, str(e)[:200])

PY

ejbca_pod="$(kubectl -n "$namespace" get pod -l app.kubernetes.io/name=ejbca -o jsonpath='{.items[0].metadata.name}')"
printf 'Pod EJBCA: %s\n' "$ejbca_pod"
kubectl -n "$namespace" exec "$ejbca_pod" -- bash -c '
  rm -rf /tmp/diag-profiles && mkdir -p /tmp/diag-profiles
  /opt/keyfactor/bin/ejbca.sh ca exportprofiles -d /tmp/diag-profiles >/dev/null 2>&1 || /opt/ejbca/bin/ejbca.sh ca exportprofiles -d /tmp/diag-profiles >/dev/null 2>&1
  ls /tmp/diag-profiles
  echo "--- entityprofile WRPAC ---"
  cat /tmp/diag-profiles/entityprofile_WRPAC-*.xml
  echo "--- certprofile WRPAC (SAN/DN řádky) ---"
  grep -A3 -E "allowdnoverride|allowextensionoverride|usesubjectalternativename" /tmp/diag-profiles/certprofile_WRPAC-*.xml | head -40
'

kubectl -n "$namespace" exec "$ejbca_pod" -- bash -c '
  echo "--- editcertificateprofile help ---"
  /opt/keyfactor/bin/ejbca.sh ca editcertificateprofile --help 2>&1 | tail -40
  echo "--- entityprofile WRPAC string hodnoty ---"
  grep -E "<string>[^<]*</string>" /tmp/diag-profiles/entityprofile_WRPAC-*.xml | sort -u
'

kubectl -n "$namespace" exec "$ejbca_pod" -- bash -c '
  echo "--- pole cert profilu WRPAC ---"
  /opt/keyfactor/bin/ejbca.sh ca editcertificateprofile WRPAC -listFields 2>&1 | grep -iE "override|dn|extension" | head -20
'
