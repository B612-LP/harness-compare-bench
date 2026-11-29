#!/usr/bin/env python3
"""Fixed public Git only. Prints typed relationships, never captured prompts or identifiers."""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import ast
import json
import re
import subprocess
import sys

BASE = '3-表现现场/r1030-formal-a1'
MANIFEST_SHA256 = '675a4788cbe8614a1b078d80ced1fd8219d5b97535f61a99a1a796a0977f21bf'
TASKS = ('bird-ca-schools-15','dabstep-payments-10','exercism-py-6','lcb-recent-hard-4','tb-cargo-plan')
ENV = {'PATH':'/usr/bin:/bin:/opt/homebrew/bin','GIT_NO_LAZY_FETCH':'1','GIT_NO_REPLACE_OBJECTS':'1'}


def need(ok, label):
    if not ok:
        raise ValueError(label)


def one(items, label):
    need(len(items)==1,label)
    return items[0]


def obj_pairs(pairs):
    out={}
    for k,v in pairs:
        need(k not in out,'duplicate literal key')
        out[k]=v
    return out


def reject_constant(x):
    raise ValueError('nonfinite JSON')


def parse(b):
    return json.loads(b.decode('utf-8','strict'),object_pairs_hook=obj_pairs,parse_constant=reject_constant)


def jsonl(b):
    lines=b.rstrip(b'\n').split(b'\n')
    out=[parse(x) for x in lines]
    need(all(type(x) is dict for x in out),'non-object JSONL')
    return out


def digest(b):
    return sha256(b).hexdigest()


def git(root,*a):
    return subprocess.check_output(['git','-C',str(root),*a],env=ENV,timeout=10)


def fixed(root, manifest):
    pin = manifest.read_bytes()
    need(digest(pin)==MANIFEST_SHA256,'manifest digest')
    p=parse(pin); require_commit=p['commit']
    need(re.fullmatch('[0-9a-f]{40}',require_commit) is not None,'nonliteral commit')
    entries={}
    for row in git(root,'ls-tree','--full-tree','-rz',require_commit,BASE).split(b'\0')[:-1]:
        left,path=row.split(b'\t',1); entries[path.decode()]=left.decode().split()[1:]
    values={}; ids=set()
    for r in p['files']:
        path,k=r['path'],r['oid']; need(path not in values and entries.get(path)==['blob',k],'fixed object binding')
        b=git(root,'cat-file','blob',k)
        need(len(b)==r['bytes'] and digest(b)==r['sha256'],'fixed object mismatch')
        values[path]=b; ids.add(k)
    need(len(values)==40 and len(ids)==38,'baseline census')
    return values


def nonempty(x):
    return type(x) is str and bool(x)


def strictint(x):
    return type(x) is int and x>=0


def payload(r):
    return r.get('payload',{})


def data(r):
    return r.get('data',{})


def ordered(rows, kindfield):
    n=[r.get(kindfield) for r in rows]
    need(all(strictint(x) for x in n) and all(a<b for a,b in zip(n,n[1:])), 'record position order')


def text_parts(row, kind):
    blocks=row.get('content') if isinstance(row,dict) else None
    if not isinstance(blocks,list) or not blocks:
        return None
    if any(type(b) is not dict or b.get('type')!=kind or type(b.get('text')) is not str for b in blocks):
        return None
    try:
        return [b['text'].encode('utf-8','strict') for b in blocks]
    except UnicodeEncodeError:
        return None


def flat(p):
    return None if p is None else b''.join(p)


def relation(a,b):
    return 'unknown' if a is None or b is None else ('equal' if a==b else 'different')


def single_relation(p,t):
    return 'unknown' if p is None else ('not_single' if len(p)!=1 else relation(p[0],t))


def workspace_slot(m,entry,prod,case,source,base):
    need((m['batch'],m['case'],m['product'],m['form'])==('r1030-formal-a1',case,prod,'cli'),'meta scope')
    need((entry['case_id'],entry['product'],entry['category'])==(case,prod,'product_run'),'registered scope')
    e=entry['identity']['value']
    need(e['event_id']==entry['event_id'] and e['run_id']==m['run_id'],'run number join')
    for p in (base+'/meta.json',base+'/workspace/TASK.md'):
        mark=one([q for q in entry['sources'] if q['path']==p],'register local commitment count')
        need(mark['sha256']==digest(source[p]),'register local commitment mismatch')
    w=m['workspace']; need(nonempty(w) and w.startswith('/') and w.endswith('/'+prod+'/'+case),'workspace role')
    return w


