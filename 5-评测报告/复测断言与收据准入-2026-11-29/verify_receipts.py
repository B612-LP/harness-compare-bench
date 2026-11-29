#!/usr/bin/env python3
"""Count exact public receipt assignments without inheriting admission labels."""
import argparse
from collections import Counter, deque
from decimal import Decimal
from functools import lru_cache
from hashlib import sha1, sha256
from pathlib import Path
import json
import os
import re
import subprocess

BASE = 'dd5a12f651527923a412f6727d5d2f9c22457026'
REF = '2297074a0db904e71bb03bb0fa645ebd6b332cd9'
LEDGER = '5-评测报告/证据口径-2026-11-03/source-ledger.public-derived.json'
LEDGER_BLOB = 'd4c3ce319d5c6adbb8f803fe7324b5d9006d37c9'
LEDGER_SHA = '9784e714cd0134cece788fb3d67b080820dcbc0b95be29761123ab623deea420'
PREV = '5-评测报告/正式格收据可辨识性-2026-11-19/AGGREGATES.json'
PREV_BLOB = '129bac2f22fb6dc53dbc5aabab942ed7a150f312'
COVERAGE = '5-评测报告/同分收据归属-2026-11-19/evidence.json'
COVERAGE_BLOB = '72c855dcac192f765472764baf4517fb84119c73'
CASES = ('bird-ca-schools-15', 'dabstep-payments-10', 'exercism-py-6', 'lcb-recent-hard-4', 'tb-cargo-plan')
TRACKS = {'A_same_model': 2, 'B_native': 2, 'W_gateway': 1}
FACES = {'reward': ('reward',), 'reported_plus_reward': ('reported', 'reward'),
         'numeric_four_tuple': ('earned', 'possible', 'reported', 'reward')}
POOLS = {'same_case_same_track_supplied': True, 'whole_track_no_supplied_case': False}
HEX40 = re.compile(r'[0-9a-f]{40}\Z')
HEX64 = re.compile(r'[0-9a-f]{64}\Z')


def need(ok, message):
    if not ok:
        raise ValueError(message)


def unique(pairs):
    out = {}
    for k, v in pairs:
        need(k not in out, 'duplicate JSON key')
        out[k] = v
    return out


def reject_constant(_):
    raise ValueError('nonfinite JSON')


def parse(raw):
    return json.loads(raw.decode('utf-8'), parse_float=Decimal, parse_constant=reject_constant,
                      object_pairs_hook=unique)


def git_api(repo):
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_NO_LAZY_FETCH='1', GIT_ALLOW_PROTOCOL='', GIT_OPTIONAL_LOCKS='0',
               GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull)
    def call(*args):
        try:
            return subprocess.check_output(['git', '--no-pager', '--literal-pathspecs', '--no-replace-objects',
                                            '-C', str(repo), '-c', 'protocol.allow=never', *args],
                                           stderr=subprocess.PIPE, env=env, timeout=15)
        except (subprocess.SubprocessError, OSError):
            raise ValueError('could not open a fixed local Git object') from None
    return call


def doc(git, commit, path, oid=None, content_sha=None):
    need(type(path) is str and path.startswith(('3-表现现场/', '5-评测报告/')) and path.endswith('.json') and
         not set(path.split('/')) & {'.', '..', ''} and not any(c in path for c in '\\\x00:\n\r\t'),
         'unexpected source leaf path')
    entry = git('ls-tree', '-z', '--full-tree', commit, '--', path)
    need(entry.count(b'\0') == 1 and entry.endswith(b'\0') and b'\t' in entry, 'not a single exact Git path')
    meta, found_path = entry[:-1].split(b'\t', 1)
    mode, typ, name = meta.decode('ascii').split(' ')
    need(found_path == path.encode() and mode in ('100644','100755') and typ == 'blob' and HEX40.fullmatch(name) and
         (oid is None or oid == name), 'untrusted source node')
    size = int(git('cat-file', '-s', name))
    need(0 < size <= 16 * 1024 * 1024, 'source length outside scope')
    raw = git('cat-file', 'blob', name)
    need(size == len(raw) and sha1(f'blob {size}\0'.encode()+raw).hexdigest() == name and
         (content_sha is None or sha256(raw).hexdigest() == content_sha), 'source byte mismatch')
    value = parse(raw)
    need(type(value) is dict, 'source is not an object')
    return value


