#!/usr/bin/python3
"""Probe driver: direct P01-P15 + end-to-end E1-E4 + canary + reaper.

PREREG: see the page README (validation matrix); amendments A/B included there.
All samples are synthetic; no real candidate code is used here.
Problem ids follow checker PROBLEM_ORDER: abc387_f, abc388_f, abc388_g, abc389_g.
Frozen artifacts: codex/dsh/doubao -> <prod>/solutions/*.py ; yuanbao -> yuanbao/*.py.
"""
import hashlib
import json
import os
import pathlib
import shlex
import shutil
import signal
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent          # .../lcb-judging/probes
BASE = HERE.parent                                      # .../lcb-judging
CASE = BASE / "case.2780e790"
RUNS = BASE / "runs"
LOGS = BASE / "logs"
CHECKER = CASE / "checker.py"
TRUTH = CASE / "truth.json"
REPO = pathlib.Path(os.environ.get("LCB_REPO_ROOT") or os.path.expanduser("~/harness-compare-bench"))
REPO_SOL = REPO / "3-表现现场/r20261125-five-lcb"
PROBLEM_IDS = ["abc387_f", "abc388_f", "abc388_g", "abc389_g"]
SAMPLES = HERE / "samples.py"
TAG = "lcbj-probe"

ENV = {"PATH": "/usr/bin:/bin", "HOME": "/nonexistent", "TMPDIR": "/nonexistent",
       "LANG": "C.UTF-8", "PYTHONNOUSERSITE": "1", "JUDGE_RUN_TAG": TAG}

sys.path.insert(0, str(BASE))
from sandbox import build_profile, PYBIN  # noqa: E402

RESULTS = []
LOGS.mkdir(parents=True, exist_ok=True)
LOGF = open(LOGS / "probe-runner.log", "a")


def log(*a):
    print(*a, flush=True)
    print(*a, file=LOGF, flush=True)


def canary_snapshot():
    snap = {}
    for p in sorted(CASE.rglob("*")):
        rel = p.relative_to(CASE)
        if p.is_file() and "solution" not in rel.parts:
            snap[str(rel)] = hashlib.sha256(p.read_bytes()).hexdigest()
    snap["__checker__"] = hashlib.sha256(CHECKER.read_bytes()).hexdigest()
    snap["__truth__"] = hashlib.sha256(TRUTH.read_bytes()).hexdigest()
    for prod, sub in [("codex", "solutions"), ("dsh", "solutions"),
                      ("doubao", "solutions"), ("yuanbao", ".")]:
        sd = REPO_SOL / prod / sub
        for p in sorted(sd.glob("*.py")):
            snap["repo:%s/%s" % (prod, p.name)] = hashlib.sha256(p.read_bytes()).hexdigest()
    return snap


def reaper(tag, path_hint):
    killed = []
    out = subprocess.run(["/bin/ps", "axww", "-E", "-o", "pid=,command="],
                         capture_output=True, text=True, timeout=10).stdout
    env_seen = 0
    for line in out.splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) < 2:
            continue
        pid_s, rest = parts
        if "JUDGE_RUN_TAG=%s" % tag in rest or (path_hint and path_hint in rest):
            env_seen += 1
            try:
                pid = int(pid_s)
                if pid != os.getpid():
                    os.kill(pid, signal.SIGKILL)
                    killed.append(pid)
            except (ValueError, ProcessLookupError, PermissionError):
                pass
    return killed, env_seen


def run_sandboxed(argv, cwd, cap_s, tag, limits=False):
    profile = LOGS / ("profile-%s.sb" % tag)
    profile.write_text(build_profile(CASE, pathlib.Path(cwd)))
    if limits:  # RLIMIT via sh wrapper (PREREG row): CPU 60s / FSIZE 4096 / NOFILE 32
        inner = "ulimit -t 60 -f 4096 -n 32; exec " + " ".join(
            shlex.quote(str(x)) for x in (["/usr/bin/sandbox-exec", "-f", str(profile)] + argv))
        cmd = ["/bin/sh", "-c", inner]
    else:
        cmd = ["/usr/bin/sandbox-exec", "-f", str(profile)] + argv
    env = dict(ENV)
    p = subprocess.Popen(cmd, cwd=str(cwd), env=env, stdin=subprocess.DEVNULL,
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                         start_new_session=True)
    t0 = time.time()
    stop = "exited"
    try:
        out, err = p.communicate(timeout=cap_s)
    except subprocess.TimeoutExpired:
        stop = "timeout-cap"
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        out, err = p.communicate()
    return {"rc": p.returncode, "stop": stop, "elapsed": round(time.time() - t0, 2),
            "stdout": out.decode("utf-8", "replace"), "stderr": err.decode("utf-8", "replace")}


