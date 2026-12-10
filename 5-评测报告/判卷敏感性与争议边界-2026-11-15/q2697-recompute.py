#!/usr/bin/env python3
"""复算五张固定公开票的假设阈值；不执行或导入旧 checker/候选。"""
import argparse
import copy
import hashlib
import json
import pathlib
import sys

ROWS = (
    ('A', 'codex', '3-表现现场/r1030-formal-a1/runs/codex__dabstep-payments-10/checker.stdout.json', '9f040885cd97322be3d1fcdb4fc1d9ac0cb11944c074bb6c8f3b2b9bd908615f', 7),
    ('A', 'dsh', '3-表现现场/r1030-formal-a1/runs/dsh__dabstep-payments-10/checker.stdout.json', '59db105115925b433361f07b7d90429bd61c720124a42ba63e2ea8bcec1eef23', 7),
    ('B', 'yuanbao', '3-表现现场/r1101-formal-b1/runs/yuanbao__dabstep-payments-10/checker.stdout.json', '1135c0c7202c8aaff6318f11cb59e48b4f5bd3607f5fcd3be4e00c81f8fbf773', 2),
    ('B', 'doubao', '3-表现现场/r1101-formal-b1/runs/doubao__dabstep-payments-10/checker.stdout.json', '92cc32059e8b27d242bf412d4ed1674d313591972e3a9f84494802f392f484cc', 7),
    ('W', 'workbuddy', '3-表现现场/r20261031-wb-replacement/runs/dabstep-payments-10/checker.stdout.json', 'c9d8b3432b9db19ed99e8c52a4079597bdcec875f42f9848c4c274cb5ac20b17', 6),
)
IDS = frozenset(('q5', 'q49', 'q70', 'q1273', 'q1305', 'q1464', 'q1681', 'q1753', 'q1871', 'q2697'))
GATES = frozenset(('answers_format', 'input_integrity'))

class Unknown(ValueError):
    """未满足固定票条件时绝不推断假设达标结果。"""

def require(condition, reason):
    if not condition:
        raise Unknown(reason)

def decode_pinned(b, pin):
    require(hashlib.sha256(b).hexdigest() == pin, 'stdout SHA-256 不符')
    return json.loads(b)

def analyze(d, expected_correct):
    require(isinstance(d, dict), '顶层不是对象')
    require(d.get('case') == d.get('case_id') == 'dabstep-payments-10', '题目身份不符')
    require(d.get('scoring_mode') == 'official-compat', '计分模式不符')
    require(type(d.get('n_tasks')) is int and d['n_tasks'] == 10, '题数未知或错误')
    require(type(d.get('threshold')) in (float, int) and d['threshold'] == 0.8, '阈值未知或错误')
    compat = d.get('official_compat')
    require(isinstance(compat, dict) and compat.get('scorer_version') == 'dabstep-official-port-v0.1', '兼容轨/版本未知')
    checks = compat.get('checks')
    require(isinstance(checks, list) and all(isinstance(c, dict) for c in checks), '逐项不可读')
    require(len(checks) == 12, '题目或门数量异常')
    ids = [c.get('id') for c in checks]
    require(all(type(i) is str for i in ids) and len(set(ids)) == 12 and set(ids) == IDS | GATES, '题目/门缺失、重复或未知')
    byid = {c['id']: c for c in checks}
    require(all(type(c.get('pass')) is bool for c in checks), '题目或门非布尔')
    require(all(byid[q].get('task_id') == q[1:] for q in IDS), '题号与 task_id 不一致')
    require(all(byid[g]['pass'] is True for g in GATES), '门失败或不可判定')
    require(d.get('gates') == {g: True for g in GATES}, '顶层门与逐项门不一致')
    require(d.get('checks') == checks, '顶层逐项与兼容轨不一致')
    require(byid['q2697']['pass'] is False, '争议题记录与本固定研究不符')
    correct = sum(byid[q]['pass'] for q in IDS)
    require(type(expected_correct) is int and correct == expected_correct, '与固定正式票计数不符')
    require(type(d.get('correct')) is int and type(compat.get('correct')) is int and d['correct'] == compat['correct'] == correct, '计数不一致')
    require(type(d.get('reward')) is int and type(compat.get('reward')) is int and d['reward'] == compat['reward'] == 0, '原 reward 不一致')
    require(type(d.get('weighted')) in (int, float) and type(compat.get('weighted')) in (int, float) and d['weighted'] == compat['weighted'] == correct * 10, '原加权分不一致')
    require(type(d.get('score_rate')) in (int, float) and type(compat.get('score_rate')) in (int, float) and d['score_rate'] == compat['score_rate'] == correct / 10, '原比例不一致')
    other = sum(byid[q]['pass'] for q in IDS if q != 'q2697')
    return {'original': f'{correct}/10', 'q2697': False, 'exclusion': f'{other}/9', 'exclusion_pass': 5 * other >= 4 * 9, 'assume_q2697_pass': f'{other + 1}/10', 'assume_q2697_pass_result': 5 * (other + 1) >= 4 * 10}

