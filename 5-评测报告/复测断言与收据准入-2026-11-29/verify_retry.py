"""Independent fixed-public retry matrix audit. No historic execution or author inputs."""
import argparse
import copy
import os
import hashlib
import itertools as it
import json
import re
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

PIN = '2297074a0db904e71bb03bb0fa645ebd6b332cd9'
SOURCES = {
    '5-评测报告/断言级重复性-diff-2026-11-02/r20261101-wb-n3-assertion-diff.json': '4f4fd09b7635bccbf866278fbb576c0f419100c9',
    '5-评测报告/断言级重复性-diff-2026-11-02/r20261101-doubao-n3-assertion-diff.json': '8f0ceacdfa869c6dd918751491893100dfb69f32',
    '5-评测报告/重复观察解释-2026-11-05/interpretation.json': '8f80f08670b65370bead1a97ee29505113416032',
    '4-打分细则/裁定-2026-10-26-dab-q2697.md': '20e2ac5406a953cbf6a9d1bdf664a6652ddfdbb1',
}
BATCHES = {'WB': ('r20261101-wb-n3','WorkBuddy'), 'DB': ('r20261101-doubao-n3','豆包办公')}
CASES = ('bird-ca-schools-15','dabstep-payments-10','exercism-py-6','lcb-recent-hard-4','tb-cargo-plan')
SUFFIX = {('DB','exercism-py-6',2):'b', ('DB','tb-cargo-plan',3):'b'}
DAB = 'dabstep-payments-10'
Q = 'q2697'


def need(ok, context):
    if not ok:
        raise ValueError(context)


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def objects(repo):
    env = {k:v for k,v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_NO_LAZY_FETCH='1', GIT_OPTIONAL_LOCKS='0', GIT_ALLOW_PROTOCOL='',
               GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull)
    def git(*args):
        return subprocess.check_output(['git', '--no-pager', '--no-replace-objects', '-C', str(repo),
                                        '-c', 'protocol.allow=never', *args], env=env, timeout=10)
    for path,h in SOURCES.items():
        got = git('rev-parse','--verify',PIN+':'+path).decode().strip()
        need(got==h,'pinned path identity')
        raw=git('cat-file','blob',h)
        need(hashlib.sha1(f'blob {len(raw)}\0'.encode()+raw).hexdigest()==h,'pinned blob bytes')
        yield raw


def validate_adjudication(inter, text):
    rad=inter['adjudication']; lines=text.decode().splitlines()
    need(rad['id']=='ADJ-DAB-2697-20261026-r1' and rad['source']==list(SOURCES)[3] and is_digest(rad['source_sha256']) and inter['source_hashes'][rad['source']]==rad['source_sha256'], 'q2697 recorded source metadata')
    need(rad['excluded_id']==Q and rad['effect']=='ability_attribution_only_no_score_or_denominator_change', 'q2697 diagnosis scope')
    need(all(isinstance(i,int) and 1<=i<=len(lines) for i in rad['rule_lines']), 'q2697 rule anchors')
    need('ADJ-DAB-2697-20261026-r1' in lines[2] and '不用于产品能力归因' in lines[9] and '不补分、不扣分、不改金标' in lines[80], 'q2697 pinned non-regrade rule')
    pinned_sha = sha(text)
    prefix_sha = sha(b''.join(text.splitlines(keepends=True)[:139]))
    need(prefix_sha == rad['source_sha256'] and pinned_sha != prefix_sha, 'the exact historical prefix must bind the older ruling')
    return {'id':rad['id'],'recorded_prior_source_sha256':rad['source_sha256'],'pinned_text_sha256':pinned_sha,'pinned_lines_1_139_sha256':prefix_sha,
        'prior_q2697_sha_equals_pinned_text':rad['source_sha256']==pinned_sha,'same_adjudication_id_and_explicit_no_regrade_rule_in_pinned_text':True}


def is_digest(s):
    return isinstance(s,str) and bool(re.fullmatch('[a-f0-9]{64}',s))


