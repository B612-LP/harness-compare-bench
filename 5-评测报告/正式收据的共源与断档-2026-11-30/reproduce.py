#!/usr/bin/env python3
"""Recount evidence availability in one fixed, already-public formal ledger. Data only."""
import argparse
from collections import Counter, defaultdict
from decimal import Decimal
from functools import lru_cache
from hashlib import sha256
from itertools import combinations
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys

BASE = 'a20ef59f321e3dd919c43d76d91eaf470f1c680f'
PIN = '845e73bc90fdfca6ff494f1a2095ffe4f0c1995bed0bbd1d48d24a8ed5b0ab27'
LEDGER = '5-评测报告/证据口径-2026-11-03/source-ledger.public-derived.json'
PRODUCTS = {'A_same_model': ('codex', 'dsh'), 'B_native': ('doubao', 'yuanbao'), 'W_gateway': ('workbuddy',)}
CASES = ('bird-ca-schools-15', 'dabstep-payments-10', 'exercism-py-6', 'lcb-recent-hard-4', 'tb-cargo-plan')
SCORE_KEYS = {'earned', 'possible', 'assessed', 'reported', 'reward', 'rule_version', 'checker_sha256'}
SHARED = ('event', 'registration', 'rule', 'admission')
MISSING = object()


def check(x, text):
    if not x:
        raise ValueError(text)


def unique(pairs):
    d = {}
    for k, v in pairs:
        check(k not in d, 'duplicate JSON key')
        d[k] = v
    return d


def reject_constant(_):
    raise ValueError('invalid JSON number')


def loads(raw):
    return json.loads(raw.decode('utf-8'), parse_float=Decimal,
                      parse_constant=reject_constant, object_pairs_hook=unique)


def same(a, b):
    if type(a) is not type(b):
        return False
    if type(a) is dict:
        return set(a) == set(b) and all(same(v, b[k]) for k, v in a.items())
    if type(a) is list:
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b))
    return a == b


def pointer(obj, p):
    check(type(p) is str and (not p or p.startswith('/')), 'JSON pointer envelope')
    for raw in p.split('/')[1:]:
        check(not re.search(r'~(?![01])', raw), 'JSON pointer escape')
        word = raw.replace('~1', '/').replace('~0', '~')
        if type(obj) is list:
            check(re.fullmatch(r'0|[1-9][0-9]*', word) and int(word) < len(obj), 'JSON pointer index')
            obj = obj[int(word)]
        else:
            check(type(obj) is dict and word in obj, 'JSON pointer key')
            obj = obj[word]
    return obj


class Fixed:
    def __init__(self, repo, manifest):
        raw = manifest.read_bytes()
        check(sha256(raw).hexdigest() == PIN, 'fixed manifest digest mismatch')
        j = loads(raw)
        check(set(j) == {'git_commit', 'entries'} and j['git_commit'] == BASE, 'fixed commit')
        self.data, self.digests, self.decoded = {}, {}, {}
        objects = {}
        for e in j['entries']:
            p, oid, h = e['path'], e['blob'], e['sha256']
            check(type(p) is str and p not in self.data and p == str(PurePosixPath(p)) and not p.startswith('/')
                  and '..' not in PurePosixPath(p).parts and ':' not in p and '\0' not in p, 'fixed relative path')
            check(re.fullmatch(r'[0-9a-f]{40}', oid) and re.fullmatch(r'[0-9a-f]{64}', h), 'fixed hash shape')
            actual = subprocess.check_output(['git', 'rev-parse', '--verify', BASE + ':' + p], cwd=repo).decode().strip()
            check(actual == oid, 'commit path-to-object mismatch')
            if oid not in objects:
                objects[oid] = subprocess.check_output(['git', 'cat-file', 'blob', oid], cwd=repo)
            b = objects[oid]
            check(sha256(b).hexdigest() == h, 'blob content mismatch')
            self.data[p], self.digests[p] = b, h
        self.counts = {'paths': len(self.data), 'git_objects': len(objects)}
        check(self.counts == {'paths': 111, 'git_objects': 105}, 'fixed input count')
        self.used = {LEDGER}

    def json(self, path):
        if path not in self.decoded:
            self.decoded[path] = loads(self.data[path])
        return self.decoded[path]

    def ref(self, a, expected, *, prompt=False):
        check(type(a) is dict and a.get('status') == 'present' and type(a.get('path')) is str and type(a.get('pointer')) is str, 'anchored source shape')
        p = a['path']
        check(p in self.digests and self.digests[p] == a.get('sha256'), 'anchored source content')
        if 'expected_sha256' in a:
            check(a['expected_sha256'] == self.digests[p] and a.get('pin_status') == 'match', 'separate expected claim')
        check(expected(a['pointer']), 'anchor role pointer')
        self.used.add(p)
        if prompt:
            check(PurePosixPath(p).suffix == '.md', 'audited prompt storage shape')
            return p, self.data[p]
        return p, pointer(self.json(p), a['pointer'])


