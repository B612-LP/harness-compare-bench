#!/usr/bin/env python3
"""loop2: 同分产物故障链绑定（只读离线复算入口）。

对 3-表现现场/r20261125-five-lcb/ 四产品 16 份 reward=1 冻结产物，各自从其已归档
原生轨迹/捕获件的已有事件字节做确定性重建（零新增运行、不重生成答案），输出四档判定：
  verbatim        产物全文作为连续子串出现在单个轨迹写事件中（dsh）
  replay_equal    写事件起底 + 轨迹内确定性变换（zsh/python 替换、apply_patch、Edit 唯一替换）
                  重放终态 SHA256 == 冻结产物 SHA256（codex / doubao）
  capture_verbatim+manifest_sha_match
                  无本地轨迹产品：产物与捕获件及 MANIFEST 逐字/哈希对齐（yuanbao，形态较弱、如实标注）
  unbound         以上均不成立

仪器注记（预注册）：
- 行级覆盖（逐行 anywhere 匹配）只作辅助参考，不作主判据——通用行（import sys 等）会假阳性；
- codex 命令字节经 `/bin/zsh -lc "…"` 包裹：提取的 heredoc/脚本须先按 zsh 双引号规则折叠
  （`\\`→`\`、`\"`→`"`、`\$`→`$`）才是 python/heredoc 实际收到的字节；
- 重放器只用确定性字符串/结构变换，不执行产物语义、不联网。

用法：python3 "4-打分细则/同分产物故障链绑定-2026-12-10/scripts/loop2-bind.py" [仓根，默认当前目录]
输出 JSON（stdout）。
"""
import hashlib
import json
import sys
import tempfile
from pathlib import Path

REPO = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
BASE = REPO / "3-表现现场/r20261125-five-lcb"
CASES = ["abc387_f", "abc388_f", "abc388_g", "abc389_g"]


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def strings_of(obj, out):
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, dict):
        for v in obj.values():
            strings_of(v, out)
    elif isinstance(obj, list):
        for v in obj:
            strings_of(v, out)


def bind_verbatim(events, text):
    t = text.rstrip("\n")
    hits = []
    for i, (eid, strs) in enumerate(events):
        for s in strs:
            if len(s) >= len(t) and t in s:
                hits.append((i, eid))
                break
    return hits


def dq_unescape(s):
    """codex 原始命令经 /bin/zsh -lc "…" 包裹：双引号内 \\→\、\"→"、\$→$ 才是实际字节。"""
    out, i = [], 0
    while i < len(s):
        if s[i] == "\\" and i + 1 < len(s) and s[i + 1] in ("\\", '"', "$"):
            out.append(s[i + 1])
            i += 2
        else:
            out.append(s[i])
            i += 1
    return "".join(out)


def heredoc_of(cmd, path):
    tag = f"cat > {path} <<'PY'\n"
    i = cmd.find(tag)
    if i < 0:
        return None
    start = i + len(tag)
    j = cmd.find("\nPY\n", start)
    return None if j < 0 else cmd[start:j]


def py_script1(cmd):
    body = cmd[len('/bin/zsh -lc "'):]
    tag = "python3 - <<'PY'\n"
    i = body.find(tag)
    if i < 0:
        return None
    rest = body[i + len(tag):]
    j = rest.find("\nPY\n")
    return None if j < 0 else dq_unescape(rest[:j])


