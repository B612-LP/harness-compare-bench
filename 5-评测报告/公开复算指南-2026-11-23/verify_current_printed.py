#!/usr/bin/env python3
"""Compare a named report's §3 numeric fields with fixed public score receipts."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import unicodedata
from collections import Counter
from decimal import Decimal
from fractions import Fraction

BASE = "7b90fd1ce4ce6a6823055216552515bc9a118ce5"
LEDGER = "5-评测报告/证据口径-2026-11-03/source-ledger.public-derived.json"
LEDGER_OID = "d4c3ce319d5c6adbb8f803fe7324b5d9006d37c9"
LEDGER_SHA = "9784e714cd0134cece788fb3d67b080820dcbc0b95be29761123ab623deea420"
MAX_REPORT = 2 * 1024 * 1024
CASES = {
    "bird-ca-schools-15": 15, "dabstep-payments-10": 10,
    "exercism-py-6": 6, "lcb-recent-hard-4": 4, "tb-cargo-plan": 27,
}
TRACKS = (
    ("A_same_model", "### 3.1 A：Codex / DSH CLI", ("Codex", "DSH"), ("codex", "dsh")),
    ("B_native", "### 3.2 B：元宝专家模式 / 豆包办公（默认模型封闭）",
     ("元宝专家模式", "豆包办公"), ("yuanbao", "doubao")),
    ("W_gateway", "### 3.3 W：WorkBuddy 网关整体产品",
     ("weighted（通过/总项）", "headline"), ("workbuddy",)),
)
HEX40 = re.compile(r"[0-9a-f]{40}\Z")
HEX64 = re.compile(r"[0-9a-f]{64}\Z")
WEIGHT = re.compile(r"([0-9]{1,3}\.[0-9]{2})(?:[ \t]*(?:\(([0-9]+/[0-9]+)\)|（([0-9]+/[0-9]+)）))?\Z")
FRACTION = re.compile(r"([0-9]+)/([0-9]+)\Z")
SECTION = "## 3. 正式成绩：25 格，均 n=1"


class Invalid(Exception):
    def __init__(self, category, detail):
        self.category, self.detail = category, detail
        super().__init__(f"{category}: {detail}")


def require(ok, category, detail):
    if not ok:
        raise Invalid(category, detail)


def pairs_without_duplicates(pairs):
    result = {}
    for key, val in pairs:
        require(key not in result, "evidence-binding", "duplicate JSON member")
        result[key] = val
    return result


def read_json(raw):
    def reject_constant(_):
        raise Invalid("evidence-binding", "non-finite JSON number")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=pairs_without_duplicates,
                      parse_float=Decimal, parse_constant=reject_constant)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def local_git(root):
    exe = shutil.which("git")
    require(exe is not None, "evidence-unavailable", "Git is required")
    env = {"PATH": os.defpath, "LC_ALL": "C", "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_CONFIG_GLOBAL": os.devnull, "GIT_NO_LAZY_FETCH": "1",
           "GIT_ALLOW_PROTOCOL": "", "GIT_OPTIONAL_LOCKS": "0",
           "GIT_TERMINAL_PROMPT": "0"}

    def run(*args):
        try:
            p = subprocess.run([exe, "--no-replace-objects", "-C", str(root), *args],
                               capture_output=True, env=env, check=False, timeout=15)
        except (OSError, subprocess.TimeoutExpired):
            raise Invalid("evidence-unavailable", "local Git read failed") from None
        require(p.returncode == 0, "evidence-unavailable", "required local Git object or checkout unavailable")
        return p.stdout

    try:
        top = Path(os.fsdecode(run("rev-parse", "--show-toplevel").removesuffix(b"\n"))).resolve(strict=True)
    except (OSError, ValueError):
        raise Invalid("evidence-unavailable", "invalid Git checkout root") from None
    require(top == root, "evidence-unavailable", "use the checkout root")
    return run


def pinned_reader(run):
    def get(path, sha, allowed_prefix, allowed_suffix, expected_oid=None):
        require(type(path) is str and path.startswith(allowed_prefix) and path.endswith(allowed_suffix)
                and all(s not in {"", ".", ".."} for s in path.split("/"))
                and not any(ord(c) < 32 for c in path)
                and type(sha) is str and HEX64.fullmatch(sha),
                "evidence-binding", "invalid source reference")
        oid = run("rev-parse", "--verify", f"{BASE}:{path}").decode("ascii").strip()
        require(HEX40.fullmatch(oid) and (expected_oid is None or expected_oid == oid),
                "evidence-binding", "Git path does not name the pinned object")
        require(run("cat-file", "-t", oid) == b"blob\n", "evidence-binding", "not a Git blob")
        raw = run("cat-file", "blob", oid)
        require(digest(raw) == sha, "evidence-binding", "source digest differs")
        return read_json(raw)
    return get


def score_tuple(s, case):
    e, p, a, h = (s[k] for k in ("earned", "possible", "assessed", "reward"))
    require(all(type(x) is int for x in (e, p, a, h)) and 0 <= e <= a == p == CASES[case]
            and h in (0, 1) and type(s["reported"]) is Decimal and s["reported"].is_finite(),
            "evidence-binding", "invalid score fields")
    digits = -s["reported"].as_tuple().exponent
    require(0 <= digits <= 12, "evidence-binding", "unsupported receipt decimal precision")
    units = 10**digits
    require(Fraction(s["reported"]) == Fraction(round(Fraction(100 * e * units, p)), units),
            "evidence-binding", "receipt percentage inconsistent at recorded precision")
    return e, p, h


def scores_from_objects(get):
    ledger = get(LEDGER, LEDGER_SHA, "5-评测报告/", ".public-derived.json", LEDGER_OID)
    rows, attempts = ledger["formal"], ledger["all_formal_attempts"]
    require(type(rows) is list and len(rows) == 25 and type(attempts) is list and len(attempts) == 30,
            "evidence-binding", "formal or attempt count differs")
    by_attempt = {r["event_id"]: r for r in attempts}
    require(len(by_attempt) == 30 and Counter(r["admitted"] for r in attempts) == {True: 25, False: 5}
            and all(type(r["admitted"]) is bool for r in attempts),
            "evidence-binding", "attempt partition differs")
    scores, members, sources, path_hashes, statuses = {}, {}, set(), {}, Counter()
    expected = {(t, p, c) for t, _, _, products in TRACKS for p in products for c in CASES}
    for row in rows:
        track, product, case = (row[k] for k in ("track", "product", "case"))
        key, event = (track, product, case), row["event_id"]
        require(key in expected and key not in scores and row == by_attempt.get(event)
                and row["admitted"] is True and row["final_adjudication"]["value"] == "valid",
                "evidence-binding", "formal slot, attempt or admission mismatch")
        table = row["admission_source"]
        t_path, t_sha = table["path"], table["sha256"]
        require(table["pointer"] == f"/groups/{track}" and table["status"] == "present"
                and path_hashes.setdefault(t_path, t_sha) == t_sha,
                "evidence-binding", "membership pointer or digest mismatch")
        if t_path not in members:
            groups = get(t_path, t_sha, "5-评测报告/可信冻结-", "/official-main-table.json")["groups"]
            require(type(groups) is dict and set(groups) <= {t for t, *_ in TRACKS},
                    "evidence-binding", "unexpected membership track")
            for values in groups.values():
                require(type(values) is list and all(type(x) is str for x in values)
                        and len(values) == len(set(values)), "evidence-binding", "invalid membership list")
            members[t_path] = (groups, set())
        group, seen = members[t_path]
        require(event in group.get(track, ()) and (track, event) not in seen,
                "evidence-binding", "missing or repeated frozen member")
        seen.add((track, event))
        refs = row["score_source_refs"]
        require(type(refs) is list and len(refs) == 1, "evidence-binding", "score source is not unique")
        ref = refs[0]
        require(ref["pointer"] == "/score" and ref["status"] == "present" and ref["path"] not in sources,
                "evidence-binding", "score source pointer or uniqueness mismatch")
        sources.add(ref["path"])
        receipt = get(ref["path"], ref["sha256"], "3-表现现场/", "/score-receipt.json")
        if track == "A_same_model":
            require(all(receipt[k] == row[k] for k in ("product", "case", "run_id")),
                    "evidence-binding", "receipt envelope does not match formal slot")
        s = receipt["score"]
        scores[key] = score_tuple(s, case)
        require(scores[key] == score_tuple(row["score"], case) and s == row["score"],
                "evidence-binding", "score object differs from ledger")
        statuses[row["verification_status"]] += 1
    require(set(scores) == expected and len(members) == 6 and len(sources) == 25 and
            all(seen == {(k, i) for k, ids in group.items() for i in ids} for group, seen in members.values()),
            "evidence-binding", "formal slots and frozen membership are not a bijection")
    require(statuses == {"incomplete": 5, "available_source_pins_match_not_full_historical_verify": 20},
            "evidence-binding", "historic limitations not as anchored")
    return scores, dict(sorted(statuses.items()))


def report_bytes(root, given):
    try:
        path = Path(given)
        if not path.is_absolute():
            path = root / path
        relative = path.relative_to(root)
        require(relative.parts and ".." not in relative.parts, "report-input", "report must be in checkout")
        current = root
        for i, part in enumerate(relative.parts):
            current /= part
            mode = current.lstat().st_mode
            require(not stat.S_ISLNK(mode) and (stat.S_ISDIR(mode) if i + 1 < len(relative.parts) else stat.S_ISREG(mode)),
                    "report-input", "report requires ordinary non-symlink file and directories")
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
        with os.fdopen(os.open(current, flags), "rb") as stream:
            require(stat.S_ISREG(os.fstat(stream.fileno()).st_mode), "report-input", "not an ordinary file")
            raw = stream.read(MAX_REPORT + 1)
        require(0 < len(raw) <= MAX_REPORT, "report-input", "empty or over-size report")
        return raw
    except (OSError, ValueError, RuntimeError):
        raise Invalid("report-input", "cannot read report inside checkout") from None


def cells(line):
    require(line.startswith("|") and line.endswith("|") and line.count("|") == 5,
            "report-template", "expected a plain table line with four cells")
    return tuple(x.strip(" \t") for x in line[1:-1].split("|"))


def displayed_pair(text):
    m = FRACTION.fullmatch(text)
    require(m is not None and all(len(x) <= 2 for x in m.groups()), "report-template", "invalid displayed fraction")
    return int(m[1]), int(m[2])


def cents(exact):
    n = round(exact * 100)
    return f"{n // 100}.{n % 100:02d}"


def score_display(raw, expected):
    try:
        text = raw.decode("utf-8").replace("\r\n", "\n")
    except UnicodeDecodeError:
        raise Invalid("report-template", "report is not UTF-8") from None
    lines = text.split("\n")
    begin = [i for i, v in enumerate(lines) if re.match(r"^ {0,3}##[ \t]+3\.", v)]
    bounds = [i for i, v in enumerate(lines) if re.match(r"^ {0,3}##[ \t]+4\.", v)]
    require(len(begin) == len(bounds) == 1 and begin[0] < bounds[0] and lines[begin[0]] == SECTION,
            "report-template", "§3/§4 boundary missing or ambiguous")
    lo, hi = begin[0], bounds[0]
    # Check a deliberately narrow source template, not arbitrary Markdown rendering.
    prefix = lines[:hi + 1]
    require(not any(re.match(r"^[ \t]*(?:`{3,}|~{3,}|<)", v) or "<!--" in v or "-->" in v
                    or (v.strip(" \t") and re.match(r"^(?: {4}| {0,3}\t)", v)) for v in prefix),
            "report-template", "unsupported wrapper, comments or indented block before end of scores")
    require(not any(c != "\t" and unicodedata.category(c).startswith("C") for v in prefix for c in v),
            "report-template", "control or invisible character before end of scores")
    body = lines[lo + 1:hi]
    boundaries = [i for i, v in enumerate(body) if re.match(r"^### 3\.", v)]
    require([body[i] for i in boundaries] == [t[1] for t in TRACKS],
            "report-template", "expected three known score headings")
    require(not any("|" in line for line in body[:boundaries[0]]),
            "report-template", "table cells before first score heading")
    boundaries.append(len(body))
    counts, summaries = Counter(), {}
    for (track, _, headings, products), start, end in zip(TRACKS, boundaries, boundaries[1:]):
        part = body[start + 1:end]
        at = [i for i, v in enumerate(part) if "|" in v]
        require(len(at) == 8 and at == list(range(at[0], at[0] + 8)),
                "report-template", "expected one unbroken eight-line score table per track")
        require(at[0] > 0 and not part[at[0] - 1].strip(" \t") and at[-1] + 1 < len(part)
                and not part[at[-1] + 1].strip(" \t"),
                "report-template", "score table needs blank lines before and after")
        table = [cells(part[i]) for i in at]
        require(table[0] == ("用例", *headings, "得分理由") and all(re.fullmatch(r":?---+:?", x) for x in table[1]),
                "report-template", "unrecognized table header or divider")
        per_case = {row[0]: row[1:] for row in table[2:-1]}
        require(set(per_case) == set(CASES), "report-template", "unknown, missing or repeated case")
        for case, (left, right, _) in per_case.items():
            for col, product in enumerate(products):
                key = f"{product}/{case}"
                e, p, h = expected[(track, product, case)]
                m = WEIGHT.fullmatch((left, right)[col])
                require(m is not None, "report-template", f"unrecognized weighted field at {key}")
                require(m[1] == cents(Fraction(100 * e, p)), "report-mismatch", f"weighted at {key}")
                counts["weighted"] += 1
                ratio = m[2] or m[3]
                has_ratio = track != "A_same_model" or case in {"bird-ca-schools-15", "tb-cargo-plan"}
                require((ratio is not None) == has_ratio, "report-template", f"fraction presence at {key}")
                if ratio is not None:
                    require(displayed_pair(ratio) == (e, p), "report-mismatch", f"fraction at {key}")
                    counts["fraction"] += 1
                counts["unprinted_fraction"] += not has_ratio
                if track == "W_gateway":
                    require(right in ("0", "1"), "report-template", f"invalid reward at {key}")
                    require(int(right) == h, "report-mismatch", f"reward at {key}")
                    counts["reward"] += 1
                else:
                    counts["unprinted_reward"] += 1
        label, left, right, _ = table[-1]
        if track == "A_same_model":
            require(label == "**weighted 总分 / 达标题数**", "report-template", "expected A summary label")
        else:
            require(label == "**达标题数**" and (track != "W_gateway" or left == ""),
                    "report-template", "unexpected B or W summary label or total")
        for col, product in enumerate(products):
            values = [expected[(track, product, case)] for case in CASES]
            passed = sum(v[2] for v in values)
            want = f"{passed}/{len(CASES)}"
            actual = (left, right)[1 if track == "W_gateway" else col]
            summaries[product] = {"passes": passed, "cases": len(CASES), "weighted_total": None}
            if track == "A_same_model":
                m = re.fullmatch(r"\*\*([0-9]{1,3}\.[0-9]{2})[ \t]+/[ \t]+([0-9]+/[0-9]+)\*\*", actual)
                require(m is not None, "report-template", "unrecognized A summary format")
                total = cents(sum(Fraction(100 * e, p) for e, p, _ in values))
                require(m[1] == total, "report-mismatch", f"weighted total for {product}")
                require(m[2] == want, "report-mismatch", f"headlines for {product}")
                summaries[product]["weighted_total"] = total
                counts["total"] += 1
            else:
                m = re.fullmatch(r"\*\*([0-9]+/[0-9]+)\*\*", actual)
                require(m is not None, "report-template", "unrecognized B or W summary format")
                require(m[1] == want, "report-mismatch", f"headlines for {product}")
                counts["unprinted_total"] += 1
            counts["headline"] += 1
    return dict(sorted(counts.items())), summaries


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--root", required=True, help="local checkout root, no fetch")
    cli.add_argument("--report", required=True, help="ordinary file relative to root or absolute within root")
    args = cli.parse_args(argv)
    report_sha = None
    try:
        try:
            root = Path(args.root).resolve(strict=True)
        except (OSError, ValueError, RuntimeError):
            raise Invalid("evidence-unavailable", "checkout root unavailable") from None
        raw = report_bytes(root, args.report)
        report_sha = digest(raw)
        try:
            expected, historical = scores_from_objects(pinned_reader(local_git(root)))
        except (UnicodeError, KeyError, IndexError, TypeError, ValueError, ArithmeticError):
            raise Invalid("evidence-binding", "unexpected source schema") from None
        counts, summaries = score_display(raw, expected)
        result = {"status": "printed-fields-match", "evidence_commit": BASE, "report_sha256": report_sha,
                  "formal_slots": len(expected), "fields": counts, "products": summaries,
                  "historic_evidence": historical,
                  "scope": "numeric display only; not historical replay, score reasons or source authenticity"}
    except Invalid as exc:
        suffix = f"; report_sha256={report_sha}" if report_sha else ""
        print(f"{exc}{suffix}", file=sys.stderr)
        return {"evidence-unavailable": 2, "evidence-binding": 2, "report-input": 3,
                "report-template": 3, "report-mismatch": 4}[exc.category]
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
