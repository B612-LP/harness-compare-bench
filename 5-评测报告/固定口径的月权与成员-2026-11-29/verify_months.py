#!/usr/bin/env python3
"""Read five pinned public Git blobs locally; emit q49 aggregate statistics only."""

import argparse
from calendar import monthrange
from collections import defaultdict
import csv
from fractions import Fraction as F
from hashlib import sha256
import io
from itertools import combinations
import json
from math import comb
import os
from pathlib import Path
import re
import subprocess
import sys

COMMIT = "2297074a0db904e71bb03bb0fa645ebd6b332cd9"
BASE = "2-用例/dabstep-payments-10/"
PINS = {
    "payments": (BASE + "inputs/payments.csv", "2738109e3c4b2e9c2f6e002a1e9684ef18943c52",
                 23581339, "5fbb26210a45427d7a6560cfab3a362a08e4067f27cd03695f211a51c47ffc25"),
    "questions": (BASE + "inputs/questions.jsonl", "b8fa10c1f744a7571d63d6d902e8df2609c0da28",
                  3889, "d99d3109e216b8e091d478602fce7cb687b47c40338ce8d016300c9ee7013730"),
    "manual": (BASE + "inputs/manual.md", "4014995e5841b0fc10811bea3dd7c872668178e3",
               22127, "bb7f4ca6fdc759af1f480702b3a3b12e17e9293b0d38a1dbfbbc8ffc1e572d2c"),
    "truth": (BASE + "truth.json", "e021fbbc8d3f2ecd5e946fc8d0e1ca6f2e93b5df",
              5854, "9e6e395fc7b0e5cf60238b8c3ab30fdaa399422fc047f554f0198488156e46d8"),
    "baseline": ("5-评测报告/任务口径与可见过程-2026-11-15/README.md", "9020f1c527eb1ebe175dc6a9d8d9d274da39b99f",
                 5821, "6d9413008f72eaf439aef19a90411c6c9adf09dde5cf36b70e08532a4e6f62f6"),
}
FIELDS = ("day_of_year", "ip_country", "eur_amount", "has_fraudulent_dispute")
OPTIONS = ("NL", "BE", "ES", "FR")
MONTHS = tuple(m for m in range(1, 13) for _ in range(monthrange(2023, m)[1]))
CENT = re.compile(r"([0-9]+)(?:\.([0-9]{1,2}))?")
DAY = re.compile(r"[0-9]{1,3}")
COUNTRY = re.compile(r"[A-Z]{2}")
EXPECTED_ANNUAL_CENTS_FRAUD_VOLUME = {"NL": (32913408, 270190713), "BE": (26383385, 215047354)}


class Invalid(ValueError):
    pass


def need(ok, message):
    if not ok:
        raise Invalid(message)


def git(repo, *args):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    env.update(GIT_OPTIONAL_LOCKS="0", GIT_NO_LAZY_FETCH="1", GIT_ALLOW_PROTOCOL="",
               GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull)
    return subprocess.run(["git", "--no-pager", "--no-replace-objects", "-c", "protocol.allow=never",
                           "-C", str(repo), *args], env=env, check=True, capture_output=True, timeout=15).stdout


def pin(repo, name):
    path, oid, size, digest = PINS[name]
    got = git(repo, "rev-parse", "--verify", "--end-of-options", f"{COMMIT}:{path}")
    need(got.strip() == oid.encode("ascii"), f"wrong Git tree object ({name})")
    b = git(repo, "cat-file", "blob", oid)
    need(len(b) == size and sha256(b).hexdigest() == digest, f"wrong object size or SHA-256 ({name})")
    return b


def unique(pairs):
    d = dict(pairs)
    need(len(d) == len(pairs), "duplicate JSON object key")
    return d


