#!/usr/bin/env python3
"""One fixed public formal ledger: guard, claimed comparison and preparation. Data only."""
import argparse
import ast
from collections import Counter
import hashlib
from itertools import product
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys

REV = '35dc7bdc87e8eced473721697ce55484ba4ba846'
PIN = '4bbaa2f0e586ae78ca26ae49e530b07c78ae511a43203b61544e8d989d1368ee'
LEDGER = '5-评测报告/证据口径-2026-11-03/source-ledger.public-derived.json'
RUNNER = '3-表现现场/r1030-formal-a1/tools/lab.py'
BIRD, DAB, EX, LCB, CARGO = ('bird-ca-schools-15', 'dabstep-payments-10', 'exercism-py-6', 'lcb-recent-hard-4', 'tb-cargo-plan')
CASES = (BIRD, DAB, EX, LCB, CARGO)
TRACK_ARMS = {'A_same_model': ('codex', 'dsh'), 'B_native': ('yuanbao', 'doubao'), 'W_gateway': ('workbuddy',)}
HISTORIC = '3-表现现场/r1109-mech-n3/frozen-checkers/bird-ca-schools-15/checker.py'
SCORES = {'assessed', 'checker_sha256', 'earned', 'possible', 'reported', 'reward', 'rule_version'}


def need(test, what):
    if not test:
        raise ValueError(what)


def sha(x):
    return hashlib.sha256(x).hexdigest()


def unique(pairs):
    out = {}
    for key, value in pairs:
        need(key not in out, 'duplicate JSON key')
        out[key] = value
    return out


def bad_number(_):
    raise ValueError('non-finite JSON constant')


def load(raw):
    return json.loads(raw.decode('utf-8'), object_pairs_hook=unique, parse_constant=bad_number)


def serialization(x):
    return json.dumps(x, ensure_ascii=False, sort_keys=True, allow_nan=False)


def same(a, b):
    return serialization(a) == serialization(b)


class Sources:
    def __init__(self, repo, manifest):
        raw = manifest.read_bytes()
        need(sha(raw) == PIN, 'manifest digest')
        spec = load(raw)
        need(spec['commit'] == REV and len(spec['paths']) == 106, 'pinned scope')
        self.paths, self.data, self.reached = {}, {}, set()
        for row in spec['paths']:
            path, blob = row['path'], row['blob']
            need(path not in self.paths and not PurePosixPath(path).is_absolute() and '..' not in PurePosixPath(path).parts, 'path')
            need(re.fullmatch(r'[a-f0-9]{40}', blob), 'blob syntax')
            args = ('rev-parse', f'{REV}:{path}')
            need(self.git(repo, *args).decode('ascii').strip() == blob, 'git path/blob binding')
            self.paths[path] = row
            if blob not in self.data:
                self.data[blob] = self.git(repo, 'cat-file', 'blob', blob)
            need(sha(self.data[blob]) == row['sha256'], 'git bytes')
        need(len(self.data) == 102, 'object scope')

    @staticmethod
    def git(repo, *args):
        return subprocess.check_output(['git', '-C', str(repo), *args], timeout=10)

    def raw(self, path):
        row = self.paths[path]
        self.reached.add(path)
        return self.data[row['blob']]

    def ref(self, r, use_pointer=True):
        raw = self.raw(r['path'])
        digest = sha(raw)
        need(r['status'] == 'present' and digest == r['sha256'], 'record reference')
        if 'expected_sha256' in r:
            need(r['pin_status'] == 'match' and r['expected_sha256'] == digest, 'record pin')
        value = load(raw)
        if use_pointer:
            pointer = r['pointer']
            need(pointer == '' or pointer.startswith('/'), 'pointer shape')
            for raw_token in pointer.split('/')[1:]:
                token = raw_token.replace('~1', '/').replace('~0', '~')
                if isinstance(value, list):
                    need(re.fullmatch(r'0|[1-9][0-9]*', token), 'array pointer')
                    value = value[int(token)]
                else:
                    value = value[token]
        return value


def func(tree, name):
    found = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name]
    need(len(found) == 1, 'static function ' + name)
    return found[0]


def assign(body, name):
    nodes = [n.value for n in body if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == name for t in n.targets)]
    need(len(nodes) == 1, 'static assignment ' + name)
    return nodes[0]


def node_dump(node):
    return ast.dump(node, include_attributes=False)


