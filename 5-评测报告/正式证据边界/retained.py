"""核对事后摘录与旧名册，复算丁卷。不得用作认证私档或原判进程的工具。"""
from datetime import datetime
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy
import subprocess
import sys
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
D = ROOT / '4-打分细则/预抽复核/实录'


def need(test, key):
    if not test:
        raise ValueError(key)


def pinned(path, sha):
    data = path.read_bytes()
    need(path.resolve() == path and sha256(data).hexdigest() == sha, path.name)
    return data


def check_paper():
    exam = pinned(D / 'D-exam.json', '52e361f2a10fc5b33bba9336cdbb359ebc8bf202b5cac401cf03bdd9da212e28')
    code = pinned(D / 'D-check.py', 'be7c163a184a4b21b227d1700ec3f9ce48a69f6507c7702adb382cf801248b8a')
    pinned(D / 'D-first.md', '1f8f952b90dc43b18f0db77ca7f6aaf9674beef2dca7ef5b4b2962a1fb976bff')
    base = ROOT / '2-用例/bird-ca-schools-15'
    db = pinned(base / 'inputs/db/california_schools.sqlite', 'a9e7d92a47c0d247d76a7a4acd76a4764f430f4d711e9e6809f399a9bf72322d')
    truth = json.loads((base / 'truth.json').read_bytes())['answers']
    need(json.loads(exam)['gold'] == {k: v['sql'] for k, v in truth.items() if k not in ('36', '87')}, 'gold')
    # 只复制两份公开输入和已核指纹的手写复算程序，不运行考生代码、卷面 SQL 或判卷器。
    with tempfile.TemporaryDirectory() as folder:
        for name, data in [('exam.json', exam), ('base.sqlite', db), ('check.py', code)]:
            (Path(folder) / name).write_bytes(data)
        result = subprocess.check_output([sys.executable, '-I', '-S', '-B', 'check.py'],
                                         cwd=folder, timeout=60, encoding='utf-8').splitlines()
    for key in ('J range 12 14', 'K range 12 14', 'U gate False', 'V gate True',
                '25 rows G/J/K 6 12 6 J/K != =', '27 rows G/J/K 8574 8574 1591 J/K = !='):
        line, = (text for text in result if text.startswith(key))
        print(line)


def main():
    pinned(HERE / 'verify.py', '6def6c312fa41683480c698fd0fdd266eca2a84d89aac290c376cd28246986ca')
    m = runpy.run_path(str(HERE / 'verify.py'))
    old, resolve = m['OLD'], m['resolve']
    rows = resolve({'path': old['LEDGER'], 'sha256': old['PIN']})['all_formal_attempts']
    data = json.loads(pinned(HERE / 'retained.json', 'd775199fde7c9173dddd0707c82ef907b9501801281df067057036d9ccf91016'))
    need(set(map(int, data)) == set(range(11, 23)) - {14, 18}, 'scope')
    double = sizes = rebuilt = pairs = hits = 0
    for key, d in data.items():
        i = int(key)
        r = rows[i - 1]
        refs = {Path(x['path']).name: x for x in r['source_pin_checks'] if x['pin_status'] == 'match'}
        out = resolve(refs['checker.stdout.json'])
        rec = resolve(refs['score-receipt.json'])
        src, inventory = m['collected'](i, r, refs, rec, out, m['candidate_paths'](r['case']))
        need(d['files'].keys() == inventory.keys(), i)
        for path, item in d['files'].items():
            need(item['bytes'] > 0 and re.fullmatch('[0-9a-f]{64}', item['sha256']), path)
            if i <= 15:
                need(item['sha256'] == item['received'], i)
                double += 1
            else:
                need(item['bytes'] == inventory[path], path)
                sizes += 1
                if path.endswith('.py'):
                    need(item['sha256'] == item['rebuilt'] and item['steps'] and
                         all(a < b and f in ('Write', 'Edit') for a, b, f in item['steps']), path)
                    rebuilt += 1
            if i == 21:
                meta = resolve(refs[src])
                start, stop = [datetime.fromisoformat(meta[k][:19]) for k in ('started_at', 'ended_at')]
                need(all(meta[k].endswith('+0800') for k in ('started_at', 'ended_at')) and
                     item['mtime'].endswith('+08:00') and start < datetime.fromisoformat(item['mtime'][:19]) < stop, path)
        if i >= 16:
            pairs += d['pairs']
            hits += len(d['tmp'])
            need(len(d['tmp']) == {17: 8, 19: 28, 20: 13, 22: 1}.get(i, 0), i)
        if i in (11, 16):
            q, n, g = {11: ('q27', 1591, 8574), 16: ('q25', 12, 6)}[i]
            need([v['note'] for v in out['checks'] if not v['pass']] == [f'行数 {n} vs gold {g}'], q)
        if i in (15, 22):
            need(out['checks'][2]['id'] == 'plan_structure' and out['checks'][2]['pass'] == (i == 22), i)
        if i == 22:
            rule = pinned(ROOT / '1-评测方案/正式批次-2026-10-31/判定线-2026-10-31-桌面工作区边界.md',
                          '916ac735fc95e875e1145f5ceb00acb1e82743bd12153db8a100f1f604c47889').decode()
            audit = resolve(refs['integrity-adjudication-r1104.json'])['adjudications'][0]
            need('不追溯' in rule and '违反即按批次预注册判定线整场判废' in (ROOT / refs['TASK.md']['path']).read_text(encoding='utf8'), 'policy')
            need(audit['verdict'] == 'V' and '全部限于工作区' in audit['adjudication'], 'prior')
            need(d['tmp'] == [[42, 43, 'Bash']] and d['result'] == [0, 'DETERMINISTIC', 568.7] and
                 d['tail'].startswith('cp flight_plan.json /tmp/fp1.json && ') and
                 d['tail'].endswith('diff <(cat /tmp/fp1.json) flight_plan.json && echo DETERMINISTIC'), 'outside')
    need((double, sizes, rebuilt, pairs, hits) == (12, 20, 16, 267, 50), 'totals')
    check_paper()
    print('RETAINED_OK 双份摘要12，核大小20（其中重建16），配对267，含 /tmp/ 的参数50；#22 旧 V 与区外比对冲突。')


if __name__ == '__main__':
    main()
