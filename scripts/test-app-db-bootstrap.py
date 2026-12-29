#!/usr/bin/env python3
"""Lokální testy aplikačního bootstrapu bez clusteru a bez skutečných hesel."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).with_name("ci-bootstrap-app-db.py")


class AppDbBootstrapTest(unittest.TestCase):
    def test_scenarios(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            kube = root / "config"
            kube.touch()
            mock = root / "kubectl"
            mock.write_text(
                """#!/bin/sh
printf '%s\\n' "$*" >> "$MOCK_ARGS"
case " $* " in
  *" get statefulset postgres "*) printf '%s\\n' '{"spec":{"selector":{"matchLabels":{"app":"postgres"}}}}' ;;
  *" get statefulset mariadb "*) printf '%s\\n' '{"spec":{"selector":{"matchLabels":{"app":"mariadb"}}}}' ;;
  *" get pods "*"app=postgres"*) printf '%s\\n' '{"items":[{"metadata":{"name":"postgres-0","ownerReferences":[{"kind":"StatefulSet","name":"postgres"}]},"status":{"phase":"Running","conditions":[{"type":"Ready","status":"True"}]}}]}' ;;
  *" get pods "*"app=mariadb"*) printf '%s\\n' '{"items":[{"metadata":{"name":"mariadb-0","ownerReferences":[{"kind":"StatefulSet","name":"mariadb"}]},"status":{"phase":"Running","conditions":[{"type":"Ready","status":"True"}]}}]}' ;;
  *" get namespace edw-sbx-restore "*) printf '%s\\n' 'namespace/edw-sbx-restore' ;;
  *" get namespace edw-sbx "*) printf '%s\\n' 'namespace/edw-sbx' ;;
  *" get secret "*)
    name=""
    prev=""
    for arg in "$@"; do
      if [ "$prev" = "secret" ]; then name=$arg; fi
      prev=$arg
    done
    if [ -f "$MOCK_SECRETS/$name" ]; then
      cat "$MOCK_SECRETS/$name"
      exit 0
    fi
    printf 'Error from server (NotFound): secrets "%s" not found\\n' "$name" >&2
    exit 1
    ;;
  *" create secret generic "*)
    name=""
    prev=""
    for arg in "$@"; do
      if [ "$prev" = "generic" ]; then name=$arg; fi
      prev=$arg
    done
    body=$(cat)
    printf '%s\\n' "$body" >> "$MOCK_SECRET_BODY"
    python3 - "$MOCK_SECRETS/$name" "$body" <<'PY'
import base64, json, sys
path, body = sys.argv[1], sys.argv[2]
data = {}
for line in body.splitlines():
    key, _, value = line.partition("=")
    data[key] = base64.b64encode(value.encode()).decode()
open(path, "w").write(json.dumps({"data": data}))
PY
    printf 'secret/%s created\\n' "$name"
    ;;
  *" exec "*)
    sql=$(cat)
    printf '%s\\n' "$sql" >> "$MOCK_SQL"
    exit 0
    ;;