def source_context(docs):
    q49 = []
    for line in docs["questions"].decode("utf-8").splitlines():
        q = json.loads(line, object_pairs_hook=unique)
        if q.get("task_id") == "49":
            q49.append(q.get("question"))
    need(q49 == ["What is the top country (ip_country) for fraud? A. NL, B. BE, C. ES, D. FR"],
         "q49 question or options differ from the frozen question")
    need(docs["manual"].decode("utf-8").splitlines()[224] ==
         "Fraud is defined as the ratio of fraudulent volume over total volume.",
         "manual line 225 is not the pinned volume definition")
    truth = json.loads(docs["truth"].decode("utf-8"), object_pairs_hook=unique)
    need(truth["gold"]["49"] == "B. BE", "historical q49 option differs from frozen context")
    for k in ("payments", "questions", "manual"):
        path, _, count, digest = PINS[k]
        fn = path.rsplit("/", 1)[-1]
        need(truth["input_bytes"][fn] == count and truth["input_sha256"][fn] == digest,
             "published truth metadata does not bind the three q49 fixture bytes")
    baseline = docs["baseline"].decode("utf-8").splitlines()
    need("q49" in baseline[6] and "329,134.08 / 2,701,907.13" in baseline[10] and
         "263,833.85 / 2,150,473.54" in baseline[11], "prior report missing q49 annual volume anchors")


def cents(text):
    a = CENT.fullmatch(text)
    need(a is not None, "invalid amount: expected nonnegative decimal integer cents")
    return int(a[1]) * 100 + int((a[2] or "").ljust(2, "0"))


def positive_rate(cell):
    fraud, volume = cell
    need(type(fraud) is int and type(volume) is int and 0 <= fraud <= volume and volume > 0,
         "invalid or uncovered country-month denominator (not interpreted as zero)")
    return F(fraud, volume)


def aggregate(raw):
    cells = defaultdict(lambda: [[0, 0] for _ in range(12)])
    with io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8", newline="") as text:
        reader = csv.reader(text, strict=True)
        hdr = next(reader)
        need(len(hdr) == len(set(hdr)) and all(k in hdr for k in FIELDS), "CSV schema mismatch")
        i, j, k, m = [hdr.index(s) for s in FIELDS]
        count, min_day, max_day = 0, 366, 0
        for row in reader:
            need(len(row) == len(hdr), "CSV shape mismatch; no row trimmed")
            day, country, amount, flag = row[i], row[j], row[k], row[m]
            need(DAY.fullmatch(day) is not None and 1 <= int(day) <= len(MONTHS),
                 "day outside frozen integer 1..365 domain; no row trimmed")
            need(COUNTRY.fullmatch(country) is not None and flag in {"True", "False"},
                 "missing or noncanonical country or fraud flag; no row trimmed")
            n = int(day)
            value = cents(amount)
            pair = cells[country][MONTHS[n - 1] - 1]
            pair[1] += value
            if flag == "True":
                pair[0] += value
            count += 1
            min_day, max_day = min(min_day, n), max(max_day, n)
    need(count == 138236 and len(cells) == 8 and set(OPTIONS) <= cells.keys(),
         "frozen row count or country coverage mismatch")
    for months in cells.values():
        for cell in months:
            positive_rate(cell)
    for country, exact in EXPECTED_ANNUAL_CENTS_FRAUD_VOLUME.items():
        need(tuple(map(sum, zip(*cells[country]))) == exact, "q49 baseline amounts differ from frozen annual cents")
    return dict(sorted(cells.items())), {"rows": count, "countries": len(cells), "month_cells_positive": 96,
                                       "observed_day_range": [min_day, max_day]}


def weighting(volumes):
    tot = sum(volumes)
    need(tot > 0 and all(v >= 0 for v in volumes), "invalid weights")
    return [F(v, tot) for v in volumes]


def dot(a, b):
    need(len(a) == len(b), "weight shape does not match month rates")
    return sum((x * y for x, y in zip(a, b)), F())


def ranked(values, arms):
    result = []
    groups = defaultdict(list)
    for country in sorted(arms):
        groups[values[country]].append(country)
    for value in sorted(groups, reverse=True):
        result.append(groups[value])
    return result


def summary_rates(values):
    return {"rate": values, "ranking_options": ranked(values, OPTIONS), "ranking_all_8": ranked(values, values)}


def sign(x):
    return "positive" if x > 0 else "negative" if x < 0 else "equal"


