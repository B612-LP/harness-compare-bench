#!/usr/bin/env python3
"""Rebuild fixed public projections and deliberately finite offline checks."""
import argparse
import ast
import hashlib
import itertools
import json
import re
import subprocess
import sys
from fractions import Fraction
from pathlib import Path

PIN = 'dd67e2268b9fdef2f225c834cb6bfc0f8a21179eff997a797851145aa8779070'
OLDER = tuple('r%d' % j for j in range(1, 7))
OBS = OLDER + ('A', 'B')


def need(ok, label):
    if not ok:
        raise ValueError(label)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def strict(pairs):
    out = {}
    for k, v in pairs:
        need(k not in out, 'duplicate JSON key')
        out[k] = v
    return out


def unsupported(x):
    raise ValueError('nonintegral or nonfinite JSON token: ' + x)


def loads(raw):
    return json.loads(raw.decode('utf-8'), object_pairs_hook=strict,
                      parse_float=unsupported, parse_constant=unsupported)


def uint(x):
    need(type(x) is int and x >= 0, 'unsigned operand')
    return x


def digest(x):
    need(type(x) is str and re.fullmatch('[0-9a-f]{64}', x) is not None, 'digest shape')
    return x


class Sources:
    def __init__(self, root, path):
        raw = path.read_bytes()
        need(sha(raw) == PIN, 'fixed manifest digest mismatch')
        manifest = loads(raw)
        self.rows = manifest['paths']
        commit = manifest['commit']
        need(manifest['schema'] == 'fixed-crossday-attribution-v1' and len(self.rows) == 10
             and re.fullmatch('[0-9a-f]{40}', commit) is not None, 'manifest shape')
        self.root = root
        self.blobs = {}
        for k, p in self.rows.items():
            path_name = p['path']
            actual = self.git('rev-parse', '--verify', commit + ':' + path_name).decode('ascii').strip()
            need(actual == p['blob'], 'public locator mismatch: ' + k)
            self.blobs[k] = self.git('cat-file', 'blob', actual)
            need(sha(self.blobs[k]) == p['sha256'], 'public content mismatch: ' + k)

    def git(self, *args):
        return subprocess.check_output(('git', '-C', str(self.root), *args), stderr=subprocess.DEVNULL, timeout=6)

    def text(self, name):
        return self.blobs[name].decode('utf-8')

    def json(self, name):
        return loads(self.blobs[name])


def sections(rows, seq, old):
    need(type(rows) is list and len(rows) == 3, 'three endpoint count')
    roles_given = (('system', 'user', 'user', 'user', 'user'), ('system', 'user'),
                   ('system', 'user', 'user', 'user', 'user', 'assistant', 'tool', 'tool'))
    if old:
        need([r['kind'] for r in rows] == ['loop', 'auxiliary', 'loop'], 'prior kinds')
    out = []
    for j, (r, expected_roles) in enumerate(zip(rows, roles_given)):
        n = uint(r['seq'])
        types = tuple(row[0] for row in r['roles'])
        widths = [uint(row[-1]) for row in r['roles']]
        cap = uint(r['max_tokens'])
        think = r['thinking_type']
        need(n == seq + j and types == expected_roles and len(types) == uint(r['n_messages']), 'exact endpoint order and role')
        need((cap, think) == ((4096, 'enabled') if j == 1 else (128000, 'disabled')), 'recorded cap and thinking profile')
        out.append({'seq': n, 'raw_bytes': uint(r['request_bytes'] if old else r['bytes']),
                    'digest': digest(r['request_sha256'] if old else r['sha256']),
                    'tools': uint(r['n_tools'] if old else r['tools_count']),
                    'system_bytes': widths[0], 'non_system_role_bytes': widths[1:],
                    'roles': list(types), 'cap': cap, 'thinking': think,
                    'tool_digest': None if old else digest(r['tools_digest']),
                    'other_digest': None if old else digest(r['params_other_digest'])})
    return out


