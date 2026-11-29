#!/usr/bin/env python3
"""Exact endpoint-only deadlines over pinned A-track public summaries. No cases are run."""
import argparse
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from fractions import Fraction as Q
from hashlib import sha1
from itertools import product
import json
import os
from pathlib import Path
import subprocess

PIN = '2297074a0db904e71bb03bb0fa645ebd6b332cd9'
REPORT = '5-评测报告/可重复性-n3-2026-10-29/'
MATRICES = ((REPORT + 'verify-matrix-selftest-r1030.json', 'c81c490ce041e259733214209ea4ef61dc226406', (1,)),
            (REPORT + 'verify-matrix-r1031-n3.json', '8de594f3b743a85b6b9bfd4f723e1495ee5066ef', (2, 3)))
TEXT = (REPORT + 'RESULTS.md', '808fea71730bd785bb57d9403328a78f835f413c')
PRODUCTS = ('codex', 'dsh')
CASES = ('bird-ca-schools-15', 'dabstep-payments-10', 'exercism-py-6', 'lcb-recent-hard-4', 'tb-cargo-plan')
DENOMS = (15, 10, 6, 4, 27)
BLOB_TABLE = '''
1 codex e9f18a4b81d63f95917256c40c677669e46046e1 4545b3f96aa525ff4808cc8d433a622c8357d919 c3f74db7fb3fd2e6b586bd11a9abf9da9a169905 e0de94d2fccd33c0b16ff05574ed9f6d947b1ad9 75b00aaa984a57cbafe01b523f570489eaddd8fd
1 dsh 6502e370f6446d9413a9e7f4b89bf8f472c1921e 25e6d414c122f69a9610eaebca4c670f2d9adcbd 1ecca1f86edd3d12fe9043dc6374f517f4c0e705 95c8a4fe7e4a949c31e5c4bd93e528a42ef4f23c 46b2c6678328630ce4206209c6bd1c98570bd4d5
2 codex 98d2ee8920bbfd3c419dab27e21b8e4a2727c519 d8d4c883c37035a11c87c42e9a07fe9b36a0b554 4a9278906279a6d8fd5c443036b9b88e78a5b016 c2be1f010c0ce59a53da9a45a6bf51b8f804dd79 ca03595c2ef2610214bad0d61758628ca6d85238
2 dsh 323046776abac30a02e40bb850f1ec40fb575bb2 ca09f79925b4fb0714ad2ff004feee05a92a8c69 44da1a420df41e73c9723ea802f184037f806aaf 807e2510c98ddda5745fe5a1707fbb485cb4456c 3e32273fa016d5de0af886a096fa764cb0858f0d
3 codex 74d0be6028b9863174da15c609a22ea42148ca60 0dd09b41ae26b99f314a5fec060e7103f282b7f4 e43b90f5433ee94f3a938d7c1e07b9c4e959310c 11ac1178516ad8f80d94c46e5efb720e28516266 cc0cd5da9fbca04773620922f45e68fccb1e7d1b
3 dsh 6eb9643216bd5b082a631bcd25cc2ed4fe3fd075 83bc955bbf688039078bd730de1f1edd1fed110e 7396cecffd3a8c6577f9c5a8d7be7f0cb2dc2612 4f4aec5b975b3d1b8f41e7ea5d92c86e0bc0f79e 6c8f7f30f077c351f3761b23cbb1b79bb06333a1
'''


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def git_reader(repo):
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull, GIT_NO_LAZY_FETCH='1',
               GIT_NO_REPLACE_OBJECTS='1', GIT_TERMINAL_PROMPT='0', GIT_ALLOW_PROTOCOL='')
    def read(path, oid):
        command = ['git', '-c', 'protocol.allow=never', '-C', str(repo)]
        name = subprocess.check_output(command + ['rev-parse', '--verify', PIN + ':' + path], env=env).decode('ascii').strip()
        require(name == oid, 'Git blob pin mismatch: ' + path)
        raw = subprocess.check_output(command + ['cat-file', 'blob', oid], env=env)
        require(sha1(('blob %d\0' % len(raw)).encode('ascii') + raw).hexdigest() == oid, 'Git object bytes mismatch: ' + path)
        return raw
    return read


