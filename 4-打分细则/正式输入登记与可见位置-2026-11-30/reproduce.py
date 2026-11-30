#!/usr/bin/env python3
"""Offline fixed-Git public trace projection. Historical text is data, never executed."""
import argparse
from collections import Counter, defaultdict
from copy import deepcopy
from dataclasses import dataclass
from hashlib import sha256
import json
from pathlib import Path
import re
import subprocess
import sys


COMMIT = '6149f5e7af79a4a421dcff271747c8d4c2d391b7'
PINS_SHA = '505d74cdbb42dd7232cf5e1bd155d66ba6d83d5a4493547e1f4ec9707db0541f'
BASE = '3-表现现场/r1030-formal-a1'
SUPPORT = ('4-打分细则/正式工具跨度的重叠边界-2026-11-30/projection.json',
           '4-打分细则/正式根窗的日期标签与归属-2026-11-30/README.md',
           '5-评测报告/正式判卷输入守卫的范围-2026-11-30/README.md')
CASES = {'bird-ca-schools-15': 4, 'dabstep-payments-10': 7, 'exercism-py-6': 19,
         'lcb-recent-hard-4': 1, 'tb-cargo-plan': 7}
ARMS = ('codex', 'dsh')
CAP = 2**20
ENV = {'PATH': '/usr/bin:/bin:/opt/homebrew/bin:/usr/local/bin', 'LC_ALL': 'C',
       'GIT_NO_LAZY_FETCH': '1', 'GIT_NO_REPLACE_OBJECTS': '1', 'GIT_ALLOW_PROTOCOL': '',
       'GIT_TERMINAL_PROMPT': '0', 'GIT_CONFIG_NOSYSTEM': '1', 'GIT_CONFIG_GLOBAL': '/dev/null'}
HEX = re.compile(r'[a-f0-9]{40}')
HEX256 = re.compile(r'[a-f0-9]{64}')


class Refusal(ValueError):
    def __init__(self, label, safe_detail=None):
        super().__init__(label)
        self.safe_detail = safe_detail


def need(ok, label):
    if not ok:
        raise Refusal(label)


def one(items, label):
    need(len(items) == 1, label)
    return items[0]


def obj(pairs):
    out = {}
    for k, v in pairs:
        need(k not in out, 'duplicate_json_key')
        out[k] = v
    return out


def bad_number(_value):
    raise Refusal('nonfinite_json')


def parse(data):
    if type(data) is bytes:
        data = data.decode('utf-8', 'strict')
    return json.loads(data, object_pairs_hook=obj, parse_constant=bad_number)


def jobject(data):
    v = parse(data)
    need(type(v) is dict, 'json_object_required')
    return v


def jsonl(raw):
    lines = raw.split(b'\n')
    if lines[-1] == b'':
        lines.pop()
    need(bool(lines) and all(lines), 'jsonl_record_boundary')
    return [jobject(line) for line in lines]


def digest(raw):
    return sha256(raw).hexdigest()


def s(v):
    return type(v) is str and bool(v)


def num(v):
    return type(v) is int and v >= 0


def m(v):
    return v if type(v) is dict else {}


def call(args, value=None):
    r = subprocess.run(args, input=value, capture_output=True, env=ENV, timeout=20)
    need(r.returncode == 0, 'local_fixed_object_command_failed')
    return r.stdout


def fixed(repo, pinpath):
    pin = pinpath.read_bytes()
    need(digest(pin) == PINS_SHA, 'sealed_pins_sha256')
    spec = jobject(pin)
    need(spec['commit'] == COMMIT and spec['schema'] == 'formal-input-visible-positions/pins-v1', 'pin_scope')
    git = lambda *argv: call(['git', '-C', str(repo), *argv])
    need(git('cat-file', '-t', COMMIT) == b'commit\n', 'fixed_commit_unavailable')
    input_roots = tuple(f'2-用例/{case}/inputs/' for case in CASES)
    tree = {}
    for rec in git('ls-tree', '-r', '-z', '--full-tree', COMMIT, BASE, *SUPPORT, *[r[:-1] for r in input_roots]).split(b'\0')[:-1]:
        detail, kb = rec.split(b'\t', 1)
        mode, kind, oid = detail.decode('ascii').split(' ')
        tree[kb.decode('utf-8', 'strict')] = (mode, kind, oid)
    raw, meta, excluded = {}, {}, set()
    for entry in spec['files'] + spec['eligible_tree_exclusions']:
        k, oid = entry['path'], entry['oid']
        is_input = k.startswith(input_roots)
        outside = entry.get('reason') == 'size_cap'
        need(k not in meta and HEX.fullmatch(oid) and (k.startswith(BASE + '/') or k in SUPPORT or is_input), 'pin_path_membership')
        need(tree.get(k) in (('100644', 'blob', oid), ('100755', 'blob', oid)), 'fixed_tree_blob')
        blob = git('cat-file', 'blob', oid)
        sha = digest(blob)
        need(len(blob) == entry['bytes'], 'fixed_blob_size')
        if outside:
            need(is_input and len(blob) > CAP, 'size_cap_exclusion')
            excluded.add(k)
        else:
            need(sha == entry['sha256'], 'fixed_blob_sha256')
            if is_input:
                need(len(blob) <= CAP and b'\0' not in blob, 'eligible_text_boundary')
                blob.decode('utf-8', 'strict')
            raw[k] = blob
        meta[k] = {'bytes': len(blob), 'sha256': sha}
    need({k for k in meta if k.startswith(input_roots)} == {k for k in tree if k.startswith(input_roots)}, 'input_tree_omission')
    need(sum(k.startswith(BASE + '/') or k in SUPPORT for k in raw) == spec['trace_paths'] == 33 and
         sum(k.startswith(input_roots) for k in raw) == spec['text_input_paths'] == 36 and len(excluded) == 2, 'fixed_inventory')
    return raw, meta, excluded


def strict_order(rows, name, label):
    seq = [r.get(name) for r in rows]
    need(all(num(v) for v in seq) and all(x < y for x, y in zip(seq, seq[1:])), label)


def p(row):
    return m(row.get('payload'))


def d(row):
    return m(row.get('data'))


def row_keys(arm):
    return ('function_call', 'function_call_output') if arm == 'codex' else ('tool/call', 'tool/result')


def bind_slot(raw, reg, arm, case, base):
    meta = jobject(raw[base + '/meta.json'])
    need((meta.get('batch'), meta.get('product'), meta.get('case'), meta.get('form')) ==
         ('r1030-formal-a1', arm, case, 'cli'), 'slot_register_meta')
    identity = m(m(reg.get('identity')).get('value'))
    need((identity.get('event_id'), identity.get('product'), identity.get('case_id'), identity.get('category'), identity.get('run_id')) ==
         (reg.get('event_id'), arm, case, 'product_run', meta.get('run_id')) and
         all(s(identity.get(k)) for k in ('event_id', 'run_id')), 'slot_identity_join')
    path = base + '/meta.json'
    ref = one([r for r in reg['sources'] if r['path'] == path], 'register_support_ref_count')
    need(ref['sha256'] == digest(raw[path]), 'register_support_ref_sha256')
    cwd = meta.get('workspace')
    need(s(cwd) and cwd.startswith('/') and cwd.endswith('/' + arm + '/' + case) and
         not any(ch in cwd for ch in '\r\n\0') and all(x not in ('', '.', '..') for x in cwd[1:].split('/')), 'slot_workspace_role')
    return cwd, meta


