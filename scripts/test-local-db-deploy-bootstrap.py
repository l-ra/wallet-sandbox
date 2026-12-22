#!/usr/bin/env python3
"""Testy lokální varianty s náhradou kubectl, bez přístupu ke clusteru."""
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
SCRIPT = Path(__file__).with_name('local-bootstrap-db-deploy.py')
spec = importlib.util.spec_from_file_location('bootstrap', SCRIPT)
bootstrap = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bootstrap)


class LocalBootstrapTest(unittest.TestCase):
    def test_local_flow(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            kube = root / 'kubeconfig'
            kube.touch()
            config = {key: 'test-value' for key in bootstrap.CONFIG_KEYS}
            config.update(KUBECONFIG=str(kube), BOOTSTRAP_CONTEXT='selected-context',
                          MARIADB_ACCOUNT_HOST='10.0.0.0/255.255.0.0')
            for engine in bootstrap.ENGINES:
                config.update({f'{engine}_NAMESPACE': 'db', f'{engine}_STATEFULSET': engine.lower(),
                               f'{engine}_CONTAINER': 'db', f'{engine}_PORT': '5432'})
            config_path = root / 'config.json'
            config_path.write_text(json.dumps(config))
            env_path = root / 'bootstrap.env'
            mock = root / 'kubectl'
            mock.write_text('''#!/bin/sh
printf '%s\\n' "$*" >> "$MOCK_ARGS"
pod='{"metadata":{"name":"postgres-0","namespace":"db","ownerReferences":[{"kind":"StatefulSet","name":"postgres"}]},"spec":{"containers":[{"name":"db","image":"postgres:17"}]},"status":{"phase":"Running","conditions":[{"type":"Ready","status":"True"}]}}'
maria='{"metadata":{"name":"mariadb-0","namespace":"db","ownerReferences":[{"kind":"StatefulSet","name":"mariadb"}]},"spec":{"containers":[{"name":"db","image":"mariadb:11"}]},"status":{"phase":"Running","conditions":[{"type":"Ready","status":"True"}]}}'
case " $* " in
  *" get statefulset postgres "*) printf '%s\\n' '{"spec":{"selector":{"matchLabels":{"app":"postgres"}}}}' ;;
  *" get statefulset mariadb "*) printf '%s\\n' '{"spec":{"selector":{"matchLabels":{"app":"mariadb"}}}}' ;;
  *" get statefulsets "*) printf '%s\\n' '{"items":[{"metadata":{"name":"postgres","namespace":"db"},"spec":{"replicas":1,"selector":{"matchLabels":{"app":"postgres"}}}},{"metadata":{"name":"mariadb","namespace":"db"},"spec":{"replicas":1,"selector":{"matchLabels":{"app":"mariadb"}}}}]}' ;;
  *" get pods "*"app=postgres"*) printf '{"items":[%s]}\\n' "$pod" ;;
  *" get pods "*"app=mariadb"*) printf '{"items":[%s]}\\n' "$maria" ;;
  *" get pods "*) printf '{"items":[%s,%s]}\\n' "$pod" "$maria" ;;
  *" get services "*) printf '%s\\n' '{"items":[{"metadata":{"name":"pg-service","namespace":"db"},"spec":{"selector":{"app":"postgres"},"ports":[{"port":5432,"targetPort":5432}]}}]}' ;;
  *" exec "*)
    sql=$(cat)
    printf '%s\\n' "$sql" >> "$MOCK_SQL"
    case "$sql" in
      *"SELECT Host FROM mysql.user"*) printf '%s\\n' '10.0.0.0/255.255.0.0' ;;
    esac
    exit "${MOCK_FAIL:-0}"
    ;;
esac
''')
            mock.chmod(0o700)
            env = dict(os.environ, PATH=f'{root}:' + os.environ['PATH'],
                       MOCK_ARGS=str(root / 'args'), MOCK_SQL=str(root / 'sql'))
            for engine in bootstrap.ENGINES:
                env[f'{engine}_ADMIN_USER'] = 'admin'
                env[f'{engine}_ADMIN_PASSWORD'] = 'test-secret-admin'

            def run(*args, answer='', **changes):
                return subprocess.run(['python3', str(SCRIPT), *args], env=env | changes,
                                      input=answer, text=True, capture_output=True)

            result = run('discover', '--kubeconfig', str(kube), '--context', 'selected-context',
                         '--namespace', 'db')
            self.assertEqual(result.returncode, 0, result.stderr)
            discovered = json.loads(result.stdout)
            self.assertEqual(discovered['statefulsets'][0]['name'], 'postgres')
            self.assertEqual(discovered['statefulsets'][0]['pods'][0]['name'], 'postgres-0')
            self.assertNotIn('secret', (root / 'args').read_text())
            result = run('prepare', '--config', str(config_path), '--env', str(env_path))
            self.assertEqual(result.returncode, 0, result.stderr)
            values = bootstrap.load_env(env_path)
            self.assertEqual(env_path.stat().st_mode & 0o777, 0o600)
            original = env_path.read_bytes()
            self.assertNotIn('ADMIN_PASSWORD', original.decode())
            self.assertNotEqual(run('prepare', '--config', str(config_path), '--env', str(env_path)).returncode, 0)
            self.assertEqual(env_path.read_bytes(), original)
            self.assertNotEqual(run('apply', '--env', str(env_path), answer='NE\n').returncode, 0)
            self.assertFalse((root / 'sql').exists())
            for _ in range(2):
                result = run('apply', '--env', str(env_path), answer='ANO\n', GITHUB_ACTIONS='true')
                self.assertEqual(result.returncode, 0, result.stderr)
                for key in ('POSTGRES_BOOTSTRAP_PASSWORD', 'MARIADB_BOOTSTRAP_PASSWORD'):
                    self.assertNotIn(values[key], result.stdout + result.stderr)
                    self.assertNotIn(values[key], (root / 'args').read_text())
            self.assertEqual(env_path.read_bytes(), original)
            args = (root / 'args').read_text().splitlines()
            self.assertTrue(all('--context selected-context' in line for line in args))
            self.assertNotIn('test-secret-admin', '\n'.join(args))
            sql = (root / 'sql').read_text()
            self.assertIn('CREATE ROLE wallet_sandbox_deploy', sql)
            self.assertIn("'wallet_sandbox_deploy'@'%'", sql)
            self.assertIn("DROP USER IF EXISTS 'wallet_sandbox_deploy'@'10.0.0.0/255.255.0.0'", sql)
            self.assertNotEqual(run('apply', '--env', str(env_path), answer='ANO\n', MOCK_FAIL='1').returncode, 0)
            env_path.chmod(0o644)
            with self.assertRaises(ValueError):
                bootstrap.load_env(env_path)
            env_path.chmod(0o600)
            link = root / 'link.env'
            link.symlink_to(env_path)
            with self.assertRaises(OSError):
                bootstrap.load_env(link)
            self.assertNotEqual(run('prepare', '--config', str(config_path), '--env', str(link)).returncode, 0)


if __name__ == '__main__':
    unittest.main()
