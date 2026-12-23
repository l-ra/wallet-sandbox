#!/usr/bin/env python3
"""Záloha a obnova sandboxu. Tajné hodnoty nevypisuje."""
from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

OPERATIONAL_NAMESPACE = "edw-sbx"
RESTORE_NAMESPACE = "edw-sbx-restore"
DB_SECRETS = (
    "keycloak-db",
    "pid-issuer-db",
    "wallet-provider-db",
    "rp-registrar-db",
    "ejbca-db",
)
DUMPS = (
    ("POSTGRES", "keycloak-db", "wallet_sandbox_keycloak", "wallet_sandbox_restore_keycloak", "keycloak.sql"),
    ("POSTGRES", "pid-issuer-db", "wallet_sandbox_pid_issuer", "wallet_sandbox_restore_pid_issuer", "pid-issuer.sql"),
    (
        "POSTGRES",
        "wallet-provider-db",
        "wallet_sandbox_wallet_provider",
        "wallet_sandbox_restore_wallet_provider",
        "wallet-provider.sql",
    ),
    ("MARIADB", "rp-registrar-db", "wallet_sandbox_rp_registrar", "wallet_sandbox_restore_rp_registrar", "rp-registrar.sql"),
    ("MARIADB", "ejbca-db", "wallet_sandbox_ejbca", "wallet_sandbox_restore_ejbca", "ejbca.sql"),
)
VOLUMES = (
    ("eudiplo-api", "api", "/app/data", "eudiplo-data.tar", ()),
    ("status-list", "status-list", "/var/opt/status_lists", "status-list-data.tar", ()),
    ("trust", "trust", "/usr/share/nginx/html", "trust-data.tar", ("index.html", "./index.html")),
    ("ejbca", "ejbca", "/mnt/persistent", "ejbca-data.tar", ()),
)
VOLUME_RESTORE_SCRIPT = (
    "set -eu; dest=$1; tmp=$dest/.wallet-sandbox-restore; "
    'rm -rf "$tmp"; mkdir "$tmp"; tar -C "$tmp" -xf -; '
    "copy_item() ( "
    'src=$1; dst=$2; '
    'if [ -L "$src" ]; then '
    'if [ -e "$dst" ] || [ -L "$dst" ]; then rm -f "$dst" 2>/dev/null || return 0; fi; '
    'ln -s "$(readlink "$src")" "$dst"; '
    'elif [ -d "$src" ]; then '
    'mkdir -p "$dst"; '
    'for child in "$src"/.[!.]* "$src"/..?* "$src"/*; do '
    'if [ ! -e "$child" ] && [ ! -L "$child" ]; then continue; fi; '
    'copy_item "$child" "$dst/${child##*/}"; '
    "done; "
    "else "
    'if [ -e "$dst" ] && [ ! -w "$dst" ]; then rm -f "$dst" 2>/dev/null || return 0; fi; '
    'cp "$src" "$dst"; '
    "fi; "
    "); "
    'for item in "$tmp"/.[!.]* "$tmp"/..?* "$tmp"/*; do '
    'if [ ! -e "$item" ] && [ ! -L "$item" ]; then continue; fi; '
    'copy_item "$item" "$dest/${item##*/}"; '
    'done; rm -rf "$tmp"'
)


def fail(message: str) -> int:
    print(message, file=sys.stderr)
    return 1


def kubectl(args: list[str], stdin: str | bytes | None = None, binary: bool = False) -> subprocess.CompletedProcess:
    payload: str | bytes | None = stdin
    if binary and isinstance(payload, str):
        payload = payload.encode()
    return subprocess.run(
        ["kubectl", *args],
        input=payload,
        capture_output=True,
        text=not binary,
    )


def backup_dir() -> Path:
    path = Path(os.environ["BACKUP_DIR"])
    path.mkdir(parents=True, exist_ok=True)
    os.chmod(path, 0o700)
    return path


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


def secret_json(namespace: str, name: str) -> dict | None:
    result = kubectl(["-n", namespace, "get", "secret", name, "-o", "json"])
    if result.returncode:
        if "NotFound" in result.stderr or "not found" in result.stderr.lower():
            return None
        raise RuntimeError(f"Čtení Secretu {name} selhalo.")
    return json.loads(result.stdout)


