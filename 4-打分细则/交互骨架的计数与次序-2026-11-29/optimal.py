#!/usr/bin/env python3
"""Exact bounded, offline analysis of a fixed content-free K projection."""
import argparse
from collections import Counter
import hashlib
from itertools import combinations, product
import json
import math
import os
import random
import subprocess

COMMIT = '2297074a0db904e71bb03bb0fa645ebd6b332cd9'
PINS = (
    ('4-打分细则/机制重复口径澄清-2026-11-12/evidence.json',
     'fefd40e05edabad007db06c27f469da5155da875'),
    ('4-打分细则/机制序列口径v2-2026-11-16/result.json',
     'bb55f9b3a4f1bfa3c49e86df5a84d697b634c403'),
)
CASES = ('bird-ca-schools-15', 'dabstep-payments-10', 'exercism-py-6',
         'lcb-recent-hard-4', 'tb-cargo-plan')
REPS = (1, 2, 3)
TYPES = ('assistant/message', 'step/end', 'step/start', 'tool/call',
         'tool/result', 'turn/end', 'turn/start')
MSG, STEP_END, STEP_START, CALL, RESULT, TURN_END, TURN_START = TYPES
GROUPS = ('tool', 'assistant_message', 'boundaries')
GROUP_INDICES = ((3, 4), (0,), (1, 2, 5, 6))
TOOLS = frozenset((CALL, RESULT))
MAX_WORD_LENGTH = 300
MAX_BAG_MINUS_LCS = 8


def require(value, reason):
    # Keep all guards active under python -O.
    if not value:
        raise ValueError(reason)


def unique_index(rows, key):
    indexed = {}
    for row in rows:
        label = key(row)
        require(label not in indexed, 'duplicate slot key')
        indexed[label] = row
    return indexed


def sha256(data):
    return hashlib.sha256(data).hexdigest()


def json_bytes(value):
    return json.dumps(value, ensure_ascii=False, separators=(',', ':')).encode('utf-8')


def load_projection(repo):
    # No worktree files, old programs, history changes, or network. The only
    # per-event field read is row[0], the public content-free event type.
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_NO_LAZY_FETCH='1', GIT_OPTIONAL_LOCKS='0', GIT_ALLOW_PROTOCOL='',
               GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull)

    def git(*args):
        return subprocess.check_output(['git', '--no-pager', '--no-replace-objects', '-c',
                                        'protocol.allow=never', *args], cwd=repo, env=env, timeout=10)

    raw = []
    source_receipts = []
    for path, expected in PINS:
        got = git('rev-parse', '--verify', f'{COMMIT}:{path}').decode('ascii').strip()
        require(got == expected, 'pinned tree entry does not bind to expected blob')
        data = git('cat-file', 'blob', got)
        require(hashlib.sha1(f'blob {len(data)}\0'.encode() + data).hexdigest() == got, 'wrong blob bytes')
        raw.append(data)
        source_receipts.append({'path': path, 'git_blob': got, 'sha256': sha256(data)})
    evidence, v2 = map(json.loads, raw)
    require(evidence['schema'] == 'r1109-content-free-projection-v1.1', 'wrong evidence schema')
    require(v2['schema'] == 'mech-seq-v2-projection-v1', 'wrong v2 schema')
    require(v2['evidence_sha256'] == sha256(raw[0]), 'v2 does not bind to evidence bytes')
    require(tuple(v2['protocol']['partition']['K']) == TYPES, 'K type partition changed')
    for document, arms, count in ((evidence, ['dsh', 'codex'], 30), (v2, ['dsh'], 15)):
        contract = document['contract']
        require((contract['arms'], tuple(contract['cases']), tuple(contract['reps']),
                 contract['slots'], len(document['slots'])) == (arms, CASES, REPS, count, count),
                'contract/slot count mismatch')
    slots = unique_index(evidence['slots'], lambda row: row['slot'])
    indexed = unique_index(v2['slots'], lambda row: (row['case'], row['rep']))
    pairs = tuple(product(CASES, REPS))
    require(set(indexed) == set(pairs), 'fixed case/rep coverage mismatch')
    require({s for s in slots if s.startswith('dsh__')} ==
            {f'dsh__{case}__r{rep}' for case, rep in pairs}, 'wrong evidence DSH coverage')
    words = {}
    checks = []
    for case, rep in pairs:
        label = f'dsh__{case}__r{rep}'
        v = indexed[(case, rep)]
        require(v['slot'] == label and v['status'] == 'ok', 'v2 slot label/status mismatch')
        events = slots[label]['events']
        require(len(events) == v['event_count'] and
                all(isinstance(row, list) and row and type(row[0]) is str for row in events),
                'malformed type column or event count mismatch')
        word = tuple(row[0] for row in events if row[0] in TYPES)
        require(word == tuple(v['k_sequence']) and len(word) == v['k_event_count'],
                'word or length disagrees with v2')
        require(sha256(json_bytes(word)) == v['k_sequence_sha256'], 'K digest disagrees with v2')
        observed = Counter(word)
        require(all(observed[t] == v['type_counts'].get(t, 0) for t in TYPES),
                'K type counts disagree with v2')
        words[(case, rep)] = word
        checks.append({'case': case, 'rep': rep, 'K_length': len(word),
                       'K_counts': {t: observed[t] for t in TYPES}})
    return words, source_receipts, checks


