#!/usr/bin/env python3
"""Data-only Bird retro-export projection. No archived code or commands run."""
import argparse
import ast
from collections import Counter
from copy import deepcopy
import hashlib
from itertools import combinations, product
import json
from pathlib import Path
import re
import subprocess
import sys

BATCH='r1109-mech-n3'
CASE='bird-ca-schools-15'
BASE='3-表现现场/'+BATCH
OLD='4-打分细则/判分收据同字节结构-2026-11-16'
REPORT='5-评测报告/竞品评测报告-v1.81.md'
COMMIT='f6b8f6c7a9e900bf85017f4759cbcfaad0b3deac'
DIGEST='4e6aeaa674d60bee0afc023f32c030298bb41a5ec1c636c88bc5d78aaf428945'
ROLES={'adjudication':'adjudication.json','full':'agent.jsonl.full','error':'checker-error-prefix.json',
       'checker_stdout':'checker.stdout.json','source_rescan':'integrity-rescan.json','meta':'meta.public-derived.json',
       'main_receipt':'score-receipt.json','task':'workspace/TASK.md','answer':'workspace/answers.jsonl'}
SCORES=('earned','possible','reward','checker_sha256','rule_version')
ECHO="cat answers.jsonl; echo '---META---'; cat meta.json"
MARK='---META---\n'

def require(condition, reason):
    if not condition: raise ValueError(reason)


def sha(raw): return hashlib.sha256(raw).hexdigest()


def unique(items):
    result={}
    for key,val in items:
        require(key not in result,'duplicate JSON member')
        result[key]=val
    return result


def bad_constant(value): raise ValueError('nonstandard JSON constant: '+value)


def parse(content):
    return json.loads(content,object_pairs_hook=unique,parse_constant=bad_constant)


def same(a,b):
    if type(a) is not type(b): return False
    if isinstance(a,dict): return a.keys()==b.keys() and all(same(a[k],b[k]) for k in a)
    if isinstance(a,list): return len(a)==len(b) and all(same(x,y) for x,y in zip(a,b))
    return a==b


def git(repo,*args):
    return subprocess.check_output(['git','--no-replace-objects','-C',str(repo),*args],stderr=subprocess.PIPE)


def slug(i): return f'dsh__{CASE}__r{i}'


def archive(i): return 'archive://launch-r1109/dsh/runs/'+slug(i)+'/workspace'


def load(repo, manifest):
    data=manifest.read_bytes(); require(sha(data)==DIGEST,'fixed manifest digest mismatch')
    m=parse(data); require(m['commit']==COMMIT and m['kind']=='bird-retro-export-fixed-public/1','manifest header')
    require(len(m['paths'])==36 and len({p['oid'] for p in m['paths'].values()})==29,'manifest dimensions')
    docs={}
    for path, row in m['paths'].items():
        key=COMMIT+':'+path
        require(git(repo,'rev-parse','--verify',key).decode().strip()==row['oid'],'fixed path object')
        raw=git(repo,'cat-file','blob',key)
        require(len(raw)==row['bytes'] and sha(raw)==row['sha256'],'fixed bytes')
        docs[path]=raw
    return docs


def path_diff(a,b,p=()):
    if type(a) is not type(b): return [p]
    if isinstance(a,dict):
        return [item for k in sorted(a.keys()|b.keys()) for item in ([p+(k,)] if k not in a or k not in b else path_diff(a[k],b[k],p+(k,))) ]
    if isinstance(a,list):
        if len(a)!=len(b): return [p]
        return [item for i,(x,y) in enumerate(zip(a,b)) for item in path_diff(x,y,p+(i,))]
    return [] if a==b else [p]


def exact_leaf(obj,digest):
    if isinstance(obj,dict): return sum(exact_leaf(v,digest) for v in obj.values())
    if isinstance(obj,list): return sum(exact_leaf(v,digest) for v in obj)
    return int(type(obj) is str and obj==digest)


def group(xs):
    seen=[]; labels=[]
    for x in xs:
        indices=[i for i,v in enumerate(seen) if same(v,x)]
        if not indices: indices=[len(seen)]; seen.append(x)
        labels.append(indices[0]+1)
    return labels


