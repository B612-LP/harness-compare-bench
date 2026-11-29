#!/usr/bin/env python3
"""Offline fixed Bird rosters: output equality vs entity membership, not a regrade."""
import argparse
import ast
from collections import Counter, defaultdict
from datetime import date
from fractions import Fraction
import hashlib
import itertools
import json
import math
import os
from pathlib import Path
import sqlite3
import subprocess
import tempfile

COMMIT = '2297074a0db904e71bb03bb0fa645ebd6b332cd9'
CASE = '2-用例/bird-ca-schools-15/'
DB_REL = 'inputs/db/california_schools.sqlite'
PINS = {
    'db': (CASE + DB_REL, 'b1438fae84bedc811711df12327b0af36f5027d4', 11116544),
    'truth': (CASE + 'truth.json', 'f358f4d6a75ea5cea635dc9ac64138fcfaff6c29', 6635),
    'checker_shape': (CASE + 'checker.py', 'b983bc1cdf8c8d32066f51103e70ddf003b41eb1', 34165),
    'questions': (CASE + 'inputs/questions.json', '2884b872297b553739c36a9c3e4c96a6051cb2c7', 15842),
    'published_q25': ('5-评测报告/聚合分母与空值-2026-11-15/README.md', '9b55ef9282cfe65447222288e17cefd4aac96bfe', 4601),
    'published_q27': ('5-评测报告/复算/2026-10-24/bird-semantic-review/README.md', 'd69dc160b999856b7886a971b07f41460ebd6aab', 10922),
    'published_q28': ('5-评测报告/Bird-q28外层过滤-2026-11-25/README.md', '0cbafe424799897c7044a066336ca807856a71be', 5736),
}


def need(ok, reason):
    if not ok:
        raise ValueError(reason)


def github_bytes(root, path, oid, size):
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_ALLOW_PROTOCOL='', GIT_NO_LAZY_FETCH='1', GIT_TERMINAL_PROMPT='0',
               GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull)
    git = ['git', '--no-replace-objects', '-c', 'protocol.allow=never', '-C', str(root)]
    a = subprocess.check_output([*git, 'rev-parse', '--verify', f'{COMMIT}:{path}'], env=env)
    need(a.strip() == oid.encode(), 'pinned Git path mismatch')
    raw = subprocess.check_output([*git, 'cat-file', 'blob', oid], env=env)
    need(len(raw) == size and hashlib.sha1(f'blob {size}\0'.encode()+raw).hexdigest() == oid,
         'pinned Git bytes mismatch')
    return raw


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def admissible(value):
    return value is None or type(value) in (int, str) or type(value) is float and math.isfinite(value)


def raw_signature(row):
    need(all(admissible(c) for c in row), 'unsupported raw cell type')
    return tuple((type(c).__name__, c) for c in row)


def normalized(row):
    need(all(admissible(c) for c in row), 'unsupported normalization cell type')
    return tuple('<NULL>' if c is None else c.strip() if type(c) is str else
                 round(c, 6) if type(c) is float else c for c in row)


def factors_decimal(n):
    # Exact digit count without converting an arbitrarily large integer to str.
    approx = ((n.bit_length() - 1) * 30103) // 100000
    while n < 10**approx:
        approx -= 1
    while n >= 10**(approx+1):
        approx += 1
    return approx+1


def outcome(roster, target, project):
    need(bool(roster) and len(roster) == len({k for k, _ in roster}), 'duplicate or empty candidate roster')
    lookup = dict(roster)
    need(set(target) <= set(lookup), 'reference key outside candidate roster')
    groups = defaultdict(lambda: ([], []))
    for k, row in roster:
        groups[project(row)][int(k not in target)].append(k)
    shapes = Counter()
    support = 1
    alt = set()
    max_replace, forced, mixed, duplicated = 0, 0, 0, 0
    overlap_with_repeat = 0
    for inside, outside in groups.values():
        k, other = len(inside), len(outside)
        replaced = min(k, other)
        if k > 0 and other > 0:
            shapes[(k+other, k)] += 1
            support *= math.comb(k+other, k)
            mixed += 1
            overlap_with_repeat += int(k > 1)
        elif k > 0:
            forced += k
        duplicated += int(k > 1)
        max_replace += replaced
        alt.update(inside[replaced:])
        alt.update(outside[:replaced])
    count = lambda ids: Counter(project(lookup[k]) for k in ids)
    need(count(alt) == count(target) and len(alt-target) == max_replace and len(target-alt) == max_replace,
         'constructed extremal witness failed exact multiset match')
    n_digits = factors_decimal(support)
    witness = {'different_entities': max_replace, 'matches_exact_multiset': True}
    return {'roster_keys': len(lookup), 'target_rows': len(target), 'target_signatures': len(count(target)),
            'target_internal_duplicate_groups': duplicated, 'mixed_signature_groups': mixed,
            'mixed_and_internally_duplicated': overlap_with_repeat,
            'forced_selected_keys': forced, 'replaceable_selected_keys': len(target)-forced,
            'maximum_replacements': max_replace, 'unique_membership': support == 1,
            'support_decimal_digits': n_digits, 'support_if_at_most_64_digits': str(support) if n_digits <= 64 else None,
            'factor_histogram_n_k_groups': [[n, k, c] for (n, k), c in sorted(shapes.items())],
            'anonymous_extreme_witness': witness}


