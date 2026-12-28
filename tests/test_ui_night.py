"""The Tonight page's data (HARNESS-UI-1, slice 1). A small invented database: no real task, no real words."""
from __future__ import annotations

import contextlib
import io
import json
import sqlite3
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

AP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AP / "ui"))
sys.path.insert(0, str(AP))

import agentlog  # noqa: E402  the real schema, so the test breaks if the log's columns change
import night  # noqa: E402

# The night of 10 Mar 2027: 18:00 IST on the 10th (12:30 UTC) to 08:00 IST on the 11th (02:30 UTC).
NIGHT = "2027-03-10"


def body(did: str, needs: str) -> str:
    return f"**What I did**\n- {did}\n- A second thing.\n**Needs you**\n{needs}\n**Next**\n- More.\n"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "harness.db"
        db = sqlite3.connect(self.path)
        db.executescript(agentlog.TABLES)
        db.commit()
        db.close()

    def add(self, table: str, **row):
        db = sqlite3.connect(self.path)
        db.execute(f"INSERT INTO {table}({','.join(row)}) VALUES({','.join('?' * len(row))})", list(row.values()))
        db.commit()
        db.close()

    def phase(self, run, start, end, status="DONE", model="sonnet", kind="story", cost=1.5, peak=120000,
              tools=20, session=True):
        sid = f"s-{run}" if session else None
        self.add("phases", run_id=run, session_id=sid, started=start, ended=end, status=status, model=model, kind=kind)
        if session:
            self.add("sessions", session_id=sid, kind="phase", run_id=run, cost_usd=cost, context_peak=peak,
                     tool_calls=tools)

    def summary(self, run, ts, title, story, did="Did the thing.", needs="- Nothing.", ident=None):
        self.add("summaries", id=ident or f"{ts}-{title}", ts=ts, title=title, story=story, run_id=run,
                 body=body(did, needs))

    def event(self, ts, text):
        self.add("events", id=f"{ts}-{text}", ts=ts, source="runner", text=text)

    def read(self, day=NIGHT, now="2027-03-11T04:00:00Z"):
        return night.night_data(self.path, day, now=when(now))


def when(text: str) -> datetime:
    return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


class Unlinked(Base):
    """A summary filed with no run id belongs to the phase that closed with the same heading."""
    TITLE = "WEB-41 · implement · light · waits for you"

    def setUp(self):
        super().setUp()
        self.phase("p1", "2027-03-10T14:00:00Z", "2027-03-10T14:32:00Z")
        self.summary(None, "2027-03-10T14:29:00Z", self.TITLE, "WEB-41", needs="- Choose one.")

    def closes(self, text, run="p1", n=1):
        self.add("qa", session_id=f"s-{run}", n=n, asked_at="2027-03-10T14:00:00Z", asked_by="runner", question="continue", answer=text)

    def told(self):
        return [(s["story"], s["result"]) for s in self.read()["sessions"]]

    def test_the_same_minute_and_title_link_them(self):
        self.closes(f"### 2027-03-10 19:59 IST · {self.TITLE}\n\n**What I did**\n- Did the thing.")
        got = self.read()
        self.assertEqual([(s["story"], s["step"], s["work"], s["result"], s["note"]) for s in got["sessions"]],
                         [("WEB-41", "implement", "build", "you", "Did the thing.")])

    def test_a_linked_summary_opens_no_question_but_settles_an_older_one(self):
        """What came of so old a question is mostly told elsewhere: as open it would call for the owner in vain."""
        self.closes(f"### 2027-03-10 19:59 IST · {self.TITLE}")
        self.assertEqual(self.read()["needs_you"], [])
        self.phase("p0", "2027-03-10T13:00:00Z", "2027-03-10T13:30:00Z")
        self.summary("p0", "2027-03-10T13:29:00Z", "WEB-41 · design · light · waits for you", "WEB-41", needs="- Which one?")
        got = self.read()
        self.assertEqual(got["needs_you"], [])
        self.assertEqual([s["result"] for s in got["sessions"]], ["you", "you"])

    def test_a_closing_text_that_is_not_the_last_answer_counts_too(self):
        self.closes(f"### 2027-03-10 19:59 IST · {self.TITLE}")
        self.closes("The background run ended.", n=2)
        self.assertEqual(self.told(), [("WEB-41", "you")])

    def test_another_minute_another_title_or_a_mention_link_nothing(self):
        for text in (f"### 2027-03-10 19:58 IST · {self.TITLE}", "### 2027-03-10 19:59 IST · WEB-41 · implement · light · done",
                     f"I wrote this:\n### 2027-03-10 19:59 IST · {self.TITLE}", "WEB-41 is built."):
            with self.subTest(text):
                self.closes(text, n=hash(text))
                self.assertEqual(self.told(), [(None, "done")])

    def test_two_phases_with_the_same_heading_get_none(self):
        self.phase("p2", "2027-03-10T14:40:00Z", "2027-03-10T14:50:00Z")
        for run in ("p1", "p2"):
            self.closes(f"### 2027-03-10 19:59 IST · {self.TITLE}", run)
        self.assertEqual(self.told(), [(None, "done"), (None, "done")])

    def test_a_phase_with_a_summary_of_its_own_keeps_it(self):
        self.closes(f"### 2027-03-10 19:59 IST · {self.TITLE}")
        self.summary("p1", "2027-03-10T14:20:00Z", "API-9 · implement · light · done", "API-9")
        self.assertEqual(self.told(), [("API-9", "done")])


