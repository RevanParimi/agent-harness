"""The box's side of the expiry calendar (EXPIRY-1). Throwaway files only; no real sign-in is read."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

AP = Path(__file__).resolve().parents[1]
SRC = AP / "expiry.py"
APP = Path(os.environ.get("AUTOPILOT_REPO", "/home/coder/project/StockAgent"))
PYTHON = APP / ".stockai" / "bin" / "python"
IST = timezone(timedelta(hours=5, minutes=30))
SECRET = "sk-must-never-be-printed"

# The box's Python has no YAML, and the other tests here run with it: borrow the app's, after its own.
if importlib.util.find_spec("yaml") is None:
    sys.path.extend(str(p) for p in (APP / ".stockai" / "lib").glob("python*/site-packages"))

CALENDAR = """\
warn_days: 7
items:
  - {id: credits, title: Search credits, expires: 2027-09-01, action: Buy.}
  - {id: signin_a, title: Sign-in a, expires: 2027-03-15, action: Log in., signin: a}
  - {id: signin_b, title: Sign-in b, expires: 2027-08-01, action: Log in., signin: b}
"""


class Expiry(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        repo = self.root / "repo"
        (repo / "config").mkdir(parents=True)
        (repo / "core" / "ops").mkdir(parents=True)
        (repo / "core" / "ops" / "expiry.py").write_text((APP / "core" / "ops" / "expiry.py").read_text())
        self.calendar = repo / "config" / "expiries.yaml"
        self.calendar.write_text(CALENDAR)
        spec = importlib.util.spec_from_file_location("expiry_under_test", SRC)
        self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)
        self.m.REPO = repo
        self.m.SIGNIN_FILES = {"a": self.root / "a.json", "b": self.root / "b.json"}
        self.signin("a", date(2027, 3, 15))
        self.signin("b", date(2027, 8, 1))

    def signin(self, which, ends):
        ms = int(datetime(ends.year, ends.month, ends.day, 12, tzinfo=IST).timestamp() * 1000)
        self.m.SIGNIN_FILES[which].write_text(json.dumps({"claudeAiOauth": {
            "accessToken": SECRET, "refreshToken": SECRET, "expiresAt": 1,
            "refreshTokenExpiresAt": ms}}))

    def line(self, today=date(2027, 3, 1)):
        said = self.m.line(today)
        self.assertNotIn(SECRET, said)
        self.assertNotIn("\n", said)
        return said

    def test_nothing_due_says_what_comes_next(self):
        said = self.line()
        self.assertIn("nothing within 7 days", said)
        self.assertIn("Sign-in a ends in 14 days, on 15 Mar 2027", said)

    def test_what_is_due_is_loud(self):
        said = self.line(date(2027, 3, 9))
        self.assertIn("ENDING SOON", said)
        self.assertIn("Sign-in a ends in 6 days", said)
        self.assertNotIn("Search credits", said)

    def test_a_renewed_sign_in_is_not_warned_about_and_the_stale_calendar_is_named(self):
        self.signin("a", date(2027, 4, 20))
        said = self.line(date(2027, 3, 9))
        self.assertNotIn("ENDING SOON", said)
        self.assertIn("config/expiries.yaml says 15 Mar 2027 for sign-in a, the sign-in itself says 20 Apr 2027", said)

    def test_a_sign_in_that_ends_sooner_than_the_calendar_says_is_warned(self):
        self.signin("b", date(2027, 3, 11))
        said = self.line(date(2027, 3, 9))
        self.assertIn("Sign-in b ends in 2 days", said)

    def test_an_unreadable_sign_in_keeps_the_calendars_date_and_says_so(self):
        self.m.SIGNIN_FILES["a"].write_text("{broken " + SECRET)
        said = self.line(date(2027, 3, 9))
        self.assertIn("Sign-in a ends in 6 days", said)
        self.assertIn("sign-in a's own date unreadable", said)

    def test_a_broken_calendar_is_said_never_nothing_due(self):
        self.calendar.write_text("warn_days: 7\nitems: []\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(self.m.main([]), 1)
        self.assertIn("expiries: CANNOT BE READ", out.getvalue())

    def test_status_prints_the_line_with_the_apps_python(self):
        """As autopilot.sh runs it: the app's Python, isolated, with only the environment's overrides."""
        env = {**os.environ, "AUTOPILOT_REPO": str(self.m.REPO),
               "AUTOPILOT_SIGNIN_A": str(self.root / "a.json"), "AUTOPILOT_SIGNIN_B": str(self.root / "b.json")}
        r = subprocess.run([str(PYTHON), "-I", str(SRC)], capture_output=True, text=True, env=env, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(r.stdout.startswith("expiries: "), r.stdout)
        self.assertEqual(len(r.stdout.splitlines()), 1)
        script = (AP / "autopilot.sh").read_text()
        status = script[script.index("\n  status)"):script.index("\n  check)")]
        self.assertIn('"$REPO/.stockai/bin/python" -I "$AP/expiry.py"', status)


if __name__ == "__main__":
    if not PYTHON.exists():
        sys.exit("the app's Python is missing")
    unittest.main()