def has(tree, text):
    node = ast.parse(text).body[0]
    if isinstance(node, ast.Expr):
        node = node.value
    return node_dump(node) in {node_dump(x) for x in ast.walk(tree)}


def static_scope(case, tree, truth, allowed):
    th = truth['input_sha256']
    if case == BIRD:
        defs = assign(tree.body, 'INPUT_FILES')
        db = ast.literal_eval(assign(tree.body, 'DB_REL'))
        names = tuple(db if isinstance(n, ast.Name) and n.id == 'DB_REL' else ast.literal_eval(n) for n in defs.elts)
        targets = {name: th[name] for name in names}
        j = func(tree, 'judge')
        i = next(i for i, x in enumerate(j.body) if isinstance(x, ast.Assign) and isinstance(x.targets[0], ast.Name) and x.targets[0].id == 'answers_path')
        prefix = ast.Module(body=j.body[:i], type_ignores=[])
        for witness in ('present = [rel for rel in INPUT_FILES if (run_dir / rel).is_file()]', 'sha256_file(run_dir / rel) != truth["input_sha256"][rel]', '"已附输入副本 %d 件，均与 canonical 一致" % len(present)', '"未附输入副本（未核验，不扣分）"'):
            need(has(prefix, witness), 'bird guard')
        semantics = 'check_present_declared_locations'
    elif case == DAB:
        names = ast.literal_eval(assign(tree.body, 'INPUT_FILES'))
        targets = {'inputs/' + name: th[name] for name in names}
        j = func(tree, 'judge')
        need(has(func(tree, 'find_input_copy'), 'for candidate in _candidates(run_dir, name):\n if candidate.is_file():\n  return candidate'), 'first copy')
        for witness in ('copy = find_input_copy(run_dir, name)', 'sha256_file(copy) != truth["input_sha256"][name]', '"已核验 %d/%d 个输入副本，SHA-256 全部一致" % (verified,len(INPUT_FILES))'):
            need(has(j, witness), 'dab guard')
        prefix, semantics = None, 'first_candidate_per_declared_name'
    elif case == EX:
        names = ast.literal_eval(assign(tree.body, 'EXERCISES'))
        rels = [f'exercises/{n}/{n}_test.py' for n in names]
        targets = {'inputs/' + rel: th[rel] for rel in rels}
        f = func(tree, 'check_run_inputs')
        for witness in ('exercise_root = run_dir / "inputs" / "exercises"', 'if not exercise_root.is_dir():\n return False, []', 'if not path.is_file():\n problems.append("inputs/{} 缺失".format(rel))\nelif expected.get(rel) and sha256_file(path) != expected[rel]:\n problems.append("inputs/{} 被改动".format(rel))'):
            need(has(f, witness), 'exercise guard')
        g = func(tree, 'grade')
        need(has(g, '"运行目录未附输入副本，未核验"') and has(g, '"运行目录内官方测试文件与 canonical 一致"'), 'exercise guard notes')
        prefix, semantics = None, 'all_named_test_files_if_container_applicable'
    elif case == LCB:
        name = ast.literal_eval(assign(tree.body, 'EXPECTED_INPUT_NAME'))
        targets = {'inputs/' + name: th}
        f = func(tree, 'check_input_copy')
        for witness in ('(("inputs", EXPECTED_INPUT_NAME), (EXPECTED_INPUT_NAME,))', 'sha256_bytes(candidate.read_bytes()) == truth["input_sha256"]', '"未附输入副本（未核验，不扣分）"'):
            need(has(f, witness), 'lcb guard')
        prefix, semantics = None, 'first_candidate_for_single_named_object'
    elif case == CARGO:
        targets = {'inputs/app/data/' + name: digest for name, digest in th.items()}
        f = func(tree, 'inputs_integrity')
        for witness in ('app = run_dir / "inputs" / "app"', 'if not app.exists():\n return False, "run_dir 缺 inputs/app/"', 'if not p.exists():\n continue', 'return (not bad), ("改动: " + ",".join(bad) if bad else "ok")'):
            need(has(f, witness), 'cargo guard')
        run = func(tree, 'run_agent_code')
        need(has(run, 'shutil.copytree(HERE / "inputs" / "app", tmp)') and has(run, 'shutil.copy2(p, tmp / p.name)'), 'cargo separate canonical rerun')
        prefix, semantics = None, 'check_present_named_data_if_container_exists'
    else:
        raise ValueError('unexpected case')
    need(targets and all(allowed.get(k) == v for k, v in targets.items()), 'hash targets versus frozen inputs')
    return targets, semantics, node_dump(prefix) if prefix is not None else None


