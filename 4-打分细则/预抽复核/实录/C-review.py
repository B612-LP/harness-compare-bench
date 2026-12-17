"""离线初核：仅适用下列字节，不是通用 SQL 或作答执行器。Python 3.9+。"""
from collections import Counter, defaultdict
from contextlib import closing
from datetime import date
from difflib import SequenceMatcher
from hashlib import sha256
from itertools import groupby
from math import ceil, isclose, isfinite
from pathlib import Path
import json
import re
import sqlite3

ROOT = Path(__file__).resolve().parent
SHA256 = {
    '72763404.jsonl': 'b97ea004f488834145d22d18a0b5461c721dd77800295b2bff69bef415dfaf2b',
    '8cd4d4dd.jsonl': '5c71f55a5f1a0500587bd61a8955588288011e50dac1c12d1b813ba672d70c89',
    'a50aa753.jsonl': '660477e4cd08781b78666538380596b6a9e937dc3f2f2f705cbbe37a59563252',
    'c69c5d56.jsonl': '28cdbde2315a900b3ee8e5f5064c2d2527baaaf278e5f6ecf6bf7951e86cebc1',
    'e9ec2b2e.jsonl': '621074e36e5fc555fa785cb591ba51c4acdc720b3c47ad3e9f012fc5200fcd28',
    'f173936b.jsonl': '2ab4c1a081ea90afe05312269936b4ba383e0b21ff49ef93671fd59449ef471f',
    'base.sqlite': 'a9e7d92a47c0d247d76a7a4acd76a4764f430f4d711e9e6809f399a9bf72322d',
    'pay-ref.json': '9e6e395fc7b0e5cf60238b8c3ab30fdaa399422fc047f554f0198488156e46d8',
    'sql-ref.json': 'c5bb7999079ac8f1711049d81392729edf127a27134d32a905ca39de15b8ea19',
    'tariff.txt': '01dfc97624f27ca712968aeba6c71d21d79c1bfd91417f3b114cbf5f9c8d5d94',
}
PAY = ('72763404', '8cd4d4dd', 'c69c5d56', 'f173936b')
A, B = SQL = ('a50aa753', 'e9ec2b2e')
SKIP = {36, 87}


def check(ok, what):
    if not ok:
        raise ValueError(what)  # 不回显原始数据


def load_paper(label, ids, key, field):
    rows = {}
    for raw in (ROOT / (label + '.jsonl')).read_text(encoding='utf-8').splitlines():
        if not raw.strip():
            continue
        r = json.loads(raw)
        check(isinstance(r, dict) and type(r.get(key)) in (str, int), '题号类型')
        q = str(r[key]).strip()
        check(q in ids and q not in rows and isinstance(r.get(field), str), '题号重复、未知或正文类型错误')
        check(field != 'sql' or r[field].strip(), '空 SQL')
        rows[q] = r[field] if field == 'answer' else None  # SQL 文本只看结构，逻辑由下文手工转写
    check(rows.keys() == ids.keys(), '缺题')
    return rows


# 只重建 tariff.txt 所述 DABstep 兼容路径在这四份卷上的行为；先核对适用域。
# 口径来源：Adyen + Hugging Face，DABstep，CC BY 4.0。
def words(x, y):
    a, b = (s.strip().lower() for s in (x, y))
    check(not re.search(r'[\d,;]', a + b), '文本变体')
    if re.sub(r'\W', '', a) == re.sub(r'\W', '', b):
        return True
    left, right = (re.findall(r'\w+', t) for t in (a, b))
    if min(len(left), len(right)) == 1:
        return set(left) <= set(right) or set(right) <= set(left)
    return SequenceMatcher(None, a, b).ratio() > .95


def ids_of(text):
    # 有逗号后空白，故不是千分位数字；每项是无前导零且 <10000 的正整数。
    # 此域内不同整数差至少 1，舍入和容差都不能把它们判同，故字典序逐项比较等价于计重比较。
    check(re.fullmatch(r'[1-9]\d{0,3}(?:,\s+[1-9]\d{0,3})+', text), '列表变体')
    return Counter(map(int, text.split(',')))


