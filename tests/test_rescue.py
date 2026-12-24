"""rescue.py: a phase's stale wait loops and the box's orphaned pollers (owner, 9 Dec 2026).

Run: python3 -B -m unittest discover -s /home/coder/project/autopilot/tests -p 'test_rescue.py'

A made-up process table only; nothing is signalled (end() is replaced).
"""
from __future__ import annotations

import importlib.util
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "rescue.py"
spec = importlib.util.spec_from_file_location("rescue_under_test", SRC)
r = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r)

SNAP = "/bin/bash -c source /home/coder/.claude-b/shell-snapshots/snapshot-bash-1.sh 2>/dev/null || true && eval '{}' < /dev/null && pwd -P >| /tmp/x"
PROMPT = "Run the full suite only through scripts/ci/guarded_suite.py ... behaviour.py run"


# The wait of 17 Dec 2026 (phase 1217-1733-p9): the bench driver runs in its own tmux server.
BENCH_WAIT = SNAP.format('n=$(wc -l < results.jsonl); while [ "$(wc -l < results.jsonl)" = "$n" ] && '
                         'tmux -L replay has-session -t =bench-driver 2>/dev/null; do sleep 60; done')
BENCH_SERVER = "tmux -L replay new-session -d -s bench-driver python3 -I bench_run.py next --max 5"


def proc(ppid, age_min, text):
    return {"ppid": ppid, "age": age_min * 60, "argv": text.split(" "), "text": text}


def table(extra=None):
    """10 pane shell -> 11 claude (its prompt names guarded_suite.py) -> background shells."""
    t = {10: proc(1, 300, "bash runs/1209-1356-p3.sh"),
         11: proc(10, 300, "/home/coder/.local/bin/claude --remote-control x --append-system-prompt " + PROMPT)}
    t.update(extra or {})
    return t


WAIT_SUITE = SNAP.format('until ! pgrep -f guarded_suite.py >/dev/null; do sleep 15; done; tail -6 suite.log')
WAIT_BEH = SNAP.format('while pgrep -f "behaviour.py run" >/dev/null; do sleep 20; done')


class Rescue(unittest.TestCase):
    def setUp(self):
        self.ended = []
        r.end = lambda procs, pid: self.ended.append(pid)

    def test_the_9_dec_waiters_are_stale_once_the_suite_is_gone(self):
        t = table({20: proc(11, 160, WAIT_SUITE), 21: proc(20, 0, "sleep 15"),
                  30: proc(11, 180, WAIT_BEH), 31: proc(30, 0, "sleep 20")})
        self.assertEqual(r.main(["--root", "10", "--kill"], t), 0)
        self.assertEqual(sorted(self.ended), [20, 30])

    def test_a_wait_on_a_suite_that_still_runs_is_left_alone(self):
        t = table({20: proc(11, 160, WAIT_SUITE), 21: proc(20, 0, "sleep 15"),
                  40: proc(11, 20, SNAP.format("python scripts/ci/guarded_suite.py")),
                  41: proc(40, 20, ".stockai/bin/python scripts/ci/guarded_suite.py")})
        self.assertEqual(r.main(["--root", "10", "--kill"], t), 1)
        self.assertEqual(self.ended, [])

    def test_another_waiter_on_the_same_pattern_does_not_count_as_the_job(self):
        t = table({20: proc(11, 160, WAIT_SUITE), 22: proc(11, 150, WAIT_SUITE)})
        r.main(["--root", "10", "--kill"], t)
        self.assertEqual(sorted(self.ended), [20, 22])

    def test_a_young_waiter_is_left_alone(self):
        t = table({20: proc(11, 3, WAIT_SUITE)})
        self.assertEqual(r.main(["--root", "10", "--kill"], t), 1)

    def test_a_shell_running_real_work_is_never_ended(self):
        t = table({20: proc(11, 300, SNAP.format("pgrep -f nothing_runs; python long_job.py")),
                  21: proc(20, 299, "python long_job.py")})
        self.assertEqual(r.main(["--root", "10", "--kill"], t), 1)
        self.assertEqual(r.main(["--root", "10", "--busy"], t), 0)

    def test_an_orphaned_poller_of_a_dead_session_is_ended_after_three_hours(self):
        poll = SNAP.format('(while sleep 5; do echo x; done) > mon.log 2>&1 & MON=$!')
        t = table({50: proc(1, 255, poll), 51: proc(50, 0, "sleep 5"),
                  60: proc(1, 30, poll), 61: proc(60, 0, "sleep 5"),
                  70: proc(1, 600, SNAP.format("nohup python bench.py")), 71: proc(70, 600, "python bench.py")})
        self.assertEqual(r.main(["--root", "10", "--kill"], t), 0)
        self.assertEqual(self.ended, [50])

    def test_a_shell_outside_claude_is_not_the_phases(self):
        t = table({80: proc(10, 300, WAIT_SUITE)})       # under the pane, not under Claude
        self.assertEqual(r.shells(t, 10), [])

    def test_patterns_read_every_quoting(self):
        self.assertEqual(r.patterns('while pgrep -f "a b" >/dev/null'), ["a b"])
        self.assertEqual(r.patterns("eval 'while pgrep -af '\"'\"'x.py'\"'\"'; do'"), ["x.py"])
        self.assertEqual(r.patterns("until ! pgrep -f guarded_suite.py >/dev/null"), ["guarded_suite.py"])
        self.assertEqual(r.patterns("pgrep -x python"), [])

    def test_list_says_age_and_command(self):
        t = table({20: proc(11, 163, WAIT_SUITE)})
        self.assertEqual(r.main(["--root", "10", "--list"], t), 0)

    def test_without_root_it_refuses(self):
        self.assertEqual(r.main([], {}), 2)



