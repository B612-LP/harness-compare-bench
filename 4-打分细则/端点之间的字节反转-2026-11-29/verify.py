#!/usr/bin/env python3
"""Replay fixed public request widths across all anchor-constrained index merges."""
from collections import Counter
from hashlib import sha1
from itertools import product
from pathlib import Path
import argparse
import json
import os
import subprocess

COMMIT = '2297074a0db904e71bb03bb0fa645ebd6b332cd9'
PATH = '4-打分细则/端点支持与请求字节-2026-11-23/evidence.json'
BLOB = '5958cdbe6a147ee919acd9646e790db89348a082'
LABELS = ('E0', 'E1', 'E2', 'E3')
METRICS = ('raw', 'without_dsl')
CELLS = ('dsl', 'history', 'other_values', 'raw', 'syntax', 'without_dsl')
FAMILIES = {'single_advance': ((1, 0), (0, 1)), 'with_joint_index_advance': ((1, 0), (0, 1), (1, 1))}


def need(condition, why):
    if not condition:
        raise ValueError(why)


def read_evidence(repo):
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_NO_LAZY_FETCH='1', GIT_OPTIONAL_LOCKS='0', GIT_ALLOW_PROTOCOL='',
               GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull)
    def git(*argv):
        return subprocess.check_output(['git', '--no-pager', '--no-replace-objects', '-C', str(repo),
                                        '-c', 'protocol.allow=never', *argv], env=env, timeout=10)
    spec = f'{COMMIT}:{PATH}'
    need(git('rev-parse', '--verify', spec).decode().strip() == BLOB, 'unexpected evidence object identity')
    raw = git('show', spec)
    need(sha1(f'blob {len(raw)}\0'.encode() + raw).hexdigest() == BLOB, 'evidence byte check failed')
    return json.loads(raw)


def positive_int(x):
    return type(x) is int and x > 0


def cumulative(widths):
    out = [0]
    for x in widths:
        out.append(out[-1] + x)
    return out


def extract(doc):
    data = {}; assigned = set()
    for packet in doc['packets']:
        key = (packet['ring'], packet['run'], packet['req'])
        m = packet['metrics']
        need(key not in data and positive_int(key[2]) and set(m) == set(CELLS), 'invalid packet record')
        need(all(type(v) is int and v >= 0 for v in m.values()) and
             all(positive_int(m[k]) for k in METRICS) and
             m['raw'] == m['dsl'] + m['history'] + m['other_values'] + m['syntax'], 'bad counted width')
        data[key] = m
    need(len(data) == 65 and Counter(k[0] for k in data) == {'R52': 26, 'R53': 12, 'R38': 23, 'R77': 4}, 'packet scope')
    runs = {}; lengths = [0, 0]; unanchored = 0
    for run in doc['runs']:
        k = (run['ring'], run['run'])
        ma, ti = run['ma'], run['title']
        need(k not in runs and ma and all(positive_int(n) for n in ma+ti) and ma == sorted(set(ma)) and
             ti == sorted(set(ti)) and set(ma).isdisjoint(ti), 'invalid main/title order')
        need(set(run['ms']) == {str(n) for n in ma+ti}, 'incomplete recorded widths')
        for n in ma+ti:
            packet_key = (*k, n)
            need(packet_key not in assigned and data[packet_key] == run['ms'][str(n)], 'main/title packet binding')
            assigned.add(packet_key)
        lengths[0] += len(ma); lengths[1] += len(ti)
        counts = {m: cumulative([data[(*k, n)][m] for n in ma]) for m in CELLS}
        ends = {}
        for label in LABELS:
            n = run['ends'][label]
            if n is None:
                need(run['cum'][label] is None, 'missing ordinal but claimed prefix')
                unanchored += (label == 'E1')
                continue
            need(n in ma, 'non-main endpoint')
            ends[label] = ma.index(n)+1
            need(run['cum'][label] == {m: values[ends[label]] for m, values in counts.items()}, 'inconsistent endpoint total')
        need(ends['E0'] == 1 and ends['E3'] == len(ma) and
             list(ends.values()) == sorted(ends.values()), 'invalid endpoint ordinals')
        runs[k] = (ends, counts)
    need(assigned == set(data) and lengths == [52, 13] and len(runs) == 18 and unanchored == 1, 'run coverage')
    out = []; used_runs = set(); used_edges = set(); labels_seen = Counter()
    for pair in doc['pairs']:
        ring = pair['ring']
        a, b = (ring, pair['a']), (ring, pair['b'])
        need(a != b and (a, b) not in used_edges, 'duplicate comparison edge')
        used_edges.add((a, b)); used_runs.update((a, b)); labels_seen[ring] += 1
        e, ac = runs[a]; f, bc = runs[b]
        anchors = tuple((e[label], f[label]) for label in LABELS)
        need(set(pair['points']) == set(LABELS), 'comparison endpoint list')
        for label, (i, j) in zip(LABELS, anchors):
            old = pair['points'][label]
            need(old['common_n'] == min(i, j) and all(old['components'][m]['delta'] == bc[m][j]-ac[m][i] for m in CELLS),
                 'comparison edge does not match rebuilt prefixes')
        out.append((f'{ring}-{labels_seen[ring]}', anchors, {m: (ac[m], bc[m]) for m in METRICS}))
    need(len(out) == len(used_runs) == 14 and labels_seen == {'R52': 4, 'R53': 6, 'R38': 4}, 'fixed edge scope')
    return out


