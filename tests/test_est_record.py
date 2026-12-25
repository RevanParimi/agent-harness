"""The record of estimates (HARNESS-8, EST8): invented queues, stories and figures, no real data."""
import contextlib
import io
import json
import random
import sqlite3
import sys
import tempfile
import unittest
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import est_backtest as B  # noqa: E402
import est_record as R  # noqa: E402
import estimate as M  # noqa: E402
import test_est_data as D  # noqa: E402
from test_est_estimate import Db, day  # noqa: E402

warnings.simplefilter("ignore", ResourceWarning)

NOW = day(100)


def past(count=20, **kw):
    """An estimator.db with finished stories of 4 units and 1 hour."""
    db = Db()
    for _ in range(count):
        db.story(**kw)
    return db


class Queue(unittest.TestCase):
    """An invented box: a state file, two lanes' lists and a sizes file."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        r = self.root = Path(self.tmp.name)
        for sub in ("repo", "lane", "screens", "whole"):
            (r / sub).mkdir()
        self.tasks([{"id": "AB-1", "status": "todo", "points": 3, "lane": "decision path: review", "scope": "planned"}])
        self.lane("lane", [])
        self.lane("screens", [])
        self.lane("whole", [("W1", "todo")])
        (r / "sizes.tsv").write_text("task\tsize\twritten_at\n")
        self.config = {"state_repo": str(r / "repo"), "state_file": "STATE.json", "sizes": str(r / "sizes.tsv"),
                       "lanes": [{"name": "lane", "dir": str(r / "lane"), "list": "STEPS.md",
                                  "cards": {"S1": "AB-9", "S2": "AB-9"}},
                                 {"name": "screens", "dir": str(r / "screens"), "list": "TASKS.md"},
                                 {"name": "whole", "dir": str(r / "whole"), "list": "STEPS.md", "task": "AB-7"}]}
        self.db = past()
        self.addCleanup(lambda: self.db.db.close())
        self.lane("lane", [("S9", "done")])             # a list with no task in it is reported as missing
        self.lane("screens", [("SCR-9", "done")])

    def tasks(self, tasks):
        (self.root / "repo" / "STATE.json").write_text(json.dumps({"tasks": tasks}))

    def lane(self, name, rows):
        listed = "".join(f"| {task} | do it | {status} |\n" for task, status in rows)
        file = "TASKS.md" if name == "screens" else "STEPS.md"
        (self.root / name / file).write_text("| ID | Task | Status |\n|---|---|---|\n" + listed)

    def run_record(self, now=NOW):
        return R.record(self.db.db, self.config, now)

    def rows(self, task=None):
        cursor = self.db.db.execute("SELECT * FROM est8_record ORDER BY task, n")
        names = [c[0] for c in cursor.description]
        found = [dict(zip(names, row)) for row in cursor]
        return [r for r in found if task in (None, r["task"])]

    def used(self):
        cursor = self.db.db.execute("SELECT * FROM est8_used ORDER BY task")
        names = [c[0] for c in cursor.description]
        return {row[0]: dict(zip(names, row)) for row in cursor}


class Keep(Queue):
    def test_every_queued_story_gets_one_estimate(self):
        self.lane("lane", [("S1", "todo"), ("S2", "waits: the owner")])
        self.lane("screens", [("SCR-1", "todo")])
        got = self.run_record()
        self.assertEqual([r["task"] for r in self.rows()], ["AB-1", "S1", "S2", "SCR-1"])
        self.assertEqual(sorted(got["kept"]), ["AB-1", "S1", "S2", "SCR-1"])
        row = self.rows("AB-1")[0]
        self.assertEqual((row["queue"], row["lane"], row["size"], row["method"], row["made_at"], row["known"]),
                         ("state", "decision", 3, M.METHOD, NOW, 20))
        self.assertEqual(self.rows("S1")[0]["queue"], "lane")

    def test_the_figures_are_the_estimate_of_that_story_alone_without_shared_work(self):
        self.db = Db()
        for i in range(30):                             # figures that differ, so that low, middle and upper do
            self.db.story(units=1.0 + i % 7, hours=0.5 + i % 3)
        self.db.session("shared:triage", 8, 2, day(1))
        self.run_record()
        row = self.rows("AB-1")[0]
        want = M.estimate(self.db.db, [{"lane": "decision", "size": 3}])["stories"]
        for measure in ("units", "hours"):
            for bound in ("low", "mid", "up"):
                self.assertEqual(row[f"{measure}_{bound}"], want[measure][bound])
            self.assertLess(row[f"{measure}_low"], row[f"{measure}_mid"])
            self.assertLess(row[f"{measure}_mid"], row[f"{measure}_up"])

    def test_a_size_given_before_in_the_sizes_file_wins(self):
        (self.root / "sizes.tsv").write_text("task\tsize\twritten_at\nS1\t5\t2029-12-30T00:00Z\nAB-1\t8\t2029-12-30T00:00Z\n")
        self.lane("lane", [("S1", "todo")])
        self.run_record()
        self.assertEqual((self.rows("S1")[0]["size"], self.rows("AB-1")[0]["size"]), (5, 8))

    def test_what_is_not_in_the_queue_or_has_started_is_left_out_and_said(self):
        self.tasks([{"id": "AB-1", "status": "done", "scope": "planned"},
                    {"id": "AB-2", "status": "in_progress", "scope": "planned"},
                    {"id": "AB-3", "status": "todo", "scope": "removed"},
                    {"id": "AB-4", "status": "todo", "scope": "planned"},
                    {"id": "AB-7", "status": "todo", "scope": "planned"},
                    {"id": "AB-9", "status": "blocked", "scope": "planned"},
                    {"id": "AB-8", "status": "done", "scope": "planned"},
                    {"id": "AB-5", "status": "blocked", "scope": "planned"}])
        self.lane("lane", [("S1", "doing"), ("S2", "done")])
        self.lane("screens", [("SCR-1", "todo")])
        self.db.session("AB-4", 0.5, 0.1, day(1)).session("SCR-1", 1, 0.1, day(1))
        got = self.run_record()
        self.assertEqual([r["task"] for r in self.rows()], ["AB-5", "AB-7"])     # not W1: a step of AB-7's lane
        left = got["left_out"]
        self.assertEqual(left["AB-4"], "work already in the log")
        self.assertEqual(left["SCR-1"], "work already in the log")
        self.assertEqual(left["AB-2"], "started")
        self.assertEqual(left["S1"], "started")
        self.assertEqual(left["AB-9"], "estimated as the steps of its lane")
        self.assertNotIn("AB-1", left)          # done and not of the queue: not listed
        self.assertNotIn("AB-3", left)

    def test_an_estimate_is_never_changed(self):
        self.run_record()
        before = self.rows()
        for _ in range(10):
            self.db.story(units=40.0, hours=9.0)
        got = self.run_record(day(101))
        self.assertEqual(self.rows(), before)
        self.assertEqual((got["kept"], got["held"]), ([], 1))
        for sql in ("UPDATE est8_record SET units_mid = 1", "DELETE FROM est8_record",
                    "UPDATE est8_record SET made_at = '2000'"):
            with self.assertRaises(sqlite3.DatabaseError):
                self.db.db.execute(sql)
        self.assertEqual(self.rows(), before)

    def test_a_story_sized_again_before_it_starts_gets_a_second_estimate_beside_the_first(self):
        self.run_record()
        self.tasks([{"id": "AB-1", "status": "todo", "points": 8, "lane": "decision", "scope": "planned"}])
        self.run_record(day(101))
        self.assertEqual([(r["n"], r["size"], r["made_at"]) for r in self.rows()], [(1, 3, NOW), (2, 8, day(101))])

    def test_a_new_version_of_the_method_estimates_again(self):
        self.run_record()
        held, M.METHOD = M.METHOD, "est6-9"
        self.addCleanup(setattr, M, "METHOD", held)
        self.run_record(day(101))
        self.assertEqual([r["method"] for r in self.rows()], [held, "est6-9"])

    def test_a_card_is_estimated_once_no_step_of_it_is_open(self):
        self.tasks([{"id": "AB-9", "status": "todo", "points": 5, "scope": "planned"}])
        self.lane("lane", [("S1", "done"), ("S2", "todo")])
        self.run_record()
        self.assertEqual([r["task"] for r in self.rows()], ["S2"])
        self.lane("lane", [("S1", "done"), ("S2", "done")])
        self.run_record(day(101))
        self.assertEqual([r["task"] for r in self.rows()], ["AB-9", "S2"])

    def test_a_card_still_blocked_after_its_steps_are_done_is_not_back_in_the_queue(self):
        self.tasks([{"id": "AB-9", "status": "blocked", "points": 5, "scope": "planned"}])
        self.lane("lane", [("S1", "done"), ("S2", "done")])
        got = self.run_record()
        self.assertEqual(self.rows(), [])
        self.assertEqual(got["left_out"]["AB-9"], "its lane's steps are done, not back in the queue")

    def test_a_card_done_in_part_is_marked_and_never_judged(self):
        self.tasks([{"id": "AB-9", "status": "todo", "points": 5}])
        cards = self.config["lanes"][0].pop("cards")
        self.run_record(day(90))                                    # the whole card, before a lane took it
        self.config["lanes"][0]["cards"] = cards
        self.lane("lane", [("S1", "done"), ("S2", "done")])
        self.run_record(day(100))
        self.assertEqual([(r["n"], json.loads(r["detail"]).get("part_done")) for r in self.rows("AB-9")],
                         [(1, None), (2, True)])
        self.db.story(task="AB-9", units=0.3, hours=0.1, at=day(102), ended=day(102))
        text = R.say(self.db.db, self.run_record(day(104)))
        self.assertEqual((R.judged(self.db.db), R.partly(self.db.db)), ([], ["AB-9"]))
        self.assertIn("part of the card was done before the estimate: AB-9", text)

    def test_a_list_that_is_empty_or_cut_off_keeps_nothing_of_a_card_under_way(self):
        self.tasks([{"id": "AB-9", "status": "todo", "points": 5}, {"id": "AB-1", "status": "todo", "points": 3}])
        self.lane("lane", [("S1", "done")])                         # cut off: S2 is not there
        got = self.run_record()
        self.assertEqual([r["task"] for r in self.rows()], ["AB-1"])
        self.assertEqual(got["left_out"]["AB-9"], "estimated as the steps of its lane")
        self.db.db.execute("DROP TABLE est8_record")
        self.lane("lane", [])                                       # empty
        got = self.run_record()
        self.assertEqual(self.rows(), [])
        self.assertEqual(got["left_out"]["AB-1"], "a lane's list cannot be read")

    def test_a_story_that_a_whole_lane_works_has_begun_by_its_list_too(self):
        self.tasks([{"id": "AB-7", "status": "todo", "points": 3}])
        for status, why in (("doing", "started"), ("done", "done in a lane's list")):
            self.lane("whole", [("W1", status), ("W2", "todo")])
            self.assertEqual(self.run_record()["left_out"]["AB-7"], why)
        self.assertEqual(self.rows(), [])

    def test_a_task_in_both_lists_has_one_answer(self):
        self.tasks([{"id": "BO-1", "status": "todo", "points": 3, "lane": "decision"},
                    {"id": "BO-2", "status": "todo", "points": 3},
                    {"id": "BO-3", "status": "in_progress", "points": 3},
                    {"id": "BO-4", "status": "done", "points": 3},
                    {"id": "BO-5", "status": "todo", "points": 3}])
        self.lane("lane", [("BO-1", "todo"), ("BO-2", "doing"), ("BO-3", "todo"), ("BO-4", "todo"), ("BO-5", "done")])
        got = self.run_record()
        self.assertEqual([(r["task"], r["queue"], r["lane"], r["size"]) for r in self.rows()],
                         [("BO-1", "state", "decision", 3)])
        self.assertEqual({t: got["left_out"].get(t) for t in ("BO-2", "BO-3", "BO-4", "BO-5")},
                         {"BO-2": "started", "BO-3": "started", "BO-4": None, "BO-5": "done in a lane's list"})

    def test_a_size_that_is_not_a_number_stops_only_its_own_story(self):
        odd = ["3", "?", True, [3], {"a": 1}, float("nan")]
        self.tasks([{"id": f"OD-{i}", "status": "todo", "points": p} for i, p in enumerate(odd)]
                   + [{"id": "OK-1", "status": "todo", "points": 2}])
        got = self.run_record()
        self.assertEqual([r["task"] for r in self.rows()], ["OK-1"])
        self.assertEqual({got["left_out"][f"OD-{i}"] for i in range(len(odd))}, {"its size is not a number"})

    def test_only_what_the_owner_set_aside_is_out_of_the_queue(self):
        self.tasks([{"id": f"SC-{i}", "status": "todo", "scope": scope}
                    for i, scope in enumerate(["planned", "user_requested", "paused", "removed", "stretch"])])
        self.run_record()
        self.assertEqual([r["task"] for r in self.rows()], ["SC-0", "SC-1"])

    def test_a_lane_whose_list_is_gone_is_said(self):
        (self.root / "screens" / "TASKS.md").unlink()
        self.assertIn("lane screens", self.run_record()["left_out"])

    def test_what_is_kept_is_on_disk_with_its_log_time_and_detail(self):
        path = self.root / "kept.db"
        self.db = Db(str(path))
        for _ in range(20):
            self.db.story()
        self.db.db.execute("CREATE TABLE est_meta(key, value)")
        self.db.db.executemany("INSERT INTO est_meta VALUES (?,?)",
                               [("filled_at", day(98)), ("log_collected", day(99))])
        self.db.db.commit()
        self.run_record()
        other = sqlite3.connect(path)
        self.addCleanup(other.close)
        [(task, log, detail)] = other.execute("SELECT task, log_collected, detail FROM est8_record").fetchall()
        self.assertEqual((task, log), ("AB-1", day(99)))
        self.assertAlmostEqual(json.loads(detail)["jobs"]["build"]["units"], 3.0)

    def test_a_row_cannot_be_replaced(self):
        self.run_record()
        before = self.rows()
        with self.assertRaises(sqlite3.DatabaseError):
            self.db.db.execute("INSERT OR REPLACE INTO est8_record(task, n, units_mid) VALUES ('AB-1', 1, 999)")
        self.assertEqual(self.rows(), before)

    def test_too_few_finished_stories_keeps_nothing_and_says_so(self):
        self.db = past(3)
        got = self.run_record()
        self.assertEqual(self.rows(), [])
        self.assertIn("too few", got["not_estimated"])


class Close(Queue):
    def finish(self, task, units, hours, first, last=None, finished=1):
        self.db.db.execute("DELETE FROM est_stories WHERE task = ?", (task,))
        self.db.story(task=task, units=units, hours=hours, at=first, ended=last or first, finished=finished)

    def test_a_finished_story_is_closed_with_what_it_used(self):
        self.run_record()
        self.finish("AB-1", 6.0, 1.5, day(102), day(103))
        got = self.run_record(day(104))
        used = self.used()["AB-1"]
        self.assertEqual((used["units"], used["hours"], used["first_at"], used["last_at"], used["closed_at"]),
                         (6.0, 1.5, day(102), day(103), day(104)))
        self.assertEqual(got["closed"], ["AB-1"])
        [row] = R.judged(self.db.db)
        self.assertEqual((row["task"], row["n"], row["used_units"], row["used_hours"], row["units_mid"]),
                         ("AB-1", 1, 6.0, 1.5, 4.0))

    def test_an_unfinished_story_stays_open(self):
        self.run_record()
        self.finish("AB-1", 6.0, 1.5, day(102), finished=0)
        self.run_record(day(104))
        self.assertEqual(self.used(), {})

    def test_the_log_catching_up_moves_what_was_used_but_not_when_it_closed(self):
        self.run_record()
        self.finish("AB-1", 6.0, 1.5, day(102))
        self.run_record(day(104))
        self.finish("AB-1", 7.0, 1.75, day(102), day(105))
        got = self.run_record(day(106))
        used = self.used()["AB-1"]
        self.assertEqual((used["units"], used["closed_at"], used["changed_at"]), (7.0, day(104), day(106)))
        self.assertEqual(got["closed"], [])

    def test_an_estimate_kept_after_the_work_began_is_not_judged(self):
        self.run_record()                               # kept on day 100
        self.finish("AB-1", 6.0, 1.5, day(99), day(103))       # the log shows work from day 99
        self.run_record(day(104))
        self.assertIn("AB-1", self.used())
        self.assertEqual(R.judged(self.db.db), [])
        self.assertEqual(R.late(self.db.db), ["AB-1"])

    def test_the_estimate_judged_is_the_last_one_made_before_the_first_work(self):
        self.run_record()
        self.tasks([{"id": "AB-1", "status": "todo", "points": 8, "scope": "planned"}])
        self.run_record(day(101))
        self.tasks([{"id": "AB-1", "status": "todo", "points": 5, "scope": "planned"}])
        self.run_record(day(103))
        self.finish("AB-1", 6.0, 1.5, day(102))
        self.run_record(day(104))
        [row] = R.judged(self.db.db)
        self.assertEqual((row["n"], row["size"]), (2, 8))

    def test_a_start_the_log_shows_later_takes_the_story_out_of_the_judged(self):
        self.run_record()
        self.finish("AB-1", 6.0, 1.5, day(102))
        self.run_record(day(104))
        self.assertEqual(len(R.judged(self.db.db)), 1)
        self.finish("AB-1", 6.0, 1.5, day(99), day(102))
        self.run_record(day(106))
        self.assertEqual((R.judged(self.db.db), R.late(self.db.db)), ([], ["AB-1"]))

    def test_a_story_opened_again_is_not_judged_until_finished_again(self):
        self.run_record()
        self.finish("AB-1", 4.0, 1.0, day(102))
        self.run_record(day(104))
        self.finish("AB-1", 40.0, 9.0, day(102), day(105), finished=0)
        self.run_record(day(106))
        self.assertEqual(R.judged(self.db.db), [])
        self.finish("AB-1", 41.0, 9.0, day(102), day(107))
        self.run_record(day(108))
        self.assertEqual([r["used_units"] for r in R.judged(self.db.db)], [41.0])

    def test_closing_works_when_nothing_can_be_estimated(self):
        self.run_record()
        self.db.db.execute("DELETE FROM est_stories")
        self.finish("AB-1", 6.0, 1.5, day(102))
        self.run_record(day(104))
        self.assertIn("AB-1", self.used())


class Ten(Queue):
    def test_a_new_estimate_keeps_its_part_of_a_run_of_ten(self):
        self.db = past(60)
        self.run_record()
        ten = json.loads(self.rows("AB-1")[0]["detail"])["ten"]
        self.assertEqual({m: [round(v, 6) for v in part] for m, part in ten.items()}, {"units": [4, 4], "hours": [1, 1]})

    def test_the_part_is_moved_by_the_middle_error_of_past_runs_of_ten(self):
        self.db = Db()
        for i in range(80):
            self.db.story(units=10 + i)
        self.run_record()
        row = self.rows("AB-1")[0]
        stories = M.load(self.db.db)
        ten = M.spread(stories, 10, "units", None)
        alone = M.base(stories, [{}], None)
        self.assertGreater(ten["mid"], 1.05)
        got = json.loads(row["detail"])["ten"]["units"]
        self.assertAlmostEqual(got[0], alone * ten["mid"])
        self.assertAlmostEqual(got[1], alone * ten["up"])

    def test_no_past_run_of_ten_keeps_no_part(self):
        self.run_record()                                       # 20 stories: too few past runs of ten
        self.assertEqual(json.loads(self.rows("AB-1")[0]["detail"])["ten"], {})


class Words(Queue):
    def test_under_ten_closed_estimates_is_too_few_to_say(self):
        self.run_record()
        text = R.say(self.db.db, self.run_record(day(101)))
        self.assertIn("0 judged: too few to say", text)

    def test_ten_closed_are_set_against_the_pass_line_worst_first(self):
        self.tasks([{"id": f"AB-{i}", "status": "todo", "scope": "planned"} for i in range(10, 20)])
        self.run_record()
        for i in range(10, 20):
            self.db.story(task=f"AB-{i}", units=i - 6.0, hours=1.0, at=day(92 + i), ended=day(92 + i))
        text = R.say(self.db.db, self.run_record(day(120)))
        table = text.split("Record:")[1]
        self.assertLess(table.index("AB-19"), table.index("AB-10"))          # used 13 units against used 4
        self.assertIn("units: 1 of 10 stories under their own upper end.", table)
        self.assertIn("hours: 10 of 10 stories under their own upper end.", table)
        self.assertIn("Stories in tens, in the order they began: 0 with a range, too few to say.", table)

    def test_ten_closed_without_a_range_are_too_few_to_say(self):
        self.db = past(12)
        self.tasks([{"id": f"AB-{i}", "status": "todo"} for i in range(10, 20)])
        self.run_record()
        for i in range(10, 20):
            self.db.story(task=f"AB-{i}", at=day(92 + i), ended=day(92 + i))
        text = R.say(self.db.db, self.run_record(day(120)))
        self.assertIn("units: 0 of 0 stories under their own upper end.", text)
        self.assertIn("0 with a range, too few to say.", text)


class PassLine(unittest.TestCase):
    """Closed stories are judged in tens, in the order they began: one story's range is far too wide for the line."""

    @staticmethod
    def rows(under, up=1.5, tens=10, ten=True):
        out = []
        for i in range(tens * 10):
            used = 0.5 if i // 10 < under else 9
            detail = {"ten": {"units": [1.0, up]}} if ten else {}
            out.append({"task": f"Z-{999 - i}", "first_at": day(i), "units_mid": 1.0, "units_up": 2.4, "used_units": used,
                        "detail": json.dumps(detail)})
        random.Random(1).shuffle(out)                           # whatever order they come in
        return out

    def test_nine_tens_of_ten_under_an_upper_end_one_and_a_half_times_the_middle_pass(self):
        got = R.summary(self.rows(9), "units")
        self.assertEqual((got["tens"], got["tens_under"], got["holds"], got["narrow"], got["passed"]), (10, 9, True, True, True))
        self.assertAlmostEqual(got["real_over_middle"], 0.5)
        self.assertEqual(got["cases"], 100)                     # each story's own range is counted, not judged

    def test_either_half_alone_fails_it(self):
        low = R.summary(self.rows(8), "units")
        self.assertEqual((low["holds"], low["narrow"], low["passed"]), (False, True, False))
        wide = R.summary(self.rows(10, up=1.51), "units")
        self.assertEqual((wide["holds"], wide["narrow"], wide["passed"]), (True, False, False))

    def test_nine_tens_have_no_verdict(self):
        got = R.summary(self.rows(9, tens=9), "units")
        self.assertEqual(got["tens"], 9)
        self.assertNotIn("passed", got)

    def test_a_ten_with_an_estimate_that_kept_no_part_has_no_range(self):
        self.assertEqual(R.summary(self.rows(10, ten=False), "units")["tens"], 0)
        rows = self.rows(10)
        next(r for r in rows if r["first_at"] == day(0))["detail"] = "{}"
        self.assertEqual(R.summary(rows, "units")["tens"], 9)


