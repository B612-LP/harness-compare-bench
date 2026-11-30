"""Read only a fixed public archive. Never import the old launcher, checker or submitted code."""
import ast
import copy
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import os

BIRD='bird-ca-schools-15'
LCB='lcb-recent-hard-4'
BASE='3-表现现场/r1105-bare-matrix/'
MODEL='deepseek-flash'
OUT={'reasoning':{'effort':'low'}}
BIRD_IDS=(28,36,62,83,87,12,23,24,25,26,27,31,5,11,17)
LCB_IDS=('abc387_f','abc388_f','abc388_g','abc389_g')
GUARDS=('input_integrity','answers_file','answers_schema','answers_coverage')
FILES={BIRD:('answers.jsonl',),LCB:tuple('solutions/'+k+'.py' for k in LCB_IDS)}
FIXED_ROLES={'summary':'RESULTS.md','preflight':'preflight-reasoning-pin.md','batch':'bare-matrix-events.json','extraction_incident':'batch-results.run1-extractor-bug.json','runner':'tools/bare_run_v2.py'}
REL={'request':'bare-request.json','response':'bare-response.json','meta':'meta.json','judge':'RESULTS_JSON/result.json'}
PIN='d1fec2a097404d91f8a6846b91e9cb9694436cbb8ad98f355cd5befd08a4218d'


def expect(x,label):
    if not x:
        raise ValueError(label)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def unique(pairs):
    out={}
    for k,v in pairs:
        expect(k not in out,'duplicate_json_key')
        out[k]=v
    return out


def bad_constant(name):
    raise ValueError('nonfinite_json_'+name)


def js(raw):
    if isinstance(raw,bytes):
        raw=raw.decode('utf-8',errors='strict')
    return json.loads(raw,object_pairs_hook=unique,parse_constant=bad_constant)


def objeq(a,b):
    return json.dumps(a,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)==json.dumps(b,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False)


def expected_roles():
    roles={k:BASE+v for k,v in FIXED_ROLES.items()}
    for case in FILES:
        roles[case+'@static_checker']='2-用例/'+case+'/checker.py'
        for arm,n in (('inline-low',3),('inline-default',1)):
            for i in range(1,n+1):
                role=f'{case}@{arm}@{i}'
                root=f'{BASE}runs/{arm}/{case}__r{i}/'
                roles.update({role+'@'+k:root+v for k,v in REL.items()})
                roles.update({role+'@artifact@'+k:root+k for k in FILES[case]})
    return roles


def fixed_objects(repo,pins):
    raw=Path(pins).read_bytes()
    expect(sha(raw)==PIN,'pins_hash')
    mf=js(raw)
    expect(mf['schema']=='bare-setting-archive-v1','pins_schema')
    commit=mf['commit']; roster=expected_roles()
    expect(re.fullmatch('[0-9a-f]{40}',commit) and set(roster)==set(mf['items']),'pins_roles')
    env={**os.environ,'GIT_NO_LAZY_FETCH':'1','GIT_OPTIONAL_LOCKS':'0','GIT_NO_REPLACE_OBJECTS':'1','GIT_TERMINAL_PROMPT':'0'}
    def git(*a):
        return subprocess.check_output(['git','--no-replace-objects','-c','protocol.allow=never','-C',str(repo),*a],env=env)
    loaded={}; unique_oids=set()
    for role,path in sorted(roster.items()):
        item=mf['items'][role]; oid=item['object']
        expect(item['path']==path and re.fullmatch('[0-9a-f]{40}',oid),'pins_identity')
        tab=(f'100644 blob {oid}\t{path}').encode()+b'\0'
        expect(git('ls-tree','-z',commit,'--',path)==tab,'pinned_tree_entry')
        v=git('cat-file','blob',oid)
        expect(len(v)==item['bytes'] and sha(v)==item['sha256'],'pinned_content')
        loaded[role]=v; unique_oids.add(oid)
    expect(len(loaded)==59 and len(unique_oids)==52,'pin_census')
    return loaded,{'commit':commit,'paths':len(roster),'unique_blobs':len(unique_oids),'pins_sha256':sha(raw)}


