#!/usr/bin/env python3
"""Static model and counters for four pinned ABC388 F sources. Executes none of them."""
import argparse
import ast
from collections import Counter
from hashlib import sha256
from pathlib import Path
import json
import os
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
MANIFEST = '84c010d2edd618c23ddfe2516cab171291e208d46bca2cdd71648aa22735f635'
CASE, TASK = 'lcb-recent-hard-4', 'abc388_f'
ARMS = ('Codex', 'DSH', 'inline-default', 'inline-low')
LOGS = {
    'Codex': ('column_seed_step', 'column_square_merge', 'column_apply_merge', 'bad_batch_shift',
              'merged_boundaries', 'early_bad_length', 'early_zero'),
    'DSH': ('fixed_jump_branch', 'fixed_modulo_reject', 'fixed_interval_examined',
            'good_cell_step', 'bad_cell_shift'),
    'inline-default': ('good_cell_step', 'short_active', 'short_cell_step', 'long_active',
                       'long_cell_step', 'long_repeat_hit', 'long_skipped_cells', 'bad_cell_shift', 'bad_batch_zero'),
    'inline-low': ('good_cell_step', 'cache_request', 'cache_hit', 'cache_miss', 'binary_chunk',
                   'bad_cell_shift', 'bad_batch_zero', 'initial_seed'),
}


def need(p, what):
    if not p:
        raise ValueError(what)


def sha(x):
    return sha256(x).hexdigest()


def no_duplicates(pairs):
    ans = {}
    for k, v in pairs:
        need(k not in ans, 'duplicate field')
        ans[k] = v
    return ans


def reject_constant(x):
    raise ValueError(f'non-JSON constant: {x}')


def obj(raw):
    return json.loads(raw.decode('utf-8', 'strict'), object_pairs_hook=no_duplicates, parse_constant=reject_constant)


def fixed(repo, manifest):
    m = manifest.read_bytes()
    need(sha(m) == MANIFEST, 'manifest digest')
    x = obj(m)
    need(x['schema'] == 'abc388f-archived-path-cost-v1' and len(x['items']) == 25 and
         len({i['role'] for i in x['items']}) == len({i['path'] for i in x['items']}) == 25 and
         len({i['blob'] for i in x['items']}) == 23 and re.fullmatch('[0-9a-f]{40}', x['commit']), 'manifest roster')
    env = dict(os.environ, GIT_NO_LAZY_FETCH='1', GIT_ALLOW_PROTOCOL='', GIT_NO_REPLACE_OBJECTS='1', GIT_OPTIONAL_LOCKS='0')
    got, index = {}, {}

    def git(*args):
        return subprocess.run(['git', '--no-replace-objects', '-c', 'protocol.allow=never', *args], cwd=repo,
                              env=env, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE).stdout

    for i in x['items']:
        want = f"100644 blob {i['blob']}\t{i['path']}\0".encode()
        need(git('ls-tree', '-z', '--full-tree', x['commit'], '--', i['path']) == want, 'fixed path/role')
        b = git('cat-file', 'blob', i['blob'])
        need(len(b) == i['nbytes'] and sha(b) == i['sha256'], 'fixed bytes')
        index[i['role']], got[i['role']] = i, b
    return got, index, x['commit']


def only(items, pred, what):
    hits = [v for v in items if pred(v)]
    need(len(hits) == 1, what)
    return hits[0]


