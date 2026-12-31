"""What the Estimate page says (SCR-12): ui/web/estimatelogic.js, run in node. Invented figures only."""
from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

LOGIC = Path(__file__).resolve().parents[1] / "ui" / "web" / "estimatelogic.js"
RUN = ("const L = require(process.argv[1]);"
       "require('readline').createInterface({ input: process.stdin }).on('line', line => { let out; try {"
       "const [name, ...args] = JSON.parse(line), got = L[name](...args); out = { got: got === undefined ? null : got }; } catch (error) { out = { error: String(error.stack) }; }"
       "process.stdout.write(JSON.stringify(out) + '\\n'); })")
OPUS, SONNET, HAIKU, OLD = "claude-opus-5-6", "claude-sonnet-5-6", "claude-haiku-5-5", "claude-opus-5-5"


def waits(ident, size=3, where="state", **more):
    return {"id": ident, "title": f"The work of {ident}", "where": where, "size": size, "lane": "light", "begun": False, **more}


def queue(**more):
    return {"now": "2027-03-11T04:00:00Z", "seen": "x", "filled_at": "2027-03-11T03:30:00Z", "collected_at": "2027-03-11T03:00:00Z", "known": 185, "typical": {"units": 3.5, "hours": 1.1},
            "queue": [waits("WEB-1"), waits("WEB-2", 1), waits("WEB-3", 5), waits("SCR-1", None, "lane2"), waits("SCR-2", 2, "lane2")], "missing": [], "models": [OPUS, SONNET],
            "split": {"model": OPUS, "repos": ["app", "harness"], "units": .008, "seconds": 11, "cases": 14}, **more}


def span(low, mid, up):
    return {"low": low, "mid": mid, "up": up}


def job(name, units, hours, model=None, past=None, stories=100, cases=None, measured=True):
    return {"job": name, "model": model, "units": units if measured else None, "hours": hours if measured else None, "past_units": units, "past_hours": hours, "past_stories": stories,
            "past_models": past or {OPUS: 1.0}, "cases": cases}


PROOF = {"lane": {"cases": 12, "with": .5, "plain": .43}, "size": {"cases": 14, "with": .3, "plain": .43, "ordered": True}}


def estimate(count=5, **more):
    total = {"units": span(8.2, 15.04, 28), "hours": span(4, 9.4, 17)}
    return {"ids": ["WEB-1", "WEB-2", "WEB-3", "SCR-1", "SCR-2"][:count], "gone": [], "count": count, "known": 185, "use": "size", "thin": [], "chosen": "size", "proof": PROOF, "notes": [], "range": {"units": {"runs": 168, "separate": 34}, "hours": {"runs": 168, "separate": 34}},
            "total": total, "past_total": total, "planned": None,
            "tested": [{"of": 10, "measure": "units", "runs": 135, "separate": 14, "under": 1, "widest": 1.66, "verdict": "failed", "stories": 180, "at": "2027-03-09T20:00:00Z"},
                       {"of": 20, "measure": "units", "runs": 96, "separate": 5, "under": 1, "widest": 1.82, "verdict": "too few to say"},
                       {"of": 10, "measure": "hours", "runs": 135, "separate": 14, "under": 1, "widest": 2.485, "verdict": "failed"}],
            "jobs": [job("plan", 3, .4), job("build", 7, 5, past={OPUS: .56, OLD: .12, SONNET: .32}), job("fix", 4, 3)], "shared": {"units": 1.04, "hours": 1, "chats": .17, "bench": .17},
            "not_measured": [], "compared": False, "same_as": [], "priced": True, "dollars": span(28, 52.4, 97), "past_dollars": span(28, 52.4, 97), "no_price": [], **more}


def unmeasured(**more):
    return estimate(jobs=[job("plan", 3, .4), job("build", 7, 5, model=SONNET, past={OPUS: .7, SONNET: .3}, measured=False), job("fix", 4, 3)], total=None, dollars=None,
                    not_measured=[["build", OPUS], ["build", SONNET]], **more)


ALL = {"mode": "waits", "stories": None, "models": {}, "split": None, "without": []}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Page(unittest.TestCase):
    @classmethod
    def setUpClass(cls):                                    # one node for all the questions of a class: starting it is what takes the time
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

    def view(self, got=None, state=None, q=None, split=None):
        return self.call("view", q or queue(), {**ALL, **(state or {})}, got, split)