def static_runner(raw):
    tree=ast.parse(raw.decode('utf-8'))
    vals={a.targets[0].id:a.value for a in tree.body if isinstance(a,ast.Assign) and len(a.targets)==1 and isinstance(a.targets[0],ast.Name)}
    expect(ast.literal_eval(vals['MODEL'])==MODEL and ast.literal_eval(vals['LOW'])==OUT,'runner_visible_config')
    f=vals['FENCED']
    expect(ast.unparse(f.func)=='re.compile' and len(f.args)==2 and ast.unparse(f.args[1])=='re.S','fence_dialect')
    pattern=ast.literal_eval(f.args[0]); expect(pattern==r'```([A-Za-z0-9_+-]*)[ \t]*\n(.*?)```','fence_pattern')
    funcs={n.name:n for n in tree.body if isinstance(n,ast.FunctionDef)}
    call=funcs['call_api'].body
    expect(ast.unparse(call[0])=="body = {'model': MODEL, 'input': prompt}" and ast.unparse(call[1].test)=="arm == 'inline-low'" and not call[1].orelse and len(call[1].body)==1 and ast.unparse(call[1].body[0])=='body.update(LOW)' and ast.unparse(call[2])=='data = json.dumps(body, ensure_ascii=False).encode()','runner_body_template')
    setup=ast.unparse(funcs['run_one'])
    expect("'bare-request.json'" in setup and "'arm': arm, 'reasoning_param': LOW if arm == 'inline-low' else None" in setup and setup.index('call_api(prompt, key, arm)') < setup.index("'bare-request.json'"),'request_snapshot_not_wire')
    return re.compile(pattern,re.S),{'file_is_labeled_projection_not_wire':True,'body_recipe_keys':['model','input','reasoning only if explicit low'],'current_source_sha256':sha(raw),'historical_exact_body_or_headers_capture_verified':False}


def one_message(res):
    expect(res['object']=='response' and res['status']=='completed' and res['error'] is None and res['incomplete_details'] is None,'response_done')
    expect('output_text' not in res and [o['type'] for o in res['output']]==['reasoning','message'],'response_message_shape')
    msg=res['output'][1]
    expect(msg['role']=='assistant' and msg['status']=='completed' and len(msg['content'])==1,'response_assistant_status')
    node=msg['content'][0]
    expect(node['type']=='output_text' and isinstance(node['text'],str) and node['text'].strip(),'response_assistant_text')
    return node['text']


def slot_role(case,arm,rep,meta,event):
    suffix=f'r{rep}'; run=f'r1105/{arm}/{case}__r{rep}'
    expect(meta['run_id']==run and meta['batch']=='r1105-bare-matrix' and meta['case']==case and meta['arm']==arm,'meta_slot')
    expect(event['run_id']==run and event['event_id']==f'r1105:{arm}:{case}:{suffix}' and event['meta']==f'runs/{arm}/{case}__r{rep}/meta.json' and event['case']==case and event['arm']==arm and event['rep']==suffix and event['category']=='bare_model_probe','event_slot')


def request_recipe(req,arm):
    low=arm=='inline-low'
    expect(set(req)=={'model','input','arm','reasoning_param'} and req['arm']==arm and req['model']==MODEL and isinstance(req['input'],str),'archive_wrapper_shape')
    expect(objeq(req['reasoning_param'],OUT if low else None),'archive_reasoning_shape')
    body={'model':req['model'],'input':req['input']}
    if low:
        body.update(req['reasoning_param'])
    return body


def compare_body(low,default):
    q=dict(low)
    return ('reasoning' not in default and 'reasoning' in q and objeq(q.pop('reasoning'),OUT['reasoning']) and objeq(q,default))


def cv_fields(res,meta,event,arm,case):
    low=arm=='inline-low'; usage=res['usage']
    expect(res['model']==meta['model']==event['model']==MODEL and res['reasoning']=={'effort':'low' if low else None,'summary':None},'reported_effort')
    expect(meta['reasoning_param']==('reasoning.effort=low（预检钉死）' if low else '未传参（模型默认档）'),'meta_effort_label')
    expect(meta['tools']==res['tools']==[] and res['instructions'] is None and meta['permissions']['single_turn'] is True,'tool_or_system_declaration')
    rt=usage['output_tokens_details']['reasoning_tokens']; ct=usage['input_tokens_details']['cached_tokens']
    inp=usage['input_tokens']; out=usage['output_tokens']; total=usage['total_tokens']
    expect(all(type(i) is int and i>=0 for i in (rt,ct,inp,out,total)) and total==inp+out and rt<=out and ct<=inp,'usage_arithmetic')
    expect(objeq(usage,meta['usage']) and event['reasoning_tokens']==rt,'usage_corroboration_not_independence')
    recovered='postmortem' in meta
    expect((recovered== (case==BIRD)) and (meta['started_at'] is None)==recovered and (meta['duration_s'] is None)==recovered and objeq(meta['duration_s'],event['duration_s']),'incident_and_timing')
    settings={k:res[k] for k in ('model','background','instructions','tool_choice','tools','max_output_tokens','max_tool_calls','parallel_tool_calls','previous_response_id','service_tier','temperature','top_p','truncation','frequency_penalty','presence_penalty')}
    return {'returned_effort':res['reasoning']['effort'],'reasoning_tokens':rt,'cached_tokens':ct,'input_tokens':inp,'output_tokens':out,'total_tokens':total,'meta_reconstructed':recovered,'client_timing_reported':not recovered,'selected_server_response_field_fingerprint':sha(json.dumps(settings,sort_keys=True,ensure_ascii=False).encode())}


