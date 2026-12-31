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
from test_box_events import SOURCE  # noqa: E402
from test_push_copy import ANOMALY, Pushes  # noqa: E402
from test_story_suite import processes_of  # noqa: E402

BOX_SH = Path(os.environ.get("HARNESS_BOX_SH") or SOURCE.parent / "harness-ui" / "run" / "box.sh")

# A browser check in the queue: what origin holds when it gets the box.
CHECK = ('setsid -f "$BOX_SH" sh -c \'git -C "$AUTOPILOT_REPO" ls-remote origin main > "$SCEN/at_the_check"\' '
         '>"$SCEN/box.out" 2>&1')
COMMIT = 'echo "v = 2" > "$AUTOPILOT_REPO/done.py"; git -C "$AUTOPILOT_REPO" commit -qam finished'
# Another guarded run takes the box and keeps it while $SCEN/busy is there (a minute at most).
TAKE_BOX = r'''touch "$SCEN/busy"
setsid -f flock "$LOCK" sh -c 'i=0; while [ -f "$SCEN/busy" ] && [ $i -lt 600 ]; do /bin/sleep 0.1; i=$((i+1)); done'
while flock -n -s "$LOCK" true; do /bin/sleep 0.1; done'''


@unittest.skipUnless(BOX_SH.is_file(), "the UI track's box.sh is not on this machine")
class TheBox(Pushes):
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

    def test_a_browser_check_that_asks_while_a_push_waits_for_a_guarded_run_goes_after_it(self):
        self.the_push_goes_first("true", CHECK)

    def test_so_does_one_that_was_already_in_the_queue_when_the_push_began_to_wait(self):
        self.the_push_goes_first(CHECK + "; /bin/sleep 1", "true")

    def test_when_the_window_closes_with_the_push_still_waiting_the_box_is_free_at_once(self):
        self.scenario("phase1.sh", "\n".join((
            COMMIT, 'touch "$SANDBOX_AP/flags/push_held"',
            'WAIT=3 "$BOX_SH" true >"$SCEN/open.out" 2>&1; echo "rc $?" >>"$SCEN/open.out"',
            'echo 12 > "$SCEN/hour"',
            'WAIT=30 "$BOX_SH" true >"$SCEN/closed.out" 2>&1; echo "rc $?" >>"$SCEN/closed.out"',
            "finish NOTHING_LEFT")))
        self.scenario("on_sleep_10.sh", '[ -f "$SANDBOX_AP/flags/push_wait" ] && ' + ANOMALY + "; true")
        self.run_autopilot(max_phases=1)
        self.assertIn("rc 75", self.read("open.out"), "the window was open: the push goes first")
        self.assertIn("rc 0", self.read("closed.out"))
        self.assertNotIn("a push waits", self.read("closed.out"))

    def test_a_mark_with_no_runner_or_nothing_to_push_holds_nothing(self):
        (self.ap / "flags" / "push_held").write_text("")
        for commits in (False, True):                   # nothing waits; then a commit and still no runner
            if commits:
                self.commit_file("done.py", "v = 3\n")
            self.assertEqual(self.ap_sh("pushing", "next").returncode, 1)

    def test_status_says_who_holds_the_box_and_who_waits(self):
        name = '{"what": "the full suite", "pid": 4242, "since": "2026-12-31T12:22:00+05:30"}'
        self.scenario("phase1.sh", "\n".join((
            COMMIT, f"printf '%s' '{name}' > \"$LOCK\"", TAKE_BOX,
            'touch "$SANDBOX_AP/flags/push_held"',
            'setsid -f "$BOX_SH" true >"$SCEN/box.out" 2>&1', "/bin/sleep 1",
            '"$SANDBOX_AP/autopilot.sh" status > "$SCEN/status"',
            'rm -f "$SCEN/busy"', "finish NOTHING_LEFT")))
        self.scenario("on_sleep_10.sh", '[ -f "$SANDBOX_AP/flags/push_wait" ] && ' + ANOMALY + "; true")
        self.run_autopilot(max_phases=1)
        line = next((x for x in self.read("status").splitlines() if x.startswith("--- the box: ")), "")
        self.assertEqual(line, "--- the box: held by the full suite (since 12:22) · waiting: "
                               "the push (next in line), 1 browser check(s)")

    def test_status_says_a_free_box(self):
        self.lock.touch()
        self.assertIn("--- the box: free\n", self.ap_sh("status").stdout)


if __name__ == "__main__":
    unittest.main()
