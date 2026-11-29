#!/usr/bin/env python3
"""Project declaration positions only; no tool/runner/model execution from the archives."""
import argparse
from collections import Counter
from copy import deepcopy
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess

PIN = 'be4cc71354a53c07f7a4e9c98f2783e6fe470c496e0c246c1ea6f7acee98b1ec'
COMMIT = 'da6d95557ca08ed09208c396b7eba9aa687e766b'
FORMAL = '3-表现现场/r1030-formal-a1'
REPEAT = '3-表现现场/r1031-variance-n3'
MATRIX = '5-评测报告/可重复性-n3-2026-10-29/verify-matrix-r1031-n3.json'
CASES = ('bird-ca-schools-15', 'dabstep-payments-10', 'exercism-py-6', 'lcb-recent-hard-4', 'tb-cargo-plan')
CENV = {'PATH': os.defpath + ':/opt/homebrew/bin:/usr/local/bin', 'GIT_NO_LAZY_FETCH':'1', 'GIT_NO_REPLACE_OBJECTS':'1', 'LC_ALL':'C'}
DISPLAY = frozenset(('deepseek-flash', 'low', 'deepseek', 'deepseek-official', 'responses', 'anthropic-messages'))
NA = 'unknown'


def require(b, what):
    if not b:
        raise ValueError(what)


def digest(b):
    return hashlib.sha256(b).hexdigest()


def dict_pairs(p):
    out = {}
    for key, value in p:
        require(key not in out, 'duplicate JSON field')
        out[key] = value
    return out


def nonjson(_):
    raise ValueError('nonfinite JSON')


def parse(b):
    return json.loads(b.decode('utf-8'), object_pairs_hook=dict_pairs, parse_float=Decimal, parse_constant=nonjson)


def obj(x):
    return x if type(x) is dict else {}


def string(x):
    if type(x) is str and x and not any(0xd800 <= ord(ch) <= 0xdfff for ch in x):
        return x
    return None


def natural(x):
    return x if type(x) is int and x > 0 else None


def boolean(x):
    return x if type(x) is bool else None


def mark(v):
    return None if v is None else v if type(v) in (int, bool) or v in DISPLAY else 'other_valid_label'


def comp(a, b):
    if a is None or b is None:
        return NA
    return 'equal' if type(a) is type(b) and a == b else 'different'


def conjunction(*rs):
    return 'different' if 'different' in rs else 'equal' if all(v == 'equal' for v in rs) else NA


def one(xs, what):
    xs = list(xs)
    require(len(xs) == 1, what)
    return xs[0]


def jsonl(b):
    require(b.endswith(b'\n') and 0 < len(b) <= 12_000_000, 'incomplete or oversized JSONL')
    rs = [parse(row) for row in b[:-1].split(b'\n')]
    require(rs and all(type(x) is dict and string(x.get('type')) for x in rs), 'JSONL envelopes')
    return rs


def fixed(root, path):
    data = path.read_bytes()
    require(digest(data) == PIN, 'fixed manifest digest mismatch')
    pins = parse(data)
    require(pins['commit'] == COMMIT and len(pins['files']) == 84, 'fixed manifest scope')
    def git(*args):
        return subprocess.check_output(['git', '-C', str(root), *args], env=CENV, timeout=10)
    src, oids = {}, set()
    for ent in pins['files']:
        p, oid = ent['path'], ent['oid']
        require(p not in src and re.fullmatch(r'[0-9a-f]{40}',oid), 'object coordinate')
        require(git('ls-tree', '--full-tree', '-z', COMMIT, '--', p) == f'100644 blob {oid}\t{p}\x00'.encode(), 'Git path not bound')
        b = git('cat-file', 'blob', oid)
        require((len(b),digest(b)) == (ent['bytes'],ent['sha256']), 'object byte or digest mismatch')
        src[p] = b
        oids.add(oid)
    require(len(oids) == 82, 'object census')
    return src


