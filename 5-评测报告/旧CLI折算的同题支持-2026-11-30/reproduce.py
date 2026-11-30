#!/usr/bin/env python3
"""Recount a fixed historical USD proxy. No archived program or request executes."""
import argparse
import ast
from collections import Counter, defaultdict
import csv
from dataclasses import dataclass, replace
from datetime import datetime, timedelta
from decimal import Decimal
from fractions import Fraction
import hashlib
import io
import json
from pathlib import Path
import re
import subprocess
import sys

PIN = '842f27891b160422bea762f7bbf628cf1f0a1876b118d6a8e6a5ef57401c254a'
ROLES = {'book', 'cost_code', 'cost_notes', 'rate', 'table', 'usage', 'usage_notes'}
ARMS = ('codex', 'dsh')
COMP = ('hit', 'miss', 'out')
VALCOLS = ('input_cache_hit_tok', 'input_cache_miss_tok', 'output_tok')
USECOLS = ('sum_input_hit', 'sum_input_miss', 'sum_output')
MONEYS = ('cost_usd', 'cost_usd_offpeak_bound', 'cost_usd_peak_bound')
COLS = ('run_id','batch','harness','case','model','reasoning_effort','adjudication','started_at','duration_s','regime',*VALCOLS,'of_which_reasoning_tok','api_calls',*MONEYS,'checks')
BATCHES = ('r1023-cli-dsf-low','r1024-probe-区分度','r1025-candidates','r1027-isolated','r1028-repeats')
HEX = re.compile(r'[0-9a-f]{64}')
OID = re.compile(r'[0-9a-f]{40}')
NO = 'negative'
ZE = 'zero'
PO = 'positive'


def need(ok, name):
    if not ok:
        raise ValueError(name)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def parse(data):
    def build(pairs):
        d = dict(pairs)
        need(len(d) == len(pairs), 'duplicate JSON member')
        return d
    def bad(_):
        raise ValueError('non-JSON numeric literal')
    return json.loads(data, object_pairs_hook=build, parse_float=Decimal, parse_constant=bad)


class Source:
    def __init__(self, repo, manifest):
        pin = manifest.read_bytes()
        need(sha(pin) == PIN, 'fixed manifest digest mismatch')
        packet = parse(pin)
        need(set(packet) == {'commit', 'paths'} and type(packet['commit']) is str and OID.fullmatch(packet['commit']) and set(packet['paths']) == ROLES, 'manifest schema')
        self.raw = {}
        hashes = set()
        for role, row in packet['paths'].items():
            need(set(row) == {'blob', 'path', 'sha256'} and OID.fullmatch(row['blob']) and HEX.fullmatch(row['sha256']), 'manifest row')
            oid = self.git(repo, 'rev-parse', packet['commit'] + ':' + row['path']).decode('ascii').strip()
            need(oid == row['blob'], 'git locator identity')
            data = self.git(repo, 'cat-file', 'blob', oid)
            need(sha(data) == row['sha256'], 'fixed data digest')
            self.raw[role] = data
            hashes.add(oid)
        need(len(hashes) == len(ROLES), 'distinct inputs')

    @staticmethod
    def git(repo, *args):
        return subprocess.check_output(['git', '--no-replace-objects', '-C', str(repo), *args], timeout=8, stderr=subprocess.DEVNULL)

    def __getitem__(self, key):
        return self.raw[key]


def ident(run, batch, case, arm):
    need(type(run) is type(batch) is type(case) is type(arm) is str and batch in BATCHES and arm in ARMS and re.fullmatch(r'[a-z0-9][a-z0-9-]*',case), 'typed run identity')
    if batch == 'r1028-repeats':
        m = re.fullmatch(re.escape(f'{batch}/runs/{arm}__{case}__r') + '([23])', run)
        need(m is not None, 'repeat suffix identity')
        return (batch, case, int(m.group(1)))
    wanted = (f'{batch}/runs/{arm}__{case}' if batch == 'r1027-isolated' else f'{batch}/{case}__{arm}')
    need(run == wanted, 'declared run identity')
    return (batch, case, 1)


def nat(v):
    return type(v) is int and v >= 0


def integer_string(s):
    need(type(s) is str and re.fullmatch(r'0|[1-9][0-9]*',s), 'integer string')
    return int(s)


