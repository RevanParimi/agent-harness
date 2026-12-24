"""HARNESS-31: a story's full suite runs in a clean copy of its own, detached, so the checkout stays free.

Run: python3 -B -m unittest discover -s /home/coder/project/autopilot/tests

The real autopilot.sh and story-suite.sh run on throwaway repositories (test_box_events.Sandbox, its own tmux
socket). The stand-in for the suite writes down where it ran and waits, when a test says so, until the test
lets it go. It never waits more than a minute, and every test ends what it started.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_box_events import SOURCE, script  # noqa: E402
from test_push_copy import ANOMALY, Pushes  # noqa: E402

# Where it ran and on what; then, while $SCEN/hold is there, it waits to be let go. Its last line is pytest's.
STAND_IN = r'''echo "at $(pwd -P) commit $(git rev-parse HEAD) args $*" >> "$SCEN/story.log"
[ -f "$SCEN/act.sh" ] && . "$SCEN/act.sh"
i=0; while [ -f "$SCEN/hold" ] && [ $i -lt 600 ]; do /bin/sleep 0.1; i=$((i+1)); done
echo "12 passed, 1 skipped in 3.00s"'''


def processes_of(marker: str) -> list[int]:
    """The processes of this test's sandbox: each inherits SANDBOX_AP, which names its folder."""
    found = []
    for entry in Path("/proc").iterdir():
        if entry.name.isdigit() and int(entry.name) != os.getpid():
            try:
                if f"SANDBOX_AP={marker}".encode() in (entry / "environ").read_bytes().split(b"\0"):
                    found.append(int(entry.name))
            except OSError:
                pass
    return found


class Story(Pushes):
    def setUp(self):
        super().setUp()
        if (SOURCE / "story-suite.sh").exists():        # without it each test fails on what it checks
            shutil.copy2(SOURCE / "story-suite.sh", self.ap / "story-suite.sh")
        self.addCleanup(self.end_what_is_left)          # runs before the sandbox is removed
        self.scenario("during_suite.sh", STAND_IN)
        self.story = self.root / "home" / "autopilot-push" / "story" / "StockAgent"
        self.runs = self.ap / "runs" / "suite"

    def end_what_is_left(self):
        for _ in range(50):
            left = processes_of(str(self.ap))
            if not left:
                return
            for pid in left:
                try:
                    os.kill(pid, signal.SIGKILL)
                except OSError:
                    pass
            time.sleep(0.1)

    # --- helpers --------------------------------------------------------------------------------

    def suite(self, *args: str) -> subprocess.CompletedProcess:
        return self.ap_sh("suite", *args)

    def hold(self) -> None:
        (self.scen / "hold").write_text("")

    def release(self) -> None:
        (self.scen / "hold").unlink(missing_ok=True)

    def start(self, commit: str) -> str:
        done = self.suite("start", commit)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn("suite started on ", done.stdout)
        return done.stdout

    def done_file(self, sha: str) -> Path:
        return self.runs / f"{sha}.done"

    def ended(self, sha: str) -> None:
        self.wait_for(self.done_file(sha).exists, "the story's suite to end")

    def ran(self) -> str:
        path = self.scen / "story.log"
        return path.read_text() if path.exists() else ""

    def begun(self, times: int = 1) -> None:
        self.wait_for(lambda: self.ran().count("at ") >= times, "the suite to begin")

    def result(self, commit: str, code: int, *words: str) -> str:
        done = self.suite("result", commit)
        self.assertEqual(done.returncode, code, done.stdout + done.stderr)
        for word in words:
            self.assertIn(word, done.stdout)
        return done.stdout

    def run_to_end(self, sha: str) -> None:
        self.start(sha)
        self.ended(sha)

    def nothing_left(self) -> None:
        self.wait_for(lambda: not processes_of(str(self.ap)), "every process of the run to end", 20)


