"""The Decisions page's data (SCR-4): every decision taken and every question asked, with what became of it. An invented log."""
from __future__ import annotations

import contextlib
import io
import json
import sys
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from urllib.parse import quote

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ui"))
sys.path.insert(0, str(ROOT / "tests"))

import decisions  # noqa: E402
import night  # noqa: E402
import server  # noqa: E402
import sessionlist  # noqa: E402
from test_ui_night import when  # noqa: E402
from test_ui_sessions import NOW, Log  # noqa: E402


class Remarks(unittest.TestCase):
    def test_a_remark_in_brackets_is_no_decision_but_is_kept(self):
        body = "**Decisions I took** (all proposals in a draft; nothing is decided)\n- Blue, not red.\n- (a) one page (b) not two\n**Next**\n- More.\n"
        self.assertEqual(decisions.taken(body), ["Blue, not red.", "(a) one page (b) not two"])
        self.assertEqual(decisions.remark(body), "all proposals in a draft; nothing is decided")
        self.assertIsNone(decisions.remark("**Decisions I took**\n- Blue, not red.\n"))
        self.assertIsNone(decisions.remark("**Next**\n- (more)\n"))

    def test_a_list_of_proposals_is_told_from_one_of_decisions(self):
        for said, is_draft in (("all proposals in a draft; nothing is decided", True), ("all proposals until you say yes", True), ("the owner: you decide it", False), (None, False)):
            self.assertEqual(decisions.is_draft(said), is_draft, said)

    def test_a_question_of_a_chat_about_something_else_is_told_apart(self):
        for title, beside in (("The seat map (owner's chat, not a StockAgent task) · done", True), ("The login · done", False), ("WEB-1 · not a small task · done", False)):
            self.assertEqual(decisions.beside(title), beside, title)


class Lanes(unittest.TestCase):
    def test_the_lane_is_read_in_the_title_and_never_in_its_subject(self):
        for title, lane in (("WEB-1 · build · decision path · done", "decision"), ("WEB-1 · decision-path story, records only · done", "decision"), ("WEB-1 · build · light · done", "light"),
                            ("WEB-1 · build · light (research) · done", "light"), ("WEB-1 · build · light, research · done", "light"), ("Light blue menu · build · done", None), ("Decision path wording · build · done", None),
                            ("WEB-1 · lighter menu · done", None), ("WEB-1 · light blue menu · done", None), ("WEB-1 · done", None)):
            self.assertEqual(decisions.lane_of(title), lane, title)


class Optional(unittest.TestCase):
    def test_a_question_that_calls_itself_optional_is_one(self):
        for items, says in ((["Optional: sign in once."], True), (["optional, a minute: say yes."], True), (["(optional, silence keeps it)", "Delete the copies?", "To know: they are old."], True),
                            (["Optional: sign in once.", "To know: the app sleeps."], True), (["Optional: blue?", "Optional: red?"], True),
                            (["Sign in again.", "Optional: blue?"], False), (["Optional: blue?", "Sign in again."], False), (["Which optional part goes?"], False),
                            (["(two of them)", "Blue?"], False), (["Optionally blue?"], False)):
            self.assertEqual(decisions.is_optional(items), says, items)


