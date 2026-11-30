#!/usr/bin/env python3
"""Fixed DABstep answer/receipt layers, and a conditional finite sampling model."""
import argparse
from collections import Counter
from fractions import Fraction
import hashlib
from itertools import combinations, product
import json
from math import comb
from pathlib import Path
import re
import subprocess
import sys

COMMIT = 'cc8a9e9bfa0a5bff9dbbd19ed651f36aa1a607a9'
PINS = '8b1f22067ebbb210845b6a8d59456c2016413875eff318a6049e31b8f5d39b9f'
CASE = 'dabstep-payments-10'
TARGETS = ('49', '70', '2697')
BASE = ('A. NL', 'yes', 'E:77.68')
Q = ('q49', 'q70', 'q2697')
ALPHA = Fraction(1,20)
GROUPS = (4,4,3)


def need(ok, msg):
    if not ok:
        raise ValueError(msg)


def no_dupes(items):
    d = {}
    for k, v in items:
        need(k not in d, 'duplicated JSON member')
        d[k] = v
    return d


def bad_constant(x):
    raise ValueError('nonstandard JSON: ' + x)


def js(b):
    if isinstance(b, bytes):
        b = b.decode('utf-8')
    return json.loads(b, object_pairs_hook=no_dupes, parse_constant=bad_constant)


def digest(b):
    return hashlib.sha256(b).hexdigest()


def git(repo, *args):
    return subprocess.check_output(['git','--no-replace-objects','-C',str(repo),*args], stderr=subprocess.PIPE)


def load(repo, manifest):
    raw = manifest.read_bytes()
    need(digest(raw)==PINS, 'fixed manifest digest mismatch')
    doc = js(raw)
    need(doc['commit']==COMMIT and doc['kind']=='dabstep-repetition-fixed-public/1', 'manifest header')
    entries = doc['objects']
    need(len(entries)==23 and len({r['object'] for r in entries.values()})==18 and
         len({r['path'] for r in entries.values()})==23, 'public source census')
    out = {}
    for key, r in entries.items():
        ref = COMMIT+':'+r['path']
        need(git(repo,'rev-parse','--verify',ref).decode('ascii').strip()==r['object'], 'path/object binding')
        b = git(repo,'cat-file','blob',ref)
        need(type(r['bytes']) is int and len(b)==r['bytes'] and digest(b)==r['sha256'], 'bytes binding')
        out[key] = b
    return out


def answer(blob, ids):
    seen = {}
    for s in blob.decode('utf-8').splitlines():
        r = js(s)
        need(type(r) is dict and set(r)=={'task_id','answer'} and type(r['task_id']) is str and
             type(r['answer']) is str and r['task_id'] not in seen, 'answer schema/unique target')
        seen[r['task_id']] = r['answer']
    need(seen.keys()==ids, 'exact case question support')
    return tuple(seen[k] for k in TARGETS)


def cli(src, ids):
    spec = js(src['a_scores'])['cases'][CASE]
    columns = spec['coordinate_order']
    need(len(columns)==10 and {s[1:] for s in columns}==ids and all(s.startswith('q') for s in columns), 'score question universe')
    roster = spec['slot_roster']
    index = {r['id']:r for r in roster}
    need(len(index)==len(roster)==12, '12 unique scores')
    found = []
    for phase,reps in [('formal',(1,)),('early',(2,3)),('late',(1,2,3))]:
        for arm in ('codex','dsh'):
            for rep in reps:
                key = f'{phase}/{arm}/{rep}'
                scorekey = f'{"early" if phase=="formal" else phase}/{arm}/{rep}'
                s = index.pop(scorekey); bad = s['failed_labels']
                need(type(bad) is list and len(set(bad))==len(bad) and set(bad)<=set(columns), 'score label coverage')
                need(type(s['points']) is int and type(s['reward']) is int and s['points']==10-len(bad) and
                     s['reward']==int(s['points']>=8) and s['input_integrity']=='verified' and
                     type(s['late_override']) is bool, 'bound recorded score semantics')
                expected_state = {'formal':'bound_formal','early':'bound_early_score_join','late':'bound_late'}[phase]
                if phase != 'late':
                    need(s['identity_status']==expected_state and not s['late_override'], 'historic phase binding')
                else:
                    need(s['identity_status'].startswith('bound_'), 'late application')
                clock = s.get('pre_registration_clock_check')
                need(clock==('fail' if phase=='early' else None), 'retained clock discrepancy')
                found.append({'key':'cli/'+key,'phase':phase,'arm':arm,'rep':rep,'layer':'retained_answer',
                              'values':list(answer(src['cli/'+key],ids)), 'old_target_checks':[q not in bad for q in Q],
                              'old_points':s['points'],'old_weighted':None,'old_reward':s['reward'],'clock_check':clock,
                              'declared_late_override':s['late_override']})
    need(not index,'score roster used exactly once')
    return found


