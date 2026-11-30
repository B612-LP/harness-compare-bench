#!/usr/bin/env python3
"""Fixed public projections and bounded, anonymous capture accounting; no products or live data."""
import argparse
import hashlib
import itertools as it
import json
import re
import subprocess
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from pathlib import Path

PIN = 'cd718bcf892cdf5477fbb642a222afa28aa7a68565d927dfc68463ff210f13e4'
BASE = 'bd79889fd2b8eb8124023cf3ef1ca3c5fc3705e8'
FAMILIES = 'AGDMORKB'
ENDS = ('n_ingress', 'n_dispatched', 'complete', 'lost_main', 'first_target', 'main_bytes_to_target')
OBSERVED = {'A': ('main', False, 100), 'B': ('title', False, 20), 'Z': ('main', True, 130)}
LOSS = {'P': None, 'T': ('title', False, 20), 'N80': ('main', False, 80), 'N140': ('main', False, 140),
        'Y80': ('main', True, 80), 'Y140': ('main', True, 140)}
FIXTURES = ((('A','B','Z'), (), ('A','B','Z')), (('A','x','B','Z'), ('P',), ('A','Z','B')),
            (('A','B','x','Z'), ('T',), ('A','x','Z','B')), (('A','B','x','Z'), ('Y80',), ('A','x','Z','B')),
            (('A','B','x','Z','y'), ('N80','Y140'), ('A','x','y','Z','B')),
            (('A','B','x','Z','y'), ('Y140','N80'), ('A','y','Z','x','B')))
READOUTS = ('', *tuple(FAMILIES), 'AG', 'AD', 'MR', 'MK', 'OK', 'ORKB')
HEX = re.compile(r'^[0-9a-f]{64}$')


def need(condition, text):
    if not condition:
        raise ValueError(text)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def pairs(items):
    result = {}
    for key, val in items:
        need(key not in result, 'duplicate JSON key')
        result[key] = val
    return result


def load(raw):
    def invalid(_):
        raise ValueError('non-finite JSON')
    return json.loads(raw.decode('utf-8'), object_pairs_hook=pairs, parse_constant=invalid)


def pinned(root, manifest):
    raw = manifest.read_bytes()
    need(sha(raw) == PIN, 'fixed manifest digest mismatch')
    m = load(raw)
    need(m['baseline'] == BASE and len(m['sources']) == 8, 'fixed source shape')
    def git(*args):
        return subprocess.check_output(('git', '--no-replace-objects', '-C', str(root), *args), timeout=12)
    blobs = {}
    for key, bind in m['sources'].items():
        ref = BASE + ':' + bind['path']
        oid = git('rev-parse', '--verify', ref).decode('ascii').strip()
        need(oid == bind['blob'], ('path/blob', key))
        raw = git('cat-file', 'blob', oid)
        need(sha(raw) == bind['sha256'], ('blob/SHA', key))
        blobs[key] = raw
    need(len({s['blob'] for s in m['sources'].values()}) == 8, 'not eight distinct objects')
    return blobs


def whole(values):
    return all(type(x) is int and x > 0 for x in values)


