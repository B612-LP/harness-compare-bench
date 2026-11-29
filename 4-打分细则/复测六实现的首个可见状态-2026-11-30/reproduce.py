#!/usr/bin/env python3
"""Read only fixed public Git objects; reconstruct visible file lines, not runtime state."""
import argparse
import ast
import hashlib
import itertools
import json
import re
import subprocess
from collections import Counter
from pathlib import Path

CASES = ('bowling', 'dominoes', 'forth', 'poker', 'pov', 'zipper')
READ_PREFIX = 'inputs/exercises/'
COMPACT_BATCH = 'r1030-formal-a1'
LIST_SHA = (
    '1f491751f641e4246a8b5fc94aa709a0c9c1443a5d480ad5d92cdeb64edc0787',
    '22112c8279ced296c7457ab9aff60a93a2a4090c7ee6b0e21973f6c43165b8b0',
    '0834293e9510255a2251855f3543f48588147b6067e65a4a665ed0d7d42f29b9',
)
CAT_SHA = {
    2: 'b5b28d8d85b0ca5f693f4c70a47b18ccbb905c3242a6adc41480ebeb3cb13261',
    3: 'a85328f5c5ab8a9a535747f21e0a04943a03edafa08494e1d6ce43ff8318b2fb',
}
CAT_ORDER = {2: ('forth', 'poker', 'dominoes', 'bowling', 'zipper', 'pov'), 3: CASES}
MARKER = re.compile(r'^===== ([a-z]+) (README|skeleton) =====\n', re.MULTILINE)
PIN_SHA = 'c42761edcd5fb92b107b19bc655cd8872da0a2d7174784d3967f3a68a18de43b'


def need(bool_value, what):
    if not bool_value:
        raise ValueError(what)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def no_dup(items):
    d = {}
    for key, value in items:
        need(key not in d, 'duplicate JSON key')
        d[key] = value
    return d


def invalid(value):
    raise ValueError('constant outside JSON')


def strict(data):
    return json.loads(data, object_pairs_hook=no_dup, parse_constant=invalid)


def fixed(repo, pin_path):
    raw = pin_path.read_bytes()
    need(sha(raw) == PIN_SHA, 'manifest pin')
    pins = strict(raw)
    files = pins['files']
    expected = ({f'r{j}-{n}' for j in range(1, 4) for n in ('stdout', 'meta', 'checker')}
                | {f'fixture-{n}' for n in CASES} | {'old_evidence', 'checker_source', 'batch'})
    need(set(files) == expected and len(files) == 18 and len({x['oid'] for x in files.values()}) == 16,
         'manifest domains')
    def git(*args):
        return subprocess.check_output(['git', '-C', str(repo), *args], timeout=10)
    blobs = {}
    for k, rec in files.items():
        oid = git('rev-parse', f"{pins['commit']}:{rec['path']}").strip().decode('ascii')
        need(oid == rec['oid'], 'coordinate mismatch')
        buf = git('cat-file', 'blob', oid)
        need(len(buf) == rec['bytes'] and sha(buf) == rec['sha256'], 'byte mismatch')
        blobs[k] = buf
    return blobs


def targets(kind):
    return {f'{READ_PREFIX}{c}/{c}{kind}.py': c for c in CASES}


def prefix(tape, max_index):
    need(tape[0]['type'] == 'session' and type(tape[0]['sessionId']) is str and tape[0]['sessionId'], 'session')
    cwd = tape[0]['cwd']
    need(type(cwd) is str and cwd.startswith('/') and '\n' not in cwd and not cwd.endswith('/'), 'cwd shape')
    need(sum(a['type'] == 'session' for a in tape) == 1, 'session scope')
    start = [a for a in tape if a.get('phase') == 'turn_start']
    end = [a for a in tape if a.get('phase') == 'turn_end']
    need(len(start) == len(end) == 1 and tape[1] == start[0] and start[0]['turn'] == end[0]['turn'], 'turn scope')
    turn = start[0]['turn']
    step, previous = None, None
    calls, paired, pending, settled = {}, {}, {}, set()
    for i, row in enumerate(tape[2:max_index+1], 2):
        typ = row['type']
        if typ == 'status':
            n = row.get('step')
            need(row['turn'] == turn and type(n) is int, 'step coordinate')
            if row.get('phase') == 'step_start':
                need(step is None and (previous is None or n > previous), 'step start')
                step = n
            elif row.get('phase') == 'step_end':
                need(step == n and not pending, 'step incomplete')
                step, previous = None, n
            else:
                raise ValueError('unsupported phase')
        elif typ == 'tool_call':
            tok = row['callId']
            need(step is not None and type(tok) is str and bool(tok) and tok not in settled and tok not in pending,
                 'call coordinate')
            need(type(row['input']) is dict, 'call arguments')
            calls[i] = row
            pending[tok] = i
        elif typ == 'tool_result':
            tok = row['callId']
            need(step is not None and type(tok) is str and tok in pending, 'result coordinate')
            pos = pending.pop(tok)
            settled.add(tok)
            paired[pos] = (i, row)
        else:
            need(typ == 'thinking' and step is not None, 'unexpected prefix event')
    need(step is None and not pending and calls.keys() == paired.keys(), 'prefix seal')
    return cwd, calls, paired


