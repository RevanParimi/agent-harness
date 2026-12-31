"""What the Tasks page says and counts (SCR-6): ui/web/tasklogic.js, run in node on what ui/plan.py makes of an invented plan."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ui"))
sys.path.insert(0, str(ROOT / "tests"))

import plan  # noqa: E402
from test_ui_plan import state, task  # noqa: E402

LOGIC = ROOT / "ui" / "web" / "tasklogic.js"
RUN = ("const L = require(process.argv[1]);"
       "const [name, ...args] = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
       "const got = L[name](...args); process.stdout.write(JSON.stringify(got === undefined ? null : got))")
NOW = datetime(2027, 3, 10, 6, 0, tzinfo=timezone.utc)          # Wed 11:30 IST

PLAN = state(
    task("WEB-1", "in_progress", priority="P1", lane="decision path"),
    task("WEB-2", title="A blue button"), task("API-3", priority="P1", sequencing_note="When the browser is free."),
    task("WEB-4", "blocked", blocked_reason="Not before 11 Mar 2027 06:30 IST (the owner)."),
    task("WEB-5", needs=["WEB-4"]), task("WEB-6", needs=["WEB-5"]), task("WEB-7", needs=["WEB-6"]), task("WEB-8", needs=["WEB-4"]),
    task("API-9", "blocked", blocked_reason="Waits for the owner's word on blue."),
    task("API-10", needs=["API-3"]),
    task("WEB-11", scope="paused"), task("WEB-12", scope="removed"), task("WEB-13", needs=["WEB-11", "WEB-12"]),
    task("WEB-14", "blocked", blocked_reason="The test failed twice."),
    task("WEB-15", comes_after=["WEB-1", "API-3"]),
    task("WEB-20", "done", title="The blue menu", production_verification={"status": "verified"}), task("WEB-21", "done", priority=None),
    next_task="WEB-1", next_phase="WEB-1 goes on, then API-3.",
    pending_production_checks=[{"id": f"{t}-W1", "story": t, "status": "pending", "due_ist": d, "check": "Read it."} for t, d in
                               (("WEB-20", "deadline Mon 8 Mar 2027"), ("WEB-21", "deadline Wed 17 Mar 2027"), ("WEB-1", "deadline Thu 18 Mar 2027"), ("WEB-2", "any time"))]
    + [{"id": "WEB-20-E1", "story": "WEB-20", "status": "pending", "due_ist": "deadline Tue 9 Mar 2027", "check": "Needs eyes, the owner: the menu."}])


def data(of=PLAN):
    return {"now": "2027-03-10T06:00:00Z", "changed_at": "2027-03-10T05:50:00Z", "seen": "x", **plan.plan_of(of, NOW)}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Page(unittest.TestCase):
    def call(self, name, *args):
        run = subprocess.run(["node", "-e", RUN, str(LOGIC)], input=json.dumps([name, *args]), capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def view(self, of=PLAN, chosen=None, what="plan"):
        return self.call("view", data(of), chosen, what)

    def ids(self, tasks):
        return [t["id"] for t in tasks]


class Head(Page):
    def test_what_is_in_progress_what_comes_next_and_what_waits(self):
        got = self.view()
        self.assertEqual(got["headline"], "1 task is in progress and 2 can start. 1 waits for your word, and 1 live check needs you.")
        self.assertEqual(got["subLine"], "17 tasks. Planning file changed Wed 11:20.")

    def test_every_other_state_of_the_plan_has_its_own_true_words(self):
        for of, line in (
            (state(task("A-1", "in_progress"), task("A-2", "review_required")), "2 tasks are in progress. Nothing else can start now. Nothing needs you."),
            (state(task("A-1", "in_progress"), task("A-2"), task("A-3")), "1 task is in progress and 2 can start. Nothing needs you."),
            (state(task("A-1")), "Nothing is in progress, and 1 task can start. Nothing needs you."),
            (state(task("A-1"), task("A-2", "blocked", blocked_reason="Waits for the owner's word.")), "Nothing is in progress, and 1 task can start. 1 waits for your word."),
            (state(task("A-1"), task("A-2", "blocked", blocked_reason="Waits for the owner's word. The owner deferred it.")), "Nothing is in progress, and 1 task can start. Nothing needs you."),
            (state(task("A-1", "blocked", blocked_reason="Waits for the owner's word.")), "Nothing is in progress and nothing can start now. 1 task waits for your word."),
            (state(task("A-1", "blocked")), "Nothing is in progress and nothing can start now. 1 task waits."),
            (state(task("A-1", "done")), "Every planned task is done."),
            (state(task("A-1", "done"), pending_production_checks=[{"id": "w", "story": "A-1", "status": "pending", "check": "The owner looks."}] * 2),
             "Every planned task is done. 2 live checks need you."),
            (state(task("A-1", "done"), task("A-2", scope="paused")), "Every planned task is done."),
            (state(), "The planning file holds no task."),
        ):
            self.assertEqual(self.view(of)["headline"], line)

    def test_with_a_filter_it_says_what_matches(self):
        self.assertEqual(self.view(chosen={"q": "blue"})["headline"], "2 open tasks match, and 1 that is done.")
        self.assertEqual(self.view(chosen={"q": "nothing like it"})["headline"], "Nothing matches. Change the search or the filter to see the tasks again.")
        self.assertEqual(self.view(chosen={"q": "web-1"})["headline"], "4 open tasks match, and 2 that were set aside.")
        self.assertEqual(self.view(chosen={"q": "menu"})["headline"], "No open task matches, but 1 that is done.")

    def test_one_chosen_task_is_said_by_name(self):
        for ident, line in (("WEB-1", "WEB-1 is in progress."), ("API-3", "API-3 should come next."), ("WEB-2", "WEB-2 can start now."),
                            ("WEB-5", "WEB-5 waits."), ("API-9", "API-9 waits for your word."), ("WEB-11", "WEB-11 was set aside."), ("WEB-20", "WEB-20 is done."),
                            ("evening triage", "“evening triage” is not in the planning file.")):
            self.assertEqual(self.view(chosen={"story": ident})["headline"], line)


class Lists(Page):
    def test_the_one_that_should_come_next_stands_alone_and_the_rest_keep_the_files_order(self):
        got = self.view()
        self.assertEqual((self.ids(got["doing"]), got["comes"]["id"], self.ids(got["others"])), (["WEB-1"], "API-3", ["WEB-2"]))
        self.assertIsNone(self.view(chosen={"q": "button"})["comes"])
        self.assertEqual((got["expected"], got["named"]), ("API-3", True))
        other = self.view(state(task("A-1"), task("A-2")))
        self.assertEqual((other["expected"], other["named"]), ("A-1", False))

    def test_the_counts_of_the_three_lists_add_up_to_all(self):
        got = self.view()
        self.assertEqual(got["counts"], {"plan": 13, "aside": 2, "done": 2})
        self.assertEqual(len(got["doing"]) + len(got["next"]) + got["waiting"], 13)
        self.assertEqual(sum(len(g["rows"]) for g in got["groups"]), got["waiting"])

    def test_what_waits_is_grouped_by_what_it_waits_for_yours_first(self):
        got = {g["kind"]: [(r["task"]["id"], r["level"]) for r in g["rows"]] for g in self.view()["groups"]}
        self.assertEqual(list(got), ["you", "date", "turn", "task", "stuck", "said"])
        # the longest way goes straight on, what else hangs there is set in beside it
        self.assertEqual(got["date"], [("WEB-4", 0), ("WEB-8", 1), ("WEB-5", 0), ("WEB-6", 0), ("WEB-7", 0)])
        self.assertEqual((got["you"], got["task"], got["stuck"], got["said"], got["turn"]),
                         ([("API-9", 0)], [("API-10", 0)], [("WEB-13", 0)], [("WEB-14", 0)], [("WEB-15", 0)]))

    def test_two_that_wait_alike_are_both_set_in(self):
        got = self.view(state(task("A-1", "blocked"), task("A-2", needs=["A-1"]), task("A-3", needs=["A-1"])))["groups"][0]["rows"]
        self.assertEqual([(r["task"]["id"], r["level"]) for r in got], [("A-1", 0), ("A-2", 1), ("A-3", 1)])

    def test_the_line_beside_the_rows_joins_each_to_what_it_waits_for(self):
        rows = next(g for g in self.view()["groups"] if g["kind"] == "date")["rows"]
        self.assertEqual([(r["task"]["id"], r["up"], r["down"], r["set"], r["past"]) for r in rows], [
            ("WEB-4", False, True, False, []), ("WEB-8", False, False, True, [0]), ("WEB-5", True, True, False, []),
            ("WEB-6", True, True, False, []), ("WEB-7", True, False, False, [])])
        rows = self.view(state(task("A-1", "blocked"), task("A-2", needs=["A-1"]), task("A-3", needs=["A-1"]), task("A-4", "blocked")))["groups"][0]["rows"]
        self.assertEqual([(r["task"]["id"], r["up"], r["down"], r["set"], r["past"]) for r in rows], [
            ("A-1", False, True, False, []), ("A-2", False, False, True, [0]), ("A-3", False, False, True, []), ("A-4", False, False, False, [])])

    def test_a_second_need_that_the_line_does_not_show_is_said(self):
        got = self.view(state(task("A-1", "blocked"), task("A-2", "blocked"), task("A-3", needs=["A-1"]), task("A-4", needs=["A-3", "A-2", "A-1"])))
        rows = {r["task"]["id"]: r["also"] for g in got["groups"] for r in g["rows"]}
        self.assertEqual(rows, {"A-1": [], "A-2": [], "A-3": [], "A-4": ["A-2"]})

    def test_why_each_waits_in_a_sentence(self):
        got = {r["task"]["id"]: r["why"] for g in self.view()["groups"] for r in g["rows"]}
        self.assertEqual(got["WEB-4"], "Held until Thu 11 Mar 06:30.")
        self.assertEqual(got["API-9"], "Waits for the owner's word on blue.")
        self.assertEqual(got["API-10"], "Needs API-3, which can start now.")
        self.assertEqual(got["WEB-13"], "Needs WEB-11 (paused) and WEB-12 (dropped).")
        self.assertEqual(got["WEB-14"], "The test failed twice.")
        self.assertEqual(got["WEB-15"], "Comes after WEB-1 and API-3, while one of them can run.")
        self.assertEqual(got["WEB-5"], "Needs WEB-4.")
        past = self.view(state(task("A-1", "blocked", blocked_reason="Not before 9 Mar 2027."), task("A-2", "blocked")))
        self.assertEqual([r["why"] for g in past["groups"] for r in g["rows"]],
                         ["Its day has come (Tue 9 Mar), but it is still marked as blocked.", "It is marked as blocked, with no reason recorded."])

    def test_with_a_filter_only_what_matches_is_shown_each_by_its_own_reason(self):
        got = self.view(chosen={"q": "web-7"})
        self.assertEqual([(g["kind"], self.ids([r["task"] for r in g["rows"]]), g["rows"][0]["level"]) for g in got["groups"]], [("task", ["WEB-7"], 0)])
        self.assertEqual((got["doing"], got["next"]), ([], []))
        # what matches keeps its line as far as the line matches too
        part = self.view(state(task("A-1", "blocked"), task("B-2", needs=["A-1"]), task("B-3", needs=["B-2"])), chosen={"q": "b-"})
        self.assertEqual([(g["kind"], [(r["task"]["id"], r["first"]) for r in g["rows"]]) for g in part["groups"]], [("task", [("B-2", True), ("B-3", False)])])
        self.assertTrue(got["filtered"])
        self.assertEqual(self.ids(got["yours"]), ["API-9"])                     # what waits for the owner follows no filter

    def test_the_search_wants_every_word_in_the_name_the_number_or_the_reason(self):
        ids = lambda q: sorted(self.ids(self.view(chosen={"q": q})["open"]))  # noqa: E731
        self.assertEqual(ids("BLUE button"), ["WEB-2"])
        self.assertEqual(ids("failed twice"), ["WEB-14"])
        self.assertEqual(ids("browser free"), ["API-3"])
        self.assertEqual(ids("  "), sorted(ids("")))

    def test_the_choices_count_what_the_list_on_screen_would_show(self):
        got = self.view()["facets"]
        self.assertEqual([(o["key"], o["count"]) for o in got["prio"]], [("P1", 2), ("P2", 11)])
        self.assertEqual([(o["key"], o["count"]) for o in got["lane"]], [("decision", 1), ("unknown", 12)])
        done = self.view(what="done")["facets"]["prio"]
        self.assertEqual([(o["key"], o["count"]) for o in done], [("P2", 1), ("unknown", 1)])
        self.assertEqual([(o["key"], o["count"], o["on"]) for o in self.view(chosen={"prio": ["P1"], "q": "api"})["facets"]["prio"]], [("P1", 1, True), ("P2", 2, False)])

    def test_the_phones_button_names_the_list_and_where_else_there_is_a_match(self):
        self.assertEqual(self.view(chosen={"q": "blue"})["show"], "Show 2 open tasks")
        self.assertEqual(self.view(chosen={"q": "menu"})["show"], "No open task matches")
        self.assertEqual(self.view(chosen={"q": "menu"})["elsewhere"], "done")
        self.assertEqual(self.view(chosen={"q": "menu"}, what="done")["show"], "Show 1 done task")
        self.assertIsNone(self.view(chosen={"q": "blue"})["elsewhere"])

    def test_what_was_set_aside_is_by_how(self):
        self.assertEqual([(g["name"], self.ids(g["tasks"])) for g in self.view(what="aside")["aside"]], [("Paused", ["WEB-11"]), ("Dropped", ["WEB-12"])])


    def test_a_name_is_shown_without_the_marks_of_code(self):
        got = self.view(state(task("A-1", title="`run.sh` reads `a.toml`")))
        self.assertEqual(got["next"][0]["title"], "run.sh reads a.toml")
        self.assertEqual(self.call("plain", "`x` is in_progress, then review_required; see docs/in_progress and in_progress_2"),
                         "x is in progress, then waiting for its review; see docs/in_progress and in_progress_2")

    def test_a_task_held_to_a_day_says_its_reason_too(self):
        rows = {r["task"]["id"]: r["more"] for g in self.view()["groups"] for r in g["rows"]}
        self.assertEqual(rows["WEB-4"], "Not before 11 Mar 2027 06:30 IST (the owner).")
        self.assertEqual({k for k, more in rows.items() if more}, {"WEB-4"})

    def test_a_place_in_the_order_says_its_note_and_another_reason_its_check(self):
        of = state(task("A-1"), task("A-2", comes_after=["A-1"], sequencing_note="Goes first again on Monday."), task("A-3", "blocked", blocked_reason="Numbers."),
                   pending_production_checks=[{"id": "A-3-R1", "story": "A-3", "status": "pending", "check": "Read."}])
        rows = {r["task"]["id"]: r["more"] for g in self.view(of)["groups"] for r in g["rows"]}
        self.assertEqual(rows, {"A-2": "Goes first again on Monday.", "A-3": "Its live check A-3-R1 is still to be made."})

    def test_what_was_put_off_waits_last_and_is_not_asked(self):
        got = self.view(state(task("A-1", "blocked", blocked_reason="Waits for the owner's word. The owner deferred it."), task("A-2", "blocked")))
        self.assertEqual(([g["kind"] for g in got["groups"]], got["yours"]), (["said", "later"], []))

    def test_a_failed_live_check_comes_first_of_what_is_done(self):
        got = self.view(state(*(task(f"A-{i}", "done", production_verification={"status": s}) for i, s in enumerate(("verified", "failed", "verified", "failed")))), what="done")
        self.assertEqual(self.ids(got["done"]), ["A-1", "A-3", "A-0", "A-2"])


    def test_a_search_for_one_task_says_everything_that_comes_before_it(self):
        def way(ident, of=PLAN):
            return self.call("way", self.view(of)["all"], ident)
        self.assertEqual(way("WEB-7"), "Before it, in this order: WEB-4 (waits for its day), WEB-5 and WEB-6.")
        self.assertIsNone(way("WEB-5"))                                         # its reason names the only one
        self.assertIsNone(way("API-10"))
        self.assertIsNone(way("WEB-13"))
        both = state(task("A-1"), task("A-2", scope="paused"), task("A-3", needs=["A-1", "A-2"]), task("A-4", needs=["A-3"]), task("A-5", "in_progress"), task("A-6", needs=["A-4", "A-5"]))
        self.assertEqual(way("A-6", both), "Before it, in this order: A-1 (can start now), A-2 (paused), A-3, A-4 and A-5 (in progress).")
        ring = state(task("A-1", needs=["A-2"]), task("A-2", needs=["A-3"]), task("A-3", needs=["A-1"]))
        self.assertEqual(way("A-1", ring), "Before it, in this order: A-3 and A-2.")
        row = self.view(chosen={"q": "web-7"})["groups"][0]["rows"][0]
        self.assertEqual(row["way"], way("WEB-7"))
        self.assertEqual([r["way"] for g in self.view()["groups"] for r in g["rows"] if r["way"]], [])                # the drawn line shows it already

    def test_a_group_that_waits_is_named_by_its_first_task(self):
        got = {g["kind"]: g["first"] for g in self.view()["groups"]}
        self.assertEqual((got["date"], got["you"]), ("Title of WEB-4; 4 wait behind it", "Title of API-9"))
        two = state(task("A-1", "blocked", blocked_reason="Odd."), task("A-2", "blocked", blocked_reason="Odd."), task("A-3", needs=["A-1"]))
        self.assertEqual(self.view(two)["groups"][0]["first"], "Title of A-1, and 1 more; 1 waits behind them")


class Checks(Page):
    def test_what_is_done_and_failed_in_the_live_app_is_said_at_first(self):
        of = state(task("A-1"), *(task(f"B-{i}", "done", production_verification={"status": s}) for i, s in enumerate(("failed", "verified", "failed"))))
        for chosen in (None, {"q": "a-1"}):                                     # it follows no filter
            got = self.view(of, chosen)
            self.assertEqual((self.ids(got["failed"]), got["subLine"].split(" 4 tasks.")[0]), (["B-0", "B-2"], "2 finished tasks failed their check in the live app."))
        self.assertTrue(self.view(state(task("B", "done", production_verification={"status": "failed"})))["subLine"].startswith("1 finished task failed its check in the live app. 1 task."))
        self.assertEqual(self.view()["failed"], [])

    def test_what_a_later_card_repaired_is_no_alarm(self):
        def of(status, live):
            return state(task("B-1", "done", production_verification={"status": "failed", "evidence": "Never limited: card B-2."}), task("B-2", status, production_verification={"status": live}))
        got = self.view(of("done", "verified"))
        self.assertEqual((got["failed"], self.ids(got["repaired"]), got["repaired"][0]["live_says"]), ([], ["B-1"], "Live check failed, then repaired by B-2"))
        self.assertTrue(got["subLine"].startswith("2 tasks."))
        both = self.view(state(*of("done", "verified")["tasks"], task("B-3", "done", production_verification={"status": "failed"})))
        self.assertTrue(both["subLine"].startswith("2 finished tasks failed their check in the live app, 1 is repaired since. 3 tasks."), both["subLine"])
        for status, live in (("in_progress", None), ("done", "pending_deployment"), ("done", "failed")):
            got = self.view(of(status, live))
            self.assertEqual((got["failed"][0]["id"], got["repaired"], got["failed"][0]["live_says"]), ("B-1", [], "Live check failed"))

    def test_how_many_of_the_failed_ones_match(self):
        of = state(task("A-1", "done", production_verification={"status": "failed"}), task("B-1", "done", production_verification={"status": "failed"}))
        self.assertEqual((self.view(of)["failedHere"], self.view(of, {"q": "a-1"})["failedHere"]), (2, 1))

    def test_a_plan_read_from_a_branch_says_so(self):
        got = plan.plan_of(state(task("A-1")), NOW)
        said = lambda branch: self.call("view", {**got, "now": "2027-03-10T04:00:00Z", "changed_at": "2027-03-10T03:00:00Z", "branch": branch}, {}, "plan")["subLine"]  # noqa: E731
        self.assertTrue(said("story/A-1").endswith("It is the copy of the branch story/A-1: main cannot be read."))
        self.assertNotIn("branch", said(None))

    def test_what_a_task_of_yours_waits_for_and_is_done_is_said(self):
        def told(one, two):
            all = self.view(state(task("A-1", "blocked", blocked_reason="Waits for the owner's word."), task("B-1", one), task("B-2", two)))["all"]
            return self.call("with_done", "Look first; B-1 and B-2 come first, B-2-W1 and B-11 later, A-1 last.", all, "A-1")
        self.assertEqual(told("done", "done"), "Look first; B-1 (done) and B-2 (done) come first, B-2-W1 and B-11 later, A-1 last.")
        self.assertEqual(told("done", "todo"), "Look first; B-1 (done) and B-2 come first, B-2-W1 and B-11 later, A-1 last.")

    def test_a_file_named_after_a_done_task_keeps_its_name(self):
        all = self.view(state(task("A-1"), task("B-1", "done")))["all"]
        self.assertEqual(self.call("with_done", "See runs/B-1.plan.md, then B-1.", all, "A-1"), "See runs/B-1.plan.md, then B-1 (done).")

    def test_the_active_task_stands_first_of_those_in_progress(self):
        got = self.view(state(task("A-1", "in_progress"), task("A-2", "in_progress"), active_task="A-2"))
        self.assertEqual((self.ids(got["doing"]), got["active"]), (["A-2", "A-1"], "A-2"))

    def test_how_far_those_in_progress_are_is_the_files_word_or_not_recorded(self):
        def says(*status):
            return self.call("stages", [{"id": f"A-{i}", "status": s} for i, s in enumerate(status)])
        unsaid = "the planning file does not say which are built and wait for tests or a review."
        self.assertEqual(says("in_progress", "in_progress"), [None, "T" + unsaid[1:]])
        self.assertEqual(says("in_progress"), [None, "The planning file does not say whether it is built and waits for tests or a review."])
        self.assertEqual(says("review_required", "in_progress", "changes_requested", "review_required", "in_progress"),
                         ["2 wait for their fresh review, 1 was sent back", "2 wait for their fresh review, 1 was sent back. Of the other 2 " + unsaid])
        self.assertEqual(says("review_required", "in_progress"), ["1 waits for its fresh review", "1 waits for its fresh review. Of the other one the planning file does not say whether it is built and waits for tests or a review."])
        self.assertEqual(says("review_required"), ["1 waits for its fresh review", "1 waits for its fresh review."])

    def test_how_far_each_is_is_quoted_from_its_newest_summary(self):
        doing = [{"id": "A-1", "status": "in_progress", "ends": {"text": "built", "at": "2027-03-10T06:00:00Z"}}, {"id": "A-2", "status": "in_progress", "ends": None}]
        whose = "ow far each is stands under it, in the words of its newest summary: the planning file has no field for it."
        self.assertEqual(self.call("stages", doing), [None, "H" + whose])
        self.assertEqual(self.call("stages", [*doing, {"id": "A-3", "status": "review_required"}]), ["1 waits for its fresh review", "1 waits for its fresh review. H" + whose])
        self.assertEqual([self.call("how", t) for t in ("in progress, checks passed, suite owed", "built, review owed", "in progress")], ["Checks passed, suite owed", "Built, review owed", "In progress"])

    def test_a_check_past_its_last_day_is_not_to_come(self):
        def says(status, *due):
            of = state(task("A-1", "done", production_verification={"status": status}), pending_production_checks=[{"id": f"w{i}", "story": "A-1", "status": "pending", "due_ist": d} for i, d in enumerate(due)])
            return self.view(of)["all"][0]["live_says"]
        self.assertEqual(says("pending_deployment", "deadline Mon 8 Mar 2027"), "Live check not made by its last day, Mon 8 Mar")
        self.assertEqual(says("pending_deployment", "deadline Mon 15 Mar 2027", "deadline Tue 9 Mar 2027", "deadline Mon 8 Mar 2027"), "Live check not made by its last day, Mon 8 Mar")
        self.assertEqual(says("pending_deployment", "deadline Wed 10 Mar 2027"), "Live check to come")                 # today is its last day
        self.assertEqual(says("pending_deployment"), "Live check to come")
        self.assertEqual(says("failed", "deadline Mon 8 Mar 2027"), "Live check failed")
        self.assertIsNone(says("not_applicable", "any time"))

    def test_the_live_checks_by_their_last_day(self):
        got = self.view()["checks"]
        self.assertEqual([(g["key"], [(c["id"], c["says"]) for c in g["list"]]) for g in got["groups"]], [
            ("past", [("WEB-20-W1", "Last day was Mon 8 Mar")]), ("soon", [("WEB-21-W1", "Last day Wed 17 Mar")]),
            ("later", [("WEB-1-W1", "Last day Thu 18 Mar"), ("WEB-2-W1", "No fixed last day")])])
        self.assertEqual((got["count"], got["groups"][0]["list"][0]["title"]), (4, "The blue menu"))

    def test_the_owners_own_checks_stand_apart_and_follow_no_filter(self):
        for chosen in (None, {"q": "button"}):
            self.assertEqual([(c["id"], c["when"]) for c in self.view(chosen=chosen)["checks"]["yours"]], [("WEB-20-E1", "past")])
        self.assertNotIn("WEB-20-E1", [c["id"] for g in self.view()["checks"]["groups"] for c in g["list"]])

    def test_the_others_follow_the_filter(self):
        self.assertEqual([c["id"] for g in self.view(chosen={"q": "menu"})["checks"]["groups"] for c in g["list"]], ["WEB-20-W1"])

    def test_a_year_that_is_not_this_one_is_said(self):
        of = state(task("A-1", "done"), pending_production_checks=[{"id": "w", "story": "A-1", "status": "pending", "due_ist": "deadline Mon 3 Jan 2028"}])
        self.assertEqual(self.view(of)["checks"]["groups"][0]["list"][0]["says"], "Last day Mon 3 Jan 2028")


class Words(Page):
    def test_a_check_whose_task_is_not_in_the_file_says_what_to_look_at(self):
        of = state(task("A-1"), pending_production_checks=[{"id": "w", "story": "GONE-1", "status": "pending", "check": "Look at `the list`."}])
        row = self.view(of)["checks"]["groups"][0]["list"][0]
        self.assertEqual((row["title"], row["known"]), ("Look at the list.", False))

    def test_a_live_check_in_words(self):
        for status, words in (("verified", "Seen working live"), ("passed", "Seen working live"), ("failed", "Live check failed"), ("pending_deployment", "Live check to come"),
                              ("pending_observation", "Live check to come"), ("not_started", "Live check to come"), ("not_applicable", None), ("closed", None), (None, None)):
            self.assertEqual(self.call("live", status), words)

    def test_what_was_last_said_begins_with_what_was_done(self):
        for text, gist in (("WEB-1 still in_progress (autopilot 0310-0900-p1, Opus 5.6): the map is built.", "The map is built."),
                           ("WEB-1 phase 5 (autopilot 0310-0900-p1): it starts.", "It starts."),
                           ("WEB-1 accepted by its review (autopilot 0310-0900-p1), merged.", "WEB-1 accepted by its review (autopilot 0310-0900-p1), merged."),
                           ("WEB-1: by hand (a chat): done.", "WEB-1: by hand (a chat): done.")):
            self.assertEqual(self.call("gist", text, "WEB-1"), gist)

    def test_what_a_task_is_now(self):
        for status, words in (("in_progress", "In progress"), ("changes_requested", "Sent back, being reworked"), ("review_required", "Waits for its fresh review")):
            self.assertEqual(self.call("stateName", {"state": "doing", "status": status}), words)
        self.assertEqual(self.call("stateName", {"state": "aside", "scope": "removed"}), "Dropped")
        self.assertEqual(self.call("stateName", {"state": "waits", "why": {"kind": "you"}}), "Waits for your word")


if __name__ == "__main__":
    unittest.main()
