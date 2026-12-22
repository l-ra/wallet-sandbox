#!/usr/bin/env python3
"""Lokální bootstrap: metadata → konfigurace → soukromý env → potvrzené SQL."""
import argparse
import getpass
import json
import os
from pathlib import Path
import secrets
import shlex
import stat
import subprocess
import sys

ENGINES = ('POSTGRES', 'MARIADB')
CONFIG_KEYS = {'KUBECONFIG', 'BOOTSTRAP_CONTEXT', 'MARIADB_ACCOUNT_HOST'} | {
    f'{engine}_{key}' for engine in ENGINES
    for key in ('NAMESPACE', 'POD', 'CONTAINER', 'HOST', 'PORT')}
ENV_KEYS = CONFIG_KEYS | {f'{engine}_{key}' for engine in ENGINES
                          for key in ('BOOTSTRAP_USER', 'BOOTSTRAP_PASSWORD')}
SCRIPT = Path(__file__).with_name('ci-bootstrap-db-deploy.sh')
DEFAULT_ENV = Path.home() / '.config/wallet-sandbox/bootstrap.env'


def discover(args):
    # Jen metadata vybraných prostředků, nikdy Secrets, env ani logy podů.
    base = ['kubectl', '--kubeconfig', args.kubeconfig, '--context', args.context]
    result = {'context': args.context, 'pods': [], 'services': []}
    for kind in ('pods', 'services'):
        command = base + ['get', kind]
        command += ['-n', args.namespace] if args.namespace else ['-A']
        # Kubectl projektuje jen potřebná pole; plný Pod s případnými env
        # hodnotami se nikdy nevrací do procesu Python ani do výstupu agenta.
        prefix = r'{range .items[*]}{.metadata.namespace}{"\t"}{.metadata.name}{"\t"}'
        if kind == 'pods':
            fields = (r'{.metadata.labels}{"\t"}{range .spec.containers[*]}'
                      r'{.name}{"="}{.image}{";"}{end}')
        else:
            fields = (r'{.spec.selector}{"\t"}{range .spec.ports[*]}'
                      r'{.port}{":"}{.targetPort}{";"}{end}')
        projection = prefix + fields + r'{"\n"}{end}'
        response = subprocess.run(command + ['-o', 'jsonpath=' + projection],
                                  capture_output=True, text=True)
        if response.returncode:
            raise ValueError('Čtení metadat selhalo; zkontrolujte přístup a namespace.')
        for line in response.stdout.splitlines():
            namespace, name, labels, details = line.split('\t')
            record = {'namespace': namespace, 'name': name}
            if kind == 'pods':
                record['labels'] = labels
                record['containers'] = [dict(zip(('name', 'image'), entry.split('=', 1)))
                                        for entry in details.split(';') if entry]
                # Heuristika; finální výběr vždy potvrdí operátor.
                if not any(term in c['image'].lower()
                           for c in record['containers']
                           for term in ('postgres', 'mariadb', 'mysql')):
                    continue
            else:
                record['selector'] = labels
                record['ports'] = [entry for entry in details.split(';') if entry]
            result[kind].append(record)
    print(json.dumps(result, ensure_ascii=False, indent=2))


def prepare(args):
    values = json.loads(Path(args.config).read_text())
    if set(values) != CONFIG_KEYS or any(not isinstance(v, str) or not v or
                                        '\n' in v or '\r' in v for v in values.values()):
        raise ValueError('Konfigurace musí obsahovat přesně řetězcové klíče z dokumentace.')
    for engine in ENGINES:
        values[f'{engine}_BOOTSTRAP_USER'] = 'wallet_sandbox_deploy'
        values[f'{engine}_BOOTSTRAP_PASSWORD'] = secrets.token_urlsafe(36)
    path = args.env.expanduser().resolve()
    repo = SCRIPT.resolve().parent.parent
    if path == repo or repo in path.parents:
        raise ValueError('Env musí ležet mimo checkout repozitáře.')
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    # O_EXCL odmítne existující soubor i symlink; soubor vznikne rovnou s 0600.
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, 'w') as stream:
        for key, value in sorted(values.items()):
            stream.write(f'{key}={shlex.quote(value)}\n')
        stream.flush()
        os.fsync(stream.fileno())
    print('Soukromý env byl vytvořen před změnou databází; uchovejte jej pro opakování.')


def load_env(path):
    fd = os.open(path.expanduser(), os.O_RDONLY | os.O_NOFOLLOW)
    with os.fdopen(fd) as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or stat.S_IMODE(info.st_mode) != 0o600:
            raise ValueError('Env musí být běžný soubor vlastněný uživatelem s právy 0600.')
        values = {}
        for line in stream:
            words = shlex.split(line, comments=True)
            if len(words) != 1 or '=' not in words[0]:
                raise ValueError('Neplatný formát env.')
            key, value = words[0].split('=', 1)
            if key in values:
                raise ValueError('Duplicitní klíč env.')
            values[key] = value
    if set(values) != ENV_KEYS or not all(values.values()):
        raise ValueError('Env nemá očekávané klíče nebo obsahuje prázdné hodnoty.')
    return values


def apply(args):
    values = load_env(args.env)
    print('Kontext:', values['BOOTSTRAP_CONTEXT'])
    for engine in ENGINES:
        print(engine, '/'.join(values[f'{engine}_{k}'] for k in ('NAMESPACE', 'POD', 'CONTAINER')))
    print('MariaDB account host:', values['MARIADB_ACCOUNT_HOST'])
    if input('Založit/srovnat deploy účty? Napište ANO: ') != 'ANO':
        raise ValueError('Zrušeno bez změny databází.')
    env = dict(os.environ, **values)
    # Vynucení lokální větve i při zděděném prostředí Actions.
    env['GITHUB_ACTIONS'] = 'false'
    for engine in ENGINES:
        for field in ('USER', 'PASSWORD'):
            key = f'{engine}_ADMIN_{field}'
            env[key] = os.environ.get(key) or getpass.getpass(f'{key} (nevypisuje se): ')
            if not env[key]:
                raise ValueError('Chybí administrátorský přístup; databáze se nemění.')
    result = subprocess.run(['bash', str(SCRIPT), '--local-approved'], env=env)
    if result.returncode:
        raise ValueError('Bootstrap selhal; zachovejte stejný env pro opakování.')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    discovery = sub.add_parser('discover')
    discovery.add_argument('--kubeconfig', required=True)
    discovery.add_argument('--context', required=True)
    discovery.add_argument('--namespace')
    preparation = sub.add_parser('prepare')
    preparation.add_argument('--config', required=True)
    preparation.add_argument('--env', type=Path, default=DEFAULT_ENV)
    application = sub.add_parser('apply')
    application.add_argument('--env', type=Path, default=DEFAULT_ENV)
    args = parser.parse_args()
    try:
        {'discover': discover, 'prepare': prepare, 'apply': apply}[args.command](args)
    except (ValueError, OSError, KeyError, EOFError):
        # Nevypisujeme výjimky: mohou obsahovat tajný vstup nebo obsah env.
        print('Operace nedokončena. Zkontrolujte vstupy, oprávnění a dokumentaci; '
              'env nepřepisujte a při částečném selhání použijte stejné údaje.', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
