"""How many stories a requirement becomes (HARNESS-8, EST5): invented words, repository and stories, no model called."""
import json
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import est_split as S  # noqa: E402
from tests.test_est_points import Repo  # noqa: E402

GRADES = {"places": 2, "unknowns": 1, "risk": 2, "tests": 2, "screens": 0, "services": 0}


def reply(result, **more):
    return json.dumps({"result": result, "is_error": False, "duration_ms": 1000,
                       "usage": {"input_tokens": 100, "cache_read_input_tokens": 20, "output_tokens": 50,
                                 "cache_creation": {"ephemeral_5m_input_tokens": 10, "ephemeral_1h_input_tokens": 5}}, **more})


def split(n):
    return "Here:\n" + json.dumps({"stories": [{"title": f"s{i}", "what": "w", **GRADES} for i in range(1, n + 1)]})


def requirement(rid, stories, repairs=(), found=(), asked="2030-01-02T12:00:00Z"):
    return {"id": rid, "name": "bread " + rid, "asked_at": asked, "repo": "shop", "text": "sell more bread", "stories": list(stories),
            "repairs": list(repairs), "found": list(found)}


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        S.tables(self.db)
        self.db.execute("CREATE TABLE est_stories(task, card, units, working_s, finished, first_at, last_at, track)")

    def story(self, task, units=4.0, finished=1, last="2030-01-01T00:00:00Z"):
        self.db.execute("INSERT INTO est_stories VALUES (?,?,?,3600,?,'2029-12-31T00:00:00Z',?,'runner')", (task, task, units, finished, last))


class Words(Base):
    def log(self, *rows):
        log = sqlite3.connect(":memory:")
        self.addCleanup(log.close)
        log.execute("CREATE TABLE qa(session_id, n, asked_at, asked_by, question)")
        log.executemany("INSERT INTO qa VALUES (?,?,?,?,?)", rows)
        return log

    def test_messages_in_order_and_the_time_of_the_first(self):
        log = self.log(("abc-1", 2, "2030-01-02T10:05:00Z", "owner", "and cakes"), ("abc-1", 1, "2030-01-02T10:00:00Z", "owner", "sell bread"))
        self.assertEqual(S.words_of(log, {"words": [{"session": "abc", "n": 1}, {"session": "abc", "n": 2}]}),
                         ("2030-01-02T10:00:00Z", "[1] sell bread\n\n[2] and cakes"))

    def test_only_the_named_parts_of_a_message(self):
        log = self.log(("abc", 1, "2030-01-02T10:00:00Z", "owner", "my key is 123, sell bread and buy flour today"))
        part = {"words": [{"session": "abc", "n": 1, "parts": [{"from": "sell", "to": "bread"}, {"from": "buy", "to": "flour"}]}]}
        self.assertEqual(S.words_of(log, part)[1], "[1] sell bread [...] buy flour")
        part["words"][0]["parts"][0]["to"] = "not there"
        with self.assertRaises(SystemExit):
            S.words_of(log, part)

    def test_a_message_that_is_missing_or_not_the_owners_or_named_by_two_sessions_stops_it(self):
        log = self.log(("abc", 1, "t", "runner", "go on"), ("xy1", 1, "t", "owner", "a"), ("xy2", 1, "t", "owner", "b"))
        for word in ({"session": "abc", "n": 1}, {"session": "abc", "n": 9}, {"session": "xy", "n": 1}):
            with self.assertRaises(SystemExit):
                S.words_of(log, {"words": [word]})


class Outline(Base):
    def test_the_repository_as_it_stood_before_the_words(self):
        repo = Repo(self.dir.name)
        repo.commit("2030-01-01T10:00:00Z", **{"README": "a\nb"})
        Path(self.dir.name, "src", "oven").mkdir(parents=True)
        Path(self.dir.name, "src", "oven", "heat.py").write_text("x = 1\n")
        Path(self.dir.name, "docs").mkdir()
        Path(self.dir.name, "docs", "plan-of-tomorrow.md").write_text("secret plan\n")
        Path(self.dir.name, "tests").mkdir()
        Path(self.dir.name, "tests", "check_tomorrow.py").write_text("z = 1\n")
        repo.commit("2030-01-02T10:00:00Z", **{"README": "a\nb\nc"})
        Path(self.dir.name, "src", "later.py").write_text("y = 1\n")
        repo.commit("2030-01-03T10:00:00Z", **{"README": "d"})
        got = S.outline(self.dir.name, "main", "2030-01-02T12:00:00Z")
        self.assertIn("src/oven: 1 file, 6 bytes: heat.py", got)
        self.assertIn("docs: 1 file, 12 bytes", got)
        self.assertNotIn("later", got)
        self.assertNotIn("tomorrow", got)                     # documents are counted, never named: a title may tell what came
        self.assertIsNone(S.outline(self.dir.name, "main", "2029-01-01T00:00:00Z"))