def old_cells(old):
    needle = r'^\| wb-n3-20261101（原批 W 轨） \| WorkBuddy 桌面 \| r1–r3 \| ([^|]+?) ×3 \| ([^|]+?) ×3 \| ([^|]+?) \|$'
    hit = re.findall(needle,old,re.M)
    need(len(hit)==1,'old W prose unique exact row')
    x, y, z = hit[0]; zz=z.split(' / ')
    need(len(zz)==3 and all(zz), 'old W ordinal values')
    for s in ('r1030-formal-a1 | DSH CLI | r1', 'r1030-formal-a1 | Codex CLI | r1',
              'r1109-mech-n3 | DSH CLI | r1–r3', 'r1109-mech-n3 | Codex CLI | r1',
              'r1109-mech-n3 | Codex CLI | r2–r3', '11/11 轮', '确定性失败模式'):
        need(s in old, 'old roster/source anchor')
    return [(x,y,v) for v in zz]


def displayed(note):
    need(type(note) is str, 'not a displayed string')
    m = re.fullmatch(r"pred='([A-Za-z0-9. :]+)' ｜ gold='([A-Za-z0-9. :]+)'", note)
    need(m is not None,'wrong/truncated display syntax')
    return m.groups()


def wb(src, gold):
    old = old_cells(src['old'].decode('utf-8'))
    found = []
    for rep in (1,2,3):
        s=js(src[f'w/early/{rep}']); g=s['grade']; rid=f'r20261101-wb-n3:workbuddy:{CASE}:r{rep}'
        need(s['case']==CASE and type(s['rep']) is int and s['rep']==rep and s['run_id']==s['event_id']==rid and
             s['category']=='product_run' and s['product']['name']=='WorkBuddy' and s['batch']['id']=='r20261101-wb-n3', 'early W identity')
        need(type(g['reward']) is int and type(g['weighted']) in (int,float) and not any(k in g for k in ('checks','official_compat')), 'early W only overall grade')
        found.append({'key':f'w/early/{rep}','phase':'early_w','arm':'workbuddy','rep':rep,'layer':'older_article_transcription',
                      'values':list(old[rep-1]),'old_target_checks':None,'old_points':None,
                      'old_weighted':g['weighted'],'old_reward':g['reward'],'clock_check':None,'declared_late_override':None})
        s=js(src[f'w/late/{rep}']); r=s['result']; g=r['official_compat']
        need(s['case']==r['case']==CASE and type(s['rep']) is int and s['rep']==rep and
             s['category']=='offline_recompute' and r['scoring_mode']=='official-compat' and
             r['artifact']==f'archive://launch-r1109/bw-retest/workbuddy/runs/{CASE}__r{rep}/workspace/answers.jsonl', 'late W recorded roles')
        checks={v['id']:v for v in g['checks']}
        need(len(checks)==len(g['checks']) and set(Q)<=checks.keys(), 'late W distinct coordinates')
        preds=[]; ok=[]
        for i,qid in zip(TARGETS,Q):
            c=checks[qid]; a, b=displayed(c['note'])
            need(c['task_id']==i and type(c['pass']) is bool and b==gold[i], 'late display / old check binding')
            preds.append(a); ok.append(c['pass'])
        need(type(g['correct']) is int and type(g['reward']) is int and g['reward']==int(g['correct']>=8),'late W typed score')
        found.append({'key':f'w/late/{rep}','phase':'late_w','arm':'workbuddy','rep':rep,'layer':'judge_display',
                      'values':preds,'old_target_checks':ok,'old_points':g['correct'],
                      'old_weighted':g['weighted'],'old_reward':g['reward'],'clock_check':None,'declared_late_override':None})
    return found


def observed(rows, gold):
    cols={}
    for j,k in enumerate(TARGETS):
        value=Counter(r['values'][j] for r in rows)
        known=[r['old_target_checks'][j] for r in rows if r['old_target_checks'] is not None]
        failed=[r['values'][j] for r in rows if r['old_target_checks'] is not None and not r['old_target_checks'][j]]
        cols['q'+k]={'string_histogram':dict(value), 'non_baseline':len(rows)-value[BASE[j]],
                       'exact_frozen_gold_string':value[gold[k]], 'old_checks_known':len(known),
                       'old_checks_true':sum(known), 'distinct_seen_wrong_labels':len(set(failed)),
                       'old_wrong_pairs_with_distinct_labels':sum(a!=b for a,b in combinations(failed,2))}
    return {'n_slots':len(rows),'evidence_layers':dict(Counter(r['layer'] for r in rows)),
            'recorded_point_denominator':sum(r['old_points'] is not None for r in rows),
            'old_points_histogram':dict(Counter(str(r['old_points']) for r in rows if r['old_points'] is not None)),
            'recorded_reward_denominator':sum(r['old_reward'] is not None for r in rows),
            'recorded_reward_ones':sum(r['old_reward']==1 for r in rows), 'q':cols}