class OnANamedCommit(Story):
    def test_it_runs_on_that_commit_in_a_folder_of_its_own_through_the_products_command(self):
        first = self.commit_file("done.py", "v = 2\n")
        self.commit_file("done.py", "v = 3\n")
        (self.repo / "done.py").write_text("half\n")
        (self.repo / "half.py").write_text("half\n")
        before = self.the_checkout()
        said = self.start(first)
        self.ended(first)
        self.assertEqual(self.ran(), f"at {self.story.resolve()} commit {first} args scripts/ci/guarded_suite.py "
                                     f"--log {self.repo}/analysis_data/test-guard/guard.log\n")
        self.assertNotEqual(self.story, self.copy)
        self.assertIn(f"suite started on {first} in {self.story}", said)
        self.assertEqual(self.the_checkout(), before)
        self.result(first, 0, f"suite on {first}: passed", "12 passed, 1 skipped in 3.00s")

    def test_the_story_row_is_told_what_to_wait_for(self):
        sha = self.commit_file("done.py", "v = 2\n")
        self.hold()
        said = self.start(sha)
        row = json.loads(said.split("waits_for_run: ", 1)[1].splitlines()[0])
        self.assertEqual(sorted(row), ["done_file", "look_at"])
        self.assertEqual(Path(row["done_file"]), self.done_file(sha))
        self.assertFalse(self.done_file(sha).exists(), "a file that is not there yet")
        self.assertRegex(row["look_at"], r"^\d{4}-\d\d-\d\d \d\d:\d\d$")
        now = subprocess.run(["/bin/date", "+%s"], capture_output=True, text=True).stdout
        later = subprocess.run(["/bin/date", "-d", row["look_at"], "+%s"], env={"TZ": "Asia/Kolkata"},
                               capture_output=True, text=True).stdout
        self.assertGreater(int(later) - int(now), 5700)          # not before the run's own time limit
        self.release()
        self.ended(sha)

    def test_an_earlier_runs_done_file_is_gone_before_the_next_run_starts(self):
        sha = self.commit_file("done.py", "v = 2\n")
        self.run_to_end(sha)
        self.hold()
        self.start(sha)
        self.assertFalse(self.done_file(sha).exists())
        self.result(sha, 3, "still running")                     # and the earlier pass counts no more
        self.release()
        self.ended(sha)

    def test_a_branch_name_is_the_commit_it_names_now(self):
        sha = self.commit_file("done.py", "v = 2\n")
        self.git("branch", "story/X", sha)
        self.assertIn(f"suite started on {sha}", self.start("story/X"))
        self.ended(sha)
        self.result("story/X", 0, sha)
        self.git("checkout", "-q", "story/X")
        self.commit_file("done.py", "v = 3\n")
        self.result("story/X", 1, "no suite run on")


class CountsForThatCommitOnly(Story):
    def test_no_other_commit_takes_the_result(self):
        first = self.commit_file("done.py", "v = 2\n")
        self.run_to_end(first)
        self.result(first, 0)
        self.result(first[:10], 0, first)
        self.result("HEAD~1", 1, "no suite run on")              # the one before
        second = self.commit_file("done.py", "v = 3\n")
        self.result(second, 1, "no suite run on")                # the one after
        self.git("reset", "-q", "--hard", first)
        self.git("commit", "-q", "--amend", "-m", "the same files, another commit")
        self.result("HEAD", 1, "no suite run on")

    def test_a_record_that_names_another_commit_is_no_pass(self):
        first = self.commit_file("done.py", "v = 2\n")
        self.run_to_end(first)
        second = self.commit_file("done.py", "v = 3\n")
        shutil.copy(self.runs / f"{first}.result", self.runs / f"{second}.result")
        self.result(second, 1, "does not name", "not a pass")


