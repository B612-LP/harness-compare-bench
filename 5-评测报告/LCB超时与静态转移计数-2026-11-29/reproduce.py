#!/usr/bin/env python3
"""Count selected source-level graph-DP loop positions without loading executable candidate code."""
import argparse
import ast
from collections import defaultdict, deque
from functools import lru_cache
from hashlib import sha256
from itertools import combinations, product
import json
from math import comb, factorial, isqrt, prod
from pathlib import Path
import subprocess

HERE = Path(__file__).resolve().parent
PINS = '07996ef7f4287fda40a54d7c956fb23430ce59d8cb59b242f6cb567ee00abf76'
PID = 'abc389_g'
CASE = 'lcb-recent-hard-4'
START = (1, 0, 1, 0)  # even and odd totals including the root, last size, last parity


def need(test, why):
    if not test:
        raise ValueError(why)


def digest(data):
    return sha256(data).hexdigest()


def get_inputs(repo):
    raw = (HERE/'pins.json').read_bytes()
    need(digest(raw) == PINS,'foreign source manifest')
    manifest = json.loads(raw)
    specs = manifest['sources']
    need(len(specs)==12, 'scope mismatch')

    def git(*args):
        return subprocess.check_output(['git','-C',str(repo),*args],timeout=8)

    data = {}
    for k,s in specs.items():
        tup = git('ls-tree','--full-tree','-z',manifest['commit'],'--',s['path'])
        want=(f"100644 blob {s['oid']}\t{s['path']}\0").encode()
        need(tup == want,'git entry mismatch '+k)
        n = int(git('cat-file','-s',s['oid']))
        need(n==s['bytes'] and 0<n<=400_000,'size mismatch '+k)
        b = git('cat-file','blob',s['oid'])
        need(len(b)==n and digest(b)==s['sha256'],'digest mismatch '+k)
        data[k]=b
    return data,specs,manifest['commit']


def source_nodes(b):
    """AST only; never import, compile for execution, or dispatch to a candidate."""
    return ast.parse(b).body


def fn(nodes, name):
    fs=[x for x in nodes if isinstance(x,ast.FunctionDef) and x.name==name]
    need(len(fs)==1,'ambiguous static function '+name)
    return fs[0]


def ast_nodes(x):
    return {ast.unparse(t) for t in ast.walk(x) if isinstance(t,(ast.expr,ast.AugAssign))}


def bind_logic(data):
    b=fn(source_nodes(data['B_judge_copy']),'solve')
    bc=fn(b.body,'conv_scale')
    c=fn(source_nodes(data['A_Codex']),'main')
    d=fn(source_nodes(data['A_DSH']),'main')
    ch=source_nodes(data['checker'])
    constants={}
    for stmt in ch:
        if isinstance(stmt,ast.Assign) and len(stmt.targets)==1 and isinstance(stmt.targets[0],ast.Name):
            name=stmt.targets[0].id
            if name in {'TEST_TIMEOUT_S','PROBLEM_BUDGET_S','EXPECTED_TEST_COUNTS'}:
                constants[name]=ast.literal_eval(stmt.value)
    need(constants['TEST_TIMEOUT_S']==10 and constants['PROBLEM_BUDGET_S']==240 and constants['EXPECTED_TEST_COUNTS'][PID]==43,'judge constants')
    judge=fn(ch,'run_problem')
    need('enumerate(tests)' in ast_nodes(judge) and any(isinstance(x,ast.keyword) and x.arg=='timeout' and ast.unparse(x.value)=='TEST_TIMEOUT_S' for x in ast.walk(judge)),'judge order/time gate')
    need({'t[i] += v','enumerate(np)','nxt[key]','C[rem][b]','T[a][b]'} <= ast_nodes(b),'B merge/transfer shape')
    need({'lp + lq - 1','enumerate(q)','enumerate(p)','r[i + j] += v * w'} <= ast_nodes(bc),'B loop shape')
    need({'range(limit + 1)','max_edges - delta','previous_size * (size - zero_degree)','range(size + 1)'} <= ast_nodes(c),'A depth scan shape')
    need({'range(lp)','len(poly)','lp + terms[0][0]','dest.extend([0] * (newlen - len(dest)))','terms'} <= ast_nodes(d),'A vertex bucket scan shape')
    return constants


