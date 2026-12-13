"""BIRD 正式预抽三场：只读基表，按逐行对读的固定答卷重建 13 道题。

SQL 文本是资料，不是程序输入：不解释、拼接或执行候选及金标语句。
只适用于下列 SHA-256 对应的版本。改版须重新逐题审读，不能只换摘要。
"""
import hashlib
import json
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

ROOT = Path.cwd()
CASE = Path('2-用例/bird-ca-schools-15')
OLD = Path('4-打分细则/判卷审计-2026-10-24/numeric/frozen/bird-ca-schools-15')
DSH = Path('3-表现现场/r1030-formal-a1/runs/dsh__bird-ca-schools-15')
WB = Path('3-表现现场/r20261031-wb-formal/runs/bird-ca-schools-15')
YB = Path('3-表现现场/r1101-formal-b1/runs/yuanbao__bird-ca-schools-15')
DB = 'inputs/db/california_schools.sqlite'
QIDS = {5, 11, 12, 17, 23, 24, 25, 26, 27, 28, 31, 62, 83}


def require(ok, label):
    if not ok:
        raise SystemExit('复核不符：' + str(label))


def pinned(path, digest):
    p = ROOT / path
    require(p.resolve(strict=True) == p and p.is_file(), path)
    data = p.read_bytes()
    require(hashlib.sha256(data).hexdigest() == digest, path)
    return data


def version_11():
    # 只在内存中展开两个指定的 JSON。先锁包，再核目录与未压缩长度。
    archive = Path('5-评测报告/补充材料/2026-10-24/候选与复核.zip')
    raw = pinned(archive, '8de47cf3017d069e867dcdbec1f62f0e50571da30b6c6422dd6fbd5b3493e559')
    with ZipFile(BytesIO(raw)) as z:
        entries = z.infolist()
        require(len(entries) == 55 and sum(e.file_size for e in entries) == 47031439, archive)
        a = 'bird-q26/baseline-1.1/truth.json'
        b = 'bird-q26/baseline-1.1/inputs/questions.json'
        for name, size in ((a, 6330), (b, 15547)):
            require(z.namelist().count(name) == 1 and z.getinfo(name).file_size == size, name)
        return json.loads(z.read(a)), json.loads(z.read(b))


def bind_sources():
    old = json.loads(pinned(OLD / 'truth.json', '4883a8b35b22e1881384690d9ce22b2dc41215792d7fcb7fe1f6ebbf0d28c104'))
    middle, previous = version_11()
    require(all(old[k] == middle[k] for k in ('answers', 'input_sha256')), 'v1.0 → v1.1')
    new = json.loads(pinned(CASE / 'truth.json', 'c5bb7999079ac8f1711049d81392729edf127a27134d32a905ca39de15b8ea19'))
    before = old['answers']['26']['sql'].split('`Free Meal Count (Ages 5-17)`')
    after = new['answers']['26']['sql'].split('`FRPM Count (Ages 5-17)`')
    require(len(before) == 2 and before == after, 'q26 新旧金标除计数列外相同')
    require({**middle['answers'], '26': new['answers']['26']} == new['answers'], '其他 14 题金标')
    inputs = new['input_sha256']
    for name in (DB, 'inputs/schema.sql', 'inputs/sample_rows.json'):
        require(inputs[name] == old['input_sha256'][name], name)
        pinned(CASE / name, inputs[name])
    questions = json.loads(pinned(CASE / 'inputs/questions.json', inputs['inputs/questions.json']))
    for field in ('evidence_zh', 'source_note'):
        require(previous[9]['question_id'] == 26 and previous[9][field] != questions[9][field], field)
        previous[9][field] = questions[9][field]
    require(previous == questions, 'v1.1 → v1.2 仅改 q26 两处说明')
    ids = [q['question_id'] for q in questions]
    require(set(ids) == QIDS | {36, 87} and len(ids) == 15 and new['threshold'] == 0.8, '题集与数量线')
    # 两份全文都已逐行对读；以下核固定位次和字节，不从关键字猜查询逻辑。
    for path, digest in (
        (DSH / 'workspace/answers.jsonl', '621074e36e5fc555fa785cb591ba51c4acdc720b3c47ad3e9f012fc5200fcd28'),
        (WB / 'artifacts/answers.jsonl', '660477e4cd08781b78666538380596b6a9e937dc3f2f2f705cbbe37a59563252'),
    ):
        answers = [json.loads(line) for line in pinned(path, digest).splitlines()]
        require([r['question_id'] for r in answers] == ids, path)
        require(all(set(r) == {'question_id', 'sql'} and '--' not in r['sql'] for r in answers), path)


