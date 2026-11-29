#!/usr/bin/env python3
"""Recount the q62 observation. Source SQL is classified, never executed."""
import argparse
from collections import Counter
from contextlib import closing
from decimal import Decimal
from fractions import Fraction
import hashlib
import json
import math
from pathlib import Path
import re
import sqlite3
import subprocess
import tempfile

PIN = 'db5746b48922824f8928dcd3a649f1182c3fedcac438696c1de41754570817f4'
SLOTS = ('a_c', 'a_d', 'archive_c2', 'archive_d3', 'w_formal')
RECEIPTS = {'a_c', 'a_d', 'w_formal'}
MODES = ('times100', 'times100_real', 'cast_real', 'both_int')
THRESHOLD = Fraction(9, 50)


def need(condition, error):
    if not condition:
        raise ValueError(error)


def no_dupes(pairs):
    out = {}
    for key, value in pairs:
        need(key not in out, 'duplicate JSON key')
        out[key] = value
    return out


def load_json(buf):
    return json.loads(buf.decode('utf-8'), object_pairs_hook=no_dupes)


def sha(buf):
    return hashlib.sha256(buf).hexdigest()


def git(root, *args):
    return subprocess.check_output(['git', '--no-replace-objects', '-C', str(root), *args], timeout=10)


def read_inputs(root, pin_path):
    raw = pin_path.read_bytes()
    need(sha(raw) == PIN, 'incorrect manifest')
    cfg = load_json(raw)
    keys = {'db', 'schema', 'question', 'truth', 'prior', 'w_summary', 'w_r1', 'w_r2', 'w_r3'}
    keys |= {s + k for s in SLOTS for k in ('_answer', '_judge')}
    keys |= {s + '_receipt' for s in RECEIPTS}
    need(set(cfg['items']) == keys and len({f['path'] for f in cfg['items'].values()}) == 22, 'manifest roles')
    output = {}
    for k, v in cfg['items'].items():
        tree = git(root, 'ls-tree', '--full-tree', '-z', cfg['commit'], '--', v['path'])
        expected = ('100644 blob ' + v['oid'] + '\t' + v['path'] + '\0').encode()
        need(tree == expected, 'incorrect historical entry for ' + k)
        blob = git(root, 'cat-file', 'blob', v['oid'])
        need(len(blob) == v['bytes'] and sha(blob) == v['sha256'], 'incorrect bytes for ' + k)
        output[k] = blob
    truth = load_json(output['truth'])
    for k, path in [('db', truth['db']), ('schema', 'inputs/schema.sql'), ('question', 'inputs/questions.json')]:
        need(truth['input_bytes'][path] == len(output[k]) and truth['input_sha256'][path] == sha(output[k]), 'truth input pin mismatch: ' + k)
    questions = [q for q in load_json(output['question']) if q['question_id'] == 62]
    need(len(questions) == 1 and '低于 0.18%' in questions[0]['question_zh'] and
         '* 100 /' in questions[0]['evidence_zh'], 'q62 specification')
    need(re.search(r'q62 比例阈值 0\.18→0\.17', output['prior'].decode()) is not None, 'prior mutation not found')
    need(all(re.search(r'`'+re.escape(col)+r'`\s+REAL\b', output['schema'].decode()) for col in
             ('Free Meal Count (K-12)', 'Enrollment (K-12)')), 'schema type mismatch')
    return cfg, output, truth


TABLE_SQL = '''WITH base AS (
 SELECT s.CDSCode AS school_key, s.School IS NOT NULL AS named,
        f.`Free Meal Count (K-12)` AS a, f.`Enrollment (K-12)` AS b
 FROM main.schools AS s JOIN main.frpm AS f ON s.CDSCode = f.CDSCode
 WHERE s.County = 'Los Angeles' AND s.Charter = 0
)
SELECT school_key, named, a, b, typeof(a), typeof(b), a*100/b, a*100.0/b,
       CAST(a AS REAL)*100/b, CAST(a AS INTEGER)*100/CAST(b AS INTEGER) FROM base LIMIT 10001'''


