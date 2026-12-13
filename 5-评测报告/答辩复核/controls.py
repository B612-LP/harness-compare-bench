"""同一批三产品：固定比较单位，分别收紧响应标签、题面和达标端点。只读公开派生。"""
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SCENE = ROOT / '3-表现现场'
LOW = SCENE / 'DeepSeek低档对照-2026-12-12'
NAMES = {'codex': 'C', 'dsh': 'D', 'workbuddy': 'W'}
TASKS = {'bird-ca-schools-15': 'BIRD', 'dabstep-payments-10': '支付', 'exercism-py-6': 'Exercism',
         'lcb-recent-hard-4': 'LCB', 'tb-cargo-plan': 'Cargo'}


def require(ok, where):
    if not ok:
        raise ValueError(str(where))


def read(path, digest):
    body = path.read_bytes()
    require(sha256(body).hexdigest() == digest, path.name)
    return json.loads(body)


def paired():
    raw = read(SCENE / '双档控制证据-2026-12-13/records.json',
               '9187686354f1ad021943a54bd4a39f7ea6e17fe2dbf570d44ce9e0c5df6024f3')
    base = read(LOW / '控制证据/records.json', raw['low_controls_sha256'])
    high = read(HERE.parent / '双档同题对照-2026-12-12/high.json', raw['high_scores_sha256'])
    low = read(LOW / 'scores.json', high['low_sha256'])
    require(low['fixture_commit'] == high['fixture_commit'] and high['matrix_sha256'] == raw['matrix_sha256'], '批次')
    rows, gaps = {}, set()
    for key, task in TASKS.items():
        rule = low['cases'][key]
        path, = [p for p in rule['files_sha256'] if p.endswith('instruction.md')]
        prompt = (ROOT / path).read_bytes()
        exact = sha256(prompt).hexdigest()
        short = sha256(prompt.removesuffix(b'\n')).hexdigest()
        require(rule['files_sha256'][path] == exact == high['cases'][key]['task_sha256'], task)
        for product, code in NAMES.items():
            scores, tagged, full = [], True, True
            for table in (low, high):
                arm = table['effort']
                row = table['cases'][key]['records'][product]
                obs = raw['cases'][key][arm][product].copy()
                if arm == 'low':
                    require(obs.keys().isdisjoint(base[key][product]), '重复字段')
                    obs.update(base[key][product])
                require(obs['model_record_sha256'] == row['model_record_sha256'] and
                        obs['effort'] == arm and obs['task_sha256'] == exact, (task, code, arm))
                if row['status'] != 'scored':
                    require('reward' not in row, '缺失不得补零')
                    gaps.add((task, code, arm, row['status']))
                    continue
                failed = set(row['failed'])
                require(row['gates_passed'] is True and len(failed) == len(row['failed']) and
                        failed <= set(rule['items']) and row['earned'] == len(rule['items']) - len(failed), task)
                passed = row['earned'] >= rule['threshold'] and not failed.intersection(rule['critical'])
                require(passed == row['reward'], (task, code, '达标'))
                scores.append((passed, passed and (task != 'Cargo' or row['route_feasible'] is True)))
                if code == 'C':
                    require(obs['tagged_messages'] == 0, '回合不等于响应')
                    tagged = False
                elif code == 'D':
                    require(obs['assistant_messages'] > 0 and
                            obs['replay_model'] == obs['request_model'] == 'deepseek-flash', 'DSH 响应')
                else:
                    require(obs['tagged_messages'] > 0 and
                            obs['response_model'] == obs['request_model'] == 'deepseek-v4.1-flash', 'WB 响应')
                fields = ['native_task_sha256'] + (['terminal_text_sha256'] if code == 'W' else [])
                for field in fields:
                    require(obs[field] == exact or (code == 'W' and obs[field] == short), field)
                    full &= obs[field] == exact
            if len(scores) == 2:
                rows[task, code] = (tagged, full, scores)
    require(gaps == {('BIRD', 'D', arm, 'transport_unknown') for arm in ('low', 'high')} |
                    {(t, 'W', 'high', 'invalid_boundary') for t in ('支付', 'LCB')}, '缺失集合')
    return rows


def compare(rows, tag=False, text=False, endpoint=0):
    eligible = {k: scores for k, (t, f, scores) in rows.items() if (not tag or t) and (not text or f)}
    contrasts, disagreement = [], [[], []]
    for task in TASKS.values():
        for a, b in combinations(NAMES.values(), 2):
            if (task, a) not in eligible or (task, b) not in eligible:
                continue
            pair = task + '·' + a + b
            contrasts.append(pair)
            for i in (0, 1):
                if eligible[task, a][i][endpoint] != eligible[task, b][i][endpoint]:
                    disagreement[i].append(pair)
    return len(eligible), contrasts, *disagreement


def main():
    rows = paired()
    lines = []
    for name, tag, text in [('原判', False, False), ('只加题面', False, True),
                            ('只加响应', True, False), ('响应和题面', True, True)]:
        n, pairs, lo, hi = compare(rows, tag, text)
        line = f'| {name} | {n} | {len(pairs)} | {"、".join(lo) or "无"} | {"、".join(hi) or "无"} |'
        print(line, '留存：', ' '.join(pairs))
        lines.append(line)
    page = (HERE / '比较边界.md').read_text(encoding='utf-8')
    require('\n'.join(lines) in page, '核对公开结果表')
    _, pairs, lo, hi = compare(rows)
    require(len(pairs) == 9 and lo == ['Cargo·CD', 'Cargo·CW'] and hi == ['支付·CD'], '分歧坐标')
    require(compare(rows, True)[1] == ['Exercism·DW', 'Cargo·DW'] and
            compare(rows, True, True)[1] == ['Exercism·DW'], '响应子集')
    require(compare(rows, text=True)[1] == [p for p in pairs if not ('W' in p and p.startswith(('BIRD', 'Cargo')))], '字节子集')
    require(compare(rows, endpoint=1) == (12, pairs, lo, hi + lo), '只改路线要求')
    require([rows['Cargo', p][2][1] for p in 'CDW'] == [(True, True), (True, False), (True, False)], '方向')
    print('CONTROL_OK  高档加路线要求：', ' '.join(hi + lo), '；不改历史分。')


if __name__ == '__main__':
    main()
