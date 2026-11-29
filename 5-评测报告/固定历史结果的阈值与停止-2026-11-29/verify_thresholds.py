#!/usr/bin/env python3
"""Read pinned public scores locally; no writes, historical code, or fetches."""

import argparse
from collections import Counter
from decimal import Decimal
from fractions import Fraction as F
import hashlib
from itertools import product
import json
import os
from pathlib import Path
import subprocess
import sys

COMMIT = "dd5a12f651527923a412f6727d5d2f9c22457026"
REPEAT = "5-评测报告/可重复性-n3-2026-10-29/"
PINS = {
    "r1": (REPEAT + "verify-matrix-selftest-r1030.json",
           "c81c490ce041e259733214209ea4ef61dc226406",
           "31534cec32ffdda781f2ea2127acd1b015eb6f8e06eabfde7aab5bdf89f7d09c"),
    "r23": (REPEAT + "verify-matrix-r1031-n3.json",
            "8de594f3b743a85b6b9bfd4f723e1495ee5066ef",
            "2bdac21d038ab5827c2aff006c06bba539bd18a91a7ea899f2c6797066999e12"),
    "frozen": ("5-评测报告/可信冻结-2026-10-29-v2/official-main-table.json",
               "6dce19eb343c1829b4ac9a8407774666fcf9de0b",
               "cc6fd8a42627ed81680ae3f180516a54f0061a28a688615deabe317da9dac043"),
}
TASKS = {
    "bird-ca-schools-15": ("Bird", 15), "dabstep-payments-10": ("Dabstep", 10),
    "exercism-py-6": ("Exercism", 6), "lcb-recent-hard-4": ("LCB", 4),
    "tb-cargo-plan": ("Cargo", 27),
}
PRODUCTS = ("codex", "dsh")
O, I = F(0), F(1)


class Invalid(ValueError):
    pass


def require(ok, why):
    if not ok:
        raise Invalid(why)


def unique_mapping(pairs):
    result = dict(pairs)
    require(len(result) == len(pairs), "duplicate JSON object key")
    return result


def bad_number(_):
    raise Invalid("non-finite JSON number")


def git(repo, *args):
    # The blobs must exist locally. Suppress stderr: it may contain local paths.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0",
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    cmd = ["git", "--no-pager", "--no-replace-objects", "-c", "protocol.allow=never",
           "-C", str(repo), *args]
    return subprocess.run(cmd, env=env, check=True, capture_output=True, timeout=10).stdout


def pinned(repo, name):
    path, oid, digest = PINS[name]
    got = git(repo, "rev-parse", "--verify", "--end-of-options", f"{COMMIT}:{path}")
    require(got.strip() == oid.encode("ascii"), f"{name}: wrong local Git blob")
    blob = git(repo, "cat-file", "blob", oid)
    require(hashlib.sha256(blob).hexdigest() == digest, f"{name}: wrong blob SHA-256")
    return json.loads(blob.decode("utf-8"), parse_float=Decimal,
                      parse_constant=bad_number, object_pairs_hook=unique_mapping)


def as_id(value):
    require(type(value) is str and bool(value), "invalid opaque membership key")
    return value


