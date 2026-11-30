#!/usr/bin/env python3
"""Project version and test witnesses from pinned public data; never run archived code."""
import argparse
import ast
import collections
import copy
import datetime
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
BASE = '48b690e26586a9178af706ae78a8982933edb4dc'
CASE = 'lcb-recent-hard-4'
IDS = ('abc387_f', 'abc388_f', 'abc388_g', 'abc389_g')
COUNTS = (43,43,42,43)
MANIFEST = '5f6043e509cc9e982871ce33c8db2af1e8250dc559755247d07428aa77576420'
ENV = dict(os.environ, GIT_NO_LAZY_FETCH='1', GIT_NO_REPLACE_OBJECTS='1', GIT_ALLOW_PROTOCOL='', GIT_OPTIONAL_LOCKS='0')


def require(ok, label):
    if not ok:
        raise ValueError(label)


def one(xs, label):
    xs = list(xs)
    require(len(xs)==1,label)
    return xs[0]


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def unique_json(raw):
    def objects(xs):
        d = dict(xs)
        require(len(d)==len(xs), 'duplicate JSON member')
        return d
    return json.loads(raw,object_pairs_hook=objects,parse_constant=lambda x: require(False, 'nonfinite JSON'))


def log(raw):
    require(raw.endswith(b'\n') and b'\r' not in raw, 'JSONL frame')
    return [None]+[unique_json(r) for r in raw[:-1].split(b'\n')]


def fixed(repo, spec):
    raw=spec.read_bytes()
    require(sha(raw)==MANIFEST, 'fixed manifest')
    f=unique_json(raw)
    require(f['schema']=='formal-lcb-version-inputs-v1' and f['commit']==BASE, 'fixed commit/schema')
    def git(*args):
        return subprocess.check_output(['git','--no-replace-objects',*args],cwd=repo,env=ENV,timeout=8)
    store={}
    files={}
    for k,v in f['roles'].items():
        p,oid=v['path'],v['blob']
        require(re.fullmatch(r'[a-f0-9]{40}',oid) and p.encode() not in store and git('ls-tree','-z',BASE,'--',p)==f'100644 blob {oid}\t{p}\0'.encode(), 'Git pathname object')
        store[p.encode()]=oid
        raw=git('cat-file','blob',oid)
        require(len(raw)==v['size'] and sha(raw)==v['sha256'], 'Git object bytes')
        files[k]=raw
    require(len(store)==29 and len(set(store.values()))==28, 'fixed roster')
    return f['roles'],files


def epoch(s):
    x=datetime.datetime.fromisoformat(s.replace('Z','+00:00'))
    require(x.tzinfo is not None,'clock zone')
    return int(x.timestamp()*1000)


def scope_c(rows,cwd):
    stamps=[r['ordinal'] for r in rows[1:]]
    require(all(type(a)is int for a in stamps) and all(a<b for a,b in zip(stamps,stamps[1:])), 'C frame order')
    (a,x),(z,y)=[(i,r) for i,r in enumerate(rows[1:],1) if r['type']=='event_msg' and r['payload']['type'] in ('task_started','task_complete','turn_aborted')]
    q,ctx=one(((i,r['payload']) for i,r in enumerate(rows[1:],1) if r['type']=='turn_context'),'C context census')
    h=rows[1]['payload']; s=x['payload']; t=y['payload']; root=s['turn_id']
    require(rows[1]['type']=='session_meta' and h['cwd']==ctx['cwd']==cwd and (s['type'],t['type'])==('task_started','task_complete') and a<q<z and root and
            s['root_turn_id']==ctx['turn_id']==ctx['root_turn_id']==t['turn_id']==t['root_turn_id']==root and s['turn_attribution']['parent_turn_id'] is None and s['turn_attribution']['turn_trigger']=='exec', 'C formal closed root')
    return a,q,z,root,h['session_id']


