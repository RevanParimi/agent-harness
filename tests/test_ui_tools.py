"""The customer's screens after the list of tools (CUS-6): the key for the model, what a Viewer at Railway cannot see, whose account the code is in,
an undo by hand, and the page Connections.

ui/web/journey.js is run in node, as in tests/test_ui_journey.py. The screens are driven in tests/test_ui_tools_browser.py.
"""
from __future__ import annotations

import json
import re
import shutil
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tests"))

import test_ui_home as H  # noqa: E402

KEY = "sk-ant-example"
HOST = "maria@crumb.example"
TOLD_NO_KEY = ("no-key", "odd-key")


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Tools(unittest.TestCase):
    setUpClass = H.Home.__dict__["setUpClass"]
    call, walk, home, read = H.Home.call, H.Home.walk, H.Home.home, H.Home.read

    def connected(self, **more):
        """At Connect, with the code and the place where it runs."""
        return {**self.call("start"), "by": "github", "code": "one", "repo": "crumb-orders", "cloud": True, **more}

    def says(self, state, *acts, step="home"):
        return self.call("toldOf", self.walk(state, step, *acts)[1])

    # ---- the key for the model ----

    def test_nothing_is_read_before_there_is_a_key(self):
        step, state = self.walk(self.connected(), "connect", "read")
        self.assertEqual((step, state["key"]), ("key", None))
        self.assertEqual(self.walk(state, "key", ["put", KEY])[0], "reading")
        # there already: not asked for again
        self.assertEqual(self.walk(self.connected(key="on"), "connect", "read")[0], "reading")
        # not without a repository
        self.assertEqual(self.walk(self.call("start"), "connect", "read")[0], "connect")

    def test_a_key_is_tried_before_it_is_kept(self):
        _, state = self.walk(self.connected(), "connect", "read")
        for typed, told in (("", "no-key"), ("  ", "no-key"), ("hello", "odd-key"), ("sk-proj-1234", "odd-key")):
            step, got = self.walk(state, "key", ["put", typed])
            self.assertEqual((step, got["key"], got["told"]), ("key", None, told), typed)
        for act in ("unknown", "unpaid", "wide"):
            step, got = self.walk(state, "key", act)
            self.assertEqual((step, got["key"]), ("key", None), act)
            self.assertIn("not kept", self.call("toldOf", got))

    def test_the_key_itself_is_in_no_state(self):
        _, state = self.walk(self.connected(), "connect", "read", ["put", "sk-ant-secret-1234"])
        self.assertEqual(state["key"], "on")
        self.assertNotIn("secret", json.dumps(state))
        _, state = self.walk(self.connected(), "connect", "read", ["put", "my secret"])
        self.assertNotIn("secret", json.dumps(state))

    def test_a_new_key_can_go_in_while_the_old_one_works_and_the_old_one_is_named(self):
        step, state = self.walk(self.home(), "links", "key")
        self.assertEqual((step, state["key"], state["back"]), ("key", "on", "links"))
        step, back = self.walk(state, step, "not")
        self.assertEqual((step, back["key"], back["todo"]), ("links", "on", {}))
        step, new = self.walk(state, "key", ["put", KEY])
        self.assertEqual((step, new["key"], new["todo"]), ("links", "on", {"key": "old"}))
        self.assertIn("You put in a new key", new["acts"][-1]["text"])
        self.assertEqual(new["tried"], "key")          # it was tried on the way in, so it does not say "last used at 14:10"

    def test_without_a_key_no_goal_starts_and_the_way_leads_back(self):
        _, off = self.walk(self.home(), "links", "offKey")
        self.assertEqual((off["key"], off["todo"]), ("off", {"key": "off"}))
        step, state = self.walk(off, "home", ["pick", "speed"], "next", "start")
        self.assertEqual((step, state["back"]), ("key", "budget"))
        step, state = self.walk(state, step, ["put", KEY])
        self.assertEqual((step, state["goal"], state["back"]), ("budget", "speed", None))
        self.assertEqual(self.walk(state, step, "start")[0], "working")

    def test_a_goal_at_work_stops_where_it_is_and_loses_nothing(self):
        _, busy = self.walk(self.home(), "home", ["pick", "speed"], "next", "start", "home")
        for act, key in (("offKey", "off"), ("refused", "refused")):
            _, state = self.walk(busy, "links", act)
            self.assertEqual((state["stands"], state["goal"], state["key"], self.call("monthUsed", state)), ("working", "speed", key, self.call("monthUsed", busy)))
            self.assertTrue(self.call("stuck", state))
            self.assertEqual(self.walk(state, "home", "later")[1]["stands"], "working")          # time alone finishes nothing
            self.assertIn("key", self.call("homeSays", state)["asks"])
            step, on = self.walk(state, "home", "key", ["put", KEY])
            self.assertEqual((step, on["stands"], self.call("stuck", on)), ("home", "working", False))
            self.assertEqual(self.walk(on, step, "later")[1]["stands"], "approve")

    def test_their_own_limit_at_anthropic_stops_it_and_a_tap_goes_on(self):
        step, state = self.walk(self.home(), "home", ["pick", "speed"], "next", "start", "full")
        self.assertEqual((step, state["key"]), ("working", "full"))
        self.assertEqual(self.walk(state, step, "later")[0], "working")
        self.assertIn("limit at Anthropic", self.call("homeSays", self.walk(state, step, "home")[1])["asks"])
        step, state = self.walk(state, step, "on")
        self.assertEqual((step, state["key"]), ("working", "on"))
        self.assertEqual(self.walk(state, step, "later")[0], "approve")

    def test_checks_alone_and_what_waits_for_a_yes_need_no_key(self):
        _, waits = self.walk(self.home(), "home", ["pick", "backup"], "next", "start", "later", "home")
        _, off = self.walk(waits, "links", "offKey")
        self.assertEqual(self.walk(off, "home", "open", "live", "yes")[0], "watching")
        _, again = self.walk(off, "home", ["look", 0], "undo", "yes", "yes", "later", "home")
        self.assertTrue(again["recheck"])
        self.assertFalse(self.call("stuck", again))
        self.assertEqual(self.walk(again, "home", "later")[1]["stands"], "approve")

    def test_the_key_can_go_while_a_change_is_watched(self):
        _, state = self.walk(self.home(), "home", ["pick", "speed"], "next", "start", "later", "live", "yes", "home")
        self.assertEqual(self.walk(state, "links", "offKey")[1]["key"], "off")
        self.assertEqual(self.walk(state, "links", "offCloud")[1]["cloud"], True)

    def test_a_key_that_is_refused_stands_first_at_home(self):
        _, state = self.walk(self.home(), "links", "refused")
        self.assertEqual(self.call("homeSays", state), {"asks": "Anthropic no longer takes your key", "title": "Put in a new one?"})

    def test_a_key_that_was_changed_stays_changed_when_the_customer_goes_back(self):
        _, waits = self.walk(self.home(), "home", ["pick", "speed"], "next", "keep")
        _, off = self.walk(waits, "links", "offKey")
        got = self.call("returned", "links", waits, "links", off)
        self.assertEqual((got["state"]["key"], got["state"]["todo"]), ("off", {"key": "off"}))

    def test_who_pays_is_said_and_nothing_says_that_it_is_free(self):
        text = (ROOT / "ui/web/customer.js").read_text() + (ROOT / "ui/web/journey.js").read_text()
        self.assertNotRegex(text, r"(?i)costs? you nothing|cost it nothing|for free")
        self.assertIn("paid to Anthropic", text)

    # ---- what a Viewer cannot see ----

    def test_railway_shows_whether_the_app_runs_and_no_errors(self):
        right = {r["id"]: r for r in self.call("rights", self.connected())}
        self.assertNotIn("errors", right)
        self.assertIn("whether your app runs", right["runs"]["name"])
        self.assertIn("error", right["runs"]["cannot"])
        self.assertEqual(right["reports"]["when"], "later")
        _, state = self.walk(self.home(), "home", ["pick", "report"], "next", "start", "later", "live", "yes", "later", "home")
        self.assertEqual({r["id"]: r["when"] for r in self.call("rights", state)}["reports"], "now")

    def test_until_the_app_reports_no_screen_counts_or_names_an_error(self):
        blind = re.compile(r"\bno new errors\b|\d+ (orders|emails)\b.*(since|so far|sent|arrived)|no email sent", re.I)
        for goal in ("mail", "backup", "speed", "pickup"):
            g = self.call("goalOf", {**self.read(), "goal": goal})
            for text in (*g["live"], g["proof"], g["seen"], g["title"], g["fault"], g["left"]):
                self.assertNotRegex(text, blind, goal)
        self.assertRegex(self.call("liveSays", self.home()), "cannot see errors yet")
        self.assertNotRegex(self.call("liveSays", self.home()), r"\b0\b|\bno errors\b")
        self.assertNotIn("works", self.call("homeSays", self.home())["title"])

    def test_once_the_app_reports_it_counts_and_a_change_shows_itself_live(self):
        _, state = self.walk(self.read(), "scan", ["pick", "report"], "choose", "next", "start", "later", "live", "yes", "later", "home")
        self.assertIn("9 orders", self.call("liveSays", state))
        self.assertEqual(self.call("homeSays", state)["title"], "Orders come in, but their emails do not go out.")          # the first thing it hears
        _, done = self.walk(state, "home", ["pick", "mail"], "next", "start", "later", "live", "yes", "home", "later")
        self.assertIn("9 emails arrived", self.call("toldOf", done))
        self.assertIn("works", self.call("homeSays", done)["title"])

    def test_a_receipt_keeps_what_could_be_seen_on_its_day(self):
        _, state = self.walk(self.home(), "home", ["pick", "report"], "next", "start", "later", "live", "yes", "later", "home", ["look", 0])
        old = self.call("goalOf", self.call("shown", state))
        self.assertNotIn("9 orders", old["proof"])
        self.assertTrue(old["unseen"])

    def test_red_is_only_for_what_is_known_to_be_broken(self):
        bad = lambda s: [g["id"] for g in self.call("open", s) if g["bad"]]
        _, state = self.walk(self.read(), "scan", "home")
        self.assertEqual(bad(state), [])
        self.assertIn("may not arrive", self.call("homeSays", state)["title"])
        _, state = self.walk(self.read(), "scan", ["lines", "ERROR could not send email to a@b.example"], "home")
        self.assertEqual(bad(state), ["mail"])
        self.assertIn("do not go out", self.call("homeSays", state)["title"])

    def test_lines_that_say_nothing_change_nothing_and_are_kept(self):
        step, state = self.walk(self.read(), "scan", ["pasted", "Listening on 8080"], ["lines", "Listening on 8080"])
        self.assertEqual((step, state["failing"], state["told"], state["pasted"]), ("scan", False, "unheard", "Listening on 8080"))
        self.assertEqual(self.walk(self.read(), "scan", ["lines", " "])[1]["told"], "no-lines")
        # what was read is not kept
        _, state = self.walk(self.read(), "scan", ["pasted", "mail to a@b.example"], ["lines", "mail to a@b.example"])
        self.assertNotIn("a@b.example", json.dumps(state))

    def test_what_was_pasted_goes_with_github(self):
        _, state = self.walk(self.read(), "scan", ["lines", "mail failed"], "home")
        self.assertFalse(self.walk(state, "links", "offCode")[1]["failing"])

    def test_the_report_is_offered_as_a_goal(self):
        self.assertIn("report", [g["id"] for g in self.call("found", self.read())])
        _, state = self.walk(self.read(), "scan", "choose", "next", "start", "later", "live", "yes", "later")
        step, state = self.walk(state, "receipt", "report")
        self.assertEqual((step, state["goal"], state["done"]), ("goal", "report", ["mail"]))
        # beside a goal at work it is written as the next one
        _, busy = self.walk(self.home(), "home", ["pick", "speed"], "next", "start", "home", ["look", 0])
        step, state = self.walk(busy, "receipt", "report")
        self.assertEqual((step, state["goal"], state["under"]["goal"], state["look"]), ("goal", "report", "speed", None))

    def test_railway_brings_no_new_reading(self):
        for back in ("scan", "home", "links"):
            state = self.home(cloud=False) if back != "scan" else self.read(cloud=False)
            step, got = self.walk(state, back, "cloud", "yes")
            self.assertEqual((step, got["cloud"], got["told"]), (back, True, "cloud-on"))

    # ---- where it runs, and whose account the code is in ----

    def test_an_app_that_runs_elsewhere_is_noted_and_nothing_goes_live_from_here(self):
        step, state = self.walk(self.connected(cloud=None), "connect", ["elsewhere", "Vercel"])
        self.assertEqual((step, state["runs"]), ("connect", "Vercel"))
        self.assertIn("Vercel", self.call("toldOf", state))
        self.assertIsNone(self.walk(state, step, ["elsewhere", "nowhere"])[1]["told"])
        _, state = self.walk(state, step, "read", ["put", KEY], "later", "choose", "next")
        self.assertEqual(state["runs"], "Vercel")
        step, state = self.walk(state, "budget", "start", "later", "live")
        self.assertEqual(step, "approve")
        self.assertIn("Vercel", self.call("toldOf", state))
        self.assertIsNone(self.walk(self.connected(cloud=None, runs="Vercel"), "connect", "cloud", "yes")[1]["runs"])

    def test_who_signed_in_by_mail_first_says_who_they_are_at_github(self):
        self.assertEqual(self.walk(self.call("start"), "connect", "code")[0], "github-code")
        mail = {**self.call("start"), "by": "email", "mail": "hello@crumb.example"}
        step, state = self.walk(mail, "connect", "code")
        self.assertEqual(step, "github-who")
        self.assertEqual(self.walk(state, step, "no")[0], "connect")
        step, state = self.walk(state, step, "yes")
        self.assertEqual((step, state["hub"]), ("github-code", True))
        self.assertEqual(self.walk(state, step, "yes", "code")[0], "github-code")          # once

    def test_the_address_of_the_code_says_whose_account_it_is(self):
        place = lambda text: self.walk(self.call("start"), "whose", ["look", text])[1]
        for text in ("github.com/maria/crumb-orders", " https://github.com/maria/crumb-orders.git ", "https://www.github.com/Maria/crumb-orders/tree/main"):
            self.assertEqual(place(text)["place"], {"name": "maria", "kind": "person"}, text)
        self.assertEqual(place("github.com/crumb/crumb-orders")["place"], {"name": "crumb", "kind": "org"})
        for text, told in (("", "bad-place"), ("crumb-orders", "bad-place"), ("gitlab.example/maria/x", "bad-place"), ("evilgithub.com/maria/x", "bad-place"), ("github.com/nobody-here/x", "no-place")):
            self.assertEqual((place(text)["place"], place(text)["told"]), (None, told), text)

    def test_code_in_somebodys_own_account_comes_in_only_through_them(self):
        step, state = self.walk(self.call("start"), "connect", "whose", ["look", "github.com/maria/crumb-orders"])
        self.assertEqual(self.walk(state, step, ["ask", "maria"])[1]["told"], "bad")
        step, state = self.walk(state, step, ["ask", " Maria@crumb.example "])
        self.assertEqual((step, state["host"], state["told"], state["people"]), ("connect", HOST, "invited-host", [{"mail": HOST, "role": "look", "in": False, "sent": "Wednesday", "old": False}]))
        # each step only after the one before it
        self.assertEqual(self.walk(state, step, "own")[1]["people"][0]["role"], "look")
        self.assertIsNone(self.walk(state, step, "lets")[1]["code"])
        _, came = self.walk(state, step, "came")
        self.assertIsNone(self.walk(came, step, "lets")[1]["code"])          # here, but not an owner
        _, own = self.walk(came, step, "own")
        self.assertFalse(self.call("ready", own))
        _, done = self.walk(own, step, "lets")
        self.assertTrue(self.call("ready", done))
        self.assertEqual(self.call("madeBy", done, "code"), HOST)
        # only they can say yes to a change
        self.assertEqual(self.call("yesBy", done), HOST)

    def test_a_change_in_their_account_waits_for_their_yes(self):
        theirs = self.read(host=HOST, place={"name": "maria", "kind": "person"}, codeBy=HOST, people=[{"mail": HOST, "role": "own", "in": True, "sent": "Wednesday", "old": False}])
        step, state = self.walk(theirs, "scan", "choose", "next", "start", "later", "live")
        self.assertEqual((step, state["told"]), ("approve", "host-write"))
        self.assertIn(HOST, self.call("toldOf", state))
        self.assertEqual(self.walk(state, step, "host")[0], "watching")
        step, state = self.walk(state, step, "host", "later", "undo", "yes")
        self.assertEqual((step, state["told"]), ("undo", "host-undo"))
        self.assertEqual(self.walk(state, step, "host")[0], "undoing")
        # nobody else's yes passes for theirs
        self.assertEqual(self.walk(self.read(), "scan", "choose", "next", "start", "later", "host")[0], "approve")

    def test_the_people_page_says_what_is_needed_at_github(self):
        self.assertIn("administrator of crumb-orders", self.call("atGitHub", self.home()))
        self.assertIn(HOST, self.call("atGitHub", self.home(host=HOST, codeBy=HOST, people=[{"mail": HOST, "role": "own", "in": True}])))

    def test_the_owners_answer_gives_no_right_by_itself(self):
        _, state = self.walk(self.call("start"), "connect", "code", "asked", "owner")
        self.assertEqual((state["code"], self.call("ready", state)), ("answered", False))
        _, done = self.walk(state, "connect", "finish")
        self.assertTrue(self.call("ready", done))
        _, no = self.walk(self.call("start"), "connect", "code", "asked", "refuses")
        self.assertEqual((no["code"], no["told"]), (None, "owner-no"))

    # ---- asked somebody else, and it waits (review of 27 Dec) ----

    def theirs(self, **more):
        return self.read(host=HOST, place={"name": "maria", "kind": "person"}, codeBy=HOST, people=[{"mail": HOST, "role": "own", "in": True, "sent": "Wednesday", "old": False}], **more)

    def test_once_asked_a_change_waits_for_them_and_not_for_the_customer(self):
        step, state = self.walk(self.theirs(), "scan", "choose", "next", "start", "later", "live")
        self.assertEqual(state["asked"], "live")
        _, home = self.walk(state, step, "home")
        self.assertEqual(self.call("homeSays", home)["asks"], f"Asked. It waits for {HOST}.")          # also after leaving the screen
        self.assertEqual(self.walk(home, "home", "open")[1]["asked"], "live")
        _, back = self.walk(state, step, "back", ["send", "Not like this"])
        self.assertIsNone(back["asked"])          # another version was not asked for
        self.assertIsNone(self.walk(state, step, "host")[1]["asked"])
        # an organisation's owner, whom GitHub asks
        _, org = self.walk(self.read(), "scan", "choose", "next", "start", "later", "live", "asked", "home")
        self.assertEqual(self.call("homeSays", org)["asks"], "Asked. It waits for the owner of crumb-orders.")
        self.assertEqual(self.walk(org, "home", "open", "live", "yes")[1]["asked"], None)

    def test_once_asked_an_undo_waits_for_them_too(self):
        step, state = self.walk(self.home(), "home", ["look", 0], "undo", "yes", "asked")
        self.assertTrue(self.call("undoAsked", state))
        _, home = self.walk(state, step, "home")
        self.assertTrue(self.call("undoAsked", self.walk(home, "home", ["look", 0], "undo")[1]))
        self.assertFalse(self.call("undoAsked", self.walk(state, step, "not")[1]))          # "Leave it live" takes it back
        _, done = self.walk(state, step, "yes", "yes", "later")
        self.assertIsNone(done["pending"])

    # ---- a change that cannot go live from here ----

    def elsewhere(self):
        return self.walk({**self.read(), "cloud": False, "runs": "Somewhere else"}, "scan", "choose", "next", "start", "later")

    def test_a_change_that_cannot_go_live_says_so_and_can_be_handed_over(self):
        step, state = self.elsewhere()
        self.assertEqual(self.call("homeSays", self.walk(state, step, "home")[1])["asks"], "Done on a copy. We cannot put it live.")
        self.assertEqual(self.call("runsAt", state), "another place")
        used = self.call("monthUsed", {**state, "stands": "approve"})
        step, home = self.walk(state, step, "handed")
        self.assertEqual((step, home["stands"], home["log"][-1]["end"], home["done"]), ("home", None, "handed", ["mail"]))
        self.assertEqual(self.call("monthUsed", home), used)          # what it used stays counted
        self.assertTrue(self.call("unsure", home, "mail"))
        self.assertEqual(self.walk(home, "home", ["look", 0], "undo")[0], "receipt")          # nothing of ours to undo
        # it may never go live there, so home does not forget it
        self.assertTrue(self.call("handedOver", home, "mail"))
        self.assertEqual(self.call("homeSays", home)["title"], "The email fix is handed over. Three more things need care.")
        self.assertIn("The email fix: handed over. We cannot see whether it is live.", self.call("liveSays", home))
        _, seen = self.walk(home, "home", ["look", 0], "came")
        self.assertEqual((seen["told"], self.call("unsure", seen, "mail"), self.call("handedOver", seen, "mail")), ("confirmed", False, False))
        self.assertNotIn("handed over", self.call("homeSays", {**seen, "look": None})["title"])
        step, normal = self.walk(self.read(), "scan", "choose", "next", "start", "later", "handed")
        self.assertEqual((step, normal["log"]), ("approve", []))          # only where it cannot go live

    def test_where_it_runs_elsewhere_no_right_is_promised_that_cannot_be_given(self):
        for runs, away in (("Somewhere else", ["runs", "live"]), (None, [])):
            rights = self.call("rights", self.connected(cloud=False, runs=runs))
            self.assertEqual([r["id"] for r in rights if r["when"] == "away"], away)
        self.assertNotIn("Railway then", str([r for r in self.call("rights", self.connected(cloud=False, runs="Vercel")) if r["when"] != "never"]))

    # ---- live, and nobody has seen that it works ----

    def test_what_nobody_has_seen_to_work_is_not_shown_as_mended(self):
        home = self.home()
        self.assertTrue(self.call("unsure", home, "mail"))
        self.assertIn("grey tick", self.call("liveSays", home))
        step, state = self.walk(home, "home", ["look", 0], "came")
        self.assertEqual((step, state["told"], self.call("unsure", state, "mail")), ("receipt", "confirmed", False))
        self.assertNotIn("grey tick", self.call("liveSays", state))
        self.assertFalse(self.call("unsure", {**home, "done": ["mail", "report"]}, "mail"))          # the app says it itself
        self.assertFalse(self.call("unsure", {**home, "done": ["speed"]}, "speed"))          # that is seen from outside
        _, undone = self.walk(state, step, "undo", "yes", "yes", "later")
        self.assertEqual(undone["confirmed"], [])

    def test_without_a_key_home_asks_for_one_first(self):
        _, home = self.walk(self.home(), "links", "offKey", "home")
        self.assertEqual(self.call("homeSays", home), {"asks": "There is no key for the model", "title": "Put one in?"})
        self.assertTrue(self.call("keyTrouble", home))

    # ---- by hand ----

    def test_an_undo_by_hand_is_told_only_as_long_as_railway_can(self):
        _, state = self.walk(self.home(), "home", ["look", 0], "undo")
        self.assertEqual(self.call("byHand", state), {"can": True, "newer": False})
        old = {**state, "log": state["log"] + [{**state["log"][0], "goal": "speed"}] * 6}
        self.assertFalse(self.call("byHand", old)["can"])
        self.assertTrue(self.call("byHand", old)["newer"])
        self.assertIsNone(self.call("byHand", {**state, "runs": "Vercel", "cloud": False}))

    # ---- the page Connections ----

    def test_each_connection_can_be_tried_at_once(self):
        for which, name in (("code", "GitHub"), ("cloud", "Railway"), ("key", "Anthropic")):
            _, state = self.walk(self.home(), "links", ["try", which])
            self.assertIn(name, self.call("toldOf", state))
            self.assertEqual(self.call("seen", state, which), "Seen just now")
            self.assertRegex(self.call("seen", self.home(), which), r"^(Seen|Last used) at \d\d:\d\d$")
        # one that is lost stays lost, and says so
        _, state = self.walk(self.home(), "links", "lost", ["try", "cloud"])
        self.assertFalse(state["cloud"])
        self.assertIn("still", self.call("toldOf", state))
        _, state = self.walk(self.home(), "links", "refused", ["try", "key"])
        self.assertEqual(state["key"], "refused")
        self.assertIn("still", self.call("toldOf", state))

    def test_after_disconnecting_it_says_what_is_still_to_do_there(self):
        _, state = self.walk(self.home(), "links", "offCloud", "offKey")
        self.assertEqual(state["todo"], {"cloud": "off", "key": "off"})
        _, state = self.walk(state, "links", ["done", "cloud"])
        self.assertEqual(state["todo"], {"key": "off"})
        # connected again, Railway's own list is right as it is
        _, state = self.walk(self.home(), "links", "offCloud", "cloud", "yes")
        self.assertEqual(state["todo"], {})
        # at GitHub nothing is left to do
        self.assertEqual(self.walk(self.home(), "links", "offCode")[1]["todo"], {})

    def test_the_account_says_what_its_deletion_cannot_do(self):
        says = self.call("goneSays", self.home())
        for word in ("Railway", "Anthropic"):
            self.assertIn(word, says)


if __name__ == "__main__":
    unittest.main()
