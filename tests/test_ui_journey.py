"""The customer's journey (CUS-1, with the key for the model of CUS-6): its steps and their order, what the harness may do at each, the clock, and where every choice leads.

ui/web/journey.js is run in node. The page is driven in tests/test_ui_journey_browser.py.
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ui"))

import server  # noqa: E402

WEB = ROOT / "ui" / "web"
# one node for the whole class: a call is a line in, its answer a line out
RUN = ("const J = require(process.argv[1]);"
       "require('readline').createInterface({ input: process.stdin }).on('line', line => { const [name, ...args] = JSON.parse(line);"
       "const got = typeof J[name] === 'function' ? J[name](...args) : J[name]; console.log(JSON.stringify(got === undefined ? null : got)); })")


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Journey(unittest.TestCase):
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

    def walk(self, *acts, step="signin", state=None):
        """The steps that the acts lead through, and the state at the end."""
        state, seen = state or self.call("start"), []
        for act, *given in acts:
            got = self.call("act", step, state, act, *given)
            step, state = got["step"], got["state"]
            seen.append(step)
        return seen, state

    # ---- the order, and what it may do ----

    def test_the_eight_screens_stand_in_the_order_of_the_task(self):
        steps = self.call("steps")
        self.assertEqual([s["id"] for s in steps if s["who"] == "you"], ["signin", "connect", "key", "scan", "goal", "budget", "approve", "receipt"])
        self.assertEqual([s["n"] for s in steps if s["who"] == "you"], list(range(1, 9)))
        self.assertEqual([s["id"] for s in steps if s["who"] == "harness"], ["reading", "working", "watching"])
        for s in steps:
            self.assertTrue(s["name"] and s["who" if s["who"] == "you" else "what"], s["id"])
            self.assertTrue(s["id"] == "working" or s["minutes"] > 0, s["id"])          # the work takes as long as its goal does
            if s["who"] == "you":
                self.assertTrue(s["asks"].endswith("?") and s["ifNot"], s["id"])
                self.assertLessEqual(len(s.get("decides", "")), 44, s["id"])          # one line of the path

    def test_it_never_holds_a_right_before_the_customer_gave_it_nor_after_the_change(self):
        may = {s["id"]: s["may"] for s in self.call("steps")}
        self.assertEqual(may, {"signin": 0, "connect": 1, "key": 1, "reading": 1, "scan": 1, "goal": 1, "budget": 2, "working": 2, "approve": 3, "watching": 3, "receipt": 1})

    def test_the_customer_decides_seven_times_and_the_receipt_asks_nothing(self):
        steps = self.call("steps")
        self.assertEqual([s["id"] for s in steps if s.get("decides")], ["signin", "connect", "key", "scan", "goal", "budget", "approve"])
        self.assertEqual(self.call("sums", self.call("start"))["decisions"], 7)

    # ---- the clock ----

    def test_the_clock_is_the_sum_of_the_minutes(self):
        state = self.call("start")
        rows = self.call("clock", state)
        self.assertEqual(rows[0], {"id": "signin", "at": "19:00", "minutes": 1})
        for a, b in zip(rows, rows[1:]):
            mins = lambda t: int(t[:2]) * 60 + int(t[3:])
            self.assertEqual(mins(a["at"]) + a["minutes"], mins(b["at"]), b["id"])
        sums = self.call("sums", state)
        by = {s["id"]: s["who"] for s in self.call("steps")}
        self.assertEqual(sums["you"], sum(r["minutes"] for r in rows if by[r["id"]] == "you"))
        self.assertEqual(sums["alone"], sum(r["minutes"] for r in rows if by[r["id"]] == "harness"))
        self.assertEqual((sums["you"], sums["alone"]), (18, 167))

    def test_sending_back_costs_time_and_tokens(self):
        state = self.call("start")
        _, after = self.walk(("back",), ("send", "Say sorry in the email"), step="approve", state=state)
        self.assertGreater(self.call("sums", after)["alone"], self.call("sums", state)["alone"])
        self.assertGreater(self.call("sums", after)["you"], self.call("sums", state)["you"])
        self.assertGreater(self.call("used", after), self.call("used", state))

    def test_minutes_in_words(self):
        for n, words in ((6, "6 min"), (60, "1 h"), (167, "2 h 47 min")):
            self.assertEqual(self.call("lasts", n), words)

    # ---- where the choices lead ----

    def test_the_straight_way_leads_through_every_step_in_order(self):
        seen, state = self.walk(("github",), ("yes",), ("code",), ("yes",), ("cloud",), ("yes",), ("read",), ("put", "sk-ant-example"), ("later",), ("choose",), ("next",), ("start",), ("later",), ("live",), ("yes",), ("later",))
        way = [s["id"] for s in self.call("steps")]
        self.assertEqual(["signin", *seen], ["signin", "github-in", "connect", "github-code", "connect", "railway", *way[1:-2], "github-live", *way[-2:]])
        self.assertEqual(state["end"], "live")

    def test_without_the_cloud_it_finds_the_same_as_railway_shows_no_errors(self):
        state = {**self.call("start"), "key": "on"}
        every = [g["id"] for g in self.call("found", state)]
        fewer = [g["id"] for g in self.call("found", {**state, "cloud": False})]
        self.assertEqual(every, ["mail", "report", "backup", "speed"])
        self.assertEqual(fewer, every)
        _, after = self.walk(("read",), ("later",), step="connect", state={**state, "code": "one", "repo": "crumb-orders"})
        self.assertEqual((after["cloud"], after["goal"]), (False, "mail"))

    def test_going_live_without_the_cloud_asks_for_it_first(self):
        state = {**self.call("start"), "cloud": False, "goal": "backup"}
        self.assertFalse(state["cloud"])
        seen, after = self.walk(("live",), ("yes",), ("live",), ("yes",), step="approve", state=state)
        self.assertEqual((seen, after["cloud"]), (["railway", "approve", "github-live", "watching"], True))
        seen, after = self.walk(("live",), ("no",), step="approve", state=state)
        self.assertEqual((seen, after["cloud"], after["told"]), (["railway", "approve"], False, "no-cloud"))

    def test_a_limit_below_what_the_work_needs_stops_it_and_asks(self):
        state = {**self.call("start"), "key": "on", "limit": 10}
        self.assertEqual(self.walk(("start",), ("later",), step="budget", state=state)[0], ["working", "limit"])
        self.assertEqual(self.call("used", state, "limit"), 10)          # never past it
        seen, more = self.walk(("more",), ("later",), step="limit", state=state)
        self.assertEqual((seen, more["limit"]), (["working", "approve"], 20))
        seen, stopped = self.walk(("stop",), step="limit", state=state)
        self.assertEqual((seen, stopped["end"]), (["receipt"], "stopped"))

    def test_work_that_was_stopped_can_go_on(self):
        seen, state = self.walk(("stop",), ("on",), ("more",), ("later",), step="limit", state={**self.call("start"), "key": "on", "limit": 10})
        self.assertEqual(seen, ["receipt", "limit", "working", "approve"])
        self.assertEqual((state["end"], state["from"], state["limit"]), (None, 10, 20))
        # what went live or was undone has nothing to go on with
        self.assertEqual(self.walk(("on",), step="receipt", state={**self.call("start"), "end": "live"})[0], ["receipt"])

    def test_sending_back_keeps_the_words_and_comes_to_the_customer_again(self):
        seen, state = self.walk(("back",), ("send", "Say sorry in the email"), ("later",), step="approve", state={**self.call("start"), "key": "on"})
        self.assertEqual(seen, ["sendback", "working", "approve"])
        self.assertEqual((state["sent"], state["said"]), (1, [{"text": "Say sorry in the email", "about": []}]))

    def test_sent_back_often_enough_it_reaches_the_limit_too(self):
        state = {**self.call("start"), "key": "on", "sent": 4}
        self.assertGreater(self.call("used", state), 20)
        self.assertEqual(self.walk(("later",), step="working", state=state)[0], ["limit"])

    def test_work_never_runs_backwards(self):
        # stopped at the limit: it goes on from there, for the time that is left
        state = {**self.call("start"), "key": "on", "limit": 10}
        first = self.call("leg", state)
        self.assertEqual((first["from"], first["to"], first["kind"]), (0, 10, "first"))
        _, more = self.walk(("more",), step="limit", state=state)
        second = self.call("leg", more)
        self.assertEqual((second["from"], second["to"], second["kind"]), (10, 13.2, "limit"))
        self.assertGreater(second["now"], 10)
        self.assertLessEqual(second["now"], 13.2)
        self.assertAlmostEqual(first["minutes"] + second["minutes"], 131, delta=1)
        # sent back: it goes on from what was used, for the 25 minutes that the words cost
        _, back = self.walk(("back",), ("send", "x"), step="approve", state={**self.call("start"), "key": "on"})
        third = self.call("leg", back)
        self.assertEqual((third["from"], third["to"], third["minutes"], third["kind"]), (13.2, 15.3, 25, "sent"))
        # a new start is a new run
        _, new = self.walk(("start",), step="budget", state=back)
        self.assertEqual((new["from"], new["sent"], new["said"]), (0, 0, []))
        _, other = self.walk(("pick", "speed"), step="scan", state=back)
        self.assertEqual((other["from"], other["sent"], other["said"]), (0, 0, []))

    def test_every_step_reached_by_a_tap_on_the_path_can_be(self):
        start = self.call("start")
        for state in (start, {**start, "limit": 10}, {**start, "goal": "backup", "limit": 10}, {**start, "end": "stopped", "limit": 10}, {**start, "sent": 4, "from": 19.5}):
            for step in (s["id"] for s in self.call("steps")):
                with self.subTest(step=step, state=state):
                    got = self.call("opened", step, state)["state"]
                    leg = self.call("leg", got)
                    self.assertLess(leg["from"], leg["to"])
                    if step in ("approve", "watching") or (step == "receipt" and got["end"] == "live"):
                        self.assertLessEqual(self.call("used", got), got["limit"])
                    if step == "receipt":
                        self.assertEqual(got["end"], state["end"] or "live")

    def test_what_the_checks_count_grows_with_the_customers_words(self):
        start = self.call("start")
        self.assertEqual(self.call("checked", start), [214, 6])
        self.assertEqual(self.call("checked", {**start, "sent": 2}), [216, 8])

    def test_the_example_keeps_the_promises_of_connect(self):
        # it reads the code, later counts and errors; it never holds names, a list of customers, or the value of a setting
        for goal in self.call("goals"):
            told = json.dumps(goal).lower()
            for word in ("password", "on a list", "sign-in"):
                self.assertNotIn(word, told, goal["id"])

    def test_the_next_goal_leaves_out_what_is_done_and_starts_clean(self):
        _, state = self.walk(("later",), ("home",), step="watching", state={**self.call("start"), "words": "Mine", "sent": 1, "said": [{"text": "x", "about": []}]})
        self.assertEqual(state["done"], ["mail"])
        self.assertEqual([g["id"] for g in self.call("found", state)], ["report", "backup", "speed"])
        self.assertEqual((state["goal"], state["words"], state["sent"], state["said"], state["end"]), ("report", None, 0, [], None))
        # what was undone or stopped is not done: it can be chosen again
        for end in ("undone", "stopped"):
            _, state = self.walk(("home",), step="receipt", state={**self.call("start"), "end": end})
            self.assertEqual(state["done"], [], end)

    def test_an_act_that_a_step_does_not_know_changes_nothing(self):
        state = self.call("start")
        self.assertEqual(self.call("act", "signin", state, "live"), {"step": "signin", "state": state})

    def test_an_address_opened_by_itself_shows_a_state_that_can_be(self):
        start = self.call("start")
        self.assertEqual(self.call("opened", "receipt", None)["state"]["end"], "live")
        self.assertLess(self.call("opened", "limit", None)["state"]["limit"], self.call("used", start))
        low = {**start, "limit": 10}
        self.assertGreater(self.call("opened", "approve", low)["state"]["limit"], self.call("used", low))
        self.assertEqual(self.call("opened", "nothing", None), None)
        there = {**start, "by": "github", "code": "one", "repo": "crumb-orders", "cloud": True, "scanned": True, "key": "on"}          # past Connect both are connected, and the key is there
        self.assertEqual(self.call("opened", "goal", None), {"step": "goal", "state": there})
        # a broken history of the browser is no state
        self.assertEqual(self.call("opened", "goal", {"layer": True}), {"step": "goal", "state": there})
        # and at Connect nothing is connected that was not
        self.assertEqual(self.call("opened", "connect", None)["state"]["code"], None)
        self.assertEqual(self.call("opened", "goal", {**start, "cloud": False})["state"]["cloud"], False)

    # ---- signing in and connecting (CUS-2) ----

    def rights(self, state):
        groups = {}
        for right in self.call("rights", state):
            groups.setdefault(right["when"], []).append(right["id"])
        return groups

    def test_no_at_github_or_railway_leads_back_and_gives_nothing(self):
        start = self.call("start")
        for first, act, told, back in (("signin", "github", "no-in", "signin"), ("connect", "code", "no-code", "connect"), ("connect", "cloud", "no-cloud", "connect")):
            seen, state = self.walk((act,), ("no",), step=first)
            self.assertEqual((seen[-1], state), (back, {**start, "told": told}))
        self.assertTrue(all(self.call("TOLD")[k] for k in ("no-in", "no-code", "no-cloud", "old", "again", "off-code", "off-cloud", "owner", "bad")))

    def test_what_was_told_goes_with_the_next_tap(self):
        _, state = self.walk(("code",), ("no",), ("code",), step="connect")
        self.assertIsNone(state["told"])

    def test_the_email_way_checks_the_address_and_ends_at_connect(self):
        for wrong in ("", "hello", "hello@", "a b@crumb.example", "hello@crumb", "@crumb.example"):
            seen, state = self.walk(("email",), ("send", wrong))
            self.assertEqual((seen[-1], state["told"], state["mail"]), ("email", "bad", None), wrong)
        seen, state = self.walk(("email",), ("send", " hello@crumb.example "), ("old",), ("again",), ("open",))
        self.assertEqual(seen, ["email", "mailed", "mailed", "mailed", "connect"])
        self.assertEqual((state["by"], state["mail"]), ("email", "hello@crumb.example"))

    def test_nothing_is_read_before_a_repository_is_there(self):
        start = self.call("start")
        for state in (start, {**start, "code": "all"}, {**start, "code": "asked", "repo": "crumb-orders"}, {**start, "cloud": True}):
            self.assertFalse(self.call("ready", state))
            self.assertEqual(self.walk(("read",), step="connect", state=state)[0], ["connect"])
        _, state = self.walk(("code",), ("asked",), ("owner",), ("finish",), step="connect")
        self.assertTrue(self.call("ready", state))

    def test_let_into_every_repository_it_waits_for_one_and_says_that_it_could_open_the_rest(self):
        _, state = self.walk(("code",), ("all",), step="connect")
        self.assertFalse(self.call("ready", state))
        self.assertEqual([r["name"] for r in self.call("rights", state) if r["when"] == "now"], ["Open all 4 of your repositories"])
        _, other = self.walk(("repo", "recipes"), step="connect", state=state)
        self.assertEqual((other["repo"], other["told"]), (None, "other"))          # the example knows one app, and says so
        _, state = self.walk(("repo", "crumb-orders"), step="connect", state=state)
        self.assertTrue(self.call("ready", state))
        self.assertIn("others", self.rights(state)["now"])
        _, state = self.walk(("code",), ("yes",), step="connect", state=state)
        self.assertIn("others", self.rights(state)["never"])
        # a name that is not on the list is no choice
        _, state = self.walk(("code",), ("all",), ("repo", "nothing"), step="connect")
        self.assertIsNone(state["repo"])

    def test_the_rights_follow_what_is_connected(self):
        start = self.call("start")
        never, later = ["others", "secrets", "data"], ["copy", "live", "reports"]
        self.assertEqual(self.rights(start), {"connect": ["code", "runs", "model"], "later": later, "never": never})
        self.assertEqual(self.rights({**start, "code": "one", "repo": "crumb-orders"}), {"now": ["code"], "connect": ["runs", "model"], "later": later, "never": never})
        both = {**start, "code": "one", "repo": "crumb-orders", "cloud": True}
        self.assertEqual(self.rights(both), {"now": ["code", "runs"], "connect": ["model"], "later": later, "never": never})
        self.assertEqual(self.rights({**both, "key": "on"})["now"], ["code", "runs", "model"])
        self.assertEqual(self.rights({**start, "code": "asked", "repo": "crumb-orders"})["connect"], ["code", "runs", "model"])          # asked for is not given
        _, state = self.walk(("offCode",), ("offCloud",), step="connect", state=both)
        self.assertEqual(self.rights(state), self.rights(start))
        self.assertEqual((state["code"], state["repo"], state["cloud"], state["told"]), (None, None, None, "off-cloud-new"))

    def test_every_right_is_explained(self):
        for right in self.call("rights", self.call("start")):
            with self.subTest(right["id"]):
                self.assertTrue(right["name"] and right["why" if right["when"] == "never" else "can"])
                if right["when"] != "never":
                    for key in ("cannot", "called", "ends"):
                        self.assertTrue(right[key], key)

    def test_no_right_is_called_never_that_another_one_grants(self):
        right = {r["id"]: r for r in self.call("rights", self.call("start"))}
        self.assertIn("password", right["code"]["know"])
        self.assertIn("kept at Railway", right["secrets"]["name"])          # not "your passwords": one in the code can be read
        self.assertIn("in your code", right["secrets"]["why"])
        # once the app reports, home and the receipt tell of orders and emails: the right says that it counts them
        self.assertIn("how many orders and emails", right["reports"]["can"])
        self.assertIn("each time", right["live"]["called"])

    def test_signing_out_keeps_the_connections_and_deleting_the_account_ends_them(self):
        state = {**self.call("start"), "by": "github", "code": "one", "repo": "crumb-orders", "cloud": True}
        seen, out = self.walk(("account",), ("out",), step="connect", state=state)
        self.assertEqual((seen, out["by"], out["code"], out["cloud"], out["told"]), (["account", "signin"], None, "one", True, "out"))
        _, gone = self.walk(("account",), ("gone",), step="connect", state=state)
        self.assertEqual(gone, {**self.call("start"), "told": "gone"})
        self.assertEqual(self.walk(("back",), step="account", state=state), (["connect"], state))

    def test_from_the_scan_railway_leads_back_to_it(self):
        state = {**self.call("start"), "code": "one", "repo": "crumb-orders", "cloud": False, "goal": "backup"}
        seen, after = self.walk(("cloud",), ("yes",), step="scan", state=state)
        self.assertEqual((seen, after["cloud"], after["back"]), (["railway", "scan"], True, None))
        self.assertEqual(self.walk(("cloud",), ("no",), step="scan", state=state)[0], ["railway", "scan"])

    def test_every_screen_between_belongs_to_a_step(self):
        ids = {s["id"] for s in self.call("steps")}
        subs = self.call("subs")
        self.assertEqual(set(subs), {"github-in", "email", "mailed", "github-who", "github-code", "whose", "railway", "account", "own", "ask", "limit", "sendback", "github-live", "undo", "undoing", "github-undo", "settings", "people", "invite", "person", "links", "usage"})
        for name, sub in subs.items():
            self.assertIn(sub["of"], ids | {"home"})
            self.assertEqual(self.call("stepOf", name)["id"], sub["of"])
            self.assertEqual(self.call("opened", name, None)["step"], name)
        self.assertTrue(self.call("opened", "mailed", None)["state"]["mail"])

    # ---- the example agrees with itself ----

    def test_each_goal_is_told_to_its_end(self):
        for goal in self.call("goals"):
            with self.subTest(goal["id"]):
                low, high = goal["guess"]
                self.assertTrue(low < goal["uses"] < high, "what it used lies in what it guessed")
                self.assertLessEqual(high, 20, "the limit that is chosen at first is enough")
                for key in ("title", "seen", "words", "doneWhen", "leaves", "changes", "risk", "why", "proof", "left", "live", "part"):
                    self.assertTrue(goal[key], key)
                self.assertGreater(goal["checks"][0], goal["checks"][1])

    def test_dollars_come_from_tokens_by_one_rate(self):
        self.assertEqual(self.call("dollars", 13.2), "about $6")
        self.assertEqual(self.call("dollars", 0.5), "under $1")
        self.assertEqual(self.call("tokens", 13.2), "13.2M")
        self.assertEqual(self.call("tokens", 20), "20M")

    def test_a_limit_that_is_likely_too_low_says_so(self):
        start = self.call("start")
        self.assertIn("probably", self.call("limitSays", {**start, "limit": 10}))
        self.assertNotIn("probably", self.call("limitSays", start))
        self.assertIn("20M", self.call("limitSays", start))


class Apart(unittest.TestCase):
    """The customer's screens never touch the harness's log."""

    def test_the_scripts_ask_for_nothing(self):
        for name in ("journey.js", "customer.js", "customer.html"):
            text = (WEB / name).read_text()
            self.assertNotRegex(text, r"fetch\(|XMLHttp|\.json\b|localStorage|innerHTML", name)
        self.assertNotIn("shell.js", (WEB / "customer.html").read_text())

    def test_it_says_that_it_is_invented(self):
        self.assertRegex((WEB / "customer.html").read_text(), r"(?i)invented")

    def test_no_name_from_the_owners_products(self):
        text = "".join((WEB / n).read_text() for n in ("journey.js", "customer.js", "customer.html")).lower()
        for word in ("stock", "splitfamilia", "revan", "nse"):
            self.assertIsNone(re.search(rf"\b{word}", text), word)

    def test_the_server_gives_it_at_an_address_of_its_own(self):
        with tempfile.TemporaryDirectory() as tmp:
            httpd = server.make_server(0, db=Path(tmp) / "none.db", font=Path(tmp) / "none")
            thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
            thread.start()
            try:
                conn = HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=10)
                conn.request("GET", "/customer?step=budget")
                reply = conn.getresponse()
                body = reply.read().decode()
                self.assertEqual(reply.status, 200)
                self.assertIn("app.js?page=customer", body)
                self.assertNotIn("{{version}}", body)
                conn.close()
            finally:
                httpd.shutdown()
                httpd.server_close()
                thread.join(5)


if __name__ == "__main__":
    unittest.main()
