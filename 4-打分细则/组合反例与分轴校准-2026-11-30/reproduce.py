#!/usr/bin/env python3
"""Data-only finite composed calibration; no captured content or old code is executed."""
import argparse
from collections import Counter, defaultdict
from dataclasses import dataclass, replace
import hashlib
from itertools import combinations, product
import json
from pathlib import Path
import re
import subprocess
import sys

PIN = '84d378bfc5455cb7032b0cc690827c6f5cd4e4fbf89941dce7becfde904756a5'
BASE = '90c6288956b7d133926259c90ceafa857964985a'
ROLES = {'legacy','legacy_note','modern','precedence','teacher'}
IMPL = ('G','F1','F2','F3','F4','F5','F6')
LIMITS = (0,1,2,3,8)
AXES = (('ok','wrong','miss'),('full','gap'),('O','E','U'),('0','1','D'))
BASE_POINT = tuple(axis[0] for axis in AXES)
OPTIONS = tuple(product(*AXES))
PARAMS = {'0':'{"a":0}', '1':'{"a":1}', 'D':r'{"a":0,"\u0061":1}'}


def require(ok, note):
    if not ok:
        raise ValueError(note)


class DuplicateName(ValueError):
    pass


def unique_pairs(pairs):
    out = {}
    for k,v in pairs:
        if k in out:
            raise DuplicateName('duplicate decoded member')
        out[k] = v
    return out


def json_strict(raw):
    return json.loads(raw, object_pairs_hook=unique_pairs)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def sources(repo, manifest):
    raw = manifest.read_bytes()
    require(sha(raw)==PIN, 'fixed manifest digest mismatch')
    m = json_strict(raw)
    require(m['commit']==BASE and set(m['entries'])==ROLES, 'fixed manifest roles')
    result = {}; seen = set()
    def g(*argv):
        return subprocess.check_output(('git','--no-replace-objects','-C',str(repo),*argv), timeout=10)
    for role, item in sorted(m['entries'].items()):
        oid = item['oid']; path = item['path']
        require(re.fullmatch('[0-9a-f]{40}',oid) and oid not in seen, 'blob identity')
        require(g('rev-parse',f'{BASE}:{path}').decode().strip()==oid, 'pinned role/path')
        data = g('cat-file','blob',oid)
        require(sha(data)==item['sha256'], 'fixed blob digest mismatch')
        result[role] = data; seen.add(oid)
    return result


def signature(value):
    return json.dumps(value,sort_keys=True,separators=(',',':'),ensure_ascii=True)


def equivalence(rows):
    groups=defaultdict(list)
    for case,v in rows.items():
        groups[signature(v)].append(case)
    return sorted(sorted(xs) for xs in groups.values() if len(xs)>1)


def count_by(keys, values):
    freq=Counter(values)
    return {k:freq[k] for k in keys}


