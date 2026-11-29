#!/usr/bin/env python3
"""Data-only role support from pinned public records; never run archived code."""
import argparse
import ast
from collections import Counter, defaultdict
from decimal import Decimal, ROUND_HALF_EVEN
import hashlib
from itertools import combinations
import json
import math
from pathlib import Path
import subprocess
import sys

PIN = 'dd6c97cabb1a27e0c2b430276a408654a3b23516b7daa35de79d2156fc2e729a'
BASE = '514075555e2a99c0cd02669c6dfe2b516548d124'
CASE = 'bird-ca-schools-15'
VIEWS = {g: tuple(f'{g}{i}' for i in range(1, n+1)) for g, n in [('L',3),('F',5),('E',4),('D',6)]}
SLOTS = tuple(k for rows in VIEWS.values() for k in rows)
AUX = {'pre', 'post', 'questions', 'runner_w5', 'runner_w6', 'runner_cli', 'gate', 'meta_w5',
       'meta_w6', 'receipt_w6', 'old_revision', 'revision_readme'}


def need(cond, message):
    if not cond:
        raise ValueError(message)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def strict_json(raw):
    def pairs(items):
        out = {}
        for k, v in items:
            need(k not in out, 'duplicate JSON member')
            out[k] = v
        return out
    def constant(_):
        raise ValueError('nonfinite JSON')
    return json.loads(raw.decode('utf-8'), object_pairs_hook=pairs, parse_constant=constant)


class Sources:
    def __init__(self, repo, pin):
        raw = pin.read_bytes()
        need(digest(raw) == PIN, 'fixed manifest digest mismatch')
        manifest = strict_json(raw)
        self.repo = repo
        self.definitions = manifest['sources']
        need(manifest['commit'] == BASE and set(self.definitions) == set(SLOTS) | AUX,
             'fixed coverage')
        self.blobs = {}
        for k, v in self.definitions.items():
            p = Path(v['path'])
            need(not p.is_absolute() and '..' not in p.parts, 'path outside scope')
            obj = self.git('rev-parse', BASE + ':' + str(p)).decode('ascii').strip()
            need(obj == v['blob'], 'location mismatch: ' + k)
            b = self.git('cat-file', 'blob', obj)
            need(digest(b) == v['sha256'], 'object mismatch: ' + k)
            self.blobs[k] = b
        need(len({d['path'] for d in self.definitions.values()}) == 30, 'path count')
        need(len({d['blob'] for d in self.definitions.values()}) == 28, 'object count')

    def git(self, *args):
        return subprocess.check_output(['git', '-C', str(self.repo), *args])

    def j(self, k):
        return strict_json(self.blobs[k])

    def t(self, k):
        return ast.parse(self.blobs[k].decode('utf-8'))

    def sha(self, k):
        return self.definitions[k]['sha256']


def signature(node):
    return ast.dump(node, include_attributes=False)


def expression(text):
    return signature(ast.parse(text, mode='eval').body)


def stmt(text):
    return signature(ast.parse(text).body[0])


def function(root, name):
    found = [s for s in root.body if isinstance(s, ast.FunctionDef) and s.name == name]
    need(len(found) == 1, 'fixed function: ' + name)
    return found[0]


def assigned(tree, name):
    found = [s.value for s in tree.body if isinstance(s, ast.Assign)
             and any(isinstance(t, ast.Name) and t.id == name for t in s.targets)]
    need(len(found) == 1, 'fixed assignment: ' + name)
    return ast.literal_eval(found[0])


def dict_entries(node):
    return {k.value: v for k, v in zip(node.keys, node.values)
            if isinstance(k, ast.Constant) and isinstance(k.value, str)}


