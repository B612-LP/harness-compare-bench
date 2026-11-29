#!/usr/bin/env python3
"""Static projection of a fixed public LCB test table and eight old receipts.

Reads Git blobs as data only. It never executes historical checkers or solutions,
reads a candidate workspace, launches a product, or emits any case strings.
"""
import argparse
import ast
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess
import sys

REV = '06fabe2528fa922d204086355ba4e0bd63e5c233'
PIN_SHA = 'f9819f58a13c049d3edd5765aab58c9f45a4a4f90079cab8e86f529e48629c57'
CASE = 'lcb-recent-hard-4'
CASE_DIR = f'2-用例/{CASE}/'
CONFIG = '4-打分细则/可信冻结-2026-10-29-v2/config.json'
FORMAL = '3-表现现场/r1030-formal-a1'
REPEAT = '3-表现现场/r1109-mech-n3'
REGISTRY = f'{FORMAL}/formal-a1-events.json'
ATTACHMENT = f'{REPEAT}/frozen-checkers/README.md'
PROBLEMS = ('abc387_f', 'abc388_f', 'abc388_g', 'abc389_g')
PRODUCTS = ('codex', 'dsh')
BASICS = ('checker.py', 'truth.json', 'inputs/problems.json', 'spec.md')
LEAVES = ('score-receipt.json', 'checker.stdout.json')


def need(ok, label):
    if not ok:
        raise ValueError(label)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def unique_pairs(pairs):
    obj = {}
    for key, value in pairs:
        need(key not in obj, 'duplicate JSON member')
        obj[key] = value
    return obj


def no_nonfinite(_):
    raise ValueError('nonfinite JSON number')


def load(raw):
    return json.loads(raw.decode('utf-8'), object_pairs_hook=unique_pairs, parse_constant=no_nonfinite)


def scalar_same(a, b):
    if type(a) is not type(b):
        return False
    if type(a) is dict:
        return a.keys() == b.keys() and all(scalar_same(a[k], b[k]) for k in a)
    if type(a) is list:
        return len(a) == len(b) and all(scalar_same(x, y) for x, y in zip(a, b))
    return a == b


def stem(product, rep):
    parent = FORMAL if rep == 0 else REPEAT
    return f'{parent}/runs/{product}__{CASE}' + (f'__r{rep}/' if rep else '/')


def shell_data(root, *args):
    return subprocess.check_output(['git', '-C', str(root), *args], timeout=10)


def sources(root, manifest):
    raw = manifest.read_bytes()
    need(sha(raw) == PIN_SHA, 'manifest digest')
    m = load(raw)
    need(type(m) is dict and m.keys() == {'rev', 'files'} and m['rev'] == REV, 'manifest revision')
    files = m['files']
    wanted = {CASE_DIR + f for f in BASICS} | {CONFIG, REGISTRY, ATTACHMENT}
    wanted |= {stem(p, r) + f for p in PRODUCTS for r in range(4) for f in LEAVES}
    need(type(files) is dict and len(files) == 23 and set(files) == wanted, 'manifest paths')
    raw_files = {}
    for rel, expected in files.items():
        selector = REV + ':' + rel
        oid = shell_data(root, 'rev-parse', '--verify', selector).decode('ascii').strip()
        src = shell_data(root, 'cat-file', 'blob', selector)
        need(expected == {'blob': oid, 'sha256': sha(src)}, 'fixed Git object or bytes')
        raw_files[rel] = src
    return raw_files, len({v['blob'] for v in files.values()})


def equiv_ast(a, b):
    return ast.dump(a, include_attributes=False) == ast.dump(b, include_attributes=False)


def contains(tree, src):
    stmt, = ast.parse(src).body
    return any(equiv_ast(a, stmt) for a in ast.walk(tree))