def numeric(v):
    return type(v) in (int,Decimal) and Decimal(v).is_finite()


def near(d, nanos):
    return numeric(d) and abs(Decimal(d)*10**9 - nanos) < Decimal('0.5')


def vadd(rows):
    rows=list(rows)
    return tuple(sum(row[k] for row in rows) for k in range(3))


def vsub(x,y):
    return tuple(a-b for a,b in zip(x,y))


def vtimes(x,n):
    return tuple(n*v for v in x)


def dot(x,y):
    return sum(a*b for a,b in zip(x,y))


def fstr(x):
    return str(Fraction(x))


def sign(x):
    return NO if x < 0 else PO if x > 0 else ZE


def rate_scope(src, book):
    rate=parse(src['rate'])['models']['deepseek-flash']['price_usd_per_1m_tokens']
    ns=[]
    for tag, key in (('off-peak','off_peak'),('peak','peak')):
        vals=tuple(rate[k][key] for k in ('input_cache_hit','input_cache_miss','output'))
        need(all(numeric(v) and v>0 and v*1000 == int(v*1000) for v in vals),'positive integral nanos per token')
        need(vals == tuple(book['rates_used'][tag][k] for k in COMP),'archived price carrier mismatch')
        ns.append(tuple(int(v*1000) for v in vals))
    need(ns[0] == (3,150,600) and ns[1] == vtimes(ns[0],2),'fixed USD model profile')
    return ns[0]


def source_roles(src):
    tree=ast.parse(src['cost_code'].decode('utf-8','strict'))
    roots={n.name:n for n in tree.body if isinstance(n,ast.FunctionDef)}
    out={}
    for arm in ARMS:
        fun=roots['extract_'+arm]
        returns=[n for n in ast.walk(fun) if isinstance(n,ast.Return)]
        need(len(returns)==1 and isinstance(returns[0].value,ast.Dict),'static return typed')
        block=returns[0].value
        value=[v for k,v in zip(block.keys,block.values) if isinstance(k,ast.Constant) and k.value=='calls']
        need(len(value)==1,'static extractor count field')
        if arm=='codex':
            need(isinstance(value[0],ast.Constant) and type(value[0].value) is int and value[0].value==1,'Codex count placeholder shape')
            checks=[n for n in ast.walk(fun) if isinstance(n,ast.If) and 'turn.completed' in {v.value for v in ast.walk(n.test) if isinstance(v,ast.Constant)}]
            need(len(checks)==1,'Codex last retained usage selector')
            out[arm]='literal_one_with_turn_completed_aggregate'
        else:
            need(isinstance(value[0],ast.Name) and value[0].id=='n','DSH usage counter returned')
            checks=[n for n in ast.walk(fun) if isinstance(n,ast.If) and 'inputTokens' in {v.value for v in ast.walk(n.test) if isinstance(v,ast.Constant)}]
            need(len(checks)==1,'DSH usage predicate')
            incr=[n for n in checks[0].body if isinstance(n,ast.AugAssign) and isinstance(n.target,ast.Name) and n.target.id=='n' and isinstance(n.op,ast.Add) and isinstance(n.value,ast.Constant) and type(n.value.value) is int and n.value.value==1]
            need(len(incr)==1,'DSH one increment per qualifying usage shape')
            out[arm]='qualifying_usage_records'
    notes=src['cost_notes'].decode('utf-8'); other=src['usage_notes'].decode('utf-8')
    need(all(x in notes for x in ('仅裁定 V（主表口径）','| ├ codex | 22','| └ dsh | 22','非 DeepSeek 后台账单')),'historic display boundary')
    need(all(x in other for x in ('c=codex、d=dsh','r1027-isolated 两场不同 case','非统计推断')),'source note boundaries')
    return out


@dataclass(frozen=True)
class Row:
    key: tuple
    arm: str
    valid: str
    multiplier: int
    use: tuple
    old_count: int
    other_count: int


def usage_census(src):
    d=parse(src['usage']); arr=d['a_group_runs']
    need(type(arr) is list and len(arr)==44,'older token evidence roster')
    index={}
    for row in arr:
        need(type(row) is dict and row['run'] not in index,'duplicated token source identity')
        index[row['run']]=row
    return index


