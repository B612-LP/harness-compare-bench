#!/usr/bin/env python3
"""Recount joint cumulative and per-request capacity for fixed public prefixes."""
import argparse
from collections import Counter
from hashlib import sha1
from itertools import product
import json
import os
from pathlib import Path
import subprocess

COMMIT = '2297074a0db904e71bb03bb0fa645ebd6b332cd9'
ROOT = '4-打分细则/'
EVIDENCE = ROOT + '端点支持与请求字节-2026-11-23/evidence.json'
OLD = ROOT + '共同请求字节上限-2026-11-29/README.md'
PINS = {EVIDENCE: '5958cdbe6a147ee919acd9646e790db89348a082',
        OLD: 'eee19add233544e7be52d89a8ab3ad751f702231'}
METRICS = ('raw', 'without_dsl')
LABELS = ('E0', 'E1', 'E2', 'E3')
GROUP_SIZES = {'R52': 4, 'R53': 6, 'R38': 4}
SIDES = ('a', 'b')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def read_pins(repo):
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_NO_LAZY_FETCH='1', GIT_ALLOW_PROTOCOL='', GIT_OPTIONAL_LOCKS='0',
               GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull)
    out = {}
    for path, pin in PINS.items():
        opts = ['git', '--no-pager', '--no-replace-objects', '-C', str(repo), '-c', 'protocol.allow=never']
        spec = f'{COMMIT}:{path}'
        require(subprocess.check_output([*opts, 'rev-parse', '--verify', spec], env=env, timeout=15).decode().strip() == pin,
                'unexpected pinned path object')
        raw = subprocess.check_output([*opts, 'cat-file', 'blob', spec], env=env, timeout=15)
        require(sha1(f'blob {len(raw)}\x00'.encode() + raw).hexdigest() == pin, 'unexpected pinned bytes')
        out[path] = raw
    prior = out[OLD].decode()
    require('[127582, 134133)' in prior and '[96203, 98126)' in prior, 'prior anchor mismatch')
    return json.loads(out[EVIDENCE])


def positive(n):
    return type(n) is int and n > 0


def demands(widths):
    require(all(positive(w) for w in widths), 'main request width is not a positive integer')
    stack = [(0, 0)]
    for w in widths:
        old_sum, old_max = stack[-1]
        stack.append((old_sum + w, max(old_max, w)))
    return stack


