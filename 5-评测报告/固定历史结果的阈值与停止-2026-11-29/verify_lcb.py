#!/usr/bin/env python3
"""Independent enumeration of positional coverage, not execution or a score recalculation."""
import ast
from collections import Counter
from hashlib import sha1, sha256
from pathlib import Path
import json
import os
import subprocess

ROOT = "2297074a0db904e71bb03bb0fa645ebd6b332cd9"
CASE = "2-用例/lcb-recent-hard-4/"
SRC = [CASE + name for name in ("checker.py", "truth.json", "inputs/problems.json")]
SCENE = "3-表现现场/"
FORMAL = {
    "codex": "r1030-formal-a1/runs/codex__lcb-recent-hard-4/",
    "dsh": "r1030-formal-a1/runs/dsh__lcb-recent-hard-4/",
    "workbuddy": "r20261031-wb-replacement/runs/lcb-recent-hard-4/",
    "doubao": "r1101-formal-b1/runs/doubao__lcb-recent-hard-4/",
    "yuanbao": "r1101-formal-b1/runs/yuanbao__lcb-recent-hard-4/",
}
CONTROL = {p: f"r1029-desktop-auto/judge/runs/{p}__lcb-recent-hard-4/checker.json"
           for p in ("doubao", "workbuddy")}
FREEZES = {"freeze-20261029-v2": "可信冻结-2026-10-29-v2", "freeze-20261029-v4": "可信冻结-2026-10-29-v4",
           "freeze-20261031-wb-v2": "可信冻结-20261031-wb-v2"}
PINS = {}


def strict(pairs):
    data = dict(pairs)
    if len(data) != len(pairs):
        raise ValueError("duplicate JSON key in evidence")
    return data


def require(expr, reason):
    if not expr:
        raise ValueError(reason)


def read_blob(path):
    def git(*cmd):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0", GIT_ALLOW_PROTOCOL="",
                   GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        command = ["git", "--no-pager", "--no-replace-objects", "-c", "protocol.allow=never", *cmd]
        return subprocess.run(command, env=env, check=True, capture_output=True, timeout=10).stdout
    oid = git("rev-parse", "--verify", f"{ROOT}:{path}").decode().strip()
    b = git("cat-file", "blob", oid)
    require(sha1(f"blob {len(b)}\0".encode() + b).hexdigest() == oid, "Git blob check")
    PINS[path] = sha256(b).hexdigest()
    return b


def doc(path):
    return json.loads(read_blob(path), object_pairs_hook=strict)


def pair(test):
    require(isinstance(test["input"], str) and isinstance(test["output"], str), "test type")
    return (test["input"], test["output"])


def norm_text(text):
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    right_trimmed = [line.rstrip() for line in lines]
    return "\n".join(right_trimmed).rstrip("\n")


