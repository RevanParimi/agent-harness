"""The Story points page's data (SCR-11): ui/points.py on an invented estimator database."""
from __future__ import annotations

import gzip
import json
import sqlite3
import sys
import tempfile
import threading
import unittest
from contextlib import closing
from datetime import datetime, timedelta
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "ui")]

import est_points  # noqa: E402
import points  # noqa: E402
import server  # noqa: E402

COUNTS = ("fresh_input", "cache_write_5m", "cache_write_1h", "cache_read", "output")
TIMES = ("working_s", "model_s", "tool_s", "wait_limit_s", "wait_lock_s", "wait_owner_s", "wait_idle_s", "waiting_s", "left_open_s")
TABLES = f"""
CREATE TABLE est_stories(task, track, {', '.join(COUNTS)}, units, calls, sessions, model, effort, first_at, last_at, {', '.join(TIMES)}, between_s,
  sum_job_working_s, card, risk, finished, points, points_now, points_before_start, PRIMARY KEY(task));
CREATE TABLE est_jobs(task, job, {', '.join(COUNTS)}, units, calls, sessions, model, effort, first_at, last_at, {', '.join(TIMES)}, PRIMARY KEY(task, job));
CREATE TABLE est_meta(key, value, PRIMARY KEY(key));
"""
M = 1_000_000
START = datetime(2027, 1, 4, 4, 0)
NOW = "2027-03-11T04:00:00Z"
UNITS = {"plan": .1, "build": .5, "check": .1, "fix": .2, "review": .1}


class Estimator:
    """An invented database. A story takes `size` million tokens, split over its jobs as UNITS says unless `jobs` does."""

    def __init__(self, folder: Path, sizes: bool = True):
        self.path, self.n, self.sizes = folder / "estimator.db", 0, sizes
        with self.db() as db:
            db.executescript(TABLES)
            if sizes:
                est_points.tables(db)
            db.executemany("INSERT INTO est_meta VALUES(?, ?)", [("filled_at", "2027-03-11T03:30:00Z"), ("log_collected", "2027-03-11T03:00:00Z")])

    def db(self):
        db = sqlite3.connect(self.path)
        return _Closing(db)

    def add(self, table, **row):
        with self.db() as db:
            db.execute(f"INSERT OR REPLACE INTO {table}({','.join(row)}) VALUES({','.join('?' * len(row))})", list(row.values()))

    def story(self, task, size, given, hours=1.0, jobs=None, card=None, rated=None, title=None, **more):
        self.n += 1
        first = START + timedelta(hours=9 * self.n)
        stamp = "%Y-%m-%dT%H:%M:%SZ"
        self.add("est_stories", **{**dict(task=task, track="runner", fresh_input=0, cache_write_5m=0, cache_write_1h=0, cache_read=size * M, output=0, units=size * .05, calls=9,
                                          sessions=2, model="claude-opus-5-6", effort="high", first_at=first.strftime(stamp), last_at=(first + timedelta(hours=3)).strftime(stamp),
                                          working_s=hours * 3600, waiting_s=1800, card=task, risk="light", finished=1, points=given, points_now=given,
                                          points_before_start=None if given is None else 1), **more})
        for job, tokens in (jobs or {k: size * v for k, v in UNITS.items()}).items():
            self.add("est_jobs", task=task, job=job, fresh_input=0, cache_write_5m=0, cache_write_1h=0, cache_read=tokens * M, output=0, working_s=hours * 600)
        if self.sizes and (card is not None or rated or title):
            lane, text = "light", f"# {task}\n\nDo it."
            title = title or f"The work of {task}"
            self.add("est2_cards", task=task, title=title, lane=lane, points=given if card is None else card, text=text, left_out=None)
            mark = est_points.mark_of(est_points.question(title, lane, text))
            for i, one in enumerate(rated or []):
                self.add("est2_ratings", task=task, rater=f"r{i}", model=["claude-opus-5-6", "claude-sonnet-5-6"][i], size=one, asked=mark, why="Two parts.", rated_at="2027-03-10T00:00:00Z")


class _Closing:
    def __init__(self, db):
        self.held = db

    def __enter__(self):
        return self.held

    def __exit__(self, *_):
        self.held.commit()
        self.held.close()