def peak_bounds(ordinal_totals):
    """Sharp integer partition bounds, conditioned only on these known ends."""
    result = {}
    prev_i = prev_s = low = high = 0
    for i, s in ordinal_totals:
        m, w = i - prev_i, s - prev_s
        require(m > 0 and w >= m, 'fixed summary cannot consist of positive widths')
        low = max(low, (w + m - 1) // m)
        high = max(high, w - m + 1)
        result[i] = (low, high)
        prev_i, prev_s = i, s
    return result


def extract(source):
    declared = {}
    for p in source['packets']:
        key = (p['ring'], p['run'], p['req'])
        m = p['metrics']
        require(positive(key[-1]) and key not in declared and all(positive(m[k]) for k in METRICS) and
                m['without_dsl'] <= m['raw'], 'bad request width or packet key')
        declared[key] = m
    used = set()
    runs = {}
    main_count = title_count = 0
    for run in source['runs']:
        rk = (run['ring'], run['run'])
        main, title = run['ma'], run['title']
        require(rk not in runs and main and all(positive(i) for i in main + title) and main == sorted(set(main)) and
                title == sorted(set(title)) and set(main).isdisjoint(title) and set(run['ms']) == {str(i) for i in main+title},
                'bad main/title order or ledger')
        for i in main + title:
            k = (*rk, i)
            require(k not in used and declared.get(k) == run['ms'][str(i)], 'packet is not bound by both projections')
            used.add(k)
        main_count += len(main)
        title_count += len(title)
        labels = {k: run['ends'][k] for k in LABELS}
        ords = {k: main.index(i)+1 for k, i in labels.items() if i is not None}
        require(ords['E0'] == 1 and ords['E3'] == len(main) and list(ords.values()) == sorted(ords.values()),
                'endpoint is not a monotone visible main prefix')
        rec = {m: {} for m in METRICS}
        for m in METRICS:
            req = demands([declared[(*rk, i)][m] for i in main])
            bounds = peak_bounds(sorted({(i, req[i][0]) for i in ords.values()}))
            for label in LABELS:
                val = run['cum'][label]
                if label not in ords:
                    require(val is None, 'missing ordinal with claimed cumulative evidence')
                    rec[m][label] = None
                    continue
                i = ords[label]
                v = req[i]
                lo, hi = bounds[i]
                require(val[m] == v[0] and lo <= v[1] <= hi, 'pinned endpoint sum or attainable peak mismatch')
                rec[m][label] = {'main_prefix': i, 'demand': v, 'summary_peak_bounds': (lo, hi)}
        runs[rk] = rec
    require(used == set(declared) and (len(runs), main_count, title_count) == (18,52,13), 'wrong base population')
    require(sum(r['raw'][e] is None for r in runs.values() for e in LABELS) == 1 and
            sum(r['raw']['E1'] is None for r in runs.values()) == 1, 'unexpected unanchored scope')
    edges = []
    group_counter = Counter()
    seen = set()
    for x in source['pairs']:
        group = x['ring']
        a, b = ((group, x[s]) for s in SIDES)
        require(a != b and (a,b) not in seen, 'duplicate edge')
        seen.add((a,b))
        group_counter[group] += 1
        values = {m: {} for m in METRICS}
        for m, label in product(METRICS, LABELS):
            ar, br = runs[a][m][label], runs[b][m][label]
            require(ar is not None and br is not None, 'paired endpoint is not known')
            require(x['points'][label]['components'][m]['delta'] == br['demand'][0]-ar['demand'][0],
                    'historic cumulative delta disagrees')
            values[m][label] = [ar, br]
        edges.append({'edge': f'{group}-{group_counter[group]}', 'group': group,
                      'values': values, 'local_keys': (a,b)})
    require(group_counter == GROUP_SIZES and len({rk for e in seen for rk in e}) == 14, 'wrong edge population')
    return runs, edges, (main_count,title_count)


def fits(demand, capacity):
    return all(x <= y for x,y in zip(demand,capacity))


def sign(n):
    return (n > 0) - (n < 0)


def shape(a, b):
    sd, sp = (sign(x-y) for x,y in zip(b,a))
    return {'delta_b_minus_a': (sd,sp), 'relation': ('crossed' if sd*sp < 0 else 'same' if sd == sp == 0
                                                   else 'a_weakly_smaller' if sd>=0 and sp>=0 else 'b_weakly_smaller')}


def bands(values):
    b = sorted(set(values) | {0})
    return list(zip(b,b[1:]+[None]))


def cells(rows, mask='joint'):
    caps = [bands(p[a] for row in rows for p in row[:2]) for a in (0,1)]
    require(mask in ('joint', 'cumulative', 'peak'), 'unexpected capacity domain')
    if mask == 'cumulative':
        caps[1] = caps[1][-1:]
    if mask == 'peak':
        caps[0] = caps[0][-1:]
    for t, p in product(*caps):
        yield t, p, [2*fits(a,(t[0],p[0]))+fits(b,(t[0],p[0])) for a,b,*_ in rows]


def compact(rectangles, mask):
    """Merge consecutive peak intervals within each sum row; keep exact half-open union."""
    by_t = {}
    for t,p in rectangles:
        groups = by_t.setdefault(t,[])
        if groups and groups[-1][1] == p[0]:
            groups[-1] = (groups[-1][0],p[1])
        else:
            groups.append(p)
    runs = []
    for t,p in by_t.items():
        if runs and runs[-1][0][1] == t[0] and runs[-1][1] == p:
            runs[-1] = ((runs[-1][0][0],t[1]),p)
        else:
            runs.append((t,p))
    if mask == 'cumulative':
        return [a for a,_ in runs]
    if mask == 'peak':
        return runs[0][1] if runs else []
    return [{'sum': t, 'peak': p} for t,p in runs]


def survey(rows, mask):
    best = {1: -1,2: -1}
    regions = {1: [],2: []}
    witness = {}
    split_states = Counter()
    for t,p,states in cells(rows,mask):
        cnt = [states.count(i) for i in range(4)]
        split_states[tuple(cnt)] += 1  # coordinate cells, not an exposure distribution
        for side in (1,2):
            if cnt[side] > best[side]:
                best[side] = cnt[side]
                regions[side] = []
                ids = {row[3 if side==1 else 2] for row,ok in zip(rows,states) if ok==side}
                witness[side] = {'capacities': (t[0],p[0]), 'neither_b_only_a_only_both': cnt,
                                 'winning_side_distinct_runs': len(ids)}
            if cnt[side] == best[side]:
                regions[side].append((t,p))
    summary = {'distinct_aggregate_state_vectors': len(split_states)}
    for name, side in [('a_only',2),('b_only',1)]:
        summary[name] = {'max_edges': best[side], 'one_witness': witness[side],
                         'max_capacity_regions': compact(regions[side],mask)}
    return summary


def minimum_full(rows, side):
    capacity = tuple(max(row[side][k] for row in rows) for k in (0,1))
    other = sum(fits(row[1-side],capacity) for row in rows)
    return {'capacity': capacity, 'covers_other_side_edges': other, 'full_exclusive_possible': other == 0}


def terminal_coverage(edges, metric, a_index, group):
    """Among all-edge exclusive E2 capacities, are all winning-side E3 prefixes also held?"""
    sel = [e for e in edges if group == 'all' or e['group'] == group]
    e2 = [tuple(rec['demand'] for rec in e['values'][metric]['E2']) for e in sel]
    e3 = [tuple(rec['demand'] for rec in e['values'][metric]['E3']) for e in sel]
    total_axes = [bands(p[k] for sees in (e2,e3) for edge in sees for p in edge) for k in (0,1)]
    n_cells = 0
    n_perfect = 0
    counter = None
    for t,p in product(*total_axes):
        cap = (t[0],p[0])
        if all(fits(edge[a_index],cap) and not fits(edge[1-a_index],cap) for edge in e2):
            n_cells += 1
            if all(fits(edge[a_index],cap) and not fits(edge[1-a_index],cap) for edge in e3):
                n_perfect += 1
            elif counter is None:
                counter = cap
    return {'exclusive_E2_cells': n_cells, 'also_exclusive_E3_cells': n_perfect,
            'counterexample_capacity': counter,
            'equal_exclusive_E3_cells': n_cells == n_perfect and not any(
                all(fits(e[a_index],(t[0],p[0])) and not fits(e[1-a_index],(t[0],p[0])) for e in e3) and
                not all(fits(e[a_index],(t[0],p[0])) and not fits(e[1-a_index],(t[0],p[0])) for e in e2)
                for t,p in product(*total_axes))}


def run(runs, edges, counts):
    result = {'commit': COMMIT, 'pins': PINS, 'observed_runs': len(runs), 'compared_runs': 14,
              'packets_main_title': counts, 'edges': [], 'surfaces': {}}
    for edge in edges:
        clean = {k:v for k,v in edge.items() if k != 'local_keys'}
        clean['relations'] = {m:{l:shape(*(rec['demand'] for rec in edge['values'][m][l])) for l in LABELS} for m in METRICS}
        result['edges'].append(clean)
    compared = {k for edge in edges for k in edge['local_keys']}
    for metric in METRICS:
        out = {'summary_peak_recoverability': {}, 'groups': {}, 'terminal': {}}
        for name, pool in [('all',runs),('compared',{k:runs[k] for k in compared})]:
            for label in LABELS:
                records = [r[metric][label] for r in pool.values()]
                out['summary_peak_recoverability'][f'{name}/{label}'] = {
                    'fixed': sum(rec is not None and len(set(rec['summary_peak_bounds']))==1 for rec in records),
                    'interval': sum(rec is not None and len(set(rec['summary_peak_bounds']))>1 for rec in records),
                    'unknown': records.count(None)}
        for group in [*GROUP_SIZES,'all']:
            out['groups'][group] = {}
            for label in LABELS:
                rows = [tuple(r['demand'] for r in e['values'][metric][label]) + e['local_keys']
                        for e in edges if group == 'all' or e['group'] == group]
                tests = {name: survey(rows,name) for name in ('joint','cumulative','peak')}
                m = {s:minimum_full(rows,i) for i,s in enumerate(SIDES)}
                require(all((tests['joint'][f'{s}_only']['max_edges']==len(rows))==m[s]['full_exclusive_possible'] for s in SIDES),
                        'enumeration and closed form disagree')
                out['groups'][group][label] = {**tests, 'joint_min_full': m,
                    'relations': dict(Counter(shape(a,b)['relation'] for a,b,*_ in rows)),
                    'axis_delta_signs': dict(Counter(f'{shape(a,b)["delta_b_minus_a"][0]},{shape(a,b)["delta_b_minus_a"][1]}'
                                                     for a,b,*_ in rows))}
            out['terminal'][group] = {s:terminal_coverage(edges,metric,i,group) for i,s in enumerate(SIDES)}
        result['surfaces'][metric] = out
    hist = result['surfaces']['raw']['groups']['all']
    require(hist['E1']['cumulative']['b_only']['max_edges'] == 11 and
            hist['E2']['cumulative']['a_only']['max_capacity_regions'] == [(127582,134133)] and
            hist['E3']['cumulative']['a_only']['max_capacity_regions'] == [(127582,134133)] and
            sum(k.startswith('-1,') and n or 0 for k,n in hist['E1']['axis_delta_signs'].items()) == 13,
            'old one-dimensional raw result did not reproduce')
    return result


def self_test():
    a = demands([10,80,10])[-1]
    b = demands([10,45,45])[-1]
    require(a==(100,80) and b==(100,45) and peak_bounds([(1,10),(3,100)])[3]==(45,89) and
            not fits(a,(100,60)) and fits(b,(100,60)) and fits(a,(100,80)), 'summary/peak equality boundary')
    c,d = demands([8,8])[-1],demands([11])[-1]
    row = [(c,d,0,1)]
    require(shape(c,d)['relation']=='crossed' and survey(row,'cumulative')['a_only']['max_edges']==0 and
            survey(row,'peak')['b_only']['max_edges']==0 and survey(row,'joint')['a_only']['max_edges']==1 and
            survey(row,'joint')['b_only']['max_edges']==1, 'two distinct axes')
    # Single-axis maxima can both be 1 while only the joint reaches 2.
    rows = [((14,9),(17,6),0,2),((14,9),(12,10),1,3)]
    require(all(survey(rows,m)['a_only']['max_edges']==1 for m in ('cumulative','peak')) and
            survey(rows,'joint')['a_only']['max_edges']==2 and minimum_full(rows,0)['capacity']==(14,9),
            'intersection new all-edge discrimination')
    # Title width does not enter this function, and a duplicated endpoint contributes no extra width.
    large_title = 1000
    main = [(2,8),(7,9)]
    require(demands([w for _,w in main]) == [(0,0),(8,8),(17,9)] and large_title > 17 and
            peak_bounds(sorted(set([(1,8),(1,8),(2,17)])))[2]==(9,9), 'endpoint double-count or title leak')
    for w in range(1,12):
        for n in range(1,4):
            room = [max(vals) for vals in product(range(1,w+1),repeat=n) if sum(vals)==w]
            if room:
                require(peak_bounds([(n,w)])[n]==(min(room),max(room)), 'non-sharp summary bounds')
    try:
        peak_bounds([(3,2)])
    except ValueError:
        pass
    else:
        raise ValueError('impossible packet prefix interpreted as zero')


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--repo', type=Path, default=Path.cwd())
    opt = ap.parse_args()
    self_test()
    print(json.dumps(run(*extract(read_pins(opt.repo))), ensure_ascii=False, sort_keys=True, indent=2))


if __name__=='__main__':
    main()
