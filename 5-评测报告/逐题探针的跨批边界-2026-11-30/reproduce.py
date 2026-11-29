#!/usr/bin/env python3
"""Read a fixed public receipt table to compare diagnostic subsets, without running any old code."""
import argparse
import ast
from collections import Counter
from fractions import Fraction
import hashlib
from itertools import combinations, product
import json
from math import ceil
from pathlib import Path
import re
import subprocess
import sys

REV = '9ddb89619aec8aaf8e59ee7a25e4f3af1f809bcb'
PIN = '327721c4f03250ca64b48d38ee3518b653042695ea6bbe161000b8c9a67584f4'
BASE = '3-表现现场/'
FORMAL = BASE + 'r1030-formal-a1'
REPEAT = BASE + 'r1031-variance-n3'
LATE = BASE + 'r1109-mech-n3'
FORMAL_ROWS = FORMAL + '/formal-a1-events.json'
EARLY_ROWS = '5-评测报告/可重复性-n3-2026-10-29/verify-matrix-r1031-n3.json'
LATE_ROWS = LATE + '/adjudications.json'
FINAL_ROWS = LATE + '/reviews/lead-integrity-review.json'
FROZEN_README = LATE + '/frozen-checkers/README.md'
LATE_DOC = LATE + '/README.md'
LATE_DOC_PIN = ('9a56c23cc542d4d3ee88734762d9e571adf32737', 'a7d471b5d001f96237d099d3341ac586df89702abfae3dadf7a48cfbd78effa3')
CFG = '4-打分细则/可信冻结-2026-10-29-v2/config.json'
BIRD, DAB = 'bird-ca-schools-15', 'dabstep-payments-10'
PRODUCTS = ('codex', 'dsh')
CASES = (BIRD, DAB)
RULE = 'freeze-20261029-v2'
MODES = ('original_carriers', 'require_embedded_vector', 'conditional_adopt_documented_batch_identity')
FILES = ('score-receipt.json', 'checker.stdout.json')
QA = {BIRD: ('inputs/questions.json', 15, 'question_id', 'N_QUESTIONS'), DAB: ('inputs/questions.jsonl', 10, 'task_id', 'N_TASKS')}


def need(condition, label):
    if not condition:
        raise ValueError(label)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def unique(pairs):
    out = {}
    for k, v in pairs:
        need(k not in out, 'duplicate JSON member')
        out[k] = v
    return out


def bad_constant(_):
    raise ValueError('nonfinite JSON')


def decode(raw):
    return json.loads(raw.decode('utf-8'), object_pairs_hook=unique, parse_constant=bad_constant)


def same(left, right):
    if type(left) is not type(right):
        return False
    if type(left) is dict:
        return left.keys() == right.keys() and all(same(x, right[k]) for k, x in left.items())
    if type(left) is list:
        return len(left) == len(right) and all(same(a, b) for a, b in zip(left, right))
    return left == right


def fields(obj, expected, label):
    need(type(obj) is dict and all(k in obj and same(obj[k], v) for k, v in expected.items()), label)


def one(xs, label):
    need(len(xs) == 1, label)
    return xs[0]


def slot_dir(stage, p, c, rep):
    tag = f'{p}__{c}'
    if stage == 'early' and rep == 1:
        return f'{FORMAL}/runs/{tag}'
    home = LATE if stage == 'late' else f'{REPEAT}/{p}'
    return f'{home}/runs/{tag}__r{rep}'


def src_anchors(c):
    prefix = f'2-用例/{c}/'
    q_path = prefix + QA[c][0]
    checker = (LATE + f'/frozen-checkers/{c}/checker.py') if c == BIRD else prefix + 'checker.py'
    return q_path, checker


def keys_for_manifest():
    paths = {CFG, FORMAL_ROWS, EARLY_ROWS, LATE_ROWS, FINAL_ROWS, FROZEN_README}
    for c in CASES:
        paths.update(src_anchors(c))
    for stage, p, c, rep in product(('early', 'late'), PRODUCTS, CASES, (1, 2, 3)):
        base = slot_dir(stage, p, c, rep)
        paths.update(f'{base}/{leaf}' for leaf in FILES)
        if stage == 'late':
            paths.add(f'{base}/adjudication.json')
    return paths


