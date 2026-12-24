"""在另一批公开记录上逐调用对照，不执行轨迹中的命令。"""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def check(ok, where):
    if not ok:
        raise ValueError(where)


def module(path, digest):
    check(path.resolve(strict=True) == path and sha256(path.read_bytes()).hexdigest() == digest, path)
    return runpy.run_path(str(path))


M = module(HERE.parent / '命令行交付复原/verify.py', '6b3aa004c2ace1a45c0afcc6397a66992eb4d4228d174fac904e3cd78781b1ca')
fold = module(HERE / 'verify.py', '63f9975e17d27beb4be6d44cc841aee8edeb00002e2661ad3d208a8e9975c0a8')['fold']


def source(n):
    meta, calls, _ = M['load'](n)
    folder = M['RUNS'] / (meta['product'] + '__' + meta['case']) / 'agent-session'
    files = folder.glob('rollout-*.jsonl') if n <= 5 else [folder / 'session.public-derived.jsonl.zstd']
    raw, = (b for b in map(M['read'], files) if M['digest'](b) == M['PINS'][n-1][0])
    rows = [json.loads(v) for v in (raw if n <= 5 else M['unpack'](raw, n)).splitlines()]
    return meta, calls, rows


def codex(n, fit, exits, gaps, sizes):
    meta, calls, rows = source(n)
    data = [r['payload'] for r in rows]
    done = {p['item']['id']: p['item'] for p in data if p.get('type') == 'item_completed' and p['item']['type'] == 'CommandExecution'}
    replies = {p['call_id']: (i, p['output']) for i, p in enumerate(data, 1) if p.get('type') == 'function_call_output'}
    bodies = {}
    for i, (_, args, full, _) in calls.items():
        if 'changes' in args:
            continue
        key = data[i-1]['call_id']
        j, reply = replies[key]
        head, marker, body = reply.partition('Output:\n')
        status, = re.findall(r'^Process exited with code (\d+)$', head, re.M)
        check(marker and int(status) == done[key]['exit_code'], (n, i, 'exit'))
        exits[int(status)] += 1
        body, count = re.subn(r'\AWarning: truncated output \(original token count: \d+\)\nTotal output lines: \d+\n\n', '', body)
        raw = full.encode()
        bodies[i] = body
        predicted, gap = fold(raw)
        check(count == int(gap != 0) and predicted == body.encode(), (n, i, 'fold'))
        fit['byte'] += 1
        fit['char'] += fold(raw, by_chars=True)[0] == body.encode()
        fit['literal'] += full == body
        sizes[bool(count)].append(len(raw))
        if count:
            gaps[n, i] = gap
            print(f'#{n} L{i}→{j}: {len(raw)} B, omitted={gap} chars; char model={fold(raw, True)[1]}')
    check(len(bodies) == len(done), n)
    if n == 3:
        check(calls[30][2][5000:-5000] == '    ', 'four spaces')
    return meta, calls, bodies


def main():
    fit, exits, gaps, sizes = Counter(), Counter(), {}, {True: [], False: []}
    c = {n: codex(n, fit, exits, gaps, sizes) for n in range(1, 6)}
    check(fit == {'byte': 141, 'char': 137, 'literal': 134} and exits == {0: 135, 1: 5, 128: 1}, (fit, exits))
    check((max(sizes[False]), min(sizes[True])) == (9285, 10004), 'boundary')
    check(gaps == {(1, 14): 4854, (2, 16): 12127, (3, 23): 40186, (3, 30): 4, (3, 37): 1843, (3, 52): 604, (5, 163): 4368}, gaps)
    d, flags = {}, Counter()
    for n in range(6, 11):
        meta, calls, rows = source(n)
        d[n] = meta, calls
        replies = {r['data']['message']['toolCallId']: r['data']['message'] for r in rows if r['type'] == 'tool/result'}
        for i, (name, _, text, _) in calls.items():
            if name == 'bash':
                msg = replies[rows[i-1]['data']['callId']]
                check(msg['isError'] is False, (n, i))
                match = re.search(r'\[exit code: (-?\d+)\]\s*\Z', text)
                flags[match[1] if match else 'unmarked'] += 1
    check(flags == {'1': 10, 'unmarked': 88}, flags)
    # Two matched files. Do not equate their distinct native tools or invocation patterns.
    questions = (ROOT / '2-用例/bird-ca-schools-15/inputs/questions.json').read_bytes().decode()
    check(questions == c[1][1][14][2] and c[1][1][14][1]['cmd'] == 'cat inputs/questions.json', 'questions')
    numbered = '\n'.join(f'{i}: {line}' for i, line in enumerate(questions.splitlines(), 1))
    check(d[6][1][20][0] == 'read' and '\n' + numbered + '\n' in d[6][1][20][2], 'read')
    manual = (ROOT / '2-用例/dabstep-payments-10/inputs/manual.md').read_bytes().decode()
    definition = manual.splitlines()[224]
    check(definition == 'Fraud is defined as the ratio of fraudulent volume over total volume.' and manual == c[2][1][16][2], 'definition')
    check([i for i, text in c[2][2].items() if definition in text] == [29, 47], 'Codex recover')
    check([i for i, (_, _, text, _) in d[7][1].items() if definition in text] == [29], 'DSH recover')
    for meta, calls in (c[2][:2], d[7]):
        check(min(i for i, (_, args, _, _) in calls.items() if 'answers.jsonl' in str(args)) > 47, 'sequence')
        q, = (r for r in meta['judge']['checks'] if r['id'] == 'q49')
        check(q['note'] == "pred='A. NL' ｜ gold='B. BE'" and not q['pass'], 'q49')
    print('FORMAL_OK', dict(fit), dict(exits), dict(flags), 'q49: recovered, both NL')


if __name__ == '__main__':
    main()