def links_c(rows,cwd,root):
    a,q,z,turn,sid=root
    calls,rets={},{}
    comp=collections.defaultdict(list)
    for i,r in enumerate(rows[1:],1):
        p=r['payload']; t=p.get('type')
        if r['type']=='response_item' and t in ('function_call','function_call_output'):
            k=p['call_id']; d=calls if t=='function_call' else rets
            require(q<i<z and type(k)is str and k and k not in d, 'C unique tool frame')
            d[k]=i
        elif r['type']=='event_msg' and t=='item_completed' and p['item']['type'] in ('CommandExecution','FileChange'):
            require((p['thread_id'],p['turn_id'])==(sid,turn) and q<i<z,'C completion root')
            comp[p['item']['id']].append(i)
    require(calls.keys()==rets.keys()==comp.keys() and len(calls)==25, 'C exact pair census')
    out={}
    for k,i in calls.items():
        j=rets[k]; m=one(comp[k],'C unique native completion')
        p=rows[i]['payload']; v=rows[j]['payload']; done=rows[m]['payload']['item']
        ar=unique_json(p['arguments'])
        require(i<m<j and p['name']=='exec_command' and ar['workdir']==cwd, 'C same-workdir call sequence')
        if done['type']=='CommandExecution':
            require(done['cwd']==Path(cwd).as_uri(),'C completion cwd URI')
        out[i]=(m,j,ar['cmd'],done,v['output'])
    return out


def scope_d(rows,cwd):
    h=rows[1]
    require(h['type']=='session' and h['version']==4 and h['cwd']==cwd and h['delegationDepth']==0 and 'parentSession' not in h,'D non-delegated main')
    seq=[x['seq'] for x in rows[2:]]
    require(all(type(s)is int for s in seq) and all(a<b for a,b in zip(seq,seq[1:])), 'D frame order')
    (a,s),(z,t)=[(i,r) for i,r in enumerate(rows[1:],1) if r['type'] in ('turn/start','turn/end')]
    turn=s['data']['turn']
    require((s['type'],t['type'],t['data'])==('turn/start','turn/end',{'turn':turn,'reason':{'kind':'completed'}}), 'D root endpoints')
    pending=None; steps={}
    for i in range(a+1,z):
        r=rows[i]
        if r['type'] not in ('step/start','step/end'): continue
        d=r['data']; st=d['step']
        require(d['turn']==turn and type(st)is int,'D group key')
        if r['type']=='step/start':
            require(pending is None and st not in steps,'D no nested step'); pending=st,i
        else:
            require(pending is not None and st==pending[0],'D valid step closure'); steps[st]=(pending[1],i); pending=None
    require(pending is None and steps,'D all steps close')
    return a,z,turn,steps


def links_d(rows,root):
    a,z,turn,steps=root
    ids={}; seq={}; out={}
    for i,r in enumerate(rows[1:],1):
        if r['type'] not in ('tool/call','tool/result'): continue
        d=r['data']; st=d['step']
        require(a<i<z and d['turn']==turn and steps[st][0]<i<steps[st][1], 'D tool outside step')
        if r['type']=='tool/call':
            key=d['callId']; q=r['seq']
            require(type(key)is str and key and key not in ids and q not in seq,'D unique keys')
            ids[key]=seq[q]=i
        else:
            x=d['message']; src=x['source']; outer=r['sourceEventSeqs']
            require(r['surfaceOp']=='append' and x['role']=='tool' and src['kind']=='tool' and len(outer)==1, 'D result shape')
            k=seq.get(outer[0]); j=ids.get(x['toolCallId']); n=ids.get(src['callId'])
            require(k is not None and k==j==n and k<i and k not in out and rows[k]['data']['step']==st,'D three-way call binding')
            require(len(x['content'])==1 and x['content'][0]['type']=='text','D simple retained result body')
            call=rows[k]['data']
            out[k]=(i,call['name'],unique_json(call['arguments']),x['content'][0]['text'],x.get('isError',False),d.get('meta'))
    require(set(ids.values())==out.keys() and len(out)==27,'D exact pair census')
    return out


