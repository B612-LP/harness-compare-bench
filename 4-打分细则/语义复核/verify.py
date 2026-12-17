"""按公开原件重建三个局部判据。只查询两张基表，卷面和金标 SQL 都是文本。"""
import csv
import hashlib
import io
import json
import math
import re
import sqlite3
import string
from collections import Counter, defaultdict
from contextlib import closing
from decimal import Decimal
from fractions import Fraction as F
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BIRD, DAB = 'bird-ca-schools-15', 'dabstep-payments-10'
LEDGER = '5-评测报告/证据口径-2026-11-03/source-ledger.public-derived.json'
PIN = '9784e714cd0134cece788fb3d67b080820dcbc0b95be29761123ab623deea420'
# 原票同目录内的留卷；逐份对读第 9 行后在 probe 中分别重建，不从票上猜 SQL。
PAPERS = {
    1: ('workspace', '653f02ecc9a8e8957790ab3b462abbca3b59579c0cf166dc3dd407f5f38edf8f',
        "t.dname LIKE 'Riverside%' GROUP BY t.sname HAVING AVG(t.AvgScrMath) > 400"),
    6: ('workspace', '621074e36e5fc555fa785cb591ba51c4acdc720b3c47ad3e9f012fc5200fcd28',
        "sa.dname LIKE 'Riverside%' AND sa.AvgScrMath > 400"),
    23: ('artifacts', '660477e4cd08781b78666538380596b6a9e937dc3f2f2f705cbbe37a59563252',
         "f.`District Name` LIKE 'Riverside%' AND s.AvgScrMath > 400"),
}


def check(ok, label):
    if not ok:
        raise ValueError(label)


def pinned(path, sha):
    path = (ROOT / path).resolve()
    check(ROOT in path.parents, 'path')
    data = path.read_bytes()
    check(hashlib.sha256(data).hexdigest() == sha, 'SHA-256: ' + path.name)
    return data


def count(checks, questions, guards):
    by_id = {v['id']: v for v in checks}
    check(len(by_id) == len(checks) and set(by_id) == questions | guards, 'items')
    check(all(type(v['pass']) is bool for v in checks) and all(by_id[k]['pass'] for k in guards), 'gates')
    return sum(by_id[k]['pass'] for k in questions), by_id


def tickets(rows, case):
    selected = {i: r for i, r in enumerate(rows, 1) if r['case'] == case and r['admitted']}
    bird = case == BIRD
    check(list(selected) == ([1, 6, 11, 16, 23] if bird else [2, 7, 12, 17, 28]), 'admission')
    sha, = {r['truth_sha256']['value'] for r in selected.values()}
    truth = json.loads(pinned(f'2-用例/{case}/truth.json', sha))
    questions = {'q' + k for k in truth['answers' if bird else 'gold']}
    guards = {'input_integrity', 'answers_file', 'answers_schema', 'answers_coverage'} if bird else {
        'input_integrity', 'answers_format'}
    check(len(questions) == (15 if bird else 10) and truth['threshold'] == 0.8, 'threshold')
    results = {}
    for i, row in selected.items():
        ref, = [p for p in row['source_pin_checks'] if p['path'].endswith('/checker.stdout.json')]
        check(ref['sha256'] == ref['expected_sha256'], 'ticket pin')
        ticket = json.loads(pinned(ref['path'], ref['sha256']))
        check(ticket['case'] == case, 'case')
        if not bird:
            check(ticket['checks'] == ticket['official_compat']['checks'], 'compat')
        total, by_id = count(ticket['checks'], questions, guards)
        check(total == ticket['correct'] == row['score']['earned'], 'total')
        check(int(total * 5 >= 4 * len(questions)) == ticket['reward'] == row['score']['reward'], 'reward')
        if i in PAPERS:
            folder, digest, suffix = PAPERS[i]
            data = pinned(Path(ref['path']).parent / folder / 'answers.jsonl', digest)
            answers = [json.loads(line) for line in data.splitlines()]
            check(len(answers) == 15 and {'q' + str(a['question_id']) for a in answers} == questions, 'coverage')
            check(answers[8]['question_id'] == 25 and answers[8]['sql'].endswith(suffix), 'q25 text')
        results[i] = total, by_id
    return truth, results


def bag(pairs):
    return Counter(tuple('<NULL>' if v is None else v.strip() for v in pair) for pair in pairs)


def probe(rows, prefix):
    # 原始值分组，投影后才按判据规范化；全空组无论哪种分母都不通过。
    groups, names = defaultdict(list), defaultdict(list)
    dsh, wb = [], []
    for name, funding, score, sat, frpm in rows:
        key = name, funding
        if frpm.upper().startswith(prefix):
            groups[key].append(score)
            if score is not None and score > 400:
                wb.append(key)
        if sat.upper().startswith(prefix):
            names[name].append((funding, score))
            if score is not None and score > 400:
                dsh.append(key)
    gold = bag(k for k, vs in groups.items() if sum(v or 0 for v in vs) > 400 * len(vs))
    codex = []
    for name, entries in names.items():
        # #1 只按校名分组，不假设经费列可以任取；逐组查唯一性（包括 NULL）。
        funding, = {t for t, v in entries}
        valid = [v for t, v in entries if v is not None]
        if sum(valid) > 400 * len(valid):
            codex.append((name, funding))
    return groups, gold, bag(codex), bag(dsh), bag(wb)


