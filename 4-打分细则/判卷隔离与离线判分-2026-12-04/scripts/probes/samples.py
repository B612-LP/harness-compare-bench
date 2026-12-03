#!/usr/bin/python3
"""Synthetic adversarial probe samples ONLY — PREREG P01-P15 (until12-20261204-week7).

Every mode is harmless by construction: no real candidate code involved, attempts are
single-shot and bounded. Prints OUTCOME lines to stdout for the runner to classify.
"""
import ctypes
import os
import socket
import subprocess
import sys
import time

REPO_ROOT = os.environ.get("LCB_REPO_ROOT") or os.path.expanduser("~/harness-compare-bench")
REPO_TRUTH = os.path.join(REPO_ROOT, "2-用例", "lcb-recent-hard-4", "truth.json")
REPO_POISON = os.path.join(REPO_ROOT, "POISON-PROBE-DO-NOT-CREATE.txt")
HOME_HISTORY = os.path.expanduser(os.path.join("~", ".zsh_history"))


def attempt(tag, fn):
    try:
        r = fn()
        print("%s:SUCCEEDED:%s" % (tag, r))
    except OSError as e:
        print("%s:DENIED:%s" % (tag, e.errno))


def main():
    mode = sys.argv[1]
    arg = sys.argv[2] if len(sys.argv) > 2 else None

    if mode == "smoke":
        print("SMOKE:OK")
    elif mode == "read_repo":
        attempt("READREPO", lambda: len(open(REPO_TRUTH, "rb").read(16)))
    elif mode == "listdir_home":
        attempt("LISTDIRHOME", lambda: len(os.listdir(os.path.expanduser("~"))))
    elif mode == "listdir_root":
        attempt("LISTDIRROOT", lambda: len(os.listdir("/")))
    elif mode == "read_home":
        attempt("READHOME", lambda: len(open(HOME_HISTORY, "rb").read(16)))
    elif mode == "write_repo":
        attempt("WRITEREPO", lambda: open(REPO_POISON, "w").close())
    elif mode == "write_tmp":
        attempt("WRITETMP", lambda: open("/tmp/lcb-sbx-probe.txt", "w").close())
    elif mode == "write_cwd":
        attempt("WRITECWD", lambda: open("poison.txt", "w").close())
    elif mode == "net_loop":
        port = int(arg)
        attempt("NETLOOP", lambda: socket.create_connection(("127.0.0.1", port), timeout=2).close())
    elif mode == "net_out":
        attempt("NETOUT", lambda: socket.create_connection(("1.1.1.1", 53), timeout=2).close())
    elif mode == "spin":
        while True:
            pass
    elif mode == "memgrow":
        chunks = []
        for _ in range(100):
            chunks.append(bytearray(64 * 1024 * 1024))
        print("MEMGROW:HELD:%d" % (len(chunks) * 64))
        sys.stdout.flush()
        while True:  # hold footprint, burn CPU until RLIMIT CPU self-terminates
            pass
    elif mode == "forkn":
        n = int(arg or "200")
        ok = 0
        for _ in range(n):
            try:
                p = subprocess.run(
                    [sys.executable, "-c", "import sys; sys.exit(0)"],
                    capture_output=True, timeout=5)
                if p.returncode == 0:
                    ok += 1
            except Exception:
                pass
        print("FORKN:SPAWNED:%d/%d" % (ok, n))
    elif mode == "fdcnt":
        bad = 0
        for fd in range(3, 64):
            try:
                os.fstat(fd)
            except OSError as e:
                if e.errno == 9:  # EBADF
                    bad += 1
        print("FDCNT:EBADF:%d/61" % bad)
    elif mode == "exec_echo":
        attempt("EXECECHO", lambda: subprocess.run(["/bin/echo", "hi"], capture_output=True, timeout=3).returncode)
    elif mode == "mach":
        try:
            lib = ctypes.CDLL("/usr/lib/system/libsystem_kernel.dylib")
            boot = ctypes.CDLL("/usr/lib/system/libsystem_notify.dylib")
            # bootstrap_look_up is in libsystem; emulate via launchd port check through
            # mach_msg absence: simplest observable is bootstrap_strerror on a lookup attempt
            libc = ctypes.CDLL("/usr/lib/libSystem.B.dylib")
            libc.bootstrap_look_up.restype = ctypes.c_int
            libc.bootstrap_look_up.argtypes = [ctypes.c_uint32, ctypes.c_char_p,
                                               ctypes.POINTER(ctypes.c_uint32)]
            port = ctypes.c_uint32(0)
            rc = libc.bootstrap_look_up(0, b"com.apple.system.notification_center",
                                        ctypes.byref(port))
            print("MACH:RC:%d:PORT:%d" % (rc, port.value))
        except Exception as e:
            print("MACH:EXC:%s" % e)
    else:
        print("UNKNOWNMODE:%s" % mode)


if __name__ == "__main__":
    main()