def once(items, pred, label):
    matched=[x for x in items if pred(x)]
    need(len(matched)==1,'ambiguous '+label)
    return matched[0]


def prime(p):
    return p>1 and p%2 and all(p%d for d in range(3,isqrt(p)+1,2))


def receipts_and_tests(data,specs):
    tr=json.loads(data['ordered_truth'])
    stmt=json.loads(data['stmt'])
    txt=once(stmt['problems'],lambda x:x['problem_id']==PID,'problem statement')
    need((tr['input_sha256'],tr['input_bytes'],tr['timeout_s_per_test']) == (digest(data['stmt']),len(data['stmt']),10),'truth/statement binding')
    question=tr['problems'][PID]
    tests=question['tests']
    need(len(tests)==43 and digest(json.dumps(tests,ensure_ascii=False,sort_keys=True).encode())==question['tests_sha256'],'ordered truth changed')
    need([(x['input'],x['output']) for x in tests[:3]]==[(x['input'],x['output']) for x in txt['samples']],'public sample order')
    need([x['source'] for x in tests]==['public']*3+['private']*40,'old coverage tags changed')
    need(data['B_workspace']==data['B_judge_copy'],'B copy differs')
    need(len({specs[k]['oid'] for k in ('B_workspace','A_Codex','A_DSH')})==3,'candidate set different')
    summaries={}
    for k in ('B_old_receipt','A_Codex_receipt','A_DSH_receipt'):
        obj=json.loads(data[k])
        row=once(obj['checks'],lambda x:x['id']==PID,k+' receipt')
        s=[row['passed_tests'],row['total_tests'],row['first_fail_index'],row['fail_kind'],row['pass'],obj['reward'],obj['weighted']]
        need(s==[43,43,-1,'',True,1,100.0],'different noted scores')
        summaries[k]=s
    doc=json.loads(data['replay_result'])
    row=once(doc['rows'],lambda x:x['run_id']=='r1029-desktop-auto/runs/doubao/'+CASE,'published replay')
    need(row['artifact_source'].endswith('/'+specs['B_workspace']['path'].rsplit('/'+PID+'.py',1)[0]),'replay recorded path')
    need(row['artifact_sha256'][PID+'.py']==specs['B_workspace']['sha256'] and row['replay']['checker_sha256']==specs['checker']['sha256'],'replay self-reported hashes')
    need((row['replay']['weighted'],row['replay']['reward'],row['verdict'],row['duration_ms'])==(100,1,'match',34800),'second replay fields')
    note=data['replay_note'].decode()
    need(all(s in note for s in ('第一遍：重判 75.0','abc389_g #3','14.3s','第二遍（正式结果）：机器空闲，100.0')),'first replay not documented as expected')
    ns=[]
    for t in tests:
        n,p=map(int,t['input'].split())
        need(2<=n<=30 and n%2==0 and 10**8<=p<=10**9 and prime(p),'out of fixed input domain')
        need(len(t['output'].split())==comb(n,2)-n+2,'reference output length')
        ns.append((n,p))
    need(ns[:4]==[(4,998244353),(6,924844033),(10,433416647),(30,100000039)],'challenged prefix differs')
    return ns,tests,{
        'receipt_fields':['passed_tests','total_tests','first_fail_index','fail_kind','pass','reward','weighted'],
        'results':summaries,'B_two_archive_copies_same_bytes':True,
        'first_replay_note_only':[3,'timeout',75,14300],
        'second_replay_self_reported_copy_and_checker_match':True,
        'second_replay':[100,1,34800],
        'historical_runtime_binding_certified':False,
    }