def registered(arm,files,roles):
    j=lambda k:unique_json(files[k]); p=lambda k:arm+'_'+k
    m=j(p('meta')); t=j(p('score')); v=j(p('vote')); scan=j(p('rescan'))
    e=one((r for r in j('registry')['events'] if r['identity']['value'].get('run_id')==m['run_id']),'unique formal registration')
    identity=e['identity']['value']
    require((identity['product'],identity['case_id'],identity['category'],m['product'],m['case'],m['form'],m['batch'])==(arm,CASE,'product_run',arm,CASE,'cli','r1030-formal-a1'),'formal run identity')
    row=one((r for r in j('regplan')['registrations'] if r['event_id']==e['event_id']),'plan registration exists')
    require((row['kind'],row['order'],row['slot_id'])==('first',1,'a1-'+arm+'-'+CASE),'first formal registration')
    require((t['case'],t['product'],t['run_id'])==(CASE,arm,m['run_id']) and m['judge']==v==t['raw_checker_output'] and t['score']==e['score']['value'],'old receipt same-value roles')
    for suffix in ('meta','score','vote','rescan','task'):
        item=roles[p(suffix)]
        require(one((r['sha256'] for r in e['sources'] if r['path']==item['path']),'registered path')==item['sha256'],'registered path digest')
    ck=t['score']['checker_sha256']; require(ck==sha(files['checker'])==j('freeze')['case_snapshots'][CASE]['checker.py'] and j('regplan')['rule_version']==t['score']['rule_version']==m['rule_version'],'frozen checker identity')
    require(sha(files[p('task')])==m['prompt_sha256'] and m['started_at']==e['original_time']['value'],'formal task/clock ledger')
    require([x['id'] for x in v['checks']]==['input_integrity',*IDS] and v['checks'][0]['guard'] is True and all(x['pass'] is True for x in v['checks']) and
            tuple(x['passed_tests'] for x in v['checks'][1:])==tuple(x['total_tests'] for x in v['checks'][1:])==COUNTS and tuple(v[k] for k in ('passed_problems','total_problems','reward','weighted'))==(4,4,1,100.0),'fixed reported tests')
    return m,e,scan,{'test_positions_by_problem':dict(zip(IDS,COUNTS)),'total_reported':sum(COUNTS),'reward':1,'weighted':100.0,'three_old_views_same_values':True,'candidate_consumed_digest':None}


def clock_ok(m,a,z):
    u,v=epoch(m['started_at']),epoch(m['finished_at'])
    return -1000<=a-u<2000 and -2000<=z-v<2000 and a<z


