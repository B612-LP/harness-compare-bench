#!/usr/bin/env python3
"""Pure AST/metric probe on synthetic source strings and published pair JSON; never exec source."""
import ast
import json
import re
from pathlib import Path

PAIRS = Path(__file__).resolve().with_name('loop1-pairs-20261210.json')
CASES = {
    'constant_change': ('def f(x):\n    return x + 1\n', 'def f(x):\n    return x + 2\n'),
    'binding_swap': ('def f(x, y):\n    return x - y\n', 'def f(x, y):\n    return y - x\n'),
    'commutative_integers': ('def f(x):\n    return x + 1\n', 'def f(x):\n    return 1 + x\n'),
    'identity_control': ('def f(x):\n    return x + 1\n', 'def f(x):\n    return x + 1\n'),
}

class Normalize(ast.NodeTransformer):
    def visit_Name(self, n): n.id = '_'; return n
    def visit_arg(self, n): n.arg = '_'; return n
    def visit_Attribute(self, n): self.generic_visit(n); n.attr = '_'; return n
    def visit_FunctionDef(self, n): self.generic_visit(n); n.name = '_'; return n
    def visit_AsyncFunctionDef(self, n): self.generic_visit(n); n.name = '_'; return n
    def visit_ClassDef(self, n): self.generic_visit(n); n.name = '_'; return n
    def visit_Constant(self, n): n.value = '_'; return n
    def visit_alias(self, n): n.name = '_'; n.asname = None; return n

def view(source):
    t = ast.parse(source)
    names = set()
    for n in ast.walk(t):
        if isinstance(n, ast.Name): names.add(n.id.lower())
        elif isinstance(n, ast.arg): names.add(n.arg.lower())
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)): names.add(n.name.lower())
        elif isinstance(n, ast.alias): names.add(n.name.split('.')[0].lower())
    d = ast.dump(Normalize().visit(t))
    return names, d, re.findall(r'([A-Za-z]+)\(', d)

def lcs(a,b):
    prev = [0] * (len(b)+1)
    for x in a:
        cur = [0] * (len(b)+1)
        for j,y in enumerate(b,1):
            cur[j] = prev[j-1]+1 if x == y else max(prev[j], cur[j-1])
        prev = cur
    return 2*prev[-1]/(len(a)+len(b)) if a or b else 1.0

def ranks(v):
    o=sorted(range(len(v)),key=v.__getitem__); r=[0.0]*len(v); i=0
    while i < len(v):
        j=i
        while j+1 < len(v) and v[o[j+1]] == v[o[i]]: j+=1
        for k in range(i,j+1): r[o[k]]=(i+j)/2+1
        i=j+1
    return r

def rho(x,y):
    x,y=ranks(x),ranks(y); mx=sum(x)/len(x); my=sum(y)/len(y)
    den=(sum((a-mx)**2 for a in x)*sum((b-my)**2 for b in y))**.5
    return sum((a-mx)*(b-my) for a,b in zip(x,y))/den if den else None

out={}
for name,(a,b) in CASES.items():
    na,da,sa=view(a); nb,db,sb=view(b)
    out[name]={'S1':len(na&nb)/len(na|nb) if na|nb else 1.0,'T1':lcs(sa,sb),'T2_equal':da==db,'nodes_a':len(sa),'nodes_b':len(sb)}
rows=json.loads(PAIRS.read_text(encoding='utf-8'))['pairs']
groups={}
for case in sorted({r['case'] for r in rows}):
    rr=[r for r in rows if r['case']==case]; rest=[r for r in rows if r['case']!=case]
    groups[case]={'n':len(rr),'rho_within':rho([r['S1'] for r in rr],[r['T1'] for r in rr]), 'rho_excluding':rho([r['S1'] for r in rest],[r['T1'] for r in rest])}
published_rho = rho([r['S1'] for r in rows], [r['T1'] for r in rows])
expected_cases = {
    'constant_change': (1.0, 1.0, True),
    'binding_swap': (1.0, 1.0, True),
    'commutative_integers': (1.0, 0.8, False),
    'identity_control': (1.0, 1.0, True),
}
expected_groups = {
    'abc387_f': (0.4286, 0.7558), 'abc388_f': (1.0, 0.8095),
    'abc388_g': (0.8117, 0.4799), 'abc389_g': (-0.0286, 0.8343),
}
for name, expected in expected_cases.items():
    result = out[name]
    if (result['S1'], result['T1'], result['T2_equal']) != expected:
        raise ValueError(f'unexpected synthetic result: {name}: {result}')
if len(rows) != 24 or set(groups) != set(expected_groups) or round(published_rho, 4) != 0.7510:
    raise ValueError('published pairs or overall correlation differ from the recorded sample')
for name, (within, excluding) in expected_groups.items():
    result = groups[name]
    if result['n'] != 6 or round(result['rho_within'], 4) != within or round(result['rho_excluding'], 4) != excluding:
        raise ValueError(f'unexpected group result: {name}: {result}')
print(json.dumps({'synthetic':out,'published_rho':published_rho,'groups':groups},indent=2))
