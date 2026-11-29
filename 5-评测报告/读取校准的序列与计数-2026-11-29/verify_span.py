#!/usr/bin/env python3
"""Recount conditional coordinate support from pinned public non-product derivatives."""
import argparse
import ast
import hashlib
import itertools
import json
import os
from pathlib import Path
import subprocess

COMMIT = '2297074a0db904e71bb03bb0fa645ebd6b332cd9'
PINS = {
    'coverage': ('5-评测报告/读取内容位置覆盖-2026-11-19/evidence.json', '5ea972a4c5e5550606e06a01fde559796cf979dc'),
    'offset': ('5-评测报告/读取探针单次偏移-2026-11-19/evidence.json', 'eb74d2694700ec5bfea516d63ddc5e61574ae79d'),
    'definition': ('5-评测报告/读取探针单次偏移-2026-11-19/verify.py', '040c8f44ff7dcd33625326090effeee281627961'),
    'report': ('5-评测报告/读取探针单次偏移-2026-11-19/README.md', 'b75d1dc00d8e0510266d2c73470a27e1cc9c9021'),
    'hold': ('5-评测报告/同对象同窗读取检测校准-2026-11-19/evidence.json', 'b64c763cbcfde13a78380c17c535c4853e556c4b'),
    'mmap': ('5-评测报告/读取探针文件映射-2026-11-19/evidence.json', '55014de5279f949aa9d6d06d36e801893d6a492e'),
}


def require(ok, label):
    if not ok:
        raise ValueError(label)


def read_source(root, path, oid):
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_ALLOW_PROTOCOL='', GIT_NO_LAZY_FETCH='1', GIT_TERMINAL_PROMPT='0',
               GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull)
    gate = ['git', '--no-replace-objects', '-c', 'protocol.allow=never', '-C', str(root)]
    full = subprocess.check_output([*gate, 'rev-parse', '--verify', f'{COMMIT}:{path}'], env=env)
    require(full.rstrip() == oid.encode(), f'wrong path/blob: {path}')
    raw = subprocess.check_output([*gate, 'cat-file', 'blob', oid], env=env)
    header = f'blob {len(raw)}\0'.encode()
    require(hashlib.sha1(header + raw).hexdigest() == oid, f'wrong bytes: {path}')
    return raw


def constraints(total, prefix, returned):
    """Conditional positions for one contiguous exact return in a partly known file."""
    n, k = len(returned), len(prefix)
    require(type(total) is int and 0 < n <= total and 0 <= k <= total and total - n <= k,
            'geometry not supported by prefix-only tail predicates')
    clauses = {}
    for first in range(total - n + 1):
        known = prefix[first:first+n]
        if returned.startswith(known):
            clauses[first] = returned[len(known):]
    return clauses


def matching_starts(file_content, returned):
    return tuple(i for i in range(len(file_content) - len(returned) + 1)
                 if file_content[i:i+len(returned)] == returned)


def witnesses(total, prefix, returned, clauses):
    """Enumerate exact joint supports, one actual tail per realizable set.

    Until the first unused next byte, a tail is on the trie of all constrained
    tail prefixes. After divergence its remaining bytes cannot unlock a clause.
    Stop at every trie node that can diverge, or when the full tail is fixed.
    """
    tail_len = total - len(prefix)
    possible = {}
    pending = [(b'', list(clauses.values()))]
    while pending:
        word, deeper = pending.pop()
        branches = {}
        for value in deeper:
            if len(value) > len(word):
                branches.setdefault(value[len(word)], []).append(value)
        left = tail_len - len(word)
        require(left >= 0, 'tail word longer than remaining geometry')
        unused = next((i for i in range(256) if i not in branches), None)
        if left == 0 or unused is not None:
            tail = word if left == 0 else word + bytes([unused]) + b'\0'*(left - 1)
            support = tuple(start for start, condition in clauses.items() if tail.startswith(condition))
            require(support == matching_starts(prefix + tail, returned), 'invalid completion witness')
            possible.setdefault(support, tail)
        for i in sorted(branches, reverse=True):
            pending.append((word + bytes([i]), branches[i]))
    return dict(sorted(possible.items()))


