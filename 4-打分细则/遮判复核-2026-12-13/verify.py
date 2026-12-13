"""保管人用：公开费率答值的两段式遮判练习；默认只在内存组卷。"""
import argparse
import csv
import io
import json
import math
import os
import re
import secrets
from collections import defaultdict
from decimal import Decimal
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = '9a906c7eabd11520cce9d43049fe24e309427fd4'
REPORT = '29f9348dc8552b6db5443cc770a686fad89a96e64e64eadcfb0c03554d7c95d2'
PRESELECTION = 'bd432be7df1dd09cc1bb3921ee315d709a965f594388bdaab47ce908983c5b39'
LEDGER = '5-评测报告/证据口径-2026-11-03/source-ledger.public-derived.json'
CASE = 'dabstep-payments-10'
SOURCE = f'2-用例/{CASE}/'
RUNS = {1: f'r1030-formal-a1/runs/codex__{CASE}', 6: f'r1030-formal-a1/runs/dsh__{CASE}',
        23: f'r20261031-wb-formal/runs/{CASE}', 27: f'r20261031-wb-replacement/runs/{CASE}'}
# 两份 A 轨 workspace 答卷及真值表不在旧账 source_manifest；另钉公开字节。
EXTRA = {SOURCE + 'truth.json': '9e6e395fc7b0e5cf60238b8c3ab30fdaa399422fc047f554f0198488156e46d8',
         f'3-表现现场/{RUNS[1]}/workspace/answers.jsonl': 'b97ea004f488834145d22d18a0b5461c721dd77800295b2bff69bef415dfaf2b',
         f'3-表现现场/{RUNS[6]}/workspace/answers.jsonl': '28cdbde2315a900b3ee8e5f5064c2d2527baaaf278e5f6ecf6bf7951e86cebc1'}
LABELS = {'1273': '甲', '1305': '乙'}
QUESTIONS = tuple(LABELS)
FIELDS = ('ID', 'card_scheme', 'is_credit', 'account_type', 'merchant_category_code', 'fixed_amount', 'rate')
# 除随机号、顺序外锁死整张卷面，包括提示语、字段、数据、空表和答值；不放入卷内。
SHEET_PIN = 'eff6e46c799742012b1e7d775f9d79182ca7e6a9f21f483771f55440d732e79a'


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def digest(data):
    return sha256(data).hexdigest()


def encode(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + '\n').encode()


def blank(fields):
    return dict.fromkeys(fields.split())


def preselect(ledger):
    rows = ledger['all_formal_attempts']
    formal = {r['event_id']: r for r in rows if r['admitted']}
    miss = {k for k, r in formal.items() if r['score']['reward'] == 0}
    pool = {k: digest((BASE + '\n' + k).encode()) for k, r in formal.items() if r['score']['reward'] == 1}
    draw = {min((k for k in pool if formal[k]['product'] == p), key=lambda k: (pool[k], k))
            for p in {r['product'] for r in formal.values()}}
    members = miss | draw
    for edge in ledger['lineage']['edges']:
        if edge['type'] == 'unique_replacement_for':
            members.update(edge[k].split(':', 1)[1] for k in ('from', 'to'))
    chosen = {i: r for i, r in enumerate(rows) if r['event_id'] in members}
    check((len(rows), len(formal), len(miss), len(pool), len(draw)) == (30, 25, 11, 14, 5), '抽样框')
    check(list(chosen) == [1, 2, 4, 5, 6, 9, 10, 11, 13, 14, 16, 17, 19, 20, 21, 22, 23, 25, 26, 27, 28, 29], '预抽成员')
    check([i for i, r in chosen.items() if r['case'] == CASE] == [1, 6, 11, 16, 23, 27], '题组')
    return chosen


