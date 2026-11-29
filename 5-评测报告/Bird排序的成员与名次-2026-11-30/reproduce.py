#!/usr/bin/env python3
"""Project public Bird rank fields; never execute archived SQL, checker or candidate."""
import argparse
import collections
import decimal
import hashlib
import itertools
import json
import math
from pathlib import Path
import re
import sqlite3
import subprocess
import tempfile


SLOTS = ('a_c', 'a_d', 'w', 'n_c1', 'n_c2', 'n_c3', 'n_d1', 'n_d2', 'n_d3')
QUESTIONS = (31, 17)
EN = '`Enrollment (K-12)`'
FM = '`Free Meal Count (K-12)`'


def require(value, reason):
    if not value:
        raise ValueError(reason)


def sha(value):
    return hashlib.sha256(value).hexdigest()


def read_fixed(repo, pin):
    manifest = json.loads(pin.read_bytes())
    commit = manifest['commit']
    items = manifest['items']
    needed = {'db', 'schema', 'questions', 'truth', 'checker'} | {
        slot + '_' + kind for slot in SLOTS for kind in ('answer', 'ticket', 'judge')
    }
    require(set(items) == needed, 'pin roster')
    require(re.fullmatch(r'[a-f0-9]{40}', commit), 'commit pin')
    def git(*args):
        return subprocess.check_output(['git', '-C', str(repo), *args], timeout=25)
    blobs = {}
    for key, info in items.items():
        require(set(info) == {'path', 'oid', 'sha256', 'bytes'}, 'pin form')
        path = info['path']
        require(isinstance(path,str) and not path.startswith('/') and ':' not in path
                and all(piece not in ('', '.', '..') for piece in path.split('/')), 'pin path')
        bind = git('ls-tree','--full-tree','-z', commit, '--', path)
        wanted = ('100644 blob ' + info['oid'] + '\t' + path + '\0').encode()
        require(bind == wanted, 'pin tree: ' + key)
        blob = git('cat-file','blob',info['oid'])
        require(len(blob) == info['bytes'] and sha(blob) == info['sha256'], 'pin bytes: ' + key)
        blobs[key] = blob
    return blobs, len({x['oid'] for x in items.values()})


def bounded_inputs(db):
    with tempfile.TemporaryDirectory(prefix='bird-rank-') as out:
        path = Path(out) / 'fixed.sqlite'
        path.write_bytes(db)
        path.chmod(0o400)
        con = sqlite3.connect(path.as_uri() + '?mode=ro&immutable=1', uri=True)
        try:
            con.execute('PRAGMA query_only=ON')
            def fetch(statement):
                cur = con.execute(statement)
                rows = cur.fetchmany(20_001)
                require(len(rows) <= 20_000 and cur.fetchone() is None, 'row cap')
                return rows
            en = fetch('SELECT CDSCode,' + EN + ',' + FM + ' FROM frpm')
            direct = fetch('SELECT CAST(' + FM + ' AS REAL) / ' + EN + ',' + FM + '/' + EN + ',' + FM + '*1.0/' + EN + ',1.0*' + FM + '/' + EN + ' FROM frpm ORDER BY ' + EN + ' DESC LIMIT 2 OFFSET 9')
            score = fetch('SELECT schools.CDSCode, schools.CharterNum, satscores.AvgScrWrite FROM schools '
                          'INNER JOIN satscores ON schools.CDSCode = satscores.cds WHERE satscores.AvgScrWrite > 499')
            sql_rank = fetch('SELECT schools.CharterNum, satscores.AvgScrWrite, '
                             'RANK() OVER (ORDER BY satscores.AvgScrWrite DESC) FROM schools '
                             'INNER JOIN satscores ON schools.CDSCode = satscores.cds WHERE satscores.AvgScrWrite > 499 '
                             'AND schools.CharterNum IS NOT NULL')
        finally:
            con.close()
    return en, [tuple(r) for r in zip(*direct)], score, sql_rank


def valid_num(value):
    return value is None or type(value) in (int,float) and math.isfinite(value)


def ratio(row):
    _, en, free = row
    return None if en is None or en == 0 or free is None else float(free) / en


def bag(pair):
    return tuple(sorted(pair, key=lambda x: (x is None, 0 if x is None else x)))


def norm_num(value):
    return None if value is None else round(value, 6)


