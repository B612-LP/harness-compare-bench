#!/usr/bin/env python3
"""Reconstruct the fixed public R3 projection and enumerate labelled byte-family couplings."""
import argparse
from collections import Counter
from fractions import Fraction
from hashlib import sha256
from itertools import combinations, permutations, product
import json
from pathlib import Path
import re
import subprocess
import sys


PIN = '9b90097c14101fdb1970f0c676bb84c66e38d8ef6ca3c8d8aef9b969710c9069'
SOURCES = {'r3_result', 'r3_contract', 'r3_result_note', 'v11', 'reported', 'sensitivity', 'not_causal'}
CASES = ('bird-ca-schools-15', 'dabstep-payments-10', 'exercism-py-6', 'lcb-recent-hard-4', 'tb-cargo-plan')
REPS = (1, 2, 3)
PERMS = tuple(permutations(REPS))
MASKS = tuple(s for k in range(4) for s in combinations(REPS, k))
TYPES = ('function_call', 'function_call_output', 'message', 'reasoning')
ROLES = ('assistant', 'developer', 'user')


def need(condition, label):
    if not condition:
        raise ValueError(label)


def pairs_no_duplicates(pairs):
    out = {}
    for k, v in pairs:
        need(k not in out, 'duplicate JSON member')
        out[k] = v
    return out


def loads(raw):
    def bad(token):
        raise ValueError('invalid JSON constant: ' + token)
    return json.loads(raw.decode('utf-8'), object_pairs_hook=pairs_no_duplicates, parse_constant=bad)


def hex_id(s, n):
    return type(s) is str and re.fullmatch('[0-9a-f]{' + str(n) + '}', s) is not None


def nn(v):
    return type(v) is int and v >= 0


def integer_map(raw, keys):
    return type(raw) is dict and set(raw) == set(keys) and all(nn(v) for v in raw.values())


def fr(x):
    return str(x)


class Sources:
    def __init__(self, root, manifest):
        self.root = root
        raw = manifest.read_bytes()
        need(sha256(raw).hexdigest() == PIN, 'fixed manifest digest mismatch')
        self.manifest = loads(raw)
        need(set(self.manifest) == {'commit', 'objects'} and hex_id(self.manifest['commit'], 40), 'manifest shape')
        self.objects = self.manifest['objects']
        need(set(self.objects) == SOURCES, 'manifest roster')
        need(len({s['blob'] for s in self.objects.values()}) == len(SOURCES), 'distinct pinned objects')
        self.raw = {}
        for name, obj in self.objects.items():
            p = obj['path']
            need(type(p) is str and p and not p.startswith('/') and '..' not in p.split('/'), 'source path')
            oid = self.git('rev-parse', '--verify', self.manifest['commit'] + ':' + p).decode('ascii').strip()
            need(hex_id(oid, 40) and oid == obj['blob'], 'commit/path/blob: ' + name)
            value = self.git('cat-file', 'blob', oid)
            need(nn(obj['bytes']) and len(value) == obj['bytes'] and sha256(value).hexdigest() == obj['sha256'], 'source bytes: ' + name)
            self.raw[name] = value

    def git(self, *a):
        return subprocess.check_output(['git', '--no-replace-objects', '-C', str(self.root), *a])

    def data(self, name):
        return loads(self.raw[name])

    def text(self, name):
        return self.raw[name].decode('utf-8')


def identify(r):
    case, rep, slot = r['case'], r['rep'], r['slot']
    need(case in CASES and type(rep) is int and rep in REPS and slot == 'codex__' + case + '__r' + str(rep), 'case/rep/slot')
    return case, rep


def unique(rows, getkey):
    out = {}
    for r in rows:
        k = getkey(r)
        need(k not in out, 'duplicate observed identity')
        out[k] = r
    return out


