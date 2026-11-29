#!/usr/bin/env python3
"""Enumerate finite anonymous equivalence data compatible with two published margins."""
from collections import Counter
from functools import lru_cache
from hashlib import sha256
from itertools import combinations, permutations
from math import comb
from pathlib import Path
from subprocess import check_output
import json

REV = '0898c9f881a629bcdb7603f182b4a4b00dc74ace'
PINS = (
    ('4-打分细则/同首包全配对敏感性-2026-11-29/README.md',
     '720750aca81eb687afbe085e2602be1df0913231', 2967,
     '30d3aeb34899c84f315e9707d5bbc61c8703f8ce0baadf3eda35b581891da817'),
    ('5-评测报告/同一正文类的全部首响应-2026-11-23/README.md',
     '4020e9579503f3f004ed658016965d219ebe82fb', 1932,
     'ce6d7c3d571031663c1d1c9d5c8da75d0431cb3973c45bbf0781c02708b7f898'),
)
EDGES = tuple(combinations(range(12), 2))
CROSS = tuple((i, j) for i in range(6) for j in range(6, 12))
CROSS_INDEX = {edge: i for i, edge in enumerate(CROSS)}
PERMS = tuple(sum(1 << CROSS_INDEX[(a,b)] for a,b in enumerate(p))
              for p in permutations(range(6, 12)))


def need(p, message):
    if not p:
        raise ValueError(message)


def size(bits):
    return bin(bits).count('1')


def hist(collection):
    return dict(sorted(Counter(collection).items()))


def verify_sources():
    root = Path(check_output(['git','rev-parse','--show-toplevel'], timeout=5).decode().strip())
    texts = []
    for path, oid, length, digest in PINS:
        raw = check_output(['git','--no-replace-objects','ls-tree','--full-tree','-z',REV,'--',path], cwd=root, timeout=5)
        expected = f'100644 blob {oid}\t{path}\0'.encode()
        need(raw == expected, 'pinned source path does not match')
        b = check_output(['git','--no-replace-objects','cat-file','blob',oid], cwd=root, timeout=5)
        need((len(b),sha256(b).hexdigest()) == (length,digest), 'source integrity failure')
        texts.append(b.decode('utf-8','strict'))
    first, other = texts
    for line in ('| 可见思考 | 3/3/0 | 15/15/0 | 37/29/0 | 3/3/0 |',
                 '| SSE 派发类型序列（含心跳） | 3/3/0 | 15/15/0 | 37/29/0 | 3/3/0 |',
                 '各有一臂内部 15 条全同，另一臂 4 同 11 异'):
        need(line in first, 'marginal statement not found')
    need('恰好分成相同的 9、2、1 三类' in other, 'separate empirical record not found')


