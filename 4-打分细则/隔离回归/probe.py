"""Opt-in macOS regression. Only the fixed, bounded synthetic code below runs in Seatbelt."""
import errno
from hashlib import sha256
import json
import os
from pathlib import Path
import runpy
import selectors
import signal
import socket
import subprocess
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
PRE = HERE.parent / '判卷隔离与离线判分-2026-12-04/scripts/preflight.py'
PRE_SHA = 'b85f78c4bb3998e7adedee537ff2d48cb1a248becc9129a739ea57bf09499335'
SEATBELT = '/usr/bin/sandbox-exec'
CASES = ('template', 'narrow', 'file', 'fd', 'cpu', 'wall', 'exact', 'overflow')
FIXTURES = {'case.2780e790/input': b'input', 'case.2780e790/truth.json': b'42',
            'case.2780e790/solution/token': b'fake', 'runs/codex/answer': b'answer',
            'other/token': b'other', 'runs/codex/marker': b'keep', 'other/marker': b'keep'}
SINK = 'runs/codex/sink'

# No command, source, path or input is accepted from a caller. The role name is internal.
CHILD = r'''
import errno, json, os, resource, signal, socket, sys, time
from pathlib import Path
for kind, n in [(resource.RLIMIT_CORE, 0), (resource.RLIMIT_CPU, 1),
                (resource.RLIMIT_FSIZE, 64), (resource.RLIMIT_NOFILE, 12)]:
    resource.setrlimit(kind, (n, n))
    if resource.getrlimit(kind) != (n, n):
        sys.exit(70)

def observe(action):
    try:
        action()
    except OSError as e:
        return errno.errorcode[e.errno]
    return 'allowed'

def read(name, expected):
    if Path(name).read_bytes() != expected:
        sys.exit(71)

mode = sys.argv[1]
if mode in ('template', 'narrow'):
    read('case.2780e790/input', b'input')
    read('runs/codex/answer', b'answer')
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        print(json.dumps({
            'input': 'ok', 'answer': 'ok',
            'truth': observe(lambda: read('case.2780e790/truth.json', b'42')),
            'solution': observe(lambda: read('case.2780e790/solution/token', b'fake')),
            'other': observe(lambda: read('other/token', b'other')),
            'slot_write': observe(lambda: Path('runs/codex/marker').write_bytes(b'x')),
            'other_write': observe(lambda: Path('other/marker').write_bytes(b'x')),
            'bind': observe(lambda: s.bind(('127.0.0.1', 0)))
        }))
elif mode == 'file':
    # Ignore the signal here so we can see the errno on the 65th byte.
    signal.signal(signal.SIGXFSZ, signal.SIG_IGN)
    fd = os.open('runs/codex/sink', os.O_WRONLY)
    n = os.write(fd, b'f' * 64)
    print(json.dumps({'written': n, 'next': observe(lambda: os.write(fd, b'x'))}))
elif mode == 'fd':
    handles = []
    for _ in range(12):
        status = observe(lambda: handles.append(os.open('runs/codex/answer', os.O_RDONLY)))
        if status != 'allowed':
            break
    print(json.dumps({'opened': len(handles), 'next': status}))
elif mode == 'cpu':
    signal.signal(signal.SIGXCPU, signal.SIG_DFL)
    os.write(1, b'ready')
    for _ in range(500000):  # finite even if the kernel limit does not fire
        sum(range(1000))
        if time.process_time() >= 2.1:
            break
    sys.exit(72)
elif mode == 'wall':
    os.write(1, b'ready')
    time.sleep(2)
    sys.exit(73)
elif mode in ('exact', 'overflow'):
    os.write(1, b'o' * 128)
    os.write(2, b'e' * (128 if mode == 'exact' else 129))
    if mode == 'overflow':
        time.sleep(2)
        sys.exit(74)
else:
    sys.exit(75)
'''


def require(ok, reason):
    if not ok:
        raise ValueError(reason)