def family(row):
    kinds, roles = row['per_type_bytes'], row['message_by_role_bytes']
    need(integer_map(kinds, TYPES) and integer_map(roles, ROLES), 'typed bytes ledger')
    need(sum(roles.values()) == kinds['message'], 'message role subtotal')
    t = sum(kinds.values())
    m = kinds['function_call'] + kinds['reasoning'] + roles['assistant']
    f = kinds['function_call_output']
    e = t - m
    k = e - f
    need(nn(row['r3_total_bytes']) and row['r3_total_bytes'] == t and nn(k), 'R3 byte subtotal')
    observed = row['family_bytes']
    need(integer_map(observed, ('environment', 'm_star')), 'typed families')
    need(observed == {'environment': e, 'm_star': m}, 'observed families')
    return (m, e, f, k, t)


def rollup(d, slotrows):
    old = unique(d['groups'], lambda g: g['group'])
    need(set(old) == set(CASES), 'old group roster')
    pair_n = count_n = 0
    for case in CASES:
        group = old[case]
        order = [slotrows[case, i] for i in REPS]
        values = tuple(family(r) for r in order)
        frames = dict(zip((r['slot'] for r in order), zip(order, values)))
        totals = [x[-1] for x in values]
        low, high = totals.index(min(totals)), totals.index(max(totals))
        need(group['arm'] == 'codex' and group['slots'] == list(frames) and group['r3_totals'] == totals, 'old group identity and order')
        need(group['max_slot'] == order[high]['slot'] and group['min_slot'] == order[low]['slot'], 'old extreme coordinates')
        need(group['stable_core_ok'] is True and group['task_content_ok'] is True and group['per_type_sums_to_delta'] is True, 'old group declarations')
        seen = set()
        for pair in group['pairwise']:
            a, b = pair['slots']
            ia, ib = frozenset((a, b)), frozenset((order[high]['slot'], order[low]['slot']))
            need(ia not in seen and len(ia) == 2 and a in frames and b in frames, 'old per-case pair identity')
            seen.add(ia)
            (ra, va), (rb, vb) = frames[a], frames[b]
            d0 = va[-1] - vb[-1]
            diffs = {k: ra['per_type_bytes'][k] - rb['per_type_bytes'][k] for k in TYPES}
            need(pair['reps'] == [ra['rep'], rb['rep']] and pair['orientation'] == 'max_minus_min' and d0 > 0 and pair['delta'] == d0, 'old pair orientation')
            need(pair['per_type_signed_contribution'] == diffs, 'old pair typed signed bytes')
            for j, k in enumerate(('m_star', 'environment')):
                f, net = pair['families'][k], va[j] - vb[j]
                need(f['net_contribution'] == net and f['dominant'] is (2*abs(net) > d0), 'old pair family rule')
                if ia == ib:
                    need(group['families'][k] == f, 'old extreme family repetition')
            if ia == ib:
                need(group['delta'] == d0 and group['message_by_role_max_slot'] == ra['message_by_role_bytes'] and group['message_by_role_min_slot'] == rb['message_by_role_bytes'], 'old extreme bytes')
                need(group['per_type'] == {k: {'max_slot_bytes': ra['per_type_bytes'][k], 'min_slot_bytes': rb['per_type_bytes'][k], 'signed_contribution': diffs[k]} for k in TYPES}, 'old extreme type breakdown')
                count_n += 1
            pair_n += 1
        need(len(seen) == 3, 'full old pair coverage')
    return count_n, pair_n


def inputs(src):
    d, v = src.data('r3_result'), src.data('v11')
    keys = set(product(CASES, REPS))
    old = unique(d['slots'], identify)
    census = unique((r for r in v['slots'] if r['arm'] == 'codex'), identify)
    need(set(old) == set(census) == keys and len(v['slots']) == 30, 'fixed 15-slot support')
    need(d['contract']['metric'] == 'R3_payload_canonical' and d['contract']['arm'] == 'codex' and d['contract']['cases'] == list(CASES), 'older metric ledger')
    need(v['historical_AND_status_counts'] == {'fail': 6, 'unverifiable': 4}, 'older joint gate ledger')
    src_text = {
        'r3_contract': ('净贡献绝对值 > Δ/2', 'function_call_output'),
        'r3_result_note': ('M\\*（assistant message+reasoning+function_call）4/5 组主导', '87.20%'),
        'reported': ('Codex输入字节不稳定来自哪一侧？', '4/5组由模型生成族主导'),
        'sensitivity': ('联合扣减才全过', '5/5 组换极值'),
        'not_causal': ('D-STRUCTURAL-DEGRADED', '共 146'),
    }
    for label, anchors in src_text.items():
        need(all(text in src.text(label) for text in anchors), 'scope anchor: ' + label)
    for key in keys:
        a, b = old[key], census[key]
        same_slot(a, b)
    n_groups, n_pairs = rollup(d, old)
    return old, n_groups, n_pairs, v['historical_AND_status_counts']


