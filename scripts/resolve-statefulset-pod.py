#!/usr/bin/env python3
"""Vypíše Ready pod pojmenovaného StatefulSetu. Čte jen metadata, tajné hodnoty ne."""
import argparse
import json
import subprocess
import sys


def kubectl_json(base, args):
    response = subprocess.run(
        base + args + ['-o', 'json'],
        capture_output=True, text=True,
    )
    if response.returncode:
        raise ValueError('Čtení metadat StatefulSetu nebo podu selhalo.')
    try:
        return json.loads(response.stdout)
    except json.JSONDecodeError as exc:
        raise ValueError('Metadata StatefulSetu nebo podu nejsou platný JSON.') from exc


def selector_query(match_labels):
    if not match_labels:
        raise ValueError('StatefulSet nemá selector.')
    return ','.join(f'{key}={value}' for key, value in sorted(match_labels.items()))


def owned_by(pod, statefulset):
    for owner in pod.get('metadata', {}).get('ownerReferences') or []:
        if owner.get('kind') == 'StatefulSet' and owner.get('name') == statefulset:
            return True
    return False


def is_ready(pod):
    if pod.get('metadata', {}).get('deletionTimestamp'):
        return False
    if pod.get('status', {}).get('phase') != 'Running':
        return False
    for condition in pod.get('status', {}).get('conditions') or []:
        if condition.get('type') == 'Ready' and condition.get('status') == 'True':
            return True
    return False


def choose_pod(statefulset, pods):
    ready = [pod['metadata']['name'] for pod in pods if is_ready(pod)]
    if not ready:
        raise ValueError('StatefulSet nemá Ready pod.')
    if len(ready) == 1:
        return ready[0]
    primary = f'{statefulset}-0'
    if primary in ready:
        return primary
    raise ValueError('StatefulSet má více Ready podů a primární pod není Ready.')


def resolve(args):
    base = ['kubectl']
    if args.kubeconfig:
        base += ['--kubeconfig', args.kubeconfig]
    if args.context:
        base += ['--context', args.context]
    sts = kubectl_json(base, ['-n', args.namespace, 'get', 'statefulset', args.statefulset])
    match_labels = (sts.get('spec') or {}).get('selector', {}).get('matchLabels') or {}
    listed = kubectl_json(
        base,
        ['-n', args.namespace, 'get', 'pods', '-l', selector_query(match_labels)],
    )
    pods = [pod for pod in listed.get('items') or [] if owned_by(pod, args.statefulset)]
    print(choose_pod(args.statefulset, pods))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--namespace', required=True)
    parser.add_argument('--statefulset', required=True)
    parser.add_argument('--kubeconfig')
    parser.add_argument('--context')
    args = parser.parse_args()
    try:
        resolve(args)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