def git_raw(repo, path, oid, digest):
    needle = f'{REV}:{path}'
    ident = subprocess.check_output(['git', '-C', str(repo), 'rev-parse', '--verify', needle], timeout=6).decode('ascii').strip()
    need(ident == oid, 'Git object mismatch')
    raw = subprocess.check_output(['git', '-C', str(repo), 'cat-file', 'blob', ident], timeout=6)
    need(sha(raw) == digest, 'Git payload mismatch')
    return raw


def source(repo, path):
    raw = path.read_bytes()
    need(sha(raw) == PIN, 'fixed manifest digest mismatch')
    m = decode(raw)
    need(m['rev'] == REV and set(m['files']) == keys_for_manifest() and len(m['files']) == 70, 'fixed manifest keys')
    n = len({x['blob'] for x in m['files'].values()})
    need(n == 65, 'fixed object census')
    cache = {p: git_raw(repo, p, info['blob'], info['sha256']) for p, info in m['files'].items()}
    return cache, n


def code_keys(raw, total_name):
    tree = ast.parse(raw)
    vals = {}
    for node in tree.body:
        if not isinstance(node, ast.Assign):
            continue
        for t in node.targets:
            if isinstance(t, ast.Name) and t.id in ('CASE_ID', total_name, 'THRESHOLD'):
                need(t.id not in vals, 'repeated static constant')
                vals[t.id] = ast.literal_eval(node.value)
    return vals


def scope(c, cache, cfg):
    q_path, checker = src_anchors(c)
    q_leaf, count, qkey, k_total = QA[c]
    cs = cfg['case_snapshots'][c]
    check_sha = sha(cache[checker])
    need(check_sha == cs['checker.py'] == cs['files']['checker.py'], 'frozen checker family')
    if c == BIRD:
        note = cache[FROZEN_README].decode('utf-8')
        need(check_sha in note and 'v2' in note and 'bird-ca-schools-15/checker.py' in note, 'attachment checksum statement')
    need(sha(cache[q_path]) == cs['files'][q_leaf], 'question list bytes')
    if c == BIRD:
        q_rows = decode(cache[q_path])
    else:
        raw = cache[q_path]
        need(raw.endswith(b'\n'), 'question table LF framing')
        q_rows = [decode(line) for line in raw[:-1].split(b'\n')]
    typ = int if c == BIRD else str
    need(type(q_rows) is list and len(q_rows) == count and all(type(x[qkey]) is typ for x in q_rows), 'fixed question id type')
    qids = tuple('q'+str(x[qkey]) for x in q_rows)
    need(len(set(qids)) == count and all(re.fullmatch(r'q[1-9][0-9]*', q) for q in qids), 'question keys unique and decimal')
    static = code_keys(cache[checker], k_total)
    fields(static, {'CASE_ID': c, k_total: count, 'THRESHOLD': 0.8}, 'fixed published constants')
    threshold = Fraction(str(static['THRESHOLD']))
    return qids, check_sha, threshold, ceil(threshold * count)


def extract_checks(body, qids, c):
    expected = {'input_integrity', 'answers_file', 'answers_schema', 'answers_coverage'} if c == BIRD else {'answers_format', 'input_integrity'}
    need(type(body) is list, 'checks shape')
    out, guards = {}, {}
    qset = set(qids)
    for row in body:
        q, bit = row['id'], row['pass']
        need(type(q) is str and type(bit) is bool, 'checks strict typed coordinates')
        need(q not in out and q not in guards, 'checks duplicate')
        if q in expected:
            guards[q] = bit
        elif q in qset:
            if c == DAB:
                fields(row, {'task_id': q[1:]}, 'task_id label disagrees')
            out[q] = bit
        else:
            raise ValueError('checks outside scoring and guard lists')
    need(set(out) == qset and set(guards) == expected, 'checks missing')
    return out, guards


def round_to(n, count, places):
    return round(100.0 * n / count, places)