def choose_codex(candidates, cwd):
    exact = []
    for rank, rows in enumerate(candidates, 1):
        need(rows[0].get('type') == 'session_meta' and sum(r.get('type') == 'session_meta' for r in rows) == 1 and
             s(p(rows[0]).get('cwd')), 'codex_session_header')
        if p(rows[0])['cwd'] == cwd:
            exact.append(rank)
    return one(exact, 'codex_full_cwd_not_unique')


def codex_root(rows, cwd):
    need(choose_codex([rows], cwd) == 1, 'codex_wrong_cwd')
    strict_order(rows, 'ordinal', 'codex_ordinal_order')
    sid = p(rows[0]).get('session_id')
    need(s(sid), 'codex_session_identity')
    ends = [(i, p(row)) for i, row in enumerate(rows) if row.get('type') == 'event_msg' and
            p(row).get('type') in ('task_started', 'task_complete', 'turn_aborted')]
    need(len(ends) == 2, 'codex_root_endpoint_count')
    (a, first), (z, last) = ends
    key = first.get('root_turn_id')
    need(a > 0 and s(key) and first.get('type') == 'task_started' and last.get('type') == 'task_complete' and
         first.get('turn_id') == last.get('turn_id') == last.get('root_turn_id') == key, 'codex_closed_root_key')
    q, ctx = one([(i, p(row)) for i, row in enumerate(rows) if row.get('type') == 'turn_context'], 'codex_context_not_unique')
    need((ctx.get('turn_id'), ctx.get('root_turn_id'), ctx.get('cwd')) == (key, key, cwd) and a < q < z, 'codex_context_root_anchor')
    return a, q, z, key, sid


def dsh_root(rows, cwd):
    hdr = rows[0]
    need(hdr.get('type') == 'session' and type(hdr.get('version')) is int and hdr['version'] == 4 and hdr.get('cwd') == cwd and
         s(hdr.get('id')) and sum(row.get('type') == 'session' for row in rows) == 1, 'dsh_v4_full_cwd')
    strict_order(rows[1:], 'seq', 'dsh_seq_order')
    ends = [(i, row) for i, row in enumerate(rows) if row.get('type') in ('turn/start', 'turn/end')]
    need(len(ends) == 2, 'dsh_turn_endpoint_count')
    (a, first), (z, last) = ends
    turn = d(first).get('turn')
    need(first['type'] == 'turn/start' and last['type'] == 'turn/end' and num(turn) and
         num(d(last).get('turn')) and d(last)['turn'] == turn, 'dsh_closed_turn_key')
    active, step_start, laststep, windows = None, None, -1, {}
    for i, row in enumerate(rows):
        typ = row.get('type')
        if typ not in ('step/start', 'step/end'):
            continue
        rt, st = d(row).get('turn'), d(row).get('step')
        need(a < i < z and num(rt) and rt == turn and num(st), 'dsh_step_turn_key')
        if typ == 'step/start':
            need(active is None and st > laststep, 'dsh_nested_or_repeated_step')
            active, step_start = st, i
        else:
            need(active == st, 'dsh_step_not_closed')
            windows[st] = (step_start, i)
            active, laststep = None, st
    need(active is None and bool(windows), 'dsh_missing_closed_step')
    parent, depth, origin = hdr.get('parentSession'), hdr.get('delegationDepth'), hdr.get('origin')
    if 'parentSession' not in hdr and num(depth) and depth == 0:
        lineage = 'main'
    elif s(parent) and parent != hdr['id'] and num(depth) and depth > 0 and s(origin):
        lineage = 'child_only'
    else:
        raise Refusal('dsh_lineage_unknown')
    return a, z, turn, windows, lineage


def codex_pairs(rows, root):
    a, q, z, key, sid = root
    calls, results, completions = [], defaultdict(list), defaultdict(list)
    foreign, out = Counter(), Counter()
    for i, row in enumerate(rows):
        data, typ = p(row), p(row).get('type')
        if row.get('type') == 'response_item' and typ in row_keys('codex'):
            if not q < i < z:
                out[typ] += 1
            elif typ == 'function_call':
                calls.append((i, data))
            elif s(data.get('call_id')):
                results[data['call_id']].append((i, data))
            else:
                foreign['result_key_missing'] += 1
        elif row.get('type') == 'event_msg' and typ == 'item_completed':
            item = m(data.get('item'))
            if item.get('type') == 'CommandExecution' and s(item.get('id')) and a < i < z:
                completions[item['id']].append((i, data, item))
    counts = Counter(c['call_id'] for _, c in calls if s(c.get('call_id')))
    foreign['orphan_results'] = sum(len(v) for k, v in results.items() if k not in counts)
    out.update(foreign)
    pairs = []
    for i, data in calls:
        k = data.get('call_id')
        if not s(k) or counts[k] != 1:
            pairs.append((i, data, 'call_key_not_unique', None, None))
            continue
        vals = results.get(k, [])
        if len(vals) != 1 or vals[0][0] <= i:
            status = 'result_absent' if not vals else 'result_order_or_multiplicity'
            pairs.append((i, data, status, None, None))
            continue
        j, r = vals[0]
        cp = completions.get(k, [])
        native = None
        if len(cp) == 1 and i < cp[0][0] < j and (cp[0][1].get('turn_id'), cp[0][1].get('thread_id')) == (key, sid):
            native = (cp[0][0], cp[0][2])
        pairs.append((i, data, None, (j, r), native))
    return pairs, dict(out)


