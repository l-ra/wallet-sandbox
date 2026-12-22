#!/usr/bin/env python3
"""Přidá veřejnou polovinu TARGET_SERVER_SSH_KEY do authorized_keys cílového účtu.

Privátní klíč se nevypisuje a nedává na příkazovou řádku. Veřejný klíč není tajný.
Bez už existujícího přístupu na cílový účet skript klíč sám nenainstaluje.
"""
import argparse
import os
from pathlib import Path
import shlex
import stat
import subprocess
import sys
import tempfile

NEEDED = ('TARGET_SERVER_HOST', 'TARGET_SERVER_USER', 'TARGET_SERVER_SSH_KEY')


def load_env(path):
    fd = os.open(path.expanduser(), os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd) as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or stat.S_IMODE(info.st_mode) != 0o600):
            raise ValueError('Soubor musí mít vlastníka aktuálního uživatele a práva 0600.')
        tokens = shlex.split(stream.read(), comments=True)
    values = {}
    for token in tokens:
        if token == 'export':
            continue
        key, sep, value = token.partition('=')
        if not sep or not key.isidentifier() or key in values or not value:
            raise ValueError('Neplatný env.')
        values[key] = value
    return values


def collect(extra_env):
    values = {}
    if extra_env:
        loaded = load_env(extra_env)
        values.update({key: loaded[key] for key in NEEDED if key in loaded})
    for key in NEEDED:
        if os.environ.get(key):
            values[key] = os.environ[key]
    missing = [key for key in NEEDED if not values.get(key)]
    if missing:
        raise ValueError('Chybí ' + ', '.join(missing) + '. Hodnoty se nevypisují.')
    user = values['TARGET_SERVER_USER']
    if not user.replace('_', '').replace('-', '').isalnum() or user[0].isdigit():
        raise ValueError('TARGET_SERVER_USER má neplatný tvar. Hodnota se nevypisuje.')
    return values


def public_key(private_key):
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / 'target_ssh_key'
        path.write_text(private_key if private_key.endswith('\n') else private_key + '\n')
        path.chmod(0o600)
        result = subprocess.run(
            ['ssh-keygen', '-y', '-f', str(path)],
            capture_output=True, text=True)
    if result.returncode or not result.stdout.strip():
        raise ValueError('Z TARGET_SERVER_SSH_KEY nelze odvodit veřejný klíč. Privátní klíč se nevypisuje.')
    line = result.stdout.strip()
    if 'PRIVATE KEY' in line or not line.split()[0].startswith(('ssh-', 'ecdsa-', 'sk-')):
        raise ValueError('Odvozený veřejný klíč má neočekávaný tvar.')
    return line


def remote_script(pubkey):
    quoted = shlex.quote(pubkey)
    return (
        'set -eu\n'
        'umask 077\n'
        'mkdir -p "$HOME/.ssh"\n'
        'chmod 700 "$HOME/.ssh"\n'
        'touch "$HOME/.ssh/authorized_keys"\n'
        'chmod 600 "$HOME/.ssh/authorized_keys"\n'
        f'grep -qxF -- {quoted} "$HOME/.ssh/authorized_keys" '
        f'|| printf "%s\\n" {quoted} >> "$HOME/.ssh/authorized_keys"\n'
    )


def install(values, identity):
    pubkey = public_key(values['TARGET_SERVER_SSH_KEY'])
    command = [
        'ssh', '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=accept-new',
        '-o', 'ConnectTimeout=15',
    ]
    if identity:
        command.extend(['-i', str(identity), '-o', 'IdentitiesOnly=yes'])
    command.extend([
        '--', f"{values['TARGET_SERVER_USER']}@{values['TARGET_SERVER_HOST']}",
        'sh', '-s',
    ])
    result = subprocess.run(command, input=remote_script(pubkey), text=True,
                            capture_output=True)
    if result.returncode:
        print('Veřejný klíč k ručnímu vložení:', pubkey)
        raise ValueError(
            'Cílový účet není dostupný existujícím SSH přístupem. '
            'Veřejný klíč výše vložte do authorized_keys cílového účtu. '
            'Privátní klíč se nevypisuje.')
    print('Veřejný klíč je v authorized_keys cílového účtu.')
    print(pubkey)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--extra-env', type=Path)
    parser.add_argument('--identity', type=Path,
                        help='Už autorizovaný privátní klíč pro přihlášení. Není to TARGET_SERVER_SSH_KEY, dokud ten na cíli ještě není.')
    parser.add_argument('--print-public-key', action='store_true',
                        help='Jen vypíše veřejný klíč a na cíl se nepřipojuje.')
    args = parser.parse_args()
    try:
        values = collect(args.extra_env)
        if args.print_public_key:
            print(public_key(values['TARGET_SERVER_SSH_KEY']))
            return 0
        install(values, args.identity)
    except (ValueError, OSError, KeyError):
        print('Operace nedokončena: ověřte extra.env, práva 0600, tvar klíče a existující přístup na cílový účet. '
              'Privátní klíč se nevypisuje.', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