def old_display(rows, raw, rates):
    need(set(raw)=={'hit','miss','out','usd','n'} and type(raw['n']) is int and raw['n']==len(rows),'summary dimensions')
    need(vadd(r.use for r in rows)==tuple(raw[k] for k in COMP) and all(nat(raw[k]) for k in COMP),'summary usage')
    need(near(raw['usd'],sum(r.multiplier*dot(r.use,rates) for r in rows)),'summary nanos')


def read_rows(src):
    book=parse(src['book']); rates=rate_scope(src, book); usage=usage_census(src)
    stream=io.StringIO(src['table'].decode('utf-8-sig','strict'),newline='')
    table=csv.DictReader(stream)
    need(tuple(table.fieldnames)==COLS,'CSV column schema')
    csv_rows={}
    for row in table:
        need(set(row)==set(COLS) and set(type(x) for x in row.values())=={str} and row['run_id'] not in csv_rows,'CSV shape or duplicate key')
        csv_rows[row['run_id']]=row
    need(type(book['runs_total']) is int and book['runs_total']==len(csv_rows)==len(usage)==len(book['rows'])==44 and book['failures']==[],'historical output roster')
    need(set(csv_rows)==set(usage)=={r['run_id'] for r in book['rows']},'strict complete artifact join')
    out=[]; known=set()
    for source in book['rows']:
        rid=source['run_id']; csv_row=csv_rows[rid]; u=usage[rid]
        need(set(source)==set(COLS),'book row shape')
        arm=source['harness']; key=ident(rid,source['batch'],source['case'],arm)
        need((key,arm) not in known,'duplicate typed slot')
        known.add((key,arm))
        need((u['batch'],u['case'],u['harness'],u['model'])==(key[0],key[1],arm,source['model']),'token carrier role/case/batch/model')
        need(source['model']=='deepseek-flash' and source['reasoning_effort']=='low','declared historical config')
        need(source['adjudication'] in ('V','X') and source['regime'] in ('off-peak','peak'),'known row status and multiplier')
        mult=1 if source['regime']=='off-peak' else 2
        actual=tuple(source[k] for k in VALCOLS)
        first=sum(actual[:2]); total=sum(actual)
        need(all(nat(x) for x in actual) and actual==tuple(u[k] for k in USECOLS) and all(nat(u[k]) for k in USECOLS),'three stats and two carriers')
        need(all(nat(u[k]) for k in ('sum_input','total_tokens','sum_cache_write')) and u['sum_input']==first and u['total_tokens']==total and u['sum_cache_write']==0,'totals and cache write scope')
        old=source['api_calls']; extra=u['n_calls']; reason=source['of_which_reasoning_tok']
        need(nat(old) and nat(extra) and old>0 and extra>0 and len(u['per_call_input'])==extra and all(nat(x) for x in u['per_call_input']),'typed counters and inventory')
        if arm=='codex':
            need(old==1 and nat(reason) and nat(u['sum_reasoning']) and reason==u['sum_reasoning'] and reason<=actual[2] and u['usage_source']=='token_count(total_token_usage)' and u['per_call_input_semantic']=='cumulative_turn.completed' and u['cross_check_turn_completed']=='match','Codex layer and reasoning')
            p=u['per_call_input']
            need(p[-1]==first and p[0]==u['call1_prefix_tokens'] and all(a<=b for a,b in zip(p,p[1:])), 'Codex declared cumulative layer')
        else:
            need(reason=='' and u['sum_reasoning'] is None and u['usage_source']=='status.step_end.usage(per_call)' and u['per_call_input_semantic']=='per_call_step_end' and u['cross_check_turn_completed'] is None,'DSH layer and reasoning')
        interval=source['duration_s']; start=datetime.fromisoformat(source['started_at'])
        need(numeric(interval) and interval>=0 and start.utcoffset()==timedelta(hours=8),'archived clock labels only')
        low=dot(actual,rates)
        for name, n in zip(MONEYS,(mult*low,low,2*low)):
            need(near(source[name],n) and near(Decimal(csv_row[name]),n),'USD displays under half a nano')
        for name in COLS:
            a=csv_row[name]; b=source[name]
            if name in (*VALCOLS,'api_calls') or (name=='of_which_reasoning_tok' and arm=='codex'):
                need(type(b) is int and integer_string(a)==b,'two typed archives')
            elif name in (*MONEYS,'duration_s'):
                need(numeric(b) and Decimal(a)==Decimal(b),'two decimal archive values')
            else:
                need(type(b) is str and a==b,'two textual archive values')
        out.append(Row(key,arm,source['adjudication'],mult,actual,old,extra))
    old_display(out,book['grand_all'],rates)
    old_display([r for r in out if r.valid=='V'],book['grand_V_only'],rates)
    need(set(book['by_batch'])==set(BATCHES) and set(book['by_harness'])==set(ARMS),'archival support labels')
    for b in BATCHES:
        old_display([r for r in out if r.key[0]==b],book['by_batch'][b],rates)
    for arm in ARMS:
        old_display([r for r in out if r.arm==arm],book['by_harness'][arm],rates)
    return out,rates


