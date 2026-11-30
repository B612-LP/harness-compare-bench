#!/usr/bin/env python3
"""Exact q49 diagnostic-window census on fixed public teaching data only."""
import argparse
import csv
import hashlib
import io
import json
import os
import re
import subprocess
import sys
from collections import Counter, defaultdict
from fractions import Fraction
from itertools import combinations, groupby
from math import comb
from pathlib import Path

BASE = '7f6a4309b6e4d00b64f8d2e4fb8df7df633ea6dc'
PIN_SHA = 'b46f8020f586333f54fec58d0b386b8472a30f4f7877905b43a6af2d1fb6b904'
CASE = '2-用例/dabstep-payments-10/'
PRIOR = '5-评测报告/'
ANCHORS = {
    PRIOR+'任务口径与可见过程-2026-11-15/README.md': ('最终写入代码按欺诈笔数选出 NL', '不能推出采用了笔数口径'),
    PRIOR+'固定口径的月权与成员-2026-11-29/README.md': ('4095 个非空共同月份子集', '正差 2361、负差 1734、零差 0'),
    PRIOR+'裸模型DABstep可见证据与得分-2026-11-30/README.md': ('不能唯一确定', '或 q49 的 IP 国家'),
}
CASE_PATHS = ('spec.md', 'truth.json', 'inputs/manual.md', 'inputs/questions.jsonl', 'inputs/payments.csv')
CHOICES = ('NL', 'BE', 'ES', 'FR')
FORMS = 'NVPA'
PAIRS = tuple(combinations(range(len(FORMS)), 2))
PAIR_TAGS = tuple(f'{FORMS[i]}/{FORMS[j]}' for i,j in PAIRS)
MONTH_ENDS = (31,59,90,120,151,181,212,243,273,304,334,365)
ANY = (1 << 12) - 1
COLS = ('ip_country','day_of_year','has_fraudulent_dispute','eur_amount')
VIEWS = ('top_set','strict_top','rank')


def require(predicate, message):
    if not predicate:
        raise ValueError(message)


def json_object(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, 'repeated JSON member')
        result[key] = value
    return result


def text_json(x):
    return json.loads(x, object_pairs_hook=json_object)


def fixed(repo, manifest):
    raw = manifest.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == PIN_SHA, 'fixed manifest digest mismatch')
    obj = text_json(raw)
    expected = {CASE+x for x in CASE_PATHS} | set(ANCHORS)
    require(obj['commit'] == BASE and set(obj['paths']) == expected, 'fixed path universe')
    env = dict(os.environ, GIT_NO_REPLACE_OBJECTS='1', GIT_TERMINAL_PROMPT='0')
    sources = {}
    for path, spec in obj['paths'].items():
        command = ['git', '-C', str(repo)]
        key = subprocess.check_output(command+['rev-parse','--verify',f'{BASE}:{path}'], timeout=5, env=env).decode().strip()
        require(key == spec['object'], 'fixed Git locator mismatch')
        b = subprocess.check_output(command+['cat-file','blob',key], timeout=10, env=env)
        require(len(b) == spec['bytes'] and hashlib.sha256(b).hexdigest() == spec['sha256'], 'fixed Git bytes mismatch')
        sources[path] = b
    require(len({v['object'] for v in obj['paths'].values()}) == 8, 'fixed object count')
    return sources


def declared(scope):
    canonical = text_json(scope[CASE+'truth.json'])
    require(canonical['case_id']=='dabstep-payments-10' and canonical['gold']['49']=='B. BE', 'historic reference')
    for p in ('questions.jsonl','payments.csv','manual.md'):
        raw = scope[CASE+'inputs/'+p]
        require(hashlib.sha256(raw).hexdigest()==canonical['input_sha256'][p] and len(raw)==canonical['input_bytes'][p], 'canonical input pin')
    q = [text_json(r) for r in scope[CASE+'inputs/questions.jsonl'].splitlines()]
    q49 = [r for r in q if r['task_id']=='49']
    require(len(q)==10 and len(q49)==1 and q49[0]['question']=='What is the top country (ip_country) for fraud? A. NL, B. BE, C. ES, D. FR', 'fixed four candidate question')
    require(b'Fraud is defined as the ratio of fraudulent volume over total volume.' in scope[CASE+'inputs/manual.md'], 'amount ratio definition')
    spec = scope[CASE+'spec.md'].decode('utf-8',errors='strict')
    require('问题 49（easy）：欺诈交易最多的 ip_country' in spec, 'historical score spec description')
    for p, markers in ANCHORS.items():
        body = scope[p].decode('utf-8',errors='strict')
        require(all(m in body for m in markers), 'prior report scope')
    return {'manual_formula':'A', 'historic_reference_option':'B. BE',
            'prior_visible_writer_formula_in_one_slot':'N',
            'prior_ranked_aggregate_scope':'shared-month-set; amount ratio only'}