def historical(src):
    old = json_strict(src['legacy']); new = json_strict(src['modern'])
    require(old['schema']=='first-tool-group-derived-v1' and len(old['fields'])==9, 'old schema')
    require(set(old['slots'])==set(new['slots'])=={'Codex-r1','Codex-r2','DSH-r1','DSH-r2'}, 'four fixed slots')
    require(all(q.decode() in src[r].decode() for q,r in [(b'U4','legacy_note'),('错绑'.encode(),'precedence'),('所有反例应得到预期裁定'.encode(),'teacher')]), 'source note scope')
    index={k:i for i,k in enumerate(old['fields'])}
    def old_state(row):
        require(len(row)==len(index), 'old row width')
        flag=row[index['group_value_equal']]
        require(flag is None or type(flag) is bool, 'old state type')
        return 'same' if flag is True else 'diff' if flag is False else 'unknown'
    def modern_state(row):
        w,h,m,a=(row[k] for k in ('W','H','exact_group_membership','exact_group_args_equal'))
        require(w in ('open','closed') and h in ('bound_closed','bound_open','unbound_wrong_slot','bound_missing_tail_anchor'), 'new surface vocab')
        require((m is None or type(m) is bool) and (a is None or type(a) is bool), 'new compare type')
        require((w=='closed' and h=='bound_closed')==(m is not None), 'new membership coverage')
        require((m is True)==(a is not None), 'new args coverage')
        return (w,h,'same' if a is True else 'args_diff' if a is False else 'member_diff' if m is False else 'unknown')
    slots={}; overlap=Counter(); states=Counter()
    for slot, rows in old['slots'].items():
        table=new['slots'][slot]
        require(set(table['original'])==set(table['encoding']) and table['original']==table['encoding'], 'new original and encoding projection')
        surface=Counter((w,h) for w,h,s in map(modern_state,table.values()))
        nstate=count_by(('same','args_diff','member_diff','unknown'), (s for w,h,s in map(modern_state,table.values())))
        overlap.update(surface); states.update(nstate)
        slots[slot]={'old':{'rows':len(rows),'whole':count_by(('same','diff','unknown'),map(old_state,rows.values())), 'identical_fields':equivalence(rows)},
                     'new':{'rows':len(table),'joint':nstate,'identical_fields':equivalence(table),
                            'surface_counts':{'|'.join(k):v for k,v in sorted(surface.items())}}}
    nold=sum(v['old']['rows'] for v in slots.values()); nnew=sum(v['new']['rows'] for v in slots.values())
    require((nold,nnew)==(41,46) and [new[k] for k in ('historical_rows','planned_derivations','post_review_derivations','new_runs')]==[4,39,3,0], 'historical scope')
    a=old['slots']['Codex-r2']; b=new['slots']['Codex-r2']
    require(a['U4_coherent_wrong_call_id']==a['U7_drop_second_call_and_result'], 'genuine projected collision')
    left,right=(b[k] for k in ('pair_rekey','pair_delete'))
    return {'old_rows':nold,'new_rows':nnew,'source_historical':4,'old_derivations':nold-4,'new_declared_derivations':[39,3],
            'old_whole':{k:sum(s['old']['whole'][k] for s in slots.values()) for k in ('same','diff','unknown')},
            'new_joint':dict(states),'new_surface_counts':{'|'.join(k):v for k,v in sorted(overlap.items())},
            'new_one_local_structurally_closed':{'W_only':sum(v for (w,h),v in overlap.items() if w=='closed' and h!='bound_closed'),
                                                'H_only':sum(v for (w,h),v in overlap.items() if w!='closed' and h=='bound_closed')},
            'old_collision_new_group_counts':{'W':[left['W_count'],right['W_count']], 'H':[left['H_counts'],right['H_counts']],
                                            'membership':[left['exact_group_membership'],right['exact_group_membership']]}, 'slots':slots}


def wire(r,v):
    p=PARAMS[v]
    if r=='O':
        return json.dumps({'b':p,'k':9},ensure_ascii=True,sort_keys=True,separators=(',',':')).encode('utf-8')
    return (json.dumps({'k':9,'b':p},ensure_ascii=True,indent=2)+'\n').encode('utf-8')


def observe(c,r,v):
    raw=wire(r,v)
    if c=='gap':
        raw=raw[:1]
        try:
            json_strict(raw)
        except json.JSONDecodeError:
            return '?','?'
        raise ValueError('gap decoded as closed')
    outer=json_strict(raw)
    require(type(outer) is dict and set(outer)=={'b','k'} and type(outer['b']) is str and type(outer['k']) is int and outer['k']==9, 'outer object fields')
    allowed='E' if r=='E' else 'O'
    rep=allowed if raw==wire(allowed,v) else 'conflict'
    try:
        inner=json_strict(outer['b'])
    except DuplicateName:
        return rep,'dup'
    require(type(inner) is dict and set(inner)=={'a'} and type(inner['a']) is int and inner['a'] in (0,1), 'inner strict type')
    return rep,str(inner['a'])


