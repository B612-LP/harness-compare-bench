#!/usr/bin/env python3
"""Recompute a registered anonymous choice matrix; does not parse original SSE or H."""
import argparse
import json
from pathlib import Path

CLOSED_SAME = ('closed', True, True)
CLOSED_ARG = ('closed', True, False)
CLOSED_OTHER = ('closed', False, False)
INVALID = ('invalid', None, None)
OPEN = ('open', None, None)
ONE = {0: CLOSED_SAME}
TWO = {0: CLOSED_SAME, 1: CLOSED_SAME}


def need(ok, label):
    if not ok:
        raise ValueError(label)


def evaluate(branches, expected, sentinel, same_bytes):
    scope = 'invalid_envelope'
    result = dict(historic_bytes=same_bytes, expected_count=None if expected is None else len(expected),
                  envelope='invalid', sentinel=sentinel, observed=None, states=None, keys=None,
                  matches=None, unresolved=None, scope=scope, comparison='unknown')
    if branches is None:
        return result
    actual = set(branches)
    missing = set() if expected is None else expected - actual
    extra = set() if expected is None else actual - expected
    states = {state:sum(x[0] == state for x in branches.values()) for state in ('closed','open','invalid')}
    keys = sum(x[1] is True for x in branches.values())
    matches = sum(x[2] is True for x in branches.values())
    unresolved = states['open'] + states['invalid'] + len(missing)
    if expected is None:
        scope = 'unknown_expected'
    elif missing and extra:
        scope = 'scope_mismatch'
    elif missing:
        scope = 'missing_expected'
    elif extra:
        scope = 'unexpected_scope'
    elif unresolved:
        scope = 'open_choice'
    elif not sentinel:
        scope = 'open_stream'
    else:
        scope = 'complete'
    comparison = ('none', 'unique', 'multiple')[min(matches,2)] if scope == 'complete' else 'unknown'
    result.update(envelope='closed' if sentinel else 'no_sentinel', observed=len(branches), states=states,
                  keys=keys, matches=matches, unresolved=unresolved, scope=scope, comparison=comparison)
    return result


def variables():
    spec = {
        'assume_one':(ONE,{0},True,True), 'missing_second':(ONE,{0,1},True,True),
        'scope_mismatch':(ONE,{1},True,True), 'same_both':(TWO,{0,1},True,False),
        'same_key_other_args':({0:CLOSED_SAME,1:CLOSED_ARG},{0,1},True,False),
        'distinct_key':({0:CLOSED_SAME,1:CLOSED_OTHER},{0,1},True,False),
        'extra_second':(TWO,{0},True,False),
        'open_second':({0:CLOSED_SAME,1:OPEN},{0,1},True,False),
        'bad_args_second':({0:CLOSED_SAME,1:INVALID},{0,1},True,False),
        'late_second':({0:CLOSED_SAME,1:INVALID},{0,1},True,False),
        'duplicate_index':(None,{0,1},True,False), 'bad_index':(None,{0,1},True,False),
        'no_sentinel':(TWO,{0,1},False,False), 'legal_reframe':(TWO,{0,1},True,False),
    }
    return {k:evaluate(*values) for k,values in spec.items()}


def verify(doc):
    need(set(doc) == {'schema','slots'} and doc['schema'] == 'chat-choice-fixed-1','projection envelope')
    need(type(doc['slots']) is list and len(doc['slots']) == 2,'slots')
    base = evaluate(ONE,None,True,True)
    expect = variables()
    accepted = 0
    for item in doc['slots']:
        need(set(item)=={'derived','files','latent','original','request_n_present'},'slot shape')
        need(type(item['files']) is int and item['files']==7 and item['request_n_present'] is False,'fixed original scope')
        for k,r in [('original',item['original']),*item['derived'].items()]:
            target = base if k=='original' else expect[k]
            need(type(r) is dict and set(r)==set(target),'shape: '+k)
            for field,value in target.items():
                need(type(r[field]) is type(value) and r[field]==value,'recount: '+k+' / '+field)
                if type(value) is dict:
                    need(all(type(x) is int for x in r[field].values()),'branch count type')
        need(set(item['derived'])==set(expect),'variant coverage')
        ctrl=item['latent']
        good={'same_h_bytes','same_observation_bytes','same_h_projection','distinct_choices'}
        need(set(ctrl)==good|{'candidate_count'} and all(ctrl[k] is True for k in good) and
             type(ctrl['candidate_count']) is int and ctrl['candidate_count']==item['derived']['same_both']['matches'] == 2,
             'same observation witness projection')
        accepted += 1
    return {'fixed_source_files':sum(x['files'] for x in doc['slots']), 'originals':accepted,
            'anonymous_derivatives':accepted*len(expect),'one_compatible_observed_but_expected_unknown':accepted,
            'two_compatible_same_observation_worlds':accepted,
            'raw_reprojection':False,'actual_choice_adjudicated':False}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('projection',type=Path,nargs='?',default=Path(__file__).with_name('projection.json'))
    a=p.parse_args()
    print(json.dumps(verify(json.loads(a.projection.read_bytes())),indent=2,sort_keys=True))


if __name__=='__main__':
    main()