def id_map(rows, count):
    check(type(rows) is list and len(rows) == count, 'row cardinality')
    out = {}
    for r in rows:
        eid = r['event_id']
        check(type(eid) is str and eid and eid not in out, 'duplicate/invalid event ID')
        out[eid] = r
    return out


def indexed(prefix):
    return lambda x: re.fullmatch(prefix + r'/(0|[1-9][0-9]*)', x) is not None


def slot(row):
    return row['track'], row['product'], row['case']


def event_ref(ev, actual, expected):
    check(type(actual) is dict and set(actual) == {'source', 'pointer'}, 'event role anchor shape')
    i = actual['source']
    check(type(i) is int and 0 <= i < len(ev['sources']), 'event role index')
    es = ev['sources'][i]
    check((es['path'], es['sha256'], actual['pointer']) == (expected['path'], expected['sha256'], expected['pointer']), 'event role/path/pointer mismatch')


def envelope_keys(doc, row):
    found = []
    for pane in (doc, doc.get('identity', {})):
        if not isinstance(pane, dict):
            continue
        for field, link in (('event_id', 'event_id'), ('run_id', 'run_id'), ('case_id', 'case'), ('case', 'case'), ('product', 'product'), ('group', 'track')):
            if field in pane:
                check(same(pane[field], row[link]), 'disclosed receipt identity conflict')
                found.append(field)
    return sorted(set(found))


def core(src, r):
    ep, ev = src.ref(r['source'], indexed('/events'))
    check(type(ev) is dict, 'event shape')
    ev_id = {'event_id': r['event_id'], 'group': r['track'], 'product': r['product'], 'case_id': r['case']}
    check(all(same(ev.get(k), v) for k, v in ev_id.items()), 'event identity mismatch')
    check(ev['identity']['state'] == 'known' and all(same(ev['identity']['value'].get(k), v) for k, v in {**ev_id, 'run_id': r['run_id']}.items()), 'typed event identity mismatch')
    cp, cfg = src.ref(r['contract']['config'], lambda x: x == '')
    check(cfg['rule_version'] == r['contract']['rule_version'] == ev['facts']['rule_version']['value'], 'rule version mismatch')
    snap = cfg['case_snapshots'][r['case']]
    old_snap = r['contract_case_snapshot']
    check(all(same(snap[k], v) for k, v in old_snap.items()) and same(ev['facts']['case_version']['value'], snap['case_version']), 'frozen case mismatch')
    cfgslot = cfg['official_slots']['|'.join(slot(r))]
    rp, reg = src.ref(r['registration']['source'], indexed('/registrations'))
    selection = ev['selection']
    check(reg['event_id'] == r['event_id'] and reg['plan_id'] == cfgslot['plan_id'] == src.json(rp)['plan_id']
          and reg['slot_id'] == cfgslot['slot_id'] and src.digests[rp] == cfgslot['plan_sha256'], 'registration falling outside slot')
    check(same(reg['kind'], r['registration']['kind']) and same(reg['parent_id'], r['registration']['parent_id'])
          and all(k in selection and same(selection[k], v) for k, v in reg.items() if k != 'event_id'), 'registration selection mismatch')
    event_ref(ev, {'source': selection['plan_source'], 'pointer': selection['plan_pointer']}, r['registration']['source'])
    facts, old = ev['facts']['final_adjudication'], r['final_adjudication']
    check(facts['state'] == old['state'] == 'known' and same(facts['value'], old['value'])
          and len(facts['refs']) == len(old['source_refs']) == 1, 'decision shape mismatch')
    event_ref(ev, facts['refs'][0], old['source_refs'][0])
    dp, decision = src.ref(old['source_refs'][0], lambda x: x == '/final_adjudication')
    check(same(decision, facts['value']), 'decision value mismatch')
    return {'event': ep, 'registration': rp, 'rule': cp, 'decision': dp}, ev, cfg, envelope_keys(src.json(dp), r)


