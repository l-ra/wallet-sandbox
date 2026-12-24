#!/usr/bin/env python3
"""Srovná a ověří URL Trust Validatoru a u PID Issueru i notUseBefore. Tajné hodnoty nevypisuje."""
from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

NAMESPACE = os.environ.get("NAMESPACE", "edw-sbx")
EXPECTED_URL = "http://trust-validator:8080/trust"
EXPECTED_NOT_USE_BEFORE = "PT0S"
CLIENT_ID = "eudiw-abca"
ATTRIBUTE = "trustValidator.serviceUrl"
WALLET_PROVIDER_CA_URL = "https://trust.sandbox.walletmap.eu/wallet-provider-ca.pem"
ABCA_CONTEXTS = ("WalletProviderAttestation", "WalletOrKeyStorageStatus")


def fail(message: str) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(1)


def kubectl(args: list[str], check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["kubectl", *args],
        capture_output=True,
        text=True,
    )
    if check and result.returncode:
        fail("Příkaz kubectl selhal. Výstup se kvůli možným tajným hodnotám nevypisuje.")
    return result


def secret_data(name: str) -> dict[str, str]:
    result = kubectl(["-n", NAMESPACE, "get", "secret", name, "-o", "json"])
    payload = json.loads(result.stdout)
    decoded: dict[str, str] = {}
    for key, value in (payload.get("data") or {}).items():
        decoded[key] = base64.b64decode(value).decode("utf-8", "surrogateescape")
    return decoded