def numeric(obj):
    need(type(obj) is dict and set(FACES['numeric_four_tuple']) <= obj.keys(), 'cannot compare missing grade')
    need(all(type(obj[k]) in (int, Decimal) and (type(obj[k]) is int or obj[k].is_finite())
             for k in FACES['numeric_four_tuple']), 'grade is not a finite number')
    need(type(obj['reward']) is int and obj['reward'] in (0, 1), 'reward not binary integer')
    return {k: obj[k] for k in FACES['numeric_four_tuple']}


def typed_compatible(receipt, row):
    identity = receipt.get('identity', {})
    if type(identity) is not dict:
        return False
    expected = {'case': row['case'], 'case_id': row['case'], 'product': row['product'], 'run_id': row['run_id']}
    return all(k not in e or (type(e[k]) is str and e[k] == v)
               for e in (receipt, identity) for k, v in expected.items())


def read_inputs(git):
    ledger = doc(git, BASE, LEDGER, LEDGER_BLOB, LEDGER_SHA)
    more = doc(git, REF, COVERAGE, COVERAGE_BLOB)
    prior = doc(git, REF, PREV, PREV_BLOB)
    need(prior['official_rows'] == prior['pinned_receipt_leaves'] == 25 and bool(more), 'prior scope mismatch')
    manifest = {}
    for e in ledger['source_manifest']:
        if e['status'] == 'present':
            name, recorded = e['path'], e['sha256']
            need(name not in manifest and type(recorded) is str and HEX64.fullmatch(recorded), 'manifest uniqueness')
            manifest[name] = recorded
    rows = ledger['all_formal_attempts']
    need(len(rows) == len({r['event_id'] for r in rows}) == 30 and all(type(r['admitted']) is bool for r in rows),
         'ledger attempt universe')
    need({r['track'] for r in rows} == set(TRACKS), 'track roster')
    formal = {}; tickets = {}; receipt_refs = set(); missing = 0
    for idx, r in enumerate(rows):
        need(r['case'] in CASES and all(type(r[k]) is str and r[k] for k in ('case','product','run_id')), 'target labels')
        refs = r['score_source_refs']
        need(type(refs) is list and len(refs) <= 1, 'unknown receipt cardinality')
        if not refs:
            need(r['score'] is None and r['admitted'] is False, 'missing receipt cannot be assigned')
            missing += 1
            continue
        ref = refs[0]
        tup = (ref['path'], ref['pointer'])
        need(tup not in receipt_refs and ref['pointer'] == '/score' and ref['status'] == 'present' and
             ref['sha256'] == ref['expected_sha256'] == manifest.get(ref['path']) and type(ref['sha256']) is str,
             'source score admission or digest mismatch')
        receipt_refs.add(tup)
        receipt = doc(git, BASE, ref['path'], content_sha=ref['sha256'])
        values = numeric(receipt['score'])
        need(values == numeric(r['score']) and receipt['score'] == r['score'] and typed_compatible(receipt, r),
             'fixed score pointer does not fit its own recorded row')
        tickets[idx] = (r, values, receipt)
        if r['admitted']:
            formal[idx] = r
    need((len(formal), len(tickets), missing) == (25,29,1), 'ticket universe mismatch')
    need(Counter((r['track'],r['case']) for r in formal.values()) ==
         Counter({(t,c): n for t,n in TRACKS.items() for c in CASES}) and
         len({(r['track'],r['case'],r['product']) for r in formal.values()}) == 25, 'formal slot universe mismatch')
    return formal, tickets, prior


