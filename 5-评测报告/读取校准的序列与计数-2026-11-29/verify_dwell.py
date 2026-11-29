#!/usr/bin/env python3
"""Inverse envelope bounds on eight held-FD nonproduct observations; no sampling."""
import argparse
from collections import Counter
from decimal import Decimal, ROUND_HALF_EVEN, localcontext
from hashlib import sha1, sha256
from functools import reduce
from itertools import combinations_with_replacement
import json
import os
from pathlib import Path
import subprocess

COMMIT = '2297074a0db904e71bb03bb0fa645ebd6b332cd9'
SOURCES = (
    ('3-表现现场/r20261104-read-detection/read-detection.json',
     '1c6b2f93539e9b9c582d54b59d219861e86c038e','c0cc4ac928dc6bce344f46ca93ead0e6e2c27a576879beef4bf2b2db4e58ae73'),
    ('5-评测报告/同对象同窗读取检测校准-2026-11-19/evidence.json','b64c763cbcfde13a78380c17c535c4853e556c4b',None),
)
MODES = ('envelope','start','midpoint','end','expand_1us')
HELD = ('read_long','open_no_read')
GOAL_NS = 800000000


def need(ok, msg):
    if not ok:
        raise ValueError(msg)


def read_pinned(repo):
    env = {k:v for k,v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL=os.devnull,GIT_NO_LAZY_FETCH='1',
               GIT_ALLOW_PROTOCOL='',GIT_NO_REPLACE_OBJECTS='1',GIT_TERMINAL_PROMPT='0')
    cmd = ['git','--no-replace-objects','-c','protocol.allow=never','-C',str(repo)]
    def git(*args):
        return subprocess.check_output(cmd+list(args),env=env)
    need(Path(git('rev-parse','--show-toplevel').decode().strip()).resolve()==repo,'not exact repository root')
    def load(path, oid, digest):
        need(git('rev-parse','--verify',COMMIT+':'+path).strip()==oid.encode(),'unexpected blob')
        raw=git('cat-file','blob',oid)
        need(sha1(b'blob '+str(len(raw)).encode()+b'\x00'+raw).hexdigest()==oid,'blob bytes')
        need(digest is None or sha256(raw).hexdigest()==digest,'source bytes')
        return json.loads(raw,parse_float=Decimal)
    return [load(*x) for x in SOURCES]


def ns(x):
    need(type(x) in (int,Decimal) and Decimal(x).is_finite(),'decimal time')
    return int((x*10**9).to_integral_value(rounding=ROUND_HALF_EVEN) if type(x) is Decimal else x*10**9)


def envelope_view(commands, horizon, mode):
    if mode=='envelope': return commands
    if mode=='expand_1us': return [(max(0,a-1000),min(horizon,b+1000),h) for a,b,h in commands]
    need(mode in ('start','midpoint','end'),'point view')
    def point(a,b):
        return a if mode=='start' else b if mode=='end' else (a+b)//2
    return [(point(a,b),point(a,b),h) for a,b,h in commands]


def cells(horizon, constraints):
    # A cell is (min O,max O,min C,max C) with C>O still required.
    n = [x for x in constraints if x[2] is False]
    p = [x for x in constraints if x[2] is True]
    max_open=min([horizon-1]+[b for a,b,_ in p]); min_close=max([1]+[a+1 for a,b,_ in p])
    cuts=sorted({0,max_open+1}|{a+1 for a,b,_ in n if 0<a+1<=max_open})
    out=[]
    for lo,next_lo in zip(cuts,cuts[1:]):
        hi=next_lo-1
        cap=min([horizon]+[b for a,b,_ in n if a>=lo])
        hi=min(hi,cap-1)
        if lo<=hi and min_close<=cap:
            out.append((lo,hi,min_close,cap))
    return out