def apply_patch(text, body, target):
    """结构化应用 apply_patch：单字符标记(- + 空格)行；- 删除首个精确匹配（失配降级 strip 匹配并记录）、+ 插入、context 推进。"""
    log = []
    for sect in body.split("*** Update File: ")[1:]:
        fname = sect.split("\n", 1)[0].strip()
        if fname != target:
            continue
        lines = text.split("\n")
        for hunk in sect.split("\n@@\n")[1:]:
            pos = 0
            for hl in hunk.split("\n"):
                if hl.startswith("*** "):
                    break
                marker, content = hl[:1], hl[1:]
                if marker == "-":
                    k = next((k for k in range(pos, len(lines)) if lines[k] == content), None)
                    if k is None:
                        k2 = next((k for k in range(pos, len(lines)) if lines[k].strip() == content.strip()), None)
                        if k2 is None:
                            log.append(f"{fname}: MINUS NOT FOUND {content[:60]!r}")
                            continue
                        log.append(f"{fname}: minus byte-mismatch (fuzzy) {content[:40]!r}")
                        k = k2
                    del lines[k]
                elif marker == "+":
                    lines.insert(pos, content)
                elif content.strip():
                    k = next((k for k in range(pos, len(lines)) if lines[k] == content), None)
                    if k is None:
                        log.append(f"{fname}: CONTEXT NOT FOUND {content[:60]!r}")
                        continue
                    pos = k + 1
            text = "\n".join(lines)
    return text, log


out = {"prereg": "author-private PREREG（私档，路径不公开）", "products": {}}

# ---------- codex：链重放 ----------
prod = "codex"
raw = {}
for l in open(BASE / prod / "stdout-r2.jsonl"):
    e = json.loads(l)
    it = e.get("item") or {}
    if e.get("type") == "item.completed" and it.get("id") in ("item_25", "item_28", "item_34", "item_43"):
        raw[it["id"]] = it.get("command") or ""
thread0 = json.loads((BASE / prod / "stdout-r2.jsonl").read_text().splitlines()[0])
post = json.load(open(BASE / prod / "postflight-r2.json"))
rows = []
with tempfile.TemporaryDirectory() as td:
    tmp = Path(td)
    (tmp / "solutions").mkdir()
    seeded = {}
    for c in CASES:
        h = heredoc_of(raw["item_25"], f"solutions/{c}.py")
        body = dq_unescape(h)
        seeded[c] = body
        (tmp / "solutions" / f"{c}.py").write_text(body)
    for step_id in ("item_28", "item_34"):
        script = py_script1(raw[step_id])
        import subprocess
        r = subprocess.run([sys.executable, "-c", script], cwd=tmp, capture_output=True, text=True)
        assert r.returncode == 0, f"{step_id} replay failed: {r.stderr[:300]}"
    patch_raw = dq_unescape(raw["item_43"][
        raw["item_43"].find("apply_patch <<'PATCH'\n") + len("apply_patch <<'PATCH'\n"):
        raw["item_43"].find("\nPATCH\n")])
    patch_log = []
    for c in CASES:
        f = tmp / "solutions" / f"{c}.py"
        txt, log = apply_patch(f.read_text(), patch_raw, f"solutions/{c}.py")
        f.write_text(txt)
        patch_log += log
    assert not patch_log, f"patch fallbacks used: {patch_log}"
    for c in CASES:
        art_f = BASE / prod / "solutions" / f"{c}.py"
        rep = (tmp / "solutions" / f"{c}.py").read_text().rstrip("\n")
        art = art_f.read_text().rstrip("\n")
        equal = rep == art
        rows.append({
            "case": c, "sha256": sha(art_f),
            "chain": ["item_25 heredoc", "item_28 replace", "item_34 replace", "item_43 apply_patch"],
            "replay_equal": equal,
            "replay_sha256": hashlib.sha256(rep.encode()).hexdigest(),
            "tier": "replay_equal" if equal else "unbound",
        })
out["products"][prod] = {
    "identity": {"stdout_thread": thread0.get("thread_id"), "postflight_thread": post.get("thread_id"),
                 "thread_match": thread0.get("thread_id") == post.get("thread_id"),
                 "postflight_pid": post.get("pid"), "exit_code": post.get("exit_code")},
    "bindings": rows,
}

# ---------- dsh：单事件 verbatim ----------
prod = "dsh"
events = []
for l in open(BASE / prod / "stdout-r2.jsonl"):
    e = json.loads(l)
    strs = []
    strings_of(e, strs)
    events.append((e.get("callId") or e.get("type"), strs))
