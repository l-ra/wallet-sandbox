#!/usr/bin/env python3
"""Po nasazení registrátoru ověří vydání přístupového certifikátu přes access-ca.

Běží ve workflow helm-install.yaml pro chart rp-registrar. Uvnitř podu
registrátoru použije patchované upstream funkce getJsonBody a
http_post_requests_with_custom_ssl_context (tedy stejnou cestu jako
POST /wallet_rp/certificate, jen bez operátorského PID a záznamu
registrace), vydá testovací certifikát, ověří DN včetně
organizationIdentifier, SAN, EKU a CDP a hned ho revokuje. Ven z podu
jde jen sériové číslo revokovaného testovacího certifikátu; platný
testovací certifikát po ověření nezůstává a token se nevypisuje.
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
import base64, json, os
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from app.EJBCA_and_DB_func import getJsonBody, http_post_requests_with_custom_ssl_context
from app.access_ca import revoke

key = ec.generate_private_key(ec.SECP256R1())
csr = (x509.CertificateSigningRequestBuilder()
       .subject_name(x509.Name([
           x509.NameAttribute(NameOID.COMMON_NAME, "Access CA Registrar Test"),
           x509.NameAttribute(NameOID.COUNTRY_NAME, "CZ"),
           x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Wallet Sandbox"),
           x509.NameAttribute(x509.ObjectIdentifier("2.5.4.97"),
                              "EORCZ-CZ-SANDBOX-TEST")]))
       .add_extension(x509.SubjectAlternativeName([
           x509.UniformResourceIdentifier(
               "https://registrar-test.sandbox.walletmap.eu/"),
           x509.DNSName("registrar-test.sandbox.walletmap.eu")]), False)
       .sign(key, hashes.SHA256()))
csr_pem = csr.public_bytes(serialization.Encoding.PEM).decode()
body = getJsonBody(csr_pem, "Wallet Sandbox Access CA", "CZ")
assert body["subject"]["organization_identifier"] == "EORCZ-CZ-SANDBOX-TEST", body
base = os.environ.get("ACCESS_CA_URL", "http://access-ca:8080").rstrip("/")
response = http_post_requests_with_custom_ssl_context(
    None, None, None, base + "/v1/certificates", body, {}).json()
cert = x509.load_der_x509_certificate(base64.b64decode(response["certificate"]))
org_id = cert.subject.get_attributes_for_oid(
    x509.ObjectIdentifier("2.5.4.97"))[0].value
assert org_id == "EORCZ-CZ-SANDBOX-TEST", org_id
san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
assert san.get_values_for_type(x509.DNSName) == [
    "registrar-test.sandbox.walletmap.eu"]
assert san.get_values_for_type(x509.UniformResourceIdentifier) == [
    "https://registrar-test.sandbox.walletmap.eu/"]
eku = cert.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
assert list(eku) == [ExtendedKeyUsageOID.CLIENT_AUTH]
cdp = cert.extensions.get_extension_for_class(
    x509.CRLDistributionPoints).value[0].full_name[0].value
assert cdp == "https://access-ca.sandbox.walletmap.eu/crl/access-ca.crl", cdp
serial = response["serial_number"]
revoked = revoke(base, serial, os.environ.get("ACCESS_CA_TOKEN", ""))
assert revoked["status"] == "revoked", revoked
print(json.dumps({"serial_number": serial,
                  "subject": cert.subject.rfc4514_string(),
                  "issuer": cert.issuer.rfc4514_string()}))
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

    kubectl(["-n", NAMESPACE, "rollout", "status", "deployment/rp-registrar",
             "--timeout=5m"])
    print("Rollout registrátoru je hotový.")
    pod = ready_pod("app.kubernetes.io/name=rp-registrar")
    result = kubectl(["-n", NAMESPACE, "exec", "-i", pod, "--",
                      "python3", "-"], stdin=IN_POD_TEST, check=False)
    if result.returncode:
        print(result.stdout[-2000:], file=sys.stderr)
        print(result.stderr[-2000:], file=sys.stderr)
        fail("Test vydání přes access-ca v podu registrátoru selhal.")
    summary = json.loads(result.stdout.strip().splitlines()[-1])
    print(f"Registrátor vydal přes access-ca testovací certifikát "
          f"{summary['serial_number']} ({summary['subject']}) od "
          f"{summary['issuer']} a hned ho revokoval.")

    req = urllib.request.Request(
        PUBLIC_CRL, headers={"User-Agent": "wallet-sandbox-ci"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        crl = x509.load_der_x509_crl(resp.read())
    if crl.get_revoked_certificate_by_serial_number(
            int(summary["serial_number"], 16)) is None:
        fail("Revokovaný testovací certifikát registrátoru není ve veřejném CRL.")
    print("Revokace je vidět ve veřejném CRL; platný testovací certifikát "
          "po ověření nezůstává.")

    req = urllib.request.Request(
        "https://rp-registry.sandbox.walletmap.eu/",
        headers={"User-Agent": "wallet-sandbox-ci"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        if resp.status != 200:
            fail(f"Veřejné HTTPS registrátoru vrátilo {resp.status}.")
    print("Veřejné HTTPS registrátoru vrací 200.")


if __name__ == "__main__":
    main()