def bind(product, annex, interp, source_paths):
    bname,pname=BATCHES[product]
    need(annex['batch']==interp['batch']==bname and interp['product_label']==pname and interp['product_identity_basis']=='published_batch_directory_and_readme_not_run_id_template','product/batch labels')
    need(interp['matrix_source']==source_paths[0] and interp['summary_source']==f'3-表现现场/{bname}/batch-summary.json' and interp['product_identity_source']==f'3-表现现场/{bname}/README.md','interpretation source coordinates, not extra reads')
    rules=source_paths[1]
    need(set(rules)==set(annex['cases'])=={p['case'] for p in interp['cases']}==set(CASES) and len(interp['cases'])==5,'exact case roster')
    irows=interp['rows']; ineligible=interp['ungraded_summary_rows_preserved']
    need(len(irows)==interp['analyzed_graded_slots']==15 and len(ineligible)==(2 if product=='DB' else 0) and interp['published_summary_rows']==len(irows)+len(ineligible), 'recorded attempts vs graded slots')
    all_ref=[r['summary_row_pointer'] for r in irows]+[r['summary_pointer'] for r in ineligible]
    need(set(all_ref)=={f'/rows/{i}' for i in range(len(all_ref))},'summary pointer roster')
    need(all(r['graded'] is False and r['status'] in ('quota_interrupted','quota_rejected_launch') for r in ineligible), 'ungraded outside failure matrix')
    ir={(x['case'],x['rep']):x for x in irows}
    need(len(ir)==15 and set(ir)==set(it.product(CASES,(1,2,3))), 'interpretation coordinates')
    processed=[]
    for case in CASES:
        block=annex['cases'][case]; expected=rules[case]
        core=sorted(expected['core']); guards=sorted(expected['guards']); critical=sorted(expected['critical'])
        m=expected['denominator']; t=expected['quantity_threshold']; precision=expected['precision']
        table=block['per_id']; slots=block['slots']; summary=block['summary']
        labels=[f'r{i}'+SUFFIX.get((product,case,i),'') for i in (1,2,3)]
        concrete={f'{case} {rep}' for rep in labels}
        need(len(core)==len(set(core))==m and len(set(guards))==len(guards) and len(set(critical))==len(critical) and not set(core)&set(guards) and set(critical)<=set(core), 'core/guard/critical partition')
        need(set(table)==set(core+guards) and len(slots)==3 and {x['slot'] for x in slots}==concrete and not block['unanalyzable'], 'exact case checker shape and graded coords')
        need(all(set(r)==concrete and all(type(v) is bool for v in r.values()) for r in table.values()), 'matrix bool completeness')
        digests={x['checker_sha256'] for x in slots}
        need(len(digests)==1 and summary['checker_sha_unique'] is True and summary['checker_shas']==sorted(digests) and all(is_digest(h) for h in digests), 'same case/product checker hashes')
        passed=sorted(q for q,c in table.items() if all(c.values())); failed=sorted(q for q,c in table.items() if not any(c.values()))
        flip={q:sorted(k for k,v in r.items() if not v) for q,r in table.items() if any(r.values()) and not all(r.values())}
        need(summary['ok_slots']==3 and summary['unanalyzable']==0 and summary['distinct_check_ids']==len(table) and summary['stable_pass']==passed and summary['stable_fail']==failed and {r['id']:sorted(r['fail_slots']) for r in summary['flip']}==flip, 'derived full matrix summary')
        i_case=next(x for x in interp['cases'] if x['case']==case)
        stable_core_failed=sorted(set(core)&set(failed)); exclusion=[Q] if case==DAB else []
        need(i_case['matrix_pointer']==f'/cases/{case}' and i_case['raw_stable_fail']==stable_core_failed and i_case['excluded_by_existing_adjudication']==exclusion and i_case['historical_denominator']==m and i_case['harness_causal_attribution_proven'] is False, 'historical case interpretation')
        need(i_case['not_excluded_by_this_adjudication']==[q for q in stable_core_failed if q not in exclusion] and i_case['adjudication_id']==('ADJ-DAB-2697-20261026-r1' if exclusion else None),'stable-failure diagnosis')
        out_slots=[]
        for j,s in enumerate(slots):
            rep=j+1; lab=labels[j]; named=f'{case} {lab}'; i=ir[case,rep]; h=s['checker_sha256']
            need(s['rep']==rep and s['slot_suffix']==i['slot_suffix']==lab[2:] and s['slot']==i['slot']==named and s['status']=='ok', 'exact annex graded slot labels')
            need(s['n_checks']==len(table) and i['matrix_slot_pointer']==f'/cases/{case}/slots/{j}' and i['matrix_boolean_pointer']==f'/cases/{case}/per_id', 'annex interpretation field shapes')
            eq_h=i['summary_checker_sha256']==h if product=='WB' else i['summary_checker_sha256'] is None
            need(i['checker_sha256_recorded_in_matrix']==h and eq_h and i['checker_sha_comparison']==('equal' if product=='WB' else 'summary_not_recorded'), 'recorded checker hash comparison by product')
            need(is_digest(s['execution_sha256']) and s['execution_sha256']==i['execution_sha256_recorded_in_both'] and i['original_execution_bytes_authenticated'] is False, 'recorded execution hash agree, original bytes unavailable')
            p={q for q in core if table[q][named]}; ng=sorted(q for q in guards if not table[q][named]); nk=sorted(q for q in critical if not table[q][named]); n=len(p)
            w=round(n*100/m,precision); quantity=n>=t; g=not ng; k=not nk; reward=int(quantity and g and k)
            need(type(s['reward']) is int and s['reward']==i['recorded_reward']==reward and s['weighted']==i['recorded_weighted']==w, 'recorded weighted/reward vs public booleans')
            score_gates={'passed':n,'original_denominator':m,'quantity_threshold':t,'quantity_deficit':max(t-n,0),'quantity_gate':quantity,'failed_guards':ng,'guard_gate':g,'critical_required':critical,'failed_critical':nk,'critical_gate':k,'weighted_from_published_booleans':w,'reward_from_published_booleans':reward}
            need(i['gates']==score_gates,'interpretation gate cross-check')
            need((i['summary_recorded_passed'],i['summary_recorded_total'])==((n,m) if case=='tb-cargo-plan' else (None,None)), 'recorded passed/total availability')
            need(i['recorded_final_adjudication']==(('V' if reward else 'F') if product=='WB' else 'valid'), 'graded eligibility not reward')
            need(i['recorded_status']=='completed' or (product,case,rep,i['recorded_status'])==('DB','lcb-recent-hard-4',3,'timeout'),'admitted status')
            out_slots.append({'label':lab,'rep':rep,'weighted':s['weighted'],'reward':s['reward'],'passes':sorted(p), 'failed_guards':ng,'failed_critical':nk,
                'gate_failure_reasons':[q for q,v in (('quantity',quantity),('guard',g),('critical',k)) if not v], 'recorded_passed_available':i['summary_recorded_passed'] is not None,
                'public_row_order':int(i['summary_row_pointer'].split('/')[-1])})
        processed.append({'product':product,'case':case,'core':core,'guards':guards,'critical':critical,'score_denominator':m,'score_threshold':t,'slots':out_slots,
                'recorded_checker_hash_comparability':out_slots and ('annex+summary_agree' if product=='WB' else 'annex_same_case_hash_only_summary_missing'),
                'outside_diagnosis':exclusion,'raw_stable_core_fail':stable_core_failed})
    return processed,len(ineligible)