class Address(Page):
    def test_what_is_chosen_is_in_the_address_and_back(self):
        for state, text in ((ALL, "estimate"), ({**ALL, "stories": ["WEB-1", "SCR-2"]}, "estimate?stories=WEB-1,SCR-2"), ({**ALL, "stories": []}, "estimate?stories=none"),
                            ({**ALL, "stories": ["WEB-1"], "models": {"build": SONNET}}, f"estimate?stories=WEB-1&model=build:{SONNET}"), ({**ALL, "mode": "typed"}, "estimate?new=1"),
                            ({**ALL, "mode": "typed", "split": "ab12", "without": [2, 3]}, "estimate?new=1&split=ab12&without=2,3")):
            with self.subTest(text):
                self.assertEqual(self.call("address", state), text)
                self.assertEqual(self.call("parse", text[len("estimate"):]), state)

    def test_an_address_that_makes_no_sense_is_the_whole_queue(self):
        self.assertEqual(self.call("parse", "?stories=&model=cook:x&model=build&without=x"), ALL)

    def test_what_the_server_is_asked(self):
        q, split = queue(), {"id": "ab12", "state": "done", "stories": [{"title": str(i), "what": ""} for i in range(4)]}
        ask = lambda state, s=None: self.call("question", q, {**ALL, **state}, s)  # noqa: E731
        self.assertEqual(ask({}), "estimate.json")
        self.assertEqual(ask({"stories": ["WEB-1"], "models": {"build": SONNET}}), f"estimate.json?stories=WEB-1&model=build%3A{SONNET}")
        self.assertIsNone(ask({"stories": []}))
        self.assertEqual(ask({"mode": "typed", "split": "ab12", "without": [2]}, split), "estimate.json?planned=3")
        self.assertIsNone(ask({"mode": "typed", "split": "ab12", "without": [1, 2, 3, 4]}, split))
        self.assertIsNone(ask({"mode": "typed"}))
        self.assertIsNone(ask({"mode": "typed", "split": "ab12"}, {"id": "ab12", "state": "running"}))
        self.assertIsNone(self.call("question", queue(queue=[]), ALL, None))


class Picks(Page):
    def test_the_stories_stand_under_their_list_and_all_are_picked_at_first(self):
        got = self.view(estimate())["groups"]
        self.assertEqual([(g["name"], g["picked"], [s["id"] for s in g["stories"]]) for g in got], [("The plan", 3, ["WEB-1", "WEB-2", "WEB-3"]), ("Lane 2", 2, ["SCR-1", "SCR-2"])])
        self.assertTrue(all(s["on"] for g in got for s in g["stories"]))
        self.assertEqual([s["sub"] for s in got[0]["stories"]], ["WEB-1 · 3 points · light", "WEB-2 · 1 point · light", "WEB-3 · 5 points · light"])
        self.assertEqual(got[1]["stories"][0]["sub"], "SCR-1 · no size · light")

    def test_a_tap_takes_one_off_and_the_last_one_back_is_all_again(self):
        q = queue()
        one = self.call("toggle", q, ALL, "WEB-2")
        self.assertEqual(one["stories"], ["WEB-1", "WEB-3", "SCR-1", "SCR-2"])
        self.assertIsNone(self.call("toggle", q, one, "WEB-2")["stories"])
        self.assertEqual(self.call("toggle", q, {**ALL, "stories": ["WEB-2"]}, "WEB-2")["stories"], [])

    def test_a_whole_list_on_and_off(self):
        q = queue()
        off = self.call("whole", q, ALL, "state")
        self.assertEqual(off["stories"], ["SCR-1", "SCR-2"])
        self.assertIsNone(self.call("whole", q, off, "state")["stories"])
        self.assertIsNone(self.call("whole", q, {**ALL, "stories": ["WEB-1", "SCR-1", "SCR-2"]}, "state")["stories"])        # partly on: all on

    def test_every_list_at_once(self):
        q = queue()
        self.assertEqual(self.call("whole", q, ALL, None)["stories"], [])
        self.assertIsNone(self.call("whole", q, {**ALL, "stories": ["WEB-2"]}, None)["stories"])
        got = self.view(estimate(1, ids=["WEB-2"]), {"stories": ["WEB-2"]})
        self.assertEqual((got["picked"], got["of"]), (1, 5))

    def test_a_picked_story_is_never_out_of_sight(self):
        many = [{"id": f"W-{i}", "on": False} for i in range(13)]
        shown = lambda on, seen=(): [x["id"] for x in self.call("shown", [{**x, "on": i in on} for i, x in enumerate(many)], list(seen))]  # noqa: E731
        first = [f"W-{i}" for i in range(6)]
        self.assertEqual(shown({9}), [*first, "W-9"])
        self.assertEqual(shown(set(range(13))), first)                       # all of them: the button says how many are picked
        self.assertEqual(shown(set(), ["W-9"]), [*first, "W-9"])             # one just taken off does not vanish under the finger

    def test_a_planned_story_can_be_left_out(self):
        one = self.call("without", {**ALL, "mode": "typed", "split": "ab12"}, 2)
        self.assertEqual(one["without"], [2])
        self.assertEqual(self.call("without", one, 2)["without"], [])


