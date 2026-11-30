#!/usr/bin/env python3
"""Reproject the sealed visible-source positions without assuming window-terminal LF ownership."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

from reproduce import ARMS, CASES, cross, digest, fixed, intersect, jobject, need, union

AUTHOR_SHA = 'fdca152637f3e582e840d44781abb881be52ee8d265ea042207fd814079459a6'
BASE = Path(__file__).resolve().parent
LEDGER = ('intersection_bytes', 'codex_only_bytes', 'dsh_only_bytes')
DIRECTIONS = ('codex_only', 'dsh_only')


def project(author, source, excluded):
    declared = {case['case']: case for case in author['cases']}
    need(len(author['cases']) == len(declared) and set(declared) == set(CASES), 'sensitivity_case_scope')
    result_cases, changed_windows, changed_files, seen = {}, [], [], set()
    author_status, conservative_status = Counter(), Counter()
    for name in CASES:
        case = declared[name]
        before, after, common_without_lf = Counter(), Counter(), 0
        for row in case['files']:
            path = row['source_path']
            need(path.startswith(f'2-用例/{name}/inputs/') and path not in seen, 'sensitivity_source_join')
            seen.add(path)
            source_bytes = source.get(path)
            arms = {}
            for arm in ARMS:
                original = row[arm]
                remaining = []
                for witness in original['witnesses']:
                    spans = witness['intervals']
                    need(type(source_bytes) is bytes and all(0 <= lo < hi <= len(source_bytes) for lo, hi in spans),
                         'sensitivity_source_bound')
                    if witness['codec'].endswith('_nl_ba'):
                        need(arm == 'codex' and len(spans) == 1, 'unexpected_numbered_shape')
                        lo, hi = spans[0]
                        need(source_bytes[hi-1:hi] == b'\n', 'numbered_boundary_not_lf')
                        changed_windows.append({'case': name, 'path': path,
                          'call_line': witness['call_line'], 'result_line': witness['result_line'],
                          'terminal_position': [hi-1, hi], 'at_source_eof': hi == len(source_bytes)})
                        remaining.extend([[lo, hi-1]] if lo < hi-1 else [])
                    else:
                        remaining.extend(spans)
                need(union(z for w in original['witnesses'] for z in w['intervals']) == original['union'], 'witness_union_join')
                arms[arm] = dict(original, main_union=union(remaining) if original['main_union'] is not None else None)
            a, b = row['main_comparison'], cross(arms['codex'], arms['dsh'], path in excluded, source_bytes)
            need(a == cross(row['codex'], row['dsh'], path in excluded, source_bytes), 'sealed_projection_partition')
            author_status[a['status']] += 1
            conservative_status[b['status']] += 1
            if a != b:
                changed_files.append({'case': name, 'path': path, 'numbered_output_boundary_counted': a,
                                      'numbered_output_boundary_not_assigned': b})
            for k in LEDGER:
                before[k] += a.get(k, 0)
                after[k] += b.get(k, 0)
            if any(source_bytes[lo:hi].replace(b'\n', b'') for k in DIRECTIONS
                   for lo,hi in intersect(a.get(k, []), b.get(k, []))):
                common_without_lf += 1
        need(len(case['files']) == CASES[name], 'sensitivity_asset_count')
        canonical = case['comparison_byte_counts']
        need(canonical is None or dict(before) == canonical, 'sensitivity_case_totals')
        result_cases[name] = {'numbered_output_boundary_counted': canonical,
          'numbered_output_boundary_not_assigned': dict(after) if canonical is not None else None,
          'non_lf_same_direction_difference_paths': common_without_lf}
    need(set(source).issuperset(seen-excluded) and len(seen) == 38, 'sensitivity_total_asset_count')
    return {'schema': 'formal-visible-positions-numbered-window-lf-sensitivity/1', 'author_projection_sha256': AUTHOR_SHA,
            'non_lf_same_direction_difference_paths': sum(v['non_lf_same_direction_difference_paths'] for v in result_cases.values()),
            'statuses': {'numbered_output_boundary_counted': dict(author_status),
                         'numbered_output_boundary_not_assigned': dict(conservative_status)},
            'cases': result_cases, 'changed_witness_boundaries': changed_windows, 'changed_files': changed_files}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, default=Path.cwd())
    parser.add_argument('--pins', type=Path, default=BASE/'pins.json')
    parser.add_argument('--projection', type=Path, default=BASE/'projection.json')
    args = parser.parse_args()
    try:
        raw = args.projection.read_bytes()
        need(digest(raw) == AUTHOR_SHA, 'sealed_author_projection_sha256')
        source, _, excluded = fixed(args.repo, args.pins)
        result = project(jobject(raw), source, excluded)
    except (ValueError, KeyError, TypeError, OSError, UnicodeError) as exc:
        print(f'sensitivity refused: {exc}', file=sys.stderr)
        return 1
    sys.stdout.buffer.write((json.dumps(result, sort_keys=True, ensure_ascii=False, indent=2, allow_nan=False)+'\n').encode('utf-8'))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