def selftest(tickets):
    c = tickets['codex']
    def mutate(fn):
        x = copy.deepcopy(c)
        fn(x)
        return x
    def remove_gate(d):
        d['official_compat']['checks'] = [c for c in d['official_compat']['checks'] if c['id'] != 'answers_format']
    def fail_gate(d):
        next(c for c in d['official_compat']['checks'] if c['id'] == 'answers_format')['pass'] = False
    def missing_question(d):
        d['official_compat']['checks'] = [c for c in d['official_compat']['checks'] if c['id'] != 'q5']
    def duplicate_question(d):
        d['official_compat']['checks'].append(copy.deepcopy(next(c for c in d['official_compat']['checks'] if c['id'] == 'q5')))
    def unknown_gate(d):
        next(c for c in d['official_compat']['checks'] if c['id'] == 'input_integrity')['pass'] = None
    def equal_length_duplicate(d):
        checks = d['official_compat']['checks']
        index = next(i for i, item in enumerate(checks) if item['id'] == 'q49')
        checks[index] = copy.deepcopy(next(item for item in checks if item['id'] == 'q5'))
    def equal_length_replacement(d):
        item = next(item for item in d['official_compat']['checks'] if item['id'] == 'q49')
        item['id'] = 'q9999'
        item['task_id'] = '9999'
    def wrong_task_id(d):
        next(item for item in d['official_compat']['checks'] if item['id'] == 'q49')['task_id'] = '70'
    def nonboolean_question(d):
        next(item for item in d['official_compat']['checks'] if item['id'] == 'q49')['pass'] = 0
    cases = [
        ('missing_question', missing_question, '题目或门数量异常'),
        ('duplicate_question', duplicate_question, '题目或门数量异常'),
        ('missing_gate', remove_gate, '题目或门数量异常'),
        ('failed_gate', fail_gate, '门失败或不可判定'),
        ('unknown_gate', unknown_gate, '题目或门非布尔'),
        ('equal_length_duplicate', equal_length_duplicate, '题目/门缺失、重复或未知'),
        ('equal_length_replacement', equal_length_replacement, '题目/门缺失、重复或未知'),
        ('wrong_task_id', wrong_task_id, '题号与 task_id 不一致'),
        ('nonboolean_question', nonboolean_question, '题目或门非布尔'),
    ]
    for label, fn, expected_reason in cases:
        try:
            analyze(mutate(fn), 7)
        except Unknown as exc:
            if str(exc) != expected_reason:
                raise RuntimeError(f'{label} 由错误检查拒绝：{exc}') from exc
        else:
            raise RuntimeError('自测未拒绝 '+label)
    synthetic = b'{"test":true}'
    if decode_pinned(synthetic, hashlib.sha256(synthetic).hexdigest()) != {'test': True}:
        raise RuntimeError('哈希正控不符')
    try:
        decode_pinned(synthetic, '0' * 64)
    except Unknown as exc:
        if str(exc) != 'stdout SHA-256 不符':
            raise RuntimeError(f'错误哈希由错误检查拒绝：{exc}') from exc
    else:
        raise RuntimeError('自测未拒绝错误哈希')
    high = analyze(c, 7)
    low = analyze(tickets['yuanbao'], 2)
    if high['exclusion'] != '7/9' or high['exclusion_pass'] or not high['assume_q2697_pass_result']:
        raise RuntimeError('A 轨正控不符')
    if low['exclusion'] != '2/9' or low['assume_q2697_pass'] != '3/10' or low['assume_q2697_pass_result'] or low == high:
        raise RuntimeError('差异化正控不符')
    return ['codex_7_of_9_and_8_of_10', 'yuanbao_2_of_9_and_3_of_10', 'valid_hash_positive', 'reject_wrong_hash_by_hash_check'] + ['reject_' + label + '_by_expected_check' for label, _, _ in cases]

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=pathlib.Path, required=True, help='公开仓根目录（只读）')
    args = parser.parse_args()
    tickets = {}
    results = []
    errors = []
    for track, product, rel, pin, expected in ROWS:
        try:
            b = (args.repo / rel).read_bytes()
            d = decode_pinned(b, pin)
            result = analyze(d, expected)
            tickets[product] = d
            results.append({'track': track, 'product': product, **result})
        except (OSError, ValueError, TypeError, KeyError) as e:
            results.append({'track': track, 'product': product, 'status': 'unknown', 'reason': str(e)})
            errors.append(product)
    tests = None
    if len(tickets) == len(ROWS):
        tests = selftest(tickets)
    print(json.dumps({'kind': 'fixed_public_ticket_arithmetic_not_regrading', 'results': results, 'selftests_passed': tests, 'unknown_products': errors}, ensure_ascii=False, indent=2))
    return 2 if errors else 0

if __name__ == '__main__':
    try:
        sys.exit(main())
    except (RuntimeError, AssertionError) as exc:
        print('SELFTEST_FAILURE: ' + str(exc), file=sys.stderr)
        sys.exit(3)
