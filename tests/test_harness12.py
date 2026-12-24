"""HARNESS-12: decide.py runs beside the bash runner and only logs.

Run: python3 -B -m unittest discover -s tests -p test_harness12.py

That the runner's record says what bash did, and that decide.py given the recorded facts does the same, is
checked in every side-by-side comparison of test_decide.py. Here: nothing that goes wrong with the record
or the replay reaches the runner, a difference is named, and the story's "done" mark needs five nights.
Invented data only.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE))
sys.path.insert(0, str(SOURCE / "tests"))
import shadow as sh  # noqa: E402
import test_box_events as box  # noqa: E402
import test_decide as td  # noqa: E402

NIGHT_1 = 1_800_000_000              # an invented "now"; a day is 86,400 s


def quiet_turn(now: int, *acts: str) -> list[str]:
    return [f"turn now={now}", "look box=1 status= stopped="] + [f"act did={a}" for a in acts]


def phase(now: int, *acts: str) -> str:
    """Three turns: a quiet one, one with `acts`, and the one that ends the phase."""
    end = [f"turn now={now + 40}", "look box=1 status=DONE stopped=", "act did=ret_0"]
    return "\n".join(["phase n=1 grace=300"] + quiet_turn(now) + quiet_turn(now + 20, *acts) + end) + "\n"


def bash(script: str, **env: str) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", "-c", "set -u\n" + script], capture_output=True, text=True, timeout=60,
                          env={"PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8", **env})


def waited_for(path: Path) -> bool:
    """The replay is detached: its file, within 20 s."""
    for _ in range(200):
        if path.exists() and path.stat().st_size:
            return True
        time.sleep(0.1)
    return False


class Folder(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="shadow-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)


def run_phases(case: Folder, scenarios, spoil, stubs: str = "") -> list[list[str]]:
    """The runner's own run_phase over each scenario, its record in s<n>/shadow after `spoil` of that path."""
    side = td.SameAsBash("test_the_waiter")
    side.root = case.root
    (case.root / "ap").mkdir()
    (case.root / "ap/protocol.md").write_text("x\n")
    for n, turns in enumerate(scenarios):
        folder = case.root / f"s{n}"
        (folder / "runs").mkdir(parents=True)
        (folder / "flags").mkdir()
        spoil(folder / "shadow")
        for name, text in td.scene(turns).items():
            (folder / name).write_text(text)
    # td.bash also fails the test on a missing command or an unset variable
    td.bash(side.phase_script(300) + stubs + f"""
for i in $(seq 0 {len(scenarios) - 1}); do
  ( SCEN={case.root}/s$i CFG_STATE_DIR={case.root}/s$i FLAGS={case.root}/s$i/flags TRACE={case.root}/s$i/trace
    NOW={td.T0} T=0 PROMPT=0 BOX=1 BOXC=1 BOXL=1 BN=0 LATE=0
    run_phase 1 6 light 2>>{case.root}/stderr; say "ret $?" ) >/dev/null
done
""", case.root)
    case.assertEqual((case.root / "stderr").read_text(), "")
    return [(case.root / f"s{n}/trace").read_text().splitlines() for n in range(len(scenarios))]


