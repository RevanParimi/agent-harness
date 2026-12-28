"""The Estimate page's data (SCR-12): ui/estimates.py on an invented estimator database, an invented queue and invented prices. No model is called."""
from __future__ import annotations

import gzip
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "ui"), str(ROOT / "tests")]

import est_record  # noqa: E402
import est_split  # noqa: E402
import estimate as M  # noqa: E402
import estimates  # noqa: E402
import points as P  # noqa: E402
import server  # noqa: E402
from test_ui_points import Estimator  # noqa: E402

OPUS, SONNET, HAIKU = "claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5"
PRICES = {OPUS: {"input": 4, "cache_write_5m": 5, "cache_write_1h": 8, "cache_read": .2, "output": 20},
          SONNET: {"input": 2, "cache_write_5m": 2.5, "cache_write_1h": 4, "cache_read": .1, "output": 10}}
WAITING = [{"id": "WEB-90", "title": "A new menu: with pictures", "status": "todo", "scope": "planned", "points": 3, "lane": "light"},
           {"id": "WEB-91", "title": "Pay by card", "status": "blocked", "scope": "planned", "points": 5, "review_lane": "decision path"},
           {"id": "WEB-92", "title": "Not now", "status": "todo", "scope": "paused", "points": 3},
           {"id": "WEB-93", "title": "Under way", "status": "in_progress", "scope": "planned", "points": 2}]
RATIO = {"low": .5, "middle": .9, "high": 2.0, "cases": 14}
STORIES = {"stories": [{"title": f"Part {i}", "what": "It is built.", "places": 1, "unknowns": 1, "risk": 0, "tests": 1, "screens": 0, "services": 0} for i in (1, 2, 3)]}


MADE: dict[int, bytes] = {}


class Box:
    """An invented estimator folder: the database, its config, the state file and one lane's list, prices, a repository."""

    def __init__(self, folder: Path, stories: int = 40, est: Estimator | None = None):
        self.folder = folder
        folder.mkdir(exist_ok=True)
        if est is None and stories in MADE:                    # the same past for most tests: made once, then copied
            (folder / "estimator.db").write_bytes(MADE[stories])
            est = Estimator.__new__(Estimator)
            est.path, est.n, est.sizes = folder / "estimator.db", stories, True
            self.est = est
        else:
            self.est = est or Estimator(folder)
            for i in range(0 if est else stories):
                self.est.story(f"OLD-{i}", 40 + 20 * (i % 4), (1, 3)[i % 2], hours=1 + i % 3, title=f"Old work {i}")
            self.work()
            if est is None:
                MADE[stories] = self.est.path.read_bytes()
        self.path = self.est.path
        repo = folder / "repo"
        repo.mkdir()
        self.git = lambda *a: subprocess.run(["git", "-C", str(repo), "-c", "user.name=a", "-c", "user.email=a@example.com", *a], check=True, capture_output=True)
        (repo / "shop.py").write_text("print('bread')\n")
        self.git("init", "-q", "-b", "main")
        self.git("add", ".")
        self.git("commit", "-q", "-m", "first", "--date=2027-01-01T00:00:00Z")
        self.state(WAITING)
        lane = folder / "screens"
        lane.mkdir()
        (lane / "TASKS.md").write_text("| ID | Task | Status |\n|---|---|---|\n| SCR-90 | Shop window: what a customer sees first, and more words | todo |\n| SCR-91 | Till | doing |\n| SCR-92 | Shelf | waits: the owner |\n")
        self.write("config.json", {"state_repo": str(repo), "state_file": "STATE.json", "state_ref": "main", "split": str(folder / "requirements.json"),
                                   "calib": {"models": {"opus": OPUS, "sonnet": SONNET, "haiku": HAIKU}}, "lanes": [{"name": "screens", "dir": str(lane), "list": "TASKS.md"}]})
        self.write("requirements.json", {"repos": {"shop": {"path": str(repo), "ref": "main"}}, "requirements": [{"id": "R1", "text": "private words"}]})
        self.write("prices.json", PRICES)
        self.split_measured()

    def write(self, name, data):
        (self.folder / name).write_text(json.dumps(data))

    def state(self, tasks):
        (self.folder / "repo" / "STATE.json").write_text(json.dumps({"tasks": tasks}))

    def work(self, model=lambda task, job: SONNET if job == "build" else OPUS):
        """The models of each job and the sessions, from the stories that are there."""
        counts = "fresh_input, cache_write_5m, cache_write_1h, cache_read, output"
        with self.est.db() as db:
            db.executescript(f"DROP TABLE IF EXISTS est_job_models; DROP TABLE IF EXISTS est_sessions; CREATE TABLE est_job_models(task, job, model, {counts}, units);"
                             "CREATE TABLE est_sessions(session_id, task, units, working_s, first_at, last_at);")
            db.execute("UPDATE est_jobs SET units = cache_read * .05 / 1e6")
            for task, job, *row in db.execute(f"SELECT task, job, {counts}, units FROM est_jobs").fetchall():
                db.execute("INSERT INTO est_job_models VALUES(?,?,?,?,?,?,?,?,?)", (task, job, model(task, job), *row))
            db.execute("INSERT INTO est_sessions SELECT 's-' || task, task, units, working_s, first_at, last_at FROM est_stories")

    def split_measured(self, passed=False):
        with self.est.db() as db:
            est_split.tables(db)
            db.execute("DELETE FROM est5_figures")
            db.executemany("INSERT INTO est5_figures VALUES(?, ?, 'now')", [("ratio", json.dumps(RATIO)), ("pass", json.dumps({"held": True, "width": passed}))])
            for i, (units, seconds) in enumerate(((.02, 9), (.008, 11), (.008, 14))):
                db.execute("INSERT OR REPLACE INTO est5_splits VALUES('R1', ?, ?, 7, 20, '[]', 1, 900, ?, ?, 'x', 'now')", (i, OPUS, units, seconds))

    def tested(self, name="3 units", **more):
        with self.est.db() as db:
            db.execute("CREATE TABLE IF NOT EXISTS est6_figures(name TEXT PRIMARY KEY, value TEXT, at TEXT)")
            db.execute("INSERT INTO est6_figures VALUES(?, ?, '2027-03-09T20:00:00Z')", (name, json.dumps({"runs": 135, "separate": 14, "share under upper": 1, "worst upper/middle": 1.66, "verdict": "failed", "stories": 38, "method": M.METHOD, **more})))


