#!/usr/bin/env python3
"""Project source positions and re-rendered fields from two fixed, public Bird archives."""
import argparse
import ast
from collections import Counter, defaultdict
import copy
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import subprocess
import sys


PIN_SHA = '03c2ae560bf7de2f8146bde3df46718b5cd34e52d96cfd99b6286e0982d85a77'
COMMIT = '17bd1748b1ab535515283521be89b1ac831e63c3'
CASE = 'bird-ca-schools-15'
ARMS = ('codex', 'dsh')
TARGET = 'answers.jsonl'
SOURCE = 'inputs/questions.json'
FIELDS = ('question_zh', 'evidence_zh', 'answer_columns')
VIEWS = ('object', *FIELDS)
STATUSES = ('full', 'partial', 'none')
HEAD = re.compile(r'\AChunk ID: [^\n\r]+\nWall time: [0-9]+(?:\.[0-9]+)? seconds\nProcess exited with code 0\nOriginal token count: ([0-9]+)\nOutput:\n')
SHORT = re.compile(r'\AWall time: [0-9]+(?:\.[0-9]+)? seconds\nOutput:\n')
CROP_FRAME = re.compile(r'\AWarning: truncated output \(original token count: ([0-9]+)\)\nTotal output lines: ([0-9]+)\n\n')
CROP_MARK = re.compile(r'…(?:\(([0-9]+) chars truncated\)|([0-9]+) chars truncated)…')
WHITESPACE = re.compile(r'[\x20\t\r\n]*')
BLOCK_HEAD = re.compile(r'=== Q(\d+) \[([a-z]+)\] ===')
GIT_ENV = {**os.environ, 'GIT_NO_LAZY_FETCH': '1', 'GIT_ALLOW_PROTOCOL': '', 'GIT_TERMINAL_PROMPT': '0'}


def need(condition, reason):
    if not condition:
        raise ValueError(reason)


def one(items, label):
    seq = list(items)
    need(len(seq) == 1, label)
    return seq[0]


def key_hook(pairs):
    obj = {}
    for k, v in pairs:
        k.encode('utf-8')
        need(k not in obj, 'duplicate_json_key')
        obj[k] = v
    return obj


def bad_number(_):
    raise ValueError('non_finite_json')


DEC = json.JSONDecoder(object_pairs_hook=key_hook, parse_constant=bad_number)


def no_surrogates(v):
    if type(v) is str:
        v.encode('utf-8')
    elif type(v) is list:
        for x in v:
            no_surrogates(x)
    elif type(v) is dict:
        for x in v.values():
            no_surrogates(x)
    return v


def parse(raw):
    return no_surrogates(DEC.decode(raw.decode('utf-8') if type(raw) is bytes else raw))


def rows(raw):
    parts = raw.split(b'\n')
    if parts[-1] == b'':
        parts.pop()
    result = [parse(line) for line in parts]
    need(result and all(type(x) is dict for x in result), 'bad_jsonl')
    return result


def sha(raw):
    return sha256(raw).hexdigest()


def get_fixed(repo, pins):
    manifest = pins.read_bytes()
    need(sha(manifest) == PIN_SHA, 'wrong_manifest')
    src = parse(manifest)
    need((src['schema'], src['commit'], len(src['roles'])) == ('fixed-formal-bird-question-coverage/1', COMMIT, 16), 'wrong_manifest_scope')
    def git(*args):
        return subprocess.check_output(['git', '-C', str(repo), *args], env=GIT_ENV)
    raw = {}
    records = src['roles']
    seen = set()
    for k, item in records.items():
        path, oid = item['path'], item['object']
        need(path not in seen and git('rev-parse', '--verify', f'{COMMIT}:{path}').decode().strip() == oid, 'wrong_fixed_path_or_oid')
        seen.add(path)
        b = git('cat-file', 'blob', oid)
        need((len(b), sha(b)) == (item['bytes'], item['sha256']), 'wrong_fixed_blob')
        raw[k] = b
    return raw, records


