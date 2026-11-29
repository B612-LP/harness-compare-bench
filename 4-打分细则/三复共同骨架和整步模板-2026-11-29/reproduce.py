#!/usr/bin/env python3
"""Recompute three-way, content-free K alignment from three pinned public Git blobs."""
import argparse
from collections import Counter
from itertools import combinations
import hashlib
import json
import os
from pathlib import Path
import subprocess

SOURCES = (
    ('2297074a0db904e71bb03bb0fa645ebd6b332cd9', '4-打分细则/机制重复口径澄清-2026-11-12/evidence.json',
     'fefd40e05edabad007db06c27f469da5155da875', '925470d3b55b4226d70f5749d45d0c65a161703c4053fa21028ce0516fcd6b5c'),
    ('2297074a0db904e71bb03bb0fa645ebd6b332cd9', '4-打分细则/机制序列口径v2-2026-11-16/result.json',
     'bb55f9b3a4f1bfa3c49e86df5a84d697b634c403', 'c95f932719477625c473b02e1dd1ec4a7f7d5b191b6b79be22e8a4ab45507609'),
    ('bcaf153e6545985423557a57a277b473c5adb024', '4-打分细则/交互骨架的计数与次序-2026-11-29/result.json',
     'f9ebf54b65d45b95895cd8e59acc354018c7c813', '21881545834d5ad00bce34d05f8995d03406e161a178b437514b5e6685a60dab'),
)
CASES = ('bird-ca-schools-15', 'tb-cargo-plan', 'dabstep-payments-10', 'exercism-py-6', 'lcb-recent-hard-4')
TURN = ('turn/start', 'turn/end')
STEP = ('step/start', 'step/end')
EVENT = ('assistant/message', 'tool/call', 'tool/result')
K = frozenset(TURN + STEP + EVENT)


def need(test, message):
    if not test:
        raise ValueError(message)


def unique(items):
    out = dict(items)
    need(len(out) == len(items), 'duplicate JSON member')
    return out


def invalid(_):
    raise ValueError('nonfinite JSON number')


def load(root, pin):
    version, path, blob, digest = pin
    env = {k: v for k, v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_NO_LAZY_FETCH='1', GIT_OPTIONAL_LOCKS='0', GIT_ALLOW_PROTOCOL='',
               GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_GLOBAL=os.devnull)
    cmd = ['git', '--no-pager', '--no-replace-objects', '-c', 'protocol.allow=never', '-C', str(root)]

    def git(*args):
        return subprocess.run(cmd + list(args), env=env, check=True, capture_output=True, timeout=10).stdout

    need(git('ls-tree', '-z', version, '--', path) == f'100644 blob {blob}\t{path}\0'.encode(), 'wrong tree binding')
    data = git('cat-file', 'blob', blob)
    need(hashlib.sha1(f'blob {len(data)}\0'.encode() + data).hexdigest() == blob and
         hashlib.sha256(data).hexdigest() == digest, 'wrong source bytes')
    return json.loads(data, object_pairs_hook=unique, parse_constant=invalid)


def l2(a, b, weight):
    before = [0]*(len(b)+1)
    for x in a:
        row = [0]
        for j,y in enumerate(b,1):
            best = max(before[j], row[-1])
            if x == y:
                best = max(best, before[j-1]+weight(x))
            row.append(best)
        before = row
    return before[-1]


def l3(a, b, c, weight):
    a,b,c = sorted((a,b,c), key=len, reverse=True)
    width = len(c)+1
    size = (len(b)+1)*width
    need((len(a)+1)*size <= 24_000_000, 'three-way cell budget exceeded')
    before = [0]*size
    for x in a:
        layer = [0]*size
        wx = weight(x)
        for j,y in enumerate(b,1):
            base = j*width
            for k,z in enumerate(c,1):
                n = base+k
                best = max(before[n], layer[n-width], layer[n-1])
                if x == y == z:
                    best = max(best, before[n-width-1]+wx)
                layer[n] = best
        before = layer
    return before[-1]


def bag(words, weight):
    common = Counter(words[0])
    for word in words[1:]:
        common &= Counter(word)
    return sum(weight(label)*count for label,count in common.items())


def parse(word):
    turns = []
    anchors = gaps = packet = None
    for label in word:
        if label == TURN[0] and anchors is None:
            anchors, gaps = [], [[]]
        elif label == TURN[1] and anchors is not None and packet is None:
            turns.append((tuple(anchors), tuple(tuple(segment) for segment in gaps)))
            anchors = gaps = None
        elif label == STEP[0] and gaps is not None and packet is None:
            packet = [label]
        elif label == STEP[1] and packet is not None:
            gaps[-1].append(tuple(packet + [label]))
            packet = None
        elif label in EVENT and anchors is not None:
            if packet is None:
                anchors.append(label)
                gaps.append([])
            else:
                packet.append(label)
        else:
            return None
    return tuple(turns) if turns and anchors is None else None


def subseq(a,b):
    values = iter(b)
    return all(any(x == y for y in values) for x in a)


