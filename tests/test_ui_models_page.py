"""What the Models page says (SCR-13): ui/web/modellogic.js, run in node. Invented figures only."""
from __future__ import annotations

import copy
import json
import math
import shutil
import subprocess
import unittest
from pathlib import Path

LOGIC = Path(__file__).resolve().parents[1] / "ui" / "web" / "modellogic.js"
RUN = ("const L = require(process.argv[1]);"
       "const [name, ...args] = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
       "const got = L[name](...args); process.stdout.write(JSON.stringify(got === undefined ? null : got))")
IDS = {"opus": "claude-opus-5-6", "sonnet": "claude-sonnet-5-6", "haiku": "claude-haiku-5-5"}


def factor(now, low, high, graded=None, tasks=4, undrawn=0):
    one = {"factor": now, "low": low, "high": high, "tasks": tasks, "undrawn": undrawn}
    return {"now": one, "graded": {**one, **(graded or {})}}


def model(units=.4, passed=12, graded=None, factors=None, enough=(6, 8), dollars=1.0, tokens=700_000, runs=12, tries=False):
    need = {"held": 4, "tasks": list(enough) if enough else None, "tries": tries, "differs": False}
    return {"runs": runs, "graded": passed if graded is None else graded, "passed": passed, "units": units, "hours": units / 5, "tokens": tokens, "calls": 9,
            "result": {"units": units * runs / passed if passed else None, "hours": units / 5 * runs / passed if passed else None},
            "factors": factors or {}, "enough": {"units": need, "hours": need} if factors else {}, "dollars": dollars}


def both(units, hours):
    return {"units": units, "hours": hours}


def run(k, units, passed=1, graded=None, said=None):
    return {"try": k, "units": units, "hours": units / 5, "tokens": 412_000, "calls": 9, "graded": passed if graded is None else graded, "passed": passed, "said": said or {"tests": 34, "failed": 0 if passed else 2}}


def tasks(job):
    cell = lambda u, f, **how: {"units": u, "hours": u / 5, "factor": {"units": f, "hours": f}, "runs": [run(k, u * (.8 + k / 10), **how) for k in (1, 2, 3)]}  # noqa: E731
    return [{"id": f"{job}-{n}", "title": f"The {job} of part {n}", "size": n, "models": {"opus": cell(.1 * n, 1), "sonnet": cell(.11 * n, 1.1), "haiku": cell(.3 * n, 3, **({"passed": 0} if job == "build" and n == 5 else {}))}} for n in (1, 2, 3, 5)]


SAME = factor(.94, .68, 1.14)
DATA = {
    "now": "2027-03-11T04:00:00Z", "seen": "x", "made_at": "2027-03-10T20:00:00Z", "base": "opus", "models": [{"key": k, "id": v, "over": {"prompt": 100_000, "times": 5} if k == "haiku" else None} for k, v in IDS.items()],
    "grader": "opus", "corrected_by": "opus", "prompt": 180_011, "effort": ["high"],
    "from": "2027-03-09T10:00:00Z", "to": "2027-03-09T21:45:00Z", "left": {"usage limit": 11, "driver stopped": 1}, "newer": 0,
    "jobs": [
        {"job": "plan", "story": {"n": 200, "units": .35, "hours": .05, "effort": {"xhigh": .71, "high": .29}}, "tasks": tasks("plan"), "models": {
            "opus": model(.3, dollars=1.2), "sonnet": model(.27, 10, factors=both(factor(1.07, .82, 1.71), SAME), enough=(12, 16), dollars=.64),
            "haiku": model(.27, 11, factors=both(factor(.985, .72, 1.37), factor(1.4, .94, 1.9)), enough=(8, 12), dollars=.03)}},
        {"job": "build", "story": {"n": 204, "units": 1.28, "hours": .5, "effort": {"xhigh": .73, "high": .27}}, "tasks": tasks("build"), "models": {
            "opus": model(.36, 11, 8, dollars=1.58), "sonnet": model(.37, 12, factors=both(factor(.94, .68, 1.14, {"factor": .685, "low": .28, "high": 1.006}), SAME), dollars=.74),
            "haiku": model(.88, 8, 6, factors=both(factor(3.354, 2.4, 7.42, {"factor": 3.25}), factor(2.5, 1.84, 5.2)), enough=None, dollars=.48, tokens=3_431_186)}},
        {"job": "review", "story": {"n": 59, "units": 1.27, "hours": .3, "effort": {"xhigh": 1}}, "tasks": tasks("review"), "models": {
            "opus": model(.157, dollars=.63), "sonnet": model(.21, factors=both(factor(1.33, 1.23, 1.42), factor(1.14, .81, 1.52)), enough=(0, 4), dollars=.42),
            "haiku": model(.29, factors=both(factor(1.83, 1.63, 2.06), factor(1.52, 1.1, 2.05)), enough=(0, 4), dollars=.03)}},
    ],
    "grades": [{"task": "build-3", "model": m, "try": k, "was": 0, "passed": 1, "why": "Two readings"} for m, k in (("opus", 1), ("opus", 2), ("opus", 3), ("haiku", 1), ("haiku", 2))],
}


