#!/usr/bin/env python3
"""Fixed, read-only public-history projection and exact integer support. Python 3.9+.

Run from the named public Git repo with -IB (or -IBO); output is deterministic.
No runtime identifiers, historical receipt digests, or private payloads are emitted.
"""
import collections
import decimal
import functools
import hashlib
import itertools
import json
import math
import os
import re
import subprocess
import sys
from fractions import Fraction

COMMIT = '2297074a0db904e71bb03bb0fa645ebd6b332cd9'
PINS = {
    'yuanbao_summary': ('3-表现现场/r20261101-yuanbao-n3/batch-summary.json', 'e3b0d976d07e4bc03f9ed5039bac707174c9ef6a', 'd29744c74e17490a1a1e930e576ca87f5ccfdefacafd63f636e8b41009dc98c6'),
    'doubao_summary': ('3-表现现场/r20261101-doubao-n3/batch-summary.json', '62976077a330c83bde344d54efdcd7d46b2f7803', '42736720c1051c074f4dbb5a338cabe3abe039a66290ba38169171152bee04e0'),
    'yuanbao_explanation': ('3-表现现场/r20261101-yuanbao-n3/README.md', '88f5926cb0a0ea875bd4704266104485f556dd99', '967b8775fb27b485e3e3e0cadf560c041bc6df43f98a83f510c2a5de3d4a08c0'),
    'zero_derivation': ('5-评测报告/派生分析-元宝0分构成-20261109/yuanbao-zero-constitution.json', '09a8f5459535cb48abefec44a065007fe920484c', '97506de7bdcd2b7ba0bcbc9fb0bc53ad0528fa554620c04328914e56a3d792f7'),
    'zero_explanation': ('5-评测报告/派生分析-元宝0分构成-20261109/README.md', 'e97d3a8c2025037bfabeca208e5cd5711bed78ca', '6d452161a229f3c6830b024870f1384b11e26379b32ccf9df2120d81b04e93a2'),
    'doubao_matrix': ('5-评测报告/断言级重复性-diff-2026-11-02/r20261101-doubao-n3-assertion-diff.json', '8f0ceacdfa869c6dd918751491893100dfb69f32', '7a41810736a670145d89aa66fce465f1b35aa03dd18e0a731b371dfb2d054677'),
    'prior_binary': ('5-评测报告/B轨重复可判覆盖-2026-11-19/aggregate.json', 'c294c13661b085d2d2b1b3f57acc6054fb57c8d4', '8c768499ca7fbd1acc1570000509d6ba5dd505305133fc92797bc705929c9ba8'),
    'interpretation': ('5-评测报告/重复观察解释-2026-11-05/interpretation.json', '8f80f08670b65370bead1a97ee29505113416032', 'fd2ca03aefd9378114891a0d5c162dd8618d93622a784930bc245bf94ca7c72f'),
}
CASES = ('Bird', 'Dabstep', 'Exercism', 'LCB', 'Cargo')
SLUGS = dict(zip(CASES, ('bird-ca-schools-15', 'dabstep-payments-10', 'exercism-py-6', 'lcb-recent-hard-4', 'tb-cargo-plan')))
M = dict(zip(CASES, (15, 10, 6, 4, 27)))
Q = dict(zip(CASES, (12, 8, 5, 2, 20)))
PREC = dict(zip(CASES, (2, 1, 2, 2, 2)))
G = dict(zip(CASES, (4, 2, 1, 1, 3)))
SCALE = math.lcm(*M.values())
REPS = (1, 2, 3)
Y, D = ARMS = ('yuanbao', 'doubao')
REPLACEMENTS = {Y: {('Bird', 2): 'c', ('Dabstep', 1): 'c', ('Exercism', 1): 'b', ('LCB', 1): 'b', ('LCB', 3): 'b'}, D: {('Exercism', 2): 'b', ('Cargo', 3): 'b'}}
Y_CANDIDATES = {('Bird',1): 11, ('Bird',2): 13, ('Bird',3): 13, ('Dabstep',1): 2}
TEXT_ONLY = tuple((case, r) for case in ('Exercism', 'LCB') for r in REPS)
NO_TRACE = (('Dabstep', 2), ('Dabstep', 3))
NO_TICKET = tuple(('Cargo', r) for r in REPS)
ROSTER = tuple((c, r) for c in CASES for r in REPS)
ROW_FIELDS = set('case conversation_id correction final_adjudication grading inputs_sha256 launch_failure_evidence launch_verdict prompt_sha256 rep rule_frozen_ref run_id slot_suffix status workspace_files_sealed'.split())
GRADE_FIELDS = set('grading_id reward weighted passed total checker_result_reported sandbox execution_receipt_sha256'.split())


class Stop(Exception):
    pass


def need(ok, safe_label):
    if not ok:
        raise Stop(safe_label)


def exact(got, want, label):
    # Prevent bool/int aliasing, list position and surplus-key mistakes.
    need(type(got) is type(want), label)
    if type(want) is dict:
        need(got.keys() == want.keys(), label)
        for key in want:
            exact(got[key], want[key], label)
    elif type(want) in (list, tuple):
        need(len(got) == len(want), label)
        for a, b in zip(got, want):
            exact(a, b, label)
    else:
        need(got == want, label)


def keys(d, fields, label):
    need(type(d) is dict and set(d) == set(fields), label)


def integer(x, low, high, label):
    need(type(x) is int and low <= x <= high, label)
    return x


def fingerprint(x):
    return type(x) is str and re.fullmatch(r'[a-f0-9]{64}', x) is not None


def sha(x):
    return hashlib.sha256(x).hexdigest()