def pop(n):
    return bin(n).count('1')


def bounds(m, counts):
    return [max(counts),min(m,sum(counts))]


def order_kind(add,drop):
    return 'trade' if add and drop else 'gain_only' if add else 'loss_only' if drop else 'exact'


def evaluate(cell):
    core=cell['core']; slot=cell['slots']; m=len(core)
    codes=[sum(1<<j for j,x in enumerate(core) if x in s['passes']) for s in slot]
    indices={t:1<<i for i,t in enumerate(core)}
    labels=lambda code:[t for j,t in enumerate(core) if code&(1<<j)]
    crit=sum(indices[t] for t in cell['critical'])
    use={s['label']:mx for s,mx in zip(slot,codes)}
    tally=Counter(); higher=Counter(); after=[]
    for i,j in it.combinations(range(3),2):
        x,y=slot[i],slot[j]; a,b=codes[i],codes[j]
        gains,losses=b&~a,a&~b; typ=order_kind(gains,losses); tally[typ]+=1
        row={'rep_label_order':[x['label'],y['label']],'core_add_in_label_order':labels(gains),'core_drop_in_label_order':labels(losses),
             'label_order_class':typ,'published_row_direction_agrees':x['public_row_order']<y['public_row_order']}
        rank=(pop(b)>pop(a))-(pop(b)<pop(a))
        score_rank=(y['weighted']>x['weighted'])-(y['weighted']<x['weighted'])
        need(rank==score_rank,'recorded weighted and core rank directions on pin')
        if not rank:
            higher['equal_score_equal_set' if a==b else 'equal_score_different_set']+=1
            row['strictly_higher']=None
        else:
            lo,hi,ia,ib=(x,y,a,b) if rank>0 else (y,x,b,a)
            add,drop=ib&~ia,ia&~ib
            tag=order_kind(add,drop); higher[tag]+=1
            need(tag in ('gain_only','trade'),'greater count must gain something')
            row['strictly_higher']={'low_to_high':[lo['label'],hi['label']], 'core_gains':labels(add),'core_new_misses':labels(drop),
                'critical_gains':labels(add&crit),'critical_new_misses':labels(drop&crit),
                'guard_recovered':sorted(set(lo['failed_guards'])-set(hi['failed_guards'])), 'guard_new_misses':sorted(set(hi['failed_guards'])-set(lo['failed_guards'])),
                'reward_changed':lo['reward']!=hi['reward'],'class':tag}
        after.append(row)
    seen={c:[s['label'] for k,s in zip(codes,slot) if k==c] for c in dict.fromkeys(codes)}
    union=codes[0]|codes[1]|codes[2]
    persistent=((1<<m)-1)&~union
    pareto=[{'labels':reps,'passes':labels(c)} for c,reps in seen.items() if not any(d!=c and (c&d)==c for d in seen)]
    greatest=[s['label'] for s in slot if use[s['label']]==union]
    need(bool(greatest)==(len(pareto)==1), 'finite poset greatest vs unique distinct maximal')
    top=[s['label'] for s in slot if pop(use[s['label']])==max(map(pop,codes))]
    max_gap={label:labels(union&~use[label]) for label in top}
    theoretical=bounds(m,list(map(pop,codes)))
    need(theoretical[0]<=pop(union)<=theoretical[1],'sharp unconstrained bounds contain matrix OR')
    e=dict(cell)
    e['slots']=[{k:v for k,v in r.items() if k!='public_row_order'} for r in slot]
    e.update(label_order_tally=dict(tally),strict_score_order_tally=dict(higher), pairs=after,
        pareto_pass_sets=pareto,greatest_labels=greatest,highest_score_labels=top,highest_score_distinct_pass_sets=len({use[a] for a in top}),
        tied_score_different_signatures=[[s['label'] for s in (x,y)] for x,y in it.combinations(slot,2) if x['weighted']==y['weighted'] and use[x['label']]!=use[y['label']]],
        core_or_passes=labels(union),count_only_unconstrained_OR_bounds=theoretical,missing_from_each_highest_score=max_gap,stable_failed_critical=labels(persistent&crit),
        hypothetical_or_meets_unchanged_core_quantity_threshold=pop(union)>=cell['score_threshold'], hypothetical_or_recovers_all_observed_critical=not(persistent&crit))
    if cell['outside_diagnosis']:
        mask=sum(indices[q] for q in cell['outside_diagnosis'])
        need(not(mask&union), 'q2697 only passes diagnostic if all original misses')
        e['q2697_diagnostic']={'excluded_for_attribution_only':cell['outside_diagnosis'],'stable_failed_core_after_exclusion':labels(persistent&~mask),
            'pass_masks_unchanged':True,'recorded_scores_rewards_and_denominator_unchanged':True}
    return e