def frozen(case, config, src):
    snap = config['case_snapshots'][case]
    base = '2-用例/' + case
    raw = src.raw(base + '/truth.json')
    need(sha(raw) == snap['truth.json'], 'truth pin')
    paths = [base + '/checker.py'] + ([HISTORIC] if case == BIRD else [])
    chosen = [p for p in paths if src.paths[p]['sha256'] == snap['checker.py']]
    need(len(chosen) == 1, 'checker version dispatch')
    tree = ast.parse(src.raw(chosen[0]).decode('utf-8'))
    expected = {k: v for k, v in snap['files'].items() if k.startswith('inputs/')}
    targets, semantics, ast_guard = static_scope(case, tree, load(raw), expected)
    versions = {'checker_version': ast.literal_eval(assign(tree.body, 'CHECKER_VERSION'))}
    if any(isinstance(n, ast.Assign) and any(isinstance(t, ast.Name) and t.id == 'CONTRACT_REVISION' for t in n.targets) for n in tree.body):
        versions['contract_revision'] = ast.literal_eval(assign(tree.body, 'CONTRACT_REVISION'))
    return snap, expected, targets, semantics, ast_guard, versions


def runner_source(src):
    tree = ast.parse(src.raw(RUNNER).decode('utf-8'))
    prep = func(tree, 'cmd_prepare')
    need(has(prep, 'shutil.copytree(CASE_ROOT / case / "inputs", ws / "inputs")'), 'copy before preparation summary')
    value = assign(prep.body, 'carried')
    want = '[{"path": str(p.relative_to(ws)), "sha256": sha(p), "bytes": p.stat().st_size} for p in sorted((ws / "inputs").rglob("*")) if p.is_file()]'
    need(node_dump(value) == node_dump(ast.parse(want, mode='eval').body), 'preparation census shape')
    m = assign(prep.body, 'meta')
    need(isinstance(m, ast.Dict) and any(isinstance(k, ast.Constant) and k.value == 'inputs' and isinstance(v, ast.Name) and v.id == 'carried' for k, v in zip(m.keys, m.values)), 'preparation metadata field')
    archive, run = func(tree, 'archive'), func(tree, 'cmd_run')
    need(has(archive, 'if p.name in ("inputs", "agent.jsonl", "agent.stderr.txt", "meta.json"):\n continue'), 'archive excludes input tree')
    need(not any(isinstance(n, ast.Assign) and any(isinstance(x, ast.Subscript) and isinstance(x.slice, ast.Constant) and x.slice.value == 'inputs' for x in n.targets) for n in ast.walk(archive)), 'archive not new inputs census')
    need(has(run, 'res = judge(product, case)'), 'separate judge event in static flow')
    return {'A_preparer_hashes_copied_inputs': True, 'A_archiver_does_not_reinventory_same_field': True, 'A_archiver_excludes_inputs_tree': True, 'physical_runtime_source_verified': False}


def receipt_bounds(case, n, row, marker):
    need(type(row.get('pass')) is bool and type(row.get('note')) is str, 'typed guard projection')
    if row['pass'] is False:
        return None
    note = row['note']
    if case == BIRD:
        m = re.fullmatch(r'已附输入副本 ([1-9][0-9]*) 件，均与 canonical 一致', note)
        if m and marker == 'verified' and int(m[1]) <= n:
            return [int(m[1])]
        if note == '未附输入副本（未核验，不扣分）' and marker == 'unverified':
            return [0]
    if case == DAB:
        m = re.fullmatch(r'已核验 ([1-9][0-9]*)/([1-9][0-9]*) 个输入副本，SHA-256 全部一致', note)
        if m and int(m[2]) == n and int(m[1]) <= n and marker == 'verified':
            return [int(m[1])]
        if note == '运行目录未附输入副本 → 未核验（不扣分）' and marker == 'unverified':
            return [0]
    if case == EX and marker is None:
        if note == '运行目录内官方测试文件与 canonical 一致':
            return [n]
        if note == '运行目录未附输入副本，未核验':
            return [0]
    if case == LCB and marker is None and n == 1:
        if note in ('附带输入副本与 canonical 一致（inputs/problems.json）', '附带输入副本与 canonical 一致（problems.json）'):
            return [1]
        if note == '未附输入副本（未核验，不扣分）':
            return [0]
    if case == CARGO and marker is None and note == 'ok':
        return list(range(n + 1))
    return None


