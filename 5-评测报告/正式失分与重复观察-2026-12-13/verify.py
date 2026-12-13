"""只读公开的旧票、断言和控制字段；不载入候选或判卷器。Python 3.9+。"""
from collections import Counter, namedtuple
from functools import lru_cache
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
REPORT, RUN = Path('5-评测报告'), Path('3-表现现场')
LEDGER = REPORT / '证据口径-2026-11-03/source-ledger.public-derived.json'
D, C, L = 'dabstep-payments-10', 'tb-cargo-plan', 'lcb-recent-hard-4'
N = {D: 10, C: 27, L: 4}
GUARDS = {D: {'input_integrity', 'answers_format'}, C: {'input_integrity', 'code_rerun', 'plan_structure'}, L: {'input_integrity'}}
CLI = ('codex', 'dsh')
DB, WB, YB = 'doubao', 'workbuddy', 'yuanbao'
BATCH = {p: f'r20261101-{s}-n3' for p, s in [(DB, DB), (WB, 'wb'), (YB, YB)]}
WB_RULE = 'freeze-20261031-wb-v2'
Vote = namedtuple('Vote', 'earned reward bad stage')  # bad=None 表示不能比较内容，不能当空集。
SOURCES = {}


def check(ok, what):
    if not ok:
        raise ValueError(what)


@lru_cache(None)
def read(path):
    file = ROOT / path
    check(file.resolve() == file and file.is_relative_to(ROOT), '非仓内普通路径')
    data = file.read_bytes()
    SOURCES[path.as_posix()] = sha256(data).hexdigest()
    return data


def load(path):
    return json.loads(read(path))


def digest(path):
    return sha256(read(path)).hexdigest()


def vector(case, flags, score):
    """只对齐已观察到的判项，独立核算通过数与旧票算术。"""
    check(all(type(v) is bool for v in flags.values()), '非布尔判项')
    reward = score['reward']
    check(type(reward) is int and reward in (0, 1), '非二值票')
    guard = GUARDS[case]
    if case == C and flags.get('plan_structure') is False:
        check(flags == dict(input_integrity=True, code_rerun=True, plan_structure=False), '结构门状态')
        check(reward == score['weighted'] == score['total'] == 0, '结构门短路')
        return Vote(0, reward, None, '结构门止步')
    check(all(flags[k] for k in guard), '前置检查')
    items = flags.keys() - guard
    check(len(items) == N[case] and case != L and (case != C or CRITICAL <= items), '内容判项覆盖')
    check(items == DOMAINS.setdefault(case, items), '判项名称不同')
    bad = {k for k in items if not flags[k]}
    earned = len(items) - len(bad)
    expected = earned >= 8 if case == D else earned >= 20 and not (bad & CRITICAL)
    check(reward == expected and score['weighted'] == round(100 * earned / len(items), 2), '判项与旧票不合')
    return Vote(earned, reward, bad, '完整')


def from_stdout(case, raw):
    check(raw['case'] == case, '用例')
    if case == D:
        check(raw['scoring_mode'] == 'official-compat' and raw['checks'] == raw['official_compat']['checks'], '支付口径')
    flags = {x['id']: x['pass'] for x in raw['checks']}
    check(len(flags) == len(raw['checks']), '重复判项')
    if case == L:
        missing = {x['id'] for x in raw['checks'] if x.get('fail_kind') == 'missing' and x['pass'] is False}
        check(len(missing) == N[L] and flags.keys() == missing | GUARDS[L] and flags['input_integrity'], '缺件')
        check(raw['reward'] == raw['weighted'] == 0, 'LCB 旧票')
        DOMAINS[L] = missing
        return Vote(0, 0, None, '四题缺文件')
    return vector(case, flags, raw)


