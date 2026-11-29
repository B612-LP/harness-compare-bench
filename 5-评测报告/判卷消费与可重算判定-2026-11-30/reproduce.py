#!/usr/bin/env python3
"""Recompute the bounded consumption/decision witness model, without running a judge."""
import argparse
import ast
from collections import defaultdict
import hashlib
import itertools as it
import json
from pathlib import Path
import subprocess
import sys

PIN_SHA = 'cbb1e34bd5b841e628fe430822f84c9ce00862696527f0ddc29d6773c93f616c'
COMMIT = 'de7d744e3f23e7c3024cc95fa969e1408bc215ca'
ROLE = ('A', 'R', 'C', 'E', 'G', 'V')
POINT = ('raw', 'compare', 'verdict')
BASE_STR = ('012', '12', '013')
BASE_RULE = ('exact', 'parity')
TARGET = ('run-A', 'attempt-A', 'judge-A', 'nonce-A')


def require(cond, why):
    if not cond:
        raise ValueError(why)


def sha(buf):
    return hashlib.sha256(buf).hexdigest()


def git(root, *args):
    return subprocess.run(['git', '-C', str(root), *args], check=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=5).stdout


def source_context(root, pins):
    raw = pins.read_bytes()
    require(sha(raw) == PIN_SHA, 'fixed manifest digest mismatch')
    pin = json.loads(raw)
    require(pin['commit'] == COMMIT and set(pin['sources']) == {'archive', 'clock', 'guard', 'runner'}, 'fixed source roster')
    blobs = {}
    for kind, rec in sorted(pin['sources'].items()):
        ref = COMMIT + ':' + rec['path']
        require(git(root, 'rev-parse', '--verify', ref).decode('ascii').strip() == rec['object'], 'path/object binding')
        blob = git(root, 'cat-file', 'blob', rec['object'])
        require(sha(blob) == rec['sha256'], 'fixed object digest mismatch')
        blobs[kind] = blob.decode('utf-8')
    require(all(x in blobs['archive'] for x in ('12/12', '四槽', '同路径等于同内容', '不可变快照')), 'fixed archive claim anchors')
    require(all(x in blobs['guard'] for x in ('25/25', '90–110 / 110', '76/76', '不是实际判卷或产品读取')), 'fixed guard claim anchors')
    require(all(x in blobs['clock'] for x in ('elapsed > 240', '0 槽证实通过', '8 槽未知')), 'fixed clock claim anchors')
    root = ast.parse(blobs['runner'])
    defs = {f.name: f for f in root.body if isinstance(f, ast.FunctionDef)}
    names = ('cmd_run', 'judge', 'archive')
    require(all(n in defs for n in names), 'fixed static function scope')

    def calls(syntax, name, attr=None):
        out = []
        for x in ast.walk(syntax):
            if not isinstance(x, ast.Call):
                continue
            f = x.func
            if attr is None and isinstance(f, ast.Name) and f.id == name:
                out.append(x)
            if attr is not None and isinstance(f, ast.Attribute) and f.attr == attr and isinstance(f.value, ast.Name) and f.value.id == name:
                out.append(x)
        return sorted(out, key=lambda x: (x.lineno, x.col_offset))

    body = defs['cmd_run'].body
    route = []
    for target, fn in (('res', 'judge'), ('ev', 'archive')):
        matching = [(i, stmt) for i, stmt in enumerate(body) if isinstance(stmt, ast.Assign)
                    and len(stmt.targets) == 1 and isinstance(stmt.targets[0], ast.Name) and stmt.targets[0].id == target
                    and isinstance(stmt.value, ast.Call) and isinstance(stmt.value.func, ast.Name) and stmt.value.func.id == fn]
        require(len(matching) == 1 and len(calls(defs['cmd_run'], fn)) == 1, 'fixed caller order not uniquely visible in immediate body')
        route.append(matching[0])
    require(route[0][0] < route[1][0], 'archival order')
    checkers = calls(defs['judge'], 'subprocess', 'run')
    require(len(checkers) == 1 and isinstance(checkers[0].args[0], ast.List), 'checker call shape')
    args = checkers[0].args[0].elts
    require(len(args) == 4 and isinstance(args[2], ast.Call) and ast.dump(args[2], include_attributes=False)
            == ast.dump(ast.parse('str(ws)', mode='eval').body, include_attributes=False), 'live workspace argument')
    require(isinstance(args[3], ast.Constant) and args[3].value == '--json', 'checker mode')
    excluded = [n.lineno for n in ast.walk(defs['archive']) if isinstance(n, ast.Constant) and n.value == 'inputs']
    work_copies = []
    for attr in ('copytree', 'copy2'):
        work_copies += [c.lineno for c in calls(defs['archive'], 'shutil', attr)
                        if len(c.args) == 2 and ast.dump(c.args[1], include_attributes=False)
                        == ast.dump(ast.parse('ev / "workspace" / p.name', mode='eval').body, include_attributes=False)]
    require(len(excluded) == 1 and len(work_copies) == 2 and excluded[0] < min(work_copies), 'fixed archive copy context')
    return {'paths': len(blobs), 'judge_invocation_lines': [route[0][1].lineno, route[1][1].lineno],
            'checker_call': checkers[0].lineno, 'exclude_inputs': excluded[0], 'archive_workspace_copies': sorted(work_copies),
            'static_order_only': True, 'historical_consumption_verified': False}