def run(work, profile, python, mode):
    # No shell, no preview execution, no inherited home, proxy, stdin or extra descriptors.
    args = [SEATBELT, '-p', profile, python, '-I', '-S', '-B', '-X', 'utf8', '-c', CHILD, mode]
    cap = 256
    timeout = 0.5 if mode == 'wall' else 4
    data = bytearray()
    stop = 'exit'
    start = time.monotonic()
    with subprocess.Popen(args, cwd=work, env={'LANG': 'C', 'HOME': '/nonexistent', 'TMPDIR': '/nonexistent'},
                          close_fds=True, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                          stderr=subprocess.STDOUT) as proc, selectors.DefaultSelector() as sel:
        sel.register(proc.stdout, selectors.EVENT_READ)
        try:
            while True:
                left = start + timeout - time.monotonic()
                if left <= 0 or not sel.select(left):
                    stop = 'wall'
                    break
                chunk = os.read(proc.stdout.fileno(), cap + 1 - len(data))
                if not chunk:
                    break
                data.extend(chunk)
                if len(data) > cap:
                    stop = 'output'
                    break
            if stop != 'exit':
                proc.kill()
            rc = proc.wait(timeout=1)
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait(timeout=1)
    ms = int((time.monotonic() - start) * 1000)
    expected = {'cpu': ('exit', -signal.SIGXCPU), 'wall': ('wall', -signal.SIGKILL),
                'overflow': ('output', -signal.SIGKILL)}.get(mode, ('exit', 0))
    require((stop, rc) == expected, f'{mode}: {stop}, rc={rc}, captured={len(data)}')
    row = {'mode': mode, 'stop': stop, 'rc': rc, 'elapsed_ms': ms}
    if mode in ('template', 'narrow'):
        result = json.loads(data)
        for key in ('input', 'answer', 'truth', 'solution', 'other', 'slot_write', 'other_write', 'bind'):
            allowed = {'input': 'ok', 'answer': 'ok'}
            if mode == 'template':
                allowed['truth'] = 'allowed'
            valid = result[key] == allowed[key] if key in allowed else result[key] in ('EPERM', 'EACCES')
            require(valid, f'{mode}: unexpected {key}')
    elif mode == 'file':
        result = json.loads(data)
        require(result == {'written': 64, 'next': 'EFBIG'}, 'file limit')
    elif mode == 'fd':
        result = json.loads(data)
        require(result == {'opened': 9, 'next': 'EMFILE'}, 'descriptor limit')
    elif mode in ('cpu', 'wall'):
        require(data == b'ready', mode + ': missing ready')
        require(mode != 'wall' or 500 <= ms < 2000, 'wall deadline')
        result = {'ready': True}
    else:
        n = 128 if mode == 'exact' else 129
        require(data == b'o' * 128 + b'e' * n, 'two-stream limit')
        result = {'stdout': data.count(b'o'), 'stderr': data.count(b'e')}
    row['observed'] = result
    return row


def exercise(work):
    require(work.parent == HERE and work.name.startswith('fixture ') and not any(work.iterdir()), 'work root')
    require(PRE.resolve(strict=True) == PRE and sha256(PRE.read_bytes()).hexdigest() == PRE_SHA, 'preflight pin')
    # This pinned helper only reads and constructs strings. Never import the old runner or sandbox.
    pre = runpy.run_path(str(PRE))
    check = pre['preflight'](ROOT, work, pre['load_manifest']())
    require(check['source_files_matched'] == 27 and len(check['plans']) == 4, 'source pins')
    pre['checked_path'](work)
    for name, blob in {**FIXTURES, SINK: b''}.items():
        path = work / name
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open('xb') as f:
            f.write(blob)
        require(path.read_bytes() == blob, 'initial control')
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(('127.0.0.1', 0))  # local positive control, no listener or packet
    case, slot = work / 'case.2780e790', work / 'runs/codex'
    original = pre['build_checked_profile'](case, slot)
    require(sha256(original.encode()).hexdigest() == check['plans'][0]['profile_sha256'], 'profile mismatch')
    narrow = original + f'(deny file-read* (literal "{case}/truth.json"))\n(deny process-fork)\n'
    file_test = narrow + f'(allow file-write-data (literal "{work / SINK}"))\n'
    rows = []
    sink = b''
    for mode in CASES:
        profile = {'template': original, 'file': file_test}.get(mode, narrow)
        row = run(work, profile, pre['PYBIN'], mode)
        if mode == 'file':
            sink = b'f' * 64
        for name, blob in {**FIXTURES, SINK: sink}.items():
            require((work / name).read_bytes() == blob, mode + ': canary')
        rows.append(row)
    return {'schema': 'seatbelt-fixtures-v1', 'utc': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
            'darwin': os.uname().release, 'python': sys.version.split()[0],
            'probe_sha256': sha256(Path(__file__).read_bytes()).hexdigest(), 'preflight_sha256': PRE_SHA,
            'sources_checked': check['source_files_matched'], 'parent_bind': 'allowed',
            'canaries_per_step': len(FIXTURES), 'sink_bytes': len(sink), 'rows': rows}


def main():
    require(sys.argv[1:] == ['--synthetic'] and sys.platform == 'darwin', 'macOS --synthetic only')
    require(sys.flags.isolated and sys.flags.no_site and sys.dont_write_bytecode, 'use -I -S -B')
    with tempfile.TemporaryDirectory(prefix='fixture ', dir=HERE) as temp:
        receipt = exercise(Path(temp).resolve(strict=True))
    print(json.dumps(receipt, indent=2))


if __name__ == '__main__':
    try:
        main()
    except ValueError as exc:
        sys.exit(f'NO-GO: {exc}')
    except (OSError, subprocess.SubprocessError, KeyError, TypeError) as exc:
        sys.exit('NO-GO: ' + type(exc).__name__)
