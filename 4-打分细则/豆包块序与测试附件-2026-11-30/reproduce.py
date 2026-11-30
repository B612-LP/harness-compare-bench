#!/usr/bin/env python3
"""Data-only projection of an archived transaction order and finite alternatives."""
import argparse
from collections import Counter
import hashlib
from itertools import permutations, combinations
import json
import math
from pathlib import Path
import re
import subprocess
import sys

PIN = '62274989d257b00b4cf706825b3ac7c22a9c4b2c7ce70e8b38cdd9cf7d13ba52'
OID = re.compile(r'[0-9a-f]{40}')
HEX = re.compile(r'[0-9a-f]{64}')
TGT = 'solutions/abc388_f.py'
LABELS = ('W', 'T0', 'E1', 'T1', 'E2', 'R', 'T2', 'E3', 'T3')
LINES = dict(zip(LABELS, (17, 19, 21, 23, 25, 27, 29, 33, 35)))
EDITS = ('E1', 'E2', 'E3')
TESTS = ('T0', 'T1', 'T2', 'T3')
BITS = dict(zip(EDITS, (1, 2, 4)))
RULE = re.compile(r"'(Yes|No)' -> '(Yes|No)' (OK|FAIL) ")
ROLES = set(('trace', 'final', 'problems', 'shape', 'versions', 'old_contract'))


def need(ok, why):
    if not ok:
        raise ValueError(why)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def load(raw):
    def obj(items):
        d = dict(items)
        need(len(d) == len(items), 'duplicate JSON member')
        return d
    def bad(_):
        raise ValueError('non-JSON numeric literal')
    return json.loads(raw, object_pairs_hook=obj, parse_constant=bad)


class Source:
    def __init__(self, repo, manifest):
        pin = manifest.read_bytes()
        need(sha(pin) == PIN, 'fixed manifest digest mismatch')
        d = load(pin)
        need(set(d) == {'head', 'entries'} and OID.fullmatch(d['head']) and set(d['entries']) == ROLES, 'manifest schema')
        self.items = {}
        objects = set()
        for role, entry in d['entries'].items():
            need(set(entry) == {'path', 'oid', 'sha256'} and OID.fullmatch(entry['oid']) and HEX.fullmatch(entry['sha256']), 'manifest row')
            oid = self.git(repo, 'rev-parse', d['head'] + ':' + entry['path']).decode('ascii').strip()
            need(oid == entry['oid'], 'git locator identity')
            raw = self.git(repo, 'cat-file', 'blob', oid)
            need(sha(raw) == entry['sha256'], 'pinned blob digest')
            self.items[role] = raw
            objects.add(oid)
        need(len(objects) == 6, 'distinct objects')

    @staticmethod
    def git(repo, *args):
        return subprocess.check_output(['git', '--no-replace-objects', '-C', str(repo), *args], timeout=10, stderr=subprocess.DEVNULL)

    def __getitem__(self, key):
        return self.items[key]


def scope(src):
    anchors = {
        'shape': ('73 行', '36 个结果全部匹配', '不证明产品真实执行顺序'),
        'versions': ('17 → 21 → 25 → 33', '第 40–77 个渲染行', '不认证实际运行瞬间打开的是哪一份字节'),
        'old_contract': ('行序锚=文件行号', '重排不可检测'),
    }
    for name, terms in anchors.items():
        need(all(t in src[name].decode('utf-8') for t in terms), 'fixed narrative scope')
    return {name: len(terms) for name, terms in anchors.items()}


def paired(rows):
    need(len(rows) == 73 and all(type(x) is dict for x in rows), 'source record count')
    need(set(rows[-1]) == {'role', 'content'} and rows[-1]['role'] == 'assistant' and type(rows[-1]['content']) is str and bool(rows[-1]['content']), 'terminal text shape')
    calls = {}
    ids = set()
    for i in range(0, len(rows) - 1, 2):
        a, b = rows[i:i+2]
        need(set(a) == ({'role', 'tool_calls', 'content'} if i == 0 else {'role', 'tool_calls'}) and a['role'] == 'assistant', 'call row shape')
        if i == 0:
            need(type(a['content']) is str and bool(a['content']), 'opening text shape')
        need(set(b) == {'role', 'tool_call_id', 'content'} and b['role'] == 'tool' and type(b['content']) is str, 'result row shape')
        v = a['tool_calls']
        need(type(v) is list and len(v) == 1 and type(v[0]) is dict, 'singleton call block')
        c = v[0]
        need(set(c) == {'function', 'id', 'type'} and c['type'] == 'function' and type(c['id']) is str and bool(c['id']), 'local call type')
        need(type(b['tool_call_id']) is str and c['id'] == b['tool_call_id'] and c['id'] not in ids, 'unbound or duplicate local reference')
        ids.add(c['id'])
        f = c['function']
        need(type(f) is dict and set(f) == {'name', 'arguments'} and type(f['name']) is str and type(f['arguments']) is dict, 'tool role')
        calls[i + 1] = (f['name'], f['arguments'], b['content'])
    return calls