@dataclass(frozen=True)
class Witness:
    position:str
    coverage:str
    representation:str
    strict_value:str
    local:str

    def ordered(self):
        return self.position,self.coverage,self.representation,self.strict_value,self.local


def certify(p,c,r,v):
    local=v if p=='ok' and c=='full' and r in ('O','E') and v in ('0','1') else '?'
    return Witness(p,c,r,v,local)


def produce(pair, impl):
    results=[]
    for i,(p,c,r,v) in enumerate(pair):
        rep,val=observe(c,r,v)
        if impl=='F2' and c=='full' and r=='E' and p=='wrong':
            p='ok'
        if impl=='F3' and c=='full' and r=='U' and pair[1-i][1]=='gap':
            rep='O'
        if impl=='F5' and c=='full' and r=='E' and val=='dup':
            raw=json_strict(wire(r,v))['b']
            def first_wins(pairs):
                o={}
                for k,x in pairs:
                    if k not in o:
                        o[k]=x
                return o
            val=str(json.loads(raw,object_pairs_hook=first_wins)['a'])
        results.append(certify(p,c,rep,val))
    if impl=='F4':
        for i,(p,c,r,v) in enumerate(pair):
            if c=='gap' and p!='ok':
                results[1-i]=replace(results[1-i],local='?')
    w,h=results
    compare='unknown' if '?' in (w.local,h.local) else 'same' if w.local==h.local else 'diff'
    if impl=='F6' and all(c=='full' and r=='E' for p,c,r,v in pair) and '?' not in (w.local,h.local):
        compare='same'
    whole='reject' if any(x.position=='wrong' or x.representation=='conflict' for x in results) else compare
    if impl=='F1' and whole=='reject' and any(x.coverage=='gap' for x in results):
        whole='unknown'
    return w.ordered(),h.ordered(),compare,whole


def key(pair):
    return '|'.join('.'.join(x) for x in pair)


def distance(pair):
    return sum(x!=y for z in pair for x,y in zip(z,BASE_POINT))


def smallest(labels, masks):
    counts=Counter(); keys={}
    for code,mask in masks:
        if mask:
            counts[mask]+=1
            keys.setdefault(mask,code)
    cover=0
    for mask in counts:
        cover |= mask
    dp={0:(0,1,())}
    for mask in sorted(counts):
        old=tuple(dp.items())
        for union,(n,k,path) in old:
            neu=union|mask
            if neu==union:
                continue
            v=n+1; w=k*counts[mask]; example=(*path,mask)
            was=dp.get(neu)
            if was is None or was[0]>v:
                dp[neu]=(v,w,example)
            elif was[0]==v:
                dp[neu]=(v,was[1]+w,was[2])
        require(len(dp)<2**22,'finite coverage domain')
    n,k,chosen=dp[cover]
    assertors=[]
    for mask in chosen:
        without=0
        for m in chosen:
            if m!=mask:
                without|=m
        missing=cover&~without
        require(missing,'globally minimal set must be irredundant')
        assertors.append({'fixture':keys[mask], 'lost_edges_if_removed':[label for i,label in enumerate(labels) if missing&(1<<i)]})
    return {'minimum':n,'min_suites':k,'detectable_edges':[lab for i,lab in enumerate(labels) if cover&(1<<i)],
            'unseparated_edges':[lab for i,lab in enumerate(labels) if not cover&(1<<i)],'nonempty_patterns':len(counts),'witness':assertors}


