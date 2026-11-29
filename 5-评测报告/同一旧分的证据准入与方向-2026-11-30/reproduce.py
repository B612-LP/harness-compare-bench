#!/usr/bin/env python3
"""Conditional formal A support and old-score arithmetic, from seven public projections."""
import argparse
from collections import Counter
from fractions import Fraction
from hashlib import sha256
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys

REV = '9f51de8ae59787baff1414901ca987b196aa5a71'
MANIFEST = '64b574f73959831039e614e5306d8dad163f170bdcc53cdcfe19ab8035874507'
SOURCES = {'roots', 'spans', 'old_clock', 'opening', 'registry', 'guard', 'grade'}
CASE = ('bird-ca-schools-15', 'dabstep-payments-10', 'exercism-py-6', 'lcb-recent-hard-4', 'tb-cargo-plan')
SLOT = tuple('Q' + str(i) for i in range(1, 6))
ARMS = ('codex', 'dsh')
LAYERS = ('root', 'hull', 'tools')
PASS, NO, UNKNOWN = 'supported', 'not_satisfied', 'unknown'


def need(ok, why):
    if not ok:
        raise ValueError(why)


def no_dupes(pairs):
    result = {}
    for k, v in pairs:
        need(k not in result, 'duplicate JSON key')
        result[k] = v
    return result


def no_constants(value):
    raise ValueError('nonfinite JSON constant ' + value)


def decode(raw):
    return json.loads(raw.decode('utf-8'), object_pairs_hook=no_dupes, parse_constant=no_constants)


def pinned(repo, manifest):
    data = manifest.read_bytes()
    need(sha256(data).hexdigest() == MANIFEST, 'fixed manifest digest')
    ref = decode(data)
    need(ref['commit'] == REV and set(ref['sources']) == SOURCES, 'fixed commit and source universe')
    def git(*args):
        return subprocess.check_output(['git', '--no-replace-objects', '-C', str(repo), *args], timeout=10)
    known_paths, known_oids, result = set(), set(), {}
    for name, entry in sorted(ref['sources'].items()):
        p, oid, digest = (entry[k] for k in ('path', 'oid', 'sha256'))
        need(not PurePosixPath(p).is_absolute() and '..' not in PurePosixPath(p).parts and p not in known_paths, 'path admission')
        need(oid not in known_oids and re.fullmatch('[a-f0-9]{40}', oid), 'object admission')
        need(git('rev-parse', f'{REV}:{p}').decode('ascii').strip() == oid, 'source path to object')
        raw = git('cat-file', 'blob', oid)
        need(sha256(raw).hexdigest() == digest, 'source bytes')
        known_paths.add(p); known_oids.add(oid)
        result[name] = decode(raw)
    return result


def indexed(items, keys, names, what):
    rows = {}
    for item in items:
        key = tuple(item[n] for n in names)
        need(key in keys and key not in rows, what)
        rows[key] = item
    need(rows.keys() == keys, 'incomplete ' + what)
    return rows


def checked_clock_sources(src):
    roots = indexed(src['roots']['rows'], set(zip(SLOT, CASE)), ('slot', 'task'), 'root identity')
    spans = indexed(src['spans']['records'], set(zip(SLOT, CASE)), ('slot', 'task'), 'span identity')
    need(src['roots']['fixed_slots'] == 10 and src['spans']['schema'] == 'formal-tool-record-spans-v1', 'projection version')
    output, count = [], 0
    for i, key in enumerate(zip(SLOT, CASE)):
        r, s = roots[key], spans[key]
        b, h, t = r['roots_relative_ms'], r['runner_widths_ms'], s['spans_ms']
        need(r['display_same_start_second'] is True and r['workspace_eligible'] == 1 and type(r['wrong_pointer_to_neighbor']) is bool, 'known origin and root')
        need(len(b) == len(h) == len(t) == 2, 'two arm spans and roots')
        boxes = []
        for (lo, hi), width, rows in zip(b, h, t):
            need(all(type(x) is int for x in (lo, hi, width)) and lo < hi and width > 0 and width % 1000 == 0, 'known quantized root')
            need(isinstance(rows, list) and rows, 'known nonempty span list')
            need(all(type(a) is int and type(b) is int and lo <= a < b <= hi for a, b in rows), 'strict span in bound root')
            count += len(rows)
            boxes.append([-lo, width + 1000 - hi])
        hull = [[min(a for a, _ in q), max(b for _, b in q)] for q in t]
        output.append({'slot': key[0], 'case': key[1], 'boxes': boxes, 'wrong_pointer': r['wrong_pointer_to_neighbor'],
                       'supports': {'root': offsets([b[0]], [b[1]]), 'hull': offsets([hull[0]], [hull[1]]), 'tools': offsets(t[0], t[1])}})
    need(count == 291, 'fixed observed spans')
    return output, count