def symmetric(weights_b, weights_n, rates_b, rates_n):
    d = [b - n for b, n in zip(rates_b, rates_n)]
    mean_weight = [(b + n) / 2 for b, n in zip(weights_b, weights_n)]
    weight_gap = [b - n for b, n in zip(weights_b, weights_n)]
    mean_rate = [(b + n) / 2 for b, n in zip(rates_b, rates_n)]
    within = dot(mean_weight, d)
    mix = dot(weight_gap, mean_rate)
    actual = dot(weights_b, rates_b) - dot(weights_n, rates_n)
    need(actual == within + mix, "symmetric accounting does not exactly add up")
    return {"annual_gap": actual, "within_common_mean_weight": within, "composition": mix,
            "mean_weight": mean_weight, "own_weight_BE_minus_NL": weight_gap,
            "within_contributions": [w * x for w, x in zip(mean_weight, d)],
            "mix_contributions": [w * x for w, x in zip(weight_gap, mean_rate)]}


def tv_tie(d):
    n = len(d)
    need(n > 0, "no supported month for common weight")
    u = [F(1, n)] * n
    s = dot(u, d)
    sgn = 1 if s >= 0 else -1
    g = [sgn * x for x in d]
    if not s:
        return {"status": "already_tied", "tv": F(), "weights": u, "moves": [], "equal_gap": s}
    receiver = min(range(n), key=lambda i: (g[i], i))
    if g[receiver] > 0:
        return {"status": "unreachable_strict_one_sign", "equal_gap": s}
    ordered = sorted((i for i in range(n) if i != receiver), key=lambda i: (-g[i], i))
    left = abs(s)
    w, moves, cost = u.copy(), [], F()
    for i in ordered:
        slope = g[i] - g[receiver]
        if not slope or left == 0:
            break
        amount = min(u[i], left / slope)
        w[i] -= amount
        w[receiver] += amount
        moves.append({"donor_month": i + 1, "receiver_month": receiver + 1, "mass": amount,
                      "gain_per_mass_in_oriented_gap": slope})
        left -= amount * slope
        cost += amount
    actual_tv = sum(abs(x - y) for x, y in zip(w, u)) / 2
    need(left == 0 and dot(d, w) == 0 and sum(w) == 1 and min(w) >= 0 and cost == actual_tv,
         "tie TV witness did not exactly reach zero on the simplex")
    certificate_gain = abs(s)
    prior_cost = sum((m["mass"] for m in moves[:-1]), F())
    prior_gain = sum((m["mass"] * m["gain_per_mass_in_oriented_gap"] for m in moves[:-1]), F())
    need(prior_gain < certificate_gain and moves[-1]["gain_per_mass_in_oriented_gap"] > 0 and
         all(m["mass"] == F(1, n) for m in moves[:-1]), "invalid TV optimality certificate")
    return {"status": "tie_only_no_opposite_sign" if g[receiver] == 0 else "tie_and_opposite_sign_feasible",
            "equal_gap": s, "tv": cost, "weights": w, "tied_gap": dot(w, d), "moves": moves,
            "last_segment": {"prior_mass": prior_cost, "prior_gain": prior_gain,
                             "slope": moves[-1]["gain_per_mass_in_oriented_gap"], "target": certificate_gain}}


def by_subset(be, nl):
    n = len(be)
    need(n == len(nl) and n > 0, "bad subset dimensions")
    by_size = {}
    omissions, first_nonpositive = [], []
    mn, mx = None, None
    for k in range(n, 0, -1):
        counts = {key: 0 for key in ("positive", "negative", "equal")}
        witnesses_same_size = []
        for keep in combinations(range(n), k):
            fb, vb = map(sum, zip(*(be[i] for i in keep)))
            fn, vn = map(sum, zip(*(nl[i] for i in keep)))
            rb, rn = positive_rate((fb, vb)), positive_rate((fn, vn))
            gap = rb - rn
            counts[sign(gap)] += 1
            mn = gap if mn is None else min(mn, gap)
            mx = gap if mx is None else max(mx, gap)
            if k == n - 1 or (gap <= 0 and not first_nonpositive):
                witness = {"omitted_months": [i + 1 for i in range(n) if i not in keep],
                           "rates_BE_NL": [rb, rn], "gap": gap}
                if k == n - 1:
                    omissions.append(witness)
                if gap <= 0 and not first_nonpositive:
                    witnesses_same_size.append(witness)
        need(sum(counts.values()) == comb(n, k), "subset universe was not completely accounted for")
        by_size[str(k)] = counts
        if witnesses_same_size:
            first_nonpositive = witnesses_same_size
    totals = {key: sum(counts[key] for counts in by_size.values()) for key in ("positive", "negative", "equal")}
    need(sum(totals.values()) == (1 << n) - 1 and (n == 1 or len(omissions) == n), "missing subset or leave-one-out result")
    return {"all_sign_counts": totals, "by_number_retained": by_size,
            "omit_one_month": sorted(omissions, key=lambda w: w["omitted_months"]),
            "minimum_omissions_to_nonpositive": (len(first_nonpositive[0]["omitted_months"])
                                                if first_nonpositive else None),
            "first_nonpositive_witnesses": sorted(first_nonpositive, key=lambda w: w["omitted_months"]),
            "extreme_gaps": [mn, mx]}


