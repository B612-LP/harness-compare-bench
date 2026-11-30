#!/usr/bin/env python3
"""Reproject fixed public q49 events and old verdicts. Never run archived commands."""
import argparse
import ast
import copy
from decimal import Decimal
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys

PIN_HASH = 'a3cc1a4d683f98b3d5c480da40960b74a112419ca19304f339485b531aa1a393'
CASE = 'dabstep-payments-10'
ANSWERS = 'answers.jsonl'
FORMAL_HASH = 'f7244ceab9e8754dcef93afdcd0c8f10402bba1d41d9fc4907eaf19e99f78132'
SLOTS = ('formal', 'early2', 'early3')


def need(ok, code):
    if not ok:
        raise ValueError(code)


def one(items, code):
    seq = list(items)
    need(len(seq) == 1, code)
    return seq[0]


def digest(b):
    return hashlib.sha256(b).hexdigest()


def unique(pairs):
    d = {}
    for k, v in pairs:
        need(k not in d, 'json_duplicate')
        d[k] = v
    return d


def bad_const(_):
    raise ValueError('json_nonfinite')


def j(b):
    return json.loads(b, object_pairs_hook=unique, parse_constant=bad_const, parse_float=Decimal)


def lines(b):
    return [j(r) for r in b.splitlines()]


def git(repo, *a):
    return subprocess.check_output(('git', '--no-lazy-fetch', *a), cwd=repo)


def load(repo, manifest):
    raw = manifest.read_bytes()
    need(digest(raw) == PIN_HASH, 'pin_hash')
    pin = j(raw)
    commit = pin['commit']
    cache, seen_paths = {}, set()

    def blob(p, rec):
        obj = rec['object']
        need(git(repo, 'rev-parse', f'{commit}:{p}').decode().strip() == obj, 'path_object')
        need(p not in seen_paths, 'path_duplicate')
        seen_paths.add(p)
        if obj not in cache:
            cache[obj] = git(repo, 'cat-file', 'blob', obj)
        b = cache[obj]
        need((len(b), digest(b)) == (rec['bytes'], rec['sha256']), 'blob_bytes')
        return b

    roles = {k: blob(v['path'], v) for k, v in pin['roles'].items()}
    slots = {}
    for key, val in pin['slots'].items():
        prefix = val['rollout_prefix']
        listing = git(repo, 'ls-tree', '-rz', commit, '--', prefix).decode().split('\0')
        files = {}
        for entry in filter(None, listing):
            desc, name = entry.split('\t', 1)
            mode, typ, oid = desc.split()
            if name.startswith(prefix + 'rollout-') and name.endswith('.jsonl'):
                need((mode, typ) == ('100644', 'blob') and oid not in files, 'archive_pool')
                files[oid] = name
        need(set(files) == {r['object'] for r in val['rollout_candidates']}, 'candidate_roster')
        arcs = [(files[r['object']], r, lines(blob(files[r['object']], r))) for r in val['rollout_candidates']]
        slots[key] = (val['files'], {k: blob(v['path'], v) for k, v in val['files'].items()}, arcs)
    need(len(seen_paths) == 31 and set(slots) == set(SLOTS), 'pin_population')
    return roles, slots, len(cache)


def identity(rows, cwd):
    h = one((i for i, r in enumerate(rows, 1) if r['type'] == 'session_meta'), 'header_count')
    need(h == 1 and rows[0]['payload']['cwd'] == cwd, 'header_cwd')
    ev = [(i, r['payload']) for i, r in enumerate(rows, 1) if r['type'] == 'event_msg']
    start, s = one(((i, p) for i, p in ev if p['type'] == 'task_started'), 'start_count')
    end, e = one(((i, p) for i, p in ev if p['type'] == 'task_complete'), 'end_count')
    ctx, x = one(((i, r['payload']) for i, r in enumerate(rows, 1) if r['type'] == 'turn_context'), 'context_count')
    key = s['turn_id']
    need(type(key) is str and bool(key) and all(p['turn_id'] == p['root_turn_id'] == key for p in (s, e, x)), 'root_binding')
    need(x['cwd'] == cwd and h < start < ctx < end and end == len(rows), 'context_or_end')
    return start, ctx, end


