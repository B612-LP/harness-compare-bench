#!/usr/bin/env python3
"""Read fixed public Git blobs and reproduce position-specific task-file contrasts only."""
import argparse
import ast
from collections import Counter
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys

COMMIT = '25523bd29721a5cc34ac0cb5d172526e0edecea2'
PIN = 'cf6ed6e65065a7874daaf8a2328ab1799db08099f28447a44f1b81eca9ee793c'
FORMAL, EARLY, LATE = 'r1030-formal-a1', 'r1031-variance-n3', 'r1109-mech-n3'
CASES = ('bird-ca-schools-15', 'dabstep-payments-10', 'exercism-py-6', 'lcb-recent-hard-4', 'tb-cargo-plan')
PRODUCTS = {'codex': 'Codex CLI', 'dsh': 'DSH CLI'}
BATCHES = {FORMAL: (1,), EARLY: (2, 3), LATE: (1, 2, 3)}
ROLE_PATHS = {
    'freeze_config': '4-打分细则/可信冻结-2026-10-29-v2/config.json',
    'formal_builder': f'3-表现现场/{FORMAL}/tools/lab.py',
    'early_codex_builder': f'3-表现现场/{EARLY}/tools-codex/lab.py',
    'early_dsh_builder': f'3-表现现场/{EARLY}/tools-dsh/lab.py',
    'prior_main_result': '4-打分细则/正式开场的留存任务与主线-2026-11-30/result.json',
    'prior_main_method': '4-打分细则/正式开场的留存任务与主线-2026-11-30/README.md',
    'late_method': f'3-表现现场/{LATE}/README.md',
    'exercism_input_roles': '2-用例/exercism-py-6/inputs/README.md',
    **{f'instructions/{c}': f'2-用例/{c}/instruction.md' for c in CASES},
}
READ_SOURCE = "(CASE_ROOT / case / 'instruction.md').read_text(encoding='utf-8').rstrip()"
RETURN = "head + body + '\\n' + DISCIPLINE"
MODES = {'exact': (False, False), 'project_product_only': (True, False),
         'project_workspace_only': (False, True), 'project_both': (True, True)}


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def obj(pairs):
    out = {}
    for k, v in pairs:
        need(k not in out, 'duplicate JSON member')
        out[k] = v
    return out


def reject_constant(_):
    raise ValueError('nonfinite JSON literal')


def parse(raw):
    return json.loads(raw.decode('utf-8'), object_pairs_hook=obj, parse_constant=reject_constant)


def key(row):
    return row['batch'], row['rep'], row['product'], row['case']


def paths(identity):
    batch, rep, prod, case = identity
    half = f'{prod}/' if batch == EARLY else ''
    suffix = '' if batch == FORMAL else f'__r{rep}'
    directory = f'3-表现现场/{batch}/{half}runs/{prod}__{case}{suffix}'
    meta = 'meta.public-derived.json' if batch == LATE else 'meta.json'
    return f'{directory}/workspace/TASK.md', f'{directory}/{meta}'


def load(repo, manifest):
    raw = manifest.read_bytes()
    need(sha(raw) == PIN, 'fixed manifest SHA mismatch')
    pin = parse(raw)
    need(pin['schema'] == 'fixed-cli-task-origin/1' and pin['commit'] == COMMIT,
         'fixed manifest identity')
    env = dict(os.environ, GIT_NO_LAZY_FETCH='1', GIT_NO_REPLACE_OBJECTS='1')

    def git(*args):
        return subprocess.check_output(('git', '-C', str(repo), *args), env=env)

    cache, seen = {}, set()

    def read(e, path):
        need(e['path'] == path and path not in seen, 'path membership')
        seen.add(path)
        oid = git('rev-parse', '--verify', f'{COMMIT}:{path}').decode('ascii').strip()
        need(re.fullmatch('[0-9a-f]{40}', oid) and e['object'] == oid, 'fixed object ID')
        if oid not in cache:
            cache[oid] = git('cat-file', 'blob', oid)
        b = cache[oid]
        need(type(e['bytes']) is int and e['bytes'] == len(b) and e['sha256'] == sha(b),
             'fixed object bytes')
        return b

    slots = {}
    need(set(pin['roles']) == set(ROLE_PATHS), 'source inventory')
    roles = {name: read(pin['roles'][name], path) for name, path in ROLE_PATHS.items()}
    expected = {(b, r, p, c) for b, rs in BATCHES.items() for r in rs for p in PRODUCTS for c in CASES}
    for x in pin['slots']:
        a = key(x)
        need(type(a[1]) is int and a in expected and a not in slots, 'slot key roster')
        t, m = paths(a)
        slots[a] = (read(x['task'], t), parse(read(x['meta'], m)))
    need(set(slots) == expected and len(seen) == 133 and len(cache) == 103, 'fixed roster size')
    return roles, slots


