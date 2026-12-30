#!/usr/bin/env python3
"""Lokální test access-ca: vlastní CA hierarchie, vydání, revokace, CRL.

Bez clusteru a bez tajných hodnot. Vyžaduje cryptography
(images/access-ca/requirements.txt).
"""
import importlib.util
import json
import os
import tempfile
import threading
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

ROOT = Path(__file__).parent.parent
ORG_ID = x509.ObjectIdentifier("2.5.4.97")


def make_ca(cn, issuer_cert=None, issuer_key=None, path_length=None):
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([
        x509.NameAttribute(NameOID.COUNTRY_NAME, "CZ"),
        x509.NameAttribute(NameOID.ORGANIZATION_NAME, "Wallet Sandbox"),
        x509.NameAttribute(NameOID.COMMON_NAME, cn),
    ])
    now = datetime.now(timezone.utc)
    builder = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(issuer_cert.subject if issuer_cert else subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(days=1825))
        .add_extension(x509.BasicConstraints(ca=True, path_length=path_length), True)
        .add_extension(x509.KeyUsage(
            digital_signature=False, content_commitment=False,
            key_encipherment=False, data_encipherment=False,
            key_agreement=False, key_cert_sign=True, crl_sign=True,
            encipher_only=False, decipher_only=False), True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), False))
    return key, builder.sign(issuer_key or key, hashes.SHA256())


def pem_cert(cert):
    return cert.public_bytes(serialization.Encoding.PEM)


def pem_key(key):
    return key.private_bytes(serialization.Encoding.PEM,
                             serialization.PrivateFormat.PKCS8,
                             serialization.NoEncryption())


