"""Reconcile the public projections only. No private archive or checker required."""
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
PRODUCTS = ['codex', 'dsh', 'workbuddy', 'doubao']


def check(ok, reason):
    if not ok:
        raise SystemExit('FAIL: ' + reason)


def pinned(path, digest):
    raw = path.read_bytes()
    check(hashlib.sha256(raw).hexdigest() == digest, path.name)
    return json.loads(raw)


def main():
    data = pinned(HERE / 'records.json', 'eb983e2ac07af525867f9f5e3bf876436d4ab95f4856d43bd094bca388df3023')
    scores = pinned(HERE.parent / 'scores.json', 'f731a67a26a9642f1dfdb572ac690fa31f94b58364b2dadb7b4787a8d03dbfbc')
    check(len(data) == 5 and data.keys() == scores['cases'].keys(), 'tasks')
    totals = Counter()
    traces = set()
    statuses = Counter()
    print('task', *PRODUCTS, 'DSH-replay WB-tagged WB-error-untagged')
    for task, row in data.items():
        case = scores['cases'][task]
        base, = [v for n, v in case['files_sha256'].items() if n.endswith('instruction.md')]
        check(list(row) == PRODUCTS, task)
        for product, a in row.items():
            origin = case['records'][product]
            statuses[origin['status']] += 1
            check(a['model_record_sha256'] == origin['model_record_sha256'] and a['task_sha256'] == base, 'source')
            check(a['effort'] == scores['effort'] == 'low', 'effort')
            for key, value in a.items():
                if key.endswith('_sha256'):
                    check(re.fullmatch('[0-9a-f]{64}', value), key)
            traces.add(a['trace_sha256'])
            check(0 <= a['calls'] == a['results'] == a['matched_ids'] <= a['trace_rows'] // 2, 'pair counts')
            check(a['skill_name_hits'] == a['skill_arg_hits'] == 0, 'skill marker')
            totals[product] += a['calls']
        c, d, w, b = row.values()
        check(c['turn_model'] == d['request_model'] == 'deepseek-flash' and c['metadata_fallback_warnings'] == 1, 'CLI')
        check(c['skill_instructions'] is c['host_skill_instructions'] is False, 'instruction flags')
        check(d['advertised_tools'] == 8 and d['skill_names_advertised'] == 0, 'tool list')
        if task == 'bird-ca-schools-15':
            origin = case['records']['dsh']
            check(origin['status'] == 'transport_unknown' and d['capture_sha256'] in origin['terminal_sha256'], 'transport receipt')
            check(d['transport_error'] and d['attempt_events'] == 1 + d['retries_started'] == 6, 'retry')
            check(d['replay_model'] is None and d['calls'] == d['assistant_messages'] == 0, 'missing response')
        else:
            check(d['replay_model'] == d['request_model'] and d['assistant_messages'] > 0 and d['retries_started'] == 0, 'replay')
        if task == 'dabstep-payments-10':
            check(d['launch'] == 2 and d['prior_exit'] == -6 and d['prior_cli_events'] == 0, 'startup')
        else:
            check(d['launch'] == 1, 'launch')
        check(w['request_model'] == w['response_model'] == scores['columns']['workbuddy'][1].lower(), 'WB model')
        check(w['assistant_messages'] == w['tagged_messages'] + w['untagged_errors'], 'WB coverage')
        check(b['terminal_ui_model'] == scores['columns']['doubao'][1] and b['extended_prompt_sha256'] != base, 'UI')
        check(b['actual_model_id'] is None and b['server_terminal_verified'] is False, 'unknown backend')
        print(task, *(r['calls'] for r in row.values()), d['assistant_messages'], w['tagged_messages'], w['untagged_errors'])
    check(len(traces) == 20 and statuses == {'scored': 19, 'transport_unknown': 1}, 'denominator')
    print('calls', *[totals[k] for k in PRODUCTS], 'total', sum(totals.values()))
    print('PASS: 20 public joins; 19 scored, 1 transport; 0 skill substrings in projected names/arguments.')
    print('Private records, backend identity and hidden Skill use NOT verified.')


if __name__ == '__main__':
    main()
