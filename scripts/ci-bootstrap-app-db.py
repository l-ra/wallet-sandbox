#!/usr/bin/env python3
"""Založí aplikační databáze a Kubernetes Secrets. Tajné hodnoty nevypisuje."""
from __future__ import annotations

import json
import os
import re
import secrets
import string
import subprocess
import sys
from pathlib import Path

OPERATIONAL_NAMESPACE = "edw-sbx"
RESTORE_NAMESPACE = "edw-sbx-restore"
ALLOWED_NAMESPACES = {OPERATIONAL_NAMESPACE, RESTORE_NAMESPACE}
PASSWORD_ALPHABET = string.ascii_letters + string.digits + "_-"
IDENT = re.compile(r"^wallet_sandbox_[a-z0-9_]+$")
HOST = re.compile(r"^[A-Za-z0-9._:-]+$")
PORT = re.compile(r"^[0-9]{1,5}$")

OPERATIONAL_SERVICES = (
    {
        "engine": "POSTGRES",
        "database": "wallet_sandbox_keycloak",
        "username": "wallet_sandbox_keycloak",
        "secret": "keycloak-db",
    },
    {
        "engine": "POSTGRES",
        "database": "wallet_sandbox_pid_issuer",
        "username": "wallet_sandbox_pid_issuer",
        "secret": "pid-issuer-db",
    },
    {
        "engine": "POSTGRES",
        "database": "wallet_sandbox_wallet_provider",
        "username": "wallet_sandbox_wallet_provider",
        "secret": "wallet-provider-db",
    },
    {
        "engine": "MARIADB",
        "database": "wallet_sandbox_rp_registrar",
        "username": "wallet_sandbox_rp_registrar",
        "secret": "rp-registrar-db",
    },
    {
        "engine": "MARIADB",
        "database": "wallet_sandbox_ejbca",
        "username": "wallet_sandbox_ejbca",
        "secret": "ejbca-db",
    },
)

RESTORE_SERVICES = (
    {
        "engine": "POSTGRES",
        "database": "wallet_sandbox_restore_keycloak",
        "username": "wallet_sandbox_restore_keycloak",
        "secret": "keycloak-db",
    },
    {
        "engine": "POSTGRES",
        "database": "wallet_sandbox_restore_pid_issuer",
        "username": "wallet_sandbox_restore_pid_issuer",
        "secret": "pid-issuer-db",
    },
    {
        "engine": "POSTGRES",
        "database": "wallet_sandbox_restore_wallet_provider",
        "username": "wallet_sandbox_restore_wallet_provider",
        "secret": "wallet-provider-db",
    },
    {
        "engine": "MARIADB",
        "database": "wallet_sandbox_restore_rp_registrar",
        "username": "wallet_sandbox_restore_rp_registrar",
        "secret": "rp-registrar-db",
    },
    {
        "engine": "MARIADB",
        "database": "wallet_sandbox_restore_ejbca",
        "username": "wallet_sandbox_restore_ejbca",
        "secret": "ejbca-db",
    },
)


def current_namespace() -> str:
    return os.environ.get("NAMESPACE", OPERATIONAL_NAMESPACE)


def services_for(namespace: str) -> tuple[dict[str, str], ...]:
    if namespace == RESTORE_NAMESPACE:
        return RESTORE_SERVICES
    return OPERATIONAL_SERVICES

REQUIRED = (
    "KUBECONFIG",
    "POSTGRES_HOST",
    "POSTGRES_PORT",
    "POSTGRES_BOOTSTRAP_USER",
    "POSTGRES_BOOTSTRAP_PASSWORD",
    "POSTGRES_NAMESPACE",
    "POSTGRES_STATEFULSET",
    "POSTGRES_CONTAINER",
    "MARIADB_HOST",
    "MARIADB_PORT",
    "MARIADB_BOOTSTRAP_USER",
    "MARIADB_BOOTSTRAP_PASSWORD",
    "MARIADB_NAMESPACE",
    "MARIADB_STATEFULSET",
    "MARIADB_CONTAINER",
)


def skip(message: str) -> int:
    print(message)
    return 0


def fail(message: str) -> int:
    print(message, file=sys.stderr)
    return 1


def kubectl(args: list[str], stdin: str | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["kubectl", *args],
        input=stdin,
        capture_output=True,
        text=True,
    )