def load():
    hashes = {}
    pins = {LEDGER: '9784e714cd0134cece788fb3d67b080820dcbc0b95be29761123ab623deea420'}

    def read(name):
        # 只用下方固定相对路径；不根据账内路径扩读目录或跟随符号链接。
        path = ROOT / name
        check(path.resolve(strict=True) == path and path.is_file(), '来源不是普通文件：' + name)
        raw = path.read_bytes()
        check(digest(raw) == pins[name], '来源漂移：' + name)
        hashes[name] = pins[name]
        return raw.decode('utf-8')

    ledger = json.loads(read(LEDGER))
    chosen = preselect(ledger)
    pins.update({r['path']: r['sha256'] for r in ledger['source_manifest'] if r['status'] == 'present'})
    check(not pins.keys() & EXTRA.keys(), '补钉范围')
    pins.update(EXTRA)
    inputs = {n: read(SOURCE + 'inputs/' + n) for n in
              ('questions.jsonl', 'fees.json', 'merchant_category_codes.csv', 'manual.md')}
    answers, old = {}, {}
    for i, directory in RUNS.items():
        path = '3-表现现场/' + directory + '/'
        sheet = path + ('workspace/' if i in (1, 6) else 'artifacts/') + 'answers.jsonl'
        ticket = path + 'checker.stdout.json'
        linked = {p['path'] for p in chosen[i]['source_pin_checks'] if p['pin_status'] == 'match'}
        check(ticket in linked and (sheet in linked or sheet in EXTRA), '事件对账')
        rows = [json.loads(s) for s in read(sheet).splitlines()]
        check(len(rows) == len({r['task_id'] for r in rows}) == 10, '题号不唯一')
        for line, q in enumerate(QUESTIONS, 4):
            row = rows[line - 1]
            check(row['task_id'] == q and re.fullmatch(r'0\.[0-9]{6}', row['answer']), '非本练习答型')
            answers[i, q] = row['answer']
        old[i] = (sheet, ticket, json.loads(read(ticket)))
    truth = json.loads(read(SOURCE + 'truth.json'))
    check(all(truth['input_sha256'][n] == hashes[SOURCE + 'inputs/' + n] for n in inputs), '输入版本')
    return chosen, inputs, answers, old, truth, hashes


def materials(inputs):
    questions = [json.loads(s) for s in inputs['questions.jsonl'].splitlines()][3:5]
    check(tuple(r['task_id'] for r in questions) == QUESTIONS, '题序')
    manual = inputs['manual.md'].splitlines()
    categories = [[int(r['mcc']), r['description']] for r in
                  csv.DictReader(io.StringIO(inputs['merchant_category_codes.csv']))]
    fees = json.loads(inputs['fees.json'], parse_float=str)
    check(len(fees) == len({r['ID'] for r in fees}) == 1000, '费率行')
    return {
        '练习': '第一段 v1。独立重算，不查询出处或外部答案。若有先验接触、疑似识别、缺件或歧义，记录并可判不可定。',
        '资料': 'Adyen + Hugging Face，CC BY 4.0；题面及手册节选、分类表两列、费率表七列，原出处另封。',
        '操作': '按题给条件筛选，未给的列不筛。按分类表描述精确映射，另记与手册的冲突。每条匹配规则等权，逐条算费，先求和再除条数，最后保留六位。金额字符串按十进制读。',
        '敏感性': 'null 按手册。若条件涉及列表，非空列表须包含目标；空列表分别作不匹配或不限，各列独立取遍组合。逐种记录条件、命中 ID、条数、和与均值；说明能否唯一裁定。这是练习约定，不暗示哪种解释应被采用。',
        '封存': '先交独立初算稿及依据，确认其哈希、时间及时区并签署后才可开第二段。不可回改，不能从算术推断完整交付或过程。',
        '题目': [{'题号': LABELS[q['task_id']], '题文': q['question'], '作答要求': q['guidelines'],
                '初算': blank('依据及定位 分支及命中ID 条数 合计 均值 选择或不可定及理由 冲突或缺件')} for q in questions],
        '手册摘录': [manual[j-1] for j in (44, 79, 80, 84, 85, 87, 88, 92, 94, 95)],
        '分类表_mcc_description': categories,
        '费率表': [{k: r[k] for k in FIELDS} for r in fees],
    }


def estimates(data):
    # 只用第一段数据；不访问旧票、答卷或随包参照。
    codes = [n for n, name in data['分类表_mcc_description'] if name == 'Eating Places and Restaurants']
    check(codes == [5812], '分类映射')
    rows = [r for r in data['费率表'] if r['card_scheme'] in (None, 'GlobalCard')]

    def average(subset):
        total = sum(Decimal(r['fixed_amount']) + Decimal(r['rate']) * 10 / 10000 for r in subset)
        return [len(subset), f'{total:.3f}', f'{total / len(subset):.6f}']

    def applies(values, target, wildcard):
        return values is None or target in values or (values == [] and wildcard)

    cases = {'1273': {'credit': average([r for r in rows if r['is_credit'] in (None, True)])}, '1305': {}}
    for a in (0, 1):
        for b in (0, 1):
            cases['1305'][f'{a}{b}'] = average([r for r in rows if applies(r['account_type'], 'H', a)
                                                and applies(r['merchant_category_code'], codes[0], b)])
    check(cases['1273']['credit'] == [144, '17.299', '0.120132'] and list(cases['1305'].values()) == [
        [3, '0.192', '0.064000'], [7, '0.684', '0.097714'], [22, '2.988', '0.135818'], [46, '5.668', '0.123217']], '算术分支')
    return cases


