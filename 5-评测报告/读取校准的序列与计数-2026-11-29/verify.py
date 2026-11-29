#!/usr/bin/env python3
"""Read only two pinned public Git blobs; emit finite anonymous equivalence-class counts."""
import argparse
from collections import Counter, defaultdict
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import os
import subprocess


COMMIT = "2297074a0db904e71bb03bb0fa645ebd6b332cd9"
TRIALS = "3-表现现场/r20261104-read-detection/read-detection.json"
PAIRED = "5-评测报告/同对象同窗读取检测校准-2026-11-19/evidence.json"
TRIAL_BLOB = "1c6b2f93539e9b9c582d54b59d219861e86c038e"
PAIR_BLOB = "b64c763cbcfde13a78380c17c535c4853e556c4b"
TRIAL_SHA = "c0cc4ac928dc6bce344f46ca93ead0e6e2c27a576879beef4bf2b2db4e58ae73"
FIXTURE = "32e93735af32bf9059005ab1f6af3fd94cde1d55b37bc29d0bb88061189d43f1"
GROUPS = {
    "read_long": (4, "read", Decimal("0.8")), "read_short": (12, "read", 0),
    "open_no_read": (4, "open_without_read", Decimal("0.8")),
    "idle": (4, "idle", Decimal("0.8")), "read_mid": (4, "read", Decimal("0.05")),
}
SAMPLE_KEYS = {"sample_index", "start_offset_s", "duration_s", "status", "fd_match"}
PAIR_PLAN = {"long": (650_000_000, 30_000_000, 120_000_000, 15_000_000),
             "short": (12_000_000, 4_000_000, 7_000_000, 3_000_000)}


def require(ok, why):
    if not ok:
        raise ValueError(why)


def parse(raw):
    def pairs(items):
        d = dict(items)
        require(len(d) == len(items), "duplicate JSON member")
        return d

    def invalid(value):
        raise ValueError("non-finite JSON constant: " + value)

    return json.loads(raw, parse_float=Decimal, parse_constant=invalid, object_pairs_hook=pairs)


def load(repo, name, blob, sha=None):
    def git(*args):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0", GIT_ALLOW_PROTOCOL="",
                   GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        command = ["git", "--no-pager", "--no-replace-objects", "-c", "protocol.allow=never", "-C", str(repo), *args]
        return subprocess.run(command, env=env, check=True, capture_output=True, timeout=10).stdout

    bound = git("rev-parse", "--verify", f"{COMMIT}:{name}").decode("ascii").strip()
    require(bound == blob, "source blob binding")
    raw = git("cat-file", "blob", blob)
    require(hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest() == blob, "source blob identity")
    if sha:
        require(hashlib.sha256(raw).hexdigest() == sha, "source SHA-256 mismatch")
    return parse(raw)


def symbol(status, hit):
    require(type(hit) is bool and (status == "sampled" or not hit), "inconsistent FD hit")
    if status == "sampled":
        return "1" if hit else "0"
    if status == "no_fd_or_process_ended":
        return "x"
    if status == "error":
        return "?"
    raise ValueError("unknown FD sample status")


def nonnegative(value):
    return type(value) in {int, Decimal} and value >= 0


def project(doc):
    require(doc["schema"] == "read-detection-public-v1" and doc["experiment_kind"] == "synthetic_sensor_calibration" and
            doc["artifact_kind"] == "privacy-redacted-derived" and doc["product"]["starts"] == 0 and
            doc["product"]["detection_rate"] is None and doc["fixture"] == {"content_bytes": 39, "content_sha256": FIXTURE},
            "trial scope or fixture mismatch")
    require(doc["write_positive_control"] == {"operation": "synthetic_append", "event_detected": True,
                                               "flags": [6], "included_in_trial_matrix": False}, "write control changed")
    rows, seen = [], Counter()
    for n, row in enumerate(doc["trials"], 1):
        group = row["group"]
        limit, op, hold = GROUPS[group]
        require(row["sequence_index"] == n and row["trial_id"] == f"{group}_{seen[group]:02d}" and seen[group] < limit and
                row["operation"] == op and row["planned_hold_s"] == hold, "trial binding")
        seen[group] += 1
        is_read = op == "read"
        oracle = {"content_bytes": 39 if is_read else None, "content_sha256": FIXTURE if is_read else None}
        require(row["ground_truth"] == oracle, "content oracle mismatch")
        require(nonnegative(row["trial_duration_s"]), "invalid trial envelope")
        bits, bounds = [], []
        last_end = Decimal(0)
        for i, sample in enumerate(row["samples"], 1):
            require(set(sample) == SAMPLE_KEYS and sample["sample_index"] == i, "sample binding")
            begin, duration = sample["start_offset_s"], sample["duration_s"]
            require(nonnegative(begin) and nonnegative(duration), "invalid sample envelope")
            end = begin + duration
            require(last_end - Decimal("1e-9") <= begin and end <= row["trial_duration_s"] + Decimal("1e-9"),
                    "unordered sample envelopes")
            bits.append(symbol(sample["status"], sample["fd_match"]))
            bounds.append((begin, end))
            last_end = end
        require(bool(bits), "no sample sequence")
        vnode = row["vnode"]
        require(type(vnode["flags"]) is list and all(type(v) is int and v == 8 for v in vnode["flags"]) and
                vnode["event_detected"] is bool(vnode["flags"]), "vnode projection mismatch")
        rows.append((is_read, "".join(bits), bool(vnode["flags"]), group, bounds))
    require(seen == {k: c for k, (c, _, _) in GROUPS.items()}, "trial denominators")
    return rows


