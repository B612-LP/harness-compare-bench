#!/usr/bin/env python3
"""loop1: 同分产物表层指纹 vs 语义结构对照（只读）。

数据：3-表现现场/r20261125-five-lcb/{codex,dsh,doubao,yuanbao} 16 份 .py（每产品 reward=1）。
S1 标识符 Jaccard；S2 导入模块 Jaccard；T1 归一化 AST 节点序列 ratio；T2 归一化 dump 全等。
输出：JSON 逐对结果 + Spearman ρ(S1,T1)、ρ(S2,T1) + 预声明阈值反转对清单。
"""
import ast, json, difflib, itertools, sys
from pathlib import Path

REPO = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
BASE = REPO / "3-表现现场/r20261125-five-lcb"
PRODUCTS = ["codex", "dsh", "doubao", "yuanbao"]
CASES = ["abc387_f", "abc388_f", "abc388_g", "abc389_g"]

def product_file(prod, case):
    p = BASE / prod / ("solutions" if prod != "yuanbao" else "") / f"{case}.py"
    return p

class Normalizer(ast.NodeTransformer):
    """原地替换命名/字面量载荷；全部叶子访问器在 generic_visit 之前不得改变子树结构。"""
    def visit_Name(self, node): node.id = "_"; return node
    def visit_arg(self, node): node.arg = "_"; return node
    def visit_Attribute(self, node):
        self.generic_visit(node); node.attr = "_"; return node
    def visit_FunctionDef(self, node):
        self.generic_visit(node); node.name = "_"; return node
    def visit_AsyncFunctionDef(self, node):
        self.generic_visit(node); node.name = "_"; return node
    def visit_ClassDef(self, node):
        self.generic_visit(node); node.name = "_"; return node
    def visit_Constant(self, node): node.value = "_"; return node
    def visit_alias(self, node): node.name = "_"; node.asname = None; return node

def identifiers(tree):
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Name): out.add(n.id.lower())
        elif isinstance(n, ast.arg): out.add(n.arg.lower())
        elif isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)): out.add(n.name.lower())
        elif isinstance(n, ast.alias): out.add(n.name.split(".")[0].lower())
    return out

def imports(tree):
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names: out.add(a.name.split(".")[0].lower())
        elif isinstance(n, ast.ImportFrom):
            if n.module: out.add(n.module.split(".")[0].lower())
    return out

def norm_dump(tree):
    t = Normalizer().visit(tree)
    ast.fix_missing_locations(t)
    return ast.dump(t)

def seq_of(dump_str):
    # 节点类型前序序列：从 dump 字符串提取每个构造的类名
    import re
    return re.findall(r"([A-Za-z]+)\(", dump_str)

def jac(a, b):
    if not a and not b: return 1.0
    return len(a & b) / len(a | b)

def lcs_ratio(a, b):
    # 精确 LCS DP（v2 主度量）；difflib 的递归最长块匹配非 LCS、长序列低估（见 PREREG 修订 v2）
    if not a and not b: return 1.0
    m = len(a); n = len(b)
    prev = [0]*(n+1)
    for i in range(1, m+1):
        cur = [0]*(n+1); ai = a[i-1]
        for j in range(1, n+1):
            cur[j] = prev[j-1]+1 if ai == b[j-1] else (prev[j] if prev[j] >= cur[j-1] else cur[j-1])
        prev = cur
    return 2*prev[n]/(m+n)

def spearman(x, y):
    def ranks(v):
        order = sorted(range(len(v)), key=lambda i: v[i])
        r = [0.0]*len(v); i = 0
        while i < len(order):
            j = i
            while j+1 < len(order) and v[order[j+1]] == v[order[i]]: j += 1
            avg = (i + j)/2 + 1
            for k in range(i, j+1): r[order[k]] = avg
            i = j+1
        return r
    rx, ry = ranks(x), ranks(y)
    mx, my = sum(rx)/len(rx), sum(ry)/len(ry)
    num = sum((a-mx)*(b-my) for a, b in zip(rx, ry))
    den = (sum((a-mx)**2 for a in rx)*sum((b-my)**2 for b in ry))**0.5
    return num/den if den else float("nan")

def load(prod, case):
    src = product_file(prod, case).read_text(encoding="utf-8")
    tree = ast.parse(src)
    ids = identifiers(tree)   # 先取表层指纹（归一化会原地改写载荷）
    imps = imports(tree)
    d = norm_dump(tree)
    return {
        "ids": ids, "imps": imps,
        "dump": d, "seq": seq_of(d),
    }

pairs = []
for case in CASES:
    data = {p: load(p, case) for p in PRODUCTS}
    for a, b in itertools.combinations(PRODUCTS, 2):
        s1 = jac(data[a]["ids"], data[b]["ids"])
        s2 = jac(data[a]["imps"], data[b]["imps"])
        t1 = lcs_ratio(data[a]["seq"], data[b]["seq"])                      # v2 主度量（PREREG 修订 v2）
        t1d = difflib.SequenceMatcher(None, data[a]["seq"], data[b]["seq"], autojunk=False).ratio()
        t2 = data[a]["dump"] == data[b]["dump"]
        pairs.append({"case": case, "pair": f"{a}|{b}", "S1": round(s1, 4), "S2": round(s2, 4),
                      "T1": round(t1, 4), "T1_difflib": round(t1d, 4), "T2_equal": t2})

s1v = [p["S1"] for p in pairs]; t1v = [p["T1"] for p in pairs]; s2v = [p["S2"] for p in pairs]
rho_s1t1 = round(spearman(s1v, t1v), 4)
rho_s2t1 = round(spearman(s2v, t1v), 4)

inversions = {
    "surface_high_sem_low": [p for p in pairs if p["S1"] >= 0.5 and p["T1"] < 0.6],
    "surface_low_sem_high": [p for p in pairs if p["S1"] < 0.3 and p["T1"] >= 0.9],
}

# 预声明解读带
if rho_s1t1 >= 0.9 and not inversions["surface_high_sem_low"] and not inversions["surface_low_sem_high"]:
    band = "surface_sufficient_proxy"
elif rho_s1t1 < 0.7 or inversions["surface_high_sem_low"] or inversions["surface_low_sem_high"]:
    band = "surface_insufficient"
else:
    band = "partial_representation"

spread = {"S1_min": min(s1v), "S1_max": max(s1v), "T1_min": min(t1v), "T1_max": max(t1v)}
degenerate = (max(s1v)-min(s1v) < 0.05) or (max(t1v)-min(t1v) < 0.05)

out = {"n_pairs": len(pairs), "pairs": pairs, "rho_S1_T1": rho_s1t1, "rho_S2_T1": rho_s2t1,
       "band": band, "inversions": inversions, "T2_equal_pairs": [p["pair"] for p in pairs if p["T2_equal"]],
       "spread": spread, "degenerate": degenerate}
print(json.dumps(out, ensure_ascii=False, indent=1))
