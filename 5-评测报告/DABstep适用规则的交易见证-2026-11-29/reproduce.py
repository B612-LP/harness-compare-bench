#!/usr/bin/env python3
"""Offline conditional support analysis. Never imports historical checkers or runs candidate artifacts."""
import argparse
from collections import Counter, defaultdict
import csv
from datetime import date, timedelta
from decimal import Decimal
from functools import lru_cache
from hashlib import sha256
import io
from itertools import product
import json
from pathlib import Path
import re
import subprocess

HERE = Path(__file__).resolve().parent
CASE = 'dabstep-payments-10'
MERCHANT = 'Belles_cookbook_store'
PIN_SHA = '45ad5888cb166fbd1c9cb080385a954c6026537f29a5662423d293e9b07774f6'
SOURCES = {'payments', 'fees', 'merchant', 'manual', 'questions', 'truth', 'w_assertion_diff'} | {
    f'{arm}_{kind}' for arm in ('codex', 'dsh', 'w_formal') for kind in ('answer', 'ticket')
} | {f'w_r{i}' for i in (1, 2, 3)}
MONTH_VOLUME = ('<100k', '100k-1m', '1m-5m', '>5m')
MONTH_FRAUD = ('<7.2%', '7.2%-7.7%', '7.7%-8.3%', '>8.3%')
DELAYS = ('<3', '3-5', '>5', 'manual', 'immediate')
STATIC = ('capture_delay', 'monthly_volume', 'monthly_fraud_level', 'account_type', 'merchant_category_code')
DYNAMIC = ('card_scheme', 'is_credit', 'aci', 'intracountry')
RULE_FIELDS = set(STATIC + DYNAMIC) | {'ID', 'fixed_amount', 'rate'}
REQUIRED_CSV = set(('psp_reference merchant card_scheme year day_of_year is_credit eur_amount '
                    'issuing_country acquirer_country has_fraudulent_dispute is_refused_by_adyen aci').split())


def need(test, reason):
    if not test:
        raise ValueError(reason)


def strict_pairs(pairs):
    out = dict(pairs)
    need(len(out) == len(pairs), 'duplicate JSON keys')
    return out


def parse(raw):
    def reject(_):
        raise ValueError('non-finite JSON constant')
    return json.loads(raw.decode('utf-8'), object_pairs_hook=strict_pairs,
                      parse_float=Decimal, parse_constant=reject)


def read_sources(repo):
    raw = (HERE / 'pins.json').read_bytes()
    need(sha256(raw).hexdigest() == PIN_SHA, 'manifest mismatch')
    pin = parse(raw)
    need(set(pin) == {'commit', 'sources', 'repeat_dir'} and set(pin['sources']) == SOURCES, 'manifest schema')
    commit = pin['commit']

    def git(*args):
        return subprocess.check_output(['git', '-C', str(repo), *args], timeout=12)

    found = {}
    for key, rec in pin['sources'].items():
        path, oid = rec['path'], rec['oid']
        line = git('ls-tree', '--full-tree', '-z', commit, '--', path).split(b'\0')
        need(len(line) == 2 and line[1] == b'', 'tree path missing')
        meta, sep, name = line[0].partition(b'\t')
        need(sep and name.decode() == path and meta.decode().split() == ['100644', 'blob', oid], 'tree mismatch')
        blob = git('cat-file', 'blob', oid)
        need(len(blob) == rec['size'] and sha256(blob).hexdigest() == rec['sha256'], 'source digest mismatch')
        found[key] = blob
    roster = git('ls-tree', '--full-tree', '-z', '-r', '--name-only', commit, '--', pin['repeat_dir']).decode().split('\0')
    need(sorted(roster[:-1]) == sorted(pin['sources'][f'w_r{i}']['path'] for i in (1, 2, 3)), 'public repeat evidence changed')
    return pin, found


def boole(text):
    need(text in ('False', 'True'), 'invalid CSV boolean')
    return text == 'True'


def uint(text):
    need(re.fullmatch(r'[0-9]+', text) is not None, 'invalid CSV integer')
    return int(text)


