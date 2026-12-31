"""What the Alerts page says and counts (SCR-9): ui/web/alertlogic.js, run in node on invented problems."""
from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LOGIC = ROOT / "ui" / "web" / "alertlogic.js"
RUN = ("const L = require(process.argv[1]);"
       "const calls = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
       "process.stdout.write(JSON.stringify(calls.map(([name, ...args]) => { const got = L[name](...args); return got === undefined ? null : got; })))")
NOW = "2027-03-11T04:00:00Z"          # Thu 09:30 IST
DAYS = ["2027-03-01", "2027-03-02", "2027-03-03", "2027-03-04", "2027-03-05", "2027-03-07", "2027-03-08", "2027-03-09", "2027-03-10"]
READ = {"at": "2027-03-10T13:00:20Z", "next": "2027-03-11T13:00:00Z", "late": False, "failed": False, "off": False, "waiting": False}


def fix(ident="WEB-3", stands="done", out="2027-03-05", live="waits", after=4, again=(), push="pushed"):
    return {"id": ident, "title": "Title of " + ident, "stands": stands, "push": push, "out": out, "live": live, "after": after, "again": list(again)}


def problem(ident, state="open", seen=("2027-03-02",), lately="no", quiet=5, **more):
    return {"id": ident, "task": None if state == "new" else ident, "title": f"Title of {ident}", "state": state, "lately": lately, "quiet": quiet, "first": seen[0], "last": seen[-1],
            "seen": list(seen), "noted": [], "causes": [{"name": "Errors in the log of “menu”", "kind": "log", "count": 1, "days": len(seen), "last": seen[-1]}],
            "entry": {"title": None, "what": "What is known.", "notes": [], "trigger": None, "closed": False, "via": None}, "fix": None, "before": [], **more}