class Window(Base):
    def test_a_night_runs_from_six_in_the_evening_to_eight_in_the_morning_ist(self):
        self.phase("early", "2027-03-10T12:29:00Z", "2027-03-10T12:50:00Z")   # 17:59 IST
        self.phase("first", "2027-03-10T12:30:00Z", "2027-03-10T13:00:00Z")   # 18:00 IST
        self.phase("last", "2027-03-11T02:29:00Z", "2027-03-11T02:50:00Z")    # 07:59 IST
        self.phase("late", "2027-03-11T02:30:00Z", "2027-03-11T02:50:00Z")    # 08:00 IST
        got = self.read()
        self.assertEqual([s["id"] for s in got["sessions"]], ["first", "last"])
        self.assertEqual(got["sessions"][0]["start"], 0)
        self.assertEqual(got["sessions"][0]["end"], 30)
        self.assertEqual(got["sessions"][1]["start"], 839)
        self.assertEqual((got["from"], got["to"], got["minutes"]),
                         ("2027-03-10T12:30:00Z", "2027-03-11T02:30:00Z", 840))

    def test_which_night_is_tonight(self):
        # 19:00 IST and 07:00 IST are inside a night; at noon the page shows the night that just ended.
        self.assertEqual(night.night_of(when("2027-03-10T13:30:00Z")), "2027-03-10")
        self.assertEqual(night.night_of(when("2027-03-11T01:30:00Z")), "2027-03-10")
        self.assertEqual(night.night_of(when("2027-03-11T06:30:00Z")), "2027-03-10")
        self.assertEqual(night.night_of(when("2027-03-11T12:30:00Z")), "2027-03-11")

    def test_the_page_is_told_which_night_is_tonight(self):
        got = night.night_data(self.path, "2027-03-01", now=when("2027-03-10T14:00:00Z"))
        self.assertEqual(got["tonight"], "2027-03-10")

    def test_the_arrows_name_the_nearest_nights_that_have_sessions(self):
        self.phase("old", "2027-03-07T14:00:00Z", "2027-03-07T14:10:00Z")
        self.phase("now", "2027-03-10T14:00:00Z", "2027-03-10T14:10:00Z")
        self.phase("noon", "2027-03-09T07:00:00Z", "2027-03-09T07:10:00Z")    # daytime: no night
        self.phase("new", "2027-03-12T20:00:00Z", "2027-03-12T20:10:00Z")     # 01:30 IST of the 13th
        got = self.read()
        self.assertEqual((got["earlier"], got["later"]), ("2027-03-07", "2027-03-12"))

    def test_an_empty_night_is_an_answer_not_an_error(self):
        got = self.read()
        self.assertEqual(got["sessions"], [])
        self.assertEqual(got["totals"], {"sessions": 0, "cost_usd": 0, "running": 0, "no_session": 0,
                                         "no_cost": 0})
        self.assertEqual((got["needs_you"], got["pushes"], got["limits"]), ([], [], []))


