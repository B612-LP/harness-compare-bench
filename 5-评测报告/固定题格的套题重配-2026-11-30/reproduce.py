#!/usr/bin/env python3
"""Recompute finite historical bundle-coupling supports without executing archived code."""
import argparse
from collections import Counter
from decimal import Decimal, ROUND_HALF_UP
from fractions import Fraction
import hashlib
from itertools import permutations, product
import json
from math import prod
from pathlib import Path
import subprocess
import sys

PIN = 'c8d68f058d8f193d512e425a6affda5668f1f55b152e96dd3c2a543c0a279605'
BASE = '5-评测报告/可重复性-n3-2026-10-29/'
V1, V23, NOTES = (BASE+s for s in ('verify-matrix-selftest-r1030.json','verify-matrix-r1031-n3.json','RESULTS.md'))
MAIN = '5-评测报告/可信冻结-2026-10-29-v2/official-main-table.json'
PREV = '5-评测报告/A轨权重敏感性-2026-11-19/README.md'
TASKS = {'bird-ca-schools-15': 15, 'dabstep-payments-10': 10, 'exercism-py-6': 6, 'lcb-recent-hard-4': 4, 'tb-cargo-plan': 27}
ARMS = ('codex', 'dsh')
SCALE = 540
P = tuple(permutations(range(3)))
M = (0,1,2)
MODES = {'F': ('actual',False), 'S2': ('shared',True), 'I2': ('independent',True), 'S3': ('shared',False), 'I3': ('independent',False)}


def require(ok, name):
    if not ok:
        raise ValueError(name)


def pairs(items):
    out = {}
    for k, val in items:
        require(k not in out, 'duplicate JSON object member')
        out[k] = val
    return out


def unpack(raw):
    return json.loads(raw.decode('utf-8'), object_pairs_hook=pairs, parse_float=Decimal, parse_constant=lambda s: (_ for _ in ()).throw(ValueError(s)))


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


class Sources:
    def __init__(self, repo, file):
        raw = Path(file).read_bytes()
        require(sha(raw) == PIN, 'fixed manifest digest mismatch')
        manifest = unpack(raw)
        require(set(manifest) == {'commit','paths'} and set(manifest['paths']) == {V1,V23,MAIN,NOTES,PREV}, 'fixed manifest roles')
        self.root, self.manifest = Path(repo).resolve(), manifest
        self.data = {}
        for path, pin in manifest['paths'].items():
            require(set(pin) == {'git_blob','sha256'}, 'pin dimensions')
            oid = self.git('rev-parse','--verify',f"{manifest['commit']}:{path}").decode('ascii').strip()
            require(oid == pin['git_blob'], 'fixed Git path object')
            obj = self.git('cat-file','blob',oid)
            require(sha(obj) == pin['sha256'], 'object SHA-256 mismatch')
            self.data[path] = obj

    def git(self, *args):
        return subprocess.run(['git','-C',str(self.root),*args],check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE).stdout

    def json(self, path):
        return unpack(self.data[path])


def point(n):
    r = Fraction(100*n,SCALE)
    return f'{r.numerator}/{r.denominator}'


def display(n, d):
    return (Decimal(n*100)/Decimal(d)).quantize(Decimal('0.01'), rounding=ROUND_HALF_UP)


