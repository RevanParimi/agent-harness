"""The model factors (HARNESS-8, EST7): invented runs, prices and models, no real data."""
import contextlib
import io
import json
import math
import random
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import est_calib as C  # noqa: E402
import est_factors as F  # noqa: E402
import estimate as M  # noqa: E402
from test_est_calib import row  # noqa: E402
from test_est_estimate import steady  # noqa: E402

IDS = {"opus": "large-1", "small": "small-1"}


def runs(job="build", factors=(0.5, 0.5, 0.5, 0.5), wobble=0.0, tries=3, failed=()):
    """Four tasks; the base uses 1 to 4 units, the other model `factors` times that; each try a little more than the last."""
    out = []
    for n, f in enumerate(factors, 1):
        for model, times in (("opus", 1.0), ("small", f)):
            for k in range(1, tries + 1):
                out.append(row(f"{job}-{n}", model, k, int((f"{job}-{n}", model, k) not in failed),
                               n * times * math.exp(wobble * (k - 2)), model_id=IDS[model], size=n, session_id=f"{job}{n}{model}{k}"))
    return out


def few_drawings(case):
    """For tests of the words and the files, which judge no count."""
    patch = mock.patch.object(F, "TIMES", 100)
    patch.start()
    case.addCleanup(patch.stop)


class Grades(unittest.TestCase):
    FAILED = {("build-1", "opus", k) for k in (1, 2, 3)}

    def test_a_correction_changes_the_factor_and_not_the_rows(self):
        rows = runs(failed=self.FAILED)
        was = [dict(r) for r in rows]
        folders = [r["folder"] for r in rows if not r["passed"]]
        got = F.corrected(rows, {"runs": {f: {"passed": 1, "why": "the card allows it"} for f in folders}})
        self.assertAlmostEqual(C.factor(rows, "build", "small", "opus")["factor"], (15 / 12) / (30 / 9))        # 30 units: 9 passed
        self.assertAlmostEqual(C.factor(got, "build", "small", "opus")["factor"], 0.5)
        self.assertEqual(rows, was)

    def test_a_correction_needs_a_counted_run_a_grade_and_a_reason(self):
        rows = [*runs(), row("build-9", folder="gone", excluded="usage limit", passed=None)]
        for name, entry in (("nobody", {"passed": 1, "why": "x"}), ("gone", {"passed": 1, "why": "x"}),
                            (rows[0]["folder"], {"passed": 1}), (rows[0]["folder"], {"passed": 2, "why": "x"}),
                            (rows[0]["folder"], {"passed": None, "why": "x"})):
            with self.assertRaises(SystemExit, msg=(name, entry)):
                F.corrected(rows, {"runs": {name: entry}})
        for grades in ({"run": {}}, {"runs": {}, "kept": {"nobody": "x"}}, {"runs": {rows[0]["folder"]: {"passed": 1, "why": "it passed already"}}}):
            with self.assertRaises(SystemExit, msg=grades):
                F.corrected(rows, grades)

    def test_every_run_counts_as_a_result_when_no_grade_does(self):
        rows = F.ungraded(runs(failed=self.FAILED))
        self.assertAlmostEqual(C.factor(rows, "build", "small", "opus")["factor"], 0.5)

    def test_a_lost_run_stays_out_when_no_grade_counts(self):
        rows = F.ungraded([row(passed=None, excluded="usage limit")])
        self.assertEqual((rows[0]["excluded"], rows[0]["passed"]), ("usage limit", None))