def but(change):
    data = copy.deepcopy(DATA)
    change(data)
    return data


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Page(unittest.TestCase):
    def call(self, name, *args):
        got = subprocess.run(["node", "-e", RUN, str(LOGIC)], input=json.dumps([name, *args]), capture_output=True, text=True, timeout=30)
        self.assertEqual(got.returncode, 0, got.stderr)
        return json.loads(got.stdout)

    def view(self, data=DATA, what="units", job="build"):
        return self.call("view", data, what, job)


class Headline(Page):
    def test_it_says_for_each_model_which_jobs_took_more_than_the_base(self):
        self.assertEqual(self.view()["headline"], "Sonnet used more units than Opus only to review (1.3 times). Haiku used more to build (3.4 times) and to review (1.8 times).")

    def test_by_time_it_says_so_and_a_model_that_cannot_be_told_apart_is_never_called_the_same(self):
        self.assertEqual(self.view(what="hours")["headline"], "By working time, Sonnet cannot be told from Opus. Haiku took longer to build (2.5 times) and to review (1.5 times).")

    def test_less_and_more_stand_side_by_side(self):
        def change(d):
            d["jobs"][0]["models"]["haiku"]["factors"]["units"] = factor(.5, .4, .7)
        self.assertIn("Haiku used more to build (3.4 times) and to review (1.8 times), but fewer to plan (0.5 times).", self.view(but(change))["headline"])

    def test_only_less(self):
        def change(d):
            d["jobs"] = d["jobs"][:1]
            for m in ("sonnet", "haiku"):
                d["jobs"][0]["models"][m]["factors"]["units"] = factor(.5, .4, .7)
        self.assertEqual(self.view(but(change), job="plan")["headline"], "Sonnet used fewer units than Opus to plan (0.5 times). Haiku used fewer to plan (0.5 times).")

    def test_it_says_only_when_nothing_else_differs(self):
        def change(d):
            d["jobs"][0]["models"]["sonnet"]["factors"]["units"] = factor(.5, .4, .7)
        self.assertTrue(self.view(but(change))["headline"].startswith("Sonnet used more units than Opus to review (1.3 times), but fewer to plan (0.5 times). "))

    def test_a_model_with_no_factor_is_said_to_be_not_measured(self):
        def change(d):
            for j in d["jobs"]:
                j["models"]["haiku"]["factors"] = both({"now": {"why": "no passed result"}}, {"now": {"why": "no passed result"}})
        self.assertTrue(self.view(but(change))["headline"].endswith("Haiku could not be measured against it."))

    def test_the_line_under_it_says_how_little_it_rests_on(self):
        self.assertEqual(self.view()["subLine"], "A first reading, not proof: 4 small tasks for each job, 3 tries by each model, on 9 and 10 March. Units count work, not price: in dollars Opus cost the most.")
        self.assertTrue(self.view(what="hours")["subLine"].endswith("on 9 and 10 March."))

    def test_no_model_is_called_the_dearest_when_none_is_so_for_every_job(self):
        def change(d):
            d["jobs"][0]["models"]["sonnet"]["dollars"] = 9
        self.assertTrue(self.view(but(change))["subLine"].endswith(" Units count work, not price."))
        def unknown(d):
            d["jobs"][0]["models"]["haiku"]["dollars"] = None
        self.assertTrue(self.view(but(unknown))["subLine"].endswith(" Units count work, not price."))

    def test_enough_tasks_are_no_first_reading(self):
        def change(d):
            for j in d["jobs"]:
                for m in j["models"].values():
                    for f in m["factors"].values():
                        f["now"]["tasks"] = 10
        self.assertTrue(self.view(but(change))["subLine"].startswith("10 small tasks for each job"))

    def test_runs_that_came_later_are_named(self):
        self.assertIn(" 2 tries have come since and are not in the times yet.", self.view(but(lambda d: d.update(newer=2)))["subLine"])

    def test_nothing_compared_yet(self):
        got = self.view({"now": "x", "seen": "x", "made_at": None, "base": None, "models": [], "effort": [], "from": None, "to": None, "left": {}, "newer": 0, "jobs": [], "grades": []})
        self.assertEqual((got["headline"], got["jobs"], got["sure"], got["grades"], got["money"]), ("No model has been compared yet.", [], None, None, None))

    def test_runs_without_factors(self):
        def change(d):
            d.update(base=None, made_at=None)
            for j in d["jobs"]:
                for m in j["models"].values():
                    m.update(factors={}, enough={})
        got = self.view(but(change))
        self.assertEqual(got["headline"], "The tries are in, but the models are not compared yet.")
        self.assertIsNone(got["sure"])
        self.assertEqual({r["word"] for j in got["jobs"] for r in j["rows"]}, {"Not compared yet"})