def list_digest(tests):
    return sha256(json.dumps(tests, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def classify(item, total):
    want, k, n, status = (item["total_tests"], item["first_fail_index"], item["passed_tests"], item["fail_kind"])
    require(type(want) is type(k) is type(n) is int and want == total and type(item["pass"]) is bool, "coverage row shape")
    if item["pass"]:
        require(n == total and k == -1 and status == "", "pass row shape")
        return ["pass"] * total
    if status == "missing":
        require(n == 0 and k == -1, "missing row shape")
        return ["missing"] * total
    require(status in {"timeout", "exit", "wrong", "exec", "budget"} and 0 <= k == n < total, "terminal row shape")
    return ["pass"] * n + [status] + ["after_stop"] * (total - n - 1)


def solve():
    code = read_blob(SRC[0])
    literals = {}
    names = {"CASE_ID", "PROBLEM_ORDER", "EXPECTED_TEST_COUNTS", "PASS_THRESHOLD", "TEST_TIMEOUT_S", "ITEM_WEIGHT"}
    for node in ast.parse(code).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1 and isinstance(node.targets[0], ast.Name):
            if node.targets[0].id in names:
                literals[node.targets[0].id] = ast.literal_eval(node.value)
    require(set(literals) == names, "static checker schema")
    truth = doc(SRC[1]); canon = doc(SRC[2]); work = {p["problem_id"]: p["samples"] for p in canon["problems"]}
    order, expected, threshold = (literals[k] for k in ("PROBLEM_ORDER", "EXPECTED_TEST_COUNTS", "PASS_THRESHOLD"))
    require(order == list(truth["problems"]) == list(work) and truth["input_sha256"] == PINS[SRC[2]] and
            truth["case_id"] == canon["case_id"] == literals["CASE_ID"] and truth["pass_threshold"] == threshold and
            truth["timeout_s_per_test"] == literals["TEST_TIMEOUT_S"], "canonical source join")
    groups = {}; repeated = {}
    for p in order:
        spec = truth["problems"][p]
        tests = spec["tests"]
        require(len(tests) == expected[p] and list_digest(tests) == spec["tests_sha256"], "ordered list pin")
        tuples = list(map(pair, tests)); examples = set(map(pair, work[p]))
        require(len(examples) == len(work[p]) and all(tuples.count(x) == 1 for x in examples), "sample ambiguous or absent")
        groups[p] = [i for i, v in enumerate(tuples) if v in examples]
        require(spec["n_public"] == len(groups[p]), "public count mismatch")
        example_by_input = dict(examples)
        require(len(example_by_input) == len(examples), "ambiguous example input")
        for i, (x, y) in enumerate(tuples):
            if i not in groups[p] and x in example_by_input:
                require(norm_text(y) == norm_text(example_by_input[x]), "same sample input, conflicting truth")
                repeated.setdefault(p, []).append(i)
    lock_coverage = {}
    for rule, sub in FREEZES.items():
        lock = doc(f"4-打分细则/{sub}/freeze.lock.json")
        require(lock["rule_version"] == rule, "lock rule version")
        links = {row["path"]: row["sha256"] for row in lock["pins"]}
        require(len(links) == len(lock["pins"]), "duplicate lock path")
        direct = {Path(source).name: links[source] == PINS[source] for source in SRC if source in links}
        require(all(direct.values()), "bad direct source pin")
        lock_coverage[rule] = sorted(direct)

    def account(raw):
        require(raw["case"] == literals["CASE_ID"] and raw["threshold"] == threshold, "checker row family")
        subs = {x["id"]: x for x in raw["checks"] if not x.get("guard")}
        require(list(subs) == order and len(raw["checks"]) == 1 + len(order), "ambiguous rows")
        count_pass = sum(row["pass"] for row in subs.values())
        require(count_pass == raw["passed_problems"] and raw["total_problems"] == len(order) and
                count_pass * literals["ITEM_WEIGHT"] == raw["weighted"], "published score shape")
        counts = {"example": Counter(), "other": Counter()}
        stops = {}
        for p, row in subs.items():
            statuses = classify(row, expected[p])
            for i, st in enumerate(statuses):
                counts["example" if i in groups[p] else "other"][st] += 1
            if not row["pass"]:
                k = row["first_fail_index"]
                stops[p] = [row["fail_kind"], k, "example" if k in groups[p] else "other" if k >= 0 else "none"]
        return {"counts": counts, "stops": stops, "score": raw["weighted"]}

    formal = {}; total = {"example": Counter(), "other": Counter()}
    for name, relative in FORMAL.items():
        directory = SCENE + relative
        receipt = doc(directory + "checker.stdout.json"); wrapper = doc(directory + "score-receipt.json")
        s = wrapper["score"]
        require((s["earned"], s["possible"], s["reported"], s["reward"], s["checker_sha256"]) ==
                (receipt["passed_problems"], receipt["total_problems"], receipt["weighted"], receipt["reward"], PINS[SRC[0]]),
                "score/checker fields incompatible")
        require(s["rule_version"] in lock_coverage, "unknown freeze")
        result = account(receipt)
        if "raw_checker_output" in wrapper:
            require(wrapper["raw_checker_output"] == receipt, "embedded public copy differs")
            witness = "embedded_public_object_equal"
        elif "log_bindings" in wrapper:
            log_path = directory + "checker.stdout.public-derived.log"
            require(doc(log_path) == receipt and wrapper["log_bindings"]["stdout"]["derived_sha256"] == PINS[log_path],
                    "public derived digest mismatch")
            witness = "derived_log_digest_and_public_object_equal"
        else:
            require(wrapper["checker_stdout"].startswith("checker.stdout.json"), "wrong adjacent reference")
            witness = "compatible_score_and_adjacent_file_reference_only"
        formal[name] = {**result, "binding": witness, "rule": s["rule_version"]}
        for key in total:
            total[key].update(result["counts"][key])
    controls = {name: account(doc(SCENE + path)) for name, path in CONTROL.items()}

    # An alternate ordered list can satisfy the same row and sample class even after
    # self-consistency hashes are recomputed. Compare only source bindings, not candidates.
    target = truth["problems"]["abc389_g"]
    tests = target["tests"]
    alternate = list(tests)
    old = (3, 4)
    alternate[old[0]], alternate[old[1]] = alternate[old[1]], alternate[old[0]]
    require(all(i not in groups["abc389_g"] for i in old) and tests[3]["input"] != tests[4]["input"] and
            formal["doubao"]["stops"]["abc389_g"] == ["timeout", 3, "other"], "near-case premises")
    require(list_digest(tests) != list_digest(alternate) and pair(tests[3]) != pair(alternate[3]), "near-case source order")
    return {"root": ROOT, "canonical_indices": groups, "same_sample_input_rest_indices": repeated, "formal": formal,
            "formal_aggregate": total, "controls_separate": controls, "direct_pin_coverage": lock_coverage,
            "near_case": "same non-example stop class can bind different input without ordered truth; original ordered pin rejects swap",
            "read_blob_sha256s": PINS}


if __name__ == "__main__":
    print(json.dumps(solve(), ensure_ascii=False, sort_keys=True, indent=2))
