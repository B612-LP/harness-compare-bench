#!/usr/bin/env python3
"""Read only fixed Git projections; classify observations, not provider causes."""
import argparse
from collections import Counter
from datetime import datetime, timedelta
import hashlib
from itertools import product
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys

COMMIT = '6e9864503473fea73a886e0ca766bebb522c2eb7'
PIN_SHA = '8ea7b2b4886447dc8f91384feac43fbac23df195d1ccd55e168a0db648101358'
CASE, BATCH, RULE = 'tb-cargo-plan', 'r20261101-yuanbao-n3', 'freeze-20261031-wb-v2'
Y = '3-表现现场/'+BATCH+'/'
Z = '3-表现现场/r20261102-yuanbao-tb-control/'
FORMAL = '3-表现现场/r1101-formal-b1/'
F = FORMAL+'runs/yuanbao__tb-cargo-plan/'
STOP = '5-评测报告/未知登记-2026-11-02-r4.json'
NEUTRAL = Y+'runs/_diagnosis/probe-tb-content-gate.json'
SLOTS = ((1,''), (2,''), (1,'b'), (2,'b'))
UNKNOWN = 'unknown'


def need(value, message):
    if not value:
        raise ValueError(message)


def sha(b):
    return hashlib.sha256(b).hexdigest()


def unique_pairs(pairs):
    d = {}
    for k, v in pairs:
        need(k not in d, 'duplicate JSON member')
        d[k] = v
    return d


def invalid_number(_):
    raise ValueError('nonfinite JSON')


def loads(b):
    return json.loads(b.decode('utf-8'), object_pairs_hook=unique_pairs, parse_constant=invalid_number)


def canonical(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False)


def sid(rep, suffix=''):
    return f'{BATCH}:yuanbao:{CASE}:r{rep}{suffix}'


def slot_file(rep,suffix):
    return Y+f'runs/{CASE}/run-{CASE}__r{rep}{suffix}.json'


def hashes(a,b):
    need(all(type(d) is str and re.fullmatch(r'[a-f0-9]{64}',d) for d in (a,b)), 'claimed digest shape')
    return a,b


def duration(t0,t1):
    a,b = (datetime.fromisoformat(t) for t in (t0,t1))
    need(a.utcoffset() == b.utcoffset() == timedelta(hours=8) and b >= a, 'event date geometry')
    d = (b-a).total_seconds()
    need(d.is_integer(), 'event precision')
    return int(d)


def keyed(rows, key):
    out = {}
    for r in rows:
        k = key(r)
        need(k not in out, 'duplicate scoped key')
        out[k] = r
    return out


def load_fixed(repo, manifest):
    raw = manifest.read_bytes()
    need(sha(raw) == PIN_SHA, 'fixed manifest digest mismatch')
    data = loads(raw)
    pins = data['paths']
    expect = {Y+'batch-summary.json', Y+'README.md', NEUTRAL, Z+'control-events.json', Z+'README.md',
              FORMAL+'formal-b1-events.json', F+'TASK.md', F+'meta.json', F+'score-receipt.json', STOP}
    expect |= {slot_file(rep,suffix) for rep,suffix in SLOTS}
    need(data['commit'] == COMMIT and set(pins) == expect and len({p['oid'] for p in pins.values()}) == 14, 'source scope')
    out = {}
    for p, x in pins.items():
        q = PurePosixPath(p)
        need(not q.is_absolute() and '..' not in q.parts and str(q) == p, 'repository path')
        true = subprocess.check_output(['git','--no-replace-objects','rev-parse','--verify',f'{COMMIT}:{q}'], cwd=repo, timeout=10).decode('ascii').strip()
        need(true == x['oid'] and re.fullmatch(r'[a-f0-9]{40}',true), 'path/blob mismatch')
        b = subprocess.check_output(['git','--no-replace-objects','cat-file','blob',true], cwd=repo, timeout=10)
        need(len(b) == x['bytes'] and sha(b) == x['sha256'], 'source byte mismatch')
        out[p] = b
    return out


