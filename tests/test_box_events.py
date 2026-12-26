"""OPS-004: the autopilot reads the box's crash and anomaly log.

Run: python3 -B -m unittest discover -s /home/coder/project/autopilot/tests

Each test works in a throwaway copy of the autopilot folder. The runner tests start the real
autopilot.sh on a tmux server of their own (never the box's), with a stand-in for Claude, for
`sleep` (0.1 s), for the IST clock and for the suite, and a throwaway git repository. Nothing
under ~/devbox is read or written.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from datetime import datetime, timezone
from itertools import count
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1]
TMUX = shutil.which("tmux")
SOCKETS = count()

CLAUDE_STUB = r"""#!/usr/bin/env bash
[ "${1:-}" = auth ] && { echo '{"loggedIn": true}'; exit 0; }
n=$(( $(cat "$SCEN/count" 2>/dev/null || echo 0) + 1 )); echo "$n" > "$SCEN/count"
ST=$SANDBOX_AP/runs/$AUTOPILOT_RUN_ID.status
STOPPED=$SANDBOX_AP/runs/$AUTOPILOT_RUN_ID.stopped
FLAGS=$SANDBOX_AP/flags
finish() { echo "$1" > "$ST"; /bin/sleep 0.05; touch "$STOPPED"; }
event()  { echo "$(/bin/date -u +%FT%TZ) $*" >> "$AUTOPILOT_EVENTS_LOG"; }
commit() { git -C "$AUTOPILOT_REPO" commit -q --allow-empty -m "phase $n"; }
if [ -f "$SCEN/phase$n.sh" ]; then . "$SCEN/phase$n.sh"; else finish NOTHING_LEFT; fi
while IFS= read -r line; do
  echo "$n $line" >> "$SCEN/typed.log"
  [ "$line" = /exit ] && break
  [ -f "$SCEN/typed$n.sh" ] && . "$SCEN/typed$n.sh"
done
"""
SLEEP_STUB = """#!/bin/sh
if ! kill -0 "$TEST_PID" 2>/dev/null; then     # the test was killed, so its clean-up never ran: the sandbox ends itself
  trap '' HUP TERM; tmux kill-server; rm -rf "$SANDBOX_ROOT"; exit 1
fi
[ -f "$SCEN/on_sleep_$1.sh" ] && . "$SCEN/on_sleep_$1.sh"
exec /bin/sleep 0.1
"""
DATE_STUB = """#!/bin/sh
case "$*" in            # Thu 26th, hh:30 IST for the push window; every other call is real
  +%u) echo 4 ;;
  +%d) echo 26 ;;
  +%H) cat "$SCEN/hour" 2>/dev/null || echo 02 ;;
  +%M) echo 30 ;;
  *) exec /bin/date "$@" ;;