def review(answers):
    # 不传历史标记，也不让相同答值的重复频次形成多数暗示。
    items = [{'盲号': secrets.token_hex(12), '题号': LABELS[q], '作答': value,
              '判前': blank('初算稿定位 各分支差值与相容性 裁定及理由或不可定 缺件或泄漏')}
             for q, value in sorted({(q, v) for (_, q), v in answers.items()})]
    secrets.SystemRandom().shuffle(items)
    return {'练习': '第二段 v1。只对照已封的初算稿，不改解释。按题号逐分支比较六位均值与下列独立摘出的作答；不推断来源或事件数。',
            '判据': '两数均在 [0,1)，按 |x−y| ≤ max(0.0001, 0.0001 × max(|x|,|y|)) 比较。若分支改变结论，说明条件；不可定、算术不相容、材料缺失分开记。',
            '封存': '逐盲号写独立判前稿，留证据定位、版本、时间及时区、哈希及签名后交保管人。此前不得对照旧记录。',
            '判项': items}


def audit_sheets(first, second, answers):
    items = second['判项']
    ids = {r['盲号'] for r in items}
    check(len(ids) == len(items) == 3 and all(re.fullmatch('[0-9a-f]{24}', n) for n in ids), '换号')
    check({(r['题号'], r['作答']) for r in items} == {(LABELS[q], v) for (_, q), v in answers.items()}, '摘值')
    ordered = sorted(items, key=lambda r: (r['题号'], r['作答']))
    fixed = dict(second, 判项=[dict(r, 盲号=None) for r in ordered])
    check(digest(encode([first, fixed])) == SHEET_PIN, '卷面白名单：' + digest(encode([first, fixed])))


def key(chosen, answers, old, truth, hashes, cases, second):
    contract = truth['scoring_contract']
    check(contract['abs_tol'] == contract['rel_tol'] == 1e-4 and contract['default'] == 'official-compat', '比较合同')
    ids = {(r['题号'], r['作答']): r['盲号'] for r in second['判项']}
    slots = defaultdict(list)
    for i, (sheet, ticket, result) in old.items():
        official = result['official_compat']
        check(result['scoring_mode'] == contract['default'] and official['scorer_version'] == contract['official_version'], '票版本')
        for line, q in enumerate(QUESTIONS, 4):
            v, g = answers[i, q], truth['gold'][q]
            matches = {k: math.isclose(float(v), float(t[2]), rel_tol=1e-4, abs_tol=1e-4) for k, t in cases[q].items()}
            branch = 'credit' if q == '1273' else '11'
            check(cases[q][branch][2] == g, '随包对照')
            row, = [r for r in official['checks'] if r['id'] == 'q' + q]
            check(row['note'] == f"pred='{v}' ｜ gold='{g}'" and row['pass'] is matches[branch], '旧票与重算')
            slots[ids[LABELS[q], v]].append({'下标': i, '题号': q, '作答': v, '答卷': sheet, '行': line,
                                    '票': ticket, '旧项判定': row['pass'], '随包参照': g, '练习各分支': matches})
    check(sorted(map(len, slots.values())) == [1, 3, 4], '展开答位')
    return {'仅保管人': '含旧判，不是原件或核验结果。历史报告和预抽清单摘要为引用，非本脚本复建。',
            '历史提交': BASE, '历史报告SHA256': REPORT, '历史预抽清单SHA256': PRESELECTION,
            '读取的公开来源SHA256': hashes, '补钉': list(EXTRA), '合同': contract,
            '预抽': {i: [r['event_id'], r['contract']['rule_version'], r['admitted']] for i, r in chosen.items()},
            '题号对应': LABELS, '练习分支': cases, '盲号展开': slots}