def wrappers(b):
    tree=ast.parse(b.decode()); f=one([n for n in tree.body if isinstance(n,ast.FunctionDef) and n.name=='cmd_run'],'wrapper exact function')
    reader=one([n.value for n in ast.walk(f) if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='prompt' for t in n.targets)],'prompt assignment')
    cmd=[n for n in ast.walk(f) if isinstance(n,ast.Call) and isinstance(n.func,ast.Attribute) and n.func.attr=='run' and isinstance(n.func.value,ast.Name) and n.func.value.id=='subprocess']
    call=one(cmd,'wrapper launch declaration'); kw={n.arg:n.value for n in call.keywords}
    return {'reads_utf8_task_text': ast.unparse(reader)=="(ws / 'TASK.md').read_text(encoding='utf-8')", 'passes_as_text_input': isinstance(kw.get('input'),ast.Name) and kw['input'].id=='prompt' and isinstance(kw.get('text'),ast.Constant) and kw['text'].value is True}


def codex(records, cwd, task):
    opts=[]
    for rows in records:
        need(rows[0]['type']=='session_meta' and sum(r['type']=='session_meta' for r in rows)==1,'header count')
        if payload(rows[0]).get('cwd')==cwd:
            opts.append(rows)
    rs=one(opts,'Codex exact cwd membership'); hdr=payload(rs[0]); ordered(rs,'ordinal')
    events=[(i,payload(r)) for i,r in enumerate(rs) if r['type']=='event_msg']
    a,first=one([(i,p) for i,p in events if p['type']=='task_started'],'task started census')
    z,last=one([(i,p) for i,p in events if p['type']=='task_complete'],'task complete census')
    k=first['turn_id']; need(nonempty(k) and first['root_turn_id']==k and last['turn_id']==last['root_turn_id']==k,'root alignment')
    q,ctx=one([(i,payload(r)) for i,r in enumerate(rs) if r['type']=='turn_context' and payload(r).get('turn_id')==k and payload(r).get('root_turn_id')==k],'unique turn context')
    need(ctx['cwd']==cwd and a<q<z,'in-root context')
    user=lambda r:r['type']=='response_item' and payload(r).get('type')=='message' and payload(r).get('role')=='user'
    modelside=lambda r:r['type']=='response_item' and (payload(r).get('type') in ('reasoning','function_call','custom_tool_call') or (payload(r).get('type')=='message' and payload(r).get('role')=='assistant'))
    end=next((i for i in range(q+1,z) if modelside(rs[i])),None); need(end is not None,'model-side boundary')
    prompt=[(i,rs[i]) for i in range(q+1,end) if user(rs[i]) and type(rs[i].get('metadata')) is dict and strictint(rs[i]['metadata'].get('user_input_order'))]
    prompt_i,val=prompt[0] if len(prompt)==1 else (None,{})
    typ=val.get('metadata',{}); main=text_parts(payload(val),'input_text')
    count_completion=[]
    sid=hdr.get('session_id'); need(nonempty(sid),'session key')
    for i,p in events:
        if q<i<end and p.get('type')=='item_completed' and (p.get('turn_id'),p.get('thread_id'))==(k,sid):
            it=p.get('item');
            if isinstance(it,dict) and it.get('type')=='UserMessage': count_completion.append((i,it))
    ci,cv=count_completion[0] if len(count_completion)==1 else (None,{})
    complete=text_parts(cv,'text'); other_id=payload(val).get('id'); ci_id=cv.get('id')
    compared=relation(main,complete)
    keys=relation(other_id,ci_id) if nonempty(other_id) and nonempty(ci_id) else 'unknown'
    verified=compared=='equal' and strictint(prompt_i) and strictint(ci) and prompt_i<ci
    old=[r for i,r in prompt if r['metadata'].get('client_authored') is True]
    prel=[text_parts(payload(r),'input_text') for r in rs[a+1:q] if user(r)]
    row={'cwd_candidates':len(records),'cwd_selected':len(opts),'startup_user_rows':len(prel),'startup_equals_task':sum(single_relation(p,task)=='equal' for p in prel),
         'position_input_count':len(prompt),'old_true_count':len(old),'client_authored':typ.get('client_authored') if type(typ.get('client_authored')) is bool else None,
         'retained_source_structured':type(typ.get('retained_source')) is dict and set(('id','revision','complete'))<=typ['retained_source'].keys(),
         'post_context_user_rows':sum(user(r) for r in rs[q+1:end]),'completion_count':len(count_completion),
         'input_block_count':len(main) if main is not None else None,'completion_block_count':len(complete) if complete is not None else None,
         'two_views':compared,'two_view_keys':keys,'main_scope':'compatible' if verified else 'unknown',
         'local_single':single_relation(main,task), 'local_flat':relation(flat(main),task),'completion_single':single_relation(complete,task),
         'main_single':single_relation(main,task) if verified else 'unknown','full_request':None}
    return row, main, {'selected':rs,'input_i':prompt_i,'start_user_i':next((i for i in range(a+1,q) if user(rs[i])),None),'ctx_i':q,'item_i':ci}


