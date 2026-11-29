#!/usr/bin/env python3
"""Conditional clock envelopes, using independently reviewed relative-time projections only."""
from fractions import Fraction
from itertools import product
import hashlib
import json
from pathlib import Path
import sys

PINS = {
    '4-打分细则/正式根窗的日期标签与归属-2026-11-30/projection.json': '4022a56bf56292173320add9d036ec0ba7d616974a7f97ab156f272b83e3090c',
    '4-打分细则/正式工具跨度的重叠边界-2026-11-30/projection.json': 'b36578b759b925dea8ef1ef5d8382a6b120683f36e20f76198b824efdb47925f',
}
AXES = ('root', 'hull', 'tools')


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def pin(repo, path, digest):
    blob = (repo / path).read_bytes()
    check(hashlib.sha256(blob).hexdigest() == digest, 'projection source mismatch')
    return json.loads(blob)


def merge(xs, touch=False):
    out = []
    for l, r in sorted(xs):
        check(l <= r, 'reversed interval')
        if l == r:
            continue
        if out and (l < out[-1][1] or (touch and l == out[-1][1])):
            out[-1][1] = max(r, out[-1][1])
        else:
            out.append([l, r])
    return out


def meet_open(a, b):
    return merge((max(l, u), min(r, v)) for l, r in a for u, v in b if max(l, u) < min(r, v))


def positive_offsets(c, d):
    return merge((a-f, b-e) for a, b in c for e, f in d if a < b and e < f)


def side_range(native, width, slack=0):
    if native is None or width is None:
        return None
    a, b = native
    check(all(type(x) is int for x in (a, b, width)) and a < b and width > 0 and width % 1000 == 0, 'quantized wrapper contract')
    return [-a-slack, width+1000-b+slack]


def holds(box, x):
    return box[0] <= x < box[1]


def contains_open(xs, x):
    return any(a < x < b for a, b in xs)


def range_join(boxes):
    check(bool(boxes), 'no calibration')
    return [max(b[0] for b in boxes), min(b[1] for b in boxes)]


def difference(c, d):
    if c[0] >= c[1] or d[0] >= d[1]:
        return []
    return [[d[0]-c[1], d[1]-c[0]]]


def min_slack(c, d, target):
    if not target:
        return {'status': 'no_target_support', 'infimum': None, 'attains': False}
    # Nonempty arm ranges require 2*epsilon > lower-upper. Target offset condition is also strict.
    left = d[0]-c[1]
    right = d[1]-c[0]
    radii = [(max(Fraction(0), Fraction(c[0]-c[1], 2), Fraction(d[0]-d[1], 2),
                  Fraction(left-v, 2), Fraction(u-right, 2)), [u, v]) for u,v in target]
    e = min(x[0] for x in radii)
    winning = [x[1] for x in radii if x[0] == e]
    dc = [c[0]-e, c[1]+e]
    dd = [d[0]-e, d[1]+e]
    return {'status': 'finite', 'infimum': str(e), 'attains': bool(meet_open(difference(dc, dd), target)), 'best_target_components': winning}


def assignment(c, d, delta):
    u, v = max(c[0], d[0]-delta), min(c[1], d[1]-delta)
    check(u < v, 'no witness for shift')
    x = Fraction(u+v, 2)
    y = x+delta
    check(holds(c,x) and holds(d,y), 'witness outside arm boxes')
    return [str(x), str(y)]


def exact_atoms(critical, supports):
    if not critical:
        return None
    lo, hi = critical[0]
    breakpoints = sorted({lo, hi} | {x for xs in supports for s in xs for x in s if lo < x < hi})
    probes = [Fraction(a+b,2) for a,b in zip(breakpoints, breakpoints[1:])] + [Fraction(x) for x in breakpoints[1:-1]]
    tables = {}
    for delta in sorted(probes):
        v = ''.join('1' if contains_open(s,delta) else '0' for s in supports)
        if v not in tables:
            tables[v] = {'witness_delta': str(delta), 'atom_count': 0}
        tables[v]['atom_count'] += 1
    return {'vectors': tables, 'atoms': len(probes), 'range': [min(k.count('1') for k in tables), max(k.count('1') for k in tables)],
            'possible': [i for i in range(len(supports)) if any(k[i]=='1' for k in tables)],
            'necessary': [i for i in range(len(supports)) if all(k[i]=='1' for k in tables)]}


def row_metadata(roots, tools):
    rr, tt = roots['rows'], tools['records']
    check(len(rr) == len(tt) == 5 and tools['schema']=='formal-tool-record-spans-v1', 'profile count')
    result = []
    for i,(r,t) in enumerate(zip(rr,tt),1):
        check(r['slot']==t['slot']==f'Q{i}' and r['task']==t['task'] and r['display_same_start_second'] is True, 'bound slot and shared origin')
        ends, widths = r['roots_relative_ms'], r['runner_widths_ms']
        check(len(ends) == len(widths) == len(t['spans_ms']) == 2, 'two arms')
        bins = [side_range(end,width) for end,width in zip(ends,widths)]
        if None in bins or any(s is None for s in t['spans_ms']):
            result.append({'slot':r['slot'], 'status':'unknown', 'boxes':bins})
            continue
        unions = []
        for spans, (lo,hi) in zip(t['spans_ms'],ends):
            check(all(type(a) is int and type(b) is int and lo <= a <= b <= hi for a,b in spans), 'unbound span')
            unions.append(merge(spans,touch=True))
        hull = lambda spans: [[spans[0][0],spans[-1][1]]] if spans else []
        support = {k:positive_offsets(*s) for k,s in zip(AXES, ([[ends[0]],[ends[1]]], [hull(u) for u in unions], unions))}
        result.append({'slot':r['slot'],'status':'known','boxes':bins,'per_case_difference':difference(*bins),'support':support})
    return result


