"""Trace seven missing spans through the same session's returned text. Data only."""
from collections import defaultdict
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy

HERE = Path(__file__).resolve().parent
HELPER = HERE / 'formal.py'
if HELPER.resolve(strict=True) != HELPER or sha256(HELPER.read_bytes()).hexdigest() != (
        '80de7dbff1a9258ecc498ca7e02e8cfc0713cf67a266438af3be5f644d0bd4fc'):
    raise ValueError('formal.py')
F = runpy.run_path(str(HELPER))
check = F['check']
# (attempt, request): (command completion, tool response, start byte, end byte)
EXPECTED = {(1, 14): (15, 22, 4998, 10842), (2, 16): (17, 21, 5000, 17127),
            (3, 23): (25, 26, 5000, 45186), (3, 30): (32, 33, 5000, 5004),
            (3, 37): (39, 40, 5000, 6843), (3, 52): (53, 59, 5000, 5604),
            (5, 163): (165, 166, 5000, 9368)}


def session(n, found):
    meta, calls, rows = F['source'](n)  # pinned Codex records; validates one-to-one IDs
    data = [r['payload'] for r in rows]
    done = {p['item']['id']: j for j, p in enumerate(data, 1) if p.get('type') == 'item_completed'
            and p['item']['type'] == 'CommandExecution'}
    replies = {p['call_id']: (j, p['output']) for j, p in enumerate(data, 1)
               if p.get('type') == 'function_call_output'}
    bodies = {}
    for i, (_, args, full, _) in calls.items():
        if 'changes' in args:
            continue
        key = data[i-1]['call_id']
        j, reply = replies[key]
        _, marker, body = reply.partition('Output:\n')
        body, warning = re.subn(r'\AWarning: truncated output \(original token count: \d+\)\nTotal output lines: \d+\n\n', '', body)
        raw = full.encode()
        check(marker and F['fold'](raw)[0] == body.encode() and warning == (len(raw) > 10000), (n, i))
        bodies[j] = body
        if warning:
            left = len(raw[:5000].decode('utf8', 'ignore').encode())
            right = len(raw) - len(raw[-5000:].decode('utf8', 'ignore').encode())
            found[n, i] = done[key], j, left, right
            check(i < done[key] < j and found[n, i] == EXPECTED[n, i], (n, i))
            print(f'#{n} L{i}/{done[key]}/{j} [{left},{right}) {right-left} B')
    return calls, bodies, {x['id']: x for x in meta['judge']['checks']}


def touched(n, i, data, offset=0):
    """Affected one-based line positions in a block at offset, not a set of texts."""
    lo, hi = EXPECTED[n, i][2:]
    result = set()
    for k, line in enumerate(data.splitlines(keepends=True), 1):
        end = offset + len(line)
        if offset < hi and end > lo and line[max(0, lo-offset):hi-offset].strip():
            result.add(k)
        offset = end
    return result


def bird(calls, bodies, scores):
    source = calls[14][2]
    tasks = json.loads(source)
    check(json.dumps(tasks, ensure_ascii=False, indent=2) + '\n' == source, 'question layout')
    affected, projection = [], ''
    for q in tasks:
        k = q['question_id']
        block = json.dumps([q], ensure_ascii=False, indent=2)[2:-2]
        if block not in bodies[22]:
            affected.append(k)
        projection += (f"\n=== Q{k} [{q['difficulty']}] ===\nZH: {q['question_zh']}\n"
                       f"EV: {q['evidence_zh']}\nCOLS: {q['answer_columns']}\nEN: {q['question_en_original']}\n")
    check(len(tasks) == 15 and affected == [87, 12, 23, 24, 25, 26] and bodies[35] == projection, 'projection')
    check([k for k, r in scores.items() if not r['pass']] == ['q27'] and 'changes' in calls[158][1], 'q27')
    print('BIRD L35: 6 affected objects; 18/18 ZH, EV, COLS values. Only q27 failed.')


