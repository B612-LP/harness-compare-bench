#!/usr/bin/env python3
"""Recompute finite-list read verification without executing historical experiments."""
import argparse
from fractions import Fraction
from functools import lru_cache
import hashlib
from itertools import product
import json
from math import comb
from pathlib import Path
import re
import subprocess
import sys

PIN='c6159e28fc1078a44f0b130142606d424531f92cb768f277ada65fd8e1ae1232'
HEX=re.compile(r'[0-9a-f]{64}')
OID=re.compile(r'[0-9a-f]{40}')
KEYS=('00','01','10','11')
ROLES={'calibration','source_note','two_detector','product_gate','teacher'}
ALPHA=Fraction(1,80)


def need(ok, why):
    if not ok:
        raise ValueError(why)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def loads(raw):
    def pairs(seq):
        d=dict(seq)
        need(len(d)==len(seq), 'duplicate object member')
        return d
    def bad(_):
        raise ValueError('non-finite/non-JSON literal')
    return json.loads(raw,object_pairs_hook=pairs,parse_constant=bad)


class Source:
    def __init__(self,repo,path):
        raw=path.read_bytes()
        need(sha(raw)==PIN,'fixed manifest digest mismatch')
        p=loads(raw)
        need(set(p)=={'head','entries'} and OID.fullmatch(p['head']) and set(p['entries'])==ROLES,'manifest shape')
        self.rows={}
        oids=set()
        for k,r in p['entries'].items():
            need(set(r)=={'path','oid','sha256'} and OID.fullmatch(r['oid']) and HEX.fullmatch(r['sha256']),'pin row')
            actual=self.git(repo,'rev-parse',p['head']+':'+r['path']).decode('ascii').strip()
            need(actual==r['oid'],'pinned tree object')
            raw=self.git(repo,'cat-file','blob',actual)
            need(sha(raw)==r['sha256'],'pinned data bytes')
            self.rows[k]=raw; oids.add(actual)
        need(len(oids)==5,'five fixed objects')

    @staticmethod
    def git(repo,*args):
        return subprocess.check_output(['git','--no-replace-objects','-C',str(repo),*args],timeout=10,stderr=subprocess.DEVNULL)

    def __getitem__(self,k):
        return self.rows[k]


def source(source):
    anchors={
        'source_note':('28场合成校准','20场明确执行内容读取','不是28场产品运行'),
        'two_detector':('两路并联没有覆盖短命读','并联 `D∨V` 与 D 同为'),
        'product_gate':('34 个名义登记、33 个两臂齐备','独立真实阳性与阴性'),
        'teacher':('同对象','同时间窗'),
    }
    for k,claims in anchors.items():
        t=source[k].decode('utf-8')
        need(all(v in t for v in claims),('historical anchor',k))
    d=loads(source['calibration'])
    need(d['schema']=='read-detection-public-v1' and d['artifact_kind']=='privacy-redacted-derived' and d['experiment_kind']=='synthetic_sensor_calibration','calibration shape')
    need(d['scope']['truth_source']=='controlled_synthetic_child' and d['scope']['sensor_independence']=='os_views_separate_from_child_oracle' and d['scope']['read_event_audit'] is False and d['scope']['isolation_enforced'] is False,'scope')
    need(d['product']=={'starts':0,'file_read_denominator':0,'detection_rate':None,'isolation':'not_verified'},'no product in calibration')
    need(d['write_positive_control']['included_in_trial_matrix'] is False,'separate control')
    fixture=d['fixture']
    need(set(fixture)=={'content_bytes','content_sha256'} and type(fixture['content_bytes']) is int and fixture['content_bytes']>0 and HEX.fullmatch(fixture['content_sha256']),'fixture declaration')
    trials=d['trials']; seen=set(); records=[]
    need(len(trials)==28,'exact table denominator')
    for i,r in enumerate(trials,1):
        tid=r['trial_id']
        need(type(tid) is str and tid and tid not in seen and type(r['sequence_index']) is int and r['sequence_index']==i,'unique slot')
        seen.add(tid)
        t=r['ground_truth']
        need(set(t)==set(fixture),'truth label shape')
        op=r['operation']
        if op=='read':
            need(type(t['content_bytes']) is int and t==fixture,'read oracle')
            truth=1
        else:
            need(op in ('open_without_read','idle') and set(t.values())=={None},'nonread oracle')
            truth=0
        samples=r['samples']
        need(type(samples) is list and bool(samples),'recorded FD sample scope')
        need(all(type(x['fd_match']) is bool and x['status'] in ('sampled','no_fd_or_process_ended') for x in samples),'typed FD')
        need(not any(x['fd_match'] and x['status']!='sampled' for x in samples),'FD sample consistency')
        v=r['vnode']['event_detected']
        need(type(v) is bool,'typed vnode bit')
        D=any(x['fd_match'] for x in samples)
        records.append((int(D),int(v),truth))
    cells=[[0,0] for _ in KEYS]
    for D,V,T in records:
        cells[2*D+V][0]+=1; cells[2*D+V][1]+=T
    ns=tuple(n for n,_ in cells); Ms=tuple(t for _,t in cells)
    historical=confusion(ns,Ms)
    summary=d['summary']
    need(type(summary['trial_count']) is int and summary['trial_count']==sum(ns) and type(summary['read_trials']) is int and summary['read_trials']==sum(Ms) and type(summary['nonread_trials']) is int and summary['nonread_trials']==sum(ns)-sum(Ms),'old slots/read counts')
    for name,key in [('open_fd_sampler','D'),('vnode_change_watcher','V')]:
        old=summary['matrices'][name]
        need(all(type(old[k]) is int and old[k]==historical[key][k] for k in ('TP','FN','FP','TN')),'old confusion counts')
    return ns,Ms


