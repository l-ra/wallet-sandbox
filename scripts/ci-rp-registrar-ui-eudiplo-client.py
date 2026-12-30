#!/usr/bin/env python3
"""Zajistí read-only klienta EUDIPLO pro hub shim UI registrátoru RP.

Hub shim při prázdných claims v credential issuance/requestu čte
konfigurace dokladů z EUDIPLO (GET /api/issuer/credentials). Na to mu
stačí klient jen s rolí issuance:read; tenant admin ze Secretu
eudiplo-sandbox-tenant do podu UI nepatří. Skript běží v
helm-install.yaml před helm upgradem chartu rp-registrar-ui (jen
namespace edw-sbx), přes tenant admina zajistí klienta
registrar-shim-readonly a jeho secret uloží do Kubernetes Secretu
rp-registrar-ui-eudiplo (klíče CLIENT_ID, CLIENT_SECRET).

Idempotentní: existuje-li klient i Secret, nic se nemění (jen se
ověří); klient bez Secretu dostane rotovaný secret; chybějící klient
se vytvoří, při existujícím Secretu s jeho hodnotou. Ověří se, že
klient umí číst konfigurace a zápis mu EUDIPLO odmítne (POST s
neplatným tělem {} vrací 403, bez side effectu). Tajné hodnoty ani
tokeny se nevypisují a nepředávají na příkazové řádce.
"""
from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import urllib.error
import urllib.parse
import urllib.request

NAMESPACE = os.environ.get("NAMESPACE", "edw-sbx")
API_URL = os.environ.get(
    "EUDIPLO_API_URL", "https://eudiplo-api.sandbox.walletmap.eu").rstrip("/")
TENANT_SECRET = "eudiplo-sandbox-tenant"
CLIENT_SECRET_NAME = "rp-registrar-ui-eudiplo"
CLIENT_ID = "registrar-shim-readonly"
CLIENT_ROLES = ["issuance:read"]
CLIENT_DESCRIPTION = (
    "Read-only klient hub shimu UI registrátoru RP pro čtení "
    "konfigurací dokladů (doplnění claims); jen issuance:read.")


def fail(message: str) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(1)


def kubectl(args: list[str], stdin: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["kubectl", *args], input=stdin,
                          capture_output=True, text=True)


def secret_values(name: str) -> dict[str, str] | None:
    result = kubectl(["-n", NAMESPACE, "get", "secret", name, "-o", "json"])
    if result.returncode or not result.stdout.strip():
        return None
    data = json.loads(result.stdout).get("data") or {}
    return {key: base64.b64decode(value).decode()
            for key, value in data.items() if value}


def write_secret(client_secret: str) -> None:
    manifest = {
        "apiVersion": "v1", "kind": "Secret",
        "metadata": {"name": CLIENT_SECRET_NAME, "namespace": NAMESPACE},
        "type": "Opaque",
        "stringData": {"CLIENT_ID": CLIENT_ID, "CLIENT_SECRET": client_secret},
    }
    result = kubectl(["apply", "-f", "-"], stdin=json.dumps(manifest))
    if result.returncode:
        fail(f"Zápis Secretu {CLIENT_SECRET_NAME} selhal. Hodnoty se nevypisují.")