class Answers(unittest.TestCase):
    def test_a_split_is_read_with_the_size_worked_out_here(self):
        got = S.stories_of(split(2))
        self.assertEqual([(s["title"], s["size"]) for s in got], [("s1", 3), ("s2", 3)])

    def test_an_answer_without_stories_or_with_a_bad_grade_is_no_answer(self):
        for text in ("no idea", '{"stories": []}', '{"stories": [{"title": "a"}]}', json.dumps({"stories": [{"title": "a", "what": "b", **GRADES, "risk": 4}]})):
            self.assertIsNone(S.stories_of(text))

    def test_a_match_must_name_every_real_story_and_only_planned_ones(self):
        self.assertEqual(S.covers_of('{"covers": {"T-1": [2, 1, 2], "T-2": []}}', ["T-1", "T-2"], 2), {"T-1": [1, 2], "T-2": []})
        for text in ('{"covers": {"T-1": [1]}}', '{"covers": {"T-1": [3], "T-2": []}}', '{"covers": {"T-1": 1, "T-2": []}}', "{}"):
            self.assertIsNone(S.covers_of(text, ["T-1", "T-2"], 2))

    def test_a_call_that_fails_is_asked_again_and_its_tokens_are_kept(self):
        with mock.patch.object(S.subprocess, "run", side_effect=[
                subprocess.CompletedProcess([], 0, reply("no idea"), ""), subprocess.CompletedProcess([], 0, reply(split(1)), "")]) as run:
            got, used = S.call("m", "system", "words", S.stories_of)
        self.assertEqual((len(got), used["tries"], used["output"]), (1, 2, 100))
        self.assertAlmostEqual(used["units"], 2 * (100 + 10 * 1.25 + 5 * 2 + 20 * 0.05 + 50 * 5) / 1e6)
        self.assertEqual(run.call_args.kwargs["input"], "words")
        cmd = run.call_args.args[0]
        self.assertEqual((cmd[cmd.index("--tools") + 1], cmd[cmd.index("--setting-sources") + 1], cmd[cmd.index("--system-prompt") + 1]), ("", "", "system"))
        with mock.patch.object(S.subprocess, "run", return_value=subprocess.CompletedProcess([], 1, reply(split(1), is_error=True), "")):
            self.assertIsNone(S.call("m", "system", "words", S.stories_of)[0])


