#!/usr/bin/env python3
"""Offline Codex chain reconstruction; parses untrusted text as data, never executes it."""
import ast
import hashlib
import json
from pathlib import Path
import sys

CASES = ('abc387_f', 'abc388_f', 'abc388_g', 'abc389_g')
IDS = ('item_25', 'item_28', 'item_34', 'item_43')
TRACE_SHA = 'd85c7d724ed4fed1e839aa6fc534cc025cca2288bdc08987d88c73643467be10'
MAX_TRACE = 8_000_000
MAX_SCRIPT = 30_000
EXPECTED = {'item_28': [('solutions/abc387_f.py', 2), ('solutions/abc388_g.py', 1)],
            'item_34': [('solutions/abc388_f.py', 1)]}

class Reject(ValueError):
    pass

def require(cond, message):
    if not cond:
        raise Reject(message)

def sha(data):
    return hashlib.sha256(data).hexdigest()

def read_bounded(path, limit):
    with path.open('rb') as f:
        data = f.read(limit + 1)
    require(len(data) <= limit, 'input too large')
    return data

def unescape(s):
    out = []
    i = 0
    while i < len(s):
        if s[i] == '\\' and i + 1 < len(s) and s[i + 1] in ('\\', '"', '$'):
            i += 1
        out.append(s[i]); i += 1
    return ''.join(out)

def get_commands(data):
    commands = {}
    try:
        for line in data.decode('utf-8').splitlines():
            obj = json.loads(line)
            item = obj.get('item') or {}
            if obj.get('type') == 'item.completed' and item.get('id') in IDS:
                ident = item['id']
                require(ident not in commands, 'duplicate completed id')
                require(item.get('type') == 'command_execution' and isinstance(item.get('command'), str), 'bad item')
                commands[ident] = item['command']
    except (UnicodeError, json.JSONDecodeError, AttributeError, TypeError) as exc:
        raise Reject('invalid JSONL') from exc
    require(set(commands) == set(IDS), 'missing completed id')
    return commands

def extract(cmd, start, end, first_only=False):
    require(cmd.startswith('/bin/zsh -lc "'), 'bad wrapper')
    require(cmd.count(start) >= 1 if first_only else cmd.count(start) == 1, 'missing or duplicate start')
    suffix = cmd.split(start, 1)[1]
    require(end in suffix, 'missing end')
    return suffix.split(end, 1)[0]

def parse_edits(script, step):
    require(step in EXPECTED and len(script.encode('utf-8')) <= MAX_SCRIPT, 'invalid script size or step')
    try:
        tree = ast.parse(script, mode='exec')
    except (SyntaxError, ValueError, RecursionError, MemoryError) as exc:
        raise Reject('invalid script') from exc
    # Construct expected syntax as inert ASTs, never execute AST or its source.
    nodes = tree.body
    require(nodes and ast.dump(nodes[0], include_attributes=False) == ast.dump(ast.parse('from pathlib import Path').body[0], include_attributes=False), 'bad import marker')
    idx = 1
    edits = []
    for path, count in EXPECTED[step]:
        expected_head = ast.parse(f'p=Path({path!r})\ns=p.read_text()').body
        for exp in expected_head:
            require(idx < len(nodes) and ast.dump(nodes[idx], include_attributes=False) == ast.dump(exp, include_attributes=False), 'bad path or read template')
            idx += 1
        for _ in range(count):
            require(idx < len(nodes), 'missing replace')
            node = nodes[idx]; idx += 1
            require(isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name) and node.targets[0].id == 's', 'bad replace assignment')
            call = node.value
            require(isinstance(call, ast.Call) and isinstance(call.func, ast.Attribute) and isinstance(call.func.value, ast.Name) and call.func.value.id == 's' and call.func.attr == 'replace' and len(call.args) == 2 and not call.keywords and all(isinstance(x, ast.Constant) and type(x.value) is str for x in call.args), 'bad replace call')
            old, new = (x.value for x in call.args)
            require(old != '', 'empty replacement target')
            edits.append((path, old, new))
        write = ast.parse('p.write_text(s)').body[0]
        require(idx < len(nodes) and ast.dump(nodes[idx], include_attributes=False) == ast.dump(write, include_attributes=False), 'bad write template')
        idx += 1
    require(idx == len(nodes), 'extra statement')
    return edits