def aliases(target, rows, key):
    counts = collections.Counter(map(key, (ratio(r) for r in rows if r[1] is not None and r[1] > 0)))
    a,b=map(key,target)
    return {'supports':[counts[a],counts[b]], 'unordered_distinct_pairs':math.comb(counts[a],2) if a==b else counts[a]*counts[b]}


def top_window(rows, start=9, length=2):
    require(len(rows) >= start+length+1 and len({r[0] for r in rows}) == len(rows), 'q31 row join')
    require(all(type(k) is str and valid_num(e) and valid_num(f) for k,e,f in rows), 'q31 type')
    rows = sorted(rows, key=lambda x: (x[1] is None, 0 if x[1] is None else -x[1], x[0]))
    cursor = 0
    touched = []
    stages = []
    for e, group in itertools.groupby(rows,key=lambda x:x[1]):
        g = tuple(group)
        end=cursor+len(g)
        take=max(0,min(end,start+length)-max(cursor,start))
        if take:
            touched.append({'first_rank':cursor+1,'last_rank':end,'bucket':len(g),'take':take,'splits_bucket':len(g)>take})
            stages.append((g,take))
        cursor=end
    require(math.prod(math.perm(len(group), take) for group,take in stages) <= 500_000, 'target projection cap')
    axes = [tuple(itertools.permutations(group,take)) for group,take in stages]
    mem, exact, unord, rounded_seq, rounded_bag = set(),set(),set(),set(),set()
    for chunks in itertools.product(*axes):
        pair = tuple(itertools.chain.from_iterable(chunks))
        values=tuple(map(ratio,pair)); rounds=tuple(map(norm_num,values))
        mem.add(frozenset(r[0] for r in pair));exact.add(values);unord.add(bag(values))
        rounded_seq.add(rounds);rounded_bag.add(bag(rounds))
    target = tuple(map(ratio,rows[start:start+length]))
    near = [x[1] for x in rows[start-1:start+length+1]]
    differences = [float(near[0])-near[1],float(near[2])-near[3]] if not any(e is None for e in near) else None
    return {'n':len(rows),'positive_enrollment':sum(r[1] is not None and r[1]>0 for r in rows),
            'null_enrollment':sum(r[1] is None for r in rows),'null_free':sum(r[2] is None for r in rows),
            'zero_enrollment':sum(r[1] == 0 for r in rows),'boundary_gaps':differences,'touched':touched,
            'orders':math.prod(map(len,axes)),'member_sets':len(mem),'raw_sequences':len(exact),
            'raw_bags':len(unord),'normalized_sequences':len(rounded_seq),'normalized_bags':len(rounded_bag),
            'raw_pool':aliases(target,rows,lambda x:x),'normalized_pool':aliases(target,rows,norm_num),
            'reverse_raw_sequence_equal':target==target[::-1], 'reverse_normalized_bag_equal':bag(tuple(map(norm_num,target)))==bag(tuple(map(norm_num,target[::-1])))},exact,rows


def ranks(rows):
    ordered=sorted(rows,key=lambda r:(-r[2],r[0]))
    dense,competition,row_number = {},{},{}
    next_ord=1
    for i,(_, g) in enumerate(itertools.groupby(ordered,key=lambda r:r[2]),1):
        grouped=list(g)
        for j,(key,_,_) in enumerate(grouped):
            dense[key]=i;competition[key]=next_ord;row_number[key]=next_ord+j
        next_ord+=len(grouped)
    return competition,dense,row_number


def rank_bag(rows, ranking):
    return collections.Counter((c.strip(),s,ranking[k]) for k,c,s in rows)


def rank_profile(rows):
    require(all(type(k) is str and (c is None or type(c) is str) and type(s) is int and s>499
                for k,c,s in rows) and len({r[0] for r in rows})==len(rows),'q17 row join/type')
    cohort = [r for r in rows if r[1] is not None]
    comp,dense,row_number=ranks(cohort)
    late,_,_=ranks(rows)
    base=rank_bag(cohort,comp)
    scores=collections.Counter(r[2] for r in cohort)
    charters=collections.Counter(r[1] for r in cohort)
    alternatives = {}
    for name, rank in [('dense',dense),('row_number',row_number),('late_filter',late)]:
        nxt=rank_bag(cohort,rank)
        alternatives[name]={'changed_keys':sum(comp[k]!=rank[k] for k in comp),
                            'bag_minus':sum((base-nxt).values()),'bag_plus':sum((nxt-base).values())}
    return {'eligible':len(cohort),'before_filter':len(rows),'late_filter_excluded':len(rows)-len(cohort),
            'distinct_scores':len(scores),'tied_score_groups':sum(n>1 for n in scores.values()),
            'tied_rows':sum(n for n in scores.values() if n>1),'duplicate_charter_groups':sum(n>1 for n in charters.values()),
            'blank_charters':sum(not r[1].strip() for r in cohort),'alternatives':alternatives},base


