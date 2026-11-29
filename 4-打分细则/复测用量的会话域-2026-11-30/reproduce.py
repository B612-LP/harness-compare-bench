#!/usr/bin/env python3
"""Check the published counts without reading logs/identifiers or running a product."""
import argparse
import json
from pathlib import Path

KEYS = {'ident', 'steps', 'usage', 'classes', 'admitted', 'admitted_classes', 'terminal_equal', 'transitions_equal'}
SAME = 'same_declared_session'
DIFF = 'different_declared_ids'
MISSING = 'unknown_missing_surface'
REASONS = {SAME, DIFF, 'unknown_id_field', 'different_cwd'}
NAMES = [f'R{r}Q{i}' for r in (2, 3) for i in range(1, 6)]


def need(condition, message):
    if not condition:
        raise ValueError(message)


def obj(pairs):
    d = {}
    for k,v in pairs:
        need(k not in d, 'duplicate member')
        d[k] = v
    return d


def shape(x, n):
    return type(x) is list and len(x) == n and all(type(v) is int and v >= 0 for v in x)


def valid_pair(p, sides=None):
    if p == {'ident':MISSING}:
        need(sides is not None and sum(x is None for x in sides)==1, 'missing-surface record')
        return False
    need(set(p) == KEYS and p['ident'] in REASONS, 'pair envelope')
    st, us, vs, a, ac = (p[k] for k in ('steps','usage','classes','admitted','admitted_classes'))
    need(all(shape(v, 3) for v in (st,us,vs,ac)) and shape(a, 2), 'pair counts')
    need(all(type(p[k]) is bool for k in ('terminal_equal', 'transitions_equal')), 'boolean shape')
    need(us[0] <= st[0] and sum(vs) == st[0] and vs[0]+vs[1] <= us[0], 'coverage and five-field partition')
    expected = ([st[0],us[0]], vs) if p['ident'] == SAME else ([0,0], [0,0,0])
    need((a,ac) == expected, 'declared identity gate')
    if sides is not None:
        l,r = sides
        need(l is not None and r is not None and st[0]+st[1] == l[0] and st[0]+st[2] == r[0] and
             us[0]+us[1] == l[1] and us[0]+us[2] == r[1] and p['terminal_equal'] == (l[2] == r[2]), 'side totals')
    return True


def rollup(ps):
    return [len(ps), sum(p['admitted'][0] for p in ps), sum(p['admitted'][1] for p in ps),
            [sum(p['admitted_classes'][i] for p in ps) for i in range(3)]]


def verify(d):
    need(set(d) == {'sources','slots','controls','id_only_anchor','lineage_counterexample'} and
         d['sources'] == 52 and d['id_only_anchor']=='R2Q2' and d['lineage_counterexample']=='R3Q2', 'source scope')
    slots = d['slots']
    need(list(slots)==NAMES, 'fixed roster')
    legacy_n = 0
    for k,x in slots.items():
        need(set(x)=={'legacy','pairs','parent','sides','sixth_coverage'}, 'slot keys')
        ss = x['sides']
        need(set(ss)=={'D','F','R'} and set(x['pairs'])=={'DF','DR','FR'} and set(x['parent'])==set(ss), 'surface roster')
        need((ss['R'] is None) == (k=='R2Q1'), 'fixed missing R')
        need(all(type(w) is list and len(w)==3 and shape(w[:2],2) and w[1]<=w[0] and
                 type(w[2]) is list and w[2] and all(s in ('completed','aborted') for s in w[2])
                 for w in ss.values() if w is not None), 'side structure')
        need(ss['D'] == ss['F'] and ss['D'] is not None, 'same-source view counts')
        need(all(v in ('same','different','unknown') for v in x['parent'].values()), 'lineage shape')
        need(x['sixth_coverage'] == {'D':0,'F':0,'R':None if ss['R'] is None else 0,'M':0}, 'reasoning field not available')
        for n,p in x['pairs'].items():
            valid_pair(p, [ss[n[0]], ss[n[1]]])
        if ss['R'] is None:
            need(x['legacy'] is None, 'no raw replay')
        else:
            c,e,z = x['legacy']
            need(shape(x['legacy'],3) and e<=c and z==min(10,c-e), 'legacy cap')
            legacy_n += 1
    totals = {q:rollup([s['pairs'][q] for s in slots.values() if s['pairs'][q]['ident']==SAME]) for q in ('DF','DR','FR')}
    need(totals == {'DF':[10,209,208,[208,0,1]], 'DR':[8,168,167,[167,0,1]], 'FR':[8,168,167,[167,0,1]]} and legacy_n==9, 'fixed totals')
    target = slots[d['lineage_counterexample']]
    p = target['pairs']['DR']
    need(p==target['pairs']['FR'] and target['parent']=={'D':'different','F':'different','R':'same'} and p['ident']==DIFF and
         p['steps']==[21,2,35] and p['usage']==[20,2,36] and p['classes']==[0,20,1] and target['legacy']==[20,0,10] and
         not p['terminal_equal'] and not p['transitions_equal'], 'natural counterexample')
    controls = d['controls']
    need(set(controls)=={'cwd_swap','id_delete','id_swap','one_numeric_difference','r3q2_edit_only_id','repeated_pair_last_write_masks','usage_drop'}, 'control roster')
    for n, q in controls.items():
        if n=='r3q2_edit_only_id':
            need(set(q)=={'before','after'} and q['before']==p, 'graft baseline')
            valid_pair(q['after'])
            need(q['after']['ident']==SAME and q['after']['admitted']==[21,20] and
                 all(q['after'][f]==p[f] for f in ('steps','usage','classes','terminal_equal','transitions_equal')), 'graft kept diagnostics')
        else:
            valid_pair(q)
    c = controls
    anchor = slots[d['id_only_anchor']]['pairs']['DR']
    for k,r in [('id_swap',DIFF),('id_delete','unknown_id_field'),('cwd_swap','different_cwd')]:
        p2 = c[k]
        need(p2['ident']==r and all(p2[f]==anchor[f] for f in ('steps','usage','classes')) and p2['admitted']==[0,0], 'shape-equal gate control')
    for k,s,u,t in [('one_numeric_difference',50,50,[49,1,0]),('usage_drop',50,49,[49,0,1]),
                    ('repeated_pair_last_write_masks',50,49,[49,0,1])]:
        need(c[k]['admitted'] == [s,u] and c[k]['admitted_classes']==t, 'value/unknown control')
    return dict(rollups=[['DF',totals['DF']],['DR',totals['DR']],['FR',totals['FR']]], natural_admitted=p['admitted'],
                legacy_target=target['legacy'], slots=len(slots), legacy_replayed=legacy_n, controls=len(controls))


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('projection', nargs='?', type=Path, default=Path(__file__).with_name('projection.json'))
    a = ap.parse_args()
    with a.projection.open(encoding='utf-8') as fh:
        print(json.dumps(verify(json.load(fh, object_pairs_hook=obj)), sort_keys=True))
