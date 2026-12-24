"""The task guard (30 Nov 2026): what it may end, what it never ends, and that it ends it.

The end-to-end cases start small runaways of their own (never more than 150 threads) and run the
guard with --only-under this test process, so it can end nothing else on the box.
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE))
import box_events  # noqa: E402
import taskguard as tg  # noqa: E402

CLAUDE_EXE = "/home/coder/.local/share/claude/versions/2.1.332"
ME = 999_999


def proc(pid, ppid, threads=1, argv=("python", "x.py"), exe="/usr/bin/python3", pgrp=None):
    return tg.Proc(pid, ppid, pgrp or pid, threads, "S", 0, list(argv), exe)


def table(*procs):
    return {p.pid: p for p in procs}


def box():
    """The box as it was at 07:03 on 30 Nov: a link, a phase, a reviewer's runaway."""
    return table(
        proc(1, 0, 1, ("dumb-init",), "/usr/bin/dumb-init"),
        proc(10, 1, 11, ("/usr/lib/code-server/lib/node", "entry"), "/usr/lib/code-server/lib/node"),
        proc(20, 1, 1, ("tmux", "new", "-d"), "/usr/bin/tmux"),
        proc(21, 20, 1, ("/bin/bash", "/home/coder/devbox/rc-loop.sh"), "/usr/bin/bash"),
        proc(22, 21, 8, ("claude", "remote-control", "--capacity", "3"), CLAUDE_EXE),
        proc(30, 20, 1, ("bash", "/home/coder/project/autopilot/runs/x.sh"), "/usr/bin/bash"),
        proc(31, 30, 20, ("claude", "continue"), CLAUDE_EXE),
        proc(40, 31, 1, ("/usr/bin/zsh", "-c", "run"), "/usr/bin/zsh"),
        proc(41, 40, 1, ("timeout", "90", "python", "stress.py"), "/usr/bin/timeout", pgrp=40),
        proc(42, 41, 944, ("python", "-W", "always", "/tmp/claude-1000/rev/stress.py"), "/usr/bin/python3", pgrp=40),
        proc(50, 31, 3, ("node", "mcp-server.js"), "/usr/bin/node"),
    )


class Choosing(unittest.TestCase):
    def test_the_runaway_command_is_the_largest_and_holds_only_itself(self):
        first = tg.commands(box(), ME)[0]
        self.assertEqual({p.pid for p in first}, {40, 41, 42})

    def test_claude_the_editor_tmux_and_the_box_scripts_are_never_in_a_command(self):
        listed = {p.pid for group in tg.commands(box(), ME) for p in group}
        self.assertEqual(listed & {1, 10, 20, 21, 22, 30, 31}, set())

    def test_a_script_under_a_folder_named_claude_is_not_claude(self):
        self.assertFalse(tg.protected(box()[42], ME))

    def test_a_large_claude_is_still_left_alone(self):
        procs = box()
        procs[31].threads = 900
        self.assertNotIn(31, {p.pid for p in tg.commands(procs, ME)[0]})

    def test_a_claude_that_was_updated_on_disk_is_still_claude(self):
        self.assertTrue(tg.protected(proc(5, 2, exe=CLAUDE_EXE + " (deleted)"), ME))

    def test_children_handed_to_pid_1_count_as_one_command_by_process_group(self):
        procs = table(proc(1, 0, argv=("dumb-init",), exe="/usr/bin/dumb-init"),
                      *[proc(100 + i, 1, 1, pgrp=77) for i in range(200)], proc(500, 1, 50))
        first = tg.commands(procs, ME)[0]
        self.assertEqual(sum(p.threads for p in first), 200)

    def test_only_under_limits_what_may_be_ended(self):
        listed = tg.commands(box(), ME, only_under=40)
        self.assertEqual({p.pid for g in listed for p in g}, {41, 42})

    def test_secrets_and_session_links_are_masked_in_what_is_logged(self):
        text = tg.clean("curl -H Authorization: abc123 --token=zzz https://claude.ai/code/session_1")
        self.assertNotIn("abc123", text)
        self.assertNotIn("zzz", text)
        self.assertNotIn("session_1", text)


RUNAWAY = """
import sys, threading, time
for _ in range(int(sys.argv[1])):
    threading.Thread(target=time.sleep, args=(60,), daemon=True).start()
time.sleep(60)
"""


