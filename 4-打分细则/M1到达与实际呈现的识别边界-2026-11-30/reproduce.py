#!/usr/bin/env python3
"""Recompute two finite counterfactual tables. No trial, product or old code is run."""
import argparse
import hashlib
from fractions import Fraction
from itertools import product
import json
from pathlib import Path
import subprocess
import sys


PIN_SHA = '37b3c0891f9d27008d5a8af1ae730977f9ebe2b104bd57297358f388e42eddf9'
A_R, B_R, B_KNOWN = (2, 3, 3), (1, 4, 3), (1, 4, 2)
MODES = tuple(product((0, 1), repeat=2))
A_X, B_X = (3, 3, 1, 1), (1, 1, 2, 4)


def need(ok, label):
    if not ok:
        raise ValueError(label)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def pairs(p):
    out = {}
    for k, v in p:
        need(k not in out, 'duplicate JSON key')
        out[k] = v
    return out


def git(repo, *args):
    return subprocess.run(['git', '-C', str(repo), *args], stdout=subprocess.PIPE,
                          stderr=subprocess.PIPE, check=True, timeout=8).stdout


def scope(repo, path):
    raw = path.read_bytes()
    need(digest(raw) == PIN_SHA, 'fixed manifest digest mismatch')
    manifest = json.loads(raw, object_pairs_hook=pairs)
    expected = {
        'design': ('首次呈现', '同事实送达', '未能到达来源', '捕获异常保留在原指派'),
        'order': ('五对的精确检验', '条件尾是'),
        'carryover': ('共同后位项', '实际真值必须仍在相容集合中'),
        'acceptance': ('未注册、未发射', '只改变一个可控因素'),
    }
    need(set(manifest['paths']) == set(expected), 'source roster')
    objs = set()
    for role, x in manifest['paths'].items():
        name = Path(x['path'])
        need(not name.is_absolute() and '..' not in name.parts and name.suffix == '.md', 'public text path')
        obj = git(repo, 'rev-parse', f'{manifest["basis"]}:{name.as_posix()}').decode('ascii').strip()
        need(obj == x['object'], 'git path and object')
        objs.add(obj)
        content = git(repo, 'cat-file', 'blob', obj)
        need(digest(content) == x['sha256'], 'fixed source digest')
        text = content.decode('utf-8', 'strict')
        need(all(a in text for a in expected[role]), 'historical boundary markers')
    return {'paths': len(expected), 'objects': len(objs), 'new_runs': 0}


def ratio(v):
    return str(Fraction(v))


def ratio_set(qs):
    return [ratio(v) for v in sorted(set(qs))]


def row_allocations(total, available, permitted):
    if len(available) == 1:
        if 0 <= total <= (available[0] if permitted[0] else 0):
            yield (total,)
        return
    limit = min(total, available[0]) if permitted[0] else 0
    for first in range(limit + 1):
        for suffix in row_allocations(total - first, available[1:], permitted[1:]):
            yield (first,) + suffix


def transport(left, right, allowed):
    n = len(left)
    need(len(right) == n and sum(left) == sum(right), 'compatible marginal sizes')
    need(all(type(x) is int and x >= 0 for x in (*left, *right)), 'integer margins')
    need(len(allowed) == n and all(len(row) == n for row in allowed), 'square mask')

    def extend(remaining, rows):
        i = len(rows)
        if i == n:
            if not any(remaining):
                yield rows
            return
        for row in row_allocations(left[i], remaining, allowed[i]):
            yield from extend(tuple(b - a for a, b in zip(row, remaining)), rows + (row,))

    yield from extend(tuple(right), ())


def verify(table, left, right, mask):
    n = len(left)
    return (len(table) == n and all(len(r) == n for r in table)
            and tuple(map(sum, table)) == left
            and tuple(sum(table[i][j] for i in range(n)) for j in range(n)) == right
            and all(type(x) is int and x >= 0 and (x == 0 or mask[i][j])
                    for i, row in enumerate(table) for j, x in enumerate(row)))