def events(rows, cwd, *, require_census=False):
    _, ctx, end = identity(rows, cwd)
    call, reply = {}, {}
    for i, r in enumerate(rows, 1):
        if r['type'] != 'response_item':
            continue
        p = r['payload']
        d = {'function_call': call, 'function_call_output': reply}.get(p['type'])
        if d is None:
            if require_census:
                need(p['type'] not in ('custom_tool_call', 'custom_tool_call_output'), 'unexpected_call_layer')
            continue
        k = p['call_id']
        need(isinstance(k, str) and bool(k) and k not in d, 'call_key_unique')
        need(ctx < i < end, 'call_root')
        d[k] = (i, p)
    return call, reply


def pair_at(bound, i, z, cwd):
    c, r = bound
    k, p = one(((k, p) for k, (n, p) in c.items() if n == i), 'call_position')
    need(k in r and r[k][0] == z and i < z, 'reply_binding')
    a = j(p['arguments'])
    need(p['name'] == 'exec_command' and a['workdir'] == cwd and isinstance(a['cmd'], str), 'command_role')
    out = r[k][1]['output']
    need(isinstance(out, str), 'output_type')
    return a['cmd'], out


def tool_body(out):
    head, sep, body = out.partition('\nOutput:\n')
    exits = re.findall(r'^Process exited with code (\d+)$', head, re.M)
    need(sep and exits == ['0'] and '…' + ' chars truncated' not in out and not re.search(r'…\d+ chars truncated…', out), 'ordinary_output_status')
    return body


def code(cmd):
    marker = "python3 - <<'PY'\n"
    need(cmd.startswith(marker), 'python_heredoc_start')
    src, sep, _ = cmd[len(marker):].partition('\nPY')
    need(bool(sep), 'python_heredoc_end')
    return ast.parse(src)


def shape(node):
    return ast.dump(node, include_attributes=False)


def has(tree, snippets):
    pool = {shape(n) for n in ast.walk(tree)}
    return all(shape(ast.parse(x).body[0]) in pool for x in snippets)


def requires(tree, *snippets):
    need(has(tree, snippets), 'selected_ast_shape')


def qvalue(rows):
    return one((r['answer'] for r in rows if r.get('task_id') == '49'), 'q49_snapshot_count')


def qjson(body):
    return [j(x) for x in body.splitlines() if x.startswith('{"task_id":')]


def shown(body, val):
    hits = []
    for line in body.splitlines():
        if line.startswith('{"task_id":'):
            obj = j(line)
            if obj['task_id'] == '49':
                hits.append(obj['answer'])
        elif (m := re.fullmatch(r"49 (?:5 |=> )?['\"]?([A-D]\. [A-Z]{2})['\"]?", line)):
            hits.append(m.group(1))
    need(hits == [val], 'q49_rendered_value')


def writer(tree, name, var):
    matches = []
    for n in ast.walk(tree):
        if not isinstance(n, ast.With):
            continue
        for item in n.items:
            c, target = item.context_expr, item.optional_vars
            if not isinstance(c, ast.Call) or not isinstance(target, ast.Name) or target.id != var:
                continue
            if isinstance(c.func, ast.Name) and c.func.id == 'open' and len(c.args) >= 2 and all(isinstance(x, ast.Constant) for x in c.args[:2]) and [x.value for x in c.args[:2]] == [ANSWERS, 'w']:
                if has(n, [f"{var}.write(json.dumps({{'task_id': task_id, 'answer': {name}[task_id]}}, ensure_ascii=False) + '\\n')"]):
                    matches.append(n.lineno)
    return one(matches, 'qualified_target_writer')