def scope_key(row):
    c,n,s = row['case'],row['rep'],row['slot_suffix']
    need(type(c) is str and type(n) is int and type(s) is str, 'slot identity types')
    return c,n,s


def stage(kind, create=UNKNOWN, text=UNKNOWN, attach=UNKNOWN, delivered=UNKNOWN, score=None, eligible=False):
    return dict(kind=kind, conversation_report=create, task_text_receipt=text, attachment_claim=attach,
                attachment_truth=UNKNOWN, wire_payload=UNKNOWN, independent_receiving_side_content_witness=False,
                completion_record=delivered, formal_score=score, formal_admission=eligible)


def older_attempts(src):
    summary = loads(src[Y+'batch-summary.json'])
    need(summary['batch'] == BATCH and summary['derived_from_private_receipts'] is True, 'repeat scope')
    table = keyed(summary['rows'],scope_key)
    targets = {(CASE,rep,suffix) for rep,suffix in SLOTS}
    need({k for k in table if k[0] == CASE} == targets, 'four distinct cargo attempts')
    need('tb r3' in src[Y+'README.md'].decode('utf-8') and '从未发射' in src[Y+'README.md'].decode('utf-8'), 'unlaunched note')
    scores = {}
    for i,(rep,suffix) in enumerate(SLOTS,1):
        path = slot_file(rep,suffix)
        raw = loads(src[path]); entry=table[(CASE,rep,suffix)]
        need(canonical(raw)==canonical(entry) and scope_key(raw)==(CASE,rep,suffix) and raw['run_id']==sid(rep), 'repeat summary versus own slot')
        need(raw['status'] is raw['conversation_id'] is raw['grading'] is raw['correction'] is None and raw['rule_frozen_ref']==RULE and
             raw['launch_verdict']=='launch_infra_invalid' and raw['final_adjudication']=='launch_invalid' and
             type(raw['workspace_files_sealed']) is int and raw['workspace_files_sealed']==0, 'repeat launch and no receipt')
        h = hashes(raw['prompt_sha256'],raw['inputs_sha256'])
        claim = raw['launch_failure_evidence']
        need(type(claim) is str and (('900s' in claim and 'Quill 已同步' in claim) if suffix else claim=='timed out'), 'repeat diagnostic specificity')
        scores[i] = (raw,h,claim)
    c = Counter(x[0]['run_id'] for x in scores.values())
    need(sorted(c.values())==[2,2], 'logical run alias classes')
    return scores


def link_control(older, control, failure):
    # Control refs include suffix while older repeated `run_id` deliberately does not.
    refs=control['payload_identical_to']; fs=control['failure_string_byte_identical_to']
    need(type(refs) is list and fs==refs and len(refs)==2 and len(set(refs))==2, 'duplicate or unaligned reference lists')
    scoped={r['run_id']+r['slot_suffix']:i for i,(r,_,_) in older.items()}
    links=[]
    for ref in refs:
        need(ref in scoped, 'reference misses scoped attempt')
        i=scoped[ref]; r, h, s=older[i]
        need(r['slot_suffix']=='b' and h==hashes(control['prompt_sha256'],control['inputs_as_sha256'])
             and s.encode('utf-8')==failure.encode('utf-8'), 'payload or failure differs')
        links.append(i)
    need(set(links)=={3,4},'matching intended suffixes')
    return sorted(links)


