#!/usr/bin/env python3
"""Reproject fixed public rows and finite type words; never replay archived programs."""
import argparse
import ast
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys

COMMIT = '2bb76360ed6e24e155fa2ddd101cc39c8a48a9bc'
PIN = '3d3ee552dbe20b10628b49190a588deb35c82f03f2ee1d6ed8ed8f0fa5cdd6fe'
CASES = ('bird-ca-schools-15','dabstep-payments-10','exercism-py-6','lcb-recent-hard-4','tb-cargo-plan')
SLOTS = tuple(f'dsh__{c}__r{r}' for c in CASES for r in (1,2,3))
G = {s:(CASES[i//3],i%3+1) for i,s in enumerate(SLOTS)}
A, R = 'assistant/message','tool/result'
BLOCKS = {'thinking','text'}
BOUND = {'turn_start':'turn/start','turn_end':'turn/end','step_start':'step/start','step_end':'step/end'}
MUST = {*BOUND.values(),'tool/call'}
K = {*MUST,A,R}
ALLOWED_FLAT = MUST | BLOCKS | {R}
SPECIAL = {'k_result','k_desc','late_renderer','late_trace','late_explanation','formal_index','formal_root','prior_k_distance'}
RULE_RESULT = 'if ev.get(\'surfaceOp\') not in (None, \'append\'):'


class Unclear(ValueError):
    pass


def need(ok, name):
    if not ok:
        raise Unclear(name)


def once(seq, key):
    parts = list(seq)
    need(len(parts)==1,key)
    return parts[0]


def text(x):
    return type(x) is str and bool(x)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def canonical(d):
    return json.dumps(d,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8')


def unique(pairs):
    d = {}
    for k,v in pairs:
        need(k not in d,'duplicate JSON key')
        d[k]=v
    return d


def strict(blob):
    def nonjson(_):
        raise Unclear('non-JSON constant')
    return json.loads(blob.decode('utf-8','strict') if type(blob) is bytes else blob,
                      object_pairs_hook=unique,parse_constant=nonjson)


def jsonl(blob):
    cells=blob.split(b'\n')
    need(len(cells)>1 and len(blob)<=10_000_000 and cells[-1]==b'' and all(cells[:-1]),'JSONL framing/domain')
    values=[strict(l) for l in cells[:-1]]
    need(all(type(x) is dict and text(x.get('type')) for x in values),'JSONL object')
    return values


def local_env():
    d={k:v for k,v in os.environ.items() if not k.startswith(('GIT_','PYTHON'))}
    return dict(d,GIT_ALLOW_PROTOCOL='',GIT_NO_LAZY_FETCH='1',GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL=os.devnull,
                GIT_OPTIONAL_LOCKS='0',GIT_TERMINAL_PROMPT='0')


def locked(repo, mf):
    raw=mf.read_bytes(); need(sha(raw)==PIN,'pins digest')
    x=strict(raw); need(x['commit']==COMMIT and x['schema']=='public-flat-k-input-pins-v1','pins contract')
    roles= SPECIAL | {f'l:{s}:{t}' for s in SLOTS for t in ('full','meta')} | {f'f:{c}:{t}' for c in CASES for t in ('native','meta','provenance')}
    items=x['items']; need(set(items)==roles and len(roles)==53 and len({v['path'] for v in items.values()})==53,'pin roster')
    src={}
    def git(*args):
        return subprocess.check_output(['git','--no-replace-objects','-C',str(repo),*args],env=local_env(),timeout=10)
    for key,d in items.items():
        p,o=d['path'],d['oid']; need(not p.startswith('/') and ':' not in p and not set(p.split('/')) & {'','.','..'} and bool(re.fullmatch('[a-f0-9]{40}',o)),'relative pinned blob')
        need(git('ls-tree','--full-tree','-z',COMMIT,'--',p)==f'100644 blob {o}\t{p}\0'.encode(),'Git path to object')
        b=git('cat-file','blob',o)
        need(len(b)==d['bytes'] and sha(b)==d['sha256'],'Git object bytes')
        src[key]=b
    return items,src


def rule_witness(src):
    mod=ast.parse(src.decode('utf-8','strict'))
    fn=once((z for z in mod.body if isinstance(z,ast.FunctionDef) and z.name=='rebuild_full_stream'),'static renderer')
    loop=once((z for z in fn.body if isinstance(z,ast.For)),'renderer event loop')
    cond=once((z for z in loop.body if isinstance(z,ast.If)),'renderer dispatch')
    rules={}
    while cond is not None:
        t=cond.test
        need(isinstance(t,ast.Compare) and isinstance(t.left,ast.Name) and t.left.id=='t' and len(t.ops)==1 and isinstance(t.ops[0],ast.Eq) and isinstance(t.comparators[0],ast.Constant),'renderer fixture comparisons')
        typ=t.comparators[0].value; need(typ not in rules,'duplicate renderer arm'); rules[typ]=cond.body
        cond=once(cond.orelse,'renderer chain shape') if cond.orelse else None
    need(set(rules)==K|{'session'},'renderer dispatch scope')
    def emit(node):
        return [z.args[0] for x in node for z in ast.walk(x) if isinstance(z,ast.Call) and
                isinstance(z.func,ast.Attribute) and ast.unparse(z.func)=='events.append' and len(z.args)==1]
    def literals(d):
        need(isinstance(d,ast.Dict),'fixed emitted literal')
        return {k.value:v.value for k,v in zip(d.keys,d.values) if isinstance(k,ast.Constant) and isinstance(v,ast.Constant)}
    for p,n in BOUND.items():
        need(literals(once(emit(rules[n]),'status emitted once'))=={'type':'status','phase':p},'static status rule')
    for tag,f in (('session','session'),('tool/call','tool_call'),(R,'tool_result')):
        need(literals(once(emit(rules[tag]),'nonstatus emitted once'))['type']==f,'static nonstatus rule')
    f=once((z for z in rules[R] if isinstance(z,ast.If)),'result filter')
    need(ast.unparse(f.test)==RULE_RESULT[3:-1] and len(f.body)==1 and isinstance(f.body[0],ast.Continue),'static optional result gate')
    ab=once((z for z in rules[A] if isinstance(z,ast.For)),'assistant content loop')
    branches=once(ab.body,'assistant block dispatch')
    rejected=once(branches.orelse,'assistant second block dispatch')
    need(not rejected.orelse and [ast.unparse(z.test) for z in (branches,rejected)]==["block.get('type') == 'reasoning'","block.get('type') == 'text'"] and
         [literals(x)['type'] for x in emit(ab.body)]==['thinking','text'],'static assistant null/one/many blocks')
    tail=emit(fn.body[fn.body.index(loop)+1:]); need(literals(once(tail,'one trailing synthetic row'))=={'type':'final'},'static final rule')
    return True


def session_name(s):
    if not text(s): return None
    s=s.removeprefix('session-')
    return s if re.fullmatch('[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}',s) else None


def header(row):
    return session_name(row.get('sessionId')) if row.get('type')=='session' and text(row.get('cwd')) else None


def late_word(r):
    need(len(r)>2 and set(r[0])=={'type','sessionId','cwd'} and header(r[0]) is not None and
         set(r[-1])=={'type','text'} and r[-1]['type']=='final' and type(r[-1]['text']) is str,'first session/final role')
    w=[]
    for z in r[1:-1]:
        k=z['type']
        if k=='status':
            p=z.get('phase'); need(p in BOUND and type(z.get('turn')) is int,'flat phase')
            base={'type','phase','turn'}
            if p.startswith('step_'):
                base.add('step'); need(type(z.get('step')) is int,'flat step')
            if p=='turn_end':
                base.add('reason'); need(z.get('reason') is None or type(z['reason']) is str,'flat reason')
            if p=='step_end' and 'usage' in z:
                base.add('usage'); need(type(z['usage']) is dict,'flat usage shape')
            need(set(z)==base,'flat status keys'); w.append(BOUND[p])
        elif k in BLOCKS:
            need(set(z)=={'type','text'} and type(z['text']) is str,'flat block shape'); w.append(k)
        elif k=='tool_call':
            need(set(z)=={'type','callId','tool','input'} and text(z['callId']) and text(z['tool']),'flat call shape'); w.append('tool/call')
        elif k=='tool_result':
            need(set(z)=={'type','callId','result','status'} and text(z['callId']) and type(z['result']) is str and
                 z['status'] in ('error','completed'),'flat result shape'); w.append(R)
        else:
            raise Unclear('flat type outside renderer')
    return tuple(w)


def native_roster(k,tr):
    need(k['schema']=='mech-seq-v2-projection-v1' and k['protocol']['version']=='v2.1' and set(k['protocol']['partition']['K'])==K,'fixed K semantics')
    need(tr['kind']=='trace-accounting-summary' and tr['batch']=='r1109-mech-n3','trace correction roster roles')
    words={}; incidents={}; headers={}; corrections={}
    for z in k['slots']:
        s=z['slot']; w=z['k_sequence']; c,n=G[s]
        need(s not in words and type(z['rep']) is int and (z['case'],z['rep'])==(c,n) and z['status']=='ok' and
             re.fullmatch('[a-f0-9]{64}',z['trace_sha256']) and w and type(w) is list and set(w)<=K and
             type(z['k_event_count']) is int and len(w)==z['k_event_count'] and sha(canonical(w))==z['k_sequence_sha256'], 'K row field and digest')
        counts=Counter(w)
        need(all(type(z['type_counts'].get(t,0)) is int and counts[t]==z['type_counts'].get(t,0) for t in K),'K type census')
        words[s]=tuple(w); incidents[s]=z['trace_sha256']
    for t in tr['dsh']['incidents']:
        s=t['slot']; need(s not in headers and s in G and type(t['candidates']) is list and text(t['action']),'fixed trace candidate slots')
        key=session_name(once(t['candidates'],'unique declared slot candidate')); need(key is not None,'candidate key'); headers[s]=key
        p=t.get('new_sha'); corrected=bool(p is not None)
        if corrected:
            need(type(p) is str and re.fullmatch('[a-f0-9]{16}',p) and incidents[s].startswith(p),'old native replacement claim')
        corrections[s]=corrected
    need(set(words)==set(headers)==set(SLOTS) and len(set(headers.values()))==len(SLOTS) and sum(corrections.values())==3, 'K and candidate census')
    return words,headers,corrections


def declarations(meta, raw, rows, s):
    c,n=G[s]
    need((meta['case'],meta['product'],meta['form'])==(c,'dsh','cli'),'late meta case role')
    # A large share of the meta objects retain a copied formal batch label; it does not identify a repeat.
    a=meta.get('archived_stdout')
    if type(a) is not dict:
        return dict(path_role=None,bytes_match=None,rows_match=None,declares_no_caps=None,independent_digest=None)
    path=a.get('full_file'); raw_role=a.get('raw_file'); b=a.get('full_bytes'); n=a.get('full_lines')
    sha_fields=[k for k in ('full_sha256','full_digest','full_sha') if k in a]
    return dict(path_role=path=='agent.jsonl.full' and raw_role=='agent.jsonl' if type(path) is type(raw_role) is str else None,
                bytes_match=b==len(raw) if type(b) is int else None, rows_match=n==len(rows) if type(n) is int else None,
                declares_no_caps='caps removed' in a['full_method'] if type(a.get('full_method')) is str else None,
                independent_digest=None,fields_named_as_full_digest=len(sha_fields))


def anchor(a):
    return tuple(t for t in a if t in MUST)


def allocations(kw,fw):
    """Paths through fixed native indices; zero-block/absent outcomes do not add extra labels."""
    need(set(kw)<=K and set(fw)<=ALLOWED_FLAT and max(len(kw),len(fw))<=5000,'type relation domain')
    if anchor(kw)!=anchor(fw):
        return 0
    m=len(fw); prior=[1]+[0]*m
    for tag in kw:
        if tag==A:
            curr=[prior[0]]+[0]*m
            for j,t in enumerate(fw,1):
                curr[j]=prior[j]+(curr[j-1] if t in BLOCKS else 0)
        elif tag==R:
            curr=[prior[0]]+[prior[j]+(prior[j-1] if t==R else 0) for j,t in enumerate(fw,1)]
        else:
            curr=[0]+[prior[j-1] if t==tag else 0 for j,t in enumerate(fw,1)]
        prior=curr
        if not any(prior): break
    return prior[-1]


def project_formal(case,src,items,events):
    beg=f'f:{case}:'; compressed=src[beg+'native']; m=strict(src[beg+'meta']); p=strict(src[beg+'provenance'])
    row=once((d for d in events if (d['category'],d['product'],d['case_id'])==('product_run','dsh',case)),'formal registry unique')
    identity=row['identity']['value']; need((identity['run_id'],m['batch'],m['case'],m['product'],m['form'])==(m['run_id'],'r1030-formal-a1',case,'dsh','cli') and text(m.get('workspace')),'formal meta slot')
    prev=once((x for x in row['sources'] if x['path']==p['original_relative_filename']),'formal native original declaration')
    need(p['status']=='privacy-derived-not-original' and (p['derived_relative_filename'],p['derived_bytes'],p['derived_sha256'])==
         (items[beg+'native']['path'],len(compressed),sha(compressed)) and prev['sha256']==p['original_sha256'],'formal declaration pair')
    out=subprocess.run(['zstd','-qdc'],input=compressed,check=True,capture_output=True,env=local_env(),timeout=10).stdout
    q=jsonl(out); h=q[0]
    need(h['type']=='session' and h['version']==4 and h['cwd']==m['workspace'] and session_name(h['id']) is not None and len(q)==p['verification']['event_count_derived'] and
         sum(z['type']=='session' for z in q)==1,'formal derived header and row count')
    seq=[z.get('seq') for z in q[1:]]; need(all(type(x) is int for x in seq) and all(a<b for a,b in zip(seq,seq[1:])),'formal order')
    child=text(h.get('parentSession')) and type(h.get('delegationDepth')) is int and h['delegationDepth']>0
    need(child==(case=='dabstep-payments-10'),'formal calibration child role')
    # Exact type expansion computed directly from the fixed native fields, not from K-only grammar.
    kw=[]; fw=[]; placements=Counter(); nonk=0
    for z in q:
        k=z['type']
        if k not in K:
            nonk+=1; continue
        kw.append(k)
        if k in MUST:
            fw.append(k)
        elif k==R:
            if z.get('surfaceOp') in (None,'append'):
                fw.append(R); placements['visible_results']+=1
            else: placements['filtered_results']+=1
        else:
            message=z['data']['message']; c=message['content']; need(type(c) is list and all(type(x) is dict for x in c),'formal content shape')
            b=[{'reasoning':'thinking','text':'text'}[x['type']] for x in c if x.get('type') in ('reasoning','text')]
            fw.extend(b); placements['assistant_'+str(len(b))+'_blocks']+=1
    kw,fw=tuple(kw),tuple(fw); n=allocations(kw,fw)
    return kw,fw,dict(case=case,scope='child_calibration_only' if child else 'bound_formal_public_derivative',rows=len(q),k_rows=len(kw),flat_body_rows=len(fw),
                      other_native_rows=nonk,placements=dict(sorted(placements.items())),anchor_equal=anchor(kw)==anchor(fw),allocations=n,
                      same_declared_renderer_type_compatible=n>0)


def controls(words,flats,records,bound,expected,matrix,calibration):
    # Two different native words can both render a genuine type word. Insertion is hypothetical, not observed history.
    c,kw,fw=once((z for z in calibration if z[0]==CASES[0]),'fixed formal Bird control')
    i=kw.index('turn/start')+1; hidden_message=kw[:i]+(A,)+kw[i:]; hidden_result=kw[:i]+(R,)+kw[i:]
    truth=dict(virtual_zero_block_assistant_same_types=hidden_message!=kw and allocations(hidden_message,fw)>0,
               virtual_filtered_native_result_same_types=hidden_result!=kw and allocations(hidden_result,fw)>0)
    # Picking the earliest two actual distinct mandatory anchors ensures the word remains in the supported alphabet and the bag stays fixed.
    i,j=next((i,j) for i,t in enumerate(fw) if t in MUST for j in range(i+1,len(fw)) if fw[j] in MUST and fw[j]!=t)
    reordered=list(fw); reordered[i],reordered[j]=reordered[j],reordered[i]; removed=fw[:i]+fw[i+1:]
    truth['actual_calibration_swap_same_type_multiset_fails']=Counter(fw)==Counter(reordered) and allocations(kw,reordered)==0
    truth['actual_calibration_delete_mandatory_anchor_fails']=allocations(kw,removed)==0
    a=('turn/start',A,'turn/end'); b=('turn/start','thinking','turn/end'); am=('turn/start',A,A,'turn/end')
    truth['one_fixed_mapping_is_not_unique_native_word']=allocations(a,b)==1 and allocations(am,b)==2
    truth['optional_result_remains_ordered']=allocations(('turn/start',R,'tool/call','turn/end'),('turn/start','tool/call',R,'turn/end'))==0
    x,y,z,q='turn/start','step/start','step/end','turn/end'
    moved_a=(x,y,A,A,'tool/call',R,z,y,A,z,q)
    moved_b=(x,y,A,'tool/call',R,z,y,A,A,z,q)
    same_flat=(x,y,'thinking','tool/call',R,z,y,'text',z,q)
    truth['same_flat_and_same_native_type_counts_distinct_native_words']=(moved_a!=moved_b and Counter(moved_a)==Counter(moved_b) and
        allocations(moved_a,same_flat)==allocations(moved_b,same_flat)==2)
    prim=next((s for s in SLOTS if bound[s]==s and matrix[s][s]['allocations'] is not None and matrix[s][s]['allocations']>0),None)
    need(prim is not None,'real bound header control has no representative')
    peer=next(s for s in SLOTS if s!=prim and G[s][0]==G[prim][0]); old,*rest=records[prim]
    new=dict(old,sessionId=expected[peer]); perturbed=late_word([new,*rest]); old_flat=flats[prim]
    truth['real_retype_same_word_new_header_changes_role']=(header(new)==expected[peer] and header(old)==expected[prim] and
        perturbed==old_flat and allocations(words[prim],perturbed)==matrix[prim][prim]['allocations'])
    return truth,prim


def project(src,items):
    rules=rule_witness(src['late_renderer']); words,expected,changes=native_roster(strict(src['k_result']),strict(src['late_trace']))
    flat={}; records={}; bound={}; groups=[]; examined=[]; unknown=[]; raw_flats={}
    for s in SLOTS:
        base=f'l:{s}:'; raw=src[base+'full']; raw_flats[s]=raw
        rs=jsonl(raw); records[s]=rs; h=header(rs[0]); bound[s]=next((z for z in SLOTS if h is not None and expected[z]==h),None)
        try:
            wf=late_word(rs)
        except Unclear:
            wf=None; unknown.append(s)
        flat[s]=wf
        examined.append(dict(directory_slot=s,rows=len(rs),bytes=len(raw),header_candidate_slot=bound[s],nominal_header_equal=bound[s]==s,
                             header_role='same' if bound[s]==s else ('different' if bound[s] else 'unknown'),
                             k_original_replacement_declared=changes[s],type_domain='inside' if wf is not None else 'unknown',
                             native_type_counts=dict(sorted(Counter(words[s]).items())),flat_type_counts=None if wf is None else dict(sorted(Counter(wf).items())),
                             declarations=declarations(strict(src[base+'meta']),raw,rs,s)))
    for i,s in enumerate(SLOTS):
        twin=[z for z in SLOTS[i:] if raw_flats[s]==raw_flats[z]]
        if len(twin)>1 and s not in {z for g in groups for z in g}:
            groups.append(twin)
    matrix={}
    for s in SLOTS:
        f=flat[s]; row={}
        for n in SLOTS:
            k=words[n]; c=allocations(k,f) if f is not None else None
            row[n]={'same_anchor_word':None if f is None else anchor(k)==anchor(f),
                    'same_anchor_bag':None if f is None else Counter(anchor(k))==Counter(anchor(f)),
                    'allocations':c}
        matrix[s]=row
    for d in examined:
        s=d['directory_slot']; r=matrix[s]; h=bound[s]; a=r[s]['allocations']
        d.update(nominal_allocations=a,declared_header_candidate_allocations=None if h is None else r[h]['allocations'],
                 same_case_explanations=None if flat[s] is None else [k for k in SLOTS if G[k][0]==G[s][0] and r[k]['allocations']>0],
                 cross_case_explanations=None if flat[s] is None else [k for k in SLOTS if G[k][0]!=G[s][0] and r[k]['allocations']>0],
                 nominal_filtered_result_count=None if not a else words[s].count(R)-flat[s].count(R))
    ev=strict(src['formal_index'])['events']; need(len(ev)==10,'formal events denominator')
    proj=[]; cal=[]
    for c in CASES:
        try:
            kw,fw,p=project_formal(c,src,items,ev)
        except (Unclear,KeyError,TypeError):
            p=dict(case=c,scope='calibration_unknown',same_declared_renderer_type_compatible=None)
        else:
            cal.append((c,kw,fw))
        proj.append(p)
    t,where=controls(words,flat,records,bound,expected,matrix,cal)
    need(all(t.values()),'predeclared semantic control failed')
    tally=lambda name,pred: sum(r[name] is not None and pred(r[name]) for r in examined)
    cells=[a for r in matrix.values() for a in r.values()]; counts=[c['allocations'] for c in cells if c['allocations'] is not None]
    return dict(schema='public-rebuilt-vs-native-k-v1',source_paths=len(src),source_objects=len({x['oid'] for x in items.values()}),static_renderer_rules=rules,
                slots=examined,flat_exact_duplicate_groups=groups,flat_unknown_slots=unknown,comparison_matrix=matrix,
                tally=dict(flat_objects=len(set(raw_flats.values())),same_header=tally('nominal_header_equal',bool),header_role=dict(Counter(z['header_role'] for z in examined)),
                           declarations_by_field={k:sum(r['declarations'][k] is True for r in examined) for k in ('path_role','bytes_match','rows_match','declares_no_caps')},
                           allocation_cells={'positive':sum(x>0 for x in counts),'ambiguous':sum(x>1 for x in counts),'zero':len(counts)-sum(x>0 for x in counts),'unknown':len(cells)-len(counts)},
                           ordered_anchor_cells=sum(x['same_anchor_word'] is True for x in cells),bag_anchor_cells=sum(x['same_anchor_bag'] is True for x in cells),
                           nominal_type_compatible=tally('nominal_allocations',bool),header_candidate_type_compatible=tally('declared_header_candidate_allocations',bool),
                           nominal_both=sum(d['nominal_header_equal'] and bool(d['nominal_allocations']) for d in examined),
                           same_case_explanation_cardinality=dict(sorted(Counter(len(x['same_case_explanations']) for x in examined if x['same_case_explanations'] is not None).items())),
                           cross_case_explanation_cardinality=dict(sorted(Counter(len(x['cross_case_explanations']) for x in examined if x['cross_case_explanations'] is not None).items())),
                           formal_source_calibrations=sum(d['same_declared_renderer_type_compatible'] is True for d in proj)),
                formal_calibration=proj,controls=t,isolated_header_control_on=where,independently_bound_native_rendering=None,
                limitations=['counts are type allocations, not runs','flat role or type compatibility alone is not byte lineage','formal derivatives calibrate a rule on their own events only','historical score and old K stay unchanged'])


def main():
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--repo',type=Path,default=Path('.')); a=p.parse_args()
    try:
        items,x=locked(a.repo.resolve(),Path(__file__).with_name('pins.json')); value=project(x,items)
    except (ValueError,KeyError,TypeError,OSError,subprocess.SubprocessError) as e:
        print(f'reprojection refused: {type(e).__name__}: {e}',file=sys.stderr); raise SystemExit(2)
    print(json.dumps(value,ensure_ascii=False,indent=2,sort_keys=True,allow_nan=False))


if __name__=='__main__':
    main()
