#!/usr/bin/env python3
"""Lokální test provisioningu read-only klienta EUDIPLO pro hub shim.

Bez clusteru a bez tajných hodnot: kubectl i EUDIPLO API jsou mocky
v paměti. Ověří vytvoření klienta jen s issuance:read, idempotenci,
rotaci při chybějícím/nesedícím Secretu a odmítnutí zápisu (403).
"""
import importlib.util
import io
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
spec = importlib.util.spec_from_file_location(
    "provisioning", ROOT / "scripts/ci-rp-registrar-ui-eudiplo-client.py")
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)


class FakeEudiplo:
    def __init__(self):
        self.clients = {}  # clientId -> {"roles": [...], "secret": str}
        self.calls = []
        self.counter = 0

    def new_secret(self):
        self.counter += 1
        return f"secret-{self.counter}"

    def access_token(self, client_id, client_secret):
        if client_id == "sandbox-admin" and client_secret == "admin-secret":
            return "admin-token"
        client = self.clients.get(client_id)
        if client and client["secret"] == client_secret:
            return f"token-{client_id}"
        return None

    def http(self, method, path, token=None, body=None):
        self.calls.append((method, path, body))
        if path == "/api/issuer/credentials":
            if token != f"token-{mod.CLIENT_ID}":
                return 401, {}
            if method == "GET":
                return 200, [{"id": "sandbox-membership"}]
            return 403, {}
        if token != "admin-token":
            return 403, {}
        if method == "GET" and path == "/api/client":
            return 200, [{"clientId": cid, "roles": c["roles"]}
                         for cid, c in self.clients.items()]
        if method == "POST" and path == "/api/client":
            secret = body.get("secret") or self.new_secret()
            self.clients[body["clientId"]] = {
                "roles": list(body["roles"]), "secret": secret}
            return 201, {"clientId": body["clientId"],
                         "roles": body["roles"], "clientSecret": secret}
        if method == "PATCH" and path == f"/api/client/{mod.CLIENT_ID}":
            self.clients[mod.CLIENT_ID]["roles"] = list(body["roles"])
            return 200, {}
        if method == "POST" and path.endswith("/rotate-secret"):
            secret = self.new_secret()
            self.clients[mod.CLIENT_ID]["secret"] = secret
            return 201, {"secret": secret}
        return 404, {}


def run(fake, secrets):
    """secrets: {název: {klíč: hodnota}}; vrací zapsané Secrety."""
    written = {}

    def secret_values(name):
        return dict(secrets[name]) if name in secrets else None

    def write_secret(client_secret):
        written[mod.CLIENT_SECRET_NAME] = {
            "CLIENT_ID": mod.CLIENT_ID, "CLIENT_SECRET": client_secret}
        secrets[mod.CLIENT_SECRET_NAME] = written[mod.CLIENT_SECRET_NAME]

    mod.secret_values = secret_values
    mod.write_secret = write_secret
    mod.http = fake.http
    mod.access_token = fake.access_token
    out = io.StringIO()
    with redirect_stdout(out), redirect_stderr(out):
        mod.main()
    log = out.getvalue()
    assert "admin-secret" not in log and "secret-" not in log, log
    return written, log


def tenant():
    return {mod.TENANT_SECRET: {"CLIENT_ID": "sandbox-admin",
                                "CLIENT_SECRET": "admin-secret"}}


def main():
    # Vytvoření klienta i Secretu.
    fake, secrets = FakeEudiplo(), tenant()
    written, _ = run(fake, secrets)
    assert fake.clients[mod.CLIENT_ID]["roles"] == ["issuance:read"]
    assert written[mod.CLIENT_SECRET_NAME]["CLIENT_SECRET"] == \
        fake.clients[mod.CLIENT_ID]["secret"]

    # Idempotence: druhý běh nic nemění (žádný zápis ani rotace).
    calls_before = list(fake.calls)
    written, _ = run(fake, secrets)
    assert written == {}
    new_calls = fake.calls[len(calls_before):]
    assert all(method == "GET" or path == "/api/issuer/credentials"
               for method, path, _ in new_calls), new_calls

    # Klient bez Secretu: rotace a nový Secret.
    del secrets[mod.CLIENT_SECRET_NAME]
    old_secret = fake.clients[mod.CLIENT_ID]["secret"]
    written, _ = run(fake, secrets)
    assert fake.clients[mod.CLIENT_ID]["secret"] != old_secret
    assert written[mod.CLIENT_SECRET_NAME]["CLIENT_SECRET"] == \
        fake.clients[mod.CLIENT_ID]["secret"]

    # Secret nesedí s klientem: rotace a přepis.
    secrets[mod.CLIENT_SECRET_NAME]["CLIENT_SECRET"] = "stale"
    written, _ = run(fake, secrets)
    assert written[mod.CLIENT_SECRET_NAME]["CLIENT_SECRET"] == \
        fake.clients[mod.CLIENT_ID]["secret"]

    # Širší role se srovnají na issuance:read.
    fake.clients[mod.CLIENT_ID]["roles"] = ["issuance:read", "clients:manage"]
    run(fake, secrets)
    assert fake.clients[mod.CLIENT_ID]["roles"] == ["issuance:read"]

    # Chybějící klient, existující Secret: secret se znovu použije.
    fake2, secrets2 = FakeEudiplo(), tenant()
    secrets2[mod.CLIENT_SECRET_NAME] = {
        "CLIENT_ID": mod.CLIENT_ID, "CLIENT_SECRET": "kept-secret"}
    written, _ = run(fake2, secrets2)
    assert written == {}
    assert fake2.clients[mod.CLIENT_ID]["secret"] == "kept-secret"

    print("Test provisioningu read-only klienta EUDIPLO prošel.")


if __name__ == "__main__":
    main()
