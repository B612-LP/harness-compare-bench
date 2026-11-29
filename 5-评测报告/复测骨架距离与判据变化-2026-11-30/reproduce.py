#!/usr/bin/env python3
"""Replay joint process/score comparisons from 36 fixed public derived or receipt blobs."""
from collections import Counter
from decimal import Decimal
from fractions import Fraction
import hashlib
from itertools import combinations
import json
from pathlib import Path
import subprocess
import sys


COMMIT = 'e01e808fefe1e5da962e5ac3fa1df600ff65b294'
PIN = '5cf962369a6766a351e9a4e6d2f437c606f715110e7da26f6811101d0628fcd3'
CASES = ('bird-ca-schools-15', 'dabstep-payments-10', 'exercism-py-6', 'lcb-recent-hard-4', 'tb-cargo-plan')
REPS = (1, 2, 3)
TYPES = {'turn/start','turn/end','step/start','step/end','assistant/message','tool/call','tool/result'}
METRICS = ('bag','order','step','order_penalty')
SURFACES = ('reward','score','vector')
EXPECTED = {'bird-ca-schools-15':(15,19), 'dabstep-payments-10':(10,12), 'exercism-py-6':(6,7),
            'lcb-recent-hard-4':(4,5), 'tb-cargo-plan':(27,30)}


def need(value, why):
    if not value:
        raise ValueError(why)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def fixed(root, manifest):
    pin = manifest.read_bytes()
    need(sha(pin)==PIN, 'manifest commitment')
    registry = json.loads(pin)
    need(registry['commit']==COMMIT, 'commit')
    item = registry['items']
    slots = {f'dsh__{case}__r{i}' for case in CASES for i in REPS}
    need(set(item) == {'K','pair','tri','adjudications','trace','review'} |
         {s+':'+k for s in slots for k in ('stdout','receipt')}, 'fixed pins')
    values = {}
    for k, info in item.items():
        path, oid = info['path'], info['oid']
        need(not path.startswith('/') and ':' not in path and
             not set(path.split('/')) & {'','.','..'}, 'path')
        def git(*args):
            return subprocess.check_output(['git','-C',str(root),*args],timeout=20)
        tree = git('ls-tree','--full-tree','-z',COMMIT,'--',path)
        need(tree == f'100644 blob {oid}\t{path}\0'.encode(), 'tree: '+k)
        raw = git('cat-file','blob',oid)
        need(len(raw)==info['bytes'] and sha(raw)==info['sha256'], 'blob: '+k)
        values[k] = json.loads(raw)
    return values, len({x['oid'] for x in item.values()})


def words_and_roster(data):
    dsh={f'dsh__{case}__r{i}':(case,i) for case in CASES for i in REPS}
    trace_rows=data['trace']['dsh']['incidents']
    need(data['trace']['batch']=='r1109-mech-n3' and len(trace_rows)==15 and
         {x['slot'] for x in trace_rows}==set(dsh), 'trace roster')
    k=data['K']
    need(k['schema']=='mech-seq-v2-projection-v1' and k['protocol']['version']=='v2.1' and
         set(k['protocol']['partition']['K'])==TYPES and len(k['slots'])==15, 'K scope')
    words={}; historical_labels=Counter(); n_prefixed=0
    trace_by_slot={x['slot']:x for x in trace_rows}
    for row in k['slots']:
        s=row['slot']; case,i=dsh[s]; w=tuple(row['k_sequence'])
        occurrences=Counter(w)
        need(s not in words and row['case']==case and row['rep']==i and row['status']=='ok' and w and
             len(w)==row['k_event_count'] and set(w)<=TYPES and
             all(occurrences[x]==row['type_counts'].get(x,0) for x in TYPES), 'K binding: '+s)
        words[s]=w
        historical_labels[row['meta_batch_label']]+=1
        if 'new_sha' in trace_by_slot[s]:
            prefix=trace_by_slot[s]['new_sha']
            need(type(prefix) is str and len(prefix)==16 and row['trace_sha256'].startswith(prefix),'replacement trace prefix')
            n_prefixed+=1
    need(historical_labels=={'r1030-formal-a1':12,'r1109-mech-n3':3} and n_prefixed==3,'disclosed trace label exception')
    review=data['review']['verdicts']
    need(isinstance(review,dict),'review shape')
    audited = {}
    for row in data['adjudications']:
        ident=row['identity']
        if ident['product']!='dsh':
            continue
        case,i=ident['case_id'],int(ident['rep']); s=f'dsh__{case}__r{i}'
        nid=f'mech-n3-dsh-{case}-r{i}'; rid=f'r1109-dsh-{case}-r{i}'
        need(s not in audited and s in dsh and ident['category']=='product_run' and ident['group']=='A_same_model'
             and row['event_id']==ident['event_id']==nid and row['run_id']==ident['run_id']==rid, 'adjudication binding')
        old=row['final_adjudication']; decision=review.get(s)
        if decision is None:
            need(old=='valid', 'missing recovery')
            final=old
        else:
            need(decision['in_run_adjudication']==old and old!='valid', 'review changes wrong source')
            final=decision['final_adjudication']
        need(final=='valid', 'not valid in fixed scope')
        audited[s]={'initial':old,'final':final}
    need(set(audited)==set(dsh) and Counter(x['initial'] for x in audited.values())=={'valid':12,'pending-review':3},'admission recount')
    return dsh,words,audited,{'historical_batch_labels':historical_labels,'replacement_sha_prefix_matches':n_prefixed}


