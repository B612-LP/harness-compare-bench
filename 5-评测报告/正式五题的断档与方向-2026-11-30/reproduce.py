#!/usr/bin/env python3
"""Compute finite formal-A evidence loss bounds without running historical code."""
from collections import Counter, defaultdict
from fractions import Fraction as F
from itertools import combinations
import argparse, hashlib, json, math, os, re, subprocess, sys
from pathlib import Path

BASE='74e8f6b51233df16c14bc53159644af011377d26'
PIN='6ab86ff393c5e2db66e26f3bf6bcebbe986c54bf70e6043341fd320e71db35a4'
TRACK='A_same_model'
CASES=['bird-ca-schools-15','dabstep-payments-10','exercism-py-6','lcb-recent-hard-4','tb-cargo-plan']
ARMS=['codex','dsh']
ROLE=['score','event','registration','rule','admission','decision','prompt']
ALL=(1<<10)-1
ENV=dict(os.environ,GIT_NO_LAZY_FETCH='1',GIT_NO_REPLACE_OBJECTS='1',GIT_ALLOW_PROTOCOL='',GIT_OPTIONAL_LOCKS='0')


def ck(ok,reason):
    if not ok: raise ValueError(reason)


def sha(b): return hashlib.sha256(b).hexdigest()


def js(b):
    def object_(pairs):
        d=dict(pairs); ck(len(d)==len(pairs),'duplicate JSON member'); return d
    return json.loads(b,object_pairs_hook=object_,parse_constant=lambda _:ck(False,'nonfinite JSON'))


def at(o,p):
    ck(p=='' or p.startswith('/'),'pointer shape')
    for k in p.split('/')[1:]:
        ck(not re.search(r'~(?![01])',k),'malformed pointer escape')
        k=k.replace('~1','/').replace('~0','~')
        if isinstance(o,list):
            ck(re.fullmatch(r'0|[1-9][0-9]*',k) and int(k)<len(o),'index scope'); o=o[int(k)]
        else: o=o[k]
    return o


def locked(repo,spec):
    raw=spec.read_bytes(); ck(sha(raw)==PIN,'presealed manifest'); d=js(raw)
    ck(d['schema']=='a1-claim-outage-inputs-v1' and d['commit']==BASE,'manifest scope')
    def g(*xs): return subprocess.check_output(['git','--no-replace-objects',*xs],env=ENV,cwd=repo,timeout=10)
    files={}; hashes={}
    for v in d['records']:
        p,o=v['path'],v['blob']; ck(p not in files and re.fullmatch('[a-f0-9]{40}',o) and g('ls-tree','-z',BASE,'--',p)==f'100644 blob {o}\t{p}\0'.encode(),'fixed path/object')
        b=g('cat-file','blob',o); ck(len(b)==v['size'] and sha(b)==v['sha256'],'fixed blob bytes'); files[p]=b; hashes[p]=v['sha256']
    ck(len(files)==len({v['blob'] for v in d['records']})==38,'fixed census'); return d,files,hashes


