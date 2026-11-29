#!/usr/bin/env python3
"""Offline comparison of pinned public rollout surfaces; no payload is emitted or executed."""
import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass
from hashlib import sha256
from itertools import combinations, permutations, product
import json
from pathlib import Path
import re
import subprocess

STATES = ('eq', 'ne', 'unknown')
FACES = ('F', 'V', 'P')
MARK = ('exact-bound-workdir',)
FULL = re.compile(r'\AChunk ID: [^\r\n]+\nWall time: [0-9]+(?:\.[0-9]+)? seconds\nProcess exited with code (-?(?:0|[1-9][0-9]*))\nOriginal token count: (0|[1-9][0-9]*)\nOutput:\n')
SHORT = re.compile(r'\AWall time: [0-9]+(?:\.[0-9]+)? seconds\nOutput:\n')


@dataclass(frozen=True)
class Number:
    lexeme: str


def object_pairs(pairs):
    obj = {}
    for k, v in pairs:
        if k in obj:
            raise ValueError('duplicate JSON key')
        obj[k] = v
    return obj


def no_constant(_):
    raise ValueError('non-JSON number')


def strict(raw, exact_numbers=False):
    numbers = {'parse_int': Number, 'parse_float': Number} if exact_numbers else {}
    value = json.loads(raw, object_pairs_hook=object_pairs, parse_constant=no_constant, **numbers)

    def legal(x):
        if type(x) is str:
            x.encode('utf-8', 'strict')
        elif type(x) is list:
            for v in x:
                legal(v)
        elif type(x) is dict:
            for k, v in x.items():
                legal(k)
                legal(v)
    legal(value)
    return value


def git(repo, *args):
    return subprocess.check_output(['git', '-C', str(repo), *args], timeout=8)


def fixed(repo, manifest):
    rev = manifest['commit']
    entries = manifest['objects']
    if not isinstance(rev, str) or not re.fullmatch('[0-9a-f]{40}', rev) or len(entries) != 13:
        raise ValueError('manifest shape')
    if git(repo, 'rev-parse', rev + '^{commit}').decode().strip() != rev:
        raise ValueError('commit mismatch')
    got = defaultdict(lambda: defaultdict(list)); seen = set(); oids = set()
    for x in entries:
        path = x['path']; oid = x['oid']; label = x['label']; r = x['rep']; kind = x['kind']
        case = {'Q2': 'dabstep-payments-10', 'Q3': 'exercism-py-6'}[label]
        if type(r) is not int or r not in {1, 2, 3} or x['case'] != case:
            raise ValueError('manifest coordinate')
        scope = f'3-表现现场/r1030-formal-a1/runs/codex__{case}' if r == 1 else f'3-表现现场/r1031-variance-n3/codex/runs/codex__{case}__r{r}'
        legal = ((kind == 'meta' and path == scope + '/meta.json') or
                 (kind == 'tape' and re.fullmatch(re.escape(scope) + r'/agent-session/rollout-[0-9a-fT-]+\.jsonl', path)))
        if not legal or path in seen or oid in oids or not re.fullmatch('[0-9a-f]{40}', oid):
            raise ValueError('manifest entry')
        expected = f'100644 blob {oid}\t{path}'.encode() + b'\0'
        if git(repo, 'ls-tree', '--full-tree', '-z', rev, '--', path) != expected:
            raise ValueError('Git path/OID')
        data = git(repo, 'cat-file', 'blob', oid)
        if len(data) != x['bytes'] or sha256(data).hexdigest() != x['sha256']:
            raise ValueError('pinned bytes')
        seen.add(path); oids.add(oid)
        got[(label, r)][kind].append(data)
    return got


def objkey(o, field):
    v = o.get(field)
    return v if type(v) is str and v else None


def raw_records(raw):
    lines = raw.decode('utf-8', 'strict').split('\n')
    if lines and lines[-1] == '':
        lines.pop()
    records = [strict(x) for x in lines]
    if any(type(r) is not dict or type(r.get('payload')) is not dict or type(r.get('type')) is not str for r in records):
        raise ValueError('rollout record shape')
    return records