def historical(src):
    notes = {k: src[k].decode() for k in ('pos_note', 'failure_note', 'order_note', 'window_note', 'gate')}
    for k, anchors in (
        ('pos_note', ('计划外真实 DeepSeek 调用', '代理见 3 请求全部 HTTP 200', '请求数 3 = 2 loop + 1 辅助')),
        ('failure_note', ('16 个 r1 请求、16 个同序号采集 meta、固定第1响应', '最早后续主请求 | 请求 seq3')),
        ('order_note', ('代理先给采集序号再读请求体', '均排序 T/I/C', 'I/T 记录区间重叠', '15/15，另 1 标题')),
        ('window_note', ('23/23 全体摘要与长度匹配旧账', '17 主、6 标题', '没有同次独立本地 v4 账')),
        ('gate', ('G4 未知、G5 支持域', 'G6 联合歧义', '独立第二路上游捕获')),
    ):
        need(all(x in notes[k] for x in anchors), ('historical note anchors', k))
    pos = load(src['pos'])['capture']['requests']
    pos_seq = [x['seq'] for x in pos]
    kinds = [x['kind'] for x in pos]
    need(whole(pos_seq) and pos_seq == [1,2,3] and kinds == ['loop','auxiliary','loop'], 'positive roster')
    for x in pos:
        need(whole([x['request_bytes'], x['response_bytes']]) and all(HEX.fullmatch(x[k]) for k in ('request_sha256','response_sha256')) and type(x['upstream_status']) is int and x['upstream_status'] == 200, 'positive body')
    f = load(src['failure'])
    seq = defaultdict(list)
    for row in f['sources']:
        need(type(row['seq']) is int and row['seq'] >= 0 and whole([row['bytes']]) and HEX.fullmatch(row['sha256']), 'failure source shape')
        seq[row['kind']].append(row['seq'])
    target = f['observation']['binding']['history_request_seq']
    need(set(seq) == {'request','capture_meta','response','event_archive'} and f['observation']['unknown'] is None, 'failure closed scope')
    need(sorted(seq['request']) == sorted(seq['capture_meta']) == list(range(1,17)) and seq['response'] == [1] and seq['event_archive'] == [0] and type(target) is int and target == 3, 'failure roster')
    r = load(src['r38'])
    pk = [(x['req'], x['run']) for x in r['packets'] if x['ring'] == 'R38']
    need(whole([i for i,_ in pk]) and len(pk) == 23 and [i for i,_ in pk] == list(range(1,24)), 'R38 global roster')
    pool = dict(pk)
    runs = [(x['run'], x['ma'], x['title']) for x in r['runs'] if x['ring'] == 'R38']
    need(len(runs)==len({k for k,_,_ in runs})==6, 'R38 scope count')
    seen, shape = set(), []
    for k, main, title in runs:
        a = sorted(main + title)
        need(whole(a) and len(set(a)) == len(a) and not (seen & set(a)) and all(pool.get(i)==k for i in a) and len(title)==1 and len(main)>1, 'R38 partition')
        seen.update(a)
        full = list(range(a[0], a[-1]+1))
        missed = set(full)-set(main)
        shape.append([a[0], a[-1],len(main),len(title),int(a==full),len(missed & set(title)),len(missed-set(a))])
    shape.sort()
    need(seen == set(pool) and sum(row[2] for row in shape)==17 and sum(row[3] for row in shape)==6, 'R38 coverage')
    return {'fixed_paths':8,'fixed_git_objects':8,
            'positive':{'capture_seq':pos_seq,'roles':['I','T','C'],'request_bytes':[x['request_bytes'] for x in pos],
                        'body_pairs_declared':3,'http_200_declared':3,'post_read_and_response_end_order_reported':['T','I','C'],
                        'i_t_interval_overlap_reported':True,'earlier_unplanned_not_seen_by_proxy_other_phase':2,
                        'client_dispatch_denominator':None},
            'failure':{'request_ordinals':sorted(seq['request']),'same_ordinal_meta':sorted(seq['capture_meta']),
                       'response_objects_in_this_source_census':seq['response'],'selected_h_ordinal':target,
                       'later_statement_main_title':[15,1],'actual_other_responses':None,'client_dispatch_denominator':None},
            'r38':{'packet_global_ordinals':list(pool),'per_scope_columns':['first','last','main','title','complete_within_scope','main_gaps_occupied_by_title','span_gaps_not_this_scope'],
                   'per_scope':shape,'main_title':[17,6], 'same_run_independent_local_event_ledger_available':False,
                   'client_dispatch_denominator':None}}


@dataclass(frozen=True)
class World:
    allocation: tuple
    kinds: tuple
    send: tuple

    def content(self):
        return {**OBSERVED, **{a:LOSS[k] for a,k in zip('xy', self.kinds)}}

    def endpoint(self):
        body = self.content()
        lost = set(self.send)-OBSERVED.keys()
        volume = 0
        for a in self.send:
            role, target, size = body[a]
            if role == 'main':
                volume += size
            if target:
                return (len(self.allocation),len(self.send),not lost,any(body[i][0] == 'main' for i in lost),a,volume)
        raise ValueError('known Z missing')

    def view(self):
        body = self.content()
        lost = tuple(sorted(set(self.send)-OBSERVED.keys()))
        return (len(self.allocation),tuple(1+self.allocation.index(k) for k in 'ABZ'), len(self.send), lost,
                self.send,tuple((a, body[a][0]) for a in lost),tuple((a,body[a][1]) for a in lost),tuple((a,body[a][2]) for a in lost))

    def public(self):
        return [list(self.allocation),list(self.kinds),list(self.send)]


def generate():
    answer = []
    for count in range(3,6):
        for b,z in it.combinations(range(1,count), 2):
            remaining = iter('xy')
            a = ('A',)+tuple('B' if i==b else 'Z' if i==z else next(remaining) for i in range(1,count))
            for kinds in it.product(LOSS, repeat=count-3):
                sent = tuple(i for i in a[1:] if i not in 'xy' or kinds['xy'.index(i)] != 'P')
                for order in it.permutations(sent):
                    answer.append(World(a,kinds,('A',)+order))
    need(len(answer) == len(set(answer)), 'duplicate worlds')
    return tuple(answer)


def mask(text):
    return sum(1<<i for i,f in enumerate(FAMILIES) if f in text)


def describe(code):
    return ''.join(f for i,f in enumerate(FAMILIES) if code & 1<<i)


