#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""G6 收敛环 suite2 验证器（结局词表 v1 × 20 格）。

单文件纯标准库。检查：schema/pins/meta、20 格键集完备性、expected 词表、
rule∈{V2..V7} 且与 expected 相容（PLAN2 §5 映射）、cites 结构与行号落 pins
文件非空行（--repo）、counts 重算、§11 三形态门（泄漏词集经 --leak-words
本地私件参数化，缺省降级为静态词面并打印 NOTE）。--self-test 内置好例过门
与三类坏例必败。exit 0 通过 / 1 有问题 / 2 用法错误。
"""
import argparse
import json
import re
import subprocess
import sys
from pathlib import Path

SUITE_SCHEMA = "g6-conv-suite/1.0"
VOCAB = ("accept_flag", "ambiguous", "detect_different", "na", "reject", "unknown_preserve")
RULES = ("V2", "V3", "V4", "V5", "V6", "V7")
RULE_EXPECT = {"V2": {"unknown_preserve"}, "V3": {"accept_flag"}, "V5": {"detect_different"},
               "V7": {"accept_flag"}, "V4": {"ambiguous", "unknown_preserve"},
               "V6": None}  # V6 只约束 representable；expected 另由主规则给（此处须落 UP）
CONV_IDS = tuple(sorted([
    "D13@codex_native_responses", "D15r@codex_native_responses", "D15r@dsh_v4_chat",
    "D16r@codex_native_responses", "D16r@dsh_v4_chat", "D1@codex_native_responses",
    "D1@dsh_v4_chat", "D14@codex_native_responses", "D14@dsh_v4_chat", "D2@codex_native_responses",
    "D4@codex_native_responses", "X1@codex_native_responses", "X2@codex_native_responses",
    "X2@dsh_v4_chat", "X3@codex_native_responses", "X4@codex_native_responses",
    "X5@codex_native_responses", "X7@dsh_v4_chat", "X8@codex_native_responses",
    "X8@dsh_v4_chat",
]))
DOC_IDS = ("accept", "cases", "codex", "combo", "dual", "equiv", "gate", "numeric",
           "spec", "align", "dsh")

GATE_PATTERNS = (
    ("priv_id_literal", re.compile(r"m_[0-9A-Za-z]{6,}")),
    ("private_path_face", re.compile(r"(?:trace|agents|runs|loop-records)/")),
    ("private_path_face_dot", re.compile(r"\.sessions")),
    ("home_root", re.compile(r"/Users/")),
)


class Fail(Exception):
    pass


def require(cond, msg):
    if not cond:
        raise Fail(msg)


def load_leak_words(explicit):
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


def iter_strings(obj, path="$"):
    if isinstance(obj, str):
        yield path, obj
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from iter_strings(v, "%s[%d]" % (path, i))
    elif isinstance(obj, dict):
        for k in sorted(obj.keys()):
            yield from iter_strings(obj[k], "%s.%s" % (path, k))


def exemption_words(suite, page_dir, fname):
    words = set()
    for e in suite.get("gate_exemptions", []) or []:
        require(isinstance(e, dict) and isinstance(e.get("word"), str) and e["word"]
                and isinstance(e.get("reason"), str) and e["reason"].strip(),
                "gate_exemptions 条目需非空 word/reason")
        if e.get("page") == page_dir and e.get("file") == fname:
            words.add(e["word"])
    return words


def gate_hits(suite, page_dir, fname, leak_words=()):
    exempt = exemption_words(suite, page_dir, fname)
    hits = []
    for path, s in iter_strings(suite):
        for name, pat in GATE_PATTERNS:
            for m in pat.finditer(s):
                if m.group(0) not in exempt:
                    hits.append((path, name, m.group(0)))
        low = s.lower()
        for w in leak_words:
            if w.lower() in low and w not in exempt:
                hits.append((path, "leak_word", w))
    return hits


def check_repo_cites(suite, repo_root):
    problems = []
    for cid, cell in sorted(suite["matrix"].items()):
        entries = [("cites", c) for c in cell.get("cites", [])]
        ro = cell.get("recorded_outcome")
        if isinstance(ro, dict):
            entries.append(("recorded_outcome.doc", [ro.get("doc"), ro.get("line")]))
        for field, ent in entries:
            if not (isinstance(ent, list) and len(ent) == 2
                    and isinstance(ent[0], str) and ent[0] in DOC_IDS
                    and isinstance(ent[1], int) and ent[1] >= 1):
                problems.append("%s.%s 引用结构非法: %r" % (cid, field, ent))
                continue
            rel = suite["doc_id_map"][ent[0]]
            f = Path(repo_root) / rel
            if not f.exists():
                problems.append("%s.%s 引用文件缺失: %s" % (cid, field, rel))
                continue
            lines = f.read_text(encoding="utf-8").splitlines()
            if ent[1] > len(lines) or not lines[ent[1] - 1].strip():
                problems.append("%s.%s 行号 %d 不在非空行（%s 共 %d 行）"
                                % (cid, field, ent[1], rel, len(lines)))
    return problems


def check_cell(cid, cell, doc_map):
    require(isinstance(cell, dict), "%s 必须是对象" % cid)
    require(cell.get("expected") in VOCAB and cell["expected"] != "reject",
            "%s.expected 非法: %r" % (cid, cell.get("expected")))
    require(isinstance(cell.get("representable"), bool), "%s.representable 必须布尔" % cid)
    if not cell["representable"]:
        require(isinstance(cell.get("na_reason"), str) and cell["na_reason"].strip(),
                "%s 非同构格必须给 na_reason" % cid)
    rule = cell.get("rule")
    require(rule in RULES, "%s.rule 非法: %r" % (cid, rule))
    allowed = RULE_EXPECT[rule]
    if rule == "V6":
        require(cell["expected"] == "unknown_preserve",
                "%s V6 主规则下 expected 须落 unknown_preserve" % cid)
    else:
        require(cell["expected"] in allowed,
                "%s rule=%s 与 expected=%s 不相容" % (cid, rule, cell["expected"]))
    cites = cell.get("cites")
    require(isinstance(cites, list) and 1 <= len(cites) <= 4, "%s.cites 须 1–4 条" % cid)
    for c in cites:
        require(isinstance(c, list) and len(c) == 2 and c[0] in doc_map
                and isinstance(c[1], int) and c[1] >= 1, "%s.cites 条目非法: %r" % (cid, c))
    require(isinstance(cell.get("note"), str) and cell["note"].strip(), "%s.note 须非空" % cid)
    require(isinstance(cell.get("shape"), str) and cell["shape"] == cid.split("@")[0],
            "%s.shape 不符" % cid)
    require(isinstance(cell.get("line_key"), str) and cell["line_key"] == cid.split("@", 1)[1],
            "%s.line_key 不符" % cid)
    ro = cell.get("recorded_outcome")
    if ro is not None:
        require(isinstance(ro, dict) and isinstance(ro.get("doc"), str) and ro["doc"] in doc_map
                and isinstance(ro.get("line"), int) and ro["line"] >= 1
                and isinstance(ro.get("outcome"), str) and ro["outcome"].strip(),
                "%s.recorded_outcome 结构非法" % cid)


def full_check(suite, page_dir, fname, repo_root=None, leak_words=(), expect_ids=CONV_IDS):
    problems = []
    require(suite.get("schema") == SUITE_SCHEMA, "schema 必须是 %s" % SUITE_SCHEMA)
    pc = suite.get("meta", {}).get("pins_commit")
    require(isinstance(pc, str) and len(pc) >= 40, "meta.pins_commit 须 40+ 位")
    require(suite.get("meta", {}).get("plan") == "PLAN2-v1.0", "meta.plan 须 PLAN2-v1.0")
    require(suite.get("meta", {}).get("role") in ("author", "independent"),
            "meta.role 须 author|independent")
    require(isinstance(suite.get("meta", {}).get("generated_at_utc"), str)
            and suite["meta"]["generated_at_utc"].strip(), "meta.generated_at_utc 非空")
    dm = suite.get("doc_id_map")
    require(isinstance(dm, dict) and all(k in DOC_IDS for k in dm) and len(dm) == len(DOC_IDS),
            "doc_id_map 须覆盖 11 个固定 id")
    matrix = suite.get("matrix")
    require(isinstance(matrix, dict), "matrix 必须是对象")
    keys = set(matrix)
    require(keys == set(expect_ids),
            "matrix 键集不符；多 %s 少 %s" % (sorted(keys - set(expect_ids)),
                                              sorted(set(expect_ids) - keys)))
    order = suite.get("shape_order")
    require(isinstance(order, list) and sorted(order) == sorted(expect_ids),
            "shape_order 须与格集一致")
    for cid in expect_ids:
        check_cell(cid, matrix[cid], dm)
    counts = suite.get("counts", {})
    by_rule, by_exp = {}, {}
    for cid in expect_ids:
        c = matrix[cid]
        by_rule[c["rule"]] = by_rule.get(c["rule"], 0) + 1
        by_exp[c["expected"]] = by_exp.get(c["expected"], 0) + 1
    require(counts.get("cells") == len(expect_ids), "counts.cells 与格数不符")
    require(counts.get("by_rule") == by_rule, "counts.by_rule 与重算不符")
    require(counts.get("by_expected") == by_exp, "counts.by_expected 与重算不符")
    hits = gate_hits(suite, page_dir, fname, leak_words=leak_words)
    for path, name, word in hits:
        problems.append("GATE %s 命中 %s @ %s = %r" % (name, word, path, word[:40]))
    if repo_root is not None:
        problems.extend(check_repo_cites(suite, repo_root))
    return problems


def mini_suite(bad=None):
    good = {
        "counts": {"by_expected": {"unknown_preserve": 1}, "by_rule": {"V2": 1}, "cells": 1},
        "doc_id_map": {d: "README.md" for d in DOC_IDS},
        "matrix": {"D2@codex_native_responses": {
            "cites": [["codex", 1]], "expected": "unknown_preserve", "line_key": "codex_native_responses",
            "note": "mini", "representable": True, "rule": "V2", "shape": "D2"}},
        "meta": {"generated_at_utc": "2026-12-01T00:00:00Z", "plan": "PLAN2-v1.0",
                 "pins_commit": "a" * 40, "role": "author"},
        "schema": SUITE_SCHEMA,
        "shape_order": ["D2@codex_native_responses"],
    }
    if bad == "missing":
        del good["matrix"]["D2@codex_native_responses"]
        good["shape_order"] = []
        good["counts"] = {"by_expected": {}, "by_rule": {}, "cells": 20}
    elif bad == "vocab":
        good["matrix"]["D2@codex_native_responses"]["expected"] = "definitely_yes"
    elif bad == "gate":
        good["matrix"]["D2@codex_native_responses"]["note"] = "see /Users/demo/private-archive/loop-records/x.jsonl"
    return good


def self_test():
    ok = True
    out = []
    for label, suite, want in [
        ("good-suite", mini_suite(), True),
        ("bad-missing", mini_suite("missing"), False),
        ("bad-vocab", mini_suite("vocab"), False),
        ("bad-gate", mini_suite("gate"), False),
    ]:
        try:
            problems = full_check(suite, "selftest-page", "suite2.json", repo_root=None,
                                  expect_ids=("D2@codex_native_responses",))
            got = not problems
            detail = ""
        except Fail as exc:
            got, detail = False, "Fail: %s" % exc
        line = "%s: %s%s" % (label, "PASS" if got == want else "FAIL", detail)
        out.append(line)
        ok = ok and (got == want)
    for line in out:
        print(line)
    return ok


def main():
    ap = argparse.ArgumentParser(description="G6 convergence suite2 verifier")
    ap.add_argument("--suite")
    ap.add_argument("--repo", help="公开仓根目录；用于 cites 行号预查")
    ap.add_argument("--self-test", action="store_true")
    ap.add_argument("--no-repo-check", action="store_true")
    ap.add_argument("--leak-words", help="泄漏词集私件（JSON 数组）")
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
    suite = json.loads(Path(args.suite).read_bytes().decode("utf-8"))
    page_dir = Path(args.suite).resolve().parent.name
    fname = Path(args.suite).name
    repo_root = None
    if args.repo:
        repo_root = Path(args.repo)
    elif not args.no_repo_check:
        repo_root = Path(__file__).resolve().parents[2]
    problems = full_check(suite, page_dir, fname, repo_root=repo_root, leak_words=leak_words)
    print("suite2: %s" % fname)
    print("gate+precheck: %s" % ("PASS" if not problems else "FAIL"))
    for p in problems:
        print("  - %s" % p)
    sys.exit(0 if not problems else 1)


if __name__ == "__main__":
    main()