def bind(spec,files,hashes):
    j={p:js(b) for p,b in files.items() if p.endswith('.json')}; used=set()
    def checked(ref,pattern):
        p,q=ref['path'],ref['pointer']; ck(re.fullmatch(pattern,q) and hashes[p]==ref['sha256'] and ref.get('status')=='present','role pointer, digest and status')
        used.add(p); return p,(at(j[p],q) if p in j else files[p])
    def in_event(ev,r,ep):
        n=ep['source']; ck(type(n)is int and 0<=n<len(ev['sources']),'event source index'); u=ev['sources'][n]
        ck((u['path'],u['sha256'],ep['pointer'])==(r['path'],r['sha256'],r['pointer']),'event declares role by exact path/digest/pointer')
    def ids(doc,c):
        return (doc['case'],doc['product'],doc['run_id'])==(c['case'],c['product'],c['run_id'])
    led=j[spec['ledger']]; other=j[spec['prior_graph']]; graph_pins=j[spec['prior_graph_pins']]; sums=j[spec['arithmetic']]
    src={}
    for r in led['formal']:
        if r['track']!=TRACK: continue
        key=(r['product'],r['case']); ck(key not in src and r['admitted'] is True,'official unique slot'); src[key]=r
    ck(len(led['formal'])==25 and len(led['all_formal_attempts'])==30 and set(src)=={(a,c) for a in ARMS for c in CASES},'fixed official roster')
    rows=[]; deps={z:[] for z in ROLE}
    for a in ARMS:
        for c in CASES:
            r=src[a,c]; alias=r['event_id']; p,ev=checked(r['source'],r'/events/(?:0|[1-9][0-9]*)'); deps['event'].append(p)
            ck(ev['identity']['state']=='known' and ev['identity']['value']=={'event_id':alias,'category':ev['category'],'product':a,'group':TRACK,'experiment':ev['experiment'],'case_id':c,'run_id':r['run_id']},'typed event identity')
            ck((ev['event_id'],ev['group'],ev['product'],ev['case_id'])==(alias,TRACK,a,c),'event envelope')
            p,cfg=checked(r['contract']['config'],''); deps['rule'].append(p); ver=cfg['rule_version']; snap=cfg['case_snapshots'][c]; slot=cfg['official_slots']['|'.join((TRACK,a,c))]
            ck(ver==r['contract']['rule_version']==ev['facts']['rule_version']['value'] and all(snap[k]==v for k,v in r['contract_case_snapshot'].items()),'checker contract')
            p,reg=checked(r['registration']['source'],r'/registrations/(?:0|[1-9][0-9]*)'); deps['registration'].append(p); sel=ev['selection']
            ck((reg['event_id'],reg['plan_id'],reg['slot_id'],hashes[p],reg['kind'])==(alias,slot['plan_id'],slot['slot_id'],slot['plan_sha256'],'first') and all(sel.get(k)==v for k,v in reg.items() if k!='event_id'),'exact registration tag')
            in_event(ev,r['registration']['source'],{'source':sel['plan_source'],'pointer':sel['plan_pointer']})
            p,arr=checked(r['admission_source'],'/groups/'+TRACK); deps['admission'].append(p)
            ck(type(arr)is list and len(arr)==len(set(arr))==10 and set(arr)=={w['event_id'] for w in src.values()},'exact admission list')
            v=r['final_adjudication']; u=ev['facts']['final_adjudication']; (ref,),(er,)=v['source_refs'],u['refs']; p,dec=checked(ref,'/final_adjudication'); deps['decision'].append(p); in_event(ev,ref,er)
            ck(v['state']==u['state']=='known' and dec==v['value']==u['value'] and dec=='valid' and j[p]['identity']==ev['identity']['value'] and (j[p]['event_id'],j[p]['run_id'])==(alias,r['run_id']),'old decision and identity')
            (ref,),(er,)=r['score_source_refs'],ev['score']['refs']; p,score=checked(ref,'/score'); deps['score'].append(p); in_event(ev,ref,er)
            ck(ev['score']['state']=='known' and score==r['score']==ev['score']['value'] and score['checker_sha256']==snap['checker.py'] and score['rule_version']==ver and ids(j[p],r),'exact old vote/identity')
            v=j[p]['raw_checker_output']; pair={'bird-ca-schools-15':('correct','n_questions'),'dabstep-payments-10':('correct','n_tasks'),'lcb-recent-hard-4':('passed_problems','total_problems'),'tb-cargo-plan':('passed','total')}.get(c)
            if pair: num,den=(v[k] for k in pair)
            else:
                specids={'forth','poker','dominoes','bowling','zipper','pov'}; checks={x['id']:x['pass'] for x in v['checks']}
                ck(len(checks)==len(v['checks'])==7 and set(checks)==specids|{'input_integrity'} and all(type(x)is bool for x in checks.values()),'exercise predicate census'); num,den=sum(checks[x] for x in specids),len(specids)
            rr=score['reward']; ck(type(num)is type(den)is type(rr)is int and 0<=num<=den and den>0 and rr in (0,1) and (num,den,den,rr)==(score['earned'],score['possible'],score['assessed'],v['reward']),'counts from old receipt')
            (ref,)=r['prompt_sources']; p,b=checked(ref,''); deps['prompt'].append(p)
            ck(sha(b)==ref['expected_sha256']==ref['sha256'] and ref['pin_status']=='match','prompt exact old pin')
            rows.append((a,c,num,den,rr))
    ck(all(len({deps[k][i] for k in ROLE})==7 for i in range(10)) and len(used)==34,'role axes and path census')
    refrows={(v['product'],v['case']):v for v in other['dependency_by_slot'] if v['track']=='A'}
    ck(set(refrows)==set(src) and all((v['S'],v['J'],v['P'],v['prompt_paths'])==(1,6,7,1) for v in refrows.values()),'old graph dimensions')
    prev=graph_pins['entries']
    ck(isinstance(prev,list) and all(isinstance(v,dict) for v in prev),'old graph pin index')
    olds={v['path']:v['sha256'] for v in prev}; ck(all(olds[p]==hashes[p] for p in used),'overlap with previous fixed graph')
    ar=[F(x[2],x[3]) for x in rows]; rewards=[x[4] for x in rows]
    (old,)=[x for x in sums['same_reported_label'] if x['formal_a'] and x['label']==1]
    ck([ar[i]-ar[i+5] for i in range(5)]==[F(v) for v in old['case_differences_in_case_order']] and all(sum(ar[i*5:(i+1)*5])*20==F(old['mean_percentage_points']['exact_by_product'][a]) and sum(rewards[i*5:(i+1)*5])==old['recorded_binary_count_out_of_five'][a] for i,a in enumerate(ARMS)),'old exact mean and reward independently crosschecked')
    return rows,deps,ar,rewards


