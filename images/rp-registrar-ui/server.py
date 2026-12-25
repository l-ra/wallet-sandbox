#!/usr/bin/env python3
"""Backend UI registrátoru RP pro wallet-sandbox.

Bezpečnostní model:
- hash_pid z registrátoru drží jen tento backend v paměti session.
  Do prohlížeče, URL ani logů se nikdy nedostane.
- Prohlížeč má jen HttpOnly session cookie a CSRF token.
- Výstupy certifikátů (PKCS#12, heslo, registrační JWT) jdou z backendu
  rovnou do Kubernetes Secretu; UI vidí jen názvy klíčů.
- RBAC ServiceAccountu je omezené na jediný Secret (viz chart).
"""
import base64
import json
import os
import secrets
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:
    import segno
except ImportError:  # lokální testy bez segno: QR se nevykreslí, deep link ano
    segno = None

PORT = int(os.environ.get("PORT", "8080"))
REGISTRAR_URL = os.environ.get(
    "REGISTRAR_URL", "https://rp-registry.sandbox.walletmap.eu"
).rstrip("/")
NAMESPACE = os.environ.get("NAMESPACE", "edw-sbx")
SECRET_NAME = os.environ.get("SECRET_NAME", "eudiplo-rp-registration")
SECRET_WRITE_ENABLED = os.environ.get("SECRET_WRITE_ENABLED", "true") == "true"
K8S_API_URL = os.environ.get("K8S_API_URL", "https://kubernetes.default.svc").rstrip("/")
K8S_TOKEN_FILE = os.environ.get(
    "K8S_TOKEN_FILE", "/var/run/secrets/kubernetes.io/serviceaccount/token"
)
K8S_CA_FILE = os.environ.get(
    "K8S_CA_FILE", "/var/run/secrets/kubernetes.io/serviceaccount/ca.crt"
)
SESSION_TTL = 30 * 60
AUTH_TTL = 10 * 60
STATIC_DIR = Path(__file__).resolve().parent / "static"

ALLOWED_ENTITIES = {
    "law", "legal_person", "natural_person", "identifier", "legal_entity",
    "policy", "provider", "credential", "intended_use",
    "provided_attestation", "supervisory_authority", "wallet_rp",
}
ALLOWED_JWT_KEYS = {
    "registration.jwt", "registration-sdjwt.jwt",
    "registration-issuer.jwt", "registration-eaa.jwt",
}

_sessions = {}
_lock = threading.Lock()
_auth_starts = {}


def now():
    return time.time()


def new_session():
    sid = secrets.token_urlsafe(32)
    with _lock:
        _sessions[sid] = {
            "created": now(), "csrf": secrets.token_urlsafe(24),
            "presentation_id": None, "auth_started": 0,
            "hash_pid": None, "last_registration": None,
        }
    return sid


def get_session(sid):
    if not sid:
        return None
    with _lock:
        sess = _sessions.get(sid)
        if sess and now() - sess["created"] > SESSION_TTL:
            del _sessions[sid]
            return None
        return sess


class RegistrarError(Exception):
    def __init__(self, status, message):
        self.status = status
        self.message = message


def registrar(method, path, body=None, params=None):
    url = REGISTRAR_URL + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        url, data=data, method=method,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8", "replace")
            status = resp.status
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        status = exc.code
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RegistrarError(502, f"Registrátor není dosažitelný: {exc.__class__.__name__}")
    try:
        parsed = json.loads(raw)
    except ValueError:
        parsed = raw.strip()
    if status >= 400:
        message = ""
        if isinstance(parsed, dict):
            message = str(parsed.get("message") or parsed.get("error") or "")
        raise RegistrarError(status, message or f"Registrátor vrátil HTTP {status}.")
    return parsed


def k8s(method, path, body=None):
    token = os.environ.get("K8S_TOKEN", "")
    if not token and Path(K8S_TOKEN_FILE).exists():
        token = Path(K8S_TOKEN_FILE).read_text().strip()
    ctx = None
    if K8S_API_URL.startswith("https://") and Path(K8S_CA_FILE).exists():
        ctx = ssl.create_default_context(cafile=K8S_CA_FILE)
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        K8S_API_URL + path, data=data, method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20, context=ctx) as resp:
            return resp.status, json.loads(resp.read().decode() or "{}")
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        try:
            return exc.code, json.loads(raw)
        except ValueError:
            return exc.code, {}


