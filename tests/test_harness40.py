"""HARNESS-40: the end of a phase says whether its story is finished, or only out of room.

Run: python3 -B -m unittest discover -s tests -p test_harness40.py

DONE only says that a fresh session can carry on. The runner's end line and `status` add the story and
what the tracker says of it. Invented data only.
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

from test_box_events import SOURCE, Sandbox
from test_decide import bash, function

sys.path.insert(0, str(SOURCE))
import answer  # noqa: E402
import context_budget  # noqa: E402

# STATE's status of the story ─► what the end line adds
ENDINGS = {
    "done": " · FIX-1 finished",
    "review_required": " · FIX-1 built, its fresh review is owed",
    "blocked": " · FIX-1 blocked",
    "in_progress": " · FIX-1 NOT finished (in_progress)",
    "changes_requested": " · FIX-1 NOT finished (changes_requested)",
    "todo": " · FIX-1 NOT finished (todo)",
}
EARLY = " (the story at its start: it named none)"


class Outcome(unittest.TestCase):
    """The runner's own `outcome` and `next_story`, over a tracker of one story."""

    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="outcome-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "runs").mkdir()

    def said(self, status: str, named: str | None = "FIX-1", began: str = "FIX-1", handover: bool = False,
             tracker: str | None = None) -> str:
        state = {"tasks": [{"id": "FIX-1", "status": status}, {"id": "FIX-2", "status": "done"}]}
        (self.root / "STATE.json").write_text(json.dumps(state) if tracker is None else tracker)
        for suffix in (".story", ".handover"):
            (self.root / "runs" / f"r1{suffix}").unlink(missing_ok=True)
        if named is not None:
            (self.root / "runs" / "r1.story").write_text(named)
        if handover:
            (self.root / "runs" / "r1.handover").write_text("200000\n")
        return bash(f"set -u\nREPO={self.root} CFG_TRACKER=STATE.json CFG_STATE_DIR={self.root}\n"
                    + function("next_story") + "\n" + function("outcome") + f'\noutcome r1 "{began}"\n',
                    self.root).rstrip("\n")

    def test_each_status_of_the_story_has_its_ending(self):
        for status, line in ENDINGS.items():
            with self.subTest(status):
                self.assertEqual(self.said(status + "\n" if status == "done" else status), line)

    def test_a_handed_over_phase_says_the_budget_cut_it(self):
        self.assertEqual(self.said("in_progress", handover=True), " · FIX-1 NOT finished: context budget reached")

    def test_the_budget_is_not_blamed_on_a_story_the_phase_did_not_name(self):
        self.assertEqual(self.said("todo", named=None, handover=True), " · FIX-1 NOT finished (todo)" + EARLY)

    def test_a_story_that_got_there_is_not_called_cut(self):
        for status in ("done", "review_required", "blocked"):
            with self.subTest(status):
                self.assertEqual(self.said(status, handover=True), ENDINGS[status])

    def test_the_story_the_phase_names_counts_not_the_one_at_its_start(self):
        self.assertEqual(self.said("in_progress", named="fix-2\n"), " · FIX-2 finished")

    def test_a_phase_that_names_none_is_told_by_its_start_and_says_so(self):
        for named in (None, "", "not a story!", "2027-01-01"):
            with self.subTest(named=named):
                self.assertEqual(self.said("done", named=named), " · FIX-1 finished" + EARLY)

    def test_the_first_id_counts_whatever_stands_beside_it(self):
        for named in ("FIX-1 step 2", "FIX-1, step 1", "`FIX-1`", "fix-1.", "FIX-1 FIX-2", "Story: FIX-1\n"):
            with self.subTest(named=named):
                self.assertEqual(self.said("blocked", named=named), " · FIX-1 blocked")

    def test_a_phase_that_says_it_had_no_story_is_not_given_one(self):
        self.assertEqual(self.said("todo", named="none\n", handover=True), " · no story of its own")

    def test_nothing_known_adds_nothing(self):
        self.assertEqual(self.said("done", named=None, began=""), "")

    def test_a_story_the_tracker_gives_no_status_for_is_said_so(self):
        self.assertEqual(self.said("done", named="GONE-9-W1"), " · GONE-9-W1: STATE gives no status for it")
        self.assertEqual(self.said("done", tracker="not json"), " · FIX-1: STATE gives no status for it")


