"""Bounded, data-only comparison of local declaration snapshots and tool-call arguments."""
import argparse
from collections import Counter
from copy import deepcopy
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path
import subprocess

PIN = '035e39a3379e83be1e7381ad13676f2773124fd8cc10b682c7e05c7234888e18'
FORMAL = '3-表现现场/r1030-formal-a1'
REPEAT = '3-表现现场/r1031-variance-n3'
MATRIX = '5-评测报告/可重复性-n3-2026-10-29/verify-matrix-r1031-n3.json'
CASES = ('bird-ca-schools-15', 'dabstep-payments-10', 'exercism-py-6', 'lcb-recent-hard-4', 'tb-cargo-plan')
ROOT_TYPES = {'string': (str,), 'boolean': (bool,), 'number': (int, Decimal), 'array': (list,), 'object': (dict,)}
ROOT_KEYS = {'type', 'properties', 'required', 'additionalProperties'}
LEAF_KEYS = {'type', 'description', 'enum', 'items', 'properties', 'required', 'additionalProperties'}
NESTED = {'items', 'properties', 'required', 'additionalProperties'}
HEADER, CALL = 'request/header', 'tool/call'
POINTS = ('presence', 'listed_present', 'required_capacity', 'required_missing', 'tested_types', 'type_mismatches',
          'enum_opportunities', 'enum_tested', 'enum_mismatches', 'nested_opportunities', 'extra_present', 'extra_forbidden',
          'all_declared_present', 'optional_missing', 'unsupported_positions')


def need(condition, message):
    if not condition:
        raise ValueError(message)


def sha(data):
    return sha256(data).hexdigest()


def only(items, message):
    xs = list(items)
    need(len(xs) == 1, message)
    return xs[0]


def pairs(items):
    out = {}
    for key, value in items:
        need(key not in out, 'duplicate decoded JSON member')
        out[key] = value
    return out


def invalid_constant(_):
    raise ValueError('non-finite JSON')


def scalar_tree(value):
    if type(value) is dict:
        for key, item in value.items():
            scalar_tree(key)
            scalar_tree(item)
    elif type(value) is list:
        for item in value:
            scalar_tree(item)
    elif type(value) is str:
        need(not any(0xD800 <= ord(ch) <= 0xDFFF for ch in value), 'non-scalar text')
    elif type(value) is Decimal:
        need(value.is_finite(), 'non-finite decimal')


def parse(raw):
    need(not raw.startswith(b'\xef\xbb\xbf'), 'UTF-8 BOM not admitted')
    result = json.loads(raw.decode('utf-8'), object_pairs_hook=pairs, parse_constant=invalid_constant, parse_float=Decimal)
    scalar_tree(result)
    return result


def typed_key(value):
    kind = type(value)
    if kind is dict:
        content = tuple(sorted((key, typed_key(item)) for key, item in value.items()))
    elif kind is list:
        content = tuple(typed_key(item) for item in value)
    elif kind is Decimal:
        content = (value, value.is_zero() and value.is_signed())
    else:
        content = value
    return kind.__name__, content


def git_source(root, pin):
    raw = pin.read_bytes()
    need(sha(raw) == PIN, 'fixed manifest mismatch')
    manifest = parse(raw)
    result = {}
    oids = set()

    def git(*args):
        return subprocess.check_output(['git', '-C', str(root), *args], timeout=12)

    for item in manifest['files']:
        path, oid = item['path'], item['oid']
        need(path not in result and git('rev-parse', f"{manifest['commit']}:{path}").decode('ascii').strip() == oid, 'pin path not bound')
        data = git('cat-file', 'blob', oid)
        need((len(data), sha(data)) == (item['bytes'], item['sha256']), 'public object mismatch')
        result[path] = data
        oids.add(oid)
    need(len(result) == len(oids) == 50, 'fixed object census')
    return result


