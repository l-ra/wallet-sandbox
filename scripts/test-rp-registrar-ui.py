#!/usr/bin/env python3
"""Lokální test UI registrátoru proti mocku registrátoru a Kubernetes API.

Bez clusteru a bez tajných hodnot. Ověří přihlášení PID tokem, že hash_pid
neunikne do odpovědí, průvodce registrací včetně idempotence, generování
certifikátů a zápis Secretu jen s povolenými klíči.
"""
import base64
import json
import os
import ssl
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HASH_PID = "n4bQgYhMfWWaL+qgxVrQFaO/TxsrC4Is0V1sFbDwCgg="
state = {"entities": {}, "next_id": 1, "secret": None, "secrets": {}, "cert_calls": 0,
         "access_ca_calls": [], "access_der": None,
         "eudiplo_calls": [], "eudiplo_down": False}


def entity_list(name):
    return state["entities"].setdefault(name, [])


class MockRegistrar(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, obj):
        body = obj.encode() if isinstance(obj, str) else json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/authentication":
            return self.reply(200, {
                "QR_code_url": "eudi-openid4vp://verifier.example?client_id=x&request_uri=y",
                "presentation_id": "pres-1",
            })
        if self.path.startswith("/pid_authorization"):
            return self.reply(200, {"message": {"message": "Sucess"}})
        if self.path == "/wrp":
            payload = base64.urlsafe_b64encode(
                json.dumps([{"tradeName": "EUDIPLO sandbox"}]).encode()
            ).decode().rstrip("=")
            return self.reply(200, {"payload": payload, "signatures": []})
        return self.reply(404, {"message": "not found"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        if self.path.startswith("/getpidoid4vp"):
            return self.reply(200, HASH_PID)
        if body.get("hash_pid") != HASH_PID:
            return self.reply(400, {"status": "error", "message": "Invalid hash_pid"})
        if self.path == "/wallet_rp/update_support_uri":
            for item in entity_list("wallet_rp"):
                if (item.get("wrp_id") or item.get("wallet_rp_id")) == \
                        body.get("wrp_id"):
                    item["supportURI"] = body.get("supportURI")
                    state.setdefault("support_uri_updates", []).append(
                        body.get("wrp_id"))
                    return self.reply(201, {"status": "success"})
            return self.reply(400, {"status": "error",
                                    "message": "unknown wrp"})
        if self.path == "/intended_use/update_credential":
            for item in entity_list("intended_use"):
                if item.get("intended_use_id") == body.get("intended_use_id"):
                    creds = item.setdefault("credentials", [])
                    for cid in body.get("credential_ids") or []:
                        creds.append({"credential_id": cid})
                    state.setdefault("iu_credential_updates", []).append(
                        list(body.get("credential_ids") or []))
                    return self.reply(200, {"status": "success"})
            return self.reply(400, {"status": "error",
                                    "message": "unknown intended use"})
        if self.path == "/wallet_rp/update_intended_use":
            # Jako upstream: intended use už navázané na libovolnou WRP
            # se znovu navázat nesmí.
            for wrp in entity_list("wallet_rp"):
                linked = {e.get("id") for e in wrp.get("intendedUses") or []
                          if isinstance(e, dict)}
                linked |= set(wrp.get("intendedUse_ids") or [])
                if linked & set(body.get("intended_use_ids") or []):
                    return self.reply(400, {
                        "status": "error",
                        "message": "Intended Use already belongs to other "
                                   "wallet relying party"})
            for item in entity_list("wallet_rp"):
                if (item.get("wrp_id") or item.get("wallet_rp_id")) == \
                        body.get("wrp_id"):
                    for iu_id in body.get("intended_use_ids") or []:
                        item.setdefault("intendedUses", []).append(
                            {"id": iu_id})
                    state.setdefault("iu_link_updates", []).append(
                        (body.get("wrp_id"),
                         list(body.get("intended_use_ids") or [])))
                    return self.reply(201, {"status": "success"})
            return self.reply(400, {"status": "error",
                                    "message": "unknown wrp"})
        if self.path in ("/wallet_rp/update_provided_attestation",
                         "/wallet_rp/update_entitlement"):
            for item in entity_list("wallet_rp"):
                if (item.get("wrp_id") or item.get("wallet_rp_id")) == \
                        body.get("wrp_id"):
                    if self.path.endswith("provided_attestation"):
                        provided = item.setdefault("providedAttestation", [])
                        for pid in body.get("provided_attestation_ids") or []:
                            provided.append({"id": pid})
                        state.setdefault("provided_updates", []).append(
                            list(body.get("provided_attestation_ids") or []))
                    else:
                        entitlements = item.setdefault("entitlements", [])
                        for value in body.get("entitlements") or []:
                            if value not in entitlements:
                                entitlements.append(value)
                        state.setdefault("entitlement_updates", []).append(
                            list(body.get("entitlements") or []))
                    return self.reply(200, {"status": "success"})
            return self.reply(400, {"status": "error",
                                    "message": "unknown wrp"})
        if self.path == "/list_full_info":
            return self.reply(200, {"status": "success", "data": {"data": []}})
        if self.path == "/wallet_rp/certificate":
            state["cert_calls"] += 1
            return self.reply(200, {"data": {
                "file_base64": base64.b64encode(b"P12DATA").decode(),
                "certificate_presentation": {"certificate_issuer": "CN=Test CA"},
            }})
        if self.path == "/intended_use/certificate":
            if state.get("fail_certificate"):
                return self.reply(400, {
                    "status": "error",
                    "message": "Status List error (test)"})
            # Jako upstream v0.2.2: intended use bez vazby na wallet_rp
            # certifikát nedostane (regrese hub registrace 2026-12-30,
            # intended use 7 u existující registrace EUDIPLO wrp_id 3).
            iu_id = body.get("intended_use_id")
            linked = any(
                iu_id in ({e.get("id")
                           for e in wrp.get("intendedUses") or []
                           if isinstance(e, dict)}
                          | set(wrp.get("intendedUse_ids") or []))
                for wrp in entity_list("wallet_rp"))
            if not linked:
                return self.reply(400, {
                    "status": "error",
                    "message": f"Intended Use id {iu_id} doesn't have a "
                               "Wallet Relying Party associated."})
            jwt = "aaa.bbb.ccc"
            return self.reply(200, {"data": {
                "file_base64": base64.urlsafe_b64encode(jwt.encode()).decode(),
            }})
        parts = self.path.strip("/").split("/")
        if len(parts) == 2 and parts[1] in ("create", "list"):
            entity, action = parts
            if action == "list":
                return self.reply(200, {
                    "status": "success",
                    "data": {entity: entity_list(entity)},
                })
            payload = {k: v for k, v in body.items() if k != "hash_pid"}
            items = next(iter(payload.values()))
            if entity == "credential" and any(
                    not item.get("claims") for item in items):
                # Jako upstream: credential bez claims je
                # Missing required fields (hub issuance 2026-12-30).
                return self.reply(400, {
                    "status": "error",
                    "message": "Missing required fields."})
            created = []
            for item in items:
                new_id = state["next_id"]
                state["next_id"] += 1
                stored = dict(item)
                stored[f"{entity}_id"] = new_id
                entity_list(entity).append(stored)
                created.append(new_id)
            return self.reply(201, {
                "status": "success", "data": {f"{entity} ids": created},
            })
        return self.reply(404, {"message": "not found"})


class MockK8s(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, status, obj):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        name = self.path.rstrip("/").split("/")[-1]
        secret = state["secrets"].get(name)
        if secret is None:
            return self.reply(404, {"kind": "Status", "code": 404})
        return self.reply(200, secret)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        secret = json.loads(self.rfile.read(length))
        secret["metadata"]["resourceVersion"] = "1"
        state["secrets"][secret["metadata"]["name"]] = secret
        state["secret"] = secret
        return self.reply(201, secret)

    def do_PUT(self):
        length = int(self.headers.get("Content-Length") or 0)
        secret = json.loads(self.rfile.read(length))
        state["secrets"][secret["metadata"]["name"]] = secret
        state["secret"] = secret
        return self.reply(200, secret)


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
        state["access_ca_calls"].append(
            (self.path, self.headers.get("Authorization"), body))
        if self.path == "/v1/certificates":
            if self.headers.get("Authorization") != "Bearer test-access-token":
                return self.reply(401, {"detail": "unauthorized"})
            return self.reply(201, {
                "certificate_der_b64": base64.b64encode(
                    state["access_der"]).decode(),
                "serial_number": "AB12",
            })
        if self.path == "/v1/certificates/AB12/revoke":
            return self.reply(200, {"status": "revoked", "crl_number": 3})
        return self.reply(404, {"detail": "not found"})


class MockEudiplo(BaseHTTPRequestHandler):
    """Management API EUDIPLO: token read-only klienta a konfigurace."""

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
        body = self.rfile.read(length).decode()
        state["eudiplo_calls"].append((self.path, body))
        if state["eudiplo_down"]:
            return self.reply(503, {"message": "down"})
        if self.path == "/api/oauth2/token":
            if "grant_type=client_credentials" not in body \
                    or "client_id=registrar-shim-readonly" not in body \
                    or "client_secret=test-eudiplo-secret" not in body:
                return self.reply(401, {"error": "invalid_client"})
            return self.reply(200, {"access_token": "test-eudiplo-token",
                                    "token_type": "Bearer",
                                    "expires_in": 300})
        return self.reply(404, {"message": "not found"})

    def do_GET(self):
        state["eudiplo_calls"].append(
            (self.path, self.headers.get("Authorization")))
        if state["eudiplo_down"]:
            return self.reply(503, {"message": "down"})
        if self.path == "/api/issuer/credentials":
            if self.headers.get("Authorization") != \
                    "Bearer test-eudiplo-token":
                return self.reply(401, {"message": "unauthorized"})
            # Tvar jako seed credential-eaa-membership.json.
            return self.reply(200, [{
                "id": "sandbox-membership",
                "vct": "urn:wallet-sandbox:eaa:membership:1",
                "config": {"format": "dc+sd-jwt"},
                "fields": [{"path": ["given_name"], "type": "string"},
                           {"path": ["family_name"], "type": "string"}],
            }, {
                "id": "mdoc-example",
                "config": {"format": "mso_mdoc",
                           "docType": "org.example.mdoc.1"},
                "fields": [{"path": ["org.example.mdoc.1", "given_name"]}],
            }])
        return self.reply(404, {"message": "not found"})


def openssl(*args, cwd):
    subprocess.run(["openssl"] + list(args), cwd=cwd, check=True,
                   capture_output=True)


def make_access_fixtures(tmp):
    """Access cert a CSR jen s CN pro mock access-ca (jako z EUDIPLO)."""
    openssl("req", "-newkey", "rsa:2048", "-nodes",
            "-keyout", "access.key", "-out", "access.csr",
            "-subj", "/CN=EUDIPLO sandbox,O=Wallet Sandbox,C=CZ", cwd=tmp)
    openssl("req", "-x509", "-key", "access.key", "-out", "access.pem",
            "-days", "30",
            "-subj", "/CN=EUDIPLO sandbox,O=Wallet Sandbox,C=CZ",
            "-addext", "subjectAltName=DNS:eudiplo.sandbox.walletmap.eu",
            cwd=tmp)
    openssl("x509", "-in", "access.pem", "-outform", "DER",
            "-out", "access.der", cwd=tmp)
    openssl("req", "-newkey", "rsa:2048", "-nodes",
            "-keyout", "eudiplo.key", "-out", "eudiplo.csr",
            "-subj", "/CN=eudiplo-access", cwd=tmp)
    state["access_der"] = Path(tmp, "access.der").read_bytes()
    return Path(tmp, "eudiplo.csr").read_text()


def serve(handler):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, server.server_address[1]


def call(base, method, path, body=None, cookie=None, csrf=None,
         headers=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if cookie:
        req.add_header("Cookie", cookie)
    if csrf:
        req.add_header("X-CSRF-Token", csrf)
    for key, value in (headers or {}).items():
        req.add_header(key, value)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, resp.headers, resp.read().decode()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers, exc.read().decode()


def call_bytes(base, method, path, headers=None):
    req = urllib.request.Request(base + path, method=method)
    for key, value in (headers or {}).items():
        req.add_header(key, value)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, resp.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def main():
    registrar, registrar_port = serve(MockRegistrar)
    k8s, k8s_port = serve(MockK8s)
    tmp = tempfile.mkdtemp(prefix="hub-shim-test-")
    csr_pem = make_access_fixtures(tmp)
    access_ca, access_ca_port = serve(MockAccessCa)
    eudiplo, eudiplo_port = serve(MockEudiplo)
    env = dict(os.environ)
    env.update({
        "PORT": "18099",
        "REGISTRAR_URL": f"http://127.0.0.1:{registrar_port}",
        "K8S_API_URL": f"http://127.0.0.1:{k8s_port}",
        "K8S_TOKEN": "test-token",
        "NAMESPACE": "edw-sbx",
        "ACCESS_CA_URL": f"http://127.0.0.1:{access_ca_port}",
        "ACCESS_CA_TOKEN": "test-access-token",
        "EUDIPLO_API_URL": f"http://127.0.0.1:{eudiplo_port}",
        "EUDIPLO_CLIENT_ID": "registrar-shim-readonly",
        "EUDIPLO_CLIENT_SECRET": "test-eudiplo-secret",
    })
    proc = subprocess.Popen(
        [sys.executable, str(ROOT / "images/rp-registrar-ui/server.py")],
        env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    base = "http://127.0.0.1:18099"
    seen = []
    try:
        for _ in range(50):
            try:
                status, _, _ = call(base, "GET", "/health")
                if status == 200:
                    break
            except OSError:
                time.sleep(0.1)
        else:
            raise AssertionError("Backend se nerozběhl.")

        status, headers, text = call(base, "GET", "/api/session")
        seen.append(text)
        session = json.loads(text)
        cookie = headers.get("Set-Cookie").split(";")[0]
        csrf = session["csrf"]
        assert status == 200 and not session["authenticated"]

        status, _, text = call(base, "GET", "/api/public/wrp")
        seen.append(text)
        assert json.loads(text)["registrations"][0]["tradeName"] == "EUDIPLO sandbox"

        # Bez CSRF tokenu nesmí jít nic měnit.
        status, _, _ = call(base, "POST", "/api/auth/start", {}, cookie=cookie)
        assert status == 403, status

        status, _, text = call(
            base, "POST", "/api/auth/start", {}, cookie=cookie, csrf=csrf)
        seen.append(text)
        assert status == 200 and "eudi-openid4vp://" in text

        status, _, text = call(base, "GET", "/api/auth/status", cookie=cookie)
        seen.append(text)
        assert json.loads(text)["authenticated"] is True

        # Dashboard databáze bez přihlášení nesmí jít a po přihlášení
        # vrací entity i veřejné registrace, bez hash_pid.
        status, _, text = call(
            base, "POST", "/api/dashboard", {}, cookie=cookie, csrf=csrf)
        seen.append(text)
        dash = json.loads(text)
        assert status == 200 and "wallet_rp" in dash["entities"], text
        assert dash["public"][0]["tradeName"] == "EUDIPLO sandbox", text


        # Regrese 2026-12-29: existující intended use verifieru a cizí
        # položky, jejichž JSON obsahuje hledané identifikátory jen jako
        # podřetězec, nesmí průvodce znovu použít pro jinou šablonu.
        entity_list("intended_use").append({
            "intended_use_id": 9001,
            "intendedUseIdentifier": "rp-verifier-1",
            "purpose": [{"content": "1 pid-issuer-1 eudiplo-1", "lang": "cs"}],
        })
        entity_list("intended_use").append({
            "intended_use_id": 9002,
            "intendedUseIdentifier": "xpid-issuer-1",
            "purpose": [{"content": "pid-issuer-1", "lang": "cs"}],
        })
        entity_list("wallet_rp").append({
            "wallet_rp_id": 9003, "tradeName": "PID Issuer sandbox kopie",
        })
        # Reálný tvar registrátoru včetně pořadí klíčů: Flask jsonify
        # řadí klíče abecedně, takže provider_id (sdílený všemi
        # registracemi, hodnota 1) stojí před wrp_id. Regrese
        # 2026-12-30: item_id bralo první *_id a průvodce vracel
        # wrp_id=1 pro všechny šablony. Záznamy v pořadí
        # verifier/pid/eudiplo, wrp_id 1/2/3.
        entity_list("intended_use").append({
            "intendedUseIdentifier": "pid-issuer-1",
            "intended_use_id": 9007, "wrp_id": 2,
        })
        entity_list("intended_use").append({
            "intendedUseIdentifier": "eudiplo-1",
            "intended_use_id": 9006, "wrp_id": 3,
        })
        entity_list("wallet_rp").append({
            "SupervisoryAuthority": {
                "formURI": ["https://pid.sandbox.walletmap.eu/"],
                "name": "Sandbox supervisory authority",
            },
            "intendedUses": [{"id": 9001, "identifier": "rp-verifier-1"}],
            "provider_id": 1,
            "supportURI": ["https://rp-verifier.sandbox.walletmap.eu/"],
            "trade_name": "RP Verifier sandbox",
            "wrp_id": 1,
        })
        # Záznam PID Issueru nese supportURI verifieru; průvodce ho
        # musí opravit přes update_support_uri, protože intended use
        # pid-issuer-1 patří jemu.
        entity_list("wallet_rp").append({
            "SupervisoryAuthority": {
                "formURI": ["https://rp-verifier.sandbox.walletmap.eu/"],
                "name": "Sandbox supervisory authority",
            },
            "entitlements": [
                "https://uri.etsi.org/19475/Entitlement/PID_Provider"],
            "intendedUses": [{"id": 9007, "identifier": "pid-issuer-1"}],
            "provider_id": 1,
            "providedAttestation": [],
            "supportURI": ["https://rp-verifier.sandbox.walletmap.eu/"],
            "trade_name": "PID Issuer sandbox",
            "wrp_id": 2,
        })
        entity_list("wallet_rp").append({
            "intendedUses": [{"id": 9006, "identifier": "eudiplo-1"}],
            "provider_id": 1,
            "supportURI": ["https://rozcestnik.sandbox.walletmap.eu/"],
            "trade_name": "EUDIPLO sandbox",
            "wrp_id": 3,
        })
        wizard_results = {}
        for template in ("eudiplo", "eudiplo", "pid-issuer"):
            status, _, text = call(
                base, "POST", "/api/wizard/run",
                {"template": template, "fields": {}},
                cookie=cookie, csrf=csrf)
            seen.append(text)
            result = json.loads(text)
            assert status == 200, text
            assert result["wrp_id"] and result["intended_use_id"]
            assert result["intended_use_identifier"] == {
                "eudiplo": "eudiplo-1", "pid-issuer": "pid-issuer-1",
            }[template], result
            assert result["intended_use_id"] not in (9001, 9002), result
            assert result["wrp_id"] != 9003, result
            if template == "eudiplo":
                assert result["wrp_id"] == 3, result
            if template == "pid-issuer":
                assert result["wrp_id"] == 2, result
                assert state.get("support_uri_updates") == [2], state
                pid_item = [w for w in entity_list("wallet_rp")
                            if w.get("wrp_id") == 2][0]
                assert pid_item["supportURI"] == [
                    "https://pid.sandbox.walletmap.eu/"], pid_item
            wizard_results.setdefault(template, []).append(result)
            if template == "eudiplo" and seen.count(text) == 1:
                first_wrp = result["wrp_id"]
        # Druhý běh eudiplo šablony nesmí vytvořit duplicitní WRP ani
        # intended use a šablony nesmí sdílet intended use.
        assert len([w for w in entity_list("wallet_rp")
                    if (w.get("trade_name") or w.get("tradeName"))
                    == "EUDIPLO sandbox"]) == 1
        assert wizard_results["eudiplo"][0]["intended_use_id"] == \
            wizard_results["eudiplo"][1]["intended_use_id"]
        assert wizard_results["pid-issuer"][0]["intended_use_id"] != \
            wizard_results["eudiplo"][0]["intended_use_id"]

        status, _, text = call(
            base, "POST", "/api/certificates",
            {"wrp_id": first_wrp,
             "intended_use_id": wizard_results["eudiplo"][0]["intended_use_id"],
             "jwt_key": "registration.jwt", "password": ""},
            cookie=cookie, csrf=csrf)
        seen.append(text)
        result = json.loads(text)
        assert status == 200, text
        assert result["written_keys"] == [
            "access.p12", "access.p12.password", "registration.jwt"]
        secret_data = state["secret"]["data"]
        assert base64.b64decode(secret_data["access.p12"]) == b"P12DATA"
        assert base64.b64decode(secret_data["registration.jwt"]) == b"aaa.bbb.ccc"
        assert len(base64.b64decode(secret_data["access.p12.password"])) >= 12

        # Nepovolený klíč Secretu se odmítne.
        status, _, _ = call(
            base, "POST", "/api/certificates",
            {"wrp_id": first_wrp,
             "intended_use_id": wizard_results["eudiplo"][0]["intended_use_id"],
             "jwt_key": "evil.key", "password": "dlouhe-heslo-123"},
            cookie=cookie, csrf=csrf)
        assert status == 400, status

        status, _, text = call(base, "GET", "/api/secret/status", cookie=cookie)
        seen.append(text)
        assert json.loads(text)["keys"] == [
            "access.p12", "access.p12.password", "registration.jwt"]

        # Šablona verifieru a zápis do druhého Secretu.
        status, _, text = call(
            base, "POST", "/api/wizard/run",
            {"template": "rp-verifier", "fields": {}},
            cookie=cookie, csrf=csrf)
        seen.append(text)
        result = json.loads(text)
        assert status == 200, text
        assert result["secret_name"] == "rp-verifier-registration"
        assert result["intended_use_identifier"] == "rp-verifier-1"
        wrps = [w for w in entity_list("wallet_rp")
                if (w.get("trade_name") or w.get("tradeName"))
                == "RP Verifier sandbox"]
        assert len(wrps) == 1, wrps
        assert result["wrp_id"] == 1, result
        assert wrps[0]["supportURI"] == [
            "https://rp-verifier.sandbox.walletmap.eu/"]
        creds = [c for c in entity_list("credential")
                 if len(c.get("claims") or []) == 5]
        assert len(creds) == 1, entity_list("credential")
        claim_paths = sorted(c["path"] for c in creds[0]["claims"])
        assert claim_paths == sorted(
            ["eu.europa.ec.eudi.pid.1", attr] for attr in (
                "family_name", "given_name", "birth_date",
                "issuing_authority", "issuing_country")), claim_paths
        assert creds[0]["meta"] == {"doctype_value": "eu.europa.ec.eudi.pid.1"}
        status, _, text = call(
            base, "POST", "/api/certificates",
            {"wrp_id": result["wrp_id"],
             "intended_use_id": result["intended_use_id"],
             "intended_use_identifier": "rp-verifier-1",
             "secret_name": "rp-verifier-registration",
             "jwt_key": "registration.jwt", "password": ""},
            cookie=cookie, csrf=csrf)
        seen.append(text)
        cert_result = json.loads(text)
        assert status == 200, text
        assert cert_result["secret_name"] == "rp-verifier-registration"
        assert cert_result["written_keys"] == [
            "access.p12", "access.p12.password", "intended-use-id",
            "registration.jwt"]
        verifier_secret = state["secrets"]["rp-verifier-registration"]["data"]
        assert base64.b64decode(
            verifier_secret["intended-use-id"]) == b"rp-verifier-1"
        # Šablona PID Issueru cílí do vlastního Secretu a supportURI
        # nese host PID Issueru kvůli SAN přístupového certifikátu.
        # Registrace kryje všechny nabízené typy (PID mdoc i SD-JWT,
        # mDL, learning) a opakovaný běh vazby neduplikuje; regrese
        # 2026-12-30, kdy WRPRC kryl jen PID a peněženka se zapnutou
        # kontrolou registrací mDL a learning zablokovala.
        updates_before = (
            len(state.get("iu_credential_updates") or []),
            len(state.get("provided_updates") or []),
            len(state.get("entitlement_updates") or []))
        status, _, text = call(
            base, "POST", "/api/wizard/run",
            {"template": "pid-issuer", "fields": {}},
            cookie=cookie, csrf=csrf)
        seen.append(text)
        pid_result = json.loads(text)
        assert status == 200, text
        assert pid_result["secret_name"] == "pid-issuer-registration"
        assert pid_result["intended_use_identifier"] == "pid-issuer-1"
        assert pid_result["intended_use_id"] == \
            wizard_results["pid-issuer"][0]["intended_use_id"]
        assert pid_result["intended_use_id"] != result["intended_use_id"]
        pid_wrps = [w for w in entity_list("wallet_rp")
                    if (w.get("trade_name") or w.get("tradeName"))
                    == "PID Issuer sandbox"]
        assert pid_wrps and pid_wrps[0]["supportURI"] == [
            "https://pid.sandbox.walletmap.eu/"], pid_wrps
        assert (
            len(state.get("iu_credential_updates") or []),
            len(state.get("provided_updates") or []),
            len(state.get("entitlement_updates") or [])) == updates_before
        pid_types = {
            ("mso_mdoc", "eu.europa.ec.eudi.pid.1"),
            ("dc+sd-jwt", "urn:eudi:pid:1"),
            ("mso_mdoc", "org.iso.18013.5.1.mDL"),
            ("dc+sd-jwt", "urn:eu.europa.ec.eudi:learning:credential:1"),
        }
        provided_types = set()
        for item in entity_list("provided_attestation"):
            meta = item.get("meta") or {}
            type_value = meta.get("doctype_value") or (
                (meta.get("vct_values") or [None])[0])
            provided_types.add((item.get("format"), type_value))
        assert pid_types <= provided_types, provided_types
        assert len(pid_wrps[0]["providedAttestation"]) == 4, pid_wrps
        assert set(pid_wrps[0]["entitlements"]) == {
            "https://uri.etsi.org/19475/Entitlement/PID_Provider",
            "https://uri.etsi.org/19475/Entitlement/Non_Q_EAA_Provider",
            "https://uri.etsi.org/19475/Entitlement/PUB_EAA_Provider",
        }, pid_wrps
        pid_iu = [i for i in entity_list("intended_use")
                  if i.get("intended_use_id") == 9007][0]
        assert len(pid_iu["credentials"]) == 4, pid_iu
        status, _, text = call(
            base, "POST", "/api/certificates",
            {"wrp_id": pid_result["wrp_id"],
             "intended_use_id": pid_result["intended_use_id"],
             "secret_name": "pid-issuer-registration",
             "jwt_key": "registration.jwt", "password": ""},
            cookie=cookie, csrf=csrf)
        seen.append(text)
        assert status == 200, text
        assert json.loads(text)["secret_name"] == "pid-issuer-registration"
        assert json.loads(text)["registration"]["trade_name"] == \
            "PID Issuer sandbox"

        # Regrese 2026-12-29/30: certifikát registrace verifieru se
        # nesmí zapsat do Secretu PID Issueru (SAN rp-verifier v etapě
        # 04). Backend odmítne před vydáním, Secret ani registrátor
        # se nedotknou.
        cert_calls_before = state["cert_calls"]
        pid_secret_before = dict(state["secrets"]["pid-issuer-registration"])
        status, _, text = call(
            base, "POST", "/api/certificates",
            {"wrp_id": result["wrp_id"],
             "intended_use_id": pid_result["intended_use_id"],
             "intended_use_identifier": "pid-issuer-1",
             "secret_name": "pid-issuer-registration",
             "jwt_key": "registration.jwt", "password": ""},
            cookie=cookie, csrf=csrf)
        seen.append(text)
        assert status == 400, text
        assert "RP Verifier sandbox" in text, text
        assert state["cert_calls"] == cert_calls_before
        assert state["secrets"]["pid-issuer-registration"] == \
            pid_secret_before

        # Nepovolený cílový Secret se odmítne.
        status, _, _ = call(
            base, "POST", "/api/certificates",
            {"wrp_id": result["wrp_id"],
             "intended_use_id": result["intended_use_id"],
             "secret_name": "evil-secret",
             "jwt_key": "registration.jwt", "password": "dlouhe-heslo-123"},
            cookie=cookie, csrf=csrf)
        assert status == 400, status
        status, _, text = call(
            base, "GET", "/api/secret/status?name=rp-verifier-registration",
            cookie=cookie)
        seen.append(text)
        assert "intended-use-id" in json.loads(text)["keys"]


        # --- Hub shim (issue #101) ---
        # Token endpoint jen s přihlášenou session a CSRF.
        status, _, _ = call(base, "POST", "/api/hub/token", {})
        assert status == 401, status
        status, _, text = call(
            base, "POST", "/api/hub/token", {}, cookie=cookie, csrf=csrf)
        assert status == 200 and json.loads(text)["token"] == HASH_PID

        hub = {"Authorization": f"Bearer {HASH_PID}"}
        # Bez tokenu a se špatným tokenem 401 problem.
        status, headers, text = call(base, "GET", "/hub/v1/me")
        assert status == 401 and "detail" in json.loads(text), text
        status, _, _ = call(base, "GET", "/hub/v1/me",
                            headers={"Authorization": "Bearer spatny"})
        assert status == 401, status

        status, _, text = call(base, "GET", "/hub/v1/me", headers=hub)
        orgs = json.loads(text)["organizations"]
        assert status == 200 and orgs[0]["name"] == "Wallet Sandbox", text
        org_id = orgs[0]["id"]
        org = f"/hub/v1/organizations/{org_id}"

        status, _, text = call(base, "GET", org, headers=hub)
        detail = json.loads(text)
        assert detail["legalInformation"]["identifier"][0]["value"] == \
            "CZ-SANDBOX-001", text
        assert detail["contactInformation"]["supportUris"], text

        # Credential request vytvoří registraci v registrátoru.
        wanted = {
            "name": "mdoc-pid-name",
            "purpose": [{"lang": "de", "content": "Zweck"},
                        {"lang": "en", "content": "Purpose"}],
            "credentials": [{
                "format": "mso_mdoc", "type": "eu.europa.ec.eudi.pid.1",
                "claims": [
                    {"path": ["eu.europa.ec.eudi.pid.1", "given_name"]},
                    {"path": ["eu.europa.ec.eudi.pid.1", "family_name"]},
                ],
            }],
            "privacyPolicy": "https://rozcestnik.sandbox.walletmap.eu/policy/eudiplo#privacy",
            "environments": ["sandbox"],
        }
        status, _, text = call(base, "POST", org + "/credential-requests",
                               wanted, headers=hub)
        assert status == 201, text
        request_id = json.loads(text)["id"]
        status, _, text = call(
            base, "GET", org + "/credential-requests?environment=sandbox&limit=100",
            headers=hub)
        items = json.loads(text)["items"]
        assert len(items) == 1 and items[0]["credentials"] == \
            wanted["credentials"], text
        assert items[0]["purpose"] == wanted["purpose"]
        assert items[0]["privacyPolicy"] == wanted["privacyPolicy"]

        # Registrační certifikát a stažení JWT.
        status, _, text = call(
            base, "POST", org + "/registration-certificates", {
                "name": "mdoc-pid-name", "environment": "sandbox",
                "identifier": {"type": "http://data.europa.eu/eudi/id/EORI-No",
                               "value": "CZ-SANDBOX-001"},
                "serviceDescription": wanted["purpose"],
                "supportUri": "https://rozcestnik.sandbox.walletmap.eu/",
                "infoUri": "https://rozcestnik.sandbox.walletmap.eu/",
                "type": "credentialRequest",
                "credentialRequestId": request_id,
            }, headers=hub)
        assert status == 201, text
        reg_id = json.loads(text)["id"]
        status, raw = call_bytes(
            base, "GET", org + f"/registration-certificates/{reg_id}/download",
            headers=hub)
        assert status == 200 and raw == b"aaa.bbb.ccc", raw
        # Nové hub intended use se muselo navázat na existující
        # registraci EUDIPLO (wrp_id 3), jinak by mock certifikát
        # odmítl jako reálný registrátor 2026-12-30.
        assert state.get("iu_link_updates"), state
        assert state["iu_link_updates"][-1][0] == 3, state
        # Chyba registrátoru se přes shim zobrazí včetně důvodu,
        # ale bez tokenu.
        state["fail_certificate"] = True
        status, _, text = call(
            base, "POST", org + "/registration-certificates", {
                "name": "mdoc-pid-name", "environment": "sandbox",
                "type": "credentialRequest",
                "credentialRequestId": request_id,
            }, headers=hub)
        state["fail_certificate"] = False
        assert status == 502, text
        assert "Status List error (test)" in text, text
        assert HASH_PID not in text, text
        status, _, text = call(
            base, "POST", org + f"/registration-certificates/{reg_id}/revoke",
            {"revocationReason": "cessationOfOperation"}, headers=hub)
        assert status == 501, text

        # Credential issuance (issuer cesta). EUDIPLO posílá prázdné
        # claims; shim je musí doplnit z konfigurace dokladu v EUDIPLO
        # (fields given_name+family_name), jinak registrátor vrací
        # Missing required fields (2026-12-30).
        status, _, text = call(
            base, "POST", org + "/credential-issuances", {
                "name": "Membership", "environments": ["sandbox"],
                "credential": {"format": "dc+sd-jwt",
                               "type": "urn:wallet-sandbox:eaa:membership:1",
                               "claims": []},
            }, headers=hub)
        assert status == 201, text
        issuance = json.loads(text)
        issuance_id = issuance["id"]
        assert issuance["credential"]["claims"] == [
            {"path": ["given_name"]}, {"path": ["family_name"]}], text
        assert any(path == "/api/oauth2/token"
                   for path, _ in state["eudiplo_calls"]), state
        # Fallback: EUDIPLO nedostupné -> zástupný claim, issuance
        # přesto projde.
        state["eudiplo_down"] = True
        status, _, text = call(
            base, "POST", org + "/credential-issuances", {
                "name": "Membership fallback", "environments": ["sandbox"],
                "credential": {"format": "dc+sd-jwt",
                               "type": "urn:wallet-sandbox:eaa:membership:1",
                               "claims": []},
            }, headers=hub)
        state["eudiplo_down"] = False
        assert status == 201, text
        assert json.loads(text)["credential"]["claims"] == [
            {"path": ["given_name"]}], text
        status, _, text = call(
            base, "GET", org + "/credential-issuances?environment=sandbox&limit=100",
            headers=hub)
        assert json.loads(text)["items"][0]["id"] == issuance_id, text

        # Přístupový certifikát z CSR přes mock access-ca.
        status, _, text = call(
            base, "POST", org + "/access-certificates", {
                "name": "eudiplo-access", "csr": csr_pem,
                "environment": "sandbox",
                "supportUri": "https://rozcestnik.sandbox.walletmap.eu/",
            }, headers=hub)
        assert status == 201, text
        access = json.loads(text)
        assert access["status"] == "valid" and access["expirationDate"], text
        assert access["clientId"] == \
            "x509_san_dns:eudiplo.sandbox.walletmap.eu", text
        path, auth, body = state["access_ca_calls"][0]
        assert path == "/v1/certificates" and auth == "Bearer test-access-token"
        assert body["subject"]["organization_identifier"] == \
            "EORCZ-CZ-SANDBOX-001"
        assert body["subject"]["common_name"] == "EUDIPLO sandbox"
        assert body["san_dns"] == ["eudiplo.sandbox.walletmap.eu", "eudiplo-api.sandbox.walletmap.eu"]
        assert body["san_uri"] == ["https://eudiplo.sandbox.walletmap.eu/", "https://eudiplo-api.sandbox.walletmap.eu/"]
        status, raw = call_bytes(
            base, "GET",
            org + f"/access-certificates/{access['id']}/download",
            headers=hub)
        assert status == 200 and raw == state["access_der"]
        status, _, text = call(
            base, "GET", org + "/access-certificates?environment=sandbox&limit=100",
            headers=hub)
        assert json.loads(text)["items"][0]["id"] == access["id"], text
        status, _, text = call(
            base, "POST", org + f"/access-certificates/{access['id']}/revoke",
            {"revocationReason": "cessationOfOperation"}, headers=hub)
        assert status == 200, text
        assert json.loads(text)["status"] == "revoked", text
        assert state["access_ca_calls"][-1][0] == \
            "/v1/certificates/AB12/revoke"

        assert all(HASH_PID not in text for text in seen), "hash_pid unikl do UI"
        print("Test UI registrátoru prošel.")
    finally:
        proc.terminate()
        registrar.shutdown()
        k8s.shutdown()
        access_ca.shutdown()
        eudiplo.shutdown()


if __name__ == "__main__":
    main()
