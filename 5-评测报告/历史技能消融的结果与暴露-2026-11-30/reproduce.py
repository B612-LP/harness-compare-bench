#!/usr/bin/env python3
"""Reconcile fixed published historical observations, not product test or rejudge."""
import argparse
from collections import Counter
from decimal import Decimal
from fractions import Fraction
import hashlib
from itertools import product
import json
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys

MANIFEST_SHA = '043ca7ad724a227b6d808afba8d280f0560f2e27e76e49c5fed49579ddca7d39'
COMMIT = '9f51de8ae59787baff1414901ca987b196aa5a71'
BATCH = 'r20261027-ablation/'
CASES = ('dabstep-payments-10', 'tb-cargo-plan')
ARMS = ('codex-base', 'codex-skill', 'codex-gpt', 'dsh-base', 'dsh-skill')
CELLS = tuple(f'{c}__{a}' for c in CASES for a in ARMS)
FIELDS = ('case_version', 'product_version', 'route', 'tools', 'permissions', 'skills',
          'started_at', 'finished_at', 'rule_version', 'checker_sha256', 'truth_sha256', 'case_sha256')
USAGE_KEYS = {
    'self_reported_input_tokens': 'sum_input',
    'self_reported_cached_input_tokens': 'sum_input_hit',
    'self_reported_output_tokens': 'sum_output',
    'self_reported_reasoning_output_tokens': 'sum_reasoning',
    'self_reported_total_tokens': 'total_tokens',
}


def need(x, message):
    if not x:
        raise ValueError(message)


def raw_sha(x):
    return hashlib.sha256(x).hexdigest()


def sha(x):
    return type(x) is str and re.fullmatch('[a-f0-9]{64}', x) is not None


def nonnegative(x):
    return type(x) is int and x >= 0


def unique_pairs(pairs):
    d = {}
    for k, v in pairs:
        need(k not in d, 'duplicate JSON member')
        d[k] = v
    return d


def json_of(raw, decimal=False):
    def bad(_: str):
        raise ValueError('nonfinite literal')
    return json.loads(raw.decode('utf-8'), object_pairs_hook=unique_pairs,
                      parse_constant=bad, **({'parse_float': Decimal} if decimal else {}))


def load_fixed(repo, manifest):
    b = manifest.read_bytes()
    need(raw_sha(b) == MANIFEST_SHA, 'fixed manifest digest')
    plan = json_of(b)
    need(plan['commit'] == COMMIT and len(plan['objects']) == 11, 'source manifest scope')
    out = {}
    for key, pin in plan['objects'].items():
        p = PurePosixPath(pin['path'])
        need(not p.is_absolute() and '..' not in p.parts and str(p) == pin['path'], 'invalid source path')
        need(re.fullmatch('[a-f0-9]{40}', pin['oid']), 'invalid object identity')
        oid = subprocess.check_output(['git', '--no-replace-objects', 'rev-parse', '--verify',
                                       f'{COMMIT}:{p}'], cwd=repo, timeout=10).decode('ascii').strip()
        need(oid == pin['oid'], f'path/blob mismatch: {key}')
        raw = subprocess.check_output(['git', '--no-replace-objects', 'cat-file', 'blob', oid],
                                      cwd=repo, timeout=10)
        need(len(raw) == pin['bytes'] and raw_sha(raw) == pin['sha256'], f'blob digest mismatch: {key}')
        out[key] = raw
    need(len({p['oid'] for p in plan['objects'].values()}) == 11, 'object count')
    return out


def cents(x):
    need(type(x) in (int, Decimal) and Decimal(x).is_finite() and 0 <= x <= 100, 'weighted value')
    z = Decimal(x) * 100
    need(z.to_integral_value() == z, 'unexpected display precision')
    return int(z)


def reward(x):
    need(type(x) is int and x in (0, 1), 'non-binary historical reward')
    return x


def key_by(rows, field):
    d = {}
    for x in rows:
        k = x[field]
        need(k not in d, f'duplicate {field}')
        d[k] = x
    return d


def unknown(x):
    return x['state'] == 'unknown' and x['value'] is None


