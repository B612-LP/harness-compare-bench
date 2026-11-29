#!/usr/bin/env python3
"""Recalculate visibility, aggregate counterexamples and old receipt links; no replay."""
import ast
from collections import Counter, defaultdict
import csv
from fractions import Fraction
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import sys

COMMIT = 'c86576d953e2f86d74e61b636241834b77f50984'
PINS_DIGEST = 'd1365af65fc196ded2b49f2393f7d03f141b348bac154bc3efcca7fb0fb9e9db'
INLINE = {
    'inputs/manual.md': 'manual', 'inputs/questions.jsonl': 'questions',
    'inputs/merchant_data.json': 'merchants', 'inputs/merchant_category_codes.csv': 'mcc',
    'inputs/acquirer_countries.csv': 'acquirer',
}
OMITTED = {'inputs/payments.csv': 'payments', 'inputs/fees.json': 'fees'}
NAMES = ('r1', 'r2', 'r3')
OPTIONS = {'NL': 'A', 'BE': 'B', 'ES': 'C', 'FR': 'D'}


def check(flag, error):
    if not flag:
        raise ValueError(error)


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


def dict_pairs(items):
    out = {}
    for key, value in items:
        check(key not in out, 'duplicate JSON member')
        out[key] = value
    return out


def reject_const(_):
    raise ValueError('nonfinite JSON constant')


def decode(blob):
    return json.loads(blob, object_pairs_hook=dict_pairs, parse_constant=reject_const)


def contents(repo, manifest):
    raw = manifest.read_bytes()
    check(sha(raw) == PINS_DIGEST, 'input manifest commitment')
    data = decode(raw)
    check(data['commit'] == COMMIT and len(data['inputs']) == 26, 'fixed citation scope')
    info = data['inputs']
    required = {'instruction', 'truth', 'bare_source', 'bare_readme', 'prior', 'q49_prior', 'q70_prior',
                *INLINE.values(), *OMITTED.values(), *(f'{r}_{k}' for r in NAMES for k in ('request','meta','answers','receipt'))}
    check(set(info) == required, 'pin names')
    blobs = {}
    for name, p in info.items():
        path = p['path']
        pathbits = path.split('/')
        check(pathbits[0] in {'2-用例','3-表现现场','4-打分细则','5-评测报告'}
              and not any(x in {'','.', '..'} for x in pathbits), 'bad pinned path')
        def git(*args):
            return subprocess.check_output(['git','-C',str(repo),*args],timeout=12,stderr=subprocess.PIPE)
        item = git('ls-tree','--full-tree','-z',COMMIT,'--',path).split(b'\0')
        check(len(item) == 2 and not item[1], 'missing/duplicate tree entry')
        h, name_raw = item[0].split(b'\t',1)
        mode, kind, oid = h.decode('ascii').split()
        check(mode in {'100644','100755'} and kind=='blob' and oid==p['oid']
              and name_raw.decode('utf-8')==path, 'tree entry binding')
        b = git('cat-file','blob',oid)
        check(len(b)==p['bytes'] and sha(b)==p['sha256'], 'blob commitment')
        blobs[name] = b
    check(len({p['oid'] for p in info.values()})==24, 'distinct blob count')
    return blobs


def literal_plan(source):
    module=ast.parse(source.decode('utf-8'))
    values=[n.value for n in module.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='CASES' for t in n.targets)]
    check(len(values)==1 and isinstance(values[0],ast.Dict), 'missing design literal')
    candidates=[v for k,v in zip(values[0].keys,values[0].values) if isinstance(k,ast.Constant) and k.value=='dabstep-payments-10']
    check(len(candidates)==1, 'DAB literal case')
    return ast.literal_eval(candidates[0])