class TheCheckoutStaysFree(Story):
    def test_the_work_there_goes_on_while_it_runs(self):
        sha = self.commit_file("done.py", "v = 2\n")
        self.hold()
        self.start(sha)                                          # came back while the suite still runs
        self.begun()
        self.result(sha, 3, "still running")
        later = self.commit_file("done.py", "v = 3\n")           # the next phase commits,
        self.git("checkout", "-q", "-b", "story/Y")              # changes branch
        (self.repo / "done.py").write_text("half\n")             # and leaves a file unfinished
        self.assertFalse(self.done_file(sha).exists())
        before = self.the_checkout()
        self.release()
        self.ended(sha)
        self.assertEqual(self.the_checkout(), before)
        self.result(sha, 0)
        self.result(later, 1, "no suite run on")

    def test_it_is_not_the_folder_the_push_uses_and_neither_touches_the_other(self):
        pushed = self.commit_file("done.py", "v = 2\n")
        self.run_autopilot(max_phases=1)                         # a push made the push's copy
        self.assertEqual(self.pushed(), pushed, self.runner_log())
        (self.copy / "of_the_push").write_text("x")
        sha = self.commit_file("done.py", "v = 3\n")
        self.run_to_end(sha)
        self.assertTrue((self.copy / "of_the_push").exists())
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=self.copy), pushed)
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=self.story), sha)
        (self.story / "of_the_story").write_text("x")
        (self.scen / "during_suite.sh").write_text("true\n")     # the push's own suite
        (self.scen / "count").unlink()
        self.run_autopilot(max_phases=1)
        self.assertEqual(self.pushed(), sha, self.runner_log())
        self.assertTrue((self.story / "of_the_story").exists())
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=self.story), sha)

    def test_a_second_run_is_refused_and_touches_nothing(self):
        first = self.commit_file("done.py", "v = 2\n")
        second = self.commit_file("done.py", "v = 3\n")
        self.hold()
        self.start(first)
        self.begun()
        record = (self.runs / f"{first}.result").read_text()
        for commit in (second, first):
            with self.subTest(commit=commit[:7]):
                refused = self.suite("start", commit)
                self.assertEqual(refused.returncode, 1, refused.stdout)
                self.assertIn(f"one is already running, on {first[:7]}", refused.stdout)
        self.assertEqual(self.git("rev-parse", "HEAD", cwd=self.story), first)
        self.assertEqual((self.runs / f"{first}.result").read_text(), record)
        self.assertEqual(self.ran().count("at "), 1)
        self.release()
        self.ended(first)
        self.result(first, 0)