def unbox(compressed):
    raw = subprocess.check_output(['zstd', '-qdc', '--memory=64MB'], input=compressed, timeout=12)
    need(1 < len(raw) <= 32_000_000 and raw.endswith(b'\n'), 'incomplete or oversized JSONL')
    lines = raw[:-1].split(b'\n')
    need(all(lines), 'empty JSONL line')
    rows = [parse(line) for line in lines]
    head = rows[0]
    need(type(head) is dict and head.get('type') == 'session' and type(head.get('version')) is int and head['version'] == 4 and 'seq' not in head, 'unexpected session header')
    return head, rows[1:]


def lane(source, rep, case, registry, matrix):
    base = f'{FORMAL}/runs/dsh__{case}' if rep == 1 else f'{REPEAT}/dsh/runs/dsh__{case}__r{rep}'
    meta = parse(source[f'{base}/meta.json'])
    provenance = parse(source[f'{base}/agent-session/privacy-provenance.json'])
    path = f'{base}/agent-session/session.public-derived.jsonl.zstd'
    compressed = source[path]
    need(meta['product'] == 'dsh' and meta['form'] == 'cli' and meta['case'] == case, 'not the registered CLI slot')
    need(provenance['status'] == 'privacy-derived-not-original' and (path, len(compressed), sha(compressed)) == (provenance['derived_relative_filename'], provenance['derived_bytes'], provenance['derived_sha256']), 'derivative declaration mismatch')
    if rep == 1:
        registered = only((row for row in registry if (row.get('category'), row.get('product'), row.get('case_id')) == ('product_run', 'dsh', case)), 'ambiguous formal slot')
        ident = registered['identity']['value']
        declared = only((row for row in registered['sources'] if row['path'] == provenance['original_relative_filename']), 'missing declared original')
        need((registered['event_id'], meta['run_id'], meta['batch'], declared['sha256']) == (ident['event_id'], ident['run_id'], 'r1030-formal-a1', provenance['original_sha256']), 'formal identity mismatch')
    else:
        registered = only((row for row in matrix if (row.get('product'), row.get('case'), row.get('rep')) == ('dsh', case, rep)), 'ambiguous repeat slot')
        need((meta['batch'], meta['rep'], registered['run_dir'], registered['event_id'], registered['run_id']) == ('r1031-variance-n3', str(rep), base, meta['event_id'], meta['run_id']), 'repeat identity mismatch')
    head, rows = unbox(compressed)
    need(head['cwd'] == meta['workspace'] and len(rows) + 1 == provenance['verification']['event_count_derived'], 'workspace or recorded length mismatch')
    return rows


def layout(rows):
    roots = []
    placements = {}
    headers = []
    calls = []
    active = None
    for i, row in enumerate(rows):
        need(type(row) is dict and type(row.get('seq')) is int and row['seq'] == i and type(row.get('type')) is str
             and row['type'] not in ('', 'session') and type(row.get('time')) is int and type(row.get('data')) is dict, 'bad event envelope')
        kind, data = row['type'], row['data']
        if kind == 'turn/start':
            need(active is None and type(data.get('turn')) is int, 'overlapping or malformed root')
            roots.append(dict(start=i, end=None, marker=data['turn'], headers=[], calls=[]))
            active = len(roots)
        elif kind == 'turn/end':
            need(active is not None and type(data.get('turn')) is int and roots[active - 1]['marker'] == data['turn'], 'unmatched root end')
            roots[active - 1]['end'] = i
            active = None
        elif kind in (HEADER, CALL):
            placements[i] = active
            if kind == HEADER:
                headers.append(i)
                if active is not None:
                    roots[active - 1]['headers'].append(i)
            else:
                need(active is not None and type(data.get('turn')) is int and data['turn'] == roots[active - 1]['marker'], 'call outside declared root')
                calls.append(i)
                roots[active - 1]['calls'].append(i)
    need(active is None and bool(roots), 'unclosed or absent root')
    return roots, placements, headers, calls


def snapshot(records, index):
    head = records[index]['data'].get('header')
    if type(head) is dict and type(head.get('tools')) is list:
        return head
    return None