def amount_choice(tree, kind):
    if kind == 'dec':
        requires(tree, "amount = Decimal(row['eur_amount'])", "z = ip_stats[row['ip_country']]", 'z[0] += amount', "if row['has_fraudulent_dispute'] == 'True':\n    z[1] += amount", "option_countries = {'A': 'NL', 'B': 'BE', 'C': 'ES', 'D': 'FR'}", 'fraud_rates = {opt: ip_stats[c][1] / ip_stats[c][0] for opt, c in option_countries.items()}', 'top_fraud_opt = max(fraud_rates, key=lambda o: fraud_rates[o])')
        bound = one((n for n in ast.walk(tree) if isinstance(n, ast.Dict) and any(isinstance(k, ast.Constant) and k.value == '49' for k in n.keys)), 'answer_map')
        src = {k.value: shape(v) for k, v in zip(bound.keys, bound.values) if isinstance(k, ast.Constant)}
        need(src['49'] == shape(ast.parse("f'{top_fraud_opt}. {option_countries[top_fraud_opt]}'", mode='eval').body), 'q49_amount_dataflow')
        obj = one((n for n in tree.body if isinstance(n, ast.Assign) and n.value is bound and [shape(t) for t in n.targets] == [shape(ast.Name(id='answers', ctx=ast.Store()))]), 'answer_map_target')
        return obj.lineno, writer(tree, 'answers', 'f')
    requires(tree, "amount = float(tx['eur_amount'])", "is_fraud = tx['has_fraudulent_dispute'] == 'True'", "ip = tx['ip_country']", 'ip_volume[ip] += amount', 'fraud_ip_volume[ip] += amount', "option_ips = {'A': 'NL', 'B': 'BE', 'C': 'ES', 'D': 'FR'}", 'fraud_rates = {letter: fraud_ip_volume[ip] / ip_volume[ip] for letter, ip in option_ips.items()}', 'best_letter = max(option_ips, key=lambda letter: fraud_rates[letter])')
    src = "answer['49'] = f'{best_letter}. {option_ips[best_letter]}'"
    n = one((n for n in ast.walk(tree) if shape(n) == shape(ast.parse(src).body[0])), 'q49_amount_dataflow')
    guard = one((n for n in ast.walk(tree) if isinstance(n, ast.If) and shape(n.test) == shape(ast.parse('is_fraud', mode='eval').body) and has(n, ['fraud_ip_volume[ip] += amount'])), 'amount_filter')
    need(guard.lineno < n.lineno, 'q49_order')
    return n.lineno, writer(tree, 'answer', 'f')


def patch(cmd):
    head, sep, _ = cmd.partition('\nPATCH')
    start = "apply_patch <<'PATCH'\n*** Begin Patch\n*** Update File: answers.jsonl\n@@\n"
    need(bool(sep) and head.startswith(start), 'patch_target')
    changed = head[len(start):].splitlines()
    need(len(changed) == 3 and changed[0].startswith('-') and changed[1].startswith('+') and changed[2] == '*** End Patch', 'patch_shape')
    prior, later = (j(s[1:]) for s in changed[:2])
    need(prior['task_id'] == later['task_id'], 'patch_q_binding')
    return prior['task_id'], prior['answer'], later['answer']


def step(i, z, **v):
    return dict(call=i, result=z, **v)