esac
"""
SUITE_STUB = """#!/bin/sh
echo ran >> "$SCEN/suite.log"
[ -f "$SCEN/during_suite.sh" ] && . "$SCEN/during_suite.sh"
exit "$(cat "$SCEN/suite_rc" 2>/dev/null || echo 0)"
"""


def utc(epoch: float) -> str:
    return datetime.fromtimestamp(int(epoch), timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def harness_toml(root: Path, ap: Path) -> str:
    """The sandbox product's settings: StockAgent's shape, so the runner behaves as it did without the file."""
    return f'''[product]
name = "sandbox"
timezone = "Asia/Kolkata"

[paths]
workspace = "/home/coder/project"
state = "{ap}"
owner_log = "{root}/SESSION_LOG.md"
push_copy = "~/autopilot-push/StockAgent"
push_links = [".stockai"]
python = ".stockai/bin/python"

[tracker]
file = "docs/planning/PI-2026-09/STATE.json"

[suite]
command = [".stockai/bin/python", "scripts/ci/guarded_suite.py"]
log = "analysis_data/test-guard/guard.log"
timeout_s = 5700

[push]
window = "00:10-06:20"
never_day_of_month = [1]
blackout = ["Mon 03:00-04:00"]
docs_alone_from = "04:45"
hold_story = "OPS-002"
'''


def script(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)
    path.chmod(0o755)


class Sandbox(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="ops004-"))
        self.ap, self.scen, bin_ = self.root / "ap", self.root / "scen", self.root / "bin"
        for folder in (self.ap / "runs", self.ap / "flags", self.scen, bin_, self.root / "home"):
            folder.mkdir(parents=True)
        for name in ("autopilot.sh", "box_events.py", "box_health.py", "config.py", "protocol.md",
                     "prepush-suite.sh"):
            shutil.copy2(SOURCE / name, self.ap / name)
        (self.ap / "settings.json").write_text("{}")
        self.events = self.root / "events.log"
        self.owner = self.root / "SESSION_LOG.md"
        self.owner.write_text("")
        self.memstat = self.root / "memory.stat"
        self.memstat.write_text("anon 1117409280\nfile 1540505600\nslab 5\n")
        self.socket = f"ops004-{os.getpid()}-{next(SOCKETS)}"
        script(bin_ / "tmux", f'#!/bin/sh\nexec {TMUX} -L {self.socket} "$@"\n')
        script(bin_ / "sleep", SLEEP_STUB)
        script(bin_ / "date", DATE_STUB)
        script(bin_ / "claude", CLAUDE_STUB)
        self.repo, self.origin = self.root / "repo", self.root / "origin.git"
        self.env = {
            "PATH": f"{bin_}:/usr/local/bin:/usr/bin:/bin", "HOME": str(self.root / "home"),
            "LANG": "C.UTF-8", "TERM": "xterm", "SCEN": str(self.scen), "SANDBOX_AP": str(self.ap),
            "SANDBOX_ROOT": str(self.root), "TEST_PID": str(os.getpid()),
            "AUTOPILOT_EVENTS_LOG": str(self.events), "AUTOPILOT_OWNER_LOG": str(self.owner),
            "AUTOPILOT_MEMORY_STAT": str(self.memstat), "AUTOPILOT_REPO": str(self.repo),
            "AUTOPILOT_CLAUDE": str(bin_ / "claude"),
            "TMUX_TMPDIR": str(self.root),            # the tmux socket goes with the folder
            "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
            "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid",
        }
        self.now = time.time()
        self.addCleanup(self._remove, self.root, self.socket, dict(self.env))

    @staticmethod
    def _remove(root, socket, env):
        subprocess.run([TMUX, "-L", socket, "kill-server"], env=env, capture_output=True)
        shutil.rmtree(root, ignore_errors=True)

    # --- the log, the runs, the commands ------------------------------------------------------

    def line(self, kind: str, ago: float = 0, text: str = "") -> None:
        with self.events.open("a") as fh:
            fh.write(f"{utc(self.now - ago)} {kind} {text}".rstrip() + "\n")

    def boot(self, restarted_ago: float, logged_ago: float = 0) -> None:
        self.line("BOOT", logged_ago,
                  f"pid1_up={int(restarted_ago - logged_ago)}s oom_kill=0 last_sample_before=[x]")

    def quiet_log(self) -> None:
        """A log the owner has seen to the end: one restart, a day ago."""
        self.boot(restarted_ago=90_000, logged_ago=89_000)
        self.assertEqual(self.ap_sh("seen").returncode, 0)
        self.owner.write_text("")
        (self.ap / "box-event-for-handoff.md").unlink(missing_ok=True)

    def phase(self, name: str, started_ago: float, status: str | None = None,
              exited_ago: float | None = None) -> None:
        launcher = self.ap / "runs" / f"{name}.sh"
        launcher.write_text("#!/bin/sh\n")
        os.utime(launcher, (self.now - started_ago,) * 2)
        if status is not None:
            (self.ap / "runs" / f"{name}.status").write_text(status + "\n")
        if exited_ago is not None:
            done = self.ap / "runs" / f"{name}.exited"
            done.write_text("")
            os.utime(done, (self.now - exited_ago,) * 2)

    def status_of(self, name: str) -> str | None:
        path = self.ap / "runs" / f"{name}.status"
        return path.read_text().strip() if path.exists() else None

    def box(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(["python3", "-I", str(self.ap / "box_events.py"), *args],
                              env=self.env, capture_output=True, text=True, timeout=60)

    def ap_sh(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run([str(self.ap / "autopilot.sh"), *args], env=self.env,
                              capture_output=True, text=True, timeout=60)

    def notes(self) -> str:
        return self.owner.read_text()

    # --- the runner ---------------------------------------------------------------------------

    def make_repo(self) -> None:
        git = lambda *a: subprocess.run(["git", *a], env=self.env, check=True, capture_output=True)
        git("init", "-q", "--bare", "-b", "main", str(self.origin))
        git("init", "-q", "-b", "main", str(self.repo))
        (self.repo / ".git/info").mkdir(exist_ok=True)
        (self.repo / ".git/info/exclude").write_text(".stockai/\n")        # ignored in the real one too
        state = self.repo / "docs/planning/PI-2026-09/STATE.json"
        state.parent.mkdir(parents=True)
        state.write_text(json.dumps({"next_task": "X", "tasks": [{"id": "OPS-002", "status": "done"}]}))
        script(self.repo / ".stockai/bin/python", SUITE_STUB)
        (self.repo / "harness.toml").write_text(harness_toml(self.root, self.ap))
        git("-C", str(self.repo), "add", "docs", "harness.toml")
        git("-C", str(self.repo), "commit", "-q", "-m", "base")
        git("-C", str(self.repo), "remote", "add", "origin", str(self.origin))
        git("-C", str(self.repo), "push", "-q", "-u", "origin", "main")

    def commit(self) -> None:
        subprocess.run(["git", "-C", str(self.repo), "commit", "-q", "--allow-empty", "-m", "work"],
                       env=self.env, check=True)

    def unpushed(self) -> int:
        def head(where):
            return subprocess.run(["git", "-C", str(where), "rev-list", "--count", "main"],
                                  env=self.env, check=True, capture_output=True, text=True).stdout
        return int(head(self.repo)) - int(head(self.origin))

    def scenario(self, name: str, body: str) -> None:
        (self.scen / name).write_text(body + "\n")

    def running(self) -> bool:
        return subprocess.run([TMUX, "-L", self.socket, "has-session", "-t", "autopilot"],
                              env=self.env, capture_output=True).returncode == 0

    def wait_for(self, what, message: str, seconds: float = 60) -> None:
        end = time.time() + seconds
        while time.time() < end:
            if what():
                return
            time.sleep(0.1)
        self.fail(f"timed out: {message}\n--- runner log\n{self.runner_log()}\n--- typed\n{self.typed()}")

    def run_autopilot(self, max_phases: int = 4) -> None:
        started = self.ap_sh("start", str(max_phases))
        self.assertEqual(started.returncode, 0, started.stdout + started.stderr)
        self.wait_for(lambda: not self.running(), "the runner to end")

    def runner_log(self) -> str:
        path = self.ap / "autopilot.log"
        return path.read_text() if path.exists() else ""

    def typed(self) -> str:
        path = self.scen / "typed.log"
        return path.read_text() if path.exists() else ""

    def launched(self) -> int:
        path = self.scen / "count"
        return int(path.read_text()) if path.exists() else 0

    def run_ids(self) -> list[str]:
        return sorted(p.name[:-3] for p in (self.ap / "runs").glob("*.sh"))


class ReadingTheLog(Sandbox):
    def test_nothing_new_changes_nothing(self):
        self.quiet_log()
        self.phase("old", started_ago=95_000)
        before = (self.ap / "box-events.json").read_text()
        done = self.box("check", "--runner-down")
        self.assertEqual((done.returncode, done.stdout.strip()), (0, "box: nothing new"))
        self.assertEqual(self.notes(), "")
        self.assertIsNone(self.status_of("old"))
        self.assertFalse((self.ap / "box-event-for-handoff.md").exists())
        self.assertEqual((self.ap / "box-events.json").read_text(), before)

    def test_a_restart_is_written_once_and_marks_the_phase_it_cut_off(self):
        self.quiet_log()
        self.phase("earlier", started_ago=9_000, status="DONE")
        self.phase("cut", started_ago=7_000)
        self.boot(restarted_ago=3_600, logged_ago=60)        # written an hour after the restart
        done = self.box("check")                             # even with a runner alive
        self.assertEqual(done.returncode, 10, done.stdout)
        self.assertEqual(self.status_of("cut"), "INTERRUPTED")
        self.assertEqual(self.status_of("earlier"), "DONE")
        notes = self.notes()
        self.assertEqual(notes.count("· autopilot · box event"), 1)
        self.assertIn("the box restarted at", notes)
        self.assertIn("Phase cut was interrupted", notes)
        handoff = (self.ap / "box-event-for-handoff.md").read_text()
        self.assertIn("Phase cut was interrupted", handoff)
        for _ in range(2):
            self.assertEqual(self.box("check").returncode, 10)   # still held, not written again
        self.assertEqual(self.notes(), notes)

    def test_a_phase_started_after_the_restart_is_not_marked(self):
        self.quiet_log()
        self.phase("after", started_ago=1_800)              # after the restart, before its line
        self.boot(restarted_ago=3_600, logged_ago=60)
        self.assertEqual(self.box("check", "--runner-down").returncode, 10)
        self.assertIsNone(self.status_of("after"))

    def test_only_the_phase_running_at_the_time_is_marked(self):
        self.quiet_log()
        self.phase("long-gone", started_ago=20_000)
        self.phase("cut", started_ago=7_000, status="NEEDS_OWNER")
        self.boot(restarted_ago=3_600)
        self.box("check")
        self.assertEqual(self.status_of("cut"), "INTERRUPTED")
        self.assertIsNone(self.status_of("long-gone"))

    def test_a_finished_or_already_exited_phase_is_not_marked(self):
        self.quiet_log()
        self.phase("finished", started_ago=7_000, status="DONE")
        self.boot(restarted_ago=3_600)
        self.box("check")
        self.assertEqual(self.status_of("finished"), "DONE")
        self.phase("exited", started_ago=2_000, exited_ago=1_000)
        self.line("OOM_KILL", ago=500, text="count=1 (was 0)")
        self.box("check", "--runner-down")
        self.assertIsNone(self.status_of("exited"))

    def test_a_phase_ended_on_purpose_is_never_called_interrupted(self):
        self.quiet_log()
        self.phase("by-hand", started_ago=30_000, status="STOPPED")
        self.boot(restarted_ago=3_600)
        self.assertEqual(self.box("check", "--runner-down").returncode, 10)
        self.assertEqual(self.status_of("by-hand"), "STOPPED")
        self.assertNotIn("was interrupted", self.notes())

    def test_oom_and_anomaly_hold_and_mark_only_when_no_runner_is_alive(self):
        for kind in ("OOM_KILL", "ANOMALY"):
            with self.subTest(kind):
                self.setUp()
                self.quiet_log()
                self.phase("p", started_ago=600)
                self.line(kind, ago=60, text="anon=2600MB")
                self.assertEqual(self.box("check").returncode, 10)
                self.assertIsNone(self.status_of("p"), "it may still be working")
                down = self.box("check", "--runner-down")     # recorded before; the runner died since
                self.assertEqual(down.returncode, 10)
                self.assertEqual(self.status_of("p"), "INTERRUPTED")
                self.assertIn("Phase p was interrupted", self.notes())

    def test_rc_exit_alone_does_not_hold(self):
        self.quiet_log()
        self.phase("p", started_ago=600)
        self.line("RC_EXIT", ago=10, text="code=1")
        self.assertEqual(self.box("check", "--runner-down").returncode, 0)
        self.assertIsNone(self.status_of("p"))
        self.assertEqual(self.notes(), "")
        self.assertIn("RC_EXIT", self.box("status").stdout)

    def test_a_task_warning_with_nothing_refused_is_written_down_and_holds_nothing(self):
        """HARNESS-35: the guard also writes TASK_LIMIT when the box refused nothing."""
        self.quiet_log()
        self.line("TASK_LIMIT", ago=10, text="tasks=704 no single runaway command to end; incidents/a.txt")
        done = self.box("check", "--runner-down")
        self.assertEqual(done.returncode, 0, done.stdout)
        self.assertIn("tasks=704", self.notes())
        self.assertNotIn("starts nothing", self.notes())
        status = self.box("status").stdout
        self.assertIn("tasks=704", status)
        self.assertNotIn("NOT SEEN", status)
        self.assertEqual(self.box("check").returncode, 0)
        self.assertEqual(self.notes().count("tasks=704"), 1, "written once")

    def test_a_task_limit_that_refused_a_start_still_holds_beside_a_warning(self):
        self.quiet_log()
        self.line("TASK_LIMIT", ago=20, text="tasks=704 no single runaway command to end; incidents/a.txt")
        self.line("TASK_LIMIT", ago=10, text="tasks=990 the box refused 3 start(s); incidents/b.txt")
        done = self.box("check")
        self.assertEqual(done.returncode, 10, done.stdout)
        self.assertIn("1 event(s) not seen, the autopilot holds: TASK_LIMIT", done.stdout)
        self.assertIn("refused 3", done.stdout)
        self.assertNotIn("tasks=704", done.stdout)

    def test_seen_lifts_the_hold_and_a_second_line_about_one_restart_is_not_counted(self):
        self.quiet_log()
        self.boot(restarted_ago=4_000, logged_ago=3_000)
        self.assertEqual(self.box("check").returncode, 10)
        done = self.box("seen")
        self.assertEqual(done.returncode, 0)
        self.assertIn("marked as seen: BOOT", done.stdout)
        self.assertEqual(self.box("check").returncode, 0)
        self.boot(restarted_ago=4_001, logged_ago=5)        # the monitor started again
        self.assertEqual(self.box("check").returncode, 0)
        self.boot(restarted_ago=100, logged_ago=1)          # a second restart
        done = self.box("check")
        self.assertEqual(done.returncode, 10)
        self.assertIn("1 event(s) not seen", done.stdout)

    def test_two_lines_about_one_new_restart_count_once(self):
        self.quiet_log()
        self.boot(restarted_ago=4_000, logged_ago=3_000)
        self.boot(restarted_ago=4_001, logged_ago=5)
        self.assertIn("1 event(s) not seen", self.box("check").stdout)

    def test_a_line_written_late_is_not_missed(self):
        self.quiet_log()
        self.line("ANOMALY", ago=600, text="anon=2600MB")
        self.box("seen")
        self.boot(restarted_ago=7_000, logged_ago=60)       # older than the anomaly, written after it
        self.assertEqual(self.box("check").returncode, 10)

    def test_a_second_event_in_the_same_second_is_not_missed(self):
        self.quiet_log()
        self.line("OOM_KILL", ago=60, text="count=1 (was 0)")
        self.box("seen")
        self.line("ANOMALY", ago=60, text="anon=2600MB")
        done = self.box("check")
        self.assertEqual(done.returncode, 10)
        self.assertIn("1 event(s) not seen, the autopilot holds: ANOMALY", done.stdout)

    def test_the_process_lines_under_an_event_are_not_events(self):
        self.quiet_log()
        self.line("OOM_KILL", ago=60, text="count=1 (was 0) cur=3000MB anon=2000MB")
        with self.events.open("a") as fh:
            fh.write("271528      00:02 some-tool --token=SECRET BOOT OOM_KILL\n")
            fh.write("228000 01:02 grep ANOMALY\n")
        done = self.box("check")
        self.assertIn("1 event(s) not seen, the autopilot holds: OOM_KILL", done.stdout)
        for text in (done.stdout, self.box("status").stdout, self.notes()):
            self.assertNotIn("SECRET", text)

    def test_status_shows_five_events_at_most_and_the_memory_now(self):
        self.quiet_log()
        for i in range(8):
            self.line("RC_EXIT", ago=800 - i * 100, text=f"code={i}")
        out = self.box("status").stdout
        listed = [x for x in out.splitlines() if x.startswith("  ")]
        self.assertEqual(len(listed), 5)
        self.assertIn("code=7", listed[-1])
        self.assertNotIn("code=2", out)
        self.assertIn("anon 1,065 MB, file 1,469 MB", out)
        self.memstat.unlink()
        self.assertIn("memory now: cannot be read", self.box("status").stdout)

    def test_later_lines_do_not_push_an_unseen_event_off_the_status(self):
        self.quiet_log()
        self.boot(restarted_ago=5_000, logged_ago=900)
        for i in range(7):
            self.line("RC_EXIT", ago=800 - i * 100, text=f"code={i}")
        out = self.box("status").stdout
        listed = [x for x in out.splitlines() if x.startswith("  ")]
        self.assertEqual(len(listed), 5)
        self.assertIn("NOT SEEN  BOOT", listed[0])
        self.assertIn("code=6", listed[-1])

    def test_status_writes_nothing(self):
        self.quiet_log()
        self.phase("p", started_ago=7_000)
        self.boot(restarted_ago=3_600)
        before = sorted(p.name for p in self.ap.rglob("*"))
        self.assertIn("NOT SEEN", self.box("status").stdout)
        self.assertEqual(sorted(p.name for p in self.ap.rglob("*")), before)
        self.assertEqual(self.notes(), "")

    def test_a_log_that_cannot_be_read_is_said_so_and_is_not_all_clear(self):
        def missing():
            self.events.unlink()

        def locked():
            self.events.chmod(0)

        def empty():
            self.events.write_text("")

        def other_format():
            self.events.write_text("[26/11 07:40] BOOT\n")

        for spoil in (missing, locked, empty, other_format):
            with self.subTest(spoil.__name__):
                self.setUp()
                self.quiet_log()
                spoil()
                for done in (self.box("check"), self.box("seen"), self.ap_sh("start")):
                    self.assertNotEqual(done.returncode, 0, done.stdout)
                    self.assertIn("cannot be read", done.stdout)
                    self.assertIn("not all clear", done.stdout)
                self.assertIn("cannot be read", self.box("status").stdout)
                self.assertFalse(self.running())

    def test_a_damaged_record_makes_every_event_new(self):
        self.quiet_log()
        for damage in ("", "{}", "not json", '{"seen": 1, "recorded": 2}'):
            (self.ap / "box-events.json").write_text(damage)
            self.assertEqual(self.box("check").returncode, 10, damage)

    def test_what_is_kept_stays_small(self):
        self.quiet_log()
        for i in range(60):
            self.boot(restarted_ago=50_000 - i * 700, logged_ago=50_000 - i * 700 - 10)
            self.box("check")
            if i % 7 == 0:
                self.box("seen")
        self.assertLess((self.ap / "box-events.json").stat().st_size, 1_500)
        self.assertLessEqual(len((self.ap / "box-event-for-handoff.md").read_text().splitlines()), 20)

    def test_many_new_events_make_a_short_note(self):
        self.quiet_log()
        for i in range(40):
            self.line("ANOMALY", ago=4_000 - i * 60, text="anon=2600MB")
        done = self.box("check")
        self.assertIn("40 event(s) not seen", done.stdout)
        self.assertLess(len(self.notes().splitlines()), 12)


class Commands(Sandbox):
    def test_a_simulated_restart_shows_in_status_and_the_phase_is_marked_interrupted(self):
        """The owner's criterion."""
        self.make_repo()
        self.quiet_log()
        self.phase("1126-0616-p1", started_ago=30_000)
        self.boot(restarted_ago=20_000, logged_ago=1_000)
        out = self.ap_sh("status").stdout
        self.assertIn("NOT RUNNING", out)
        self.assertIn("BOOT: the box restarted at", out)
        self.assertIn("1126-0616-p1: INTERRUPTED", out)
        self.assertNotIn("running/none", out)
        self.assertEqual(self.status_of("1126-0616-p1"), "INTERRUPTED")

    def test_after_a_kill_with_no_runner_alive_status_marks_the_dead_phase(self):
        self.make_repo()
        self.quiet_log()
        self.phase("died", started_ago=600)
        self.line("OOM_KILL", ago=60, text="count=1 (was 0)")
        self.assertIn("died: INTERRUPTED", self.ap_sh("status").stdout)

    def test_status_does_not_call_a_dead_phase_running(self):
        self.make_repo()
        self.quiet_log()
        self.phase("stopped-by-hand", started_ago=600)
        self.assertIn("stopped-by-hand: no status (not running)", self.ap_sh("status").stdout)

    def test_start_refuses_until_the_events_are_seen(self):
        self.make_repo()
        self.quiet_log()
        self.boot(restarted_ago=3_600)
        refused = self.ap_sh("start", "2")
        self.assertEqual(refused.returncode, 1)
        self.assertIn("Not started", refused.stdout)
        self.assertIn("autopilot.sh seen", refused.stdout)
        self.assertFalse(self.running())
        self.assertEqual(self.launched(), 0)
        self.assertEqual(self.ap_sh("seen").returncode, 0)
        self.run_autopilot()
        self.assertEqual(self.launched(), 1)

    def test_a_check_that_cannot_run_holds(self):
        self.make_repo()
        self.quiet_log()
        (self.ap / "box_events.py").unlink()
        self.assertNotEqual(self.ap_sh("check").returncode, 0)
        self.assertEqual(self.ap_sh("start").returncode, 1)
        self.assertFalse(self.running())

    def test_the_run_before_a_push_asks_first_and_last(self):
        """Also what holds the push of a runner started before this story: it only runs this file."""
        self.make_repo()
        self.quiet_log()

        def prepush():
            return subprocess.run([str(self.ap / "prepush-suite.sh")], cwd=self.repo, env=self.env,
                                  capture_output=True, text=True, timeout=60)

        suite = self.scen / "suite.log"
        self.assertEqual(prepush().returncode, 0)
        self.scenario("suite_rc", "3")
        self.assertEqual(prepush().returncode, 3)           # the suite's own code comes through
        self.assertEqual(suite.read_text().count("ran"), 2)
        self.scenario("suite_rc", "0")
        self.scenario("during_suite.sh",
                      'echo "$(/bin/date -u +%FT%TZ) OOM_KILL count=1" >> "$AUTOPILOT_EVENTS_LOG"')
        done = prepush()
        self.assertEqual(done.returncode, 90)
        self.assertIn("OOM_KILL", done.stdout)
        self.assertEqual(prepush().returncode, 90)
        self.assertEqual(suite.read_text().count("ran"), 3, "held before the suite")