def http_json(
    url: str,
    data: bytes | None = None,
    headers: dict[str, str] | None = None,
    method: str | None = None,
) -> tuple[int, bytes]:
    request = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def admin_token(admin: dict[str, str]) -> str:
    username = admin.get("username") or ""
    password = admin.get("password") or ""
    if not username or not password:
        fail("Secret keycloak-admin nemá uživatelské jméno nebo heslo. Hodnoty se nevypisují.")
    body = urllib.parse.urlencode(
        {
            "grant_type": "password",
            "client_id": "admin-cli",
            "username": username,
            "password": password,
        }
    ).encode()
    last_error = "Keycloak zatím nevydal správcovský token."
    for _ in range(18):
        status, payload = http_json(
            "https://idp.sandbox.walletmap.eu/realms/master/protocol/openid-connect/token",
            data=body,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        if status == 200:
            token = json.loads(payload.decode()).get("access_token")
            if token:
                return token
        last_error = f"Správcovský token Keycloaku zatím není dostupný (HTTP {status})."
        time.sleep(10)
    fail(last_error)
    raise AssertionError


def client_representation(token: str) -> dict:
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    status, payload = http_json(
        "https://idp.sandbox.walletmap.eu/admin/realms/pid-issuer-realm/clients?clientId="
        + urllib.parse.quote(CLIENT_ID),
        headers=headers,
    )
    if status != 200:
        fail(f"Klienta {CLIENT_ID} se nepodařilo načíst.")
    clients = json.loads(payload.decode())
    if not clients:
        fail(f"Realm pid-issuer-realm neobsahuje klienta {CLIENT_ID}.")
    client_uuid = clients[0]["id"]
    status, payload = http_json(
        f"https://idp.sandbox.walletmap.eu/admin/realms/pid-issuer-realm/clients/{client_uuid}",
        headers=headers,
    )
    if status != 200:
        fail(f"Reprezentaci klienta {CLIENT_ID} se nepodařilo načíst.")
    return json.loads(payload.decode())


def live_client_url(client: dict) -> str:
    attributes = client.get("attributes") or {}
    return str(attributes.get(ATTRIBUTE) or "")


def ensure_keycloak_url() -> None:
    admin = secret_data("keycloak-admin")
    token = admin_token(admin)
    client = client_representation(token)
    current = live_client_url(client)
    print(f"Živý atribut {ATTRIBUTE} klienta {CLIENT_ID}: {current or '(prázdný)'}")
    if current != EXPECTED_URL:
        attributes = dict(client.get("attributes") or {})
        attributes[ATTRIBUTE] = EXPECTED_URL
        client["attributes"] = attributes
        client.pop("secret", None)
        headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        status, _ = http_json(
            "https://idp.sandbox.walletmap.eu/admin/realms/pid-issuer-realm/clients/"
            + client["id"],
            data=json.dumps(client).encode(),
            headers=headers,
            method="PUT",
        )
        if status not in (204, 200):
            fail(f"Atribut {ATTRIBUTE} klienta {CLIENT_ID} se nepodařilo srovnat.")
        client = client_representation(token)
        current = live_client_url(client)
        print(f"Živý atribut {ATTRIBUTE} klienta {CLIENT_ID} po srovnání: {current or '(prázdný)'}")
    if current != EXPECTED_URL:
        fail(f"Živý realm nemá {ATTRIBUTE}={EXPECTED_URL}.")
    print(f"Živý realm používá {EXPECTED_URL}. Tajné hodnoty se nevypsaly.")


def live_pid_issuer_env(name: str) -> str:
    result = kubectl(
        [
            "-n",
            NAMESPACE,
            "get",
            "deployment/pid-issuer",
            "-o",
            f"jsonpath={{.spec.template.spec.containers[0].env[?(@.name=='{name}')].value}}",
        ]
    )
    return (result.stdout or "").strip()


def ensure_pid_issuer_url() -> None:
    current = live_pid_issuer_env("ISSUER_TRUST_SERVICE_URL")
    print(f"Živá hodnota ISSUER_TRUST_SERVICE_URL: {current or '(prázdná)'}")
    if current != EXPECTED_URL:
        fail(f"PID Issuer nemá ISSUER_TRUST_SERVICE_URL={EXPECTED_URL}.")
    print(f"Živá konfigurace PID Issueru používá {EXPECTED_URL}.")
    not_use_before = live_pid_issuer_env("ISSUER_PID_SD_JWT_VC_NOTUSEBEFORE")
    print(f"Živá hodnota ISSUER_PID_SD_JWT_VC_NOTUSEBEFORE: {not_use_before or '(prázdná)'}")
    if not_use_before != EXPECTED_NOT_USE_BEFORE:
        fail(f"PID Issuer nemá ISSUER_PID_SD_JWT_VC_NOTUSEBEFORE={EXPECTED_NOT_USE_BEFORE}.")
    print(f"Živá konfigurace PID Issueru používá ISSUER_PID_SD_JWT_VC_NOTUSEBEFORE={EXPECTED_NOT_USE_BEFORE}.")


def post_status(url: str) -> int:
    status, _ = http_json(
        url,
        data=b"{}",
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    return status


def pem_to_der_b64(pem: bytes) -> str:
    lines = [
        line.strip()
        for line in pem.decode("ascii", "strict").splitlines()
        if line.strip() and not line.startswith("-----")
    ]
    if not lines:
        fail("Veřejný certifikát Wallet Provider CA se nepodařilo přečíst.")
    return "".join(lines)


def dummy_cert_b64() -> str:
    with tempfile.TemporaryDirectory() as tmp:
        key_path = os.path.join(tmp, "key.pem")
        cert_path = os.path.join(tmp, "cert.pem")
        generated = subprocess.run(
            [
                "openssl",
                "req",
                "-x509",
                "-newkey",
                "rsa:2048",
                "-nodes",
                "-keyout",
                key_path,
                "-out",
                cert_path,
                "-days",
                "1",
                "-subj",
                "/CN=abca-trust-check",
            ],
            capture_output=True,
            text=True,
        )
        if generated.returncode:
            fail("Kontrolní certifikát pro ABCA dotaz se nepodařilo vygenerovat.")
        with open(cert_path, "rb") as handle:
            return pem_to_der_b64(handle.read())


def public_wallet_ca_b64() -> str:
    status, payload = http_json(WALLET_PROVIDER_CA_URL)
    if status != 200:
        fail(f"Veřejný certifikát Wallet Provider CA vrátil HTTP {status}.")
    return pem_to_der_b64(payload)


def post_trust_query(url: str, chain_b64: str, context: str) -> tuple[int, dict]:
    body = json.dumps({"chain": [chain_b64], "verificationContext": context}).encode()
    status, payload = http_json(
        url,
        data=body,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
        method="POST",
    )
    parsed: dict = {}
    if payload:
        try:
            loaded = json.loads(payload.decode())
            if isinstance(loaded, dict):
                parsed = loaded
        except json.JSONDecodeError:
            parsed = {}
    return status, parsed


def describe_trust_failure(status: int, parsed: dict, context: str) -> None:
    description = str(parsed.get("description") or "")
    if "cannot be parsed" in description or "Failed to read HTTP message" in description:
        fail(f"Trust Validator nepřijal ABCA tělo s verificationContext {context}.")
    if "No configuration found" in description:
        fail(f"Trust Validator nemá konfiguraci pro verificationContext {context}.")
    fail(f"ABCA dotaz {context} vrátil HTTP {status}. Tělo odpovědi se nevypisuje.")


def check_abca_query(base_url: str) -> None:
    dummy = dummy_cert_b64()
    wallet_ca = public_wallet_ca_b64()
    trust_url = f"{base_url}/trust"
    for context in ABCA_CONTEXTS:
        status, parsed = post_trust_query(trust_url, dummy, context)
        if status != 200 or "trusted" not in parsed:
            describe_trust_failure(status, parsed, context)
        print(
            f"ABCA dotaz {context} s kontrolním certifikátem vrátil HTTP 200, "
            f"trusted={bool(parsed.get('trusted'))}."
        )
    status, parsed = post_trust_query(trust_url, wallet_ca, "WalletProviderAttestation")
    if status != 200 or "trusted" not in parsed:
        describe_trust_failure(status, parsed, "WalletProviderAttestation")
    trusted = bool(parsed.get("trusted"))
    print(
        "ABCA dotaz WalletProviderAttestation s veřejnou Wallet Provider CA "
        f"vrátil HTTP 200, trusted={trusted}."
    )
    if not trusted:
        fail("Trust Validator nepřijal veřejnou Wallet Provider CA jako důvěryhodnou.")
    print("Trust Validator přijímá ABCA dotaz. Certifikáty ani tajné hodnoty se nevypisují.")


def with_trust_validator_forward(check) -> None:
    local_port = "18080"
    process = subprocess.Popen(
        [
            "kubectl",
            "-n",
            NAMESPACE,
            "port-forward",
            "svc/trust-validator",
            f"{local_port}:8080",
        ],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        ready = False
        for _ in range(30):
            if process.poll() is not None:
                fail("Port-forward na Trust Validator skončil. Služba se nerestartovala.")
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{local_port}/actuator/health", timeout=2)
                ready = True
                break
            except Exception:
                time.sleep(1)
        if not ready:
            fail("Trust Validator přes port-forward neodpověděl na /actuator/health.")
        check(f"http://127.0.0.1:{local_port}")
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()


def check_trust_route() -> None:
    def _check(base_url: str) -> None:
        root_status = post_status(f"{base_url}/")
        trust_status = post_status(f"{base_url}/trust")
        print(f"POST / na Trust Validator vrátil HTTP {root_status}.")
        print(f"POST /trust na Trust Validator vrátil HTTP {trust_status}.")
        if root_status != 404:
            fail("POST / na Trust Validator má vracet 404, protože kontrola důvěry je na /trust.")
        if trust_status == 404:
            fail("POST /trust na Trust Validator vrátil 404. Cesta kontroly důvěry chybí.")
        print("Trust Validator přijímá POST /trust. Tělo odpovědi se nevypisuje.")

    with_trust_validator_forward(_check)


def check_live_trust_validator() -> None:
    def _check(base_url: str) -> None:
        root_status = post_status(f"{base_url}/")
        trust_status = post_status(f"{base_url}/trust")
        print(f"POST / na Trust Validator vrátil HTTP {root_status}.")
        print(f"POST /trust na Trust Validator vrátil HTTP {trust_status}.")
        if root_status != 404:
            fail("POST / na Trust Validator má vracet 404, protože kontrola důvěry je na /trust.")
        if trust_status == 404:
            fail("POST /trust na Trust Validator vrátil 404. Cesta kontroly důvěry chybí.")
        check_abca_query(base_url)

    with_trust_validator_forward(_check)


def main() -> int:
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "keycloak":
        ensure_keycloak_url()
        check_trust_route()
        return 0
    if command == "pid-issuer":
        ensure_pid_issuer_url()
        check_trust_route()
        return 0
    if command == "trust-validator":
        check_live_trust_validator()
        return 0
    fail("Použití: ci-trust-validator-url.py keycloak|pid-issuer|trust-validator")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