def poly_sum(left,right):
    out = Counter()
    for a, n in left.items():
        for b,m in right.items():
            out[a+b] += n*m
    return out


def count_graph(by_row, rejected):
    # Per-track DP: disjoint selected ticket mask, with count of rejected selections as a polynomial degree.
    all_tickets = sorted({j for es in by_row.values() for j in es})
    bits = {idx: 1 << k for k,idx in enumerate(all_tickets)}
    ordered_rows = sorted(by_row, key=lambda i: (len(by_row[i]), i))
    choices = {i: sorted(by_row[i]) for i in ordered_rows}

    @lru_cache(None)
    def completions(depth, used):
        if depth == len(ordered_rows):
            return {0: 1}
        p = Counter()
        for j in choices[ordered_rows[depth]]:
            if not used & bits[j]:
                for n, count in completions(depth+1, used | bits[j]).items():
                    p[n + int(j in rejected)] += count
        return p

    histogram = completions(0,0)
    support = {r: set() for r in by_row}
    sample = {}
    todo = deque([(0,0,())])
    visited = {(0,0)}
    while todo:
        d, ancestors, chosen = todo.popleft()
        if d == len(ordered_rows):
            continue
        r = ordered_rows[d]
        for j in choices[r]:
            if ancestors & bits[j]:
                continue
            m = ancestors | bits[j]
            if not completions(d+1,m):
                continue
            support[r].add(j)
            if j in rejected and (r,j) not in sample:
                assignments = [*zip(ordered_rows[:d], chosen), (r,j)]
                mask = m
                for at in range(d+1,len(ordered_rows)):
                    future = ordered_rows[at]
                    pick = next(x for x in choices[future] if not mask & bits[x] and completions(at+1, mask | bits[x]))
                    assignments.append((future,pick))
                    mask |= bits[pick]
                need(len(assignments) == len({x for _,x in assignments}) == len(ordered_rows) and
                     all(b in by_row[a] for a,b in assignments), 'invalid supported witness')
                sample[r,j] = assignments
            if (d+1,m) not in visited:
                visited.add((d+1,m)); todo.append((d+1,m,(*chosen,j)))
    return histogram, support, sample


def degrees(graph):
    return dict(sorted(Counter(str(len(x)) for x in graph.values()).items()))


def summarize_one(in_track, choices, rejected, formal, tickets):
    histogram, support, examples = count_graph(choices, rejected)
    local = {(i,j) for i, js in choices.items() for j in js if j in rejected}
    proved = {(i,j) for i, js in support.items() for j in js if j in rejected}
    suppressed = local - proved
    need(set(examples) == proved and all(i in support[i] for i in choices), 'reference edge or positive witness missing')
    eligible = {j for _,j in proved}
    if eligible:
        filtered = {i: js - eligible for i,js in choices.items()}
        remaining, _, _ = count_graph(filtered, rejected)
        need(remaining == {0: histogram[0]}, 'minimal rejection set did not restore formal-only admission')
    by_case = {}
    for c in CASES:
        a = {(i,j) for i,j in local if formal[i]['case'] == c}
        b = {(i,j) for i,j in proved if formal[i]['case'] == c}
        st = {i: js for i,js in support.items() if formal[i]['case'] == c}
        deg = {i: js for i,js in choices.items() if i in st}
        by_case[c] = {'candidate_degree_histogram': degrees(deg), 'globally_supported_degree_histogram': degrees(st),
                      'local_edges_from_rejected': len(a), 'supported_edges_from_rejected': len(b),
                      'affected_targets': len({i for i,_ in b}),
                      'support_by_rejected_ticket_case': dict(sorted(Counter(tickets[j][0]['case'] for _,j in b).items()))}
    example = None
    if proved:
        def rank(edge):
            proof = examples[edge]
            return (sum(i != j for i,j in proof), sum(j in rejected for _,j in proof), edge)
        i,j = min(proved, key=rank)
        proof = examples[i,j]
        example = {'target_case': formal[i]['case'], 'rejected_ticket_case': tickets[j][0]['case'],
                   'other_targets_changed_from_frozen_reference': sum(a != b for a,b in proof)-1,
                   'rejected_tickets_used': sum(b in rejected for _,b in proof),
                   'four_tuple_matches': tickets[i][1] == tickets[j][1],
                   'typed_envelope_allows_target': typed_compatible(tickets[j][2], formal[i])}
    return histogram, {'assignments': sum(histogram.values()), 'assignments_by_rejected_used': dict(histogram),
                       'candidate_degree_histogram': degrees(choices), 'globally_supported_degree_histogram': degrees(support),
                       'local_edges_from_rejected': len(local), 'supported_edges_from_rejected': len(proved),
                       'local_but_impossible_edges_from_rejected': len(suppressed),
                       'affected_targets': len({i for i,_ in proved}),
                       'minimal_rejected_ticket_exclusions': len(eligible), 'by_case': by_case,
                       'one_complete_rejected_edge_witness_summary': example}


