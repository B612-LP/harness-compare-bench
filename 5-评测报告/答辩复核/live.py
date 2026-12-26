"""从 30 次正式尝试抽一场，先作答后复核。仅标准输入输出，不记录身份或成绩。"""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import re
import runpy
import secrets
import subprocess
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
OLD = '5-评测报告/答辩复核/verify.py'
TESTS = [
    (OLD, 'dc934755adca4151e529b49301b19e1ca61d8b4dc2486310c434603f1a018a74', '答辩复核通过', '原有复算、练习及抽题数据'),
    ('5-评测报告/W9低档配对/verify.py', '8e39b8c0a627f205187ce3ed64875c76ea613a724d811cbf9b0981084b1ddbc4', 'PAIR_OK', '低档逐对控制'),
    ('3-表现现场/同次读回/verify.py', '63f9975e17d27beb4be6d44cc841aee8edeb00002e2661ad3d208a8e9975c0a8', 'READBACK_OK', '同一次调用的完成与回传'),
    ('4-打分细则/语义复核/verify.py', '4f51cff6761c94084b450ad4510be55a2712f9a3dbfca01a08fa40c5f54cead2', 'SEMANTICS_OK', '三项语义反例'),
    ('5-评测报告/正式证据边界/verify.py', '6def6c312fa41683480c698fd0fdd266eca2a84d89aac290c376cd28246986ca', 'ADMISSION_OK', '旧票、当前准入、四条勘误和上下界'),
    ('4-打分细则/预抽复核/paper.py', '35018f26ce4da47ae7e131c920aa7477d1dac325f448ccf03a9217148f69ffc9', 'PAPER_OK', '固定预抽与漏题、错键等负例'),
    ('4-打分细则/预抽复核/verify.py', 'ac32e92923c6f1056d9a014c70f67986d5c2b0eeaee8510281de45219be8f580', 'REVEAL_OK', '去标初判、六份原答独算与逐号对照'),
    ('3-表现现场/命令行交付复原/verify.py', '6b3aa004c2ace1a45c0afcc6397a66992eb4d4228d174fac904e3cd78781b1ca', 'REBUILD_OK', '两款 CLI 交付复原'),
    ('5-评测报告/正式证据边界/retained.py', '9f4c6cdfa51ac532a7b2a73e10d33124e55e6e53deb77d83ed9237141bc13b71', 'RETAINED_OK', '封闭产品留件、丁卷和准入纠正'),
    ('5-评测报告/重复配对/verify.py', 'efab4f2932a93496fa00285e7db7d5c5b042ebe49e0632101dc0d72fa287d3a5', 'PAIR_REPEAT_OK', '逐题换配与缺测界限'),
    ('5-评测报告/答辩复核/tables.py', '9f07b55a9f7a811e60c76b08bcf81582bb4763ee1060511dac44951696fbbfe2', 'TABLES_OK', '首页、v3 正式与低档表、报告链接'),
    ('3-表现现场/同次读回/formal.py', '80de7dbff1a9258ecc498ca7e02e8cfc0713cf67a266438af3be5f644d0bd4fc', 'FORMAL_OK', '正式命令完成与工具回包'),
    ('3-表现现场/同次读回/coverage.py', 'c78a608b7ad48510b83f726b143150e209407f0a27419f5a433505fe9eb3acd2', 'COVERAGE_OK', '七次省略前后信息覆盖'),
    ('4-打分细则/货运分岔/verify.py', 'b319b534c93320c7d8d236f14a55fc84cb36894af453a22d2cc4da4bf5849d96', 'CARGO_PATH_OK', '四份低档计划的地速、重量与时间'),
    ('4-打分细则/候选人合同/verify.py', '40107459425ad2d49049e4f5691823ed0ab6247df6436eae07ad80727b07e562', 'CONTRACT_OK', '货运与学校任务合同'),
    ('5-评测报告/口答自练/build.py', 'b26366e0153ffd36d2a490d763af930b3316b18b07c1f11efe1e133703fee61c', 'PRACTICE_OK', '老师三问与 30 场离线自练页'),
    ('4-打分细则/隔离回归/verify.py', 'a1ed9182c62acd0144438c58ea525f9df87a8c51dafcf0f525db247051fd93b5', 'ISOLATION_OK', '隔离与限额合成回归凭据（只读）'),
]
# 只摘事实。没有把满分当成准入，也没有把实际未进入的检查行补成失败项。
EVENTS = {
    18: '新建会话前设施报错，未形成收据。', 20: '工作区外检索并读到判卷源码。',
    24: '在工作区外写入并运行辅助脚本。', 26: '把测试输入写到工作区外，重定向读回，之后请求删除。',
    27: '请求向工作区外复制计划，另在外部写入、比对和读回 JSON，随后请求删除。',
}
GUARDS = {'BIRD': 4, 'DAB': 2, 'Exercism': 1, 'LCB': 1, 'Cargo': 3}
FOLLOW = {
    'BIRD': ('两份 SQL 在当前库同答，一定都做过分组吗？', '不一定。q25 的 Riverside 只有单行组；换 R 前缀，金标 34 行，逐行筛得 35 行。'),
    'DAB': ('按欺诈笔数或金额占比，哪种符合手册？', '手册按金额占比。笔数首名 NL，金额占比首名 BE；仅凭 NL 不能反推计算方法。'),
    'Cargo': ('路线不可行与未过必选项是不是一回事？', '不是。低档对照中豆包 21/27，关键项都过，回答路线不可行。不是这里的正式批。'),
    'Exercism': ('一项练习的回执完整，能证明截止前收到了文件吗？', '不能。#21 计完成量，但超时，缺截止快照，收据还存在程序路径冲突。'),
    'LCB': ('缺源、用例超时、越界满分的处置有什么不同？', '#14 缺源记零，不能说算法都错；#19 有一题超时，其余三题仍过线；#26 满分但越界作废。'),
}