class Fill(Base):
    def spec(self, *requirements):
        return {"repos": {}, "requirements": list(requirements)}

    def test_a_story_is_in_one_requirement_and_in_one_part_of_it(self):
        for bad in ([requirement("R1", ["T-1"]), requirement("R2", ["T-1"])], [requirement("R1", ["T-1"], ["T-1"])], [requirement("R1", [])]):
            with self.assertRaises(SystemExit):
                S.fill(self.db, None, self.spec(*bad), lambda t: (t, ""), lambda r, at: "src")

    def test_loading_again_keeps_answers_only_while_the_question_is_the_same(self):
        spec = self.spec(requirement("R1", ["T-1"]))
        S.fill(self.db, None, spec, lambda t: (t, "text"), lambda r, at: "src")
        with mock.patch.object(S, "call", return_value=(S.stories_of(split(2)), dict(tries=1, seconds=1.0, units=0.1, output=5))) as call:
            self.assertEqual(S.split(self.db, "m", 2), (2, 0))
            self.assertEqual(S.split(self.db, "m", 2), (0, 0))
            S.fill(self.db, None, spec, lambda t: (t, "text"), lambda r, at: "src")
            self.assertEqual(S.split(self.db, "m", 2), (0, 0))
            spec["requirements"][0]["text"] = "sell less bread"
            S.fill(self.db, None, spec, lambda t: (t, "text"), lambda r, at: "src")
            self.assertEqual(S.split(self.db, "m", 2), (2, 0))
            self.assertEqual(S.split(self.db, "other", 2), (2, 0))
            with mock.patch.object(S, "SPLIT", "another rule"):
                self.assertEqual(S.split(self.db, "other", 2), (2, 0))
        self.assertNotIn("T-1", " ".join(str(a) for c in call.call_args_list for a in c.args))       # the splitter never sees the real ones

    def test_the_judge_reads_the_cards_and_not_the_old_faults(self):
        S.fill(self.db, None, self.spec(requirement("R1", ["T-1"], ["F-1"], ["O-1"])), lambda t: ("title of " + t, "card of " + t), lambda r, at: "src")
        used = dict(tries=1, seconds=1.0, units=0.1, output=5)
        with mock.patch.object(S, "call", return_value=(S.stories_of(split(1)), used)):
            S.split(self.db, "m", 1)
        with mock.patch.object(S, "call", return_value=(None, used)) as call:
            self.assertEqual(S.match(self.db, "judge"), (0, 1))
        asked = call.call_args.args[2]
        self.assertIn("<T-1> title of T-1\ncard of T-1", asked)
        self.assertIn("card of F-1", asked)
        self.assertNotIn("O-1", asked)
        self.assertIn("1. s1: w", asked)

    def test_a_story_is_found_with_its_own_card_or_in_a_list(self):
        repo = Repo(self.dir.name)
        repo.commit("2030-01-01T10:00:00Z", **{"T-1": "card one", "shared": "card of two", "state": json.dumps({"tasks": [
            {"id": "T-1", "title": "One"}, {"id": "T-2", "title": "Two", "story": "shared.md"}, {"id": "T-3", "title": "Three"}]})})
        Path(self.dir.name, "list.md").write_text("| ID | Task | Why |\n|---|---|---|\n| X-1 | A screen | to see |\n")
        card = S.cards({"lists": [str(Path(self.dir.name, "list.md"))]}, {"state_repo": self.dir.name, "state_ref": "main", "state_file": "state.json",
                                                                         "cards": "{card}.md"})
        self.assertEqual([card(t) for t in ("T-1", "T-2", "X-1")], [("One", "card one"), ("Two", "card of two"), ("A screen", "to see")])
        for task in ("T-3", "X-9"):
            with self.assertRaises(SystemExit):
                card(task)

    def test_a_new_split_needs_a_new_match(self):
        S.fill(self.db, None, self.spec(requirement("R1", ["T-1"])), lambda t: (t, "text"), lambda r, at: "src")
        used = dict(tries=1, seconds=1.0, units=0.1, output=5)
        with mock.patch.object(S, "call", return_value=(S.stories_of(split(2)), used)):
            S.split(self.db, "m", 1)
        with mock.patch.object(S, "call", return_value=({"T-1": [1]}, used)):
            self.assertEqual(S.match(self.db, "judge"), (1, 0))
            self.assertEqual(S.match(self.db, "judge"), (0, 0))
            self.db.execute("UPDATE est5_splits SET stories = ?", (json.dumps(S.stories_of(split(3))),))
            self.assertEqual(S.match(self.db, "judge"), (1, 0))


