#!/usr/bin/env python3
"""Fixed anonymous C/R shapes and value-coordinate fault guarantees; no capture or identity recovery."""
import argparse
from collections import Counter
from functools import lru_cache
from hashlib import sha1, sha256
from itertools import combinations, permutations, product
import json
from math import comb, factorial, prod
import os
from pathlib import Path
import subprocess

PIN='971cf2669dd1a85a38ed24dfb9472e25bb246bfa'
HISTORY='2297074a0db904e71bb03bb0fa645ebd6b332cd9'
PREFIX='4-打分细则/匿名工具配对与身份凭据-2026-11-29/'
OBJECTS={'pins.json':('0976fa1dc233dcdb08eb43bcd38bb20f1c17f572',29675),
         'lineage.json':('2ae4ab0d3d45fe9a867f019f96d2e398971684af',27605),
         'README.md':('5492e815a20703c379050db0bf8b516b72ba35ff',4955)}
ARMS={'codex','dsh'}
CASES={'bird-ca-schools-15','dabstep-payments-10','exercism-py-6','lcb-recent-hard-4','tb-cargo-plan'}
SCHEMES=['fixed','lifo','fifo']


def need(ok,msg):
    if not ok:raise ValueError(msg)


def sha(b):return sha256(b).hexdigest()


def fixed_inputs(repo):
    env={k:v for k,v in os.environ.items() if not k.startswith('GIT_')}
    env.update(GIT_NO_REPLACE_OBJECTS='1',GIT_NO_LAZY_FETCH='1',GIT_ALLOW_PROTOCOL='',GIT_TERMINAL_PROMPT='0',GIT_CONFIG_NOSYSTEM='1',GIT_CONFIG_GLOBAL=os.devnull)
    def git(*args):
        return subprocess.run(['git','--no-replace-objects','-c','protocol.allow=never','-C',str(repo),*args],env=env,check=True,stdout=subprocess.PIPE,stderr=subprocess.PIPE).stdout
    source={}; pinned={}
    for name,(oid,size) in OBJECTS.items():
        path=PREFIX+name
        need(git('rev-parse','--verify',PIN+':'+path).decode().strip()==oid,'fixed tree path mismatch: '+name)
        b=git('cat-file','blob',oid)
        need(len(b)==size and sha1(f'blob {len(b)}\0'.encode()+b).hexdigest()==oid,'fixed object bytes mismatch: '+name)
        source[name]=b; pinned[name]={'path':path,'blob':oid,'bytes':size,'sha256':sha(b)}
    return source,pinned


def analyze_word(word):
    h=0; lo=0; c=[]; r=[]; blocks=[]; choices=[]; peak=0; start=0
    for i,x in enumerate(word):
        if x=='C':h+=1; peak=max(peak,h); c.append(i)
        elif x=='R':choices.append(h); h-=1; r.append(i); lo=min(lo,h)
        else:raise ValueError('bad C/R alphabet')
        if h==0:
            blocks.append(tuple(range(start,len(r)))); start=len(r)
    if lo<0 or h!=0:return None
    need(all(blocks),'zero-pair block')
    return c,r,blocks,prod(choices),peak


def parity(m):
    return sum(m[i]>m[j] for i in range(len(m)) for j in range(i+1,len(m)))%2


def mask_pop(x):return bin(x).count('1')


def full_mappings(word):
    parsed=analyze_word(word); need(parsed is not None,'cannot enumerate illegal word')
    c,r,_,_,_=parsed
    return tuple(p for p in permutations(range(1,len(c)+1)) if all(c[k-1]<r[i] for i,k in enumerate(p)))


def differences(mappings):
    signed=[(w,parity(w)) for w in mappings]; found={}
    for (v,p),(w,q) in combinations(signed,2):
        d=0
        for i,(x,y) in enumerate(zip(v,w)):
            if x!=y:d|=1<<i
        found.setdefault((d,p^q),(v,w))
    return found


def observed_distances(diff,observed):
    if not diff:return None,None
    d=min(mask_pop(a&observed) for a,p in diff)
    b=min(mask_pop(a&observed)+p for a,p in diff)
    return d,b


def exact_distances(blocks,observed):
    missing=[sum(not (observed>>i&1) for i in b) for b in blocks if len(b)>1]
    if not missing:return None,None
    large=sum(m>=2 for m in missing)
    if large:return 0, (0 if large>1 or max(missing)>2 else 1)
    return (1,2) if any(missing) else (2,3)


