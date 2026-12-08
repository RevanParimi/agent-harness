"""OPS-005: the daily box health line.

Run: python3 -B -m unittest discover -s /home/coder/project/autopilot/tests

Each test works in a throwaway copy of the autopilot folder with fixture logs; the runner tests
use OPS-004's sandbox (a tmux server of their own, stand-ins for Claude, sleep, the clock and the
suite). Nothing under ~/devbox is read or written. The expected figures are counted by hand from
the fixtures below, with their IST time beside each line.
"""
from __future__ import annotations

import shutil
import subprocess
import unittest
from hashlib import sha256

from test_box_events import SOURCE, Sandbox, script

# 26 Nov in IST is 25 Nov 18:30:00Z up to, not including, 26 Nov 18:30:00Z.
MEM = """\
nt cur=9999MB anon=8888MB file=1MB slab=1MB
== 2026-11-25T18:29:59Z cur=3100MB anon=3000MB file=1MB slab=1MB
== 2026-11-25T18:30:00Z cur=800MB anon=700MB file=1MB slab=1MB
2157000      00:02 some-tool --anon=9999MB
== 2026-11-26T07:00:00Z cur=3000MB anon=2157MB file=1MB kernel=1MB slab=1MB
384460      19:56 /home/coder/.local/bin/claude == 2026-11-26T07:01:00Z anon=7777MB
== 2026-11-26T18:29:59Z cur=1000MB anon=900MB file=1MB slab=1MB
== 2026-11-26T18:30:00Z cur=3100MB anon=2999MB file=1MB slab=1MB
"""
EVENTS = """\
2026-11-25T12:00:00Z OOM_KILL count=1 (was 0) cur=3700MB anon=2600MB
2026-11-25T18:00:00Z BOOT pid1_up=100s oom_kill=0 last_sample_before=[x]
2026-11-25T18:29:59Z RC_EXIT code=1
2026-11-26T05:00:00Z RC_EXIT code=1
2026-11-26T07:40:34Z BOOT pid1_up=18870s oom_kill=0 last_sample_before=[x]
2026-11-26T08:00:00Z OOM_KILL count=1 (was 0) cur=3700MB anon=2600MB
271528      00:02 some-tool OOM_KILL count=9 (was 0)
2026-11-26T09:00:00Z BOOT pid1_up=23636s oom_kill=1 last_sample_before=[x]
2026-11-26T10:00:00Z OOM_KILL count=3 (was 1) cur=3700MB anon=2600MB
2026-11-26T10:00:01Z ANOMALY anon=2600MB > 2500MB
2026-11-26T18:29:59Z RC_EXIT code=1
2026-11-26T18:30:00Z RC_EXIT code=1
2026-11-26T18:31:00Z BOOT pid1_up=660s oom_kill=0 last_sample_before=[x]
2026-11-26T19:00:00Z OOM_KILL count=1 (was 0) cur=3700MB anon=2600MB
"""
SWEEP = """\
2026-11-25T18:00:00Z file 2000MB -> 100MB (10 files)
2026-11-26T07:55:34Z file 1402MB -> 696MB (47659 files)
2026-11-26T08:10:34Z file 1631MB -> 587MB (47671 files)
2026-11-26T09:00:00Z file 1100MB -> 1150MB (47700 files)
Traceback (most recent call last):
2026-11-26T18:30:00Z file 1500MB -> 500MB (47800 files)
"""
# Counted by hand.
LINE_25 = ("### Box health 2026-11-25 (IST day) · "
           "peak anon 3,000 MB at 23:59 IST (1 sample, from 23:59 IST) · "
           "OOM kills 1 · restarts 1 · RC exits (link A) 1 (events.log from 17:30 IST) · "
           "sweep freed 1,900 MB (1 sweep, sweep.log from 23:30 IST)")
LINE_26 = ("### Box health 2026-11-26 (IST day) · peak anon 2,157 MB at 12:30 IST (3 samples) · "
           "OOM kills 3 · restarts 2 · RC exits (link A) 2 · sweep freed 1,750 MB (3 sweeps)")
LINE_27 = ("### Box health 2026-11-27 (IST day) · "
           "peak anon 2,999 MB at 00:00 IST (1 sample, to 00:00 IST) · "
           "OOM kills 1 · restarts 0 · RC exits (link A) 1 · sweep freed 1,000 MB (1 sweep)")