def later_stages(src,older):
    doc=loads(src[Z+'control-events.json'])
    events=keyed(doc['events'],lambda x:x['event_id'])
    b=doc['batch']; p=f'{b}:yuanbao:{CASE}:'
    need(doc['schema_version']==2 and b=='r20261102-yuanbao-tb-control' and set(events)=={b+':preflight',p+'ctl1',p+'manual'},'control roster')
    pre,auto,hand=(events[x] for x in (b+':preflight',p+'ctl1',p+'manual'))
    need(pre['category']=='interface_preflight' and '零产品消息发送' in pre['note'], 'preflight is non-send')
    need(all(x['category']=='product_run' and x['kind']=='content_gate_probe' and x['case']==CASE and
             x['zero_official_admission'] is True for x in (auto,hand)), 'probe identity and exclusion')
    ah,bh=(hashes(x['prompt_sha256'],x['inputs_as_sha256']) for x in (auto,hand))
    need(ah==bh and {q for _,q,_ in older.values()}=={ah}, 'declared digest class')
    need(auto['rule_frozen_ref']==RULE and auto['rep']=='ctl1' and auto['conversation_created'] is False and
         auto['result']=='send_swallowed_no_conversation' and auto['probe_outcome']=='swallow_reproduced', 'client-recorded observation')
    need(hand['conversation_created'] is True and hand['result']=='text_delivered_attachment_stripped' and
         hand['probe_outcome']=='attachment_strip_observed' and hand['evidence_grade'].startswith('operator-transcribed') and
         'only the task description text came through' in hand['assistant_reply_transcript'] and
         'not uploaded to the sandbox' in hand['assistant_reply_transcript'] and '未重传' in hand['assistant_followup'], 'operator transcript scope')
    arms=(auto['arm'],hand['arm'])
    need('automated_' in arms[0] and 'manual_' in arms[1] and len(set(arms)) == 2, 'different observed capture paths')
    mid=auto['midflight_diagnostic']; failure=auto['failure_string']; t=auto['at']
    need(mid['generating_state'] is False and type(mid['composer_synced_chars']) is int and mid['composer_synced_chars']>0 and
         type(mid['attachment_chip']) is int and mid['attachment_chip']==1, 'local composer observation')
    m=re.search(r'\+(\d+)s ',failure)
    need(m is not None,'window label')
    rel=link_control(older,auto,failure)
    need('各一次发送' in doc['note'] and '单发协议不重试' in doc['note'], 'declared accounting not network counts')
    old_stop=keyed(loads(src[STOP])['items'],lambda x:x['id'])['yuanbao-tb-content-gate']
    need(old_stop['investigation_status']=='closed_two_round_discrimination' and '不再发射' in old_stop['next_step'] and
         set(old_stop['evidence'])=={Z+'control-events.json',Z+'README.md',Y+'batch-summary.json',NEUTRAL} and
         '零正式表准入' in src[Z+'README.md'].decode('utf-8'), 'stop source and no new slot')
    stats=dict(composer_char_label=mid['composer_synced_chars'], attachment_chip_label=mid['attachment_chip'],
               window_label_seconds=int(m.group(1)), labelled_events_elapsed_seconds=duration(t,auto['failed_at']),
               midflight_elapsed_seconds=duration(t,mid['at']),
               manual_at_field_earlier_seconds=duration(hand['at'],t),
               attached_raw_requests=0, manual_witness='operator_transcript', formal_admissions=0,
               record_count=len(events), actual_network_send_count=None, scoped_failure_match_positions_in_four_slot_order=rel,
               no_completed_task_record_both=True,
               observed_conversation_outcomes_differ=True, retained_stop_decision=True)
    return ah, stats, auto