def examples(raw):
    j = load(raw)
    p = [x for x in j['problems'] if x['problem_id'] == 'abc388_f']
    need(len(p) == 1 and len(p[0]['samples']) == 3, 'sample case identity')
    expected = []
    for x in p[0]['samples']:
        need(type(x['input']) is str and bool(x['input']) and type(x['output']) is str and x['output'] in ('Yes', 'No'), 'sample shape')
        expected.append(x['output'])
    return tuple(expected)


def parse_read(text, offset):
    need(type(offset) is int and offset > 0 and type(text) is str, 'read type')
    lines = text.split('\n')
    has_end = lines[-2:] == ['', '[End of file.]']
    if has_end:
        lines = lines[:-2]
    need(bool(lines), 'read body absent')
    out = []
    for i, x in enumerate(lines, offset):
        no, sep, text_line = x.partition('\t')
        need(sep and no == str(i), 'read numbered sequence')
        out.append(text_line)
    return offset, tuple(out), has_end


def align_read(text, payload, require_eof):
    offset, lines, has_end = payload
    if require_eof and not has_end:
        return False
    source = text.split('\n')
    start = offset - 1
    stop = start + len(lines)
    return tuple(source[start:stop]) == lines and (not require_eof or stop == len(source))


def parse_vector(command, reply, expected):
    prefix = "Command '" + command + "' exited with code 0. stdout: "
    need(type(reply) is str and reply.startswith(prefix), 'test own echo and exit shape')
    lines = reply[len(prefix):].split('\n')
    need(len(lines) == 4 and lines[-1] == '', 'sample row count and terminator')
    values = []
    for row, e in zip(lines[:3], expected):
        m = RULE.fullmatch(row)
        need(m and m[1] == e and (m[3] == 'OK') == (m[1] == m[2]), 'sample output and label syntax')
        values.append(m[2])
    return tuple(values)


def fixed(src, calls):
    data = {key: calls[n] for key, n in LINES.items()}
    for key in LABELS:
        expected_kind = 'Write' if key == 'W' else 'Read' if key == 'R' else 'Edit' if key in EDITS else 'Bash'
        need(data[key][0] == expected_kind, 'selected role at physical position')
    w_args = data['W'][1]
    need(set(w_args) == {'file_path', 'content'} and type(w_args['file_path']) is str and type(w_args['content']) is str, 'write fields')
    target = w_args['file_path']
    need(target.startswith('/') and target.endswith('/' + TGT), 'exact target shape')
    root = target[:-len(TGT)-1]
    need(data['W'][2] == 'File created successfully at: ' + target + '\n' or data['W'][2] == 'File created successfully at: ' + target, 'write local result')
    edits = {}
    for key in EDITS:
        _, arg, reply = data[key]
        need(set(arg) == {'file_path', 'old_string', 'new_string'} and arg['file_path'] == target and all(type(arg[k]) is str and bool(arg[k]) for k in ('old_string','new_string')), 'edit source path and fields')
        note = 'The file ' + target + ' has been updated successfully.'
        need(reply in (note, note + '\n'), 'edit local result')
        edits[key] = (arg['old_string'], arg['new_string'])
    _, arg_read, reply_read = data['R']
    need(set(arg_read) == {'file_path', 'offset'} and arg_read['file_path'] == target, 'read source path and fields')
    read = parse_read(reply_read, arg_read['offset'])
    need(read[0] == 40 and len(read[1]) == 38 and read[1][-1] == '' and read[2], 'exact read slice and EOF')
    expected = examples(src['problems'])
    vectors = {}
    commands = set()
    for key in TESTS:
        _, arg, reply = data[key]
        need(set(arg) == {'command', 'description'} and type(arg['command']) is str and type(arg['description']) is str, 'sample call fields')
        command = arg['command']
        need(command.startswith('cd ' + root + ' && python3 -c "\n') and command.count(TGT) == 1 and command.count('inputs/problems.json') == 1 and command.count("'abc388_f'") == 1, 'declared test cwd and target')
        commands.add(command.encode('utf-8'))
        v = parse_vector(command, reply, expected)
        vectors[key] = tuple(x == 'Yes' for x in v)
    need(len(commands) == 1 and len(set(vectors.values())) == 3 and vectors['T3'] == tuple(x == 'Yes' for x in expected), 'four calls and comparison labels')
    return w_args['content'], edits, read, vectors, expected, commands.pop().decode('utf-8')


