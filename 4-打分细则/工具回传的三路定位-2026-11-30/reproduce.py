#!/usr/bin/env python3
"""Check the anonymous result projection, not the underlying archives."""
import json
from pathlib import Path
import sys


SINGLES = {'drop_o', 'drop_m', 'drop_n', 'change_n_kind', 'drop_declaration', 'change_declaration_name', 'change_declaration_type', 'self_o', 'legal_reformat'}
WITHIN = {'other_o', 'other_m_only', 'other_mn', 'other_all', 'other_o_m_absent'}
ACROSS = {'cross_o', 'cross_mn'}
CENSUS = ('events', 'roots', 'calls', 'results', 'declarations', 'calls_with_outer_source_field', 'full', 'step_with_tools', 'step_one_to_one')
AXES = {'apt', 'missing', 'invalid', 'ambiguous', 'opaque'}
DEC = {'same', 'different', 'missing', 'ambiguous', 'not_addressed'}
FLAG = {'full', 'two_vote', 'step_one_to_one'}
COUNT = {'step_duplicate_targets', 'step_unassigned'}


def require(condition, description):
    if not condition:
        raise ValueError(description)


def whole(v):
    return type(v) is int and v >= 0


def row(v):
    require(set(v) == FLAG | COUNT | {'axes', 'declaration', 'joint', 'same_position_pairs'}, 'variant fields')
    require(len(v['axes']) == 3 and all(s in AXES for s in v['axes']) and v['declaration'] in DEC, 'three axes and declaration')
    require(all(type(v[k]) is bool for k in FLAG) and all(whole(v[k]) for k in COUNT), 'flag or count type')
    ps = v['same_position_pairs']
    require(len(ps) == 3, 'three pair entries')
    for (i, j), value in zip(((0, 1), (0, 2), (1, 2)), ps):
        expected = v['axes'][i] == v['axes'][j] == 'apt'
        require(type(value) is bool if expected else value is None, 'only admitted positions are compared')
    require(ps.count(True) != 2, 'equality transitivity')
    j = 'conflict' if False in ps else 'joint' if ps == [True] * 3 else 'invalid' if 'invalid' in v['axes'] else 'held'
    require(v['joint'] == j and v['two_vote'] is (True in ps), 'joint compared with two-vote')
    require(v['full'] is (j == 'joint' and v['declaration'] == 'same'), 'declaration kept separate')
    require(v['step_one_to_one'] is (j == 'joint' and not any(v[k] for k in COUNT)), 'whole-step predicate in fixed one-result controls')
    return int(v['two_vote'] and j != 'joint')


def verify(p):
    require(set(p) == {'schema', 'paths', 'cases', 'within', 'across'}, 'top-level shape')
    require(p['schema'] == 1 and p['paths'] == 50 and len(p['cases']) == 15, 'fixed manifest size')
    c134 = {k: 0 for k in CENSUS}
    bad = []
    non = 0
    for i, v in enumerate(p['cases']):
        require(set(v) == {'rep', 'case', 'counts', 'variants'}, 'slot fields')
        require((v['rep'], v['case']) == (i//5+1, i%5+1), 'one anonymous coordinate per slot')
        c = v['counts']
        require(set(c) == set(CENSUS) and all(whole(n) for n in c.values()), 'integer baseline census')
        require(c['calls'] == c['results'] == c['declarations'] == c['full'] and c['step_with_tools'] == c['step_one_to_one'] and c['calls_with_outer_source_field'] == 0, 'baseline evidence coverage')
        for k in CENSUS:
            c134[k] += c[k]
        if c['roots'] != 1:
            require(c['roots'] == 2, 'fixed multi-root shape')
            bad.append((v['rep'], v['case']))
        variants = v['variants']
        require(set(variants) == SINGLES, 'all nine single changes')
        non += sum(map(row, variants.values()))
        require(variants['legal_reformat']['full'] and variants['drop_declaration']['joint'] == 'joint' and not variants['drop_declaration']['full'], 'legal equivalence and declaration loss controls')
        require(all(variants[x]['joint'] == 'held' for x in ('drop_o', 'drop_m', 'drop_n')), 'missing reference is retained as unknown')
        require(all(variants[x]['joint'] == 'invalid' for x in ('self_o', 'change_n_kind')), 'wrong references and labels are not missing references')
    w, a = p['within'], p['across']
    require(set(w) == {'rep', 'case', 'variants'} and (w['rep'], w['case']) == (1, 1) and set(w['variants']) == WITHIN, 'within-step controls')
    require(set(a) == {'rep', 'case', 'root_totals', 'variants'} and bad == [(a['rep'], a['case'])] == [(3, 2)] and set(a['variants']) == ACROSS, 'cross-root controls')
    require(a['root_totals'] == [{'steps': 21, 'calls': 25, 'results': 25}, {'steps': 2, 'calls': 1, 'results': 1}], 'root coverage')
    require(p['cases'][11]['counts']['calls'] == sum(r['calls'] for r in a['root_totals']), 'same multi-root slot')
    wb, ab = [sum(map(row, x['variants'].values())) for x in (w, a)]
    local = w['variants']['other_all']
    require(local['full'] and not local['step_one_to_one'] and local['step_duplicate_targets'] == local['step_unassigned'] == 1, 'local success is not a global bijection')
    require(w['variants']['other_o_m_absent']['joint'] == 'conflict', 'third missing axis cannot hide conflict')
    require(a['variants']['cross_o']['axes'] == ['invalid', 'apt', 'apt'] and a['variants']['cross_mn']['axes'] == ['apt', 'invalid', 'invalid'], 'root-local qualification')
    require(c134 == dict(zip(CENSUS, (2379, 16, 406, 406, 406, 0, 406, 310, 310))) and (non, wb, ab) == (75, 3, 1), 'fixed totals')
    return {'basis': c134, 'controls': [135, 5, 2], 'two_vote_but_not_joint': [non, wb, ab], 'total_counterexamples': non+wb+ab}


if __name__ == '__main__':
    p = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).with_name('projection.json')
    print(json.dumps(verify(json.loads(p.read_bytes())), sort_keys=True))