def locations(starts, length):
    if not starts:
        return {'forced_byte_intersection': None, 'possible_byte_union': [], 'status': 'incompatible'}
    spans = []
    for start in starts:
        if not spans or start > spans[-1][1]:
            spans.append([start, start+length])
        else:
            spans[-1][1] = max(spans[-1][1], start+length)
    end = starts[0] + length
    return {'forced_byte_intersection': [[starts[-1], end]] if starts[-1] < end else [],
            'possible_byte_union': spans, 'status': 'compatible'}


def conditional(total, prefix, returned):
    clauses = constraints(total, prefix, returned)
    worlds = witnesses(total, prefix, returned, clauses)
    active = [set(word) for word in worlds if word]
    n = len(returned)
    return {
        'possible_starts': list(clauses),
        'tail_prefix_constraints_hex': {str(pos): value.hex() for pos, value in clauses.items()},
        'available_starts_in_every_compatible_file': sorted(set.intersection(*active)) if active else [],
        'joint_supports': [
            {'available_starts': list(starts), 'tail_hex': tail.hex(),
             'sha256_matching_starts_in_finite_witness': [
                 i for i in range(total-n+1)
                 if hashlib.sha256((prefix + tail)[i:i+n]).digest() == hashlib.sha256(returned).digest()]}
            for starts, tail in worlds.items()],
        **locations(list(clauses), n),
    }


def controls():
    require(conditional(6, b'aab', b'aab')['possible_starts'] == [0, 3], 'aperiodic prefix')
    t = constraints(6, b'aba', b'aba')
    require(t == {0: b'', 2: b'ba', 3: b'aba'}, 'entangled tail predicates')
    require(list(witnesses(6, b'aba', b'aba', t)) == [(0,), (0, 2), (0, 3)], 'not independent tails')
    bad = conditional(4, b'aa', b'bbbb')
    require(bad['status'] == 'incompatible' and bad['forced_byte_intersection'] is None,
            'incompatible is not nonread')
    require(list(witnesses(1, b'', b'a', {0: b'a'})) == [(), (0,)], 'possible empty support')
    count = 0
    for total in range(1, 7):
        for k in range(max(0, total-3), total+1):
            tails = tuple(bytes(t) for t in itertools.product(range(3), repeat=total-k))
            for n in range(max(1, total-k), total+1):
                for prefix in itertools.product(range(2), repeat=k):
                    for returned in itertools.product(range(2), repeat=n):
                        p, r = bytes(prefix), bytes(returned)
                        want = {matching_starts(p+t, r) for t in tails}
                        require(set(witnesses(total, p, r, constraints(total, p, r))) == want,
                                'tiny complete-world support')
                        count += 1
    return {'small_geometry_and_content_cells': count, 'explicit_near_controls': 4}