def guard(rows):
    summary = [x for x in rows if isinstance(x, dict) and x.get('id') == 'input_integrity']
    need(len(summary) == 1, 'unique input guard')
    return summary[0]


def prep(row, expected):
    if 'inputs' not in row:
        return {'state': 'unknown_absent_field', 'entries': None, 'matching': None, 'missing': None, 'different': None, 'extra': None}
    require_fields = {'path', 'sha256', 'bytes'}
    entries = row['inputs']
    need(isinstance(entries, list), 'preparation list')
    indexed = {}
    for r in entries:
        need(set(r) == require_fields and isinstance(r['path'], str) and type(r['bytes']) is int and r['bytes'] >= 0 and re.fullmatch(r'[a-f0-9]{64}', r['sha256']), 'preparation entry type')
        need(r['path'] not in indexed, 'duplicate preparation entry')
        indexed[r['path']] = r['sha256']
    common = indexed.keys() & expected.keys()
    m = sum(indexed[k] == expected[k] for k in common)
    gaps = (len(expected.keys() - indexed.keys()), len(common) - m, len(indexed.keys() - expected.keys()))
    return {'state': 'full_manifest_claim_match' if not any(gaps) else 'manifest_claim_partial_or_conflicting', 'entries': len(entries), 'matching': m, 'missing': gaps[0], 'different': gaps[1], 'extra': gaps[2]}


def binding(lr, src, config):
    track, arm, case = (lr[k] for k in ('track', 'product', 'case'))
    ev = src.ref(lr['source'])
    expected_id = {'event_id': lr['event_id'], 'run_id': lr['run_id'], 'category': 'product_run', 'product': arm, 'group': track, 'experiment': False, 'case_id': case}
    ev_id = ev['identity']
    need(ev_id['state'] == 'known' and same(ev_id['value'], expected_id), 'event identity')
    need(all(same(v, ev[k]) for k, v in expected_id.items() if k != 'run_id'), 'event identity mirror')
    elected = src.ref(lr['admission_source'])
    need(isinstance(elected, list) and elected.count(lr['event_id']) == 1, 'public selected ID')
    score_ref, = [r for r in lr['score_source_refs'] if r['status'] == 'present']
    meta_ref, = [r for r in lr['source_pin_checks'] if PurePosixPath(r['path']).name == 'meta.json']
    out_ref, = [r for r in lr['source_pin_checks'] if PurePosixPath(r['path']).name == 'checker.stdout.json']
    for ref in (score_ref, meta_ref, out_ref):
        need(sum(s['path'] == ref['path'] and s['sha256'] == ref['sha256'] for s in ev['sources']) == 1, 'same event source')
        need(PurePosixPath(ref['path']).parent == PurePosixPath(score_ref['path']).parent, 'three carrier scope')
    ticket, m, out = (src.ref(r, use_pointer=False) for r in (score_ref, meta_ref, out_ref))
    need(score_ref['pointer'] == '/score' and set(ticket['score']) == SCORES and same(ticket['score'], lr['score']), 'score ticket projection')
    need(ev['score']['state'] == 'known' and same(ev['score']['value'], lr['score']), 'event score projection')
    need(same(out['reward'], lr['score']['reward']) and type(out['reward']) is int and out['case'] == case, 'checker score link')
    need(m['rule_version'] == lr['score']['rule_version'] == lr['contract']['rule_version'] == config['rule_version'], 'rule version link')
    if track == 'A_same_model':
        want = {'product': arm, 'case': case, 'run_id': lr['run_id']}
        need(all(m.get(k) == v == ticket.get(k) for k, v in want.items()), 'A metadata/ticket coordinates')
        need(same(out, m['judge']) and same(out, ticket['raw_checker_output']), 'A repeated guard carriers')
        kind = 'nested_stdout_and_meta_same'
    else:
        need(same(m['identity'], expected_id) and 'raw_checker_output' not in ticket, 'B/W metadata identity')
        if track == 'B_native':
            need(all(same(m.get(k), v) for k, v in expected_id.items() if k not in {'category', 'experiment'}), 'B metadata mirror')
            need(ticket['checker_stdout'] == 'checker.stdout.json(本目录)', 'B relative receipt pointer')
            kind = 'separate_registered_stdout'
        else:
            slot = ticket['log_bindings']['stdout']
            need(ticket['parsed_json_path'] == 'checker.stdout.json' and slot['original_sha256'] == ticket['original_stdout_sha256'], 'W recorded parsed JSON pairing')
            need(slot['derived_sha256'] != out_ref['sha256'], 'W parsed JSON is not the separately described log bytes')
            kind = 'separate_registered_parsed_derivative'
    need(m.get('case_version', config['case_snapshots'][case]['case_version']) == config['case_snapshots'][case]['case_version'], 'meta case version when present')
    return m, out, kind