def split_prompt(s, blobs):
    start='\n\n---\n\n## 附 1：输入材料（与正式批 inputs/ 同源的逐字原文；你没有文件系统/工具/网络，一切所需信息都在上文）\n\n'
    end='\n\n---\n\n## 附 2：交付约定（裸模型协议）\n\n'
    check(s.count(start)==s.count(end)==1, 'prompt section boundary')
    instr,rest=s.split(start); inner,output=rest.split(end)
    check(instr.encode('utf-8')==blobs['instruction'], 'instruction differs from visible source')
    tag = re.compile(r'^### FILE: ([^\r\n]+)\n```(json|sql|)\n',re.M)
    markers=list(tag.finditer(inner))
    check(markers and markers[0].start()==0 and [m[1] for m in markers]==list(INLINE), 'declared inline section roster')
    seen={}
    for i,m in enumerate(markers):
        next_pos=markers[i+1].start() if i+1<len(markers) else len(inner)
        tail='\n```\n\n' if i+1<len(markers) else '\n```'
        b=inner[m.end():next_pos]
        check(b.endswith(tail), 'section suffix')
        b=b[:-len(tail)].encode('utf-8'); original=blobs[INLINE[m[1]]]
        check(b==original, 'inline bytes differ from fixed source')
        check(m[2] == ('json' if m[1].endswith(('.json','.jsonl')) else ''), 'inline language')
        seen[m[1]]=len(b)
    check('- `FILE: answers.jsonl`' in output and 'JSONL 产物' in output, 'output contract anchor')
    # Headings are checked only in the input-material section. A textual reference is not a data attachment.
    return {'literal_instruction_equal':True,'inline_bytes':seen,
            'omitted_mention':{name:name.rsplit('/',1)[-1] in s for name in OMITTED},
            'whole_omitted_body_present':{name:blobs[key] in s.encode('utf-8') for name,key in OMITTED.items()}}


def rows_jsonl(blob):
    return [decode(x) for x in blob.splitlines()]


def receipt(blob, meta, answers, truth, qids):
    r=decode(blob)
    a=rows_jsonl(answers)
    check(len(a)==len(qids) and {x['task_id'] for x in a}==set(qids) and all(set(x)=={'task_id','answer'} and type(x['answer']) is str for x in a), 'recorded answer roster/type')
    a={x['task_id']:x['answer'] for x in a}
    sheet=r['official_compat']
    check(r['scoring_mode']=='official-compat' and sheet['scorer_version']==truth['scoring_contract']['official_version'], 'score surface')
    check(r['case']==r['case_id']==meta['case']==truth['case_id'] and r['checker_version']==meta['case_version']==truth['checker_version'] and r['binary'] is truth['binary'], 'case/version join')
    check(r['artifact']==r['run_dir']+'/answers.jsonl' and r['run_dir'].endswith('/'+meta['run_id'].split('/',1)[-1]), 'receipt/artifact join')
    rr={c['id']:c for c in sheet['checks']}
    check(len(rr)==len(sheet['checks'])==len(qids)+2 and set(rr)=={'answers_format','input_integrity',*('q'+q for q in qids)}, 'exact scored roster')
    check(all(type(x['pass']) is bool for x in rr.values()), 'nonbinary old bit')
    check(all(rr['q'+q]['task_id']==q for q in qids),'task joins')
    hit=[q for q in qids if rr['q'+q]['pass']]
    check(sheet['correct']==len(hit) and Fraction(str(sheet['weighted']))==100*Fraction(len(hit),len(qids))
          and Fraction(str(sheet['score_rate']))==Fraction(len(hit),len(qids)), 'recorded score arithmetic')
    check(rr['answers_format']['pass'] and rr['input_integrity']['pass'] and '未核验（不扣分）' in rr['input_integrity']['note'], 'historical integrity is unverified')
    check(sheet['reward']==int(Fraction(len(hit),len(qids))>=Fraction(str(truth['threshold']))) and meta['final_adjudication']==('P' if sheet['reward'] else 'F'), 'recorded threshold consistency')
    # Identity check against short notes, not the historical scorer's permissive comparison.
    for q in ('5','49','70'):
        expected=f"pred='{a[q]}' ｜ gold='{truth['gold'][q]}'"
        check(rr['q'+q]['note']==expected, 'target short note / archived answer differs')
    return {'weighted':int(sheet['weighted']),'reward':sheet['reward'],'n_questions':len(qids),'pass_ids':hit,
            'format_pass':True,'source_copies_checked':False,'answer_literal_gold':{q:a[q]==truth['gold'][q] for q in ('5','49','70')}}