def entry_for(src, registry, matrix, case, arm, rep):
    base = f'{FORMAL}/runs/{arm}__{case}' if rep == 1 else f'{REPEAT}/{arm}/runs/{arm}__{case}__r{rep}'
    meta_path = base + '/meta.json'
    meta = parse(src[meta_path])
    require((meta.get('batch'),meta.get('product'),meta.get('form'),meta.get('case')) == (FORMAL.split('/')[-1] if rep==1 else REPEAT.split('/')[-1],arm,'cli',case), 'meta scope')
    cwd = string(meta.get('workspace')); require(cwd and cwd.startswith('/'), 'workspace shape')
    if rep == 1:
        old = one((r for r in registry if (r.get('category'),r.get('product'),r.get('case_id'))==('product_run',arm,case)), 'formal registry slot census')
        ident = old['identity']['value']
        require(old['identity']['state']=='known' and (ident['run_id'],ident['event_id'],ident['product'],ident['case_id']) == (meta['run_id'],old['event_id'],arm,case), 'formal identity key')
        rec_meta = one((s for s in old['sources'] if s.get('path')==meta_path), 'formal meta pointer')
        require(rec_meta['sha256']==digest(src[meta_path]), 'formal meta digest')
        facts = old['facts']; require(facts['model']['state']==facts['route']['state']=='known' and (facts['model']['value'],facts['route']['value'])==(meta['model'],meta['route']), 'formal fact and meta mismatch')
    else:
        old = one((r for r in matrix if (r.get('product'),r.get('case'),r.get('rep'))==(arm,case,rep)), 'repeat matrix slot census')
        require((old['run_dir'],old['run_id'],old['event_id'])==(base,meta['run_id'],meta['event_id']), 'repeat run identity')
        expect = rep if arm=='codex' else str(rep)
        require(type(meta['rep']) is type(expect) and meta['rep']==expect, 'repeat meta rep')
    route = obj(meta.get('route'))
    declared = {k:string(v) for k,v in {'model':meta.get('model'),'effort':meta.get('reasoning_effort'), 'provider':route.get('provider_id'), 'host':route.get('host'), 'protocol':route.get('wire_protocol')}.items()}
    return base, cwd, old, declared


def projection(rows):
    require(rows[0]['type']=='session_meta' and sum(r['type']=='session_meta' for r in rows)==1, 'Codex header census')
    h = obj(rows[0].get('payload'))
    a = [r.get('ordinal') for r in rows]
    require(all(type(x) is int for x in a) and all(x<y for x,y in zip(a,a[1:])), 'Codex ordinal order')
    require(string(h.get('cwd')) and string(h.get('session_id')), 'Codex session coordinates')
    events = [(i,obj(r.get('payload'))) for i,r in enumerate(rows) if r['type']=='event_msg']
    ai, start = one((x for x in events if x[1].get('type')=='task_started'), 'Codex start census')
    zi, end = one((x for x in events if x[1].get('type')=='task_complete'), 'Codex close census')
    key = string(start.get('turn_id'))
    require(key and start.get('root_turn_id')==key and end.get('turn_id')==end.get('root_turn_id')==key, 'Codex start/end root coordinate')
    ci, turn = one(((i,obj(r.get('payload'))) for i,r in enumerate(rows) if r['type']=='turn_context' and obj(r.get('payload')).get('turn_id')==key and obj(r.get('payload')).get('root_turn_id')==key), 'Codex matching turn context census')
    require(ai<ci<zi and turn.get('cwd')==h['cwd'], 'Codex context order or workdir')
    settings = obj(obj(turn.get('collaboration_mode')).get('settings'))
    model, model2 = string(turn.get('model')), string(settings.get('model'))
    effort, effort2 = string(turn.get('effort')), string(settings.get('reasoning_effort'))
    wid = h.get('context_window')
    wid_ok = type(wid) is dict and set(wid)=={'window_id'} and string(wid['window_id']) is not None
    return {'positions':[ai,ci,zi], 'provider':string(h.get('model_provider')), 'model':model, 'effort':effort, 'nested_model':model2, 'nested_effort':effort2, 'model_double':comp(model,model2),'effort_double':comp(effort,effort2),
            'window_object_shape':wid_ok,'root_context_window':natural(start.get('model_context_window')), 'cwd':h['cwd']}


def same_values_c(body, claim):
    return {k:comp(body[k],claim[k]) for k in ('model','effort','provider')}


def joint_c(body, claim):
    return conjunction(body['model_double'], body['effort_double'], *same_values_c(body,claim).values())