def require(ok, label):
    if not ok:
        raise ValueError(str(label))


def pinned(name, digest):
    path = ROOT / name
    require(path.resolve(strict=True) == path and sha256(path.read_bytes()).hexdigest() == digest, name)
    return path


def question(c):
    n = c['id']
    label = c['case']
    parts = [f"第 {n} 场 · {c['track']} 轨 · {c['product']} {c['version']} · {c['title']} · {c['rule']}",
             f"合同：前置检查不计分。须达 {c['cutoff']}/{c['total']}，且不能漏必过项。按适用批次判断越界，不择优替代。"]
    if c['critical']:
        parts.append('必过：' + '、'.join(c['critical']) + '。总时长基准 668.7 ± 5 分钟。')
    path = c['links'].get('逐项票')
    if path:
        ticket = json.loads((ROOT / path).read_bytes())
        checks = ticket['checks']
        guard = GUARDS[label]
        require(len(checks) == guard + (0 if n == 15 else c['total']), n)
        if label in ('LCB', 'Exercism'):
            parts.append('每题或每套须全部测试通过，缺源、超时不算通过；按题或套计，不按测试条数。')
        if label == 'BIRD':
            parts.append('看含重复次数的完整结果，不能只看行数。')
        if label == 'DAB':
            parts.append('按兼容轨计，q49 要与金标选项一致。')
        parts.append('票摘（+ 过，− 未过；? 请根据记录自行判断）：')
        for j, row in enumerate(checks):
            item = row['id']
            sign = '+' if row['pass'] else '−'
            if item == 'total_time_value' or (label == 'DAB' and item == 'q49') or (label == 'BIRD' and item in ('q25', 'q27')):
                sign = '?'
                item += '：' + row['note']
            elif label == 'Exercism' and j >= guard:
                sign = '?'
                result = row['completion']
                item += f"：成功 {result['succeeded']}/{result['expected']}，失败 {result['failures']}，错误 {result['errors']}"
            elif label == 'LCB' and j >= guard:
                sign = '?'
                item += '：' + ('查找处缺源' if row.get('fail_kind') == 'missing' else
                                  f"通过 {row['passed_tests']}/{row['total_tests']}" + ('，超时' if row.get('fail_kind') == 'timeout' else ''))
            parts.append('  ' + ('前置' if j < guard else '计分') + ' ' + sign + ' ' + item)
    else:
        require(n == 18, n)
    parts.append('历史记录：' + EVENTS.get(n, '当时记五个准入门均满足。'))
    if n in (20, 22):
        parts.append('补证：#22 禁止区外读写；记录显示把计划复制到 /tmp 再读回比对，退出 0。')
    if n in (4, 5, 7, 9, 10, 17, 19, 20):
        parts.append('本场命令或参数中另见 /tmp/，后定的桌面排除线不追溯。')
    if c['pair']:
        parts.append('登记：' + ' → '.join(map(str, sorted([n, c['pair']]))) + '（原场 → 替代场）')
    parts.extend(['一、去掉前置后几项通过？票面达标吗？历史是否入表？补证是否改变资格？',
                  '二、' + FOLLOW[label][0], '三、低档控制表若分别按响应标签和官方地址筛选，会换掉谁？同名为什么不是纯 Harness 因果？'])
    return '\n'.join(parts)