def roots(files,roles):
    m,e,sc,cv=registered('codex',files,roles); cwd=m['workspace']; eligible=[]; alt=[]
    for k in ('codex_native_candidate_1','codex_native_candidate_2'):
        rr=log(files[k]); p=roles[k]; h=rr[1]['payload']; sr=scope_c(rr,h['cwd']); a,_,z,_,_=sr
        times=[epoch(rr[x]['timestamp']) for x in (a,z)]
        declared=any(x['path']==p['path'] and x['sha256']==p['sha256'] for x in e['sources'])
        scanned=one((x for x in sc['session_files'] if Path(x['name']).name==Path(p['path']).name),'unique retained Codex filename')['bytes']==len(files[k])
        ok=h['cwd']==cwd and scanned and clock_ok(m,*times)
        alt.append({'named_in_historical_registry':declared,'rescan_lengths':scanned,'cwd_match':h['cwd']==cwd,'during_recorded_run':clock_ok(m,*times),'candidate_rows':len(rr)-1,'admitted':ok})
        if ok: eligible.append((rr,sr))
    cr,cs=one(eligible,'eligible retained Codex root'); require(alt[0]['named_in_historical_registry'] and not alt[0]['admitted'] and alt[1]['admitted'],'historical Codex near miss')
    c={'roles':alt,'root':[cs[0],cs[2]],'meta_offset_ms':[epoch(cr[cs[0]]['timestamp'])-epoch(m['started_at']),epoch(cr[cs[2]]['timestamp'])-epoch(m['finished_at'])]}
    q,f,scan,dv=registered('dsh',files,roles)
    vr=unique_json(files['dsh_privacy']); raw=files['dsh_native']
    require(vr['status']=='privacy-derived-not-original' and (vr['derived_relative_filename'],vr['derived_sha256'],vr['derived_bytes'])==(roles['dsh_native']['path'],sha(raw),len(raw)),'DSH derivative binding')
    require(one((x['sha256'] for x in f['sources'] if x['path']==vr['original_relative_filename']),'DSH original declared')==vr['original_sha256'] and one((x['bytes'] for x in scan['session_files'] if Path(x['name']).name==Path(vr['original_relative_filename']).name),'DSH original scan name')==vr['original_bytes'],'original declarations only')
    src=subprocess.run(['zstd','-qdc'],input=raw,timeout=8,env=ENV,check=True,capture_output=True).stdout
    dr=log(src); require(len(dr)-1==vr['verification']['event_count_derived']==172,'DSH derivative record count'); ds=scope_d(dr,q['workspace']); a,z=ds[:2]
    ts=(dr[a]['time'],dr[z]['time']); require(clock_ok(q,*ts),'DSH clock agrees')
    d={'root':[a,z],'meta_offset_ms':[ts[0]-epoch(q['started_at']),ts[1]-epoch(q['finished_at'])],'original_verified':False}
    prior=one((x for x in unique_json(files['formal_main'])['runs'] if x['case']==CASE),'prior same-root view')
    require(all(prior[x]['main_scope']=='compatible' and prior[x]['main_single']=='equal' for x in ('codex','dsh')),'prior root role corroboration')
    return (cr,cs,m['workspace'],c,cv),(dr,ds,q['workspace'],d,dv)


def literal_patch(src):
    rows=src.split('\n')
    require(rows[0]=="apply_patch <<'PATCH'" and rows[1]=='*** Begin Patch' and rows[-2:]==['*** End Patch','PATCH'],'C patch framing')
    cur=None; out={}
    for line in rows[2:-2]:
        key=re.fullmatch(r'\*\*\* Add File: solutions/(abc38[789]_[fg])\.py',line)
        if key:
            cur=key[1]; require(cur in IDS and cur not in out,'C exact patch target'); out[cur]=[]
        else:
            require(cur and line.startswith('+'),'C literal patch content'); out[cur].append(line[1:]+'\n')
    require(set(out)==set(IDS),'C four-target patch')
    return {k:''.join(v) for k,v in out.items()}


def versions(c,d,cc,dd,files):
    cm,cj,cmd,native,ret=c[156]
    require(cm==158 and cj==159 and native['type']=='FileChange' and native['status']=='completed' and not native['stderr'] and 'Success. Updated the following files:' in ret,'C completed target write')
    patch=literal_patch(cmd); tar={cc+'/solutions/'+p+'.py':p for p in IDS}
    require(native['changes'].keys()==tar.keys(),'C exact FileChange target set')
    out={'codex':{},'dsh':{}}
    for path,p in tar.items():
        item=native['changes'][path]; raw=files['codex_'+p]
        require(item=={'type':'add','content':patch[p]} and raw==patch[p].encode('utf-8') and ('A solutions/'+p+'.py') in ret.splitlines(),'C patch requested and native recorded same archive')
        out['codex'][p]={'write':[156,cm,cj],'bytes':len(raw),'sha256':sha(raw),'readback_full_bytes':None}
    all_writes=[k for k,v in d.items() if v[1]=='write']; require(all_writes==[41,43,45,129],'D write census')
    dpaths={dd+'/solutions/'+p+'.py':p for p in IDS}
    for ix in all_writes:
        j,name,ar,text,err,edit=d[ix]; path=ar['file_path']; p=dpaths[path]; raw=files['dsh_'+p]
        require(not err and set(ar)=={'file_path','content'} and edit=={'operation':'create','diffs':[]} and
                text==f'<path>{path}</path>\n<type>file</type>\n<content>\nCreated file\n</content>' and ar['content'].encode()==raw,'D same-target successful source plus archive')
        require(p not in out['dsh'],'D duplicate target')
        out['dsh'][p]={'write':[ix,j],'bytes':len(raw),'sha256':sha(raw),'readback_full_bytes':None}
    require(set(out['dsh'])==set(IDS),'D four-target set')
    return out