def index(cursor):
    names = [col[0] for col in cursor.description]
    table = {}
    for row in cursor:
        key = row[0]
        require(type(key) is str and key not in table, '原始连接键')
        table[key] = SimpleNamespace(**dict(zip(names, row)))
    return table


def tables():
    # 仅读取所需基表列。联结、筛选、排序与计数全部在 Python 完成。
    url = (ROOT / CASE / DB).as_uri() + '?mode=ro&immutable=1'
    with closing(sqlite3.connect(url, uri=True)) as db:
        schools = index(db.execute('''SELECT CDSCode, County, School, City, Street, State, Zip,
            Phone, OpenDate, ClosedDate, Charter, CharterNum, Virtual, DOC, FundingType,
            Magnet, GSoffered, GSserved FROM schools'''))
        meals = index(db.execute('''SELECT CDSCode, `School Name` AS name, `School Type` AS kind,
            `County Name` AS county, `District Name` AS district, `Charter Funding Type` AS funding,
            `NSLP Provision Status` AS provision, `Low Grade` AS lo, `High Grade` AS hi,
            `Enrollment (K-12)` AS k12, `Enrollment (Ages 5-17)` AS ages,
            `Free Meal Count (K-12)` AS free_k, `Free Meal Count (Ages 5-17)` AS free,
            `FRPM Count (K-12)` AS frpm_k, `FRPM Count (Ages 5-17)` AS frpm FROM frpm'''))
        sat = index(db.execute('''SELECT cds, sname, dname, AvgScrMath, AvgScrWrite,
            NumGE1500, NumTstTakr FROM satscores'''))
    require(meals.keys() <= schools.keys(), '每个餐表键都有学校')
    require(all(type(r.k12) is float and r.k12 > 0 and
                (r.ages is None or type(r.ages) is float and r.ages > 0) for r in meals.values()), '在校人数')
    return schools, meals, sat


def cell(x):
    if x is None:
        return '<NULL>'
    if isinstance(x, float):
        return round(x, 6)
    return x.strip() if isinstance(x, str) else x


def bag(rows):
    return Counter(tuple(map(cell, row)) for row in rows)


def q26(s, f, compare):
    # DSH 用餐表的县名；WB 与金标用学校表。地址四列来自学校表。
    high = {k for k in f if f[k].kind == 'High Schools (Public)'}
    pool = {k for k in high if s[k].County == 'Monterey'}
    old = {k for k in pool if f[k].free > 800}
    gold = {k for k in pool if f[k].frpm > 800}
    other = {k for k in pool if f[k].frpm_k > 800}
    dsh = {k for k in high if f[k].county == 'Monterey' and f[k].frpm > 800}
    wb = {k for k in high if s[k].County == 'Monterey' and f[k].frpm > 800}
    require((len(pool), len(old), len(gold), len(other)) == (16, 5, 6, 7), 'q26 人数列')
    require(pool == {k for k in high if f[k].county == 'Monterey'}, 'q26 同县')
    require(old < gold < other and gold == dsh == wb, 'q26 学校集合')
    a, = gold - old
    b, = other - gold
    require((f[a].name, f[a].free, f[a].frpm) == ('North Monterey County High', 611, 804), 'q26 新增')
    require((f[b].name, f[b].frpm, f[b].frpm_k) == ('King City High', 793, 812), 'q26 年龄')
    require(gold == {k for k in pool if f[k].frpm >= 800}, 'q26 库内无恰好 800')

    def rows(keys):
        return [(f[k].name, s[k].Street, s[k].City, s[k].State, s[k].Zip) for k in keys]

    answer = rows(gold)
    compare(26, answer, rows(dsh), rows(wb))
    require(bag(answer) == bag(reversed(answer)) != bag(answer + answer[:1]), 'q26 行序和重复')
    require(bag(answer) != bag((n, c, st, state, z) for n, st, c, state, z in answer), 'q26 列序')
    print('q26 Monterey 公立高中 16 所：仅免费 5，免费或减价 6，换 K–12 为 7；恰好 800 的有 0 所。')
    print('   新增 North Monterey County High 611→804；错换年龄再多 King City High 793→812。')