def manual(calls, bodies, scores):
    source = calls[16][2]
    lines = source.splitlines(keepends=True)
    affected = touched(2, 16, source.encode())
    seen = set()
    for row in bodies[37].splitlines():
        number, text = row.split(':', 1)
        k = int(number)
        check(k > 0 and lines[k-1] == text + '\n', 'manual grep')
        seen.add(k)
    for j, lo, hi in [(53, 72, 99), (54, 150, 230)]:
        check(bodies[j] == ''.join(lines[lo-1:hi]), j)
        seen.update(range(lo, hi+1))
    missing = sorted(affected - seen)
    check(len(affected) == 100 and len(missing) == 29 and all(
        lines[k-1].strip() not in body for k in missing for j, body in bodies.items() if j != 21), 'manual coverage')
    fraud = 'Fraud is defined as the ratio of fraudulent volume over total volume.'
    check(225 in affected and lines[224].strip() == fraud and [j for j, t in sorted(bodies.items()) if fraud in t] == [37, 54]
          and min(i for i, c in calls.items() if 'answers.jsonl' in c[1]['cmd']) == 207
          and scores['q49']['note'] == "pred='A. NL' ｜ gold='B. BE'" and not scores['q49']['pass'], 'q49')
    print('DAB 71/100 returned later; q49 definition at L37,54; unmatched manual lines:', missing)


def exercises(calls, bodies, scores):
    # Rebuild per-file positions from the combined output, then bind the individual reads.
    source = calls[23][2].encode()
    parts = list(re.finditer(rb'\n===== (\w+) (skeleton|tests) =====\n', source))
    reads = dict(zip('forth poker dominoes bowling zipper pov'.split(), [37, 46, 48, 50, 52, 54]))
    files, first, seen = {}, set(), defaultdict(set)
    # Compare time using response rows (not adjacent events or request order).
    results = {37: 40, 46: 56, 48: 57, 50: 58, 52: 59, 54: 61}
    for m, match in enumerate(parts):
        key = tuple(x.decode() for x in match.groups())
        end = parts[m+1].start() if m+1 < len(parts) else len(source)
        block = source[match.end():end]
        files[key] = block
        first.update((key, k) for k in touched(3, 23, block, match.end()))
    check(len(parts) == len(files) == 12, 'exercise file boundaries')
    later = {}
    for name, i in reads.items():
        key = name, 'tests'
        test = files[key]
        check(calls[i][2].encode().startswith(test + b'\n===== README =====\n') and
              f'/{name}/{name}_test.py' in calls[i][1]['cmd'], name)
        hidden = touched(3, i, test) if i in (37, 52) else set()
        if hidden:
            later[i] = {(key, k) for k in hidden}
        offset, j = 0, results[i]
        for k, line in enumerate(test.splitlines(keepends=True), 1):
            end = offset + len(line)
            if not hidden or end <= EXPECTED[3, i][2] or offset >= EXPECTED[3, i][3]:
                seen[key, k].add(j)
            offset = end
        key = name, 'skeleton'
        if name not in ('poker', 'forth'):
            check(bodies[j].encode().endswith(b'\n===== skeleton =====\n' + files[key]), name)
            for k in range(1, len(files[key].splitlines())+1):
                seen[key, k].add(j)
    # Count numbered excerpts only with a matching line number AND the exact file text.
    raw = calls[30][2].encode()
    check(raw[5000:5004] == b'    ' and not touched(3, 30, raw), 'space counterexample')
    for row in bodies[33].split('Forth remaining sections:\n')[1].splitlines():
        number, text = row.split(':', 1)
        k = int(number)
        if k == 137:
            check('…4 chars truncated…' in text, 'indent')
            continue
        key = 'forth', 'tests'
        check(k > 0 and files[key].decode().splitlines()[k-1] == text, 'forth grep')
        seen[key, k].add(33)
    for name, j, lo, hi in [('zipper', 71, 1, 180), ('zipper', 72, 181, 319), ('forth', 74, 118, 263)]:
        key = name, 'tests'
        lines = files[key].decode().splitlines(keepends=True)
        check(bodies[j] == ''.join(f'{k:6}\t{lines[k-1]}' for k in range(lo, hi+1)), (name, j))
        for k in range(lo, hi+1):
            seen[key, k].add(j)
    tests = {x for x in first if x[0][1] == 'tests'}
    poker = ('poker', 'skeleton')
    check(len(tests) == 887 and len(first - tests) == 48 and {x for x in first if not seen[x]} == {(poker, 1), (poker, 2)}, 'L26')
    # A matching generic stub in another file must not count for poker.
    check(files[poker] == b'def best_hands(hands):\n    pass\n' and '    pass' in bodies[57].splitlines()
          and all('def best_hands(hands):' not in body for body in bodies.values())
          and ' def best_hands(hands):' in calls[80][1]['cmd'].splitlines(), 'poker')
    timeline = [(j, sum(min(seen[x]) <= j for x in tests)) for j in [33, 40, 56, 57, 58, 59, 61, 71, 72, 74]]
    check([v for _, v in timeline] == [83, 102, 285, 394, 571, 832, 860, 870, 878, 887], 'cumulative test lines')
    print('EX L26 tests covered by row:', timeline, 'skeleton 46/48; missing poker 1,2')
    check(set(later) == {37, 52} and later[37] | later[52] <= tests, 'repeat losses')
    check([j for j, t in bodies.items() if 'def test_set_left_with_leaf(self):' in t] == [72], 'zipper witness')
    for i, group in later.items():
        j = results[i]
        old = {x for x in group if any(v < j for v in seen[x])}
        new = {x for x in group if any(v > j for v in seen[x])}
        check(new == group and (len(group), len(old)) == {37: (34, 25), 52: (18, 0)}[i], i)
        print('EX response', j, 'affected', len(group), 'earlier', len(old), 'later', len(new))
    check(min(i for i, c in calls.items() if 'changes' in c[1]) == 80 and all(scores[k]['pass'] for k in reads), 'exercise results')


