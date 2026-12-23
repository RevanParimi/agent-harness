"""HARNESS-30: less needless waiting (owner's inbox, 23 Dec 2026).

Part 1: commits that hold only documents wait and go out with the next code push, at the latest in the
night's late part of the window or once one is 20 h old, so they no longer run the suite and redeploy the app on their own.
Parts 2 and 3 are rules of protocol.md. Part 4 is tested in StockAgent (tests/unit/test_phase_brief_token1.py).

Run: python3 -B -m unittest discover -s /home/coder/project/autopilot/tests
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_push_copy import Pushes  # noqa: E402

SOURCE = Path(__file__).resolve().parents[1]
HOLD = "of documents only wait for the next code push"


class DocumentsWait(Pushes):
    """The date stub says Thursday the 26th, at $SCEN/hour:30 IST (02:30 by default)."""

    def docs(self, name: str = "docs/note.md", text: str = "x\n") -> str:
        (self.repo / name).parent.mkdir(parents=True, exist_ok=True)
        return self.commit_file(name, text)

    def later(self, after_sleeps: int = 70) -> None:
        """The clock moves to 05:30 while the runner waits (each push_wait round sleeps 30 times)."""
        self.scenario("on_sleep_10.sh", 'echo . >> "$SCEN/naps"; '
                      f'[ "$(wc -l < "$SCEN/naps")" -ge {after_sleeps} ] && echo 05 > "$SCEN/hour"')

    def test_documents_wait_and_go_out_late_the_runner_still_waiting(self):
        before = self.pushed()
        head = self.docs()
        self.scenario("phase1.sh", 'git -C "$AUTOPILOT_REPO" ls-remote origin main >> "$SCEN/at_phase"; finish NOTHING_LEFT')
        self.later()
        self.run_autopilot(max_phases=1)
        log = self.runner_log()
        self.assertIn(before, (self.scen / "at_phase").read_text(), "not pushed before the phase at 02:30")
        self.assertEqual(self.pushed(), head, log)
        self.assertEqual(log.count(HOLD), 1, "said once, not at every round")
        self.assertEqual(self.seen().count("commit "), 1, "one suite run, on the exact commit")
        self.assertIn(f"commit {head}", self.seen())

    def test_documents_that_missed_a_night_go_out_at_any_hour_of_the_next(self):
        self.env["GIT_COMMITTER_DATE"] = f"@{int(self.now) - 21 * 3600} +0000"
        head = self.docs()
        del self.env["GIT_COMMITTER_DATE"]
        self.run_autopilot(max_phases=1)
        self.assertEqual(self.pushed(), head, self.runner_log())
        self.assertNotIn(HOLD, self.runner_log())

    def test_documents_go_out_with_the_next_code_commit(self):
        self.docs("README.md")
        head = self.commit_file("done.py", "v = 2\n")
        self.run_autopilot(max_phases=1)
        self.assertEqual(self.pushed(), head, self.runner_log())
        self.assertNotIn(HOLD, self.runner_log())

    def test_a_markdown_file_the_app_could_read_is_not_a_document(self):
        head = self.docs("core/prompts/system.md")
        self.run_autopilot(max_phases=1)
        self.assertEqual(self.pushed(), head, self.runner_log())
        self.assertNotIn(HOLD, self.runner_log())

    def test_late_in_the_window_documents_go_out_alone(self):
        self.scenario("hour", "05")
        head = self.docs()
        self.run_autopilot(max_phases=1)
        self.assertEqual(self.pushed(), head, self.runner_log())
        self.assertNotIn(HOLD, self.runner_log())


class ProtocolRules(unittest.TestCase):
    """The words every phase is started with (protocol.md, read afresh for each one)."""

    def setUp(self):
        self.text = " ".join((SOURCE / "protocol.md").read_text(encoding="utf-8").split())

    def says(self, *parts: str) -> None:
        for part in parts:
            self.assertIn(part, self.text)

    def test_the_checker_starts_beside_the_suite_and_only_reads(self):
        self.says("Build the packet first, then start the suite and the checker together",
                  "the checker only reads: it runs no test, guard or Python tool",
                  "A fix after the check or the suite means a new suite run")

    def test_no_phase_sits_watching_a_background_run(self):
        self.says("Never sit watching a background run", "`waits_for_run`", '"done_file"', '"look_at"',
                  "end the phase", "You do wait for your own guard and checker, and for a suite you run in the checkout",
                  "a file that is not there yet",
                  "point `active_task` and `next_task` at the next ready story", "resume file",
                  "must not hold the suite lock in the push window",
                  "The phase that takes the story up again removes `waits_for_run` first")

    def test_nothing_else_edits_or_tests_under_a_running_suite(self):
        self.says("stop the running suite before you fix", "after the suite, the checker reads `git diff BASE`")


if __name__ == "__main__":
    unittest.main()