def amount(q, s):
    code, _, number = s.strip().rpartition(':')
    if q == '2697':
        check(re.fullmatch('[a-zA-Z]+', code), 'ACI 变体')
    else:
        check(':' not in s, '数字有前缀')
    check(re.fullmatch(r'[+-]?\d+\.\d+', number) and isfinite(float(number)), '数字变体')
    return code.upper(), float(number)


def pay_pair(q, x, y, tol):
    if q in ('5', '49', '70'):
        ok = words(x, y)
        return ok, ok, '文本' + ('相符' if ok else '不符')
    if q in ('1464', '1681', '1753'):
        a, b = ids_of(x), ids_of(y)
        n = lambda counts: sum(counts.values())
        return a == b, a == b, f'项数{n(a)}/{n(b)} 缺{n(b-a)} 多{n(a-b)}'
    check(q in ('1273', '1305', '1871', '2697'), '未知题型')
    c, u = amount(q, x)
    d, v = amount(q, y)
    # 在已核格式中，兼容模式只能抽到这一个无符号数，不看字母。
    m, n = abs(u), abs(v)
    normal = isclose(m, n, **tol)
    if max(m, n) >= 1:
        digits = min(len(str(z).partition('.')[2]) for z in (m, n))
        normal |= round(m, digits) == round(n, digits)
    strict = normal
    if q in ('1871', '2697'):
        strict = c == d and (u < 0) == (v < 0) and isclose(u, v, **tol)
    note = f'绝对值之差{abs(m-n):.6g}'
    if (u < 0) != (v < 0):
        note += ' 异号'
    if c:
        note += ' ACI' + ('同' if c == d else '异')
    return normal, strict, note


def payments():
    ref = json.loads((ROOT / 'pay-ref.json').read_bytes())
    gold = ref['gold']
    check(len(gold) == ref['n_tasks'] == 10 and ref['scoring_contract']['default'] == 'official-compat', '支付口径')
    tol = {k: ref['scoring_contract'][k] for k in ('rel_tol', 'abs_tol')}
    line = ceil(len(gold) * ref['threshold'])
    print(f'支付：门槛 {line}/{len(gold)}，严格列仅改 1871、2697。')
    for label in PAY:
        ans = load_paper(label, gold, 'task_id', 'answer')
        checks = {q: pay_pair(q, ans[q], gold[q], tol) for q in gold}
        fail = [q for q, (ok, _, _) in checks.items() if not ok]
        alt = [q for q, (_, ok, _) in checks.items() if not ok]
        n = len(gold) - len(fail)
        print(label, '题号齐', f'兼容 {n}/{len(gold)}', '达标' if n >= line else '未达',
              '兼容错', ','.join(fail), f'严格 {len(gold)-len(alt)}/{len(gold)}', '严格错', ','.join(alt))
        print('  ' + '；'.join(f'{q} {r[2]}' for q, r in checks.items()))


# 原始库只有三个静态基表投影，无过滤、计算或二次 SQL。只在内存对齐学校联系列。
def index(cursor):
    out = {}
    for r in cursor:
        check(isinstance(r[0], str) and r[0] not in out, '连接键非唯一或非文本')
        out[r[0]] = r
    return out


def tables():
    uri = (ROOT / 'base.sqlite').as_uri() + '?mode=ro&immutable=1'
    with closing(sqlite3.connect(uri, uri=True)) as db:
        db.row_factory = sqlite3.Row
        schools = index(db.execute('''SELECT CDSCode, School, DOC, FundingType, County, Charter,
            Magnet, GSoffered, GSserved, City, Street, State, Zip, OpenDate, ClosedDate,
            Phone, Virtual, CharterNum FROM schools'''))
        meals = index(db.execute('''SELECT CDSCode, [Enrollment (K-12)] AS k, [Enrollment (Ages 5-17)] AS y,
            [Free Meal Count (K-12)] AS fk, [Free Meal Count (Ages 5-17)] AS fy,
            [FRPM Count (Ages 5-17)] AS ry, [School Name] AS title, [School Type] AS kind,
            [District Name] AS district, [Charter Funding Type] AS fund, [County Name] AS county,
            [Low Grade] AS lo, [High Grade] AS hi, [NSLP Provision Status] AS provision FROM frpm'''))
        tests = index(db.execute('''SELECT cds, NumGE1500, NumTstTakr, sname, dname,
            AvgScrMath, AvgScrWrite FROM satscores'''))
    check(all(s[v] is None or type(s[v]) is int for s in schools.values()
              for v in ('Charter', 'Magnet')), '学校标记类型')
    check(all(type(m['k']) is float and all(m[v] is None or type(m[v]) is float
              for v in ('y', 'fk', 'fy', 'ry')) for m in meals.values()), '餐表除法类型')
    check(all(type(t['NumTstTakr']) is int and all(t[v] is None or type(t[v]) is int
              for v in ('AvgScrMath', 'AvgScrWrite', 'NumGE1500')) for t in tests.values()), '成绩类型')
    return schools, meals, tests


