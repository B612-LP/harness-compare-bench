#!/usr/bin/env python3
"""Independently expose formal Codex source pointers against exact-workdir candidates."""
from collections import Counter
import json
from pathlib import Path
import sys

from reproduce import BASE, TASKS, digest, fixed, jsonl, meter, need, one, parse, workspace_slot


def registry_view(src):
    registered = parse(src[BASE + '/formal-a1-events.json'])['events']
    case_names = {case: f'Q{index}' for index, case in enumerate(TASKS, 1)}
    chosen = {}
    retained = []
    for case in TASKS:
        base = f'{BASE}/runs/codex__{case}'
        event = one([r for r in registered if r['category'] == 'product_run' and r['case_id'] == case and r['product'] == 'codex'], 'one formal slot')
        wd = workspace_slot(parse(src[base + '/meta.json']), event, 'codex', case, src, base)
        possible = [k for k in src if k.startswith(base + '/agent-session/') and k.endswith('.jsonl')]
        candidate = {}
        for path in possible:
            header = one([r for r in jsonl(src[path]) if r['type'] == 'session_meta'], 'one archive header')
            candidate[path] = header['payload']['cwd']
        valid_path = one([path for path in possible if candidate[path] == wd], 'unique retained candidate')
        chosen[case] = valid_path
        pointer = one([r for r in event['sources'] if r['path'] in possible], 'one archive pointer in fixed slot')
        path = pointer['path']
        need(digest(src[path]) == pointer['sha256'], 'registry digest mismatch')
        retained.append((case, path, path == valid_path))
    table = []
    for case, path, agrees in retained:
        owners = [case_names[k] for k, selected in chosen.items() if src[path] == src[selected]]
        need(len(owners) == 1 and agrees == (owners[0] == case_names[case]), 'archive peer mapping')
        table.append({'slot': case_names[case], 'registry_points_to_selected': agrees, 'registered_object_equal_to_retained_slot': owners[0]})
    c = sum(row['registry_points_to_selected'] for row in table)
    need(c == 3 and [r['slot'] for r in table if not r['registry_points_to_selected']] == ['Q2', 'Q4'], 'frozen conflict positions')
    # Sensitivity adds one Codex prerequisite; the DSH rule stays fixed.
    primary = meter(src)['runs']
    need([row['case'] for row in primary] == list(TASKS), 'primary roster')
    codex, all_slots, cross = Counter(), Counter(), Counter()
    for native, pointer in zip(primary, table):
        eligible = pointer['registry_points_to_selected']
        state = native['codex']['main_single'] if eligible else 'unknown'
        codex[state] += 1
        all_slots.update((state, native['dsh']['main_single']))
        cross[native['main_c_d'] if eligible else 'unknown'] += 1
    return {'codex': table, 'strict_codex': dict(codex),
            'strict_all': dict(all_slots), 'strict_cross': dict(cross)}


if __name__ == '__main__':
    root = Path(sys.argv[1] if len(sys.argv) == 2 else '.').resolve()
    print(json.dumps(registry_view(fixed(root,Path(__file__).with_name('pins.json'))), indent=2, sort_keys=True))
