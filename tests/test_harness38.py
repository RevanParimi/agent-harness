"""HARNESS-38: a push that waits for a held box is next in line, before any story suite or browser check.

On 31 Dec 2026, 09:05 to 11:20, an open window had 10 looks and no push: nine found the box held, and only a
story's suite marked the push as waiting. The box's queue for browser checks (harness-ui/run/box.sh, outside
this repository) read no mark at all.

Run: python3 -B -m unittest discover -s /home/coder/project/autopilot/tests
The real autopilot.sh and box.sh run on throwaway repositories, their own tmux socket and their own lock files.
"""
from __future__ import annotations

import os
import signal
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_box_events import SOURCE, TMUX, script  # noqa: E402
from test_push_copy import ANOMALY, Pushes  # noqa: E402
from test_story_suite import processes_of  # noqa: E402

BOX_SH = Path(os.environ.get("HARNESS_BOX_SH") or SOURCE.parent / "harness-ui" / "run" / "box.sh")

# A browser check in the queue: what origin holds when it gets the box.
CHECK = ('setsid -f "$BOX_SH" sh -c \'git -C "$AUTOPILOT_REPO" ls-remote origin main > "$SCEN/at_the_check"\' '
         '>"$SCEN/box.out" 2>&1')
COMMIT = 'echo "v = 2" > "$AUTOPILOT_REPO/done.py"; git -C "$AUTOPILOT_REPO" commit -qam finished'
# Another guarded run takes the box, writes its name into the lock as the guard does, and keeps it while
# $SCEN/busy is there (a minute at most).
TAKE_BOX = r'''touch "$SCEN/busy"
setsid -f flock "$LOCK" sh -c 'printf "{\"what\": \"the full suite\", \"pid\": $$, \"since\": \"2026-12-31T12:22:00+05:30\"}" > "$LOCK"
i=0; while [ -f "$SCEN/busy" ] && [ $i -lt 600 ]; do /bin/sleep 0.1; i=$((i+1)); done'
while flock -n -s "$LOCK" true || ! grep -q 12:22 "$LOCK"; do /bin/sleep 0.1; done'''
MARK = 'touch "$SANDBOX_AP/flags/push_held"'
# The runner only waits to push at the end; the box event lets it end with the push not made.
END_THERE = '[ -f "$SANDBOX_AP/flags/push_wait" ] && ' + ANOMALY + "; true"


class Box(Pushes):
    def setUp(self):
        super().setUp()
        self.lock = self.root / "home" / ".cache" / "stockagent-guarded-suite.lock"
        self.lock.parent.mkdir(parents=True, exist_ok=True)
        self.env.update(LOCK=str(self.lock), PUSH=str(self.ap / "flags" / "push.lock"), BOX_SH=str(BOX_SH),
                        WAIT="60", LET="0")
        self.addCleanup(self.end_what_is_left)          # runs before the sandbox is removed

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

    def read(self, name: str) -> str:
        path = self.scen / name
        return path.read_text() if path.exists() else ""

    def box_said(self) -> str:
        return next((x for x in self.read("status").splitlines() if x.startswith("--- the box: ")), "")