def sql_pre(text):
    require(type(text) is str and len(text)<=2_000, 'sql text')
    return ' '.join(text.strip().removesuffix(';').lower().split())


def form31(text):
    text=sql_pre(text)
    free=r'(?:([a-z][a-z0-9_]*)\.)?`free meal count \(k-12\)`'
    en=r'(?:([a-z][a-z0-9_]*)\.)?`enrollment \(k-12\)`'
    ep=fr'\s*/\s*{en}(?:\s+as\s+ratio)? from frpm(?:\s+(?:as\s+)?([a-z][a-z0-9_]*))? order by {en} desc limit (?:2 offset 9|9,\s*2)'
    for label,expr in [('direct',free),('multiply_suffix',free+r'\s*\*\s*1\.0'),
                       ('multiply_prefix',r'1\.0\s*\*\s*'+free),('cast',r'cast\(\s*'+free+r'\s+as\s+real\s*\)')]:
        match=re.fullmatch('select '+expr+ep,text)
        if match:
            a,b,t,c=match.groups()
            if all(x is None or x==(t or 'frpm') for x in (a,b,c)):
                return label
    return None


def form17(text):
    text=sql_pre(text)
    field=r'(?:([a-z][a-z0-9_]*)\.)?'
    item=r'(schools|satscores)(?:\s+(?:as\s+)?([a-z][a-z0-9_]*))?'
    pattern=fr'select {field}charternum,\s*{field}avgscrwrite,\s*rank\(\) over\s*\(order by {field}avgscrwrite desc\)(?:\s+as\s+writingscorerank)? from {item}\s+(?:inner )?join {item}\s+on ([a-z][a-z0-9_]*\.[a-z]+)\s*=\s*([a-z][a-z0-9_]*\.[a-z]+)\s+where (.+)'
    m=re.fullmatch(pattern,text)
    if not m:
        return None
    charter,avg,rank,t1,a1,t2,a2,left,right,cond=m.groups()
    if {t1,t2}!={'satscores','schools'} or (a1 or t1)==(a2 or t2):
        return None
    roles={t1:a1 or t1,t2:a2 or t2}; s,t=roles['schools'],roles['satscores']
    if charter not in (s,None) or avg not in (t,None) or rank not in (t,None):
        return None
    if {left,right}!={s+'.cdscode',t+'.cds'}:
        return None
    conditions=cond.split(' and ')
    rx1=r'(?:'+re.escape(t)+r'\.)?avgscrwrite\s*>\s*499'
    rx2=r'(?:'+re.escape(s)+r'\.)?charternum is not null'
    if len(conditions)!=2 or not any(re.fullmatch(rx1,a) and re.fullmatch(rx2,b) for a,b in itertools.permutations(conditions)):
        return None
    return 'rank_after_filter'


def q_bits(obj):
    checks = obj['checks']; result={}
    for n in QUESTIONS:
        found = [r['pass'] for r in checks if r['id']=='q'+str(n)]
        require(len(found)==1 and type(found[0]) is bool, 'check roster')
        result[str(n)]=found[0]
    return result


def ticket_view(blobs, slot):
    answer=[json.loads(row) for row in blobs[slot+'_answer'].splitlines() if row.strip()]
    models={}
    for q,extract in [(31,form31),(17,form17)]:
        matches=[row['sql'] for row in answer if type(row.get('question_id')) is int and row['question_id']==q]
        require(len(matches)==1, 'answer roster: '+slot)
        models[str(q)]=extract(matches[0])
    judge=json.loads(blobs[slot+'_judge']);ticket=json.loads(blobs[slot+'_ticket']);score=ticket.get('score',ticket)
    require((slot.startswith('n_d') and score is ticket and isinstance(ticket.get('judging_incident'),dict))
            or (not slot.startswith('n_d') and score is not ticket), 'receipt form: '+slot)
    require(judge['case']=='bird-ca-schools-15' and score['possible']==judge['n_questions'] and
            score['earned']==judge['correct'] and score['reward']==judge['reward'], 'score bridge: '+slot)
    require(decimal.Decimal(str(score['reported'])).quantize(decimal.Decimal('.01'))==
            decimal.Decimal(str(judge['weighted'])).quantize(decimal.Decimal('.01')), 'numeric projection: '+slot)
    embedded=ticket.get('raw_checker_output')
    printed=q_bits(judge)
    if embedded is not None:
        require(q_bits(embedded)==printed and embedded['correct']==judge['correct'] and
                embedded['reward']==judge['reward'], 'embedded bridge: '+slot)
    digest=ticket.get('log_bindings',{}).get('stdout',{}).get('derived_sha256')
    hash_check=None if digest is None else digest==sha(blobs[slot+'_judge'])
    return {'forms':models, 'printed_pass':printed,'earned':score['earned'],'possible':score['possible'],'reward':score['reward'],
            'receipt_embedded_bits':embedded is not None,'judge_sha_declared_match':hash_check,
            'current_checker_sha_declared_match':score['checker_sha256']==sha(blobs['checker']),
            'historical_loaded_candidate_sha_confirmed':None}