class Rows(Page):
    def rows(self, job, **how):
        got = self.view(**how)
        return {r["key"]: r for r in next(j for j in got["jobs"] if j["job"] == job)["rows"]}

    def test_the_figure_its_range_and_what_it_means(self):
        rows = self.rows("build")
        self.assertEqual([(r["big"], r["range"], r["word"]) for r in rows.values()],
                         [("0.39 units", "", "The others are set against it"), ("0.9 times", "0.7 to 1.1", "No clear difference"), ("3.4 times", "2.4 to 7.4", "More units than Opus")])

    def test_beside_one_a_second_figure_is_given_so_that_the_range_does_not_contradict_the_word(self):
        self.assertEqual(self.rows("plan")["haiku"]["big"], "0.98 times")
        def change(d):
            d["jobs"][0]["models"]["haiku"]["factors"]["units"] = factor(1.3, 1.02, 1.6)
        row = self.rows("plan", data=but(change))["haiku"]
        self.assertEqual((row["range"], row["word"]), ("1.02 to 1.6", "More units than Opus"))

    def test_a_range_that_touches_one_is_no_clear_difference(self):
        def change(d):
            d["jobs"][0]["models"]["haiku"]["factors"]["units"] = factor(1.3, 1, 1.6)
        self.assertEqual(self.rows("plan", data=but(change))["haiku"]["word"], "No clear difference")

    def test_the_failed_tries_are_said_and_the_tokens_of_a_try(self):
        rows = self.rows("build")
        self.assertEqual([(r["tried"], r["tokens"]) for r in rows.values()], [("11 of 12 passed", "700K tokens a try"), ("All 12 passed", "700K tokens a try"), ("8 of 12 passed", "3.4M tokens a try")])

    def test_a_range_too_narrow_because_draws_had_no_pass_is_said(self):
        def change(d):
            d["jobs"][1]["models"]["haiku"]["factors"]["units"]["now"]["undrawn"] = .07
        self.assertEqual(self.rows("build", data=but(change))["haiku"]["range"], "2.4 to 7.4 or more")

    def test_every_place_is_on_one_scale_where_twice_is_as_far_as_half(self):
        got = self.view()
        rows = [r for j in got["jobs"] for r in j["rows"] if r["to"] is not None]
        for r in rows:
            self.assertTrue(0 <= r["from"] <= r["at"] <= r["to"] <= 1, r)
        at = {t["text"]: t["at"] for t in got["scale"]["ticks"]}
        haiku = got["jobs"][0]["rows"][2]                                             # 3.354 (2.4 to 7.42)
        for key, value in (("from", 2.4), ("at", 3.354), ("to", 7.42)):
            self.assertAlmostEqual((haiku[key] - at["1"]) / (at["2"] - at["1"]), math.log2(value))
        self.assertAlmostEqual(at["2"] - at["1"], at["1"] - at["½"], places=6)
        self.assertAlmostEqual(at["4"] - at["2"], at["2"] - at["1"], places=6)
        self.assertEqual(at["1"], got["scale"]["one"])
        self.assertEqual({r["at"] for j in got["jobs"] for r in j["rows"] if r["base"]}, {got["scale"]["one"]})

    def test_each_job_in_a_sentence(self):
        says = lambda **how: [j["says"] for name in ("plan", "build", "review") for j in self.view(**how)["jobs"] if j["job"] == name]  # noqa: E731
        self.assertEqual(says(), ["No clear difference in units between Opus, Sonnet and Haiku. Passed: Opus 12, Sonnet 10, Haiku 11, of 12.",
                                  "No clear difference in units between Opus and Sonnet. Haiku used more. Passed: Opus 11, Sonnet 12, Haiku 8, of 12. Haiku never passed the 5-point task.",
                                  "Opus used the fewest units. Every try passed."])
        self.assertEqual(says(what="hours")[2], "No clear difference in working time between Opus and Sonnet. Haiku took longer. Every try passed.")
        def change(d):
            d["jobs"][0]["models"]["haiku"]["factors"]["units"] = factor(.5, .4, .7)
            d["jobs"][0]["models"]["haiku"]["runs"] = 11
            for m in ("sonnet", "haiku"):
                d["jobs"][1]["models"][m]["factors"]["hours"] = factor(2, 1.5, 3)
            d["jobs"][2]["models"]["haiku"]["factors"]["units"] = factor(.5, .4, .7)
        self.assertEqual(says(data=but(change))[::2], ["No clear difference in units between Opus and Sonnet. Haiku used fewer. Passed: Opus 12 of 12, Sonnet 10 of 12, Haiku 11 of 11.",
                                                      "Sonnet used more units than Opus. Haiku used fewer. Every try passed."])
        self.assertTrue(says(data=but(change), what="hours")[1].startswith("Opus was the fastest. "))

    def test_every_task_a_model_never_passed_is_named(self):
        def change(d):
            for t in d["jobs"][1]["tasks"][2:]:
                for r in t["models"]["haiku"]["runs"]:
                    r["passed"] = 0
        self.assertTrue(self.view(but(change))["jobs"][0]["says"].endswith("Haiku never passed the 3-point and the 5-point tasks."))
        def once(d):
            d["jobs"][1]["tasks"][0]["models"]["opus"]["runs"][0]["passed"] = 0
        self.assertNotIn("Opus never", self.view(but(once))["jobs"][0]["says"])

    def test_what_passing_meant_is_said_for_each_job(self):
        self.assertEqual([j["name"] for j in self.view()["jobs"]], ["Building", "Reviewing", "Planning"])
        self.assertIn("never saw", self.view()["jobs"][0]["means"])


