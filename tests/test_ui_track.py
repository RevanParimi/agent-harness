"""The Track record page's data (SCR-14): ui/track.py on an invented estimator folder, whose estimates are kept and closed by est_record.py itself."""
from __future__ import annotations

import gzip
import json
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import closing
from http.client import HTTPConnection
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "ui"), str(ROOT / "tests")]

import est_record  # noqa: E402
import server  # noqa: E402
import track  # noqa: E402
from test_ui_estimate import WAITING, Box  # noqa: E402

KEPT, BEGAN, ENDED, CLOSED = "2027-03-01T04:00:00Z", "2027-03-02T04:00:00Z", "2027-03-02T09:00:00Z", "2027-03-03T04:00:00Z"
JOBS = {"plan": 10, "build": 60, "fix": 30}


def keep(box: Box, now: str = KEPT) -> dict:
    """est_record.py's own run: close what is finished, keep an estimate for what waits."""
    with box.est.db() as db:
        return est_record.record(db, json.loads((box.folder / "config.json").read_text()), now)


def finish(box: Box, task: str, tokens: float, hours: float, first: str = BEGAN, last: str = ENDED, jobs: dict | None = None, **more) -> None:
    """The story's work as the log shows it; `tokens` in millions, each .05 units."""
    box.est.story(task, tokens, None, hours=hours, jobs=jobs or {k: tokens * v / 100 for k, v in JOBS.items()}, first_at=first, last_at=last, **more)
    box.work()


def status(box: Box, **now) -> None:
    box.state([{**t, "status": now.get(t["id"].replace("-", "_"), t["status"])} for t in WAITING])


