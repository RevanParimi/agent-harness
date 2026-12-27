"""The customer's settings (CUS-5): who may do what, what is connected and how that ends, and the limit for a month.

ui/web/journey.js is run in node, as in tests/test_ui_journey.py. The screens are driven in tests/test_ui_settings_browser.py.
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

INES, NOOR = "ines@crumb.example", "noor@crumb.example"
BACKUP = [["pick", "backup"], "next", "start"]          # from home to the work


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Settings(unittest.TestCase):
    setUpClass = H.Home.__dict__["setUpClass"]
    call, walk, home, read = H.Home.call, H.Home.walk, H.Home.home, H.Home.read

    def team(self, *people, **more):
        """Home, with these people here: (address, role), and "waits" for one who has not come yet."""
        state = self.home(**more)
        for mail, role, *waits in people:
            step, state = self.walk(state, "invite", ["role", role if role != "own" else "decide"], ["send", mail])
            self.assertEqual(step, "people")
            if not waits:
                _, state = self.walk(state, "people", ["open", mail], "accept", *([["role", "own"], "save"] if role == "own" else []), "back")
        return {**state, "told": None}

    def role(self, state, mail):
        return next(p["role"] for p in state["people"] if p["mail"] == mail)

    # ---- the way there ----

    def test_settings_open_from_home_and_every_screen_leads_back(self):
        home = self.home()
        for name in ("people", "links", "usage", "account"):
            with self.subTest(name):
                step, state = self.walk(home, "home", "settings", name)
                self.assertEqual(step, name)
                self.assertEqual(self.walk(state, step, "back"), ("settings", {**home, "back": None}))
        self.assertEqual(self.walk(home, "home", "settings", "home"), ("home", home))
        self.assertEqual(self.walk(home, "home", "settings", "people", "invite", "back", "back", "home"), ("home", home))

    def test_the_first_sentence_says_who_decides_and_what_it_may_do_now(self):
        says = lambda state: self.call("settingsSays", state)["title"]
        self.assertEqual(says(self.home()), "Only you decide, and it can only read")
        self.assertEqual(says(self.team((INES, "suggest"), (NOOR, "decide", "waits"))), "Only you decide, and it can only read")
        self.assertEqual(says(self.team((INES, "decide"))), "Two people decide, and it can only read")
        busy = self.walk(self.home(), "home", *BACKUP, "home")[1]
        self.assertEqual(says(busy), "Only you decide, and it changes only its own copy")
        self.assertEqual(says({**busy, "stands": "watching"}), "Only you decide, and one change is live and being watched")
        self.assertEqual(says(self.walk(self.home(), "links", "offCode")[1]), "Only you decide, and it cannot see your code")

    def test_each_row_says_how_it_stands(self):
        rows = self.call("settingsSays", self.home())
        self.assertEqual((rows["people"], rows["links"], rows["usage"]), ("Only you", "GitHub and Railway. The key for the model works", "13.2M of 60M tokens used this month, about $6 of $26"))
        rows = self.call("settingsSays", self.team((INES, "look"), (NOOR, "decide", "waits"), month=90))
        self.assertEqual((rows["people"], rows["usage"]), ("You and one other. One invitation is not answered", "13.2M of 90M tokens used this month, about $6 of $39"))
        self.assertEqual(self.call("settingsSays", self.team((INES, "look", "waits")))["people"], "Only you. One invitation is not answered")
        self.assertEqual(self.call("settingsSays", self.home(cloud=False))["links"], "GitHub. Railway is not connected. The key for the model works")
        self.assertEqual(self.call("settingsSays", self.home(cloud=False, lost="Wednesday"))["links"], "GitHub. Railway no longer lets it in. The key for the model works")
        self.assertEqual(self.call("settingsSays", self.walk(self.home(), "links", "offCode")[1])["links"], "Railway. GitHub is not connected. The key for the model works")
        for key, words in (("off", "No key for the model"), ("refused", "The key for the model no longer works"), ("full", "Your limit at Anthropic is reached")):
            self.assertEqual(self.call("settingsSays", self.home(key=key))["links"], "GitHub and Railway. " + words)

    # ---- people and roles ----

    def test_each_role_can_do_all_of_the_one_below_and_more(self):
        roles = self.call("ROLES")
        self.assertEqual([r["id"] for r in roles], ["own", "decide", "suggest", "look"])
        for role in roles:
            self.assertTrue(role["name"] and role["can"] and role["says"] and role["let"])
        self.assertTrue(all(r["can"].startswith("Also ") for r in roles[:-1]))

    def test_an_invitation_gives_the_least_unless_more_is_chosen_and_nobody_is_in_before_they_come(self):
        step, state = self.walk(self.home(), "invite", ["send", f"  {INES.upper()} "])
        self.assertEqual((step, state["people"][0]["mail"], state["people"][0]["role"], state["people"][0]["in"], state["told"]), ("people", INES, "look", False, "invited"))
        self.assertIn(INES, self.call("toldOf", state))
        self.assertIn("7 days", self.call("toldOf", state))
        self.assertEqual(state["guest"], {"mail": "", "role": "look"})          # the next one begins with the least again
        state = self.walk(self.home(), "invite", ["typing", INES], ["role", "decide"], ["send", INES])[1]
        self.assertEqual((self.role(state, INES), state["guest"]), ("decide", {"mail": "", "role": "look"}))
        self.assertEqual(self.call("peopleSays", state), "Only you decide what goes live")
        state = self.walk(state, "people", ["open", INES], "accept")[1]
        self.assertEqual(self.call("peopleSays", state), "Both of you decide what goes live")

    def test_ownership_cannot_be_sent_by_an_invitation(self):
        state = self.walk(self.home(), "invite", ["role", "own"], ["send", INES])[1]
        self.assertEqual(self.role(state, INES), "look")
        _, state = self.walk(state, "people", ["open", INES], ["role", "own"], "save")
        self.assertEqual(self.role(state, INES), "look")          # not before they are here
        _, state = self.walk(state, "person", "accept", ["role", "own"], "save")
        self.assertEqual(self.role(state, INES), "own")

    def test_an_address_that_cannot_be_invited_says_why_and_stays_in_the_field(self):
        team = self.team((INES, "look"))
        for mail, told in (("", "bad"), ("ines", "bad"), (INES, "here"), (INES.upper(), "here"), ("Hello@crumb.example", "you")):
            step, state = self.walk(team, "invite", ["typing", mail], ["send", mail])
            self.assertEqual((step, state["told"], state["guest"]["mail"], len(state["people"])), ("invite", told, mail, 1), mail)
            self.assertTrue(self.call("toldOf", state))
        # who signed in with an address of their own is that address
        self.assertEqual(self.walk(self.home(by="email", mail="mo@crumb.example"), "invite", ["send", "mo@crumb.example"])[1]["told"], "you")

    def test_who_decides_is_counted_right(self):
        says = lambda *people: self.call("peopleSays", self.team(*people))
        self.assertEqual(says(), "Only you decide what goes live")
        self.assertEqual(says((INES, "look"), (NOOR, "suggest")), "Only you decide what goes live")
        self.assertEqual(says((INES, "own"), (NOOR, "suggest")), "Two of three people decide what goes live")
        self.assertEqual(says((INES, "own"), (NOOR, "decide")), "All three of you decide what goes live")

    def test_a_role_changes_only_when_it_is_saved_and_is_told(self):
        team = self.team((INES, "look"))
        step, state = self.walk(team, "people", ["open", INES], ["role", "decide"])
        self.assertEqual((step, self.role(state, INES), state["wish"]), ("person", "look", "decide"))
        self.assertIsNone(self.walk(state, step, "back")[1]["wish"])
        self.assertIsNone(self.walk(state, step, "home")[1]["wish"])
        step, state = self.walk(state, step, "save")
        self.assertEqual((step, self.role(state, INES), state["wish"], state["told"]), ("person", "decide", None, "role"))
        self.assertIn("can decide", self.call("toldOf", state))
        self.assertEqual(self.walk(state, step, "save")[1]["acts"], state["acts"])          # nothing chosen, nothing done

    def test_nobody_changes_their_own_role_so_there_is_always_an_owner(self):
        team = self.team((INES, "own"))
        step, state = self.walk(team, "people", ["open", None], ["role", "look"], "save")
        self.assertEqual((step, state["people"], state["wish"]), ("person", team["people"], None))
        self.assertEqual(self.call("team", state)[0], {"mail": "hello@crumb.example", "role": "own", "in": True, "you": True})
        self.assertEqual(self.walk(state, "person", "remove")[1]["people"], team["people"])

    def test_an_invitation_can_run_out_be_sent_again_and_taken_back(self):
        waits = self.team((INES, "suggest", "waits"))
        _, state = self.walk(waits, "people", ["open", INES], "old")
        self.assertTrue(state["people"][0]["old"])
        self.assertFalse(self.walk(state, "person", "accept")[1]["people"][0]["in"])          # a link that ran out lets nobody in
        _, state = self.walk(state, "person", "again")
        self.assertEqual((state["people"][0]["old"], state["told"]), (False, "sent-again"))
        self.assertTrue(self.walk(state, "person", "accept")[1]["people"][0]["in"])
        step, state = self.walk(state, "person", "remove")
        self.assertEqual((step, state["people"], state["told"]), ("people", [], "taken-back"))
        self.assertIn(INES, self.call("toldOf", state))

    def test_who_is_removed_is_out_at_once_and_what_they_suggested_stays(self):
        team = self.team((INES, "suggest"))
        step, state = self.walk(team, "people", ["open", INES], "suggest")
        self.assertEqual((step, state["kept"][0]["asker"], state["kept"][0]["goal"], state["told"]), ("home", INES, "pickup", "suggested"))
        step, state = self.walk(state, "people", ["open", INES], "remove")
        self.assertEqual((step, state["people"], state["told"], state["kept"][0]["asker"]), ("people", [], "removed", INES))

    def test_a_suggestion_starts_only_at_a_tap_and_keeps_its_name_to_the_receipt(self):
        team = self.team((INES, "suggest"))
        _, state = self.walk(team, "people", ["open", INES], "suggest")
        self.assertEqual((state["stands"], self.call("monthUsed", state)), (None, 13.2))
        _, back = self.walk(state, "home", ["wait", 0], "home")          # looked at, and left
        self.assertEqual(back["kept"][0]["asker"], INES)
        step, end = self.walk(state, "home", ["wait", 0], "start", "later", "live", "yes", "later", "home")
        self.assertEqual((step, end["log"][-1]["asker"], end["asker"]), ("home", INES, None))
        self.assertIsNone(self.walk(end, "home", ["pick", "speed"])[1]["asker"])

    def test_a_goal_suggested_while_it_is_blind_says_when_it_can_start(self):
        _, cut = self.walk(self.team((INES, "suggest")), "links", "offCode")
        _, state = self.walk(cut, "people", ["open", INES], "suggest")
        self.assertIn("once it can read your code again", self.call("toldOf", state))

    def test_only_who_may_can_suggest(self):
        for role, waits, count in (("look", (), 0), ("suggest", ("waits",), 0), ("suggest", (), 1), ("decide", (), 1), ("own", (), 1)):
            _, state = self.walk(self.team((INES, role, *waits)), "people", ["open", INES], "suggest")
            self.assertEqual(len(state["kept"]), count, (role, waits))
        # beside a goal at work it waits too, and that one goes on
        _, busy = self.walk(self.team((INES, "suggest")), "home", *BACKUP, "home")
        step, state = self.walk(busy, "people", ["open", INES], "suggest")
        self.assertEqual((step, state["stands"], state["goal"], state["under"], len(state["kept"])), ("home", "working", "backup", None, 1))
        # and its limit is one the month still has room for, with what is at work: 60 less 35 less 6.8
        _, state = self.walk({**busy, "log": [{**busy["log"][0], "used": 35}]}, "people", ["open", INES], "suggest")
        self.assertEqual(state["kept"][0]["limit"], 10)

    # ---- the month ----

    def test_the_months_limit_changes_only_when_it_is_saved(self):
        step, state = self.walk(self.home(), "home", "settings", "usage", ["pick", 90])
        self.assertEqual((state["month"], self.call("left", state)), (60, 46.8))
        self.assertIn("$39", self.call("usageSays", state))
        self.assertEqual(self.call("usageSays", self.home()), "It counts from 0 again on the 1st.")          # the price stands in the headline
        self.assertIn("$13 more than now", self.call("usageSays", state))
        step, saved = self.walk(state, step, "save")
        self.assertEqual((step, saved["month"], saved["wish"], self.call("left", saved), saved["told"]), ("usage", 90, None, 76.8, "month"))
        self.assertIn("90M", self.call("toldOf", saved))
        self.assertEqual(self.walk(state, step, "leave")[1]["wish"], None)
        self.assertEqual(self.walk(state, step, "back")[1]["month"], 60)
        self.assertIn("less than now", self.call("usageSays", {**state, "wish": 30}))

    def test_the_month_never_goes_below_what_is_used_and_what_the_goal_at_work_may_take(self):
        can = lambda state: [n for n, ok in self.call("months", state) if ok]
        self.assertEqual([n for n, _ in self.call("months", self.home())], [30, 60, 90, 120])
        self.assertEqual(can(self.home()), [30, 60, 90, 120])
        # used 13.2, and a goal at work may take 20 in all: 33.2
        _, busy = self.walk(self.home(), "home", *BACKUP, "home")
        self.assertEqual(self.call("floor", busy), 33.2)
        self.assertEqual(can(busy), [60, 90, 120])
        self.assertIn("33.2M", self.call("usageSays", busy))
        _, state = self.walk(busy, "usage", ["pick", 30], "save")
        self.assertEqual((state["month"], state["wish"]), (60, None))
        # live and watched: it takes nothing more
        self.assertEqual(self.call("floor", {**busy, "stands": "watching"}), 24.6)
        # what was paid before is not counted twice
        self.assertEqual(self.call("floor", {**busy, "stands": "approve", "sent": 1, "paid": 11.4}), 21.8)

    def test_a_lower_month_holds_for_the_next_goal(self):
        _, state = self.walk(self.home(), "usage", ["pick", 30], "save", "back", "home", ["pick", "backup"], "next")
        self.assertEqual([ok for _, ok in self.call("limits", state)], [True, False, False])
        self.assertIn("16.8M left this month", self.call("limitSays", state))

    def test_the_month_can_be_changed_from_where_it_stands_in_the_way(self):
        # from the budget, and back to the same goal
        full = self.home(month=30, log=[{**self.home()["log"][0], "used": 25}])
        _, state = self.walk(full, "home", ["pick", "backup"], ["words", "Copy every order"], "next")
        self.assertFalse(self.call("fits", state))
        step, state = self.walk(state, "budget", "usage", ["pick", 60], "save", "back")
        self.assertEqual((step, state["words"], state["month"], self.call("fits", state), state["back"]), ("budget", "Copy every order", 60, True, None))
        # home from there keeps the goal that was written
        step, state = self.walk(full, "home", ["pick", "backup"], ["words", "Copy every order"], "next", "usage", "home")
        self.assertEqual((step, [k["words"] for k in state["kept"]], state["back"]), ("home", ["Copy every order"], None))
        # at the limit with the month used up: what it used itself is counted there too
        _, stuck = self.walk(self.home(month=30, log=[{**self.home()["log"][0], "used": 20}]), "home", ["pick", "backup"], "next", "start", "later")
        self.assertEqual(self.call("raised", stuck), stuck["limit"])
        step, there = self.walk(stuck, "limit", "usage")
        self.assertEqual((step, self.call("monthUsed", there)), ("usage", 30))
        step, state = self.walk(there, step, ["pick", 60], "save", "back")
        self.assertEqual((step, state["stands"], self.call("raised", state)), ("limit", None, 20))
        self.assertEqual(self.walk(state, step, "more")[0], "working")
        self.assertEqual(self.walk(there, "usage", "home")[1]["stands"], "limit")

    def test_a_lower_month_lowers_the_goals_limit_and_says_so(self):
        _, budget = self.walk(self.home(), "home", ["pick", "backup"], "next")
        self.assertEqual(budget["limit"], 20)
        step, state = self.walk(budget, "budget", "usage", ["pick", 30], "save", "back")
        self.assertEqual((step, state["limit"], self.call("fits", state), state["told"]), ("budget", 10, True, "less"))
        self.assertEqual(self.call("toldOf", state), "Your limit for this goal is now 10M, as 16.8M are left this month.")
        # tried only: with room again the goal has the limit it had, unless another was chosen
        up = self.walk(state, "budget", "usage", ["pick", 60], "save", "back")[1]
        self.assertEqual((up["limit"], up["told"], self.call("toldOf", up)), (20, "more", "Your limit for this goal is 20M again."))
        self.assertIsNone(self.walk(up, "budget", "usage", "back")[1]["told"])
        # also for a goal that was kept for later in between
        later = self.walk(state, "budget", "keep", "usage", ["pick", 60], "save", "back", ["wait", 0])
        self.assertEqual((later[0], later[1]["limit"], later[1]["told"]), ("budget", 20, "more"))
        chosen = self.walk(state, "budget", ["limit", 10], "usage", ["pick", 60], "save", "back")[1]
        self.assertEqual((chosen["limit"], chosen["told"]), (10, None))
        self.assertEqual(self.walk(state, "budget", "home", ["pick", "speed"])[1]["was"], None)
        # with room for it, or with room for none, it is left as it is
        self.assertEqual([self.walk(budget, "budget", "usage", "back")[1][k] for k in ("limit", "told")], [20, None])
        none = {**budget, "month": 60, "log": [{**budget["log"][0], "used": 55}]}
        self.assertEqual([self.walk(none, "budget", "usage", "back")[1][k] for k in ("limit", "told")], [20, None])

    def test_where_it_went_adds_up_to_what_was_used(self):
        _, state = self.walk(self.home(), "home", *BACKUP, "home")
        rows = self.call("where", state)
        self.assertEqual([(r["goal"], r["n"]) for r in rows], [("mail", 13.2), ("backup", 6.8)])
        self.assertAlmostEqual(sum(r["n"] for r in rows), self.call("monthUsed", state), places=1)
        # one goal stands there once, also when it was paid for in two parts
        _, again = self.walk(self.home(), "home", *BACKUP, "later", "live", "yes", "broke", "retry", "home")
        rows = self.call("where", again)
        self.assertEqual(len(rows), 2)
        self.assertAlmostEqual(sum(r["n"] for r in rows), self.call("monthUsed", again), places=1)
        _, live = self.walk(again, "home", "open", "later", "live", "yes", "later", "home")
        self.assertEqual([e["paid"] for e in live["log"]], [0, 0, 11.4])
        self.assertAlmostEqual(sum(r["n"] for r in self.call("where", live)), self.call("monthUsed", live), places=1)
        # the most first, not the oldest first
        _, two = self.walk(self.home(), "home", ["pick", "pickup"], "next", "start", "later", "live", "yes", "later", "home")
        self.assertEqual([r["goal"] for r in self.call("where", two)], ["pickup", "mail"])
        self.assertEqual(self.call("where", self.read()), [])

    # ---- connections ----

    def test_disconnecting_github_ends_what_was_made_from_the_code_and_keeps_what_was_paid(self):
        _, state = self.walk(self.home(), "home", ["pick", "speed"], "next", ["limit", 10], "start", "later", "more", "later", "home")
        self.assertEqual(state["stands"], "approve")
        used = self.call("monthUsed", state)
        self.assertIn("8.9M", self.call("cutSays", state))
        step, cut = self.walk(state, "links", "offCode")
        self.assertEqual((step, cut["code"], cut["repo"], cut["stands"], cut["cut"], cut["told"]), ("links", None, None, None, True, "off-code"))
        self.assertEqual((self.call("monthUsed", cut), cut["log"][-1]["end"], cut["done"]), (used, "cut", ["mail"]))
        self.assertEqual(self.call("used", self.call("shown", {**cut, "look": 1})), 8.9)

    def test_work_stopped_halfway_shows_what_it_used_and_not_what_it_would_have(self):
        _, busy = self.walk(self.home(), "home", *BACKUP, "home")
        _, cut = self.walk(busy, "links", "offCode")
        self.assertEqual(cut["log"][-1]["used"], 6.8)
        self.assertEqual(self.call("used", self.call("shown", {**cut, "look": 1})), 6.8)
        self.assertEqual(self.call("monthUsed", cut), 20)

    def test_kept_work_goes_with_the_code_and_a_goal_not_started_stays(self):
        _, state = self.walk(self.home(), "home", ["pick", "backup"], "next", ["limit", 10], "start", "later", "stop", "home", ["pick", "speed"], "next", "keep")
        self.assertEqual([k["goal"] for k in state["kept"]], ["backup", "speed"])
        self.assertIn("kept work", self.call("cutSays", state))
        _, cut = self.walk(state, "links", "offCode")
        self.assertEqual(([k["goal"] for k in cut["kept"]], self.call("monthUsed", cut), cut["log"][-1]["end"]), (["speed"], 23.2, "stopped"))
        # and what was undone: it is in the log already
        _, state = self.walk(self.home(), "home", ["look", 0], "undo", "yes", "yes", "later", "home")
        _, cut = self.walk(state, "links", "offCode")
        self.assertEqual((cut["kept"], self.call("monthUsed", cut), len(cut["log"])), ([], 13.2, 1))
        self.assertNotIn("deleted with it", self.call("cutSays", self.home()))

    def test_without_the_code_home_says_so_and_only_connecting_leads_on(self):
        _, cut = self.walk(self.home(), "links", "offCode", "home")
        self.assertEqual(self.call("homeSays", cut), {"title": "It can no longer see your app."})
        for tap in (["pick", "speed"], ["write", "Faster"], "new", "open", ["wait", 0], "cloud"):
            self.assertEqual(self.walk(cut, "home", tap), ("home", cut), tap)
        step, receipt = self.walk(cut, "home", ["look", 0])
        self.assertEqual(self.walk(receipt, step, "undo")[0], "receipt")          # GitHub is not there to be asked
        self.assertEqual(self.call("opened", "receipt", receipt)["state"]["code"], None)
        self.assertEqual(self.call("opened", "home", cut), {"step": "home", "state": cut})          # a new load gives nothing back
        step, state = self.walk(cut, "home", "connect", "code", "yes")
        self.assertEqual((step, state["cut"]), ("connect", True))          # connected, but not read again yet
        self.assertEqual(self.call("homeSays", state)["title"], "GitHub is connected again. It has not read your app yet.")
        step, state = self.walk(state, step, "read", "later", "home")
        self.assertEqual((step, state["cut"], state["code"], state["done"], state["people"]), ("home", False, "one", ["mail"], []))
        # a step chosen on the path is shown in a state that can be
        self.assertEqual([self.call("opened", "goal", cut)["state"][k] for k in ("code", "cut")], ["one", False])

    def test_nothing_is_disconnected_while_a_change_is_watched(self):
        _, state = self.walk(self.home(), "home", *BACKUP, "later", "live", "yes", "home")
        self.assertEqual(state["stands"], "watching")
        for tap in ("offCode", "offCloud", "lost"):
            self.assertEqual(self.walk(state, "links", tap), ("links", state), tap)

    def test_without_railway_nothing_goes_live_until_it_is_back(self):
        _, state = self.walk(self.home(), "home", *BACKUP, "later", "home")
        step, off = self.walk(state, "links", "offCloud")
        self.assertEqual((step, off["cloud"], off["told"], off["stands"]), ("links", False, "off-cloud", "approve"))
        self.assertEqual(self.walk(off, "home", "open", "live")[0], "railway")
        # and back from settings: it reads again, and a no changes nothing
        self.assertEqual(self.walk(off, "links", "cloud", "no")[0], "links")
        self.assertEqual({**self.walk(off, "links", "cloud", "no")[1], "told": None}, {**off, "told": None})
        step, state = self.walk(off, "links", "cloud", "yes", "later", "home")
        self.assertEqual((step, state["cloud"], state["stands"], state["goal"]), ("home", True, "approve", "backup"))

    def test_a_connection_that_ended_by_itself_is_said_first_and_nothing_known_is_forgotten(self):
        _, state = self.walk(self.read(), "links", "lost", "home")
        self.assertEqual((state["cloud"], state["lost"]), (False, "Wednesday"))
        self.assertEqual(self.call("homeSays", state), {"asks": "Railway no longer lets it in", "title": "Connect it again?"})
        self.assertIn("mail", [g["id"] for g in self.call("open", state)])
        self.assertEqual(self.call("liveSays", state), "It cannot see errors yet.")
        _, state = self.walk(state, "home", "cloud", "yes")
        self.assertEqual((state["cloud"], state["lost"]), (True, None))
        # read again without it: that is a choice now, and no longer a loss
        _, alone = self.walk(self.home(), "links", "lost", "home")
        _, alone = self.walk(self.call("opened", "connect", alone)["state"], "connect", "read", "later", "home")
        self.assertEqual((alone["cloud"], alone["lost"]), (False, None))
        # a goal at work keeps the first word
        _, busy = self.walk(self.home(), "home", *BACKUP, "home")
        self.assertEqual(self.call("homeSays", self.walk(busy, "links", "lost")[1])["title"], self.call("homeSays", busy)["title"])

    def test_let_into_all_it_can_be_let_into_one_only(self):
        step, state = self.walk(self.home(code="all"), "links", "narrow", "yes")
        self.assertEqual((step, state["code"], state["back"]), ("links", "one", None))
        self.assertEqual(self.walk(self.home(code="all"), "links", "narrow", "no")[1]["code"], "all")
        self.assertEqual(self.walk(self.home(code="all"), "links", "narrow", "no")[0], "links")

    def test_the_rights_say_what_it_may_do_now(self):
        when = lambda state: {r["id"]: r["when"] for r in self.call("rights", state)}
        _, busy = self.walk(self.home(), "home", *BACKUP, "home")
        self.assertEqual([when(s)[k] for s in (self.home(), busy, {**busy, "stands": "watching"}) for k in ("copy", "live")], ["later", "later", "now", "later", "later", "now"])

    def test_after_the_scan_connect_leads_to_the_settings_to_disconnect(self):
        """There it is said what goes with the connection."""
        there = self.call("opened", "connect", self.home())["state"]
        for tap in ("offCode", "offCloud"):
            step, state = self.walk(there, "connect", tap)
            self.assertEqual((step, state["code"], state["cloud"]), ("links", "one", True))
        self.assertEqual(self.walk(there, "connect", "app")[0], "home")
        self.assertEqual(self.walk(self.call("opened", "connect", None)["state"], "connect", "app")[0], "connect")          # there is no home before the first reading

    # ---- the account ----

    def test_deleting_an_account_leaves_the_app_with_its_other_owner(self):
        alone, both = self.team((INES, "decide")), self.team((INES, "own"))
        self.assertIn("One other person loses", self.call("goneSays", alone))
        self.assertIn("stays with " + INES, self.call("goneSays", both))
        self.assertNotIn("everything it has read", self.call("goneSays", both))
        self.assertEqual(self.walk(alone, "account", "gone")[1]["told"], "gone")
        self.assertEqual(self.walk(both, "account", "gone")[1]["told"], "gone-only")
        self.assertIn("every connection", self.call("goneSays", self.home()))
        # paid work goes with it, and it says so
        _, busy = self.walk(self.home(), "home", *BACKUP, "home")
        self.assertIn("the goal that is under way (6.8M tokens)", self.call("goneSays", busy))
        # while a change is watched somebody must be able to put the old version back
        watched = {**busy, "stands": "watching"}
        self.assertEqual(self.call("mayGo", watched), False)
        self.assertEqual(self.walk(watched, "account", "gone"), ("account", watched))
        owned = {**both, **{k: watched[k] for k in ("stands", "goal")}}
        self.assertEqual((self.call("mayGo", owned), self.walk(owned, "account", "gone")[0]), (True, "signin"))
        self.assertNotIn("other", self.call("goneSays", self.home()))

    # ---- what was changed ----

    def test_every_change_of_the_settings_is_written_down_once(self):
        _, state = self.walk(self.home(), "invite", ["send", INES])
        _, state = self.walk(state, "people", ["open", INES], "accept", ["role", "decide"], "save", "remove")
        _, state = self.walk(state, "usage", ["pick", 90], "save")
        _, state = self.walk(state, "links", "offCloud")
        _, state = self.walk(state, "links", "offCode")
        self.assertEqual([a["day"] for a in state["acts"]], ["Wednesday"] * 7)
        for text, word in zip([a["text"] for a in state["acts"]], ("invited", "came", "can decide", "took away", "from 60M to 90M", "Railway", "GitHub")):
            self.assertIn(word, text)
        # looking and choosing writes nothing
        _, looked = self.walk(self.home(), "settings", "people", "invite", ["typing", "a"], ["role", "decide"], "back", ["open", None], "back", "back", "usage", ["pick", 90], "leave", "back", "links", "back")
        self.assertEqual(looked["acts"], [])

    def test_every_way_a_connection_changes_is_written_down(self):
        last = lambda state: state["acts"][-1]["text"]
        _, cut = self.walk(self.home(), "links", "offCode")
        for way, words in (("yes", "You connected GitHub again"), ("all", "You connected GitHub again, with all your repositories")):
            _, state = self.walk(cut, "connect", "code", way)
            self.assertEqual((last(state), len(state["acts"])), (words, 2))
        _, state = self.walk(cut, "connect", "code", "asked")
        self.assertEqual(len(state["acts"]), 1)          # not before the owner says yes
        self.assertEqual(len(self.walk(state, "connect", "owner")[1]["acts"]), 1)          # nor before the customer finishes it
        self.assertEqual(last(self.walk(state, "connect", "owner", "finish")[1]), "You connected GitHub again")
        _, state = self.walk(self.home(code="all"), "links", "narrow", "yes")
        self.assertEqual([a["text"] for a in state["acts"]], ["You let it into one repository only"])
        _, state = self.walk(self.home(), "links", "lost")
        self.assertEqual(last(state), "Railway no longer lets it in")
        self.assertEqual(last(self.walk(state, "links", "cloud", "yes")[1]), "You connected Railway again")
        self.assertEqual(last(self.walk(self.home(), "links", "offCloud", "cloud", "yes")[1]), "You connected Railway again")
        self.assertEqual(last(self.walk(self.home(cloud=False), "links", "cloud", "yes")[1]), "You connected Railway")
        # before the first reading there are no settings yet, and nothing is written
        self.assertEqual(self.walk(self.call("start"), "connect", "code", "yes", "cloud", "yes")[1]["acts"], [])

    # ---- one answer on every screen ----

    def test_what_it_may_do_now_is_the_same_everywhere(self):
        _, busy = self.walk(self.home(), "home", *BACKUP, "home")
        says = lambda state: [self.call("mayNow", state)[k] for k in ("settings", "account", "links")]
        self.assertEqual(says(self.home()), ["it can only read", "Read only", "It can read your code, and change nothing"])
        self.assertEqual(says(busy), ["it changes only its own copy", "Change its own copy", "It can read your code, and change only its own copy"])
        self.assertEqual(says({**busy, "stands": "watching"}), ["one change is live and being watched", "Put one change live", "Right now it may change your app, for one change"])
        self.assertEqual(says(self.home(cloud=False))[2], "It can read your code, and change nothing")
        self.assertEqual(says(self.home(cloud=False, lost="Wednesday"))[2], "Railway no longer lets it in")
        self.assertEqual(says(self.home(code=None, repo=None))[1:], ["Read only", "It cannot see your code"])
        self.assertEqual(says(self.home(code=None, repo=None, cloud=False))[1], "Nothing")

    # ---- Back changes the screen, never what was done ----

    def back(self, to, kept, at, now):
        got = self.call("returned", to, kept, at, now)
        return got["step"], got["state"]

    def test_back_brings_nobody_in_again(self):
        team = self.team((INES, "own"))
        person = {**team, "who": INES}
        _, after = self.walk(person, "person", "remove")
        step, state = self.back("person", person, "people", after)
        self.assertEqual((step, state["people"], len(state["acts"])), ("people", [], len(after["acts"])))
        step, state = self.back("settings", team, "people", after)
        self.assertEqual((step, state["people"]), ("settings", []))
        # a role that was saved, and an invitation that was sent
        _, less = self.walk(person, "person", ["role", "look"], "save")
        self.assertEqual(self.role(self.back("people", team, "person", less)[1], INES), "look")
        _, sent = self.walk(self.home(), "invite", ["typing", INES], ["send", INES])
        step, state = self.back("invite", self.home(guest={"mail": INES, "role": "look"}), "people", sent)
        self.assertEqual((step, len(state["people"]), state["guest"]["mail"]), ("invite", 1, ""))

    def test_back_connects_nothing_again_and_deleted_work_stays_deleted(self):
        _, busy = self.walk(self.home(), "home", *BACKUP, "home")
        _, cut = self.walk(busy, "links", "offCode")
        for to in ("settings", "links", "home"):
            step, state = self.back(to, busy, "links", cut)
            self.assertEqual((step, state["code"], state["stands"], state["log"], state["told"]), (to, None, None, cut["log"], None))
        # a screen of the work itself is no longer there
        step, state = self.back("working", {**busy, "stands": None}, "links", cut)
        self.assertEqual((step, state["cut"], state["stands"]), ("home", True, None))
        _, off = self.walk(busy, "links", "offCloud")
        step, state = self.back("home", busy, "links", off)
        self.assertEqual((state["cloud"], state["stands"], state["goal"]), (False, "working", "backup"))
        # connected again: Back from there does not disconnect it
        _, again = self.walk(cut, "connect", "code", "yes")
        step, state = self.back("github-code", cut, "connect", again)
        self.assertEqual((step, state["code"], state["cut"]), ("home", "one", True))

    def test_a_long_way_back_past_a_reconnection_brings_no_deleted_work_back(self):
        _, busy = self.walk(self.home(), "home", *BACKUP, "home")
        _, cut = self.walk(busy, "links", "offCode")
        _, again = self.walk(cut, "connect", "code", "yes", "read", "later", "home")
        step, state = self.back("home", busy, "home", again)
        self.assertEqual((step, state["stands"], [e["end"] for e in state["log"]]), ("home", None, ["live", "cut"]))
        # and what was read again is read, also on an entry from between
        for kept in (cut, self.walk(cut, "connect", "code", "yes")[1]):
            step, state = self.back("home", kept, "home", again)
            self.assertEqual((step, state["cut"], state["code"]), ("home", False, "one"))

    def test_the_paths_arrows_reconnect_and_say_so(self):
        _, cut = self.walk(self.home(), "links", "offCode")
        self.assertEqual([a["text"] for a in self.call("opened", "goal", cut)["state"]["acts"]], ["You disconnected GitHub", "You connected GitHub again"])
        _, ready = self.walk(cut, "connect", "code", "yes")
        self.assertEqual(len(self.call("opened", "goal", ready)["state"]["acts"]), 2)          # it was said already

    def test_let_into_all_while_it_was_blind_it_asks_which_one(self):
        _, state = self.walk(self.home(), "links", "offCode", "home", "connect", "code", "all")
        self.assertEqual(self.call("homeSays", state)["title"], "GitHub is connected again. Which one is your app?")
        self.assertEqual(self.call("settingsSays", state)["links"], "GitHub: choose your app. Railway. The key for the model works")
        _, asked = self.walk(self.home(), "links", "offCode", "home", "connect", "code", "asked")
        self.assertEqual(self.call("settingsSays", asked)["links"], "Railway. GitHub waits for its owner. The key for the model works")

    def test_back_from_a_connection_keeps_the_goal_that_is_under_way(self):
        _, busy = self.walk(self.home(), "home", *BACKUP, "home")
        _, off = self.walk(busy, "links", "offCloud")
        # Railway is connected again: the goal at work goes on as it was
        at, state = self.walk(off, "links", "cloud", "yes")
        self.assertEqual((at, state["stands"]), ("links", "working"))
        step, state = self.back("links", off, at, state)
        self.assertEqual((step, state["cloud"], state["stands"], state["goal"], state["under"]), ("links", True, "working", "backup", None))
        # and from the work itself, opened after the change
        at, state = self.walk(off, "home", "open")
        step, state = self.back("home", busy, at, state)
        self.assertEqual((step, state["cloud"], state["stands"], state["goal"]), ("home", False, "working", "backup"))
        # let into one repository only: an entry from before does not open the others again
        every = self.home(code="all")
        _, one = self.walk(every, "links", "narrow", "yes")
        self.assertEqual(self.back("links", every, "links", one)[1]["code"], "one")
        # a page that led to a goal which is gone leads to the settings
        _, cut = self.walk(busy, "links", "offCode")
        self.assertIsNone(self.back("usage", {**busy, "back": "budget"}, "links", cut)[1]["back"])

    def test_back_keeps_the_months_limit_and_the_goal_that_was_written(self):
        _, budget = self.walk(self.home(), "home", ["pick", "backup"], ["words", "Copy every order"], "next")
        _, saved = self.walk(budget, "budget", "usage", ["pick", 90], "save")
        step, state = self.back("budget", budget, "usage", saved)
        self.assertEqual((step, state["month"], state["words"], state["back"]), ("budget", 90, "Copy every order", None))
        _, lower = self.walk(budget, "budget", "usage", ["pick", 30], "save")
        self.assertEqual([self.back("budget", budget, "usage", lower)[1][k] for k in ("month", "limit", "told")], [30, 10, "less"])
        step, state = self.back("goal", budget, "budget", state)
        self.assertEqual((step, state["month"], state["words"]), ("goal", 90, "Copy every order"))

    def test_back_still_takes_back_a_choice_that_is_no_setting(self):
        _, budget = self.walk(self.home(), "home", ["pick", "backup"], "next")
        self.assertEqual(self.back("home", self.home(), "budget", budget), ("home", self.home()))
        chosen = {**self.team((INES, "look")), "who": INES, "wish": "decide"}          # nothing was saved in between: it is as it was left
        self.assertEqual(self.back("person", chosen, "home", {**chosen, "wish": None}), ("person", chosen))
        # and after "start again" an older life is left as it was
        team = self.team((INES, "look"))
        self.assertEqual(self.back("people", team, "signin", self.call("start")), ("people", team))

    # ---- all of it ----

    def test_an_address_of_the_settings_opens_by_itself(self):
        for name in ("settings", "people", "invite", "person", "links", "usage"):
            got = self.call("opened", name, None)
            self.assertEqual((got["step"], got["state"]["done"], got["state"]["month"], self.call("stepOf", name)["id"]), (name, ["mail"], 60, "home"))
            busy = self.walk(self.team((INES, "decide")), "home", *BACKUP, "home")[1]
            self.assertEqual(self.call("opened", name, busy), {"step": name, "state": busy})

    def test_every_state_that_the_settings_lead_to_can_be(self):
        """Every tap from the settings, five deep: an owner is there, the month holds what is used, and no token is forgotten."""
        taps = {"settings": ["people", "links", "usage", "home"], "people": ["invite", ["open", INES], ["open", None], "back"], "invite": [["send", INES], ["send", "x"], ["role", "decide"], "back"],
                "person": [["role", "own"], "save", "accept", "old", "again", "remove", "suggest", "home"], "links": ["offCode", "offCloud", "lost", "cloud", "code", "back"], "usage": [["pick", 30], ["pick", 120], "save", "back", "home"],
                "home": ["settings", "open", "later", ["pick", "speed"], ["wait", 0], ["drop", 0], "connect", "usage"], "goal": ["next"], "budget": ["start", "usage"], "working": ["later", "stop", "home"], "limit": ["usage", "more", "stop", "home"], "receipt": ["home", "on"],
                "approve": ["home"], "watching": ["home"], "connect": ["code", "read", "app", "offCode"], "github-code": ["yes", "all", "no"], "railway": ["yes", "no"], "reading": ["later"], "scan": ["home"], "own": ["home"], "sendback": ["home"]}
        _, busy = self.walk(self.team((NOOR, "own")), "home", *BACKUP, "home")
        _, stopped = self.walk(self.home(), "home", ["pick", "backup"], "next", ["limit", 10], "start", "later", "stop", "home")
        _, halted = self.walk(self.home(), "home", ["pick", "backup"], "next", ["limit", 30], "start", "stop", "home", "usage", ["pick", 30], "save", "home")
        seen, edge = 0, [("settings", self.home()), ("links", busy), ("usage", {**busy, "stands": "watching"}), ("links", stopped), ("people", busy), ("home", halted)]
        for _ in range(5):
            after = {}
            for step, state in edge:
                for tap in taps[step]:
                    to, got = self.walk(state, step, tap)
                    seen += 1
                    where = (step, tap, to)
                    self.assertIn(to, taps, where)
                    mails = [p["mail"] for p in got["people"]]
                    self.assertEqual(len(mails), len(set(mails)), where)
                    used, before = self.call("monthUsed", got), self.call("monthUsed", state)
                    # at the work itself its own use stands on the screen, and is counted when one leaves it
                    if step not in ("working", "limit", "home", "budget", "usage", "receipt", "approve", "watching"):
                        self.assertGreaterEqual(used + .05, before, where)
                    if to not in ("budget", "goal", "working", "limit", "approve"):
                        self.assertLessEqual(used, got["month"] + .05, where)
                    self.assertTrue(got["wish"] is None or to in ("person", "usage"), where)
                    self.assertTrue(not got["cut"] or not got["stands"], where)
                    self.assertAlmostEqual(sum(r["n"] for r in self.call("where", got)), used, places=1, msg=str(where))
                    self.assertEqual(self.call("opened", to, got)["state"]["people"], got["people"], where)
                    after[to + json.dumps(got, sort_keys=True)] = (to, got)
            edge = list(after.values())
        self.assertGreater(seen, 1500)


if __name__ == "__main__":
    unittest.main()