def positions(raw):
    text = raw.decode('utf-8')
    parsed = parse(text)
    need(type(parsed) is list and len(parsed) == 15, 'question_count')
    offsets = [0]
    for ch in text:
        offsets.append(offsets[-1] + len(ch.encode('utf-8')))
    def skip(i):
        return WHITESPACE.match(text, i).end()
    def expect(i, expected):
        i = skip(i)
        need(i < len(text) and text[i] == expected, 'unexpected_json_separator')
        return skip(i+1)
    def span(a,z):
        return [offsets[a], offsets[z]]
    seek = expect(0, '[')
    mapped = {}
    for j, item in enumerate(parsed):
        start = seek
        seek = expect(start, '{')
        actual, slices = {}, {}
        while text[seek] != '}':
            k, end = DEC.raw_decode(text, seek)
            need(type(k) is str and k not in actual, 'object_field_name')
            val_start = expect(end, ':')
            val, val_end = DEC.raw_decode(text, val_start)
            slices[k], actual[k] = span(val_start,val_end), val
            seek = skip(val_end)
            if text[seek] == '}':
                break
            seek = expect(seek, ',')
        end = seek+1
        need(item == actual, 'object_position_mismatch')
        ident = item['question_id']
        need(type(ident) is int and ident not in mapped and ident > 0, 'question_id_not_unique')
        need(all(type(item[k]) is str and '\n' not in item[k] for k in ('difficulty','question_zh','evidence_zh','question_en_original')) and
             type(item['answer_columns']) is list and all(type(x) is str for x in item['answer_columns']), 'selected_field_type')
        mapped[ident] = {'object': span(start,end), **{k:slices[k] for k in FIELDS}}
        seek = expect(end, ']' if j == len(parsed)-1 else ',')
    need(seek == len(text), 'trailing_json_not_accounted')
    return parsed, mapped


def scope(raw, pins, arm):
    m = parse(raw[arm+'/meta'])
    e = one((x for x in parse(raw['reg'])['events'] if (x['product'],x['case_id'],x['category'])==(arm,CASE,'product_run')), 'formal_registration')
    identity = e['identity']['value']
    need((m['batch'], m['form'], m['case'], m['product']) == ('r1030-formal-a1','cli',CASE,arm)
         and (identity['event_id'],identity['run_id'],identity['product'],identity['case_id'],identity['category']) ==
             (e['event_id'],m['run_id'],arm,CASE,'product_run'), 'formal_meta_scope')
    anchors = {x['path']:x['sha256'] for x in e['sources']}
    need(len(anchors)==len(e['sources']) and anchors.get(pins[arm+'/meta']['path'])==sha(raw[arm+'/meta']), 'registered_meta_fingerprint')
    cwd = m['workspace']
    need(type(cwd) is str and cwd.startswith('/') and cwd.endswith(f'/{arm}/{CASE}') and
         all(x not in ('', '.', '..') for x in cwd[1:].split('/')) and not any(ch in cwd for ch in '\r\n\0'), 'workspace_role')
    asset = one((x for x in m['inputs'] if x['path']==SOURCE), 'receipt_source_role')
    need((asset['sha256'],asset['bytes'])==(sha(raw['questions']),len(raw['questions'])), 'receipt_source_fingerprint')
    if arm == 'codex':
        need(anchors.get(pins[arm+'/archive']['path'])==sha(raw[arm+'/archive']), 'registered_codex_archive')
        return m,cwd,rows(raw[arm+'/archive'])
    p = parse(raw['dsh/provenance'])
    need(p['status']=='privacy-derived-not-original' and anchors.get(p['original_relative_filename'])==p['original_sha256']
         and p['derived_relative_filename']==pins[arm+'/archive']['path'] and
         (p['derived_sha256'],p['derived_bytes'])==(sha(raw[arm+'/archive']),len(raw[arm+'/archive'])), 'dsh_projection_provenance')
    dec = rows(subprocess.check_output(['zstd','-d','-q','-c'],input=raw[arm+'/archive']))
    need(len(dec)==p['verification']['event_count_derived'], 'dsh_derived_record_count')
    return m,cwd,dec


def increasing(seq):
    return bool(seq) and all(type(x) is int for x in seq) and all(a<z for a,z in zip(seq,seq[1:]))