def month(day):
    require(type(day) is int and 1 <= day <= 365, 'day outside chosen nonleap partition')
    return next(k for k, end in enumerate(MONTH_ENDS) if day <= end)


def cents(x):
    require(re.fullmatch(r'(0|[1-9][0-9]*)(?:\.[0-9]+)?',x) is not None, 'malformed amount')
    whole, _, rest = x.partition('.')
    require(not rest[2:].strip('0'), 'fractional cent outside support')
    return 100*int(whole)+int((rest+'00')[:2])


def aggregate(raw):
    reader = csv.reader(io.StringIO(raw.decode('utf-8',errors='strict'),newline=''), strict=True)
    head = next(reader)
    require(all(head) and len(set(head)) == len(head) and set(COLS).issubset(head), 'required CSV fields')
    j,k,h,p = (head.index(c) for c in COLS)
    data = {m:{c:[0,0,0,0] for c in CHOICES} for m in range(12)}
    total = 0
    for row in reader:
        total+=1
        require(len(row) == len(head), 'CSV row width')
        country, day, flag, amount = row[j],row[k],row[h],row[p]
        require(re.fullmatch('[A-Z]{2}',country) is not None and re.fullmatch('(?:[1-9][0-9]*)',day) is not None and flag in ('True','False'), 'typed support row')
        m = month(int(day))
        eur = cents(amount)
        if country not in CHOICES:
            continue
        z = data[m][country]
        z[0]+=1
        z[1]+=int(flag=='True')
        z[2]+=eur
        z[3]+=eur*int(flag=='True')
    require(total==138236 and all(z[0]>0 and z[2]>0 for v in data.values() for z in v.values()), 'observed candidate and file coverage')
    return total, data


def add(left,right):
    return tuple(x+y for x,y in zip(left,right))


def sorted_blocks(points):
    return tuple(tuple(sorted(c for c,v in part)) for _,part in groupby(sorted(points.items(),key=lambda e:e[1],reverse=True),key=lambda e:e[1]))


def ranking(z):
    pos = {c:(fn, fv, Fraction(fn, n), Fraction(fv, v)) for c,(n,fn,v,fv) in z.items()}
    return tuple(sorted_blocks({c:pts[k] for c, pts in pos.items()}) for k in range(4))


def decode(mask):
    require(type(mask) is int and 0 < mask <= ANY, 'invalid fixed month mask')
    return tuple(i+1 for i in range(12) if mask & 1 << i)


def encode(target):
    months = tuple(target)
    require(months and len(set(months))==len(months) and all(type(m) is int and 1<=m<=12 for m in months), 'invalid month witness selectors')
    return sum(1 << (i-1) for i in months)


def compare_outputs(vals):
    require(type(vals) is tuple and len(vals)==4 and all(vals), 'candidate signature missing')
    return sum((1 << b) for b,(i,j) in enumerate(PAIRS) if vals[i]!=vals[j])


def panel_observations(rank):
    top = tuple(x[0] for x in rank)
    return {'top_set':top, 'strict_top':top if all(len(x)==1 for x in top) else None, 'rank':rank}


def summarize_panels(data):
    tab = {0:{c:(0,0,0,0) for c in CHOICES}}
    panels = {}
    for mask in range(1, ANY+1):
        low = mask & -mask
        block = data[low.bit_length()-1]
        sums = {c:add(tab[mask-low][c],block[c]) for c in CHOICES}
        tab[mask] = sums
        panels[mask] = panel_observations(ranking(sums))
    return tab[ANY],panels


def opportunities(masks):
    codes = tuple(masks)
    return tuple(sum(bool(s & (1 << k)) for s in codes) for k in range(len(PAIRS)))