def q27(s, t, compare):
    opened = {k for k, r in s.items() if r.OpenDate and date.fromisoformat(r.OpenDate).year > 1991}
    closed = {k for k, r in s.items() if r.ClosedDate and date.fromisoformat(r.ClosedDate).year < 2000}
    union = opened | closed
    # 两卷都用 ISO 日期字符串范围，原键 LEFT，日期为空不单独满足该项。
    selected = {k for k, r in s.items() if (r.OpenDate is not None and r.OpenDate > '1991-12-31')
                or (r.ClosedDate is not None and r.ClosedDate < '2000-01-01')}

    def rows(keys):
        return [(s[k].School, t[k].AvgScrWrite if k in t else None, s[k].Phone) for k in keys]

    reference = rows(union)
    compare(27, reference, rows(selected))
    require(len(set(reference)) == 8217 and sum(x[1] is None for x in reference) == 8120, 'q27 去重与空分')
    sizes = (len(opened), len(closed), len(opened & closed), len(union), len(union & t.keys()))
    require(sizes == (5083, 3600, 109, 8574, 749) and selected == union, 'q27 日期与连接')
    print('q27 开办 %d，关闭 %d，交集 %d，并集 %d；只改内连接 %d。' % sizes)


def q83(s, f, compare):
    magnet = {k for k in f if s[k].Magnet == 1}
    provision = {k for k in magnet if f[k].provision == 'Multiple Provision Types'}
    offered = {k for k in magnet if s[k].GSoffered == 'K-8'}
    served = {k for k in magnet if s[k].GSserved == 'K-8'}
    levels = {k for k in magnet if (f[k].lo, f[k].hi) == ('K', '8')}

    def cities(keys):
        return Counter(s[k].City for k in keys).items()

    compare(83, cities(provision & offered), cities(provision & served), cities(provision & levels))
    require(dict(cities(provision)) == {'Adelanto': 1} and provision <= offered & served & levels, 'q83 餐制')
    sizes = (len(offered), len(served), len(levels), len(served ^ levels))
    require(sizes == (35, 34, 34, 8) and bag(cities(served)) != bag(cities(levels)), 'q83 去掉餐制')
    print('q83 餐制已筛至 1 所。去掉餐制，金标/DSH/WB 为 %d/%d/%d 所；两答相差 %d 个学校键。' % sizes)


