"""What the Sessions page says and adds up (SCR-2): ui/web/sessionlogic.js, run in node. Invented sessions only."""
from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from datetime import datetime
from pathlib import Path

LOGIC = Path(__file__).resolve().parents[1] / "ui" / "web" / "sessionlogic.js"
RUN = ("const L = require(process.argv[1]);"
       "const [name, ...args] = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
       "const got = L[name](...args); process.stdout.write(JSON.stringify(got === undefined ? null : got))")


def session(ident, start="2027-03-10T14:00:00Z", end="2027-03-10T14:30:00Z", **more):
    return {"id": ident, "kind": "phase", "start": start, "end": end, "model": "opus", "story": "WEB-41", "step": "build",
            "work": "build", "result": "done", "finished": False, "asks": None, "text": "Did the thing.", "peak": 150000,
            "tokens": 1000000, "tools": 10, "cost_usd": 1.0, "helpers": 0, **more}


def log(*sessions, now="2027-03-11T04:00:00Z", read="2027-03-11T03:50:00Z"):
    return {"now": now, "collected_at": read, "tonight": "2027-03-10", "budget": 200000, "sessions": list(sessions)}


def detail(**more):
    return {**session("p1"), "budget": 200000, "has_session": True, "peak": 383000, "bars": [], "questions": [], "steps": [],
            "filled": [{"key": "read", "tokens": 200000}, {"key": "start", "tokens": 183000}], **more}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Page(unittest.TestCase):
    def call(self, name, *args):
        run = subprocess.run(["node", "-e", RUN, str(LOGIC)], input=json.dumps([name, *args]), capture_output=True, text=True,
                             timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def view(self, data, chosen=None, night=None, order="late"):
        return self.call("view", data, chosen, night, order)

    def ids(self, *args, **more):
        return [s["id"] for s in self.view(*args, **more)["sessions"]]


class Head(Page):
    def test_the_headline_counts_the_sessions_and_those_over_the_budget(self):
        data = log(session("a", peak=200000), session("b", peak=200001), session("c", start="2027-02-01T14:00:00Z", peak=None))
        self.assertEqual(self.view(data)["headline"], "3 sessions since 1 February. 1 went over the 200K budget.")
        self.assertEqual(self.view(data, night="2027-03-10")["headline"],
                         "2 sessions on the night of 10 March. 1 went over the 200K budget.")
        self.assertEqual(self.view(data, {"size": ["l"]})["headline"], "1 session matches. It went over the 200K budget.")
        self.assertEqual(self.view(data, {"size": ["m"]})["headline"], "1 session matches. None went over the 200K budget.")
        self.assertEqual(self.view(data, {"q": "zzz"})["headline"], "Nothing matches. Loosen a filter to see the sessions again.")
        self.assertEqual(self.view(data, night="2027-03-02")["headline"], "No session began on the night of 2 March.")
        self.assertEqual(self.view(log())["headline"], "The log holds no session yet.")

    def test_a_thousand_sessions_are_written_with_a_comma(self):
        got = self.view(log(*[session(f"s{i}", peak=300000) for i in range(1200)], session("small")))
        self.assertEqual(got["headline"], "1,201 sessions since 10 March. 1,200 went over the 200K budget.")
        self.assertTrue(got["subLine"].startswith("1,201 by the autopilot."), got["subLine"])

    def test_the_line_under_it_says_who_ran_and_the_tokens_in_view(self):
        data = log(session("a", helpers=2), session("b", kind="manual", story=None, tokens=14200000), session("c", kind="bench", tokens=None))
        self.assertEqual(self.view(data)["subLine"],
                         "1 by the autopilot, 1 chat, 1 bench trial, with 2 helpers. 15.2M tokens. Log read Thu 09:20.")

    def test_tokens_are_written_short(self):
        for n, text in ((0, "0"), (999, "999"), (1000, "1K"), (999499, "999K"), (999500, "1.0M"), (14230000, "14.2M"),
                        (99960000, "100M"), (999600000, "1.0B"), (9120000000, "9.1B")):
            self.assertEqual(self.call("tokens", n), text)

    def test_an_old_reading_is_said(self):
        self.assertIsNone(self.view(log())["behind"])
        self.assertEqual(self.view(log(read="2027-03-11T02:50:00Z"))["behind"], "2027-03-11T02:50:00Z")


class Choosing(Page):
    def test_the_filters_combine_and_each_choice_shows_what_it_would_give(self):
        data = log(session("a"), session("b", model="sonnet"), session("c", kind="manual", result=None, work=None, peak=250000))
        self.assertEqual(self.ids(data, {"model": ["opus"], "kind": ["phase"]}), ["a"])
        facets = self.view(data, {"model": ["opus"]})["facets"]
        self.assertEqual([(o["key"], o["count"]) for o in facets["model"]], [("opus", 2), ("sonnet", 1)])
        self.assertEqual([(o["key"], o["count"]) for o in facets["kind"]], [("phase", 1), ("manual", 1)])
        self.assertEqual([(o["key"], o["count"]) for o in facets["result"]], [("done", 1), ("none", 1)])
        self.assertEqual([(o["key"], o["count"]) for o in facets["size"]], [("m", 1), ("l", 1)])

    def test_the_time_is_counted_back_from_now_and_not_offered_on_one_night(self):
        data = log(session("a"), session("b", start="2027-03-06T14:00:00Z"), session("c", start="2027-02-20T14:00:00Z"))
        self.assertEqual(self.ids(data, {"when": ["d1"]}), ["a"])
        self.assertEqual(self.ids(data, {"when": ["d7"]}), ["a", "b"])
        got = self.view(data, {"when": ["d1"]}, night="2027-03-06")
        self.assertEqual(([s["id"] for s in got["sessions"]], got["filtered"], "when" in got["facets"]), (["b"], False, False))

    def test_the_search_reads_the_task_the_step_and_the_words(self):
        data = log(session("a"), session("b", story=None, step=None, text="Why is it slow?"))
        self.assertEqual(self.ids(data, {"q": " SLOW "}), ["b"])
        self.assertEqual(self.ids(data, {"q": "web-41 build"}), ["a"])
        self.assertEqual(self.ids(data, {"story": "WEB-41"}), ["a"])

    def test_the_sizes_break_at_the_budget(self):
        for peak, key in ((0, "s"), (100000, "s"), (100001, "m"), (200000, "m"), (200001, "l"), (300001, "x"), (None, "unknown")):
            self.assertEqual(self.call("sizeOf", peak), key, peak)

    def test_the_four_sizes_are_always_drawn_in_their_order(self):
        got = self.view(log(session("a", peak=350000), session("b", peak=None)))["sizes"]
        self.assertEqual([(o["key"], o["count"]) for o in got], [("s", 0), ("m", 0), ("l", 0), ("x", 1), ("unknown", 1)])

    def test_the_choice_of_what_has_no_work_is_named_for_what_it_holds(self):
        got = self.view(log(session("a"), session("b", kind="manual", work=None)))["facets"]["work"]
        self.assertEqual([(o["key"], o.get("name")) for o in got], [("build", None), ("unknown", "Chats, trials, no task")])

    def test_the_order_puts_what_was_not_recorded_last(self):
        data = log(session("a", peak=None, tokens=None), session("b", peak=5, tokens=9), session("c", peak=7, tokens=8))
        self.assertEqual(self.ids(data, order="peak"), ["c", "b", "a"])
        self.assertEqual(self.ids(data, order="tokens"), ["b", "c", "a"])

    def test_a_filter_does_not_change_the_scale_of_the_bars(self):
        data = log(session("a", peak=800000), session("b", peak=50000, model="sonnet"))
        self.assertEqual([self.view(data, f)["scale"] for f in (None, {"model": ["sonnet"]})], [500000, 500000])

    def test_in_the_order_of_size_the_longest_bar_is_the_scale(self):
        data = log(session("a", peak=830000), session("b", peak=50000, model="sonnet"))
        self.assertEqual([self.view(data, f, order="peak")["scale"] for f in (None, {"model": ["sonnet"]})], [830000, 500000])


class Nights(Page):
    def test_a_night_is_six_in_the_evening_to_eight_in_the_morning(self):
        for start, night in (("2027-03-10T12:29:00Z", None), ("2027-03-10T12:30:00Z", "2027-03-10"),
                             ("2027-03-11T02:29:00Z", "2027-03-10"), ("2027-03-11T02:30:00Z", None)):
            self.assertEqual(self.call("nightOf", start), night, start)

    def test_the_arrows_lead_to_the_nights_that_have_a_session(self):
        data = log(session("a"), session("b", start="2027-03-06T14:00:00Z"), session("day", start="2027-03-08T06:00:00Z"))
        ways = lambda night: [self.view(data, night=night)[k] for k in ("earlier", "later")]
        self.assertEqual(ways(None), ["2027-03-10", None])
        self.assertEqual(ways("2027-03-10"), ["2027-03-06", None])
        self.assertEqual(ways("2027-03-06"), [None, "2027-03-10"])

    def test_the_list_is_cut_into_days_that_count_all_their_sessions(self):
        data = log(session("a"), session("b", start="2027-03-10T13:00:00Z"), session("c", start="2027-03-09T19:00:00Z"),
                   session("d", start="2027-03-09T10:00:00Z"))                       # c: 00:30 on the 10th
        view = self.view(data)
        got = self.call("days", view, "late", 2)
        self.assertEqual([(g["day"], g["count"], [s["id"] for s in g["sessions"]]) for g in got], [("2027-03-10", 3, ["a", "b"])])
        self.assertEqual([g["day"] for g in self.call("days", view, "late", 9)], ["2027-03-10", "2027-03-09"])
        self.assertEqual([g["day"] for g in self.call("days", view, "peak", 9)], [None])

    def test_the_next_session_is_the_next_one_of_the_list_and_ends_at_its_ends(self):
        data = log(session("a"), session("b", start="2027-03-10T13:00:00Z", model="sonnet"), session("c", start="2027-03-10T12:45:00Z"))
        view = self.view(data, {"model": ["opus"]}, order="peak")
        self.assertEqual([self.call("beside", view, "a", -1), self.call("beside", view, "a", 1), self.call("beside", view, "b", 1)],
                         ["c", None, None])


class One(Page):
    def says(self, **more):
        return self.call("one", detail(**more))["headline"]

    def test_the_headline_says_how_big_and_what_filled_it(self):
        self.assertEqual(self.says(), "WEB-41: this session grew to 383K, 183K past the budget. The files it read filled most of it.")
        self.assertEqual(self.says(filled=[{"key": "command", "tokens": 150000}]),
                         "WEB-41: this session grew to 383K, 183K past the budget. The output of commands filled the largest part.")
        self.assertEqual(self.says(peak=134000, story=None, kind="manual", filled=[]), "This chat stayed within the budget, at 134K.")
        self.assertEqual(self.says(peak=200400, filled=[]), "WEB-41: this session grew to 200K, just past the budget.")
        self.assertEqual(self.says(result="running", filled=[]), "WEB-41: this session has grown to 383K, 183K past the budget.")

    def test_the_smallest_parts_are_one_line_and_the_sum_holds(self):
        parts = [("read", 380000), ("own", 2000), ("edit", 600), ("other", 400)]
        got = self.call("one", detail(filled=[{"key": k, "tokens": n} for k, n in parts]))["filled"]
        self.assertEqual([(f["name"], f["tokens"]) for f in got], [("Files it read", 380000), ("3 smaller parts", 3000)])
        self.assertEqual(len(self.call("one", detail(filled=[{"key": k, "tokens": n} for k, n in parts[:2]]))["filled"]), 2)

    def test_what_was_not_recorded_is_said(self):
        self.assertEqual(self.says(has_session=False, peak=None), "WEB-41: this session left no record of its size.")
        self.assertEqual(self.says(peak=None, filled=[]), "WEB-41: this session made no call to a model.")

    def test_a_bar_is_split_at_the_budget(self):
        got = self.call("one", detail(peak=400000, bars=[{"size": 100000}, {"size": 400000}]))
        self.assertAlmostEqual(got["bars"][0]["inside"], 100000 / 424000)
        self.assertEqual(got["bars"][0]["past"], 0)
        self.assertAlmostEqual(got["bars"][1]["inside"], got["line"])
        self.assertAlmostEqual(got["bars"][1]["past"], 200000 / 424000)

    def test_the_systems_notes_are_kept_apart_from_what_was_asked(self):
        got = self.call("one", detail(questions=[{"by": "owner"}, {"by": "system"}, {"by": "runner"}]))
        self.assertEqual(([q["by"] for q in got["asked"]], len(got["noted"])), (["owner", "runner"], 1))

    def test_the_steps_are_the_biggest_of_all_of_one_tool_or_those_that_failed(self):
        d = detail(steps=[{"tool": "Read", "tokens": 9, "n": 5, "failed": False}, {"tool": "Bash", "tokens": 7, "n": 9, "failed": True},
                          {"tool": "Bash", "tokens": 3, "n": 2, "failed": True}, {"tool": "Bash", "tokens": 0, "n": 1, "failed": False}])
        pick = lambda *a: [s["n"] for s in self.call("steps", d, *a)]
        self.assertEqual(pick(None, 2), [5, 9])
        self.assertEqual(pick(None, 9), [5, 9, 2])
        self.assertEqual(pick("Bash", 9), [9, 2, 1])
        self.assertEqual(pick("failed calls", 9), [2, 9])

    def test_a_bar_says_what_brought_the_most_and_not_only_the_biggest_call(self):
        bar = {"n": 193, "last": 198, "at": "2027-03-10T14:11:00Z", "size": 335000, "added": 21000, "cut": False,
               "lead": {"key": "own", "tokens": 9000}, "top": {"tool": "Bash", "what": "List", "tokens": 2000}}
        say = lambda **more: self.call("told", {**session("p1"), "now": "2027-03-11T04:00:00Z"}, {**bar, **more})
        self.assertEqual(say(), "Calls 193 to 198, 19:41: 335K, up 21K. Its own writing added the largest part: 9K."
                                " The biggest single call: Bash (List), 2K.")
        self.assertIn("Its own writing added most of it: 11K.", say(lead={"key": "own", "tokens": 11000}))
        self.assertIn("335K, and it was cut back here.", say(cut=True))
        self.assertEqual(say(n=1, last=1, added=0, lead=None, top=None), "Call 1, 19:41: 335K.")

    def test_a_session_over_more_than_one_day_names_the_day_of_every_moment(self):
        at = lambda **more: self.call("moment", {**session("p1"), "now": "2027-03-11T04:00:00Z", **more}, "2027-03-10T18:31:00Z")
        self.assertEqual(at(end="2027-03-10T19:00:00Z", start="2027-03-10T18:31:00Z"), "00:01")
        self.assertEqual(at(end="2027-03-10T19:00:00Z", start="2027-03-10T18:29:00Z"), "11 Mar 00:01")      # past midnight
        self.assertEqual(at(end=None, start="2027-03-10T18:31:00Z"), "00:01")                             # it runs, since today
        self.assertEqual(at(end=None, start="2027-03-09T18:31:00Z"), "11 Mar 00:01")

    def test_a_session_is_as_long_here_as_on_the_tonight_page(self):
        start, end = "2027-03-10T14:22:50Z", "2027-03-10T14:36:10Z"                      # 13 minutes 20 seconds, over 14 minutes of the clock
        here = self.call("view", log(session("a", start, end)), None, None, "late")["sessions"][0]["minutes"]
        begun = datetime.strptime("2027-03-10T12:30:00Z", "%Y-%m-%dT%H:%M:%SZ")
        there = [int((datetime.strptime(t, "%Y-%m-%dT%H:%M:%SZ") - begun).total_seconds() // 60) for t in (start, end)]      # night.sessions_of
        self.assertEqual((here, there[1] - there[0]), (14, 14))

    def test_a_file_that_took_ten_minutes_to_read_was_waiting(self):
        tool = {"tool": "Read", "calls": 5, "failed": 1, "seconds": 25030, "longest": 25020}
        self.assertEqual(self.call("toolLine", tool), "5 calls · 1 failed · one call took 6h 57m, probably waiting")
        self.assertEqual(self.call("toolLine", {**tool, "tool": "Bash", "failed": 0}), "5 calls · 6h 57m")
        self.assertEqual(self.call("toolLine", {**tool, "failed": 0, "seconds": 599, "longest": 590}), "5 calls · 10m")

    def test_a_call_is_named_by_its_note_or_by_its_file(self):
        for step, told in (({"note": "Read the plan", "target": "cat plan.md"}, ["Read the plan", "cat plan.md"]),
                           ({"note": None, "target": "/home/a/core/brief.py"}, ["brief.py", "/home/a/core"]),
                           ({"note": None, "target": "ls /tmp/a"}, ["ls /tmp/a", None]), ({"tool": "Bash", "target": None}, ["Bash", None])):
            self.assertEqual(self.call("about", step), told)

    def test_a_chat_left_open_for_days_is_said_in_days(self):
        self.assertEqual([self.call("long", m) for m in (125, 1439, 1500, 4400)], ["2h 5m", "23h 59m", "1 day", "3 days"])


if __name__ == "__main__":
    unittest.main()
