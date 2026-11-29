#!/usr/bin/env python3
"""Check formal scan coverage arithmetic from the public count projection only."""
import hashlib
import json
from pathlib import Path

DIGEST = 'db942825e714c1389c23df3c56862813a26c64f7985c57d4d327eed21101bdc4'
COLUMNS = ('directory', 'task_bound', 'registered_single', 'other_task')
TASKS = ('bird-ca-schools-15', 'dabstep-payments-10', 'exercism-py-6', 'lcb-recent-hard-4', 'tb-cargo-plan')


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def add(a, b):
    return [x+y for x, y in zip(a,b)]


def derive(blob):
    require(hashlib.sha256(blob).hexdigest() == DIGEST, 'wrong public projection')
    q = json.loads(blob)
    require(set(q) == {'schema','public_inputs','rows'} and q['schema'] == 'formal-rescan-coverage-v1', 'wrong schema')
    require(q['public_inputs'] == [27,25] and len(q['rows']) == len(TASKS), 'wrong source footprint')
    totals = {k:[0,0,0] for k in COLUMNS}
    differing = []
    for i,(t,r) in enumerate(zip(TASKS,q['rows']),1):
        require(set(r)=={'slot','task','dir_files','pointer_points_to_goal','exact_neighbor_replica','counts'}, 'wrong row shape')
        require(r['slot']==f'Q{i}' and r['task']==t, 'wrong case alignment')
        own,other = r['pointer_points_to_goal'],r['exact_neighbor_replica']
        require(type(own) is type(other) is bool and own != other, 'unclassified historical pointer')
        require(type(r['dir_files']) is int and r['dir_files']==1+other, 'wrong file count')
        rows = r['counts']
        require(len(rows)==4 and all(len(a)==3 and all(type(n) is int for n in a) and a[0]>=a[1]>=0 and a[0]>=a[2]>=0 for a in rows), 'wrong count shape')
        d,task,pointer,neighbor=rows
        require(d[2]==task[2]==pointer[2]==neighbor[2]==0, 'historical no-match subset required')
        # No capped counts or decoding failures occur in this fixed projection.
        require(d==add(task,neighbor) and pointer==(task if own else neighbor), 'broken coverage partition')
        if other:
            differing.append(r['slot'])
        else:
            require(neighbor==[0,0,0], 'other-task evidence in a single-file directory')
        for k,a in zip(COLUMNS,rows):
            totals[k] = add(totals[k],a)
    return {'totals_lines_usage_OR_text_hits':totals,'directory_contains_target':len(TASKS),
            'directory_file_occurrences':sum(r['dir_files'] for r in q['rows']),
            'registered_single_points_to_other_task':differing,
            'same_three_coverage_sets':len(TASKS)-len(differing),
            'limitation':'count projection; not source identity or file-read evidence'}


if __name__=='__main__':
    print(json.dumps(derive(Path(__file__).with_name('projection.json').read_bytes()),sort_keys=True,indent=2))
