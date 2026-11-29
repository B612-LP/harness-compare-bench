#!/usr/bin/env python3
"""Fixed public WorkBuddy derivatives; output only slot ordinals and local statistics."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
from decimal import Decimal
import hashlib
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys


PIN = '48aa01440ac20e3cd9dc71b4599e72fba5be4d48253cce10a685ea616aed7bc7'
COMMIT = '6e9864503473fea73a886e0ca766bebb522c2eb7'
BASE = '3-表现现场/'
REGS = (BASE+'r20261031-wb-formal/formal-wb-events.json',
        BASE+'r20261031-wb-replacement/formal-wb-replacement-events.json')
CASES = ('bird-ca-schools-15', 'dabstep-payments-10', 'exercism-py-6',
         'lcb-recent-hard-4', 'tb-cargo-plan')
SELECTORS = (CASES, (CASES[1], CASES[3], CASES[4]))
STRUCTURAL = ('meta.json', 'event-evidence.json', 'adjudication.json',
              'artifact-manifest.json', 'derivation.json', 'trace.public-derived.jsonl')
FIELDS = ('backupTime', 'existedAtTrack', 'version')
ACTIONS = ('function_call', 'function_call_result')
ROW_KINDS = set(ACTIONS+('message','reasoning','session-meta','file-history-snapshot','ai-title'))


def need(test, reason):
    if not test:
        raise ValueError(reason)


def strict_pairs(pairs):
    answer = {}
    for key, value in pairs:
        need(key not in answer, 'duplicate JSON member')
        answer[key] = value
    return answer


def invalid_constant(_):
    raise ValueError('non-finite JSON value')


def decode(raw):
    return json.loads(raw.decode('utf-8', errors='strict'), object_pairs_hook=strict_pairs,
                      parse_float=Decimal, parse_constant=invalid_constant)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def digest(v, n):
    return type(v) is str and re.fullmatch('[0-9a-f]{'+str(n)+'}',v) is not None


def string(v):
    return type(v) is str and bool(v.strip())


def rel(v):
    return (string(v) and '\\' not in v and '\x00' not in v and ':' not in v
            and not any(part in ('', '.', '..') for part in v.split('/')))


class Source:
    def __init__(self, repo, pins):
        self.repo = repo
        self.seen = set()
        raw = pins.read_bytes()
        need(sha(raw) == PIN, 'fixed manifest digest mismatch')
        j = decode(raw)
        need(j['commit'] == COMMIT and j['registries'] == list(REGS), 'manifest scope')
        self.map = j['paths']
        need(len(self.map) == 75 and len({r['oid'] for r in self.map.values()}) == 75,
             'manifest denominator')
        self.cache = {}

    def git(self, *args):
        return subprocess.check_output(['git','-C',str(self.repo),*args], timeout=20)

    def read(self, path):
        need(rel(path) and path in self.map, 'unpinned source path')
        if path not in self.cache:
            p = self.map[path]
            need(digest(p['oid'],40) and digest(p['sha256'],64), 'manifest object shape')
            need(self.git('rev-parse', COMMIT+':'+path).decode().strip() == p['oid'], 'pin path to object')
            need(self.git('cat-file','-t',p['oid']).strip() == b'blob', 'source type')
            data = self.git('cat-file','blob',p['oid'])
            need(sha(data)==p['sha256'], 'blob content digest')
            self.cache[path]=data
        self.seen.add(path)
        return self.cache[path]

    def json(self, path):
        return decode(self.read(path))


def registered(reg, path, data):
    found=[q for q in reg if type(q) is dict and q.get('path') == path]
    return len(found)==1 and found[0].get('sha256')==sha(data)


def utc_ms(v):
    need(type(v) is str and re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d',v), 'whole-second label')
    moment=datetime.fromisoformat(v)
    need(moment.tzinfo is not None,'time zone')
    d=moment-datetime(1970,1,1,tzinfo=timezone.utc)
    return (d.days*86400+d.seconds)*1000


def trace_rows(raw, derived):
    lines=raw.split(b'\n')
    need(lines.pop()==b'' and lines and all(lines), 'trace framing')
    need(derived['label']=='explicit-public-derived-not-complete-original'
         and digest(derived['original_trace_sha256'],64)
         and sha(raw)==derived['derived_trace_sha256'],'trace derivation')
    mapping=derived['line_mapping']
    need(type(derived['line_count']) is int and derived['line_count']==len(lines)==len(mapping),'line count')
    for i,(line,n) in enumerate(zip(lines,mapping),1):
        need(type(n['derived_line']) is int and type(n['original_line']) is int
             and n['derived_line']==n['original_line']==i
             and n['derived_line_sha256']==sha(line) and digest(n['original_line_sha256'],64),
             'line binding')
    rows=[decode(x) for x in lines]
    need(all(type(r) is dict and r.get('type') in ROW_KINDS for r in rows),'trace row type')
    need(all(type(r.get('timestamp')) is int and r['timestamp']>=0 for r in rows),'timestamp integer')
    return rows


def action_key(r):
    answer=tuple(r.get(k) for k in ('sessionId','callId','name'))
    return answer if all(map(string,answer)) else None


def action_edges(rows):
    by=defaultdict(lambda:[[],[]]); loose=[0,0]
    for i,r in enumerate(rows,1):
        if r['type'] not in ACTIONS:
            continue
        j=ACTIONS.index(r['type']); k=action_key(r)
        if k is None:
            loose[j]+=1
        else:
            by[k][j].append(i)
    edges=[]; ambiguous=[0,0]
    for calls,results in by.values():
        if len(calls)==len(results)==1:
            edges.append((calls[0],results[0]))
        else:
            ambiguous[0]+=len(calls); ambiguous[1]+=len(results)
    return sorted(edges),loose,ambiguous


def complete_text(r):
    content=r.get('content')
    return (r.get('type')=='message' and r.get('role')=='assistant'
            and r.get('status')=='completed' and type(content) is list
            and any(type(x) is dict and x.get('type')=='output_text' and string(x.get('text')) for x in content))


def store_ids(rows):
    by={}
    for i,r in enumerate(rows,1):
        if 'id' not in r:
            need(r['type']=='file-history-snapshot','row id missing outside snapshot')
        else:
            need(string(r['id']) and r['id'] not in by,'row id repeated/invalid')
            by[r['id']]=i
    return by


def window_label(rows, t0, t1, freeze):
    complete=[i for i,r in enumerate(rows,1) if complete_text(r)]
    times=[r['timestamp'] for r in rows]
    past=None if not complete else rows[complete[0]:]
    return dict(rows=len(rows), completed_text_count=len(complete),
                first_completed_line=complete[0] if complete else None,
                last_completed_line=complete[-1] if complete else None,
                first_completed_ms=times[complete[0]-1]-t0 if complete else None,
                last_completed_ms=times[complete[-1]-1]-t0 if complete else None,
                calls_after_first_completed=sum(r['type']==ACTIONS[0] for r in past) if past is not None else None,
                results_after_first_completed=sum(r['type']==ACTIONS[1] for r in past) if past is not None else None,
                row_tail_ms=times[-1]-t0,
                highest_timestamp_ms=max(times)-t0,
                highest_timestamp_multiplicity=times.count(max(times)),
                last_completed_is_row_tail=bool(complete) and complete[-1]==len(rows),
                gap_finish_minus_last_row_ms=t1-times[-1],
                duration_from_labels_ms=t1-t0,
                freeze_minus_finish_ms=freeze-t1,
                before_start=sum(t<t0 for t in times), at_or_after_end_second=sum(t>=t1+1000 for t in times),
                extra_user_messages=max(0,sum(r['type']=='message' and r.get('role')=='user' for r in rows)-1))


def compare_edges(edges, times):
    eq=sum(times[r-1]==times[c-1] for c,r in edges)
    rev=[(c,r,times[r-1]-times[c-1]) for c,r in edges if times[r-1]<times[c-1]]
    return dict(ordered=len(edges)-eq-len(rev),equal=eq,reverse=len(rev),reverse_rows_ms=rev)


def order_view(rows, old, ids):
    ts=[r['timestamp'] for r in rows]
    keys={r['sessionId'] for r in rows if string(r.get('sessionId'))}
    need(len(keys)==1 and all(r['type']=='file-history-snapshot' or r.get('sessionId') in keys for r in rows),
         'trace session membership')
    e,untyped,ambiguous=action_edges(rows)
    need(old['every_tool_call_reviewed'] is True and type(old['tool_calls']) is list,'old review scope')
    listed={}
    for c in old['tool_calls']:
        i=c['line']; rr=c['result_lines']
        need(type(i) is int and 1<=i<=len(rows) and i not in listed and type(rr) is list and
             all(type(k) is int and 1<=k<=len(rows) for k in rr),'old call positions')
        obj=rows[i-1]
        need(obj['type']==ACTIONS[0] and obj['callId']==c['call_id'] and obj['name']==c['name'],'old call identity')
        listed[i]=rr
    seen={i:[r] for i,r in e}
    concord=sum(rows[i-1]['type']==ACTIONS[0] and seen.get(i)==q for i,q in listed.items())
    p=[]; unresolved=0
    for i,r in enumerate(rows,1):
        par=r.get('parentId')
        if par is None:
            continue
        if not string(par) or par not in ids:
            unresolved+=1
        else:
            p.append((ids[par],i))
    primary=[(u,v) for u,v in e if u<v]; rank=[(ts[i-1],i) for i in range(1,len(rows)+1)]
    fail=[(u,v) for u,v in primary if rank[u-1]>rank[v-1]]
    return dict(typed_match_unique=len(e),shape_unknown_calls=untyped[0]+ambiguous[0],
                shape_unknown_results=untyped[1]+ambiguous[1], pair_rows_before=len(primary),
                unique_result_completed=sum(rows[v-1].get('status')=='completed' for _,v in primary),
                old_review_rows=len(listed), old_review_matches=concord,
                old_review_trace_unlisted=len(set(seen)-set(listed)),
                pair_timestamps=compare_edges(primary,ts), timestamp_first_lost_pairs=len(fail),
                premise_joint_cycle_pairs=len(fail),
                identifiable_parent_edges=len(p), unresolved_pointers=unresolved,
                parent_rows_before=sum(a<b for a,b in p), parent_timestamps=compare_edges(p,ts),
                adjacent_stamp_reversals=sum(a>b for a,b in zip(ts,ts[1:])),
                adjacent_stamp_equal=sum(a==b for a,b in zip(ts,ts[1:])))


def artifacts(src, pre, registry, case, manifest):
    need(manifest['case']==case and type(manifest['frozen_files']) is dict,'manifest case')
    selection=set(); aroot=pre+'artifacts/'
    for f in manifest['files']:
        p=f['path']; k=f['public_source']
        if not k.startswith(aroot):
            need(not k.startswith(pre) or f['kind']!='byte-identical-frozen-submission','slot artifact alias')
            continue
        need(rel(p) and p not in selection and k==aroot+p and f['kind']=='byte-identical-frozen-submission',
             'local submission identity')
        raw=src.read(k)
        need(registered(registry,k,raw) and digest(f['sha256'],64)
             and f['sha256']==sha(raw)==manifest['frozen_files'].get(p),'retained submission binding')
        selection.add(p)
    return selection


def snapshots(rows, ids, delivered):
    records=Counter(); types=Counter(); related=set(); tracked=set(); anchors=set()
    counts=Counter(); unknown=Counter()
    for i,r in enumerate(rows,1):
        if r['type']!='file-history-snapshot':
            continue
        counts['rows']+=1
        x=r['snapshot']; ref=r['messageId']; p=ids.get(ref)
        need(type(x) is dict and string(ref) and x['messageId']==ref
             and type(r['isSnapshotUpdate']) is bool and type(x['trackedFileBackups']) is dict,'snapshot shape')
        if p is None or p>=i or rows[p-1]['type']!='message':
            unknown['unbound']+=1
        else:
            counts['linked']+=1
            if rows[p-1].get('role')=='user':counts['user_linked']+=1
            anchors.add(p)
        counts['update']+=int(r['isSnapshotUpdate'])
        for path,z in x['trackedFileBackups'].items():
            counts['occurrences']+=1
            if not rel(path):
                unknown['path']+=1
                continue
            need(type(z) is dict and set(FIELDS)<=set(z),'backup record shape')
            need(type(z['backupTime']) is int and type(z['version']) is int
                 and type(z['existedAtTrack']) is bool,'backup field typing')
            allowed=set(FIELDS)|{'backupFileName'}
            extras=set(z)-allowed
            if extras:
                unknown['extra_fields']+=1
            if path in delivered:
                related.add(path); counts['overlap_occurrences']+=1
            tracked.add(path)
            records[z['existedAtTrack']]+=1
            types[('backupFileName' in z, bool(extras))]+=1
    return dict(rows=counts['rows'], strictly_linked=counts['linked'], user_linked=counts['user_linked'],
                distinct_linked_messages=len(anchors), updates=counts['update'],
                unbound=unknown['unbound'], path_unknown=unknown['path'],
                tracked_occurrences=counts['occurrences'], distinct_tracked_paths=len(tracked),
                tracked_declares_existed=records[True], tracked_declares_absent=records[False],
                tracked_unknown_fields=unknown['extra_fields'],
                tracked_backup_name_present=sum(c for (k,_),c in types.items() if k),
                retained_submission_paths=len(delivered), same_path_occurrences=counts['overlap_occurrences'],
                same_paths=len(related), timestamped_content_hash_paths=0 if not unknown['extra_fields'] else None,
                earlier_actual_bytes_and_availability=None)


def reductions(slot):
    e=slot['endpoint']; o=slot['order']; s=slot['snapshots']; p=o['parent_timestamps']; j=o['pair_timestamps']
    return dict(slots=1, official_status_valid=int(slot['adjudication']=='valid'),
                official_status_invalid=int(slot['adjudication']=='invalid'),
                trace_rows=e['rows'], completed_text=e['completed_text_count'],
                local_final_is_row_tail=int(e['last_completed_is_row_tail']),
                row_tail_is_unique_max=int(e['row_tail_ms']==e['highest_timestamp_ms'] and e['highest_timestamp_multiplicity']==1),
                calls_after_first_completed=e['calls_after_first_completed'] or 0,
                results_after_first_completed=e['results_after_first_completed'] or 0,
                slots_with_tool_after_first=int(bool(e['calls_after_first_completed'] or e['results_after_first_completed'])),
                same_finish_freeze_label=int(e['freeze_minus_finish_ms']==0),
                pair_rows_before=o['pair_rows_before'], old_review_matched=o['old_review_matches'],
                action_stamp_forward=j['ordered'], action_stamp_tied=j['equal'], action_stamp_reverse=j['reverse'],
                timestamp_first_lost_pairs=o['timestamp_first_lost_pairs'], parent_edges=o['identifiable_parent_edges'],
                parent_stamp_forward=p['ordered'], parent_stamp_tied=p['equal'], parent_stamp_reverse=p['reverse'],
                adjacent_stamp_reversals=o['adjacent_stamp_reversals'], adjacent_stamp_equal=o['adjacent_stamp_equal'],
                snapshot_rows=s['rows'], snapshot_links=s['strictly_linked'],
                backup_records=s['tracked_occurrences'], retained_paths=s['retained_submission_paths'],
                paths_shared_by_snapshot=s['same_paths'], proved_timed_content_paths=s['timestamped_content_hash_paths'] or 0)


def slot(src, e, reg, case, arm):
    pre=str(PurePosixPath(reg).parent)+'/runs/'+case+'/'
    registry=e['sources']; b={k:src.read(pre+k) for k in STRUCTURAL}
    need(all(registered(registry,pre+k,b[k]) for k in STRUCTURAL),'slot source registration')
    meta, event, adjud, file_manifest, derivation=(decode(b[k]) for k in STRUCTURAL[:-1])
    identity=e['identity']; iid=meta['identity']; v=meta['final_adjudication']
    need(identity['state']=='known' and iid==identity['value']==event['identity']
         and all(iid[k]==e[k] for k in ('event_id','category','product','group','experiment','case_id'))
         and iid['case_id']==case and iid['product']=='workbuddy' and iid['group']=='W_gateway'
         and iid['experiment'] is False and string(iid['run_id']), 'slot run identity')
    need(v==event['final_adjudication']==adjud['final_adjudication'] and v in ('valid','invalid'), 'adjudication state')
    original=e['original_time']
    need(original['state']=='known' and original['value']==meta['started_at']
         and original['refs']==[{'source':next(i for i,s in enumerate(registry) if s['path']==pre+'meta.json'),
                                 'pointer':'/started_at'}],'registered start label')
    t0=utc_ms(meta['started_at']); t1=utc_ms(meta['finished_at']); f=utc_ms(meta['artifact_frozen_at'])
    need(t1>=t0 and f>=t0 and meta['product_completion']=='completed'
         and meta['completion_method']=='database_terminal_and_stable_5s','declared completion metadata')
    duration=meta['duration_s']; need(type(duration) in (int,Decimal) and duration*1000==t1-t0,'duration witness')
    rows=trace_rows(b['trace.public-derived.jsonl'],derivation); ids=store_ids(rows)
    delivered=artifacts(src,pre,registry,case,file_manifest)
    return dict(slot=arm+str(CASES.index(case)+1), adjudication=v, wrapper_completed=True,
                endpoint=window_label(rows,t0,t1,f), order=order_view(rows,adjud,ids),
                snapshots=snapshots(rows,ids,delivered))


def control_rows():
    t=lambda i,k,**x: dict(timestamp=i,type=k,**x)
    call=t(3,ACTIONS[0],sessionId='test-session',callId='test-call',name='example')
    out=t(2,ACTIONS[1],sessionId='test-session',callId='test-call',name='example')
    msg=t(0,'message',role='assistant',status='completed',content=[{'type':'output_text','text':'synthetic'}])
    tie=dict(out,timestamp=3)
    one=[call,out]; two=[msg,call,out]
    outcome=window_label(two,0,1000,1000)
    field='synthetic-output.data'; dig=sha(b'synthetic-payload')
    w1=dict(path=field,frozen_sha=dig,snapshot=1,content_at_snapshot=None,finish=4)
    w2=dict(w1); full=[(w1,1),(w2,4)]
    z=lambda no,ty,fields:dict(timestamp=no,type=ty,**fields)
    control_trace=[z(0,'message',{'id':'first','role':'user'}),z(1,'file-history-snapshot',{
        'messageId':'first','snapshot':{'messageId':'first','trackedFileBackups':{field:{
            'backupTime':1,'existedAtTrack':True,'version':1}}}, 'isSnapshotUpdate':False})]
    sv=snapshots(control_trace,store_ids(control_trace),{field})
    def rejects(raw):
        try:
            d=decode(raw)
            return type(d.get('timestamp')) is not int
        except ValueError:
            return True
    return {
        'early_complete_followed_by_tools':outcome['calls_after_first_completed']==1 and not outcome['last_completed_is_row_tail'],
        'row_terminal_without_task_boundary':complete_text(msg) and 'turn_id' not in msg and 'root_closed' not in msg,
        'inversion_with_identity_match':action_edges(one)[0]==[(1,2)] and compare_edges([(1,2)],[3,2])['reverse']==1,
        'timestamp_tie_not_strict_time_order':action_edges([call,tie])[0]==[(1,2)] and compare_edges([(1,2)],[3,3])['equal']==1,
        'other_session':action_edges([call,dict(out,sessionId='other')])[0]==[],
        'wrong_name':action_edges([call,dict(out,name='other')])[0]==[],
        'actual_keys_but_wrong_slot':not registered([{'path':'slot-a/same','sha256':dig}],'slot-b/same',b'synthetic-payload'),
        'snapshot_earlier_content_distinct_worlds':full[0][0]==full[1][0] and full[0][1]!=full[1][1] and sv['same_paths']==1 and sv['timestamped_content_hash_paths']==0,
        'typed_time_false_refusal':rejects(b'{"timestamp":false}'),
        'duplicate_member_refusal':rejects(b'{"timestamp":1,"timestamp":2}')}


def project(src):
    all_rows=[]; aggregate={}
    for arm,r,want in zip(('F','R'),REGS,SELECTORS):
        e=src.json(r)['events']; by={ev['case_id']:ev for ev in e}
        need(len(by)==len(e)==len(want) and set(by)==set(want),'registered slot census')
        group=[slot(src,by[case],r,case,arm) for case in want]
        all_rows+=group
        aggregate[arm]=dict(sum((Counter(reductions(v)) for v in group),Counter()))
    need(src.seen==set(src.map) and len(all_rows)==8,'all fixed objects used')
    s=sum((Counter(reductions(x)) for x in all_rows),Counter())
    total={k:s[k] for k in sorted(reductions(all_rows[0]))}
    aggregate={arm:{k:row.get(k,0) for k in total} for arm,row in aggregate.items()}
    cc=control_rows(); need(all(cc.values()),'fixed negative controls')
    return dict(source_paths=len(src.seen),source_objects=len(src.map),scope='fixed_public_workbuddy_derivatives',
                total=total, groups=aggregate, slots=all_rows,
                control_count=len(cc), controls=cc,
                independently_known_product_terminal_times=0, known_poll_stability_windows=0,
                known_early_artifact_content_times=0)


def main():
    p=argparse.ArgumentParser(); p.add_argument('--repo',type=Path,default=Path('.'))
    p.add_argument('--pins',type=Path,default=Path(__file__).with_name('pins.json')); a=p.parse_args()
    try:
        print(json.dumps(project(Source(a.repo,a.pins)),ensure_ascii=False,sort_keys=True,indent=2))
    except (OSError,ValueError,KeyError,AttributeError,TypeError,IndexError,StopIteration,subprocess.SubprocessError) as e:
        print('projection refused: '+type(e).__name__+': '+str(e),file=sys.stderr); return 2
    return 0


if __name__=='__main__':
    sys.exit(main())
