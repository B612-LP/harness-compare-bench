#!/usr/bin/env python3
"""Read immutable public projections; all origin/dead-time tests are conditional."""
import argparse
from collections import Counter
from functools import reduce
import hashlib
from itertools import combinations, product
import json
import math
from pathlib import Path
import re
import subprocess
import sys

MANIFEST_SHA = '50c739698fa840eec58460a0b4775b98b9675e3090badf13317f791ef765a9b9'
COMMIT = '72f0b5b30c1f96ef445bbcefeaeec679d1aca1ab'
KEYS = {'t2_usage','t2_usage_notes','t2_requests','t2_execution','dsh_usage',
        'codex_usage','codex_t1','codex_t3','old_report'}
MAIN = (1,3,4,5,6,7)
T2 = ('t2-r1','t2-r2')
GROUPS = {'T2': dict.fromkeys(T2,7), 'DSH_GL': {f'glm_r{i}':3 for i in range(1,7)},
          'DSH_DS': {'ds_r1':3,'ds_r2':3}, 'CODEX_T1': {'r1':3,'r2':2},
          'CODEX_T3': {'r1':3,'r2':3}}


def require(test, msg):
    if not test:
        raise ValueError(msg)


def digest(raw):
    return hashlib.sha256(raw).hexdigest()


def issha(x, n=64):
    return type(x) is str and re.fullmatch('[0-9a-f]{%s}' % n, x) is not None


def distinct_json(raw):
    def pairs(seq):
        result = {}
        for k,v in seq:
            require(k not in result, 'duplicate JSON key')
            result[k] = v
        return result
    return json.loads(raw.decode('utf-8'), object_pairs_hook=pairs,
                      parse_constant=lambda x: (_ for _ in ()).throw(ValueError('not finite')))


class Sources:
    def __init__(self, repo, mf):
        self.repo = repo
        raw = mf.read_bytes()
        require(digest(raw)==MANIFEST_SHA, 'fixed manifest digest mismatch')
        self.manifest = distinct_json(raw)
        require(self.manifest['commit']==COMMIT and
                self.manifest['schema']=='public-cache-source-pins-v1' and
                set(self.manifest['objects'])==KEYS, 'manifest structure')
        self.blobs = {}
        for name, p in self.manifest['objects'].items():
            rel = p['path']
            require(type(rel) is str and not rel.startswith('/') and '..' not in rel.split('/') and
                    issha(p['oid'],40) and issha(p['sha256']), 'path pin')
            require(self.git('rev-parse',f'{COMMIT}:{rel}').decode().strip()==p['oid'], 'object ID')
            require(self.git('cat-file','-t',p['oid'])==b'blob\n', 'blob type')
            body = self.git('cat-file','blob',p['oid'])
            require(digest(body)==p['sha256'], 'blob digest')
            self.blobs[name] = body
        require(len({x['oid'] for x in self.manifest['objects'].values()})==len(KEYS), 'blob count')

    def git(self, *args):
        return subprocess.check_output(('git','--no-replace-objects','-C',str(self.repo),*args), timeout=10)

    def load(self, name):
        return distinct_json(self.blobs[name])


def clean(rows, scope, k_prompt, k_body, k_reply, codex_task=None):
    out = {}
    for r in rows:
        require(type(r['run']) is str and type(r['seq']) is int,'usage coordinate')
        require(codex_task is None or r['task']==codex_task, 'wrong task at slot')
        key = r['run'], r['seq']
        require(key not in out and key[0] in scope and 1<=key[1]<=scope[key[0]], 'slot support')
        p,c = r[k_prompt],r['cached_tokens']
        require(type(p) is int and type(c) is int and 0<=c<=p and p>0,'counter domain')
        require(issha(r[k_body]) and issha(r[k_reply]),'recorded digest type')
        out[key] = {'prompt':p,'cached':c,'req':r[k_body],'reply':r[k_reply]}
    require(len(out)==sum(scope.values()),'wrong number of coordinates')
    return out


def bind(data, reqs):
    if set(data)!=set(reqs):
        return False
    return all(data[key]['req']==sha for key,sha in reqs.items())


def floor64(n):
    return n-n%64