class Results(Base):
    def one(self, title, status="DONE", needs="- Nothing."):
        self.phase("r", "2027-03-10T14:00:00Z", "2027-03-10T14:20:00Z", status=status)
        if title:
            self.summary("r", "2027-03-10T14:19:00Z", title, title.split(" · ")[0], needs=needs)
        return self.read()["sessions"][0]

    def check(self, title, work, result, finished, status="DONE"):
        with self.subTest(title=title, status=status):
            self.setUp()
            got = self.one(title, status)
            self.assertEqual((got["work"], got["result"], got["finished"]), (work, result, finished))

    def test_a_task_done_by_hand_in_a_phase_is_not_named_after_the_run(self):
        self.check("Autopilot 0310-2100-p1 · WEB-41 · fresh review · decision path · accepted", "review", "done", True)
        self.phase("p", "2027-03-10T15:00:00Z", "2027-03-10T15:20:00Z")
        self.summary("p", "2027-03-10T15:19:00Z", "Autopilot 0310-2100-p1 · WEB-41 · implement · light · in progress",
                     "Autopilot 0310-2100-p1", needs="- Choose one.")
        got = self.read()
        self.assertEqual([(s["story"], s["step"]) for s in got["sessions"] if s["id"] == "p"], [("WEB-41", "implement")])
        self.assertEqual([q["story"] for q in got["needs_you"]], ["WEB-41"])

    def test_the_lane_of_a_task_is_not_its_step(self):
        self.assertEqual(night.title_parts("WEB-41 and records · light · done"), ("WEB-41 and records", "", "done"))

    def test_the_rules_on_a_summary_title(self):
        self.check("WEB-41 · implement · light · done", "build", "done", True)
        self.check("WEB-41 · implement · decision path · waits for its fresh review", "build", "done", False)
        self.check("WEB-41 · implement (finished from the handover) · decision path · review_required",
                   "build", "done", False)
        self.check("WEB-41 · fresh review · decision path · accepted", "review", "done", True)
        self.check("WEB-41 · fresh review · decision path · changes requested", "review", "back", False)
        self.check("WEB-41 · fresh review · decision path · not accepted", "review", "back", False)
        self.check("WEB-41 · build · decision path · in progress (handed over at the context budget)",
                   "build", "handed", False)
        self.check("WEB-41 · implement · light · built, not yet committed (handed over)", "build", "handed", False)
        self.check("WEB-41 · implement (handed over at the context budget) · light · waits for its finish",
                   "build", "handed", False)
        self.check("WEB-41 · part 3 · decision path · blocked on the owner's colour choice", "build", "you", False)
        self.check("two canary checks · read · light · done", "care", "done", True)
        self.check("meeting notes · records · light · done", "care", "done", True)
        self.check("WEB-41 · implement · light · built, waits for your word", "build", "you", False)
        self.check("WEB-41 · implement · light · waiting for you", "build", "you", False)
        self.check("WEB-41 · implement · light · blocked on your answer", "build", "you", False)
        self.check("WEB-41 · fix after the fresh review · light · done", "build", "done", True)
        self.check("WEB-41 · second fresh review · decision path · sent back", "review", "back", False)
        self.check("WEB-41 · review · decision path · rejected", "review", "back", False)
        self.check("WEB-41 · implement · done (review_required)", "build", "done", False)
        self.check("triage + OPS-5 · implement · light · done", "build", "done", True)
        self.check("WEB-41 · finish · light · done (autopilot 0310-1930-p2)", "build", "done", True)

    def test_the_runs_name_after_the_state_is_not_the_state(self):
        self.check("WEB-41 · implement and accept · light · done · autopilot 0310-2100-p1", "build", "done", True)
        self.check("WEB-41 · fresh review · decision path · changes requested · autopilot 0310-2100-p1", "review", "back", False)

    def test_a_runs_name_is_no_step(self):
        self.assertEqual(night.title_parts("WEB-41 restart · autopilot 0310-2100-p1 · light · done"), ("WEB-41 restart", "", "done"))
        self.assertEqual(night.title_parts("WEB-41 step 3, part 7 (autopilot 9 · 0310-2100-p9) · light · in progress"), ("WEB-41 step 3, part 7", "", "in progress"))

    def test_work_that_goes_on_or_was_not_finished_is_handed_over(self):
        self.check("WEB-41 · research · light · goes on (autopilot 0310-2100-p1)", "build", "handed", False)
        self.check("WEB-41 · fresh review · decision path · not finished (usage limit)", "review", "handed", False)

    def test_a_handover_to_opus_wrote_no_summary_whatever_was_filed_under_it(self):
        """The runner puts its token line under the newest summary, which can be another session's."""
        self.phase("p1", "2027-03-10T14:00:00Z", "2027-03-10T14:01:00Z", status="NEEDS_OPUS")
        self.phase("p2", "2027-03-10T14:02:00Z", "2027-03-10T15:00:00Z", model="opus")
        self.summary("p1", "2027-03-10T14:03:00Z", "PAGE-4 (another track) · build · light · done", "PAGE-4", needs="- May I?")
        self.summary("p2", "2027-03-10T15:00:00Z", "WEB-41 · implement · light · done", "WEB-41")
        got = self.read()
        self.assertEqual([(s["story"], s["result"], s["asks"]) for s in got["sessions"]], [("WEB-41", "handed", None), ("WEB-41", "done", None)])
        self.assertEqual(got["needs_you"], [])

    def test_the_status_word_wins_over_the_title(self):
        title = "WEB-41 · implement · light · done"
        self.check(title, "build", "failed", False, status="BLOCKED")
        self.check(title, "build", "failed", False, status="INTERRUPTED")
        self.check(title, "build", "you", False, status="NEEDS_OWNER")
        self.check(title, "build", "handed", False, status="STOPPED")
        self.check(title, "build", "you", False, status="NOTHING_LEFT")

    def test_one_part_of_a_task_that_is_done_does_not_finish_the_task(self):
        for title in ("WEB-41 (slice 1) + two small errands · implement · light · done",
                      "WEB-41 · stage 2, phase 3: the importer · decision path · done",
                      "WEB-41 step 1 the counter · light · done",
                      "WEB-41 · slice 2 of 4 · light · done"):
            with self.subTest(title):
                self.assertFalse(night.finished("done", title))

    def test_a_session_says_in_its_own_words_how_far_the_task_is(self):
        for title, ends in (("WEB-41 · implement · light · built and pushed, waits for five nights", "built and pushed, waits for five nights"),
                            ("WEB-41 · implement · decision path · review_required", "review required"),
                            ("WEB-41 · implement · light · done", None),               # it says no more than the heading it stands under
                            ("WEB-41 · implement · light", None), ("WEB-41 · in progress", None), (None, None)):
            with self.subTest(title):
                self.setUp()
                self.assertEqual(self.one(title)["ends"], ends)

    def test_the_last_part_and_a_title_that_names_no_part_still_finish_it(self):
        for title in ("WEB-41 · slice 4 of 4 · light · done",
                      "WEB-41 · fresh review of slice 4 of 4 · decision path · accepted",
                      "WEB-41 · implement · light · done"):
            with self.subTest(title):
                self.assertTrue(night.finished("done", title))

    def test_a_part_named_by_a_letter_does_not_finish_the_task_either(self):
        self.assertFalse(night.finished("done", "WEB-41 · step B wiring · light · done"))
        self.assertTrue(night.finished("done", "WEB-41 · step by step guide · light · done"))

    def test_a_task_is_its_id_also_when_words_come_before_it(self):
        self.assertEqual(night.story_key("triage + WEB-41 (the menu)"), "WEB-41")
        self.assertEqual(night.story_key("WEB-41 (stage 2) + checks for API-7"), "WEB-41")
        # a name that lists several tasks and starts with none of them stays whole
        self.assertEqual(night.story_key("records for WEB-41 and API-7"), "records for WEB-41 and API-7")

    def test_a_night_is_written_one_way_only(self):
        for odd in ("20270310", "2027-W10-3", "2027-3-10"):
            with self.subTest(odd), self.assertRaises(ValueError):
                night.window(odd)

    def test_the_note_passes_over_every_wording_of_the_housekeeping_line(self):
        for first in ("Phase brief and box check: nothing new.", "Ran the phase brief: all clear."):
            with self.subTest(first):
                self.setUp()
                self.phase("r", "2027-03-10T14:00:00Z", "2027-03-10T14:20:00Z")
                self.summary("r", "2027-03-10T14:19:00Z", "WEB-41 · implement · light · done", "WEB-41", did=first)
                self.assertEqual(self.read()["sessions"][0]["note"], "A second thing.")

    def test_the_note_passes_over_the_housekeeping_line(self):
        self.phase("r", "2027-03-10T14:00:00Z", "2027-03-10T14:20:00Z")
        self.summary("r", "2027-03-10T14:19:00Z", "WEB-41 · implement · light · done", "WEB-41",
                     did="Box check clear, inbox empty.")
        got = self.read()["sessions"][0]
        self.assertEqual(got["note"], "A second thing.")
        self.assertEqual(len(got["done_items"]), 2)

    def test_a_housekeeping_line_alone_is_still_the_note(self):
        self.phase("r", "2027-03-10T14:00:00Z", "2027-03-10T14:20:00Z")
        self.add("summaries", id="only", ts="2027-03-10T14:19:00Z", title="WEB-41 · implement · light · done",
                 story="WEB-41", run_id="r", body="**What I did**\n- Box check clear.\n")
        self.assertEqual(self.read()["sessions"][0]["note"], "Box check clear.")

    def test_a_session_without_a_summary_says_so_instead_of_guessing(self):
        got = self.one(None)
        self.assertEqual((got["work"], got["story"], got["note"], got["result"], got["finished"]),
                         (None, None, None, "done", False))

    def test_a_triage_session_is_upkeep_even_without_a_summary(self):
        self.phase("t", "2027-03-10T14:00:00Z", "2027-03-10T14:20:00Z", kind="triage")
        self.assertEqual(self.read()["sessions"][0]["work"], "care")

    def test_a_handover_to_opus_is_not_a_failure_and_takes_the_next_sessions_task(self):
        self.phase("a", "2027-03-10T14:00:00Z", "2027-03-10T14:01:00Z", status="NEEDS_OPUS")
        self.phase("b", "2027-03-10T14:02:00Z", "2027-03-10T14:40:00Z", model="opus")
        self.summary("b", "2027-03-10T14:39:00Z", "API-7 · fresh review · decision path · done", "API-7")
        first, second = self.read()["sessions"]
        self.assertEqual((first["result"], first["story"], first["work"], first["to_opus"]),
                         ("handed", "API-7", "review", True))
        self.assertEqual((second["result"], second["to_opus"]), ("done", False))

    def test_a_handover_to_opus_takes_no_task_from_a_session_hours_later(self):
        self.phase("a", "2027-03-10T14:00:00Z", "2027-03-10T14:01:00Z", status="NEEDS_OPUS")
        self.phase("b", "2027-03-10T20:00:00Z", "2027-03-10T20:40:00Z", model="opus")
        self.summary("b", "2027-03-10T20:39:00Z", "API-7 · implement · light · done", "API-7")
        self.assertIsNone(self.read()["sessions"][0]["story"])

    def test_a_manual_entry_under_a_phases_id_is_not_that_phases_summary(self):
        self.phase("r", "2027-03-10T14:00:00Z", "2027-03-10T14:20:00Z")
        self.summary("r", "2027-03-10T14:10:00Z", "WEB-41 · implement · light · done", "WEB-41", did="Built it.")
        self.summary("r", "2027-03-10T14:19:00Z", "Cards queued · manual · done", "Cards queued", did="By hand.")
        got = self.read()["sessions"][0]
        self.assertEqual((got["story"], got["step"], got["note"]), ("WEB-41", "implement", "Built it."))


