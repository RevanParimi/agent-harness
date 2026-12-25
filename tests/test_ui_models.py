"""The Models page's data (SCR-13): ui/models.py on an invented estimator database. No real run, task or figure."""
from __future__ import annotations

import gzip
import json
import sys
import tempfile
import threading
import unittest
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
from unittest import mock
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "ui"), str(ROOT / "tests")]

import est_calib  # noqa: E402
import models  # noqa: E402
import server  # noqa: E402
from test_ui_points import Estimator  # noqa: E402

IDS = {"opus": "claude-opus-5-6", "sonnet": "claude-sonnet-5-6", "haiku": "claude-haiku-5-5"}
TABLES = """
CREATE TABLE est7_factors(job, model, base, measure, basis, factor, low, high, tasks, runs, undrawn, why, made_at);
CREATE TABLE est7_sizes(job, size, task, model, base, measure, runs, passed_as_graded, passed_corrected, each, factor_every_run);
CREATE TABLE est7_spread(job, model, base, measure, between_tasks, between_tries, chance, tasks, tries, width_now, tasks_needed, tries_needed, tasks_passes_too, tries_passes_too);
CREATE TABLE est7_grades(folder, task, model, try, was, passed, why);
CREATE TABLE est7_dollars(job, model, basis, passed, dollars_a_passed_result);
"""
MADE = "2027-03-10T20:00:00Z"
SIZES = (1, 2, 3, 5)
# units of a run at 1 point; how often it passes is said run by run
USE = {"opus": .1, "sonnet": .11, "haiku": .25}
CARDS = {f"{job}-{n}": {"job": job, "size": n, "card": f"# The {job} of a <b>part {n}</b>\n\nDo it."} for job in ("plan", "build", "review") for n in SIZES}
WHY = "The card can be read in two ways"