def enc(x):
    x=Fraction(x)
    return [x.numerator,x.denominator]


def support_at(p):
    n=sum(GROUPS); mu=n*p; a=mu.numerator//mu.denominator; b=min(a+1,n); t=mu-a
    lo={k:x for k,x in ((a,1-t),(b,t)) if x}
    hi={k:x for k,x in ((0,1-p),(n,p)) if x}
    indep={k:Fraction(comb(n,k))*p**k*(1-p)**(n-k) for k in range(n+1)}
    groups={k:Fraction(0) for k in range(n+1)}
    for flags in product((0,1), repeat=len(GROUPS)):
        cnt=sum(flags); groups[sum(f*k for f,k in zip(flags,GROUPS))]+=p**cnt*(1-p)**(len(GROUPS)-cnt)
    lower=max(Fraction(0),1-n*p); upper=1-p
    need((lo.get(0,0),hi.get(0,0),indep[0],groups[0])==(lower,upper,(1-p)**n,(1-p)**len(GROUPS)),'sharp zero mass check')
    for dist in (lo,hi,indep,groups):
        need(sum(dist.values())==1 and sum(k*x for k,x in dist.items())==mu,'common marginal consistency')
    def witness(d):
        return [{'k':k,'mass':enc(v),'uniform_k_subsets':comb(n,k)} for k,v in d.items()]
    return {'common_hypothetical_p':enc(p),'iid_11':enc(indep[0]),'three_independent_linked_groups':enc(groups[0]),
            'one_linked_draw':enc(1-p),'any_joint_zero_bounds':[enc(lower),enc(upper)],
            'lower_exchangeable_witness':witness(lo),'upper_exchangeable_witness':witness(hi)}


def upper_rounded(effective_n):
    s=10**9; lo,hi=0,s
    while hi-lo>1:
        p=(lo+hi)//2
        if (1-Fraction(p,s))**effective_n>=ALPHA:lo=p
        else:hi=p
    nearest=hi if (1-Fraction(2*lo+1,2*s))**effective_n>ALPHA else lo
    return '%d.%09d' % divmod(nearest,s)


def diagnostic_sampling(values):
    n=len(values); want=8
    escape=sum(r['values'][0]!=BASE[0] for r in values)
    masks=list(combinations(values,want)); zero=sum(all(r['values'][0]==BASE[0] for r in x) for x in masks)
    need(0<want<n and len(masks)==comb(n,want) and zero==comb(n-escape,want), 'finite toy roster selection')
    return {'n':n,'selected_size':want,'actual_nonbaseline_in_full':escape,'all_masks':len(masks),
            'zero_escape_masks':zero,'chance_only_if_uniform_mask_given_fixed_rows':enc(Fraction(zero,len(masks))),
            'actual_selection_is_not_uniformly_randomized':True}


def negative_and_literal_controls(ids):
    def fixture(label, duplicate=False):
        rows=[{'task_id':i, 'answer':label if i=='49' else ('yes' if i=='70' else 'E:77.68')} for i in sorted(ids)]
        if duplicate:
            rows.append(next(v for v in rows if v['task_id']=='49'))
        return '\n'.join(json.dumps(v) for v in rows).encode('utf-8')
    try:
        answer(fixture(BASE[0], True), ids)
    except ValueError as exc:
        duplicate = str(exc)=='answer schema/unique target'
    else:
        duplicate = False
    try:
        displayed("pred='A. NL…' ｜ gold='B. BE'")
    except ValueError as exc:
        truncation = str(exc)=='wrong/truncated display syntax'
    else:
        truncation = False
    return {'duplicate_task_row_is_refused':duplicate,
            'truncated_display_is_not_a_value':truncation,
            'case_sensitive_and_trailing_space_not_erased':
            answer(fixture('A. NL '),ids)!=answer(fixture(BASE[0]),ids) and
            answer(fixture('a. nl'),ids)!=answer(fixture(BASE[0]),ids)}