def cview(src, base, cwd, claim, record, rep):
    possibles = [k for k in src if k.startswith(base+'/agent-session/') and k.endswith('.jsonl')]
    all_rows = {k:jsonl(src[k]) for k in possibles}
    candidates = {k:projection(rs) for k,rs in all_rows.items()}
    selected = one((k for k,v in candidates.items() if v['cwd']==cwd), 'Codex exact-workdir retained candidate')
    local = candidates[selected]
    peer = NA
    if rep==1:
        pointer = one((q for q in record['sources'] if q.get('path') in candidates), 'formal archive pointer')
        p=pointer['path']; require(pointer['sha256']==digest(src[p]), 'formal named archive digest')
        peer = 'equal' if p==selected else 'different'
    nonmembers=[{'fields_equal':same_values_c(v,claim), 'joint_values':joint_c(v,claim),'eligible':False} for k,v in candidates.items() if k!=selected]
    pub = {k:(mark(local[k]) if k in ('provider','effort','model','nested_model','nested_effort') else local[k]) for k in local if k!='cwd'}
    pub.update(meta_match=same_values_c(local,claim), joint_vs_meta=joint_c(local,claim), qualified_count=1, all_paths=len(possibles), register_points_to_selected=peer, nonmember=nonmembers)
    return pub, all_rows, selected


def lineage(h):
    parent = string(h.get('parentSession')); depth=h.get('delegationDepth')
    if type(depth) is int and depth==0 and 'parentSession' not in h:
        return 'no_parent_declared'
    if type(depth) is int and depth>0 and parent and parent!=h.get('id') and string(h.get('origin')):
        return 'child_declared'
    return NA


def frame(rows):
    h = rows[0]
    require(h['type']=='session' and type(h.get('version')) is int and h['version']==4 and 'seq' not in h and string(h.get('cwd')) and string(h.get('id')), 'DSH session header')
    roots, context, headers = [], [], []
    current = None
    seen = set()
    for pos,r in enumerate(rows[1:]):
        a = r.get('data'); typ=r['type']
        require(type(r.get('seq')) is int and pos==r['seq'] and type(r.get('time')) is int and type(a) is dict and typ!='session', 'DSH envelope order')
        if typ=='turn/start':
            require(current is None and type(a.get('turn')) is int and a['turn'] not in seen, 'DSH turn start coordinate')
            seen.add(a['turn']); current={'start':pos,'end':None,'turn':a['turn'],'headers':[],'contexts':[]}; roots.append(current)
        elif typ=='turn/end':
            require(current is not None and type(a.get('turn')) is int and a['turn']==current['turn'], 'DSH turn end coordinate')
            current['end']=pos; current=None
        elif typ=='request/header':
            heads=(pos,a); headers.append(heads)
            if current is not None:
                current['headers'].append(heads)
        elif typ=='request/context':
            ctx=(pos,a); context.append(ctx)
            if current is not None:
                current['contexts'].append(ctx)
    require(roots and current is None, 'DSH root closure')
    return h, roots, headers, context


def dctx(record):
    p,r=(record if record else (None,{}))
    return {'position':p,'provider':string(r.get('provider')),'model':string(r.get('model')), 'context_window':natural(r.get('contextWindow'))}


def dhead(record):
    p,r=(record if record else (None,{}))
    h=obj(r.get('header')); c=obj(h.get('config')); adapter=obj(h.get('adapterDefaults'))
    return {'position':p, 'provider':string(c.get('provider')),'model':string(c.get('model')),'effort':string(c.get('reasoningEffort')), 'header_max_tokens':natural(c.get('maxTokens')), 'adapter_max_tokens_flag':boolean(adapter.get('maxTokens')), 'adapter_max_tokens_type':type(adapter['maxTokens']).__name__ if 'maxTokens' in adapter else 'missing'}


def dcompare(head, ctx):
    return {k:comp(head[k],ctx[k]) for k in ('model','provider')}


