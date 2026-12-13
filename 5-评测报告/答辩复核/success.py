"""只读核对正式达标格和首批观察。仅作数据比较，不导入候选或判卷程序。"""
from collections import Counter
from functools import lru_cache
from hashlib import sha256
import json
from math import ceil
from pathlib import Path
import re
from typing import NamedTuple, Optional

ROOT = Path(__file__).resolve().parents[2]
RUN, REPORT = Path('3-表现现场'), Path('5-评测报告')
BIRD, EX, LCB = 'bird-ca-schools-15', 'exercism-py-6', 'lcb-recent-hard-4'
CLI, YB, DB, WB = ('codex', 'dsh'), 'yuanbao', 'doubao', 'workbuddy'
LEDGER = REPORT / '证据口径-2026-11-03/source-ledger.public-derived.json'
ANCHOR = '9784e714cd0134cece788fb3d67b080820dcbc0b95be29761123ab623deea420'
FINGERPRINT = '8660ebc3d7d05ff9e0aa808cc16c7ef72bfdfc7e9263ffd2f665d75857d00114'
FILES = {}


def check(ok, why):
    if not ok:
        raise ValueError(why)


@lru_cache(None)
def read(rel):
    check(not rel.is_absolute() and '..' not in rel.parts, '非仓内路径')
    path = ROOT / rel
    check(path.resolve() == path and path.is_file(), f'缺件或链接：{rel}')
    b = path.read_bytes()
    FILES[rel.as_posix()] = sha256(b).hexdigest()
    return b


def pinned(ref):
    b = read(Path(ref['path']))
    check(sha256(b).hexdigest() == ref['sha256'], f"摘要不合：{ref['path']}")
    return b


@lru_cache(None)
def data(rel):
    return json.loads(read(rel))


@lru_cache(None)
def rule(case):
    t = data(Path('2-用例') / case / 'truth.json')
    check(t['case_id'] == case, '规则用例')
    guards = {'input_integrity'}
    if case == BIRD:
        ids = {'q' + q for q in t['answers']}
        guards.update(['answers_file', 'answers_schema', 'answers_coverage'])
        minimum = ceil(t['threshold'] * len(ids))
    elif case == EX:
        ids, minimum = set(t['exercises']), t['reward_threshold']
    else:
        ids, minimum = set(t['problems']), t['pass_threshold']
    return ids, guards, minimum


class Vote(NamedTuple):
    earned: int
    reward: int
    misses: Optional[frozenset]  # None：没有可直接与正式答卷对读的逐项记录。


def vote(case, score, flags=None):
    ids, guards, minimum = rule(case)
    if flags is None:  # 元宝这六槽只有汇总票；按已知分母找唯一相容分子。
        earned, = [i for i in range(len(ids) + 1) if round(100 * i / len(ids), 2) == score['weighted']]
        misses = None
    else:
        check(flags.keys() == ids | guards and all(type(x) is bool for x in flags.values()), '逐项覆盖')
        check(all(flags[k] for k in guards), '守卫失败，不能当内容票')
        misses = frozenset(k for k in ids if not flags[k])
        earned = len(ids) - len(misses)
    reward = int(earned >= minimum)
    check((score['weighted'], score['reward']) == (round(100 * earned / len(ids), 2), reward), '旧票算术')
    return Vote(earned, reward, misses)


def receipt(folder, row):
    p, c = row['product'], row['case']
    raw = data(folder / 'checker.stdout.json')
    rec = data(folder / 'score-receipt.json')
    s = rec['score']
    flags = {x['id']: x['pass'] for x in raw['checks']}
    check(raw['case'] == c and len(flags) == len(raw['checks']), '错题或重复判项')
    v = vote(c, raw, flags)
    n = len(rule(c)[0])
    check((s['earned'], s['possible'], s['assessed'], s['reward']) == (v.earned, n, n, v.reward), '收据分母')
    check(round(s['reported'], 2) == raw['weighted'], '百分分')
    for k in ('checker_sha256', 'rule_version'):
        check(s[k] == row['score'][k], '判卷摘要或合同')
    if p in CLI:
        check(rec['raw_checker_output'] == raw and (rec['product'], rec['case']) == (p, c), 'CLI 双源')
    return v, rec


