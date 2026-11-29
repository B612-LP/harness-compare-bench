"""Verify the released count projection; this is not an original-log verifier."""
import json
from pathlib import Path


def need(condition, message):
    if not condition:
        raise ValueError(message)


def state_shape(x):
    need(isinstance(x, list) and len(x) == 11, 'state arity')
    need(all(type(t) is int and t >= 0 for t in x[:9]), 'state counts')
    need(all(type(t) is bool for t in x[9:]), 'closure flags')
    # events, K, exact, unknown role, ambiguous, invalid, closed steps,
    # unknown outside root, unknown inside step, whole-closed, root-closed
    e, k, a, u, r, x_, s, out, inside, w, root = x
    need(k <= e and a + u + r + x_ <= e and s <= e, 'state extent')
    need((w, root) == (out + inside == 0, inside == 0), 'closure mismatch')


def variant(base, kind):
    if kind == 'invalid_seq':
        return [False, None, None]
    if kind == 'legal_whitespace':
        return [True, True, base]
    s = list(base)
    s[6] -= 1
    keep = kind in ('self_reference', 'unreferenced_opaque_same_key')
    if kind != 'unreferenced_opaque_same_key':
        s[2] -= 1
    if kind == 'known_duplicate_key':
        s[0] += 1; s[1] += 1; s[4] += 1
    elif kind == 'role_known_noncall':
        s[1] -= 1; s[5] += 1
    elif kind == 'role_opaque':
        s[1] -= 1; s[3] += 1; s[8] += 1
    elif kind == 'self_reference':
        s[5] += 1
    elif kind == 'unreferenced_opaque_same_key':
        s[0] += 1; s[8] += 1
    else:
        raise ValueError('unknown variant')
    if s[8]:
        s[9:11] = [False, False]
    return [True, keep, s]


def verify(p):
    kinds = ('invalid_seq','known_duplicate_key','legal_whitespace','role_known_noncall',
             'role_opaque','self_reference','unreferenced_opaque_same_key')
    need(set(p) == {'source_paths','source_objects','baseline','effects'}, 'projection keys')
    need((p['source_paths'],p['source_objects']) == (19,19), 'source count')
    need(p['effects'] == [[True,True,True,0],[True,True,False,0],[True,True,False,-1]], 'region effects')
    slots=p['baseline']; need(list(slots) == ['B','D','E','L','T'], 'slots')
    sums=[0]*3; e=k=a=s=n=0
    for slot, row in slots.items():
        need(set(row)=={'state','positions','variants'}, 'slot fields')
        b, positions, cases = row['state'], row['positions'], row['variants']
        state_shape(b)
        need(b[3:6] == [0]*3 and b[7:9] == [int(slot=='D'),0], 'baseline scope')
        need(len(positions)==3 and all(type(v) is int and v>0 for v in positions)
             and sum(positions)==b[0]+1, 'position census')
        need(set(cases)==set(kinds), 'fixed cases')
        for key in kinds:
            expected=variant(b,key); observed=cases[key]
            need(observed==expected, f'{slot}:{key} variant result')
            need(type(observed[0]) is bool and (observed[1] is None or type(observed[1]) is bool),'variant flags')
            if observed[2] is not None:
                state_shape(observed[2])
            n+=1
        e+=b[0]; k+=b[1]; a+=b[2]; s+=b[6]
        sums=[x+y for x,y in zip(sums,positions)]
    need((e,k,a,s,n,sums)==(841,651,145,117,35,[31,128,687]), 'aggregate mismatch')
    return dict(events=e,visible_k=k,explicit_edges=a,closed_steps=s,insertion_positions=sum(sums),by_scope=sums,fixed_variants=n)


if __name__=='__main__':
    data=json.loads(Path(__file__).with_name('projection.json').read_text(encoding='utf-8'))
    print(json.dumps(verify(data),ensure_ascii=False,sort_keys=True))
