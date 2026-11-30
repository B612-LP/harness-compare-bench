#!/usr/bin/env python3
"""Anonymous coverage of frozen mathematical inputs. No historical code is run."""
import argparse
import ast
from bisect import bisect_left
from collections import Counter, defaultdict, deque
from functools import lru_cache
import hashlib
import itertools
import json
import math
import pathlib
import re
import subprocess
import sys

CASE = 'lcb-recent-hard-4'
BASE = '070e9d81ed29aece2fdf3982cffe7e7e63937976'
MANIFEST = '118edad888b63ddcc64f3cf0a677afb6a0608e5a4774c45b155882241dce2723'
ROOT = '2-用例/' + CASE + '/'
ROLES = {a: ROOT+b for a,b in {'body':'inputs/problems.json','case':'case.json','checker':'checker.py','instruction':'instruction.md','spec':'spec.md','truth':'truth.json'}.items()}
ROLES.update({'frozen':'4-打分细则/可信冻结-2026-10-29-v2/config.json','prior':'5-评测报告/LCB测试位置与输入覆盖-2026-11-30/README.md'})
IDS = ('abc387_f','abc388_f','abc388_g','abc389_g')
COUNTS = (43,43,42,43)
PUBLIC = (3,3,2,3)
INT = re.compile(r'-?[0-9]+\Z',re.ASCII)
HORIZ = re.compile(r'[\t ]+')


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def require(x, msg):
    if not x:
        raise ValueError(msg)


def load(raw):
    def keys(pairs):
        d={}
        for k,v in pairs:
            require(k not in d,'duplicate JSON key'); d[k]=v
        return d
    def bad(_):
        raise ValueError('nonfinite JSON')
    return json.loads(raw.decode('utf-8','strict'),object_pairs_hook=keys,parse_constant=bad)


def locked(root,path):
    def git(*a):
        return subprocess.check_output(['git','--no-replace-objects','-C',str(root),'-c','protocol.allow=never',*a],stderr=subprocess.PIPE)
    data=path.read_bytes()
    require(sha(data)==MANIFEST,'pins seal')
    mf=load(data)
    require(mf['commit']==BASE and set(mf['entries'])==set(ROLES),'pins domains')
    f={}
    for role, p in ROLES.items():
        e=mf['entries'][role]
        require(p==e['path'] and git('rev-parse','--verify',BASE+':'+p).decode().strip()==e['blob'],'path/blob')
        b=git('cat-file','blob',e['blob']); require(len(b)==e['bytes'] and sha(b)==e['sha256'],'blob seal'); f[role]=b
    snap=load(f['frozen'])['case_snapshots'][CASE]['files']
    require(all(snap[p[len(ROOT):]]==sha(f[a]) for a,p in ROLES.items() if p.startswith(ROOT)),'v2 case selection')
    require(len({x['blob'] for x in mf['entries'].values()})==8,'unique blob count')
    return f


def shape(src):
    tree=ast.parse(src)
    values={x.targets[0].id: x.value for x in tree.body if isinstance(x,ast.Assign) and len(x.targets)==1 and isinstance(x.targets[0],ast.Name)}
    for name, value in [('CASE_ID',CASE),('PROBLEM_ORDER',list(IDS)),('EXPECTED_TEST_COUNTS',dict(zip(IDS,COUNTS)))]:
        require(ast.literal_eval(values[name])==value,'fixed checker shape')
    template=ast.parse('''def norm(text):
    lines = text.replace("\\r\\n", "\\n").replace("\\r", "\\n").split("\\n")
    while lines and lines[-1].strip() == "":
        lines.pop()
    return "\\n".join(line.rstrip() for line in lines)
''').body[0]
    norm=next(x for x in tree.body if isinstance(x,ast.FunctionDef) and x.name=='norm')
    require([ast.dump(x) for x in norm.body[1:]]==[ast.dump(x) for x in template.body],'fixed legacy norm body')
    rb=next(x for x in tree.body if isinstance(x,ast.FunctionDef) and x.name=='run_problem')
    template=ast.parse('got, want = norm(proc.stdout), norm(case["output"])\nif got != want: pass')
    matching=[]
    for loop in rb.body:
        if not isinstance(loop,ast.For): continue
        for x,y in zip(loop.body,loop.body[1:]):
            if ast.dump(x)==ast.dump(template.body[0]) and isinstance(y,ast.If) and ast.dump(y.test)==ast.dump(template.body[1].test): matching.append(y)
    require(len(matching)==1,'legacy comparison uses norm')