def groups(rows):
    out=defaultdict(dict)
    for r in rows:
        need(r.arm not in out[r.key],'no duplicate arm in one pair key')
        out[r.key][r.arm]=r
    return {k:out[k] for k in sorted(out)}


def bucket(group):
    if len(group)==1:
        return 'single_'+next(iter(group.values())).valid
    need(set(group)==set(ARMS),'two distinct arm labels')
    return ''.join(sorted(r.valid for r in group.values()))


def common(group):
    return len(group)==2 and set(group)==set(ARMS) and len({r.multiplier for r in group.values()})==1


def total(rows,rates):
    amounts={}
    for arm in ARMS:
        own=[r for r in rows if r.arm==arm]
        use=vadd(r.use for r in own); wuse=vadd(vtimes(r.use,r.multiplier) for r in own)
        pieces=tuple(a*b for a,b in zip(wuse,rates))
        amounts[arm]={'runs':len(own),'use':use,'weighted_use':wuse,'nanos_by_component':pieces,'nanos':sum(pieces)}
    return {'rows':sum(v['runs'] for v in amounts.values()),'arms':amounts,'grand_nanos':sum(v['nanos'] for v in amounts.values()),
            'delta_nanos':amounts['codex']['nanos']-amounts['dsh']['nanos'],
            'delta_use':vsub(*(amounts[a]['use'] for a in ARMS)),
            'delta_weighted_use':vsub(*(amounts[a]['weighted_use'] for a in ARMS)),
            'delta_nanos_by_component':vsub(*(amounts[a]['nanos_by_component'] for a in ARMS))}


def mids(nums):
    data=sorted(nums); a=len(data)//2
    return Fraction(data[a]) if len(data)%2 else Fraction(data[a-1]+data[a],2)


def observed(pairs,rates):
    ds=[dot(rates,r['difference'])*r['m'] for r in pairs]
    by_case=defaultdict(list)
    for row,d in zip(pairs,ds):
        by_case[row['key'][1]].append(d)
    cmeans={k:Fraction(sum(v),len(v)) for k,v in sorted(by_case.items())}
    loo=[sum(ds)-d for d in ds]
    return {'counts':signs(ds),'sum':sum(ds),'mean':fstr(Fraction(sum(ds),len(ds))),'median':fstr(mids(ds)),
            'cases':{k:{'n':len(by_case[k]),'mean':fstr(v),'sign':sign(v)} for k,v in cmeans.items()},
            'equal_case_mean':fstr(sum(cmeans.values())/len(cmeans)),
            'leave_one_sum':{'by_pair':loo,'counts':signs(loo),'extrema':[min(loo),max(loo)]},
            'leave_one_mean_extrema':[fstr(Fraction(n,len(ds)-1)) for n in (min(loo),max(loo))]}


def signs(counts):
    c=Counter(sign(x) for x in counts)
    return {k:c[k] for k in (NO,ZE,PO)}


def scenario(blocks):
    labels=[k for k,_ in blocks]; deltas=[v for _,v in blocks]
    base=sum(deltas); sums=[0]; witness={}
    for d in deltas:
        sums+= [x+d for x in sums]
    agg={k:0 for k in (NO,ZE,PO)}
    extrema=[min(sums)+base,max(sums)+base]
    for i,x in enumerate(sums):
        x+=base; st=sign(x); agg[st]+=1
        witness.setdefault(st,(x,i))
    w=lambda i: [key for j,key in enumerate(labels) if i&(1<<j)]
    return {'blocks':labels,'assignments':len(sums),'counts':agg,'extrema':extrema,
            'extreme_peak_choices':[w(sums.index(n-base)) for n in extrema],
            'sign_witness':{k:{'delta_nanos':x,'peak':w(i)} for k,(x,i) in witness.items()}}