def receipt(folder, row):
    raw = load(folder / 'checker.stdout.json')
    rec = load(folder / 'score-receipt.json')
    v = from_stdout(row['case'], raw)
    s = rec['score']
    check((s['earned'], s['possible'], s['reward']) == (v.earned, N[row['case']], v.reward), '收据计数')
    check(s['checker_sha256'] == row['score']['checker_sha256'], '正式与对照判卷摘要')
    if row['product'] in CLI:
        check(rec['raw_checker_output'] == raw and rec['product'] == row['product'] and rec['case'] == row['case'], 'CLI 双源')
        check(s['rule_version'] == row['score']['rule_version'], 'CLI 判卷合同')
    return v, rec


def formal(row):
    pins = {Path(x['path']): x['sha256'] for x in row['source_pin_checks']}
    folder, = [p.parent for p in pins if p.name == 'score-receipt.json']
    for name in ['score-receipt.json', 'checker.stdout.json', 'meta.json']:
        check(digest(folder / name) == pins[folder / name], '正式源指纹')
    task, = [x for x in row['prompt_sources'] if Path(x['path']).name == 'TASK.md']
    check(digest(Path(task['path'])) == task['sha256'], '任务书指纹')
    v, rec = receipt(folder, row)
    check(rec['score'] == row['score'] and row['final_adjudication']['value'] == 'valid', '正式终判')
    meta = load(folder / 'meta.json')
    p, c = row['product'], row['case']
    if p in CLI:
        check(row['run_id'] == rec['run_id'] == meta['run_id'] and meta['prompt_sha256'] == task['sha256'], '正式 CLI 身份')
        check(cli_roster()[p, c, 1] == (row['run_id'], row['event_id']), '正式票不是重复观察首场')
    else:
        check(row['run_id'] == meta['identity']['run_id'], '正式会话关联')
    return v, meta, read(Path(task['path']))


@lru_cache(None)
def cli_roster():
    roster = {}
    for source, reps in [('selftest-r1030', {1}), ('r1031-n3', {2, 3})]:
        rows = load(REPORT / '可重复性-n3-2026-10-29' / f'verify-matrix-{source}.json')['runs']
        for r in rows:
            key = (r['product'], r['case'], r['rep'])
            check(key not in roster and r['rep'] in reps, '早批矩阵重号或错批')
            roster[key] = (r['run_id'], r['event_id'])
    return roster


def cli(row, base, task, late):
    p, c = row['product'], row['case']
    batch = RUN / 'r1109-mech-n3' if late else RUN / 'r1031-variance-n3' / p
    reviews = load(batch / 'reviews/lead-integrity-review.json')['verdicts'] if late else {}
    out = {}
    for n in ([1, 2, 3] if late else [2, 3]):  # r1031 的 r1 是正式格本身。
        tag = f'r{n}'
        slot = f'{p}__{c}__{tag}'
        d = batch / 'runs' / slot
        v, rec = receipt(d, row)
        m = load(d / ('meta.public-derived.json' if late else 'meta.json'))
        a = load(d / 'adjudication.json') if late else load(d / 'adjudication.public-derived.json')['data']
        run = f"{'r1109' if late else 'r1031'}-{p}-{c}-{tag}"
        event = f"{'mech' if late else 'var'}-n3-{p}-{c}-{tag}"
        check(rec['run_id'] == a['run_id'] == m['run_id'] == run != row['run_id'], 'CLI 运行键')
        check(a['event_id'] == m['event_id'] == event != row['event_id'], 'CLI 事件键')
        check(int(rec['rep']) == int(m['rep']) == n and m['status'] == 'ok' and m['reward'] == v.reward, 'CLI 槽位')
        if slot in reviews:
            check(a['final_adjudication'] == reviews[slot]['in_run_adjudication'], '复核前裁定')
        check(reviews.get(slot, a)['final_adjudication'] == 'valid', 'CLI 终态')
        keys = ('model', 'reasoning_effort', 'skills', 'web_search', 'product_version', 'route', 'tools', 'permissions', 'inputs')
        check(all(m[k] == base[k] for k in keys), '同产品配置或输入清单不同')
        text = read(d / 'workspace/TASK.md')
        check(sha256(text).hexdigest() == m['prompt_sha256'], 'CLI 题面')
        if late:
            check(text == task, '后批题面不等')
            AUDIT['旧批标签'] += m['batch'] == 'r1030-formal-a1'
            AUDIT['终态复核'] += slot in reviews
        else:
            check(cli_roster()[p, c, n] == (run, event), '原批重复矩阵')
            key = m['workspace'].encode()
            check(text != task and text.count(key) == 1 and text.replace(key, base['workspace'].encode()) == task, '不止路径有别')
        out[tag] = v
    return out