def old_vote(case,jg,meta,evt):
    expect(jg['case']==case and jg['checker_version']==meta['case_version'] and evt['final_adjudication']==meta['final_adjudication']=='V','old_judge_domain')
    expect(type(jg['reward']) is int and jg['reward'] in (0,1) and jg['reward']==evt['reward'] and objeq(jg['weighted'],evt['weighted']),'old_judge_event_numbers')
    checks={}
    for row in jg['checks']:
        key=row['id']; expect(key not in checks and type(row['pass']) is bool,'check_key_and_boolean')
        checks[key]=row
    if case==BIRD:
        ids=tuple('q'+str(i) for i in BIRD_IDS); guards=GUARDS
        expect(jg['guards_used']==list(guards) and jg['n_questions']==jg['n_tasks']==len(ids),'bird_guard_domain')
        extra={}
        nums=jg['correct'],jg['n_tasks']
    else:
        ids=LCB_IDS; guards=('input_integrity',)
        expect(checks['input_integrity']['guard'] is True and jg['total_problems']==len(ids),'lcb_guard_domain')
        extra={k:{c:checks[k][c] for c in ('passed_tests','total_tests','first_fail_index','fail_kind')} for k in ids}
        for k,x in extra.items():
            p,t,i=x['passed_tests'],x['total_tests'],x['first_fail_index']
            expect(type(p) is int and type(t) is int and type(i) is int and 0<=p<=t and t>0 and (p==t)==checks[k]['pass'],'lcb_test_summary')
        nums=jg['passed_problems'],jg['total_problems']
    expect(set(checks)==set(ids)|set(guards),'old_check_domain')
    vector={k:checks[k]['pass'] for k in ids}; gvector={k:checks[k]['pass'] for k in guards}
    fails=[k for k in ids if not vector[k]]
    if case==BIRD:
        expect(jg['failed_questions']==[k[1:] for k in fails],'failed_question_roster')
    expect(nums==(sum(vector.values()),len(ids)) and round(100*nums[0]/nums[1],2)==jg['weighted'],'weighted_arithmetic')
    expect(all(gvector.values()) and jg['reward']==int((nums[0]/nums[1] if case==BIRD else nums[0])>=jg['threshold']),'old_threshold_with_true_guards')
    return {'tasks':list(nums),'weighted':jg['weighted'],'reward':jg['reward'],'guards':gvector,'by_id':vector,'failed':fails,'test_detail':extra,'checker_version':jg['checker_version']}


def bird_rows(raw):
    rows={}
    for ln in raw.splitlines():
        row=js(ln)
        expect(set(row)=={'question_id','sql'} and type(row['question_id']) is int and isinstance(row['sql'],str),'bird_answer_row')
        k=row['question_id']; expect(k not in rows,'bird_duplicate_question'); rows[k]=row['sql']
    expect(set(rows)==set(BIRD_IDS),'bird_answer_roster')
    return rows