def controls(wb,interp,source):
    count_cases=0; triple_count=0
    for m in range(6):
        lim=1<<m; groups=defaultdict(set)
        for a,b,c in it.product(range(lim),repeat=3):
            key=(pop(a),pop(b),pop(c)); groups[key].add(pop(a|b|c)); triple_count+=1
            d=[a,b,c]; p=[u for u in set(d) if not any(u!=v and not(u&~v) for v in d)]
            need((a|b|c in d)==(len(p)==1),'small finite poset check')
        for key,vals in groups.items():
            lo,hi=bounds(m,key); count_cases+=1
            need(vals==set(range(lo,hi+1)), 'small integer sharp union bounds')
            pos=0; ends=[]
            for s in key:
                ends.append(sum(1<<(r%m) for r in range(pos,pos+s))); pos+=s
            need(pop(ends[0]|ends[1]|ends[2])==hi, 'cyclic disjoint-until-covered max construction')
    # Same declared score counts but a possible logical restriction forces a shared pass.
    allowed=[c for c in range(32) if pop(c)==2 and c&1]
    relaxed=bounds(5,[2,2,2]); constrained=sorted({pop(x|y|z) for x,y,z in it.product(allowed,repeat=3)})
    need(relaxed==[2,5] and constrained==[2,3,4], 'test relation reduces count-only maximum')
    eq_tie=(0b0011,0b0101); strict=(0b0011,0b1110)
    need(pop(eq_tie[0])==pop(eq_tie[1]) and order_kind(eq_tie[1]&~eq_tie[0],eq_tie[0]&~eq_tie[1])=='trade', 'equal scored exchange control')
    need(pop(strict[0])<pop(strict[1]) and strict[0]&~strict[1] and not((strict[0]|strict[1])&0b10000), 'strictly higher new miss and stable critical near control')
    def refuse(fn,label):
        try:
            fn()
        except ValueError as e:
            return str(e)
        raise ValueError('false accepted mutation '+label)
    bad=copy.deepcopy(interp)
    bad['rows'][0]['matrix_slot_pointer']='/cases/bird-ca-schools-15/slots/1'
    row_reject=refuse(lambda:bind('WB',wb,bad,source),'row pointer alias')
    bad=copy.deepcopy(wb)
    p=bad['cases']['bird-ca-schools-15']['per_id']
    for q in p.values():
        q['bird-ca-schools-15 r1']=q['bird-ca-schools-15 r2']
    col_reject=refuse(lambda:bind('WB',bad,interp,source),'copied passing column')
    return {'unrestricted_tiny_subset_triplets':triple_count,'checked_count_triplets':count_cases,
        'count_only_constraint_control':{'M':5,'counts':[2,2,2],'unrestricted':relaxed,'all_rows_contain_fixed_assertion_union_support':constrained},
        'equal_count_exchange_bitmasks':eq_tie,'strict_gain_trade_stable_missing_critical_bitmasks':strict,
        'misbound_row_rejected_at':row_reject,'replaced_boolean_column_rejected_at':col_reject}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, default=Path.cwd())
    args = parser.parse_args()
    blobs=list(objects(args.repo)); wb,db,inter=map(json.loads,blobs[:3]); adj=validate_adjudication(inter,blobs[3]); entries={}
    need(inter['scope']=='published_W_and_Doubao_repeat_observations_only' and inter['new_product_runs']==inter['new_formal_admissions']==0 and not any(inter[x] for x in ('historical_scores_changed','harness_causal_attribution_proven','original_execution_bytes_authenticated')), 'interpretation boundaries')
    for path,raw in zip(list(SOURCES)[:2],blobs):
        need(inter['source_hashes'][path]==sha(raw),'annex interpretation SHA binding')
    batches={b['batch']:b for b in inter['batches']}
    need(len(batches)==len(inter['batches'])==2,'exact product batch scopes')
    for p,raw,path in zip(BATCHES,(wb,db),SOURCES):
        entries[p],n=bind(p,raw,batches[BATCHES[p][0]],(path,inter['rules']))
        need(n==(2 if p=='DB' else 0),'excluded rows exact')
        need(all(inter['source_hashes'].get(f'2-用例/{g["case"]}/checker.py')==raw['cases'][g['case']]['slots'][0]['checker_sha256'] for g in entries[p]), 'recorded checker source SHA in interpretation agrees (no checker read)')
    cells=[evaluate(c) for v in entries.values() for c in v]
    tally=lambda base,k:dict(sum((Counter(c[k]) for c in base),Counter()))
    summary={p:{k:tally([c for c in cells if c['product']==p],k) for k in ('label_order_tally','strict_score_order_tally')} for p in BATCHES}
    summary['both_reference_counts']={k:tally(cells,k) for k in ('label_order_tally','strict_score_order_tally')}
    summary['optional_row_order_reversal']=[[c['product'],c['case'],r['rep_label_order'],r['label_order_class']] for c in cells for r in c['pairs'] if not r['published_row_direction_agrees']]
    summary['grade_failure_reasons_by_product']={p:dict(Counter('+'.join(s['gate_failure_reasons']) or 'none' for c in cells if c['product']==p for s in c['slots'])) for p in BATCHES}
    summary['comparison']={'pin':'public_derivations_not_original_execution_authentication','WB_summary_checker_hash_matches':15,'DB_summary_checker_hash_unstated':15,
        'annex_bool_and_recorded_execution_sha_binding':30,'unevaluable_attempts_excluded':2,'graded_slots':30,'unordered_within_product_case_pairs':30}
    print(json.dumps({'pinned_commit':PIN,'sources':{p:{'blob':h,'sha256':sha(raw)} for (p,h),raw in zip(SOURCES.items(),blobs)},'adjudication':adj,
        'cells':cells,'summary':summary,'controls':controls(wb,batches[BATCHES['WB'][0]],(list(SOURCES)[0],inter['rules']))}, sort_keys=True,ensure_ascii=False,indent=2))


if __name__=='__main__':
    main()
