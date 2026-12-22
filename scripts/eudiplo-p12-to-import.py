#!/usr/bin/env python3
"""Převede PKCS#12 na keyPem a crt pro import do EUDIPLO. Tajné hodnoty nevypisuje."""
from __future__ import annotations

import argparse
import os
import stat
import subprocess
import sys
from pathlib import Path


def fail(message: str) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(1)


def run(args: list[str], stdin: bytes | None = None) -> bytes:
    result = subprocess.run(args, input=stdin, capture_output=True)
    if result.returncode:
        fail("Převod PKCS#12 selhal. Podrobnosti se nevypisují.")
    return result.stdout


def write_private(path: Path, data: bytes) -> None:
    path.write_bytes(data)
    path.chmod(stat.S_IRUSR | stat.S_IWUSR)


def main() -> int:
    parser = argparse.ArgumentParser(description="PKCS#12 na PEM pro EUDIPLO")
    parser.add_argument("--p12", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--password-env", default="P12_PASSWORD")
    args = parser.parse_args()

    password = os.environ.get(args.password_env, "")
    if not password:
        fail(f"Chybí {args.password_env}. Hodnota se nevypisuje.")

    p12 = Path(args.p12)
    out_dir = Path(args.out_dir)
    if not p12.is_file():
        fail("Soubor PKCS#12 není dostupný.")
    out_dir.mkdir(parents=True, exist_ok=True)
    out_dir.chmod(stat.S_IRWXU)

    os.environ[args.password_env] = password
    passin = f"env:{args.password_env}"
    key_pem = run(
        [
            "openssl",
            "pkcs12",
            "-in",
            str(p12),
            "-nocerts",
            "-nodes",
            "-passin",
            passin,
        ]
    )
    chain_pem = run(
        [
            "openssl",
            "pkcs12",
            "-in",
            str(p12),
            "-nokeys",
            "-passin",
            passin,
        ]
    )
    key_pkcs8 = run(
        ["openssl", "pkcs8", "-topk8", "-nocrypt"],
        stdin=key_pem,
    )
    if b"BEGIN PRIVATE KEY" not in key_pkcs8:
        fail("PKCS#12 neobsahuje použitelný privátní klíč.")
    if b"BEGIN CERTIFICATE" not in chain_pem:
        fail("PKCS#12 neobsahuje certifikát.")

    write_private(out_dir / "key.pem", key_pkcs8)
    write_private(out_dir / "chain.pem", chain_pem)
    print("PKCS#12 je převedený do výstupního adresáře. Tajné hodnoty se nevypisují.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