def pair_swap_masks(blocks):
    return {1<<i|1<<j for b in blocks for i,j in combinations(b,2)}


def validate_swaps_and_parity(diff,blocks,n):
    signed_swaps={d for d,p in diff if mask_pop(d)==2 and p==1}
    need(signed_swaps==pair_swap_masks(blocks),'same-block arbitrary swap/cross-block prohibition')
    need(all(mask_pop(d)>=2 and (mask_pop(d)!=2 or p==1) for d,p in diff),'pairwise permutation or parity identity')
    possible=comb(n,2)
    return len(signed_swaps),possible-len(signed_swaps)


def verify_projections(diff,blocks,n):
    census=Counter()
    for s in range(1<<n):
        got=observed_distances(diff,s); expected=exact_distances(blocks,s)
        need(got==expected,'projected exact distance theorem disagrees with enumeration')
        k='unique' if got[0] is None else f'{got[0]},{got[1]}'
        census[k]+=1
        if got[0]==2:
            need(all(observed_distances(diff,s^(1<<i))[0]>=1 for i in range(n) if s>>i&1),'known single erasure loses identification')
    return census


@lru_cache(maxsize=None)
def permutation_block(k):
    word='C'*k+'R'*k; c,r,blocks,ways,peak=analyze_word(word)
    ps=full_mappings(word); df=differences(ps)
    need(len(ps)==ways==factorial(k) and peak==k,'actual plateau template factorial census')
    swaps,cross=validate_swaps_and_parity(df,blocks,k)
    return {'ways':len(ps),'swap_position_pairs':swaps,'cross_block_swap_position_pairs':cross,
            'distinct_difference_mask_parity_patterns':len(df),'observed_subset_distance_counts':dict(sorted(verify_projections(df,blocks,k).items()))}


def exhaustive():
    stats=Counter(); classes=Counter(); by_n=[]; specials={}
    for n in range(6):
        here=Counter()
        for w in product('CR',repeat=2*n):
            word=''.join(w); here['binary_words']+=1
            x=analyze_word(word)
            if x is None:here['illegal_words']+=1; continue
            here['legal_words']+=1
            c,r,blocks,no,peak=x; ps=full_mappings(word)
            need(len(c)==len(r)==n and len(ps)==no,'all compatible permutations match prefix product')
            df=differences(ps); yes,no=validate_swaps_and_parity(df,blocks,n)
            hist=verify_projections(df,blocks,n); classes.update(hist)
            here['full_mappings']+=len(ps); here['distinct_mapping_pairs']+=comb(len(ps),2)
            here['same_block_result_position_pairs']+=yes; here['cross_block_result_position_pairs']+=no
            here['position_subsets']+=sum(hist.values()); here['mapping_subset_observations']+=len(ps)*(1<<n)
            here['unique_words']+=int(len(ps)==1)
            if word in ('','CCRR','CRCR','CCRCRR','CCRCRCRR','CCRRCCRR'):
                specials[word]={'full_mappings':len(ps),'zero_block_sizes':[len(b) for b in blocks],
                                'observed_subset_distance_counts':dict(sorted(hist.items())), 'peak_balance':peak}
        stats.update(here); by_n.append({'pairs':n,**dict(sorted(here.items()))})
    need((stats['binary_words'],stats['legal_words'],stats['illegal_words'],stats['unique_words'])==(1365,65,1300,6),'short-word census')
    return {'max_pairs':5,'totals':dict(sorted(stats.items())), 'by_pairs':by_n,
            'distance_pair_histogram':dict(sorted(classes.items())), 'near_word_subset_census':specials}


def expected_lineage(l,n,ks,number):
    h=Counter(ks); call_choices={str(k):k*h[k] for k in sorted(h)}
    within=sum(comb(k,2) for k in ks); rel={}
    if comb(n,2)>within:rel['S']=comb(n,2)-within
    if within:rel['XN']=within
    want={'complete_type_matching_possible':True,'calls':n,'results':n,'terminal_balance':0,'prefix_min':0,
          'full_matchings':number,'forced_call_result_links':h[1], 'peak_visible_balance':max(ks,default=0),
          'call_choices_hist':call_choices,'call_pair_relation_support_hist':rel}
    need(all(type(l[k]) is type(v) and l[k]==v for k,v in want.items()),'per-slot lineage shape/force/support mismatch')
    return want


