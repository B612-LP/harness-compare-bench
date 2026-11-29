#!/usr/bin/env python3
"""Recount open offset support from two published, relative-time projections."""
from collections import Counter
import hashlib
import json
from pathlib import Path

ROOT_SHA256 = '4022a56bf56292173320add9d036ec0ba7d616974a7f97ab156f272b83e3090c'
TOOL_SHA256 = 'b36578b759b925dea8ef1ef5d8382a6b120683f36e20f76198b824efdb47925f'


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def load(path, sha):
    blob = path.read_bytes()
    require(hashlib.sha256(blob).hexdigest() == sha, 'projection hash')
    return json.loads(blob)


def join(intervals, *, allow_touch):
    union = []
    for a, b in sorted(intervals):
        require(a <= b, 'reversed interval')
        if a == b:
            continue
        if union and (a < union[-1][1] or (allow_touch and a == union[-1][1])):
            union[-1][1] = max(b, union[-1][1])
        else:
            union.append([a, b])
    return union


def intersect(left, right, *, allow_touch):
    i = j = 0
    candidates = []
    while i < len(left) and j < len(right):
        a, b = left[i]
        c, d = right[j]
        if max(a, c) < min(b, d):
            candidates.append((max(a, c), min(b, d)))
        i += b <= d
        j += d <= b
    return join(candidates, allow_touch=allow_touch)


def shifts(left, right):
    return join(((a-d, b-c) for a, b in left for c, d in right if a < b and c < d), allow_touch=False)


def width(spans):
    return sum(b-a for a, b in spans)


def hull(spans):
    return [[spans[0][0], spans[-1][1]]] if spans else []


def is_inside(interval, arm):
    return len(interval) == 2 and all(type(n) is int for n in interval) and arm[0] <= interval[0] <= interval[1] <= arm[1]


def arm_view(spans, root):
    require(spans == sorted(spans, key=lambda x: x[0]) and all(is_inside(x, root) for x in spans), 'interval/record order')
    events = Counter()
    for a, b in spans:
        events[a] += 1
        events[b] -= 1
    depth = peak = 0
    for t in sorted(events):
        depth += events[t]
        peak = max(peak, depth)
    require(depth == 0, 'interval balance')
    union = join(spans, allow_touch=True)
    return union, {'records': len(spans), 'zero': sum(a == b for a, b in spans), 'sum_ms': width(spans),
                   'union_ms': width(union), 'hull_ms': width(hull(union)), 'peak': peak}


def run(roots, tools):
    require(set(tools) == {'schema', 'records'} and tools['schema'] == 'formal-tool-record-spans-v1', 'tool projection version')
    rr, tt = roots['rows'], tools['records']
    require(len(rr) == len(tt) == 5 and [r['slot'] for r in rr] == [f'Q{i}' for i in range(1, 6)], 'five fixed pairs')
    rows = []
    common = None
    for root, tool in zip(rr, tt):
        require(set(tool) == {'slot', 'task', 'spans_ms'} and (root['slot'], root['task']) == (tool['slot'], tool['task']), 'slot association')
        cw, dw = root['roots_relative_ms']
        cs, ds = tool['spans_ms']
        cu, cv = arm_view(cs, cw)
        du, dv = arm_view(ds, dw)
        source = [[[cw], [dw]], [hull(cu), hull(du)], [cu, du]]
        overlap = [width(intersect(a, b, allow_touch=True)) for a, b in source]
        support = [shifts(a, b) for a, b in source]
        require(all(bool(x) == any(a < 0 < b for a, b in s) for x, s in zip(overlap, support)), 'zero-shift agreement')
        common = support if common is None else [intersect(a, b, allow_touch=False) for a, b in zip(common, support)]
        rows.append({'slot': root['slot'], 'task': root['task'], 'sides': [cv, dv],
                     'zero_shift_root_hull_union_intersection_ms': overlap,
                     'open_shift_for_positive_root_hull_union_ms': support})
    a, b, c = [[0, 2], [8, 10]], [[2, 8]], [[0, 1], [2, 3], [3, 3]]
    require(width(intersect(hull(a), hull(b), allow_touch=True)) == 6 and not intersect(a, b, allow_touch=True), 'hull can overstate')
    require(shifts(c, [[0, 1]]) == [[-1, 1], [1, 3]], 'strict positive excludes isolated contact')
    require(intersect([[-1, 0], [0, 1]], [[-1, 1]], allow_touch=False) == [[-1, 0], [0, 1]], 'common open hole')
    return {'rows': rows, 'common_open_shift_root_hull_union_ms': common}


if __name__ == '__main__':
    here = Path(__file__).resolve().parent
    root = here.parent / '正式根窗的日期标签与归属-2026-11-30' / 'projection.json'
    result = run(load(root, ROOT_SHA256), load(here / 'projection.json', TOOL_SHA256))
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, separators=(',', ':')))
