#!/usr/bin/env python3
"""Post-hoc public-record field inventory. Never executes candidates/checkers."""
import argparse
import hashlib
import json
from pathlib import Path, PurePosixPath

LEDGER = '5-评测报告/证据口径-2026-11-03/source-ledger.public-derived.json'
LEDGER_SHA = '9784e714cd0134cece788fb3d67b080820dcbc0b95be29761123ab623deea420'
CASES = ('bird-ca-schools-15', 'dabstep-payments-10', 'exercism-py-6', 'lcb-recent-hard-4', 'tb-cargo-plan')
PRODUCTS = ('yuanbao', 'doubao', 'workbuddy')


def fail(message):
    raise ValueError(message)


def load(root, path, sha):
    """Read only explicitly anchored public repository regular files."""
    if not isinstance(path, str) or not isinstance(sha, str):
        fail('invalid anchor')
    p = PurePosixPath(path)
    if p.is_absolute() or any(part in ('', '.', '..') for part in p.parts):
        fail('unsafe source path')
    if not path.startswith(('3-表现现场/', '5-评测报告/')):
        fail('source outside public scope')
    current = root
    for part in p.parts:
        current = current / part
        if current.is_symlink():
            fail('symlink in source path')
    raw = current.read_bytes()
    if hashlib.sha256(raw).hexdigest() != sha:
        fail('source sha256 mismatch: ' + path)
    def unique(items):
        d = {}
        for k, v in items:
            if k in d:
                fail('duplicate JSON key')
            d[k] = v
        return d
    return json.loads(raw, object_pairs_hook=unique, parse_constant=lambda _: fail('nonfinite JSON'))


def pointer(doc, ptr):
    if not isinstance(ptr, str) or not ptr.startswith('/events/'):
        fail('invalid event pointer')
    parts = ptr.split('/')
    if len(parts) != 3 or not parts[2].isdigit():
        fail('invalid event pointer')
    return doc['events'][int(parts[2])]


def valid_token(x):
    return type(x) is str and bool(x) and x == x.strip() and '\0' not in x


def compare(identity, values, domains):
    """Classifies only recorded path values, never a physical path or ownership."""
    if identity == 'conflict':
        return 'identity_conflict'
    if identity != 'match':
        return 'unknown_identity'
    present = [i for i, v in enumerate(values) if valid_token(v)]
    for i in present:
        for j in present:
            if i < j and domains[i] is not None and domains[i] == domains[j] and values[i] != values[j]:
                return 'comparable_string_conflict'
    if len(present) != 3 or None in domains or len(set(domains)) != 1:
        return 'unknown_missing_or_domain'
    return 'three_strings_equal_only'


def self_test():
    d = ['same'] * 3
    checks = [
        (compare('conflict', ['/a'] * 3, d), 'identity_conflict'),
        (compare('match', ['/a', None, '/a'], d), 'unknown_missing_or_domain'),
        (compare('match', ['/one/x', '/two/x', '/one/x'], d), 'comparable_string_conflict'),
        (compare('match', ['/other/x'] * 3, d), 'three_strings_equal_only'),
        (compare('match', ['/a'] * 3, ['raw', 'derived', 'raw']), 'unknown_missing_or_domain'),
    ]
    if any(actual != expected for actual, expected in checks):
        fail('in-memory negative control failed')
    # The changed same-value triples cannot prove authentic source attachment;
    # separately pinned source bytes detect an unauthorized modification.
    source = b'{"workspace":"/original"}'
    altered = b'{"workspace":"/other/x"}'
    if hashlib.sha256(source).digest() == hashlib.sha256(altered).digest():
        fail('in-memory digest negative control failed')
    return {'wrong_identity': 'identity_conflict', 'missing': 'unknown_missing_or_domain',
            'same_basename_different_full_path': 'comparable_string_conflict',
            'coherent_three_sided_swap': 'three_strings_equal_only; not authenticated; synthetic modified bytes have different SHA-256',
            'different_domains': 'unknown_missing_or_domain'}


def single(sources, suffix):
    found = [s for s in sources if isinstance(s, dict) and s.get('path', '').endswith(suffix)]
    if len(found) != 1:
        fail('role not unique: ' + suffix)
    return found[0]


def descriptor(ref, ptr, domain, value):
    return {'path': ref['path'], 'sha256': ref['sha256'], 'pointer': ptr,
            'representation_domain': domain, 'field_state': ('present_valid_string' if valid_token(value) else 'missing_or_null' if value is None else 'invalid')}