def unite(intervals):
    # Open sets. Equal touching endpoints still exclude their shared point.
    intervals = sorted((a, b) for a, b in intervals if a < b)
    ans = []
    for a, b in intervals:
        if ans and a < ans[-1][1]:
            ans[-1][1] = max(ans[-1][1], b)
        else:
            ans.append([a, b])
    return ans


def offsets(left, right):
    return unite((a-d, b-c) for a, b in left for c, d in right if a < b and c < d)


def crop(sets, window):
    lo, hi = window
    return unite((max(a, lo), min(b, hi)) for a, b in sets)


def inside(intervals, v):
    return any(a < v < b for a, b in intervals)


def same_box(a, b):
    return [max(a[0], b[0]), min(a[1], b[1])]


def debias(boxes):
    if not boxes:
        return {'state': 'not_estimated_no_eligible_anchor', 'arm_boxes': None, 'domain': None}
    c, d = ([max(x[j][0] for x in boxes), min(x[j][1] for x in boxes)] for j in range(2))
    if c[0] >= c[1] or d[0] >= d[1]:
        return {'state': 'inconsistent_half_open_clock_constraints', 'arm_boxes': [c, d], 'domain': None}
    return {'state': 'supported_conditional', 'arm_boxes': [c, d], 'domain': [d[0]-c[1], d[1]-c[0]]}


def witness(boxes, delta):
    c, d = boxes
    a, b = same_box(c, [d[0]-delta, d[1]-delta])
    need(a < b, 'shift witness feasibility')
    x, y = Fraction(a+b,2), Fraction(a+b,2) + delta
    need(c[0] <= x < c[1] and d[0] <= y < d[1], 'shift witness violates half-open box')
    return [str(x), str(y)]


def signature(supports, delta):
    return ''.join('1' if inside(s, delta) else '0' for s in supports)


def parts(domain, supports):
    if domain is None:
        return []
    lo, hi = domain
    pts = sorted({lo, hi} | {x for z in supports for s in z for x in s if lo < x < hi})
    open_parts = [(a, b, Fraction(a+b,2), signature(supports, Fraction(a+b,2))) for a,b in zip(pts, pts[1:])]
    points = [(p,p,Fraction(p),signature(supports,p)) for p in pts[1:-1]]
    return sorted(open_parts + points)


def grade_subset(mask, differences, rewards):
    ids = tuple(i for i, k in enumerate(mask) if k == '1')
    n = len(ids)
    delta = sum((differences[i] for i in ids), Fraction(0)) / n if n else None
    direction = None if delta is None else ('positive' if delta > 0 else 'negative' if delta < 0 else 'tie')
    return {'n': n, 'fixed_denominator': len(differences), 'selected_mean_difference': None if delta is None else str(delta),
            'direction': direction, 'reward_codex': sum(rewards[i][0] for i in ids) if ids else None,
            'reward_dsh': sum(rewards[i][1] for i in ids) if ids else None}


def meet_states(*args):
    if NO in args:
        return NO
    return UNKNOWN if UNKNOWN in args else PASS


def state_mask(states):
    return ''.join({PASS:'1', NO:'0', UNKNOWN:'?'}[s] for s in states)