class Numbers(Base):
    def test_cost_context_and_tools_come_from_the_session_and_a_missing_one_is_counted(self):
        self.phase("a", "2027-03-10T14:00:00Z", "2027-03-10T14:20:00Z", cost=2.25, peak=150400, tools=31)
        self.phase("b", "2027-03-10T15:00:00Z", "2027-03-10T15:20:00Z", cost=1.0)
        self.phase("c", "2027-03-10T16:00:00Z", "2027-03-10T16:20:00Z", session=False)
        # a subagent's cost is already inside its parent's: it must not be added again
        self.add("sessions", session_id="sub", parent_id="s-a", kind="subagent", cost_usd=99.0)
        got = self.read()
        a, _, c = got["sessions"]
        self.assertEqual((a["cost_usd"], a["peak_context"], a["tool_calls"], a["has_session"]),
                         (2.25, 150400, 31, True))
        self.assertEqual((c["cost_usd"], c["peak_context"], c["tool_calls"], c["has_session"]),
                         (None, None, None, False))
        self.assertEqual(got["totals"], {"sessions": 3, "cost_usd": 3.25, "running": 0, "no_session": 1,
                                         "no_cost": 1})

    def test_a_running_session_has_no_end_and_no_cost(self):
        self.phase("a", "2027-03-10T14:00:00Z", None, status=None, cost=None)
        got = self.read(now="2027-03-10T14:25:00Z")
        s = got["sessions"][0]
        self.assertEqual((s["result"], s["end"], s["cost_usd"]), ("running", None, None))
        self.assertEqual((got["totals"]["running"], got["totals"]["no_cost"]), (1, 0))

    def test_a_phase_that_died_without_a_word_is_failed_not_running(self):
        # Claude exited: the session's cost is written, no status ever was
        self.phase("a", "2027-03-10T14:00:00Z", None, status=None, cost=0.4)
        self.assertEqual(self.read()["sessions"][0]["result"], "failed")
        self.assertEqual(self.read()["totals"]["running"], 0)

    def test_an_unfinished_phase_that_a_later_one_followed_is_not_running(self):
        self.phase("a", "2027-03-10T14:00:00Z", None, status=None, cost=None)
        self.phase("b", "2027-03-11T09:00:00Z", "2027-03-11T09:20:00Z")
        self.assertEqual(self.read()["sessions"][0]["result"], "failed")

    def test_context_over_time_is_every_calls_whole_input_thinned_but_keeping_the_peak(self):
        self.phase("a", "2027-03-10T14:00:00Z", "2027-03-10T16:00:00Z")
        for i in range(100):
            self.add("calls", session_id="s-a", call_id=str(i), n=i, ts=f"2027-03-10T{14 + i // 60:02d}:{i % 60:02d}:00Z",
                     input=1, cache_write_5m=2, cache_write_1h=3, cache_read=900000 if i == 37 else 1000 * i,
                     output=500000)
        points = self.read()["sessions"][0]["context"]
        self.assertLessEqual(len(points), night.POINTS)
        self.assertEqual(max(v for _, v in points), 900006)          # output is not context
        self.assertEqual([m for m, _ in points], sorted(m for m, _ in points))
        self.assertEqual(points[-1][1], 99006)