def same_slot(a, b):
    need(identify(a) == identify(b), 'v1.1 declared slot mismatch')
    need(b['status'] == 'ok' and b['identity_reconciled_to_public_receipt'] is True and b['metric'] == 'R3_payload_canonical', 'v1.1 observed scope')
    need(nn(b['input_bytes']) and b['input_bytes'] == family(a)[-1] and a['aggregate_path'] == b['aggregate_path'], 'v1.1 bytes or location')
    for label in ('trace_sha256', 'leading_role_content_sha256', 'task_content_sha256'):
        subject = b if label == 'trace_sha256' else b['controls']
        need(hex_id(a[label], 64) and subject[label] == a[label], 'v1.1 role digest: ' + label)


def v9(xs):
    need(len(xs) == 3, 'three coordinates')
    return 3 * sum(x*x for x in xs) - sum(xs)**2


def cmp_sign(x):
    return (x > 0) - (x < 0)


def extremal(totals, m, e):
    lower_min, upper_max = min(totals), max(totals)
    lows = [i for i in range(3) if totals[i] == lower_min]
    highs = [i for i in range(3) if totals[i] == upper_max]
    width = upper_max - lower_min
    details = []
    if width > 0:
        for lo, hi in product(lows, highs):
            mpart, epart = m[hi]-m[lo], e[hi]-e[lo]
            need(mpart + epart == width, 'extreme pair signed sum')
            typ = 'both_positive' if min(mpart, epart) > 0 else ('one_zero' if mpart*epart == 0 else 'opposing')
            details.append({'lo_hi': [lo+1, hi+1], 'signed_me': [mpart, epart], 'direction': typ,
                            'dominant_abs': [label for label, x in zip(('M','E'), (mpart,epart)) if 2*abs(x)>width],
                            'dominant_positive': [label for label, x in zip(('M','E'), (mpart,epart)) if 2*x>width]})
    return {'R': width, 'min': [i+1 for i in lows], 'max': [i+1 for i in highs], 'edge_contributions': details}


def calculate(m, e, f, k, p, view):
    if view == 'E_whole':
        x, y = m, [e[i-1] for i in p]
        event_e = y
    elif view == 'F_with_fixed_K':
        x, y = [a+b for a,b in zip(m,k)], [f[i-1] for i in p]
        event_e = [a+b for a,b in zip(k,y)]
    else:
        raise ValueError('coupling view')
    t = [a+b for a,b in zip(x,y)]
    vx, vy, vt = v9(x), v9(y), v9(t)
    j = vt-vx-vy
    j_direct = 2*sum((x[i]-x[l])*(y[i]-y[l]) for i,l in combinations(range(3),2))
    need(j == j_direct and vt == sum((t[i]-t[l])**2 for i,l in combinations(range(3),2)), 'square and cross-difference equality')
    return {'p': list(p), 'T': t, 'E': event_e, **extremal(t,m,event_e), 'V9_T': vt, 'V9_X': vx, 'V9_Y': vy, 'J9': j}


def anchored(candidates, coords):
    if any(type(i) is not int or type(j) is not int or i not in REPS or j not in REPS for i,j in coords):
        raise ValueError('invalid link coordinates')
    return [p for p in candidates if all(p[i-1] == j for i,j in coords)]