def dsh_pairs(rows, root):
    a, z, turn, windows, _ = root
    calls, results, outside = [], [], Counter()
    bykey, byseq = defaultdict(list), defaultdict(list)
    for i, row in enumerate(rows):
        typ = row.get('type')
        if typ not in row_keys('dsh'):
            continue
        if not a < i < z:
            outside[typ] += 1
            continue
        data = d(row)
        rt, st = data.get('turn'), data.get('step')
        w = windows.get(st) if num(st) else None
        step = st if num(rt) and rt == turn and w is not None and w[0] < i < w[1] else None
        if typ == 'tool/call':
            calls.append((i, data, step))
            byseq[row['seq']].append(i)
            if s(data.get('callId')):
                bykey[data['callId']].append(i)
        else:
            results.append((i, data, row, step))
    by_i = {i: st for i, _, st in calls}
    touches, accepted = defaultdict(list), {}
    for j, data, row, st in results:
        msg = m(data.get('message'))
        inner = m(msg.get('source'))
        refs = row.get('sourceEventSeqs')
        ok_ref = type(refs) is list and len(refs) == 1 and num(refs[0])
        o = byseq.get(refs[0], []) if ok_ref else []
        mk, nk = msg.get('toolCallId'), inner.get('callId')
        mo = bykey.get(mk, []) if s(mk) else []
        no = bykey.get(nk, []) if s(nk) else []
        possible = set(mo + no + [i for n in refs if num(n) for i in byseq.get(n, [])]) if type(refs) is list else set(mo + no)
        for i in possible:
            touches[i].append(j)
        if len(o) == 1 and o == mo == no and msg.get('role') == 'tool' and inner.get('kind') == 'tool' and \
                row.get('surfaceOp') == 'append' and st is not None and by_i[o[0]] == st and o[0] < j:
            accepted[j] = data
        else:
            outside['three_route_invalid_results'] += 1
            if not possible:
                outside['orphan_results'] += 1
    pairs = []
    for i, data, st in calls:
        key = data.get('callId')
        vals = touches.get(i, [])
        if st is None or not s(key) or len(bykey.get(key, [])) != 1:
            pairs.append((i, data, 'call_key_not_unique_or_not_in_step', None, None))
        elif len(vals) == 1 and vals[0] in accepted:
            j = vals[0]
            pairs.append((i, data, None, (j, accepted[j]), None))
        else:
            pairs.append((i, data, 'result_absent' if not vals else 'dsh_result_route_or_multiplicity', None, None))
    return pairs, dict(outside)


@dataclass(frozen=True)
class Read:
    path: str
    kind: str
    lo: int = 1
    hi: int = 0
    n: int = 0
    numbered: bool = False


SAFE = r'[A-Za-z0-9_./-]+'
WORD = rf'(?:{SAFE}|\'{SAFE}\'|"{SAFE}")'
NN = r'[1-9][0-9]{0,6}'
SEL = rf'{NN}(?:,(?:{NN}|\$))?p'
# Double quote / bare dollar is not an accepted shell literal; only 'N,$p' is.
SED_PLAIN = rf'{NN}(?:,{NN})?p'
SED_EXPR = rf'(?:{SED_PLAIN}|\'{SEL}\'|"{SED_PLAIN}")'
NL_PIPE = re.compile(rf'nl[ \t]+-ba[ \t]+({WORD})[ \t]*\|[ \t]*sed[ \t]+-n[ \t]+({SED_EXPR})')
DIRECT = (('cat', re.compile(rf'cat[ \t]+({WORD})')),
          ('nl', re.compile(rf'nl[ \t]+-ba[ \t]+({WORD})')),
          ('head', re.compile(rf'head[ \t]+-n[ \t]+({NN})[ \t]+({WORD})')),
          ('tail', re.compile(rf'tail[ \t]+-n[ \t]+({NN})[ \t]+({WORD})')),
          ('sed', re.compile(rf'sed[ \t]+-n[ \t]+({SED_EXPR})[ \t]+({WORD})')))


def unquote(v):
    return v[1:-1] if v[:1] in ('\'', '"') else v


def bound_path(literal, cwd):
    need(s(literal) and bool(re.fullmatch(SAFE, literal)), 'path_not_static')
    if literal.startswith('/'):
        need(literal.startswith(cwd + '/'), 'path_outside_bound_cwd')
        literal = literal[len(cwd) + 1:]
    else:
        need(not literal.startswith('-'), 'path_could_be_option')
    parts = literal.split('/')
    need(parts[-1] not in ('.', '') and all(x not in ('..', '') for x in parts), 'path_not_canonical_inside_cwd')
    return '/'.join(x for x in parts if x != '.')


def range_p(v):
    x, *end = unquote(v)[:-1].split(',')
    start = int(x)
    last = (0 if end[0] == '$' else int(end[0])) if end else start
    need(last == 0 or last >= start, 'descending_sed_range')
    return start, last


def command_read(cmd, cwd):
    need(type(cmd) is str, 'arguments_shape')
    stmt = cmd.strip(' \t')
    special = NL_PIPE.fullmatch(stmt)
    if special:
        f, expr = special.groups()
        lo, hi = range_p(expr)
        return Read(bound_path(unquote(f), cwd), 'nl_sed', lo, hi, numbered=True)
    for k, grammar in DIRECT:
        hit = grammar.fullmatch(stmt)
        if hit is None:
            continue
        vals = hit.groups()
        filename = bound_path(unquote(vals[-1]), cwd)
        if k == 'sed':
            lo, hi = range_p(vals[0]); return Read(filename, k, lo, hi)
        if k in ('head', 'tail'):
            return Read(filename, k, n=int(vals[0]))
        return Read(filename, k, numbered=(k == 'nl'))
    raise Refusal('shell_not_single_literal_read')


def read_for(arm, data, cwd):
    need(type(data.get('arguments')) is str, 'arguments_shape')
    try:
        a = jobject(data['arguments'])
    except (ValueError, TypeError):
        raise Refusal('arguments_shape') from None
    tool = data.get('name')
    if arm == 'codex' and tool == 'exec_command':
        need(a.get('workdir') == cwd, 'tool_wrong_cwd')
        need(a.get('login') is False and a.get('tty') is False and a.get('shell') == 'zsh', 'shell_settings_unknown')
        cmd = a.get('cmd')
        return command_read(cmd, cwd), cmd
    if arm == 'dsh' and tool == 'bash':
        need(set(a) <= {'command', 'description', 'workdir', 'timeoutMs'}, 'shell_settings_unknown')
        # The finite archive-location convention uses the exactly bound session cwd
        # when this native call omits the optional workdir; it is not a filesystem check.
        need('workdir' not in a or a['workdir'] == cwd, 'tool_wrong_cwd')
        return command_read(a.get('command'), cwd), None
    if arm == 'dsh' and tool == 'read':
        names = set(a) & {'file_path', 'filePath'}
        need(len(names) == 1 and set(a) <= names | {'offset', 'limit'}, 'read_arguments_unknown')
        literal = a[next(iter(names))]
        lo = a.get('offset', 1)
        limit = a.get('limit', 0)
        need(num(lo) and lo >= 1 and num(limit) and ('limit' not in a or limit >= 1), 'read_range_invalid')
        return Read(bound_path(literal, cwd), 'read', lo, n=limit, numbered=True), None
    raise Refusal('tool_kind_outside_read_grammar')


NAT = r'(?:0|[1-9][0-9]{0,9})'
FULL = re.compile(rf'\AChunk ID: [^\r\n]+\nWall time: [0-9]+(?:\.[0-9]+)? seconds\nProcess exited with code 0\nOriginal token count: ({NAT})\nOutput:\n')
SHORT = re.compile(r'\AWall time: [0-9]+(?:\.[0-9]+)? seconds\nOutput:\n')
WARNING = re.compile(rf'\AWarning: truncated output \(original token count: ({NAT})\)\n(?:Total output lines: ({NAT})\n\n)?')
MARKER = re.compile(rf'…(?:\(({NAT}) chars truncated\)|({NAT}) chars truncated)…')
DSH_EOF = re.compile(rf'\(End of file - total ({NN}) lines\)')