class Between(unittest.TestCase):
    def setUp(self):
        few_drawings(self)

    def test_one_factor_for_all_tasks_shows_no_difference(self):
        got = F.between(runs(wobble=0.1), "build", "small", "opus")
        self.assertGreater(got["p"], 0.9)
        self.assertEqual(got["between"], 0)
        self.assertAlmostEqual(got["tries"], 0.1)                   # the tries of each cell lie 0.1 apart
        for f in got["tasks"].values():
            self.assertAlmostEqual(f, 0.5)

    def test_a_task_that_goes_the_other_way_is_a_difference(self):
        got = F.between(runs(factors=(0.5, 0.5, 0.5, 2.0), wobble=0.05), "build", "small", "opus")
        self.assertLess(got["p"], 0.001)
        self.assertAlmostEqual(got["tasks"]["build-4"], 2.0)
        spread = math.log(4) / 2                                     # three alike and one ln 4 away
        self.assertAlmostEqual(got["between"], math.sqrt(spread ** 2 - 2 * 0.05 ** 2 / 3))

    def test_tasks_that_only_scatter_like_the_tries_are_no_difference(self):
        got = F.between(runs(factors=(0.45, 0.5, 0.55, 0.5), wobble=0.2), "build", "small", "opus")
        self.assertGreater(got["p"], 0.05)

    def test_failed_runs_are_in_it_and_lost_ones_are_not(self):
        rows = [*runs(wobble=0.1, failed={("build-1", "small", 2)}), row("build-1", "small", 9, excluded="crash", passed=None, units=99)]
        self.assertAlmostEqual(F.between(rows, "build", "small", "opus")["tasks"]["build-1"], 0.5)

    def test_the_chance_is_that_of_the_tasks_against_all_tries(self):
        got = F.between(runs(factors=(0.4, 0.5, 0.6, 0.5), wobble=0.12), "build", "small", "opus")
        logs = [math.log(f) for f in (0.4, 0.5, 0.6, 0.5)]
        mean = sum(logs) / 4
        f = (sum((x - mean) ** 2 for x in logs) / 3) / (2 * 0.12 ** 2 / 3)
        self.assertEqual(got["p"], F.chance(f, 3, 16))               # 4 tasks less 1; 8 cells of 3 tries less 1 each
        self.assertNotAlmostEqual(got["p"], F.chance(f, 3, 4), places=2)

    def test_a_task_with_one_try_is_left_out_everywhere_and_the_words_still_come(self):
        rows = [*runs(wobble=0.1), row("build-9", "opus", 1, model_id="large-1", session_id="x"),
                *[row("build-9", "small", k, model_id="small-1", session_id=f"y{k}") for k in (1, 2, 3)]]
        self.assertNotIn("build-9", F.between(rows, "build", "small", "opus")["tasks"])
        self.assertEqual(F.enough(rows, "build", "small", "opus", "units_cold")[0], (0, 4))
        self.assertIn("build-9 -", F.say(F.figures(rows, "opus", {}), rows, "opus"))

    def test_a_job_below_the_pass_line_gets_no_figures(self):
        rows = [r for r in runs(factors=(0.5, 0.5, 2, 2), wobble=0.1) if r["task"] in ("build-1", "build-4")]
        found = F.figures(rows, "opus", {})
        self.assertEqual(found["est7_spread"], [])
        said = F.say(found, rows, "opus")
        self.assertIn("not measured (2 of 4 tasks", said)
        self.assertNotIn("differs", said)

    def test_differs_is_said_below_five_in_a_hundred_only(self):
        rows = runs(factors=(0.4, 0.5, 0.6, 0.5), wobble=0.12)
        self.assertTrue(0.05 < F.between(rows, "build", "small", "opus")["p"] < 0.5)
        self.assertIn("no difference shown", F.say(F.figures(rows, "opus", {}), rows, "opus"))

    def test_the_f_test_against_the_table(self):
        self.assertAlmostEqual(F.chance(3.24, 3, 16), 0.05, delta=0.005)          # printed tables: F(3, 16) at 5% is 3.24
        self.assertAlmostEqual(F.chance(5.29, 3, 16), 0.01, delta=0.003)
        self.assertEqual(F.chance(0, 3, 16), 1)