def outcomes(xs):
    a, r, rule, base, g = xs
    da, dr = int(a, base), int(r, base)
    if rule == 'exact':
        good = da == dr
    elif rule == 'parity':
        good = da % 2 == dr % 2
    elif rule == 'exact_floor':
        good = da == dr and da >= 12
    else:
        raise ValueError('outside finite evaluator')
    return (a, (da, dr, rule), g == 'within' and good)


def worlds(extra_string=False, extra_rule=False):
    strings = BASE_STR + ('014',) * extra_string
    rules = BASE_RULE + ('exact_floor',) * extra_rule
    return tuple((row + (ys[2],), ys) for row in it.product(strings, strings, rules, (10, 8), ('within', 'late'))
                 for ys in (outcomes(row),))


def cols(mask):
    return tuple(i for i in range(len(ROLE)) if mask & (1 << i))


def rkey(observation, indices):
    return tuple(observation[i] for i in indices)


def group_rows(data, mask):
    indices = cols(mask)
    by_key = defaultdict(list)
    for obj, ends in data:
        by_key[rkey(obj, indices)].append((obj, ends))
    return by_key


def mask_counts(data):
    rows = []
    for mask in range(1 << len(ROLE)):
        parts = group_rows(data, mask)
        single_groups, single_worlds = [], []
        for i in range(len(POINT)):
            stable = [len(g) for g in parts.values() if len({row[1][i] for row in g}) == 1]
            single_groups.append(len(stable))
            single_worlds.append(sum(stable))
        rows.append({'mask': mask, 'roles': [ROLE[i] for i in cols(mask)], 'groups': len(parts),
                     'single_groups': single_groups, 'single_worlds': single_worlds})
    return rows


def witness(data, mask, i):
    for group in group_rows(data, mask).values():
        for first, other in it.combinations(group, 2):
            if first[1][i] != other[1][i]:
                return [list(first[0][:5]), list(other[0][:5])]
    raise ValueError('minimality witness absent')


def minima(data, rows, without_value):
    out = {}
    for i, name in enumerate(POINT):
        sufficient = {r['mask'] for r in rows if (not without_value or not r['mask'] & 32)
                      and r['groups'] == r['single_groups'][i]}
        mins = [x for x in sorted(sufficient) if all(x ^ (1 << j) not in sufficient for j in cols(x))]
        require(bool(mins), 'full mask must be sufficient')
        out[name] = [{'mask': x, 'roles': [ROLE[j] for j in cols(x)], 'leave_one_out':
                      {ROLE[j]: witness(data, x ^ (1 << j), i) for j in cols(x)}} for x in mins]
    return out


def axes(data):
    result = {}
    for i, name in enumerate(ROLE[:5]):
        groups = defaultdict(list)
        for obj, ends in data:
            groups[obj[:i] + obj[i+1:5]].append((obj, ends))
        changed = [0]*len(POINT)
        n = 0
        for group in groups.values():
            for (_, p), (_, q) in it.combinations(group, 2):
                n += 1
                for j in range(len(POINT)):
                    changed[j] += p[j] != q[j]
        result[name] = {'pairs': n, 'changed': changed}
    return result


def supported(data, obs):
    return [ys for xs, ys in data if all(type(xs[ROLE.index(k)]) is type(v) and xs[ROLE.index(k)] == v for k, v in obs.items())]


