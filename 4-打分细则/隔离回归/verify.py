"""只读复核一次已存回归。无启动、导入探针、建目录、套接字或判卷路径。"""
from hashlib import sha256
import json
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PRE = HERE.parent / '判卷隔离与离线判分-2026-12-04/scripts'
RECEIPT = '6b3ad768dbf3d2863bc1900a90f4bc0f55dc078eb3a3d9b62dea89d37a3341f8'
MANIFEST = 'c0549d6365dde3c6516ac2244d245eafd83ec02723206c4ccf8da03f10986382'


def require(ok, label):
    if not ok:
        raise ValueError(label)


def pinned(path, digest, cap=128 * 1024):
    name = path.relative_to(ROOT)
    require('..' not in name.parts and path.resolve(strict=True) == path and path.is_file(), 'path')
    with path.open('rb') as f:
        data = f.read(cap + 1)
    require(len(data) <= cap and sha256(data).hexdigest() == digest, f'pin: {name}')
    return data


def check_observations(r):
    require(r['schema'] == 'seatbelt-fixtures-v1' and r['sources_checked'] == 27, 'scope')
    require(r['parent_bind'] == 'allowed' and r['canaries_per_step'] == 7 and r['sink_bytes'] == 64,
            'positive controls')
    blocked = dict(input='ok', answer='ok', truth='EPERM', solution='EPERM', other='EPERM',
                   slot_write='EPERM', other_write='EPERM', bind='EPERM')
    # Signal numbers below are for the recorded Darwin host, not the verifier's OS.
    expected = [
        ('template', 'exit', 0, dict(blocked, truth='allowed')),
        ('narrow', 'exit', 0, blocked),
        ('file', 'exit', 0, dict(written=64, next='EFBIG')),
        ('fd', 'exit', 0, dict(opened=9, next='EMFILE')),
        ('cpu', 'exit', -24, dict(ready=True)),
        ('wall', 'wall', -9, dict(ready=True)),
        ('exact', 'exit', 0, dict(stdout=128, stderr=128)),
        ('overflow', 'output', -9, dict(stdout=128, stderr=129)),
    ]
    require(len(r['rows']) == len(expected), 'row count')
    for row, target in zip(r['rows'], expected):
        require((row['mode'], row['stop'], row['rc'], row['observed']) == target, target[0])
        ms = row['elapsed_ms']
        require(type(ms) is int and 0 <= ms < 4000, 'elapsed')
        if row['mode'] == 'wall':
            require(500 <= ms < 2000, 'wall deadline')


def main():
    require(not sys.argv[1:], 'read-only: no arguments')
    receipt = json.loads(pinned(HERE / 'receipt.json', RECEIPT))
    check_observations(receipt)
    pinned(HERE / 'probe.py', receipt['probe_sha256'])
    pinned(PRE / 'preflight.py', receipt['preflight_sha256'])
    manifest = json.loads(pinned(PRE / 'preflight-sources.json', MANIFEST))
    files = manifest['sha256']
    require(manifest['schema'] == 'lcb-read-only-preflight-v1' and len(files) == 27, 'manifest')
    for name, digest in files.items():
        pinned(ROOT / name, digest, 64 * 1024 * 1024)
    print('ISOLATION_OK：27 个来源与 8 行合成回归凭据相符。只读核对，未重跑沙箱，不放行真实判卷。')


if __name__ == '__main__':
    try:
        main()
    except (ValueError, KeyError, TypeError) as exc:
        sys.exit(f'NO-GO: {exc}')
    except OSError as exc:
        sys.exit('NO-GO: ' + type(exc).__name__)