def support_for(code, view):
    return tuple(view[i] for i in range(len(FAMILIES)) if code & 1<<i)


def minimal(flags):
    return [describe(n) for n,flag in enumerate(flags) if flag and not any(flags[m] and n&m==m for m in range(n))]


def group_calc(worlds, fixtures):
    views = [w.view() for w in worlds]
    values = [w.endpoint() for w in worlds]
    targets = [worlds.index(case) for case in fixtures]
    wanted = {mask(x) for x in READOUTS}
    overall, fixed = [], [[] for _ in targets]
    for n in range(256):
        clusters = defaultdict(list)
        for i,view in enumerate(views):
            clusters[support_for(n,view)].append(i)
        identified_groups = [0]*7
        identified_worlds = [0]*7
        for inds in clusters.values():
            supports = [set(x) for x in zip(*(values[i] for i in inds))]
            flags = [len(s)==1 for s in supports]
            for j,flag in enumerate([*flags,all(flags)]):
                if flag:
                    identified_groups[j] += 1
                    identified_worlds[j] += len(inds)
        overall.append((len(clusters),identified_groups,identified_worlds))
        for f,i in enumerate(targets):
            inds = clusters[support_for(n,views[i])]
            axes = [sorted(set(x)) for x in zip(*(values[j] for j in inds))]
            fixed[f].append((len(inds),axes if n in wanted else [len(a) for a in axes]))
    global_min = [minimal([r[2][j]==len(worlds) for r in overall]) for j in range(7)]
    fixed_results = []
    for f,ref in enumerate(fixed):
        flags = [[(len(a)==1 if i in wanted else a==1) for a in r[1]] for i,r in enumerate(ref)]
        for x in flags:
            x.append(all(x))
        fixed_results.append({'fixture':'F'+str(f),'world':fixtures[f].public(),'actual':values[targets[f]],
                              'readouts':{describe(n):ref[n] for n in sorted(wanted)},
                              'minimal_masks':[minimal([x[j] for x in flags]) for j in range(7)]})
    return {'worlds':len(worlds),'worlds_by_ingress':sorted(Counter(v[0] for v in values).items()),
            'outcomes':list(ENDS),'mask_bits':FAMILIES,
            'mask_row':['number_of_groups','identified_groups_by_axis_plus_joint','identified_worlds_by_axis_plus_joint'],
            'mask_census':overall,'global_minimal_masks':global_min,'fixtures':fixed_results}


def make_record(family, value, **other):
    return dict({'family':family,'value':value,'scope':('root0','epoch0'),'boundary': 'ingress' if family in 'AG' else 'dispatch',
            'covered':True,'source_class':'outside_retained_projection','contract':'fixed-demo-v1'}, **{}) | other


def admitted(records):
    if len({r.get('family') for r in records}) != len(records):
        return None
    fields = {}
    for r in records:
        f = r.get('family')
        if (type(f) is not str or len(f)!=1 or f not in FAMILIES or r.get('scope')!=('root0','epoch0') or
            r.get('boundary')!=('ingress' if f in 'AG' else 'dispatch') or r.get('covered') is not True or
            r.get('source_class')!='outside_retained_projection' or r.get('contract')!='fixed-demo-v1'):
            return None
        v = r.get('value')
        if f in 'AD':
            ok = type(v) is int and 3 <= v <= 5
        elif f == 'G':
            ok = type(v) is tuple and len(v)==3 and all(type(x) is int for x in v) and v[0]==1 and 2<=v[1]<v[2]<=5
        elif f == 'O':
            ok = type(v) is tuple and 3<=len(v)<=5 and all(type(x) is str for x in v) and len(set(v))==len(v) and v[0]=='A' and set('ABZ')<=set(v)<=set('ABZxy')
        elif f == 'M':
            ok = type(v) is tuple and v in ((),('x',),('y',),('x','y'))
        else:
            ok = type(v) is tuple and all(type(x) is tuple and len(x)==2 and x[0] in ('x','y') for x in v)
            if ok:
                ks = tuple(a for a,b in v)
                ok = ks in ((),('x',),('y',),('x','y')) and all((type(b) is str and b in ('main','title')) if f=='R' else type(b) is bool if f=='K' else (type(b) is int and b in (20,80,140)) for a,b in v)
        if not ok:
            return None
        fields[FAMILIES.index(f)] = v
    return fields


def check_single(worlds, records):
    fields = admitted(records)
    if fields is None:
        return ('not_admitted',None)
    values = {w.endpoint() for w in worlds if all(w.view()[i]==v for i,v in fields.items())}
    if not values:
        return ('conflict',None)
    return ('supported', [sorted(s) for s in (set(x) for x in zip(*values))])