def identify(data, obs):
    ys = supported(data, obs)
    found = {}
    for i, name in enumerate(POINT):
        vals = {o[i] for o in ys}
        found[name] = {'classes': len(vals), 'identified': len(vals) == 1, 'value': next(iter(vals)) if len(vals) == 1 else None}
    return {'compatible_worlds': len(ys), 'endpoints': found}


def evt(phase, role=None, value=None, producer=None, key=TARGET):
    default = {'open': 'ledger', 'close': 'ledger', 'use': 'consumer', 'decision': 'decision', 'archive': 'ledger'}
    return (key, phase, producer if producer is not None else default[phase], role, value)


def envelope(data, records):
    obs, at, ledger = {}, {}, defaultdict(list)
    ignored = 0
    conflicts = set()
    domains = {k: {(type(x[i]), x[i]) for x, _ in data} for i, k in enumerate(ROLE)}
    for pos, (key, phase, maker, role, value) in enumerate(records):
        if type(key) is not tuple or key != TARGET:
            ignored += 1
            continue
        if phase in ('open', 'close') and maker == 'ledger':
            if role is not None or value is not None:
                conflicts.add('anchor_has_subject')
            ledger[phase].append(pos)
            continue
        is_use = phase == 'use' and maker == 'consumer'
        is_vote = phase == 'decision' and maker == 'decision'
        if not (is_use or is_vote):
            ignored += 1
            continue
        if type(role) is not str or role not in (ROLE[:5] if is_use else ('V',)):
            conflicts.add('role_phase_conflict')
            continue
        if type(value) not in (str, int, bool) or (type(value), value) not in domains[role]:
            conflicts.add('invalid_role_value')
            continue
        if role in at:
            conflicts.add('duplicate_value_role')
            continue
        at[role], obs[role] = pos, value
    if any(len(p) > 1 for p in ledger.values()):
        conflicts.add('duplicate_anchor')
    begin, end = (ledger[ph][0] if ledger[ph] else None for ph in ('open', 'close'))
    if begin is not None and end is not None and begin >= end:
        conflicts.add('anchor_order')
    if any((begin is not None and p <= begin) or (end is not None and p >= end) for p in at.values()):
        conflicts.add('outside_known_bounds')
    complete = begin is not None and end is not None
    if complete and any(k not in obs for k in ROLE[:5]):
        conflicts.add('closure_missing_role')
    q = identify(data, obs)
    if q['compatible_worlds'] == 0:
        conflicts.add('value_constraint_conflict')
    return {'state': ('conflict' if conflicts else 'closed' if complete else
                      'partial' if begin is not None or end is not None else 'unscoped'),
            'ignored': ignored, 'observed_roles': [k for k in ROLE if k in obs] if not conflicts else [],
            'conflicts': sorted(conflicts), 'inference': None if conflicts else q}