# 06:00 IST on 27 Nov: the line is about 26 Nov.
MORNING_27 = "2026-11-27T00:30:00Z"


class Health(Sandbox):
    def setUp(self):
        super().setUp()
        shutil.copy2(SOURCE / "box_health.py", self.ap / "box_health.py")
        self.mem, self.sweep = self.root / "mem.log", self.root / "sweep.log"
        self.env.update(AUTOPILOT_MEM_LOG=str(self.mem), AUTOPILOT_SWEEP_LOG=str(self.sweep),
                        AUTOPILOT_NOW=MORNING_27)
        self.mem.write_text(MEM)
        self.events.write_text(EVENTS)
        self.sweep.write_text(SWEEP)

    def health(self, *args: str, now: str | None = None) -> subprocess.CompletedProcess:
        env = dict(self.env, AUTOPILOT_NOW=now) if now else self.env
        return subprocess.run(["python3", "-I", str(self.ap / "box_health.py"), *args],
                              env=env, capture_output=True, text=True, timeout=60)

    def shown(self, day: str) -> str:
        done = self.health("--day", day)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def lines(self) -> list[str]:
        return [x for x in self.notes().splitlines() if x.startswith("### Box health")]

    def part(self, day: str, starts: str) -> str:
        found = [p for p in self.shown(day).split(" · ") if p.startswith(starts)]
        self.assertEqual(len(found), 1, self.shown(day))
        return found[0]