class Tasks(Page):
    def test_every_try_of_every_model_on_each_task(self):
        jobs = self.view()["jobs"]
        self.assertEqual([(j["name"], [r["id"] for r in j["tasks"]["rows"]]) for j in jobs], [(name, [f"{job}-{n}" for n in (1, 2, 3, 5)]) for name, job in (("Building", "build"), ("Reviewing", "review"), ("Planning", "plan"))])
        got = jobs[0]["tasks"]
        self.assertEqual([(r["id"], r["name"], r["size"]) for r in got["rows"]][0], ("build-1", "The build of part 1", "1 point"))
        haiku = got["rows"][3]["models"][2]
        self.assertEqual((haiku["key"], haiku["big"], [d["state"] for d in haiku["dots"]]), ("haiku", "1.5", ["failed"] * 3))
        self.assertAlmostEqual(got["top"], .3 * 5 * 1.1)
        self.assertEqual([round(d["value"], 3) for d in haiku["dots"]], [1.35, 1.5, 1.65])

    def test_a_grade_put_right_is_marked(self):
        def change(d):
            d["jobs"][1]["tasks"][2]["models"]["opus"]["runs"][0].update(graded=0, passed=1)
        got = self.view(but(change))["jobs"][0]["tasks"]
        self.assertEqual([d["state"] for d in got["rows"][2]["models"][0]["dots"]], ["righted", "passed", "passed"])
        self.assertEqual((got["righted"], self.view()["jobs"][0]["tasks"]["righted"]), (True, False))

    def test_the_time_is_in_minutes(self):
        self.assertEqual(self.view(what="hours")["jobs"][0]["tasks"]["rows"][0]["models"][0]["big"], "1 min")
        dots = self.view(what="hours")["jobs"][0]["tasks"]["rows"][3]["models"][2]["dots"]
        self.assertEqual([round(d["value"], 2) for d in dots], [.27, .3, .33])

    def test_a_task_without_a_name_has_its_id(self):
        def change(d):
            d["jobs"][1]["tasks"][0]["title"] = None
        self.assertEqual(self.view(but(change))["jobs"][0]["tasks"]["rows"][0]["name"], "build-1")