class Runner(Sandbox):
    STATE = "docs/planning/PI-2026-09/STATE.json"

    def setUp(self):
        super().setUp()
        self.make_repo()
        self.quiet_log()

    def state(self, active: str, **status: str) -> str:
        tasks = [{"id": "OPS-002", "status": "done"}]
        tasks += [{"id": name.replace("_", "-"), "status": value} for name, value in status.items()]
        return f"echo '{json.dumps({'active_task': active, 'tasks': tasks})}' > \"$AUTOPILOT_REPO/{self.STATE}\""

    def test_the_log_and_status_name_the_story_and_the_readers_still_work(self):
        (self.repo / self.STATE).write_text(json.dumps(
            {"active_task": "FIX-1", "tasks": [{"id": "OPS-002", "status": "done"},
                                               {"id": "FIX-1", "status": "todo"}]}))
        named = 'echo {} > "$SANDBOX_AP/runs/$AUTOPILOT_RUN_ID.story"\n'
        # 1: finishes another story than the one it started with, and points STATE at the next
        self.scenario("phase1.sh", self.state("FIX-3", FIX_1="todo", FIX_2="done", FIX_3="todo") + "\n"
                      + named.format("FIX-2") + "finish DONE")
        # 2: hands over and names its story
        self.scenario("phase2.sh", self.state("FIX-3", FIX_3="in_progress") + "\n" + named.format("FIX-3")
                      + 'echo 200000 > "$SANDBOX_AP/runs/$AUTOPILOT_RUN_ID.handover"\nfinish DONE')
        # 3: names nothing: the story STATE named when it started, not the one it points at when it ends
        self.scenario("phase3.sh", self.state("FIX-4", FIX_3="in_progress", FIX_4="done") + "\nfinish DONE")
        # 4: any other last word keeps its line as it was
        self.scenario("phase4.sh", named.format("FIX-3") + "finish NOTHING_LEFT")
        self.run_autopilot(max_phases=4)
        log = self.runner_log()
        self.assertIn("phase 1 ended: DONE · FIX-2 finished\n", log)
        self.assertIn("phase 2 ended: DONE · FIX-3 NOT finished: context budget reached\n", log)
        self.assertIn(f"phase 3 ended: DONE · FIX-3 NOT finished (in_progress){EARLY}\n", log)
        self.assertIn("phase 4 ended: NOTHING_LEFT\n", log)
        status = self.ap_sh("status").stdout
        lines = [line for line in status.splitlines() if re.match(r"\s+\S+-p1: ", line)]
        self.assertEqual(len(lines), 1, status)
        self.assertIn("-p1: DONE · FIX-2 finished", lines[0])
        self.assertRegex(status, r"-p4: NOTHING_LEFT(?! · FIX)")
        # answer.py takes the status word up to the first " · "
        two = "\n".join(["NOT RUNNING"] + [line for line in status.splitlines() if re.match(r"\s+\S+-p2: ", line)])
        self.assertIn("Last ended: phase 2, DONE\n", answer.brief(two, None) + "\n")


class Protocol(unittest.TestCase):
    def test_a_phase_is_told_to_name_its_story(self):
        text = " ".join((SOURCE / "protocol.md").read_text(encoding="utf-8").split())
        self.assertIn("`{RUN_ID}.story` beside the status file", text)
        self.assertIn("`none` if it worked on no story", text)

    def test_the_handover_message_names_the_story_file_too(self):
        self.assertIn("`.story`", context_budget.MESSAGE)


if __name__ == "__main__":
    unittest.main()