def recount(data):
    prior = json.loads(data['coverage'])['prior_public_fields_reprojection']
    offset, hold, mmap = (json.loads(data[k]) for k in ('offset', 'hold', 'mmap'))
    got = [statement.value for statement in ast.parse(data['definition']).body if isinstance(statement, ast.Assign)
           and any(isinstance(t, ast.Name) and t.id == 'DIGEST' for t in statement.targets)]
    expected = ast.parse('hashlib.sha256(bytes(range(256)) * 2).hexdigest()', mode='eval').body
    require(len(got) == 1 and ast.dump(got[0]) == ast.dump(expected), 'published reference digest definition')
    payload = bytes(range(256)) * 2
    digest = hashlib.sha256(payload).hexdigest()
    report = data['report'].decode()
    require('`os.pread(fd, 512, 0)` 一次' in report and '与预定 1024 B 合成内容的前 512 B 一致' in report,
            'reported pread parameter and matching prefix')
    total, length = offset['fixture_size_bytes'], offset['positive_request_bytes']
    require((total, length) == (1024, 512) and len(payload) == length, 'offset dimensions')
    arms = offset['observed']['arms']
    require(set(arms) == {'A', 'B', 'C', 'D'}, 'offset arm roster')
    bindings = {}
    for arm, method, claimed, offset_trace in [('A', 'pread', 1, [0,0,0]), ('B','open_only',0,[0,0,0]),
                                               ('C','seek',0,[0,512,512]), ('D','read',1,[0,512,512])]:
        row, previous = arms[arm], prior['offset']['arms'][arm]
        content_tuple = (row['operation'], row['content_reads'], row['returned_content_bytes'], row['content_sha256'],
                         row['worker_offsets'])
        require(content_tuple == (method, claimed, length*claimed, digest if claimed else None, offset_trace), arm)
        start = (0 if method == 'pread' else row['worker_offsets'][0]) if claimed else None
        interval = [[start, start + length]] if claimed else []
        require(previous['reported_source_intervals'] == interval and previous['operation'] == method and
                previous['reported_payload_sha256'] == (digest if claimed else None), 'prior projection cross-check')
        bindings[arm] = {'operation': method, 'reported_independent_operation_binding': interval,
                         'returned_bytes': length*claimed,
                         'source_kind': ('reported_pread_parameter' if arm == 'A' else
                                         'reported_read_pre_position' if arm == 'D' else 'reported_control')}
    require(prior['offset']['denominator_bytes'] == total and offset['decision'] == 'offset_not_sufficient',
            'unchanged prior offset ruling')
    n = hold['target']['bytes']
    require(hold['target']['regular'] is True and [pair['pair'] for pair in hold['pairs']] == ['long','short'],
            'regular hold comparison anchors')
    full = []
    for pair in hold['pairs']:
        pos, neg = pair['arms']
        prev = prior['hold_' + pair['pair']]
        require((pos['action'], pos['bytes'], pos['initial_offset'], pos['final_offset'], pos['sha256']) ==
                ('os.read', n, 0, n, hold['target']['sha256']) and neg['bytes'] is None and
                pos['opened_on_target'] is True and pair['target_alias'] == hold['target']['alias'] and
                prev['source_pair_status'] == pair['decision'] and prev['source_pair_qualified'] is
                pair['truth_pair_qualified'] and prev['denominator_bytes'] == n, 'hold read vs pair')
        full.append({'pair': pair['pair'], 'file_extent': n, 'returned_bytes': pos['bytes'],
                     'length_only_starts': list(range(n-pos['bytes']+1)),
                     'unchanged_pair_admitted': pair['truth_pair_qualified'], 'unchanged_ruling': pair['decision']})
    view = prior['mmap']
    require((view['file_denominator_bytes'], view['view_to_file_origin'], view['denominator_bytes']) ==
            (None, None, mmap['fixture']['page_bytes']) and
            mmap['arms']['consume']['content_bytes'] == length and mmap['arms']['consume']['content_sha256'] == digest and
            view['arms']['consume']['reported_source_intervals'] == [[0,length]] and
            view['source_pair_status'] == mmap['conclusion'], 'view not file')
    model = conditional(total, payload, payload)
    require(all(w['available_starts'] == w['sha256_matching_starts_in_finite_witness']
                for w in model['joint_supports']), 'fixture witness digest discrepancy')
    return {'scope': 'fixed_public_nonproduct_derivatives_and_counterfactual_bytes_not_fixture_runs',
            'pinned_commit': COMMIT, 'pinned_sources': {key: {'path': path, 'blob': oid,
                                 'sha256': hashlib.sha256(data[key]).hexdigest()} for key,(path,oid) in PINS.items()},
            'partial_reported_regular_fixture': {'file_extent': total, 'return_size': length, 'digest': digest,
                       'length_only': {'inclusive_start_range': [0,total-length], 'number_of_starts': total-length+1,
                                       **locations(list(range(total-length+1)), length)},
                       'conditional_on_exact_return_and_known_initial_half': model,
                       'separate_historical_action_bindings': bindings,
                       'unchanged_ruling': offset['decision']},
            'whole_file_geometry_not_pair_admission': full,
            'view_not_file': {'return_in_view': [[0,length]], 'view_bytes': view['denominator_bytes'],
                              'file_origin': None, 'file_extent': None, 'possible_starts_in_file': None},
            'controls': controls()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, required=True)
    opts = parser.parse_args()
    data = {key: read_source(opts.repo.resolve(), path, oid) for key,(path,oid) in PINS.items()}
    print(json.dumps(recount(data), ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