def reject_duplicate(pairs):
    d = {}
    for k, v in pairs:
        need(k not in d, 'duplicate JSON field')
        d[k] = v
    return d


def files():
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_NO_REPLACE_OBJECTS='1', GIT_NO_LAZY_FETCH='1', GIT_ALLOW_PROTOCOL='',
               GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull, GIT_OPTIONAL_LOCKS='0', GIT_TERMINAL_PROMPT='0')

    def git(*args):
        r = subprocess.run(['git', '--no-pager', '--no-replace-objects', '-c', 'protocol.allow=never', *args], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=5)
        need(r.returncode == 0 and not r.stderr, 'local Git object lookup failed')
        return r.stdout

    exact(git('cat-file', '-t', COMMIT), b'commit\n', 'pinned commit type')
    parsed = {}
    for tag, (path, oid, digest) in PINS.items():
        exact(git('ls-tree', '-z', COMMIT, '--', path), f'100644 blob {oid}\t{path}\0'.encode(), tag + ' tree pin')
        raw = git('cat-file', 'blob', oid)
        exact(hashlib.sha1(f'blob {len(raw)}\0'.encode() + raw).hexdigest(), oid, tag + ' Git blob header')
        exact(sha(raw), digest, tag + ' blob byte hash')
        text = raw.decode('utf-8', errors='strict')
        parsed[tag] = (json.loads(text, object_pairs_hook=reject_duplicate, parse_float=decimal.Decimal,
                                  parse_constant=lambda ignored: need(False, 'non-finite JSON number'))
                       if path.endswith('.json') else text.splitlines())
    return parsed


def label(p):
    return p[0] + ' r' + str(p[1])


def published_weight(c, k):
    return round(decimal.Decimal(100 * k) / decimal.Decimal(M[c]), PREC[c])


def score_count(c, weighted):
    need(type(weighted) is decimal.Decimal and weighted.is_finite(), 'displayed weight type')
    counts = [n for n in range(M[c] + 1) if published_weight(c, n) == weighted]
    need(len(counts) == 1, 'displayed weight not uniquely on fixed lattice')
    return counts[0]


def roster(data, arm):
    keys(data, ('batch', 'derived_from_private_receipts', 'note', 'rows'), 'ledger structure')
    exact(data['batch'], f'r20261101-{arm}-n3', 'ledger arm')
    exact(data['derived_from_private_receipts'], True, 'ledger projection boundary')
    rows = data['rows']; need(type(rows) is list and len(rows) == (23 if arm == Y else 17), 'ledger archive size')
    signed = {v:k for k,v in SLUGS.items()}
    by = {p: [] for p in ROSTER}
    seen = set(); run_ids = {}
    for idx, r in enumerate(rows):
        need(type(r) is dict and r.get('case') in signed, 'ledger case admission')
        p = (signed[r['case']], integer(r['rep'], 1, 3, 'ledger rep'))
        suff, status, verdict = r['slot_suffix'], r['status'], r['final_adjudication']
        need(type(suff) is str and suff in ('', 'b', 'c'), 'ledger suffix')
        need((p, suff) not in seen, 'duplicate attempt in ledger')
        seen.add((p,suff)); need(type(r['run_id']) is str and bool(r['run_id']), 'ledger identity form')
        exact(run_ids.setdefault(r['run_id'],p),p,'recorded identity may repeat only within one planned label')
        need(fingerprint(r['prompt_sha256']), 'ledger prompt digest shape')
        if arm==Y:
            need(fingerprint(r['inputs_sha256']), 'Yuanbao input digest shape')
        else:
            exact(r['inputs_sha256'],None,'Doubao ledger input digest not recorded')
        quota = arm == D and ((p == ('Exercism',2) and suff == '') or (p == ('Cargo',3) and suff == ''))
        keys(r, ROW_FIELDS | ({'quota_event'} if quota else set()), 'ledger row keys')
        n_sealed = integer(r['workspace_files_sealed'], 0, 1000, 'recorded sealed file count')
        if verdict == 'valid':
            exact(suff, REPLACEMENTS[arm].get(p,''), 'selected suffix')
            exact(status, 'timeout' if (arm,p) == (D,('LCB',3)) else 'completed', 'scored archive status')
            exact(r['launch_verdict'], None, 'scored launch status')
            exact(r['launch_failure_evidence'], None, 'scored failure shape')
            need(n_sealed > 0, 'valid receipt needs recorded workspace seal')
            g = r['grading']; keys(g, GRADE_FIELDS, 'grading shape')
            exact(g['checker_result_reported'], True, 'report absence')
            need(fingerprint(g['execution_receipt_sha256']), 'receipt digest form')
            integer(g['reward'], 0, 1, 'historical reward')
            k = score_count(p[0], g['weighted'])
            if arm == D and p[0] == 'Cargo':
                exact((g['passed'],g['total']), (k,M[p[0]]), 'Cargo receipt count/denominator')
            else:
                exact((g['passed'],g['total']), (None,None), 'unreported exact receipt count')
            corrected = arm == Y and p in (('Bird',2),('Dabstep',1))
            if corrected:
                keys(r['correction'], ('reason','superseded_v1_reward'), 'correction shape')
                exact(r['correction']['superseded_v1_reward'],0,'superseded reward')
                need(type(r['correction']['reason']) is str and bool(r['correction']['reason']), 'correction reason form')
            else:
                exact(r['correction'], None, 'noncorrected history shape')
        else:
            interrupted = arm == D and p == ('Exercism',2) and suff == ''
            exact(verdict, 'quota_interrupted_superseded_by_exercism-py-6__r2b' if interrupted else 'launch_invalid', 'ungraded disposition')
            exact(status, 'quota_interrupted' if interrupted else ('quota_rejected_launch' if quota else None), 'ungraded execution status')
            exact(r['grading'], None, 'ungraded receipt must stay null')
            exact(r['correction'], None, 'ungraded correction')
            if quota:
                need(type(r['quota_event']) is dict, 'quota event shape')
            if not interrupted:
                need(type(r['launch_failure_evidence']) is str and bool(r['launch_failure_evidence']), 'ungraded launch evidence shape')
        by[p].append((idx,r))
    expected_tries = {Y: {('Bird',2): ['', 'b', 'c'], ('Dabstep',1): ['', 'b', 'c'], ('Exercism',1): ['', 'b'], ('LCB',1): ['', 'b'], ('LCB',3): ['', 'b'], ('Cargo',1): ['', 'b'], ('Cargo',2): ['', 'b'], ('Cargo',3): []}, D: {('Exercism',2): ['', 'b'], ('Cargo',3): ['', 'b']}}
    picked = {}
    for p, rr in by.items():
        exact([row['slot_suffix'] for _, row in rr], expected_tries[arm].get(p,['']), 'attempt roster and order')
        valid = [(idx,r) for idx,r in rr if r['final_adjudication']=='valid']
        expected = not (arm == Y and p in NO_TICKET)
        need(len(valid) == int(expected), 'unique qualified ticket')
        if expected:
            picked[p] = valid[0]
    return picked, by