class Figures(Health):
    def test_the_five_figures_match_a_hand_count(self):
        """The card's first acceptance line. Each day takes its own lines, to the second."""
        # 26 Nov: 1 kill, then 2 more; the monitor's own restart in between adds none.
        self.assertEqual(self.shown("2026-11-25"), LINE_25)
        self.assertEqual(self.shown("2026-11-26"), LINE_26)
        self.assertEqual(self.shown("2026-11-27"), LINE_27)

    def test_a_restart_counts_on_the_day_it_happened_and_once(self):
        self.events.write_text(
            "2026-11-24T10:00:00Z BOOT pid1_up=60s oom_kill=0\n"       # the log reaches back
            "2026-11-26T18:40:00Z BOOT pid1_up=1200s oom_kill=1\n"      # restarted 23:50 IST 26th
            "2026-11-27T05:00:00Z BOOT pid1_up=38399s oom_kill=1\n")    # the same restart, 1 s off
        self.assertEqual(self.part("2026-11-26", "restarts"), "restarts 1")
        self.assertEqual(self.part("2026-11-27", "restarts"), "restarts 0")
        # A kill the monitor finds at its start is dated by its line: when it fell is not known.
        self.assertEqual(self.part("2026-11-26", "OOM kills"), "OOM kills 0")
        self.assertEqual(self.part("2026-11-27", "OOM kills"), "OOM kills 1")

    def test_kills_the_monitor_found_when_it_started_are_counted_once(self):
        self.events.write_text(
            "2026-11-26T01:00:00Z BOOT pid1_up=60s oom_kill=2\n"        # 2 before the monitor
            "2026-11-26T02:00:00Z OOM_KILL count=3 (was 2)\n"           # 1
            "2026-11-26T03:00:00Z BOOT pid1_up=7260s oom_kill=5\n"      # 2 while it was down
            "2026-11-26T04:00:00Z BOOT pid1_up=10860s oom_kill=5\n"     # none new
            "2026-11-26T05:00:00Z BOOT pid1_up=60s oom_kill=0\n"        # the box restarted
            "2026-11-26T06:00:00Z OOM_KILL count=1 (was 0)\n"           # 1
            "2026-11-26T07:00:00Z OOM_KILL in an unforeseen form\n")    # at least 1
        self.assertEqual(self.part("2026-11-26", "OOM kills"), "OOM kills 7")
        self.assertEqual(self.part("2026-11-26", "restarts"), "restarts 2")

    def test_the_kill_counter_starts_again_after_a_restart(self):
        self.events.write_text(
            "2026-11-25T01:00:00Z BOOT pid1_up=60s oom_kill=0\n"
            "2026-11-25T02:00:00Z OOM_KILL count=4 (was 0)\n"
            "2026-11-26T05:00:00Z BOOT pid1_up=60s oom_kill=1\n")       # new box life: 1 kill
        self.assertEqual(self.part("2026-11-26", "OOM kills"), "OOM kills 1")

    def test_midnight_in_ist_divides_the_kills_and_the_restarts_to_the_second(self):
        self.events.write_text(
            "2026-11-24T10:00:00Z BOOT pid1_up=60s oom_kill=0\n"
            "2026-11-25T18:31:00Z BOOT pid1_up=60s oom_kill=0\n"       # restarted 00:00:00 IST 26th
            "2026-11-26T18:29:59Z OOM_KILL count=1 (was 0)\n"          # 23:59:59 IST 26th
            "2026-11-26T18:30:00Z OOM_KILL count=3 (was 1)\n"          # 00:00:00 IST 27th
            "2026-11-26T18:31:00Z BOOT pid1_up=60s oom_kill=0\n")      # restarted 00:00:00 IST 27th
        for day, kills, back in (("2026-11-25", 0, 0), ("2026-11-26", 1, 1), ("2026-11-27", 2, 1)):
            with self.subTest(day):
                self.assertEqual(self.part(day, "OOM kills"), f"OOM kills {kills}")
                self.assertEqual(self.part(day, "restarts"), f"restarts {back}")

    def test_a_cut_log_that_begins_with_kills_of_its_first_boots_restart_counts_them_once(self):
        boot = "2026-11-26T09:00:00Z BOOT pid1_up=23636s oom_kill=1\n"   # restarted 07:56 IST
        self.events.write_text("2026-11-26T08:00:00Z OOM_KILL count=1 (was 0)\n" + boot)
        self.assertEqual(self.part("2026-11-26", "OOM kills"), "OOM kills 1")
        self.events.write_text("2026-11-26T01:00:00Z OOM_KILL count=1 (was 0)\n" + boot)
        self.assertEqual(self.part("2026-11-26", "OOM kills"), "OOM kills 2")   # one in each

    def test_a_day_older_than_the_events_log_is_not_recorded_never_zero(self):
        line = self.shown("2026-11-24")          # the log's first line is 25 Nov, 17:30 IST
        self.assertIn(" · OOM kills, restarts and RC exits not recorded "
                      "(events.log holds nothing this old) · ", line)
        self.assertNotRegex(line, r"(OOM kills|restarts|RC exits \(link A\)) \d")
        # The monitor's first line, written after midnight, still dates a restart before it.
        self.events.write_text("2026-11-26T18:40:00Z BOOT pid1_up=1200s oom_kill=0\n")
        self.assertIn(" · OOM kills and RC exits not recorded (events.log holds nothing this old)"
                      " · restarts 1 · ", self.shown("2026-11-26"))

    def test_a_log_that_begins_inside_the_day_says_from_when(self):
        self.events.write_text("2026-11-26T07:40:34Z BOOT pid1_up=18870s oom_kill=0\n")
        self.assertEqual(self.part("2026-11-26", "RC exits"),
                         "RC exits (link A) 0 (events.log from 13:10 IST)")
        self.assertEqual(self.part("2026-11-26", "restarts"), "restarts 1")
        self.events.write_text("2026-11-25T18:30:00Z BOOT pid1_up=9s oom_kill=0\n")  # at midnight
        self.assertEqual(self.part("2026-11-26", "RC exits"), "RC exits (link A) 0")
        self.sweep.write_text("2026-11-26T07:55:34Z file 1402MB -> 696MB (9 files)\n")
        self.assertEqual(self.part("2026-11-26", "sweep freed"),
                         "sweep freed 706 MB (1 sweep, sweep.log from 13:25 IST)")

    def test_samples_that_miss_either_end_of_the_day_say_from_and_to(self):
        def peak(*stamps: str) -> str:
            self.mem.write_text("".join(f"== {s} cur=9MB anon=500MB file=1MB\n" for s in stamps))
            return self.part("2026-11-26", "peak anon")

        # Two minutes' grace at each end: samples are a minute apart.
        self.assertEqual(peak("2026-11-25T18:32:00Z", "2026-11-26T18:28:00Z"),
                         "peak anon 500 MB at 00:02 IST (2 samples)")
        self.assertEqual(peak("2026-11-25T18:32:01Z", "2026-11-26T18:27:59Z"),
                         "peak anon 500 MB at 00:02 IST (2 samples, from 00:02 IST, to 23:57 IST)")

    def test_a_day_with_no_samples_says_so(self):
        """The card's second acceptance line."""
        line = self.shown("2026-11-23")
        self.assertIn("peak anon: no samples for this day in mem.log, so the counts may miss events", line)
        self.assertNotRegex(line, r"peak anon [\d,]+ MB")
        self.mem.write_text("")
        self.assertIn("peak anon: no samples", self.shown("2026-11-26"))

    def test_a_sweep_log_that_does_not_reach_the_day_is_not_recorded_never_zero(self):
        self.assertEqual(self.part("2026-11-24", "sweep freed"),
                         "sweep freed: not recorded (sweep.log holds nothing this old)")
        self.sweep.write_text("")
        self.assertIn("not recorded", self.part("2026-11-26", "sweep freed"))
        self.sweep.unlink()
        self.assertIn("not recorded (sweep.log cannot be read", self.part("2026-11-26", "sweep freed"))

    def test_a_day_without_a_sweep_in_a_log_that_reaches_it_freed_nothing(self):
        self.sweep.write_text("2026-11-24T05:00:00Z file 1200MB -> 600MB (5 files)\n")
        self.assertEqual(self.part("2026-11-26", "sweep freed"), "sweep freed 0 MB (no sweep logged)")

    def test_a_log_that_cannot_be_read_is_said_so_never_zero(self):
        for spoil in (lambda: self.events.unlink(), lambda: self.events.write_text(""),
                      lambda: self.events.write_text("[26/11] BOOT\n")):
            spoil()
            line = self.shown("2026-11-26")
            self.assertIn("OOM kills, restarts and RC exits not known, events.log cannot be read", line)
            self.assertNotRegex(line, r"(OOM kills|restarts|RC exits) \d")
        self.mem.unlink()
        self.assertIn("peak anon not known, mem.log cannot be read", self.shown("2026-11-26"))

    def test_bytes_that_are_not_text_do_not_stop_it(self):
        self.mem.write_bytes(b"\xff\xfe junk\n" + MEM.encode())
        self.sweep.write_bytes(b"\xff\n" + SWEEP.encode())
        self.assertEqual(self.shown("2026-11-26"), LINE_26)


