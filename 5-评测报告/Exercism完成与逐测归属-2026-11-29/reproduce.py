#!/usr/bin/env python3
"""Static protocol plus exact public receipt projection. No grader imports or execution."""
import ast
from collections import Counter
from hashlib import sha256
from itertools import combinations
import json
import math
from pathlib import Path
import re
import shlex
import subprocess
import sys

PIN = 'c3b0efcbe82c37ba50180053aaafe6ecb14fc21330c5034f60e552541be263cc'


def require(predicate, why):
    if not predicate:
        raise ValueError(why)


def read_inputs(root, pin_path):
    data = pin_path.read_bytes()
    require(sha256(data).hexdigest() == PIN, 'pin bytes')
    pin = json.loads(data)
    commit = pin['commit']
    require(len(pin['files']) == 20, 'path count')
    out = {}
    for label, expected in pin['files'].items():
        obj = subprocess.check_output(['git', 'rev-parse', '--verify', commit + ':' + expected['path']], cwd=root, timeout=4).decode('ascii').strip()
        require(obj == expected['oid'], 'object binding: ' + label)
        raw = subprocess.check_output(['git', 'cat-file', 'blob', obj], cwd=root, timeout=4)
        require(len(raw) == expected['bytes'] and sha256(raw).hexdigest() == expected['sha256'], 'content binding: ' + label)
        out[label] = raw
    return pin, out


def names(node, value):
    return isinstance(node, ast.Name) and node.id == value


def called(node, attr):
    return isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr == attr


def assignments(tree):
    out = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            try:
                out[node.targets[0].id] = ast.literal_eval(node.value)
            except ValueError:
                pass
    return out


def protocol(source, source_runner):
    checker, runner = ast.parse(source), ast.parse(source_runner)
    constants = assignments(checker)
    run_main = next(n for n in runner.body if isinstance(n, ast.FunctionDef) and n.name == 'main')
    suite_run = next(n for n in run_main.body if isinstance(n, ast.Expr) and called(n.value, 'run') and names(n.value.func.value, 'suite'))
    payload = next(n for n in run_main.body if isinstance(n, ast.Assign) and any(names(t, 'payload') for t in n.targets))
    values = {k.value: v for k, v in zip(payload.value.keys, payload.value.values)}
    require(isinstance(values['complete'], ast.Constant) and values['complete'].value is True, 'complete not literal true')
    require(names(values['protocol'], 'PROTOCOL') and assignments(runner)['PROTOCOL'] == 'exercism-completion-v1', 'protocol')
    saved = next(n for n in run_main.body if isinstance(n, ast.With) and any(isinstance(v, ast.Expr) and called(v.value, 'write') for v in n.body))
    selector = next(n for n in run_main.body if isinstance(n, ast.Return))
    pick = selector.value
    require(isinstance(pick, ast.IfExp) and called(pick.test, 'wasSuccessful') and names(pick.test.func.value, 'result') and ast.literal_eval(pick.body) == 0 and ast.literal_eval(pick.orelse) == 1, 'exit rule')
    require(suite_run.lineno < payload.lineno < saved.lineno < selector.lineno, 'runner order')
    result = next(n for n in runner.body if isinstance(n, ast.ClassDef) and n.name == 'AccountingResult')
    for callback, field in [('startTest','started_ids'), ('stopTest','stopped_ids'), ('addSuccess','success_ids')]:
        fn = next(n for n in result.body if isinstance(n, ast.FunctionDef) and n.name == callback)
        require(any(isinstance(n, ast.Expr) and called(n.value, 'append') and isinstance(n.value.func.value, ast.Attribute) and n.value.func.value.attr == field and called(n.value.args[0], 'id') for n in fn.body), 'callback ' + callback)
    run_parent = next(n for n in checker.body if isinstance(n, ast.FunctionDef) and n.name == 'run_unittest')
    parent = ast.get_source_segment(source.decode('utf-8'), run_parent)
    for clause in ['proc.returncode == 0', 'data.get("protocol") == "exercism-completion-v1"', 'data.get("complete") is True', 'for key in ("started_ids", "stopped_ids", "success_ids")', 'len(data.get("success_ids", []))', '("failures", "errors", "skipped", "expected_failures", "unexpected_successes")']:
        require(clause in parent, 'checker clause ' + clause)
    return constants, {'suite_run_line':suite_run.lineno, 'payload_line':payload.lineno, 'write_line':saved.lineno, 'exit_line':selector.lineno, 'callbacks':3, 'success_requires_zero_exit':True, 'summary_exposes_all_three_id_lists':False}