def decode_secret(payload: dict) -> dict[str, str]:
    decoded = {}
    for key, value in (payload.get("data") or {}).items():
        decoded[key] = subprocess.run(
            ["base64", "-d"],
            input=value,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    return decoded


def dump_postgres(pod: str, username: str, password: str, database: str, dest: Path) -> None:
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
        'set +x; IFS= read -r PGPASSWORD; export PGPASSWORD; exec pg_dump -h 127.0.0.1 -U "$1" -d "$2" --no-owner --no-acl --clean --if-exists',
        "sh",
        username,
        database,
    ]
    result = kubectl(command, stdin=password + "\n", binary=True)
    if result.returncode:
        raise RuntimeError(f"Záloha PostgreSQL {database} selhala; tajný výstup byl potlačen.")
    dest.write_bytes(result.stdout)
    os.chmod(dest, 0o600)


def dump_mariadb(pod: str, username: str, password: str, database: str, dest: Path) -> None:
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
        'set +x; IFS= read -r MYSQL_PWD; export MYSQL_PWD; exec mariadb-dump --protocol=TCP --host=127.0.0.1 --user="$1" --single-transaction --skip-comments "$2"',
        "sh",
        username,
        database,
    ]
    result = kubectl(command, stdin=password + "\n", binary=True)
    if result.returncode:
        raise RuntimeError(f"Záloha MariaDB {database} selhala; tajný výstup byl potlačen.")
    dest.write_bytes(result.stdout)
    os.chmod(dest, 0o600)


def restore_postgres(pod: str, username: str, password: str, database: str, source: Path) -> None:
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
        username,
        database,
    ]
    result = kubectl(command, stdin=password.encode() + b"\n" + source.read_bytes(), binary=True)
    if result.returncode:
        raise RuntimeError(
            f"Obnova PostgreSQL {database} selhala s kódem {result.returncode}; tajný výstup byl potlačen."
        )


def restore_mariadb(pod: str, username: str, password: str, database: str, source: Path) -> None:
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
        'set +x; IFS= read -r MYSQL_PWD; export MYSQL_PWD; exec mariadb --protocol=TCP --host=127.0.0.1 --user="$1" "$2"',
        "sh",
        username,
        database,
    ]
    result = kubectl(command, stdin=password.encode() + b"\n" + source.read_bytes(), binary=True)
    if result.returncode:
        raise RuntimeError(
            f"Obnova MariaDB {database} selhala s kódem {result.returncode}; tajný výstup byl potlačen."
        )


