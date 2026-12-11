#!/usr/bin/env python3
"""Read-only source pins and launch-plan construction; NEVER run the plan.

No subprocess, archived candidate, checker, legacy module import, file write,
copy or removal. A matching result is not an OS sandbox acceptance or regrade.
The preserved profile template is pure source text copied from sandbox.py;
unsupported SBPL path characters are rejected before using that template.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import pathlib
import shlex
import sys

HERE = Path(__file__).resolve().parent
MANIFEST_SHA = "c0549d6365dde3c6516ac2244d245eafd83ec02723206c4ccf8da03f10986382"
PYFRAME = "/Library/Developer/CommandLineTools/Library/Frameworks/Python3.framework"
PYBIN = PYFRAME + "/Versions/3.9/bin/python3.9"
PRODUCTS = ("codex", "dsh", "doubao", "yuanbao")


def require(ok: bool, message: str) -> None:
    if not ok:
        raise ValueError(message)


def checked_path(value: Path | str) -> Path:
    def safe(text: str) -> None:
        require(not any(ord(c) < 32 or ord(c) == 127 or c in '\\"' for c in text),
                "unsupported profile path character (control, double quote or backslash)")
    safe(str(value))
    result = Path(value).resolve()
    safe(str(result))
    return result


def read_regular(root: Path, relative: str, cap: int) -> bytes:
    name = Path(relative)
    require(not name.is_absolute() and bool(name.parts) and ".." not in name.parts,
            "unsafe source relative path")
    target = root
    for part in name.parts:
        target = target / part
        require(not target.is_symlink(), f"source symlink rejected: {relative}")
    require(target.is_file(), f"source is not a regular file: {relative}")
    with target.open("rb") as stream:
        blob = stream.read(cap + 1)
    require(len(blob) <= cap, f"source exceeds size cap: {relative}")
    return blob


def load_manifest() -> dict:
    blob = read_regular(HERE, "preflight-sources.json", 128 * 1024)
    require(hashlib.sha256(blob).hexdigest() == MANIFEST_SHA, "preflight manifest pin mismatch")
    data = json.loads(blob)
    require(data["schema"] == "lcb-read-only-preflight-v1", "unsupported manifest schema")
    require(len(data["sha256"]) == 27, "unexpected source count")
    return data


def verify_sources(root: Path, manifest: dict) -> int:
    for relative, expected in manifest["sha256"].items():
        blob = read_regular(root, relative, 64 * 1024 * 1024)
        require(hashlib.sha256(blob).hexdigest() == expected, f"source pin mismatch: {relative}")
    return len(manifest["sha256"])


# Pure legacy template, copied without importing or executing the old module.
def _ancestor_literals(path):
    p = pathlib.Path(path).resolve()
    items = {str(x) for x in [p, *p.parents]}
    return "  " + "\n  ".join("(literal \"%s\")" % a for a in sorted(items))


def _profile_template(case_dir, slot_dir, deny_solution=True):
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


def build_checked_profile(case_dir: Path, slot_dir: Path) -> str:
    return _profile_template(checked_path(case_dir), checked_path(slot_dir))


def checker_command(profile: Path, checker: Path, slot: Path) -> list[str]:
    arguments = ["/usr/bin/sandbox-exec", "-f", str(checked_path(profile)), PYBIN,
                 str(checked_path(checker)), str(checked_path(slot)), "--json"]
    command = "ulimit -t 60 -f 4096 -n 32; exec " + " ".join(shlex.quote(s) for s in arguments)
    return ["/bin/sh", "-c", command]


def make_plan(work_root: Path) -> list[dict]:
    work = checked_path(work_root)
    case = checked_path(work / "case.2780e790")
    result = []
    for product in PRODUCTS:
        slot = checked_path(work / "runs" / product)
        profile = checked_path(work / "logs" / f"profile-{product}.sb")
        text = build_checked_profile(case, slot)
        result.append({"slot": product, "profile_sha256": hashlib.sha256(text.encode()).hexdigest(),
                       "argv_preview_only": checker_command(profile, case / "checker.py", slot)})
    return result


def preflight(root: Path, work_root: Path, manifest: dict) -> dict:
    # Reject a source mismatch BEFORE even constructing a launch plan.
    source_count = verify_sources(root, manifest)
    plan = make_plan(work_root)
    return {"status": "source-pins-and-plan-match", "source_files_matched": source_count,
            "plans": plan, "scope": "source pins and pure string construction only",
            "files_written": False, "copies_made": False, "commands_executed": False,
            "candidate_executed": False, "os_matrix_revalidated": False,
            "destination_copies_verified": False,
            "warning": "Preview paths need not exist. Do not execute this plan as an accepted runner; "
                       "copy integrity, OS behavior and a newly authorized isolation matrix remain unverified."}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=HERE.parents[2])
    parser.add_argument("--work-root", type=Path, required=True,
                        help="planned work directory, not created or written")
    args = parser.parse_args()
    try:
        result = preflight(args.root.resolve(strict=True), args.work_root, load_manifest())
        print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        return 0
    except (OSError, ValueError, KeyError, TypeError) as error:
        print(f"preflight rejected: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