def codex_root(rec, cwd):
    need(rec[0]['type']=='session_meta' and rec[0]['payload']['cwd']==cwd and sum(x['type']=='session_meta' for x in rec)==1 and
         increasing([x['ordinal'] for x in rec]), 'codex_unique_header_and_ordinals')
    ev = [(i,x['payload']) for i,x in enumerate(rec,1) if x['type']=='event_msg' and x['payload']['type'] in ('task_started','task_complete','turn_aborted')]
    need(len(ev)==2, 'codex_unique_endpoints')
    (a,v),(z,w)=ev
    q,c = one(((i,x['payload']) for i,x in enumerate(rec,1) if x['type']=='turn_context'), 'codex_turn_context')
    turn = v['turn_id']
    need(bool(turn) and v['type']=='task_started' and w['type']=='task_complete' and a<q<z and
         turn==v['root_turn_id']==w['root_turn_id']==w['turn_id']==c['turn_id']==c['root_turn_id'] and c['cwd']==cwd,
         'codex_cross_root_or_workspace')
    return a,q,z,turn,rec[0]['payload']['session_id']


def codex_pairs(rec, root):
    a,q,z,turn,session = root
    grouped = {t:defaultdict(list) for t in ('function_call','function_call_output','completion')}
    for n in range(a+1,z):
        x=rec[n-1]; p=x['payload']; typ=p.get('type')
        if x['type']=='response_item' and typ in ('function_call','function_call_output'):
            k=p.get('call_id')
            need(q<n and type(k) is str and k and p['internal_chat_message_metadata_passthrough']['turn_id']==turn,'codex_call_root')
            grouped[typ][k].append((n,p))
        elif x['type']=='event_msg' and typ=='item_completed' and p['item']['type'] in ('CommandExecution','FileChange'):
            if (p['turn_id'],p['thread_id'])==(turn,session):
                grouped['completion'][p['item']['id']].append((n,p['item']))
    out={}
    cs,rs=grouped['function_call'],grouped['function_call_output']
    need(set(cs)==set(rs),'codex_missing_call_or_result')
    for k, values in cs.items():
        i,c=one(values,'duplicate_codex_call')
        j,r=one(rs[k],'duplicate_codex_result')
        need(i<j,'codex_result_reordered')
        p=grouped['completion'].get(k,[])
        cn=one(p,'duplicate_native_completion') if p else None
        need(cn is None or i<cn[0]<j,'completion_reordered')
        out[i]=(c,j,r,cn)
    return out


def codex_output(pair,cwd,kind):
    c,j,r,cn=pair
    cmd_data=parse(c['arguments'])
    need(c['name']=='exec_command' and cmd_data.get('workdir')==cwd and cn is not None, 'codex_named_command_scope')
    _,item=cn
    cmd=cmd_data['cmd']
    text=r['output']
    need(type(text) is str and item['type']==kind and item['status']=='completed', 'codex_native_completion_format')
    if kind=='CommandExecution':
        need(item['cwd'] in (cwd,'file://'+cwd) and item['command']==['/bin/zsh','-c',cmd] and
             type(item['exit_code']) is int and item['exit_code']==0,
             'codex_native_execution_scope')
        h=HEAD.match(text)
        need(h is not None,'codex_output_header')
        return j,cmd,text[h.end():],h[1],item
    h=SHORT.match(text)
    need(h is not None,'codex_filechange_header')
    return j,cmd,text[h.end():],None,item


def render_crop(source, shown, token_header):
    src=source.decode('utf-8')
    need(all(ord(c)<=0xffff for c in src),'unknown_crop_unit_for_non_bmp')
    h=CROP_FRAME.match(shown)
    need(h is not None and h[1]==token_header and int(h[2])==len(src.splitlines()),'crop_header_scope')
    kept=shown[h.end():]
    mark=one(CROP_MARK.finditer(kept),'crop_marker')
    left,right=kept[:mark.start()],kept[mark.end():]
    need(bool(left) and bool(right) and src.startswith(left) and src.endswith(right) and
         len(src)-len(left)-len(right)==int(mark[1] or mark[2]),'crop_edges_or_count')
    aa,zz=len(left.encode()),len(source)-len(right.encode())
    need(0<aa<zz<len(source),'crop_window')
    return [[0,aa],[zz,len(source)]]