with tempfile.TemporaryDirectory() as tmp:
    tmp = Path(tmp)
    root_key, root = make_ca("Wallet Sandbox Root CA")
    wrpac_key, wrpac = make_ca("Wallet Sandbox WRPAC CA", root, root_key, 0)
    ca_key, ca = make_ca("Wallet Sandbox Access CA", wrpac, wrpac_key, 0)
    (tmp / "ca.crt").write_bytes(pem_cert(ca))
    (tmp / "ca.key").write_bytes(pem_key(ca_key))
    (tmp / "chain.pem").write_bytes(pem_cert(wrpac) + pem_cert(root))

    os.environ.update({
        "ACCESS_CA_TOKEN": "test-token",
        "ACCESS_CA_CERT_FILE": str(tmp / "ca.crt"),
        "ACCESS_CA_KEY_FILE": str(tmp / "ca.key"),
        "ACCESS_CA_CHAIN_FILE": str(tmp / "chain.pem"),
        "ACCESS_CA_DB_PATH": str(tmp / "evidence.sqlite3"),
        "ACCESS_CA_CRL_URL": "https://access-ca.sandbox.walletmap.eu/crl/access-ca.crl",
    })
    spec = importlib.util.spec_from_file_location(
        "access_ca", ROOT / "images/access-ca/server.py")
    server = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(server)
    server.TOKEN = os.environ["ACCESS_CA_TOKEN"]
    server.CA = server.load_ca()
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    def call(method, path, body=None, token="test-token"):
        req = urllib.request.Request(
            base + path, method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Content-Type": "application/json",
                     **({"Authorization": f"Bearer {token}"} if token else {})})
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                raw = resp.read()
                return resp.status, json.loads(raw) if raw[:1] == b"{" else raw
        except urllib.error.HTTPError as exc:
            raw = exc.read()
            return exc.code, json.loads(raw) if raw[:1] == b"{" else raw

    subject = {"common_name": "EUDIPLO sandbox", "organization": "Wallet Sandbox",
               "country": "CZ", "organization_identifier": "EORCZ-CZ-SANDBOX-001"}
    san = {"san_dns": ["eudiplo.sandbox.walletmap.eu"],
           "san_uri": ["https://eudiplo.sandbox.walletmap.eu/"]}

    # Health a CRL jsou veřejné, vydávání bez tokenu ne.
    status, health = call("GET", "/health", token=None)
    assert status == 200 and health["status"] == "ok", health
    assert health["version"] == "0.1.1", health
    assert "CN=Wallet Sandbox Access CA" in health["ca_subject"]
    status, _ = call("POST", "/v1/certificates", {}, token=None)
    assert status == 401
    status, _ = call("POST", "/v1/certificates", {}, token="spatny")
    assert status == 401

    # CSR jen s CN (jako z EUDIPLO) + parametry entity doplní plné DN.
    leaf_key = ec.generate_private_key(ec.SECP256R1())
    csr = (x509.CertificateSigningRequestBuilder()
           .subject_name(x509.Name(
               [x509.NameAttribute(NameOID.COMMON_NAME, "key-id")]))
           .sign(leaf_key, hashes.SHA256()))
    status, issued = call("POST", "/v1/certificates", {
        "csr_pem": csr.public_bytes(serialization.Encoding.PEM).decode(),
        "subject": subject, **san})
    assert status == 201, issued
    cert = x509.load_pem_x509_certificate(issued["certificate_pem"].encode())
    assert cert.subject.get_attributes_for_oid(ORG_ID)[0].value == "EORCZ-CZ-SANDBOX-001"
    assert cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)[0].value == "EUDIPLO sandbox"
    assert cert.issuer == ca.subject
    san_ext = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert san_ext.get_values_for_type(x509.DNSName) == ["eudiplo.sandbox.walletmap.eu"]
    assert san_ext.get_values_for_type(x509.UniformResourceIdentifier) == \
        ["https://eudiplo.sandbox.walletmap.eu/"]
    eku = cert.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
    assert list(eku) == [ExtendedKeyUsageOID.CLIENT_AUTH]
    cdp = cert.extensions.get_extension_for_class(
        x509.CRLDistributionPoints).value[0].full_name[0].value
    assert cdp == "https://access-ca.sandbox.walletmap.eu/crl/access-ca.crl"
    # Bez AIA caIssuers: EUDIPLO by přes ni připojilo CA do x5c podepsaných
    # metadat a peněženka leaf-only x5c s CA jako LoTE kotvou by to odmítla.
    try:
        cert.extensions.get_extension_for_class(x509.AuthorityInformationAccess)
        raise AssertionError("Vydaný certifikát nesmí nést AIA.")
    except x509.ExtensionNotFound:
        pass
    ca.public_key().verify(cert.signature, cert.tbs_certificate_bytes,
                           ec.ECDSA(cert.signature_hash_algorithm))
    assert issued["chain_pem"].count("BEGIN CERTIFICATE") == 3
    serial = issued["serial_number"]
    assert int(serial, 16) == cert.serial_number

    # Bez organizationIdentifier se nevydá, ať už DN přijde odkudkoli.
    bad = dict(subject)
    del bad["organization_identifier"]
    status, problem = call("POST", "/v1/certificates", {
        "csr_pem": csr.public_bytes(serialization.Encoding.PEM).decode(),
        "subject": bad, **san})
    assert status == 400 and "2.5.4.97" in problem["detail"], problem
    status, _ = call("POST", "/v1/certificates", {
        "generate_key": True, "subject": subject, "san_dns": san["san_dns"]})
    assert status == 400  # chybí san_uri

    # Parametry entity s veřejným klíčem a s generovaným klíčem.
    status, by_params = call("POST", "/v1/certificates", {
        "public_key_pem": leaf_key.public_key().public_bytes(
            serialization.Encoding.PEM,
            serialization.PublicFormat.SubjectPublicKeyInfo).decode(),
        "subject": subject, **san, "validity_days": 90})
    assert status == 201 and "private_key_pem" not in by_params, by_params
    status, generated = call("POST", "/v1/certificates", {
        "generate_key": True, "subject": subject, **san})
    assert status == 201 and "BEGIN PRIVATE KEY" in generated["private_key_pem"]

    # Evidence: detail, seznam, neznámé sériové číslo.
    status, detail = call("GET", f"/v1/certificates/{serial}")
    assert status == 200 and detail["status"] == "valid"
    status, listing = call("GET", "/v1/certificates?status=valid")
    assert status == 200 and len(listing["certificates"]) == 3
    status, _ = call("GET", "/v1/certificates/00FF")
    assert status == 404

    # CRL před revokací je prázdné a platně podepsané.
    status, raw = call("GET", "/crl/access-ca.crl", token=None)
    crl = x509.load_der_x509_crl(raw)
    assert list(crl) == [] and crl.is_signature_valid(ca.public_key())
    assert crl.issuer == ca.subject

    # Revokace se projeví v CRL, opakovaná revokace je idempotentní.
    status, revoked = call("POST", f"/v1/certificates/{serial}/revoke",
                           {"reason": "cessation_of_operation"})
    assert status == 200 and revoked["status"] == "revoked"
    assert revoked["already_revoked"] is False
    status, again = call("POST", f"/v1/certificates/{serial}/revoke", {})
    assert status == 200 and again["already_revoked"] is True
    assert again["crl_number"] == revoked["crl_number"]
    status, raw = call("GET", "/crl/access-ca.crl", token=None)
    crl = x509.load_der_x509_crl(raw)
    entry = crl.get_revoked_certificate_by_serial_number(cert.serial_number)
    assert entry is not None
    reason = entry.extensions.get_extension_for_class(x509.CRLReason).value.reason
    assert reason == x509.ReasonFlags.cessation_of_operation
    assert crl.is_signature_valid(ca.public_key())
    number = crl.extensions.get_extension_for_class(x509.CRLNumber).value.crl_number
    assert number == revoked["crl_number"] == 2
    status, detail = call("GET", f"/v1/certificates/{serial}")
    assert detail["status"] == "revoked"
    status, health = call("GET", "/health", token=None)
    assert health["certificates"] == {"valid": 2, "revoked": 1}

print("Test access-ca prošel: lokální CA, vydání z CSR i parametrů, "
      "organizationIdentifier, SAN, EKU, CDP bez AIA, revokace a CRL.")