def rate_same(actual, expected):
    return type(actual) in (int, float) and abs(actual - expected) < 1e-10


def extract_ticket(rec, side, identity, qids, c, check_sha, threshold, k):
    label = identity['id']
    recovered = identity['stage'] == 'late' and identity['product'] == 'dsh' and c == BIRD
    identity_cols = {'case': c, 'product': identity['product'], 'run_id': identity['run_id']}
    if recovered:
        need(not {'raw_checker_output', 'score', 'case', 'product', 'run_id', 'rep'} & rec.keys(), 'recovered header shape')
        need('judging_incident' in rec and type(rec['judging_incident']['cause']) is str and 'retro-judged' in rec['judging_incident']['cause'] and rec['judging_incident']['pre_fix_checker_stdout'] == 'checker-error-prefix.json', 'recovered score declaration')
        need(side.get('run_dir') == f"archive://launch-r1109/dsh/runs/dsh__{c}__r{identity['rep']}/workspace", 'recovered candidate path declaration')
        head = rec
    else:
        fields(rec, identity_cols, 'receipt slot key')
        if identity['stage'] == 'early' and identity['rep'] == 1:
            need('rep' not in rec, 'formal receipt rep not absent')
        else:
            rep = identity['rep'] if identity['product'] == 'codex' else str(identity['rep'])
            fields(rec, {'rep': rep}, 'receipt rep typed')
        need(same(rec['raw_checker_output'], side), 'receipt body different from sidecar')
        head = rec['score']
    fields(side, {'case': c, 'binary': True, 'threshold': float(threshold)}, 'printed scope')
    if c == DAB:
        fields(side, {'case_id': c, 'scoring_mode': 'official-compat', 'n_tasks': len(qids)}, 'official entry point')
        main = side['official_compat']
        fields(main, {'scorer_version': 'dabstep-official-port-v0.1'}, 'official scorer version')
        need(all(same(side[x], main[x]) for x in ('reward', 'weighted', 'score_rate', 'correct', 'checks')), 'selected output differs from official branch')
        shadow, sh_guard = extract_checks(side['strict_contract']['checks'], qids, c)
    else:
        fields(side, {'n_questions': len(qids)}, 'Bird denominator')
        main, shadow, sh_guard = side, None, None
    by_id, guards = extract_checks(main['checks'], qids, c)
    correct, n = sum(by_id.values()), len(qids)
    gate = all(guards.values())
    need(gate, 'printed guards not all true in fixed cohort')
    ink = side.get('input_integrity')
    need(ink == ('unverified' if recovered else 'verified'), 'input integrity state, not a bool proxy')
    if shadow is not None:
        need(same(sh_guard, guards) and same(side['gates'], guards), 'DAB gate rows differ')
        need(main['failed'] == [x['id'] for x in main['checks'] if x['pass'] is False], 'official failed list inconsistent')
    else:
        need(sorted(main['failed_questions']) == sorted(q[1:] for q, bit in by_id.items() if not bit), 'Bird failed list inconsistent')
    reward = int(gate and correct >= k)
    fields(main, {'correct': correct, 'reward': reward}, 'official sidecar arithmetic')
    places = 2 if c == BIRD else 1
    need(rate_same(main['weighted'], round_to(correct, n, places)), 'sidecar score precision')
    fields(head, {'earned': correct, 'possible': n, 'assessed': n, 'reward': reward, 'rule_version': RULE, 'checker_sha256': check_sha}, 'receipt point and version equality')
    need(any(rate_same(head['reported'], round_to(correct, n, p)) for p in ((2, 8) if c == BIRD else (1,))), 'receipt score precision')
    loc = side.get('run_dir')
    need(type(loc) is str, 'checker run_dir type')
    address = ('per_rep_archive_label' if recovered else 'r1030_shared_workspace_label' if '/r1030/' in loc else 'r1031_workspace_label' if '/r1031/' in loc else 'other_label')
    return dict(id=label, bits=tuple(by_id[x] for x in qids), reward=reward, points=correct, head=head, guard=gate,
                carrier='retro_sidecar_only' if recovered else 'embedded_equals_sidecar', input_integrity=ink, address_label=address,
                strict_diff=None if shadow is None else sum(by_id[x] != shadow[x] for x in qids))