def same(x, y, key):
    if x.get(key) is None or y.get(key) is None:
        return None
    return x[key] == y[key]


def classes(columns):
    groups = {}
    for name, d in zip(OBS, columns):
        groups.setdefault(d, []).append(name)
    return list(groups.values())


def anchors_only(ref, candidate, label, known=True):
    if not known or any(x is None for x in ref + candidate):
        return 'unknown'
    return 'same_projection' if label and ref == candidate else 'not_bound_as_this_projection'


def historical(s):
    first = s.json('first_evidence')
    early = s.json('early_evidence')
    late = s.json('late_evidence')
    result = s.json('late_result')
    labels = [first['schema'], late['schema'], result['schema']]
    need(labels == ['dsh-request-capture-evidence-v1', 'crossday-stability-evidence-v1', 'crossday-stability-result-v1'], 'historical schema')
    src_old = sections(first['capture']['requests'], 1, True)
    need(all(type(r['upstream_status']) is int and r['upstream_status'] == 200 for r in first['capture']['requests']), 'prior receipt status')
    rr = early['runs']
    actual_times = early['run_dates']
    need(set(rr) == set(OLDER) == set(actual_times), 'early fixed roster')
    need([actual_times[r] for r in OLDER] == ['2026-11-16'] * 5 + ['2026-11-17'], 'fixed calendar labels')
    need('仅' in s.text('late_execution') and '仅 ZAI key' in s.text('late_execution') and 'ZAI+DEEPSEEK 双 key' in s.text('late_execution'), 'credential narrative')
    need('捕获包装器不再导出该 key' in s.text('first_execution') and '唯一一次授权真实运行（成功，18:33）' in s.text('first_execution'), 'first reported off scope')
    need('第一次跨自然日' in s.text('report') and '### 4.70 请求侧跨日稳定性与凭据面归因' in s.text('report') and '漂移完全归因' in s.text('report'), 'historical report claims')
    need('00:40' in s.text('early_readme') and '17:49:22' in s.text('late_execution') and '17:46:54' in s.text('late_execution'), 'observed period order')
    old_all = [[digest(rr[k]['req%d_sha256' % j]) for j in (1, 2, 3)] for k in OLDER]
    prior_d = [r['digest'] for r in src_old]
    need(anchors_only(prior_d, old_all[0], True) == 'same_projection', 'prior r1 projection alias')
    need(late['meta']['prior_req1_sha256'] == prior_d[0] and late['meta']['workspace_files'] == {k: row['sha256'] for k, row in first['workspace'].items()}, 'fixed declared workspace and prior')
    src_a = sections(late['runs']['runA']['requests'], 1, False)
    src_b = sections(late['runs']['runB']['requests'], 4, False)
    need(late['runs']['runA']['env_deepseek_key'] is True and late['runs']['runB']['env_deepseek_key'] is False, 'typed settings')
    all_d = old_all + [[row['digest'] for row in x] for x in (src_a, src_b)]
    old_late_untested = {k: None for k in OLDER[1:]}
    r6_match = re.search(r'req1 (\d+)B→\d+B；req2 (\d+)B→\d+B；req3 (\d+)B→\d+B', s.text('early_execution'))
    need(r6_match is not None and '00:40:53–00:40:59' in s.text('early_execution'), 'r6 narrative sizes')
    r6_sizes = list(map(int, r6_match.groups()))
    need(all(row['prefix_ok'] is True and type(row['req3_delta_bytes']) is int for row in rr.values()), 'old prefix and shape')
    end_size = {k: [row['raw_bytes'] for row in rows] for k, rows in (('r1', src_old), ('A', src_a), ('B', src_b))}
    all_delta = [rr[k]['req3_delta_bytes'] for k in OLDER] + [end_size[k][2] - end_size[k][0] for k in ('A', 'B')]
    need(r6_sizes[2] - r6_sizes[0] == all_delta[5], 'r6 narrative consistent with direct delta')
    for i, k in enumerate(('runA', 'runB')):
        prefix = late['runs'][k]['prefix']
        need(prefix['prefix_messages_equal'] is True and prefix['non_message_keys_equal'] is True
             and uint(prefix['delta_bytes']) == all_delta[6+i] and uint(prefix['appended_messages']) == 3, 'late within run prefix')
    need(first['prefix_identity']['req1_prefix_of_req3'] is True and first['prefix_identity']['delta_request_bytes'] == all_delta[0], 'first capture prefix')
    pair_bits = [(x['vs'], uint(x['diff_leaves']), x['leaves_all_call_id'] is True, x['normalized_equal'] is True) for x in early['cross_day']['pairs']]
    need(pair_bits == [(k, 4, True, True) for k in OLDER[:-1]], 'early five pair projected differences')
    for rank in (0, 1):
        need(all((old_all[i][rank] == old_all[5][rank]) == (early['cross_day'][f'req{rank+1}_byte_equal_vs_{k}'] is True)
                 for i, k in enumerate(OLDER[:-1])), 'early compare result cross-reference')
    common = late['e1b_crossday_fixed_credential']
    need(common['req1_identical'] is (src_b[0]['digest'] == prior_d[0] and end_size['B'][0] == end_size['r1'][0]), 'late req1 witness')
    need(common['aux_identical'] is (src_b[1]['digest'] == prior_d[1] and end_size['B'][1] == end_size['r1'][1]), 'late auxiliary witness')
    need(common['req3_same_bytes'] is (end_size['B'][2] == end_size['r1'][2]), 'late third size witness')
    ids = ['/messages/5/tool_calls/0/id','/messages/5/tool_calls/1/id','/messages/6/tool_call_id','/messages/7/tool_call_id']
    need(common['req3_diff_leaves'] == [[k,'value'] for k in ids] and src_b[2]['digest'] != prior_d[2], 'declared third differing leaves')
    need(result['evidence_sha256'] == sha(s.blobs['late_evidence']) and result['classification'] == late['attribution']['classification'], 'old result seal and label')
    e1 = late['e1_crossday_with_credentials']
    need(e1['req1_bytes'] == src_a[0]['raw_bytes'] and e1['req1_sha256'] == src_a[0]['digest'] and e1['identical_to_prior'] is False and src_a[0]['digest'] != prior_d[0]
         and e1['tools_count'] == [src_old[0]['tools'], src_a[0]['tools']], 'old endpoint duplicated fields')
    named = e1['tool_names_added']
    line_widths = [uint(n) for label, n in e1['system_added_line_bytes'] if label == 'added']
    need(len(line_widths) == len(e1['system_added_line_bytes']) and e1['system_removed_lines'] == 0
         and e1['params_non_message_identical'] is True and e1['user_messages_1_to_4_identical'] is True, 'old source-level report')
    differences = [a - b for a, b in zip(end_size['A'], end_size['B'])]
    syst = [a['system_bytes'] - b['system_bytes'] for a, b in zip(src_a, src_b)]
    return {
        'nominal_runs': list(OBS), 'source_alias_count': 1,
        'first_triplet_alias_scope': 'same_projection_not_physical_id',
        'first_body_new_run_added_by_alias': False,
        'r6_size_separate_narrative': r6_sizes,
        'recorded_exact_raw_bytes': dict(end_size, **old_late_untested),
        'same_full_digest_groups_by_endpoint': [classes(col) for col in zip(*all_d)],
        'settings': {'typed_A': True, 'typed_B': False, 'narrative_r1': False, 'unrecorded': list(OLDER[1:])},
        'per_endpoint': [{
            'roles': a['roles'], 'max_tokens': a['cap'], 'thinking': a['thinking'],
            'matched_raw_bytes_A_B': a['raw_bytes'] == b['raw_bytes'],
            'same_non_system_role_widths': a['non_system_role_bytes'] == b['non_system_role_bytes'] == p['non_system_role_bytes'],
            'sizes_r1_A_B': [p['raw_bytes'], a['raw_bytes'], b['raw_bytes']],
            'tools_r1_A_B': [p['tools'], a['tools'], b['tools']],
            'same_tools_digest_A_B': same(a,b,'tool_digest'),
            'same_other_digest_A_B': same(a,b,'other_digest'),
            'same_full_digest_r1_B': p['digest'] == b['digest'],
            'same_full_digest_A_B': a['digest'] == b['digest'],
            'system_r1_A_B': [p['system_bytes'],a['system_bytes'],b['system_bytes']],
        } for a, b, p in zip(src_a, src_b, src_old)],
        'within_run_first_to_continuation_bytes': all_delta,
        'early_r6_to_five_claimed_4_kind_and_normalized': len(pair_bits),
        'late_B_against_r1_continuation_diff_leaf_count': len(ids),
        'late_A_against_r1_or_B_continuation_fixed_leaf_count': None,
        'A_B_difference_raw': differences,
        'A_B_difference_decoded_system': syst,
        'source_added_line_widths': line_widths,
        'source_added_line_names_count': len(named),
        'first_residual_after_decoded_system': differences[0] - syst[0],
        'first_residual_after_displayed_added_lines': differences[0] - sum(line_widths),
        'decoded_system_residual_after_displayed_added_lines': syst[0] - sum(line_widths),
        'source_results_bound_to_fixed_public_evidence': True,
        'raw_bodies_reinspected': False,
        'actual_tool_only_delta_bytes': None,
    }, named, line_widths, prior_d, old_all


