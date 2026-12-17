"""按逐格配置、原生题面摘录及低档票重算配对。只读，不执行候选或判卷器。"""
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


ORIGIN = 'https://api.deepseek.com'
LAUNCHERS = {248: '274f1247c6ec336de8eb64a133a791303da236d4051f082c292e6459fa977759',
             260: 'dc3ef144908ac4abac2c1929fd62cf13e9856f6492e2b6763dc04ebedaacc608'}


def official(fields):
    origins = [fields[k] for k in ('api_origin', 'endpoint') if k in fields]
    return origins == [ORIGIN]


def facets(code, t, obs, e):
    for key in ('model_record_sha256', 'trace_sha256'):
        require(obs[key] == e[key], key)
    require(e['matched_ids'] == e['calls'] == e['results'] and
            e['skill_arg_hits'] == e['skill_name_hits'] == 0, 'Skill 字串与调用配对')
    common = f"{TASK[t]} {code} {e['calls']}次"
    if code == 'C':
        require(e['turn_model'] == 'deepseek-flash' and e['tagged_messages'] == 0, common)
        require(e['skill_instructions'] is e['host_skill_instructions'] is False, common)
        require(obs['wire_protocol'] == 'responses' and obs['network_access'] is False and
                obs['version'] == 'codex-cli 0.163.0' and 0 < obs['turn_row'] <= e['trace_rows'] and
                (obs['permission'], obs['approval']) == ('workspace-write', 'never'), common)
        print(common, e['turn_model'], obs['endpoint'], obs['wire_protocol'], obs['permission'], obs['approval'], '两项指令关')
    if code == 'D':
        require(obs['provider'] == e['provider'] == 'deepseek-official' and e['request_model'] == 'deepseek-flash', common)
        messages = e['assistant_messages']
        row = 248 if TASK[t] == 'BIRD' else 260
        require(obs['launcher_row'] == row and obs['launcher_sha256'] == LAUNCHERS[row] and
                obs['launcher_flags'] == ['--permission-mode','workspace-write','--approval-policy','never'], common)
        require(obs['assistant_rows'] == messages and obs['replay_kind'] == ('deepseek-messages' if messages else None), common)
        require(e['advertised_tools'] == 8 and e['skill_names_advertised'] == 0, common)
        print(common, e['request_model'], obs['api_origin'], obs['provider'], obs['replay_kind'], messages,
              '启动器行', row, *obs['launcher_flags'], '仅查工具名')
    if code == 'W':
        require(e['request_model'] == 'deepseek-v4.1-flash' and obs['intent_permission'] == 'fullAccess', common)
        print(common, e['request_model'], obs['intent_permission'], '托管 协议/内置技能未知')
    if code == 'B':
        require(obs['terminal_sha256'] == e['terminal_sha256'] and e['actual_model_id'] is None and
                e['server_terminal_verified'] is False and obs['runtime'] == '本地电脑', common)
        print(common, e['terminal_ui_model'], obs['runtime'], '界面 后端/协议/内置技能未知')


def main():
    settings = load(SOURCE.parent / '同次读回/observations.json',
                    '7c5d36f8a6897804a80931debd7f8deac28cdabd0d5453d28364190d09c56a3e')['settings']
    details = load(SOURCE.parent / '双档控制证据-2026-12-13/records.json',
                   '9187686354f1ad021943a54bd4a39f7ea6e17fe2dbf570d44ce9e0c5df6024f3')['cases']
    scores = load('scores.json', 'f731a67a26a9642f1dfdb572ac690fa31f94b58364b2dadb7b4787a8d03dbfbc')
    controls = load('控制证据/records.json', 'eb983e2ac07af525867f9f5e3bf876436d4ab95f4856d43bd094bca388df3023')
    require(scores['effort'] == 'low' and set(controls) == set(scores['cases']) == set(TASK), '范围')
    groups = {k: [] for k in ('有票', '同批', '双方响应', '双方官方配置', '三者交集', '双方题面', '题面及响应')}
    missing = []
    require(sum(e['calls'] for row in controls.values() for e in row.values()) == 559, '工具对')
    require(not any(official(x) for x in ({}, {'endpoint': '未观测'}, {'provider': 'deepseek-official'})), '官方地址反例')
    print('题 / 配对 / 左右达标票 / 同批 / 双方响应 / 双方官方配置 / 双方原题面')
    for task, label in TASK.items():
        case = scores['cases'][task]
        tickets, tags, dates, whole, direct = {}, {}, {}, {}, {}
        for code, product in PRODUCT.items():
            r = case['records'][product]
            evidence = {**controls[task][product], **details[task]['low'].get(product, {})}
            obs = settings[task][product]
            facets(code, task, obs, evidence)
            direct[code] = official(obs)
            actual = evidence.get('native_task_sha256', evidence.get('extended_prompt_sha256'))
            require(actual and (code != 'W' or actual == evidence['terminal_text_sha256']), product)
            whole[code] = actual == evidence['task_sha256']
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
            both_direct = direct[left] and direct[right]
            both_whole = whole[left] and whole[right]
            print(key, ' '.join('—' if v is None else str(v) for v in (a, b)),
                  int(same), int(tagged), int(both_direct), int(both_whole))
            if None in (a, b):
                missing.append(key)
                continue
            for group, keep in zip(groups, (True, same, tagged, both_direct, same and tagged and both_direct,
                                            both_whole, both_whole and tagged)):
                if keep:
                    groups[group].append((key, a != b))
    require(missing == ['BIRD:CD', 'BIRD:DW', 'BIRD:DB'], missing)
    for group, rows in groups.items():
        print(group, len(rows), '分歧', [key for key, differs in rows if differs])
    require([len(rows) for rows in groups.values()] == [27, 13, 4, 4, 0, 10, 3], '配对分母')
    cd, cw, cb = 'Cargo:CD', 'Cargo:CW', 'Cargo:CB'
    require([[k for k, diff in rows if diff] for rows in groups.values()] ==
            [[cd, cw, cb], [cd, cw], [], [cd], [], [cd], []], '分歧')
    print('PAIR_OK 客户端字段不能认证后端，缺少地址记录不能判为非官方。')


if __name__ == '__main__':
    main()