def formal_rows(ledger):
    attempts = ledger['all_formal_attempts']
    rows = [r for r in attempts if r['admitted']]
    check(len(attempts) == len({x['event_id'] for x in attempts}) == 30, '尝试名册')
    check(rows == ledger['formal'] and len(rows) == len({(x['product'], x['case']) for x in rows}) == 25,
          '正式格名册')
    for i, r in enumerate(attempts, 1):
        src = r['source']
        event = json.loads(pinned(src))['events'][int(src['pointer'].split('/')[-1])]
        ident = event['identity']['value']
        check((ident['event_id'], ident['run_id'], ident['product'], ident['case_id']) ==
              (r['event_id'], r['run_id'], r['product'], r['case']), '正式事件键')
        check(event['score'].get('value') == r['score'], '事件票')
        if not r['admitted'] or not r['score']['reward']:
            continue
        gates = event['gates']
        check(r['final_adjudication']['value'] == 'valid' and len(gates) == 5
              and all(x['value'] is True for x in gates.values()), '准入')
        ref, = event['score']['refs']
        ticket = event['sources'][ref['source']]
        folder = Path(ticket['path']).parent
        check(ref['pointer'] == '/score' and folder / 'score-receipt.json' == Path(ticket['path']), '正式指针')
        pinned(ticket)
        pins = {Path(q['path']): q for q in r['source_pin_checks']}
        for name in ('score-receipt.json', 'checker.stdout.json', 'adjudication.json', 'meta.json'):
            pinned(pins[folder / name])
        a = data(folder / 'adjudication.json')
        check(a.get('final_adjudication', a.get('verdict')) in ('valid', 'V'), '正式裁定')
        check(sha256(read(Path('2-用例') / r['case'] / 'truth.json')).hexdigest() == r['truth_sha256']['value'], '题库')
        task, = {pinned(t) for t in r['prompt_sources']}
        v, rec = receipt(folder, r)
        m = data(folder / 'meta.json')
        check(rec['score'] == r['score'] and r['product_version']['value'] == m['product_version'], '正式分或版本')
        if r['product'] in CLI:
            check(ident == a['identity'] and m['run_id'] == rec['run_id'] == r['run_id'], '正式 A 身份')
            check(m['prompt_sha256'] == sha256(task).hexdigest(), '正式 A 题面')
        else:
            check(m['identity'] == ident and m['checker_sha256'] == r['score']['checker_sha256'], '正式 B/W 身份')
        yield i, r, folder, m, task, v


