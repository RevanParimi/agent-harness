"""What the Rules page says (SCR-10): ui/web/rulelogic.js, run in node on what ui/rules.py makes of an invented harness."""
from __future__ import annotations

import copy
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "ui"), str(ROOT / "tests")]

import rules  # noqa: E402
from test_ui_rules import NOW, Harness  # noqa: E402

RUN = ("const L = require(process.argv[1]); const [name, ...args] = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
       "process.stdout.write(JSON.stringify(L[name](...args)))")


def node(name, *args):
    run = subprocess.run(["node", "-e", RUN, str(ROOT / "ui" / "web" / "rulelogic.js")], input=json.dumps([name, *args]), capture_output=True, text=True, timeout=30)
    if run.returncode:
        raise AssertionError(run.stderr[-1500:])
    return json.loads(run.stdout)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Page(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            h = Harness(Path(tmp))
            h.phase("p1", "2027-03-05T03:00:00Z", handed=1)
            h.phase("p2", "2027-03-06T03:00:00Z", "opus", "xhigh", "claude-opus-5-6")
            h.phase("p3", "2027-03-07T03:00:00Z", "opus", "xhigh", "claude-opus-5-5")
            cls.data = rules.rules_data(h.places(), NOW)

    def view(self, change=None):
        d = copy.deepcopy(self.data)
        if change:
            change(d)
        return node("view", d)

    def rule(self, ident, change=None):
        return next(r for r in self.view(change)["rules"] if r["id"] == ident)

    def test_the_first_line_says_whether_it_asks_and_when_the_app_goes_out(self):
        v = self.view()
        self.assertEqual(v["headline"], "It works by itself, and asks you for 4 things. Code holds 5 of its 12 limits.")
        self.assertEqual(v["subLine"], "The app can next go out tomorrow at 00:10.")
        self.assertIsNone(v["warn"])

        def now_open(d):
            d["window"].update(open=True, next="2027-03-11T04:50:00Z")
            d["window"]["start"].update(state="now")
        self.assertTrue(self.view(now_open)["subLine"].endswith("The app may go out now, until 10:20."))
        self.assertTrue(self.view(lambda d: d["on"].update(bypass=False))["headline"].startswith("Whether it works without asking you cannot be told."))
        self.assertIn("When the app may go out cannot be read.", self.view(lambda d: d.update(window=None))["subLine"])

    def test_the_marks_are_counted_once_and_what_it_must_ask_is_counted_with_them(self):
        def told(change=None):
            return [(k["mark"], k["says"]) for k in self.view(change)["key"]]
        self.assertEqual(told(), [("lock", "5 held by code"), ("half", "5 held in part"), ("note", "Only written: 2 limits, and all 4 things it must ask you")])
        self.assertEqual(told(lambda d: d.update(asks=None))[-1], ("note", "Only written: 2 limits"))
        self.assertEqual(told(lambda d: d.update(asks=["anything"]))[-1], ("note", "Only written: 2 limits, and the 1 thing it must ask you"))
        self.assertEqual(told(lambda d: d["words"].update(account=None, login=None))[2:], [("note", "Only written: all 4 things it must ask you"), ("thin", "2 cannot be told")])
        self.assertEqual(told(lambda d: d["tried"]["force"].update(refused=False))[-1], ("gap", "1 not held"))
        self.assertEqual(told(lambda d: d["words"].update(commit=None)), told())                            # a right is no limit

    def test_every_rule_has_a_short_line_that_says_no_more_than_the_long_one(self):
        def lines(change=None):
            return {r["id"]: (r["short"], r["say"]) for r in self.view(change)["rules"]}
        for change in (None, lambda d: d["limits"].update(context=0, backup_h=None), lambda d: d["on"].update(scan=False, one_phase=False)):
            for name, (short, say) in lines(change).items():
                self.assertTrue(short and len(short) <= 62 and not short.endswith("."), (name, short))
                self.assertEqual([n for n in re.findall(r"[\d,]*\d", short) if n not in say], [], name)          # each number is the long line's
        got = lines()
        self.assertEqual(got["production"][0], "Only after a backup of the last 24 hours")
        self.assertEqual(got["context"][0], "Past 200,000 tokens it is asked to hand over")
        self.assertEqual(got["change"][0], "By the task’s card, during the beta; no backup asked for")
        self.assertEqual(lines(lambda d: d["tried"]["overwrite"].update(refused=True))["change"][0], "By the task’s card, during the beta")
        self.assertEqual(lines(lambda d: d["on"].update(scan=False))["scan"][0], "The scan is switched off")
        self.assertEqual(lines(lambda d: d["limits"].update(tasks=None))["tasks"][0], "Its limit cannot be read")

    def test_what_it_must_ask_has_its_name_and_its_examples(self):
        self.assertEqual([(a["name"], a["more"]) for a in self.view()["asks"]], [("What only you can do", "Your mailbox, a login"), ("Jobs, messages to users", None), ("Scope you set", "A story, changing their targets"), ("Anything that cannot be undone", None)])
        self.assertIsNone(self.view(lambda d: d.update(asks=None))["asks"])

    def test_the_first_decisions_and_what_is_behind_them(self):
        d = self.view()["decisions"]
        self.assertEqual(([x["name"] for x in d["first"]], d["rest"]), (["The bench, after the paper", "Go on, until 11 Mar 21:00 IST", "Beta grant"], "Show all 8"))

        def only(*holds):
            return lambda d: d.update(grants=[{**d["grants"][0], "name": f"G{n}", "holds": h, "until": ["WEB-1"], "ends": None} for n, h in enumerate(holds)])
        self.assertEqual(self.view(only(*["until"] * 3, *["standing"] * 12))["decisions"]["rest"], "12 more, which hold until you change them")
        self.assertEqual(self.view(only(*["until"] * 4, "standing"))["decisions"]["rest"], "Show all 5")
        self.assertIsNone(self.view(only("until", "standing"))["decisions"]["rest"])

    def test_a_guard_that_let_something_through_comes_first(self):
        v = self.view(lambda d: d["tried"]["force"].update(refused=False))
        self.assertEqual(v["headline"], "One guard does not hold: overwrite shared work.")
        self.assertEqual([r["word"] for r in v["bad"]], ["Not held"])
        v = self.view(lambda d: (d["tried"]["delete"].update(refused=False), d["on"].update(scan=False)))
        self.assertEqual(v["headline"], "2 guards do not hold: delete folders and get round the secret scan.")
        self.assertEqual([r["word"] for r in v["bad"]], ["Not held", "Switched off"])

    def test_one_of_two_answers_that_is_missing_is_no_yes(self):
        self.assertEqual(self.rule("scan", lambda d: d["tried"]["scanfile"].update(refused=None))["state"], "unknown")
        self.assertEqual(self.rule("scan", lambda d: d["tried"]["scanfile"].update(refused=False))["state"], "gap")
        v = self.view(lambda d: d.update(tried={}, unread=["guards"]))
        self.assertEqual({r["state"] for r in v["rules"] if r["id"] in ("push", "production", "delete", "force", "scan")}, {"unknown"})
        self.assertIn("5 rules cannot be told.", v["subLine"])
        self.assertEqual(v["warn"], "The command guards cannot be read, so a part of the page is missing.")

    def test_a_number_that_was_not_found_is_never_told(self):
        got = self.rule("context", lambda d: d["limits"].update(context=None))
        self.assertEqual((got["state"], got["say"]), ("unknown", "What it is held to cannot be read."))
        got = self.rule("context", lambda d: d["limits"].update(context=0))
        self.assertEqual((got["state"], got["say"]), ("off", "Without a limit: the budget is switched off."))
        v = self.view(lambda d: d["limits"].update(stuck=None))
        self.assertEqual((len(v["waits"]["list"]), v["warn"]), (5, "1 number could not be found where it was kept, and is left out."))

    def test_the_limits_in_words(self):
        self.assertEqual(self.rule("production", lambda d: d["limits"].update(backup_h=6))["say"], "Only after a backup, made in the last 6 hours.")
        self.assertEqual(self.rule("production", lambda d: d["limits"].update(backup_h=None))["say"], "Only after a backup.")
        self.assertEqual(self.rule("context")["say"], "Past 200,000 tokens it is asked, once, to finish its step and hand over to a fresh session.")
        self.assertEqual(self.rule("context", lambda d: d["on"].update(budget=False))["word"], "Switched off")
        self.assertEqual(self.rule("context")["lately"], "1 of 3 phases in the last 7 days was asked.")
        self.assertEqual(self.rule("suite")["say"], "Through the test guard: one run at a time, stopped over 2,400 MB or after 90 minutes. Nothing stops a run without it.")
        self.assertNotIn("Nothing stops", self.rule("suite", lambda d: d["tried"]["tests"].update(refused=True))["say"])
        self.assertEqual(self.rule("tasks")["say"], "At 700 processes the largest command is ended, if that one holds 300 or more.")
        self.assertEqual((self.rule("tasks")["word"], self.rule("tasks")["short"]), ("Held in part", "At 700 processes a command that holds 300 or more is ended"))
        self.assertIn("Many small ones", self.rule("tasks")["but"])
        self.assertNotIn("Reached", self.rule("tasks", lambda d: d["stepped"].update(full=2, ended=1))["say"])                    # said under "Lately"
        self.assertEqual(self.rule("tasks")["lately"], "Not reached in the last 7 days.")
        self.assertEqual(self.rule("tasks", lambda d: d["stepped"].update(ended=1, full=2))["lately"],
                         "In the last 7 days: it ended a command once and the line was reached twice with no single large command to end.")
        self.assertEqual(self.rule("suite", lambda d: d.update(suites={"from": "2027-03-01", "n": 5, "memory": 0, "time": 1}))["lately"], "5 runs since Mon 1 Mar: none stopped for memory, 1 for time.")

    def test_a_written_rule_is_only_written_and_one_that_is_gone_says_so(self):
        self.assertEqual([r["word"] for r in self.view()["rules"] if r["id"] in ("account", "commit")], ["Allowed", "Only written"])
        self.assertEqual(self.rule("account", lambda d: d["words"].update(account=None))["word"], "No longer written")
        self.assertEqual(self.rule("account", lambda d: d.update(words=None))["word"], "Cannot be told")

    def test_a_lock_is_only_for_what_code_holds_whole(self):
        rules = {r["id"]: r["word"] for r in self.view()["rules"]}
        self.assertEqual({k for k, w in rules.items() if w == "Held by code"}, {"push", "production", "delete", "force", "scan"})
        self.assertEqual({k for k, w in rules.items() if w == "Held in part"}, {"context", "spend", "suite", "fixes", "tasks"})
        self.assertEqual(self.rule("fixes", lambda d: d["on"].update(one_phase=False))["word"], "Only written")

    def test_what_gets_past_a_guard_is_said_with_it(self):
        self.assertIn("Overwriting data is not a delete: it is let through without a backup.", self.rule("production")["but"])
        self.assertIn("No backup is asked for.", self.rule("change")["say"])

        def held(d):
            d["tried"]["overwrite"].update(refused=True)
        self.assertNotIn("Overwriting", self.rule("production", held)["but"])                               # the day the guard learns it, the page stops saying so
        self.assertNotIn("No backup", self.rule("change", held)["say"])
        for name in ("push", "delete", "force", "scan"):
            self.assertIn("does not see what is hidden in a script", self.rule(name)["but"])

    def test_the_hours_and_what_is_written_beside_them(self):
        h = self.view()["hours"]
        self.assertEqual((h["state"], h["next"], h["other"]), ("Closed now", "Opens tomorrow at 00:10.", True))
        self.assertEqual([(d["name"], d["says"]) for d in h["week"]][:2] + [(h["week"][4]["name"], h["week"][4]["says"])], [("Today", "00:10 to 06:20"), ("Fri 12", "00:10 to 06:20"), ("Mon 15", "00:10 to 03:00, 04:00 to 06:20")])
        self.assertEqual((round(h["week"][0]["open"][0]["left"], 2), round(h["week"][0]["open"][0]["width"], 2), round(h["week"][0]["now"], 2)), (0.69, 25.69, 39.58))
        self.assertEqual(h["note"], "Your instructions list other hours (the thin grey bars). Only the hours that the code holds count.")

        def built(d):
            for x in d["window"]["week"]:
                x["open"] = x["written"]
        h = self.view(built)["hours"]
        self.assertEqual((h["other"], h["note"], h["week"][0]["written"]), (False, None, []))               # the same hours: nothing is told of it
        self.assertIn("do not hold the same hours", self.view(lambda d: d["window"].update(agree=False))["hours"]["note"])

    def test_pushes_against_the_hours(self):
        def pushes(n, *outside):
            return self.view(lambda d: d["window"].update(pushes={"days": 14, "n": n, "outside": [{"at": a, "by": b} for a, b in outside]}))["hours"]
        self.assertEqual(pushes(0)["pushes"], "No push in the last 14 days.")
        self.assertEqual(pushes(1)["pushes"], "1 push in the last 14 days, inside these hours.")
        self.assertEqual(pushes(3)["pushes"], "3 pushes in the last 14 days, all inside these hours.")
        got = pushes(3, ("2027-03-09T07:30:00Z", "session"))
        self.assertEqual((got["pushes"], got["outside"]), ("3 pushes in the last 14 days. 1 was at a time that is closed under the present rule:", "Tue 9 Mar 13:00, by a session."))
        got = pushes(9, ("2027-03-09T07:30:00Z", "runner"), ("2027-03-10T07:30:00Z", "runner"))
        self.assertEqual((got["pushes"], got["outside"]), ("9 pushes in the last 14 days. 2 were at times that are closed under the present rule:", "Tue 9 Mar 13:00 and Wed 10 Mar 13:00, all by the runner."))
        self.assertEqual(pushes(9, ("2027-03-09T07:30:00Z", "runner"), ("2027-03-10T07:30:00Z", "session"))["outside"], "Tue 9 Mar 13:00, by the runner, and Wed 10 Mar 13:00, by a session.")

    def test_whether_a_release_can_start_is_told_not_only_whether_the_hours_are_open(self):
        def told(state, went=None, after="2027-03-11T14:40:00Z", until="2027-03-11T04:31:00Z"):
            v = self.view(lambda d: d["window"].update(open=state != "shut", next=until, start={"need": 45, "once": True, "state": state, "went": went, "next": after}))
            return v["hours"]["state"], v["hours"]["next"], v["subLine"]
        self.assertEqual(told("now"), ("Open now", "Until 10:01.", "The app may go out now, until 10:01."))
        self.assertEqual(told("now", until=None), ("Open now", "It does not close in the next 8 days.", "The app may go out now."))
        self.assertEqual(told("late"), ("Too late to start", "The hours close at 10:01. It can next go out today at 20:10.", "It is too late to start a release before 10:01. It can next go out today at 20:10."))
        self.assertEqual(told("used", "2027-03-11T03:37:00Z"), ("Already used", "It went out at 09:07. It can next go out today at 20:10.", "The app went out at 09:07. It can next go out today at 20:10."))
        self.assertEqual(told("used"), ("Already used", "These hours had their release. It can next go out today at 20:10.", "These hours had their release. It can next go out today at 20:10."))
        self.assertEqual(told("testing"), ("Being tested", "It goes out if its tests pass before 10:01.", "A release is being tested. It goes out if its tests pass before 10:01."))
        self.assertEqual(told("shut"), ("Closed now", "Opens today at 20:10.", "The app can next go out today at 20:10."))
        self.assertEqual(told("late", after=None)[2], "It is too late to start a release before 10:01. It does not go out again in the next 8 days.")
        self.assertEqual(told("shut", after=None), ("Closed now", "It does not open in the next 8 days.", "The app does not go out in the next 8 days."))

    def test_every_day_tells_its_times(self):
        days = [[[10, 345], [485, 560], [890, 1025]], [], [[10, 345]]]

        def three(d):
            d["window"]["week"] = [{"day": f"2027-03-{11 + n}", "open": x, "written": None} for n, x in enumerate(days)]
        self.assertEqual([x["line"] for x in self.view(three)["hours"]["week"]], ["Today: 00:10 to 05:45, 08:05 to 09:20, 14:50 to 17:05.", "Fri 12: closed all day.", "Sat 13: 00:10 to 05:45."])

    def test_the_week_is_named_with_what_it_holds(self):
        def link(change):
            return self.view(change)["hours"]["more"]
        out = [{"at": "2027-03-09T07:30:00Z", "by": "session"}]

        def same(d):
            for x in d["window"]["week"]:
                x["written"] = x["open"]
            d["window"].update(pushes=None)
        self.assertEqual(link(same), "The whole week")
        self.assertEqual(link(lambda d: d["window"].update(pushes=None)), "The whole week, and a difference in the hours")
        self.assertEqual(link(lambda d: (same(d), d["window"].update(pushes={"days": 14, "n": 3, "outside": out}))), "The whole week, and what went out")
        self.assertEqual(link(lambda d: d["window"].update(pushes={"days": 14, "n": 3, "outside": out * 2})), "The whole week, a difference in the hours, and what went out")

    def test_which_waiting_times_reach_the_phone(self):
        w = self.view()["waits"]
        self.assertEqual([(x["value"], x["calls"]) for x in w["list"] if x["calls"]], [("5 min", "on a question for permission"), ("60 min", "idle with nothing running")])
        self.assertEqual(w["rest"], "4 more: phases in one start, tries at a usage limit, reminders, the evening reading")
        self.assertIn("the evening reading, which is off", self.view(lambda d: d["on"].update(evening=False))["waits"]["rest"])

    def test_the_rules_behind_the_hours(self):
        def rules(need, once, why, first="2027-03-11"):
            def change(d):
                d["window"]["start"].update(need=need, once=once)
                d["window"].update(why=why)
                d["window"]["week"][0]["day"] = first
            return self.view(change)["hours"]["rules"]
        self.assertEqual(rules(None, False, None), [])
        self.assertEqual(rules(45, True, None), ["A release needs 45 open minutes to start. Each open stretch has one at most."])
        self.assertEqual(rules(45, False, {"due": 40, "gap": None, "review": False, "first": True}), ["Closed while a job of the app runs or is due within 40 minutes.", "A release needs 45 open minutes to start."])
        self.assertEqual(rules(None, False, {"due": 40, "gap": 60, "review": True, "first": True}, "2027-04-01"),
                         ["Closed while a job of the app runs or is due within 40 minutes, before the daily review and in gaps under 60 minutes. On the 1st it opens after the monthly jobs."])

    def test_the_models_with_what_really_ran(self):
        m = self.view()["models"]
        self.assertEqual([(r["name"], r["effort"]) for r in m["rows"]], [("Sonnet 5.6", "high effort"), ("Opus 5.6", "extra high effort"), ("Opus 5.6", "extra high effort")])
        self.assertEqual([(p["family"], p["n"], p["says"]) for p in m["ran"]["parts"]], [("opus", 2, "Opus 5.5: 1, Opus 5.6: 1"), ("sonnet", 1, "Sonnet 5.6: 1")])
        self.assertEqual(m["ran"]["says"], "3 phases in the last 7 days, all on the model and effort set here.")
        self.assertEqual([r["few"] for r in m["rows"]], ["Light work", "Money, and fresh reviews", "Check of Sonnet’s code"])
        self.assertEqual(m["more"], "Effort, and what really ran")
        # a light story's review on the light model with the reviewer's effort is the runner's own rule; the money model at a lower one is not
        def ran(d):
            d["ran"]["by"] = [{"asked": "sonnet", "effort": "xhigh", "model": "claude-sonnet-5-6", "n": 2}, {"asked": "opus", "effort": "high", "model": "claude-opus-5-6", "n": 1}]
        self.assertEqual(self.view(ran)["models"]["ran"]["says"], "3 phases in the last 7 days, 1 on a model or effort that is not set here.")
        self.assertEqual(self.view(ran)["models"]["more"], "Effort, and what really ran: 1 of 3 not as set")
        self.assertEqual(self.view(lambda d: d.update(ran=None))["models"]["more"], "Effort of each")
        self.assertEqual(self.view()["models"]["ran"]["other"], "1 ran on another version than the one named here.")

    def test_decisions_by_how_long_they_hold(self):
        d = self.view()["decisions"]
        self.assertEqual([(g["name"], [x["name"] for x in g["list"]]) for g in d["groups"]], [("For now", ["The bench, after the paper", "Go on, until 11 Mar 21:00 IST"]), ("Until you change them", ["Beta grant", "Read-only production reads", "Evening triage"]), ("Ended", ["A night", "Go on, until 11 Mar 06:30 IST", "An old thing"])])
        self.assertEqual([x["says"] for g in (0, 2) for x in d["groups"][g]["list"]], ["Until WEB-1 and WEB-2 are done", "Until today at 21:00", "Its time is over; it is cleared away in the evening", "Ended today at 06:30", "Its time is over; it is cleared away in the evening"])
        self.assertEqual((d["all"][0]["id"], d["all"][0]["day"]), ("d-beta-grant", "9 Dec 2026"))           # another year is said
        self.assertEqual(d["all"][3]["day"], "1 Mar")

    def test_a_switched_off_evening_and_the_guards_reach(self):
        self.assertEqual(self.view(lambda d: d["on"].update(evening=False))["waits"]["list"][-1]["value"], "Off")
        self.assertIn("A chat that you start yourself does not have it.", self.view()["reach"])
        self.assertIn("and your own chats", self.view(lambda d: d.update(chats=True))["reach"])

    def test_a_models_name(self):
        self.assertEqual([node("modelName", x) for x in ("claude-opus-5-6", "sonnet", "claude-opus-6", "", None)], ["Opus 5.6", "Sonnet", "Opus 6", "Not known", "Not known"])


if __name__ == "__main__":
    unittest.main()