def gui_rows(row, base, task):
    p, c = row['product'], row['case']
    d = RUN / BATCH[p]
    data = load(d / 'batch-summary.json')
    check(data['batch'] == BATCH[p], '批键')
    valid, invalid = {}, []
    for r in data['rows']:
        if r['case'] != c:
            continue
        tag = f"r{r['rep']}{r.get('slot_suffix', '')}"
        slot = load(d / 'runs' / c / f'run-{c}__{tag}.json')
        check(r['rule_frozen_ref'] == WB_RULE, '历史重复合同')
        if p == WB:
            check(slot['batch']['id'] == BATCH[p] and slot['session']['id'] == r['session_id'], 'W 批及会话')
            check(slot['grading_execution_receipt_sha256'] == r['grading']['execution_receipt_sha256'], 'W 收据')
            check(slot['product']['version_before'] == slot['product']['version_after'] == base['product_version'], 'W 版本')
            check(slot['model']['ui_model_id'] == base['model']['ui_model_id'] and slot['model']['thought_level'] == base['model']['reasoning_effort'], 'W UI')
            check(slot['skills']['evaluator_extra_injection'] is base['skills']['evaluator_extra_injection'] is False, 'W 额外技能')
            check(r['final_adjudication'] == slot['final_adjudication'] == ('V' if r['grading']['reward'] else 'F'), 'W 二值票')
        else:
            check(slot == r, 'B 批摘要与逐槽内容')
            if r['final_adjudication'] == 'launch_invalid':
                check(r['grading'] is None, '无效槽竟有票')
                invalid.append(tag)
                continue
            check(r['final_adjudication'] == 'valid', 'B 终判')
        check((r['prompt_sha256'] == sha256(task).hexdigest()) == (p == YB), '题面指纹对照')
        check(tag not in valid and r['status'] == 'completed', '有效槽重复或未完成')
        register(p, r.get('session_id') or r['conversation_id'])
        valid[tag] = r['grading']
    check(len({t[1] for t in valid}) == len(valid), '同计划槽重复有效票')
    if (p, c) == (YB, C):
        check(not valid and sorted(invalid) == ['r1', 'r1b', 'r2', 'r2b'], '元宝 Cargo 重试名册')
    else:
        check({t[1] for t in valid} == {'1', '2', '3'}, '计划槽覆盖')
    return dict(sorted(valid.items())), sorted(invalid)


def register(product, key):
    check(key and (product, key) not in SESSIONS, '复用正式或重复会话标识')
    SESSIONS.add((product, key))


def matrix(row, valid):
    p, c = row['product'], row['case']
    data = load(REPORT / '断言级重复性-diff-2026-11-02' / f'{BATCH[p]}-assertion-diff.json')
    tab = data['cases'][c]
    check(data['batch'] == BATCH[p] and not tab['unanalyzable'], '断言表')
    out = {}
    for s in tab['slots']:
        tag = f"r{s['rep']}{s['slot_suffix']}"
        g = valid[tag]
        check(s['slot'] == f'{c} {tag}' and s['status'] == 'ok' and tag not in out, '断言槽位')
        check(s['execution_sha256'] == g['execution_receipt_sha256'], '执行收据关联')
        check(s['checker_sha256'] == row['score']['checker_sha256'], '断言判卷摘要')
        check(all(s[k] == g[k] for k in ('weighted', 'reward')), '断言分数')
        flags = {k: cells[s['slot']] for k, cells in tab['per_id'].items()}
        out[tag] = vector(c, flags, g)
    check(out.keys() == valid.keys(), '断言覆盖')
    return out