def answers(raw):
    rows=[]
    for line in raw.decode('utf-8').splitlines():
        if not line.strip(): continue
        item=parse(line); require(type(item) is dict and item.keys()=={'question_id','sql'},'answer shape')
        require(type(item['question_id']) is int and type(item['sql']) is str,'observed answer types')
        rows.append((str(item['question_id']).strip(),item['sql']))
    require(len(rows)==15 and len({r[0] for r in rows})==15,'answer coverage')
    return rows


def typed_trace(raw):
    pieces=raw.split(b'\n')
    require(pieces[-1]==b'' and all(pieces[:-1]),'public trace LF framing')
    rows=[parse(x) for x in pieces[:-1]]
    headers=[(i,row) for i,row in enumerate(rows,1) if row.get('type')=='session']
    require(len(headers)==1 and headers[0][0]==1,'trace session header')
    head=headers[0][1]
    require(type(head.get('sessionId')) is str and type(head.get('cwd')) is str,'typed trace header')
    return rows,head


def own_paths(checker,i):
    hits=[(k,row.get('note')) for k,row in enumerate(checker['checks']) if row.get('id')=='answers_file']
    if len(hits)!=1: return None
    index, note=hits[0]
    if checker.get('run_dir')!=archive(i) or note!=archive(i)+'/answers.jsonl': return None
    out=deepcopy(checker);out['run_dir']='SLOT_WORKSPACE';out['checks'][index]['note']='SLOT_ANSWER'
    return out


def function(tree,name):
    hits=[node for node in tree.body if isinstance(node,ast.FunctionDef) and node.name==name]
    require(len(hits)==1,'fixed static function')
    return hits[0]


def source_anchors(docs):
    ck=docs[BASE+'/frozen-checkers/'+CASE+'/checker.py'];run=docs[BASE+'/tools/lab-dsh.py']
    checker=function(ast.parse(ck),'parse_answers'); runner=ast.parse(run)
    shell=function(runner,'cmd_run'); arch=function(runner,'archive')
    lines=ck.decode().splitlines(); body='\n'.join(lines[checker.lineno-1:checker.end_lineno]); ar=run.decode().splitlines()
    loc={}
    for k,s in [('read_utf8','text = path.read_text(encoding="utf-8")'),('splitlines','for line in text.splitlines():'),('blank_skip','if not line.strip():'),('blank_skip_next','continue'),('count_increment','raw_lines += 1'),('json_parse','obj = json.loads(line)'),('exact_keys','if set(obj) != ANSWER_KEYS:'),('typed_entry','entries.append((str(qid).strip(), sql))')]:
        if k=='blank_skip_next':
            n=loc['blank_skip']+1; require(lines[n-1].strip()=='continue','blank branch'); loc[k]=n
        else:
            hits=[i for i in range(checker.lineno,checker.end_lineno+1) if s in lines[i-1]]
            require(len(hits)==1,'fixed parser line '+k); loc[k]=hits[0]
    require(list(loc.values())==sorted(loc.values()) and 'sql)' in body,'parser order')
    order={}
    for ident in ('judge','archive'):
        hits=[node.lineno for node in shell.body if isinstance(node,ast.Assign) and isinstance(node.value,ast.Call) and isinstance(node.value.func,ast.Name) and node.value.func.id==ident]
        require(len(hits)==1,'fixed direct runner call'); order[ident]=hits[0]
    require(order['judge']<order['archive'],'initial phase order')
    old_arch='\n'.join(ar[arch.lineno-1:arch.end_lineno]); require(all(y in old_arch for y in ('"raw_file": "agent.jsonl"','"full_file": "agent.jsonl.full"','"raw_checker_output": res')),'archive role source')
    note=docs[BASE+'/README.md'].decode(); prior=docs[OLD+'/EXECUTION-RECORD.md'].decode();report=docs[REPORT].decode()
    require('retro-judge' in note and '无法证明' in prior and 'B-STRUCTURAL-COINCIDENCE' in prior and '两次独立运行' in report,'fixed scope statements')
    return {'checker_parser_lines':loc,'initial_runner_call_lines':order,
            'raw_full_source_roles_distinct':True,'historical_structural_branch_not_reopened':True}