def identity_at(stage, p, c, rep):
    formal = stage == 'early' and rep == 1
    batch = 'r1109' if stage == 'late' else 'r1030' if formal else 'r1031'
    kind = 'mech-n3' if stage == 'late' else 'formal-a1' if formal else 'var-n3'
    tail = f'{p}-{c}'
    run_id = f'{batch}-{tail}'+('' if formal else f'-r{rep}')
    event_id = f'{kind}-{tail}'+('-01' if formal else f'-r{rep}')
    return dict(id=f'{stage}/{p}/{rep}', case=c, stage=stage, batch=batch, product=p, rep=rep, run_id=run_id, event_id=event_id, formal=formal)


def valid_slot(meta, ticket, root, cache, registries, check_sha):
    formal, early, late, finals = registries
    r, case, p = meta['rep'], meta['case'], meta['product']
    ids = {x: meta[x] for x in ('event_id', 'run_id')}
    inner = ids | {'case_id': case, 'product': p, 'category': 'product_run', 'group': 'A_same_model', 'experiment': False}
    if meta['formal']:
        z = one([x for x in formal if x['event_id'] == ids['event_id']], 'formal registered row')
        fields(z, {x: inner[x] for x in ('event_id', 'case_id', 'product', 'category', 'group', 'experiment')}, 'formal wrapper identity')
        fields(z['identity'], {'state':'known'}, 'formal known identity')
        fields(z['identity']['value'], inner, 'formal nested identity')
        need('rep' not in z['identity']['value'], 'formal nested rep shape')
        fields(z['selection'], {'slot_id': f'a1-{p}-{case}', 'kind': 'first'}, 'formal slot selection')
        fields(z['facts']['final_adjudication'], {'state': 'known','value': 'valid'}, 'formal final historical eligibility')
        fields(z['facts']['checker_sha256'], {'state': 'known','value': check_sha}, 'formal checker source')
        fields(z['score'], {'value': ticket['head'], 'state':'known'}, 'formal score receipt association')
        for path in [f'{root}/{x}' for x in FILES] + [CFG]:
            proof = one([x for x in z['sources'] if x['path'] == path], 'formal exact references')
            fields(proof, {'sha256':sha(cache[path])}, 'formal carrier hash')
        return {'identity_status':'bound_formal', 'repair_compatible':False, 'late_override':False}
    if meta['stage'] == 'early':
        z = one([x for x in early if x['event_id'] == ids['event_id']], 'early registered row')
        fields(z, ids | {'case':case, 'product':p, 'rep':r, 'run_dir':root}, 'early verification roster')
        checks = z['checks']
        fields(checks['a_checker_sha'], {'status':'pass','frozen_config_sha':check_sha,'receipt_sha':check_sha,'meta_rule_version':RULE}, 'early frozen source crosscheck')
        row = checks['c_weighted_recompute']
        fields(row, {'status':'pass','scored_items':ticket['head']['possible'],'earned':ticket['points'], 'reward_stdout':ticket['reward'], 'reward_meta':ticket['reward'], 'expected_denominator':ticket['head']['possible']}, 'early scoring crosscheck only')
        need(rate_same(row['weighted_stdout'], round_to(ticket['points'], ticket['head']['possible'], 2 if case == BIRD else 1)), 'early stdout score')
        fields(row['receipt_crosscheck'], {x: True for x in ('present','earned_match','possible_match','reported_match','reward_match','rule_version_match')}, 'early receipt match statements')
        return {'identity_status':'bound_early_score_join', 'repair_compatible':False, 'late_override':False,
                'pre_registration_clock_check': checks['b_meta_timing']['status']}
    original = decode(cache[f'{root}/adjudication.json'])
    consolidated = one([x for x in late if x['event_id'] == ids['event_id']], 'late registry')
    fields(original, ids, 'late original top identity')
    fields(consolidated, ids, 'late roster top identity')
    final = finals.get(f'{p}__{case}__r{r}')
    fields(consolidated['identity'], inner | {'rep':str(r)}, 'late roster typed identity')
    need(same({a:v for a,v in original.items() if a!='identity'}, {a:v for a,v in consolidated.items() if a!='identity'}), 'late nonidentity field change')
    grade = original['final_adjudication']
    if final is not None:
        fields(final, {'in_run_adjudication': grade, 'final_adjudication':'valid'}, 'declared late lead override')
    else:
        need(grade == 'valid', 'late original not eligible and no lead review')
    if p == 'codex':
        fields(original, {'rep':r}, 'late Codex original rep')
        need('identity' not in original, 'native Codex identity shape')
    else:
        fields(original['identity'], inner, 'late DSH original inner identity except rep')
    if ticket['carrier'] == 'retro_sidecar_only':
        need(type(original['judging_incident']) is str and original['judging_incident'] == ticket['head']['judging_incident']['cause'], 'retro attribution statement')
    else:
        need('judging_incident' not in original, 'unexpected incident for nested vector')
    rep_conflict = p == 'dsh' and not same(original['identity']['rep'], str(r))
    if rep_conflict:
        need(case == BIRD and r in (2,3) and same(original['identity']['rep'],'1') and ticket['carrier'] == 'retro_sidecar_only', 'unrecognized late identity disagreement')
    return {'identity_status':'conflicting_declared_rep' if rep_conflict else 'bound_late_declared', 'repair_compatible':rep_conflict, 'late_override':final is not None}