def anchor_profile(rows):
    by_p = {tuple(r['p']): r for r in rows}
    real = by_p[REPS]
    event = {
        'J9_positive': lambda r: r['J9'] > 0,
        'observed_range': lambda r: r['R'] == real['R'],
        'observed_range_and_variance': lambda r: r['R'] == real['R'] and r['V9_T'] == real['V9_T'],
        'observed_position_vector': lambda r: r['T'] == real['T'],
    }
    data = []
    for fixed in MASKS:
        q = [by_p[p] for p in anchored(PERMS, [(i,i) for i in fixed])]
        need(len(q) in (1,2,6) and real in q, 'true anchor always fits')
        data.append({'fixed': list(fixed), 'compatible': len(q), 'positive_J9': sum(r['J9']>0 for r in q),
                     'guarantees': [k for k, pred in event.items() if all(pred(r) for r in q)]})
    minima = {}
    for name in event:
        supports = [r['fixed'] for r in data if name in r['guarantees']]
        best = min(map(len,supports)) if supports else None
        minima[name] = {'k': best, 'subsets': [s for s in supports if len(s)==best]}
    return {'supports': data, 'minima': minima}


def scale(m, e):
    prows = list(combinations(range(3), 2))
    if not all(cmp_sign(m[a]-m[b])==cmp_sign(e[a]-e[b])!=0 for a,b in prows):
        return {'strict_same_order': False, 'tie': None, 'checks': None}
    r = Fraction(max(m)-min(m), max(e)-min(e))
    replay = []
    extreme = None
    for coef in (r/2,r,2*r):
        weight_e = [x*coef for x in e]
        t = [a+b for a,b in zip(m,weight_e)]
        val = extremal(t,m,weight_e)
        edge = val['edge_contributions']
        need(len(edge)==1 and (extreme is None or edge[0]['lo_hi']==extreme), 'positive scale preserves admitted order')
        extreme = edge[0]['lo_hi']
        replay.append({'lambda':fr(coef), 'dominant':edge[0]['dominant_abs'], 'extreme':extreme})
    need([r['dominant'] for r in replay]==[['M'],[],['E']], 'scale transition')
    return {'strict_same_order': True, 'tie':fr(r), 'checks':replay}


def range_of(rows, key):
    z = [r[key] for r in rows]
    return {'min':min(z), 'max':max(z), 'min_p':[r['p'] for r in rows if r[key] == min(z)],
            'max_p':[r['p'] for r in rows if r[key] == max(z)]}


def summary(rows):
    categories = Counter()
    for r in rows:
        order_types = {tuple(k['dominant_abs']) for k in r['edge_contributions']}
        if len(order_types)==1:
            label = '+'.join(next(iter(order_types))) or 'neither'
        elif not order_types:
            label = 'undefined_zero_total_range'
        else:
            label = 'depends_on_extreme_tie'
        categories[label] += 1
    return {'R':range_of(rows,'R'), 'V9_T':range_of(rows,'V9_T'), 'J9':range_of(rows,'J9'),
            'J9_sign': [sum(cmp_sign(r['J9'])==s for r in rows) for s in (-1,0,1)],
            'dominance_world_counts':dict(categories), 'J9_mean':fr(Fraction(sum(r['J9'] for r in rows), len(rows)))}


def measured(old):
    out = []
    for j,case in enumerate(CASES,1):
        m,e,f,k,t = map(list,zip(*(family(old[case,i]) for i in REPS)))
        views = {}
        actual = None
        for v in ('E_whole','F_with_fixed_K'):
            rows = [calculate(m,e,f,k,p,v) for p in PERMS]
            first = rows[0]
            need(first['T']==t and first['p']==list(REPS), 'identity recovers same slots')
            group = summary(rows)
            need(group['J9_mean']=='0', 'six worlds average interaction')
            views[v] = {'worlds':rows,'summary':group,'anchors':anchor_profile(rows)}
            if v == 'E_whole':
                value = first['V9_T']
                need(value>0, 'fixed historical nonconstant T')
                actual = {'signed_interaction_share': fr(Fraction(first['J9'],value)),
                          'equal_split_variance_shares': [fr(Fraction(2*first[z]+first['J9'],2*value)) for z in ('V9_X','V9_Y')]}
        out.append({'case':case,'M':m,'E':e,'F':f,'K':k,'T':t,'scale':scale(m,e),'allocation':actual,'views':views})
    return out


