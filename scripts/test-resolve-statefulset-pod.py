#!/usr/bin/env python3
"""Testy výběru podu StatefulSetu s náhradou kubectl, bez clusteru."""
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).with_name('resolve-statefulset-pod.py')


def pod(name, ready=True, owner='db'):
    return {
        'metadata': {
            'name': name,
            'ownerReferences': [{'kind': 'StatefulSet', 'name': owner}],
        },
        'status': {
            'phase': 'Running' if ready else 'Pending',
            'conditions': [{'type': 'Ready', 'status': 'True' if ready else 'False'}],
        },
    }


class ResolveStatefulSetPodTest(unittest.TestCase):
    def run_resolve(self, pods, statefulset='db'):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            mock = root / 'kubectl'
            mock.write_text(
                '#!/bin/sh\n'
                'printf "%s\\n" "$*" >> "$MOCK_ARGS"\n'
                'case " $* " in\n'
                '  *" get statefulset "*) printf "%s\\n" "$MOCK_STS" ;;\n'
                '  *" get pods "*) printf "%s\\n" "$MOCK_PODS" ;;\n'
                '  *) exit 1 ;;\n'
                'esac\n'
            )
            mock.chmod(0o700)
            env = dict(
                os.environ,
                PATH=f'{root}:' + os.environ['PATH'],
                MOCK_ARGS=str(root / 'args'),
                MOCK_STS=json.dumps({
                    'metadata': {'name': statefulset},
                    'spec': {'selector': {'matchLabels': {'app': statefulset}}},
                }),
                MOCK_PODS=json.dumps({'items': pods}),
            )
            result = subprocess.run(
                ['python3', str(SCRIPT), '--namespace', 'dbns', '--statefulset', statefulset],
                env=env, text=True, capture_output=True,
            )
            args = (root / 'args').read_text() if (root / 'args').exists() else ''
            return result, args

    def test_single_ready_pod(self):
        result, args = self.run_resolve([pod('db-0')])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), 'db-0')
        self.assertIn('get statefulset db', args)
        self.assertNotIn('secret', args)

    def test_prefers_ordinal_zero_when_several_ready(self):
        result, _ = self.run_resolve([pod('db-1'), pod('db-0')])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), 'db-0')

    def test_ignores_foreign_and_unready_pods(self):
        result, _ = self.run_resolve([
            pod('other-0', owner='other'),
            pod('db-1', ready=False),
            pod('db-0'),
        ])
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), 'db-0')

    def test_no_ready_pod_fails(self):
        result, _ = self.run_resolve([pod('db-0', ready=False)])
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, '')
        self.assertIn('Ready', result.stderr)


if __name__ == '__main__':
    unittest.main()