def dproject(rows, cwd, claim):
    h, roots, all_headers, all_contexts = frame(rows)
    require(h['cwd']==cwd, 'DSH exact-workdir relation')
    ancestry=lineage(h)
    table=[]
    for idx, root in enumerate(roots,1):
        hs,cs=root['headers'],root['contexts']; hp=dhead(hs[0] if len(hs)==1 else None); ctx=dctx(cs[0] if len(cs)==1 else None)
        old=[x for x in all_contexts if x[0]<root['start']]
        anchor=next((i for i,t in enumerate(roots,1) if old and t['start']<old[-1][0]<t['end']),None)
        selected=dict(ctx); origin='same_root' if len(cs)==1 else NA
        if not cs and old:
            selected,origin=dctx(old[-1]),'earlier_root' if anchor is not None else 'preamble_only'
        hc=dcompare(hp,ctx); selected_rel=dcompare(hp,selected)
        compare={k:comp(hp[k],claim[k]) for k in ('provider','model','effort')}
        conditional=selected['context_window'] is not None and all(v=='equal' for v in selected_rel.values())
        directly=ctx['context_window'] is not None and all(v=='equal' for v in hc.values())
        table.append({'ordinal':idx, 'range':[root['start'],root['end']], 'header_count':len(hs), 'context_count':len(cs), 'head':{k:mark(v) if k in ('provider','model','effort') else v for k,v in hp.items()},'direct_context':{k:mark(v) if k in ('provider','model') else v for k,v in ctx.items()}, 'head_vs_direct':hc,
         'head_vs_meta':compare, 'header_joint_vs_meta':conjunction(*compare.values()),'direct_complete_bound_value':directly,'sensitivity_source':origin, 'sensitivity_anchor_root':anchor if not cs and old else idx if len(cs)==1 else None,
         'sensitivity_position':selected['position'],'sensitivity_vs_header':selected_rel, 'sensitivity_context_window':selected['context_window'] if conditional else None})
    main_row=table[0] if ancestry=='no_parent_declared' and len(table)==1 else None
    return {'lineage':ancestry, 'header_outside':len(all_headers)-sum(r['header_count'] for r in table),'context_outside':len(all_contexts)-sum(r['context_count'] for r in table), 'roots':table,
            'main_model':main_row['head']['model'] if main_row else None,'main_effort':main_row['head']['effort'] if main_row else None,'main_header_joint_vs_meta':main_row['header_joint_vs_meta'] if main_row else NA,
            'main_context_direct':main_row['direct_context']['context_window'] if main_row and main_row['direct_complete_bound_value'] else None}


def dview(src, base, cwd, claim, record, rep):
    path=base+'/agent-session/session.public-derived.jsonl.zstd'; pin=parse(src[base+'/agent-session/privacy-provenance.json']); b=src[path]
    require(pin.get('status')=='privacy-derived-not-original' and (pin['derived_relative_filename'],pin['derived_bytes'],pin['derived_sha256'])==(path,len(b),digest(b)), 'DSH derived manifest mismatch')
    if rep==1:
        orig=one((s for s in record['sources'] if s.get('path')==pin['original_relative_filename']), 'formal DSH original digest declaration')
        require(orig['sha256']==pin['original_sha256'], 'formal DSH orig declaration mismatch')
    raw=subprocess.check_output(['zstd','-qdc','--memory=64MB'],input=b,env=CENV,timeout=10)
    rows=jsonl(raw)
    require(len(rows)==pin['verification']['event_count_derived'], 'DSH provenance row census')
    return dproject(rows,cwd,claim),rows


def refused(func):
    try:
        func()
    except (KeyError,TypeError,ValueError):
        return True
    return False