def r_bundle(right):
    n = sum(A_R)
    s, t = sum(A_R[1:]), sum(right[1:])
    reach_diff = Fraction(t - s, n)
    budget_diff = Fraction(right[1] - A_R[1], n)
    a_mean = Fraction(80 * A_R[1] + 120 * A_R[2], s)
    b_mean = Fraction(80 * right[1] + 120 * right[2], t)
    variants = {
        'unrestricted': lambda i, j: True,
        'reach_monotone_B_at_least_A': lambda i, j: not (i > 0 and j == 0),
        'reach_monotone_A_at_least_B': lambda i, j: not (i == 0 and j > 0),
    }
    out = {}
    for label, fn in variants.items():
        allow = tuple(tuple(fn(i, j) for j in range(3)) for i in range(3))
        states = {}
        empty = 0
        visited = set()
        for a in transport(A_R, right, allow):
            need(a not in visited and verify(a, A_R, right, allow), 'R table witness')
            visited.add(a)
            k = sum(a[i][j] for i in (1, 2) for j in (1, 2))
            if not k:
                empty += 1
                continue
            diff = Fraction(40 * (a[1][2] - a[2][1]), k)
            states.setdefault(k, {}).setdefault(diff, a)
        all_values = {x: table for by_value in states.values() for x, table in by_value.items()}
        ext = [{'T': ratio(v), 'table': all_values[v]} for v in sorted({min(all_values), max(all_values)})] if all_values else []
        out[label] = {'tables': len(visited), 'empty_both_reach': empty,
                      'T_by_both_reach_size': {str(k): ratio_set(qs) for k, qs in sorted(states.items())},
                      'T_values': ratio_set(all_values), 'bound_witnesses': ext,
                      'status': 'compatible' if visited else 'empty_under_assumption'}
    return {'A': A_R, 'B': right, 'reach_diff_B_minus_A': ratio(reach_diff),
            'budget_100_diff_B_minus_A': ratio(budget_diff),
            'reached_mean_A_B': [ratio(a_mean), ratio(b_mean)],
            'armwise_reached_mean_diff_B_minus_A': ratio(b_mean - a_mean), 'assumptions': out}


def q_observation(reached, byte_value):
    if reached == 'verified_not_reached' and byte_value is None:
        return (None, 0)
    if reached == 'unknown' and byte_value is None:
        return (None, None)
    if reached == 'verified_reached' and type(byte_value) is int and byte_value in (80, 120):
        return (byte_value, int(byte_value <= 100))
    return None


def reach():
    base = r_bundle(B_R)
    by_completion = {label: r_bundle(tuple(v + (i == j) for j, v in enumerate(B_KNOWN)))
                     for i, label in enumerate(('N', 'L', 'H'))}
    combined = {}
    for label in base['assumptions']:
        combined[label] = ratio_set(Fraction(q) for row in by_completion.values()
                                    for q in row['assumptions'][label]['T_values'])
    return {'state_order': ('verified_not_reached', 'reached_80', 'reached_120'),
            'materialized_margins': base, 'missing_B_has_one_unknown': True,
            'missing_B_known_counts': B_KNOWN, 'by_missing_B_completion': by_completion,
            'pooled_T_values_by_assumption': combined}


def x_slots(table):
    out = []
    for i, row in enumerate(table):
        for j, count in enumerate(row):
            out.extend([(MODES[i], MODES[j])] * count)
    return out


def make_world(slots, missing):
    # A0/A1, B0/B1 in separate columns. Arbitrary unused never/always corners
    # do not enter any measured contrast and are set to zero only in witnesses.
    out = []
    for (m, y), (n, z) in slots:
        if m == n == 0:
            out.append((m, n, y, 0, z, 0))
        elif m == n == 1:
            out.append((m, n, 0, y, 0, z))
        elif m == 0 and n == 1:
            w, v = next(missing)
            out.append((m, n, y, w, v, z))
        else:
            raise ValueError('nonmonotone mode witness')
    need(next(missing, None) is None, 'unused complier corners')
    return tuple(out)


