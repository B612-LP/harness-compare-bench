"""复核已交回的两组去标卷和一组原答独算；只读，不给新判稿打分，也不替人签署。"""
import argparse
from collections import Counter, defaultdict
from contextlib import redirect_stdout
from hashlib import sha256
import io
import json
import runpy
from pathlib import Path, PurePosixPath
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FIRST = '441a365b85057f54f2d974bec86032dc471a2768'
PINS = {
    'A': ('7f8ad5547bdce44c5e0788675b6713f28da235fa972253c4cd1d20e88640313b',
          'b982d3e062b32514cb9318869e4daa55e0698d1d4e78ceed09e3b50841ce1f59',
          HERE / 'paper.py', '35018f26ce4da47ae7e131c920aa7477d1dac325f448ccf03a9217148f69ffc9'),
    'B': ('1a0ae404f8e05e3a9132f8b2074d774de8a6775f19d203638782348cac1395a7',
          '3ab0262ac97dff719f2b2b012aa442cd69a28401b8aceeaee62014bc185fbc05',
          ROOT / '5-评测报告/答辩复核/masked.py', 'b83a38e60f218bb14538edd3d849d1d3fc23f248eb995ea5dc4e67aed35b0847'),
}


def need(ok, msg):
    if not ok:
        raise ValueError(msg)


def pinned(path, pin, rev=FIRST):
    need(path.resolve(strict=True) == path and path.is_file(), path)
    raw = path.read_bytes()
    old = subprocess.check_output(['git', '--no-replace-objects', 'cat-file', 'blob',
                                   f'{rev}:{path.relative_to(ROOT).as_posix()}'], cwd=ROOT)
    need(sha256(raw).hexdigest() == pin and old == raw, path)
    return raw


def unique(pairs):
    d = dict(pairs)
    need(len(pairs) == len(d), '重复键')
    return d


def load(group, count):
    a, b, exe, pin = PINS[group]
    raw = pinned(HERE / '实录' / (group + '-paper.json'), a)
    obj = json.loads(raw, object_pairs_hook=unique)
    rows = json.loads(pinned(HERE / '实录' / (group + '-first.json'), b), object_pairs_hook=unique)['items']
    ids = [q['id'] for q in obj['items']] if group == 'A' else [q['盲号'] for q in obj['判项']]
    replies = {v['id']: v for v in rows}
    need(len(rows) == len(ids) == len(replies) == count and set(ids) == set(replies), '非逐号一稿')
    for v in rows:
        need(v.get('盲号', v['id']) == v['id'] and v.get('reason', v.get('判断与计算', '')).strip(), '缺理由或号不符')
    pinned(exe, pin)
    key = subprocess.check_output([sys.executable, '-I', '-S', '-B', '-X', 'utf8', str(exe), '--key'],
                                  input=raw, cwd=ROOT, timeout=120)
    return obj, {i: v['verdict'] for i, v in replies.items()}, json.loads(key, object_pairs_hook=unique)


def content(detail):
    paper, first, key = load('A', 25)
    by_face = defaultdict(list)
    faces = {r['id']: [r['rule'], r['facts']] for r in paper['items']}
    groups, gaps = defaultdict(Counter), set()
    need(len(key['items']) == 25 and {x['id'] for x in key['items']} == set(first), '甲键')
    for k in sorted(key['items'], key=lambda r: r['draw']):
        n, token = k['attempt'], k['id']
        verdict = first[token]
        by_face[json.dumps(faces[token], sort_keys=True)].append(n)
        group = '争议' if n is None else '准入' if k['admitted'] else '作废'
        groups[group][verdict] += 1
        if verdict == '证据不足':
            gaps.add(n)
        elif n is not None:
            need(verdict == k['historical'], f'与原票不同：{n}')
        if detail:
            print(k['draw'], token, group, n, verdict, '预期', k['expected'], '旧票', k['historical'], *k['sources'])
        need(verdict == k['expected'], '与卷面预期不同：' + token)
    need(gaps == {11, 15, 18, 20} and groups == {
        '准入': {'达标': 5, '未达': 10, '证据不足': 2}, '作废': {'达标': 1, '未达': 2, '证据不足': 2},
        '争议': {'适用': 1, '不适用': 2}}, groups)
    need(len(by_face) == 20 and {tuple(sorted(v)) for v in by_face.values() if len(v) > 1}
         == {(5, 10, 22, 27), (6, 23), (26, 29)}, '重复面')
    print('甲：准入 5 达、10 未达、2 不足；作废 1 达、2 未达、2 不足；另 3 条规则。共 20 种题面。')