def projected_artifacts(text,case,rx):
    spans=list(rx.finditer(text))
    if case==BIRD:
        expect(len(spans)==1 and spans[0].group(1).lower()=='jsonl','bird_one_jsonl_fence')
        out=(spans[0].group(2).strip()+'\n').encode()
        bird_rows(out)
        return {FILES[case][0]:out},'one_jsonl_fence', {FILES[case][0]:'fenced#0 逐行可解析 ×15'}
    expect(len(spans)==len(FILES[case]) and all(m.group(1).lower()=='python' for m in spans),'lcb_exact_python_roster')
    offset=0; valid_marks={}; markerish=0
    for line in text.splitlines(keepends=True):
        line_without_eol=line.rstrip('\r\n')
        m=re.match(r'\s*FILE:\s*(\S+)',line_without_eol)
        if m is not None:
            markerish+=1; k=m[1].strip('`')
            expect(k in FILES[case] and k not in valid_marks,'lcb_target_marker_identity')
            # Exact supported messages use only LF; position is in characters, not bytes.
            valid_marks[k]=offset+len(line_without_eol)
        offset+=len(line)
    expect('\r' not in text,'lcb_line_endings_outside_selected_dialect')
    if markerish:
        expect(set(valid_marks)==set(FILES[case]),'lcb_partial_marker_roster')
        use={}; taken=set()
        for k,off in valid_marks.items():
            candidates=[p for p in spans if p.start()>=off and p.start() not in taken]
            expect(bool(candidates),'lcb_no_post_marker_fence')
            pick=candidates[0]
            expect(all(not off<n<pick.start() for n in valid_marks.values()),'lcb_wrong_marker_window')
            taken.add(pick.start()); use[k]=pick
        notes={k:f'FILE 标记精确配对（fenced@{m.start()}）' for k,m in use.items()}
        rule='four_positioned_file_markers'
    else:
        use=dict(zip(FILES[case],spans)); notes={k:'顺序兜底（无 FILE 标记）' for k in use}; rule='four_fences_only_by_declared_order'
    return {k:m.group(2).encode() for k,m in use.items()},rule,notes


def raises(f,code):
    try:
        f()
    except ValueError as e:
        return str(e)==code
    return False