class Heads(unittest.TestCase):
    """The parts of a summary, in every way they are written (night.section)."""
    def test_a_heading_in_the_middle_of_a_line_is_one_and_ends_the_one_before(self):
        body = "- Did it.\n**Commits and pushes** - none. **Tests** - none. **Needs you** - may I stop it? **Next** - WEB-9.\n"
        self.assertEqual(night.section(body, "Needs you"), "may I stop it?")
        self.assertEqual(night.section(body, "Commits and pushes"), "none.")
        self.assertEqual(night.section(body, "Next"), "WEB-9.")

    def test_the_colon_may_stand_inside_the_bold(self):
        self.assertEqual(night.section("**Needs you:** nothing. More.\n**Next:** WEB-9\n", "Needs you"), "nothing. More.")

    def test_a_plain_bullet_with_the_name_is_that_bullet_alone(self):
        body = "- Ran it.\n- Needs you: say yes\n  or no. Next: more.\n- Another thing.\n"
        self.assertEqual(night.section(body, "Needs you"), "say yes\n  or no.")

    def test_a_mention_is_no_heading(self):
        for body in ('This settles batch 1\'s "Needs you".', "- I read the **Needs you** part again.", "- Who needs you: nobody."):
            with self.subTest(body):
                self.assertIsNone(night.section(body, "Needs you"))

    def test_bold_words_at_the_start_of_a_line_still_end_a_part(self):
        self.assertEqual(night.section("**Needs you**\n- One.\n**A slip**\n- Two.\n", "Needs you"), "- One.")
        self.assertEqual(night.section("**Needs you**\n- One. **Really** now.\n", "Needs you"), "- One. **Really** now.")


class Decisions(Log):
    def told(self, ts, title, story=None, run=None, took="", needs=None, settles=None, ident=None):
        """One summary; `took` and `needs` are the lines of its parts."""
        body = "**What I did**\n- Did it.\n" + (f"**Decisions I took**\n{took}\n" if took else "")
        body += (f"**Settles** {settles}\n" if settles else "") + (f"**Needs you**\n{needs}\n" if needs is not None else "") + "**Next**\n- More.\n"
        self.add("summaries", id=ident or f"{ts}-{title}", ts=ts, title=title, story=story or title.split(" · ")[0], run_id=run, body=body)

    def ran(self, run, ts, title, **more):
        self.phase(run, ts[:14] + "00:00Z", ts)
        self.told(ts, title, run=run, **more)

    def got(self, now=NOW, **more):
        return decisions.decisions_data(self.path, now=when(now), **more)

    def entries(self, **more):
        return self.got(**more)["entries"]

    def states(self, **more):
        return {e["id"]: e["asks"]["state"] for e in self.entries(**more) if e["asks"]}