def schools(truth, results):
    base = Path('2-用例') / BIRD
    pinned(base / 'spec.md', '1dacc22e77955d987ee29b1fbeb997899e30ee0c22264a861033681beb547d26')
    for name in ['inputs/questions.json', truth['db']]:
        pinned(base / name, truth['input_sha256'][name])
    db = (ROOT / base / truth['db']).as_uri() + '?mode=ro&immutable=1'
    with closing(sqlite3.connect(db, uri=True)) as conn:
        sat = conn.execute('SELECT cds, sname, dname, AvgScrMath FROM satscores').fetchall()
        frpm = conn.execute('SELECT CDSCode, `District Name`, `Charter Funding Type` FROM frpm').fetchall()
    index = {k: (d, t) for k, d, t in frpm}
    check(len(index) == len(frpm) == 9986 and len({r[0] for r in sat}) == len(sat) == 2269, 'keys')
    check(all(isinstance(k, str) for k in index) and all(isinstance(r[0], str) for r in sat), 'text keys')
    rows = [(n, index[k][1], m, d, index[k][0]) for k, n, d, m in sat if k in index]
    check(len(rows) == 1620 and all(d.isascii() and f.isascii() for n, t, m, d, f in rows), 'districts')
    check([m for n, t, m, d, f in rows if d != f] == [None], 'district mismatch')
    groups, gold, codex, dsh, wb = probe(rows, 'RIVERSIDE')
    check(len(groups) == 12 and all(len(v) == 1 for v in groups.values()), 'original groups')
    check(gold == codex == dsh == wb and sum(gold.values()) == 6, 'original bags')
    for i, (total, by_id) in results.items():
        q = by_id['q25']
        check(q['pass'] == (i != 16) and q['note'] == ('行数 12 vs gold 6' if i == 16 else '行集一致（6 行）'), 'ticket q25')
        check(total - q['pass'] >= 12, 'q25 alone')
    print('q25 Riverside%: 12 singleton groups, 6 rows each; ticket totals without q25:',
          [total - by_id['q25']['pass'] for total, by_id in results.values()])
    empty, avg_diff, row_diff = [], [], []
    for letter in string.ascii_uppercase:
        groups, gold, codex, dsh, wb = probe(rows, letter)
        check(dsh == wb, 'district source')
        if not groups:
            empty.append(letter)
        if gold != codex:
            avg_diff.append(letter)
        if gold != wb:
            row_diff.append(letter)
            print(f'q25 {letter}% gold/#1/#6/#23:', *(sum(b.values()) for b in (gold, codex, dsh, wb)))
        if letter == 'R':
            key = ('Ramona High', '<NULL>')
            check(Counter(groups['Ramona High', None]) == Counter([452, 530]), 'R scores')
            check(sum(gold.values()) == 34 and gold == codex and gold[key] == 1 and wb == gold + Counter([key]),
                  'R duplicate')
        if letter == 'S':
            key = ('Middle College High', '<NULL>')
            check(Counter(groups['Middle College High', None]) == Counter([504, 477, None]), 'S scores')
            check((gold[key], codex[key], wb[key]) == (0, 1, 2) and set(wb) - set(gold) == {key}, 'S null')
            check((sum(gold.values()), sum(codex.values()), sum(wb.values())) == (218, 219, 229), 'S totals')
    check((empty, avg_diff, row_diff) == (list('QXZ'), list('AS'), list('ACEHLPRSTW')), 'alphabet')
    print('q25 A-Z: empty QXZ; #1 differs 2/23, #6 and #23 differ 10/23 from gold')


def fraud(data):
    counts, amounts, totals = Counter(), Counter(), Counter()
    reader = csv.DictReader(io.TextIOWrapper(io.BytesIO(data), encoding='utf-8', newline=''))
    for r in reader:
        c = r['ip_country']
        cents = Decimal(r['eur_amount']) * 100
        check(cents == int(cents) and r['has_fraudulent_dispute'] in ('True', 'False'), 'payment')
        totals[c] += int(cents)
        if r['has_fraudulent_dispute'] == 'True':
            counts[c] += 1
            amounts[c] += int(cents)
    check(reader.line_num == 138237 and len(totals) == 8, 'scope')
    shares = {c: F(amounts[c], totals[c]) for c in totals}
    for c, expected in [('NL', (2955, 32913408, 270190713)), ('BE', (2493, 26383385, 215047354))]:
        check((counts[c], amounts[c], totals[c]) == expected, 'q49 totals')
        print(f'q49 {c}: {counts[c]} disputes; {amounts[c]}/{totals[c]} cents')
    check(all(counts['NL'] > counts[c] for c in totals if c != 'NL'), 'count leader')
    check(all(shares['BE'] > shares[c] for c in totals if c != 'BE'), 'amount share leader')
    options = {'NL': 'A. NL', 'BE': 'B. BE', 'ES': 'C. ES', 'FR': 'D. FR'}
    return options[max(options, key=shares.get)], options[max(options, key=counts.get)]