def months(raw):
    reader = csv.DictReader(io.StringIO(raw.decode('utf-8'), newline=''), strict=True)
    hdr = reader.fieldnames
    need(hdr is not None and len(set(hdr)) == len(hdr) and REQUIRED_CSV <= set(hdr), 'CSV header mismatch')
    seen = set()
    groups = defaultdict(list)
    for row in reader:
        need(set(row) == set(hdr) and all(type(v) is str for v in row.values()), 'malformed CSV row')
        ref = row['psp_reference']
        need(re.fullmatch('[0-9]+', ref) and ref not in seen, 'CSV row ID collision')
        seen.add(ref)
        if row['merchant'] != MERCHANT:
            continue
        year, ordinal = (uint(row[k]) for k in ('year', 'day_of_year'))
        when = date(year, 1, 1) + timedelta(days=ordinal - 1)
        need(when.year == year, 'bad day of year')
        if year != 2023:
            continue
        amount = row['eur_amount']
        need(re.fullmatch(r'[0-9]+(?:\.[0-9]+)?', amount), 'bad amount format')
        cents = Decimal(amount) * 100
        need(cents == int(cents), 'fractional cent')
        country_a, country_b = (row[k] for k in ('issuing_country', 'acquirer_country'))
        need(all(re.fullmatch('[A-Z]{2}', x) for x in (country_a, country_b)), 'country shape')
        sig = (row['card_scheme'], boole(row['is_credit']), row['aci'], int(country_a == country_b))
        need(sig[0] and sig[2] in tuple('ABCDEFG'), 'transaction signature shape')
        groups[when.month].append((when.day, sig, int(cents), boole(row['has_fraudulent_dispute']),
                                   boole(row['is_refused_by_adyen'])))
    need(set(groups) == set(range(1, 13)), 'target month coverage')
    return len(seen), groups


def typed_rules(blob):
    raw = parse(blob)
    need(type(raw) is list and len(raw) == 1000, 'rule universe')
    out = {}
    for row in raw:
        need(type(row) is dict and set(row) == RULE_FIELDS, 'rule schema')
        k = row['ID']
        need(type(k) is int and 1 <= k <= 1000 and k not in out, 'rule ID scope')
        for fld, typ in (('account_type', str), ('merchant_category_code', int), ('aci', str)):
            cell = row[fld]
            need(cell is None or (type(cell) is list and all(type(v) is typ for v in cell)
                                  and len(set(cell)) == len(cell)), 'rule list domain')
        for fld, domain in (('capture_delay', DELAYS), ('monthly_volume', MONTH_VOLUME), ('monthly_fraud_level', MONTH_FRAUD)):
            cell = row[fld]
            need(cell is None or type(cell) is str and cell in domain, 'rule bucket domain')
        need(type(row['card_scheme']) is str and row['card_scheme'], 'rule scheme domain')
        need(row['is_credit'] is None or type(row['is_credit']) is bool, 'rule credit domain')
        v = row['intracountry']
        need(v is None or type(v) in (int, Decimal) and v in (0, 1), 'rule country domain')
        out[k] = row
    return out


def context(rows, merchant):
    total = sum(row[2] for row in rows)
    fraud = sum(row[2] for row in rows if row[3])
    need(total > 0 and 0 <= fraud <= total, 'monthly amounts')
    delay = merchant['capture_delay']
    capture = delay if delay in ('manual', 'immediate') else DELAYS[sum(uint(delay) >= x for x in (3, 6))]
    thresholds = (10_000_000, 100_000_000, 500_000_000)
    levels = [72 * total, 77 * total, 83 * total]
    need(total not in thresholds and 1000 * fraud not in levels, 'unregistered bucket border')
    volume = MONTH_VOLUME[sum(total > p for p in thresholds)]
    level = MONTH_FRAUD[sum(1000 * fraud > p for p in levels)]
    return (capture, volume, level, merchant['account_type'], merchant['merchant_category_code']), {
        'transactions': len(rows), 'amount_cents': total, 'fraud_cents': fraud,
        'capture': capture, 'volume_bucket': volume, 'fraud_bucket': level,
    }