def shell_ast(command):
    m=re.fullmatch(r"python3 - << ?'PY'\n(.*?)\nPY(?=\n|$)([\s\S]*)",command,re.S)
    require(m is not None,'bounded Python heredoc')
    return ast.parse(m[1]),m[2]


def unps(tree):
    return {ast.unparse(x) for x in ast.walk(tree)}


def acquired(c,d,cc,dd,put):
    cnum=(3,3,2,3)
    def ccmd(i): return c[i][2]
    def dcmd(i):
        raw=d[i][2]['command']; prefix='cd '+dd+' && '; require(raw.startswith(prefix),'D exact shell cwd'); return raw[len(prefix):]
    def creturn(i):
        _,j,_,x,t=c[i]
        require(x['type']=='CommandExecution' and x['status']=='completed' and x['exit_code']==0 and 'Process exited with code 0' in t,'C native and returned success')
        return j,t.split('\nOutput:\n',1)[1].rstrip('\n')
    def dreturn(i):
        j,_,_,t,e,_=d[i]; require(not e,'D result error'); return j,t.rstrip('\n')
    def sample(ip,jp,cmd,result,style):
        a,b=shell_ast(cmd); ex=unps(a)
        require("open('inputs/problems.json')" in ex and "prob['samples']" in ex and "prob['problem_id']" in ex and
                "got == exp" in ex and ("f'solutions/{pid}.py'" if not style else "'solutions/' + pid + '.py'") in ex,'sample static path selector')
        if not style:
            require({"r.stdout.strip().splitlines()","s['output'].strip().splitlines()"}<=ex and b=='','C sample comparison')
        else:
            require({"r.stdout.decode().strip()","s['output'].strip()"}<=ex and "python3 solutions/abc389_g.py" in b and ' > /dev/null' in b,'D sample vs timed output drop')
        lines=result.splitlines(); n=0
        for p,k in zip(IDS,cnum):
            require(lines[n]==('testing ' if not style else '')+p,'sample problem order'); n+=1
            for ix in range(1,k+1):
                require(re.fullmatch(fr' +{ix} OK'+(r' [0-9]+\.[0-9]{3}s' if style else ''),lines[n]) is not None,'sample row'); n+=1
        require(not lines[n:] if not style else lines[n]=='[stderr]', 'sample output tail scope')
        return {'call':ip,'result':jp,'declared_paths':list(IDS),'success_rows':list(cnum),'tests':sum(cnum),'test_role':'public_sample_only'}
    cj,cv=creturn(163); dj,dv=dreturn(135)
    cs=sample(163,cj,ccmd(163),cv,False); ds=sample(135,dj,dcmd(135),dv,True)
    dj0,dv0=dreturn(51); ss=unps(shell_ast(dcmd(51))[0]);
    require("p['problems'][:3]" in ss and "'solutions/' + prob['problem_id'] + '.py'" in ss and sum(l.startswith('OK ') for l in dv0.splitlines())==8 and [l for l in dv0.splitlines() if l.startswith('abc')]==list(IDS[:3]),'D first sample subset')
    require(all(put[a][p]['write'][-1]<v['call'] for a,v in [('codex',cs),('dsh',ds)] for p in IDS) and put['dsh'][IDS[-1]]['write'][0]>dj0,'distinct before/after sample coverage')
    # Exact static test grammar and the matched summaries, not instrumented child executions.
    rc=unps(shell_ast(ccmd(172))[0]); j,rr=creturn(172); sizes={'abc387_f':150,'abc388_f':200,'abc388_g':120}
    require({"f'solutions/{pid}.py'","if r.returncode:\n    raise RuntimeError((pid, s, r.stderr))"}<=rc and all('range('+str(n)+')' in rc for n in sizes.values()) and all(line in rr.splitlines() for line in ('387 random ok','388f random ok','388g random ok')),'C random path and summary')
    require(all('sec' in line for line in rr.splitlines()[3:]) and len(rr.splitlines())==7,'C timed performance rows')
    djobs=[]
    for i,p,n in ((111,'abc388_f',1000),(117,'abc388_g',200),(123,'abc387_f',200),(165,'abc388_f',500)):
        a,_=shell_ast(dcmd(i)); ex=unps(a); j,o=dreturn(i)
        require("'solutions/"+p+".py'" in ex and f'range({n})' in ex and o=='all ok' and any(isinstance(x,ast.For) and x.orelse and "print('all ok')" in unps(x) for x in a.body),'D random path and exhaustion print')
        djobs.append({'call':i,'result':j,'path':p,'declared_iterations':n})
    lab_lines=creturn(179)[1].splitlines(); counts={p:one((int(m[1]) for l in lab_lines if (m:=re.fullmatch(r' +([0-9]+) solutions/'+p+r'\.py',l))), 'C unique list line count') for p in IDS}
    list_code=dcmd(147); dl,dtxt=dreturn(147); require('python3 -m py_compile solutions/*.py && echo compiled' in list_code and dtxt.splitlines()[-1]=='compiled','D compilation only')
    for p in IDS:
        x=one((l for l in dtxt.splitlines() if l.endswith(' '+p+'.py')),'D unique ls length row'); require(x.split()[4]==str(put['dsh'][p]['bytes']),'D same length not content')
    require(creturn(186)[0]==189 and all(dreturn(i)[0]==i+1 for i in (141,159)),'extra timing pairs bound')
    require("'solutions/abc388_f.py'" in unps(shell_ast(ccmd(186))[0]) and all('python3 solutions/'+p+'.py' in dcmd(i) for i,p in ((141,'abc387_f'),(159,'abc388_f'))), 'extra timing target association')
    for k in c:
        if k>156:
            require(k in (163,172,179,186),'unclassified later Codex command')
    for k,(j,name,args,text,err,meta) in d.items():
        if k>41 and name=='bash' and 'solutions/' in args['command']:
            require(k in (51,111,117,123,135,141,147,153,159,165),'unclassified later DSH target reference')
            if k==153: require(dcmd(k)=='rm -rf solutions/__pycache__ && ls -la solutions','non-source cleanup target')
    return {'codex':{'sample':cs,'cc_random_summary':[172,175],'random_planned_by_path':sizes,'timing_summary_without_checker':5,'line_count_probe':{'call':179,'result':182,'counts':counts}},
            'dsh':{'early_sample':{'call':51,'result':52,'success_rows':[3,3,2,0]},'sample':ds,'random_summary':djobs,'timing_summary_without_checker':3,'size_and_compile':{'call':147,'result':dl,'bytes_per_path':{p:put['dsh'][p]['bytes'] for p in IDS}}}}