def per_slot_evidence(src, times):
    g = src['grade']
    need(g['gap_direction'] == 'codex_minus_dsh' and g['case_order'] == list(CASE) and g['formal_rows_validated'] == 10, 'grade identity and direction')
    grades = [x for x in g['same_reported_label'] if x['formal_a'] is True and type(x['label']) is int and x['label'] == 1]
    need(len(grades) == 1, 'one formal score table')
    old = grades[0]
    diff = [Fraction(x) for x in old['case_differences_in_case_order']]
    need(len(diff) == len(CASE) and 100*sum(diff)/len(CASE) == Fraction(old['mean_percentage_points']['gap_exact_codex_minus_dsh']), 'overall historical arithmetic')
    opens = indexed(src['opening']['runs'], {(k,) for k in CASE}, ('case',), 'opening case')
    regs = indexed(src['registry']['codex'], {(k,) for k in SLOT}, ('slot',), 'registry slots')
    guard = indexed([x for x in src['guard']['rows'] if x['track'] == 'A_same_model'], {(a,k) for k in CASE for a in ARMS}, ('product', 'case'), 'guard A slots')
    need(type(src['opening']['complete_http_observed']) is int and src['opening']['complete_http_observed'] == 0 and src['guard']['physical_runtime_product_consumption'] == 'unknown_not_instrumented', 'physical evidence not observed')
    per, rewards = [], []
    for i, (q, k) in enumerate(zip(SLOT, CASE)):
        op, reg = opens[(k,)], regs[(q,)]
        r = reg['registry_points_to_selected']
        need(type(r) is bool and r is (not times[i]['wrong_pointer']) and reg['registered_object_equal_to_retained_slot'] in SLOT
             and r is (reg['registered_object_equal_to_retained_slot'] == q), 'registry agreement and identity')
        def opening_claim(arm):
            x = op[arm]
            need(x['full_request'] is None and x['declared_prompt_matches'] is True, 'opening is not request bytes')
            return {'equal':PASS, 'different':NO, 'unknown':UNKNOWN}[x['main_single']]
        def all_guard(arm):
            x = guard[(arm,k)]
            n, f, values = x['guard_targets'], x['frozen_inputs'], x['guard_claims_compatible_check_counts']
            need(type(n) is int and type(f) is int and 0 < n <= f and isinstance(values,list) and values and all(type(v) is int and 0 <= v <= n for v in values) and sorted(set(values)) == values, 'guard count type')
            need(x['guard_pass'] is True and x['all_guard_targets_attested'] is (values == [n]) and x['all_frozen_inputs_attested_by_guard'] is (values == [f]), 'guard note not boolean inference')
            a = PASS if values == [n] else NO if n not in values else UNKNOWN
            b = NO if n < f else a
            score = x['old_reward']
            need(type(score) is int and score in (0,1), 'formal binary')
            return a,b,score
        T = meet_states(*(opening_claim(a) for a in ARMS))
        R = PASS if r else NO
        both = [all_guard(a) for a in ARMS]
        G,N = (meet_states(*(x[j] for x in both)) for j in range(2))
        E = {'different': NO, 'unknown': UNKNOWN, 'equal': PASS}[op['main_c_d']]
        H = UNKNOWN
        if E == PASS:
            need(T == PASS, 'fixed same observed own texts activate exact comparison')
        profiles = {'nominal': PASS, 'own_main': T, 'registered_main': meet_states(T,R),
                    'own_full_guard': meet_states(T,G), 'registered_full_guard': meet_states(T,R,G),
                    'own_frozen_names': meet_states(T,N), 'exact_cross_main': E, 'actual_full': H}
        reward = [x[2] for x in both]; rewards.append(reward)
        per.append({'slot': q, 'case': k, 'axes': dict(T=T,R=R,G=G,N=N,E=E,H=H), 'profiles': profiles,
                    'retained_task_pair': op['task_c_d'], 'old_case_difference': str(diff[i]), 'old_rewards': reward})
    total=grade_subset('11111',diff,rewards)
    need([total['reward_codex'],total['reward_dsh']]==[old['recorded_binary_count_out_of_five'][a] for a in ARMS], 'binary cross-carrier source')
    return per, diff, rewards, total


def measure(supports, overview, differences, rewards):
    domain = overview['domain']
    atoms = parts(domain, supports)
    rows = {}
    for a,b,d,k in atoms:
        if k not in rows:
            rows[k] = {**grade_subset(k,differences,rewards),'delta':str(d),
                       'paired_shifts': witness(overview['arm_boxes'],d),'open_atoms':0,'point_atoms':0,'length_ms':0}
        rows[k]['point_atoms' if a == b else 'open_atoms'] += 1
        rows[k]['length_ms'] += b-a
    largest=max((row['n'] for row in rows.values()),default=0)
    sign=lambda seq: sorted({x['direction'] for x in seq if x['direction'] is not None})
    lengths=Counter()
    for x in rows.values():
        lengths[str(x['direction'] or 'no_subgroup')] += x['length_ms']
    if domain:
        need(sum(lengths.values()) == domain[1]-domain[0], 'length totals')
    result = {'state':'clock_domain_nonempty' if domain else 'no_clock_domain', 'masks':rows,
              'directions':sign(rows.values()),'max_n':largest,'max_directions':sign(x for x in rows.values() if x['n']==largest),
              'maximum_masks':sorted(k for k,row in rows.items() if row['n']==largest), 'has_all_five_synchronized': '11111' in rows,
              'always': [SLOT[j] for j in range(5) if rows and all(k[j]=='1' for k in rows)],
              'possibly':[SLOT[j] for j in range(5) if any(k[j]=='1' for k in rows)],'direction_length_ms':dict(lengths),
              'number_of_atoms':len(atoms), 'allowed_points': sum(a==b for a,b,_,_ in atoms)}
    return result, atoms