def project_rows(src):
    v5 = json_of(src['ledger_v5'], decimal=True)['product_run']
    v2 = json_of(src['formal_v2'])['rejected']
    lab = json_of(src['usage'])
    need(lab['ablation_missing'] == [], 'unexpected usage missing set')
    prefix = 'history:' + BATCH
    v5 = key_by((r for r in v5 if r['event_id'].startswith(prefix)), 'event_id')
    v2 = key_by((r for r in v2 if r['event_id'].startswith(prefix)), 'event_id')
    uses = key_by(lab['ablation_cells'], 'cell')
    need(set(v5) == set(v2) == {prefix+c for c in CELLS} and set(uses) == set(CELLS), 'fixed roster')
    out = {}
    for c in CELLS:
        case, arm = c.split('__')
        harness = arm.split('-')[0]
        n, e, u = v5[prefix+c], v2[prefix+c], uses[c]
        raw = n['raw']; original = raw['original_fields']; facts = n['facts']
        need(n['product'] == raw['product'] == harness and n['case_id'] == raw['case'] == case
             and raw['batch']+'/' == BATCH and raw['run_id'] == BATCH+c == n['original_run_identity']['value']
             and n['original_run_identity']['state'] == 'known' and raw['role'] == 'cli'
             and original['arm'] == u['arm'] == arm and u['case'] == case, 'run declaration mismatch')
        need(n['category'] == 'product_run' and n['group'] == 'research' and n['experiment'] is True
             and n['historical'] is True and n['admission']['eligible'] is False
             and {'not_canonical_official_slot', 'research_variant_not_official_product', 'unknown:skills'}
                 <= set(e['reasons']), 'separate formal refusal')
        need(unknown(n['score']) and unknown(n['identity']) and unknown(n['original_time'])
             and all(unknown(facts[k]) for k in FIELDS), 'expected formal unknown scope')
        need(raw['adjudication'] == facts['final_adjudication']['value'] == 'V'
             and facts['model']['state'] == 'known' and facts['model']['value'] == original['model']
             and original['reasoning_effort'] == 'low', 'historical configuration declarations')
        j = original['judge']; r = n['raw_score']
        need(reward(j['reward']) == reward(raw['raw_reward']) == reward(r['reward']) == reward(u['reward'])
             and cents(j['weighted']) == cents(raw['raw_weighted']) == cents(r['weighted']), 'raw score mismatch')
        need(u['dir_exists'] is True and u['has_result_json'] is True and u['result_status'] == 'ok'
             and all(nonnegative(u[k]) for k in ('call1_prefix_tokens','n_calls','sum_input_miss','sum_input_hit',
                                                 'sum_input','sum_output','total_tokens'))
             and (nonnegative(u['sum_reasoning']) if harness == 'codex' else u['sum_reasoning'] is None)
             and 0 < u['call1_prefix_tokens'] <= u['sum_input'] and u['n_calls'] > 0
             and u['sum_input_miss']+u['sum_input_hit'] == u['sum_input']
             and u['sum_input']+u['sum_output'] == u['total_tokens'], 'usage fields')
        need(sha(original['skill_sha256']) and sha(original['task_sha256']), 'archive declaration digest shape')
        files = [(s['path'].rsplit('/', 1)[-1], s['sha256']) for s in n['sources']
                 if s['path'].endswith('.jsonl') and s['path'].rsplit('/', 1)[-1].startswith('rollout-')]
        need(len(files) == (1 if harness == 'codex' else 0) and all(sha(d) for _, d in files), 'rollout declaration shape')
        out[c] = dict(case=case, harness=harness, arm=arm, model=original['model'],
                      effort=original['reasoning_effort'], reward=j['reward'], cents=cents(j['weighted']),
                      task=original['task_sha256'], skill=original['skill_sha256'], usage=u, native=files,
                      old_valid=raw['adjudication'] == 'V', new_score_known=not unknown(n['score']),
                      structured_missing=sorted(k for k in FIELDS if unknown(facts[k])))
    return out


def file_match(rows, digest, basename):
    need(sha(digest), 'invalid claimed rollout digest')
    candidates = [(key, name == basename) for key, r in rows.items() for name, d in r['native'] if d == digest]
    if len(candidates) != 1:
        return None, 'missing' if not candidates else 'ambiguous'
    k, by_name = candidates[0]
    if not by_name:
        return None, 'basename_conflict'
    return k, 'unique_declared_rollout'