def votes(f, ix):
    fs = obj(f['freeze'])
    reg = fs['case_snapshots'][CASE]
    for key, name in (('checker', 'checker.py'), ('truth', 'truth.json'), ('spec', 'spec.md'), ('subject', 'inputs/problems.json')):
        need(reg['files'][name] == sha(f[key]) and (name not in ('checker.py', 'truth.json') or reg[name] == sha(f[key])), 'frozen case object')
    static_check = {ast.unparse(n) for n in ast.walk(ast.parse(f['checker'].decode())) if isinstance(n, (ast.Name, ast.Constant))}
    need({'truth', 'input_integrity'} <= {x.strip("'\"") for x in static_check}, 'static checker roles')
    receipt, binary = [], set()
    formal, bare = (obj(f[k])['events'] for k in ('formal_index', 'bare_index'))
    for a in ARMS:
        def content(role):
            return obj(f[a + ':' + role])

        meta, v = content('meta'), content('vote')
        need(v['case'] == meta['case'] == CASE and v['checker_version'] == '0.1' and v['weighted'] == 100 and v['reward'] == 1, 'vote domain')
        row = only(v['checks'], lambda j: j['id'] == TASK, 'question id')
        guard = only(v['checks'], lambda j: j['id'] == 'input_integrity', 'guard id')
        need(row['pass'] is guard['pass'] is True and guard['guard'] is True and (row['passed_tests'],row['total_tests'],row['first_fail_index'],row['fail_kind']) == (43,43,-1,''), 'old checked numbers')
        if a in ARMS[:2]:
            arm = a.lower()
            old, adj = content('receipt'), content('adjudication')
            ev = only(formal, lambda e: e['product'] == arm and e['case_id'] == CASE, 'formal slot')
            need(meta['product'] == old['product'] == arm and adj['event_id'] == ev['event_id'] and adj['final_adjudication'] == 'valid' and
                ev['identity']['state'] == 'known' and meta['run_id'] == old['run_id'] == adj['run_id'] == ev['identity']['value']['run_id'], 'formal identity')
            need(v == meta['judge'] == old['raw_checker_output'] and old['score'] == ev['score']['value'] and
                old['score']['checker_sha256'] == sha(f['checker']), 'formal grade')
            for kind in ('meta','vote','receipt','adjudication'):
                i = ix[a + ':' + kind]
                only(ev['sources'], lambda s: (s['path'],s['sha256']) == (i['path'],i['sha256']), 'formal source link')
            pos = ev['score']['refs']
            need(len(pos) == 1 and pos[0]['pointer'] == '/score' and ev['sources'][pos[0]['source']]['path'] == ix[a + ':receipt']['path'], 'formal receipt path')
        else:
            ev = only(bare, lambda e: (e['case'],e['arm'],e['rep']) == (CASE,a,'r1'), 'bare slot')
            need(meta['arm'] == a and meta['run_id'] == ev['run_id'] == f'r1105/{a}/{CASE}__r1' and
                ix[a + ':meta']['path'].endswith('/' + ev['meta']) and meta['final_adjudication'] == ev['final_adjudication'] == 'V' and
                (ev['reward'],ev['weighted']) == (v['reward'],v['weighted']), 'bare receipt label')
        binary.add(sha(f[a + ':vote']))
        receipt.append({'slot':a, 'old_passed':row['passed_tests'], 'old_total':row['total_tests'],
                        'source_sha256':sha(f[a + ':solution']), 'independent_actual_test_process_witness':None})
    return receipt, len(binary)


SHAPES = {
    'Codex': ('left <= intervals[-1][1] + 1', 'n.bit_length()', 'one_good_step(1 << i)', 'mapped |= previous[lowest.bit_length() - 1]',
              'mapped |= columns[lowest.bit_length() - 1]', 'length >= b', 'state = state << length & mask', 'n - current'),
    'DSH': ('A == B', '(n - 1) % A != 0', 'L + (1 - L) % A', 'B * B + 5', 'length if length < LIMIT else LIMIT',
            'nb = 1 if mask & allowed else 0', 'mask = (mask << 1 | nb) & full', 'length if length < B else B'),
    'inline-default': ('length <= 1000', 'mask in seen', 'cycle = steps - seen[mask]', 'length %= cycle',
                       'for _ in range(length):', 'seen[mask] = steps', 'length >= B', 'return 0'),
    'inline-low': ('lru_cache(None)', 'return jump(jump(mask, k - 1), k - 1)', 'return trans_good(mask)',
                   'if length & 1:', 'mask = jump(mask, bit)', 'mask = (mask << 1 | 1) & full', 'bad_len >= B'),
}


def static_shapes(f):
    out = {}
    for arm, shapes in SHAPES.items():
        source = f[arm + ':solution'].decode()
        tree = ast.unparse(ast.parse(source))
        need(all(s in tree for s in shapes), 'static branch structure ' + arm)
        out[arm] = {'narrow_ast_witness_count':len(shapes), 'source_length':len(f[arm + ':solution'])}
    return out


def ints(s):
    fields = s.split()
    need(all(re.fullmatch('[+-]?[0-9]+', f) for f in fields), 'test input tokens')
    return list(map(int, fields))


def case(s):
    fields = ints(s)
    need(len(fields) >= 4 and len(fields[4:]) % 2 == 0, 'input shape')
    n,m,a,b = fields[:4]
    need(len(fields) == 4 + 2*m, 'interval count')
    return n,a,b,tuple(zip(fields[4::2],fields[5::2]))