def versions(docs, fixed, rows, index):
    i=index+1; tag=slug(i); s=rows['main_receipt']; c=rows['checker_stdout']; m=rows['meta'];a=rows['adjudication'];b=rows['batch_adjudication'];rescan=rows['source_rescan'];error=rows['error']
    require(a['event_id']==b['event_id']==m['event_id'] and a['run_id']==b['run_id']==m['run_id'],'slot envelope')
    for r in (a,b):
        ins=r['identity'];require(ins['product']=='dsh' and ins['case_id']==CASE and ins['event_id']==r['event_id'] and ins['run_id']==r['run_id'],'typed declared slot')
    require(str(m['rep'])==str(i)==str(b['identity']['rep']) and (rescan['run']==tag),'slot number')
    require(s['checker_sha256']==sha(docs[BASE+'/frozen-checkers/'+CASE+'/checker.py']),'historical checker pin')
    require(type(s['assessed']) is int and s['assessed']==s['possible'] and type(s['reported']) is float and c['binary'] is True,'distinct recording meanings')
    require(type(s['reward']) is int and type(c['reward']) is int and all(type(s[k]) is int for k in ('earned','possible')),'score exact types')
    require(same([s['earned'],s['possible'],s['reward']],[c['correct'],c['n_questions'],c['reward']]),'historical score summaries')
    back=m['judge']; require(all(same(back[k],s[k]) for k in (*SCORES,'reported')),'backfill projection')
    require(type(back['artifact']) is str and type(back['provenance']) is str,'backfill role')
    require(a['final_adjudication']==b['final_adjudication']=='valid','retained verdict')
    require(type(error['error']) is str and 'checks' not in error,'initial error role')
    normalized=own_paths(c,i); require(normalized is not None,'bound checker role paths')
    old=fixed['receipts'][tag]; mt=fixed['mtime_matrix'][tag]
    old_tuple={k:s[k] for k in SCORES}
    ws=fixed['workspace'][tag]; ea=f'{BASE}/runs/{tag}/workspace/'
    have={n:(len(docs[ea+n]),sha(docs[ea+n])) for n in ('TASK.md','answers.jsonl')}
    want={r['path']:(r['size_bytes'],r['sha256']) for r in ws['files']}
    require(ws['exists'] is True and ws['file_count']==2 and len(ws['files'])==2 and have==want,'workspace claimed bytes')
    ws_agg=sha('\n'.join(n+'\x00'+have[n][1] for n in sorted(have)).encode())
    require(ws_agg==ws['aggregate_sha256'],'workspace aggregate formula')
    rpath=f'{BASE}/runs/{tag}/'+ROLES['main_receipt']; old_match=(len(docs[rpath]),sha(docs[rpath]))==(old['main']['size_bytes'],old['main']['sha256']);require(old_match,'main scope bytes')
    old_tuples={k:same(old[k]['tuple'],old_tuple) for k in ('main','retrorun')};require(all(old_tuples.values()),'old tuple summary')
    require(all(type(mt[k]['epoch']) is int and mt[k]['epoch']==old[k]['mtime_epoch'] for k in ('main','retrorun')),'old time labels registration')
    digest=have['answers.jsonl'][1]
    hits={k:exact_leaf(rows[k],digest) for k in ('main_receipt','checker_stdout','meta','adjudication','batch_adjudication','error')}
    return {'slot':i,'score':{k:s[k] for k in ('earned','possible','reward')}, 'public_main_matches_old_digest_and_length':old_match,
            'old_main_retrorun_tuple_matches':old_tuples,'old_reported_retro_bytes':old['retrorun']['size_bytes'],
            'old_retro_equivalence_basis':'hash_and_length_in_prior_projection_only','retained_workspace_claims_match':True,
            'checker_workdir_and_artifact_path_bound':True, 'candidate_digest_exact_leaf_hits':hits,
            'meta_judge_backfill_matches_six_receipt_leaves':True, 'meta_checker_label_matches_stdout':same(back['checker_version'],c['checker_version']),
            'old_error_has_missing_checks_and_string_error':True, 'slot_adjudication_has_own_rep':a['identity']['rep']==b['identity']['rep'],
            'slot_batch_adjudication_differing_leaves':[list(x) for x in path_diff(a,b)],
            'rescan_declares_lines':rescan['lines_scanned'],'rescan_repair_pointer_present':'trace_incident' in rescan,
            'consumed_candidate_bytes':None,'actual_producer':None}, normalized