class Runner(Sandbox):
    def setUp(self):
        super().setUp()
        self.make_repo()
        self.quiet_log()

    def assert_held_end(self, phases: int) -> None:
        self.assertEqual(self.launched(), phases, self.runner_log())
        self.assertIn("runner ends on a box event", self.runner_log())
        self.assertIn("Autopilot stopped: a box event holds it", self.notes())
        self.assertEqual(self.ap_sh("start").returncode, 1)

    def test_with_nothing_new_the_phases_go_on_and_commits_are_pushed(self):
        self.scenario("phase1.sh", "commit; finish DONE")
        self.run_autopilot()
        self.assertEqual(self.launched(), 2, self.runner_log())
        self.assertEqual(self.unpushed(), 0)
        self.assertNotIn("held", self.runner_log())

    def test_a_sandbox_whose_test_was_killed_ends_itself(self):
        """Two of them ran on for 20 hours after 25 Dec: their tests were killed, so no clean-up stopped them."""
        gone = subprocess.Popen(["/bin/sleep", "60"])
        self.addCleanup(gone.wait)
        self.addCleanup(gone.kill)
        self.env["TEST_PID"] = str(gone.pid)
        self.scenario("phase1.sh", ":")                         # a phase that never ends
        self.assertEqual(self.ap_sh("start", "2").returncode, 0)
        self.wait_for(lambda: self.launched() == 1, "the phase")
        self.assertTrue(self.running())
        gone.kill()
        gone.wait()
        self.wait_for(lambda: not self.root.exists(), "the sandbox to end")
        left = subprocess.run(["pgrep", "-f", f"{self.root}/"], capture_output=True, text=True).stdout
        self.assertEqual(left, "")

    def test_rc_exit_alone_stops_nothing(self):
        self.scenario("phase1.sh", 'commit; event "RC_EXIT code=1"; finish DONE')
        self.run_autopilot()
        self.assertEqual(self.launched(), 2, self.runner_log())
        self.assertEqual(self.unpushed(), 0)

    def test_an_event_during_a_phase_stops_the_next_phase_and_the_push(self):
        for kind in ("OOM_KILL", "ANOMALY"):
            with self.subTest(kind):
                self.setUp()
                self.scenario("phase1.sh", f'commit; event "{kind} anon=2600MB"; finish DONE')
                self.run_autopilot()
                self.assertEqual(self.unpushed(), 1)
                self.assertFalse((self.scen / "suite.log").exists())
                self.assertEqual(self.status_of(self.run_ids()[0]), "DONE", "it finished by itself")
                self.assert_held_end(phases=1)

    def test_a_task_warning_during_a_phase_stops_nothing(self):
        self.scenario("phase1.sh", 'commit; event "TASK_LIMIT tasks=704 no single runaway command to end; x"; finish DONE')
        self.run_autopilot()
        self.assertEqual(self.launched(), 2, self.runner_log())
        self.assertEqual(self.unpushed(), 0)

    def test_seen_in_the_middle_of_a_phase_lifts_the_hold_at_once(self):
        """HARNESS-35: a phase seen as held is reminded again once the owner has seen the event."""
        self.scenario("phase1.sh", 'commit; event "OOM_KILL count=1"; touch -d "20 minutes ago" "$STOPPED"')
        self.scenario("typed1.sh", 'case "$line" in "Autopilot check"*) finish DONE ;; esac')
        self.assertEqual(self.ap_sh("start", "2").returncode, 0)
        self.wait_for(lambda: "a box event holds" in self.runner_log(), "the hold")
        self.assertEqual(self.typed(), "")
        self.assertEqual(self.ap_sh("seen").returncode, 0)
        self.wait_for(lambda: self.launched() == 2, "the next phase")
        self.wait_for(lambda: not self.running(), "the runner to end")
        self.assertIn("Autopilot check", self.typed())
        self.assertEqual(self.unpushed(), 0)

    def test_an_unreadable_log_during_a_phase_stops_the_next_phase_and_the_push(self):
        self.scenario("phase1.sh", 'commit; rm "$AUTOPILOT_EVENTS_LOG"; finish DONE')
        self.run_autopilot()
        self.assertEqual((self.launched(), self.unpushed()), (1, 1), self.runner_log())

    def test_the_last_allowed_phase_pushes_nothing_after_an_event(self):
        self.scenario("phase1.sh", 'commit; event "OOM_KILL count=1"; finish DONE')
        self.run_autopilot(max_phases=1)
        self.assertEqual(self.unpushed(), 1)

    def test_a_usage_limit_is_retried_when_nothing_holds(self):
        self.scenario("phase1.sh", 'touch "$STOPPED"; echo rate_limit > "$FLAGS/limit"')
        self.scenario("typed1.sh", '[ "$line" = continue ] && finish NOTHING_LEFT')
        self.run_autopilot()
        self.assertIn("1 continue", self.typed(), self.runner_log())

    def test_a_usage_limit_or_api_error_is_not_retried_after_an_event(self):
        for flag, why in (("limit", "usage limit"), ("retry", "API error")):
            with self.subTest(flag):
                self.setUp()
                self.scenario("phase1.sh", 'commit; event "ANOMALY anon=2600MB"; touch "$STOPPED"; '
                                           f'echo x > "$FLAGS/{flag}"')
                self.run_autopilot()
                self.assertNotIn("continue", self.typed())
                self.assertEqual(self.status_of(self.run_ids()[0]), "INTERRUPTED")
                self.assertIn(f"interrupted ({why})", self.notes())
                self.assertEqual(self.unpushed(), 1)
                self.assert_held_end(phases=1)

    def test_an_event_during_the_wait_for_a_retry_cancels_it(self):
        for flag, wait in (("limit", 1800), ("retry", 300)):
            with self.subTest(flag):
                self.setUp()
                self.scenario("phase1.sh", f'touch "$STOPPED"; echo x > "$FLAGS/{flag}"')
                self.scenario(f"on_sleep_{wait}.sh",
                              'echo "$(/bin/date -u +%FT%TZ) OOM_KILL count=1" >> "$AUTOPILOT_EVENTS_LOG"')
                self.run_autopilot()
                self.assertNotIn("continue", self.typed())
                self.assertEqual(self.status_of(self.run_ids()[0]), "INTERRUPTED")
                self.assert_held_end(phases=1)

    def test_a_phase_that_exits_after_an_event_is_interrupted_and_not_replaced(self):
        self.scenario("phase1.sh", 'event "OOM_KILL count=1"; exit 0')
        self.run_autopilot()
        self.assertEqual(self.status_of(self.run_ids()[0]), "INTERRUPTED")
        self.assert_held_end(phases=1)

    def test_a_phase_that_exits_with_nothing_new_is_replaced_as_before(self):
        self.scenario("phase1.sh", "exit 0")
        self.run_autopilot()
        self.assertEqual(self.launched(), 2, self.runner_log())

    def test_an_idle_phase_is_reminded_when_nothing_holds(self):
        self.scenario("phase1.sh", 'touch -d "20 minutes ago" "$STOPPED"')
        self.scenario("typed1.sh", 'case "$line" in "Autopilot check"*) finish NOTHING_LEFT ;; esac')
        self.run_autopilot()
        self.assertIn("Autopilot check", self.typed())

    def test_an_idle_phase_after_an_event_is_neither_reminded_nor_ended(self):
        """"Idle" can be a phase back at work after waiting for its own suite: no time limit."""
        self.scenario("phase1.sh", 'commit; event "ANOMALY anon=2600MB"; touch -d "5 hours ago" "$STOPPED"')
        self.assertEqual(self.ap_sh("start", "3").returncode, 0)
        self.wait_for(lambda: "not reminded" in self.runner_log(), "the idle phase to be noticed")
        time.sleep(2)
        run = self.run_ids()[0]
        self.assertTrue(self.running())
        self.assertIsNone(self.status_of(run))
        self.assertEqual(self.typed(), "")
        (self.ap / "runs" / f"{run}.status").write_text("DONE\n")       # it finishes by itself
        (self.ap / "runs" / f"{run}.stopped").touch()
        self.wait_for(lambda: not self.running(), "the runner to end")
        self.assertEqual(self.status_of(run), "DONE")
        self.assertEqual(self.unpushed(), 1)
        self.assert_held_end(phases=1)

    def fake_rescue(self, body: str) -> None:
        """rescue.py in the sandbox, run as `python3 -I rescue.py --root PID --kill|--list|--busy`."""
        (self.ap / "rescue.py").write_text("import os, sys, time\nfrom pathlib import Path\nargs = sys.argv[1:]\n" + body + "\n")

    def test_an_idle_phase_waiting_in_vain_is_rescued_not_reminded(self):
        """9 Dec 2026: rescue ends the stale wait loops, and Claude goes on by itself."""
        self.scenario("phase1.sh", 'touch -d "20 minutes ago" "$STOPPED"')
        self.fake_rescue(
            "if '--kill' not in args: sys.exit(1)\n"
            "print('ended pid 99 (stale wait loop of this phase, 2 h 43 min): until ! pgrep -f x')\n"
            f"runs = Path({str(self.ap / 'runs')!r})\n"
            "for f in runs.glob('*.sh'):\n"
            "    st = runs / (f.stem + '.status')\n"
            "    if not st.exists():\n"
            "        st.write_text('DONE\\n'); time.sleep(0.05); (runs / (f.stem + '.stopped')).touch()")
        self.run_autopilot(max_phases=1)
        self.assertIn("rescue ended what it waited on in vain", self.runner_log())
        self.assertIn("ended pid 99", self.runner_log())
        self.assertNotIn("Autopilot check", self.typed())

    def test_a_phase_stuck_past_the_alert_time_with_nothing_running_alerts_the_owner(self):
        self.scenario("phase1.sh", 'touch -d "2 hours ago" "$STOPPED"')
        self.fake_rescue("sys.exit(1)")                                 # nothing stale, nothing running
        self.assertEqual(self.ap_sh("start", "3").returncode, 0)
        self.wait_for(lambda: "alerting the owner" in self.runner_log(), "the stuck phase to be alerted")
        self.assertIn("reminded (1 of 3)", self.runner_log())
        self.assertEqual(self.ap_sh("stop", "now").returncode, 0)
        self.wait_for(lambda: not self.running(), "the runner to end")

    def test_a_long_idle_phase_whose_shells_run_work_is_not_alerted(self):
        self.scenario("phase1.sh", 'touch -d "2 hours ago" "$STOPPED"')
        self.fake_rescue("sys.exit(0 if '--busy' in args else 1)")
        self.assertEqual(self.ap_sh("start", "3").returncode, 0)
        self.wait_for(lambda: "run real work: no alert" in self.runner_log(), "the busy phase to be let be")
        self.assertNotIn("alerting the owner", self.runner_log())
        self.assertEqual(self.ap_sh("stop", "now").returncode, 0)
        self.wait_for(lambda: not self.running(), "the runner to end")

    # --- HARNESS-19: waiting on real work is not "idle" (owner, 17 Dec 2026) --------------------

    def flags_rescue(self) -> None:
        """--waits, --busy and --active each say yes while the scenario file of that name exists."""
        self.fake_rescue(
            "for mode in ('waits', 'busy', 'active'):\n"
            f"    if '--' + mode in args: sys.exit(0 if Path({str(self.scen)!r}, mode).exists() else 1)\n"
            "sys.exit(1)")

    def idle_phase(self, ago: str) -> None:
        self.scenario("phase1.sh", f'touch -d "{ago} ago" "$STOPPED"')
        self.flags_rescue()

    def end_runner(self) -> None:
        self.assertEqual(self.ap_sh("stop", "now").returncode, 0)
        self.wait_for(lambda: not self.running(), "the runner to end")

    def test_a_phase_waiting_on_live_work_outside_its_pane_is_neither_reminded_nor_alerted(self):
        self.idle_phase("2 hours")
        self.scenario("waits", "")
        self.assertEqual(self.ap_sh("start", "3").returncode, 0)
        self.wait_for(lambda: self.launched() == 1, "the phase to start")
        time.sleep(3)                                                   # many turns of the loop
        self.assertIn("waits on live work outside its pane", self.runner_log())
        self.assertEqual(self.runner_log().count("waits on live work outside its pane"), 1)
        self.assertNotIn("reminded (", self.runner_log())
        self.assertNotIn("alerting the owner", self.runner_log())
        self.assertEqual(self.typed(), "")
        self.end_runner()

    def test_a_phase_gets_time_to_wake_after_the_work_it_waited_on_is_gone(self):
        self.idle_phase("2 hours")
        self.scenario("waits", "")
        self.assertEqual(self.ap_sh("start", "3").returncode, 0)
        self.wait_for(lambda: "outside its pane" in self.runner_log(), "the wait to be seen")
        (self.scen / "waits").unlink()
        time.sleep(3)
        self.assertNotIn("reminded (", self.runner_log())
        self.assertNotIn("alerting the owner", self.runner_log())
        self.end_runner()

    def test_once_the_outside_work_is_gone_a_stuck_phase_is_reminded_and_alerted(self):
        self.env["AUTOPILOT_WAIT_GRACE_S"] = "0"
        self.idle_phase("2 hours")
        self.scenario("waits", "")
        self.assertEqual(self.ap_sh("start", "3").returncode, 0)
        self.wait_for(lambda: "outside its pane" in self.runner_log(), "the wait to be seen")
        (self.scen / "waits").unlink()
        self.wait_for(lambda: "alerting the owner" in self.runner_log(), "the stuck phase to be alerted")
        self.assertIn("reminded (1 of 3)", self.runner_log())
        self.end_runner()

    def test_work_outside_the_pane_does_not_hold_the_alert_for_ever(self):
        self.idle_phase("7 hours")
        self.scenario("waits", "")
        self.assertEqual(self.ap_sh("start", "3").returncode, 0)
        self.wait_for(lambda: "alerting the owner" in self.runner_log(), "the stuck phase to be alerted")
        self.assertIn("reminded (1 of 3)", self.runner_log())
        self.assertIn("still waiting on work outside it", self.runner_log())
        self.assertNotIn("nothing running", self.runner_log())
        self.end_runner()

    def test_a_grace_that_is_no_number_does_not_silence_the_alert(self):
        self.env["AUTOPILOT_WAIT_GRACE_S"] = "5m"
        self.idle_phase("2 hours")
        self.assertEqual(self.ap_sh("start", "3").returncode, 0)
        self.wait_for(lambda: "alerting the owner" in self.runner_log(), "the stuck phase to be alerted")
        self.end_runner()

    def test_a_phase_busy_at_the_alert_time_is_alerted_once_its_work_is_gone(self):
        self.env["AUTOPILOT_WAIT_GRACE_S"] = "0"
        self.idle_phase("2 hours")
        self.scenario("busy", "")
        self.assertEqual(self.ap_sh("start", "3").returncode, 0)
        self.wait_for(lambda: "run real work: no alert" in self.runner_log(), "the busy phase to be let be")
        time.sleep(2)
        self.assertEqual(self.runner_log().count("run real work: no alert"), 1)
        self.assertNotIn("alerting the owner", self.runner_log())
        (self.scen / "busy").unlink()
        self.wait_for(lambda: "alerting the owner" in self.runner_log(), "the stuck phase to be alerted")
        self.end_runner()

    def test_a_phase_back_at_work_since_its_last_turn_ended_is_not_idle(self):
        self.idle_phase("2 hours")
        self.scenario("active", "")
        self.assertEqual(self.ap_sh("start", "3").returncode, 0)
        self.wait_for(lambda: self.launched() == 1, "the phase to start")
        time.sleep(3)
        self.assertNotIn("reminded (", self.runner_log())
        self.assertNotIn("alerting the owner", self.runner_log())
        self.assertEqual(self.typed(), "")
        self.end_runner()

    def test_stop_now_marks_the_running_phase_stopped_and_a_later_event_leaves_it(self):
        self.scenario("phase1.sh", ":")                                  # a phase still working
        self.assertEqual(self.ap_sh("start", "3").returncode, 0)
        self.wait_for(lambda: self.launched() == 1, "the phase to start")
        self.assertEqual(self.ap_sh("stop", "now").returncode, 0)
        run = self.run_ids()[0]
        self.assertFalse(self.running())
        self.assertEqual(self.status_of(run), "STOPPED")
        self.line("OOM_KILL", text="count=1 (was 0)")
        self.assertIn(f"{run}: STOPPED", self.ap_sh("status").stdout)

    def test_stop_now_leaves_a_finished_phase_as_it_is(self):
        self.commit()
        self.scenario("hour", "12")                         # the runner waits to push, no phase running
        self.scenario("phase1.sh", "finish DONE")
        self.assertEqual(self.ap_sh("start", "1").returncode, 0)
        self.wait_for(lambda: "waits for a job-free window" in self.runner_log(), "the wait")
        self.assertEqual(self.ap_sh("stop", "now").returncode, 0)
        self.assertEqual(self.status_of(self.run_ids()[0]), "DONE")

    def test_a_login_problem_leaves_the_phase_stopped_not_interrupted(self):
        self.scenario("phase1.sh", 'touch "$STOPPED"; echo authentication_failed > "$FLAGS/auth"')
        self.run_autopilot()
        run = self.run_ids()[0]
        self.assertEqual(self.status_of(run), "STOPPED")
        self.boot(restarted_ago=0)
        self.ap_sh("status")
        self.assertEqual(self.status_of(run), "STOPPED")

    def test_a_phase_that_finishes_during_the_wait_keeps_its_own_word(self):
        self.scenario("phase1.sh", 'touch "$STOPPED"; echo rate_limit > "$FLAGS/limit"')
        self.scenario("on_sleep_1800.sh",
                      'echo "$(/bin/date -u +%FT%TZ) OOM_KILL count=1" >> "$AUTOPILOT_EVENTS_LOG"; '
                      'for f in "$SANDBOX_AP"/runs/*.sh; do echo DONE > "${f%.sh}.status"; '
                      '/bin/sleep 0.05; touch "${f%.sh}.stopped"; done')
        self.run_autopilot()
        self.assertEqual(self.status_of(self.run_ids()[0]), "DONE", self.runner_log())
        self.assertNotIn("continue", self.typed())
        self.assert_held_end(phases=1)

    def test_an_event_during_the_suite_holds_that_push_and_the_next_phase(self):
        self.commit()
        self.scenario("during_suite.sh",
                      'echo "$(/bin/date -u +%FT%TZ) ANOMALY anon=2600MB" >> "$AUTOPILOT_EVENTS_LOG"')
        self.run_autopilot()
        self.assertEqual(self.unpushed(), 1)
        self.assertNotIn("the full suite failed", self.notes())
        self.assert_no_phase_after()

    def assert_no_phase_after(self) -> None:
        """The push runs beside the next phase (HARNESS-31): at most that one had started; none starts after it."""
        self.assertLessEqual(self.launched(), 1, self.runner_log())
        self.assert_held_end(phases=self.launched())

    def test_the_runner_holds_the_push_even_if_the_suite_script_does_not_ask(self):
        self.commit()
        script(self.ap / "prepush-suite.sh", "#!/bin/sh\nexec .stockai/bin/python\n")
        self.scenario("during_suite.sh",
                      'echo "$(/bin/date -u +%FT%TZ) ANOMALY anon=2600MB" >> "$AUTOPILOT_EVENTS_LOG"')
        self.run_autopilot()
        self.assertEqual(self.unpushed(), 1)
        self.assert_no_phase_after()

    def test_a_failed_suite_is_still_called_a_failed_suite(self):
        self.commit()
        self.scenario("suite_rc", "1")
        self.run_autopilot(max_phases=1)
        self.assertEqual(self.unpushed(), 1)
        self.assertIn("the full suite failed", self.notes())
        self.assertEqual(self.launched(), 1)

    def test_a_suite_the_guard_did_not_start_is_tried_again_and_not_called_failed(self):
        # HARNESS-1: exit 6, another guarded run held the box and nothing ran. Between phases and
        # at the end of the run the push is refused; once the box is free, the waiting runner pushes.
        self.commit()
        self.scenario("suite_rc", "6")
        self.scenario("on_sleep_10.sh",
                      '[ -f "$SANDBOX_AP/flags/push_wait" ] && echo 0 > "$SCEN/suite_rc"; true')
        self.run_autopilot(max_phases=1)
        self.assertIn("another guarded run held the box; not pushed, next time", self.runner_log())
        self.assertNotIn("the full suite failed", self.notes())
        self.assertEqual(self.unpushed(), 0, self.runner_log())
        self.assertEqual(self.launched(), 1)

    def test_waiting_for_a_window_ends_without_a_push_when_an_event_comes(self):
        self.commit()
        self.scenario("hour", "12")
        self.scenario("on_sleep_10.sh",   # the wait sleeps 10 s at a time, to hear a start
                      '[ -f "$SANDBOX_AP/flags/push_wait" ] && { '
                      '[ -f "$SCEN/ev" ] || { touch "$SCEN/ev"; '
                      'echo "$(/bin/date -u +%FT%TZ) OOM_KILL count=1" >> "$AUTOPILOT_EVENTS_LOG"; }; '
                      'echo 02 > "$SCEN/hour"; }; true')
        self.run_autopilot()
        self.assertEqual(self.unpushed(), 1, self.runner_log())
        self.assertIn("waits for a job-free window", self.runner_log())

    def test_waiting_for_a_window_pushes_when_nothing_holds(self):
        self.commit()
        self.scenario("hour", "12")
        self.scenario("on_sleep_10.sh", '[ -f "$SANDBOX_AP/flags/push_wait" ] && echo 02 > "$SCEN/hour"; true')
        self.run_autopilot()
        self.assertEqual(self.unpushed(), 0, self.runner_log())

    def test_a_start_takes_over_a_runner_that_only_waits_to_push(self):
        # owner, 5 Dec 2026: waiting for a push window must never block a new start
        self.commit()
        self.scenario("hour", "12")
        self.scenario("on_sleep_10.sh", '[ -f "$SCEN/go" ] && echo 02 > "$SCEN/hour"; true')
        started = self.ap_sh("start", "1")
        self.assertEqual(started.returncode, 0, started.stdout + started.stderr)
        self.wait_for(lambda: (self.ap / "flags" / "push_wait").exists(), "the runner to wait for a window")
        again = self.ap_sh("start", "1")
        self.assertIn("taking over the runner that waited to push", again.stdout, again.stdout + again.stderr)
        (self.scen / "go").touch()       # the window opens for the new run
        self.wait_for(lambda: not self.running(), "the new run to end")
        log = self.runner_log()
        self.assertIn("a start took over the runner that waited to push", log)
        self.assertEqual(log.count("runner started"), 2, log)
        self.assertEqual(self.launched(), 2, log)   # one phase each: the new run did work
        self.assertEqual(self.unpushed(), 0, log)   # and still pushed in the window
        self.assertFalse((self.ap / "flags" / "takeover").exists())

    def test_a_start_still_refuses_a_runner_in_a_phase(self):
        self.scenario("phase1.sh", 'while [ ! -f "$SCEN/end" ]; do /bin/sleep 0.1; done; finish NOTHING_LEFT')
        started = self.ap_sh("start", "1")
        self.assertEqual(started.returncode, 0, started.stdout + started.stderr)
        self.wait_for(lambda: self.launched() == 1, "the phase to start")
        again = self.ap_sh("start", "1")
        self.assertIn("already running", again.stdout)
        self.assertFalse((self.ap / "flags" / "takeover").exists())
        (self.scen / "end").touch()
        self.wait_for(lambda: not self.running(), "the runner to end")


if __name__ == "__main__":
    unittest.main()