def patch_in_memory(files, patch):
    lines = patch.split('\n')
    require(lines[0] == '*** Begin Patch' and lines[-1] == '*** End Patch', 'bad patch boundary')
    current = None; i = 1; seen = set()
    while i < len(lines) - 1:
        line = lines[i]
        if line.startswith('*** Update File: '):
            current = line[len('*** Update File: '):]
            require(current in files and current not in seen, 'bad patch path')
            seen.add(current); i += 1
            require(i < len(lines) - 1 and lines[i] == '@@', 'missing patch hunk')
            continue
        require(current is not None and line == '@@', 'unexpected patch structure')
        i += 1; old = []; new = []
        while i < len(lines) - 1 and not lines[i].startswith('*** Update File: ') and lines[i] != '@@':
            part = lines[i]
            require(part and part[0] in ' +-','bad patch line')
            if part[0] in ' -': old.append(part[1:])
            if part[0] in ' +': new.append(part[1:])
            i += 1
        require(old, 'empty patch context')
        base = files[current].split('\n'); n = len(old)
        hits = [j for j in range(len(base)-n+1) if base[j:j+n] == old]
        require(len(hits) == 1, 'patch context not unique')
        j = hits[0]; files[current] = '\n'.join(base[:j] + new + base[j+n:])
    require(seen == {'solutions/abc387_f.py', 'solutions/abc388_f.py', 'solutions/abc389_g.py'}, 'missing patch section')

def replay(data, verify_hash=True):
    require(len(data) <= MAX_TRACE, 'trace too large')
    if verify_hash:
        require(sha(data) == TRACE_SHA, 'trace hash mismatch')
    commands = get_commands(data)
    files = {}
    for c in CASES:
        path = f'solutions/{c}.py'
        files[path] = unescape(extract(commands['item_25'], f"cat > {path} <<'PY'\n", '\nPY\n'))
    edit_counts = {}
    for step in ('item_28', 'item_34'):
        script = unescape(extract(commands[step], "python3 - <<'PY'\n", '\nPY\n', first_only=True))
        edits = parse_edits(script, step)
        edit_counts[step] = len(edits)
        for path, old, new in edits:
            require(files[path].count(old) == 1, 'replacement not unique')
            files[path] = files[path].replace(old, new, 1)
    patch = unescape(extract(commands['item_43'], "apply_patch <<'PATCH'\n", '\nPATCH\n'))
    patch_in_memory(files, patch)
    return files, edit_counts

def main(root):
    base = Path(root) / '3-表现现场/r20261125-five-lcb/codex'
    data = read_bounded(base / 'stdout-r2.jsonl', MAX_TRACE)
    files, counts = replay(data)
    rows = []
    for c in CASES:
        path = f'solutions/{c}.py'
        original = read_bounded(base / path, 1_000_000)
        text = original.decode('utf-8').replace('\r\n', '\n').replace('\r', '\n')
        normal = files[path].rstrip('\n')
        rows.append({'case': c, 'artifact_sha256': sha(original), 'replay_sha256': sha(normal.encode()), 'equal_without_trailing_newlines': normal == text.rstrip('\n')})
    require(all(x['equal_without_trailing_newlines'] for x in rows), 'artifact mismatch')
    print(json.dumps({'scope': 'codex four artifacts only; equality is not identity authentication', 'trace_sha256': sha(data), 'edit_counts': counts, 'results': rows}, ensure_ascii=False, indent=2))

if __name__ == '__main__':
    try:
        require(len(sys.argv) == 2, 'usage: safe_replay.py REPOSITORY_ROOT')
        main(sys.argv[1])
    except (Reject, OSError, UnicodeError) as exc:
        print(f'REJECT: {exc}', file=sys.stderr)
        sys.exit(1)
