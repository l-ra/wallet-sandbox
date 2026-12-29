#!/usr/bin/env python3
"""Lokální test klienta access-ca v image registrátoru proti mocku access-ca.

Bez clusteru a bez tajných hodnot. Vyžaduje cryptography
(images/access-ca/requirements.txt). Ověří sestavení payloadu z CSR
registrátoru (DN včetně organizationIdentifier, SAN DNS+URI), vydání
v tvaru upstream cesty a revokaci.
"""
import base64
import importlib.util
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location(
    "registrar_access_ca", ROOT / "images/rp-registrar/access_ca.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

seen = {}


class MockAccessCa(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, obj):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        seen.setdefault("calls", []).append(
            (self.path, self.headers.get("Authorization"), body))
        if self.path == "/v1/certificates":
            if self.headers.get("Authorization") != "Bearer test-token":
                return self.reply(401, {"detail": "unauthorized"})
            return self.reply(201, {
                "certificate_der_b64": base64.b64encode(b"DERCERT").decode(),
                "serial_number": "AB12",
            })
        if self.path == "/v1/certificates/AB12/revoke":
            return self.reply(200, {"status": "revoked", "crl_number": 3})
        return self.reply(404, {"detail": "not found"})


def main():
    server = ThreadingHTTPServer(("127.0.0.1", 0), MockAccessCa)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        key = ec.generate_private_key(ec.SECP256R1())
        csr = (x509.CertificateSigningRequestBuilder()
               .subject_name(x509.Name([
                   x509.NameAttribute(NameOID.COMMON_NAME,
                                      "RP Verifier sandbox"),
                   x509.NameAttribute(NameOID.COUNTRY_NAME, "CZ"),
                   x509.NameAttribute(NameOID.ORGANIZATION_NAME,
                                      "Wallet Sandbox"),
                   x509.NameAttribute(x509.ObjectIdentifier("2.5.4.97"),
                                      "EORCZ-CZ-SANDBOX-001")]))
               .add_extension(x509.SubjectAlternativeName([
                   x509.UniformResourceIdentifier(
                       "https://rp-verifier.sandbox.walletmap.eu/"),
                   x509.DNSName("rp-verifier.sandbox.walletmap.eu")]), False)
               .sign(key, hashes.SHA256()))
        csr_pem = csr.public_bytes(serialization.Encoding.PEM).decode()
        payload = mod.build_payload(csr_pem)
        assert payload["subject"] == {
            "common_name": "RP Verifier sandbox", "country": "CZ",
            "organization": "Wallet Sandbox",
            "organization_identifier": "EORCZ-CZ-SANDBOX-001"}, payload
        assert payload["san_dns"] == ["rp-verifier.sandbox.walletmap.eu"]
        assert payload["san_uri"] == [
            "https://rp-verifier.sandbox.walletmap.eu/"]

        result = mod.EnrollResponse(
            mod.enroll(base + "/v1/certificates", payload, "test-token")).json()
        assert base64.b64decode(result["certificate"]) == b"DERCERT"
        assert result["serial_number"] == "AB12"
        path, auth, body = seen["calls"][0]
        assert auth == "Bearer test-token"
        assert body["subject"]["organization_identifier"] == \
            "EORCZ-CZ-SANDBOX-001"

        revoked = mod.revoke(base, "AB12", "test-token")
        assert revoked["status"] == "revoked"

        try:
            mod.enroll(base + "/v1/certificates", payload, "")
        except RuntimeError:
            pass
        else:
            raise AssertionError("Bez tokenu se nesmí volat access-ca.")
        try:
            mod.enroll(base + "/v1/certificates", payload, "spatny")
        except RuntimeError as exc:
            assert "401" in str(exc)
        else:
            raise AssertionError("Špatný token musí skončit chybou.")
    finally:
        server.shutdown()
    print("Test klienta access-ca registrátoru prošel.")


if __name__ == "__main__":
    main()