def length_table(a, b):
    """Longest remaining match length at every suffix pair, including empty suffixes."""
    n, m = len(a), len(b)
    lengths = [[0] * (m + 1) for _ in range(n + 1)]
    for i in range(n - 1, -1, -1):
        row, below = lengths[i], lengths[i + 1]
        for j in range(m - 1, -1, -1):
            best = max(below[j], row[j + 1])
            if a[i] == b[j]:
                best = max(best, 1 + below[j + 1])
            row[j] = best
    return lengths


def optimal_match_vectors(a, b, lengths, slack):
    """Traverse all reachable L-optimal edges; preserve full joint match counts."""
    n, m = len(a), len(b)
    if not lengths[0][0]:
        return {(0,) * len(TYPES)}
    base = min(n, m) + 1  # no coordinate can reach base
    place = {t: base ** k for k, t in enumerate(TYPES)}
    # Every vector, including one in a frontier cell, can extend to a final
    # vector. For a fixed cell, appending one fixed optimal continuation is
    # injective. The final vectors have nonnegative losses summing to slack.
    cap = math.comb(slack + len(TYPES) - 1, len(TYPES) - 1)
    complete = set()
    row = [set() for _ in range(m + 1)]
    row[0].add(0)
    for i in range(n + 1):
        next_row = [set() for _ in range(m + 1)]
        for j, signatures in enumerate(row):
            if not signatures:
                continue
            require(len(signatures) <= cap, 'frontier signature bound exceeded')
            remaining = lengths[i][j]
            if not remaining:
                complete.update(signatures)
            else:
                # remaining > 0 implies i < n and j < m. Skips can be optimal
                # even when these two symbols match; do not drop those ties.
                if lengths[i][j + 1] == remaining:
                    row[j + 1].update(signatures)
                if lengths[i + 1][j] == remaining:
                    next_row[j].update(signatures)
                if a[i] == b[j] and lengths[i + 1][j + 1] + 1 == remaining:
                    next_row[j + 1].update(s + place[a[i]] for s in signatures)
        row = next_row
    require(0 < len(complete) <= cap, 'missing signatures or vector bound exceeded')
    return {tuple((s // place[t]) % base for t in TYPES) for s in complete}


def tool_priority(a, b):
    """Lexicographic optimum (number of tools matched, total number matched)."""
    next_row = [(0, 0)] * (len(b) + 1)
    for token in reversed(a):
        row = [(0, 0)] * (len(b) + 1)
        for j in range(len(b) - 1, -1, -1):
            best = max(next_row[j], row[j + 1])
            if token == b[j]:
                t, length = next_row[j + 1]
                best = max(best, (t + (token in TOOLS), length + 1))
            row[j] = best
        next_row = row
    return next_row[0]


def grouped(vector):
    return tuple(sum(vector[i] for i in indices) for indices in GROUP_INDICES)


def extrema(names, vectors):
    return {t: {'min': min(vec[k] for vec in vectors), 'max': max(vec[k] for vec in vectors)}
            for k, t in enumerate(names)}


def evaluate(a, b):
    require(max(len(a), len(b)) <= MAX_WORD_LENGTH, 'outside word-length guard')
    require(not (set(a) | set(b)).difference(TYPES), 'unknown character outside K partition')
    bag = Counter(a) & Counter(b)
    caps = tuple(bag[t] for t in TYPES)
    C = sum(caps)
    lengths = length_table(a, b)
    L = lengths[0][0]
    slack = C - L
    require(0 <= slack <= MAX_BAG_MINUS_LCS, 'outside ordered-loss guard')
    matches = optimal_match_vectors(a, b, lengths, slack)
    losses = sorted(tuple(c - m for c, m in zip(caps, vector)) for vector in matches)
    require(all(min(v) >= 0 and sum(v) == slack for v in losses), 'invalid optimal loss vector')
    groups = sorted({grouped(v) for v in losses})
    tool_cap = grouped(caps)[0]
    tool_at_L = tool_cap - min(v[0] for v in groups)
    T, LT = tool_priority(a, b)
    tool_only = length_table([t for t in a if t in TOOLS], [t for t in b if t in TOOLS])[0][0]
    require(tool_only == T and 0 <= tool_at_L <= T <= tool_cap and T <= LT <= L,
            'tool priority violates projected constraints')
    require((tool_at_L == T) == (LT == L), 'tool/L coexistence disagrees across DPs')
    require((groups == [(0, 0, 0)]) == (slack == 0), 'wrong zero-loss branch')
    return {'K_lengths': [len(a), len(b)], 'C': C, 'L': L, 'C_minus_L': slack,
            'insdel_optimum_cost': len(a) + len(b) - 2 * L,
            'bag_type_caps': dict(zip(TYPES, caps)),
            'per_type_loss_bounds': extrema(TYPES, losses),
            'all_seven_type_loss_vectors': losses,
            'group_loss_bounds': extrema(GROUPS, groups),
            'all_group_loss_vectors': groups,
            'tool_priority': {'bag_cap': tool_cap, 'max_tools_among_L': tool_at_L,
                              'attains_bag_among_L': tool_at_L == tool_cap,
                              'max_tools': T, 'tool_only_LCS': tool_only,
                              'bag_attainable': T == tool_cap, 'bag_shortfall': tool_cap - T,
                              'L_at_max_tools': LT, 'lost_length_at_max_tools': L - LT,
                              'insdel_cost_at_max_tools': len(a) + len(b) - 2 * LT,
                              'extra_insdel_cost_at_max_tools': 2 * (L - LT)}}


def subsequences(word):
    """Independent exponential oracle: enumerate increasing index subsets."""
    return {tuple(word[i] for i in indices) for k in range(len(word) + 1)
            for indices in combinations(range(len(word)), k)}


def run_self_test():
    def check(a, b):
        # The oracle never follows a DP path. Repeated symbols can generate
        # duplicate index paths, but the set of possible count vectors is kept.
        common = subsequences(a) & subsequences(b)
        L = max(map(len, common))
        best_tools = max((sum(t in TOOLS for t in w), len(w)) for w in common)
        cap = tuple(min(a.count(t), b.count(t)) for t in TYPES)
        losses = sorted({tuple(c - w.count(t) for c, t in zip(cap, TYPES))
                         for w in common if len(w) == L})
        groups = sorted({(d[3] + d[4], d[0], d[1] + d[2] + d[5] + d[6]) for d in losses})
        got = evaluate(a, b)
        tp = got['tool_priority']
        require(got['L'] == L and got['all_seven_type_loss_vectors'] == losses and
                got['all_group_loss_vectors'] == groups and
                (tp['max_tools'], tp['L_at_max_tools']) == best_tools and
                tp['max_tools_among_L'] == sum(cap[3:5]) - min(d[0] for d in groups),
                'independent exhaustive oracle mismatch')
        return got

    words = tuple(w for n in range(5) for w in product((CALL, RESULT, MSG), repeat=n))
    for a, b in product(words, repeat=2):
        check(a, b)
    rng = random.Random(20261129)
    random_pairs = 192
    for trial in range(random_pairs):
        alphabet = TYPES if trial % 2 else (CALL, CALL, RESULT, MSG, STEP_START)
        a, b = (tuple(rng.choice(alphabet) for _ in range(rng.randrange(9))) for _ in range(2))
        check(a, b)

    # These are hypothetical legal-alphabet words, not extra captured runs.
    # Add a common turn/step frame to the tool-order and tool-priority cases.
    def frame(word):
        return (TURN_START, STEP_START, *word, STEP_END, TURN_END)

    reversal = check((CALL, MSG), (MSG, CALL))
    require(reversal['all_group_loss_vectors'] == [(0, 1, 0), (1, 0, 0)], 'reverse near-case')
    repeated = check((CALL, CALL), (CALL, CALL))
    require(repeated['all_group_loss_vectors'] == [(0, 0, 0)] and repeated['L'] == 2,
            'repeated-call near-case')
    # Two hypothetical assignments to the identical projected call word;
    # anonymous symbols here are not actual event IDs or a new binding.
    labels = ('x', 'y')
    latent_same = max(map(len, subsequences(labels) & subsequences(labels)))
    latent_swapped = max(map(len, subsequences(labels) & subsequences(labels[::-1])))
    require((latent_same, latent_swapped) == (2, 1), 'latent-label near-case')
    trap = check(frame((CALL, CALL, RESULT, RESULT)), frame((CALL, RESULT, CALL, RESULT)))
    require(trap['all_group_loss_vectors'] == [(1, 0, 0)] and
            trap['tool_priority']['bag_shortfall'] == 1 and
            trap['per_type_loss_bounds'][CALL] == trap['per_type_loss_bounds'][RESULT] ==
            {'min': 0, 'max': 1}, 'unattainable-tool-bag near-case')
    tool_first = check(frame((CALL, RESULT, MSG, MSG, MSG)),
                       frame((MSG, MSG, MSG, CALL, RESULT)))
    require(tool_first['tool_priority']['bag_attainable'] and
            not tool_first['tool_priority']['attains_bag_among_L'] and
            tool_first['tool_priority']['extra_insdel_cost_at_max_tools'] == 2,
            'tool-priority trade near-case')
    near = {'two_zero_margins_not_joint': reversal,
            'repeated_call_type_identity_unknown': {'evaluation': repeated,
                                                    'hypothetical_label_L_same': latent_same,
                                                    'hypothetical_label_L_swapped': latent_swapped},
            'tool_bag_unattainable': trap, 'tool_bag_requires_length_sacrifice': tool_first}
    return {'oracle': 'intersection of independently enumerated index-subsequence words',
            'exhaustive_alphabet': [CALL, RESULT, MSG], 'exhaustive_max_length': 4,
            'exhaustive_words': len(words), 'exhaustive_ordered_pairs': len(words) ** 2,
            'random_max_length': 8, 'random_seed': 20261129, 'random_pairs': random_pairs,
            'synthetic_near_cases': near}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', required=True, help='local public checkout with pinned objects')
    args = parser.parse_args()
    words, sources, slots = load_projection(args.repo)
    test_receipt = run_self_test()
    pairs = [{'case': case, 'reps': [r, s], **evaluate(words[(case, r)], words[(case, s)])}
             for case in CASES for r, s in combinations(REPS, 2)]
    require(len(pairs) == 15 and sum(p['C_minus_L'] > 0 for p in pairs) == 5,
            'fixed corpus pair coverage or prior slack tally disagrees')
    receipt = {'schema': 'fixed-dsh-K-all-optima/v1', 'commit': COMMIT, 'sources': sources,
               'vector_type_order': TYPES, 'vector_group_order': GROUPS,
               'groups': {g: [TYPES[i] for i in group] for g, group in zip(GROUPS, GROUP_INDICES)},
               'bounds': {'max_word_length': MAX_WORD_LENGTH,
                          'max_bag_minus_lcs': MAX_BAG_MINUS_LCS},
               'projection_checks': {'source_sha256_binding': True, 'slots': slots,
                                     'words_lengths_counts_and_digests_agree': len(slots)},
               'verification': test_receipt, 'pairs': pairs}
    print(json.dumps(receipt, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