def patch(text, change):
    old, new = change
    at = text.find(old)
    if at < 0 or text.find(old, at+1) >= 0:
        return None
    return text[:at] + new + text[at+len(old):]


def paths(initial, edits, terminal):
    all_edits = math.factorial(len(EDITS))
    model = {}
    records = []
    for seq in permutations(EDITS):
        text = initial
        seen = [(0, text)]; mask = 0
        for key in seq:
            text = patch(text, edits[key])
            if text is None:
                break
            mask |= BITS[key]
            seen.append((mask, text))
        final = text is not None and text.encode('utf-8') == terminal
        records.append({'order': list(seq), 'described_edits_apply': len(seen)-1, 'terminal_bytes_match': final})
        if final:
            model[seq] = tuple(seen)
    distinct = {m: {text for v in model.values() for k, text in v if k == m} for m in range(8)}
    return model, records, distinct, all_edits


def abstract(order, model, payload, vectors):
    need(set(order) == set(LABELS) and len(order) == 9, 'selected labeled order')
    if order[0] != 'W':
        return None
    seq = tuple(k for k in order if k in EDITS)
    lookup = model.get(seq)
    if lookup is None:
        return None
    read_ok = read_lines = False
    state = lookup[0]
    by_test = {}
    k = 0
    for item in order[1:]:
        if item in EDITS:
            k += 1
            state = lookup[k]
        elif item == 'R':
            read_ok = align_read(state[1], payload, True)
            read_lines = align_read(state[1], payload, False)
        else:
            by_test[item] = state
    consistency = {}
    determ = True
    for tid in TESTS:
        raw = by_test[tid][1].encode('utf-8')
        v = vectors[tid]
        if consistency.setdefault(raw, v) != v:
            determ = False
    return (tuple(by_test[t][0] for t in TESTS), seq, read_ok, read_lines, determ)


def encode(seq):
    pos = {label: i for i, label in enumerate(seq)}
    return sum((1 << i) for i, (a, b) in enumerate(zip(LABELS, LABELS[1:])) if pos[a] < pos[b])


def pair_names(mask):
    return [a+'<'+b for i, (a,b) in enumerate(zip(LABELS,LABELS[1:])) if mask & (1 << i)]


def prove(pool, true_marks):
    properties = ('e1_before_e2', 't3_terminal', 'all_test_assignments_as_displayed', 'full_selected_order')
    covered = [Counter() for _ in range(5)]
    for seq, vv, edits, *_ in pool:
        marks = (edits.index('E1') < edits.index('E2'), vv[-1] == 7, vv == true_marks, seq == LABELS)
        key = encode(seq)
        covered[0][key] += 1
        for j, val in enumerate(marks, 1):
            if not val:
                covered[j][key] += 1
    table = []
    hits = {prop: [] for prop in properties}
    for reveal in range(256):
        row = [sum(freq for code, freq in c.items() if (code & reveal) == reveal) for c in covered]
        need(row[0] > 0 and all(0 <= x < row[0] for x in row[1:]), 'true edge disclosure nonempty')
        for j, prop in enumerate(properties, 1):
            if row[j] == 0:
                hits[prop].append(reveal)
        table.append(row)
    minima = {}
    for key, spaces in hits.items():
        need(bool(spaces), 'given edge pool cannot certify historical property')
        k = min(bin(m).count('1') for m in spaces)
        best = [m for m in spaces if bin(m).count('1') == k]
        minima[key] = {'minimum': k, 'count': len(best), 'edge_masks': best, 'one': pair_names(best[0])}
    return {'table_columns': ['viable_orders', *('counterexamples_'+p for p in properties)], 'ranks_by_observed_edge_mask': table, 'minimal_frontiers': minima}


