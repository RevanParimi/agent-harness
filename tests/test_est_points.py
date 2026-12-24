"""Sizes from a card (HARNESS-8, EST2): an invented repository, invented cards, no model called."""
import json
import math
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import est_points as P  # noqa: E402

GRADES = {"places": 2, "unknowns": 1, "risk": 2, "tests": 2, "screens": 0, "services": 0}


def answer(grades=GRADES, **more):
    text = "Here it is:\n```json\n" + json.dumps({**grades, "why": "two parts"}) + "\n```"
    return json.dumps({"result": text, "is_error": False, "total_cost_usd": 0.01, "duration_ms": 2000,
                       "usage": {"input_tokens": 100, "cache_read_input_tokens": 20, "output_tokens": 50,
                                 "cache_creation": {"ephemeral_5m_input_tokens": 10, "ephemeral_1h_input_tokens": 5}},
                       **more})


class Repo:
    def __init__(self, path):
        self.path = path
        self.git("init", "-q", "-b", "main")

    def git(self, *args, when=None):
        env = {**os.environ, "GIT_AUTHOR_NAME": "a", "GIT_AUTHOR_EMAIL": "a@example.invalid", "GIT_COMMITTER_NAME": "a",
               "GIT_COMMITTER_EMAIL": "a@example.invalid"}
        if when:
            env.update(GIT_AUTHOR_DATE=when, GIT_COMMITTER_DATE=when)
        subprocess.run(["git", "-C", self.path, *args], check=True, capture_output=True, env=env)

    def commit(self, when, **files):
        for name, text in files.items():
            Path(self.path, name + (".json" if name == "state" else ".md")).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-qm", "x", when=when)


def state(status, points=3):
    return json.dumps({"tasks": [{"id": "T-1", "title": "A thing", "lane": "light", "status": status, "points": points}]})


