#!/usr/bin/python3
"""环2b：四产品冻结产物离线判分（严格顺序单槽，PREREG 冻结版）。

槽序：codex → dsh → doubao → yuanbao。
每槽：canary 前置 SHA → 复制该产品 4 份解到槽 solutions/（逐文件 SHA 记录）→
沙箱内跑 checker --json → canary 后置 SHA → reaper 扫孤儿 → 槽收据 JSON（write-once）。
不改 checker、不动 case 原件、只读公开仓冻结产物。
"""
import hashlib
import json
import os
import pathlib
import shutil
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from sandbox import build_profile, PYBIN  # noqa: E402

CASE = HERE / "case.2780e790"
CHECKER = CASE / "checker.py"
RUNS = HERE / "runs"
RECEIPTS = HERE / "receipts"
REPO = pathlib.Path(os.environ.get("LCB_REPO_ROOT") or os.path.expanduser("~/harness-compare-bench"))
REPO = REPO / "3-表现现场" / "r20261125-five-lcb"

SLOTS = [
    ("codex", REPO / "codex" / "solutions"),
    ("dsh", REPO / "dsh" / "solutions"),
    ("doubao", REPO / "doubao" / "solutions"),
    ("yuanbao", REPO / "yuanbao"),  # 元宝 4 份在目录根（无 solutions/）
]
PROBLEM_IDS = ["abc387_f", "abc388_f", "abc388_g", "abc389_g"]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def canary_entries():
    out = {}
    for sub in ["checker.py", "truth.json", "case.json"]:
        out["case/" + sub] = sha256(CASE / sub)
    for pid in PROBLEM_IDS:
        out["case/solution/%s.py" % pid] = sha256(CASE / "solution" / (pid + ".py"))
    for prod, base in SLOTS:
        for pid in PROBLEM_IDS:
            out["repo/%s/%s.py" % (prod, pid)] = sha256(base / (pid + ".py"))
    return out


def reaper(tag):
    seen = []
    try:
        r = subprocess.run(["/bin/ps", "-axo", "pid=,command="], capture_output=True, text=True, timeout=30)
        for line in r.stdout.splitlines():
            if tag in line or "lcb-judging/runs" in line:
                s = line.strip()
                if s and "ps -axo" not in s and "runner.py" not in s:
                    seen.append(s[:160])
    except Exception as exc:
        return ["reaper-error: %r" % exc]
    return seen


def run_slot(prod, src):
    slot = RUNS / prod
    if slot.exists():
        shutil.rmtree(slot)
    (slot / "solutions").mkdir(parents=True)
    copied = {}
    for pid in PROBLEM_IDS:
        s = src / (pid + ".py")
        d = slot / "solutions" / (pid + ".py")
        shutil.copyfile(s, d)
        copied["%s.py" % pid] = {"src_sha256": sha256(s), "copied_sha256": sha256(d)}
    mismatch = [k for k, v in copied.items() if v["src_sha256"] != v["copied_sha256"]]

    pre = canary_entries()
    prof = HERE / "logs" / ("profile-%s.sb" % prod)
    prof.write_text(build_profile(CASE.resolve(), slot.resolve()))
    tag = "lcbj-slot-" + prod
    env = {"PATH": "/usr/bin:/bin", "HOME": "/nonexistent", "TMPDIR": "/nonexistent",
           "LANG": "C.UTF-8", "PYTHONNOUSERSITE": "1", "JUDGE_RUN_TAG": tag}
    cmd = ("ulimit -t 60 -f 4096 -n 32; exec /usr/bin/sandbox-exec -f %s %s %s %s --json"
           % (prof, PYBIN, CHECKER, slot))
    t0 = time.time()
    r = subprocess.run(["/bin/sh", "-c", cmd], cwd=str(slot), env=env,
                       capture_output=True, text=True, timeout=1100)
    elapsed = time.time() - t0
    post = canary_entries()
    js = None
    for line in reversed(r.stdout.splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                js = json.loads(line)
                break
            except ValueError:
                pass
    survivors = reaper(tag)
    receipt = {
        "slot": prod,
        "started": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "checker": str(CHECKER),
        "checker_sha256": sha256(CHECKER),
        "profile_sha256": sha256(prof),
        "cmd": cmd,
        "env": env,
        "rc": r.returncode,
        "elapsed_s": round(elapsed, 2),
        "copy_mismatch": mismatch,
        "copied": copied,
        "canary_invariant": pre == post,
        "results_json": js,
        "checker_stderr_tail": r.stderr.strip().splitlines()[-3:],
        "reaper_survivors": survivors,
    }
    out = RECEIPTS / ("slot-%s.json" % prod)
    if out.exists():
        raise SystemExit("receipt exists (write-once): %s" % out)
    out.write_text(json.dumps(receipt, ensure_ascii=False, indent=1))
    print("== %s: rc=%s elapsed=%ss canary=%s reaped=%d -> %s"
          % (prod, r.returncode, round(elapsed, 1), pre == post, len(survivors), out.name))
    if js:
        print("   reward=%s weighted=%s passed=%s/%s"
              % (js.get("reward"), js.get("weighted"),
                 js.get("passed_problems"), js.get("total_problems")))
    return receipt


def main():
    RECEIPTS.mkdir(exist_ok=True)
    RUNS.mkdir(exist_ok=True)
    receipts = [run_slot(prod, src) for prod, src in SLOTS]
    summary = HERE / "logs" / "runner-summary.json"
    summary.write_text(json.dumps(
        [{"slot": r["slot"], "rc": r["rc"], "reward": (r["results_json"] or {}).get("reward"),
          "weighted": (r["results_json"] or {}).get("weighted"),
          "canary": r["canary_invariant"], "copy_ok": not r["copy_mismatch"],
          "reaper": len(r["reaper_survivors"])} for r in receipts], ensure_ascii=False, indent=1))
    print("summary ->", summary)


if __name__ == "__main__":
    main()