def source_checks(s):
    root = ast.parse(s.text('late_source'))
    top = [n for n in root.body if type(n) is ast.FunctionDef and n.name == 'build']
    need(len(top) == 1, 'one build source definition')
    build = top[0]
    returns = [n.value for n in build.body if type(n) is ast.Return]
    need(len(returns) == 1 and type(returns[0]) is ast.Dict, 'fixed projection source shape')
    def values(node):
        return {ast.literal_eval(k): v for k, v in zip(node.keys,node.values)}
    fields = values(values(returns[0])['e1_crossday_with_credentials'])
    ass = {n.targets[0].id: n.value for n in build.body if type(n) is ast.Assign and len(n.targets)==1 and type(n.targets[0]) is ast.Name}
    exprs = {
        'fixed_name_filter': (fields['tool_names_added'], '[x for x in tool_names_new if x in ADDED_TOOLS]'),
        'tool_count_left_literal': (fields['tools_count'], '[22, len(toolsA)]'),
        'tool_names_derived_only_from_A_and_sorted': (ass['tool_names_new'], 'sorted(t["function"]["name"] for t in toolsA)'),
        'splitlines_parse_A': (ass['sysA'], 'bodyA["messages"][0]["content"].splitlines()'),
        'splitlines_parse_B': (ass['sysB'], 'bodyB["messages"][0]["content"].splitlines()'),
        'added_line_value_absent_from_B': (ass['sys_line_deltas'], '[["added",len(l.encode("utf-8"))] for l in sysA if l not in sysB]'),
        'removed_line_value_absent_from_A': (ass['removed'], '[l for l in sysB if l not in sysA]'),
        'non_message_comparison_excludes_tools': (fields['params_non_message_identical'], '{k:v for k,v in bodyA.items() if k not in ("messages","tools")} == {k:v for k,v in bodyB.items() if k not in ("messages","tools")}'),
        'user_1_through_4_compares_A_to_B': (ass['user_same'], 'n >= 5 and all(bodyA["messages"][i] == bodyB["messages"][i] for i in range(1,5))'),
    }
    normalized = {k: ast.dump(actual) == ast.dump(ast.parse(expected,mode='eval').body) for k,(actual,expected) in exprs.items()}
    need(all(normalized.values()), 'static AST correspondence')
    return normalized