def fixtures(data):
    opening, closing = evt('open'), evt('close')
    ready = tuple(evt('use', k, v) for k, v in zip(ROLE, ('012', '12', 'exact', 10, 'within')))
    vote_t = evt('decision', 'V', True)
    vote_f = evt('decision', 'V', False)
    other_attempt = (TARGET[0], 'attempt-B', TARGET[2], TARGET[3])
    other_nonce = TARGET[:3] + ('nonce-B',)
    defs = [
        ('closed_positive', (opening, *ready, vote_t, closing), 'closed', True, '', 0),
        ('archive_only', tuple(evt('archive', v[3], v[4]) for v in ready), 'unscoped', None, '', 5),
        ('one_use_without_close', (opening, ready[0]), 'partial', None, '', 0),
        ('all_use_without_close', (opening, *ready), 'partial', True, '', 0),
        ('other_attempt_equal_ignored', (opening, *ready, evt('use', 'A', '012', key=other_attempt), closing), 'closed', True, '', 1),
        ('wrong_producer_ignored', (opening, evt('use', 'A', '012', 'observer'), *ready[1:], closing), 'conflict', None, 'closure_missing_role', 1),
        ('wrong_nonce_ignored', (opening, evt('use', 'A', '012', key=other_nonce)), 'partial', None, '', 1),
        ('same_value_duplicate', (opening, *ready, ready[0], closing), 'conflict', None, 'duplicate_value_role', 0),
        ('different_value_duplicate', (opening, *ready, evt('use', 'A', '013'), closing), 'conflict', None, 'duplicate_value_role', 0),
        ('closed_missing_role', (opening, *ready[:-1], closing), 'conflict', None, 'closure_missing_role', 0),
        ('vote_vs_all_use', (opening, *ready, vote_f, closing), 'conflict', None, 'value_constraint_conflict', 0),
        ('vote_without_candidate', (opening, vote_t), 'partial', True, '', 0),
        ('boolean_gate_refused', (opening, evt('use', 'G', True)), 'conflict', None, 'invalid_role_value', 0),
        ('integer_vote_refused', (opening, evt('decision', 'V', 1)), 'conflict', None, 'invalid_role_value', 0),
        ('use_before_open', (ready[0], opening, *ready[1:], closing), 'conflict', None, 'outside_known_bounds', 0),
        ('partial_vote_contradicted', (opening, evt('use', 'G', 'late'), vote_t), 'conflict', None, 'value_constraint_conflict', 0),
        ('open_after_close', (closing, opening, *ready), 'conflict', None, 'anchor_order', 0),
        ('vote_after_close', (opening, *ready, closing, vote_t), 'conflict', None, 'outside_known_bounds', 0),
        ('sole_close_all_use', (*ready, closing), 'partial', True, '', 0),
    ]
    output = {}
    for name, items, state, v, conflict, ignored in defs:
        res = envelope(data, items)
        actual = res['inference']['endpoints']['verdict']['value'] if res['inference'] else None
        require(res['state'] == state and actual is v and (not conflict or conflict in res['conflicts'])
                and ignored == res['ignored'], 'control rejected: ' + name)
        output[name] = res
    require(output['one_use_without_close']['inference']['endpoints']['raw']['value'] == '012', 'local A witness')
    require(all(not output['vote_without_candidate']['inference']['endpoints'][x]['identified'] for x in ('raw', 'compare')), 'type separation')
    return output


def project(root, pins):
    context = source_context(root, pins)
    main = worlds()
    profiles = {}
    for name, (a, c, n) in {'main': (False, False, 72), 'strings': (True, False, 128),
                              'rules': (False, True, 108), 'both': (True, True, 192)}.items():
        data = worlds(a, c)
        require(len(data) == n, 'fixed support')
        masks = mask_counts(data)
        profiles[name] = {'worlds': n, 'mask_counts': masks, 'minimum_all': minima(data, masks, False),
                          'minimum_without_V': minima(data, masks, True), 'axis_pairs': axes(data)}
    same_a = ('012', '12', 'exact', 10, 'within')
    same_b = ('12', '12', 'exact', 10, 'within')
    off = lambda q: q[:4] + ('late',)
    local = {'late_only': identify(main, {'G': 'late'}), 'decision_yes_only': identify(main, {'V': True}),
             'decision_no_only': identify(main, {'V': False}),
             'byte_difference_same_compare_and_verdict': [outcomes(same_a), outcomes(same_b)],
             'gate_only_pair': [outcomes(same_a), outcomes(off(same_a))],
             'rule_only_extended_pair': [outcomes(('012', '014', rule, 10, 'within')) for rule in BASE_RULE],
             'encoding_only_extended_pair': [outcomes(('012', '012', 'exact_floor', base, 'within')) for base in (10, 8)]}
    return {'source_anchors': context, 'role_order': ROLE, 'endpoint_order': POINT,
            'profile': profiles, 'local_examples': local, 'synthetic_envelope': fixtures(main),
            'scope': {'synthetic_only': True, 'new_product_trials': 0, 'historical_programs_executed': 0,
                      'actual_judge_consumption': 'unknown', 'ordinal_not_clock': True,
                      'V_not_actual_execution_witness': True, 'mask_sufficiency_not_outcome_probability': True}}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo', type=Path, default=Path.cwd())
    p.add_argument('--manifest', type=Path, default=Path(__file__).with_name('pins.json'))
    a = p.parse_args()
    try:
        out = project(a.repo, a.manifest)
    except (ValueError, KeyError, TypeError, IndexError, SyntaxError, OSError, subprocess.SubprocessError) as e:
        print(f'projection refused: {type(e).__name__}: {e}', file=sys.stderr)
        return 2
    print(json.dumps(out, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
