#!/usr/bin/env python3
"""Read fixed public Git objects only; no historical or product execution."""
import argparse
import copy
import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from decimal import Decimal
from fractions import Fraction
from pathlib import Path, PurePosixPath

PIN_SHA = '26defbeb002d29e40fdf0776067d0762c5f36da006d2070e7903efb11f4ea58a'
BASE = '3-表现现场/r20261103-input-bytes'
FIXTURE_SHA = 'fed57592028c9d8a9180c2b97f74a3cd5e0daa841aab244cf4aad78fe44626a2'
ARMS = ('bounded', 'inline')
FIELDS = ('system', 'messages', 'tools')
TOOL = 'fixture_output'
SLOT_FILES = {'run-meta.json', 'end.json', 'capture/tool-output.txt',
              *(f'capture/{n}-{f}' for n in ('01','02') for f in ('meta.json','request.raw','request.json')),
              'capture/01-response.sse'}


def need(ok, tag):
    if not ok:
        raise ValueError(tag)


def sha(b): return hashlib.sha256(b).hexdigest()


def obj(pairs):
    d = dict(pairs)
    need(len(d) == len(pairs), 'duplicate JSON member')
    return d


def bad_constant(s): raise ValueError('non-finite JSON number')


def dec(raw):
    return json.loads(raw.decode('utf-8','strict') if isinstance(raw, bytes) else raw,
                      object_pairs_hook=obj, parse_constant=bad_constant, parse_float=Decimal)