class NeverAPass(Story):
    def setUp(self):
        super().setUp()
        self.sha = self.commit_file("done.py", "v = 2\n")

    def fails(self, *words: str) -> str:
        self.run_to_end(self.sha)
        out = self.result(self.sha, 1, "NOT a pass", *words)
        self.nothing_left()
        return out

    def test_a_red_suite(self):
        self.scenario("suite_rc", "1")
        self.fails("the suite failed (exit 1)")

    def test_a_suite_the_guard_refused_is_said_at_the_start(self):
        self.scenario("suite_rc", "6")          # another guarded run holds the box: no phase should hand over to it
        refused = self.suite("start", self.sha)
        self.assertEqual(refused.returncode, 1, refused.stdout + refused.stderr)
        self.assertIn("suite not started: it did not run: another guarded run held the box", refused.stdout)
        self.assertNotIn("waits_for_run", refused.stdout)
        self.result(self.sha, 1, "NOT a pass")

    def test_the_times_in_a_record_are_the_products_whatever_the_session_calls_its_zone(self):
        self.env["TZ"] = "IST"                  # as a Claude session here has it: not a zone, so date gives UTC
        self.run_to_end(self.sha)
        said = self.result(self.sha, 0)
        times = re.search(r"started (\S+ \S+), ended (\S+ \S+) IST", said)
        self.assertIsNotNone(times, said)
        started, ended = (datetime.strptime(t, "%Y-%m-%d %H:%M") for t in times.groups())
        self.assertLess(abs((ended - started).total_seconds()), 180, said)

    def test_a_lock_that_cannot_be_written_starts_nothing(self):
        self.runs.mkdir(parents=True)
        (self.runs / "lock").symlink_to("/dev/full")
        refused = self.suite("start", self.sha)
        self.assertEqual(refused.returncode, 1, refused.stdout + refused.stderr)
        self.assertIn("cannot be written (full disk?)", refused.stdout)
        self.assertEqual(self.ran(), "")

    def test_only_the_runs_leader_killed_holds_the_lock_until_the_suite_is_ended(self):
        self.hold()
        self.start(self.sha)
        self.begun()
        leaders = [p for p in processes_of(str(self.ap))
                   if b"story-suite.sh\0_run" in Path(f"/proc/{p}/cmdline").read_bytes()]
        os.kill(min(leaders), signal.SIGKILL)
        time.sleep(0.3)
        self.result(self.sha, 3, "still running")               # the suite holds the lock: nobody replaces its copy
        self.assertIn("one is already running", self.suite("start", self.sha).stdout)
        self.assertEqual(self.suite("stop").returncode, 0)
        self.nothing_left()
        self.result(self.sha, 1, "cut off", "NOT a pass")

    def test_proof_runs_no_tests_beside_it(self):
        self.hold()
        self.start(self.sha)
        refused = self.ap_sh("proof")
        self.assertEqual(refused.returncode, 6, refused.stdout + refused.stderr)
        self.assertIn("proof not run: a suite is running on the box", refused.stdout)
        self.release()
        self.ended(self.sha)

    def test_a_suite_that_was_killed(self):
        self.scenario("act.sh", "kill -9 $$")
        self.fails("exit 137")

    def test_a_run_that_is_stopped(self):
        self.hold()
        self.start(self.sha)
        self.begun()
        stopped = self.suite("stop")
        self.assertEqual(stopped.returncode, 0, stopped.stdout + stopped.stderr)
        self.assertIn("NOT a pass: stopped before it ended", stopped.stdout)     # as its record says
        self.ended(self.sha)
        self.result(self.sha, 1, "NOT a pass", "stopped before it ended")
        self.nothing_left()
        self.assertIn("no story suite is running", self.suite("stop").stdout)

    def test_a_suite_that_ends_well_after_being_told_to_stop_is_still_no_pass(self):
        self.scenario("act.sh", "trap 'exit 0' TERM")
        self.hold()
        self.start(self.sha)
        self.begun()
        self.suite("stop")
        self.ended(self.sha)
        self.result(self.sha, 1, "stopped before it ended")

    def test_a_whole_run_that_is_killed_leaves_no_verdict(self):
        self.hold()
        self.start(self.sha)
        self.begun()
        for pid in processes_of(str(self.ap)):
            os.kill(pid, signal.SIGKILL)
        self.nothing_left()
        self.assertFalse(self.done_file(self.sha).exists())      # `look_at` brings the story back
        self.result(self.sha, 1, "cut off before it wrote a verdict", "NOT a pass")
        self.assertIn("cut off, no verdict", self.suite("status").stdout)
        self.release()
        self.run_to_end(self.sha)                                # and nothing of it holds the next run
        self.result(self.sha, 0)

    def test_a_disk_that_is_full_when_the_verdict_is_written(self):
        self.scenario("act.sh", f'ln -s /dev/full "{self.runs}/{self.sha}.result.part"')
        self.run_to_end(self.sha)
        self.result(self.sha, 1, "cut off before it wrote a verdict", "full disk")
        log = (self.runs / f"{self.sha}.log").read_text()
        self.assertIn("No space left on device", log)
        self.assertIn("counts as not passed", log)

    def test_a_disk_that_is_full_at_the_start(self):
        self.runs.mkdir(parents=True)
        (self.runs / f"{self.sha}.result.part").symlink_to("/dev/full")
        refused = self.suite("start", self.sha)
        self.assertEqual(refused.returncode, 1, refused.stdout + refused.stderr)
        self.assertIn("cannot be written (full disk?)", refused.stdout)
        self.assertEqual(self.ran(), "")
        self.result(self.sha, 1, "no suite run on")

    def test_a_copy_whose_commit_is_gone(self):
        self.scenario("act.sh", "git checkout -q HEAD~1")
        self.fails(f"the copy no longer holds commit {self.sha[:7]}")

    def test_a_copy_that_was_changed_during_the_run(self):
        self.scenario("act.sh", "echo other > done.py")
        self.fails("the copy no longer holds commit")

    def test_a_copy_that_was_removed_during_the_run(self):
        self.scenario("act.sh", 'd=$(pwd -P); cd / && rm -rf "$d"; cd /')
        self.run_to_end(self.sha)
        self.result(self.sha, 1, "the copy no longer holds commit")

    def test_a_commit_that_is_not_in_the_repository(self):
        for name in ("0" * 40, "story/never"):
            refused = self.suite("start", name)
            self.assertEqual(refused.returncode, 2, refused.stdout)
            self.assertIn(f"there is no commit '{name}'", refused.stdout)
        self.assertEqual(self.ran(), "")
        self.git("checkout", "-q", "-b", "story/gone")
        gone = self.commit_file("done.py", "v = 9\n")
        self.run_to_end(gone)
        self.result(gone, 0)
        self.git("checkout", "-q", "main")
        self.git("branch", "-q", "-D", "story/gone")
        self.git("worktree", "remove", "--force", str(self.story))
        self.git("reflog", "expire", "--expire=now", "--all")
        self.git("gc", "-q", "--prune=now")
        self.result(gone, 2, "there is no commit", "gone")

    def test_a_box_event_during_the_run(self):
        self.scenario("act.sh", ANOMALY)
        self.fails("the box restarted or ran short of memory")

    def test_a_box_event_nobody_has_seen_starts_nothing(self):
        self.line("ANOMALY", text="anon=2600MB")
        refused = self.suite("start", self.sha)
        self.assertEqual(refused.returncode, 1, refused.stdout)
        self.assertIn("suite not started: ", refused.stdout)
        self.assertEqual(self.ran(), "")

    def test_a_commit_without_the_products_settings_starts_nothing(self):
        self.git("rm", "-q", "harness.toml")
        self.git("commit", "-q", "-m", "no settings")
        bare = self.git("rev-parse", "HEAD")
        self.git("reset", "-q", "--hard", self.sha)
        refused = self.suite("start", bare)
        self.assertEqual(refused.returncode, 1, refused.stdout)
        self.assertIn("harness.toml is not committed", refused.stdout)
        self.assertEqual(self.ran(), "")

    def test_a_copy_that_cannot_be_made_starts_nothing(self):
        subprocess.run(["git", "init", "-q", str(self.story)], env=self.env, check=True)
        refused = self.suite("start", self.sha)
        self.assertEqual(refused.returncode, 1, refused.stdout)
        self.assertIn("the clean copy could not be made (", refused.stdout)
        self.assertIn("is a repository of its own", refused.stdout)
        self.assertEqual(self.ran(), "")
        self.result(self.sha, 1, "no suite run on")