def fits(here, end):
    return here[0] <= end[0] and here[1] <= end[1]


def add(here, move):
    return (here[0]+move[0], here[1]+move[1])


def segment_paths(first, last, moves):
    if first == last:
        return [(first,)]
    paths = []
    for move in moves:
        nxt = add(first, move)
        if fits(nxt, last):
            paths += [(first, *tail) for tail in segment_paths(nxt, last, moves)]
    return paths


def segment_count(first, last, moves):
    # Independent forward recurrence to check that the enumeration missed no path.
    counts = {first: 1}
    for i in range(first[0], last[0]+1):
        for j in range(first[1], last[1]+1):
            for move in moves:
                nxt = add((i, j), move)
                if fits(nxt, last):
                    counts[nxt] = counts.get(nxt, 0) + counts.get((i, j), 0)
    return counts[last]


def merged_paths(anchors, moves):
    segments = list(zip(anchors, anchors[1:]))
    parts = [segment_paths(a, b, moves) for a, b in segments]
    out = [(anchors[0], *(pos for shape in mix for pos in shape[1:])) for mix in product(*parts)]
    counts = 1
    for a, b in segments:
        counts *= segment_count(a, b, moves)
    need(counts == len(out) == len(set(out)), 'path completeness defect')
    return out


def stage_at(pos, anchors):
    for k, bound in enumerate(anchors):
        if pos == bound:
            return LABELS[k]
        if fits(pos, bound):
            need(k > 0, 'invalid early position')
            return f'{LABELS[k-1]}..{LABELS[k]}'
    raise ValueError('position outside final anchor')


def classify(path, anchors, ac, bc):
    signed = [bc[j]-ac[i] for i, j in path]
    e1, e2 = (path.index(anchors[k]) for k in (1, 2))
    yes = [i for i, d in enumerate(signed) if d > 0]
    first = path[yes[0]] if yes else None
    fact_arms = sum(a >= b for a, b in zip(first, anchors[2])) if first is not None else None
    return {'strict_pos_count_entries': sum(d > 0 and (i == 0 or signed[i-1] <= 0) for i, d in enumerate(signed)),
            'starts_positive_at_E0': signed[0] > 0, 'ever_ties': 0 in signed,
            'ever_positive_before_E1': any(d > 0 for d in signed[:e1]),
            'earlier_positive_erased_by_negative_E1': signed[e1] < 0 and any(d > 0 for d in signed[:e1]),
            'positive_between_E1_E2_excluding_anchors': any(d > 0 for d in signed[e1+1:e2]),
            'ever_nonpositive_after_E2': any(d <= 0 for d in signed[e2+1:]),
            'ever_negative_after_E2': any(d < 0 for d in signed[e2+1:]),
            'first_stage': stage_at(first, anchors) if first is not None else 'none',
            'fact_arms_at_first_positive': str(fact_arms) if fact_arms is not None else 'none',
            'first_cell': first, 'signed': signed}


BINARY = ('starts_positive_at_E0', 'ever_ties', 'ever_positive_before_E1', 'earlier_positive_erased_by_negative_E1',
          'positive_between_E1_E2_excluding_anchors', 'ever_nonpositive_after_E2', 'ever_negative_after_E2')


def equal_index_path(first, last):
    here = first
    path = [here]
    while here != last:
        here = add(here, tuple(int(v < u) for v, u in zip(here,last)))
        path.append(here)
    return tuple(path)


def second_main_order(path):
    reached = [next((idx for idx, ij in enumerate(path) if ij[side] >= 2), None) for side in (0,1)]
    if None in reached:
        return 'missing'
    return 'a_first' if reached[0] < reached[1] else ('b_first' if reached[1] < reached[0] else 'joint_index')


def packed_case(path, row):
    return {'cells': path, 'delta': row['signed'], 'first_stage': row['first_stage']}


def summarize(paths, anchors, ac, bc):
    data = [classify(p, anchors, ac, bc) for p in paths]
    levels = sorted(set(d['strict_pos_count_entries'] for d in data))
    n = len(paths)
    def kind(p):
        return 'all' if p == n else ('some' if p else 'none')
    counts = {key: sum(row[key] for row in data) for key in BINARY}
    stages = Counter(d['first_stage'] for d in data)
    seen = {}
    by_second_order = {}
    for p, d in zip(paths, data):
        seen.setdefault(d['first_stage'], packed_case(p, d))
        order = by_second_order.setdefault(second_main_order(p), {'paths': 0, 'positive_before_E1': 0})
        order['paths'] += 1
        order['positive_before_E1'] += d['ever_positive_before_E1']
    hits = [d['first_cell'] for d in data if d['first_cell'] is not None]
    return {'n_paths': n, 'true_count': counts, 'applies': {k: kind(v) for k, v in counts.items()},
            'second_main_order_vs_early_positive': by_second_order,
            'first_positive_stage_counts': dict(stages), 'positive_entry_counts': dict(Counter(str(d['strict_pos_count_entries']) for d in data)),
            'first_positive_fact_arm_counts': dict(Counter(d['fact_arms_at_first_positive'] for d in data)),
            'earliest_pos_cells': sorted(set(hits)), 'representative_by_stage': seen,
            'max_entries_witness': next(packed_case(p, d) for p, d in zip(paths, data) if d['strict_pos_count_entries'] == levels[-1])}, data


