"""The push runner (owner, 1 Jan 2027: "you should not ask any users on these things").

On 31 Dec 2026 a good push was held by a slow proof, the runner ended, and nine commits waited for somebody to
say "start autopilot". What must hold: waiting commits go out with no autopilot runner; outside a window nothing
goes; a held commit is not tested again and again, but its repair goes at once; a commit held twice is one line
in the inbox; the owner can hold the pushes; and the proof has the box to itself.

Run: python3 -B -m unittest discover -s /home/coder/project/autopilot/tests
"""
from __future__ import annotations

import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import evening  # noqa: E402
import proof  # noqa: E402
from test_box_events import SOURCE  # noqa: E402
from test_push_copy import ANOMALY, Pushes  # noqa: E402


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
        path.write_text(" ".join(path.read_text().split()[:3] + [str(int(time.time()) - ago)]) + "\n")

    def inbox(self) -> str:
        path = self.ap / "INBOX.md"
        return path.read_text().split("## Taken")[0] if path.exists() else ""

    def closed(self) -> None:
        (self.scen / "hour").write_text("14")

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

    def test_the_next_window_tries_again_twice_held_is_one_task_then_once_a_day(self):
        self.commit_file("done.py", "v = 2\n")
        (self.ap / "INBOX.md").write_text("# Owner's inbox\n\n## New\n\n- the owner's line\n\n## Taken\n")
        self.suite_ends(1)
        self.look()
        self.assertNotIn("push runner", self.inbox())
        for _ in range(3):
            self.tries(ago=3 * 3600)
            self.look()
        self.assertEqual(self.suites(), 2)
        self.assertEqual(self.inbox().count("(push runner) **The push of"), 1)
        self.assertIn("suite failed", self.inbox())
        self.assertIn("the owner's line", self.inbox())
        self.assertIn("a task is in the inbox", self.says())
        self.suite_ends(0)                            # the cause lay outside main: nobody has to do anything
        self.tries(ago=21 * 3600)
        self.look()
        self.assertEqual(self.pushed(), self.git("rev-parse", "main"))

    def test_a_record_on_a_red_main_costs_no_suite_and_red_repairs_are_told(self):
        self.commit_file("done.py", "v = 2\n")
        self.suite_ends(1)
        self.look()
        self.commit_file("NOTES.md", "a record\n")
        self.look()
        self.assertEqual(self.suites(), 1)
        self.commit_file("done.py", "v = 3\n")       # new code goes at once, and it is the second hold
        self.look()
        self.assertEqual(self.suites(), 2)
        self.assertEqual(self.inbox().count("was held twice"), 1)

    def test_commits_that_wait_too_long_for_any_reason_are_told_once(self):
        self.commit_file("done.py", "v = 2\n")
        self.closed()
        self.look()
        self.assertEqual(self.inbox(), "")
        (self.ap / "flags" / "push_since").write_text(str(int(time.time()) - 40 * 3600))
        self.git("remote", "set-url", "origin", str(self.root / "gone.git"))
        for _ in range(3):
            self.look()
        self.assertEqual(self.inbox().count("1 commit(s) have waited 40 hours to be pushed"), 1)
        self.assertIn("fetch failed", self.inbox())
        self.assertEqual(self.runner_log().count("fetch failed"), 1)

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

    def test_off_during_the_suite_holds_that_push_and_counts_no_failure(self):
        old = self.pushed()
        self.commit_file("done.py", "v = 2\n")
        self.scenario("during_suite.sh", '"$SANDBOX_AP/autopilot.sh" push off > "$SCEN/said"')
        self.look()
        self.assertEqual((self.pushed(), self.suites()), (old, 1))
        self.assertIn("the test under way ends without a push", (self.scen / "said").read_text())
        self.assertFalse((self.ap / "flags" / "push_tries").exists())

    def test_off_holds_the_autopilot_runners_push_too(self):
        old = self.pushed()
        self.commit_file("done.py", "v = 2\n")
        self.ap_sh("push", "off")
        self.scenario("on_sleep_10.sh", '[ -f "$SANDBOX_AP/flags/push_wait" ] && ' + ANOMALY + "; true")
        self.run_autopilot(max_phases=1)
        self.assertEqual((self.pushed(), self.suites()), (old, 0))

    def test_stop_now_is_not_undone_by_the_next_look(self):
        old = self.pushed()
        self.commit_file("done.py", "v = 2\n")
        self.scenario("during_suite.sh", 'touch "$SCEN/in_suite"; exec /bin/sleep 60')
        look = subprocess.Popen(["bash", str(self.ap / "autopilot.sh"), "_push_look"], env=self.env,
                                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        for _ in range(200):
            if (self.scen / "in_suite").exists():
                break
            time.sleep(0.1)
        self.ap_sh("stop", "now")
        look.wait(timeout=30)
        self.scenario("during_suite.sh", "")
        self.look()
        self.assertEqual((self.pushed(), self.suites()), (old, 1), self.runner_log())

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


    def test_a_copy_in_another_worktree_does_not_take_its_place(self):
        shutil.copy2(SOURCE / "pusher.sh", self.ap / "pusher.sh")
        toml = self.repo / "harness.toml"             # its settings name another folder, as from a worktree
        toml.write_text(toml.read_text().replace(f'state = "{self.ap}"', f'state = "{self.root}/live"'))
        self.git("commit", "-qam", "elsewhere")
        self.ap_sh("page")
        self.assertNotIn("push runner started", self.runner_log())

    def test_the_scheduler_brings_it_back(self):
        asked = []
        with mock.patch.object(evening, "AP", self.ap), \
             mock.patch.object(evening, "command", lambda args, limit, cwd=None: asked.append(args[1:]) or (0, "")):
            evening.keep_pusher()
            self.assertEqual(asked, [], "an older folder has no push runner")
            shutil.copy2(SOURCE / "pusher.sh", self.ap / "pusher.sh")
            evening.keep_pusher()
        self.assertEqual(asked, [["push"]])


class TheProductsOwnWindow(Looks):
    """StockAgent's real mode: push.check, asked in the clean copy."""

    def setUp(self):
        super().setUp()
        toml = self.repo / "harness.toml"
        text = toml.read_text()
        toml.write_text(text[: text.index("[push]")] + '[push]\ncheck = ["sh", "window.sh"]\ndocs_alone_from = "04:45"\n'
                        'hold_story = "OPS-002"\n')
        (self.repo / "window.sh").write_text('echo "$PWD $*" >> "$SCEN/asked"\n'
                                             'cat "$SCEN/window_says" 2>/dev/null || echo "push window: open until 05:45"\n'
                                             'exit "$(cat "$SCEN/window_rc" 2>/dev/null || echo 0)"\n')
        self.git("add", "harness.toml", "window.sh")
        self.git("commit", "-qm", "the product's own window")

    def window(self, rc: int, says: str) -> None:
        (self.scen / "window_rc").write_text(str(rc))
        (self.scen / "window_says").write_text(says + "\n")

    def test_it_pushes_when_open_and_makes_no_copy_when_closed(self):
        self.look()
        self.assertEqual(self.pushed(), self.git("rev-parse", "main"), self.runner_log())
        self.commit_file("done.py", "v = 2\n")
        self.window(1, "push window: closed; opens Fri 12:05")
        self.look()                                   # one copy of the new commit, to ask it
        made = self.copy.stat().st_ino
        for _ in range(3):
            self.look()
        self.assertEqual((self.suites(), self.copy.stat().st_ino), (1, made))
        self.assertIn("in the next window (push window: closed; opens Fri 12:05)", self.says())
        self.window(0, "push window: open until 14:20")
        self.look()
        self.assertEqual(self.pushed(), self.git("rev-parse", "main"), self.runner_log())

    def test_a_broken_window_check_does_not_hold_its_own_repair(self):
        good = (self.repo / "window.sh").read_text()
        self.commit_file("window.sh", "echo 'push window: closed for ever'; exit 1\n")
        self.look()
        repaired = self.commit_file("window.sh", good)
        self.look()
        self.assertEqual(self.pushed(), repaired, self.runner_log())

    def test_a_half_made_copy_is_made_again(self):
        self.look()
        self.window(0, "push window: open until 14:20")      # another window: each has one push
        new = self.commit_file("done.py", "v = 2\n")
        self.git("worktree", "remove", "--force", str(self.copy))
        self.git("worktree", "add", "-q", "--detach", str(self.copy), new)      # cut off: the check says nothing
        (self.copy / "window.sh").unlink()
        self.look()
        self.assertEqual(self.pushed(), new, self.runner_log())

    def test_unreadable_settings_are_told_after_the_36_hours(self):
        self.commit_file("harness.toml", "not = [toml\n")
        self.look()
        (self.ap / "flags" / "push_since").write_text(str(int(time.time()) - 40 * 3600))
        self.look()
        self.assertEqual(self.inbox().count("the settings cannot be read"), 1)

    def test_an_unreadable_main_forgets_nothing(self):
        self.commit_file("done.py", "v = 2\n")
        tries = self.ap / "flags" / "push_tries"
        tries.write_text(f"{self.git('rev-parse', 'HEAD')} 1 1 {int(time.time())}\n")
        self.git("branch", "-m", "main", "other")
        self.look()
        self.assertTrue(tries.exists())

    def test_a_note_can_be_the_repair_so_it_goes_in_the_next_window(self):
        self.commit_file("done.py", "v = 2\n")
        tries = self.ap / "flags" / "push_tries"
        tries.write_text(f"{self.git('rev-parse', 'HEAD')} 2 2 {int(time.time()) - 3 * 3600}\n")
        self.look()
        self.assertEqual(self.suites(), 0, "the same commit: once a day")
        noted = self.commit_file("NOTES.md", "shorter\n")
        self.look()
        self.assertEqual(self.pushed(), noted, self.runner_log())

    def test_a_window_that_closes_during_the_suite_counts_as_a_try(self):
        old = self.pushed()
        self.scenario("during_suite.sh", 'echo 1 > "$SCEN/window_rc"')
        self.look()
        self.window(0, "push window: open until 14:20")
        self.look()
        self.assertEqual((self.pushed(), self.suites()), (old, 1), "no second suite at once")

    def test_a_waiting_push_is_next_in_line_with_only_the_push_runner(self):
        shutil.copy2(SOURCE / "pusher.sh", self.ap / "pusher.sh")
        (self.ap / "flags" / "push_held").write_text("")
        self.assertEqual(self.ap_sh("pushing", "next").returncode, 1, "nobody is there to push")
        self.window(0, "push window: open until 14:20")
        subprocess.run(["tmux", "new-session", "-d", "-s", "pusher", "/bin/sleep 60"], env=self.env, check=True)
        self.assertEqual(self.ap_sh("pushing", "next").returncode, 0)
        self.ap_sh("push", "off")
        self.assertEqual(self.ap_sh("pushing", "next").returncode, 1, "nobody gives way to a push that will not come")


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