def x_values(rows):
    need(all(len(r) == 6 and all(type(v) is int and v in (0, 1) for v in r) for r in rows), 'binary full world')
    measure_a = [0] * 4
    measure_b = [0] * 4
    c = []
    d_natural = d_net = 0
    stable = True
    exclusion = True
    for m, n, a0, a1, b0, b1 in rows:
        need(m <= n, 'mode monotonicity')
        ya, yb = (a0, a1)[m], (b0, b1)[n]
        measure_a[2 * m + ya] += 1
        measure_b[2 * n + yb] += 1
        d_natural += yb - ya
        d_net += (b0, b1)[n] - (a0, a1)[n]
        if m < n:
            c.append((b1 - a0, a1 - a0, b1 - b0))
        else:
            stable &= ya == yb
        exclusion &= (a0, a1) == (b0, b1)
    need(tuple(measure_a) == A_X and tuple(measure_b) == B_X, 'same joint (mode,outcome) margins')
    k = len(c)
    need(k > 0, 'complier nonempty in fixed support')
    fractions = tuple(Fraction(sum(v), k) for v in zip(*c))
    need(d_natural == k * fractions[1] + d_net, 'ITT identity')
    return fractions, d_natural, d_net, stable, exclusion, k


def x_observation(assignment, receipt, presentation, binary_outcome):
    if assignment not in ('A', 'B') or receipt != assignment:
        return 'refuse_setting_binding'
    if presentation in ('unknown', 'verified_no_I'):
        return 'out_of_binary_mode_support'
    if type(presentation) is not int or presentation not in (0, 1):
        return 'refuse_mode_type'
    if type(binary_outcome) is not int or binary_outcome not in (0, 1):
        return 'unknown_or_invalid_outcome'
    return 'eligible_observation_not_presentation_effect'


def exposure():
    mask = tuple(tuple(x[0] <= y[0] for y in MODES) for x in MODES)
    tables = {key: set() for key in ('mode_monotone', 'unchanged_natural_Y_equal', 'strict_individual_exclusion')}
    all_support = {key: {} for key in tables}
    chosen_worlds = None
    net_cap = {k: set() for k in range(9)}
    mode_counts = set()
    for t in transport(A_X, B_X, mask):
        need(verify(t, A_X, B_X, mask), 'X table witness')
        slots = x_slots(t)
        counts = tuple(sum(m[0] == i and n[0] == j for m, n in slots) for i, j in MODES)
        mode_counts.add(counts)
        c = counts[1]
        candidates = {}
        natural_first = c
        net_natural = sum(n[1] - m[1] for m, n in slots)
        for pairs_of_bits in product(MODES, repeat=c):
            w = make_world(slots, iter(pairs_of_bits))
            q, nat, direct, stable, exclude, k = x_values(w)
            need(k == c and nat == net_natural, 'C support size and outcome contrast')
            for key, take in (('mode_monotone', True), ('unchanged_natural_Y_equal', stable),
                              ('strict_individual_exclusion', exclude)):
                if take:
                    tables[key].add(t)
                    all_support[key].setdefault(q, w)
            for b in range(abs(direct), 9):
                net_cap[b].add(q[1])
            if stable and q[1] < 0 and q[2] < 0:
                candidates.setdefault('negative', (q, direct, w))
            if stable and q[1] > 0 and q[2] > 0:
                candidates['positive'] = (q, direct, w)
        if chosen_worlds is None and set(candidates) == {'positive', 'negative'}:
            chosen_worlds = (t, candidates)
        need(natural_first > 0, 'nonzero setting shift')
    need(len(mode_counts) == 1 and chosen_worlds is not None, 'peer worlds and mode strata')
    n = sum(A_X)
    mode_first = sum(B_X[2:]) - sum(A_X[2:])
    y_diff = sum(B_X[1::2]) - sum(A_X[1::2])
    t, examples = chosen_worlds
    out = {}
    for key, m in all_support.items():
        need(m, 'nonempty exposure-support policy')
        extremal = {}
        for i, effect in enumerate(('natural_C', 'tau_A', 'tau_B')):
            for kind, fn in (('min', min), ('max', max)):
                q = fn(m, key=lambda q: (q[i], q) if kind == 'min' else (q[i], q))
                extremal[effect + '_' + kind] = {'values': [ratio(e) for e in q], 'world': m[q]}
        out[key] = {'admissible_observed_tables': len(tables[key]),
                    'joint_C_natural_tauA_tauB': [[ratio(e) for e in q] for q in sorted(m)],
                    'endpoint_values': {name: ratio_set(q[i] for q in m)
                                        for i, name in enumerate(('natural_C', 'tau_A', 'tau_B'))},
                    'bound_witnesses': extremal}
    return {'mode_outcome_order': MODES, 'A': A_X, 'B': B_X,
            'latent_mode_pattern_00_01_10_11_counts': next(iter(mode_counts)),
            'first_stage': ratio(Fraction(mode_first, n)), 'assignment_Y_delta': ratio(Fraction(y_diff, n)),
            'wald_arithmetic': ratio(Fraction(y_diff, mode_first)),
            'contracts': out, 'net_direct_abs_count_cap_tau_A': {str(k): ratio_set(v) for k, v in net_cap.items()},
            'same_joint_table_opposite_controlled_effects': {
                'observed_cross_world_table': t,
                'all_six_world_columns': ('M_A', 'M_B', 'Y_A(0)', 'Y_A(1)', 'Y_B(0)', 'Y_B(1)'),
                'witnesses': {k: {'values': [ratio(e) for e in q], 'net_direct': d, 'world': w}
                              for k, (q, d, w) in sorted(examples.items())}}}


