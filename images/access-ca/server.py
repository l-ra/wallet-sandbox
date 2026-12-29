#!/usr/bin/env python3
"""Lehká CA pro přístupové certifikáty (WRPAC) sandboxu.

Podřízená CA pod bootstrap Wallet Sandbox WRPAC CA. Klíč CA se čte jen
z Kubernetes Secretu namontovaného jako soubor, evidence vydaných
certifikátů je SQLite na PVC. Veřejné jsou jen /health, certifikát CA
a CRL; vydávání a revokace vyžadují bearer token a v clusteru jsou
dostupné jen přes interní Service (ingress je nepouští ven).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import ipaddress
import json
import os
import re
import sqlite3
import threading
import urllib.parse
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, rsa
from cryptography.x509.oid import AuthorityInformationAccessOID, ExtendedKeyUsageOID, NameOID

VERSION = "0.1.0"
ORG_ID_OID = x509.ObjectIdentifier("2.5.4.97")
MAX_VALIDITY_DAYS = 825
DEFAULT_VALIDITY_DAYS = 365
CRL_NEXT_UPDATE_DAYS = 7
REVOKE_REASONS = {
    "unspecified": x509.ReasonFlags.unspecified,
    "key_compromise": x509.ReasonFlags.key_compromise,
    "ca_compromise": x509.ReasonFlags.ca_compromise,
    "affiliation_changed": x509.ReasonFlags.affiliation_changed,
    "superseded": x509.ReasonFlags.superseded,
    "cessation_of_operation": x509.ReasonFlags.cessation_of_operation,
    "certificate_hold": x509.ReasonFlags.certificate_hold,
    "privilege_withdrawn": x509.ReasonFlags.privilege_withdrawn,
}
DNS_RE = re.compile(
    r"^(?=.{1,253}$)([a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)"
    r"(\.[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?)+$")


class ApiError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status = status
        self.detail = detail


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


class AccessCA:
    def __init__(self, cert_file: str, key_file: str, chain_file: str,
                 db_path: str, crl_url: str, ca_url: str):
        self.cert = x509.load_pem_x509_certificate(Path(cert_file).read_bytes())
        self.key = serialization.load_pem_private_key(
            Path(key_file).read_bytes(), password=None)
        self.chain_pem = Path(chain_file).read_text() if chain_file and Path(chain_file).exists() else ""
        self.crl_url = crl_url
        self.ca_url = ca_url
        self.lock = threading.Lock()
        Path(db_path).parent.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(db_path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        with self.lock, self.db:
            self.db.execute(
                """CREATE TABLE IF NOT EXISTS certificates (
                     serial TEXT PRIMARY KEY,
                     subject TEXT NOT NULL,
                     san_dns TEXT NOT NULL,
                     san_uri TEXT NOT NULL,
                     cert_pem TEXT NOT NULL,
                     not_before TEXT NOT NULL,
                     not_after TEXT NOT NULL,
                     status TEXT NOT NULL DEFAULT 'valid',
                     revoked_at TEXT,
                     revoke_reason TEXT,
                     created_at TEXT NOT NULL)""")
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            self.db.execute(
                "INSERT OR IGNORE INTO meta(key, value) VALUES ('crl_number', '1')")

    # ---------- pomocné ----------
    @staticmethod
    def serial_hex(serial: int) -> str:
        text = format(serial, "X")
        return text if len(text) % 2 == 0 else "0" + text

    @staticmethod
    def parse_serial(text: str) -> int:
        cleaned = text.strip().replace(":", "").replace(" ", "")
        if cleaned.lower().startswith("0x"):
            cleaned = cleaned[2:]
        if not cleaned or not re.fullmatch(r"[0-9a-fA-F]+", cleaned):
            raise ApiError(400, "serial_number musí být hexadecimální číslo.")
        return int(cleaned, 16)

    def ca_pem(self) -> str:
        return self.cert.public_bytes(serialization.Encoding.PEM).decode()

    def full_chain_pem(self) -> str:
        parts = [self.ca_pem()]
        if self.chain_pem.strip():
            parts.append(self.chain_pem.strip() + "\n")
        return "".join(parts)

    # ---------- vydávání ----------
    def _subject_from_params(self, params: dict) -> x509.Name:
        if not isinstance(params, dict):
            raise ApiError(400, "subject musí být objekt.")
        fields = [
            ("country", NameOID.COUNTRY_NAME),
            ("state", NameOID.STATE_OR_PROVINCE_NAME),
            ("locality", NameOID.LOCALITY_NAME),
            ("organization", NameOID.ORGANIZATION_NAME),
            ("organizational_unit", NameOID.ORGANIZATIONAL_UNIT_NAME),
            ("organization_identifier", ORG_ID_OID),
            ("serial_number", NameOID.SERIAL_NUMBER),
            ("given_name", NameOID.GIVEN_NAME),
            ("surname", NameOID.SURNAME),
            ("common_name", NameOID.COMMON_NAME),
        ]
        attrs = []
        for key, oid in fields:
            value = params.get(key)
            if value is None or value == "":
                continue
            if not isinstance(value, str) or len(value) > 128:
                raise ApiError(400, f"subject.{key} musí být text do 128 znaků.")
            if key == "country" and not re.fullmatch(r"[A-Z]{2}", value):
                raise ApiError(400, "subject.country musí být dvoupísmenný kód, např. CZ.")
            attrs.append(x509.NameAttribute(oid, value))
        return x509.Name(attrs)

    @staticmethod
    def _validate_subject(subject: x509.Name) -> None:
        def values(oid):
            return [a.value for a in subject.get_attributes_for_oid(oid)]
        if not values(NameOID.COMMON_NAME):
            raise ApiError(400, "DN musí obsahovat common_name (CN).")
        if not values(ORG_ID_OID):
            raise ApiError(
                400, "DN musí obsahovat organization_identifier "
                     "(OID 2.5.4.97), např. EORCZ-CZ-SANDBOX-001.")
        if not values(NameOID.ORGANIZATION_NAME):
            raise ApiError(400, "DN musí obsahovat organization (O).")
        countries = values(NameOID.COUNTRY_NAME)
        if not countries or not re.fullmatch(r"[A-Z]{2}", countries[0]):
            raise ApiError(400, "DN musí obsahovat country (C) jako dvoupísmenný kód.")

    @staticmethod
    def _validate_san(dns_names, uris):
        if not isinstance(dns_names, list) or not dns_names:
            raise ApiError(400, "san_dns musí být neprázdný seznam DNS jmen.")
        if not isinstance(uris, list) or not uris:
            raise ApiError(400, "san_uri musí být neprázdný seznam URI.")
        for name in dns_names:
            if not isinstance(name, str) or not DNS_RE.match(name):
                raise ApiError(400, f"Neplatné DNS jméno v san_dns: {name!r}")
            try:
                ipaddress.ip_address(name)
                raise ApiError(400, "san_dns nesmí obsahovat IP adresu.")
            except ValueError:
                pass
        for uri in uris:
            parsed = urllib.parse.urlparse(uri) if isinstance(uri, str) else None
            if not parsed or not parsed.scheme or not (parsed.netloc or parsed.path):
                raise ApiError(400, f"Neplatné URI v san_uri: {uri!r}")
        return list(dns_names), list(uris)

    def issue(self, body: dict) -> dict:
        if not isinstance(body, dict):
            raise ApiError(400, "Tělo požadavku musí být JSON objekt.")
        generated_key_pem = None
        csr = None
        if body.get("csr_pem"):
            try:
                csr = x509.load_pem_x509_csr(body["csr_pem"].encode())
            except Exception:
                raise ApiError(400, "csr_pem není platný PEM CSR (PKCS#10).")
            if not csr.is_signature_valid:
                raise ApiError(400, "Podpis CSR není platný.")
            public_key = csr.public_key()
            subject = csr.subject
        elif body.get("public_key_pem"):
            try:
                public_key = serialization.load_pem_public_key(
                    body["public_key_pem"].encode())
            except Exception:
                raise ApiError(400, "public_key_pem není platný PEM veřejný klíč (SPKI).")
            subject = None
        elif body.get("generate_key") is True:
            key = ec.generate_private_key(ec.SECP256R1())
            public_key = key.public_key()
            generated_key_pem = key.private_bytes(
                serialization.Encoding.PEM,
                serialization.PrivateFormat.PKCS8,
                serialization.NoEncryption()).decode()
            subject = None
        else:
            raise ApiError(
                400, "Požadavek musí nést csr_pem, public_key_pem, "
                     "nebo generate_key=true.")
        if not isinstance(public_key, (ec.EllipticCurvePublicKey, rsa.RSAPublicKey)):
            raise ApiError(400, "Podporované jsou jen EC a RSA veřejné klíče.")
        if isinstance(public_key, rsa.RSAPublicKey) and public_key.key_size < 2048:
            raise ApiError(400, "RSA klíč musí mít alespoň 2048 bitů.")

        # Parametry entity mají přednost před DN z CSR; DN z CSR se použije
        # jen tehdy, když volající subject nedodá (CSR z EUDIPLO má jen CN,
        # takže shim/registrátor subject vždy doplní podle registrace).
        if body.get("subject") is not None:
            subject = self._subject_from_params(body["subject"])
        if subject is None:
            raise ApiError(400, "Chybí subject s parametry entity.")
        self._validate_subject(subject)
        dns_names, uris = self._validate_san(body.get("san_dns"), body.get("san_uri"))

        days = body.get("validity_days", DEFAULT_VALIDITY_DAYS)
        if not isinstance(days, int) or isinstance(days, bool) \
                or not 1 <= days <= MAX_VALIDITY_DAYS:
            raise ApiError(400, f"validity_days musí být celé číslo 1–{MAX_VALIDITY_DAYS}.")

        now = datetime.now(timezone.utc).replace(microsecond=0)
        not_before = now - timedelta(minutes=5)
        not_after = now + timedelta(days=days)
        ca_not_after = self.cert.not_valid_after_utc
        if not_after > ca_not_after:
            not_after = ca_not_after
        if not_after <= now:
            raise ApiError(500, "Certifikát CA už neplatí; nelze vydávat.")

        with self.lock:
            while True:
                serial = int.from_bytes(os.urandom(16), "big") & ((1 << 127) - 1)
                if serial > 0 and not self.db.execute(
                        "SELECT 1 FROM certificates WHERE serial=?",
                        (self.serial_hex(serial),)).fetchone():
                    break
            builder = (
                x509.CertificateBuilder()
                .subject_name(subject)
                .issuer_name(self.cert.subject)
                .public_key(public_key)
                .serial_number(serial)
                .not_valid_before(not_before)
                .not_valid_after(not_after)
                .add_extension(x509.BasicConstraints(ca=False, path_length=None), True)
                .add_extension(x509.KeyUsage(
                    digital_signature=True, content_commitment=False,
                    key_encipherment=False, data_encipherment=False,
                    key_agreement=False, key_cert_sign=False, crl_sign=False,
                    encipher_only=False, decipher_only=False), True)
                .add_extension(x509.ExtendedKeyUsage(
                    [ExtendedKeyUsageOID.CLIENT_AUTH]), False)
                .add_extension(x509.SubjectAlternativeName(
                    [x509.DNSName(n) for n in dns_names]
                    + [x509.UniformResourceIdentifier(u) for u in uris]), False)
                .add_extension(x509.SubjectKeyIdentifier.from_public_key(public_key), False)
                .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(
                    self.cert.public_key()), False)
                .add_extension(x509.CRLDistributionPoints([
                    x509.DistributionPoint(
                        full_name=[x509.UniformResourceIdentifier(self.crl_url)],
                        relative_name=None, reasons=None, crl_issuer=None)]), False)
            )
            if self.ca_url:
                builder = builder.add_extension(x509.AuthorityInformationAccess([
                    x509.AccessDescription(
                        AuthorityInformationAccessOID.CA_ISSUERS,
                        x509.UniformResourceIdentifier(self.ca_url))]), False)
            cert = builder.sign(self.key, hashes.SHA256())
            cert_pem = cert.public_bytes(serialization.Encoding.PEM).decode()
            with self.db:
                self.db.execute(
                    "INSERT INTO certificates(serial, subject, san_dns, san_uri,"
                    " cert_pem, not_before, not_after, status, created_at)"
                    " VALUES (?,?,?,?,?,?,?,'valid',?)",
                    (self.serial_hex(serial), subject.rfc4514_string(),
                     json.dumps(dns_names), json.dumps(uris), cert_pem,
                     not_before.isoformat(), not_after.isoformat(), now.isoformat()))
        result = {
            "serial_number": self.serial_hex(serial),
            "certificate_pem": cert_pem,
            "certificate_der_b64": base64.b64encode(
                cert.public_bytes(serialization.Encoding.DER)).decode(),
            "chain_pem": self.full_chain_pem(),
            "ca_certificate_pem": self.ca_pem(),
            "subject": subject.rfc4514_string(),
            "issuer": self.cert.subject.rfc4514_string(),
            "san_dns": dns_names,
            "san_uri": uris,
            "not_before": not_before.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "not_after": not_after.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "status": "valid",
            "crl_url": self.crl_url,
        }
        if generated_key_pem:
            result["private_key_pem"] = generated_key_pem
        return result

    # ---------- evidence a revokace ----------
    def _row(self, serial_text: str):
        serial = self.parse_serial(serial_text)
        row = self.db.execute(
            "SELECT * FROM certificates WHERE serial=?",
            (self.serial_hex(serial),)).fetchone()
        if row is None:
            raise ApiError(404, "Certifikát s tímto sériovým číslem evidence nezná.")
        return row

    @staticmethod
    def _row_json(row, with_cert: bool = False) -> dict:
        out = {
            "serial_number": row["serial"],
            "subject": row["subject"],
            "san_dns": json.loads(row["san_dns"]),
            "san_uri": json.loads(row["san_uri"]),
            "not_before": row["not_before"],
            "not_after": row["not_after"],
            "status": row["status"],
            "revoked_at": row["revoked_at"],
            "revoke_reason": row["revoke_reason"],
            "created_at": row["created_at"],
        }
        if with_cert:
            out["certificate_pem"] = row["cert_pem"]
        return out

    def get_certificate(self, serial_text: str) -> dict:
        with self.lock:
            return self._row_json(self._row(serial_text), with_cert=True)

    def list_certificates(self, status: str | None, limit: int) -> dict:
        with self.lock:
            if status in ("valid", "revoked"):
                rows = self.db.execute(
                    "SELECT * FROM certificates WHERE status=? "
                    "ORDER BY created_at DESC LIMIT ?", (status, limit)).fetchall()
            elif status:
                raise ApiError(400, "status musí být valid nebo revoked.")
            else:
                rows = self.db.execute(
                    "SELECT * FROM certificates ORDER BY created_at DESC LIMIT ?",
                    (limit,)).fetchall()
            return {"certificates": [self._row_json(r) for r in rows]}

    def revoke(self, serial_text: str, body: dict) -> dict:
        reason_name = (body or {}).get("reason", "unspecified")
        if reason_name not in REVOKE_REASONS:
            raise ApiError(400, "reason musí být jeden z: "
                                + ", ".join(sorted(REVOKE_REASONS)))
        now = datetime.now(timezone.utc).replace(microsecond=0)
        with self.lock:
            row = self._row(serial_text)
            if row["status"] == "revoked":
                out = self._row_json(row)
                out["already_revoked"] = True
                out["crl_number"] = self._crl_number()
                return out
            with self.db:
                self.db.execute(
                    "UPDATE certificates SET status='revoked', revoked_at=?,"
                    " revoke_reason=? WHERE serial=?",
                    (now.isoformat(), reason_name, row["serial"]))
                self.db.execute(
                    "UPDATE meta SET value=CAST(value AS INTEGER)+1 "
                    "WHERE key='crl_number'")
            out = self._row_json(self._row(serial_text))
            out["already_revoked"] = False
            out["crl_number"] = self._crl_number()
            out["crl_url"] = self.crl_url
            return out

    def _crl_number(self) -> int:
        row = self.db.execute(
            "SELECT value FROM meta WHERE key='crl_number'").fetchone()
        return int(row[0]) if row else 1

    def crl(self) -> x509.CertificateRevocationList:
        now = datetime.now(timezone.utc).replace(microsecond=0)
        with self.lock:
            rows = self.db.execute(
                "SELECT * FROM certificates WHERE status='revoked'").fetchall()
            number = self._crl_number()
        builder = (
            x509.CertificateRevocationListBuilder()
            .issuer_name(self.cert.subject)
            .last_update(now - timedelta(minutes=5))
            .next_update(now + timedelta(days=CRL_NEXT_UPDATE_DAYS))
            .add_extension(x509.CRLNumber(number), False)
            .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(
                self.cert.public_key()), False)
        )
        for row in rows:
            if datetime.fromisoformat(row["not_after"]) <= now:
                continue  # prošlý certifikát už v CRL být nemusí
            revoked = (
                x509.RevokedCertificateBuilder()
                .serial_number(int(row["serial"], 16))
                .revocation_date(datetime.fromisoformat(row["revoked_at"]))
                .add_extension(x509.CRLReason(
                    REVOKE_REASONS.get(row["revoke_reason"],
                                       x509.ReasonFlags.unspecified)), False)
                .build())
            builder = builder.add_revoked_certificate(revoked)
        return builder.sign(private_key=self.key, algorithm=hashes.SHA256())

    def health(self) -> dict:
        with self.lock:
            counts = dict(self.db.execute(
                "SELECT status, COUNT(*) FROM certificates GROUP BY status").fetchall())
            number = self._crl_number()
        return {
            "status": "ok",
            "service": "access-ca",
            "version": VERSION,
            "ca_subject": self.cert.subject.rfc4514_string(),
            "ca_not_after": self.cert.not_valid_after_utc.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "crl_url": self.crl_url,
            "crl_number": number,
            "certificates": {
                "valid": counts.get("valid", 0),
                "revoked": counts.get("revoked", 0),
            },
        }


def load_ca() -> AccessCA:
    cert_file = _env("ACCESS_CA_CERT_FILE", "/etc/access-ca/ca.crt")
    key_file = _env("ACCESS_CA_KEY_FILE", "/etc/access-ca/ca.key")
    chain_file = _env("ACCESS_CA_CHAIN_FILE", "/etc/access-ca/chain.pem")
    db_path = _env("ACCESS_CA_DB_PATH", "/data/access-ca.sqlite3")
    crl_url = _env("ACCESS_CA_CRL_URL",
                   "https://access-ca.sandbox.walletmap.eu/crl/access-ca.crl")
    ca_url = _env("ACCESS_CA_CA_URL",
                  "https://access-ca.sandbox.walletmap.eu/ca.crt")
    return AccessCA(cert_file, key_file, chain_file, db_path, crl_url, ca_url)


CA: AccessCA | None = None
TOKEN = ""


class Handler(BaseHTTPRequestHandler):
    server_version = f"access-ca/{VERSION}"

    def log_message(self, fmt, *args):  # bez query stringu, hlaviček a těla
        path = urllib.parse.urlparse(self.path).path
        print(f"{self.command} {path}", flush=True)

    def _send(self, status: int, body: bytes, content_type: str):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.end_headers()
        self.wfile.write(body)

    def _json(self, status: int, obj: dict):
        self._send(status, json.dumps(obj, ensure_ascii=False).encode(),
                   "application/json; charset=utf-8")

    def _problem(self, status: int, detail: str):
        self._json(status, {"type": "about:blank", "title": detail,
                            "detail": detail, "status": status})

    def _authorized(self) -> bool:
        header = self.headers.get("Authorization", "")
        if not TOKEN or not header.startswith("Bearer "):
            return False
        return hmac.compare_digest(header[len("Bearer "):].strip(), TOKEN)

    def _body(self) -> dict:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > 1_000_000:
            raise ApiError(400, "Tělo požadavku chybí nebo je příliš velké.")
        try:
            return json.loads(self.rfile.read(length).decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            raise ApiError(400, "Tělo požadavku není platný JSON.")

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        try:
            if path in ("/health", "/healthz"):
                self._json(200, CA.health())
            elif path == "/ca.crt":
                self._send(200, CA.ca_pem().encode(), "application/x-pem-file")
            elif path == "/chain.pem":
                self._send(200, CA.full_chain_pem().encode(), "application/x-pem-file")
            elif path == "/crl/access-ca.crl":
                self._send(200, CA.crl().public_bytes(serialization.Encoding.DER),
                           "application/pkix-crl")
            elif path == "/crl/access-ca.pem":
                self._send(200, CA.crl().public_bytes(serialization.Encoding.PEM),
                           "application/x-pem-file")
            elif path == "/v1/certificates":
                if not self._authorized():
                    return self._problem(401, "Chybí nebo nesedí bearer token.")
                query = urllib.parse.parse_qs(parsed.query)
                try:
                    limit = min(max(int(query.get("limit", ["100"])[0]), 1), 1000)
                except ValueError:
                    raise ApiError(400, "limit musí být celé číslo.")
                self._json(200, CA.list_certificates(
                    query.get("status", [None])[0], limit))
            elif path.startswith("/v1/certificates/"):
                if not self._authorized():
                    return self._problem(401, "Chybí nebo nesedí bearer token.")
                self._json(200, CA.get_certificate(path.rsplit("/", 1)[1]))
            else:
                self._problem(404, "Neznámá cesta.")
        except ApiError as exc:
            self._problem(exc.status, exc.detail)
        except Exception:  # detail chyby ven nepatří
            self._problem(500, "Interní chyba access-ca.")

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path.rstrip("/") or "/"
        try:
            if not self._authorized():
                return self._problem(401, "Chybí nebo nesedí bearer token.")
            if path == "/v1/certificates":
                self._json(201, CA.issue(self._body()))
            elif path.startswith("/v1/certificates/") and path.endswith("/revoke"):
                serial = path[len("/v1/certificates/"):-len("/revoke")]
                self._json(200, CA.revoke(serial, self._body()))
            else:
                self._problem(404, "Neznámá cesta.")
        except ApiError as exc:
            self._problem(exc.status, exc.detail)
        except Exception:
            self._problem(500, "Interní chyba access-ca.")


def main():
    global CA, TOKEN
    TOKEN = _env("ACCESS_CA_TOKEN")
    if not TOKEN:
        raise SystemExit("Chybí ACCESS_CA_TOKEN (Secret access-ca-auth).")
    CA = load_ca()
    port = int(_env("PORT", "8080"))
    # Otisk certifikátu CA do logu pomáhá ověřit, která CA běží; klíč ne.
    fingerprint = hashlib.sha256(
        CA.cert.public_bytes(serialization.Encoding.DER)).hexdigest()
    print(f"access-ca {VERSION} poslouchá na {port}, CA "
          f"{CA.cert.subject.rfc4514_string()}, SHA256 {fingerprint}",
          flush=True)
    ThreadingHTTPServer(("0.0.0.0", port), Handler).serve_forever()


if __name__ == "__main__":
    main()