def run(formal, tickets, prior):
    rejected = set(tickets)-set(formal)
    report = {}
    map_cases = list(prior['results'])
    need(len(map_cases) == 2 and 'same_case_same_track_supplied' in map_cases, 'previous pool shape')
    for pool_name, same_case in POOLS.items():
        decl = pool_name if same_case else next(k for k in map_cases if k != 'same_case_same_track_supplied')
        for face, keys in FACES.items():
            for typed in (False,True):
                for expand in (False,True):
                    p = {0:1}; track_report = {}; cand = Counter(); support = Counter()
                    for track in TRACKS:
                        target = {i:r for i,r in formal.items() if r['track'] == track}
                        pool = {j:v for j,v in tickets.items() if v[0]['track'] == track and (expand or j in formal)}
                        local = {i:{j for j,(origin,num,raw) in pool.items()
                                    if (not same_case or origin['case'] == r['case']) and
                                    all(tickets[i][1][k] == num[k] for k in keys) and
                                    (not typed or typed_compatible(raw,r))} for i,r in target.items()}
                        h, segment = summarize_one(track, local, rejected, formal, tickets)
                        p = poly_sum(p,h); track_report[track] = segment
                        cand.update(segment['candidate_degree_histogram']); support.update(segment['globally_supported_degree_histogram'])
                    anchor_name = 'numeric_plus_typed_self_envelope' if typed else 'numeric_four_tuple'
                    if not expand and face == 'numeric_four_tuple':
                        old = prior['results'][decl][anchor_name]
                        need(dict(cand) == old['candidate_degree_histogram'] and dict(support) == old['globally_supported_degree_histogram'] and
                             sum(p.values()) == old['feasible_assignments'], 'failed to reproduce previous exact admissible pool')
                        for t,rs in track_report.items():
                            fine = old['by_track'][t]
                            need(rs['assignments'] == fine['track_pool_feasible_assignments'] and
                                 rs['candidate_degree_histogram'] == fine['candidate_degree_histogram'] and
                                 rs['globally_supported_degree_histogram'] == fine['globally_supported_degree_histogram'], 'prior track mismatch')
                            for c,info in rs['by_case'].items():
                                for htype in ('candidate_degree_histogram','globally_supported_degree_histogram'):
                                    need(info[htype] == fine['by_row_case'][c][htype], 'prior case histogram mismatch')
                    key = f'{pool_name}/{face}/{"typed" if typed else "numeric_only"}'
                    entry = {'assignments': sum(p.values()), 'assignments_by_rejected_used': dict(p),
                             'candidate_degree_histogram': dict(cand), 'globally_supported_degree_histogram': dict(support),
                             'by_track': track_report}
                    for field in ('local_edges_from_rejected','supported_edges_from_rejected','local_but_impossible_edges_from_rejected',
                                  'affected_targets','minimal_rejected_ticket_exclusions'):
                        entry[field] = sum(v[field] for v in track_report.values())
                    slot = report.setdefault(key,{})
                    slot['expanded_29' if expand else 'admitted_25'] = entry
                    if expand:
                        need(p[0] == slot['admitted_25']['assignments'], 'zero-rejected slice was not the old candidate domain')
    return report


