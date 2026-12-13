"""Change one decision rule at a time, holding published item outcomes fixed."""
from collections import defaultdict
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PRODUCTS = ('codex', 'dsh', 'workbuddy')
DAB, CARGO = 'dabstep-payments-10', 'tb-cargo-plan'
CRITICAL = {'route_order', 'ground_speed', 'crosswind_dest', 'reserve_holding', 'total_time_value'}


def check(ok, label):
    if not ok:
        raise ValueError(label)


def load(name, digest):
    b = (ROOT / name).read_bytes()
    check(sha256(b).hexdigest() == digest, name)
    return json.loads(b)


def pairs(low, high, case):
    a, b = low['cases'][case], high['cases'][case]
    items, required = set(a['items']), set(a['critical'])
    n, cutoff, gates = (10, 8, set()) if case == DAB else (27, 20, CRITICAL)
    check(len(items) == len(a['items']) == n and a['threshold'] == cutoff and required == gates, case)
    rows = []
    for product in PRODUCTS:
        x, y = a['records'][product], b['records'][product]
        if case == DAB and product == 'workbuddy':
            check(y['status'] == 'invalid_boundary' and y['reason'] == 'prior_answers', product)
            continue
        for r in (x, y):
            missed = set(r['failed'])
            earned = n - len(missed)
            check(r['status'] == 'scored' and r['gates_passed'] is True, product)
            check(missed <= items and len(missed) == len(r['failed']) and earned == r['earned'], case)
            check(r['reward'] == int(earned >= cutoff and missed.isdisjoint(gates)), case)
            rows.append(missed)
    return rows, items


def pattern(rows, items, cutoff, gates=()):
    # Product-major, low then high. Exclusion changes the denominator, not the other outcomes.
    return ''.join(str(int(len(items - row) >= cutoff and row.isdisjoint(gates))) for row in rows)


def main():
    high = load('5-评测报告/双档同题对照-2026-12-12/high.json',
                '2ea97c092e54905493f0988c2aa9a48b1992a760e8cba4f3d1420c49c3890aa3')
    low = load('3-表现现场/DeepSeek低档对照-2026-12-12/scores.json', high['low_sha256'])
    check(low['fixture_commit'] == high['fixture_commit'], 'fixture')
    dab, questions = pairs(low, high, DAB)
    check(all('q2697' in r for r in dab), 'q2697')
    rest = questions - {'q2697'}
    unchanged_ratio = (8 * len(rest) + 9) // 10
    values = [pattern(dab, questions, 8), pattern(dab, rest, unchanged_ratio),
              pattern([r - {'q2697'} for r in dab], questions, 8), pattern(dab, questions, 9)]
    check(values == ['0001', '0001', '1111', '0000'], 'DAB sensitivity')
    print('DAB：原判、剔除后仍需八成、全给争议分、数量线九题：', *values)
    leave_one = defaultdict(list)
    for q in sorted(questions):
        leave_one[pattern(dab, questions - {q}, unchanged_ratio)].append(q)
    check(leave_one['0001'] == ['q2697', 'q70'] and len(leave_one['0000']) == 8, 'one question out')
    print('逐题试删一题且仍需八成：', dict(leave_one))
    # Link to admitted formal rows, not to the 11/29–30 projections or the discarded parent.
    ledger = load('5-评测报告/证据口径-2026-11-03/source-ledger.public-derived.json',
                  '9784e714cd0134cece788fb3d67b080820dcbc0b95be29761123ab623deea420')
    formal = []
    for i, row in enumerate(ledger['all_formal_attempts'], 1):
        if row['case'] != DAB or not row['admitted']:
            continue
        ref, = [s for s in row['source_pin_checks'] if s['path'].endswith('/checker.stdout.json')]
        out = load(ref['path'], ref['sha256'])
        by_id = {c['id']: c['pass'] for c in out['official_compat']['checks']}
        check(by_id['q2697'] is False and by_id['answers_format'] and by_id['input_integrity'], i)
        total = sum(by_id[q] for q in rest)
        check(total == row['score']['earned'] < unchanged_ratio, i)
        formal.append((i, total, total + 1 >= 8))
    check(formal == [(2, 7, True), (7, 7, True), (12, 2, False), (17, 7, True), (28, 6, False)], 'formal')
    print('正式 DAB（序号，其他九项得分，全给争议分是否过线）：', formal)

    cargo, items = pairs(low, high, CARGO)
    base = pattern(cargo, items, 20, CRITICAL)
    check(base == '011111', 'Cargo baseline')
    groups = defaultdict(list)
    for extra in sorted(items - CRITICAL):
        groups[pattern(cargo, items, 20, CRITICAL | {extra})].append(extra)
    check({k: len(v) for k, v in groups.items()} == {base: 15, '000000': 4, '011010': 2, '000101': 1}, 'promotion')
    check(groups['011010'] == ['route_feasible', 'tow_within_limit'] and groups['000101'] == ['tow_leg1'], 'specific items')
    for k, v in groups.items():
        print('加一项必过：', k, len(v), ', '.join(v))
    for size in (1, 2):
        changes = [s for s in combinations(sorted(CRITICAL), size)
                   if pattern(cargo, items, 20, CRITICAL.difference(s)) != base]
        check(changes == ([] if size == 1 else [('ground_speed', 'total_time_value')]), 'demotion')
        print(f'取消 {size} 项必过（仍计分）能改变判型的组合：', changes)
    thresholds = {n: pattern(cargo, items, n, CRITICAL) for n in (19, 20, 21, 22, 23)}
    check(list(thresholds.values()) == [base, base, base, '011010', '000000'], 'quantity')
    print('只改数量线：', thresholds)


if __name__ == '__main__':
    main()