def observe(blobs):
    truth=decode(blobs['truth']); q=rows_jsonl(blobs['questions']); qids=[x['task_id'] for x in q]
    check(len(set(qids))==len(qids)==truth['n_tasks']==10 and set(qids)==set(truth['gold']), 'fixed question roster')
    check({f'inputs/{n}' for n in truth['input_files']}==set(INLINE)|set(OMITTED), 'closed canonical input census')
    for p,k in (INLINE|OMITTED).items():
        name=p.split('/')[-1]
        check(len(blobs[k])==truth['input_bytes'][name] and sha(blobs[k])==truth['input_sha256'][name], 'canonical artifact commitment')
    check(literal_plan(blobs['bare_source'])['inline']==list(INLINE), 'runner source frozen plan')
    packet=[]; inputs=[]; rs=[]; visible=[]
    for r in NAMES:
        b=blobs[r+'_request']; conf=decode(b); m=decode(blobs[r+'_meta']); input_=conf['input']; raw=input_.encode('utf-8')
        check(set(conf)=={'arm','input','model','reasoning_param'} and conf['arm']==m['arm']=='inline-low' and type(input_) is str, 'archived request schema')
        check(conf['model']==m['model'] and m['prompt_bytes']==len(raw) and sha(raw)==m['prompt_sha256'], 'meta input hash and byte length')
        check(m['tools']==[] and m['permissions']=={'filesystem':'none','network':'none','single_turn':True}, 'protocol declared scope')
        check(m['protocol']['inline_manifest']==list(INLINE) and m['protocol']['inline_missing']==[], 'bounded omission ledger')
        v=split_prompt(input_,blobs)
        check(not any(v['whole_omitted_body_present'].values()),'nominally hidden table fully present')
        packet.append(b); inputs.append(raw); visible.append(v)
        rs.append({'slot':r,'meta_prompt_match':True,'duration_unknown':m['duration_s'] is None,'started_at_unknown':m['started_at'] is None,
                   **receipt(blobs[r+'_receipt'],m,blobs[r+'_answers'],truth,qids)})
    check(len(set(packet))==len(set(inputs))==1 and all(v==visible[0] for v in visible), 'requests/tool envelopes diverge')
    return truth,{'archived_requests':3,'unique_archived_request_bytes':1,'unique_client_input_utf8':1,
                  'archived_request_bytes':len(packet[0]),'client_input_utf8_bytes':len(inputs[0]),
                  'declared_plan_missing_items':0,'canonical_inputs':len(INLINE)+len(OMITTED),
                  'visible_inputs':len(INLINE),'omitted_input_bytes':{p:len(blobs[k]) for p,k in OMITTED.items()},
                  'configured_tool_count':0,'archive_has_tools_field':False,'actual_backend_input':'unknown',
                  **visible[0], 'old_receipts':rs}


def row_projection(blob):
    wanted=('issuing_country','ip_country','eur_amount','has_fraudulent_dispute')
    stream=io.TextIOWrapper(io.BytesIO(blob),encoding='utf-8',newline='')
    rd=csv.reader(stream,strict=True); header=next(rd)
    check(len(set(header))==len(header) and set(wanted)<=set(header),'CSV header')
    idx=[header.index(k) for k in wanted]
    for row in rd:
        check(len(row)==len(header), 'CSV row width')
        issuer,ip,s,f=(row[i] for i in idx)
        check(issuer!='' and ip!='' and f in {'True','False'} and bool(re.fullmatch(r'[0-9]+(?:\.[0-9]{1,2})?',s)), 'bounded row projection type')
        whole,_,cents=s.partition('.')
        yield issuer,ip,100*int(whole)+int((cents+'00')[:2]),f=='True'


