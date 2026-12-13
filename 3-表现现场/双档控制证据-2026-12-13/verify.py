"""Reconcile public projections and task bytes. No runner, candidate, or grader."""
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
LOW = HERE.parent / 'DeepSeek低档对照-2026-12-12'
HIGH = ROOT / '5-评测报告/双档同题对照-2026-12-12/high.json'
PRODUCTS = ('codex', 'dsh', 'workbuddy')
ARMS = ('low', 'high')
LABELS = {'bird-ca-schools-15': 'BIRD', 'dabstep-payments-10': 'DABstep',
          'exercism-py-6': 'Exercism', 'lcb-recent-hard-4': 'LCB', 'tb-cargo-plan': 'Cargo'}


def check(ok, message):
    if not ok:
        raise SystemExit('FAIL: ' + str(message))


def sha(data):
    return hashlib.sha256(data).hexdigest()


def load(path, digest):
    data = path.read_bytes()
    check(sha(data) == digest, path.name)
    return json.loads(data)


def response(p, label, a, score):
    """Return client response alias (or None) and tagged assistant message count."""
    n = a['assistant_messages']
    if p == 'codex':
        check(a['turn_model'] == 'deepseek-flash' and a['metadata_fallback_warnings'] == 1, 'Codex settings')
        check(a['skill_instructions'] is a['host_skill_instructions'] is False, 'instruction flags')
        check(n > 0 and a['tagged_messages'] == 0, 'Codex messages')
        return None, 0
    if p == 'dsh':
        check(a['provider'] == 'deepseek-official' and a['request_model'] == 'deepseek-flash', 'DSH request')
        check(a['advertised_tools'] == 8 and a['skill_names_advertised'] == 0, 'tool names')
        if label == 'DABstep':
            check(a['launch'] == 2 and a['prior_exit'] == -6 and a['prior_cli_events'] == 0, 'first launch')
            check(a['prior_launch_sha256'] != a['capture_sha256'], 'separate launches')
        else:
            check(a['launch'] == 1, 'launch')
        if label == 'BIRD':
            check(score['status'] == 'transport_unknown' and a['capture_sha256'] in score['terminal_sha256'], 'transport')
            check(a['transport_error'] and a['attempt_events'] == 1 + a['retries_started'] == 6, 'retries')
            check(a['replay_model'] is None and n == a['calls'] == 0, 'no reply')
        else:
            check(n > 0 and a['replay_model'] == a['request_model'] and a['retries_started'] == 0, 'DSH replay')
        return a['replay_model'], n
    check(a['response_model'] == a['request_model'] == 'deepseek-v4.1-flash', 'WorkBuddy terminal')
    check(n == a['tagged_messages'] + a['untagged_errors'] and a['tagged_messages'] > 0, 'WorkBuddy messages')
    errors = label == 'Cargo' or (label == 'LCB' and a['effort'] == 'high')
    check(a['untagged_errors'] == int(errors), 'untagged error')
    if score['status'] == 'invalid_boundary':
        check(a['terminal_sha256'] in score['terminal_sha256'], 'invalid terminal')
        check(score['reason'] == {'DABstep': 'prior_answers', 'LCB': 'external_solution'}[label], 'invalid reason')
    return a['response_model'], a['tagged_messages']