def old_stats(by, group):
    rr = [by[p] for p in group]
    rows = [r for rrr in rr for _,r in rrr]
    selected = [next((r['grading']['reward'] for _,r in rrr if r['final_adjudication']=='valid'),None) for rrr in rr]
    first = [rrr[0][1]['grading']['reward'] if rrr and rrr[0][1]['final_adjudication']=='valid' else None for rrr in rr]
    return dict(planned_slots=len(rr), archive_rows=len(rows), slots_with_rows=sum(map(bool,rr)),
                extra_rows=sum(max(0,len(rrr)-1) for rrr in rr), launch_invalid_rows=sum(r['final_adjudication']=='launch_invalid' for r in rows),
                quota_interrupted_rows=sum(r['status']=='quota_interrupted' for r in rows), eligible_slots=sum(x is not None for x in selected),
                recorded_ungraded_slots=sum(bool(rrr) and x is None for rrr,x in zip(rr,selected)), slots_without_rows=sum(not rrr for rrr in rr),
                passes=selected.count(1), nonpasses=selected.count(0), archive_rows_by_slot=list(map(len,rr)), reward_by_slot=selected,
                first_row_eligible_slots=sum(x is not None for x in first), first_row_passes=first.count(1), first_row_nonpasses=first.count(0),
                first_row_recorded_ungraded_slots=sum(bool(rrr) and x is None for rrr,x in zip(rr,first)), first_row_reward_by_slot=first)


def old_pair(y, d):
    pairs = [(a,b) for a,b in zip(y,d) if a is not None and b is not None]
    if not pairs:
        return dict(joint_slots=0,yuanbao_passes=None,doubao_passes=None,cells=[0,0,0,0],doubao_minus_yuanbao=None)
    yp,dp = (sum(a) for a in zip(*pairs))
    return dict(joint_slots=len(pairs), yuanbao_passes=yp,doubao_passes=dp,
                cells=[pairs.count(a) for a in ((1,1),(1,0),(0,1),(0,0))],doubao_minus_yuanbao=dp-yp)


def rewards(y,d):
    return dict(yuanbao=y,doubao=d,doubao_minus_yuanbao=d-y)


def old_binary(a, by):
    exact(a['schema'],'b_cohort_coverage_v1','historical coverage schema')
    exact(a['arms'],list(ARMS),'historical arm order')
    exact(a['case_order'],list(CASES),'historical case order')
    exact(a['slot_order_within_case'],['r1','r2','r3'],'historical slot order')
    exact(a['cell_order'],['both_1','yuanbao_only_1','doubao_only_1','both_0'],'historical outcome order')
    cov, pairs, first = {}, {}, {}
    for c in (*CASES,'total'):
        group = [p for p in ROSTER if c in (p[0],'total')]
        cov[c] = {arm:old_stats(by[arm],group) for arm in ARMS}
        for fld,out in (('reward_by_slot',pairs),('first_row_reward_by_slot',first)):
            out[c] = old_pair(cov[c][Y][fld],cov[c][D][fld])
    exact(a['coverage'],cov,'historical eligibility/reward reconstruction')
    exact(a['same_label_complete_case'],pairs,'historical joint-valid binary reconstruction')
    exact(a['first_row_same_label_complete_case'],first,'historical first-row reconstruction')
    unresolved = [dict(arm=Y, case='Cargo', slot=f'r{rep}', archive_status='no_archived_row' if rep==3 else 'recorded_ungraded', documented_not_attempted=True if rep==3 else None) for rep in REPS]
    exact(a['unresolved_slots_in_completion_order'],unresolved,'archival versus never-attempted Cargo')
    src = a['source_blobs']; need(len(src)==4,'published coverage source tally')
    for row,arm,kind,tag in zip(src, (Y,Y,D,D), ('protocol','ledger','protocol','ledger'), ('yuanbao_explanation','yuanbao_summary',None,'doubao_summary')):
        exact((row['arm'],row['kind']), (arm,kind),'published coverage source roles')
        if tag:
            exact((row['path'], row['sha256']),(PINS[tag][0],PINS[tag][2]),'available coverage source bindings')
        else:
            need(fingerprint(row['sha256']),'non-pinned coverage source recorded but unopened')
    completions=[]
    for bits in itertools.product((0,1),repeat=3):
        cy,cd = sum(bits),cov['Cargo'][D]['passes']
        completions.append(dict(yuanbao_cargo_bits=list(bits),cargo=rewards(cy,cd),
                                total=rewards(cov['total'][Y]['passes']+cy,cov['total'][D]['passes'])))
    exact(a['full_binary_completions'],completions,'original three-Cargo binary enumeration')
    old_bounds={c:{k:sorted({row[k] for row in vals}) for k in [Y,D,'doubao_minus_yuanbao']}
                for c,vals in [(c,[rewards(cov[c][Y]['passes'],cov[c][D]['passes'])]) for c in CASES[:-1]]
                + [('Cargo',[x['cargo'] for x in completions]),('total',[x['total'] for x in completions])]}
    exact(a['possible_pass_counts_and_differences'],old_bounds,'historical binary ranges')
    return dict(coverage=cov, same_label_valid=pairs, three_Cargo_only_binary_support=old_bounds, Cargo_unscored=unresolved)


