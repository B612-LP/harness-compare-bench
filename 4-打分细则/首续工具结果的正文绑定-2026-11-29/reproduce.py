#!/usr/bin/env python3
"""Rebuild the published finite comparison using abstract keys and values. No private files."""
from collections import Counter
from itertools import permutations
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
A, B = 'α', 'β'
NULL, ABSENT, NON_TEXT = object(), object(), object()


def require(test, message):
    if not test:
        raise ValueError(message)


def unique(pairs):
    d = dict(pairs)
    require(len(d) == len(pairs), 'duplicate projection field')
    return d


def code(value):
    if value is NULL:
        return 'null'
    if value is ABSENT:
        return 'missing'
    if value is NON_TEXT:
        return 'nontext'
    require(type(value) is str, 'unsupported abstract input')
    return 'text' if value else 'empty'


def row(calls, expected, current, byte_equal):
    pkeys, pvals = zip(*expected)
    keys, vals = zip(*current)
    complete = all(type(v) is str for v in pvals + vals)
    prior, present = dict(expected), dict(current)
    by = []
    for key in calls:
        if pkeys.count(key) != 1 or keys.count(key) != 1 or type(present[key]) is not str:
            by.append('unknown')
        else:
            by.append('same' if prior[key] == present[key] else 'different')
    group = ('different' if 'different' in by else
             'same' if len(current) == len(calls) and all(v == 'same' for v in by) else 'unknown')
    return dict(counts=[len(calls),len(current)], byte_equal=byte_equal, ordered_keys_equal=keys==pkeys,
                value_classes=list(map(code,vals)),
                bag=('same' if Counter(pvals)==Counter(vals) else 'different') if complete else 'unknown',
                sequence=('same' if vals==pvals else 'different') if complete else 'unknown',
                group_by_key=group, by_key=by)


def ordinary(double=False):
    src = ((0,A),(1,B)) if double else ((0,A),)
    calls = tuple(k for k,_ in src)
    n, text = src[-1]
    versions = {'original':src, 'outer_equivalent':src, 'last_duplicate_ref':src+(src[-1],)}
    for name, val in [('empty',''),('missing',ABSENT),('null',NULL),('nontext',NON_TEXT),('add_lf',text+'\n')]:
        versions['last_'+name] = src[:-1]+((n,val),)
    return {name:row(calls,src,records,name=='original') for name,records in versions.items()}


def two_items():
    src = ((0,A),(1,B))
    eq = ((0,A),(1,A))
    variants = {'body_swap':((0,B),(1,A)), 'result_order_swap':((1,B),(0,A)),
                'reference_swap':((1,A),(0,B)), 'equal_body':eq, 'equal_body_swap':eq,
                'last_missing_first_lf':((0,A+'\n'),(1,ABSENT)),
                'last_nontext_first_lf':((0,A+'\n'),(1,NON_TEXT))}
    return {name:row((0,1),eq if name=='equal_body_swap' else src,recs,name=='equal_body_swap')
            for name,recs in variants.items()}


def anchor_worlds(anchors):
    worlds = [t for t in permutations((0,1)) if all(t[i]==j for i,j in anchors)]
    common = len(set.intersection(*(set(enumerate(t)) for t in worlds))) if worlds else None
    return {'worlds':len(worlds), 'forced_edges':common}


def build():
    cases = dict(zero=(), one=((0,0),), repeat_one=((0,0),(0,0)), two=((0,0),(1,1)), conflict=((0,0),(1,0)))
    return {'capture_files':24, 'slots':{k:ordinary(k=='Responses-2') for k in ('Chat-1','Chat-2','Responses-1','Responses-2')},
            'two_item_controls':two_items(),
            'producer_model':{'same_observation':True, 'mere_label_or_repeated_value_worlds':2,
                              'anchors':{k:anchor_worlds(v) for k,v in cases.items()}}}


def canon(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(',', ':'))


if __name__ == '__main__':
    actual = json.loads((HERE/'projection.json').read_text(encoding='utf-8'), object_pairs_hook=unique)
    require(canon(actual)==canon(build()), 'projection disagrees with finite abstract comparison')
    print('projection verified: 4 original shapes, 35 derived views, 5 closed origin-anchor cases')