def classify(rule, profile, fields=STATIC + DYNAMIC):
    """0 excludes, 1 is possible (depends on empty list policy), 2 is certain."""
    outcome = 2
    for col, value in zip(fields, profile):
        restriction = rule[col]
        if restriction is None:
            continue
        if type(restriction) is list:
            if not restriction:
                outcome = 1
            elif value not in restriction:
                return 0
        elif restriction != value:
            return 0
    return outcome


def cartesian(signatures):
    return product(*(sorted({sig[i] for sig in signatures}) for i in range(4)))


def chosen_range(choices):
    """Conditional min/max distinct rule count when every nonempty row chooses one rule."""
    sets = frozenset(c for c in choices if c)
    states = 0

    @lru_cache(maxsize=None)
    def cover(rem):
        nonlocal states
        states += 1
        need(states <= 20000, 'conditional selection search bound exceeded')
        if not rem:
            return 0
        key = min(rem, key=lambda x: (len(x), tuple(sorted(x))))
        return 1 + min(cover(frozenset(x for x in rem if option not in x)) for option in sorted(key))

    minimal_constraints = frozenset(s for s in sets if not any(t < s for t in sets))
    row_slots = [group for group in sorted(sets, key=lambda x: (len(x), tuple(sorted(x))))
                 for _ in range(min(len(group), choices[group]))]
    assigned = {}

    def augment(i, visited):
        for rid in sorted(row_slots[i]):
            if rid in visited:
                continue
            visited.add(rid)
            former = assigned.get(rid)
            if former is None or augment(former, visited):
                assigned[rid] = i
                return True
        return False

    for i in range(len(row_slots)):
        augment(i, set())
    low, high = cover(minimal_constraints), len(assigned)
    need(low <= high <= sum(choices[group] for group in sets), 'one-choice bounds invalid')
    return [low, high]


def support(rules, contexts, stratum_rows, gold_ids):
    high, low, unique, not_refused = Counter(), Counter(), Counter(), Counter()
    hypothetical = set()
    choices = Counter()
    n = 0
    observed = 0
    cartesian_size = 0
    for m, rows in sorted(stratum_rows.items()):
        profiles = Counter(sig for _, sig, _, _, _ in rows)
        allowed_unrefused = Counter(sig for _, sig, _, _, refused in rows if not refused)
        n += len(rows)
        observed += len(profiles)
        for sig, quantity in profiles.items():
            tiered = {rid: classify(rule, contexts[m] + sig) for rid, rule in rules.items()}
            certain = frozenset(rid for rid, t in tiered.items() if t == 2)
            possible = frozenset(rid for rid, t in tiered.items() if t > 0)
            choices[possible] += quantity
            high.update({rid: quantity for rid in possible})
            low.update({rid: quantity for rid in certain})
            if len(possible) == 1:
                unique.update({next(iter(possible)): quantity})
            if allowed_unrefused[sig]:
                not_refused.update({rid: allowed_unrefused[sig] for rid in possible})
        for sig in cartesian(profiles):
            cartesian_size += 1
            hypothetical.update(rid for rid, rule in rules.items() if classify(rule, contexts[m] + sig))
    possible = set(high)
    need(set(low) <= possible <= hypothetical and set(unique) <= possible and set(not_refused) <= possible,
         'set inclusion failure')
    return {
        'selected_rows': n, 'seen_joint_states': observed, 'marginal_product_states': cartesian_size,
        'matched_rows': n - choices[frozenset()],
        'unmatched_rows': choices[frozenset()],
        'overlap_rows': sum(k for v, k in choices.items() if len(v) > 1),
        'union_vs_gold': diff(possible, gold_ids), 'unique_vs_gold': diff(set(unique), gold_ids),
        'marginal_vs_gold': diff(hypothetical, gold_ids), 'unrefused_vs_gold': diff(set(not_refused), gold_ids),
        'empty_reject_vs_gold': diff(set(low), gold_ids),
        'marginal_only_vs_joint': sorted(hypothetical - possible),
        'no_exclusive_witness': sorted(possible - set(unique)),
        'uncertain_if_empty_unresolved': sorted(possible - set(low)),
        'one_choice_distinct_range': chosen_range(choices),
        'witness_counts': {str(rid): {'any': high[rid], 'certain': low[rid], 'exclusive': unique[rid],
                                      'unrefused': not_refused[rid]} for rid in sorted(possible)},
    }