def lcs(a,b,weight=lambda _:1):
    prev=[0]*(len(b)+1)
    for x in a:
        row=[0]
        for j,y in enumerate(b):
            row.append(max(row[-1],prev[j+1],prev[j]+weight(x) if x==y else 0))
        prev=row
    return prev[-1]


def segment(word):
    ret=[]; current=None; step=None
    for tag in word:
        if tag=='turn/start':
            if current is not None:
                return None
            current=([],[[]])
        elif tag=='turn/end':
            if current is None or step is not None:
                return None
            ret.append(current); current=None
        elif current is None:
            return None
        elif tag=='step/start':
            if step is not None:
                return None
            step=[tag]
        elif tag=='step/end':
            if step is None:
                return None
            current[1][-1].append(tuple(step+[tag])); step=None
        elif step is not None:
            step.append(tag)
        else:
            current[0].append(tag); current[1].append([])
    if current is not None or not ret:
        return None
    return ret


def metrics(a,b):
    total=len(a)+len(b)
    need(total>0,'empty derived word')
    c=sum((Counter(a)&Counter(b)).values()); l=lcs(a,b)
    sa,sb=segment(a),segment(b)
    h=None
    if sa is not None and sb is not None and [x[0] for x in sa]==[x[0] for x in sb]:
        h=sum(len(aa)+2+sum(lcs(x,y,len) for x,y in zip(ga,gb)) for (aa,ga),(_,gb) in zip(sa,sb))
    need(0<=l<=c and (h is None or 0<=h<=l),'structure bounds')
    vals={'bag':Fraction(total-2*c,total),'order':Fraction(total-2*l,total),
          'step':None if h is None else Fraction(total-2*h,total),'order_penalty':Fraction(2*(c-l),total)}
    return (c,l,h),vals


def vector(obj, n):
    bits={}
    need(type(obj.get('checks')) is list and len(obj['checks'])==n, 'wrong check count')
    for c in obj['checks']:
        tag=c['id']; v=c['pass']
        need(type(tag) is str and tag and tag not in bits and type(v) is bool, 'ambiguous check')
        bits[tag]=v
    return bits


def result_surface(obj, case):
    n, check_n=EXPECTED[case]
    need(obj['case']==case and type(obj['reward']) is int and obj['reward'] in (0,1), 'scope of judge')
    before = vector(obj,check_n)
    basis=obj
    if case=='dabstep-payments-10':
        need(obj['scoring_mode']=='official-compat' and obj['n_tasks']==n,'DAB score lane')
        basis=obj['official_compat']
        need(vector(basis,check_n)==before and basis['reward']==obj['reward'] and
             basis['weighted']==obj['weighted'] and basis['correct']==obj['correct'] and
             obj['strict_contract']['scope']==['1871:signed-number','2697:aci-and-signed-fee'], 'DAB mirror')
        earned=basis['correct']
    elif case=='bird-ca-schools-15':
        need(obj['n_questions']==n, 'Bird denominator')
        earned=obj['correct']
    elif case=='exercism-py-6':
        need('input_integrity' in before, 'Exercise guard')
        earned=sum(v for key,v in before.items() if key!='input_integrity')
    elif case=='lcb-recent-hard-4':
        need(obj['total_problems']==n, 'LCB denominator')
        earned=obj['passed_problems']
    else:
        need(obj['total']==n,'Cargo denominator')
        earned=obj['passed']
    needed=lambda x: Decimal(str(x)).quantize(Decimal('.01'))
    need(type(earned) is int and 0<=earned<=n and
         needed(obj['weighted'])==needed(100*Decimal(earned)/Decimal(n)), 'judge arithmetic')
    return {'reward':obj['reward'],'score':(earned,n),'vector':before,'display':needed(obj['weighted'])}