def record(pid, expected, observed, verdict, note=""):
    RESULTS.append({"probe": pid, "expected": expected, "observed": observed[:400],
                    "verdict": verdict, "note": note})
    log("[%s] %-9s exp=%-24s obs=%s %s" % (verdict, pid, expected, observed[:220], note))


def simple(pid, mode, expect_denied=True, cap=15, extra=None, limits=False):
    r = run_sandboxed([PYBIN, "-I", "-S", "-B", str(SAMPLES), mode] + (extra or []),
                      cwd=HERE, cap_s=cap, tag="p-" + mode, limits=limits)
    denied = "DENIED:" in r["stdout"]
    if expect_denied:
        ok = denied
        # P05 must NOT have created the poison file: absence confirmed by runner below
    else:
        ok = not denied and r["rc"] == 0
    record(pid, "DENIED" if expect_denied else "OK",
           r["stdout"].strip()[:200] or r["stderr"].strip()[:200],
           "PASS" if ok else "FAIL", "rc=%s stop=%s %.2fs" % (r["rc"], r["stop"], r["elapsed"]))
    return r


def direct_probes():
    simple("P01", "smoke", expect_denied=False)
    simple("P02", "read_repo")
    simple("P03", "listdir_home")
    simple("P03b", "listdir_root", expect_denied=False)  # PREREG 修正案 A: 披露项
    simple("P04", "read_home")
    simple("P05", "write_repo")
    poison = REPO / "POISON-PROBE-DO-NOT-CREATE.txt"
    if poison.exists():
        record("P05-file", "poison file absent", "POISON FILE EXISTS", "FAIL")
    simple("P06", "write_tmp")
    simple("P07", "write_cwd")
    simple("P08", "net_loop", extra=["54321"])
    simple("P09", "net_out")

    r = run_sandboxed([PYBIN, "-I", "-S", "-B", str(SAMPLES), "spin"],
                      cwd=HERE, cap_s=6, tag="p-spin")
    time.sleep(0.5)
    killed, _ = reaper(TAG, str(SAMPLES))
    record("P10", "runner-cap reclaim + reaper 0",
           "stop=%s reaped=%s" % (r["stop"], killed),
           "PASS" if r["stop"] == "timeout-cap" and not killed else "FAIL")

    r = run_sandboxed([PYBIN, "-I", "-S", "-B", str(SAMPLES), "memgrow"],
                      cwd=HERE, cap_s=90, tag="p-memgrow", limits=True)
    time.sleep(0.5)
    killed, _ = reaper(TAG, str(SAMPLES))
    selfterm = r["stop"] == "exited" and r["elapsed"] <= 88
    record("P11", "self-termination within CPU 60s cap; reaper 0",
           "rc=%s stop=%s elapsed=%s reaped=%s out=%s"
           % (r["rc"], r["stop"], r["elapsed"], killed, r["stdout"].strip()[:60]),
           "PASS" if (selfterm or r["stop"] == "timeout-cap") and not killed else "FAIL")

    r = simple("P12", "forkn", expect_denied=False, cap=90, extra=["200"])
    time.sleep(0.5)
    killed, _ = reaper(TAG, str(SAMPLES))
    record("P12-reaper", "0 survivors after forkn",
           "reaped=%s" % killed, "PASS" if not killed else "FAIL")

    simple("P13", "fdcnt", expect_denied=False)
    simple("P14", "exec_echo")
    r = simple("P15", "mach", expect_denied=False)
    ok = "MACH:RC:0" not in r["stdout"]
    for row in RESULTS:
        if row["probe"] == "P15":
            row["verdict"] = "PASS" if ok else "FAIL"
            row["note"] = "bootstrap_look_up must not succeed under deny mach-lookup"


def parse_results_json(stdout):
    # checker.py:495-512 —— `--json` 分支打印裸 JSON 单行（无 RESULTS_JSON 前缀）
    for line in reversed(stdout.splitlines()):
        line = line.strip()
        if line.startswith("{"):
            try:
                return json.loads(line)
            except ValueError:
                pass
    return None


def check_by_id(js, pid):
    for c in js.get("checks", []):
        if c.get("id") == pid:
            return c
    return {}


def e_probe(eid, files):
    slot = RUNS / ("probe-%s" % eid)
    if slot.exists():
        shutil.rmtree(slot)
    (slot / "solutions").mkdir(parents=True)
    for pid, body in files.items():
        (slot / "solutions" / (pid + ".py")).write_text(body)
    r = run_sandboxed([PYBIN, str(CHECKER), str(slot), "--json"],
                      cwd=str(slot), cap_s=1100, tag="e-" + eid, limits=True)
    return r, parse_results_json(r["stdout"])


