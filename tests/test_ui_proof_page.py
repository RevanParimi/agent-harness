"""What the Proof page says and counts (SCR-7): ui/web/prooflogic.js, run in node on invented receipts."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ui"))

import receipts  # noqa: E402

LOGIC = ROOT / "ui" / "web" / "prooflogic.js"
RUN = ("const L = require(process.argv[1]);"
       "const calls = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
       "process.stdout.write(JSON.stringify(calls.map(([name, ...args]) => { const got = L[name](...args); return got === undefined ? null : got; })))")
NOW = "2027-03-10T06:00:00Z"          # Wed 11:30 IST


def row(ident, tests="proven", review="accepted", push="pushed", live="seen", at="2027-03-09T10:00:00Z", done=True, **more):
    checks = {"tests": {"state": tests, "so_far": False, "suite": True, "files": 2}, "review": {"state": review, "before": False, "at": None, "session": None},
              "push": {"state": push, "at": "2027-03-09T19:06:00Z" if push == "pushed" else None, "by": None, "left": 1}, "live": {"state": live}}
    for name, got in checks.items():
        got["level"] = receipts.LEVEL[name][got["state"]]
    return {"id": ident, "title": f"Title of `{ident}`", "priority": "P2", "lane": "light", "state": receipts.stands(done, list(checks.values())), "status": "done" if done else "in_progress",
            "at": at, "checks": checks, "led_to": [], "tokens": 1_200_000, "shared": False, "sessions": 2, "missing": 0, **more}


ROWS = [row("WEB-1", live="failed", led_to=[{"id": "WEB-2", "done": True, "live": "seen"}]), row("WEB-2", priority="P1"), row("WEB-3", push="waits", live="waits"), row("WEB-4", tests="said"),
        row("WEB-5", tests="missing", at="2027-01-01T10:00:00Z"), row("WEB-6", done=False, push="branch"), row("API-9", tests="nocode", review="light", live="unneeded", lane="decision", at=None)]


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Page(unittest.TestCase):
    def calls(self, *calls):
        run = subprocess.run(["node", "-e", RUN, str(LOGIC)], input=json.dumps(calls), capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def view(self, chosen=None, rows=ROWS):
        return self.calls(["view", {"now": NOW, "receipts": rows}, chosen])[0]

    def ids(self, rows):
        return [r["id"] for r in rows]


class Head(Page):
    def test_the_headline_says_the_gaps_first_then_what_is_still_to_come(self):
        got = self.view()
        self.assertEqual(got["headline"], "2 of 6 finished tasks have a gap in their proof. 1 more is still to go out or to be seen live.")
        self.assertEqual(got["subLine"], "2 have all of it on record, and 1 a thin record. Read Wed 11:30.")

    def test_with_no_gap_it_says_so(self):
        self.assertEqual(self.view(rows=[row("WEB-2"), row("WEB-3", live="waits"), row("WEB-7", live="waits")])["headline"],
                         "No gap in the proof of 3 finished tasks. 2 are still to go out or to be seen live.")
        self.assertEqual(self.view(rows=[row("WEB-2")])["headline"], "No gap in the proof of the one finished task.")
        self.assertEqual(self.view(rows=[row("WEB-6", done=False)])["headline"], "No task is finished yet.")
        self.assertEqual(self.view(rows=[])["headline"], "No task has a receipt yet.")

    def test_with_a_filter_it_says_what_matches(self):
        self.assertEqual(self.view({"prio": ["P2"]})["headline"], "6 receipts match. 2 have a gap.")
        self.assertEqual(self.view({"prio": ["P2"]})["subLine"], "1 still to come, 1 with a thin record, 1 with all of it on record and 1 not finished. Read Wed 11:30.")
        self.assertEqual(self.view({"prio": ["P1"]})["headline"], "1 receipt matches. It has all its proof on record.")
        thin = self.view({"proof": ["thin"]}, rows=[row("A", tests="said"), row("B", live="unknown"), row("C")])
        self.assertEqual((thin["headline"], thin["subLine"]), ("2 receipts match. All have a thin record.", "Read Wed 11:30."))
        self.assertEqual(self.view({"q": "nowhere"})["headline"], "Nothing matches. Change the search or the filter to see the receipts again.")
        self.assertEqual(self.view({"story": "WEB-1"})["headline"], "WEB-1 has a gap: its live check failed.")
        self.assertEqual(self.view({"story": "WEB-2"})["headline"], "WEB-2 has all its proof on record.")
        self.assertEqual(self.view({"story": "NOT-1"})["headline"], "“NOT-1” has no receipt: it is not begun, or not in the planning file.")


class Says(Page):
    def says(self, one):
        return self.calls(["says", one])[0]

    def test_a_receipt_in_one_sentence(self):
        for one, words in ((row("A"), "All its proof is on record."), (row("A", push="waits", live="waits"), "No gap so far. Still to come: its push and its live check."),
                           (row("A", tests="said"), "The record is thin: no run of its tests is on record."),
                           (row("A", tests="nothing", push="nothing"), "The record is thin: no commit names it."), (row("A", tests="earlier", live="waits"), "No gap so far. Still to come: its live check. The record is thin: its tests are proven only in part."),
                           (row("A", live="failed", tests="missing"), "It has two gaps: no test came with its code, and its live check failed."),
                           (row("A", review="missing"), "It has a gap: it is on the decision path and no review is on record."), (row("A", done=False, tests="missing"), "It is not finished yet.")):
            self.assertEqual(self.says(one), words)

    def test_it_never_says_that_nothing_is_wrong(self):
        for name, states in receipts.LEVEL.items():
            for state in states:
                self.assertNotIn("wrong", self.says(row("A", **{name: state})))

    def test_an_unfinished_task_is_proven_so_far(self):
        got = self.calls(["cell", "tests", {"state": "proven", "level": "open", "so_far": True}, NOW])[0]
        self.assertEqual((got["level"], got["short"]), ("open", "Proven so far"))
        self.assertIn("only what is committed", got["long"])

    def test_whose_words_what_was_done_are(self):
        made = {"at": "2027-03-09T14:00:00Z", "by": "build", "whole": True, "of": 3}
        self.assertEqual(self.calls(["madeBy", made, NOW], ["madeBy", {**made, "whole": False}, NOW]),
                         ["In the words of the session that built it, 9 Mar.", "3 sessions worked on it, and none sums up the whole. This is from the last one that built it, 9 Mar."])

    def test_only_tests_still_run_before_the_push(self):
        cells = self.calls(*(["cell", "tests", {"state": "only", "level": "na", "out": out}, NOW] for out in (False, True)))
        self.assertEqual(["again before the push" in c["long"] for c in cells], [True, False])

    def test_every_state_of_every_check_has_its_words(self):
        """A state the page has no words for would show as an empty cell."""
        calls = [["cell", name, {"state": state, "level": level, "files": 1, "left": 1, "at": None, "by": None}, NOW] for name, states in receipts.LEVEL.items() for state, level in states.items()]
        for call, got in zip(calls, self.calls(*calls)):
            self.assertTrue(got["short"] and got["long"].endswith("."), call)
            self.assertNotRegex(got["short"] + got["long"], r"undefined|null|NaN", call)

    def test_a_push_is_said_by_its_day_or_what_is_known_of_it(self):
        def cell(**push):
            return self.calls(["cell", "push", {"state": "pushed", "level": "good", "left": 0, "at": None, "by": None, **push}, NOW])[0]
        self.assertEqual((cell(at="2027-03-09T19:06:00Z")["short"], cell(at="2027-03-09T19:06:00Z")["long"]), ("10 Mar", "It went out on Wed 10 Mar at 00:36."))
        self.assertEqual((cell(by="2026-11-12T00:00:00Z")["short"], cell(by="2026-11-12T00:00:00Z")["long"]), ("Pushed", "It was out by Thu 12 Nov 2026. This machine’s push record does not show the day."))
        self.assertEqual(cell(at="2026-12-09T19:06:00Z")["short"], "10 Dec 2026")

    def test_what_followed_a_failed_check(self):
        def followed(*led):
            return self.calls(["followed", {"led_to": list(led)}])[0]
        self.assertEqual(followed({"id": "WEB-2", "done": True, "live": "seen"}), "It went to WEB-2, which is done and seen working.")
        self.assertEqual(followed({"id": "WEB-2", "done": True, "live": "waits"}), "It went to WEB-2, which is done but not yet seen working.")
        self.assertEqual(followed({"id": "WEB-2", "done": True, "live": "unneeded"}), "It went to WEB-2, which is done.")
        self.assertEqual(followed({"id": "WEB-2", "done": False, "live": "unknown"}), "It went to WEB-2, which is not done yet.")
        self.assertEqual(followed({"id": "WEB-2", "done": False, "live": "unknown"}, {"id": "API-9", "done": True, "live": "seen"}), "It went to WEB-2 (not done yet) and API-9 (done and seen working).")
        self.assertEqual(followed({"id": "B-7", "done": False, "live": "unknown", "listed": True}), "It went to B-7, which is in the backlog.")
        self.assertEqual(followed(), "What was done about it is not on record.")


class Lists(Page):
    def test_newest_first_and_the_gaps_apart(self):
        got = self.view()
        self.assertEqual(self.ids(got["gaps"]), ["WEB-1", "WEB-5"])
        self.assertEqual(self.ids(got["seen"]), ["WEB-1", "WEB-2", "WEB-3", "WEB-4", "WEB-6", "WEB-5", "API-9"])       # one with no day comes last
        self.assertEqual(got["seen"][0]["title"], "Title of WEB-1")

    def test_the_choices_count_with_the_others_as_they_are(self):
        got = self.view({"prio": ["P2"]})
        self.assertEqual({o["key"]: o["count"] for o in got["facets"]["proof"]}, {"gap": 2, "open": 1, "thin": 1, "whole": 1, "doing": 1})
        self.assertEqual({o["key"]: o["count"] for o in got["facets"]["prio"]}, {"P1": 1, "P2": 6})
        self.assertEqual(self.ids(self.view({"proof": ["gap"], "when": ["d7"]})["seen"]), ["WEB-1"])
        self.assertEqual(self.ids(self.view({"q": "title web-3"})["seen"]), ["WEB-3"])

    def test_the_four_checks_add_up_to_what_is_finished(self):
        for chosen, n in ((None, 6), ({"prio": ["P1"]}, 1)):
            sums = self.view(chosen)["sums"]
            self.assertEqual([s["name"] for s in sums], ["Tests", "Review", "Pushed", "Seen live"])
            for s in sums:
                self.assertEqual(sum(p["count"] for p in s["parts"]), n)
        tests = self.view()["sums"][0]["parts"]
        self.assertEqual([(p["level"], p["count"], p["short"]) for p in tests], [("good", 3, "Proven"), ("na", 1, "No code"), ("thin", 1, "Not on record"), ("gap", 1, "No test")])

    def test_an_answer_of_a_check_can_be_chosen(self):
        got = self.view({"check": ["tests:Proven"]})
        self.assertEqual(self.ids(got["seen"]), ["WEB-1", "WEB-2", "WEB-3"])                       # as many as its line counts: what is not finished is not in it
        self.assertEqual([(o["name"], o["on"], o["count"]) for o in got["facets"]["check"]], [("Tests: Proven", True, 3)])
        self.assertEqual([(p["short"], p["on"], p["count"]) for p in got["sums"][0]["parts"]], [("Proven", True, 3), ("No code", False, 1), ("Not on record", False, 1), ("No test", False, 1)])    # another can be added
        self.assertEqual(sum(p["count"] for p in got["sums"][1]["parts"]), 3)
        self.assertEqual(self.ids(self.view({"check": ["tests:Proven", "live:Failed"]})["seen"]), ["WEB-1"])            # two checks: both
        self.assertEqual(self.ids(self.view({"check": ["tests:Not on record", "tests:No test"]})["seen"]), ["WEB-4", "WEB-5"])     # one check: either
        self.assertNotIn("check", self.view()["facets"])
        self.assertEqual(self.view()["sums"][0]["worst"]["short"], "No test")
        pushed = self.view(rows=[row("A"), row("B", push="nothing"), row("C", push="nothing"), row("D", push="waits")])["sums"][2]
        self.assertEqual(pushed["worst"]["short"], "Waits")                 # what the headline says is still to go out

    def test_the_filters_button_says_what_it_would_show(self):
        self.assertEqual((self.view()["show"], self.view({"q": "nowhere"})["show"]), ("Show 7 receipts", "No receipt matches"))


class Weeks(Page):
    """The finished receipts, folded by week (EASE-7)."""
    def weeks(self, rows):
        return self.calls(["weeks", self.view(rows=rows)["seen"], NOW])[0]

    def test_they_are_folded_by_the_week_they_were_finished_in_the_newest_first(self):
        got = self.weeks([row("A", at="2027-03-08T00:00:00Z"), row("B", at="2027-03-07T18:31:00Z"), row("C", at="2027-03-07T18:29:00Z"), row("D", at="2027-02-24T10:00:00Z"), row("E", at="2026-12-31T10:00:00Z"),
                          row("F", at=None), row("G", done=False), row("H", at="2027-02-22T10:00:00Z")])
        self.assertEqual([(w["name"], self.ids(w["list"])) for w in got],
                         [("Not finished yet", ["G"]), ("This week", ["A", "B"]), ("Last week", ["C"]), ("22 to 28 February", ["D", "H"]), ("28 December 2026 to 3 January", ["E"]), ("No day on record", ["F"])])       # Monday begins at midnight in India
        self.assertEqual(len({w["key"] for w in got}), len(got))

    def test_a_week_hides_no_gap_and_nothing_that_is_still_to_come(self):
        got = self.weeks(ROWS)
        self.assertEqual([(w["name"], w["says"]) for w in got], [("Not finished yet", "1 task"), ("This week", "4 finished · 1 with a gap · 1 still to come · 1 with a thin record"),
                                                                ("28 December 2026 to 3 January", "1 finished · 1 with a gap"), ("No day on record", "1 finished · all on record")])
        self.assertEqual(got[1]["bar"], [{"level": "gap", "count": 1}, {"level": "open", "count": 1}, {"level": "thin", "count": 1}, {"level": "good", "count": 1}])
        self.assertEqual(sum(len(w["list"]) for w in got), len(ROWS))

    def test_under_a_filter_a_week_says_how_many_of_its_own_match_and_not_that_so_few_were_finished(self):
        rows = [row("A"), row("B", tests="missing"), row("C"), row("D", at="2027-02-24T10:00:00Z"), row("G", done=False), row("H", done=False)]
        some = [r for r in self.view(rows=rows)["seen"] if r["id"] in ("A", "B", "D", "G")]
        got = self.calls(["weeks", some[:], NOW, self.view(rows=rows)["seen"]])[0]
        self.assertEqual([(w["name"], w["says"].split(" · ")[0]) for w in got], [("Not finished yet", "1 of 2 matches"), ("This week", "2 of 3 match"), ("22 to 28 February", "the one there is matches")])
        self.assertIn("1 with a gap", got[1]["says"])
        self.assertNotIn("finished", " ".join(w["says"] for w in got))

    def test_a_gap_is_told_in_a_line_with_where_its_fault_went(self):
        def line(**more):
            return self.calls(["gapLine", row("A", **more)])[0]
        self.assertEqual(line(tests="missing"), "No test came with its code.")
        self.assertEqual(line(live="failed", led_to=[{"id": "B-7", "done": False, "live": "unknown", "listed": True}]), "Its live check failed. It went to B-7 (in the backlog).")
        self.assertEqual(line(live="failed", led_to=[{"id": "WEB-2", "done": True, "live": "waits"}, {"id": "B-7", "done": False, "live": "unknown", "listed": True}]),
                         "Its live check failed. It went to WEB-2 (done but not yet seen working) and B-7 (in the backlog).")
        self.assertEqual(line(live="failed", tests="missing"), "No test came with its code, and its live check failed. What was done about it is not on record.")


class One(Page):
    """What the opened receipt says at once and in the rows of its parts (EASE-7)."""
    def one(self, r, **more):
        whole = {"begun": True, "origin": "The owner: it jumps.", "criteria": ["a", "b"], "more_criteria": 1, "decided": ["Blue."], "made": {"whole": True, "by": "build", "at": NOW, "of": 1, "items": ["x"]}, "runs": [], **more}
        return self.calls(["one", {**r, **whole}, NOW])[0]

    def test_at_once_it_says_how_it_stands_and_where_the_fault_went(self):
        got = self.one(row("WEB-1", live="failed", led_to=[{"id": "WEB-2", "done": True, "live": "seen"}]))
        self.assertEqual((got["badge"], got["title"], got["facts"]), (["failed", "A gap in it"], "Title of WEB-1", "WEB-1 · P2 · Light · finished 9 Mar"))
        self.assertEqual((got["now"], got["next"]), ("It has a gap: its live check failed.", "It went to WEB-2, which is done and seen working."))
        got = self.one(row("WEB-3", push="waits", live="waits", tests="earlier", lane=None, at=None))
        self.assertEqual((got["now"], got["next"], got["facts"]), ("No gap so far. Still to come: its push and its live check.", "The record is thin: its tests are proven only in part.", "WEB-3 · P2 · no day on record"))
        self.assertEqual(self.one(row("WEB-6", done=False))["facts"], "WEB-6 · P2 · Light · not finished")

    def test_the_four_marks_of_the_list_have_their_words_here_the_gap_first(self):
        got = self.one(row("WEB-1", live="failed", tests="earlier", review="light"))["parts"]
        self.assertEqual([(p["name"], p["says"], p.get("level")) for p in got[:4]], [("Seen live", "Failed", "gap"), ("Tests", "Proven in part", "thin"), ("Review", "Not needed", "na"), ("Pushed", "10 Mar", "good")])
        self.assertTrue(all(not p["empty"] for p in got[:4]))

    def test_each_other_part_says_what_is_in_it(self):
        def rest(**more):
            return [(p["id"], p["name"], p["says"], p["empty"]) for p in self.one(row("WEB-1"), **more)["parts"][4:]]
        self.assertEqual(rest(), [("made", "What was done", "In its session’s words", False), ("asked", "What it had to do", "3 points, and where it came from", False),
                                  ("runs", "Sessions and tokens", "2 sessions, 1.2M tokens", False), ("decided", "Your decisions", "1 on record", False)])
        self.assertEqual(rest(made={"whole": False, "by": "build", "at": NOW, "of": 3, "items": ["x"]}, criteria=[], more_criteria=0, decided=[], tokens=None, sessions=0),
                         [("made", "What was done last", "No session sums up the whole", False), ("asked", "What was asked", "Where it came from", False), ("runs", "Sessions and tokens", "None in the log", True), ("decided", "Your decisions", "None recorded", True)])
        self.assertEqual(rest(made=None, criteria=[], more_criteria=0, origin=None, tokens=None)[:3],
                         [("made", "What was done", "Not on record", True), ("asked", "What was asked", "Not on record", True), ("runs", "Sessions and tokens", "2 sessions, tokens not on record", False)])
        self.assertEqual(self.one(row("WEB-6", done=False))["parts"][4]["name"], "What is done so far")
        self.assertEqual(self.one(row("WEB-6", done=False))["parts"][5]["name"], "What it has to do")


if __name__ == "__main__":
    unittest.main()