def prose(sources):
    # Validate exactly scoped claims of the two pinned public explanations, not original candidate texts.
    yr, zr = sources['yuanbao_explanation'], sources['zero_explanation']
    for line,tokens in {
        7: ('1 个计划槽从未发射、零记录','tb r3','bird r3','补发射'),
        11: ('bird r1=73.33','bird r2c=86.67','bird r3=86.67','dabstep r1c=20.0','11/15','13/15','文件卡片交付','骨架空壳'),
        15: ('bird r2c','dabstep r1c','bird r3','确实交付了卡片'),
        19: ('bird r2c','bird r3','15 行，13 对'),
        23: ('bird r2c','dabstep r1c','丢弃了已交付的','更正后','86.67','20.0'),
        27: ('23 条记录 = 12 valid','bird r3','补发射')}.items():
        need(all(t in yr[line-1] for t in tokens),'selected Yuanbao receipt/prose binding')
    for line,tokens in {7: ('交付终点无模型产物',),20:('六个实现文件与公开夹具骨架逐字节一致','workspace_impl_all_skeleton=true'),
                         21:('会话代码与交付终点零字节重叠',),23:('八场 0 分全部为','不含「模型实现已交付但失败」的证据')}.items():
        need(all(t in zr[line-1] for t in tokens),'zero classification correction binding')


def rule_specs(anchor):
    rules = anchor['rules']; keys(rules,SLUGS.values(),'interpretation case rules')
    adj = anchor['adjudication']
    exact(tuple(adj[k] for k in ('id','excluded_id','effect')), ('ADJ-DAB-2697-20261026-r1','q2697','ability_attribution_only_no_score_or_denominator_change'), 'q2697 attribution-only rule')
    out = {}
    for c in CASES:
        s = rules[SLUGS[c]]
        keys(s,('denominator','quantity_threshold','precision','guards','core','critical','checker_lines'),'frozen gate record')
        exact((s['denominator'],s['quantity_threshold'],s['precision']),(M[c],Q[c],PREC[c]),'frozen gate numbers')
        guards,core,critical = [s[k] for k in ('guards','core','critical')]
        for seq,length in ((guards,G[c]),(core,M[c]),(critical,5 if c=='Cargo' else 0)):
            need(type(seq) is list and len(seq)==length and len(set(seq))==length and all(type(v) is str and re.fullmatch(r'[a-z0-9_]+',v) for v in seq),'named gate column shapes')
        need(set(critical)<=set(core) and not set(guards)&set(core),'gate column partitions')
        need(('q2697' in core)==(c=='Dabstep'),'retained q2697 denominator')
        out[c]=(guards,core,critical)
    return out


