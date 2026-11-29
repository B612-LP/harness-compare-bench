#!/usr/bin/env python3
"""Read fixed old reporting windows; never start an archived run or grader."""
import argparse
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timezone
from fractions import Fraction
import hashlib
import itertools
import json
from pathlib import Path
import re
import subprocess


PIN = '981efe8ba2ee2b32a95d526ebcabf8007bf6fd92f9fd1b1171e7d684d71e4881'
CASES = ('bird-ca-schools-15', 'dabstep-payments-10', 'exercism-py-6', 'lcb-recent-hard-4', 'tb-cargo-plan')
A = '3-表现现场/r1030-formal-a1'
R = '3-表现现场/r1109-mech-n3'
ARMS = ('codex', 'dsh')
FIXED = (0, 60, 300, 900, 1800, 3600, 7200)
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)


def need(ok, condition):
    if not ok:
        raise ValueError(condition)


def pairs(obj):
    d = {}
    for k, v in obj:
        need(k not in d, 'duplicate JSON field')
        d[k] = v
    return d


def no_special(_):
    raise ValueError('nonfinite JSON constant')


def load(data):
    return json.loads(data.decode('utf-8'), object_pairs_hook=pairs, parse_constant=no_special)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def git(root, *args):
    return subprocess.check_output(('git', '--no-replace-objects', '-C', str(root), *args), timeout=8)


def paths():
    out = {'events': f'{A}/formal-a1-events.json', 'formal_docs': f'{A}/README.md',
           'repeat_docs': f'{R}/README.md', 'repeat_roster': f'{R}/adjudications.json',
           'repeat_trace': f'{R}/observe/trace-accounting-summary.json',
           'repeat_review': f'{R}/reviews/lead-integrity-review.json',
           'freeze': '4-打分细则/可信冻结-2026-10-29-v2/config.json'}
    for arm, case in itertools.product(ARMS, CASES):
        out[f'{arm}/{case}/formal-meta'] = f'{A}/runs/{arm}__{case}/meta.json'
        for rep, role in itertools.product((1, 2, 3), ('meta.public-derived', 'score-receipt')):
            out[f'{arm}/{case}/{rep}/{role}'] = f'{R}/runs/{arm}__{case}__r{rep}/{role}.json'
    return out


def inputs(root, manifest):
    data = manifest.read_bytes()
    need(sha(data) == PIN, 'manifest bytes')
    cfg = load(data)
    roster = paths()
    need(len(roster) == 77 and set(cfg['items']) == set(roster), 'manifest keys')
    out = {}
    for key, item in cfg['items'].items():
        p, oid = item['path'], item['oid']
        need(p == roster[key] and re.fullmatch('[a-f0-9]{40}', oid), 'manifest role '+key)
        record = git(root, 'ls-tree', '--full-tree', '-z', cfg['commit'], '--', p)
        need(record == f'100644 blob {oid}\t{p}\0'.encode(), 'path/obj mismatch '+key)
        b = git(root, 'cat-file', 'blob', oid)
        need(len(b) == item['bytes'] and sha(b) == item['sha256'], 'historical bytes '+key)
        out[key] = load(b) if p.endswith('.json') else b.decode('utf-8')
    return cfg, out


def utc(s):
    need(type(s) is str and re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:Z|[+-]\d\d:\d\d)', s),
         'unsupported clock')
    delta = datetime.fromisoformat(s.replace('Z', '+00:00')) - EPOCH
    return delta.days * 86400 + delta.seconds


def known(node):
    need(node['state'] == 'known' and 'value' in node, 'unobserved event field')
    return node['value']


def repp(x):
    need((type(x) is int and 1 <= x <= 3) or (type(x) is str and x in ('1', '2', '3')), 'rep encoding')
    return int(x)


def reward(s, cfg, case):
    need(type(s['reward']) is int and s['reward'] in (0, 1), 'old reward not binary')
    need(s['rule_version'] == cfg['rule_version'] and s['checker_sha256'] == cfg['case_snapshots'][case]['checker.py'],
         'unmatched checker or rule')
    return s['reward']