def dsh_numbered(rec,cwd,src):
    h=rec[0]
    need(h['type']=='session' and sum(x['type']=='session' for x in rec)==1 and h['version']==4 and h['cwd']==cwd and
         type(h['delegationDepth']) is int and h['delegationDepth']==0 and 'parentSession' not in h and increasing([x['seq'] for x in rec[1:]]),
         'dsh_main_header')
    e=[(i,x['type'],x['data']['turn']) for i,x in enumerate(rec,1) if x['type'] in ('turn/start','turn/end')]
    need(len(e)==2 and e[0][1]=='turn/start' and e[1][1]=='turn/end' and e[0][2]==e[1][2], 'dsh_closed_turn')
    a,z=e[0][0],e[1][0]; turn=e[0][2]
    picked=[]
    for i in range(a+1,z):
        c=rec[i-1]
        if c['type']=='tool/call' and c['data']['name']=='read' and parse(c['data']['arguments'])=={'file_path':cwd+'/'+SOURCE}:
            picked.append((i,c))
    i,c=one(picked,'dsh_source_read')
    d=c['data']; s=d['step']; k=d['callId']; seq=c['seq']
    need(type(k) is str and k and sum(x['type']=='tool/call' and x['data']['callId']==k for x in rec)==1,'dsh_unique_native_call')
    def touches(x):
        m=x.get('data',{}).get('message',{})
        return x['type']=='tool/result' and (seq in x.get('sourceEventSeqs',[]) or k in (m.get('toolCallId'),m.get('source',{}).get('callId')))
    j,r=one(((n,x) for n,x in enumerate(rec,1) if touches(x)), 'dsh_unique_joined_result')
    n=one((n for n,x in enumerate(rec,1) if x['type']=='step/start' and
           (x['data']['turn'],x['data']['step'])==(turn,s)), 'dsh_step_open')
    end=one((n for n,x in enumerate(rec,1) if x['type']=='step/end' and (x['data']['turn'],x['data']['step'])==(turn,s)),'dsh_step_close')
    m=r['data']['message']; t=one(m['content'],'dsh_single_text')
    need(a<n<i<j<end<z and d['turn']==r['data']['turn']==turn and r['data']['step']==s and
         r['sourceEventSeqs']==[seq] and m['source']=={'kind':'tool','callId':k} and m['toolCallId']==k and m['role']=='tool' and
         r['surfaceOp']=='append' and r['data'].get('error') is None and m['isError'] is False and t['type']=='text', 'dsh_three_way_route_or_status')
    lines=src.decode('utf-8').split('\n')
    need(lines[-1]=='' and b'\r' not in src,'numbered_lf_format')
    lines=lines[:-1]
    f='\n'.join([f'<path>{cwd}/{SOURCE}</path>','<type>file</type>','<content>',
       *(f'{n}: {line}' for n,line in enumerate(lines,1)),'',f'(End of file - total {len(lines)} lines)','</content>'])
    need(t['text']==f,'dsh_numbered_source_mismatch')
    return (a,z),(i,j),[[0,len(src)-1]]


def checked_renderer(cmd):
    lines=cmd.split('\n')
    need(lines[0]=="python3 - <<'PY'" and lines[-1]=='PY','renderer_not_single_inline_program')
    t=ast.parse('\n'.join(lines[1:-1]))
    need(len(t.body)==3,'renderer_program_shape')
    imp,s,loop=t.body
    need(isinstance(imp,ast.Import) and [(n.name,n.asname) for n in imp.names]==[('json',None)] and
         isinstance(s,ast.Assign) and [ast.unparse(x) for x in s.targets]==['qs'] and
         ast.unparse(s.value)==f"json.load(open('{SOURCE}'))" and isinstance(loop,ast.For) and
         ast.unparse(loop.target)=='q' and ast.unparse(loop.iter)=='qs' and not loop.orelse and len(loop.body)==5,
         'renderer_source_path_or_iter')
    wanted=(('ZH:','question_zh'),('EV:','evidence_zh'),('COLS:','answer_columns'),('EN:','question_en_original'))
    prints=[]
    for st in loop.body:
        need(isinstance(st,ast.Expr) and isinstance(st.value,ast.Call) and ast.unparse(st.value.func)=='print' and not st.value.keywords,'renderer_output_statement')
        prints.append(st.value.args)
    head=one(prints[0],'renderer_heading_call')
    need(isinstance(head,ast.JoinedStr) and len(head.values)==5 and
         all(isinstance(head.values[k],ast.Constant) for k in (0,2,4)) and [head.values[k].value for k in (0,2,4)]==['\n=== Q',' [','] ==='] and
         all(isinstance(head.values[k],ast.FormattedValue) and head.values[k].conversion==-1 and head.values[k].format_spec is None for k in (1,3)) and
         [ast.unparse(head.values[k].value) for k in (1,3)]==["q['question_id']","q['difficulty']"],'renderer_question_heading')
    for args,(label,key) in zip(prints[1:],wanted):
        need(len(args)==2 and isinstance(args[0],ast.Constant) and args[0].value==label and
             ast.unparse(args[1])==f"q['{key}']",'renderer_label_value_binding')


