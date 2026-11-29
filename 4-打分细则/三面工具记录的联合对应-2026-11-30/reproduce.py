#!/usr/bin/env python3
"""Fixed-source census and finite, typed three-surface matching; no capture execution."""
import argparse
from collections import Counter, defaultdict
import hashlib
from itertools import combinations, permutations, product
import json
from pathlib import Path
import re
import subprocess
import sys

PIN_SHA = 'ebd3e564596605d3ebcb75f5575f2e5169e8f7401aaf987e1983cc21661ac8db'
BASE = '24d569b922f40fe20b1357234e8aafc29957eee1'
KEYS = {'groups', 'groups_scope', 'continuation', 'bytes_replay', 'three_surfaces', 'scope'}
ORDER = ('DSH-r1', 'DSH-r2', 'Codex-r1', 'Codex-r2')
EDGES = ('WL', 'LH', 'WH')


def check(ok, message):
    if not ok:
        raise ValueError(message)


def unique_pairs(items):
    seen = {}
    for k, value in items:
        check(k not in seen, 'duplicate JSON member')
        seen[k] = value
    return seen


def decode(raw):
    return json.loads(raw, object_pairs_hook=unique_pairs,
                      parse_constant=lambda word: (_ for _ in ()).throw(ValueError(word)))


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def git(repo, *args):
    return subprocess.run(['git', '--no-replace-objects', '-C', str(repo), *args], check=True,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=6).stdout


def fixed(repo, pinpath):
    manifest = pinpath.read_bytes()
    check(sha(manifest) == PIN_SHA, 'fixed manifest digest mismatch')
    pin = decode(manifest)
    check(pin['commit'] == BASE and set(pin['sources']) == KEYS, 'fixed source roles')
    out = {}
    for k, row in sorted(pin['sources'].items()):
        check(set(row) == {'path', 'object', 'sha256'}, 'fixed pin dimensions')
        actual = git(repo, 'rev-parse', '--verify', f"{BASE}:{row['path']}").decode('ascii').strip()
        check(actual == row['object'], 'fixed path/object mismatch')
        blob = git(repo, 'cat-file', 'blob', actual)
        check(sha(blob) == row['sha256'], 'fixed object digest mismatch')
        out[k] = blob.decode('utf-8', errors='strict')
    return out


def historical(s):
    a, b = decode(s['groups']), decode(s['continuation'])
    check(a['schema'] == 'first-tool-group-derived-v1' and len(a['fields']) == 9, 'fixed old fields')
    check(set(a['slots']) == set(b['slots']) == set(ORDER), 'fixed old roster')
    idx = a['fields'].index('group_value_equal')
    idxc = a['fields'].index('counts_W_H')
    types = ((None, 'unknown'), (False, 'different'), (True, 'same'))
    def tag(x):
        for val, label in types:
            if x is val:
                return label
        raise ValueError('old relation type')
    detail, old, new = [], Counter(), Counter()
    for key, n in zip(ORDER, (1, 1, 1, 2)):
        ax, bx = a['slots'][key], b['slots'][key]
        row, pair = ax['original'], bx['original']
        check(len(row) == len(a['fields']) and all(len(t) == len(row) for t in ax.values()), 'old vector width')
        check(row[idxc] == [n, n] and row[idx] is True and pair['W'] == 'closed' and pair['H'] == 'bound_closed'
              and pair['W_count'] == n and pair['H_counts'] == [n, n]
              and pair['exact_group_membership'] is True and pair['exact_group_args_equal'] is True,
              'fixed source projections do not align')
        check(type(pair['W_count']) is int and all(type(v) is int for v in row[idxc] + pair['H_counts']), 'count must be integer')
        old.update(tag(t[idx]) for k2, t in ax.items() if k2 != 'original')
        new.update(tag(t['exact_group_args_equal']) for k2, t in bx.items() if k2 != 'original')
        detail.append({'profile': 'Chat' if key.startswith('DSH') else 'Responses', 'W_calls': n,
                       'H_calls_results': [n, n], 'WH_membership': True, 'WH_values': True,
                       'WL_candidate_matrix': None, 'LH_candidate_matrix': None})
    for key, terms in {
        'groups_scope': ('五项调用', '2/2 对', '不是第三方核验'),
        'bytes_replay': ('254 / 284', '不是对结果文本', '没有新增运行或改变既有冻结'),
        'three_surfaces': ('各 85 B', '各 255 B', '两条链', '不更新历史评分'),
        'scope': ('G6 联合歧义', '独立第二路上游捕获', 'G8 受控第三方'),
    }.items():
        check(all(t in s[key] for t in terms), f'fixed scope anchors: {key}')
    local_num = sorted(set(int(x) for x in re.findall(r'各 (\d+) B', s['three_surfaces'])))
    check(local_num == [85, 255] and sum(d['W_calls'] for d in detail) == 5, 'original local scope')
    check(dict(old) == {'same': 8, 'different': 4, 'unknown': 25} and sum(new.values()) == 42
          and (b['historical_rows'], b['planned_derivations'], b['post_review_derivations'], b['new_runs']) == (4, 39, 3, 0), 'source case scope')
    return {'paths': len(s), 'fixed_WH_original': detail, 'older_derivatives': dict(old), 'newer_derivatives': dict(new),
            'public_text_local_calls_checked': 5, 'two_published_single_target_three_surface_argument_bytes': local_num,
            'fully_enumerable_original_three_surface_candidate_matrices': 0,
            'new_trials': 0, 'no_original_capture_replay': True}