class TheRunnerIsNeverAffected(Folder):
    def scenarios(self):
        idle = dict(stopped=td.T0 - 2 * 3600)
        return [[td.quiet(td.T0 + 20, limit=True), td.quiet(td.T0 + 40, status="DONE")],
                [td.quiet(td.T0 + 20 * n, **idle) for n in range(1, 4)]]

    def run_phases(self, spoil) -> list[list[str]]:
        scenarios = self.scenarios()
        traces = run_phases(self, scenarios, spoil)
        self.assertEqual(traces, [td.decided(turns, 300) for turns in scenarios])
        return traces

    def test_a_record_that_cannot_be_written_changes_nothing_and_says_nothing(self):
        self.run_phases(lambda path: path.write_text("a file where the folder should be"))

    def test_no_folder_at_all_changes_nothing(self):
        self.run_phases(lambda path: None)

    def test_the_record_needs_no_program(self):
        """A full box (no new process) still records, and the runner's own exit status is left alone."""
        (self.root / "runs").mkdir()
        (self.root / "flags").mkdir()
        (self.root / "flags/limit").touch()
        (self.root / "runs/x.exited").touch()
        script = "\n".join(td.function(n) for n in ("shadow", "shadow_now", "shadow_marks")) + f"""
PATH=/nonexistent SHADOW_FILE={self.root}/t FLAGS={self.root}/flags CFG_STATE_DIR={self.root}
shadow "act did=remind"; echo "$?"
shadow_marks x; echo "$? $SHADOW_MARKS"
shadow_now; echo "$? $SHADOW_NOW"
SHADOW_FILE={self.root}/no/such/folder; shadow "act did=remind"; echo "$?"
SHADOW_FILE=""; shadow "act did=remind"; echo "$?"
"""
        before = int(time.time())
        done = bash(script)
        self.assertEqual(done.stderr, "")
        first, marks, now, *rest = done.stdout.splitlines()
        self.assertEqual((first, marks.strip(), rest), ("0", "0 limit=1 exited=1", ["0", "0"]))
        self.assertTrue(before <= int(now.split()[1]) <= time.time() + 1, now)
        self.assertEqual((self.root / "t").read_text(), "act did=remind\n")

    def replay(self, n: int, code: str) -> str:
        """A shadow_report of its own state folder whose pinned replay is `code`; the runner's own words."""
        (self.root / f"st{n}/shadow/code").mkdir(parents=True)
        (self.root / f"st{n}/shadow/code/shadow.py").write_text(code)
        return f"CFG_ZONE=UTC CFG_STATE_DIR={self.root}/st{n}; shadow_report; echo $?\n"

    def test_a_replay_that_crashes_or_hangs_is_not_waited_for(self):
        script = td.function("shadow_report") + "\n"
        for n, broken in enumerate(("syntax error(", "import time\ntime.sleep(30)\n",
                                    "import sys\nprint('loud'); sys.exit('a replay that failed')\n")):
            script += self.replay(n, broken)
        script += f"CFG_STATE_DIR={self.root}/none; shadow_report; echo $?\n"       # no copy was made
        began = time.monotonic()
        done = bash(script)
        self.assertLess(time.monotonic() - began, 10)
        self.assertEqual((done.stdout, done.stderr), ("0\n" * 4, ""))
        self.assertTrue(waited_for(self.root / "st2/shadow/replay.err"))          # what went wrong can be read
        self.assertIn("a replay that failed", (self.root / "st2/shadow/replay.err").read_text())

    def test_the_replay_is_in_a_session_of_its_own(self):
        """The one at the end of a run must outlive the runner's tmux session, which ends right after."""
        code = "import os, sys, pathlib\npathlib.Path(sys.argv[1], 'sid').write_text(str(os.getsid(0)))\n"
        done = bash(td.function("shadow_report") + "\n" + self.replay(0, code))
        self.assertEqual(done.stderr, "")
        self.assertTrue(waited_for(self.root / "st0/shadow/sid"))
        self.assertNotEqual(int((self.root / "st0/shadow/sid").read_text()), os.getsid(0))

    def test_a_runner_is_judged_by_the_code_it_started_with(self):
        ap = self.root / "ap"
        ap.mkdir()
        for name in ("shadow.py", "decide.py"):
            (ap / name).write_text((SOURCE / name).read_text())
        fns = "\n".join(td.function(n) for n in ("shadow", "shadow_start", "shadow_report"))
        done = bash(fns + f"""
AP={ap} CFG_STATE_DIR={self.root} CFG_ZONE=UTC
shadow_start
shadow "between stop=0 n=6 max=6 kind= p0left=1 did=end:max_phases"
printf 'raise SystemExit("a later edit")\\n' > "$AP/shadow.py"; cp "$AP/shadow.py" "$AP/decide.py"
shadow_report; echo "$SHADOW_FILE"
""")
        self.assertEqual(done.stderr, "")
        record = Path(done.stdout.strip())
        self.assertRegex(record.name, r"^runner-\d{4}-\d{6}\.trace$")
        self.assertTrue(waited_for(self.root / "shadow/report.txt"))
        self.assertIn(f"{record.stem}: 1 decisions, 0 differ", (self.root / "shadow/report.txt").read_text())

    def test_a_copy_that_cannot_be_made_leaves_no_older_one_to_run(self):
        (self.root / "shadow/code").mkdir(parents=True)
        (self.root / "shadow/code/shadow.py").write_text("an earlier runner's\n")
        done = bash(td.function("shadow_start") + f"\nAP={self.root}/nowhere CFG_STATE_DIR={self.root} "
                    "CFG_ZONE=UTC\nshadow_start; echo $?")
        self.assertEqual((done.stdout, done.stderr), ("0\n", ""))
        self.assertFalse((self.root / "shadow/code/shadow.py").exists())