def lineage(h):
    rel=h.get('parentSession'); depth=h.get('delegationDepth'); origin=h.get('origin')
    if 'parentSession' not in h and type(depth) is int and depth==0:
        tag='no_parent_declared'
    elif nonempty(rel) and rel!=h.get('id') and strictint(depth) and depth>0 and nonempty(origin):
        tag='child_declared'
    else:
        tag='unknown'
    return tag


def dsh(rs,cwd,task):
    hdr=rs[0]; need(hdr['type']=='session' and hdr['version']==4 and hdr['cwd']==cwd and nonempty(hdr['id']),'DSH exact header')
    ordered(rs[1:],'seq')
    a,f=one([(i,data(r)) for i,r in enumerate(rs) if r['type']=='turn/start'],'turn start census')
    z,g=one([(i,data(r)) for i,r in enumerate(rs) if r['type']=='turn/end'],'turn end census')
    turn=f['turn']; need(strictint(turn) and g['turn']==turn and a<z,'turn closure')
    s,step=next(((i,data(rs[i]).get('step')) for i in range(a+1,z) if rs[i]['type']=='step/start' and data(rs[i]).get('turn')==turn),(None,None))
    need(s is not None and strictint(step),'first step missing')
    e,_=one([(i,data(r)) for i,r in enumerate(rs) if r['type']=='step/end' and (data(r).get('turn'),data(r).get('step'))==(turn,step)],'first step close census')
    need(s<e<z,'first step closure')
    si,_=one([(i,data(rs[i])) for i in range(s+1,e) if rs[i]['type']=='system/message' and (data(rs[i]).get('turn'),data(rs[i]).get('step'))==(turn,step)],'first system context')
    b=next((i for i in range(si+1,e) if rs[i]['type'] in ('request/header','assistant/message','tool/call')),None)
    need(b is not None and rs[b]['type']=='request/header','first request boundary')
    src=lambda r:data(r).get('source',{}).get('kind') if type(data(r).get('source')) is dict else None
    q=[(i,data(rs[i])) for i in range(si+1,b) if rs[i]['type']=='user/message' and data(rs[i]).get('role')=='user' and src(rs[i])=='user']
    pi,row=q[0] if len(q)==1 else (None,{})
    main=text_parts(row,'text')
    negative=Counter(src(rs[i]) if src(rs[i]) in ('agent-instructions','runtime-context') else 'other' for i in range(si+1,b) if rs[i]['type']=='user/message' and data(rs[i]).get('role')=='user' and src(rs[i])!='user')
    pre=[(i,data(r)) for i,r in enumerate(rs[:a]) if r['type']=='agent/inbox/spliced' and isinstance(data(r).get('inserted'),list) and len(data(r)['inserted'])==1 and type(data(r)['inserted'][0]) is dict and data(r)['inserted'][0].get('source')=={'kind':'user'} and data(r)['inserted'][0].get('role')=='user' and data(r).get('start')==0]
    ii,p=pre[0] if len(pre)==1 else (None,{})
    clear=[i for i in range(a+1,s) if rs[i]['type']=='agent/inbox/spliced' and nonempty(p.get('target')) and (data(rs[i]).get('target'),data(rs[i]).get('start'), data(rs[i]).get('removedCount'),data(rs[i]).get('inserted'))==(p['target'],0,1,[])]
    queued=p.get('inserted',[{}])[0]
    queue=text_parts(queued,'text')
    well=len(clear)==1 and queue is not None and main is not None and nonempty(queued.get('id')) and len(q)==1
    equal=relation(queued,row) if well else 'unknown'; keys=relation(queued.get('id'),row.get('id')) if well and nonempty(row.get('id')) else 'unknown'
    ancestry=lineage(hdr)
    admitted=equal=='equal' and ancestry=='no_parent_declared'
    titles=[data(r).get('messageSeqs') for r in rs if r['type']=='session/title']
    refs=sum(isinstance(x,list) and rs[pi]['seq'] in x for x in titles) if pi is not None else None
    result={'position_input_count':len(q),'same_role_context_count':sum(negative.values()), 'context_counts':dict(negative),
            'inbox_insertions':len(pre),'verified_emptying':len(clear),'input_block_count':len(main) if main is not None else None,
            'inbox_block_count':len(queue) if queue is not None else None,'two_views':equal,'two_view_keys':keys,
            'title_records':len(titles),'titles_refer_to_input':refs,'lineage':ancestry,
            'main_scope':'compatible' if admitted else ('child_only' if ancestry=='child_declared' and equal=='equal' else 'unknown'),
            'inbox_single':single_relation(queue,task),'local_single':single_relation(main,task),'local_flat':relation(flat(main),task),
            'main_single':single_relation(main,task) if admitted else 'unknown','full_request':None}
    return result,main, {'input_i':pi,'inbox_i':ii,'root_i':a,'first_req_i':b}