class Ending(unittest.TestCase):
    def setUp(self):
        self.out = Path(tempfile.mkdtemp(prefix="taskguard-"))
        self.addCleanup(shutil.rmtree, self.out, ignore_errors=True)
        (self.out / "runaway.py").write_text(RUNAWAY)
        self.started = []
        self.addCleanup(lambda: [(p.kill(), p.wait()) for p in self.started])

    def start(self, threads):
        child = subprocess.Popen([sys.executable, "runaway.py", str(threads)], cwd=self.out,
                                 start_new_session=True)
        self.started.append(child)
        return child

    def run_guard(self, kill_at, min_victim, seconds=4.0):
        subprocess.run([sys.executable, str(SOURCE / "taskguard.py"), "--out", str(self.out / "g"),
                        "--kill-at", str(kill_at), "--min-victim", str(min_victim), "--poll", "0.05",
                        "--only-under", str(os.getpid()), "--no-links", "--seconds", str(seconds)],
                       check=True, timeout=60)

    def now(self):
        return int(Path("/sys/fs/cgroup/pids.current").read_text())

    def test_it_ends_the_runaway_leaves_a_small_command_and_writes_why(self):
        base = self.now()
        small, big = self.start(2), self.start(150)
        time.sleep(2)
        self.run_guard(kill_at=base + 80, min_victim=60)
        self.assertEqual(big.wait(timeout=10), -9)
        self.assertIsNone(small.poll())
        events = (self.out / "g" / "events.log").read_text()
        self.assertIn(" TASK_KILL ", events)
        report = next((self.out / "g" / "incidents").glob("*TASK_KILL*")).read_text()
        for part in ("WHO HELD THE TASKS", "runaway.py 150", "thread names:", "STARTED BY",
                     "SCRIPT ", "threading.Thread", "BEFORE"):
            self.assertIn(part, report)

    def test_below_the_limit_it_ends_nothing(self):
        child = self.start(100)
        time.sleep(1.5)
        self.run_guard(kill_at=self.now() + 400, min_victim=60, seconds=2)
        self.assertIsNone(child.poll())
        self.assertFalse((self.out / "g" / "events.log").exists())

    def test_at_the_limit_with_no_command_large_enough_it_says_so_and_ends_nothing(self):
        child = self.start(20)
        time.sleep(1)
        self.run_guard(kill_at=1, min_victim=60, seconds=2)
        self.assertIsNone(child.poll())
        events = (self.out / "g" / "events.log").read_text().splitlines()
        self.assertEqual(len(events), 1)                  # once, not on every look
        self.assertIn(" TASK_LIMIT ", events[0])
        self.assertFalse(box_events.holds(box_events.parse(events[0].encode())[0]), "a warning holds nothing")

    def test_a_command_that_grows_past_the_size_after_the_limit_is_ended_at_once(self):
        (self.out / "later.py").write_text(
            "import sys, threading, time\n"
            "def go(n):\n"
            "    for _ in range(n): threading.Thread(target=time.sleep, args=(60,), daemon=True).start()\n"
            "go(20); time.sleep(1.5); open('grew', 'w').close(); go(100); time.sleep(60)\n")
        child = subprocess.Popen([sys.executable, "later.py"], cwd=self.out, start_new_session=True)
        self.started.append(child)
        guard = subprocess.Popen([sys.executable, str(SOURCE / "taskguard.py"), "--out", str(self.out / "g"),
                                  "--kill-at", "1", "--min-victim", "60", "--poll", "0.05",
                                  "--only-under", str(os.getpid()), "--no-links", "--seconds", "8"])
        self.started.append(guard)
        self.assertEqual(child.wait(timeout=20), -9)
        self.assertLess(time.time() - (self.out / "grew").stat().st_mtime, 1.0)


class Holding(unittest.TestCase):
    """A guard incident holds the autopilot as a restart does, until the owner has seen it."""

    def setUp(self):
        root = Path(tempfile.mkdtemp(prefix="taskguard-hold-"))
        self.addCleanup(shutil.rmtree, root, ignore_errors=True)
        self.guard = root / "guard-events.log"
        events = root / "events.log"
        events.write_text("2026-11-30T01:00:00Z BOOT pid1_up=3s oom_kill=0\n")
        saved = (box_events.EVENTS_LOG, box_events.GUARD_LOG)
        self.addCleanup(lambda: setattr(box_events, "EVENTS_LOG", saved[0]) or
                        setattr(box_events, "GUARD_LOG", saved[1]))
        box_events.EVENTS_LOG, box_events.GUARD_LOG = str(events), str(self.guard)

    def stops(self):
        events, why = box_events.read_events()
        self.assertEqual(why, "")
        return [e.kind for e in box_events.new_stops(events, box_events.empty_mark())]

    def test_no_guard_log_changes_nothing(self):
        self.assertEqual(self.stops(), ["BOOT"])

    def test_both_guard_kinds_hold(self):
        self.guard.write_text("2026-11-30T02:00:00Z TASK_KILL tasks=801\n"
                              "2026-11-30T02:20:00Z TASK_LIMIT tasks=990\n")
        self.assertEqual(self.stops(), ["BOOT", "TASK_KILL", "TASK_LIMIT"])


if __name__ == "__main__":
    unittest.main()