def merge(intervals):
    merged=[]
    for a,b in sorted(intervals):
        need(a<=b,'inverted interval')
        if merged and a<=merged[-1][1]+1:
            merged[-1][1]=max(merged[-1][1],b)
        else:
            merged.append([a,b])
    return merged


def duration_set(regions):
    return merge((max(1,c-b),d-a) for a,b,c,d in regions)


def agreement(a,b):
    return merge((max(s,u),min(t,v)) for s,t in a for u,v in b if max(s,u)<=min(t,v))


def share(sets):
    return [] if not sets else reduce(agreement,sets)


def direct_witness(open_,close,horizon,commands):
    if not (0<=open_<close<=horizon): return False
    for s,e,hit in commands:
        if hit is True and max(s,open_)>min(e,close-1): return False
        if hit is False and not (s<open_ or e>=close): return False
    return True


def witness(duration, regions, horizon, commands):
    for a,b,c,d in regions:
        first=max(a,c-duration)
        last=min(b,d-duration)
        if first<=last and duration>0:
            pair=[first,first+duration]
            need(direct_witness(*pair,horizon,commands),'bad endpoint witness')
            return pair
    return None


def summarize(horizon,commands):
    regions=cells(horizon,commands); intervals=duration_set(regions)
    args=(regions,horizon,commands)
    endpoints=[[x,witness(x,*args)] for a,b in intervals for x in sorted({a,b})]
    need(all(pair is not None for x,pair in endpoints),'unattained duration extreme')
    return {'duration_ns':intervals,'duration_end_witness':endpoints,'nominal_open_close':witness(GOAL_NS,*args)}


def controls():
    def truth(t,commands):
        return [(o,c) for o in range(t) for c in range(o+1,t+1)
                if all(h is None or any((o<=x<c)==h for x in range(s,e+1)) for s,e,h in commands)]
    def compare(t,commands):
        cells_=cells(t,commands)
        want=set(truth(t,commands))
        got={(o,c) for a,b,d,e in cells_ for o in range(a,b+1) for c in range(max(o+1,d),e+1)}
        need(want==got,'small-domain joint mismatch')
        cover={x for a,b in duration_set(cells_) for x in range(a,b+1)}
        need(cover=={c-o for o,c in want},'small-domain duration mismatch')
    cases=0
    for t in range(1,6):
        options=[(s,e,h) for s in range(t+1) for e in range(s,t+1) for h in (True,False,None)]
        for length in (0,1,2):
            for commands in combinations_with_replacement(options,length):
                compare(t,commands); cases+=1
    near=[(4,[(1,1,True),(2,2,False),(3,3,True)],[]),
          (4,[(1,1,True),(2,2,None),(3,3,True)],[[3,4]]),
          (2,[(0,0,True),(1,1,False)],[[1,1]]),
          (3,[(1,2,True),(1,2,False)],[[1,2]]),
          (4,[(0,0,True),(4,4,False)],[[1,4]]),
          (4,[(4,4,True)],[])]
    for t,command,want in near:
        compare(t,command)
        need(duration_set(cells(t,command))==want,'named support')
    return {'exhaustive':cases,'named':len(near)}