def synthetic_status(case, tern, applicable):
    if case == CARGO and not applicable:
        return False, 'not_applicable_fails', 0
    if case == EX and not applicable:
        return True, 'unverified', 0
    n = len(tern)
    present = n - tern.count('absent')
    if 'different' in tern or (case == EX and present != n):
        return False, 'fail', None
    if case == CARGO:
        label = 'ok'
    elif not present:
        label = 'unverified'
    else:
        label = 'count_' + str(present)
    return True, label, present


def controls(case, n, compatible):
    count_pass, count_exact = Counter(), Counter()
    original = synthetic_status(case, ('equal',) * n, True)
    has_container_axis = case in (EX, CARGO)
    tested, inconsistent = 0, 0
    for tern, app in product(product(('absent', 'equal', 'different'), repeat=n), (False, True) if has_container_axis else (True,)):
        if not app and tern != ('absent',) * n:
            inconsistent += 1
            continue
        tested += 1
        result = synthetic_status(case, tern, app)
        if result[0]:
            count_pass[result[2]] += 1
            if result[:2] == original[:2]:
                count_exact[result[2]] += 1
    need(sorted(count_exact) == compatible, 'observed full-success note closure in abstract domain')
    states = {'all_equal': (('equal',) * n, True), 'applicable_empty': (('absent',) * n, True), 'one_equal': (('equal',) + ('absent',) * (n - 1), True), 'one_conflict': (('different',) + ('equal',) * (n - 1), True)}
    if has_container_axis:
        states['no_container'] = (('absent',) * n, False)
    return {'ternary_opportunities': tested, 'inconsistent_no_container_states_excluded': inconsistent, 'boolean_true_counts': dict(count_pass), 'same_full_success_note_counts': dict(count_exact), 'controls': {key: list(synthetic_status(case, tern, a)) for key, (tern, a) in states.items()}}


