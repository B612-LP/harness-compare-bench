#!/usr/bin/env python3
"""Recount public claims and anonymous value constraints, never replay source requests."""
import argparse
import ast
from hashlib import sha256
from itertools import combinations, product
import json
from pathlib import Path
import re
import subprocess

EXPECTED = {
    'deep_contract', 'deep_evidence', 'deep_record', 'deep_result', 'deep_verifier',
    'main_report', 'reference_projection', 'small_evidence', 'teacher', 'triad_evidence', 'triad_readme',
}
LABELS = ('A1', 'A2', 'B1', 'B2')
CROSS = ((0, 2), (0, 3), (1, 2), (1, 3))
OFF = (CROSS[1], CROSS[2])


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(content):
    return sha256(content).hexdigest()


def fixed(repo, path):
    manifest = json.loads(path.read_bytes())
    commit, pins = manifest['commit'], manifest['inputs']
    need(bool(re.fullmatch('[0-9a-f]{40}', commit)) and set(pins) == EXPECTED, 'manifest scope')
    data = {}
    for key, pin in sorted(pins.items()):
        name = pin['path']
        p = Path(name)
        need(p.parts[0] in {'4-打分细则', '5-评测报告', '反馈'} and '..' not in p.parts, 'path scope')
        def git(*args):
            return subprocess.run(('git', '-C', str(repo), *args), check=True, stdout=subprocess.PIPE, timeout=10).stdout
        row = git('ls-tree', '--full-tree', '-z', commit, '--', name)
        need(row == ('100644 blob '+pin['oid']+'\t'+name+'\0').encode(), 'tree binding: '+key)
        raw = git('cat-file', 'blob', pin['oid'])
        need(len(raw) == pin['bytes'] and digest(raw) == pin['sha256'], 'blob binding: '+key)
        data[key] = raw
    need(len({p['path'] for p in pins.values()}) == len(EXPECTED), 'duplicate path')
    return data, len({p['oid'] for p in pins.values()})


def static_contract(raw):
    tree = ast.parse(raw)
    defs = {s.name:s for s in tree.body if isinstance(s, ast.FunctionDef)}
    constants = {}
    for s in tree.body:
        if isinstance(s, ast.Assign) and len(s.targets) == 1 and isinstance(s.targets[0], ast.Name):
            name = s.targets[0].id
            if name in {'SHAPES_EXPECT', 'LENS_EXPECT', 'ENCRYPTED_STABILITY_EXPECT', 'REQ1_DIFF_FIELDS_EXPECT'}:
                constants[name] = ast.literal_eval(s.value)
    def includes(name, expression):
        needle = ast.dump(ast.parse(expression, mode='eval').body, include_attributes=False)
        hit = [n for n in ast.walk(defs[name]) if ast.dump(n, include_attributes=False) == needle]
        need(len(hit) == 1, 'old condition changed: '+name)
    for expr in ('zip(r1, r2)', 'it1.get("encrypted_content") == it2.get("encrypted_content")',
                 'it1.get("summary") == it2.get("summary")', 'it.get("type") == "reasoning"'):
        if expr.startswith('it.get'):
            # The same predicate appears in the two side-specific comprehensions.
            needle = ast.dump(ast.parse(expr, mode='eval').body, include_attributes=False)
            need(sum(ast.dump(n, include_attributes=False) == needle for n in ast.walk(defs['reasoning_stability'])) == 2,
                 'old reasoning role check')
        else:
            includes('reasoning_stability', expr)
    for expr in ('reqs[k + 1]["input"][:lens[k]] == reqs[k]["input"]',
                 'd.get("store") is False', '"previous_response_id" not in d',
                 'd.get("include") == ["reasoning.encrypted_content"]', 'canon(a) == canon(b)'):
        includes('build', expr)
    return constants


