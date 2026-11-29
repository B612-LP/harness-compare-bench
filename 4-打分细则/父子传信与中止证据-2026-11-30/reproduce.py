#!/usr/bin/env python3
"""Rebuild anchored coordination claims from fixed public evidence; no archived execution."""
import argparse
import ast
from collections import Counter, defaultdict
import copy
from hashlib import sha256
import itertools
import json
from pathlib import Path
import re
import subprocess

COMMIT = '208b395261a89eca830a1deb03abbb2c301aef4d'
PIN = '486a99cfd9d670dcc0fb97f560b82b619a50a3602ac6021171b18c43977190d1'
BASE = '3-表现现场/r1030-formal-a1'
REPS = '3-表现现场/r1031-variance-n3'
CASES = ('bird-ca-schools-15', 'dabstep-payments-10', 'exercism-py-6', 'lcb-recent-hard-4', 'tb-cargo-plan')
OPS = ('subagent', 'send_message', 'interrupt_agent')
ALLOWED = {'completed', 'aborted', 'timeout', 'error', 'cancelled', 'interrupted'}


def require(ok, label):
    if not ok:
        raise ValueError(label)


def one(xs, label):
    xs = list(xs)
    require(len(xs) == 1, label)
    return xs[0]


def text(v):
    return type(v) is str and bool(v)


def integer(v):
    return type(v) is int and v >= 0


def key_pairs(xs):
    result = {}
    for k, v in xs:
        require(k not in result, 'duplicate JSON field')
        result[k] = v
    return result


def bad_constant(_):
    raise ValueError('nonstandard JSON constant')


def decode(data):
    return json.loads(data, object_pairs_hook=key_pairs, parse_constant=bad_constant)