def project_trials(doc):
    need(doc['schema']=='read-detection-public-v1' and doc['experiment_kind']=='synthetic_sensor_calibration'
         and doc['scope']['read_event_audit'] is False and doc['product']['starts']==0
         and doc['product']['file_read_denominator']==0 and doc['product']['detection_rate'] is None,'not fixed nonproduct source')
    rows=doc['trials']
    want=Counter(read_long=4,read_short=12,open_no_read=4,idle=4,read_mid=4)
    need(Counter(x['group'] for x in rows)==want and [x['sequence_index'] for x in rows]==list(range(1,29)),'trial population')
    ids=set()
    out={}
    for r in rows:
        label=r['trial_id']; group=r['group']
        need(label not in ids,'duplicate trial'); ids.add(label)
        if group not in HELD: continue
        is_read=group=='read_long'
        need(r['operation']==('read' if is_read else 'open_without_read') and ns(r['planned_hold_s'])==GOAL_NS,'held modality or setting')
        truth=r['ground_truth']; need(truth== (doc['fixture'] if is_read else {'content_sha256':None,'content_bytes':None}),'held fixture truth')
        t=ns(r['trial_duration_s']); prev=0; commands=[]; counts=Counter()
        for j,m in enumerate(r['samples'],1):
            s0=m['start_offset_s']; s=ns(s0); e=ns(s0+m['duration_s']); typ=m['status']; h=m['fd_match']
            need(type(h) is bool and typ in ('sampled','no_fd_or_process_ended','error') and (typ=='sampled' or not h),'unrecognized observation')
            need(type(m['sample_index']) is int and m['sample_index']==j and 0<=prev<=s<=e<=t,'outside command envelope')
            commands.append((s,e,h if typ=='sampled' else None));prev=e;counts[typ]+=1
        need(any(h is True for s,e,h in commands),'no held hit')
        out[label]=(group,t,commands,counts)
    need(len(out)==8,'held panel size')
    return out


def group(rows, label='all'):
    panels={k:v for k,v in rows.items() if label=='all' or v[0]==label}
    horizon=min(v[1] for v in panels.values())
    out={}
    for mode in MODES:
        viewed=[(t,envelope_view(raw,t,mode)) for kind,t,raw,cnts in panels.values()]
        each=[summarize(t,commands) for t,commands in viewed]
        # Beyond the joint horizon, a hit makes the shared relative interval impossible;
        # a miss has an outside witness and contributes no constraint.
        below=all(s<horizon for t,commands in viewed for s,e,h in commands if h is True)
        common_rect=[];known_joint=[]
        if below:
            for _,commands in viewed:
                for s,e,h in commands:
                    if h is True and s<horizon: known_joint.append((s,min(e,horizon),h))
                    if h is False and e<horizon: known_joint.append((s,e,h))
            common_rect=cells(horizon,known_joint)
        common=summarize(horizon,known_joint) if common_rect else {'duration_ns':[],'duration_end_witness':[],'nominal_open_close':None}
        for _,pair in common['duration_end_witness']+[(GOAL_NS,common['nominal_open_close'])]:
            need(pair is None or all(direct_witness(*pair,t,commands) for t,commands in viewed),'joint-origin witness')
        separate=share([x['duration_ns'] for x in each])
        read=[x['duration_ns'] for x,(kind,_,_,_) in zip(each,panels.values()) if kind==HELD[0]]
        opening=[x['duration_ns'] for x,(kind,_,_,_) in zip(each,panels.values()) if kind==HELD[1]]
        directions=None
        if read and opening and all(read) and all(opening):
            read_long_possible=min(x[-1][1] for x in read)>max(x[0][0] for x in opening)
            read_short_possible=max(x[0][0] for x in read)<min(x[-1][1] for x in opening)
            directions=[read_long_possible,read_short_possible]
        out[mode]={'shared_duration_ns':separate,'shared_relative_open_close':common,
                   'strict_all_read_longer_or_shorter_possible':directions,
                   'each_nominal_count':sum(x['nominal_open_close'] is not None for x in each)}
    return out