def field(n, pairs):
    out = 0
    for i, j in pairs:
        check(0 <= i < n and 0 <= j < n, 'matrix position outside domain')
        out |= 1 << (i*n+j)
    return out


def p_mask(p):
    return field(len(p), enumerate(p))


def then(p, q):
    return tuple(q[i] for i in p)


def possible(matrix, masks):
    return tuple(i for i, m in enumerate(masks) if matrix & m == m)


def joint(a, b, c, comb):
    cr = set(c)
    return tuple((p, q, comb[p][q]) for p in a for q in b if comb[p][q] in cr)


def as_state(n):
    return 'none' if not n else 'unique' if n == 1 else 'multiple'


def list_hist(x):
    return [[k, v] for k, v in sorted(x.items())]


def sigweights(n, masks):
    allnear = (1 << n)-1
    required = tuple((allnear << (i*n)) for i in range(n)) + tuple(field(n, ((i, j) for i in range(n))) for j in range(n))
    c = Counter()
    for raw in range(1 << (n*n)):
        sig = possible(raw, masks)
        c[sig, bool(raw), all(raw & part for part in required)] += 1
    return c


def fit_matrices(n):
    ps = tuple(permutations(range(n)))
    ms = list(map(p_mask, ps))
    locations = {p: i for i, p in enumerate(ps)}
    com = tuple(tuple(locations[then(a, b)] for b in ps) for a in ps)
    sigs = sigweights(n, ms)
    count_by_size = Counter()
    unrolled_sigs = Counter()
    for (sig, nonempty, covered), cnt in sigs.items():
        unrolled_sigs[sig] += cnt
        count_by_size[len(sig)] += cnt
        check(not sig or nonempty and covered, 'perfect matching impossible without incident vertices')
    groups = {'all_matrix_triples': Counter(), 'each_has_some_edge': Counter(), 'each_has_no_isolated_vertices': Counter(),
              'each_has_perfect_matching': Counter(), 'each_matching_unique': Counter(),
              'one_or_more_local_matchings_ambiguous_all_feasible': Counter()}
    worlds = Counter()
    loss3 = Counter()
    composition_axes = Counter()
    for (u, f, g), (v, h, i), (w, j, k) in product(sigs, repeat=3):
        multiplicity = sigs[u, f, g] * sigs[v, h, i] * sigs[w, j, k]
        table = joint(u, v, w, com)
        sem = as_state(len(table))
        groups['all_matrix_triples'][sem] += multiplicity
        worlds[len(table)] += multiplicity
        if f and h and j:
            groups['each_has_some_edge'][sem] += multiplicity
        if g and i and k:
            groups['each_has_no_isolated_vertices'][sem] += multiplicity
        if u and v and w:
            groups['each_has_perfect_matching'][sem] += multiplicity
            admissible_pos = [set(x[e] for x in table) for e in range(3)]
            loss = sum(len(z) - len(a) for z, a in zip((u, v, w), admissible_pos))
            loss3[loss] += multiplicity
            composition_axes[bool(table), loss > 0] += multiplicity
            if len(u) == len(v) == len(w) == 1:
                groups['each_matching_unique'][sem] += multiplicity
            else:
                groups['one_or_more_local_matchings_ambiguous_all_feasible'][sem] += multiplicity
    all_count = (1 << (3*n*n))
    check(sum(worlds.values()) == all_count and sum(groups['all_matrix_triples'].values()) == all_count
          and sum(loss3.values()) == sum(groups['each_has_perfect_matching'].values()), 'matrix histogram total')
    check(sum(k*v for k, v in worlds.items()) == len(ps)**2 * (1 << (3*(n*n-n))), 'independent world inclusion identity')
    check(sum(groups['each_has_perfect_matching'].values()) == (sum(cnt for t, cnt in unrolled_sigs.items() if t))**3,
          'local matching marginal cube')
    locals_then_global = {a: {z: xs[z] for z in ('none','unique','multiple')} for a, xs in groups.items()}
    return {'matrix_triples': all_count, 'one_matrix_match_count_hist': list_hist(count_by_size),
            'matching_signature_count': len(unrolled_sigs), 'signature_with_incidence_count': len(sigs),
            'one_matrix_signatures': [[list(sig), cnt] for sig, cnt in sorted(unrolled_sigs.items())],
            'local_vs_joint': locals_then_global, 'joint_worlds_hist': list_hist(worlds),
            'joint_projection_matchings_removed_sum_across_edges_hist_among_all_local_feasible': list_hist(loss3),
            'feasible_triples_with_positive_shrink': composition_axes[True, True],
            'composition_world_inclusion_checksum': sum(k*v for k, v in worlds.items())}


