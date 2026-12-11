#!/usr/bin/env python3
"""Check fixed public-derived bytes/literals only; never run a candidate or judge."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import stat
import sys

EXPECTED_PINS = {'TASK.md': '269545c292a53643d6eadf38c91dee8cb7cf0af35b462a8ba5c7a157ae9b3740', 'codex/answers.recovered.jsonl': '59dfd769e6c4112153078b3783e986ff64c83fae3e3fd0249bdabe8f97ee8b17', 'codex/native-path.public-derived.json': '3754c95efe10396edd6e13749142e0ebfbf6e82d8757d54967817354f07a90b2', 'dsh/answers.recovered.jsonl': '66c8182179831656ef42210b81c7ca7b63bd9d7c1f76bfe81db1434c518e39b7', 'dsh/native-path.public-derived.json': 'cddd229d5f08f08fcabcb87a23730a205f1406eb18d2ccea5cb90f1f9e9d258b', 'observations.public-derived.json': '6403652935da0b6c49301298da65ac0c77cab7d011e1e436afb2b2667b3991a2'}
TASK_IDS = {'5', '49', '70', '1273', '1305', '1464', '1681', '1753', '1871', '2697'}


def require(ok, message):
    if not ok:
        raise ValueError(message)


def strict_json(text):
    def pairs(items):
        result = {}
        for key, value in items:
            require(key not in result, 'duplicate JSON key')
            result[key] = value
        return result
    def nonfinite(_):
        raise ValueError('non-finite JSON value')
    return json.loads(text, object_pairs_hook=pairs, parse_constant=nonfinite)


def read_plain(path, cap):
    path = Path(path)
    require(not any(p.is_symlink() for p in (path, *path.parents)), 'symlink not accepted')
    before = path.lstat()
    require(stat.S_ISREG(before.st_mode) and before.st_size <= cap, 'not a bounded ordinary file')
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    try:
        opened = os.fstat(fd)
        chunks = []
        size = 0
        while True:
            chunk = os.read(fd, min(65536, cap + 1 - size))
            if not chunk:
                break
            chunks.append(chunk)
            size += len(chunk)
            require(size <= cap, 'file grew beyond cap')
        after = os.fstat(fd)
    finally:
        os.close(fd)
    key = lambda s: (s.st_dev, s.st_ino, s.st_mode, s.st_size, s.st_mtime_ns, s.st_ctime_ns)
    require(key(before) == key(opened) == key(after) == key(path.lstat()), 'file changed while reading')
    return b''.join(chunks)


def verify_lifecycle(observation):
    records = observation['supervisor_tool_settlement_records']
    require(isinstance(records, dict) and set(records) == {'codex', 'dsh'}, 'wrong lifecycle members')
    expected_times = {'codex': '2026-12-11T15:40:26.286+08:00',
                      'dsh': '2026-12-11T15:39:47.884+08:00'}
    for product, row in records.items():
        require(isinstance(row, dict), 'bad lifecycle record')
        require(row['event_type'] == 'job/settled' and row['status'] == 'killed'
                and row['cause'] == 'teardown' and row['producer_reported'] is True
                and row['detail'] == 'signal: SIGTERM', 'wrong tool settlement')
        require(row['recorded_at'] == expected_times[product]
                and row['recorded_at'] < observation['cutoff_evidence'][product]['native_complete_at'],
                'tool settlement timing differs')
        require(row['child_exit_code_verified'] is False and row['exact_cutoff_snapshot_verified'] is False
                and row['supervisor_receipt_recovered'] is False, 'lifecycle scope overclaim')
        digest = row['source_sha256']
        require(isinstance(digest, str) and len(digest) == 64
                and set(digest) <= set('0123456789abcdef'), 'bad lifecycle source binding')
        require(type(row['source_physical_line']) is int and row['source_physical_line'] > 0
                and type(row['event_seq']) is int and row['event_seq'] >= 0, 'bad lifecycle coordinates')


def parse_answers(raw):
    require(len(raw) <= 1048576, 'answer exceeds 1 MiB')
    lines = raw.decode('utf-8').splitlines()
    require(len(lines) == 10, 'expected exactly ten lines')
    answers = {}
    for line in lines:
        item = strict_json(line)
        require(isinstance(item, dict) and set(item) == {'task_id', 'answer'}, 'unexpected answer keys')
        tid, answer = item['task_id'], item['answer']
        require(isinstance(tid, str) and isinstance(answer, str), 'IDs and answers must be strings')
        require(tid in TASK_IDS and tid not in answers, 'unexpected or duplicate task ID')
        answer.encode('utf-8')  # Reject unpaired Unicode surrogates.
        answers[tid] = answer
    require(set(answers) == TASK_IDS, 'wrong task ID set')
    return answers


def verify(folder):
    require(bool(EXPECTED_PINS), 'missing fixed public file pins')
    raw_files = {}
    for rel, expected in EXPECTED_PINS.items():
        path = Path(rel)
        require(not path.is_absolute() and '..' not in path.parts, 'bad fixed member')
        raw = read_plain(folder / path, 2097152)
        require(hashlib.sha256(raw).hexdigest() == expected, 'public file pin differs: ' + rel)
        raw_files[rel] = raw
    observation = strict_json(raw_files['observations.public-derived.json'].decode('utf-8'))
    require(observation['schema'] == 'independent-dab-public-observation-v1', 'wrong schema')
    verify_lifecycle(observation)
    require(observation['observed_denominators'] == {
        'launched': 2, 'native_completed': 2, 'host_exit_code_verified': 0,
        'exact_cutoff_snapshot_verified': 0, 'current_ten_row_answers': 2,
        'not_launched_after_supervision_loss': 4, 'outer_tool_teardown_records': 2}, 'wrong denominator record')
    expected_slots = {(p, n) for p in ('codex', 'dsh') for n in (1, 2, 3)}
    trials = observation['trials']
    require(len(trials) == 6 and {(r['product'], r['trial']) for r in trials} == expected_slots,
            'not the six declared slots')
    for row in trials:
        require(row['state'] == ('native-completed-outer-tool-teardown-cutoff-unknown' if row['trial'] == 1 else 'not-launched')
                and row['score_assigned'] is False, 'bad slot state')
    task_sha = hashlib.sha256(raw_files['TASK.md']).hexdigest()
    require(task_sha == observation['common_task_sha256'], 'task pin differs')
    repo = folder.parent.parent
    for rel, expected in observation['canonical_input_pins'].items():
        p = Path(rel)
        require(p.parts[:3] == ('2-用例', 'dabstep-payments-10', 'inputs')
                and len(p.parts) == 4 and '..' not in p.parts, 'bad canonical member')
        raw = read_plain(repo / p, 30000000)
        require(len(raw) == expected['bytes'] and hashlib.sha256(raw).hexdigest() == expected['sha256'],
                'canonical source differs: ' + rel)
    require(len(observation['canonical_input_pins']) == 7, 'expected seven input pins')
    answers = {p: parse_answers(raw_files[p + '/answers.recovered.jsonl']) for p in ('codex', 'dsh')}
    for p, values in answers.items():
        detail = observation['products'][p]
        require(values['49'] == detail['q49_raw'] == 'A. NL' and values['70'] == detail['q70_raw'], 'literal differs')
        require(hashlib.sha256(raw_files[p + '/answers.recovered.jsonl']).hexdigest() == detail['answer_raw_sha256'],
                'answer pin differs')
    diff = {tid: {p: answers[p][tid] for p in answers} for tid in sorted(TASK_IDS, key=int)
            if answers['codex'][tid] != answers['dsh'][tid]}
    require(observation['raw_vector_comparison']['equal_strings'] == 10 - len(diff) == 8
            and observation['raw_vector_comparison']['different_strings'] == diff, 'vector comparison differs')
    return {'status': 'public-derived-bytes-and-literals-match', 'canonical_input_pins': 7,
            'declared_slots': 6, 'declared_launched': 2, 'current_structural_answers': 2,
            'equal_raw_answer_strings': 8, 'q70_raw': {p: answers[p]['70'] for p in answers},
            'scope': 'fixed public bytes, input pins, JSON structure and literal equality only; not raw-source authentication, score, exact cutoff, backend or iid',
            'candidate_executed': False, 'judge_executed': False, 'product_invoked': False}


def self_test():
    rows = [{'task_id': tid, 'answer': 'A. NL' if tid == '49' else 'Yes' if tid == '70' else ''}
            for tid in sorted(TASK_IDS, key=int)]
    pack = lambda items: ('\n'.join(json.dumps(row) for row in items) + '\n').encode()
    require(parse_answers(pack(rows))['70'] == 'Yes', 'silently normalized q70')
    bad = [rows[:-1], rows + [rows[0]], [dict(row, extra=1) for row in rows],
           [dict(row, task_id=int(row['task_id'])) for row in rows],
           [dict(row, task_id=rows[0]['task_id']) for row in rows],
           [dict(row, answer=None) for row in rows]]
    for items in bad:
        try:
            parse_answers(pack(items))
        except (ValueError, UnicodeError):
            continue
        raise ValueError('negative answer mutation accepted')
    for text in ('{"a":1,"a":2}', '{"a":NaN}'):
        try:
            strict_json(text)
        except ValueError:
            continue
        raise ValueError('invalid JSON accepted')
    fixture = {'cutoff_evidence': {
        'codex': {'native_complete_at': '2026-12-11T15:46:17.872+08:00'},
        'dsh': {'native_complete_at': '2026-12-11T15:44:28.086+08:00'}},
        'supervisor_tool_settlement_records': {}}
    for product, when in (('codex', '2026-12-11T15:40:26.286+08:00'),
                          ('dsh', '2026-12-11T15:39:47.884+08:00')):
        fixture['supervisor_tool_settlement_records'][product] = {
            'event_type': 'job/settled', 'status': 'killed', 'cause': 'teardown',
            'producer_reported': True, 'detail': 'signal: SIGTERM', 'recorded_at': when,
            'child_exit_code_verified': False, 'exact_cutoff_snapshot_verified': False,
            'supervisor_receipt_recovered': False, 'source_sha256': '0' * 64,
            'source_physical_line': 1, 'event_seq': 0}
    verify_lifecycle(fixture)
    mutations = []
    for field, value in (('cause', 'producer'), ('recorded_at', '2026-12-11T16:00:00.000+08:00'),
                         ('child_exit_code_verified', True), ('source_sha256', 'not-a-sha')):
        item = strict_json(json.dumps(fixture))
        item['supervisor_tool_settlement_records']['codex'][field] = value
        mutations.append(item)
    for item in mutations:
        try:
            verify_lifecycle(item)
        except ValueError:
            continue
        raise ValueError('invalid lifecycle mutation accepted')
    return {'status': 'literal-and-lifecycle-self-test-match', 'positive': 2, 'rejected_mutations': 12,
            'case_normalization_performed': False, 'candidate_executed': False}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--self-test', action='store_true')
    args = ap.parse_args()
    try:
        result = self_test() if args.self_test else verify(Path(__file__).resolve().parent)
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return 0
    except (ValueError, OSError, UnicodeError, KeyError, TypeError) as exc:
        print(json.dumps({'status': 'reject', 'error': str(exc)}, ensure_ascii=False), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
