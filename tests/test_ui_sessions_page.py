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
    return {**session("p1"), "budget": 200000, "has_session": True, "calls": 2, "peak": 383000, "bars": [], "questions": [], "steps": [],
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

    def test_another_order_of_the_same_view_is_the_view_in_that_order(self):
        data = log(session("a", peak=830000, tokens=1), session("b", peak=50000, tokens=None), session("c", peak=None, tokens=7, start="2027-03-10T13:00:00Z"))
        for order in ("peak", "tokens", "late"):
            self.assertEqual(self.call("ordered", self.view(data, order="tokens" if order == "late" else "late"), 200000, order), self.view(data, order=order))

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

    def rows(self, *sessions, order="late", most=99, chosen=None):
        got = self.call("days", self.view(log(*sessions), chosen, order=order), order, most)
        return got, [[g["day"], [[s["id"] for s in r["sessions"]] for r in g["rows"]]] for g in got["days"]]

    def test_the_list_is_cut_into_days_that_count_all_their_sessions(self):
        day = [session("a", story="WEB-1"), session("b", start="2027-03-10T13:00:00Z", story="WEB-2"), session("c", start="2027-03-09T19:00:00Z", story="WEB-3"),
               session("d", start="2027-03-09T10:00:00Z", story="WEB-1")]                       # c: 00:30 on the 10th
        got, rows = self.rows(*day, most=2)
        self.assertEqual(rows, [["2027-03-10", [["a"], ["b"]]]])
        self.assertEqual((got["days"][0]["count"], got["days"][0]["tokens"], got["left"], got["older"]), (3, 3000000, 2, 2))
        self.assertEqual([d for d, _ in self.rows(*day)[1]], ["2027-03-10", "2027-03-09"])
        self.assertEqual(self.rows(*day, order="peak")[1][0][0], None)

    def test_the_sessions_of_one_task_on_one_day_are_one_row_where_its_newest_stands(self):
        some = [session("n5", start="2027-03-10T15:00:00Z"), session("chat", start="2027-03-10T14:50:00Z", kind="manual", story=None), session("n4", start="2027-03-10T14:40:00Z"),
                session("lone", start="2027-03-10T14:30:00Z", story="WEB-9"), session("n3", start="2027-03-10T14:20:00Z"), session("chat2", start="2027-03-10T14:10:00Z", kind="manual", story=None),
                session("old", start="2027-03-09T14:00:00Z")]
        got, rows = self.rows(*some)
        self.assertEqual(rows, [["2027-03-10", [["n5", "n4", "n3"], ["chat"], ["lone"], ["chat2"]]], ["2027-03-09", [["old"]]]])
        self.assertEqual([r["key"] for r in got["days"][0]["rows"]][0], "2027-03-10 WEB-41")
        # what is left is counted in rows and in sessions
        got, _ = self.rows(*some, most=1)
        self.assertEqual((got["left"], got["older"]), (4, 4))
        got, _ = self.rows(session("x", start="2027-03-10T16:00:00Z", story="WEB-3"), *some[:1], *some[2:3], most=1)
        self.assertEqual((got["left"], got["older"]), (1, 2))

    def test_the_trials_of_a_day_are_one_row(self):
        trials = [session(f"t{n}", start=f"2027-03-10T1{n}:00:00Z", kind="bench", story=None, result=None, text=f"Trial {n}", peak=n * 1000) for n in (3, 2, 1)]
        got, rows = self.rows(*trials, session("a"))
        self.assertEqual(rows, [["2027-03-10", [["a"], ["t3", "t2", "t1"]]]])
        self.assertEqual(self.call("group", got["days"][0]["rows"][1]["sessions"]), {"name": "3 bench trials", "says": "Opus", "marks": [], "last": "none", "peak": 3000, "tokens": 3000000})

    def test_nothing_is_folded_where_one_compares_sizes_or_asked_for_one_task(self):
        some = [session("a"), session("b", start="2027-03-10T13:00:00Z", peak=9)]
        self.assertEqual(self.rows(*some)[1], [["2027-03-10", [["a", "b"]]]])
        self.assertEqual(self.rows(*some, order="peak")[1], [[None, [["a"], ["b"]]]])
        self.assertEqual(self.rows(*some, chosen={"story": "WEB-41"})[1], [["2027-03-10", [["a"], ["b"]]]])

    def test_a_folded_row_says_how_many_how_the_last_ended_and_never_hides_what_went_wrong(self):
        say = lambda *results, **more: self.call("group", [session(f"s{n}", result=r, **more) for n, r in enumerate(results)])
        self.assertEqual([say("handed", "done")[k] for k in ("says", "marks", "last")], ["2 sessions, the last handed over", [], "handed"])
        self.assertEqual(say("done", "failed", "handed", "failed", "back")["marks"], [["failed", "2 failed"], ["back", "1 sent back"]])
        self.assertEqual([say("you", "done")[k] for k in ("says", "marks")], ["2 sessions", [["you", "1 stopped for you"]]])          # said once
        self.assertEqual(say("running", "done")["says"], "2 sessions, the last running")
        self.assertEqual(say(None, None)["says"], "2 sessions")
        self.assertEqual((say("done", "done", peak=None)["peak"], say("done", "done", tokens=None)["tokens"]), (None, None))
        self.assertEqual(self.call("group", [session("a", result="you", asks="settled"), session("b")])["marks"], [["", "1 stopped for you, settled"]])

    def test_a_row_says_in_a_few_words_what_it_did(self):
        line = lambda within=False, titles={"WEB-41": "The menu jumps"}, **more: self.call("line", session("a", **more), titles, within)
        self.assertEqual(line(step="fresh review"), {"name": "The menu jumps", "says": "WEB-41, fresh review"})
        self.assertEqual(line(titles={}), {"name": "WEB-41, build", "says": ""})
        long = "Tested the `built` change: its eleven tests pass, and without it they all fail, as they should do."
        self.assertEqual(line(True, text=long), {"name": "Tested the built change: its eleven tests pass, and without it…", "says": "Build"})
        self.assertEqual(line(True, text=None), {"name": "Build", "says": ""})
        self.assertEqual(line(True, text=None, step=None), {"name": "What it did is not recorded", "says": ""})
        self.assertEqual(line(kind="manual", story=None, step=None, text="Why is it slow?"), {"name": "Why is it slow?", "says": "Chat"})
        self.assertEqual(line(kind="manual", story=None, step=None, text=None), {"name": "A chat with no words recorded", "says": "Chat"})
        self.assertEqual(line(kind="bench", story=None, step=None, text="Trial r1"), {"name": "Trial r1", "says": "Bench trial · Opus · 1.0M tokens"})
        self.assertEqual(line("in", kind="bench", story=None, step=None, text="Trial r1", model="unknown", tokens=None), {"name": "Trial r1", "says": ""})
        self.assertEqual(line(story=None, step=None, text="It cleaned up."), {"name": "It cleaned up.", "says": "Task not recorded"})
        self.assertEqual(line(story=None, step=None, text=None, result="running"), {"name": "Running, named when it ends", "says": ""})

    def test_under_its_task_a_row_does_not_say_the_tasks_number_again(self):
        brief = lambda text: self.call("brief", text, "WEB-41")
        for text, said in (("Reviewed WEB-41 (the menu, the foot) as one who wrote none of it.", "Reviewed it as one who wrote none of it."), ("Queued WEB-41's full suite.", "Queued its full suite."),
                           ("WEB-41: the menu stays.", "The menu stays."), ("WEB-41 is the list.", "It is the list."), ("Built scripts/a.py (WEB-41): it counts.", "Built scripts/a.py: it counts."),
                           # the brackets stay where little else is said
                           ("Reviewed WEB-41 (the menu, the foot). I built none of it.", "Reviewed it (the menu, the foot). I built none of it."),
                           ("The next story is WEB-41.", "The next story is WEB-41."), ("WEB-41 and WEB-2 are done.", "WEB-41 and WEB-2 are done."), ("Reviewed WEB-41, which another built.", "Reviewed WEB-41, which another built."),
                           # left where "it" would not read, or where it is part of another name
                           ("Read the whole WEB-41 change.", "Read the whole WEB-41 change."), ("Fixed it on story/WEB-41 and WEB-410.", "Fixed it on story/WEB-41 and WEB-410."), ("Merged the WEB-41.", "Merged the WEB-41.")):
            self.assertEqual(brief(text), said)
        self.assertEqual(self.call("line", session("a", text="Reviewed WEB-41 (the menu)."), {"WEB-41": "The menu"}, "in")["name"], "Reviewed it (the menu).")

    def test_a_runs_name_is_no_tasks_name(self):
        self.assertEqual(self.call("called", session("a", story="0310-2100-p1", step="watch reads")), "Watch reads")
        self.assertEqual(self.call("called", session("a", story="0310-2100-p1", step=None)), "0310-2100-p1")

    def test_a_search_says_where_its_words_are_when_the_row_does_not(self):
        text = "Reviewed the change as one who built none of it: the filter also deletes true news of a company, so it goes back."
        found = lambda q, shown="", **more: self.call("around", session("a", **{"text": text, **more}), q, shown)
        self.assertEqual(found("true news"), "…the filter also deletes true news of a company, so it…")
        self.assertEqual(found("reviewed"), "Reviewed the change as one who…")
        self.assertEqual(found("back"), "…company, so it goes back.")
        self.assertEqual((found("news", "All the News"), found("", ""), found("nowhere")), (None, None, None))
        self.assertEqual(found("fresh", text=None, step="fresh review"), "Fresh review")

    def test_a_night_says_its_bad_ends_wherever_they_stand(self):
        data = log(session("a", result="failed"), session("b", result="you"), session("c", result="failed"), session("d"))
        self.assertEqual(self.view(data, night="2027-03-10")["ends"], [["you", 1, False], ["failed", 2, False]])
        settled = [session("a", result="you", asks="settled"), session("b", result="you", asks="again")]
        self.assertEqual([self.view(log(*some), night="2027-03-10")["ends"] for some in (settled, [*settled, session("c", result="you", asks="open")])], [[["you", 2, True]], [["you", 3, False]]])
        self.assertEqual((self.view(data)["ends"], self.view(data, {"result": ["failed"]}, night="2027-03-10")["ends"]), ([], []))       # the whole log's are history; what is chosen needs no way to it

    def test_a_size_that_is_not_recorded_is_never_called_a_small_one(self):
        lost = dict(peak=None, tokens=None)
        one = self.view(log(session("a", **lost)))
        self.assertTrue(one["headline"].endswith(". Its size is not recorded."), one["headline"])
        self.assertNotIn("tokens", one["subLine"])
        self.assertIsNone(self.call("days", one, "late", 9)["days"][0]["tokens"])
        self.assertIn("Their sizes are not recorded.", self.view(log(session("a", **lost), session("b", **lost)))["headline"])
        self.assertIn("None went over the 200K budget, 1 not recorded.", self.view(log(session("a", **lost), session("b", peak=5)))["headline"])
        self.assertIn("1 went over the 200K budget.", self.view(log(session("a", **lost), session("b", peak=300000)))["headline"])

    def test_the_next_session_is_the_next_one_of_the_list_and_ends_at_its_ends(self):
        data = log(session("a"), session("b", start="2027-03-10T13:00:00Z", model="sonnet"), session("c", start="2027-03-10T12:45:00Z"))
        view = self.view(data, {"model": ["opus"]}, order="peak")
        self.assertEqual([self.call("beside", view, "a", -1), self.call("beside", view, "a", 1), self.call("beside", view, "b", 1)],
                         ["c", None, None])


class One(Page):
    def says(self, **more):
        return self.call("one", detail(**more))["now"]

    def test_the_headline_says_how_big_and_what_filled_it(self):
        self.assertEqual(self.says(), "This session grew to 383K, 183K past the budget. The files it read filled most of it.")
        self.assertEqual(self.says(filled=[{"key": "command", "tokens": 150000}]),
                         "This session grew to 383K, 183K past the budget. The output of commands filled the largest part.")
        self.assertEqual(self.says(peak=134000, story=None, kind="manual", filled=[]), "This chat stayed within the budget, at 134K.")
        self.assertEqual(self.says(peak=200400, filled=[]), "This session grew to 200K, just past the budget.")
        self.assertEqual(self.says(result="running", filled=[]), "This session has grown to 383K, 183K past the budget.")

    def screen(self, **more):
        usual = dict(calls=45, tools=120, failed=3, by_tool=[{"tool": "Bash"}], done_items=["Tested it.", "Wrote it down."], needs_items=[], helpers=[], bars=[{"size": 1}],
                     questions=[{"by": "runner"}, {"by": "system"}])
        return self.call("one", detail(**{**usual, **more}))

    def test_a_session_says_at_once_what_it_did_or_what_it_asked(self):
        self.assertEqual((self.screen()["next"], self.screen()["asks"]), ("Tested it.", False))
        got = self.screen(result="you", asks="open", needs_items=["Choose one of the two layouts."])
        self.assertEqual((got["next"], got["asks"]), ("It needs you: Choose one of the two layouts.", True))
        got = self.screen(result="you", asks="settled", needs_items=["Choose one."])
        self.assertEqual((got["next"], got["asks"]), ("It needed you, and that is settled: Choose one.", False))
        self.assertEqual(self.screen(asks="again", needs_items=["Choose one."])["next"], "It needed you, and asked again later: Choose one.")
        long = " ".join(["word"] * 40)
        self.assertEqual(len(self.screen(done_items=[long])["next"].split()), 24)
        self.assertTrue(self.screen(done_items=[long])["next"].endswith("word…"))
        # of a text of several sentences the first, but not one that only opens a list
        self.assertEqual(self.screen(done_items=["Ran v2.1 of it. Then more."])["next"], "Ran v2.1 of it.")
        self.assertEqual(self.screen(done_items=[], last_answer="What I did\n\n- Read `a.py` and more. Then b.")["next"], "Its last answer: Read a.py and more.")
        self.assertEqual(self.screen(done_items=[], last_answer=None)["next"], "No summary was recorded for this session.")
        self.assertEqual(self.screen(done_items=[], last_answer=None, result="running")["next"], "It is still running. Its summary comes when it ends.")
        self.assertEqual(self.screen(kind="manual", done_items=[], last_answer=None)["next"], "")         # its title is its first words

    def test_each_part_of_a_session_says_what_is_in_it_and_an_empty_one_does_not_open(self):
        rows = lambda **more: {p["id"]: (p["name"], p["says"], p["empty"]) for p in self.screen(**more)["parts"]}
        got = rows(tokens=9100000, cost_usd=9.5)
        self.assertEqual(list(got), ["did", "size", "figures", "tools", "asked", "help"])
        self.assertEqual(got["did"], ("What it did", "2 points", False))
        self.assertEqual(got["size"], ("How it grew", "45 calls, 383K at the highest", False))
        self.assertEqual(got["figures"], ("Its figures", "9.1M tokens, 30m", False))
        self.assertEqual(got["tools"], ("Its tools", "120 calls, 3 failed", False))
        self.assertEqual(got["asked"], ("What it was told", "1 message", False))
        self.assertEqual(got["help"], ("Its helpers", "None", True))
        got = rows(needs_items=["Choose."], helpers=[{"tokens": 4100000}, {"tokens": 1}], questions=[], by_tool=[], tools=0)
        self.assertEqual([got[k] for k in ("did", "help", "asked", "tools")], [("What it did", "2 points, and what it asked of you", False), ("Its helpers", "2 helpers, 4.1M tokens", False), ("What it was told", "Not recorded", True), ("Its tools", "None used", True)])
        self.assertEqual(rows(done_items=[], last_answer="Yes.")["did"], ("What it did", "Its last answer", False))
        self.assertEqual(rows(done_items=[], last_answer=None)["did"][1], "No summary")
        self.assertEqual(rows(kind="manual", done_items=[], questions=[{"by": "owner"}] * 3)["asked"], ("What you asked", "3 messages", False))
        got = rows(has_session=False)
        self.assertEqual([got[k][1:] for k in ("size", "figures", "tools", "asked", "help")], [("Not recorded", True)] * 5)

    def test_a_session_is_named_whole_by_its_task_and_says_who_ran_it(self):
        got = self.screen(title="The menu jumps", version="5.6", effort="xhigh", account="b")
        self.assertEqual((got["title"], got["facts"]), ("The menu jumps", "WEB-41 · Build · Opus 5.6 at very high effort · account b · Wed 10 Mar, 19:30 to 20:00"))
        self.assertEqual(self.screen()["title"], "WEB-41, build")
        self.assertEqual(self.screen(result="running", end=None)["facts"], "Build · opus · Wed 10 Mar, 19:30, still running".replace("opus", "Opus"))
        got = self.screen(kind="manual", story=None, step=None, text="Why is it slow? " * 9, end="2027-03-11T01:00:00Z", start="2027-03-10T14:00:00Z")
        self.assertEqual((got["title"], got["facts"]), ("Why is it slow? Why is it slow? Why is it…", "Opus · Wed 10 Mar, 19:30 to 06:30".replace("to 06:30", "to Thu 11 Mar, 06:30")))
        self.assertEqual(self.screen(kind="subagent", story=None, step=None, text="Fresh review")["title"], "Fresh review")

    def test_the_smallest_parts_are_one_line_and_the_sum_holds(self):
        parts = [("read", 380000), ("own", 2000), ("edit", 600), ("other", 400)]
        got = self.call("one", detail(filled=[{"key": k, "tokens": n} for k, n in parts]))["filled"]
        self.assertEqual([(f["name"], f["tokens"]) for f in got], [("Files it read", 380000), ("3 smaller parts", 3000)])
        self.assertEqual(len(self.call("one", detail(filled=[{"key": k, "tokens": n} for k, n in parts[:2]]))["filled"]), 2)

    def test_what_was_not_recorded_is_said(self):
        self.assertEqual(self.says(has_session=False, peak=None), "This session left no record of its size.")
        self.assertEqual(self.says(peak=None, filled=[]), "This session made no call to a model.")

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