@dataclass(frozen=True)
class Trial:
    arm: str
    case: str
    rep: int
    start: int
    stop: int
    y: int


def clock(start, stop, meta):
    a,b = utc(start), utc(stop)
    need(a <= b, 'clock reversal')
    need((a,b) == (utc(meta['started_at']), utc(meta['finished_at'])), 'reported clocks disagree')
    need(type(meta['duration_s']) in (int,float) and meta['duration_s'] > 0, 'not a documented duration')
    return a,b


def project(sources):
    cfg = sources['freeze']
    need('n=1/格' in sources['formal_docs'] and '共 30 次运行' in sources['repeat_docs'], 'documented cohort changed')
    formal = {}
    repeat = {}
    provenance = Counter()
    for e in sources['events']['events']:
        arm,case,rep = e['product'],e['case_id'],1
        key = arm,case,rep
        need(key not in formal and arm in ARMS and case in CASES, 'formal event key')
        meta = sources[f'{arm}/{case}/formal-meta']
        facts = e['facts']
        ids = known(e['identity'])
        need((ids['product'],ids['case_id'],ids['event_id']) == (arm,case,e['event_id']) and
             ids['run_id'] == f'r1030-{arm}-{case}', 'formal event identity')
        need((meta['product'],meta['case']) == (arm,case), 'formal meta identity')
        if 'run_id' in meta:
            need(meta['run_id'] == ids['run_id'], 'formal meta run identity')
            provenance['formal_top_meta_run_id'] += 1
        need(known(facts['final_adjudication']) == 'valid', 'formal admission')
        start,stop = clock(known(facts['started_at']),known(facts['finished_at']),meta)
        y = reward(known(e['score']),cfg,case)
        if 'reward' in meta:
            need(type(meta['reward']) is int and meta['reward'] == y, 'formal metadata reward differs')
            provenance['formal_top_meta_reward_agrees'] += 1
        else:
            provenance['formal_top_meta_reward_missing'] += 1
        formal[key]=Trial(arm,case,rep,start,stop,y)
        provenance['formal_event_meta_clock_matches'] += 1
    trace = sources['repeat_trace']
    need(trace['batch']=='r1109-mech-n3', 'wrong trace pool')
    time_index = {}
    for arm in ARMS:
        for item in trace[arm]['incidents']:
            k=item['slot']
            need(k.startswith(arm+'__') and k not in time_index, 'trace ordinal key')
            time_index[k]=utc(item['started_at'])
    need(len(time_index)==30, 'trace start coverage')
    review = sources['repeat_review']
    need((review['kind'],review['batch'])==('lead-integrity-review','r1109-mech-n3'), 'review source')
    review_keys = review['verdicts']
    linked = set()
    initial = {}
    for row in sources['repeat_roster']:
        ids = row['identity']
        arm,case,rep=ids['product'],ids['case_id'],repp(ids['rep'])
        k=arm,case,rep
        need(k not in repeat and arm in ARMS and case in CASES, 'repeat duplicate or unexpected slot')
        run,event=f'r1109-{arm}-{case}-r{rep}',f'mech-n3-{arm}-{case}-r{rep}'
        need((row['run_id'],row['event_id'],ids['run_id'],ids['event_id']) == (run,event,run,event), 'repeat roster identity')
        scope=f'{arm}/{case}/{rep}'
        m = sources[f'{scope}/meta.public-derived']
        need((m['product'],m['case'],m['run_id'],m['event_id']) == (arm,case,run,event), 'repeat meta identity')
        if 'rep' in m:
            need(repp(m['rep'])==rep, 'repeat meta rep')
        old_state=row['final_adjudication']
        label=f'{arm}__{case}__r{rep}'
        need(old_state in ('valid','pending-review','infrastructure_invalid'), 'unknown repeat admission')
        if old_state == 'valid':
            need(label not in review_keys, 'review duplicates accepted slot')
        else:
            need(label in review_keys and label not in linked, 'missing or duplicate override slot')
            verdict=review_keys[label]
            need(verdict['in_run_adjudication']==old_state and verdict['final_adjudication']=='valid', 'review state mismatch')
            linked.add(label)
        provenance['repeat_initial_'+old_state] += 1
        initial[k]=old_state
        start,stop=clock(m['started_at'],m['finished_at'],m)
        need(time_index[label] == start, 'trace/meta started_at mismatch')
        candidate=sources[f'{scope}/score-receipt']
        for fld,v in [('product',arm),('case',case),('run_id',run)]:
            if fld in candidate:
                need(candidate[fld]==v, 'declared receipt identity mismatch')
        if 'rep' in candidate:
            need(repp(candidate['rep'])==rep, 'declared receipt rep mismatch')
        envelope = all(fld in candidate for fld in ('product','case','run_id','rep'))
        provenance['repeat_receipt_identity_full' if envelope else 'repeat_receipt_directory_source_only'] += 1
        provenance['repeat_score_nested' if 'score' in candidate else 'repeat_score_flat'] += 1
        provenance['repeat_with_disclosed_judging_incident'] += 'judging_incident' in candidate
        y=reward(candidate.get('score',candidate),cfg,case)
        repeat[k]=Trial(arm,case,rep,start,stop,y)
        provenance['repeat_trace_meta_clock_matches'] += 1
        provenance['repeat_inherited_batch_is_formal'] += m.get('batch')=='r1030-formal-a1'
        provenance['repeat_created_date_is_formal'] += str(m.get('created_at','')).startswith('2026-10-29')
    need(set(formal)==set(itertools.product(ARMS,CASES,(1,))) and set(repeat)==set(itertools.product(ARMS,CASES,(1,2,3))),
         'cohort coverage mismatch')
    need(linked==set(review_keys) and len(linked)==8 and provenance['repeat_initial_valid']==22 and
         provenance['repeat_initial_pending-review']==3 and provenance['repeat_initial_infrastructure_invalid']==5,
         'incorrect exact override domain')
    return formal,repeat,initial,dict(provenance)


