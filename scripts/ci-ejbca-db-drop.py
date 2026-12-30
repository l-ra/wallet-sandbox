#!/usr/bin/env python3
"""Smaže MariaDB databázi a účet EJBCA (issue #162, finální úklid).

Běží jen v GitHub Actions. Heslo bootstrap účtu předává na stdin
kubectl exec, nikdy ho nevypisuje. Idempotentní.
"""
from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

DATABASE = "wallet_sandbox_ejbca"
USERNAME = "wallet_sandbox_ejbca"
REQUIRED = (
    "KUBECONFIG",
    "MARIADB_BOOTSTRAP_USER",
    "MARIADB_BOOTSTRAP_PASSWORD",
    "MARIADB_NAMESPACE",
    "MARIADB_STATEFULSET",
    "MARIADB_CONTAINER",
)


def fail(message: str) -> int:
    print(message, file=sys.stderr)
    return 1


def resolve_pod() -> str:
    script = Path(__file__).with_name("resolve-statefulset-pod.py")
    result = subprocess.run(
        [
            sys.executable,
            str(script),
            "--namespace",
            os.environ["MARIADB_NAMESPACE"],
            "--statefulset",
            os.environ["MARIADB_STATEFULSET"],
            "--kubeconfig",
            os.environ["KUBECONFIG"],
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode:
        raise RuntimeError("Pod StatefulSetu pro MariaDB není dostupný.")
    return result.stdout.strip()


def main() -> int:
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return fail("Úklid databáze EJBCA patří jen do GitHub Actions.")
    missing = [name for name in REQUIRED if not os.environ.get(name)]
    if missing:
        return fail(
            "Chybí GitHub secrets nebo variables pro MariaDB; "
            "databáze EJBCA se nemaže."
        )
    sql = (
        f"DROP DATABASE IF EXISTS `{DATABASE}`;\n"
        f"DROP USER IF EXISTS '{USERNAME}'@'%';\n"
        "SELECT SCHEMA_NAME FROM information_schema.SCHEMATA "
        f"WHERE SCHEMA_NAME = '{DATABASE}';\n"
    )
    command = [
        "kubectl",
        "-n",
        os.environ["MARIADB_NAMESPACE"],
        "exec",
        "-i",
        resolve_pod(),
        "-c",
        os.environ["MARIADB_CONTAINER"],
        "--",
        "sh",
        "-c",
        'set +x; IFS= read -r MYSQL_PWD; export MYSQL_PWD; '
        'exec mariadb --protocol=TCP --host=127.0.0.1 --user="$1" '
        "--batch --skip-column-names",
        "sh",
        os.environ["MARIADB_BOOTSTRAP_USER"],
    ]
    result = subprocess.run(
        command,
        input=os.environ["MARIADB_BOOTSTRAP_PASSWORD"] + "\n" + sql,
        capture_output=True,
        text=True,
    )
    if result.returncode:
        return fail("Smazání databáze EJBCA selhalo; tajný výstup byl potlačen.")
    if DATABASE in result.stdout:
        return fail(f"Databáze {DATABASE} po smazání stále existuje.")
    print(f"MariaDB databáze {DATABASE} a její účet jsou smazané.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