def normalize_slots(src,lin,readme):
    need(src['git_commit']==lin['commit']==HISTORY,'prior studies disagree about their input pin')
    need(src['binding_counts']=={'dsh_k_length_and_digest':15,'codex_alias_and_lines_and_pooled_tool_counts':15},'old binding census')
    need(src['block_columns']==['first_R','last_R','match_count_decimal','U_fixed','min_V_lifo','max_V_fifo'],'fixed old block columns')
    needed={(a,c,k) for a,c,k in product(ARMS,CASES,range(1,4))}
    p={(v['arm'],v['case'],v['label']):v for v in src['slot_results']}
    q={(v['arm'],v['case'],v['rep']):v for v in lin['slots']}
    need(len(p)==len(src['slot_results'])==len(q)==len(lin['slots'])==30 and p.keys()==q.keys()==needed,'exact anonymous joint scope')
    need(all(t in readme for t in ('18 个不唯一','| 367／342 |','367 | 349 | 18','503 | 391 | 112','870 | 740 | 130')),'published scale anchors')
    out=[]; allstats={}; slot_near=[]
    for key in sorted(needed):
        arm,case,label=key; v=p[key]; w=q[key]
        ranges=[]; ks=[]; cursor=1
        for first,last,m,u,lo,hi in v['blocks']:
            k=last-first+1
            need(type(first) is type(last) is int and first==cursor and k>0,'block not positive consecutive')
            # At the jth R of a k-pair balanced block, choices <= k-j+1. Equality of products
            # implies every factor equal; at R1 all k C must already exist, so the block is C^kR^k.
            need(m==str(factorial(k)) and (u,lo,hi)==(k-1,k-1,k-1),'block does not force all-calls-before-first-result or old budget differs')
            ks.append(k); ranges.append((first,last)); cursor=last+1
        n=cursor-1; number=prod(factorial(k) for k in ks); u=n-len(ks)
        need((v['pair_count'],v['causal_bijections_exact'],v['U_fixed'],v['min_V_lifo'],v['max_V_fifo'])==(n,str(number),u,u,u),'slot prior counts differ')
        word=''.join('C'*k+'R'*k for k in ks)
        _,_,blocks,derived_count,peak=analyze_word(word)
        need(derived_count==number and [len(b) for b in blocks]==ks,'reconstructed word differs from its counts')
        current=expected_lineage(w,n,ks,number)
        mask=lambda ps:sum(1<<(j-1) for j in ps)
        for s in SCHEMES:
            o=v[s+'_omit']; f=v['witness_result_indices'][s]
            expected_omit=[b if s=='fixed' else a for a,b in ranges]
            need(o==expected_omit and f==sorted(set(range(1,n+1))-set(o)) and len(f)==u,'old witness positions or coverage changed')
            need(exact_distances(blocks,mask(f))==((1,2) if number>1 else (None,None)),'old position witness distance')
        relevant=[j for (a,b) in ranges if b>a for j in range(a,b+1)]
        full=mask(relevant); need(exact_distances(blocks,full)==((2,3) if number>1 else (None,None)),'full nontrivial distance')
        for j in relevant:
            need(exact_distances(blocks,full^(1<<(j-1)))==(1,2),'one deletion from minimum rejected')
        for j in v['witness_result_indices']['fixed']:
            s=mask(v['witness_result_indices']['fixed'])^(1<<(j-1))
            need(exact_distances(blocks,s)==(0,1),'one deletion from old minimum still identifies table without bit')
        h=Counter(ks); relevant_b=len(ks)-h[1]; table_unique=number==1
        # Anonymous control: turn the first two result assignments of one ambiguous block into a transposition.
        if relevant:
            a,b=next((a,b) for a,b in ranges if b>a)
            ident=tuple(range(1,n+1)); sw=list(ident); sw[a-1],sw[a]=sw[a],sw[a-1]; sw=tuple(sw)
            cp,rp,_,_,_=analyze_word(word)
            need(all(cp[k-1]<rp[i] for i,k in enumerate(sw)) and parity(sw)==1 and parity(ident)==0,'real shape anonymous adjacent pair control')
            old=frozenset(v['witness_result_indices']['fixed'])
            omitted_swap=(a,b)
            sw2=list(ident); sw2[a-1],sw2[b-1]=sw2[b-1],sw2[a-1]; sw2=tuple(sw2)
            need(all(cp[k-1]<rp[i] for i,k in enumerate(sw2)) and parity(sw2)==1 and {j for j in old if ident[j-1]!=sw2[j-1]}=={a},'old witness sharpness in actual shape')
            slot_near.append({'slot':[arm,case,label],'same_block_exchange_result_positions':list(omitted_swap),
                              'observed_in_old_scheme':[a],'old_pin_distance':1,'complete_nontrivial_pin_distance':2,'parity_distance_increment':1})
        out.append({'arm':arm,'case':case,'label':label,'result_pairs':n,'zero_blocks':len(ks),'singleton_blocks':h[1],
                    'nontrivial_blocks':relevant_b,'ordered_block_sizes':ks,'block_size_histogram':{str(k):h[k] for k in sorted(h)},
                    'max_block_k':peak,'inferred_cr_word_sha256':sha(word.encode()),'feasible_tables':str(number),
                    'lineage_forced_links':current['forced_call_result_links'],'old_fixed_min_clean_value_pins':u,
                    'old_fixed_observed_result_indices':v['witness_result_indices']['fixed'],
                    'all_nontrivial_observed_result_indices':relevant,'min_value_pins_identify_and_detect_without_parity':len(relevant),
                    'extra_value_pins_over_old_minimum':relevant_b,'parity_bit_needed_for_ambiguous_table':int(not table_unique),
                    'old_distance':[None,None] if table_unique else [1,2],
                    'full_nontrivial_distance':[None,None] if table_unique else [2,3],
                    'parity_augmented_min_clean_value_pins_optional':max(0,u-1),
                    'conditional_unique_table':table_unique})
    for arm in ('codex','dsh','all'):
        rows=[r for r in out if arm=='all' or r['arm']==arm]; hh=Counter(); choice=Counter(); relation=Counter()
        for r in rows:
            hh.update({int(k):v for k,v in r['block_size_histogram'].items()})
            key=(r['arm'],r['case'],r['label']); choice.update(q[key]['call_choices_hist']); relation.update(q[key]['call_pair_relation_support_hist'])
        subtotal=lambda k:sum(r[k] for r in rows)
        ns=subtotal('result_pairs'); ss=subtotal('singleton_blocks'); bs=subtotal('zero_blocks'); ambig=sum(not r['conditional_unique_table'] for r in rows)
        u=subtotal('old_fixed_min_clean_value_pins'); d=subtotal('min_value_pins_identify_and_detect_without_parity'); z=subtotal('extra_value_pins_over_old_minimum')
        need((len(rows),ns,bs,u,u,u)==tuple(src['totals'][arm][k] for k in ('slots','pair_count','blocks','U_fixed','min_V_lifo','max_V_fifo')),'old published arm totals differ')
        need(ns-ss==d==u+z and bs==ss+z and u==ns-bs,'count identities')
        if arm!='all':
            l=lin['arms'][arm]
            need([ns,ns]==l['calls_results'] and dict(choice)==l['call_choices_hist'] and dict(relation)==l['call_pair_relation_support_hist'] and
                 (len(rows),ambig,len(rows)-ambig)==(l['full_shape_compatible_slots'],l['full_shape_multiple_slots'],l['full_shape_unique_slots']), 'old lineage arm totals differ')
        allstats[arm]={'slots':len(rows),'unique_slots':len(rows)-ambig,'ambiguous_slots':ambig,'pairs':ns,'zero_blocks':bs,
                       'singleton_blocks':ss,'nontrivial_blocks':z,'block_size_histogram':{str(k):hh[k] for k in sorted(hh)},
                       'min_clean_value_pins':u,'min_id_and_detect_value_pins_without_parity':d,'extra_value_pins':z,
                       'old_pins_and_independent_bits_for_id_and_detect':[u,ambig],
                       'full_pins_and_independent_bits_for_id_and_correct':[d,ambig],
                       'minimum_id_and_correct_value_pins_without_parity':None if ambig else 0,
                       'optional_noiseless_min_after_one_bit_per_ambiguous_slot':[u-ambig,ambig]}
    need((allstats['all']['pairs'],allstats['all']['zero_blocks'],allstats['all']['ambiguous_slots'])==(870,740,18),'frozen corpus census')
    return out,allstats,slot_near


