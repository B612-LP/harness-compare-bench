#!/usr/bin/env python3
"""Join fixed public positional witnesses to archived outer result times. No historical commands run."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

BASE = '3-表现现场/r1030-formal-a1'
POS = '4-打分细则/正式输入登记与可见位置-2026-11-30'
RWIN = '4-打分细则/正式根窗的日期标签与归属-2026-11-30/projection.json'
SPAN = '4-打分细则/正式工具跨度的重叠边界-2026-11-30/projection.json'
PIN_SHA = '1e15b15736f9f4a8f6def4c7020f1c6ce9eabd1e51913e58ad3fc1f8dd35a329'
CASES = ('bird-ca-schools-15','dabstep-payments-10','exercism-py-6','lcb-recent-hard-4','tb-cargo-plan')
ARMS = ('codex','dsh')
ENV = dict(os.environ, GIT_ALLOW_PROTOCOL='', GIT_NO_LAZY_FETCH='1', GIT_NO_REPLACE_OBJECTS='1', GIT_OPTIONAL_LOCKS='0')
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
STAMP = re.compile(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d\.\d{3}Z')
HEX = re.compile(r'[0-9a-f]{40}')


def need(ok, label):
    if not ok:
        raise ValueError(label)


def one(rows, label):
    need(len(rows) == 1, label)
    return rows[0]


def strict(pairs):
    o = {}
    for k, v in pairs:
        need(k not in o, 'duplicate JSON object key')
        o[k] = v
    return o


def bad_constant(_):
    raise ValueError('nonstandard JSON constant')


def parse(raw):
    return json.loads(raw.decode('utf-8', 'strict'), object_pairs_hook=strict, parse_constant=bad_constant)


def jsonl(raw):
    rows = raw.split(b'\n')
    need(rows[-1] == b'' and all(rows[:-1]), 'strict JSONL framing')
    out = [None] + [parse(line) for line in rows[:-1]]  # index is archived 1-based line number
    need(all(type(r) is dict for r in out[1:]), 'JSONL object types')
    return out


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def fixed(repo, mf):
    raw = mf.read_bytes()
    need(sha(raw) == PIN_SHA, 'fixed manifest hash')
    spec = parse(raw)
    commit = spec['commit']
    need(HEX.fullmatch(commit) and spec['schema'] == 'formal-visible-position-clock-pins-v1', 'sealed format')
    def git(*args):
        return subprocess.run(['git','-C',str(repo),*args], env=ENV, check=True, capture_output=True, timeout=12).stdout
    tree = {}
    for item in git('ls-tree','-rz',commit).split(b'\0'):
        if item:
            tag, path = item.split(b'\t', 1)
            need(path not in tree, 'duplicate Git path')
            tree[path] = tag.decode().split()
    paths, objs = {}, {}
    for item in spec['files']:
        path, oid = item['path'], item['oid']
        need(path not in paths and HEX.fullmatch(oid) and tree[path.encode()] == ['100644','blob',oid], 'Git path binding')
        if oid not in objs:
            objs[oid] = git('cat-file','blob',oid)
        b = objs[oid]
        need(len(b) == item['bytes'] and sha(b) == item['sha256'], 'Git object integrity')
        paths[path] = b
    need((len(paths),len(objs),sum(map(len,objs.values()))) == (35,33,3928238), 'locked roster')
    return paths


def assoc(f, reg, path):
    rows = [x for x in reg['sources'] if x['path'] == path]
    return len(rows) == 1 and sha(f[path]) == rows[0]['sha256']


def slot(f, reg, arm, case, inventory):
    base = BASE+'/runs/'+arm+'__'+case
    meta = parse(f[base+'/meta.json'])
    need((meta['batch'],meta['product'],meta['case'],meta['form']) == ('r1030-formal-a1',arm,case,'cli'), 'formal slot fields')
    ri = reg['identity']['value']
    need((ri['event_id'],ri['run_id'],ri['product'],ri['case_id'],ri['category']) ==
         (reg['event_id'],meta['run_id'],arm,case,'product_run') and assoc(f,reg,base+'/meta.json'), 'formal registry binding')
    cwd = meta['workspace']
    need(type(cwd) is str and cwd.startswith('/') and cwd.endswith('/'+arm+'/'+case) and
         set(cwd[1:].split('/')).isdisjoint({'','.','..'}) and not any(c in cwd for c in '\r\n\0'), 'exact cwd form')
    selected_neighbor = False
    if arm == 'codex':
        archive = [(p,jsonl(f[p])) for p in sorted(f) if p.startswith(base+'/agent-session/') and p.endswith('.jsonl')]
        need(len(archive) == inventory['candidate_count'] and all(rs[1]['type'] == 'session_meta' and
             sum(r['type']=='session_meta' for r in rs[1:])==1 for p,rs in archive), 'Codex archive candidates')
        path, rows = one([(p,rs) for p,rs in archive if rs[1]['payload']['cwd'] == cwd], 'unique full-cwd archive')
        declared = one([p for p,rs in archive if assoc(f,reg,p)], 'declared archive candidate')
        selected_neighbor = path != declared
        need(selected_neighbor == (case in (CASES[1], CASES[3])), 'registry neighbor classification')
    else:
        path = base+'/agent-session/session.public-derived.jsonl.zstd'
        prov = parse(f[base+'/agent-session/privacy-provenance.json'])
        raw = f[path]
        need(prov['status'] == 'privacy-derived-not-original' and
             (prov['derived_relative_filename'],prov['derived_bytes'],prov['derived_sha256']) == (path,len(raw),sha(raw)), 'privacy derivative identity')
        old = one([x for x in reg['sources'] if x['path'] == prov['original_relative_filename']], 'single original declaration')
        need(old['sha256'] == prov['original_sha256'], 'original declaration only')
        body = subprocess.run(['zstd','-qdc'],input=raw,env=ENV,check=True,capture_output=True,timeout=8).stdout
        need(len(body) <= 8_000_000, 'derived decode bound')
        rows = jsonl(body)
        need(len(rows)-1 == prov['verification']['event_count_derived'], 'derived record count')
    need(len(rows)-1 == inventory['archive_record_count'], 'formal positional archive row count')
    return rows, cwd, selected_neighbor


def timestamp(row, arm):
    if arm == 'dsh':
        t = row['time']
        need(type(t) is int and t > 0, 'DSH integer millis')
        return t
    t = row['timestamp']
    need(type(t) is str and STAMP.fullmatch(t), 'Codex UTC millisecond frame')
    delta = datetime.fromisoformat(t[:-1]+'+00:00')-EPOCH
    return (delta.days*86400+delta.seconds)*1000 + delta.microseconds//1000


def increasing(vals, label, strict=True):
    need(all(type(x) is int for x in vals) and all((a<b if strict else a<=b) for a,b in zip(vals, vals[1:])), label)


def codex_root(rows, cwd):
    h = rows[1]['payload']
    need(h['cwd'] == cwd and h['session_id'], 'Codex root header')
    increasing([row['ordinal'] for row in rows[1:]], 'Codex ordinal order')
    roots = [(i,r['payload']) for i,r in enumerate(rows[1:],1) if r['type']=='event_msg' and
             r['payload']['type'] in ('task_started','task_complete','turn_aborted')]
    need(len(roots)==2, 'Codex root endpoint count')
    (a,x),(z,y) = roots
    k = x['root_turn_id']
    need(k and x['type']=='task_started' and y['type']=='task_complete' and
         x['turn_id']==y['turn_id']==y['root_turn_id']==k, 'Codex exact closed root')
    q,p = one([(i,r['payload']) for i,r in enumerate(rows[1:],1) if r['type']=='turn_context'], 'Codex unique context')
    need(a<q<z and (p['cwd'],p['turn_id'],p['root_turn_id']) == (cwd,k,k), 'Codex context scope')
    return a,z,q,k,h['session_id']


def dsh_root(rows,cwd):
    h = rows[1]
    need(h['type']=='session' and h['version']==4 and h['cwd']==cwd and h['id'] and
         sum(r['type']=='session' for r in rows[1:])==1, 'DSH v4 root header')
    increasing([row['seq'] for row in rows[2:]], 'DSH sequence order')
    ends = [(i,r) for i,r in enumerate(rows[1:],1) if r['type'] in ('turn/start','turn/end')]
    need(len(ends)==2, 'DSH root endpoint count')
    (a,x),(z,y) = ends
    turn = x['data']['turn']
    need(type(turn) is int and x['type']=='turn/start' and y['type']=='turn/end' and
         type(y['data']['turn']) is int and y['data']['turn']==turn, 'DSH exact closed root')
    steps, active, last = {}, None, -1
    for i in range(a+1,z):
        r = rows[i]
        if r['type'] not in ('step/start','step/end'):
            continue
        d = r['data']; st=d['step']
        need(type(st) is int and type(d['turn']) is int and d['turn']==turn, 'DSH step role')
        if r['type']=='step/start':
            need(active is None and st>last, 'DSH step order')
            active=(st,i)
        else:
            need(active is not None and active[0]==st, 'DSH step closure')
            steps[st]=(active[1],i); active=None; last=st
    need(active is None and steps, 'DSH step completeness')
    p,dep = h.get('parentSession'),h['delegationDepth']
    need(type(dep) is int, 'DSH depth type')
    if dep==0 and 'parentSession' not in h:
        scope='main'
    elif dep>0 and type(p) is str and p and p!=h['id'] and h['origin']:
        scope='child_only'
    else:
        raise ValueError('DSH unknown lineage')
    expected_reason={'kind':'completed'} if scope=='main' else {'kind':'aborted','reason':{'kind':'parent'}}
    need(y['data']['reason']==expected_reason, 'DSH scope-specific endpoint reason')
    return a,z,turn,steps,scope


def codex_links(rows,root):
    a,z,q,k,sid = root
    c,r,m = {},{},defaultdict(list)
    for i,row in enumerate(rows[1:],1):
        p=row['payload']; t=p.get('type')
        if row['type']=='response_item' and t in ('function_call','function_call_output'):
            key=p.get('call_id'); bank=c if t=='function_call' else r
            need(q<i<z and type(key) is str and key and key not in bank,'Codex unique in-root key')
            bank[key]=i
        if a<i<z and row['type']=='event_msg' and t=='item_completed':
            it=p['item']
            if it['type']=='CommandExecution' and (p['turn_id'],p['thread_id'])==(k,sid):
                m[it['id']].append(i)
    need(c.keys()==r.keys() and all(i<r[key] for key,i in c.items()), 'Codex exact result order')
    return {i:(r[key],tuple(j for j in m[key] if i<j<r[key])) for key,i in c.items()}


def dsh_links(rows,root):
    a,z,turn,steps,_ = root
    by_seq, by_key, calls, returns = {},{},{},[]
    for i,row in enumerate(rows[1:],1):
        if row['type'] not in ('tool/call','tool/result'):
            continue
        d = row['data']; s=d['step']
        need(a<i<z and type(s) is int and s in steps and steps[s][0]<i<steps[s][1] and
             type(d['turn']) is int and d['turn']==turn, 'DSH exact in-step tool record')
        if row['type']=='tool/call':
            key=d.get('callId'); seq=row['seq']
            need(type(key) is str and key and key not in by_key and seq not in by_seq, 'DSH unique call keys')
            by_seq[seq]=by_key[key]=i; calls[i]=s
        else:
            returns.append(i)
    out={}
    for j in returns:
        row=rows[j]; d=row['data']; msg=d['message']; inner=msg['source']; outer=row.get('sourceEventSeqs')
        need(row.get('surfaceOp')=='append' and msg.get('role')=='tool' and inner.get('kind')=='tool' and
             type(outer) is list and len(outer)==1 and type(outer[0]) is int, 'DSH result outer route')
        i=by_seq.get(outer[0]); im=by_key.get(msg.get('toolCallId')); io=by_key.get(inner.get('callId'))
        need(i is not None and i==im==io and i<j and i not in out and calls[i]==d['step'], 'DSH result routes disagree or duplicate')
        out[i]=(j,())
    need(out.keys()==calls.keys(), 'DSH exact result census')
    return out


def interval_union(intervals):
    out=[]
    for a,b in sorted(intervals):
        if a==b:
            continue
        if out and a<=out[-1][1]:
            out[-1][1]=max(out[-1][1],b)
        else:
            out.append([a,b])
    return out


def length(spans):
    return sum(b-a for a,b in spans)


def cut(intervals, at):
    need(sum(a<=at<b for a,b in intervals)==1,'LF removal belongs to exactly one interval')
    return interval_union(s for a,b in intervals for s in ([(a,b)] if not a<=at<b else [(a,at),(at+1,b)]))


def measure(events):
    rs=[defaultdict(list),defaultdict(list)]
    for t,arm,path,spans in events:
        rs[arm][path].extend(spans)
    c=d=both=0
    for p in rs[0].keys()|rs[1].keys():
        cs,ds=(interval_union(r.get(p,[])) for r in rs)
        c+=length(cs); d+=length(ds)
        both+=sum(max(0,min(b,y)-max(a,x)) for a,b in cs for x,y in ds)
    return {'codex_bytes':c,'dsh_bytes':d,'shared_bytes':both,'codex_only_bytes':c-both,'dsh_only_bytes':d-both}


def direction(m):
    c,d=m['codex_bytes'],m['dsh_bytes']
    return 'both_empty' if c==d==0 else 'equal_nonempty' if c==d else 'dsh_more' if c<d else 'codex_more'


def curve(events,start,end):
    need(0<=start<=end,'closed clock window')
    groups=defaultdict(list)
    for event in events:
        groups[event[0]].append(event)
    accum=[e for t in groups if t<start for e in groups[t]]
    out=[]; totals=dict.fromkeys(('both_empty','equal_nonempty','codex_more','dsh_more'),0)
    area=0; seen=[]; first_nonempty=None
    prev=None
    for t in sorted({start,end}|{t for t in groups if start<=t<=end}):
        if prev is not None:
            dur=t-prev['time_ms']; b=prev['value']
            totals[prev['direction']]+=dur
            area+=dur*(b['dsh_bytes']-b['codex_bytes'])
        arriving=groups.get(t,[]); accum+=arriving
        m=measure(accum); sign=direction(m)
        if sign!='both_empty' and first_nonempty is None:
            first_nonempty=t
        if sign in ('codex_more','dsh_more') and (not seen or seen[-1][1]!=sign):
            seen.append([t,sign])
        prev={'time_ms':t,'value':m,'direction':sign,'same_millisecond_arrivals':[sum(e[1]==a for e in arriving) for a in (0,1)]}
        out.append(prev)
    need(sum(totals.values())==end-start,'duration partitions exactly')
    return {'window_ms':[start,end],'initial':out[0],'end':out[-1],'points':out,'first_nonempty_ms':first_nonempty,
            'nonzero_direction_changes':seen,'duration_by_direction_ms':totals,'signed_area_byte_ms':area,
            'pre_window_witnesses':[sum(e[0]<start and e[1]==a for e in events) for a in (0,1)],
            'post_window_witnesses':[sum(e[0]>end and e[1]==a for e in events) for a in (0,1)]}


def first_final_state(v, final_union):
    return next((row['time_ms'] for row in v['points'] if row['value']==final_union), None)


def project(files):
    pos=parse(files[POS+'/projection.json']); sens=parse(files[POS+'/lf-sensitivity.json'])
    root_op=parse(files[RWIN]); spans_op=parse(files[SPAN]); old_manifest=parse(files[POS+'/pins.json'])
    need(sha(files[POS+'/pins.json'])==pos['sealed_pins_sha256'] and
         sha(files[POS+'/projection.json'])==sens['author_projection_sha256'], 'related projection hashes')
    for p in old_manifest['files']:
        if p['path'].startswith(BASE+'/'):
            need(sha(files[p['path']])==p['sha256'] and len(files[p['path']])==p['bytes'], 'archival evidence prior commitment')
    regs=parse(files[BASE+'/formal-a1-events.json'])['events']
    need(len(regs)==10 and [r['case'] for r in pos['cases']]==list(CASES) and
         [r['task'] for r in root_op['rows']]==[r['task'] for r in spans_op['records']]==list(CASES), 'fixed five cases')
    where={}
    for x in sens['changed_witness_boundaries']:
        a,b=x['terminal_position']
        need(type(a) is int and type(b) is int and b==a+1,'one-byte LF adjustment')
        where[x['case'],x['path'],x['call_line'],x['result_line']]=a
    need(len(where)==3,'three LF adjustments')
    touched=set(); final=[]; raw_control={}
    for q,(case, roots_ref, spans_ref) in enumerate(zip(pos['cases'],root_op['rows'],spans_op['records']),1):
        name=case['case']; need(roots_ref['slot']==spans_ref['slot']==f'Q{q}','prior slot number')
        anchors=[]; shapes=[]; witness_by_arm=[]
        for a,arm in enumerate(ARMS):
            inv=case['inventory'][arm]
            reg=one([r for r in regs if (r['case_id'],r['product'],r['category'])==(name,arm,'product_run')],'registry slot')
            rs,cwd,neighbor=slot(files,reg,arm,name,inv)
            r=codex_root(rs,cwd) if a==0 else dsh_root(rs,cwd)
            if a==0:
                scope='main'; links=codex_links(rs,r)
                need(r[2]==inv['context_line'],'Codex context prior witness')
            else:
                scope=r[-1]; links=dsh_links(rs,r)
                need(len(r[3])==inv['closed_steps'],'DSH step count prior witness')
            l,z=r[:2]; tt={i:timestamp(rs[i],arm) for i in range(l,z+1)}
            increasing(list(tt.values()), 'native root outer timestamps ordered', strict=False)
            need((len(links),l,z,scope)==(inv['calls']['native_calls'],inv['root_start_line'],inv['root_end_line'],inv['scope']), 'native root/links prior census')
            raw_anchors=[tt[l],tt[z]]; anchors.append(raw_anchors)
            actual_ref=roots_ref['roots_relative_ms'][a]; epoch=raw_anchors[0]-actual_ref[0]
            need([x-epoch for x in raw_anchors]==actual_ref,'root endpoint concurrence')
            need([[tt[i]-epoch,tt[j]-epoch] for i,(j,_) in sorted(links.items())]==spans_ref['spans_ms'][a], 'entire named span concurrence')
            if name==CASES[0]:
                raw_control[arm]=(rs,r)
            eligible=[]
            for file in case['files']:
                p=file['source_path']; ent=file[arm]; witness=ent['witnesses']; lim=file['normative_source']['bytes']
                for w in witness:
                    i,j=w['call_line'],w['result_line']
                    need(i in links and links[i][0]==j,'position exact call to outer result')
                    need(a==1 or links[i][1]==(w['execution_completion_line'],), 'Codex exact in-between completion')
                    intervals=w['intervals']
                    need(intervals and intervals==interval_union(intervals) and
                         all(type(x) is int and type(y) is int and 0<=x<y<=lim for x,y in intervals), 'registered position range')
                    key=(name,p,i,j); trimmed=intervals
                    if a==0 and key in where:
                        trimmed=cut(intervals,where[key]); touched.add(key)
                    eligible.append((tt[j],p,intervals,trimmed,i,j,tt[i]))
            need(len(eligible)==inv['calls'].get('admitted_witnesses',0),'prior admitted witness census')
            need(len({(x[4],x[5]) for x in eligible})==len(eligible),'one position witness per call/result')
            witness_by_arm.append(eligible)
            shapes.append({'scope':scope,'registered_neighbor_rejected':neighbor,'root_lines':[l,z],
                           'native_pair_count':len(links),'admitted_count':len(eligible)})
        need(all(b[0]-a[0]==rb[0]-ra[0] for a,b,ra,rb in [(anchors[0],anchors[1],*roots_ref['roots_relative_ms'])]), 'two clocks share only registered display coordinate')
        witness_rows=[]
        o={'case':name,'shape':shapes,'anchors':witness_rows,'meshes':None}
        relative_origin=min(a for a,z in anchors)
        for arm, rows in enumerate(witness_by_arm):
            a0=anchors[arm][0]
            for t,p,original,conservative,i,j,s in sorted(rows):
                witness_rows.append({'arm':ARMS[arm],'path':p,'call_line':i,'result_line':j,
                    'result_from_root_ms':t-a0,'call_from_root_ms':s-a0,'result_from_earliest_display_root_ms':t-relative_origin,
                    'source_intervals':original,'conservative_source_intervals':conservative})
        if name==CASES[1]:
            need(shapes[1]['scope']=='child_only','DABstep main unavailable')
            o['reason']='DSH main root unknown; child retained but not a paired curve'
        else:
            need(all(s['scope']=='main' for s in shapes),'main curves only')
            common=min(z-a for a,z in anchors)
            wall_start=max(a for a,z in anchors)-relative_origin; wall_end=min(z for a,z in anchors)-relative_origin
            o['meshes']={}
            for b,tag in enumerate(('count_boundary_lf','conservative_boundary_lf'),2):
                final_events=[(r[0],arm,r[1],r[b]) for arm,rows in enumerate(witness_by_arm) for r in rows]
                elapsed=[(t-anchors[arm][0],arm,p,iv) for t,arm,p,iv in final_events]
                wall=[(t-relative_origin,arm,p,iv) for t,arm,p,iv in final_events]
                all_m=measure(final_events)
                elapsed_v=curve(elapsed,0,common); wall_v=curve(wall,wall_start,wall_end)
                o['meshes'][tag]={'same_elapsed':elapsed_v,'same_display_calendar':wall_v,'own_final_union':all_m,
                    'own_final_direction':direction(all_m),
                    'same_elapsed_final_gaps':[all_m[a+'_bytes']-elapsed_v['end']['value'][a+'_bytes'] for a in ARMS],
                    'same_calendar_final_gaps':[all_m[a+'_bytes']-wall_v['end']['value'][a+'_bytes'] for a in ARMS],
                    'same_elapsed_first_own_final_union_ms':first_final_state(elapsed_v,all_m),
                    'same_calendar_first_own_final_union_ms':first_final_state(wall_v,all_m)}
            paper=o['meshes']['count_boundary_lf']['own_final_union']
            old=case['comparison_byte_counts']
            need(all(paper[out]==old[src] for out,src in [('shared_bytes','intersection_bytes'),('codex_only_bytes','codex_only_bytes'),('dsh_only_bytes','dsh_only_bytes')]),'terminal position sum prior match')
        final.append(o)
    need(touched==where.keys() and sum(len(o['anchors']) for o in final)==41 and set(raw_control)==set(ARMS),'all controls/anchors fixed')
    return final, raw_control


def controls(real, bird):
    rows,root=real['dsh']
    orig=dsh_links(rows,root)
    a,b=sorted(orig)[:2]
    need(rows[a]['data']['step']==rows[b]['data']['step'],'actual sibling call pair')
    j=orig[a][0]
    mutated=list(rows); mutated[j]=dict(rows[j],sourceEventSeqs=[rows[b]['seq']])
    same_ord_and_time=all((x['time'],x['seq'])==(y['time'],y['seq']) for x,y in zip(rows[2:],mutated[2:]))
    rejected=False
    try:
        dsh_links(mutated,root)
    except ValueError as ex:
        rejected=str(ex)=='DSH result routes disagree or duplicate'
    need(rejected and same_ord_and_time,'real unchanged clock wrong result anchor control')
    ev=[(7,0,'a',[[0,1]]),(7,1,'a',[[0,2]]),(9,0,'a',[[0,2]]),(10,0,'a',[[2,3]])]
    same=curve(ev,0,9); wall=curve(ev,8,9)
    need(same['nonzero_direction_changes']==[[7,'dsh_more']] and same['points'][1]['same_millisecond_arrivals']==[1,1] and
         same['end']['direction']=='equal_nonempty' and same['post_window_witnesses']==[1,0] and
         wall['pre_window_witnesses']==[1,1] and wall['initial']['value']['shared_bytes']==1, 'synthetic tied window control')
    need(same['signed_area_byte_ms']==2 and wall['signed_area_byte_ms']==1,'half-open contiguous area control')
    rows,root=real['codex']; origin=timestamp(rows[root[0]],'codex')
    w=one([x for x in bird['anchors'] if x['arm']=='codex' and x['call_line']==14],'fixed first crop witness')
    j,completions=codex_links(rows,root)[w['call_line']]
    cp=one(completions,'fixed crop completion'); time_comp=timestamp(rows[cp],'codex')-origin
    time_arr=timestamp(rows[j],'codex')-origin
    need((time_comp,time_arr)==(1879,3624),'actual completion and result separate clocks')
    candidates=[(x['result_from_root_ms'],0,x['path'],x['source_intervals']) for x in bird['anchors'] if x['arm']=='codex']
    actual=curve(candidates,0,time_comp); mistaken=curve([(time_comp,0,w['path'],w['source_intervals'])],0,time_comp)
    need(actual['end']['value']['codex_bytes']==0 and mistaken['end']['value']['codex_bytes']==9998,'real early completion cannot admit crop')
    real_tied=curve(candidates,0,time_arr)
    need(real_tied['end']['same_millisecond_arrivals']==[2,0] and real_tied['end']['value']['codex_bytes']==13991,'real same millisecond must admit both')
    return {'real_sibling_route_only_swapped_rejected_with_same_times':True,
            'artificial_same_millisecond_one_joint_state':True,'artificial_exact_cutoff_included_one_later_rejected':True,
            'artificial_calendar_prewindow_counted_once':True,
            'real_bird_cropped_witness_completion_and_result_ms':[time_comp,time_arr],
            'real_bird_early_completion_wrong_bytes':mistaken['end']['value']['codex_bytes'],
            'real_bird_two_joint_arrivals_bytes':real_tied['end']['value']['codex_bytes']}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo',type=Path,default=Path('.'))
    p.add_argument('--pins',type=Path,default=Path(__file__).with_name('pins.json'))
    a=p.parse_args()
    try:
        cases,ref=project(fixed(a.repo,a.pins))
        output={'schema':'formal-position-arrival-v1','sealed_pins_sha256':PIN_SHA,'cases':cases,'controls':controls(ref,cases[0]),
                'comparison_not_inferred':['physical reading','bound HTTP payload','model ingestion','product or Harness effects','historical checker vote under truncation']}
        text=json.dumps(output,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+'\n'
    except (KeyError,TypeError,ValueError,IndexError,OverflowError,OSError,subprocess.SubprocessError) as ex:
        print('projection refused: '+type(ex).__name__+': '+(str(ex) if type(ex) is ValueError else 'fixed input or framing'),file=sys.stderr)
        raise SystemExit(2)
    sys.stdout.buffer.write(text.encode('utf-8'))


if __name__=='__main__':
    main()
