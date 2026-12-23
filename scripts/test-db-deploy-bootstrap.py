#!/usr/bin/env python3
"""Lokální testy bez clusteru a bez skutečných přístupových údajů."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).with_name('ci-bootstrap-db-deploy.sh')


class BootstrapTest(unittest.TestCase):
    def test_scenarios(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            kube = root / 'config'
            kube.touch()
            mock = root / 'kubectl'
            mock.write_text('''#!/bin/sh
printf '%s\\n' "$*" >> "$MOCK_ARGS"
case " $* " in
  *" get statefulset postgres "*) printf '%s\\n' '{"spec":{"selector":{"matchLabels":{"app":"postgres"}}}}' ;;
  *" get statefulset mariadb "*) printf '%s\\n' '{"spec":{"selector":{"matchLabels":{"app":"mariadb"}}}}' ;;
  *" get pods "*"app=postgres"*) printf '%s\\n' '{"items":[{"metadata":{"name":"postgres-0","ownerReferences":[{"kind":"StatefulSet","name":"postgres"}]},"status":{"phase":"Running","conditions":[{"type":"Ready","status":"True"}]}}]}' ;;
  *" get pods "*"app=mariadb"*) printf '%s\\n' '{"items":[{"metadata":{"name":"mariadb-0","ownerReferences":[{"kind":"StatefulSet","name":"mariadb"}]},"status":{"phase":"Running","conditions":[{"type":"Ready","status":"True"}]}}]}' ;;
  *" exec "*)
    sql=$(cat)
    printf '%s\\n' "$sql" >> "$MOCK_SQL"
    case "$sql" in
      *"SELECT Host FROM mysql.user"*) printf '%s\\n' '10.0.0.0/255.255.0.0' ;;
    esac
    if [ "${MOCK_FAIL:-0}" != 0 ]; then
      printf '%s\\n' 'ERROR:  permission denied to alter role' >&2
      printf '%s\\n' 'DETAIL:  Only roles with the SUPERUSER attribute may change the SUPERUSER attribute.' >&2
      printf '%s\\n' "LINE 1: ALTER ROLE wallet_sandbox_deploy PASSWORD '$POSTGRES_BOOTSTRAP_PASSWORD'" >&2
      printf '%s\\n' "ERROR 1045 (28000): Access denied for user 'admin'@'localhost' (using password: YES)" >&2
      exit 1
    fi
    exit 0
    ;;
esac
''')
            mock.chmod(0o700)
            env = dict(os.environ, GITHUB_ACTIONS='true', KUBECONFIG=str(kube),
                       PATH=f'{root}:' + os.environ['PATH'],
                       MOCK_ARGS=str(root / 'args'), MOCK_SQL=str(root / 'sql'),
                       MARIADB_ACCOUNT_HOST='10.0.0.0/255.255.0.0')
            for engine in ('POSTGRES', 'MARIADB'):
                for name, value in {
                    'NAMESPACE': 'db', 'STATEFULSET': engine.lower(), 'CONTAINER': 'db',
                    'ADMIN_USER': 'admin', 'ADMIN_PASSWORD': 'local-test-admin',
                    'BOOTSTRAP_PASSWORD': 'test_only_' + 'a' * 24,
                }.items():
                    env[f'{engine}_{name}'] = value

            def run(**changes):
                return subprocess.run(['bash', str(SCRIPT)], env=env | changes,
                                      text=True, capture_output=True)

            result = run(GITHUB_ACTIONS='false')
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((root / 'args').exists())
            result = run(MARIADB_ADMIN_PASSWORD='')
            self.assertEqual(result.returncode, 0)
            self.assertFalse((root / 'args').exists())
            result = run(POSTGRES_BOOTSTRAP_PASSWORD="invalid'password")
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((root / 'args').exists())
            for _ in range(2):
                result = run()
                self.assertEqual(result.returncode, 0, result.stderr)
                for name in ('POSTGRES_ADMIN_PASSWORD', 'POSTGRES_BOOTSTRAP_PASSWORD'):
                    self.assertNotIn(env[name], result.stdout + result.stderr)
                    self.assertNotIn(env[name], (root / 'args').read_text())
            sql = (root / 'sql').read_text()
            self.assertIn('CREATE ROLE wallet_sandbox_deploy', sql)
            self.assertIn('rolsuper OR rolreplication OR rolbypassrls', sql)
            self.assertIn(
                'ALTER ROLE wallet_sandbox_deploy WITH LOGIN CREATEDB CREATEROLE PASSWORD',
                sql,
            )
            self.assertIn('admin_option', sql)
            self.assertIn('ADMIN OPTION', sql)
            self.assertNotIn('NOSUPERUSER', sql)
            self.assertNotIn('NOREPLICATION', sql)
            self.assertNotIn('NOBYPASSRLS', sql)
            self.assertIn('`wallet_sandbox_%`.*', sql)
            self.assertIn("REPLACE(HEX(Db), '5C', '') = HEX('wallet_sandbox_%')", sql)
            self.assertIn("HEX(Db) <> HEX('wallet_sandbox_%')", sql)
            self.assertIn("UNHEX(@old_mariadb_grant_hex)", sql)
            self.assertNotIn("Db = 'wallet\\\\_sandbox\\\\_%'", sql)
            self.assertNotIn(r"REVOKE GRANT OPTION ON `wallet\\\\_sandbox\\\\_%`.*", sql)
            self.assertNotIn(r"REVOKE ALL PRIVILEGES ON `wallet\\\\_sandbox\\\\_%`.*", sql)
            self.assertIn("REVOKE GRANT OPTION ON `", sql)
            self.assertIn("REVOKE ALL PRIVILEGES ON `", sql)
            self.assertNotIn('ON `wallet\\_sandbox\\_%`.* TO', sql)
            self.assertIn('GRANT CREATE USER ON *.*', sql)
            self.assertIn("'wallet_sandbox_deploy'@'%'", sql)
            self.assertIn("Host <> '%'", sql)
            self.assertIn("DROP USER IF EXISTS 'wallet_sandbox_deploy'@'10.0.0.0/255.255.0.0'", sql)
            self.assertNotIn("CREATE USER IF NOT EXISTS 'wallet_sandbox_deploy'@'10.0.0.0/255.255.0.0'", sql)
            self.assertNotIn('GRANT ALL PRIVILEGES', sql)
            self.assertNotIn('ALL PRIVILEGES ON *.*', sql)
            args = (root / 'args').read_text()
            self.assertIn('get statefulset postgres', args)
            self.assertIn('exec -i postgres-0', args)
            self.assertIn('exec -i mariadb-0', args)
            failed = run(MOCK_FAIL='1')
            self.assertNotEqual(failed.returncode, 0)
            self.assertIn('permission denied to alter role', failed.stderr)
            self.assertIn('SUPERUSER attribute', failed.stderr)
            self.assertIn('using password: YES', failed.stderr)
            self.assertNotIn(env['POSTGRES_BOOTSTRAP_PASSWORD'], failed.stdout + failed.stderr)
            self.assertNotIn(env['POSTGRES_ADMIN_PASSWORD'], failed.stdout + failed.stderr)
            self.assertNotIn(env['POSTGRES_BOOTSTRAP_PASSWORD'], failed.stderr)
            result = run(POSTGRES_STATEFULSET='', MARIADB_STATEFULSET='',
                         POSTGRES_POD='postgres-0', MARIADB_POD='mariadb-0')
            self.assertEqual(result.returncode, 0)
            self.assertIn('POSTGRES_STATEFULSET', result.stdout)


if __name__ == '__main__':
    unittest.main()
