#!/usr/bin/env python3
"""Verify or initially render the five prompt files; no staging, task or judge execution."""
import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import subprocess
import sys

PACK = Path(__file__).resolve().parent
ROOT = PACK.parents[1]
SOURCE = '219e8f8a26298c0928a8b568b53a2bc8aa20a4e3'
OLD_PACK = '2-用例/交付合同-2026-11-05'
CASES = {
    'dabstep-payments-10': (7, 1800),
    'bird-ca-schools-15': (4, 1800),
    'exercism-py-6': (19, 2400),
    'lcb-recent-hard-4': (1, 3000),
    'tb-cargo-plan': (7, 2400),
}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def git(*args):
    env = {**os.environ, 'GIT_NO_REPLACE_OBJECTS': '1', 'GIT_NO_LAZY_FETCH': '1'}
    return subprocess.check_output(['git', '-C', str(ROOT), *args], env=env)


def tree(*roots):
    result = {}
    for row in git('ls-tree', '-rz', SOURCE, '--', *roots).split(b'\0'):
        if row:
            desc, path = row.split(b'\t', 1)
            mode, kind, oid = desc.decode('ascii').split()
            name = path.decode('utf-8')
            require(mode in {'100644', '100755'} and kind == 'blob' and name not in result,
                    f'not a unique regular Git blob: {name}')
            result[name] = oid
    return result


def read(path):
    require(path.resolve(strict=True) == path and path.is_file(), f'not a regular local file: {path}')
    return path.read_bytes()


def pinned(path, oid):
    data = git('cat-file', 'blob', oid)
    require(read(ROOT / path) == data, f'frozen source changed: {path}')
    return data


def seal(data):
    return {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}


def render(original, rules):
    title, sep, body = original.partition(b'\n\n')
    require(sep and title.startswith(b'# ') and b'\n' not in title, 'expected one title then a blank line')
    return title + sep + rules + b'\n' + body


def expected():
    require(git('rev-parse', '--verify', f'{SOURCE}^{{commit}}').decode().strip() == SOURCE,
            'missing pinned source commit')
    files = tree(*(f'2-用例/{case}' for case in CASES), OLD_PACK)
    old_manifest = f'{OLD_PACK}/currentpack.json'
    old = pinned(old_manifest, files[old_manifest])
    legacy = json.loads(old)
    require(legacy['contract_id'] == 'delivery-clarification-2026-11-05.1', 'wrong legacy contract')
    overlays = {row['case_id']: row for row in legacy['cases']}
    require(set(overlays) == {'bird-ca-schools-15', 'tb-cargo-plan'}, 'unexpected legacy overlays')
    rules = read(PACK / '作答边界.md')
    require(rules.startswith(b'## ') and rules.endswith(b'\n') and not rules.endswith(b'\n\n'),
            'shared block must end in one LF')
    generated, rows = {}, []
    for case, (count, timeout) in CASES.items():
        base = f'2-用例/{case}'
        members = {p: oid for p, oid in files.items() if p.startswith(base + '/')}
        data = {p: pinned(p, oid) for p, oid in members.items()}
        config = json.loads(data[f'{base}/case.json'])
        require(config['inputs'] == [['inputs', 'inputs']] and config['timeout_s'] == timeout,
                f'wrong historical input mapping or timeout: {case}')
        input_sources = {p.removeprefix(base + '/'): p for p in data if p.startswith(base + '/inputs/')}
        require(len(input_sources) == count, f'wrong input count: {case}')
        for dest in input_sources:
            path = PurePosixPath(dest)
            require(str(path) == dest and path.parts[0] == 'inputs'
                    and not any(part.startswith('.') or part in {'truth.json', 'spec.md', 'checker.py', 'solution', 'reference'}
                                for part in path.parts), f'invalid candidate path: {dest}')
        prompt = f'{base}/instruction.md'
        checker = f'{base}/checker.py'
        if case in overlays:
            overlay = overlays[case]
            require({r['destination']: r['source'] for r in overlay['staging']} == input_sources
                    and overlay['evaluator_source'] == checker and not overlay['external_spec_required'],
                    f'delivery whitelist/checker drift: {case}')
            prompt = f"{OLD_PACK}/{overlay['agent_instruction']}"
            data[prompt] = pinned(prompt, files[prompt])
            require(seal(data[prompt])['sha256'] == overlay['agent_instruction_sha256'], f'bad legacy prompt: {case}')
        name = case + '.md'
        generated[name] = render(data[prompt], rules)
        rows.append({
            'case_id': case, 'timeout_s': timeout,
            'base_instruction': {'source': prompt, **seal(data[prompt])},
            'agent_instruction': {'file': name, 'destination': 'TASK.md', **seal(generated[name])},
            'staging': [{'source': p, 'destination': dest, **seal(data[p])}
                        for dest, p in sorted(input_sources.items())],
            'evaluator': {'checker': checker, 'agent_visible': False,
                          'frozen_case_material': [{'source': p, **seal(data[p])} for p in sorted(members)
                                                   if p not in input_sources.values()]},
        })
    document = {'contract_id': 'independent-work-2026-11-30.1', 'source_commit': SOURCE,
                'shared_boundary': {'file': '作答边界.md', **seal(rules)},
                'legacy_delivery_manifest': {'source': old_manifest, **seal(old)}, 'cases': rows}
    generated['currentpack.json'] = (json.dumps(document, ensure_ascii=False, indent=2) + '\n').encode()
    return generated


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--generate', action='store_true', help='create generated files only if none exists')
    args = parser.parse_args()
    try:
        outputs = expected()
        if args.generate:
            require(not any(os.path.lexists(PACK / x) for x in outputs), 'refusing to overwrite generated files')
            for name, data in outputs.items():
                with (PACK / name).open('xb') as target:
                    target.write(data)
        for name, data in outputs.items():
            require(read(PACK / name) == data, f'generated file drift: {name}')
        print('OK: 5 complete prompts, 38 frozen inputs, unchanged case/checker material; no task executed')
        return 0
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as error:
        print(f'verification failed: {error}', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