class Needed(unittest.TestCase):
    def test_width_tasks_and_tries_by_hand(self):
        self.assertAlmostEqual(F.width(0.2, 0.1, 3, 4), 1.1944, places=4)       # e^(1.645 x 0.10801)
        self.assertEqual(F.tasks_needed(0.2, 0.1, 3), 3)                       # 0.04667 / 0.01840 = 2.54
        self.assertLessEqual(F.width(0.2, 0.1, 3, 3), 1.25)
        self.assertGreater(F.width(0.2, 0.1, 3, 2), 1.25)

    def test_tries_help_only_while_the_tasks_agree(self):
        n = F.tries_needed(0.1, 0.3, 4)
        self.assertLessEqual(F.width(0.1, 0.3, n, 4), 1.25)
        self.assertGreater(F.width(0.1, 0.3, n - 1, 4), 1.25)
        self.assertIsNone(F.tries_needed(0.5, 0.01, 4))              # no number of tries gets there
        self.assertEqual(F.tries_needed(0, 0, 4), 1)

    def test_failed_runs_ask_for_more_than_use_alone_does(self):
        self.assertEqual(F.enough(runs(), "build", "small", "opus", "units_cold"), ((0, 4), (0, 3)))       # nothing scatters: what there is will do
        failed = {(f"build-{n}", "opus", 1) for n in range(1, 5)}                                           # one in three, on every task alike
        for low, high in F.enough(runs(failed=failed), "build", "small", "opus", "units_cold"):
            self.assertGreater(low, 0)
            self.assertGreater(high, low)

    def test_what_tries_cannot_mend_is_said_whatever_the_draw(self):
        for failed in ({("build-4", "small", k) for k in (1, 2, 3)}, {("build-1", "opus", 1), ("build-4", "small", 2)}):
            self.assertIsNone(F.enough(runs(factors=(0.2, 0.5, 0.5, 1.5), failed=failed), "build", "small", "opus", "units_cold")[1])

    def script(self, good, confirmed=None):
        """enough() with an invented drawing: `good` holds the (tasks, tries) whose range is narrow; tries None is "as if endless".
        `confirmed`: those that stay narrow in the larger drawing (all of `good` when not given)."""
        def drawing(cells, model, base, tasks, tries, times, seed):
            holds = (tasks, tries) in (good if times == F.TIMES or confirmed is None else confirmed)
            return [1.0] * times if holds else [0.1] * (times // 2) + [10.0] * (times - times // 2)
        with mock.patch.object(F, "drawn", drawing):
            return F.enough(runs(), "build", "small", "opus", "units_cold")

    def test_one_lucky_step_is_no_answer(self):
        self.assertEqual(self.script({(8, 3), (16, 3), (24, 3)})[0], (12, 16))             # 8 holds and 12 does not

    def test_a_step_that_a_larger_drawing_does_not_confirm_is_no_answer(self):
        self.assertEqual(self.script({(8, 3), (12, 3), (16, 3)}, confirmed={(12, 3), (16, 3)})[0], (8, 12))

    def test_tries_are_not_searched_when_endless_ones_would_not_do(self):
        every = {(4, n) for n in range(1, 200)}
        self.assertIsNone(self.script(every)[1])
        self.assertEqual(self.script(every | {(4, None)})[1], (0, 3))

    def test_the_drawing_is_that_of_single_tries(self):
        """Against the plain way, one try after another: 7 tries are drawn as a listed block of 6 and one of 1."""
        cells = F.cells_of(runs(factors=(0.3, 0.5, 0.7, 1.0), wobble=0.3, failed={("build-1", "small", 1), ("build-3", "opus", 2)}),
                           "build", "small", "opus", "units_cold")
        draw, plain = random.Random(5), []
        for _ in range(6000):
            each = {"small": [0, 0], "opus": [0, 0]}
            for c in draw.choices(list(cells.values()), k=4):
                for m, total in each.items():
                    for use, passed in draw.choices(c[m], k=7):
                        total[0] += use
                        total[1] += passed
            plain.append(each["small"][0] / each["small"][1] / (each["opus"][0] / each["opus"][1]))
        plain.sort()
        seen = F.drawn(cells, "small", "opus", 4, 7, 6000, "x")
        for at in (0.05, 0.25, 0.5, 0.75, 0.95):
            self.assertAlmostEqual(seen[int(at * 6000)] / plain[int(at * 6000)], 1, delta=0.03)

    def test_a_draw_without_a_pass_is_kept_as_no_end(self):
        failed = {(f"build-{n}", "small", k) for n in (2, 3, 4) for k in (1, 2, 3)}
        cells = F.cells_of(runs(failed=failed), "build", "small", "opus", "units_cold")
        seen = F.drawn(cells, "small", "opus", 4, 3, 4000, "x")
        self.assertEqual(len(seen), 4000)
        self.assertAlmostEqual(seen.count(math.inf) / 4000, 0.75 ** 4, delta=0.03)                          # build-1 is not among the four drawn

    def test_what_a_number_of_passes_can_show(self):
        low, high = F.pass_range(12, 12)
        self.assertAlmostEqual(low, 0.05 ** (1 / 12), places=4)
        self.assertEqual(high, 1)
        low, high = F.pass_range(0, 12)
        self.assertEqual(low, 0)
        self.assertAlmostEqual(high, 1 - 0.05 ** (1 / 12), places=4)


class TheFile(unittest.TestCase):
    def test_it_holds_what_is_measured_by_model_id_and_the_estimate_reads_it(self):
        rows = [*runs(), *runs("review", (2, 2, 2, 2)), *runs("plan", (3, 3, 3))]          # plan has three tasks: below the line
        got = F.factors_file(rows, "opus", {"old-1": "large-1"})
        self.assertEqual(got["base"], "large-1")
        self.assertEqual(got["same_as"], {"old-1": "large-1"})
        self.assertEqual(sorted(got["jobs"]), ["build", "review"])
        entry = got["jobs"]["build"]["small-1"]
        self.assertEqual(entry["cases"], 4)                          # the tasks, not the runs
        self.assertEqual(entry["units"], [0.5, 0.5, 0.5])
        self.assertIn("3 of 4 tasks", got["not_measured"]["plan"]["small-1"])
        self.assertEqual(sorted(got["not_measured"]), ["check", "fix", "plan", "shared", "start"])          # every job without a factor
        M.check_factors(got)
        est = M.estimate(steady(60).db, [{}] * 10, models={"build": "small-1"}, factors=got)
        self.assertIsNotNone(est["total"])
        self.assertIn("too few to say", M.say(est))
        self.assertIn("not measured", M.say(M.estimate(steady(60).db, [{}] * 10, models={"plan": "small-1"}, factors=got)))

    def test_a_model_that_passes_nothing_is_not_in_it(self):
        failed = {(f"build-{n}", "small", k) for n in range(1, 5) for k in (1, 2, 3)}
        got = F.factors_file(runs(failed=failed), "opus", {})
        self.assertEqual(got["jobs"], {})
        self.assertEqual(got["not_measured"]["build"]["small-1"], "no passed result")

    def test_a_factor_with_many_draws_without_a_pass_is_marked_in_the_estimate(self):
        rows = runs(failed={(f"build-{n}", "small", k) for n in range(1, 5) for k in (1, 2, 3)} - {("build-1", "small", 1)})
        got = F.factors_file(rows, "opus", {})
        self.assertGreater(got["jobs"]["build"]["small-1"]["no_pass"], 0.3)
        said = M.say(M.estimate(steady(60).db, [{}] * 10, {"build": "small-1"}, got))
        self.assertIn("of the draws behind the factor of build on small-1 had no passed result: its range is too narrow", said)
        self.assertNotIn("draws behind", M.say(M.estimate(steady(60).db, [{}] * 10, {"build": "small-1"}, F.factors_file(runs(), "opus", {}))))

    def test_one_name_for_two_model_ids_is_refused(self):
        rows = runs()
        rows[0]["model_id"] = "large-2"
        with self.assertRaises(SystemExit):
            F.factors_file(rows, "opus", {})


PRICE = {"input": 1, "cache_write_5m": 1.25, "cache_write_1h": 2, "cache_read": 0.1, "output": 5}
OVER = {**PRICE, "over": {"prompt": 1000, **{k: 5 * v for k, v in PRICE.items()}}}


def log(calls):
    db = sqlite3.connect(":memory:")
    db.execute("CREATE TABLE calls(session_id, n, model, input, cache_write_5m, cache_write_1h, cache_read, output)")
    db.executemany("INSERT INTO calls VALUES (?,?,?,?,?,?,?,?)", calls)
    return db


class Dollars(unittest.TestCase):
    def setUp(self):
        few_drawings(self)

    def test_each_call_at_the_price_of_its_prompt_and_a_cold_start(self):
        db = log([("s", 1, "small-1", 100, 0, 400, 200, 10),             # 700 of prompt: the first price; 200 read, priced as written
                  ("s", 2, "small-1", 100, 0, 0, 900, 10),               # 1,000: still the first
                  ("s", 3, "small-1", 101, 0, 0, 900, 10)])              # 1,001: the second, output too
        first = 100 + 400 * 2 + 200 * 2 + 50
        self.assertAlmostEqual(F.dollars_of(db, "s", {"small-1": OVER}) * 1e6, first + 100 + 90 + 50 + 5 * (101 + 90 + 50))
        self.assertAlmostEqual(F.dollars_of(db, "s", {"small-1": PRICE}) * 1e6, first + 100 + 90 + 50 + 101 + 90 + 50)

    def test_a_session_the_log_lacks_or_a_model_without_a_price_gives_none(self):
        db = log([("s", 1, "small-1", 1, 0, 0, 0, 1)])
        self.assertIsNone(F.dollars_of(db, "t", {"small-1": PRICE}))
        self.assertIsNone(F.dollars_of(db, "s", {}))

    def test_dollars_are_for_a_passed_result_and_a_missing_price_is_said(self):
        rows = runs(failed={("build-1", "opus", 1), ("build-2", "opus", 1), ("build-3", "opus", 1)})
        db = log([(r["session_id"], 1, r["model_id"], 1e6, 0, 0, 0, 0) for r in rows])                      # one dollar a run
        found = F.figures(rows, "opus", {}, db, {"large-1": PRICE})
        held = {(name, basis): (passed, dollars) for _, name, basis, passed, dollars in found["est7_dollars"]}
        self.assertEqual(held["opus", F.GRADED], (9, 12 / 9))
        self.assertIsNone(held["small", F.GRADED][1])
        self.assertIn("dollars, build on small, as graded: not known (no price, or a run that the log lacks)", F.say(found, rows, "opus"))

    def test_the_estimate_says_when_a_model_has_a_second_price(self):
        factors = F.factors_file(runs(), "opus", {})
        for price, said in ((OVER, True), (PRICE, False)):
            got = M.say(M.estimate(steady(60).db, [{}] * 10, {"build": "small-1"}, factors, {"large-1": PRICE, "small-1": price}))
            self.assertEqual("small-1 costs more above 1,000 prompt tokens" in got, said)
        got = M.say(M.estimate(steady(60).db, [{}] * 10, {}, {}, {"large-1": OVER}))                 # the past's own model too
        self.assertIn("large-1 costs more above 1,000 prompt tokens", got)


class Command(unittest.TestCase):
    def setUp(self):
        few_drawings(self)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)
        self.db = self.dir / "estimator.db"
        with contextlib.closing(sqlite3.connect(self.db)) as db:
            for r in runs(wobble=0.1, failed={("build-1", "opus", 1)}):
                C.keep(db, r)
        with contextlib.closing(sqlite3.connect(self.dir / "log.db")) as db:
            db.execute("CREATE TABLE calls(session_id, n, model, input, cache_write_5m, cache_write_1h, cache_read, output)")
            db.commit()
        (self.dir / "config.json").write_text(json.dumps({"out": str(self.db), "log": str(self.dir / "log.db")}))
        (self.dir / "grades.json").write_text(json.dumps({"runs": {"build-1opus11": {"passed": 1, "why": "the card allows it"}},
                                                           "kept": {"build-2small21": "a fault of its own"}}))

    def run_it(self, *args):
        said = io.StringIO()
        with contextlib.redirect_stdout(said):
            F.main(["--config", str(self.dir / "config.json"), *args])
        return said.getvalue()

    def rows(self, sql):
        with contextlib.closing(sqlite3.connect(self.db)) as db:
            return db.execute(sql).fetchall()

    def test_without_out_it_only_prints(self):
        before = self.db.read_bytes()
        said = self.run_it()
        self.assertEqual(self.db.read_bytes(), before)
        self.assertIn("as graded", said)
        self.assertNotIn("corrected", said)
        self.assertIn("too few to say", said)

    def test_with_out_it_writes_the_file_and_its_own_tables_and_leaves_the_runs(self):
        before = self.rows("SELECT * FROM est3_runs ORDER BY folder")
        for _ in range(2):                                           # a second time changes nothing
            said = self.run_it("--grades", str(self.dir / "grades.json"), "--out", str(self.dir / "f.json"), "--same-as", "old-1=large-1")
        self.assertEqual(self.rows("SELECT * FROM est3_runs ORDER BY folder"), before)
        self.assertIn("corrected", said)
        self.assertIn("the card allows it", said)
        got = json.loads((self.dir / "f.json").read_text())
        self.assertAlmostEqual(got["jobs"]["build"]["small-1"]["units"][1], 0.5, places=3)
        self.assertEqual(got["grades_corrected"], {"build": {"build-1": 1}})
        self.assertIn("looked at and kept", said)
        self.assertIn("a fault of its own", said)
        for job, seen in (("build", True), ("plan", False)):
            est = M.say(M.estimate(steady(60).db, [{}] * 10, {job: "small-1"}, got))
            self.assertEqual("the factors of build rest on grades corrected by hand (build-1: 1 run)" in est, seen)
        self.assertEqual(got["same_as"], {"old-1": "large-1"})
        self.assertEqual(self.rows("SELECT basis, COUNT(*) FROM est7_factors GROUP BY basis ORDER BY basis"),
                         [("as graded", 2), ("corrected", 2), ("every run", 2)])
        self.assertEqual(self.rows("SELECT folder, was, passed FROM est7_grades"), [("build-1opus11", 0, 1)])
        self.assertEqual(len(self.rows("SELECT * FROM est7_sizes")), 16)                # four tasks, two models, units and time
        self.assertEqual(len(self.rows("SELECT * FROM est7_spread")), 2)

    def test_the_file_as_graded_when_no_corrections_are_given(self):
        self.run_it("--out", str(self.dir / "f.json"))
        got = json.loads((self.dir / "f.json").read_text())
        self.assertEqual(got["grades_corrected"], {})
        self.assertLess(got["jobs"]["build"]["small-1"]["units"][1], 0.49)              # one base run failed: a base result costs more

    def test_a_file_that_cannot_be_written_leaves_the_tables_alone(self):
        with self.assertRaises(OSError):
            self.run_it("--out", str(self.dir / "nowhere" / "f.json"))
        self.assertEqual(self.rows("SELECT name FROM sqlite_master WHERE name LIKE 'est7_%'"), [])

    def test_a_write_that_fails_leaves_what_was_there(self):
        self.run_it("--out", str(self.dir / "f.json"))
        before = self.rows("SELECT * FROM est7_factors")
        with contextlib.closing(sqlite3.connect(self.db)) as db, self.assertRaises(KeyError):
            F.write(db, {"est7_factors": []})                        # the other tables are missing
        with mock.patch.object(F, "write", side_effect=sqlite3.OperationalError("locked")), self.assertRaises(sqlite3.OperationalError):
            self.run_it("--out", str(self.dir / "f.json"))
        self.assertEqual(sorted(p.name for p in self.dir.glob("f.json*")), ["f.json"])
        self.assertEqual(self.rows("SELECT * FROM est7_factors"), before)


if __name__ == "__main__":
    unittest.main()