def solve(rows):
    if any(row['status'] != 'known' for row in rows):
        return {'status': 'unknown', 'known_rows':sum(r['status']=='known' for r in rows)}
    check(len(rows)==5, 'fixed denominator')
    boxes = [range_join([r['boxes'][i] for r in rows]) for i in range(2)]
    corners = [[[r['slot'] for r in rows if r['boxes'][i][j]==box[j]] for j in range(2)] for i,box in enumerate(boxes)]
    dom = difference(*boxes)
    common = dict(rows[0]['support'])
    for r in rows[1:]:
        common = {k:meet_open(v,r['support'][k]) for k,v in common.items()}
    admitted = {k:meet_open(dom,v) for k,v in common.items()}
    atoms = {k:exact_atoms(dom, [r['support'][k] for r in rows]) for k in AXES}
    one_per_case = {k:[bool(meet_open(r['per_case_difference'],r['support'][k])) for r in rows] for k in AXES}
    drop = []
    for retained in product((False,True),repeat=5):
        rr = [r for keep,r in zip(retained,rows) if keep]
        box = [range_join([r['boxes'][i] for r in rr]) for i in range(2)] if rr else None
        interval = difference(*box) if box is not None else None
        possible = bool(meet_open(interval,common['tools'])) if interval is not None else bool(common['tools'])
        drop.append({'retained':''.join('1' if v else '0' for v in retained),'relative_open_domain':interval,'all_tools_possible':possible})
    fewest = min((r['retained'].count('0') for r in drop if r['all_tools_possible']),default=None)
    min_drop = {'count':fewest,'retained': [r['retained'] for r in drop if r['all_tools_possible'] and r['retained'].count('0')==fewest]}
    slack = min_slack(*boxes,common['tools'])
    witness = None
    beyond = None
    if dom:
        x,y = dom[0]
        delta = Fraction(x+y,2)
        witness = {'delta':str(delta),'arm_shifts':assignment(*boxes,delta)}
    if slack['status']=='finite':
        e = Fraction(slack['infimum']) + Fraction(1,4)
        widen = [[a-e,b+e] for a,b in boxes]
        allowed = meet_open(difference(*widen),common['tools'])
        check(bool(allowed),'minimum slack proof upper witness')
        a,b = allowed[0]; delta = Fraction(a+b,2)
        beyond = {'slack':str(e),'delta':str(delta),'arm_shifts':assignment(*widen,delta)}
    return {'status':'known' if dom else 'wrapper_conflict','arm_boxes':boxes,'arm_endpoint_binding_slots':corners,
            'relative_open_domain':dom,'common_open_support':common,'all_positive_under_model':admitted,'atoms':atoms,
            'case_specific_possible':one_per_case,'calibration_masks':drop,'min_drop':min_drop,'symmetric_slack':slack,
            'witness':witness,'slack_upper_witness':beyond}


def controls():
    c,d = [-1,2],[-1,2]
    check(difference(c,d)==[[-3,3]] and not meet_open(difference(c,d),[[3,4]]),'touch is not overlap')
    x = min_slack(c,d,[[3,4]])
    check(x['infimum']=='0' and x['attains'] is False, 'strict infimum at touch')
    x = min_slack(c,d,[[4,5]])
    check(x['infimum']=='1/2' and x['attains'] is False, 'double-arm slack and half strict')
    x = min_slack([5,3],[0,3],[[0,2]])
    check(not difference([5,3],[0,3]) and x['infimum']=='1' and x['attains'] is False,'empty arm is not an overlap result')
    a = exact_atoms([[-1,1]], [[[-2,0],[0,2]]])
    check(a['range']==[0,1] and a['vectors']['0']['witness_delta']=='0', 'isolated point must be tested')
    check(side_range(None,1000) is None and solve([{'status':'unknown'}]) == {'status':'unknown','known_rows':0}, 'missing is not zero')
    return {'strict_touch':True,'two_arm_slack':True,'empty_arm_is_conflict':True,'isolated_point_checked':True,'missing_is_unknown':True}


def run(repo):
    roots,tools = [pin(repo,*item) for item in PINS.items()]
    rows = row_metadata(roots,tools)
    summary=solve(rows)
    concise=[{k:r[k] for k in ('slot','status','boxes','per_case_difference')} for r in rows]
    return {'rows':concise, 'summary':summary, 'controls':controls()}


if __name__=='__main__':
    out=run(Path(sys.argv[1] if len(sys.argv)>1 else '.').resolve())
    print(json.dumps(out,sort_keys=True,indent=2,ensure_ascii=False))
