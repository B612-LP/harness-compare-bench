#!/usr/bin/env python3
"""loop5-cheap-surface.py — 廉价特征面 vs T1 的代理力对照（2026-12-10，零新增运行）。

研究问题：除 S1（标识符 Jaccard）外，是否存在其他廉价确定性特征比 S1 更能代理
T1（归一化 AST 序列精确 LCS 相似度）？判据与特征定义在计算前锁定
（PREREG-loop5，私档；本脚本为公开合并版）。

用法：python3 -B scripts/loop5-cheap-surface.py [仓库根，默认当前目录]
仪器复用：S1/S2/T1 直接加载同目录 loop1-fingerprint.py 的函数与主度量
（E4 复算门：S1/S2/T1 与 loop1-results.json 完全一致才继续）。
"""
import contextlib, importlib.util, io, itertools, json, pathlib, sys

REPO = pathlib.Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else pathlib.Path.cwd()
HERE = pathlib.Path(__file__).resolve().parent
PRODUCTS = ["codex", "dsh", "doubao", "yuanbao"]
CASES = ["abc387_f", "abc388_f", "abc388_g", "abc389_g"]

sys.argv = ["loop1-fingerprint.py", str(REPO)]  # loop1 脚本以 argv[1] 为仓根
spec = importlib.util.spec_from_file_location("loop1fp", HERE / "loop1-fingerprint.py")
L1 = importlib.util.module_from_spec(spec)
with contextlib.redirect_stdout(io.StringIO()):
    spec.loader.exec_module(L1)  # 模块级主流程输出（公开 loop1 复算）此处不重复打印

def f1_lines(sa, sb):
    la = sum(1 for x in sa.splitlines() if x.strip()); lb = sum(1 for x in sb.splitlines() if x.strip())
    return 1 - abs(la - lb) / max(la, lb)

def f2_defs(ta, tb):
    def cnt(t):
        return sum(isinstance(n, (L1.ast.FunctionDef, L1.ast.AsyncFunctionDef, L1.ast.ClassDef)) for n in L1.ast.walk(t))
    fa, fb = cnt(ta), cnt(tb)
    return 1 - abs(fa - fb) / max(fa, fb, 1)

def f3_strs(ta, tb):
    def strs(t):
        return {n.value for n in L1.ast.walk(t) if isinstance(n, L1.ast.Constant) and isinstance(n.value, str)}
    return L1.jac(strs(ta), strs(tb))

srcs, trees = {}, {}
for p in PRODUCTS:
    for c in CASES:
        s = L1.product_file(p, c).read_text(encoding="utf-8")
        srcs[(p, c)] = s
        trees[(p, c)] = L1.ast.parse(s)

pairs = []
for c in CASES:
    data = {p: L1.load(p, c) for p in PRODUCTS}
    for a, b in itertools.combinations(PRODUCTS, 2):
        s1 = L1.jac(data[a]["ids"], data[b]["ids"])
        s2 = L1.jac(data[a]["imps"], data[b]["imps"])
        t1 = L1.lcs_ratio(data[a]["seq"], data[b]["seq"])
        sa, sb = srcs[(a, c)], srcs[(b, c)]
        pairs.append({"case": c, "pair": f"{a}|{b}", "S1": round(s1, 4), "S2": round(s2, 4), "T1": round(t1, 4),
                      "F1": round(f1_lines(sa, sb), 4),
                      "F2": round(f2_defs(trees[(a, c)], trees[(b, c)]), 4),
                      "F3": round(f3_strs(trees[(a, c)], trees[(b, c)]), 4),
                      "F4max": round(max(s1, s2), 4), "F4avg": round((s1 + s2) / 2, 4)})

# E4 复算门：S1/S2/T1 必须与随页 loop1-pairs JSON 完全一致
l1 = json.loads((HERE / "loop1-pairs-20261210.json").read_text(encoding="utf-8"))
l1rows = l1["pairs"] if isinstance(l1, dict) else l1
l1map = {(r["case"], tuple(r["pair"].split("|"))): r for r in l1rows}
e4_ok, mism = True, []
for r in pairs:
    old = l1map[(r["case"], tuple(r["pair"].split("|")))]
    for k in ("S1", "S2", "T1"):
        if abs(old[k] - r[k]) > 5e-4:
            e4_ok = False; mism.append(f"{r['case']} {r['pair']} {k}: loop1={old[k]} now={r[k]}")

feats = ["F1", "F2", "F3", "F4max", "F4avg"]
t1v = [r["T1"] for r in pairs]
summary = {}
for f in feats:
    xs = [r[f] for r in pairs]
    mu = sum(xs) / len(xs)
    if sum((x - mu) ** 2 for x in xs) / len(xs) < 1e-12:
        summary[f] = {"rho": None, "degenerate": True}
        continue
    rev = sum(1 for i in range(len(pairs)) for j in range(len(pairs))
              if i < j and (xs[i] - xs[j]) * (t1v[i] - t1v[j]) < 0)
    summary[f] = {"rho": round(L1.spearman(xs, t1v), 4), "degenerate": False, "reversals_pairwise": rev}

rho_s1 = round(L1.spearman([r["S1"] for r in pairs], t1v), 4)
cands = {f: v for f, v in summary.items() if not v["degenerate"]}
best_f = max(cands, key=lambda f: cands[f]["rho"])
best = cands[best_f]["rho"]
verdict = "candidate_proxy" if (best > rho_s1 + 0.05 and cands[best_f]["reversals_pairwise"] == 0) else "cheap_surface_exhausted"

print(json.dumps({"E4_recompute_match": e4_ok, "E4_mismatches": mism,
                  "rho_S1_T1": rho_s1, "per_feature": summary,
                  "E1_best": {"feature": best_f, "rho": best},
                  "E1_threshold": round(rho_s1 + 0.05, 4), "verdict": verdict,
                  "n_pairs": len(pairs)}, ensure_ascii=False, indent=1))
sys.exit(0 if e4_ok else 1)