def controls(private):
    c=private[(1,'dabstep-payments-10','codex')]; _, cf, selected, cwd, claim=c
    near=one((a for q,a in cf.items() if q!=selected),'real same directory foreign control'); cb=projection(cf[selected]); cwrong=projection(near)
    require(cb['cwd']==cwd and cwrong['cwd']!=cwd,'real negative workdir')
    good=cf[selected]; ci=cb['positions'][1]; test={}
    test['true_neighbor_values_equal_but_cwd_not_equal']=joint_c(cwrong,claim)=='equal' and cwrong['cwd']!=cwd
    for name, mutation in [('model_missing',lambda p:p['collaboration_mode']['settings'].pop('model')), ('effort_numeric',lambda p:p['collaboration_mode']['settings'].update(reasoning_effort=1)),('effort_other_string',lambda p:p['collaboration_mode']['settings'].update(reasoning_effort='different_lab_label'))]:
        r=deepcopy(good); mutation(r[ci]['payload']); res=projection(r)
        test['codex_'+name]=res['effort']=='low' and res['model']=='deepseek-flash' and joint_c(res,claim)==('different' if name=='effort_other_string' else NA)
    r=deepcopy(good);r[ci]['payload']['turn_id']='different_turn'
    test['codex_wrong_turn_refused']=refused(lambda:projection(r))
    r=deepcopy(good);r[0]['payload']['context_window']['window_id']=258400; broken=projection(r)
    test['codex_window_id_numeric_does_not_inherit_model_number']=not broken['window_object_shape'] and broken['root_context_window']==cb['root_context_window']
    r=deepcopy(good);r[cb['positions'][0]]['payload']['model_context_window']={'window_id':'not_a_number'}; broken=projection(r)
    test['codex_numeric_missing_does_not_inherit_window_id']=broken['root_context_window'] is None and broken['window_object_shape']
    _, orig, w, cl=private[(1,'bird-ca-schools-15','dsh')]
    _, arch, _, cs=frame(orig); require(len(arch)==len(cs)==1,'DSH control basis')
    root=arch[0]; context_pos, hp=cs[0][0]+1,root['headers'][0][0]+1
    def edit_for(r):
        for i,event in enumerate(r[1:]): event['seq']=i
        return dproject(r,w,cl)
    r=deepcopy(orig); r.append(r.pop(context_pos)); changed=edit_for(r)
    test['same_value_post_root_not_a_context']=changed['context_outside']==1 and not changed['roots'][0]['direct_complete_bound_value'] and changed['roots'][0]['sensitivity_context_window'] is None
    r=deepcopy(orig);r.insert(context_pos+1,deepcopy(r[context_pos])); changed=edit_for(r)
    test['two_same_contexts_in_current_root_are_not_unique']=changed['roots'][0]['context_count']==2 and not changed['roots'][0]['direct_complete_bound_value']
    r=deepcopy(orig);r[hp]['data']['header']['adapterDefaults']['maxTokens']=1; changed=dproject(r,w,cl)
    test['adapter_int_one_not_boolean_true']=changed['roots'][0]['head']['adapter_max_tokens_flag'] is None and changed['roots'][0]['head']['adapter_max_tokens_type']=='int' and changed['roots'][0]['header_joint_vs_meta']=='equal'
    r=deepcopy(orig);r[hp]['data']['header']['config']['model']='different_lab_label'; changed=dproject(r,w,cl)
    test['wrapper_label_not_substituting_conflicting_local_model']=changed['roots'][0]['header_joint_vs_meta']=='different' and changed['roots'][0]['head_vs_direct']['model']=='different' and not changed['roots'][0]['direct_complete_bound_value']
    true_child, roots3, w3, cl3=private[(3,'dabstep-payments-10','dsh')]
    test['real_child_workdir_not_main']=roots3[0]['cwd']==w3 and true_child['lineage']=='child_declared' and true_child['main_model'] is None
    a,b=true_child['roots']; test['prior_context_same_but_not_direct']=a['direct_complete_bound_value'] and not b['direct_complete_bound_value'] and b['sensitivity_source']=='earlier_root' and b['sensitivity_context_window'] is not None
    h3=deepcopy(roots3); where=1+a['direct_context']['position']; h3[where]['data']['provider']='different_provider'; changed=dproject(h3,w3,cl3)['roots'][1]
    test['prior_context_conflicting_provider_not_admitted']=changed['sensitivity_vs_header']['provider']=='different' and changed['sensitivity_context_window'] is None
    require(all(test.values()),'calibration branch failed')
    return test


def count(values):
    return dict(sorted(Counter(values).items()))