class Data(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.est = Estimator(self.folder)

    def data(self, **how):
        return points.points_data(self.est.path, **how)

    def one(self, ident="WEB-1"):
        return next(s for s in self.data()["stories"] if s["id"] == ident)

    def test_a_story_has_all_its_tokens_its_hours_and_the_same_for_each_job(self):
        self.est.story("WEB-1", 10, 3, hours=2.5, title="A blue menu", risk="decision", model="claude-sonnet-5-5")
        with self.est.db() as db:
            db.execute("UPDATE est_stories SET fresh_input = 1, cache_write_5m = 20, cache_write_1h = 300, output = 4000")
        got = self.one()
        self.assertEqual({k: got[k] for k in ("id", "title", "points", "tokens", "hours", "waiting", "sessions", "lane", "model")},
                         {"id": "WEB-1", "title": "A blue menu", "points": 3, "tokens": 10 * M + 4321, "hours": 2.5, "waiting": .5, "sessions": 2, "lane": "decision", "model": "sonnet"})
        self.assertEqual(got["jobs"]["build"], {"tokens": 5 * M, "hours": round(2.5 / 6, 4)})
        self.assertEqual(sum(j["tokens"] for j in got["jobs"].values()), 10 * M)

    def test_the_size_that_counts_is_the_one_it_had_when_the_work_began(self):
        self.est.story("WEB-1", 10, 2, card=5, points_now=8)          # first 2, 5 on its card at the start, 8 today
        self.est.story("WEB-2", 10, 3)                                # no card on record: the first size
        self.est.story("WEB-3", 10, 3, card=3)
        self.assertEqual([(s["points"], s["now"]) for s in self.data()["stories"]], [(5, 8), (3, None), (3, None)])

    def test_only_finished_stories_that_had_points_before_the_work_and_the_others_are_counted(self):
        self.est.story("WEB-1", 10, 3)
        self.est.story("WEB-2", 10, 3, finished=0)
        self.est.story("WEB-3", 10, 1, points_before_start=0)
        self.est.story("SCR-1", 10, None, track="screens")
        self.est.story("SCR-2", 10, None, track="screens")
        self.est.story("shared:triage", 10, None, track="shared")
        got = self.data()
        self.assertEqual([s["id"] for s in got["stories"]], ["WEB-1"])
        self.assertEqual(got["left"], {"late": 1, "none": 2, "steps": 0})

    def test_a_step_of_a_larger_card_is_no_story_of_its_own(self):
        self.est.story("WEB-1", 10, 3)
        self.est.story("WEB-2", 10, 3, card=None)
        with self.est.db() as db:
            db.execute("UPDATE est_stories SET card = NULL WHERE task = 'WEB-2'")          # not known: taken as its own
        for i in range(3):
            self.est.story(f"PART{i}", 10, 5)
        self.est.story("PART3", 10, None)
        with self.est.db() as db:
            db.execute("UPDATE est_stories SET card = 'WEB-9' WHERE task LIKE 'PART%'")
        got = self.data()
        self.assertEqual([s["id"] for s in got["stories"]], ["WEB-1", "WEB-2"])
        self.assertEqual(got["left"], {"late": 0, "none": 0, "steps": 4})                  # one without points too: a step first

    def test_time_that_was_not_recorded_is_none_and_not_zero(self):
        self.est.story("WEB-1", 10, 3, working_s=None)
        self.assertIsNone(self.one()["hours"])

    def test_the_two_ratings_count_only_when_both_are_of_the_card_as_it_reads_now(self):
        self.est.story("WEB-1", 10, 3, rated=[3, 5])
        self.est.story("WEB-2", 10, 3, rated=[3])
        self.est.story("WEB-3", 10, 3, rated=[5, 5])
        with self.est.db() as db:
            db.execute("UPDATE est2_cards SET text = 'another' WHERE task = 'WEB-3'")
        got = {s["id"]: s["rated"] for s in self.data()["stories"]}
        self.assertEqual(got["WEB-1"], [{"by": "opus", "size": 3}, {"by": "sonnet", "size": 5}])
        self.assertEqual((got["WEB-2"], got["WEB-3"]), (None, None))

    def test_without_the_tables_of_sizes_the_stories_still_stand(self):
        with tempfile.TemporaryDirectory() as tmp:
            est = Estimator(Path(tmp), sizes=False)
            est.story("WEB-1", 10, 3)
            got = points.points_data(est.path)
        self.assertEqual([(s["id"], s["title"], s["points"], s["rated"]) for s in got["stories"]], [("WEB-1", None, 3, None)])

    def test_the_forecast_is_the_estimators_own_and_from_older_stories_only(self):
        # size decides the tokens wholly, and the hours not at all
        for i in range(90):
            given = (1, 2, 3, 5)[i % 4]
            self.est.story(f"WEB-{i}", given * 10 + i % 3, given, hours=1 + (i * 7 % 5) / 10)
        got = self.data()["foretell"]
        rows = [{"first": s["first"], "last": s["at"], "y": s["tokens"], "x": [0]} for s in self.data()["stories"]]
        self.assertAlmostEqual(got["tokens"]["without"], est_points.typical(est_points.held_out(rows, est_points.HALF)), places=3)
        self.assertEqual((got["tokens"]["newest"], got["tokens"]["older"]), (30, 60))
        self.assertLess(got["tokens"]["with"], .15)
        self.assertGreater(got["tokens"]["without"], .3)
        self.assertEqual((got["tokens"]["says"], got["hours"]["says"]), ("better", "unsure"))
        low, high = got["tokens"]["range"]
        self.assertTrue(low <= got["tokens"]["with"] <= high)

    def test_with_few_stories_nothing_is_foretold(self):
        for i in range(59):
            self.est.story(f"WEB-{i}", 10, 3)
        self.assertEqual(self.data()["foretell"], {"tokens": None, "hours": None})

    def test_a_reading_that_is_no_newer_answers_only_that(self):
        self.est.story("WEB-1", 10, 3)
        first = self.data()
        again = self.data(seen=first["seen"])
        self.assertEqual((again["same"], "stories" in again), (True, False))
        self.assertEqual((first["filled_at"], first["collected_at"]), ("2027-03-11T03:30:00Z", "2027-03-11T03:00:00Z"))
        with self.est.db() as db:
            db.execute("UPDATE est_meta SET value = '2027-03-11T05:00:00Z' WHERE key = 'filled_at'")
        self.assertIn("stories", self.data(seen=first["seen"]))

    def test_it_only_reads(self):
        self.est.story("WEB-1", 10, 3)
        before = self.est.path.read_bytes()
        self.data()
        self.assertEqual(self.est.path.read_bytes(), before)
        self.assertEqual([p.name for p in self.folder.iterdir()], ["estimator.db"])

    def test_a_database_that_is_not_there_is_an_error_and_is_not_made(self):
        with self.assertRaises(points.Unread):
            points.points_data(self.folder / "none.db")
        self.assertFalse((self.folder / "none.db").exists())


class Served(unittest.TestCase):
    def ask(self, path, estimator):
        with tempfile.TemporaryDirectory() as tmp:
            httpd = server.make_server(0, db=Path(tmp) / "none.db", font=Path(tmp) / "none", estimator=estimator)
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            try:
                with closing(HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=10)) as conn:
                    conn.request("GET", path, headers={"Accept-Encoding": "gzip"})
                    reply = conn.getresponse()
                    body = reply.read()
                    return reply.status, json.loads(gzip.decompress(body) if reply.headers.get("Content-Encoding") == "gzip" else body)
            finally:
                httpd.shutdown()
                httpd.server_close()

    def test_the_server_gives_it_and_says_when_it_cannot_be_read(self):
        with tempfile.TemporaryDirectory() as tmp:
            est = Estimator(Path(tmp))
            est.story("WEB-1", 10, 3)
            status, got = self.ask("/points.json", est.path)
            self.assertEqual((status, [s["id"] for s in got["stories"]]), (200, ["WEB-1"]))
            self.assertTrue(self.ask("/points.json?seen=" + quote(got["seen"]), est.path)[1]["same"])
            self.assertEqual(self.ask("/points.json", Path(tmp) / "none.db"), (503, {"error": "The estimator’s data cannot be read."}))


if __name__ == "__main__":
    unittest.main()