def pilot(src, rows):
    probe = json_of(src['pilot']); note = json_of(src['pilot_witness']); a = probe['aggregate']
    digest = raw_sha((json.dumps(a, ensure_ascii=False, sort_keys=True, indent=1)+'\n').encode('utf-8'))
    need(note['all_ok'] is True and note['sha_match'] is True and note['deterministic_replay'] is True
         and note['witnessed_file_sha256_shasum'] == raw_sha(src['pilot'])
         and digest == probe['aggregate_sha256'] == note['replay_aggregate_sha256']
                    == note['target_aggregate_sha256_declared'] and a['tool_sha256'] == note['tool_sha256']
         and len(a['files']) == note['replay_input_count'] == a['totals']['files'] == 2, 'published pilot receipt mismatch')
    records = []
    candidates = set()
    for f in a['files']:
        slot, state = file_match(rows, f['sha256'], f['file'])
        need(state == 'unique_declared_rollout' and slot not in candidates, 'pilot binding')
        candidates.add(slot)
        u = rows[slot]['usage']; turns = f['turns']; need(len(turns) > 0, 'pilot usage closure')
        same = {}
        for k, v in USAGE_KEYS.items():
            numbers = [t[k] for t in turns]
            need(all(nonnegative(x) for x in numbers), 'pilot per-event typed usage')
            same[v] = sum(numbers) == u[v]
        same['n_calls'] = len(turns) == u['n_calls']
        same['call1_prefix_tokens'] = turns[0]['self_reported_input_tokens'] == u['call1_prefix_tokens']
        need(f['bytes'] > 0 and f['lines'] > 0, 'pilot file count shape')
        records.append(dict(slot=slot, matched=state, comparisons=same,
                            turns=len(turns), lines=f['lines'], bytes=f['bytes']))
    totals = a['totals']
    need(totals['bytes'] == sum(r['bytes'] for r in records) and totals['lines'] == sum(r['lines'] for r in records)
         and totals['turns_closed'] == sum(r['turns'] for r in records), 'published pilot denominators')
    return candidates, records


def contrast(a, b, pilot_cells, rows):
    r, s = rows[a], rows[b]
    need(r['case'] == s['case'] and r['harness'] == s['harness'], 'pair changes case or product')
    return dict(case=r['case'], harness=r['harness'], from_arm=r['arm'], to_arm=s['arm'],
                reward=[r['reward'],s['reward']], weighted_cents=[r['cents'],s['cents']],
                delta_weighted_display_cents=s['cents']-r['cents'], model_label_equal=r['model']==s['model'],
                effort_label_equal=r['effort']==s['effort'], task_digest_equal=r['task']==s['task'],
                template_digest_equal=r['skill']==s['skill'],
                pilot_sides=[a in pilot_cells,b in pilot_cells],
                calls=[r['usage']['n_calls'],s['usage']['n_calls']],
                self_reported_first_input=[r['usage']['call1_prefix_tokens'],s['usage']['call1_prefix_tokens']],
                self_reported_total=[r['usage']['total_tokens'],s['usage']['total_tokens']])


def binary_worlds(pairs):
    n = 2*len(pairs)
    tally = Counter()
    for z in product((0,1), repeat=n):
        result = sum((z[2*i] - a) + (b - z[2*i+1]) for i,(a,b) in enumerate(pairs))
        tally[result] += 1
    q = lambda z: str(Fraction(z,n))
    return dict(n=n, completions=2**n, support=[q(min(tally)),q(max(tally))],
                counts={q(k):tally[k] for k in sorted(tally)},
                direction_counts={k:sum(n for x,n in tally.items() if f(x)) for k,f in
                                  [('minus',lambda x:x<0),('zero',lambda x:x==0),('plus',lambda x:x>0)]})


def bounds_for_weighted(pairs):
    n = 2*len(pairs)
    observed = sum(y-x for x,y in pairs)
    return dict(n=n, observed_pair_delta_points=str(Fraction(observed,100*len(pairs))),
                potential_effect_points=[str(Fraction(observed+adj*10000*len(pairs),100*n)) for adj in (-1,1)])