def raw(tools, lines):
    return json.dumps({'tools': tools, 'messages':[{'role':'system','content':'\n'.join(lines)}], 'cap':128},
                      ensure_ascii=False, sort_keys=True, separators=(',',':')).encode('utf-8')


def tool(name, definition='x'):
    return {'type':'function','function':{'name':name,'description':definition,'parameters':{'type':'object'}}}


def observables(base_tools, base_lines, xs, ls, names, long_lines):
    reported = [x for x in sorted(t['function']['name'] for t in xs) if x in names]
    xlines = '\n'.join(ls).splitlines()
    blines = '\n'.join(base_lines).splitlines()
    a = sorted(len(x.encode('utf-8')) for x in xlines if x not in blines)
    r = [x for x in blines if x not in xlines]
    flags = {'tool_count_and_filter': len(xs) == len(base_tools)+2 and reported == names,
             'system_value_membership': a == sorted(map(len,long_lines)) and not r,
             'retained_tool_order_and_values_then_two_append': xs == base_tools + [tool(n) for n in names],
             'retained_full_line_sequence_then_four_append': ls == base_lines + ['',long_lines[0],'',long_lines[1]]}
    flags['legacy_joint_operand_only'] = flags['tool_count_and_filter'] and flags['system_value_membership']
    flags['strict_joint'] = flags['retained_tool_order_and_values_then_two_append'] and flags['retained_full_line_sequence_then_four_append']
    return flags