def yuanbao(case, valid):
    slots = load(REPORT / '派生分析-元宝0分构成-20261109/yuanbao-zero-constitution.json')['slots']
    missing = {x['slot']: x for x in slots if x['case'] == case}
    out = {}
    for tag, g in valid.items():
        check(g['reward'] == 0, '元宝端到端票')
        if case == D and tag == 'r1c':
            check(g['grading_id'] == 'reassembly-v2' and g['passed'] is None, '更正版本')
            earned, = [n for n in range(N[D]+1) if 100*n/N[D] == g['weighted']]
            out[tag] = Vote(earned, 0, None, '仅总分')
        else:
            s = missing.pop(f'{case}__{tag}')
            check(g['weighted'] == s['weighted'] == 0 and s['delivery_missing'] is True, '交付缺失')
            check(set(s['failed_check_ids']) == DOMAINS[case] | ({'answers_format'} if case == D else set()), '缺件关联')
            out[tag] = Vote(0, 0, None, '缺答案' if case == D else '四题缺文件')
    check(not missing, '遗漏缺件')
    return out


def desktop_late(row):
    p, c = row['product'], row['case']
    out = {}
    for n in (1, 2, 3):
        tag = f'r{n}'
        d = RUN / 'r1109-bw-retest/runs' / f'{p}-{c}__{tag}'
        s, e = load(d / 'slot-summary.json'), load(d / 'execution.json')
        check(s['lane'] == p and s['slot'] == f'{c}__{tag}' and e['rep'] == n, '后批槽位')
        check(s['session_id'] == e['session_id'] and e['rule_ref']['contract'] == WB_RULE, '后批会话与合同')
        review = load(d / 'review.json')
        check(s['batch'] == 'r1109-bw-retest' and e['case'] == review['case'] == c, '后批身份')
        check(review['session_id'] == s['session_id'] and review['rep'] == n, '后批复核对象')
        check(review['final_review'] == 'approved' and review['safe_to_execute_checker'] and review['checker_pin_match'], '后批审批')
        register(p, s['session_id'])
        check(e['review_sha256'] == digest(d / 'review.json') and e['checker_sha256'] == row['score']['checker_sha256'], '后批收据')
        check(all(s[k] == e['result'][k] for k in ('reward', 'weighted')), '后批分数')
        out[tag] = from_stdout(c, e['result'])
    return out


def compare(label, anchor, votes, invalid):
    complete = {k: v for k, v in votes.items() if v.bad is not None and anchor.bad is not None}
    retained = sum(anchor.bad <= v.bad for v in complete.values())
    same = [k for k, v in complete.items() if v.bad == anchor.bad]
    tied = [k for k, v in complete.items() if v.earned == anchor.earned]
    failed = sum(v.reward == 0 for v in votes.values())
    scores = ' '.join(f'{k}={v.earned}'+('' if v.bad is not None else f'({v.stage})') for k, v in votes.items())
    print(f'{label} 正式 {anchor.earned}({anchor.stage}) | {scores or "未判"} | 无效 {",".join(invalid) or "—"}')
    if votes:
        print(f'  未过 {failed}/{len(votes)}；可对内容 {len(complete)}/{len(votes)}', end='')
        if complete:
            print(f'；旧错全留 {retained}/{len(complete)}；全同 {len(same)}/{len(complete)}；同分 {len(tied)}；同分异错 {sorted(set(tied)-set(same))}')
            print('  正式错项再现：', ' '.join(f'{k}={sum(k in v.bad for v in complete.values())}/{len(complete)}' for k in sorted(anchor.bad)))
            for tag, v in complete.items():
                if v.bad != anchor.bad:
                    print(' ', tag, '转对', sorted(anchor.bad-v.bad), '新错', sorted(v.bad-anchor.bad))
        else:
            print('；错项全同不可判')
    else:
        print('  计划 r1/r2 有记录但未判，r3 无记录；无分母')
    return Counter(可对=len(complete), 未过=sum(not v.reward for v in complete.values()), 同分=len(tied), 旧错全留=retained, 全同=len(same))