def views(rows, target):
    return {'raw_typed': outcome(rows, target, raw_signature),
            'checker_observed_normalization': outcome(rows, target, normalized)}


def q25(conn):
    source = conn.execute('''SELECT f.CDSCode, ss.sname, f.`Charter Funding Type`, ss.AvgScrMath,
                             f.`District Name` LIKE ?
                         FROM frpm AS f JOIN satscores AS ss ON f.CDSCode=ss.cds''', ('Riverside%',)).fetchall()
    rows = [(k, (name, fund)) for k, name, fund, _, _ in source]
    narrow = [(k, (name, fund)) for k, name, fund, _, in_narrow in source if in_narrow == 1]
    aggregation = defaultdict(list)
    for key, name, fund, score, in_district in source:
        if in_district != 1:
            continue
        need(score is None or type(score) is int, 'q25 noninteger math score in fixed narrow roster')
        aggregation[raw_signature((name, fund))].append((key, score))
    passing = []
    for group in aggregation.values():
        got = [val for _, val in group if val is not None]
        if got and sum(got) > 400*len(group):
            passing.append(group)
    need(len(narrow) == 12 and len(passing) == 6, 'q25 drift vs existing published result')
    target = {min(key for key, _ in group) for group in passing}
    multi = sum(len(group)>1 for group in passing)
    return {'confirmed_qualifying_raw_group_count': len(passing), 'qualifying_groups_with_many_keys': multi,
            'reference_member_kind': 'synthetic_one_key_per_group' if multi else 'all_qualifying_groups_singleton',
            'rosters': {'district_prefix': views(narrow, target), 'all_sat_frpm_join': views(rows, target)}}


def q27(conn):
    query = '''SELECT s.CDSCode, s.School, ss.AvgScrWrite, s.Phone, s.OpenDate, s.ClosedDate
                FROM schools AS s LEFT JOIN satscores AS ss ON ss.cds=s.CDSCode'''
    rows = []
    target = set()
    for k, school, score, phone, opened, closed in conn.execute(query):
        row = (k, (school, score, phone))
        rows.append(row)
        try:
            oy, cy = (date.fromisoformat(value).year if value is not None else None for value in (opened, closed))
        except (TypeError, ValueError):
            raise ValueError('q27 noncanonical date in pinned candidate roster') from None
        if (oy is not None and oy>1991) or (cy is not None and cy<2000):
            target.add(k)
    r = [(k,sig) for k,sig in rows if k in target]
    narrow, whole = views(r, target), views(rows, target)
    raw = narrow['raw_typed']
    need((len(rows), len(r), raw['target_signatures'], raw['target_internal_duplicate_groups']) ==
         (17686,8574,8217,238), 'q27 drift vs existing published result')
    return {'rosters': {'fixed_date_predicate': narrow, 'all_schools_raw_left_sat': whole}}


def q28(conn):
    query = '''SELECT s.CDSCode,s.School,s.DOC,s.FundingType,
                      f.`Enrollment (K-12)`, f.`Enrollment (Ages 5-17)`
                 FROM schools AS s JOIN frpm AS f ON s.CDSCode=f.CDSCode'''
    info = []
    for k, school, doc, fund, a, b in conn.execute(query):
        need(all(x is None or type(x) is int or
                 type(x) is float and math.isfinite(x) and x.is_integer() for x in (a,b)),
             'q28 noninteger enrollment outside precomputed exact domain')
        delta = None if a is None or b is None else int(a)-int(b)
        info.append((k,(school,doc),fund=='Locally funded',delta))
    values = [d for _,_,loc,d in info if loc and d is not None]
    mean = Fraction(sum(values),len(values))
    all_joined = [(k,sig) for k,sig,_,_ in info]
    above = [(k,sig) for k,sig,_,d in info if d is not None and d>mean]
    local = [(k,sig) for k,sig,loc,_ in info if loc]
    target = {k for k,_,loc,d in info if loc and d is not None and d>mean}
    need((len(all_joined),len(above),len(local),len(target),len(values),len({raw_signature(sig) for _,sig in above})) ==
         (9986,2541,359,57,354,2436), 'q28 drift vs existing published result')
    return {'local_average_of_non_null_deltas': str(mean),
            'rosters': {'confirmed_local_funding': views(local,target),
                        'above_same_local_threshold_no_outer_funding_filter': views(above,target),
                        'all_school_frpm_join': views(all_joined,target)}}