def rendered_fields(out, subject, ordered=False):
    # Decode only the existing, bounded format; do not execute the archived snippet.
    lines=out.split('\n')
    need(not lines[0] and not lines[-1] and (len(lines)-1)%6==0,'render_missing_block_boundary')
    source={x['question_id']:x for x in subject}
    results={}
    for i in range(0,len(lines)-1,6):
        empty,head,zh,ev,cols,en=lines[i:i+6]
        h=BLOCK_HEAD.fullmatch(head)
        need(not empty and h is not None and all(row.startswith(label) for row,label in
              zip((zh,ev,cols,en),('ZH: ','EV: ','COLS: ','EN: '))), 'render_block_format')
        ident=int(h[1]); row=source.get(ident)
        need(row is not None and ident not in results and h[2]==row['difficulty'],'render_wrong_or_duplicate_question')
        need(len(cols.encode())<1024,'render_columns_bound')
        literal=ast.parse(cols[6:],mode='eval').body
        need(isinstance(literal,ast.List) and all(isinstance(t,ast.Constant) and type(t.value) is str for t in literal.elts),'render_columns_list_only')
        vals=dict(zip(FIELDS,(zh[4:],ev[4:],[x.value for x in literal.elts])))
        need(all(vals[k]==row[k] for k in FIELDS) and en[4:]==row['question_en_original'],'render_wrong_id_values')
        results[ident]=set(vals)
    need(set(results)==set(source) and (not ordered or list(results)==list(source)), 'render_question_coverage_or_order')
    return results


def confirm_write(pair,cwd,answer):
    j,command,shown,_,item=codex_output(pair,cwd,'FileChange')
    lines=command.split('\n')
    need(lines[:3]==["apply_patch <<'PATCH'",'*** Begin Patch',f'*** Add File: {TARGET}'] and lines[-2:]==['*** End Patch','PATCH'] and
         all(x.startswith('+') for x in lines[3:-2]),'file_add_command_shape')
    payload=''.join(x[1:]+'\n' for x in lines[3:-2]).encode()
    changes=item['changes']
    need(set(changes)=={f'{cwd}/{TARGET}'} and changes[f'{cwd}/{TARGET}']=={'type':'add','content':payload.decode()} and
         payload==answer and not item['stderr'] and shown.endswith(f'\nSuccess. Updated the following files:\nA {TARGET}\n') and
         shown.startswith('Exit code: 0\n'),'file_add_payload_or_completion')
    return j


def old_vote(raw, arm, meta, subjects):
    judge,receipt,answers= parse(raw[arm+'/receipt']),parse(raw[arm+'/score']),rows(raw[arm+'/answers'])
    need(judge==receipt['raw_checker_output']==meta['judge'] and
         (receipt['case'],receipt['product'],receipt['run_id'])==(CASE,arm,meta['run_id']), 'old_score_join')
    source_ids={x['question_id'] for x in subjects}
    ids=[x['question_id'] for x in answers]
    need(all(type(x) is int for x in ids) and len(ids)==len(set(ids)) and set(ids)==source_ids,'archived_answer_scope')
    by_id={}
    for x in judge['checks']:
        q=re.fullmatch(r'q([1-9][0-9]*)',x['id'])
        if q:
            ident=int(q[1]); need(ident not in by_id and type(x['pass']) is bool,'duplicate_or_nonboolean_old_vote')
            by_id[ident]=x['pass']
    n=sum(by_id.values())
    s=receipt['score']
    need(set(by_id)==source_ids and (judge['n_questions'],judge['correct'],s['earned'],s['possible'],s['assessed'])==(15,n,n,15,15) and
         set(judge['failed_questions'])=={str(q) for q,v in by_id.items() if not v},'historical_check_totals')
    return by_id,{'points':n,'out_of':15,'reward':judge['reward']}