def min_design(pool, target, forced=None):
    """Count distinct unlabeled subsets with distance>=target, seeded if wanted."""
    require(type(target) is int and 1 <= target <= 3, 'distance target')
    if forced is not None and forced not in pool:
        return {'state':'required_panel_unknown', 'optimal_n':None, 'optimal_count':0, 'missing_panel':forced}
    bins=defaultdict(list)
    for m,code in sorted(pool.items()):
        if m != forced:
            bins[code].append(m)
    opp = opportunities(pool.values())
    short = {name:avail for name,avail in zip(PAIR_TAGS,opp) if avail<target}
    if short:
        return {'state':'impossible', 'optimal_n':None, 'optimal_count':0, 'bottlenecks':short}
    goal=(target,)*len(PAIRS)
    zero=(0,)*len(PAIRS)
    if forced is None:
        seen={zero:(0,1,())}
    else:
        seed=opportunities([pool[forced]])
        seen={seed:(1,1,(forced,))}
    for code, group in sorted(bins.items()):
        if code==0:
            continue
        n=len(group)
        edges=tuple(bool(code & 1 << b) for b in range(len(PAIRS)))
        out=dict(seen)
        for state,(length,count,witness) in seen.items():
            for j in range(1,min(target,n)+1):
                nxt=tuple(min(target,u+j*v) for u,v in zip(state,edges))
                length1=length+j
                old=out.get(nxt)
                if old is not None and old[0]<length1:
                    continue
                count1=count*comb(n,j)
                rep=tuple(sorted(witness+tuple(group[:j])))
                if old is not None and old[0]==length1:
                    count1+=old[1]
                    rep=min(rep,old[2])
                out[nxt]=(length1,count1,rep)
        seen=out
    require(goal in seen,'all witnesses should reach any feasible distance target')
    n, count, found=seen[goal]
    steps=opportunities(pool[m] for m in found)
    require(len(found)==len(set(found))==n and len(steps)==len(goal) and min(steps)>=target and (forced is None or forced in found),'checked optimum witness')
    return {'state':'distinguishes','optimal_n':n,'optimal_count':count,'masks':found,'pair_distances':dict(zip(PAIR_TAGS,steps))}


def family_views(masks, panels, include_full):
    res={}
    for label in VIEWS:
        support={mask:compare_outputs(panels[mask][label]) for mask in masks if panels[mask][label] is not None}
        hist=Counter(support.values())
        equal_pairs=opportunities(support.values())
        min_free={str(d):min_design(support,d) for d in (1,2,3)}
        min_full={str(d):min_design(support,d,ANY) for d in (1,2,3)} if include_full else None
        labels={tuple(panels[m][label]) for m in support}
        res[label]={'available_panels':len(support),'unobserved_masks':tuple(m for m in masks if m not in support),
                    'pair_separations':dict(zip(PAIR_TAGS,equal_pairs)),
                    'signature_histogram': dict(sorted(hist.items())),
                    'first_witness_by_pair':{pair:next((m for m,s in support.items() if s & 1 << k),None) for k,pair in enumerate(PAIR_TAGS)},
                    'panel_output_vectors':len(labels), 'free':min_free,'including_full':min_full}
        for d,w in [*min_free.items(),*(min_full or {}).items()]:
            if w['state']=='distinguishes':
                w['months']=[decode(m) for m in w['masks']]
                w['outputs']=[panels[m][label] for m in w['masks']]
    return res


def words_distance(a,b):
    require(len(a)==len(b),'word length')
    return sum(x!=y for x,y in zip(a,b))


def decode_seen(word, prototypes, corrections):
    require(type(corrections) is int and corrections>=0,'error allowance')
    require(all(type(x) is int and x in (0,1) or x is None for x in word),'strict observations only')
    return tuple(i for i, a in enumerate(prototypes) if len(a)==len(word) and sum(x is not None and x!=y for x,y in zip(word,a))<=corrections)


def attempt(fn):
    try:
        fn()
    except ValueError:
        return True
    return False