class Entries(Decisions):
    def test_each_decision_is_one_text_newest_summary_first(self):
        self.ran("p1", "2027-03-10T14:29:00Z", "WEB-41 · implement · light · done", took="- Kept `it`: **cheaper**,\n  and simpler.\n- Left the rest.")
        self.ran("p2", "2027-03-10T15:29:00Z", "WEB-9 · fresh review · light · accepted", took="1. One pass.")
        got = self.entries()
        self.assertEqual([e["took"] for e in got], [["One pass."], ["Kept it: cheaper, and simpler.", "Left the rest."]])
        self.assertEqual([[e[k] for k in ("at", "night", "story", "step", "work", "kind", "session")] for e in got],
                         [["2027-03-10T15:29:00Z", "2027-03-10", "WEB-9", "fresh review", "review", "phase", "p2"],
                          ["2027-03-10T14:29:00Z", "2027-03-10", "WEB-41", "implement", "build", "phase", "p1"]])

    def test_an_entry_says_its_lane_and_whether_its_question_is_optional(self):
        self.ran("p1", "2027-03-10T14:29:00Z", "WEB-41 · implement · decision path · done", took="- A.", needs="- Optional: blue?")
        self.ran("p2", "2027-03-10T15:29:00Z", "WEB-9 · build · done", took="- B.", needs="- Blue?")
        self.assertEqual([(e["lane"], e["asks"].get("optional", False)) for e in self.entries()], [(None, False), ("decision", True)])

    def test_a_title_without_a_lane_has_its_tasks_when_the_others_agree(self):
        for n, title in enumerate(("WEB-1 · build · decision path · done", "WEB-1 · handed over", "API-2 · build · light · done", "API-2 · check · decision path · done", "API-2 · handed over",
                                   "manual · the login · light · done", "manual · the menu · done")):
            self.told(f"2027-03-10T14:0{n}:00Z", title, took=f"- {n}.")
        self.assertEqual([e["lane"] for e in reversed(self.entries())], ["decision", "decision", "light", "decision", None, "light", None])

    def test_none_is_no_decision_but_nothing_changed_is_one(self):
        for n, took in enumerate(("- None.", "none; the pick is the owner's", "- Nothing.", "- Nothing new.")):
            self.told(f"2027-03-10T14:0{n}:00Z", f"WEB-{n} · build · done", took=took)
        self.assertEqual(self.entries(), [])
        self.told("2027-03-10T14:09:00Z", "WEB-9 · build · done", took="- Nothing trimmed: parity first.")
        self.assertEqual([e["took"] for e in self.entries()], [["Nothing trimmed: parity first."]])

    def test_a_summary_that_decided_and_asked_nothing_is_left_out(self):
        self.ran("p1", "2027-03-10T14:29:00Z", "WEB-41 · implement · light · done", needs="- Nothing.")
        self.assertEqual(self.entries(), [])

    def test_a_phase_counts_to_the_night_it_began_in_and_a_day_to_the_night_before(self):
        self.phase("p1", "2027-03-10T12:10:00Z", "2027-03-10T12:40:00Z")                    # 17:40 IST to 18:10
        self.told("2027-03-10T12:40:00Z", "WEB-1 · build · done", run="p1", took="- A.")
        self.told("2027-03-10T12:41:00Z", "WEB-2 · build · done", took="- B.")              # written at 18:11 by hand
        self.told("2027-03-11T12:29:00Z", "WEB-3 · build · done", took="- C.")              # 17:59 the day after
        self.assertEqual([(e["story"], e["night"]) for e in self.entries(now="2027-03-11T13:00:00Z")],
                         [("WEB-3", "2027-03-10"), ("WEB-2", "2027-03-10"), ("WEB-1", "2027-03-09")])

    def test_who_wrote_it_is_the_autopilot_somebody_else_or_not_recorded(self):
        self.told("2027-03-01T10:00:00Z", "WEB-1 · build · done", took="- A.")               # before run ids were written down
        self.told("2027-03-01T11:00:00Z", "WEB-2 · manual · done", took="- B.")
        self.ran("p1", "2027-03-02T10:29:00Z", "WEB-3 · build · done", took="- C.")
        self.told("2027-03-02T11:00:00Z", "WEB-4 · build · done", took="- D.")
        self.told("2027-03-02T12:00:00Z", "WEB-5 · manual · done", run="p1", took="- E.")   # by hand, beside a phase
        self.assertEqual([(e["story"], e["kind"], e["session"]) for e in reversed(self.entries())],
                         [("WEB-1", None, None), ("WEB-2", "manual", None), ("WEB-3", "phase", "p1"), ("WEB-4", "manual", None),
                          ("WEB-5", "manual", None)])

    def test_one_that_names_no_task_is_called_by_its_subject(self):
        self.told("2027-03-10T10:00:00Z", "manual · autopilot restart on account a · done", took="- A.")
        self.told("2027-03-10T10:01:00Z", "manual session (account b) · the alert seen · done", took="- B.")
        self.told("2027-03-10T10:02:00Z", "Why it slowed down · done", took="- C.")
        self.told("2027-03-10T10:03:00Z", "WEB-7 (stage 2) · build · done", took="- D.")
        self.told("2027-03-10T10:05:00Z", "A list for the scre\n[cut: 3 more characters]", took="- F.")
        self.told("2027-03-10T10:04:00Z", "Q&A · manual · done", took="- E.")
        self.assertEqual([(e["story"], e["name"], e["step"]) for e in reversed(self.entries())],
                         [(None, "autopilot restart on account a", None), (None, "the alert seen", None),
                          ("Why it slowed down", "Why it slowed down", None), ("WEB-7", "WEB-7", "build"), (None, "Q&A", None),
                          ("A list for the scre…", "A list for the scre…", None)])


