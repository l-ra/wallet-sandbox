#!/usr/bin/env python3
"""Lokální testy instalace veřejného klíče, bez cílového serveru a bez skutečných klíčů."""
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).with_name('install-target-authorized-key.py')


class AuthorizedKeyTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.key = self.root / 'id_ed25519'
        subprocess.run(['ssh-keygen', '-t', 'ed25519', '-N', '', '-f', str(self.key), '-q'],
                       check=True)
        self.private = self.key.read_text()
        self.public = subprocess.run(['ssh-keygen', '-y', '-f', str(self.key)],
                                     check=True, capture_output=True, text=True).stdout.strip()

    def run_script(self, args, env):
        merged = {k: v for k, v in os.environ.items() if not k.startswith('TARGET_SERVER_')}
        merged.update(env)
        return subprocess.run(['python3', str(SCRIPT), *args], env=merged,
                              text=True, capture_output=True)

    def test_print_public_key_hides_private_key(self):
        result = self.run_script(['--print-public-key'], {
            'TARGET_SERVER_HOST': 'target.example',
            'TARGET_SERVER_USER': 'sandbox',
            'TARGET_SERVER_SSH_KEY': self.private,
        })
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), self.public)
        self.assertNotIn('PRIVATE KEY', result.stdout + result.stderr)
        self.assertNotIn(self.private.strip(), result.stdout + result.stderr)

    def test_install_sends_only_public_key(self):
        bindir = self.root / 'bin'
        bindir.mkdir()
        log = self.root / 'ssh.log'
        ssh = bindir / 'ssh'
        ssh.write_text('#!/bin/sh\ncat > "$SSH_LOG"\nprintf "%s\\n" "$@" >> "$SSH_LOG"\n')
        ssh.chmod(0o755)
        env_path = self.root / 'extra.env'
        import shlex
        env_path.write_text(
            'TARGET_SERVER_HOST=target.example\n'
            'TARGET_SERVER_USER=sandbox\n'
            f'TARGET_SERVER_SSH_KEY={shlex.quote(self.private)}\n')
        env_path.chmod(0o600)
        result = self.run_script(['--extra-env', str(env_path)], {
            'PATH': f'{bindir}:{os.environ["PATH"]}',
            'SSH_LOG': str(log),
        })
        self.assertEqual(result.returncode, 0, result.stderr)
        recorded = log.read_text()
        self.assertIn(self.public, recorded)
        self.assertIn('authorized_keys', recorded)
        self.assertNotIn('PRIVATE KEY', recorded)
        self.assertNotIn(self.private.strip(), result.stdout + result.stderr + recorded)

    def test_failed_ssh_prints_public_key_only(self):
        bindir = self.root / 'bin'
        bindir.mkdir()
        ssh = bindir / 'ssh'
        ssh.write_text('#!/bin/sh\nexit 255\n')
        ssh.chmod(0o755)
        result = self.run_script([], {
            'PATH': f'{bindir}:{os.environ["PATH"]}',
            'TARGET_SERVER_HOST': 'target.example',
            'TARGET_SERVER_USER': 'sandbox',
            'TARGET_SERVER_SSH_KEY': self.private,
        })
        self.assertNotEqual(result.returncode, 0)
        combined = result.stdout + result.stderr
        self.assertIn(self.public, result.stdout)
        self.assertNotIn('PRIVATE KEY', combined)
        self.assertNotIn(self.private.strip(), combined)

    def test_rejects_open_extra_env(self):
        env_path = self.root / 'extra.env'
        env_path.write_text('TARGET_SERVER_HOST=target.example\n')
        env_path.chmod(0o644)
        result = self.run_script(['--extra-env', str(env_path), '--print-public-key'], {})
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('PRIVATE KEY', result.stdout + result.stderr)


if __name__ == '__main__':
    unittest.main()
