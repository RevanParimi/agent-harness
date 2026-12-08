"""The daily production triage (owner, 8 Dec 2026).

Run: python3 -B -m unittest discover -s /home/coder/project/autopilot/tests

Production is never touched: the probe and the Railway check are replaced, and every file the
triage writes goes to a throwaway folder.
"""
from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "prod_triage.py"


def load_module(tmp: Path):
    spec = importlib.util.spec_from_file_location("prod_triage_under_test", SRC)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    m.DIR = tmp / "triage"
    m.SEEN = m.DIR / "seen.json"
    m.LAST = m.DIR / "last_run.json"
    m.PENDING = tmp / "triage-for-handoff.md"
    m.railway_target_ok = lambda: None
    return m


def alert(kind, text="Job 'daily_review' completed 1/43"):
    return {"date": "2026-12-08", "kind": kind, "severity": "warning", "delivered": True,
            "text": text, "raw_head": text + "\nsecond line"}


def error(logger, template, count=3):
    return {"logger": logger, "level": "ERROR", "template": template, "count": count,
            "first": "2026-12-08T10:00:00+00:00", "last": "2026-12-08T11:00:00+00:00",
            "tickers": 2, "sample": template}


class Triage(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.tmp = Path(self._tmp.name)
        self.m = load_module(self.tmp)
        self.data = {"alerts": [alert("job_partial_output_daily_review")],
                     "errors": [error("yfinance", "$<T>.NS: possibly delisted")],
                     "other_alerts": {"autopilot_trade": 4}, "notes": [], "error_rows": 3}
        self.m.probe = lambda since: self.data

    def tearDown(self):
        self._tmp.cleanup()

    def test_new_causes_go_to_the_handoff_once_a_day(self):
        self.assertEqual(self.m.main([]), 0)
        text = self.m.PENDING.read_text()
        self.assertIn("job_partial_output_daily_review", text)
        self.assertIn("possibly delisted", text)
        self.assertNotIn("\nsecond line", text)          # an alert's lines are joined
        self.assertNotIn("autopilot_trade 4", text.replace('"', ""))  # members' alerts: counts only
        self.m.PENDING.unlink()
        self.assertEqual(self.m.main([]), 0)              # the same day: only a status line
        self.assertFalse(self.m.PENDING.exists())

    def test_handled_causes_stay_quiet_and_unhandled_come_back(self):
        self.m.main([])
        seen = json.loads(self.m.SEEN.read_text())
        fp_alert = self.m.fp("alert", "job_partial_output_daily_review")
        self.assertIn(fp_alert, seen)
        self.assertEqual(self.m.main(["--handled", fp_alert, "FIX-059"]), 0)
        self.m.PENDING.unlink()
        self.m.main(["--force"])
        text = self.m.PENDING.read_text()
        self.assertNotIn("job_partial_output_daily_review", text.split("## Known")[0])
        self.assertIn("not yet handled", text)            # the delisting one was not marked

    def test_unknown_fingerprint_is_refused(self):
        self.assertEqual(self.m.main(["--handled", "nope", "X-1"]), 1)

    def test_a_failed_read_is_a_loud_cause_once_a_day(self):
        def boom(since):
            raise RuntimeError("probe gave no result (exit 1): not logged in")
        self.m.probe = boom
        self.assertEqual(self.m.main([]), 3)
        self.assertEqual(self.m.main([]), 3)              # tried again, written once
        text = self.m.PENDING.read_text()
        self.assertEqual(text.count("COULD NOT READ PRODUCTION"), 1)
        self.assertIn("not logged in", text)
        self.m.probe = lambda since: self.data            # the next try works and runs
        self.assertEqual(self.m.main([]), 0)
        self.assertIn("job_partial_output_daily_review", self.m.PENDING.read_text())

    def test_wrong_railway_project_is_a_cause(self):
        self.m.railway_target_ok = lambda: "railway status names responsible-motivation: stopped"
        self.assertEqual(self.m.main([]), 2)
        self.assertIn("responsible-motivation", self.m.PENDING.read_text())

    def test_a_partial_read_is_flagged(self):
        self.data["notes"] = ["app_logs unreadable: OperationalError"]
        self.m.main([])
        self.assertIn("the read was partial", self.m.PENDING.read_text())

    def test_at_most_max_causes_reach_a_phase_largest_first(self):
        self.m.MAX_CAUSES = 2
        self.data["alerts"] = []
        self.data["errors"] = [error("l", f"t{i}", count=i + 1) for i in range(5)]
        self.m.main([])
        text = self.m.PENDING.read_text()
        self.assertEqual(text.count("· ERROR log ·"), 2)
        self.assertIn("x5", text)
        self.assertIn("x4", text)
        self.assertIn("3 more cause(s)", text)

    def test_probe_reads_error_levels_only_and_caps_rows(self):
        from datetime import datetime, timezone
        captured = {}
        code = self.m.PROBE
        self.assertIn("level IN ('ERROR','CRITICAL')", code)
        self.assertIn("mode=ro", code)
        self.assertNotIn("import core", code)
        self.assertNotIn("from services", code)
        m2 = load_module(self.tmp)

        def fake_run(cmd, **kw):
            captured["cmd"] = cmd
            raise RuntimeError("stop")
        real = m2.subprocess.run
        m2.subprocess.run = fake_run
        try:
            with self.assertRaises(RuntimeError):
                m2.probe(datetime(2026, 12, 8, tzinfo=timezone.utc))
        finally:
            m2.subprocess.run = real
        import base64
        sent = base64.b64decode(captured["cmd"][2].split()[1]).decode()
        self.assertIn(f"LIMIT {self.m.MAX_ROWS}", sent)
        self.assertNotIn("__", sent.replace("__name__", ""))


if __name__ == "__main__":
    unittest.main()