class Writing(Health):
    def test_two_starts_on_one_day_append_one_line(self):
        first = self.health(now="2026-11-26T18:30:00Z")           # 00:00 IST 27th
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(first.stdout.strip(), self.lines()[0])
        for later in ("2026-11-26T18:31:00Z", "2026-11-27T18:29:59Z"):
            again = self.health(now=later)
            self.assertEqual(again.returncode, 0, again.stderr)
            self.assertIn("already there", again.stdout)
        self.assertEqual(len(self.lines()), 1)
        self.health(now="2026-11-27T18:30:00Z")                   # 00:00 IST 28th: a new day
        self.assertEqual([x[:31] for x in self.lines()],
                         ["### Box health 2026-11-26 (IST ", "### Box health 2026-11-27 (IST "])

    def test_the_line_is_about_the_day_before_in_ist(self):
        self.health(now="2026-11-26T18:29:59Z")                   # 23:59:59 IST 26th
        self.assertEqual(self.lines(), [LINE_25])
        self.health(now="2026-11-26T18:30:00Z")                   # midnight
        self.assertEqual(self.lines(), [LINE_25, LINE_26])

    def test_the_log_keeps_what_it_held_and_gains_the_line_alone(self):
        quoted = "- a summary that quotes ### Box health 2026-11-26 (IST day) mid-line"
        for held, expected in (("", f"{LINE_26}\n"),
                               (quoted, f"{quoted}\n\n{LINE_26}\n"),
                               (f"{quoted}\n", f"{quoted}\n\n{LINE_26}\n"),
                               (f"{quoted}\n\n", f"{quoted}\n\n{LINE_26}\n")):
            with self.subTest(held[-6:]):
                self.owner.write_text(held)
                self.health()
                self.assertEqual(self.owner.read_text(), expected)

    def test_a_line_for_the_day_before_is_not_taken_for_todays(self):
        self.owner.write_text(LINE_25 + "\n")
        self.health()
        self.assertEqual(len(self.lines()), 2)

    def test_starts_at_the_same_moment_append_one_line(self):
        self.owner.write_text("- an old entry\n" * 200_000)       # slow enough to read to overlap
        env = self.env
        running = [subprocess.Popen(["python3", "-I", str(self.ap / "box_health.py")], env=env,
                                    stdout=subprocess.DEVNULL) for _ in range(12)]
        self.assertEqual([p.wait(timeout=60) for p in running], [0] * 12)
        self.assertEqual(len(self.lines()), 1)

    def test_nothing_else_is_written(self):
        """The card's third line: no new log, no state file, no cache; ~/devbox only read."""
        def snapshot():
            return {str(p.relative_to(self.root)): sha256(p.read_bytes()).hexdigest()
                    for p in self.root.rglob("*") if p.is_file()}

        before = snapshot()
        self.assertEqual(self.health("--day", "2026-11-26").returncode, 0)
        self.assertEqual(snapshot(), before, "--day writes nothing")
        self.assertEqual(self.health().returncode, 0)
        after = snapshot()
        self.assertEqual(set(after), set(before))
        self.assertEqual([name for name in after if after[name] != before[name]], ["SESSION_LOG.md"])
        self.assertFalse(list(self.root.rglob("__pycache__")))

    def test_a_log_it_cannot_write_is_said_and_fails(self):
        self.owner.unlink()
        self.owner.mkdir()
        done = self.health()
        self.assertEqual(done.returncode, 1)
        self.assertIn("the line for 2026-11-26 is not written", done.stderr)