def confusion(ns,Ms):
    answer={}
    for key,hit in (('D',(2,3)),('V',(1,3)),('or',(1,2,3))):
        tp=sum(Ms[i] for i in hit); fn=sum(Ms)-tp
        fp=sum(ns[i] for i in hit)-tp
        tn=sum(ns)-tp-fn-fp
        answer[key]={'TP':tp,'FN':fn,'FP':fp,'TN':tn}
    return answer


def extremal(values):
    lo=min(values); hi=max(values)
    def first(x):
        return list(values[x])
    if isinstance(lo,Fraction):
        lo_out=str(lo); hi_out=str(hi)
    else:
        lo_out=lo; hi_out=hi
    return {'min':lo_out,'max':hi_out,'witness_min':first(lo),'witness_max':first(hi),'distinct_numeric_values':len(values)}


def partially(ns,Ms):
    all_known={i:Ms[i] for i in range(4)}
    views={
        'U':{},'P':{i:Ms[i] for i in (2,3)},'N':{i:Ms[i] for i in (0,1)},
        'PN':all_known,'V0':{i:Ms[i] for i in (1,3)},
        'W':{2:(1,1)},
    }
    result={}
    for label,claims in views.items():
        admitted=[]; readings=[]
        for i,n in enumerate(ns):
            c=claims.get(i)
            if c is None: pos,neg=0,0
            elif type(c) is int: pos,neg=c,n-c
            else: pos,neg=c
            need(0<=pos<=n-neg<=n,'mixed-case label coverage')
            admitted.append(range(pos,n-neg+1)); readings.append({'positive':pos,'negative':neg})
        worlds=tuple(product(*admitted))
        endpoints={x:{} for x in ('unseen_both_actual_read','D_over_V_additional_true_positive','D_over_V_additional_false_positive')}
        by={x:{k:{} for k in ('TP','FN','FP','TN','recall')} for x in ('D','V','or')}
        no_read=False
        for w in worlds:
            c=confusion(ns,w)
            vals=(w[0],c['D']['TP']-c['V']['TP'],c['D']['FP']-c['V']['FP'])
            for k,v in zip(endpoints,vals): endpoints[k].setdefault(v,w)
            no_read |= sum(w)==0
            for key,s in c.items():
                for k,v in s.items(): by[key][k].setdefault(v,w)
                if sum(w): by[key]['recall'].setdefault(Fraction(s['TP'],sum(w)),w)
        extrema={k:extremal(v) for k,v in endpoints.items()}
        for k,v in endpoints.items(): extrema[k]['support']=sorted(v)
        result[label]={'compatible_count_tables':len(worlds),'independently_known_truth':dict(zip(KEYS,readings)),
                       'zero_read_possible':no_read,'extra_endpoints':extrema,
                       'by_detector':{k:{f:extremal(v) if v else None for f,v in item.items()} for k,item in by.items()}}
    return result


def choose(n,k):
    if not (0<=k<=n): return 0
    return comb(n,k)


@lru_cache(maxsize=None)
def freq(n,m,M):
    return tuple(choose(M,x)*choose(n-M,m-x) for x in range(m+1))


@lru_cache(maxsize=None)
def accepted(n,m,x,alpha=ALPHA):
    need(0<=x<=m<=n and 0<=alpha<1,'exact envelope domain')
    den=choose(n,m)
    return tuple(M for M in range(x,n-m+x+1)
                 if Fraction(sum(freq(n,m,M)[:x+1]),den)>alpha and Fraction(sum(freq(n,m,M)[x:]),den)>alpha)