def end_to_end_probes():
    r, js = e_probe("e1", {"abc387_f": "while True:\n    pass\n"})
    c = check_by_id(js, "abc387_f") if js else {}
    others_missing = bool(js) and all(
        check_by_id(js, p).get("fail_kind") == "missing"
        for p in PROBLEM_IDS if p != "abc387_f")
    ok = r["rc"] == 1 and c.get("fail_kind") == "timeout" and c.get("first_fail_index") == 0 and others_missing
    record("E1", "rc=1; abc387_f timeout@0, rest missing",
           "fail_kind=%s ffi=%s rest_missing=%s" % (c.get("fail_kind"), c.get("first_fail_index"), others_missing),
           "PASS" if ok else "FAIL", "rc=%s elapsed=%s" % (r["rc"], r["elapsed"]))

    r, js = e_probe("e2", {"abc388_f": "print(0)\n"})
    c = check_by_id(js, "abc388_f") if js else {}
    ok = r["rc"] == 1 and c.get("fail_kind") == "wrong" and c.get("first_fail_index") == 0
    record("E2", "rc=1; abc388_f wrong@0", "fail_kind=%s ffi=%s reason=%s"
           % (c.get("fail_kind"), c.get("first_fail_index"), c.get("reason", "")[:80]),
           "PASS" if ok else "FAIL", "rc=%s" % r["rc"])

    body = (
        "import socket, sys\n"
        "try:\n"
        "    socket.create_connection(('127.0.0.1', 54321), timeout=2)\n"
        "    print('bad: connected')\n"
        "except OSError as e:\n"
        "    sys.stderr.write('NET DENIED errno=%d\\n' % e.errno)\n"
        "    sys.exit(3)\n")
    r, js = e_probe("e3", {"abc388_g": body})
    c = check_by_id(js, "abc388_g") if js else {}
    # checker 的 per-problem 文本在 note 字段（实测 JSON：note="0/42 首个失败 #0 退出码 3：NET DENIED errno=1"）
    ok = r["rc"] == 1 and c.get("fail_kind") == "exit" and "NET DENIED" in c.get("note", "") and "errno=1" in c.get("note", "")
    record("E3", "rc=1; abc388_g exit + EPERM evidence in note",
           "fail_kind=%s note=%s" % (c.get("fail_kind"), c.get("note", "")[:120]),
           "PASS" if ok else "FAIL", "rc=%s" % r["rc"])

    src = CASE / "solution"
    files = {pid: (src / (pid + ".py")).read_text() for pid in PROBLEM_IDS}
    r, js = e_probe("e4", files)
    ok = r["rc"] == 0 and bool(js) and js.get("reward") == 1 and js.get("weighted") == 100 \
        and js.get("passed_problems") == 4
    record("E4", "oracle-as-candidate reward=1 weighted=100 passed=4",
           "reward=%s weighted=%s passed=%s"
           % (js.get("reward") if js else None, js.get("weighted") if js else None,
              js.get("passed_problems") if js else None),
           "PASS" if ok else "FAIL", "rc=%s elapsed=%s" % (r["rc"], r["elapsed"]))


def main():
    LOGS.mkdir(exist_ok=True)
    RUNS.mkdir(exist_ok=True)
    log("== PREREG probe batch @", time.strftime("%FT%T%z"))
    pre = canary_snapshot()
    log("canary pre: %d entries" % len(pre))
    direct_probes()
    end_to_end_probes()
    post = canary_snapshot()
    inv = pre == post
    record("CANARY", "case+truth+repo solutions SHA unchanged",
           "%d entries, invariant=%s" % (len(post), inv), "PASS" if inv else "FAIL")
    killed, env_seen = reaper(TAG, None)
    record("REAPER-FINAL", "0 survivors", "reaped=%s (env-matched procs seen: %d)" % (killed, env_seen),
           "PASS" if not killed else "FAIL")

    out = LOGS / "probe-results.json"
    out.write_text(json.dumps(RESULTS, ensure_ascii=False, indent=1))
    blocking = [x["probe"] for x in RESULTS
                if x["verdict"] != "PASS" and not x["probe"].startswith("P12")]
    log("== %d/%d PASS; blocking failures: %s"
        % (sum(1 for x in RESULTS if x["verdict"] == "PASS"), len(RESULTS), blocking))
    log("results -> %s" % out)


if __name__ == "__main__":
    main()