def replay_coordinates(runs, declarations):
    born = {}
    by_req = {}
    rows = []
    for side, src in zip('AB', ('r1', 'r2')):
        lens, shapes = runs[src]['input_lens'], runs[src]['appended_shapes']
        need(len(lens) == 3 and len(shapes) == 2 and runs[src]['requests'] == 3, 'request denominator')
        old = []
        by_req[side, 1] = ()
        for idx, (length, new_shape) in enumerate(zip(lens[1:], shapes), 2):
            start = lens[idx-2]
            need(length - start == len(new_shape) and length > start, 'append bounds')
            inherited = len(old)
            for i, typ in enumerate(new_shape):
                if typ == 'reasoning':
                    ordinal = len(old) + 1
                    key = side+str(ordinal)
                    born[key] = (idx, start + i, tuple(new_shape))
                    old.append(key)
            by_req[side, idx] = tuple(old)
            for j, key in enumerate(old, 1):
                _, pos, _ = born[key]
                rows.append([side, idx, j, pos, j > inherited])
    need(tuple(born) == LABELS, 'reasoning coordinate domain')
    counts = []
    for i, key in enumerate(('req2', 'req3'), 2):
        pairs = list(zip(by_req['A', i], by_req['B', i]))
        expected = declarations[key]
        need(len(pairs) == len(by_req['A', i]) == len(by_req['B', i]) == len(expected), 'published ordinal count')
        for j, ((a,b), observation) in enumerate(zip(pairs, expected), 1):
            need(observation == {'reasoning_index':j,'encrypted_equal':False,'summary_equal':True}, 'published comparison shape')
            counts.append([i,a,b])
    inequalities = {tuple(sorted((LABELS.index(a), LABELS.index(b)))) for _, a, b in counts}
    need(len(counts) == 3 and inequalities == {CROSS[0],CROSS[-1]}, 'deduplicated relation')
    output = {'occurrences': rows, 'observations': counts,
              'distinct_inequalities': [[LABELS[x] for x in ij] for ij in sorted(inequalities)],
              'carried_occurrences': sum(not x[4] for x in rows),
              'first_appearances': [[v, i, j, list(shape)] for v,(i,j,shape) in born.items()]}
    return born, inequalities, output


def partitions(n):
    def rec(t):
        if len(t) == n:
            yield t
        else:
            for v in range(max(t, default=-1)+2):
                yield from rec(t+(v,))
    return rec(())


def maximum(edges, monotone=False):
    for n in (2, 1, 0):
        for selected in combinations(sorted(edges), n):
            if len({a for a, _ in selected}) < n or len({b for _, b in selected}) < n:
                continue
            if not monotone or all(x[1] < y[1] for x,y in zip(selected, selected[1:])):
                return n
    raise ValueError('empty matching disappeared')


def metrics(p, same_block):
    e = {uv for uv in CROSS if p[uv[0]] == p[uv[1]]}
    e_shape = e & same_block
    return {'distinct':len(set(p)), 'shared':len(set(p[:2])&set(p[2:])), 'equal_edges':len(e),
            'matching':maximum(e), 'matching_order':maximum(e, True),
            'matching_shape':maximum(e_shape), 'matching_both':maximum(e_shape, True)}


def matching(p, constraints):
    return all((p[i] == p[j]) == wanted for (i, j), wanted in constraints)


def domains(rows, matrix, template):
    good = [p for p in rows if matching(p, matrix)]
    return {k:sorted({template[p][k] for p in good}) for k in next(iter(template.values()))}, len(good)


