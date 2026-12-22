#!/usr/bin/env python3
"""Testy nastavení GitHub variables s náhradou gh, bez GitHubu."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).with_name('gh-variable-set.sh')
SETUP = Path(__file__).with_name('gh-secrets-setup.sh')
DUMMY = 'dummy-variable-value-must-not-leak'


class VariableSetTest(unittest.TestCase):
    def test_sets_from_environment_without_printing_value(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            mock = root / 'gh'
            mock.write_text(
                '#!/bin/sh\n'
                'printf "%s\\n" "$*" >> "$MOCK_ARGS"\n'
                'if [ "$1" = variable ] && [ "$2" = set ]; then\n'
                '  cat > "$MOCK_VALUE"\n'
                '  exit 0\n'
                'fi\n'
                'exit 1\n'
            )
            mock.chmod(0o700)
            env = dict(
                os.environ,
                PATH=f'{root}:' + os.environ['PATH'],
                GH_REPO='l-ra/wallet-sandbox',
                POSTGRES_STATEFULSET=DUMMY,
                MOCK_ARGS=str(root / 'args'),
                MOCK_VALUE=str(root / 'value'),
            )
            result = subprocess.run(
                ['bash', str(SCRIPT), 'POSTGRES_STATEFULSET'],
                env=env, text=True, capture_output=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            combined = result.stdout + result.stderr
            self.assertNotIn(DUMMY, combined)
            self.assertNotIn(DUMMY, (root / 'args').read_text())
            self.assertEqual((root / 'value').read_text(), DUMMY)
            self.assertIn('variable set POSTGRES_STATEFULSET --repo l-ra/wallet-sandbox',
                          (root / 'args').read_text())

    def test_setup_lists_statefulset_variables(self):
        text = SETUP.read_text()
        for name in (
            'POSTGRES_NAMESPACE', 'POSTGRES_STATEFULSET', 'POSTGRES_CONTAINER',
            'MARIADB_NAMESPACE', 'MARIADB_STATEFULSET', 'MARIADB_CONTAINER',
        ):
            self.assertIn(name, text)
        self.assertIn('gh-variable-set.sh', text)


if __name__ == '__main__':
    unittest.main()
