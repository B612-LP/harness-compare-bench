#!/usr/bin/env python3
"""Check the public Responses aggregate; this program does not open captures."""
import argparse
from collections import Counter
from itertools import product
import json
from pathlib import Path

# shape, literal reference kind, store, number of typed calls/results per target
PROFILE = {
    'original': ('explicit', 'absent', False, (1, 1)),
    'store_only': ('explicit', 'absent', True, (1, 1)),
    'full_right': ('explicit', 'local_W', False, (1, 1)),
    'results_right': ('result_only', 'local_W', False, (0, 1)),
    'results_other': ('result_only', 'other_W', False, (0, 1)),
    'results_absent': ('result_only', 'absent', False, (0, 1)),
    'results_null': ('result_only', 'null', False, (0, 1)),
    'results_empty_ref': ('result_only', 'empty', False, (0, 1)),
    'results_right_store_true': ('result_only', 'local_W', True, (0, 1)),
    'empty_right': ('empty', 'local_W', False, (0, 0)),
    'missing_input_right': ('unknown', 'local_W', False, None),
    'unknown_item_right': ('unknown', 'local_W', False, None),
    'duplicate_ref': ('unknown', 'unknown', None, None),
}


def need(check, reason):
    if not check:
        raise ValueError(reason)


def uniform_records(n):
    out = {}
    for label, (shape, ref, store, per_target) in PROFILE.items():
        out[label] = {
            'source': 'historical_capture' if label == 'original' else 'offline_derivative',
            'strict_json': label != 'duplicate_ref',
            'input_shape': shape,
            'pointer': ref,
            'store': store,
            'visible_counts': None if per_target is None else [x*n for x in per_target],
            'target_counts': None if per_target is None else [list(per_target) for _ in range(n)],
            'old_inline_profile_supported': label == 'original',
            'downstream_resolution': None,
        }
    return out


def expected_grid():
    for acceptance, bridge, complete, observed in product((False, True), repeat=4):
        if not (acceptance and bridge):
            finding = 'unknown'
        elif observed:
            finding = 'present'
        elif complete:
            finding = 'absent'
        else:
            finding = 'unknown'
        yield {'accepted_with_proof': acceptance, 'resolver_same_endpoint_and_source': bridge,
               'roster_complete': complete, 'target_in_resolver_evidence': observed, 'target_status': finding,
               'group_roster_supported': acceptance and bridge and complete}


def same_tree(a, b):
    return json.dumps(a, sort_keys=True, allow_nan=False) == json.dumps(b, sort_keys=True, allow_nan=False)


def reproduce(doc):
    need(set(doc) == {'schema', 'parents', 'original_pieces', 'definitions', 'capture', 'same_bytes', 'synthetic_target'}, 'unexpected release shape')
    need(doc['schema'] == 'responses-reference-public-v1' and doc['parents'] == 2 and doc['original_pieces'] == 10, 'parent census')
    need(same_tree(doc['capture'], {'R1': uniform_records(1), 'R2': uniform_records(2)}), 'capture projection differs')
    expected = [dict(slot=p, variant=v, three_observed_bodies_byte_identical=True, latent_hypotheses_distinct=True,
                     downstream_adjudicable=False) for p in ('R1','R2') for v in ('results_right','empty_right')]
    need(same_tree(doc['same_bytes'], expected), 'same-byte conclusion promoted or incomplete')
    need(same_tree(doc['synthetic_target'], list(expected_grid())), 'synthetic grid differs')
    histogram = Counter(r['target_status'] for r in doc['synthetic_target'])
    return dict(parents=2, historical_views=2, offline_derivatives=24, local_target_views=26,
                old_profile_admitted=2, actual_downstream_known=0, same_bytes_hypotheses=4,
                synthetic_grid_status=dict(histogram), synthetic_group_support=sum(r['group_roster_supported'] for r in doc['synthetic_target']))


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('projection', type=Path, nargs='?', default=Path(__file__).with_name('projection.json'))
    args = ap.parse_args()
    print(json.dumps(reproduce(json.loads(args.projection.read_text(encoding='utf-8'))), sort_keys=True))