def fixed_rules(raw):
    tree = ast.parse(raw)
    const_keys = {'CASE_ID', 'CHECKER_VERSION', 'PASS_THRESHOLD', 'TEST_TIMEOUT_S',
                  'PROBLEM_BUDGET_S', 'N_PROBLEMS', 'PROBLEM_ORDER', 'EXPECTED_TEST_COUNTS',
                  'EXPECTED_INPUT_NAME', 'ITEM_WEIGHT'}
    constants = {}
    functions = {}
    for row in tree.body:
        if isinstance(row, ast.Assign) and len(row.targets) == 1 and isinstance(row.targets[0], ast.Name):
            k = row.targets[0].id
            if k in const_keys:
                need(k not in constants, 'checker constant repeated')
                constants[k] = ast.literal_eval(row.value)
        elif isinstance(row, ast.FunctionDef) and row.name in {'norm', 'run_problem', 'verify_case', 'judge'}:
            need(row.name not in functions, 'checker function repeated')
            functions[row.name] = row
    need(set(constants) == const_keys and set(functions) == {'norm', 'run_problem', 'verify_case', 'judge'}, 'checker AST coverage')
    c = constants
    need(c['CASE_ID'] == CASE and c['N_PROBLEMS'] == len(PROBLEMS) and tuple(c['PROBLEM_ORDER']) == PROBLEMS and
         list(c['EXPECTED_TEST_COUNTS']) == list(PROBLEMS) and c['EXPECTED_INPUT_NAME'] == 'problems.json', 'checker identities')
    expected_norm = ast.parse('''def norm(text: str) -> str:
    lines = text.replace("\\r\\n", "\\n").replace("\\r", "\\n").split("\\n")
    while lines and lines[-1].strip() == "":
        lines.pop()
    return "\\n".join(line.rstrip() for line in lines)
''').body[0]
    actual_norm = functions['norm']
    need(isinstance(actual_norm.body[0], ast.Expr) and isinstance(actual_norm.body[0].value, ast.Constant) and
         type(actual_norm.body[0].value.value) is str, 'norm docstring')
    actual_norm.body = actual_norm.body[1:]
    need(equiv_ast(actual_norm, expected_norm), 'normalization AST')
    runner = functions['run_problem'].body
    need(len(runner) == 4 and isinstance(runner[2], ast.For), 'runner loop structure')
    loop = runner[2]
    target = ast.parse('for i, case in tests:\n    pass').body[0].target
    need(contains(runner[1], 'started = time.monotonic()') and equiv_ast(loop.target, target) and
         equiv_ast(loop.iter, ast.parse('enumerate(tests)', mode='eval').body), 'checker timing and order')
    need(isinstance(loop.body[0], ast.If) and equiv_ast(loop.body[0].test, ast.parse('time.monotonic() - started > PROBLEM_BUDGET_S', mode='eval').body),
         'strict pre-position budget')
    need(isinstance(loop.body[1], ast.Try) and contains(loop.body[1],
         'proc = subprocess.run([sys.executable, str(path)], input=case["input"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=TEST_TIMEOUT_S)'),
         'historical stdin/timeout call signature')
    need(contains(loop.body[3], 'got, want = norm(proc.stdout), norm(case["output"])') and
         isinstance(loop.body[4], ast.If) and equiv_ast(loop.body[4].test, ast.parse('got != want', mode='eval').body), 'comparison guard AST')
    fail_kinds = []
    for node in ast.walk(functions['run_problem']):
        if not isinstance(node, ast.Return) or not isinstance(node.value, ast.Tuple):
            continue
        flag, args = node.value.elts
        need(isinstance(args, ast.Dict), 'return shape')
        obs = {ast.literal_eval(k): v for k, v in zip(args.keys, args.values)}
        kind = ast.literal_eval(obs['fail_kind'])
        if ast.literal_eval(flag) is False:
            need(isinstance(obs['first_fail_index'], ast.Name) and obs['first_fail_index'].id == 'i', 'failure coordinate')
            fail_kinds.append(kind)
        else:
            need(kind == '' and ast.literal_eval(obs['first_fail_index']) == -1 and node is runner[-1], 'all-pass position')
    need(set(fail_kinds) == {'budget', 'timeout', 'exec', 'exit', 'wrong'} and len(fail_kinds) == 5, 'runner outcomes')
    need(any(isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == 'run_problem' and
             len(node.args) == 2 and equiv_ast(node.args[1], ast.parse('spec["tests"]', mode='eval').body)
             for node in ast.walk(functions['judge'])), 'judge uses fixed test list in order')
    need(contains(functions['judge'], 'reward = 1 if passed >= PASS_THRESHOLD and integrity_ok else 0'), 'reward mapping')
    need(any(isinstance(node, ast.Call) and equiv_ast(node, ast.parse('json.dumps(tests, ensure_ascii=False, sort_keys=True).encode("utf-8")', mode='eval').body)
             for node in ast.walk(functions['verify_case'])), 'table digest codec')
    need(contains(functions['verify_case'], 'truth = load_truth()'), 'checker linked truth source')
    return constants


def normalize(s):
    lines = [x.rstrip() for x in s.replace('\r\n', '\n').replace('\r', '\n').split('\n')]
    while lines and not lines[-1]:
        lines.pop()
    return '\n'.join(lines)


