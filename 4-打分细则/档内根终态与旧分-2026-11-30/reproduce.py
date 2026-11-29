#!/usr/bin/env python3
"""Project terminal evidence from a fixed public archive, without running archived code."""
import argparse
import copy
import datetime as dt
import hashlib
import json
import re
import subprocess
from pathlib import Path

COMMIT = '949fe65cc439532debba899a30bb6d984753c142'
PIN = '45d98effd3092236d3520a4360569047e00c83f1decbbd9f2c29d405163c59e2'
BASE = '3-表现现场/r1030-formal-a1'
REP = '3-表现现场/r1031-variance-n3/dsh/runs'
CASES = ('bird-ca-schools-15', 'dabstep-payments-10', 'exercism-py-6', 'lcb-recent-hard-4', 'tb-cargo-plan')
KINDS = {'completed', 'aborted', 'timeout', 'error', 'cancelled'}
EPOCH = dt.datetime(1970, 1, 1, tzinfo=dt.timezone.utc)


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def pairs(items):
    result = {}
    for k, v in items:
        require(k not in result, 'duplicate JSON field')
        result[k] = v
    return result


def failure(_):
    raise ValueError('non-JSON constant')


def decode(raw):
    return json.loads(raw.decode('utf-8'), object_pairs_hook=pairs, parse_constant=failure)


def lines(raw):
    out = [decode(x) for x in raw.removesuffix(b'\n').split(b'\n')]
    require(out and all(type(x) is dict for x in out), 'NDJSON row shape')
    return out


def fixed(root, manifest):
    raw = manifest.read_bytes()
    require(sha(raw) == PIN, 'manifest digest')
    pins = decode(raw)
    require(pins['commit'] == COMMIT and len(pins['files']) == 54, 'manifest domain')
    git = lambda *a: subprocess.check_output(['git', '-C', str(root), *a], env={'PATH': '/usr/bin:/bin:/opt/homebrew/bin', 'GIT_NO_LAZY_FETCH': '1', 'GIT_NO_REPLACE_OBJECTS': '1'}, timeout=8)
    out, objects = {}, set()
    for r in pins['files']:
        p, o = r['path'], r['oid']
        require(p not in out and p.startswith('3-表现现场/') and re.fullmatch('[0-9a-f]{40}', o), 'path coordinate')
        require(git('ls-tree', '--full-tree', '-z', COMMIT, '--', p) == f'100644 blob {o}\t{p}\0'.encode(), 'commit path disagreement')
        b = git('cat-file', 'blob', o)
        require(len(b) == r['bytes'] and sha(b) == r['sha256'], 'blob commitment')
        out[p] = b
        objects.add(o)
    require(len(objects) == 52, 'object count')
    return out


def one(rows, why):
    require(len(rows) == 1, why)
    return rows[0]


def ms(value):
    require(type(value) is str, 'wall date type')
    stamp = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
    require(stamp.tzinfo is not None and stamp.microsecond % 1000 == 0, 'wall date precision')
    diff = stamp - EPOCH
    return 1000 * (diff.days * 86_400 + diff.seconds) + diff.microseconds // 1000


def present(v):
    return type(v) is str and bool(v)