def summarize(pool, true_marks):
    versions = {t:{str(k):0 for k in range(8)} for t in TESTS}
    assignment = Counter()
    seqs = Counter()
    for seq, vs, edits, *_ in pool:
        assignment[vs] += 1
        for t, v in zip(TESTS, vs):
            versions[t][str(v)] += 1
        seqs['/'.join(edits)] += 1
    true_c = next((list(seq) for seq, vs, *_ in pool if vs[-1] == 7), None)
    false_c = next((list(seq) for seq, vs, *_ in pool if vs[-1] != 7), None)
    return {'orders': len(pool), 'edit_orders': dict(seqs), 'test_mask_counts': versions,
            'test_attachment_vectors': [{'masks': list(k), 'orders': n} for k,n in sorted(assignment.items())],
            'different_test_attachment_vectors': len(assignment), 'same_attachment_as_displayed': assignment[true_marks],
            'terminal_test': {'same_version': versions['T3']['7'], 'different_version': len(pool)-versions['T3']['7'], 'witness_same':true_c,'witness_different':false_c}}


def reorder_raw(lines, order):
    out = list(lines)
    for dst, src in zip(LINES.values(), (LINES[k] for k in order)):
        out[dst-1:dst+1] = lines[src-1:src+1]
    return out


def failed(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return True
    return False


def check_controls(raw_lines, rows, model, payload, vectors, command, expected):
    swap = tuple('E2' if x=='E1' else 'E1' if x=='E2' else x for x in LABELS)
    e3_first = tuple(k for k in LABELS if k != 'E3')
    i = e3_first.index('R')
    e3_first = e3_first[:i] + ('E3',) + e3_first[i:]
    before_resize = ('W', 'T0', 'T2', 'E1', 'T1', 'E2', 'T3', 'R', 'E3')
    same_version_conflict = ('W', 'T0', 'T1', 'E1', 'E2', 'R', 'T2', 'E3', 'T3')
    changed_id = list(rows)
    i = LINES['E1']
    changed_id[i] = dict(rows[i], tool_call_id=rows[LINES['E2']]['tool_call_id'])
    cross_result = list(rows)
    i, j = LINES['E1'], LINES['E2']
    cross_result[i], cross_result[j] = cross_result[j], cross_result[i]
    # Unknown EOF is distinct from a present, contradictory EOF.
    r = payload[0], payload[1], False
    v1 = abstract(LABELS, model, payload, vectors)
    v2 = abstract(swap, model, payload, vectors)
    v3 = abstract(e3_first, model, payload, vectors)
    v4 = abstract(before_resize, model, payload, vectors)
    v5 = abstract(same_version_conflict, model, payload, vectors)
    v6 = abstract(LABELS, model, r, vectors)
    reordered = reorder_raw(raw_lines, swap)
    need(paired([load(x) for x in reordered]), 'whole block rearrangement valid L')
    reply = rows[LINES['T0']]['content']
    changed_label = reply.replace("'Yes' -> 'No' FAIL ", "'Yes' -> 'No' OK ", 1)
    wrong_sequence = f'{payload[0]+1}\t{payload[1][0]}\n\n[End of file.]'
    changed_lines = (payload[0], (payload[1][0]+'x',)+payload[1][1:], True)
    return {
        'original_selected_sequence': bool(v1 and v1[2] and v1[4] and v1[0][-1] == 7),
        'rekeyed_tool_reference_only_rejected': failed(paired, changed_id),
        'whole_results_moved_across_call_blocks_rejected': failed(paired, cross_result),
        'whole_block_reordering_passes_L_but_not_original_bytes': reordered != raw_lines and sha(b'\n'.join(reordered)+b'\n') != sha(b'\n'.join(raw_lines)+b'\n'),
        'first_edits_swapped_read_still_matches': bool(v2 and v2[2]),
        'same_final_but_early_E3_read_rejects': bool(v3 and not v3[2]),
        'positive_sample_before_last_edit_remains_compatible': bool(v4 and v4[2] and v4[4] and v4[0][-1] != 7),
        'unequal_vectors_same_bytes_violate_only_F': bool(v5 and v5[2] and not v5[4]),
        'no_EOF_lines_only': bool(v6 and v6[3] and not v6[2]),
        'offset_mismatch_rejected': failed(parse_read, wrong_sequence, payload[0]),
        'displayed_read_mutation_rejected_for_displayed_state': not abstract(LABELS, model, changed_lines, vectors)[2],
        'label_not_authority_if_inconsistent': failed(parse_vector, command, changed_label, expected),
        'overlapping_occurrences_not_unique': patch('aaa', ('aa', 'z')) is None,
    }


def project(src):
    raw = src['trace']
    need(raw.endswith(b'\n') and not raw.endswith(b'\n\n'), 'physical JSONL terminator')
    raw_lines = raw[:-1].split(b'\n')
    rows = [load(line) for line in raw_lines]
    calls = paired(rows)
    initial, edits, payload, vectors, expected, command = fixed(src, calls)
    model, path_rows, present, edit_permutations = paths(initial, edits, src['final'])
    need(bool(model) and len(path_rows) == edit_permutations and all(len(v) == 1 for v in present.values()), 'bounded state version family')
    raw_versions = {k: next(iter(v)) for k,v in present.items()}
    need(len({v.encode('utf-8') for v in raw_versions.values()}) == len(raw_versions), 'numerically labeled masks need byte-distinct versions')
    admitted = {'V':[], 'VR_linesOnly':[], 'VR':[], 'VRF':[]}
    for tail in permutations(LABELS[1:]):
        seq = ('W',)+tail
        value = abstract(seq, model, payload, vectors)
        if value is None:
            continue
        out = (seq, *value)
        admitted['V'].append(out)
        if value[3]:
            admitted['VR_linesOnly'].append(out)
        if value[2]:
            admitted['VR'].append(out)
            if value[4]:
                admitted['VRF'].append(out)
    primary = abstract(LABELS, model, payload, vectors)
    need(primary and primary[2] and primary[4], 'displayed selected order must be admitted')
    actual_masks, *_ = primary
    controls = check_controls(raw_lines, rows, model, payload, vectors, command, expected)
    need(all(controls.values()), ('failed controls', [k for k,v in controls.items() if not v]))
    return {
        'sources': {'pinned_public_git_objects':len(src.items), 'scope_terms':scope(src), 'jsonl_bytes':len(raw), 'rows':len(rows),
                    'paired_singletons':len(calls), 'tool_classes':dict(Counter(v[0] for v in calls.values())), 'read_first_line':payload[0],
                    'read_last_numbered_line':payload[0]+len(payload[1])-1, 'read_terminal_empty_numbered_line':payload[1][-1]=='',
                    'read_has_EOF':payload[2], 'tool_version_target_selected_blocks':9,
                    'same_literal_test_command_count':len(vectors), 'selected_printed_exit_zero_count':len(vectors)},
        'historical_display': {'selected_order':list(LABELS),'selected_call_positions':LINES,
                               'sample_test_tuple_order':list(TESTS),'expected_three_values':list(expected),
                               'printed_vectors':{k:['Yes' if x else 'No' for x in vectors[k]] for k in TESTS},'conditional_test_masks':list(actual_masks)},
        'local_block_order': {'nine_block_permutations':math.factorial(len(LABELS)), 'ordered_after_model_write':math.factorial(len(LABELS)-1),
                              'archive_hash_preserves_physical_order':True, 'isolated_selected_model_does_not_bind_runtime':True},
        'version_space': {'edit_permutations':path_rows, 'all_path_valid_with_same_terminal':len(model), 'byte_versions':len(raw_versions),
                          'read_matches_line_masks':[k for k,v in raw_versions.items() if align_read(v,payload,False)],
                          'read_matches_eof_masks':[k for k,v in raw_versions.items() if align_read(v,payload,True)],
                          'intermediate_bytes':{str(k):len(v.encode('utf-8')) for k,v in raw_versions.items()}},
        'support':{key:summarize(pool, actual_masks) for key,pool in admitted.items()},
        'ordered_edge_pool': {'actual_selected_adjacent_edges':pair_names(255),
                              'profiles':{k:prove(admitted[k],actual_masks) for k in ('V','VR','VRF')}},
        'controls':controls,
    }


def main():
    arg = argparse.ArgumentParser(description=__doc__)
    arg.add_argument('--repo', type=Path, default=Path('.'))
    arg.add_argument('--manifest', type=Path, default=Path(__file__).with_name('pins.json'))
    a = arg.parse_args()
    try:
        out = project(Source(a.repo,a.manifest))
    except (ValueError, KeyError, TypeError, UnicodeError, OSError, subprocess.SubprocessError) as exc:
        print('projection refused: '+type(exc).__name__+': '+str(exc), file=sys.stderr)
        return 2
    print(json.dumps(out, sort_keys=True, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
