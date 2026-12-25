"""The estimate (HARNESS-8): an invented estimator.db, invented factors and prices, no real data."""
import contextlib
import io
import json
import os
import sqlite3
import sys
import tempfile
import unittest
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import est_backtest as B  # noqa: E402
import est_record as R  # noqa: E402
import estimate as M  # noqa: E402

warnings.simplefilter("ignore", ResourceWarning)           # the invented databases live in memory

PRICES = {"small-1": {"input": 2, "cache_write_5m": 2.5, "cache_write_1h": 4, "cache_read": 0.1, "output": 10},
          "large-1": {"input": 4, "cache_write_5m": 5, "cache_write_1h": 8, "cache_read": 0.2, "output": 20}}


def day(n, hour=0):
    """A time on the n-th invented day."""
    return f"2030-{1 + n // 28:02d}-{1 + n % 28:02d}T{hour:02d}:00:00Z"


class Db:
    """An invented estimator.db."""

    def __init__(self, path=":memory:"):
        self.db = sqlite3.connect(path)
        self.db.executescript("""
            CREATE TABLE est_stories(task TEXT, track TEXT, units REAL, working_s REAL, risk TEXT, points REAL,
                finished INTEGER, first_at TEXT, last_at TEXT);
            CREATE TABLE est_jobs(task TEXT, job TEXT, units REAL, working_s REAL);
            CREATE TABLE est_job_models(task TEXT, job TEXT, model TEXT, fresh_input REAL, cache_write_5m REAL,
                cache_write_1h REAL, cache_read REAL, output REAL, units REAL);
            CREATE TABLE est_sessions(session_id TEXT, task TEXT, units REAL, working_s REAL, first_at TEXT, last_at TEXT);""")
        self.n = 0

    def story(self, units=4.0, hours=1.0, lane="light", points=3, finished=1, track="runner", task=None,
              jobs=(("plan", 0.25), ("build", 0.75)), model="large-1", at=None, ended=None):
        n, self.n = self.n, self.n + 1
        task = task or f"T-{n}"
        first = at or day(n, 1)
        self.db.execute("INSERT INTO est_stories VALUES (?,?,?,?,?,?,?,?,?)",
                        (task, track, units, hours * 3600, lane, points, finished, first, ended or day(n, 2)))
        for job, share in jobs:
            u = units * share
            self.db.execute("INSERT INTO est_jobs VALUES (?,?,?,?)", (task, job, u, hours * 3600 * share))
            # all of it fresh input: one unit is a million tokens
            self.db.execute("INSERT INTO est_job_models VALUES (?,?,?,?,?,?,?,?,?)",
                            (task, job, model, u * 1e6, 0, 0, 0, 0, u))
        self.db.execute("INSERT INTO est_sessions VALUES (?,?,?,?,?,?)",
                        (f"s-{task}", task, units, hours * 3600, first, ended or day(n, 2)))
        return self

    def session(self, task, units, hours, first, last=None):
        self.n_s = getattr(self, "n_s", 0) + 1
        self.db.execute("INSERT INTO est_sessions VALUES (?,?,?,?,?,?)",
                        (f"x-{self.n_s}", task, units, hours * 3600, first, last or first))
        return self


    def close(self, count, after=0, made=None, **shown):
        """The record closes `count` stories from the `after`-th on; `shown` is what their cards said, else their own lane and
        size. `made`: when the estimate was made, else just before the work."""
        self.db.executescript(R.TABLES)
        found = self.db.execute("SELECT task, risk, points, first_at, last_at FROM est_stories ORDER BY first_at, task "
                                "LIMIT ? OFFSET ?", (count, after)).fetchall()
        for task, lane, size, first, last in found:
            row = [task, 1, "state", shown.get("lane", lane), shown.get("size", size), "m", made or first[:11] + "00:00:00Z",
                   None, 1, *[None] * 6, shown.get("detail", "{}")]
            self.db.execute(f"INSERT INTO est8_record VALUES ({','.join('?' * len(row))})", row)
            self.db.execute("INSERT INTO est8_used VALUES (?,?,?,?,?,?,?,?)", (task, 1, 1, first, last, last, last, None))
        return self


def told(count=150):
    """Lane and size both tell, size better; every size of the sizing rule has its stories."""
    db = Db()
    for i in range(count):
        units, lane, points = ((1, "light", 1), (2, "light", 2), (3, "light", 3), (12, "decision", 5), (13, "decision", 8))[i % 5]
        db.story(units=units, lane=lane, points=points)
    return db


