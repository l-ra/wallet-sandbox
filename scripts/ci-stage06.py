#!/usr/bin/env python3
"""Připraví tenant sandbox v EUDIPLO pro ověření mdoc PID. Tajné hodnoty nevypisuje."""
from __future__ import annotations

import base64
import json
import os
import ssl
import subprocess
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

API_HOST = os.environ.get("API_HOST", "eudiplo-api.sandbox.walletmap.eu")
NAMESPACE = os.environ.get("NAMESPACE", "edw-sbx")
TENANT_SECRET = os.environ.get("TENANT_SECRET_NAME", "eudiplo-sandbox-tenant")
REG_SECRET = os.environ.get("REGISTRATION_SECRET_NAME", "eudiplo-rp-registration")
LOTE_SIGNER = "https://trust.sandbox.walletmap.eu/lote-signer.pem"
CONFIG_DIR = Path("eudiplo/config/sandbox")


def fail(message: str) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(1)


def kubectl(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["kubectl", *args], capture_output=True, text=True)


def secret_bytes(name: str, key: str) -> bytes | None:
    # kubectl jsonpath s tečkou v klíči (pubeaa-ca.crt, access.p12) vrací prázdný řetězec.
    result = kubectl(["-n", NAMESPACE, "get", "secret", name, "-o", "json"])
    if result.returncode or not result.stdout.strip():
        return None
    payload = json.loads(result.stdout)
    value = (payload.get("data") or {}).get(key)
    if not value:
        return None
    return base64.b64decode(value)


def secret_text(name: str, key: str) -> str | None:
    raw = secret_bytes(name, key)
    if raw is None:
        return None
    return raw.decode()