def self_test():
    hist, sup, proofs = count_graph({0:{0,2},1:{1},3:{2}}, {2})
    need(hist == {1:1} and sup[0] == {0} and (0,2) not in proofs, 'local versus global control')
    hist, sup, proofs = count_graph({0:{0,2},1:{1}}, {2})
    need(hist == {0:1,1:1} and sup[0] == {0,2} and proofs[0,2] == [(1,1),(0,2)], 'extra-ticket witness control')
    hist, sup, proofs = count_graph({0:{0},1:set()}, {2})
    need(not hist and not proofs and all(not x for x in sup.values()), 'no empty receipt invented')
    row = {'case':'q','product':'p','run_id':'r'}
    need(typed_compatible({'case':'q'}, row) and typed_compatible({}, row) and not typed_compatible({'run_id':True}, row) and
         not typed_compatible({'case':'q','identity':{'case_id':'Q'}}, row), 'typed optional contradiction control')


def pinned_strong_witness(formal, tickets):
    candidates = [(i,j) for i,r in formal.items() for j,(origin,scores,body) in tickets.items()
                  if j not in formal and origin['track'] == r['track'] and
                  scores == tickets[i][1] and typed_compatible(body,r)]
    need(len(candidates) == 1, 'strong whole-track witness not unique')
    i,j = candidates[0]
    left,values,body_a = tickets[i]
    right,_,body_b = tickets[j]
    missing = {'case','case_id','product','run_id','identity'}
    a, b = [r['score_source_refs'][0] for r in (left,right)]
    need(left['track'] == 'W_gateway' and left['case'] == 'lcb-recent-hard-4' and
         all(left[k] == right[k] for k in ('case','track','product')) and
         not missing.intersection(body_a) and not missing.intersection(body_b) and
         a['sha256'] != b['sha256'], 'strong exact bound failed')
    # This soft observation can replace just one target: j is unused in the fixed all-admitted injection.
    fixed = {k:k for k in formal}
    fixed[i] = j
    need(len(set(fixed.values())) == len(formal) == 25 and sum(k != z for k,z in fixed.items()) == 1,
         'single replacement does not extend')
    # Equal JSON bytes in a synthetic pair can still occur at different declared sources.
    payload = b'{"score":{"reward":1}}'
    toy = [(sha256(payload).hexdigest(),'source-a',True),(sha256(payload).hexdigest(),'source-b',False)]
    c, a_source, admitted = toy[0]
    modes = [[x[2] for x in toy if x[0] == c], [x[2] for x in toy if x == (c,a_source,admitted)]]
    need(modes == [[True,False],[True]], 'same bytes/different ruling control')
    return {'track':left['track'], 'case':left['case'], 'other_targets_changed':0,
            'recorded_same_product':True, 'two_exact_public_leaf_digests_differ':True,
            'identity_container_and_four_checked_field_kinds_absent_in_both':True,
            'synthetic_same_bytes_counts_by_rejected_used':{'digest_only':[1,1], 'fixed_source_and_admission':[1,0]}}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo', type=Path, default=Path.cwd())
    opt = p.parse_args()
    self_test()
    formal, tickets, previous = read_inputs(git_api(opt.repo))
    ans = {'format':'fixed-public-receipt-pool-recount-v1','ledger_commit':BASE,'prior_aggregate_commit':REF,
           'formal_targets':25,'admitted_tickets':25,'rejected_with_ticket':4,'rejected_without_ticket':1,
           'results':run(formal,tickets,previous),'strong_witness_check':pinned_strong_witness(formal,tickets)}
    print(json.dumps(ans, indent=2, sort_keys=True, ensure_ascii=False, allow_nan=False))


if __name__ == '__main__':
    main()