def add_score(src, r, ev, cfg):
    n = ev['score']
    refs = r['score_source_refs']
    check(n['state'] == 'known' and len(n['refs']) == len(refs) == 1 and same(n['value'], r['score']), 'score shape mismatch')
    event_ref(ev, n['refs'][0], refs[0])
    p, score = src.ref(refs[0], lambda x: x == '/score')
    check(type(score) is dict and set(score) == SCORE_KEYS and same(score, r['score']), 'score normalized value mismatch')
    check(type(score['reward']) is int and score['reward'] in (0, 1) and score['rule_version'] == cfg['rule_version']
          and score['checker_sha256'] == cfg['case_snapshots'][r['case']]['checker.py'], 'score rule/type mismatch')
    return p, envelope_keys(src.json(p), r)


def find_parent(src, row, parent, link):
    check(not parent['admitted'] and 'admission_source' not in parent and slot(parent) == slot(row)
          and link['event_id'] == parent['event_id'], 'predecessor is not same-slot rejected')
    r = row['registration']['source']
    s = link['source']
    check(r['path'] == s['path'] and r['sha256'] == s['sha256'], 'separate replacement declaration source')
    mode = link['basis']
    where = {'explicit_registered_prose_id': '/design/predecessor', 'explicit_registered_parent': '/predecessors/' + row['case']}[mode]
    a, value = src.ref(s, lambda k: k == where)
    actual = value.split()[0] if type(value) is str and mode == 'explicit_registered_prose_id' else value.get('parent_event_id', MISSING) if type(value) is dict and mode == 'explicit_registered_parent' else MISSING
    check(same(actual, parent['event_id']), 'predecessor identity mismatch')
    paths, _, _, _ = core(src, parent)
    return {a, *paths.values()}


def distribution(masks):
    return [[k, v] for k, v in sorted(Counter(pop(n) for n in masks).items())]


def pop(value):
    return bin(value).count('1')


def masks_from_rows(rows):
    out = defaultdict(int)
    for i, members in enumerate(rows):
        for key in members:
            out[key] |= 1 << i
    return dict(out)


def make_impacts(layers, digests):
    j, p = masks_from_rows(layers['J']), masks_from_rows(layers['P'])
    declared_prompts = {f: m for f, m in p.items() if f not in j}
    check(set(declared_prompts).isdisjoint(j) and len(declared_prompts) + len(j) == len(p), 'J/P physical separation')
    all_digest = defaultdict(int)
    for name, mask in p.items():
        all_digest[digests[name]] |= mask
    groups = defaultdict(list)
    for name, effect in declared_prompts.items():
        groups[digests[name]].append((name, effect))
    bases = dict(j)
    recovery_sets = []
    for members in groups.values():
        mask = 0
        for _, effect in members:
            mask |= effect
        ks = tuple(sorted(k for k, _ in members))
        if len(ks) == 1:
            bases[ks[0]] = mask
        else:
            recovery_sets.append((frozenset(ks), mask))
            for k in ks:
                check(k not in bases, 'shared prompt alternative overlaps base')
                bases[k] = 0
    return {
        'S': (masks_from_rows(layers['S']), ()), 'J': (j, ()), 'L': (masks_from_rows(layers['L']), ()),
        'P': (p, ()), 'P_copy': (bases, tuple(recovery_sets)), 'P_digest': (dict(all_digest), ()),
    }, groups


def effect_of(selected, base, blocks):
    effect = 0
    for name in selected:
        effect |= base[name]
    for requirements, mask in blocks:
        if requirements.issubset(selected):
            effect |= mask
    return effect


def family(obligation_masks):
    def compute(mask):
        return sum(1 << ix for ix, own in enumerate(obligation_masks) if mask & own)
    return compute