def run_pairs(edges):
    rows = []
    for alias, anchors, values in edges:
        direct = equal_index_path(anchors[0], anchors[-1])
        valid_direct = all(k in direct for k in anchors)
        r = {'edge': alias, 'anchors': dict(zip(LABELS, anchors)),
             'widths_by_endpoints': {m: [[a[i], b[j]] for i,j in anchors] for m,(a,b) in values.items()},
             'end_delta': {m: [b[j]-a[i] for i,j in anchors] for m,(a,b) in values.items()}, 'families': {},
             'equal_main_indices_until_one_end': {m: packed_case(direct, classify(direct, anchors, a, b))
                                                  for m,(a,b) in values.items()} if valid_direct else None}
        for family, moves in FAMILIES.items():
            paths = merged_paths(anchors, moves)
            view = {}; diary = {}
            for metric, (ac, bc) in values.items():
                view[metric], diary[metric] = summarize(paths, anchors, ac, bc)
            aligned = list(zip(*(diary[m] for m in METRICS)))
            r['families'][family] = {**view,
                'same_path_different_first_stage': sum(a['first_stage'] != b['first_stage'] for a,b in aligned),
                'same_path_different_first_cell': sum(a['first_cell'] != b['first_cell'] for a,b in aligned)}
        rows.append(r)
    aggr = {}
    for family in FAMILIES:
        aggr[family] = {m: {
            'total_paths': sum(r['families'][family][m]['n_paths'] for r in rows),
            'edge_applies': {key: dict(Counter(r['families'][family][m]['applies'][key] for r in rows)) for key in BINARY},
            'edge_has_multiple_first_positive_stages': sum(len(r['families'][family][m]['first_positive_stage_counts']) > 1 for r in rows),
            'edge_has_multiple_first_positive_cells': sum(len(r['families'][family][m]['earliest_pos_cells']) > 1 for r in rows),
            'edge_can_have_n_entries': {k: sum(k in r['families'][family][m]['positive_entry_counts'] for r in rows)
                                        for k in sorted({k for r in rows for k in r['families'][family][m]['positive_entry_counts']}, key=int)}
        } for m in METRICS}
        for key in ('same_path_different_first_stage', 'same_path_different_first_cell'):
            aggr[family]['edges_with_'+key] = sum(r['families'][family][key] > 0 for r in rows)
    return {'commit': COMMIT, 'blob': BLOB, 'scenarios': 18, 'compared_scenarios': 14, 'packet_counts_main_title': [52, 13],
            'pairs': rows, 'aggregate': aggr}


def self_test():
    first = (1,1); last = (2,2); anchors = (first, last, last, last)
    f = merged_paths(anchors, FAMILIES['single_advance']); g = merged_paths(anchors, FAMILIES['with_joint_index_advance'])
    need(len(f) == 2 and len(g) == 3, 'joint index control')
    pairs = [(p, classify(p, anchors, [0,10,19], [0,10,21])) for p in g]
    need(sorted(d['signed'] for p,d in pairs) == [[0,-9,2], [0,2], [0,11,2]], 'fixed widths can have distinct prefixes')
    anchors = ((1,1),(2,2),(3,3),(3,3))
    p = ((1,1),(1,2),(2,2),(3,2),(3,3)); q = ((1,1),(2,2),(3,3))
    a, b = [0,10,24,33], [0,10,20,40]
    x, y = (classify(k, anchors, a,b) for k in (p,q))
    need(x['signed'] == [0,10,-4,-13,7] and y['signed'] == [0,-4,7] and
         x['earlier_positive_erased_by_negative_E1'] and not y['earlier_positive_erased_by_negative_E1'], 'crossback near control')
    for i, j in product(range(4), repeat=2):
        for moves in FAMILIES.values():
            need(len(segment_paths((0,0),(i,j),moves)) == segment_count((0,0),(i,j),moves), 'simple path counts')


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo', type=Path, default=Path.cwd())
    opt = p.parse_args()
    self_test()
    ans = run_pairs(extract(read_evidence(opt.repo)))
    d = [r['end_delta']['raw'] for r in ans['pairs']]
    need(sum(v[1]<0 for v in d) == 13 and sum(v[1]>0 for v in d) == 1 and all(v[2]>0 for v in d) and
         (min(v[2] for v in d), max(v[2] for v in d)) == (6551, 61736), 'existing headline did not reproduce')
    print(json.dumps(ans, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