def failure_labels(row, qids):
    return [q for q,b in zip(qids,row['bits']) if not b]


def composition(rows, pair_ids):
    distinct = set()
    for i,j in pair_ids:
        a,b = rows[i],rows[j]
        if a is not None and b is not None:
            d = sum((x!=y)<<t for t,(x,y) in enumerate(zip(a['bits'],b['bits'])))
            if d:
                distinct.add(d)
    return distinct


def minimals(n, need_to_hit, base=0):
    # A different full-vector pair is retained iff at least one differing column is selected.
    remaining = [d for d in need_to_hit if not d & base]
    avail = [t for t in range(n) if not base & (1<<t)]
    for length in range(len(avail)+1):
        matches = [sum(1<<t for t in subset) for subset in combinations(avail,length)
                   if all(any(d & (1<<t) for t in subset) for d in remaining)]
        if matches:
            return matches
    raise ValueError('nonempty full-vector difference has no coordinate')


def printable(qids, mask):
    return [q for t,q in enumerate(qids) if mask & (1<<t)]


def score_projection(rows, pair_ids, mask):
    c = Counter(full_equal=0, full_different=0, unknown_pairs=0, merged_different_pairs=0,
                projected_false_split_pairs=0, same_points_different_pairs=0, same_reward_different_pairs=0)
    false_merges = []
    for i,j in pair_ids:
        a,b = rows[i],rows[j]
        if a is None or b is None:
            c['unknown_pairs'] += 1
            continue
        full_diff = a['bits'] != b['bits']
        projection_same = all(x==y for t,(x,y) in enumerate(zip(a['bits'],b['bits'])) if mask & (1<<t))
        if full_diff:
            c['full_different'] += 1
            if a['points'] == b['points']:
                c['same_points_different_pairs'] += 1
            if a['reward'] == b['reward']:
                c['same_reward_different_pairs'] += 1
            if projection_same:
                c['merged_different_pairs'] += 1
                false_merges.append([a['id'],b['id']])
        else:
            c['full_equal'] += 1
            c['projected_false_split_pairs'] += int(not projection_same)
    return dict(c, pair_denominator=len(pair_ids), known_pairs=c['full_equal']+c['full_different'], missed_pair_ids=false_merges)


def threshold_status(row, mask, n, k):
    if row is None:
        return {'status':'identity_or_vector_unknown'}
    m = bin(mask).count('1')
    t = sum(b and bool(mask & (1<<i)) for i,b in enumerate(row['bits']))
    hi = t+n-m
    state = 'at_least_k' if t>=k else 'strictly_below_k' if hi<k else 'threshold_unknown'
    return {'id':row['id'], 'status':state, 'kept_true':t, 'kept_false':m-t, 'possible_correct_min':t,'possible_correct_max':hi}