def values(src):
    matrices = [src.json(V1),src.json(V23)]
    book = src.json(MAIN)
    require(book['rule_version']=='freeze-20261029-v2', 'formal rule scope')
    membership = book['groups']['A_same_model']
    require(type(membership) is list and len(membership)==len(set(membership))==10, 'formal member uniqueness')
    coords = {}
    events, runs, formal = set(),set(),set()
    mismatches, lcb = [], []
    for i, (matrix, ranks) in enumerate(zip(matrices, ((1,), (2,3)))):
        batch = ('r1030', 'r1031')[i]
        require(matrix['profile']==batch and matrix['scoring_constants']['totals']==TASKS, 'matrix profile/denominators')
        require(len(matrix['runs']) == 10*len(ranks), 'exact rows in profile')
        for row in matrix['runs']:
            p,q,r = (row[x] for x in ('product','case','rep'))
            require(p in ARMS and q in TASKS and type(r) is int and r in ranks and (p,q,r) not in coords, 'unique typed cohort coordinate')
            event, run = row['event_id'],row['run_id']
            event_exp = f'formal-a1-{p}-{q}-01' if r==1 else f'var-n3-{p}-{q}-r{r}'
            run_exp = f'r1030-{p}-{q}' if r==1 else f'r1031-{p}-{q}-r{r}'
            require(event==event_exp and run==run_exp and event not in events and run not in runs, 'typed event/run identity')
            events.add(event); runs.add(run)
            checks = row['checks']
            require(checks['a_checker_sha']['receipt_sha']==checks['a_checker_sha']['frozen_config_sha'], 'recorded checker checksum mismatch')
            c = checks['c_weighted_recompute']; n,d,reward = c['earned'],c['expected_denominator'],c['reward_stdout']
            require(type(n) is type(d) is type(reward) is int and d==TASKS[q] and 0<=n<=d and reward in (0,1), 'score/reward type or denominator')
            require(type(c['reward_meta']) is int and c['reward_meta']==reward and type(row['recomputed']['reward']) is int and row['recomputed']['reward']==reward, 'reward carrier mismatch')
            require(all(c[k]==display(n,d) for k in ('weighted_stdout','weighted_meta','weighted_recomputed')) and row['recomputed']['weighted']==display(n,d), 'fixed rounded display mismatch')
            rc = c['receipt_crosscheck']
            require(set(rc)=={'present','earned_match','possible_match','reported_match','reward_match','rule_version_match'} and all(rc[k] is True for k in rc if k!='reported_match'), 'receipt comparison shape')
            coord=f'{p}/{q}/r{r}'
            if rc['reported_match'] is False:
                mismatches.append(coord)
                require(c['status']=='fail', 'fixed precision diagnostic missing')
            else:
                require(rc['reported_match'] is True and c['status']=='pass', 'unexplained score failure')
            threshold = c['threshold_consistency']
            if q=='lcb-recent-hard-4':
                require(type(threshold['threshold']) is int and threshold['threshold']==2 and threshold['match'] is False, 'preserve LCB diagnostic conflict')
                lcb.append(coord)
            elif threshold['threshold'] is not None:
                require(threshold['match'] is True, 'unexpected threshold diagnostic')
            coords[p,q,r] = (n,d,reward)
            if r==1:
                formal.add(event)
    require(set(coords)==set(product(ARMS,TASKS,range(1,4))) and formal==set(membership), 'full 30/10 census')
    require(mismatches==[f'codex/tb-cargo-plan/r{r}' for r in (2,3)] and len(lcb)==6, 'fixed old exceptions')
    require('codex spread = 21.11' in src.data[NOTES].decode() and '同标签' in src.data[PREV].decode(), 'historical statement anchors')
    return coords,{'formal_members':len(formal),'coordinates':len(coords),'recorded_display_precision_diagnostic':mismatches,'prior_LCB_threshold_conflicts':sorted(lcb),'strict_old_check_reinstated':False}


def add(a,b):
    return tuple(x+y for x,y in zip(a,b))


def valid_perm(a, keep):
    return len(a)==3 and all(type(x) is int for x in a) and set(a)=={0,1,2} and (not keep or a[0]==0)


def column_key(cc,dd,pa,pb,kind,keep):
    require(valid_perm(pa,keep) and valid_perm(pb,keep), 'per task each old coordinate exactly once')
    require(kind!='shared' or pa==pb, 'declared paired label constraint')
    require(kind!='actual' or pa==pb==M, 'fixed actual assembly only')
    return tuple(rows[i][j] for j in (0,1) for rows,p in ((cc,pa),(dd,pb)) for i in p)


def options(cc,dd,kind,keep):
    ps=tuple(p for p in P if not keep or p[0]==0)
    if kind=='actual':
        choices=[(M,M)]
    elif kind=='shared':
        choices=[(p,p) for p in ps]
    else:
        choices=product(ps,repeat=2)
    out={}
    for a,b in choices:
        k=column_key(cc,dd,a,b,kind,keep)
        m,w=out.get(k,(0,(a,b)))
        out[k]=(m+1,min(w,(a,b)))
    return out


def worlds(columns, kind, keep):
    column_states=[options(cc,dd,kind,keep) for cc,dd in columns]
    states={(0,)*12:(1,())}
    for local in column_states:
        next_={}
        for a,(n,plan) in states.items():
            for b,(m,pair) in local.items():
                k=add(a,b)
                prior,(way)=next_.get(k,(0,plan+(pair,)))
                next_[k]=(prior+n*m,min(way,plan+(pair,)))
        states=next_
    # Independently recombine only locally distinct typed outcomes and use multiplicities.
    # Constant columns collapse to one; neither path assumes equivalence up to relabelling rows.
    brute=Counter()
    for local in product(*(tuple(x.items()) for x in column_states)):
        keys=tuple(k for k,_ in local)
        brute[tuple(sum(k[i] for k in keys) for i in range(12))]+=prod(m for _,(m,_) in local)
    require(brute=={k:n for k,(n,_) in states.items()}, 'independent weighted state recombination')
    count=1 if kind=='actual' else (2 if keep else 6)**(len(columns)*(1 if kind=='shared' else 2))
    require(sum(brute.values())==count, 'label count and state multiplicity disagree')
    return states,count,[len(s) for s in column_states]