def controls(full, panels):
    alltop=panels[ANY]['top_set']
    tie=encode((4,10))
    w10=encode((10,))
    b=full['BE']; n=full['NL']
    near=(Fraction(b[3],b[2]),Fraction(n[3],n[2]))
    labels=set(panels[tie]['top_set'][0])
    square={1:compare_outputs(((0,),(0,),(1,),(1,))),
            2:compare_outputs(((0,),(1,),(0,),(1,)))}
    work=((0,0),(1,1))
    result={
        'aggregate_hand_exact': alltop == (('NL',),('NL',),('BE',),('BE',)) and b[3]*n[2]>n[3]*b[2] and b[1]*n[0]>n[1]*b[0] and n[3]>b[3] and n[1]>b[1],
        'known_tie_is_not_arbitrary_first_or_missing': labels=={'BE','NL'} and panels[tie]['strict_top'] is None and len(panels[tie]['rank'][0][0])==2,
        'duplicate_month_does_not_make_second_panel': attempt(lambda:encode((10,10))) and min_design({w10:1},2)['state']=='impossible',
        'empty_mask_cross_partition_and_bool_rejected': all(attempt(lambda m=m:decode(m)) for m in (0,ANY+1,True)) and attempt(lambda:month(366)),
        'merge_commutes_under_fixed_common_month_membership': encode((10,4))==tie==encode((4,10)) and add(b,n)==add(n,b),
        'missing_is_not_empty_or_observed_symbol': decode_seen((None,0),work,0)==(0,) and attempt(lambda:decode_seen(('',0),work,0)),
        'isolated_pair_opportunities_do_not_make_one_joint_probe': min_design(square,1)['optimal_n']==2,
        'one_erasure_is_not_error_correction': words_distance(*work)==2 and all(len(decode_seen(t,work,0))==1 for t in ((None,0),(0,None),(None,1),(1,None))) and decode_seen((0,1),work,1)==(0,1),
        'rank_exact_before_display_rounding': near[0]>near[1] and tuple(100*x.numerator//x.denominator for x in near)==(12,12),
        'cross_window_denominator_not_same_formula': b[3]*n[2]>n[3]*b[2] and Fraction(b[3],b[2]+n[2])<Fraction(n[3],b[2]+n[2]),
        'wrong_typed_flags_cannot_be_numeric_booleans': attempt(lambda:cents('True')) and attempt(lambda:cents('1.001')) and month(60)==2,
    }
    require(all(result.values()),'planned controls: '+','.join(k for k,v in result.items() if not v))
    return result


def project(scope):
    outline=declared(scope)
    n,data=aggregate(scope[CASE+'inputs/payments.csv'])
    full,panels=summarize_panels(data)
    paths={'single': sorted(1 << b for b in range(12)),
           'contiguous':sorted(encode(range(lo,hi+1)) for lo in range(1,13) for hi in range(lo,13)),
           'all':list(range(1,ANY+1))}
    require([len(paths[x]) for x in ('single','contiguous','all')]==[12,78,4095] and len(set(panels))==4095,'panel family census')
    observations={key:family_views(masks,panels,key!='single') for key,masks in paths.items()}
    differing_NV={m: {'months':decode(m),'top_sets':panels[m]['top_set'],'rank':panels[m]['rank']}
                  for m in panels if panels[m]['top_set'][0]!=panels[m]['top_set'][1]}
    return {'input':outline,'fixed_public_objects':len(scope), 'choices':CHOICES,'formulas':list(FORMS),'pair_order':PAIR_TAGS,
            'scope':{'raw_table_rows':n,'selected_option_rows':sum(a[0] for a in full.values()),
                     'minimum_option_month_rows':min(z[0] for group in data.values() for z in group.values()),
                     'selected_countries':len(CHOICES),'nonleap_abstract_months':12},
            'annual':{'stats_order':['all_count','fraud_count','all_cents','fraud_cents'],'stats':full,'observations':panels[ANY],
                      'unique_formula_outputs':{k:len(set(v)) for k,v in panels[ANY].items()}},
            'monthly_top_sets':[panels[1 << m]['top_set'] for m in range(12)],
            'rare_top_NV_different':differing_NV,'families':observations,'calibration_checks':controls(full,panels)}


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--repo',type=Path,default=Path('.'))
    cli.add_argument('--manifest',type=Path,default=Path(__file__).with_name('pins.json'))
    args=cli.parse_args()
    try:
        result=project(fixed(args.repo,args.manifest))
    except (ValueError, OSError, TypeError, KeyError, subprocess.SubprocessError) as e:
        print(f'projection refused: {type(e).__name__}: {e}',file=sys.stderr)
        return 2
    print(json.dumps(result,ensure_ascii=False,sort_keys=True,indent=2))
    return 0


if __name__=='__main__':
    raise SystemExit(main())