esac
"""
            )
            mock.chmod(0o700)
            secrets_dir = root / "secrets"
            secrets_dir.mkdir()
            env = dict(
                os.environ,
                GITHUB_ACTIONS="true",
                KUBECONFIG=str(kube),
                PATH=f"{root}:" + os.environ["PATH"],
                MOCK_ARGS=str(root / "args"),
                MOCK_SQL=str(root / "sql"),
                MOCK_SECRETS=str(secrets_dir),
                MOCK_SECRET_BODY=str(root / "secret-body"),
                POSTGRES_HOST="postgres.internal",
                POSTGRES_PORT="5432",
                POSTGRES_BOOTSTRAP_USER="wallet_sandbox_deploy",
                POSTGRES_BOOTSTRAP_PASSWORD="pg_bootstrap_" + "a" * 24,
                POSTGRES_NAMESPACE="db",
                POSTGRES_STATEFULSET="postgres",
                POSTGRES_CONTAINER="db",
                MARIADB_HOST="mariadb.internal",
                MARIADB_PORT="3306",
                MARIADB_BOOTSTRAP_USER="wallet_sandbox_deploy",
                MARIADB_BOOTSTRAP_PASSWORD="md_bootstrap_" + "b" * 24,
                MARIADB_NAMESPACE="db",
                MARIADB_STATEFULSET="mariadb",
                MARIADB_CONTAINER="db",
            )

            def run(**changes):
                return subprocess.run(
                    ["python3", str(SCRIPT)],
                    env=env | changes,
                    text=True,
                    capture_output=True,
                )

            result = run(GITHUB_ACTIONS="false")
            self.assertNotEqual(result.returncode, 0)
            self.assertFalse((root / "args").exists())

            result = run(POSTGRES_BOOTSTRAP_PASSWORD="")
            self.assertEqual(result.returncode, 0)
            self.assertFalse((root / "args").exists())

            result = run()
            self.assertEqual(result.returncode, 0, result.stderr)
            combined = result.stdout + result.stderr
            self.assertNotIn(env["POSTGRES_BOOTSTRAP_PASSWORD"], combined)
            self.assertNotIn(env["MARIADB_BOOTSTRAP_PASSWORD"], combined)
            first_secrets = (root / "secret-body").read_text()
            self.assertIn("password=", first_secrets)
            passwords = [
                line.split("=", 1)[1]
                for line in first_secrets.splitlines()
                if line.startswith("password=")
            ]
            self.assertEqual(len(passwords), 5)
            for password in passwords:
                self.assertNotIn(password, combined)
                self.assertNotIn(password, (root / "args").read_text())

            sql = (root / "sql").read_text()
            self.assertIn("wallet_sandbox_keycloak", sql)
            self.assertNotIn("wallet_sandbox_ejbca", sql)
            self.assertIn("'wallet_sandbox_rp_registrar'@'%'", sql)
            self.assertNotIn("SUPERUSER", sql.replace("NOSUPERUSER", ""))
            self.assertIn("CREATE ROLE wallet_sandbox_keycloak LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE", sql)
            self.assertIn("ALTER ROLE wallet_sandbox_keycloak WITH LOGIN NOCREATEDB NOCREATEROLE PASSWORD", sql)
            self.assertNotIn("ALTER ROLE wallet_sandbox_keycloak WITH LOGIN NOSUPERUSER", sql)
            self.assertIn("CREATE DATABASE wallet_sandbox_keycloak'", sql)
            self.assertNotIn("CREATE DATABASE wallet_sandbox_keycloak OWNER", sql)
            self.assertIn("GRANT CONNECT, CREATE, TEMPORARY ON DATABASE wallet_sandbox_keycloak", sql)
            self.assertIn("GRANT USAGE, CREATE ON SCHEMA public TO wallet_sandbox_keycloak", sql)

            args_before = (root / "args").read_text()
            result = run()
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual((root / "secret-body").read_text(), first_secrets)
            self.assertIn("už existuje", result.stdout)
            for password in passwords:
                self.assertNotIn(password, result.stdout + result.stderr)
            self.assertGreater(len((root / "args").read_text()), len(args_before))

            result = run(NAMESPACE="default")
            self.assertNotEqual(result.returncode, 0)
            self.assertIn("edw-sbx-restore", result.stderr)

            restore_root = root / "restore"
            restore_root.mkdir()
            restore_secrets = restore_root / "secrets"
            restore_secrets.mkdir()
            restore_env = env | {
                "NAMESPACE": "edw-sbx-restore",
                "MOCK_ARGS": str(restore_root / "args"),
                "MOCK_SQL": str(restore_root / "sql"),
                "MOCK_SECRETS": str(restore_secrets),
                "MOCK_SECRET_BODY": str(restore_root / "secret-body"),
            }
            result = subprocess.run(
                ["python3", str(SCRIPT)],
                env=restore_env,
                text=True,
                capture_output=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            restore_sql = (restore_root / "sql").read_text()
            self.assertIn("wallet_sandbox_restore_keycloak", restore_sql)
            self.assertNotIn("wallet_sandbox_restore_ejbca", restore_sql)
            self.assertNotIn("wallet_sandbox_keycloak", restore_sql.replace("wallet_sandbox_restore_keycloak", ""))
            combined = result.stdout + result.stderr
            self.assertNotIn(env["POSTGRES_BOOTSTRAP_PASSWORD"], combined)
            self.assertIn("edw-sbx-restore", combined)


if __name__ == "__main__":
    unittest.main()