def equal_profile(n):
    values = (('symbol', 'x'), ('symbol', 'y'))
    vs = tuple(product(values, repeat=n))
    ps = tuple(permutations(range(n)))
    masks = list(map(p_mask, ps))
    ids = {p: i for i, p in enumerate(ps)}
    com = tuple(tuple(ids[then(a, b)] for b in ps) for a in ps)
    total, joint_w = Counter(), Counter()
    examples = {}
    for w, l, h in product(vs, repeat=3):
        rows = tuple(field(n, ((i,j) for i,x in enumerate(left) for j,y in enumerate(right) if x == y))
                     for left,right in ((w,l),(l,h),(w,h)))
        loc = tuple(possible(r, masks) for r in rows)
        table = joint(*loc, com)
        mult = len(table)
        check(bool(mult) == all(loc), 'same exact value yields equal equivalence-class multiplicities on all surfaces')
        joint_w[mult] += 1
        total[as_state(mult)] += 1
        if as_state(mult) not in examples:
            examples[as_state(mult)] = [[v for _, v in row] for row in (w,l,h)]
    return {'value_vector_triples': len(vs)**3, 'joint_worlds_hist': list_hist(joint_w),
            'local_possible_equals_joint_possible': True, 'states': {z: total[z] for z in ('none','unique','multiple')},
            'examples': examples}


def anchor_coords(n):
    return tuple((e, j) for e in range(3) for j in range(n))


def flatten(n):
    ps = tuple(permutations(range(n)))
    return tuple(a+b+then(a,b) for a in ps for b in ps)