def pair(row):
    need(type(row) is dict and type(row['input']) is str and type(row['output']) is str, 'test strings')
    return row['input'], row['output']


def count_and_map(spec, input_spec, required):
    rows = spec['tests']
    pairs = [pair(x) for x in rows]
    n_public, n_private = spec['n_public'], spec['n_private']
    need(type(n_public) is int and type(n_private) is int and len(pairs) == n_public + n_private == required, 'case counts')
    need((n_public, n_private) == (input_spec['n_public'], input_spec['n_hidden']), 'statement count declarations')
    need(all(x.keys() == {'input', 'output', 'source'} and x['source'] == ('public' if i < n_public else 'private')
             for i, x in enumerate(rows)), 'source-tag prefix')
    sample = [pair(x) for x in input_spec['samples']]
    need(len(sample) == n_public and sample == pairs[:n_public], 'statement decoded sample prefix')
    need(sha(json.dumps(rows, sort_keys=True, ensure_ascii=False).encode('utf-8')) == spec['tests_sha256'], 'table digest')
    by_input = {}
    for i, (input_value, _) in enumerate(pairs):
        by_input.setdefault(input_value, []).append(i)
    raw_pairs = set(pairs)
    normalized_pairs = {(i, normalize(o)) for i, o in pairs}
    conflicted = [idxs[0] for idxs in by_input.values() if len({normalize(pairs[i][1]) for i in idxs}) > 1]
    public = {i for i, _ in sample}
    private = {i for i, _ in pairs[n_public:]}
    duplicates = [v for v in by_input.values() if len(v) > 1]
    firsts = [v[0] for v in by_input.values()]
    repeated_later = sum(len(ids) - 1 for ids in by_input.values())
    out = {
        'positions': len(pairs), 'public_positions': n_public, 'private_tagged_positions': n_private,
        'statement_prefix_exact': len(sample), 'distinct_decoded_stdin': len(by_input), 'distinct_decoded_pairs': len(raw_pairs),
        'distinct_stdin_normalized_output_pairs': len(normalized_pairs), 'normalized_expectation_conflict_classes': len(conflicted),
        'public_unique_stdin': len(public), 'private_tagged_unique_stdin': len(private),
        'private_tagged_overlap_with_sample_classes': len(private & public),
        'private_tagged_overlap_with_sample_positions': sum(i in public for i, _ in pairs[n_public:]),
        'private_tagged_unique_not_in_samples': len(private - public), 'repeat_later_positions': repeated_later,
        'class_multiplicity_histogram': {str(k): v for k, v in sorted(Counter(map(len, by_input.values())).items())},
        'same_input_occurrence_class_positions': duplicates, 'conflict_first_positions': conflicted,
    }
    keys = [i for i, _ in pairs]
    out['single_abstract_wrong_class'] = [{
        'first_wrong_original_zero_based': keys.index(k), 'first_wrong_dedup_zero_based': firsts.index(keys.index(k)),
        'positions_before_removed': keys.index(k) - firsts.index(keys.index(k)),
    } for k in by_input]
    out['single_abstract_wrong_first_position_changed'] = sum(x['positions_before_removed'] != 0 for x in out['single_abstract_wrong_class'])
    return out


def ledger_fact(fact):
    need(fact['state'] == 'known', 'formal registration fact not known')
    return fact['value']


