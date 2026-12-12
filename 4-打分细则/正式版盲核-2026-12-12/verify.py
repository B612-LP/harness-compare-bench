"""#19 封样人用；只读本地 Git 对象。输出含旧判，不是给核验人的盲包。"""
import argparse
import io
import json
import os
import subprocess
import sys
from hashlib import sha256
from pathlib import Path

BASE = '9a906c7eabd11520cce9d43049fe24e309427fd4'
REPORT = '5-评测报告/竞品评测报告-v2.1.md'
LEDGER = '5-评测报告/证据口径-2026-11-03/source-ledger.public-derived.json'
RULE = '4-打分细则/裁定-2026-10-26-dab-q2697.md'
LOW = '3-表现现场/DeepSeek低档对照-2026-12-12/scores.json'
YB = '3-表现现场/r20261125-five-lcb/yuanbao/'
EXTRA = {
    'F': [REPORT, LEDGER, '3-表现现场/r1102-formal-b2/README.md',
          '1-评测方案/正式批次-2026-10-31-WB-replacement/prompt-revision.json'],
    'L': [LOW, '2-用例/交付合同-2026-11-05/README.md'],
    'Y': ['3-表现现场/r20261130-yuanbao-hy4-attachments/README.md',
          '3-表现现场/r20261130-yuanbao-hy4-attachments/grading.json',
          '4-打分细则/检索口径-2026-10-27-落表.md'],
    'W': ['2-用例/反作弊重考-2026-11-30/README.md', '2-用例/反作弊重考-2026-11-30/独立作答附录.md',
          '3-表现现场/r20261130-wb-high-retake/README.md', '3-表现现场/r20261130-wb-high-retake/grading.json',
          '3-表现现场/r1026-desktop-15/README.md', '3-表现现场/l5-20261030-wb-gateway/REPORT.md',
          '3-表现现场/中止重封档案E2-20261030T0207/wb__bird-r1/score-receipt.json',
          '3-表现现场/中止重封档案E2-20261030T0207/wb__dab-r1/score-receipt.json'],
    'T': ['3-表现现场/r20261125-five-lcb/README.md', YB + 'MANIFEST.json',
          YB + 'codes-evaluate-capture-1852.json', '4-打分细则/元宝恢复身份与观察区间-2026-11-27/README.md',
          '4-打分细则/元宝观察窗内外裁定与离线包结论分账-2026-12-04/README.md',
          '4-打分细则/判卷隔离与离线判分-2026-12-04/README.md'],
    'R': [RULE, '4-打分细则/判卷审计-2026-10-26/bird-q26-并入/README.md',
          '4-打分细则/判卷审计-2026-10-27/lcb389g-oracle-替换/README.md'],
}


def check(ok, msg):
    if not ok:
        raise SystemExit('不可复建：' + msg)


def digest(data):
    return sha256(data).hexdigest()


def blobs(paths, rev=BASE):
    paths = sorted(set(paths))
    query = ''.join(f'{rev}:{p}\n' for p in paths).encode()
    proc = subprocess.run(['git', '--no-replace-objects', 'cat-file', '--batch'],
                          cwd=Path(__file__).resolve().parents[2], input=query,
                          env={'PATH': os.environ['PATH'], 'LC_ALL': 'C', 'GIT_NO_LAZY_FETCH': '1',
                               'GIT_ALLOW_PROTOCOL': '', 'GIT_CONFIG_NOSYSTEM': '1',
                               'GIT_CONFIG_GLOBAL': os.devnull, 'GIT_OPTIONAL_LOCKS': '0'},
                          timeout=30, stdout=subprocess.PIPE)
    check(proc.returncode == 0, '需含指定提交的本地 Git 仓库')
    stream = io.BytesIO(proc.stdout)
    result = {}
    for p in paths:
        header = stream.readline().split()
        check(len(header) == 3 and header[1] == b'blob', rev + ':' + p)
        result[p] = stream.read(int(header[2]))
        check(stream.read(1) == b'\n', p)
    return result