def earlier_formal(src, p_hash):
    raw=loads(src[FORMAL+'formal-b1-events.json']); events=keyed(raw['events'],lambda x:x['event_id'])
    ident=f'formal-b1-yuanbao-{CASE}-01'; e=events[ident]
    meta=loads(src[F+'meta.json']); r=loads(src[F+'score-receipt.json'])
    need(e['identity']['state']=='known' and canonical(e['identity']['value'])==canonical(meta['identity']) and
         meta['event_id']==ident==meta['identity']['event_id'] and meta['run_id']==meta['identity']['run_id'] and
         meta['batch']=='r1101-formal-b1' and meta['final_adjudication']=='valid', 'formal provenance identity')
    need(e['category']=='product_run' and e['product']=='yuanbao' and e['case_id']==CASE and e['group']=='B_native' and
         e['experiment'] is False, 'formal B cohort')
    ee=e['sources']; by=keyed(ee,lambda x:x['path'])
    for f in ('TASK.md','meta.json','score-receipt.json'):
        need(by[F+f]['sha256']==sha(src[F+f]),'formal registered object digest')
    need(all(type(x['value']) is bool and x['value'] and x['state']=='known' for x in e['gates'].values()) and
         set(e['gates'])=={'rules_frozen','case_valid','contamination_free','evidence_valid','scoring_reviewable'}, 'formal declared eligibility')
    for name,key in [('identity','/identity'),('score','/score')]:
        ref=e[name]['refs']; need(len(ref)==1 and ref[0]['pointer']==key and
             ee[ref[0]['source']]['path']==F+('meta.json' if name=='identity' else 'score-receipt.json'),'formal structured pointer')
    q=r['score']
    need(e['score']['state']=='known' and canonical(q)==canonical(e['score']['value']) and
         all(type(q[k]) is int for k in ('earned','assessed','possible','reward')) and q['earned']==q['reward']==0 and
         q['possible']==q['assessed']==27 and q['rule_version']==meta['rule_version'], 'formal historical score')
    need(e['original_time']['state']=='known' and e['original_time']['value']==meta['started_at'] and
         datetime.fromisoformat(meta['finished_at']).date().isoformat()=='2026-10-30', 'earlier labelled formal observation')
    need(sha(src[F+'TASK.md'])==p_hash, 'formal task byte/digest equality')
    need(not any('inputs_as' in k for k in by),'unexpected registered formal attachment source')
    return dict(earned=q['earned'], assessed=q['assessed'], possible=q['possible'], reward=q['reward'])


def older_neutral(src):
    z=loads(src[NEUTRAL]); need(z['record_type']=='diagnosis_probe' and z['probe_id']==BATCH+':probe:tb-content-gate' and
                    type(z['conversation_id']) is str and len(z['conversation_id'])>0 and 'excluded from run accounting' in z['accounting'],
                    'neutral older report type')
    m=re.fullmatch(r'conversation created in (\d+)s',z['result'])
    need(m is not None and 'neutral text' in z['setup'] and 'identical file hash' in z['setup'] and
         'same attachment' in z['contrast'], 'neutral evidence scope')
    return dict(create_label_seconds=int(m.group(1)), different_text_claimed=True,
                same_attachment_narrative_only=True, numeric_attachment_hash_bound=False, included_in_batch_rows=False)


def worlds():
    auto={'not_received':(False,False), 'received_no_creation':(True,False), 'created_unobserved':(True,True)}
    # True receipt/creation in this toy model; the recorded reports are held fixed.
    ws=[dict(automated_case=k, actual_auto_received=recv, actual_auto_created=created, actual_manual_access=found)
        for (k,(recv,created)),found in product(auto.items(),(False,True))]
    same=dict(auto_creation_seen_in_client_report=False,
              manual_creation_reported=True,
              reported_manual_attachment_unavailable=True,
              completed_delivery_recorded_in_either_followup=False)
    accepted = [w for w in ws if w['actual_auto_created'] is False]
    reduced = [w for w in accepted if w['actual_manual_access'] is False]
    graphs=[]
    for name,produce in (('path_only',lambda p,u:p), ('background_only',lambda p,u:u)):
        graph=[dict(background=u,created_if_automated=produce(0,u),created_if_manual=produce(1,u)) for u in (0,1)]
        obs=[graph[0]['created_if_automated'],graph[1]['created_if_manual']]
        eff=[row['created_if_manual']-row['created_if_automated'] for row in graph]
        need(obs==[0,1] and len(set(eff))==1, 'structural sensitivity')
        graphs.append(dict(name=name, rows=graph, observed_creation=obs, effect_at_either_background=eff[0]))
    return dict(fixed_observation=same, logical_worlds=ws, count=len(ws), if_no_observation_forced_to_no_actual_creation=len(accepted),
                if_also_manual_claim_forced_to_truth=len(reduced), same_observation_different_causes=graphs,
                product_cause_identified=False)