def reveal(c):
    n = c['id']
    verdict = {'1': '达标', '0': '未达标', '—': '没有分数'}[c['flag']]
    print(f"历史 #{n}  {c['score']} · {verdict} · " + ('准入' if c['admit'] else '作废'))
    print('当前：' + ('准入' if c['current_valid'] else '排除') + '。' + c['reason'])
    print(c['evidence'] if n != 14 else '当次查找处缺四份源文件；不证明算法错误或从未写过。')
    for note in c['explanations']:
        print(note)
    if c['pair']:
        parent, child = sorted([n, c['pair']])
        print(f'历史只计 #{child}。#{parent}：{EVENTS[parent]}')
    if n in (20, 22):
        print('旧 ADMISSION_OK 只核历史账，#22 的 valid 是旧资格。现在 #20、#22 都排除。')
        print('补四次过站只让 #22 的内容假设从 23 变 25 项；不撤销区外复制、读回。')
        print('依据：5-评测报告/正式证据边界/复查判定.md；命令见 retained.json 第 742 行。')
    if n in (4, 5, 7, 9, 10, 17, 19, 20):
        print('风险筛选可另列；不能从路径字串推出操作成功，也不能用后定规则追改早批。')
    if n == 21:
        print('截止时是否齐件未知，不能把旧票解释为按时通过。')
    print('正式记录（不是后端认证）：', c['model'], '；Skill：', c['skill'])
    print('追问：' + FOLLOW[c['case']][1])
    print('另批低档：响应标签各自匹配请求别名只留 DSH/WorkBuddy 四对；官方地址配置只留 Codex/DSH 四对。')
    print('前者每题的两款同过或同未过，后者 Cargo 不同；没有同时满足两条件的有票对。')
    print('两 CLI 配官方地址，分别为 responses 设置与 deepseek-messages 回放，工作区写。')
    print('WorkBuddy 托管、完全访问意图；豆包只见本地电脑与界面。后两者协议未知。')
    print('地址或标签不认证实际部署、推理预算；权限未拉平，未见 Skill 调用也不排除预载。')
    for label, path in c['links'].items():
        print(label + '：' + path)
    print('以上限公开记录；没有评定口述者的身份或表现。')


def compare(cards):
    """只筛当前准入格，不向前寻找替补；输出双方在共同题上的计数。"""
    prior = {c['id']: c for c in cards if c['current_valid']}
    require(len(prior) == 24 and 22 not in prior and 20 not in prior, '当前资格')
    scenarios = [('复查', set(), (3, 2, 4)), ('再搁置截止冲突', {21}, (2, 1, 3)),
                 ('再搁置早批路径命中', {17, 19, 21}, (1, 1, 1))]
    for name, omit, expected in scenarios:
        tables = [{c['case']: int(c['flag']) for n, c in prior.items() if n in ids and n not in omit}
                  for ids in (range(16, 23), range(11, 16))]
        common = tables[0].keys() & tables[1].keys()
        counts = tuple(sum(t[k] for k in sorted(common)) for t in tables) + (len(common),)
        require(counts == expected, name)
        print(f'{name} B 共同 {counts[2]} 题（{", ".join(sorted(common))}）：豆包 {counts[0]}，元宝 {counts[1]}。')