def table(head):
    if head is None:
        return None
    entries = {}
    for item in head['tools']:
        if type(item) is not dict or type(item.get('name')) is not str or not item['name']:
            return None
        entries.setdefault(item['name'], []).append(item)
    return entries


def unique_name_map(head):
    entries = table(head)
    return {k: v[0] for k, v in entries.items()} if entries is not None and all(len(v) == 1 for v in entries.values()) else None


def read_args(event):
    try:
        raw = event.get('arguments')
        val = parse(raw.encode('utf-8')) if type(raw) is str else None
        return val if type(val) is dict else None
    except (ValueError, RecursionError):
        return None


def bounded_rules(definition, actual):
    schema = definition.get('parameters')
    if type(schema) is not dict or schema.get('type') != 'object' or type(schema.get('properties')) is not dict:
        return {'status': 'unsupported_rule', 'metrics': None}
    props, required = schema['properties'], schema.get('required', [])
    if type(required) is not list or any(type(k) is not str for k in required) or len(set(required)) != len(required) or not set(required) <= props.keys():
        return {'status': 'unsupported_rule', 'metrics': None}
    effective = props.keys() & actual.keys()
    extra = actual.keys() - props.keys()
    add = schema.get('additionalProperties')
    unknown = len(schema.keys() - ROOT_KEYS) + int('additionalProperties' in schema and type(add) is not bool)
    metrics = Counter({k: 0 for k in POINTS})
    metrics.update(presence=len(actual), listed_present=len(effective), required_capacity=len(required),
                   required_missing=len(set(required) - actual.keys()), extra_present=len(extra),
                   extra_forbidden=len(extra) if add is False else 0, all_declared_present=int(props.keys() <= actual.keys()),
                   optional_missing=len((props.keys() - set(required)) - actual.keys()), unsupported_positions=unknown)
    edge_types = Counter()
    for k in effective:
        slot = props[k]
        if type(slot) is not dict:
            metrics['unsupported_positions'] += 1
            continue
        value = actual[k]
        kind = slot.get('type')
        have_type = type(kind) is str and kind in ROOT_TYPES
        if have_type:
            metrics['tested_types'] += 1
            edge_types[kind] += 1
            metrics['type_mismatches'] += type(value) not in ROOT_TYPES[kind]
        else:
            metrics['unsupported_positions'] += 1
        if 'enum' in slot:
            metrics['enum_opportunities'] += 1
            options = slot['enum']
            if kind == 'string' and type(options) is list and bool(options) and all(type(o) is str for o in options) and len(set(options)) == len(options):
                metrics['enum_tested'] += 1
                metrics['enum_mismatches'] += type(value) is not str or value not in options
            else:
                metrics['unsupported_positions'] += 1
        if slot.keys() & NESTED:
            metrics['nested_opportunities'] += 1
            metrics['unsupported_positions'] += 1
        metrics['unsupported_positions'] += len(slot.keys() - LEAF_KEYS)
    failed = sum(metrics[k] for k in ('required_missing', 'type_mismatches', 'enum_mismatches', 'extra_forbidden')) > 0
    status = 'violation' if failed else 'unsupported_rule' if metrics['unsupported_positions'] else 'measured_match'
    more = ('forbidden' if add is False else 'allowed' if add is True else 'not_stated' if 'additionalProperties' not in schema else 'unsupported')
    return {'status': status, 'metrics': dict(metrics), 'type_opportunities': dict(edge_types), 'additional rule': more}


def classify(head, event):
    entries = table(head)
    if entries is None:
        return {'status': 'header_unreadable'}
    name = event.get('name')
    if type(name) is not str or not name:
        return {'status': 'call_name_unknown'}
    hits = entries.get(name, [])
    if not hits:
        return {'status': 'tool_unseen'}
    if len(hits) != 1:
        return {'status': 'tool_ambiguous'}
    actual = read_args(event)
    if actual is None:
        return {'status': 'arguments_unreadable'}
    return bounded_rules(hits[0], actual)