def strict(words):
    shapes = tuple(map(parse,words))
    if None in shapes:
        return {'status': 'unknown_grammar'}
    if len({len(x) for x in shapes}) != 1 or len({tuple(a for a,_ in x) for x in shapes}) != 1:
        return {'status': 'different_anchors_or_turns'}
    n_anchors = sum(2+len(a) for a,_ in shapes[0])
    ordered = unordered = n_anchors
    local = True
    candidates = set(range(len(words)))
    compare = l2 if len(words) == 2 else l3
    for window in zip(*shapes):
        for cell in zip(*(gaps for _,gaps in window)):
            ordered += compare(*cell,len)
            unordered += bag(cell,len)
            local_candidates = {i for i,word in enumerate(cell) if all(subseq(word,later) for later in cell)}
            local &= bool(local_candidates)
            candidates &= local_candidates
    return {'status': 'comparable', 'H': ordered, 'B': unordered, 'anchors': n_anchors,
            'each_segment_has_a_template': local, 'observed_templates': [i+1 for i in sorted(candidates)]}


def self_test():
    one = lambda _: 1
    need(l3('AB','AC','BC',one) == 0 and l3('ABC','ACB','BAC',one) == 2 and
         l3('ABC','BCA','CAB',one) == 1 and min(l2(a,b,one) for a,b in combinations(('ABC','BCA','CAB'),2)) == 2,
         'three-way edge')
    part = (STEP[0],EVENT[0],STEP[1])
    anchored = lambda n,m: (TURN[0],)+part*n+(EVENT[0],)+part*m+(TURN[1],)
    s = strict(tuple(anchored(n,m) for n,m in ((1,2),(3,1),(2,3))))
    need(s == {'status':'comparable','H':9,'B':9,'anchors':3,'each_segment_has_a_template':True,
               'observed_templates':[]}, 'different observed segment templates')
    need(strict((anchored(1,2),anchored(3,1)[:-1]))['status'] == 'unknown_grammar', 'truncated grammar')
    need(strict((anchored(1,2),anchored(3,1), (TURN[0],)+part+(TURN[1],)))['status'] ==
         'different_anchors_or_turns', 'different internal anchors')


def compute(root):
    v1, v2, pair_data = (load(root,p) for p in SOURCES)
    need(v1['schema'] == 'r1109-content-free-projection-v1.1' and len(v1['slots']) == 30 and
         v2['schema'] == 'mech-seq-v2-projection-v1' and v2['protocol']['version'] == 'v2.1' and
         set(v2['protocol']['partition']['K']) == K and set(pair_data['by_case']) == set(CASES), 'wrong source scope')
    rows = [r for r in v1['slots'] if r['slot'].startswith('dsh__')]
    ref = {r['slot']: r for r in v2['slots']}
    wanted = {f'dsh__{case}__r{i}' for case in CASES for i in (1,2,3)}
    need(len(rows) == len(v2['slots']) == len(wanted) == 15 and
         {r['slot'] for r in rows} == set(ref) == wanted, 'source slot mismatch')
    projected = {}
    for r in rows:
        slot = r['slot']
        need(all(type(e) is list and len(e) == 4 and e[2:] == [None,0] for e in r['events']), 'wrong event row')
        word = tuple(e[0] for e in r['events'] if e[0] in K)
        need(list(word) == ref[slot]['k_sequence'] and len(word) == ref[slot]['k_event_count'], 'K projection mismatch')
        projected[slot] = word
    answer = {}
    one = lambda _: 1
    for case in CASES:
        words = tuple(projected[f'dsh__{case}__r{i}'] for i in (1,2,3))
        pairs = tuple(combinations(range(3),2))
        past = pair_data['by_case'][case]
        need(len(past) == len(pairs), 'pair coverage mismatch')
        pair_lengths, pair_strict = [], []
        for (i,j),old in zip(pairs,past):
            p,q = words[i], words[j]
            c,l,s = bag((p,q),one), l2(p,q,one), strict((p,q))
            n = len(p)+len(q)
            need(old['reps'] == [i+1,j+1] and old['lengths'] == [len(p),len(q)] and
                 n-2*c == old['bag_min_edits'] and n-2*l == old['ordered_min_edits'] and
                 old['whole_step']['status'] == 'comparable_by_ordinal_anchors' and
                 s['status'] == 'comparable' and old['whole_step']['match_k_events'] == s['H'], 'pair mismatch')
            pair_lengths.append(l)
            pair_strict.append(s['H'])
        n = list(map(len,words))
        c,l,s = bag(words,one), l3(*words,one), strict(words)
        need(s['status'] == 'comparable' and s['H'] <= min(s['B'],l,min(pair_strict)) and l <= min(c,min(pair_lengths)),
             'invalid bound or grammar')
        answer[case] = {'lengths': n, 'C3': c, 'L3': l, 'H3': s['H'], 'B3': s['B'], 'anchors': s['anchors'],
                        'min_L2': min(pair_lengths), 'min_H2': min(pair_strict), 'deletions_to_common_type_word': sum(n)-3*l,
                        'deletions_to_common_step_word': sum(n)-3*s['H'],
                        'each_segment_has_a_template': s['each_segment_has_a_template'], 'observed_templates': s['observed_templates']}
    return {'slot_count': len(projected), 'pair_regression_count': len(answer)*3, 'by_case': answer}


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--repo', type=Path, default=Path.cwd())
    args = cli.parse_args()
    self_test()
    print(json.dumps(compute(args.repo), ensure_ascii=False, indent=2, sort_keys=True))