class Says(Page):
    def test_all_that_waits(self):
        got = self.view(estimate())
        self.assertEqual(got["headline"], "The 5 tasks not begun yet would take about 15 units and 9.4 hours of work.")
        self.assertEqual(got["subLine"], "An estimate, not proven. From 185 finished tasks, in the log as of 11 March, 08:30.")

    def test_some_and_one(self):
        self.assertTrue(self.view(estimate(3), {"stories": ["WEB-1", "WEB-2", "WEB-3"]})["headline"].startswith("These 3 tasks would take about 15 units"))
        one = self.view(estimate(1, ids=["WEB-2"]), {"stories": ["WEB-2"]})
        self.assertTrue(one["headline"].startswith("“The work of WEB-2” would take about 15 units"), one["headline"])
        self.assertTrue(one["subLine"].startswith("WEB-2. An estimate, not proven. From"), one["subLine"])
        long = self.view(estimate(1), q=queue(queue=[waits("WEB-1", title="Verify the final architecture and what the operator reads about it before anything goes live")]))
        self.assertTrue(long["headline"].startswith("“Verify the final architecture and what the operator reads …” would take"), long["headline"])
        self.assertTrue(self.view(estimate(1), q=queue(queue=[waits("WEB-1", title=None)]))["headline"].startswith("WEB-1 would take about"))

    def test_a_short_time_is_in_minutes(self):
        t = {"units": span(.31, .52, 1.04), "hours": span(.1, .4, .96)}
        got = self.view(estimate(1, ids=["WEB-2"], total=t, past_total=t), {"stories": ["WEB-2"]})
        self.assertEqual(got["headline"], "“The work of WEB-2” would take about 0.5 units and 24 minutes of work.")
        self.assertEqual(got["short"], ["About 0.5 units (0.3 to 1.0)", "24 minutes (6 to 58)"])

    def test_one_unit_is_one_unit(self):
        t = {"units": span(.5, 1.0, 2), "hours": span(.5, 1.0, 2)}
        self.assertTrue(self.view(estimate(1, ids=["WEB-2"], total=t, past_total=t), {"stories": ["WEB-2"]})["headline"].endswith("about 1.0 unit and 1.0 hour of work."))

    def test_a_model_never_compared_gives_no_total_and_the_pasts_is_named_as_such(self):
        got = self.view(unmeasured(), {"models": {"build": SONNET}})
        self.assertEqual(got["headline"], "What the 5 tasks not begun yet would take with Sonnet 5.6 building is not measured.")
        self.assertTrue(got["subLine"].startswith("With the models of the past: about 15 units and 9.4 hours of work. An estimate, not proven."), got["subLine"])
        self.assertEqual((got["title"], self.view(estimate())["title"]), ("What it would take with the models of the past", "What it would take"))
        row = got["jobs"][1]
        self.assertEqual((row["units"], row["hours"], row["measured"], row["sub"]), ("Not measured", "", False, "7.0 units and 5.0 hours with the models of the past"))
        self.assertEqual(got["money"]["head"], "About $52 with the models of the past")

    def test_every_job_on_one_model(self):
        got = self.view(unmeasured(), {"models": {j: SONNET for j in ("start", "plan", "build", "check", "fix", "review")}})
        self.assertIn("with Sonnet 5.6 for every job is not measured", got["headline"])
        got = self.view(unmeasured(), {"models": {"build": SONNET, "fix": OPUS}})
        self.assertIn("with Sonnet 5.6 building and Opus 5.6 fixing is not measured", got["headline"])

    def test_a_measured_choice_is_named(self):
        got = self.view(estimate(compared=True), {"models": {"build": SONNET}})
        self.assertEqual(got["headline"], "With Sonnet 5.6 building, the 5 tasks not begun yet would take about 15 units and 9.4 hours of work.")

    def test_a_typed_requirement(self):
        split = {"id": "ab12", "state": "done", "words": "Sell bread", "units": .01, "stories": [{"title": "A", "what": "b"}] * 6}
        state = {"mode": "typed", "split": "ab12"}
        planned = {"low": .33, "middle": .88, "high": 2.16, "cases": 14, "passed": False}
        got = self.view(estimate(6, ids=[], planned=planned, use=None), state, split=split)
        self.assertTrue(got["headline"].startswith("What you typed would take about 15 units and 9.4 hours of work, as 6 planned tasks."), got["headline"])
        self.assertIn("One planned task became 0.9 real ones in 14 past requirements, from 0.3 to 2.2.", " ".join(t["text"] for t in got["trust"]))

    def test_the_ways_to_say_nothing(self):
        for state, q, split, head in (
                ({"stories": []}, None, None, "Pick the tasks you want an estimate of."),
                ({}, queue(queue=[]), None, "Every task has begun, so there is nothing to estimate."),
                ({}, queue(queue=None), None, "The lists of what waits cannot be read."),
                ({"mode": "typed"}, None, None, "Say what you want, and see what it would take."),
                ({"mode": "typed", "split": "a"}, None, {"state": "running"}, "Splitting it into tasks…"),
                ({"mode": "typed", "split": "a"}, None, {"state": "failed"}, "The model gave no tasks that can be used."),
                ({"mode": "typed", "split": "a", "without": [1]}, None, {"state": "done", "stories": [{"title": "A", "what": ""}]}, "Pick the planned tasks you want an estimate of."),
                ({}, None, None, "Working it out…")):
            with self.subTest(head):
                got = self.view(None, state, q, split)
                self.assertEqual((got["headline"], got["ranges"]), (head, []))

    def test_stories_that_are_gone_are_named_and_when_all_are_it_says_so(self):
        got = self.view({"ids": [], "gone": ["WEB-8"], "count": 0}, {"stories": ["WEB-8"]})
        self.assertEqual((got["headline"], got["subLine"]), ("WEB-8 no longer waits.", "It has begun, is done, or was taken off its list."))
        self.assertEqual(self.view(estimate(1, gone=["WEB-8", "WEB-9"]), {"stories": ["WEB-1", "WEB-8", "WEB-9"]})["gone"], "Left out: WEB-8 and WEB-9 no longer wait.")
        self.assertEqual((self.view(estimate(1, gone=["WEB-8"]))["gone"], self.view(estimate())["gone"]), ("Left out: WEB-8 no longer waits.", ""))

    def test_what_the_estimator_will_not_do_is_said(self):
        got = self.view({"ids": [], "gone": [], "count": 5, "cannot": "9 finished stories: too few to say (at least 10 are needed)"})       # the estimator's own words
        self.assertEqual((got["headline"], got["subLine"], got["ranges"]), ("No estimate can be made.", "9 finished tasks: too few to say (at least 10 are needed).", []))