class TheMark(Box):
    """What `pushing next` and `status` say; no box.sh needed."""

    def test_it_counts_only_with_a_runner_commits_that_wait_and_while_it_is_new(self):
        (self.ap / "flags" / "push_held").write_text("")
        self.commit_file("done.py", "v = 3\n")          # commits wait, and there is no runner
        self.assertEqual(self.ap_sh("pushing", "next").returncode, 1)
        self.git("push", "-q", "origin", "main")
        ask = '"$SANDBOX_AP/autopilot.sh" pushing next >>"$SCEN/next"; echo "$? {}" >>"$SCEN/next"'
        self.scenario("phase1.sh", "\n".join((
            MARK, ask.format("nothing waits"), COMMIT, ask.format("a commit waits"),
            'touch -d "2 hours ago" "$SANDBOX_AP/flags/push_held"', ask.format("an old mark"), "finish NOTHING_LEFT")))
        self.scenario("on_sleep_10.sh", END_THERE)
        self.run_autopilot(max_phases=1)
        said = [x for x in self.read("next").splitlines() if x[:1].isdigit()]
        self.assertEqual(said, ["1 nothing waits", "0 a commit waits", "1 an old mark"])
        self.assertIn("waits for the box and goes first", self.read("next"))

    def test_status_says_who_holds_the_box_and_that_the_push_waits(self):
        self.scenario("phase1.sh", "\n".join((
            COMMIT, TAKE_BOX, MARK, '"$SANDBOX_AP/autopilot.sh" status > "$SCEN/status"',
            'rm -f "$SCEN/busy"', "finish NOTHING_LEFT")))
        self.scenario("on_sleep_10.sh", END_THERE)
        self.run_autopilot(max_phases=1)
        self.assertEqual(self.box_said(), "--- the box: held by the full suite (since 12:22) · waiting: "
                                          "the push (next in line)")

    def test_status_says_that_a_storys_suite_waits_for_the_push(self):
        self.scenario("phase1.sh", "\n".join((
            'touch "$SCEN/busy"; mkdir -p "$SANDBOX_AP/runs/suite" "$SANDBOX_AP/flags"',
            'setsid -f flock "$SANDBOX_AP/runs/suite/lock" flock "$PUSH" sh -c \'i=0; '
            'while [ -f "$SCEN/busy" ] && [ $i -lt 600 ]; do /bin/sleep 0.1; i=$((i+1)); done\'',
            'while flock -n -s "$PUSH" true; do /bin/sleep 0.1; done',
            '"$SANDBOX_AP/autopilot.sh" status > "$SCEN/status"', 'rm -f "$SCEN/busy"', "finish NOTHING_LEFT")))
        self.run_autopilot(max_phases=1)
        self.assertEqual(self.box_said(), "--- the box: free · waiting: a story's suite (after the push's)")

    def test_status_does_not_name_a_run_that_has_gone(self):
        self.lock.write_text('{"what": "the full suite", "pid": 999999999, "since": "2026-12-31T12:22:00+05:30"}')
        self.assertIn("--- the box: free\n", self.ap_sh("status").stdout)
        self.scenario("phase1.sh", "\n".join((      # a plain flock writes no name over the old one
            'touch "$SCEN/busy"',
            'setsid -f flock "$LOCK" sh -c \'while [ -f "$SCEN/busy" ]; do /bin/sleep 0.1; done\'',
            'while flock -n -s "$LOCK" true; do /bin/sleep 0.1; done',
            '"$SANDBOX_AP/autopilot.sh" status > "$SCEN/status"', 'rm -f "$SCEN/busy"', "finish NOTHING_LEFT")))
        self.run_autopilot(max_phases=1)
        self.assertEqual(self.box_said(), "--- the box: held by a run that left no name")