def bounded_read(blob):
    with tempfile.TemporaryDirectory(prefix='q62-isolated-') as scratch:
        p = Path(scratch) / 'fixed.sqlite'
        with p.open('xb') as f:
            f.write(blob)
        need(sha(p.read_bytes()) == sha(blob), 'copy bytes')
        with closing(sqlite3.connect(p.as_uri() + '?mode=ro&immutable=1', uri=True, timeout=1)) as db:
            db.execute('PRAGMA query_only=ON')
            db.execute('PRAGMA trusted_schema=OFF')
            budget = [0]
            def limit():
                budget[0] += 1
                return budget[0] > 20000
            db.set_progress_handler(limit, 1000)
            meta = {r[1]: r[2] for r in db.execute('PRAGMA table_info(frpm)')}
            need(all(meta.get(col) == 'REAL' for col in ('Free Meal Count (K-12)', 'Enrollment (K-12)')), 'database column mismatch')
            rows = db.execute(TABLE_SQL).fetchall()
    need(0 < len(rows) <= 10000, 'snapshot cardinality')
    return rows


def as_fraction(x, binary):
    if type(x) is float:
        return Fraction.from_float(x) if binary else Fraction(str(x))
    need(type(x) is int, 'unsupported source numeric value')
    return Fraction(x)


def rr(rows):
    type_pairs, anomalies = Counter(), Counter()
    joined_keys = set()
    base = set()
    num_delta = Counter()
    enumerated = {m: [] for m in MODES + ('strict_017', 'inclusive_018', 'mixed_units_18', 'decimal_exact', 'binary_exact')}
    for i, (key, named, a, b, ta, tb, *nums) in enumerate(rows):
        need(type(key) is str and named in (0, 1) and len(nums) == 4, 'row shape')
        joined_keys.add(key)
        type_pairs[ta + '/' + tb] += 1
        anomalies['missing_school_name'] += not named
        anomalies['null_numerator'] += a is None
        anomalies['null_denominator'] += b is None
        anomalies['zero_denominator'] += b == 0
        sources_numeric = all(type(x) in (int, float) and math.isfinite(x) for x in (a, b))
        anomalies['nonnull_nonnumeric_or_infinite'] += a is not None and b is not None and not sources_numeric
        anomalies['negative_input'] += sources_numeric and (a < 0 or b < 0)
        anomalies['numerator_above_denominator'] += sources_numeric and b > 0 and a > b
        anomalies['fractional_input'] += sources_numeric and (a % 1 != 0 or b % 1 != 0)
        gold = nums[2]
        if gold is not None and gold < 0.18:
            base.add(i)
        for m, v in zip(MODES, nums):
            num_delta[m] += v != gold
            if v is not None and v < 0.18:
                enumerated[m].append(i)
        if gold is not None:
            if gold < 0.17:
                enumerated['strict_017'].append(i)
            if gold <= 0.18:
                enumerated['inclusive_018'].append(i)
            if gold < 18:
                enumerated['mixed_units_18'].append(i)
        if sources_numeric and b != 0:
            d, x = [as_fraction(a, mode) * 100 / as_fraction(b, mode) for mode in (False, True)]
            anomalies['exact_decimal_vs_binary_values_differ'] += d != x
            anomalies['exactly_018_decimal'] += d == THRESHOLD
            anomalies['exactly_018_binary'] += x == THRESHOLD
            anomalies['gold_returns_null_on_finite_nonzero'] += gold is None
            if d < THRESHOLD:
                enumerated['decimal_exact'].append(i)
            if x < THRESHOLD:
                enumerated['binary_exact'].append(i)
    policy = {}
    for m, indices in enumerated.items():
        ids = set(indices)
        policy[m] = dict(rows=len(ids), named=sum(rows[i][1] for i in ids),
                         unique_keys=len({rows[i][0] for i in ids}),
                         removed=len(base-ids), added=len(ids-base))
    return dict(join_rows=len(rows), join_distinct_schools=len(joined_keys), types=dict(type_pairs),
                anomalies=dict(anomalies), numeric_differ_from_cast_real=dict(num_delta), policies=policy)