def mutations(worlds, fixtures):
    equal = lambda a,b,fam: support_for(mask(fam),a.view())==support_for(mask(fam),b.view())
    f0,f1,f2,f3,f4,f5=fixtures
    order = World(f3.allocation,f3.kinds,('A','Z','x','B'))
    same_length = World(f3.allocation,('N80',),f3.send)
    tail = World(('A','B','Z','x'),('Y80',),('A','x','Z','B'))
    pre_p = World(f3.allocation,('P',),('A','Z','B'))
    for w in (order,same_length,tail,pre_p):
        need(w in worlds, 'near-miss world outside support')
    ans = dict((k,v) for k,v in (
       ('known_three_have_local_archived_bodies',f0.endpoint()==(3,3,True,False,'Z',230)),
       ('allocation_without_dispatch',f1.endpoint()==(4,3,True,False,'Z',230)),
       ('identical_ingress_count_and_hole_no_dispatch_title_or_early_target',equal(pre_p,f2,'AG') and equal(f2,f3,'AG') and len({w.endpoint() for w in (pre_p,f2,f3)})==3),
       ('same_exact_dispatch_order_different_target_identity',equal(f2,f3,'AGDMO') and f2.endpoint()[4]!=f3.endpoint()[4]),
       ('same_target_by_id_different_dispatch_order',equal(f3,order,'AGDMRKB') and f3.endpoint()[4]!=order.endpoint()[4]),
       ('same_lengths_by_id_different_carry',equal(f3,same_length,'AGDMORB') and f3.endpoint()[4]!=same_length.endpoint()[4]),
       ('same_ingress_ordinals_hidden_tail_may_overtake',equal(f0,tail,'G') and f0.endpoint()[4]!=tail.endpoint()[4]),
       ('main_before_first_target_counts_and_later_excluded',f4.endpoint()[4:] == ('y',320) and f5.endpoint()[4:] == ('Z',310)),
       ('wrong_epoch_refused',check_single(worlds,[make_record('D',3,scope=('root0','epoch1'))])[0]=='not_admitted'),
       ('ingress_as_dispatch_refused',check_single(worlds,[make_record('D',3,boundary='ingress')])[0]=='not_admitted'),
       ('retention_copy_is_not_external',check_single(worlds,[make_record('O',f0.send,source_class='retained_projection')])[0]=='not_admitted'),
       ('partial_dispatch_witness_not_full',check_single(worlds,[make_record('M',(),covered=False)])[0]=='not_admitted'),
       ('duplicate_receipt_not_closed',check_single(worlds,[make_record('D',3),make_record('D',3)])[0]=='not_admitted'),
       ('numeric_coercion_refused',all(check_single(worlds,[make_record('D',x)])[0]=='not_admitted' for x in (3.0,'3',True))),
       ('independent_closed_but_incompatible',check_single(worlds,[make_record('D',3),make_record('M',('x',))])==('conflict',None)),
       ('positive_same_scope',check_single(worlds,[make_record('D',3)])[1][2]==[True])))
    need(all(ans.values()), ('control failures', [k for k,v in ans.items() if not v]))
    selected = {}
    for k,g in (('continuous_no_tail_bound',(1,2,3)),('one_ingress_gap',(1,3,4)),('same_allocation_as_title_and_earlier_carry',(1,2,4))):
        c=[w for w in worlds if w.view()[1]==g]
        selected[k]={'G':g,'world_count':len(c),'endpoints':[sorted(set(x)) for x in zip(*(w.endpoint() for w in c))]}
    return {'checks':ans,'selected_G_support':selected,
            'same_G_tail_pair':[f0.public(), tail.public()], 'same_OG_different_target_pair':[f2.public(),f3.public()],
            'same_routed_target_different_O_pair':[f3.public(),order.public()]}


def project(src):
    h=historical(src)
    worlds=generate()
    fixtures=tuple(World(*x) for x in FIXTURES)
    need(all(x in worlds for x in fixtures),'missing declared fixture')
    return {'schema':'capture-accounting-limited-v1','history':h,'finite':group_calc(worlds,fixtures),
            'controls':mutations(worlds,fixtures),'limits':{'archived_execution':False,'live_product_or_read_trial':False,
                'authoritative_historical_sender_inventory':None,'network_or_server_receipt':None,'historical_outcomes_changed':False}}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root',type=Path,default=Path('.'))
    parser.add_argument('--manifest',type=Path,default=Path(__file__).with_name('pins.json'))
    args=parser.parse_args()
    try:
        out=project(pinned(args.root,args.manifest))
    except (ValueError, OSError, KeyError, TypeError, IndexError, subprocess.SubprocessError) as e:
        print('projection refused: '+type(e).__name__+': '+str(e),file=sys.stderr)
        sys.exit(2)
    # Compact deterministic anonymous projection; all rows named by the bit index.
    print(json.dumps(out,ensure_ascii=False,sort_keys=True,separators=(',',':')))


if __name__=='__main__':
    main()