def project(src):
    gold=js(src['truth'])['gold']; ids=set(gold)
    need(len(ids)==10 and all(type(gold[i]) is str for i in ids) and
         tuple(gold[k] for k in TARGETS)==('B. BE','Not Applicable','E:13.57'), 'fixed gold labels only')
    note=src['prior_limit'].decode('utf-8'); rt=src['separate_retake'].decode('utf-8')
    need('11 次观察得到相同回答，不足以排除采样方差' in note and '有效，6/10，未达标' in rt and
         all(k not in rt for k in Q), 'prior caveat/outside-scope retail')
    aa=cli(src,ids); ww=wb(src,gold)
    historic=[r for r in aa if r['phase']!='early']+[r for r in ww if r['phase']=='early_w']
    not_early_clock=[r for r in aa if r['clock_check']!='fail']
    late_score=[r for r in ww if r['phase']=='late_w']
    menus={'old_article_roster_evidence_mixed':historic, 'cli_all_direct':aa,
           'cli_without_four_failed_clock_checks':not_early_clock, 'cli_plus_late_w_display':aa+late_score,
           'all_three_evidence_grades_descriptive_only':aa+ww,
           'cli_formal_only':[r for r in aa if r['phase']=='formal'],
           'cli_early_repeat_only':[r for r in aa if r['phase']=='early'],
           'cli_november_repeat_only':[r for r in aa if r['phase']=='late'], 'late_w_display_only':late_score}
    counts={k:observed(v,gold) for k,v in menus.items()}
    need(len(historic)==11 and tuple(Counter(r['arm'] for r in historic)[arm] for arm in ('codex','dsh','workbuddy'))==GROUPS,
         'old roster groups')
    esc=[r for r in aa if r['values'][0]!=BASE[0]]
    sameq49=[r['old_target_checks'][0] for r in aa+late_score if r['values'][0]==gold['49']]
    examples=[support_at(p) for p in (Fraction(0),Fraction(1,100),Fraction(1,10),Fraction(1,4),Fraction(1,2),Fraction(1))]
    near=examples[3]
    m=1
    while Fraction(9,10)**m>ALPHA:m+=1
    controls={'literal_vs_old_score_natural':counts['cli_all_direct']['q']['q2697']['old_wrong_pairs_with_distinct_labels']>0,
              'non_identical_early_label_passes_only_in_early_clock_failure':len(esc)==1 and esc[0]['clock_check']=='fail' and sameq49==[True],
              'old_W_overall_grade_does_not_fill_target_checks':all(r['old_target_checks'] is None for r in ww if r['phase']=='early_w'),
              'earlier_q70_unanimity_does_not_force_p0':Fraction(*near['iid_11'])>0,
              'same_p_different_structure_crosses_alpha':Fraction(*near['iid_11'])<ALPHA<Fraction(*near['three_independent_linked_groups']),
              'prior_caveat_preserved':'11 次观察得到相同回答，不足以排除采样方差' in note,
              'no_target_coordinate_from_retake':all(re.search(r'(?<!\w)'+q+r'(?!\w)',rt) is None for q in Q),
              'iid_effective_unit_boundary':Fraction(9,10)**m<=ALPHA<Fraction(9,10)**(m-1),
              **negative_and_literal_controls(ids)}
    need(all(controls.values()), 'finite qualification controls')
    return {'schema':'dabstep-repetition-support/1','sources':{'commit':COMMIT,'paths':23,'distinct_objects':18},
            'rows':aa+ww,'menus':counts,'fixed_gold_string_not_new_judgment':dict(zip(Q,(gold[k] for k in TARGETS))),
            'q49_exception_direct_keys':[r['key'] for r in esc], 'finite_roster_selection':diagnostic_sampling(aa),
            'sampling_inference_only_if_predeclared_equal_marginal_model':{'n':11,'hypothetical_group_sizes':[4,4,3],
              'alpha':enc(ALPHA),'grid':examples,'fixed_zero_tail_upper_p_rounded':{label:upper_rounded(n) for label,n in
                 [('iid_11',11),('iid_8_if_that_future_design',8),('iid_12_if_that_future_design',12),
                  ('three_independent_linked_groups',3),('any_joint_or_one_linked_draw',1)]},
              'iid_effective_units_to_rule_out_p_0_1_on_zero_escapes':m,
              'finite_units_can_replace_arbitrary_dependence_for_target_p_0_1':False},
            'retake_separate':{'recorded_points':6,'possible':10,'target_answers_not_available_from_selected_summary':None,'included_in_descriptive_menus':False},
            'controls':controls,'boundary':{'physical_sampling_or_independence_certified':False,'new_runs_or_old_code_execution':0,
               'new_product_or_harness_effect_identified':False,'old_scores_or_formal_cells_changed':0,'deployed_novel_probability':None}}


def main():
    a=argparse.ArgumentParser(); a.add_argument('--repo',type=Path,default=Path.cwd()); a.add_argument('--manifest',type=Path,default=Path(__file__).with_name('pins.json')); p=a.parse_args()
    try: v=project(load(p.repo,p.manifest))
    except (ValueError,TypeError,AttributeError,IndexError,KeyError,UnicodeError,OSError,subprocess.CalledProcessError) as e:
        print('projection refused: '+type(e).__name__+': '+str(e),file=sys.stderr);return 2
    print(json.dumps(v,ensure_ascii=False,sort_keys=True,indent=2));return 0


if __name__=='__main__':raise SystemExit(main())