def canonical(x):
    return json.dumps(x, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode('utf-8')


def length(x): return len(canonical(x))


def picked(r): return {k:r[k] for k in FIELDS}


def keypairs(rs, key, label):
    d = {key(v):v for v in rs}
    need(len(d)==len(rs), label)
    return d


def fixed(repo, manifest):
    b=manifest.read_bytes()
    need(sha(b)==PIN_SHA,'pins digest')
    p=dec(b)
    need(p['schema']=='threshold-clock-leaf-v1' and re.fullmatch('[a-f0-9]{40}',p['commit']), 'manifest schema')
    f=p['items']
    env=dict(os.environ, GIT_ALLOW_PROTOCOL='', GIT_NO_LAZY_FETCH='1', GIT_NO_REPLACE_OBJECTS='1', GIT_OPTIONAL_LOCKS='0')
    def git(*args):
        return subprocess.check_output(['git','--no-replace-objects','-C',str(repo),*args], env=env, stderr=subprocess.DEVNULL)
    paths={}
    for k,a in sorted(f.items()):
        name=a['path']; pth=PurePosixPath(name); oid=a['oid']
        need(pth.as_posix()==name and not pth.is_absolute() and '..' not in pth.parts and name not in paths and re.fullmatch('[a-f0-9]{40}',oid), 'pin identity')
        need(git('rev-parse','--verify',f"{p['commit']}:{name}").decode().strip()==oid, 'tree object address')
        raw=git('cat-file','blob',oid)
        need(len(raw)==a['bytes'] and sha(raw)==a['sha256'],'blob projection')
        paths[name]=raw
    return {k:paths[a['path']] for k,a in f.items()},f,p['commit']


def utc(t):
    v=datetime.fromisoformat(t)
    need(v.tzinfo is not None and v.utcoffset() is not None,'timezone is absent')
    d=v-datetime(1970,1,1,tzinfo=timezone.utc)
    return Decimal(d.days*86400+d.seconds)+Decimal(d.microseconds).scaleb(-6)


def sec(t): return format(t,'f')


def index_name(i,a): return f'confirm-b{i:02d}-{a}'


def clocks(rows, plan, frozen):
    ids=[x['slot'] for x in plan]
    need(len(set(ids))==len(ids)==len(rows) and set(ids)==set(rows),'clock roster')
    for k,v in rows.items():
        cr,st,x0,x1,y0,y1,en=v
        need(frozen<cr<st<en,'process clock order')
        need(x0<x1<y0<y1,'relay clock order')
        need(st<=x0 and y1<=en,'relay windows not within recorded process bounds')
    keys={
        'creation':[k for k,v in sorted(rows.items(), key=lambda kv:kv[1][0])],
        'process':[k for k,v in sorted(rows.items(), key=lambda kv:kv[1][1])],
        'relay':[k for k,v in sorted(rows.items(), key=lambda kv:kv[1][2])],
    }
    need(all(v==ids for v in keys.values()),'clock order disagrees with freeze')
    gaps={label:[rows[b][s]-rows[a][e] for a,b in zip(ids,ids[1:])]
          for label,s,e in [('process',1,6),('relay',2,5),('creation_after_previous_exit',0,6)]}
    need(all(x>0 for v in gaps.values() for x in v),'overlap or tied adjacent capture bounds')
    return {**{f'{k}_ordered_slots':v for k,v in keys.items()},
            'seconds_after_frozen_until_first_created':sec(rows[ids[0]][0]-frozen),
            'all_12_recorded_windows_open_close_in_expected_order':True,
            'gaps_seconds':{k:{'all':list(map(sec,v)),'min':sec(min(v)),'max':sec(max(v))} for k,v in gaps.items()},
            'not_client_latency_background_or_isolation_evidence':True}


def sse_first(raw):
    # This public derivative re-frames parsed event JSON as one data line, not
    # the original transport frames or chunk boundaries.
    payload=raw.decode('utf-8','strict')
    need(payload.endswith('\n\n') and '\r' not in payload,'first SSE derivative framing')
    stream=[]
    for frame in payload[:-2].split('\n\n'):
        need(frame.startswith('data: ') and '\n' not in frame,'first SSE frame')
        stream.append(dec(frame[6:]))
    need(stream[0]['type']=='message_start' and stream[-1]['type']=='message_stop' and
         sum(x['type']=='message_start' for x in stream)==sum(x['type']=='message_stop' for x in stream)==1,'first SSE message boundary')
    starts=[(j,x) for j,x in enumerate(stream) if x['type']=='content_block_start' and x['content_block']['type']=='tool_use']
    need(len(starts)==1,'first SSE unique tool use')
    j,x=starts[0]; t=x['content_block']; i=x['index']
    stops=[k for k,y in enumerate(stream) if y['type']=='content_block_stop' and y['index']==i]
    deltas=[(k,y['delta']) for k,y in enumerate(stream) if y['type']=='content_block_delta' and y['index']==i]
    need(len(stops)==1 and j<stops[0] and bool(deltas) and all(j<k<stops[0] and d['type']=='input_json_delta' for k,d in deltas),'first SSE tool closure')
    need(t['name']==TOOL and isinstance(t['id'],str) and bool(t['id']) and t['input']=={},'first SSE tool fields')
    deltap=[x['delta'] for x in stream if x['type']=='message_delta']
    need(len(deltap)==1 and deltap[0]['stop_reason']=='tool_use','first SSE tool stop reason')
    need(dec(''.join(d['partial_json'] for _,d in deltas))=={},'first SSE tool arguments')
    return t['id']


def bound_leaf(before, after, first_id):
    need(set(before)==set(after) and all(before[k]==after[k] for k in before if k!='messages'),'non-history drift')
    h=before['messages']; j=after['messages']; n=len(h)
    need(n==1 and h[0]['role']=='user' and len(j)==n+2 and h==j[:n], 'prefix or new messages')
    a,u=j[n:]
    need(set(a)==set(u)=={'role','content'} and [a['role'],u['role']]==['assistant','user'],'assistant and tool-result order')
    need([q['type'] for q in a['content']]==['thinking','tool_use'] and [r['type'] for r in u['content']]==['tool_result'],'unique appended call and result')
    thinking, use=a['content']; (result,)=u['content']
    need(set(thinking)=={'type','thinking','signature'} and all(isinstance(thinking[k],str) for k in ('thinking','signature')),'thinking content fields')
    need(set(use)=={'type','id','name','input'} and use['name']==TOOL and use['input']=={} and use['id']==first_id,'first response / repeated tool occurrence')
    need(set(result)=={'type','tool_use_id','is_error','content'} and result['is_error'] is False and result['tool_use_id']==first_id,'tool result refers to different call')
    need(len(result['content'])==1,'not a single result leaf')
    (leaf,)=result['content']
    need(set(leaf)=={'type','text'} and leaf['type']=='text' and isinstance(leaf['text'],str),'result text leaf')
    need(type(after['tools']) is list and len(after['tools'])==1 and after['tools'][0]['name']==TOOL and after['tools'][0]['input_schema']=={'type':'object','properties':{},'additionalProperties':False},'unique tool schema')
    return a,u,thinking,use,leaf


def replacing(after, v):
    n=copy.deepcopy(after)
    n['messages'][-1]['content'][0]['content'][0]['text']=v
    return n


def rendered(source, text, arm, change):
    raw=text.encode('utf-8')
    if arm=='inline':
        need(raw==source and change==[],'inline is not the whole fixture')
        return len(source),0
    x,y=source[:864],source[-864:]
    need(source.find(x)==source.rfind(x)==0 and source.find(y)==source.rfind(y)==len(source)-864, 'ambiguous source windows')
    need(raw.startswith(x+b'\n\n[...]\n\n'+y) and raw.find(y)==raw.rfind(y)==873,'bounded preview fixed source windows')
    need(change==[{'field_kind':'filesystem_path_in_string','source_utf8_bytes':119,'operation':'same_UTF8_length_ASCII_P_placeholder'}] and raw.count(b'P'*119)==1, 'bounded preview privacy declaration')
    return 1728,len(raw)-1728


def checked_slot(slot, events, deriv, old, pub, files):
    i,a=slot['block'],slot['arm']; k=slot['slot']; p=f'{BASE}/runs/{k}/'
    need(a in ARMS and k==index_name(i,a),'slot label')
    cur={role.split(':',1)[1]:b for role,b in files.items() if role.startswith(k+':')}
    need(set(cur)==SLOT_FILES,'slot file roster')
    for f,b in cur.items():
        h=pub[p+f]; need(h['bytes']==len(b) and h['sha256']==sha(b), 'public publication mismatch')
    ev=events[k]; m=dec(cur['run-meta.json']); end=dec(cur['end.json']); v=old[k]
    shared={'run_id':k,'logical_slot_id':k,'attempt_id':k+'-attempt-1','product':'dsh','phase':'confirmation','track':'research','category':'product_run','arm':a,'mode':'live'}
    for x in (ev,m,v): need(all(x[j]==l for j,l in shared.items()), 'slot role differs')
    need(ev['source_meta_sha256']==m['source_meta_sha256']==pub[p+'run-meta.json']['source_sha256'] and
         ev['source_end_sha256']==sha(cur['end.json'])==pub[p+'end.json']['source_sha256'],'metadata source claims')
    need(ev['admitted_to_formal'] is False and ev['upstream_requests']==ev['captured_requests']==end['captured_requests']==v['request_count']==2 and
         end['timeout'] is False and ev['fixture_called'] is end['fixture_called'] is v['primary_valid'] is True and
         end['exit_code']==ev['process_exit_code']==v['process_exit_code']==0,'confirm closed')
    needs={'public_derived':True,'model':'deepseek-flash','skills':'off','reasoning_setting':'low','request_limit':2,'actual_reasoning_controlled':False,
           'server_input_visible':False,'product_version_pin':'0.2.0-rc.2','instrument_id':'identity-buffered-relay-v2',
           'max_inline_tokens':{'inline':1000000,'bounded':512}[a],'contract_id':'mechanism-input-bytes-20261103-identity-v2',
           'condition_id':f'dsh-{a}-fixture35767-low'}
    need(all(m[f]==x for f,x in needs.items()),'nominal condition')
    need(v['max_inline_tokens']==m['max_inline_tokens'] and v['reasoning_setting']==m['reasoning_setting'],'nominal metadata link')
    fx=cur['capture/tool-output.txt']; fxp=pub[p+'capture/tool-output.txt']
    need(sha(fx)==fxp['source_sha256']==v['fixture_sha256']==FIXTURE_SHA and len(fx)==fxp['source_bytes']==v['B_fixture']==35767,'same source fixture')
    checks=[]; bodies=[]; ls=[]; observed=[]
    for attempt in (1,2):
        n=f'{attempt:02d}'; raw=f'capture/{n}-request.raw'; pretty=f'capture/{n}-request.json'; id=f'capture/{n}-meta.json'
        w=cur[raw]; b=dec(w); mt=dec(cur[id]); h=pub[p+raw]; d=deriv[k,f'{n}-request.json']
        need(dec(cur[pretty])==b,'raw and parsed public request values differ')
        bw=length(picked(b)); checks.append(d['changes'])
        need(len(w)==d['B_body_derived']==d['B_body_original']==h['source_bytes']==mt['request_body_bytes']==v['B_body_wire'][attempt-1],'original and derived length correspondence')
        need(v['body_wire_sha256'][attempt-1]==h['sha256'] and v['request_json_sha256'][attempt-1]==sha(cur[pretty]) and
             h['source_sha256']==mt['request_body_sha256'],'separate public / source request digest claims')
        need((sha(w)!=h['source_sha256'])==bool(d['changes']), 'identity redaction declaration')
        need(bw==d['B_input_derived']==d['B_input_original']==v[{1:'B_input_before',2:'B_input_after'}[attempt]],'input bytes correspondence')
        flags=['request_body_captured','response_body_captured','request_forwarded_unchanged','response_forwarded_unchanged','response_fully_buffered','completion_validated']
        need(all(mt[f] is True for f in flags) and mt['attempt']==attempt and mt['upstream_attempts']==1 and mt['mode']=='live' and
             mt['headers_recorded'] is mt['chunk_boundaries_preserved'] is False and mt['upstream_status']==mt['client_status']==200 and
             mt['client_delivery']=='write_completed' and mt['outcome']=='forwarded' and mt['declared_tool_names']==[TOOL] and mt['tool_schema_count']==1,'relay capture receipt')
        need(b['model']==m['model'] and b['thinking']=={'type':'enabled'} and b['output_config']=={'effort':'low'} and b['max_tokens']==1024 and b['stream'] is True,'request controls')
        if attempt==1:
            q=pub[p+'capture/01-response.sse']; need(q['source_bytes']==mt['response_body_bytes'] and q['source_sha256']==mt['response_body_sha256'],'first response source declaration')
        observed.extend([mt['started_at_unix'],mt['finished_at_unix']]);bodies.append(b);ls.append(bw)
    before,after=bodies
    need(checks[0]==[],'first request path transformation unexpected')
    cid=sse_first(cur['capture/01-response.sse'])
    aa,uu,think,use,leaf=bound_leaf(before,after,cid)
    need(cid==v['tool_call_id'],'same old labeled call')
    text=leaf['text']; raw=text.encode(); source,wrapper=rendered(fx,text,a,checks[1]); scalar=length(text)
    need(len(raw)==source+wrapper==v['B_tool_returned'] and sha(raw)==v['returned_tool_sha256'],'decoded text size or identity')
    msg=[length(aa),length(uu)-scalar]; own={'input_bytes':ls,'input_delta':ls[1]-ls[0],'public_body_bytes':v['B_body_wire'],
         'prompt_and_fields_unchanged_within_slot':True,'bound_first_response_tool_and_second_result':True,
         'decoded_result_bytes':len(raw),'canonical_result_scalar_bytes':scalar,'source_copy_bytes':source,'presentation_wrapper_decoded_bytes':wrapper,
         'assistant_message_bytes':msg[0],'tool_result_message_excluding_scalar_bytes':msg[1],
         'assistant_thinking_block_bytes':length(think),'assistant_tool_use_block_bytes':length(use),
         'public_request_hash_matches_original_declaration':[not bool(c) for c in checks]}
    need(own['input_delta']==v['delta_B_input']==sum(msg)+scalar+2,'unchanged history and two new entries')
    return (before,after,text,cid,own), (utc(m['created_at']),utc(end['started_at']),*observed,utc(end['ended_at']))


def mean(v): return Fraction(sum(v),len(v))


def bounds(residual, s):
    m=mean(residual)
    need(sum(s)==0 and set(s)=={-1,1},'order score is not balanced')
    group={str(t):[r for r,x in zip(residual,s) if x==t] for t in (1,-1)}
    def describe(v):return {'values':v,'mean':str(mean(v)),'min':min(v),'max':max(v)}
    maxabs=max(map(abs,residual)); floor=m.numerator//m.denominator
    gset=sorted({Fraction(0), max(Fraction(0),m-1),Fraction(floor),m,Fraction(floor+1),m+1,Fraction(maxabs)})
    sharp=[]
    for g in gset:
        def endpoint(h):
            gs=[h*g*z for z in s]; aa=[r-z*x for r,z,x in zip(residual,s,gs)]
            need([a+z*x for a,z,x in zip(aa,s,gs)]==residual and all(abs(x)<=g for x in gs),'unattainable interval witness')
            return str(mean(aa)),list(map(str,aa))
        lo,l=endpoint(1); hi,h=endpoint(-1)
        need(Fraction(lo)==m-g and Fraction(hi)==m+g,'invalid sharp mean set')
        sharp.append({'bound_G':str(g),'mean_a_interval':[lo,hi],'attaining_a_values':[l,h]})
    all_zero_g=[z*r for z,r in zip(s,residual)]
    need([z*x for z,x in zip(s,all_zero_g)]==residual,'zero a witness')
    return {'observed_residual_mean':str(m),'residual_groups':{k:describe(v) for k,v in group.items()},
            'common_order_term_preserves_mean_because_sum_signs_zero':True,
            'arbitrary_per_pair_order_terms_do_not_identify_mean':True,'minimum_G_for_all_a_zero':maxabs,
            'all_zero_a_order_terms':all_zero_g,'sharp_intervals_and_endpoint_witnesses':sharp,
            'group_order_is_deterministic_not_balanced_randomized_assignment':True}


def rejected(f, reason):
    try: f()
    except ValueError as e:
        need(str(e)==reason,'wrong negative-control reason'); return True
    raise ValueError('negative control incorrectly passed')


def project(files, manifest, base):
    def b(name):return dec(files[f'base:{name}'])
    freeze=b('freeze.json'); plan=freeze['plan']; ftime=utc(freeze['frozen_at']); ev=b('batch-events.json'); prev=b('computed/metrics.json'); dd=b('derivation.json'); pp=b('publication-manifest.json')
    ids=[index_name(i,a) for i in range(1,7) for a in (ARMS if i%2 else ARMS[::-1])]
    need([x['slot'] for x in plan]==ids and all(x['product']=='dsh' for x in plan) and freeze['confirmation_sessions']==12 and freeze['confirmation_request_max']==24,'frozen alternating roster')
    need(ev['budget']=={'live_sessions':14,'upstream_requests':27,'confirmation_sessions':12,'calibration_mock_sessions':8,'formal_admissions':0} and len(ev['events'])==22,'original fuller denominator')
    events=keypairs([x for x in ev['events'] if x['phase']=='confirmation'],lambda x:x['run_id'],'attempt roster duplicate')
    deriv=keypairs(dd['requests'],lambda x:(x['run_id'],x['request']),'derived request duplicate')
    old=keypairs([x for x in prev['rows'] if x['phase']=='confirmation'],lambda x:x['run_id'],'old indicator duplicate')
    pub=keypairs(pp['files'],lambda x:x['public_name'],'published path duplicate')
    need(dd['originals_public'] is False and dd['third_party_status']==pp['third_party']['status']=='pending' and set(events)==set(old)==set(ids) and prev['valid_pairs']==6 and prev['confirmation_attempts']==12,'old scope and third party boundary')
    vals={}; timing={}
    for row in plan:
        k=row['slot']; vals[k],timing[k]=checked_slot(row,events,deriv,old,pub,files)
    order=clocks(timing,plan,ftime)
    need(all(canonical(v[0])==canonical(vals[ids[0]][0]) for v in vals.values()),'first request structural equality')
    prevpair=keypairs(prev['paired_dsh'],lambda x:x['block'],'old pair duplicate'); pairs=[]
    for i in range(1,7):
        ik=index_name(i,'inline'); bk=index_name(i,'bounded'); x=vals[ik]; y=vals[bk]; ox=x[4]; oy=y[4]
        actual=ox['input_delta']-oy['input_delta']
        op=prevpair[i]
        need(op['inline_run']==ik and op['bounded_run']==bk and op['valid'] is op['first_request_input_equal'] is True and op['reduction_bytes']==actual,'historical pair correspondence')
        scalar=ox['canonical_result_scalar_bytes']-oy['canonical_result_scalar_bytes']
        ia=length(picked(x[1])); ba=length(picked(y[1]));
        im=length(picked(replacing(x[1],y[2]))); bm=length(picked(replacing(y[1],x[2])))
        need(ia-im==bm-ba==scalar and replacing(x[1],x[2])==x[1] and replacing(y[1],y[2])==y[1],'direct two-way replacement or no-change control')
        need(replacing(replacing(x[1],y[2]),x[2])==x[1] and replacing(replacing(y[1],x[2]),y[2])==y[1],'two-way exact roundtrip')
        residual=actual-scalar; decoded=ox['decoded_result_bytes']-oy['decoded_result_bytes']
        by_source=ox['source_copy_bytes']-oy['source_copy_bytes']; by_wrap=ox['presentation_wrapper_decoded_bytes']-oy['presentation_wrapper_decoded_bytes']
        assistant=ox['assistant_message_bytes']-oy['assistant_message_bytes']; rest=ox['tool_result_message_excluding_scalar_bytes']-oy['tool_result_message_excluding_scalar_bytes']
        think=ox['assistant_thinking_block_bytes']-oy['assistant_thinking_block_bytes']; use=ox['assistant_tool_use_block_bytes']-oy['assistant_tool_use_block_bytes']
        need(by_source+by_wrap==decoded and assistant+rest==ia-bm==im-ba==residual and think+use==assistant,'component decomposition')
        first='bounded' if timing[bk][1]<timing[ik][1] else 'inline'
        pairs.append({'block':i,'first':first,'inline_second_sign':1 if first=='bounded' else -1,'old_reduction_bytes':actual,
                      'held_shape_scalar_bytes':scalar,'decoded_scalar_bytes_difference':decoded,
                      'different_source_bytes':by_source,'different_presentation_wrapper_decoded_bytes':by_wrap,'escaping_bytes_difference':scalar-decoded,
                      'residual_bytes':residual,'assistant_bytes_difference':assistant,'assistant_thinking_bytes_difference':think,
                      'assistant_tool_use_bytes_difference':use,'tool_result_shell_bytes_difference':rest,
                      'after_size_if_only_result_text_replaced':{'inline_shell_bounded_text':im,'bounded_shell_inline_text':bm}})
    x=vals[ids[0]]; q=copy.deepcopy(x[1]); j=q['messages'][-1]['content'][0]; key=j['tool_use_id']; z='X' if key[-1]!='X' else 'Y'; j['tool_use_id']=key[:-1]+z
    t=copy.deepcopy(timing); a,bk=ids[:2]; t[a],t[bk]=t[bk],t[a]
    same_decoded=['A','"']; controls={
       'same_byte_length_wrong_result_key_rejected':length(picked(q))==length(picked(x[1])) and rejected(lambda:bound_leaf(x[0],q,x[3]),'tool result refers to different call'),
       'same_complete_request_bodies_swapped_timing_rejected':rejected(lambda:clocks(t,plan,ftime),'clock order disagrees with freeze'),
       'equal_utf8_bytes_not_equal_canonical_scalar_bytes':len(same_decoded[0].encode())==len(same_decoded[1].encode()) and length(same_decoded[0])!=length(same_decoded[1]),
       'all_12_noop_and_roundtrip_checks':True}
    need(all(controls.values()),'control did not separate mechanisms')
    total=sum(x['old_reduction_bytes'] for x in pairs); leafsum=sum(x['held_shape_scalar_bytes'] for x in pairs)
    res=[x['residual_bytes'] for x in pairs]; signs=[x['inline_second_sign'] for x in pairs]
    return {'source_base':base,'fixed_public_paths':len(manifest),'distinct_fixed_blobs':len({v['oid'] for v in manifest.values()}),
            'scope':{'confirmed_runs':12,'confirmed_requests':24,'pair_blocks':6,'new_requests':0,'originals_checked':False,'third_party_verified':False},
            'roles':{k:row[4] for k,row in vals.items()},'pairs':pairs,'recorded_clocks':order,
            'total_reduction_bytes':total,'total_held_shape_scalar_bytes':leafsum,'held_shape_fraction_of_total':str(Fraction(leafsum,total)),
            'total_residual_bytes':sum(res),'residual_assumption_sensitivity':bounds(res,signs),'controls':controls,
            'not_model_consumption_or_cross_version_or_rate_estimation':True}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo',type=Path,default=Path.cwd())
    p.add_argument('--pins',type=Path,default=Path(__file__).with_name('pins.json'))
    a=p.parse_args()
    try: v=project(*fixed(a.repo,a.pins))
    except (ValueError, KeyError, IndexError, TypeError, OSError, subprocess.SubprocessError) as e:
        print(f'projection refused: {type(e).__name__}: {e}',file=sys.stderr); return 2
    print(json.dumps(v,ensure_ascii=False,sort_keys=True,indent=2)); return 0


if __name__=='__main__': raise SystemExit(main())