def source_roles(src):
    a, b = src.t('pre'), src.t('post')
    rev = {k: assigned(tree, 'CONTRACT_REVISION') for k, tree in [('pre', a), ('post', b)]}
    guards = assigned(b, 'GUARDS_USED')
    qids = assigned(a, 'EXPECTED_QIDS')
    n = assigned(a, 'N_QUESTIONS')
    need(type(guards) is tuple and len(set(guards)) == len(guards) == 4 and
         type(n) is int and n == 15 and assigned(b, 'N_QUESTIONS') == n
         and qids == assigned(b, 'EXPECTED_QIDS') and len(set(qids)) == n,
         'source role sizes')
    qs = src.j('questions')
    if type(qs) is dict:
        qs = qs['questions']
    qset = {str(row['question_id']): row['difficulty'] for row in qs}
    need(len(qs) == len(qset) == n and set(qids) == set(qset) and
         all(type(x['question_id']) is int and type(x['difficulty']) is str for x in qs),
         'question identity source')
    maps = []
    appended = []
    for tree in (a, b):
        f = function(tree, 'judge')
        variants = [node.args[0] for node in ast.walk(f)
                    if isinstance(node, ast.Call) and signature(node.func) == expression('checks.append')
                    and len(node.args) == 1 and isinstance(node.args[0], ast.Dict)]
        direct = defaultdict(list)
        q_append = 0
        for node in variants:
            d = dict_entries(node)
            x = d['id']
            if isinstance(x, ast.Constant) and type(x.value) is str:
                need('difficulty' not in d, 'guard difficulty declaration')
                direct[x.value].append(d['pass'])
            else:
                need(signature(x) == expression('"q" + qid') and 'difficulty' in d,
                     'qualified scored id')
                q_append += 1
        returns = [node.value for node in f.body if isinstance(node, ast.Return)]
        need(len(returns) == 1 and isinstance(returns[0], ast.Dict), 'judge return structure')
        maps.append(dict_entries(returns[0]))
        need(set(direct) == set(guards) and q_append == 3, 'shape of append sites')
        appended.append({'literal_guard_sites': {k: len(direct[k]) for k in guards},
                         'scored_q_id_sites': q_append})
    left, right = maps
    need(set(right) - set(left) == {'n_tasks', 'guards_used'} and not(set(left)-set(right)),
         'return key additions')
    need(all(signature(right[k]) == signature(v) for k, v in left.items()), 'remaining return expressions')
    need(signature(right['n_tasks']) == expression('N_QUESTIONS') and
         signature(right['guards_used']) == expression('list(GUARDS_USED)'), 'new return expressions')
    # Only the judge AST is compared, not external I/O or child calls.
    f0, f1 = [function(t, 'judge') for t in (a,b)]
    b1 = f1.body[:-1]
    need(signature(f0.args) == signature(f1.args) and [signature(x) for x in f0.body[:-1]] ==
         [signature(x) for x in b1], 'changed judge body before return')
    return {'guard_ids': guards, 'question_ids': tuple('q'+q for q in qids),
            'difficulty': {'q'+q: qset[q] for q in qids}, 'revision_strings': rev,
            'append_sites': appended, 'judge_return_adds_only': ['guards_used','n_tasks'],
            'judge_other_AST_same': True,
            'source_sha256': {k: src.sha(k) for k in ('pre', 'post')} }


def payload(doc, roles):
    expected = roles['guard_ids'] + roles['question_ids']
    n = len(roles['question_ids'])
    need(type(doc) is dict and doc['case'] == CASE and doc['checker_version'] == '1.2-q26-frpm' and
         type(doc['n_questions']) is int and doc['n_questions'] == n and
         type(doc['correct']) is int and 0 <= doc['correct'] <= n and
         type(doc['reward']) is int and doc['reward'] in (0, 1), 'case or counts')
    rows = doc['checks']
    need(type(rows) is list and len(rows) == len(expected) and all(type(c) is dict and
         type(c['id']) is str and c['id'] and type(c['pass']) is bool for c in rows), 'typed rows')
    ids = tuple(c['id'] for c in rows)
    need(len(set(ids)) == len(ids) and set(ids) == set(expected), 'fixed roster')
    val = {c['id']: c['pass'] for c in rows}
    need(all(('difficulty' not in c) if c['id'] in roles['guard_ids'] else
             (type(c.get('difficulty')) is str and c['difficulty'] == roles['difficulty'][c['id']])
             for c in rows), 'fixed shape role')
    revision = next((k for k,v in roles['revision_strings'].items() if v == doc['contract_revision']),None)
    need(revision in ('pre','post'), 'unbound output version')
    if revision == 'pre':
        need('guards_used' not in doc and 'n_tasks' not in doc, 'pre output gains fields')
    else:
        need(type(doc['n_tasks']) is int and doc['n_tasks'] == n and
             type(doc['guards_used']) is list and tuple(doc['guards_used']) == roles['guard_ids'],
             'post output declaration')
    need(doc['failed_questions'] == [qid[1:] for qid in roles['question_ids'] if not val[qid]],
         'fixed failed id semantics')
    need(type(doc['weighted']) in (float, int) and Decimal(str(doc['weighted'])) ==
         (Decimal(100)*doc['correct']/n).quantize(Decimal('.01'),rounding=ROUND_HALF_EVEN),
         'display arithmetic')
    need(sum(val[i] for i in roles['question_ids']) == doc['correct'], 'source scoped count')
    need(doc['input_integrity'] in ('verified', 'unverified', 'fail'), 'input guard detail')
    return {'order': ids, 'value': val, 'n': n, 'correct': doc['correct'], 'reward': doc['reward'],
            'version': revision, 'guard_declared': revision == 'post',
            'input_integrity_label': doc['input_integrity']}


