"""The Sessions page's data (SCR-2): every session, and what filled one of them. An invented log."""
from __future__ import annotations

import contextlib
import gzip
import io
import json
import sys
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ui"))
sys.path.insert(0, str(ROOT / "tests"))

import server  # noqa: E402
import sessionlist  # noqa: E402
from test_ui_night import Base, when  # noqa: E402

NOW = "2027-03-11T04:00:00Z"


class Log(Base):
    def setUp(self):
        super().setUp()
        self.add("meta", key="last_collect", value="2027-03-11T03:50:00Z")

    def session(self, sid, kind="manual", start="2027-03-10T14:00:00Z", end="2027-03-10T15:00:00Z", **more):
        row = {"model": "claude-opus-5-6", "input": 10, "cache_write_5m": 20, "cache_write_1h": 30, "cache_read": 40,
               "output": 5, "context_peak": 100, "tool_calls": 3, "cost_usd": 1.0, **more}
        self.add("sessions", session_id=sid, kind=kind, started=start, ended=end, **row)

    def call(self, sid, n, size, output=0):
        self.add("calls", session_id=sid, call_id=f"c{n}", n=n, ts=f"2027-03-10T14:{n:02}:00Z", input=2, cache_read=size - 2,
                 output=output)

    def tool(self, sid, n, name, out, ident=None, error=0, note="", target="", seconds=1.0, ts=None):
        self.add("tools", session_id=sid, tool_use_id=ident or f"t{n}-{name}", call_n=n, ts=ts or f"2027-03-10T14:{n:02}:30Z",
                 name=name, out_chars=out, error=error, note=note, target=target, seconds=seconds)

    def ask(self, sid, n, by, question, answer="Yes.", calls=1):
        self.add("qa", session_id=sid, n=n, asked_at=f"2027-03-10T14:{n:02}:00Z", asked_by=by, question=question, answer=answer,
                 calls=calls)

    def all(self):
        return sessionlist.list_data(self.path, now=when(NOW))["sessions"]

    def one(self, ident):
        return sessionlist.one_data(self.path, ident, now=when(NOW))


