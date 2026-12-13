"""Read-only tour of public evidence in a trusted checkout. Never run any candidate or checker."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[2]
REPORT = '5-评测报告/竞品评测报告-v2.1.md'
FORMAL = '4-打分细则/正式全尝试复算-2026-12-13/verify.py'
PRINTED = '5-评测报告/公开复算指南-2026-11-23/verify_current_printed.py'
# Fixed programs and arguments, never inferred from a candidate, receipt, or directory scan.
# Check for a completed calculation as well as a successful exit.
CHECKS = (
    ('正式尝试：29 票、1 无票；25 准入', FORMAL,
     'f31b40c9b2eae8eed40d47161532ff5fca83e6060c600d70b97c6f7dd7372745',
     ('--self-test',), '6 类异常均拒绝'),
    ('主报告 §3：固定历史票与 56 个印刷字段', PRINTED,
     '7e32f50d4ad27b02b3938ed83a0ee9c979bf7345887f49ef3a6f80667d616793',
     ('--root', '.', '--report', REPORT), 'printed-fields-match'),
    ('主报告 §4.2、§5：四款低档与元宝两张票', '3-表现现场/DeepSeek低档对照-2026-12-12/verify.py',
     '89f20b48b21d20d907171583bded9dba1fab2f202b20bf251f902cb893e217e1', (), '§5 matched'),
    ('低档 20 格模型与可见调用', '3-表现现场/DeepSeek低档对照-2026-12-12/控制证据/verify.py',
     '98bb6089959fd0b8dbbc30a401f30d1cc0f3daddb4c99d6862bab270044c3470', (), 'PASS: 20 public joins'),
    ('九场 Cargo 输出与四个反例', '4-打分细则/Cargo逐项复算-2026-12-12/verify.py',
     '5c034a66b357895b64dfa50247ed569dd376e55acfb7b3e8fea2f42cf51de6c0', ('--self-test',), 'PASS: 4 in-memory negative controls'),
    ('双档 15 对中 12 对有分', '5-评测报告/双档同题对照-2026-12-12/verify.py',
     '481a8822ac2586a5bb1b73d31cea860663a2041fbd58df1fdd3c893b50e6fcd1', (), '两档都有分 12/15 对'),
    ('其中 7 对核到两档响应标签', '3-表现现场/双档控制证据-2026-12-13/verify.py',
     'a7a05b2eae62cfec37ad3e6bd2ab72e085f889d103ec813598e9f2c4ab3d417f', (), 'PASS: 7/12 scored pairs'),
    ('支付 q49：四场统计口径与写入', '5-评测报告/支付题跨档分岔-2026-12-13/verify.py',
     '292526cf15a8ce10feb01c047b55d0547dee56bceccdbbe8c8ac7690d96887d2', (), 'OK: public arithmetic'),
    ('正式 11 个未达标格与历史重复', '5-评测报告/正式失分与重复观察-2026-12-13/verify.py',
     'c370148fa22effb627683ebfcdaee2177f3ce056607e9b2c4ad80e4c4f76c8d7', (), '所有相容集合的交集： []'),
    ('支付与 Cargo 的规则敏感性', '5-评测报告/现场复核-2026-12-13/sensitivity.py',
     '7304deadcf59953eca9632699d11b016016013833eed1100888bc548aa7a8e6f', (), '只改数量线'),
    ('弃用父场、恢复窗、离线件与规则修订', '5-评测报告/现场复核-2026-12-13/exceptions.py',
     '224ebab8d8266233aaa5bcd7d4a714bf5a888e43a3e7a0e9fed5cc5b9e0c50f6', (), 'q26 正式五票'),
    ('遮判材料：内存制卷、五类负例，不导出', '4-打分细则/遮判复核-2026-12-13/verify.py',
     'c365fdc0662377345b3098e7abfd82f6b5cb0a3f0e4681501829f104c8ef14bc', ('--self-test',), '5 类泄漏或混卷负例均拒'),
)


def preflight(path, digest):
    p = ROOT / path
    if p.resolve(strict=True) != p or not p.is_file() or sha256(p.read_bytes()).hexdigest() != digest:
        raise ValueError('程序不是指定的普通文件或 SHA-256 不符')


def printed(text):
    result = json.loads(text)
    n = sum(v for k, v in result['fields'].items() if not k.startswith('unprinted_'))
    if (result['status'] != 'printed-fields-match' or n != 56 or result['formal_slots'] != 25 or
            result['report_sha256'] != sha256((ROOT / REPORT).read_bytes()).hexdigest()):
        raise ValueError('主报告或展示字段数不符')
    print('报告 SHA-256：' + result['report_sha256'])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('id', nargs='?', choices=range(1, 31), type=int, help='在核对全套材料时展开指定正式尝试')
    parser.add_argument('--detail', action='store_true', help='打印各项详细输出，含旧判，不可作盲卷')
    args = parser.parse_args()
    try:
        for _, path, digest, _, _ in CHECKS:
            preflight(path, digest)
        for i, (label, path, digest, flags, marker) in enumerate(CHECKS, 1):
            preflight(path, digest)
            expand = path == FORMAL and args.id is not None
            extra = [str(args.id)] if expand else []
            run = subprocess.run([sys.executable, '-I', '-S', '-B', '-X', 'utf8', path, *flags, *extra],
                                 cwd=ROOT, stdin=subprocess.DEVNULL, capture_output=True, encoding='utf-8', timeout=120)
            if run.returncode or marker not in run.stdout:
                if run.stderr:
                    print(run.stderr.rstrip(), file=sys.stderr)
                raise ValueError(f'退出码 {run.returncode}；未能确认该项通过')
            if path == PRINTED:
                printed(run.stdout)
            print(f'[{i:02d}/{len(CHECKS)}] {label}', flush=True)
            if args.detail or expand:
                print(run.stdout.rstrip(), flush=True)
    except (ValueError, OSError, KeyError, subprocess.TimeoutExpired) as exc:
        print(f'停止：{path}：{exc}。不得当作整套核对通过。', file=sys.stderr)
        return 1
    print('公开字段与算术核对通过；不认证私档、后端、真人签署或个人答辩。')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