def admit(material, label, r):
    candidates = material['tape']; metas = material['meta']
    if len(metas) != 1 or len(candidates) != (2 if label == 'Q2' and r == 1 else 1):
        raise ValueError('inventory')
    m = strict(metas[0].decode('utf-8', 'strict'))
    case = {'Q2': 'dabstep-payments-10', 'Q3': 'exercism-py-6'}[label]
    if (m['batch'], m['product'], m['case'], m.get('rep', 1 if r == 1 else None)) != (('r1030-formal-a1' if r == 1 else 'r1031-variance-n3'), 'codex', case, r):
        raise ValueError('meta binding')
    workspace = objkey(m, 'workspace')
    if workspace is None:
        raise ValueError('meta workdir')
    chosen = []
    for data in candidates:
        rows = raw_records(data)
        sess = [(i, e['payload']) for i, e in enumerate(rows) if e['type'] == 'session_meta']
        if len(sess) != 1 or not objkey(sess[0][1], 'cwd'):
            raise ValueError('root candidate identity')
        if sess[0][1]['cwd'] == workspace:
            chosen.append((sess[0][0], rows))
    if len(chosen) != 1:
        raise ValueError('unique route')
    start_meta, rows = chosen[0]
    endpoints = [(i, p) for i, e in enumerate(rows) if e['type'] == 'event_msg' and (p := e['payload']).get('type') in {'task_started', 'task_complete', 'turn_aborted'}]
    if len(endpoints) != 2:
        raise ValueError('unique root pair')
    (left, a), (right, b) = endpoints
    key = objkey(a, 'root_turn_id')
    if a['type'] != 'task_started' or b['type'] != 'task_complete' or not start_meta < left < right or not key or key != objkey(b, 'root_turn_id') or key != objkey(a, 'turn_id') or key != objkey(b, 'turn_id'):
        raise ValueError('root order / identity')
    return workspace, rows, left, right, len(candidates) - 1


def typed(x):
    t = type(x)
    if t is dict:
        return ('object', tuple((k, typed(v)) for k, v in sorted(x.items())))
    if t is list:
        return ('array', tuple(typed(v) for v in x))
    if t is Number:
        return ('number', x.lexeme)
    if t is str:
        return ('string', x)
    if t is bool:
        return ('bool', x)
    if x is None:
        return ('null',)
    raise ValueError('untyped argument')


def signatures(name, arguments, workspace):
    if type(name) is not str or not name or type(arguments) is not str:
        raise ValueError('call fields')
    a = strict(arguments, exact_numbers=True)
    if type(a) is not dict:
        raise ValueError('nonobject argument')
    pairs = [(k, typed(x)) for k, x in sorted(a.items())]
    normalized = [(k, MARK if k == 'workdir' and type(a[k]) is str and a[k] == workspace else v) for k, v in pairs]
    return (name, tuple(pairs)), (name, tuple(normalized))


def faces(output):
    if type(output) is not str:
        return ((None, None, None), 'nontext_or_missing')
    m = FULL.match(output)
    if m:
        body = output[m.end():]
        return ((output, ('full', m.group(1), m.group(2), body), body), 'full')
    m = SHORT.match(output)
    if m:
        body = output[m.end():]
        return ((output, ('short', body), body), 'short')
    return ((output, None, None), 'unrecognized')


def slot(material, label, r):
    workspace, rows, left, right, skipped = admit(material, label, r)
    categories = {'function_call', 'function_call_output', 'custom_tool_call', 'custom_tool_call_output', 'web_search_call', 'mcp_tool_call', 'local_shell_call'}
    summary = Counter({'candidates_excluded': skipped})
    calls = defaultdict(list); results = defaultdict(list)
    for i, row in enumerate(rows):
        p = row['payload']; t = p.get('type')
        if row['type'] != 'response_item' or t not in categories:
            continue
        if not left < i < right:
            summary['out_of_root'] += 1
        elif t not in {'function_call', 'function_call_output'}:
            summary['unsupported_tool_kind'] += 1
        else:
            side, index = ('call', calls) if t == 'function_call' else ('result', results)
            summary['observed_' + side] += 1
            k = objkey(p, 'call_id')
            if k is None:
                summary['malformed_' + side + '_key'] += 1
            else:
                index[k].append((i, p))
    summary.update({'orphan_result_records': sum(len(v) for k, v in results.items() if k not in calls)})
    inventory = []
    for k, call in calls.items():
        rr = results[k]
        if len(call) != 1:
            summary['duplicate_call_records'] += len(call)
            continue
        i, p = call[0]
        try:
            pair = signatures(p.get('name'), p.get('arguments'), workspace)
        except (ValueError, TypeError):
            summary['invalid_arguments'] += 1
            continue
        text = None
        if not rr:
            summary['result_absent'] += 1
        elif len(rr) != 1:
            summary['result_ambiguous'] += 1
        elif rr[0][0] <= i:
            summary['result_before_call'] += 1
        else:
            summary['unique_bound_result'] += 1
            text = rr[0][1].get('output')
        surfaces, source_shape = faces(text)
        summary['output_' + source_shape] += 1
        summary['workspace_normalized'] += pair[0] != pair[1]
        summary['accepted_calls'] += 1
        inventory.append((k, pair, surfaces))
    for field in ('out_of_root','unsupported_tool_kind','observed_call','observed_result','malformed_call_key','malformed_result_key','orphan_result_records','duplicate_call_records','invalid_arguments','result_absent','result_ambiguous','result_before_call','unique_bound_result','output_full','output_short','output_unrecognized','output_nontext_or_missing','workspace_normalized','accepted_calls'):
        summary.setdefault(field, 0)
    return inventory, dict(summary)