class List(Log):
    def test_every_phase_chat_and_trial_is_listed_newest_first_and_a_helper_is_inside_its_session(self):
        self.phase("p1", "2027-03-01T10:00:00Z", "2027-03-01T10:30:00Z")              # by day, on no night
        self.session("chat", start="2027-03-10T14:00:00Z")
        self.session("trial", kind="bench", start="2027-03-09T14:00:00Z")
        self.session("help", kind="subagent", parent_id="chat")
        got = self.all()
        self.assertEqual([(s["id"], s["kind"]) for s in got], [("chat", "manual"), ("trial", "bench"), ("p1", "phase")])
        self.assertEqual([s["helpers"] for s in got], [1, 0, 0])

    def test_a_phase_says_how_much_of_it_was_a_pause_for_the_usage_limit_and_a_chat_beside_it_does_not(self):
        self.phase("p1", "2027-03-10T14:00:00Z", "2027-03-10T17:00:00Z")
        self.phase("p2", "2027-03-10T17:10:00Z", "2027-03-10T17:40:00Z")
        self.session("chat", start="2027-03-10T14:00:00Z", end="2027-03-10T17:00:00Z")
        for hour in ("14:20", "14:50"):
            self.event(f"2027-03-10T{hour}:00Z", "usage limit; trying again in 30 min")
        self.add("calls", session_id="s-p1", call_id="c", n=1, ts="2027-03-10T15:05:00Z", input=9)
        self.assertEqual({s["id"]: s["paused"] for s in self.all()}, {"p1": 45, "p2": 0, "chat": 0})
        self.assertEqual([self.one(i)["paused"] for i in ("p1", "p2", "chat")], [45, 0, 0])

    def test_a_helper_of_a_trial_is_a_helper_though_the_log_calls_it_a_trial(self):
        self.session("trial", kind="bench")
        self.session("trial.h", kind="bench", parent_id="trial", input=1000, cost_usd=None, end="2027-03-11T03:49:00Z")
        got = self.all()
        self.assertEqual([(s["id"], s["helpers"], s["tokens"]) for s in got], [("trial", 1, 105 + 1095)])
        one = self.one("trial.h")
        self.assertEqual((one["kind"], one["parent"], one["result"]), ("subagent", "trial", None))
        self.assertEqual(self.read()["running_now"], 0, "it is inside the trial")

    def test_the_tokens_are_all_that_was_read_and_written_with_the_helpers(self):
        self.session("chat")
        self.session("help", kind="subagent", parent_id="chat", input=1000)
        self.assertEqual(self.all()[0]["tokens"], 105 + 1095)

    def test_a_phase_reads_as_on_the_tonight_page(self):
        self.phase("p1", "2027-03-10T14:00:00Z", "2027-03-10T14:30:00Z", status="NEEDS_OWNER")
        self.summary("p1", "2027-03-10T14:29:00Z", "WEB-41 · implement · light · waits for you", "WEB-41", needs="- Choose one.")
        got = self.all()[0]
        self.assertEqual([got[k] for k in ("id", "story", "step", "work", "result", "asks", "text")],
                         ["p1", "WEB-41", "implement", "build", "you", "open", "Did the thing."])

    def test_a_handover_to_opus_is_told_from_the_others(self):
        self.phase("p1", "2027-03-10T14:00:00Z", "2027-03-10T14:01:00Z", status="NEEDS_OPUS")
        self.phase("p2", "2027-03-10T14:02:00Z", "2027-03-10T14:30:00Z", status="STOPPED")
        self.session("chat")
        got = {s["id"]: (s["result"], s["to_opus"]) for s in sessionlist.list_data(self.path, now=when(NOW))["sessions"]}
        self.assertEqual(got, {"p1": ("handed", True), "p2": ("handed", False), "chat": (None, False)})

    def test_a_session_started_beside_the_autopilot_for_one_task_belongs_to_it(self):
        asked = {"one": "Do the next step of the WEB-41 research, then stop.", "three": "Do the next story of the chain (WEB-9, 10 and 11), then stop.",
                 "none": "Do the next task of the page, then stop.", "talk": "Why did WEB-41 fail?"}
        for n, (ident, question) in enumerate(asked.items()):
            self.session(ident)
            self.add("qa", session_id=ident, n=1, asked_by="owner", question=question)
        got = {s["id"]: (s["story"], s["shared"], s["work"]) for s in sessionlist.list_data(self.path, now=when(NOW))["sessions"]}
        self.assertEqual(got, {"one": ("WEB-41", None, "outside"), "three": (None, ["WEB-9", "WEB-10", "WEB-11"], None), "none": (None, None, None), "talk": (None, None, None)})

    def test_a_phase_with_no_session_record_has_no_figure_and_is_still_listed(self):
        self.phase("p1", "2027-03-10T14:00:00Z", "2027-03-10T14:30:00Z", session=False)
        got = self.all()[0]
        self.assertEqual([got[k] for k in ("peak", "tokens", "tools", "cost_usd", "model")], [None] * 4 + ["sonnet"])

    def test_a_chat_is_known_by_its_first_question_and_a_trial_by_its_run(self):
        self.session("chat")
        self.ask("chat", 1, "system", "<note>")
        self.ask("chat", 2, "owner", "[image]\nWhy  is it\nslow?")
        self.ask("chat", 3, "owner", "And now?")
        self.session("trial", kind="bench", start="2027-03-09T14:00:00Z")
        self.add("bench", session_id="trial", run="fault-1 a1", step="review 1")
        self.assertEqual([s["text"] for s in self.all()], ["Why is it slow?", "fault-1 a1 · review 1"])

    def test_a_phase_with_no_summary_shows_its_last_answer_and_never_a_guessed_task(self):
        self.phase("p1", "2027-03-10T14:00:00Z", "2027-03-10T14:30:00Z")
        self.ask("s-p1", 1, "runner", "continue", answer="### **WEB-9** is `built`.\nIt waits.")
        self.ask("s-p1", 2, "system", "<note>", answer=None)
        listed, one = self.all()[0], self.one("p1")
        self.assertEqual((listed["story"], listed["text"]), (None, "WEB-9 is built. It waits."))
        self.assertEqual((one["story"], one["last_answer"], one["last_answer_cut"]), (None, "WEB-9 is built.\nIt waits.", 0))
        self.summary("p1", "2027-03-10T14:29:00Z", "WEB-41 · implement · light · done", "WEB-41")
        self.assertEqual((self.all()[0]["text"], self.one("p1")["last_answer"]), ("Did the thing.", None))

    def test_a_summary_with_no_run_id_is_read_by_its_heading(self):
        self.phase("p1", "2027-03-10T14:00:00Z", "2027-03-10T14:30:00Z")
        self.summary(None, "2027-03-10T14:29:00Z", "WEB-41 · implement · light · waits for you", "WEB-41", needs="- Choose one.")
        self.ask("s-p1", 1, "runner", "continue", answer="### 2027-03-10 19:59 IST · WEB-41 · implement · light · waits for you\n\nMore.")
        listed, one = self.all()[0], self.one("p1")
        self.assertEqual([listed[k] for k in ("story", "result", "asks", "text")], ["WEB-41", "you", None, "Did the thing."])
        self.assertEqual((one["story"], one["done_items"], one["last_answer"], one["asks"], one["needs_items"]),
                         ("WEB-41", ["Did the thing.", "A second thing."], None, None, ["Choose one."]))

    def test_the_line_of_a_last_answer_leaves_out_its_date_and_its_first_heading(self):
        self.phase("p1", "2027-03-10T14:00:00Z", "2027-03-10T14:30:00Z")
        for n, head in enumerate(("### 2027-03-10 19:59 IST · ", "2027-03-10 · ", ""), start=1):
            self.ask("s-p1", n, "runner", "continue", answer=f"{head}WEB-9 · build · done\n\n**What I did**\n- Built it.")
            self.assertEqual(self.all()[0]["text"], "WEB-9 · build · done - Built it.")
        self.assertIn("What I did", self.one("p1")["last_answer"])

    def test_a_trial_with_no_run_yet_is_known_by_its_folder(self):
        self.session("a", kind="bench")
        self.add("bench", session_id="a", folder="r0123456789")
        self.session("b", kind="bench", start="2027-03-09T14:00:00Z", project="-home-x-work-rabcdef0123-Repo")
        self.session("c", kind="bench", start="2027-03-08T14:00:00Z", project="-home-x-Repo")
        self.assertEqual([s["text"] for s in self.all()], ["Trial r0123456789", "Trial rabcdef0123", None])
        self.assertEqual([self.one(i)["text"] for i in "abc"], ["Trial r0123456789", "Trial rabcdef0123", None])

    def test_the_model_is_the_one_that_ran(self):
        self.session("chat", model="claude-haiku-5-5")
        self.assertEqual(self.all()[0]["model"], "haiku")
        self.assertEqual((self.one("chat")["model"], self.one("chat")["version"]), ("haiku", "5.5"))
        self.assertEqual(sessionlist.model_of("claude-fable-5"), ("fable", "5"))
        self.assertEqual(sessionlist.model_of("gpt-x"), ("gpt-x", None))
        self.assertEqual(sessionlist.model_of(None), (None, None))

    def test_a_chat_runs_only_with_no_cost_yet_and_a_call_just_before_the_last_reading(self):
        self.session("now", end="2027-03-11T03:40:00Z", cost_usd=None)
        self.session("left", end="2027-03-10T15:00:00Z", cost_usd=None)
        self.session("over", end="2027-03-11T03:40:00Z")
        self.assertEqual({s["id"]: s["result"] for s in self.all()}, {"now": "running", "left": None, "over": None})

    def test_what_runs_now_is_counted_over_the_whole_log_as_the_list_shows_it(self):
        self.session("now", end="2027-03-11T03:40:00Z", cost_usd=None)
        self.session("left", end="2027-03-10T15:00:00Z", cost_usd=None)
        self.session("help", kind="subagent", end="2027-03-11T03:40:00Z", cost_usd=None)
        self.assertEqual(self.read(now=NOW)["running_now"], 1)
        self.phase("p1", "2027-03-11T03:00:00Z", None, status=None, cost=None)                # by day: on no night
        got = self.read(now=NOW)
        self.assertEqual((got["running_now"], got["totals"]["running"]), (2, 0))
        self.assertEqual(sum(s["result"] == "running" for s in self.all()), 2)

    def test_a_page_that_has_the_last_reading_is_told_only_that(self):
        got = sessionlist.list_data(self.path, seen="2027-03-11T03:50:00Z", now=when(NOW))
        self.assertTrue(got["same"])
        self.assertNotIn("sessions", got)
        self.assertIn("sessions", sessionlist.list_data(self.path, seen="2027-03-11T03:20:00Z", now=when(NOW)))

    def test_an_empty_log_is_an_answer(self):
        self.assertEqual(self.all(), [])