def verify_doubao(matrix, interp, selected, archive, rules):
    keys(matrix,('batch','generated_at','cases'),'matrix structure')
    exact(matrix['batch'],'r20261101-doubao-n3','matrix arm tag')
    keys(matrix['cases'],SLUGS.values(),'matrix cases')
    b = [x for x in interp['batches'] if x['batch']=='r20261101-doubao-n3']; need(len(b)==1,'interpretation product identity')
    b=b[0]; exact((b['product_label'],b['published_summary_rows'],b['analyzed_graded_slots']),('豆包办公',17,15),'interpretation product and coverage')
    for alias, field in [('doubao_summary','summary_source'),('doubao_matrix','matrix_source')]:
        exact(b[field],PINS[alias][0],'interpretation source exact path pin')
        exact(interp['source_hashes'][PINS[alias][0]],PINS[alias][2],'interpretation digest matches source')
    w=[]
    for p in ROSTER:
        for idx,r in archive[p]:
            if r['final_adjudication']!='valid':
                w.append(dict(summary_pointer=f'/rows/{idx}',recorded_run_id=r['run_id'],status=r['status'],final_adjudication=r['final_adjudication'],graded=False))
    exact(b['ungraded_summary_rows_preserved'],w,'interpretation ungraded attempt links')
    arows=b['rows']; need(len(arows)==15,'interpretation chosen row count')
    acases=b['cases']; need(len(acases)==5,'interpretation per-case count')
    out={}
    for ci,c in enumerate(CASES):
        slug=SLUGS[c]; spec=matrix['cases'][slug]
        keys(spec,('slots','unanalyzable','per_id','summary'),'matrix case schema')
        exact(spec['unanalyzable'],[],'unprojected matrix rows')
        mrows=spec['slots']; need(len(mrows)==3,'projected slot count')
        guards,core,critical=rules[c]
        cols=spec['per_id']; keys(cols,guards+core,'matrix exact check IDs')
        names=[f'{slug} r{rep}{REPLACEMENTS[D].get((c,rep),"")}' for rep in REPS]
        for col in cols.values():
            keys(col,names,'matrix exact row labels in each check')
            need(all(type(x) is bool for x in col.values()),'matrix type must be bool')
        stable_fail=sorted(x for x in cols if not any(cols[x].values()))
        ac=acases[ci]
        for k,v in {'case':slug,'matrix_pointer':f'/cases/{slug}','raw_stable_fail':stable_fail,
                    'excluded_by_existing_adjudication':['q2697'] if c=='Dabstep' else [],'historical_denominator':M[c]}.items():
            exact(ac[k],v,'interpretation case/adjudication binding')
        for rix,rep in enumerate(REPS):
            p=(c,rep); name=names[rix]; idx,row=selected[p]; g=row['grading']; a=arows[ci*3+rix]; m=mrows[rix]
            w=g['weighted']; reward=g['reward']; d=g['execution_receipt_sha256']; ds=interp['source_hashes'][f'2-用例/{slug}/checker.py']
            exact(m,dict(slot=name,rep=rep,slot_suffix=row['slot_suffix'],weighted=w,reward=reward,checker_sha256=ds,execution_sha256=d,status='ok',n_checks=len(cols)),'matrix-to-ledger slot binding')
            passed=sum(cols[x][name] for x in core)
            failed_guards=sorted(x for x in guards if not cols[x][name]); failed_critical=sorted(x for x in critical if not cols[x][name])
            exact(w,published_weight(c,passed),'rounded display vs matrix exact count')
            pred=int(not failed_guards and not failed_critical and passed>=Q[c])
            exact(a,dict(case=slug,rep=rep,slot_suffix=row['slot_suffix'],slot=name,recorded_run_id=row['run_id'],recorded_status=row['status'],recorded_final_adjudication='valid',matrix_slot_pointer=f'/cases/{slug}/slots/{rix}',matrix_boolean_pointer=f'/cases/{slug}/per_id',summary_row_pointer=f'/rows/{idx}',checker_sha256_recorded_in_matrix=ds,summary_checker_sha256=None,checker_sha_comparison='summary_not_recorded',execution_sha256_recorded_in_both=d,original_execution_bytes_authenticated=False,recorded_weighted=w,recorded_reward=reward,summary_recorded_passed=g['passed'],summary_recorded_total=g['total'],gates=dict(passed=passed,original_denominator=M[c],quantity_threshold=Q[c],quantity_deficit=max(0,Q[c]-passed),quantity_gate=passed>=Q[c],failed_guards=failed_guards,guard_gate=not failed_guards,critical_required=critical,failed_critical=failed_critical,critical_gate=not failed_critical,weighted_from_published_booleans=w,reward_from_published_booleans=pred)),'interpretation exact closed row with derived gates')
            out[p]=dict(k=passed,reward=reward,weight_display=str(w),suffix=row['slot_suffix'],status=row['status'],
                        guard_count=len(guards),failed_guard_count=len(failed_guards),critical_count=len(critical),
                        failed_critical_count=len(failed_critical),diagnostic_reward=pred)
    return out


def verify_yuanbao(sources,selected,rules):
    z=sources['zero_derivation']
    exact(z['derivation'],'yuanbao-zero-constitution','zero deriver identity')
    exact(z['date'],'2026-11-09','zero deriver date')
    rows=z['slots']; need(type(rows) is list and len(rows)==8,'eight corrected zeros only')
    x=collections.defaultdict(list)
    for p,q in zip((*NO_TRACE,*TEXT_ONLY),rows):
        c,rep=p; correction=(c=='Exercism'); trace=(p in TEXT_ONLY)
        _,r=selected[p]; g=r['grading']
        exact((q['case'],q['rep'],q['slot']),(SLUGS[c],rep,f'{SLUGS[c]}__r{rep}{r["slot_suffix"]}'),'zero selected label/suffix link')
        exact((q['reward'],q['weighted'],q['harvest_saved']),(g['reward'],g['weighted'],0),'zero receipt-to-derivation binding')
        exact((q['reward'],q['weighted']),(0,decimal.Decimal('0.0')),'frozen end-to-end zero')
        exact(q['delivery_missing'],not correction,'legacy missing flag retained before correction')
        need(q['file_cards'] in (0,None) and type(q['file_cards']) in (int,type(None)), 'zero delivery card form')
        n = integer(q['session_py_fences'],0,10000,'public trace-count form')
        m = integer(q['session_write_calls'],0,10000,'public write-display-count form')
        exact(n>0,trace,'code display class, not candidate')
        if not trace:
            exact((m,q['answer_blocks'],q['file_cards']),(0,0,0),'no visible answer/code class')
        guards,core,_=rules[c]
        exact(sorted(q['failed_check_ids']),sorted(core+(['answers_format'] if c=='Dabstep' else [])),'zero published checker identifiers')
        if correction:
            exact(q['workspace_impl_all_skeleton'],True,'exercise empty skeleton correction')
            exact(q['workspace_impl_equals_fixture_skeleton'],{i:True for i in core},'exercise corrected six skeleton comparisons')
            exact(q['receipt_check_pass_false'],True,'exercise six receipt outcomes')
            keys(q['receipt_tests'],core,'exercise receipt test counts')
            keys(q['receipt_detail'],core,'exercise detailed receipt counts')
            for i in core:
                nt=integer(q['receipt_tests'][i],1,1000,'exercise projected tests count')
                f=q['receipt_detail'][i]; exact(f['tests_run'],nt,'exercise projected tests match')
                exact(f['pass'],False,'exercise skeleton remained a false check')
            for field in ('receipt_pass_false_slots','exercism_impl_all_skeleton_slots'):
                x[field].append(q['slot'])
        else:
            x['delivery_missing_slots'].append(q['slot'])
    exact(z['summary'],dict(x),'corrected zero summary labels')
    out={}
    for p in ROSTER:
        c,rep=p
        if p in NO_TICKET:
            out[p]=dict(k=None,reward=None,case_boundary='no_archived_valid_ticket',not_attempted_documented=rep==3)
            continue
        _,row=selected[p];g=row['grading']; k=score_count(c,g['weighted']); cand=p in Y_CANDIDATES
        exact(k,Y_CANDIDATES.get(p,0),'Yuanbao bound length/count')
        evidence=('public Bird count + selected compiled receipt, delivery channel not separately attested' if p==('Bird',1) else
                  'public Bird count + selected receipt + file-card statement' if c=='Bird' else
                  'corrected published display uniquely gives 2/10 + selected receipt + file-card statement' if cand else
                  'end-to-end zero only; published fixture shell' if c=='Exercism' else
                  'end-to-end zero only; code display but no collected candidate' if p in TEXT_ONLY else
                  'end-to-end zero only; no answer or code display, no collected candidate')
        out[p]=dict(k=k if cand else None,recorded_end_to_end_k=k,reward=g['reward'],weight_display=str(g['weighted']),suffix=row['slot_suffix'],
                    case_boundary='candidate_scored_in_public_history' if cand else 'eligible_no_delivered_model_candidate',evidence=evidence)
    return out