class TheRunnersOwnRecord(Folder):
    """run_phase's trace, read by the replay as the runner starts it: the whole chain."""

    def report_of(self, turns, stubs: str = "") -> tuple[list[str], str]:
        trace, = run_phases(self, [turns], lambda path: path.mkdir(), stubs)
        sh.write_report(self.root / "s0/shadow")
        return trace, (self.root / "s0/shadow/report.txt").read_text()

    def test_an_idle_limit_only_the_runner_has_is_named(self):
        """The real run_phase with a later limit than decide.py's: it does nothing, decide.py would act."""
        trace, text = self.report_of([td.quiet(td.T0 + 20, stopped=td.T0 - 20 * 60),
                                      td.quiet(td.T0 + 40, status="DONE")], "\nIDLE_NUDGE_MIN=30\n")
        self.assertNotIn("remind", trace)
        self.assertIn("bash: - | decide: rescue, remind", text)

    def test_a_whole_phase_has_no_difference_and_no_turn_left_out(self):
        idle = dict(stopped=td.T0 - 2 * 3600)
        trace, text = self.report_of([td.quiet(td.T0 + 20, limit=True), td.quiet(td.T0 + 40, **idle),
                                      td.quiet(td.T0 + 60, **idle), td.quiet(td.T0 + 80, status="DONE")])
        self.assertIn("alert_stuck:nothing", trace)
        self.assertRegex(text, r"(?m)^\S+: 4 turns, 0 differ$")
        self.assertIn("0 difference(s), nights with phases: 1 of 5", text)

    def test_work_outside_first_seen_as_the_alert_is_worded_is_no_difference(self):
        idle = dict(stopped=td.T0 - 2 * 3600)
        stubs = """
ASKED=0
rescue_says() { case "$2" in --busy) ASKED=1; return 1 ;; esac; [ "$ASKED" = 1 ]; }
"""
        trace, text = self.report_of([td.quiet(td.T0 + 20, **idle), td.quiet(td.T0 + 40, **idle),
                                      td.quiet(td.T0 + 60, status="DONE")], stubs)
        self.assertIn("alert_stuck:waiting", trace)
        self.assertIn("0 difference(s)", text)


class AWholeRun(box.Sandbox):
    """The real runner: shadow_start, run_phase, the push beside a phase, push_wait and the replay."""

    def test_two_phases_and_two_pushes_have_no_difference_and_each_line_in_its_own_file(self):
        for name in ("shadow.py", "decide.py"):
            shutil.copy2(SOURCE / name, self.ap / name)
        # a box slow to start the replay: the runner ends its own tmux session right after asking for the last
        # one, and that hang-up must not take it (without the guard it was lost in 1 of 20 runs)
        box.script(self.root / "bin/setsid", '#!/bin/sh\n/bin/sleep 0.5\nexec /usr/bin/setsid "$@"\n')
        self.quiet_log()
        self.make_repo()
        self.commit()                                          # pushed beside phase 1
        self.scenario("phase1.sh", "finish DONE")
        # pushed by push_wait at the end. It also makes the runner's own script longer in place, as a save
        # during a run can: a runner that outlives its session would read on there and run the new line
        self.scenario("phase2.sh", 'commit; echo ": > \'$SCEN/read_on\'" >> "$SANDBOX_AP/autopilot.sh"; '
                                   "finish NOTHING_LEFT")
        self.run_autopilot(max_phases=3)
        folder = self.ap / "shadow"

        def settled():       # the last replay outlived the tmux session: every trace judged at its final size
            traces = sorted(folder.glob("*.trace"))
            judged = len(traces) == 3 and all(
                p.with_suffix(".log").exists()
                and f"bytes={p.stat().st_size}" in p.with_suffix(".log").read_text().splitlines()[0].split()
                for p in traces)
            said = folder / "report.txt"          # written after the last .log
            return judged and said.exists() and all(
                said.stat().st_mtime_ns >= p.with_suffix(".log").stat().st_mtime_ns for p in traces)
        self.wait_for(settled, "the last replay", 30)
        report, runner = (folder / "report.txt").read_text(), next(folder.glob("runner-*.trace")).read_text()
        self.assertEqual((folder / "replay.err").read_text(), "")
        self.assertIn(": 0 difference(s), nights", report)
        self.assertNotIn("cut off", report)
        self.assertEqual(sum(line.startswith("after ") for line in runner.splitlines()), 2)   # not a phase's file
        self.assertEqual(runner.count("rc=0 did=push\n"), 2)             # the one beside a phase, and the last
        self.assertIn("waiter result=0 did=end", runner)
        self.assertEqual(self.unpushed(), 0)
        self.assertFalse((self.scen / "read_on").exists(), "the runner read on after ending its session")