def partitions():
    rows = []
    for arm in (0,1):
        pure = set(range(6*arm,6*arm+6))
        mixed = set(range(12)) - pure
        for majority in combinations(sorted(mixed),3):
            tail = mixed - set(majority)
            for minor in combinations(sorted(tail),2):
                classes = (pure | set(majority), set(minor), tail - set(minor))
                labels = tuple(next(i for i,g in enumerate(classes) if v in g) for v in range(12))
                equal = lambda pair: labels[pair[0]] == labels[pair[1]]
                all_bits = sum(1<<i for i,e in enumerate(EDGES) if equal(e))
                cross = sum(1<<i for i,e in enumerate(CROSS) if equal(e))
                need(tuple(map(len,classes)) == (9,2,1) and size(all_bits)==37, 'wrong global margin')
                need(sum(equal((a,a+6)) for a in range(6)) == 3 and size(cross)==18, 'wrong cross margin')
                inside = sorted(sum(equal(e) for e in EDGES if all(v//6==j for v in e)) for j in (0,1))
                need(inside == [4,15] and all(size(cross & m)==3 for m in PERMS), 'wrong full margin')
                rows.append((arm,labels,all_bits,cross))
    need(len(rows)==len(set(r[2] for r in rows))==120, 'wrong candidate count')
    return rows


@lru_cache(maxsize=None)
def cross_hist(c1,c2):
    b = c1 & c2
    return tuple(sorted(Counter(size(b & m) for m in PERMS).items()))


def edge_table(same_in_both):
    return (same_in_both,37-same_in_both,37-same_in_both,same_in_both-8)


def summarize(rows):
    cols = {k:dict(glob=Counter(), cross=Counter(), fixed=Counter(), extremes={}, joint=Counter())
            for k in ('same_constant_arm','opposite_constant_arms')}
    diag = sum(1<<CROSS_INDEX[(a,a+6)] for a in range(6))
    for a,x,e,c in rows:
        for b,y,f,d in rows:
            kind = 'same_constant_arm' if a==b else 'opposite_constant_arms'
            s = cols[kind]
            i, j, l = (size(e&f), size(c&d), size(c&d&diag))
            count_h = cross_hist(c,d)
            s['glob'][i] += 1
            s['cross'][j] += 1
            s['fixed'][l] += 1
            s['joint'][count_h] += 1
            s['extremes'].setdefault(i,(x,y))
    out = {}
    for k, s in cols.items():
        I = sorted(s['glob'])
        out[k] = dict(worlds=sum(s['glob'].values()),
                      global_joint_rows=[dict(joint=edge_table(i),worlds=s['glob'][i]) for i in I],
                      distinct_edge_counts=sorted(74-2*i for i in I),
                      cross_coequal_histogram=dict(sorted(s['cross'].items())),
                      fixed_matching_coequal_histogram=dict(sorted(s['fixed'].items())),
                      per_world_matching_histograms=[dict(coequal_to_matching_count=h,worlds=n)
                                                     for h,n in sorted(s['joint'].items())],
                      extrema=[dict(coequal=i,two_abstract_partitions=s['extremes'][i]) for i in (I[0],I[-1])])
        need(sum(s['cross'].values()) == sum(s['fixed'].values()) == sum(s['joint'].values()) == out[k]['worlds'], 'inconsistent rows')
        need(all(sum(v for _,v in h)==720 for h in s['joint']), 'bad matching histogram')
    need(sum(r['worlds'] for r in out.values())==120**2, 'paired worlds missing')
    return out


def near_miss(rows):
    left = (0,0,0,1,1,2) + (0,)*6
    right = (0,0,0,1,2,1) + (0,)*6
    candidates = {r[1]: r[2:] for r in rows}
    a,c = candidates[left]
    b,d = candidates[right]
    chosen = [(0,6),(1,7),(2,8),(9,10)]
    shared = sum(1 << EDGES.index(e) for e in chosen)
    survivors = Counter(r[0] for r in rows if r[2] & shared == shared)
    need(c == d and a != b and a & b & shared == shared, 'invalid near miss')
    need(cross_hist(c,d) == ((3,720),) and edge_table(size(a&b))==(36,1,1,28), 'near miss wrong table')
    return {'shared_positive_edges': chosen, 'single_axis_candidates_by_arm': [survivors[0],survivors[1]],
            'same_cross_edges': 36, 'coequal_per_match':3, 'joint':edge_table(size(a&b))}


def certificates(rows):
    # Restrict by shared positives; the true orientation always has an eligible world.
    actual = rows[0]
    masks = [sum(1<<j for j,r in enumerate(rows) if (r[2]>>i)&1) for i in range(66)]
    arms = [sum(1<<j for j,r in enumerate(rows) if r[0]==a) for a in (0,1)]
    eligible = [i for i in range(66) if (actual[2]>>i)&1]
    out = {key:{'steps':[]} for key in ('known_common_arm','hidden_common_arm','independent_directions')}
    for n in range(6):
        active = [k for k,v in out.items() if 'minimum_witness_edges' not in v]
        successes, witnesses = Counter(), {}
        for chosen in combinations(eligible,n):
            bound = arms[0] | arms[1]
            for i in chosen:
                bound &= masks[i]
            a,b = (size(bound & t) for t in arms)
            need(a>=1, 'true certificate rejected its source')
            for k, ok in (('known_common_arm',a==1),('hidden_common_arm',a==1 and b<=1),
                          ('independent_directions',a==1 and b==0)):
                if k in active and ok:
                    successes[k] += 1
                    witnesses.setdefault(k,tuple(EDGES[i] for i in chosen))
        for k in active:
            out[k]['steps'].append(dict(witness_edges=n,tested=comb(37,n),certifies_equal=successes[k]))
            if successes[k]:
                out[k]['minimum_witness_edges']=n
                out[k]['one_synthetic_witness']=witnesses[k]
    need([(v.get('minimum_witness_edges'),v['steps'][-1]['certifies_equal']) for v in out.values()]==
         [(3,3),(5,1980),(5,1620)], 'certificate census differs')
    return out


if __name__ == '__main__':
    verify_sources()
    rows = partitions()
    print(json.dumps(dict(single_axis_worlds=len(rows), per_constant_arm=hist(r[0] for r in rows),
                          labelled_subsets_are_synthetic=True,
                          comparisons=summarize(rows),
                          certificates=certificates(rows),
                                        restricted_near_miss=near_miss(rows)),
                     sort_keys=True, indent=2, allow_nan=False))