def http(method: str, path: str, token: str | None = None,
         body: dict | None = None) -> tuple[int, object]:
    data = None if body is None else json.dumps(body).encode()
    headers = {"Accept": "application/json"}
    if body is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(API_URL + path, data=data, method=method,
                                 headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read()
            return resp.status, json.loads(raw) if raw else {}
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            return exc.code, json.loads(raw) if raw else {}
        except ValueError:
            return exc.code, {}
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        fail(f"EUDIPLO API není dosažitelné ({exc.__class__.__name__}).")


def access_token(client_id: str, client_secret: str) -> str | None:
    body = urllib.parse.urlencode({
        "grant_type": "client_credentials",
        "client_id": client_id,
        "client_secret": client_secret,
    }).encode()
    req = urllib.request.Request(
        API_URL + "/api/oauth2/token", data=body, method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded",
                 "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            payload = json.load(resp)
    except urllib.error.HTTPError:
        return None
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        fail(f"EUDIPLO API není dosažitelné ({exc.__class__.__name__}).")
    return payload.get("access_token") or None


def verify_readonly(client_secret: str) -> bool:
    """True, když klient čte konfigurace a zápis mu vrací 403."""
    token = access_token(CLIENT_ID, client_secret)
    if not token:
        return False
    status, configs = http("GET", "/api/issuer/credentials", token)
    if status != 200 or not isinstance(configs, list):
        print(f"Ověření klienta {CLIENT_ID}: GET /api/issuer/credentials "
              f"vrátil HTTP {status}.", file=sys.stderr)
        return False
    # Zápis s neplatným tělem: autorizace (issuance:manage) musí
    # odmítnout dřív, než by cokoli vzniklo; 403 = read-only sedí.
    status, _ = http("POST", "/api/issuer/credentials", token, {})
    if status != 403:
        fail(f"Klient {CLIENT_ID} není read-only: POST "
             f"/api/issuer/credentials vrátil HTTP {status}, čekalo se 403.")
    print(f"Klient {CLIENT_ID} ověřen: GET /api/issuer/credentials 200 "
          f"({len(configs)} konfigurací), POST 403.")
    return True


def rotate_secret(admin_token: str) -> str:
    status, payload = http(
        "POST",
        f"/api/client/{urllib.parse.quote(CLIENT_ID, safe='')}/rotate-secret",
        admin_token)
    secret = payload.get("secret") if isinstance(payload, dict) else None
    if status not in (200, 201) or not secret:
        fail(f"Rotace secretu klienta {CLIENT_ID} vrátila HTTP {status}.")
    return secret


def main() -> None:
    if NAMESPACE != "edw-sbx":
        print(f"Namespace {NAMESPACE} není edw-sbx; provisioning "
              f"read-only klienta EUDIPLO se přeskočí.")
        return
    tenant = secret_values(TENANT_SECRET) or {}
    if not tenant.get("CLIENT_ID") or not tenant.get("CLIENT_SECRET"):
        fail(f"Chybí Secret {TENANT_SECRET} s CLIENT_ID/CLIENT_SECRET; "
             f"read-only klient pro hub shim se nezajistí.")
    admin_token = access_token(tenant["CLIENT_ID"], tenant["CLIENT_SECRET"])
    if not admin_token:
        fail("Přihlášení tenant admina EUDIPLO selhalo. Token se nevypisuje.")

    status, clients = http("GET", "/api/client", admin_token)
    if status != 200 or not isinstance(clients, list):
        fail(f"Seznam klientů EUDIPLO vrátil HTTP {status}.")
    client = next((c for c in clients if isinstance(c, dict)
                   and c.get("clientId") == CLIENT_ID), None)
    stored = secret_values(CLIENT_SECRET_NAME) or {}
    stored_secret = stored.get("CLIENT_SECRET") \
        if stored.get("CLIENT_ID") == CLIENT_ID else None

    if client is not None and (client.get("roles") or []) != CLIENT_ROLES:
        status, _ = http(
            "PATCH",
            f"/api/client/{urllib.parse.quote(CLIENT_ID, safe='')}",
            admin_token, {"roles": CLIENT_ROLES})
        if status != 200:
            fail(f"Srovnání rolí klienta {CLIENT_ID} na {CLIENT_ROLES} "
                 f"vrátilo HTTP {status}.")
        print(f"Role klienta {CLIENT_ID} srovnány na {CLIENT_ROLES}.")

    if client is not None and stored_secret:
        print(f"Klient {CLIENT_ID} i Secret {CLIENT_SECRET_NAME} existují; "
              f"nic se nemění.")
        if verify_readonly(stored_secret):
            return
        # Secret nesedí s klientem (např. rotace mimo provisioning):
        # rotovat a Secret přepsat, ať shim nečte s neplatným secretem.
        print(f"Secret {CLIENT_SECRET_NAME} s klientem nesedí; "
              f"secret se rotuje.")
        new_secret = rotate_secret(admin_token)
        write_secret(new_secret)
        if not verify_readonly(new_secret):
            fail(f"Ověření klienta {CLIENT_ID} po rotaci selhalo.")
        return

    if client is not None:
        new_secret = rotate_secret(admin_token)
        write_secret(new_secret)
        print(f"Klient {CLIENT_ID} existoval bez Secretu; secret rotován "
              f"a uložen do Secretu {CLIENT_SECRET_NAME}.")
        if not verify_readonly(new_secret):
            fail(f"Ověření klienta {CLIENT_ID} po rotaci selhalo.")
        return

    # Klient chybí. Existující Secret se znovu použije jako jeho
    # secret, aby se hodnota v clusteru nemusela měnit.
    body = {"clientId": CLIENT_ID, "description": CLIENT_DESCRIPTION,
            "roles": CLIENT_ROLES}
    if stored_secret:
        body["secret"] = stored_secret
    status, payload = http("POST", "/api/client", admin_token, body)
    if status not in (200, 201):
        if not stored_secret:
            fail(f"Vytvoření klienta {CLIENT_ID} vrátilo HTTP {status}.")
        body.pop("secret")
        status, payload = http("POST", "/api/client", admin_token, body)
        if status not in (200, 201):
            fail(f"Vytvoření klienta {CLIENT_ID} vrátilo HTTP {status}.")
        stored_secret = None
    if stored_secret:
        print(f"Klient {CLIENT_ID} vytvořen jen s rolí {CLIENT_ROLES}, "
              f"secret převzat z existujícího Secretu {CLIENT_SECRET_NAME}.")
        if not verify_readonly(stored_secret):
            fail(f"Ověření klienta {CLIENT_ID} po vytvoření selhalo.")
        return
    new_secret = None
    if isinstance(payload, dict):
        new_secret = payload.get("clientSecret") or payload.get("secret")
    if not new_secret:
        new_secret = rotate_secret(admin_token)
    write_secret(new_secret)
    print(f"Klient {CLIENT_ID} vytvořen jen s rolí {CLIENT_ROLES} a secret "
          f"uložen do Secretu {CLIENT_SECRET_NAME}.")
    if not verify_readonly(new_secret):
        fail(f"Ověření klienta {CLIENT_ID} po vytvoření selhalo.")


if __name__ == "__main__":
    main()