NOTE = re.compile(r'完成回执 tests=(\d+)/(\d+) exit=(-?\d+)\Z')


def summarize_receipt(raw, constants):
    data = json.loads(raw)
    ex = constants['EXERCISES']
    counts = constants['EXPECTED_TEST_COUNTS']
    require(data['case'] == constants['CASE_ID'] and data['checker_version'] == constants['CHECKER_VERSION'], 'checker version')
    require(tuple(r['id'] for r in data['checks']) == ('input_integrity', *ex), 'receipt labels/order')
    guard = data['checks'][0]
    rows = {}
    for row in data['checks'][1:]:
        name = row['id']
        c = row.get('completion')
        m = NOTE.fullmatch(row['note'])
        require(isinstance(row['pass'], bool), 'not Boolean pass')
        if not c or not m or not c.get('complete'):
            rows[name] = {'passed':row['pass'], 'admitted':False}
            continue
        n, denominator, code = map(int, m.groups())
        require(counts[name] == denominator == c['expected'] and c['tests_run'] == n, 'count linkage ' + name)
        require(type(c['complete']) is bool and type(c['identities_match']) is bool, 'nonboolean receipt field')
        values = {k:c[k] for k in ('discovered','started','stopped','succeeded','tests_run','failures','errors','skipped')}
        require(all(type(v) is int and v >= 0 for v in values.values()), 'bad count ' + name)
        successes, failures, errors, skips = (values[k] for k in ('succeeded','failures','errors','skipped'))
        full = all(values[k] == denominator for k in ('discovered','started','stopped','tests_run'))
        success_id_count_admits_equality = successes == denominator
        projected_green = code == 0 and full and success_id_count_admits_equality and c['identities_match'] and (failures, errors, skips) == (0,0,0)
        require(row['pass'] == projected_green, 'public projection does not agree ' + name)
        rows[name] = dict(values, passed=row['pass'], admitted=True, expected=denominator, complete=c['complete'], exit=code, identities_match=c['identities_match'], full_count=full, missing_tests_run=n != denominator, success_id_count_admits_equality=success_id_count_admits_equality)
    passed = sum(x['passed'] for x in rows.values())
    require(round(passed * 100 / len(ex), 2) == data['weighted'], 'weighted field')
    require(int(guard['pass'] and passed >= constants['PASS_THRESHOLD']) == data['reward'], 'binary field')
    high_detail = all(x['admitted'] for x in rows.values())
    return {'guard':guard['pass'], 'passed':passed, 'weighted':data['weighted'], 'reward':data['reward'], 'all_completion_rows_admitted':high_detail,'success_events':sum(x['succeeded'] for x in rows.values()) if high_detail else None, 'planned_tests':sum(counts.values()), 'exercises':rows}