class Filled(Log):
    """What came between two calls: first the model's own writing, the rest to its tools by the length of their answers."""

    def grown(self, *sizes, peak=None):
        self.session("s", context_peak=peak or max(size for size, _ in sizes))
        for n, (size, output) in enumerate(sizes, start=1):
            self.call("s", n, size, output)

    def filled(self):
        return {f["key"]: f["tokens"] for f in self.one("s")["filled"]}

    def test_the_parts_add_up_to_the_highest_context(self):
        self.grown((30000, 500), (40500, 200), (41000, 0))
        self.tool("s", 1, "Read", 3000)
        self.tool("s", 1, "Bash", 1000)
        self.assertEqual(self.filled(), {"start": 30000, "read": 7500, "command": 2500, "own": 700, "message": 300})

    def test_only_what_came_before_the_highest_point_counts(self):
        self.grown((30000, 0), (40000, 0), (39000, 0), (39500, 0))
        self.tool("s", 1, "Read", 10)
        self.tool("s", 3, "Bash", 10)
        self.assertEqual(self.filled(), {"start": 30000, "read": 10000})

    def test_a_session_that_was_cut_back_begins_again_from_what_was_left(self):
        self.grown((30000, 0), (90000, 0), (25000, 0), (95000, 0))
        self.tool("s", 1, "Read", 10)
        self.tool("s", 3, "Bash", 10)
        self.assertEqual(self.filled(), {"kept": 25000, "command": 70000})
        self.assertEqual(self.one("s")["cuts"], [{"n": 3, "at": "2027-03-10T14:03:00Z", "from": 90000, "to": 25000}])

    def test_a_small_loss_is_no_cut_and_the_sum_still_holds(self):
        self.grown((30000, 0), (29000, 0), (36000, 0))
        self.tool("s", 2, "Read", 10)
        self.assertEqual(self.one("s")["cuts"], [])
        self.assertEqual(sum(self.filled().values()), 36000)

    def test_tools_that_gave_no_text_share_evenly(self):
        self.grown((30000, 0), (34000, 0))
        self.tool("s", 1, "ToolSearch", 0)
        self.tool("s", 1, "Bash", 0)
        self.assertEqual(self.filled(), {"start": 30000, "guide": 2000, "command": 2000})

    def test_no_writing_is_counted_beyond_what_was_added(self):
        self.grown((30000, 9000), (31000, 0))
        self.tool("s", 1, "Bash", 50)
        self.assertEqual(self.filled(), {"start": 30000, "own": 1000})

    def test_a_tool_belongs_to_a_group_a_reader_knows(self):
        for tool, group in (("Read", "read"), ("mcp__chrome-devtools__click", "browser"), ("mcp__railway__logs", "service"),
                            ("Agent", "helper"), ("SomethingNew", "other")):
            self.assertEqual(sessionlist.group_of(tool), group)
        self.assertEqual(sessionlist.tool_name("mcp__chrome-devtools__take_screenshot"), "chrome-devtools: take screenshot")

    def test_a_bar_counts_all_that_came_in_and_its_largest_group(self):
        self.grown((30000, 0), (40000, 6000), (41000, 0), (20000, 0))
        with mock.patch.object(sessionlist, "BARS", 1), mock.patch.object(sessionlist, "CUT", 20000):
            self.tool("s", 1, "Read", 3000)
            self.tool("s", 1, "Bash", 2000)
            bar = self.one("s")["bars"][0]
        self.assertEqual((bar["added"], bar["lead"], bar["cut"]), (11000, {"key": "read", "tokens": 6000}, True))

    def test_a_long_session_is_drawn_with_few_bars_that_keep_every_peak(self):
        self.session("s", context_peak=99000)
        for n in range(1, 60):
            self.call("s", n, 30000 + n)
        for n in range(60, 201):
            self.add("calls", session_id="s", call_id=f"c{n}", n=n, ts=f"2027-03-10T{15 + n // 60}:{n % 60:02}:00Z", input=99000 if n == 133 else 31000)
        got = self.one("s")
        self.assertLessEqual(len(got["bars"]), sessionlist.BARS)
        self.assertEqual(max(b["size"] for b in got["bars"]), 99000)
        self.assertEqual((got["bars"][0]["n"], got["bars"][-1]["last"]), (1, 200))

    def test_a_bar_names_the_biggest_thing_that_came_in(self):
        self.grown((30000, 0), (40000, 0), (45000, 0))
        self.tool("s", 1, "Read", 10, target="/a/b.py")
        self.tool("s", 2, "Bash", 10, note="List the files", target="ls")
        self.assertEqual([(b["added"], b["lead"]) for b in self.one("s")["bars"]], [
            (0, None), (10000, {"key": "read", "tokens": 10000}), (5000, {"key": "command", "tokens": 5000})])
        self.assertEqual([b["top"] for b in self.one("s")["bars"]], [
            None, {"tool": "Read", "what": "/a/b.py", "tokens": 10000}, {"tool": "Bash", "what": "List the files", "tokens": 5000}])