def min_cover(actions, target, projection):
    # For P_copy one may omit every partially lost class: class actions are disjoint,
    # and do not intersect exact J. With this disjointness budget is additive.
    distinct = {}
    for eff, items in actions:
        local = projection(eff) & target
        if local and (local not in distinct or (len(items), items) < (len(distinct[local]), distinct[local])):
            distinct[local] = items
    keep = {mask: items for mask, items in distinct.items() if not any(mask != sup and mask & sup == mask and len(t) <= len(items) for sup, t in distinct.items())}
    sides = {1 << i: [(m, t) for m, t in keep.items() if m & (1 << i)] for i in range(target.bit_length()) if target & (1 << i)}

    @lru_cache(None)
    def search(open_):
        if not open_:
            return 0, ()
        bit = min((q for q in sides if q & open_), key=lambda q: (len(sides[q]), q))
        check(bool(sides[bit]), 'fixed target not coverable')
        return min((len(items) + prior, tuple(sorted(items + trail))) for bitmask, items in sides[bit] for prior, trail in (search(open_ & ~bitmask),))

    return search(target)


def quantify(base, blocks, prod_groups, track_groups, pair_groups, n):
    names = sorted(base)
    regular = [base[k] for k in names]
    masks_k = []
    for k in range(4):
        hist = Counter()
        for ix in combinations(range(len(names)), k):
            mask = 0
            for i in ix:
                mask |= regular[i]
            if blocks and k:
                selected = {names[i] for i in ix}
                for req, b in blocks:
                    if req.issubset(selected):
                        mask |= b
            hist[mask] += 1
        masks_k.append(hist)
    def full(mask, gs):
        return sum(mask & v == v for v in gs.values())
    def rng(it):
        data = set(it)
        return [min(data), max(data)]
    def stats(hist):
        unique = list(hist)
        return {
            'combinations': sum(hist.values()), 'distinct_impact_masks': len(unique),
            'missing_rows_range': rng(pop(x) for x in unique),
            'missing_rows_hist': [[k, v] for k, v in sorted(Counter({i: sum(v for m, v in hist.items() if pop(m) == i) for i in range(n+1) if any(pop(m) == i for m in unique)}).items())],
            'distinct_masks_by_rows': distribution(unique),
            'fully_missing_products_range': rng(full(m, prod_groups) for m in unique),
            'fully_missing_tracks_range': rng(full(m, track_groups) for m in unique),
            'missing_pairs_range': {track: rng(sum(bool(y & m) for y in vals.values()) for m in unique) for track, vals in pair_groups.items()},
        }
    act = [(m, (name,)) for name, m in base.items() if m] + [(m, tuple(sorted(ss))) for ss, m in blocks]
    identity = lambda x: x
    tc = family(tuple(track_groups.values()))
    lc = {k: family(tuple(v.values())) for k, v in pair_groups.items()}
    pairs_comb = family(tuple(v for group in pair_groups.values() for v in group.values()))
    def exact(target, projection=identity):
        cost, witness = min_cover(act, target, projection)
        selected = set(witness)
        check(len(selected) == cost and projection(effect_of(selected, base, blocks)) & target == target, 'cover certificate mismatch')
        for budget, hist in enumerate(masks_k):
            check((cost <= budget) == any(projection(m) & target == target for m in hist), 'min cover disagrees with exhaustive masks')
        return {'minimum': cost, 'witness': list(witness)}
    return {
        'units': len(names), 'by_k': [stats(h) for h in masks_k],
        'minimum': {
            'all_rows': exact((1 << n)-1),
            'by_product': {k: exact(g) for k, g in prod_groups.items()},
            'by_track': {k: exact(g) for k, g in track_groups.items()},
            'hit_each_track': exact((1 << len(track_groups))-1, tc),
            'lose_every_pair': {t: exact((1 << len(v))-1, lc[t]) for t, v in pair_groups.items()},
            'lose_every_pair_both_tracks': exact((1 << sum(len(v) for v in pair_groups.values()))-1, pairs_comb),
            'lose_each_specific_pair': {t: {c: exact(1, family((g,))) for c, g in v.items()} for t, v in pair_groups.items()},
        },
    }