def selection(records, shapes, target):
    roots, placements, headers, _ = shapes
    here = placements[target]
    event = records[target]['data']
    before = [i for i in headers if i < target]
    current = [i for i in roots[here - 1]['headers'] if i < target]
    first = before[-1] if before else None
    if not current:
        rval = {'status': 'missing_same_root'}
    elif len(current) > 1:
        rval = {'status': 'ambiguous_header'}
    elif records[current[0]]['data'].get('reason') != ('initial' if here == 1 else 'resume'):
        rval = {'status': 'header_role_unknown'}
    else:
        rval = classify(snapshot(records, current[0]), event)
    gval = {'status': 'missing_header'} if first is None else classify(snapshot(records, first), event)
    selected = ('none' if first is None else 'same_root' if placements[first] == here else 'outside_roots' if placements[first] is None else 'other_root')
    return {'G': gval, 'R': rval, 'G_source': selected, 'R0': len(current), 'same_position_on_R0_unique': None if len(current) != 1 else first == current[0]}


def pack(records):
    for i, record in enumerate(records):
        record['seq'] = i
    return records


def control_matrix(basis):
    roots, _, headers, calls = layout(basis)
    need(len(roots) == 2 and len(headers) == 2 and len(roots[1]['headers']) == len(roots[1]['calls']) == 1, 'real two-root anchor not singular')
    u = roots[1]['headers'][0]
    p = roots[1]['calls'][0]
    v = roots[1]['start']
    need(headers[0] < v < u < p < roots[1]['end'], 'not the anchored second-root call')
    original = snapshot(basis, headers[0])
    arg0 = read_args(basis[p]['data'])
    name0 = basis[p]['data']['name']
    need(arg0 is not None and original is not None, 'missing control anchor data')
    spec0 = only((d for d in original['tools'] if d['name'] == name0), 'duplicate target control tool')['parameters']
    key0 = sorted(spec0['required'])[0]
    value0 = arg0[key0]
    need(type(value0) is str and '_fixture_x' not in arg0 and '_fixture_x' not in spec0['properties'], 'anchor outside control support')
    out = {}

    def control(label, edit):
        rows = deepcopy(basis)
        rows = pack(edit(rows))
        shapes = layout(rows)
        start = shapes[0][1]
        destination = only(start['calls'], 'changed control call multiplicity')
        reported = selection(rows, shapes, destination)
        index = start['headers'][0] if len(start['headers']) == 1 else None
        local = snapshot(rows, index) if index is not None else None
        local_map = unique_name_map(local)
        selected = only((i for i in shapes[2] if i < start['start'] and shapes[1][i] == 1), 'original scope displaced by control')
        old = snapshot(rows, selected)
        reported.update(target_original=typed_key(rows[destination]['data']) == typed_key(basis[p]['data']),
                        root2_header_value_equals_old=None if local is None else typed_key(local) == typed_key(old),
                        root2_name_map_equals_old=None if local_map is None else typed_key(local_map) == typed_key(unique_name_map(old)),
                        old_snapshot_status=classify(old, rows[destination]['data'])['status'])
        out[label] = reported

    def drop_or_move(rows, destination):
        head = rows.pop(u)
        if destination is not None:
            rows.insert(destination, head)
        return rows

    def head_edit(rows, operation):
        operation(rows[u]['data'], rows[u]['data']['header']['tools'])
        return rows

    def invoke_edit(rows, operation, newname=None):
        val = deepcopy(arg0)
        updated = operation(val)
        rows[p]['data']['arguments'] = updated if type(updated) is str else json.dumps(updated if updated is not None else val, ensure_ascii=False, separators=(',', ':'))
        if newname is not None:
            rows[p]['data']['name'] = newname
        return rows

    def target(tools):
        return only((t['parameters'] for t in tools if t['name'] == name0), 'bad target control')

    def new_required(_, tools):
        q = target(tools)
        q['properties']['_fixture_x'] = {'type': 'string'}
        q['required'].append('_fixture_x')

    def add_enum(tools, matching):
        target(tools)['properties'][key0]['enum'] = [value0 if matching else value0 + '_fixture_other']

    control('A1_missing', lambda r: drop_or_move(r, None))
    control('A2_off_root', lambda r: drop_or_move(r, v))
    control('A3_after_call', lambda r: drop_or_move(r, p))
    control('A4_repeated_header', lambda r: r[:u+1] + [deepcopy(r[u])] + r[u+1:])
    control('A5_wrong_reason', lambda r: head_edit(r, lambda h, t: h.update(reason='initial')))
    control('A6_new_required', lambda r: head_edit(r, new_required))
    control('A7_reorder_array', lambda r: head_edit(r, lambda h, t: t.reverse()))
    control('A8_duplicate_tool', lambda r: head_edit(r, lambda h, t: t.append(deepcopy(only((x for x in t if x['name'] == name0), 'target definition')))))
    control('A9_removed_tool', lambda r: head_edit(r, lambda h, t: t.__setitem__(slice(None), [x for x in t if x['name'] != name0])))
    control('B1_required_missing', lambda r: invoke_edit(r, lambda x: (x.pop(key0), None)[1]))
    control('B2_wrong_type', lambda r: invoke_edit(r, lambda x: x.update({key0: True})))
    control('B3_extra_only', lambda r: invoke_edit(r, lambda x: x.update(_fixture_x='fixture')))
    control('B3_extra_forbidden', lambda r: invoke_edit(head_edit(r, lambda h, t: target(t).update(additionalProperties=False)), lambda x: x.update(_fixture_x='fixture')))
    control('B4_enum_member', lambda r: head_edit(r, lambda h, t: add_enum(t, True)))
    control('B4_enum_outside', lambda r: head_edit(r, lambda h, t: add_enum(t, False)))
    control('B5_unsupported_pattern', lambda r: head_edit(r, lambda h, t: target(t)['properties'][key0].update(pattern='^fixture$')))
    nested = only((t['parameters'] for t in original['tools'] if t['name'] == 'todo_write'), 'no fixed nested schema')
    nested_key = only(nested['required'], 'unsupported nested witness')
    control('B6_nested_items', lambda r: invoke_edit(r, lambda x: {nested_key: [{}]}, 'todo_write'))
    control('B7_duplicate_argument', lambda r: invoke_edit(r, lambda x: '{' + json.dumps(key0) + ':null,' + json.dumps(x, ensure_ascii=False)[1:]))
    expected = {
        'A1_missing': ('measured_match','missing_same_root','other_root',0),
        'A2_off_root': ('measured_match','missing_same_root','outside_roots',0),
        'A3_after_call': ('measured_match','missing_same_root','other_root',0),
        'A4_repeated_header': ('measured_match','ambiguous_header','same_root',2),
        'A5_wrong_reason': ('measured_match','header_role_unknown','same_root',1),
        'A6_new_required': ('violation','violation','same_root',1),
        'A7_reorder_array': ('measured_match','measured_match','same_root',1),
        'A8_duplicate_tool': ('tool_ambiguous','tool_ambiguous','same_root',1),
        'A9_removed_tool': ('tool_unseen','tool_unseen','same_root',1),
        'B1_required_missing': ('violation','violation','same_root',1),
        'B2_wrong_type': ('violation','violation','same_root',1),
        'B3_extra_only': ('measured_match','measured_match','same_root',1),
        'B3_extra_forbidden': ('violation','violation','same_root',1),
        'B4_enum_member': ('measured_match','measured_match','same_root',1),
        'B4_enum_outside': ('violation','violation','same_root',1),
        'B5_unsupported_pattern': ('unsupported_rule','unsupported_rule','same_root',1),
        'B6_nested_items': ('unsupported_rule','unsupported_rule','same_root',1),
        'B7_duplicate_argument': ('arguments_unreadable','arguments_unreadable','same_root',1),
    }
    actual = {label: (v['G']['status'], v['R']['status'], v['G_source'], v['R0']) for label, v in out.items()}
    need(actual == expected, 'fixed trial interpretation mismatch')
    need(out['A6_new_required']['old_snapshot_status'] == 'measured_match' and out['A7_reorder_array']['root2_name_map_equals_old'] is True
         and out['A7_reorder_array']['root2_header_value_equals_old'] is False, 'no intended isolated distinction')
    return out


