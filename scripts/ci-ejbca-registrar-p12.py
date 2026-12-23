#!/usr/bin/env python3
"""Připraví a zapíše Secrets klientského P12 registrátoru. Tajné hodnoty nevypisuje."""
from __future__ import annotations

import base64
import json
import os
import secrets
import string
import subprocess
import sys
from pathlib import Path

NAMESPACE = "edw-sbx"
ALPHABET = string.ascii_letters + string.digits
EJBCA_SECRET = "rp-registrar-ejbca"
ENV_SECRET = "rp-registrar-env"
EJBCA_KEYS = ("client.p12", "management-ca.pem")
ENV_KEYS = ("CLIENTP12_ARCHIVE_PASSWORD", "EJBCA_USERNAME", "EJBCA_PASSWORD")


def fail(message: str) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(1)


def kubectl(args: list[str], stdin: str | None = None, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(["kubectl", *args], input=stdin, capture_output=True, text=True)
    if check and result.returncode:
        fail("Příkaz kubectl selhal. Výstup se kvůli možným tajným hodnotám nevypisuje.")
    return result


def secret_exists(name: str) -> bool:
    result = kubectl(["-n", NAMESPACE, "get", "secret", name, "-o", "name"], check=False)
    return result.returncode == 0 and bool(result.stdout.strip())


def secret_bytes(name: str) -> dict[str, bytes]:
    result = kubectl(["-n", NAMESPACE, "get", "secret", name, "-o", "json"])
    payload = json.loads(result.stdout)
    return {key: base64.b64decode(value) for key, value in (payload.get("data") or {}).items()}


def secret_complete(name: str, keys: tuple[str, ...]) -> bool:
    if not secret_exists(name):
        return False
    data = secret_bytes(name)
    return all(data.get(key) for key in keys)


def secrets_complete() -> bool:
    return secret_complete(EJBCA_SECRET, EJBCA_KEYS) and secret_complete(ENV_SECRET, ENV_KEYS)


def apply_secret(name: str, literals: dict[str, str] | None = None, files: dict[str, Path] | None = None) -> None:
    payload = {
        "apiVersion": "v1",
        "kind": "Secret",
        "metadata": {"name": name, "namespace": NAMESPACE},
        "type": "Opaque",
        "data": {},
    }
    for key, value in (literals or {}).items():
        payload["data"][key] = base64.b64encode(value.encode()).decode()
    for key, path in (files or {}).items():
        payload["data"][key] = base64.b64encode(path.read_bytes()).decode()
    kubectl(["apply", "-f", "-"], stdin=json.dumps(payload))
    print(f"Kubernetes Secret {name} je založený. Obsah se nevypisuje.")


def rand(length: int) -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(length))


def workdir() -> Path:
    raw = os.environ.get("P12_WORKDIR") or os.environ.get("RUNNER_TEMP")
    if raw:
        path = Path(raw)
    else:
        path = Path.home() / ".cache" / "wallet-sandbox-p12"
    path.mkdir(parents=True, exist_ok=True)
    os.chmod(path, 0o700)
    return path


def write_job_env(path: Path, values: dict[str, str]) -> None:
    lines = [f"{key}={value}" for key, value in values.items()]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.chmod(path, 0o600)


def prepare() -> None:
    work = workdir()
    job = work / "job.env"
    issue = "1"
    if secrets_complete():
        env = {key: value.decode("utf-8") for key, value in secret_bytes(ENV_SECRET).items()}
        write_job_env(
            job,
            {
                "P12_PASSWORD": env["CLIENTP12_ARCHIVE_PASSWORD"],
                "EJBCA_USERNAME": env["EJBCA_USERNAME"],
                "EJBCA_PASSWORD": env["EJBCA_PASSWORD"],
                "SEED_PASSWORD": rand(24),
                "ISSUE_P12": "0",
            },
        )
        issue = "0"
        print("Existující Secrets registrátoru se znovu použijí. Hodnoty se nevypisují.")
    elif secret_exists(EJBCA_SECRET) or secret_exists(ENV_SECRET):
        fail(
            "Secret rp-registrar-ejbca nebo rp-registrar-env existuje, ale nemá všechny klíče. "
            "Doplnění bez původního hesla P12 nejde. Hodnoty se nevypisují."
        )
    else:
        write_job_env(
            job,
            {
                "P12_PASSWORD": rand(24),
                "EJBCA_USERNAME": "rp-registrar",
                "EJBCA_PASSWORD": rand(24),
                "SEED_PASSWORD": rand(24),
                "ISSUE_P12": "1",
            },
        )
        print("Hesla pro P12 a EJBCA uživatele vznikla ve workflow. Hodnoty se nevypisují.")
    print(f"ISSUE_P12={issue}")


def apply_from_files() -> None:
    work = workdir()
    job = work / "job.env"
    p12 = work / "client.p12"
    pem = work / "management-ca.pem"
    if not job.is_file():
        fail("Chybí připravený vstup úlohy. Hodnoty se nevypisují.")
    values = {}
    for line in job.read_text(encoding="utf-8").splitlines():
        if not line or "=" not in line:
            continue
        key, value = line.split("=", 1)
        values[key] = value
    if values.get("ISSUE_P12") == "1":
        if not p12.is_file() or not pem.is_file():
            fail("Chybí vydaný P12 nebo Management CA PEM. Obsah se nevypisuje.")
        apply_secret(EJBCA_SECRET, files={"client.p12": p12, "management-ca.pem": pem})
        apply_secret(
            ENV_SECRET,
            literals={
                "CLIENTP12_ARCHIVE_PASSWORD": values["P12_PASSWORD"],
                "EJBCA_USERNAME": values["EJBCA_USERNAME"],
                "EJBCA_PASSWORD": values["EJBCA_PASSWORD"],
            },
        )
    else:
        if not pem.is_file():
            fail("Chybí Management CA PEM. Obsah se nevypisuje.")
        current = secret_bytes(EJBCA_SECRET)
        pem_path = work / "management-ca.pem"
        p12_path = work / "client.p12"
        p12_path.write_bytes(current["client.p12"])
        os.chmod(p12_path, 0o600)
        apply_secret(EJBCA_SECRET, files={"client.p12": p12_path, "management-ca.pem": pem_path})
        print("Existující klientský P12 zůstal v Secretu. Obsah se nevypisuje.")
    if not secrets_complete():
        fail("Secrets registrátoru po zápisu nemají všechny klíče.")
    print("Secrets rp-registrar-ejbca a rp-registrar-env mají požadované klíče. Hodnoty se nevypisují.")


def ready() -> int:
    if secrets_complete():
        print("Klientský materiál EJBCA pro registrátor je v clusteru.")
        return 0
    print("Chybí úplné Secrets rp-registrar-ejbca nebo rp-registrar-env.")
    return 2


def main() -> int:
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "prepare":
        prepare()
        return 0
    if command == "apply":
        apply_from_files()
        return 0
    if command == "ready":
        return ready()
    fail("Použití: ci-ejbca-registrar-p12.py prepare|apply|ready")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