class Asked(Decisions):
    def ask(self, ts, title, run=None, **more):
        self.told(ts, title, run=run, needs=more.pop("needs", "- Which one?"), ident=more.pop("ident", ts[8:16]), **more)

    def test_a_question_waits_until_the_same_task_says_nothing(self):
        self.ask("2027-03-09T10:00:00Z", "WEB-1 · build · waits for you", ident="q")
        self.ask("2027-03-09T10:00:00Z", "WEB-2 · build · waits for you", ident="r")
        self.assertEqual(self.states(), {"q": "open", "r": "open"})
        self.ran("p3", "2027-03-10T09:30:00Z", "WEB-1 · build · light · done", needs="- Nothing.")
        self.assertEqual(self.states(), {"q": "settled", "r": "open"})
        asks = {e["id"]: e["asks"] for e in self.entries()}
        self.assertEqual(asks["q"]["then"], {"name": "WEB-1", "at": "2027-03-10T09:30:00Z", "session": "p3", "named": False})
        self.assertIsNone(asks["r"]["then"])

    def test_asked_again_is_said_of_the_older_one(self):
        self.ask("2027-03-09T10:00:00Z", "WEB-1 · build · waits", ident="q")
        self.ask("2027-03-10T10:00:00Z", "WEB-1 · build · waits", ident="r", needs="- Now which one?")
        self.assertEqual(self.states(), {"q": "again", "r": "open"})

    def test_another_task_settles_it_by_name(self):
        self.ask("2027-03-09T10:00:00Z", "two watches (WEB-42, API-47) · read · waits", ident="both")
        self.ask("2027-03-09T10:01:00Z", "WEB-41 (stage 2) · build · waits", ident="q")
        self.told("2027-03-10T10:00:00Z", "WEB-9 · build · done", settles="WEB-41, WEB-42")
        self.assertEqual(self.states(), {"both": "open", "q": "settled"})
        self.told("2027-03-10T11:00:00Z", "WEB-9 · build · done", settles="WEB-42, API-47")
        self.assertEqual(self.states(), {"both": "settled", "q": "settled"})

    def test_nothing_new_but_still_open_leaves_the_question_as_it_was_on_tonight_too(self):
        self.ran("p1", "2027-03-10T14:29:00Z", "WEB-1 · build · light · done", needs="- File the form.")
        for n, words in enumerate(("- Nothing new. Still open: file the form.", "nothing new (the form still waits).", "nothing. Still yours: the form."), start=2):
            self.ran(f"p{n}", f"2027-03-10T1{n + 3}:29:00Z", "WEB-1 · build · light · done", needs=words)
            self.assertEqual([e["asks"]["state"] for e in self.entries() if e["asks"]], ["open"])
            self.assertEqual([q["id"] for q in self.read()["needs_you"]], ["p1"])
        self.ran("p9", "2027-03-10T19:29:00Z", "WEB-1 · build · light · done", needs="- Nothing.")
        self.assertEqual([e["asks"]["state"] for e in self.entries() if e["asks"]], ["settled"])
        self.assertEqual(self.read()["needs_you"], [])

    def test_a_settles_line_closes_one_with_no_id_by_its_whole_title_in_quotes(self):
        self.ask("2027-03-09T10:00:00Z", "Why it slowed down · done", ident="q")
        self.ask("2027-03-09T10:01:00Z", "Why it slowed · done", ident="r")
        self.told("2027-03-09T11:00:00Z", "WEB-9 · build · done", settles="WEB-1, why it slowed down")
        self.assertEqual(self.states(), {"q": "open", "r": "open"})
        self.told("2027-03-09T12:00:00Z", "WEB-9 · build · done", settles='WEB-1, "why it slowed down"')
        self.assertEqual(self.states(), {"q": "settled", "r": "open"})

    def test_a_long_name_the_log_cut_short_is_closed_by_its_whole_title_too(self):
        whole = "Two accounts side by side: the switch, and a list of tasks for all of the screens"
        self.ask("2027-03-09T10:00:00Z", whole + " · done", ident="q", story=whole[:78] + "\n[cut: 3 more characters]")
        self.assertEqual(self.entries()[0]["name"], whole)
        self.told("2027-03-09T12:00:00Z", "WEB-9 · build · done", settles=f'WEB-1, "{whole}"')
        self.assertEqual(self.states(), {"q": "settled"})

    def test_it_is_said_whether_it_was_settled_by_name(self):
        self.ask("2027-03-09T10:00:00Z", "WEB-1 · build · waits", ident="q")
        self.ask("2027-03-09T10:01:00Z", "WEB-2 · build · waits", ident="r")
        self.told("2027-03-10T10:00:00Z", "WEB-9 · build · done", settles="WEB-1")
        self.told("2027-03-10T11:00:00Z", "WEB-2 · build · done", needs="- Nothing.")
        self.assertEqual({e["id"]: e["asks"]["then"]["named"] for e in self.entries()}, {"q": True, "r": False})

    def test_after_seven_days_it_is_old_not_open(self):
        self.ask("2027-03-04T04:00:00Z", "WEB-1 · build · waits", ident="week")
        self.ask("2027-03-04T03:59:00Z", "WEB-2 · build · waits", ident="more")
        self.assertEqual(self.states(), {"week": "open", "more": "old"})

    def test_a_subject_that_names_nothing_settles_nothing(self):
        self.ask("2027-03-09T10:00:00Z", "manual · the login · done", ident="q")
        self.told("2027-03-09T11:00:00Z", "manual · another thing · done", needs="- Nothing.")
        self.assertEqual(self.states(), {"q": "open"})

    def test_what_is_no_question_is_left_out_of_its_words(self):
        self.ask("2027-03-10T10:00:00Z", "WEB-1 · build · waits", ident="q",
                 needs="- (nothing blocks the next phase)\n- Which one?\n- Tokens (autopilot 0310-1): 3 calls")
        self.ask("2027-03-10T11:00:00Z", "WEB-2 · build · done", ident="r", needs="- Nothing.\n- Tokens (autopilot 0310-2): 3 calls")
        self.assertEqual([(e["id"], e["asks"]["items"]) for e in self.entries()], [("q", ["Which one?"])])

    def test_the_open_ones_of_phases_are_those_of_the_tonight_page(self):
        self.ran("p1", "2027-03-10T14:29:00Z", "WEB-1 · build · light · done", needs="- One?")
        self.ran("p2", "2027-03-10T15:29:00Z", "WEB-2 · build · light · done", needs="- Two?")
        self.ran("p3", "2027-03-10T16:29:00Z", "WEB-1 · build · light · done", needs="- Three?")
        self.ran("p4", "2027-03-10T17:29:00Z", "WEB-9 · build · light · done", settles="WEB-2")
        mine = {e["session"] for e in self.entries() if e["asks"] and e["asks"]["state"] == "open"}
        self.assertEqual(mine, {q["id"] for q in self.read()["needs_you"]})
        self.assertEqual(mine, {"p3"})