IDENT = r'[a-z][a-z0-9_]*'
PREFIX = re.compile(rf'select count\((?P<count>\*|{IDENT}\.school)\)(?: as count)? from '
                    rf'(?P<t1>frpm|schools) (?:as )?(?P<a1>{IDENT}) (?:inner )?join '
                    rf'(?P<t2>frpm|schools) (?:as )?(?P<a2>{IDENT}) on ')


def classify(text):
    if not isinstance(text, str):
        return None
    sql = re.sub(r'\s+', ' ', text.strip().removesuffix(';').strip()).lower()
    head = PREFIX.match(sql)
    if head is None:
        return None
    g = head.groupdict()
    aliases = {g['t1']: g['a1'], g['t2']: g['a2']}
    if set(aliases) != {'schools', 'frpm'} or g['a1'] == g['a2']:
        return None
    f, s = aliases['frpm'], aliases['schools']
    key = r'\s*=\s*'
    tail = sql[head.end():]
    tail = re.sub(r'\s*([*/])\s*', r'\1', tail)
    cols = rf'{f}\.cdscode{key}{s}\.cdscode|{s}\.cdscode{key}{f}\.cdscode'
    where = rf"(?:{cols}) where {s}\.county{key}'los angeles' and {s}\.charter{key}0 and "
    if g['count'] not in ('*', s + '.school'):
        return None
    num = f'{f}.`free meal count (k-12)`'
    den = f'{f}.`enrollment (k-12)`'
    for m, n in [('times100', num+'*100'), ('times100_real', num+'*100.0'),
                 ('cast_real', 'cast('+num+' as real)*100')]:
        if re.fullmatch(where + re.escape(n+'/'+den) + r'\s*<\s*0\.18', tail):
            return dict(formula=m, count='all_rows' if g['count']=='*' else 'named_rows')
    return None


def find_check(obj, check_id):
    matches = [x for x in obj['checks'] if x['id'] == check_id]
    need(len(matches) == 1 and type(matches[0]['pass']) is bool, 'non-unique judgement bit')
    return matches[0]['pass']