def partition(rows, feature, details=False):
    classes = defaultdict(lambda: [0, 0])
    for row in rows:
        classes[feature(row)][0 if row[0] else 1] += 1
    counts = list(classes.values())
    n_total = sum(n for p, n in counts)
    best = {0: 0}
    for p, n in counts:
        for used, tp in tuple(best.items()):
            best[used + n] = max(best.get(used + n, 0), tp + p)
    result = {
        "classes": len(counts),
        "min_forced_errors": sum(min(p, n) for p, n in counts),
        "max_decided_without_error": sum(p + n for p, n in counts if p == 0 or n == 0),
        "max_true_positives_for_at_most_k_false_positives": [max(tp for used, tp in best.items() if used <= k)
                                                             for k in range(n_total + 1)],
    }
    if details:
        result["patterns"] = [{"feature": key, "read_open_or_idle": counts} for key, counts in sorted(classes.items())]
    return result


def summarize(rows):
    def timerange(k):
        ends = [r[4][k - 1][1] for r in rows]
        return [round(min(ends) * 1_000_000), round(max(ends) * 1_000_000)]

    summary = {
        "denominator": [sum(r[0] for r in rows), sum(not r[0] for r in rows)],
        "sample_counts_by_group": {g: dict(sorted(Counter(len(r[1]) for r in rows if r[3] == g).items()))
                                    for g in sorted({r[3] for r in rows})},
        "f0_any_fd_any_vnode": partition(rows, lambda r: ("1" in r[1], r[2]), True),
        "f2_full_order_vnode": partition(rows, lambda r: (r[1], r[2]), True),
        "f2a_length_vnode": partition(rows, lambda r: (len(r[1]), r[2]), True),
        "f2b_counts_vnode": partition(rows, lambda r: (len(r[1]), r[1].count("1"), r[1].count("x"), r[1].count("?"), r[2]), True),
    }
    summary["f1_common_k"] = [dict(k=k, kth_command_end_offset_range_us=timerange(k),
                                  **partition(rows, lambda r: r[1][:k], k in (1, min(len(v[1]) for v in rows))))
                              for k in range(1, min(len(v[1]) for v in rows) + 1)]
    return summary