def project(src,seal):
    rx,runner=static_runner(src['runner']); events=js(src['batch']); incident=js(src['extraction_incident'])
    expect(events['batch']=='r1105-bare-matrix' and events['schema_version']=='1' and len(events['events'])==17,'old_event_roster')
    ev={r['run_id']:r for r in events['events']}; expect(len(ev)==17,'unique_event_slots')
    expect(len(incident)==17 and sum(set(r)=={'error'} for r in incident)==7,'anonymous_incident_entries')
    expect('原始请求/响应体未逐份存档' in src['preflight'].decode() and 'thinking 档位在易/中题上无结果面敏感性' in src['summary'].decode(),'old_claim_and_probe_scope')
    # Parse only for source-shape publicity, never import or execute a checker.
    for case in FILES:
        nodes=ast.parse(src[case+'@static_checker'].decode()).body
        expect(any(isinstance(n,ast.FunctionDef) and n.name=='judge' for n in nodes),'checker_source_shape')
    slots={}; seen_response_ids=set(); dossiers={}; artifacts={}; recipes={}; reqs={}
    for case in FILES:
        for arm,n in (('inline-low',3),('inline-default',1)):
            for rep in range(1,n+1):
                slot=f'{case}@{arm}@{rep}'
                req,res,meta,jg=(js(src[slot+'@'+k]) for k in REL)
                evt=ev[f'r1105/{arm}/{case}__r{rep}']
                slot_role(case,arm,rep,meta,evt)
                body=request_recipe(req,arm); prompt=body['input'].encode()
                expect(meta['prompt_sha256']==sha(prompt) and meta['prompt_bytes']==len(prompt),'documented_prompt_bytes')
                expect(isinstance(res['id'],str) and res['id'] and res['id'] not in seen_response_ids,'distinct_stored_response_ids')
                seen_response_ids.add(res['id'])
                text=one_message(res)
                use,rule,notes=projected_artifacts(text,case,rx)
                expect(objeq(meta['protocol']['answer_to_artifacts'],notes),'metadata_artifact_projection_mode')
                named={k:src[slot+'@artifact@'+k] for k in FILES[case]}
                expect(use==named,'response_artifact_exact_bytes')
                if case==BIRD:
                    bird_rows(named['answers.jsonl'])
                else:
                    for k,v in named.items():
                        ast.parse(v.decode('utf-8'),filename=k)
                recipes[slot]=body; reqs[slot]=req; dossiers[slot]=(meta,evt); artifacts[slot]=named
                slots[slot]={
                    'visible_request':{'stored_keys':sorted(req),'archive_reasoning_param_is_null':req['reasoning_param'] is None,'reconstructed_body_contains_reasoning':'reasoning' in body,'input_utf8_bytes':len(prompt),'input_sha256':sha(prompt)},
                    'response_report':cv_fields(res,meta,evt,arm,case),
                    'assistant_output':{'utf8_bytes':len(text.encode()),'extraction_rule':rule,'artifact_matches_stored_bytes':len(named),'artifact_bytes':{k:len(v) for k,v in named.items()}},
                    'old_vote':old_vote(case,jg,meta,evt)
                }
    pairs=[]
    for case in FILES:
        default=f'{case}@inline-default@1'
        for r in (1,2,3):
            low=f'{case}@inline-low@{r}'; ls,ds=slots[low],slots[default]
            la,da=artifacts[low],artifacts[default]
            lv,dv=ls['old_vote'],ds['old_vote']; lr,dr=ls['response_report'],ds['response_report']
            row={'case':case,'low_repeat':r,'same_archived_input_utf8':reqs[low]['input'].encode()==reqs[default]['input'].encode(),
                 'archive_changed_top_level_members':[k for k in sorted(reqs[low]) if not objeq(reqs[low][k],reqs[default][k])],
                 'single_member_visible_body_by_current_recipe':compare_body(recipes[low],recipes[default]),
                 'same_selected_response_metadata':lr['selected_server_response_field_fingerprint']==dr['selected_server_response_field_fingerprint'],
                 'old_reward_matches':lv['reward']==dv['reward'],'old_weighted_matches':lv['weighted']==dv['weighted'],
                 'changed_old_task_bools':[k for k in lv['by_id'] if lv['by_id'][k]!=dv['by_id'][k]],
                 'same_old_guard_bools':lv['guards']==dv['guards'],'same_old_reported_test_counts':lv['test_detail']==dv['test_detail'] if case==LCB else None,
                 'different_artifact_files':[k for k in FILES[case] if la[k]!=da[k]],
                 'default_minus_low_reasoning_tokens':dr['reasoning_tokens']-lr['reasoning_tokens'],'default_minus_low_cached_tokens':dr['cached_tokens']-lr['cached_tokens']}
            if case==BIRD:
                lq,dq=(bird_rows(a['answers.jsonl']) for a in (la,da))
                row['different_literal_sql_qids']=[k for k in BIRD_IDS if lq[k]!=dq[k]]
            else:
                row['different_python_asts']=[k for k in FILES[case] if ast.dump(ast.parse(la[k]))!=ast.dump(ast.parse(da[k]))]
            pairs.append(row)
    qlow=BIRD+'@inline-low@1'; qdef=BIRD+'@inline-default@1'; second=BIRD+'@inline-low@2'
    null_body={**recipes[qdef],'reasoning':None}
    alter=copy.deepcopy(reqs[qlow]); alter['input']+=' '
    controls={
        'explicit_null_not_missing_in_serialized_body_model':not compare_body(recipes[qlow],null_body),
        'one_input_byte_change_cannot_be_normalized_away':not compare_body(request_recipe(alter,'inline-low'),recipes[qdef]),
        'same_prompt_wrong_slot_meta_rejected':reqs[qlow]==reqs[second] and raises(lambda:slot_role(BIRD,'inline-low',1,dossiers[second][0],dossiers[qlow][1]),'meta_slot'),
        'actual_equal_Bird_weight_and_vote_not_sql_identity':pairs[0]['old_weighted_matches'] and not pairs[0]['changed_old_task_bools'] and bool(pairs[0]['different_literal_sql_qids']),
        'actual_equal_LCB_every_vote_not_source_identity':all(p['old_weighted_matches'] and not p['changed_old_task_bools'] and p['same_old_reported_test_counts'] and bool(p['different_artifact_files']) for p in pairs if p['case']==LCB),
        'all_six_explicit_predeclared_comparisons':len(pairs)==6 and len({(p['case'],p['low_repeat']) for p in pairs})==6
    }
    expect(all(controls.values()),'projection_controls')
    return {'scope':{**seal,'stored_slots':8,'default_slots':2,'planned_pair_rows_not_trials':6,'distinct_stored_response_ids':len(seen_response_ids),'incident_initial_anonymous_errors':7,'matched_reconstructed_meta_in_scope':4,'confirmed_runtime_wire_or_effective_setting':False,'runtime_checker_input_digest_independent':False,'zero_new_requests':True},'recipe':runner,'slots':slots,'paired_views':pairs,'controls':controls}


def main():
    if len(sys.argv)!=3:
        raise SystemExit('usage: reproduce.py REPOSITORY PINS')
    try:
        src,seal=fixed_objects(Path(sys.argv[1]),sys.argv[2]); out=project(src,seal)
    except (OSError,ValueError,KeyError,TypeError,IndexError,SyntaxError,subprocess.CalledProcessError) as e:
        raise SystemExit(f'reprojection refused: {type(e).__name__}: {e}') from None
    print(json.dumps(out,indent=2,ensure_ascii=False,sort_keys=True,allow_nan=False))


if __name__=='__main__':
    main()