def scope_controls(older, auto, comparisons, formal_bound):
    def rejected(f):
        try:
            f()
        except ValueError:
            return True
        return False
    fail=auto['failure_string']; changed=dict(auto)
    moved=[sid(1),sid(2,'b')]
    changed['payload_identical_to']=changed['failure_string_byte_identical_to']=moved
    mark=dict(auto); mark['inputs_as_sha256']='0'*64
    x=worlds()
    r=dict(logical_id_loses_two_attempts=len({a['run_id'] for a,_,_ in older.values()})+2==len(older),
           wrong_suffix_refused=rejected(lambda:link_control(older,changed,fail)),
           same_task_wrong_attachment_refused=rejected(lambda:link_control(older,mark,fail)),
           shared_formal_text_not_two_digest_peer=formal_bound and all(a[1] for a in older.values()),
           transcript_not_physical_truth=any(w['actual_manual_access'] for w in x['logical_worlds']),
           preflight_not_product_message=comparisons['record_count']==3 and comparisons['formal_admissions']==0,
           stage_matters=comparisons['no_completed_task_record_both'] and comparisons['observed_conversation_outcomes_differ'])
    need(all(r.values()),'planned controls failed')
    return r


def project(src):
    repeat=older_attempts(src); joint, C, auto = later_stages(src,repeat)
    F0=earlier_formal(src,joint[0]); N=older_neutral(src)
    rows=[stage('repeat_timeout'),stage('repeat_timeout'),
          stage('repeat_window',create='not_observed'),stage('repeat_window',create='not_observed'),
          stage('followup_automated',create='not_observed',delivered='not_reported'),
          stage('followup_manual',create='reported_yes',text='operator_transcribed',attach='unavailable_self_report',delivered='not_reported'),
          stage('neutral_diagnosis',create='reported_yes_indirect'),
          stage('earlier_formal',score=F0,eligible=True)]
    payload=dict(declared_prompt_and_attachment=6, retained_formal_task_bytes_match_public_digest=1,
                 neutral_attachment_same_narrative=1, fixed_raw_wire_matches=0,
                 related_heterogeneous_observations=len(rows))
    counts=dict(fixed_observations=len(rows), remade_summary_exact_rows=len(repeat), repeated_logical_id_class_sizes=[2,2],
                historical_repeat_base_timeouts=2, explicit_repeat_window=2, historical_repeat_not_launched=1,
                followup_product_events=2, interface_preflight_non_send=1, neutral_excluded_from_batch=1,
                eligible_earlier_formal_scores=sum(r['formal_admission'] for r in rows), score_null_rows=sum(r['formal_score'] is None for r in rows))
    return dict(schema='yuanbao-delivery-stages-v1', fixed_source_paths=len(src), accounting=counts, stage_view=rows,
                payload=payload, followup=C, neutral=N, logical_sensitivity=worlds(), controls=scope_controls(repeat,auto,C,True))


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo',type=Path,default=Path.cwd())
    parser.add_argument('--manifest',type=Path,default=Path(__file__).with_name('pins.json'))
    opt=parser.parse_args()
    try:
        out=project(load_fixed(opt.repo,opt.manifest))
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, OSError, subprocess.SubprocessError) as exc:
        print(f'projection refused: {type(exc).__name__}: {exc}',file=sys.stderr)
        return 2
    print(json.dumps(out,ensure_ascii=False,sort_keys=True,indent=2,allow_nan=False))
    return 0


if __name__=='__main__':
    sys.exit(main())