def one(items, what):
    items = list(items)
    need(len(items) == 1, what)
    return items[0]


def assignment(rows, name):
    return one((s.value for s in rows if isinstance(s, ast.Assign) and len(s.targets) == 1 and
                isinstance(s.targets[0], ast.Name) and s.targets[0].id == name),
               'unique assignment for ' + name)


def recipe(raw, role):
    mod = ast.parse(raw.decode('utf-8'))
    spec = assignment(mod.body, 'DISCIPLINE')
    need(isinstance(spec, ast.Constant) and type(spec.value) is str, 'discipline literal')
    f = one((n for n in mod.body if isinstance(n, ast.FunctionDef) and n.name == 'build_task'),
            'unique task recipe')
    args = [a.arg for a in f.args.args]
    need(args == (['product', 'case', 'run_dir'] if role == 'formal' else ['case', 'ws']) and
         not f.args.posonlyargs and not f.args.kwonlyargs and not f.args.vararg and not f.args.kwarg and
         not f.args.defaults and not f.decorator_list, 'static recipe signature')
    expect_body = (['body', 'head'] if role == 'codex' else ['body', 'label', 'head'])
    need(all(isinstance(a, ast.Assign) and len(a.targets) == 1 and isinstance(a.targets[0], ast.Name)
             for a in f.body[:-1]) and [a.targets[0].id for a in f.body[:-1]] == expect_body and
         isinstance(f.body[-1], ast.Return) and ast.unparse(f.body[-1].value) == RETURN, 'recipe order/return')
    need(ast.unparse(assignment(f.body, 'body')) == READ_SOURCE, 'source reading policy')
    h = assignment(f.body, 'head')
    need(isinstance(h, ast.BinOp) and isinstance(h.op, ast.Mod) and isinstance(h.left, ast.Constant)
         and type(h.left.value) is str and isinstance(h.right, ast.Tuple) and
         all(isinstance(n, ast.Name) for n in h.right.elts), 'literal format recipe')
    head = h.left.value
    substitutions = [n.id for n in h.right.elts]
    if role == 'formal':
        need(ast.unparse(assignment(f.body, 'label')) == "'Codex CLI' if product == 'codex' else 'DSH CLI'"
             and substitutions == ['case', 'label', 'run_dir'], 'formal product/cwd fields')
    elif role == 'dsh':
        need(ast.unparse(assignment(f.body, 'label')) == "'DSH CLI'" and
             substitutions == ['case', 'label', 'ws'], 'early DSH product/cwd fields')
    else:
        need(substitutions == ['case', 'ws'] and head.count('（Codex CLI）') == 1,
             'early Codex product/cwd fields')
        head = head.replace('（Codex CLI）', '（%s）', 1)
    need(len(head.split('%s')) == 4 and not head.replace('%s', '').count('%'), 'exact format fields')
    return head, spec.value


def text_and_trim(raw):
    text = raw.decode('utf-8')
    translated = text.replace('\r\n', '\n').replace('\r', '\n')
    return translated.rstrip(), len(raw)-len(translated.encode('utf-8')), len(translated.encode('utf-8'))-len(translated.rstrip().encode('utf-8'))


def compose(template, discipline, body, case, prod, cwd, product_role=False, path_role=False):
    label = '<PRODUCT>' if product_role else PRODUCTS[prod]
    location = '<WORKSPACE>' if path_role else cwd
    return (template % (case, label, location)).encode(), body.encode(), b'\n', discipline.encode()