def checked_legacy(prior, times, calib, measures):
    need(list(prior['summary']['relative_open_domain']) == [calib['domain']] and prior['summary']['arm_boxes'] == calib['arm_boxes'], 'old common clock bounds')
    for row, new in zip(prior['rows'],times):
        need(row['slot'] == new['slot'] and row['boxes']==new['boxes'] and row['status']=='known', 'old slot clocks')
    for layer in LAYERS:
        got=measures[layer]; want=prior['summary']['atoms'][layer]
        need(sorted(got['masks'])==sorted(want['vectors']) and got['number_of_atoms']==want['atoms'], 'old masks and atom count')
        need(all(got['masks'][k]['open_atoms']+got['masks'][k]['point_atoms']==x['atom_count'] for k,x in want['vectors'].items()),'old counts per mask')
        need(all(signature([r['supports'][layer] for r in times],Fraction(x['witness_delta']))==k for k,x in want['vectors'].items()),'old witness membership')
        require = [crop(r['supports'][layer],calib['domain']) for r in times]
        common = require[0]
        for group in require[1:]:
            common = unite((max(a,c), min(b,d)) for a,b in common for c,d in group)
        need(common==prior['summary']['all_positive_under_model'][layer], 'old positive supports')


def safe_closed_around_zero(domain, sups, atoms, key):
    need(domain[0] < 0 < domain[1], 'zero not in conditional domain')
    target = key(signature(sups,0))
    barriers = [(-domain[0], 'left_domain_open'), (domain[1], 'right_domain_open')]
    for a,b,_,k in atoms:
        if key(k) != target:
            dd = 0 if a <= 0 <= b else min(abs(a),abs(b))
            side = 'left' if b <= 0 else 'right'
            barriers.append((dd, side + ('_point' if a == b else '_open_segment')))
    radius = min(a for a,_ in barriers)
    on = []
    for r in (-radius, radius):
        on.append(None if not domain[0] < r < domain[1] else signature(sups,r))
    includes = all(k is not None and key(k)==target for k in on)
    return {'radius_supremum_ms':radius, 'attained_for_closed_interval':includes, 'boundary_masks_low_high':on,
            'active_limits':sorted({v for a,v in barriers if a==radius}), 'zero_target':target}


def controls():
    need(offsets([[0,3]],[[3,5]])==[[-5,0]] and not inside([[-5,0]],0), 'touch no overlap')
    sep=unite([(-3,0),(0,5)]); need(sep==[[-3,0],[0,5]] and not inside(sep,0), 'excluded open shared point')
    need(meet_states(PASS,UNKNOWN)==UNKNOWN and meet_states(NO,UNKNOWN)==NO, 'unknown is not false')
    refused=False
    try:
        indexed([{'slot':'Q1','task':'Y'},{'slot':'Q2','task':'X'}],{('Q1','X'),('Q2','Y')},('slot','task'),'wrong case')
    except ValueError:
        refused=True
    need(refused,'same ordered slots different task refused')
    x = debias([[[-5,6],[-5,6]]]); roots=[[[0,5]],[[-5,0]],[],[],[]]
    d=[Fraction(-1),Fraction(1)]+[Fraction(0)]*3
    rr=[[0,0]]*5
    m,atoms=measure(roots,x,d,rr)
    need(m['max_n']==1 and m['max_directions']==['negative','positive'] and m['masks']['00000']['selected_mean_difference'] is None,'max evidence can reverse direction; no mean on empty')
    need(debias([])['domain'] is None and debias([[[1,1],[0,2]]])['domain'] is None, 'no empty fit or infeasible domain')
    good=lambda k:k
    p=[[[-3,0],[0,3]],[],[],[],[]]; a=parts([-3,3],p)
    need(safe_closed_around_zero([-3,3],p,a,good)['radius_supremum_ms']==0 and safe_closed_around_zero([-3,3],p,a,good)['attained_for_closed_interval'],'valid zero-radius closed set')
    return {'strict_touch':True,'open_union_missing_join_point':True,'unknown_and_known_failure_differ':True,
            'case_identity_before_order':True,'max_cardinality_two_directions':True,'empty_no_mean_or_fit':True,'isolated_zero_exact':True}