def main():
    data = load(HERE / 'records.json', '9187686354f1ad021943a54bd4a39f7ea6e17fe2dbf570d44ce9e0c5df6024f3')
    old = load(LOW / '控制证据/records.json', data['low_controls_sha256'])
    high = load(HIGH, data['high_scores_sha256'])
    low = load(LOW / 'scores.json', high['low_sha256'])
    check(data['matrix_sha256'] == high['matrix_sha256'] and low['fixture_commit'] == high['fixture_commit'], 'batch')
    check(data['cases'].keys() == low['cases'].keys() == high['cases'].keys() == old.keys() == LABELS.keys(), 'tasks')
    totals, seen = Counter(), {key: set() for key in ('trace_sha256', 'capture_sha256', 'model_record_sha256')}
    common, changed, trimmed = set(), {}, set()
    print('题目 产品 工具调用(低→高) 两档有分 两档响应别名(低→高)')
    for task, label in LABELS.items():
        base = low['cases'][task]
        path, = [k for k in base['files_sha256'] if k.endswith('instruction.md')]
        text = (ROOT / path).read_bytes()
        exact, short = sha(text), sha(text.removesuffix(b'\n'))
        check(exact == base['files_sha256'][path] == high['cases'][task]['task_sha256'], path)
        for p in PRODUCTS:
            aliases, calls, rewards = [], [], []
            for arm, sheet in zip(ARMS, (low, high)):
                row = data['cases'][task][arm]
                check(tuple(row) == PRODUCTS and sheet['effort'] == arm, 'coverage')
                a = dict(row[p])
                if arm == 'low':
                    check(a.keys().isdisjoint(old[task][p]), 'low overlap')
                    a.update(old[task][p])
                s = sheet['cases'][task]['records'][p]
                check(a['task_sha256'] == exact and a['effort'] == arm, 'task, effort')
                check(a['model_record_sha256'] == s['model_record_sha256'], 'source')
                for k, v in a.items():
                    if k.endswith('_sha256'):
                        check(re.fullmatch('[a-f0-9]{64}', v), k)
                    if k in seen:
                        seen[k].add(v)
                fields = ['native_task_sha256']
                if p == 'workbuddy':
                    fields.append('terminal_text_sha256')
                for field in fields:
                    if a[field] != exact:
                        check(p == 'workbuddy' and a[field] == short, 'task text')
                        trimmed.add((field, label, arm))
                n = a['calls']
                check(0 <= n == a['results'] == a['matched_ids'] <= a['trace_rows'] // 2, 'pairs')
                check(a['skill_name_hits'] == a['skill_arg_hits'] == 0, 'projected Skill markers')
                alias, tagged = response(p, label, a, s)
                ok = s['status'] == 'scored'
                check(ok == ('reward' in s), 'missing is not zero')
                aliases.append(alias)
                calls.append(n)
                rewards.append(s.get('reward'))
                totals[arm, 'tag'] += bool(alias)
                totals[arm, 'scored_tag'] += ok and bool(alias)
                totals[arm, 'scored'] += ok
                totals[arm, 'all'] += n
                totals[p, arm, 'scored'] += ok
                totals[p, arm, 'calls'] += n
                totals[p, arm, 'tagged'] += tagged
                totals[p, arm, 'messages'] += a['assistant_messages']
            paired = None not in rewards
            print(label, p, calls, paired, aliases)
            if label == 'DABstep' and p in ('codex', 'dsh'):
                score = high['cases'][task]['records'][p]
                earned = len(base['items']) - len(score['failed'])
                check(calls[1] == 57 and earned == score['earned'] == (7 if p == 'codex' else 8), 'DABstep contrast')
                print('DABstep high', p, 'calls:', calls[1], 'score:', earned, '/', len(base['items']))
            if not paired:
                continue
            totals[p, 'paired'] += 1
            for arm, n in zip(ARMS, calls):
                totals[arm, 'paired_calls'] += n
            if all(aliases):
                check(aliases[0] == aliases[1], 'within-product alias')
                common.add((label, p))
                totals[p, 'tag_pair'] += 1
            if rewards[0] != rewards[1]:
                changed[label, p] = (rewards, all(aliases))
    check(all(len(s) == 30 for s in seen.values()), 'source coverage')
    check(trimmed == {(k, t, a) for k in ('native_task_sha256', 'terminal_text_sha256')
                      for t in ('BIRD', 'Cargo') for a in ARMS
                      if (k, t, a) != ('terminal_text_sha256', 'Cargo', 'high')}, 'LF')
    check(changed == {('DABstep', 'dsh'): ([0, 1], True), ('Cargo', 'codex'): ([0, 1], False)}, 'changes')
    shared = [t for t in LABELS.values() if sum((t, p) in common for p in PRODUCTS) > 1]
    check(shared == ['Exercism', 'Cargo'] and len(common) == 7, 'shared tasks')
    for key, t in LABELS.items():
        if t in shared:
            for p in ('dsh', 'workbuddy'):
                check((t, p) in common and all(d['cases'][key]['records'][p]['reward'] for d in (low, high)), t)
                if t == 'Cargo':
                    check(high['cases'][key]['records'][p]['route_feasible'] is False, 'route')
    page = (HERE / 'README.md').read_text(encoding='utf-8')
    for p, name in zip(PRODUCTS, ('Codex', 'DSH', 'WorkBuddy')):
        counts = [f"{totals[p, a, 'scored']}/5" for a in ARMS]
        labels = [f"{totals[p, a, 'tagged']}/{totals[p, a, 'messages']}" for a in ARMS]
        tools = [str(totals[p, a, 'calls']) for a in ARMS]
        line = (f"| {name} | {' → '.join(counts)} | {totals[p, 'paired']} 对 | {totals[p, 'tag_pair']} 对 | "
                f"{' → '.join(labels)} | {' → '.join(tools)} |")
        check(line in page.splitlines(), name + ' table')
        print(line)
    for arm, expected in zip(ARMS, ((9, 9, 14, 430, 376), (9, 7, 12, 468, 389))):
        summary = {k: totals[arm, k] for k in ('tag', 'scored_tag', 'scored', 'all', 'paired_calls')}
        check(tuple(summary.values()) == expected, arm)
        print(arm, summary)
    print('LF omissions:', sorted(trimmed))
    pairs = sum(totals[p, 'paired'] for p in PRODUCTS)
    check(pairs == 12, 'scored pairs')
    print(f'PASS: {len(common)}/{pairs} scored pairs with response aliases; shared: {shared}; changed: {changed}')
    print('Public projections only; raw traces, backend identity and hidden Skills not verified.')


if __name__ == '__main__':
    main()
