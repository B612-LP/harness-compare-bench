#!/usr/bin/env python3
"""Verify released shape and recompute only the timing projection, with no live runs."""
import hashlib
import json
from pathlib import Path


PIN = '4022a56bf56292173320add9d036ec0ba7d616974a7f97ab156f272b83e3090c'
TASKS = ('bird-ca-schools-15', 'dabstep-payments-10', 'exercism-py-6', 'lcb-recent-hard-4', 'tb-cargo-plan')


def check(value, label):
    if not value:
        raise ValueError(label)


def interval(x):
    check(type(x) is list and len(x) == 2 and all(type(v) is int for v in x) and x[0] < x[1], 'invalid interval')
    return x


def overlap(a, b, shift=0):
    return max(0, min(a[1], b[1] + shift) - max(a[0], b[0] + shift))


def reproduce(raw):
    check(hashlib.sha256(raw).hexdigest() == PIN, 'different projection')
    p = json.loads(raw)
    check(set(p) == {'source_commit', 'source_paths', 'source_objects', 'fixed_slots', 'dsh_is_privacy_derived', 'comparisons_independent', 'rows'}, 'projection fields')
    check((p['source_paths'], p['source_objects'], p['fixed_slots']) == (30, 28, 10) and p['dsh_is_privacy_derived'] is True, 'source census')
    fields = {'slot', 'task', 'display_same_start_second', 'runner_widths_ms', 'roots_relative_ms', 'dsh_step_envelope_relative_ms', 'rollout_candidates', 'workspace_eligible', 'wrong_pointer_to_neighbor'}
    check(len(p['rows']) == len(TASKS), 'task census')
    rows = []; windows = []; same = [0, 0, 0]
    for i, r in enumerate(p['rows']):
        check(set(r) == fields and r['slot'] == f'Q{i + 1}' and r['task'] == TASKS[i], 'row scope')
        check(r['display_same_start_second'] is True, 'no common runner origin')
        c, d = map(interval, r['roots_relative_ms']); step = interval(r['dsh_step_envelope_relative_ms'])
        check(0 <= c[0] and 0 <= d[0] <= step[0] < step[1] <= d[1], 'bad clock nesting'); windows.append((c, d))
        lo, hi = c[0] - d[1], c[1] - d[0]
        check([overlap(c, d, s) for s in (lo - 1, lo, lo + 1, hi - 1, hi, hi + 1)] == [0, 0, 1, 1, 0, 0], 'per-pair open endpoints')
        same[0] += 1; same[1] += c[0] // 1000 == d[0] // 1000; same[2] += c[0] == d[0]
        check(type(r['wrong_pointer_to_neighbor']) is bool and r['workspace_eligible'] == 1 and r['rollout_candidates'] >= 1 + r['wrong_pointer_to_neighbor'], 'candidate census')
        widths = r['runner_widths_ms']; check(len(widths) == 2 and all(type(v) is int and v > 0 and v % 1000 == 0 for v in widths), 'runner label widths')
        rows.append({'task': r['task'], 'runner_overlap': min(widths), 'root_overlap': overlap(c, d), 'root_step_overlap': overlap(c, step), 'dsh_delay_at_root': d[0] - c[0], 'dsh_offset_open_ms': [lo, hi], 'wrong_pointer_to_neighbor': r['wrong_pointer_to_neighbor']})
    lo = max(r['dsh_offset_open_ms'][0] for r in rows); hi = min(r['dsh_offset_open_ms'][1] for r in rows)
    checks = [sum(overlap(c, d, v) > 0 for c, d in windows) for v in (lo - 1, lo, lo + 1, hi - 1, hi, hi + 1)]
    check(lo < 0 < hi and checks == [4, 4, 5, 5, 4, 4], 'common open endpoints')
    return {'same_start': {'runner_label_second': same[0], 'root_second': same[1], 'root_millisecond': same[2]}, 'shared_dsh_offset_open_ms': [lo, hi], 'joint_edge_checks': checks, 'rows': rows}


if __name__ == '__main__':
    print(json.dumps(reproduce(Path(__file__).with_name('projection.json').read_bytes()), ensure_ascii=False, indent=2, sort_keys=True))
