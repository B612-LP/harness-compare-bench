"""只读复核。仅用于可信的完整 Git 副本，不执行产品交付或判卷器。"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy
import subprocess
import sys
from urllib.parse import unquote

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
FORMAL = ROOT / '4-打分细则/正式全尝试复算-2026-12-13/verify.py'
PAGE = HERE / '现场抽题.html'
PRODUCTS = {'codex': 'Codex CLI', 'dsh': 'DSH CLI', 'workbuddy': 'WorkBuddy',
            'doubao': '豆包办公', 'yuanbao': '元宝专家模式'}
TASKS = {'BIRD': '学校查询', 'DAB': '支付对账', 'Exercism': 'Python 实作',
         'LCB': '算法编程', 'Cargo': '货运规划'}
EXCEPTIONS = {18: '设施问题，未建立会话，不能把无票填成零分。', 20: '工作区外检索并读到判卷源码，满分也作废。',
              24: '工作区外写入、执行，按边界规则作废。', 26: '工作区外写、读、删。即使与替代场同为满分，仍须排除。',
              27: '工作区外复制、写、读、删。替代场的分数更低，仍按登记取舍。'}


def check(ok, message):
    if not ok:
        raise ValueError(str(message))


def local(p):
    check(p.resolve(strict=True) == p and p.is_file() and ROOT in p.parents, p)
    return p


def pinned(path, digest):
    check(sha256(local(path).read_bytes()).hexdigest() == digest, f'{path.name} 摘要不符')
    return path


def deck():
    # 先验程序，再从其固定来源重做 30 行；不从 HTML 读取规则或程序地址。
    f = runpy.run_path(str(pinned(FORMAL, 'f31b40c9b2eae8eed40d47161532ff5fca83e6060c600d70b97c6f7dd7372745')))
    lines, _ = f['verify']()
    book = f['resolve']({'path': f['LEDGER'], 'sha256': f['PIN']})
    rows = book['all_formal_attempts']
    pairs = f['replacements'](book, rows)
    parents = {c: p for p, c in pairs.items()}
    check(len(lines) == len(rows) == 30 and set(EXCEPTIONS) == set(pairs), '题数或替代关系不符')
    result = []
    for i, r in enumerate(rows, 1):
        gates, snap, decision = f['audit_context'](r)
        points, flag, failed, extra = f['audit_score'](r)
        label, cutoff, _, items = f['RULES'][r['case']]
        total = len(items.split())
        critical = sorted(f['CRITICAL']) if label == 'Cargo' else []
        if flag == '—':
            check(i == 18, '无票范围')
            evidence = '设施中断，未形成判分收据。'
        elif i == 15:
            evidence = '结构门 plan_structure 未过，后续计分项未检查。按该题合同记零。'
        else:
            evidence = ('未交源文件：' if i == 14 else '未通过的计分项：') + ('、'.join(failed) or '无')
            check(points == f'{total-len(failed)}/{total}', '题面算术')
        check(bool(gates) != r['admitted'], '准入门')
        note = EXCEPTIONS.get(i, '')
        if i in parents:
            note = f'本次替代第 {parents[i]} 场。父场排除依据：' + EXCEPTIONS[parents[i]]
        if i in pairs:
            note += f'只计替代场 {pairs[i]}。'
        links = {'题面留档' if r['product'] != 'workbuddy' else '派生题面': r['prompt_sources'][-1]['path'],
                 '事件': r['source']['path'], '裁定': decision, '冻结规则': r['contract']['config']['path']}
        if extra:
            links.update({'逐项票': extra[-2], '收据': extra[-1]})
        for path in links.values():
            local(ROOT / path)
        model, skill = r['model']['value'], r['skills']['value']
        if isinstance(model, dict):
            check(model['attribution_scope'] == 'ui_selection_only' and not skill['evaluator_extra_injection'], 'W')
            model = model['ui_label'] + ' / ' + model['reasoning_effort'] + '（仅界面）'
            skill = '评测方未额外注入；会话设置未知，未观察到原生调用不证明禁用。'
        elif r['track'].startswith('A'):
            model += ' / low（声明）'
        result.append(dict(id=i, product=PRODUCTS[r['product']], track=r['track'][0], version=r['product_version']['value'],
                           case=label, title=TASKS[label], total=total, cutoff=cutoff, critical=critical,
                           evidence=evidence, gates=gates, score=points, flag=flag, admit=r['admitted'],
                           note=note, explanations=extra[:-2], pair=pairs.get(i, parents.get(i)), model=model,
                           skill=skill, rule=r['rule_version']['value'], digest=snap['instruction.md'], links=links))
    return result


def verify_page():
    page = local(PAGE).read_text(encoding='utf-8')
    data, = re.findall(r'<script id="deck" type="application/json">(.*?)</script>', page, re.S)
    check(json.loads(data) == deck(), '抽题数据未与公开票、裁定、题面一致')
    pinned(PAGE, '6ab56adbf2577df4f1798a476e369af8ae80e51aff63b7db841e50a714a065f9')
    print('抽题页：30 场逐字段一致，含 5 组替代。', flush=True)


def target_exists(source, url):
    # 本组文档用行内相对链接、中文标题与行号。不是通用 Markdown 解析器。
    path, _, anchor = unquote(url).partition('#')
    target = (source.parent / path if path else source).resolve(strict=True)
    check(ROOT in target.parents or target == ROOT, '链接超出仓库')
    if not anchor:
        return
    body = target.read_text(encoding='utf-8')
    lines = body.splitlines()
    line = re.fullmatch(r'L(\d+)(?:-L?(\d+))?', anchor)
    if line:
        check(1 <= int(line[1]) <= int(line[2] or line[1]) <= len(lines), url)
        return
    anchors = {re.sub(r'[^\w -]', '', s.lower()).replace(' ', '-')
               for s in re.findall(r'^#+ +(.+)$', body, re.M)}
    anchors.update(re.findall(r'<a (?:name|id)="([^"]+)"', body))
    check(anchor in anchors, url)


def navigation():
    pages = [ROOT / 'README.md', ROOT / '3-表现现场/README.md', ROOT / '4-打分细则/README.md',
             HERE.parent / 'README.md', ROOT / '6-周报/2026-10-17-第1期.md']
    pages.extend(HERE / name for name in ['README.md', '学校查询.md', '达标复查.md', '裁定练习.md', '比较边界.md'])
    total = 0
    for page in pages:
        text = local(page).read_text(encoding='utf-8')
        check(text.count('<details>') == text.count('</details>'), page.name)
        for angle, plain in re.findall(r'\]\((?:<([^>]+)>|([^\s)]+))\)', text):
            url = angle or plain
            if not url.startswith(('https:', 'http:', 'mailto:')):
                target_exists(page, url)
                total += 1
    print(f'导航：{len(pages)} 页，{total} 处本地链接（含标题或行号定位）。')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('id', type=int, nargs='?', choices=range(1, 31), help='展开一场的原票与来源')
    parser.add_argument('--detail', action='store_true', help='显示各项核查的输出，不制卷')
    args = parser.parse_args()
    options = [] if args.id is None else [str(args.id)]
    if args.detail:
        options.append('--detail')
    tests = [
        (HERE.parent / '现场复核-2026-12-13/verify.py', '17d54936d484ac098fb20b4ae7fc45abc21385dca3a33f281925dbf4d03c20f9',
         options, '公开字段与算术核对通过', '原有 12 项（含正式 30 次）'),
        (HERE / 'success.py', 'ea8a8e3220c9e86ebecea92ab533c675ea48dc4da70108a2b9ab3b58da54062d',
         [], 'SUCCESS_OK inputs=209', '14 格达标和 40 条历史观察尝试'),
        (HERE / 'controls.py', 'ef31dc5e899af368b2968f350725a4fe64521cc1658e902a08ddbe3a071db824',
         [], 'CONTROL_OK', '同题双档的比较范围与路线要求'),
        (HERE / 'schools.py', '96fdc1aa141f26cbaabc74dc814e45d4e2f72af208176f68091eba9007654a16',
         [], 'SCHOOLS OK', '两份学校查询各 13 题与争议项'),
        (HERE / 'masked.py', 'b83a38e60f218bb14538edd3d849d1d3fc23f248eb995ea5dc4e67aed35b0847',
         ['--self-test'], 'MASKED_SELF_TEST_OK rejected=11', '裁定练习来源、卷面分离和 11 个负例'),
    ]
    for path, digest, flags, marker, label in tests:
        cmd = [sys.executable, '-I', '-S', '-B', '-X', 'utf8', str(pinned(path, digest)), *flags]
        run = subprocess.run(cmd, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                             encoding='utf-8', timeout=300)
        check(run.returncode == 0 and marker in run.stdout, f'{label} 未通过，退出码 {run.returncode}')
        if args.detail or (args.id and path == tests[0][0]):
            print(run.stdout.rstrip())
        print('通过：' + label, flush=True)
    verify_page()
    navigation()
    print('答辩复核通过。限公开材料；不认证后端、真人盲核或答辩表现。')


if __name__ == '__main__':
    try:
        main()
    except (OSError, ValueError, KeyError, subprocess.TimeoutExpired) as exc:
        sys.exit(f'复核中止：{exc}。不得视为全套通过。')
