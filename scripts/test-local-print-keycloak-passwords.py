#!/usr/bin/env python3
"""Lokální testy výpisu hesel Keycloak s náhradou kubectl, bez clusteru."""
import base64
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).with_name("local-print-keycloak-passwords.py")
DUMMY_ADMIN_USER = "dummy-admin-user"
DUMMY_ADMIN_PASSWORD = "dummy-admin-password-must-not-leak"
DUMMY_OPERATOR_PASSWORD = "dummy-operator-password-must-not-leak"
DUMMY_TESTER_PASSWORD = "dummy-tester-password-must-not-leak"
DUMMY_ISSUER_USER = "dummy-issuer-user"
DUMMY_ISSUER_PASSWORD = "dummy-issuer-password-must-not-leak"
DUMMY_OTHER_SECRET = "dummy-keystore-password-must-not-leak"


def secret_json(values: dict[str, str]) -> str:
    data = {
        key: base64.b64encode(value.encode()).decode()
        for key, value in values.items()
    }
    return json.dumps({"data": data})


class PrintKeycloakPasswordsTest(unittest.TestCase):
    def run_with_mock(self, secrets: dict[str, dict[str, str]], extra_env=None, args=None, path=None):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            mock = root / "kubectl"
            mock.write_text(
                """#!/bin/sh
printf '%s\\n' "$*" >> "$MOCK_ARGS"
name=""
prev=""
for arg in "$@"; do
  if [ "$prev" = "secret" ]; then name=$arg; fi
  prev=$arg
done
if [ -n "$name" ] && [ -f "$MOCK_SECRETS/$name" ]; then
  cat "$MOCK_SECRETS/$name"
  exit 0
fi
printf 'Error from server (NotFound): secrets "%s" not found\\n' "$name" >&2
exit 1
"""
            )
            mock.chmod(0o700)
            secrets_dir = root / "secrets"
            secrets_dir.mkdir()
            for name, values in secrets.items():
                (secrets_dir / name).write_text(secret_json(values))
            env = dict(os.environ)
            env["PATH"] = f"{root}:" + os.environ["PATH"] if path is None else path
            env["MOCK_ARGS"] = str(root / "args")
            env["MOCK_SECRETS"] = str(secrets_dir)
            env.pop("NAMESPACE", None)
            if extra_env:
                env.update(extra_env)
            result = subprocess.run(
                ["python3", str(SCRIPT), *(args or [])],
                env=env,
                text=True,
                capture_output=True,
            )
            recorded = (root / "args").read_text() if (root / "args").exists() else ""
            written = sorted(p.name for p in root.iterdir())
            return result, recorded, written

    def complete_secrets(self, include_issuer=True, issuer_keys=True):
        secrets = {
            "keycloak-admin": {
                "username": DUMMY_ADMIN_USER,
                "password": DUMMY_ADMIN_PASSWORD,
            },
            "sandbox-persons": {
                "sandbox-operator-password": DUMMY_OPERATOR_PASSWORD,
                "sandbox-tester-password": DUMMY_TESTER_PASSWORD,
            },
        }
        if include_issuer:
            issuer = {"ISSUER_KEYSTORE_PASSWORD": DUMMY_OTHER_SECRET}
            if issuer_keys:
                issuer["ISSUER_KEYCLOAK_USERNAME"] = DUMMY_ISSUER_USER
                issuer["ISSUER_KEYCLOAK_PASSWORD"] = DUMMY_ISSUER_PASSWORD
            secrets["pid-issuer-env"] = issuer
        return secrets

    def test_prints_required_accounts_and_optional_issuer_copy(self):
        result, recorded, written = self.run_with_mock(self.complete_secrets())
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("VAROVÁNÍ", result.stdout)
        self.assertIn("tajné", result.stdout)
        self.assertIn(f"username: {DUMMY_ADMIN_USER}", result.stdout)
        self.assertIn(f"password: {DUMMY_ADMIN_PASSWORD}", result.stdout)
        self.assertIn(f"sandbox-operator: {DUMMY_OPERATOR_PASSWORD}", result.stdout)
        self.assertIn(f"sandbox-tester: {DUMMY_TESTER_PASSWORD}", result.stdout)
        self.assertIn(f"ISSUER_KEYCLOAK_USERNAME: {DUMMY_ISSUER_USER}", result.stdout)
        self.assertIn(f"ISSUER_KEYCLOAK_PASSWORD: {DUMMY_ISSUER_PASSWORD}", result.stdout)
        self.assertNotIn(DUMMY_OTHER_SECRET, result.stdout + result.stderr)
        self.assertIn("-n edw-sbx get secret keycloak-admin", recorded)
        self.assertIn("-n edw-sbx get secret sandbox-persons", recorded)
        self.assertIn("-n edw-sbx get secret pid-issuer-env", recorded)
        self.assertEqual(written, ["args", "kubectl", "secrets"])

    def test_skips_issuer_copy_when_keys_are_missing(self):
        result, _, _ = self.run_with_mock(self.complete_secrets(issuer_keys=False))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn(f"sandbox-operator: {DUMMY_OPERATOR_PASSWORD}", result.stdout)
        self.assertNotIn("ISSUER_KEYCLOAK_USERNAME", result.stdout)
        self.assertNotIn("ISSUER_KEYCLOAK_PASSWORD", result.stdout)
        self.assertNotIn(DUMMY_OTHER_SECRET, result.stdout + result.stderr)

    def test_skips_issuer_copy_when_secret_is_missing(self):
        result, _, _ = self.run_with_mock(self.complete_secrets(include_issuer=False))
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn("pid-issuer-env", result.stdout)
        self.assertNotIn(DUMMY_ISSUER_PASSWORD, result.stdout)

    def test_missing_admin_secret_fails_without_values(self):
        secrets = self.complete_secrets()
        del secrets["keycloak-admin"]
        result, _, _ = self.run_with_mock(secrets)
        self.assertNotEqual(result.returncode, 0)
        combined = result.stdout + result.stderr
        self.assertIn("keycloak-admin", combined)
        self.assertNotIn(DUMMY_ADMIN_PASSWORD, combined)
        self.assertNotIn(DUMMY_OPERATOR_PASSWORD, combined)

    def test_missing_persons_secret_fails_without_values(self):
        secrets = self.complete_secrets()
        del secrets["sandbox-persons"]
        result, _, _ = self.run_with_mock(secrets)
        self.assertNotEqual(result.returncode, 0)
        combined = result.stdout + result.stderr
        self.assertIn("sandbox-persons", combined)
        self.assertNotIn(DUMMY_ADMIN_PASSWORD, combined)
        self.assertNotIn(DUMMY_OPERATOR_PASSWORD, combined)

    def test_missing_person_key_fails_without_values(self):
        secrets = self.complete_secrets()
        del secrets["sandbox-persons"]["sandbox-tester-password"]
        result, _, _ = self.run_with_mock(secrets)
        self.assertNotEqual(result.returncode, 0)
        combined = result.stdout + result.stderr
        self.assertIn("sandbox-tester-password", combined)
        self.assertNotIn(DUMMY_OPERATOR_PASSWORD, combined)
        self.assertNotIn(DUMMY_ADMIN_PASSWORD, combined)

    def test_missing_kubectl_fails_clearly(self):
        python3 = shutil.which("python3")
        self.assertIsNotNone(python3)
        with tempfile.TemporaryDirectory() as bindir:
            os.symlink(python3, Path(bindir) / "python3")
            result, _, _ = self.run_with_mock(self.complete_secrets(), path=bindir)
        self.assertNotEqual(result.returncode, 0)
        combined = result.stdout + result.stderr
        self.assertIn("kubectl", combined)
        self.assertNotIn(DUMMY_ADMIN_PASSWORD, combined)

    def test_namespace_override(self):
        result, recorded, _ = self.run_with_mock(
            self.complete_secrets(),
            extra_env={"NAMESPACE": "edw-sbx-restore"},
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("-n edw-sbx-restore get secret keycloak-admin", recorded)

    def test_script_does_not_write_passwords_or_hardcode_kubeconfig(self):
        text = SCRIPT.read_text()
        self.assertIn("$HOME/.kube/config", text)
        self.assertNotIn("/etc/kubernetes", text)
        self.assertNotIn("/var/", text)
        self.assertNotIn("open(", text)
        self.assertNotIn("Path(", text)
        self.assertIn("Výstup je tajný", text)


if __name__ == "__main__":
    unittest.main()