def uncertainty(canonical, posthoc, pov):
    cls = [n for n in ast.parse(canonical).body if isinstance(n, ast.ClassDef)]
    methods = [n for c in cls for n in c.body if isinstance(n, ast.FunctionDef) and n.name.startswith('test_')]
    api_map = {}
    for n in methods:
        apis = {node.func.attr for node in ast.walk(n) if called(node,'from_pov') or called(node,'path_to')}
        require(len(apis) == 1, 'method classifications')
        api_map[n.name] = apis.pop()
    candidates = [x for x in sorted(set(re.findall(r'`(test_[A-Za-z0-9_]+)`', posthoc.decode('utf-8')))) if x in api_map]
    n, k = pov['expected'], pov['failures']
    require(len(api_map) == n == 15 and len(candidates) == k == 3, '15×3 scope')
    require(pov['full_count'] and pov['succeeded'] == n-k and pov['errors'] == 0 and pov['skipped'] == 0, 'failure set model caveat')
    overlaps = Counter(); api_split = Counter(); witness = {}
    for failed in combinations(sorted(api_map), k):
        overlap = len(set(failed) & set(candidates))
        reroot = sum(api_map[x] == 'from_pov' for x in failed)
        overlaps[overlap] += 1
        api_split[reroot] += 1
        witness.setdefault(overlap, list(failed))
    matrix = [[math.comb(n-r-s,k-r) for s in range(n-k+1)] for r in range(k+1)]
    unanimous = [j for j in range(n+1) if all(matrix[r][j-r] == 1 for r in range(k+1) if 0 <= j-r <= n-k)]
    unique_minimum_given_labels = min(r+s for r in range(k+1) for s in range(n-k+1) if matrix[r][s] == 1)
    return {'classification_counts':dict(Counter(api_map.values())), 'posthoc_names':candidates,
            'compatible_sets':sum(overlaps.values()), 'overlap_histogram':dict(overlaps), 'from_pov_fail_count_histogram':dict(api_split),
            'disjoint_witness':witness[0], 'coinciding_witness':witness[k],
            'partial_id_count':matrix, 'min_favorable_certificate_size':unique_minimum_given_labels,
            'fixed_preselect_worst_case':min(unanimous), 'adaptive_worst_case':n-1,
            'reason_for_adaptive_bound':'for first n-2 queried IDs expose k-1 failures and n-k-1 successes; last two still swap'}


def run(root, pin_path):
    pin, raw = read_inputs(root, pin_path)
    checker_path = pin['files']['source_checker']['path']
    frozen = json.loads(raw['v5_config'])
    receipt = json.loads(raw['b2_receipt'])
    table = json.loads(raw['v5_table'])
    event = 'formal-b2-doubao-exercism-py-6-01'
    require(event in table['groups']['B_native'], 'formal membership')
    case_pin = frozen['case_snapshots']['exercism-py-6']
    # The freeze names the provided test copy, not the canonical path. Match the
    # canonical pinned bytes by content; this is not a historical runtime receipt.
    for rel, label in [('checker.py','source_checker'), ('trusted_runner.py','source_runner'), ('inputs/exercises/pov/pov_test.py','canonical_pov')]:
        require(case_pin['files'][rel] == sha256(raw[label]).hexdigest(), 'case pin ' + rel)
    require(receipt['score']['checker_sha256'] == case_pin['checker.py'], 'score checker SHA')
    command_names_correct = checker_path in shlex.split(receipt['checker_command'])
    string_names_correct = receipt['checker'] == checker_path
    require(command_names_correct and not string_names_correct, 'receipt mismatch shape')
    cs, steps = protocol(raw['source_checker'], raw['source_runner'])
    formal = {label:summarize_receipt(raw[label],cs) for label in pin['formal']}
    repeat = {label:summarize_receipt(raw[label],cs) for label in pin['repeat']}
    b2 = formal['B-Doubao']; pov = b2['exercises']['pov']
    require((receipt['score']['earned'], receipt['score']['possible'], receipt['score']['assessed'], receipt['score']['reward']) == (b2['passed'],len(cs['EXERCISES']),len(cs['EXERCISES']),b2['reward']), 'score receipt')
    require(round(receipt['score']['reported'],2) == b2['weighted'], 'receipt weighted')
    require(b'complete=true' in raw['old_taxonomy'] and b'F5' in raw['old_taxonomy'], 'old record not found')
    require(b'identities_match=false' in raw['posthoc'], 'posthoc coverage')
    return {'input_path_count':len(raw), 'input_object_count':len({v['oid'] for v in pin['files'].values()}),
            'protocol':steps, 'case_version':case_pin['case_version'],
            'b2_binding':{'formal_membership':True, 'checker_version_pins':3,'score_digest_matches':True,'command_names_expected_checker':command_names_correct,'checker_string_names_expected_checker':string_names_correct,'runtime_loaded_bytes_authenticated':False},
            'formal':formal, 'r1109':repeat, 'conditional_failure_sets':uncertainty(raw['canonical_pov'],raw['posthoc'],pov)}


if __name__ == '__main__':
    result = run(Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv)>2 else Path(__file__).with_name('pins.json'))
    print(json.dumps(result, sort_keys=True, indent=2, ensure_ascii=False))