def cohort(data, order):
    seen = {}
    points = []
    for j,(run,n) in enumerate(order.items(),1):
        for i in range(1,n+1):
            r = data[(run,i)]
            p,c = r['prompt'],r['cached']
            points.append({'slot':[j,i],'prompt_reported':p,'cached_reported':c,
                           'earlier_exact_body':seen.get(r['req'],[]).copy(),
                           'hits_floor64_current':c>0 and c==floor64(p)})
            seen.setdefault(r['req'],[]).append([j,i])
    vectors = {}
    for k, filt in (
        ('all',lambda x:True),('first',lambda x:x['slot'][1]==1),
        ('with_earlier_exact_body',lambda x:bool(x['earlier_exact_body'])),
        ('without_earlier_exact_body',lambda x:not x['earlier_exact_body'])):
        v = [x for x in points if filt(x)]
        hits = [x['cached_reported'] for x in v if x['cached_reported']>0]
        vectors[k]={'n':len(v),'positive':len(hits),'zero':len(v)-len(hits),
                    'positive_grid64':sum(not h%64 for h in hits),
                    'positive_floor64_current':sum(x['hits_floor64_current'] for x in v),
                    'gcd_positive':reduce(math.gcd,hits,0) if hits else None}
    return {'scopes':vectors,'rows':points}


def t2(requests, results):
    require(requests['schema']=='capture-chain-evidence-v1' and set(requests['runs'])==set(T2), 't2 request schema')
    req, canonical = {}, []
    for run in T2:
        r = requests['runs'][run]
        sh, st = r['raw_request_sha256'], r['steps']
        require(r['chain_prefix_ok'] is True and type(r['requests_total']) is int and
                r['requests_total']==len(sh)==7 and r['main_chain_size']==6 and len(st)==5, 't2 claim schema')
        req.update({(run,i):h for i,h in enumerate(sh,1)})
        steps=[]
        for i,s in enumerate(st,1):
            levels=(s['prev_canon_bytes'],s['next_canon_bytes'])
            require(s['k']==i and s['prefix_ok'] is True and
                    all(type(x) is int and x>0 for x in levels) and
                    levels[1]-levels[0]==s['delta_bytes'] and
                    issha(s['prev_canon_sha256']) and issha(s['next_canon_sha256']), 'chain prefix fields')
            if steps:
                require(steps[-1][1]==levels[0] and
                        st[i-2]['next_canon_sha256']==s['prev_canon_sha256'], 'broken canonical sequence')
            steps.append((*levels,s['delta_bytes']))
        canonical.append(steps)
    require(bind(results,req), 't2 cross-carrier key/SHA')
    raw_equal = [req[(T2[0],i)]==req[(T2[1],i)] for i in range(1,8)]
    cc=requests['cross_run']
    require(cc['req1_byte_equal'] is raw_equal[0] and cc['title_request_byte_equal'] is raw_equal[1] and
            len(cc['followup_normalized_equal'])==5 and
            all(x is True for x in cc['followup_normalized_equal']), 't2 order and equality declarations')
    same_prompt=[results[(T2[0],i)]['prompt']==results[(T2[1],i)]['prompt'] for i in range(1,8)]
    same_cache=[results[(T2[0],i)]['cached']==results[(T2[1],i)]['cached'] for i in range(1,8)]
    per_run=[]
    for j,run in enumerate(T2,1):
        cells=[]
        for before,now in zip(MAIN,MAIN[1:]):
            p=results[(run,before)]['prompt']; q=results[(run,now)]['prompt']; c=results[(run,now)]['cached']
            require(q>=p, 'prompt nonmonotone under predecessor contract')
            cells.append({'edge':[before,now],'before_prompt':p,'current_prompt':q,'reported_cache':c,
                          'c_le_before_p':c<=p,'c_minus_before_p':c-p,
                          'matches_before_floor64':c==floor64(p),
                          'matches_current_floor64':c==floor64(q),
                          'c_minus_before_floor64':c-floor64(p)})
        count=lambda k:sum(x[k] is True for x in cells)
        per_run.append({'run':j,'prefix_claims':len(cells),'rows':cells,
                        'exceeds_before_prompt':len(cells)-count('c_le_before_p'),
                        'equal_before_floor64':count('matches_before_floor64'),
                        'equal_current_floor64':count('matches_current_floor64')})
    return {'exact_request_hash_bindings':len(req),'raw_cross_equal':raw_equal,
            'followup_id_normalized_equal':cc['followup_normalized_equal'],
            'prompt_equal':same_prompt,'cached_equal':same_cache,
            'canonical_deltas':[[x[2] for x in g] for g in canonical],
            'prior_only_model':per_run,'same_request_binding_witness':req}


def secs(value):
    h,m,s=map(int,value.split(':'))
    require(h<24 and m<60 and s<60,'wall label domain')
    return (h*60+m)*60+s


def timing(body):
    ranges=re.findall(r'^- t2-r([12]) (\d\d:\d\d:\d\d)–(\d\d:\d\d:\d\d)',body,re.M)
    require([x[0] for x in ranges]==['1','2'] and '1 辅助标题请求' in body, 'execution labels and role')
    a,b,c,d=[secs(n) for _,u,v in ranges for n in [u,v]]
    require(a<=b<c<=d,'ordering labels')
    return {'next_start_minus_previous_end_label_seconds':c-b,
            'difference_open_interval_seconds':[c-(b+1),(d+1)-a],
            'condition':'shared-second-clock, one point in each displayed wrapper envelope only'}