def controls():
    sim_be, sim_nl = [(180, 900), (90, 100)], [(10, 100), (720, 900)]
    sb, sn = [positive_rate(x) for x in sim_be], [positive_rate(x) for x in sim_nl]
    sa = F(270, 1000) - F(730, 1000)
    sd = [x - y for x, y in zip(sb, sn)]
    sim = symmetric(weighting([900, 100]), weighting([100, 900]), sb, sn)
    need(all(x == F(1, 10) for x in sd) and sim["annual_gap"] == sa < 0 and
         tv_tie(sd)["status"] == "unreachable_strict_one_sign", "Simpson control failed")
    tiny_be, tiny_nl = [(499900, 1000000), (500101, 1000000)], [(500000, 1000000)] * 2
    td = [positive_rate(x) - positive_rate(y) for x, y in zip(tiny_be, tiny_nl)]
    cut = tv_tie(td)
    subset = by_subset(tiny_be, tiny_nl)
    before, after = cut["tv"] - F(1, 10000), cut["tv"] + F(1, 10000)
    moved_gap = lambda x: dot([F(1, 2) + x, F(1, 2) - x], td)
    need(sum(td) / 2 == F(1, 2000000) and cut["tv"] == F(1, 402) and
         moved_gap(before) > 0 == moved_gap(cut["tv"]) > moved_gap(after) and
         subset["minimum_omissions_to_nonpositive"] == 1 and subset["first_nonpositive_witnesses"][0]["omitted_months"] == [2],
         "tiny-positive, one-removal and exact TV control failed")
    neg = tv_tie([-d for d in td])
    already = tv_tie([F(-1, 4), F(1, 4)])
    boundary = tv_tie([F(0), F(1, 4)])
    all_equal_subsets = by_subset([(1, 4), (2, 8)], [(2, 8), (1, 4)])
    need(cut["tv"] == neg["tv"] and cut["weights"] == neg["weights"] and already["tv"] == 0 and
         boundary["tv"] == F(1, 2) and boundary["status"] == "tie_only_no_opposite_sign" and
         all_equal_subsets["all_sign_counts"]["equal"] == 3 and
         ranked({"X": F(2, 4), "Y": F(1, 2)}, ("Y", "X")) == [["X", "Y"]], "ties or TV edge controls failed")
    try:
        positive_rate((0, 0))
    except Invalid:
        pass
    else:
        raise Invalid("zero denominator accepted")
    return {"simpson_all_monthly_BE_advantage": {"monthly_gaps": sd, "own_mix_annual_gap": sa,
                    "common_tie_unreachable": True},
            "tiny_annual_BE_advantage": {"monthly_gaps": td, "annual_gap": sum(td)/2,
                    "omit_month_2_gap": subset["first_nonpositive_witnesses"][0]["gap"], "tie_tv": cut["tv"],
                    "signs_at_tv_minus_1_10000_at_tv_plus_1_10000": [sign(moved_gap(x)) for x in (before, cut["tv"], after)]},
            "empty_denominator_rejected": True, "equal_ranking": [["X", "Y"]], "equal_subsets_count": 3,
            "equal_weight_tie_tv": already["tv"], "strict_one_side_plus_zero_tie_only_tv": boundary["tv"],
            "negative_equal_gap_orientation_tested": True}