def masks(xs):
    out=defaultdict(int)
    for i,p in enumerate(xs): out[p]|=1<<i
    return out


def low_high(v,loss):
    got=sum(x if i<5 else -x for i,x in enumerate(v) if not (loss>>i)&1)
    return F(got-sum(bool(loss&(1<<i)) for i in range(5,10)),5), F(got+sum(bool(loss&(1<<i)) for i in range(5)),5)


def signs(ab):
    l,r=ab; return ('-' if l<0 else '')+('0' if l<=0<=r else '')+('+' if r>0 else '')


def hex_(m): return f'{m:03x}'


def pair_gap(v,loss):
    ids=[i for i in range(5) if not (loss&((1<<i)|(1<<(i+5))))]
    return len(ids), (F(sum(v[i]-v[i+5] for i in ids),len(ids)) if ids else None)


def comparison(ar,rr):
    table={}
    for m in range(ALL+1):
        l,h=low_high(ar,m); b0,b1=low_high(rr,m); k,pg=pair_gap(ar,m); _,pb=pair_gap(rr,m)
        # Independent width and adverse-loss accounting; old underlying values must be in every interval.
        target=F(1,675); cut=sum(ar[i] for i in range(5) if m&(1<<i))+sum(1-ar[i] for i in range(5,10) if m&(1<<i))
        ck(l==target-F(cut,5) and h-l==F(bin(m).count('1'),5) and l<=target<=h and b0<=0<=b1,'two endpoint constructions')
        table[m]={'complete_pairs':k,'complete_gap':None if pg is None else str(pg),'complete_binary_gap':None if pb is None else str(pb),
                  'fixed_gap':[str(l),str(h)],'fixed_binary':[str(b0),str(b1)],'weighted_signs':signs((l,h)),'binary_signs':signs((b0,b1))}
    return table


