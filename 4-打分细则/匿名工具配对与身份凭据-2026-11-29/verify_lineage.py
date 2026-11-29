#!/usr/bin/env python3
"""Identify, but do not choose, tool associations compatible with fixed type projections."""
import argparse
from collections import Counter, defaultdict
import hashlib
from itertools import combinations, product
import json
import os
from pathlib import Path
import subprocess

COMMIT = '2297074a0db904e71bb03bb0fa645ebd6b332cd9'
BASE = '4-打分细则/机制重复口径澄清-2026-11-12'
PINS = {
    f'{BASE}/evidence.json': 'fefd40e05edabad007db06c27f469da5155da875',
    f'{BASE}/result.json': '825fd4413a459fe654417e720ad3729d7f1f92c6',
    '4-打分细则/Codex事件类型消融-2026-11-25/codex-ablation-contract.json': '5b783771be7484f25d22e0a0aa13c62c0085e0b8',
}
CASES = ('bird-ca-schools-15', 'dabstep-payments-10', 'exercism-py-6', 'lcb-recent-hard-4', 'tb-cargo-plan')
ARMS = ('dsh', 'codex')
STEP_TYPES = {'turn/start', 'turn/end', 'step/start', 'step/end', 'assistant/message', 'tool/call', 'tool/result'}
DSH_TYPES = STEP_TYPES | {'user/message', 'request/header', 'request/context', 'system/message', 'agent/inbox/spliced',
                          'session', 'session/title', 'permission/preset', 'sandbox/mode', 'approval/policy',
                          'session-log-deepseek/delivery-accepted', 'session/title-llm-request', 'subagent/catalog'}
C_TOP = {'session_meta', 'event_msg', 'response_item', 'token_usage_record', 'turn_context', 'world_state'}
C_RESPONSE = {'message', 'reasoning', 'function_call', 'function_call_output'}
C_MAP = {'function_call': 'C', 'function_call_output': 'R'}
D_MAP = {'tool/call': 'C', 'tool/result': 'R', 'step/end': '|'}
KINDS = ('S', 'X', 'N')  # separated, crossing, nested; an index relation only


def require(ok, why):
    if not ok:
        raise ValueError(why)


def load_all(repo):
    env = {k:v for k,v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_NO_LAZY_FETCH='1', GIT_OPTIONAL_LOCKS='0', GIT_ALLOW_PROTOCOL='',
               GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull)
    def git(*args):
        return subprocess.check_output(['git', '--no-pager', '--no-replace-objects', '-C', str(repo),
                                        '-c', 'protocol.allow=never', *args], env=env, timeout=10)
    for path, oid in PINS.items():
        spec = f'{COMMIT}:{path}'
        require(git('rev-parse', '--verify', spec).decode().strip() == oid, 'wrong pinned object')
        raw = git('cat-file', 'blob', oid)
        require(hashlib.sha1(f'blob {len(raw)}\0'.encode() + raw).hexdigest() == oid, 'wrong pinned bytes')
        yield json.loads(raw)


