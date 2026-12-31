"""What a task's own screen says at once and behind each press (EASE-4): ui/web/screenlogic.js, run in node on what plan.py makes of an invented plan."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ui"))
sys.path.insert(0, str(ROOT / "tests"))

import plan  # noqa: E402
from test_ui_plan import state, task  # noqa: E402
from test_ui_tasks_page import NOW, data  # noqa: E402

RUN = """const L = require(process.argv[1] + 'tasklogic.js'), S = require(process.argv[1] + 'screenlogic.js');
const { plan, id, receipt, one } = JSON.parse(require('fs').readFileSync(0, 'utf8')), v = L.view(plan, null, 'plan');
process.stdout.write(JSON.stringify(S.task(v.all.find(t => t.id === id), one, receipt, v)));"""
CARD = """const L = require(process.argv[1] + 'tasklogic.js'), S = require(process.argv[1] + 'screenlogic.js');
const { plan, id } = JSON.parse(require('fs').readFileSync(0, 'utf8')), v = L.view(plan, null, 'plan');
process.stdout.write(JSON.stringify(S.card(v.all.find(t => t.id === id), v)));"""
WEB = str(ROOT / "ui" / "web") + "/"
LONG = "The first word of a very long reason that goes on " + "and on " * 60 + "to its end."


def receipt(state="open", **checks):
    levels = {"tests": ("proven", "good"), "review": ("accepted", "good"), "push": ("pushed", "good"), "live": ("waits", "open")}
    got = {k: {"state": s, "level": lv} for k, (s, lv) in {**levels, **checks}.items()}
    got["push"].update(at="2027-03-09T08:00:00Z", by=None)
    return {"id": "WEB-1", "state": state, "checks": got, "tokens": 49721413, "sessions": 6, "runs": [], "criteria": ["one", "two"], "made": {"items": ["x"]}, "led_to": [], "begun": True, "status": "done", "at": "2027-03-09T08:00:00Z", "commits": [{"id": "a"}], "shared": False}


def untouched(**more):
    """What is on record of a task that nobody began."""
    return {**receipt("doing", tests=("nothing", "thin"), review=("waits", "open"), push=("nothing", "thin")), "begun": False, "tokens": None, "sessions": 0, "criteria": [], "made": None, "status": "todo", **more}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Screen(unittest.TestCase):
    def say(self, *tasks, got=None, ident="WEB-1", ends=None, bare=False, **more):
        of = state(*tasks, **more)
        whole = data(of)
        if ends:
            next(t for t in whole["tasks"] if t["id"] == ident)["ends"] = {"text": ends, "at": "2027-03-10T04:00:00Z"}
        folder = self.enterContext(__import__("tempfile").TemporaryDirectory())
        path = Path(folder) / "STATE.json"
        path.write_text(json.dumps(of))
        one = None if bare else plan.task_data(path, ident, NOW)
        run = subprocess.run(["node", "-e", RUN, WEB], input=json.dumps({"plan": whole, "id": ident, "receipt": got, "one": one}), capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def steps(self, got):
        return [(s["id"], s["level"], s["says"]) for s in got["steps"]]

    def part(self, got, ident):
        return next(p for p in got["parts"] if p["id"] == ident)


class AtOnce(Screen):
    def test_one_in_progress_says_how_far_it_is_and_what_comes_after(self):
        got = self.say(task("WEB-1", "in_progress", lane="decision path"), ends="in progress, built, checks owed")
        self.assertEqual((got["now"], got["next"]), ("Wed 10 Mar 09:30: Built, checks owed.", "After that: its fresh review."))
        self.assertEqual(self.say(task("WEB-1", "in_progress", lane="light"))["next"], "After that: the next push.")

    def test_with_no_summary_the_newest_line_of_the_record_stands_there_or_else_that_it_is_in_progress(self):
        got = self.say(task("WEB-1", "in_progress"), history=[{"date": "2027-03-09", "event": "WEB-1 (autopilot 0309-1000-p1): the button is blue."}])
        self.assertEqual(got["now"], "Tue 9 Mar: The button is blue.")
        self.assertEqual(self.say(task("WEB-1", "in_progress"))["now"], "It is in progress; how far is not recorded.")

    def test_what_waits_says_for_what(self):
        self.assertEqual(self.say(task("WEB-1", needs=["WEB-2"]), task("WEB-2"))["now"], "It waits for “Title of WEB-2” (WEB-2), which can start now.")
        got = self.say(task("WEB-1", "blocked", blocked_reason="Not before 11 Mar 2027 06:30 IST (the owner). Then it runs."))
        self.assertEqual((got["now"], got["next"]), ("Held until Thu 11 Mar 06:30.", "Not before 11 Mar 2027 06:30 IST."))

    def test_a_background_run_says_when_it_is_looked_at_again(self):
        got = self.say(task("WEB-1", "in_progress", waits_for_run={"look_at": "2027-03-11 09:00", "done_file": "/nowhere/done"}))
        self.assertEqual((got["now"], got["next"]), ("A background run is going. Next look: Thu 11 Mar 09:00.", ""))
        got = self.say(task("WEB-1", "in_progress", waits_for_run={"look_at": "2027-03-11 09:00", "done_file": "/nowhere/done"}), history=[{"date": "2027-03-09", "event": "WEB-2 (autopilot 0309-1000-p1): it went back. WEB-1 is free: its run goes."}])
        self.assertEqual(got["next"], "9 Mar: WEB-1 is free: its run goes.")
        self.assertEqual(self.steps(got)[1], ("built", "is", "under way"))

    def test_what_waits_for_the_owner_says_what_is_asked(self):
        got = self.say(task("WEB-1", "blocked", blocked_reason="Waits for the owner's word on blue. Dark or light?"))
        self.assertEqual((got["now"], got["next"], got["asks"]), ("It waits for your word.", "Waits for the owner's word on blue.", True))
        self.assertEqual(self.part(got, "yours")["says"], "1 asked of you")

    def test_the_owners_own_live_check_is_said_at_once_also_when_the_task_is_done(self):
        got = self.say(task("WEB-1", "done"), got=receipt(), pending_production_checks=[{"id": "W", "story": "WEB-1", "status": "pending", "check": "Needs eyes, the owner: is it blue? Look at both.", "due_ist": "deadline Thu 18 Mar 2027"}])
        self.assertEqual((got["next"], got["asks"]), ("Your check: Needs eyes, the owner: is it blue?", True))

    def test_a_long_reason_is_cut_at_a_word_and_stands_whole_behind_its_press(self):
        got = self.say(task("WEB-1", "blocked", blocked_reason=LONG))
        self.assertTrue(got["now"].endswith("…"), got["now"])
        self.assertLessEqual(len(got["now"].split()), 26)
        self.assertEqual(got["whole"]["reason"], LONG)

    def test_what_is_not_begun_done_or_set_aside(self):
        self.assertEqual(self.say(task("WEB-1"))["now"], "It should come next.")
        self.assertEqual(self.say(task("WEB-2"), task("WEB-1"))["now"], "It can start now.")
        self.assertEqual(self.say(task("WEB-1", scope="paused"))["now"], "It was set aside, so it is not in the order of work.")
        got = self.say(task("WEB-1", "done"), got=receipt())
        self.assertEqual((got["now"], got["facts"]), ("It is finished and out. It has not been looked at in the live app yet.", "WEB-1 · P2 · finished 9 Mar"))
        self.assertEqual(self.say(task("WEB-1", "done"), got=receipt("whole", live=("seen", "good")))["now"], "It is finished, and was seen working.")

    def test_a_finished_one_says_what_it_has_come_to_and_a_real_gap_first(self):
        now = lambda **checks: self.say(task("WEB-1", "done"), got=receipt("gap", **checks))["now"]  # noqa: E731
        self.assertEqual(now(push=("waits", "open")), "It is finished, but it is not out yet: that waits for the next push.")
        self.assertEqual(now(review=("missing", "gap")), "It is finished, but no fresh review is on record.")
        self.assertEqual(now(tests=("missing", "gap")), "It is finished, but no test came with its code.")
        self.assertEqual(now(tests=("earlier", "thin"), live=("unneeded", "na")), "It is finished.")          # how thin the record is stands with its proof
        self.assertEqual(now(live=("failed", "gap")), "It is finished, but its live check failed. What was done about it is not on record.")

    def test_a_blocked_one_says_in_plain_words_that_it_is_built_or_being_built(self):
        def said(reason, **more):
            got = self.say(task("WEB-1", "blocked", blocked_reason=reason, **more))
            return got["badge"][1], got["now"]
        self.assertEqual(said("Built (origin/cloud/WEB-1 e489); the autopilot owes it one fresh review, verdict to runs/x.md."), ("Waits for its fresh review", "It is built. Its fresh review comes next."))
        self.assertEqual(said("Owner, 3 Mar 2027: a Claude Code cloud session builds step 1 on cloud/WEB-1 (runs/x.md); not here."), ("Being built elsewhere", "A cloud session is building it, since 3 Mar."))
        got = self.say(task("WEB-1", "blocked", blocked_reason="Owner, 3 Mar 2027: a cloud session builds it."), got=untouched(status="blocked"))
        self.assertEqual((self.steps(got)[1], [self.part(got, i)["says"] for i in ("proof", "runs")]), (("built", "is", "under way"), ["Nothing on record here", "None in the log"]))
        self.assertEqual(said("Owner, 3 Mar 2027: it stays (runs/x.md) until the test is mended. Then it goes."), ("Marked as blocked", "It stays until the test is mended."))
        self.assertEqual(self.say(task("WEB-1", scope="removed"))["now"], "It was dropped, so it will not be built.")

    def test_a_background_runs_news_is_of_the_task_itself_or_none(self):
        run = {"look_at": "2027-03-11 09:00", "done_file": "/nowhere/done"}
        got = self.say(task("WEB-1", "in_progress", waits_for_run=run), history=[{"date": "2027-03-09", "event": "Autopilot 0309-p1 (Opus): WEB-2 has main with WEB-1."}])
        self.assertEqual(got["next"], "")
        lines = ["Autopilot 0309-0225-p39 (Opus): WEB-2 has main with WEB-1 (7b3b).", "Autopilot 0309-0111-p37 (Sonnet): WEB-1 took main.", "Autopilot 0308-2246-p35 (Sonnet): WEB-2's suite passed. WEB-1 step 1 built.",
                 "Autopilot 0309-0009-p36 (Opus): WEB-2 accepted.", "Autopilot 0309-0121-p38 (Opus): WEB-1 step 1 accepted, merged. WEB-2: main."]
        got = self.say(task("WEB-1", "in_progress", waits_for_run=run), history=[{"date": "2027-03-09", "event": x} for x in lines])
        self.assertEqual(got["next"], "9 Mar: WEB-1 step 1 accepted, merged.")              # the newest that is about it, though the file has them in no order

    def test_a_done_task_names_the_last_day_of_the_check_that_is_to_come(self):
        got = self.say(task("WEB-1", "done"), got=receipt(), pending_production_checks=[{"id": "W", "story": "WEB-1", "status": "pending", "check": "Read it.", "due_ist": "deadline Thu 18 Mar 2027"}])
        self.assertEqual(got["next"], "Live check: last day Thu 18 Mar.")

    def test_the_first_view_is_short_whatever_the_task(self):
        got = self.say(task("WEB-1", "in_progress", title="A title of ten words that goes on to its end", lane="decision path", origin=LONG, sequencing_note=LONG, owner_decisions=[LONG] * 3, points=5), got=receipt("doing"), ends=LONG,
                       history=[{"date": "2027-03-09", "event": "WEB-1: " + LONG}] * 14)
        seen = " ".join([got["badge"][1], got["title"], got["facts"], got["now"], got["next"], *(f"{s['name']} {s['says']}" for s in got["steps"]), *(f"{p['name']} {p['says']}" for p in got["parts"])])
        self.assertLessEqual(len([w for w in seen.split() if any(c.isalnum() for c in w)]), 112)          # and 8 words on its buttons


class Card(Screen):
    """One line of a task, on the page's own cards."""
    def line(self, *tasks, ident="WEB-1", ends=None, **more):
        whole = data(state(*tasks, **more))
        for t in whole["tasks"]:
            t["ends"] = (ends or {}).get(t["id"])
        run = subprocess.run(["node", "-e", CARD, WEB], input=json.dumps({"plan": whole, "id": ident}), capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def test_what_is_asked_of_the_owner_is_one_line_in_words_to_them(self):
        def asks(reason):
            return self.line(task("WEB-1", "blocked", blocked_reason=reason))
        self.assertEqual(asks("Waits for the owner to choose a blue on the shop's page (docs/blue.md; until 11 Jan). Then: build it, check it."), "Choose a blue on the shop's page. Until 11 Jan.")
        self.assertEqual(asks("WEB-0 is done. Waits for the owner to choose a blue."), "Choose a blue.")
        self.assertEqual(asks("Waits for the owner's word on blue."), "Your word on blue.")
        self.assertEqual(asks("Starts at the owner's word after the menu is there."), "Your word after the menu is there.")
        self.assertEqual(asks("Waits for the owner to look at one, two, three, four, five, six, seven, eight, nine and ten colours."), "Look at one, two, three, four, five, six, seven, eight, nine and ten colours.")
        self.assertEqual(asks("Starts at the owner's word after they have seen the finished menu ('take it'); WEB-7 comes first."), "Your word, after you have seen the finished menu.")
        self.assertEqual(asks("Waits for the owner (inbox, 3 Mar 2027): buy no more."), "Waits for the owner: buy no more.")
        self.assertEqual(asks("Waits for the owner to choose a blue (owner, 3 Mar: by hand)."), "Choose a blue.")

    def test_its_own_screen_says_by_when_and_what_of_it_is_done(self):
        got = self.say(task("WEB-1", "blocked", blocked_reason="Waits for the owner to choose a blue (docs/blue.md; the last day is 11 Jan); WEB-7 comes first."), task("WEB-7", "done"))
        self.assertEqual(got["next"], "Waits for the owner to choose a blue; WEB-7 (done) comes first. The last day is 11 Jan.")

    def test_a_reason_that_begins_with_what_is_done_says_what_it_waits_for(self):
        for reason, line in (("Step B is done and merged (3 Mar). Step C, with the four parts of step B, waits for WEB-8, which waits for the owner; D waits for C.", "Waits for WEB-8, which waits for the owner."),
                             ("It failed early (n 24): 8% against 6%. By rule 8 nothing is built. WEB-1-R1 reads the test from Mon 22 Mar (6 of 15 there): then rule 7.", "WEB-1-R1 reads the test from Mon 22 Mar."),
                             ("The test failed twice. More of it.", "The test failed twice.")):
            of = task("WEB-1", "blocked", blocked_reason=reason)
            self.assertEqual((self.line(of), self.say(of)["now"]), (line, line))

    def test_what_a_failed_check_found_begins_with_what_was_missed(self):
        def seen(text):
            return subprocess.run(["node", "-e", "process.stdout.write(require(process.argv[1] + 'screenlogic.js').seen(process.argv[2]))", WEB, text], capture_output=True, text=True, timeout=30).stdout
        self.assertEqual(seen("Deployed with a1 (a day). Watch: it. | 9 Mar 2027 (by hand): W-1 FAILED. The page, the menu and the rest are right. Missed: the button is red (card WEB-9)."), "Missed: the button is red.")
        self.assertEqual(seen("Accepted. | 9 Mar 2027: the page passed. Only the blue line missed: 4 of 5."), "Only the blue line missed: 4 of 5.")
        self.assertEqual(seen("Deployed. | 9 Mar 2027: W-1 FAILED on 'none is wrong'."), "9 Mar 2027: W-1 FAILED on 'none is wrong'.")
        self.assertEqual(seen("Deployed. | 9 Mar 2027 (by hand): W-1 FAILED on 'none is wrong' (two rows are red; one is cut), both card WEB-9."), "9 Mar 2027: W-1 FAILED on 'none is wrong': two rows are red; one is cut, both card WEB-9.")
        self.assertEqual(len(seen("one two " * 40).split()), 36)

    def test_when_the_file_and_the_newest_summary_differ_both_are_told(self):
        said = lambda text: {"WEB-1": {"text": text, "at": "2027-03-10T05:00:00Z"}}  # noqa: E731
        self.assertEqual(self.line(task("WEB-1", "review_required"), ends=said("accepted and merged")), "Its last session says accepted; the plan waits for a review.")
        self.assertEqual(self.say(task("WEB-1", "review_required"), ends="accepted and merged")["next"], "The planning file still waits for its fresh review.")
        self.assertEqual(self.line(task("WEB-1", "review_required"), ends=said("accepted if its suite passes")), "Waits for its fresh review.")

    def test_a_background_run_says_when_it_is_looked_at_again(self):
        self.assertEqual(self.line(task("WEB-1", "in_progress", waits_for_run={"look_at": "2027-03-11 09:00", "done_file": "/nowhere/done"})), "Next look: Thu 11 Mar 09:00.")

    def test_a_cut_line_ends_where_a_part_of_its_sentence_does(self):
        self.assertEqual(self.line(task("WEB-1", "blocked", blocked_reason="A second lane by hand does it, not the first one, until the end of the week.")), "A second lane by hand does it…")
        self.assertEqual(self.line(task("WEB-1", "blocked", blocked_reason="First, it has to be read by all the others of the shop.")), "First, it has to be read by all the others…")
        self.assertEqual(self.line(task("WEB-1", "blocked", blocked_reason="It starts when all of them have looked at the new menu.")), "It starts when all of them have looked…")

    def test_no_line_is_long_or_names_a_branch(self):
        for reason, line in (("Owner, 3 Mar 2027 (\"Yes. Both\"): a chat by hand builds it on story/WEB-1; not this one.", "A chat by hand builds it."),
                             ("Owner, 3 Mar 2027 about 10:10 IST (inbox): a second lane does it (steps.md).", "A second lane does it."),
                             ("Owner, 3 Mar 2027: a cloud session builds it on cloud/WEB-1 (the plan).", "A cloud session is building it, since 3 Mar."),
                             ("Built (origin/cloud/WEB-1 e4891703); it is owed one fresh review.", "It is built. Its fresh review comes next."),
                             ("The number on story/WEB-1 e4891703 is and/or was wrong.", "The number is and/or was wrong."),
                             (None, "It is marked as blocked, with no reason recorded.")):
            self.assertEqual(self.line(task("WEB-1", "blocked", blocked_reason=reason)), line)

    def test_how_far_one_in_progress_is(self):
        said = {"WEB-1": {"text": "in progress, built and the checks passed; the whole suite, the proof and a fresh review are owed", "at": "2027-03-10T05:00:00Z"}}
        self.assertEqual(self.line(task("WEB-1", "in_progress"), ends=said), "Built and the checks passed.")
        self.assertEqual(self.line(task("WEB-1", "review_required"), ends=said), "Waits for its fresh review.")
        self.assertEqual(self.line(task("WEB-1", "in_progress"), history=[{"date": "2027-03-09", "event": "WEB-1 (autopilot 0309-0900-p1): the map is there. More."}]), "The map is there.")
        self.assertEqual(self.line(task("WEB-1", "in_progress")), "")

    def test_what_waits_or_can_start_says_why_in_a_line(self):
        self.assertEqual(self.line(task("WEB-1", needs=["WEB-2"]), task("WEB-2")), "Needs WEB-2, which can start now.")
        self.assertEqual(self.line(task("WEB-1", "blocked", blocked_reason="Not before 11 Mar 2027 (the owner).")), "Held until Thu 11 Mar.")
        self.assertEqual(self.line(task("WEB-1", "blocked", blocked_reason="Waits for the owner's five choices. The owner deferred them.")), "Your five choices.")
        self.assertEqual(self.line(task("WEB-1", sequencing_note="After lunch. Then more.")), "After lunch.")
        self.assertEqual(self.line(task("WEB-1")), "")

    def test_what_the_card_leaves_out_stands_on_the_tasks_own_screen(self):
        self.assertTrue(self.say(task("WEB-1", "in_progress"), active_task="WEB-1")["facts"].endswith("the active task"))
        self.assertNotIn("active", self.say(task("WEB-1", "in_progress"))["facts"])
        self.assertEqual(self.say(task("WEB-1"), next_phase="Then WEB-1.")["next"], "The autopilot’s note names it.")
        self.assertEqual(self.say(task("WEB-1"))["next"], "It is the first in the planning file that can start.")
        self.assertEqual(self.say(task("WEB-2"), task("WEB-1"))["next"], "")


class Steps(Screen):
    def test_a_done_task(self):
        got = self.say(task("WEB-1", "done"), got=receipt(live=("failed", "gap")))
        self.assertEqual(self.steps(got), [("planned", "ok", ""), ("built", "ok", ""), ("reviewed", "ok", "accepted"), ("pushed", "ok", "9 Mar"), ("live", "gap", "failed")])

    def test_what_is_out_of_an_unfinished_task_is_so_far_never_done(self):
        got = self.say(task("WEB-1", "in_progress", lane="light"), got=receipt("doing", review=("light", "na"), live=("unknown", "thin")))
        self.assertEqual(self.steps(got), [("planned", "ok", ""), ("built", "is", "under way"), ("reviewed", "na", "not needed"), ("pushed", "is", "part out, 9 Mar"), ("live", "to", "to come")])

    def test_waiting_for_its_review_and_sent_back(self):
        self.assertEqual(self.steps(self.say(task("WEB-1", "review_required"), got=receipt("doing", review=("waits", "open"))))[1:3], [("built", "ok", ""), ("reviewed", "is", "comes now")])
        self.assertEqual(self.steps(self.say(task("WEB-1", "changes_requested"), got=receipt("doing", review=("back", "gap"))))[1:3], [("built", "is", "being reworked"), ("reviewed", "gap", "sent back")])

    def test_what_is_not_begun_has_all_to_come_and_what_is_set_aside_is_not_planned(self):
        self.assertEqual([s[1] for s in self.steps(self.say(task("WEB-1", lane="light"), got=untouched()))], ["ok", "to", "na", "to", "to"])
        self.assertEqual(self.steps(self.say(task("WEB-1", scope="paused"))), [])          # nothing of it is to come

    def test_what_the_reason_calls_built_is_built_and_its_review_comes_next(self):
        got = self.say(task("WEB-1", "blocked", blocked_reason="Built (cloud/WEB-1 e489); the autopilot owes it one fresh review.", lane="decision path"), got=untouched(status="blocked", begun=True))
        self.assertEqual(self.steps(got)[1:3], [("built", "ok", ""), ("reviewed", "is", "comes next")])
        got = self.say(task("WEB-1", "blocked", blocked_reason="Built (cloud/WEB-1 e489).", lane="decision path"), got=untouched(status="blocked"))         # its commits are not in this copy
        self.assertEqual((self.steps(got)[2], self.part(got, "proof")["says"], self.part(got, "runs")["says"]), (("reviewed", "is", "comes next"), "Nothing on record here", "None in the log"))

    def test_what_never_runs_in_the_live_app_has_no_look_to_come(self):
        got = self.say(task("WEB-1", production_verification={"status": "not_applicable"}), got=untouched())
        self.assertEqual(self.steps(got)[4], ("live", "na", "not needed"))

    def test_a_light_task_whose_card_asks_for_a_fresh_review_has_one_to_come(self):
        for more, title in ((untouched(criteria=["A fresh review accepts it."]), "Blue"), (untouched(), "Blue, with a fresh review")):
            self.assertEqual(self.steps(self.say(task("WEB-1", lane="light", title=title), got=more))[2], ("reviewed", "to", "to come"))

    def test_with_no_lane_and_no_review_nothing_is_promised(self):
        self.assertEqual(self.steps(self.say(task("WEB-1", "in_progress"), got=receipt("doing", review=("unknown", "thin"))))[2], ("reviewed", "thin", "not on record"))

    def test_until_the_receipt_is_read_nothing_is_claimed_and_if_it_cannot_be_read_that_is_said(self):
        self.assertEqual([s[1:] for s in self.steps(self.say(task("WEB-1", "done")))[2:]], [("wait", "")] * 3)
        self.assertEqual([s[1:] for s in self.steps(self.say(task("WEB-1", "done"), got={"error": "You are offline."}))[2:]], [("thin", "not read")] * 3)


class Parts(Screen):
    def test_each_row_says_what_is_in_it(self):
        got = self.say(task("WEB-1", "in_progress", origin="The owner.", owner_decisions=["Blue.", "Not red."]), task("WEB-2", needs=["WEB-1"]), got=receipt("doing"),
                       history=[{"date": f"2027-03-0{i}", "event": f"WEB-1: part {i}"} for i in (7, 8, 9)])
        self.assertEqual([(p["id"], p["name"], p["says"], p["empty"]) for p in got["parts"]], [
            ("story", "Its story", "What was asked and what was done", False), ("yours", "Your decisions", "2 on record", False), ("proof", "Its proof", "Not finished yet", False),
            ("runs", "Its sessions and tokens", "6 sessions, 49.7M tokens", False), ("around", "What waits for it", "1 task", False), ("history", "Its history", "3 entries, the last on 9 Mar", False)])

    def test_a_part_with_nothing_in_it_says_so_and_does_not_open(self):
        got = self.say(task("WEB-1"), got=untouched())
        self.assertEqual([(p["id"], p["says"]) for p in got["parts"] if p["empty"]], [("story", "Nothing recorded"), ("yours", "None recorded"), ("proof", "Not begun"), ("runs", "Not begun"), ("around", "Nothing"), ("history", "Nothing recorded")])

    def test_what_it_needs_stands_with_what_waits_for_it(self):
        got = self.say(task("WEB-1", needs=["WEB-2"]), task("WEB-2"), task("WEB-3", needs=["WEB-1"]), task("WEB-4", needs=["WEB-3"]))
        p = self.part(got, "around")
        self.assertEqual((p["name"], p["says"]), ("Before and after it", "Needs 1 task, 1 waits for it"))
        self.assertEqual(self.part(self.say(task("WEB-2"), task("WEB-1"), task("WEB-3", needs=["WEB-1"]), task("WEB-4", needs=["WEB-3"])), "around")["says"], "1 task, and 1 more behind it")

    def test_a_blocked_task_that_was_worked_on_says_what_is_on_record_of_it(self):
        of = lambda **kw: self.say(task("WEB-1", "blocked", blocked_reason="The test failed twice.", lane="decision path"), got={**receipt("doing", review=("waits", "open")), "status": "blocked", **kw})  # noqa: E731
        self.assertEqual([self.part(of(), i)["says"] for i in ("proof", "runs")], ["Not finished yet", "6 sessions, 49.7M tokens"])
        self.assertEqual(self.steps(of())[1:4], [("built", "is", "begun"), ("reviewed", "to", "to come"), ("pushed", "is", "part out, 9 Mar")])
        self.assertEqual(self.steps(self.say(task("WEB-1", "blocked", blocked_reason="The test failed twice."), got=None))[1], ("built", "wait", ""))

    def test_the_card_says_what_it_has_to_do_before_anything_else_is_asked(self):
        says = lambda got, **kw: self.part(self.say(task("WEB-1", **kw), got=got), "story")["says"]  # noqa: E731
        self.assertEqual(says(untouched(criteria=["one"]), origin="The owner."), "What it has to do")
        self.assertEqual(says(untouched(), origin="The owner."), "Where it came from")
        self.assertEqual(says(untouched(), status="blocked", blocked_reason="Later.", origin="The owner."), "Why it waits and where it came from")
        self.assertEqual(says(None), "Reading…")
        self.assertTrue(self.part(self.say(task("WEB-1", "blocked", blocked_reason="Waits for the owner's word."), got=untouched()), "story")["empty"])       # that stands with their decisions

    def test_those_that_wait_further_behind_can_be_named(self):
        run = subprocess.run(["node", "-e", "const S = require(process.argv[1] + 'screenlogic.js'), t = (id, ...needs) => ({ id, state: 'waits', needs, after: [] }); process.stdout.write(JSON.stringify(S.further('A', [t('D', 'C'), t('C', 'B'), t('B', 'A'), t('X', 'Y')]).map(t => t.id)))", WEB],
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(json.loads(run.stdout), ["D", "C"])

    def test_a_line_that_begins_with_another_task_shows_first_what_it_says_of_this_one(self):
        def mine(text, ident="WEB-1"):
            run = subprocess.run(["node", "-e", "const S = require(process.argv[1] + 'screenlogic.js'); process.stdout.write(JSON.stringify(S.mine(process.argv[2], process.argv[3])))", WEB, text, ident], capture_output=True, text=True, timeout=30)
            return json.loads(run.stdout)
        text = "WEB-2 session (0309): its review sent it back. Four names were wrong. WEB-1 is free: its run goes. WEB-11 is not meant."
        self.assertEqual(mine(text), {"own": "WEB-1 is free: its run goes.", "whole": text, "about": "WEB-2"})
        self.assertEqual(mine("WEB-1 is built. Then WEB-2."), {"own": "WEB-1 is built. Then WEB-2.", "whole": None, "about": None})
        self.assertEqual(mine("WEB-2 went on (as WEB-1 did). Four names were wrong, and that took the whole of the night. It ends.")["about"], "WEB-2")          # it begins with another, whatever its first sentence names
        self.assertEqual(mine("WEB-2 went back and was mended after a long night. WEB-1 third arm; Then the fourth of them ran.")["own"], "WEB-1 third arm…")
        self.assertEqual(mine("Nothing names it here. Nor here."), {"own": "Nothing names it here. Nor here.", "whole": None, "about": None})

    def test_a_gap_is_named_in_the_row_of_its_proof(self):
        self.assertEqual(self.part(self.say(task("WEB-1", "done"), got=receipt("gap", tests=("missing", "gap"))), "proof")["says"], "A gap: no test came with its code")
        self.assertEqual(self.part(self.say(task("WEB-1", "done"), got=receipt("whole")), "proof")["says"], "All on record")

    def test_while_a_part_is_read_and_when_it_cannot_be(self):
        got = self.say(task("WEB-1", "done"), bare=True)
        self.assertEqual({p["says"] for p in got["parts"]}, {"Reading…"})
        self.assertEqual({p["empty"] for p in got["parts"]}, {False})
        self.assertEqual(self.part(self.say(task("WEB-1", "done"), got={"error": "You are offline."}), "proof")["says"], "You are offline.")

    def test_the_order_goes_as_the_page_does_and_ends_at_its_ends(self):
        run = subprocess.run(["node", "-e", "const S = require(process.argv[1] + 'screenlogic.js'); process.stdout.write(JSON.stringify([S.beside(['a','b','c'],'b'), S.beside(['a','b','c'],'a'), S.beside(['a'],'x')]))", WEB], capture_output=True, text=True, timeout=30)
        self.assertEqual(json.loads(run.stdout), [["a", "c"], [None, "b"], [None, None]])


if __name__ == "__main__":
    unittest.main()