class Detail(Log):
    def test_the_tools_are_counted_with_their_failures_time_and_what_they_brought(self):
        self.session("s", context_peak=40000)
        for n, size in ((1, 30000), (2, 36000), (3, 40000)):
            self.call("s", n, size)
        self.tool("s", 1, "Read", 10, seconds=2)
        self.tool("s", 2, "Read", 10, seconds=3, error=1)
        self.tool("s", 3, "Bash", 10, seconds=4)                      # its answer was never read by a later call
        got = self.one("s")
        self.assertEqual(got["by_tool"], [{"tool": "Read", "calls": 2, "failed": 1, "seconds": 5, "longest": 3, "tokens": 10000},
                                          {"tool": "Bash", "calls": 1, "failed": 0, "seconds": 4, "longest": 4, "tokens": 0}])
        self.assertEqual([(s["n"], s["tokens"], s["failed"]) for s in got["steps"]], [(1, 6000, False), (2, 4000, True), (3, 0, False)])

    def test_the_biggest_calls_of_each_tool_are_kept_and_every_early_failure(self):
        self.session("s", context_peak=90000)
        for n in range(1, 31):
            self.call("s", n, 30000 + n * n if n < 30 else 90000)
            self.tool("s", n, "Bash", 10, error=n == 2)
        got = self.one("s")["steps"]
        self.assertEqual(len(got), sessionlist.STEPS + 1)
        self.assertEqual(got[0]["n"], 29)
        self.assertIn(2, [s["n"] for s in got if s["failed"]])

    def test_each_question_says_by_how_much_the_context_grew(self):
        self.session("s", context_peak=60000)
        for n, size in enumerate((30000, 35000, 50000, 60000), start=1):
            self.call("s", n, size)
        self.ask("s", 1, "owner", "First?", calls=2)
        self.ask("s", 2, "owner", "Second?", calls=2)
        self.assertEqual([q["grew"] for q in self.one("s")["questions"]], [5000, 25000])

    def test_a_question_whose_calls_do_not_add_up_says_no_growth(self):
        self.session("s", context_peak=60000)
        self.call("s", 1, 30000)
        self.ask("s", 1, "owner", "First?", calls=5)
        self.assertEqual([q["grew"] for q in self.one("s")["questions"]], [None])

    def test_a_long_text_says_how_much_was_left_out(self):
        self.session("s")
        self.ask("s", 1, "owner", "x" * (sessionlist.QUESTION + 7), answer="y" * (sessionlist.ANSWER + 9))
        got = self.one("s")["questions"][0]
        self.assertEqual((len(got["question"]), got["question_cut"], len(got["answer"]), got["answer_cut"]),
                         (sessionlist.QUESTION, 7, sessionlist.ANSWER, 9))

    def test_the_helpers_are_named_by_what_they_were_asked(self):
        self.session("s")
        self.session("s.a", kind="subagent", parent_id="s", start="2027-03-10T14:05:31Z", context_peak=70000)
        self.session("s.b", kind="subagent", parent_id="s", start="2027-03-10T14:30:00Z")
        self.tool("s", 5, "Agent", 10, note="Fresh review")
        got = self.one("s")
        self.assertEqual([(h["id"], h["what"], h["peak"]) for h in got["helpers"]], [("s.a", "Fresh review", 70000), ("s.b", None, 100)])
        self.assertEqual(got["tokens"], 105 * 3)
        self.assertEqual(sum(got["own_tokens"].values()), 105)
        helper = self.one("s.a")
        self.assertEqual((helper["kind"], helper["parent"], helper["text"], helper["result"]), ("subagent", "s", "Fresh review", None))

    def test_a_phase_is_found_by_its_run_and_by_its_session(self):
        self.phase("p1", "2027-03-10T14:00:00Z", "2027-03-10T14:30:00Z")
        self.summary("p1", "2027-03-10T14:29:00Z", "WEB-41 · implement · light · done", "WEB-41", needs="- Choose one.\n- Or two.")
        for ident in ("p1", "s-p1"):
            got = self.one(ident)
            self.assertEqual((got["id"], got["story"], got["asks"]), ("p1", "WEB-41", "open"))
            self.assertEqual(got["done_items"], ["Did the thing.", "A second thing."])
            self.assertEqual(got["needs_items"], ["Choose one.", "Or two."])

    def test_a_phase_with_no_session_record_says_so(self):
        self.phase("p1", "2027-03-10T14:00:00Z", "2027-03-10T14:30:00Z", session=False)
        got = self.one("p1")
        self.assertFalse(got["has_session"])
        self.assertNotIn("bars", got)

    def test_a_session_with_no_call_has_no_growth(self):
        self.session("s", context_peak=None, model=None)
        got = self.one("s")
        self.assertEqual((got["bars"], got["filled"], got["peak"]), ([], [], None))

    def test_the_command_line_gives_the_same(self):
        self.session("s")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(sessionlist.main(["--db", str(self.path), "--id", "s"]), 0)
        self.assertEqual(json.loads(out.getvalue())["id"], "s")
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(sessionlist.main(["--db", str(self.path), "--id", "nobody"]), 1)