def project(src):
    registry=parse(src[FORMAL+'/formal-a1-events.json'])['events']; matrix=parse(src[MATRIX])['runs']
    table, private, pairs=[] ,{},[]
    for rep in (1,2,3):
        for n,case in enumerate(CASES,1):
            result={}; raw_claims={}
            for arm in ('codex','dsh'):
                base,cwd,rec,claim=entry_for(src,registry,matrix,case,arm,rep); raw_claims[arm]=claim
                if arm=='codex':
                    local,raw,selected=cview(src,base,cwd,claim,rec,rep)
                    private[(rep,case,arm)]=(local,raw,selected,cwd,claim)
                else:
                    local,raw=dview(src,base,cwd,claim,rec,rep)
                    private[(rep,case,arm)]=(local,raw,cwd,claim)
                result[arm]=local
                table.append({'rep':rep,'case':f'Q{n}','product':arm,'wrapper':{k:mark(v) for k,v in claim.items() if k!='host'},'native':local,'http_capture':'not_in_scope','server_execution':NA})
            cv,dv=result['codex'],result['dsh']; cc,dc=raw_claims['codex'],raw_claims['dsh']
            lc=private[(rep,case,'codex')]; projection_c=projection(lc[1][lc[2]])
            # Compare true allowed strings rather than public coarsening tokens.
            dl=private[(rep,case,'dsh')]; _,d_roots,_,_=frame(dl[1]); dh=dhead(d_roots[0]['headers'][0]) if dv['lineage']=='no_parent_declared' and len(d_roots)==1 and len(d_roots[0]['headers'])==1 else {}
            local_compare={k:comp(projection_c[k],dh.get(k)) if cv[k+'_double']=='equal' else NA for k in ('model','effort')}
            pair=conjunction(*local_compare.values())
            strict_pair=(pair if cv['register_points_to_selected']=='equal' else NA) if rep==1 else 'not_applicable'
            pairs.append({'rep':rep,'case':f'Q{n}','wrapper_model':comp(cc['model'],dc['model']),'wrapper_effort':comp(cc['effort'],dc['effort']), 'wrapper_host':comp(cc['host'],dc['host']),'wrapper_protocol':comp(cc['protocol'],dc['protocol']),
                          'main_local_by_field':local_compare,'main_local_joint':pair,'strict_formal_if_direct_pointer':strict_pair, 'recorded_main_context_pair':comp(cv['root_context_window'],dv['main_context_direct']),
                          'context_numeric_comparison_scope':'literal declarations only; semantic/actual limits unknown'})
    c=[x['native'] for x in table if x['product']=='codex']; d=[x['native'] for x in table if x['product']=='dsh']; rr=[r for v in d for r in v['roots']]
    totals={'slots':len(table), 'pairs':len(pairs), 'wrapper_model':count(p['wrapper_model'] for p in pairs), 'wrapper_effort':count(p['wrapper_effort'] for p in pairs),'wrapper_host':count(p['wrapper_host'] for p in pairs),'wrapper_protocol':count(p['wrapper_protocol'] for p in pairs),
            'main_local_pairs':count(p['main_local_joint'] for p in pairs),'main_formal_pairs':count(p['main_local_joint'] for p in pairs if p['rep']==1),'strict_formal_pairs':count(p['strict_formal_if_direct_pointer'] for p in pairs if p['rep']==1),
            'c_fixed_paths':sum(v['all_paths'] for v in c),'c_local_joint_vs_meta':count(v['joint_vs_meta'] for v in c),'c_window_object_shape':sum(v['window_object_shape'] for v in c),'c_model_context_window_values':count(v['root_context_window'] for v in c),'c_true_nonmembers_same_values':sum(m['joint_values']=='equal' for v in c for m in v['nonmember']),
            'd_lineage':count(v['lineage'] for v in d), 'd_roots':len(rr),'d_header_single':sum(r['header_count']==1 for r in rr),'d_direct_context_single':sum(r['context_count']==1 for r in rr),'d_root_header_joint_vs_meta':count(r['header_joint_vs_meta'] for r in rr), 'd_main_header_joint_vs_meta':count(v['main_header_joint_vs_meta'] for v in d),
            'd_context_direct_complete':sum(r['direct_complete_bound_value'] for r in rr),'d_context_conditional_carry_complete':sum(r['sensitivity_context_window'] is not None for r in rr),'d_header_max_tokens_values':count(r['head']['header_max_tokens'] for r in rr),'d_adapter_bool_true':sum(r['head']['adapter_max_tokens_flag'] is True for r in rr),
            'd_context_direct_numeric_values':count(r['direct_context']['context_window'] for r in rr if r['direct_complete_bound_value']), 'http_slots_with_witness':0,'server_slots_with_witness':0}
    return {'sources':{'paths':len(src),'objects':82},'totals':totals,'slots':table,'pairs':pairs,'controls':controls(private)}


def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('--repo',type=Path,default=Path.cwd());a.add_argument('--pins',type=Path,default=Path(__file__).with_name('pins.json'));opts=a.parse_args()
    try:
        result=project(fixed(opts.repo,opts.pins))
    except (ValueError,KeyError,TypeError,UnicodeError,subprocess.SubprocessError) as e:
        a.exit(2,f'projection refused: {type(e).__name__}: {e}\n')
    print(json.dumps(result,ensure_ascii=False,indent=2,sort_keys=True,allow_nan=False))


if __name__=='__main__':
    main()
