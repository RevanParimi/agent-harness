"""The customer's home and "give it a goal" (CUS-3): what a goal in their own words becomes, the limits, what waits, and what home says.

ui/web/journey.js is run in node, as in tests/test_ui_journey.py. The screens are driven in tests/test_ui_home_browser.py.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

from test_ui_journey import RUN, WEB  # noqa: E402

MINE = "Let people choose when they pick up their cakes"


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Home(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.node = subprocess.Popen(["node", "-e", RUN, str(WEB / "journey.js")], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)
        cls.addClassCleanup(cls.node.communicate, timeout=10)

    def call(self, name, *args):
        self.node.stdin.write(json.dumps([name, *args]) + "\n")
        self.node.stdin.flush()
        line = self.node.stdout.readline()
        self.assertTrue(line, f"{name} ended node")
        return json.loads(line)

    def walk(self, state, step, *acts):
        """The last step and state; an act is a name, or a name and what is given with it."""
        for act in acts:
            got = self.call("act", step, state, *([act] if isinstance(act, str) else act))
            step, state = got["step"], got["state"]
        return step, state

    def home(self, **more):
        """Home as one finds it the first time: one change is live."""
        return {**self.call("opened", "home", None)["state"], **more}

    def read(self, **more):
        """The app is read, nothing is done yet."""
        return {**self.call("opened", "scan", None)["state"], **more}

    # ---- a goal in their own words ----

    def test_words_that_fit_one_goal_are_understood_and_stay_theirs(self):
        for words, goal in ((MINE, "pickup"), ("The page is so slow on my phone", "speed"), ("back up my orders", "backup"), ("No EMAIL reaches my customers", "mail"), ("Tell me about errors", "report")):
            step, state = self.walk(self.read(), "own", ["write", f"  {words} "])
            self.assertEqual((step, state["goal"], state["words"], state["wrote"]), ("goal", goal, words, None), words)

    def test_words_that_fit_none_or_several_are_asked_about_once(self):
        for words in ("Make it better", "xyz", "Faster emails", "Tell me if an email fails", "<b>please</b>"):
            step, state = self.walk(self.read(), "own", ["write", words])
            self.assertEqual((step, state["typed"]), ("ask", words))
            step, state = self.walk(state, step, ["pick", "pickup"])
            # what is written down is a goal that can be checked; what they wrote is still shown
            self.assertEqual((step, state["goal"], state["words"], state["wrote"], state["typed"]), ("goal", "pickup", None, words, ""))

    def test_a_word_inside_another_is_not_that_word(self):
        for words in ("Send a female voice", "The breakfast menu", "A collection of recipes"):
            self.assertEqual(self.walk(self.read(), "own", ["write", words])[0], "ask", words)

    def test_nothing_written_goes_nowhere(self):
        for step in ("own", "home"):
            for words in ("", "   \n"):
                got, state = self.walk(self.home(), step, ["write", words])
                self.assertEqual((got, state["told"]), (step, "empty"))

    def test_only_what_can_still_be_done_is_offered(self):
        ids = lambda state: [g["id"] for g in self.call("choices", state)]
        self.assertEqual(ids(self.read()), ["mail", "report", "backup", "speed", "pickup"])
        self.assertEqual(ids(self.home()), ["report", "backup", "speed", "pickup"])
        self.assertEqual(ids(self.read(cloud=False)), ["mail", "report", "backup", "speed", "pickup"])          # Railway shows no errors: the code alone finds the same
        _, waits = self.walk(self.home(), "home", ["pick", "speed"], "next", "keep")
        self.assertEqual(ids(waits), ["report", "backup", "pickup"])
        # a goal that is done is not begun again by naming it
        self.assertEqual(self.walk(self.home(), "home", ["write", "Fix my emails"])[0], "ask")

    def test_a_goal_the_scan_did_not_find_is_not_shown_as_found(self):
        self.assertNotIn("pickup", [g["id"] for g in self.call("found", self.read())])

    def test_what_they_add_is_carried_and_a_new_goal_begins_without_it(self):
        _, state = self.walk(self.home(), "home", ["pick", "backup"], ["more", ["  I get a message each Monday ", "", " "]], ["leave", ["The order page"]])
        self.assertEqual((state["more"], state["leave"]), (["I get a message each Monday"], ["The order page"]))
        _, state = self.walk(state, "goal", "next", "start", "later", "live", "yes", "later", "home", ["pick", "speed"])
        self.assertEqual((state["more"], state["leave"], state["words"], state["wrote"]), ([], [], None, None))

    # ---- budget and limits ----

    def test_the_month_adds_up_every_goal(self):
        home = self.home()
        self.assertEqual((self.call("MONTH"), self.call("monthUsed", home), self.call("left", home)), (60, 13.2, 46.8))
        # a goal under way counts with what it has used so far, one undone with all of it
        _, working = self.walk(home, "home", ["pick", "backup"], "next", "start", "home")
        self.assertAlmostEqual(self.call("monthUsed", working), 13.2 + self.call("leg", working)["now"], places=1)
        _, undone = self.walk(working, "home", "later", "open", "live", "yes", "undo", "later", "home")
        self.assertEqual(self.call("monthUsed", undone), 24.6)
        self.assertEqual([(e["goal"], e["end"], e["used"]) for e in undone["log"]], [("mail", "live", 13.2), ("backup", "undone", 11.4)])
        self.assertEqual(undone["done"], ["mail"])

    def test_a_limit_never_goes_past_what_the_month_has_left(self):
        home = self.home()
        entry = home["log"][0]
        tight = {**home, "log": [{**entry, "used": 45}]}          # 15M left
        self.assertEqual(self.call("limits", tight), [[10, True], [20, False], [30, False]])
        step, state = self.walk(tight, "home", ["pick", "backup"], "next")
        self.assertEqual((step, state["limit"]), ("budget", 10))
        self.assertEqual(self.walk(state, "budget", ["limit", 20])[1]["limit"], 10)
        self.assertIn("15M left this month", self.call("limitSays", state))
        # at the limit it can go up by what is left, no further
        step, state = self.walk(state, "budget", "start", "later")
        self.assertEqual((step, self.call("raised", state)), ("limit", 15))
        step, state = self.walk(state, "limit", "more", "later")
        self.assertEqual((step, state["limit"]), ("approve", 15))
        # and with nothing left nothing starts
        none = {**home, "log": [{**entry, "used": 52}]}
        self.assertEqual([ok for _, ok in self.call("limits", none)], [False] * 3)
        self.assertEqual(self.walk(none, "home", ["pick", "backup"], "next", "start")[0], "budget")
        self.assertIn("Nothing can start", self.call("limitSays", self.walk(none, "home", ["pick", "backup"], "next")[1]))

    def test_with_too_little_left_it_names_the_choice_that_is_there(self):
        _, state = self.walk(self.home(), "home", ["pick", "backup"], "next", "start", "home")
        full = {**state, "log": [{**state["log"][0], "used": 50}]}
        self.assertIn("put this goal next", self.call("limitSays", self.walk(full, "home", ["pick", "speed"], "next")[1]))
        self.assertIn("keep this goal for later", self.call("limitSays", self.walk({**self.home(), "log": [{**state["log"][0], "used": 55}]}, "home", ["pick", "speed"], "next")[1]))

    def test_at_the_limit_with_an_empty_month_it_can_only_stop(self):
        home = self.home()
        full = {**home, "log": [{**home["log"][0], "used": 50}]}
        _, state = self.walk(full, "home", ["pick", "backup"], "next", "start", "later")
        self.assertEqual(self.call("raised", state), 10)
        self.assertEqual(self.walk(state, "limit", "more"), ("limit", {**state, "told": None}))

    def test_what_the_goal_at_work_has_used_counts_while_another_is_written(self):
        _, state = self.walk(self.home(), "home", ["pick", "backup"], "next", "start", "home")
        _, second = self.walk(state, "home", ["pick", "speed"], "next")
        self.assertEqual(self.call("monthUsed", second), self.call("monthUsed", state))

    def test_a_goal_that_waited_is_opened_with_a_limit_that_still_fits(self):
        _, state = self.walk(self.home(), "home", ["pick", "speed"], "next", ["limit", 30], "keep")
        less = {**state, "log": [{**state["log"][0], "used": 45}]}
        self.assertEqual(self.walk(less, "home", ["wait", 0])[1]["limit"], 10)

    def test_the_first_limit_holds_the_whole_guess(self):
        for goal in self.call("goals"):
            _, state = self.walk(self.read(), "scan", ["pick", goal["id"]])
            self.assertGreaterEqual(state["limit"], goal["guess"][1], goal["id"])

    def test_how_long_it_may_take_holds_how_long_it_took(self):
        for goal in self.call("goals"):
            low, high = self.call("hours", {**self.read(), "goal": goal["id"]})
            self.assertTrue(0 < low < high and low <= goal["minutes"] / 60 <= high, goal["id"])

    # ---- what waits, and one goal at a time ----

    def test_a_goal_kept_for_later_waits_as_it_was_and_starts_only_at_a_tap(self):
        step, state = self.walk(self.home(), "home", ["write", MINE], ["leave", ["The emails"]], "next", ["limit", 30], "keep")
        self.assertEqual((step, state["told"], len(state["kept"])), ("home", "kept", 1))
        self.assertIsNone(state["stands"])
        self.assertEqual(self.call("monthUsed", state), 13.2)          # nothing is used until it starts
        step, state = self.walk(state, "home", ["wait", 0])
        self.assertEqual((step, state["words"], state["leave"], state["limit"], state["kept"]), ("budget", MINE, ["The emails"], 30, []))
        step, state = self.walk(state, "budget", "start")
        self.assertEqual((step, state["goal"], state["words"]), ("working", "pickup", MINE))

    def test_leaving_by_home_keeps_what_was_written_and_nothing_that_was_only_looked_at(self):
        _, looked = self.walk(self.home(), "home", ["pick", "speed"], "home")
        self.assertEqual((looked["kept"], [g["id"] for g in self.call("found", looked)]), ([], ["report", "backup", "speed"]))
        for acts in ([["pick", "speed"], ["words", "Faster, please"]], [["pick", "speed"], ["more", ["x"]]], [["write", MINE]], [["write", "hm"], ["pick", "backup"]], [["pick", "speed"], "next", ["limit", 10]]):
            step, state = self.walk(self.home(), "home", *acts, "home")
            self.assertEqual((step, len(state["kept"]), state["told"]), ("home", 1, "kept"), acts)

    def test_a_goal_that_waited_is_still_there_after_a_look(self):
        _, state = self.walk(self.home(), "home", ["pick", "speed"], "next", "keep", ["wait", 0], "home")
        self.assertEqual([k["goal"] for k in state["kept"]], ["speed"])
        _, state = self.walk(state, "home", ["drop", 0])
        self.assertEqual((state["kept"], state["told"]), ([], "dropped"))

    def test_home_and_back_changes_nothing_in_the_work(self):
        _, working = self.walk(self.home(), "home", ["pick", "backup"], "next", "start")
        step, again = self.walk(working, "working", "home", "open")
        self.assertEqual((step, again), ("working", working))
        for step in ("limit", "approve", "watching"):
            self.assertEqual(self.walk({**working, "limit": 10} if step == "limit" else working, step, "home", "open")[0], step)

    def test_a_second_goal_waits_while_one_is_under_way(self):
        _, state = self.walk(self.home(), "home", ["pick", "backup"], "next", "start", "home")
        step, second = self.walk(state, "home", "new", ["write", MINE], "next")
        self.assertEqual((step, second["goal"], second["under"]["goal"], second["under"]["stands"]), ("budget", "pickup", "backup", "working"))
        step, both = self.walk(second, "budget", "start")
        self.assertEqual((step, both["stands"], both["goal"], both["under"], both["told"]), ("home", "working", "backup", None, "next"))
        self.assertEqual([k["goal"] for k in both["kept"]], ["pickup"])
        # the first one is as it was, and goes on
        self.assertEqual({**both, "kept": [], "told": None}, {**state, "told": None})
        step, end = self.walk(both, "home", "later", "open", "live", "yes", "home", "later")
        self.assertEqual((step, end["stands"], end["done"], [k["goal"] for k in end["kept"]]), ("home", None, ["mail", "backup"], ["pickup"]))
        # nothing starts by itself
        self.assertEqual(self.call("monthUsed", end), 24.6)

    def test_every_way_out_of_a_second_goal_leads_back_to_the_first(self):
        _, state = self.walk(self.home(), "home", ["pick", "backup"], "next", "start", "home")
        for acts in (["new", "home"], ["new", ["write", "hm"], "home"], [["pick", "speed"], "home"], ["new", ["write", MINE], "home"]):
            step, after = self.walk(state, "home", *acts)
            self.assertEqual((step, after["stands"], after["goal"], after["under"]), ("home", "working", "backup", None), acts)

    def test_work_that_stopped_at_its_limit_waits_and_can_go_on(self):
        _, state = self.walk(self.home(), "home", ["pick", "backup"], "next", ["limit", 10], "start", "later", "stop", "home")
        self.assertEqual((state["done"], [(k["goal"], k["stopped"]) for k in state["kept"]], self.call("monthUsed", state)), (["mail"], [("backup", True)], 23.2))
        step, on = self.walk(state, "home", ["wait", 0], "more", "later")
        self.assertEqual((step, on["from"], on["limit"], on["stopped"]), ("approve", 10, 20, False))
        # not beside another goal
        _, busy = self.walk(state, "home", ["pick", "speed"], "next", "start", "home")
        self.assertEqual(self.walk(busy, "home", ["wait", 0])[0], "home")
        # taken off the list, what it used still counts
        _, gone = self.walk(state, "home", ["drop", 0])
        self.assertEqual((gone["kept"], self.call("monthUsed", gone), gone["log"][-1]["end"]), ([], 23.2, "stopped"))
        self.assertEqual(self.call("toldOf", gone), "Deleted. The 10M tokens stay used.")

    # ---- home ----

    def test_home_opened_by_itself_is_the_day_after_the_first_change(self):
        state = self.home()
        self.assertEqual((state["done"], [e["goal"] for e in state["log"]], state["stands"], state["cloud"]), (["mail"], ["mail"], None, True))
        # a new load keeps what was there, also when nothing is done yet
        _, busy = self.walk(state, "home", ["pick", "speed"], "next", "start", "home", "settings", "account")
        self.assertEqual(self.call("opened", "account", busy)["state"], busy)
        for kept in (self.walk(self.read(), "scan", "home")[1], self.walk(state, "home", ["pick", "speed"], "next", "start", "home")[1]):
            self.assertEqual(self.call("opened", "home", kept)["state"], kept)

    def test_the_first_sentence_of_home_is_true(self):
        says = lambda state: self.call("homeSays", state)
        home = self.home()
        self.assertEqual(says(self.walk(self.read(), "scan", "home")[1])["title"], "Your app runs, but order emails may not arrive.")
        self.assertEqual(says(self.walk(self.read(failing=True), "scan", "home")[1])["title"], "Orders come in, but their emails do not go out.")
        self.assertEqual(says(home)["title"], "Your app runs. Three things could be better.")          # a Viewer sees that it runs, not that it works
        self.assertEqual(says({**home, "done": ["mail", "report"]})["title"], "Your app works. Two things could be better.")
        self.assertEqual(says({**home, "done": ["mail", "report", "backup"]})["title"], "Your app works. One thing could be better.")
        self.assertEqual(says({**home, "done": ["mail", "report", "backup", "speed"]})["title"], "Your app works, and nothing stands out.")
        self.assertNotRegex(says({**home, "done": [], "log": [], "cloud": False})["title"], "works|runs")          # it cannot know
        _, state = self.walk(home, "home", ["pick", "backup"], "next", ["limit", 10], "start", "home")
        self.assertEqual((says(state)["title"], says(state).get("asks")), ("It is working on your goal", None))
        _, state = self.walk(state, "home", "later")
        self.assertEqual((says(state)["title"], says(state)["asks"]), ("May it go on?", "It stopped at your limit, 10M"))
        _, state = self.walk(state, "home", "open", "more", "home", "later")
        self.assertEqual((says(state)["title"], says(state)["asks"]), (self.call("wordsOf", state), "Ready. It waits for you."))
        _, state = self.walk(state, "home", "open", "live", "yes", "home")
        self.assertIsNone(says(state).get("asks"))
        self.assertIn("live", says(state)["title"])

    def test_what_is_broken_stays_in_the_headline_while_it_works_on_something_else(self):
        _, state = self.walk(self.read(), "scan", ["pick", "backup"], "choose", "next", "start", "home")
        self.assertEqual(self.call("homeSays", state)["title"], "Order emails may still not arrive. It is working on another goal.")
        state["failing"] = True
        self.assertEqual(self.call("homeSays", state)["title"], "Order emails still do not go out. It is working on another goal.")
        _, state = self.walk(state, "home", "later", "open", "live", "yes", "home")
        self.assertEqual(self.call("homeSays", state)["title"], "Order emails still do not go out. Another change is being watched.")
        _, own = self.walk(self.read(), "scan", "choose", "next", "start", "home")
        self.assertEqual(self.call("homeSays", own)["title"], "It is working on your goal")

    def test_nothing_done_yet_is_said_only_before_the_first_start(self):
        says = lambda state: self.call("didSays", state)
        _, state = self.walk(self.read(), "scan", "home")
        self.assertEqual(says(state), "Nothing yet. It has only read your app.")
        _, state = self.walk(state, "home", ["pick", "mail"], "next", ["limit", 10], "start", "home")
        self.assertEqual(says(state), "Nothing finished yet. One goal is at work.")
        _, state = self.walk(state, "home", "later")
        self.assertIn("stopped at its limit", says(state))
        _, stopped = self.walk(state, "home", "open", "stop", "home")
        self.assertIn("stopped at its limit", says(stopped))
        _, state = self.walk(state, "home", "open", "more", "home", "later")
        self.assertIn("waits for you", says(state))
        _, state = self.walk(state, "home", "open", "live", "yes", "home")
        self.assertIn("is live and being watched", says(state))
        self.assertIsNone(says(self.home()))

    def test_what_stands_in_the_field_stays_until_it_is_given(self):
        for acts in ([["pick", "speed"], "home"], [["pick", "speed"], "next", "keep"], [["write", "hm"], "home"], [["pick", "speed"], "next", "start", "later", "live", "yes", "later", "home"]):
            _, state = self.walk(self.home(), "home", ["typing", "hm"], *acts)
            self.assertEqual(state["typed"], "hm", acts)
        self.assertEqual(self.walk(self.home(), "home", ["typing", MINE], ["write", MINE], "home")[1]["typed"], "")

    def test_a_goal_taken_off_can_be_put_back_at_once(self):
        _, state = self.walk(self.home(), "home", ["pick", "speed"], "next", "keep", ["pick", "backup"], "next", "keep")
        _, off = self.walk(state, "home", ["drop", 0])
        self.assertEqual([k["goal"] for k in off["kept"]], ["backup"])
        self.assertEqual(self.walk(off, "home", "back")[1]["kept"], state["kept"])
        # not later, and not twice
        self.assertEqual(self.walk(off, "home", ["look", 0], "home", "back")[1]["kept"], off["kept"])
        self.assertEqual(self.walk(off, "home", "back", "back")[1]["kept"], state["kept"])

    def test_with_no_goal_left_words_are_still_taken(self):
        everything = self.home(done=["mail", "report", "backup", "speed", "pickup"])
        step, state = self.walk(everything, "home", ["write", "Add gift cards"])
        self.assertEqual((step, self.call("choices", state), state["typed"]), ("ask", [], "Add gift cards"))
        self.assertEqual(self.walk(state, "ask", "home")[1]["typed"], "Add gift cards")

    def test_the_budget_counts_what_the_goal_at_work_may_still_take(self):
        alone = self.walk(self.home(), "home", ["pick", "speed"], "next")[1]
        self.assertEqual(self.call("ahead", alone), {"most": 33.2, "both": False, "past": False})
        _, busy = self.walk(self.home(), "home", ["write", MINE], "next", ["limit", 30], "start", "home")
        second = self.walk(busy, "home", ["pick", "backup"], "next")[1]
        self.assertEqual(self.call("ahead", second), {"most": 60, "both": True, "past": True})          # 13.2 + 30 + 20
        self.assertEqual(self.call("ahead", {**second, "limit": 10}), {"most": 53.2, "both": True, "past": False})

    def test_home_says_when_the_month_has_too_little_left(self):
        home = self.home()
        self.assertIsNone(self.call("monthSays", home))
        self.assertEqual(self.call("monthSays", {**home, "log": [{**home["log"][0], "used": 56.3}]}), "3.7M left: too little to start a goal this month.")

    def test_the_counts_on_home_follow_what_is_mended(self):
        self.assertIn("9 emails", self.call("liveSays", self.home(done=["mail", "report"])))
        self.assertIn("no email", self.call("liveSays", self.home(done=["report"], log=[])))
        self.assertIn("cannot see", self.call("liveSays", self.home(cloud=False)))
        _, undone = self.walk(self.read(done=["report"]), "watching", "undo", "later", "home")
        self.assertIn("no email", self.call("liveSays", undone))

    def test_the_emails_count_as_mended_while_the_change_is_watched(self):
        _, state = self.walk(self.read(done=["report"]), "scan", "choose", "next", "start", "later", "live", "yes", "home")
        self.assertEqual(self.call("liveSays", state), "Since it went live: 2 orders, 2 emails arrived")          # as the screen that watches says
        _, state = self.walk(state, "home", "later")
        self.assertIn("Last hour: 9 orders, 9 emails", self.call("liveSays", state))

    def test_a_past_receipt_opens_and_leads_back_to_the_same_home(self):
        _, busy = self.walk(self.home(), "home", ["pick", "backup"], "next", "start", "home")
        step, state = self.walk(busy, "home", ["look", 0])
        shown = self.call("shown", state)
        self.assertEqual((step, shown["goal"], shown["end"]), ("receipt", "mail", "live"))
        self.assertEqual(self.call("opened", "receipt", state)["state"]["look"], 0)          # a new load too
        self.assertEqual(self.walk(state, "receipt", "home"), ("home", {**busy, "told": None}))

    def test_a_jump_on_the_path_puts_no_goal_on_two_lists(self):
        _, state = self.walk(self.home(), "home", ["pick", "speed"], "next", "keep")
        everything = self.home(done=["mail", "report", "backup", "speed", "pickup"])
        for before in (state, everything, self.home(), self.home(kept=[{**state["kept"][0], "goal": "mail"}], done=[], log=[])):
            for step in ("limit", "approve", "receipt"):
                there = self.call("opened", step, before)["state"]
                for acts in (["home"], ["stop", "home"] if step == "limit" else ["home"]):
                    _, after = self.walk(there, step, *acts)
                    ids = [k["goal"] for k in after["kept"]] + after["done"] + ([after["goal"]] if after["stands"] else [])
                    self.assertEqual(len(ids), len(set(ids)), (step, acts, ids))

    def test_home_tells_when_a_change_has_proved_itself(self):
        _, state = self.walk(self.home(), "home", ["pick", "backup"], "next", "start", "later", "live", "yes", "home", "later")
        self.assertEqual(state["told"], "proved")
        self.assertIn("On its own copy: 500 of 500 made-up orders came back", self.call("toldOf", state))          # the real ones it cannot see
        _, heard = self.walk(self.home(done=["mail", "report"]), "home", ["pick", "backup"], "next", "start", "later", "live", "yes", "home", "later")
        self.assertIn("Done, and it works. First copy restored", self.call("toldOf", heard))
        self.assertEqual([e["goal"] for e in state["log"]], ["mail", "backup"])

    def test_the_path_keeps_the_times_of_the_first_change(self):
        sums = lambda step, state: self.call("sums", self.call("first", step, state))["alone"]
        self.assertEqual((sums("home", self.home()), sums("receipt", self.read())), (167, 167))
        self.assertEqual(sums("budget", {**self.home(), "goal": "backup"}), 132)          # a goal that is looked at shows its own

    def test_who_signs_in_again_comes_home(self):
        step, state = self.walk(self.home(), "home", "settings", "account", "out", "github", "yes")
        self.assertEqual((step, state["done"]), ("home", ["mail"]))
        self.assertEqual(self.walk(self.home(), "home", "settings", "account", "out", "email", ["send", "a@crumb.example"], "open")[0], "home")
        self.assertEqual(self.walk(self.home(), "home", "settings", "account", "back", "home")[0], "home")
        self.assertEqual(self.walk(self.home(), "home", "settings", "account", "gone", "github", "yes")[0], "connect")

    def test_railway_from_home_leads_back_home(self):
        alone = self.home(cloud=False, done=["backup"], log=[])
        self.assertEqual(self.walk(alone, "home", "cloud", "no")[0], "home")
        step, state = self.walk(alone, "home", ["pick", "speed"], "next", "start", "home", "cloud", "yes")
        self.assertEqual((step, state["cloud"], state["stands"], state["goal"]), ("home", True, "working", "speed"))
        self.assertIn("mail", [g["id"] for g in self.call("found", state)])

    def test_no_at_railway_leaves_the_work_as_it_was(self):
        _, busy = self.walk(self.home(cloud=False, done=["backup"], log=[]), "home", ["pick", "speed"], "next", "start", "home")
        step, state = self.walk(busy, "home", "cloud", "no")
        self.assertEqual((step, state["stands"], state["goal"], state["under"]), ("home", "working", "speed", None))

    def test_a_jump_away_from_home_never_puts_two_goals_at_work(self):
        _, busy = self.walk(self.home(), "home", ["pick", "backup"], "next", "start", "home")
        _, second = self.walk(busy, "home", ["pick", "speed"], "next")
        self.assertIsNone(self.call("opened", "working", second)["state"]["under"])
        # to Connect and on from there: the goal at work comes back at home
        there = self.call("opened", "connect", busy)["state"]
        step, state = self.walk(there, "connect", "read", "later", "home")
        self.assertEqual((step, state["stands"], state["goal"]), ("home", "working", "backup"))

    def test_every_state_that_home_leads_to_can_be(self):
        """Every tap from home, seven deep: never a goal twice, never more than the month, never two at work."""
        texts, seen, edge = [MINE, "hm"], 0, [("home", self.home()), ("home", self.read())]
        taps = {"home": ["open", "later", "new", ["write", MINE], ["write", "hm"], ["pick", "speed"], ["wait", 0], ["drop", 0], ["look", 0]], "own": [["write", t] for t in texts] + ["home"],
                "ask": [["pick", "backup"], "home"], "goal": ["next", "home"], "budget": [["limit", 10], "start", "keep", "home"], "working": ["later", "home"], "limit": ["more", "stop", "home"],
                "approve": ["live", "home"], "github-live": ["yes", "no"], "undo": ["yes", "home"], "github-undo": ["yes"], "undoing": ["later"], "sendback": [["send", "x"], "home"], "watching": ["later", "undo", "home"], "receipt": ["home", "undo"]}
        for _ in range(7):
            after = {}
            for step, state in edge:
                for tap in taps[step]:
                    to, got = self.walk(state, step, tap)
                    seen += 1
                    ids = [k["goal"] for k in got["kept"]] + got["done"] + ([got["under"]["goal"]] if got["under"] else []) + ([got["goal"]] if got["stands"] or to in ("budget", "working", "limit", "approve", "watching") else [])
                    self.assertEqual(len(ids), len(set(ids)), (step, tap, ids))
                    self.assertLessEqual(self.call("monthUsed", got), 60)
                    self.assertTrue(to == "home" or not got["stands"] or got["look"] is not None, (step, tap, to))
                    self.assertTrue(not got["under"] or to in ("own", "ask", "goal", "budget"), (step, tap, to))
                    self.assertIn(to, taps)
                    after[to + json.dumps(got, sort_keys=True)] = (to, got)
            edge = list(after.values())
        self.assertGreater(seen, 1000)


if __name__ == "__main__":
    unittest.main()