class BesideTheRunner(Story):
    def test_the_next_phase_works_in_the_checkout_while_it_runs(self):
        sha = self.commit_file("done.py", "v = 2\n")
        self.git("push", "-q", "origin", "main")
        self.hold()
        self.scenario("phase1.sh", f'"$SANDBOX_AP/autopilot.sh" suite start {sha} > "$SCEN/started"; finish DONE')
        self.scenario("phase2.sh", '\n'.join((
            f'"$SANDBOX_AP/autopilot.sh" suite result {sha} > "$SCEN/midway"; echo "rc $?" >> "$SCEN/midway"',
            'echo half > "$AUTOPILOT_REPO/half.py"; git -C "$AUTOPILOT_REPO" commit -q --allow-empty -m next',
            'rm -f "$SCEN/hold"',
            f'i=0; while [ ! -e "$SANDBOX_AP/runs/suite/{sha}.done" ] && [ $i -lt 600 ]; do /bin/sleep 0.1; i=$((i+1)); done',
            'finish NOTHING_LEFT')))
        self.run_autopilot(max_phases=3)
        midway = (self.scen / "midway").read_text()
        self.assertIn("still running", midway)                   # phase 1's window was gone, its run was not
        self.assertIn("rc 3", midway)
        self.result(sha, 0)
        prompts = [(self.ap / "runs" / f"{i}.prompt").read_text() for i in sorted(self.run_ids(), key=lambda i: i.split("-p")[-1])]
        self.assertNotIn("A story suite is running", prompts[0])
        self.assertIn("# A story suite is running", prompts[1])
        self.assertIn(f"running on {sha[:7]}", prompts[1])
        self.assertIn("no test, proof", prompts[1])

    def test_the_push_waits_for_it_and_then_goes(self):
        finished = self.commit_file("done.py", "v = 2\n")
        self.hold()
        self.start(finished)
        self.begun()
        self.scenario("phase1.sh", 'cp "$SANDBOX_AP/autopilot.log" "$SCEN/between"; finish NOTHING_LEFT')
        self.scenario("on_sleep_10.sh", '[ -f "$SANDBOX_AP/flags/push_wait" ] && { git -C "$AUTOPILOT_REPO" '
                      'ls-remote origin main > "$SCEN/while_waiting"; rm -f "$SCEN/hold"; }; true')
        self.run_autopilot(max_phases=1)
        between = (self.scen / "between").read_text()
        self.assertIn("push: 1 commit(s) wait: a story's suite holds the box", between)
        self.assertNotIn("push: full suite", between)
        self.assertNotIn(finished, (self.scen / "while_waiting").read_text())
        self.assertEqual(self.pushed(), finished, self.runner_log())
        self.assertLessEqual(self.runner_log().count("wait: a story's suite"), 2)   # once a phase, once at the end

    def test_a_push_that_waited_goes_before_the_next_story_suite(self):
        sha = self.commit_file("done.py", "v = 2\n")
        self.git("push", "-q", "origin", "main")
        self.scenario("phase1.sh", '\n'.join((
            'commit',                                            # waits to be pushed,
            'touch "$SANDBOX_AP/flags/push_held"',               # and maybe_push once found the box taken
            f'"$SANDBOX_AP/autopilot.sh" suite start {sha} > "$SCEN/refused"; echo "rc $?" >> "$SCEN/refused"',
            'finish NOTHING_LEFT')))
        self.run_autopilot(max_phases=1)
        refused = (self.scen / "refused").read_text()
        self.assertIn("suite not started: ", refused)
        self.assertIn("pushes them between phases", refused)
        self.assertIn("rc 1", refused)
        self.assertFalse((self.ap / "flags/push_held").exists(), "the next push attempt clears it")

    def test_outside_the_window_nothing_is_refused_for_a_push(self):
        sha = self.commit_file("done.py", "v = 2\n")
        self.git("push", "-q", "origin", "main")
        self.scenario("hour", "12")
        self.scenario("phase1.sh", '\n'.join((
            'commit; touch "$SANDBOX_AP/flags/push_held"',
            f'"$SANDBOX_AP/autopilot.sh" suite start {sha} > "$SCEN/started"; echo "rc $?" >> "$SCEN/started"',
            'finish NOTHING_LEFT')))
        self.scenario("on_sleep_10.sh", '[ -f "$SANDBOX_AP/flags/push_wait" ] && ' + ANOMALY + "; true")
        self.run_autopilot(max_phases=1)
        started = (self.scen / "started").read_text()
        self.assertIn("suite started on ", started)
        self.assertIn("rc 0", started)

    def test_with_no_runner_nothing_is_refused_for_a_push(self):
        sha = self.commit_file("done.py", "v = 2\n")
        (self.ap / "flags/push_held").write_text("")
        self.run_to_end(sha)                                     # no runner: nobody would push first
        self.result(sha, 0)

    def test_stop_now_ends_it_too(self):
        sha = self.commit_file("done.py", "v = 2\n")
        self.hold()
        self.start(sha)
        self.begun()
        done = self.ap_sh("stop", "now")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.ended(sha)
        self.result(sha, 1, "stopped before it ended")
        self.nothing_left()

    def test_status_says_what_runs_and_what_ran_last(self):
        sha = self.commit_file("done.py", "v = 2\n")
        self.assertNotIn("story suite", self.ap_sh("status").stdout)
        self.hold()
        self.start(sha)
        self.assertIn(f"--- story suite: running on {sha[:7]} since ", self.ap_sh("status").stdout)
        self.release()
        self.ended(sha)
        self.nothing_left()
        self.assertIn(f"--- story suite: none running; last: passed on {sha[:7]}", self.ap_sh("status").stdout)


