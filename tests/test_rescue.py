"""rescue.py: a phase's stale wait loops and the box's orphaned pollers (owner, 9 Dec 2026).

Run: python3 -B -m unittest discover -s /home/coder/project/autopilot/tests -p 'test_rescue.py'

A made-up process table only; nothing is signalled (end() is replaced).
"""
from __future__ import annotations

import importlib.util
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "rescue.py"
spec = importlib.util.spec_from_file_location("rescue_under_test", SRC)
r = importlib.util.module_from_spec(spec)
spec.loader.exec_module(r)

SNAP = "/bin/bash -c source /home/coder/.claude-b/shell-snapshots/snapshot-bash-1.sh 2>/dev/null || true && eval '{}' < /dev/null && pwd -P >| /tmp/x"
PROMPT = "Run the full suite only through scripts/ci/guarded_suite.py ... behaviour.py run"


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


if __name__ == "__main__":
    unittest.main()