def source_rows(b):
    lines = b.split(b'\n')
    pos, out = 0, []
    for i, line in enumerate(lines):
        has_lf = i + 1 < len(lines)
        if line == b'' and not has_lf:
            break
        stop = pos + len(line) + int(has_lf)
        out.append((pos, stop, line, has_lf))
        pos = stop
    return out


def raw_window(src, read):
    rows = source_rows(src)
    n = len(rows)
    start, stop = read.lo - 1, min(read.hi or n, n)
    if read.kind == 'head':
        start, stop = 0, min(read.n, n)
    if read.kind == 'tail':
        start, stop = max(0, n - read.n), n
    need(0 <= start < stop <= n, 'empty_or_out_of_range')
    return rows, start, stop, rows[start][0], rows[stop-1][1]


def unique_span(haystack, needle):
    """Only for a format without positional boundaries. The active corpus has anchors."""
    start = haystack.find(needle) if needle else -1
    if start < 0 or haystack.find(needle, start + 1) >= 0:
        return None
    return [[start, start + len(needle)]]


def dsh_read_text(text, src, read, cwd):
    rows = source_rows(src)
    display = text.split('\n')
    need(b'\r' not in src and '\r' not in text, 'read_cr_boundary_unknown')
    need(len(display) >= 7 and display[:3] == [f'<path>{cwd}/{read.path}</path>', '<type>file</type>', '<content>'] and
         display[-3] == '' and display[-1] == '</content>', 'read_display_frame')
    end = DSH_EOF.fullmatch(display[-2])
    need(end is not None, 'read_display_footer_unknown')
    total = int(end[1]); ds = display[3:-3]; start = read.lo - 1
    need(start < total and len(ds) == total - start and (not read.n or len(ds) <= read.n), 'read_display_window')
    if total != len(rows):
        raise Refusal('read_normative_row_count_mismatch', {'normative_rows': len(rows),
                       'display_declared_rows': total, 'first_display_row': start+1, 'displayed_rows': len(ds)})
    for j, row in enumerate(ds, start):
        label = f'{j + 1}: '
        need(row.startswith(label), 'read_display_line_numbers')
        need(row[len(label):].encode('utf-8') == rows[j][2], 'read_display_row_byte_mismatch')
    lo = rows[start][0]
    # Adjacent rows witness internal LF on the fixed LF-only source. The LF before
    # the EOF frame is indistinguishable from a display-only separator.
    hi = rows[-1][1] - int(rows[-1][3])
    need(lo < hi, 'empty_or_out_of_range')
    return 'dsh_read_numbered_eof', [[lo, hi]], 'terminal_lf_not_determined'


def codex_body(text):
    hit = FULL.match(text)
    if hit:
        return 'codex_full_output', text[hit.end():], hit[1]
    short = SHORT.match(text)
    if short:
        return 'codex_short_output', text[short.end():], None
    raise Refusal('codex_output_frame_unknown')


def crop_text(body, token_header, expected, lo):
    warn = WARNING.match(body)
    need(warn is not None and (token_header is None or warn[1] == token_header), 'crop_frame_unknown')
    remaining = body[warn.end():]
    marks = list(MARKER.finditer(remaining))
    hit = one(marks, 'crop_marker_not_unique')
    full_text = expected.decode('utf-8', 'strict')
    need(all(ord(ch) <= 0xffff for ch in full_text), 'crop_character_unit_non_bmp_unknown')
    if warn[2] is not None:
        need(int(warn[2]) == len(source_rows(expected)), 'crop_line_count_mismatch')
    head, tail = remaining[:hit.start()], remaining[hit.end():]
    need(bool(head) and bool(tail) and full_text.startswith(head) and full_text.endswith(tail), 'crop_edges_not_fixed')
    omitted = len(full_text) - len(head) - len(tail)
    need(omitted > 0 and omitted == int(hit[1] or hit[2]), 'crop_character_count_mismatch')
    hb, tb = head.encode('utf-8'), tail.encode('utf-8')
    hi = lo + len(expected)
    return ('codex_crop_parenthesized' if hit[1] else 'codex_crop_bare_chars',
            [[lo, lo + len(hb)], [hi - len(tb), hi]], 'cropped_middle_unobserved')


def project_text(arm, text, src, selection, cwd):
    need(type(text) is str and bool(text), 'result_text_missing')
    text.encode('utf-8', 'strict')
    if selection.kind == 'read':
        return dsh_read_text(text, src, selection, cwd)
    rows, start, stop, lo, hi = raw_window(src, selection)
    frame, body, token_header = codex_body(text) if arm == 'codex' else ('dsh_bash_text', text, None)
    expected = src[lo:hi]
    if selection.numbered:
        need(all(has_lf for _, _, _, has_lf in rows[start:stop]), 'nl_nonterminated_semantics_unknown')
        numbered = b''.join(f'{i + 1:6}\t'.encode('ascii') + row + b'\n'
                            for i, (_, _, row, _) in enumerate(rows[start:stop], start))
        need(body.encode('utf-8') == numbered, 'numbered_display_byte_mismatch')
        return frame + '_nl_ba', [[lo, hi]], None
    if body.encode('utf-8') == expected:
        return frame + '_literal', [[lo, hi]], None
    if arm == 'codex' and frame == 'codex_full_output' and body.startswith('Warning: truncated output '):
        return crop_text(body, token_header, expected, lo)
    raise Refusal('literal_window_byte_mismatch')


def result_text(arm, result, native, cmd, cwd):
    if arm == 'codex':
        need(native is not None, 'codex_native_execution_not_bound')
        _, bits = native
        need(bits.get('cwd') in (cwd, 'file://' + cwd) and bits.get('command') == ['/bin/zsh', '-c', cmd] and
             type(bits.get('exit_code')) is int and bits['exit_code'] == 0 and bits.get('status') == 'completed',
             'codex_native_execution_scope_or_status')
        return result.get('output')
    msg = m(result.get('message'))
    parts = msg.get('content')
    need(result.get('error') is None and msg.get('isError') is False and type(parts) is list and len(parts) == 1 and
         type(parts[0]) is dict and parts[0].get('type') == 'text', 'dsh_single_success_text_unknown')
    return parts[0].get('text')


def ns(v):
    return sum(b-a for a,b in v)


def union(vals):
    out = []
    for a, b in sorted(vals):
        need(num(a) and num(b) and a < b, 'interval_shape')
        if out and a <= out[-1][1]:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    return out