def proof(rows, template):
    possibilities = []
    certificates = {}
    for states in product(('=', '!', '?'), repeat=2):
        rules = [(k, v == '=') for k,v in zip(OFF, states) if v != '?']
        d, count = domains(rows, rules, template)
        common = d['shared']
        need(bool(common), 'unexpected off-diagonal conflict')
        S = ('none' if common == [0] else 'some' if common[0] > 0 else 'unknown')
        exact = common[0] if len(common) == 1 else None
        possibilities.append({'states': ''.join(states), 'worlds': count, 'domains':d, 'shared_presence':S,'shared_exact':exact})
        n = len(rules)
        for name, holds in (('positive', S == 'some'), ('negative', S == 'none'), ('exact', exact is not None)):
            if holds and (name not in certificates or n < certificates[name][0]):
                certificates[name] = [n, [''.join(states)]]
            elif holds and n == certificates[name][0]:
                certificates[name][1].append(''.join(states))
    return possibilities, certificates


def validate_other(data):
    small = json.loads(data['small_evidence'])
    task = small['cross_harness_task_surface']
    need(task['task_text_byte_equal_across_harnesses'] is True and
         task['codex_task_msg_bytes'] == task['dsh_task_user_msg_bytes'] == 214, 'small task surface')
    triad = json.loads(data['triad_evidence'])
    need(len(triad['runs']) == 1, 'triad run count')
    r = triad['runs'][0]
    need(r['request_native_turn_scope_matches'] is True and len(r['requests']) == 3 and len(r['links']) == 2,
         'triad endpoint denominator')
    slots = [s for req in r['requests'] for s in req['reasoning_slots']]
    need([s['position'] for s in slots] == [5,5,8] and
         [s['reported_equal_to_prior_slot'] for s in slots] == [None,True,None] and
         all(s['item_id_state'] == 'absent' and s['field_state'] == 'present_string' and s['utf8_bytes'] == 38
             for s in slots), 'triad position-only')
    for i,e in enumerate(r['links'],1):
        need(e['wire_ordinal']==i and e['next_request_ordinal']==i+1 and e['history_reasoning_position'] in (5,8)
             and e['ordered_wire_native_typed_item_ids_match'] is True and e['unique_adjacent_call_result_link_matches'] is True
             and e['reported_equalities'] == {'wire_native':True,'wire_history':True,'native_history':True},'triad edge')
    ref = json.loads(data['reference_projection'])
    scenarios = ref['same_bytes']
    need(len(scenarios) == 4 and all(q['downstream_adjudicable'] is False and q['latent_hypotheses_distinct'] is True and
                                   q['three_observed_bodies_byte_identical'] is True for q in scenarios), 'state examples separated')
    for key, needles in {
        'deep_contract':('同位 reasoning', '不认证加密语义'),
        'deep_record':('两侧 summary 均为空列表', 'r1 [4,7] vs r2 [4,10]'),
        'main_report':('不依赖服务端存储','逐请求生成物'),
        'teacher':('观测', '干预'),
        'triad_readme':('38 个 UTF', '不是 W002 的新增接续'),
    }.items():
        text = data[key].decode('utf-8')
        need(all(x in text for x in needles), 'text scope: '+key)
    return {'other_task_bytes':214, 'triad_38b_slots':len(slots), 'triad_first':2,'triad_carried':1,
            'separate_state_counterexample_rows':len(scenarios)}


def observational_worlds():
    # Pure anonymous witness. No cryptography or resolver is being exercised.
    requests = [[], [11], [11,12], [], [21], [21,22]]
    looked_up = {1:(11,12), 2:(21,22)}
    def regenerate(block, ordinal):
        return 10*block+ordinal
    a, b = [], []
    for run in (1,2):
        for n in (0,1,2):
            a.append(list(looked_up[run][:n]))
            b.append([regenerate(run,i) for i in range(1,n+1)])
    said = (False, False)
    need(a == b == requests and tuple(a[2][i] == a[-1][i] for i in range(2)) == said, 'world observation')
    serial_a = json.dumps(a, separators=(',', ':')).encode()
    serial_b = json.dumps(b, separators=(',', ':')).encode()
    near = {'missing_versus_null_equal_old_get':{}.get('v') == {'v':None}.get('v'),
            'different_encodings_equal_decoded_string':json.loads(r'"\u0061"') == json.loads('"a"'),
            'different_encodings_are_different_bytes':br'"\u0061"' != b'"a"',
            'empty_summary_no_distinction':[] == []}
    return {'anonymous_capture_bytes_equal':serial_a == serial_b,
            'same_two_ordinal_inequalities':not any(said),
            'lookup_and_deterministic_reconstruction_distinct_sources':True,
            'actual_source_adjudicable':False, 'server_storage_adjudicable':False,
            'scope': 'synthetic only', 'near_examples':near}