def resolve_pod(engine: str) -> str:
    script = Path(__file__).with_name("resolve-statefulset-pod.py")
    result = subprocess.run(
        [
            sys.executable,
            str(script),
            "--namespace",
            os.environ[f"{engine}_NAMESPACE"],
            "--statefulset",
            os.environ[f"{engine}_STATEFULSET"],
            "--kubeconfig",
            os.environ["KUBECONFIG"],
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode:
        raise RuntimeError(f"Pod StatefulSetu pro {engine} není dostupný.")
    return result.stdout.strip()


def secret_data(name: str) -> dict[str, str] | None:
    result = kubectl(["-n", current_namespace(), "get", "secret", name, "-o", "json"])
    if result.returncode:
        if "NotFound" in result.stderr or "not found" in result.stderr.lower():
            return None
        raise RuntimeError(f"Čtení Secretu {name} selhalo.")
    payload = json.loads(result.stdout)
    data = payload.get("data") or {}
    decoded = {}
    for key, value in data.items():
        decoded[key] = subprocess.run(
            ["base64", "-d"],
            input=value,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    return decoded


def generate_password() -> str:
    return "".join(secrets.choice(PASSWORD_ALPHABET) for _ in range(32))


def ensure_namespace() -> None:
    namespace = current_namespace()
    result = kubectl(["get", "namespace", namespace, "-o", "name"])
    if result.returncode or not result.stdout.strip():
        created = kubectl(["create", "namespace", namespace])
        if created.returncode:
            raise RuntimeError(f"Namespace {namespace} nelze připravit.")


def postgres_sql(database: str, username: str, password: str) -> str:
    # CREATE DATABASE … OWNER vyžaduje SET ROLE na aplikační roli.
    # Účet s CREATEROLE po založení role SET ROLE ve výchozím stavu nemá
    # (PostgreSQL 16: admin_option ano, set_option ne). Bootstrap proto
    # databázi vlastní a aplikační roli udělí CONNECT, CREATE a TEMPORARY.
    # ALTER ROLE nesmí uvádět NOSUPERUSER: změna atributu SUPERUSER vyžaduje
    # SUPERUSER i při nastavení na false. CREATEROLE bez SUPERUSER opakovaný
    # běh jinak ukončí permission denied to alter role.
    return f"""DO $bootstrap$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{username}') THEN
    CREATE ROLE {username} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD '{password}';
  ELSE
    ALTER ROLE {username} WITH LOGIN NOCREATEDB NOCREATEROLE PASSWORD '{password}';
  END IF;
END
$bootstrap$;
SELECT 'CREATE DATABASE {database}'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = '{database}')\\gexec
GRANT CONNECT, CREATE, TEMPORARY ON DATABASE {database} TO {username};
"""


def mariadb_sql(database: str, username: str, password: str) -> str:
    account = f"'{username}'@'%'"
    return (
        f"CREATE DATABASE IF NOT EXISTS `{database}`;\n"
        f"CREATE USER IF NOT EXISTS {account} IDENTIFIED BY '{password}';\n"
        f"ALTER USER {account} IDENTIFIED BY '{password}';\n"
        f"GRANT SELECT, INSERT, UPDATE, DELETE, CREATE, DROP, INDEX, ALTER, "
        f"REFERENCES, LOCK TABLES, CREATE VIEW, SHOW VIEW, TRIGGER, CREATE ROUTINE, "
        f"ALTER ROUTINE, EXECUTE, EVENT, CREATE TEMPORARY TABLES "
        f"ON `{database}`.* TO {account};\n"
    )


def exec_sql(engine: str, pod: str, sql: str, database: str = "postgres") -> None:
    if engine == "POSTGRES":
        command = [
            "-n",
            os.environ["POSTGRES_NAMESPACE"],
            "exec",
            "-i",
            pod,
            "-c",
            os.environ["POSTGRES_CONTAINER"],
            "--",
            "sh",
            "-c",
            'set +x; IFS= read -r PGPASSWORD; export PGPASSWORD; exec psql -X -w -h 127.0.0.1 -U "$1" -d "$2" -v ON_ERROR_STOP=1',
            "sh",
            os.environ["POSTGRES_BOOTSTRAP_USER"],
            database,
        ]
        stdin = os.environ["POSTGRES_BOOTSTRAP_PASSWORD"] + "\n" + sql
    else:
        command = [
            "-n",
            os.environ["MARIADB_NAMESPACE"],
            "exec",
            "-i",
            pod,
            "-c",
            os.environ["MARIADB_CONTAINER"],
            "--",
            "sh",
            "-c",
            'set +x; IFS= read -r MYSQL_PWD; export MYSQL_PWD; exec mariadb --protocol=TCP --host=127.0.0.1 --user="$1" --batch --skip-column-names',
            "sh",
            os.environ["MARIADB_BOOTSTRAP_USER"],
        ]
        stdin = os.environ["MARIADB_BOOTSTRAP_PASSWORD"] + "\n" + sql
    result = kubectl(command, stdin=stdin)
    if result.returncode:
        raise RuntimeError(f"SQL bootstrap {engine} selhal; tajný výstup byl potlačen.")


def create_secret(name: str, values: dict[str, str]) -> None:
    env_file = "".join(f"{key}={values[key]}\n" for key in values)
    result = kubectl(
        ["-n", current_namespace(), "create", "secret", "generic", name, "--from-env-file=/dev/stdin"],
        stdin=env_file,
    )
    if result.returncode:
        raise RuntimeError(f"Vytvoření Secretu {name} selhalo.")


def bootstrap_service(service: dict[str, str], pods: dict[str, str]) -> None:
    engine = service["engine"]
    database = service["database"]
    username = service["username"]
    secret = service["secret"]
    if not IDENT.match(database) or not IDENT.match(username):
        raise RuntimeError("Neplatný název databáze nebo účtu.")
    existing = secret_data(secret)
    if existing:
        password = existing.get("password", "")
        if existing.get("username") != username or existing.get("database") != database:
            raise RuntimeError(f"Secret {secret} neodpovídá očekávané databázi.")
        if not re.fullmatch(r"[A-Za-z0-9_-]{24,128}", password):
            raise RuntimeError(f"Secret {secret} nemá použitelnou hodnotu hesla.")
        print(f"Secret {current_namespace()}/{secret} už existuje; heslo se znovu použije.")
    else:
        password = generate_password()
    sql = postgres_sql(database, username, password) if engine == "POSTGRES" else mariadb_sql(database, username, password)
    exec_sql(engine, pods[engine], sql)
    if engine == "POSTGRES":
        exec_sql(
            engine,
            pods[engine],
            f"GRANT CONNECT, CREATE, TEMPORARY ON DATABASE {database} TO {username};\n"
            f"GRANT USAGE, CREATE ON SCHEMA public TO {username};\n",
            database=database,
        )
    if existing:
        print(f"Databáze {database} je srovnaná; Secret zůstal beze změny.")
        return
    host = os.environ[f"{engine}_HOST"]
    port = os.environ[f"{engine}_PORT"]
    create_secret(
        secret,
        {
            "host": host,
            "port": port,
            "database": database,
            "username": username,
            "password": password,
        },
    )
    print(f"Secret {current_namespace()}/{secret} je vytvořený. Hodnoty se nevypisují.")


def main() -> int:
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return fail("Aplikační bootstrap patří jen do GitHub Actions.")
    missing = [name for name in REQUIRED if not os.environ.get(name)]
    if missing:
        return skip("Chybí GitHub secrets nebo variables pro aplikační databáze; databáze se nemění.")
    if not Path(os.environ["KUBECONFIG"]).is_file():
        return fail("Kubeconfig nelze číst.")
    namespace = current_namespace()
    if namespace not in ALLOWED_NAMESPACES:
        return fail("NAMESPACE smí být jen edw-sbx nebo edw-sbx-restore.")
    for engine in ("POSTGRES", "MARIADB"):
        if not HOST.match(os.environ[f"{engine}_HOST"]) or not PORT.match(os.environ[f"{engine}_PORT"]):
            return fail(f"Neplatný host nebo port pro {engine}.")
        password = os.environ[f"{engine}_BOOTSTRAP_PASSWORD"]
        if not re.fullmatch(r"[A-Za-z0-9_-]{24,128}", password):
            return fail(f"{engine}_BOOTSTRAP_PASSWORD musí mít 24–128 znaků A–Z, a–z, 0–9, _ nebo -.")
    try:
        ensure_namespace()
        pods = {engine: resolve_pod(engine) for engine in ("POSTGRES", "MARIADB")}
        for service in services_for(namespace):
            bootstrap_service(service, pods)
        admin = secret_data("keycloak-admin")
        if admin:
            print(f"Secret {namespace}/keycloak-admin už existuje; ponechávám beze změny.")
        else:
            create_secret(
                "keycloak-admin",
                {
                    "host": "",
                    "port": "",
                    "database": "",
                    "username": "admin",
                    "password": generate_password(),
                },
            )
            print(f"Secret {namespace}/keycloak-admin je vytvořený. Hodnoty se nevypisují.")
    except RuntimeError as exc:
        return fail(str(exc))
    print("Aplikační databáze a Secrets jsou připravené.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