def http_json(method: str, path: str, token: str, body: dict | None = None) -> tuple[int, object]:
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(
        f"https://{API_HOST}{path}",
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read()
            payload = json.loads(raw) if raw else {}
            return resp.status, payload
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            payload = json.loads(raw) if raw else {}
        except json.JSONDecodeError:
            payload = {}
        return exc.code, payload


def tenant_token() -> str:
    client_id = secret_text(TENANT_SECRET, "CLIENT_ID")
    client_secret = secret_text(TENANT_SECRET, "CLIENT_SECRET")
    if not client_id or not client_secret:
        fail(f"Secret {TENANT_SECRET} nemá CLIENT_ID nebo CLIENT_SECRET. Hodnoty se nevypisují.")
    body = urllib.parse.urlencode(
        {
            "grant_type": "client_credentials",
            "client_id": client_id,
            "client_secret": client_secret,
        }
    ).encode()
    req = urllib.request.Request(
        f"https://{API_HOST}/api/oauth2/token",
        data=body,
        method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            payload = json.load(resp)
    except urllib.error.HTTPError as exc:
        fail(f"Přihlášení klienta tenantu vrátilo HTTP {exc.code}. Token se nevypisuje.")
    token = payload.get("access_token") if isinstance(payload, dict) else None
    if not token:
        fail("Přihlášení klienta tenantu nevrátilo token. Hodnota se nevypisuje.")
    return token


def fetch_lote_der_b64() -> str | None:
    try:
        with urllib.request.urlopen(LOTE_SIGNER, timeout=30, context=ssl.create_default_context()) as resp:
            pem = resp.read()
    except Exception:
        return None
    if b"BEGIN CERTIFICATE" not in pem:
        return None
    der = subprocess.run(
        ["openssl", "x509", "-outform", "DER"],
        input=pem,
        capture_output=True,
        check=False,
    )
    if der.returncode:
        return None
    return base64.b64encode(der.stdout).decode()


def split_certs(chain_pem: str) -> list[str]:
    certs: list[str] = []
    current: list[str] = []
    for line in chain_pem.splitlines():
        current.append(line)
        if line.strip() == "-----END CERTIFICATE-----":
            certs.append("\n".join(current) + "\n")
            current = []
    return certs


def load_json(name: str) -> dict:
    return json.loads((CONFIG_DIR / name).read_text())


def fill_trust(config: dict, der_b64: str) -> dict:
    for credential in config["dcql_query"]["credentials"]:
        for authority in credential["trusted_authorities"]:
            for value in authority["values"]:
                value["verifierX509Der"] = der_b64
    return config


def upsert_presentation(token: str, config: dict) -> None:
    config_id = config["id"]
    status, _ = http_json("GET", f"/api/verifier/config/{config_id}", token)
    if status == 200:
        body = {key: value for key, value in config.items() if key != "id"}
        patch_status, _ = http_json("PATCH", f"/api/verifier/config/{config_id}", token, body)
        if patch_status not in (200, 204):
            fail(f"PATCH konfigurace {config_id} vrátil HTTP {patch_status}.")
        print(f"Konfigurace {config_id} je aktualizovaná.")
        return
    post_status, _ = http_json("POST", "/api/verifier/config", token, config)
    if post_status not in (200, 201):
        fail(f"POST konfigurace {config_id} vrátil HTTP {post_status}.")
    print(f"Konfigurace {config_id} je založená.")


def p12_bytes(raw: bytes) -> bytes:
    if raw.startswith(b"\x30"):
        return raw
    try:
        decoded = base64.b64decode(raw, validate=True)
    except Exception:
        fail("Secret access.p12 nemá použitelný obsah. Hodnota se nevypisuje.")
    if decoded.startswith(b"\x30"):
        return decoded
    fail("Secret access.p12 nemá použitelný obsah. Hodnota se nevypisuje.")
    raise AssertionError


def import_access_key(token: str, workdir: Path) -> None:
    p12_raw = secret_bytes(REG_SECRET, "access.p12")
    password_raw = secret_bytes(REG_SECRET, "access.p12.password")
    if not p12_raw or password_raw is None:
        fail(f"Secret {REG_SECRET} nemá access.p12 nebo access.p12.password. Hodnoty se nevypisují.")
    p12_path = workdir / "access.p12"
    p12_path.write_bytes(p12_bytes(p12_raw))
    p12_path.chmod(0o600)
    env = os.environ.copy()
    env["P12_PASSWORD"] = password_raw.decode()
    converted = subprocess.run(
        [
            sys.executable,
            "scripts/eudiplo-p12-to-import.py",
            "--p12",
            str(p12_path),
            "--out-dir",
            str(workdir / "import"),
        ],
        env=env,
        capture_output=True,
        text=True,
    )
    if converted.returncode:
        fail("Převod PKCS#12 pro EUDIPLO selhal. Tajné hodnoty se nevypisují.")
    key_pem = (workdir / "import" / "key.pem").read_text()
    chain_pem = (workdir / "import" / "chain.pem").read_text()
    body = load_json("key-chain-access.template.json")
    body["keyPem"] = key_pem
    body["crt"] = split_certs(chain_pem)
    status, _ = http_json("GET", "/api/key-chain/eudiplo-access", token)
    if status == 200:
        print("Přístupový klíč eudiplo-access už existuje.")
        return
    post_status, _ = http_json("POST", "/api/key-chain/import", token, body)
    if post_status not in (200, 201):
        fail(f"Import přístupového klíče vrátil HTTP {post_status}.")
    print("Přístupový klíč eudiplo-access je importovaný.")


def registration_ready() -> bool:
    result = kubectl(["-n", NAMESPACE, "get", "secret", REG_SECRET, "-o", "name"])
    return result.returncode == 0 and bool(result.stdout.strip())


def main() -> int:
    command = sys.argv[1] if len(sys.argv) > 1 else "apply"
    if command == "registration-ready":
        return 0 if registration_ready() else 1
    if command != "apply":
        fail("Neznámý příkaz. Použijte apply nebo registration-ready.")

    token = tenant_token()
    der_b64 = fetch_lote_der_b64()
    if not der_b64:
        print("Veřejný certifikát podepisovatele LoTE zatím není dostupný. Konfigurace prezentace se neaplikuje.")
        return 0
    if not registration_ready():
        print(f"Secret {REG_SECRET} chybí. Import klíče a registračního JWT se přeskočí.")
        return 0

    jwt = secret_text(REG_SECRET, "registration.jwt")
    if not jwt:
        fail(f"Secret {REG_SECRET} nemá registration.jwt. Hodnota se nevypisuje.")

    with tempfile.TemporaryDirectory() as tmp:
        workdir = Path(tmp)
        os.chmod(workdir, 0o700)
        import_access_key(token, workdir)

    main_config = fill_trust(load_json("presentation-mdoc-pid.json"), der_b64)
    main_config["registration_cert"]["jwt"] = jwt.strip()
    upsert_presentation(token, main_config)

    overask = fill_trust(load_json("presentation-mdoc-pid-overask.json"), der_b64)
    overask["registration_cert"]["jwt"] = jwt.strip()
    status, _ = http_json("GET", "/api/verifier/config/mdoc-pid-overask", token)
    if status == 200:
        print("Oddělená testovací konfigurace už existuje.")
    else:
        status, _ = http_json("POST", "/api/verifier/config", token, overask)
        if status in (200, 201):
            print("Oddělená konfigurace mimo rozsah registrace byla přijata; akceptace musí doložit odmítnutí.")
        elif status == 400:
            print("EUDIPLO odmítlo konfiguraci mimo rozsah registrace, jak etapa 06 vyžaduje.")
        else:
            fail(f"Kontrola rozsahu registrace vrátila HTTP {status}.")
    print("Konfigurace etapy 06 je připravená. Tajné hodnoty se nevypisují.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