class Folded(Page):
    """What stands there before a press: whether it passed, and what changes how a figure is read."""

    def test_a_job_says_what_the_base_took_and_whether_it_passed(self):
        self.assertEqual([j["head"] for j in self.view()["jobs"]], ["Opus took 0.39 units, 11 of 12 passed", "Opus took 0.16 units", "Opus took 0.30 units"])

    def test_the_jobs_with_a_clear_difference_stand_first_and_the_switch_moves_none(self):
        order = lambda **how: [j["job"] for j in self.view(**how)["jobs"]]  # noqa: E731
        self.assertEqual((order(), order(what="hours")), (["build", "review", "plan"],) * 2)

        def change(d):
            d["jobs"][0]["models"]["haiku"]["factors"]["units"] = factor(.5, .4, .7)
        self.assertEqual([j["job"] for j in self.view(but(change))["jobs"]], ["plan", "build", "review"])

    def test_a_model_that_did_not_always_pass_says_so_beside_its_figure(self):
        rows = [[r["short"] for r in j["rows"]] for j in self.view()["jobs"]]
        self.assertEqual(rows[2], ["", "10 of 12 passed", "11 of 12 passed"])
        self.assertEqual(rows[0][2], "8 of 12 passed, never the 5-point task")

    def test_the_rows_under_them(self):
        got = self.view()
        self.assertEqual(got["sure"]["says"], "2 of the 6 figures rest on enough tasks, and only for small tasks like these")
        self.assertTrue(got["grades"]["brief"].startswith("It helps Opus most: 11 of 12 passed instead of 8"))
        self.assertEqual(got["money"]["brief"], "Haiku cost the least for every job, but its price is 5 times higher in long calls")

    def test_no_figure_and_every_figure_that_is_sure_enough(self):
        def change(tasks):
            def do(d):
                for j in d["jobs"]:
                    for m in j["models"].values():
                        if m["enough"]:
                            m["enough"]["units"]["tasks"] = tasks
            return but(do)
        self.assertEqual([self.view(change(t))["sure"]["says"] for t in ([6, 8], [0, 4])], ["No figure rests on enough tasks", "Every figure rests on enough tasks, and only for small tasks like these"])

    def test_a_task_says_who_passed_it(self):
        got = self.call("one", DATA, "build-5")
        self.assertEqual((got["badge"], got["now"]), (["", "6 of 9 tries passed"], "Opus and Sonnet passed every try, and Haiku passed none."))
        self.assertEqual([m["passed"] for m in got["models"]], ["3 of 3 passed", "3 of 3 passed", "0 of 3 passed"])
        def change(d):
            d["jobs"][0]["tasks"][0]["models"]["sonnet"]["runs"][1]["passed"] = 0
        self.assertEqual(self.call("one", but(change), "plan-1")["now"], "Opus and Haiku passed every try, and Sonnet passed 2 of 3.")
        got = self.call("one", DATA, "plan-1")
        self.assertEqual((got["badge"], got["now"]), (["done", "Every try passed"], "Every model passed it every time."))