def arithmetic(row, g):
    values = row['value']
    return len(g) == len(values) - row['n'] and g <= set(values) and (
        sum(values[k] for k in g) == sum(values.values()) - row['correct'])


def single_count(row, candidates):
    g = len(row['value'])-row['n']
    p = sum(row['value'].values())
    r = p-row['correct']
    def choose(a,b):
        return math.comb(a,b) if 0 <= b <= a else 0
    compatible = frozenset(s for s in candidates if arithmetic(row, s))
    need(len(compatible) == choose(p,r)*choose(len(row['value'])-p,g-r), 'single closed form')
    return compatible


def first_order(row, subset):
    for i, t in enumerate(combinations(row['order'], len(row['value'])-row['n']),1):
        if frozenset(t) in subset:
            return {'choice': t, 'tested_until_first': i}
    return {'choice': None, 'tested_until_first': math.comb(len(row['order']), len(row['value'])-row['n'])}


def fit(rows, guards):
    all_ids = tuple(next(iter(rows.values()))['value'])
    combos = frozenset(frozenset(c) for c in combinations(all_ids,len(guards)))
    by_slot = {k: single_count(v, combos) for k,v in rows.items()}
    need(all(guards in v for v in by_slot.values()), 'source exact anchor does not reconcile')
    def intersection(selected):
        keep = combos
        for k in selected:
            keep = keep & by_slot[k]
        return keep
    buckets = {**VIEWS,'pre': tuple(k for k,v in rows.items() if v['version']=='pre'),
               'post': tuple(k for k,v in rows.items() if v['version']=='post'), 'all': SLOTS}
    all_worlds = intersection(SLOTS)
    always = set.intersection(*(set(x) for x in all_worlds))
    can = set.union(*(set(x) for x in all_worlds))
    signatures = defaultdict(list)
    for k in all_ids:
        signatures[''.join('1' if rows[r]['value'][k] else '0' for r in SLOTS)].append(k)
    true_p = Counter(sum(k in guards for k in w) for w in all_worlds)
    per_slot = {k: {**first_order(row, by_slot[k]), 'arithmetic_candidates': len(by_slot[k]),
                    'n_tasks_declared': row['guard_declared'], 'version': row['version'],
                    'scored_fail_ids': [q for q in row['order'] if not row['value'][q] and q not in guards],
                    'true_guard_pass_count': sum(row['value'][g] for g in guards),
                    'reported_correct': row['correct'], 'reported_reward': row['reward'],
                    'input_integrity_label': row['input_integrity_label']} for k,row in rows.items()}
    all_ones = {k for k in all_ids if all(r['value'][k] for r in rows.values())}
    need(all_worlds == frozenset(frozenset(x) for x in combinations(sorted(all_ones),len(guards))),
         'unsigned class closed form changed')
    # Exhaust all subsets of the 18 source positions, recording the smallest seed reproducing the global support.
    fail_bits = {c: 1 << i for i,c in enumerate(sorted(set(all_ids)-all_ones))}
    one = {k:sum(fail_bits[c] for c in all_ids if not r['value'][c]) for k,r in rows.items()}
    need(all(bin(x).count('1') <= 1 for x in one.values()), 'profile has multiple failures')
    space = (1 << len(one))
    fail_full = (1 << len(fail_bits))-1
    covered = [0]*space
    sizes = [0]*space
    minima, count_by_size = [], Counter()
    count_hist = Counter()
    bits = list(one.values())
    for mask in range(space):
        if mask:
            low = mask & -mask
            prev = mask ^ low
            sizes[mask] = sizes[prev]+1
            covered[mask] = covered[prev] | bits[low.bit_length()-1]
        remaining = math.comb(len(all_ids)-bin(covered[mask]).count('1'),len(guards))
        count_hist[remaining] += 1
        if covered[mask] == fail_full:
            count_by_size[sizes[mask]] += 1
            if not minima or sizes[mask] < sizes[minima[0]]:
                minima = [mask]
            elif sizes[mask] == sizes[minima[0]]:
                minima.append(mask)
    hit = [tuple(k for i,k in enumerate(SLOTS) if m >> i & 1) for m in minima]
    need(all(intersection(w) == all_worlds for w in hit), 'minimum exact set')
    result = {'per_slot': per_slot,
              'per_view': {k: {'rows':len(v), 'candidates':len(intersection(v))} for k,v in buckets.items()},
              'role_by_arithmetic_only': {'forced_guard': sorted(always), 'forced_task': sorted(set(all_ids)-can),
                                          'both_possible':sorted(can-always)},
              'overlap_with_source_roles': dict(sorted(true_p.items())),
              'pass_fingerprint_groups': sorted((k, sorted(v)) for k,v in signatures.items()),
              'row_subset_sweep': {'total_masks': space, 'candidate_count_histogram': dict(sorted(count_hist.items())),
                                   'masks_reproducing_full_support_by_size':dict(sorted(count_by_size.items())),
                                   'minimum_row_count':sizes[minima[0]],'minimum_row_sets':sorted(hit)}}
    return result, all_worlds, frozenset(all_ids), frozenset(all_ones), by_slot