def intersect(x, y):
    i = j = 0
    out = []
    while i < len(x) and j < len(y):
        a, b = x[i]; c, d_ = y[j]
        lo, hi = max(a,c), min(b,d_)
        if lo < hi:
            out.append([lo,hi])
        if b < d_:
            i += 1
        else:
            j += 1
    return out


def without(x,y):
    out = []
    for a,b in x:
        for c,d_ in y:
            if d_ <= a:
                continue
            if c >= b:
                break
            if a < c:
                out.append([a,c])
            a = max(a,d_)
            if a >= b:
                break
        if a < b:
            out.append([a,b])
    return out


def declarations(meta, assets):
    files = meta.get('inputs')
    need(type(files) is list, 'input_declarations_absent')
    bypath = defaultdict(list)
    for row in files:
        need(type(row) is dict and s(row.get('path')) and num(row.get('bytes')) and s(row.get('sha256')) and
             HEX256.fullmatch(row['sha256']), 'input_declaration_schema')
        bypath[row['path']].append({'bytes': row['bytes'], 'sha256': row['sha256']})
    # Unknown unexpected path (could be private) is not echoed in the projection.
    return bypath, sum(len(v) for k, v in bypath.items() if k not in assets)


def project_calls(arm, paired, cwd, assets, raw, declaration, lineage):
    known = {k: {'witnesses': [], 'declared_reads_unprojected': []} for k in assets}
    inventory = Counter()
    for i, data, binding_problem, ab, native in paired:
        inventory['native_calls'] += 1
        if binding_problem is not None:
            inventory[binding_problem] += 1
            continue  # no contents or candidate path inference for an unbound call
        inventory['unique_bound_results'] += 1
        try:
            selection, cmd = read_for(arm, data, cwd)
        except Refusal as exc:
            inventory[str(exc)] += 1
            continue
        k = selection.path
        if k not in assets:
            inventory['static_target_not_in_fixed_input_set'] += 1
            continue
        j, item = ab
        w = {'call_line': i + 1, 'result_line': j + 1, 'selection': selection.kind}
        if arm == 'dsh' and data.get('name') == 'bash':
            w['workdir_basis'] = 'explicit_exact_workdir' if 'workdir' in jobject(data['arguments']) else 'bound_session_cwd_no_override'
        if native:
            w['execution_completion_line'] = native[0] + 1
        try:
            asset = assets[k]
            need(declaration.get(k) == [asset['fingerprint']], 'declaration_not_same_source')
            need(not asset['excluded'], 'source_size_cap')
            text = result_text(arm, item, native, cmd, cwd)
            codec, spans, residual = project_text(arm, text, raw[asset['path']], selection, cwd)
            need(all(0 <= x < y <= asset['fingerprint']['bytes'] for x,y in spans), 'computed_interval_outside_blob')
            w.update(codec=codec, intervals=spans)
            if residual:
                w['remaining_unknown'] = residual
            known[k]['witnesses'].append(w)
            inventory['admitted_witnesses'] += 1
        except (Refusal, UnicodeEncodeError) as exc:
            reason = str(exc) if isinstance(exc, Refusal) else 'result_text_not_utf8'
            w['reason'] = reason
            if isinstance(exc, Refusal) and exc.safe_detail is not None:
                w['diagnostic'] = exc.safe_detail
            known[k]['declared_reads_unprojected'].append(w)
            inventory[reason] += 1
    for x in known.values():
        vals = union(z for w in x['witnesses'] for z in w['intervals'])
        x['position_scope'] = lineage
        x['union'] = vals
        x['union_bytes'] = ns(vals)
    return known, dict(inventory)


def codex_source(raw, entry, base, cwd):
    start = base + '/agent-session/'
    names = sorted(k for k in raw if k.startswith(start) and k.endswith('.jsonl'))
    candidates = [jsonl(raw[k]) for k in names]
    archive = one([r for r in entry['sources'] if r['path'].startswith(start)], 'codex_register_archive_ref')
    registered = archive['path']
    need(registered in names and archive['sha256'] == digest(raw[registered]), 'codex_register_archive_sha256')
    rank = choose_codex(candidates, cwd)
    rows = candidates[rank-1]
    root = codex_root(rows, cwd)
    pairs, anomalies = codex_pairs(rows, root)
    summary = {'archive_format': 'codex_retained_rollout_jsonl', 'candidate_count': len(names),
               'selected_lexical_archive_ordinal': rank, 'registered_lexical_archive_ordinal': names.index(registered) + 1,
               'registered_archive_relationship': 'selected_by_full_cwd' if names[rank-1] == registered else 'different_full_cwd_rejected',
               'wrong_full_cwd_candidates': len(names) - 1,
               'root_start_line': root[0]+1, 'context_line': root[1]+1, 'root_end_line': root[2]+1,
               'archive_record_count': len(rows), 'anomalies': anomalies, 'scope': 'main'}
    return summary, pairs, (rows, root, candidates)


def dsh_source(raw, entry, base, cwd):
    start = base + '/agent-session/'
    path = start + 'session.public-derived.jsonl.zstd'
    zipped = raw[path]
    prov = jobject(raw[start + 'privacy-provenance.json'])
    need(prov.get('status') == 'privacy-derived-not-original' and
         (prov.get('derived_relative_filename'), prov.get('derived_bytes'), prov.get('derived_sha256')) ==
         (path, len(zipped), digest(zipped)), 'dsh_provenance_derived')
    old = prov.get('original_relative_filename')
    need(s(old) and old.startswith(start) and old != path, 'dsh_provenance_original_role')
    reg = one([r for r in entry['sources'] if r['path'] == old], 'dsh_register_original_ref')
    need(s(reg.get('sha256')) and HEX256.fullmatch(reg['sha256']) and reg['sha256'] == prov.get('original_sha256'),
         'dsh_provenance_declared_original_sha256')
    unpacked = call(['zstd', '-qdc'], zipped)
    need(len(unpacked) <= 8_000_000, 'dsh_inflated_derived_size')
    rows = jsonl(unpacked)
    need(len(rows) == m(prov.get('verification')).get('event_count_derived'), 'dsh_derived_record_count')
    root = dsh_root(rows, cwd)
    pairs, anomalies = dsh_pairs(rows, root)
    summary = {'archive_format': 'dsh_v4_privacy_derived_not_original', 'candidate_count': 1,
               'root_start_line': root[0]+1, 'root_end_line': root[1]+1,
               'closed_steps': len(root[3]), 'archive_record_count': len(rows), 'anomalies': anomalies, 'scope': root[4]}
    if root[4] == 'child_only':
        summary['main_unknown'] = 'parent_main_trace_not_present'
    return summary, pairs, (rows, root, None)