def layer(label,roles,dep,table):
    impact={}
    for role in roles:
        for p,m in masks(dep[role]).items():
            ck(p not in impact,'one object does not switch roles across slots'); impact[p]=(role,m)
    ps=sorted(impact); n=len(ps); children=[]; globally={}; first={}
    for k in range(4):
        count=Counter(); examples={}; idx=Counter(); bin_=Counter(); groups=Counter()
        for z in combinations(ps,k):
            loss=0
            for p in z: loss|=impact[p][1]
            count[loss]+=1; examples.setdefault(loss,z); first.setdefault(loss,(k,z)); t=table[loss]
            i='NA' if t['complete_gap'] is None else str((F(t['complete_gap'])>0)-(F(t['complete_gap'])<0)); idx[i]+=1
            bin_[t['binary_signs']]+=1; groups[t['weighted_signs']]+=1
        ck(sum(count.values())==math.comb(n,k),'enumerated path combinations')
        children.append({'loss_paths':k,'physical_sets':sum(count.values()),'gone_masks':len(count),'complete_direction_by_paths':dict(idx),'fixed_weighted_signs_by_paths':dict(groups),
                         'fixed_binary_signs_by_paths':dict(bin_),'masks':[{'loss':hex_(m),'multiplicity':v,'first':examples[m],**table[m]} for m,v in sorted(count.items())]})
    for key,t in table.items():
        if key not in first: continue
        k,w=first[key]; counts=bin(key).count('1'); state='NA' if t['complete_gap'] is None else str((F(t['complete_gap'])>0)-(F(t['complete_gap'])<0))
        globally.setdefault((counts,state),(k,key,w))
    pos=lambda m: table[m]['weighted_signs']=='+'; tie=lambda m: table[m]['binary_signs']=='0'
    def minimal(p):
        support=[ALL^m for m in range(ALL+1) if p(m)]; least=min(map(lambda y:bin(y).count('1'),support)); ans=[]
        for s in sorted(support):
            if bin(s).count('1')!=least: continue
            required=sorted({v for x in roles for i,v in enumerate(dep[x]) if (s>>i)&1}); ans.append({'support':hex_(s),'paths':required,'path_count':len(required)})
        fewest=min(x['path_count'] for x in ans)
        # Any larger usable slot support contains an inclusion-minimal support; test path minimality over all supports.
        least_all=min(len({v for x in roles for i,v in enumerate(dep[x]) if (s>>i)&1}) for s in support)
        ck(least_all<=fewest,'minimal certificate'); force=sorted(v for v,(_,m) in impact.items() if not p(m))
        ck(all(p(m) for v,(_,m) in impact.items() if v not in force),'sufficient protection');
        return {'fewest_slots':least,'minimum_role_paths_any_support':least_all,'smallest_slot_certificates':ans,'single_outage_must_protect':force,'single_outage_protected_count':len(force)}
    near=[]
    for n_lost in range(11):
        x,y=globally.get((n_lost,'-1')),globally.get((n_lost,'1'))
        if x and y:
            near.append({'gone_slots_each':n_lost,'opposite_complete_gap_witnesses':[{'path_count':v[0],'lost':hex_(v[1]),'paths':v[2],'complete_gap':table[v[1]]['complete_gap'],'fixed_gap':table[v[1]]['fixed_gap']} for v in (x,y)]})
    return {'paths':n,'impacts':[{'path':p,'role':impact[p][0],'loss':hex_(impact[p][1])} for p in ps],
            'k_tables':children,'equal_census_near':near,'strict_weighted':minimal(pos),'forced_binary_tie':minimal(tie)}


def project(spec,files,hashes):
    rows,dep,ar,rr=bind(spec,files,hashes); table=comparison(ar,rr)
    out={lab:layer(lab,ROLE[:n],dep,table) for lab,n in (('S',1),('J',6),('P',7))}
    paths_ca=dep['score'][4]; p=next(v for v in out['S']['k_tables'][1]['masks'] if v['first']==(paths_ca,))
    a=next(v for v in out['J']['impacts'] if v['role']=='admission')
    controls={'one_unsupported_cell_already_can_flip_complete_pair':F(p['complete_gap'])<0 and p['weighted_signs']=='-0+',
              'all_tickets_unchanged_but_admission_loss_eliminates_J':a['loss']=='3ff' and not (set(dep['score'])&{a['path']}),
              'known_High_DSH_cell_can_disappear_without_losing_strict_positive':table[1<<5]['weighted_signs']=='+' and table[1<<5]['complete_pairs']==4,
              'loss_census_not_direction':all(out[x]['equal_census_near'] for x in out),
              'no_complete_pair_is_not_zero':table[ALL]['complete_gap'] is None and table[ALL]['fixed_gap']==['-1','1'],
              'forced_binary_tie_is_not_three_all_remaining_mean_tie':all(out[x]['forced_binary_tie']['fewest_slots']==10 for x in out)}
    ck(all(controls.values()),'preplanned contrast controls');
    return {'schema':'a1-evidence-outage-claims-v1','commit':BASE,'source_paths':38,'ordered_slots':[{'arm':r[0],'case':r[1],'points':r[2],'denominator':r[3],'reward':r[4]} for r in rows],
            'historical_permanent':{'by_arm_mean':{a:str(sum(ar[i*5:(i+1)*5])/5) for i,a in enumerate(ARMS)},'gap':str(F(1,675)),'rewards':{a:sum(rr[i*5:(i+1)*5]) for i,a in enumerate(ARMS)}},
            'layers':out,'controls':controls,'scope':'historical records held fixed; synthetic path outage only; independent marginal bounds, not a causal effect or probability'}


def main():
    p=argparse.ArgumentParser(); p.add_argument('--repo',type=Path,default=Path('.')); p.add_argument('--pins',type=Path,default=Path(__file__).resolve().with_name('pins.json')); a=p.parse_args()
    print(json.dumps(project(*locked(a.repo,a.pins)),sort_keys=True,ensure_ascii=False,indent=2))


if __name__=='__main__':
    try: main()
    except (ValueError,TypeError,KeyError,IndexError,OSError,subprocess.SubprocessError) as e: sys.exit(f'reprojection refused: {type(e).__name__}: {e}')