def inventory(root):
    ledger = load(root, LEDGER, LEDGER_SHA)
    rows = [r for r in ledger['all_formal_attempts'] if r.get('admitted') is True and r.get('track') in ('B_native', 'W_gateway')]
    expected = {(p, c) for p in PRODUCTS for c in CASES}
    if len(rows) != 15 or {(r['product'], r['case']) for r in rows} != expected:
        fail('formal slot set not 15 unique product/case pairs')
    results = []
    for row in rows:
        product, case = row['product'], row['case']
        if row['track'] != ('W_gateway' if product == 'workbuddy' else 'B_native'):
            fail('track/product mismatch')
        eventref = row['source']
        event = pointer(load(root, eventref['path'], eventref['sha256']), eventref['pointer'])
        identity = event.get('identity', {}).get('value', {})
        if (event.get('event_id'), event.get('product'), event.get('case_id'), identity.get('run_id'),
            identity.get('product'), identity.get('case_id')) != (row['event_id'], product, case, row['run_id'], product, case):
            fail('event identity mismatch: ' + row['event_id'])
        sources = event['sources']
        stdout_ref = single(sources, '/checker.stdout.json')
        receipt_ref = single(sources, '/score-receipt.json')
        meta_ref = single(sources, '/meta.json')
        score_refs = row['score_source_refs']
        if len(score_refs) != 1 or any(score_refs[0].get(k) != receipt_ref.get(k) for k in ('path', 'sha256')) or score_refs[0].get('pointer') != '/score':
            fail('receipt source assignment mismatch')
        out = load(root, stdout_ref['path'], stdout_ref['sha256'])
        rec = load(root, receipt_ref['path'], receipt_ref['sha256'])
        meta = load(root, meta_ref['path'], meta_ref['sha256'])
        mid = meta.get('identity', {})
        if (mid.get('event_id'), mid.get('run_id'), mid.get('product'), mid.get('case_id')) != (row['event_id'], row['run_id'], product, case):
            fail('meta identity mismatch: ' + row['event_id'])
        if out.get('case') != case:
            fail('stdout case mismatch: ' + row['event_id'])
        if rec.get('score') != row.get('score'):
            fail('recorded score does not match ledger')
        if product == 'yuanbao':
            native_ref = single(sources, '/yuanbao-run_meta.json')
            native = load(root, native_ref['path'], native_ref['sha256'])
            if native.get('product') != 'yuanbao-expert-web':
                fail('yuanbao native identity mismatch')
            slot = native.get('cases', {}).get(case, {})
            native_value = slot.get('run_dir') if isinstance(slot, dict) else None
            native_ptr = '/cases/' + case + '/run_dir'
            domains = ['B-recorded-workspace'] * 3
        elif product == 'doubao':
            native_ref = single(sources, '/doubao-' + case + '-run_meta.json')
            native = load(root, native_ref['path'], native_ref['sha256'])
            if (native.get('product'), native.get('case')) != ('doubao', case):
                fail('doubao native identity mismatch')
            native_value = native.get('workspace')
            native_ptr = '/workspace'
            domains = ['B-recorded-workspace'] * 3
        else:
            native_ref = meta_ref
            native_value = meta.get('workspace')
            native_ptr = '/workspace'
            # W public-derived stdout path is sanitized. No raw-to-derived map is assumed.
            domains = [None, 'W-public-derived', None]
        values = [native_value, out.get('run_dir'), rec.get('workspace')]
        state = compare('match', values, domains)
        if product == 'workbuddy':
            native_role = 'project_meta_candidate_not_native_attestation'
        else:
            native_role = 'product_record_workspace_declaration'
        label = ('known_Bird_control' if product in ('yuanbao', 'doubao') and case == 'bird-ca-schools-15'
                 else 'new_DAB_path_observation' if product in ('yuanbao', 'doubao') and case == 'dabstep-payments-10'
                 else 'remaining_formal_slot')
        results.append({'product': product, 'case': case, 'event_id': row['event_id'],
                        'event_source': eventref, 'label': label, 'path_comparison': state,
                        'source_fields': {'product_record_or_meta': {**descriptor(native_ref, native_ptr, domains[0], values[0]), 'role': native_role},
                                          'stdout': descriptor(stdout_ref, '/run_dir', domains[1], values[1]),
                                          'receipt': descriptor(receipt_ref, '/workspace', domains[2], values[2])}})
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', required=True, help='public repository root')
    args = parser.parse_args()
    root = Path(args.repo).resolve(strict=True)
    controls = self_test()
    rows = inventory(root)
    counts = {}
    for row in rows:
        state = row['path_comparison']
        counts[state] = counts.get(state, 0) + 1
    result = {'study': 'post_hoc_path_field_coverage_v1', 'ledger': {'path': LEDGER, 'sha256': LEDGER_SHA},
              'scope': '15 formal B/W slots; strings only, no score-contract inference',
              'counts': counts, 'negative_controls_in_memory': controls, 'slots': rows,
              'limitations': ['recorded paths are never opened', 'same strings do not authenticate custody or ownership',
                              'record sources may be dependent', 'unknown is not conflict or proof of missing evidence outside nominated files',
                              'no candidate, product or checker execution; no private archive access']}
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))


if __name__ == '__main__':
    main()