class Cards(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.repo = Repo(self.dir.name)
        self.repo.commit("2030-01-01T10:00:00Z", **{"T-1": "# first\nEstimate: **3 points**", "state": state("todo")})
        self.repo.commit("2030-01-02T10:00:00Z", **{"T-1": "# second\nEstimate: **5 points**"})
        self.repo.commit("2030-01-03T10:00:00Z", **{"T-1": "# with its result", "state": state("done")})

    def test_the_card_is_the_last_one_before_the_work_began(self):
        for when, text in (("2030-01-02T09:00:00Z", "# first\nEstimate: **3 points**"), ("2030-01-02T12:00:00Z", "# second\nEstimate: **5 points**")):
            self.assertEqual(P.before(self.dir.name, "main", "T-1.md", when)[2], text)

    def test_a_card_written_after_the_start_is_not_used(self):
        self.assertIsNone(P.before(self.dir.name, "main", "T-1.md", "2030-01-01T09:59:59Z"))
        self.assertIsNone(P.before(self.dir.name, "main", "no-such.md", "2030-02-01T00:00:00Z"))

    def test_a_deleted_card_is_not_used(self):
        self.repo.git("rm", "-q", "T-1.md")
        self.repo.git("commit", "-qm", "gone", when="2030-01-04T10:00:00Z")
        self.assertIsNone(P.before(self.dir.name, "main", "T-1.md", "2030-01-05T00:00:00Z"))

    def test_fill_takes_only_tasks_not_yet_begun_and_says_why_others_are_left_out(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE est_stories(task, card, track, finished, first_at)")
        db.executemany("INSERT INTO est_stories VALUES (?,?,?,?,?)", [
            ("T-1", "T-1", "runner", 1, "2030-01-02T12:00:00Z"), ("T-2", "T-2", "runner", 1, "2030-01-02T12:00:00Z"),
            ("T-3", "T-3", "runner", 0, "2030-01-02T12:00:00Z"), ("S-1", "T-1", "lane", 1, "2030-01-02T12:00:00Z"), ("shared:x", None, "shared", 0, "2030-01-02T12:00:00Z")])
        config = {"state_repo": self.dir.name, "state_ref": "main", "state_file": "state.json", "cards": "{card}.md"}
        P.fill_cards(db, config)
        rows = {t: (text, why) for t, text, why in db.execute("SELECT task, text, left_out FROM est2_cards")}
        self.assertEqual(rows, {"T-1": ("# second\n", None), "T-2": (None, "no card before the work began"),
                                "S-1": (None, "a step of a card, not a card of its own")})
        self.assertEqual(db.execute("SELECT points, lane FROM est2_cards WHERE task = 'T-1'").fetchone(), (3, "light"))
        db.execute("UPDATE est_stories SET first_at = '2030-01-03T12:00:00Z' WHERE task = 'T-1'")
        P.fill_cards(db, config)
        self.assertEqual(db.execute("SELECT text, left_out FROM est2_cards WHERE task = 'T-1'").fetchone(),
                         (None, "the state said 'done' before the first session in the log"))


class Clean(unittest.TestCase):
    def test_sizes_are_taken_out(self):
        for text in ("Provisional estimate: **3 points**", "(5 points)", "Points: 8", "a 2-point story", "**5** points", "| points | 3 |",
                     "Estimate: 3", "story points = 5", "Size: 5", "**Estimate**: 5", "Size (points): 5", "5 pts", "8 points ago"):
            self.assertNotRegex(P.clean(text), r"\d", text)

    def test_other_numbers_stay(self):
        for text in ("25 basis points", "3 percentage points", "at 5 places", "2 tests", "Priority: P1", "points to 3 files", "# T\n## Why\nahead by 2 points"):
            self.assertEqual(P.clean(text), text)


    def test_the_lane_comes_from_the_state_then_from_the_card(self):
        self.assertEqual(P.lane_of({"lane": "decision_path"}, "Lane: **light**"), "decision path")
        self.assertEqual(P.lane_of({}, "Estimate · Lane: **decision path** (x)"), "decision path")
        self.assertEqual(P.lane_of({"lane": None}, "Lane:\n**light** for one part"), "light")
        self.assertEqual(P.lane_of({"review_lane": "decision path: fresh review"}, "none named"), "decision path")
        self.assertEqual(P.lane_of({}, "no word of it"), "unknown")


class Rule(unittest.TestCase):
    def test_the_size_follows_from_the_grades(self):
        self.assertEqual([P.size_of({"places": n // 6 + (n % 6 > 0), "unknowns": n // 6 + (n % 6 > 1), "risk": n // 6 + (n % 6 > 2),
                                     "tests": n // 6 + (n % 6 > 3), "screens": n // 6 + (n % 6 > 4), "services": n // 6})
                          for n in range(19)], [1] * 4 + [2] * 3 + [3] * 3 + [5] * 3 + [8] * 6)

    def test_an_answer_is_read_and_a_bad_one_refused(self):
        self.assertEqual(P.grades_of('x {"a": 1} y ' + json.dumps({**GRADES, "why": "w"})), (GRADES, "w"))
        for bad in ("no json", json.dumps({**GRADES, "risk": 4}), json.dumps({**GRADES, "risk": True}), json.dumps({"places": 1}),
                    json.dumps({**GRADES, "tests": "2"})):
            self.assertIsNone(P.grades_of(bad))


class Rate(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        P.tables(self.db)
        self.db.executemany("INSERT INTO est2_cards(task, title, lane, text, left_out) VALUES (?,?,?,?,?)",
                            [("T-1", "A", "light", "# card", None), ("T-2", "B", "light", None, "no card")])

    def run_with(self, *outs):
        with mock.patch.object(P.subprocess, "run", side_effect=[mock.Mock(returncode=0, stdout=o, stderr="") for o in outs]) as run:
            P.rate(self.db, {"one": "model-x"}, jobs=1)
        return run

    def test_a_rater_sees_the_rule_and_the_card_only(self):
        run = self.run_with(answer())
        self.assertEqual(run.call_count, 1)
        cmd, kw = run.call_args.args[0], run.call_args.kwargs
        self.assertEqual(kw["input"], "Title: A\nLane: light\n\n# card")
        self.assertEqual(cmd[cmd.index("--system-prompt") + 1], P.RULE)
        self.assertEqual(cmd[cmd.index("--tools") + 1], "")
        self.assertEqual(cmd[cmd.index("--setting-sources") + 1], "")
        self.assertFalse([k for k in kw["env"] if k.startswith("CLAUDE_CODE_") or k == "CLAUDECODE"])
        row = self.db.execute("SELECT task, rater, size, places, fresh_input, cache_write_5m, cache_write_1h, cache_read, output FROM est2_ratings").fetchone()
        self.assertEqual(row, ("T-1", "one", 3, 2, 100, 10, 5, 20, 50))

    def test_a_rating_is_made_once_and_a_bad_answer_asked_again(self):
        self.assertEqual(self.run_with(answer({"places": 9}), answer()).call_count, 2)
        self.assertEqual(self.db.execute("SELECT tries, output FROM est2_ratings").fetchone(), (2, 100))   # both tries' tokens
        self.assertAlmostEqual(self.db.execute("SELECT units FROM est2_ratings").fetchone()[0], 2 * (100 + 12.5 + 10 + 1 + 250) / 1e6)
        self.assertEqual(self.run_with().call_count, 0)

    def test_a_card_that_changed_is_asked_again(self):
        self.run_with(answer())
        self.db.execute("UPDATE est2_cards SET text = '# other' WHERE task = 'T-1'")
        self.assertEqual(self.run_with(answer({**GRADES, "risk": 0, "places": 1})).call_count, 1)
        self.assertEqual(self.db.execute("SELECT size FROM est2_ratings").fetchall(), [(2,)])

    def test_a_limit_or_an_error_leaves_no_row(self):
        self.run_with(answer(is_error=True), answer(is_error=True), answer(is_error=True))
        self.assertEqual(self.db.execute("SELECT COUNT(*) FROM est2_ratings").fetchone(), (0,))


class Figures(unittest.TestCase):
    def test_rank_correlation_with_ties(self):
        self.assertAlmostEqual(P.spearman([1, 2, 3, 4], [10, 20, 30, 40]), 1)
        self.assertAlmostEqual(P.spearman([1, 2, 3, 4], [4, 3, 2, 1]), -1)
        self.assertAlmostEqual(P.spearman([1, 1, 2, 2], [1, 2, 3, 4]), 0.8944, 3)
        self.assertEqual(P.ranks([5, 5, 5, 9]), [1, 1, 1, 3])
        self.assertIsNone(P.spearman([1, 1, 1], [1, 2, 3]))

    def test_the_fit_finds_a_doubling_per_step_and_uses_the_newest_most(self):
        xs, ys = [[0], [1], [2], [3]] * 10, [1, 2, 4, 8] * 10
        self.assertAlmostEqual(P.fit(xs, ys)([4]), 16, 1)
        ys = [2 * y for y in ys] + ys
        self.assertLess(P.fit(xs * 2, ys, half=5)([1]), 2.1)

    def test_no_story_judges_itself_or_an_older_one(self):
        rows = [{"task": n, "first": n, "last": n + (30 if n == 3 else 0.5), "x": [0], "y": 1.0} for n in range(12)]
        fit_on, test = P.split(rows)
        self.assertEqual([r["task"] for r in test], [8, 9, 10, 11])
        self.assertEqual([r["task"] for r in fit_on], [0, 1, 2, 4, 5, 6, 7])       # 3 ended after the newest third began
        seen = []
        with mock.patch.object(P, "fit", side_effect=lambda xs, ys, half=None: seen.append(len(xs)) or (lambda x: 1.0)):
            P.rolling(rows, start=8)
        self.assertEqual(seen, [7, 8, 9, 10])

    def test_typical_error(self):
        self.assertAlmostEqual(P.typical([(2, 1), (2, 1), (2, 4)]), 0.5)       # (real, estimate)

    def test_the_newest_third_is_estimated_from_older_stories_only(self):
        rows = [{"task": n, "first": n, "last": n + 0.5, "x": [0], "y": 2.0 if n < 8 else 32.0} for n in range(12)]
        self.assertEqual([(real, round(guess, 6)) for real, guess in P.held_out(rows)], [(32.0, 2.0)] * 4)
        for r in rows[4:8]:
            r["y"] = 8.0
        self.assertAlmostEqual(P.held_out(rows)[0][1], 4)
        self.assertGreater(P.held_out(rows, half=1)[0][1], 7)
        self.assertGreater(P.rolling(rows, 11, half=1)[0][1], P.rolling(rows, 11)[0][1])

    def test_steps_apart(self):
        self.assertEqual(P.steps(1, 5), 3)
        self.assertEqual(P.steps(3, 2), 1)


class Report(unittest.TestCase):
    """90 invented stories: units double with each size step, the hours never change, the old points say the opposite. The headings foretell
    units on the older 60 stories only, the length on the newest 30 only, the number of sessions always."""

    def setUp(self):
        self.db = db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.execute("CREATE TABLE est_stories(task, first_at, last_at, units, working_s, points, sessions)")
        P.tables(db)
        for n in range(90):
            step, old = n % 3, (5, 3, 2)[n % 3]
            grade = {"places": step + 1, "unknowns": step, "risk": step, "tests": step, "screens": 0, "services": 0}       # 1, 5 or 9
            task = f"{'NEW' if n >= 60 and n % 2 else 'RARE' if n < 9 else 'OLD'}-{n:02}"
            text = "\n" + "# h\n" * (2 ** step - 1 if n < 60 else 1)
            text += "x" * ((400 if n < 60 else 100 * 2 ** step) - len(text))
            db.execute("INSERT INTO est_stories VALUES (?,?,?,?,?,99,?)", (task, f"2030-01-{n:03}", f"2030-01-{n:03}x", 2 ** step, 7200, 2 ** step))
            db.execute("INSERT INTO est2_cards(task, title, lane, points, text) VALUES (?,'T',?,?,?)",
                       (task, ("light", "unknown", "decision path")[n // 3 % 3], old, text))
            asked = P.mark_of(P.question("T", ("light", "unknown", "decision path")[n // 3 % 3], text))
            for rater in ("a", "b"):
                more = grade if n or rater == "a" else {**grade, "places": 3, "tests": 1}                                    # 4: one step off
                db.execute(f"INSERT INTO est2_ratings(task, rater, asked, size, {', '.join(P.FACTS)}) VALUES (?,?,?,?,?,?,?,?,?,?)",
                           (task, rater, asked, P.size_of(more), *more.values()))

    def test_the_figures(self):
        out = P.report(self.db, times=50)
        self.assertEqual((out["stories"], out["newest third"], out["fitted on"]), (90, 30, 60))
        self.assertEqual((out["raters same size"], out["raters within one step"]), (0.989, 1))
        self.assertAlmostEqual(out["the same by chance"], 1 - 2 * 30 * 30 / 8100, 1)
        self.assertGreater(out["new size: rank correlation with units"], 0.98)
        self.assertLess(out["new size: rank correlation with units"], 1)                    # the first story's two sizes differ
        self.assertEqual(out["new size: rank correlation with units, newest third"], 1)
        self.assertEqual(out["old points: rank correlation with units"], -1)
        self.assertEqual(out["old points: hours per point"], round(180 / 300, 2))
        self.assertEqual(out["new size: hours by size [stories, middle, quarter, three quarters]"], {1: [29, 2, 2, 2], 2: [31, 2, 2, 2], 3: [30, 2, 2, 2]})
        self.assertLess(out["units, new size"]["newest"], 0.05)
        none = out["units, no size at all"]                                          # it says 2 for each of 1, 2 and 4
        self.assertAlmostEqual(none["newest"], 0.5, 1)
        for got, right in zip(none["real/estimate middle, 10%, 90%"], (1, 0.5, 2)):
            self.assertAlmostEqual(got, right, delta=0.08)
        self.assertGreater(out["units, new size"]["range, beats none"][2], 0.95)
        self.assertEqual(none["range, beats none"][2], 0)
        self.assertEqual(out["hours, no size at all"], {"older": 0, "newest": 0, "range, beats none": [0, 0, 0], "learning as it goes": 0,
                                                        "real/estimate middle, 10%, 90%": [1, 1, 1], "within 2x": 1})

    def test_ways_are_chosen_on_the_older_stories(self):
        ways = {f"sessions ({P.AFTERWARDS})": lambda r: [math.log2(r["sessions"])], "no size at all": lambda r: [0], "headings": P.WAYS["headings"], "list items": P.WAYS["list items"],
                "length of the card": P.WAYS["length of the card"],
                "old points, lane and length": lambda r: [math.log2(r["units"])]}
        with mock.patch.object(P, "WAYS", ways):
            out = P.report(self.db, times=5)
        self.assertLess(out["units, headings"]["older"], 0.05)
        self.assertGreater(out["units, headings"]["newest"], 0.3)
        both = [k for k in out if k.startswith("units, the two best")]
        self.assertEqual(len(both), 1)
        self.assertTrue(both[0].split(": ")[1].startswith("headings + "), both)          # not the one of the newest, the mix or the sessions

    def test_lane_and_family(self):
        rows = {r["task"]: r for r in P.load(self.db)}
        self.assertEqual([rows[t]["lane"] for t in ("OLD-09", "OLD-12", "OLD-15")], [[0, 0], [0, 1], [1, 0]])
        self.assertEqual([rows[t]["family"] for t in ("RARE-00", "OLD-10", "NEW-61")], [[0], [1], [0]])     # 15 NEW, none of them older

    def test_a_size_given_to_another_text_or_by_another_rule_is_not_used(self):
        with mock.patch.object(P, "RULE", "another rule"):
            self.assertEqual(P.load(self.db), [])
        self.db.execute("UPDATE est2_cards SET text = 'other' WHERE task = 'OLD-10'")
        self.assertEqual(len(P.load(self.db)), 89)

    def test_the_range_of_an_error(self):
        pairs = [(1, 1)] * 5 + [(1, 2)] * 5                                          # errors of 0 and 1
        self.assertEqual(P.drawn(pairs, pairs), [0, 1, 0])
        self.assertEqual(P.drawn(pairs, [(1, 9)] * 10)[2], 1)
        low, high, _ = P.drawn([(100, 100 + n) for n in range(101)], [(1, 1)] * 101)         # the middle of 0 to 1: 0.5 +- 1.64 * 0.05
        self.assertAlmostEqual(low, 0.42, delta=0.03)
        self.assertAlmostEqual(high, 0.58, delta=0.03)

    def test_real_against_estimate(self):
        self.assertEqual(P.ratios([(n, 10) for n in range(1, 100)]), {"real/estimate middle, 10%, 90%": [5, 1, 9], "within 2x": round(16 / 99, 2)})

    def test_what_is_counted_on_a_card(self):
        self.assertEqual(P.counted("# T-9\n\n- [`a.py`](core/a.py), critical/high\n1. see AB-12, [AB-12](AB-12.md)\n## End\n"),
                         {"files": 2, "items": 2, "headings": 2, "cards": 1})

    def test_a_part_is_not_reported_as_the_whole(self):
        self.db.execute("DELETE FROM est2_ratings WHERE task = 'NEW-89' AND rater = 'b'")
        with self.assertRaises(SystemExit):
            P.report(self.db)
        self.assertEqual(P.report(self.db, part=True, times=5)["stories"], 89)


if __name__ == "__main__":
    unittest.main()