def div(a, b):
    return None if a is None or not b else a / b


def above(x, bound):
    return x is not None and x > bound


def year(s):
    if s is not None:
        d = date.fromisoformat(s)
        check(d.isoformat() == s, '日期非规范')
        return d.year


def question25(joined, label):
    # 25：前缀只折叠 ASCII 大小写；参考按两列分组，两卷按行。
    pairs = []
    for f, t in joined:
        district = t['dname'] if label == B else f['district']
        if district and re.match('Riverside', district, re.I | re.ASCII):
            pairs.append(((t['sname'], f['fund']), t['AvgScrMath']))
    if label != 'ref':
        return [key for key, score in pairs if above(score, 400)]
    groups = defaultdict(list)
    for key, score in pairs:
        groups[key].append(score)
    # 键非空，故分母含空成绩。分子全空时条件不成立。
    return [key for key, scores in groups.items()
            if sum(x for x in scores if x is not None) / len(scores) > 400]


def transcript(data, label):
    ref = label == 'ref'
    sc, fr, sat = data
    fs = [(f, sc[i]) for i, f in fr.items() if i in sc]
    ft = [(f, sat[i]) for i, f in fr.items() if i in sat]
    st = [(s, sat[i]) for i, s in sc.items() if i in sat]
    res = {}
    # 5、11：DISTINCT 在裁剪空白之前；不假定餐表一定有对应学校。
    names = [s['School'] for s, t in st if s['Virtual'] == 'F' and above(t['AvgScrMath'], 400)]
    res[5] = [(len(set(names) - {None}) if ref else len(names),)]
    res[11] = [(i,) for i, f in fr.items() if (not ref or i in sc) and f['y'] is not None and f['k'] + f['y'] > 500]
    # 12、24：餐表数据类型上面已核，省略显式 REAL 转换也不会触发整数除法。
    ratios = [div(f['fy'], f['y']) for f, t in ft if above(div(t['NumGE1500'], t['NumTstTakr']), .3)]
    res[12] = [(max((v for v in ratios if v is not None), default=None),)]
    res[24] = [(f['title'],) for f, t in ft if above(div(f['fk'], f['k']), .1) and above(t['NumGE1500'], 0)]
    # 17：排名相同则随后按人数跳号。
    eligible = [(s['CharterNum'], t['AvgScrWrite']) for s, t in st
                if above(t['AvgScrWrite'], 499) and s['CharterNum'] is not None]
    ranked = []
    for _, peers in groupby(sorted(eligible, key=lambda x: -x[1]), key=lambda x: x[1]):
        rank = len(ranked) + 1
        ranked.extend((num, score, rank) for num, score in peers)
    res[17] = ranked
    # 23、28：AVG 只含本地资助且差非空的行。
    gap = [(s, f['k'] - f['y']) for f, s in fs if f['y'] is not None]
    res[23] = [(s['School'], s['Street']) for s, d in gap if d > 30]
    local = [(s, d) for s, d in gap if s['FundingType'] == 'Locally funded']
    avg = sum(d for s, d in local) / len(local)
    res[28] = [(s['School'], s['DOC']) for s, d in local if d > avg]
    res[25] = question25(ft, label)
    res[26] = [(f['title'], s['Street'], s['City'], s['State'], s['Zip']) for f, s in fs
               if (f['county'] if label == B else s['County']) == 'Monterey'
               and f['kind'] == 'High Schools (Public)' and above(f['ry'], 800)]
    # 27：从学校出发，缺成绩也保留，空日期不独立满足任一条件。
    res[27] = []
    for i, s in sc.items():
        op, cl = s['OpenDate'], s['ClosedDate']
        if ref:
            yo, yc = year(op), year(cl)
            keep = above(yo, 1991) or (yc is not None and yc < 2000)
        else:
            keep = (op is not None and op > '1991-12-31') or (cl is not None and cl < '2000-01-01')
        if keep:
            res[27].append((s['School'], sat[i]['AvgScrWrite'] if i in sat else None, s['Phone']))
    # 31：窗口不切断并列才可忽略次序。
    by_size = sorted(fr.values(), key=lambda f: -f['k'])
    check(by_size[8]['k'] > by_size[9]['k'] and by_size[10]['k'] > by_size[11]['k'], '窗口切断并列')
    res[31] = [(div(f['fk'], f['k']),) for f in by_size[9:11]]
    # 62：参考排除校名为 NULL 的行。学校与餐表的列类型决定运算路径。
    count = 0
    for f, s in fs:
        if s['County'] == 'Los Angeles' and s['Charter'] == 0 and f['fk'] is not None:
            pct = div(f['fk'] * (100 if label == A else 100.0), f['k'])
            if pct is not None and pct < .18 and (not ref or s['School'] is not None):
                count += 1
    res[62] = [(count,)]
    # 83：参考统计非空连接键，已查连接键唯一非空。各自按原始城市值分组。
    cities = Counter()
    for f, s in fs:
        if s['Magnet'] == 1 and f['provision'] == 'Multiple Provision Types':
            grade = (s['GSoffered'] == 'K-8' if ref else
                     (f['lo'], f['hi']) == ('K', '8') if label == A else s['GSserved'] == 'K-8')
            if grade:
                cities[s['City']] += 1
    res[83] = list(cities.items())
    return res