def measure(rows, qids, k):
    n = len(qids)
    e, l = list(combinations(range(6),2)), list(combinations(range(6,12),2))
    cross, union = list(product(range(6),range(6,12))), list(combinations(range(12),2))
    ee, le, ue = (composition(rows,pairs) for pairs in (e,l,union))
    em, lm, um = (minimals(n,diffs) for diffs in (ee,le,ue))
    def cohort_data(pairs, relevant):
        return {'distinct_full_difference_masks':len(relevant),'comparison':score_projection(rows,pairs,(1<<n)-1)}
    suff = []
    for req in em:
        extras = minimals(n,ue,req)
        suff.append({'probe':printable(qids,req), 'early':score_projection(rows,e,req), 'late':score_projection(rows,l,req),
                     'across':score_projection(rows,cross,req),'all':score_projection(rows,union,req),
                     'min_additional_for_known_union': [printable(qids,m) for m in extras],
                     'threshold_early_then_late': [threshold_status(row, req, n, k) for row in rows]})
    reverse = [{'probe':printable(qids, req),'late':score_projection(rows,l,req),'early':score_projection(rows,e,req),
                'across':score_projection(rows,cross,req)} for req in lm]
    return {'admitted_by_stage':[sum(x is not None for x in rows[:6]), sum(x is not None for x in rows[6:])],
            'early_distinct_vectors':len({x['bits'] for x in rows[:6] if x is not None}),
            'late_distinct_vectors':len({x['bits'] for x in rows[6:] if x is not None}),
            'early':cohort_data(e,ee), 'late':cohort_data(l,le), 'across':cohort_data(cross,composition(rows,cross)), 'all':cohort_data(union,ue),
            'all_minimal_early_probes':suff, 'all_minimal_late_probes_reversed':reverse,
            'all_minimal_known_union_probes':[printable(qids,m) for m in um]}


def demo_row(text, label, threshold):
    bs = tuple(x=='1' for x in text)
    return {'id':label,'bits':bs,'points':sum(bs),'reward':int(sum(bs)>=threshold)}


def controls():
    e = [demo_row(x, f'e{i}', 1) for i,x in enumerate(('000','110'))]
    l = [demo_row(x, f'l{i}', 1) for i,x in enumerate(('000','100'))]
    same_n1 = [demo_row(x, f'n{i}', 1) for i,x in enumerate(('01','10'))]
    same_n2 = [demo_row(x, f'n{i}', 2) for i,x in enumerate(('01','10'))]
    both = [(0,1)]
    em = minimals(3,composition(e,both))
    zero = minimals(3,composition([e[0],e[0]],both))
    result = {'zero_axes_known_equal':zero==[0], 'missed_after_unique_difference_removed':score_projection(l,both,2)['merged_different_pairs'],
              'early_equally_short_have_different_transfer':[score_projection(l,both,a)['merged_different_pairs'] for a in em],
              'same_points_distinct_reward_one':score_projection(same_n1,both,3)['same_reward_different_pairs'] == 1 and same_n1[0]['reward'] == same_n1[1]['reward'] == 1,
              'same_points_distinct_reward_zero':score_projection(same_n2,both,3)['same_reward_different_pairs'] == 1 and same_n2[0]['reward'] == same_n2[1]['reward'] == 0,
              'missing_is_not_equal':score_projection([l[0],None],both,2)['unknown_pairs'] == 1,
              'one_true_may_leave_opposed_rewards':threshold_status(same_n2[0],2,2,2)['status'] == 'threshold_unknown' and demo_row('11','another',2)['reward'] != same_n2[0]['reward'],
              'strict_bool_type':not same(1,True)}
    mini = [{'id':'q1','task_id':'1','pass':True},{'id':'q2','task_id':'2','pass':False},{'id':'answers_format','pass':True},{'id':'input_integrity','pass':True}]
    for name, rows in [('reject_duplicate_coordinate',mini+[mini[0]]),('reject_missing_even_if_wrong_label_substitute', [{**mini[0],'id':'q3','task_id':'3'}]+mini[1:]),('reject_integer_boolean',[{**mini[0],'pass':1}]+mini[1:])]:
        try:
            extract_checks(rows,('q1','q2'), DAB)
        except ValueError:
            result[name] = True
        else:
            result[name] = False
    need(all(result[k] for k in result if k!='early_equally_short_have_different_transfer') and result['early_equally_short_have_different_transfer']==[0,1], 'control result')
    return result


