"""The Cost page's data (SCR-3): every token with its hour, session, model and kind, and what the context was made of.
An invented log."""
from __future__ import annotations

import contextlib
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

import agentlog  # noqa: E402
import cost  # noqa: E402
import night  # noqa: E402
import server  # noqa: E402
from test_ui_night import when  # noqa: E402
from test_ui_sessions import NOW, Log  # noqa: E402

FIGURES = ("input", "written_5m", "written_1h", "again", "output")


class Cost(Log):
    def setUp(self):
        super().setUp()
        for row in agentlog.PRICES:
            self.add("prices", **dict(zip(("model", "input", "cache_write_5m", "cache_write_1h", "cache_read", "output", "note"), row)))

    def use(self, sid, n, ts, model="claude-opus-5-6", new=1, w5=0, w1=0, again=0, out=0):
        self.add("calls", session_id=sid, call_id=f"c{n}", n=n, ts=ts, model=model, input=new, cache_write_5m=w5,
                 cache_write_1h=w1, cache_read=again, output=out)

    def got(self, **more):
        return cost.cost_data(self.path, now=when(NOW), **more)

    def rows(self, data=None):
        """Each row in words."""
        data = data or self.got()
        return [{"session": data["sessions"][r[0]]["id"], "hour": data["hours"][r[1]], "model": data["models"][r[2]]["id"],
                 "helper": bool(r[3]), **dict(zip(FIGURES, r[4:9])),
                 "made": {k: n for k, n in zip(data["groups"], r[9:]) if n}} for r in data["rows"]]


class Rows(Cost):
    def test_every_token_is_in_one_row_by_hour_of_the_owners_clock_model_and_kind(self):
        self.session("chat")
        self.use("chat", 1, "2027-03-10T18:29:59Z", new=1, w5=2, w1=3, again=4, out=5)        # 23:59:59 IST
        self.use("chat", 2, "2027-03-10T18:30:00Z", new=10, w5=20, w1=30, again=40, out=50)   # midnight
        self.use("chat", 3, "2027-03-10T19:29:00Z", new=1, w5=1, w1=1, again=1, out=1)        # the same hour
        got = self.rows()
        self.assertEqual([(r["hour"], *(r[k] for k in FIGURES)) for r in got],
                         [("2027-03-10T23", 1, 2, 3, 4, 5), ("2027-03-11T00", 11, 21, 31, 41, 51)])

    def test_a_helpers_tokens_belong_to_the_session_that_started_it_and_say_so(self):
        self.phase("p1", "2027-03-10T14:00:00Z", "2027-03-10T14:30:00Z")
        self.session("help", kind="subagent", parent_id="s-p1")
        self.use("s-p1", 1, "2027-03-10T14:01:00Z", again=100)
        self.use("help", 1, "2027-03-10T14:02:00Z", model="claude-haiku-5-5", again=7)
        got = self.rows()
        self.assertEqual([(r["session"], r["model"], r["helper"], r["again"]) for r in got],
                         [("p1", "claude-opus-5-6", False, 100), ("p1", "claude-haiku-5-5", True, 7)])
        self.assertEqual({(m["family"], m["version"]) for m in self.got()["models"]}, {("opus", "5.6"), ("haiku", "5.5")})

    def test_a_helper_of_a_trial_belongs_to_the_trial(self):
        self.session("trial", kind="bench")
        self.session("trial.h", kind="bench", parent_id="trial")
        self.use("trial.h", 1, "2027-03-10T14:02:00Z", again=7)
        data = self.got()
        self.assertEqual([(r["session"], r["helper"]) for r in self.rows(data)], [("trial", True)])
        self.assertEqual([s["id"] for s in data["sessions"]], ["trial"])

    def test_two_models_in_one_session_are_two_rows(self):
        self.session("chat")
        self.use("chat", 1, "2027-03-10T14:01:00Z")
        self.use("chat", 2, "2027-03-10T14:02:00Z", model="claude-sonnet-5-6")
        self.assertEqual([r["model"] for r in self.rows()], ["claude-opus-5-6", "claude-sonnet-5-6"])

    def test_a_price_is_given_for_each_kind_and_none_for_a_model_the_log_has_no_price_of(self):
        self.session("chat")
        self.use("chat", 1, "2027-03-10T14:01:00Z")
        self.use("chat", 2, "2027-03-10T14:02:00Z", model="claude-haiku-5-5")
        self.assertEqual([m["price"] for m in self.got()["models"]], [[4, 5, 8, 0.2, 20], None])

    def test_a_session_says_what_the_page_filters_by(self):
        self.phase("p1", "2027-03-10T14:00:00Z", "2027-03-10T14:30:00Z")
        self.summary("p1", "2027-03-10T14:29:00Z", "WEB-41 · implement · light · done", "WEB-41")
        self.session("chat", start="2027-03-09T14:00:00Z", account="b")
        self.ask("chat", 1, "owner", "Why?")
        data = self.got()
        self.assertEqual([{k: s[k] for k in ("id", "kind", "account", "story", "step", "work", "result", "text", "at")} for s in data["sessions"]],
                         [{"id": "p1", "kind": "phase", "account": None, "story": "WEB-41", "step": "implement", "work": "build",
                           "result": "done", "text": "Did the thing.", "at": "2027-03-10T19"},
                          {"id": "chat", "kind": "manual", "account": "b", "story": None, "step": None, "work": None, "result": None,
                           "text": "Why?", "at": "2027-03-09T19"}])

    def test_a_phase_whose_session_was_not_found_is_marked_as_without_a_record(self):
        self.phase("p1", "2027-03-10T14:00:00Z", "2027-03-10T14:30:00Z", session=False)
        self.phase("p2", "2027-03-10T15:00:00Z", "2027-03-10T15:30:00Z")
        self.assertEqual({s["id"]: s["recorded"] for s in self.got()["sessions"]}, {"p1": False, "p2": True})

    def test_a_phase_read_before_its_own_row_is_written_does_not_break_the_page(self):
        """The collector writes sessions and phases one after the other; a reading between the two finds only the first."""
        self.phase("p1", "2027-03-10T14:00:00Z", "2027-03-10T14:30:00Z")
        self.session("s-new", kind="phase", start="2027-03-10T15:00:00Z")
        self.use("s-new", 1, "2027-03-10T15:01:00Z", again=9)
        data = self.got()
        self.assertEqual([(r["session"], r["again"]) for r in self.rows(data)], [("s-new", 9)])
        self.assertTrue(next(s for s in data["sessions"] if s["id"] == "s-new")["recorded"])

    def test_a_helper_whose_session_is_gone_is_still_counted(self):
        self.session("lost", kind="subagent", parent_id="gone")
        self.use("lost", 1, "2027-03-10T14:01:00Z", again=9)
        data = self.got()
        self.assertEqual([(r["session"], r["helper"], r["again"]) for r in self.rows(data)], [("lost", True, 9)])
        self.assertEqual(data["sessions"][0]["kind"], "subagent")