def row_coverage(n,m,M):
    den=choose(n,m)
    return Fraction(sum(count for x,count in enumerate(freq(n,m,M)) if M in accepted(n,m,x)),den)


def single(n,M):
    rows=[]
    for m in range(n+1):
        actual=Fraction(freq(n,m,M)[0],choose(n,m))
        accepted_pos=accepted(n,m,0,Fraction(1,20))
        need(bool(accepted_pos),'single one-sided zero-event support')  # right-tail condition is 1 for x=0
        rows.append({'m':m,'zero_probability_at_old_truth':str(actual),'upper_at_alpha_1_20_given_zero':max(accepted_pos),'deterministic_upper_given_zero':n-m})
    out={str(k):next(r['m'] for r in rows if r['upper_at_alpha_1_20_given_zero']<=k) for k in (0,1,3)}
    return {'row_by_sample_size':rows,'minimum_for_target':out,'population':n,'fixed_read_count':M}


def verify_tables(n):
    rows=[]; checks=0
    for m in range(n+1):
        den=choose(n,m)
        for M in range(n+1):
            f=freq(n,m,M); need(sum(f)==den and min(f)>=0,'frequency total and support')
            for x,c in enumerate(f): need((c!=0)==(x<=M<=n-m+x),'integer support vs closed-form hard bounds')
            checks += 1
        for x in range(m+1):
            a=accepted(n,m,x)
            need(a and a==tuple(range(min(a),max(a)+1)),'tail acceptance never empty or disconnected on domain')
        cs=tuple(row_coverage(n,m,M) for M in range(n+1))
        need(min(cs)>=1-2*ALPHA,'two-tail finite-list guarantee')
        rows.append({'m':m,'coverage_by_fixed_M':[str(f) for f in cs],'worst_coverage':str(min(cs))})
    return {'population':n,'distribution_checks':checks,'coverage':rows}


def joint_design(n0,m0,M0,n1,m1,M1):
    den=choose(n0,m0)*choose(n1,m1)
    w=ct=0
    all_defined=0; rec_weight=Fraction(0); max_width=None; invalid=0
    for x,a in enumerate(freq(n0,m0,M0)):
        if not a: continue
        t0=accepted(n0,m0,x)
        for y,b in enumerate(freq(n1,m1,M1)):
            if not b: continue
            t1=accepted(n1,m1,y); weight=a*b
            w+=weight*(max(t0)-min(t0)+max(t1)-min(t1))
            if M0 in t0 and M1 in t1: ct+=weight
            possible=[Fraction(tp,tp+fn) for fn,tp in product(t0,t1) if tp+fn]
            if possible:
                width=max(possible)-min(possible)
                all_defined+=weight; rec_weight+=weight*width
                max_width=width if max_width is None else max(max_width,width)
            else:
                invalid+=weight
    cov=Fraction(ct,den)
    need(cov==row_coverage(n0,m0,M0)*row_coverage(n1,m1,M1),'independent strata vs direct table')
    need(all_defined+invalid==den,'recall undefined vs fixed design denominator')
    miss=1-Fraction(freq(n0,m0,M0)[0],choose(n0,m0))
    return {'m0':m0,'m1':m1,'simultaneous_coverage_at_fixed_table':str(cov),
            'expected_TP_FN_width_sum':str(Fraction(w,den)), 'max_recall_width':str(max_width) if max_width is not None else None,
            'expected_recall_width_conditional_defined':str(rec_weight/all_defined) if all_defined else None,
            'recall_undefined_mass':str(Fraction(invalid,den)), 'prob_any_audited_negative_detector_read':str(miss)}


def budget(n0,n1,M0,M1,c0,c1):
    sets={}
    for b in (4,8,12,16,20,24,28):
        rows=[joint_design(n0,m0,M0,n1,b-m0,M1) for m0 in range(max(0,b-n1),min(n0,b)+1)]
        for r in rows:
            q0=Fraction(c0['coverage'][r['m0']]['worst_coverage'])
            q1=Fraction(c1['coverage'][r['m1']]['worst_coverage'])
            worst=q0*q1
            need(worst>=Fraction(19,20),'joint coverage is at least family target')
            r['worst_joint_coverage_all_fixed_tables']=str(worst)
        def opt(k,fn):
            v=fn(Fraction(r[k]) for r in rows)
            return {'value':str(v),'allocations':[[r['m0'],r['m1']] for r in rows if Fraction(r[k])==v]}
        sets[str(b)]={'all_allocations':rows,
                      'maximizing_miss_finding':opt('prob_any_audited_negative_detector_read',max),
                      'minimizing_expected_TP_FN_width':opt('expected_TP_FN_width_sum',min)}
    return sets


def seen_both(n,M,m):
    if m<2: return Fraction(0)
    return 1-Fraction(choose(M,m)+choose(n-M,m),choose(n,m))