def sign(x):
    return (x>0)-(x<0)


def score_shape(k):
    a,b,c,d=k[:3],k[3:6],k[6:9],k[9:]
    spreads=(max(a)-min(a),max(b)-min(b))
    delta=tuple(x-y for x,y in zip(a,b))
    bdelta=tuple(x-y for x,y in zip(c,d))
    return a,b,c,d,spreads,delta,bdelta


def json_witness(state, plan, columns, kind, keep):
    observed=(0,)*12
    for col,(p,q) in zip(columns,plan):
        observed=add(observed,column_key(*col,p,q,kind,keep))
    require(observed==state and len(plan)==len(columns), 'rescan witness did not reconstruct state')
    a,b,c,d,s,dd,bd=score_shape(state)
    return {'codex_weighted':[point(x) for x in a], 'dsh_weighted':[point(x) for x in b], 'codex_reward':list(c), 'dsh_reward':list(d), 'weighted_delta':[point(x) for x in dd], 'reward_delta':list(bd), 'spread':[point(x) for x in s], 'source_reps':{case:{'codex':[x+1 for x in p], 'dsh':[x+1 for x in q]} for case,(p,q) in zip(TASKS,plan)}}


def analyze(columns, actual, name, kind, keep):
    states,label_count,local=worlds(columns,kind,keep)
    keys=sorted(states)
    actual_score=score_shape(actual)
    a0,b0,c0,d0=actual_score[:4]
    exact_gap=abs(actual_score[-2][0]); historical_alt=Fraction(3074,100)
    profile_hist=Counter(); product_spread=Counter(); sig_positions=Counter(); binary_pattern=Counter(); saved={}
    projections={}
    for k in keys:
        a,b,c,d,(sa,sb),dd,bd=score_shape(k)
        n=states[k][0]
        require(sum(a)==sum(a0) and sum(b)==sum(b0), 'mean not invariant')
        require(sorted(c)==sorted(c0) and sorted(d)==sorted(d0), 'observed reward multiset not invariant')
        if keep or kind=='actual':
            require((a[0],b[0],c[0],d[0])==(a0[0],b0[0],c0[0],d0[0]), 'formal profile moved actual r1')
        signed=tuple(sign(x) for x in dd)
        signs=tuple(signed.count(x) for x in (-1,0,1))
        profile_hist[signs]+=n; product_spread[sign(sa-sb)]+=n; sig_positions[signed]+=n; binary_pattern[tuple(sign(x) for x in bd)]+=n
        projections[k]=(sa,sb,dd,bd,signs)
    def witness_key(values, transformed, smallest):
        selector=min if smallest else max
        val=selector(values, key=transformed)
        return json_witness(val,states[val][1],columns,kind,keep)
    for i,p in enumerate(ARMS):
        for small in (True,False):
            saved[f'{p}_spread_{"min" if small else "max"}']=witness_key(keys,lambda k: projections[k][i],small)
    for name2,fn,small in (('minimum_same_position_delta',lambda k:min(projections[k][2]),True),('maximum_same_position_delta',lambda k:max(projections[k][2]),False),('smallest_spread_difference',lambda k:projections[k][0]-projections[k][1],True),('largest_spread_difference',lambda k:projections[k][0]-projections[k][1],False)):
        saved[name2]=witness_key(keys,fn,small)
    def span(fn):
        opts={v for key in keys for v in fn(projections[key])}
        return [point(min(opts)),point(max(opts))]
    def frequencies(ctr):
        return [[list(k),n] for k,n in sorted(ctr.items())]
    def support(f):
        return sorted({f(k) for k in keys})
    return {
        'label_choices':label_count, 'distinct_ordered_joint_states':len(states), 'distinct_local_typed_states':local,
        'per_arm_spread_range':{p:span(lambda a:(a[i],)) for i,p in enumerate(ARMS)},
        'codex_minus_dsh_spread_range':span(lambda p:(p[0]-p[1],)),
        'codex_spread_relations':[[k,product_spread[k]] for k in (-1,0,1)],
        'spread_vs_exact_formal_gap_signs':{p:support(lambda k:sign(projections[k][i]-exact_gap)) for i,p in enumerate(ARMS)},
        'spread_vs_old_inexact_anchor_signs':{p:support(lambda k:sign(Fraction(100*projections[k][i],SCALE)-historical_alt)) for i,p in enumerate(ARMS)},
        'same_position_delta_range':span(lambda p:p[2]), 'same_position_delta_per_position':{str(i+1):span(lambda p:(p[2][i],)) for i in range(3)},
        'weighted_sign_count_profiles':frequencies(profile_hist), 'weighted_sign_sequences':frequencies(sig_positions), 'reward_sign_sequences':frequencies(binary_pattern),
        'uniform_weighted_direction_possible':{str(s):any(code==(s,)*3 for code in sig_positions) for s in (-1,0,1)},
        'weighted_reverse_possible_when_old_binary_not_negative':any(any(x<0 and y>=0 for x,y in zip(p[2],p[3])) for p in projections.values()),
        'ancillary':{'mean_unchanged': True,'binary_multisets_unchanged':True,'formal_position_held':keep or kind=='actual','same_task_original_cross_arm_pair_preserved':kind in ('actual','shared')},
        'witnesses':saved,
    }