def good_result(result):
    need(result.get('status') == 'completed' and type(result.get('result')) is str, 'result unqualified')
    return result['result']


def logical_lines(raw):
    need(type(raw) is bytes and raw.endswith(b'\n') and b'\r' not in raw, 'fragment LF profile')
    return tuple(raw[:-1].split(b'\n'))


def projected_read(result, target, cwd):
    text = good_result(result)
    ls = text.split('\n')
    need(len(ls) >= 7 and '\r' not in text, 'Read framing')
    need(ls[:3] == [f'<path>{cwd}/{target}</path>', '<type>file</type>', '<content>'], 'Read path/header')
    end = re.fullmatch(r'\(End of file - total ([1-9][0-9]*) lines\)', ls[-2])
    need(ls[-3] == '' and ls[-1] == '</content>' and end is not None, 'Read EOF')
    rows = ls[3:-3]
    need(len(rows) == int(end[1]), 'Read count')
    out = []
    for n, line in enumerate(rows, 1):
        p = f'{n}: '
        need(line.startswith(p), 'Read ordinal')
        out.append(line[len(p):].encode('utf-8'))
    return tuple(out)


def read_call(row, result, cwd, allowed):
    need(row.get('tool') == 'read' and set(row['input']) == {'file_path'}, 'Read selected page')
    target = row['input']['file_path']
    need(type(target) is str and target in allowed, 'Read call path')
    return allowed[target], projected_read(result, target, cwd)


def cat_fragments(result, order):
    text = good_result(result)
    marks = list(MARKER.finditer(text))
    want = [(c, kind) for c in order for kind in ('README', 'skeleton')]
    need('\r' not in text and [m.groups() for m in marks] == want and marks[0].start() == 0,
         'cat marker coverage')
    out = {}
    for j, (m, (c, kind)) in enumerate(zip(marks, want)):
        boundary = 'next_marker' if j + 1 < len(marks) else 'response_end'
        t = text[m.end():marks[j+1].start() if j+1 < len(marks) else len(text)].encode('utf-8')
        ls = logical_lines(t)
        if kind == 'skeleton':
            out[c] = (ls, t, boundary)
    return out


def project(tape, n):
    cwd, calls, paired = prefix(tape, 36 if n == 1 else 11)
    need(list(calls) == ([4, *range(9, 15), *range(24, 30)] if n == 1 else [4, 9]), 'prefix set')
    ls = calls[4]
    need(ls.get('tool') == 'bash' and sha(ls['input']['command'].encode()) == LIST_SHA[n-1], 'list prefix')
    need(paired[4][0] == 5, 'list return')
    good_result(paired[4][1])
    state = {}
    if n == 1:
        seen = set()
        choices = {'': targets(''), '_test': targets('_test')}
        for group, returns in ((range(9,15), range(15,21)), (range(24,30), range(30,36))):
            for pos in group:
                rpos, event = paired[pos]
                need(rpos in returns, 'Read result range')
                file_path = calls[pos]['input'].get('file_path')
                need(type(file_path) is str and file_path not in seen, 'Read path uniqueness')
                suffix = next((s for s,m in choices.items() if file_path in m), None)
                need(suffix is not None, 'Read admitted target')
                case, lines = read_call(calls[pos], event, cwd, choices[suffix])
                seen.add(file_path)
                if suffix == '':
                    state[case] = (lines, None, 'numbered_reported_eof')
        need(seen == set(choices['']) | set(choices['_test']), 'Read target coverage')
    else:
        cc = calls[9]
        need(cc['tool'] == 'bash' and sha(cc['input']['command'].encode()) == CAT_SHA[n] and paired[9][0] == 10,
             'cat literal profile')
        state = cat_fragments(paired[9][1], CAT_ORDER[n])
    return state, (cwd, calls, paired)