def frac(w):
    return str(Fraction(w,SCALE))


def weight(c,k):
    return (SCALE // M[c]) * k


def candidate_common(y,d, group):
    rows=[(p,y[p],d[p]) for p in group if y[p]['k'] is not None and p in d and d[p]['k'] is not None]
    if not rows:
        return dict(n=0,status='not_comparable_no_common_candidate',rows=[],yuanbao=None,doubao=None,difference=None)
    sums=[sum(weight(p[0],r[arm]['k']) for p,*r in rows) for arm in (0,1)]
    tickets=[sum(r[arm]['reward'] for _,*r in rows) for arm in (0,1)]
    detail=[]
    for p,a,b in rows:
        ua,ub=weight(p[0],a['k']),weight(p[0],b['k'])
        detail.append(dict(slot=label(p), k={Y:a['k'],D:b['k']}, m=M[p[0]],
                           exact={Y:frac(ua),D:frac(ub),'delta':frac(ub-ua)},
                           reward=rewards(a['reward'],b['reward'])))
    return dict(n=len(rows),status='common_labels_supported',rows=detail,
                yuanbao=dict(sum_fraction=frac(sums[0]),reward=tickets[0]),
                doubao=dict(sum_fraction=frac(sums[1]),reward=tickets[1]),
                difference=dict(sum_fraction=frac(sums[1]-sums[0]),mean_fraction=str(Fraction(sums[1]-sums[0],SCALE*len(rows))),reward=tickets[1]-tickets[0]))


def gate_option(c,k,all_critical):
    return int(k>=Q[c] and (c!='Cargo' or all_critical))


def options(c):
    out=[]
    for k in range(M[c]+1):
        # Five marked IDs among 27: all can pass iff k>=5; at least one can fail iff k<27.
        marks=(([True] if k>=5 else [])+([False] if k<M[c] else [])) if c=='Cargo' else [True]
        for r in sorted({gate_option(c,k,m) for m in marks}):
            out.append((weight(c,k),r))
    return tuple(out)


def convolution(domains):
    out={(0,0):(0,())}
    for opts in domains:
        nxt={}
        for (w,r),(cost,prof) in out.items():
            for u,s in opts:
                point=(w+u,r+s)
                proposal=(cost+int(u>0),prof+((u,s),))
                prior=nxt.get(point)
                if prior is None or proposal<prior:
                    nxt[point]=proposal
        out=nxt
    return out


@functools.lru_cache(None)
def supported(cases):
    ds=[options(c) for c in cases]; out=convolution(ds)
    for point,(cost,profile) in out.items():
        need(len(profile)==len(ds) and all(a in b for a,b in zip(profile,ds)), 'DP witness domain')
        exact((sum(u for u,_ in profile),sum(s for _,s in profile)),point,'DP witness coordinates')
        exact(sum(u>0 for u,_ in profile),cost,'DP witness nonzero-cell cost')
    return out


def enc(points):
    rows=collections.defaultdict(list)
    for w,r in sorted(points):
        rows[r].append(w)
    return [dict(reward=r,weight_units=rows[r]) for r in sorted(rows)]


def sign(x):
    return (x>0)-(x<0)


def panel(group, enabled, y,d, history_hint):
    enabled=tuple(p for p in group if p in enabled)
    base=(sum(weight(c,y[c,r]['k']) for c,r in group if y[c,r]['k'] is not None),sum(y[p]['reward'] or 0 for p in group))
    target=(sum(weight(c,d[c,r]['k']) for c,r in group),sum(d[p]['reward'] for p in group))
    board=supported(tuple(c for c,r in enabled))
    def delta(w,r): return (target[0]-base[0]-w,target[1]-base[1]-r)
    def witness(p):
        w,r=p; n,v=board[p]
        rows=[]
        for (c,rep),(u,s) in zip(enabled,v):
            k=u//(SCALE//M[c]); row=dict(slot=label((c,rep)),k=k,m=M[c],reward=s)
            if c=='Cargo':
                row['one_compatible_critical_pass_count']=5 if s or k==M[c] else min(k,4)
                cp=row['one_compatible_critical_pass_count']
                need(0<=k-cp<=M[c]-5 and gate_option(c,k,cp==5)==s,'Cargo cost witness joint gate')
            rows.append(row)
        dw,dr=delta(w,r)
        return dict(nonzero_hypothetical_slots=n, profile=rows,yuanbao=dict(weight_units=base[0]+w,exact_sum_fraction=frac(base[0]+w),reward=base[1]+r),
                    difference=dict(weight_units=dw,sum_fraction=frac(dw),reward=dr))
    pred={
        'weighted_gap_nonpositive':lambda w,r:w<=0,
        'reward_gap_nonpositive':lambda w,r:r<=0,
        'both_nonpositive':lambda w,r:w<=0 and r<=0,
        'both_exactly_tied':lambda w,r:w==0 and r==0,
        'both_strictly_reversed':lambda w,r:w<0 and r<0,
        'weighted_strictly_reversed':lambda w,r:w<0,
        'reward_strictly_reversed':lambda w,r:r<0,
    }
    def minimum(check):
        pts=[p for p in board if check(*delta(*p))]
        if not pts: return None
        p=min(pts,key=lambda x:(board[x][0],abs(delta(*x)[0]),abs(delta(*x)[1]),board[x][1]))
        return witness(p)
    extrema={}
    for j,name in enumerate(('weighted','reward')):
        for pol,sgn in [('min',1),('max',-1)]:
            p=min(board,key=lambda p:(sgn*delta(*p)[j],board[p][0],abs(delta(*p)[1-j]),board[p][1]))
            extrema[name+'_'+pol]=witness(p)
    return dict(planned_domain_n=len(group),history_boundary=history_hint,enabled_labels=list(map(label,enabled)),
                yuanbao_observed_or_arithmetic_start=dict(weight_units=base[0],exact_sum_fraction=frac(base[0]),reward=base[1]),
                doubao_fixed=dict(weight_units=target[0],exact_sum_fraction=frac(target[0]),reward=target[1]),
                joint_support=dict(size=len(board),weight_units_per_one=SCALE,yuanbao_points=enc((base[0]+w,base[1]+r) for w,r in board)),
                difference_sign_pairs=sorted({tuple(map(sign,delta(*p))) for p in board}),
                difference_extrema=extrema,minimum_nonzero_support= {n:minimum(test) for n,test in pred.items()})


def near_controls():
    # 1. identical historical zeros conceal different support; do not use score as delivery class.
    toy_enabled = {'scored_failed_content':((0,0),), 'fixture_shell_no_candidate':options('Exercism')}
    need((0,0) in toy_enabled['fixture_shell_no_candidate'] and len(toy_enabled['fixture_shell_no_candidate'])>1
         and toy_enabled['scored_failed_content']==((0,0),),'near1 historical-zero class boundary')
    # 2. 23 of 27 can include all keys or miss one; 27 cannot miss, <20 cannot pass.
    cargo=options('Cargo'); exact((gate_option('Cargo',23,True),gate_option('Cargo',23,False)),(1,0),'near2 same count distinct key states')
    need(len(cargo)==35 and (weight('Cargo',23),0) in cargo and (weight('Cargo',23),1) in cargo
         and (weight('Cargo',27),0) not in cargo and (weight('Cargo',19),1) not in cargo,'near2 Cargo non-Cartesian domain')
    # 3. Numbered labels do not imply a shared scored candidate, even with internally comparable sets.
    side_a={('Bird',1):dict(k=10,reward=0),('Bird',2):dict(k=None,reward=None)}
    side_b={('Bird',2):dict(k=10,reward=0)}
    no=candidate_common(side_a,side_b,tuple(side_a))
    exact((no['n'],no['difference'],no['status']),(0,None,'not_comparable_no_common_candidate'),'near3 no overlap is not a tie')
    # 4. Marginal extremes can be incompatible; in a related 2-cell example joint cost exceeds each marginal cost.
    synthetic = convolution((((0,0),(4,0),(2,1)),))
    need((4,0) in synthetic and (2,1) in synthetic and (4,1) not in synthetic,'near4 marginal extremes not Cartesian')
    joint=convolution((((0,0),(4,0)),((0,0),(2,1))))
    exact((min(c for (w,r),(c,_) in joint.items() if w>=4),min(c for (w,r),(c,_) in joint.items() if r>=1),
           min(c for (w,r),(c,_) in joint.items() if w>=4 and r>=1)),(1,1,2),'near4 minimum jointly charged by same profile')
    count=0
    for cases in ((),('Dabstep',),('Cargo',),('LCB','Cargo'),('Exercism','LCB','Dabstep'),('Dabstep','Dabstep','LCB')):
        brute={}
        for prof in itertools.product(*(options(c) for c in cases)):
            count+=1
            pt=(sum(u for u,_ in prof),sum(s for _,s in prof)); value=(sum(u>0 for u,_ in prof),prof)
            brute[pt]=min(brute.get(pt,value),value)
        exact(supported(cases),brute,'exhaustive small joint support and cost parity')
    return dict(near_controls=['same receipt zero different delivery support','same Cargo count different key gate','empty common labels unknown not tie','marginal extremes and joint cost not Cartesian'],synthetic_exhaustive_profiles=count)


def main():
    src=files(); prose(src)
    ys,ya=roster(src['yuanbao_summary'],Y); ds,da=roster(src['doubao_summary'],D)
    old=old_binary(src['prior_binary'],{Y:ya,D:da}); rules=rule_specs(src['interpretation'])
    y=verify_yuanbao(src,ys,rules)
    d=verify_doubao(src['doubao_matrix'],src['interpretation'],ds,da,rules)
    checks=near_controls()
    base_domain=ROSTER[:-3]; supplemental={}
    for domain,gr in ((12,base_domain),(15,ROSTER)):
        for nm, prefix in (('none',()),('code_display_six',TEXT_ONLY),('all_eight',(*TEXT_ONLY,*NO_TRACE))):
            for cargo in ((False,) if domain==12 else (False,True)):
                scenario=f'{domain}_{nm}'+('_plus_Cargo_unscored' if cargo else '')
                enabled=(*prefix,*(NO_TICKET if cargo else ()))
                bd='twelve labels each with both valid end-to-end tickets' if domain==12 else 'fifteen planned labels; Cargo null in historical Yuanbao ledger even when assigned an arithmetic or hypothetical value'
                main_panel=panel(gr,enabled,y,d,bd)
                main_panel['by_case']={c:panel(tuple(p for p in gr if p[0]==c),enabled,y,d,bd) for c in CASES if any(p[0]==c for p in gr)}
                supplemental[scenario]=main_panel
    common={c:candidate_common(y,d,tuple(p for p in ROSTER if c in (p[0],'total'))) for c in (*CASES,'total')}
    # A same-case re-pairing sensitivity, retaining exactly the support counts in each case.
    rep={}
    for c in CASES:
        chosen=[p for p in ROSTER if p[0]==c and y[p]['k'] is not None]
        if not chosen:
            rep[c]=None; continue
        available=[p for p in ROSTER if p[0]==c]
        pts={(sum(weight(c,d[q]['k'])-weight(c,y[p]['k']) for p,q in zip(chosen,picks)),sum(d[q]['reward']-y[p]['reward'] for p,q in zip(chosen,picks)))
             for picks in itertools.permutations(available,len(chosen))}
        rep[c]=[{ 'weighted_gap_fraction':frac(w), 'reward_gap':r} for w,r in sorted(pts)]
    ycs=[p for p in ROSTER if y[p]['k'] is not None]
    observed_slices={arm:dict(candidate_or_assertion_projection_n=len(rows),
                              unpooled_exact_sum_fraction=frac(sum(weight(p[0],m[p]['k']) for p in rows)),
                              exact_mean_fraction=str(Fraction(sum(weight(p[0],m[p]['k']) for p in rows),SCALE*len(rows))),
                              old_rewards=sum(m[p]['reward'] for p in rows),
                              task_composition={c:sum(p[0]==c for p in rows) for c in CASES})
                     for arm,rows,m in ((Y,ycs,y),(D,ROSTER,d))}
    receipt=dict(source_commit=COMMIT,pinned_blob_verification={n:dict(git_blob=oid,sha256=digest) for n,(_,oid,digest) in PINS.items()},
                 definitions=dict(delta='doubao minus yuanbao',wide='sum of exact ratios k/m with equal slot weight, not sum or mean of displayed rounded percentages',
                     assignment='only counterfactual intake of compliant candidates; no actual imputations, retries or probabilities',
                     zero_charge='cost counts only hypothetical cells with k>0 and validates one joint profile',
                     version='old scores not regraded; q2697 unchanged, only excluded for ability attribution',
                     joint_encoding='list of each Yuanbao reward with its exact integer scaled weights; subtract from fixed Doubao point for joint delta'),
                 frozen_rule_summary={c:dict(m=M[c],quantity_threshold=Q[c],guards=G[c],critical_count=len(rules[c][2])) for c in CASES},
                 historical_binary=old,observed={Y:{label(p):v for p,v in y.items()},D:{label(p):v for p,v in d.items()}},
                 score_checks=dict(doubao_history_vs_matrix_weight_mismatches=[],
                                   doubao_diagnostic_reward_mismatch=[label(p) for p in ROSTER if d[p]['reward']!=d[p]['diagnostic_reward']],
                                   yuanbao_positive_receipts_guard_bits_independently_unavailable=4,
                                   yuanbao_positive_Dabstep_count_from_unique_rounded_lattice=True,
                                   yuanbao_Bird_r1_channel_not_separately_asserted=True),
                 observed_separate_compositions=observed_slices,same_label_common_candidate=common,same_case_repair_sensitivity=rep,
                 admissible_one_slot_domains={c:enc(options(c)) for c in CASES},conditional_joint_panels=supplemental,validation=checks)
    return receipt


def public_view(receipt):
    """Only statistics, role labels and hypothetical witnesses; no runtime row fields."""
    case_keys=("planned_domain_n","enabled_labels","yuanbao_observed_or_arithmetic_start","doubao_fixed",
               "difference_sign_pairs","difference_extrema","minimum_nonzero_support")
    def slim(row):
        return {k:row[k] for k in case_keys} | {"joint_support_n":row["joint_support"]["size"]}
    base_keys=("source_commit","pinned_blob_verification","definitions","frozen_rule_summary",
               "same_label_common_candidate","same_case_repair_sensitivity","validation")
    base={k:receipt[k] for k in base_keys}
    base["schema"]="b-delivery-quality-public-summary-v1"
    base["historical_binary"]={k:receipt["historical_binary"][k] for k in ("coverage","same_label_valid","three_Cargo_only_binary_support")}
    base["conditional_joint_panels"]={name:slim(row) | {"by_case":{c:slim(p) for c,p in row["by_case"].items()}}
                                        for name,row in receipt["conditional_joint_panels"].items()}
    return base


if __name__=='__main__':
    try:
        need(len(sys.argv)==1,'no free-form paths or overrides')
        submission=public_view(main())
        print(json.dumps(submission,sort_keys=True,separators=(',',':'),ensure_ascii=True))
    except (Stop,OSError,subprocess.SubprocessError,ValueError,TypeError,IndexError,KeyError,AttributeError,decimal.DecimalException) as e:
        safe=str(e) if isinstance(e,Stop) else 'malformed fixed input or execution failure ('+type(e).__name__+')'
        print('INCOMPLETE: '+safe,file=sys.stderr)
        sys.exit(2)