class Data(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.box = Box(Path(tmp.name) / "est")

    def data(self, **how):
        return track.record_data(self.box.path, **how)

    def one(self, ident="WEB-90"):
        return next(s for s in self.data()["stories"] if s["id"] == ident)

    def closed(self, tokens=100, hours=2.0, **how):
        """WEB-90 estimated, then finished, then closed."""
        keep(self.box)
        finish(self.box, "WEB-90", tokens, hours, **how)
        status(self.box, WEB_90="accepted")
        keep(self.box, CLOSED)


class Stories(Data):
    def test_nothing_kept_yet_is_no_error(self):
        got = self.data()
        self.assertEqual((got["kept"], got["stories"], got["line"]["units"]["cases"]), (0, [], 0))
        self.assertEqual(got["collected_at"], "2027-03-11T03:00:00Z")

    def test_every_story_estimated_is_there_with_its_figures_as_they_were_kept(self):
        keep(self.box)
        got = self.data()
        self.assertEqual((got["kept"], sorted(s["id"] for s in got["stories"])), (4, ["SCR-90", "SCR-92", "WEB-90", "WEB-91"]))
        with self.box.est.db() as db:
            row = db.execute("SELECT units_low, units_mid, units_up, hours_low, hours_mid, hours_up FROM est8_record WHERE task = 'WEB-90'").fetchone()
        one = self.one()
        self.assertEqual([one["estimate"][m][b] for m in ("units", "hours") for b in ("low", "mid", "up")], list(row))
        self.assertEqual({k: one[k] for k in ("title", "where", "size", "lane", "stands", "used", "first", "again")},
                         {"title": "A new menu: with pictures", "where": "state", "size": 3, "lane": "light", "stands": "waits", "used": None, "first": None, "again": []})
        self.assertEqual({k: one["estimate"][k] for k in ("made_at", "known")}, {"made_at": KEPT, "known": 40})

    def test_each_estimate_names_its_method_and_whether_points_counted(self):
        with mock.patch.object(est_record.M, "METHOD", "older"):
            keep(self.box, "2027-02-27T04:00:00Z")
        with self.box.est.db() as db:
            db.execute("DROP TRIGGER est8_record_no_change")
            db.execute("UPDATE est8_record SET detail = json_set(detail, '$.use', 'size')")
        got = self.data()
        self.assertEqual({(s["estimate"]["method"], s["estimate"]["use"]) for s in got["stories"]}, {("older", "size")})
        self.assertEqual((got["method"], got["use"]), (est_record.M.METHOD, "size"))
        keep(self.box)
        got = self.data()
        self.assertEqual({(s["estimate"]["method"], s["estimate"]["use"]) for s in got["stories"]}, {(est_record.M.METHOD, None)})
        self.assertIsNone(got["use"])                                  # that of the newest estimate

    def test_the_jobs_of_an_estimate_add_up_to_its_middle(self):
        keep(self.box)
        one = self.one()
        for m in ("units", "hours"):
            self.assertAlmostEqual(sum(j[m] for j in one["estimate"]["jobs"].values()), one["estimate"][m]["mid"])

    def test_a_finished_story_is_judged_with_what_it_used_job_by_job(self):
        self.closed()
        one = self.one()
        self.assertEqual((one["stands"], one["first"], one["last"], one["closed_at"]), ("judged", BEGAN, ENDED, CLOSED))
        self.assertAlmostEqual(one["used"]["units"], 5.0)
        self.assertAlmostEqual(one["used"]["hours"], 2.0)
        self.assertAlmostEqual(one["used"]["jobs"]["build"]["units"], 3.0)
        self.assertEqual(sorted(one["used"]["jobs"]), ["build", "fix", "plan"])
        self.assertAlmostEqual(sum(j["units"] for j in one["used"]["jobs"].values()), one["used"]["units"])

    def test_the_judged_ones_are_est_records_own(self):
        self.closed()
        with self.box.est.db() as db:
            own = est_record.judged(db)
            line = {m: est_record.summary(own, m) for m in ("units", "hours")}
        got = self.data()
        self.assertEqual([s["id"] for s in got["stories"] if s["stands"] == "judged"], [r["task"] for r in own])
        self.assertEqual({m: {k: got["line"][m][k] for k in line[m]} for m in line}, line)
        self.assertEqual((got["cases"], got["under"], got["width"]), (est_record.CASES, est_record.UNDER, est_record.WIDTH))

    def test_the_range_of_ten_stories_together_is_known_before_anything_is_judged(self):
        keep(self.box)
        with self.box.est.db() as db:                                   # estimates of other days have other ranges
            db.execute("DROP TRIGGER est8_record_no_change")
            for task, up in (("WEB-90", 9), ("SCR-90", 4)):
                db.execute("UPDATE est8_record SET detail = json_set(detail, '$.ten.units', json(?), '$.ten.hours', json(?)) WHERE task = ?", (f"[3, {up}]", f"[2, {up}]", task))
        got, parts = self.data(), {}
        with self.box.est.db() as db:
            for (detail,) in db.execute("SELECT detail FROM est8_record"):
                for m, part in json.loads(detail)["ten"].items():
                    parts.setdefault(m, []).append(part)
        for m in ("units", "hours"):
            self.assertEqual(len(parts[m]), 4)
            widest = max(parts[m], key=lambda p: p[1] / p[0])
            self.assertEqual({k: round(v, 9) for k, v in got["line"][m]["ten"].items()},
                             {"narrow": round(min(up / mid for mid, up in parts[m]), 9), "wide": round(widest[1] / widest[0], 9), "mid": round(widest[0] * 10, 9), "up": round(widest[1] * 10, 9)})
        self.assertEqual((got["ten"], got["line"]["units"]["lost"]), (est_record.TEN, 0))

    def test_an_estimate_that_kept_no_part_of_a_ten_says_nothing_of_its_range(self):
        keep(self.box)
        with self.box.est.db() as db:
            db.execute("DROP TRIGGER est8_record_no_change")
            db.execute("UPDATE est8_record SET detail = json_remove(detail, '$.ten')")
        self.assertIsNone(self.data()["line"]["units"]["ten"])

    def test_one_that_will_never_be_judged_is_not_in_the_range_of_ten(self):
        self.closed(first="2027-02-20T04:00:00Z")
        with self.box.est.db() as db:
            db.execute("DROP TRIGGER est8_record_no_change")
            db.execute("UPDATE est8_record SET detail = json_set(detail, '$.ten.units', json('[1, 99]')) WHERE task = 'WEB-90'")
        self.assertEqual(self.one()["stands"], "late")
        self.assertLess(self.data()["line"]["units"]["ten"]["wide"], 99)

    def test_estimates_kept_without_a_range_for_ten_cost_whole_groups(self):
        """Thirteen of them always lie in at least two groups of ten, full or not, and neither group can count. The rest kept one for units only."""
        with self.box.est.db() as db:
            db.executescript(est_record.TABLES)
            for i in range(21):
                first = f"2027-02-{i + 1:02}T04:00:00Z"
                db.execute("INSERT INTO est8_record VALUES(?, 1, 'state', 'light', 3, 'x', ?, ?, 30, 1, 2, 3, 1, 2, 3, ?)", (f"T-{i:02}", first, first, json.dumps({} if i < 13 else {"ten": {"units": [2, 3]}})))
                db.execute("INSERT INTO est8_used VALUES(?, ?, 1, ?, ?, ?, ?, ?)", (f"T-{i:02}", 2.5, first, first, first, first, first))
        line = self.data()["line"]
        self.assertEqual((line["units"]["lost"], line["hours"]["lost"]), (2, 3))

    def test_the_line_is_judged_on_tens(self):
        """Twenty-one judged stories are two full tens; the one that holds an estimate with no part of a ten has no range."""
        with self.box.est.db() as db:
            db.executescript(est_record.TABLES)
            for i in range(21):
                first = f"2027-02-{i + 1:02}T04:00:00Z"
                db.execute("INSERT INTO est8_record VALUES(?, 1, 'state', 'light', 3, 'x', ?, ?, 30, 1, 2, 3, 1, 2, 3, ?)", (f"T-{i:02}", first, first, json.dumps({} if i == 3 else {"ten": {"units": [2, 3], "hours": [2, 3]}})))
                db.execute("INSERT INTO est8_used VALUES(?, ?, 1, ?, ?, ?, ?, ?)", (f"T-{i:02}", 2.5, first, first, first, first, first))
        line = self.data()["line"]["units"]
        self.assertEqual([line[k] for k in ("cases", "under", "lost", "tens", "tens_under")], [21, 21, 1, 1, 1])
        self.assertNotIn("passed", line)

    def test_an_estimate_made_after_the_work_began_is_never_judged(self):
        self.closed(first="2027-02-20T04:00:00Z")
        self.assertEqual((self.one()["stands"], round(self.one()["used"]["units"], 6)), ("late", 5.0))

    def test_a_story_opened_again_is_not_judged_until_it_is_finished_again(self):
        self.closed()
        with self.box.est.db() as db:
            db.execute("UPDATE est_stories SET finished = 0 WHERE task = 'WEB-90'")
        self.assertEqual(self.one()["stands"], "reopened")

    def test_one_whose_card_was_partly_done_before_is_never_judged(self):
        config = json.loads((self.box.folder / "config.json").read_text())
        lane = self.box.folder / "steps"
        lane.mkdir()
        (lane / "STEPS.md").write_text("| ID | Step | Status |\n|---|---|---|\n| S1 | The first | done |\n")
        config["lanes"].append({"name": "steps", "dir": str(lane), "list": "STEPS.md", "cards": {"S1": "WEB-90"}})
        self.box.write("config.json", config)
        self.closed()
        self.assertEqual(self.one()["stands"], "partly")

    def test_the_last_estimate_before_the_work_counts_and_the_others_are_kept_beside_it(self):
        keep(self.box, "2027-02-27T04:00:00Z")
        self.box.state([{**WAITING[0], "points": 8}, *WAITING[1:]])
        self.closed()
        one = self.one()
        self.assertEqual((one["size"], one["estimate"]["made_at"], [(a["size"], a["made_at"]) for a in one["again"]]), (8, KEPT, [(3, "2027-02-27T04:00:00Z")]))
        self.assertEqual(self.data()["kept"], 5)

    def test_what_became_of_one_that_is_not_closed(self):
        keep(self.box)
        status(self.box, WEB_90="in_progress", WEB_91="accepted")
        stands = lambda: {s["id"]: s["stands"] for s in self.data()["stories"]}  # noqa: E731
        self.assertEqual(stands(), {"WEB-90": "begun", "WEB-91": "gone", "SCR-90": "waits", "SCR-92": "waits"})
        # its work is in the log: under way, and once finished it only waits to be closed
        finish(self.box, "SCR-90", 20, 1, finished=0)
        self.assertEqual(stands()["SCR-90"], "begun")
        with self.box.est.db() as db:
            db.execute("UPDATE est_stories SET finished = 1 WHERE task = 'SCR-90'")
        self.assertEqual(stands()["SCR-90"], "gone")

    def test_one_done_in_a_list_is_no_longer_waiting(self):
        keep(self.box)
        listed = self.box.folder / "screens" / "TASKS.md"
        listed.write_text(listed.read_text().replace("| todo |", "| done |"))
        self.assertEqual(self.one("SCR-90")["stands"], "gone")

    def test_lists_that_cannot_be_read_leave_it_unsaid(self):
        self.closed()
        (self.box.folder / "config.json").unlink()
        got = {s["id"]: (s["stands"], s["title"]) for s in self.data()["stories"]}
        self.assertEqual(got, {"WEB-90": ("judged", None), "WEB-91": ("unknown", None), "SCR-90": ("unknown", None), "SCR-92": ("unknown", None)})

    def test_an_estimate_with_no_range(self):
        keep(self.box)
        with self.box.est.db() as db:
            db.execute("DROP TRIGGER est8_record_no_change")
            db.execute("UPDATE est8_record SET units_low = NULL, units_up = NULL WHERE task != 'x'")
        got = self.data()
        self.assertEqual({k: got["stories"][0]["estimate"]["units"][k] for k in ("low", "up")}, {"low": None, "up": None})


class Past(Data):
    def runs(self, rows, plain=0):
        with self.box.est.db() as db:
            db.execute("CREATE TABLE IF NOT EXISTS est6_runs(plain, size, measure, start, task, newest_known_end, use, real, base, low, mid, up)")
            db.executemany("INSERT INTO est6_runs VALUES(?, ?, ?, 'x', 'y', 'z', NULL, ?, 1, ?, ?, ?)", [(plain, *r) for r in rows])

    def test_how_it_did_on_past_runs_each_against_its_own_middle(self):
        keep(self.box)
        self.runs([(10, "units", 8, 6, 10, 15), (10, "units", 30, 10, 20, 34), (20, "units", 5, 6, 10, 15)], plain=1)
        self.runs([(10, "units", 99, 6, 10, 15)])
        self.box.tested("10 units, plain count")
        self.box.tested("20 units, plain count", method="older")
        got = self.data()["past"]
        self.assertEqual([(p["of"], p["measure"], p["runs"], p["separate"], p["under"], p["widest"], p["verdict"]) for p in got], [(10, "units", 135, 14, 1, 1.66, "failed")])
        self.assertEqual((got[0]["at"], got[0]["stories"]), ("2027-03-09T20:00:00Z", 38))
        self.assertEqual(got[0]["used"], [.8, 1.5])                       # sorted, and those of the same way of estimating only
        self.assertEqual(got[0]["places"], [.5, round(1 + .5 / .7, 3)])     # each in its own range: halfway down to its lower end, most of the way up to its upper one

    def test_a_run_at_an_end_of_its_range_or_past_it(self):
        self.assertEqual([round(track.within(*r), 6) for r in ((.5, .5, 1.5), (1, .5, 1.5), (1.5, .5, 1.5), (3, .5, 1.5), (.25, .5, 1.5), (2, 1, 1))], [0, 1, 2, 5, -.5, 1])

    def test_never_tried_is_an_empty_list(self):
        keep(self.box)
        self.assertEqual(self.data()["past"], [])


class Reading(Data):
    def test_the_same_reading_is_only_said(self):
        keep(self.box)
        first = self.data()
        self.assertEqual({k: v for k, v in self.data(seen=first["seen"]).items() if k != "now"}, {"seen": first["seen"], "same": True})
        status(self.box, WEB_90="in_progress")
        self.assertNotIn("same", self.data(seen=first["seen"]))

    def test_nothing_is_written(self):
        self.closed()
        files = lambda: {p: p.read_bytes() for p in self.box.folder.rglob("*") if p.is_file() and ".git" not in p.parts}  # noqa: E731
        before = files()
        self.data()
        self.assertEqual(files(), before)

    def test_a_database_that_is_not_there(self):
        with self.assertRaises(track.Unread):
            track.record_data(self.box.folder / "none.db")

    def test_the_server_answers_and_says_when_it_cannot(self):
        self.closed()
        for path, wanted in ((self.box.path, 200), (self.box.folder / "none.db", 503)):
            httpd = server.make_server(0, db=self.box.folder / "none.db", font=self.box.folder / "none", estimator=path)
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            try:
                with closing(HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=10)) as conn:
                    conn.request("GET", "/record.json", headers={"Accept-Encoding": "gzip"})
                    reply = conn.getresponse()
                    got = json.loads(gzip.decompress(reply.read()))
                    self.assertEqual(reply.status, wanted)
                    self.assertEqual(got.get("kept"), 4) if wanted == 200 else self.assertEqual(got, {"error": "The estimator’s data cannot be read."})
                    conn.request("GET", "/record")
                    self.assertEqual(conn.getresponse().status, 200)
            finally:
                httpd.shutdown()
                httpd.server_close()

    def test_without_the_estimators_programs_only_this_page_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copytree(ROOT / "ui", Path(tmp) / "ui", ignore=shutil.ignore_patterns("__pycache__"))
            run = subprocess.run([sys.executable, "-c", f"import server, track, pathlib\nserver.make_server(0).server_close()\ntry: track.record_data(pathlib.Path({str(self.box.path)!r}))\nexcept track.Unread: print('unread')"],
                                 cwd=Path(tmp) / "ui", capture_output=True, text=True, timeout=30)
        self.assertEqual((run.returncode, run.stdout.strip()), (0, "unread"), run.stderr)


if __name__ == "__main__":
    unittest.main()
