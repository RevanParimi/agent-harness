"""Five older points of the customer's screens (CUS-7), the part without a browser: work that the customer stops by hand, and what it cost.

ui/web/journey.js is run in node, as in tests/test_ui_home.py. The screens are driven in tests/test_ui_stop_browser.py.
"""
from __future__ import annotations

import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

import test_ui_home as H  # noqa: E402

BACKUP = (["pick", "backup"], "next", "start")


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Stop(unittest.TestCase):
    setUpClass = H.Home.__dict__["setUpClass"]
    call, walk, home, read = H.Home.call, H.Home.walk, H.Home.home, H.Home.read

    def stopped(self, *more):
        """A goal at work, stopped by hand, and what had been used by then."""
        step, state = self.walk(self.home(), "home", *BACKUP)
        self.assertEqual(step, "working")
        used = self.call("leg", state)["now"]
        return (*self.walk(state, step, "stop", *more), used)

    def test_it_stops_where_it_is_and_says_what_was_used(self):
        _, busy = self.walk(self.home(), "home", *BACKUP)
        used = self.call("leg", busy)["now"]
        self.assertTrue(0 < used < min(busy["limit"], self.call("used", busy)))
        says = self.call("stopSays", busy)
        for words in (self.call("tokens", used), self.call("dollars", used), "You pay for those either way", "kept"):
            self.assertIn(words, says)
        step, state = self.walk(busy, "working", "stop")
        self.assertEqual((step, state["end"], self.call("used", state)), ("receipt", "stopped", used))          # not the limit, and not what it would have taken

    def test_what_it_did_waits_at_home_and_its_use_counts_once(self):
        before = self.call("monthUsed", self.home())
        step, state, used = self.stopped("home")
        self.assertEqual((step, [k["goal"] for k in state["kept"]], state["stands"], state["done"]), ("home", ["backup"], None, ["mail"]))
        self.assertAlmostEqual(self.call("monthUsed", state), before + used, places=1)
        self.assertAlmostEqual(sum(r["n"] for r in self.call("where", state)), before + used, places=1)
        self.assertEqual(self.call("costOf", state["kept"][0]), used)

    def test_it_goes_on_from_there_and_ends_as_if_it_had_not_stopped(self):
        step, state, used = self.stopped("home", ["wait", 0])
        self.assertEqual((step, state["from"], state["halt"], state["stopped"], state["kept"], state["limit"]), ("working", used, None, False, [], 20))
        self.assertGreater(self.call("leg", state)["now"], used)
        # the same from the receipt, at once
        step, same, _ = self.stopped("on")
        self.assertEqual((step, same["from"], same["halt"], same["end"]), ("working", used, None, None))
        _, straight = self.walk(self.home(), "home", *BACKUP, "later", "home")
        _, state = self.walk(state, "working", "later", "home")
        self.assertEqual((state["stands"], self.call("monthUsed", state)), ("approve", self.call("monthUsed", straight)))

    def test_it_can_be_stopped_again_and_what_was_used_never_gets_less(self):
        _, state, used = self.stopped("home", ["wait", 0])
        _, again = self.walk(state, "working", "stop")
        self.assertGreater(again["halt"], used)
        _, home = self.walk(again, "receipt", "home")
        self.assertAlmostEqual(self.call("monthUsed", home), self.call("monthUsed", self.home()) + again["halt"], places=1)

    def test_work_that_was_paid_for_before_counts_only_what_came_after(self):
        _, state = self.walk(self.read(), "scan", "choose", "next", "start", "later", "live", "yes", "broke", "retry")
        paid, now = state["paid"], self.call("leg", state)["now"]
        self.assertGreater(now, paid)
        _, home = self.walk(state, "working", "stop", "home")
        self.assertEqual(self.call("monthUsed", home), now)
        # its older receipt knows that the work is kept
        self.assertTrue(home["kept"][0]["stopped"])

    def short(self, left):
        """A goal stopped by hand, of which the month has only so much left; at home."""
        _, state, used = self.stopped("home")
        log = [{**state["log"][0], "used": round(30 - left - used, 1)}]
        return {**state, "month": 30, "log": log}, used

    def test_a_month_with_too_little_room_asks_and_the_limit_never_goes_down_by_itself(self):
        state, used = self.short(3)
        step, asks = self.walk(state, "home", ["wait", 0])
        self.assertEqual((step, asks["limit"], asks["halt"], self.call("roomFor", asks)), ("limit", 20, used, round(used + 3, 1)))
        self.assertEqual(self.call("shortSays", asks)["asks"], "Your month has room for 3M more")
        self.assertIn("You had allowed 20M", self.call("shortSays", asks)["text"])
        step, on = self.walk(asks, "limit", "more")          # at their word
        self.assertEqual((step, on["limit"], on["from"], on["halt"]), ("working", round(used + 3, 1), used, None))
        # a new load shows the same question
        self.assertEqual(self.call("opened", "limit", asks)["state"], {**asks, "scanned": True})

    def test_a_month_with_no_room_says_so_and_the_goal_stays_stopped_by_hand(self):
        state, used = self.short(0)
        step, asks = self.walk(state, "home", ["wait", 0])
        self.assertEqual((step, self.call("shortSays", asks)["asks"], self.call("roomFor", asks)), ("limit", "Your month is used up", used))
        self.assertEqual(self.walk(asks, "limit", "more")[0], "limit")
        for acts in (["stop"], ["home"], ["usage", "home"]):          # left for later it is the same row as before
            step, back = self.walk(asks, "limit", *acts)
            self.assertEqual((step, back["stands"], [(k["halt"], k["limit"], k["stopped"]) for k in back["kept"]]), ("home", None, [(used, 20, True)]), acts)
            self.assertEqual(self.call("monthUsed", back), 30)

    def test_with_a_higher_month_the_whole_limit_is_back(self):
        state, used = self.short(0)
        _, asks = self.walk(state, "home", ["wait", 0])
        step, use = self.walk(asks, "limit", "usage")
        self.assertEqual((step, self.call("monthUsed", use)), ("usage", 30))
        self.assertIn([30, True], self.call("months", use))          # what it is not yet allowed to use counts for nothing
        step, more = self.walk(use, "usage", ["pick", 60], "save", "back")
        self.assertEqual((step, self.call("roomFor", more), self.call("shortSays", more)["title"]), ("limit", 20, "Let it go on?"))
        self.assertEqual(self.walk(more, "limit", "more")[1]["limit"], 20)

    def test_stopped_so_often_that_nothing_is_left_it_asks_as_at_its_limit(self):
        _, state, _ = self.stopped("home")
        state["kept"][0]["halt"] = 20
        step, on = self.walk(state, "home", ["wait", 0])
        self.assertEqual((step, on["halt"], on["limit"], self.call("raised", on)), ("limit", None, 20, 30))

    def test_what_was_live_once_is_not_said_never_to_have_been(self):
        _, state = self.walk(self.read(), "scan", "choose", "next", "start", "stop")
        self.assertEqual(self.call("wasLive", state), False)
        _, state = self.walk(self.read(), "scan", "choose", "next", "start", "later", "live", "yes", "broke", "retry", "stop")
        self.assertEqual(self.call("wasLive", state), True)

    def test_a_connection_cut_before_the_first_reading_had_read_nothing(self):
        both = {**self.call("start"), "by": "github", "code": "one", "repo": "crumb-orders", "cloud": True}
        told = lambda act: self.call("toldOf", self.walk(both, "connect", act)[1])
        self.assertEqual(told("offCode"), "GitHub is disconnected. It had read nothing.")
        self.assertIn("Authorized apps", told("offCloud"))
        self.assertNotIn("deleted", told("offCloud"))
        # what a second tap would do is said as what would be
        self.assertTrue(self.call("cutSays", self.home()).startswith("If you disconnect it, it can no longer read your code"))
        self.assertNotIn("Only", self.call("cutSays", self.home()))
        self.assertIn("Only maria@crumb.example can connect it again.", self.call("cutSays", {**self.home(), "codeBy": "maria@crumb.example"}))

    def test_a_no_at_github_leaves_the_change_with_whom_it_waits_for(self):
        _, state = self.walk(self.read(), "scan", "choose", "next", "start", "later", "live")
        self.assertIn("still waits for you", self.call("toldOf", self.walk(state, "github-live", "no")[1]))
        self.assertIn("still waits for the owner of crumb-orders", self.call("toldOf", self.walk(state, "github-live", "asked", "live", "no")[1]))

    def test_deleted_or_cut_off_it_keeps_what_was_used(self):
        _, state, used = self.stopped("home")
        month = self.call("monthUsed", state)
        _, gone = self.walk(state, "home", ["drop", 0])
        self.assertEqual((gone["kept"], self.call("monthUsed", gone), gone["log"][-1]["used"], gone["log"][-1]["halt"]), ([], month, used, used))
        self.assertEqual(self.call("toldOf", gone), f"Deleted. The {self.call('tokens', used)} tokens stay used.")
        _, cut = self.walk(state, "links", "offCode")
        self.assertEqual((cut["kept"], self.call("monthUsed", cut)), ([], month))

    def test_home_says_that_the_customer_stopped_it(self):
        _, state = self.walk(self.read(), "scan", "choose", "next", "start", "stop", "home")
        self.assertEqual(self.call("didSays", state), "Nothing finished yet. One goal was stopped by you.")
        self.assertIn("order emails may not arrive", self.call("homeSays", state)["title"])

    def test_home_says_for_whom_an_asked_change_waits(self):
        _, state = self.walk(self.read(), "scan", "choose", "next", "start", "later")
        self.assertIn("One goal waits for you.", self.call("didSays", self.walk(state, "approve", "home")[1]))
        self.assertIn("One goal waits for the owner of crumb-orders.", self.call("didSays", self.walk(state, "approve", "live", "asked", "home")[1]))

    def test_not_while_there_is_nothing_to_stop(self):
        _, busy = self.walk(self.home(), "home", *BACKUP)
        for state in ({**busy, "recheck": True}, {**busy, "key": "off"}):          # checks alone use nothing; without a key it stands still already
            self.assertEqual(self.walk(state, "working", "stop"), ("working", state))

    def test_an_address_opened_later_does_not_bring_the_stop_back(self):
        _, state, used = self.stopped()
        self.assertEqual(self.call("opened", "receipt", state)["state"]["halt"], used)          # a new load keeps it
        self.assertIsNone(self.call("opened", "working", state)["state"]["halt"])
        _, home, _ = self.stopped("home")
        self.assertEqual(self.call("opened", "home", home)["state"], home)
        _, fresh = self.walk(home, "home", ["pick", "speed"])
        self.assertIsNone(fresh["halt"])

    def test_the_month_in_dollars_with_what_may_still_come(self):
        _, state = self.walk(self.home(), "home", ["pick", "backup"], "next")
        self.assertEqual(self.call("costSays", state, self.call("ahead", state)["most"]), "about $6 of $26, up to $14")
        self.assertEqual(self.call("costSays", state), "about $6 of $26")


if __name__ == "__main__":
    unittest.main()
