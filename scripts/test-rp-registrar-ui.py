#!/usr/bin/env python3
"""Lokální test UI registrátoru proti mocku registrátoru a Kubernetes API.

Bez clusteru a bez tajných hodnot. Ověří přihlášení PID tokem, že hash_pid
neunikne do odpovědí, průvodce registrací včetně idempotence, generování
certifikátů a zápis Secretu jen s povolenými klíči.
"""
import base64
import json
import os
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
HASH_PID = "test-hash-pid-never-leak"
state = {"entities": {}, "next_id": 1, "secret": None, "cert_calls": 0}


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
        if self.path == "/list_full_info":
            return self.reply(200, {"status": "success", "data": {"data": []}})
        if self.path == "/wallet_rp/certificate":
            state["cert_calls"] += 1
            return self.reply(200, {"data": {
                "file_base64": base64.b64encode(b"P12DATA").decode(),
                "certificate_presentation": {"certificate_issuer": "CN=Test CA"},
            }})
        if self.path == "/intended_use/certificate":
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
        if state["secret"] is None:
            return self.reply(404, {"kind": "Status", "code": 404})
        return self.reply(200, state["secret"])

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        state["secret"] = json.loads(self.rfile.read(length))
        state["secret"]["metadata"]["resourceVersion"] = "1"
        return self.reply(201, state["secret"])

    def do_PUT(self):
        length = int(self.headers.get("Content-Length") or 0)
        state["secret"] = json.loads(self.rfile.read(length))
        return self.reply(200, state["secret"])


def serve(handler):
    server = ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server, server.server_address[1]


def call(base, method, path, body=None, cookie=None, csrf=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(base + path, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if cookie:
        req.add_header("Cookie", cookie)
    if csrf:
        req.add_header("X-CSRF-Token", csrf)
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:
            return resp.status, resp.headers, resp.read().decode()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.headers, exc.read().decode()


def main():
    registrar, registrar_port = serve(MockRegistrar)
    k8s, k8s_port = serve(MockK8s)
    env = dict(os.environ)
    env.update({
        "PORT": "18099",
        "REGISTRAR_URL": f"http://127.0.0.1:{registrar_port}",
        "K8S_API_URL": f"http://127.0.0.1:{k8s_port}",
        "K8S_TOKEN": "test-token",
        "NAMESPACE": "edw-sbx",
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

        for template in ("eudiplo", "eudiplo", "pid-issuer"):
            status, _, text = call(
                base, "POST", "/api/wizard/run",
                {"template": template, "fields": {}},
                cookie=cookie, csrf=csrf)
            seen.append(text)
            result = json.loads(text)
            assert status == 200, text
            assert result["wrp_id"] and result["intended_use_id"]
            if template == "eudiplo" and seen.count(text) == 1:
                first_wrp = result["wrp_id"]
        # Druhý běh eudiplo šablony nesmí vytvořit duplicitní WRP.
        assert len(entity_list("wallet_rp")) == 2, entity_list("wallet_rp")

        status, _, text = call(
            base, "POST", "/api/certificates",
            {"wrp_id": first_wrp, "intended_use_id": 1,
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
            {"wrp_id": first_wrp, "intended_use_id": 1,
             "jwt_key": "evil.key", "password": "dlouhe-heslo-123"},
            cookie=cookie, csrf=csrf)
        assert status == 400, status

        status, _, text = call(base, "GET", "/api/secret/status", cookie=cookie)
        seen.append(text)
        assert json.loads(text)["keys"] == [
            "access.p12", "access.p12.password", "registration.jwt"]

        assert all(HASH_PID not in text for text in seen), "hash_pid unikl do UI"
        print("Test UI registrátoru prošel.")
    finally:
        proc.terminate()
        registrar.shutdown()
        k8s.shutdown()


if __name__ == "__main__":
    main()
