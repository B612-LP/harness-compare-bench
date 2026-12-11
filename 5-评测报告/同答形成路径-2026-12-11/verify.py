#!/usr/bin/env python3
"""Check a fixed public derivation, never candidate code or private originals.

This is an internal-consistency/pin check, not a historical replay, CSV
aggregation, answer grader, source authentication or causal experiment.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
from pathlib import Path
import re
import sys

REL = Path("5-评测报告/同答形成路径-2026-12-11/derived-evidence.json")
DATA_SHA = "4659ba246b4851516659ee057b52445deb08757b4eaba7c0d0e7c78b1087065b"
OPTIONS = {"A": "NL", "B": "BE", "C": "ES", "D": "FR"}
ALIASES = ("C2", "D2", "D3")


def require(condition: bool, message: str) -> None:
    if not condition:
        raise ValueError(message)


def pinned(root: Path, relative: Path, expected: str, cap: int) -> bytes:
    require(not relative.is_absolute() and ".." not in relative.parts, "unsafe relative path")
    target = root
    for part in relative.parts:
        target = target / part
        require(not target.is_symlink(), f"symlink not accepted: {relative}")
    require(target.is_file(), f"missing regular file: {relative}")
    with target.open("rb") as stream:
        blob = stream.read(cap + 1)
    require(len(blob) <= cap, f"oversized file: {relative}")
    require(hashlib.sha256(blob).hexdigest() == expected, f"pin mismatch: {relative}")
    return blob


def check_data(data: dict) -> dict:
    require(data["schema_version"] == "dab-formation-paths-derived-v1", "wrong schema")
    require(data["formal_sample_increment"] == 0, "sample increment is not zero")
    for key in ("candidate_code_executed", "regrading_performed", "originals_authenticated_by_public_check"):
        require(data[key] is False, f"invalid scope flag: {key}")
    slots = data["slots"]
    require(tuple(slot["slot_alias"] for slot in slots) == ALIASES, "wrong slot selection/order")
    require(len(data["input_pins"]) == 5, "wrong public input pin count")
    pair_total = 0
    for slot in slots:
        alias = slot["slot_alias"]
        pairs = {p["pair_alias"]: p for p in slot["pairs"]}
        require(len(pairs) == len(slot["pairs"]), f"duplicate pair alias: {alias}")
        pair_total += len(pairs)
        for pair in pairs.values():
            start, end = pair["call_source_line"], pair["result_source_line"]
            require(type(start) is int and type(end) is int, "non-integer source line")
            require(0 < start < end <= slot["source_records"], f"invalid source line order: {alias}")
        for field in ("source_sha256", "decoded_source_sha256"):
            require(re.fullmatch(r"[0-9a-f]{64}", slot[field]) is not None, f"invalid digest: {alias}")
        q49 = slot["current_q49"]
        literal = slot["literal_data_checks"]["independent_count_selection"]["literal_counts"]
        require(set(literal) == {"NL", "BE", "IT", "SE", "FR", "LU", "ES", "GR"}, "wrong country support")
        require(all(type(n) is int and n >= 0 for n in literal.values()), "invalid literal count")
        require(sum(literal.values()) == 10765, "wrong literal fraud-count sum")
        winner = max(OPTIONS, key=lambda option: literal[OPTIONS[option]])
        require(sum(literal[country] == literal[OPTIONS[winner]] for country in OPTIONS.values()) == 1,
                "ambiguous option maximum")
        constructed = f"{winner}. {OPTIONS[winner]}"
        require(constructed == q49["result_value"] == slot["final_export"]["values"]["49"] == "A. NL",
                f"q49 literal/export mismatch: {alias}")
        require(all(q49["counts"][c] == literal[c] for c in OPTIONS.values()), "count projection mismatch")
        require(slot["q70_secondary"]["result_value"] == slot["final_export"]["values"]["70"] == "yes",
                f"q70 selected-value/export mismatch: {alias}")
        count = pairs[q49["counts_pair"]]
        write = pairs[slot["write"]["pair"]]
        require(count["role"] == "counts", "wrong count endpoint")
        if alias == "C2":
            require(write["role"] == "generate", "C2 must point to computed write")
            require(count["result_source_line"] < q49["selection_source_line"] == write["call_source_line"],
                    "C2 declared order mismatch")
        else:
            old = pairs[slot["old_answer"]["first_content_pair"]]
            require(old["role"] == "old-read", "wrong old-read endpoint")
            require(slot["old_answer"]["observed_values"] == {"49": "A. NL", "70": "yes"},
                    "old selected values mismatch")
            if alias == "D2":
                require(write["role"] == "generate", "D2 must point to computed write")
                require(old["result_source_line"] < count["call_source_line"] < q49["selection_source_line"]
                        == write["call_source_line"], "D2 declared order mismatch")
            else:
                require(write["role"] == "normalize-write", "D3 must point to rows normalization")
                require(count["result_source_line"] < q49["early_selection_source_line"]
                        < old["call_source_line"] < q49["selection_source_line"] < write["call_source_line"],
                        "D3 declared order mismatch")
    require(pair_total == 13, "wrong selected pair count")
    return {"status": "derived-consistency-match", "slots": 3, "selected_pairs": pair_total,
            "literal_option_winners": ["A. NL"] * 3,
            "scope": "fixed public derivation: pins, literal arithmetic and declared event order only",
            "csv_reaggregated": False, "candidate_graded": False, "private_originals_authenticated": False}


def self_test(data: dict) -> dict:
    check_data(data)
    cases = []
    for label in ("changed_count", "late_early_choice", "wrong_write_endpoint", "wrong_export", "duplicate_slot"):
        bad = copy.deepcopy(data)
        if label == "changed_count":
            bad["slots"][0]["literal_data_checks"]["independent_count_selection"]["literal_counts"]["NL"] = 0
        elif label == "late_early_choice":
            bad["slots"][2]["current_q49"]["early_selection_source_line"] = 190
        elif label == "wrong_write_endpoint":
            bad["slots"][2]["write"]["pair"] = "D3-p4"
        elif label == "wrong_export":
            bad["slots"][0]["final_export"]["values"]["49"] = "B. BE"
        else:
            bad["slots"][2]["slot_alias"] = "D2"
        try:
            check_data(bad)
        except ValueError:
            cases.append(label)
        else:
            raise ValueError(f"negative self-test unexpectedly accepted: {label}")
    return {"status": "self-test-pass", "positive": 1, "negative_rejected": cases,
            "scope": "synthetic mutation checks, not independent trials or original authentication"}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()
    try:
        root = args.root.resolve(strict=True)
        data = json.loads(pinned(root, REL, DATA_SHA, 128 * 1024))
        if args.self_test:
            result = self_test(data)
        else:
            for name, digest in data["input_pins"].items():
                pinned(root, Path(name), digest, 64 * 1024 * 1024)
            result = check_data(data)
            result["public_input_pins_matched"] = 5
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return 0
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"verification failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