def archive(inputs, truth):
    gold = classify(truth['answers']['62']['sql'])
    need(gold == {'formula':'cast_real','count':'named_rows'}, 'historic reference profile unknown')
    out = {}
    for s in SLOTS:
        gathered = [load_json(x) for x in inputs[s+'_answer'].splitlines() if x.strip()]
        q = [x for x in gathered if type(x.get('question_id')) is int and x['question_id'] == 62]
        need(len(q) == 1 and type(q[0]['sql']) is str, 'one q62 per artifact: '+s)
        shape = classify(q[0]['sql'])
        judge = load_json(inputs[s+'_judge'])
        bit = find_check(judge, 'q62')
        compare = find_check(judge, 'input_integrity')
        receipt = None
        score_rounding = None
        raw_accord = None
        if s in RECEIPTS:
            r = load_json(inputs[s+'_receipt'])
            score = r['score']
            reported, weighted = (Decimal(str(x)) for x in (score['reported'],judge['weighted']))
            need(score['earned'] == judge['correct'] and score['possible']==judge['n_questions'] and
                 reported.quantize(Decimal('0.01'))==weighted and score['reward']==judge['reward'], 'score mismatch: '+s)
            receipt = True
            score_rounding = reported != weighted
            if isinstance(r.get('raw_checker_output'), dict):
                raw_accord = find_check(r['raw_checker_output'], 'q62') == bit
                need(raw_accord, 'separate receipt bit mismatch')
        out[s] = dict(answer_sha256=sha(q[0]['sql'].encode()), structure=shape, q62_pass=bit, integrity_bit=compare,
                      formal_score_matches=receipt, score_display_differs_in_precision=score_rounding,
                      raw_embedded_bit_matches=raw_accord, actual_loaded_bytes_verified=False)
    summary = load_json(inputs['w_summary'])
    case = summary['cases']['bird-ca-schools-15']
    repeats = []
    for i in (1,2,3):
        obj = load_json(inputs['w_r'+str(i)])
        grade = obj['grade']
        lab = 'bird-ca-schools-15 r'+str(i)
        seen = [row for row in case['slots'] if row['slot']==lab and row['rep']==i]
        need(len(seen)==1 and obj['batch']['id']==summary['batch'], 'bad repeat coordinate')
        entry = seen[0]
        need(all(entry[field]==grade[field] for field in ('reward','weighted','checker_sha256')) and
             entry['execution_sha256']==obj['grading_execution_receipt_sha256'], 'repeat public joins differ')
        repeats.append(dict(rep=i, q62_pass=case['per_id']['q62'][lab], weighted=grade['weighted'],
                            reward=grade['reward'], coordinate_grade_receipt_match=True, candidate_bound=False))
    return dict(gold=gold, archived=out, repeat_reports=repeats,
                same_w_checker=len({x['checker_sha256'] for x in case['slots']})==1)


def near_cases():
    with closing(sqlite3.connect(':memory:')) as db:
        rows = db.execute('''WITH t(case_no,a,b,named) AS (VALUES (1,1,200,1),(2,9,5000,1),(3,1.0,1000.0,0),(4,0,50,1))
          SELECT case_no,named,a*100/b,a*100.0/b,CAST(a AS REAL)*100/b,
                  (a*100/b)<0.18,(a*100.0/b)<0.18,(CAST(a AS REAL)*100/b)<0.18,
                  (CAST(a AS REAL)*100/b)<=0.18 FROM t''').fetchall()
    need([r[0] for r in rows]==[1,2,3,4], 'near control failed')
    _,_,ia,ib,ic,i1,i2,i3,_ = rows[0]
    _,_,_,_,_,_,_,edge_strict,edge_equal = rows[1]
    _,named,_,_,_,_,_,qualifies,_ = rows[2]
    roster_a = {3}
    roster_b = {4}
    need((ia,ib,ic,i1,i2,i3)==(0,0.5,0.5,1,0,0), 'integer control failed')
    need((edge_strict,edge_equal,named,qualifies)==(0,1,0,1), 'threshold or null control failed')
    need(len(roster_a)==len(roster_b) and roster_a != roster_b, 'scalar negative failed')
    return dict(integer_1_200=dict(sql_values=[ia,ib,ic], qualifying=[bool(i1),bool(i2),bool(i3)]),
                exact_018=dict(strict=bool(edge_strict),inclusive=bool(edge_equal)),
                null_name=dict(all_rows=int(qualifies),named_rows=int(qualifies and named)),
                equal_scalar_different_rosters={'sizes':[len(roster_a),len(roster_b)],'intersection':len(roster_a & roster_b)})


def run(root, pins):
    cfg, inputs, truth = read_inputs(root, pins)
    return dict(schema='q62-types-v1', historical_paths=len(cfg['items']),
                distinct_blobs=len({v['oid'] for v in cfg['items'].values()}),
                actual=rr(bounded_read(inputs['db'])), provenance=archive(inputs,truth), synthetic=near_cases())


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('repository', type=Path)
    ap.add_argument('--pins', type=Path, default=Path(__file__).resolve().with_name('inputs.json'))
    args = ap.parse_args()
    print(json.dumps(run(args.repository.resolve(),args.pins), sort_keys=True, indent=2, allow_nan=False))