def cli(r, folder, base, task):
    p, c = r['product'], r['case']
    values, artifacts = {}, []
    for rep in (1, 2, 3):
        # r1 就是正式事件，查身份但只比较另两次。
        source = 'selftest-r1030' if rep == 1 else 'r1031-n3'
        matrix = data(REPORT / '可重复性-n3-2026-10-29' / f'verify-matrix-{source}.json')
        row, = [x for x in matrix['runs'] if (x['product'], x['case'], x['rep']) == (p, c, rep)]
        path = Path(row['run_dir'])
        if rep == 1:
            check(path == folder and (row['event_id'], row['run_id']) == (r['event_id'], r['run_id']), 'A 首场重合')
        else:
            tag = f'r{rep}'
            check(path == RUN / 'r1031-variance-n3' / p / 'runs' / f'{p}__{c}__{tag}', 'A 对照路径')
            v, rec = receipt(path, r)
            a = data(path / 'adjudication.public-derived.json')['data']
            m = data(path / 'meta.json')
            check(row['run_id'] == rec['run_id'] == a['run_id'] == m['run_id'] != r['run_id'], 'A 运行键')
            check(row['event_id'] == a['event_id'] == m['event_id'] != r['event_id'], 'A 事件键')
            check(int(m['rep']) == int(rec['rep']) == rep and a['final_adjudication'] == 'valid', 'A 槽')
            check(m['status'] == 'ok' and m['reward'] == row['recomputed']['reward'] == v.reward, 'A 矩阵')
            keys = ('model', 'reasoning_effort', 'skills', 'web_search', 'product_version', 'route', 'tools', 'permissions', 'inputs')
            check(all(m[k] == base[k] for k in keys), 'A 同产品控制记录')
            text = read(path / 'workspace/TASK.md')
            key = m['workspace'].encode()
            check(m['prompt_sha256'] == sha256(text).hexdigest() and task != text and text.count(key) == 1
                  and text.replace(key, base['workspace'].encode()) == task, 'A 题面变化不止工作区')
            values[tag] = v
        # 只静态比对有归档的答案文本或实现字节，不执行 SQL/Python。
        if c == BIRD:
            lines = read(path / 'workspace/answers.jsonl').splitlines()
            answers = {'q' + str(x['question_id']): x['sql'] for x in map(json.loads, lines)}
            check(len(lines) == len(answers) and answers.keys() == rule(c)[0], 'SQL 题号')
            artifacts.append(answers)
        elif c == LCB:
            artifacts.append({q: read(path / 'workspace/solutions' / f'{q}.py') for q in rule(c)[0]})
    return values, artifacts


def wb_slot(x, slot, base, batch):
    grade = x['grading']
    check(slot['batch']['id'] == batch and slot['session']['id'] == x['session_id'], 'W 会话')
    check(slot['product']['version_before'] == slot['product']['version_after'] == base['product_version'], 'W 版本')
    check(slot['model']['ui_model_id'] == base['model']['ui_model_id'] and
          slot['model']['thought_level'] == base['model']['reasoning_effort'], 'W UI')
    check(slot['skills']['evaluator_extra_injection'] is base['skills']['evaluator_extra_injection'] is False, 'W 技能')
    check(slot['session']['prompt_sha256'] == x['prompt_sha256'] and slot['rule_ref']['contract'] == x['rule_frozen_ref'], 'W 题面')
    check(slot['grading_execution_receipt_sha256'] == grade['execution_receipt_sha256'], 'W 执行摘要')
    check(all(slot['grade'][k] == grade[k] for k in ('reward', 'weighted', 'checker_sha256')), 'W 分')
    check(slot['final_adjudication'] == x['final_adjudication'] == ('V' if grade['reward'] else 'F'), 'W 票')


def vectors(batch, r, grades):
    c = r['case']
    src = data(REPORT / '断言级重复性-diff-2026-11-02' / f'{batch}-assertion-diff.json')
    detail = src['cases'][c]
    names = {f'{c} {tag}' for tag in grades}
    check(src['batch'] == batch and not detail['unanalyzable'] and len(detail['slots']) == len(names), '断言批')
    check(all(set(d) == names for d in detail['per_id'].values()), '断言列')
    out = {}
    for item in detail['slots']:
        tag = f"r{item['rep']}{item['slot_suffix']}"
        name, grade = item['slot'], grades[tag]
        check(name == f'{c} {tag}' and tag not in out and item['status'] == 'ok', '断言键')
        check(grade['execution_receipt_sha256'] == item['execution_sha256'], '执行收据摘要')
        check(item['checker_sha256'] == r['score']['checker_sha256'] == grade.get('checker_sha256', item['checker_sha256']), '判卷摘要')
        check(item['n_checks'] == len(detail['per_id']) and all(item[k] == grade[k] for k in ('reward', 'weighted')), '断言总数')
        out[tag] = vote(c, grade, {k: d[name] for k, d in detail['per_id'].items()})
    return out


