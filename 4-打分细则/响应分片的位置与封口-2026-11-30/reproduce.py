"""Recompute the published coordinate geometry; no private response bytes."""
import argparse
import json
from pathlib import Path

SLOTS = ('C1', 'C2', 'R1', 'R2')
NAMES = ('BASE', 'CUT', 'REVERSE_DUP', 'GAP_PRE', 'GAP_POST', 'OVERLAP_CONFLICT',
         'TAMPER', 'NO_COORD', 'FOREIGN_LABEL', 'CRLF', 'AFTER_TERM')
FIELDS = ('coverage', 'distinct_conflicts', 'prefix', 'overlap_reports',
          'rejected_payload', 'rejected_position', 'dispatched', 'terminal_seen',
          'carrier_closed', 'whole_bytes', 'dispatch_vs_source', 'history_I', 'history_G')
TRI = ('equal', 'different', 'unknown')


def check(ok, reason):
    if not ok:
        raise ValueError(reason)


def geometry(intervals, conflicts, rejected_bytes, rejected_position):
    ends = sorted({0, *(a for a, _ in intervals), *(b for _, b in intervals)})
    covered = repeats = prefix = 0
    for left, right in zip(ends, ends[1:]):
        n = sum(a <= left and right <= b for a, b in intervals)
        if n:
            covered += right - left
            repeats += (right - left) * (n - 1)
            if prefix == left:
                prefix = right
    if conflicts:
        check(all(any(a <= i < b for a, b in intervals) for i in conflicts), 'conflict outside coverage')
        prefix = min(prefix, min(conflicts))
    return covered, len(conflicts), prefix, repeats, rejected_bytes, rejected_position


def parts(kind, i, n):
    two = [(0, i-1), (i-1, n)]
    left, right = (0, i+1), (i-1, n)
    if kind == 'BASE':
        return [(0, n)], (), 0, 0
    if kind == 'REVERSE_DUP':
        return [right, left, left], (), 0, 0
    if kind == 'GAP_PRE':
        return [(0, i-1), (i, n)], (), 0, 0
    if kind == 'GAP_POST':
        return [(0, i), (i+1, n)], (), 0, 0
    if kind == 'OVERLAP_CONFLICT':
        return [left, right], (i-1,), 0, 0
    if kind == 'TAMPER':
        return [left], (), 1, 0
    return two, (), 0, 0


def verify(p):
    check(set(p) == {'schema','fields','sources','rows','equal_observation_worlds'}
          and p['schema'] == 'stream-fragment-boundary-v1' and tuple(p['fields']) == FIELDS, 'projection schema')
    check(tuple(r['alias'] for r in p['sources']) == SLOTS, 'source roster')
    src = {r['alias']: r for r in p['sources']}
    check(tuple((r[0], r[1]) for r in p['rows']) == tuple((s, v) for s in SLOTS for v in NAMES), 'case roster')
    states = {}
    complete = {'BASE', 'CUT', 'REVERSE_DUP'}
    for s, name, domain, n, offered, candidate, bound in p['rows']:
        z = src[s]
        check(set(z) == {'alias','first_I','historical_length','dispatched'}, 'source shape')
        L, i, dispatched = (z[k] for k in ('historical_length','first_I','dispatched'))
        check(all(type(x) is int for x in (L,i,dispatched,n,offered)) and 1 < i < L and 2 <= dispatched, 'source numbers')
        frame_lines = 2 if s[0] == 'C' else 3
        check((domain,n) == (('crlf', L+frame_lines*dispatched) if name == 'CRLF' else
                             ('tail',L+1) if name == 'AFTER_TERM' else ('hist',L)), 'coordinate domain')
        af, coll, rb, rp = parts(name, i, n)
        # The CRLF split coordinate is the legal translated carrier's own,
        # not a published source offset here; all adjacent two-piece covers are equivalent geometrically.
        check(offered == len(af)+rb and tuple(candidate[:6]) == geometry(af, coll, rb, rp), 'candidate geometry')
        bf, rp = ([], 2) if name == 'NO_COORD' else ([af[0]], 1) if name == 'FOREIGN_LABEL' else (af, 0)
        check(tuple(bound[:6]) == geometry(bf, coll, rb, rp), 'bound geometry')
        term = name in complete | {'NO_COORD','FOREIGN_LABEL','CRLF','AFTER_TERM'}
        for side, view in [('candidate',candidate), ('bound',bound)]:
            check(len(view) == len(FIELDS), 'column census')
            for x, k in zip(view,FIELDS):
                shape = (x in TRI if k in ('whole_bytes','dispatch_vs_source') else
                         type(x) is bool if k in ('terminal_seen','carrier_closed','history_G') else
                         type(x) is int and x >= 0)
                check(shape, f'{side}: invalid {k}')
            is_term = term and (side == 'candidate' or name not in ('NO_COORD','FOREIGN_LABEL'))
            is_closed = is_term and name != 'AFTER_TERM'
            check(view[7:9] == [is_term,is_closed], 'terminal vs closure')
            check((view[6] == dispatched if is_term else view[6] < dispatched), 'dispatch count range')
            check(view[6] == 0 if name == 'NO_COORD' and side == 'bound' else True, 'unbound empty')
            check((view[9],view[10]) == ('unknown' if view[2] != n else 'equal' if domain == 'hist' else 'different',
                                        'equal' if is_closed else 'unknown'), 'byte / dispatch separation')
            I = ((2 if s == 'R2' else 1) if name in complete else 1 if name in ('GAP_POST','TAMPER') else 0)
            check(view[11:] == ([I, name in complete] if side == 'bound' else [0, False]), 'historical support')
        states[(s,name)] = (candidate,bound)
    check(p['equal_observation_worlds'] == [[s,True,True,True] for s in SLOTS], 'physical histories projection')
    return {'sources': len(src), 'derived': len(states)-len(src),
            'candidate_identical_no_binding': sum(states[(s,n)][0][9] == 'equal' and states[(s,n)][1][9] == 'unknown'
                                                  for s in SLOTS for n in NAMES),
            'prefix_I_without_group': sum(b[11] > 0 and not b[12] for _,b in states.values()),
            'equal_dispatch_different_bytes': sum(b[10] == 'equal' and b[9] == 'different' for _,b in states.values())}


def main():
    pa=argparse.ArgumentParser(description=__doc__)
    pa.add_argument('projection', nargs='?', type=Path, default=Path(__file__).with_name('projection.json'))
    p=pa.parse_args().projection
    print(json.dumps(verify(json.loads(p.read_text(encoding='utf-8'))),sort_keys=True))


if __name__ == '__main__':
    main()