def codex_request(src, name, usage, task):
    p=src.load(name)
    norm=p['req1_cross_run']; run=p['runs']; req={}
    require(set(run)=={'r1','r2'},'codex roster')
    for r,s in run.items():
        lengths,sh,stat=s['req_bytes'],s['req_sha256'],s['upstream_status']
        require(s['requests']==len(lengths)==len(sh)==len(stat) and
                all(type(i) is int and i==200 for i in stat),'codex request statuses')
        for j,(h,n) in enumerate(zip(sh,lengths),1):
            require(type(n) is int and n>0,'codex bytes')
            req[r,j]=h,n
    require({k:v['req'] for k,v in usage.items()}=={k:x[0] for k,x in req.items()}, 'codex request keys/digest')
    rows=[r for r in src.load('codex_usage')['rows'] if r['task']==task]
    require(all(type(r['request_bytes']) is int and r['request_bytes']==req[r['run'],r['seq']][1] for r in rows),
            'codex size declaration')
    used=src.load('codex_usage')['bindings']; pinned=src.manifest['objects'][name]; alias=name.split('_')[1]
    require(used[alias+'_evidence_rel']==pinned['path'] and used[alias+'_evidence_sha256']==pinned['sha256'],
            'codex embedded binding')
    require(norm['byte_equal'] is False and issha(norm['id_normalized_canonical_sha256']) and
            req[('r1',1)][0]!=req[('r2',1)][0] and req[('r1',1)][1]==req[('r2',1)][1], 'codex normalized versus literal')
    return {'admitted':len(req),'req1_equal_length':True,'req1_raw_equal':False,'normalized_hash_claim':True}


def states(alphabet):
    pool=tuple(product(alphabet,repeat=2)); table=[]
    for k in range(3):
        for subset in combinations(range(2),k):
            groups=Counter(tuple(w[i] for i in subset) for w in pool)
            table.append({'slots':[i+1 for i in subset], 'groups':len(groups),
                          'size_histogram':dict(sorted(Counter(groups.values()).items())),
                          'worst_size':max(groups.values())})
    ms=min(len(x['slots']) for x in table if x['worst_size']==1)
    return {'worlds':len(pool),'named_r1_origins':dict(sorted(Counter(w.count('R') for w in pool).items())),
            'by_exact_coordinate':table,'minimum_unique':ms,
            'minimizing_subsets':[x['slots'] for x in table if len(x['slots'])==ms and x['worst_size']==1]}


def proof(world, offered):
    # Idealized per-coordinate observations, including an independent negative U only in this toy.
    admissible={}
    for j,role,scope,slot_is_typed in offered:
        if type(j) is not int or not 1<=j<=2 or scope!='target' or slot_is_typed is not True or j in admissible:
            return 'conflict'
        if role!=world[j-1]:
            return 'conflict'
        admissible[j]=role
    return 'exact' if len(admissible)==2 else 'unknown'


def controls(groups,t,req):
    T=groups['T2']['rows']; GL=groups['DSH_GL']['rows']; C=groups['CODEX_T1']['rows']
    other=C[0]
    slot_exchange=dict(req)
    slot_exchange[(T2[0],1)],slot_exchange[(T2[0],2)]=req[(T2[0],2)],req[(T2[0],1)]
    no_position=dict(req); del no_position[(T2[0],1)]
    wrong_hash=dict(req); wrong_hash[(T2[0],1)]=req[(T2[0],2)]
    cases={
        'typed_position_and_hash_pair':bind(t,req),
        'missing_position_does_not_pair':not bind(t,no_position),
        'different_position_does_not_pair':not bind(t,slot_exchange),
        'same_position_wrong_digest_does_not_pair':not bind(t,wrong_hash),
        'equal_digest_does_not_collapse_row_identity':T[7]['earlier_exact_body']==[[1,1]] and len(T)==14,
        'earlier_exact_zero_exists':any(r['earlier_exact_body'] and not r['cached_reported'] for r in GL),
        'positive_without_prior_exact_exists':other['cached_reported']>0 and not other['earlier_exact_body'],
        'rr_and_xx_same_positive_observations':('R','R') in tuple(product('RX',repeat=2)) and
             ('X','X') in tuple(product('RX',repeat=2)) and [T[7]['cached_reported'],T[8]['cached_reported']]==[7552,128],
        'lack_of_receipt_leaves_origin_unknown':proof(('R','R'),[])=='unknown',
        'wrong_origin_receipt_is_conflict':proof(('R','R'),[(1,'X','target',True)])=='conflict',
        'right_label_wrong_target_is_conflict':proof(('R','R'),[(1,'R','other',True)])=='conflict',
        'both_ideal_witnesses_close':proof(('R','X'),[(1,'R','target',True),(2,'X','target',True)])=='exact',
        'boolean_coordinate_refused':proof(('R','R'),[(True,'R','target',True)])=='conflict',
    }
    return cases