def run(repo, pins):
    data, unique = fixed(repo, pins)
    ev = json.loads(data['deep_evidence']); old = json.loads(data['deep_result'])
    need(old['evidence_sha256'] == digest(data['deep_evidence']) and
         ev['frozen_readme_sha256'] == digest(data['deep_contract']), 'published pair binding')
    for key in ('schema','baseline','req1_cross_run','encrypted_replay_stability','verdict','limits'):
        need(old[key] == ev[key], 'published result field: '+key)
    constants = static_contract(data['deep_verifier'])
    need(ev['task_surface']['task_text_bytes'] == 60 and ev['req1_cross_run']['diff_leaves'] == 11 and
         ev['req1_cross_run']['diff_fields'] == constants['REQ1_DIFF_FIELDS_EXPECT'] and
         ev['encrypted_replay_stability'] == constants['ENCRYPTED_STABILITY_EXPECT'], 'old fixed evidence')
    runs = ev['runs']
    for name in ('r1','r2'):
        for key, expect in [('input_lens','LENS_EXPECT'),('appended_shapes','SHAPES_EXPECT')]:
            need(runs[name][key] == constants[expect][name], 'static shape: '+name)
    born, neq, scopes = replay_coordinates(runs, ev['encrypted_replay_stability'])
    all_partitions = list(partitions(4))
    worlds = [p for p in all_partitions if matching(p, [(ij,False) for ij in neq])]
    same_block = {(a,b) for a,b in CROSS if born[LABELS[a]][2] == born[LABELS[b]][2]}
    need(len(all_partitions) == 15 and len(set(worlds)) == len(worlds), 'partition generator')
    values = {p:metrics(p,same_block) for p in worlds}
    d,_ = domains(worlds, [], values)
    states, cert = proof(worlds, values)
    _, bad1 = domains(worlds, [(CROSS[0],True)], values)
    _, bad2 = domains(worlds, [(OFF[0],True),(OFF[0],False)], values)
    need(bad1 == bad2 == 0 and d['shared'][0] == 0 and d['shared'][-1] == 2, 'model or conflict handling')
    return {'schema':'opaque-replay-public-constraints-v1','fixed_paths':len(data),'unique_blobs':unique,
            'legacy':{'deep_task_bytes':60,'first_normalization_leaf_diffs':11,'request_count':6,
                      'selected_profile':{'store':False,'previous_response_id_present':False,'encrypted_include':True},
                      'first_old_byte_equal_compares_canonical':True,'value_test_is_parsed_lookup':True,
                      'original_string_type_attested_by_legacy_comparator':False,'summary_both_empty_declared':True,
                      'private_values_rechecked':False},
            'scope':scopes,'other_samples':validate_other(data),'valid_partitions':len(worlds),
            'same_shape_edges':[[LABELS[a],LABELS[b]] for a,b in sorted(same_block)],'bounds':d,
            'partition_table':[{'labels':list(p), **values[p]} for p in worlds],
            'partial_offdiagonals':states,'certificates':cert,'inconsistent':{'flipped_legacy_diagonal':bad1,'opposite_same_edge':bad2},
            'two_worlds':observational_worlds()}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=Path, required=True)
    p.add_argument('--pins', type=Path, default=Path(__file__).with_name('pins-v2.json'))
    args = p.parse_args()
    print(json.dumps(run(args.root, args.pins), indent=2, ensure_ascii=False, sort_keys=True))


if __name__ == '__main__':
    main()