def controls(columns):
    x=((0,0),(0,0),(20,1)); y=((0,0),(0,0),(0,0));
    toy,n,_=worlds([(x,y)],'independent',False)
    require(n==36 and len(toy)==3 and {m for m,_ in toy.values()}=={12},'tied-value labels still count')
    def rejected(fn):
        try:
            fn()
        except ValueError:
            return True
        return False
    result={'tied_value_labels_36_to_3':True,'reuse_source_rep_refused':rejected(lambda:column_key(x,y,(0,0,2),M,'independent',False)), 'move_r1_refused_in_fixed_profile':rejected(lambda:column_key(x,y,(1,0,2),M,'independent',True)), 'independent_perm_refused_in_shared_profile':rejected(lambda:column_key(x,y,(1,0,2),M,'shared',False)),'binary_equal_can_hide_weighted_reverse':score_shape(column_key(((10,0),(20,0),(30,0)),((20,0),(10,0),(30,0)),M,M,'actual',False))[-2:]==((-10,10,0),(0,0,0))}
    require(all(result.values()) and len(columns)==len(TASKS),'control failed')
    return result


def project(src):
    vc,admission=values(src)
    cols=[]
    for q in TASKS:
        col=[]
        for p in ARMS:
            columns=[]
            for r in range(1,4):
                n,d,b=vc[p,q,r]
                require(SCALE%d==0,'scale exactness')
                columns.append((n*(SCALE//d),b))
            col.append(tuple(columns))
        cols.append(tuple(col))
    actual=(0,)*12
    for cc,dd in cols:
        actual=add(actual,column_key(cc,dd,M,M,'actual',False))
    a,b,c,d,sp,delta,bd=score_shape(actual)
    require(delta[0]==4 and delta[1]==0 and c==(3,3,4) and d==(3,3,3),'fixed original directions')
    return {
        'release_scope':'Historical arithmetic; no run, no causal attribution or new ranking.',
        'input_count':len(src.data),'task_order':list(TASKS),'admission':admission,
        'cell_input':{p:{q:[[vc[p,q,r][0],vc[p,q,r][1],vc[p,q,r][2]] for r in range(1,4)] for q in TASKS} for p in ARMS},
        'actual':json_witness(actual,((M,M),)*len(TASKS),cols,'actual',False),
        'fixed_across_three_historical_mean':{'codex':point(Fraction(sum(a),3)),'dsh':point(Fraction(sum(b),3)),'codex_minus_dsh':point(Fraction(sum(delta),3)), 'reward':{'codex_sorted':sorted(c),'dsh_sorted':sorted(d)}},
        'thresholds':{'exact_abs_formal_gap':point(abs(delta[0])), 'display_anchor':'0.74','old_downgraded_anchor':'30.74'},
        'profiles':{name:analyze(cols,actual,name,kind,keep) for name,(kind,keep) in MODES.items()},'controls':controls(cols),
    }


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--repo', type=Path,default=Path('.'))
    cli.add_argument('--pins', type=Path,default=Path(__file__).with_name('pins.json'))
    args=cli.parse_args()
    try:
        result=project(Sources(args.repo,args.pins))
    except (OSError, ValueError, KeyError, TypeError, subprocess.CalledProcessError) as e:
        print(f'projection refused: {type(e).__name__}: {e}',file=sys.stderr)
        return 2
    print(json.dumps(result,ensure_ascii=False,indent=2,sort_keys=True))
    return 0


if __name__=='__main__':
    raise SystemExit(main())