def matrix(rows, mode):
    def pick(x):
        return x[-1] if mode=='whole' else x
    all_edges=[(i,j) for i,j in combinations(range(len(IMPL)),2)]
    labels=[f'{IMPL[i]}:{IMPL[j]}' for i,j in all_edges]
    g_edges=all_edges[:6]; g_labels=labels[:6]
    values=[(k,t,[pick(b) for b in obs]) for k,t,obs in rows]
    output={}
    for top in LIMITS:
        pairs=[(k,t,b) for k,t,b in values if t<=top]
        matches={lab:{'different':0,'min_t':None} for lab in labels}
        all_masks=[]; detect=[]; codes=set()
        for code,t,views in pairs:
            mask=0
            for i,(a,b) in enumerate(all_edges):
                if views[a]!=views[b]:
                    mask|=1<<i
                    row=matches[labels[i]]; row['different']+=1
                    if row['min_t'] is None or row['min_t']>t:
                        row['min_t']=t
            all_masks.append((code,mask)); detect.append((code,mask&63)); codes.add(code)
        require(len(codes)==len(all_masks), 'fixture identity repeats')
        output[str(top)]={'fixtures':len(pairs),'pairs':matches,'detect':smallest(g_labels,detect), 'diagnose':smallest(labels,all_masks)}
    return output


def fixture_checks():
    g=BASE_POINT; E=('ok','full','E','0'); u=('ok','full','U','0')
    g1=('ok','full','O','1'); dup=('ok','full','O','D')
    gap=('ok','gap','O','0'); bad=('wrong','gap','O','0'); badfull=('wrong','full','O','0')
    tests={'equivalent_outer_distinct_bytes':wire('O','0')!=wire('E','0') and json_strict(wire('O','0'))==json_strict(wire('E','0')) and produce((g,E),'G')[-1]=='same',
           'wrong_permit_same_raw':wire('U','0')==wire('E','0') and produce((g,u),'G')[-1]=='reject' and produce((g,E),'G')[-1]=='same',
           'same_count_distinct_values':len(wire('O','0'))==len(wire('O','1')) and produce((g,g1),'G')[-1]=='diff',
           'escaped_duplicate_rejected':produce((g,dup),'G')[1][-2:] == ('dup','?') and produce((g,dup),'G')[-1]=='unknown',
           'gap_not_closed_even_if_wrong':produce((g,bad),'G')[1]==('wrong','gap','?','?','?') and produce((g,bad),'G')[-1]=='reject',
           'suppressed_relation_does_not_suppress_local':produce((g,badfull),'G')[0][-1]=='0' and produce((g,badfull),'G')[-2:]==('unknown','reject'),
           'opposite_conflict_not_erased_by_gap':produce((u,gap),'G')[-1]=='reject' and produce((u,gap),'F1')[-1]==produce((u,gap),'F3')[-1]=='unknown',
           'one_candidate_does_not_certify_opposite':produce((g,('miss','full','O','0')),'G')[1]==('miss','full','O','0','?')}
    require(all(tests.values()),'byte control refused')
    return tests


def project(src):
    old=historical(src)
    checks=fixture_checks()
    rows=[]
    for pair in product(OPTIONS,repeat=2):
        rows.append((key(pair),distance(pair),tuple(produce(pair,b) for b in IMPL)))
    require(len(rows)==2916,'fixed Cartesian population')
    whole=matrix(rows,'whole'); axes=matrix(rows,'axes')
    f4=whole['8']['pairs']['G:F4']['different']==0 and axes['8']['pairs']['G:F4']['different']>0
    return {'schema':'composed-observation-calibration-v1','history':old,'model':{'candidate_pairs':len(rows),'factors_per_surface':[list(a) for a in AXES],
            'change_histogram':{str(k):sum(t==k for _,t,_ in rows) for k in range(9)},'whole':whole,'axes':axes,
            'assertion_F4_status_invariant_but_not_full':f4,'byte_controls':checks}}


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--repo',type=Path,default=Path.cwd()); p.add_argument('--manifest',type=Path,default=Path(__file__).with_name('pins.json'))
    args=p.parse_args()
    try:
        val=project(sources(args.repo,args.manifest))
    except (ValueError, TypeError, KeyError, OSError, subprocess.SubprocessError) as e:
        print(f'projection refused: {type(e).__name__}: {e}',file=sys.stderr); return 2
    print(json.dumps(val,indent=2,sort_keys=True,ensure_ascii=False)); return 0


if __name__=='__main__':
    raise SystemExit(main())