def fixtures(names, sizes, p, old):
    need(type(names) is list and len(names) == 2 and names == sorted(set(names)) and sizes == [215,150], 'fixed public labels of structural filter')
    base = [tool('u%02d' % j) for j in range(22)]
    lines = ['p','', 'q','q','r']
    long = ['a' * sizes[0], 'b' * sizes[1]]
    a = base + [tool(n) for n in names]
    al = lines + ['',long[0],'',long[1]]
    good = raw(a, al)
    wrong_fixed_name = '_' * len(names[0])
    cs = [
        ('only_add',a,al),
        ('replace_old_name_same_width', [tool('z00')] + a[1:], al),
        ('replace_old_definition_same_name_same_width', [tool('u00','y')] + a[1:], al),
        ('exchange_old_tool_order', [a[1],a[0]] + a[2:], al),
        ('drop_old_name_duplicate_other_old_name', [a[1]] + a[1:], al),
        ('replace_one_named_new_same_width', a[:22] + [tool(wrong_fixed_name),a[23]], al),
        ('replace_one_duplicate_old_line_with_old_value', a, ['p','','p','q','r'] + al[5:]),
        ('exchange_old_line_order',a,['r','','q','q','p']+al[5:]),
        ('replace_new_line_with_old_short_value',a,al[:-1]+['r']),
    ]
    controls = {}
    for label, xs, ls in cs:
        packet=raw(xs,ls)
        flags=observables(base,lines,xs,ls,names,long)
        flags.update(same_synthetic_raw_length=len(packet)==len(good), same_synthetic_digest=sha(packet)==sha(good))
        controls[label]=flags
    need(sum(c['legacy_joint_operand_only'] is True for c in controls.values()) == 7 and sum(c['strict_joint'] is True for c in controls.values()) == 1
         and sum(c['same_synthetic_digest'] is True for c in controls.values()) == 1, 'structural counterexample acceptance')
    bindings = {
        'same_order_alias': anchors_only(p,old[0],True),
        'swap_roles_digest_tuple': anchors_only(p,[p[1],p[0],p[2]],True),
        'one_digest_missing': anchors_only(p,[p[0],p[1],None],True),
        'same_first_and_aux_distinct_continuation': anchors_only(p,old[1],True),
        'exact_digest_tuple_without_scope_anchor': anchors_only(p,old[0],False),
    }
    need(bindings == {'same_order_alias':'same_projection','swap_roles_digest_tuple':'not_bound_as_this_projection','one_digest_missing':'unknown',
                      'same_first_and_aux_distinct_continuation':'not_bound_as_this_projection','exact_digest_tuple_without_scope_anchor':'not_bound_as_this_projection'}, 'locator controls')
    return controls, bindings