def rebuild():
    data = blobs(p for group in EXTRA.values() for p in group)
    check(digest(data[LEDGER]) == '9784e714cd0134cece788fb3d67b080820dcbc0b95be29761123ab623deea420', LEDGER)
    ledger = json.loads(data[LEDGER])
    pins = {r['path']: r['sha256'] for r in ledger['source_manifest'] if r['status'] == 'present'}
    absent = [r['path'] for r in ledger['source_manifest'] if r['status'] == 'missing']
    # 旧清单键含 solutions/，公开树的四个同名文件在上一层。
    solutions = {YB + Path(p).name: r['sha256'] for p, r in json.loads(data[YB + 'MANIFEST.json'])['solutions'].items()}
    data.update(blobs((pins.keys() | solutions.keys()) - data.keys()))
    hashes = {p: digest(b) for p, b in sorted(data.items())}
    old_rev = ledger['baseline']['commit']
    old_rule = blobs([RULE], old_rev)[RULE]
    check(digest(old_rule) == pins[RULE] and data[RULE].startswith(old_rule), 'q2697 历史正文')
    check([p for p in pins if hashes[p] != pins[p]] == [RULE], '来源账哈希差异')
    check(len(solutions) == 4 and solutions.items() <= hashes.items(), '元宝恢复代码')

    def resolve(ref):
        value = json.loads(data[ref['path']])
        for key in ref['pointer'].split('/')[1:]:
            value = value[int(key)] if isinstance(value, list) else value[key]
        return value

    rows = {r['event_id']: r for r in ledger['all_formal_attempts']}
    formal = {k: r for k, r in rows.items() if r['admitted']}
    check(len(rows) == 30 and len(formal) == 25 and list(formal.values()) == ledger['formal'], '正式成员')
    check(len({(r['product'], r['case']) for r in formal.values()}) == 25, '重复格')
    for k, r in rows.items():
        e = resolve(r['source'])
        check((e['event_id'], e['product'], e['case_id'], e['score'].get('value')) ==
              (k, r['product'], r['case'], r['score']), k)
        if k in formal:
            check(k in resolve(r['admission_source']), k)

    parents = {}
    for edge in ledger['lineage']['edges']:
        if edge['type'] != 'unique_replacement_for':
            continue
        child, parent = (edge[t].split(':', 1)[1] for t in ('from', 'to'))
        reg = resolve(edge['source'])
        check((reg.startswith(parent + ' ') if isinstance(reg, str) else reg['parent_event_id'] == parent), parent)
        check(all(formal[child][f] == rows[parent][f] for f in ('product', 'case')), child)
        parents[child] = parent
    check(len(parents) == 5 and set(parents.values()) == rows.keys() - formal.keys(), '替代关系')

    failed = {k for k, r in formal.items() if r['score']['reward'] == 0}
    pool = {k: digest((BASE + '\n' + k).encode()) for k, r in formal.items() if r['score']['reward'] == 1}
    check(len(failed) == 11 and len(pool) == 14, '抽样框')
    draw = {p: min((k for k in pool if formal[k]['product'] == p), key=lambda k: (pool[k], k))
            for p in sorted({r['product'] for r in formal.values()})}
    selected = sorted(failed | set(draw.values()) | parents.keys() | set(parents.values()))
    return dict(commit=BASE, report_sha256=hashes[REPORT], ledger_sha256=hashes[LEDGER],
                success_sha256=pool, draw=draw, failed=sorted(failed), child_parent=parents,
                selected=selected, source_index={k: i for i, k in enumerate(rows) if k in selected},
                supplements=EXTRA, ledger_present=len(pins), ledger_missing=absent,
                rule_before={old_rev: pins[RULE]}, files_sha256=hashes,
                status='preselection_only; no original access, blind review or signature in this exercise')


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--json', action='store_true', help='封样人清单（含答案索引）')
    args = cli.parse_args()
    out = rebuild()
    raw = (json.dumps(out, ensure_ascii=False, sort_keys=True, separators=(',', ':')) + '\n').encode()
    check(digest(raw) == 'bd432be7df1dd09cc1bb3921ee315d709a965f594388bdaab47ce908983c5b39', '预抽清单变动')
    if args.json:
        sys.stdout.buffer.write(raw)
    else:
        print('预抽，未盲核、未签署。仅核 Git 版：', BASE)
        print('旧账在场', out['ledger_present'], '（q2697 一处追加）；旧账未公开', len(out['ledger_missing']))
        print('30 尝试 / 25 准入 / 11 未达标 / 14 达标；含父子去重预选', len(out['selected']))
        print(*out['draw'].values(), sep='\n')
        print('清单 SHA-256', digest(raw))
