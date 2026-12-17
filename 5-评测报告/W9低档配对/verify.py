"""离线重算同题低档对。依赖两份固定公开派生表，不执行候选或判卷器。"""
import hashlib
import itertools
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / '3-表现现场/DeepSeek低档对照-2026-12-12'
PRODUCT = {'C': 'codex', 'D': 'dsh', 'W': 'workbuddy', 'B': 'doubao'}
TASK = {'bird-ca-schools-15': 'BIRD', 'dabstep-payments-10': 'DAB',
        'exercism-py-6': 'Exercism', 'lcb-recent-hard-4': 'LCB', 'tb-cargo-plan': 'Cargo'}


def require(ok, where):
    if not ok:
        raise ValueError(where)


def load(name, digest):
    path = SOURCE / name
    require(path.resolve(strict=True) == path and path.is_file(), name)
    raw = path.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == digest, name)
    return json.loads(raw)


def verdict(case, record):
    if record['status'] == 'transport_unknown':
        require('reward' not in record, '传输故障不可赋分')
        return None
    require(record['status'] == 'scored' and record['gates_passed'], '前置门')
    failed = set(record['failed'])
    items = set(case['items'])
    require(len(failed) == len(record['failed']) and failed <= items, '未过项')
    n = len(items - failed)
    passed = n >= case['threshold'] and not failed.intersection(case['critical'])
    require(n == record['earned'] and int(passed) == record['reward'], '判分')
    return int(passed)


def main():
    scores = load('scores.json', 'f731a67a26a9642f1dfdb572ac690fa31f94b58364b2dadb7b4787a8d03dbfbc')
    controls = load('控制证据/records.json', 'eb983e2ac07af525867f9f5e3bf876436d4ab95f4856d43bd094bca388df3023')
    require(scores['effort'] == 'low' and set(controls) == set(scores['cases']) == set(TASK), '范围')
    groups = {k: [] for k in ('有票', '同批', '双方响应', '双方官方配置', '三者交集')}
    missing = []
    print('题 / 配对 / 左右达标票 / 同批 / 双方响应 / 双方官方配置')
    for task, label in TASK.items():
        case = scores['cases'][task]
        tickets, tags, dates = {}, {}, {}
        for code, product in PRODUCT.items():
            r = case['records'][product]
            evidence = controls[task][product]
            require(evidence['model_record_sha256'] == r['model_record_sha256'] and evidence['effort'] == 'low', product)
            tickets[code] = verdict(case, r)
            dates[code] = scores['columns'][product][0]
            if code == 'D':
                tags[code] = evidence['assistant_messages'] > 0 and evidence['replay_model'] == evidence['request_model']
            elif code == 'W':
                tags[code] = evidence['tagged_messages'] > 0 and evidence['response_model'] == evidence['request_model']
            else:
                tags[code] = False  # 这两列只留回合设置或界面，不把缺证当成换模。
        for left, right in itertools.combinations(PRODUCT, 2):
            pair = left + right
            a, b = tickets[left], tickets[right]
            key = f'{label}:{pair}'
            same = dates[left] == dates[right]
            tagged = tags[left] and tags[right]
            # 官方配置是说明页列明的客户端取证分类，不从别名推断。
            official = set(pair) == {'C', 'D'}
            print(key, ' '.join('—' if v is None else str(v) for v in (a, b)), int(same), int(tagged), int(official))
            if None in (a, b):
                missing.append(key)
                continue
            for group, keep in zip(groups, (True, same, tagged, official, same and tagged and official)):
                if keep:
                    groups[group].append((key, a != b))
    require(missing == ['BIRD:CD', 'BIRD:DW', 'BIRD:DB'], missing)
    for group, rows in groups.items():
        print(group, len(rows), '分歧', [key for key, differs in rows if differs])
    require([len(rows) for rows in groups.values()] == [27, 13, 4, 4, 0], '配对分母')
    require([k for k, differs in groups['有票'] if differs] == ['Cargo:CD', 'Cargo:CW', 'Cargo:CB'], '分歧')


if __name__ == '__main__':
    main()
