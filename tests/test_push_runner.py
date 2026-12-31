"""The push runner (owner, 1 Jan 2027: "you should not ask any users on these things").

On 31 Dec 2026 a good push was held by a slow proof, the runner ended, and nine commits waited for somebody to
say "start autopilot". What must hold: waiting commits go out with no autopilot runner; outside a window nothing
goes; a held commit is not tested again and again, but its repair goes at once; a commit held twice is one line
in the inbox; the owner can hold the pushes; and the proof has the box to itself.

Run: python3 -B -m unittest discover -s /home/coder/project/autopilot/tests
"""
from __future__ import annotations

import shutil
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import proof  # noqa: E402
from test_box_events import SOURCE  # noqa: E402
from test_push_copy import Pushes  # noqa: E402


class Looks(Pushes):
    def look(self) -> None:
        r = self.ap_sh("_push_look")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)

    def suites(self) -> int:
        path = self.scen / "suite.log"
        return len(path.read_text().splitlines()) if path.exists() else 0

    def suite_ends(self, rc: int) -> None:
        (self.scen / "suite_rc").write_text(str(rc))

    def tries(self, ago: int) -> None:
        """The last try was so long ago."""
        path = self.ap / "flags" / "push_tries"
        sha, n, _ = path.read_text().split()
        path.write_text(f"{sha} {n} {int(time.time()) - ago}\n")

    def says(self) -> str:
        return self.ap_sh("push").stdout


class WaitingCommits(Looks):
    def test_they_go_out_with_no_runner_and_no_session(self):
        new = self.commit_file("done.py", "v = 2\n")
        self.look()
        self.assertEqual(self.pushed(), new, self.runner_log())
        self.assertFalse((self.scen / "count").exists(), "no Claude session was opened")
        self.look()
        self.assertEqual(self.suites(), 1, "nothing waits, nothing runs")

    def test_outside_a_window_nothing_goes_and_nothing_is_said_or_counted(self):
        old = self.pushed()
        self.commit_file("done.py", "v = 2\n")
        (self.scen / "hour").write_text("14")
        for _ in range(3):
            self.look()
        self.assertEqual((self.pushed(), self.suites()), (old, 0))
        self.assertNotIn("push:", self.runner_log())
        self.assertFalse((self.ap / "flags" / "push_tries").exists())
        (self.scen / "hour").write_text("02")
        self.look()
        self.assertNotEqual(self.pushed(), old)

    def test_a_held_push_is_repaired_and_goes_at_once(self):
        old = self.pushed()
        self.commit_file("done.py", "v = 2\n")
        self.suite_ends(1)
        self.look()
        self.look()                                   # the same commit, the same window: not tested again
        self.assertEqual((self.pushed(), self.suites()), (old, 1))
        self.suite_ends(0)
        repaired = self.commit_file("done.py", "v = 3\n")
        self.look()
        self.assertEqual(self.pushed(), repaired, self.runner_log())
        self.assertFalse((self.ap / "flags" / "push_tries").exists())

    def test_the_next_window_tries_again_and_twice_held_is_one_task(self):
        self.commit_file("done.py", "v = 2\n")
        (self.ap / "INBOX.md").write_text("# Owner's inbox\n\n## New\n\n- the owner's line\n\n## Taken\n")
        self.suite_ends(1)
        self.look()
        self.assertNotIn("push runner", (self.ap / "INBOX.md").read_text())
        for _ in range(3):
            self.tries(ago=3 * 3600)
            self.look()
        self.assertEqual(self.suites(), 2)
        new = (self.ap / "INBOX.md").read_text().split("## Taken")[0]
        self.assertEqual(new.count("(push runner) **The push of"), 1)
        self.assertIn("suite failed", new)
        self.assertIn("the owner's line", new)
        self.assertIn("a task is in the inbox", self.says())

    def test_a_suite_that_did_not_run_is_no_failed_try(self):
        self.commit_file("done.py", "v = 2\n")
        self.suite_ends(6)
        self.look()
        self.assertFalse((self.ap / "flags" / "push_tries").exists())
        self.suite_ends(0)
        self.look()
        self.assertEqual(self.pushed(), self.git("rev-parse", "main"))

    def test_a_box_event_holds_it_until_it_is_seen(self):
        old = self.pushed()
        self.commit_file("done.py", "v = 2\n")
        self.line("ANOMALY", text="anon=2600MB")
        self.look()
        self.assertEqual((self.pushed(), self.suites()), (old, 0))
        self.assertIn("held by a box event", self.says())
        self.ap_sh("seen")
        self.look()
        self.assertNotEqual(self.pushed(), old)

    def test_a_runner_pushes_by_itself_so_the_look_leaves_it(self):
        self.commit_file("done.py", "v = 2\n")
        self.scenario("phase1.sh", '"$SANDBOX_AP/autopilot.sh" _push_look; '
                                   'cp "$SCEN/suite.log" "$SCEN/in_phase" 2>/dev/null; commit; '
                                   '"$SANDBOX_AP/autopilot.sh" _push_look; cp "$SCEN/suite.log" "$SCEN/after" ; finish NOTHING_LEFT')
        self.run_autopilot(max_phases=1)
        self.assertEqual((self.scen / "after").read_text().count("ran"), 1, "only the runner's own push ran")