def decode_matrix(obj, labels):
    expected = set(product(PRODUCTS, TASKS, labels))
    require(obj["scoring_constants"]["totals"] == {k: d for k, (_, d) in TASKS.items()},
            "wrong denominator contract")
    rows = obj["runs"]
    require(type(rows) is list and len(rows) == len(expected), "wrong matrix row count")
    require(obj["runs_found"] == obj["runs_expected"] == len(rows), "wrong matrix declarations")
    records, ids = {}, set()
    for row in rows:
        p, task, rep = row["product"], row["case"], row["rep"]
        key = (p, task, rep)
        require(type(rep) is int and key in expected and key not in records,
                "missing, unexpected, or duplicate coordinate")
        event = as_id(row["event_id"])
        require(event not in ids, "duplicate matrix membership key")
        ids.add(event)
        a = row["checks"]["c_weighted_recompute"]
        n, d = a["earned"], TASKS[task][1]
        require(type(n) is int and 0 <= n <= d and
                type(a["scored_items"]) is int and a["scored_items"] == d and
                type(a["expected_denominator"]) is int and a["expected_denominator"] == d,
                "score counts conflict with fixed denominators")
        ratio = F(n, d)
        displayed = round(ratio * 100, 2)
        # Historical display checks are not used in the curve arithmetic.
        for field in (a["weighted_recomputed"], a["weighted_stdout"], a["weighted_meta"],
                      row["recomputed"]["weighted"]):
            require(type(field) in (int, Decimal) and F(field) == displayed,
                    "exported weighted displays disagree with counts")
        bits = (a["reward_stdout"], a["reward_meta"], row["recomputed"]["reward"])
        require(all(type(b) is int and b in (0, 1) and b == bits[0] for b in bits),
                "exported historical binary bits disagree")
        receipt = a["receipt_crosscheck"]
        require(receipt["present"] is True and all(receipt[f] is True for f in
                ("earned_match", "possible_match", "reward_match", "rule_version_match")),
                "exported receipt diagnostic conflicts with counts or binary bits")
        reported_conflict = receipt["reported_match"] is False
        require(receipt["reported_match"] is True or (reported_conflict and
                rep in (2, 3) and TASKS[task][0] == "Cargo"),
                "unexpected reported-score receipt diagnostic")
        diagnostic = a["threshold_consistency"]
        lcb_conflict = TASKS[task][0] == "LCB"
        if lcb_conflict:
            require(ratio == I and bits[0] == 1 and diagnostic["threshold"] == 2 and
                    diagnostic["expected_reward"] == 0 and diagnostic["match"] is False,
                    "unexpected shape of LCB threshold diagnostic")
        else:
            require(diagnostic.get("match") is not False, "unexpected threshold diagnostic")
        records[key] = (ratio, bits[0], lcb_conflict, reported_conflict)
    require(records.keys() == expected, "incomplete fixed panel")
    return records, ids


def span(lo, hi, left_closed):
    return f"{'[' if left_closed else '('}{lo},{hi}]"


def difference(scores):
    # scores is exactly two equal-size lists, in PRODUCTS order.
    cd, ds = scores
    require(len(cd) == len(ds) > 0, "unexpected empirical denominator")
    knots = sorted(set(cd) | set(ds) | {I})
    rows = [(O, O, len(cd), len(ds))]  # t=0 is a separate exact control.
    lo = O
    for hi in knots:
        if hi == O:
            continue
        c, d = sum(x >= hi for x in cd), sum(x >= hi for x in ds)
        rows.append((lo, hi, c, d))
        lo = hi
    # A discrete layer-cake identity separately checks the right-closed intervals.
    ident = (sum(cd) - sum(ds)) / len(cd)
    require(sum((hi - lo) * F(c - d, len(cd)) for lo, hi, c, d in rows) == ident,
            "threshold integration disagrees with raw means")
    deltas = [(F(c - d, len(cd)), hi) for lo, hi, c, d in rows if hi > lo]
    vmin, tmin = min(deltas)
    vmax = max(delta for delta, _ in deltas)
    tmax = min(t for delta, t in deltas if delta == vmax)
    regimes = []
    for lo, hi, c, d in rows:
        sign = "positive" if c > d else "negative" if c < d else "tie"
        if regimes and sign == regimes[-1][3]:
            regimes[-1][1] = hi
        else:
            regimes.append([lo, hi, not regimes, sign])
    return {
        "denominator_per_product": len(cd),
        "score_hist_by_product": {p: {str(x): n for x, n in sorted(Counter(v).items())}
                                  for p, v in zip(PRODUCTS, scores)},
        "survivor_counts_codex_dsh": {span(lo, hi, i == 0): [c, d]
                                     for i, (lo, hi, c, d) in enumerate(rows)},
        "sign_intervals": {p: [span(lo, hi, closed) for lo, hi, closed, sign in regimes if sign == p]
                           for p in ("positive", "negative", "tie")},
        "identity_difference": str(ident),
        "utility_bounds": {"min": str(vmin), "min_threshold": str(tmin),
                           "max": str(vmax), "max_threshold": str(tmax)},
    }