def echo(rows):
    calls=[(i,r) for i,r in enumerate(rows,1) if r.get('type')=='tool_call' and r.get('tool')=='bash' and isinstance(r.get('input'),dict) and r['input'].get('command')==ECHO]
    if len(calls)!=1: return None
    c,call=calls[0]; key=call.get('callId')
    if type(key) is not str or not key:return None
    own=[(i,r) for i,r in enumerate(rows,1) if r.get('callId')==key]
    if len(own)!=2 or own[0][0]!=c or own[1][1].get('type')!='tool_result':return None
    j,result=own[1]; text=result.get('result')
    if result.get('status')!='completed' or type(text) is not str or text.count(MARK)!=1 or not text.split(MARK,1)[0].endswith('\n'):return None
    scopes=[(i,r) for i,r in enumerate(rows,1) if r.get('type')=='status' and r.get('phase') in ('turn_start','turn_end','step_start','step_end')]
    before=[x for x in scopes if x[0]<c];after=[x for x in scopes if x[0]>j]
    if not before or not after or any(c<i<j for i,_ in scopes):return None
    b,x=before[-1];e,y=after[0]
    if x['phase']!='step_start' or y['phase']!='step_end' or any(type(x.get(k)) is not int or not same(x.get(k),y.get(k)) for k in ('turn','step')):return None
    for k,v in (('turnId',x['turn']),('stepId',x['step'])):
        if (k in call)!=(k in result) or k in call and not same(call[k],result[k]):return None
    main,tail=text.split(MARK,1)
    try: adj=parse(tail);ans=answers(main.encode())
    except (TypeError,ValueError,UnicodeError):return None
    if type(adj) is not dict:return None
    return {'call_line':c,'reply_line':j,'status_step':[b,e], 'status_turn_step':[x['turn'],x['step']],
            'internal_fields':{'call_id_field':'callId','direct_turn_id': 'turnId' in call,'direct_step_id':'stepId' in call},
            'answer':main.encode(), 'meta':adj,'ordered_values':ans}


def step_shapes(trace1, trace3):
    def label(row):
        if row.get('type')!='tool_call': return 'not_a_call'
        d=row.get('input',{}); tool=row.get('tool'); cmd=d.get('command','')
        if tool=='read' and type(d.get('file_path')) is str:return 'structured_read_name_only'
        if tool!='bash' or type(cmd) is not str:return 'other'
        if cmd==ECHO:return 'exact_cat_and_meta_echo'
        if 'answers.jsonl' not in cmd:return 'directory_listing' if cmd.startswith('ls ') else 'other'
        if 'open(' in cmd and '.write(' in cmd:return 'explicit_answer_write_in_command_text'
        if 'open(' in cmd or 'wc -l' in cmd:return 'answer_check_in_command_text'
        return 'answer_name_in_command_text'
    return {'first_full_selected':[[k,label(trace1[k-1])] for k in (127,142)],
            'third_full_selected':[[k,label(trace3[k-1])] for k in (5,7,8,14,31,131,136)],
            'physical_filesystem_actions_proven':False}