def analyze(cells):
    rates = {c: [positive_rate(x) for x in months] for c, months in cells.items()}
    volumes = {c: [x[1] for x in months] for c, months in cells.items()}
    own = {c: weighting(v) for c, v in volumes.items()}
    annual_cells = {c: tuple(map(sum, zip(*x))) for c, x in cells.items()}
    period = {c: positive_rate(x) for c, x in annual_cells.items()}
    need(period == {c: dot(own[c], rates[c]) for c in rates}, "annual period disagrees with own-month weighted rate")
    monthly = [summary_rates({c: rs[i] for c, rs in rates.items()}) for i in range(12)]
    d = [b - n for b, n in zip(rates["BE"], rates["NL"])]
    common_weights = {"equal_months": [F(1, 12)] * 12,
                      "pooled_BE_NL_volume": weighting([a+b for a,b in zip(volumes["BE"], volumes["NL"])]),
                      "pooled_all_8_volume": weighting(list(map(sum, zip(*volumes.values()))))}
    decomp = symmetric(own["BE"], own["NL"], rates["BE"], rates["NL"])
    common_weights["mean_BE_NL_own_weights"] = decomp["mean_weight"]
    def common(w):
        values = {c: dot(w, r) for c, r in rates.items()}
        need(sum(w) == 1 and min(w) >= 0 and values["BE"]-values["NL"] == dot(w, d),
             "common weight or BE−NL gap validation failed")
        return {"weights": w, "BE_minus_NL": dot(w, d), **summary_rates(values)}
    frontier = lambda f: {"gap": f(d), "months": [m for m, x in enumerate(d, 1) if x == f(d)]}
    nearest = min(map(abs, d))
    def closest(test):
        subset = [x for x in d if test(x)]
        if not subset:
            return None
        y = min(subset, key=abs)
        return {"gap": y, "months": [m for m, x in enumerate(d, 1) if x == y]}
    return {"monthly_cells_fraud_volume_cents": cells, "annual_cells_fraud_volume_cents": annual_cells,
            "annual_own_volume_weighted": {"weights": own, "BE_minus_NL": decomp["annual_gap"], **summary_rates(period)},
            "monthly_rankings_1_through_12": monthly,
            "month_pair_BE_minus_NL": {"deltas": d, "by_sign": {s: [i for i, x in enumerate(d, 1) if sign(x) == s]
                     for s in ("positive", "negative", "equal")}, "minimum": frontier(min), "maximum": frontier(max),
                     "nearest_abs": [{"month": m, "gap": x} for m, x in enumerate(d, 1) if abs(x) == nearest],
                     "nearest_positive": closest(lambda x: x > 0), "nearest_negative": closest(lambda x: x < 0)},
            "common_calendars": {kind: common(w) for kind, w in common_weights.items()},
            "symmetric_BE_NL_decomposition": decomp, "common_weight_tie_from_equal": tv_tie(d),
            "within_arm_own_weights_on_common_subsets_BE_NL": by_subset(cells["BE"], cells["NL"])}


def frac(obj):
    if isinstance(obj, F):
        return f"{obj.numerator}/{obj.denominator}"
    raise TypeError


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--repo", required=True, type=Path)
    p.add_argument("--check", type=Path)
    a = p.parse_args()
    try:
        docs = {k: pin(a.repo, k) for k in PINS}
        source_context(docs)
        cells, coverage = aggregate(docs["payments"])
        result = {"pinned_commit": COMMIT, "calendar_convention": "2023 nonleap 1-based (not an observed year)",
                  "coverage": coverage, "option_codes": OPTIONS, "analysis": analyze(cells), "synthetic_controls": controls()}
        encoded = (json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True, default=frac) + "\n").encode("utf-8")
        if a.check is not None:
            need(a.check.read_bytes() == encoded, "saved result differs from pinned reconstruction")
            print("OK: pinned fixtures, calendar and exact q49 aggregate bytes")
        else:
            sys.stdout.buffer.write(encoded)
        return 0
    except Invalid as e:
        print(f"UNKNOWN: {e}", file=sys.stderr)
    except subprocess.SubprocessError:
        print("UNKNOWN: pinned local Git object unavailable (no network)", file=sys.stderr)
    except (TypeError, ValueError, ArithmeticError, OSError, KeyError, IndexError, StopIteration, csv.Error):
        print("UNKNOWN: invalid or unreadable input; no row details retained or printed", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