@unittest.skipUnless(BOX_SH.is_file(), "the UI track's box.sh is not on this machine")
class ABrowserCheck(Box):
    def the_push_goes_first(self, before: str, while_it_waits: str) -> None:
        """A guarded run holds the box as the phase ends; while the runner only waits to push, it lets go."""
        self.scenario("phase1.sh", "\n".join((COMMIT, TAKE_BOX, before, "finish NOTHING_LEFT")))
        self.scenario("on_sleep_10.sh", '[ -f "$SANDBOX_AP/flags/push_wait" ] && [ ! -e "$SCEN/asked" ] && {\n'
                      f'touch "$SCEN/asked"; {while_it_waits}\n/bin/sleep 1; rm -f "$SCEN/busy"; /bin/sleep 1; }}; true')
        self.run_autopilot(max_phases=1)
        self.wait_for(lambda: "BOX: given back" in self.read("box.out"), "the browser check to end")
        sha = self.git("rev-parse", "main")
        self.assertEqual(self.pushed(), sha, self.runner_log())
        self.assertIn(sha, self.read("at_the_check"), "the check ran before the push\n" + self.read("box.out"))
        self.assertIn("BOX: a push waits and goes first", self.read("box.out"))

    def test_one_that_asks_while_a_push_waits_for_a_guarded_run_goes_after_it(self):
        self.the_push_goes_first("true", CHECK)

    def test_so_does_one_that_was_already_in_the_queue_when_the_push_began_to_wait(self):
        self.the_push_goes_first(CHECK + "; /bin/sleep 1", "true")

    def test_when_the_window_closes_with_the_push_still_waiting_the_box_is_free(self):
        self.scenario("phase1.sh", "\n".join((
            COMMIT, MARK,
            CHECK,                                                  # one that already waits as the window closes
            "/bin/sleep 2", 'cp "$SCEN/box.out" "$SCEN/while_open"',
            'echo 12 > "$SCEN/hour"',
            'i=0; until grep -q "given back" "$SCEN/box.out" || [ $i -ge 100 ]; do /bin/sleep 0.1; i=$((i+1)); done',
            'cp "$SCEN/box.out" "$SCEN/once_closed"',
            'WAIT=30 "$BOX_SH" true >"$SCEN/later.out" 2>&1; echo "rc $?" >>"$SCEN/later.out"',   # and a new one
            "finish NOTHING_LEFT")))
        self.scenario("on_sleep_10.sh", END_THERE)
        self.run_autopilot(max_phases=1)
        self.assertIn("a push waits", self.read("while_open"))
        self.assertNotIn("BOX: yours", self.read("while_open"), "the window was open: the push goes first")
        self.assertIn("BOX: given back, exit 0", self.read("once_closed"))
        self.assertIn("rc 0", self.read("later.out"))
        self.assertNotIn("a push waits", self.read("later.out"))

    def test_one_from_another_tmux_server_waits_too(self):
        # As tmux does: a TMUX of another server makes a plain has-session look there.
        script(self.root / "bin" / "tmux", '#!/bin/sh\ncase "${TMUX:-}" in *another-server*) exit 1 ;; esac\n'
               f'exec {TMUX} -L {self.socket} "$@"\n')
        self.scenario("phase1.sh", "\n".join((
            COMMIT, MARK,
            'TMUX=/tmp/another-server,1,0 WAIT=3 "$BOX_SH" true >"$SCEN/box.out" 2>&1; echo "rc $?" >>"$SCEN/box.out"',
            "finish NOTHING_LEFT")))
        self.scenario("on_sleep_10.sh", END_THERE)
        self.run_autopilot(max_phases=1)
        self.assertIn("a push waits", self.read("box.out"))
        self.assertIn("rc 75", self.read("box.out"))

    def test_it_steps_back_only_so_long(self):
        # PAPER-3's driver reads no mark: a check that stepped back for as long as the mark counts might never run.
        self.env["BACK_S"] = "2"
        self.scenario("phase1.sh", "\n".join((
            COMMIT, MARK, 'WAIT=30 "$BOX_SH" true >"$SCEN/box.out" 2>&1; echo "rc $?" >>"$SCEN/box.out"',
            "finish NOTHING_LEFT")))
        self.scenario("on_sleep_10.sh", END_THERE)
        self.run_autopilot(max_phases=1)
        self.assertIn("a push waits", self.read("box.out"))
        self.assertIn("rc 0", self.read("box.out"))

    def test_status_does_not_count_the_check_that_holds_the_box(self):
        hold = ('touch "$SCEN/busy"\n'
                'setsid -f "$BOX_SH" sh -c \'i=0; while [ -f "$SCEN/busy" ] && [ $i -lt 600 ]; do /bin/sleep 0.1; '
                'i=$((i+1)); done\' >"$SCEN/box.out" 2>&1\n'
                'until grep -q "BOX: yours" "$SCEN/box.out"; do /bin/sleep 0.1; done')
        self.scenario("phase1.sh", "\n".join((
            hold, '"$SANDBOX_AP/autopilot.sh" status > "$SCEN/status"', 'rm -f "$SCEN/busy"', "finish NOTHING_LEFT")))
        self.run_autopilot(max_phases=1)
        self.assertRegex(self.box_said(), r"^--- the box: held by a browser check of the harness screens \(since \d\d:\d\d\)$")

    def test_status_counts_the_checks_that_wait(self):
        self.scenario("phase1.sh", "\n".join((
            COMMIT, TAKE_BOX, CHECK, "/bin/sleep 1", '"$SANDBOX_AP/autopilot.sh" status > "$SCEN/status"',
            'rm -f "$SCEN/busy"', "finish NOTHING_LEFT")))
        self.run_autopilot(max_phases=1)
        self.assertEqual(self.box_said(), "--- the box: held by the full suite (since 12:22) · waiting: "
                                          "1 browser check(s)")


if __name__ == "__main__":
    unittest.main()