class Compared(Estimator):
    """Three jobs, four tasks each, three tries by each of three models. In build-3 two tries of Opus and one of Haiku failed by a wrong grade; Haiku also failed all of build-5."""

    def __init__(self, folder: Path, factors: bool = True, tables: bool = True):
        super().__init__(folder)
        if tables:
            self.compare(factors)

    @classmethod
    def beside(cls, path: Path) -> Path:
        """The same runs in a database that is there already."""
        est = cls.__new__(cls)
        est.path, est.n, est.sizes = path, 99, True
        est.compare()
        return path

    def compare(self, factors: bool = True):
        self.runs = 0
        with self.db() as db:
            db.execute(est_calib.TABLE)
        for job in ("plan", "build", "review"):
            for n in SIZES:
                for model in IDS:
                    for k in (1, 2, 3):
                        failed = job == "build" and (n == 5 and model == "haiku" or n == 3 and (model, k) in (("opus", 1), ("opus", 2), ("haiku", 1)))
                        self.run(f"{job}-{n}", model, k, passed=int(not failed), units=USE[model] * n * (1 + k / 10))
        if factors:
            self.work_out()

    def run(self, task, model, k, passed=1, units=.2, excluded=None, minutes=5, detail=None, **more):
        self.runs += 1
        job, size = task.split("-")
        if detail is None:
            detail = {"build": "test_a.py: 14 ran, 0 failed; test_b.py: 20 ran, " + ("0 failed" if passed else "2 failed test_one test_two"),
                      "plan": "4 of 6 points, 4 needed: + - + - + +", "review": "fault named" if passed else "fault not named"}[job]
        self.add("est3_runs", **{**dict(folder=f"c{self.runs:04}", task=task, job=job, size=int(size), model=model, model_id=IDS[model], effort="high", attempt=1,
                                        started=f"2027-03-09T{self.runs % 24:02}:00:00Z", finished=f"2027-03-09T{self.runs % 24:02}:30:00Z",
                                        fresh_input=1, cache_write_5m=20, cache_write_1h=300, cache_read=400_000, output=4000, units=units * .9, units_cold=units,
                                        calls=7, working_s=minutes * 60, session_s=minutes * 70, passed=passed, detail=detail, excluded=excluded, nudged=0), "try": k, **more})

    def work_out(self):
        """The est7_ tables as est_factors.py writes them; only the page's reading of them is tested, so the ranges are invented."""
        with self.db() as db:
            db.executescript(TABLES)
            for job, model, factor, low, high in (("plan", "sonnet", 1.1, .8, 1.5), ("plan", "haiku", .7, .5, .9), ("build", "sonnet", .94, .7, 1.2), ("build", "haiku", 3.4, 2.4, 7.4),
                                                  ("review", "sonnet", 1.3, 1.2, 1.4), ("review", "haiku", 1.8, 1.6, 2.1)):
                for measure, more in (("units", 0), ("hours", .1)):
                    for basis in ("as graded", "corrected", "every run"):
                        less = .3 if job == "build" and basis == "as graded" else 0
                        db.execute("INSERT INTO est7_factors VALUES(?, ?, 'opus', ?, ?, ?, ?, ?, 4, 24, ?, NULL, ?)", (job, model, measure, basis, factor + more - less, low - less, high, .07 if less else 0, MADE))
                    need = {"review": "[0, 4]", "plan": "[12, 16]", "build": "null" if model == "haiku" else "[6, 8]"}[job]
                    db.execute("INSERT INTO est7_spread VALUES(?, ?, 'opus', ?, .1, .1, ?, 4, 3, 1.3, 5, NULL, ?, 'null')", (job, model, measure, .01 if model == "haiku" else .4, need))
                for i, basis in enumerate(("as graded", "corrected")):
                    db.execute("INSERT INTO est7_dollars VALUES(?, ?, ?, 12, ?)", (job, model, basis, {"sonnet": .6, "haiku": .05}[model] + i / 100))
            for job, passed in (("plan", 1.2), ("build", 1.5), ("review", .9)):
                db.execute("INSERT INTO est7_dollars VALUES(?, 'opus', 'corrected', 12, ?)", (job, passed))
            db.execute("""INSERT INTO est7_grades SELECT folder, task, model, "try", 0, 1, ? FROM est3_runs WHERE task = 'build-3' AND passed = 0""", (WHY,))
            db.execute("""INSERT INTO est7_sizes SELECT r.job, r.size, r.task, r.model, 'opus', m.name, COUNT(*), SUM(r.passed), SUM(r.passed),
                AVG(CASE m.name WHEN 'units' THEN r.units_cold ELSE r.working_s / 3600.0 END), CASE r.model WHEN 'opus' THEN 1 WHEN 'haiku' THEN 2.5 ELSE 1.1 END
                FROM est3_runs r, (SELECT 'units' AS name UNION SELECT 'hours') m WHERE r.excluded IS NULL GROUP BY r.task, r.model, m.name""")