class Made(Cost):
    """What the context was made of: each part counted again at every call that read it."""

    def made(self, sid="chat"):
        total: dict[str, int] = {}
        for row in self.rows():
            for key, n in row["made"].items():
                total[key] = total.get(key, 0) + n
        return total

    def test_a_file_read_early_counts_at_every_later_call(self):
        self.session("chat")
        self.call("chat", 1, 1000, output=100)
        self.tool("chat", 1, "Read", 50)
        self.call("chat", 2, 1600)                   # 100 its own writing, 500 the file
        self.call("chat", 3, 1600)
        self.assertEqual(self.made(), {"start": 3000, "own": 200, "read": 1000})

    def test_the_parts_of_a_row_add_up_to_its_context_exactly(self):
        self.session("chat")
        self.call("chat", 1, 1000, output=33)
        for name, out in (("Read", 1), ("Bash", 1), ("Grep", 1)):
            self.tool("chat", 1, name, out)
        for n in range(2, 9):
            self.call("chat", n, 1000 + n * 111, output=7)
        for row in self.rows():
            self.assertEqual(sum(row["made"].values()), sum(row[k] for k in FIGURES[:4]))

    def test_after_a_cut_what_was_left_is_one_part(self):
        self.session("chat")
        self.call("chat", 1, 100000)
        self.call("chat", 2, 30000)
        self.call("chat", 3, 30500)
        self.assertEqual(self.made(), {"start": 100000, "kept": 60000, "message": 500})

    def test_a_small_loss_never_makes_a_part_less_than_nothing(self):
        self.session("chat")
        self.call("chat", 1, 20000, output=100)
        self.call("chat", 2, 20100)
        self.call("chat", 3, 10000)                  # 10,100 gone, of which only 100 was its own writing
        self.assertEqual(self.made(), {"start": 50000, "own": 100})

    def test_it_agrees_with_what_filled_one_session(self):
        """At the highest point the running parts are those the Sessions page shows."""
        self.session("chat")
        for n, (size, tool) in enumerate([(1000, "Read"), (5000, "Bash"), (9000, "Grep"), (9500, None)], start=1):
            self.call("chat", n, size, output=200)
            if tool:
                self.tool("chat", n, tool, 100)
        whole = {f["key"]: f["tokens"] for f in self.one("chat")["filled"]}
        by_call = [{"start": 1000}, {"start": 1000, "own": 200, "read": 3800}, {"start": 1000, "own": 400, "read": 3800, "command": 3800}, whole]
        want: dict[str, int] = {}
        for part in by_call:
            for key, n in part.items():
                want[key] = want.get(key, 0) + n
        self.assertEqual(self.made(), want)


class Reading(Cost):
    def test_an_empty_log_is_no_error(self):
        data = self.got()
        self.assertEqual((data["rows"], data["sessions"], data["hours"]), ([], [], []))

    def test_a_page_that_has_this_reading_already_gets_only_that(self):
        self.session("chat")
        data = self.got(seen="2027-03-11T03:50:00Z")
        self.assertTrue(data["same"])
        self.assertNotIn("rows", data)

    def test_the_server_answers_it_and_says_when_it_cannot(self):
        self.session("chat")
        self.use("chat", 1, "2027-03-10T14:01:00Z", again=9)
        httpd = server.make_server(0, db=self.path)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)

        def ask(path):
            c = HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=10)
            c.request("GET", path)
            r = c.getresponse()
            return r.status, json.loads(r.read())
        status, data = ask("/cost.json")
        self.assertEqual((status, data["rows"][0][7]), (200, 9))
        self.assertTrue(ask("/cost.json?seen=2027-03-11T03:50:00Z")[1]["same"])
        night._kept.clear()                  # what was read before is held while the log stays as it is
        with mock.patch.object(cost, "rows_of", side_effect=ValueError("no")), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(ask("/cost.json"), (503, {"error": "The cost cannot be worked out."}))

    def test_the_command_prints_it(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(cost.main(["--db", str(self.path)]), 0)
        self.assertEqual(json.loads(out.getvalue())["rows"], [])


if __name__ == "__main__":
    unittest.main()
