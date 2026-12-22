#!/usr/bin/env python3
"""Vygeneruje podpis APK do domova uživatele a předá ho do GitHub secrets přes gh.

Hodnoty nevypisuje, nedává je na argv a neukládá je do Gitu.
"""
from __future__ import annotations

import argparse
import base64
import os
from pathlib import Path
import secrets
import shutil
import stat
import string
import subprocess
import sys

SECRET_NAMES = (
    "ANDROID_KEYSTORE_BASE64",
    "ANDROID_KEY_ALIAS",
    "ANDROID_KEY_PASSWORD",
)
DEFAULT_ALIAS = "wallet-sandbox"
PASSWORD_ALPHABET = string.ascii_letters + string.digits + "_-"
KEYSTORE_NAME = "sign"
META_NAME = "signing.env"


def fail(message: str) -> int:
    print(message, file=sys.stderr)
    return 1


def home_dir() -> Path:
    return Path.home().expanduser().resolve()


def store_dir() -> Path:
    directory = home_dir() / ".config" / "wallet-sandbox" / "apk-signing"
    if directory != home_dir() and home_dir() not in directory.parents:
        raise ValueError("Úložiště podpisu musí být v domovském adresáři uživatele.")
    repo = Path(__file__).resolve().parent.parent
    if directory == repo or repo in directory.parents:
        raise ValueError("Úložiště podpisu musí být mimo checkout.")
    return directory


def store_paths() -> tuple[Path, Path, Path]:
    directory = store_dir()
    return directory, directory / KEYSTORE_NAME, directory / META_NAME


def ensure_private_dir(directory: Path) -> None:
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(directory, 0o700)


def private_write(path: Path, data: bytes) -> None:
    flags = os.O_WRONLY | os.O_CREAT | os.O_TRUNC | os.O_NOFOLLOW
    fd = os.open(path, flags, 0o600)
    with os.fdopen(fd, "wb") as stream:
        stream.write(data)
        stream.flush()
        os.fsync(stream.fileno())
    os.chmod(path, 0o600)


def private_read(path: Path) -> bytes:
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(stream.fileno())
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_uid != os.getuid()
            or stat.S_IMODE(info.st_mode) != 0o600
        ):
            raise ValueError("Soubor podpisu musí mít vlastníka uživatele a práva 0600.")
        return stream.read()


def parse_meta(raw: bytes) -> dict[str, str]:
    values: dict[str, str] = {}
    for line in raw.decode().splitlines():
        if not line or line.startswith("#"):
            continue
        key, sep, value = line.partition("=")
        if not sep or key not in {"ANDROID_KEY_ALIAS", "ANDROID_KEY_PASSWORD"} or not value:
            raise ValueError("Neplatný soubor signing.env.")
        values[key] = value
    if set(values) != {"ANDROID_KEY_ALIAS", "ANDROID_KEY_PASSWORD"}:
        raise ValueError("signing.env nemá alias a heslo.")
    return values


def generate_password() -> str:
    return "".join(secrets.choice(PASSWORD_ALPHABET) for _ in range(32))


def generate_keystore(keystore: Path, alias: str, password: str) -> None:
    if not shutil.which("keytool"):
        raise ValueError("Chybí keytool z JDK.")
    env = os.environ.copy()
    env["WALLET_SANDBOX_STOREPASS"] = password
    try:
        result = subprocess.run(
            [
                "keytool",
                "-genkeypair",
                "-keystore",
                str(keystore),
                "-alias",
                alias,
                "-keyalg",
                "RSA",
                "-keysize",
                "2048",
                "-validity",
                "10000",
                "-storetype",
                "PKCS12",
                "-dname",
                "CN=Wallet Sandbox",
                "-storepass:env",
                "WALLET_SANDBOX_STOREPASS",
                "-keypass:env",
                "WALLET_SANDBOX_STOREPASS",
            ],
            env=env,
            capture_output=True,
            text=True,
        )
    finally:
        env["WALLET_SANDBOX_STOREPASS"] = ""
    if result.returncode or not keystore.is_file():
        if keystore.exists():
            keystore.unlink()
        raise ValueError("Generování keystore selhalo.")
    os.chmod(keystore, 0o600)


