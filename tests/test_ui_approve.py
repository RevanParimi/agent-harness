"""Approvals (CUS-4): what the customer is told before a yes, the right to write asked at GitHub, sending back, refusing, undoing, and what broke.

ui/web/journey.js is run in node, as in tests/test_ui_journey.py. The screens are driven in tests/test_ui_approve_browser.py.
"""
from __future__ import annotations

import json
import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

import test_ui_home as H  # noqa: E402

READY = ["choose", "next", "start", "later"]          # from the scan to the question


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Approve(unittest.TestCase):
    setUpClass = H.Home.__dict__["setUpClass"]
    call, walk, home, read = H.Home.call, H.Home.walk, H.Home.home, H.Home.read

    def ready(self, *more):
        """The order emails, waiting for a yes."""
        step, state = self.walk(self.read(), "scan", *READY)
        self.assertEqual(step, "approve")
        return self.walk(state, step, *more) if more else state

    # ---- the yes ----

    def test_nothing_goes_live_before_github_gave_the_right_to_write(self):
        self.assertEqual(self.ready("live")[0], "github-live")
        self.assertEqual(self.ready("live", "yes")[0], "watching")
        step, state = self.ready("live", "no")
        self.assertEqual((step, state["told"]), ("approve", "no-write"))
        self.assertIn("Nothing went live", self.call("toldOf", state))
        step, state = self.ready("live", "asked")          # the owner of the repository has to say yes
        self.assertEqual((step, state["told"]), ("approve", "asked-write"))
        self.assertIn("owner", self.call("toldOf", state))

    def test_railway_comes_before_github_where_it_is_missing(self):
        self.assertEqual(self.walk({**self.ready(), "cloud": False}, "approve", "live")[0], "railway")
        step, state = self.walk({**self.ready(), "cloud": False}, "approve", "live", "yes", "live", "yes")
        self.assertEqual((step, state["cloud"]), ("watching", True))

    def test_the_page_at_github_says_that_its_right_is_wider_than_our_promise(self):
        away = self.call("AWAY")
        for page in ("github-live", "github-undo"):
            words, means = away[page]["says"][0]
            self.assertIn("write", words.lower())
            self.assertIn("any change", means)          # GitHub's right is for the whole repository
            self.assertIn("30 minutes", means)

    def test_every_goal_says_what_is_needed_for_a_yes(self):
        for goal in self.call("goals"):
            with self.subTest(goal["id"]):
                for key in ("today", "after", "risk", "why", "worst", "fault", "returns", "stays", "bill"):
                    self.assertTrue(goal[key], key)
                self.assertIn(goal["risk"], ("Low", "Medium", "High"))
                # every line of "it is done when" has its own proof, so that none is left out unseen
                self.assertEqual(len(goal["proved"]), len(goal["doneWhen"]))
                self.assertTrue(goal["files"])
                for name, more, less in goal["files"]:
                    self.assertTrue(name and more + less > 0)

    # ---- sending back ----

    def test_sending_back_needs_words_and_loses_none(self):
        step, state = self.ready("back")
        self.assertEqual(step, "sendback")
        for nothing in ("", "  \n"):
            step, got = self.walk(state, "sendback", ["send", nothing])
            self.assertEqual((step, got["told"], got["sent"]), ("sendback", "no-words", 0))
        # what is written stays, also over "not now" and home
        step, state = self.walk(state, "sendback", ["typing", "Say sorry"], ["about", 1], "not", "home", "open", "back")
        self.assertEqual((step, state["note"], state["about"]), ("sendback", "Say sorry", [1]))
        # and is gone once it is sent
        step, state = self.walk(state, "sendback", ["send", " Say sorry "])
        self.assertEqual((step, state["note"], state["about"], state["sent"]), ("working", "", [], 1))
        self.assertEqual(state["said"], [{"text": "Say sorry", "about": [self.call("goalOf", state)["changes"][1]]}])

    def test_what_it_is_about_is_ticked_and_unticked(self):
        _, state = self.ready("back", ["about", 2], ["about", 0], ["about", 2])
        self.assertEqual(state["about"], [0])
        self.assertEqual(self.ready("back", ["about", 2], ["about", 0])[1]["about"], [0, 2])          # in the order of the list
        self.assertEqual(self.walk(state, "sendback", ["about", 9])[1]["about"], [0])          # not on the list

    def test_the_second_time_the_customers_own_words_can_be_what_is_wrong(self):
        step, state = self.ready("back", ["send", "Say sorry"], "later")
        self.assertEqual(step, "approve")
        lines = self.call("changed", state)
        self.assertIn("Say sorry", lines[0])
        self.assertEqual(lines[1:], self.call("goalOf", state)["changes"])
        _, state = self.walk(state, "approve", "back", ["about", 0], ["send", "Nicer"])
        self.assertEqual((state["sent"], len(state["said"]), state["said"][1]["about"]), (2, 2, [lines[0]]))

    def test_sending_back_says_what_it_uses_and_when_the_limit_is_too_low(self):
        _, state = self.ready("back")
        says = self.call("backSays", state)
        for words in ("2.1M", "13.2M", "15.3M", "20M"):
            self.assertIn(words, says)
        self.assertNotIn("stop", says)
        self.assertIn("stops at 15M", self.call("backSays", {**state, "limit": 15}))
        # and so it does
        self.assertEqual(self.walk({**state, "limit": 15}, "sendback", ["send", "x"], "later")[0], "limit")

    # ---- not at all ----

    def test_a_change_can_be_refused_for_good(self):
        step, state = self.ready("back", "drop")
        self.assertEqual((step, state["stands"], state["done"], state["told"]), ("home", None, [], "left"))
        self.assertEqual([(e["goal"], e["end"], e["used"]) for e in state["log"]], [("mail", "dropped", 13.2)])
        self.assertIn("13.2M", self.call("toldOf", state))
        self.assertEqual(self.call("monthUsed", state), 13.2)          # what was used stays used
        self.assertIn("mail", [g["id"] for g in self.call("choices", state)])          # and the goal can be given again
        self.assertIn("emails do not go out", self.call("homeSays", state)["title"])

    # ---- undoing ----

    def test_what_is_written_belongs_to_its_goal(self):
        # another goal is looked at, and the first one comes back with its words
        _, state = self.ready("back", ["typing", "Say sorry"], ["about", 1], "home", ["pick", "speed"])
        self.assertEqual((state["note"], state["about"]), ("", []))
        _, state = self.walk(state, "goal", "home", "open", "back")
        self.assertEqual((state["goal"], state["note"], state["about"]), ("mail", "Say sorry", [1]))
        # a goal that was left with words never sent does not hand them to the next
        _, state = self.ready("live", "yes", "undo", "wrong", ["typing", "Two came"], ["about", 1], "home", ["pick", "speed"], "next", "start", "later")
        self.assertEqual((state["goal"], state["note"], state["about"]), ("speed", "", []))

    def test_the_receipt_offers_only_what_its_end_allows(self):
        live = self.ready("live", "yes", "later")[1]
        for act in ("wrong", "retry"):
            self.assertEqual(self.walk(live, "receipt", act), ("receipt", live), act)
        undone = self.ready("live", "yes", "undo", "wrong")[1]
        self.assertEqual(self.walk(undone, "sendback", "drop"), ("sendback", undone))          # it is not live any more: nothing to refuse

    def test_undo_is_one_tap_while_it_watches(self):
        step, state = self.ready("live", "yes", "undo")
        self.assertEqual((step, state["end"]), ("receipt", "undone"))

    def test_after_that_github_is_asked_first(self):
        live = self.ready("live", "yes", "later")[1]
        self.assertEqual(self.walk(live, "receipt", "undo")[0], "undo")
        step, state = self.walk(live, "receipt", "undo", "not")
        self.assertEqual((step, state["end"]), ("receipt", "live"))
        for act, told in (("no", "no-undo"), ("asked", "asked-undo")):
            step, state = self.walk(live, "receipt", "undo", "yes", act)
            self.assertEqual((step, state["end"], state["told"]), ("undo", "live", told))
        self.assertEqual(self.walk(live, "undo", "home")[1]["done"], ["mail"])
        step, state = self.walk(live, "receipt", "undo", "yes", "yes")
        self.assertEqual((step, state["end"]), ("receipt", "undone"))
        step, state = self.walk(state, "receipt", "home")
        self.assertEqual((state["done"], [e["end"] for e in state["log"]]), ([], ["undone"]))

    def test_a_past_change_is_undone_from_its_receipt(self):
        step, state = self.walk(self.home(), "home", ["look", 0], "undo", "yes", "yes")
        self.assertEqual((step, state["look"], state["done"], [e["end"] for e in state["log"]]), ("receipt", 0, [], ["undone"]))
        self.assertEqual(self.call("monthUsed", state), 13.2)
        step, state = self.walk(state, "receipt", "home")
        self.assertIn("emails do not go out", self.call("homeSays", state)["title"])          # what it mended is broken again
        # it is not there twice, and cannot be undone twice
        self.assertEqual(self.walk(state, "home", ["look", 0], "undo")[0], "receipt")

    def test_a_past_change_can_be_undone_while_another_goal_is_at_work(self):
        _, busy = self.walk(self.home(), "home", ["pick", "backup"], "next", "start", "home")
        step, state = self.walk(busy, "home", ["look", 0], "undo", "yes", "yes", "home")
        self.assertEqual((step, state["stands"], state["goal"], state["done"], state["look"]), ("home", "working", "backup", [], None))
        self.assertIn("another goal", self.call("undoSays", self.walk(busy, "home", ["look", 0], "undo")[1])["others"])

    def test_the_undo_page_says_whether_other_changes_stay(self):
        alone = self.walk(self.home(), "home", ["look", 0], "undo")[1]
        self.assertIsNone(self.call("undoSays", alone)["others"])
        _, two = self.walk(self.home(), "home", ["pick", "backup"], "next", "start", "later", "live", "yes", "later", "home", ["look", 0], "undo")
        self.assertIn("stays live", self.call("undoSays", two)["others"])
        self.assertTrue(self.call("undoSays", two)["watches"])
        self.assertFalse(self.call("undoSays", {**alone, "cloud": False})["watches"])

    def test_after_an_undo_the_customer_can_say_what_was_wrong(self):
        undone = self.ready("live", "yes", "undo")[1]
        step, state = self.walk(undone, "receipt", "wrong")
        self.assertEqual(step, "sendback")
        self.assertEqual(self.walk(state, step, "not")[0], "receipt")          # not "it waits for you": they had undone it
        self.assertEqual(self.walk(state, step, "not")[1]["end"], "undone")
        step, home = self.walk(state, step, "home")
        self.assertEqual((step, home["stands"], [e["end"] for e in home["log"]]), ("home", None, ["undone"]))
        step, state = self.walk(state, "sendback", ["send", "Two came"], "later")
        self.assertEqual((step, state["end"], state["sent"]), ("approve", None, 1))
        # a past one has no copy to go on from
        self.assertEqual(self.walk(self.home(), "home", ["look", 0], "undo", "yes", "yes", "wrong")[0], "receipt")

    # ---- something breaks ----

    def test_what_breaks_is_put_back_by_itself_and_can_be_put_right(self):
        step, state = self.ready("live", "yes", "broke")
        self.assertEqual((step, state["end"]), ("receipt", "broke"))
        self.assertEqual(self.walk(state, "receipt", "undo")[0], "receipt")          # nothing is live any more
        minutes = {r["id"]: r["minutes"] for r in self.call("clock", state)}
        self.assertEqual(minutes["watching"], 4)
        fault = self.call("goalOf", state)["fault"]
        step, again = self.walk(state, "receipt", "retry")
        self.assertEqual((step, again["end"], again["sent"], again["said"]), ("working", None, 1, [{"text": fault, "about": [], "it": True}]))
        self.assertGreater(self.call("leg", again)["now"], 13.2)
        # its own finding is never shown as the customer's words
        self.assertNotIn("your words", self.call("changed", again)[0])
        _, home = self.walk(state, "receipt", "home")
        self.assertEqual((home["done"], [e["end"] for e in home["log"]]), ([], ["broke"]))

    # ---- an address, Back and a new load ----

    def test_each_new_screen_keeps_its_state_over_a_new_load(self):
        for acts, step in ((["back", ["typing", "Say sorry"], ["about", 1]], "sendback"), (["live"], "github-live"), (["live", "yes", "later", "undo"], "undo"),
                           (["live", "yes", "later", "undo", "yes"], "github-undo"), (["live", "yes", "undo", "wrong"], "sendback"), (["live", "yes", "broke"], "receipt")):
            got, state = self.ready(*acts)
            self.assertEqual(got, step)
            self.assertEqual(self.call("opened", step, state), {"step": step, "state": state}, acts)
        _, past = self.walk(self.home(), "home", ["look", 0], "undo")
        for step in ("undo", "github-undo"):
            self.assertEqual(self.call("opened", step, past)["state"], past)

    def test_an_address_of_these_screens_never_shows_more_used_than_allowed(self):
        low = {**self.read(), "limit": 10}
        for step in ("sendback", "github-live", "undo", "github-undo"):
            got = self.call("opened", step, low)["state"]
            self.assertLessEqual(self.call("used", got), got["limit"], step)
            self.assertEqual(got["end"], "live" if "undo" in step else None)

    def test_a_change_that_is_undone_opens_as_its_receipt(self):
        _, state = self.walk(self.home(), "home", ["look", 0], "undo", "yes", "yes")
        for step in ("receipt", "undo", "github-undo"):
            self.assertEqual(self.call("opened", step, state), {"step": "receipt", "state": state})

    def test_words_kept_by_an_older_version_are_no_state(self):
        state = {**self.ready(), "sent": 1, "said": ["Say sorry"]}
        self.assertEqual(self.call("opened", "approve", state)["state"]["said"], [])

    def test_every_state_that_a_question_leads_to_can_be(self):
        """Every tap from the question, six deep: nothing live without a yes at GitHub, no goal twice, the month kept."""
        taps = {"approve": ["live", "back", "home"], "sendback": [["send", "x"], "not", "drop", "home", ["about", 0]], "github-live": ["yes", "no", "asked"], "working": ["later", "home"],
                "watching": ["later", "undo", "broke", "home"], "receipt": ["undo", "wrong", "retry", "home"], "undo": ["yes", "not", "home"], "github-undo": ["yes", "no", "asked"],
                "limit": ["more", "stop", "home"], "home": ["open", "later", ["look", 0], ["pick", "speed"]], "goal": ["home", "next"], "budget": ["start", "home"]}
        seen, edge = 0, [("approve", self.ready()), ("approve", self.walk(self.home(), "home", ["pick", "backup"], "next", "start", "later")[1])]
        for _ in range(6):
            after = {}
            for step, state in edge:
                for tap in taps[step]:
                    to, got = self.walk(state, step, tap)
                    seen += 1
                    self.assertIn(to, taps, (step, tap))
                    if to == "watching" and step not in ("home", "watching"):
                        self.assertEqual(step, "github-live")
                    ids = [k["goal"] for k in got["kept"]] + got["done"] + ([got["goal"]] if got["stands"] or to in ("budget", "working", "limit", "approve", "sendback", "watching") else [])
                    self.assertEqual(len(ids), len(set(ids)), (step, tap, ids))
                    self.assertEqual(sorted(got["done"]), sorted(e["goal"] for e in got["log"] if e["end"] == "live"), (step, tap))
                    self.assertLessEqual(self.call("monthUsed", got), 60)
                    after[to + json.dumps(got, sort_keys=True)] = (to, got)
            edge = list(after.values())
        self.assertGreater(seen, 800)


if __name__ == "__main__":
    unittest.main()