class NeedsYou(Base):
    def ask(self, run, ts, story, needs):
        self.phase(run, ts, ts)
        self.summary(run, ts, f"{story} · implement · light · done", story, needs=needs)

    def test_a_question_shows_and_nothing_does_not(self):
        self.ask("a", "2027-03-10T14:00:00Z", "WEB-41", "- Choose layout A or B,\n  by Friday.\n- And name it.")
        self.ask("b", "2027-03-10T15:00:00Z", "WEB-42", "- Nothing now. One thing to watch later.")
        self.ask("c", "2027-03-10T16:00:00Z", "WEB-43", "nothing")
        got = self.read()["needs_you"]
        self.assertEqual(len(got), 1)
        self.assertEqual((got[0]["story"], got[0]["id"], got[0]["asked_at"]),
                         ("WEB-41", "a", "2027-03-10T14:00:00Z"))
        self.assertEqual(got[0]["items"], ["Choose layout A or B, by Friday.", "And name it."])
        self.assertFalse(got[0]["optional"])

    def test_a_question_that_calls_itself_optional_is_marked(self):
        self.ask("a", "2027-03-10T14:00:00Z", "WEB-41", "- Optional: a darker blue?")
        self.assertTrue(self.read()["needs_you"][0]["optional"])

    def test_a_later_summary_of_the_same_task_settles_it_even_a_manual_one_days_later(self):
        self.ask("a", "2027-03-10T14:00:00Z", "WEB-41", "- Choose layout A or B.")
        self.summary(None, "2027-03-13T09:00:00Z", "WEB-41 (answers) · records · manual · done",
                     "WEB-41 (answers)", needs="nothing")
        self.assertEqual(self.read(now="2027-03-14T00:00:00Z")["needs_you"], [])

    def test_a_newer_question_replaces_the_older_one(self):
        self.ask("a", "2027-03-10T14:00:00Z", "WEB-41", "- Choose layout A or B.")
        self.ask("b", "2027-03-10T15:00:00Z", "WEB-41", "- Now choose a colour.")
        self.assertEqual([q["items"] for q in self.read()["needs_you"]], [["Now choose a colour."]])

    def test_another_tasks_summary_settles_nothing(self):
        self.ask("a", "2027-03-10T14:00:00Z", "WEB-41", "- Choose layout A or B.")
        self.ask("b", "2027-03-10T15:00:00Z", "WEB-410", "- Nothing.")
        self.assertEqual([q["story"] for q in self.read()["needs_you"]], ["WEB-41"])


    def test_a_question_asked_in_the_daytime_shows_on_the_night_that_had_just_ended(self):
        self.ask("a", "2027-03-10T14:00:00Z", "WEB-41", "- Choose layout A or B.")
        self.ask("noon", "2027-03-11T07:00:00Z", "WEB-41", "- Now choose a colour.")     # 12:30 IST
        self.ask("next", "2027-03-11T12:30:00Z", "WEB-44", "- The next night's.")        # 18:00 IST
        self.assertEqual([q["id"] for q in self.read(now="2027-03-12T00:00:00Z")["needs_you"]], ["noon"])

    def asks(self):
        return {s["id"]: s["asks"] for s in self.read()["sessions"]}

    def test_a_later_summary_can_say_which_other_task_it_settles(self):
        self.ask("a", "2027-03-10T14:00:00Z", "WEB-41", "- Rebuild the rows?")
        self.ask("b", "2027-03-10T15:00:00Z", "API-9", "- Nothing.\n\n**Settles** WEB-41")
        self.assertEqual(self.read()["needs_you"], [])
        self.assertEqual(self.asks()["a"], "settled")

    def test_settles_reaches_back_only_and_names_only_its_first_line(self):
        self.ask("b", "2027-03-10T13:00:00Z", "API-9", "- Nothing.\n\n**Settles** WEB-41, WEB-42\nWEB-43 is not meant.")
        self.ask("a", "2027-03-10T14:00:00Z", "WEB-41", "- Asked after it was settled.")
        self.ask("c", "2027-03-10T12:45:00Z", "WEB-42", "- Asked before.")
        self.ask("d", "2027-03-10T12:50:00Z", "WEB-43", "- Not named on the line.")
        self.assertEqual(sorted(q["story"] for q in self.read()["needs_you"]), ["WEB-41", "WEB-43"])

    def test_each_session_knows_whether_its_question_is_still_open(self):
        self.ask("a", "2027-03-10T14:00:00Z", "WEB-41", "- Choose layout A or B.")
        self.ask("b", "2027-03-10T15:00:00Z", "WEB-41", "- Now choose a colour.")
        self.ask("c", "2027-03-10T16:00:00Z", "WEB-42", "- Say yes.")
        self.ask("d", "2027-03-10T17:00:00Z", "WEB-42", "- Nothing.")
        got = self.asks()
        self.assertEqual((got["a"], got["b"], got["c"], got["d"]), ("again", "open", "settled", None))

    def test_a_question_says_how_many_sessions_have_run_since(self):
        self.ask("a", "2027-03-10T14:00:00Z", "WEB-41", "- Choose layout A or B.")
        self.ask("b", "2027-03-10T15:00:00Z", "WEB-42", "- Nothing.")
        self.ask("c", "2027-03-10T16:00:00Z", "WEB-43", "- Nothing.")
        self.assertEqual(self.read()["needs_you"][0]["since"], 2)

    def test_sessions_since_are_counted_from_when_the_asking_one_started(self):
        # a summary's heading time is often minutes after the next session began
        self.phase("a", "2027-03-10T14:00:00Z", "2027-03-10T15:10:00Z")
        self.phase("b", "2027-03-10T15:00:00Z", "2027-03-10T15:30:00Z")
        self.phase("c", "2027-03-10T16:00:00Z", "2027-03-10T16:30:00Z")
        self.summary("a", "2027-03-10T15:05:00Z", "WEB-41 · implement · light · done", "WEB-41", needs="- Choose.")
        self.assertEqual(self.read()["needs_you"][0]["since"], 2)

    def test_settles_reaches_an_id_with_a_single_capital(self):
        self.ask("a", "2027-03-10T14:00:00Z", "Q-103-W1", "- Check the dates.")
        self.ask("b", "2027-03-10T15:00:00Z", "API-9", "- Nothing.\n\n**Settles** Q-103-W1")
        self.assertEqual(self.read()["needs_you"], [])
        self.assertEqual(self.asks()["a"], "settled")

    def test_a_task_named_by_two_ids_is_settled_when_the_line_names_both(self):
        self.ask("a", "2027-03-10T14:00:00Z", "two watches (WEB-42, API-47)", "- Look at both.")
        self.ask("b", "2027-03-10T15:00:00Z", "API-9", "- Nothing.\n\n**Settles** WEB-42")
        self.assertEqual(len(self.read()["needs_you"]), 1)             # one of the two still waits
        self.ask("c", "2027-03-10T16:00:00Z", "API-10", "- Nothing.\n\n**Settles** WEB-42, API-47")
        self.assertEqual(self.read()["needs_you"], [])
        self.assertEqual(self.asks()["a"], "settled")

    def test_a_newer_question_that_is_listed_nowhere_is_not_asked_again(self):
        # written by hand, or with no run id: no night lists it, so the old one must not point to it
        self.ask("a", "2027-03-10T14:00:00Z", "WEB-41", "- Choose layout A or B.")
        self.ask("b", "2027-03-10T14:10:00Z", "WEB-42", "- Say yes.")
        self.summary(None, "2027-03-10T15:00:00Z", "WEB-41 · records · manual · done", "WEB-41",
                     needs="- Still choose.")
        self.summary(None, "2027-03-10T15:10:00Z", "WEB-42 · records · light · done", "WEB-42",
                     needs="- Still say yes.")
        self.assertEqual(self.read()["needs_you"], [])
        got = self.asks()
        self.assertEqual((got["a"], got["b"]), ("settled", "settled"))

    def test_every_night_says_how_many_questions_wait_tonight(self):
        self.ask("old", "2027-03-08T14:00:00Z", "WEB-40", "- An old one.")
        self.ask("a", "2027-03-10T14:00:00Z", "WEB-41", "- Choose.")
        self.ask("b", "2027-03-10T15:00:00Z", "WEB-42", "- Say yes.")
        earlier = self.read("2027-03-08", now="2027-03-10T16:00:00Z")
        self.assertEqual((len(earlier["needs_you"]), earlier["tonight_asks"]), (1, 2))
        self.assertEqual(self.read(now="2027-03-10T16:00:00Z")["tonight_asks"], 2)

    def test_a_watch_is_not_its_parent_task(self):
        self.ask("a", "2027-03-10T14:00:00Z", "WEB-41-W1", "- Look at the page on your phone.")
        self.ask("b", "2027-03-10T15:00:00Z", "WEB-41", "- Nothing.")
        self.assertEqual([q["story"] for q in self.read()["needs_you"]], ["WEB-41-W1"])

    def test_none_is_nothing(self):
        self.ask("a", "2027-03-10T14:00:00Z", "WEB-41", "- None.")
        self.assertEqual(self.read()["needs_you"], [])

    def test_the_runners_own_note_is_not_the_phases_summary(self):
        self.ask("a", "2027-03-10T14:00:00Z", "WEB-41", "- Choose layout A or B.")
        self.summary("a", "2027-03-10T14:30:00Z", "autopilot", "autopilot", did="A box note.")
        self.assertEqual(self.read()["sessions"][0]["story"], "WEB-41")