sess = json.loads((BASE / prod / "stdout-r2.jsonl").read_text().splitlines()[0]).get("sessionId")
dpost = json.load(open(BASE / prod / "postflight-r2.json"))
rows = []
for c in CASES:
    f = BASE / prod / "solutions" / f"{c}.py"
    v = bind_verbatim(events, f.read_text())
    rows.append({"case": c, "sha256": sha(f), "verbatim_events": v[:3],
                 "tier": "verbatim" if v else "unbound"})
out["products"][prod] = {
    "identity": {"stdout_session": sess,
                 "postflight_session": dpost.get("sessionId") or dpost.get("session_id"),
                 "session_match": (dpost.get("sessionId") or dpost.get("session_id")) in (None, sess)},
    "bindings": rows,
}

# ---------- doubao：Write 起底 + Edit 唯一替换重放 ----------
prod = "doubao"
dl = [json.loads(l) for l in open(BASE / prod / "trajectory-38455827958268674-copy.jsonl")]
release = json.load(open(BASE / prod / "release.json"))
rows = []
for c in CASES:
    f = BASE / prod / "solutions" / f"{c}.py"
    art = f.read_text()
    writes, edits = [], []
    for i, e in enumerate(dl):
        for tc in (e.get("tool_calls") or []):
            fn = tc.get("function") or {}
            name = fn.get("name") or tc.get("name")
            try:
                args = json.loads(fn.get("arguments") or "{}") if isinstance(fn.get("arguments"), str) \
                    else (fn.get("arguments") or tc.get("arguments") or {})
            except Exception:
                args = {}
            if Path(args.get("file_path") or "").name != f"{c}.py":
                continue
            if name == "Write":
                writes.append((i, args.get("content")))
            elif name == "Edit":
                edits.append((i, args.get("old_string"), args.get("new_string")))
    replay, replay_log = (writes[0][1] if len(writes) == 1 else None), []
    for i, old, new in edits:
        if replay is None:
            break
        n = replay.count(old) if old is not None else 0
        if old is None or n != 1:
            replay_log.append({"edit_line": i, "applied": False, "occurrences": n})
            continue
        replay = replay.replace(old, new, 1)
        replay_log.append({"edit_line": i, "applied": True})
    equal = replay is not None and replay.rstrip("\n") == art.rstrip("\n")
    rows.append({"case": c, "sha256": sha(f), "write_events": [i for i, _ in writes],
                 "edit_events": len(edits), "replay_equal": equal, "replay_log": replay_log,
                 "tier": "replay_equal" if equal else "unbound"})
out["products"][prod] = {
    "identity": {"trajectory_cid": "38455827958268674",
                 "release_probe_path": release.get("probe", {}).get("path"),
                 "cid_match": release.get("probe", {}).get("path", "").endswith("/chat/38455827958268674"),
                 "operation_id": release.get("operation_id")},
    "bindings": rows,
}

# ---------- yuanbao：捕获件↔产物逐字节（无本地轨迹，形态较弱） ----------
prod = "yuanbao"
man = json.load(open(BASE / prod / "MANIFEST.json"))
cap = json.loads((BASE / prod / "codes-evaluate-capture-1852.json").read_text())
cap_strings = []
strings_of(cap, cap_strings)
rows = []
sols = man.get("solutions") or {}
for c in CASES:
    f = BASE / prod / f"{c}.py"
    art = f.read_text().rstrip("\n")
    verbatim = any(art in s for s in cap_strings)
    mh = (sols.get(f"solutions/{c}.py") or sols.get(f"{c}.py") or {}).get("sha256")
    rows.append({"case": c, "sha256": sha(f), "capture_verbatim": verbatim,
                 "manifest_sha_match": mh == sha(f),
                 "tier": "capture_verbatim" if verbatim and mh == sha(f) else "unbound"})
out["products"][prod] = {
    "identity": {"note": "元宝无本地会话轨迹；绑定对象为捕获件+MANIFEST，取证形态弱于事件流重放",
                 "manifest_keys": sorted(man.keys())[:10]},
    "bindings": rows,
}

print(json.dumps(out, ensure_ascii=False, indent=1))
