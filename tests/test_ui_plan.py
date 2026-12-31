"""The Tasks page's data (SCR-6): ui/plan.py on an invented planning file."""
from __future__ import annotations

import contextlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timezone
from http.client import HTTPConnection
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ui"))
sys.path.insert(0, str(ROOT))

import agentlog  # noqa: E402
import plan  # noqa: E402
import server  # noqa: E402

NOW = datetime(2027, 3, 10, 6, 0, tzinfo=timezone.utc)          # 11:30 IST


def task(ident, status="todo", scope="planned", needs=(), **more):
    return {"id": ident, "title": f"Title of {ident}", "status": status, "scope": scope, "depends_on": list(needs), "priority": "P2", **more}


def state(*tasks, **top):
    return {"updated_at": "2027-03-10", "active_task": None, "next_task": None, "next_phase": "", "tasks": list(tasks),
            "history": [], "pending_production_checks": [], **top}


class HowFar(unittest.TestCase):
    """How far a task in progress is, quoted from the log: its newest summary's title."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file, self.db = Path(tmp.name) / "STATE.json", Path(tmp.name) / "harness.db"
        self.file.write_text(json.dumps(state(task("WEB-1", "in_progress"), task("WEB-2", "in_progress"), task("WEB-3"))))
        with contextlib.closing(sqlite3.connect(self.db)) as db, db:
            db.executescript(agentlog.TABLES)
            for n, title in enumerate(("WEB-1 · build · light · in progress", "WEB-1 · checks · light · built, review owed", "WEB-2 · build · light · built", "WEB-2 · more · light · done", "WEB-3 · design · light · designed")):
                db.execute("INSERT INTO summaries(id, ts, title, story, body) VALUES(?,?,?,?,'')", (str(n), f"2027-03-10T0{n}:00:00Z", title, title.split(" · ")[0]))

    def ends(self, db):
        return {t["id"]: t.get("ends") for t in plan.plan_data(self.file, now=NOW, db=db)["tasks"]}

    def test_the_newest_summary_counts_and_one_that_says_no_more_than_done_says_nothing(self):
        self.assertEqual(self.ends(self.db), {"WEB-1": {"text": "built, review owed", "at": "2027-03-10T01:00:00Z"}, "WEB-2": None, "WEB-3": None})

    def test_without_the_log_the_plan_is_shown_all_the_same(self):
        for db in (None, self.db.with_name("none.db"), self.file):
            self.assertEqual(self.ends(db), {"WEB-1": None, "WEB-2": None, "WEB-3": None}, db)

    def test_a_new_summary_is_something_new_for_the_page(self):
        self.assertNotEqual(plan.plan_data(self.file, now=NOW, db=self.db)["seen"], plan.plan_data(self.file, now=NOW)["seen"])


class Rules(unittest.TestCase):
    def read(self, *tasks, now=NOW, **top):
        self.got = plan.plan_of(state(*tasks, **top), now)
        return {t["id"]: t for t in self.got["tasks"]}

    def states(self, *tasks, **more):
        return {k: t["state"] for k, t in self.read(*tasks, **more).items()}

    def test_every_task_is_in_exactly_one_place(self):
        got = self.states(task("WEB-1", "in_progress"), task("WEB-2", "review_required"), task("WEB-3", "changes_requested"),
                          task("WEB-4"), task("WEB-5", needs=["WEB-4"]), task("WEB-6", "blocked"), task("WEB-7", scope="paused"),
                          task("WEB-8", scope="stretch"), task("WEB-9", scope="removed"), task("WEB-10", "done"), task("WEB-11", "done", "removed"),
                          task("WEB-12", needs=["WEB-10"]))
        self.assertEqual(got, {"WEB-1": "doing", "WEB-2": "doing", "WEB-3": "doing", "WEB-4": "next", "WEB-5": "waits", "WEB-6": "waits",
                               "WEB-7": "aside", "WEB-8": "aside", "WEB-9": "aside", "WEB-10": "done", "WEB-11": "done", "WEB-12": "next"})

    def test_work_in_hand_that_was_never_planned_is_still_in_hand(self):
        self.assertEqual(self.states(task("WEB-1", "in_progress", "paused")), {"WEB-1": "doing"})

    def test_a_scope_nobody_wrote_a_rule_for_is_set_aside_as_the_autopilot_leaves_it(self):
        self.assertEqual(self.states(task("WEB-1", scope="user_requested")), {"WEB-1": "aside"})

    def why(self, *args, **more):
        got = self.read(task("WEB-0", "done"), task(*args, **more))[args[0]]
        return got["why"] and (got["why"]["kind"], got["why"].get("until"))

    def test_a_block_is_the_owners_only_when_its_reason_says_so_first(self):
        for text in ("Waits for the owner's choice of blue (card).", "Starts at the owner's word after they saw it.", "Needs the owner: a login.",
                     "The owner's answer is needed.", "Owner to say which colour."):
            self.assertEqual(self.why("WEB-1", "blocked", blocked_reason=text), ("you", None), text)
        for text in ("Waits for a library (the owner's word of 3 March stands).", "The test failed twice. The owner knows.", "It failed early.",
                     "Owner, 3 Mar 2027: a cloud session builds it, not this one.", "The owner, 3 March: it goes to a cloud session."):
            self.assertEqual(self.why("WEB-1", "blocked", blocked_reason=text), ("said", None), text)
        self.assertEqual(self.why("WEB-1", "blocked"), ("said", None))

    def test_a_dated_note_of_what_the_owner_said_asks_nothing_and_five_of_them_leave_the_one_that_does(self):
        notes = ['Owner, 3 Mar 2027: a cloud session builds it on cloud/WEB-1 (the plan, "The set"); not this one. If its line leaves the inbox, set it back to todo.',
                 "Owner, 3 Mar 2027: a cloud session builds step 1 on cloud/WEB-2; that chat checks and merges it.",
                 'Owner, 4 Mar 2027 ("Yes, start both. Now"): a chat by hand builds it in its own copy; not this one.',
                 "Owner, 4 Mar 2027 about 10:10 IST (inbox): a second lane does it.",
                 "The owner, on 5 March (in a chat): it goes to a cloud session."]
        rows = [task(f"WEB-{i}", "blocked", blocked_reason=text) for i, text in enumerate(notes, 1)]
        got = plan.plan_of(state(*rows, task("API-9", "blocked", blocked_reason="Waits for the owner to choose a blue (the card).")), NOW)
        self.assertEqual([t["id"] for t in got["tasks"] if t["why"]["kind"] == "you"], ["API-9"])

    def test_what_is_done_before_it_does_not_hide_the_question(self):
        self.assertEqual(self.why("WEB-1", "blocked", blocked_reason="WEB-0 is done. Waits for the owner to choose a blue."), ("you", None))
        self.assertEqual(self.why("WEB-1", "blocked", blocked_reason="The half of it is done. The test waits; the owner knows."), ("said", None))

    def test_what_the_owner_put_off_asks_nothing_of_them(self):
        for text in ("Waits for the owner's word. The owner deferred it on 3 March.", "Waits for the owner's word: do not ask again until they raise it."):
            self.assertEqual(self.why("WEB-1", "blocked", blocked_reason=text), ("later", None), text)

    def test_a_date_holds_a_task_until_it_has_come(self):
        reason = "Not the autopilot's until 11 Mar 2027 06:30 IST (the owner, 10 Mar, 'yes'): another session has it."
        self.assertEqual(self.why("WEB-1", "blocked", blocked_reason=reason), ("date", "2027-03-11T01:00:00Z"))
        self.assertEqual(self.why("WEB-1", blocked_reason="Step A is done. The rest starts no earlier than 12 March 2027."), ("date", "2027-03-11T18:30:00Z"))
        self.assertIsNone(self.why("WEB-1", blocked_reason="The rest starts no earlier than 10 Mar 2027."))          # today: it can start
        self.assertEqual(self.why("WEB-1", "blocked", blocked_reason="Not before 9 Mar 2027 06:30 IST."), ("past", "2027-03-09T01:00:00Z"))
        self.assertIsNone(self.why("WEB-1", blocked_reason="Read on 12 March 2027 for the first time."))             # a date that holds nothing
        self.assertIsNone(self.why("WEB-1", blocked_reason="Not before 31 Feb 2027."))                               # no such day

    def test_what_it_needs_comes_before_every_other_reason(self):
        got = self.read(task("WEB-1"), task("WEB-2", "blocked", needs=["WEB-1"], blocked_reason="Not before 12 Mar 2027."))["WEB-2"]
        self.assertEqual((got["why"]["kind"], got["needs"]), ("task", ["WEB-1"]))

    def test_a_task_that_needs_one_that_was_set_aside_will_not_come_by_itself(self):
        got = self.read(task("WEB-1", scope="removed"), task("WEB-2"), task("WEB-3", needs=["WEB-1", "WEB-2"]), task("WEB-4", needs=["NOT-1"]))
        self.assertEqual((got["WEB-3"]["why"]["kind"], got["WEB-3"]["needs"]), ("stuck", ["WEB-1", "WEB-2"]))
        self.assertEqual(got["WEB-4"]["why"]["kind"], "stuck")                 # nor one that the file does not know

    def test_the_owners_order_holds_a_task_only_while_one_of_those_can_run(self):
        a, b, c = task("WEB-1"), task("WEB-2", comes_after=["WEB-1", "WEB-3"]), task("WEB-3", "done")
        got = self.read(a, b, c)
        self.assertEqual((got["WEB-2"]["why"]["kind"], got["WEB-2"]["after"]), ("turn", ["WEB-1"]))
        self.assertEqual(self.states(task("WEB-1", "blocked"), b, c)["WEB-2"], "next")
        both = [task("WEB-1", comes_after=["WEB-2"]), task("WEB-2", comes_after=["WEB-1"])]
        self.assertEqual(self.states(*both), {"WEB-1": "next", "WEB-2": "next"})       # an order that would stop everything holds nothing

    def test_a_background_run_is_waited_for_until_its_file_is_there_or_its_time_has_come(self):
        with tempfile.TemporaryDirectory() as tmp:
            wait = {"done_file": f"{tmp}/done", "look_at": "2027-03-10 14:00"}
            for status in ("todo", "in_progress"):
                self.assertEqual(self.why("WEB-1", status, waits_for_run=wait), ("run", "2027-03-10T08:30:00Z"))
            later = datetime(2027, 3, 10, 9, 0, tzinfo=timezone.utc)
            self.assertEqual(self.states(task("WEB-1", waits_for_run=wait), now=later), {"WEB-1": "next"})
            Path(tmp, "done").touch()
            self.assertEqual(self.states(task("WEB-1", waits_for_run=wait)), {"WEB-1": "next"})
        self.assertEqual(self.states(task("WEB-1", waits_for_run="soon")), {"WEB-1": "next"})       # one that cannot be read is no wait

    def test_next_is_what_the_autopilots_own_note_names_else_the_first_in_the_file(self):
        three = [task("WEB-1", "in_progress"), task("WEB-2"), task("API-FAST-3"), task("WEB-30"), task("WEB-4", "blocked")]

        def said(**top):
            self.read(*three, **top)
            return self.got["next"]
        self.assertEqual(said(), {"id": "WEB-2", "named": False})
        self.assertEqual(said(next_task="WEB-30", next_phase="Then API-FAST-3."), {"id": "WEB-30", "named": True})
        self.assertEqual(said(next_task="WEB-1", next_phase="WEB-1 goes on. Then WEB-4, API-FAST-3, WEB-2."), {"id": "API-FAST-3", "named": True})
        self.assertEqual(said(next_task="WEB-1", next_phase="WEB-300 and WEB-2-W1 are read."), {"id": "WEB-2", "named": False})     # part of another name
        self.read(task("WEB-1", "blocked"))
        self.assertIsNone(self.got["next"])

    def test_the_note_may_name_a_task_by_its_number_alone(self):
        def said(note, *more):
            self.read(task("FIX-075", "in_progress"), task("SA-028"), task("PR-024"), task("PR-021"), *more, next_phase=note)
            return self.got["next"]["id"], self.got["next"]["named"]
        note = "FIX-075: its tests. Then 076 to 090 in order (088 light). Then 024, 021, SA-028."
        self.assertEqual(said(note), ("PR-024", True))
        self.assertEqual(said(note, task("FIX-080"), task("FIX-078")), ("FIX-078", True))                       # inside "076 to 090"
        self.assertEqual(said(note, task("FIX-024")), ("SA-028", False))                                         # 024 may be either: nothing is claimed
        self.assertEqual(said("6,024 tests, 024-B, a024, 0.024 and 2027-024 are no task. Then 021."), ("PR-021", True))

    def test_the_task_the_file_calls_active_is_told(self):
        self.read(task("WEB-1", "in_progress"), active_task="WEB-1")
        self.assertEqual(self.got["active"], "WEB-1")
        self.read(task("WEB-1", "in_progress"))
        self.assertIsNone(self.got["active"])

    def test_a_failed_live_check_says_what_was_seen_and_which_card_took_it(self):
        failed = lambda words: task("WEB-1", "done", production_verification={"status": "failed", "evidence": words})  # noqa: E731
        self.read(failed("Signing in was never limited: card WEB-2."), task("WEB-2", "done", production_verification={"status": "verified"}))
        got = self.got["tasks"]
        self.assertEqual((got[0]["live_said"], got[0]["card"]), ("Signing in was never limited: card WEB-2.", "WEB-2"))
        self.assertEqual((got[1].get("live_said"), got[1].get("card")), (None, None))
        self.read(failed("See card WEB-9, and WEB-2."), task("WEB-2"))
        self.assertIsNone(self.got["tasks"][0]["card"])                                                          # not in the file

    def test_what_waits_hangs_under_what_it_waits_for_and_is_counted_once(self):
        got = self.read(task("WEB-1", "blocked"), task("WEB-2", needs=["WEB-1"]), task("WEB-3", needs=["WEB-1", "WEB-2"]),
                        task("WEB-4", needs=["WEB-1"]), task("WEB-5"), task("WEB-6", needs=["WEB-5"]), task("WEB-7", needs=["WEB-9"]),
                        task("WEB-9", scope="paused"))
        self.assertEqual({k: t["under"] for k, t in got.items()}, {"WEB-1": None, "WEB-2": "WEB-1", "WEB-3": "WEB-2", "WEB-4": "WEB-1",
                                                                  "WEB-5": None, "WEB-6": "WEB-5", "WEB-7": None, "WEB-9": None})
        self.assertEqual({k: t["behind"] for k, t in got.items() if t["behind"]}, {"WEB-1": 3, "WEB-2": 1, "WEB-5": 1})

    def test_a_turn_hangs_under_the_one_it_comes_after_when_that_one_waits_too(self):
        got = self.read(task("WEB-1"), task("WEB-2", comes_after=["WEB-1"]), task("WEB-3", comes_after=["WEB-2"]), task("WEB-4", needs=["WEB-2", "WEB-3"]))
        self.assertEqual({k: t["under"] for k, t in got.items()}, {"WEB-1": None, "WEB-2": None, "WEB-3": "WEB-2", "WEB-4": "WEB-3"})

    def test_a_circle_of_needs_ends(self):
        got = self.read(task("WEB-1", needs=["WEB-2"]), task("WEB-2", needs=["WEB-1"]), task("WEB-3", needs=["WEB-3"]))
        self.assertEqual({t["state"] for t in got.values()}, {"waits"})
        self.assertTrue(any(t["under"] is None for t in got.values()))          # one of the circle is where it is drawn from

    def test_the_lane_is_read_from_either_field_and_never_guessed(self):
        got = self.read(task("WEB-1", lane="decision path: what is sold"), task("WEB-2", review_lane="light, with a fresh review"),
                        task("WEB-3", lane="its two-week measurement"), task("WEB-4"), task("WEB-5", lane="decision_path"))
        self.assertEqual([t["lane"] for t in got.values()], ["decision", "light", None, None, "decision"])

    def test_the_lists_words_are_only_for_what_is_not_done(self):
        got = self.read(task("WEB-1", blocked_reason="r", sequencing_note="n"), task("WEB-2", "done", blocked_reason="r"))
        self.assertEqual((got["WEB-1"]["reason"], got["WEB-1"]["note"]), ("r", "n"))
        self.assertNotIn("reason", got["WEB-2"])


class Checks(unittest.TestCase):
    def last(self, due, now=NOW):
        got = plan.plan_of(state(task("WEB-1", "done"), pending_production_checks=[{"id": "WEB-1-W1", "story": "WEB-1", "due_ist": due, "status": "pending", "check": "c"}]), now)
        return got["checks"][0]["last"]

    def test_the_last_day_is_read_from_its_words(self):
        for due, day in (("after the deploy; deadline Mon 15 Mar 2027", "2027-03-15"), ("from Fri; deadline Thu 11 Mar. If the deploy is later, more", "2027-03-11"),
                         ("any time; deadline Wed 31 December 2026 (extended)", "2026-12-31"), ("deadline Thu 30 Dec", "2026-12-30"),
                         ("after it, deadline 15 sessions after the deploy (Tue 9 Mar if so)", None), ("any morning", None),
                         ("by Sat 13 Mar 2027 (8 weeks after it); any time from now", "2027-03-13"), ("By Mon 15 Mar", "2027-03-15"), ("read by Sat 13 Mar 2027", None), ("deadline Mon 31 Feb 2027", None), (None, None)):
            self.assertEqual(self.last(due), day, due)

    def test_a_day_that_was_put_later_is_the_last_one(self):
        def last(**more):
            got = plan.plan_of(state(task("WEB-1", "done"), pending_production_checks=[{"id": "w", "story": "WEB-1", "status": "pending", "due_ist": "any time; deadline Mon 1 Mar 2027", **more}]), NOW)
            return got["checks"][0]["last"]
        self.assertEqual(last(extended="25 Feb 2027: no new word; deadline now 2027-04-15."), "2027-04-15")
        self.assertEqual(last(progress_note="Still not to be seen: read it from 31 Mar; deadline 8 Apr 2027. If not, more."), "2027-04-08")
        self.assertEqual(last(extended="Past its 20 Feb deadline. Extended to Thu 11 Mar 2027; the rule is the same."), "2027-03-11")
        self.assertEqual(last(extended="deadline now 2027-02-01."), "2027-03-01")                                 # never earlier
        moved = lambda **more: plan.plan_of(state(task("WEB-1", "done"), pending_production_checks=[{"id": "w", "story": "WEB-1", "status": "pending", "due_ist": "deadline Mon 1 Mar 2027", **more}]), NOW)["checks"][0]["moved"]  # noqa: E731
        self.assertEqual((moved(), moved(extended="deadline now 2027-04-15")), (False, True))
        self.assertEqual(last(extended={"odd": 1}, progress_note=None), "2027-03-01")

    def test_a_check_is_the_owners_only_when_it_begins_with_them(self):
        for text, yours in (("Needs eyes, the owner: guide 1 on a phone.", True), ("The owner runs, from their laptop: a script.", True), ("Needs the owner first: an account.", True),
                            ("The owner's scorecard has the line.", False), ("Read-only: the rows. Then the owner decides.", False), ("Needs the deploy; the owner knows.", False), (None, False)):
            got = plan.plan_of(state(task("WEB-1", "done"), pending_production_checks=[{"id": "w", "story": "WEB-1", "status": "pending", "check": text}]), NOW)
            self.assertEqual(got["checks"][0]["yours"], yours, text)

    def test_a_check_with_words_but_no_day_is_not_one_without_any(self):
        for due, timed in (("after the fifth review", True), (None, False), ("", False)):
            got = plan.plan_of(state(task("WEB-1", "done"), pending_production_checks=[{"id": "w", "story": "WEB-1", "status": "pending", "check": "c", "due_ist": due}]), NOW)
            self.assertEqual((got["checks"][0]["last"], got["checks"][0]["timed"]), (None, timed))

    def test_they_come_by_their_last_day_and_those_without_one_after(self):
        rows = [{"id": i, "story": "WEB-1", "due_ist": d, "status": s} for i, d, s in
                (("a", "any time", "pending"), ("b", "deadline Mon 15 Mar 2027", "pending"), ("c", "deadline Mon 1 Mar 2027", "pending"), ("d", "deadline Mon 1 Feb 2027", "passed"))]
        got = plan.plan_of(state(task("WEB-1", "done"), pending_production_checks=rows), NOW)["checks"]
        self.assertEqual([c["id"] for c in got], ["c", "b", "a"])


class Branches(unittest.TestCase):
    """The product's checkout often stands on a story's branch, whose copy of the plan is older than main's."""
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.repo = Path(self.tmp.name).resolve() / "repo"
        self.file = self.repo / "docs" / "STATE.json"
        self.file.parent.mkdir(parents=True)
        self.git("init", "-q", "-b", "main")
        self.put("WEB-1", "1 Mar 2027 10:00 +0000")
        self.git("checkout", "-q", "-b", "story/WEB-1")

    def git(self, *args, at="1 Mar 2027 10:00 +0000"):
        subprocess.run(["git", "-C", str(self.repo), "-c", "user.name=x", "-c", "user.email=x@example.com", "-c", "core.hooksPath=/dev/null", *args], check=True,
                       env={**os.environ, "GIT_COMMITTER_DATE": at, "GIT_AUTHOR_DATE": at})

    def put(self, ident, at):
        self.file.write_text(json.dumps(state(task(ident))))
        self.git("add", "-A")
        self.git("commit", "-qm", ident, at=at)

    def seen(self):
        got = plan.plan_data(self.file, now=NOW)
        return [t["id"] for t in got["tasks"]], got["changed_at"], got["branch"]

    def test_a_branchs_copy_is_not_the_plan(self):
        self.git("checkout", "-q", "main")
        self.put("WEB-2", "2 Mar 2027 11:00 +0000")
        self.git("checkout", "-q", "story/WEB-1")
        self.assertEqual(self.seen(), (["WEB-2"], "2027-03-02T11:00:00Z", None))
        self.assertEqual(plan.task_data(self.file, "WEB-2", NOW)["id"], "WEB-2")
        self.git("checkout", "-q", "main")
        self.put("WEB-3", "3 Mar 2027 11:00 +0000")                          # main went on: not the kept one
        self.git("checkout", "-q", "story/WEB-1")
        self.assertEqual(self.seen()[0], ["WEB-3"])

    def test_on_main_the_file_as_it_stands_counts(self):
        self.git("checkout", "-q", "main")
        self.file.write_text(json.dumps(state(task("WEB-9"))))                # written, not committed yet
        self.assertEqual((self.seen()[0], self.seen()[2]), (["WEB-9"], None))

    def test_when_main_cannot_be_read_the_branch_is_named(self):
        self.git("branch", "-m", "main", "trunk")
        self.assertEqual((self.seen()[0], self.seen()[2]), (["WEB-1"], "story/WEB-1"))