def allowed(action, first, second, db, trigger):
    if action == sqlite3.SQLITE_SELECT and trigger is None:
        return sqlite3.SQLITE_OK
    cols = {'schools': {'CDSCode','School','Phone','OpenDate','ClosedDate','DOC','FundingType'},
            'satscores': {'cds','sname','AvgScrMath','AvgScrWrite'},
            'frpm': {'CDSCode','Charter Funding Type','District Name','Enrollment (K-12)','Enrollment (Ages 5-17)'}}
    if action == sqlite3.SQLITE_READ and db == 'main' and trigger is None and second in cols.get(first, set()):
        return sqlite3.SQLITE_OK
    if action == sqlite3.SQLITE_FUNCTION and second == 'like' and trigger is None:
        return sqlite3.SQLITE_OK
    return sqlite3.SQLITE_DENY


def analyses(db):
    with tempfile.TemporaryDirectory(prefix='bird-fixed-ro-') as temp:
        p = Path(temp) / 'input.sqlite'
        with p.open('xb') as h:
            h.write(db)
        p.chmod(0o400)
        need(p.read_bytes() == db, 'private snapshot bytes changed before opening')
        cx = sqlite3.connect(p.as_uri()+'?mode=ro&immutable=1', uri=True)
        try:
            cx.execute('PRAGMA query_only=ON')
            need(cx.execute('PRAGMA query_only').fetchone() == (1,), 'cannot enable query_only')
            cx.set_authorizer(allowed)
            reports = {'q25':q25(cx),'q27':q27(cx),'q28':q28(cx)}
        finally:
            cx.close()
        need(set(f.name for f in p.parent.iterdir()) == {p.name} and p.read_bytes() == db,
             'private snapshot received a sidecar or changed bytes')
    return reports


def control_cases():
    roster = [(0,('A',None)),(1,('A','<NULL>'))]
    z = views(roster,{0})
    need(z['raw_typed']['unique_membership'] and z['checker_observed_normalization']['maximum_replacements']==1,
         'normalization-only collision control')
    all_taken = views([(0,('A',)),(1,('A',))],{0,1})['raw_typed']
    need(all_taken['unique_membership'] and all_taken['target_internal_duplicate_groups']==1,
         'duplicates entirely in target control')
    half_taken = views([(0,('A',)),(1,('A',))],{0})['raw_typed']
    need(half_taken['maximum_replacements']==1 and half_taken['mixed_signature_groups']==1 and
         half_taken['target_internal_duplicate_groups']==0, 'mixed signature is not target duplicates')
    need(Counter([('A',),('A',)])!=Counter([('A',),('B',)]), 'same length different multiset')
    try:
        views([(0,('A',)),(1,('A',))],{0,2})
    except ValueError:
        pass
    else:
        raise ValueError('out-of-roster key should fail')
    total = 0
    for n in range(1,6):
        masks = [frozenset(i for i in range(n) if (m>>i)&1) for m in range(1<<n)]
        for word in itertools.product('abc',repeat=n):
            rows = list(enumerate((x,) for x in word))
            by_signature = defaultdict(list)
            for ids in masks:
                by_signature[tuple(sorted(word[i] for i in ids))].append(ids)
            for ids in masks:
                worlds = by_signature[tuple(sorted(word[i] for i in ids))]
                got = outcome(rows,ids,raw_signature)
                need(int(got['support_if_at_most_64_digits']) == len(worlds) and
                     got['maximum_replacements'] == max(len(ids-other) for other in worlds) and
                     got['forced_selected_keys'] == len(frozenset.intersection(*worlds)),
                     'exhaustive small-roster control failed')
                total += 1
    return {'explicit_near_controls':5,'small_target_roster_pairs':total}


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument('--repo',type=Path,required=True)
    root = a.parse_args().repo.resolve()
    sources = {key:github_bytes(root,*spec) for key,spec in PINS.items()}
    truth = json.loads(sources['truth'])
    need(truth['input_sha256'][DB_REL] == digest(sources['db']) and truth['input_bytes'][DB_REL] == len(sources['db']) and
         truth['input_sha256']['inputs/questions.json'] == digest(sources['questions']),
         'truth inside pinned blob does not bind db/question bytes')
    qs = {v['question_id']:v for v in json.loads(sources['questions'])}
    need(all(len(qs[q]['answer_columns']) == c for q,c in ((25,2),(27,3),(28,2))), 'shape mismatch')
    shape = ast.parse(sources['checker_shape'])
    need({'norm_cell','normalize_rows'} <= {n.name for n in shape.body if isinstance(n,ast.FunctionDef)},
         'pinned checker normalization AST shape')
    report = {'scope': 'current_pinned_database_selects_and_known_rosters_not_historical_grading',
              'base_commit': COMMIT, 'sources': {k:{'path':spec[0],'blob':spec[1],'sha256':digest(sources[k])}
                                               for k,spec in PINS.items()},
              'questions':analyses(sources['db']), 'controls':control_cases()}
    print(json.dumps(report,ensure_ascii=False,indent=2,sort_keys=True))


if __name__ == '__main__':
    main()