class Folded(Page):
    """What a row says before a press: nothing that changes the answer waits behind it."""

    def test_each_row_says_what_is_in_it(self):
        got = self.view(estimate())["folds"]
        self.assertRegex(got["jobs"], r"^As in the past\. .+ takes the most: [\d.]+ of 15 units\.$")
        self.assertRegex(got["how"], r"^About [\d.]+ units? and .+ a task\.$")
        self.assertRegex(got["money"], r"^About \$[\d.,]+\.$")

    def test_a_failed_test_stands_under_the_answer_with_its_reason_and_on_the_row(self):
        v = self.view(estimate())
        self.assertEqual((v["warn"], v["folds"]["trust"]), (v["trust"][0]["head"], "Its test failed. Chats and model test runs are not in it."))
        passed = [{**t, "verdict": "passed", "widest": 1.3} for t in estimate()["tested"]]
        self.assertEqual(self.view(estimate(tested=passed))["warn"], "")

    def test_the_two_figures_say_what_they_are(self):
        self.assertEqual([r["about"] for r in self.view(estimate())["ranges"]], ["1 is as much as a million fresh input tokens", "not the time until it is done"])

    def test_a_note_on_a_chosen_model_is_announced(self):
        self.assertTrue(self.view(estimate(notes=["claude-haiku-5-5: a range too narrow"]))["folds"]["trust"].endswith(" There is a note on the models chosen."))

    def test_a_job_not_measured_is_said(self):
        got = self.view(unmeasured(), {"models": {"build": "claude-opus-5-6"}})["folds"]["jobs"]
        self.assertRegex(got, r"^Opus 5\.6 building\. \d+ jobs? (is|are) not measured\.$")

    def test_one_task_has_no_average(self):
        self.assertEqual(self.view(estimate(1), {"stories": ["WEB-1"]})["folds"]["how"], "Units, working time, and a task of the past beside it.")

    def test_a_list_stands_open_only_where_its_line_does_not_say_which(self):
        def groups(stories):
            return [(g["says"], g["open"]) for g in self.view(estimate(), {"stories": stories} if stories is not None else {})["groups"]]
        ids = [s["id"] for g in self.view(estimate())["groups"] for s in g["stories"]]
        whole = self.view(estimate())["groups"]
        self.assertTrue(all(not g["open"] and ("All" in g["says"] or "is picked" in g["says"]) for g in whole), whole)
        self.assertTrue(all(o for _, o in groups([])))
        n = len(whole[0]["stories"])
        self.assertGreater(n, 1)
        self.assertEqual(groups(ids[:1])[0], (f"1 of {n} tasks picked", True))
        self.assertTrue(all(not o and ("None of" in s or "not picked" in s) for s, o in groups(ids[:1])[1:]))