REASONS = {
    'parent_main_trace_not_present': ('formal main turn and source positions', 'qualifying parent rollout with the same formal slot binding and native call/results'),
    'no_admitted_witness': ('file source positions in the allowed trace grammar', 'one same-scope exact-path successful paired text result with known framing and source positions'),
    'source_size_cap': ('strict text-as-source coordinates', 'a separately frozen text/byte eligibility contract; this run only checks declaration bytes and SHA'),
    'declaration_not_same_source': ('file identity between declaration and normative Git source', 'one registered path with matching fixed Git bytes and SHA-256'),
    'shell_not_single_literal_read': ('command target and source window', 'a frozen deterministic parser or native trace field proving a single untransformed file/segment'),
    'tool_kind_outside_read_grammar': ('whether this operation shows one fixed input range', 'a separately frozen native result grammar with byte and source-position anchors'),
    'static_target_not_in_fixed_input_set': ('normative source target', 'an exact declared path in the fixed five input trees, not a basename or transformed copy'),
    'path_not_static': ('normative source target', 'one literal path with statically proven containment'),
    'path_outside_bound_cwd': ('workspace-relative source target', 'native independent proof that the absolute path is in the bound workspace'),
    'path_not_canonical_inside_cwd': ('workspace-relative source target', 'unambiguous literal path without ambiguous parent traversal'),
    'tool_wrong_cwd': ('scope for relative read target', 'exact bound workdir, call/root identity, and local literal path'),
    'shell_settings_unknown': ('single-file no-transform shell execution', 'same-call native shell/argv evidence with no login, tty or unknown transformations'),
    'read_normative_row_count_mismatch': ('mapping of displayed rows to fixed source', 'version-bound source at call time or independent intact anchors proving unchanged regions'),
    'terminal_lf_not_determined': ('whether the file has an actual terminal LF in this display', 'same-source non-numbered byte-preserving return including EOF, or direct retained terminal-byte evidence'),
    'cropped_middle_unobserved': ('omitted original byte locations', 'a separately admitted non-cropped or independently positioned result showing the omitted bytes'),
    'literal_window_byte_mismatch': ('exact source-window bytes', 'a byte-for-byte paired text window or an independently framed retained prefix/suffix'),
    'numbered_display_byte_mismatch': ('inversion of numbered file/range rendering', 'verified fixed prefixes, ordinals, delimiters and matching row bytes'),
    'read_display_row_byte_mismatch': ('inversion of numbered file/range rendering', 'verified fixed prefixes, ordinals, delimiters and matching row bytes'),
    'result_absent': ('same-call returned text', 'an actual unique ordered native result in the same root/step'),
    'result_order_or_multiplicity': ('same-call returned text', 'a unique later same-key result in the same root'),
    'dsh_result_route_or_multiplicity': ('same-step returned text', 'one same-step later result whose three ID/provenance routes independently equal the same call'),
    'call_key_not_unique': ('native call identity', 'one unique call key in the root and one matching later result'),
    'call_key_not_unique_or_not_in_step': ('native call identity and position', 'one unique call key in a physically closed step with matching explicit turn/step'),
    'dsh_single_success_text_unknown': ('actual returned text channel', 'one single successful native text part, not arguments or metadata'),
    'codex_native_execution_not_bound': ('independent native invocation and cwd', 'unique same-key native completion with root/thread and command order'),
    'codex_native_execution_scope_or_status': ('independent native invocation and cwd', 'unique successful native completion matching the supported argv and exact workdir'),
    'codex_output_frame_unknown': ('return-visible text boundaries', 'a pinned independent output envelope grammar or exact raw channel'),
    'actual_client_or_model_input_unobserved': ('actual client request input and model service ingestion', 'complete matching outgoing request capture and separate service-side ingestion evidence'),
    'physical_file_or_run_identity_not_certified': ('historical physical file identity and immutable runtime run identity', 'independent at-call file or process provenance, not just registered files and retained trace labels'),
}


def reason_catalog(codes):
    return {k: {'affected_attribute': REASONS.get(k, ('strict coordinates', 'pinned evidence qualifying the indicated binding, payload or format boundary'))[0],
                'minimum_additional_evidence': REASONS.get(k, ('strict coordinates', 'pinned evidence qualifying the indicated binding, payload or format boundary'))[1]}
            for k in sorted(codes)}


def pack_arm(raw, assets, entry, arm, case):
    base = f'{BASE}/runs/{arm}__{case}'
    cwd, meta = bind_slot(raw, entry, arm, case, base)
    decl, unexpected = declarations(meta, assets)
    fn = codex_source if arm == 'codex' else dsh_source
    summary, pairs, internal = fn(raw, entry, base, cwd)
    known, inventory = project_calls(arm, pairs, cwd, assets, raw, decl, summary['scope'])
    for k, asset in assets.items():
        row = known[k]
        got = decl.get(k, [])
        row['declared'] = got
        row['declaration_matches'] = got == [asset['fingerprint']]
        row['main_union'] = row['union'] if summary['scope'] == 'main' and row['declaration_matches'] and not asset['excluded'] else None
        if asset['excluded']:
            row['source_positions_unknown'] = 'source_size_cap'
        elif not row['declaration_matches']:
            row['source_positions_unknown'] = 'declaration_not_same_source'
        elif not row['witnesses']:
            row['source_positions_unknown'] = 'no_admitted_witness'
    summary['input_declarations'] = len(meta['inputs'])
    summary['unexpected_declared_paths'] = unexpected
    summary['declared_fingerprints_matching'] = sum(row['declaration_matches'] for row in known.values())
    summary['calls'] = inventory
    return summary, known, (cwd, internal, pairs)


def cross(left, right, excluded, source):
    if excluded:
        return {'status': 'source_size_cap'}
    if any(a['main_union'] is None for a in (left,right)):
        issue = 'parent_main_trace_not_present' if any(a['position_scope'] == 'child_only' for a in (left,right)) else 'declaration_not_same_source'
        return {'status': issue}
    a, b = left['main_union'], right['main_union']
    fields = {'intersection': intersect(a, b), 'codex_only': without(a,b), 'dsh_only': without(b,a)}
    counts = {k+'_bytes': ns(v) for k,v in fields.items()}
    need(ns(a) == counts['intersection_bytes'] + counts['codex_only_bytes'] and
         ns(b) == counts['intersection_bytes'] + counts['dsh_only_bytes'], 'interval_partition_census')
    status = 'observed_position_difference' if a != b else ('same_nonempty_strict_positions' if a else 'both_no_strict_witness')
    if a != b:
        terminal = union(fields['codex_only'] + fields['dsh_only']) == [[len(source)-1,len(source)]] and source.endswith(b'\n')
        counts['difference_kind'] = 'only_normative_terminal_lf' if terminal else 'includes_nonterminal_positions'
    return dict(fields, status=status, **counts)


def refused(fn):
    try:
        fn()
    except Refusal as exc:
        return str(exc)
    return None