def second_label(value, wrapper):
    if value is None:
        return 'unknown'
    lo, hi = (x // 1000 for x in wrapper)
    v = value // 1000
    return 'before_start' if v < lo else 'start_label' if v == lo else 'inside_labels' if v < hi else 'finish_label' if v == hi else 'after_finish'


def receipt(meta, score, case, product, rep, entry):
    require((meta['case'], meta['product'], meta['form']) == (case, product, 'cli') and present(meta.get('workspace')), 'slot metadata')
    w = meta['workspace']
    if rep == 1:
        require(meta['batch'] == 'r1030-formal-a1' and (entry['case_id'], entry['product'], entry['category']) == (case, product, 'product_run'), 'formal registry scope')
        g = entry['identity']['value']
        require((g['run_id'], g['event_id']) == (meta['run_id'], entry['event_id']), 'formal registry identity')
    else:
        require((meta['batch'], meta['rep'], score['rep']) == ('r1031-variance-n3', str(rep), str(rep)) and meta['event_id'] == f'var-n3-dsh-{case}-r{rep}', 'repeat registry scope')
    require((score['case'], score['product'], score['run_id']) == (case, product, meta['run_id']), 'score coordinate')
    o = score['raw_checker_output']
    require(o['case'] == case, 'receipt case')
    score_cwd = ('same' if o['run_dir'] == w else 'different') if present(o.get('run_dir')) else 'unknown'
    require(score_cwd != 'different', 'conflicting receipt workdir')
    s = score['score']; values = [s[k] for k in ('earned', 'possible', 'assessed', 'reward')]
    require(all(type(v) is int for v in values), 'score integer')
    n, d, a, reward = values
    require(0 <= n <= a <= d and d > 0 and reward in (0, 1) and o['reward'] == reward, 'score axes')
    require(abs(float(s['reported']) - n * 100 / d) <= 0.005001 and abs(float(o['weighted']) - float(s['reported'])) <= .005001, 'score display precision')
    t = (ms(meta['started_at']), ms(meta['finished_at']))
    require(t[0] < t[1] and t[0] % 1000 == t[1] % 1000 == 0, 'wrapper seconds')
    return w, t, dict(ok=meta.get('status') == 'ok' and type(meta.get('exit_code')) is int and meta['exit_code'] == 0, earned=n, possible=d, assessed=a, reward=reward, receipt_slot_keys=True, receipt_workdir=score_cwd, receipt_direct_workdir_bound=score_cwd == 'same')


def out_text(body):
    xs = body.get('content')
    if type(xs) is not list or not xs or any(type(x) is not dict or x.get('type') != 'output_text' or type(x.get('text')) is not str for x in xs):
        return None
    result = ''.join(x['text'] for x in xs)
    return result if present(result) else None


def codex(rows, cwd, wrapper):
    h = one([r for r in rows if r.get('type') == 'session_meta'], 'codex header census')
    require(h is rows[0] and h['payload']['cwd'] == cwd, 'codex header workspace')
    events = [(i, r) for i, r in enumerate(rows) if r.get('type') == 'event_msg' and type(r.get('payload')) is dict]
    ai, a = one([(i, r) for i, r in events if r['payload'].get('type') == 'task_started'], 'codex task start census')
    p = a['payload']; key = p['turn_id']
    require(present(key) and p['root_turn_id'] == key, 'codex root key')
    ci, ctx = one([(i, r['payload']) for i, r in enumerate(rows) if r.get('type') == 'turn_context' and r['payload'].get('turn_id') == key and r['payload'].get('root_turn_id') == key], 'codex context census')
    require(ctx['cwd'] == cwd and ci > ai, 'codex context order')
    bs = [(i, r) for i, r in events if r['payload'].get('type') == 'task_complete']
    require(len(bs) <= 1, 'codex completion ambiguous')
    bi, b = bs[0] if bs else (len(rows), None)
    lo = ms(a['timestamp']); hi = None
    if b:
        q = b['payload']; hi = ms(b['timestamp']); require(ci < bi and lo < hi and (q['turn_id'], q['root_turn_id']) == (key, key) and type(p['started_at']) is int and type(q['started_at']) is int and p['started_at'] == q['started_at'], 'codex completion scope')
    by = [(i, r['payload']) for i, r in enumerate(rows) if r.get('type') == 'response_item' and r['payload'].get('type') == 'message' and r['payload'].get('role') == 'assistant' and r['payload'].get('phase') == 'final_answer']
    finals = [x for i, x in by if ai < i < bi]
    candidate = out_text(finals[0]) if len(finals) == 1 else None
    last = b['payload'].get('last_agent_message') if b else None
    relation = ('same' if last == candidate else 'different') if present(last) and present(candidate) else 'unknown'
    return dict(closed=b is not None, final_items=len(finals), outside_final_items=len(by)-len(finals), final_nonempty=candidate is not None if len(finals) == 1 else False if not finals else None, last_nonempty=present(last) if b and 'last_agent_message' in b['payload'] and (last is None or type(last) is str) else None, last_decoded_relation=relation, pair_confirmed=relation == 'same', window=[second_label(lo, wrapper), second_label(hi, wrapper)], positive_span=lo < hi if hi is not None else None)


def durable(src, base):
    path = base + '/agent-session/session.public-derived.jsonl.zstd'
    p = decode(src[base + '/agent-session/privacy-provenance.json']); z = src[path]
    require(p['status'] == 'privacy-derived-not-original' and p['derived_relative_filename'] == path and p['derived_bytes'] == len(z) and p['derived_sha256'] == sha(z), 'privacy derivative binding')
    raw = subprocess.check_output(['zstd', '-qdc', '--memory=64MB'], input=z, timeout=8)
    require(len(raw) <= 8_000_000, 'decompression limit')
    rs = lines(raw); require(len(rs) == p['verification']['event_count_derived'], 'derived declared census')
    return rs


def kind(r):
    k = r.get('kind') if type(r) is dict else r
    return k if type(k) is str and k in KINDS else 'unknown'


def dsh(rows, cwd, wrapper, expected_first=True):
    h = one([r for r in rows if r.get('type') == 'session'], 'dsh header census')
    require(h is rows[0] and h['cwd'] == cwd and type(h['version']) is int and h['version'] == 4, 'dsh header scope')
    active = current = None
    roots, seen, steps = [], set(), set()
    for offset, r in enumerate(rows[1:]):
        require(type(r.get('seq')) is int and r['seq'] == offset and type(r.get('time')) is int, 'dsh sequence')
        et = r.get('type')
        if et not in ('turn/start','turn/end','step/start','step/end','assistant/message'):
            continue
        d, t = r['data'], r['data']['turn']
        require(type(t) is int and t >= 1, 'turn type')
        now = r['time']
        if et == 'turn/start':
            require(active is None and current is None and t not in seen and (not roots or roots[-1]['raw_end'] <= now), 'dsh root start scope')
            seen.add(t); active = dict(turn=t, start=now, steps=[])
        elif et == 'turn/end':
            require(active is not None and active['turn'] == t and current is None and active['start'] < now and (not active['steps'] or active['steps'][-1]['end'] <= now), 'dsh root end scope')
            active['reason'] = kind(d.get('reason')); active['raw_end'] = now
            roots.append(active); active = None
        else:
            s = d['step']; require(type(s) is int and s >= 0 and active is not None and active['turn'] == t, 'dsh step key')
            key = t, s
            if et == 'step/start':
                require(key not in steps and current is None and active['start'] <= now and (not active['steps'] or active['steps'][-1]['end'] <= now), 'dsh step open')
                steps.add(key); current = dict(key=key, start=now)
            elif et == 'assistant/message':
                require(current is not None and current['key'] == key and 'text_count' not in current, 'dsh assistant step')
                v = d['message']['content']; require(d['message']['role'] == 'assistant', 'dsh assistant role')
                current['text_count'] = sum(present(x.get('text')) and x.get('type') == 'text' for x in v) if type(v) is list and all(type(x) is dict for x in v) else None
                current['interrupted'] = d.get('interrupted') if type(d.get('interrupted')) is bool else False if 'interrupted' not in d else None
            else:
                require(current is not None and current['key'] == key and current['start'] < now, 'dsh step close')
                current['end'] = now; active['steps'].append(current); current = None
    rr = []
    for v in roots:
        last = v['steps'][-1] if v['steps'] else {}; text = last.get('text_count'); interrupted = last.get('interrupted')
        rr.append(dict(reason=v['reason'], steps=len(v['steps']), text_steps=sum(s.get('text_count') is not None and s['text_count'] > 0 for s in v['steps']), unknown_text_steps=sum(s.get('text_count') is None for s in v['steps']), last_text_blocks=text, last_interrupted=interrupted, closed_final=(False if v['reason'] != 'unknown' and v['reason'] != 'completed' else (text > 0 and not interrupted) if v['reason'] == 'completed' and text is not None and interrupted is not None else None), window=[second_label(v['start'], wrapper), second_label(v['raw_end'], wrapper)], positive_span=True))
    return (dict(roots=rr, open_root=active is not None, open_step=current is not None, first_closed_final=rr[0]['closed_final'] if rr and expected_first else None, last_closed_final=rr[-1]['closed_final'] if rr and active is None else None), h, [(r['turn'], r['reason']) for r in roots])


def stream(raw, head, last, workspace):
    rs = lines(raw); h = rs[0]; require(h.get('type') == 'session' and sum(x.get('type') == 'session' for x in rs) == 1, 'stdout session header')
    finals = [r for r in rs if r.get('type') == 'final']
    keyed = [r for r in finals if type(r.get('turn')) is int and kind(r.get('reason')) != 'unknown']
    ends = [(r['turn'], kind(r.get('reason'))) for r in rs if r.get('type') == 'status' and r.get('phase') == 'turn_end' and type(r.get('turn')) is int]
    def eq(a, b):
        return 'same' if present(a) and present(b) and a == b else 'different' if present(a) and present(b) else 'unknown'
    bound = eq(h.get('sessionId'), head.get('id')); cwd = eq(h.get('cwd'), workspace)
    return dict(id_relation=bound, cwd_relation=cwd, keyed_final_records=len(keyed), turn_end_records=len(ends), unkeyed_final_records=len(finals)-len(keyed), unkeyed_nonempty_finals=sum(present(r.get('text')) for r in finals if r not in keyed), turn_end_reasons=[k for _,k in ends], same_domain_turn_end_list=(ends == last) if bound == cwd == 'same' and all(k != 'unknown' for _,k in ends + last) else None)


def controls(c, d, wrap_c, wrap_d, cwd_c, cwd_d):
    def final(r):
        return r.get('type') == 'response_item' and r['payload'].get('type') == 'message' and r['payload'].get('role') == 'assistant' and r['payload'].get('phase') == 'final_answer'
    only = one([r for r in c if final(r)], 'control codex final')
    no_final = codex([r for r in c if not final(r)], cwd_c, wrap_c)
    no_end = codex([r for r in c if not (r.get('type') == 'event_msg' and r['payload'].get('type') == 'task_complete')], cwd_c, wrap_c)
    commentary = copy.deepcopy(c); commentary[c.index(only)]['payload']['phase'] = 'commentary'; commentary = codex(commentary, cwd_c, wrap_c)
    dr, _, rkeys = dsh(d, cwd_d, wrap_d); require(len(rkeys) == 2, 'control multi-root')
    cut = one([i for i,r in enumerate(d) if r.get('type') == 'turn/end' and r['data']['turn'] == rkeys[0][0]], 'fixed first root end')
    # Retain the explicit second turn key, but derive a fresh physical row index.
    def replace_seq(rs):
        return [rs[0]] + [dict(r,seq=i) for i,r in enumerate(rs[1:])]
    suffix = dsh(replace_seq([d[0],*d[cut+1:]]), cwd_d, wrap_d, expected_first=False)[0]
    q = copy.deepcopy(d); k = max((i for i,r in enumerate(q) if r.get('type') == 'assistant/message'), default=-1); require(k > cut, 'control final message')
    for part in q[k]['data']['message']['content']:
        if part.get('type') == 'text': part['type'] = 'reasoning'
    native_no_text = dsh(q,cwd_d,wrap_d)[0]
    qi = copy.deepcopy(d); qi[k]['data']['interrupted'] = True; interrupted = dsh(qi,cwd_d,wrap_d)[0]
    return dict(codex_closed_no_final=no_final['closed'] and no_final['final_nonempty'] is False and no_final['last_decoded_relation'] == 'unknown', codex_final_without_close=not no_end['closed'] and no_end['final_nonempty'] and no_end['last_decoded_relation'] == 'unknown', codex_same_content_commentary_not_final=commentary['closed'] and commentary['final_items'] == 0, dsh_suffix_never_recovers_first=suffix['first_closed_final'] is None and suffix['last_closed_final'] is True, dsh_flatten_would_substitute=dr['first_closed_final'] is False and dr['last_closed_final'] is True, dsh_reasoning_does_not_fill=native_no_text['roots'][-1]['last_text_blocks'] == 0 and native_no_text['last_closed_final'] is False and native_no_text['roots'][-1]['reason'] == 'completed', dsh_interrupted_not_final=interrupted['roots'][-1]['last_text_blocks'] > 0 and interrupted['last_closed_final'] is False)


def run(root, manifest):
    src = fixed(root, manifest)
    reg = decode(src[BASE + '/formal-a1-events.json'])['events']; roster = {(r['case_id'], r['product']): r for r in reg if r['category'] == 'product_run'}
    require(len(reg) == len(roster) == 10, 'formal roster cardinality')
    result, saved = [], {}
    for case_i, case in enumerate(CASES, 1):
        for product, rep in (('codex',1),('dsh',1),('dsh',2),('dsh',3)) if case_i == 2 else (('codex',1),('dsh',1)):
            base = BASE + f'/runs/{product}__{case}' if rep == 1 else REP + f'/dsh__{case}__r{rep}'
            meta = decode(src[base+'/meta.json']); old = decode(src[base+'/score-receipt.json'])
            workspace, wrapper, score = receipt(meta, old, case, product, rep, roster[(case, product)] if rep == 1 else None)
            c = None
            row = dict(case=f'Q{case_i}', product=product, repeat=rep, wrapper_and_score=score)
            if product == 'codex':
                ps = [p for p in src if p.startswith(base+'/agent-session/') and p.endswith('.jsonl')]
                rollouts = [lines(src[p]) for p in ps]
                c = one([r for r in rollouts if r[0].get('type') == 'session_meta' and r[0]['payload'].get('cwd') == workspace], 'unique exact rollout workspace')
                row.update(terminal=codex(c, workspace, wrapper), rejected_directory_neighbors=len(rollouts)-1)
                if case_i == 2: saved['codex'] = c, wrapper, workspace
            else:
                d = durable(src,base); term, head, keys = dsh(d, workspace, wrapper)
                row.update(terminal=term)
                if rep > 1:
                    row['stdout'] = {n:stream(src[base + '/'+f],head,keys,workspace) for n,f in (('raw','agent.jsonl'),('reconstructed','agent.jsonl.full'))}
                if rep == 3: saved['dsh'] = d, wrapper, workspace
            result.append(row)
    c, wc, cc = saved['codex']; d, wd, cd = saved['dsh']; tests = controls(c,d,wc,wd,cc,cd)
    require(all(tests.values()) and len(result) == 12, 'frozen controls')
    return dict(source_paths=54, source_objects=52, slots=result, controls=tests, physical_claims=dict(attributed_writer=False, own_running_process=False, product_last_display=False, historical_checker_loaded_file=False))


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--root', type=Path, required=True)
    ap.add_argument('--pins', type=Path, default=Path(__file__).with_name('pins.json'))
    ns = ap.parse_args()
    print(json.dumps(run(ns.root,ns.pins), sort_keys=True, ensure_ascii=False, indent=2))