def diff(observed, gold):
    return {'size': len(observed), 'intersection': len(observed & gold), 'gold_only': sorted(gold - observed),
            'alternative_only': sorted(observed - gold), 'equal': observed == gold}


def strict_ids(s):
    need(type(s) is str and re.fullmatch(r'[1-9][0-9]*(?:, *[1-9][0-9]*)*', s) is not None, 'ID list shape')
    values = [int(x.strip()) for x in s.split(',')]
    need(all(1 <= x <= 1000 for x in values) and len(set(values)) == len(values), 'ID list domain')
    return set(values)


def jsonl(blob):
    return [parse(line) for line in blob.splitlines()]


def history(blobs, gold):
    formal = {}
    for arm in ('codex', 'dsh', 'w_formal'):
        artifact = jsonl(blobs[arm + '_answer'])
        need(all(type(row) is dict and set(row) == {'task_id', 'answer'} and type(row['task_id']) is str for row in artifact),
             'formal answer schema')
        answers = {row['task_id']: row['answer'] for row in artifact}
        need(len(answers) == len(artifact) == 10 and set(gold) <= set(answers), 'formal answer roster')
        receipt = parse(blobs[arm + '_ticket'])
        need(receipt['case_id'] == CASE and receipt['scoring_mode'] == 'official-compat', 'formal receipt scope')
        rows = [row for row in receipt['official_compat']['checks'] if row.get('task_id') in gold]
        bound = {row['task_id']: row for row in rows}
        need(len(rows) == len(bound) == 3 and set(bound) == set(gold), 'formal receipt task roster')
        result = {}
        for qid, truth in gold.items():
            bit = bound[qid]['pass']
            need(bound[qid]['id'] == 'q' + qid and type(bit) is bool, 'formal receipt shape')
            compared = diff(strict_ids(answers[qid]), truth)
            need(compared['equal'] == bit, 'formal selected rows not comparable')
            result[qid] = {'strict_ids_match': bit, 'size': compared['size'], 'historical_pass': bit}
        formal[arm] = result
    table = parse(blobs['w_assertion_diff'])
    declared = table['cases'][CASE]
    did = 'q1753'
    expected = declared['per_id'][did]
    repeats = []
    need(len(declared['slots']) == len(expected) == 3, 'repeat roster')
    for i, row in enumerate(declared['slots'], 1):
        event = parse(blobs[f'w_r{i}'])
        slot = f'{CASE} r{i}'
        need(event['rep'] == row['rep'] == i and row['slot'] == slot and event['case'] == CASE and
             event['run_id'] == event['event_id'] == f'r20261101-wb-n3:workbuddy:{CASE}:r{i}', 'repeat slot bridge')
        need(event['batch']['nature'] == 'repeatability;zero-admission;never-official-table' and row['status'] == 'ok',
             'repeat scope')
        need(event['grade']['checker_sha256'] == row['checker_sha256'] and
             event['grading_execution_receipt_sha256'] == row['execution_sha256'] and
             event['grade']['weighted'] == row['weighted'] and event['grade']['reward'] == row['reward'], 'repeat receipt link')
        bit = expected[slot]
        need(type(bit) is bool, 'repeat bit type')
        repeats.append({'rep': i, 'historical_pass': bit, 'weight': int(row['weighted']),
                        'bound_public_answer': False, 'rule_difference': None})
    return {'formal': formal, 'w_repeat': repeats}


