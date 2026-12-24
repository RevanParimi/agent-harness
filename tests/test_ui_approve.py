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

    def two(self):
        """The emails and then the backup, both live."""
        return self.walk(self.home(), "home", ["pick", "backup"], "next", "start", "later", "live", "yes", "later", "home")[1]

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

    def test_what_touches_the_database_says_so(self):
        for goal in self.call("goals"):
            parts = [goal["part"], goal.get("also")]
            self.assertEqual("data" in parts, any(name.startswith(("data/", "backup/")) for name, *_ in goal["files"]), goal["id"])
        pickup = next(g for g in self.call("goals") if g["id"] == "pickup")
        self.assertIn("database gets one new field", " ".join(pickup["changes"]))
        self.assertIn("new field", pickup["stays"])

    def test_the_owner_is_told_which_change_to_take_back(self):
        _, state = self.walk(self.two(), "home", ["look", 0], "undo", "yes", "asked")
        self.assertIn("“Make the order emails arrive again, and tell me if they ever stop”, live since Wednesday", self.call("toldOf", state))
        self.assertNotIn("last change", self.call("toldOf", state))

    def test_every_goal_says_what_is_needed_for_a_yes(self):
        for goal in self.call("goals"):
            with self.subTest(goal["id"]):
                for key in ("today", "after", "risk", "why", "worst", "fault", "mended", "returns", "stays", "bill"):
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
        _, state = self.ready("live", "yes", "undo", "later", "wrong", ["typing", "Two came"], ["about", 1], "home", ["pick", "speed"], "next", "start", "later")
        self.assertEqual((state["goal"], state["note"], state["about"]), ("speed", "", []))

    def test_the_receipt_offers_only_what_its_end_allows(self):
        live = self.ready("live", "yes", "later")[1]
        for act in ("wrong", "retry"):
            self.assertEqual(self.walk(live, "receipt", act), ("receipt", live), act)
        undone = self.ready("live", "yes", "undo", "later", "wrong")[1]
        self.assertEqual(self.walk(undone, "sendback", "drop"), ("sendback", undone))          # it is not live any more: nothing to refuse

    def test_undo_is_one_tap_while_it_watches(self):
        step, state = self.ready("live", "yes", "undo")
        self.assertEqual((step, state["end"]), ("undoing", None))          # it takes two minutes, and says so
        self.assertEqual(self.walk(state, step, "later")[0], "receipt")
        # it is the newest one: what went live before it needs no test
        _, third = self.walk(self.two(), "home", ["pick", "speed"], "next", "start", "later", "live", "yes", "undo")
        self.assertEqual(self.walk(third, step, "later")[0], "receipt")
        self.assertEqual(self.walk(state, step, "later")[1]["end"], "undone")

    def test_an_undo_can_fail_and_says_so(self):
        step, state = self.ready("live", "yes", "undo", "fails")
        self.assertEqual((step, state["end"], state["told"]), ("watching", None, "stuck"))
        self.assertIn("Nothing was undone", self.call("toldOf", state))
        step, state = self.walk(self.home(), "home", ["look", 0], "undo", "yes", "yes", "fails")
        self.assertEqual((step, state["done"], state["log"][0]["end"], state["told"]), ("undo", ["mail"], "live", "stuck"))
        # with something newer live, that is why
        _, state = self.walk(self.two(), "home", ["look", 0], "undo", "yes", "yes", "fails")
        self.assertIn("“Back up the orders every night, and prove that a backup can be restored”, live since Thursday, needs this one. Undo that one first", self.call("toldOf", state))

    def test_with_something_newer_live_the_test_comes_before_the_undo(self):
        step, state = self.walk(self.two(), "home", ["look", 0], "undo", "yes", "yes")
        self.assertEqual((step, state["tested"]), ("undoing", False))
        step, state = self.walk(state, step, "later")
        self.assertEqual((step, state["tested"], state["done"]), ("undoing", True, ["mail", "backup"]))          # tested, nothing taken back yet
        _, stuck = self.walk(state, step, "fails")
        self.assertIn("the old version did not start", self.call("toldOf", stuck))
        self.assertFalse(self.walk(stuck, "undo", "yes", "yes")[1]["tested"])          # tried again, tested again
        step, state = self.walk(state, step, "later")
        self.assertEqual((step, state["done"]), ("receipt", ["backup"]))

    def test_a_change_that_waits_is_checked_again_after_an_undo(self):
        _, waits = self.walk(self.home(), "home", ["pick", "backup"], "next", "start", "later", "home")
        self.assertEqual(waits["stands"], "approve")
        step, state = self.walk(waits, "home", ["look", 0], "undo")
        self.assertIn("After the undo, the change that waits for you is checked again", self.call("undoSays", state)["others"])
        _, home = self.walk(state, step, "yes", "yes", "later", "home")
        self.assertEqual((home["stands"], home["recheck"], self.call("leg", home)["kind"]), ("working", True, "again"))          # nothing can go live unchecked
        self.assertEqual(self.call("monthUsed", home), self.call("monthUsed", waits))          # checks use no tokens
        step, open_ = self.walk(home, "home", "open")
        self.assertEqual(self.call("opened", step, open_)["state"], open_)
        self.assertTrue(self.walk(home, "home", ["pick", "speed"], "home")[1]["recheck"])          # also after another goal was looked at
        for step, state in (self.walk(open_, step, "later"), self.walk(home, "home", "later", "open")):
            self.assertEqual((step, state["recheck"]), ("approve", False))

    def test_an_old_receipt_knows_what_came_after_it(self):
        _, undone = self.ready("live", "yes", "undo", "later", "home")
        look = lambda state: self.call("sequel", self.walk(state, "home", ["look", 0])[1])
        self.assertIsNone(look(undone))
        _, busy = self.walk(undone, "home", ["wait", 0], ["send", "x"], "home")
        self.assertEqual(look(busy), {"live": False, "at": None, "since": None, "stands": "working"})
        self.assertEqual(look(self.walk(busy, "home", "later")[1])["stands"], "approve")          # it waits for the customer, not for the harness
        _, watched = self.walk(busy, "home", "later", "open", "live", "yes", "home")
        self.assertEqual(look(watched), {"live": True, "at": None, "since": None, "stands": "watching"})
        _, live = self.walk(watched, "home", "later")
        self.assertEqual(look(live), {"live": True, "at": 1, "since": "Thursday", "stands": None})
        step, state = self.walk(live, "home", ["look", 0], "newer")
        self.assertEqual((step, state["look"]), ("receipt", 1))
        # another goal, at work or live, is not what came of this one; nor is an end that is not live
        _, other = self.walk(undone, "home", ["pick", "backup"], "next", "start", "home")
        self.assertIsNone(look(other))
        _, other = self.walk(other, "home", "later", "open", "live", "yes", "home", "later")
        self.assertIsNone(look(other))
        _, twice = self.walk(busy, "home", "later", "open", "live", "yes", "undo", "later", "home")
        self.assertIsNone(look(twice))
        # nothing came after the last one
        self.assertIsNone(self.call("sequel", state))

    def test_an_undo_says_that_the_app_is_as_it_was_only_when_nothing_else_is_live(self):
        alone = self.ready("live", "yes", "undo", "later")[1]
        self.assertTrue(self.call("asBefore", alone))
        _, beside = self.walk(self.two(), "home", ["look", 0], "undo", "yes", "yes", "later", "later")
        self.assertFalse(self.call("asBefore", beside))
        _, again = self.walk(beside, "receipt", "home", ["wait", 0], "not")          # taken up again, and left
        self.assertFalse(self.call("asBefore", again))
        _, watched = self.walk(self.home(), "home", ["pick", "backup"], "next", "start", "later", "live", "yes", "home", ["look", 0], "undo", "yes", "yes", "later", "later")
        self.assertEqual(watched["stands"], "watching")
        self.assertFalse(self.call("asBefore", watched))

    def test_home_does_not_say_that_the_customer_asked_when_it_put_its_own_fault_right(self):
        _, home = self.ready("live", "yes", "broke", "retry", "later", "home")
        self.assertEqual(self.call("homeSays", home)["asks"], "Put right. It waits for you.")
        _, home = self.ready("back", ["send", "x"], "later", "home")
        self.assertEqual(self.call("homeSays", home)["asks"], "Changed as you asked. It waits for you.")

    def test_after_that_github_is_asked_first(self):
        live = self.ready("live", "yes", "later")[1]
        self.assertEqual(self.walk(live, "receipt", "undo")[0], "undo")
        step, state = self.walk(live, "receipt", "undo", "not")
        self.assertEqual((step, state["end"]), ("receipt", "live"))
        for act, told in (("no", "no-undo"), ("asked", "asked-undo")):
            step, state = self.walk(live, "receipt", "undo", "yes", act)
            self.assertEqual((step, state["end"], state["told"]), ("undo", "live", told))
        self.assertEqual(self.walk(live, "undo", "home")[1]["done"], ["mail"])
        step, state = self.walk(live, "receipt", "undo", "yes", "yes", "later")
        self.assertEqual((step, state["end"]), ("receipt", "undone"))
        step, state = self.walk(state, "receipt", "home")
        self.assertEqual((state["done"], [e["end"] for e in state["log"]]), ([], ["undone"]))

    def test_a_past_change_is_undone_from_its_receipt(self):
        step, state = self.walk(self.home(), "home", ["look", 0], "undo", "yes", "yes", "later")
        self.assertEqual((step, state["look"], state["done"], [e["end"] for e in state["log"]]), ("receipt", 0, [], ["undone"]))
        self.assertEqual(self.call("monthUsed", state), 13.2)
        step, state = self.walk(state, "receipt", "home")
        self.assertIn("emails do not go out", self.call("homeSays", state)["title"])          # what it mended is broken again
        # it is not there twice, and cannot be undone twice
        self.assertEqual(self.walk(state, "home", ["look", 0], "undo")[0], "receipt")

    def test_a_past_change_can_be_undone_while_another_goal_is_at_work(self):
        _, busy = self.walk(self.home(), "home", ["pick", "backup"], "next", "start", "home")
        step, state = self.walk(busy, "home", ["look", 0], "undo", "yes", "yes", "later", "home")
        self.assertEqual((step, state["stands"], state["goal"], state["done"], state["look"]), ("home", "working", "backup", [], None))
        self.assertIn("another goal", self.call("undoSays", self.walk(busy, "home", ["look", 0], "undo")[1])["others"])

    def test_the_undo_page_says_whether_other_changes_stay(self):
        alone = self.walk(self.home(), "home", ["look", 0], "undo")[1]
        self.assertIsNone(self.call("undoSays", alone)["others"])
        _, two = self.walk(self.home(), "home", ["pick", "backup"], "next", "start", "later", "live", "yes", "later", "home", ["look", 0], "undo")
        # something newer stands on it: it is tested without this one first
        self.assertIn("first tests your app without this one", self.call("undoSays", two)["others"])
        # one that is still being watched is live too
        watched = self.walk(self.home(), "home", ["pick", "backup"], "next", "start", "later", "live", "yes", "home", ["look", 0], "undo")[1]
        self.assertIn("first tests your app without this one", self.call("undoSays", watched)["others"])
        self.assertNotIn("working on another goal", self.call("undoSays", watched)["others"])
        # not one that is undone itself
        _, gone = self.walk(self.two(), "home", ["look", 1], "undo", "yes", "yes", "later", "home", ["look", 0], "undo")
        self.assertIsNone(self.call("undoSays", gone)["others"])
        # the newest one takes nothing with it
        self.assertIn("Everything else it did stays live", self.call("undoSays", self.walk(self.two(), "home", ["look", 1], "undo")[1])["others"])
        self.assertTrue(self.call("undoSays", two)["watches"])
        self.assertFalse(self.call("undoSays", {**alone, "cloud": False})["watches"])

    def test_after_an_undo_the_customer_can_say_what_was_wrong(self):
        undone = self.ready("live", "yes", "undo", "later")[1]
        step, state = self.walk(undone, "receipt", "wrong")
        self.assertEqual(step, "sendback")
        self.assertEqual(self.walk(state, step, "not")[0], "receipt")          # not "it waits for you": they had undone it
        self.assertEqual(self.walk(state, step, "not")[1]["end"], "undone")
        step, home = self.walk(state, step, "home")
        self.assertEqual((step, home["stands"], [e["end"] for e in home["log"]]), ("home", None, ["undone"]))
        self.assertEqual(self.walk(home, step, ["wait", 0], "home")[1]["log"], home["log"])          # looked at again, it is not logged again
        step, state = self.walk(state, "sendback", ["send", "Two came"], "later")
        self.assertEqual((step, state["end"], state["sent"]), ("approve", None, 1))
        # a past one waits at home
        self.assertEqual(self.walk(self.home(), "home", ["look", 0], "undo", "yes", "yes", "later", "wrong")[0], "receipt")

    # ---- something breaks ----

    def test_work_that_was_undone_or_broke_waits_at_home_with_what_was_paid_for_it(self):
        for acts, fell in ((["undo", "later", "home"], "undone"), (["undo", "later", "wrong", ["typing", "Two came"], "home"], "undone"), (["broke", "home"], "broke")):
            _, home = self.ready("live", "yes", *acts)
            self.assertEqual([(k["goal"], k["fell"], k["paid"]) for k in home["kept"]], [("mail", fell, 13.2)])
            self.assertEqual(self.call("monthUsed", home), 13.2)          # once, not twice
            self.assertNotIn("mail", [g["id"] for g in self.call("choices", home)])          # it is not begun from zero beside it
            step, on = self.walk(home, "home", ["wait", 0])
            if fell == "undone":
                self.assertEqual((step, on["note"]), ("sendback", home["kept"][0]["note"]))
                step, on = self.walk(on, step, ["send", "Two came"])
            else:
                self.assertEqual(step, "receipt")          # what broke, and what putting it right uses, before anything is spent
                self.assertEqual(self.walk(on, step, "home")[1]["log"], home["log"])
                step, on = self.walk(on, step, "retry")
            self.assertEqual((step, on["sent"], on["from"], on["end"], on["fell"]), ("working", 1, 13.2, None, None))
            _, done = self.walk(on, step, "later", "live", "yes", "later", "home")
            self.assertEqual(([e["end"] for e in done["log"]], done["done"], done["kept"]), ([fell, "live"], ["mail"], []))
            self.assertEqual(self.call("monthUsed", done), 15.3)
        # a past one too
        _, home = self.walk(self.home(), "home", ["look", 0], "undo", "yes", "yes", "later", "home")
        self.assertEqual([(k["goal"], k["fell"], k["paid"]) for k in home["kept"]], [("mail", "undone", 13.2)])
        self.assertEqual(self.call("monthUsed", home), 13.2)

    def test_what_was_undone_or_broke_is_logged_also_when_it_goes_on_at_once(self):
        for acts, fell in ((["undo", "later", "wrong", ["send", "x"]], "undone"), (["broke", "retry"], "broke")):
            _, done = self.ready("live", "yes", *acts, "later", "live", "yes", "later", "home")
            self.assertEqual([(e["end"], e["used"], e["paid"]) for e in done["log"]], [(fell, 13.2, 0), ("live", 15.3, 13.2)])
            self.assertEqual(self.call("monthUsed", done), 15.3)

    def test_kept_work_is_deleted_only_from_its_own_card_and_stays_paid(self):
        _, home = self.ready("live", "yes", "undo", "later", "home")
        step, gone = self.walk(home, "home", ["drop", 0])
        self.assertEqual((step, gone["kept"], gone["taken"], gone["log"]), ("home", [], None, home["log"]))
        self.assertEqual(self.call("monthUsed", gone), 13.2)
        self.assertIn("13.2M tokens stay used", self.call("toldOf", gone))
        self.assertIn("mail", [g["id"] for g in self.call("choices", gone)])

    def test_kept_work_does_not_go_on_beside_another_goal_nor_past_the_month(self):
        _, home = self.ready("live", "yes", "broke", "home", ["pick", "backup"], "next", "start", "home")
        self.assertEqual(self.walk(home, "home", ["wait", 0])[0], "home")
        _, home = self.ready("live", "yes", "broke", "home")
        full = {**home, "log": [{**home["log"][0], "used": 59}], "kept": [{**home["kept"][0], "paid": 13.2}]}          # 1M left
        step, on = self.walk(full, "home", ["wait", 0], "retry")
        self.assertEqual((step, on["limit"]), ("working", 14.2))
        step, on = self.walk(on, step, "later")
        self.assertEqual(step, "limit")
        self.assertLessEqual(self.call("raised", on), 14.2)
        for way in (["home"], ["stop", "home"]):          # asked, or stopped there: what was paid before counts once
            self.assertEqual(self.call("monthUsed", self.walk(on, step, *way)[1]), 60, way)
        # with room in the month it can go up by that room, on top of what was paid
        some = {**home, "log": [{**home["log"][0], "used": 50}], "kept": [{**home["kept"][0], "limit": 14}]}          # 10M left
        step, on = self.walk(some, "home", ["wait", 0], "retry", "later")
        self.assertEqual((step, self.call("raised", on)), ("limit", 23))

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
        # words that were written and never sent are still there
        _, noted = self.ready("back", ["typing", "Say sorry"], "not", "live", "yes", "broke", "retry", "later", "back")
        self.assertEqual(noted["note"], "Say sorry")
        # its own finding is never shown as the customer's words
        self.assertNotIn("your words", self.call("changed", again)[0])
        _, home = self.walk(state, "receipt", "home")
        self.assertEqual((home["done"], [e["end"] for e in home["log"]]), ([], ["broke"]))

    # ---- an address, Back and a new load ----

    def test_each_new_screen_keeps_its_state_over_a_new_load(self):
        for acts, step in ((["back", ["typing", "Say sorry"], ["about", 1]], "sendback"), (["live"], "github-live"), (["live", "yes", "later", "undo"], "undo"),
                           (["live", "yes", "later", "undo", "yes"], "github-undo"), (["live", "yes", "undo"], "undoing"), (["live", "yes", "later", "undo", "yes", "yes"], "undoing"), (["live", "yes", "undo", "later", "wrong"], "sendback"), (["live", "yes", "broke"], "receipt")):
            got, state = self.ready(*acts)
            self.assertEqual(got, step)
            self.assertEqual(self.call("opened", step, state), {"step": step, "state": state}, acts)
        _, past = self.walk(self.home(), "home", ["look", 0], "undo")
        for step in ("undo", "github-undo", "undoing"):
            self.assertEqual(self.call("opened", step, past)["state"], past)
        # work taken up again keeps its place in the log
        for acts in (["undo", "later", "home", ["wait", 0]], ["broke", "home", ["wait", 0]]):
            step, state = self.ready("live", "yes", *acts)
            self.assertEqual(self.call("opened", step, state)["state"], state)

    def test_an_address_of_these_screens_never_shows_more_used_than_allowed(self):
        low = {**self.read(), "limit": 10}
        for step in ("sendback", "github-live", "undo", "github-undo"):
            got = self.call("opened", step, low)["state"]
            self.assertLessEqual(self.call("used", got), got["limit"], step)
            self.assertEqual(got["end"], "live" if "undo" in step else None)

    def test_a_change_that_is_undone_opens_as_its_receipt(self):
        _, state = self.walk(self.home(), "home", ["look", 0], "undo", "yes", "yes", "later")
        for step in ("receipt", "undo", "github-undo", "undoing"):
            self.assertEqual(self.call("opened", step, state), {"step": "receipt", "state": state})

    def test_words_kept_by_an_older_version_are_no_state(self):
        state = {**self.ready(), "sent": 1, "said": ["Say sorry"]}
        self.assertEqual(self.call("opened", "approve", state)["state"]["said"], [])

    def test_every_state_that_a_question_leads_to_can_be(self):
        """Every tap from the question, six deep: nothing live without a yes at GitHub, no goal twice, the month kept."""
        taps = {"approve": ["live", "back", "home"], "sendback": [["send", "x"], "not", "drop", "home", ["about", 0]], "github-live": ["yes", "no", "asked"], "working": ["later", "home"],
                "watching": ["later", "undo", "broke", "home"], "receipt": ["undo", "wrong", "retry", "home"], "undo": ["yes", "not", "home"], "github-undo": ["yes", "no", "asked"], "undoing": ["later", "fails"],
                "limit": ["more", "stop", "home"], "home": ["open", "later", ["look", 0], ["wait", 0], ["drop", 0], ["pick", "speed"]], "goal": ["home", "next"], "budget": ["start", "home"]}
        seen, edge = 0, [("approve", self.ready()), ("approve", self.walk(self.home(), "home", ["pick", "backup"], "next", "start", "later")[1])]
        for _ in range(6):
            after = {}
            for step, state in edge:
                for tap in taps[step]:
                    to, got = self.walk(state, step, tap)
                    seen += 1
                    self.assertIn(to, taps, (step, tap))
                    if to == "watching" and step not in ("home", "watching", "undoing"):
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