class Figures(Page):
    def test_the_range_on_a_scale_from_nothing(self):
        units, hours = self.view(estimate())["ranges"]
        self.assertEqual((units["big"], units["from"], units["to"]), ("15 units", "8.2", "28"))
        self.assertEqual((hours["big"], hours["from"], hours["to"]), ("9.4 hours", "4.0", "17"))
        self.assertAlmostEqual(units["low"], 8.2 / units["top"])
        self.assertAlmostEqual(units["up"], 28 / units["top"])
        self.assertGreaterEqual(units["top"], 28)

    def test_ends_in_minutes_and_hours_each_name_their_unit(self):
        t = {"units": span(1.1, 5.5, 27), "hours": span(.6, 2.8, 16)}
        hours = self.view(estimate(total=t, past_total=t))["ranges"][1]
        self.assertEqual((hours["big"], hours["from"], hours["to"]), ("2.8 hours", "36 min", "16 h"))

    def test_with_no_range_only_the_middle_and_why(self):
        t = {"units": span(None, 15, None), "hours": span(None, 9, None)}
        got = self.view(estimate(total=t, past_total=t, range={"units": {"runs": 4, "separate": 1}, "hours": {"runs": 4, "separate": 1}}))
        self.assertEqual((got["ranges"][0]["low"], got["ranges"][0]["big"]), (None, "15 units"))
        self.assertIn("No range: there were only 4 past runs of 5 tasks.", got["held"])
        self.assertTrue(got["subLine"].startswith("An estimate, not proven. From 185"), got["subLine"])

    def test_what_the_range_rests_on(self):
        self.assertEqual(self.view(estimate())["held"], "Of the past runs of 5 tasks, 8 in 10 ended inside this range.")
        few = {"units": {"runs": 141, "separate": 5}, "hours": {"runs": 141, "separate": 5}}
        self.assertEqual(self.view(estimate(range=few))["held"], "Of the past runs of 5 tasks, 8 in 10 ended inside this range. But only 5 of those runs share no task with another: too few to lean on.")
        self.assertEqual(self.view(estimate(1), {"stories": ["WEB-1"]})["held"], "Of the single past tasks, 8 in 10 ended inside this range.")

    def test_the_yardstick_is_this_estimates_own_average(self):
        t = {"units": span(89, 112, 197), "hours": span(54, 70.4, 107)}
        self.assertEqual(self.view(estimate(32, total=t, past_total=t))["yard"], "That is about 3.5 units and 2.2 hours a task. The middle finished task took 3.5 units and 1.1 hours: a few long ones pull the average of the hours up.")
        both = {"units": span(100, 200, 400), "hours": span(40, 70, 130)}
        self.assertTrue(self.view(estimate(32, total=both, past_total=both))["yard"].endswith(": a few long ones pull the average up."))
        t = {"units": span(8, 17, 30), "hours": span(3, 5.5, 9)}
        self.assertEqual(self.view(estimate(5, total=t, past_total=t))["yard"], "That is about 3.4 units and 1.1 hours a task.")
        self.assertEqual(self.view(estimate(1))["yard"], "The middle finished task took 3.5 units and 1.1 hours. 1.0 unit of this estimate is shared work, which the track record leaves out.")
        planned = {"low": .33, "middle": .88, "high": 2.16, "cases": 14, "passed": False}
        self.assertNotIn("track record", self.view(estimate(1, planned=planned), {"mode": "typed", "split": "a"}, split={"state": "done", "stories": [{"title": "A", "what": ""}]})["yard"])
        self.assertEqual(self.view(estimate(1, shared={"units": 0, "hours": 0, "chats": 0, "bench": 0}))["yard"], "The middle finished task took 3.5 units and 1.1 hours.")

    def test_the_line_in_sight_while_one_picks_has_its_range(self):
        self.assertEqual(self.view(estimate())["short"], ["About 15 units (8.2 to 28)", "9.4 hours (4.0 to 17)"])
        t = {"units": span(1.1, 5.5, 27), "hours": span(.6, 2.8, 16)}
        self.assertEqual(self.view(estimate(total=t, past_total=t))["short"], ["About 5.5 units (1.1 to 27)", "2.8 hours (36 min to 16 h)"])
        t = {"units": span(None, 15, None), "hours": span(None, 9, None)}
        self.assertEqual(self.view(estimate(total=t, past_total=t))["short"], ["About 15 units", "9.0 hours"])

    def test_the_jobs_and_the_shared_work_add_up(self):
        got = self.view(estimate())["jobs"]
        self.assertEqual([(j["name"], j["units"], j["hours"]) for j in got], [("Planning", "3.0", "24 min"), ("Building", "7.0", "5.0 h"), ("Fixing", "4.0", "3.0 h"), ("Shared work", "1.0", "1.0 h")])
        self.assertAlmostEqual(sum(j["share"] for j in got), 1)
        self.assertEqual(got[1]["sub"], "Opus 5.6 56%, 5.5 12%\nSonnet 5.6 32%")          # one line for a family of models
        self.assertEqual((got[3]["key"], got[3]["choice"]), (None, None))

    def test_the_choices_of_a_job(self):
        got = self.view(estimate(), {"models": {"build": SONNET}})
        self.assertEqual(got["options"], [["", "As in the past"], [OPUS, "Opus 5.6"], [SONNET, "Sonnet 5.6"]])
        self.assertEqual([j["choice"] for j in got["jobs"]], ["", SONNET, "", None])
        self.assertEqual((got["every"], self.view(estimate())["every"]), (None, ""))
        self.assertEqual(self.view(estimate(), {"models": {j: SONNET for j in ("start", "plan", "build", "check", "fix", "review")}})["every"], SONNET)

    def test_no_comparison_yet_is_said_before_a_model_is_chosen(self):
        self.assertEqual(self.view(estimate())["note"], "No two models have been compared on the same job yet. Choose another model and its job reads “Not measured”. Under each job: the models of the past.")
        self.assertEqual(self.view(estimate(compared=True, same_as=[[OLD, OPUS]]))["note"], "Opus 5.5 counts as Opus 5.6. Under each job: the models of the past.")

    def test_a_factor_from_few_tasks_and_a_job_few_stories_had_are_marked(self):
        got = self.view(estimate(compared=True, jobs=[job("build", 7, 5, model=SONNET, cases=4), job("review", 1, 1, stories=6)]), {"models": {"build": SONNET}})["jobs"]
        self.assertIn("Measured on 4 tasks: too few to lean on", got[0]["sub"])
        self.assertIn("Only 6 past tasks had it", got[1]["sub"])

    def test_the_dollars_come_with_their_range_and_only_when_priced(self):
        self.assertEqual(self.view(estimate())["money"], {"head": "About $52", "text": "Likely $28 to $97. At API prices: it measures use and is no bill."})
        self.assertEqual(self.view(estimate(dollars=None, past_dollars=None, no_price=["claude-new-7"]))["money"], {"head": "Not priced", "text": "There is no price for New 7."})
        self.assertEqual(self.view(estimate(dollars=None, past_dollars=None, priced=False))["money"], {"head": "Not priced", "text": "There is no price list."})