def analyze(records, labels):
    seq = {task: [[records[p, task, r] for r in labels] for p in PRODUCTS] for task in TASKS}
    per_task = {TASKS[task][0]: difference([[rec[0] for rec in col] for col in slots])
                for task, slots in seq.items()}
    flat = [[rec[0] for slots in seq.values() for rec in slots[i]] for i in range(len(PRODUCTS))]
    common = difference(flat)
    task_bounds = {side: sum(F(x["utility_bounds"][side]) for x in per_task.values()) / len(TASKS)
                   for side in ("min", "max")}
    common_bounds = common["utility_bounds"]
    require(task_bounds["min"] <= F(common_bounds["min"]) <= F(common_bounds["max"]) <= task_bounds["max"],
            "common utility bounds must nest inside task-specific bounds")
    reward = {TASKS[task][0]: [sum(rec[1] for rec in col) for col in slots] for task, slots in seq.items()}
    id_diff = F(common["identity_difference"])
    mixed = ({side: str(F(3, 4) * F(common_bounds[side]) + F(1, 4) * id_diff)
              for side in ("min", "max")}
             if F(common_bounds["min"]) < 0 < F(common_bounds["max"]) else None)
    return {"labels": labels, "common": common, "by_task": per_task,
            "independent_task_utility_bounds": {side: str(v) for side, v in task_bounds.items()},
            "mixed_step_identity_differences_if_crossing": mixed,
            "historical_rewards_codex_dsh": {
                "by_task": reward, "total": [sum(col[i] for col in reward.values()) for i in (0, 1)]},
            "exported_diagnostics_not_reverified": {
                "lcb_ratio_threshold_conflict_count": sum(rec[2] for slots in seq.values() for col in slots for rec in col),
                "cargo_reported_receipt_conflict_count": sum(rec[3] for slots in seq.values() for col in slots for rec in col),
            }}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--check", type=Path, help="Fail if the supplied result differs, byte for byte")
    opt = parser.parse_args()
    try:
        pinned_inputs = {k: pinned(opt.repo, k) for k in PINS}
        r1, ids1 = decode_matrix(pinned_inputs["r1"], (1,))
        r23, ids23 = decode_matrix(pinned_inputs["r23"], (2, 3))
        official = pinned_inputs["frozen"]
        members = official["groups"]["A_same_model"]
        require(official["rule_version"] == "freeze-20261029-v2" and type(members) is list and
                len(members) == len(ids1) and set(map(as_id, members)) == ids1 and not ids1 & ids23,
                "formal membership mismatch or later label overlaps frozen A-v2 membership")
        panels = {"r1_formal": analyze(r1, (1,)), "r2_r3_later": analyze(r23, (2, 3)),
                  "r2_control": analyze(r23, (2,)), "r3_control": analyze(r23, (3,))}
        result = {"git_commit": COMMIT, "panels": panels}
        rendered = (json.dumps(result, indent=2, ensure_ascii=False) + "\n").encode("utf-8")
        if opt.check is not None:
            require(opt.check.read_bytes() == rendered, "result file does not match pinned recomputation")
            print("OK: pins, frozen membership, exact panels and result bytes")
        else:
            sys.stdout.buffer.write(rendered)
        return 0
    except Invalid as exc:
        print(f"A-threshold: {exc}", file=sys.stderr)
    except subprocess.SubprocessError:
        print("A-threshold: local Git input unavailable (no fetch attempted)", file=sys.stderr)
    except (KeyError, TypeError, ValueError, ArithmeticError, OSError):
        print("A-threshold: malformed or unreadable input; no result", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