def range_or_none(xs):
    return [min(xs),max(xs)] if xs else None


def pair_edge(c,d):
    # Signed offset x added to Codex wall-clock endpoints makes this pair overlap iff lo<=x<=hi.
    lo,hi=d.start-c.stop,d.stop-c.start
    if lo > 0:
        order='codex_first'
    elif hi < 0:
        order='dsh_first'
    elif lo == 0 or hi == 0:
        order='touch'
    else:
        order='overlap'
    near=lo if lo>0 else (hi if hi<0 else 0)
    return {'reps':[c.rep,d.rep], 'order':order, 'start_offset_c_minus_d':c.start-d.start,
            'c_start_minus_d_end':c.start-d.stop, 'd_start_minus_c_end':d.start-c.stop,
            'codex_shift_for_overlap_interval':[lo,hi], 'closest_shift':near,
            'independent_one_second_order_still_strict':abs(near)>2,
            'reward_difference_d_minus_c':d.y-c.y}


def all_matching(edges):
    c_nodes=sorted({e['reps'][0] for e in edges})
    by={c:[e for e in edges if e['reps'][0]==c] for c in c_nodes}
    for options in itertools.product(*[[None]+by[c] for c in c_nodes]):
        assigned=[e for e in options if e is not None]
        if len({e['reps'][1] for e in assigned}) == len(assigned):
            yield assigned


def card(edges):
    ms=list(all_matching(edges))
    n=max(map(len,ms))
    best=[m for m in ms if len(m)==n]
    sums=range_or_none([sum(e['reward_difference_d_minus_c'] for e in m) for m in best]) if n else None
    return {'pairs':n,'optimal_matchings':len(best),'reward_diff_sum_range':sums}


def exact(n,d):
    return str(Fraction(n,d))


def combine(cards):
    n=sum(row['pairs'] for row in cards)
    sums=[sum(row['reward_diff_sum_range'][i] for row in cards if row['pairs']) for i in (0,1)] if n else None
    return {'pairs':n,'reward_diff_mean_range':None if sums is None else [exact(s,n) for s in sums]}