def passed(db, **kw):
    return M.choose(M.load(db.db), M.proven(db.db), **kw)["passed"]


def steady(count, **kw):
    db = Db()
    for _ in range(count):
        db.story(**kw)
    return db


class Means(unittest.TestCase):
    def test_the_newest_story_weighs_most(self):
        db = Db()
        for _ in range(20):
            db.story(units=10)
        for _ in range(20):
            db.story(units=2)
        known = M.load(db.db)
        # the old twenty weigh half of the new twenty: (10 * 1 + 2 * 2) / 3
        self.assertAlmostEqual(M.base(known, [{}], None), (10 + 2 * 2) / 3, places=6)

    def test_a_story_that_has_not_ended_is_not_known(self):
        db = Db()
        db.story(units=4, at=day(0, 1), ended=day(0, 2))
        db.story(units=100, at=day(1, 1), ended=day(9, 1))
        stories = M.load(db.db)
        self.assertEqual([s["task"] for s in M.known_at(stories, day(2))], ["T-0"])

    def test_only_finished_stories_of_the_user_are_read(self):
        db = Db()
        db.story().story(finished=0).story(task="shared:triage", track="shared")
        self.assertEqual([s["task"] for s in M.load(db.db)], ["T-0"])

    def test_a_group_with_fewer_than_ten_stories_takes_the_mean_of_all(self):
        db = Db()
        for _ in range(12):
            db.story(units=2, lane="light")
        for _ in range(3):
            db.story(units=20, lane="decision")
        known = M.load(db.db)
        self.assertAlmostEqual(M.base(known, [{"lane": "decision"}], "lane"), M.base(known, [{}], None))
        self.assertLess(M.base(known, [{"lane": "light"}], "lane"), M.base(known, [{}], None))