def project(src):
    use=src.load('t2_usage'); reg=src.load('t2_requests')
    require(use['schema']=='dsh-deepchain-usage-cache-evidence-v1', 't2 usage type')
    data={'T2':clean(use['rows'],GROUPS['T2'],'prompt_tokens','request_body_sha256','response_sha256')}
    s=src.load('dsh_usage')['rows']
    require(len(s)==24 and all(type(r['upstream_status']) is int and r['upstream_status']==200 for r in s), 'short DSH scope')
    for k in ('DSH_GL','DSH_DS'):
        data[k]=clean([r for r in s if r['run'] in GROUPS[k]],GROUPS[k],'prompt_tokens','request_body_sha256','response_body_sha256')
    c=src.load('codex_usage')['rows']
    require(len(c)==11, 'codex scope')
    cx={}
    for k,task,name in [('CODEX_T1','codex-t1','codex_t1'),('CODEX_T3','codex-t3','codex_t3')]:
        data[k]=clean([r for r in c if r['task']==task],GROUPS[k],'input_tokens','request_sha256','response_sha256',task)
        cx[k]=codex_request(src,name,data[k],task)
    joined=t2(reg,data['T2']); req=joined.pop('same_request_binding_witness')
    require(sum(joined['prompt_equal'])==use['endpoints']['prompt_equal_positions'] and
            7-sum(joined['cached_equal'])==use['endpoints']['cached_diff_positions'] and
            sum(joined['cached_equal'])==use['endpoints']['cached_equal_positions'] and
            data['T2'][T2[1],1]['cached']==use['endpoints']['r2_first_request_cached'],'historic endpoint check')
    groups={k:cohort(data[k],v) for k,v in GROUPS.items()}
    old=src.blobs['old_report'].decode(); prev=src.blobs['t2_usage_notes'].decode()
    old_section=old.split('### 4.66 ',1)[1].split('### 4.67 ',1)[0]
    require('r2 首请求缓存命中说明服务端前缀缓存跨 run 存续' in old_section and
            '同前缀跨 run 缓存复用' in prev,'historic overclaim anchor')
    ctl=controls(groups,data['T2'],req)
    ctl.update({'t2_normalized_not_raw':not any(joined['raw_cross_equal'][2:]) and all(joined['followup_id_normalized_equal']),
                't2_after_title_still_has_main_predecessor':all(r['rows'][0]['edge']==[1,3] for r in joined['prior_only_model']),
                'over_bound_conjunction_not_universal':all(r['exceeds_before_prompt']>=0 for r in joined['prior_only_model']) and
                      any(r['exceeds_before_prompt'] for r in joined['prior_only_model']),
                'codex_id_normalized_not_raw':all(r['normalized_hash_claim'] and not r['req1_raw_equal'] for r in cx.values())})
    require(all(ctl.values()),['controls',[x for x,y in ctl.items() if not y]])
    return {'schema':'historical-cache-origin-support-v1','commit':COMMIT,'source_objects':len(src.blobs),
            't2':joined,'wrapper_time':timing(src.blobs['t2_execution'].decode()),'codex_request_join':cx,
            'cohorts':groups,'worlds':{k:states(h) for k,h in [('W0','RXU'),('W1','RX'),('W2','R')]},
            'fixed_origin_witnesses':{'same_observed_cache':[7552,128],'labeled_sources_known_in_history':False,
                                      'world_a':['R','R'],'world_b':['X','X'],'physical_origin_is_unknown':True},
            'controls':ctl,'limits':['published rounded labels and fingerprints','counter only','no current product capture']}


def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--repo',type=Path,default=Path.cwd())
    ap.add_argument('--manifest',type=Path,default=Path(__file__).with_name('pins.json'))
    ns=ap.parse_args()
    try:
        result=project(Sources(ns.repo,ns.manifest)); print(json.dumps(result,ensure_ascii=False,sort_keys=True,indent=2))
    except (OSError,ValueError,TypeError,KeyError,IndexError,subprocess.SubprocessError) as err:
        print(f'projection refused: {type(err).__name__}: {err}',file=sys.stderr);return 2
    return 0


if __name__=='__main__':
    sys.exit(main())
