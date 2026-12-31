"""CI-1, part 3: the two goals (goals.py), and the push gate's trial steps (prepush-suite.sh).

Nothing is read from production or GitHub: both are made up. What must hold: a goal is missed only by what
the card says misses it, it is said once until it was met in between, an unread goal is tried again, and the
trial's steps run around the suite without ever changing its verdict.
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1]
IST = timezone(timedelta(hours=5, minutes=30))
SUNDAY = datetime(2027, 1, 3, 19, 0, tzinfo=IST)


def load():
    spec = importlib.util.spec_from_file_location("goals_under_test", SOURCE / "goals.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def record(ms, path="/portfolio", status=200, t="2027-01-02T10:00:00"):
    return {"method": "GET", "path": path, "status": status, "ms": ms, "t": t}


def run(minutes, conclusion="success", created="2027-01-02T10:00:00Z", attempt=1):
    end = datetime.fromisoformat(created.replace("Z", "+00:00")) + timedelta(minutes=minutes)
    return {"created_at": created, "updated_at": end.isoformat(), "conclusion": conclusion, "run_attempt": attempt}


class Goals(unittest.TestCase):
    def setUp(self):
        self.m = load()

    def test_a_page_at_500_ms_misses_and_only_the_two_pages_opens_count(self):
        missed, said = self.m.pages([record(499), record(500, "/ui/bootstrap"), record(9000, "/health"),
                                     record(9000, status=500), record(9000, t="2026-12-01T00:00:00")], SUNDAY)
        self.assertTrue(missed)
        self.assertIn("1 of 2 opens", said)
        self.assertFalse(self.m.pages([record(499)], SUNDAY)[0])
        self.assertIsNone(self.m.pages([], SUNDAY)[0])

    def test_ci_is_the_p90_of_the_weeks_whole_runs(self):
        runs = [run(4)] * 9 + [run(20), run(60, "cancelled"), run(60, attempt=2), run(60, created="2026-12-01T00:00:00Z")]
        self.assertEqual(self.m.ci(runs, SUNDAY), (False, "ci: p90 4.0 min over 10 run(s), goal under 5"))
        self.assertTrue(self.m.ci([run(5)], SUNDAY)[0])
        self.assertIsNone(self.m.ci([], SUNDAY)[0])


class PartialRead(unittest.TestCase):
    """measure() itself, with production and GitHub made up."""

    def measured(self, records, notes):
        m = load()
        m.prod_triage.railway_target_ok = lambda: None
        m.prod_triage.http_read = lambda since, days, now: (records, notes)
        m.github_check = lambda: (_ for _ in ()).throw(RuntimeError("no GitHub here"))
        found, unread = m.measure(SUNDAY)
        return found["pages"][0], unread

    def test_a_part_with_no_slow_open_does_not_count_as_met(self):
        part = ["a deployment's log is partial"]
        self.assertIsNone(self.measured([record(100)], part)[0])
        self.assertTrue(self.measured([record(900)], part)[0])
        self.assertIs(self.measured([record(100)], [])[0], False)
        self.assertIn(part[0], self.measured([record(100)], part)[1])

    def test_an_open_that_was_not_answered_is_said(self):
        said = load().pages([record(100), record(10000, status=499)], SUNDAY)[1]
        self.assertIn("1 not answered 200 left out", said)


class Told(unittest.TestCase):
    def setUp(self):
        self.m = load()
        self.m.AP = Path(tempfile.mkdtemp(prefix="goals-"))
        (self.m.AP / "INBOX.md").write_text("# Inbox\n\n## New\n\n## Taken\n")
        self.found, self.unread = {}, []
        self.m.measure = lambda now: (self.found, self.unread)

    def lines(self):
        return (self.m.AP / "INBOX.md").read_text().count("A goal is missed")

    def week(self):
        return json.loads((self.m.AP / "flags" / "goals.json").read_text())["week"]

    def test_a_miss_is_said_once_until_the_goal_was_met_again(self):
        self.found = {"ci": (True, "ci: slow")}
        for _ in range(2):
            self.assertEqual(self.m.run(SUNDAY)[0], 0)
        self.assertEqual(self.lines(), 1)
        self.found = {"ci": (None, "ci: no run")}                   # nothing judged: still the same miss
        self.m.run(SUNDAY)
        self.found = {"ci": (True, "ci: slow")}
        self.m.run(SUNDAY)
        self.assertEqual(self.lines(), 1)
        self.found = {"ci": (False, "ci: quick")}
        self.m.run(SUNDAY)
        self.found = {"ci": (True, "ci: slow")}
        self.m.run(SUNDAY)
        self.assertEqual(self.lines(), 2)

    def test_the_week_is_done_only_when_both_were_read(self):
        self.unread = ["pages not read (RuntimeError: no)"]
        self.assertEqual(self.m.main(["--if-due"], SUNDAY), 1)
        self.assertEqual(self.week(), "")
        self.unread = []
        self.assertEqual(self.m.main(["--if-due"], SUNDAY + timedelta(minutes=30)), 0)
        self.assertEqual(self.week(), "")                           # asked again the same day: not tried
        self.assertEqual(self.m.main(["--if-due"], SUNDAY + timedelta(days=1)), 0)
        self.assertEqual(self.week(), "2027-01-03")
        self.found = {"ci": (True, "ci: slow")}
        self.m.main(["--if-due"], SUNDAY + timedelta(days=6))       # Saturday: the same week
        self.assertEqual(self.lines(), 0)
        self.m.main(["--if-due"], SUNDAY + timedelta(days=7))
        self.assertEqual(self.lines(), 1)

    def test_a_look_writes_nothing(self):
        self.found = {"ci": (True, "ci: slow")}
        self.assertEqual(self.m.run(SUNDAY, look=True), (0, "ci: slow"))
        self.assertEqual(self.lines(), 0)
        self.assertFalse((self.m.AP / "flags").exists())

    def test_it_is_in_the_sunday_slot(self):
        spec = importlib.util.spec_from_file_location("evening_under_test", SOURCE / "evening.py")
        evening = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(evening)
        self.assertIn("goals.py", [script for script, _ in evening.SUNDAY])


class TrialStepsAroundTheSuite(unittest.TestCase):
    """prepush-suite.sh, run for real in a made-up product whose suite and ci_trial.py write what they got."""

    def gate(self, suite_exit: int, trial_exit: int, with_trial: bool = True,
             secret_hit: bool = False) -> tuple[int, list[str]]:
        root = Path(tempfile.mkdtemp(prefix="goals-gate-"))
        ap, home, work, calls = root / "ap", root / "home", root / "work", root / "calls"
        for folder in (ap, home, work / "scripts" / "ci"):
            folder.mkdir(parents=True)
        (ap / "prepush-suite.sh").write_text((SOURCE / "prepush-suite.sh").read_text())
        (ap / "autopilot.sh").write_text("#!/bin/sh\nexit 0\n")
        (ap / "autopilot.sh").chmod(0o755)
        if secret_hit:                    # the scanner's stand-in: the hooks are as committed, the range is not clean
            (ap / "scan_secrets.py").write_text("import sys\nsys.exit(1 if '--range' in sys.argv else 0)\n")
        (ap / "config.py").write_text(
            "print('CFG_SUITE=(bash -c \"echo suite >> %s; exit %d\")')\n"
            "print('CFG_SUITE_TIMEOUT=30'); print('CFG_SUITE_LOG='); print('CFG_STATE_DIR=%s')\n"
            % (calls, suite_exit, ap))
        if with_trial:
            (work / "scripts" / "ci" / "ci_trial.py").write_text(
                "import sys\nopen(%r, 'a').write(' '.join(sys.argv[1:]) + '\\n')\nsys.exit(%d)\n"
                % (str(calls), trial_exit))
        env = {"PATH": "/usr/local/bin:/usr/bin:/bin", "HOME": str(home), "GIT_CEILING_DIRECTORIES": str(root)}
        for args in (["init", "-q"], ["add", "-A"],
                     ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "x",
                      "--allow-empty"]):
            subprocess.run(["git", *args], cwd=work, env=env, check=True, capture_output=True, timeout=60)
        self.sha = subprocess.run(["git", "rev-parse", "HEAD"], cwd=work, env=env, capture_output=True,
                                  text=True, check=True).stdout.strip()
        self.ap = ap
        done = subprocess.run(["bash", str(ap / "prepush-suite.sh")], cwd=work, env=env, capture_output=True,
                              text=True, timeout=60)
        return done.returncode, calls.read_text().splitlines() if calls.exists() else []

    def test_github_gets_the_commit_before_the_suite_and_the_verdict_after_it(self):
        code, calls = self.gate(suite_exit=1, trial_exit=0)
        self.assertEqual(code, 1)
        self.assertEqual(calls, [f"start {self.sha}", "suite", f"box {self.sha} 1 {self.ap}/last_suite.log"])

    def test_a_commit_with_a_secret_never_reaches_github(self):
        self.assertEqual(self.gate(suite_exit=0, trial_exit=0, secret_hit=True), (8, []))

    def test_a_failing_trial_step_changes_nothing(self):
        self.assertEqual(self.gate(suite_exit=0, trial_exit=1)[0], 0)

    def test_a_product_without_the_script_has_no_trial(self):
        self.assertEqual(self.gate(suite_exit=0, trial_exit=0, with_trial=False), (0, ["suite"]))


if __name__ == "__main__":
    unittest.main()