class OutsideWork(unittest.TestCase):
    """HARNESS-19: the phase waits on work that is not a child of its pane."""

    def waiting(self, extra):
        return table({20: proc(11, 40, BENCH_WAIT), 21: proc(20, 0, "sleep 60"), **extra})

    def waits(self, procs):
        return r.main(["--root", "10", "--waits"], procs)

    def test_the_17_dec_wait_on_the_bench_driver_is_a_wait_on_live_work(self):
        t = self.waiting({900: proc(1, 90, BENCH_SERVER),
                          901: proc(900, 90, "python3 -I bench_run.py next --max 5")})
        self.assertEqual(r.main(["--root", "10", "--busy"], t), 1, "the pane's own shells only sleep")
        self.assertEqual(self.waits(t), 0)

    def test_a_replay_driver_counts_too(self):
        self.assertEqual(self.waits(self.waiting(
            {901: proc(1, 90, "/usr/bin/python3 -I /home/coder/project/autopilot/replay.py run")})), 0)

    def test_with_nothing_running_anywhere_it_is_not_waiting_on_anything(self):
        self.assertEqual(self.waits(self.waiting({})), 1)
        # an idle server, a text that only names the driver and a driver's tests are no driver
        self.assertEqual(self.waits(self.waiting(
            {900: proc(1, 90, BENCH_SERVER), 902: proc(1, 1, "grep -n x bench_run.py"),
             903: proc(1, 1, "python3 -m unittest tests/test_bench_run.py")})), 1)

    def test_a_phase_with_no_background_shell_is_not_woken_by_a_driver(self):
        self.assertEqual(self.waits(table({901: proc(1, 90, "python3 -I bench_run.py next")})), 1)

    def test_a_pgrep_wait_on_another_sessions_job_is_a_wait_on_live_work(self):
        job = proc(1, 5, "python3 scripts/ci/guarded_suite.py")
        t = table({20: proc(11, 40, WAIT_SUITE), 21: proc(20, 0, "sleep 15"), 700: job})
        self.assertEqual(self.waits(t), 0)
        del t[700]
        self.assertEqual(self.waits(t), 1)

    def test_a_loop_on_something_else_is_not_held_by_a_bench_that_happens_to_run(self):
        other = SNAP.format("until [ -f /tmp/x/done ]; do sleep 30; done")
        t = table({20: proc(11, 40, other), 21: proc(20, 0, "sleep 30"),
                   901: proc(1, 90, "python3 -I bench_run.py next --max 5")})
        self.assertEqual(self.waits(t), 1)

    def test_a_tmux_servers_old_command_line_is_not_the_job(self):
        wait = SNAP.format("while pgrep -f bench_run.py >/dev/null; do sleep 60; done")
        self.assertEqual(self.waits(table({20: proc(11, 40, wait), 900: proc(1, 90, BENCH_SERVER)})), 1)

    def test_a_pattern_that_cannot_be_read_holds_nothing(self):
        wait = SNAP.format("while pgrep -f 'job[' >/dev/null; do sleep 60; done")
        t = table({20: proc(11, 40, wait), 700: proc(1, 5, "python3 long_job.py")})
        self.assertEqual(self.waits(t), 1)
        self.assertEqual(r.main(["--root", "10", "--kill"], t), 1, "rescue still leaves what it cannot judge")

    def test_a_wait_on_the_pid_of_another_sessions_job_is_a_wait_on_live_work(self):
        for loop in ("while kill -0 700 2>/dev/null; do sleep 30; done", "tail --pid=700 -f /dev/null"):
            with self.subTest(loop):
                t = table({20: proc(11, 40, SNAP.format(loop)), 700: proc(1, 5, "python3 long_job.py")})
                self.assertEqual(self.waits(t), 0)
                del t[700]
                self.assertEqual(self.waits(t), 1)

    def test_a_job_in_the_phases_own_shells_is_not_outside_work(self):
        t = table({20: proc(11, 40, WAIT_SUITE), 21: proc(20, 0, "sleep 15"),
                   40: proc(11, 20, SNAP.format("python scripts/ci/guarded_suite.py")),
                   41: proc(40, 20, ".stockai/bin/python scripts/ci/guarded_suite.py")})
        self.assertEqual(self.waits(t), 1)

    def test_the_real_process_table_shows_a_wait_on_a_driver(self):
        """Real processes under /proc: a pane, a `claude` with a sleeping shell, a driver outside."""
        with tempfile.TemporaryDirectory() as folder:
            driver = Path(folder, "bench_run.py")
            driver.write_text("import time\ntime.sleep(60)\n")
            pane = ("exec -a claude bash -c 'bash -c \"sleep 60; true # /shell-snapshots/x bench-driver\" & wait' & wait")
            procs = [subprocess.Popen(["bash", "-c", pane], start_new_session=True),
                     subprocess.Popen([sys.executable, "-I", str(driver)], start_new_session=True)]
            try:
                end = time.time() + 10
                while True:
                    done = subprocess.run([sys.executable, "-I", str(SRC), "--root", str(procs[0].pid),
                                           "--waits"], timeout=30)
                    if done.returncode == 0 or time.time() > end:
                        break
                    time.sleep(0.1)
                self.assertEqual(done.returncode, 0)
            finally:
                for p in procs:
                    os.killpg(p.pid, signal.SIGKILL)
                    p.wait()