def compare(a, b):
    if a == b:
        return 'equal'
    if len(a) == len(b):
        return 'same_length_different_rows'
    if len(a) < len(b) and b[:len(a)] == a:
        return 'append_rows'
    if len(a) > len(b) and a[:len(b)] == b:
        return 'remove_tail_rows'
    return 'different_rows_and_length'


def meta_check(meta, fixtures):
    need(meta['batch'] == COMPACT_BATCH and meta['case'] == 'exercism-py-6' and meta['product'] == 'dsh', 'meta scope')
    inputs = {}
    mapping = targets('')
    for r in meta['inputs']:
        p = r['path']
        if p in mapping:
            need(p not in inputs, 'duplicate manifest target')
            inputs[p] = r
    need(set(inputs) == set(mapping), 'fixture manifest')
    for p, c in mapping.items():
        need(inputs[p]['bytes'] == len(fixtures[c]) and inputs[p]['sha256'] == sha(fixtures[c]), 'nominal binding')
    return len(inputs)


def judge_check(report):
    n = {r['id']: r for r in report['checks']}
    need(len(n) == len(report['checks']) and n.keys() == {'input_integrity', *CASES}, 'historical check scope')
    guard = n['input_integrity']
    need(report['case'] == 'exercism-py-6' and report['checker_version'] == '1.1', 'historical check identity')
    need(guard['pass'] is True and guard['note'] == '运行目录内官方测试文件与 canonical 一致', 'guard receipt')
    need(all(r['pass'] is True for r in n.values()) and report['reward'] == 1 and report['weighted'] == 100,
         'historical pass rows')
    return {'tests_guard_receipted': True, 'exercise_pass': 6, 'weighted': 100, 'reward': 1}


def checker_shape(src):
    t = ast.parse(src.decode('utf-8'))
    f = next(x for x in t.body if isinstance(x, ast.FunctionDef) and x.name == 'check_run_inputs')
    strings = {x.value for x in ast.walk(f) if isinstance(x, ast.Constant) and type(x.value) is str}
    need('exercises/{}/{}_test.py' in strings and 'exercises/{}/{}.py' not in strings, 'guard subject')
    need('{}.py' in {x.value for x in ast.walk(t) if isinstance(x, ast.Constant) and type(x.value) is str},
         'separate implementation naming')
    return {'guard_axis': 'staged_canonical_tests', 'implementation_axis': 'separate'}


def rejected(fn, *args):
    try:
        fn(*args)
    except ValueError:
        return True
    return False


def changed(v):
    need(bool(v) and v[0] < 128, 'counterexample point')
    return bytes([65 if v[0] != 65 else 66]) + v[1:]