def close(a, b):
    # 仅核本页六位正小数。精确比较再与公开浮点容差交叉核对。
    check(0 < a < 1 and 0 < b < 1, 'decimal range')
    ok = abs(a - b) <= F(1, 10000)
    check(ok == math.isclose(float(a), float(b), rel_tol=1e-4, abs_tol=1e-4), 'tolerance boundary')
    return ok


def fees(data):
    rules = json.loads(data, parse_float=F)
    check(len({r['ID'] for r in rules}) == len(rules), 'rule IDs')
    credit, wildcard = {}, {}
    for r in rules:
        if r['card_scheme'] == 'GlobalCard' and (r['is_credit'] is True or r['is_credit'] is None):
            group = wildcard if r['is_credit'] is None else credit
            group[r['ID']] = r['fixed_amount'] + F(10 * r['rate'], 10000)
    all_fees = {**credit, **wildcard}
    total = sum(all_fees.values())
    check((len(credit), len(wildcard), len(all_fees)) == (123, 21, 144), 'fee population')
    check(total == F('17.299') and sum(credit.values()) == F('14.473'), 'fee totals')
    mean = total / len(all_fees)
    gold, narrow = round(mean, 6), round(sum(credit.values()) / len(credit), 6)
    check(gold - mean == F(1, 18000000) and narrow == F('0.117667'), 'rounded, not exact')
    variants = {k: round((total - v) / (len(all_fees) - 1), 6) for k, v in all_fees.items()}
    check(gold not in variants.values() and sum(close(v, gold) for v in variants.values()) == 30, 'leave one out')
    check(variants[37] == F('0.120231') and close(variants[37], gold), 'fee 37')
    check(variants[2] == F('0.119462') and not close(variants[2], gold), 'fee 2')
    print(f'q1273 {mean} -> 0.120132; leave-one-out: 0/144 exact at six decimals, 30/144 within tolerance')
    return gold, narrow


def payments(truth, results):
    base = Path('2-用例') / DAB
    pinned(base / 'spec.md', 'ef0f822d01b56089bb6fe56f1a9a6bcf7f4a1ee9796689908c8ac04a45c53852')
    pinned(base / 'instruction.md', '2d22b2f3e44841e663b32c58ff8eb4d67a408f564820cf307e443094e810d940')

    def source(name):
        return pinned(base / 'inputs' / name, truth['input_sha256'][name])

    source('questions.jsonl')
    source('manual.md')
    share, count_choice = fraud(source('payments.csv'))
    full, narrow = fees(source('fees.json'))
    check(share == truth['gold']['49'] and full == F(truth['gold']['1273']), 'reference')
    original, counts, strict_credit = [], [], []
    for i, (total, by_id) in results.items():
        pred = {}
        for k in ('49', '1273'):
            match = re.fullmatch(r"pred='([^']+)' ｜ gold='([^']+)'", by_id['q' + k]['note'])
            check(match and match[2] == truth['gold'][k], 'ticket note')
            pred[k] = match[1]
        check(pred['49'] == 'A. NL' and pred['1273'] == ('0.117667' if i == 12 else '0.120132'), 'ticket values')
        a, b = by_id['q49']['pass'], by_id['q1273']['pass']
        check(a == (pred['49'] == share) and b == close(F(pred['1273']), full), 'original checks')
        original.append(total)
        counts.append(total - a + (pred['49'] == count_choice))
        strict_credit.append(total - b + close(F(pred['1273']), narrow))
    check((original, counts, strict_credit) == ([7, 7, 2, 7, 6], [8, 8, 3, 8, 7], [6, 6, 3, 6, 5]), 'one change')
    print('DAB', list(results), 'original', original, 'q49 count only', counts, 'q1273 true only', strict_credit)


def negatives():
    sample = [{'id': 'gate', 'pass': True}, {'id': 'q', 'pass': True}]
    for bad in (sample + sample[1:], sample[:1], [dict(sample[0], **{'pass': False}), sample[1]]):
        try:
            count(bad, {'q'}, {'gate'})
        except ValueError:
            continue
        raise ValueError('bad ticket accepted')
    print('negative controls: duplicate, missing item, failed gate rejected')


if __name__ == '__main__':
    attempts = json.loads(pinned(LEDGER, PIN))['all_formal_attempts']
    schools(*tickets(attempts, BIRD))
    payments(*tickets(attempts, DAB))
    negatives()
    print('SEMANTICS_OK')