def independent_pair(doc):
    need(doc['format']=='local-read-fd-paired-derived-v2' and doc['clock']=='CLOCK_MONOTONIC'
         and doc['product_read_truth'] is None and doc['contamination_upper_bound'] is None,'independent source boundary')
    out={}
    for row in doc['pairs']:
        name=row['pair']; arms=row['arms']; read,open_=arms; sample=row['sample']
        need(name in ('long','short') and name not in out and [a['role'] for a in arms]==['read','open_only']
             and all(a['opened_on_target'] is True for a in arms),'paired roster')
        need(read['action']=='os.read' and read['bytes']==512 and read['final_offset']-read['initial_offset']==512
             and open_['action']=='no_content_read_marker' and open_['sha256'] is None
             and open_['bytes'] is None and open_['initial_offset']==open_['final_offset'],'wrong phase truth')
        for a in arms:
            stamps=[a[k] for k in ('open_start_ns','open_end_ns','pre_fstat_ns','action_start_ns','action_end_ns','post_fstat_ns','close_start_ns','close_end_ns')]
            need(all(type(t) is int for t in stamps) and stamps==sorted(stamps),'phase time order')
        def cross(k,l):return [max(a[k] for a in arms),min(a[l] for a in arms)]
        guaranteed=cross('open_end_ns','close_start_ns'); possible=cross('open_start_ns','close_end_ns')
        after=cross('post_fstat_ns','close_start_ns'); after[1]=min(after[1],row['planned_hold_ns'])
        ss,se=sample['start_ns'],sample['end_ns']; need(type(ss) is int and type(se) is int and ss<se,'paired sample')
        def relations(interval):return [interval[0]<=ss and se<=interval[1],max(interval[0],ss)<min(interval[1],se)]
        need(guaranteed[0]<guaranteed[1] and after[0]<after[1],'no joint hold')
        open_phase=all(a['open_start_ns']<=row['phase_tolerance_ns'] and a['pre_fstat_ns']<=row['planned_action_ns']+row['phase_tolerance_ns'] for a in arms)
        action_phase=all(abs(a['action_start_ns']-row['planned_action_ns'])<=row['phase_tolerance_ns'] for a in arms)
        observed=sample['exact_FD_target_matches_read_then_open_only']
        need((name=='long' and row['truth_pair_qualified'] is True and observed==[True,True] and sample['exit']==0)
             or (name=='short' and row['truth_pair_qualified'] is False and observed is None and sample['exit']==1),'fixed decision status')
        out[name]={'common_hold_guaranteed_ns':guaranteed,'common_hold_broad_geometry_ns':possible,
                   'post_action_common_with_plan_ns':after,'sample_ns':[ss,se],
                   'sample_inside_or_intersects':{k:relations(v) for k,v in
                       [('hold_guaranteed',guaranteed),('hold_broad',possible),('post_action',after)]},
                   'hold_duration_boundary_by_arm_ns':[[a['close_start_ns']-a['open_end_ns'],a['close_end_ns']-a['open_start_ns']] for a in arms],
                   'read_action_ns':[read['action_start_ns'],read['action_end_ns']],
                   'phase_checks_diagnostic':[open_phase,action_phase],
                   'fixed_fd_result':observed,'fixed_truth_pair_qualified':row['truth_pair_qualified']}
    need(set(out)=={'long','short'},'paired sources missing')
    return out


def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--repo',type=Path,required=True);args=p.parse_args()
    with localcontext() as context:
        context.prec=60
        doc,pair=read_pinned(args.repo.resolve(strict=True))
        trials=project_trials(doc)
        result={'input_commit':COMMIT,'held_only':len(trials),'planned_ns':GOAL_NS,
                'intervals_closed_for_integer_duration':True,'status_none_not_miss':True,
                'test':controls(),
                'trials':{k:{'group':g,'horizon_ns':t,'sensor_counts':dict(counts),
                             'views':{m:summarize(t,envelope_view(commands,t,m)) for m in MODES}}
                          for k,(g,t,commands,counts) in trials.items()},
                'groups':{g:group(trials,g) for g in (*HELD,'all')},'independent_pair':independent_pair(pair)}
        for v in result['trials'].values():
            env=v['views']['envelope']['duration_ns']
            for mode in ('start','midpoint','end'):
                point=v['views'][mode]['duration_ns']; need(agreement(point,env)==point,'point is not a subset')
            need(agreement(env,v['views']['expand_1us']['duration_ns'])==env,'envelope is not a subset')
    print(json.dumps(result,sort_keys=True,ensure_ascii=False,indent=2))


if __name__=='__main__': main()