class StatusListsSessions(Story):
    """HARNESS-33: `status`, and so the status page, shows what sessions.py says, and stands without it."""

    def test_the_list_is_part_of_status_and_gets_the_runners_folders(self):
        (self.ap / "sessions.py").write_text(
            "import sys\nprint('--- Claude sessions on this box: 1'); print(' '.join(sys.argv[1:]))\n")
        out = self.ap_sh("status")
        self.assertIn("--- Claude sessions on this box: 1", out.stdout)
        self.assertIn("--state-dir ", out.stdout)
        self.assertIn("--- box", out.stdout)

    def test_a_list_that_fails_is_said_and_the_rest_of_status_shows(self):
        (self.ap / "sessions.py").write_text("raise SystemExit(3)\n")
        out = self.ap_sh("status")
        self.assertIn("--- Claude sessions on this box: UNREADABLE", out.stdout)
        self.assertIn("--- box", out.stdout)


class TheHandOver(unittest.TestCase):
    """A story's suite runs on its own, so it delays no phase's hand-over (context_budget.py)."""

    def step(self, environ: bytes, argv: list[str]) -> str | None:
        import tempfile
        sys.path.insert(0, str(SOURCE))
        import context_budget
        with tempfile.TemporaryDirectory(prefix="h31-") as folder:
            entry = Path(folder) / "7"
            entry.mkdir()
            (entry / "cmdline").write_bytes(b"\0".join(a.encode() for a in argv) + b"\0")
            (entry / "environ").write_bytes(environ)
            return context_budget.running_step(Path(folder))

    def test_only_a_suite_in_the_checkout_is_waited_for(self):
        guard = ["python", "scripts/ci/guarded_suite.py"]
        self.assertEqual(self.step(b"HOME=/x\0", guard), "the guarded suite")
        self.assertIsNone(self.step(b"HOME=/x\0AUTOPILOT_DETACHED_RUN=1\0", guard))
        self.assertIsNone(self.step(b"AUTOPILOT_DETACHED_RUN=1\0", ["git", "commit", "-m", "a test's own repository"]))
        self.assertEqual(self.step(b"HOME=/x\0", ["git", "commit", "-m", "x"]), "git commit")


class ProtocolRules(unittest.TestCase):
    """The phases' instructions say how to use it."""

    def setUp(self):
        self.text = " ".join((SOURCE / "protocol.md").read_text().split())

    def says(self, *parts: str) -> None:
        for part in parts:
            self.assertIn(part, self.text)

    def test_how_a_phase_runs_a_storys_suite(self):
        self.says("`autopilot.sh suite start <commit>`", "`waits_for_run`", "`autopilot.sh suite result <commit>`",
                  "exits 0 only for a pass on exactly that commit", "`autopilot.sh suite stop`",
                  "before you start it", "no test, no proof, no packet", "install no package",
                  "If main's code moved", "merge main into the story branch and run on that commit")


if __name__ == "__main__":
    unittest.main()