def backup() -> None:
    root = backup_dir()
    secrets_dir = root / "secrets"
    secrets_dir.mkdir(exist_ok=True)
    os.chmod(secrets_dir, 0o700)
    listed = kubectl(["-n", OPERATIONAL_NAMESPACE, "get", "secret", "-o", "json"])
    if listed.returncode:
        raise RuntimeError("Výpis Secretů v edw-sbx selhal.")
    names = []
    for item in json.loads(listed.stdout).get("items") or []:
        meta = item.get("metadata") or {}
        name = meta.get("name") or ""
        secret_type = item.get("type") or ""
        if not name or secret_type != "Opaque":
            continue
        if name.startswith("sh.helm.release"):
            continue
        payload = {
            "apiVersion": "v1",
            "kind": "Secret",
            "metadata": {"name": name, "namespace": RESTORE_NAMESPACE},
            "type": "Opaque",
            "data": item.get("data") or {},
        }
        path = secrets_dir / f"{name}.json"
        path.write_text(json.dumps(payload))
        os.chmod(path, 0o600)
        names.append(name)
    (root / "secrets.list").write_text("\n".join(sorted(names)) + ("\n" if names else ""))
    print(f"Zálohováno {len(names)} Opaque Secretů z {OPERATIONAL_NAMESPACE}. Hodnoty se nevypisují.")

    pods = {engine: resolve_pod(engine) for engine in ("POSTGRES", "MARIADB")}
    dumps_dir = root / "dumps"
    dumps_dir.mkdir(exist_ok=True)
    os.chmod(dumps_dir, 0o700)
    dumped = 0
    for engine, secret, source_db, _restore_db, filename in DUMPS:
        payload = secret_json(OPERATIONAL_NAMESPACE, secret)
        if not payload:
            print(f"Secret {secret} v {OPERATIONAL_NAMESPACE} chybí; dump {source_db} se přeskočí.")
            continue
        data = decode_secret(payload)
        username = data.get("username") or ""
        password = data.get("password") or ""
        database = data.get("database") or source_db
        if not username or not password:
            raise RuntimeError(f"Secret {secret} nemá použitelné údaje. Hodnoty se nevypisují.")
        dest = dumps_dir / filename
        if engine == "POSTGRES":
            dump_postgres(pods[engine], username, password, database, dest)
        else:
            dump_mariadb(pods[engine], username, password, database, dest)
        dumped += 1
        print(f"Dump {source_db} je uložený. Obsah se nevypisuje.")
    print(f"Hotovo dumpů: {dumped}.")

    volumes_dir = root / "volumes"
    volumes_dir.mkdir(exist_ok=True)
    os.chmod(volumes_dir, 0o700)
    for app, container, mount, filename, extra_excludes in VOLUMES:
        pod = kubectl(
            [
                "-n",
                OPERATIONAL_NAMESPACE,
                "get",
                "pod",
                "-l",
                f"app.kubernetes.io/name={app}",
                "-o",
                "jsonpath={.items[0].metadata.name}",
            ]
        )
        if pod.returncode or not pod.stdout.strip():
            print(f"Pod {app} v {OPERATIONAL_NAMESPACE} není; záloha svazku se přeskočí.")
            continue
        tar = kubectl(
            [
                "-n",
                OPERATIONAL_NAMESPACE,
                "exec",
                pod.stdout.strip(),
                "-c",
                container,
                "--",
                "tar",
                "-C",
                mount,
                "--exclude=lost+found",
                "--exclude=./lost+found",
                "--exclude=.wallet-sandbox-restore",
                "--exclude=./.wallet-sandbox-restore",
                *[flag for name in extra_excludes for flag in ("--exclude", name)],
                "-cf",
                "-",
                ".",
            ],
            binary=True,
        )
        if tar.returncode:
            print(f"Svazek {app} se nepodařilo zálohovat; pokračuji bez něj.")
            continue
        dest = volumes_dir / filename
        dest.write_bytes(tar.stdout)
        os.chmod(dest, 0o600)
        print(f"Svazek {app} je zálohovaný.")


def apply_restore_secrets() -> None:
    root = backup_dir()
    secrets_dir = root / "secrets"
    if not secrets_dir.is_dir():
        raise RuntimeError("Chybí záloha Secretů.")
    copied = 0
    for path in sorted(secrets_dir.glob("*.json")):
        name = path.stem
        if name in DB_SECRETS:
            print(f"Secret {name} se v restore namespace bere z bootstrapu, ne z provozní zálohy.")
            continue
        existing = secret_json(RESTORE_NAMESPACE, name)
        if existing:
            print(f"Secret {RESTORE_NAMESPACE}/{name} už existuje; ponechávám beze změny.")
            continue
        result = kubectl(["apply", "-f", "-"], stdin=path.read_text())
        if result.returncode:
            raise RuntimeError(f"Obnova Secretu {name} selhala. Hodnoty se nevypisují.")
        copied += 1
        print(f"Secret {RESTORE_NAMESPACE}/{name} je obnovený. Hodnoty se nevypisují.")
    print(f"Obnoveno Secretů: {copied}.")


def restore_dumps() -> None:
    root = backup_dir()
    dumps_dir = root / "dumps"
    pods = {engine: resolve_pod(engine) for engine in ("POSTGRES", "MARIADB")}
    restored = 0
    for engine, secret, _source_db, restore_db, filename in DUMPS:
        source = dumps_dir / filename
        if not source.is_file():
            print(f"Dump {filename} chybí; obnova {restore_db} se přeskočí.")
            continue
        payload = secret_json(RESTORE_NAMESPACE, secret)
        if not payload:
            raise RuntimeError(f"Secret {RESTORE_NAMESPACE}/{secret} chybí.")
        data = decode_secret(payload)
        username = data.get("username") or ""
        password = data.get("password") or ""
        database = data.get("database") or restore_db
        if database != restore_db:
            raise RuntimeError(f"Secret {secret} v restore namespace nemá očekávanou databázi.")
        if engine == "POSTGRES":
            restore_postgres(pods[engine], username, password, database, source)
        else:
            restore_mariadb(pods[engine], username, password, database, source)
        restored += 1
        print(f"Databáze {restore_db} je obnovená.")
    print(f"Obnoveno databází: {restored}.")


