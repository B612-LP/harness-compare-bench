#!/usr/bin/env python3
"""Compute exact witness budgets from three pinned anonymous public projections."""

import argparse
from collections import Counter
from fractions import Fraction
from hashlib import sha256
from itertools import combinations, product
import json
import os
from pathlib import Path
import subprocess
import sys

COMMIT = "2297074a0db904e71bb03bb0fa645ebd6b332cd9"
ROOT = "4-打分细则/机制重复口径澄清-2026-11-12/"
PINS = {
    "evidence": (ROOT + "evidence.json", "fefd40e05edabad007db06c27f469da5155da875",
                 "925470d3b55b4226d70f5749d45d0c65a161703c4053fa21028ce0516fcd6b5c"),
    "result": (ROOT + "result.json", "825fd4413a459fe654417e720ad3729d7f1f92c6",
               "abb3a4fc09f1210b30021f7896551b7d0b34502cabbfe08ad0777b87dddc4433"),
    "codex": ("4-打分细则/Codex事件类型消融-2026-11-25/codex-ablation-contract.json",
              "5b783771be7484f25d22e0a0aa13c62c0085e0b8",
              "cbe516b498ed6be18700836a548395f152c22d6da78dba396bb29e808eff669a"),
}
CASES = ("bird-ca-schools-15", "dabstep-payments-10", "exercism-py-6", "lcb-recent-hard-4", "tb-cargo-plan")
ARMS = ("codex", "dsh")
DSH_K = frozenset("turn/start turn/end step/start step/end assistant/message tool/call tool/result".split())
CODEX_SUBTYPES = ("function_call", "function_call_output")
SMALL_MAX_PAIRS = 6


class Invalid(ValueError):
    pass


def need(condition, why):
    if not condition:
        raise Invalid(why)


def unique(pairs):
    table = dict(pairs)
    need(len(table) == len(pairs), "duplicate JSON object field")
    return table


def git(repo, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="", GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL=os.devnull)
    cmd = ["git", "--no-pager", "--no-replace-objects", "-c", "protocol.allow=never",
           "-C", str(repo), *args]
    return subprocess.run(cmd, capture_output=True, check=True, timeout=8, env=env).stdout


def pinned(repo, name):
    path, oid, digest = PINS[name]
    tree_oid = git(repo, "rev-parse", "--verify", "--end-of-options", f"{COMMIT}:{path}").strip()
    need(tree_oid == oid.encode("ascii"), f"wrong tree object: {name}")
    data = git(repo, "cat-file", "blob", oid)
    need(sha256(data).hexdigest() == digest, f"wrong byte digest: {name}")
    return json.loads(data.decode("utf-8"), object_pairs_hook=unique)