class Command(D.Box):
    """The whole command: the tables are filled again from the log first, which is only read."""

    def test_one_command_fills_closes_and_keeps(self):
        self.story_phase()
        self.log.done()
        out = self.root / "estimator.db"
        config = self.root / "config.json"
        config.write_text(json.dumps({**self.config, "log": str(self.root / "harness.db"), "out": str(out)}))
        before = (self.root / "harness.db").read_bytes()
        with contextlib.redirect_stdout(io.StringIO()) as said:
            R.main(["--config", str(config)])
        self.assertEqual((self.root / "harness.db").read_bytes(), before)
        db = sqlite3.connect(out)
        self.addCleanup(db.close)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM est_stories WHERE task = 'AB-1'").fetchone()[0], 1)
        self.assertEqual(db.execute("SELECT COUNT(*) FROM est8_record").fetchone()[0], 0)
        self.assertIn("too few", said.getvalue())

    def run_command(self, *more):
        with contextlib.redirect_stdout(io.StringIO()) as said:
            R.main(["--config", str(self.root / "config.json"), *more])
        return said.getvalue()

    def rows(self):
        db = sqlite3.connect(self.root / "estimator.db")
        try:
            return db.execute("SELECT * FROM est8_record ORDER BY task, n").fetchall()
        finally:
            db.close()

    def test_what_is_kept_outlives_the_next_fill_and_the_backtest(self):
        tasks = [{"id": f"OL-{i}", "status": "done", "points": 2} for i in range(12)]
        self.commit_state(tasks + [{"id": "NW-1", "status": "todo", "points": 2}], "2030-01-03T00:00:00Z")
        for i in range(12):
            self.log.session(f"o{i}", started=D.at(i))
            self.log.phase(f"r{i}", f"o{i}", started=D.at(i))
            self.log.ask(f"o{i}", 1, D.at(i), answered_at=D.at(i, 30), answer=D.header(f"OL-{i}"))
            self.log.call(f"o{i}", 1, D.at(i, 30))
        self.log.done()
        (self.root / "config.json").write_text(json.dumps(
            {**self.config, "log": str(self.root / "harness.db"), "out": str(self.root / "estimator.db")}))
        for flag, words in (("--report", "nothing is kept here yet"), ("--no-fill", "not filled here")):
            with self.assertRaises(SystemExit) as stop:
                self.run_command(flag)
            self.assertIn(words, str(stop.exception))
        self.run_command()
        kept = self.rows()
        self.assertEqual([row[0] for row in kept], ["NW-1", "S1V"])
        with contextlib.redirect_stdout(io.StringIO()):
            B.main(["--config", str(self.root / "config.json")])
        self.assertIn("2 already held", self.run_command())
        self.assertIn("2 already held", self.run_command("--no-fill"))
        self.assertEqual(self.rows(), kept)
        self.assertIn("Record: 2 estimates of 2 stories", self.run_command("--report"))
        with self.assertRaises(SystemExit) as stop:
            sqlite3.connect(self.root / "bare.db").close()
            (self.root / "config.json").write_text(json.dumps({**self.config, "out": str(self.root / "bare.db")}))
            self.run_command("--report")
        self.assertIn("nothing is kept", str(stop.exception))

    def test_a_state_file_half_written_is_read_from_its_branch(self):
        self.state.write_text("{")
        self.assertEqual([t["id"] for t in R.state_queue(self.config)], ["AB-1", "AB-2"])


if __name__ == "__main__":
    unittest.main()