def anchor_study(worlds, truth, all_ids, eligible):
    forced_t = all_ids - eligible
    variable_t = eligible - truth
    def examine(required_guard, required_task):
        result = frozenset(g for g in worlds if required_guard <= g and not g & required_task)
        p, n = len(required_guard), len(required_task & eligible)
        exp = math.comb(len(eligible)-p-n,len(truth)-p)
        need(len(result)==exp, 'anchor closed form')
        return len(result)
    pos_only, neg_only, combined = [], [], []
    all_pair_sizes = []
    for p in range(len(truth)+1):
        for n in range(len(variable_t)+1):
            req_g=frozenset(sorted(truth)[:p]); req_t=frozenset(sorted(variable_t)[:n])
            size=examine(req_g,req_t)
            # Confirm all worlds with any true constraints of these cardinalities are symmetric.
            count=math.comb(len(truth),p)*math.comb(len(variable_t),n)
            all_pair_sizes.append([p,n,size,count])
            if size == 1:
                combined.append((p+n,p,n,count))
                if not n:
                    pos_only.append((p,count))
                if not p:
                    neg_only.append((n,count))
    m = min(x[0] for x in combined)
    need(examine(frozenset(),forced_t)==len(worlds), 'forced task anchor non-informative')
    return {'grid_positive_negative_counts':all_pair_sizes,
            'minimum_positive_only':min(pos_only), 'minimum_negative_only':min(neg_only),
            'minimum_combined_cost':m,
            'min_combined_cost_profiles': [x for x in combined if x[0]==m],
            'baseline_already_forced_tasks':len(forced_t),
            'positive_only_progress': [examine(frozenset(sorted(truth)[:n]),frozenset()) for n in range(len(truth)+1)],
            'anchors_are_truthful_source_roles_conditional': True}


