#!/usr/bin/env python3
"""Compare fixed public DSH K type words, without opening any session or historical code."""
import argparse
from collections import Counter
from itertools import combinations
import hashlib
import json
from pathlib import Path
import os
import subprocess

COMMIT = "2297074a0db904e71bb03bb0fa645ebd6b332cd9"
V1 = ("4-打分细则/机制重复口径澄清-2026-11-12/evidence.json", "fefd40e05edabad007db06c27f469da5155da875")
V2 = ("4-打分细则/机制序列口径v2-2026-11-16/result.json", "bb55f9b3a4f1bfa3c49e86df5a84d697b634c403")
V1_SHA = "925470d3b55b4226d70f5749d45d0c65a161703c4053fa21028ce0516fcd6b5c"
CASES = ("bird-ca-schools-15", "dabstep-payments-10", "exercism-py-6", "lcb-recent-hard-4", "tb-cargo-plan")
K = frozenset(("turn/start", "turn/end", "step/start", "step/end", "assistant/message", "tool/call", "tool/result"))
I = frozenset(("user/message", "request/header", "request/context", "system/message", "agent/inbox/spliced"))
M = frozenset(("session", "session/title", "permission/preset", "sandbox/mode", "approval/policy",
               "session-log-deepseek/delivery-accepted", "session/title-llm-request", "subagent/catalog"))


def need(ok, why):
    if not ok:
        raise ValueError(why)


def load(repo, entry, sha256=None):
    def git(*args):
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_NO_LAZY_FETCH="1", GIT_OPTIONAL_LOCKS="0", GIT_ALLOW_PROTOCOL="",
                   GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
        command = ["git", "--no-pager", "--no-replace-objects", "-c", "protocol.allow=never", "-C", str(repo), *args]
        return subprocess.run(command, env=env, check=True, capture_output=True, timeout=10).stdout

    path, blob = entry
    need(git("rev-parse", "--verify", f"{COMMIT}:{path}").strip().decode("ascii") == blob, "binding mismatch")
    raw = git("cat-file", "blob", blob)
    need(hashlib.sha1(f"blob {len(raw)}\0".encode() + raw).hexdigest() == blob, "object identity mismatch")
    if sha256:
        need(hashlib.sha256(raw).hexdigest() == sha256, "projection commitment mismatch")

    def pairs(items):
        values = dict(items)
        need(len(values) == len(items), "duplicate JSON member")
        return values

    def invalid(_):
        raise ValueError("nonfinite JSON number")

    return json.loads(raw, object_pairs_hook=pairs, parse_constant=invalid)


def lengths(earlier, later, weight=lambda _: 1):
    # Weighted longest common subsequence; weights are positive and match the equal item.
    prev = [0] * (len(later) + 1)
    for x in earlier:
        cur = [0]
        for j, y in enumerate(later, 1):
            best = max(cur[j - 1], prev[j])
            cur.append(max(best, prev[j - 1] + weight(x)) if x == y else best)
        prev = cur
    return prev[-1]


def subseq(short, long):
    it = iter(long)
    return all(any(x == y for y in it) for x in short)


class BadShape(ValueError):
    pass


def split_turns(word):
    turns = []
    turn = step = None
    for label in word:
        if label == "turn/start" and turn is None and step is None:
            turn = ([], [[]])
        elif label == "turn/end" and turn is not None and step is None:
            turns.append(turn)
            turn = None
        elif label == "step/start" and turn is not None and step is None:
            step = [label]
        elif label == "step/end" and turn is not None and step is not None:
            turn[1][-1].append(tuple(step + [label]))
            step = None
        elif label in {"assistant/message", "tool/call", "tool/result"} and turn is not None:
            if step is not None:
                step.append(label)
            else:
                turn[0].append(label)
                turn[1].append([])
        else:
            raise BadShape("unbound or nested type marker")
    if not turns or turn is not None or step is not None:
        raise BadShape("missing or incomplete turn/step")
    return turns


def packet_metric(a, b):
    try:
        x, y = split_turns(a), split_turns(b)
    except BadShape:
        return {"status": "unknown_grammar"}
    turns = [len(x), len(y)]
    step_count = [sum(len(part) for anchors, spans in w for part in spans) for w in (x, y)]
    head = {"turns": turns, "steps": step_count}
    if len(x) != len(y):
        return {"status": "different_turn_counts", **head}
    if any(la != ra for (la, _), (ra, _) in zip(x, y)):
        return {"status": "different_nonstep_anchor_words", **head}
    matched = 2 * len(x) + sum(len(anchors) for anchors, _ in x)
    subsequence_ok = True
    for (_, ls), (_, rs) in zip(x, y):
        for left, right in zip(ls, rs):
            matched += lengths(left, right, len)
            short, long = (left, right) if len(left) <= len(right) else (right, left)
            subsequence_ok &= subseq(short, long)
    return {"status": "comparable_by_ordinal_anchors", "match_k_events": matched,
            "every_segment_shorter_step_word_is_subsequence": bool(subsequence_ok), **head}