def decode(src,base,reg):
    f=base+'/agent-session/session.public-derived.jsonl.zstd'; b=src[f]
    p=parse(src[base+'/agent-session/privacy-provenance.json'])
    need(p['status']=='privacy-derived-not-original' and (p['derived_relative_filename'],p['derived_bytes'],p['derived_sha256'])==(f,len(b),digest(b)),'derived provenance')
    old=one([x for x in reg['sources'] if x['path']==p['original_relative_filename']],'old digest declaration count')
    need(old['sha256']==p['original_sha256'],'old digest declaration disagrees')
    out=subprocess.run(['zstd','-qdc'],input=b,check=True,capture_output=True,env=ENV,timeout=8).stdout
    need(len(out)<=8_000_000,'derived decode cap')
    r=jsonl(out); need(len(r)==p['verification']['event_count_derived'],'derived record census')
    return r


def refused(f):
    try:
        f()
    except (ValueError,KeyError,TypeError):
        return True
    return False


def controls(cases):
    # Use actual early/qualified order and one actual same-directory foreign neighbor.
    c=cased['codex'] if (cased:=cases['dabstep-payments-10']) else None
    d=cases['bird-ca-schools-15']['dsh']; cr,ct,cw,cv=c; dr,dt,dw,dv=d
    own,neighbor=(cv['selected'],one([r for r in cr if payload(r[0]).get('cwd')!=cw],'control same-dir foreign record'))
    c0=deepcopy(own); payload(c0[cv['start_user_i']])['content'][0]['text']=ct.decode()
    first_user=codex([c0],cw,ct)[0]
    c1=deepcopy(own); c1.pop(cv['input_i']); missing=codex([c1],cw,ct)[0]
    c2=deepcopy(own); c2[cv['input_i']]['metadata']['client_authored']=True; flag=codex([c2],cw,ct)[0]
    c3=deepcopy(own); del c3[cv['input_i']]['metadata']['user_input_order']; lost_order=codex([c3],cw,ct)[0]
    c4=deepcopy(own)
    # Leave typed completion present but under a different turn; text equality must not anchor it.
    payload(c4[cv['item_i']])['turn_id']='other-turn'; wrong_turn=codex([c4],cw,ct)[0]
    def mutate_d(fn):
        copy=deepcopy(dr); ii,qi=dv['inbox_i'],dv['input_i']; x=data(copy[ii])['inserted'][0]; y=data(copy[qi]); fn(x,y,copy,qi)
        return dsh(copy,dw,dt)[0]
    def split(x,y,_rs,_i):
        v=y['content'][0]['text']; half=len(v)//2
        blocks=[{'type':'text','text':p} for p in (v[:half],v[half:])]
        for rec in (x,y): rec['content']=deepcopy(blocks)
    dp=mutate_d(split)
    dup=deepcopy(dr); du=deepcopy(dup[dv['input_i']]); dup.insert(dv['input_i']+1,du)
    for j,r in enumerate(dup[1:]): r['seq']=j
    dd=dsh(dup,dw,dt)[0]
    def other(_x,y,_rs,_i):
        y['source']={'kind':'agent-instructions'}
    do=mutate_d(other)
    def become_child(_x,_y,rec,_i):
        rec[0].update({'parentSession':'synthetic-parent','origin':'synthetic','delegationDepth':1})
    dc=mutate_d(become_child)
    def remove_lf(x,y,_rs,_i):
        for rec in (x,y): rec['content'][0]['text']=rec['content'][0]['text'].removesuffix('\n')
    dl=mutate_d(remove_lf)
    return {'misleading_early_exact_task':first_user['startup_equals_task']==1 and first_user['main_single']=='equal',
            'removed_qualified_c_text':missing['local_single']=='unknown' and missing['completion_single']=='equal' and missing['main_single']=='unknown',
            'c_label_flip_alone_preserves_text':flag['old_true_count']==1 and flag['main_single']=='equal',
            'c_lost_order_anchor':lost_order['position_input_count']==0 and lost_order['completion_single']=='equal' and lost_order['main_single']=='unknown',
            'c_same_text_wrong_turn':wrong_turn['local_single']=='equal' and wrong_turn['two_views']=='unknown' and wrong_turn['main_single']=='unknown',
            'real_same_directory_wrong_cwd_refused':refused(lambda:codex([neighbor],cw,ct)),
            'd_two_parts_flat_equal_not_one':dp['two_views']=='equal' and dp['local_single']=='not_single' and dp['local_flat']=='equal',
            'd_duplicate_prompt_unknown':dd['position_input_count']==2 and dd['local_single']=='unknown',
            'd_non_user_source_not_task':do['position_input_count']==0 and do['inbox_single']=='equal' and do['main_single']=='unknown',
            'd_declared_child_retains_local_equal':dc['local_single']=='equal' and dc['main_scope']=='child_only' and dc['main_single']=='unknown',
            'only_lf_flips_local':dl['two_views']=='equal' and dl['local_single']=='different' and dl['main_single']=='different'}