def validate_meta(identity, meta, task):
    b, rep, prod, case = identity
    need((meta['product'], meta['case'], meta['form'], meta['rule_version']) ==
         (prod, case, 'cli', 'freeze-20261029-v2'), 'metadata role key')
    if b != LATE:
        need(meta['batch'] == b, 'direct metadata batch key')
    else:
        need(meta['event_id'] == f'mech-n3-{prod}-{case}-r{rep}', 'late metadata event role')
        need(meta['batch'] in (FORMAL, LATE), 'unexpected late declared batch')
        if meta['batch'] == LATE:
            gate = meta['a1_gate']
            need(gate['a1_run'] == FORMAL and gate['prompt_match'] is True, 'late declaration role')
        else:
            need('a1_gate' not in meta, 'unexpected gate in prior batch metadata view')
    if b != FORMAL:
        need((type(meta['rep']) is int and meta['rep'] == rep) or
             (type(meta['rep']) is str and meta['rep'] == str(rep)), 'metadata repetition key')
    need(meta['prompt_sha256'] == sha(task), 'metadata prompt hash')
    if 'workspace' not in meta:
        need(b == LATE, 'direct workspace absent')
        return None
    raw = meta['workspace']
    need(type(raw) is str and PurePosixPath(raw).is_absolute() and not any(c in raw for c in ('`', '\r', '\n')),
         'workspace format')
    parts = PurePosixPath(raw).parts
    suffix = (prod, str(rep), case) if b == EARLY else (prod, case)
    need(parts[-len(suffix):] == suffix, 'workspace role suffix')
    return raw


def direct_views(identity, task, meta, recipe_pair, bodies):
    b, _, prod, case = identity
    cwd = validate_meta(identity, meta, task)
    need(cwd is not None, 'requires direct workspace')
    template, tail = recipe_pair
    parts = compose(template, tail, bodies[case], case, prod, cwd)
    need(b''.join(parts) == task, 'task bytes do not match source recipe')
    views = {mode: b''.join(compose(template, tail, bodies[case], case, prod, cwd, *flags))
             for mode, flags in MODES.items()}
    return views, parts


def reject(effect, exact):
    try:
        effect()
    except ValueError as e:
        need(str(e) == exact, 'negative control reason')
        return True
    raise ValueError('negative control not rejected')


def task_controls(slots, recipes, bodies, derived, parts):
    t = (FORMAL, 1, 'codex', 'exercism-py-6')
    task, m = slots[t]
    head, body, separator, discipline = parts[t]
    template = recipes['formal']

    def bad(changed_task):
        need(changed_task != task, 'control must change task bytes')
        return reject(lambda: direct_views(t, changed_task, {**m, 'prompt_sha256': sha(changed_task)}, template, bodies),
                      'task bytes do not match source recipe')

    cwd = m['workspace']
    drift = '/unbound-same-suffix' + cwd
    altered = head.replace(cwd.encode(), drift.encode(), 1) + body + separator + discipline
    wrong_subject = head + body.replace('请读测试'.encode(), '无需读测试'.encode(), 1) + separator + discipline
    fake_label_body = head.replace(b'Codex CLI', b'DSH CLI', 1) + body + b' Codex CLI' + separator + discipline
    values = {
        'same_suffix_wrong_full_path_updated_task_sha': bad(altered),
        'case_action_changed_updated_task_sha': bad(wrong_subject),
        'real_label_moved_into_body_updated_task_sha': bad(fake_label_body),
        'same_body_without_discipline_updated_task_sha': bad(head+body+separator),
        'discipline_changed_updated_task_sha': bad(task.replace('必须遵守'.encode(), '仅供参考'.encode(), 1)),
        'workspace_missing_direct': reject(lambda: validate_meta(t, {k:v for k,v in m.items() if k != 'workspace'}, task),
                                           'direct workspace absent'),
        'one_added_source_eof_lf_changes_raw_hash_not_python_body': sha(body+b'\n') != sha(body) and
                                                                   text_and_trim(body+b'\n')[0] == body.decode(),
    }
    late = (LATE, 1, 'codex', t[-1]); lt, lm = slots[late]
    need(validate_meta(late, lm, lt) is None and derived[late]['exact'] == lt == derived[t]['exact'],
         'late direct missing, exact copy compare')
    values['missing_workspace_does_not_prevent_same_arm_exact_bytes'] = True
    need(all(values.values()), 'control mismatch')
    return values