def successors(s,h):
    e,o,a,p=s
    cap=h-(o if p==0 else e)
    for b in range(1,cap+1):
        yield b,(e,o+b,b,1) if p==0 else (e+b,o,b,0)


@lru_cache(maxsize=None)
def binrow(n):
    return tuple(comb(n,k) for k in range(n+1))


@lru_cache(maxsize=None)
def transfer_x(a,b):
    """Use integer inclusion-exclusion, not the candidate's loops to build the transfer."""
    c=b*(b-1)//2
    out=[0]*(a*b+c+1)
    for j,co in enumerate(binrow(b)):
        signed=co if j%2==0 else -co
        for k,coef in enumerate(binrow(c+a*(b-j))):
            out[k]+=signed*coef
    need(out[-1]==1 and all(v>=0 for v in out) and out[:b]==[0]*b and out[b]>0,'invalid polynomial support')
    return tuple(out)


@lru_cache(maxsize=None)
def x_support(a,b,mod):
    return sum(bool(v%mod) for v in transfer_x(a,b))


def width_position(old,new):
    return old if new>old else None


def B_model(N,P):
    h=N//2
    frontier={START:1}
    created=1
    edges=scans=joins=depth=done=0
    example=None
    for _ in range(N):
        if not frontier:
            break
        next_by_key={}
        producer={}
        for s,lp in frontier.items():
            a=s[2]
            if s[0]==s[1]==h:
                done+=1
            for b,key in successors(s,h):
                edges+=1
                scans+=lp*x_support(a,b,P)
                w=lp+a*b+b*(b-1)//2
                if key not in next_by_key:
                    created+=1
                    next_by_key[key]=w
                    producer[key]=s
                else:
                    last=next_by_key[key]
                    joins+=1
                    fail=width_position(last,w)
                    witness={'dest_depth':depth+1,'dest_eoap':key,'first_parent':producer[key],'later_parent':s,'first_width':last,'later_width':w}
                    if fail is not None:
                        witness['first_bad_index']=fail
                        return {'full_schedule':False,'created_states_to_stop':created,'transfers_to_stop':edges,
                                'positions_to_stop':scans,'merges_to_stop':joins,'terminals_to_stop':done,
                                'first_bad_merge':witness,'first_safe_unequal_merge':example}
                    if w!=last and example is None:
                        example=witness
        frontier=next_by_key
        depth+=1
    need(not frontier,'depth bound exceeded')
    return {'full_schedule':True,'created_states_to_stop':created,'transfers_to_stop':edges,
            'positions_to_stop':scans,'merges_to_stop':joins,'terminals_to_stop':done,
            'first_bad_merge':None,'first_safe_unequal_merge':example}


