"""从公开题源重建同次命令的两份正文，逐一对照净化指纹。不执行命令。"""
from collections import Counter
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
DATA = '7c5d36f8a6897804a80931debd7f8deac28cdabd0d5453d28364190d09c56a3e'


def check(ok, message):
    if not ok:
        raise ValueError(message)


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def pinned(path, digest):
    check(path.resolve(strict=True) == path and ROOT in path.parents and path.is_file(), path)
    raw = path.read_bytes()
    check(sha(raw) == digest, path)
    return raw


def fold(raw, by_chars=False, budget=10000):
    text = raw.decode('utf-8')
    seq = text if by_chars else raw
    if len(seq) <= budget:
        return raw, 0
    n = budget // 2
    left, right = seq[:n], seq[-n:]
    if not by_chars:
        # 源文本已严格解码；这里只舍弃切口处不完整的 UTF-8 字符。
        left, right = left.decode('utf-8', 'ignore'), right.decode('utf-8', 'ignore')
    gap = len(text) - len(left) - len(right)
    return f'{left}…{gap} chars truncated…{right}'.encode(), gap


def main():
    records = json.loads(pinned(HERE / 'observations.json', DATA))
    arms = json.loads(pinned(HERE.parent / '双档控制证据-2026-12-13/records.json',
                             '9187686354f1ad021943a54bd4a39f7ea6e17fe2dbf570d44ce9e0c5df6024f3'))
    base = HERE.parent / 'DeepSeek低档对照-2026-12-12'
    low = json.loads(pinned(base / '控制证据/records.json', arms['low_controls_sha256']))
    scores = json.loads(pinned(base / 'scores.json', 'f731a67a26a9642f1dfdb572ac690fa31f94b58364b2dadb7b4787a8d03dbfbc'))
    tally = Counter()
    seen, ids = {}, set()
    print('档 文件 字节 调用/完成/回传 缺字符 按字符预测相合 WB调用/回传')
    for r in records['reads']:
        path, arm = r['source'], r['arm']
        task = Path(path).parts[1]
        check(arm in ('low', 'high') and (arm, path) not in seen, path)
        src = pinned(ROOT / path, scores['cases'][task]['files_sha256'][path])
        row = (low[task] if arm == 'low' else arms['cases'][task][arm])['codex']
        n, e, f = r['rows']
        check(0 < n < e < f <= row['trace_rows'], path)
        for i in (n, e, f):
            key = row['trace_sha256'], i
            check(key not in ids, key)
            ids.add(key)
        check(r['completed_sha256'] == sha(src), path)
        body, skip = fold(src)
        check(r['omitted_chars'] == skip and r['returned_sha256'] == sha(body), path)
        char_fit = sha(fold(src, by_chars=True)[0]) == r['returned_sha256']
        tally[arm, bool(skip)] += 1
        tally['char_miss'] += not char_fit
        if r['max_output_tokens'] is not None:
            tally['explicit'] += 1
            tally['explicit_miss'] += sha(fold(src, budget=4*r['max_output_tokens'])[0]) != r['returned_sha256']
        wb = '—'
        if arm == 'low':
            peer = r['workbuddy_read']
            a, b = peer['rows']
            check(0 < a < b <= low[task]['workbuddy']['trace_rows'], path)
            numbered = '\n'.join(f'{i:4}→{line}' for i, line in enumerate(src.decode().split('\n'), 1))
            check(sha(numbered.encode()) == peer['numbered_sha256'], 'WB ' + path)
            wb = f'{a}/{b}'
        else:
            check('workbuddy_read' not in r, path)
        seen[arm, path] = r['returned_sha256']
        print(arm, Path(path).name, len(src), f'{n}/{e}/{f}', skip, int(char_fit), wb)
    for (arm, path), h in seen.items():
        if arm == 'high':
            check(seen['low', path] == h, path)
    check([tally[k, cut] for k in ('low','high') for cut in (False, True)] == [6, 3, 3, 1], tally)
    check((tally['char_miss'], tally['explicit'], tally['explicit_miss']) == (3, 11, 3), tally)
    # 相同字符数，不同字节数。无多字节切口的阳性样本并不能区分两种解释。
    check(fold(b'x' * 10000)[1] == 0 and fold(('字' * 10000).encode())[1] > 0, '单位反例')
    check(fold(b'x' * 10001)[1] == 1, '边界反例')
    print('READBACK_OK 13 次，低档 9 次另有同文件 Read；仅重建正文，不认证会话原件或服务端输入。')


if __name__ == '__main__':
    main()