class Elsewhere(Decisions):
    def test_the_nights_questions_that_tonight_leaves_out_are_counted(self):
        self.ran("p1", "2027-03-10T14:29:00Z", "WEB-1 · build · light · done", needs="- One?")
        self.told("2027-03-10T15:00:00Z", "WEB-2 · manual · done", needs="- Two?")
        self.told("2027-03-11T03:00:00Z", "Why it slowed down · done", needs="- Three?")
        self.told("2027-03-09T15:00:00Z", "WEB-3 · manual · done", needs="- Another night?")
        self.told("2027-03-10T16:00:00Z", "WEB-4 · manual · done", needs="- Four?")
        self.told("2027-03-10T17:00:00Z", "WEB-4 · manual · done", needs="- Nothing.")
        self.assertEqual(decisions.elsewhere(self.path, "2027-03-10", now=when(NOW)), 2)
        self.assertEqual(len(self.read()["needs_you"]), 1)


class Tables(unittest.TestCase):
    def test_a_table_in_a_summary_is_read_as_one_and_leaves_the_bullets_alone(self):
        body = "**What I did**\n- One.\n\n**Tasks**\n| Task | Before |\n|---|:--:|\n| **WEB-1** (done) | 6 of 20 |\n| WEB-2 | |\n\n**Next**\n- WEB-3 | WEB-4"
        self.assertEqual(decisions.parts_of(body), [{"title": "What I did", "items": ["One."]},
            {"title": "Tasks", "items": [], "table": [["Task", "Before"], ["WEB-1 (done)", "6 of 20"], ["WEB-2", ""]]}, {"title": "Next", "items": ["WEB-3 | WEB-4"]}])
        under = decisions.parts_of("**What I did**\n- One.\n| Task | Before |\n|---|---|\n| WEB-1 | 6 |\n- Two.")
        self.assertEqual(under, [{"title": "What I did", "items": ["One.", "Two."], "table": [["Task", "Before"], ["WEB-1", "6"]]}])

    def test_bars_that_are_no_table_stay_as_they_are_written(self):
        self.assertEqual(decisions.parts_of("- a\n| b | c |\n| d | e |\n| f | g |"), [{"title": None, "items": ["a | b | c | | d | e | | f | g |"]}])


