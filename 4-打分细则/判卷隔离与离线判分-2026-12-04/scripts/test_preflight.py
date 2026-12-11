#!/usr/bin/env python3
"""Pure-data and source-structure tests; no shell, seatbelt or candidate run."""
import ast
from contextlib import redirect_stdout, redirect_stderr
import copy
import hashlib
import io
from pathlib import Path
import shlex
import sys
import tempfile
import unittest
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import preflight as subject


class PathAndCommandTests(unittest.TestCase):
    def test_supported_spaces_unicode_and_shell_metacharacters(self):
        for name in ("plain", "space name", "中文目录", "single'quote", "semi;colon", "$HOME", "$(printf SYNTHETIC)", "`printf SYNTHETIC`"):
            with self.subTest(name=name):
                base = Path("/lcb-preflight-synthetic") / name
                profile, checker, slot = base / "profile.sb", base / "checker.py", base / "slot"
                argv = subject.checker_command(profile, checker, slot)
                self.assertEqual(argv[:2], ["/bin/sh", "-c"])
                prefix = "ulimit -t 60 -f 4096 -n 32; exec "
                self.assertTrue(argv[2].startswith(prefix))
                # Lexical round-trip only; the shell is NEVER invoked.
                decoded = shlex.split(argv[2][len(prefix):], posix=True)
                self.assertEqual(decoded, ["/usr/bin/sandbox-exec", "-f", str(profile),
                                           subject.PYBIN, str(checker), str(slot), "--json"])
                profile_text = subject.build_checked_profile(base / "case", slot)
                self.assertIn(f'(subpath "{slot}")', profile_text)

    def test_unsupported_sbpl_characters_fail_before_template(self):
        for name in ('double"quote', "back\\slash", "new\nline", "tab\tname", "null\x00", "del\x7f"):
            with self.subTest(name=repr(name)):
                with patch.object(subject, "_profile_template") as template:
                    with self.assertRaisesRegex(ValueError, "unsupported profile path"):
                        subject.build_checked_profile(Path("/lcb-synthetic") / name, Path("/lcb-synthetic/slot"))
                    template.assert_not_called()

    def test_existing_symlink_resolved_path_is_checked_again(self):
        with patch.object(subject.Path, "resolve", return_value=Path('/resolved/unsafe"name')):
            with self.assertRaisesRegex(ValueError, "unsupported profile path"):
                subject.checked_path("/synthetic-safe-input")

    def test_bad_work_path_rejected(self):
        with self.assertRaises(ValueError):
            subject.make_plan(Path('/synthetic/unsafe"work'))

    def test_four_plans_do_not_create_directories(self):
        with tempfile.TemporaryDirectory(prefix="lcb-preflight-test-") as directory:
            work = Path(directory) / "not-created"
            plans = subject.make_plan(work)
            self.assertEqual([p["slot"] for p in plans], list(subject.PRODUCTS))
            self.assertFalse(work.exists())


class PinAndScopeTests(unittest.TestCase):
    def test_manifest_is_pinned_and_has_all_sources(self):
        manifest = subject.load_manifest()
        self.assertEqual(len(manifest["sha256"]), 27)
        self.assertEqual(sum(p.startswith("2-用例/") for p in manifest["sha256"]), 11)
        self.assertEqual(sum(p.startswith("3-表现现场/") for p in manifest["sha256"]), 16)

    def test_changed_manifest_rejected(self):
        with patch.object(subject, "read_regular", return_value=b"{}"):
            with self.assertRaisesRegex(ValueError, "manifest pin mismatch"):
                subject.load_manifest()

    def test_source_mismatch_stops_before_plan(self):
        with patch.object(subject, "verify_sources", side_effect=ValueError("source pin mismatch")), \
             patch.object(subject, "make_plan") as plan:
            with self.assertRaisesRegex(ValueError, "source pin mismatch"):
                subject.preflight(Path("/synthetic"), Path("/synthetic-work"), {})
            plan.assert_not_called()

    def test_byte_pin_mismatch_is_rejected(self):
        with tempfile.TemporaryDirectory(prefix="lcb-preflight-test-") as directory:
            root = Path(directory)
            (root / "source.txt").write_bytes(b"changed synthetic data")
            manifest = {"sha256": {"source.txt": hashlib.sha256(b"expected synthetic data").hexdigest()}}
            with self.assertRaisesRegex(ValueError, "source pin mismatch"):
                subject.verify_sources(root, manifest)

    def test_symlink_parent_traversal_and_size_are_rejected(self):
        with tempfile.TemporaryDirectory(prefix="lcb-preflight-test-") as directory:
            root = Path(directory)
            (root / "data.txt").write_bytes(b"synthetic")
            (root / "link.txt").symlink_to(root / "data.txt")
            for relative in ("link.txt", "../outside", "/absolute"):
                with self.subTest(relative=relative), self.assertRaises(ValueError):
                    subject.read_regular(root, relative, 100)
            with self.assertRaisesRegex(ValueError, "size cap"):
                subject.read_regular(root, "data.txt", 3)

    def test_scope_flags_cannot_imply_execution(self):
        with patch.object(subject, "verify_sources", return_value=27):
            result = subject.preflight(Path("/synthetic"), Path("/lcb-synthetic/work"), {})
        for key in ("files_written", "copies_made", "commands_executed", "candidate_executed",
                    "os_matrix_revalidated", "destination_copies_verified"):
            self.assertIs(result[key], False)

    def test_cli_rejection_returns_nonzero(self):
        argv = ["preflight.py", "--root", str(HERE), "--work-root", "/lcb-synthetic/work"]
        with patch.object(sys, "argv", argv), patch.object(subject, "load_manifest", return_value={}), \
             patch.object(subject, "verify_sources", side_effect=ValueError("synthetic mismatch")), \
             redirect_stdout(io.StringIO()) as out, redirect_stderr(io.StringIO()) as err:
            code = subject.main()
        self.assertEqual(code, 1)
        self.assertEqual(out.getvalue(), "")
        self.assertIn("preflight rejected", err.getvalue())


class SourceStructureTests(unittest.TestCase):
    def test_profile_template_preserves_original_function_structure(self):
        # Parse source as data; never import sandbox.py or execute its definitions.
        old_tree = ast.parse((HERE / "sandbox.py").read_text())
        new_tree = ast.parse((HERE / "preflight.py").read_text())
        old = {node.name: node for node in old_tree.body if isinstance(node, ast.FunctionDef)}
        new = {node.name: node for node in new_tree.body if isinstance(node, ast.FunctionDef)}
        old_profile = copy.deepcopy(old["build_profile"])
        old_profile.name = "_profile_template"
        self.assertEqual(ast.dump(old_profile), ast.dump(new["_profile_template"]))
        self.assertEqual(ast.dump(old["_ancestor_literals"]), ast.dump(new["_ancestor_literals"]))

    def test_entry_has_no_process_or_dynamic_execution_api(self):
        tree = ast.parse((HERE / "preflight.py").read_text())
        imports = set()
        calls = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.update(a.name.split(".")[0] for a in node.names)
            elif isinstance(node, ast.ImportFrom):
                imports.add((node.module or "").split(".")[0])
            elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                calls.add(node.func.id)
        self.assertFalse(imports & {"subprocess", "socket", "importlib", "runpy", "sandbox"})
        self.assertFalse(calls & {"eval", "exec", "compile", "__import__"})
        # Fixed code does not promise to classify arbitrary Python safely.


if __name__ == "__main__":
    unittest.main()