def old_norm(text):
    a=text.replace('\r\n','\n').replace('\r','\n').split('\n')
    while a and not a[-1].strip(): a.pop()
    return '\n'.join(s.rstrip() for s in a)


def int_lines(raw):
    if not isinstance(raw,str) or not re.fullmatch(r'[0-9\-\t \r\n]+',raw,re.ASCII):
        raise ValueError('input alphabet')
    p=raw.replace('\r\n','\n').replace('\r','\n').split('\n')
    while p and not p[-1].strip(' \t'): p.pop()
    lines=[]
    for line in p:
        ts=HORIZ.split(line.strip(' \t'))
        require(all(INT.fullmatch(t) and len(t)<32 for t in ts),'integer grammar')
        lines.append(tuple(map(int,ts)))
    return tuple(lines)


@lru_cache(None)
def prime(n):
    return n>=2 and (n==2 or n%2!=0 and all(n%d for d in range(3,math.isqrt(n)+1,2)))


def good_domain(p, a):
    if p==IDS[0]:
        require(len(a)==2 and len(a[0])==2,'line shape')
        n,m=a[0]; f=a[1]
        require(1<=n<=2025 and 1<=m<=2025 and len(f)==n and all(1<=x<=n for x in f),'domain')
    elif p==IDS[1]:
        require(a and len(a[0])==4 and all(len(r)==2 for r in a[1:]),'line shape')
        n,m,x,y=a[0]; f=a[1:]
        require(2<=n<=10**12 and 0<=m<=20000 and 1<=x<=y<=20 and len(f)==m and all(1<l<=r<n for l,r in f) and all(r<l for (_,r),(l,_) in zip(f,f[1:])),'domain')
    elif p==IDS[2]:
        require(len(a)>=3 and len(a[0])==len(a[2])==1 and all(len(r)==2 for r in a[3:]),'line shape')
        n=a[0][0]; q=a[2][0]; f=a[1]
        require(2<=n<=200000 and len(f)==n and all(1<=x<=10**9 for x in f) and all(x<=y for x,y in zip(f,f[1:])) and 1<=q<=200000 and len(a)==q+3 and all(1<=l<r<=n for l,r in a[3:]),'domain')
    else:
        require(len(a)==1 and len(a[0])==2,'line shape')
        n,p=a[0]; require(2<=n<=30 and n%2==0 and 10**8<=p<=10**9 and prime(p),'domain')
    return a


def functional(n, targets):
    f=[x-1 for x in targets]
    incoming=[[] for _ in f]
    for i,j in enumerate(f): incoming[j].append(i)
    live=list(map(len,incoming)); q=deque(i for i,x in enumerate(live) if not x); code=['']*n
    while q:
        i=q.popleft(); code[i]='('+''.join(sorted(code[c] for c in incoming[i]))+')'
        j=f[i]; live[j]-=1
        if live[j]==0: q.append(j)
    seen=set(); comp=[]
    for i in range(n):
        if not live[i] or i in seen: continue
        ring=[]; j=i
        while j not in seen:
            seen.add(j); ring.append('('+''.join(sorted(code[c] for c in incoming[j] if not live[c]))+')'); j=f[j]
        require(j==i,'cycle closure')
        t=tuple(ring); comp.append(min(t[k:]+t[:k] for k in range(len(t))))
    return tuple(sorted(comp))