def local_distance(a,b):return sum(x!=y for x,y in zip(a,b))


def near_controls():
    v=(1,2); w=(2,1); e=(1,1); ps=full_mappings('CCRR'); c=tuple(t+(parity(t),) for t in ps)
    need(ps==(v,w) and [t for t in ps if t[0]==2]==[w],'CCRR old pin single-error silent substitution')
    need(all(local_distance(e,t)==1 for t in ps) and e not in ps and [t for t in ps if t[0]==1]==[v],'known erasure vs unknown one-value corruption')
    need(w in ps and local_distance(v,w)==2,'two coordinated value errors trivially undetected without independent parity')
    a=e+(0,); b=e+(1,)
    need([t for t in c if local_distance(a,t)<=1]==[v+(0,)] and [t for t in c if local_distance(b,t)<=1]==[w+(1,)],'independent bit resolves duplicated call corruption')
    clean=(1,2,1); need([t for t in c if local_distance(clean,t)<=1]==[v+(0,)],'independent bit itself can be corrupted within radius one')
    ps2=full_mappings('CCRRCCRR'); true=(1,2,3,4); mistaken=(2,1,3,4); twice=(2,1,4,3)
    old=lambda t:(t[0],t[2]); observation=old(mistaken); actual=old(true)
    need(all(t in ps2 for t in (true,mistaken,twice)) and local_distance(observation,actual)==1 and
         [t for t in ps2 if old(t)==observation]==[mistaken] and parity(true)!=parity(mistaken),'two-block recomputed parity dependence')
    same_trusted_bit=(2,3,0); old_codes=[old(t)+(parity(t),) for t in ps2]
    need(same_trusted_bit not in old_codes and [t for t in ps2 if parity(t)==0 and local_distance(old(t),same_trusted_bit[:2])==1]==[true,twice], 'trusted-bit partial reading still not universally correctable')
    need(full_mappings('CRCR')==(v,),'CRCR unique table')
    np=full_mappings('CCRCRR'); need(len(np)==4,'non-plateau primitive control')
    return {'CCRR':{'tables':ps,'only_R1_corrupted_value':2,'unique_silent_wrong_table':w,'full_corruption':e,
                    'full_pin_radius_one_candidates':ps,'known_R2_erased_R1_equals_1_recovers':v,
                    'two_value_swap_passes_without_independent_bit':True,'radius_one_with_bit_0':v,'radius_one_with_bit_1':w,
                    'bad_bit_only_recovers':v},
            'CRCR':{'tables':[v],'no_value_pin_required':True,'read_error_detection_only_on_observed_fields':True},
            'CCRCRR':{'tables':np,'same_block_swap_result_position_pairs':3},
            'CCRRCCRR':{'fixed_block_sizes':[2,2],'true_table':true,'single_corruption_equals_observation_of_table':mistaken,
                        'identical_observation':observation,'true_vs_from_corrupted_projection_parity':[parity(true),parity(mistaken)],
                        'true_independent_bit_distinguishes':True,'recomputed_from_unique_completed_wrong_projection_is_not_independent':True,
                        'even_when_bit_trusted_this_partial_receipt_can_be_a_midpoint':same_trusted_bit,
                        'two_radius_one_tables_with_trusted_bit':[true,twice]}}