class OwnRuns(unittest.TestCase):
    """HARNESS-31: a phase that waits, as told, for the runner's push or a story's suite waits on live work."""

    def waits(self, command: str, job: str | None) -> bool:
        procs = {1: proc(0, 500, "/sbin/init"), 10: proc(1, 300, "claude --remote-control x"),
                 11: proc(10, 20, f"bash -c source /h/.claude/shell-snapshots/s.sh && eval '{command}'")}
        if job:
            procs[90] = proc(1, 40, job)
        return r.waits_outside(procs, 10, [11])

    def test_waiting_for_the_push_or_the_storys_suite(self):
        push = "bash /h/autopilot/prepush-suite.sh"
        suite = "bash /h/autopilot/story-suite.sh _run 0abc /h/copy"
        for command in ("/h/autopilot/autopilot.sh pushing wait",
                        "until [ -e /h/autopilot/runs/suite/0abc.done ]; do sleep 30; done"):
            for job in (push, suite):
                with self.subTest(command=command, job=job):
                    self.assertTrue(self.waits(command, job))
        self.assertFalse(self.waits("/h/autopilot/autopilot.sh pushing wait", None))       # nothing runs
        self.assertFalse(self.waits("sleep 3000", push))                                   # it does not name it
        self.assertFalse(self.waits("/h/autopilot/autopilot.sh pushing wait", "vim prepush-suite.sh"))


class Activity(unittest.TestCase):
    """HARNESS-19: a session that has worked since its last turn ended is not idle."""

    NOW = 1_800_000_000.0

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name, "s.jsonl")

    def entry(self, kind, ago_min):
        at = datetime.fromtimestamp(self.NOW - ago_min * 60, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        return json.dumps({"type": kind, "timestamp": at}) + "\n"

    def active(self, *lines):
        self.path.write_text("".join(lines))
        return r.active(str(self.path), 15, now=self.NOW)

    def test_a_recent_turn_entry_is_activity(self):
        self.assertTrue(self.active(self.entry("assistant", 40), self.entry("user", 2)))
        self.assertTrue(self.active(self.entry("assistant", 1)))

    def test_old_turns_are_not_whatever_else_is_appended_later(self):
        self.assertFalse(self.active(self.entry("assistant", 40), self.entry("system", 1),
                                     json.dumps({"type": "cost-state"}) + "\n", "not json\n"))

    def test_a_subagent_at_work_is_activity(self):
        sub = self.path.with_suffix("") / "subagents"
        sub.mkdir(parents=True)
        (sub / "a.jsonl").write_text("{}\n")
        os.utime(sub / "a.jsonl", (self.NOW - 60,) * 2)
        self.assertTrue(self.active(self.entry("assistant", 40)))
        os.utime(sub / "a.jsonl", (self.NOW - 3600,) * 2)
        self.assertFalse(self.active(self.entry("assistant", 40)))

    def test_a_turn_whose_one_line_is_longer_than_the_tail_read_is_seen(self):
        at = datetime.fromtimestamp(self.NOW - 60, timezone.utc).isoformat()
        huge = json.dumps({"type": "user", "timestamp": at, "message": "x" * (3 << 20)}) + "\n"
        self.assertTrue(self.active(self.entry("assistant", 40), huge))

    def test_no_transcript_is_no_activity(self):
        self.assertFalse(r.active("", 15, now=self.NOW))
        self.assertFalse(r.active(str(self.path) + ".missing", 15, now=self.NOW))
        self.assertEqual(r.main(["--active", "", "15"]), 1)

    def test_the_command_line_says_so_too(self):
        self.path.write_text(json.dumps({"type": "user", "timestamp": datetime.now(timezone.utc).isoformat()}) + "\n")
        self.assertEqual(r.main(["--active", str(self.path), "15"]), 0)


if __name__ == "__main__":
    unittest.main()