def census(source):
    register = parse(source[f'{FORMAL}/formal-a1-events.json'])['events']
    matrix = parse(source[MATRIX])['runs']
    all_heads, all_arrays, all_maps = set(), set(), set()
    provisioned, called = set(), set()
    rule_capacity, tallies, edge_types, header_counts = Counter(), Counter(), Counter(), Counter()
    cases = []
    totals = Counter()
    audit_base = []
    for rep in (1, 2, 3):
        for case_index, case in enumerate(CASES, 1):
            rows = lane(source, rep, case, register, matrix)
            shapes = layout(rows)
            roots, where, headers, calls = shapes
            totals.update(roots=len(roots), headers=len(headers), calls=len(calls), event_rows=len(rows))
            cuts = []
            for i, r in enumerate(roots, 1):
                cuts.append(dict(headers=len(r['headers']), calls=len(r['calls']),
                                 headers_before_first_call=sum(n < r['calls'][0] for n in r['headers']) if r['calls'] else None))
            if len(roots) == 2:
                audit_base.append(rows)
            for at in headers:
                head = snapshot(rows, at)
                namemap = unique_name_map(head)
                need(head is not None and namemap is not None, 'original snapshot declarations are not unique')
                all_heads.add(typed_key(head))
                all_arrays.add(typed_key(head['tools']))
                all_maps.add(typed_key(namemap))
                provisioned.update(namemap)
                reason = rows[at]['data'].get('reason')
                header_counts['first_root_initial' if where[at] == 1 and reason == 'initial' else 'later_root_resume' if where[at] and where[at] > 1 and reason == 'resume' else 'other_scope_or_reason'] += 1
                totals['declarations'] += len(head['tools'])
                for tool in namemap.values():
                    props = tool['parameters']['properties']
                    rule_capacity.update(property_instances=len(props), required_instances=len(tool['parameters'].get('required', [])),
                                         enum_instances=sum('enum' in rule for rule in props.values()), nested_instances=sum(bool(rule.keys() & NESTED) for rule in props.values()))
            counters_g, counters_r = Counter(), Counter()
            same = Counter()
            for at in calls:
                called.add(rows[at]['data']['name'])
                item = selection(rows, shapes, at)
                counters_g[item['G']['status']] += 1
                counters_r[item['R']['status']] += 1
                same['same_position' if item['same_position_on_R0_unique'] is True else 'not_proved_same_position'] += 1
                if item['R'].get('metrics') is not None:
                    tallies.update(item['R']['metrics'])
                    edge_types.update(item['R']['type_opportunities'])
            totals['same_selected_position'] += same['same_position']
            cases.append(dict(rep=rep, case=case_index, cuts=cuts, G=dict(counters_g), R=dict(counters_r), positions=dict(same)))
    controls = control_matrix(only(audit_base, 'need exactly one natural two-root base'))
    return {'scope': {'paths': len(source), 'slot_triplet_paths': 45, 'cross_reference_paths': 5, 'slots': len(cases)},
            'totals': dict(totals), 'header_scope': dict(header_counts), 'slots': cases, 'rule_capacity': dict(rule_capacity),
            'header_equivalence': {'strict_decoded_heads': len(all_heads), 'ordered_tool_arrays': len(all_arrays), 'maps_by_name': len(all_maps),
                                   'distinct_listed_names': len(provisioned), 'distinct_called_names': len(called), 'listed_and_not_called': len(provisioned - called)},
            'materialized_rules': {k: tallies[k] for k in POINTS}, 'type_opportunities': dict(edge_types), 'controls': controls}


def main():
    here = Path(__file__).resolve().parent
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', type=Path, default=here.parents[1])
    ap.add_argument('--pins', type=Path, default=here / 'pins.json')
    flags = ap.parse_args()
    print(json.dumps(census(git_source(flags.root, flags.pins)), ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