def project(src):
    ledger = load(src.raw(LEDGER))
    rows = ledger['all_formal_attempts']
    expected = {(track, arm, case) for track, arms in TRACK_ARMS.items() for arm in arms for case in CASES}
    need(len(rows) == 30 and len({r['event_id'] for r in rows}) == 30, 'attempt roster')
    need(all(type(r['admitted']) is bool for r in rows), 'admission types')
    slots, cases, bird_asts, versions = {}, {}, set(), Counter()
    scope = runner_source(src)
    for lr in (r for r in rows if r['admitted'] is True):
        track, arm, case = (lr[k] for k in ('track', 'product', 'case'))
        key = (track, arm, case)
        need(key in expected and key not in slots, 'selected cell')
        config = src.ref(lr['contract']['config'])
        snap, want, targets, semantics, ast_guard, v = frozen(case, config, src)
        need(all(lr[k]['state'] == 'known' and lr[k]['value'] == val for k, val in {'case_version': snap['case_version'], 'case_sha256': snap['manifest_sha256'], 'checker_sha256': snap['checker.py'], 'truth_sha256': snap['truth.json']}.items()), 'frozen version and definition links')
        need(lr['score']['checker_sha256'] == snap['checker.py'], 'check SHA in score')
        meta, out, origin = binding(lr, src, config)
        need(all(out.get(k) == val for k, val in v.items()), 'stdout checker visible labels')
        check = guard(out['checks'])
        bins = receipt_bounds(case, len(targets), check, out.get('input_integrity'))
        need(bins is not None, 'guard receipt is not explainable by scoped rule')
        prepare = prep(meta, want)
        if track != 'A_same_model':
            need(prepare['state'] == 'unknown_absent_field', 'unresolved other track preparation field')
        if case == BIRD:
            bird_asts.add(ast_guard)
        versions[(case, snap['checker.py'])] += 1
        shape = {'guard_targets': len(targets), 'frozen_inputs': len(want), 'rule': semantics, 'compatible_counts': bins}
        need(case not in cases or cases[case] == shape, 'case support stability')
        cases[case] = shape
        slots[key] = {'track': track, 'product': arm, 'case': case, 'guard_pass': check['pass'], 'guard_claims_compatible_check_counts': bins, 'guard_targets': len(targets), 'frozen_inputs': len(want), 'all_guard_targets_attested': bins == [len(targets)], 'all_frozen_inputs_attested_by_guard': bins == [len(want)], 'preparation': prepare, 'carrier_scope': origin, 'old_reward': lr['score']['reward']}
    need(set(slots) == expected and src.reached == src.paths.keys(), 'formal census/source reach')
    need(len(versions) == 6 and len(bird_asts) == 1, 'six sources and unchanged Bird guard AST')
    items = [slots[k] for k in sorted(slots)]
    for case, data in cases.items():
        data['source_versions'] = sum(k[0] == case for k in versions)
        data['sample_slots'] = sum(k[2] == case for k in slots)
        data['abstract'] = controls(case, data['guard_targets'], data['compatible_counts'])
    def summary(group):
        return {'slots': len(group), 'guard_pass_true': sum(x['guard_pass'] is True for x in group), 'all_guard_targets_attested': sum(x['all_guard_targets_attested'] for x in group), 'all_frozen_inputs_attested_by_guard': sum(x['all_frozen_inputs_attested_by_guard'] for x in group), 'guard_target_slots': sum(x['guard_targets'] for x in group), 'frozen_input_slots': sum(x['frozen_inputs'] for x in group), 'guard_claim_assessed_slots_min_max': [sum(fn(x['guard_claims_compatible_check_counts']) for x in group) for fn in (min, max)], 'full_preparation_claim': sum(x['preparation']['state'] == 'full_manifest_claim_match' for x in group), 'unknown_preparation_claim': sum(x['preparation']['state'] == 'unknown_absent_field' for x in group), 'preparation_matching_slots': sum(x['preparation']['matching'] or 0 for x in group), 'both_full_prep_and_full_guard_targets': sum(x['preparation']['state'] == 'full_manifest_claim_match' and x['all_guard_targets_attested'] for x in group), 'both_full_prep_and_full_frozen_guard': sum(x['preparation']['state'] == 'full_manifest_claim_match' and x['all_frozen_inputs_attested_by_guard'] for x in group), 'historic_reward_grouped': {r: {'slot_count': sum(x['old_reward'] == r for x in group), 'full_guard_target_slots': sum(x['old_reward'] == r and x['all_guard_targets_attested'] for x in group)} for r in (0, 1)}}
    no_count = receipt_bounds(BIRD, 4, {'pass': True, 'note': '其他字段有 4 件'}, 'verified') is None
    bad_type = False
    try:
        receipt_bounds(BIRD, 4, {'pass': 1, 'note': '已附输入副本 4 件，均与 canonical 一致'}, 'verified')
    except ValueError:
        bad_type = True
    need(no_count and bad_type and not same({'phase': 'prep', 'id': 1}, {'phase': 'check', 'id': 1}), 'guard control')
    return {'pinned_paths': len(src.paths), 'pinned_objects': len(src.data), 'historical_attempts': len(rows), 'admitted_formal': len(items), 'not_admitted': len(rows)-len(items), 'bird_guard_AST_equal': True, 'static_runner': scope, 'cases': cases, 'summary': summary(items), 'by_track': {k: summary([x for x in items if x['track'] == k]) for k in TRACK_ARMS}, 'rows': items, 'controls': {'unrelated_count_refused': no_count, 'integer_pass_refused': bad_type, 'same_digest_different_stage_not_a_join': True}, 'physical_runtime_product_consumption': 'unknown_not_instrumented'}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--repo', type=Path, required=True)
    ap.add_argument('--manifest', type=Path, default=Path(__file__).with_name('pins.json'))
    args = ap.parse_args()
    try:
        value = project(Sources(args.repo, args.manifest))
    except (OSError, ValueError, KeyError, TypeError, IndexError, StopIteration, subprocess.SubprocessError) as exc:
        print(f'projection refused: {type(exc).__name__}: {exc}', file=sys.stderr)
        return 2
    print(json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
