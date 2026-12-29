#!/usr/bin/env python3
"""Po nasazení UI registrátoru ověří hub shim cestu k access-ca.

Běží ve workflow helm-install.yaml pro chart rp-registrar-ui. Uvnitř
podu UI použije funkce shimu access_ca_enroll a access_ca_revoke
s CSR jen s CN, jaké posílá EUDIPLO: DN včetně
organizationIdentifier=EORCZ-CZ-SANDBOX-001 doplní access-ca podle
registrace a SAN nese host EUDIPLO. Testovací certifikát se hned
revokuje a revokace se ověří ve veřejném CRL; platný testovací
certifikát nezůstává. Plná HTTP cesta shimu vyžaduje operátorský
hash_pid, tu ověří až Lu z EUDIPLO; lokální test
scripts/test-rp-registrar-ui.py ji pokrývá proti mocku access-ca.
Token se nevypisuje.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.request

NAMESPACE = os.environ.get("NAMESPACE", "edw-sbx")
PUBLIC_CRL = "https://access-ca.sandbox.walletmap.eu/crl/access-ca.crl"

IN_POD_TEST = r'''
import json, subprocess, sys
sys.path.insert(0, "/app")
import server

# Pod má read-only root filesystem a žádný tmp volume; CSR jde přes stdout.
# Jednorázový úklid: ověření z běhu 52610252341 vydalo testovací
# certifikát a spadlo před revokací. Revokují se jen platné certifikáty
# EUDIPLO sandbox vydané před 2026-12-29T21:00Z, tedy před jakoukoli
# reálnou registrací EUDIPLO; pozdější certifikáty se nedotknou.
listing = server.access_ca_call(
    "GET", "/v1/certificates?status=valid&limit=100")
for entry in listing.get("certificates", []):
    if "CN=EUDIPLO sandbox" in entry["subject"] \
            and entry["created_at"] < "2026-12-29T21:00:00Z":
        server.access_ca_revoke(entry["serial_number"])
csr_pem = subprocess.run(
    ["openssl", "req", "-newkey", "ec", "-pkeyopt",
     "ec_paramgen_curve:P-256", "-nodes", "-keyout", "/dev/null",
     "-subj", "/CN=eudiplo-access"],
    check=True, capture_output=True, text=True).stdout
der, serial = server.access_ca_enroll(csr_pem)
try:
    text = subprocess.run(
        ["openssl", "x509", "-inform", "DER", "-noout", "-subject",
         "-issuer", "-ext",
         "subjectAltName,extendedKeyUsage,crlDistributionPoints"],
        input=der, capture_output=True).stdout.decode()
finally:
    # Revokace před asserty, aby po ověření nikdy nezůstal platný
    # testovací certifikát, ani když kontrola selže.
    revoked = server.access_ca_revoke(serial)
assert revoked["status"] == "revoked", revoked
assert "EORCZ-CZ-SANDBOX-001" in text, text
assert "EUDIPLO sandbox" in text, text
assert "Wallet Sandbox Access CA" in text, text
assert "DNS:eudiplo.sandbox.walletmap.eu" in text, text
assert "URI:https://eudiplo.sandbox.walletmap.eu/" in text, text
assert "TLS Web Client Authentication" in text, text
assert "access-ca.sandbox.walletmap.eu/crl/access-ca.crl" in text, text
subject = [line for line in text.splitlines()
           if line.startswith("subject=")][0]
print(json.dumps({"serial_number": serial, "subject": subject}))
'''


def fail(message: str) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(1)


def kubectl(args, stdin=None, check=True):
    result = subprocess.run(["kubectl", *args], input=stdin,
                            capture_output=True, text=True)
    if check and result.returncode:
        fail("Příkaz kubectl selhal. Výstup se kvůli možným tajným "
             "hodnotám nevypisuje.")
    return result


def ready_pod(label):
    """Nejnovější Ready pod podle labelu; starý pod při rolloutu přeskočí."""
    raw = kubectl(["-n", NAMESPACE, "get", "pods", "-l", label,
                   "-o", "json"]).stdout
    pods = []
    for item in json.loads(raw).get("items", []):
        conditions = {c.get("type"): c.get("status")
                      for c in item.get("status", {}).get("conditions", [])}
        if item.get("status", {}).get("phase") == "Running" \
                and conditions.get("Ready") == "True" \
                and not item.get("metadata", {}).get("deletionTimestamp"):
            pods.append(item)
    if not pods:
        fail(f"Ready pod {label} se nenašel.")
    pods.sort(key=lambda i: i["metadata"].get("creationTimestamp", ""))
    return pods[-1]["metadata"]["name"]


def main() -> None:
    from cryptography import x509

    kubectl(["-n", NAMESPACE, "rollout", "status",
             "deployment/rp-registrar-ui", "--timeout=5m"])
    print("Rollout UI registrátoru je hotový.")
    pod = ready_pod("app.kubernetes.io/name=rp-registrar-ui")
    result = kubectl(["-n", NAMESPACE, "exec", "-i", pod, "--",
                      "python3", "-"], stdin=IN_POD_TEST, check=False)
    if result.returncode:
        print(result.stdout[-2000:], file=sys.stderr)
        print(result.stderr[-2000:], file=sys.stderr)
        fail("Test hub shimu přes access-ca v podu UI selhal.")
    summary = json.loads(result.stdout.strip().splitlines()[-1])
    print(f"Hub shim vydal přes access-ca testovací certifikát "
          f"{summary['serial_number']} ({summary['subject']}) a hned ho "
          f"revokoval.")

    req = urllib.request.Request(
        PUBLIC_CRL, headers={"User-Agent": "wallet-sandbox-ci"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        crl = x509.load_der_x509_crl(resp.read())
    if crl.get_revoked_certificate_by_serial_number(
            int(summary["serial_number"], 16)) is None:
        fail("Revokovaný testovací certifikát shimu není ve veřejném CRL.")
    print("Revokace je vidět ve veřejném CRL; platný testovací certifikát "
          "po ověření nezůstává.")


if __name__ == "__main__":
    main()