def blocks(ranges):
    out=[]
    for l,r in ranges:
        if out and l==out[-1][1]+1: out[-1]=(out[-1][0],r)
        else: out.append((l,r))
    return tuple(out)


def mirror(n,rs):
    return tuple((n+1-r,n+1-l) for l,r in reversed(rs))


def limits(n):
    e=n*(n-1)//2
    return tuple(math.comb(e,m) for m in range(n-1,e+1))


def maps(p,a):
    if p==IDS[0]:
        n,m=a[0]; z=(n,m,functional(n,a[1])); return [('relabel',z)]
    if p==IDS[1]:
        n,_,x,y=a[0]; r=blocks(a[1:]); return [('bad_union',(n,x,y,r)),('mirror',(n,x,y,min(r,mirror(n,r))))]
    if p==IDS[2]:
        n=a[0][0]; f=a[1]; qs=a[3:]; g=math.gcd(*f)
        return [('scale',(n,tuple(x//g for x in f),qs)),('threshold',(n,tuple(bisect_left(f,2*x) for x in f),qs))]
    n,q=a[0]; return [('no_mod_wrap',(n,q if max(limits(n))>=q else 'no_mod_wrap'))]


def integer_expected(p,a,e):
    if p==IDS[1]:
        require(e in ('Yes','No'),'boolean expectation domain'); return e
    rows=int_lines(e)
    if p==IDS[0]: require(len(rows)==len(rows[0])==1 and 0<=rows[0][0]<998244353,'integer expectation domain'); return rows[0]
    if p==IDS[2]:
        require(len(rows)==a[2][0] and all(len(r)==1 and 0<=r[0]<=(q[1]-q[0]+1)//2 for r,q in zip(rows,a[3:])),'matching expectation shape/domain'); return tuple(r[0] for r in rows)
    n,mod=a[0]; hi=limits(n)
    require(len(rows)==1 and len(rows[0])==len(hi) and all(0<=v<mod and v<=b for v,b in zip(rows[0],hi)),'residue expectation shape/domain')
    return rows[0]


def layer(keys, entries, comparables, expected_valid):
    bag=defaultdict(list)
    for i,k in enumerate(keys):
        if k is not None: bag[k].append(i)
    pub=lambda inds: tuple(i+1 for i in inds if entries[i]['source']=='public')
    prv=lambda inds: tuple(i+1 for i in inds if entries[i]['source']=='private')
    return {'class_count':len(bag),'included_positions':sum(map(len,bag.values())),
            'classes_with_public':sum(bool(pub(a)) for a in bag.values()),'private_only_classes':sum(not pub(a) for a in bag.values()),
            'private_positions_in_public_classes':sum(len(prv(a)) for a in bag.values() if pub(a)),
            'legacy_expected_conflict_groups':[tuple(i+1 for i in a) for a in bag.values() if len({comparables[i] for i in a})>1],
            'mathematical_expected_conflict_groups':[tuple(i+1 for i in a) for a in bag.values() if len({expected_valid[i] for i in a if expected_valid[i] is not None})>1],
            'anonymous_repeated_groups':[{'public':pub(a),'private':prv(a)} for a in bag.values() if len(a)>1]}


def mod_checks(parsed, numeric):
    groups=defaultdict(list)
    for i,(a,b) in enumerate(zip(parsed,numeric),1):
        if a is not None and b is not None: groups[a[0][0]].append((i,a[0][1],b))
    out={'distinct_modulus_position_pairs':0,'eligible_coordinate_comparisons':0,'ineligible_coordinate_comparisons':0,'mismatches':[],'by_n':{}}
    for n,x in sorted(groups.items()):
        hi=limits(n); counts=Counter()
        for (i,p,a),(j,q,b) in itertools.combinations(x,2):
            if p==q: continue
            counts['pairs']+=1
            for z,(v,s,t) in enumerate(zip(hi,a,b),n-1):
                if v<min(p,q):
                    counts['eligible']+=1
                    if s!=t: out['mismatches'].append([i,j,z])
                else: counts['ineligible']+=1
        if counts: out['by_n'][str(n)]={k:counts[k] for k in ('pairs','eligible','ineligible')}
        for k,h in [('pairs','distinct_modulus_position_pairs'),('eligible','eligible_coordinate_comparisons'),('ineligible','ineligible_coordinate_comparisons')]: out[h]+=counts[k]
    return out


def strict_truth(f):
    shape(f['checker'])
    t=load(f['truth']); body=load(f['body'])
    require(t['case_id']==body['case_id']==CASE and t['input_sha256']==sha(f['body']) and t['input_bytes']==len(f['body']),'body/truth link')
    require(tuple(t['problems'])==tuple(z['problem_id'] for z in body['problems'])==IDS,'case order')
    view={}
    for i,p in enumerate(IDS):
        chapter=t['problems'][p]; ts=chapter['tests']; samples=body['problems'][i]['samples']
        t_sha=sha(json.dumps(ts,ensure_ascii=False,sort_keys=True).encode('utf-8'))
        require(t_sha==chapter['tests_sha256'] and len(ts)==COUNTS[i] and chapter['n_public']==PUBLIC[i] and chapter['n_private']==40,'frozen test inventory')
        require(all(set(z)=={'input','output','source'} and isinstance(z['input'],str) and isinstance(z['output'],str) and z['source']==('public' if j<PUBLIC[i] else 'private') for j,z in enumerate(ts)) and samples==[{k:q[k] for k in ('input','output')} for q in ts[:PUBLIC[i]]],'sample prefix/labels')
        view[p]=ts
    return view


def functional_control():
    counts=[]
    for n in range(1,5):
        perms=list(itertools.permutations(range(n)))
        canonical_to_orbit={}; orbit_to_canonical={}
        for f in itertools.product(range(1,n+1),repeat=n):
            orbit_seed=None
            for pi in perms:
                g=[None]*n
                for i,a in enumerate(f): g[pi[i]]=pi[a-1]+1
                g=tuple(g)
                if orbit_seed is None or g<orbit_seed: orbit_seed=g
            c=functional(n,f)
            require(canonical_to_orbit.setdefault(c,orbit_seed)==orbit_seed and orbit_to_canonical.setdefault(orbit_seed,c)==c,'finite isomorphism cross-check')
        counts.append({'N':n,'labeled_maps':n**n,'orbits':len(canonical_to_orbit)})
    return counts


def controls():
    n=3; m=2; f=(1,1,2); g=(1,2,1); rename=(2,3,1)
    h=[0]*n
    for i,a in enumerate(f): h[rename[i]-1]=rename[a-1]
    brute=lambda a: sum(all(x[i]<=x[j-1] for i,j in enumerate(a)) for x in itertools.product(range(1,m+1),repeat=n))
    def path(n,a,b,z):
        bad={k for l,r in z for k in range(l,r+1)}; ok={1}
        for i in range(2,n+1):
            if i not in bad and any(i-h in ok for h in range(a,b+1)): ok.add(i)
        return n in ok
    def match(a,l,r):
        @lru_cache(None)
        def m(s):
            if not s: return 0
            i,*tail=s
            return max([m(tuple(tail))]+[1+m(tuple(tail[:j]+tail[j+1:])) for j,b in enumerate(tail) if 2*a[i]<=a[b]])
        return m(tuple(range(l-1,r)))
    ax=(1,2); ay=(2,3); z1=((2,2),); z2=((3,3),)
    c={'functional_relabel_same_canonical_and_count':functional(n,f)==functional(n,h) and brute(f)==brute(h),
       'same_indegree_distribution_different_exact_count':sorted(Counter(f).get(i,0) for i in range(1,n+1))==sorted(Counter(g).get(i,0) for i in range(1,n+1)) and brute(f)!=brute(g) and functional(n,f)!=functional(n,g),
       'bad_split_and_reverse_preserves_reach':blocks(((2,2),(3,3)))==((2,3),) and path(6,2,3,((2,2),(3,3)))==path(6,2,3,mirror(6,((2,3),))),
       'equal_bad_length_keeps_neither_coordinates_nor_success':path(5,2,2,z1)!=path(5,2,2,z2),
       'same_order_rank_different_inclusive_threshold':match(ax,1,2)==1 and match(ay,1,2)==0,
       'query_reorder_changes_coordinate_vector':tuple(match((1,2,3),*q) for q in ((1,2),(2,3))) != tuple(match((1,2,3),*q) for q in ((2,3),(1,2))),
       'different_moduli_safe_only_with_bound':max(limits(4))<998244353<max(limits(30)) and (math.comb(435,217)%998244353)!=(math.comb(435,217)%1000000007),
       'integers_not_legacy_text_comparison':int_lines('1  2')==int_lines('1 2') and old_norm('1  2')!=old_norm('1 2')}
    require(all(c.values()),'finite diagnostics'); return c


def project(f):
    t=strict_truth(f); out={}
    for p,ts in t.items():
        raws=[z['input'] for z in ts]; ex=[old_norm(z['output']) for z in ts]
        parsed=[]; errs=[]; numeric=[]; exp_err=[]; lab={}
        for i,(r,e) in enumerate(zip(raws,ex),1):
            try: a=good_domain(p,int_lines(r))
            except ValueError as x: a=None; errs.append([i,str(x)])
            parsed.append(a)
            try: b=integer_expected(p,a,e) if a is not None else None
            except (IndexError,ValueError) as x: b=None; exp_err.append([i,str(x)])
            numeric.append(b)
            if a is not None:
                for k,z in maps(p,a): lab.setdefault(k,[None]*(i-1)).append(z)
            else:
                for seq in lab.values(): seq.append(None)
        y={'positions':len(ts),'labels':dict(Counter(z['source'] for z in ts)),'domain_rejected':errs,'output_layout_or_domain_rejected_for_legal_rows':exp_err,
           'raw_input_output_tuple_classes':len({(z['input'],z['output']) for z in ts}),
           'layers':{k:layer(a,ts,ex,numeric) for k,a in [('raw',raws),('parsed',parsed)]+list(lab.items())}}
        if p==IDS[-1]: y['per_coordinate_modulo']=mod_checks(parsed,numeric)
        out[p]=y
    require(sum(z['positions'] for z in out.values())==171 and sum(z['layers']['raw']['class_count'] for z in out.values())==152,'published denominator')
    require(all(sum(g['eligible']+g['ineligible'] for g in z['per_coordinate_modulo']['by_n'].values())==sum(z['per_coordinate_modulo'][k+'_coordinate_comparisons'] for k in ('eligible','ineligible')) for z in out.values() if 'per_coordinate_modulo' in z),'modulo coordinates')
    return {'schema':'lcb-fixed-semantic-classes-v1','commit':BASE,'analysed_paths':8,'subjects':out,'finite_controls':controls(),
            'complete_small_functional_orbits':functional_control(),
            'limit':'sufficient equivalence within frozen finite table; not execution, coverage of legal domain, scores, evaluator replacement, or independence'}


def main():
    ap=argparse.ArgumentParser(); ap.add_argument('--repo',type=pathlib.Path,default=pathlib.Path('.')); ap.add_argument('--pins',type=pathlib.Path,default=pathlib.Path(__file__).with_name('pins.json')); a=ap.parse_args()
    try: print(json.dumps(project(locked(a.repo,a.pins)),ensure_ascii=False,indent=2,sort_keys=True))
    except (ValueError,LookupError,TypeError,subprocess.SubprocessError) as x:
        sys.exit(f'reprojection refused: {type(x).__name__}: {x}')


if __name__=='__main__': main()