def project(repo, manifest):
    cache, n_objects = source(repo, manifest)
    doc = git_raw(repo, LATE_DOC, *LATE_DOC_PIN).decode('utf-8').split('\n')
    fixed_line = doc[38]
    for literal in ['批根 `adjudications.json` 元数据修正', 'dsh bird r2/r3', '`identity.rep` 曾误为 "1"', '除 identity 外 canonical 全等']:
        need(literal in fixed_line, 'historical public repair statement')
    cfg = decode(cache[CFG])
    fields(cfg, {'rule_version':RULE}, 'rule frozen')
    finals = decode(cache[FINAL_ROWS])
    fields(finals, {'kind':'lead-integrity-review', 'batch':'r1109-mech-n3'}, 'late final review scope')
    regs = (decode(cache[FORMAL_ROWS])['events'],decode(cache[EARLY_ROWS])['runs'],decode(cache[LATE_ROWS]),finals['verdicts'])
    cases_out = {}
    for c in CASES:
        qids, digest, t, k = scope(c,cache,cfg)
        table = []
        for stage,p,r in product(('early','late'),PRODUCTS,(1,2,3)):
            meta = identity_at(stage,p,c,r)
            root = slot_dir(stage,p,c,r)
            rec, side = [decode(cache[f'{root}/{leaf}']) for leaf in FILES]
            ticket = extract_ticket(rec,side,meta,qids,c,digest,t,k)
            ticket.update(valid_slot(meta,ticket,root,cache,regs,digest))
            table.append(ticket)
        variants = {}
        summaries = []
        for item in table:
            admitted = item['identity_status']!='conflicting_declared_rep'
            fields_kept = ('id','identity_status','carrier','late_override','pre_registration_clock_check','input_integrity','address_label','strict_diff','repair_compatible')
            summary = {k:item[k] for k in fields_kept if k in item}
            summary.update(points=None,reward=None,failed_labels=None)
            if admitted:
                summary.update(points=item['points'],reward=item['reward'],failed_labels=failure_labels(item,qids))
            summaries.append(summary)
        for mode in MODES:
            candidate = [x if (mode==MODES[2] or (x['identity_status']!='conflicting_declared_rep' and (mode!=MODES[1] or x['carrier']=='embedded_equals_sidecar'))) else None for x in table]
            variants[mode] = measure(candidate,qids,k)
            if mode==MODES[2]:
                variants[mode]['restored_under_assumption'] = [{'id':x['id'],'failed_labels':failure_labels(x,qids),'points':x['points'],'reward':x['reward']} for x in table if x['repair_compatible']]
        cases_out[c] = {'coordinate_order':list(qids),'slot_roster':summaries,'modes':variants,'threshold':{'question_count':len(qids),'passing_true_certificate_min':k,
         'failing_false_certificate_min':len(qids)-k+1,'conditional_on_guards':True},'strict_branch_not_scored':c==DAB}
    return {'source':{'fixed_paths':len(cache),'distinct_git_objects':n_objects,'additional_declared_identity_correction_note':True,
                      'nominal_historical_slots':24,'new_trial_count':0,'new_judge_count':0},'cases':cases_out,'synthetic_controls':controls()}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, default=Path.cwd())
    parser.add_argument('--manifest', type=Path, default=Path(__file__).with_name('pins.json'))
    a = parser.parse_args()
    try:
        result = project(a.repo,a.manifest)
    except (ValueError, TypeError, SyntaxError, KeyError, IndexError, OSError, subprocess.SubprocessError) as error:
        print(f'projection refused: {type(error).__name__}: {error}', file=sys.stderr)
        return 2
    print(json.dumps(result,indent=2,sort_keys=True,ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