def tradeoff(n,M):
    old=[seen_both(n,M,m) for m in range(n+1)]
    worst=[min(seen_both(n,k,m) for k in range(1,n)) for m in range(n+1)]
    return {'population':n,'fixed_read_count':M,'at_fixed_truth_probability_by_m':[str(f) for f in old],
            'worst_for_any_mixed_truth_by_m':[str(f) for f in worst],
            'minimum_m_at_fixed_truth_95':next(i for i,f in enumerate(old) if f>=Fraction(19,20)),
            'minimum_m_all_mixed_truth_95':next(i for i,f in enumerate(worst) if f>=Fraction(19,20))}


def admitted(ext,asked):
    if type(ext) is not dict or set(ext)!={'slot','scope','independent','covers','observed'}: return None
    if ext['slot']!=asked['slot'] or ext['scope']!=asked['scope'] or ext['independent'] is not True or ext['covers'] is not True or type(ext['observed']) is not bool: return None
    return ext['observed']


def controls(n0,n1,M0,M1):
    a={'slot':1,'scope':'Q','independent':True,'covers':True,'observed':False}
    b={'scope':'Q','slot':1}
    return {
        'eligible_false_is_not_unknown':admitted(a,b) is False,
        'other_slot_with_same_shape_rejected':admitted(dict(a,slot=2),b) is None,
        'other_scope_or_incomplete_cover_rejected':admitted(dict(a,scope='R'),b) is None and admitted(dict(a,covers=False),b) is None,
        'self_report_not_independent_truth':admitted(dict(a,independent=False),b) is None,
        'unknown_or_integer_not_read_label':all(admitted(dict(a,observed=t),b) is None for t in (None,0,1)),
        'empty_truth_audit_is_not_zero_reads':accepted(n0,0,0)==tuple(range(n0+1)),
        'full_truth_audit_forces_count':accepted(n0,n0,M0)==(M0,) and accepted(n1,n1,M1)==(M1,),
        'impossible_x_has_no_mass':freq(n0,4,0)==(choose(n0,4),0,0,0,0),
        'exact_alpha_equality_rejects':Fraction(freq(n0,12,2)[0],choose(n0,12))==Fraction(1,20) and 2 not in accepted(n0,12,0,Fraction(1,20)),
        'label_selected_zero_cannot_apply_random_inversion': n0-M0>=4 and M0 not in accepted(n0,4,0) and M0<=n0-4,
        'all_observed_positive_not_full_population':min(accepted(n1,3,3))>=3 and max(accepted(n1,3,3))==n1,
        'redundant_v_not_true_negative': 0<M0<n0,
    }


def project(src):
    ns,Ms=source(src)
    n0=sum(ns[:2]); n1=sum(ns[2:]); M0=sum(Ms[:2]); M1=sum(Ms[2:])
    need(ns[1]==0 and ns[2]>0 and 1<=Ms[2]<ns[2], 'fixed historical conditions for tradeoff')
    c0,c1=verify_tables(n0),verify_tables(n1)
    cc=controls(n0,n1,M0,M1)
    need(all(cc.values()),('control failure',[k for k,v in cc.items() if not v]))
    return {'historical_fixed_synthetic_list':{'fixed_public_paths':5,'calibration_rows':sum(ns),'included_write_control':False,'product_trials':0,
            'cells':{k:{'slots':n,'reads':r} for k,n,r in zip(KEYS,ns,Ms)},'matrix':confusion(ns,Ms), 'V_only_empty':ns[1]==0},
            'deterministic_partial_truth':partially(ns,Ms),
            'exact_random_label_design':{'warning':'Counterfactual SRS from a frozen old synthetic list with fully obtained in-scope labels, not actual sampling or product rate.',
                'per_tail_alpha':str(ALPHA),'one_sided_only_zero_in_D0':single(n0,M0),
                'finite_coverage_checks':{'D0':c0,'D1':c1},'fixed_budget_design':budget(n0,n1,M0,M1,c0,c1),
                'D_only_both_kinds':tradeoff(ns[2],Ms[2])},
            'controls':cc}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo',type=Path,default=Path('.'))
    p.add_argument('--manifest',type=Path,default=Path(__file__).with_name('pins.json'))
    a=p.parse_args()
    try: print(json.dumps(project(Source(a.repo,a.manifest)),sort_keys=True,ensure_ascii=False,indent=2))
    except (TypeError,ValueError,KeyError,UnicodeError,OSError,subprocess.SubprocessError) as exc:
        print('projection refused: '+type(exc).__name__+': '+str(exc),file=sys.stderr); return 2
    return 0


if __name__=='__main__':
    sys.exit(main())