def cargo(calls, bodies, scores):
    source = calls[163][2]
    lines = source.splitlines()
    affected = touched(5, 163, source.encode())
    earlier = {k for k in affected if lines[k-1] in bodies[32].splitlines()}
    added = {k for k in affected if '+' + lines[k-1] in calls[126][1]['cmd'].splitlines()}
    check((len(affected), len(earlier), len(added), len(earlier & added)) == (105, 76, 36, 7)
          and earlier | added == affected and all(lines[k-1] not in t.splitlines() for k in affected-earlier
                                                  for t in bodies.values()), 'cargo lines')
    time = {k for k in affected if 'total_time_min' in lines[k-1]}
    check(time == {185, 229, 249} and time <= earlier and [lines[k-1].strip() for k in sorted(time)] == [
        'total_time_min = 0.0', 'total_time_min += ln["leg_time"]', '"total_time_min": round(total_time_min, 1),']
        and scores['total_time_value']['note'] == '568.7' and not scores['total_time_value']['pass'], 'cargo time')
    print('Cargo 76/105 already at L32 including three time lines; 29 more in L126 request only.')


def check_legacy_links():
    # An accurate file hash need not identify the right task. Do not select by directory order.
    m = F['M']
    raw = m['read'](F['ROOT'] / '5-评测报告/证据口径-2026-11-03/source-ledger.public-derived.json')
    check(sha256(raw).hexdigest() == '9784e714cd0134cece788fb3d67b080820dcbc0b95be29761123ab623deea420', 'ledger')
    rows = json.loads(raw)['all_formal_attempts']
    for n, prior in enumerate((1, 1, 3, 3, 5), 1):
        entry, = (x for x in rows[n-1]['source_pin_checks'] if '/agent-session/rollout-' in x['path'])
        folder = m['RUNS'] / ('codex__' + m['CASES'][n-1])
        path = F['ROOT'] / entry['path']
        check(path.parent == folder / 'agent-session', n)
        data = m['read'](path)
        check(sha256(data).hexdigest() == entry['sha256'] == entry['expected_sha256'] == m['PINS'][prior-1][0], n)
        cwd = json.loads(data.splitlines()[0])['payload']['cwd']
        check((cwd == json.loads(m['read'](folder / 'meta.json'))['workspace']) == (n == prior), n)
        if n != prior:
            print(f'#{n}: legacy file matches #{prior}, not the task cwd; using the verified #{n} session')


def main():
    check_legacy_links()
    found, count = {}, 0
    for n, analyze in enumerate([bird, manual, exercises, None, cargo], 1):
        calls, bodies, scores = session(n, found)
        count += len(bodies)
        if analyze:
            analyze(calls, bodies, scores)
    check(found == EXPECTED and count == 141, 'all command outputs')
    print('COVERAGE_OK 7/141 command responses; observations only, not model input or causal effects.')


if __name__ == '__main__':
    main()