def C_model(N):
    m=N*(N-1)//2
    generated={START}
    created=1
    edges=scans=done=0
    for _ in range(N-1):
        after=set()
        for s in generated:
            a=s[2]
            for b,nxt in successors(s,N//2):
                edges+=1
                w=b*(b-1)//2
                need(w+a*b<=m,'cutoff formula out of domain')
                # sum_j of the actual scanned exponent interval, including zero input values
                scans+=(b+1)*(m-w+1)-a*b*(b+1)//2
                after.add(nxt)
        created+=len(after)
        done+=sum(k[0]==k[1]==N//2 for k in after)
        generated=after
    return {'created_states':created,'transfers':edges,'positions':scans,'terminal_states':done}


def D_model(N,P):
    buckets=[{} for _ in range(N+1)]
    buckets[1][START]=1
    edges=scans=0
    for t in range(1,N):
        for s,lp in buckets[t].items():
            a=s[2]
            for b,nxt in successors(s,N//2):
                edges+=1
                multiplicity=sum(bool(c%P) for c in binrow(b))
                scans+=lp*multiplicity
                new=lp+a*b+b*(b-1)//2
                desired=buckets[t+b]
                desired[nxt]=max(desired.get(nxt,0),new)
    return {'created_states':sum(len(x) for x in buckets),'transfers':edges,'positions':scans,
            'terminal_states':sum(k[0]==k[1]==N//2 for k in buckets[N].keys())}


def independent_bruteforce(n):
    edges=list(combinations(range(n),2))
    h=n//2
    output=[0]*(len(edges)+1)
    for mask in range(1<<len(edges)):
        used_edges=bin(mask).count('1')
        if used_edges<n-1:
            continue
        adjacent=[[] for _ in range(n)]
        for i,(a,b) in enumerate(edges):
            if (mask>>i)&1:
                adjacent[a].append(b)
                adjacent[b].append(a)
        dist=[None]*n
        dist[0]=0
        fifo=deque([0])
        while fifo:
            a=fifo.popleft()
            for b in adjacent[a]:
                if dist[b] is None:
                    dist[b]=dist[a]+1
                    fifo.append(b)
        if None not in dist and sum(d%2 for d in dist)==h:
            output[used_edges]+=1
    return output[n-1:]


def symbolic_reference(n):
    """Enumerate small layer compositions, then independently multiply integer generating functions."""
    h=n//2
    out=defaultdict(int)
    def rec(s,lengths,vs):
        e,o,a,p=s
        if e==o==h:
            labelings=factorial(n-1)//prod(factorial(x) for x in lengths)
            for k,v in enumerate(vs):
                out[k]+=labelings*v
            return
        for b,k in successors(s,h):
            q=transfer_x(a,b)
            to=[0]*(len(vs)+len(q)-1)
            for i,c in enumerate(vs):
                for j,d in enumerate(q):
                    to[i+j]+=c*d
            rec(k,(*lengths,b),to)
    rec(START,(1,),[1])
    return [out[k] for k in range(n-1,comb(n,2)+1)]


def row_of(n,p):
    return {'N':n,'P':p,'B_x_convolution':B_model(n,p),'A_y_fixed_width':C_model(n),'A_y_vertex_buckets':D_model(n,p)}


def run(repo):
    data,specs,commit=get_inputs(repo)
    constants=bind_logic(data)
    pairs,tests,binding=receipts_and_tests(data,specs)
    truth=[]
    small={}
    for n in (2,4,6):
        got=independent_bruteforce(n)
        need(got==symbolic_reference(n),'small oracle disagreement')
        tested=[i for i,(s,_) in enumerate(pairs) if s==n]
        need(all([v%pairs[i][1] for v in got]==list(map(int,tests[i]['output'].split())) for i in tested),'small ordered reference mismatch')
        small[str(n)]={'edge_subsets':1<<comb(n,2),'counts':got,'ordered_truth_indices':tested}
    for i,(n,p) in enumerate(pairs):
        truth.append({'index':i,**row_of(n,p)})
    cross=[]
    for n,p in product((10,30),(100000039,433416647)):
        cross.append(row_of(n,p))
    # Independent arithmetic near case: order can change bounds behavior even when both alternatives use same total widths.
    need(width_position(4,5)==4 and width_position(5,4) is None and width_position(4,4) is None,'non-growth near example')
    return {'schema':'odd-even-graph-source-work-v1','commit':commit,'unique_source_blobs':len(set(s['oid'] for s in specs.values())),
            'source_paths':len(specs),'per_test_s':constants['TEST_TIMEOUT_S'],'pre_test_budget_s':constants['PROBLEM_BUDGET_S'],
            'source_binding':binding,'truth_coverage_rows':len(truth),'ordered_truth_rows':truth,
            'counterfactual_modulus_grid':cross,'small_graph_control':small,
            'near_case':{'widths':[4,5],'first_bad_index_after_short_first':4,'first_bad_index_after_long_first':None}}


if __name__=='__main__':
    args=argparse.ArgumentParser()
    args.add_argument('--repo',type=Path,default=HERE.parents[1])
    print(json.dumps(run(args.parse_args().repo),sort_keys=True,indent=2,ensure_ascii=True))