def controls(samples):
    cwd, cs, ps = samples[0]
    tc, tr = cs[24], ps[24][1]
    target = tc['input']['file_path']
    read_text = tr['result']
    numbered = read_text.split('\n')
    before = projected_read(tr, target, cwd)
    def redefine_line(pos, val):
        copy = numbered.copy()
        copy[pos] = val
        return dict(tr, result='\n'.join(copy))
    wrong_ordinal = redefine_line(3, '2: ' + numbered[3][3:])
    white = redefine_line(3, numbered[3] + ' ')
    wrong_letter = redefine_line(3, '1: ' + changed(before[0]).decode('utf-8'))
    cq = samples[1][2][9][1]
    order = CAT_ORDER[2]
    text = cq['result']
    match = list(MARKER.finditer(text))
    q = next(m.end() for m in match if m[2] == 'skeleton')
    group = cat_fragments(cq, order)
    m = order[0]
    def cat_new(s):
        return dict(cq, result=s)
    result = {
        'read_bad_ordinal_rejected': rejected(projected_read, wrong_ordinal, target, cwd),
        'read_no_eof_rejected': rejected(projected_read, redefine_line(-2, ''), target, cwd),
        'read_other_path_rejected': rejected(projected_read, redefine_line(0, numbered[0].replace(cwd, cwd+'x', 1)), target, cwd),
        'read_offset_rejected': rejected(read_call, dict(tc, input=dict(tc['input'], offset=1)), tr, cwd, targets('')),
        'read_equal_length_edit_diff': len(wrong_letter['result'].encode()) == len(read_text.encode())
             and projected_read(wrong_letter, target, cwd) != before,
        'read_internal_whitespace_diff': projected_read(white, target, cwd) != before,
        'cat_crlf_rejected': rejected(cat_fragments, cat_new(text.replace('\n', '\r\n')), order),
        'cat_missing_marker_rejected': rejected(cat_fragments, cat_new(text[match[0].end():]), order),
        'cat_extra_marker_rejected': rejected(cat_fragments, cat_new(text[:match[0].end()]+match[0][0]+text[match[0].end():]), order),
        'cat_no_trailing_lf_rejected': rejected(cat_fragments, cat_new(text[:-1]), order),
        'cat_changed_role_rejected': rejected(cat_fragments, cat_new(text.replace(match[0][0], match[0][0].replace('README','skeleton'),1)), order),
        'cat_equal_length_edit_diff': len(changed(text[q].encode())) == len(text[q].encode())
             and cat_fragments(cat_new(text[:q]+changed(text[q].encode()).decode()+text[q+1:]), order)[m][0] != group[m][0],
        'cat_blank_line_retained': cat_fragments(cat_new(text[:q]+'\n'+text[q:]), order)[m][0] == (b'', *group[m][0]),
        'read_shape_two_physical_lf_candidates': len({sha(b'\n'.join(before)+tail) for tail in (b'', b'\n')}) == 2
             and tuple((b'\n'.join(before)+b'\n')[:-1].split(b'\n')) == tuple(b'\n'.join(before).split(b'\n')) == before,
    }
    need(all(result.values()), 'counterexample did not meet clause')
    return result


def run(repo, manifest):
    b = fixed(repo, manifest)
    tapes = [[strict(line) for line in b[f'r{j}-stdout'].decode().split('\n') if line != ''] for j in (1, 2, 3)]
    need(all(raw.endswith(b'\n') and b'\n\n' not in raw and b'\r' not in raw for raw in
             [b[f'r{j}-stdout'] for j in (1, 2, 3)]), 'JSONL raw profile')
    states, prefixes = zip(*(project(a,j) for j,a in enumerate(tapes,1)))
    fixtures = {c: b[f'fixture-{c}'] for c in CASES}
    canon = {c: logical_lines(v) for c, v in fixtures.items()}
    n_manifest = [meta_check(strict(b[f'r{j}-meta']), fixtures) for j in (1,2,3)]
    old = strict(b['old_evidence'])
    comparisons = []
    for j,k in itertools.combinations(range(3),2):
        x, y = states[j], states[k]
        row = {c: compare(x[c][0],y[c][0]) for c in CASES}
        frag_equal = {c: x[c][1] == y[c][1] if x[c][1] is not None and y[c][1] is not None else None for c in CASES}
        comparisons.append({'slots':[j+1,k+1], 'classes':row, 'tally':dict(Counter(row.values())),
                            'capture_fragment_bytes_equal':frag_equal})
    old_agreement = [old['slots'][j-2]['observed'] == {'bytes':len(states[j-1]['dominoes'][1]),
                          'sha256':sha(states[j-1]['dominoes'][1])} for j in (2,3)]
    out = {'schema':'exercise-first-public-line-view-v1', 'paths':18, 'blobs':16, 'slot_rows':[],
           'prior_dominoes_slice_agreement':old_agreement, 'comparison': comparisons,
           'checker_static':checker_shape(b['checker_source']), 'controls':controls(prefixes)}
    for j, (a, s) in enumerate(zip(tapes, states),1):
        out['slot_rows'].append({'slot':j, 'rows':len(a),
            'manifest_canonical_matches':n_manifest[j-1], 'historical_ticket':judge_check(strict(b[f'r{j}-checker'])),
            'files':{c:{'lines':len(s[c][0]), 'fixture_lines':len(canon[c]), 'same_fixture_lines':s[c][0] == canon[c],
                        'capture_fragment_bytes':len(s[c][1]) if s[c][1] is not None else None,
                        'evidence_boundary':s[c][2]} for c in CASES}})
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--manifest', type=Path, default=Path(__file__).with_name('pins.json'))
    p = parser.parse_args()
    print(json.dumps(run(p.root, p.manifest), ensure_ascii=False, sort_keys=True, indent=2))


if __name__ == '__main__':
    main()