def tests(context, corpus):
    # Actual same-directory archive neighbor. No printed native IDs, paths or bodies.
    oldcwd, (_, _, choices), _ = context[('codex', 'dabstep-payments-10')]
    foreign = one([r for r in choices if p(r[0]).get('cwd') != oldcwd], 'control_foreign_candidate')
    wrong = refused(lambda: choose_codex([foreign], oldcwd))
    need(wrong == 'codex_full_cwd_not_unique', 'control_reject_real_other_task')
    report = {'real_same_directory_other_task': {'kind': 'real_wrong_cwd_candidate', 'status': wrong}}

    bird = 'bird-ca-schools-15'
    cwd, (rows, root, _), pairs = context[('codex', bird)]
    schema = 'inputs/schema.sql'
    # An actual successful non-cropped raw single-file case chosen by the fixed source path.
    good = []
    for i, data, err, hit, native in pairs:
        if err:
            continue
        try:
            rd, cmd = read_for('codex', data, cwd)
            if rd.path != schema:
                continue
            src_path = f'2-用例/{bird}/{schema}'
            text = result_text('codex', hit[1], native, cmd, cwd)
            codec, _, _ = project_text('codex', text, corpus[src_path], rd, cwd)
            if codec == 'codex_full_output_literal':
                good.append((i, data, hit, rd, cmd))
        except Refusal:
            continue
    i, data, (j, r), rd, cmd = one(good, 'control_real_raw_c_source')
    wrong_dir = deepcopy(data)
    args = jobject(data['arguments']); args['workdir'] = cwd + '/wrong'
    wrong_dir['arguments'] = json.dumps(args)
    status = refused(lambda: read_for('codex', wrong_dir, cwd))
    need(status == 'tool_wrong_cwd', 'control_reject_same_path_wrong_cwd')
    report['same_literal_path_wrong_workdir'] = {'kind': 'single_field_mutation_on_real_call', 'call_line': i+1, 'status': status}
    wrong_key = deepcopy(rows)
    p(wrong_key[j])['call_id'] = 'synthetic-unmatched-key'
    wrong_pair = one([x for x in codex_pairs(wrong_key, root)[0] if x[0] == i], 'control_c_mutated_call')
    need(wrong_pair[2] == 'result_absent' and wrong_pair[3] is None, 'control_reject_wrong_key_same_body')
    report['same_text_wrong_codex_call_key'] = {'kind': 'single_field_mutation_on_real_result', 'call_line': i+1,
                                               'result_line': j+1, 'status': wrong_pair[2]}
    text = r['output']; pos = FULL.match(text).end()
    need(ord(text[pos]) < 128, 'control_ascii_result_byte')
    different = text[:pos] + ('?' if text[pos] != '?' else '!') + text[pos+1:]
    source = corpus[f'2-用例/{bird}/{schema}']
    status = refused(lambda: project_text('codex', different, source, rd, cwd))
    need(status == 'literal_window_byte_mismatch', 'control_reject_exact_changed_byte')
    report['one_changed_real_result_byte'] = {'kind': 'single_ascii_byte_change_on_real_literal_body',
                                             'call_line': i+1, 'result_line': j+1, 'status': status}

    cwd, (rows, root, _), pairs = context[('dsh', bird)]
    i, data, err, (j, _), _n = next(x for x in pairs if x[1].get('name') == 'read' and not x[2])
    lost = [r for n,r in enumerate(rows) if n != j]
    loss = one([x for x in dsh_pairs(lost, dsh_root(lost, cwd))[0] if x[0] == i], 'control_d_removed_result')
    need(loss[2] == 'result_absent' and loss[3] is None, 'control_reject_missing_result')
    report['missing_dsh_result'] = {'kind': 'one_real_result_record_removed', 'call_line': i+1, 'removed_result_line': j+1, 'status': loss[2]}
    disagree = deepcopy(rows)
    d(disagree[j])['message']['source']['callId'] = 'synthetic-third-route-mismatch'
    miss = one([x for x in dsh_pairs(disagree, root)[0] if x[0] == i], 'control_d_third_route')
    need(miss[2] == 'dsh_result_route_or_multiplicity' and miss[3] is None, 'control_reject_two_routes_only')
    report['dsh_two_routes_agree_one_disagrees'] = {'kind': 'single_field_mutation_on_real_result', 'call_line': i+1,
                                                    'result_line': j+1, 'status': miss[2]}
    child_root = context[('dsh','dabstep-payments-10')][1][1]
    need(child_root[-1] == 'child_only', 'control_real_child_not_main')
    report['real_dsh_child'] = {'kind': 'real_declared_child', 'case': 'dabstep-payments-10', 'status': child_root[-1]}

    standard = 'Chunk ID: synthetic\nWall time: 0 seconds\nProcess exited with code 0\nOriginal token count: 4\nOutput:\n'
    tied = b'abc\nabc\n'
    x = project_text('codex', standard+'abc\n', tied, Read('synthetic','sed',1,1), '')[1]
    y = project_text('codex', standard+'abc\n', tied, Read('synthetic','sed',2,2), '')[1]
    need(ns(x) == ns(y) and not intersect(x,y) and unique_span(tied,b'abc\n') is None, 'control_equal_length_different_positions')
    report['equal_length_equal_bytes_distinct_positions'] = {'kind': 'synthetic_two_anchored_ranges_of_same_file',
                                                            'first': x, 'second': y, 'intersection_bytes': 0,
                                                            'unanchored_repeat_rejected': True}
    v = '甲\r\nΩ'
    ascii_json = json.dumps({'output': standard+v}, ensure_ascii=True).encode()
    utf8_json = json.dumps({'output': standard+v}, ensure_ascii=False).encode()
    a, b = [project_text('codex', jobject(blob)['output'], v.encode(), Read('synthetic','cat'), '') for blob in (ascii_json,utf8_json)]
    need(ascii_json != utf8_json and a == b and a[1] == [[0,len(v.encode())]], 'control_utf8_json_reencoding')
    report['equal_reencoding'] = {'kind': 'synthetic_literal_utf8_crlf_no_terminal_lf', 'different_json_bytes': True,
                                  'same_strict_intervals': a[1]}
    crop_example = '甲\n中间\nΩ'
    stem = standard+'Warning: truncated output (original token count: 4)\nTotal output lines: 3\n\n'
    a = project_text('codex', stem+'甲\n…3 chars truncated…Ω', crop_example.encode(), Read('synthetic','cat'), '')
    b = project_text('codex', stem+'甲\n…(3 chars truncated)…Ω', crop_example.encode(), Read('synthetic','cat'), '')
    wrong_n = refused(lambda: project_text('codex', stem+'甲\n…7 chars truncated…Ω', crop_example.encode(), Read('synthetic','cat'), ''))
    need(a[1] == b[1] == [[0,4],[11,13]] and wrong_n == 'crop_character_count_mismatch', 'control_crop_unit_or_frame')
    report['crop_utf8_char_count_not_byte_count'] = {'kind': 'synthetic_two_explicit_marker_encodings', 'same_strict_intervals': a[1],
                                                    'wrong_count_status': wrong_n}
    read = Read('synthetic','read', numbered=True)
    wrapper = '<path>/synthetic</path>\n<type>file</type>\n<content>\n1: abc\n2: def\n\n(End of file - total 2 lines)\n</content>'
    lf = dsh_read_text(wrapper,b'abc\ndef\n',read,'')
    no_lf = dsh_read_text(wrapper,b'abc\ndef',read,'')
    need(lf == no_lf and lf[1] == [[0,7]], 'control_final_lf_not_identified_by_numbered_eof')
    report['numbered_eof_terminator_collision'] = {'kind': 'synthetic_display_ambiguous_between_lf_and_no_lf',
                                                   'same_strict_intervals': lf[1], 'status': 'terminal_lf_not_determined'}
    return report