def secret_path():
    return f"/api/v1/namespaces/{NAMESPACE}/secrets/{SECRET_NAME}"


def write_secret(values):
    """values: {klíč: bytes}. Vrací seznam zapsaných klíčů. Hodnoty neloguje."""
    if not SECRET_WRITE_ENABLED:
        raise RegistrarError(403, "Zápis do Secretu je v této instalaci vypnutý.")
    encoded = {k: base64.b64encode(v).decode() for k, v in values.items()}
    status, existing = k8s("GET", secret_path())
    if status == 404:
        body = {
            "apiVersion": "v1", "kind": "Secret",
            "metadata": {"name": SECRET_NAME, "namespace": NAMESPACE},
            "type": "Opaque", "data": encoded,
        }
        status, _ = k8s(
            "POST", f"/api/v1/namespaces/{NAMESPACE}/secrets", body)
        if status not in (200, 201):
            raise RegistrarError(502, f"Kubernetes API odmítlo založení Secretu (HTTP {status}).")
    elif status == 200:
        data = dict(existing.get("data") or {})
        data.update(encoded)
        body = {
            "apiVersion": "v1", "kind": "Secret",
            "metadata": {
                "name": SECRET_NAME, "namespace": NAMESPACE,
                "resourceVersion": existing.get("metadata", {}).get("resourceVersion"),
            },
            "type": existing.get("type", "Opaque"), "data": data,
        }
        status, _ = k8s("PUT", secret_path(), body)
        if status != 200:
            raise RegistrarError(502, f"Kubernetes API odmítlo zápis Secretu (HTTP {status}).")
    else:
        raise RegistrarError(502, f"Kubernetes API vrátilo HTTP {status} při čtení Secretu.")
    return sorted(values)


def first_id(create_result):
    data = create_result.get("data") if isinstance(create_result, dict) else None
    if isinstance(data, dict):
        for value in data.values():
            if isinstance(value, list) and value:
                return value[0]
    raise RegistrarError(502, "Registrátor nevrátil ID vytvořené entity.")


def list_items(hash_pid, entity):
    result = registrar("POST", f"/{entity}/list", {"hash_pid": hash_pid})
    data = result.get("data") if isinstance(result, dict) else None
    if isinstance(data, dict):
        for value in data.values():
            if isinstance(value, list):
                return value
    return []


def item_id(item):
    if isinstance(item, dict):
        for key, value in item.items():
            if key == "id" or key.endswith("_id"):
                if isinstance(value, int):
                    return value
    return None


def find_existing(items, marker):
    """Najde položku, jejíž JSON obsahuje marker; vrací její ID."""
    for item in items:
        if marker and marker in json.dumps(item, ensure_ascii=False):
            found = item_id(item)
            if found is not None:
                return found
    return None


def ensure_entity(hash_pid, entity, marker, payload, steps, label):
    existing = find_existing(list_items(hash_pid, entity), marker)
    if existing is not None:
        steps.append({"step": label, "id": existing, "reused": True})
        return existing
    body = {"hash_pid": hash_pid}
    body.update(payload)
    created = first_id(registrar("POST", f"/{entity}/create", body))
    steps.append({"step": label, "id": created, "reused": False})
    return created