def counterfactuals(trace, bound, values, out):
    c,e=bound['call_line']-1,bound['reply_line']-1
    def modified(kind):
        r=deepcopy(trace)
        if kind=='drop_answer_section':r[e]['result']=MARK+r[e]['result'].split(MARK,1)[1]
        elif kind=='drop_echo_reply':del r[e]
        elif kind=='wrong_call_id':r[e]['callId']='UNRELATED'
        elif kind=='duplicate_reply':r.insert(e,deepcopy(r[e]))
        elif kind=='status_wrong_scope':r[bound['status_step'][1]-1]['step']+=1
        elif kind=='drop_direct_pair_key':del r[e]['callId']
        elif kind=='wrong_attached_step':r[c]['stepId']='one';r[e]['stepId']='two'
        elif kind=='valid_blank':r[e]['result']='\n'+r[e]['result']
        else: raise ValueError('undefined fixture')
        return echo(r)
    c1={label:modified(label) is None for label in ('drop_answer_section','drop_echo_reply','wrong_call_id','duplicate_reply','status_wrong_scope','drop_direct_pair_key','wrong_attached_step')}
    altered=modified('valid_blank')
    c2={'fixed_echo_accepted':bound is not None,'different_bytes_same_ordered_parse_with_blank':altered['answer']!=bound['answer'] and altered['ordered_values']==bound['ordered_values'],
        'answer_cross_slot_exact_not_own_source':bound['answer']==values[1] and bound['answer']==values[2],
        'same_size_lines_but_wrong_session':out['frame'][1]['full_counts_match_meta'] and out['own_session'][1] is False,
        'equal_full_cross_slot_but_different_answers':out['partitions']['full']==[1,1,2] and out['partitions']['answer']==[1,2,2],
        'wrong_checker_slot_not_normalized':out['wrong_checker_role_rejected'], 'own_path_erasure_has_r2_r3_equality':out['normalized_stdout_classes']==[1,2,2]}
    worlds=[]
    # The countermodel keeps all fixed record coordinates and the ordered parsed answer;
    # it varies unobserved production and raw-consumption coordinates, not historical rows.
    expected=(out['partitions'], out['own_session'], out['echo']['same_as_retained_answers'],bound['ordered_values'])
    for producer,(checker,consumed) in product(('independent','shared'),(('retained_bytes',bound['answer']),('blank_variant_same_ordered_parse',altered['answer']))):
        public_image=(out['partitions'],out['own_session'],out['echo']['same_as_retained_answers'],answers(consumed))
        worlds.append({'origin':producer,'consumption':checker,'same_declared_evidence':public_image==expected})
    require(all(c1.values()) and all(c2.values()) and all(w['same_declared_evidence'] for w in worlds),'model controls')
    return {'checks':{**c1,**c2},'distinct_hypothetical_histories':worlds,'not_estimated_frequency':True}


