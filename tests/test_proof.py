"""No fix without a test that proves it (owner, 10 Dec 2026). A throwaway repository."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_box_events import Sandbox

SRC = Path(__file__).resolve().parents[1] / "proof.py"
BUG, GOOD = "def double(x):\n    return x + 2\n", "def double(x):\n    return x * 2\n"
HEAD = "import sys; sys.path.insert(0, '.')\nfrom core.calc import double\n"
CATCHES = HEAD + "def test_double():\n    assert double(5) == 10\n"
BLIND = HEAD + "def test_double():\n    assert double(2) == 4\n"


class Proof(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="proof-test-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        spec = importlib.util.spec_from_file_location("proof_under_test", SRC)
        self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)
        self.repo = self.m.REPO = self.root / "repo"
        self.m.PROOFS, self.m.INBOX = self.root / "proofs", self.root / "INBOX.md"
        self.m.INBOX.write_text("# Inbox\n\n## New\n\n- the owner's line\n\n## Taken\n")
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        python = self.repo / ".stockai/bin/python"
        python.parent.mkdir(parents=True)
        python.write_text(f'#!/bin/sh\nexec /home/coder/project/StockAgent/.stockai/bin/python "$@"\n')
        python.chmod(0o755)
        self.commit("base", {"core/calc.py": BUG, ".gitignore": ".stockai/\n"})
        self.git("tag", "base")

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                       check=True, capture_output=True)

    def commit(self, subject, files):
        for name, text in files.items():
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", subject)

    def check(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = self.m.main(["base..HEAD", *args])
        return rc, out.getvalue()

    def test_a_test_that_fails_without_the_fix_proves_it_and_is_not_run_twice(self):
        self.commit("FIX-1: double doubles", {"core/calc.py": GOOD, "tests/test_calc.py": CATCHES})
        rc, said = self.check()
        self.assertEqual(rc, 0, said)
        self.assertIn("proven  FIX-1: fails without the fix", said)
        self.m.run_tests = lambda *a: self.fail("an unchanged fix is not run again")
        self.commit("docs", {"docs/x.md": "x"})
        self.assertIn("[kept]", self.check()[1])
        trees = subprocess.run(["git", "-C", str(self.repo), "worktree", "list"], capture_output=True, text=True).stdout
        self.assertEqual(len(trees.splitlines()), 1, "no scratch worktree left")

    def test_a_fix_without_a_test_is_held_and_asks_the_next_phase_once(self):
        self.commit("fix: FIX-2 double", {"core/calc.py": GOOD})
        for _ in range(2):
            rc, said = self.check("--inbox")
            self.assertEqual(rc, 7)
            self.assertIn("no test", said)
        new = self.m.INBOX.read_text().split("## Taken")[0]
        self.assertEqual(new.count("FIX-2 is not proven"), 1)
        self.assertIn("the owner's line", new)

    def test_a_test_that_passes_either_way_proves_nothing(self):
        self.commit("FIX-3: double", {"core/calc.py": GOOD, "tests/test_calc.py": BLIND})
        rc, said = self.check()
        self.assertEqual(rc, 7)
        self.assertIn("do not catch the bug", said)

    def test_a_test_that_fails_with_the_fix_is_no_proof(self):
        self.commit("FIX-4: double", {"core/calc.py": BUG + "# tried\n", "tests/test_calc.py": CATCHES})
        rc, said = self.check()
        self.assertEqual(rc, 7)
        self.assertIn("do not pass with the fix", said)

    def test_a_test_added_in_a_later_commit_of_the_same_fix_counts(self):
        self.commit("FIX-5: double", {"core/calc.py": GOOD})
        self.commit("PR-9: something else", {"core/other.py": "x = 1\n"})
        self.commit("FIX-5: the test it lacked", {"tests/test_calc.py": CATCHES})
        self.assertEqual(self.check()[0], 0)

    def test_records_and_other_work_are_not_fixes(self):
        self.commit("FIX-6 done: records", {"docs/x.md": "x"})
        self.commit("PR-7: a feature, which routes what it found as FIX-8", {"core/new.py": "x = 1\n"})
        rc, said = self.check()
        self.assertEqual(rc, 0, said)
        self.assertNotIn("FIX-8", said)

    def test_a_check_that_cannot_look_does_not_open_the_gate(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.m.main(["nowhere..HEAD"]), 7)


class Gate(Sandbox):
    """The runner's push, with the check's answer stubbed: the real script decides, the gate obeys."""

    def push_with(self, code):
        self.make_repo()
        self.quiet_log()
        self.commit()
        (self.ap / "proof.py").write_text(f"import sys\nprint('args', *sys.argv[1:])\nsys.exit({code})\n")
        self.run_autopilot(max_phases=1)

    def test_an_unproven_fix_holds_the_push_before_the_suite_is_spent(self):
        self.push_with(7)
        self.assertEqual(self.unpushed(), 1, self.runner_log())
        self.assertFalse((self.scen / "suite.log").exists())
        head = subprocess.run(["git", "-C", str(self.repo), "rev-parse", "main"], capture_output=True, text=True).stdout.strip()
        self.assertIn(f"args --inbox origin/main..{head}\n", (self.ap / "last_suite.log").read_text())

    def test_proven_fixes_go_out(self):
        self.push_with(0)
        self.assertEqual(self.unpushed(), 0, self.runner_log())


if __name__ == "__main__":
    unittest.main()