def meter(src):
    reg=parse(src[BASE+'/formal-a1-events.json'])['events']; r={(x['product'],x['case_id']):x for x in reg if x['category']=='product_run'}
    need(len(reg)==len(r)==10,'register census')
    rows=[]; pool={}; sample={}
    for case in TASKS:
        row={'case':case}; saved={}; t={}; openings={}; scopes={}
        for prod in ('codex','dsh'):
            base=f'{BASE}/runs/{prod}__{case}'; source=src[base+'/workspace/TASK.md']; source.decode('utf-8','strict')
            m=parse(src[base+'/meta.json']); item=r[(prod,case)]; wd=workspace_slot(m,item,prod,case,src,base)
            if prod=='codex':
                objs=[jsonl(b) for k,b in src.items() if k.startswith(base+'/agent-session/') and k.endswith('.jsonl')]; proj, parts, vars_=codex(objs,wd,source)
            else:
                objs=decode(src,base,item); proj, parts, vars_=dsh(objs,wd,source)
            t[prod]=source; openings[prod]=flat(parts); scopes[prod]=proj['main_scope']; saved[prod]=(objs,source,wd,vars_)
            row[prod]=dict(proj,task_bytes=len(source),declared_prompt_matches=digest(source)==m['prompt_sha256'],task_trailing_lf=source.endswith(b'\n'))
        row['task_c_d']=relation(t['codex'],t['dsh']); row['main_c_d']=relation(openings['codex'],openings['dsh']) if all(x=='compatible' for x in scopes.values()) else 'unknown'
        rows.append(row); pool[case]=saved
    n=lambda k:dict(Counter(row[prod][k] for row in rows for prod in ('codex','dsh')))
    tests=controls(pool); need(all(tests.values()),'planned control failed')
    for prod in ('codex','dsh'):
        need(all(isinstance(row[prod]['declared_prompt_matches'],bool) for row in rows),'bad digest witness shape')
    u=wrappers(src[BASE+'/tools/lab.py']); need(all(u.values()),'wrapper source observation differs')
    return {'source_paths':len(src),'source_objects':38,'formal_rows':10,'recipe_static_only':u,'scopes':n('main_scope'),'local_single':n('local_single'),'local_flat':n('local_flat'),
            'main_single':n('main_single'),'main_cross_pair':dict(Counter(row['main_c_d'] for row in rows)), 'declared_prompt_match':sum(row[p]['declared_prompt_matches'] for row in rows for p in ('codex','dsh')),
            'complete_http_observed':0,'controls':tests,'runs':rows,'parent_worlds':{'observed_objects_equal':True,'parent_received_exact_task':[True,False],'status':'hypothetical_non_identifiable'}}


def main():
    root=Path(sys.argv[1] if len(sys.argv)>1 else '.').resolve()
    print(json.dumps(meter(fixed(root,Path(__file__).with_name('pins.json'))),sort_keys=True,indent=2))


if __name__=='__main__':
    main()