class Events(Base):
    def test_a_push_spans_its_suite_and_names_its_commits(self):
        self.event("2027-03-10T18:00:00Z", "push: full suite on abc1234 before pushing 7 commit(s)")
        self.event("2027-03-10T18:29:00Z", "pushed 7 commit(s) to main")
        self.event("2027-03-10T18:40:00Z", "push: 1 commit(s) wait for a job-free window")
        self.assertEqual(self.read()["pushes"], [{"start": 330, "end": 359, "commits": 7}])

    def test_a_failed_suite_does_not_stretch_a_later_push(self):
        self.event("2027-03-10T18:00:00Z", "push: full suite on abc1234 before pushing 7 commit(s)")
        self.event("2027-03-10T18:20:00Z", "push: suite failed; not pushed (a log)")
        self.event("2027-03-10T19:00:00Z", "pushed 7 commit(s) to main")
        self.assertEqual(self.read()["pushes"], [{"start": 390, "end": 390, "commits": 7}])

    def test_a_suite_hours_before_a_push_was_not_its_suite(self):
        self.event("2027-03-10T14:00:00Z", "push: full suite on abc1234 before pushing 2 commit(s)")
        self.event("2027-03-10T16:00:00Z", "pushed 2 commit(s) to main")
        self.assertEqual(self.read()["pushes"], [{"start": 210, "end": 210, "commits": 2}])

    def test_two_limits_far_apart_are_two_pauses(self):
        self.event("2027-03-10T14:00:00Z", "usage limit; trying again in 30 min")
        self.event("2027-03-10T18:00:00Z", "usage limit; trying again in 30 min")
        self.assertEqual(self.read()["limits"], [{"start": 90, "end": 120}, {"start": 330, "end": 360}])

    def test_retries_make_one_usage_limit_pause_that_ends_when_a_session_starts(self):
        for ts in ("2027-03-10T20:00:00Z", "2027-03-10T20:30:00Z", "2027-03-10T21:00:00Z"):
            self.event(ts, "usage limit; trying again in 30 min")
        self.event("2027-03-10T21:20:00Z", "phase 2 started: 0311-0250-p2 on opus")
        self.event("2027-03-11T00:00:00Z", "usage limit; trying again in 30 min")
        self.assertEqual(self.read()["limits"], [{"start": 450, "end": 530}, {"start": 690, "end": 720}])

    def limit(self, *times):
        for ts in times:
            self.event(f"2027-03-{ts}:00Z", "usage limit; trying again in 30 min")

    def call(self, ts, session="s-p1", n=1):
        self.add("calls", session_id=session, call_id=f"c-{ts}", n=n, ts=f"2027-03-{ts}Z", input=1000)

    def test_a_pause_ends_at_the_first_call_to_a_model_after_the_retry(self):
        self.phase("p1", "2027-03-10T13:30:00Z", "2027-03-10T15:30:00Z")
        self.limit("10T14:00", "10T14:30")
        self.call("10T14:00:40")                     # in the limit's own minute: the one that was refused, or just before it
        self.call("10T14:48:10")
        got = self.read()
        self.assertEqual(got["limits"], [{"start": 90, "end": 138}])
        self.assertEqual(got["sessions"][0]["paused"], 48)

    def test_work_between_two_limits_is_no_pause(self):
        self.phase("p1", "2027-03-10T13:30:00Z", "2027-03-10T15:30:00Z")
        self.limit("10T14:00", "10T14:30")
        self.call("10T14:10:00")
        got = self.read()
        self.assertEqual(got["limits"], [{"start": 90, "end": 100}, {"start": 120, "end": 150}])
        self.assertEqual(got["sessions"][0]["paused"], 40)

    def test_a_chats_call_does_not_end_the_autopilots_pause_and_a_helpers_does(self):
        self.phase("p1", "2027-03-10T13:30:00Z", "2027-03-10T15:30:00Z")
        self.add("sessions", session_id="chat", kind="manual")
        self.add("sessions", session_id="helper", kind="subagent", parent_id="s-p1")
        self.limit("10T14:00")
        self.call("10T14:05:00", "chat")
        self.assertEqual(self.read()["limits"], [{"start": 90, "end": 120}])
        self.call("10T14:12:00", "helper")
        self.assertEqual(self.read()["limits"], [{"start": 90, "end": 102}])

    def test_a_session_knows_its_whole_pause_also_past_the_night(self):
        self.phase("p1", "2027-03-11T02:00:00Z", "2027-03-11T04:00:00Z")       # 07:30 to 09:30
        self.phase("p0", "2027-03-11T01:00:00Z", "2027-03-11T01:30:00Z")
        self.limit("11T02:20", "11T02:50")
        self.call("11T03:10:00")
        got = self.read(now="2027-03-11T06:00:00Z")
        self.assertEqual(got["limits"], [{"start": 830, "end": 840}])
        self.assertEqual({s["id"]: s["paused"] for s in got["sessions"]}, {"p0": 0, "p1": 50})

    def test_a_pause_that_still_goes_on_counts_up_to_now(self):
        self.phase("p1", "2027-03-10T13:30:00Z", None, status=None, cost=None)
        self.limit("10T14:00")
        got = self.read(now="2027-03-10T14:12:00Z")
        self.assertEqual((got["limits"], got["sessions"][0]["paused"]), ([{"start": 90, "end": 102}], 12))

    def test_a_push_that_went_out_after_eight_is_not_this_nights(self):
        self.event("2027-03-11T02:00:00Z", "push: full suite on abc1234 before pushing 3 commit(s)")
        self.event("2027-03-11T02:40:00Z", "pushed 3 commit(s) (abc1234)")
        self.assertEqual(self.read()["pushes"], [])


class ReadOnly(Base):
    def test_reading_changes_nothing_and_cannot(self):
        self.phase("a", "2027-03-10T14:00:00Z", "2027-03-10T14:20:00Z")
        before = self.path.read_bytes()
        self.read()
        self.assertEqual(self.path.read_bytes(), before)
        with contextlib.closing(night.connect(self.path)) as db:
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("DELETE FROM phases")

    def test_a_missing_log_is_an_error_not_a_new_empty_file(self):
        gone = self.path.with_name("gone.db")
        with self.assertRaises(sqlite3.OperationalError):
            night.night_data(gone, NIGHT)
        self.assertFalse(gone.exists())

    def test_the_command_prints_the_night_as_json(self):
        self.phase("a", "2027-03-10T14:00:00Z", "2027-03-10T14:20:00Z")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(night.main(["--db", str(self.path), "--night", NIGHT]), 0)
        self.assertEqual([s["id"] for s in json.loads(out.getvalue())["sessions"]], ["a"])


if __name__ == "__main__":
    unittest.main()