def axis(a,b,lo,hi):
    root=-Fraction(b,a) if a else None
    cuts=[lo]+([root] if a and root>lo and (hi is None or root<hi) else [])+([hi] if hi is not None else [])
    output=[]
    for i,x in enumerate(cuts):
        output.append({'point':fstr(x),'sign':sign(a*x+b)})
        y=cuts[i+1] if i+1<len(cuts) else None
        if y is not None or hi is None:
            q=(x+y)/2 if y is not None else x+1
            output.append({'open':[fstr(x),fstr(y) if y is not None else None],'sign':sign(a*q+b)})
    return {'slope':a,'offset':fstr(b),'crossing':fstr(root) if root is not None else None,'segments':output}


def price_view(u):
    h,m,o=u; hr=Fraction(1,50); out=Fraction(4)
    corn=[(x,y, h*x + m + o*y) for x in (0,1) for y in (1,8)]
    return {'coefficient_use':u,'at_archive_ratio':fstr(h*hr+m+o*out),
            'hit_ratio_axis_at_o4':axis(h,m+4*o,Fraction(0),Fraction(1)),
            'out_ratio_axis_at_h1over50':axis(o,h*hr+m,Fraction(0),None),
            'rectangle_corners':[list(t) for t in corn], 'rectangle_extrema':[min(t[2] for t in corn),max(t[2] for t in corn)]}


def controls(rows, gp):
    r=next(x for x in rows if x.key[0]=='r1028-repeats')
    rp=[x for x in rows if x.arm==r.arm and x.key[:2]==r.key[:2]]
    need(len(rp)==2,'repeat control basis')
    def fails(fn):
        try: fn()
        except ValueError: return True
        return False
    vv=next(v for v in gp.values() if bucket(v)=='VV')
    bad=dict(vv); bad['codex']=replace(bad['codex'],multiplier=3-bad['dsh'].multiplier)
    conflicts=[(a,b) for a in rows for b in rows if a.arm!=b.arm and a.key[1]==b.key[1] and a.key!=b.key]
    fixed={'collapsed_repeats_rejected':fails(lambda:groups([replace(x,key=(*x.key[:2],1)) for x in rp])),
           'repeated_path_without_suffix_rejected':fails(lambda:ident(f'{r.key[0]}/runs/{r.arm}__{r.key[1]}',r.key[0],r.key[1],r.arm)),
           'case_only_key_rejects_real_near_pairs':bool(conflicts) and all(a.key!=b.key for a,b in conflicts),
           'split_price_rejected_in_common_assignment':common(vv) and not common(bad),
           'other_labels_not_double_valid':all(any(r.valid=='X' for r in g.values()) or len(g)<2 for g in gp.values() if bucket(g)!='VV'),
           'count_axis_not_cost':any(r.use and r.old_count!=r.other_count for r in rows),
           'placeholder_boolean_not_numeric':not nat(True)}
    need(all(fixed.values()),'one or more declared controls failed')
    return fixed