def controls(rows, pairs, same_digest_slots):
    first = 'dabstep-payments-10__codex-base'; slot = rows[first]; name,d = slot['native'][0]
    slot2 = 'dabstep-payments-10__codex-skill'; a2 = dict(rows[slot2]); dsh_copy = dict(rows)
    a2['native'] = a2['native']+[(name,d)]; dsh_copy[slot2]=a2
    changed_name = ('x'+name) if name else 'x'
    # Controls constrain anonymous derived logic only; don't create/replay any historical data.
    return dict(common_hash_does_not_recover_assignment=(same_digest_slots == 10 and
                                                         all(p['from_arm'] != p['to_arm'] for p in pairs)),
                same_reward_with_score_difference=(all(x['reward'][0] == x['reward'][1] for x in pairs)
                                                    and any(x['delta_weighted_display_cents'] for x in pairs)),
                extra_model_not_skill_pair=all('gpt' not in p['to_arm'] for p in pairs),
                equal_basename_bad_digest=file_match(rows, '0'*64, name)[1] == 'missing',
                same_digest_wrong_name=file_match(rows, d, changed_name)[1] == 'basename_conflict',
                ambiguous_digest_even_if_basename_present=file_match(dsh_copy,d,name)[1] == 'ambiguous',
                same_observed_binary_positive_and_negative=(binary_worlds([p['reward'] for p in pairs])['direction_counts']['minus']>0
                                                            and binary_worlds([p['reward'] for p in pairs])['direction_counts']['plus']>0))


def project(src):
    rows = project_rows(src); cand, records = pilot(src, rows)
    olds = src['old_claim'].decode('utf-8')
    hist = src['history'].decode('utf-8')
    decomposition = src['decomposition'].decode('utf-8')
    old_u = key_by(json_of(src['old_unknown'])['unknowns'], 'id')['skill-ablation']
    need('reward、weighted、失败项完全一致' in olds and '0/74.07 / 0/70.37' in hist
         and old_u['status'] == 'closed' and '五臂 reward/weighted/失败项一致' in old_u['next_step']
         and '## 4. 消融批' in decomposition and '零内容公开' in src['pilot_note'].decode('utf-8')
         and '消融差值不自动等于 Harness 的因果贡献' in src['causal_scope'].decode('utf-8'), 'fixed written claims')
    pairs = [contrast(f'{c}__{p}-base',f'{c}__{p}-skill',cand,rows) for c in CASES for p in ('codex','dsh')]
    alt = [contrast(f'{c}__codex-base',f'{c}__codex-gpt',cand,rows) for c in CASES]
    templates = Counter(r['skill'] for r in rows.values()); tasks = Counter(r['task'] for r in rows.values())
    need(all(p['model_label_equal'] and p['effort_label_equal'] for p in pairs)
         and all(not x['model_label_equal'] and x['effort_label_equal'] for x in alt), 'model contrast scoping')
    checks = controls(rows,pairs,max(templates.values()))
    need(all(checks.values()), 'control regressions')
    flat = [b for r in records for b in r['comparisons'].values()]
    return dict(schema='skill-ablation-support-v1', path_pins=len(src), history_rows=len(rows),
                by_raw_grade=dict(old_valid=sum(r['old_valid'] for r in rows.values()), all_zero=sum(r['reward']==0 for r in rows.values()),
                                  current_formal_admitted=0, normalized_score_known=sum(r['new_score_known'] for r in rows.values())),
                unknown_fields={k:sum(k in r['structured_missing'] for r in rows.values()) for k in sorted(FIELDS)},
                task_digest_class_sizes=sorted(tasks.values()), template_digest_class_sizes=sorted(templates.values()),
                same_label_pairs=pairs, alternate_model_pairs=alt,
                retained_historical_assertion_vector_claims=dict(dabstep_legacy_same_failed_labels=True,
                                                                 all_cargo_pair_vectors_independently_fixed=False),
                pilot=dict(records=records, usage_value_matches=sum(flat), usage_value_comparisons=len(flat),
                           full_pair_count=sum(all(p['pilot_sides']) for p in pairs),
                           has_projected_exposure_or_http=False),
                binary_counterfactual=binary_worlds([p['reward'] for p in pairs]),
                weighted_domain_counterfactual=bounds_for_weighted([p['weighted_cents'] for p in pairs]),
                controls=checks)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--repo', type=Path, default=Path.cwd())
    parser.add_argument('--manifest', type=Path, default=Path(__file__).with_name('pins.json'))
    args=parser.parse_args()
    try:
        result=project(load_fixed(args.repo, args.manifest))
    except (ValueError, TypeError, subprocess.SubprocessError, OSError, KeyError, IndexError) as exc:
        print(f'projection refused: {type(exc).__name__}: {exc}', file=sys.stderr)
        return 2
    print(json.dumps(result, ensure_ascii=False, sort_keys=True, indent=2, allow_nan=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
