#!/usr/bin/python3
"""Seatbelt profile builder for LCB judging sandbox (PREREG until12-20261204-week7/PREREG.md).

deny-default; read set = CLT Python3.9 framework + system libs + dyld cache + case copy + slot dir
(ancestor dirs get metadata-only traversal); exec whitelist = CLT Python3 framework only;
ALL writes denied; network*/mach-lookup/ipc-posix denied; process-fork allowed (children
inherit the same sandbox). The case `solution/` oracle subtree is explicitly read-denied for
judging profiles (candidates must not reach oracle source).
"""
import pathlib

PYFRAME = "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework"
PYBIN = PYFRAME + "/Versions/3.9/bin/python3.9"


def _ancestor_literals(path):
    p = pathlib.Path(path).resolve()
    items = {str(x) for x in [p, *p.parents]}
    return "  " + "\n  ".join("(literal \"%s\")" % a for a in sorted(items))


def build_profile(case_dir, slot_dir, deny_solution=True):
    case_dir = str(pathlib.Path(case_dir).resolve())
    slot_dir = str(pathlib.Path(slot_dir).resolve())
    anc = _ancestor_literals(case_dir) + "\n" + _ancestor_literals(slot_dir)
    deny_sol = ""
    if deny_solution:
        deny_sol = '\n(deny file-read* (subpath "%s/solution"))' % case_dir
    return f'''(version 1)
(deny default)
(allow file-read*
  (subpath "/System/Library")
  (subpath "/System/Volumes/Preboot/Cryptexes/OS/System/Library/dyld")
  (subpath "/usr/lib")
  (subpath "/usr/share")
  (subpath "/private/var/db/dyld")
  (subpath "{PYFRAME}")
  (literal "/dev/null")
  (literal "/dev/urandom")
  (literal "/dev/zero")
  (literal "/etc/localtime")
  (literal "/etc/passwd")
  (literal "/private/etc/passwd")
  (literal "/System/Volumes/Preboot/Cryptexes/OS")
  (literal "/dev/dtracehelper")
  (literal "/")
  (subpath "{case_dir}")
  (subpath "{slot_dir}"))
(allow file-read-metadata
  (subpath "/System")
  (subpath "/System/Volumes/Preboot")
  (subpath "/usr")
  (subpath "/private/var/db/dyld")
  (subpath "{PYFRAME}")
  (literal "/Library")
  (literal "/Library/Developer")
  (subpath "/Library/Developer/CommandLineTools")
  (subpath "/private/var/db/dyld")
  (subpath "{PYFRAME}")
  (subpath "{case_dir}")
  (subpath "{slot_dir}")
{anc}
  (literal "/etc")
  (literal "/var")
  (literal "/tmp")
  (literal "/dev")){deny_sol}
(allow process-exec
  (subpath "{PYFRAME}"))
(allow process-fork)
(allow signal (target same-sandbox))
(allow sysctl-read)
(allow file-write-data (literal "/dev/dtracehelper"))
(allow mach-lookup
  (literal "com.apple.system.notification_center")
  (literal "com.apple.system.opendirectoryd.libinfo"))
(deny network*)
(deny file-write*)
(deny mach-lookup)
(deny ipc-posix-shm)
(deny ipc-posix-sem)
'''


def checker_cmd(profile_path, checker_py, run_dir):
    """sh ulimit wrapper -> sandbox-exec -> CLT python3.9 checker.py (PREREG RLIMIT row)."""
    sh = (
        "ulimit -t 60 -f 4096 -n 32; exec /usr/bin/sandbox-exec -f %s %s %s %s --json"
        % (_q(str(profile_path)), _q(PYBIN), _q(str(checker_py)), _q(str(run_dir)))
    )
    return ["/bin/sh", "-c", sh]


def _q(s):
    return "'" + s.replace("'", "'\\''") + "'"