def legal(k):
    n,a,b,spans=k
    return (2 <= n <= 10**12 and 1 <= a <= b <= 20 and len(spans) <= 20000 and
            all(1 < l <= r < n for l,r in spans) and all(r < l for (_,r),(l,_) in zip(spans,spans[1:])))


def timeline(p, merged=False):
    end, _, _, ab = p
    xs=[]
    for l,r in ab:
        if merged and xs and l == xs[-1][1]+1:
            xs[-1]=(xs[-1][0],r)
        else:
            xs.append((l,r))
    prev=1
    for l,r in xs:
        yield l-prev-1, r-l+1
        prev=r
    yield end-prev, 0


def unit(a,b):
    fill=(1<<b)-1
    allowed=fill & ~((1<<(a-1))-1)
    return fill, lambda state: (state*2 + int(bool(state & allowed))) & fill


def codex_model(p, logs):
    n,a,b,spans=p
    fill,step=unit(a,b)
    col=tuple(map(step,(1<<i for i in range(b))))
    logs['column_seed_step']=b
    logs['merged_boundaries']=sum(r+1==l for (_,r),(l,_) in zip(spans,spans[1:]))

    def mix(state, cols, metric):
        logs[metric]+=bin(state).count('1')
        result=0
        for i,mask in enumerate(cols):
            if (state>>i)&1:
                result |= mask
        return result

    powers=[col]
    for _ in range(1,n.bit_length()):
        powers.append(tuple(mix(s,powers[-1],'column_square_merge') for s in powers[-1]))
    x=1
    for g,r in timeline(p, True):
        for i in range(g.bit_length()):
            if (g>>i)&1:
                x=mix(x,powers[i],'column_apply_merge')
        if r:
            if r>=b:
                logs['early_bad_length']+=1
                return False
            x=x*(1<<r)&fill
            logs['bad_batch_shift']+=1
            if not x:
                logs['early_zero']+=1
                return False
    return bool(x&1)


def dsh_model(p, logs):
    n,a,b,spans=p
    if a==b:
        logs['fixed_jump_branch']=1
        if (n-1)%a:
            logs['fixed_modulo_reject']=1
            return False
        for l,r in spans:
            logs['fixed_interval_examined']+=1
            if (l-2)//a < (r-1)//a:  # one or more values 1 mod a between l and r
                return False
        return True
    fill,step=unit(a,b)
    x=1
    for g,r in timeline(p):
        if 0<x<fill:
            for _ in range(min(g,b*b+5)):
                if x==fill:
                    break
                logs['good_cell_step']+=1
                x=step(x)
        if x and r:
            t=min(r,b)
            logs['bad_cell_shift']+=t
            x=(x<<t)&fill
    return bool(x&1)


def default_model(p, logs):
    _,a,b,_=p
    fill,step=unit(a,b)
    x=1
    for g,r in timeline(p):
        if g and x:
            if g<=1000:
                logs['short_active']+=1
                logs['short_cell_step']+=g
                for _ in range(g):
                    x=step(x)
            else:
                logs['long_active']+=1
                arrived={}
                i=0
                while g and x not in arrived:
                    arrived[x]=i
                    x=step(x); i+=1; g-=1
                if g:
                    logs['long_repeat_hit']+=1
                    left=g%(i-arrived[x]); logs['long_skipped_cells']+=g-left
                    for _ in range(left):
                        x=step(x)
                    i+=left
                logs['long_cell_step']+=i
        if r and x:
            if r>=b:
                logs['bad_batch_zero']+=1
                x=0
            else:
                logs['bad_cell_shift']+=r
                x=(x<<r)&fill
    logs['good_cell_step']=logs['short_cell_step']+logs['long_cell_step']
    return bool(x&1)


def low_model(p, logs):
    _,a,b,_=p
    fill,step=unit(a,b)
    cache={}

    def jump(s,k):
        logs['cache_request']+=1
        key=s,k
        if key in cache:
            logs['cache_hit']+=1
            return cache[key]
        logs['cache_miss']+=1
        if k==0:
            logs['good_cell_step']+=1
            y=step(s)
        else:
            y=jump(jump(s,k-1),k-1)
        cache[key]=y
        return y

    x=1
    logs['initial_seed']=1
    for g,r in timeline(p):
        for k in range(g.bit_length()):
            if (g>>k)&1:
                logs['binary_chunk']+=1
                x=jump(x,k)
        if r>=b:
            logs['bad_batch_zero']+=1
            x=0
        elif r:
            logs['bad_cell_shift']+=r
            x=(x<<r)&fill
    need(logs['cache_request']==logs['cache_hit']+logs['cache_miss'] and
         logs['cache_request']==logs['binary_chunk']+2*(logs['cache_miss']-logs['good_cell_step']), 'cache accounting')
    return bool(x&1)