def synth():
    clean = [(f'A{i:02d}',float(310-10*i),float(i)) for i in range(1,14)]
    versions={'distinct':clean}
    versions['inside']=[(k,210.0 if i==11 else e,f) for i,(k,e,f) in enumerate(clean,1)]
    versions['both_boundaries']=[(k,{10:220.0,12:200.0}.get(i,e),f) for i,(k,e,f) in enumerate(clean,1)]
    versions['same_6_decimal']=[(k,220.0,{9:11.0,10:11.000022}[i]) if i in (9,10) else (k,e,f)
                                for i,(k,e,f) in enumerate(clean,1)]
    ex31={name:top_window(rows)[0] for name,rows in versions.items()}
    q17=[('A','a',600),('B','b',600),('C','c',550),('D','d',500),('E',None,650),('F',None,570)]
    ex17=rank_profile(q17)[0]
    require(ex31['inside']['raw_sequences']==2 and ex31['inside']['raw_bags']==1, 'inside control')
    require(ex31['both_boundaries']['member_sets']==ex31['both_boundaries']['normalized_bags']==4, 'two boundary control')
    require(ex31['same_6_decimal']['member_sets']==ex31['same_6_decimal']['raw_bags']==2 and
            ex31['same_6_decimal']['normalized_bags']==1, 'normalization control')
    return {'q31':ex31,'q17':ex17}


def run(repo,pin):
    blobs,n=read_fixed(repo,pin)
    truth=json.loads(blobs['truth'])
    dbkey='inputs/db/california_schools.sqlite'
    for key,path in (('db',dbkey),('schema','inputs/schema.sql'),('questions','inputs/questions.json')):
        require(truth['input_sha256'][path]==sha(blobs[key]), 'truth input commitment: '+key)
    qs={x['question_id']:x for x in json.loads(blobs['questions'])}
    require(qs[31]['answer_columns']==['ratio'] and qs[17]['answer_columns']==['CharterNum','AvgScrWrite','WritingScoreRank'] and
            form31(truth['answers']['31']['sql'])=='cast' and form17(truth['answers']['17']['sql'])=='rank_after_filter', 'question and gold profile')
    en,direct,score,sql_rank=bounded_inputs(blobs['db'])
    p31,allowed,_=top_window(en);p17,ranked=rank_profile(score)
    require(len(direct)==4 and direct[0] in allowed and ranked==collections.Counter((c.strip(),s,r) for c,s,r in sql_rank), 'own SQLite check')
    type_counts = collections.Counter(f'{type(e).__name__}/{type(f).__name__}' for _,e,f in en)
    q31_forms={key:{'raw_sequence_equal':val==direct[0],'normalized_bag_equal':bag(tuple(map(norm_num,val)))==bag(tuple(map(norm_num,direct[0])))}
               for key,val in zip(('cast','direct','multiply_suffix','multiply_prefix'),direct)}
    return {'git_paths':len(blobs),'git_unique_blobs':n,'q31':p31,'q17':p17,'q31_storage_patterns':type_counts,'q31_own_shape_values':q31_forms,
            'declared_reconstruction_agrees':True,'synthetic':synth(),
            'historical':{slot:ticket_view(blobs,slot) for slot in SLOTS}}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('repo',type=Path)
    parser.add_argument('pin',type=Path)
    args=parser.parse_args()
    print(json.dumps(run(args.repo.resolve(),args.pin.resolve()),indent=2,sort_keys=True,allow_nan=False,ensure_ascii=False))


if __name__=='__main__':
    main()
