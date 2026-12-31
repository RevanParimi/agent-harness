"""What the Track record page says (SCR-14): ui/web/recordlogic.js, run in node. Invented figures only."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_ui_estimate_page import RUN  # noqa: E402

LOGIC = Path(__file__).resolve().parents[1] / "ui" / "web" / "recordlogic.js"
MADE, FIRST, LAST = "2027-03-01T04:00:00Z", "2027-03-02T04:00:00Z", "2027-03-02T09:00:00Z"
SHARE = {"plan": .1, "build": .6, "fix": .3}


def span(mid, low=.5, up=2.4):
    return {"low": None if low is None else mid * low, "mid": mid, "up": None if up is None else mid * up}


def story(ident, used=None, mid=4.0, hours=None, stands=None, size=3, lane="light", jobs=None, low=.5, up=2.4, method="new", use=None, **more):
    """`used` units (and hours, else half of them) against a middle of `mid` units and half as many hours."""
    hours = used / 2 if hours is None and used is not None else hours
    return {"id": ident, "title": f"The work of {ident}", "stands": stands or ("waits" if used is None else "judged"), "where": "state", "size": size, "lane": lane,
            "estimate": {"made_at": MADE, "known": 185, "method": method, "use": use, "ten": {}, "units": span(mid, low, up), "hours": span(mid / 2, low, up), "jobs": {k: {"units": mid * v, "hours": mid / 2 * v} for k, v in SHARE.items()}}, "again": [],
            "used": None if used is None else {"units": used, "hours": hours, "jobs": {k: {"units": v, "hours": v / 2} for k, v in (jobs or {k: used * v for k, v in SHARE.items()}).items()}},
            "first": None if used is None else FIRST, "last": None if used is None else LAST, "closed_at": None if used is None else LAST, **more}


def past(of=10, measure="units", **more):
    return {"of": of, "measure": measure, "runs": 135, "separate": 14, "under": 1, "widest": 1.66, "verdict": "failed", "stories": 180, "at": "2027-03-09T20:00:00Z", "used": [.42, .6, .79, 1.1, 1.46], "places": [-.3, .2, .5, 1.2, 1.9], **more}


WIDE = {"narrow": 1.53, "wide": 1.56, "mid": 32, "up": 50}
CLOSE = {"narrow": 1.3, "wide": 1.4, "mid": 30, "up": 42}
PASSED = {"tens": 12, "tens_under": 11, "widest": 1.4, "holds": True, "narrow": True, "passed": True}


def data(*stories, line=None, **more):
    judged = [s for s in stories if s["stands"] == "judged"]
    of = lambda m: {"cases": len(judged), "under": sum(s["used"][m] <= (s["estimate"][m]["up"] or 1e9) for s in judged), "tens": 0, "tens_under": 0, "lost": 0, "ten": WIDE if stories else None,  # noqa: E731
                    **(line or {}).get(m, {})}
    return {"now": "2027-03-11T04:00:00Z", "seen": "x", "filled_at": "2027-03-11T03:30:00Z", "collected_at": "2027-03-11T03:00:00Z", "cases": 10, "ten": 10, "method": "new", "use": None, "under": .9, "width": 1.5,
            "kept": len(stories), "stories": list(stories), "line": {m: of(m) for m in ("units", "hours")}, "past": [past(), past(20, separate=5, verdict="too few to say"), past(measure="hours")], **more}


SIX = [story("WEB-1", 1.0), story("WEB-2", 4.8), story("WEB-3", 2.4), story("WEB-4", 12.0), story("WEB-5", 3.0), story("WEB-6", 4.0)]


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Page(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.node = subprocess.Popen(["node", "-e", RUN, str(LOGIC)], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

    @classmethod
    def tearDownClass(cls):
        cls.node.communicate(timeout=10)

    def call(self, name, *args):
        self.node.stdin.write(json.dumps([name, *args]) + "\n")
        self.node.stdin.flush()
        out = json.loads(self.node.stdout.readline())
        self.assertNotIn("error", out)
        return out["got"]

    def view(self, *stories, chosen=None, what="units", **more):
        return self.call("view", data(*stories, **more), chosen or {}, what)


class Headline(Page):
    def test_nothing_kept(self):
        got = self.view(past=[])
        self.assertEqual((got["headline"], got["subLine"]), ("No estimate has been kept yet.", "Each task that waits gets one before its work begins."))

    def test_kept_but_none_judged(self):
        got = self.view(story("WEB-1"), story("WEB-2"), story("WEB-3", stands="gone"))
        self.assertEqual(got["headline"], "Not yet: even ten tasks together have too wide a range to rely on.")
        self.assertEqual(got["subLine"], "3 tasks have an estimate, and none can be judged yet. From the log as of 11 March, 08:30. 1 of them has finished or left its list since.")
        close = {"units": {"ten": CLOSE}}                     # ranges narrow enough: then it is only too early
        self.assertEqual(self.view(story("WEB-1"), story("WEB-2"), line=close)["headline"], "Too early to say: 2 tasks have an estimate, and none can be judged yet.")
        self.assertIn("1 task has an estimate, and it cannot be judged yet", self.view(story("WEB-1"), line=close)["headline"])

    def test_too_few(self):
        got = self.view(*SIX, story("WEB-7"))                       # four more cannot make it pass, so that comes first
        self.assertEqual(got["headline"], "Not yet: even ten tasks together have too wide a range to rely on.")
        self.assertTrue(got["subLine"].startswith("6 tasks are judged; the test takes at least 100. So far 3 used less than estimated, 2 more and 1 the same, by working time as well. Together they used 27 units, 1.1 times the 24 estimated. From the log"), got["subLine"])
        self.assertIn("1 task is judged; the test takes at least 100.", self.view(*SIX[:1])["subLine"])
        close = {"units": {"ten": CLOSE}}
        got = self.view(*SIX, story("WEB-7"), line=close)
        self.assertEqual(got["headline"], "Too few to say: 6 tasks are judged; the test takes at least 100. So far 3 used less than estimated, 2 more and 1 the same.")
        self.assertEqual(got["subLine"], "Together they used 27 units, 1.1 times the 24 estimated. From the log as of 11 March, 08:30.")
        self.assertTrue(self.view(*SIX[:1], line=close)["headline"].startswith("Too few to say: 1 task is judged; the test takes at least 100. So far it used less than estimated."))
        self.assertTrue(self.view(story("A-1", 1), story("A-2", 1), line=close)["headline"].endswith("So far both used less than estimated."))
        self.assertTrue(self.view(*(story(f"A-{i}", 9) for i in range(3)), line=close)["headline"].endswith("So far all 3 used more than estimated."))

    def test_the_hours_together(self):
        self.assertTrue(self.view(*SIX, what="hours")["subLine"].startswith("6 tasks are judged; the test takes at least 100. So far 3 took less than estimated, 2 more and 1 the same, by units as well. Together they took 14 hours, 1.1 times the 12 hours estimated. From the log"))
        # where the two measures differ, the other one is behind the switch
        mixed = self.view(*SIX[:5], story("WEB-6", 4.0, hours=1.0))["subLine"]
        self.assertIn("2 more and 1 the same. Together", mixed)
        self.assertNotIn("orking time", mixed)

    def verdict(self, what="units", **line):
        return self.view(*SIX, what=what, line={what: {**PASSED, **line}})["headline"]

    def test_more_than_ten_judged_stories_are_still_no_test(self):
        """Ten was the number of tasks once; now it is the number of groups of ten."""
        many = [story(f"WEB-{i}", 3) for i in range(15)]
        self.assertTrue(self.view(*many)["subLine"].startswith("15 tasks are judged; the test takes at least 100. So far all 15 used less"))
        # two groups hold estimates that kept no range for ten: ten more groups are needed beside them
        self.assertTrue(self.view(*many, line={"units": {"lost": 2}})["subLine"].startswith("15 tasks are judged; the test takes at least 120."))
        self.assertTrue(self.view(*many, line={"units": {"lost": 2, "ten": CLOSE}})["headline"].startswith("Too few to say: 15 tasks are judged; the test takes at least 120. So far"))

    def test_a_hundred_judged_of_which_some_groups_have_no_range(self):
        many = [story(f"WEB-{i}", 3) for i in range(103)]
        self.assertTrue(self.view(*many, line={"units": {"tens": 8, "tens_under": 8}})["subLine"].startswith("8 of the 10 groups of ten tasks that the test takes are full. So far"))
        self.assertTrue(self.view(*many, line={"units": {"tens": 8, "tens_under": 8, "ten": CLOSE}})["headline"].startswith("Too few to say: 8 of the 10 groups of ten tasks that the test takes are full. So far all 103 used less"))

    def test_enough_and_it_fails_by_its_width(self):
        self.assertEqual(self.verdict(widest=1.55, narrow=False, passed=False), "Not yet: 11 of 12 groups of ten tasks stayed within their upper end, but that end is up to 1.55 times the middle.")

    def test_enough_and_too_many_went_past(self):
        self.assertEqual(self.verdict(tens_under=9, holds=False, passed=False), "No: 3 of 12 groups of ten tasks used more than the upper end of their estimate. The line is 1 in 10.")
        self.assertEqual(self.verdict("hours", tens_under=9, holds=False, passed=False), "No: 3 of 12 groups of ten tasks took longer than the upper end of their estimate. The line is 1 in 10.")

    def test_enough_and_it_passes(self):
        self.assertEqual(self.verdict(), "Yes: 11 of 12 groups of ten tasks stayed within their upper end, and that end is at most 1.40 times the middle.")

    def test_with_a_filter_it_speaks_only_of_what_is_chosen(self):
        mixed = [*SIX, story("WEB-7", size=5), story("WEB-8", 1, size=5), story("WEB-9", 1, size=5, lane="decision")]
        self.assertEqual(self.view(*mixed, chosen={"points": ["5"]})["headline"], "Among these 2 judged tasks, both used less than estimated.")
        self.assertEqual(self.view(*mixed, chosen={"q": "web-9"})["headline"], "WEB-9 used 1.0 unit, 25% of the estimate.")
        self.assertEqual(self.view(*mixed, chosen={"q": "web-7"})["headline"], "WEB-7 is estimated at 4.0 units and cannot be judged yet.")
        self.assertEqual(self.view(*mixed, chosen={"q": "zzz"})["headline"], "Nothing matches. Loosen a filter to see the tasks again.")
        self.assertEqual(self.view(story("A-1"), story("A-2"), story("B-1", 3), chosen={"q": "a-"})["headline"], "None of these 2 tasks can be judged yet.")


class List(Page):
    def test_the_farthest_off_first_whether_more_or_less(self):
        got = self.view(*SIX)
        self.assertEqual([(s["id"], round(s["ratio"], 2)) for s in got["list"]], [("WEB-1", .25), ("WEB-4", 3.0), ("WEB-3", .6), ("WEB-5", .75), ("WEB-2", 1.2), ("WEB-6", 1.0)])
        self.assertEqual([s["landed"] for s in got["list"]], ["under", "over", "inside", "inside", "inside", "inside"])

    def test_where_they_landed_is_a_row_each_the_misses_first(self):
        got = self.view(*SIX)
        self.assertEqual(got["tally"], {"all": 6, "over": 1, "inside": 4, "under": 1})
        self.assertEqual([(g["name"], g["says"], len(g["list"])) for g in got["lands"]], [("Above their range", "3.0 times the estimate", 1), ("Below their range", "25% of the estimate", 1), ("Inside their range", "from 60% to 1.2 times the estimate", 4)])
        self.assertEqual([[s["id"] for s in g["list"]] for g in got["lands"][:2]], [["WEB-4"], ["WEB-1"]])
        self.assertEqual(got["tallyLine"], "4 of 6 landed inside their range, 1 above, 1 below.")

    def test_several_misses_say_how_far_the_farthest_went(self):
        got = self.view(story("A-1", 12), story("A-2", 16), story("A-3", 1), story("A-4", .4))["lands"]
        self.assertEqual([g["says"] for g in got], ["up to 4.0 times the estimate", "down to 10% of the estimate"])

    def test_one_without_a_range_has_a_row_of_its_own(self):
        got = self.view(story("A-1", 9, low=None, up=None), story("A-2", 3))["lands"]
        self.assertEqual([(g["key"], len(g["list"])) for g in got], [("inside", 1), ("none", 1)])

    def test_every_judged_one_has_a_dot_at_its_place_and_none_covers_another(self):
        v = self.view(*[story(f"A-{i}", 2 + i / 10) for i in range(40)], story("B-1", 80), story("C-1", .4))
        got = self.call("cloudOf", v["list"], v["top"], .03)
        self.assertEqual(len(got["dots"]), 42)
        self.assertEqual(sum(d["out"] for d in got["dots"]), 2)
        by = {s["id"]: s for s in v["list"]}
        for d in got["dots"]:
            self.assertAlmostEqual(d["at"], min(1, by[d["id"]]["ratio"] / v["top"]))
            self.assertEqual(d["out"], by[d["id"]]["landed"] in ("over", "under"))
        self.assertEqual([d["id"] for d in got["dots"] if d["beyond"]], ["B-1"])
        self.assertRegex(got["far"], r"^up to \d+ times$")
        self.assertEqual(self.call("cloudOf", v["list"][:0], v["top"], .03)["far"], "")
        for lane in range(got["lanes"]):
            at = sorted(d["at"] for d in got["dots"] if d["lane"] == lane)
            self.assertTrue(at and all(b - a >= .03 - 1e-9 for a, b in zip(at, at[1:])))

    def test_estimates_of_an_earlier_method_are_said_on_the_folded_row(self):
        self.assertEqual(self.view(story("A-1", 4, method="old"), story("A-2", 4))["counted"], "1 of these 2 was estimated by an earlier method")
        self.assertEqual(self.view(story("A-1", 4))["counted"], "What an estimate, a unit and an hour are here")

    def test_the_ends_of_a_range_belong_to_it(self):
        got = self.view(story("A-1", 9.6), story("A-2", 2.0))
        self.assertEqual({s["landed"] for s in got["list"]}, {"inside"})

    def test_an_estimate_with_no_range_is_judged_by_its_middle_only(self):
        got = self.view(story("A-1", 9, low=None, up=None), story("A-2", 3))
        self.assertEqual([s["landed"] for s in got["list"]], [None, "inside"])
        self.assertEqual((got["tally"]["inside"], got["tallyLine"]), (1, "1 of 1 landed inside its range."))

    def test_the_figures_in_words(self):
        by = {s["id"]: s for s in self.view(*SIX)["list"]}
        self.assertEqual((by["WEB-1"]["big"], by["WEB-1"]["off"]), ("1.0 unit", "25% of the 4.0 estimated"))
        self.assertEqual((by["WEB-4"]["big"], by["WEB-4"]["off"]), ("12 units", "3.0 times the 4.0 estimated"))
        self.assertEqual(by["WEB-6"]["off"], "as estimated")
        hours = {s["id"]: s for s in self.view(*SIX, what="hours")["list"]}
        self.assertEqual((hours["WEB-1"]["big"], hours["WEB-1"]["off"]), ("30 min", "25% of the 2.0 h estimated"))

    def test_why_names_the_job_that_lies_farthest_from_what_was_expected(self):
        got = self.view(story("A-1", 12, jobs={"plan": .4, "build": 2.4, "fix": 9.2}), story("A-2", 1.0, jobs={"plan": .4, "build": .6}), story("A-3", 4.0), story("A-4", 9, jobs={"build": 2.4, "review": 6.6}))
        by = {s["id"]: s["why"] for s in got["list"]}
        self.assertEqual(by, {"A-1": "Above its range. Fixing took 9.2 units, 1.2 expected.", "A-2": "Below its range. Building took 0.6 units, 2.4 expected.", "A-3": "",
                              "A-4": "Reviewing took 6.6 units, none expected."})
        none = self.view(story("A-1", 1.6, jobs={"plan": .4, "build": 1.2}, mid=2.0))["list"][0]
        self.assertEqual(none["why"], "No fixing, 0.6 units expected.")

    def test_a_little_is_not_nothing(self):
        got = self.view(story("A-1", .4, jobs={"build": .02}))["list"][0]
        self.assertEqual(got["why"], "Below its range. Building took under 0.1 units, 2.4 expected.")

    def test_the_scale_holds_every_range_and_a_far_one_stands_at_its_edge(self):
        got = self.view(*SIX)
        self.assertAlmostEqual(got["top"], 3.0 * 1.06)
        far = self.view(*SIX, story("WEB-7", 80))
        self.assertAlmostEqual(far["top"], 3.0 * 1.06)
        self.assertEqual([s["id"] for s in far["list"] if s["beyond"]], ["WEB-7"])
        self.assertAlmostEqual(self.view(story("A-1", 3))["top"], 2.4 * 1.06)

    def test_a_filter_does_not_move_the_scale(self):
        self.assertEqual(self.view(*SIX, chosen={"q": "web-1"})["top"], self.view(*SIX)["top"])

    def test_choices_with_counts(self):
        got = self.view(*SIX, story("WEB-7", size=5, lane=None), story("WEB-8", size=None), chosen={"points": ["5"]})
        self.assertEqual([(o["key"], o["name"], o["count"], o["on"]) for o in got["facets"]["points"]], [("3", "3 points", 6, False), ("5", "5 points", 1, True)])
        self.assertEqual([(o["key"], o["count"]) for o in got["facets"]["lane"]], [("light", 0), ("unknown", 1)])
        self.assertEqual((got["filtered"], got["show"]), (True, "Show 1 task"))


class Line(Page):
    def lines(self, n, what="units", **line):
        got = self.view(*(story(f"WEB-{i}", 3) for i in range(n)), what=what, line={what: line})["test"]
        return got["says"], [(x["state"], x["text"]) for x in got["lines"]]

    def test_what_it_has_to_pass_before_there_are_enough(self):
        got = self.view(*SIX)["test"]
        self.assertEqual(got["says"], "It cannot pass as it is: its ranges are too wide.")
        self.assertEqual([(x["state"], x["head"], x["text"]) for x in got["lines"]], [
            ("open", "At least 9 in 10 groups of ten tasks stay within their upper end", "No group is full yet: 6 tasks are judged, and it takes 10 groups of ten."),
            ("not", "The upper end of a group is at most 1.5 times its middle", "It is 1.53 to 1.56 times: ten tasks estimated at 32 units may reach 50, where 48 is the most allowed.")])
        self.assertEqual(self.lines(6, "hours", ten={"narrow": 1.6, "wide": 1.6, "mid": 13, "up": 20.8})[1][1][1], "It is 1.60 times: ten tasks estimated at 13 h may reach 21 h, where 20 h is the most allowed.")

    def test_groups_that_can_never_count_are_explained(self):
        why = " estimates made before a range for ten was kept."
        self.assertEqual(self.lines(15, lost=2)[1][0], ("open", "No group counts yet: 15 tasks are judged, and it takes 10 groups of ten. At least 2 groups cannot count, as they hold" + why))
        self.assertEqual(self.lines(34, tens=2, tens_under=1, lost=1)[1][0], ("open", "1 of 2 so far, and it takes 10 groups of ten. At least 1 group cannot count, as it holds" + why))
        self.assertEqual(self.lines(34, tens=3, tens_under=2)[1][0], ("open", "2 of 3 so far, and it takes 10 groups of ten."))

    def test_with_none_judged(self):
        got = self.view(story("A-1"))["test"]["lines"][0]
        self.assertEqual((got["state"], got["text"]), ("open", "No group is full yet: no task is judged, and it takes 10 groups of ten."))

    def test_the_width_is_only_called_too_wide_when_every_estimate_is(self):
        self.assertEqual(self.lines(6, ten={"narrow": 1.4, "wide": 1.6, "mid": 30, "up": 48}), ("Too few to say yet.", [("open", "No group is full yet: 6 tasks are judged, and it takes 10 groups of ten."),
                         ("open", "It is 1.40 to 1.60 times: ten tasks estimated at 30 units may reach 48, where 45 is the most allowed.")]))
        self.assertEqual(self.lines(6, ten=CLOSE)[1][1], ("met", "It is 1.30 to 1.40 times."))
        self.assertEqual(self.lines(6, ten=None)[1][1], ("open", "No estimate has a range for ten yet."))
        self.assertEqual(self.lines(6, ten={"narrow": 1.5, "wide": 1.5, "mid": 30, "up": 45})[1][1][0], "met")

    def test_with_enough(self):
        self.assertEqual(self.lines(3, **PASSED), ("It passes.", [("met", "11 of 12 did."), ("met", "It is up to 1.40 times.")]))
        self.assertEqual(self.lines(3, **{**PASSED, "widest": 1.55, "narrow": False, "passed": False}), ("It fails: its ranges are too wide.", [("met", "11 of 12 did."), ("not", "It is up to 1.55 times.")]))
        both = {**PASSED, "tens_under": 5, "holds": False, "widest": 1.55, "narrow": False, "passed": False}
        self.assertEqual(self.lines(3, **both)[0], "It fails: too many went past the upper end, and its ranges are too wide.")
        self.assertEqual(self.lines(3, **{**both, "widest": 1.4, "narrow": True})[0], "It fails: too many went past the upper end.")

    def test_it_is_of_all_stories_whatever_the_filter(self):
        self.assertEqual(self.view(*SIX, chosen={"q": "web-1"})["test"], self.view(*SIX)["test"])


class Past(Page):
    def test_what_it_did_on_past_stories(self):
        got = self.view(*SIX)["past"]
        self.assertEqual([(p["name"], p["typical"]) for p in got["rows"]], [("Runs of 10 tasks", "79% of the middle"), ("Runs of 20 tasks", "79% of the middle")])
        self.assertEqual(got["rows"][0]["text"], "None passed its upper end, 20% came out below the lower one. The upper end was up to 1.7 times the middle. 14 of the 135 runs are fully separate; the others share tasks.")
        self.assertTrue(got["rows"][1]["text"].startswith("Too few separate runs to say.") and "Only 5 of the 135 runs" in got["rows"][1]["text"])
        self.assertEqual(got["says"], "It failed there too: the ranges are too wide, and most runs used less than estimated.")
        level = self.view(*SIX, past=[past(used=[.5, .97, 1, 1.01, 1.4])])["past"]
        self.assertEqual(level["says"], "It failed there too: the ranges are too wide.")
        self.assertEqual(self.view(*SIX)["past"]["tried"], "Tried on 10 March, on 180 finished tasks.")
        self.assertTrue(got["from"] < -.3 and got["to"] > 2)             # every run and both ends are on the scale

    def test_some_past_the_end(self):
        got = self.view(*SIX, past=[past(under=.8, widest=1.4)])["past"]
        self.assertEqual(got["says"], "It failed there: the real use was too often higher.")
        self.assertTrue(got["rows"][0]["text"].startswith("20% passed their upper end, 20% came out below the lower one. The upper end was up to 1.4 times the middle."))

    def test_only_a_test_that_failed_gives_the_reason(self):
        """The runs of 20 went past their end more often, but are too few to say: the runs of 10 failed by their width."""
        rows = [past(under=.968, widest=2.2), past(20, under=.8, widest=1.7, separate=6, verdict="too few to say")]
        self.assertTrue(self.view(*SIX, past=rows)["past"]["says"].startswith("It failed there too: the ranges are too wide"))

    def test_passed_or_never_tried(self):
        self.assertEqual(self.view(*SIX, past=[past(verdict="passed", widest=1.4)])["past"]["says"], "It passed there.")
        self.assertEqual(self.view(*SIX, past=[past(verdict="too few to say")])["past"]["says"], "Too few past runs to say.")
        self.assertIsNone(self.view(*SIX, past=[])["past"])
        self.assertIsNone(self.view(*SIX, past=[past()], what="hours")["past"])


class Open(Page):
    def test_what_waits_does_not_claim_that_its_estimate_cannot_be_replaced(self):
        got = self.view(story("A-1"))["open"][0]
        self.assertEqual((got["key"], got["text"]), ("waits", "Judged once it is finished, by the last estimate made before its work began."))

    def test_estimates_of_an_earlier_method_are_named_as_such(self):
        old = {"method": "old", "use": "size"}
        three, five, one, new = story("A-1", 3, mid=3.5, **old), story("A-2", 3, mid=2.7, size=5, **old), story("A-3", 3, mid=1.3, size=1, **old), story("A-4", 3, mid=2.6)
        self.assertEqual(self.view(three, five, one, new)["older"], "3 of these 4 were estimated by an earlier method. It let points count and could put a larger task lower: 3 points at 3.5 units, 5 points at 2.7 units. That is repaired.")
        self.assertEqual(self.view(three, five, what="hours")["older"], "Both were estimated by an earlier method. It let points count and could put a larger task lower: 3 points at 1.8 h, 5 points at 1.4 h. That is repaired.")
        two = story("A-7", 3, mid=3.0, size=2, **old)                    # 2 points lie above 5 as well: the size put highest is told of
        self.assertIn("lower: 3 points at 3.5 units, 5 points at 2.7 units. That", self.view(two, three, five)["older"])
        self.assertEqual(self.view(three, new)["older"], "1 of these 2 was estimated by an earlier method.")
        self.assertEqual(self.view(three, new, chosen={"q": "a-1"})["older"], "It was estimated by an earlier method.")
        self.assertEqual(self.view(three, one, story("A-5", 3, **old))["older"], "All 3 were estimated by an earlier method.")
        self.assertIsNone(self.view(new, story("A-6", stands="waits", **old))["older"])          # only what stands in the list of the judged

    def test_a_smaller_story_put_higher_without_points_is_no_fault_of_points(self):
        plain = {"method": "old", "use": None}
        self.assertEqual(self.view(story("A-1", 3, mid=3.5, **plain), story("A-2", 3, mid=2.7, size=5, **plain))["older"], "Both were estimated by an earlier method.")

    def test_stories_of_every_size_with_the_same_estimate_are_explained(self):
        waits = [story("A-1"), story("A-2", size=8)]
        self.assertEqual(self.view(*waits)["same"], "Every task counts the same for now, whatever its points: only the day of the estimate makes a difference.")
        old = {"method": "old", "use": "size", "stands": "begun"}
        self.assertTrue(self.view(*waits, story("A-3", **old))["same"].endswith(" 1 of these was estimated by an earlier method, in which points counted."))
        self.assertTrue(self.view(*waits, story("A-3", **old), story("A-4", **old), story("A-5", 3, method="old"))["same"].endswith(" 2 of these were estimated by an earlier method, in which points counted."))
        self.assertTrue(self.view(*waits, story("A-3", method="old", stands="begun"))["same"].endswith("makes a difference."))       # one in which points did not count either
        self.assertIsNone(self.view(*waits, use="size")["same"])
        self.assertIsNone(self.view(story("A-1"), story("A-2"))["same"])
        self.assertIsNone(self.view(story("A-1"), story("A-2", size=8, method="old", use="size"))["same"])

    def test_the_filters_button_leads_to_what_is_drawn(self):
        rest = [*SIX, story("A-1", size=8)]
        self.assertEqual([self.view(*rest, chosen=c)["to"] for c in ({}, {"points": ["8"]}, {"q": "zzz"})], ["#tr-list", "#tr-open", None])

    def test_what_is_not_judged_is_grouped_with_its_reason(self):
        rest = [story("A-1"), story("A-2", stands="begun"), story("A-3", stands="gone"), story("A-4", 3, stands="late"), story("A-5", 3, stands="partly"), story("A-6", 3, stands="reopened"), story("A-7", stands="unknown")]
        got = self.view(*SIX, *rest)["open"]
        self.assertEqual([(g["key"], [s["id"] for s in g["stories"]]) for g in got], [("gone", ["A-3"]), ("begun", ["A-2"]), ("reopened", ["A-6"]), ("waits", ["A-1"]), ("late", ["A-4"]), ("partly", ["A-5"]), ("unknown", ["A-7"])])
        self.assertTrue(all(g["name"] and g["text"] for g in got))
        # one never judged has a use too, and is in no figure of the judged
        whole = self.view(*SIX, *rest)
        self.assertEqual((whole["tally"], whole["top"], whole["subLine"].split(". From")[0]), (self.view(*SIX)["tally"], self.view(*SIX)["top"], "6 tasks are judged; the test takes at least 100. So far 3 used less than estimated, 2 more and 1 the same, by working time as well. Together they used 27 units, 1.1 times the 24 estimated"))

    def test_each_has_its_estimate(self):
        one = self.view(story("A-1", title="A `blue` menu"))["open"][0]["stories"][0]
        self.assertEqual((one["name"], one["sub"], one["big"], one["range"]), ("A blue menu", "A-1 · 3 points", "4.0 units", "2.0 to 9.6"))
        self.assertEqual(self.view(story("A-1", title=None, size=None))["open"][0]["stories"][0]["sub"], "no size")
        self.assertEqual(self.view(story("A-1", low=None, up=None))["open"][0]["stories"][0]["range"], "no range")


class One(Page):
    def one(self, s, what="units", ident=None):
        return self.call("one", data(s), ident or s["id"], what)

    def test_a_judged_story(self):
        got = self.one(story("WEB-1", 1.0, jobs={"plan": .4, "build": .6}))
        self.assertEqual((got["state"], got["said"]), ("Judged", "It used 1.0 unit, 25% of the 4.0 estimated. That is below its range."))
        self.assertEqual([(m["what"], m["used"], m["estimate"], m["range"]) for m in got["measures"]], [("units", "1.0 unit", "4.0 units", "2.0 to 9.6 units"), ("hours", "30 minutes", "2.0 hours", "1.0 to 4.8 hours")])
        self.assertEqual([(j["job"], round(j["used"], 2), round(j["expected"], 2)) for j in got["jobs"]], [("plan", .4, .4), ("build", .6, 2.4), ("fix", 0, 1.2)])
        self.assertEqual(got["when"], "Estimated on 1 March, 09:30, from 185 finished tasks. Its work began on 2 March, 09:30 and ended on 2 March, 14:30.")

    def test_the_hours_are_chosen(self):
        self.assertEqual(self.one(story("WEB-1", 1.0), "hours")["said"], "It took 30 minutes, 25% of the 2.0 hours estimated. That is below its range.")
        self.assertEqual(self.one(story("WEB-1", 4.0))["said"], "It used 4.0 units, as estimated. That is inside its range.")

    def test_one_that_is_not_judged_says_why(self):
        got = self.one(story("WEB-1"))
        self.assertEqual((got["state"], got["said"]), ("Waiting to begin", "It is estimated at 4.0 units, likely 2.0 to 9.6."))
        self.assertIsNone(got["measures"][0]["used"])
        self.assertEqual(got["when"], "Estimated on 1 March, 09:30, from 185 finished tasks.")
        got = self.one(story("WEB-1", 3, stands="late"))
        self.assertEqual((got["state"], got["said"]), ("Not judged", "It used 3.0 units; the estimate said 4.0 units. The estimate was made after the work had begun, so it proves nothing."))

    def test_estimates_made_before_it(self):
        got = self.one(story("WEB-1", again=[{"made_at": "2027-02-20T04:00:00Z", "size": 8, "units": span(6), "hours": span(3)}]))
        self.assertEqual(got["again"], ["20 February, 09:30: 6.0 units, sized 8 points"])

    def test_a_story_not_here(self):
        self.assertIsNone(self.one(story("WEB-1"), ident="NO-1"))


if __name__ == "__main__":
    unittest.main()