MODELS=dict(zip(ARMS,(codex_model,dsh_model,default_model,low_model)))


def models(p):
    need(legal(p),'model domain')
    ans, count = {}, {}
    for a,fn in MODELS.items():
        c=Counter()
        ans[a]=fn(p,c)
        need(not (set(c)-set(LOGS[a])), 'counter census')
        count[a]={k:c[k] for k in LOGS[a]}
    return ans,count


def scalar(p):
    n,a,b,ranges=p
    need(n<=100,'scalar scope')
    obstacle={i for l,r in ranges for i in range(l,r+1)}
    reachable={1}
    for i in range(2,n+1):
        if i not in obstacle and any(i-d in reachable for d in range(a,b+1)):
            reachable.add(i)
    return n in reachable


def horizon():
    tight=[]
    bounds=[]
    guaranteed_tight=0
    for b in range(2,21):
        for a in range(1,b):
            delta=b-a
            q=(a-1+delta-1)//delta
            bound=q*a+b
            need(bound < b*b+5,'DSH horizon dominated')
            fill,step=unit(a,b)
            for j in range(b):
                # First jump must land at a positive coordinate: d >= max(a, j+1).
                # For k jumps the future landing interval is [max(a,j+1)-j+(k-1)*a, k*b-j].
                # Consecutive intervals coalesce at k >= max(1, ceil((max(a,j+1)-1)/(b-a))).
                first=max(a,j+1)
                k=max(1,(first-1+delta-1)//delta)
                need(first-j+(k-1)*a<=q*a+1 and k*delta>=first-1,'first-jump tail guarantee')
                s,t=1<<j,0
                while s!=fill and t<bound:
                    s=step(s); t+=1
                need(s==fill,'singleton horizon')
                if t==bound:
                    tight.append((a,b,j))
                if j==b-1:
                    need(t==bound and (q==0 or q*b-j<q*a),'latest singleton first fills at bound')
                    guaranteed_tight+=1
                bounds.append((bound,t))
    return {'jump_parameter_pairs':guaranteed_tight,'singleton_runs':len(bounds),'max_bound':max(x for x,_ in bounds),
            'max_actual_first_full':max(y for _,y in bounds),'tight_count':len(tight),'largest_tight':list(tight[-1]),
            'oldest_singleton_tight_parameter_pairs':guaranteed_tight}


def controls():
    tested=0
    for n in range(2,10):
        for word in range(1<<(n-2)):
            cells=[i for i in range(2,n) if (word>>(i-2))&1]
            maximal=[]
            for i in cells:
                if maximal and maximal[-1][1]+1==i:
                    maximal[-1]=(maximal[-1][0],i)
                else:
                    maximal.append((i,i))
            variants={tuple(maximal),tuple((i,i) for i in cells)}
            for v in sorted(variants):
                for a in range(1,5):
                    for b in range(a,5):
                        p=n,a,b,v
                        pred,_=models(p)
                        need(set(pred.values())=={scalar(p)},'small cell-DP model mismatch')
                        tested+=1
    examples={
        'fixed_off_progression':(1001,20,20,((20,20),)),
        'fixed_on_progression':(1001,20,20,((21,21),)),
        'good_exactly_1000':(1001,1,2,()),
        'good_exactly_1001':(1002,1,2,()),
        'huge_slow_saturation':(10**12,19,20,()),
        'adjacent_spans_barrier':(9,2,3,((2,2),(3,4))),
        'single_span_same_barrier':(9,2,3,((2,4),)),
        'adjacent_still_reachable':(9,2,3,((2,2),(3,3))),
    }
    out={}
    for k,p in examples.items():
        pred,counts=models(p)
        values=set(pred.values())
        need(len(values)==1,'synthetic canonical decision')
        if p[0]<=100:
            need(values=={scalar(p)},'small example scalar check')
        out[k]={'answer':'Yes' if True in values else 'No', 'counters':counts}
    need(out['fixed_off_progression']['answer']=='Yes' and out['fixed_on_progression']['answer']=='No', 'one-cell truth change')
    lo,hi=(out[k]['counters']['inline-default'] for k in ('good_exactly_1000','good_exactly_1001'))
    need(lo['short_cell_step']==1000 and hi['long_active']==1 and hi['long_repeat_hit']==1 and
         lo['good_cell_step']>hi['good_cell_step'] and out['good_exactly_1000']['answer']==out['good_exactly_1001']['answer']=='Yes', 'nonmonotone work at threshold')
    need(out['adjacent_spans_barrier']['answer']==out['single_span_same_barrier']['answer']=='No' and out['adjacent_still_reachable']['answer']=='Yes', 'adjacency controls')
    return {'scalar_control_roster':tested,'bound':horizon(),'constructs':out}


def paper(f):
    truth=obj(f['truth']); subject=only(obj(f['subject'])['problems'],lambda k:k['problem_id']==TASK,'subject id')
    data=truth['problems'][TASK]
    rows=data['tests']
    need(truth['case_id']==CASE and truth['input_sha256']==sha(f['subject']) and truth['input_bytes']==len(f['subject']) and
         data['n_public']==subject['n_public']==3 and data['n_private']==subject['n_hidden']==40 and len(rows)==43 and
         all({k:r[k] for k in ('input','output')}==s for r,s in zip(rows,subject['samples'])) and
         [r['source'] for r in rows]==['public']*3+['private']*40,'frozen role and sample prefix')
    tall={a:Counter() for a in ARMS}; mx={a:Counter() for a in ARMS}; positive={a:Counter() for a in ARMS}
    old=Counter(); lim=Counter(); order=Counter(); invalid=[]; mismatches=[]
    for i,r in enumerate(rows,1):
        p=case(r['input']); n,a,b,spans=p
        if not legal(p):
            invalid.append(i)
            continue
        g=[l for l,_ in timeline(p)]
        lim['max_n']=max(lim['max_n'],n); lim['max_intervals']=max(lim['max_intervals'],len(spans))
        lim['max_b']=max(lim['max_b'],b); lim['max_good_span']=max(lim['max_good_span'],max(g))
        lim['max_bad_span_before_merge']=max(lim['max_bad_span_before_merge'],max((v-u+1 for u,v in spans),default=0))
        old['legal']+=1; old['nil_obstacle']+=int(not spans); old['fixed_jump']+=int(a==b)
        old['any_adjacent']+=int(any(v+1==u for (_,v),(u,_) in zip(spans,spans[1:])))
        old['potential_good_span_ge_1001']+=int(max(g)>1000)
        old['potential_good_span_eq_1000']+=int(1000 in g)
        need(r['output'] in ('Yes','No','Yes\n','No\n'),'fixed expected output format')
        expected=r['output'].rstrip('\n')=='Yes'
        old['expected_yes']+=int(expected)
        pred, ct=models(p)
        if set(pred.values())!={expected}:
            mismatches.append({'test_position':i,'candidate_matches':{k:v==expected for k,v in pred.items()}})
        for arm, c in ct.items():
            for k,v in c.items():
                tall[arm][k]+=v; mx[arm][k]=max(mx[arm][k],v); positive[arm][k]+=int(v>0)
        v,w=(ct[arm]['good_cell_step'] for arm in ARMS[2:])
        order['default_larger' if v>w else 'low_larger' if w>v else 'equal']+=1
    need(old['legal']+len(invalid)==len(rows),'full test positions')
    return {'legal_positions':dict(old),'unique_stdin_all_positions':len({r['input'] for r in rows}),
            'outside_stated_domain_positions':invalid,'model_vs_frozen_differences':mismatches,'legal_extrema':dict(lim),
            'old_per_cell_steps_direction':dict(order),'separate_action_sum':tall,'separate_action_max':mx,
            'positions_where_action_seen':positive}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo',type=Path,default=Path.cwd())
    p.add_argument('--pins',type=Path,default=HERE/'pins.json')
    a=p.parse_args()
    try:
        f,ix,rev=fixed(a.repo,a.pins)
        checked, distinct = votes(f,ix)
        d={'scope':'fixed retained files; not a grader replay, controlled product run, or a timing measure',
           'base_commit':rev,'roles':static_shapes(f),'tagged_receipts':checked,'unique_full_old_vote_objects':distinct,
           'frozen_table':paper(f),'offline_model_checks':controls()}
        print(json.dumps(d,ensure_ascii=False,sort_keys=True,indent=2))
    except (ValueError,KeyError,TypeError,IndexError,OSError,subprocess.SubprocessError,SyntaxError) as e:
        print(f'projection refused: {type(e).__name__}: {e}',file=sys.stderr)
        return 2
    return 0


if __name__=='__main__':
    raise SystemExit(main())