def project(docs):
    s=[{k:docs[f'{BASE}/runs/{slug(i)}/{v}'] for k,v in ROLES.items()} for i in (1,2,3)]
    old=parse(docs[OLD+'/result.json']); reconcile=parse(docs[BASE+'/observe/trace-accounting-summary.json']);reg=parse(docs[BASE+'/adjudications.json']);lead=parse(docs[BASE+'/reviews/lead-integrity-review.json']);
    require(reconcile['batch']==BATCH and lead['batch']==BATCH and len(reg)==30,'historical roster')
    incidents=[];declared=[];streams=[];heads=[]; frames=[]; measures=[];norm=[]; objs=[]
    role={k:group([r[k] for r in s]) for k in ROLES}; blobs=[row['answer'] for row in s]
    for index,row in enumerate(s):
        i=index+1; tag=slug(i); found=[r for r in reconcile['dsh']['incidents'] if r.get('slot')==tag]
        require(len(found)==1 and len(found[0]['candidates'])==1 and type(found[0]['candidates'][0]) is str,'trace candidate declaration')
        incident=found[0];incidents.append(incident);declared.append(incident['candidates'][0]);stream,head=typed_trace(row['full']);streams.append(stream);heads.append(head['sessionId']);
        data={k:parse(v) for k,v in row.items() if k not in ('answer','full','task')};objs.append(data)
        cand=[r for r in reg if r.get('run_id')==data['adjudication']['run_id'] and r.get('event_id')==data['adjudication']['event_id']]
        require(len(cand)==1,'batch registry own exact key');data['batch_adjudication']=cand[0]
        m=data['meta']['archived_stdout'];require(m['full_file']=='agent.jsonl.full' and m['raw_file']=='agent.jsonl' and all(type(m[k]) is int for k in ('raw_bytes','raw_lines','full_bytes','full_lines')),'raw full declarations')
        hit=lead['tool_call_scan']['per_slot_function_call_hits'].get(tag); require(hit is None or type(hit) is int,'lead scan count only')
        frames.append({'slot':i,'direct_full_bytes':len(row['full']),'direct_full_rows':len(stream),'full_counts_match_meta':(len(row['full']),len(stream))==(m['full_bytes'],m['full_lines']),
                      'raw_bytes_lines_declaration_only':[m['raw_bytes'],m['raw_lines']], 'raw_source_not_resolved':True,
                      'repair_declared':str(incident.get('action','')).startswith('replaced with live session '), 'lead_has_override':tag in lead['verdicts'], 'lead_tool_scan_hits_declaration':hit})
        d,n=versions(docs,old,data,index); measures.append(d);norm.append(n)
    require(len(set(declared))==3,'three distinct declarations')
    matrix=[[type(h) is str and h==d for d in declared] for h in heads];own=[r[i] for i,r in enumerate(matrix)]
    decode=[answers(b) for b in blobs]; pairs=[]
    mtime=[old['mtime_matrix'][slug(i)] for i in (1,2,3)]
    for a,b in combinations(range(3),2):
        x,y=decode[a],decode[b];xx,yy=dict(x),dict(y); common=xx.keys()&yy.keys(); require(len(common)==15,'same identifier support')
        old_retro=[old['receipts'][slug(i+1)]['retrorun'] for i in (a,b)];lc=objs[a]['checker_stdout'];rc=objs[b]['checker_stdout']
        pairs.append({'pair':[a+1,b+1],'fixed_question_ids_in_same_order':[r[0] for r in x]==[r[0] for r in y],
                      'exact_decoded_sql_values_equal':sum(xx[k]==yy[k] for k in common), 'decoded_value_denominator':len(common),
                      'checker_stdout_differing_leaf_count':len(path_diff(lc,rc)),
                      'checker_stdout_differ_only_address_fields':set(path_diff(lc,rc))=={('run_dir',),('checks',1,'note')},
                      'checker_equal_after_bound_two_path_normalization':same(norm[a],norm[b]),
                      'old_retrorun_same_declared_hash_and_size':all(same(old_retro[0][k],old_retro[1][k]) for k in ('sha256','size_bytes')),
                      'old_main_and_retro_label_equal':{k:mtime[a][k]['epoch']==mtime[b][k]['epoch'] for k in ('main','retrorun')}})
    bound=echo(streams[2]);require(bound is not None,'target echo admission'); meta,eb=bound['meta'],bound['answer']
    r3={k:v for k,v in bound.items() if k not in ('meta','answer','ordered_values')}
    r3.update({'answer_bytes':len(eb),'same_as_retained_answers':[eb==r for r in blobs],
               'adjacent_meta_event_matches_slots':[meta.get('event_id')==o['meta']['event_id'] for o in objs],
               'adjacent_meta_rep_matches_slots':[same(meta.get('rep'),o['meta']['rep']) for o in objs],
               'adjacent_meta_run_id_present':'run_id' in meta,'logical_trace_window_not_checker_time':True})
    result={'schema':'bird-retro-export/1','commit':COMMIT,'public_paths':36,'public_objects':29,
            'partitions':role,'frame':frames,'session_match_matrix':matrix,'own_session':own,'score_layers':measures,'pair_comparisons':pairs,
            'normalized_stdout_classes':group(norm),'wrong_checker_role_rejected':own_paths(objs[1]['checker_stdout'],3) is None,
            'echo':r3, 'visible_command_shapes':step_shapes(streams[0],streams[2]),'static_sources':source_anchors(docs),
            'limits':{'private_durable_logs_resolved':False,'historic_code_executed':False,'actual_id_or_cause':None,'actual_judge_consumption':None}}
    result['controls']=counterfactuals(streams[2],bound,blobs,result)
    return result


def main():
    ap=argparse.ArgumentParser();ap.add_argument('--repo',type=Path,default=Path.cwd());ap.add_argument('--manifest',type=Path,default=Path(__file__).with_name('pins.json'));opts=ap.parse_args()
    try:
        outcome=project(load(opts.repo,opts.manifest))
    except (ValueError,KeyError,IndexError,TypeError,UnicodeError,OSError,subprocess.CalledProcessError) as issue:
        print('projection refused: '+type(issue).__name__+': '+str(issue),file=sys.stderr);return 2
    print(json.dumps(outcome,ensure_ascii=False,sort_keys=True,indent=2));return 0


if __name__=='__main__': raise SystemExit(main())