def json_hash(obj):
    return sha256(json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def by_alias(rows, n):
    need(type(rows) is list and len(rows) == n, "missing or additional source slot")
    aliases = [r["slot"] for r in rows]  # public slot alias, never record or call identity
    need(all(type(a) is str and a for a in aliases) and len(set(aliases)) == n, "invalid or duplicate slot alias")
    return dict(zip(aliases, rows))


def source_words(docs):
    ev, old, codex = (docs[name] for name in PINS)
    need(ev["schema"] == "r1109-content-free-projection-v1.1" and
         old["schema"] == "mechanism-repetition-clarification-v1.1" and
         codex["schema"] == "r1109-codex-type-ablation-v1", "source schema mismatch")
    need(old["baseline_commit"] == ev["baseline_commit"] and old["contract"] == ev["contract"] and
         old["evidence_sha256"] == PINS["evidence"][2], "evidence/result binding mismatch")
    contract = old["contract"]
    need(set(contract["arms"]) == set(ARMS) and set(contract["cases"]) == set(CASES) and
         contract["reps"] == [1, 2, 3] and contract["slots"] == 30 and contract["groups"] == 10,
         "historical source axes disagree with plan")
    e = by_alias(ev["slots"], 30)
    r = by_alias(old["slots"], 30)
    c = by_alias(codex["binding"]["slots"], 15)
    need(e.keys() == r.keys() and c.keys() == {key for key, v in r.items() if v["arm"] == "codex"},
         "source slot affiliation mismatch")
    expected = set(product(ARMS, CASES, (1, 2, 3)))
    slots = {}
    counts = Counter()
    for alias, v in r.items():
        key = (arm, case, rep) = v["arm"], v["case"], v["rep"]
        need(type(rep) is int and key in expected and key not in slots, "invalid or duplicate public coordinate")
        rows = e[alias]["events"]
        need(type(rows) is list and len(rows) == v["event_count"] and all(type(x) is list and len(x) == 4 and
             type(x[0]) is str for x in rows), "source projection shape or length mismatch")
        if arm == "dsh":
            k = [item[0] for item in rows if item[0] in DSH_K]
            need(len(k) == v["step_sequence_length"] and json_hash(k) == v["step_sequence_sha256"],
                 "DSH step/type K binding mismatch")
            word = "".join("C" if t == "tool/call" else "R" for t in k if t in ("tool/call", "tool/result"))
        else:
            need(len(rows) == c[alias]["n_lines"], "Codex per-slot line binding mismatch")
            subtypes = [item[2] for item in rows if item[0] == "response_item" and item[2] in CODEX_SUBTYPES]
            counts.update(subtypes)
            word = "".join("C" if t == CODEX_SUBTYPES[0] else "R" for t in subtypes)
        slots[key] = word
    need(slots.keys() == expected and all(counts[t] == codex["type_union"]["response_item/" + t]
         for t in CODEX_SUBTYPES), "missing public coordinate or Codex tool count mismatch")
    return slots


def parse_word(word):
    """a_i: count of calls before result i, indexed here from zero; blocks use 1-based ordinals."""
    a, blocks, run_first = [], [], []
    c = last_close = prev = 0
    for symbol in word:
        if symbol == "C":
            c += 1
        elif symbol == "R":
            a.append(c)
            i = len(a)
            need(c >= i, "R-prefix deficit: no complete causal mapping")
            if prev != "R":
                run_first.append(i)
            if c == i:
                blocks.append((last_close + 1, i))
                last_close = i
        else:
            raise Invalid("non-binary projected symbol")
        prev = symbol
    need(c == len(a), "unbalanced projection: no complete causal mapping")
    return tuple(a), blocks, run_first


def fifo_lifo(a):
    fifo = tuple(range(1, len(a) + 1))
    stack, lifo, c = [], [], 0
    for bound in a:
        stack.extend(range(c + 1, bound + 1))
        c = bound
        lifo.append(stack.pop())
    return fifo, tuple(lifo)


def greedy_spared(a, mapping):
    """Earliest ending intervals; call ordinal > cumulative C at prior selected R."""
    spared, c = [], 0
    for i, (m, bound) in enumerate(zip(mapping, a), 1):
        if m > c:
            spared.append(i)
            c = bound
    return spared


def complement(n, seq):
    covered = set(seq)
    return [i for i in range(1, n + 1) if i not in covered]


def legal(a, mapping):
    return len(a) == len(mapping) and sorted(mapping) == list(range(1, len(a) + 1)) and all(
        m <= t for m, t in zip(mapping, a))


def sharp_swap(a, p, q):
    # p,q inside one zero-balance block, hence a_i >= i+1 for p<i<q.
    x = list(range(1, len(a) + 1))
    x[p:q - 1] = range(p + 2, q + 1)
    x[q - 1] = p + 1
    y = x.copy()
    y[p - 1], y[q - 1] = y[q - 1], y[p - 1]
    return tuple(x), tuple(y)


def slot_analysis(word):
    a, bounds, run_first = parse_word(word)
    n = len(a)
    fifo, lifo = fifo_lifo(a)
    need(legal(a, fifo) and legal(a, lifo), "constructed FIFO/LIFO mapping is not causal")
    fifo_s, lifo_s = greedy_spared(a, fifo), greedy_spared(a, lifo)
    recurrence = []
    i = 1
    while i <= n:
        recurrence.append(i)
        i = a[i - 1] + 1
    need(fifo_s == recurrence and lifo_s == run_first, "extremal spared-index certificate failed")
    fixed_s = [q for p, q in bounds]
    observed = {name: complement(n, xs) for name, xs in
                (("fixed", fixed_s), ("fifo", fifo_s), ("lifo", lifo_s))}
    blocks, k = [], 1
    for p, q in bounds:
        cnt = 1
        for i in range(p, q + 1):
            cnt *= a[i - 1] - i + 1
        k *= cnt
        left = sum(p <= i <= q for i in lifo_s)
        right = sum(p <= i <= q for i in fifo_s)
        need(1 <= right <= left <= q - p + 1, "inconsistent block certificate")
        blocks.append([p, q, str(cnt), q - p, q - p + 1 - left, q - p + 1 - right])
    return {"pair_count": n, "causal_bijections_exact": str(k), "blocks": blocks,
            "U_fixed": len(observed["fixed"]), "min_V_lifo": len(observed["lifo"]),
            "max_V_fifo": len(observed["fifo"]), "fixed_omit": fixed_s,
            "lifo_omit": lifo_s, "fifo_omit": fifo_s, "witness_result_indices": observed}


def explicit_mappings(word):
    # Deliberately independent of parse_word, zero blocks, FIFO, LIFO and interval scheduling.
    c = [i for i, x in enumerate(word) if x == "C"]
    r = [i for i, x in enumerate(word) if x == "R"]
    if len(c) != len(r):
        return c, r, []
    def visit(head, unused):
        if not unused:
            yield head
            return
        for j in sorted(unused):
            if c[j] < r[len(head)]:
                yield from visit((*head, j), unused - {j})
    return c, r, list(visit((), set(range(len(c)))))


def check_small():
    tally = Counter()
    examples = {}
    frozen_cases = {"": (1, 0, 0, 0), "CRCR": (1, 0, 0, 0), "CCRR": (2, 1, 1, 1),
                    "CCRCRR": (4, 2, 1, 1), "CCRCRCRR": (8, 3, 1, 2), "RCRC": None}
    for length in range(2 * SMALL_MAX_PAIRS + 1):
        for symbols in product("CR", repeat=length):
            word = "".join(symbols)
            c, r, maps = explicit_mappings(word)
            tally["binary_words"] += 1
            if not maps:
                tally["infeasible_words"] += 1
                try:
                    parse_word(word)
                except Invalid:
                    pass
                else:
                    raise Invalid("prefix test admitted a word with no explicit matching")
                if word in frozen_cases:
                    examples[word] = None
                continue
            tally["feasible_words"] += 1
            tally["explicit_mappings"] += len(maps)
            a, blocks, _ = parse_word(word)
            n = len(r)
            budget = slot_analysis(word)
            need(len(maps) == int(budget["causal_bijections_exact"]), "incorrect causal mapping count")
            v = dict.fromkeys(maps, n + 1)
            min_fixed = n + 1
            all_i = set(range(n))
            for size in range(n + 1):
                for seen in combinations(range(n), size):
                    unseen = sorted(all_i.difference(seen))
                    # Distinguishability: partition every explicit mapping by actual pinned values.
                    keys = [tuple(m[i] for i in seen) for m in maps]
                    counts = Counter(keys)
                    fixed = len(counts) == len(maps)
                    if fixed:
                        min_fixed = min(size, min_fixed)
                    need(fixed == all(sum(p - 1 <= j <= q - 1 for j in unseen) <= 1 for p, q in blocks),
                         "fixed-subset criterion failed")
                    for mapping, key in zip(maps, keys):
                        tally["mapping_subset_observations"] += 1
                        distinguish = counts[key] == 1
                        if distinguish:
                            v[mapping] = min(size, v[mapping])
                        disjoint = all(r[i] < c[mapping[j]] for i, j in zip(unseen, unseen[1:]))
                        need(distinguish == disjoint, "known-mapping uniqueness iff disjoint failed")
            f, l = fifo_lifo(a)
            need(min_fixed == budget["U_fixed"] and min(v.values()) == budget["min_V_lifo"] == v[tuple(x - 1 for x in l)]
                 and max(v.values()) == budget["max_V_fifo"] == v[tuple(x - 1 for x in f)],
                 "enumerated minima or extremizers disagree")
            for p, q in blocks:
                for i, j in combinations(range(p, q + 1), 2):
                    x, y = sharp_swap(a, i, j)
                    tally["sharp_swap_pairs"] += 1
                    need(legal(a, x) and legal(a, y) and [k for k, xy in enumerate(zip(x, y), 1) if xy[0] != xy[1]] == [i, j],
                         "sharp fixed-budget construction fails")
            if word in frozen_cases:
                examples[word] = (len(maps), min_fixed, min(v.values()), max(v.values()))
    need(examples == frozen_cases, "frozen examples did not reproduce")
    near = "CCRCRCRR"
    _, _, worlds = explicit_mappings(near)
    witness_r4_to_c1 = sum(x[3] == 0 for x in worlds)
    witness_r4_to_c4 = sum(x[3] == 3 for x in worlds)
    need(witness_r4_to_c1 == 1 and witness_r4_to_c4 > 1 and any(x[3] != 0 for x in worlds),
         "same-word, wrong-attribution near example failed")
    return {"max_pair_count": SMALL_MAX_PAIRS, **dict(tally), "frozen_examples_M_U_minV_maxV": examples,
            "near_same_word_R4_pin_world_counts": {"R4_to_C1": witness_r4_to_c1, "R4_to_C4": witness_r4_to_c4}}


def summarize(records):
    fields = ("pair_count", "U_fixed", "min_V_lifo", "max_V_fifo")
    def group(rows):
        sums = {k: sum(x[k] for x in rows) for k in fields}
        return {"slots": len(rows), **sums, "blocks": sum(len(x["blocks"]) for x in rows),
                "fixed_lifo_extra": sums["U_fixed"] - sums["min_V_lifo"],
                "fixed_fifo_extra": sums["U_fixed"] - sums["max_V_fifo"],
                "slots_fixed_gt_fifo": sum(x["U_fixed"] > x["max_V_fifo"] for x in rows),
                "slots_fixed_gt_lifo": sum(x["U_fixed"] > x["min_V_lifo"] for x in rows),
                "slots_fifo_gt_lifo": sum(x["max_V_fifo"] > x["min_V_lifo"] for x in rows)}
    return {**{arm: group([r for r in records if r["arm"] == arm]) for arm in ARMS}, "all": group(records)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, type=Path)
    parser.add_argument("--check", type=Path)
    opt = parser.parse_args()
    try:
        slots = source_words({name: pinned(opt.repo, name) for name in PINS})
        records = [{"arm": arm, "case": case, "label": r, **slot_analysis(w)}
                   for (arm, case, r), w in sorted(slots.items())]
        result = {"git_commit": COMMIT, "binding_counts": {"dsh_k_length_and_digest": 15,
                  "codex_alias_and_lines_and_pooled_tool_counts": 15}, "exhaustive_small": check_small(),
                  "totals": summarize(records), "block_columns": ["first_R", "last_R", "match_count_decimal",
                  "U_fixed", "min_V_lifo", "max_V_fifo"], "slot_results": records}
        # One line per slot, retaining ordinal witnesses without large pretty-printed vectors.
        slots_end = result.pop("slot_results")
        head = json.dumps(result, ensure_ascii=False, indent=2)[:-2]
        tail = ",\n".join("    " + json.dumps(row, ensure_ascii=False, separators=(",", ":")) for row in slots_end)
        text = (head + ',\n  "slot_results": [\n' + tail + "\n  ]\n}\n").encode("utf-8")
        if opt.check is not None:
            need(opt.check.read_bytes() == text, "saved result bytes differ from pinned recomputation")
            print("OK: pinned source bindings, exact ordinals and exhaustive small validation")
        else:
            sys.stdout.buffer.write(text)
        return 0
    except Invalid as e:
        print(f"UNKNOWN: {e}", file=sys.stderr)
    except subprocess.SubprocessError:
        print("UNKNOWN: pinned local Git objects unavailable (no network)", file=sys.stderr)
    except (OSError, TypeError, ValueError, KeyError, ArithmeticError):
        print("UNKNOWN: source or checked result cannot be decoded safely", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