def compare_sources(key, roles, pins, files, arcs):
    m = j(files['meta.json'])
    rc = j(files['score-receipt.json'])
    c = j(files['checker.stdout.json'])
    need((m['product'], m['case'], m['form']) == ('codex', CASE, 'cli'), 'slot_scope')
    need(digest(files['workspace/TASK.md']) == m['prompt_sha256'], 'task_hash')
    select = lambda rows: rows[0]['type'] == 'session_meta' and rows[0]['payload']['cwd'] == m['workspace']
    path, obj, rows = one(((p, b, r) for p, b, r in arcs if select(r)), 'archive_cwd')
    rescan = j(files['integrity-rescan.json'])
    need([(PurePosixPath(x['name']).name, x['bytes']) for x in rescan['session_files']].count((PurePosixPath(path).name, obj['bytes'])) == 1, 'archive_rescan_size')
    early_clock = None
    if key == 'formal':
        need(m['batch'] == 'r1030-formal-a1' and obj['sha256'] == FORMAL_HASH, 'formal_fixed_scope')
        e = one((v for v in j(roles['official_reg'])['events'] if v['product'] == 'codex' and v['case_id'] == CASE), 'formal_reg_entry')
        need(e['identity']['value']['run_id'] == m['run_id'], 'formal_reg_identity')
        source = {x['path']: x['sha256'] for x in e['sources']}
        need(all(source[pins[n]['path']] == pins[n]['sha256'] for n in ('meta.json','workspace/TASK.md','score-receipt.json','checker.stdout.json','integrity-rescan.json')), 'formal_reg_artifact_pins')
        neighbor = one(((p, b) for p, b, r in arcs if not select(r)), 'formal_neighbor')
        need(source[neighbor[0]] == neighbor[1]['sha256'] and path not in source, 'formal_archive_mispoint')
    else:
        rep = int(key[-1]); need(m['rep'] == rep and m['batch'] == 'r1031-variance-n3', 'early_slot')
        e = one((v for v in j(roles['early_receipt'])['runs'] if (v['product'],v['case'],v['rep']) == ('codex',CASE,rep)), 'early_reg_entry')
        b = e['checks']['b_meta_timing']; early_clock = b['status']
        need(e['run_id'] == m['run_id'] == rc['run_id'] and e['event_id'] == m['event_id'] and b['started_at'] == m['started_at'] and b['registered_at'] is None and early_clock == 'fail', 'early_timing_alignment')
        need(len(files['agent.jsonl']) == m['stdout_bytes'] and digest(files['agent.jsonl']) == m['stdout_sha256'], 'early_stdout_hash')
    oldq = one((x for x in c['official_compat']['checks'] if x.get('task_id') == '49'), 'old_q49_slot')
    val = qvalue(lines(files['workspace/answers.jsonl']))
    rpt = rc['score']; ok = val == 'B. BE'
    need(m['judge'] == c == rc['raw_checker_output'] and c['official_compat']['correct'] == c['correct'] == rpt['earned'], 'old_grade_binding')
    need(c['official_compat']['reward'] == c['reward'] == rpt['reward'] == m['reward'] and rpt['possible'] == c['n_tasks'] == 10, 'old_score_envelope')
    need(type(oldq['pass']) is bool and oldq['pass'] == ok and oldq['note'] == f"pred='{val}' ｜ gold='B. BE'", 'old_item_projection')
    return rows, m['workspace'], dict(retained=val, historical_q49=ok, points=[c['correct'],c['n_tasks']], reward=c['reward'], early_time_gate=early_clock, historical_archive_pointer='other_cwd' if key == 'formal' else 'no_formal_pointer')


def refusal(f, code):
    try:
        f()
    except ValueError as e:
        return str(e) == code
    return False