def same(a, b):
    def canon(v):
        return json.dumps(v, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')
    return canon(a) == canon(b)


def lines(data):
    result = [decode(x.decode('utf-8')) for x in data.removesuffix(b'\n').split(b'\n')]
    require(result and all(type(r) is dict for r in result), 'archive rows')
    return result


def pinned(root, manifest):
    blob = manifest.read_bytes()
    require(sha256(blob).hexdigest() == PIN, 'manifest digest')
    p = decode(blob.decode('utf-8'))
    require(p['commit'] == COMMIT and len(p['files']) == 39, 'manifest scope')
    def git(*args):
        return subprocess.check_output(['git', '-C', str(root), *args], timeout=8,
                                       env={'PATH':'/usr/bin:/bin:/opt/homebrew/bin', 'GIT_NO_REPLACE_OBJECTS':'1', 'GIT_NO_LAZY_FETCH':'1'})
    out, oids = {}, set()
    for r in p['files']:
        k, o = r['path'], r['oid']
        require(k.startswith('3-表现现场/') and k not in out and re.fullmatch('[0-9a-f]{40}', o), 'pinned path')
        require(git('ls-tree', '--full-tree', '-z', COMMIT, '--', k) == f'100644 blob {o}\t{k}\0'.encode(), 'pinned tree')
        b = git('cat-file', 'blob', o)
        require(sha256(b).hexdigest() == r['sha256'] and len(b) == r['bytes'], 'pinned blob')
        out[k] = b
        oids.add(o)
    require(len(oids) == 39, 'pinned origin census')
    return out


def slot(case, rep):
    return BASE + f'/runs/dsh__{case}' if rep == 1 else REPS + f'/dsh/runs/dsh__{case}__r{rep}'


def load_d(src, case, rep):
    s = slot(case, rep)
    p = decode(src[s + '/agent-session/privacy-provenance.json'].decode())
    q = s + '/agent-session/session.public-derived.jsonl.zstd'
    z = src[q]
    require(p['status'] == 'privacy-derived-not-original' and p['derived_relative_filename'] == q and p['derived_bytes'] == len(z) and p['derived_sha256'] == sha256(z).hexdigest(), 'privacy derivative binding')
    raw = subprocess.check_output(['zstd', '-qdc', '--memory=64MB'], input=z, timeout=8)
    require(len(raw) < 8_000_000, 'decompressed bound')
    result = lines(raw)
    require(len(result) == p['verification']['event_count_derived'], 'declared derivative count')
    for i, r in enumerate(result[1:]):
        require(integer(r.get('seq')) and r['seq'] == i, 'durable sequence')
    return result, p


def reasons(v):
    k = v.get('kind') if type(v) is dict else v
    k = k if type(k) is str and k in ALLOWED else 'unknown'
    sub = v.get('reason') if type(v) is dict else None
    label = sub.get('kind') if type(sub) is dict else None
    if k != 'aborted':
        return k, 'outside'
    return k, 'parent' if label == 'parent' else 'other' if text(label) else 'missing_or_untyped'


def trace_scope(rows, *, stream=False):
    root = step = None
    roots, steps, place, within = {}, {}, {}, {}
    kindmap = {'turn_start':'turn/start', 'turn_end':'turn/end', 'step_start':'step/start', 'step_end':'step/end'}
    for i, r in enumerate(rows[1:], 1):
        if stream:
            t = kindmap.get(r.get('phase'), '') if r.get('type') == 'status' else ''
            d = r
        else:
            t, d = r.get('type'), r.get('data',{})
        place[i], within[i] = root, step
        if t not in kindmap.values():
            continue
        u = d.get('turn')
        require(integer(u) and u > 0, 'turn key type')
        if t == 'turn/start':
            require(root is None and step is None and u not in roots, 'root alternation')
            root = u
            roots[u] = {'start':i, 'steps':0}
        elif t == 'turn/end':
            require(root == u and step is None, 'root close binding')
            roots[u].update(end=i, reason=reasons(d.get('reason')))
            root = None
        else:
            s = d.get('step')
            require(integer(s) and root == u, 'step key type or domain')
            k = (u,s)
            if t == 'step/start':
                require(step is None and k not in steps, 'step alternation')
                step = k
                steps[k] = [i]
                roots[u]['steps'] += 1
            else:
                require(step == k, 'step close binding')
                steps[k].append(i)
                step = None
    require(roots and root is None and step is None, 'open brackets')
    return roots, place, within


def d_header(rows):
    h = one((x for x in rows if x.get('type') == 'session'), 'durable header census')
    require(h is rows[0] and integer(h.get('version')) and h['version'] == 4 and text(h.get('id')) and text(h.get('cwd')), 'durable header shape')
    return h


def parent_claim(h):
    v, depth = h.get('parentSession'), h.get('delegationDepth')
    if text(v) and v != h['id'] and integer(depth) and depth > 0:
        return 'declared_parent'
    if v is None and integer(depth) and depth == 0:
        return 'none_declared'
    return 'unknown'


def content_texts(message):
    xs = message.get('content')
    if type(xs) is not list or not xs or not all(type(x) is dict and x.get('type') == 'text' and text(x.get('text')) for x in xs):
        return None
    return [x['text'] for x in xs]


def local_inputs(rows, roots, place, within):
    h = d_header(rows)
    queues = defaultdict(list)
    enqueue, remove = defaultdict(list), defaultdict(list)
    visible = []
    for i, r in enumerate(rows[1:],1):
        t, d = r['type'], r.get('data',{})
        if t == 'agent/inbox/spliced':
            tgt = d.get('target')
            start, n, xs = d.get('start'), d.get('removedCount',0), d.get('inserted',[])
            require(text(tgt) and integer(start) and integer(n) and type(xs) is list, 'inbox splice shape')
            q = queues[tgt]
            require(start+n <= len(q), 'inbox splice bounds')
            for j, x in q[start:start+n]:
                if n == 1 and not xs and text(x.get('id')):
                    remove[x['id']].append((i,j,x))
            require(all(type(x) is dict for x in xs), 'inbox item shape')
            for x in xs:
                if text(x.get('id')):
                    enqueue[x['id']].append((i,x,len(xs)==1 and n==0))
            q[start:start+n] = [(i,x) for x in xs]
        elif t == 'user/message' and d.get('source',{}).get('kind') == 'agent-message':
            visible.append((i,d))
    msg_counts = Counter(d.get('id') for _,d in visible if text(d.get('id')))
    matches, summary = [], []
    for i,d in visible:
        mid,sender = d.get('id'),d['source'].get('senderSessionId')
        known_parent = parent_claim(h) == 'declared_parent' and sender == h.get('parentSession')
        ip,rp = enqueue.get(mid,[]), remove.get(mid,[])
        w = within[i]
        serialized = content_texts(d)
        candidate = len(ip) == len(rp) == 1 and msg_counts[mid] == 1 and d.get('role') == 'user' and serialized is not None
        good = bool(candidate and ip[0][2] and rp[0][1] == ip[0][0] and ip[0][0] < rp[0][0] < i and same(ip[0][1],d) and same(rp[0][2],d))
        # Removal occurs at the edge before step/start; assign local use by its actual message bracket.
        pos = ip[0][0] if good else None
        binding = 'unknown'
        if good and w and place[i] == w[0] and place[rp[0][0]] == w[0] and (place[pos] is None or place[pos] == w[0]):
            order = list(roots).index(w[0])+1
            if place[pos] == w[0]:
                binding = 'same_root'
            elif order > 1 and roots[list(roots)[order-2]]['end'] < pos < roots[w[0]]['start']:
                binding = 'between_roots'
            else:
                binding = 'before_root'
            if known_parent:
                matches.append(dict(index=i, inbox=pos, root=order, blocks=serialized, sender=sender))
        summary.append(dict(sender_parent=known_parent, exact_splice=good, position=binding,
                            root=list(roots).index(w[0])+1 if w and w[0] in roots else None))
    return matches, summary


def stream_header(rows):
    h = one((x for x in rows if x.get('type')=='session'), 'stream header census')
    require(h is rows[0] and text(h.get('sessionId')) and text(h.get('cwd')), 'stream header shape')
    return h


def stream_relation(h, s, workspace):
    match = h['cwd'] == s['cwd'] == workspace
    if not match:
        return 'wrong_workdir'
    if s['sessionId'] == h['id']:
        return 'same_declared_session'
    if parent_claim(h) == 'declared_parent' and s['sessionId'] == h['parentSession']:
        return 'declared_parent'
    return 'different_unbound_session'


def select_calls(rows, within, names, *, stream=False):
    calls, results = defaultdict(list), defaultdict(list)
    for i,r in enumerate(rows[1:],1):
        d = r if stream else r.get('data',{})
        if r['type'] == ('tool_call' if stream else 'tool/call'):
            calls[d.get('callId')].append((i,d))
        elif r['type'] == ('tool_result' if stream else 'tool/result'):
            if stream or r.get('surfaceOp') in (None, 'append'):
                m = d if stream else d.get('message',{})
                results[m.get('callId' if stream else 'toolCallId')].append((i,m,d))
    selected = []
    for k, c in calls.items():
        for ci,d in c:
            name = d.get('tool' if stream else 'name')
            if name not in names:
                continue
            out = results.get(k,[])
            ok = text(k) and len(out) == len(c) == 1 and within[ci] is not None
            if ok:
                ri,m,r = out[0]
                w = within[ci]
                ok = ci < ri and within[ri] == w and (stream or ((d.get('turn'),d.get('step')) == (r.get('turn'),r.get('step')) == w and all(integer(y) for y in (d.get('turn'),d.get('step'),r.get('turn'),r.get('step')))))
            a = d.get('input' if stream else 'arguments')
            if not stream and type(a) is str:
                a = decode(a)
            ok = bool(ok and type(a) is dict)
            body = m.get('result') if stream and ok else None
            if not stream and ok:
                ts = content_texts(m)
                body = ts[0] if ts and len(ts)==1 and m.get('role')=='tool' else None
            success = ok and (m.get('status')=='completed' if stream else m.get('isError') is False)
            selected.append(dict(idx=ci, out=ri if ok else None, where=within[ci], name=name, key=k,
                                 args=a, body=body, bound=ok, ok=success))
    return sorted(selected,key=lambda p:p['idx'])


def with_receipt(q, endpoint, name):
    tmpl = {'subagent':'started subagent ', 'send_message':'message delivered to agent ', 'interrupt_agent':'interrupt requested for agent '}
    return bool(q['ok'] and q['name']==name and q['body']==tmpl[name]+endpoint and (name=='subagent' or q['args'].get('agent_id')==endpoint))


def pairing(sends, inbox, child, par):
    mask=[]
    for t in sends:
        msg = t['args'].get('message') if type(t['args']) is dict else None
        mask.append([bool(with_receipt(t,child,'send_message') and u['sender']==par and text(msg) and sum(msg.encode('utf-8')==v.encode('utf-8') for v in u['blocks'])==1) for u in inbox])
    covers=[]
    if len(sends)==len(inbox):
        covers=[list(a) for a in itertools.permutations(range(len(inbox))) if all(mask[i][j] for i,j in enumerate(a))]
    return dict(matrix=mask, full_matchings=len(covers), selected=covers[0] if len(covers)==1 else None)


def orders():
    p = ('s1','d1','x','k','s2','d2')
    c = ('i1','u1','a','i2','u2','b','e')
    pools = defaultdict(list)
    for inds in itertools.combinations(range(13),6):
        ip,ic=iter(p),iter(c)
        seq=tuple(next(ip) if j in inds else next(ic) for j in range(13))
        loc={v:i for i,v in enumerate(seq)}
        if loc['s1']<loc['i1'] and loc['s2']<loc['i2']:
            pools['conditional_pair'].append(seq)
            if loc['x']<loc['a']:
                pools['assuming_interrupt_before_end'].append(seq)
    axes=(('x','a'),('k','a'),('s2','a'),('d1','i1'),('d2','i2'),('d2','b'))
    out={}
    for name, lab in pools.items():
        v={}
        for l,r in axes:
            yes=[s for s in lab if s.index(l)<s.index(r)]
            no=[s for s in lab if s.index(r)<s.index(l)]
            v[f'{l}_before_{r}']=[len(yes),len(no)]
        out[name]=dict(worlds=len(lab),axes=v)
    base=pools['conditional_pair']
    out['opposite_x_a_witnesses']=[next(list(s) for s in base if (s.index('x')<s.index('a')) is q) for q in (True,False)]
    return out


def static_projection(blob):
    f = one((x for x in ast.parse(blob.decode('utf-8')).body if isinstance(x,ast.FunctionDef) and x.name=='rebuild_full_stream'), 'fixed projection function')
    k = one((x for x in ast.walk(f) if isinstance(x,ast.Dict) and any(isinstance(v,ast.Constant) and v.value=='turn_end' for v in x.values)), 'projected end carrier')
    val = next((v for n,v in zip(k.keys,k.values) if isinstance(n,ast.Constant) and n.value=='reason'),None)
    require(val is not None, 'projected reason')
    want = ast.parse('(d.get("reason") or {}).get("kind")',mode='eval').body
    return ast.dump(want)==ast.dump(val)


def rec_stream(rows, d, ds, w):
    h=stream_header(rows)
    roots,_,steps=trace_scope(rows,stream=True)
    rel=stream_relation(d,h,w)
    shape=lambda r:[(k,v['reason'][0]) for k,v in r.items()]
    return dict(relation=rel, roots=[v['reason'][0] for v in roots.values()], outer_same=shape(roots)==shape(ds) if rel=='same_declared_session' else None,
                aborted_inner=[v['reason'][1] for v in roots.values() if v['reason'][0]=='aborted'],
                status_timestamps=sum(any(k in q for k in ('time','timestamp','ts')) for q in rows if q['type']=='status')),steps


def raw_inbound_view(rows, message):
    exact=0
    for row in rows:
        # Fixed terminal shape has no inbound-message row. Text in any carrier is only a lexical probe.
        def fields(a):
            if type(a) is str:
                yield a
            elif type(a) is list:
                for x in a: yield from fields(x)
            elif type(a) is dict:
                for x in a.values(): yield from fields(x)
        exact += bool(message and any(message in x for x in fields(row)))
    return dict(typed_inbound_rows=sum(r['type'] in ('user/message','agent/inbox/spliced') for r in rows), whole_text_rows=exact, eligible_inbound=None)


def coordination(rows, h, ins, roots, steps_d, r, f, w, rs, fs):
    p, child = h['parentSession'], h['id']
    require(stream_relation(h,stream_header(r),w)=='declared_parent' and stream_relation(h,stream_header(f),w)=='same_declared_session','opposite stream identities')
    selected=select_calls(r,rs,OPS+('list_agents',),stream=True)
    spawn=one((q for q in selected if q['name']=='subagent'),'spawn census')
    sent=[q for q in selected if q['name']=='send_message']
    interrupt=one((q for q in selected if q['name']=='interrupt_agent'),'interrupt census')
    require(len(sent)==len(ins)==2 and len(roots)==2, 'coordination comparison shape')
    opening=one((q['data'] for q in rows if q['type']=='user/message' and q['data'].get('source',{}).get('kind')=='user'),'child opening')
    pt=spawn['args'].get('prompt') if type(spawn['args']) is dict else None
    pt_mask=[bool(text(pt) and pt.encode()==v.encode()) for v in (content_texts(opening) or [])]
    forward=pairing(sent,ins,child,p)
    op_seq=[sent[0]['idx'],sent[0]['out'],interrupt['idx'],interrupt['out'],sent[1]['idx'],sent[1]['out']]
    end1,end2=(x['end'] for x in roots.values())
    reverse=one(select_calls(rows,steps_d,('send_message',)),'reverse census')
    fv=one(select_calls(f,fs,('send_message',),stream=True),'rebuilt reverse census')
    matched_reverse=bool(with_receipt(reverse,p,'send_message') and with_receipt(fv,p,'send_message') and reverse['key']==fv['key'] and reverse['where']==fv['where'] and same(reverse['args'],fv['args']) and reverse['body']==fv['body'])
    cseq=[ins[0]['inbox'],ins[0]['index'],end1,ins[1]['inbox'],ins[1]['index'],reverse['idx'],end2]
    can_order=all(integer(i) for i in op_seq) and op_seq==sorted(set(op_seq)) and cseq==sorted(set(cseq)) and forward['selected']==[0,1] and with_receipt(interrupt,child,'interrupt_agent') and matched_reverse
    require(can_order, 'poset source edges not admitted')
    msg=reverse['args']['message']
    observation=raw_inbound_view(r,msg)
    # Presence in a roster is neither a send acknowledgment nor inbound content.
    rosters=[]
    for q in selected:
        if q['name']=='list_agents' and q['ok'] and type(q['body']) is str and child in q['body']:
            status=[k for k in ('running','inactive') if re.search(r'\b'+k+r'\b',q['body'])]
            rosters.append(status[0] if len(status)==1 else 'other_or_unknown')
    metrics=dict(spawn_receipt=with_receipt(spawn,child,'subagent'), spawn_prompt_blocks=pt_mask,
                 parent_sends=forward, parent_send_receipts=[with_receipt(q,child,'send_message') for q in sent],
                 interrupt_request_receipt=with_receipt(interrupt,child,'interrupt_agent'),
                 child_reverse_receipt=with_receipt(reverse,p,'send_message'), reconstructed_reverse_match=matched_reverse,
                 parent_inbound=observation, roster_states=rosters, order_support=can_order)
    internal=(sent, ins, child, p, msg)
    return metrics,internal


def controls(d, r, w, relation, ref):
    sends,inbox,child,par,reverse = ref
    altered=copy.deepcopy(inbox); altered[0]['sender']='alien'
    swapped=copy.deepcopy(sends); swapped[0]['args']['agent_id']='alien'
    cloned=copy.deepcopy(inbox); cloned[1]['blocks']=cloned[0]['blocks']
    news=copy.deepcopy(sends); news[1]['args']['message']=news[0]['args']['message']
    pd=d_header(d); pr=stream_header(r); e=copy.deepcopy(d)
    roots, place, within=trace_scope(e)
    loc=inbox[1]['index']; before=dict(within); before[loc]=(1,inbox[0]['index'])
    fake=copy.deepcopy(r); fake.append({'type':'final','text':reverse})
    removed_inner=reasons({'kind':'aborted'})
    return dict(
        wrong_sender=pairing(sends,altered,child,par)['full_matchings']==0,
        wrong_target=pairing(swapped,inbox,child,par)['full_matchings']==0,
        duplicate_message_ambiguity=pairing(news,cloned,child,par)['full_matchings']==2,
        wrong_root_not_anchored=len(local_inputs(e,roots,place,before)[0])==1,
        lost_inner_reason=removed_inner==('aborted','missing_or_untyped'),
        final_text_is_not_an_inbox=raw_inbound_view(fake,reverse)==dict(typed_inbound_rows=0,whole_text_rows=1,eligible_inbound=None),
        real_declared_parent=relation=='declared_parent',
        only_id_conflict=stream_relation(pd,dict(pr,sessionId='alien'),w)=='different_unbound_session',
        only_workdir_conflict=stream_relation(pd,dict(pr,cwd='alien'),w)=='wrong_workdir')


def run(root, manifest):
    src=pinned(root,manifest)
    census,dab,saved=[],[],{}
    reg=decode(src[BASE+'/formal-a1-events.json'].decode())['events']
    for rep in (1,2,3):
        for ix,case in enumerate(CASES,1):
            rows,privacy=load_d(src,case,rep)
            h=d_header(rows); roots,place,wed=trace_scope(rows)
            current=dict(case=f'Q{ix}',rep=rep,parent_claim=parent_claim(h),root_reasons=[list(x['reason']) for x in roots.values()])
            census.append(current)
            if ix!=2: continue
            s=slot(case,rep); meta=decode(src[s+'/meta.json'].decode()); w=meta['workspace']
            require(meta['product']=='dsh' and meta['form']=='cli' and meta['case']==case and h['cwd']==w,'DABstep full slot')
            if rep==1:
                event=one((z for z in reg if z.get('case_id')==case and z.get('product')=='dsh' and z.get('category')=='product_run'),'formal entry')
                src_ref=one((z for z in event['sources'] if z['path']==privacy['original_relative_filename']),'declared original registered')
                require(meta['batch']=='r1030-formal-a1' and event['identity']['value']['run_id']==meta['run_id'] and src_ref['sha256']==privacy['original_sha256'],'declared original summary mismatch')
            else:
                require(meta['batch']=='r1031-variance-n3' and meta['rep']==str(rep) and meta['event_id']==f'var-n3-dsh-{case}-r{rep}', 'repeat slot key')
            ins, info=local_inputs(rows,roots,place,wed)
            v=dict(rep=rep,inbound=info,raw=None,reconstructed=None)
            if rep>1:
                raw=lines(src[s+'/agent.jsonl']); rebuilt=lines(src[s+'/agent.jsonl.full']);
                v['raw'],rs=rec_stream(raw,h,roots,w); v['reconstructed'],fs=rec_stream(rebuilt,h,roots,w)
                if rep==3:
                    met, context=coordination(rows,h,ins,roots,wed,raw,rebuilt,w,rs,fs)
                    saved={'coord':met,'controls':controls(rows,raw,w,v['raw']['relation'],context)}
            dab.append(v)
    require(len(census)==15 and len(dab)==3 and all(saved['controls'].values()), 'frozen validation')
    return dict(paths=len(src), objects=39, durable=census, dabstep=dab, coordination=saved['coord'],
                controls=saved['controls'], partial_order=orders(),
                static_rebuild_strips_abort_subreason=static_projection(src[REPS+'/tools-dsh/lab.py']))


if __name__ == '__main__':
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('--root',type=Path,required=True)
    a.add_argument('--pins',type=Path,default=Path(__file__).with_name('pins.json'))
    args=a.parse_args()
    print(json.dumps(run(args.root,args.pins),ensure_ascii=False,sort_keys=True,indent=2))