def grade_span(s, coverage):
    a,z=s
    n=sum(max(0,min(z,r)-max(a,l)) for l,r in coverage)
    return 'full' if n==z-a else 'partial' if n else 'none'


def confirms_before(rendered_pos, write_call, write_result):
    return rendered_pos < write_call < write_result


def rejected(fun, why):
    try:
        fun()
    except ValueError as err:
        return str(err)==why
    return False


def controls(src, ranges, shown, token, projection, subjects, rendered, rec, pairs, root, write, end, rendered_at):
    synt,where=one(((ident,row['question_zh']) for ident,row in ranges.items() if ident==23),'hidden_control_field')
    need(grade_span(where,projection)=='none','hidden_control_is_not_hidden')
    a,b=where
    text=src[a:b].decode()
    p=next((i for i,c in enumerate(text) if '\u4e00'<=c<='\u9fff'),None)
    need(p is not None,'hidden_control_character')
    sub='甲' if text[p]!='甲' else '乙'
    altered=src[:a]+(text[:p]+sub+text[p+1:]).encode()+src[b:]
    other,_=positions(altered)
    blocks=rendered.split('\n'); reordered='\n'.join(blocks[6:12]+blocks[:6]+blocks[12:]); moved=blocks[:]
    moved[1],moved[7]=moved[7],moved[1]
    copies=copy.deepcopy(rec)
    copies[rendered_at-1]['payload']['call_id']=pairs[14][0]['call_id']
    swapped=copy.deepcopy(rec)
    ca,ra=swapped[pairs[14][1]-1]['payload'],swapped[rendered_at-1]['payload']
    ca['call_id'],ra['call_id']=ra['call_id'],ca['call_id']
    result={
       'same_source_length_and_crop_can_hide_distinct_field':len(src)==len(altered) and render_crop(altered,shown,token)==projection and subjects!=other,
       'hidden_source_change_still_rejected_by_same_later_render':rejected(lambda:rendered_fields(rendered,other),'render_wrong_id_values'),
       'equivalent_block_order_keeps_id_values_when_not_claiming_original_order':rendered_fields(reordered,subjects)==rendered_fields(rendered,subjects),
       'swapped_headings_not_valid_same_id_values':rejected(lambda:rendered_fields('\n'.join(moved),subjects),'render_wrong_id_values'),
       'same_full_result_moved_to_wrong_native_key_not_bound':rejected(lambda:codex_pairs(copies,root),'codex_missing_call_or_result'),
       'two_key_swap_preserves_census_but_breaks_order':rejected(lambda:codex_pairs(swapped,root),'codex_result_reordered'),
       'value_at_or_after_write_not_before_despite_same_content':confirms_before(rendered_at,write,end) and not confirms_before(end+1,write,end),
    }
    need(all(result.values()),'near_miss_not_as_expected')
    return result