class TheReport(Folder):
    def report(self) -> str:
        sh.write_report(self.root)
        return (self.root / "report.txt").read_text()

    def test_a_difference_is_named_with_both_answers(self):
        (self.root / "1225-0100-p1.trace").write_text(phase(NIGHT_1, "remind"))   # no idle turn: nothing to remind
        text = self.report()
        self.assertIn("1225-0100-p1: 3 turns, 1 differ", text)
        self.assertIn("bash: remind | decide: -", text)
        self.assertIn("DIFFERS", (self.root / "1225-0100-p1.log").read_text())

    def test_the_same_actions_are_not_called_different(self):
        (self.root / "1225-0100-p1.trace").write_text(phase(NIGHT_1))
        self.assertIn("1225-0100-p1: 3 turns, 0 differ", self.report())

    def test_a_decision_between_phases_is_compared_too(self):
        (self.root / "runner.trace").write_text(
            "between stop=0 n=1 max=6 kind= p0left=1 did=go_on\n"
            "between stop=0 n=6 max=6 kind= p0left=1 did=go_on\n")
        text = self.report()
        self.assertIn("runner: 2 decisions, 1 differ", text)
        self.assertIn("bash: go_on | decide: end:max_phases", text)

    def test_lines_cut_short_or_unreadable_do_not_stop_the_rest(self):
        (self.root / "1225-0100-p1.trace").write_bytes(b"\xff\xfe\x00 not text\nturn now=abc\n")
        (self.root / "1226-0100-p1.trace").write_text(phase(NIGHT_1) + "turn now=18000")     # cut mid-write
        (self.root / "runner.trace").write_text("between stop=0 n=\nwaiter\n\nnonsense here\n")
        text = self.report()
        self.assertIn("1226-0100-p1: 3 turns, 0 differ", text)
        self.assertIn("runner: 0 decisions, 0 differ, 3 line(s) not judged", text)

    def test_the_headline_says_when_something_was_not_judged(self):
        """"0 difference(s)" alone would read as a pass, also with a line or a whole file left out."""
        (self.root / "1225-0100-p1.trace").write_text(phase(NIGHT_1))
        (self.root / "runner.trace").write_text("waiter\n")
        (self.root / "1225-0200-p2.trace").mkdir()                  # cannot be read as a file
        self.assertIn("0 difference(s), 2 file(s) not wholly judged, nights with phases: 1 of 5",
                      self.report().splitlines()[0])

    def test_the_last_turn_of_a_phase_with_no_end_is_not_judged(self):
        """`stop now` or a killed runner can cut a turn between what it saw and what it did."""
        cut = ["phase n=1 grace=300"] + quiet_turn(NIGHT_1) + quiet_turn(NIGHT_1 + 20, "remind")
        (self.root / "1225-0100-p1.trace").write_text("\n".join(cut) + "\n")
        self.assertIn("1225-0100-p1: 1 turns, 0 differ, last turn cut off", self.report())

    def test_idle_minutes_are_counted_when_the_runner_counted_them(self):
        """The turn began at 14 min 55 s idle; the runner asked 5 s later, at 15 min, and acted."""
        stopped = NIGHT_1 - 895
        lines = ["phase n=1 grace=300", f"turn now={NIGHT_1}", "look box=1 status=", f"fact idleat={NIGHT_1 + 5}",
                 f"fact stopped={stopped}", "act did=rescue", "act did=remind",
                 f"turn now={NIGHT_1 + 20}", "look box=1 status=DONE", "act did=ret_0"]
        (self.root / "1225-0100-p1.trace").write_text("\n".join(lines) + "\n")
        self.assertIn("1225-0100-p1: 2 turns, 0 differ", self.report())

    def test_an_idle_phase_that_bash_leaves_alone_is_a_difference(self):
        """40 minutes idle and nothing done, say with a limit in bash that decide.py does not share."""
        lines = ["phase n=1 grace=300", f"turn now={NIGHT_1}", "look box=1 status=", f"fact idleat={NIGHT_1}",
                 "fact idle=40", f"turn now={NIGHT_1 + 20}", "look box=1 status=DONE", "act did=ret_0"]
        (self.root / "1225-0100-p1.trace").write_text("\n".join(lines) + "\n")
        text = self.report()
        self.assertIn("1225-0100-p1: 2 turns, 1 differ", text)
        self.assertIn("bash: - | decide: rescue, remind", text)

    def test_a_file_that_has_not_grown_is_not_judged_again(self):
        trace = self.root / "1225-0100-p1.trace"
        trace.write_text(phase(NIGHT_1, "remind"))
        first = self.report()
        self.assertIn("3 turns, 1 differ", first)
        with mock.patch.object(sh, "judge", side_effect=AssertionError("judged again")):
            self.assertEqual(self.report(), first)              # the difference and the night are kept
        with trace.open("a") as more:
            more.write(f"turn now={NIGHT_1 + 60}\nlook box=1 status=DONE\nact did=ret_0\n")
        self.assertIn("4 turns, 1 differ", self.report())

    def test_done_is_marked_at_five_nights_with_phases_and_not_before(self):
        for n in range(4):
            (self.root / f"r{n}-p1.trace").write_text(phase(NIGHT_1 + n * 86_400))
        # a second phase of the same night is no new night, nor is a phase with no turn
        (self.root / "r0-p2.trace").write_text(phase(NIGHT_1 + 600))
        (self.root / "r9-p1.trace").write_text("phase n=1 grace=300\n")
        self.report()
        self.assertFalse((self.root / "done").exists())
        (self.root / "r4-p1.trace").write_text(phase(NIGHT_1 + 4 * 86_400))
        self.assertIn("nights with phases: 5", self.report())
        self.assertTrue((self.root / "done").exists())

    def test_a_phase_that_runs_over_noon_counts_for_one_night(self):
        noon = int(time.mktime((2027, 1, 4, 12, 0, 0, 0, 0, -1)))
        (self.root / "0104-1159-p1.trace").write_text(phase(noon - 30))     # turns at 11:59:30, :50 and 12:00:10
        self.assertIn("nights with phases: 1 of 5 (2027-01-03)", self.report())

    def test_a_night_runs_from_noon_to_noon(self):
        noon = time.mktime((2027, 1, 4, 12, 0, 0, 0, 0, -1))
        self.assertEqual(sh.night(noon + 11 * 3600), sh.night(noon + 23 * 3600))    # 23:00 and 11:00
        self.assertNotEqual(sh.night(noon - 60), sh.night(noon + 60))

    def test_it_runs_as_the_runner_starts_it(self):
        (self.root / "1225-0100-p1.trace").write_text(phase(NIGHT_1))
        done = subprocess.run([sys.executable, "-I", str(SOURCE / "shadow.py"), str(self.root)],
                              capture_output=True, text=True, timeout=60)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        self.assertIn("3 turns, 0 differ", (self.root / "report.txt").read_text())

    def test_the_record_stays_out_of_the_public_repository(self):
        self.assertIn("shadow/", (SOURCE / ".gitignore").read_text().splitlines())


if __name__ == "__main__":
    unittest.main()
