#!/usr/bin/env python3
"""Připraví all.env nebo předá secrets i variables do GitHubu bez source."""
import argparse
import json
import os
from pathlib import Path
import shlex
import stat
import subprocess
import sys

DEFAULT_DIR = Path.home() / '.config/wallet-sandbox'
CORE = {'KUBECONFIG'} | {f'{engine}_{key}' for engine in ('POSTGRES', 'MARIADB')
                         for key in ('HOST', 'PORT', 'BOOTSTRAP_USER', 'BOOTSTRAP_PASSWORD')}
EXTRA = {'TARGET_SERVER_HOST', 'TARGET_SERVER_USER', 'TARGET_SERVER_SSH_KEY',
         'EUDIPLO_MASTER_SECRET', 'EUDIPLO_AUTH_CLIENT_ID', 'EUDIPLO_AUTH_CLIENT_SECRET',
         'ANDROID_KEYSTORE_BASE64', 'ANDROID_KEY_ALIAS', 'ANDROID_KEY_PASSWORD'}

VARIABLES = {'MARIADB_ACCOUNT_HOST'} | {
    f'{engine}_{key}' for engine in ('POSTGRES', 'MARIADB')
    for key in ('NAMESPACE', 'STATEFULSET', 'CONTAINER')}
CONFIG_KEYS = VARIABLES | {'KUBECONFIG', 'BOOTSTRAP_CONTEXT'} | {
    f'{engine}_{key}' for engine in ('POSTGRES', 'MARIADB')
    for key in ('HOST', 'PORT')}


def private_read(path):
    fd = os.open(path.expanduser(), os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd) as stream:
        info = os.fstat(stream.fileno())
        if (not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid()
                or stat.S_IMODE(info.st_mode) != 0o600):
            raise ValueError('Soubor musí mít vlastníka aktuálního uživatele a práva 0600.')
        return stream.read()


def load(path):
    tokens = shlex.split(private_read(path), comments=True)
    values = {}
    for token in tokens:
        if token == 'export':
            continue
        key, sep, value = token.partition('=')
        if not sep or not key.isidentifier() or key in values or not value:
            raise ValueError('Neplatný env.')
        values[key] = value
    return values


def private_write(path, values):
    path = path.expanduser().absolute()
    repo = Path(__file__).resolve().parent.parent
    if path.resolve() == repo or repo in path.resolve().parents:
        raise ValueError('Env musí být mimo checkout.')
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # O_EXCL nepřepíše ani existující symlink.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as stream:
        for key, value in sorted(values.items()):
            stream.write(f'{key}={shlex.quote(value)}\n')
        stream.flush()
        os.fsync(stream.fileno())


def prepare(args):
    bootstrap = load(args.bootstrap)
    values = {key: bootstrap[key] for key in CORE - {'KUBECONFIG'}}
    # Pouze lokální čtení konfigurace; žádné dotazy na API clusteru.
    result = subprocess.run([
        'kubectl', '--kubeconfig', bootstrap['KUBECONFIG'],
        '--context', bootstrap['BOOTSTRAP_CONTEXT'], 'config', 'view',
        '--raw', '--flatten', '--minify'], capture_output=True, text=True)
    if result.returncode or not result.stdout.strip():
        raise ValueError('Příprava kubeconfigu selhala.')
    values['KUBECONFIG'] = result.stdout
    if args.extra_env:
        extra = load(args.extra_env)
        if not extra.keys() <= EXTRA:
            raise ValueError('Nepovolené doplňkové klíče.')
        values.update(extra)
    private_write(args.env, values)
    print('Soukromý all.env vytvořen; deploy hesla zůstala beze změny.')


def config_pairs(pairs):
    values = {}
    for key, value in pairs:
        if key in values:
            raise ValueError('Duplicitní klíč konfigurace.')
        values[key] = value
    return values


def load_variables(path):
    config = json.loads(private_read(path), object_pairs_hook=config_pairs)
    if (not isinstance(config, dict) or set(config) != CONFIG_KEYS
            or any(not isinstance(value, str) or not value.strip()
                   or any(char in value for char in ('\n', '\r', '\0'))
                   for value in config.values())):
        raise ValueError('Konfigurace neodpovídá aktuálnímu schématu bootstrapu.')
    return {key: config[key] for key in VARIABLES}


def upload(args):
    values = load(args.env)
    if not CORE <= values.keys() or not values.keys() <= CORE | EXTRA:
        raise ValueError('Chybějící nebo nepovolené klíče; administrátorské údaje se nenahrávají.')
    variables = load_variables(args.config)
    groups = (('secret', values), ('variable', variables))
    if args.dry_run:
        for kind, selected in groups:
            print(f'Vybrané názvy {kind} (bez hodnot):')
            print('\n'.join(sorted(selected)))
        return
    # Oba soubory jsou ověřené před prvním zápisem. GH není atomické.
    for kind, selected in groups:
        for key, value in sorted(selected.items()):
            result = subprocess.run(['gh', kind, 'set', key, '--repo', args.repo],
                                    input=value, text=True, capture_output=True)
            if result.returncode:
                raise ValueError('Nahrání selhalo; opakujte se stejnými soubory.')
            print(f'Nastaveno {kind}:', key)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    preparation = sub.add_parser('prepare')
    preparation.add_argument('--bootstrap', type=Path, default=DEFAULT_DIR / 'bootstrap.env')
    preparation.add_argument('--extra-env', type=Path)
    preparation.add_argument('--env', type=Path, default=DEFAULT_DIR / 'all.env')
    uploading = sub.add_parser('upload')
    uploading.add_argument('--env', type=Path, default=DEFAULT_DIR / 'all.env')
    uploading.add_argument('--config', type=Path, default=DEFAULT_DIR / 'bootstrap-config.json',
                           help='Soukromá konfigurace s databázovými variables.')
    uploading.add_argument('--repo', required=True)
    uploading.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()
    try:
        {'prepare': prepare, 'upload': upload}[args.command](args)
    except (ValueError, OSError, KeyError):
        # Výjimka ani stderr podprocesu se nevypisují: mohou obsahovat tajné hodnoty.
        print('Operace nedokončena: ověřte formát, klíče, práva 0600, nástroje a přístup. '
              'Existující soubory nepřepisujte; při částečném nahrání použijte stejné soubory.',
              file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