def main():
    a=argparse.ArgumentParser(description=__doc__); a.add_argument('--repo',type=Path,required=True); ns=a.parse_args()
    obj,bind=fixed_inputs(ns.repo); data,totals,w=normalize_slots(json.loads(obj['pins.json']),json.loads(obj['lineage.json']),obj['README.md'].decode())
    templates={str(k):permutation_block(k) for k in sorted(map(int,totals['all']['block_size_histogram']))}
    out={'fixed_commit':PIN,'prior_basis_from_receipts':HISTORY,'source_bindings':bind,'scope':'fixed coordinate value fault on fully constrained anonymous causal bijections; no provenance or actual binding',
         'whole_table_id_required_for_detection_or_correction_budget':True,'distance_null_means_single_legal_table_not_unbounded_empirical_claim':True,
         'distance_vector_order':['raw_value_projection','plus_one_independent_table_parity_bit'],'minimum_budget_pair_order':['number_of_value_pins','number_of_independent_bits_one_per_ambiguous_slot'],
         'per_slot':data,'totals':totals,'all_observed_block_size_templates':templates,'anonymous_sharpness_on_ambiguous_slots':w,
         'exhaustive_small':exhaustive(),'near_controls':near_controls()}
    print(json.dumps(out,ensure_ascii=False,sort_keys=True,separators=(',',':')))


if __name__=='__main__':main()