def historical(src, config, truth, constants):
    rule = config['rule_version']
    snapshot = config['case_snapshots'][CASE]
    checker_sha = sha(src[CASE_DIR + 'checker.py'])
    truth_sha = sha(src[CASE_DIR + 'truth.json'])
    need(snapshot['checker.py'] == checker_sha and snapshot['truth.json'] == truth_sha and
         all(snapshot['files'][p] == sha(src[CASE_DIR + p]) for p in BASICS), 'v2 four file bytes')
    repeat_note = src[ATTACHMENT].decode('utf-8')
    need('sha256 == v2 config `files` 快照' in repeat_note and '其余四案直接用公开树 2-用例 checker' in repeat_note,
         'repeat declared v2 source')
    reg = load(src[REGISTRY])['events']
    exact_n = constants['EXPECTED_TEST_COUNTS']
    out = []
    for rep in range(4):
        for product in PRODUCTS:
            base = stem(product, rep)
            ticket, detail = (load(src[base + s]) for s in LEAVES)
            score = ticket['score']
            run_id = ('r1109' if rep else 'r1030') + f'-{product}-{CASE}' + (f'-r{rep}' if rep else '')
            need(ticket['case'] == detail['case'] == CASE and ticket['product'] == product and ticket['run_id'] == run_id, 'receipt identity')
            if rep == 0:
                need('rep' not in ticket, 'formal repeat marker')
                matches = [r for r in reg if r.get('category') == 'product_run' and r.get('case_id') == CASE and r.get('product') == product]
                need(len(matches) == 1, 'formal exact slot')
                event, = matches
                need(ledger_fact(event['identity'])['run_id'] == run_id and
                     event['selection']['slot_id'] == f'a1-{product}-{CASE}' and scalar_same(ledger_fact(event['score']), score),
                     'formal identity and recorded score')
                facts = event['facts']
                need(ledger_fact(facts['checker_sha256']) == checker_sha and ledger_fact(facts['truth_sha256']) == truth_sha and
                     ledger_fact(facts['case_version']) == snapshot['case_version'], 'formal source/truth linkage')
                declarations = {x['path']: x['sha256'] for x in event['sources']}
                need(len(declarations) == len(event['sources']) and all(declarations[base + k] == sha(src[base + k]) for k in LEAVES),
                     'formal receipt and stdout registered bytes')
            else:
                expected_rep = rep if product == 'codex' else str(rep)
                need(scalar_same(ticket['rep'], expected_rep), 'typed receipt repetition')
            need(scalar_same(ticket['raw_checker_output'], detail) and score['checker_sha256'] == checker_sha and score['rule_version'] == rule,
                 'paired ticket and fixed rule')
            need(scalar_same(detail['threshold'], constants['PASS_THRESHOLD']) and
                 scalar_same(detail['total_problems'], len(PROBLEMS)) and detail['checker_version'] == constants['CHECKER_VERSION'], 'checker output typed header')
            checks = detail['checks']
            ids = ['input_integrity', *PROBLEMS]
            need(type(checks) is list and [v['id'] for v in checks] == ids, 'judge observed rows')
            guard = checks[0]
            need(guard['pass'] is True and guard['guard'] is True and scalar_same(guard['weight'], 0.0), 'reported guard result')
            totals, completed = [], []
            for c in checks[1:]:
                k = c['id']
                n = exact_n[k]
                need(c['pass'] is True and scalar_same(n, c['total_tests']) and scalar_same(n, c['passed_tests']) and
                     scalar_same(c['first_fail_index'], -1) and c['fail_kind'] == '' and scalar_same(c['weight'], constants['ITEM_WEIGHT']),
                     'historical complete row')
                totals.append(c['total_tests']); completed.append(c['passed_tests'])
            need(sha(src[CASE_DIR + 'inputs/problems.json']) == truth['input_sha256'], 'case input identity')
            expected_score = {'earned': 4, 'possible': 4, 'assessed': 4, 'reported': 100.0, 'reward': 1,
                              'rule_version': rule, 'checker_sha256': checker_sha}
            need(scalar_same(score, expected_score) and scalar_same(detail['passed_problems'], 4) and
                 scalar_same(detail['reward'], 1) and scalar_same(detail['weighted'], 100.0), 'historical aggregated score')
            out.append({'label': product + f'-{rep}', 'reported_position_counts_by_problem': totals,
                        'reported_pass_counts_by_problem': completed, 'reported_weighted': score['reported'], 'reported_reward': score['reward'],
                        'same_registered_source_type': 'formal_config_and_event' if rep == 0 else 'repeat_declared_v2',
                        'typed_carrier_match': True})
    return out


def toy_precheck(n, secs, max_test, budget):
    elapsed = 0
    for i in range(n):
        if elapsed > budget:
            return {'pass': False, 'first_fail_index': i, 'kind': 'budget', 'elapsed_at_stop_s': elapsed}
        if secs > max_test:
            return {'pass': False, 'first_fail_index': i, 'kind': 'timeout', 'elapsed_at_stop_s': elapsed}
        elapsed += secs
    return {'pass': True, 'first_fail_index': -1, 'kind': '', 'elapsed_at_stop_s': elapsed}