def verify(module, cards, detail):
    for name, digest, marker, label in TESTS:
        exe = pinned(name, digest)
        cmd = [sys.executable, '-I', '-S', '-B', '-X', 'utf8', str(exe)]
        if marker == 'PRACTICE_OK':
            cmd.append('--check')
        if marker == 'REBUILD_OK':
            cmd.append('--dsh')
        proc = subprocess.run(cmd, cwd=ROOT, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                              timeout=300, encoding='utf-8')
        if detail or proc.returncode:
            print(proc.stdout.rstrip())
        require(proc.returncode == 0 and marker in proc.stdout, label)
        print('通过：' + label, flush=True)
    require({c['id'] for c in cards if not c['admit']} == set(EVENTS), '裁定')
    require(len(set(map(question, cards))) == 30, '抽题')
    compare(cards)
    for name in ['4-打分细则/隔离回归', '反馈/2026-12-24-第十轮', '5-评测报告/正式证据边界/当前准入.md',
                 '3-表现现场/命令行交付复原', '5-评测报告/正式证据边界/复查判定.md',
                 '4-打分细则/候选人合同', '5-评测报告/重复配对', '1-评测方案', '2-用例', '3-表现现场/同次读回', '4-打分细则/预抽复核',
                 '4-打分细则/预抽复核/实录', '4-打分细则/语义复核', '5-评测报告/正式证据边界',
                 '5-评测报告/W9低档配对', '5-评测报告/答辩复核/现场核验.md',
                 '3-表现现场/同次读回/信息去向.md', '4-打分细则/货运分岔']:
        page = ROOT / name
        if page.is_dir():
            page /= 'README.md'
        for angle, plain in re.findall(r'\]\((?:<([^>]+)>|([^\s)]+))\)', page.read_text(encoding='utf-8')):
            url = angle or plain
            if not url.startswith(('http:', 'https:', 'mailto:')):
                module['target_exists'](page, url)
    print('LIVE_OK：30 场、公开复算与本轮导航。不是身份认证、真人签署或考试成绩。')


def main():
    p = argparse.ArgumentParser(allow_abbrev=False, description=__doc__)
    action = p.add_mutually_exclusive_group()
    action.add_argument('--draw', action='store_true', help='随机一场，只出题')
    action.add_argument('--ask', type=int, choices=range(1, 31), metavar='N', help='按现场报号只出题')
    action.add_argument('--show', type=int, choices=range(1, 31), metavar='N', help='答后核同一场及来源')
    action.add_argument('--live', action='store_true', help='随机出题，口答后由出题人确认揭示')
    action.add_argument('--detail', action='store_true', help='展开全套自验，不抽题')
    args = p.parse_args()
    module = runpy.run_path(str(pinned(*TESTS[0][:2])))
    cards = module['deck']()
    current = runpy.run_path(str(pinned('5-评测报告/正式证据边界/current.py', 'd31f6a564102dd3d1ba8164925784b7d8d86c5d2042979ec7b85e767913f39c1')))
    data = current['verified'](cards)
    for c, row in zip(cards, data['attempts']):
        c.update(current_valid=row['current_valid'], reason=row['reason'])
    if args.show:
        reveal(cards[args.show - 1])
    elif args.draw or args.ask or args.live:
        c = cards[args.ask - 1] if args.ask else secrets.choice(cards)
        print(question(c), flush=True)
        if args.live:
            try:
                confirmed = input('先独立口答。完成后由出题人输入场号揭示，其他输入退出：')
            except EOFError:
                return
            if confirmed.strip() == str(c['id']):
                reveal(c)
    else:
        print(current['summary'](data), flush=True)
        verify(module, cards, args.detail)


if __name__ == '__main__':
    try:
        main()
    except (ValueError, OSError, KeyError, subprocess.SubprocessError) as exc:
        sys.exit(f'复核中止：{exc}')