class Trust(Page):
    def texts(self, got, **how):
        return [t["text"] for t in self.view(got, **how)["trust"]]

    def test_a_failed_test_is_told_with_its_reason_and_this_estimates_own_width(self):
        self.assertEqual(self.view(estimate())["trust"][0], {"failed": True, "head": "Its test on past runs of 10 tasks failed: their ranges were too wide.",
                         "text": "Here the upper end is 1.9 times the middle for units and 1.8 times for hours; the line we set is 1.5. On 135 past runs of 10 tasks, tried on 10 March, it was up to 1.7 times for units and 2.5 times for hours. The real units never passed it, nor did the real hours."})
        t = {"units": span(1.9, 8.5, 40), "hours": span(1, 4, 20)}
        self.assertTrue(self.view(estimate(1, total=t, past_total=t))["trust"][0]["text"].startswith("Here the upper end is 4.7 times the middle for units and 5.0 times for hours; the line we set is 1.5."))

    def test_a_test_that_failed_as_the_real_use_passed_the_end(self):
        t = [{"of": 10, "measure": "units", "runs": 135, "separate": 14, "under": .8, "widest": 1.4, "verdict": "failed"}, {"of": 10, "measure": "hours", "runs": 135, "separate": 14, "under": 1, "widest": 1.4, "verdict": "passed"}]
        got = self.view(estimate(tested=t))["trust"][0]
        self.assertEqual(got["head"], "Its test on past runs of 10 tasks failed: the real use was too often higher.")
        self.assertTrue(got["text"].endswith("The real units passed it in 20% of the runs, and the line is 10%. The real hours never did."), got["text"])

    def test_a_failure_of_the_hours_alone_is_a_failure(self):
        ok = {"of": 10, "measure": "units", "runs": 135, "separate": 14, "under": 1, "widest": 1.4, "verdict": "passed"}
        self.assertEqual(self.view(estimate(tested=[ok, {**ok, "measure": "hours", "widest": 2.5, "verdict": "failed"}]))["trust"][0]["head"], "Its test on past runs of 10 tasks failed: their ranges were too wide.")

    def test_a_split_that_failed_its_own_test_says_so(self):
        state, split = {"mode": "typed", "split": "a"}, {"state": "done", "stories": [{"title": "A", "what": ""}] * 5}
        planned = {"low": .33, "middle": .88, "high": 2.16, "cases": 14, "passed": False}
        self.assertEqual(self.view(estimate(planned=planned), state, split=split)["trust"][1]["head"], "The number of tasks failed its test too.")
        self.assertEqual(self.view(estimate(planned={**planned, "passed": True}), state, split=split)["trust"][1]["head"], "How many tasks it becomes is the largest unknown.")

    def test_passed_too_few_and_never_tested(self):
        ok = {"of": 10, "measure": "units", "runs": 135, "separate": 14, "under": .95, "widest": 1.4, "verdict": "passed"}
        self.assertEqual(self.view(estimate(tested=[ok]))["trust"][0]["head"], "It passed its test on past tasks.")
        self.assertEqual(self.view(estimate(tested=[{**ok, "separate": 5, "verdict": "too few to say"}]))["trust"][0]["head"], "Too few past runs to say.")
        self.assertEqual(self.view(estimate(tested=[]))["trust"][0]["head"], "This way of estimating was never tested here.")

    def counts(self, *a, **more):
        return next((t for t in self.view(*a, **more)["trust"] if t["head"] == "What of a task counts"), None)

    def test_when_points_count_the_record_is_the_reason(self):
        got = self.counts(estimate())
        self.assertEqual((got["text"], got["href"]), ("A task’s points count, its lane does not: tried on 14 judged tasks, an estimate with points was typically 30% off, without them 43%. Whether it holds for the newer ones is on the Points page.", "points"))
        for units, hours, says in (("unsure", "unsure", "points were no proven help"), ("better", "better", "points helped"), ("worse", "worse", "points made it worse"),
                                   ("worse", "unsure", "points made it worse by tokens and were no proven help by working time")):
            newer = {"tokens": {"newest": 50, "says": units}, "hours": {"newest": 50, "says": hours}}
            self.assertIn(f"without them 43%. On the newest 50 tasks, {says}.", self.counts(estimate(newer=newer))["text"])
        self.assertTrue(self.counts(estimate(thin=[8]))["text"].endswith(" There are too few finished tasks of 8 points, so those count as any task, held between the sizes around them."))
        # both proved better: the better one is used
        self.assertIn("A task’s points count, its lane does not:", self.counts(estimate(proof={**PROOF, "lane": {"cases": 12, "with": .4, "plain": .43}}))["text"])

    def test_when_the_lane_counts(self):
        got = self.counts(estimate(use="lane", chosen="lane", proof={"lane": {"cases": 12, "with": .2, "plain": .43}, "size": {"cases": 3}}))
        self.assertEqual((got["text"], got["href"]), ("A task’s lane counts, its points do not: tried on 12 judged tasks, an estimate with the lane was typically 20% off, without it 43%.", "record"))

    def test_when_every_story_counts_the_same_the_record_says_why(self):
        why = lambda size, lane: self.counts(estimate(use=None, chosen=None, proof={"size": size, "lane": lane}))["text"]  # noqa: E731
        first, last = "Every task counts the same, whatever its points or lane. ", " Points or a lane count once they do better, and points only when no larger task comes out below a smaller one."
        self.assertEqual(why({"cases": 14, "with": .5309, "plain": .432, "ordered": False}, {"cases": 4}),
                         first + "Tried on 14 judged tasks, an estimate with points was typically 53% off, without them 43%. By lane only 4 could be tried so far; it takes 10." + last)
        self.assertEqual(why({"cases": 0}, {"cases": 9}), first + "With points none could be tried so far; it takes 10. By lane only 9 could be tried so far; it takes 10." + last)
        self.assertEqual(why({"cases": 12, "with": .3, "plain": .43, "ordered": False}, {"cases": 10, "with": .43, "plain": .43}),
                         first + "Tried on 12 judged tasks, an estimate with points was typically 30% off, without them 43%, but a larger task would come out below a smaller one. Tried on 10 judged tasks, an estimate with the lane was typically 43% off, without it 43%." + last)
        self.assertEqual(self.counts(estimate(use=None, chosen=None))["href"], "record")

    def test_a_story_that_does_not_give_what_would_count(self):
        self.assertEqual(self.counts(estimate(use=None))["text"], "Points would count, but a task is picked that has none. So every task counts the same here.")
        self.assertEqual(self.counts(estimate(use=None, chosen="lane"))["text"], "The lane would count, but a task is picked that has none. So every task counts the same here.")

    def test_no_word_is_left_of_a_larger_story_that_lowers_the_estimate(self):
        for more in ({}, {"use": None, "chosen": None}, {"use": "lane", "chosen": "lane"}):
            said = " ".join(self.texts(estimate(**more)))
            self.assertNotIn("lower the estimate", said)
            self.assertNotIn("older stories", said)

    def test_the_estimators_remarks_on_the_chosen_models(self):
        got = next(t for t in self.view(estimate(notes=["the factors of build rest on grades corrected by hand (build-3: 5 runs)", HAIKU + " costs more above 100,000 prompt tokens: its dollars here are too low"]))["trust"] if t["head"] == "About the models chosen")
        self.assertEqual((got["text"], got["href"]), ("The factors of build rest on grades corrected by hand (build-3: 5 runs). Haiku 5.5 costs more above 100,000 prompt tokens: its dollars here are too low.", "models"))
        self.assertNotIn("About the models chosen", [t["head"] for t in self.view(estimate())["trust"]])

    def test_only_a_test_that_failed_gives_the_reason(self):
        tests = [{"of": 10, "measure": "units", "runs": 135, "separate": 14, "under": 1, "widest": 1.66, "verdict": "failed"}, {"of": 10, "measure": "hours", "runs": 135, "separate": 9, "under": .8, "widest": 1.4, "verdict": "too few to say"}]
        self.assertEqual(self.view(estimate(tested=tests))["trust"][0]["head"], "Its test on past runs of 10 tasks failed: their ranges were too wide.")

    def test_the_day_of_its_test_is_said(self):
        self.assertIn("On 135 past runs of 10 tasks, tried on 10 March, it was up to 1.7 times", self.view(estimate())["trust"][0]["text"])

    def test_each_reason_leads_to_its_page(self):
        self.assertEqual([t.get("href") for t in self.view(estimate())["trust"]], [None, "points", None])

    def test_what_is_not_in_it(self):
        self.assertIn("Chats that belong to no task took another 17% lately, and test runs of models 17%.", " ".join(self.texts(estimate())))


if __name__ == "__main__":
    unittest.main()