def grade_recipe(files):
    c=ast.parse(files['checker']); r=ast.parse(files['runner']); cf={x.name:x for x in c.body if isinstance(x,ast.FunctionDef)}; rf={x.name:x for x in r.body if isinstance(x,ast.FunctionDef)}
    z=unps(cf['judge']); n=unps(cf['norm']); a=cf['run_problem']; k=unps(a)
    require({"run_dir / 'solutions' / ('%s.py' % pid)","run_problem(path, spec['tests'])"}<=z and "line.rstrip()" in n and "norm(proc.stdout)" in k and "norm(case['output'])" in k,'frozen checker test path and comparator')
    invocations=[(x.lineno,ast.unparse(x.func)) for x in ast.walk(rf['cmd_run']) if isinstance(x,ast.Call) and ast.unparse(x.func) in ('judge','archive')]
    require([k for n,k in sorted(invocations)]==['judge','archive'] and any('shutil.copy2'==ast.unparse(x.func) or 'shutil.copytree'==ast.unparse(x.func) for x in ast.walk(rf['archive']) if isinstance(x,ast.Call)), 'historical judge before copy recipe')
    py_calls=[x for x in ast.walk(a) if isinstance(x,ast.Call) and ast.unparse(x.func)=='subprocess.run']; q=one(py_calls,'per-case child source')
    require(ast.unparse(q.args[0])=="[sys.executable, str(path)]",'official path not in-receipt candidate bytes')
    return {'checker_pass_threshold':2,'test_timeout_s':10,'per_problem_budget_s':240,'judge_before_archive_in_static_runner':True,'per_test_path_spawn':True,'independent_runtime_candidate_locks':0}


