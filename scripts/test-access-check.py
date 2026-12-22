#!/usr/bin/env python3
"""Lokální testy kontroly přístupů bez clusteru a bez skutečných secretů."""
import os
from pathlib import Path
import subprocess
import unittest

SCRIPT = Path(__file__).with_name("ci-access-check.sh")
DUMMY = "dummy-secret-value-must-not-leak"


class AccessCheckTest(unittest.TestCase):
    def run_script(self, env):
        return subprocess.run(
            ["bash", str(SCRIPT)],
            env=env,
            text=True,
            capture_output=True,
        )

    def test_missing_secrets_fail_without_values(self):
        env = {k: v for k, v in os.environ.items() if k not in {
            "KUBECONFIG_CONTENT", "TARGET_SERVER_HOST", "TARGET_SERVER_USER",
            "TARGET_SERVER_SSH_KEY", "EUDIPLO_MASTER_SECRET",
            "EUDIPLO_AUTH_CLIENT_ID", "EUDIPLO_AUTH_CLIENT_SECRET",
            "POSTGRES_HOST", "POSTGRES_PORT", "POSTGRES_BOOTSTRAP_USER",
            "POSTGRES_BOOTSTRAP_PASSWORD", "MARIADB_HOST", "MARIADB_PORT",
            "MARIADB_BOOTSTRAP_USER", "MARIADB_BOOTSTRAP_PASSWORD",
            "POSTGRES_NAMESPACE", "POSTGRES_STATEFULSET", "POSTGRES_CONTAINER",
            "MARIADB_NAMESPACE", "MARIADB_STATEFULSET", "MARIADB_CONTAINER",
        }}
        env["POSTGRES_BOOTSTRAP_PASSWORD"] = DUMMY
        result = self.run_script(env)
        self.assertNotEqual(result.returncode, 0)
        combined = result.stdout + result.stderr
        self.assertIn("KUBECONFIG_CONTENT", combined)
        self.assertIn("MARIADB_BOOTSTRAP_PASSWORD", combined)
        self.assertNotIn(DUMMY, combined)

    def test_script_disables_tracing(self):
        text = SCRIPT.read_text()
        self.assertIn("set +x", text)
        self.assertNotIn("echo \"$POSTGRES_BOOTSTRAP_PASSWORD\"", text)
        self.assertNotIn("echo \"$KUBECONFIG_CONTENT\"", text)

    def test_client_failure_prints_fail_without_client_output(self):
        text = SCRIPT.read_text()
        self.assertIn("FAIL: PostgreSQL bootstrap účet se nepřihlásil v podu StatefulSetu.", text)
        self.assertIn("FAIL: MariaDB bootstrap účet se nepřihlásil v podu StatefulSetu.", text)
        self.assertIn("resolve-statefulset-pod.py", text)
        self.assertIn("kubectl -n \"$namespace\" exec -i", text)
        self.assertNotIn("postgres:16", text)
        self.assertNotIn("access-check-postgres", text)
        self.assertIn("2>/dev/null", text)
        self.assertIn("concat(rolcanlogin::int, rolcreatedb::int, rolcreaterole::int, rolsuper::int, rolreplication::int, rolbypassrls::int)", text)
        self.assertNotIn("::int||", text)
        self.assertIn("111000", text)
        self.assertIn("SELECT CURRENT_USER(); SHOW GRANTS FOR CURRENT_USER()", text)
        self.assertIn("FAIL: MariaDB bootstrap účet nemá hostitele %.", text)
        self.assertIn("MariaDB bootstrap účet má escapovaný grant wallet_sandbox_, který GRANT na sandboxové databáze nepovolí.", text)
        self.assertIn("MariaDB bootstrap účet nemá GRANT OPTION na wallet_sandbox_*.", text)
        self.assertIn('fail "FAIL: $text"', text)
        self.assertIn("WARN: %s", text)
        self.assertIn('GITHUB_EVENT_NAME:-} == pull_request', text)
        self.assertIn("wallet\\\\_sandbox\\\\_%", text)
        self.assertIn("ON `wallet_sandbox_%`.*", text)
        self.assertNotIn('CREATE.*wallet', text)
        workflow = Path(__file__).resolve().parents[1] / ".github/workflows/access-check.yaml"
        workflow_text = workflow.read_text()
        self.assertIn("pull_request:", workflow_text)
        self.assertIn("branches: [main]", workflow_text)
        self.assertIn("workflow_dispatch:", workflow_text)


if __name__ == "__main__":
    unittest.main()