ROWS = [problem("B-1", seen=("2027-03-02", "2027-03-09", "2027-03-10"), lately="yes", quiet=0), problem("B-2", seen=("2027-03-10",), lately="yes", quiet=0), problem("B-3"),
        problem("WEB-3", "out", fix=fix()), problem("WEB-4", "fixed", fix=fix("WEB-4", live="seen")), problem("a1", "new", seen=("2027-03-10",), lately="yes", quiet=0, entry=None)]


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Page(unittest.TestCase):
    def calls(self, *calls):
        run = subprocess.run(["node", "-e", RUN, str(LOGIC)], input=json.dumps(calls), capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def view(self, chosen=None, day=None, rows=ROWS, read=(), unread=(), noise=(), days=DAYS):
        return self.calls(["view", {"now": NOW, "read": {**READ, **dict(read)}, "days": [{"day": d} for d in days], "problems": rows, "noise": list(noise), "unread": list(unread)}, chosen, day])[0]

    def says(self, *args, read=(), **more):
        return self.calls(["says", problem(*args, **more), {**READ, **dict(read)}, NOW])[0]


class Headline(Page):
    def rows(self, *states, lately="no"):
        return [problem(f"B-{i}", s, lately=lately, fix=fix() if s in ("out", "fixed", "made", "back", "doing") else None) for i, s in enumerate(states)]

    def head(self, *states, lately="no", **more):
        return self.view(rows=self.rows(*states, lately=lately), **more)["headline"]

    def test_it_says_first_whether_anything_still_comes(self):
        still = self.rows("open", "open", "made", lately="yes")
        rest = [{**r, "id": f"Q-{i}"} for i, r in enumerate(self.rows("open", "fixed", "out"))]
        self.assertEqual(self.view(rows=still + rest)["headline"], "3 of 6 problems still come: 2 are not fixed, and 1 has a fix that is not out yet.")
        self.assertEqual(self.view(rows=still[:1] + rest)["headline"], "1 of 4 problems still comes: it is not fixed.")
        self.assertEqual(self.head("new", "back", "doing", lately="yes"), "All 3 problems still come: 1 nobody has looked at yet, 1 came back after its fix, and 1 is being fixed.")
        self.assertEqual(self.head("made", lately="yes"), "The one problem still comes: its fix is not out yet.")
        self.assertEqual(self.head("open", "open", "out"), "None of 3 problems was seen in the last 3 readings, but 2 are not fixed.")
        self.assertEqual(self.head("open"), "The one problem was not seen in the last 3 readings, but it is not fixed.")
        self.assertEqual(self.head("open", "out", lately="unknown"), "None of 2 problems is known to still come, but 1 is not fixed.")
        self.assertEqual(self.view(rows=still[:1] + rest + self.rows("open", lately="unknown"))["headline"], "At least 1 of 5 problems still comes: it is not fixed.")
        self.assertEqual(self.head("fixed", "fixed"), "2 problems since 1 March, and all are fixed.")

    def test_what_was_seen_before_its_fix_went_out_does_not_still_come(self):
        gone, again = fix(again=[]), fix(again=["2027-03-09"])
        self.assertEqual(self.view(rows=[problem("WEB-3", "out", lately="yes", fix=gone)])["headline"], "The one problem is not known to still come.")
        self.assertEqual(self.view(rows=[problem("WEB-3", "out", lately="yes", fix=again)])["headline"], "The one problem still comes: it was seen after its fix went out.")

    def test_over_the_list_it_says_how_many_are_not_fixed_and_have_no_task(self):
        todo = problem("B-8", fix=fix(stands="waits", out=None))
        say = lambda *rows, **more: self.view(rows=list(rows), **more)["sum"]
        self.assertEqual(say(*self.rows("open", "new", "out", "fixed")), "2 of 4 are not fixed, and none of these has a task.")
        self.assertEqual(say(todo, problem("B-9"), problem("WEB-3", "out", fix=fix())), "2 of 3 are not fixed, 1 of them with no task.")
        self.assertEqual(say(todo, problem("WEB-3", "out", fix=fix())), "1 of 2 is not fixed.")
        self.assertEqual(say(problem("B-9")), "It is not fixed, and it has no task.")
        self.assertIsNone(say(*self.rows("out", "fixed")))
        self.assertIsNone(self.view({"stands": ["open"]})["sum"])
        self.assertIsNone(self.view(day="2027-03-10")["sum"])

    def test_a_folded_row_says_when_something_under_it_still_comes(self):
        rows = [problem("WEB-5", "made", lately="yes", fix=fix(out=None)), problem("WEB-6", "made", fix=fix(out=None)), problem("WEB-7", "doing", fix=fix(out=None)), problem("WEB-3", "out", fix=fix(again=["2027-03-07"])), problem("B-3")]
        rows.insert(0, problem("WEB-9", "made", seen=("2027-03-01", "2027-03-02", "2027-03-03"), fix=fix(out=None)))
        made = next(g for g in self.view(rows=rows)["groups"] if g["key"] == "made")
        self.assertEqual(([p["id"] for p in made["list"]], made["told"]), (["WEB-5", "WEB-9", "WEB-6"], {"ids": ["WEB-5"], "says": "still comes"}))       # it stands first and says so
        self.assertEqual({g["key"]: g["note"] for g in self.view(rows=rows)["groups"]}, {"quiet": "", "doing": "", "made": "1 still comes", "out": "1 seen again after its fix"})

    def test_when_no_record_can_be_read_it_says_so_of_all(self):
        self.assertEqual(self.head("unknown", "unknown"), "2 problems since 1 March. Whether they are fixed cannot be told.")
        self.assertEqual(self.head("unknown"), "1 problem since 1 March. Whether it is fixed cannot be told.")

    def test_nothing_broke(self):
        self.assertEqual(self.head(), "Nothing has broken since 1 March.")
        self.assertEqual(self.view(rows=[], days=[])["headline"], "Production has not been read yet.")

    def test_a_filter_and_a_day_have_their_own(self):
        self.assertEqual(self.view({"stands": ["open"]})["headline"], "3 of 6 problems match.")
        self.assertEqual(self.view({"stands": ["made"]})["headline"], "No problem matches.")
        self.assertEqual(self.view(day="2027-03-10")["headline"], "3 problems were seen on 10 March, 2 of them for the first time.")
        self.assertEqual(self.view(day="2027-03-02")["headline"], "4 problems were seen on 2 March, all for the first time.")
        self.assertEqual(self.view(day="2027-03-04")["headline"], "Nothing was seen on 4 March.")
        self.assertEqual(self.view(day="2027-03-06")["headline"], "Production was not read on 6 March.")

    def test_when_it_was_read_and_when_next(self):
        self.assertEqual(self.view()["subLine"], "Production was last read Wed 10 Mar 18:30, and next today at 18:30.")
        self.assertEqual(self.view(read={"off": True, "next": None})["subLine"], "Production was last read Wed 10 Mar 18:30.")

    def test_a_reading_that_is_missing_is_said_and_what_it_means(self):
        self.assertIsNone(self.view()["warn"])
        self.assertEqual(self.view(read={"late": True})["warn"], "Today’s reading of production is missing. What broke after Wed 10 Mar 18:30 is not here.")
        self.assertEqual(self.view(read={"failed": True})["warn"], "Production could not be read the last time it was tried. What broke after Wed 10 Mar 18:30 is not here.")
        self.assertEqual(self.view(read={"off": True, "next": None})["warn"], "The daily reading of production is switched off. What broke after Wed 10 Mar 18:30 is not here.")
        self.assertEqual(self.view(unread=["list"])["warn"], "The list of findings cannot be read, so of some it cannot be told whether they are fixed.")
        self.assertEqual(self.view(unread=["list", "fixes"])["warn"], "The list of findings and the record of what went out cannot be read, so of some it cannot be told whether they are fixed.")


class Lists(Page):
    def test_what_is_not_fixed_stands_first_and_what_still_comes_before_what_is_quiet(self):
        got = self.view()
        self.assertEqual([(g["key"], [p["id"] for p in g["list"]]) for g in got["groups"]], [("new", ["a1"]), ("coming", ["B-1", "B-2"]), ("quiet", ["B-3"]), ("out", ["WEB-3"]), ("fixed", ["WEB-4"])])

    def test_the_list_names_each_state_once(self):
        """A fix that is made and waits to go out is not "being fixed" in one place and something else in another."""
        got = self.view(rows=[problem("WEB-5", "made", fix=fix(out=None)), problem("WEB-6", "made", fix=fix(out=None)), problem("WEB-7", "doing", fix=fix(out=None))])
        self.assertEqual([(g["key"], g["name"], len(g["list"])) for g in got["groups"]], [("doing", "Being fixed", 1), ("made", "The fix is made, but not out yet", 2)])
        whole = self.view(rows=[problem(f"B-{i}", s, fix=fix() if s in ("out", "fixed", "made", "back", "doing") else None) for i, s in enumerate(("new", "back", "open", "doing", "made", "out", "fixed", "closed"))])
        self.assertEqual([g["level"] for g in whole["groups"]], ["gap", "gap", "gap", "open", "open", "open", "good", "thin"])

    def test_silence_that_proves_nothing_is_not_called_not_seen(self):
        got = self.view(rows=[problem("B-1", lately="unknown", quiet=None), problem("B-2")])
        self.assertEqual([(g["key"], g["name"], [p["id"] for p in g["list"]]) for g in got["groups"]],
                         [("quiet", "Not fixed, but not seen lately", ["B-2"]), ("dark", "Not fixed, and whether it still comes cannot be told", ["B-1"])])

    def test_every_problem_is_in_one_group(self):
        self.assertEqual(sorted(p["id"] for g in self.view()["groups"] for p in g["list"]), sorted(p["id"] for p in ROWS))
        self.assertNotIn("span", self.view())                   # the filter bar would offer hours

    def test_what_nobody_looked_at_came_back_or_still_comes_stands_open_and_the_rest_is_folded(self):
        states = [problem("a1", "new"), problem("B-2", "back"), problem("B-3", lately="yes", quiet=0), problem("B-4"), problem("B-5", lately="unknown", quiet=None), *(problem(f"WEB-{i}", s, fix=fix()) for i, s in enumerate(("doing", "made", "out", "fixed", "closed")))]
        self.assertEqual({g["key"]: g["open"] for g in self.view(rows=states)["groups"]},
                         {"new": True, "back": True, "coming": True, "quiet": False, "dark": False, "doing": False, "made": False, "out": False, "fixed": False, "closed": False})
        self.assertTrue(all(g["open"] for g in self.view({"stands": ["open"]}, rows=states)["groups"]))         # what was asked for is shown
        self.assertTrue(all(g["open"] for g in self.view({"q": "title"}, rows=states)["groups"]))
        self.assertTrue(all(g["open"] for g in self.view(day="2027-03-02", rows=states)["groups"]))
        self.assertTrue(self.view(rows=[problem("WEB-4", "fixed", fix=fix())])["groups"][0]["open"])              # alone there is nothing to choose from

    def test_what_is_no_fault_says_folded_which_checks_still_do_not_pass(self):
        def says(*noise, day=None):
            return self.view(noise=[{"name": f"n{i}", "kind": "check", "count": 1, "seen": ["2027-03-02"], "last": "2027-03-02", "failing": f} for i, f in enumerate(noise)], day=day)["quiet"]
        self.assertEqual(says(False, False), {"count": 2, "says": "2 kinds"})
        self.assertEqual(says(False, True), {"count": 2, "says": "2 kinds; 1 is a check that still does not pass"})
        self.assertEqual(says(True, True, False), {"count": 3, "says": "3 kinds; 2 are checks that still do not pass"})
        self.assertIsNone(says())
        self.assertIsNone(says(True, day="2027-03-10"))
        self.assertEqual(says(False, day="2027-03-02"), {"count": 1, "says": "1 kind"})

    def test_the_filters_combine_and_each_choice_counts_with_the_others_as_they_are(self):
        got = self.view({"stands": ["open"], "lately": ["yes"]})
        self.assertEqual([p["id"] for g in got["groups"] for p in g["list"]], ["B-1", "B-2"])
        self.assertEqual([(o["key"], o["count"], o["on"]) for o in got["facets"]["stands"]], [("new", 1, False), ("open", 2, True), ("out", 0, False), ("fixed", 0, False)])
        self.assertEqual([(o["key"], o["count"], o["on"]) for o in got["facets"]["lately"]], [("yes", 2, True), ("no", 1, False)])
        self.assertEqual(got["show"], "Show 2 problems")

    def test_the_search_wants_every_word_in_the_name_the_causes_or_what_is_written(self):
        for q, ids in (("title b-1", ["B-1"]), ("KNOWN what", ["B-1", "B-2", "B-3", "WEB-3", "WEB-4"]), ("web-3 menu", ["WEB-3"]), ("zebra", [])):
            self.assertEqual(sorted(p["id"] for g in self.view({"q": q})["groups"] for p in g["list"]), ids, q)

    def test_a_day_shows_what_was_seen_on_it(self):
        got = self.view(day="2027-03-10")
        self.assertEqual(sorted(p["id"] for g in got["groups"] for p in g["list"]), ["B-1", "B-2", "a1"])
        self.assertEqual((got["earlier"], got["later"]), ("2027-03-09", None))
        self.assertEqual((self.view(day="2027-03-06")["earlier"], self.view(day="2027-03-06")["later"]), ("2027-03-05", "2027-03-07"))
        self.assertEqual((self.view()["earlier"], self.view()["later"]), ("2027-03-10", None))


class Drawn(Page):
    def test_a_strip_has_a_place_for_every_day_also_one_with_no_reading(self):
        got = self.view()
        self.assertEqual(len(got["time"]), 10)
        one = next(p for g in got["groups"] for p in g["list"] if p["id"] == "WEB-3")
        self.assertEqual([c["is"] for c in one["strip"]], ["not", "seen", "not", "not", "not", "none", "not", "not", "not", "not"])
        self.assertEqual([i for i, c in enumerate(one["strip"]) if c["out"]], [4])

    def test_a_day_that_only_a_session_noted_is_marked_apart_and_every_fix_has_its_line(self):
        one = problem("B-1", seen=("2027-03-02",), noted=["2027-03-04", "2027-03-06"], before=[{"id": "WEB-1", "title": "x", "out": "2027-03-03"}, {"id": "WEB-2", "title": "y", "out": None}])
        strip = self.view(rows=[one])["groups"][0]["list"][0]["strip"]
        self.assertEqual([c["is"] for c in strip][:6], ["not", "seen", "not", "noted", "not", "noted"])
        self.assertEqual([i for i, c in enumerate(strip) if c["out"]], [2])

    def test_a_long_time_keeps_the_newest_four_weeks(self):
        days = [f"2027-02-{d:02}" for d in range(1, 29)] + DAYS
        self.assertEqual([self.view(days=days)["time"][i] for i in (0, -1)], ["2027-02-11", "2027-03-10"])
        self.assertEqual(self.view(days=days)["headline"][:26], "3 of 6 problems still come")

    def test_the_bars_are_the_problems_in_view_new_ones_apart(self):
        self.assertEqual([(b["day"][-2:], b["known"], b["fresh"]) for b in self.view()["bars"] if b["read"] and b["known"] + b["fresh"]], [("02", 0, 4), ("09", 1, 0), ("10", 1, 2)])
        self.assertEqual([(b["day"][-2:], b["fresh"]) for b in self.view({"stands": ["out"]})["bars"] if b["fresh"]], [("02", 1)])
        self.assertEqual([b["day"][-2:] for b in self.view()["bars"] if not b["read"]], ["06"])


class Words(Page):
    def test_is_it_fixed_in_a_sentence(self):
        self.assertEqual(self.says("a1", "new", read={"waiting": True}), "No session has looked at it yet. It is on the list that waits for the next one.")
        self.assertEqual(self.says("B-1", lately="yes", quiet=0, seen=("2027-03-10",)), "It is not fixed. It stands on the list of findings, with no task of its own. The newest reading saw it.")
        self.assertEqual(self.says("B-1"), "It is not fixed. It stands on the list of findings, with no task of its own. The last 5 readings did not see it, which does not make it fixed.")
        self.assertEqual(self.says("B-1", lately="unknown", quiet=None),
                         "It is not fixed. It stands on the list of findings, with no task of its own. Whether it still happens cannot be told: only the app’s own list of errors named it, and that list leaves out what was marked once.")
        self.assertTrue(self.says("B-1", lately="yes", quiet=None, seen=("2027-03-09",)).endswith("It was last seen on Tue 9 Mar."))
        self.assertEqual(self.says("B-1", fix=fix(stands="waits", out=None)), "It is not fixed. The task WEB-3 is to do it, and has not begun. The last 5 readings did not see it, which does not make it fixed.")
        self.assertEqual(self.says("B-1", "doing", fix=fix(stands="doing", out=None)), "The task WEB-3 is at work on it now.")
        self.assertEqual(self.says("B-1", "made", fix=fix(out=None, push="waits")), "Its fix (WEB-3) is made, but it has not gone out yet.")

    def test_a_fix_says_when_it_went_out_what_came_after_and_what_is_still_to_be_shown(self):
        self.assertEqual(self.says("WEB-3", "out", fix=fix()), "Its fix (WEB-3) went out on Fri 5 Mar. None of the 4 readings since saw it again. Its check in production is still to come.")
        self.assertEqual(self.says("WEB-3", "out", fix=fix(after=2, live="seen")), "Its fix (WEB-3) went out on Fri 5 Mar. Neither of the 2 readings since saw it again. It is called fixed after 3.")
        self.assertEqual(self.says("WEB-3", "out", fix=fix(after=0, live="seen")), "Its fix (WEB-3) went out on Fri 5 Mar. There was no reading since.")
        self.assertEqual(self.says("WEB-3", "out", fix=fix(after=0, live="seen"), seen=("2027-03-05",)), "Its fix (WEB-3) went out on Fri 5 Mar. That day’s reading still saw it, and there was none since.")
        self.assertEqual(self.says("WEB-3", "out", fix=fix(again=["2027-03-07"]), quiet=3), "Its fix (WEB-3) went out on Fri 5 Mar. It was seen once after that, on Sun 7 Mar, and not in the 3 readings since. Its check in production is still to come.")
        self.assertEqual(self.says("WEB-3", "back", fix=fix(again=["2027-03-07", "2027-03-10"]), quiet=0), "Its fix (WEB-3) went out on Fri 5 Mar, but it was seen again: 2 times since, the last on Wed 10 Mar.")
        self.assertEqual(self.says("WEB-3", "back", fix=fix(live="failed")), "Its fix (WEB-3) went out on Fri 5 Mar, but its check in production failed.")
        self.assertEqual(self.says("WEB-3", "fixed", fix=fix(live="seen")), "It is fixed. The fix (WEB-3) went out on Fri 5 Mar, was seen working in production, and none of the 4 readings since saw the fault again.")
        self.assertEqual(self.says("WEB-3", "fixed", fix=fix(live="unneeded")), "It is fixed. The fix (WEB-3) went out on Fri 5 Mar, and none of the 4 readings since saw the fault again.")
        self.assertEqual(self.says("WEB-3", "out", fix=fix(out=None, push="nothing", live="unknown")), "Its fix (WEB-3) is done, but when it went out is not on record. Whether it works in production is not on record.")
        self.assertEqual(self.says("B-4", "closed"), "It was closed on the list of findings, with no task named for it.")
        self.assertEqual(self.says("B-4", "back", lately="yes", quiet=0, seen=("2027-03-02", "2027-03-10")), "It was closed on the list of findings, but the newest reading saw it.")
        self.assertEqual(self.says("B-4", "unknown"), "What became of it cannot be told: the record of it cannot be read.")

    def test_one_that_a_failed_fix_led_to_says_so(self):
        got = self.says("B-5", before=[{"id": "WEB-3", "title": "x", "out": None}], lately="yes", quiet=0, seen=("2027-03-10",))
        self.assertTrue(got.startswith("It is not fixed. An earlier fix (WEB-3) did not hold. It stands on the list"), got)

    def test_two_fixes_that_did_not_hold_are_both_named(self):
        got = self.says("B-5", before=[{"id": i, "title": "x", "out": None} for i in ("WEB-3", "WEB-9")])
        self.assertTrue(got.startswith("It is not fixed. Two fixes (WEB-3 and WEB-9) did not hold. It stands on the list"), got)

    def test_silence_of_the_readings_is_not_the_whole_word_when_a_session_noted_it(self):
        self.assertTrue(self.says("B-1", noted=["2027-03-01", "2027-03-04"]).endswith("The last 5 readings did not see it, but a session noted it on Thu 4 Mar."))
        self.assertTrue(self.says("WEB-3", "out", fix=fix(live="seen"), noted=["2027-03-08"]).endswith("None of the 4 readings since saw it again. But a session noted it on Mon 8 Mar."))

    def test_when_it_was_seen(self):
        for args, words in ((("B-1",), "Seen in 1 reading: Tue 2 Mar"), (("B-1", "open", ("2027-03-02", "2027-03-10")), "Seen in 2 readings, the last Wed 10 Mar")):
            self.assertEqual(self.calls(["when", problem(*args), NOW])[0], words)
        self.assertEqual(self.calls(["when", problem("B-1", noted=["2027-03-04"]), NOW])[0], "Seen in 1 reading: Tue 2 Mar. A session noted it on 1 more day")
        self.assertEqual(self.calls(["when", problem("B-1", noted=["2027-03-04", "2027-03-05"]), NOW])[0], "Seen in 1 reading: Tue 2 Mar. Sessions noted it on 2 more days")


class One(Page):
    """What the opened problem says at once and in the rows of its parts (EASE-7)."""
    def one(self, *args, read=(), **more):
        return self.calls(["one", problem(*args, **more), {**READ, **dict(read)}, NOW])[0]

    def test_at_once_it_says_whether_it_is_fixed_and_what_that_rests_on(self):
        got = self.one("WEB-3", "out", fix=fix())
        self.assertEqual((got["badge"], got["title"], got["facts"]), (["running", "Fix out, not proven"], "Title of WEB-3", "WEB-3 · seen in 1 reading: Tue 2 Mar"))
        self.assertEqual((got["now"], got["next"]), ("Its fix (WEB-3) went out on Fri 5 Mar.", "None of the 4 readings since saw it again. Its check in production is still to come."))
        self.assertEqual((self.one("B-1")["badge"], self.one("WEB-4", "fixed", fix=fix(live="seen"))["badge"], self.one("B-4", "closed")["badge"]), (["failed", "Not fixed"], ["done", "Fixed"], ["", "Closed without a task"]))
        self.assertEqual(self.one("a1", "new", entry=None)["facts"], "Seen in 1 reading: Tue 2 Mar")
        self.assertEqual(self.one("B-1")["now"], "It is not fixed.")
        for state in ("new", "back", "open", "closed", "unknown"):          # together they say all of it
            for more in ({}, {"fix": fix(again=["2027-03-07"])}):
                got = self.one("B-1", state, **more)
                self.assertEqual(" ".join(filter(None, (got["now"], got["next"]))), self.says("B-1", state, **more))

    def test_each_part_says_what_is_in_it(self):
        def parts(*args, **more):
            return [(p["id"], p["name"], p["says"], p["empty"]) for p in self.one(*args, **more)["parts"]]
        self.assertEqual(parts("WEB-3", "out", fix=fix()), [("fix", "Its fix", "Title of WEB-3", False), ("found", "What a session found", "In its own words", False), ("raised", "What raised it", "Errors in the log of “menu”", False)])
        self.assertEqual(parts("B-1")[0], ("fix", "It has no task yet", "How to have it done", False))
        self.assertEqual(parts("B-1", before=[{"id": "WEB-3", "title": "x", "out": None}])[0], ("fix", "It has no task yet", "How to have it done, and the fix that did not hold", False))
        self.assertEqual(parts("B-1", "back", fix=fix(again=["2027-03-07"]), before=[{"id": i, "title": "x", "out": None} for i in ("WEB-1", "WEB-2")])[0], ("fix", "Its fix", "Title of WEB-3, and the fixes that did not hold", False))
        self.assertEqual(parts("a1", "new", entry=None)[:2], [("fix", "Its fix", "None yet", True), ("found", "What a session found", "Nothing yet", True)])
        self.assertEqual(parts("B-4", "closed")[0], ("fix", "Its fix", "No task is named for it", True))
        self.assertEqual(parts("B-1", entry={"title": None, "what": None, "notes": ["n"], "newest": {"day": "2027-03-08", "text": "Still slow."}})[1], ("found", "What a session wrote", "Last on 8 Mar", False))
        three = [{"name": f"c{i}", "kind": "log", "count": 1, "days": 1, "last": "2027-03-02"} for i in range(3)]
        self.assertEqual(parts("B-1", causes=three)[2][2], "3 different ones")

    def test_a_search_says_where_it_found_what_the_row_does_not_show(self):
        def hit(q, **more):
            return self.calls(["hit", problem("B-1", **more), q])[0]
        self.assertIsNone(hit(""))
        self.assertIsNone(hit("title b-1"))
        self.assertEqual(hit("menu"), "Errors in the log of “menu”")
        self.assertEqual(hit("title menu"), "Errors in the log of “menu”")          # the word that the row does not show
        self.assertIsNone(hit("title", entry={"title": None, "what": "a title of its own", "notes": []}))
        self.assertEqual(hit("known title"), "What is known.")
        self.assertEqual(hit("stops", entry={"title": None, "what": "one two three four five six seven stops here and there and then again it goes", "notes": []}), "…three four five six seven stops here and there and then again…")


if __name__ == "__main__":
    unittest.main()
