import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import safe_replay as sr

ROOT = Path(__file__).resolve().parents[3]
BASE = ROOT / '3-表现现场/r20261125-five-lcb/codex'
OLD = ROOT / '4-打分细则/同分产物故障链绑定-2026-12-10/loop2-bind-results-20261210.json'

class SafetyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.data = sr.read_bounded(BASE / 'stdout-r2.jsonl', sr.MAX_TRACE)
        cls.commands = sr.get_commands(cls.data)
        cls.script = sr.unescape(sr.extract(cls.commands['item_28'], "python3 - <<'PY'\n", '\nPY\n', first_only=True))

    def test_historical_result_comparison(self):
        files, counts = sr.replay(self.data)
        self.assertEqual(counts, {'item_28': 3, 'item_34': 1})
        old = json.loads(OLD.read_text())['products']['codex']['bindings']
        for row in old:
            case = row['case']; replay = files['solutions/' + case + '.py'].rstrip('\n')
            original = (BASE / 'solutions' / (case + '.py')).read_text().rstrip('\n')
            self.assertEqual(replay, original)
            self.assertEqual(sr.sha(replay.encode()), row['replay_sha256'])
            self.assertEqual(sr.sha((BASE / 'solutions' / (case + '.py')).read_bytes()), row['sha256'])
            self.assertTrue(row['replay_equal'])

    def test_exact_two_historical_templates(self):
        self.assertEqual(len(sr.parse_edits(self.script, 'item_28')), 3)
        s = sr.unescape(sr.extract(self.commands['item_34'], "python3 - <<'PY'\n", '\nPY\n', first_only=True))
        self.assertEqual(len(sr.parse_edits(s, 'item_34')), 1)

    def test_malicious_syntax_fail_closed_no_canary(self):
        with tempfile.TemporaryDirectory() as td:
            canary = Path(td) / 'unexpected'
            injections = [
                "import os\n", "__import__('os').system('true')\n",
                f"open({str(canary)!r}, 'w').write('bad')\n",
                "s=s.replace(str(1), 'x')\n", "p.unlink()\n",
                "from pathlib import Path\n", "s=s.replace('a', 'b', 1)\n",
            ]
            for payload in injections:
                with self.subTest(payload=payload):
                    with self.assertRaises(sr.Reject): sr.parse_edits(self.script + payload, 'item_28')
                    self.assertFalse(canary.exists())
            for payload in ["import os\n", "__import__('socket').socket().connect(('127.0.0.1',1))\n"]:
                with self.assertRaises(sr.Reject): sr.parse_edits(payload + self.script, 'item_28')
            self.assertFalse(canary.exists())

    def test_path_escape_rejected(self):
        with self.assertRaises(sr.Reject):
            sr.parse_edits(self.script.replace('solutions/abc387_f.py', '../escape.py'), 'item_28')
        files = {'solutions/abc387_f.py': 'x'}
        with self.assertRaises(sr.Reject):
            sr.patch_in_memory(files, '*** Begin Patch\n*** Update File: ../escape\n@@\n-x\n+y\n*** End Patch')

    def test_duplicates_missing_and_limits(self):
        line = next(l for l in self.data.splitlines() if b'"item.completed"' in l and b'"item_28"' in l)
        with self.assertRaises(sr.Reject): sr.get_commands(self.data + b'\n' + line)
        without = b'\n'.join(l for l in self.data.splitlines() if l != line)
        with self.assertRaises(sr.Reject): sr.get_commands(without)
        with self.assertRaises(sr.Reject): sr.replay(b'x' * (sr.MAX_TRACE + 1), verify_hash=False)
        with self.assertRaises(sr.Reject): sr.parse_edits('x' * (sr.MAX_SCRIPT + 1), 'item_28')
        with self.assertRaises(sr.Reject): sr.replay(self.data + b' ', verify_hash=True)
        with self.assertRaises(sr.Reject): sr.extract(self.commands['item_28'], "python3 - <<'PY'\n", '\nNOT_A_TAG\n', first_only=True)

    def test_no_process_or_network_invoked(self):
        with patch('subprocess.Popen', side_effect=AssertionError('process')), patch('socket.socket', side_effect=AssertionError('network')):
            sr.replay(self.data)
            with self.assertRaises(sr.Reject): sr.parse_edits(self.script + "\n__import__('socket').socket()\n", 'item_28')

if __name__ == '__main__':
    unittest.main(verbosity=2)