class Figures(Base):
    def test_the_bound_is_the_largest_of_a_few_and_leaves_one_in_ten_out_of_many(self):
        self.assertEqual(S.bound([1, 5, 3]), 5)
        self.assertEqual(S.bound(list(range(1, 14))), 13)
        self.assertEqual(S.bound(list(range(1, 20))), 18)
        self.assertEqual(S.bound(list(range(1, 100))), 90)
        self.assertEqual((S.low_bound([2, 1, 3]), S.low_bound(list(range(1, 100)))), (1, 10))

    def test_the_pass_limits(self):
        """20 requirements of one planned story each: the ratio is the real count."""
        self.fill(*[(2, 0, 1, 1)] * 17, *[(3, 0, 1, 1)] * 3)
        self.assertEqual(S.report(self.db)["pass"], {"tries": True, "held": True, "width": True})             # exactly 1.5 times
        self.fill(*[(10, 0, 5, 5)] * 17, *[(16, 0, 5, 5)] * 3)
        self.assertEqual(S.report(self.db)["pass"], {"tries": True, "held": True, "width": False})
        self.fill(*[(2, 0, 1, 1)] * 16, *[(2, 0, 1, 3)] * 4)
        self.assertEqual(S.report(self.db)["pass"]["tries"], True)                                            # exactly 80%
        self.fill(*[(2, 0, 1, 1)] * 15, *[(2, 0, 1, 3)] * 5)
        self.assertEqual(S.report(self.db)["pass"]["tries"], False)

    def test_the_width_is_judged_from_the_others_only(self):
        """Ratios 1, 1, 1.3, 1.8, 1.8: all together 1.8 / 1.3 = 1.38, from the others of the 1.3 or a 1.8 up to 1.8 / 1.15 = 1.57."""
        self.fill((10, 0, 10, 10), (10, 0, 10, 10), (13, 0, 10, 10), (18, 0, 10, 10), (18, 0, 10, 10))
        got = S.report(self.db)
        self.assertAlmostEqual(got["width"], 1.8 / 1.15)
        self.assertFalse(got["pass"]["width"])

    def test_nine_in_ten_must_hold(self):
        for n, low, ok in ((10, 9, True), (9, 8, False)):                    # one of ten over its upper end, one of nine
            self.fill(*[(2, 0, 1, 1)] * low, (3, 0, 1, 1))
            got = S.report(self.db)
            self.assertEqual((round(got["held"] * n), got["pass"]["held"]), (low, ok))

    def test_a_quarter_is_of_the_larger_try(self):
        self.fill((1, 0, 6, 8), (1, 0, 9, 12), (1, 0, 8, 11))
        self.assertAlmostEqual(S.report(self.db)["tries_agree"], 2 / 3)

    def test_two_splits_by_one_model_and_no_more(self):
        self.fill((1, 0, 1, 2))
        used = dict(tries=1, seconds=1.0, units=0.1, output=5)
        with mock.patch.object(S, "call", return_value=(S.stories_of(split(2)), used)):
            S.split(self.db, "m", 3)
            with self.assertRaises(SystemExit):
                S.report(self.db)
            self.db.execute("DELETE FROM est5_splits WHERE try > 1")
            S.split(self.db, "m", 2)
            S.report(self.db)
            self.db.execute("DELETE FROM est5_splits WHERE try = 1")
            S.split(self.db, "other", 1)
            with self.assertRaises(SystemExit):
                S.report(self.db)

    def test_an_old_match_or_two_judges_count_as_unmatched(self):
        self.fill((1, 0, 1, 1))
        with mock.patch.object(S, "call", return_value=({"T0-0": [1]}, dict(tries=1, seconds=1.0, units=0.1, output=5))):
            S.match(self.db, "judge")
            self.assertEqual(S.report(self.db)["unmatched"], [])
            self.db.execute("UPDATE est5_stories SET text = 'another card' WHERE task = 'T0-0'")
            self.assertEqual(S.report(self.db)["unmatched"], ["R0"])
            S.match(self.db, "judge", only=1)
            S.match(self.db, "second judge", only=2)
            self.assertEqual(S.report(self.db)["unmatched"], ["R0"])

    def test_answers_to_an_older_question_stop_the_report(self):
        self.fill((1, 0, 1, 2))
        self.db.execute("UPDATE est5_requirements SET words = 'build a whole bakery'")
        with self.assertRaises(SystemExit):
            S.report(self.db)

    def test_nothing_is_said_of_missed_stories_before_they_were_matched(self):
        self.fill((1, 0, 1, 2))
        got = S.report(self.db)
        self.assertEqual((got["unmatched"], got["missed_by_both"]), (["R0"], None))

    def fill(self, *cases):
        """Each case: (real, repairs, planned by the first try, by the second)."""
        self.db.execute("DELETE FROM est5_splits")
        spec = {"requirements": [requirement(f"R{i}", [f"T{i}-{k}" for k in range(real)], [f"F{i}-{k}" for k in range(repairs)], [f"O{i}"])
                                 for i, (real, repairs, _, _) in enumerate(cases)]}
        S.fill(self.db, None, spec, lambda t: (t, ""), lambda r, at: "src")
        for i, (_, _, one, two) in enumerate(cases):
            for n, planned in ((1, one), (2, two)):
                with mock.patch.object(S, "call", return_value=(S.stories_of(split(planned)), dict(tries=1, seconds=1.0, units=0.1, output=5))):
                    S.split(self.db, "m", n, only=f"R{i}")

    def test_the_ratio_counts_repairs_and_not_old_faults(self):
        self.fill((3, 1, 2, 2), (4, 0, 4, 4), (2, 0, 1, 3))
        rows = {r["id"]: r for r in S.cases(self.db)}
        self.assertEqual([(rows[k]["real"], rows[k]["planned"], rows[k]["ratio"]) for k in sorted(rows)], [(4, 2, 2), (4, 4, 1), (2, 2, 1)])
        self.assertEqual([rows[k]["with_found"] for k in sorted(rows)], [2.5, 1.25, 1.5])
        self.assertEqual(S.report(self.db)["rank_correlation"], 0.5)         # planned 2, 4, 2 against real 4, 4, 2

    def test_each_requirement_is_judged_by_the_others_only(self):
        self.fill((8, 0, 2, 2), (2, 0, 2, 2), (2, 0, 2, 2), (4, 0, 2, 2))
        got = S.report(self.db)
        judged = {c["id"]: c for c in got["cases"]}
        self.assertEqual((judged["R0"]["middle"], judged["R0"]["upper"]), (1, 2))      # its own 4 is not in it
        self.assertEqual((judged["R1"]["middle"], judged["R1"]["upper"]), (2, 4))
        self.assertEqual(got["held"], 0.75)
        self.assertEqual(got["ratio"], {"low": 1, "middle": 1.5, "high": 4, "cases": 4})
        self.assertEqual((got["width"], got["error"], got["error_without_ratio"]), (4, 0.875, 0.25))
        self.assertEqual(got["pass"], {"tries": True, "held": False, "width": False})
        self.assertEqual(got["error_same_count"], 0.875)                     # 2, 4, 4, 2 for the real 8, 2, 2, 4
        self.assertIsNone(got["rank_correlation"])                           # every requirement was planned alike

    def test_two_tries_agree_within_one_story_or_a_quarter(self):
        self.fill((1, 0, 1, 2), (1, 0, 8, 10), (1, 0, 8, 11), (1, 0, 2, 4))
        got = S.report(self.db)
        self.assertEqual((got["tries_agree"], got["pass"]["tries"]), (0.5, False))

    def test_a_requirement_with_one_try_missing_stops_the_report(self):
        self.fill((1, 0, 1, 2))
        self.db.execute("DELETE FROM est5_splits WHERE try = 2")
        with self.assertRaises(SystemExit):
            S.report(self.db)

    def test_units_against_the_middle_of_the_stories_that_had_ended_before(self):
        self.fill((2, 0, 1, 1))
        for i in range(10):
            self.story(f"old-{i}", units=3.0)
        self.story("T0-0", 5.0, last="2030-02-01T00:00:00Z")
        self.story("T0-1", 4.0, last="2030-02-01T00:00:00Z")
        self.assertEqual(S.cases(self.db)[0]["units_ratio"], 3.0)            # 9 units against 1 planned story of 3
        self.db.execute("UPDATE est_stories SET finished = 0 WHERE task = 'T0-1'")
        self.assertIsNone(S.cases(self.db)[0]["units_ratio"])                # one of them is still open
        self.db.execute("UPDATE est_stories SET finished = 1 WHERE task = 'T0-1'")
        self.db.execute("DELETE FROM est_stories WHERE task = 'old-0'")      # 9 earlier stories: too few to say
        self.assertIsNone(S.cases(self.db)[0]["units_ratio"])

    def test_the_real_stories_no_try_foresaw(self):
        self.fill((3, 1, 2, 2))
        for n, covers in ((1, {"T0-0": [1], "T0-1": [], "T0-2": [], "F0-0": []}), (2, {"T0-0": [1], "T0-1": [2], "T0-2": [], "F0-0": []})):
            with mock.patch.object(S, "call", return_value=(covers, dict(tries=1, seconds=1.0, units=0.1, output=5))):
                S.match(self.db, "judge", only=n)
        got = S.report(self.db)
        self.assertEqual(got["missed_by_both"], ["F0-0", "T0-2"])
        self.assertEqual(got["cases"][0]["foreseen"], [1, 2])
        self.assertEqual(got["cases"][0]["never_built"], [1, 0])

    def test_what_the_estimate_reads(self):
        self.fill((2, 0, 1, 1), (3, 0, 1, 1), (1, 0, 1, 1))
        S.report(self.db)
        self.assertEqual(S.ratio(self.db), {"low": 1, "middle": 2, "high": 3, "cases": 3, "passed": False})
        self.fill((2, 0, 1, 1), (2, 0, 1, 1), (2, 0, 1, 1))
        S.report(self.db)
        self.assertTrue(S.ratio(self.db)["passed"])
        self.db.execute("DELETE FROM est5_figures")
        self.assertIsNone(S.ratio(self.db))


if __name__ == "__main__":
    unittest.main()