class Data(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        cards = mock.patch.object(models, "CARDS", CARDS)
        cards.start()
        self.addCleanup(cards.stop)

    def data(self, est=None, **how):
        self.est = est or getattr(self, "est", None) or Compared(self.folder)
        return models.models_data(self.est.path, **how)

    def job(self, name, got=None):
        return next(j for j in (got or self.data())["jobs"] if j["job"] == name)

    def test_it_names_the_models_the_base_first_and_when_they_ran(self):
        got = self.data()
        self.assertEqual((got["base"], got["models"], got["effort"]), ("opus", [{"key": k, "id": IDS[k], "over": None} for k in ("opus", "sonnet", "haiku")], ["high"]))
        self.assertEqual((got["from"][:10], got["to"][:10], got["made_at"]), ("2027-03-09", "2027-03-09", MADE))
        self.assertEqual([j["job"] for j in got["jobs"]], ["plan", "build", "review"])

    def test_a_job_adds_up_every_counted_run_of_a_model(self):
        opus = self.job("build")["models"]["opus"]
        self.assertEqual((opus["runs"], opus["graded"], opus["passed"]), (12, 10, 12))
        used = sum(.1 * n * (1 + k / 10) for n in SIZES for k in (1, 2, 3))
        self.assertAlmostEqual(opus["units"], used / 12)
        self.assertAlmostEqual(opus["hours"], 5 / 60)
        self.assertEqual((opus["tokens"], opus["calls"]), (404_321, 7))

    def test_what_a_passed_result_took_pays_for_the_failed_tries_too(self):
        haiku = self.job("build")["models"]["haiku"]
        self.assertEqual((haiku["runs"], haiku["graded"], haiku["passed"]), (12, 8, 9))
        self.assertAlmostEqual(haiku["result"]["units"], haiku["units"] * 12 / 9)
        self.assertAlmostEqual(haiku["result"]["hours"], 5 / 60 * 12 / 9)

    def test_no_passed_result_has_no_figure(self):
        est = Compared(self.folder)
        with est.db() as db:
            db.execute("UPDATE est3_runs SET passed = 0 WHERE model = 'haiku'")
            db.execute("DELETE FROM est7_grades")
        self.assertEqual(self.job("plan", self.data(est))["models"]["haiku"]["result"], {"units": None, "hours": None})

    def test_the_units_are_those_the_factor_was_made_of(self):
        """The first call is counted as if nothing had been in the cache (units_cold), as est_factors.py does: a run before it would else make it look cheaper."""
        run = self.job("build")["tasks"][0]["models"]["opus"]["runs"][0]
        self.assertAlmostEqual(run["units"], .11)

    def test_a_run_that_does_not_count_is_in_no_figure_and_is_counted_apart(self):
        est = Compared(self.folder)
        est.run("build-1", "opus", 2, units=99, excluded="usage limit")
        est.run("build-1", "opus", 2, units=99, excluded="usage limit")
        est.run("plan-1", "opus", 2, units=99, excluded="driver stopped")
        got = self.data(est)
        self.assertEqual(got["left"], {"usage limit": 2, "driver stopped": 1})
        self.assertEqual((self.job("build", got)["models"]["opus"]["runs"], len(self.job("build", got)["tasks"][0]["models"]["opus"]["runs"])), (12, 3))
        self.assertLess(self.job("build", got)["models"]["opus"]["units"], 1)

    def test_a_factor_stands_beside_the_one_as_first_graded(self):
        factors = self.job("build")["models"]["sonnet"]["factors"]
        self.assertEqual(factors["units"]["now"], {"factor": .94, "low": .7, "high": 1.2, "tasks": 4, "undrawn": 0})
        self.assertAlmostEqual(factors["units"]["graded"]["factor"], .64)
        self.assertAlmostEqual(factors["hours"]["now"]["factor"], 1.04)
        self.assertEqual(self.job("build")["models"]["opus"]["factors"], {})

    def test_without_corrected_grades_the_factor_is_the_one_as_graded(self):
        est = Compared(self.folder)
        with est.db() as db:
            db.execute("DELETE FROM est7_factors WHERE basis = 'corrected'")
            db.execute("DELETE FROM est7_dollars WHERE basis = 'corrected' AND model != 'opus'")
            db.execute("DELETE FROM est7_grades")
        sonnet = self.job("build", self.data(est))["models"]["sonnet"]
        self.assertAlmostEqual(sonnet["factors"]["units"]["now"]["factor"], .64)
        self.assertEqual((sonnet["graded"], sonnet["passed"], sonnet["dollars"]), (12, 12, .6))

    def test_a_factor_that_was_not_measured_says_why(self):
        est = Compared(self.folder)
        with est.db() as db:
            db.execute("UPDATE est7_factors SET factor = NULL, low = NULL, high = NULL, why = 'no passed result' WHERE job = 'build' AND model = 'haiku'")
        self.assertEqual(self.job("build", self.data(est))["models"]["haiku"]["factors"]["units"]["now"], {"why": "no passed result"})

    def test_how_many_tasks_it_takes_to_be_sure(self):
        got = self.data()
        self.assertEqual(self.job("build", got)["models"]["sonnet"]["enough"]["units"], {"held": 4, "tasks": [6, 8], "tries": False, "differs": False})
        self.assertEqual(self.job("review", got)["models"]["sonnet"]["enough"]["units"]["tasks"], [0, 4])
        self.assertEqual(self.job("build", got)["models"]["haiku"]["enough"]["hours"], {"held": 4, "tasks": None, "tries": False, "differs": True})

    def test_a_task_has_its_name_its_size_every_try_and_what_decided(self):
        tasks = self.job("build")["tasks"]
        self.assertEqual([(t["id"], t["size"], t["title"]) for t in tasks], [(f"build-{n}", n, f"The build of a <b>part {n}</b>") for n in SIZES])
        cell = tasks[2]["models"]["opus"]
        self.assertAlmostEqual(cell["units"], .1 * 3 * 1.2)
        self.assertEqual(cell["factor"], {"units": 1, "hours": 1})
        self.assertEqual([(r["try"], r["graded"], r["passed"]) for r in cell["runs"]], [(1, 0, 1), (2, 0, 1), (3, 1, 1)])
        self.assertEqual({k: cell["runs"][0][k] for k in ("tokens", "calls", "said")}, {"tokens": 404_321, "calls": 7, "said": {"tests": 34, "failed": 2}})
        self.assertEqual(self.job("plan")["tasks"][0]["models"]["opus"]["runs"][0]["said"], {"points": 4, "of": 6, "needed": 4})
        self.assertEqual(self.job("review")["tasks"][0]["models"]["opus"]["runs"][0]["said"], {"text": "fault named"})

    def test_a_task_without_a_card_here_keeps_its_id(self):
        with mock.patch.object(models, "CARDS", {}):
            self.assertIsNone(self.job("build")["tasks"][0]["title"])

    def test_the_corrected_grades_are_all_named_with_their_reason(self):
        self.assertEqual([(g["task"], g["model"], g["try"], g["was"], g["passed"], g["why"]) for g in self.data()["grades"]],
                         [("build-3", "opus", 1, 0, 1, WHY), ("build-3", "opus", 2, 0, 1, WHY), ("build-3", "haiku", 1, 0, 1, WHY)])

    def test_dollars_are_those_of_the_same_grades_as_the_factor(self):
        self.assertEqual({k: m["dollars"] for k, m in self.job("build")["models"].items()}, {"opus": 1.5, "sonnet": .61, "haiku": .060000000000000005})

    def test_the_same_job_in_our_own_stories_is_the_middle_of_those_that_had_it(self):
        est = Compared(self.folder)
        for i, size in enumerate((10, 20, 60)):
            est.story(f"WEB-{i}", size, 3, jobs={"build": size})
            est.add("est_jobs", task=f"WEB-{i}", job="build", units=size / 10, working_s=size * 60)
        est.story("WEB-8", 10, 3, jobs={"build": 1}, finished=0)
        est.add("est_jobs", task="WEB-8", job="build", units=1000, working_s=1)
        est.add("est_jobs", task="WEB-0", job="review", units=0, working_s=0)
        got = self.data(est)
        self.assertEqual(self.job("build", got)["story"], {"n": 3, "units": 2, "hours": 20 / 60, "effort": {}})
        self.assertIsNone(self.job("review", got)["story"])

    def test_how_long_a_call_in_our_own_stories_is_and_at_what_effort_they_ran(self):
        est = Compared(self.folder)
        for i, (effort, units, calls) in enumerate((("xhigh", 3, 10), ("high", 1, 30))):
            est.story(f"WEB-{i}", 4, 3, jobs={"build": 4})
            est.add("est_jobs", task=f"WEB-{i}", job="build", units=units, working_s=60, effort=effort, calls=calls, fresh_input=0, cache_write_5m=0, cache_write_1h=0, cache_read=4_000_000, output=9_000_000)
        est.story("WEB-8", 10, 3, jobs={"build": 1}, finished=0)
        est.add("est_jobs", task="WEB-8", job="build", units=9, working_s=60, effort="low", calls=1, fresh_input=0, cache_write_5m=0, cache_write_1h=0, cache_read=9_000_000, output=0)
        got = self.data(est)
        self.assertEqual((got["prompt"], self.job("build", got)["story"]["effort"]), (200_000, {"xhigh": .75, "high": .25}))

    def test_who_graded_who_corrected_and_a_price_that_jumps(self):
        got = self.data()
        self.assertEqual((got["grader"], got["corrected_by"], [m["over"] for m in got["models"]], got["prompt"]), (None, None, [None] * 3, None))       # nothing beside the database
        (self.folder / "calib").mkdir()
        (self.folder / "config.json").write_text(json.dumps({"calib": {"dir": str(self.folder / "calib"), "grader": "claude-opus-5-6"}}))
        (self.folder / "calib" / "regrades.json").write_text(json.dumps({"checked": "WEB-50, 2027-03-10, by its tests", "kept": {"c0001": "a fault of its own"}}))
        (self.folder / "prices.json").write_text(json.dumps({"claude-opus-5-6": {"input": 4}, "claude-haiku-5-5": {"input": .1, "over": {"prompt": 100_000, "input": .5}}}))
        self.est.story("WEB-50", 3, 3, model="claude-sonnet-5-6")
        got = self.data()
        self.assertEqual((got["grader"], got["corrected_by"], [m["over"] for m in got["models"]]), ("opus", "sonnet", [None, None, {"prompt": 100_000, "times": 5}]))
        self.assertEqual([r["kept"] for r in self.job("plan", got)["tasks"][0]["models"]["opus"]["runs"]], [True, False, False])
        (self.folder / "calib" / "regrades.json").write_text(json.dumps({"checked": "by hand"}))
        self.assertIsNone(self.data()["corrected_by"])
        seen = self.data()["seen"]
        (self.folder / "config.json").write_text(json.dumps({"calib": {"grader": "claude-sonnet-5-6"}}))
        self.assertEqual(self.data(seen=seen)["grader"], "sonnet")                # a changed file beside the database is a new reading
        seen = self.data()["seen"]
        (self.folder / "prices.json").write_text("{}")
        self.assertEqual([m["over"] for m in self.data(seen=seen)["models"]], [None] * 3)

    def test_runs_that_came_after_the_figures_are_counted(self):
        est = Compared(self.folder)
        self.assertEqual(self.data(est)["newer"], 0)
        est.run("build-1", "opus", 4)
        self.assertEqual(self.data(est)["newer"], 1)

    def test_runs_without_figures_are_shown_all_the_same(self):
        got = self.data(Compared(self.folder, factors=False))
        self.assertEqual((got["made_at"], got["grades"], got["base"], len(got["jobs"])), (None, [], None, 3))
        self.assertEqual(self.job("build", got)["models"]["haiku"]["factors"], {})
        self.assertEqual(got["models"][0]["key"], "opus")

    def test_an_estimator_that_never_compared_a_model(self):
        got = self.data(Compared(self.folder, tables=False))
        self.assertEqual((got["jobs"], got["models"], got["left"], got["newer"]), ([], [], {}, 0))

    def test_a_reading_that_is_no_newer_says_only_that(self):
        first = self.data()
        self.assertEqual({k: v for k, v in models.models_data(self.est.path, seen=first["seen"]).items() if k != "now"}, {"seen": first["seen"], "same": True})
        self.est.run("build-1", "opus", 4)
        self.assertNotIn("same", models.models_data(self.est.path, seen=first["seen"]))

    def test_figures_worked_out_again_are_a_new_reading(self):
        first = self.data()
        with self.est.db() as db:
            db.execute("UPDATE est7_factors SET made_at = '2027-03-10T21:00:00Z'")
        self.assertNotIn("same", self.data(seen=first["seen"]))

    def test_nothing_is_written(self):
        est = Compared(self.folder)
        before = est.path.read_bytes()
        self.data(est)
        self.assertEqual((est.path.read_bytes(), [p.name for p in self.folder.iterdir()]), (before, ["estimator.db"]))

    def test_the_server_answers_and_says_when_it_cannot(self):
        est = Compared(self.folder)
        for path, wanted in ((est.path, 200), (self.folder / "none.db", 503)):
            httpd = server.make_server(0, db=self.folder / "none.db", font=self.folder / "none", estimator=path)
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            try:
                with closing(HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=10)) as conn:
                    conn.request("GET", "/models.json", headers={"Accept-Encoding": "gzip"})
                    reply = conn.getresponse()
                    got = json.loads(gzip.decompress(reply.read()))
                    self.assertEqual(reply.status, wanted)
                    self.assertEqual(len(got["jobs"]), 3) if wanted == 200 else self.assertEqual(got, {"error": "The estimator’s data cannot be read."})
                    if wanted == 200:
                        conn.request("GET", "/models.json?seen=" + quote(got["seen"]))
                        self.assertTrue(json.loads(conn.getresponse().read())["same"])
                    conn.request("GET", "/models")
                    self.assertEqual(conn.getresponse().status, 200)
            finally:
                httpd.shutdown()
                httpd.server_close()


if __name__ == "__main__":
    unittest.main()