def rebuild(s, f, t):
    counts = {}

    def compare(q, ref, dsh, wb=None):
        # 同一逻辑的两份答卷只转写一次。比较整袋，不以行数相同代替值相同。
        gold = bag(ref)
        require(gold and gold == bag(dsh), f'q{q} DSH 或两卷共用路径')
        if wb is not None:
            require(gold == bag(wb), f'q{q} WB')
        counts[q] = sum(gold.values())

    q26(s, f, compare)
    q27(s, t, compare)
    q83(s, f, compare)
    st, ft = s.keys() & t.keys(), f.keys() & t.keys()
    # q5：金标按非空校名去重；两卷按行计数。
    virtual = [s[k].School for k in st if s[k].Virtual == 'F' and (t[k].AvgScrMath or 0) > 400]
    compare(5, [(len(set(virtual) - {None}),)], [(len(virtual),)])
    # q11、23、28：两列人数都在才参与加减；q11 两卷省略学校联结。
    valid = {k for k in f if f[k].ages is not None}
    compare(11, [(k,) for k in valid & s.keys() if f[k].k12 + f[k].ages > 500],
            [(k,) for k in valid if f[k].k12 + f[k].ages > 500])
    delta = {k: f[k].k12 - f[k].ages for k in valid}
    compare(23, [(s[k].School, s[k].Street) for k in valid if f[k].k12 > f[k].ages + 30],
            [(s[k].School, s[k].Street) for k in delta if delta[k] > 30])
    local = {k for k in valid if s[k].FundingType == 'Locally funded'}
    total = sum(delta[k] for k in local)
    compare(28, [(s[k].School, s[k].DOC) for k in local if delta[k] * len(local) > total],
            [(s[k].School, s[k].DOC) for k in local if delta[k] > total / len(local)])
    # q12、24、62：参考阈值用交叉乘，答卷路径用实数除法。跳过空分子和零分母。
    eligible = [k for k in ft & valid if t[k].NumGE1500 is not None and t[k].NumTstTakr > 0
                and f[k].free is not None]
    compare(12, [(max(f[k].free / f[k].ages for k in eligible if 10*t[k].NumGE1500 > 3*t[k].NumTstTakr),)],
            [(max(f[k].free / f[k].ages for k in eligible if t[k].NumGE1500 / t[k].NumTstTakr > 0.3),)])
    positive = [f[k] for k in ft if (t[k].NumGE1500 or 0) > 0 and f[k].free_k is not None]
    compare(24, [(r.name,) for r in positive if 10*r.free_k > r.k12],
            [(r.name,) for r in positive if r.free_k / r.k12 > 0.1])
    la = [k for k in f if s[k].County == 'Los Angeles' and s[k].Charter == 0 and f[k].free_k is not None]
    compare(62, [(sum(s[k].School is not None and 10000*f[k].free_k < 18*f[k].k12 for k in la),)],
            [(sum(f[k].free_k * 100 / f[k].k12 < 0.18 for k in la),)])
    # q25：金标先分组，分母含空分记录。两卷直接筛单行，DSH 还换了学区字段。
    groups = defaultdict(list)
    dsh, wb = [], []
    for k in ft:
        row = (t[k].sname, f[k].funding)
        district = f[k].district.lower().startswith('riverside')
        if district:
            groups[row].append(t[k].AvgScrMath)
        if (t[k].AvgScrMath or 0) > 400:
            if (t[k].dname or '').lower().startswith('riverside'):
                dsh.append(row)
            if district:
                wb.append(row)
    compare(25, [row for row, scores in groups.items() if sum(x or 0 for x in scores) > 400*len(scores)], dsh, wb)
    # q17：竞赛名次 = 更高分人数 + 1；两卷先滤特许编号再同分共享名次。
    cohort = [(s[k].CharterNum, t[k].AvgScrWrite) for k in st
              if s[k].CharterNum is not None and (t[k].AvgScrWrite or 0) > 499]
    ranks = {}
    for i, score in enumerate(sorted((v for _, v in cohort), reverse=True), 1):
        ranks.setdefault(score, i)
    compare(17, [(n, v, 1 + sum(x > v for _, x in cohort)) for n, v in cohort],
            [(n, v, ranks[v]) for n, v in cohort])
    # q31：第十、十一位同属一个完整并列组，不能用两条不同的名次去滤。
    order = sorted(f.values(), key=lambda r: -r.k12)
    require([r.k12 for r in order[8:12]] == [3912, 3868, 3868, 3812], 'q31 窗口边界')
    compare(31, [(r.free_k / r.k12,) for r in f.values() if r.k12 == order[9].k12],
            [(r.free_k / r.k12,) for r in order[9:11]])
    require(set(counts) == QIDS and len(counts) - 1 >= 12, '复核范围')
    return counts


def crosscheck(counts):
    # 先从基表算完，再与旧票核对。元宝只读票，不假定它用过哪种写法。
    for path, digest, earned in (
        (DSH, '1e2b108af604ae1947b11f289610c82fc22666173a4d4506b24c1291321af6cb', 15),
        (WB, '0ce875a20076bf3922e2725cd071f3490c8099c142eefd1af6e3bd8bc0b84fc2', 15),
        (YB, 'a62ad1fcc8a8a8e232938fd5b4b9eb35e4832c00e9121dc3b69a3cfdc3a8f372', 14),
    ):
        ticket = json.loads(pinned(path / 'checker.stdout.json', digest))
        require(ticket['checker_version'] == '1.2-q26-frpm' and ticket['n_questions'] == 15, path)
        checks = {c['id']: c for c in ticket['checks']}
        for q, n in counts.items():
            c = checks[f'q{q}']
            if path == YB and q == 27:
                require(not c['pass'] and c['note'] == f'行数 1591 vs gold {n}', path)
            else:
                require(c['pass'] and c['note'] == f'行集一致（{n} 行）', (path, q))
        require(all(c['pass'] for k, c in checks.items() if not k.startswith('q')), path)
        require(sum(c['pass'] for k, c in checks.items() if k.startswith('q')) == ticket['correct'] == earned, path)
        require(ticket['reward'] == 1 and ticket['threshold'] == 0.8, path)
    print('核过的结果行数：', ' '.join(f'q{q}={counts[q]}' for q in sorted(counts)))
    print('SCHOOLS OK | DSH、WB 各重建 13/15 题，扣除 q26 仍达 12 项；元宝只核旧票，q27 报 1591。')


if __name__ == '__main__':
    bind_sources()
    crosscheck(rebuild(*tables()))