def project(src):
    root = src.json(LEDGER)
    f, allr = id_map(root['formal'], 25), id_map(root['all_formal_attempts'], 30)
    check({eid for eid, r in allr.items() if type(r['admitted']) is bool and r['admitted']} == set(f), 'official roster mismatch')
    check(all(same(r, allr[eid]) for eid, r in f.items()) and all(type(x['admitted']) is bool for x in allr.values()), 'duplicate ledger copy mismatch')
    expected = {(t, p, c) for t, ps in PRODUCTS.items() for p in ps for c in CASES}
    present = {slot(r): r for r in f.values()}
    check(set(present) == expected and len(present) == len(f), 'formal cell roster mismatch')
    rows = [present[k] for k in sorted(present)]
    used_parent = set()
    dependencies = {q: [] for q in ('S', 'J', 'L', 'P')}
    roles = {k: [] for k in (*SHARED, 'decision', 'score')}
    outcome = []
    parent_only = []
    promptsig = []
    for r in rows:
        local, ev, cfg, dc = core(src, r)
        sp, sc = add_score(src, r, ev, cfg)
        a, group = src.ref(r['admission_source'], lambda x: x == '/groups/' + r['track'])
        check(type(group) is list and all(type(x) is str for x in group) and len(set(group)) == len(group) and group.count(r['event_id']) == 1, 'official group pointer/ID mismatch')
        check(ev['facts']['final_adjudication']['value'] in ('V', 'F', 'valid'), 'formal admitted state')
        local.update(score=sp, admission=a)
        sr, jr = {sp}, set(local.values())
        check(len(jr) == 6, 'formal six roles not distinct in slot')
        g = r.get('semantic_predecessor')
        pr = set()
        if g:
            par = g['event_id']
            check(par in allr and par not in used_parent and r['registration']['kind'] == 'first' and r['registration']['parent_id'] is None, 'unexpected predecessor class')
            pr = find_parent(src, r, allr[par], g)
            used_parent.add(par)
        prompts = [src.ref(x, lambda p: p == '', prompt=True)[0] for x in r['prompt_sources']]
        check(bool(prompts) and len(set(prompts)) == len(prompts), 'empty or duplicate prompt reference')
        promptsig.append('1' if len(prompts) == 1 else str(len(prompts)))
        role_paths = {z for z in prompts}
        for k, vals in [('S', sr), ('J', jr), ('L', jr | pr), ('P', jr | role_paths)]:
            dependencies[k].append(vals)
        for k in roles:
            roles[k].append({local[k]})
        parent_only.append(pr)
        outcome.append({'track': r['track'].split('_')[0], 'product': r['product'], 'case': r['case'], 'has_rejected_predecessor': bool(pr),
                        'prompt_paths': len(prompts), 'prompt_digests': len({src.digests[x] for x in prompts}),
                        'score_envelope_check_fields': sc, 'decision_envelope_check_fields': dc})
    check(used_parent == set(allr) - set(f), 'mismatching rejected predecessor roster')
    check(set(src.data) == src.used, 'unused pins in fixed role coverage')
    jsets = {x for members in dependencies['J'] for x in members}
    promptsets = {x for members in dependencies['P'] for x in members} - jsets
    check(sum(int(x) for x in promptsig) == sum(len(m) for m in dependencies['P']) - sum(len(m) for m in dependencies['J']), 'prompt/J overlap')
    models, prompt_classes = make_impacts(dependencies, src.digests)
    check(len(promptsets) == sum(len(x) for x in prompt_classes.values()), 'prompt placements mismatch')
    prod = {p: sum(1 << i for i, x in enumerate(rows) if x['product'] == p) for ps in PRODUCTS.values() for p in ps}
    tracks = {t.split('_')[0]: sum(1 << i for i, x in enumerate(rows) if x['track'] == t) for t in PRODUCTS}
    pairs = {t.split('_')[0]: {c: sum(1 << i for i, row in enumerate(rows) if row['track'] == t and row['case'] == c) for c in CASES} for t, arms in PRODUCTS.items() if len(arms) == 2}
    outputs = {label: quantify(base, blocks, prod, tracks, pairs, len(rows)) for label, (base, blocks) in models.items()}
    # Fixed first-source common package vs single receipts, explicit predecessor,
    # same-byte prompt rematerialization, and defensive role/pointer controls.
    s, _ = models['S']; j, _ = models['J']; l, _ = models['L']; p, _ = models['P']; cbase, cblocks = models['P_copy']; dd, _ = models['P_digest']
    old_pacts = masks_from_rows(parent_only)
    repl_id = next(i for i, z in enumerate(parent_only) if z)
    normal_score = next(iter(dependencies['S'][repl_id]))
    common = max(j, key=lambda x: (pop(j[x]), x))
    duplicate_ss, duplicate_mask = next(iter(cblocks))
    one_copy = min(duplicate_ss)
    source_event = rows[0]['source']
    other_event = next(x['source'] for x in rows[1:] if x['source']['path'] == source_event['path'])
    source_for_role = core(src, rows[0])[1]
    def refuses(f):
        try:
            f()
        except (ValueError, KeyError, TypeError, IndexError):
            return True
        return False
    tests = {
        'no_shadow_failure': all(effect_of(set(), b, d) == 0 for b, d in models.values()),
        'single_score_only_its_row': s[normal_score] == 1 << repl_id,
        'same_pack_distinct_pointers': other_event['pointer'] != source_event['pointer'] and pop(j[source_event['path']]) > 1,
        'two_required_units_not_two_rows': effect_of(dependencies['J'][repl_id] - {normal_score}, j, ()) & j[normal_score] == j[normal_score],
        'old_predecessor_no_replacement_of_current_score': normal_score not in parent_only[repl_id] and effect_of({normal_score}, l, ()) & (1 << repl_id) != 0,
        'parent_outage_strictly_more_at_L': any(l[k] & ~j.get(k, 0) for k in old_pacts),
        'single_copy_path_loss_vs_byte_class': p[one_copy] == duplicate_mask and effect_of({one_copy}, cbase, cblocks) == 0,
        'whole_digest_class_unrecoverable': effect_of(duplicate_ss, cbase, cblocks) == dd[src.digests[one_copy]] == duplicate_mask,
        'empty_anchor_rejected': refuses(lambda: src.ref({}, indexed('/events'))),
        'dup_roster_rejected': refuses(lambda: id_map([rows[0], rows[0]], 2)),
        'same_object_wrong_event_pointer_rejected': refuses(lambda: core(src, {**rows[0], 'source': other_event})),
        'same_path_wrong_role_pointer_rejected': refuses(lambda: event_ref(source_for_role, source_for_role['score']['refs'][0], {**rows[0]['score_source_refs'][0], 'pointer': '/identity'})),
        'historic_table_unchanged': len(f) == 25 and all(x['admitted'] for x in f.values()),
    }
    check(all(tests.values()), 'planned negative/positive controls')
    amplifiers = [{'path': k, 'J': pop(j.get(k, 0)), 'L': pop(l[k]), 'L_gain': pop(l[k] & ~j.get(k, 0))} for k in sorted(old_pacts) if l[k] & ~j.get(k, 0)]
    return {
        'fixed': {**src.counts, 'formal_slots': len(f), 'rejected_predecessors': len(used_parent), 'measurement_index_excluded_from_loss': True},
        'roles': {role: {'paths': len(v), 'slot_degrees_descending': sorted((pop(m) for m in v.values()), reverse=True)} for role, vals in roles.items() for v in (masks_from_rows(vals),)},
        'prompt_storage': {'paths': len(promptsets), 'digests': len(prompt_classes), 'class_size_histogram': [[k, v] for k, v in sorted(Counter(len(vals) for vals in prompt_classes.values()).items())],
                           'joint_JP_digest_classes': len(dd), 'distinct_path_alternatives_not_path_evidence': True},
        'dependency_by_slot': [{**record, 'S': len(dependencies['S'][i]), 'J': len(dependencies['J'][i]), 'L': len(dependencies['L'][i]), 'P': len(dependencies['P'][i])} for i, record in enumerate(outcome)],
        'formal_group_sizes': {t: pop(m) for t, m in tracks.items()},
        'modeled_layers': outputs,
        'localized_examples': {'common_ten': {'carrier': common, 'missed_score_view': pop(s.get(common, 0)), 'missed_J': pop(j[common]),
                                             'lost_pairs': {t: sum(bool(x & j[common]) for x in v.values()) for t, v in pairs.items()}},
                               'predecessor_path_delta': amplifiers,
                               'prompt_triplicate': {'copy_paths': len(duplicate_ss), 'single_mask_P': pop(p[one_copy]), 'single_mask_P_copy': 0,
                                                      'whole_class_mask_P_copy': pop(duplicate_mask)}},
        'controls': tests,
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo', type=Path, default=Path.cwd())
    p.add_argument('--manifest', type=Path, default=Path(__file__).with_name('pins.json'))
    a = p.parse_args()
    try:
        out = project(Fixed(a.repo, a.manifest))
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, OSError, subprocess.SubprocessError) as exc:
        print(f'projection refused: {type(exc).__name__}: {exc}', file=sys.stderr)
        return 2
    print(json.dumps(out, indent=2, ensure_ascii=False, sort_keys=True, allow_nan=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