def decode(raw):
    def pairs(xs):
        d = dict(xs)
        require(len(d) == len(xs), 'duplicate JSON key')
        return d
    return json.loads(raw, parse_float=Decimal, object_pairs_hook=pairs)


def seconds(a, b):
    a, b = datetime.fromisoformat(a), datetime.fromisoformat(b)
    require(a.tzinfo is not None and b.tzinfo is not None and a.microsecond == b.microsecond == 0, 'wall display not whole seconds with TZ')
    return Q((b - a) // timedelta(seconds=1))


@dataclass(frozen=True)
class Obs:
    runner: Q
    wall: Q
    score: Q
    reward: int
    earned: int = 0
    out_of: int = 1
    timing: str = 'pass'
    receipt_display_matches: bool = True
    integrity: str = 'pass'
    optional_event_tag: bool = False


def fixed_rows(read):
    read(*TEXT)
    matrix = {}
    for path, oid, reps in MATRICES:
        doc = decode(read(path, oid))
        expected = set(product(reps, PRODUCTS, CASES))
        rows = {(v['rep'], v['product'], v['case']): v for v in doc['runs']}
        require(set(rows) == expected and len(rows) == len(doc['runs']), 'exact matrix roster')
        matrix.update(rows)
    extracted = {}
    for entry in BLOB_TABLE.strip().splitlines():
        r, p, *oids = entry.split()
        for case, n, oid in zip(CASES, DENOMS, oids):
            rep = int(r)
            key = (rep, p, case)
            m = matrix[key]
            formal = rep == 1
            batch = 'r1030-formal-a1' if formal else 'r1031-variance-n3'
            folder = '3-表现现场/' + batch + '/' + ('' if formal else p + '/')
            folder += 'runs/' + p + '__' + case + ('' if formal else '__r' + r)
            run_id = ('r1030' if formal else 'r1031') + '-' + p + '-' + case + ('' if formal else '-r' + r)
            event = ('formal-a1-' if formal else 'var-n3-') + p + '-' + case + ('-01' if formal else '-r' + r)
            require((folder, run_id, event) == (m['run_dir'], m['run_id'], m['event_id']), 'matrix binding ' + repr(key))
            info = decode(read(folder + '/meta.json', oid))
            require((batch, p, case, run_id) == (info['batch'], info['product'], info['case'], info['run_id']), 'meta binding ' + repr(key))
            if formal:
                require('rep' not in info and 'event_id' not in info, 'formal meta must not assert native rep/event tags ' + repr(key))
            else:
                require(type(info.get('rep')) is (int if p == 'codex' else str) and str(info['rep']) == r and info.get('event_id') == event, 'later meta native rep/event mismatch ' + repr(key))
            require((info['status'], info['exit_code']) == ('ok', 0), 'not a terminal recorded run ' + repr(key))
            timing = m['checks']['b_meta_timing']
            require(timing['started_at'] == info['started_at'], 'historical clocks do not bind ' + repr(key))
            dt = Q(info['duration_s'])
            wall = seconds(info['started_at'], info['finished_at'])
            require(dt > 0 and wall > 0 and abs(dt - wall) <= 1, 'incompatible duration surfaces ' + repr(key))
            c = m['checks']['c_weighted_recompute']
            k = c['earned']
            require(type(k) is int and (c['scored_items'], c['expected_denominator']) == (n, n) and 0 <= k <= n, 'score numerator or denominator ' + repr(key))
            judge = info['judge']
            items = {}
            for item in judge['checks']:
                ident = item['id']
                need_pass = item['pass']
                require(type(ident) is str and ident not in items and type(need_pass) is bool, 'meta judge check type or duplicate ' + repr(key))
                items[ident] = need_pass
            guards = set(c['guards_excluded'])
            require(len(guards) == len(c['guards_excluded']) and guards <= items.keys(), 'meta judge guard binding ' + repr(key))
            passed = [v for ident, v in items.items() if ident not in guards]
            require((sum(passed), len(passed)) == (k, n) and judge['reward'] == info['reward'], 'meta judge count or reward differs ' + repr(key))
            shown = info['weighted']
            require(shown == judge['weighted'], 'meta judge weighted differs ' + repr(key))
            require(shown == c['weighted_stdout'] == c['weighted_meta'] == c['weighted_recomputed'] == m['recomputed']['weighted']
                    and abs(Q(shown) - Q(100*k, n)) <= Q(1, 200), 'score displays disagree beyond reporting precision ' + repr(key))
            reward = info['reward']
            require(type(reward) is int and reward in (0, 1) and reward == c['reward_stdout'] == c['reward_meta'] == m['recomputed']['reward'], 'recorded reward mismatch ' + repr(key))
            receipt = c['receipt_crosscheck']
            require(all(receipt.get(f) is True for f in ('present', 'earned_match', 'possible_match', 'reward_match', 'rule_version_match')) and type(receipt['reported_match']) is bool, 'unusable c-check receipt ' + repr(key))
            extracted[key] = Obs(dt, wall, Q(k, n), reward, k, n, timing['status'], receipt['reported_match'], m['checks']['d_integrity']['status'], 'event_id' in info)
    require(len(extracted) == 30, 'exact joined slot roster')
    return extracted


def marginal(rows, reps, clock, t):
    out = []
    for p in PRODUCTS:
        values = [o for (r, p0, _), o in rows.items() if r in reps and p == p0]
        finished = [o for o in values if getattr(o, clock) <= t]
        n = len(values)
        out.append((Q(len(finished), n), sum((o.score for o in finished), Q()) / n,
                    Q(sum(o.reward for o in finished), n)))
    return out, tuple(a - b for a, b in zip(*out))


def candidate_matches(reps, kind, cases=CASES):
    if len(reps) == 1:
        return ((0,)*len(cases),)
    require(reps == (2, 3), 'pairing only for balanced r2/r3')
    return {'equal_label': ((0,)*len(cases),), 'global_swap_or_same': ((0,)*len(cases), (1,)*len(cases)),
            'by_task': tuple(product((0, 1), repeat=len(cases)))}[kind]


def paired(rows, reps, clock, t, assignment, cases=CASES):
    pairs = []
    for case, swap in zip(cases, assignment):
        dr = tuple(reversed(reps)) if swap else reps
        for r, s in zip(reps, dr):
            a, b = rows[(r, 'codex', case)], rows[(s, 'dsh', case)]
            if max(getattr(a, clock), getattr(b, clock)) <= t:
                pairs.append((r, s, case, a.score-b.score, a.reward-b.reward))
    n = len(pairs)
    if not n:
        return (0, None, None), []
    return (n, sum(p[3] for p in pairs) / n, Q(sum(p[4] for p in pairs), n)), pairs


def sign(q):
    return None if q is None else (q > 0) - (q < 0)


def supports(rows, reps, clock, t):
    out = {}
    for kind in ('equal_label', 'global_swap_or_same', 'by_task'):
        counts = Counter()
        witnesses = {}
        for assignment in candidate_matches(reps, kind):
            val, included = paired(rows, reps, clock, t, assignment)
            counts[val] += 1
            if val not in witnesses:
                witnesses[val] = {'swap_cases': [c for c, bit in zip(CASES, assignment) if bit],
                                  'completed_pairs': [list(p[:3]) for p in included]}
        out[kind] = [{'n': val[0], 'score': val[1], 'reward': val[2], 'possibilities': count, 'witness': witnesses[val]}
                     for val, count in sorted(counts.items(), key=lambda kv: (kv[0][0], kv[0][1] or Q(), kv[0][2] or Q()))]
    return out


def points(rows, reps, clock):
    return sorted({Q()} | {getattr(o, clock) for (r, p, c), o in rows.items() if r in reps})


def curve(rows, reps, clock):
    ticks = points(rows, reps, clock)
    segments = []
    for idx, t in enumerate(ticks):
        marginal_by_p, diff = marginal(rows, reps, clock, t)
        segments.append({'seconds_from': t, 'seconds_until_exclusive': ticks[idx+1] if idx+1 < len(ticks) else None,
                         'endpoints_at_this_time': [list(k) for k, v in sorted(rows.items()) if k[0] in reps and getattr(v, clock) == t],
                         'marginal_by_product': dict(zip(PRODUCTS, marginal_by_p)), 'codex_minus_dsh': diff,
                         'both_terminal_paired': supports(rows, reps, clock, t)})
    metrics = ['terminal_fraction', 'terminal_score_mean', 'terminal_reward_mean']
    delta = {}
    for j, metric in enumerate(metrics):
        values = [s['codex_minus_dsh'][j] for s in segments]
        lo, hi = min(values), max(values)
        delta[metric] = {'lower': lo, 'upper': hi, 'signs': sorted({sign(v) for v in values}),
                         'lower_from': [t for t, v in zip(ticks, values) if v == lo],
                         'upper_from': [t for t, v in zip(ticks, values) if v == hi], 'terminal': values[-1]}
    conditional = {}
    for mode in ('equal_label', 'global_swap_or_same', 'by_task'):
        rows_mode = [s['both_terminal_paired'][mode] for s in segments]
        conditional[mode] = {'signed_score_has_both_strict_signs_from': [t for t, v in zip(ticks, rows_mode)
                    if {-1, 1} <= {sign(e['score']) for e in v}],
                    'score_values_vary_from': [t for t, v in zip(ticks, rows_mode) if len({e['score'] for e in v}) > 1],
                    'denominator_varies_from': [t for t, v in zip(ticks, rows_mode) if len({e['n'] for e in v}) > 1],
                    'no_comparable_subset_possible_from': [t for t, v in zip(ticks, rows_mode) if any(e['n'] == 0 for e in v)]}
    return {'segments': segments, 'summary': {'marginal': delta, 'conditional': conditional}}


def clock_comparison(rows, reps):
    ticks = sorted(set(points(rows, reps, 'runner') + points(rows, reps, 'wall')))
    disagreements = []
    for ix, t in enumerate(ticks):
        ar, ad = marginal(rows, reps, 'runner', t)
        br, bd = marginal(rows, reps, 'wall', t)
        if ar != br:
            disagreements.append({'from': t, 'until': ticks[ix+1] if ix+1 < len(ticks) else None,
                                  'runner_delta': ad, 'wall_delta': bd,
                                  'sign_disagreement': [sign(x) != sign(y) for x, y in zip(ad, bd)]})
    return disagreements


def short_obs(t, score, reward=0, wall=None):
    return Obs(Q(t), Q(t if wall is None else wall), Q(score), reward)


def self_test():
    # Clock and <= check; one synthetic task, exact same two marginals under switched pairs.
    case = 'synthetic'
    x = {(2, 'codex', case): short_obs(1, 1), (3, 'codex', case): short_obs(3, 0),
         (2, 'dsh', case): short_obs(1, 0), (3, 'dsh', case): short_obs(3, 1)}
    require(paired(x, (2, 3), 'runner', Q(1), (0,), (case,))[0] == (1, 1, 0), 'cutoff includes equal boundary')
    require(paired(x, (2, 3), 'runner', Q(1), (1,), (case,))[0] == (0, None, None), 'unavailable not zero')
    require(paired(x, (2, 3), 'runner', Q(3), (0,), (case,))[0] == paired(x, (2, 3), 'runner', Q(3), (1,), (case,))[0] == (2, 0, 0), 'terminal agreement')
    require(marginal(x, (2, 3), 'runner', Q(1))[1] == (0, Q(1, 2), 0), 'marginal independent of join')
    y = {(1, 'codex', case): short_obs(Q(49, 10), 1, 1, 5), (1, 'dsh', case): short_obs(Q(51, 10), 1, 1, 5)}
    require(marginal(y, (1,), 'runner', Q(5))[1] == (1, 1, 1) and marginal(y, (1,), 'wall', Q(5))[1] == (0, 0, 0), 'sub-second display changes deadline result')
    require(marginal(y, (1,), 'runner', Q(4))[1] == (0, 0, 0), 'zero until observed terminal; no statement about earlier output')
    return 6


def calculate(rows):
    combo = {'r1_formal': (1,), 'r2_observed': (2,), 'r3_observed': (3,), 'r2_r3_observed_pooled': (2, 3)}
    analyses = {tag: {v: curve(rows, reps, v) for v in ('runner', 'wall')} for tag, reps in combo.items()}
    cross = {}
    for rep, case in product((1, 2, 3), CASES):
        a, b = (rows[(rep, p, case)] for p in PRODUCTS)
        cross.setdefault(rep, []).append({'case': case, 'runner_codex_minus_dsh_s': a.runner-b.runner,
              'wall_codex_minus_dsh_s': a.wall-b.wall, 'score_codex_minus_dsh': a.score-b.score,
              'reward_codex_minus_dsh': a.reward-b.reward})
    summaries = {tag: {clock: val['summary'] for clock, val in by_clock.items()} for tag, by_clock in analyses.items()}
    duration_bounds = [o.runner-o.wall for o in rows.values()]
    holds = {'r1_formal': (0, Q(1, 675), 0), 'r2_observed': (0, 0, 0),
             'r3_observed': (0, Q(47, 1350), Q(1, 5)), 'r2_r3_observed_pooled': (0, Q(47, 2700), Q(1, 10))}
    for tag, by_clock in analyses.items():
        for clock, val in by_clock.items():
            last = val['segments'][-1]
            require(last['codex_minus_dsh'] == holds[tag], 'exact final score/reward baseline ' + tag)
            require(all(v[0] == 1 for v in last['marginal_by_product'].values()), 'final full terminal coverage')
            for modes in last['both_terminal_paired'].values():
                require(len(modes) == 1 and (modes[0]['score'], modes[0]['reward']) == holds[tag][1:], 'pairing immaterial at terminal baseline')
    return {'pinned_commit': PIN, 'slot_count': len(rows), 'comparison': 'Codex minus DSH; fixed historical endpoints only',
            'summary': summaries, 'curve_field_order': ['terminal_fraction', 'terminal_score_mean', 'terminal_reward_mean'],
            'slot_projection': [{'rep': r, 'product': p, 'case': c, 'runner_s': o.runner, 'wall_display_s': o.wall,
                         'earned': o.earned, 'out_of': o.out_of, 'reward': o.reward, 'timing_gate_historical': o.timing,
                         'receipt_display_matches': o.receipt_display_matches, 'integrity_historical': o.integrity,
                         'meta_has_event_tag': o.optional_event_tag} for (r, p, c), o in sorted(rows.items())],
            'runner_minus_wall_bounds_s': [min(duration_bounds), max(duration_bounds)], 'paired_speed_by_label': cross,
            'clock_disagreements': {tag: clock_comparison(rows, reps) for tag, reps in combo.items()},
            'curves': {tag: {v: val['segments'] for v, val in by_clock.items()} for tag, by_clock in analyses.items()}}


def encode(x):
    if isinstance(x, Q):
        return str(x)
    raise TypeError(type(x).__name__)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo', required=True, type=Path)
    p.add_argument('--summary', action='store_true')
    args = p.parse_args()
    tests = self_test()
    result = calculate(fixed_rows(git_reader(args.repo.resolve(strict=True))))
    result['synthetic_checks'] = tests
    if args.summary:
        result = {k: v for k, v in result.items() if k not in ('curves', 'slot_projection', 'clock_disagreements')}
    print(json.dumps(result, indent=2, sort_keys=True, ensure_ascii=False, default=encode))


if __name__ == '__main__':
    main()