class Served(Log):
    def setUp(self):
        super().setUp()
        self.session("s")
        self.httpd = server.make_server(0, db=self.path, font=Path(self.tmp.name) / "none")
        thread = threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def get(self, path, **headers):
        conn = HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=10)
        try:
            conn.request("GET", path, headers=headers)
            reply = conn.getresponse()
            return reply.status, dict(reply.getheaders()), reply.read()
        finally:
            conn.close()

    def test_the_list_and_one_session_are_served(self):
        status, _, body = self.get("/sessions.json")
        self.assertEqual((status, [s["id"] for s in json.loads(body)["sessions"]]), (200, ["s"]))
        self.assertTrue(json.loads(self.get("/sessions.json?seen=2027-03-11T03:50:00Z")[2])["same"])
        self.assertEqual(json.loads(self.get("/session.json?id=s")[2])["id"], "s")

    def test_a_session_that_is_not_there_is_said_in_words(self):
        for path in ("/session.json?id=nobody", "/session.json"):
            status, _, body = self.get(path)
            self.assertEqual((status, json.loads(body)["error"]), (404, "This session is not in the log."), path)

    def test_an_answer_is_packed_only_for_who_asks(self):
        _, headers, body = self.get("/sessions.json", **{"Accept-Encoding": "gzip, br"})
        self.assertEqual(headers["Content-Encoding"], "gzip")
        self.assertEqual(len(json.loads(gzip.decompress(body))["sessions"]), 1)
        self.assertNotIn("Content-Encoding", self.get("/sessions.json")[1])

    def test_a_log_that_cannot_be_read_never_looks_empty(self):
        with mock.patch.object(sessionlist, "list_data", side_effect=RuntimeError), contextlib.redirect_stderr(io.StringIO()):
            status, _, body = self.get("/sessions.json")
        self.assertEqual(status, 503)
        self.assertIn("error", json.loads(body))


if __name__ == "__main__":
    unittest.main()