class Autopilot(Health):
    def setUp(self):
        super().setUp()
        self.make_repo()
        self.events.write_text("")        # the runner judges events by the real clock
        self.quiet_log()                  # one restart, a day old, already seen

    def test_the_health_command_writes_once_and_prints_a_day(self):
        for _ in range(2):
            done = self.ap_sh("health")
            self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(len(self.lines()), 1)
        shown = self.ap_sh("health", "--day", "2026-11-25")
        self.assertIn("### Box health 2026-11-25 (IST day)", shown.stdout)
        self.assertEqual(len(self.lines()), 1)
        self.owner.unlink()
        self.owner.mkdir()
        self.assertEqual(self.ap_sh("health").returncode, 1)

    def test_start_writes_it_even_when_a_box_event_refuses_the_start(self):
        self.line("OOM_KILL", text="count=1 (was 0)")
        self.assertEqual(self.ap_sh("start").returncode, 1)
        self.assertEqual(len(self.lines()), 1)
        self.assertFalse(self.running())

    def test_the_runner_writes_it_again_before_each_phase(self):
        """A run that crosses midnight: here the line goes during phase 1, as a new day's would
        be missing, and phase 2 finds it written."""
        self.scenario("phase1.sh", 'sed -i "/^### Box health /d" "$AUTOPILOT_OWNER_LOG"; finish DONE')
        self.scenario("phase2.sh", 'grep -c "^### Box health " "$AUTOPILOT_OWNER_LOG" > "$SCEN/seen2"; '
                                   "finish NOTHING_LEFT")
        self.run_autopilot()
        self.assertEqual(self.launched(), 2, self.runner_log())
        self.assertEqual((self.scen / "seen2").read_text().strip(), "1")
        self.assertEqual(len(self.lines()), 1)

    def test_a_line_that_cannot_be_written_stops_nothing(self):
        script(self.ap / "box_health.py", "raise SystemExit('broken on purpose')\n")
        self.scenario("phase1.sh", "commit; finish DONE")
        self.run_autopilot()
        self.assertEqual((self.launched(), self.unpushed()), (2, 0), self.runner_log())
        self.assertIn("box health line not written (exit 1): broken on purpose", self.runner_log())
        self.assertEqual(self.lines(), [])

    def test_a_line_that_hangs_is_given_up_and_the_phases_go_on(self):
        script(self.ap / "box_health.py", "import time\ntime.sleep(300)\n")
        self.env["AUTOPILOT_HEALTH_LIMIT_S"] = "1"
        self.scenario("phase1.sh", "commit; finish DONE")
        self.run_autopilot()
        self.assertEqual((self.launched(), self.unpushed()), (2, 0), self.runner_log())
        self.assertIn("box health line not written (exit 124)", self.runner_log())


if __name__ == "__main__":
    unittest.main()