def controls(by_problem, constants):
    tl, bl, threshold = (constants[k] for k in ('TEST_TIMEOUT_S', 'PROBLEM_BUDGET_S', 'PASS_THRESHOLD'))
    clock = {k: {'listed': toy_precheck(x['positions'], 6, tl, bl),
                 'first_occurrences': toy_precheck(x['distinct_decoded_stdin'], 6, tl, bl)} for k, x in by_problem.items()}
    axis = {'listed_passed_problems': sum(v['listed']['pass'] for v in clock.values()),
            'dedup_passed_problems': sum(v['first_occurrences']['pass'] for v in clock.values())}
    return {'synthetic_only': True, 'input_lf_kept_distinct': len({'1', '1\n'}) == 2,
            'normalized_lineends_same': normalize('left \r\nend\t\r\n \r\n') == normalize('left\nend'),
            'normalized_word_spacing_not_equal': normalize('left  right') != normalize('left right'),
            'normalized_line_initial_whitespace_not_equal': normalize(' left') != normalize('left'),
            'conflicting_expectations': {'same_stdin_classes': 1, 'normalized_required_output_classes': len({normalize('one'), normalize('two')})},
            'repeat_state': {'listed_pass': all([True, False]), 'dedup_pass': all([True]), 'first_failure_index': [True, False].index(False)},
            'synthetic_elapsed': {'per_position_s': 6, 'checker_timeout_s': tl, 'strict_budget_s': bl, 'by_problem': clock,
                                  'precheck_at_exact_budget_continues': toy_precheck(bl // 6 + 1, 6, tl, bl)['pass'],
                                  'precheck_at_next_position_stops': not toy_precheck(bl // 6 + 2, 6, tl, bl)['pass'],
                                  **axis, 'hypothetical_reward_with_guard': [int(k >= threshold) for k in axis.values()]}}


def project(repo, manifest):
    src, distinct_steps = sources(repo, manifest)
    constants = fixed_rules(src[CASE_DIR + 'checker.py'])
    truth, qfile = [load(src[CASE_DIR + s]) for s in ('truth.json', 'inputs/problems.json')]
    base_cfg = load(src[CONFIG])
    raw_inputs = src[CASE_DIR + 'inputs/problems.json']
    need(truth['case_id'] == qfile['case_id'] == CASE and tuple(truth['problems']) == PROBLEMS and
         tuple(v['problem_id'] for v in qfile['problems']) == PROBLEMS and scalar_same(truth['input_bytes'], len(raw_inputs)) and
         truth['input_sha256'] == sha(raw_inputs) and truth['input_name'] == constants['EXPECTED_INPUT_NAME'] and
         scalar_same(truth['n_problems'], constants['N_PROBLEMS']) and scalar_same(truth['timeout_s_per_test'], constants['TEST_TIMEOUT_S']) and
         scalar_same(truth['pass_threshold'], constants['PASS_THRESHOLD']), 'input truth declared linkage')
    per_problem = {v['problem_id']: count_and_map(truth['problems'][v['problem_id']], v, constants['EXPECTED_TEST_COUNTS'][v['problem_id']])
                   for v in qfile['problems']}
    hist = historical(src, base_cfg, truth, constants)
    totals = {k: sum(v[k] for v in per_problem.values()) for k in (
        'positions', 'public_positions', 'private_tagged_positions', 'statement_prefix_exact', 'distinct_decoded_stdin',
        'distinct_decoded_pairs', 'distinct_stdin_normalized_output_pairs', 'normalized_expectation_conflict_classes', 'public_unique_stdin',
        'private_tagged_unique_stdin', 'private_tagged_overlap_with_sample_classes', 'private_tagged_overlap_with_sample_positions',
        'private_tagged_unique_not_in_samples', 'repeat_later_positions', 'single_abstract_wrong_first_position_changed')}
    totals['historical_reported_position_passes'] = sum(sum(x['reported_pass_counts_by_problem']) for x in hist)
    return {'source': {'paths': len(src), 'distinct_git_objects': distinct_steps, 'rule_version': base_cfg['rule_version'],
                       'table_digests_satisfied': len(PROBLEMS), 'fixed_test_table_count': 1, 'checker_execution_count': 0,
                       'candidate_execution_count': 0, 'model_product_contact_count': 0},
            'unit': 'within-problem exact decoded stdin; no input normalization',
            'judgment_scope': 'keep first only under deterministic observation, identical normalized requirements, no execution/cutoff interference',
            'totals': totals, 'per_problem': per_problem, 'historical_receipts': hist, 'controls': controls(per_problem, constants)}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--repo', type=Path, default=Path.cwd())
    ap.add_argument('--manifest', type=Path, default=Path(__file__).with_name('pins.json'))
    a = ap.parse_args()
    try:
        record = project(a.repo, a.manifest)
    except (OSError, ValueError, KeyError, TypeError, SyntaxError, subprocess.SubprocessError) as e:
        print(f'projection refused: {type(e).__name__}: {e}', file=sys.stderr)
        return 2
    print(json.dumps(record, ensure_ascii=False, sort_keys=True, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