def project(src):
    times, n_spans = checked_clock_sources(src)
    evidence,diff,reward,base=per_slot_evidence(src,times)
    full = debias([r['boxes'] for r in times]); need(full['domain'] is not None,'main F model')
    out={}
    for p in evidence[0]['profiles']:
        states=[row['profiles'][p] for row in evidence]
        chosen=[i for i,s in enumerate(states) if s==PASS]
        masked = {layer:[r['supports'][layer] if i in chosen else [] for i,r in enumerate(times)] for layer in LAYERS}
        sub = debias([times[i]['boxes'] for i in chosen])
        if sub['domain'] is not None:
            need(sub['domain'][0] <= full['domain'][0] < full['domain'][1] <= sub['domain'][1], 'refit must not shrink domain')
        calibs={'F':full, 'S':sub}
        view={}
        for cal, value in calibs.items():
            out_layers={}
            for layer in LAYERS:
                out_layers[layer],_=measure(masked[layer],value,diff,reward)
            view[cal]={'clock':value,'layers':out_layers,'calibration_cases':list(SLOT) if cal=='F' else [SLOT[i] for i in chosen]}
        gains={}; losses={}
        for layer in LAYERS:
            mf = set(view['F']['layers'][layer]['masks']); ms=set(view['S']['layers'][layer]['masks'])
            if chosen:
                need(mf <= ms, 'S removes no masks when common domain expands')
            gains[layer] = sorted(ms-mf); losses[layer] = sorted(mf-ms)
        out[p]={'evidence_mask':state_mask(states),'eligible_cases':[SLOT[i] for i in chosen],
                'all_five_scope': 'eligible' if len(chosen)==5 else 'contains_known_non_qualification' if NO in states else 'unknown_missing_evidence',
                'scopes':view,'subset_refit_gained_masks':gains,'subset_refit_lost_masks':losses}
    primary=out['nominal']['scopes']['F']['layers']
    checked_legacy(src['old_clock'],times,full,primary)
    sup=[r['supports']['tools'] for r in times]; atom=parts(full['domain'],sup)
    at0=signature(sup,0)
    mean=lambda k:grade_subset(k,diff,reward)['direction']
    # Only the two nonzero case contrasts can determine the sign.
    omitted=[SLOT[i] for i,value in enumerate(diff) if value==0]
    need(all((mean(k)=='positive')==(k[4]=='1' and k[0]=='1') for k in primary['tools']['masks'])
         and all(k[0]=='1' for k in primary['tools']['masks']),'observed sign relation requires Bird in all masks')
    return {'schema':'formal-a-clock-admission-v1','source_count':len(src),'span_count':n_spans,
            'direction':'codex_minus_dsh','original_full_five':base,'per_slot_evidence':evidence,'profiles':out,
            'nominal_tool_atoms_F':[{'a':a,'b':b,'probe':str(p),'mask':v} for a,b,p,v in atom],
            'zero_offset_nominal_tools':{'mask':at0,'score':grade_subset(at0,diff,reward),
              'same_sign':safe_closed_around_zero(full['domain'],sup,atom,mean), 'same_mask':safe_closed_around_zero(full['domain'],sup,atom,lambda v:v)},
            'positive_iff_cargo_in_nominal_F_tools':True,'zero_case_differences':omitted,
            'physical_execution_or_provider': 'unknown_not_observed','controls':controls()}


def public_view(result):
    # Only the presentation of a nonexistent fitted domain changes. A genuine
    # zero-pair mask inside a nonempty fitted domain remains available below.
    for profile in result['profiles'].values():
        sub = profile['scopes']['S']
        if sub['clock']['domain'] is None:
            for layer in LAYERS:
                sub['layers'][layer]['max_n'] = None
                profile['subset_refit_gained_masks'][layer] = None
                profile['subset_refit_lost_masks'][layer] = None
    controls = result['controls']
    controls['max_cardinality_two_directions_in_synthetic'] = controls.pop('max_cardinality_two_directions')
    result['schema'] = 'formal-a-clock-admission-public-v1.1'
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo',type=Path,required=True)
    parser.add_argument('--manifest',type=Path,default=Path(__file__).with_name('pins.json'))
    a=parser.parse_args()
    try:
        r=public_view(project(pinned(a.repo,a.manifest)))
    except (ValueError, KeyError, TypeError, IndexError, OSError, subprocess.SubprocessError) as e:
        print(f'projection refused: {type(e).__name__}: {e}',file=sys.stderr)
        return 2
    print(json.dumps(r,ensure_ascii=False,indent=2,sort_keys=True,allow_nan=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