def run_wizard(hash_pid, template, fields):
    if template not in ("eudiplo", "pid-issuer"):
        raise RegistrarError(400, "Neznámá šablona registrace.")
    f = {
        "legalName": "Wallet Sandbox",
        "tradeName": "EUDIPLO sandbox" if template == "eudiplo" else "PID Issuer sandbox",
        "country": "CZ",
        "email": "operator@sandbox.walletmap.eu",
        "phone": "+420000000000",
        "postalAddress": "Sandbox, Praha",
        "identifier": "CZ-SANDBOX-001",
        "identifierType": "http://data.europa.eu/eudi/id/EORI-No",
        "supportURI": "https://rozcestnik.sandbox.walletmap.eu/",
        "registryURI": "https://rp-registry.sandbox.walletmap.eu/",
        "intendedUseIdentifier": "1",
        "purpose": (
            "Ověření jména a příjmení z PID v sandboxu"
            if template == "eudiplo" else "Vydávání PID v sandboxu"
        ),
    }
    for key, value in (fields or {}).items():
        if key in f and isinstance(value, str) and value.strip():
            f[key] = value.strip()
    steps = []

    law_id = ensure_entity(
        hash_pid, "law", "GDPR-ART-6",
        {"law": [{"legislativeIdentifier": "GDPR-ART-6",
                  "legalBasis": ["consent", "contract"]}]},
        steps, "Zákon (law)")
    legal_person_id = ensure_entity(
        hash_pid, "legal_person", f["legalName"],
        {"legalPerson": [{"legalName": [f["legalName"]], "law": [law_id]}]},
        steps, "Právnická osoba")
    identifier_id = ensure_entity(
        hash_pid, "identifier", f["identifier"],
        {"identifier": [{"identifier": f["identifier"],
                         "type": f["identifierType"]}]},
        steps, "Identifikátor")
    legal_entity_id = ensure_entity(
        hash_pid, "legal_entity", f["legalName"],
        {"legal_entity": [{
            "country": f["country"], "email": [f["email"]],
            "identifiers": [identifier_id],
            "infoURI": [f["supportURI"]],
            "legal_person_id": legal_person_id,
            "phone": [f["phone"]], "postalAddress": [f["postalAddress"]],
        }]},
        steps, "Právní entita")
    policy_uri = f"https://rozcestnik.sandbox.walletmap.eu/policy/{template}"
    wrp_policy_id = ensure_entity(
        hash_pid, "policy", policy_uri + "#wrp",
        {"policy": [{
            "intention": "wrp", "policyURI": policy_uri + "#wrp",
            "type": "http://data.europa.eu/eudi/policy/trust-service-practice-statement",
        }]},
        steps, "Politika WRP")
    privacy_policy_id = ensure_entity(
        hash_pid, "policy", policy_uri + "#privacy",
        {"policy": [{
            "intention": "intended_use", "policyURI": policy_uri + "#privacy",
            "type": "http://data.europa.eu/eudi/policy/privacy-statement",
        }]},
        steps, "Politika soukromí")
    provider_type = "Service_Provider" if template == "eudiplo" else "PID_Provider"
    provider_id = ensure_entity(
        hash_pid, "provider", provider_type,
        {"provider": [{
            "legalEntityId": legal_entity_id, "policy_id": [wrp_policy_id],
            "providerType": provider_type, "x5c": [],
        }]},
        steps, "Poskytovatel (provider)")
    if template == "eudiplo":
        credential_id = ensure_entity(
            hash_pid, "credential", "eu.europa.ec.eudi.pid.1",
            {"credentials": [{
                "format": "mso_mdoc", "meta": "eu.europa.ec.eudi.pid.1",
                "claims": [
                    {"path": "eu.europa.ec.eudi.pid.1.given_name"},
                    {"path": "eu.europa.ec.eudi.pid.1.family_name"},
                ],
            }]},
            steps, "Požadovaný doklad (PID mdoc, jméno a příjmení)")
        provided_ids = []
    else:
        credential_id = ensure_entity(
            hash_pid, "credential", "eu.europa.ec.eudi.pid.1",
            {"credentials": [{
                "format": "mso_mdoc", "meta": "eu.europa.ec.eudi.pid.1",
                "claims": [{"path": "eu.europa.ec.eudi.pid.1.given_name"}],
            }]},
            steps, "Doklad PID")
        provided_id = ensure_entity(
            hash_pid, "provided_attestation", "eu.europa.ec.eudi.pid.1",
            {"providesAttestations": [{
                "format": "mso_mdoc", "meta": "eu.europa.ec.eudi.pid.1",
            }]},
            steps, "Poskytovaná atestace (PID)")
        provided_ids = [provided_id]
    now_dt = datetime.now(timezone.utc)
    intended_use_id = ensure_entity(
        hash_pid, "intended_use", f["intendedUseIdentifier"],
        {"intended_uses": [{
            "intendedUseIdentifier": f["intendedUseIdentifier"],
            "createdAt": now_dt.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "revokedAt": (now_dt + timedelta(days=365)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "purpose": [{"content": f["purpose"], "lang": "cs"}],
            "privacyPolicy_id": [privacy_policy_id],
            "credential_ids": [credential_id],
        }]},
        steps, "Zamýšlené použití (intended use)")
    supervisory_id = ensure_entity(
        hash_pid, "supervisory_authority", "Sandbox supervisory authority",
        {"supervisoryAuthority": [{
            "name": "Sandbox supervisory authority", "country": f["country"],
            "email": [f["email"]], "formURI": [f["supportURI"]],
            "phone": [f["phone"]],
        }]},
        steps, "Dozorový orgán")
    entitlement = (
        "https://uri.etsi.org/19475/Entitlement/Service_Provider"
        if template == "eudiplo"
        else "https://uri.etsi.org/19475/Entitlement/PID_Provider"
    )
    wrp_id = ensure_entity(
        hash_pid, "wallet_rp", f["tradeName"],
        {"WalletRelyingParty": [{
            "entitlements": [entitlement],
            "intendedUse_ids": [intended_use_id],
            "isPSB": False, "provider_id": provider_id,
            "providesAttestations_id": provided_ids,
            "registryURI": f["registryURI"],
            "srvDescription": [{"content": f["purpose"], "lang": "cs"}],
            "supervisoryAuthority": supervisory_id,
            "supportURI": [f["supportURI"]],
            "tradeName": f["tradeName"],
        }]},
        steps, "Wallet Relying Party")
    return {"template": template, "steps": steps,
            "wrp_id": wrp_id, "intended_use_id": intended_use_id}


def decode_jws_payload(signed):
    payload = signed.get("payload") if isinstance(signed, dict) else None
    if not payload:
        return signed
    padded = payload + "=" * (-len(payload) % 4)
    try:
        return json.loads(base64.urlsafe_b64decode(padded))
    except (ValueError, UnicodeDecodeError):
        return signed


class Handler(BaseHTTPRequestHandler):
    server_version = "rp-registrar-ui/0.1.0"

    def log_message(self, fmt, *args):  # bez query stringu a těla
        path = urllib.parse.urlparse(self.path).path
        print(f"{self.command} {path}", flush=True)

    def send_json(self, status, obj, extra_headers=None):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.security_headers()
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def security_headers(self):
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self'; "
            "script-src 'self'; connect-src 'self'; base-uri 'none'; "
            "frame-ancestors 'none'",
        )
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")

    def read_json(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length > 1_000_000:
            raise RegistrarError(413, "Tělo požadavku je příliš velké.")
        raw = self.rfile.read(length) if length else b"{}"
        try:
            return json.loads(raw or b"{}")
        except ValueError:
            raise RegistrarError(400, "Neplatný JSON.")

    def session(self, create=False):
        cookie = self.headers.get("Cookie") or ""
        sid = None
        for part in cookie.split(";"):
            name, _, value = part.strip().partition("=")
            if name == "registrator_session":
                sid = value
        sess = get_session(sid)
        headers = {}
        if sess is None and create:
            sid = new_session()
            sess = get_session(sid)
            headers["Set-Cookie"] = (
                f"registrator_session={sid}; Path=/; HttpOnly; Secure; "
                "SameSite=Strict; Max-Age=1800"
            )
        return sess, headers

    def require_auth(self):
        sess, _ = self.session()
        if not sess or not sess.get("hash_pid"):
            raise RegistrarError(401, "Nejdřív se přihlas PID z peněženky.")
        return sess

    def check_csrf(self, sess):
        if self.headers.get("X-CSRF-Token") != sess["csrf"]:
            raise RegistrarError(403, "Chybí nebo nesouhlasí CSRF token.")

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        try:
            if path == "/health":
                return self.send_json(200, {"status": "ok"})
            if path in ("/", "/index.html", "/app.js", "/style.css"):
                return self.serve_static(path)
            if path == "/api/session":
                sess, headers = self.session(create=True)
                return self.send_json(200, {
                    "authenticated": bool(sess.get("hash_pid")),
                    "csrf": sess["csrf"],
                    "last_registration": sess.get("last_registration"),
                    "secret_write_enabled": SECRET_WRITE_ENABLED,
                    "secret_name": SECRET_NAME, "namespace": NAMESPACE,
                }, headers)
            if path == "/api/public/wrp":
                return self.send_json(
                    200, {"registrations": decode_jws_payload(registrar("GET", "/wrp"))})
            if path == "/api/auth/status":
                return self.auth_status()
            if path == "/api/secret/status":
                self.require_auth()
                status, existing = k8s("GET", secret_path())
                if status == 404:
                    return self.send_json(200, {"exists": False, "keys": []})
                if status != 200:
                    raise RegistrarError(502, f"Kubernetes API vrátilo HTTP {status}.")
                return self.send_json(200, {
                    "exists": True,
                    "keys": sorted((existing.get("data") or {}).keys()),
                })
            return self.send_json(404, {"error": "Nenalezeno."})
        except RegistrarError as exc:
            return self.send_json(exc.status, {"error": exc.message})

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        try:
            if path == "/api/auth/start":
                return self.auth_start()
            sess, _ = self.session()
            if not sess:
                raise RegistrarError(401, "Session vypršela, načti stránku znovu.")
            self.check_csrf(sess)
            body = self.read_json()
            if path == "/api/auth/logout":
                sess["hash_pid"] = None
                sess["presentation_id"] = None
                sess["last_registration"] = None
                return self.send_json(200, {"authenticated": False})
            auth = self.require_auth()
            if path == "/api/registrar/full-info":
                result = registrar(
                    "POST", "/list_full_info", {"hash_pid": auth["hash_pid"]})
                return self.send_json(200, result)
            if path.startswith("/api/registrar/"):
                parts = path.strip("/").split("/")
                if len(parts) == 4 and parts[2] in ALLOWED_ENTITIES \
                        and parts[3] in ("create", "list"):
                    payload = {k: v for k, v in body.items() if k != "hash_pid"}
                    payload["hash_pid"] = auth["hash_pid"]
                    result = registrar(
                        "POST", f"/{parts[2]}/{parts[3]}", payload)
                    return self.send_json(200, result)
                raise RegistrarError(404, "Nepovolená operace registrátoru.")
            if path == "/api/wizard/run":
                result = run_wizard(
                    auth["hash_pid"], body.get("template"), body.get("fields"))
                auth["last_registration"] = {
                    "template": result["template"], "wrp_id": result["wrp_id"],
                    "intended_use_id": result["intended_use_id"],
                }
                return self.send_json(200, result)
            if path == "/api/certificates":
                return self.certificates(auth, body)
            return self.send_json(404, {"error": "Nenalezeno."})
        except RegistrarError as exc:
            return self.send_json(exc.status, {"error": exc.message})

    def serve_static(self, path):
        name = "index.html" if path in ("/", "/index.html") else path.lstrip("/")
        file_path = STATIC_DIR / name
        if not file_path.exists():
            return self.send_json(404, {"error": "Nenalezeno."})
        content = file_path.read_bytes()
        types = {".html": "text/html; charset=utf-8",
                 ".js": "text/javascript; charset=utf-8",
                 ".css": "text/css; charset=utf-8"}
        self.send_response(200)
        self.send_header("Content-Type", types.get(file_path.suffix, "text/plain"))
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.security_headers()
        self.end_headers()
        self.wfile.write(content)

    def auth_start(self):
        sess, headers = self.session(create=True)
        self.check_csrf(sess)
        client = self.client_address[0]
        with _lock:
            starts = [t for t in _auth_starts.get(client, []) if now() - t < 600]
            if len(starts) >= 10:
                raise RegistrarError(429, "Příliš mnoho pokusů o přihlášení, počkej chvíli.")
            starts.append(now())
            _auth_starts[client] = starts
        result = registrar("GET", "/authentication")
        sess["presentation_id"] = result.get("presentation_id")
        sess["auth_started"] = now()
        sess["hash_pid"] = None
        qr_url = result.get("QR_code_url") or ""
        qr_svg = None
        if segno is not None and qr_url:
            import io
            out = io.BytesIO()
            segno.make(qr_url, error="m").save(
                out, kind="svg", scale=6, border=2, xmldecl=False)
            qr_svg = out.getvalue().decode()
        return self.send_json(
            200, {"qr_url": qr_url, "qr_svg": qr_svg}, headers)

    def auth_status(self):
        sess, _ = self.session()
        if not sess:
            raise RegistrarError(401, "Session vypršela, načti stránku znovu.")
        if sess.get("hash_pid"):
            return self.send_json(200, {"authenticated": True})
        if not sess.get("presentation_id"):
            return self.send_json(200, {"authenticated": False, "pending": False})
        if now() - sess.get("auth_started", 0) > AUTH_TTL:
            sess["presentation_id"] = None
            return self.send_json(
                200, {"authenticated": False, "pending": False, "expired": True})
        try:
            registrar("GET", "/pid_authorization",
                      params={"presentation_id": sess["presentation_id"]})
        except RegistrarError:
            return self.send_json(200, {"authenticated": False, "pending": True})
        hash_pid = registrar(
            "POST", "/getpidoid4vp",
            params={"presentation_id": sess["presentation_id"]})
        if not isinstance(hash_pid, str) or not hash_pid.strip():
            raise RegistrarError(502, "Registrátor nevrátil hash_pid.")
        sess["hash_pid"] = hash_pid.strip()
        sess["presentation_id"] = None
        return self.send_json(200, {"authenticated": True})

    def certificates(self, sess, body):
        wrp_id = body.get("wrp_id")
        intended_use_id = body.get("intended_use_id")
        jwt_key = body.get("jwt_key") or "registration.jwt"
        if not isinstance(wrp_id, int) or not isinstance(intended_use_id, int):
            raise RegistrarError(400, "Chybí wrp_id nebo intended_use_id.")
        if jwt_key not in ALLOWED_JWT_KEYS:
            raise RegistrarError(400, "Nepovolený klíč Secretu pro registrační JWT.")
        password = body.get("password") or secrets.token_urlsafe(24)
        if not isinstance(password, str) or len(password) < 12:
            raise RegistrarError(400, "Heslo PKCS#12 musí mít aspoň 12 znaků.")
        hash_pid = sess["hash_pid"]
        access = registrar("POST", "/wallet_rp/certificate", {
            "hash_pid": hash_pid, "wrp_id": wrp_id, "password": password,
        })
        registration = registrar("POST", "/intended_use/certificate", {
            "hash_pid": hash_pid, "intended_use_id": intended_use_id,
        })
        try:
            p12 = base64.b64decode(access["data"]["file_base64"], validate=True)
            jwt_b64 = registration["data"]["file_base64"]
            jwt = base64.urlsafe_b64decode(
                jwt_b64 + "=" * (-len(jwt_b64) % 4)).decode().strip()
        except (KeyError, TypeError, ValueError, UnicodeDecodeError):
            raise RegistrarError(
                502, "Registrátor nevrátil očekávaný tvar certifikátů.")
        if jwt.count(".") != 2:
            raise RegistrarError(502, "Registrační certifikát nemá tvar kompaktního JWT.")
        keys = write_secret({
            "access.p12": p12,
            "access.p12.password": password.encode(),
            jwt_key: jwt.encode(),
        })
        presentation = {}
        if isinstance(access.get("data"), dict):
            presentation = access["data"].get("certificate_presentation") or {}
        return self.send_json(200, {
            "written_keys": keys, "secret_name": SECRET_NAME,
            "namespace": NAMESPACE, "certificate": presentation,
        })


def main():
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"rp-registrar-ui poslouchá na portu {PORT}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