def anchoring(n):
    xs = flatten(n)
    coords = anchor_coords(n)
    rows, need_by_pattern, count_by_budget = [], {}, Counter()
    minima = []
    for k in range(len(coords)+1):
        for idx in combinations(range(len(coords)), k):
            lookup = Counter(tuple(a[j] for j in idx) for a in xs)
            bins = Counter(lookup.values())
            occupancy = tuple(sum(i//n == e for i in idx) for e in range(3))
            pat = sum(v>0 for v in occupancy)
            guaranteed = max(bins) == 1
            if guaranteed:
                count_by_budget[k] += 1
                if pat not in need_by_pattern:
                    need_by_pattern[pat] = [k, 0]
                if k == need_by_pattern[pat][0]:
                    need_by_pattern[pat][1] += 1
                if not minima or len(minima[0]) == k:
                    minima.append(idx)
            rows.append({'positions': [EDGES[i//n]+str(i%n) for i in idx], 'edge_anchor_counts': occupancy,
                         'partition_count': len(lookup), 'worlds_per_observation_hist': list_hist(bins),
                         'partition_mass': sum(x*y for x, y in bins.items()), 'min_compatible': min(bins),
                         'max_compatible': max(bins), 'fixed_position_guaranteed': guaranteed})
            check(sum(x*y for x,y in bins.items()) == len(xs), 'anchor partition mass')
    check(len(rows) == 1<<(3*n) and len(xs) == len(set(xs)), 'anchor support')
    pin = lambda idx: [EDGES[i//n]+str(i%n) for i in idx]
    return {'worlds': len(xs), 'min_guaranteed': len(minima[0]), 'all_minimum_supports': [pin(t) for t in minima],
            'guaranteed_number_by_budget': list_hist(count_by_budget),
            'minimum_and_number_by_nonzero_edges': {str(e): need_by_pattern.get(e) for e in range(1,4)}, 'supports': rows}


def state_of(number, matrices, admissible, cover=True):
    ps = tuple(permutations(range(number)))
    ms = list(map(p_mask, ps))
    ids = {p:i for i,p in enumerate(ps)}
    com = tuple(tuple(ids[then(a,b)] for b in ps) for a in ps)
    check(type(admissible) is tuple and len(admissible) == 3 and len(matrices) == 3 and
          all(isinstance(x,str) and x in ('closed','missing','unbound') for x in admissible), 'invalid scope flags')
    for m in matrices:
        check(type(m) is int and 0<=m<1<<(number*number), 'typed matrix')
    loc = [possible(m, ms) if t=='closed' and cover else None for m,t in zip(matrices,admissible)]
    known = [None if p is None else len(p) for p in loc]
    if not cover or not all(x is not None for x in loc):
        state = 'none' if 0 in known else 'unknown'
        return {'state': state, 'local_match_counts': known, 'joint_matching_count': 0 if state=='none' else None,
                'joint_worlds': [] if state=='none' else None}
    table = joint(*loc, com)
    return {'state': as_state(len(table)), 'local_match_counts': known, 'joint_matching_count':len(table),
            'joint_worlds': [[ps[p],ps[q],ps[r]] for p,q,r in table]}


def convert_labels(raw, n, old_to_new_a, old_to_new_b):
    return field(n,((old_to_new_a[i],old_to_new_b[j]) for i in range(n) for j in range(n) if raw & (1 << (i*n+j))))


def controls():
    id2, sw2 = map(p_mask, ((0,1),(1,0)))
    closed = ('closed',)*3
    p,q = (1,2,0),(1,0,2)
    correct, reversed_ = then(p,q),then(q,p)
    all2 = (1<<4)-1
    x = (id2,id2,sw2)
    z = (all2,id2,sw2)
    strong = state_of(2,x,closed)
    weaker = state_of(2,z,closed)
    unknown = state_of(2,x,('closed','closed','unbound'))
    incomplete = state_of(2,x,closed,False)
    local_bad = state_of(2,(0, id2, sw2),('closed','closed','missing'))
    unresolved = state_of(2,(0, id2, sw2),('missing','closed','closed'))
    source = (p_mask(p),p_mask(q),p_mask(correct))
    s1 = state_of(3,source,closed)
    s2 = state_of(3,(source[0],source[1],p_mask(reversed_)),closed)
    wg,lg,hg = (2,0,1),(1,0,2),(0,2,1)
    remap = (convert_labels(source[0],3,wg,lg),convert_labels(source[1],3,lg,hg),convert_labels(source[2],3,wg,hg))
    recheck = state_of(3,remap,closed)
    cand = flatten(2)
    honest = [x for x in cand if (x[0],x[2]) == (0,0)]
    incorrect_but_feasible = [x for x in cand if (x[0],x[2]) == (1,0)]
    check(strong['state']=='none' and strong['local_match_counts']==[1,1,1], 'distinct local unique triangle contradiction')
    check(weaker['state']=='unique' and weaker['local_match_counts']==[2,1,1]
          and then((0,1),(0,1))!=(1,0) and weaker['joint_worlds'][0][0] == (1,0), 'lexicographic local selector is insufficient')
    check(unknown['state']=='unknown' and incomplete['state']=='unknown' and local_bad['state']=='none'
          and unresolved['state']=='unknown', 'absence differs from empty constrained edge')
    check(correct!=reversed_ and s1['state']=='unique' and s2['state']=='none' and recheck['state']=='unique'
          and s1['joint_worlds']!=recheck['joint_worlds'], 'composition order and relabel invariance')
    check(len(honest)==len(incorrect_but_feasible)==1 and honest[0]!=incorrect_but_feasible[0], 'false but internally coherent witness')
    return {'all_local_unique_none': strong, 'localized_ambiguous_joint_unique': weaker, 'same_masks_direct_unbound': unknown,
            'same_masks_denominator_unknown': incomplete, 'closed_edge_conflict_even_with_gap': local_bad, 'gap_not_closed_empty': unresolved,
            'noncommuting': {'correct':s1,'reversed':s2,'relabeled':recheck},
            'wrong_anchor_in_assumed_truth_world': {'honest':honest[0], 'incorrect_still_fits':incorrect_but_feasible[0]}}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo', type=Path, default=Path.cwd())
    p.add_argument('--manifest', type=Path, default=Path(__file__).with_name('pins.json'))
    a = p.parse_args()
    try:
        out = {'historical_scope': historical(fixed(a.repo,a.manifest)),
               'matrix_study': {str(n):fit_matrices(n) for n in (1,2,3)},
               'shared_typed_value_study': {str(n):equal_profile(n) for n in (1,2,3)},
               'independent_position_anchor_study': {str(n):anchoring(n) for n in (2,3)},
               'synthetic_controls':controls(),
               'scope': {'synthetics_not_trials':True, 'different_views_not_independent_devices':True,
                         'historical_execution_and_producer_identity': 'unknown', 'frozen_gate_changed':False}}
    except (OSError,ValueError,KeyError,IndexError,TypeError,subprocess.SubprocessError) as e:
        print(f'projection refused: {type(e).__name__}: {e}', file=sys.stderr)
        return 2
    print(json.dumps(out, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__=='__main__':
    sys.exit(main())
