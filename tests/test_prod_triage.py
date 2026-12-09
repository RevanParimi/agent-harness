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
    m.RUNS = m.DIR / "runs.jsonl"
    m.OBS = m.DIR / "observations.json"
    m.railway_target_ok = lambda: None
    m.witness = lambda: []                          # never the real Healthchecks API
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


class Observations(unittest.TestCase):
    """Detected, tasks, resolved (owner, 8 Dec 2026), and causes that outlive their task."""

    def setUp(self):
        from datetime import datetime
        self._tmp = tempfile.TemporaryDirectory()
        self.m = load_module(Path(self._tmp.name))
        self.day = "2026-12-08"
        self.m.now_ist = lambda: datetime.fromisoformat(self.day + "T12:00:00+05:30")
        self.data = {"alerts": [alert("job_partial_output_daily_review")],
                     "errors": [error("yfinance", "delisted")], "notes": [], "error_rows": 3}
        self.m.probe = lambda since: self.data
        self.fa = self.m.fp("alert", "job_partial_output_daily_review")
        self.fe = self.m.fp("error", "yfinance", "delisted")

    def tearDown(self):
        self._tmp.cleanup()

    def read(self, day, **data):
        self.day = day
        self.data.update(data)
        if self.m.PENDING.exists():
            self.m.PENDING.unlink()
        self.assertEqual(self.m.main([]), 0)
        return self.m.PENDING.read_text() if self.m.PENDING.exists() else ""

    def obs(self):
        return json.loads(self.m.OBS.read_text())

    def test_an_alert_read_again_next_day_counts_once(self):
        self.read("2026-12-08")
        self.m.main(["--handled", self.fa, "FIX-059", self.fe, "noise"])
        text = self.read("2026-12-09")                    # the same 8 Dec alert is in the window
        self.assertEqual(text, "")
        seen = json.loads(self.m.SEEN.read_text())
        self.assertEqual(seen[self.fa]["total"], 1)
        self.assertEqual(seen[self.fe]["total"], 6)       # an error row is read once per window

    def test_totals_and_resolved_after_three_good_reads(self):
        self.read("2026-12-08")
        t = self.obs()["totals"]
        self.assertEqual((t["detected"], t["open"], t["tasks"], t["resolved"]), (2, 2, 0, 0))
        self.m.main(["--handled", self.fa, "FIX-059", self.fe, "noise"])
        t = self.obs()["totals"]
        self.assertEqual((t["open"], t["tasks"], t["noise"]), (0, 1, 1))
        for d in ("2026-12-09", "2026-12-10"):
            self.read(d, alerts=[], errors=[])
        self.assertEqual(self.obs()["totals"]["resolved"], 0)
        self.read("2026-12-11", alerts=[], errors=[])
        o = self.obs()
        self.assertEqual(o["totals"]["resolved"], 1)
        c = next(c for c in o["causes"] if c["fp"] == self.fa)
        self.assertEqual((c["status"], c["task"], c["resolved_on"]), ("resolved", "FIX-059", "2026-12-11"))
        self.assertEqual(o["tasks"], {"FIX-059": [self.fa]})
        self.assertEqual(len(o["reads"]), 4)

    def test_a_failed_read_is_no_evidence_of_a_fix(self):
        self.read("2026-12-08")
        self.m.main(["--handled", self.fa, "FIX-059"])

        def boom(since):
            raise RuntimeError("down")
        self.m.probe = boom
        for d in ("2026-12-09", "2026-12-10", "2026-12-11"):
            self.day = d
            self.m.main([])
        self.assertEqual(self.obs()["totals"]["resolved"], 0)

    def test_a_cause_with_a_task_that_keeps_coming_is_shown_again(self):
        self.read("2026-12-08")
        self.m.main(["--handled", self.fa, "FIX-059", self.fe, "noise"])
        errs = [error("yfinance", "delisted")]
        al = lambda d: [dict(alert("job_partial_output_daily_review"), date=d)]
        self.assertEqual(self.read("2026-12-09", alerts=al("2026-12-09"), errors=errs), "")
        self.assertEqual(self.read("2026-12-10", alerts=al("2026-12-10"), errors=errs), "")
        text = self.read("2026-12-11", alerts=al("2026-12-11"), errors=errs)
        self.assertIn("still seen 3 days after it was handled as FIX-059", text)
        self.assertNotIn("delisted", text)                # noise is not shown again
        self.assertEqual(self.read("2026-12-12", alerts=al("2026-12-12"), errors=errs), "")
        self.assertEqual(self.obs()["totals"]["resolved"], 0)

    def test_a_handled_alert_back_with_a_different_text_is_shown_again(self):
        """8 Dec "1/43" was FIX-059; 9 Dec "42/43" is a cause left over (owner, 9 Dec 2026)."""
        self.read("2026-12-08")
        self.m.main(["--handled", self.fa, "FIX-059", self.fe, "noise"])
        al = lambda d, t: [dict(alert("job_partial_output_daily_review", t), date=d)]
        text = self.read("2026-12-09", alerts=al("2026-12-09", "Job 'daily_review' completed 42/43"))
        self.assertIn("came again with a different text after it was handled as FIX-059", text)
        self.assertIn("42/43", text)
        self.m.main(["--handled", self.fa, "FIX-061"])
        self.assertEqual(self.read("2026-12-10", alerts=al("2026-12-10", "Job 'daily_review' completed 42/43")), "")

    def test_a_witness_check_down_is_a_cause_with_its_failure_body(self):
        down = {"name": "rl_daily_review", "schedule": "30 16 * * 1-5", "tz": "Asia/Kolkata",
                "last_ping": "2026-12-09T12:07:19+00:00", "ping_type": "fail",
                "body": "partial:reviews 42/43"}
        self.m.witness = lambda: [down]
        text = self.read("2026-12-10", alerts=[], errors=[])
        self.assertIn("rl_daily_review down (Healthchecks)", text)
        self.assertIn("its last ping was a failure: partial:reviews 42/43", text)
        self.assertEqual(self.read("2026-12-10", alerts=[], errors=[]), "")    # once a day
        fw = self.m.fp("witness", "rl_daily_review")
        self.m.main(["--handled", fw, "FIX-061"])
        self.m.main(["--force"])                                               # same ping: counted once
        self.assertEqual(json.loads(self.m.SEEN.read_text())[fw]["total"], 1)
        late = dict(down, last_ping="2026-12-10T12:07:19+00:00", ping_type=None, body="")
        self.m.witness = lambda: [late]
        text = self.read("2026-12-11", alerts=[], errors=[])
        self.assertIn("no ping in time", text)                                 # a different story

    def test_an_unreadable_witness_is_a_note_not_a_failed_triage(self):
        def boom():
            raise RuntimeError("no key at /x")
        self.m.witness = boom
        text = self.read("2026-12-08")
        self.assertIn("witness unreadable: RuntimeError: no key at /x", text)
        self.assertIn("the read was partial", text)


if __name__ == "__main__":
    unittest.main()