def compare(a, b):
    return 'unknown' if a is None or b is None else ('eq' if a == b else 'ne')


def maximum(rows, pick):
    flip = {}

    def augment(i, seen):
        for j, s in enumerate(rows[i]):
            if j in seen or not pick(s):
                continue
            seen.add(j)
            if j not in flip or augment(flip[j], seen):
                flip[j] = i
                return True
        return False

    for i in range(len(rows)):
        augment(i, set())
    return len(flip)


def bounds(matrix):
    k = min(len(matrix), len(matrix[0]))
    return {s: [k - maximum(matrix, lambda v: v != s), maximum(matrix, lambda v: v == s)] for s in STATES}


def measure(left, right, s_i):
    l = defaultdict(list); r = defaultdict(list)
    for _, p, o in left:
        l[p[s_i]].append(o)
    for _, p, o in right:
        r[p[s_i]].append(o)
    overlap = set(l) & set(r)
    hist = Counter((len(l[k]), len(r[k])) for k in overlap)
    shapes = [{'left': m, 'right': n, 'groups': g} for (m, n), g in sorted(hist.items())]
    out = {f: {'possible_edges': dict.fromkeys(STATES, 0), 'one_by_one': dict.fromkeys(STATES, 0), 'max_pairings': {s: [0, 0] for s in STATES}} for f in FACES}
    for k in overlap:
        for i, face in enumerate(FACES):
            matrix = [[compare(a[i], b[i]) for b in r[k]] for a in l[k]]
            u = out[face]; g = bounds(matrix)
            for row in matrix:
                for s in row:
                    u['possible_edges'][s] += 1
            if len(matrix) == len(matrix[0]) == 1:
                u['one_by_one'][matrix[0][0]] += 1
            for v in STATES:
                u['max_pairings'][v][0] += g[v][0]; u['max_pairings'][v][1] += g[v][1]
    maximum_pairs = sum(min(len(l[k]), len(r[k])) for k in overlap)
    return {'shared_signatures': len(overlap), 'shapes': shapes, 'candidate_edges': sum(len(l[k])*len(r[k]) for k in overlap),
            'covered': [sum(len(l[k]) for k in overlap), sum(len(r[k]) for k in overlap)],
            'uncovered': [len(left) - sum(len(l[k]) for k in overlap), len(right) - sum(len(r[k]) for k in overlap)],
            'maximum_candidate_pair_count': maximum_pairs,
            'unassigned_at_maximum': [len(left)-maximum_pairs,len(right)-maximum_pairs], 'faces': out}


def all_matchings(m, n):
    k = min(m, n)
    for ls in combinations(range(m), k):
        for rs in permutations(range(n), k):
            yield tuple(zip(ls, rs))