class TheOwnersSwitch(Looks):
    def test_off_holds_and_on_lets_go(self):
        old = self.pushed()
        self.commit_file("done.py", "v = 2\n")
        self.assertIn("1 commit(s) held: pushes are off", self.ap_sh("push", "off").stdout)
        self.look()
        self.assertEqual(self.pushed(), old)
        self.assertIn("go out in this window", self.ap_sh("push", "on").stdout)
        self.look()
        self.assertNotEqual(self.pushed(), old)

    def test_it_says_when_and_status_says_the_same(self):
        self.assertIn("push: nothing waits", self.says())
        self.commit_file("done.py", "v = 2\n")
        (self.scen / "hour").write_text("14")
        self.assertIn("1 commit(s) go out by themselves in the next window", self.says())
        self.assertIn("now: 1 commit(s) go out by themselves in the next window", self.ap_sh("status").stdout)


class TheLoop(Looks):
    def test_push_starts_it_once_and_it_pushes(self):
        shutil.copy2(SOURCE / "pusher.sh", self.ap / "pusher.sh")
        self.assertIn("push runner NOT RUNNING", self.ap_sh("status").stdout)
        new = self.commit_file("done.py", "v = 2\n")
        self.assertEqual(self.ap_sh("push").returncode, 0)
        for _ in range(100):
            if self.pushed() == new:
                break
            time.sleep(0.1)
        self.assertEqual(self.pushed(), new, self.runner_log())
        self.ap_sh("push")
        self.assertEqual(self.runner_log().count("push runner started"), 1)
        self.assertNotIn("push runner NOT RUNNING", self.ap_sh("status").stdout)


class TheProofHoldsTheBox(Looks):
    def test_no_other_run_gets_the_box_during_the_proof_and_the_suite_gets_it_after(self):
        lock = self.root / "home" / ".cache" / "stockagent-guarded-suite.lock"
        free = f'flock -n "{lock}" true && echo free || echo held'
        (self.ap / "proof.py").write_text(
            "import subprocess, sys\n"
            f"subprocess.run(['sh', '-c', {free!r} + ' >> \"$SCEN/box\"'])\n")
        self.scenario("during_suite.sh", f'({free}) >> "$SCEN/box"')
        new = self.commit_file("done.py", "v = 2\n")
        self.look()
        self.assertEqual((self.scen / "box").read_text().split(), ["held", "free"], self.runner_log())
        self.assertEqual(self.pushed(), new)


class AFailedTestIsNamed(unittest.TestCase):
    def names(self, *lines: str) -> list[str]:
        return [m.group(1) for m in map(proof.FAILED.match, lines) if m]

    def test_of_pytest_and_of_node(self):
        self.assertEqual(self.names("FAILED tests/unit/test_x.py::test_y - assert 1 == 2", "1 failed in 2.12s"),
                         ["tests/unit/test_x.py::test_y - assert 1 == 2"])
        self.assertEqual(self.names("✔ one that passes (3ms)", "✖ a phone left on the old version (6012.5ms)",
                                    "✖ failing tests:", "not ok 9 - a screen that shows it", "# duration_ms 861127.1"),
                         ["a phone left on the old version", "a screen that shows it"])


if __name__ == "__main__":
    unittest.main()