def paired(doc):
    require(doc["format"] == "local-read-fd-paired-derived-v2" and doc["scope"] == "one_non_product_regular_fixture" and
            doc["clock"] == "CLOCK_MONOTONIC" and doc["time_unit"] == "nanoseconds_from_each_pair_T" and
            doc["product_runs"] == 0 and all(doc[k] is None for k in ("product_read_truth", "product_recall", "contamination_upper_bound")),
            "paired scope mismatch")
    fixture = doc["target"]
    require(fixture["regular"] is True and fixture["bytes"] == 512 and
            doc["sensor"] == {"program": "lsof", "record_binding": "own_PID+FD+REG+device+inode", "selection": "own_PID_AND_FD"},
            "paired target/sensor mismatch")
    require([r["pair"] for r in doc["pairs"]] == list(PAIR_PLAN), "paired rows missing")
    result = {}
    for row in doc["pairs"]:
        label = row["pair"]
        hold, act_phase, sample_phase, tol = PAIR_PLAN[label]
        require(tuple(row[k] for k in ("planned_hold_ns", "planned_action_ns", "planned_sample_ns", "phase_tolerance_ns"))
                == PAIR_PLAN[label] and row["target_alias"] == fixture["alias"], "paired design mismatch")
        arms = row["arms"]
        require([a["role"] for a in arms] == ["read", "open_only"], "paired roles disagree")
        truth_ok = True
        for a in arms:
            marks = tuple(a[k] for k in ("open_start_ns", "open_end_ns", "pre_fstat_ns", "action_start_ns", "action_end_ns",
                                          "post_fstat_ns", "close_start_ns", "close_end_ns"))
            require(all(type(v) is int for v in marks), "invalid paired marks")
            ob, oe, pre, ab, ae, post, cb, ce = marks
            truth_ok &= (0 <= ob <= oe <= pre <= ab <= ae <= post <= hold <= cb <= ce and ob <= tol and
                         act_phase <= ab <= act_phase + tol and cb <= hold + tol and a["opened_on_target"] is True and
                         a["initial_offset"] == 0)
            if a["role"] == "read":
                truth_ok &= (a["action"] == "os.read" and a["bytes"] == a["final_offset"] == fixture["bytes"] and
                             a["sha256"] == fixture["sha256"])
            else:
                truth_ok &= (a["action"] == "no_content_read_marker" and a["bytes"] is None and a["sha256"] is None and
                             a["final_offset"] == 0)
        left = max(a["post_fstat_ns"] for a in arms)
        right = min(hold, *(a["close_start_ns"] for a in arms))
        truth_ok &= max(a["pre_fstat_ns"] for a in arms) <= min(a["action_start_ns"] for a in arms) and left < right
        s = row["sample"]
        begin, end = s["start_ns"], s["end_ns"]
        covered = (s["attempted"] is True and type(begin) is int and type(end) is int and
                   sample_phase <= begin <= sample_phase + tol and left <= begin <= end <= right)
        usable = s["exit"] == 0 and s["stderr_empty"] is True and s["stdout_empty"] is False
        flags = s["exact_FD_target_matches_read_then_open_only"]
        match = type(flags) is list and len(flags) == 2 and all(v is True for v in flags)
        result[label] = {"truth_pair_qualified": truth_ok, "sample_within_plan_and_common_window": covered,
                         "common_ns": [left, right], "sample_ns": [begin, end],
                         "verdict": "same_observed_fd_bit" if truth_ok and covered and usable and match else "unknown"}
    return result


def self_test():
    def toy(p, bits):
        return (p, bits, False, "toy", ())

    def ordered(r):
        return r[1]

    equal = [toy(True, "0111"), toy(False, "0111")]
    require(partition(equal, ordered)["min_forced_errors"] == 1 and
            partition(equal, ordered)["max_decided_without_error"] == 0, "equal repeated observations cannot tell the arms apart")
    length = [toy(True, "011x"), toy(False, "011")]
    require(partition(length, lambda r: r[1][:3])["min_forced_errors"] == 1 and
            partition(length, lambda r: len(r[1]))["min_forced_errors"] == 0, "termination-only separation")
    permuted = [toy(True, "0110"), toy(False, "0101")]
    require(partition(permuted, lambda r: (len(r[1]), r[1].count("1")))["min_forced_errors"] == 1 and
            partition(permuted, ordered)["min_forced_errors"] == 0, "true ordering refinement fixture")
    state = [toy(True, symbol("error", False)), toy(False, symbol("sampled", False))]
    require(partition(state, ordered)["classes"] == 2 and symbol("no_fd_or_process_ended", False) == "x",
            "missing sample must not become a zero")
    mult = [toy(True, "0"), toy(True, "0"), toy(False, "0"), toy(True, "1"), toy(False, "1"), toy(False, "1")]
    require(partition(mult, ordered)["max_true_positives_for_at_most_k_false_positives"] == [0, 2, 2, 3],
            "finite false-positive frontier")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    args = parser.parse_args()
    self_test()
    rows = project(load(args.repo, TRIALS, TRIAL_BLOB, TRIAL_SHA))
    result = {"input_commit": COMMIT, "all": summarize(rows),
              "nominal_0p8s_read_vs_open_only": summarize([r for r in rows if r[3] in {"read_long", "open_no_read"}]),
              "separate_same_object_control": paired(load(args.repo, PAIRED, PAIR_BLOB)),
              "product_runs": 0, "product_recall": None, "product_contamination_upper_bound": None}
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