def project(src):
    extractor=source_roles(src); rows,rates=read_rows(src); gp=groups(rows)
    dim=Counter(bucket(g) for g in gp.values()); need(dict(dim)=={'VV':17,'VX':3,'XX':1,'single_V':2},'archive pair roster')
    paired=[g for g in gp.values() if len(g)==2]
    need(all(common(g) for g in paired),'paired archived multiplier disagreement')
    both=[g for g in paired if bucket(g)=='VV']
    vv=[r for g in both for r in g.values()]
    exclude=[r for g in gp.values() if bucket(g)!='VV' for r in g.values() if r.valid=='V']
    allv=[r for r in rows if r.valid=='V']
    d={}
    for k,ss in (('all_rows',rows),('V_rows',allv),('all_double_arm_rows',[r for g in paired for r in g.values()]),('double_V_rows',vv),('V_not_in_double_V',exclude),('X_rows',[r for r in rows if r.valid=='X']),('V_of_mixed_pairs',[r for g in paired if bucket(g)=='VX' for r in g.values() if r.valid=='V']),('V_singles',[r for g in gp.values() if bucket(g)=='single_V' for r in g.values()])):
        d[k]=total(ss,rates)
    for base,split in [('all_rows',('V_rows','X_rows')),('V_rows',('double_V_rows','V_not_in_double_V')),('V_not_in_double_V',('V_of_mixed_pairs','V_singles'))]:
        need(d[base]['delta_nanos']==sum(d[k]['delta_nanos'] for k in split) and d[base]['delta_nanos_by_component']==vadd(d[k]['delta_nanos_by_component'] for k in split),'exact support decomposition')
    pp=[]; rows_list=[]
    for key,g in gp.items():
        z=bucket(g)
        rows_list.append({'key':key,'adjudication_by_arm':{k:g[k].valid for k in ARMS if k in g},'archived_multiplier':next(iter(g.values())).multiplier,'class':z})
        if z=='VV':
            u=vsub(g['codex'].use,g['dsh'].use)
            m=g['codex'].multiplier
            pp.append({'key':key,'m':m,'difference':u,'off_peak_delta_nanos':dot(u,rates),'archive_delta_nanos':m*dot(u,rates)})
    blocks=defaultdict(int)
    for p in pp:
        blocks[p['key'][0]]+=p['off_peak_delta_nanos']
    att=observed(pp,rates)
    base=sum(blocks.values()); bcount=scenario(sorted(blocks.items())); pcount=scenario([(list(r['key']),r['off_peak_delta_nanos']) for r in pp]); two=scenario([('all_pairs',base)])
    need(len(blocks)==4 and bcount['assignments']==16 and pcount['assignments']==2**17 and att['sum']==d['double_V_rows']['delta_nanos'],'common assignment domains')
    need(two['extrema']==sorted([base,2*base]),'uniform multiplier limits')
    counts={}
    for arm in ARMS:
        own=[r for r in rows if r.arm==arm]
        counts[arm]={'rows':len(own),'same':sum(r.old_count==r.other_count for r in own),'old_sum':sum(r.old_count for r in own),'other_sum':sum(r.other_count for r in own),
                     'old_minmax':[min(r.old_count for r in own),max(r.old_count for r in own)],'other_minmax':[min(r.other_count for r in own),max(r.other_count for r in own)]}
    return {'schema':'paired-historical-usd-v1','source_paths':len(src.raw),'components':COMP,'nanos_per_token':rates,'scope_counts':dict(dim),
            'join':{'full_run_rows':len(rows),'token_component_checks':3*len(rows),'cost_displays_per_carrier':3*len(rows),'note_product_totals_scope':'all_rows','archived_pair_price_label_matches':len(paired),'extractor_static':extractor,'counter_comparison':counts},
            'totals':d,'roster':rows_list,'double_V_pairs':pp,'equal_pair_metrics_nanos':att,
            'tiers':{'archive':att['sum'],'uniform_low':base,'uniform_high':2*base,'uniform_two_choices':two,'per_batch_base_nanos':dict(sorted(blocks.items())), 'per_batch_shared':bcount,'per_pair_shared':pcount},
            'relative_rates':{'actual_schedule':price_view(d['double_V_rows']['delta_weighted_use']),'uniform_low':price_view(d['double_V_rows']['delta_use'])},
            'controls':controls(rows,gp),
            'unresolved':['actual_billing','actual_request_identity_and_count','effective_price_on_history_dates','usage_capture_completeness','product_cost_effect']}


def main():
    here=Path(__file__).resolve(); ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--repo',type=Path,default=Path.cwd()); ap.add_argument('--manifest',type=Path,default=here.with_name('pins.json')); ns=ap.parse_args()
    try:
        result=project(Source(ns.repo,ns.manifest)); print(json.dumps(result,ensure_ascii=False,sort_keys=True,indent=2))
    except (OSError,KeyError,ValueError,TypeError,subprocess.SubprocessError,ArithmeticError,SyntaxError) as e:
        print(f'projection refused: {type(e).__name__}: {e}',file=sys.stderr); return 2
    return 0


if __name__=='__main__':
    raise SystemExit(main())