def effect(rows):
    return tuple(b-a for a,b in rows)


def avg(xs):
    return Fraction(sum(xs),len(xs))


def ratios(xs):
    return [str(x) for x in sorted(set(xs))]


def world_stats(rows, byte_factor):
    ds = [effect(world) for world in rows]
    if not ds:
        return {'count':0,'point_effects':None,'average':None,'late_average':None,'min_average_witness':None,'max_average_witness':None}
    return {'count':len(rows),
            'point_effects':[ratios(byte_factor*d[j] for d in ds) for j in range(3)],
            'average':ratios(byte_factor*avg(d) for d in ds),
            'late_average':ratios(byte_factor*avg(d[1:]) for d in ds),
            'min_average_witness':min(rows,key=lambda r:avg(effect(r))),
            'max_average_witness':max(rows,key=lambda r:avg(effect(r)))}


def fit_levels(levels, byte_factor):
    worlds = [((0,up),(xa,1),(0,xb)) for up,xa,xb in itertools.product(levels,repeat=3)]
    rules = {
        'arbitrary_fixed_period_potentials': lambda w: True,
        'constant_setting_effect': lambda w: len(set(effect(w)))==1,
        'zero_effect_transient_period_allowed': lambda w: all(x==y for x,y in w),
        'zero_effect_only_calendar_date_matters': lambda w: w[1] == w[2] and all(x==y for x,y in w),
        'late_day_potentials_invariant': lambda w: w[1] == w[2],
    }
    return {k: world_stats([w for w in worlds if fn(w)],byte_factor) for k,fn in rules.items()}


def contrast_support():
    binary = fit_levels((0,1),1)
    bplus = fit_levels((-1,0,1),1035)
    need(binary['arbitrary_fixed_period_potentials']['count']==8 and binary['zero_effect_only_calendar_date_matters']['count']==0
         and binary['late_day_potentials_invariant']['count']==2 and bplus['arbitrary_fixed_period_potentials']['count']==27, 'finite support census')
    return {
        'unit_labels':['P','A','B'], 'rows_potential_col_order':[0,1], 'observed_locations': [[0,0,0],[1,1,1],[2,0,0]],
        'binary_selected_projection_model':binary,
        'three_level_centered_size_model_bytes':bplus,
        'additional_early_observed_shape_zero_rows':5,
        'extra_early_unknown_setting_possible_E_and_potential_pairs':4,
        'extra_early_if_off_proven_possible_potential_pairs':2,
        'eight_period_worlds_with_extra_unknown_settings_and_unique_label': 8*(4**5),
        'eight_period_worlds_if_extra_off_proven': 8*(2**5),
        'additional_times_do_not_fix_missing_A_or_B': True,
    }


def project(src):
    h, names, widths, p, early = historical(src)
    return {'schema':'crossday-endpoints-source-and-causal-support-v1',
            'scope':{'fixed_public_file_paths':len(src.rows),'git_content_objects':len(set(p['blob'] for p in src.rows.values())),
                     'new_runs':0,'archived_programs_executed':0},
            'historical':h,'static_source':source_checks(src),
            'synthetic_checks':dict(zip(('structural','binding'),fixtures(names,widths,p,early))),
            'causal_models':contrast_support()}


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--repo',type=Path,default=Path.cwd())
    cli.add_argument('--manifest',type=Path,default=Path(__file__).with_name('pins.json'))
    args=cli.parse_args()
    try:
        output=project(Sources(args.repo,args.manifest))
        print(json.dumps(output,ensure_ascii=False,sort_keys=True,indent=2))
        return 0
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, OSError, subprocess.SubprocessError, SyntaxError) as exc:
        print(f'projection refused: {type(exc).__name__}: {exc}',file=sys.stderr)
        return 2


if __name__=='__main__':
    sys.exit(main())