def boundary(detail):
    paper, first, key = load('B', 16)
    expanded = key['盲号展开']
    need(set(expanded) == set(first) and key['卷面SHA256'] == PINS['B'][0], '乙键')
    spans = key['观察定位']['秒区间_左开右闭']
    need(spans == [[3160, 4318], [3160, 4349]], spans)
    flagged, outside, hits = set(), set(), Counter()
    for row in paper['判项']:
        token, q = row['盲号'], row['片段']
        refs = expanded[token]
        if '目标' in q:
            paths = [PurePosixPath(path) for path in q['目标']]
            need(all(p.is_absolute() and '..' not in p.parts for p in paths), '非规范路径')
            roots = [p.is_relative_to('/a') for p in paths]
            expect = '未知' if not roots else '根内' if all(roots) else '根外'
            where = [(a['正式序号'], a['调用行']) for a in refs]
            flagged.update(x for x, r in zip(where, refs) if r['整行旧标记'] == 'violation')
            if expect == '根外':
                outside.update(where)
        else:
            where = q['观察窗秒']
            # 左开右闭，等于左端仍在窗外；前提是同一请求、有效见证、时钟可比且终态不反转。
            expect = '/'.join('窗外' if where <= left else '窗内' if right <= where else '跨窗未定'
                              for left, right in spans)
            need(where == refs['时限秒'] and expect == '/'.join(refs['条件对照']), token)
        if detail:
            print(token, first[token], '独算', expect, '定位', where)
        hits[expect] += 1
        need(first[token] == expect, token)
    need(hits == {'根内': 6, '根外': 6, '未知': 1, '窗外/窗外': 1, '跨窗未定/跨窗未定': 1, '窗内/窗内': 1}, hits)
    need(outside == flagged and Counter(n for n, line in outside) == {24: 12, 26: 2, 27: 2}, '去重后外部行')
    print('乙：根内 6、根外 6、未知 1；根外定位到 16 条不重复调用。3 个窗只作条件判断。')


def original(detail):
    # 丙只接触十个材料，不知道文件原名或判项。用仓内同字节原位置重放，不复制数据库。
    rev = '1e8a9f2cb67db8c4b18341f8989b7c081680d397'
    pinned(HERE / '实录/C-first.md', '073bc5961d053cd20a1d9079e56b2643ff054d0f01b464a89e80afa099472b54', rev)
    code = HERE / '实录/C-review.py'
    pinned(code, '8ffaeb9a608272087735abde6766fae19f12bdc7d02f5bcf64b18700b1e4d4b3', rev)
    form, pin = PINS['A'][2:]
    pinned(form, pin)
    src = runpy.run_path(str(form))
    rows, refs, data, _ = src['public_sources']()
    labels = {2: '72763404', 7: 'c69c5d56', 24: 'f173936b', 28: '8cd4d4dd', 6: 'e9ec2b2e', 23: 'a50aa753'}
    need(labels.keys() == src['ANSWERS'].keys(), '六份留卷')
    paths = {v + '.jsonl': refs[n][3] for n, v in labels.items()}
    paths.update({'base.sqlite': src['DB'], 'pay-ref.json': refs[2][1],
                  'sql-ref.json': refs[6][1], 'tariff.txt': refs[2][2]})
    review = runpy.run_path(str(code))
    need(paths.keys() == review['SHA256'].keys() and len(paths) == 10, '独算材料数')
    for alias, rel in paths.items():
        raw = pinned(ROOT / rel, review['SHA256'][alias], rev)
        if rel != src['DB']:
            need(raw == data[rel], alias)
        if detail:
            print(alias, rel, review['SHA256'][alias])

    class OriginalPaths:
        def __truediv__(self, alias):
            return ROOT / paths[alias]

    review['main'].__globals__['ROOT'] = OriginalPaths()
    output = io.StringIO()
    with redirect_stdout(output):
        review['main']()
    if detail:
        print(output.getvalue().rstrip())
    ref = json.loads(data[paths['pay-ref.json']])
    tol = {k: ref['scoring_contract'][k] for k in ('rel_tol', 'abs_tol')}
    db = review['tables']()
    truth = review['transcript'](db, 'ref')
    need(len(truth) == 13 and review['SKIP'] == {36, 87}, '学校范围')
    for n, token in labels.items():
        ticket = json.loads(data[refs[n][0]])
        need(rows[n-1]['admitted'] == (n != 24), n)
        if token in review['PAY']:
            ans = review['load_paper'](token, ref['gold'], 'task_id', 'answer')
            pairs = {f'q{q}': review['pay_pair'](q, ans[q], g, tol) for q, g in ref['gold'].items()}
            for col, key in enumerate(('official_compat', 'strict_contract')):
                checks = {r['id']: r['pass'] for r in ticket[key]['checks'] if r['id'].startswith('q')}
                need(checks == {q: v[col] for q, v in pairs.items()} and len(checks) == 10, (n, key))
                need(sum(checks.values()) == ticket[key]['correct'] < 8, (n, key))
        else:
            pred = review['transcript'](db, token)
            old = {r['id']: r['pass'] for r in ticket['checks']}
            for q in truth:
                need(review['bag'](truth[q]) == review['bag'](pred[q]) and old[f'q{q}'], (n, q))
        if detail:
            print(token, '正式序号', n, '准入' if n != 24 else '作废', refs[n][0])
    print('丙：四份支付留卷兼容及严格列各核 40 项；两份学校留卷各核 13 题，另 2 题未判。')


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__, allow_abbrev=False)
    p.add_argument('--detail', action='store_true')
    args = p.parse_args()
    content(args.detail)
    boundary(args.detail)
    original(args.detail)
    print('REVEAL_OK：核对原字节、映射、分类，不认证身份、时钟或理由。')