def source_selectors(src, shapes, raw, rows, guards, versions):
    w5,w6=(src.t(k) for k in ('runner_w5','runner_w6'))
    p0,p1=(function(x,'derive_guards') for x in (w5,w6))
    cli=function(src.t('runner_cli'),'derive_guards')
    need(signature(p0)==signature(p1), 'W predicate source changed')
    p0_stmts = {signature(x) for x in ast.walk(p0) if isinstance(x,ast.stmt)}
    cli_stmts = {signature(x) for x in ast.walk(cli) if isinstance(x,ast.stmt)}
    need(all(stmt(x) in p0_stmts for x in (
        'n_tasks = (judge or {}).get("n_tasks")',
        'cands += 1',
        'for combo in combinations(range(len(checks)), k):\n cands += 1\n if sum(1 for i in combo if checks[i].get("pass") is True) == guard_passes:\n  return {"guards_used": [checks[i].get("id", f"#{i}") for i in combo], "method": "first_reconciling_in_order", "candidates": cands, "conflict": None}',
        )), 'W selection scope')
    need(all(stmt(x) in cli_stmts for x in ('earned, possible = judge_counts(res)',
        'candidates += 1', 'if first is None:\n first = [checks[i]["id"] for i in combo]',
        'out["guards_used"], out["guards_candidates"], out["guards_conflict"] = first, candidates, first is None')),
        'CLI selection scope')
    gate_nodes = {signature(x) for x in ast.walk(src.t('gate')) if isinstance(x,ast.stmt)}
    need(all(stmt(x) in gate_nodes for x in (
        'gset = set(guards)', 'scored = [c for c in checks if isinstance(c, dict) and c.get("id") not in gset]',
        'possible_raw = len(scored)', 'exp8 = round(100.0 * earned_raw / possible_raw, 8) if possible_raw else None')),
        'numeric gate slice')
    m5,m6=(src.j(k) for k in ('meta_w5','meta_w6'))
    r6=src.j('receipt_w6')
    need(m5['run_id'].endswith(CASE+'-r1') and m6['run_id']==r6['run_id'] and
         m6['run_id'].startswith('l6-20261030-') and m5['run_id'].startswith('l5-20261030-') and
         m5['run_id']!=m6['run_id'], 'W layer selector')
    j5,j6=m5['judge'],m6['judge']
    need(j5['checker_sha256']==versions['pre'] and j6['checker_sha256']==versions['post']==
         r6['checker_sha256']==r6['score']['checker_sha256'] and r6['raw_checker_output']==raw['L3'],
         'W raw-copy and source pairing')
    need(all(j['checks']==raw[k]['checks'] for j,k in ((j5,'L2'),(j6,'L3'))), 'W checks join')
    need(j5['guards_method']=='insufficient_fields' and j5['guards_used'] is None and
         type(j5['guards_candidates']) is int and j5['guards_candidates']==0 and 'n_tasks' not in raw['L2'] and
         j6['guards_method']=='first_reconciling_in_order' and set(j6['guards_used'])==guards and
         type(j6['guards_candidates']) is int and j6['guards_candidates']==shapes['L3']['tested_until_first'],
         'old W metadata labels')
    l6func=function(w6,'run_impl')
    found=[x for x in ast.walk(l6func) if isinstance(x,ast.Assign) and signature(x)==
           stmt('judge_obj["guards_used"] = _g["guards_used"]')]
    need(len(found)==1,'W derives role field')
    old=src.j('old_revision')
    need(old['pre_checker_sha256']==versions['pre'] and old['post_checker_sha256']==versions['post'] and
         old['counts']=={'total':15,'passed':15,'failed':0} and len(old['assertions'])==15 and
         all(r['pass'] is True for r in old['assertions']), 'old tests context')
    readme=src.blobs['revision_readme'].decode('utf-8')
    need('L5 E3 wb-bird + E2 中止档 wb-bird' in readme, 'old comparison scope')
    return {'independent_historical_tests_assertions':old['counts'],
            'l5_meta': {'method':j5['guards_method'],'field_candidates':j5['guards_candidates'],
                        'raw_n_tasks_present':False,'portable_arithmetic_support':shapes['L2']['arithmetic_candidates']},
            'l6_meta': {'method':j6['guards_method'],'field_candidates':j6['guards_candidates'],
                        'raw_n_tasks_present':True,'raw_guards_explicit':True,
                        'raw_receipt_payload_equal':True,'portable_arithmetic_support':shapes['L3']['arithmetic_candidates']},
            'W_field_semantics':'count_trials_through_first_reconciling_subset',
            'CLI_field_semantics':'count_all_reconciling_subsets',
            'W5_W6_derive_AST_equal':True,'W_written_field_from_derivation_in_static_source':True,
            'scope':'arithmetic slice, not full acceptance or actual invocation'}


