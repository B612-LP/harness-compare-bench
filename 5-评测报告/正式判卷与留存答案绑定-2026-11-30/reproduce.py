#!/usr/bin/env python3
"""Fixed public score-witness projection. Never import a checker or execute a query."""
import argparse
import ast
import hashlib
import json
import math
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys

PIN = 'a1d6775f7fe7b64718a009165347b5604748ddfd27bccb39167b6b56cc85bdcc'
BASE = 'a543e39b5e2acebceaa2c08dd20cf814540f5f55'
PRODUCTS = ('codex', 'dsh')
CASES = {'dab': 'dabstep-payments-10', 'bird': 'bird-ca-schools-15'}
FORMAL = '3-表现现场/r1030-formal-a1'
ROLES = {'artifact': 'workspace/answers.jsonl', 'judge': 'checker.stdout.json',
         'receipt': 'score-receipt.json', 'meta': 'meta.json'}


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def no_duplicates(pairs):
    out = {}
    for k, v in pairs:
        check(k not in out, 'duplicate object key')
        out[k] = v
    return out


def bad_constant(_):
    raise ValueError('nonfinite JSON token')


def decode(raw):
    return json.loads(raw, object_pairs_hook=no_duplicates, parse_constant=bad_constant)


def git(root, *args):
    proc = subprocess.run(['git', '-C', str(root), *args], check=True, timeout=10,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    return proc.stdout


def fixed_objects(root, pin_path):
    b = pin_path.read_bytes()
    check(sha(b) == PIN, 'manifest digest')
    m = decode(b)
    check(m['commit'] == BASE, 'fixed commit')
    objects = m['objects']
    expected = {'runner', 'ledger', 'dab_checker', 'dab_truth', 'bird_checker', 'bird_later_checker'}
    expected |= {f'{kind}.{p}.{role}' for kind in CASES for p in PRODUCTS for role in ROLES}
    check(set(objects) == expected, 'source role census')
    raw = {}
    for role, item in objects.items():
        oid = git(root, 'rev-parse', BASE + ':' + item['path']).decode().strip()
        check(oid == item['oid'] and re.fullmatch('[0-9a-f]{40}', oid), 'fixed path/object')
        raw[role] = git(root, 'cat-file', 'blob', oid)
        check(len(raw[role]) == item['size'] and sha(raw[role]) == item['sha256'], 'fixed bytes')
    return objects, raw


def named(t, name):
    matches = [n for n in t.body if isinstance(n, ast.FunctionDef) and n.name == name]
    check(len(matches) == 1, 'fixed source function')
    return matches[0]


def assignment(t, name):
    matches = [n.value for n in t.body if isinstance(n, ast.Assign) and
               any(isinstance(x, ast.Name) and x.id == name for x in n.targets)]
    check(len(matches) == 1, 'fixed source assignment')
    return matches[0]


def static_anchors(src):
    runner_txt, dab_txt, bird_txt = (src[x].decode('utf-8') for x in ('runner', 'dab_checker', 'bird_checker'))
    runner, dab, bird = map(ast.parse, (runner_txt, dab_txt, bird_txt))
    run_text = ast.get_source_segment(runner_txt, named(runner, 'cmd_run'))
    archive = ast.get_source_segment(runner_txt, named(runner, 'archive'))
    run_judge = ast.get_source_segment(runner_txt, named(runner, 'judge'))
    check(run_text.index('res = judge(product, case)') < run_text.index('ev = archive(product, case'), 'static observation ordering')
    check('str(ws), "--json"' in run_judge and 'for p in ws.iterdir():' in archive and
          'shutil.copy2(p, ev / "workspace" / p.name)' in archive and
          '"judge": res' in archive and 'json.dumps(res,' in archive, 'static observation source')
    brief = named(dab, '_brief')
    n = ast.literal_eval(brief.args.defaults[0])
    check(n == 90 and 'text[:limit] + "…"' in ast.get_source_segment(dab_txt, brief), 'preview contract')
    numeric = re.compile(ast.literal_eval(assignment(named(dab, 'is_numeric_with_commas'), 'pattern')), re.VERBOSE)
    branch = ast.get_source_segment(dab_txt, named(dab, 'question_scorer'))
    check(branch.index('if is_numeric_with_commas') < branch.index('return compare_lists'), 'branch precedence')
    list_code = ast.get_source_segment(dab_txt, named(dab, 'compare_lists'))
    check("re.split(r'[,;]'" in list_code and 'items1.sort()' in list_code and 'items2.sort()' in list_code,
          'list branch inputs')
    strict = ast.get_source_segment(dab_txt, named(dab, 'strict_question_scorer'))
    check(tuple(re.findall(r'if task_id == "([0-9]+)"', strict)) == ('1871', '2697') and
          strict.rstrip().endswith('return question_scorer(pred, gold)'), 'strict scope')
    expected_bird = ast.literal_eval(assignment(bird, 'EXPECTED_QIDS'))
    quotes = assignment(bird, '_SQL_LITERAL_RE')
    check(isinstance(quotes, ast.Call) and ast.unparse(quotes.func) == 're.compile', 'static SQL quote lens')
    bird_lit = re.compile(ast.literal_eval(quotes.args[0]))
    check('for qid in EXPECTED_QIDS:' in ast.get_source_segment(bird_txt, named(bird, 'judge')) and
          'for tid in order:' in ast.get_source_segment(dab_txt, named(dab, 'judge')), 'fixed key order')
    check(ast.unparse(assignment(dab, 'MAX_ARTIFACT_BYTES')) == '2 * 1024 * 1024', 'frozen size cap')
    return n, numeric, set(expected_bird), bird_lit


def key(k):
    check(type(k) in (int, str) and re.fullmatch(r'[0-9]+', str(k).strip()), 'typed decimal question key')
    return str(k).strip()


def read_rows(raw, kind, expect, bird_lit):
    if kind == 'dab':
        check(len(raw) <= 2 * 1024 * 1024, 'answer length guard')
    place = 'task_id' if kind == 'dab' else 'question_id'
    body = 'answer' if kind == 'dab' else 'sql'
    chunks = [decode(line) for line in raw.decode('utf-8').splitlines() if line.strip()]
    rows, out = [], {}
    for row in chunks:
        check(type(row) is dict and set(row) == {place, body}, 'exact witness row shape')
        k, value = key(row[place]), row[body]
        check(k not in out and type(value) is str, 'unique typed candidate row')
        if kind == 'bird':
            check('--' not in bird_lit.sub("''", value), 'archived SQL shape only')
        out[k] = value
        rows.append((k, row))
    check(set(out) == expect and len(rows) == len(expect), 'exact question census')
    return rows, out


def framing(rows):
    return ('\r\n'.join(json.dumps(row, sort_keys=True, separators=(', ', ' : '))
                        for _, row in rows) + '\r\n').encode('utf-8')


def notes(j, expect):
    out = {}
    for r in j['checks']:
        cid = r['id']
        if re.fullmatch(r'q[0-9]+', cid):
            check(cid[1:] not in out and type(r['pass']) is bool and type(r['note']) is str, 'unique historical observation')
            out[cid[1:]] = r
    check(set(out) == expect, 'historical observation census')
    return out


def fingerprint_claims(tree, target, leaf):
    # Keyed or labelled candidate byte claims, not every hash or free-text note.
    def visit(val, labels):
        if type(val) is list:
            return sum(visit(x, labels) for x in val)
        if type(val) is dict:
            path_label = val.get('path')
            specific_path = type(path_label) is str and PurePosixPath(path_label).name == leaf
            return sum(visit(v, labels + (str(k),) + (('candidate_answer_path',) if specific_path else ()))
                       for k, v in val.items())
        if type(val) is not str or not re.fullmatch(r'[a-f0-9]{64}', val):
            return 0
        folded = '.'.join(labels).lower()
        tagged = re.search('artifact|answer|candidate', folded) and re.search('sha256|digest|hash', folded)
        return int(val == target or bool(tagged))
    return visit(tree, ())


def typed_carrier_eq(a, b):
    return json.dumps(a, sort_keys=True, ensure_ascii=False) == json.dumps(b, sort_keys=True, ensure_ascii=False)


def brief(s, n):
    return s if len(s) <= n else s[:n] + '…'


def shown(pred, gold, n):
    return 'pred=%r ｜ gold=%r' % (brief(pred, n), brief(gold, n))


def tail_parts(text, n):
    marker = text.find(', ', n)
    if marker < n:
        return None
    left, tail = text[:marker + 2], text[marker + 2:].split(', ')
    if len(tail) < 2 or any(not re.fullmatch(r'[0-9]+', v) for v in tail) or len(set(tail)) != len(tail):
        return None
    if any(not re.fullmatch(r'[0-9]+', v) for v in text.split(', ')):
        return None
    return left, tail


def sorted_items(s):
    return sorted(x.strip() for x in re.split('[,;]', s) if x.strip())


def same_list_lens(before, after, gold, numeric):
    before, after, gold = (s.strip().lower() for s in (before, after, gold))
    return (not any(numeric.match(s) for s in (before, after, gold)) and
            all(',' in s or ';' in s for s in (before, after)) and
            sorted_items(before) == sorted_items(after))


def variant_tail(raw, slots, k, n, gold, numeric, bird_lit):
    before = slots[k]
    parts = tail_parts(before, n)
    check(parts is not None, 'safe tail shape')
    prefix, suffix = parts
    after = prefix + ', '.join((suffix[1], suffix[0], *suffix[2:]))
    b0, b1 = (json.dumps(v, ensure_ascii=False).encode('utf-8') for v in (before, after))
    check(raw.count(b0) == 1 and len(b0) == len(b1), 'literal-only framing change')
    changed = raw.replace(b0, b1, 1)
    _, m = read_rows(changed, 'dab', set(slots), bird_lit)
    markers = (m[k] == after and all(m[z] == slots[z] for z in slots if z != k),
               before != after, changed != raw and len(changed) == len(raw),
               shown(before, gold, n) == shown(after, gold, n), same_list_lens(before, after, gold, numeric))
    check(all(markers), 'static counterexample witness')
    bad_replacement = prefix + ', '.join((str(max(map(int, before.split(', '))) + 1), *suffix[1:]))
    dup = prefix + ', '.join((suffix[1], *suffix[1:]))
    # Taking away the invariance premise does not assign a new outcome.
    check(brief(before, n) == brief(bad_replacement, n) and
          not same_list_lens(before, bad_replacement, gold, numeric) and tail_parts(dup, n) is None,
          'tail near misses')
    check(brief(before, n) != brief('x' + before[1:], n), 'prefix near miss')
    return {'characters': len(before), 'bytes': len(before.encode('utf-8')), 'boundary': len(prefix) - 2,
            'all_elements': len(before.split(', ')), 'tail_elements': len(suffix),
            'counterexample_static_invariants': all(markers), 'same_preview_alone_rejected': True,
            'near_controls': 3}


def case_pair(slots):
    (p, l, lr), (q, r, rr) = (slots[x] for x in PRODUCTS)
    check(set(l) == set(r), 'paired formal keys')
    cells = {f'{a}{b}{c}': 0 for a in range(2) for b in range(2) for c in range(2)}
    for k in l:
        a, b, c = l[k] == r[k], lr[k]['note'] == rr[k]['note'], lr[k]['pass'] == rr[k]['pass']
        cells[f'{int(a)}{int(b)}{int(c)}'] += 1
    return {'paired': len(l), 'same_file_bytes': p == q, 'same_full_map': l == r,
            'same_id_sequence': list(l) == list(r), 'same_body': sum(v for k, v in cells.items() if k[0] == '1'),
            'same_note': sum(v for k, v in cells.items() if k[1] == '1'),
            'same_bit': sum(v for k, v in cells.items() if k[2] == '1'),
            'same_note_different_body': cells['011'] + cells['010'], 'body_note_bit_matrix': cells}


def project(root, pin_path):
    objects, src = fixed_objects(root, pin_path)
    n, numeric, bird_ids, bird_lit = static_anchors(src)
    truth = decode(src['dab_truth'])['gold']
    ledger = decode(src['ledger'])['events']
    out = {'scope': {'paths': len(objects), 'objects': len({r['oid'] for r in objects.values()}),
                     'slots': 4, 'historical_checker_calls': 0, 'historical_sql_calls': 0},
           'runner': {'archive_after_judge': True, 'same_result_for_meta_and_checker_stdout': True,
                      'archive_copies_live_workspace': True, 'actual_snapshot_identity': 'unknown'},
           'slots': {}, 'cross_arm': {}, 'controls': {}}
    for kind, case in CASES.items():
        expect = set(truth) if kind == 'dab' else bird_ids
        arms = {}
        for p in PRODUCTS:
            prefix = f'{kind}.{p}.'
            a = src[prefix + 'artifact']
            judge, receipt, meta = (decode(src[prefix + r]) for r in ('judge', 'receipt', 'meta'))
            evs = [v for v in ledger if v['category'] == 'product_run' and v['product'] == p and v['case_id'] == case]
            check(len(evs) == 1, 'formal event uniqueness')
            ev = evs[0]
            runid = f'r1030-{p}-{case}'
            stem = f'{FORMAL}/runs/{p}__{case}/'
            check(meta['run_id'] == receipt['run_id'] == ev['identity']['value']['run_id'] == runid and
                  meta['case'] == receipt['case'] == judge['case'] == case and meta['product'] == receipt['product'] == p,
                  'same formal slot')
            check(judge['run_dir'] == meta['workspace'] and PurePosixPath(meta['workspace']).parts[-2:] == (p, case),
                  'declared workspace relationship')
            ws = PurePosixPath(meta['workspace'])
            score = receipt['score']; checker = score['checker_sha256']
            check(type(checker) is str and bool(re.fullmatch(r'[a-f0-9]{64}', checker)) and
                  ev['facts']['checker_sha256']['value'] == checker, 'typed checker digest')
            check(typed_carrier_eq(score, ev['score']['value']), 'formal score receipt relationship')
            carrier_equal = [typed_carrier_eq(judge, x) for x in (meta['judge'], receipt['raw_checker_output'])]
            chosen = src[f'{kind}_checker']
            check(all(carrier_equal) and checker == sha(chosen), 'historical version and three carriers')
            declared = {s['path']: s['sha256'] for s in ev['sources']}
            check(len(declared) == len(ev['sources']), 'source path uniqueness')
            known_claims = {r: ('absent' if stem + rel not in declared else
                                'equal' if declared[stem + rel] == sha(src[prefix + r]) else 'different')
                            for r, rel in ROLES.items()}
            entries, m = read_rows(a, kind, expect, bird_lit)
            if kind == 'dab':
                check(PurePosixPath(judge['artifact']) == ws / 'answers.jsonl' and
                      ev['facts']['truth_sha256']['value'] == sha(src['dab_truth']), 'DAB artifact or truth declaration')
            j = notes(judge, expect)
            if kind == 'bird':
                fs = [r for r in judge['checks'] if r['id'] == 'answers_file']
                check(len(fs) == 1 and fs[0]['pass'] is True and PurePosixPath(fs[0]['note']) == ws / 'answers.jsonl',
                      'Bird answer path declaration')
            r = {'row_count': len(m), 'artifact_bytes': len(a), 'equal_value_carriers': {'meta': carrier_equal[0], 'receipt': carrier_equal[1]},
                 'historical_score': {'right': sum(x['pass'] for x in j.values()), 'reward': judge['reward']},
                 'same_formal_slot': True, 'same_declared_path': True, 'registered_source_digest': known_claims,
                 'checker_matches_fixed_version': True, 'checker_matches_later_Bird': sha(src['bird_later_checker']) == checker if kind == 'bird' else None,
                 'candidate_content_digest_claims': fingerprint_claims([judge, receipt, meta, ev], sha(a), 'answers.jsonl'),
                 'candidate_bytes_at_judging': 'unknown'}
            other = framing(reversed(entries))
            other_entries, other_map = read_rows(other, kind, expect, bird_lit)
            r['outer_reframe'] = {'changed_bytes': other != a, 'changed_row_order': [k for k, _ in entries] != [k for k, _ in other_entries],
                                  'same_decoded_mapping': m == other_map, 'crlf_framed': other.count(b'\r\n') == len(m)}
            check(all(r['outer_reframe'].values()), 'static outer reframe control')
            if kind == 'dab':
                official = notes(judge['official_compat'], expect)
                strict = notes(judge['strict_contract'], expect)
                r['both_track_exact_preview_checks'] = sum(shown(m[k], truth[k], n) == obs[k]['note'] for obs in (official, strict) for k in m)
                r['full_decoded_literal_shown'] = sum(len(s) <= n and shown(s, truth[k], n) == j[k]['note'] for k, s in m.items())
                tails = {k: variant_tail(a, m, k, n, truth[k], numeric, bird_lit) for k, v in m.items() if len(v) > n}
                check(set(tails) == {'1464', '1753'} and r['both_track_exact_preview_checks'] == 2 * len(m), 'fixed preview observations')
                r['tails'] = tails
                r['independent_tail_lower_bound_factorials'] = [t['tail_elements'] for t in tails.values()]
                r['independent_tail_lower_bound_decimal_digits'] = len(str(math.prod(math.factorial(t['tail_elements']) for t in tails.values())))
            else:
                r['exception_style_notes'] = sum(x['note'].startswith('pred SQL 执行失败: ') for x in j.values())
                r['complete_SQL_showing_notes'] = sum(x['note'] in (m[k], repr(m[k])) for k, x in j.items())
                r['score_time_SQL_text'] = 'unknown'
            arms[p] = (a, m, j)
            out['slots'][f'{kind}.{p}'] = r
        out['cross_arm'][kind] = case_pair(arms)
    # Independent-key failure versus robust physical representational difference.
    for kind, field, ids in [('dab', 'task_id', set(truth)), ('bird', 'question_id', bird_ids)]:
        e, _ = read_rows(src[f'{kind}.codex.artifact'], kind, ids, bird_lit)
        for name, rows in [('duplicate_key_row', e + e[:1]), ('replaced_key_row', [(e[0][0], {**e[0][1], field: '999999'})] + e[1:])]:
            try:
                read_rows(framing(rows), kind, ids, bird_lit)
            except ValueError:
                out['controls'][f'{kind}.{name}'] = 'rejected'
            else:
                raise ValueError('bad census admitted')
    out['controls']['preview_code_points_not_UTF8_bytes'] = (len(brief('汉' * 90 + 'a', n)[:-1]) == 90 and
                                                              len(brief('汉' * 90 + 'a', n)[:-1].encode('utf-8')) == 270 and
                                                              brief('汉' * 90 + 'a', n) == brief('汉' * 90 + 'b', n))
    out['controls']['empty_safe_tail_rejected'] = tail_parts('1, 3', n) is None
    out['controls']['three_copies_do_not_add_candidate_digest'] = fingerprint_claims(
        [{'judge': {'artifact': 'answers.jsonl'}}, {'judge': {'artifact': 'answers.jsonl'}}, 'a' * 64], 'b' * 64, 'answers.jsonl') == 0
    out['controls']['candidate_digest_path_distinguished'] = fingerprint_claims(
        [{'path': 'answers.jsonl', 'sha256': 'a' * 64}, {'checker_sha256': 'c' * 64}], 'b' * 64, 'answers.jsonl') == 1
    out['controls']['mutated_checker_bytes_rejected'] = all(sha(src[f'{k}_checker'] + b'\n') != sha(src[f'{k}_checker']) for k in CASES)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, default=Path.cwd())
    parser.add_argument('--pins', type=Path, default=Path(__file__).with_name('pins.json'))
    args = parser.parse_args()
    try:
        out = project(args.repo, args.pins)
    except (KeyError, TypeError, ValueError, OSError, subprocess.SubprocessError) as e:
        # Report the invariant name only; never print an archived value or exception path.
        clean = e.args[0] if type(e) is ValueError and len(e.args) == 1 else type(e).__name__
        print(f'projection refused: {clean}', file=sys.stderr)
        return 2
    print(json.dumps(out, sort_keys=True, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