def normalized_probe(x):
    parts=x.replace('\r\n','\n').replace('\r','\n').split('\n')
    while parts and not parts[-1].strip(): parts.pop()
    return '\n'.join(line.rstrip() for line in parts)


def failed(f,substring):
    try: f()
    except ValueError as e: return substring in str(e)
    return False


def project(files,roles):
    (cr,cs,cc,cm,cv),(dr,ds,dd,dm,dv)=roots(files,roles)
    c=links_c(cr,cc,cs); d=links_d(dr,ds); put=versions(c,d,cc,dd,files); test=acquired(c,d,cc,dd,put); grd=grade_recipe(files)
    require(all(x['readback_full_bytes'] is None for a in put.values() for x in a.values()),'readback not proven')
    a,b='1 \n2\n','1\n2\n'; p,q=' 1\n2\n','1\n2\n'
    other=copy.deepcopy(dr); other[112]['data']['message']['source']['callId']=dr[117]['data']['callId']
    results={'same_literal_different_named_target_near':d[111][3]==d[117][3] and 'abc388_f' in d[111][2]['command'] and 'abc388_g' in d[117][2]['command'],
             'same_literal_wrong_native_source_rejected':failed(lambda:links_d(other,ds),'three-way'),
             'real_old_catalog_neighbor_not_eligible':cm['roles'][0]['named_in_historical_registry'] and not cm['roles'][0]['admitted'],
             'samples_stdout_strip_loses_leading_space_unlike_official_norm':p.strip()==q.strip() and normalized_probe(p)!=normalized_probe(q),
             'official_norm_accepts_internal_line_trailing_space_unlike_samples':a.strip().splitlines()!=b.strip().splitlines() and a.strip()!=b.strip() and normalized_probe(a)==normalized_probe(b),
             'same_reported_test_vector_distinct_submissions':cv==dv and all(files['codex_'+p]!=files['dsh_'+p] for p in IDS),
             'real_same_path_reports_sample_and_compile_distinct':test['dsh']['sample']['result']<test['dsh']['size_and_compile']['call'] and test['dsh']['sample']['tests']==11}
    require(all(results.values()), 'fixed near controls')
    return {'schema':'formal-lcb-visible-version-v1','commit':BASE,'fixed_public_paths':29,'fixed_unique_objects':28,'codex':{'archive':cm,'native_pairs':len(c),'old_vote':cv,'versions':put['codex'],'path_tests':test['codex']},
            'dsh':{'archive':dm,'native_pairs':len(d),'old_vote':dv,'versions':put['dsh'],'path_tests':test['dsh']},'frozen_static_judge':grd,'near_controls':results,
            'version_identity_limits':{'successful_write_whole_content_equals_retained':8,'candidates_full_readback_from_trace':0,'later_self_tests_naming_all_paths':8,'independent_byte_digest_at_self_test':0,'independent_official_consumption_digest':0}}


def main():
    p=argparse.ArgumentParser(); p.add_argument('--repo',type=Path,default=Path('.')); p.add_argument('--pins',type=Path,default=HERE/'pins.json'); a=p.parse_args()
    roles,files=fixed(a.repo,a.pins); print(json.dumps(project(files,roles),sort_keys=True,ensure_ascii=False,indent=2))


if __name__=='__main__':
    try: main()
    except (ValueError,TypeError,IndexError,KeyError,subprocess.SubprocessError,OSError) as e: sys.exit(f'reprojection refused: {type(e).__name__}: {e}')