class Sure(Page):
    def test_how_many_tasks_it_takes(self):
        got = self.view()["sure"]
        self.assertEqual(got["heads"], ["Sonnet", "Haiku"])
        self.assertEqual(got["rows"], [{"name": "Planning", "cells": ["13 to 16", "9 to 12"]}, {"name": "Building", "cells": ["7 to 8", "over 96"]}, {"name": "Reviewing", "cells": ["4 will do", "4 will do"]}])
        self.assertEqual(got["text"], "Tasks needed before a figure is right to within about 25%. There are 4 for each job now. Where more are needed, more tries of the same ones would not help enough. That holds only for tasks like these.")

    def test_more_tries_are_not_ruled_out_where_they_would_do(self):
        def change(d):
            d["jobs"][0]["models"]["sonnet"]["enough"]["units"]["tries"] = True
        self.assertNotIn("more tries", self.view(but(change))["sure"]["text"])

    def test_what_is_left_open(self):
        notes = self.view()["sure"]["notes"]
        self.assertEqual(notes, [
            "The tasks are small. A try took Opus 0.36 units to build and 0.16 to review. The middle one of our finished tasks took 1.3 to build and 1.3 to review.",
            "All our own reviewing and most of our planning and building ran at xhigh effort, these tries at high. Whether the figures hold there is not measured.",
            "Every model found every planted fault, so nothing here says which one finds the harder ones.",
            "Opus graded the plans and reviews, without being told which model wrote them. It may still favour its own.",
            "Never compared: checking, fixing and starting a session."])

    def test_our_own_effort_is_named_only_where_most_of_it_was_another(self):
        def change(d):
            d["jobs"][0]["story"]["effort"] = {"high": .8, "xhigh": .2}
            d["jobs"][1]["story"]["effort"] = {"high": 1}
        self.assertIn("All our own reviewing ran at xhigh effort, these tries at high. Whether the figures hold there is not measured.", self.view(but(change))["sure"]["notes"])
        def none(d):
            for j in d["jobs"]:
                j["story"]["effort"] = {"high": 1}
        self.assertNotIn("effort", " ".join(self.view(but(none))["sure"]["notes"]))

    def test_a_grader_that_is_not_compared_favours_nobody(self):
        notes = self.view(but(lambda d: d.update(grader="fable")))["sure"]["notes"]
        self.assertIn("Fable graded the plans and reviews, without being told which model wrote them.", notes)

    def test_a_missed_fault_takes_that_note_away_and_our_stories_can_be_unknown(self):
        def change(d):
            d["jobs"][2]["models"]["haiku"]["passed"] = 11
            d["grader"] = None
            for j in d["jobs"]:
                j["story"] = None
        self.assertEqual(self.view(but(change))["sure"]["notes"], ["Never compared: checking, fixing and starting a session."])


class Beside(Page):
    def test_what_the_grades_put_right_by_hand_change(self):
        got = self.view()["grades"]
        self.assertEqual(got["title"], "5 grades corrected later")
        self.assertEqual(got["says"], "“The build of part 3” was first failed for Opus in 3 tries and for Haiku in 2. Looked at again, they count as passed.")
        self.assertEqual(got["helps"], "An Opus session found this, and it helps Opus most: 11 of 12 passed instead of 8.")
        self.assertTrue(self.view(but(lambda d: d.update(corrected_by=None)))["grades"]["helps"].startswith("This helps Opus most: "))
        self.assertTrue(self.view(but(lambda d: d.update(corrected_by="sonnet")))["grades"]["helps"].startswith("A Sonnet session found this, "))
        self.assertEqual(got["rows"], [{"key": "sonnet", "name": "Sonnet, building", "was": "0.7 times", "now": "0.9 times"}, {"key": "haiku", "name": "Haiku, building", "was": "3.3 times", "now": "3.4 times"}])

    def test_a_figure_that_hardly_moved_is_not_listed(self):
        def change(d):
            d["jobs"][1]["models"]["haiku"]["factors"]["units"]["graded"]["factor"] = 3.33
        self.assertEqual([r["key"] for r in self.view(but(change))["grades"]["rows"]], ["sonnet"])

    def test_none_put_right(self):
        self.assertIsNone(self.view(but(lambda d: d.update(grades=[])))["grades"])

    def test_dollars_come_last_and_the_order_they_give_is_said(self):
        got = self.view()["money"]
        self.assertEqual(got["says"], "In dollars Haiku cost the least for every job, though it took the most units to build and to review.")
        self.assertEqual(got["jump"], "Haiku’s price is 5 times higher in calls above 100K tokens. A call in our own tasks reads 180K on average, so there it would cost more than this.")
        self.assertEqual(self.view(but(lambda d: d.update(prompt=90_000)))["money"]["jump"], "Haiku’s price is 5 times higher in calls above 100K tokens.")
        self.assertEqual((got["heads"], got["rows"][1]), (["Opus", "Sonnet", "Haiku"], {"name": "Building", "cells": ["$1.58", "$0.74", "$0.48"]}))

    def test_no_single_cheapest_model(self):
        def change(d):
            d["jobs"][0]["models"]["opus"]["dollars"] = .01
        self.assertEqual(self.view(but(change))["money"]["says"], "In dollars the cheapest was Opus to plan, Haiku to build and Haiku to review.")

    def test_a_price_that_is_missing(self):
        def change(d):
            d["jobs"][1]["models"]["haiku"]["dollars"] = None
        got = self.view(but(change))["money"]
        self.assertEqual((got["rows"][1]["cells"][2], got["says"]), ("not priced", ""))
        def none(d):
            for j in d["jobs"]:
                for m in j["models"].values():
                    m["dollars"] = None
        self.assertIsNone(self.view(but(none))["money"])