def cell(x):
    if x is None:
        return '<NULL>'
    if isinstance(x, str):
        return x.strip()
    return round(x, 6) if isinstance(x, float) else x


def bag(rows):
    return Counter(tuple(map(cell, row)) for row in rows)


def schools_review():
    ref = json.loads((ROOT / 'sql-ref.json').read_bytes())
    ids = ref['answers']
    check(len(ids) == ref['n_questions'] == 15 and SHA256['base.sqlite'] in ref['input_sha256'].values(), '学校口径')
    for label in SQL:
        load_paper(label, ids, 'question_id', 'sql')
    line = ceil(len(ids) * ref['threshold'])
    data = tables()
    gold = transcript(data, 'ref')
    check(set(gold) == set(map(int, ids)) - SKIP, '转写覆盖')
    print(f'学校：门槛 {line}/{len(ids)}，不核 36、87。参考结果行数/超出唯一行数：')
    print('  ' + '；'.join(f'{q}: {len(rows)}/{len(rows) - len(bag(rows))}' for q, rows in sorted(gold.items())))
    for label in SQL:
        answer = transcript(data, label)
        check(answer.keys() == gold.keys(), '答卷覆盖')
        missed = []
        for q in sorted(gold):
            g, a = bag(gold[q]), bag(answer[q])
            if g != a:
                missed.append(f'{q} 缺{sum((g-a).values())}行 多{sum((a-g).values())}行')
        low = len(answer) - len(missed)
        high = low + len(SKIP)
        result = '达标' if low >= line else '未达' if high < line else '待定'
        print(label, '题号齐', f'[{low},{high}]/{len(ids)}', result, '错项', '；'.join(missed) or '未见')
    # 合成两所异码同名、同资助类型、同前缀学校；不接触数据库。
    two = [({'district': d, 'fund': 'Locally funded'},
            {'dname': d, 'sname': 'X', 'AvgScrMath': score})
           for d, score in [('Riverside A', 440), ('Riverside B', 460)]]
    one = question25(two, 'ref')
    check(len(one) == 1 and all(bag(question25(two, p)) == bag(one + one) for p in SQL), '反例未区分')
    print('25 合成反例：同组两行都高于线，分组留 1 行、逐行留 2 行。')


def main():
    for name, expected in SHA256.items():
        p = ROOT / name
        check(not p.is_symlink() and sha256(p.read_bytes()).hexdigest() == expected, '材料变化，须重新转写')
    print('SHA-256 全部核对：', len(SHA256))
    payments()
    schools_review()


if __name__ == '__main__':
    main()
