#!/usr/bin/env python3
"""Lokálně vypíše hesla Keycloak ze Secretů sandboxového clusteru.

Spouštějte na stroji operátora s kubectl a kubeconfigem volajícího.
Výchozí kubeconfig je $HOME/.kube/config, případně cesta v KUBECONFIG.
Výstup je tajný. Hodnoty nevkládejte do chatu, issues, PR ani logů.
Skript nic nezapisuje do souboru a cluster nemění.
"""
from __future__ import annotations

import argparse
import base64
import json
import os
import shutil
import subprocess
import sys

DEFAULT_NAMESPACE = "edw-sbx"
ADMIN_SECRET = "keycloak-admin"
PERSONS_SECRET = "sandbox-persons"
ISSUER_SECRET = "pid-issuer-env"
PERSON_USERS = ("sandbox-operator", "sandbox-tester")
ISSUER_USER_KEY = "ISSUER_KEYCLOAK_USERNAME"
ISSUER_PASSWORD_KEY = "ISSUER_KEYCLOAK_PASSWORD"


def fail(message: str) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(1)


def kubectl(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["kubectl", *args],
        capture_output=True,
        text=True,
    )


def require_kubectl() -> None:
    if shutil.which("kubectl") is None:
        fail("Chybí kubectl. Nainstalujte ho a nastavte kubeconfig volajícího.")


def secret_payload(namespace: str, name: str) -> dict | None:
    result = kubectl(["-n", namespace, "get", "secret", name, "-o", "json"])
    if result.returncode:
        return None
    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError:
        fail(f"Secret {namespace}/{name} se nepodařilo přečíst. Hodnoty se nevypisují.")
    if not isinstance(payload, dict):
        fail(f"Secret {namespace}/{name} nemá očekávaný tvar. Hodnoty se nevypisují.")
    return payload


def require_secret(namespace: str, name: str) -> dict[str, str]:
    payload = secret_payload(namespace, name)
    if payload is None:
        fail(f"Chybí Secret {namespace}/{name} nebo k němu kubectl nemá přístup.")
    return decode_secret(namespace, name, payload)


def decode_secret(namespace: str, name: str, payload: dict) -> dict[str, str]:
    decoded: dict[str, str] = {}
    for key, value in (payload.get("data") or {}).items():
        if not isinstance(value, str):
            fail(f"Secret {namespace}/{name} má neplatný klíč {key}. Hodnoty se nevypisují.")
        try:
            decoded[key] = base64.b64decode(value).decode("utf-8")
        except (ValueError, UnicodeDecodeError):
            fail(f"Secret {namespace}/{name} má nečitelný klíč {key}. Hodnoty se nevypisují.")
    return decoded


def require_key(namespace: str, secret: str, data: dict[str, str], key: str) -> str:
    value = data.get(key)
    if value is None or value == "":
        fail(f"Secret {namespace}/{secret} nemá klíč {key}.")
    return value


def issuer_login(namespace: str) -> tuple[str, str] | None:
    payload = secret_payload(namespace, ISSUER_SECRET)
    if payload is None:
        return None
    data = decode_secret(namespace, ISSUER_SECRET, payload)
    username = data.get(ISSUER_USER_KEY)
    password = data.get(ISSUER_PASSWORD_KEY)
    if username and password:
        return username, password
    return None


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description=(
            "Vypíše uživatelská jména a hesla Keycloak ze Secretů clusteru. "
            "Výstup je tajný."
        )
    )
    parser.add_argument(
        "-n",
        "--namespace",
        default=os.environ.get("NAMESPACE", DEFAULT_NAMESPACE),
        help=f"Namespace Secretů (výchozí {DEFAULT_NAMESPACE}).",
    )
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    namespace = args.namespace.strip() or DEFAULT_NAMESPACE
    require_kubectl()

    admin = require_secret(namespace, ADMIN_SECRET)
    admin_user = require_key(namespace, ADMIN_SECRET, admin, "username")
    admin_password = require_key(namespace, ADMIN_SECRET, admin, "password")

    persons = require_secret(namespace, PERSONS_SECRET)
    person_passwords = {
        username: require_key(
            namespace, PERSONS_SECRET, persons, f"{username}-password"
        )
        for username in PERSON_USERS
    }
    copied = issuer_login(namespace)

    print("VAROVÁNÍ: Následující výstup obsahuje tajné hodnoty.")
    print("Nevkládejte ho do chatu, issues, PR ani logů.")
    print()
    print(f"Keycloak admin (Secret {ADMIN_SECRET})")
    print(f"username: {admin_user}")
    print(f"password: {admin_password}")
    print()
    print(f"Realm pid-issuer-realm (Secret {PERSONS_SECRET})")
    for username in PERSON_USERS:
        print(f"{username}: {person_passwords[username]}")
    if copied:
        print()
        print(f"PID Issuer kopie admin přihlášení (Secret {ISSUER_SECRET})")
        print(f"{ISSUER_USER_KEY}: {copied[0]}")
        print(f"{ISSUER_PASSWORD_KEY}: {copied[1]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