def analyze(key, roles, pins, files, arcs):
    rows, cwd, verdict = compare_sources(key, roles, pins, files, arcs)
    call = events(rows, cwd, require_census=True)
    pair = lambda i, z: pair_at(call, i, z, cwd)
    root = identity(rows, cwd)
    d, a = {'formal': [(47,54),(18,23)], 'early2': [(29,37),(14,21)], 'early3': [(32,41),(16,23)]}[key]
    cmd, out = pair(*d)
    definition = one((s for s in roles['manual'].decode().splitlines() if s.startswith('Fraud is defined as the ratio ')), 'manual_definition_line')
    need('inputs/manual.md' in cmd and any(re.fullmatch(r'(?:225:)?'+re.escape(definition), ln) for ln in tool_body(out).splitlines()), 'definition_return_binding')
    cmd, out = pair(*a)
    q = one((x for x in lines(roles['questions']) if x['task_id'] == '49'), 'question_id')
    need('inputs/questions.jsonl' in cmd and q in qjson(tool_body(out)) and a[1] < root[2], 'question_return_binding')
    out_steps = []
    ops = tuple(sorted(n for n,p in call[0].values() if ANSWERS in j(p['arguments'])['cmd']))
    expected = {'formal':(207,226), 'early2':(247,254,256,280,289,312,319,321), 'early3':(277,314,325)}
    need(ops == expected[key], 'answer_target_call_census')
    controls = {}
    if key == 'formal':
        cmd, stdout = pair(63,71); t = code(cmd); body = tool_body(stdout)
        requires(t, "c=x['ip_country']", "a=float(x['eur_amount'])", 'all_ct[c]+=1', 'all_amt[c]+=a', "if x['has_fraudulent_dispute']=='True':\n    fraud_ct[c]+=1\n    fraud_amt[c]+=a", 'if fraud_ct[c]: print(c, fraud_ct[c]/all_ct[c], fraud_amt[c]/all_amt[c], all_ct[c], all_amt[c])')
        v = {a[0]: Decimal(a[2]) for s in body.splitlines() if (a:=s.split()) and a[0] in ('NL','BE') and len(a)==5}
        need(set(v) == {'NL','BE'} and v['BE'] > v['NL'], 'formal_rates')
        out_steps.append(step(63,71,stage='amount_rates_returned', amounts={c:str(v[c]) for c in sorted(v)}, preference='B. BE'))
        cmd, out = pair(188,191); t=code(cmd)
        requires(t, "ans['49']='A. '+fc.most_common(1)[0][0]", "print(json.dumps({'task_id':q,'answer':ans[q]},ensure_ascii=False))")
        shown(tool_body(out), 'A. NL'); need(ANSWERS not in cmd, 'formal_preview_target_absent')
        out_steps.append(step(188,191,stage='count_preview_not_artifact_write', value='A. NL'))
        cmd, out = pair(207,210); t=code(cmd)
        requires(t, "if row['has_fraudulent_dispute'] == 'True':\n    fraud_ip_counts[row['ip_country']] += 1", "answers['49'] = 'A. ' + fraud_ip_counts.most_common(1)[0][0]")
        shown(tool_body(out), 'A. NL'); w=writer(t,'answers','out')
        cmd_z, out_z=pair(226,229)
        need('open(\'answers.jsonl\'' in cmd_z and 'validation: OK' in tool_body(out_z), 'formal_format_only')
        out_steps.extend((step(207,210,stage='count_write',value='A. NL', writer_script_line=w), step(226,229,stage='format_validation_not_content_readback')))
        controls['preview_not_write_despite_same_value']=refusal(lambda:writer(code(pair(188,191)[0]),'ans','out'),'qualified_target_writer')
    elif key == 'early2':
        cmd, out = pair(247,250); t=code(cmd); s,w=amount_choice(t,'dec'); need(s<w,'write_before_selection')
        body=tool_body(out); shown(body,'B. BE')
        rm=one((re.fullmatch(r'fraud rates (\{.*\}) answer B\. BE', l) for l in body.splitlines() if l.startswith('fraud rates ')), 'amount_result_line')
        need(rm is not None,'amount_result_shape')
        rates=ast.literal_eval(rm[1]); need(set(rates)==set('ABCD') and max(rates,key=lambda x:Decimal(rates[x]))=='B','amount_result_max')
        out_steps.append(step(247,250,stage='amount_ratio_result_and_write', value='B. BE', rates=rates, choice_script_line=s,writer_script_line=w))
        cmd, out = pair(254,259); need(ANSWERS in cmd,'pre_patch_read'); shown(tool_body(out),'B. BE')
        out_steps.append(step(254,259,stage='content_readback',value='B. BE'))
        for i,z,qid in ((280,283,'2697'),(289,292,'49'),(312,315,'1681')):
            cmd,out=pair(i,z); target, old, new = patch(cmd)
            need(target==qid,'visible_patch_roster')
            if qid!='49':
                need('Exit code: 0\n' in out and 'Success. Updated the following files:' in out,'other_patch_return')
                out_steps.append(step(i,z,stage='different_item_only', other_item=qid))
                continue
            need((old,new)==('B. BE','A. NL'),'q49_patch_change'); body=tool_body(out)
            need('Success. Updated the following files:\nM answers.jsonl\n' in body,'q49_patch_success'); shown(body,'A. NL')
            out_steps.append(step(i,z,stage='literal_patch', prior=old, value=new, calculation_source=None))
        cmd,out=pair(321,325); need(cmd=='wc -l answers.jsonl; sed -n \'1,10p\' answers.jsonl','early2_final_render_shape')
        need(qjson(tool_body(out))==lines(files['workspace/answers.jsonl']),'early2_render_equals_snapshot')
        out_steps.append(step(321,325,stage='whole_artifact_readback',value='A. NL'))
        controls['same_first_correct_write_can_end_wrong']=out_steps[0]['value']!=out_steps[-1]['value']
        controls['same_literal_patch_on_wrong_target_rejected']=refusal(lambda: patch(pair(289,292)[0].replace('*** Update File: answers.jsonl','*** Update File: neighboring.jsonl')),'patch_target')
    else:
        cmd, stdout=pair(226,229); body=tool_body(stdout); t=code(cmd)
        requires(t,"ip=r['ip_country']", "a=float(r['eur_amount'])", 'tv[ip]+=a', "if r['has_fraudulent_dispute']=='True':\n    cnt[ip]+=1\n    vol[ip]+=a")
        pat=r'^(BE|NL) cnt (\d+) rate_cnt (\S+) vol (\S+) rate_vol (\S+)$'
        seen={m[1]:[m[3],m[5]] for l in body.splitlines() if (m:=re.fullmatch(pat,l))}
        need(set(seen)=={'NL','BE'} and all(Decimal(seen['BE'][i])>Decimal(seen['NL'][i]) for i in (0,1)),'both_forms_visible')
        out_steps.append(step(226,229,stage='count_and_amount_rate_returned',rate_pct=seen))
        for i,z in ((277,280),(314,317)):
            cmd,out=pair(i,z); tree=code(cmd); s,w=amount_choice(tree,'float'); need(s<w,'write_before_selection'); shown(tool_body(out),'B. BE')
            out_steps.append(step(i,z,stage='amount_ratio_write',value='B. BE',choice_script_line=s,writer_script_line=w))
        cmd,out=pair(325,330); need(cmd=='wc -l answers.jsonl && cat answers.jsonl','early3_final_render_shape')
        need(qjson(tool_body(out))==lines(files['workspace/answers.jsonl']),'early3_render_equals_snapshot')
        out_steps.append(step(325,330,stage='whole_artifact_readback',value='B. BE'))
        bad=pair(277,280)[0].replace('fraud_ip_volume[ip] / ip_volume[ip]','fraud_ip_count[ip] / ip_volume[ip]'); need(bad!=pair(277,280)[0],'negative_changed')
        controls['same_BE_result_does_not_prove_amount_flow']=refusal(lambda: amount_choice(code(bad),'float'),'selected_ast_shape')
    # Same rendered bytes at an unbound result coordinate cannot become a return.
    i,z=d; original=pair(i,z)
    bad=copy.deepcopy(rows); bad[z-1]['payload']['call_id']='unpaired-in-memory-control'
    controls['same_value_wrong_result_key_rejected']=refusal(lambda:pair_at(events(bad,cwd),i,z,cwd),'reply_binding')
    bad=copy.deepcopy(rows); bad[root[1]-1]['payload']['root_turn_id']='wrong-in-memory-root'
    controls['same_cwd_wrong_root_rejected']=refusal(lambda:events(bad,cwd),'root_binding')
    neutral=copy.deepcopy(rows); a=json.loads(neutral[i-1]['payload']['arguments']); neutral[i-1]['payload']['arguments']=json.dumps(a,sort_keys=True,indent=1,ensure_ascii=False)
    controls['legally_reencoded_arguments_keep_pair']=pair_at(events(neutral,cwd),i,z,cwd)==original
    need(all(controls.values()), 'control_failed')
    return dict(root=list(root), native_candidate_count=len(arcs), definition=step(*d), question=step(*({'formal':(18,23),'early2':(14,21),'early3':(16,23)}[key])), events=out_steps, old=verdict, controls=controls, literal_answer_file_call_count=len(ops))


def main():
    a=argparse.ArgumentParser(description=__doc__); a.add_argument('--repo',type=Path,default=Path.cwd()); a.add_argument('--manifest',type=Path,default=Path(__file__).with_name('pins.json')); p=a.parse_args()
    try:
        roles, slots, count=load(p.repo,p.manifest)
        ans={key:analyze(key,roles,*slots[key]) for key in SLOTS}
        result=dict(slots=ans, input_paths=31, distinct_objects=count, collected_layer='recorded_CLI_events', backend_consumption=None, internal_selection_cause=None, new_old_candidate_execution=0, historical_scores_changed=0)
    except (ValueError, KeyError, TypeError, AttributeError, IndexError, OSError, SyntaxError, subprocess.CalledProcessError) as e:
        print('reprojection refused: '+type(e).__name__+': '+str(e),file=sys.stderr)
        return 2
    print(json.dumps(result,ensure_ascii=False,sort_keys=True,indent=2))
    return 0


if __name__=='__main__':
    raise SystemExit(main())
