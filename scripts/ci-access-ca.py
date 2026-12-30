#!/usr/bin/env python3
"""Založí materiál access-ca do Secretů a po nasazení ověří živou službu.

prepare: podřízenou CA pod bootstrap Wallet Sandbox WRPAC CA (Secret
sandbox-pki, klíče wrpac-ca.key/wrpac-ca.crt/root.crt) zapíše do Secretu
access-ca a bearer token volajících do Secretu access-ca-auth. Existující
Secrety se znovu použijí a nikdy nepřepíší novým klíčem; tajné hodnoty se
nevypisují.

verify: rollout, veřejné health/CA/CRL přes HTTPS a interní test uvnitř
podu (vydání z CSR jen s CN + parametry entity, ověření DN/SAN/EKU/CDP,
revokace, sériové číslo v CRL; certifikát nesmí nést AIA caIssuers).
Testovací certifikát se hned revokuje,
v evidenci a CRL zůstane jen jako revokovaný záznam.
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import secrets
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

NAMESPACE = os.environ.get("NAMESPACE", "edw-sbx")
PUBLIC_BASE = "https://access-ca.sandbox.walletmap.eu"
CA_CN = "Wallet Sandbox Access CA"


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


def secret_data(name):
    result = kubectl(["-n", NAMESPACE, "get", "secret", name, "-o", "json"],
                     check=False)
    if result.returncode:
        return None
    payload = json.loads(result.stdout)
    return {k: base64.b64decode(v) for k, v in (payload.get("data") or {}).items()}


def apply_secret(name, data: dict[str, bytes]) -> None:
    payload = {
        "apiVersion": "v1", "kind": "Secret",
        "metadata": {"name": name, "namespace": NAMESPACE},
        "type": "Opaque",
        "data": {k: base64.b64encode(v).decode() for k, v in data.items()},
    }
    kubectl(["apply", "-f", "-"], stdin=json.dumps(payload))
    print(f"Kubernetes Secret {name} je založený. Obsah se nevypisuje.")


def prepare() -> None:
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    existing = secret_data("access-ca")
    if existing and {"ca.key", "ca.crt", "chain.pem"} <= set(existing):
        cert = x509.load_pem_x509_certificate(existing["ca.crt"])
        print("Secret access-ca už existuje; klíč CA se znovu použije, "
              f"CA {cert.subject.rfc4514_string()}, SHA256 "
              + hashlib.sha256(cert.public_bytes(
                  serialization.Encoding.DER)).hexdigest())
    else:
        pki = secret_data("sandbox-pki")
        if not pki or not {"wrpac-ca.key", "wrpac-ca.crt", "root.crt"} <= set(pki):
            fail("Chybí bootstrap PKI v Secretu sandbox-pki "
                 "(wrpac-ca.key, wrpac-ca.crt, root.crt). "
                 "Nejprve spusťte workflow pki-lote.yaml.")
        issuer_cert = x509.load_pem_x509_certificate(pki["wrpac-ca.crt"])
        issuer_key = serialization.load_pem_private_key(
            pki["wrpac-ca.key"], password=None)
        key = ec.generate_private_key(ec.SECP256R1())
        subject = x509.Name([
            x509.NameAttribute(NameOID.COUNTRY_NAME, "CZ"),
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Wallet Sandbox"),
            x509.NameAttribute(NameOID.COMMON_NAME, CA_CN),
        ])
        now = datetime.now(timezone.utc).replace(microsecond=0)
        not_after = min(now + timedelta(days=1825),
                        issuer_cert.not_valid_after_utc - timedelta(days=1))
        if not_after <= now:
            fail("Bootstrap WRPAC CA už neplatí; podřízenou CA nelze založit.")
        cert = (
            x509.CertificateBuilder()
            .subject_name(subject)
            .issuer_name(issuer_cert.subject)
            .public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=5))
            .not_valid_after(not_after)
            .add_extension(x509.BasicConstraints(ca=True, path_length=0), True)
            .add_extension(x509.KeyUsage(
                digital_signature=False, content_commitment=False,
                key_encipherment=False, data_encipherment=False,
                key_agreement=False, key_cert_sign=True, crl_sign=True,
                encipher_only=False, decipher_only=False), True)
            .add_extension(x509.SubjectKeyIdentifier.from_public_key(
                key.public_key()), False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(
                issuer_cert.public_key()), False)
            .add_extension(x509.CRLDistributionPoints([
                x509.DistributionPoint(
                    full_name=[x509.UniformResourceIdentifier(
                        PUBLIC_BASE + "/crl/access-ca.crl")],
                    relative_name=None, reasons=None, crl_issuer=None)]), False)
            .sign(issuer_key, hashes.SHA256()))
        chain = pki["wrpac-ca.crt"].strip() + b"\n" + pki["root.crt"].strip() + b"\n"
        apply_secret("access-ca", {
            "ca.key": key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption()),
            "ca.crt": cert.public_bytes(serialization.Encoding.PEM),
            "chain.pem": chain,
        })
        print(f"Podřízená CA {subject.rfc4514_string()} pod "
              f"{issuer_cert.subject.rfc4514_string()}, platnost do "
              f"{not_after:%Y-%m-%d}, SHA256 "
              + hashlib.sha256(cert.public_bytes(
                  serialization.Encoding.DER)).hexdigest())

    auth = secret_data("access-ca-auth")
    if auth and auth.get("token"):
        print("Secret access-ca-auth už existuje; token se znovu použije.")
    else:
        apply_secret("access-ca-auth",
                     {"token": secrets.token_urlsafe(48).encode()})


# Běží uvnitř podu access-ca: token čte z prostředí podu, ven pošle jen
# sériové číslo revokovaného testovacího certifikátu a souhrn kontrol.
IN_POD_TEST = r'''
import json, os, urllib.error, urllib.request
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

base = "http://127.0.0.1:8080"
token = os.environ["ACCESS_CA_TOKEN"]

def call(method, path, body=None, auth=True):
    req = urllib.request.Request(
        base + path, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json",
                 **({"Authorization": "Bearer " + token} if auth else {})})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read()
            return resp.status, json.loads(raw) if raw[:1] == b"{" else raw
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()

status, _ = call("POST", "/v1/certificates", {}, auth=False)
assert status == 401, status

key = ec.generate_private_key(ec.SECP256R1())
csr = (x509.CertificateSigningRequestBuilder()
       .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test")]))
       .sign(key, hashes.SHA256()))
status, issued = call("POST", "/v1/certificates", {
    "csr_pem": csr.public_bytes(serialization.Encoding.PEM).decode(),
    "subject": {"common_name": "Access CA Test",
                "organization": "Wallet Sandbox",
                "country": "CZ",
                "organization_identifier": "EORCZ-CZ-SANDBOX-TEST"},
    "san_dns": ["access-ca-test.sandbox.walletmap.eu"],
    "san_uri": ["https://access-ca-test.sandbox.walletmap.eu/"],
    "validity_days": 30,
})
assert status == 201, (status, issued)
cert = x509.load_pem_x509_certificate(issued["certificate_pem"].encode())
org_id = cert.subject.get_attributes_for_oid(
    x509.ObjectIdentifier("2.5.4.97"))[0].value
assert org_id == "EORCZ-CZ-SANDBOX-TEST", org_id
san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
assert san.get_values_for_type(x509.DNSName) == ["access-ca-test.sandbox.walletmap.eu"]
assert san.get_values_for_type(x509.UniformResourceIdentifier) == \
    ["https://access-ca-test.sandbox.walletmap.eu/"]
eku = cert.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
assert list(eku) == [ExtendedKeyUsageOID.CLIENT_AUTH]
cdp = cert.extensions.get_extension_for_class(
    x509.CRLDistributionPoints).value[0].full_name[0].value
assert cdp == "https://access-ca.sandbox.walletmap.eu/crl/access-ca.crl", cdp
try:
    cert.extensions.get_extension_for_class(x509.AuthorityInformationAccess)
    raise AssertionError("Vydaný certifikát nesmí nést AIA.")
except x509.ExtensionNotFound:
    pass
ca = x509.load_pem_x509_certificate(issued["ca_certificate_pem"].encode())
ca.public_key().verify(cert.signature, cert.tbs_certificate_bytes,
                       ec.ECDSA(cert.signature_hash_algorithm))

serial = issued["serial_number"]
status, revoked = call("POST", f"/v1/certificates/{serial}/revoke",
                       {"reason": "cessation_of_operation"})
assert status == 200 and revoked["status"] == "revoked", (status, revoked)
req = urllib.request.Request(base + "/crl/access-ca.crl")
with urllib.request.urlopen(req, timeout=30) as resp:
    crl = x509.load_der_x509_crl(resp.read())
assert crl.get_revoked_certificate_by_serial_number(int(serial, 16)) is not None
print(json.dumps({"serial_number": serial, "issuer": cert.issuer.rfc4514_string(),
                  "crl_number": revoked["crl_number"]}))
'''


def public_get(path: str) -> bytes:
    req = urllib.request.Request(PUBLIC_BASE + path,
                                 headers={"User-Agent": "wallet-sandbox-ci"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read()


def verify() -> None:
    from cryptography import x509

    kubectl(["-n", NAMESPACE, "rollout", "status", "deployment/access-ca",
             "--timeout=5m"])
    print("Rollout access-ca je hotový.")

    # Veřejné HTTPS může chvíli čekat na cert-manager; opakuj pokusy.
    health = None
    for attempt in range(30):
        try:
            health = json.loads(public_get("/health"))
            if health.get("status") == "ok":
                break
        except (urllib.error.URLError, ValueError):
            pass
        if attempt == 29:
            fail("Veřejné https://access-ca.sandbox.walletmap.eu/health "
                 "neodpovídá ok.")
        time.sleep(10)
    if health.get("version") != "0.1.1":
        fail(f"Veřejné health hlásí verzi {health.get('version')!r}, čeká se 0.1.1.")
    print(f"Veřejné health ok: verze {health['version']}, "
          f"{health['ca_subject']}, CRL číslo {health['crl_number']}, "
          f"evidence {health['certificates']}.")

    ca_cert = x509.load_pem_x509_certificate(public_get("/ca.crt"))
    crl = x509.load_der_x509_crl(public_get("/crl/access-ca.crl"))
    if crl.issuer != ca_cert.subject:
        fail("Veřejné CRL nevydala access-ca.")
    if not crl.is_signature_valid(ca_cert.public_key()):
        fail("Podpis veřejného CRL nesedí s certifikátem CA.")
    print("Veřejné CRL ok: vydavatel i podpis sedí, další vydání "
          f"{crl.next_update_utc:%Y-%m-%d}.")

    # Vydávání nesmí být vidět zvenku; ingress /v1 nepouští.
    try:
        public_get("/v1/certificates")
        fail("Veřejné /v1/certificates odpovědělo; ingress ho má blokovat.")
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            fail(f"Veřejné /v1/certificates vrátilo {exc.code}, čeká se 404.")
    print("Veřejné /v1/certificates vrací 404; API je jen interní.")

    pod = kubectl(["-n", NAMESPACE, "get", "pods",
                   "-l", "app.kubernetes.io/name=access-ca",
                   "-o", "jsonpath={.items[0].metadata.name}"]).stdout.strip()
    if not pod:
        fail("Pod access-ca se nenašel.")
    result = kubectl(["-n", NAMESPACE, "exec", "-i", pod, "--",
                      "python3", "-"], stdin=IN_POD_TEST, check=False)
    if result.returncode:
        print(result.stdout[-2000:], file=sys.stderr)
        fail("Interní test vydání a revokace v podu selhal.")
    summary = json.loads(result.stdout.strip().splitlines()[-1])
    print(f"Interní test ok: vydán bez AIA a revokován certifikát "
          f"{summary['serial_number']} od {summary['issuer']}, "
          f"CRL číslo {summary['crl_number']}.")

    crl = x509.load_der_x509_crl(public_get("/crl/access-ca.crl"))
    if crl.get_revoked_certificate_by_serial_number(
            int(summary["serial_number"], 16)) is None:
        fail("Revokovaný testovací certifikát není ve veřejném CRL.")
    print("Revokace testovacího certifikátu je vidět ve veřejném CRL; "
          "platný testovací certifikát po ověření nezůstává.")


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "prepare":
        prepare()
    elif command == "verify":
        verify()
    else:
        fail("Použití: ci-access-ca.py prepare|verify")