def yuanbao(c, grades):
    out = {tag: vote(c, g) for tag, g in grades.items()}
    if c == EX:
        derived = data(REPORT / '派生分析-元宝0分构成-20261109/yuanbao-zero-constitution.json')
        for tag, v in out.items():
            d, = [x for x in derived['slots'] if x['slot'] == f'{c}__{tag}']
            check(v.earned == d['weighted'] == d['harvest_saved'] == 0 and d['workspace_impl_all_skeleton'], '元宝交付')
            check(d['workspace_impl_equals_fixture_skeleton'] == dict.fromkeys(rule(c)[0], True), '六件均为骨架')
    else:
        # 旧文只按组列错集，不把两张同分票按行序猜配给 r2c/r3。
        lines = read(REPORT / '元宝Bird同分异错项-2026-11-29/README.md').decode().splitlines()
        line, = [s for s in lines if s.startswith('| 原批 3 有效')]
        groups = [{'q' + q for q in s.split(',')} for s in re.findall(r'\{([\d,]+)\}', line)]
        ids = rule(c)[0]
        check(all(g <= ids for g in groups) and sorted(len(ids - g) for g in groups) ==
              sorted(v.earned for v in out.values()), '元宝旧文错集与票面总数')
        a, b = [g for g in groups if len(g) == 2]
        check(a.isdisjoint(b), '元宝同分错集')
    return out


def gui(ledger, r, base, task, seen):
    p, c = r['product'], r['case']
    batch = f"r20261101-{'wb' if p == WB else p}-n3"
    path = RUN / batch / 'batch-summary.json'
    summary = data(path)
    check(summary['batch'] == batch, '批号')
    rows = [x for x in ledger['observation_attempts'] if (x['product'], x['case']) == (p, c)]
    check(len(rows) == sum(x['case'] == c for x in summary['rows']), '观察尝试总数')
    grades, extra, prompts = {}, {}, set()
    for o in rows:
        tag = f"r{o['rep']}{o['slot_suffix'] or ''}"
        check(tag not in grades and tag not in extra and not o['official_admission'], '错批或重复尝试')
        src, ref = o['source'], o['public_record']
        check(Path(src['path']) == path and Path(ref['path']) == path.parent / 'runs' / c / f'run-{c}__{tag}.json', '观察路径')
        pinned(src)
        x = summary['rows'][int(src['pointer'].split('/')[-1])]
        slot = json.loads(pinned(ref))
        check(x['case'] == slot['case'] == c and x['rep'] == slot['rep'] == o['rep'], '逐场键')
        check(x['run_id'] == slot['run_id'] == o['raw_run_id'] and x.get('slot_suffix', '') == (o['slot_suffix'] or ''), '后缀')
        check(x['rule_frozen_ref'] == 'freeze-20261031-wb-v2' and x['final_adjudication'] == o['status'], '合同/裁定')
        if p == WB:
            wb_slot(x, slot, base, batch)
        else:
            check(x == slot, 'B 摘要与逐槽不符')
        g = x['grading']
        if not o['valid']:
            check(g is None and o['reward'] is o['weighted'] is None, '无效不填零')
            extra[tag] = x['status'] or x['final_adjudication']
            continue
        check(o['status'] in ('valid', 'V', 'F') and (o['reward'], o['weighted']) == (g['reward'], g['weighted']), '观察票')
        sid = x.get('session_id') or x.get('conversation_id')
        digest = g['execution_receipt_sha256']
        check(sid and sid not in r['run_id'] and sid not in seen and digest not in seen, '重复会话或执行摘要')
        seen.update((sid, digest))
        prompts.add(x['prompt_sha256'])
        check(x['status'] == ('timeout' if (p, c, tag) == (DB, LCB, 'r3') else 'completed'), '产品终态')
        if (p, c, tag) == (YB, BIRD, 'r2c'):
            check(x['correction']['superseded_v1_reward'] == 0 and g['grading_id'] == 'reassembly-v2', '旧装配更正')
        grades[tag] = g
    check(len(grades) == 3 and {k[:2] for k in grades} == {'r1', 'r2', 'r3'}, '计划槽覆盖')
    if p == YB:
        check(prompts == {sha256(task).hexdigest()}, '元宝题面摘要')
        return yuanbao(c, grades), extra
    check(len(prompts) == 3 and sha256(task).hexdigest() not in prompts, '豆包/W 提示摘要与正式题面')
    return vectors(batch, r, grades), extra