def controls(roles, raw, admitted, possible, common, all_ids, guards):
    a,b,c=(admitted[k] for k in ('F1','F2','L3'))
    q = next(k for k in roles['question_ids'] if k in possible)
    failed=next(k for k in roles['question_ids'] if not a['value'][k])
    wrong=(guards-{roles['guard_ids'][0]})|{q}
    different=(guards-{roles['guard_ids'][0]})|{failed}
    adjacent=(roles['guard_ids'][1:]+(q,))
    order=adjacent+tuple(k for k in a['order'] if k not in adjacent)
    reframe=dict(a,order=order)
    changed_denom=dict(a,n=a['n']-1)
    dup=dict(raw['F1'],checks=[dict(x) for x in raw['F1']['checks']]); dup['checks'][1]['id']=dup['checks'][0]['id']
    ext=dict(raw['F2'],checks=[dict(x) for x in raw['F2']['checks']]); ext['checks'][1]['id']='external_fixture_id'
    miss=dict(raw['L3']); del miss['guards_used']
    bad_bool=dict(raw['F1'],correct=True)
    intake=[]
    for v in (dup, ext, miss, bad_bool):
        try:
            payload(v,roles)
        except (ValueError, KeyError, TypeError):
            intake.append('refused')
        else:
            intake.append('unexpectedly_admitted')
    full=frozenset(frozenset(combo) for combo in combinations(sorted(all_ids),len(guards)))
    original_support=single_count(a,full)
    reframe_support=single_count(reframe,full)
    con=[('exact_source_anchor',arithmetic(a,guards) and arithmetic(c,guards)),
         ('omitted_role',not arithmetic(a,guards-{roles['guard_ids'][0]})),
         ('wrong_denominator_same_role',not arithmetic(changed_denom,guards)),
         ('duplicate_id_rejected',intake[0]=='refused'),('foreign_equal_value_id_rejected',intake[1]=='refused'),
         ('missing_explicit_role_rejected_in_post_profile',intake[2]=='refused'),
         ('bool_is_not_integer_count',intake[3]=='refused'),
         ('equal_full_fingerprint_arithmetic_but_not_source_role',wrong in common and wrong!=guards),
         ('different_fingerprint_is_rejected_where_failed',arithmetic(b,different) and not arithmetic(a,different)),
         ('reordering_preserves_numeric_support_changes_first',reframe_support==original_support and
             common <= reframe_support and
             first_order(reframe,reframe_support)['choice']!=first_order(a,original_support)['choice'] and
             set(first_order(reframe,reframe_support)['choice'])==wrong),
         ('well_typed_but_no_solution_separate',len(single_count(dict(a,correct=0),full))==0),
         ('absent_pre_field_not_numeric_zero',not b['guard_declared'] and 'guards_used' not in raw['F2']),
         ('all_ids_in_data_universe',wrong<=all_ids and different<=all_ids)]
    need(all(v for _,v in con), 'control outcome')
    order_summary={'nonnative_permutation_only': True,
                   'first_choice_equals_source_before':set(first_order(a,common)['choice'])==guards,
                   'first_choice_equals_source_after':set(first_order(reframe,common)['choice'])==guards,
                   'exact_same_common_support_count':len(common),
                   'same_fingerprint_swap_changes_source_role_overlap_by':len(guards)-len(guards&wrong)}
    return {'statuses':[{ 'case':k, 'expected':v} for k,v in con], 'order_control':order_summary,
            'no_historical_receipt_synthesized':True}


def project(src):
    roles=source_roles(src)
    raw={k:src.j(k) for k in SLOTS}
    rows={k:payload(d,roles) for k,d in raw.items()}
    guards=frozenset(roles['guard_ids'])
    stats, common, all_ids, possible, _=fit(rows,guards)
    scope=source_selectors(src,stats['per_slot'],raw,rows,guards,roles['source_sha256'])
    anchor=anchor_study(common,guards,all_ids,possible)
    con=controls(roles,raw,rows,possible,common,all_ids,guards)
    return {'scope':{'sources':30,'unique_git_objects':28,'selected_rows':len(rows),'no_new_runs':True,
                     'old_scores_unchanged':True, 'slot_samples_are_historical_not_random_repetition':True},
            'sources_and_roles':{k:v for k,v in roles.items() if k!='difficulty'},
            'role_support':stats, 'additional_role_anchors':anchor,'W_and_CLI_statistic':scope,
            'calibrations':con,'no_whole_gate_test':True,'no_archived_code_execution':True}


def main():
    root=Path(__file__).resolve().parent
    ap=argparse.ArgumentParser()
    ap.add_argument('--repo',type=Path,default=Path.cwd())
    ap.add_argument('--manifest',type=Path,default=root/'pins.json')
    args=ap.parse_args()
    try:
        result=project(Sources(args.repo,args.manifest))
    except (ValueError,KeyError,TypeError, OSError,subprocess.CalledProcessError,SyntaxError) as e:
        print('projection refused: '+type(e).__name__+': '+str(e),file=sys.stderr)
        return 2
    print(json.dumps(result,ensure_ascii=False,sort_keys=True,indent=2))
    return 0


if __name__=='__main__':
    sys.exit(main())