def command_detail(result: subprocess.CompletedProcess) -> str:
    chunks = []
    for raw in (getattr(result, "stderr", None), getattr(result, "stdout", None)):
        if not raw:
            continue
        text = raw if isinstance(raw, str) else raw.decode("utf-8", "replace")
        chunks.append(text)
    lines = [" ".join(line.split()) for line in "\n".join(chunks).splitlines() if line.strip()]
    if not lines:
        return ""
    skip = ("command terminated with exit code",)
    useful = [line for line in lines if not any(token in line.lower() for token in skip)]
    detail = (useful[0] if useful else lines[-1])[:240]
    lowered = detail.lower()
    if "begin " in lowered and "private" in lowered:
        return ""
    if any(token in lowered for token in ("password=", "token=", "authorization:", "bearer ")):
        return ""
    return detail


def restore_volumes() -> None:
    root = backup_dir()
    volumes_dir = root / "volumes"
    for app, container, mount, filename, _extra_excludes in VOLUMES:
        source = volumes_dir / filename
        if not source.is_file():
            print(f"Záloha svazku {filename} chybí; obnova se přeskočí.")
            continue
        pod = kubectl(
            [
                "-n",
                RESTORE_NAMESPACE,
                "get",
                "pod",
                "-l",
                f"app.kubernetes.io/name={app}",
                "-o",
                "jsonpath={.items[0].metadata.name}",
            ]
        )
        if pod.returncode or not pod.stdout.strip():
            print(f"Pod {app} v {RESTORE_NAMESPACE} není; obnova svazku se přeskočí.")
            continue
        result = kubectl(
            [
                "-n",
                RESTORE_NAMESPACE,
                "exec",
                "-i",
                pod.stdout.strip(),
                "-c",
                container,
                "--",
                "sh",
                "-c",
                VOLUME_RESTORE_SCRIPT,
                "sh",
                mount,
            ],
            stdin=source.read_bytes(),
            binary=True,
        )
        if result.returncode:
            detail = command_detail(result)
            if detail:
                raise RuntimeError(f"Obnova svazku {app} selhala s kódem {result.returncode}: {detail}")
            raise RuntimeError(f"Obnova svazku {app} selhala s kódem {result.returncode}.")
        print(f"Svazek {app} je obnovený v {RESTORE_NAMESPACE}.")


def verify() -> None:
    for secret in DB_SECRETS:
        operational = secret_json(OPERATIONAL_NAMESPACE, secret)
        restored = secret_json(RESTORE_NAMESPACE, secret)
        if operational and not restored:
            raise RuntimeError(f"Restore Secret {secret} chybí.")
        if restored:
            data = decode_secret(restored)
            database = data.get("database") or ""
            if not database.startswith("wallet_sandbox_restore_"):
                raise RuntimeError(f"Restore Secret {secret} nemá restore databázi.")
    master_src = secret_json(OPERATIONAL_NAMESPACE, "eudiplo-env")
    master_dst = secret_json(RESTORE_NAMESPACE, "eudiplo-env")
    if master_src and master_dst:
        src = decode_secret(master_src).get("MASTER_SECRET") or ""
        dst = decode_secret(master_dst).get("MASTER_SECRET") or ""
        if not src or src != dst:
            raise RuntimeError("MASTER_SECRET v restore namespace neodpovídá záloze. Hodnota se nevypisuje.")
        print("MASTER_SECRET v restore namespace odpovídá záloze. Hodnota se nevypisuje.")
    elif master_src:
        raise RuntimeError("Restore Secret eudiplo-env chybí.")
    print("Ověření klíčů restore namespace prošlo. Tajné hodnoty se nevypisují.")


def main() -> int:
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return fail("Záloha a obnova etapy 08 patří jen do GitHub Actions.")
    if not os.environ.get("BACKUP_DIR"):
        return fail("Chybí BACKUP_DIR.")
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    try:
        if command == "backup":
            backup()
        elif command == "secrets":
            apply_restore_secrets()
        elif command == "dumps":
            restore_dumps()
        elif command == "volumes":
            restore_volumes()
        elif command == "verify":
            verify()
        else:
            return fail("Použití: ci-stage08.py backup|secrets|dumps|volumes|verify")
    except RuntimeError as exc:
        return fail(str(exc))
    return 0


if __name__ == "__main__":
    sys.exit(main())
