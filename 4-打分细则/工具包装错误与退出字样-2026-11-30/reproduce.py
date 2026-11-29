#!/usr/bin/env python3
"""Recount aggregate wrapper/text evidence; do not reconstruct raw logs."""
from collections import Counter
import json
from pathlib import Path

SUMMARY = {'count', 'cells', 'meta_n', 'typed_exit', 'bash_final', 'bash_markers'}
TOOLS = {'bash', 'edit', 'read', 'write', 'other'}
EXIT_DOMAINS = {'data', 'error', 'message', 'meta'}
EXIT_KEYS = {'exitCode', 'exit_code', 'exitStatus'}
FIELDS = {'A', 'B', 'E', 'E_B', 'T', 'alias', 'tool', 'last', 'markers', 'meta_obj',
          'typed_exit', 'same_tree', 'reframe_new_bytes'}


def need(state, msg):
    if not state:
        raise ValueError(msg)


def sum_slots(rows):
    values = {k: 0 for k in ('count', 'meta_n', 'bash_final', 'bash_markers')}
    cells = Counter()
    exits = {d: Counter() for d in EXIT_DOMAINS}
    for row in rows:
        need(row.keys() == SUMMARY, 'summary fields')
        for k in values:
            need(type(row[k]) is int and 0 <= row[k] <= row['count'], 'summary value type')
            values[k] += row[k]
        local = {}
        for cell, n in row['cells']:
            tool, e, b, text = cell
            need(tool in TOOLS and (e,b) in {('absent','false'), ('object','true')}, 'measured shape')
            need((tool == 'bash' and text in {'nonzero', 'none'})
                 or (tool != 'bash' and text == 'not_bash'), 'text shape')
            need(type(n) is int and n > 0 and tuple(cell) not in local, 'cell count')
            local[tuple(cell)] = n
        need(sum(local.values()) == row['count'], 'row sum')
        t = sum(v for k,v in local.items() if k[-1] == 'nonzero')
        need(t == row['bash_markers'] == row['bash_final'], 'observed marker count')
        cells.update(local)
        need(row['typed_exit'].keys() == EXIT_DOMAINS, 'typed positions')
        for d, counts in row['typed_exit'].items():
            need(counts.keys() == EXIT_KEYS and all(type(x) is int and 0 <= x <= row['count'] for x in counts.values()),
                 'typed keys')
            exits[d].update(counts)
    values['typed_exit'] = {k:dict(v) for k,v in exits.items()}
    values['cells'] = [[list(k),v] for k,v in sorted(cells.items())]
    return values


def conclude(e,b):
    if e == 'ill_typed' or b == 'invalid':
        return 'invalid'
    if e == 'object' and b == 'true':
        return 'both_positive'
    if e in {'absent','null'} and b == 'false':
        return 'no_object_declared_false'
    if e == 'object' and b == 'false':
        return 'conflict'
    return 'unpaired'


def alias(a,b):
    real = {x for x in (a,b) if x in {'false','true'}}
    if real == {'false','true'}:
        return 'conflict'
    if 'invalid' in (a,b):
        return 'invalid'
    return next(iter(real)) if real else 'unknown'


def variants(rows):
    need(set(rows) == {'exit','outer','unmarked'}, 'variant anchors')
    for anchor, r in rows.items():
        s = r['base']
        e,b,tool,text = {'exit':('absent','false','bash','nonzero'),
                         'outer':('object','true','edit','not_bash'),
                         'unmarked':('absent','false','bash','none')}[anchor]
        opp = 'false' if b == 'true' else 'true'
        suffix = {
            'base': {}, 'drop_b': {'B':'absent'}, 'int_b': {'B':'invalid'}, 'agree_a': {'A':b},
            'oppose_a': {'A':opp}, 'null_a': {'A':'null'}, 'drop_e': {'E':'absent'},
            'empty_e': {'E':'ill_typed'}, 'false_e': {'E':'ill_typed'},
            'drop_o': {'tool':'unbound','T':'unbound','last':None,'markers':None}, 'reframe': {},
            'across_blocks': {'T':'none','last':False,'markers':0} if tool == 'bash' else {},
            'nonfinal_tag': {'T':'nonzero','last':False,'markers':1} if tool == 'bash' else {},
            'append_crlf_zero': ({'T':'conflict','last':True,'markers':2} if text == 'nonzero' else
                                 {'T':'zero','last':True,'markers':1}) if tool == 'bash' else {},
        }
        need(r.keys() == suffix.keys(), 'variant names')
        for name, changes in suffix.items():
            v = r[name]
            need(v.keys() == FIELDS, 'variant fields')
            shape = {'A':'absent','E':e,'B':b,'tool':tool,'T':text,
                     'last':text == 'nonzero' if tool == 'bash' else None,
                     'markers':int(text == 'nonzero') if tool == 'bash' else None}
            shape.update(changes)
            need(all(type(v[k]) is type(x) and v[k] == x for k,x in shape.items()), 'variant structural comparison')
            need(v['meta_obj'] is False and v['typed_exit'] == {k:[] for k in EXIT_DOMAINS}, 'variant typed exit evidence')
            need(v['E_B'] == conclude(v['E'],v['B']) and v['alias'] == alias(v['A'],v['B']), 'variant axes')
            need(v['same_tree'] is (name in {'base','reframe'} or (name == 'drop_e' and e == 'absent'))
                 and v['reframe_new_bytes'] is (name == 'reframe'), 'variant representation')
        need(s == {**r['reframe'], 'reframe_new_bytes':False}, 'equivalent representation')
    return sum(map(len,rows.values()))


def verify(d):
    need(d.keys() == {'schema','artifact_paths','totals','slots','variants','hypotheses'}, 'document fields')
    need(d['schema'] == 'tool-return-envelopes-count-v1' and d['artifact_paths'] == 30 and len(d['slots']) == 15, 'metadata')
    totals = sum_slots(d['slots'])
    need(totals == d['totals'], 'aggregate mismatch')
    count = Counter()
    for (tool,e,b,t), n in totals['cells']:
        count[conclude(e,b)] += n
        count[t] += n
        count[tool] += n
    need(totals['count'] == 406 and totals['meta_n'] == 117 and count['both_positive'] == 3
         and count['no_object_declared_false'] == 403 and count['bash'] == 275
         and count['nonzero'] == 18 and count['none'] == 257 and count['not_bash'] == 131, 'headline exact')
    need(sum(x for keys in totals['typed_exit'].values() for x in keys.values()) == 0, 'typed exit not absent')
    need(d['hypotheses'] == [2,1], 'hypotheses bookkeeping')
    return {'slots':len(d['slots']),'results':totals['count'],'wrapper_double_positive':count['both_positive'],
            'wrapper_no_object_false':count['no_object_declared_false'],'bash':count['bash'],
            'bash_nonzero_text':count['nonzero'],'bash_no_marker':count['none'],
            'variants':variants(d['variants']),'real_exit':'unknown'}


if __name__ == '__main__':
    print(json.dumps(verify(json.loads(Path(__file__).with_name('projection.json').read_text(encoding='utf-8'))),
                     sort_keys=True, ensure_ascii=False))