class Range(unittest.TestCase):
    def test_the_points_of_the_ratios(self):
        ratios = [i / 10 for i in range(1, 21)]                 # 0.1 .. 2.0
        low, middle, upper = M.quantiles(ratios)
        self.assertEqual((low, upper), (0.2, 1.9))             # the floor(0.1 * 21)-th and the ceil(0.9 * 21)-th
        self.assertAlmostEqual(middle, 1.05)

    def test_a_steady_past_gives_a_range_of_one_point(self):
        stories = M.load(steady(60).db)
        got = M.spread(stories, 10, "units", None)
        self.assertEqual((round(got["low"], 6), round(got["mid"], 6), round(got["up"], 6)), (1, 1, 1))
        self.assertEqual(got["separate"], 5)            # ten are known first: 50 stories, five runs of ten

    def test_fewer_than_ten_past_runs_give_no_range(self):
        stories = M.load(steady(25).db)
        got = M.spread(stories, 10, "units", None)
        self.assertLess(got["runs"], 10)
        self.assertNotIn("up", got)

    def test_the_range_comes_from_past_errors(self):
        db = Db()
        for i in range(80):
            db.story(units=2 if (i // 10) % 2 else 8)           # runs of ten that the mean foretells badly
        got = M.spread(M.load(db.db), 10, "units", None)
        self.assertGreater(got["up"], 1.3)
        self.assertLess(got["low"], 0.7)


class Choice(unittest.TestCase):
    """The plain count, unless the record has proved that a lane or a size does better."""

    def test_a_plain_count_is_used_while_the_record_proves_nothing(self):
        db = told()
        got = M.estimate(db.db, [{"lane": "decision", "size": 8}] * 10)
        stories = M.load(db.db)
        self.assertEqual((got["use"], got["chosen"]), (None, None))
        self.assertAlmostEqual(got["stories"]["units"]["mid"],
                               M.base(stories, [{}] * 10, None) * M.spread(stories, 10, "units", None)["mid"])
        self.assertIn("the record holds 0 closed stories with one that can be judged, and 10 are needed", M.say(got))

    def test_without_a_record_no_larger_size_is_priced_below_a_smaller_one(self):
        db = Db()
        for i in range(150):                                    # in the past, sizes 5 and 8 were cheaper than 3
            units, points = ((1, 1), (2, 2), (12, 3), (3, 5), (2, 8))[i % 5]
            db.story(units=units, points=points)
        middles = [M.estimate(db.db, [{"size": size}])["stories"]["units"]["mid"] for size in (1, 2, 3, 5, 8)]
        self.assertEqual(middles, sorted(middles))

    def test_nine_closed_stories_are_too_few(self):
        db = told().close(9, after=100)
        self.assertEqual(passed(db), [])
        self.assertIn("the record holds 9 closed", M.say(M.estimate(db.db, [{"size": 8}])))

    def test_ten_closed_stories_on_which_it_beats_the_plain_count_bring_a_group_back(self):
        db = told().close(12, after=100)
        self.assertEqual(passed(db), ["size", "lane"])
        got = M.estimate(db.db, [{"size": 8}] * 10)
        self.assertEqual(got["use"], "size")
        self.assertIn("on the 12 closed stories of the record it beat the plain count", M.say(got))

    def test_a_group_that_does_no_better_on_them_stays_out(self):
        db = told().close(12, after=100, lane="decision", size=8)  # what the cards said told nothing
        self.assertEqual(passed(db), [])
        self.assertIn("it did not beat the plain count", M.say(M.estimate(db.db, [{"size": 2}])))

    def test_a_tie_is_not_better(self):
        self.assertEqual(passed(steady(90).close(12, after=60)), [])

    def test_a_size_that_would_price_a_larger_story_below_a_smaller_one_is_not_used(self):
        db = Db()
        for i in range(150):
            units, points = ((2, 1), (12, 2), (6, 5))[i % 3]
            db.story(units=units, points=points)
        db.close(12, after=100)
        got = M.estimate(db.db, [{"size": 2}])
        self.assertIsNone(got["use"])
        self.assertIn("it would price a larger size below a smaller one", M.say(got))

    def test_a_size_with_too_few_stories_asked_alone_stays_between_its_neighbours(self):
        db = told()
        for _ in range(3):
            db.story(units=1, points=13, lane="decision")
        db.close(12, after=100)
        got = [M.estimate(db.db, [{"size": size}]) for size in (0.5, 1, 2, 3, 4, 5, 8, 13, 21)]
        self.assertEqual({g["use"] for g in got}, {"size"})
        middles = [g["stories"]["units"]["mid"] for g in got]
        self.assertEqual(middles, sorted(middles))

    def test_a_size_whose_hours_fall_as_it_grows_is_not_used(self):
        db = Db()
        for i in range(150):
            units, hours, points = ((1, 3, 1), (2, 2.5, 2), (3, 2, 3), (12, 1.5, 5), (13, 1, 8))[i % 5]
            db.story(units=units, hours=hours, points=points)
        db.close(12, after=100)
        got = M.choose(M.load(db.db), M.proven(db.db))
        self.assertEqual((got["passed"], got["errors"]["size"]["ordered"]), ([], False))

    def test_the_order_is_judged_on_what_was_known_then(self):
        db = told().close(12, after=100)
        for _ in range(200):
            db.story(units=1, points=8)                         # later, size 8 became the cheapest
        self.assertIn("size", passed(db, at=day(150)))

    def test_a_closed_story_is_judged_from_what_had_ended_before_it_began(self):
        db = Db()
        for _ in range(60):
            db.story(units=4, points=3)
        for _ in range(12):                                     # the first of size 8, all begun before any of them ended
            db.story(units=40, points=8, at=day(60), ended=day(61))
        db.close(12, after=60)
        self.assertEqual(passed(db), [])

    def test_a_closed_story_with_no_size_is_no_case_for_the_size(self):
        db = told().close(12, after=100).close(5, after=120, size=None)
        errors = M.choose(M.load(db.db), M.proven(db.db))["errors"]
        self.assertEqual((errors["size"]["cases"], errors["lane"]["cases"]), (12, 17))

    def test_only_a_finished_story_estimated_whole_before_its_work_counts(self):
        cases = lambda db: len(M.proven(db.db))                   # noqa: E731
        self.assertEqual(cases(told().close(12)), 12)
        self.assertEqual(cases(told().close(12, made=day(200))), 0)
        self.assertEqual(cases(told().close(12, detail='{"part_done": true}')), 0)
        db = told().close(12)
        db.story(task="T-0", finished=0)
        self.assertEqual(cases(db), 11)

    def test_no_record_at_all_is_an_empty_record(self):
        self.assertEqual(M.proven(told().db), [])

    def test_a_closed_story_counts_only_from_when_it_had_ended(self):
        db = told().close(12, after=100)
        self.assertEqual(passed(db, at=day(105)), [])


class Jobs(unittest.TestCase):
    def test_each_job_gets_its_share_of_units_and_hours(self):
        got = M.estimate(steady(60).db, [{}] * 10)
        self.assertAlmostEqual(got["stories"]["units"]["mid"], 40)
        by = {j["job"]: j for j in got["jobs"]}
        self.assertAlmostEqual(by["plan"]["units"], 10)
        self.assertAlmostEqual(by["build"]["units"], 30)
        self.assertAlmostEqual(by["build"]["hours"], 7.5)

    def test_shared_work_is_added_at_its_recent_share(self):
        db = steady(60)
        db.session("shared:triage", 24.0, 6, day(58, 3))         # inside the last 40 stories
        db.session("shared:triage", 1000.0, 100, day(1, 3))      # before them
        db.session("shared:manual chat", 8.0, 1, day(58, 3))
        db.session("shared:bench", 500.0, 1, day(58, 3))
        got = M.estimate(db.db, [{}] * 10)
        self.assertAlmostEqual(got["shared"]["units_share"], 24 / 160)
        self.assertAlmostEqual(got["total"]["units"]["mid"], 40 * (1 + 24 / 160))
        self.assertAlmostEqual(got["shared"]["chats_share"], 8 / 160)    # said, not added

    def test_a_story_not_finished_counts_as_shared_work(self):
        db = steady(60)
        db.story(units=16, finished=0, task="OPEN-1", at=day(58, 3))
        got = M.estimate(db.db, [{}] * 10)
        self.assertAlmostEqual(got["shared"]["units_share"], 16 / 160)


class Models(unittest.TestCase):
    FACTORS = {"base": "large-1", "jobs": {"build": {"small-1": {"units": [1.0, 2.0, 3.0], "hours": 0.5}}}}

    def test_a_factor_not_measured_is_said_and_never_taken_as_one(self):
        got = M.estimate(steady(60).db, [{}] * 10, models={"plan": "small-1"}, factors=self.FACTORS)
        plan = next(j for j in got["jobs"] if j["job"] == "plan")
        self.assertIsNone(plan["units"])
        self.assertAlmostEqual(plan["past_units"], 10)
        self.assertIsNone(got["total"])
        self.assertAlmostEqual(got["past_total"]["units"]["mid"], 40)
        self.assertIn("not measured", M.say(got))

    def test_no_factor_file_measures_nothing(self):
        got = M.estimate(steady(60).db, [{}] * 10, models={"build": "small-1"})
        self.assertIsNone(got["total"])

    def test_a_measured_factor_moves_the_job_and_the_total(self):
        got = M.estimate(steady(60).db, [{}] * 10, models={"build": "small-1"}, factors=self.FACTORS)
        build = next(j for j in got["jobs"] if j["job"] == "build")
        self.assertAlmostEqual(build["units"], 60)
        self.assertAlmostEqual(build["hours"], 3.75)
        self.assertAlmostEqual(got["total"]["units"]["mid"], 70)
        self.assertAlmostEqual(got["total"]["units"]["low"], 40)        # the factor's own range is taken too
        self.assertAlmostEqual(got["total"]["units"]["up"], 100)

    def test_asking_for_the_model_of_the_past_needs_no_factor(self):
        got = M.estimate(steady(60).db, [{}] * 10, models={"plan": "large-1", "build": "large-1"})
        self.assertAlmostEqual(got["total"]["units"]["mid"], 40)

    def test_a_past_of_another_model_is_turned_back_to_the_base(self):
        got = M.estimate(steady(60, model="small-1").db, [{}] * 10, models={"build": "large-1"}, factors=self.FACTORS)
        build = next(j for j in got["jobs"] if j["job"] == "build")
        self.assertAlmostEqual(build["units"], 15)              # the past's 30 units on small-1 are 15 on the base

    def test_a_model_counts_as_another_only_when_the_file_says_so(self):
        db = steady(60, model="large-0")
        self.assertIsNone(M.estimate(db.db, [{}] * 10, models={"build": "large-1"}, factors=self.FACTORS)["total"])
        same = {**self.FACTORS, "same_as": {"large-0": "large-1"}}
        got = M.estimate(db.db, [{}] * 10, models={"build": "large-1"}, factors=same)
        self.assertAlmostEqual(got["total"]["units"]["mid"], 40)
        self.assertIn("large-0 counted as large-1", M.say(got))


class Dollars(unittest.TestCase):
    def test_dollars_come_from_the_four_counts_and_the_price_list(self):
        got = M.estimate(steady(60).db, [{}] * 10, prices=PRICES)
        self.assertAlmostEqual(got["dollars"]["mid"], 40 * 4)    # fresh input: 4 dollars a million
        self.assertLess(M.say(got).index("units"), M.say(got).index("dollars"))

    def test_another_model_is_priced_at_its_own_price(self):
        got = M.estimate(steady(60).db, [{}] * 10, models={"build": "small-1"}, factors=Models.FACTORS, prices=PRICES)
        self.assertAlmostEqual(got["dollars"]["mid"], 10 * 4 + 60 * 2)

    def test_no_price_gives_no_dollars(self):
        got = M.estimate(steady(60, model="other-1").db, [{}] * 10, prices=PRICES)
        self.assertIsNone(got["dollars"])
        self.assertIn("other-1", M.say(got))


class Planned(unittest.TestCase):
    def test_planned_stories_are_multiplied_by_the_split_ratio(self):
        db = steady(60)
        db.db.executescript("CREATE TABLE est5_figures(name TEXT, value TEXT)")
        db.db.execute("INSERT INTO est5_figures VALUES ('ratio', ?)", (json.dumps({"low": 0.5, "middle": 1.0, "high": 2.0,
                                                                                    "cases": 14}),))
        got = M.estimate(db.db, [{}] * 10, planned=True)
        self.assertAlmostEqual(got["total"]["units"]["low"], 20)
        self.assertAlmostEqual(got["total"]["units"]["up"], 80)
        self.assertIn("not proven", M.say(got))

    def test_planned_without_a_measured_ratio_is_refused(self):
        with self.assertRaises(SystemExit):
            M.estimate(steady(60).db, [{}] * 10, planned=True)


class Words(unittest.TestCase):
    def test_too_few_stories_say_so(self):
        with self.assertRaises(SystemExit) as stop:
            M.estimate(steady(5).db, [{}])
        self.assertIn("too few to say", str(stop.exception))

    def test_a_range_on_few_separate_runs_is_marked(self):
        got = M.estimate(steady(60).db, [{}] * 10)
        self.assertEqual(got["range"]["units"]["separate"], 5)
        self.assertIn("too few to say", M.say(got))

    def test_no_range_is_said(self):
        got = M.estimate(steady(25).db, [{}] * 10)
        self.assertIsNone(got["total"]["units"]["up"])
        self.assertIn("no range", M.say(got))


class Told(unittest.TestCase):
    def test_the_shared_line_has_units_and_hours(self):
        db = steady(60)
        db.session("shared:triage", 16.0, 8, day(58, 3))
        line = next(x for x in M.say(M.estimate(db.db, [{}] * 10)).splitlines() if x.startswith("shared work"))
        self.assertIn("4.0", line)                 # 10% of 40 units
        self.assertIn("2.00", line)                # 20% of 10 hours

    def test_an_estimate_says_how_the_method_did_on_past_runs(self):
        db = steady(160)
        self.assertIn("never tested on past runs", M.say(M.estimate(db.db, [{}] * 10)))
        B.run(db.db)
        self.assertIn("10 units: passed", M.say(M.estimate(db.db, [{}] * 10)))


class NoLookAhead(unittest.TestCase):
    def late(self):
        """Forty stories of 4 units, and a huge one that starts early and ends after them all."""
        db = steady(5)
        db.story(units=1000, at=day(5, 1), ended=day(300), task="LONG-1")
        for _ in range(154):
            db.story()
        return db

    def test_no_past_run_is_estimated_with_a_story_that_had_not_ended(self):
        rows = B.judge(M.load(self.late().db), 10, "units")["rows"]
        self.assertGreater(len(rows), 50)
        self.assertEqual({round(r["base"], 6) for r in rows}, {40.0})

    def test_as_of_sees_only_what_had_ended(self):
        db = Db()
        for i in range(80):
            db.story(units=2 if i < 40 else 20)
        got = M.estimate(db.db, [{}] * 10, at=day(40))
        self.assertEqual(got["known"], 40)
        for bound in M.BOUNDS:
            self.assertAlmostEqual(got["total"]["units"][bound], 20)

    def test_shared_work_as_of_then(self):
        db = steady(60)
        db.story(units=10, task="LATER-1", at=day(49, 3), ended=day(55))      # finished now, open then
        db.session("shared:triage", 6.0, 1, day(48, 3))
        db.session("shared:triage", 500.0, 1, day(58, 3))                     # after the cut
        db.session("shared:triage", 500.0, 1, day(48, 3), last=day(52))       # ran past the cut
        db.session("LATER-1", 10.0, 1, day(49, 3))                            # its work of that day
        got = M.estimate(db.db, [{}] * 10, at=day(50))
        self.assertAlmostEqual(got["shared"]["units_share"], (6 + 10) / 160)

    def test_as_of_is_read_as_a_time(self):
        db = steady(60)
        self.assertEqual(M.estimate(db.db, [{}], at="2030-02-03T06:30:00+05:30")["known"],
                         M.estimate(db.db, [{}], at="2030-02-03T01:00:00Z")["known"])
        with self.assertRaises(SystemExit):
            M.estimate(db.db, [{}], at="yesterday")

    def test_the_backtest_chooses_from_what_was_known_then(self):
        db = told(280).close(12, after=100)
        rows = B.judge(M.load(db.db), 10, "units", cases=M.proven(db.db))["rows"]
        early = [r for r in rows if r["start"] < day(110)]
        self.assertTrue(early)
        self.assertEqual({r["use"] for r in early}, {None})
        self.assertIn("size", {r["use"] for r in rows})

    def test_the_backtest_reads_the_record(self):
        db = told(280).close(12, after=100)
        self.assertGreater(B.run(db.db)["10 units"]["runs that used lane or size"], 0)


class Gates(unittest.TestCase):
    def test_the_middle_is_moved_by_the_middle_past_error(self):
        db = Db()
        for i in range(80):
            db.story(units=10 + i)
        stories = M.load(db.db)
        ratio = M.spread(stories, 10, "units", None)["mid"]
        self.assertGreater(ratio, 1.05)
        got = M.estimate(db.db, [{}] * 10)
        self.assertAlmostEqual(got["stories"]["units"]["mid"], M.base(stories, [{}] * 10, None) * ratio)

    def test_a_range_too_wide_fails(self):
        db = Db()
        for i in range(300):
            db.story(units=(2 if (i // 10) % 2 else 8) if i < 60 else 5)     # wild at first, then steady
        got = B.judge(M.load(db.db), 10, "units")
        self.assertGreater(got["share under upper"], 0.9)                    # only the width is at fault
        self.assertGreater(got["worst upper/middle"], 1.5)
        self.assertEqual((got["verdict"], got["line"]), ("failed", "not met"))


class Honest(unittest.TestCase):
    """What the checker found, 24 Dec."""
    FACTORS = Models.FACTORS

    def test_an_alias_of_the_model_asked_for_is_said(self):
        factors = {**self.FACTORS, "same_as": {"new-9": "large-1"}}
        got = M.estimate(steady(60).db, [{}] * 10, models={"build": "new-9"}, factors=factors)
        self.assertIn("new-9 counted as large-1", M.say(got))

    def test_a_factors_file_with_no_base_or_a_zero_is_refused(self):
        for factors in ({"jobs": self.FACTORS["jobs"]}, {"base": "large-1", "jobs": {"build": {"small-1": {"units": 0}}}}):
            with self.assertRaises(SystemExit):
                M.estimate(steady(60).db, [{}] * 10, models={"build": "small-1"}, factors=factors)

    def test_shared_work_stays_at_the_past_models_in_units_and_dollars(self):
        db = steady(60)
        db.session("shared:triage", 80.0, 20, day(58, 3))                     # half of the last 40 stories
        got = M.estimate(db.db, [{}] * 10, models={"build": "small-1"}, factors=self.FACTORS, prices=PRICES)
        self.assertAlmostEqual(got["total"]["units"]["mid"], 70 + 20)
        self.assertAlmostEqual(got["dollars"]["mid"], 10 * 4 + 60 * 2 + 20 * 4)
        self.assertIn("at the past's models", M.say(got))

    def test_the_range_of_the_past_models_factor_is_kept(self):
        got = M.estimate(steady(60, model="small-1").db, [{}] * 10, models={"build": "large-1"}, factors=self.FACTORS)
        total = got["total"]["units"]
        self.assertEqual([round(total[b], 6) for b in M.BOUNDS], [20, 25, 40])

    def test_a_plain_count_gets_the_range_of_a_plain_count(self):
        db = Db()
        for i in range(90):
            db.story(units=12 if i % 3 == 0 else 2, lane="decision" if i % 3 == 0 else "light")
        db.close(12, after=60)
        got = M.estimate(db.db, [{}] * 10)
        plain = M.spread(M.load(db.db), 10, "units", None)
        self.assertEqual((got["chosen"], got["use"]), ("lane", None))
        self.assertAlmostEqual(got["stories"]["units"]["up"], M.base(M.load(db.db), [{}] * 10, None) * plain["up"])
        half = M.estimate(db.db, [{"lane": "light"}] * 5 + [{}] * 5)
        self.assertIsNone(half["use"])
        self.assertIn("not given for every story", M.say(half))

    def test_a_size_with_too_few_past_stories_is_said(self):
        db = Db()
        for i in range(90):
            db.story(units=12 if i % 3 == 0 else 2, points=8 if i % 3 == 0 else 2)
        got = M.estimate(db.db, [{"size": 13}] * 10)
        self.assertIn("size 13: fewer than 10 past stories", M.say(got))
        with self.assertRaises(SystemExit):
            M.estimate(db.db, [{"size": "8"}])

    def test_a_model_for_a_job_the_past_never_had_is_said(self):
        got = M.estimate(steady(60).db, [{}] * 10, models={"check": "small-1"})
        self.assertIn("no past work of the job check", M.say(got))

    def test_an_hours_factor_not_measured_is_said(self):
        factors = {"base": "large-1", "jobs": {"build": {"small-1": {"units": 2}}}}
        got = M.estimate(steady(60).db, [{}] * 10, models={"build": "small-1"}, factors=factors)
        self.assertIn("hours: not measured", M.say(got))
        self.assertAlmostEqual(got["total"]["units"]["mid"], 70)

    def test_a_factor_or_a_job_on_fewer_than_ten_cases_is_marked(self):
        got = M.estimate(steady(60).db, [{}] * 10, models={"build": "small-1"}, factors=self.FACTORS)
        self.assertIn("factor on cases not given: too few to say", M.say(got))
        few = {"base": "large-1", "jobs": {"build": {"small-1": {"units": 2, "hours": 1, "cases": 4}}}}
        self.assertIn("factor on 4 cases: too few to say", M.say(M.estimate(steady(60).db, [{}], {"build": "small-1"}, few)))
        many = {"base": "large-1", "jobs": {"build": {"small-1": {"units": 2, "hours": 1, "cases": 12}}}}
        self.assertNotIn("factor on", M.say(M.estimate(steady(60).db, [{}], {"build": "small-1"}, many)))
        db = steady(60)
        db.story(jobs=(("plan", 0.25), ("build", 0.5), ("review", 0.25)))
        self.assertIn("1 past stories had it: too few to say", M.say(M.estimate(db.db, [{}])))

    def test_a_price_with_a_part_missing_is_refused(self):
        with self.assertRaises(SystemExit):
            M.estimate(steady(60).db, [{}], prices={"large-1": {"input": 4}})

    def test_no_price_list_is_said(self):
        self.assertIn("no price list given", M.say(M.estimate(steady(60).db, [{}])))


class SecondLook(unittest.TestCase):
    """What the checker found the second time, 24 Dec."""

    def both(self):
        return told().close(12, after=100)

    def test_a_group_that_beats_none_is_used_when_it_is_the_one_given(self):
        db = self.both()
        self.assertEqual(passed(db), ["size", "lane"])
        got = M.estimate(db.db, [{"lane": "decision"}] * 10)
        self.assertEqual(got["use"], "lane")
        self.assertAlmostEqual(got["stories"]["units"]["mid"],
                               M.base(M.load(db.db), [{"lane": "decision"}] * 10, "lane")
                               * M.spread(M.load(db.db), 10, "units", "lane")["mid"])
        both = M.estimate(db.db, [{"lane": "decision", "size": 8}] * 10)
        self.assertEqual(both["use"], "size")
        self.assertIn("The lane is not used: the size did better.", M.say(both))
        self.assertNotIn("did not beat", M.say(both))

    def test_a_range_in_the_wrong_order_is_refused(self):
        factors = {"base": "large-1", "jobs": {"build": {"small-1": {"units": [3, 2, 1]}}}}
        with self.assertRaises(SystemExit):
            M.estimate(steady(60).db, [{}], {"build": "small-1"}, factors)

    def test_the_plain_count_backtest_uses_no_group(self):
        stories = M.load(self.both().db)
        cases = [{"task": s["task"], "lane": s["lane"], "size": s["size"]} for s in stories[100:112]]
        self.assertEqual({r["use"] for r in B.judge(stories, 10, "units", plain=True, cases=cases)["rows"]}, {None})
        self.assertIn("size", {r["use"] for r in B.judge(stories, 10, "units", cases=cases)["rows"]})

    def test_past_verdicts_are_shown_for_a_plain_count_only(self):
        db = self.both()
        db.db.execute("CREATE TABLE est6_figures(name TEXT, value TEXT, at TEXT)")
        for name, verdict in (("10 units", "passed"), ("10 units, plain count", "failed")):
            value = {"verdict": verdict, "method": M.METHOD, "stories": 150}
            db.db.execute("INSERT INTO est6_figures VALUES (?,?,?)", (name, json.dumps(value), "2030-09-09T10:00:00Z"))
        plain = M.say(M.estimate(db.db, [{}] * 10))
        self.assertIn("10 units: failed", plain)
        self.assertIn("150 finished stories, 2030-09-09", plain)
        sized = M.say(M.estimate(db.db, [{"size": 8}] * 10))
        self.assertIn("rests on the closed stories of the record, not on past runs", sized)
        self.assertNotIn("10 units:", sized)


class Arithmetic(unittest.TestCase):
    def test_every_count_at_its_own_price_and_rows_of_two_efforts_added(self):
        db = steady(60)
        db.db.execute("DELETE FROM est_job_models")
        for i in range(60):                     # two rows of the same model and job: two efforts
            for counts in ((100, 200, 300, 400, 0), (0, 0, 0, 600, 500)):
                db.db.execute("INSERT INTO est_job_models VALUES (?,?,?,?,?,?,?,?,?)",
                              (f"T-{i}", "build", "large-1", *counts, M.units_of(counts)))
        got = M.estimate(db.db, [{}], prices=PRICES)
        dollars = (100 * 4 + 200 * 5 + 300 * 8 + 1000 * 0.2 + 500 * 20) / 1e6
        units = M.units_of((100, 200, 300, 1000, 500))
        # plan has no rows here, so nothing can be priced for it
        self.assertIsNone(got["dollars"])
        db.db.execute("DELETE FROM est_jobs WHERE job = 'plan'")
        got = M.estimate(db.db, [{}], prices=PRICES)
        self.assertAlmostEqual(got["dollars"]["mid"], got["total"]["units"]["mid"] * dollars / units)

    def test_the_mix_is_by_units_not_by_stories(self):
        db = Db()
        for i in range(60):
            db.story(model="large-1" if i % 2 else "small-1", units=30 if i % 2 else 10, jobs=(("build", 1.0),))
        got = M.estimate(db.db, [{}] * 10)
        self.assertGreater(got["past_models"]["build"]["large-1"], 0.7)


class Command(unittest.TestCase):
    def test_the_command_reads_a_list_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Db(os.path.join(tmp, "e.db"))
            for _ in range(60):
                db.story()
            db.db.commit()
            db.db.close()
            listed = os.path.join(tmp, "stories.json")
            Path(listed).write_text(json.dumps([{"lane": "light", "size": 3}, {"size": 5}, {}]))
            prices = os.path.join(tmp, "prices.json")
            Path(prices).write_text(json.dumps(PRICES))
            before = Path(tmp, "e.db").read_bytes()
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                M.main(["--db", os.path.join(tmp, "e.db"), "--list", listed, "--prices", prices,
                        "--model", "plan=large-1", "--json"])
            self.assertEqual(json.loads(out.getvalue())["count"], 3)
            self.assertEqual(Path(tmp, "e.db").read_bytes(), before)

    def test_one_model_name_is_every_job(self):
        self.assertEqual(M.models_of(["small-1"]), {job: "small-1" for job in M.JOBS})
        self.assertEqual(M.models_of(["build=small-1"]), {"build": "small-1"})
        with self.assertRaises(SystemExit):
            M.models_of(["bild=small-1"])


class Backtest(unittest.TestCase):
    def test_a_steady_past_passes_but_is_too_few_to_say(self):
        got = B.judge(M.load(steady(100).db), 10, "units")
        self.assertEqual(got["share under upper"], 1.0)
        self.assertEqual(got["worst upper/middle"], 1.0)
        self.assertEqual(got["separate"], 7)                    # 100 - 10 known - 10 for the first past runs
        self.assertEqual(got["verdict"], "too few to say")

    def test_a_long_steady_past_passes(self):
        got = B.judge(M.load(steady(160).db), 10, "units")
        self.assertEqual(got["verdict"], "passed")

    def test_stories_that_grow_fail(self):
        db = Db()
        for i in range(200):
            db.story(units=1.04 ** i)
        got = B.judge(M.load(db.db), 10, "units")
        self.assertEqual(got["verdict"], "failed")

    def test_no_estimate_sees_a_story_that_had_not_ended(self):
        db = Db()
        for i in range(160):
            db.story(units=4)
        rows = B.judge(M.load(db.db), 10, "units")["rows"]
        self.assertTrue(all(r["newest known end"] < r["start"] for r in rows))

    def test_the_backtest_keeps_its_rows(self):
        db = steady(160)
        B.run(db.db)
        n = db.db.execute("SELECT COUNT(*) FROM est6_runs WHERE size = 10 AND measure = 'units' AND plain = 0").fetchone()[0]
        self.assertGreater(n, 50)
        self.assertEqual(db.db.execute("SELECT COUNT(*) FROM est6_figures").fetchone()[0], 8)    # with and as a plain count


if __name__ == "__main__":
    unittest.main()