def controls(r, x):
    rs, xs = r['materialized_margins'], x['contracts']
    states = tuple(x_observation(*v) for v in (
        ('B', 'A', 1, 1), ('B', 'B', 'verified_no_I', 0), ('A', 'A', 'unknown', 0),
        ('A', 'A', False, 1), ('B', 'B', 0, 1), ('B', 'B', 1, None)))
    q_states = tuple(q_observation(*v) for v in (('verified_not_reached', None), ('verified_not_reached', 0),
                    ('unknown', None), ('verified_reached', 80), ('verified_reached', 120)))
    checks = {
        'R_reaching_mean_not_same_group': (Fraction(rs['armwise_reached_mean_diff_B_minus_A']) < 0
                    and any(Fraction(a) > 0 for a in rs['assumptions']['unrestricted']['T_values'])),
        'R_verified_nonreach_not_zero_bytes': (q_states[0:2] == ((None, 0), None)
                                              and Fraction(rs['budget_100_diff_B_minus_A']) > 0),
        'R_unknown_not_verified_nonreach': (q_states[2] == (None, None)
                    and len({v['budget_100_diff_B_minus_A'] for v in r['by_missing_B_completion'].values()}) > 1),
        'R_reverse_monotone_refuses': rs['assumptions']['reach_monotone_A_at_least_B']['status'] == 'empty_under_assumption',
        'X_mismatched_setting_refuses': states[0] == 'refuse_setting_binding',
        'X_no_I_not_inline': states[1] == 'out_of_binary_mode_support',
        'X_missing_I_not_inline': states[2] == 'out_of_binary_mode_support',
        'X_json_false_not_integer_zero': states[3] == 'refuse_mode_type',
        'X_settings_not_presentations': states[4] == 'eligible_observation_not_presentation_effect',
        'X_unknown_Y_not_false': states[5] == 'unknown_or_invalid_outcome',
        'X_unaffected_natural_agreement_is_not_exclusion': len(xs['unchanged_natural_Y_equal']['endpoint_values']['tau_A']) > 1,
        'X_wald_under_strict_assumption_only': xs['strict_individual_exclusion']['endpoint_values']['tau_A'] == [x['wald_arithmetic']],
    }
    need(all(checks.values()), 'fixed negative/control shapes')
    return {'checks': checks, 'Q_bytes_and_budget_cases': q_states, 'X_observation_cases': states}


def project(repo, manifest):
    pins = scope(repo, manifest)
    r, x = reach(), exposure()
    return {'source_boundary': pins, 'R': r, 'X': x, 'controls': controls(r, x)}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--repo', type=Path, default=Path.cwd())
    ap.add_argument('--manifest', type=Path, default=Path(__file__).with_name('pins.json'))
    args = ap.parse_args()
    try:
        result = project(args.repo, args.manifest)
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        print(f'projection refused: {type(exc).__name__}: {exc}', file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