def main():
    global CRITICAL, SESSIONS, DOMAINS, AUDIT
    truth = {c: Path('2-用例') / c / 'truth.json' for c in N}
    pay, cargo = load(truth[D]), load(truth[C])
    CRITICAL = set(cargo['critical_checks'])
    check((pay['threshold'], pay['n_tasks'], pay['scoring_contract']['default']) == (0.8, N[D], 'official-compat'), '支付门槛')
    check((cargo['threshold'], cargo['total_checks'], len(CRITICAL)) == (20, N[C], 5), 'Cargo 门槛')
    check(digest(LEDGER) == '9784e714cd0134cece788fb3d67b080820dcbc0b95be29761123ab623deea420', '总账指纹')
    rows = load(LEDGER)['formal']
    check(len(rows) == len({(r['product'], r['case']) for r in rows}) == 25 and all(r['admitted'] for r in rows), '正式范围')
    DOMAINS, AUDIT = {}, Counter()
    SESSIONS = {(r['product'], r['run_id'].split(':')[-1]) for r in rows if r['product'] not in CLI}
    check(len(SESSIONS) == 15, '正式会话重号')
    selected = {(r['product'], r['case']): r for r in rows if r['score']['reward'] == 0}
    cells = [(p, c) for p in (*CLI, DB, WB, YB) for c in ((D, L, C) if p == YB else (D, C))]
    check(set(cells) == set(selected), '正式失分范围')
    anchors, early, late, voids = {}, {}, {}, {}
    for key in cells:
        p, c = key
        row = selected[key]
        check(digest(truth[c]) == row['truth_sha256']['value'], '正式判据摘要')
        anchors[key], base, task = formal(row)
        if p in CLI:
            early[key] = cli(row, base, task, False)
            late[key] = cli(row, base, task, True)
        else:
            valid, voids[key] = gui_rows(row, base, task)
            early[key] = yuanbao(c, valid) if p == YB else matrix(row, valid)
            if p == WB or (p == DB and c == C):
                late[key] = desktop_late(row)
    fingerprint = sha256(json.dumps(SOURCES, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    check(fingerprint == 'eabf9ed62ffb26975d287434ea0cc2cc0f38793aaf3ee491f825c98fd877b277', '公开源清单变动，需复核')
    print('公开源文件数及清单摘要：', len(SOURCES), fingerprint)
    print('r1109 CLI 对照记录：', dict(AUDIT))
    totals = {track: Counter() for track in ('A', 'B', 'W')}
    for name, group in [('首批', early), ('r1109', late)]:
        print('\n'+name)
        for key, votes in group.items():
            counts = compare(' '.join(key), anchors[key], votes, voids.get(key, []) if group is early else [])
            if group is early and key[0] != YB:
                totals[selected[key]['track'][0]].update(counts)
    print('\n首批内容可比较（B 仅豆包）：', {t: dict(v) for t, v in totals.items()})
    bad = anchors[YB, D].bad
    possible = [set(s) for s in combinations(DOMAINS[D], N[D]-early[YB, D]['r1c'].earned)]
    print('元宝支付 r1c 与正式错项重合数→相容集合数：', dict(sorted(Counter(len(s & bad) for s in possible).items())))
    print('所有相容集合的交集：', sorted(set.intersection(*possible)))


if __name__ == '__main__':
    main()