def controls():
    a = signatures('t','{"workdir":"/left","n":1,"nested":{"workdir":"/same"}}','/left')
    b = signatures('t','{"nested":{"workdir":"/same"},"n":1,"workdir":"/left"}','/left')
    c = signatures('t','{"nested":{"workdir":"/same"},"n":1,"workdir":"/right"}','/right')
    d = signatures('t','{"nested":{"workdir":"/same"},"n":1.0,"workdir":"/left"}','/left')
    e = signatures('t','{"nested":{"workdir":"/same"},"n":1,"workdir":"/right/"}','/right')
    f = signatures('t','{"nested":{"workdir":"/right"},"n":1,"workdir":"/right"}','/right')
    ca = signatures('t','{"cmd":"x /left","workdir":"/left"}','/left')
    cb = signatures('t','{"cmd":"x /right","workdir":"/right"}','/right')
    try:
        signatures('t','{"x":1,"x":1}','/left')
    except ValueError:
        dup = True
    else:
        dup = False
    base = 'Chunk ID: A\nWall time: 0.1 seconds\nProcess exited with code 0\nOriginal token count: 0\nOutput:\n'
    nonce = base.replace('ID: A','ID: B').replace('0.1','0.2')
    ex = nonce.replace('code 0','code 1')
    prefix = 'Wall time: 0 seconds\nOutput:\n'
    def states(x, y):
        return [compare(c, d) for c, d in zip(faces(x)[0], faces(y)[0])]
    proof = {'object_order': a == b, 'only_root_token': a[0] != c[0] and a[1] == c[1], 'numeric_lexeme': a[1] != d[1],
             'root_trailing_slash': a[1] != e[1], 'nested_unchanged': a[1] != f[1], 'cmd_unchanged': ca[1] != cb[1], 'duplicate_rejected': dup,
             'nonce_wall_only': states(base,nonce), 'wrapper_exit_only': states(nonce,ex), 'header_form_only': states(prefix,base),
             'late_label_not_admitted': states('unrecognized\nOutput:\n',base), 'empty_vs_missing': states(base,None),
             'last_lf': states(base,base+'\n'), 'duplicate_same_signature_bounds': bounds([['eq','ne'],['ne','eq']])}
    expected = {'object_order': True, 'only_root_token': True, 'numeric_lexeme': True, 'root_trailing_slash': True, 'nested_unchanged': True, 'cmd_unchanged': True, 'duplicate_rejected': True,
                'nonce_wall_only':['ne','eq','eq'],'wrapper_exit_only':['ne','ne','eq'],'header_form_only':['ne','ne','eq'],
                'late_label_not_admitted':['ne','unknown','unknown'],'empty_vs_missing':['unknown','unknown','unknown'],
                'last_lf':['ne','ne','ne'],'duplicate_same_signature_bounds':{'eq':[0,2],'ne':[0,2],'unknown':[0,0]}}
    if proof != expected:
        raise ValueError('controls')
    count = 0
    for m in range(1,4):
        for n in range(1,4):
            match = tuple(all_matchings(m,n))
            for l in product((None, 's0', 's1'), repeat=m):
                for r in product((None, 's0', 's1'), repeat=n):
                    g = [[compare(a,b) for b in r] for a in l]
                    hist = [Counter(g[i][j] for i,j in pairs) for pairs in match]
                    expect = {s:[min(v[s] for v in hist), max(v[s] for v in hist)] for s in STATES}
                    if bounds(g) != expect:
                        raise ValueError('matching proof')
                    count += 1
    proof['synthetic_small_worlds'] = count
    return proof


def run(repo, pin):
    raw = pin.read_bytes()
    if sha256(raw).hexdigest() != '2249eef3d7bb694ed149a8a5375f8dcef428d08f4dc6341a7043d82c5e21ff24':
        raise ValueError('manifest pin')
    manifest = strict(raw.decode('utf-8'))
    material = fixed(repo, manifest)
    names = tuple((q,r) for q in ('Q2','Q3') for r in (1,2,3))
    if set(material) != set(names):
        raise ValueError('slot roster')
    records = {}; slots = []
    for q, r in names:
        inventory, counts = slot(material[(q,r)], q, r)
        records[(q,r)] = inventory
        slots.append({'case':q, 'rep':r, **counts})
    comparisons = []
    for q in ('Q2','Q3'):
        for i, j in combinations((1,2,3), 2):
            l, r = records[q,i], records[q,j]
            comparisons.append({'case':q, 'left_rep':i, 'right_rep':j, 'shared_raw_keys':len({a[0] for a in l} & {a[0] for a in r}),
                                'S0':measure(l,r,0), 'S1':measure(l,r,1)})
    return {'commit':manifest['commit'], 'pinned_paths':len(manifest['objects']), 'slots':slots, 'comparisons':comparisons,'controls':controls()}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--root', type=Path, required=True)
    p.add_argument('--pins', type=Path, default=Path(__file__).with_name('pins.json'))
    args = p.parse_args()
    print(json.dumps(run(args.root, args.pins), indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