def project(raw,pins):
    src=raw['questions']; subjects, ranges=positions(src)
    cm,cp,cr=scope(raw,pins,'codex'); dm,dp,dr=scope(raw,pins,'dsh')
    root=codex_root(cr,cp); pairs=codex_pairs(cr,root)
    initial=[i for i,p in pairs.items() if parse(p[0]['arguments']).get('cmd')==f'cat {SOURCE}']
    start=one(initial,'codex_unique_literal_source_return')
    start_result,_,clip,token,_=codex_output(pairs[start],cp,'CommandExecution')
    c_spans=render_crop(src,clip,token)
    droot,danchor,d_spans=dsh_numbered(dr,dp,src)
    parent=one((c for c in parse(raw['projection'])['cases'] if c['case']==CASE),'bird_previous_case')
    src_row=one((r for r in parent['files'] if r['source_path']==pins['questions']['path']),'bird_previous_path')
    for arm,a,z,span in [('codex',start,start_result,c_spans),('dsh',*danchor,d_spans)]:
        w=one(src_row[arm]['witnesses'],'bird_previous_single_witness')
        need(parent['inventory'][arm]['scope']=='main' and (w['call_line'],w['result_line'],w['intervals'])==(a,z,span),'bird_previous_anchor_difference')
    source_renders=[i for i,p in pairs.items() if SOURCE in parse(p[0]['arguments']).get('cmd','') and
                    'question_zh' in parse(p[0]['arguments']).get('cmd','')]
    ri=one(source_renders,'codex_unique_structured_renderer')
    rj,rcmd,rendered,_,_=codex_output(pairs[ri],cp,'CommandExecution')
    checked_renderer(rcmd)
    restored=rendered_fields(rendered,subjects,ordered=True)
    target_mentions=sorted(i for i,p in pairs.items() if TARGET in parse(p[0]['arguments']).get('cmd',''))
    w=one((i for i,p in pairs.items() if p[3] and p[3][1]['type']=='FileChange' and f'{cp}/{TARGET}' in p[3][1]['changes']), 'write_footprint_unique')
    wj=confirm_write(pairs[w],cp,raw['codex/answers']); timing=confirms_before(rj,w,wj)
    need(target_mentions and target_mentions[0]==w and start<start_result<ri<rj and timing,'literal_target_first_write_or_render_order')
    a, b = old_vote(raw,'codex',cm,subjects),old_vote(raw,'dsh',dm,subjects)
    results=[]
    for s in subjects:
        q=s['question_id']; spans=ranges[q]
        c_check={k:grade_span(v,c_spans) for k,v in spans.items()}
        d_check={k:grade_span(v,d_spans) for k,v in spans.items()}
        prior={k:([start,start_result] if c_check[k]=='full' else
                  [ri,rj] if timing and k in restored[q] else None) for k in VIEWS}
        results.append({'question_id':q,'positions':spans,'codex_first':c_check,'dsh_first':d_check,
                        'codex_selected_fields_bound_before_write':{k: prior[k] is not None for k in FIELDS},
                        'codex_first_confirmed_full_at_pair':prior,'old_pass':{'codex':a[0][q],'dsh':b[0][q]}})
    summary={arm:{k:{s:sum(x[f'{arm}_first'][k]==s for x in results) for s in STATUSES} for k in VIEWS} for arm in ARMS}
    nonfull=[r['question_id'] for r in results if not all(r['codex_first'][x]=='full' for x in FIELDS)]
    newly=[r['question_id'] for r in results if r['question_id'] in nonfull and all(r['codex_selected_fields_bound_before_write'].values())]
    return {'schema':'formal-bird-question-evidence/1','sources':len(raw),'canonical_bytes':len(src),'codex_root':[root[0],root[2]],'dsh_root':list(droot),
            'codex_root_bound_tool_pairs':len(pairs),'codex_initial_pair':[start,start_result],'dsh_initial_pair':list(danchor),
            'codex_initial_positions':c_spans,'dsh_initial_positions':d_spans,'codex_selected_render_pair':[ri,rj],
            'codex_structure_render_bytes':len(rendered.encode()),'codex_write_call_native_and_result':[w,pairs[w][3][0],wj],
            'code_render_before_first_visible_target_write':timing,'initial_counts':summary,
            'codex_initial_nonfull_selected_questions':nonfull,'codex_before_write_restored_selected_questions':newly,
            'codex_initial_nonfull_old_pass_count':sum(a[0][q] for q in nonfull),'old_score':{'codex':a[1],'dsh':b[1]},
            'complete_client_request_or_model_intake':None,'questions':results,
            'controls':controls(src,ranges,clip,token,c_spans,subjects,rendered,cr,pairs,root,w,wj,rj)}


def main():
    a=argparse.ArgumentParser(description=__doc__)
    a.add_argument('--repo',type=Path,default=Path.cwd())
    a.add_argument('--pins',type=Path,default=Path(__file__).with_name('pins.json'))
    args=a.parse_args()
    try:
        result=project(*get_fixed(args.repo,args.pins))
    except (ValueError,TypeError,KeyError,IndexError,OSError,UnicodeError,SyntaxError,subprocess.CalledProcessError) as e:
        print('Bird projection refused: '+type(e).__name__+': '+str(e),file=sys.stderr)
        return 2
    sys.stdout.buffer.write((json.dumps(result,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False)+'\n').encode('utf-8'))
    return 0


if __name__=='__main__':
    raise SystemExit(main())
