#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""G6 冻结门前联合歧义扫描：suite.json 复算器。

依据：Harness统一观测规范 v1.5 §11（公开合同内容无关门，强制）与 §12（全量预查、
SHA 纪律、手写表纪律）；扫描合同 PLAN g6-joint-scan §7/§8（控制实例确定性重放、
输出 schema 约束）。

功能：
  1. §11 内容无关门：私域 id 词面 / 私档路径词面 / 泄漏词集 三形态扫描 suite 全部
     字符串值字段；EXPLAINED 豁免按（页目录, 文件名, 词）三元组键粒度生效，文件名
     粒度豁免不覆盖未逐文件登记的命中。
  2. 全量预查：schema/shape_order/matrix 58 格完备性与词表合法性、na 与 ambiguous
     约束、cites 行号存在性与非空（需仓库根）、counts 重算、divergences 结构。
  3. 控制实例确定性重放：seed -> ops -> artifact 的 sha256/size 逐字节复核；
     X10 等长断言；S2 截断断言（闭合 } 后、行尾 \\n 前）。
  4. --self-test：内置好例过门 + 两类坏例必败（门命中 / 词表非法）。

用法：
  python3 -B verify.py --suite suite.json [--repo /path/to/repo]
  python3 -B verify.py --self-test

退出码：0=通过（或自检通过）；1=检查失败；2=用法/环境错误。
零第三方依赖；确定性输出（逐字典序打印，排序键）。
"""
import argparse
import base64
import hashlib
import json
import re
import sys
from pathlib import Path

SUITE_SCHEMA = "g6-joint-scan-suite/1.0"
VOCAB = ("accept_flag", "ambiguous", "detect_different", "na", "reject", "unknown_preserve")
LINE_KEYS = ("codex_native_responses", "dsh_v4_chat")
CONTROL_IDS = ("R1", "S1", "S2", "S3", "X10")
CONTROL_OPS_VOCAB = ("cut_at", "replace_exact")

# §11 门三形态（词面形态按规范 103 行；词集按本页公开合同的泄漏面定义）。
# 静态面只含公开抽象词面（mid 形/目录路径形//Users/ 家根）；泄漏词集（私档根、
# 机器用户名、窗口名、机器名等真实值）经 --leak-words 外部私件提供，不写入本
# 复算器（公开件不含私域字面值；缺省时该面降级为不启用并在运行头打印提示）。
GATE_PATTERNS = (
    ("priv_id_literal", re.compile(r"m_[0-9A-Za-z]{6,}")),
    ("private_path_face", re.compile(r"(?:trace|agents|runs|loop-records)/")),
    ("private_path_face_dot", re.compile(r"\.sessions")),
    ("home_root", re.compile(r"/Users/")),
)


def load_leak_words(explicit):
    """加载外部泄漏词集私件（JSON 字符串数组）；缺省找同目录 leak-words.local.json。"""
    path = Path(explicit) if explicit else Path(__file__).resolve().parent / "leak-words.local.json"
    if not path.exists():
        return [], None
    try:
        words = json.loads(path.read_text(encoding="utf-8"))
    except Exception as exc:
        raise Fail("leak-words 文件不可解析: %s" % exc)
    require(isinstance(words, list) and words and all(isinstance(w, str) and w for w in words),
            "leak-words 必须是非空字符串数组")
    return words, path.name


class Fail(Exception):
    pass


def iter_strings(obj, path="$"):
    """按字典序深度遍历，产出 (路径, 字符串值)。列表按索引、对象按键排序。"""
    if isinstance(obj, str):
        yield path, obj
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from iter_strings(v, "%s[%d]" % (path, i))
    elif isinstance(obj, dict):
        for k in sorted(obj.keys()):
            yield from iter_strings(obj[k], "%s.%s" % (path, k))


def exemption_words(suite, page_dir, fname):
    """键粒度（页目录, 文件名, 词）三元组豁免集；reason 非空才算有效豁免。"""
    words = set()
    for e in suite.get("gate_exemptions", []) or []:
        if not isinstance(e, dict):
            raise Fail("gate_exemptions 元素必须是对象")
        if not (isinstance(e.get("page"), str) and isinstance(e.get("file"), str)
                and isinstance(e.get("word"), str) and e["word"]
                and isinstance(e.get("reason"), str) and e["reason"].strip()
                and isinstance(e.get("round"), str) and e["round"].strip()):
            raise Fail("gate_exemptions 每条必须含非空 page/file/word/reason/round")
        if e["page"] == page_dir and e["file"] == fname:
            words.add(e["word"])
    return words


def gate_hits(suite, page_dir, fname, leak_words=()):
    """返回 [(路径, 形态名, 词)]；命中若不在键粒度豁免集内则计入。"""
    exempt = exemption_words(suite, page_dir, fname)
    hits = []
    for path, s in iter_strings(suite):
        for name, pat in GATE_PATTERNS:
            for m in pat.finditer(s):
                word = m.group(0)
                if word not in exempt:
                    hits.append((path, name, word))
        low = s.lower()
        for w in leak_words:
            if w.lower() in low and w not in exempt:
                hits.append((path, "leak_word", w))
    return hits


def require(cond, msg):
    if not cond:
        raise Fail(msg)


def check_cell(shape, line_key, cell, doc_map):
    require(isinstance(cell, dict), "matrix.%s.%s 必须是对象" % (shape, line_key))
    require(isinstance(cell.get("representable"), bool),
            "matrix.%s.%s.representable 必须是布尔" % (shape, line_key))
    expected = cell.get("expected")
    require(expected in VOCAB, "matrix.%s.%s.expected 词表非法: %r" % (shape, line_key, expected))
    if expected == "na":
        require(cell["representable"] is False,
                "matrix.%s.%s: expected=na 必须 representable=false" % (shape, line_key))
        require(isinstance(cell.get("na_reason"), str) and cell["na_reason"].strip(),
                "matrix.%s.%s: expected=na 必须给 na_reason" % (shape, line_key))
    else:
        require(cell["representable"] is True,
                "matrix.%s.%s: expected!=na 必须 representable=true" % (shape, line_key))
        require("na_reason" not in cell,
                "matrix.%s.%s: representable=true 不得带 na_reason" % (shape, line_key))
    if expected == "ambiguous":
        readings = cell.get("ambiguous_readings")
        require(isinstance(readings, list) and len(readings) >= 2,
                "matrix.%s.%s: expected=ambiguous 必须 ≥2 条候选读法" % (shape, line_key))
        for r in readings:
            require(isinstance(r, dict) and isinstance(r.get("reading"), str)
                    and r["reading"].strip(),
                    "matrix.%s.%s: 候选读法 reading 非空" % (shape, line_key))
            check_cites(r.get("cites"), doc_map, "matrix.%s.%s.ambiguous_readings" % (shape, line_key), 1, 4)
    else:
        require("ambiguous_readings" not in cell,
                "matrix.%s.%s: 仅 expected=ambiguous 可带 ambiguous_readings" % (shape, line_key))
    check_cites(cell.get("cites"), doc_map, "matrix.%s.%s" % (shape, line_key), 1, 4)
    rec = cell.get("recorded_outcome")
    if rec is not None:
        require(isinstance(rec, dict) and set(rec.keys()) == {"doc", "line", "outcome"},
                "matrix.%s.%s.recorded_outcome 结构必须是 {doc,line,outcome}" % (shape, line_key))
        require(rec["doc"] in doc_map, "matrix.%s.%s.recorded_outcome.doc 未知" % (shape, line_key))
        require(isinstance(rec["line"], int) and rec["line"] >= 1,
                "matrix.%s.%s.recorded_outcome.line 非法" % (shape, line_key))
        require(isinstance(rec["outcome"], str) and rec["outcome"].strip(),
                "matrix.%s.%s.recorded_outcome.outcome 非空" % (shape, line_key))


def check_cites(cites, doc_map, where, lo, hi):
    require(isinstance(cites, list) and lo <= len(cites) <= hi,
            "%s.cites 必须是 %d..%d 条" % (where, lo, hi))
    for c in cites:
        require(isinstance(c, list) and len(c) == 2
                and isinstance(c[0], str) and isinstance(c[1], int) and c[1] >= 1,
                "%s.cites 每条必须是 [doc_id, 行号]" % where)
        require(c[0] in doc_map, "%s.cites 未知 doc_id: %r" % (where, c[0]))


def apply_ops(seed, ops, ctrl):
    cur = seed
    find_counts = {}
    for op in ops:
        require(isinstance(op, dict) and len(op) == 1, "controls.%s.ops 每步恰一个变换" % ctrl)
        kind = next(iter(op))
        require(kind in CONTROL_OPS_VOCAB, "controls.%s.ops 词汇非法: %r" % (ctrl, kind))
        arg = op[kind]
        if kind == "replace_exact":
            require(set(arg.keys()) == {"find", "with_"}, "controls.%s replace_exact 参数 {find,with_}" % ctrl)
            f = arg["find"].encode("ascii")
            w = arg["with_"].encode("ascii")
            n = cur.count(f)
            find_counts[f] = n
            require(n >= 1, "controls.%s find 在当前字节中不出现" % ctrl)
            cur = cur.replace(f, w)
        else:  # cut_at
            require(set(arg.keys()) == {"byte_offset"}, "controls.%s cut_at 参数 {byte_offset}" % ctrl)
            off = arg["byte_offset"]
            require(isinstance(off, int) and 0 <= off <= len(cur), "controls.%s byte_offset 越界" % ctrl)
            cur = cur[:off]
    return cur, find_counts


def check_controls(suite):
    controls = suite.get("controls")
    require(isinstance(controls, dict), "controls 必须是对象")
    require(tuple(sorted(controls.keys())) == CONTROL_IDS,
            "controls 必须恰含 %s" % (", ".join(CONTROL_IDS)))
    for cid in CONTROL_IDS:
        c = controls[cid]
        require(isinstance(c, dict), "controls.%s 必须是对象" % cid)
        for f in ("seed_b64", "ops", "artifact_sha256", "artifact_size",
                  "expected_adjudication", "detector_note"):
            require(f in c, "controls.%s 缺 %s" % (cid, f))
        try:
            seed = base64.b64decode(c["seed_b64"], validate=True)
        except Exception:
            raise Fail("controls.%s.seed_b64 非法 base64" % cid)
        require(len(seed) > 0, "controls.%s seed 非空" % cid)
        require(isinstance(c["ops"], list), "controls.%s.ops 必须是列表" % cid)
        artifact, _ = apply_ops(seed, c["ops"], cid)
        sha = hashlib.sha256(artifact).hexdigest()
        require(sha == c["artifact_sha256"],
                "controls.%s artifact sha256 不符（重放 %s ≠ 登记 %s）" % (cid, sha, c["artifact_sha256"]))
        require(len(artifact) == c["artifact_size"], "controls.%s artifact size 不符" % cid)
        require(isinstance(c["expected_adjudication"], str) and c["expected_adjudication"].strip(),
                "controls.%s expected_adjudication 非空" % cid)
        require(isinstance(c["detector_note"], str) and c["detector_note"].strip(),
                "controls.%s detector_note 非空" % cid)
        if cid == "X10":
            ops_re = [op["replace_exact"] for op in c["ops"] if "replace_exact" in op]
            require(ops_re, "controls.X10 须含 replace_exact 变换")
            f = ops_re[0]["find"].encode("ascii")
            w = ops_re[0]["with_"].encode("ascii")
            require(len(f) == len(w), "controls.X10 必须等长替换")
            require(seed.count(f) == 1, "controls.X10 find 在 seed 中须恰出现一次")
        if cid == "S2":
            require("cut_offset" in c and isinstance(c["cut_offset"], int), "controls.S2 须登记 cut_offset")
            off = c["cut_offset"]
            require(artifact == seed[:off], "controls.S2 artifact 必须等于 seed[:cut_offset]")
            require(seed[off - 1:off] == b"}", "controls.S2 截断点前须是行闭合 }")
            require(seed[off:off + 1] == b"\n", "controls.S2 截断点须在行尾 \\n 之前")
        else:
            require("cut_offset" not in c, "controls.%s 不得带 cut_offset" % cid)
        aids = c.get("assumption_ids")
        if aids is not None:
            require(isinstance(aids, list) and all(isinstance(a, str) and a for a in aids),
                    "controls.%s assumption_ids 必须是非空字符串列表" % cid)


def check_repo_cites(suite, repo_root):
    """§12 全量预查：每条 cite 落在对应文件的非空行上（含 ambiguous_readings）。"""
    doc_map = suite["doc_id_map"]
    targets = {}  # (doc_id -> set(lines))
    for shape in suite["shape_order"]:
        for lk in LINE_KEYS:
            cell = suite["matrix"][shape][lk]
            for c in cell["cites"]:
                targets.setdefault(c[0], set()).add(c[1])
            rec = cell.get("recorded_outcome")
            if rec:
                targets.setdefault(rec["doc"], set()).add(rec["line"])
            for r in cell.get("ambiguous_readings", []) or []:
                for c in r["cites"]:
                    targets.setdefault(c[0], set()).add(c[1])
    problems = []
    for doc_id in sorted(targets):
        path = repo_root / doc_map[doc_id]
        if not path.is_file():
            problems.append("%s: 文件不存在 %s" % (doc_id, doc_map[doc_id]))
            continue
        lines = path.read_bytes().split(b"\n")
        for ln in sorted(targets[doc_id]):
            if ln > len(lines) or not lines[ln - 1].strip():
                problems.append("%s: 行 %d 不存在或为空行" % (doc_id, ln))
    return problems


def full_check(suite, page_dir, fname, repo_root=None, leak_words=()):
    """返回问题列表（空=通过）；§11 门与 §12 预查全部执行。"""
    problems = []
    require(suite.get("schema") == SUITE_SCHEMA, "schema 必须是 %s" % SUITE_SCHEMA)
    require(isinstance(suite.get("pins_commit"), str) and len(suite["pins_commit"]) >= 40,
            "pins_commit 必须是 40+ 位提交标识")
    doc_map = suite.get("doc_id_map")
    require(isinstance(doc_map, dict) and doc_map
            and all(isinstance(k, str) and k and isinstance(v, str) and v for k, v in doc_map.items()),
            "doc_id_map 必须是非空 {id: 仓库相对路径}")
    order = suite.get("shape_order")
    require(isinstance(order, list) and order and len(set(order)) == len(order)
            and all(isinstance(s, str) and s for s in order), "shape_order 必须是无重复非空 id 列表")
    matrix = suite.get("matrix")
    require(isinstance(matrix, dict), "matrix 必须是对象")
    require(set(matrix.keys()) == set(order), "matrix 键必须与 shape_order 完全一致")
    for shape in order:
        require(tuple(sorted(matrix[shape].keys())) == tuple(sorted(LINE_KEYS)),
                "matrix.%s 必须恰含两条线键" % shape)
        for lk in LINE_KEYS:
            check_cell(shape, lk, matrix[shape][lk], doc_map)
    dispositions = suite.get("dispositions")
    require(isinstance(dispositions, dict) and isinstance(dispositions.get("D15r_note"), str)
            and dispositions["D15r_note"].strip() and isinstance(dispositions.get("D16r_note"), str)
            and dispositions["D16r_note"].strip(), "dispositions 必须含非空 D15r_note/D16r_note")
    div = suite.get("divergences_vs_recorded")
    require(isinstance(div, list), "divergences_vs_recorded 必须是列表")
    for d in div:
        require(isinstance(d, dict) and {"shape", "line", "derived", "recorded", "note"} <= set(d.keys()),
                "divergences_vs_recorded 每条须含 shape/line/derived/recorded/note")
    counts = suite.get("counts")
    require(isinstance(counts, dict), "counts 必须是对象")
    cells = 2 * len(order)
    recomputed = {
        "shapes": len(order),
        "cells": cells,
        "na_cells": sum(1 for s in order for lk in LINE_KEYS if not matrix[s][lk]["representable"]),
        "ambiguous_cells": sum(1 for s in order for lk in LINE_KEYS if matrix[s][lk]["expected"] == "ambiguous"),
        "divergences_vs_recorded": len(div),
    }
    for k in sorted(recomputed):
        require(counts.get(k) == recomputed[k],
                "counts.%s 与重算不符（登记 %r ≠ 重算 %r）" % (k, counts.get(k), recomputed[k]))
    require(suite.get("role") in ("author", "independent"), "role 必须是 author|independent")
    require(isinstance(suite.get("generated_at_utc"), str) and suite["generated_at_utc"].strip(),
            "generated_at_utc 非空")
    check_controls(suite)
    hits = gate_hits(suite, page_dir, fname, leak_words=leak_words)
    for path, name, word in hits:
        problems.append("GATE %s 命中 %s @ %s = %r" % (name, word, path, word[:40]))
    if repo_root is not None:
        problems.extend(check_repo_cites(suite, repo_root))
    return problems


# ---------- 自检 ----------

def mini_suite(bad=None):
    """内置最小好例；bad='gate' 注入私档路径词面，bad='vocab' 注入非法词表值。"""
    cell = {
        "representable": True,
        "expected": "unknown_preserve",
        "cites": [["spec", 21]],
        "recorded_outcome": {"doc": "spec", "line": 21, "outcome": "已试"},
    }
    if bad == "vocab":
        cell = dict(cell)
        cell["expected"] = "definitely_yes"
    if bad == "gate":
        cell = dict(cell)
        cell["na_reason_probe"] = "see /Users/demo/private-archive/loop-records/x.jsonl"
    doc_map = {"spec": "4-打分细则/Harness统一观测规范-2026-11-19/README.md"}
    controls = {}
    for cid in CONTROL_IDS:
        seed = ("seed-" + cid).encode("utf-8")
        artifact = seed
        entry = {
            "seed_b64": base64.b64encode(seed).decode("ascii"),
            "ops": [],
            "artifact_sha256": hashlib.sha256(artifact).hexdigest(),
            "artifact_size": len(artifact),
            "expected_adjudication": "unknown_preserve",
            "detector_note": "自检最小实例",
        }
        if cid == "X10":
            seed = b'seed-X10 {"v":100}'
            f, w = b'"v":100', b'"v":200'
            artifact = seed.replace(f, w)
            entry["seed_b64"] = base64.b64encode(seed).decode("ascii")
            entry["ops"] = [{"replace_exact": {"find": f.decode("ascii"), "with_": w.decode("ascii")}}]
            entry["artifact_sha256"] = hashlib.sha256(artifact).hexdigest()
            entry["artifact_size"] = len(artifact)
        if cid == "S2":
            seed = b'{"k":1}\n{"j":2}\n'
            off = seed.index(b"\n")
            entry["seed_b64"] = base64.b64encode(seed).decode("ascii")
            entry["ops"] = [{"cut_at": {"byte_offset": off}}]
            entry["artifact_sha256"] = hashlib.sha256(seed[:off]).hexdigest()
            entry["artifact_size"] = off
            entry["cut_offset"] = off
        controls[cid] = entry
    return {
        "schema": SUITE_SCHEMA,
        "pins_commit": "0" * 64,
        "generated_at_utc": "2026-12-01T00:00:00Z",
        "role": "author",
        "doc_id_map": doc_map,
        "shape_order": ["T1"],
        "matrix": {"T1": {lk: dict(cell) for lk in LINE_KEYS}},
        "dispositions": {"D15r_note": "自检", "D16r_note": "自检"},
        "controls": controls,
        "counts": {"shapes": 1, "cells": 2, "na_cells": 0, "ambiguous_cells": 0,
                   "divergences_vs_recorded": 0},
        "divergences_vs_recorded": [],
    }


def self_test():
    out = []
    ok = True
    good = mini_suite()
    problems = full_check(good, "selftest-page", "suite.json", repo_root=None)
    out.append("good-suite: %s" % ("PASS" if not problems else "FAIL %r" % problems))
    ok = ok and not problems
    for bad, label in (("gate", "bad-gate"), ("vocab", "bad-vocab")):
        caught = False
        problems = []
        try:
            problems = full_check(mini_suite(bad=bad), "selftest-page", "suite.json", repo_root=None)
        except Fail:
            caught = True
        if problems:
            caught = True
        out.append("%s: %s" % (label, "REJECTED" if caught else "NOT-CAUGHT"))
        ok = ok and caught
    for line in out:
        print(line)
    return ok


def main():
    ap = argparse.ArgumentParser(description="G6 joint ambiguity scan suite verifier")
    ap.add_argument("--suite", help="suite.json 路径")
    ap.add_argument("--repo", help="公开仓根目录（默认=本文件向上第 3 级）；用于 cites 行号预查")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--no-repo-check", action="store_true", help="跳过 cites 行号文件预查（自检/离线展示用）")
    ap.add_argument("--leak-words", help="泄漏词集私件（JSON 字符串数组；缺省找本目录 leak-words.local.json）")
    args = ap.parse_args()

    leak_words, leak_src = load_leak_words(args.leak_words)
    if leak_src is None:
        print("NOTE: 泄漏词集私件未提供（规范 §11 词集面降级不启用；静态词面照跑）。")
    else:
        print("leak-words: %s（%d 词）" % (leak_src, len(leak_words)))

    if args.self_test:
        sys.exit(0 if self_test() else 1)
    if not args.suite:
        ap.error("需要 --suite 或 --self-test")
    raw = Path(args.suite).read_bytes()
    suite = json.loads(raw.decode("utf-8"))
    page_dir = Path(args.suite).resolve().parent.name
    fname = Path(args.suite).name
    repo_root = None
    if args.repo:
        repo_root = Path(args.repo)
    elif not args.no_repo_check:
        repo_root = Path(__file__).resolve().parents[2]
    problems = full_check(suite, page_dir, fname, repo_root=repo_root, leak_words=leak_words)
    print("suite: %s" % Path(args.suite).name)
    print("gate+precheck+controls: %s" % ("PASS" if not problems else "FAIL"))
    for p in problems:
        print("  - %s" % p)
    sys.exit(0 if not problems else 1)


if __name__ == "__main__":
    main()