def load_existing() -> tuple[Path, str, str, bytes] | None:
    directory, keystore, meta = store_paths()
    if not keystore.exists() and not meta.exists():
        return None
    if not keystore.is_file() or not meta.is_file():
        raise ValueError("Neúplné lokální úložiště podpisu; nic se nepřepisuje.")
    values = parse_meta(private_read(meta))
    blob = private_read(keystore)
    if not blob:
        raise ValueError("Keystore je prázdný.")
    return directory, values["ANDROID_KEY_ALIAS"], values["ANDROID_KEY_PASSWORD"], blob


def create_store() -> tuple[Path, str, str, bytes]:
    directory, keystore, meta = store_paths()
    ensure_private_dir(directory)
    alias = DEFAULT_ALIAS
    password = generate_password()
    generate_keystore(keystore, alias, password)
    private_write(
        meta,
        f"ANDROID_KEY_ALIAS={alias}\nANDROID_KEY_PASSWORD={password}\n".encode(),
    )
    return directory, alias, password, private_read(keystore)


def gh_repo(explicit: str | None) -> str:
    if explicit:
        return explicit
    if os.environ.get("GH_REPO"):
        return os.environ["GH_REPO"]
    result = subprocess.run(
        ["gh", "repo", "view", "--json", "nameWithOwner", "-q", ".nameWithOwner"],
        capture_output=True,
        text=True,
    )
    if result.returncode or not result.stdout.strip():
        raise ValueError("Nelze určit repozitář; použijte --repo OWNER/REPO.")
    return result.stdout.strip()


def upload(repo: str, alias: str, password: str, keystore: bytes) -> None:
    if not shutil.which("gh"):
        raise ValueError("Chybí příkaz gh.")
    payload = {
        "ANDROID_KEYSTORE_BASE64": base64.b64encode(keystore).decode(),
        "ANDROID_KEY_ALIAS": alias,
        "ANDROID_KEY_PASSWORD": password,
    }
    for name in SECRET_NAMES:
        result = subprocess.run(
            ["gh", "secret", "set", name, "--repo", repo],
            input=payload[name],
            capture_output=True,
            text=True,
        )
        payload[name] = ""
        if result.returncode:
            raise ValueError("Nahrání secretů selhalo; opakujte se stejným lokálním úložištěm.")
        print(f"Nastaven secret: {name}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", help="OWNER/REPO; jinak GH_REPO nebo aktuální gh repo.")
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Ověří existující lokální úložiště a vypíše jen názvy secretů. Nic negeneruje.",
    )
    args = parser.parse_args()
    alias = ""
    password = ""
    keystore = b""
    try:
        existing = load_existing()
        if args.dry_run:
            directory = store_dir()
            print(f"Lokální úložiště: {directory}")
            print("Názvy secretů: " + ", ".join(SECRET_NAMES))
            if existing is None:
                print("Úložiště zatím není. Ostrý běh ho v tomto adresáři vytvoří.")
            else:
                print("Úložiště je připravené. Hodnoty se nevypisují.")
            print("Dry-run: GitHub se nemění.")
            return 0
        if existing is None:
            directory, alias, password, keystore = create_store()
        else:
            directory, alias, password, keystore = existing
        print(f"Lokální úložiště: {directory}")
        print("Názvy secretů: " + ", ".join(SECRET_NAMES))
        upload(gh_repo(args.repo), alias, password, keystore)
        print("Hotovo. Hodnoty se nevypisují.")
        return 0
    except (OSError, ValueError) as exc:
        return fail(str(exc))
    finally:
        alias = ""
        password = ""
        keystore = b""


if __name__ == "__main__":
    sys.exit(main())