def controls(census, old):
    e_abs2 = extremal((7,7,10),(0,1,8),(7,6,2))
    e_half = extremal((5,9,13),(2,4,6),(3,5,7))
    e_zero = extremal((2,2,2),(0,1,2),(2,1,0))
    a, b = old[CASES[0],1],old[CASES[0],2]
    bad = dict(a, rep=b['rep'])
    try:
        identify(bad)
    except ValueError:
        wrong_role = True
    else:
        wrong_role = False
    e_rows = [w for v in census for w in v['views']['E_whole']['worlds'] if
              any((cmp_sign(w['J9'])==1 and edge['direction']=='opposing') or
                  (cmp_sign(w['J9'])==-1 and edge['direction']=='both_positive') for edge in w['edge_contributions'])]
    s = ('E_whole','F_with_fixed_K')
    diffs = sum(a['T']!=b['T'] for c in census for a,b in zip(c['views'][s[0]]['worlds'],c['views'][s[1]]['worlds']))
    fixtures = {
        'reverse_pairing_keeps_marginals': all(sorted([c['E'][i-1] for i in w['p']])==sorted(c['E']) for c in census for w in c['views'][s[0]]['worlds']),
        'bad_rep_does_not_rebind_slot': wrong_role,
        'two_absolute_majorities_with_one_negative': bool(e_abs2['edge_contributions']) and all(d['dominant_abs']==['M','E'] and d['dominant_positive']==['M'] and d['direction']=='opposing' for d in e_abs2['edge_contributions']),
        'exact_half_is_not_majority': e_half['edge_contributions'][0]['dominant_abs']==[],
        'zero_total_range_has_no_contribution_conclusion': e_zero['R']==0 and e_zero['min']==e_zero['max']==list(REPS) and e_zero['edge_contributions']==[],
        'conflicting_true_coordinate_not_a_negative': anchored(PERMS,[(1,1),(1,2)])==[],
        'covariance_sign_is_not_extreme_edge_direction': bool(e_rows),
        'move_whole_or_only_F_not_exchangeable': diffs>0,
        'rank_tie_disables_positive_scale_shortcut': not scale((2,2,3),(1,2,3))['strict_same_order'],
        'unanchored_constant_values_do_not_identify_label': len(anchored(PERMS,[]))==6 and len({tuple(calculate((2,2,2),(3,3,3),(3,3,3),(0,0,0),p,'E_whole')['T']) for p in PERMS})==1,
    }
    need(all(fixtures.values()), 'predeclared controls')
    return {'passed':fixtures,'views_different_T_count':diffs,'natural_full_vs_extreme_direction_count_E':len(e_rows),
            'natural_full_vs_extreme_directions':[{'p':w['p'],'J9':w['J9'],'R':w['R']} for w in e_rows]}


def project(src):
    old, n_groups, n_pairs, history = inputs(src)
    report = measured(old)
    return {'source': {'paths':len(src.objects),'distinct_blobs':len({x['blob'] for x in src.objects.values()}),
                       'slots':len(old),'extreme_groups':n_groups,'old_signed_pairs':n_pairs,'old_joint_gate':history},
            'groups':report,'controls':controls(report,old),
            'boundary':{'independent_trials_added':0,'old_gate_changes':0,'upstream_consumption':'unknown','controlled_cause':'unknown'}}


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root', type=Path,default=Path.cwd())
    ap.add_argument('--manifest',type=Path,default=Path(__file__).with_name('pins.json'))
    arg=ap.parse_args()
    try:
        result=project(Sources(arg.root,arg.manifest))
    except (OSError,ValueError,TypeError,KeyError,IndexError,subprocess.CalledProcessError) as e:
        print('projection refused: '+type(e).__name__+': '+str(e),file=sys.stderr)
        return 2
    print(json.dumps(result,ensure_ascii=False,indent=2,sort_keys=True,allow_nan=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
