"""The owner's grants clean themselves up (owner, 10 Dec 2026). Throwaway files only."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import tempfile
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "grants.py"
HEAD = "# Rules\n\n## 8. Box\n\n- keep me [done: not section 9]\n\n## 9. Grants\n\nHow it works.\n\n"
TAIL = "\n## 10. After\n\n- also kept [done: x]\n"
STANDING = "- **Rule.** Never print keys. [standing]\n"
OPEN = "- **Bench** (owner, 28 Nov): run it,\n  - after B-62. [until: PR-032]\n"
BOTH = "- **Order.** [until: PR-1, PR-2]\n"
UNKNOWN = "- **Later.** [until: UI-1]\n"
DATED = "- **Paper.** [until: 2026-12-14]\n"
CLOSED = "- **Rerun** \"go ahead\". [done: rerun 11 Dec, receipt FIX-059]\n"
BARE = "- **New words** without a tag.\n"


class Grants(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        spec = importlib.util.spec_from_file_location("grants_under_test", SRC)
        self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)
        self.m.CLAUDE_MD, self.m.ARCHIVE = Path(tmp.name) / "CLAUDE.md", Path(tmp.name) / "archive.md"
        self.state = {"PR-032": "blocked", "PR-1": "done", "PR-2": "todo"}
        self.m.statuses = lambda: self.state
        self.put(STANDING, OPEN, BOTH, UNKNOWN, DATED, CLOSED, BARE)

    def put(self, *bullets):
        self.m.CLAUDE_MD.write_text(HEAD + "".join(bullets) + TAIL)

    def run_(self, *args, rc=0):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(self.m.main(list(args)), rc)
        return out.getvalue()

    def test_only_what_is_finished_moves_word_for_word(self):
        self.run_("tidy")
        self.assertEqual(self.m.CLAUDE_MD.read_text(), HEAD + STANDING + OPEN + BOTH + UNKNOWN + DATED + BARE + TAIL)
        self.assertIn(CLOSED, self.m.ARCHIVE.read_text())
        self.state.update({"PR-032": "done", "PR-2": "done"})
        self.assertIn("2 finished", self.run_("tidy"))
        self.assertEqual(self.m.CLAUDE_MD.read_text(), HEAD + STANDING + UNKNOWN + DATED + BARE + TAIL)
        for words in (OPEN, BOTH, CLOSED):
            self.assertIn(words, self.m.ARCHIVE.read_text())
        self.assertIn("0 finished", self.run_("tidy"))

    def test_a_date_is_open_to_the_end_of_its_day(self):
        self.assertIsNone(self.m.finished(DATED, {}, "2026-12-14"))
        self.assertTrue(self.m.finished(DATED, {}, "2026-12-15"))

    def test_any_doubt_changes_nothing(self):
        before = self.m.CLAUDE_MD.read_text()

        def broken():
            raise RuntimeError("unreadable")
        self.m.statuses = broken
        self.assertIn("nothing changed", self.run_("tidy", rc=1))
        self.assertEqual(self.m.CLAUDE_MD.read_text(), before)
        self.m.CLAUDE_MD.write_text("# no such section\n")
        self.run_("tidy", rc=1)
        self.assertEqual(self.m.CLAUDE_MD.read_text(), "# no such section\n")

    def test_status_names_bullets_that_can_never_clean_up(self):
        self.assertEqual(self.run_("status").strip(),
                         "grants: 1 standing, 4 open; 1 WITHOUT A TAG (they never clean up)")


if __name__ == "__main__":
    unittest.main()