class Data(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.box = Box(Path(tmp.name) / "est")

    def estimate(self, *stories, **how):
        return estimates.estimate_data(self.box.path, list(stories), **how)

    def raw(self, asked, **how):
        with self.box.est.db() as db:
            return M.estimate(db, asked, prices=PRICES, **how)


class Queue(Data):
    def queue(self, **how):
        return estimates.queue_data(self.box.path, **how)

    def test_what_waits_has_its_words_its_size_and_its_list(self):
        got = self.queue()["queue"]
        self.assertEqual([(s["id"], s["title"], s["where"], s["size"], s["lane"]) for s in got], [
            ("WEB-90", "A new menu: with pictures", "state", 3, "light"), ("WEB-91", "Pay by card", "state", 5, "decision"),
            ("SCR-90", "Shop window: what a customer sees first, and more words", "screens", None, None), ("SCR-92", "Shelf", "screens", None, None)])

    def test_a_list_with_names_is_asked_for_them_first(self):
        (self.box.folder / "screens" / "TASKS.md").write_text("| ID | Name | Task | Status |\n|---|---|---|---|\n| SCR-90 | The window of the whole shop: a first look | Shop window: words | todo |\n"
                                                              "| SCR-92 |  | Shelf | todo |\n")
        self.assertEqual([s["title"] for s in self.queue()["queue"] if s["id"].startswith("SCR")], ["The window of the whole shop: a first look", None])

    def test_a_lists_row_is_cut_to_a_name_that_still_says_something(self):
        for row, name in (("Approvals: what will change, cost, risk, undo; approve or send back", "Approvals: what will change, cost, risk, undo"),
                          ("The same task on every model, by job: tokens, time", "The same task on every model, by job"), ("Till", "Till"),
                          ("**Moving** `old.db` into the schema: steps", "Moving old.db into the schema"), ("API: " + "each screen " * 20, "API: " + "each screen " * 7 + "…")):
            with self.subTest(row[:20]):
                self.assertEqual(estimates.short(row), name)

    def test_the_models_to_choose_are_the_ones_named_in_the_config_that_have_a_price(self):
        self.assertEqual(self.queue()["models"], [OPUS, SONNET])

    def test_a_typical_story_and_how_fresh_the_figures_are(self):
        got = self.queue()
        self.assertEqual((got["known"], got["typical"]), (40, {"units": 3.5, "hours": 2.0}))
        self.assertEqual(got["collected_at"], "2027-03-11T03:00:00Z")

    def test_the_split_says_what_it_takes_and_names_its_repositories_but_no_private_word(self):
        got = self.queue()
        self.assertEqual(got["split"], {"model": OPUS, "repos": ["shop"], "units": .008, "seconds": 11, "cases": 14})
        self.assertNotIn("private", json.dumps(got))

    def test_a_split_never_measured_is_not_offered(self):
        with self.box.est.db() as db:
            db.execute("DELETE FROM est5_figures")
        self.assertIsNone(self.queue()["split"])

    def test_a_queue_that_cannot_be_read_is_said_and_the_rest_stands(self):
        (self.box.folder / "repo" / "STATE.json").unlink()
        got = self.queue()
        self.assertEqual((got["queue"], got["known"]), (None, 40))
        (self.box.folder / "config.json").unlink()
        self.assertIsNone(self.queue()["queue"])

    def test_a_list_of_a_lane_that_is_gone_is_named(self):
        (self.box.folder / "screens" / "TASKS.md").unlink()
        got = self.queue()
        self.assertEqual((got["queue"], got["missing"]), ([], ["screens"]))

    def test_the_same_reading_is_only_said(self):
        first = self.queue()
        self.assertEqual({k: v for k, v in self.queue(seen=first["seen"]).items() if k != "now"}, {"seen": first["seen"], "same": True})
        self.box.state(WAITING[:1])
        self.assertNotIn("same", self.queue(seen=first["seen"]))

    def test_nothing_is_written(self):
        before = {p: p.read_bytes() for p in self.box.folder.rglob("*") if p.is_file() and ".git" not in p.parts}
        self.queue()
        self.estimate("WEB-90")
        self.assertEqual({p: p.read_bytes() for p in self.box.folder.rglob("*") if p.is_file() and ".git" not in p.parts}, before)


class Figures(Data):
    def test_they_are_the_estimators_own(self):
        got, own = self.estimate("WEB-90", "WEB-91"), self.raw([{"lane": "light", "size": 3}, {"lane": "decision", "size": 5}])
        self.assertEqual((got["count"], got["total"], got["dollars"], got["range"]), (2, own["total"], own["dollars"], own["range"]))
        self.assertEqual([(j["job"], j["units"], j["hours"]) for j in got["jobs"]], [(j["job"], j["units"], j["hours"]) for j in own["jobs"]])
        # the parts and the shared work add up to the middle
        self.assertAlmostEqual(sum(j["units"] for j in got["jobs"]) + got["shared"]["units"], got["total"]["units"]["mid"])
        self.assertAlmostEqual(sum(j["hours"] for j in got["jobs"]) + got["shared"]["hours"], got["total"]["hours"]["mid"])

    def test_no_story_named_means_all_that_wait(self):
        self.assertEqual(self.estimate()["ids"], ["WEB-90", "WEB-91", "SCR-90", "SCR-92"])

    def test_a_story_that_no_longer_waits_is_left_out_and_named(self):
        got = self.estimate("WEB-90", "WEB-93", "NO-1")
        self.assertEqual((got["count"], got["ids"], got["gone"]), (1, ["WEB-90"], ["WEB-93", "NO-1"]))
        self.assertEqual({k: self.estimate("NO-1")[k] for k in ("count", "gone")}, {"count": 0, "gone": ["NO-1"]})

    def test_a_model_with_no_measured_factor_is_not_measured_and_the_pasts_figure_is_named_apart(self):
        got = self.estimate("WEB-90", models={"build": OPUS})
        build = next(j for j in got["jobs"] if j["job"] == "build")
        self.assertEqual((build["model"], build["units"], build["hours"]), (OPUS, None, None))
        self.assertGreater(build["past_units"], 0)
        self.assertIsNone(got["total"])
        self.assertGreater(got["past_total"]["units"]["mid"], 0)
        self.assertEqual((got["dollars"], got["past_dollars"]["mid"] > 0), (None, True))
        self.assertEqual((got["not_measured"], got["compared"]), ([["build", OPUS], ["build", SONNET]], False))

    def test_the_model_the_past_used_needs_no_factor(self):
        got = self.estimate("WEB-90", models={"build": SONNET})
        self.assertAlmostEqual(got["total"]["units"]["mid"], self.estimate("WEB-90")["total"]["units"]["mid"])

    def test_a_measured_factor_is_used(self):
        self.box.write("factors.json", {"base": OPUS, "jobs": {"build": {SONNET: {"units": 2.0, "hours": 1.0, "cases": 12}}}})
        was, got = self.estimate("WEB-90"), self.estimate("WEB-90", models={"build": OPUS})
        build = lambda e: next(j["units"] for j in e["jobs"] if j["job"] == "build")  # noqa: E731
        self.assertAlmostEqual(build(got), build(was) / 2)
        self.assertTrue(got["compared"])

    def test_a_factors_file_that_cannot_be_right_is_said(self):
        self.box.write("factors.json", {"jobs": {}, "same_as": {"a": "b"}})
        self.assertIn("base", self.estimate("WEB-90")["cannot"])

    def test_the_past_models_of_a_job_are_named(self):
        got = {j["job"]: j["past_models"] for j in self.estimate("WEB-90")["jobs"]}
        self.assertEqual((got["build"], got["plan"]), ({SONNET: 1.0}, {OPUS: 1.0}))

    def test_too_few_finished_stories_give_no_figure_but_a_reason(self):
        with tempfile.TemporaryDirectory() as tmp:
            box = Box(Path(tmp) / "est", stories=9)
            self.assertIn("too few to say", estimates.estimate_data(box.path, ["WEB-90"])["cannot"])

    def test_with_no_price_list_there_are_no_dollars(self):
        (self.box.folder / "prices.json").unlink()
        self.assertEqual([self.estimate("WEB-90")[k] for k in ("dollars", "priced")], [None, False])

    def judged(self, count, lane="light", size=None, off=0):
        """The record of `count` finished stories, each with an estimate made before its work; its card gave the points it has, or `size`."""
        with self.box.est.db() as db:
            db.executescript(est_record.TABLES)
            rows = db.execute("SELECT task, points, first_at, last_at, units FROM est_stories WHERE finished = 1 ORDER BY first_at DESC LIMIT ? OFFSET ?", (count, off)).fetchall()
            for task, points, first, last, units in rows:
                db.execute("INSERT INTO est8_record VALUES(?, 1, 'state', ?, ?, ?, ?, ?, 30, 1, 2, 3, 1, 2, 3, '{}')", (task, lane, size or points, M.METHOD, first, first))
                db.execute("INSERT INTO est8_used VALUES(?, ?, 1, ?, ?, ?, ?, ?)", (task, units, first, last, last, last, last))

    def sizes_decide(self, judged=12):
        """A longer past, in which the size decides what a story took and a plain count cannot follow; four stories had 5 points. The record has judged the newest."""
        with self.box.est.db() as db:
            names = [r[1] for r in db.execute("PRAGMA table_info(est_stories)")]
            for i in (1, 2):
                took = {"task": f"'{'AB'[i - 1]}LD-' || substr(task, 5)", **{c: f"strftime('%Y-%m-%dT%H:%M:%SZ', {c}, '+{i * 30} days')" for c in ("first_at", "last_at")}}
                db.execute(f"INSERT INTO est_stories SELECT {', '.join(took.get(n, n) for n in names)} FROM est_stories WHERE task LIKE 'OLD-%'")
            db.execute("UPDATE est_stories SET points = CASE WHEN CAST(substr(task, 5) AS INT) / 8 * 7 % 5 < 2 THEN 1 ELSE 3 END")
            db.execute("UPDATE est_stories SET units = points * points")
            db.execute("UPDATE est_stories SET points = 5 WHERE task IN ('BLD-36', 'BLD-37', 'BLD-38', 'BLD-39')")
        self.judged(judged)

    def test_sizes_are_used_once_the_record_has_proved_them(self):
        self.sizes_decide()
        got, own = self.estimate("WEB-90", "WEB-91"), self.raw([{"lane": "light", "size": 3}, {"lane": "decision", "size": 5}])
        self.assertEqual((got["use"], got["chosen"], got["thin"]), ("size", "size", [5]))         # 5 points: only four finished stories have them
        self.assertEqual((got["proof"], got["total"]), (own["errors"], own["total"]))
        self.assertEqual(got["proof"]["size"]["cases"], 12)
        self.assertLess(got["proof"]["size"]["with"], got["proof"]["size"]["plain"])
        self.assertEqual(got["newer"], P.points_data(self.box.est.path)["foretell"])       # the Points page's own verdict

    def test_sizes_the_record_has_not_proved_are_not_used(self):
        self.sizes_decide(judged=9)                                 # the same past, one judged story short
        got = self.estimate("WEB-90", "WEB-91")
        self.assertEqual((got["use"], got["chosen"], got["thin"], got["newer"], got["proof"]["size"]), (None, None, [], None, {"cases": 9}))

    def test_a_larger_story_is_never_estimated_lower(self):
        """The fault of the first version: 5 points, of which few and small ones had finished, came out below 3 points."""
        self.sizes_decide()
        with self.box.est.db() as db:
            db.execute("UPDATE est_stories SET units = 1 WHERE points = 5")
        one = lambda ident: self.estimate(ident)["total"]["units"]["mid"]  # noqa: E731
        self.assertEqual(self.estimate("WEB-91")["use"], "size")
        self.assertGreaterEqual(one("WEB-91"), one("WEB-90") - 1e-9)

    def test_a_story_without_a_size_among_them_makes_it_a_plain_count(self):
        self.sizes_decide()
        got = self.estimate("WEB-90", "SCR-90")
        self.assertEqual((got["use"], got["chosen"]), (None, "size"))

    def test_what_the_estimator_adds_about_the_chosen_models_is_passed_on(self):
        self.box.write("prices.json", {**PRICES, SONNET: {**PRICES[SONNET], "over": {"prompt": 100000}}})
        self.box.write("factors.json", {"base": OPUS, "same_as": {"old": OPUS}, "grades_corrected": {"build": {"build-3": 2}}, "jobs": {"build": {SONNET: {"units": 2.0, "hours": 1.0, "cases": 12, "no_pass": .08}}}})
        got = self.estimate("WEB-90", models={"build": OPUS})["notes"]
        self.assertEqual(len(got), 3, got)
        for words in ("grades corrected by hand (build-3: 2 runs)", "8% of the draws behind the factor of build on " + SONNET, SONNET + " costs more above 100,000 prompt tokens"):
            self.assertTrue(any(words in note for note in got), got)
        (self.box.folder / "factors.json").unlink()
        self.box.write("prices.json", PRICES)
        self.assertEqual(self.estimate("WEB-90")["notes"], [])

    def test_a_planned_story_has_no_size_also_when_sizes_count(self):
        self.sizes_decide()
        self.assertEqual(self.estimate("WEB-90")["use"], "size")
        self.assertIsNone(self.estimate(planned=3)["use"])

    def test_how_it_did_on_past_runs_is_the_test_of_the_way_it_was_made(self):
        self.box.tested("10 units, plain count")
        self.box.tested("10 units", **{"worst upper/middle": 9})
        self.box.tested("20 units, plain count", method="older")
        got = self.estimate("WEB-90")
        self.assertEqual((got["use"], got["newer"]), (None, None))
        self.assertEqual(got["tested"], [{"of": 10, "measure": "units", "runs": 135, "separate": 14, "under": 1, "widest": 1.66, "verdict": "failed", "stories": 38, "at": "2027-03-09T20:00:00Z"}])

    def test_a_planned_split_counts_each_story_alike_and_takes_the_measured_ratio(self):
        got = self.estimate(planned=3)
        own = self.raw([{}] * 3, planned=True)
        self.assertEqual((got["count"], got["total"]), (3, own["total"]))
        self.assertEqual({k: got["planned"][k] for k in ("low", "middle", "high", "cases", "passed")}, {**RATIO, "passed": False})

    def test_an_answer_is_worked_out_afresh_when_the_figures_change(self):
        was = self.estimate("WEB-90")["total"]["units"]["mid"]
        self.box.est.story("NEW-1", 4000, 3)
        self.box.work()
        with self.box.est.db() as db:
            db.execute("UPDATE est_meta SET value = '2027-03-11T05:00:00Z' WHERE key = 'filled_at'")
        self.assertGreater(self.estimate("WEB-90")["total"]["units"]["mid"], was)

    def test_a_database_that_is_not_there(self):
        with self.assertRaises(estimates.Unread):
            estimates.estimate_data(self.box.folder / "none.db", ["WEB-90"])


class Split(Data):
    def setUp(self):
        super().setUp()
        self.asked, self.go = [], threading.Event()
        self.answer = est_split.stories_of(json.dumps(STORIES))
        self.go.set()

        def call(model, system, asked, read, tries):
            self.asked.append((model, system, asked))
            self.go.wait(5)
            return self.answer, {"tries": 1, "seconds": 9.0, "units": .01, "output": 400}

        self.splits = estimates.Splits(self.box.path, call=call)

    def ended(self, ident):
        for _ in range(100):
            got = self.splits.one(ident)
            if got["state"] != "running":
                return got
            time.sleep(.02)
        self.fail("it did not end")

    def test_the_words_and_the_files_of_now_go_to_the_model_that_was_tested(self):
        first = self.splits.ask("Sell bread online, please.", "shop")
        got = self.ended(first["id"])
        self.assertEqual((got["state"], got["words"], got["units"]), ("done", "Sell bread online, please.", .01))
        self.assertEqual(got["stories"], [{"title": f"Part {i}", "what": "It is built."} for i in (1, 2, 3)])
        model, system, asked = self.asked[0]
        self.assertEqual((model, system), (OPUS, est_split.SPLIT))
        self.assertIn("Sell bread online, please.", asked)
        self.assertIn("shop.py", asked)

    def test_the_same_words_are_not_asked_twice(self):
        ident = self.splits.ask("Sell bread online, please.", "shop")["id"]
        self.ended(ident)
        again = self.splits.ask("  Sell bread online, please.\n", "shop")
        self.assertEqual((again["id"], again["state"], len(self.asked)), (ident, "done", 1))

    def test_one_at_a_time(self):
        self.go.clear()
        ident = self.splits.ask("Sell bread online, please.", "shop")["id"]
        self.assertEqual(self.splits.one(ident)["state"], "running")
        with self.assertRaises(estimates.Refused):
            self.splits.ask("Sell cakes online, please.", "shop")
        self.go.set()
        self.ended(ident)
        self.ended(self.splits.ask("Sell cakes online, please.", "shop")["id"])

    def test_no_usable_answer_is_said_and_can_be_asked_again(self):
        self.answer = None
        ident = self.splits.ask("Sell bread online, please.", "shop")["id"]
        self.assertEqual(self.ended(ident)["state"], "failed")
        self.answer = est_split.stories_of(json.dumps(STORIES))
        self.splits.ask("Sell bread online, please.", "shop")
        self.assertEqual(self.ended(ident)["state"], "done")

    def test_what_breaks_on_the_way_is_a_failure_and_does_not_block_the_next(self):
        def broken(*a, **k):
            raise RuntimeError("no such program")
        self.splits.call = broken
        self.assertEqual(self.ended(self.splits.ask("Sell bread online, please.", "shop")["id"])["state"], "failed")
        self.assertEqual(self.ended(self.splits.ask("Sell cakes online, please.", "shop")["id"])["state"], "failed")

    def test_words_too_few_too_many_or_of_no_known_repository_are_refused(self):
        for words, repo in (("Bread", "shop"), ("x " * estimates.MOST, "shop"), ("Sell bread online, please.", "/etc"), (None, "shop"), ("Sell bread online, please.", ["shop"])):
            with self.subTest(str(words)[:9]), self.assertRaises(estimates.Refused):
                self.splits.ask(words, repo)
        self.assertEqual(self.asked, [])

    def test_only_the_last_ones_are_kept(self):
        first = self.splits.ask("Sell bread online, please.", "shop")["id"]
        self.ended(first)
        for i in range(estimates.KEPT):
            self.ended(self.splits.ask(f"Sell {i} cakes online, please.", "shop")["id"])
        with self.assertRaises(estimates.NotFound):
            self.splits.one(first)


class Served(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.box = Box(Path(tmp.name) / "est")
        self.asked = []

        def call(model, system, asked, read, tries):
            self.asked.append(asked)
            return est_split.stories_of(json.dumps(STORIES)), {"tries": 1, "seconds": 9.0, "units": .01, "output": 400}

        self.httpd = server.make_server(0, db=Path(tmp.name) / "none.db", font=Path(tmp.name) / "none", estimator=self.box.path, split_call=call)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def ask(self, path, method="GET", body=None, headers=None):
        with closing(HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=10)) as conn:
            conn.request(method, path, body=body, headers={"Accept-Encoding": "gzip", **(headers or {})})
            reply = conn.getresponse()
            got = reply.read()
            return reply.status, json.loads(gzip.decompress(got) if reply.headers.get("Content-Encoding") == "gzip" else got)

    OURS = {"Content-Type": "application/json", "X-Harness-Page": "estimate"}

    def test_the_queue_and_an_estimate(self):
        self.assertEqual(self.ask("/queue.json")[1]["known"], 40)
        status, got = self.ask(f"/estimate.json?stories=WEB-90,SCR-90&model=build:{OPUS}")
        self.assertEqual((status, got["ids"], got["total"]), (200, ["WEB-90", "SCR-90"], None))
        self.assertEqual(self.ask("/estimate.json?planned=3")[1]["count"], 3)

    def test_the_first_answer_of_a_visit_brings_the_estimate_that_would_be_asked_for_next(self):
        plain, first = self.ask("/queue.json")[1], self.ask("/queue.json?first=1")[1]
        self.assertNotIn("estimate", plain)
        self.assertEqual(first.pop("estimate"), self.ask("/estimate.json")[1])
        self.assertEqual({**first, "now": 0}, {**plain, "now": 0})                      # the mark too, so the next asking says "the same"
        self.assertTrue(self.ask("/queue.json?seen=" + first["seen"])[1]["same"])

    def test_a_question_that_makes_no_sense_is_refused(self):
        for query in ("planned=0", "planned=x", "planned=1000", "model=cook:" + OPUS, "model=build", "model=build:no-such"):
            with self.subTest(query):
                self.assertEqual(self.ask("/estimate.json?" + query)[0], 400)

    def test_without_the_estimators_programs_only_this_page_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copytree(ROOT / "ui", Path(tmp) / "ui", ignore=shutil.ignore_patterns("__pycache__"))
            run = subprocess.run([sys.executable, "-c", "import server, estimates, pathlib\nserver.make_server(0).server_close()\n"
                                  "for ask in (estimates.queue_data, estimates.estimate_data, lambda path: estimates.question(path, {}), lambda path: estimates.Splits(path).ask('Sell bread online, please.', 'shop')):\n"
                                  " try: ask(pathlib.Path(" + repr(str(self.box.path)) + "))\n except estimates.Unread: print('unread')"],
                                 cwd=Path(tmp) / "ui", capture_output=True, text=True, timeout=30)
        self.assertEqual((run.returncode, run.stdout.split()), (0, ["unread"] * 4), run.stderr)

    def test_a_split_is_asked_for_and_read(self):
        status, got = self.ask("/split", "POST", json.dumps({"words": "Sell bread online, please.", "repo": "shop"}), self.OURS)
        self.assertEqual(status, 200)
        for _ in range(100):
            status, now = self.ask("/split.json?id=" + got["id"])
            if now["state"] != "running":
                break
            time.sleep(.02)
        self.assertEqual((status, now["state"], len(now["stories"])), (200, "done", 3))
        self.assertEqual(self.ask("/split.json?id=nope")[0], 404)

    def test_no_other_site_can_start_one(self):
        body = json.dumps({"words": "Sell bread online, please.", "repo": "shop"})
        for headers in ({}, {"Content-Type": "application/json"}, {"Content-Type": "text/plain", "X-Harness-Page": "estimate"}, {**self.OURS, "Sec-Fetch-Site": "cross-site"}):
            with self.subTest(headers=headers):
                self.assertEqual(self.ask("/split", "POST", body, headers)[0], 403)
        self.assertEqual(self.asked, [])

    def test_a_broken_or_too_long_question(self):
        self.assertEqual(self.ask("/split", "POST", "{", self.OURS)[0], 400)
        self.assertEqual(self.ask("/split", "POST", "[]", self.OURS)[0], 400)
        self.assertEqual(self.ask("/split", "POST", "x" * (server.LONGEST + 1), self.OURS)[0], 413)
        self.assertEqual(self.ask("/sessions.json", "POST", "{}", self.OURS)[0], 404)


if __name__ == "__main__":
    unittest.main()