def selfcheck():
    s0, s1 = ('alpha', False, 'A', 0), ('beta', True, 'B', 1)
    need(len(list(cartesian({s0, s1}))) == 16 and ('alpha', True, 'A', 0) in cartesian({s0, s1}), 'marginals control')
    assignments = Counter({frozenset((1, 2)): 1})
    independent = Counter({frozenset((1,)): 1, frozenset((2,)): 1})
    need(set().union(*assignments) == set().union(*independent) and
         chosen_range(assignments) == [1, 1] and chosen_range(independent) == [2, 2], 'exclusive witness control')
    need(chosen_range(Counter({frozenset((1, 2)): 2})) == [1, 2], 'independent per-row capacity control')
    need(chosen_range(Counter({frozenset((1, 2)): 1, frozenset((1, 3)): 1,
                               frozenset((2, 3)): 1})) == [2, 3], 'set cover control')
    try:
        boole('0')
    except ValueError:
        pass
    else:
        raise ValueError('CSV boolean negative failed')
    fields = ('k', 'test')
    need(classify({'k': None, 'test': []}, (7, True), fields) == 1 and
         classify({'k': False, 'test': []}, (7, True), fields) == 0 and
         classify({'k': None, 'test': None}, (7, True), fields) == 2, 'empty-list controls')
    return 6


def run(repo):
    pin, blobs = read_sources(repo)
    label = parse(blobs['truth'])
    need(label['case_id'] == CASE and all(sha256(blobs[key]).hexdigest() == label['input_sha256'][name] for key, name in
         (('payments', 'payments.csv'), ('fees', 'fees.json'), ('merchant', 'merchant_data.json'),
          ('manual', 'manual.md'), ('questions', 'questions.jsonl'))), 'fixture bytes mismatching truth')
    items = {q['task_id']: q for q in jsonl(blobs['questions'])}
    phrases = {'1464': 'account_type = R and aci = B', '1681': '10th of the year 2023', '1753': 'March 2023'}
    need(len(items) == 10 and all(phrase in items[q]['question'] for q, phrase in phrases.items()), 'question scope')
    need(all(b'null' in blobs['manual'] and x in blobs['manual'] for x in (b'natural months', b'capture_delay')), 'manual scope')
    gold = {q: strict_ids(label['gold'][q]) for q in phrases}
    rules = typed_rules(blobs['fees'])
    merchs = [r for r in parse(blobs['merchant']) if r.get('merchant') == MERCHANT]
    need(len(merchs) == 1 and type(merchs[0]['account_type']) is str and type(merchs[0]['merchant_category_code']) is int,
         'merchant context absent')
    merchant = merchs[0]
    raw_rows, groups = months(blobs['payments'])
    ctx = {m: context(data, merchant) for m, data in groups.items()}
    decision_context = {m: pair[0] for m, pair in ctx.items()}
    test_sets = {
        'march_all': ('1753', {3: groups[3]}),
        'october_all': ('1681', {10: groups[10]}),
        'jan10': ('1681', {1: [row for row in groups[1] if row[0] == 10]}),
        'every_month_day10': ('1681', {m: [row for row in data if row[0] == 10] for m, data in groups.items()}),
    }
    slices = {name: support(rules, decision_context, rows, gold[q]) for name, (q, rows) in test_sets.items()}
    tests1464 = {rid: classify(rule, ('R', 'B'), ('account_type', 'aci')) for rid, rule in rules.items()}
    need(set(pin['sources']) == SOURCES, 'source roster changed after parsing')
    return {'source_paths': len(blobs), 'source_objects': len(set(x['oid'] for x in pin['sources'].values())),
            'csv_rows': raw_rows, 'rules': len(rules), 'test_controls': selfcheck(),
            'monthly_context': {str(m): ctx[m][1] for m in sorted(ctx)},
            'gold_sizes': {q: len(t) for q, t in gold.items()}, 'slices': slices,
            'two_field': {'wildcard': diff({i for i, k in tests1464.items() if k}, gold['1464']),
                          'reject': diff({i for i, k in tests1464.items() if k == 2}, gold['1464'])},
            'source_boundary': history(blobs, gold)}


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('repo', type=Path)
    print(json.dumps(run(ap.parse_args().repo), sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False))