def show(v):
    detail = '?' if v.misses is None else ','.join(sorted(v.misses))
    return f'{v.earned}' + (f'({detail})' if detail else '') + ('未过' if not v.reward else '')


def main():
    ledger = json.loads(pinned({'path': LEDGER.as_posix(), 'sha256': ANCHOR}))
    results, seen, changes, extras, matches = {}, set(), Counter(), Counter(), {}
    unchanged, varied = [], []
    lines = []
    for i, r, folder, base, task, formal in formal_rows(ledger):
        p, c = r['product'], r['case']
        if p in CLI:
            values, artifacts = cli(r, folder, base, task)
            extra = {}
            if artifacts:
                matches[p, c] = [sum(d[q] == artifacts[0][q] for q in d) for d in artifacts[1:]]
        else:
            values, extra = gui(ledger, r, base, task, seen)
        results[p, c] = values
        extras.update(extra.values())
        if all(v.reward and v.misses is not None for v in values.values()):
            if all(v.misses == formal.misses for v in values.values()):
                check(not formal.misses, '逐项未变但非满分')
                unchanged.append(i)
            else:
                varied.append(i)
        for v in values.values():
            if v.misses is not None:
                a, b = formal.misses, v.misses
                changes['未变' if a == b else '减少' if a > b else '新增' if a < b else '换错'] += 1
        slots = {k: show(v) for k, v in values.items()}
        slots.update(extra)
        text = ' '.join(f'{k}:{slots[k]}' for k in sorted(slots))
        lines.append(f"{i:02} {p} {c.split('-')[0]} {show(formal)}/{len(rule(c)[0])} | {text}")
    passed = {k for k, d in results.items() if all(v.reward for v in d.values())}
    # 只看原槽的第一条尝试；补发无前序尝试的元宝 r3 仍是首条。
    first = {k for k in passed if all(tag in ('r1', 'r2', 'r3') for tag in results[k])}
    valid = sum(map(len, results.values()))
    check((len(results), len(passed), len(first), valid) == (14, 12, 11, 36), '分母')
    check(len(unchanged) + len(varied) == len(passed) and passed - first == {(DB, EX)}, '全过格划分')
    check(set(results) - passed == {(YB, BIRD), (YB, EX)}, '未全过格')
    check(extras == {'launch_invalid': 3, 'quota_interrupted': 1}, '无票尝试')
    check(changes == {'未变': 22, '减少': 7, '新增': 1}, '逐项变化')
    check(results[WB, BIRD]['r1'].misses == {'q62'} and results[DB, BIRD]['r1'].misses == {'q25'}, '同分异错')
    fingerprint = sha256(json.dumps(FILES, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    check(fingerprint == FINGERPRINT, '输入路径或字节变化：' + fingerprint)
    print('正式序号 产品 题 通过项(未过项)/分母 | 对照通过项(未过项)；?=不直接逐项比')
    print(*lines, sep='\n')
    print(f'观察尝试={valid + sum(extras.values())}；有效={valid}；无票={dict(extras)}')
    print(f'全过格={len(passed)}/{len(results)}；各观察槽首条即过={len(first)}；均满={unchanged}；判项有变={varied}')
    print(f'逐项对读={sum(changes.values())} {dict(changes)}；不直接比={valid - sum(changes.values())}')
    print('A 同题同文或同字节数（r2、r3 各对正式）：', matches)
    print(f'SUCCESS_OK inputs={len(FILES)} sha256={fingerprint}')


if __name__ == '__main__':
    main()