def forms(source):
    return {'状态': '空表；每次访问或补记另起行，原稿不覆盖。未核实身份、授权、原件和签名。',
            '事前': blank('身份核验方式 独立性及利益冲突 既往接触 可否遮判及理由 角色与保密范围'),
            '访问逐次': [blank('授权编号及范围 保管人 访问人 起止时间及时区 盲号或卷号 原件或派生及代号 SHA256 遮盖及副本哈希 实际可见 拒绝缺件异常 双方确认')],
            '封存逐段': [dict(阶段=s, **blank('所发卷哈希 稿件哈希 冻结时间及时区 签署人及凭据 复验方式')) for s in ('初算', '判前')],
            '揭盲逐项': [dict(盲号=n, 下标=r['下标'], **blank('揭键时间及时区 判前稿定位 旧判定位 差异 原因及处置 主结论影响 仍不可判范围'))
                       for n, rows in source['盲号展开'].items() for r in rows],
            '最终签署': blank('实际核验提交 报告哈希 清单哈希 卷面与键表哈希 访问账哈希 初算稿哈希 判前稿哈希 揭盲稿哈希 适用规则版本 实核未核范围 交付污染时限及准入是否可判 日期及时区 具名或可验证身份 签名及验签方法')}


def build():
    chosen, inputs, answers, old, truth, hashes = load()
    first, second = materials(inputs), review(answers)
    audit_sheets(first, second, answers)
    cases = estimates(first)
    source = key(chosen, answers, old, truth, hashes, cases, second)
    files = {'01/compute.json': encode(first), '02/review.json': encode(second)}
    source['卷面SHA256'] = {p: digest(b) for p, b in files.items()}
    files['private/key.json'] = encode(source)
    files['private/records.json'] = encode(forms(source))
    return files, cases


def export(path, files):
    # 仅 POSIX：父目录须存在。逐级查真实祖先，拒绝仓内及其符号链接别名。
    target = Path(path)
    check(target.is_absolute() and target.name not in ('', '.', '..') and '..' not in target.parts, '须给仓外绝对新目录')
    parent = target.parent.resolve(strict=True)
    check(not any(p.samefile(ROOT) for p in (parent, *parent.parents)), '拒绝写入仓内')
    flags = os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW
    parent_fd = os.open(parent, flags)
    try:
        os.mkdir(target.name, 0o700, dir_fd=parent_fd)
        out = os.open(target.name, flags, dir_fd=parent_fd)
    finally:
        os.close(parent_fd)
    try:
        for part in ('01', '02', 'private'):
            os.mkdir(part, 0o700, dir_fd=out)
            folder = os.open(part, flags, dir_fd=out)
            try:
                for name, data in files.items():
                    if name.startswith(part + '/'):
                        fd = os.open(Path(name).name, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600, dir_fd=folder)
                        with os.fdopen(fd, 'wb') as stream:
                            stream.write(data)
            finally:
                os.close(folder)
    finally:
        os.close(out)


def self_test():
    chosen, inputs, answers, old, truth, hashes = load()
    first, second = materials(inputs), review(answers)
    cases = estimates(first)
    items = second['判项']
    for label, one, two in [('卷内附旧判', dict(first, gold=False), second),
                            ('嵌套附来源', first, dict(second, 判项=[dict(items[0], path='x')] + items[1:])),
                            ('问题带暗示', dict(first, 操作='请确认判断'), second),
                            ('盲号冲突', first, dict(second, 判项=[dict(items[0], 盲号=items[1]['盲号'])] + items[1:])),
                            ('改答', first, dict(second, 判项=[dict(items[0], 作答='0.999999')] + items[1:]))]:
        try:
            audit_sheets(one, two, answers)
        except ValueError:
            continue
        raise ValueError('漏拒：' + label)
    slots = key(chosen, answers, old, truth, hashes, cases, second)['盲号展开']
    for rows in slots.values():
        for row in rows:
            if row['题号'] == '1305':
                m = row['练习各分支']
                check(m['10'] != m['11'] and not (m['00'] or m['01']), '未检出判定反转')
    print('内存自检：5 类泄漏或混卷负例均拒；四个 q1305 答位改列解释均反转。')


def main():
    cli = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument('--export', metavar='ABS_NEW_DIR', help='显式写出到独占仓外新目录（POSIX）')
    mode.add_argument('--self-test', action='store_true', help='另做内存负测')
    args = cli.parse_args()
    files, cases = build()
    print('保管人用，勿交答卷人。预抽 22；窄练习 4 场 × 2 题 → 3 种判项。旧票 8 项相符，不代表 8 项均答对。')
    print('条数、合计、均值：', json.dumps(cases, ensure_ascii=False))
    if args.self_test:
        self_test()
    if args.export is not None:
        export(args.export, files)
        for name, data in files.items():
            print(digest(data), name)
    print('未核原件、真人、访问或签名；不改旧判。')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, OSError) as exc:
        raise SystemExit('停止，不使用残包：' + (type(exc).__name__ if isinstance(exc, OSError) else str(exc)))
