"""从固定证据重建 v3 的两张表，默认逐字核对；--print 只写标准输出。"""
import argparse
import json
import re
import runpy
from pathlib import Path
from hashlib import sha256

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
REPORT = HERE.parent / '竞品评测报告-v3.md'
LOW = '3-表现现场/DeepSeek低档对照-2026-12-12/scores.json'
TASKS = ('BIRD', 'DAB', 'Exercism', 'LCB', 'Cargo')
HEADER = ['学校', '支付', '练习', '算法', '货运']


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def pinned(path, digest):
    require(path.resolve(strict=True) == path and sha256(path.read_bytes()).hexdigest() == digest, path)
    return path


def table(headers, rows):
    lines = [headers, ['---'] * len(headers), *rows]
    require(all(len(row) == len(headers) for row in lines), '列数')
    return '\n'.join('| ' + ' | '.join(row) + ' |' for row in lines)


def formal(cards, prefix=''):
    current = runpy.run_path(str(pinned(HERE.parent / '正式证据边界/current.py', 'd31f6a564102dd3d1ba8164925784b7d8d86c5d2042979ec7b85e767913f39c1')))
    data = current['verified'](cards)
    require(len(cards) == 30 and {c['id'] for c in cards} == set(range(1, 31)), '场号')
    require({c['id'] for c in cards if not c['admit']} == {18, 20, 24, 26, 27}, '历史准入')
    keep = [cards[r['id']-1] for r in data['attempts'] if r['current_valid']]
    require(len(keep) == 24 and sum(int(c['flag']) for c in keep) == 14, '复查分母')
    rows = []
    for track, product in dict.fromkeys((c['track'], c['product']) for c in cards):
        group = [c for c in keep if (c['track'], c['product']) == (track, product)]
        by_task = {c['case']: c for c in group}
        expected = set(TASKS) - ({'Cargo'} if product == '豆包办公' else set())
        require(len(group) == len(expected) and set(by_task) == expected, product)
        row = [track + ' · ' + product]
        for task in TASKS:
            if task not in by_task:
                row.append(f'[两场排除](<{prefix}正式证据边界/复查判定.md>)')
                continue
            c = by_task[task]
            mark = ' ×' if not int(c['flag']) else ' †' if c['id'] == 21 else ''
            root = '' if prefix else '../'
            row.append(f"[{c['score']}{mark}](<{root}{c['links']['逐项票']}>)")
        rows.append(row + [f"{sum(int(c['flag']) for c in group)}/{len(group)}"])
    return table(['轨道 · 产品', *HEADER, '达标 / 保留'], rows)


def low(check):
    raw = pinned(ROOT / LOW, 'f731a67a26a9642f1dfdb572ac690fa31f94b58364b2dadb7b4787a8d03dbfbc').read_text(encoding='utf-8')
    scores = json.loads(raw)
    require(scores['effort'] == 'low' and tuple(check['TASK'].values()) == TASKS, '档位或题序')
    rows = []
    for product, label in [('codex', 'Codex CLI'), ('dsh', 'DSH CLI'), ('workbuddy', 'WorkBuddy'), ('doubao', '豆包工作')]:
        row, passes, n = [label], 0, 0
        for i, key in enumerate(check['TASK']):
            case = scores['cases'][key]
            record = case['records'][product]
            verdict = check['verdict'](case, record)
            require((verdict is None) == (product == 'dsh' and i == 0), '无票位置')
            if verdict is None:
                text = '传输失败'
            else:
                n += 1
                passes += verdict
                text = f"{record['earned']}/{len(case['items'])}" + ('' if verdict else ' ×')
            start = raw.index(f'        "{product}": {{', raw.index(f'    "{key}": {{'))
            line = raw.count('\n', 0, start) + 1
            row.append(f'[{text}](<../{LOW}#L{line}>)')
        rows.append(row + [f'{passes}/{n}'])
    return table(['产品', *HEADER, '达标 / 有票'], rows)


def blocks(body):
    for name in ('formal', 'low'):
        start, end = f'<!-- {name} -->', f'<!-- /{name} -->'
        require(body.count(start) == body.count(end) == 1, name)
        yield body.split(start, 1)[1].split(end, 1)[0]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--print', action='store_true', help='输出两表，不改文件')
    args = parser.parse_args()
    base = runpy.run_path(str(pinned(HERE / 'verify.py', 'dc934755adca4151e529b49301b19e1ca61d8b4dc2486310c434603f1a018a74')))
    check = runpy.run_path(str(pinned(HERE.parent / 'W9低档配对/verify.py', '8e39b8c0a627f205187ce3ed64875c76ea613a724d811cbf9b0981084b1ddbc4')))
    cards = base['deck']()
    tables = [formal(cards), low(check)]
    if args.print:
        print('\n\n'.join(tables))
        return
    body = base['local'](REPORT).read_text(encoding='utf-8')
    require(list(blocks(body)) == ['\n\n' + t + '\n\n' for t in tables], 'v3 表格与票据不一致')
    home = base['local'](ROOT / 'README.md').read_text(encoding='utf-8')
    require(home.count('<!-- formal -->') == home.count('<!-- /formal -->') == 1 and
            home.split('<!-- formal -->')[1].split('<!-- /formal -->')[0] == '\n\n' + formal(cards, '5-评测报告/') + '\n\n', '首页当前表')
    for url in re.findall(r'\]\(<([^>]+)>\)', body):
        base['target_exists'](REPORT, url)
    print('TABLES_OK 历史 25 → 保留 24；另批 19/20 有票。只核表与链接，不认证正文或原件。')


if __name__ == '__main__':
    main()