def evaluate(raw, fixed_meta, excluded):
    events = jobject(raw[BASE + '/formal-a1-events.json'])['events']
    reg = {(row['product'], row['case_id']): row for row in events if row.get('category') == 'product_run'}
    need(len(events) == len(reg) == 10 and set(reg) == {(arm, case) for arm in ARMS for case in CASES}, 'formal_register_10_scope')
    out, context = [], {}
    totals = {arm: Counter() for arm in ARMS}
    codes = {'cropped_middle_unobserved', 'terminal_lf_not_determined', 'actual_client_or_model_input_unobserved',
             'physical_file_or_run_identity_not_certified'}
    for case, expectation in CASES.items():
        start = f'2-用例/{case}/'
        assets = {k[len(start):]: {'path': k, 'fingerprint': v, 'excluded': k in excluded}
                  for k,v in fixed_meta.items() if k.startswith(start + 'inputs/')}
        need(len(assets) == expectation, 'normative_source_case_census')
        summaries, per_arm = {}, {}
        for arm in ARMS:
            summary, rows, saved = pack_arm(raw, assets, reg[(arm,case)], arm, case)
            summaries[arm], per_arm[arm], context[(arm,case)] = summary, rows, saved
            totals[arm]['formal_runs'] += 1
            totals[arm]['declared'] += summary['input_declarations']
            totals[arm]['declared_fingerprints_matching'] += summary['declared_fingerprints_matching']
            totals[arm][summary['scope']+'_runs'] += 1
            totals[arm]['native_calls'] += summary['calls'].get('native_calls',0)
            totals[arm]['unique_bound_results'] += summary['calls'].get('unique_bound_results',0)
            totals[arm]['admitted_witnesses'] += summary['calls'].get('admitted_witnesses',0)
            totals[arm][summary['scope']+'_witnesses'] += summary['calls'].get('admitted_witnesses',0)
            totals[arm][summary['scope']+'_union_bytes'] += sum(v['union_bytes'] for v in rows.values())
            codes.update(set(summary['calls']) - {'admitted_witnesses','native_calls','unique_bound_results'})
        comparisons, sums, difference_sums = [], Counter(), Counter()
        for name, asset in sorted(assets.items()):
            left, right = [per_arm[arm][name] for arm in ARMS]
            relation = cross(left,right,asset['excluded'],raw.get(asset['path']))
            rec = {'source_path': asset['path'], 'normative_source': asset['fingerprint'],
                   'eligibility': 'size_cap_excluded' if asset['excluded'] else 'fixed_text_utf8',
                   'codex': left, 'dsh': right, 'main_comparison': relation}
            comparisons.append(rec)
            if relation['status'] not in ('observed_position_difference','same_nonempty_strict_positions','both_no_strict_witness'):
                codes.add(relation['status'])
            for row in (left,right):
                if 'source_positions_unknown' in row:
                    codes.add(row['source_positions_unknown'])
            for k in ('intersection_bytes','codex_only_bytes','dsh_only_bytes'):
                sums[k] += relation.get(k,0)
            sums[relation['status']] += 1
            if 'difference_kind' in relation:
                difference_sums[relation['difference_kind']] += 1
        if 'parent_main_trace_not_present' in sums or 'declaration_not_same_source' in sums:
            result = 'main_pair_not_fully_qualified'
        elif sums['observed_position_difference']:
            result = 'some_strict_visible_positions_different'
        elif sums['same_nonempty_strict_positions']:
            result = 'all_qualified_strict_positions_equal_with_some_visible_bytes'
        else:
            result = 'no_strict_positions_to_distinguish'
        if result == 'main_pair_not_fully_qualified':
            sums_dict = {'comparison_byte_counts': None}
        else:
            sums_dict = {'comparison_byte_counts': {k: sums[k] for k in ('intersection_bytes','codex_only_bytes','dsh_only_bytes')}}
        out.append({'case': case, 'expected_registration_per_arm': expectation,
                    'inventory': summaries, 'files': comparisons, 'main_case_outcome': result,
                    'source_path_status_counts': dict((k,v) for k,v in sums.items() if not k.endswith('_bytes')),
                    'difference_kind_counts': dict(difference_sums), **sums_dict})
    strong = any(x['main_case_outcome'] == 'some_strict_visible_positions_different' for x in out)
    partial = any(x['main_case_outcome'] == 'main_pair_not_fully_qualified' for x in out)
    outcome = ('H1_observed_strict_main_position_difference' if strong else
               'H1_qualification_failure_without_observed_position_difference' if partial else
               'all_jointly_qualified_strict_positions_equal_with_some_visible_bytes' if any(x['main_case_outcome'] ==
                   'all_qualified_strict_positions_equal_with_some_visible_bytes' for x in out) else 'no_strict_positions_to_distinguish')
    return {'schema': 'formal-input-visible-positions/author-v1', 'commit': COMMIT, 'sealed_pins_sha256': PINS_SHA,
            'fixed_support_trace_paths': 33, 'fixed_eligible_text_paths': 36, 'fixed_size_excluded_paths': 2,
            'coordinate_units': 'half_open_original_utf8_byte_offsets',
            'unobserved_claims': ['actual_client_or_model_input_unobserved', 'physical_file_or_run_identity_not_certified'],
            'main_global_outcome': outcome, 'formal_runs_expected': 10, 'formal_declarations_expected_per_arm': 38,
            'formal_inventory': {a: dict(t, expected_declared_count_matches=t['declared'] == 38) for a,t in totals.items()},
            'cases': out, 'controls': tests(context, raw), 'unknown_reason_catalog': reason_catalog(codes)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('repo', nargs='?', default='.', type=Path)
    parser.add_argument('--pins', type=Path, default=Path(__file__).resolve().parent.parent/'pins.json')
    args = parser.parse_args()
    try:
        answer = evaluate(*fixed(args.repo, args.pins))
    except Refusal as exc:
        print('projection refused: ' + str(exc), file=sys.stderr)
        return 1
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError):
        print('projection refused: fixed input/schema or environment unavailable', file=sys.stderr)
        return 1
    try:
        sys.stdout.buffer.write((json.dumps(answer, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False) + '\n').encode('utf-8'))
        sys.stdout.buffer.flush()
    except BrokenPipeError:
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