class Whole(Decisions):
    def test_a_summary_can_be_read_whole_in_its_parts(self):
        self.add("summaries", id="x", ts="2027-03-10T10:00:00Z", title="Why it slowed down · done", story="Why it slowed down", run_id=None,
                 body="- Found `it`.\n  It was old.\n**What went wrong**\n- **One** thing.\nA line.\n**Commits and pushes** - none. **Needs you** - may I stop it? **Next** - WEB-9.\n")
        got = decisions.summary_data(self.path, "x")
        self.assertEqual((got["name"], got["at"], got["kind"], got["session"]), ("Why it slowed down", "2027-03-10T10:00:00Z", None, None))
        self.assertEqual(got["parts"], [{"title": None, "items": ["Found it. It was old."]}, {"title": "What went wrong", "items": ["One thing. A line."]},
                                        {"title": "Commits and pushes", "items": ["none."]}, {"title": "Needs you", "items": ["may I stop it?"]},
                                        {"title": "Next", "items": ["WEB-9."]}])
        with self.assertRaises(sessionlist.NotFound):
            decisions.summary_data(self.path, "y")


class Given(Decisions):
    def test_the_same_reading_answers_only_that(self):
        self.told("2027-03-10T10:00:00Z", "WEB-1 · build · done", took="- A.")
        got = self.got()
        self.assertEqual((got["collected_at"], got["tonight"], got["open_days"]), ("2027-03-11T03:50:00Z", "2027-03-10", 7))
        again = self.got(seen=got["collected_at"])
        self.assertTrue(again["same"])
        self.assertNotIn("entries", again)

    def test_the_server_gives_it_and_says_when_it_cannot(self):
        self.told("2027-03-10T10:00:00Z", "WEB-1 · build · done", took="- A.")
        httpd = server.make_server(0, db=self.path)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)

        def get(path):
            c = HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=10)
            c.request("GET", path)
            r = c.getresponse()
            got = r.status, json.loads(r.read())
            c.close()
            return got

        status, got = get("/decisions.json")
        self.assertEqual((status, [e["took"] for e in got["entries"]]), (200, [["A."]]))
        self.assertTrue(get("/decisions.json?seen=2027-03-11T03%3A50%3A00Z")[1]["same"])
        ident = got["entries"][0]["id"]
        self.assertEqual(get("/summary.json?id=" + quote(ident))[1]["name"], "WEB-1")
        self.assertEqual(get("/summary.json?id=zz"), (404, {"error": "This summary is not in the log."}))
        self.assertEqual(get("/night.json?night=2027-03-09")[1]["elsewhere"], 0)
        self.path.unlink()
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(get("/decisions.json"), (503, {"error": "The harness log cannot be read."}))


if __name__ == "__main__":
    unittest.main()
