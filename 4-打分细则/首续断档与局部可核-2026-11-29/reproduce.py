"""Recount a public projection; never open historical capture data."""
import json
from pathlib import Path

CLAIMS = (
    'W_wire', 'W_main', 'H_body', 'H_relative', 'H_first', 'First_keys',
)


def check(ok, what):
    if not ok:
        raise ValueError(what)


def minimal(values):
    return sorted((a for a in values if not any(b < a for b in values)),
                  key=lambda a: (len(a), sorted(a)))


def study(path):
    doc = json.loads(path.read_bytes())
    check(doc['schema'] == 'fixed-first-continuation-packet-loss-projection-v1', 'schema')
    check(doc['claim_order'] == list(CLAIMS), 'claim order')
    slots = doc['slots']
    check(set(slots) == {'chat-1', 'chat-2', 'responses-1', 'responses-2'}, 'slots')
    per_slot = {}
    missing_total = wrong_total = local_without_last = 0
    for slot, row in sorted(slots.items()):
        files = ['Wm', 'Wq', 'Ws']
        if slot.startswith('chat-'):
            files += ['Am', 'Aq']
        files += ['Hm', 'Hq']
        check(row['file_order'] == files, (slot, 'file order'))
        values = row['missing_bits']
        n = 1 << len(files)
        check(len(values) == n and values[0] == 63 and values[-1] == 0,
              (slot, 'endpoints'))
        check(all(type(v) is int and 0 <= v < 64 for v in values), (slot, 'enum'))
        missing_total += n
        retained = [frozenset(f for i, f in enumerate(files) if not (m >> i) & 1)
                    for m in range(n)]
        all_files = frozenset(files)
        wrong = [[f, values[1 << i]] for i, f in enumerate(files)]
        check(row['bad_byte_bits'] == wrong, (slot, 'bad-byte equivalence'))
        wrong_total += len(wrong)
        count = 2 if slot == 'responses-2' else 1
        check(row['w_count'] == count and row['h_counts'] == [count, count],
              (slot, 'baseline census'))
        observed_counts = []
        for j, name in enumerate(CLAIMS):
            supported = [a for a, v in zip(retained, values) if (v >> j) & 1]
            broken = [all_files - a for a, v in zip(retained, values) if not (v >> j) & 1]
            minimal_supports = minimal(supported)
            minimal_drops = minimal(broken)
            expected = [minimal_supports, minimal_drops]
            recorded = [[frozenset(x) for x in row[k][name]] for k in ('supports', 'breaks')]
            check(all(set(x) == set(y) and len(x) == len(y) for x, y in zip(expected, recorded)),
                  (slot, name, 'supports and breaks'))
            check(all(bool((v >> j) & 1) == any(s <= a for s in minimal_supports)
                      for a, v in zip(retained, values)), (slot, name, 'support monotonicity'))
            check(row['counts'][name] == len(supported), (slot, name, 'support count'))
            observed_counts.append(len(supported))
        check(wrong[2][1] == 28, (slot, 'missing W response'))
        check(wrong[-1][1] == 3, (slot, 'missing H body'))
        if slot.startswith('chat-'):
            check(wrong[3][1] == wrong[4][1] == 15, (slot, 'missing title'))
        local_without_last += sum(bool(v & 4) and not bool(v & 32) for v in values)
        per_slot[slot] = observed_counts
    check(doc['semantic_controls'] == {
        'chat_title_unseen': 15, 'responses_peer_unseen': 7,
        'responses_prefix_near_miss': 7,
    }, 'semantic projection')
    check((missing_total, wrong_total, local_without_last) == (320, 24, 76), 'fixed totals')
    return {'missing_masks': missing_total, 'same_size_wrong_byte_masks': wrong_total,
            'h_body_without_cross_key': local_without_last, 'support_counts': per_slot}


if __name__ == '__main__':
    print(json.dumps(study(Path(__file__).with_name('projection.json')), indent=2, sort_keys=True))