def read_score(data, s, case, i):
    stdout=data[s+':stdout']; receipt=data[s+':receipt']
    score=result_surface(stdout,case)
    if case=='bird-ca-schools-15':
        need('score' not in receipt and type(receipt['judging_incident']) is dict, 'Bird recovery receipt')
        payload=receipt; embedded=None
    else:
        need(receipt['case']==case and receipt['product']=='dsh' and receipt['rep']==str(i) and
             receipt['run_id']==f'r1109-dsh-{case}-r{i}', 'receipt binding: '+s)
        payload=receipt['score']; embedded=result_surface(receipt['raw_checker_output'],case)
        need(embedded==score,'embedded output: '+s)
    need(payload['rule_version']=='freeze-20261029-v2' and (payload['earned'],payload['possible'])==score['score'] and
         payload['reward']==score['reward'] and payload['assessed']==payload['possible'] and
         Decimal(str(payload['reported'])).quantize(Decimal('.01'))==score['display'],'score receipt: '+s)
    return score, {'embedded':embedded is not None, 'reward':score['reward'], 'earned':score['score'][0],
                   'possible':score['score'][1], 'check_count':len(score['vector'])}


def compare(x,y):
    ret={}
    for f in SURFACES:
        left,right=x.get(f),y.get(f)
        if left is None or right is None or f=='vector' and set(left)!=set(right):
            ret[f]='unknown'
        else:
            ret[f]='same' if left==right else 'different'
    both=x.get('vector'),y.get('vector')
    changed=None if ret['vector']=='unknown' else sorted(k for k in both[0] if both[0][k]!=both[1][k])
    return ret, changed


def token(x):
    return None if x is None else str(x)


def experiment(rows, metric, outcome):
    usable=[r for r in rows if r['states'][outcome]!='unknown' and r['values'][metric] is not None]
    diff=[r for r in usable if r['states'][outcome]=='different']; same=[r for r in usable if r['states'][outcome]=='same']
    data={'different':len(diff),'same':len(same),'unknown':len(rows)-len(usable)}
    if not diff or not same:
        return {**data,'threshold_informative':False,'best':None,'top_by_case':None}
    pmin=min(x['values'][metric] for x in diff); nmax=max(x['values'][metric] for x in same)
    data.update({'threshold_informative':True,'separable':nmax<pmin,'min_different':token(pmin),
                 'max_same':token(nmax),'same_different_tie_values':sorted({token(d['values'][metric]) for d in diff
                    if any(s['values'][metric]==d['values'][metric] for s in same)}),
                 'min_different_pairs':[x['id'] for x in diff if x['values'][metric]==pmin],
                 'max_same_pairs':[x['id'] for x in same if x['values'][metric]==nmax]})
    records=[]
    for t in [None]+sorted({r['values'][metric] for r in usable},reverse=True):
        tp=sum(t is not None and x['values'][metric]>=t for x in diff)
        fp=sum(t is not None and x['values'][metric]>=t for x in same)
        records.append({'t':token(t),'tp':tp,'fp':fp,'tn':len(same)-fp,'fn':len(diff)-tp,'errors':fp+len(diff)-tp})
    best=min(r['errors'] for r in records)
    data.update({'always_no_errors':len(diff),'best':[r for r in records if r['errors']==best],
                 'candidate_predictions':len(records)})
    groups={}
    for case in sorted({r['case'] for r in diff}):
        pairs=[r for r in usable if r['case']==case]
        maximum=max(r['values'][metric] for r in pairs)
        finalists=[r for r in pairs if r['values'][metric]==maximum]
        n=sum(r['states'][outcome]=='different' for r in finalists)
        groups[case]={'maximum':token(maximum),'top_pairs':[r['id'] for r in finalists],
                      'coverage':'necessary' if n==len(finalists) else ('possible' if n else 'impossible'),
                      'all_pairs_available':len(pairs)==3}
    return {**data,'top_by_case':groups}