class File(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "STATE.json"
        self.write(state(
            task("WEB-1", "in_progress", origin="The owner, 9 Mar: <b>please</b>", owner_decisions=["Blue, not red."], points=3, blocked_reason=None),
            task("WEB-2", needs=["WEB-1"], sequencing_note="After lunch."), task("WEB-10", "done", production_verification={"status": "verified"}),
            next_phase="WEB-1 goes on. Then WEB-2.",
            history=[{"date": "2027-03-10", "event": "WEB-1 goes on: part 2."}, {"date": "2027-03-09", "event": "WEB-10 done; WEB-1 started."}, {"date": "2027-03-08", "event": "WEB-10 read."}],
            pending_production_checks=[{"id": "WEB-1-W1", "story": "WEB-1", "due_ist": "deadline Mon 15 Mar 2027", "status": "pending", "check": "Read it."}]))

    def write(self, data):
        self.path.write_text(data if isinstance(data, str) else json.dumps(data))

    def test_the_page_gets_the_plan_with_when_it_was_changed(self):
        got = plan.plan_data(self.path, now=NOW)
        self.assertEqual(got["said"], "WEB-1 goes on. Then WEB-2.")
        self.assertRegex(got["changed_at"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ$")
        self.assertEqual(got["tasks"][0]["latest"], {"date": "2027-03-10", "text": "WEB-1 goes on: part 2."})

    def test_the_record_is_in_time_though_the_file_holds_it_in_two_orders(self):
        """Its newer part is written newest last, an older part newest first; a day's events are told apart by the run each names."""
        said = lambda day, run, text: {"date": day, "event": f"{text} (autopilot {run}, Opus): went on."}  # noqa: E731
        self.write(state(task("WEB-1", "in_progress"), task("WEB-2", "in_progress"), task("WEB-3", "in_progress"), history=[
            said("2027-01-01", "0101-0900-p3", "WEB-1 c"), said("2027-01-01", "0101-0010-p1", "WEB-1 b"), said("2027-01-01", "1231-2350-p9", "WEB-1 a"),
            {"date": "2027-01-01", "event": "WEB-1 by hand"},
            said("2027-01-01", "0101-1000-p4", "WEB-1 d"), said("2027-01-01", "0101-1100-p5", "The order says: WEB-2, then WEB-1"), said("2026-12-30", "1230-1100-p5", "WEB-1 z"),
            said("2027-01-01", "0101-1200-p6", "WEB-3-W1 read")]))
        self.assertEqual([h["text"][6:13] if h["text"].startswith("WEB") else "order" for h in plan.task_data(self.path, "WEB-1", NOW)["history"]],
                         ["order", "d (auto", "c (auto", "b (auto", "a (auto", "by hand", "z (auto"])
        # what is said under a task in progress is about it, not a line that only names it, nor one of its watch
        self.assertEqual([t["latest"] and t["latest"]["text"][:7] for t in plan.plan_data(self.path, now=NOW)["tasks"]], ["WEB-1 d", None, None])

    def test_a_file_that_did_not_change_is_not_sent_again_but_its_clock_goes_on(self):
        got = plan.plan_data(self.path, now=NOW)
        self.assertEqual(plan.plan_data(self.path, got["seen"], NOW), {"now": "2027-03-10T06:00:00Z", "changed_at": got["changed_at"], "seen": got["seen"], "branch": None, "same": True})
        self.write(state(task("WEB-1")))
        self.assertNotIn("same", plan.plan_data(self.path, got["seen"], NOW))
        # a date can come while the file stays as it is
        self.write(state(task("WEB-1", "blocked", blocked_reason="Not before 10 Mar 2027 12:00 IST.")))
        first = plan.plan_data(self.path, now=NOW)
        later = plan.plan_data(self.path, first["seen"], datetime(2027, 3, 10, 7, 0, tzinfo=timezone.utc))
        self.assertEqual(later["tasks"][0]["why"]["kind"], "past")

    def test_one_task_whole(self):
        got = plan.task_data(self.path, "WEB-1", NOW)
        self.assertEqual((got["title"], got["points"], got["origin"], got["decided"]), ("Title of WEB-1", 3, "The owner, 9 Mar: <b>please</b>", ["Blue, not red."]))
        self.assertEqual([h["text"] for h in got["history"]], ["WEB-1 goes on: part 2.", "WEB-10 done; WEB-1 started."])
        self.assertEqual([(c["id"], c["check"]) for c in got["checks"]], [("WEB-1-W1", "Read it.")])
        self.assertEqual([(t["id"], t["state"]) for t in got["holds"]], [("WEB-2", "waits")])
        self.assertEqual([(t["id"], t["title"]) for t in plan.task_data(self.path, "WEB-2", NOW)["waits_for"]], [("WEB-1", "Title of WEB-1")])
        self.assertEqual(plan.task_data(self.path, "WEB-10", NOW)["live"], "verified")
        self.assertEqual([h["text"] for h in plan.task_data(self.path, "WEB-10", NOW)["history"]], ["WEB-10 done; WEB-1 started.", "WEB-10 read."])
        with self.assertRaises(plan.NotFound):
            plan.task_data(self.path, "WEB-3", NOW)

    def get(self, path, plan_path=None):
        httpd = server.make_server(0, db=self.path.with_name("none.db"), font=self.path.with_name("none"), plan_file=plan_path or self.path)
        thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            conn = HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=10)
            conn.request("GET", path)
            reply = conn.getresponse()
            return reply.status, json.loads(reply.read())
        finally:
            conn.close()
            httpd.shutdown()
            httpd.server_close()
            thread.join(5)

    def test_the_server_answers_with_the_plan_and_needs_no_log_for_it(self):
        status, got = self.get("/plan.json")
        self.assertEqual((status, len(got["tasks"])), (200, 3))
        self.assertEqual(self.get("/task.json?id=WEB-1")[1]["id"], "WEB-1")
        self.assertEqual(self.get("/task.json?id=../x"), (404, {"error": "This task is not in the planning file."}))

    def test_a_file_that_is_missing_or_half_written_is_said_and_never_an_empty_plan(self):
        for text in ('{"tasks": [', "[]", '{"tasks": 5}'):
            self.write(text)
            self.assertEqual(self.get("/plan.json"), (503, {"error": "The planning file cannot be read."}), text)
        missing = self.path.with_name("no-such.json")
        self.assertEqual(self.get("/plan.json", missing), (503, {"error": "The planning file cannot be read."}))
        self.assertFalse(missing.exists())

    def test_it_only_reads(self):
        before = (self.path.read_bytes(), self.path.stat().st_mtime_ns, sorted(p.name for p in self.path.parent.iterdir()))
        plan.plan_data(self.path, now=NOW)
        plan.task_data(self.path, "WEB-1", NOW)
        self.assertEqual((self.path.read_bytes(), self.path.stat().st_mtime_ns, sorted(p.name for p in self.path.parent.iterdir())), before)


if __name__ == "__main__":
    unittest.main()