def compare(a, b):
    common = sum((Counter(a) & Counter(b)).values())
    ordered = lengths(a, b)
    need(ordered <= common, "bad residual")
    total = len(a) + len(b)
    step = packet_metric(a, b)
    if step["status"] == "comparable_by_ordinal_anchors":
        need(step["match_k_events"] <= ordered, "step alignment exceeds unrestricted alignment")
        step["unrestricted_extra_matches"] = ordered - step["match_k_events"]
    return {"lengths": [len(a), len(b)], "bag_min_edits": total - 2 * common, "ordered_min_edits": total - 2 * ordered,
            "ordering_lost_matches": common - ordered, "same_k_word": a == b, "whole_step": step}


def self_test():
    def st(*labels): return ("step/start",) + labels + ("step/end",)
    def turn(*labels): return ("turn/start",) + labels + ("turn/end",)
    call, result, msg = "tool/call", "tool/result", "assistant/message"
    one, two = st(call, result), st(msg)
    a, b = turn(*one), turn(*one, *two)
    need(compare(a, b)["whole_step"]["every_segment_shorter_step_word_is_subsequence"], "whole step positive")
    a, b = turn(*st(call, result, call)), turn(*st(call, call, result))
    test = compare(a, b)
    need(test["bag_min_edits"] == 0 and test["ordered_min_edits"] == 2, "same bag different order")
    a, b = turn(*st(call), *st(result)), turn(*st(call, result), *st())
    test = compare(a, b)
    need(not test["whole_step"]["every_segment_shorter_step_word_is_subsequence"] and
         test["whole_step"]["unrestricted_extra_matches"] > 0, "shift across true step boundary")
    a, b = turn(msg, *one), turn(*one)
    need(compare(a, b)["whole_step"]["status"] == "different_nonstep_anchor_words", "outside-event anchor guard")
    need(compare(a[:-1], b)["whole_step"]["status"] == "unknown_grammar", "truncation guard")
    one_id_pair = [(call, "A"), (call, "B"), (result, "A"), (result, "B")]
    different_edges = [(call, "A"), (call, "B"), (result, "B"), (result, "A")]
    need(tuple(x[0] for x in one_id_pair) == tuple(x[0] for x in different_edges) and one_id_pair != different_edges,
         "type projection cannot resolve entity links")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    args = parser.parse_args()
    self_test()
    evidence, reference = load(args.repo, V1, V1_SHA), load(args.repo, V2)
    need(evidence["schema"] == "r1109-content-free-projection-v1.1" and len(evidence["slots"]) == 30 and
         reference["schema"] == "mech-seq-v2-projection-v1" and reference["protocol"]["version"] == "v2.1" and
         reference["protocol"]["partition"] == {"I": sorted(I), "K": sorted(K), "M": sorted(M)}, "evidence scope mismatch")
    seq = {}
    for row in evidence["slots"]:
        s = row["slot"]
        if not s.startswith("dsh__"):
            continue
        events = row["events"]
        need(s not in seq and isinstance(events, list) and bool(events), "missing or repeated slot")
        need(all(type(e) is list and len(e) == 4 and e[0] in (K | I | M) and e[2:] == [None, 0]
                 for e in events), "unexpected DSH event shape")
        seq[s] = tuple(e[0] for e in events if e[0] in K)
    wanted = {f"dsh__{c}__r{i}" for c in CASES for i in (1, 2, 3)}
    need(set(seq) == wanted and len(reference["slots"]) == len(wanted) and
         {r["slot"] for r in reference["slots"]} == wanted and
         all(tuple(row["k_sequence"]) == seq[row["slot"]] and len(row["k_sequence"]) == row["k_event_count"]
             for row in reference["slots"]), "per-slot v2 K witness mismatch")
    result = {}
    for case in CASES:
        result[case] = [dict(reps=[i, j], **compare(seq[f"dsh__{case}__r{i}"], seq[f"dsh__{case}__r{j}"]))
                        for i, j in combinations((1, 2, 3), 2)]
    print(json.dumps({"input_commit": COMMIT, "scope": "DSH 15 stored type projections, no runtime inference", "by_case": result},
                     ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
