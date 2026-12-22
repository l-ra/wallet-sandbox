#!/usr/bin/env python3
"""Lokální testy přípravy a předání secrets i variables, bez clusteru a GitHubu."""
import argparse
import contextlib
import importlib.util
import io
import json
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

spec = importlib.util.spec_from_file_location('local_gh', Path(__file__).with_name('local-gh-secrets.py'))
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class SecretsTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.env = self.root / 'all.env'
        self.config = self.root / 'bootstrap-config.json'
        self.config_values = {key: 'config-value' for key in module.CONFIG_KEYS}
        self.config.write_text(json.dumps(self.config_values))
        self.config.chmod(0o600)
        self.values = {key: 'test-value' for key in module.CORE}
        self.values['KUBECONFIG'] = 'apiVersion: v1\n# test\nvalue: "quoted"\n'

    def write_env(self, path, values):
        module.private_write(path, values)

    def test_roundtrip_and_permissions(self):
        self.values['TARGET_SERVER_SSH_KEY'] = "line 1\nline '2'\n"
        self.write_env(self.env, self.values)
        self.assertEqual(module.load(self.env), self.values)
        self.assertEqual(self.env.stat().st_mode & 0o777, 0o600)
        with self.assertRaises(FileExistsError):
            self.write_env(self.env, self.values)
        self.env.chmod(0o644)
        with self.assertRaises(ValueError):
            module.load(self.env)

    def test_symlink_and_checkout(self):
        self.env.symlink_to(self.root / 'missing')
        with self.assertRaises(OSError):
            self.write_env(self.env, self.values)
        with self.assertRaises(OSError):
            module.load(self.env)
        with self.assertRaises(ValueError):
            self.write_env(Path(__file__).with_name('forbidden.env'), self.values)

    def test_prepare_preserves_passwords_and_flattens_context(self):
        bootstrap = dict(self.values, KUBECONFIG='/private/config', BOOTSTRAP_CONTEXT='selected')
        source = self.root / 'bootstrap.env'
        self.write_env(source, bootstrap)
        args = argparse.Namespace(bootstrap=source, extra_env=None, env=self.env)
        with patch.object(module.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0, 'flat\n', '')) as run:
            with contextlib.redirect_stdout(io.StringIO()):
                module.prepare(args)
        command = run.call_args.args[0]
        self.assertEqual(command, ['kubectl', '--kubeconfig', '/private/config', '--context',
                                   'selected', 'config', 'view', '--raw', '--flatten', '--minify'])
        expected = dict(self.values, KUBECONFIG='flat\n')
        self.assertEqual(module.load(self.env), expected)
        self.assertEqual(module.load(source), bootstrap)

    def test_prepare_rejects_admin_extra_and_failed_kubectl(self):
        source = self.root / 'bootstrap.env'
        self.write_env(source, dict(self.values, BOOTSTRAP_CONTEXT='selected'))
        extra = self.root / 'extra.env'
        self.write_env(extra, {'POSTGRES_ADMIN_PASSWORD': 'forbidden'})
        args = argparse.Namespace(bootstrap=source, extra_env=extra, env=self.env)
        for status in (0, 1):
            with patch.object(module.subprocess, 'run', return_value=subprocess.CompletedProcess([], status, 'config', 'secret-error')):
                with self.assertRaises(ValueError):
                    module.prepare(args)
            self.assertFalse(self.env.exists())

    def test_main_suppresses_secret_errors(self):
        source = self.root / 'bootstrap.env'
        self.write_env(source, dict(self.values, BOOTSTRAP_CONTEXT='selected'))
        stderr = io.StringIO()
        with patch('sys.argv', ['tool', 'prepare', '--bootstrap', str(source), '--env', str(self.env)]):
            with patch.object(module.subprocess, 'run', side_effect=OSError('secret-error')):
                with contextlib.redirect_stderr(stderr):
                    self.assertEqual(module.main(), 1)
        self.assertNotIn('secret-error', stderr.getvalue())
        self.assertFalse(self.env.exists())

    def test_upload_stdin_and_dry_run(self):
        self.write_env(self.env, self.values)
        args = argparse.Namespace(env=self.env, config=self.config, repo='owner/repo', dry_run=True)
        output = io.StringIO()
        with patch.object(module.subprocess, 'run') as run, contextlib.redirect_stdout(output):
            module.upload(args)
            run.assert_not_called()
        self.assertNotIn('test-value', output.getvalue())
        self.assertNotIn('config-value', output.getvalue())
        for key in self.values.keys() | module.VARIABLES:
            self.assertIn(key, output.getvalue())
        args.dry_run = False
        with patch.object(module.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0)) as run:
            with contextlib.redirect_stdout(io.StringIO()):
                module.upload(args)
        self.assertEqual(run.call_count, len(self.values) + len(module.VARIABLES))
        expected = dict(self.values, **{key: self.config_values[key] for key in module.VARIABLES})
        for call in run.call_args_list:
            command = call.args[0]
            kind = 'secret' if command[3] in self.values else 'variable'
            self.assertEqual(command[:3], ['gh', kind, 'set'])
            self.assertEqual(command[4:], ['--repo', 'owner/repo'])
            self.assertEqual(call.kwargs['input'], expected[command[3]])
            self.assertTrue(call.kwargs['capture_output'])
        self.assertEqual(module.load(self.env), self.values)
        self.assertEqual(json.loads(self.config.read_text()), self.config_values)

    def test_reject_admin_missing_duplicate_and_failure(self):
        args = argparse.Namespace(env=self.env, config=self.config, repo='owner/repo', dry_run=False)
        for values in (dict(self.values, POSTGRES_ADMIN_PASSWORD='forbidden'), {'KUBECONFIG': 'only'}):
            if self.env.exists():
                self.env.unlink()
            self.write_env(self.env, values)
            with patch.object(module.subprocess, 'run') as run:
                with self.assertRaises(ValueError):
                    module.upload(args)
                run.assert_not_called()
        self.env.write_text('KEY=one\nKEY=two\n')
        with self.assertRaises(ValueError):
            module.load(self.env)
        self.env.unlink()
        self.write_env(self.env, self.values)
        with patch.object(module.subprocess, 'run', return_value=subprocess.CompletedProcess([], 1)) as run:
            with self.assertRaises(ValueError):
                module.upload(args)
            self.assertEqual(run.call_count, 1)

    def test_invalid_config_blocks_all_writes(self):
        self.write_env(self.env, self.values)
        args = argparse.Namespace(env=self.env, config=self.config, repo='owner/repo', dry_run=False)
        invalid = [
            '{}', '[]', 'invalid-json',
            json.dumps(dict(self.config_values, POSTGRES_POD='old-pod')),
            json.dumps({key: value for key, value in self.config_values.items()
                        if key != 'POSTGRES_STATEFULSET'}),
            json.dumps(dict(self.config_values, MARIADB_ACCOUNT_HOST='')),
            json.dumps(dict(self.config_values, POSTGRES_CONTAINER=123)),
            json.dumps(dict(self.config_values, POSTGRES_CONTAINER='bad\nvalue')),
            json.dumps(self.config_values)[:-1] + ', "POSTGRES_CONTAINER": "duplicate"}',
        ]
        for content in invalid:
            with self.subTest(content=content):
                self.config.write_text(content)
                with patch.object(module.subprocess, 'run') as run:
                    with self.assertRaises(ValueError):
                        module.upload(args)
                    run.assert_not_called()
        self.config.write_text(json.dumps(self.config_values))
        self.config.chmod(0o644)
        with patch.object(module.subprocess, 'run') as run:
            with self.assertRaises(ValueError):
                module.upload(args)
            run.assert_not_called()
        self.config.unlink()
        with patch.object(module.subprocess, 'run') as run:
            with self.assertRaises(OSError):
                module.upload(args)
            run.assert_not_called()
        target = self.root / 'target.json'
        target.write_text(json.dumps(self.config_values))
        target.chmod(0o600)
        self.config.symlink_to(target)
        with patch.object(module.subprocess, 'run') as run:
            with self.assertRaises(OSError):
                module.upload(args)
            run.assert_not_called()

    def test_partial_variable_failure_and_repeat(self):
        self.write_env(self.env, self.values)
        args = argparse.Namespace(env=self.env, config=self.config, repo='owner/repo', dry_run=False)
        completed = subprocess.CompletedProcess([], 0)
        failure = subprocess.CompletedProcess([], 1, 'secret-output', 'secret-error')
        output = io.StringIO()
        with patch.object(module.subprocess, 'run',
                          side_effect=[completed] * (len(self.values) + 2) + [failure]) as run:
            with contextlib.redirect_stdout(output), self.assertRaises(ValueError):
                module.upload(args)
            self.assertEqual(run.call_count, len(self.values) + 3)
        self.assertNotIn('secret-output', output.getvalue())
        self.assertNotIn('secret-error', output.getvalue())
        with patch.object(module.subprocess, 'run', return_value=completed) as run:
            with contextlib.redirect_stdout(io.StringIO()):
                module.upload(args)
            self.assertEqual(run.call_count, len(self.values) + len(module.VARIABLES))
        self.assertEqual(module.load(self.env), self.values)
        self.assertEqual(json.loads(self.config.read_text()), self.config_values)

    def test_upload_cli_defaults_and_override(self):
        for options, config in (([], module.DEFAULT_DIR / 'bootstrap-config.json'),
                                (['--config', str(self.config)], self.config)):
            with patch('sys.argv', ['tool', 'upload', '--repo', 'owner/repo', *options]):
                with patch.object(module, 'upload') as upload:
                    self.assertEqual(module.main(), 0)
                    self.assertEqual(upload.call_args.args[0].config, config)


if __name__ == '__main__':
    unittest.main()