def tables(rows, issuer_flip=None, ip_flip=None):
    issuers=Counter(); geo=defaultdict(lambda:[0,0]); n=0
    for i,j,v,f in rows:
        if issuer_flip: i=issuer_flip.get(i,i)
        if ip_flip: j=ip_flip.get(j,j)
        issuers[i]+=1; geo[j][1]+=v; geo[j][0]+=v*int(f); n+=1
    return n,dict(issuers),dict(geo)


def score_label(values):
    maxval=max(values.values()); leaders=sorted(k for k,v in values.items() if v==maxval)
    return leaders[0] if len(leaders)==1 else None


def finance_qs(blobs, truth):
    rows=list(row_projection(blobs['payments']))
    n,i,ip=tables(rows)
    check(n>0 and tables(reversed(rows))==(n,i,ip), 'order-only equivariance')
    win=score_label(i); check(win and win==truth['gold']['5'], 'q5 fixed source inconsistent with gold')
    after=sorted([(count,k) for k,count in i.items() if k!=win],key=lambda kv:(-kv[0],kv[1]))
    q5_runner_up=after[0][1]; gap=i[win]-i[q5_runner_up]; check(gap>0,'q5 missing gap')
    k=gap//2+1
    def transfer(k):
        j=i.copy(); j[win]-=k; j[q5_runner_up]+=k
        return {'reassigned_rows':k,'two_counts':[j[win],j[q5_runner_up]],'winner':score_label(j)}
    before,after=transfer(k-1),transfer(k)
    check(before['winner']!=q5_runner_up and after['winner']==q5_runner_up, 'minimal reassignment not verified')
    n_1,ii,ip1=tables(rows,{win:q5_runner_up,q5_runner_up:win})
    check(n_1==n and ip1==ip and ii[win]==i[q5_runner_up] and ii[q5_runner_up]==i[win] and score_label(ii)==q5_runner_up, 'q5 counterfactual table projection')
    def named_pairs(tab):
        check(set(OPTIONS)<=set(tab) and all(tab[p][1]>0 for p in OPTIONS),'missing named IP candidate')
        return {p:tab[p] for p in OPTIONS}
    f=lambda tab: score_label({p:Fraction(*v) for p,v in named_pairs(tab).items()})
    win49=f(ip); check(win49 and OPTIONS[win49]+'. '+win49==truth['gold']['49'],'q49 aggregate / gold mismatch')
    n_2,i2,ii49=tables(rows,ip_flip={'NL':'BE','BE':'NL'})
    check(n_2==n and i2==i and named_pairs(ii49)['NL']==ip['BE'] and named_pairs(ii49)['BE']==ip['NL'] and f(ii49)=='NL' and f(ii49)!=win49,'q49 counterfactual table projection')
    total=lambda g:[sum(v[j] for v in g.values()) for j in range(2)]
    check(total(ip)==total(ii49),'counterfactual global totals')
    check(score_label({'A':1,'B':1}) is None, 'tie refused')
    return {'rows':n,'q5':{'winner':win,'runner_up':q5_runner_up,'issuers':dict(sorted(i.items())),'lead':gap,
                 'minimum_rows_flip':k,'boundary':[before,after],'swap_winner':score_label(ii),'swap_ip_aggregates_unchanged':ip1==ip},
            'q49':{'winner':win49,'named_cents':named_pairs(ip),'total_cents':total(ip),
                   'swap_winner':f(ii49),'swap_named_cents':named_pairs(ii49),'swap_issuers_unchanged':i2==i},
            'control_row_order_invariant':True,'control_tie_not_a_winner':True,
            'visible_input_bytes_change_in_either_world':False,'q70_policy_grounding':'not-established'}


def run(repo,manifest):
    blobs=contents(repo,manifest)
    truth,visibility=observe(blobs)
    return {'fixed_sources':{'paths':26,'unique_blobs':24},'visibility':visibility,'projected_tables':finance_qs(blobs,truth)}


if __name__=='__main__':
    root=Path(sys.argv[1] if len(sys.argv)>1 else '.').resolve()
    p=Path(__file__).with_name('pins.json')
    ans=run(root,p)
    print(json.dumps(ans,indent=2,sort_keys=True,ensure_ascii=False))
