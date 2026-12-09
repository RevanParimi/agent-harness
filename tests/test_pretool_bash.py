"""pretool_bash.py: the PreToolUse hook refuses pgrep -f wait loops (9 Dec 2026)."""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "pretool_bash.py"
spec = importlib.util.spec_from_file_location("pretool_under_test", SRC)
h = importlib.util.module_from_spec(spec)
spec.loader.exec_module(h)


def run(payload) -> str:
    return subprocess.run([sys.executable, "-I", str(SRC)], input=json.dumps(payload),
                          capture_output=True, text=True, timeout=20).stdout


class Hook(unittest.TestCase):
    def test_the_9_dec_loops_are_refused(self):
        for c in ['until ! pgrep -f guarded_suite.py >/dev/null; do sleep 15; done; tail -6 x',
                  'while pgrep -f "behaviour.py run" >/dev/null; do sleep 20; done',
                  'while pgrep -af "[g]uarded" >/dev/null; do sleep 5; done',
                  'cd x && while [ -n "$(pgrep -f job.py)" ]; do sleep 5; done']:
            self.assertIsNotNone(h.decide(c), c)

    def test_other_uses_pass(self):
        for c in ['pgrep -af guarded_suite.py | head', 'while kill -0 $PID 2>/dev/null; do sleep 15; done',
                  'while read l; do echo $l; done < f', 'pgrep -x python', '']:
            self.assertIsNone(h.decide(c), c)

    def test_hook_output_denies_and_explains(self):
        out = json.loads(run({"tool_name": "Bash", "tool_input": {
            "command": "until ! pgrep -f guarded_suite.py; do sleep 15; done"}}))
        self.assertEqual(out["hookSpecificOutput"]["permissionDecision"], "deny")
        self.assertIn("run_in_background", out["hookSpecificOutput"]["permissionDecisionReason"])

    def test_allowed_and_broken_input_print_nothing(self):
        self.assertEqual(run({"tool_name": "Bash", "tool_input": {"command": "ls"}}), "")
        self.assertEqual(run({"tool_name": "Read", "tool_input": {}}), "")
        r = subprocess.run([sys.executable, "-I", str(SRC)], input="not json", capture_output=True,
                           text=True, timeout=20)
        self.assertEqual((r.returncode, r.stdout), (0, ""))


if __name__ == "__main__":
    unittest.main()