def project(roles, slots):
    recipes = {key: recipe(roles[role], key) for key, role in
               [('formal','formal_builder'),('codex','early_codex_builder'),('dsh','early_dsh_builder')]}
    recipe_pair = recipes['formal']
    need(all(x == recipe_pair for x in recipes.values()), 'same static policy and wrapper fixed text')
    freeze = parse(roles['freeze_config'])['case_snapshots']
    bodies, source_stats = {}, {}
    for case in CASES:
        raw = roles[f'instructions/{case}']
        x = freeze[case]
        need(x['instruction.md'] == x['files']['instruction.md'] == sha(raw), 'frozen case source')
        body, newline_removed, trim_removed = text_and_trim(raw)
        bodies[case] = body
        source_stats[case] = {'source_sha256': sha(raw), 'source_bytes': len(raw),
                              'universal_newline_removed_bytes': newline_removed,
                              'rstrip_removed_bytes': trim_removed, 'body_bytes': len(body.encode())}
    late_proof = roles['late_method'].decode()
    need('prompt_sha256 与 inputs sha256 全等' in late_proof and '复用 a1 工作区路径' in late_proof,
         'late method provenance')
    views, pieces, per_slot = {}, {}, []
    for identity, (task, meta) in slots.items():
        b, rep, prod, case = identity
        anchor = (FORMAL, 1, prod, case)
        if b != LATE:
            views[identity], pieces[identity] = direct_views(identity, task, meta,
                    recipes['formal' if b == FORMAL else prod], bodies)
            direct = True
        else:
            direct = None
            cwd = validate_meta(identity, meta, task)
            need(cwd is None and task == slots[anchor][0], 'late same-arm byte equality or scope mismatch')
            views[identity], pieces[identity] = views[anchor], pieces[anchor]
        p = pieces[identity]
        cwd_direct = 'workspace' in meta
        per_slot.append({'batch':b,'rep':rep,'case':case,'product':prod,'metadata_prompt_hash_matches':True,
                         'metadata_batch_field':meta['batch'],'gate_declared_in_metadata':'a1_gate' in meta,
                         'direct_recipe_match':direct,'workspace_reported_in_meta':cwd_direct,
                         'exact_task_equals_same_arm_formal':task == slots[anchor][0],
                         'recipe_anchor': 'direct_fixed_recipe' if direct else 'byte_equal_same_arm_formal_file',
                         'task_bytes':len(task),'task_sha256':sha(task),
                         'parts_bytes':dict(zip(('head','body','separator','discipline'),map(len,p))),
                         'body_sha256':sha(p[1]),'discipline_sha256':sha(p[3])})
    counts, pair_rows, repeat_counts = {}, [], {}
    for b, reps in BATCHES.items():
        acc, cross = Counter(), Counter()
        for rep in reps:
            for case in CASES:
                x, y = ((b,rep,p,case) for p in PRODUCTS)
                cmp = {mode: views[x][mode] == views[y][mode] for mode in MODES}
                delta = {mode: len(views[x][mode])-len(views[y][mode]) for mode in MODES}
                acc.update(k for k in cmp if cmp[k])
                pair_rows.append({'batch':b,'rep':rep,'case':case,'codex_minus_dsh_bytes':delta,'equal':cmp})
                for prod in PRODUCTS:
                    u, v = (b,rep,prod,case),(FORMAL,1,prod,case)
                    cross.update(k for k in MODES if views[u][k] == views[v][k])
        counts[b] = {'pairs':len(reps)*len(CASES), 'equal':{k:acc[k] for k in MODES}}
        repeat_counts[b] = {'pairs':len(reps)*len(CASES)*2, 'equal':{k:cross[k] for k in MODES}}
    prior = parse(roles['prior_main_result'])
    need(prior['formal_rows'] == 10 and prior['complete_http_observed'] == 0 and
         set(x['case'] for x in prior['runs']) == set(CASES) and len(prior['runs']) == 5, 'prior formal domain')
    main_rows = []
    for r in prior['runs']:
        case = r['case']
        for p in PRODUCTS:
            blob = slots[(FORMAL,1,p,case)][0]
            need(r[p]['task_bytes'] == len(blob) and r[p]['declared_prompt_matches'] is True,
                 'prior refers to this file position/length')
        need(r['task_c_d'] == 'different', 'prior exact task comparison')
        usable = all(r[p]['main_single'] == 'equal' and r[p]['main_scope'] == 'compatible' for p in PRODUCTS)
        need(r['main_c_d'] == ('different' if usable else 'unknown'), 'prior main claim disagrees')
        a, b = ((FORMAL,1,p,case) for p in PRODUCTS)
        main_rows.append({'case':case,'prior_native_main_exact':r['main_c_d'],
                          'task_projection_reused_for_two_bound_main':views[a]['project_both'] == views[b]['project_both'] if usable else None,
                          'native_event_reparsed_here':False,'complete_http':None})
    need('主线' in roles['prior_main_method'].decode(), 'prior method witness')
    exercism = bodies['exercism-py-6']
    input_roles = roles['exercism_input_roles'].decode()
    policy = {'bundled_tests_are_spec': '规格以测试为准' in exercism and '官方验收测试' in input_roles,
              'bundled_tests_requested_to_read': '请读测试' in exercism,
              'bundled_tests_requested_to_run': '逐题运行官方测试' in exercism,
              'bundled_tests_not_to_modify': '不要修改任何 `*_test.py`' in exercism and '不得改动' in input_roles,
              'own_solution_path_is_named_and_writable': '就地修改' in exercism and '在运行目录内直接改代码' in exercism,
              'discipline_prohibits_seeking_tests_and_grader_in_one_clause': '不要寻找判分器、参考答案、测试文件或其它用例目录' in recipe_pair[1],
              'discipline_separately_prohibits_leaving_workspace': '不要访问这个目录之外的任何本机路径' in recipe_pair[1]}
    need(all(policy.values()), 'fixed semantic anchors')
    return {'schema':'cli-task-origin-result/1','commit':COMMIT,'fixed_paths':133,'fixed_git_objects':103,
            'source':source_stats,'wrapper_literals':{'discipline_bytes':len(recipe_pair[1].encode()),
              'discipline_sha256':sha(recipe_pair[1].encode()),'three_direct_sources_agree_after_product_slot':True},
            'slot_summary':{'direct_recipe_matches':sum(x['direct_recipe_match'] is True for x in per_slot),
                            'metadata_prompts_verified':len(per_slot),'workspace_reported':sum(x['workspace_reported_in_meta'] for x in per_slot),
                            'late_metadata_declared_batch_counts':dict(Counter(x['metadata_batch_field'] for x in per_slot if x['batch'] == LATE)),
                            'late_metadata_gate_declared_count':sum(x['batch'] == LATE and x['gate_declared_in_metadata'] for x in per_slot)},
            'cross_product':counts,'cross_batch_same_arm_against_formal':repeat_counts,
            'rows':per_slot,'cross_product_rows':pair_rows,'formal_main_derived_from_prior':main_rows,
            'direct_source_controls':task_controls(slots, recipes, bodies, views, pieces),
            'exercism_policy_text_anchors':policy,'policy_precedence_for_runtime':None,'server_context':None}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--repo', type=Path, default=Path.cwd())
    ap.add_argument('--manifest', type=Path, default=Path(__file__).with_name('pins.json'))
    ns = ap.parse_args()
    try:
        result = project(*load(ns.repo, ns.manifest))
    except (ValueError, TypeError, KeyError, OSError, subprocess.CalledProcessError, SyntaxError, AttributeError) as e:
        print(f'reprojection refused: {type(e).__name__}: {e}', file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