def sha(x):
    return hashlib.sha256(json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


def rows_of(seq, expected):
    out = {}
    for row in seq:
        key = row['slot']
        require(key not in out and key in expected, 'unexpected or repeated slot')
        out[key] = row
    require(set(out) == expected, 'missing slots')
    return out


def extraction(evidence, old, codex):
    expected = {f'{arm}__{case}__r{rep}' for arm,case,rep in product(ARMS, CASES, (1,2,3))}
    require(evidence['schema'] == 'r1109-content-free-projection-v1.1' and evidence['contract']['slots'] == 30, 'old evidence schema')
    projected = rows_of(evidence['slots'], expected)
    confirmed = rows_of(old['slots'], expected)
    c_expected = {k for k in expected if k.startswith('codex__')}
    codex_ids = rows_of(codex['binding']['slots'], c_expected)
    require(codex['binding_triple']['slots_checked'] == 15 and codex['binding_triple']['slots_all_equal'] is True,
            'Codex prior binding shape')
    for arm, case, rep in product(ARMS, CASES, (1,2,3)):
        key = f'{arm}__{case}__r{rep}'
        entry, prior = projected[key], confirmed[key]
        events = entry['events']
        require(events and (prior['arm'], prior['case'], prior['rep'], prior['event_count']) == (arm,case,rep,len(events)) and
                prior['trace_sha256'] == entry['identity']['sha256'] and prior['identity_reconciled_to_public_receipt'] is True,
                'slot shape or public source binding')
        word = []
        all_types = []
        counts = Counter()
        for item in events:
            require(type(item) is list and len(item) == 4, 'event row shape')
            top, nb, nested, nsub = item
            require(type(nb) is int and type(nsub) is int and nb > nsub >= 0, 'numeric row shape')
            all_types.append(top)
            if arm == 'dsh':
                require(top in DSH_TYPES and nested is None and nsub == 0, 'unexpected DSH type')
                if top in D_MAP:
                    word.append(D_MAP[top])
            else:
                require(top in C_TOP, 'unexpected Codex top-level type')
                if top == 'response_item':
                    require(nested in C_RESPONSE and nsub > 0, 'unexpected Codex response type')
                    if nested in C_MAP:
                        word.append(C_MAP[nested]); counts[f'response_item/{nested}'] += 1
                else:
                    require(nested is None and nsub == 0, 'unexpected Codex payload fields')
                    if top == 'token_usage_record':
                        word.append('|'); counts[top] += 1
        if arm == 'dsh':
            step = [x for x in all_types if x in STEP_TYPES]
            require(all_types[0] == 'session' and (len(step), sha(step)) == (prior['step_sequence_length'], prior['step_sequence_sha256']),
                    'DSH K bind')
        else:
            info = codex_ids[key]
            require(all_types[0] == 'session_meta' and
                    (info['sha256'], info['n_lines'], info['file']) == (prior['trace_sha256'], len(events), entry['identity']['file']) and
                    prior['closed_turns'] == counts['token_usage_record'], 'Codex double source bind')
            by_type = codex['face_partition']['per_case'][case]
            require(all(by_type[t]['counts'][f'r{rep}'] == counts[t] for t in ('response_item/function_call', 'response_item/function_call_output', 'token_usage_record')),
                    'Codex per-slot counter mismatch')
        yield arm, case, rep, ''.join(word)


def scan(word):
    h = 0; before = []; after = []; cuts = []; factor = 1
    for c in word:
        before.append(h)
        if c == 'C':
            h += 1
        elif c == 'R':
            factor *= max(0, h)
            h -= 1
        elif c == '|':
            cuts.append(h)
        else:
            raise ValueError('unexpected type word')
        after.append(h)
    return before, after, cuts, factor


def distinct_crossings(word, before):
    # Unresolved calls from prior segments and this segment are separate pools.
    dp = {(0,0): 1}
    for i,c in enumerate(word):
        nxt = defaultdict(int)
        for (live,cross), ways in dp.items():
            if c == '|':
                nxt[0,cross] += ways
            elif c == 'C':
                nxt[live+1,cross] += ways
            else:
                old = before[i]-live
                require(old >= 0, 'invalid segment transfer')
                if live:
                    nxt[live-1,cross] += live*ways
                if old:
                    nxt[live,cross+1] += old*ways
        dp = nxt
    require(all(live == 0 for live,cross in dp), 'full match left live calls')
    return {cross: ways for (_,cross),ways in dp.items()}


def relation(word, before, p, q):
    dp = {(0,''): 1}
    for i,c in enumerate(word):
        if c == 'C':
            enter = 1 if i == p else (2 if i == q else 0)
            if enter:
                dp = {(mask|enter, kind): ways for (mask,kind),ways in dp.items()}
        elif c == 'R':
            nxt = defaultdict(int)
            for (mask,kind),ways in dp.items():
                generic = before[i] - ((mask & 1) + (mask >> 1))
                require(generic >= 0, 'reserved status contradicts prefix')
                if generic:
                    nxt[mask,kind] += generic*ways
                if mask & 1:
                    nxt[mask^1,kind or ('S' if i < q else 'X')] += ways
                if mask & 2:
                    nxt[mask^2,kind or 'N'] += ways
            dp = nxt
    require(all(mask == 0 and kind in KINDS for mask,kind in dp), 'relation not resolved')
    return {kind: ways for (_,kind),ways in dp.items()}


def associate(word):
    c_pos = [i for i,c in enumerate(word) if c == 'C']
    r_pos = [i for i,c in enumerate(word) if c == 'R']
    before,after,cuts,factor = scan(word)
    valid = min([0,*after]) == 0 and (not after or after[-1] == 0)
    result = {'calls': len(c_pos), 'results': len(r_pos), 'soft_cuts': len(cuts), 'complete_type_matching_possible': valid,
              'peak_visible_balance': max([0,*after]), 'prefix_min': min([0,*after]),
              'terminal_balance': after[-1] if after else 0}
    if not valid:
        return result, {}, {}, {}
    r_index = {p:j+1 for j,p in enumerate(r_pos)}
    links = {}
    for n,p in enumerate(c_pos, 1):
        end = next(i for i in range(p,len(after)) if after[i] == 0)
        links[n] = tuple(r_index[r] for r in r_pos if p < r <= end)
    xp = distinct_crossings(word, before)
    require(sum(xp.values()) == factor and all(not cuts or max(cuts) <= n <= sum(cuts) for n in xp), 'crossing marginal count defect')
    labels = Counter(); detail = {}; first_ambiguous = None
    for a,b in combinations(range(len(c_pos)), 2):
        d = relation(word, before, c_pos[a], c_pos[b]); detail[a+1,b+1] = d
        require(sum(d.values()) == factor, 'relation marginal count defect')
        kind = ''.join(k for k in KINDS if k in d)
        labels[kind] += 1
        if len(kind) > 1 and first_ambiguous is None:
            first_ambiguous = {'calls_by_filtered_ordinal': [a+1,b+1], 'counts_by_relation': d}
    require((factor == 1) == all(len(v) == 1 for v in links.values()) and all(links.values()), 'support/unique count defect')
    result.update({'full_matchings': factor, 'call_choices_hist': dict(Counter(len(v) for v in links.values())),
                   'forced_call_result_links': sum(len(v) == 1 for v in links.values()),
                   'nonzero_cuts': sum(x > 0 for x in cuts), 'crossings_with_cut_multiplicity': sum(cuts),
                   'distinct_crossed_matchings_by_count': xp, 'distinct_crossed_relation_bounds': [min(xp),max(xp)],
                   'call_pair_relation_support_hist': dict(labels), 'first_type_ambiguous_pair': first_ambiguous})
    return result, links, detail, xp


def enumerate_small(word):
    links = defaultdict(set); rel = defaultdict(Counter); cross = Counter()
    positions = [i for i,c in enumerate(word) if c == 'C']
    segments = [word[:i].count('|') for i in range(len(word))]
    result_ids = {pos: j+1 for j,pos in enumerate(i for i,c in enumerate(word) if c == 'R')}
    def visit(i, opened, assigned):
        if i == len(word):
            if opened:
                return
            for a,r in enumerate(assigned, 1):
                links[a].add(result_ids[r])
            for a,b in combinations(range(len(positions)), 2):
                rel[a+1,b+1]['S' if assigned[a] < positions[b] else ('X' if assigned[a] < assigned[b] else 'N')] += 1
            cross[sum(segments[a] != segments[b] for a,b in zip(positions,assigned))] += 1
            return
        if word[i] == 'C':
            visit(i+1, (*opened, positions.index(i)), assigned)
        elif word[i] == '|':
            visit(i+1, opened, assigned)
        else:
            for j in opened:
                ac = list(assigned); ac[j] = i
                visit(i+1, tuple(k for k in opened if k != j), ac)
    visit(0, (), [-1]*len(positions))
    return {k:tuple(sorted(v)) for k,v in links.items()}, dict(rel), cross


def self_test():
    n = 0
    for k in range(1,8):
        for events in product('CR|', repeat=k):
            word = ''.join(events)
            shape, links, rel, cross = associate(word)
            actual = enumerate_small(word)
            require((links,rel,cross) == actual and bool(actual[2]) == shape['complete_type_matching_possible'], 'brute small word mismatch')
            n += 1
    for word, xp in (('CCRR', {0:2}), ('CC|RR', {2:2}), ('CC|CR|RR', {2:2,3:4}), ('CRC|R', {1:1}), ('CCR|CRR',{1:4})):
        require(associate(word)[3] == xp, 'explicit crossing near case')
    require(associate('CCRR')[2][1,2] == {'X':1,'N':1}, 'cross vs nesting near case')
    require(not associate('RCRC')[0]['complete_type_matching_possible'], 'balanced totals are insufficient')
    return n


def report(out):
    ans = {}
    for arm in ARMS:
        rows = [x for x in out if x['arm'] == arm]
        good = [x for x in rows if x['complete_type_matching_possible']]
        hs = Counter(); rs = Counter()
        for x in good:
            hs.update(x['call_choices_hist']); rs.update(x['call_pair_relation_support_hist'])
        ans[arm] = {'slots': len(rows),'full_shape_compatible_slots': len(good),
                    'calls_results': [sum(x[k] for x in rows) for k in ('calls','results')],
                    'full_shape_unique_slots': sum(x['full_matchings'] == 1 for x in good),
                    'full_shape_multiple_slots': sum(x['full_matchings'] > 1 for x in good),
                    'peak_hist': dict(Counter(x['peak_visible_balance'] for x in good)),
                    'call_choices_hist': dict(hs),'call_pair_relation_support_hist': dict(rs),
                    'cuts_positive_slots': sum(x['nonzero_cuts'] > 0 for x in good),
                    'cut_multiplicity_sum': sum(x['crossings_with_cut_multiplicity'] for x in good),
                    'cut_nonzero_sum': sum(x['nonzero_cuts'] for x in good),
                    'distinct_crossing_bounds_sum_by_slot': [sum(x['distinct_crossed_relation_bounds'][k] for x in good) for k in (0,1)],
                    'ambiguous_distinct_counts_slots': sum(len(x['distinct_crossed_matchings_by_count']) > 1 for x in good)}
    return ans


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo', type=Path, default=Path.cwd())
    args = p.parse_args()
    n = self_test()
    out = [{'arm':arm,'case':case,'rep':rep,**associate(word)[0]} for arm,case,rep,word in extraction(*load_all(args.repo))]
    print(json.dumps({'commit':COMMIT,'pins':PINS,'small_words_brute_checked':n,'arms':report(out),'slots':out}, sort_keys=True, indent=2))


if __name__ == '__main__':
    main()