def partial(rows):
    observed=Counter((t.arm,t.y) for t in rows)
    d0,d1,c0,c1=(observed[k,y] for k,y in (('dsh',0),('dsh',1),('codex',0),('codex',1)))
    need(d0+d1 == c0+c1 and len(rows)==d0+d1+c0+c1 and d0+d1>0, 'balance assumption')
    n=len(rows)
    return {'slots':n,'pass':{'codex':c1,'dsh':d1},'observed_dsh_minus_codex':exact(d1-c1,n//2),
            'counts_c0_c1_d0_d1':[c0,c1,d0,d1],
            'average_potential_diff_d_minus_c_logical_bounds':[exact(-d0-c1,n),exact(d1+c0,n)]}


def panel(trials):
    rows=list(trials.values())
    anchor=min(t.start for t in rows)
    by={a:[t for t in rows if t.arm==a] for a in ARMS}
    bounds={a:[min(t.start for t in group)-anchor,max(t.stop for t in group)-anchor] for a,group in by.items()}
    graph={case:[pair_edge(c,d) for c,d in itertools.product(
                (t for t in by['codex'] if t.case==case),(t for t in by['dsh'] if t.case==case))]
           for case in CASES}
    edges=list(itertools.chain.from_iterable(graph.values()))
    caps=sorted(set(FIXED)|{abs(e['start_offset_c_minus_d']) for e in edges})
    n_per_case=len(by['dsh'])//len(CASES)
    groups={}
    for case,ee in graph.items():
        ds=sorted({abs(e['start_offset_c_minus_d']) for e in ee})
        first=next(k for k in ds if card([e for e in ee if abs(e['start_offset_c_minus_d'])<=k])['pairs']==n_per_case)
        smallest=min(abs(e['closest_shift']) for e in ee)
        groups[case]={'order_counts':dict(Counter(e['order'] for e in ee)),
                      'start_gap_range_c_minus_d':range_or_none([e['start_offset_c_minus_d'] for e in ee]),
                      'nearest_start_gap':ds[0],'first_full_match_start_caliper':first,
                      'smallest_relative_codex_clock_shift':sorted({e['closest_shift'] for e in ee if abs(e['closest_shift'])==smallest}),
                      'strict_order_preserved_1s':sum(e['independent_one_second_order_still_strict'] for e in ee),
                      'score':partial([t for t in rows if t.case==case]),'edges':ee}
    success=combine([card([e for e in ee if e['order'] in ('overlap','touch')]) for ee in graph.values()])
    runs=[]
    for cap in caps:
        crds={case:card([e for e in ee if abs(e['start_offset_c_minus_d'])<=cap]) for case,ee in graph.items()}
        runs.append({'seconds':cap,'total':combine(crds.values()),'by_case':crds})
    block_delta=bounds['codex'][0]-bounds['dsh'][1]
    reverse_delta=bounds['dsh'][0]-bounds['codex'][1]
    return {'relative_arm_windows':bounds,'envelope_c_minus_d_finish':block_delta,
            'envelope_d_minus_c_finish':reverse_delta,'order_counts':dict(Counter(e['order'] for e in edges)),
            'strict_preserved_edges_with_1s':sum(e['independent_one_second_order_still_strict'] for e in edges),
            'nearest_start_gap':min(abs(e['start_offset_c_minus_d']) for e in edges),
            'smallest_relative_codex_clock_shift':sorted({e['closest_shift'] for e in edges
                   if abs(e['closest_shift'])==min(abs(k['closest_shift']) for k in edges)}),
            'overlap_match':success,'cases':groups,'score':partial(rows),'calipers':runs,
            'first_full_match_start_caliper':next(r['seconds'] for r in runs if r['total']['pairs']==len(rows)//2)}


def worlds(formal,repeat):
    cs='tb-cargo-plan'
    ds=[t for t in repeat.values() if t.arm=='dsh' and t.case==cs]
    cc=[t for t in repeat.values() if t.arm=='codex' and t.case==cs]
    boundary=max(t.stop for t in ds)
    need(boundary < min(t.start for t in cc), 'cargo time-block witness not supported')
    need(all(t.y==(t.arm=='dsh') for t in ds+cc), 'cargo binary observations do not match fixed alternatives')
    # Early has [C=1,D=1] and later [C=0,D=0], versus [C=0,D=1] for every observed time.
    world_time={t:(int(t.start<=boundary),)*2 for t in ds+cc}
    world_product={t:(0,1) for t in ds+cc}
    control={t:(0,0) for t in formal.values() if t.case==cs}
    need(all(t.y==0 for t in control), 'formal cargo control no longer compatible')
    def describe(w):
        need(all(v[t.arm=='dsh']==t.y for t,v in w.items()), 'factual consistency')
        return {'slots':len(w),'both_treatment_answers_known_in_history':False,
                'conditional_average_effect':exact(sum(v[1]-v[0] for v in w.values()),len(w)),
                'encountered_potential_pairs':dict(Counter(f'{v[0]},{v[1]}' for v in w.values()))}
    return {'repeat_only_time':describe(world_time),'repeat_only_arm':describe(world_product),
            'formal_both_observed_zero_can_be_embedded_in_both_worlds':describe(control),
            'match_two_dates_with_one_constant_effect_required':False}


def controls():
    ds=[Trial('dsh','x',i,x,x,1) for i,x in enumerate((0,6,100),1)]
    cc=[Trial('codex','x',i,x,x,0) for i,x in enumerate((4,10,103),1)]
    ee=[pair_edge(c,d) for c,d in itertools.product(cc,ds)]
    near=[e for e in ee if abs(e['start_offset_c_minus_d'])<=5]
    chosen=[]
    for e in sorted(near,key=lambda v:abs(v['start_offset_c_minus_d'])):
        if not any(e['reps'][0]==p['reps'][0] or e['reps'][1]==p['reps'][1] for p in chosen):
            chosen.append(e)
    shuffled=[Trial(t.arm,t.case,[2,1,3][i],t.start,t.stop,t.y) for i,t in enumerate(cc)]
    altered=[pair_edge(c,d) for c,d in itertools.product(shuffled,ds)]
    labelled=max(abs(e['start_offset_c_minus_d']) for e in altered if e['reps'][0]==e['reps'][1])
    need(card(near)['pairs']==3 and len(chosen)==2 and labelled==10, 'precise synthetic disagreement')
    return {'caliper':5,'greedy':len(chosen),'exact':card(near)['pairs'],'relabel_minimum_same_label_caliper':labelled,
            'closed_touches_at_zero':pair_edge(Trial('codex','x',1,5,8,0),Trial('dsh','x',1,0,5,0))['order']}


def initial_views(repeat, initial):
    kept=[v for k,v in repeat.items() if initial[k]=='valid']
    subsets={c:[pair_edge(a,b) for a,b in itertools.product(
        (t for t in kept if t.case==c and t.arm=='codex'),
        (t for t in kept if t.case==c and t.arm=='dsh'))] for c in CASES}
    max_any=combine([card(s) for s in subsets.values()])
    max_overlap=combine([card([e for e in s if e['order'] in ('overlap','touch')]) for s in subsets.values()])
    dd={a:{'n':sum(t.arm==a for t in kept),'pass':sum(t.y for t in kept if t.arm==a)} for a in ARMS}
    return {'marginal':dd,'all_clock_edges':sum(map(len,subsets.values())),
            'all_clock_edges_by_case':{c:len(s) for c,s in subsets.items()},'unlimited_caliper':max_any,
            'overlap_only':max_overlap,'not_retroactive_causal_support':True}


def run(root, manifest):
    cfg,src=inputs(root,manifest)
    formal,repeat,initial,info=project(src)
    return {'schema':'two-cli-wall-clock-support-v2','source_paths':len(cfg['items']),
            'unique_git_blobs':len({x['oid'] for x in cfg['items'].values()}),'provenance':info,
            'formal':panel(formal),'repeat':panel(repeat),'repeat_initial_eligibility_view':initial_views(repeat,initial),
            'cargo_worlds':worlds(formal,repeat),'synthetic':controls()}


if __name__=='__main__':
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('repository',type=Path)
    cli.add_argument('--pins',type=Path,default=Path(__file__).resolve().with_name('pins-v2.json'))
    args=cli.parse_args()
    print(json.dumps(run(args.repository.resolve(),args.pins),indent=2,sort_keys=True,allow_nan=False))