class One(Page):
    def test_one_task_with_every_try_and_what_decided(self):
        got = self.call("one", DATA, "build-5", "units")
        self.assertEqual((got["name"], got["sub"]), ("The build of part 5", "Building · 5 points · build-5"))
        haiku = got["models"][2]
        self.assertEqual((haiku["name"], haiku["says"]), ("Haiku 5.5", "1.5 units a try, 3.0 times Opus"))
        self.assertEqual(haiku["runs"][0], {"n": "Try 1", "state": "failed", "word": "Failed", "text": "1.4 units · 16 min · 412K tokens · 9 calls", "said": "2 of 34 tests failed"})
        self.assertEqual((got["models"][0]["says"], got["models"][0]["runs"][0]["said"]), ("0.50 units a try", "All 34 tests passed"))

    def test_what_a_plan_and_a_review_were_judged_by(self):
        def change(d):
            d["jobs"][0]["tasks"][0]["models"]["opus"]["runs"][0]["said"] = {"points": 2, "of": 4, "needed": 3}
            d["jobs"][2]["tasks"][0]["models"]["opus"]["runs"][0]["said"] = {"text": "fault named"}
        data = but(change)
        self.assertEqual(self.call("one", data, "plan-1", "units")["models"][0]["runs"][0]["said"], "2 of 4 points held, 3 needed")
        self.assertEqual(self.call("one", data, "review-1", "units")["models"][0]["runs"][0]["said"], "Fault named")

    def test_a_grade_put_right_has_its_reason_once(self):
        def change(d):
            for r in d["jobs"][1]["tasks"][2]["models"]["opus"]["runs"]:
                r.update(graded=0, passed=1)
        got = self.call("one", but(change), "build-3", "units")
        self.assertEqual((got["models"][0]["runs"][0]["word"], got["why"]), ("Passed, grade corrected", ["Two readings"]))
        self.assertEqual(self.call("one", DATA, "build-1", "units")["why"], [])

    def test_a_failed_try_that_was_looked_at_again_says_so(self):
        def change(d):
            d["jobs"][1]["tasks"][3]["models"]["haiku"]["runs"][0]["kept"] = True
        self.assertEqual([r["said"] for r in self.call("one", but(change), "build-5", "units")["models"][2]["runs"]][:2], ["2 of 34 tests failed. Looked at again, and it stays failed", "2 of 34 tests failed"])

    def test_a_task_without_a_name_says_its_id_once(self):
        def change(d):
            d["jobs"][1]["tasks"][0]["title"] = None
        got = self.call("one", but(change), "build-1", "units")
        self.assertEqual((got["name"], got["sub"]), ("build-1", "Building · 1 point"))

    def test_a_task_that_is_not_there(self):
        self.assertIsNone(self.call("one", DATA, "build-9", "units"))


if __name__ == "__main__":
    unittest.main()