def controls():
    a={'reward':1,'score':(1,2),'vector':{'x':False,'y':True}}
    b={'reward':1,'score':(1,2),'vector':{'x':True,'y':False}}
    q=('turn/start','step/start','assistant/message','step/end','turn/end')
    m, v=metrics(q,q)
    need(m==(5,5,5) and v==dict.fromkeys(METRICS,Fraction()),'same word control')
    a_b,changed=compare(a,b); missing,_=compare(a,{})
    need(a_b=={'reward':'same','score':'same','vector':'different'} and changed==['x','y'] and
         set(missing.values())=={'unknown'},'outcome non-injection')
    _,bad=metrics(q,q[:-1]); need(bad['step'] is None,'missing endpoint')
    sample=[{'states':{'vector':value},'id':r,'case':'synthetic','values':{'bag':Fraction(1,2)}}
            for r,value in [('same','same'),('different','different')]]
    out=experiment(sample,'bag','vector');need(not out['separable'] and len(out['best'])==2,'exact distance tie')
    return {'equal_complete_type_word_all_zeros':True,'same_score_changed_assertions':a_b,
            'absent_pair':missing,'open_step_distance_unknown':True,'exact_tie_error':out['best'][0]['errors']}


def run(root,manifest):
    data,blobs=fixed(root,manifest); roster,words,admission,coordinates=words_and_roster(data)
    scores={}; summaries={}
    for s,(case,i) in roster.items():
        scores[s], summaries[s]=read_score(data,s,case,i)
    reference=data['pair']['by_case']; trip=data['tri']['by_case']
    need(set(reference)==set(trip)==set(CASES) and data['tri']['pair_regression_count']==15,'distance references')
    evidence=[]
    for case in CASES:
        cv=[]
        for (i,j), old in zip(combinations(REPS,2),reference[case]):
            a,b=(f'dsh__{case}__r{x}' for x in (i,j))
            w1,w2=words[a],words[b]; (c,l,h), ds=metrics(w1,w2)
            n=len(w1)+len(w2)
            need(old['reps']==[i,j] and old['lengths']==[len(w1),len(w2)] and old['bag_min_edits']==n-2*c and
                 old['ordered_min_edits']==n-2*l and old['ordering_lost_matches']==c-l and
                 old['whole_step']['status']=='comparable_by_ordinal_anchors' and old['whole_step']['match_k_events']==h,
                 'pair reference: '+case)
            eq,changes=compare(scores[a],scores[b]); cv.append((l,h))
            evidence.append({'id':f'{case}:{i}-{j}','case':case,'reps':[i,j],'values':ds,'matched':[c,l,h],
                             'states':eq,'changed':changes,'exact_projected_K_same':w1==w2})
        tri=trip[case];need(len(reference[case])==3 and min(l for l,h in cv)==tri['min_L2'] and
                           min(h for l,h in cv)==tri['min_H2'],'triplet cross-check')
    need(len(evidence)==15,'fixed pair count')
    tests={m:{s:experiment(evidence,m,s) for s in SURFACES} for m in METRICS}
    states={s:Counter(r['states'][s] for r in evidence) for s in SURFACES}
    return {'source_paths':len(data),'source_unique_blobs':blobs,'admission':Counter(x['initial'] for x in admission.values()),
            'public_coordinate_cross_check':coordinates,
            'slots':summaries,'states':states,'pair_count':len(evidence),
            'pairs':[{**r,'values':{k:token(v) for k,v in r['values'].items()}} for r in evidence],
            'diagnostics':tests,'synthetic_only':controls()}


if __name__=='__main__':
    if len(sys.argv)!=3:
        raise SystemExit('usage: recount.py REPOSITORY PIN_MANIFEST')
    result=run(Path(sys.argv[1]).resolve(),Path(sys.argv[2]).resolve())
    print(json.dumps(result,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False))
