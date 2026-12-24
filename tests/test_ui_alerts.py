"""The Alerts page's data (SCR-9): ui/alerts.py on an invented triage folder, list of findings, plan, log and git repositories."""
from __future__ import annotations

import json
import sys
import threading
import unittest
from datetime import datetime, timezone
from http.client import HTTPConnection
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ui"))
sys.path.insert(0, str(ROOT / "tests"))

import alerts  # noqa: E402
import receipts  # noqa: E402
import server  # noqa: E402
from test_ui_plan import task  # noqa: E402
from test_ui_receipts import Proven  # noqa: E402

NOW = datetime(2027, 3, 11, 4, 0, tzinfo=timezone.utc)          # 09:30 IST
RAW = "Traceback SECRET_ROW 4711"
LIST = """# Findings

## Open

| # | Finding | Found in | Promote when |
|---|---|---|---|
| B-1 | **A cut answer reads as "all well".** `max=300` in `menu.py`; the rest is lost. Seen again 5 Mar 2027 (triage): 2 more. Seen again 9 Mar 2027 (triage): 1 more. | Triage, 2 Mar | It costs a sale Seen 7 Mar 2027: a new kind. |
| B-2 | **Seen again 6 Mar 2027** (triage): the shop still has no key. It was so before. | A read | Never |
| B-3 | **Done by [WEB-3](stories/WEB-3.md) on 4 Mar 2027** (not yet deployed)**.** **The first morning counts as a failure.** It is none. | Triage | - |
| B-4 | (Closed 6 Mar 2027 by a count: none left.) **Mails were lost.** Text. | Triage | - |
| B-5 | **The page opens slowly after a deploy.** Text | Triage | WEB-5 is built **Fixed 7 Mar in WEB-9** (kept on disk). **8 Mar, read: still slow once.** |

## Closed

- **B-6** (3 Mar 2027): its trigger was seen. Promoted to
  [WEB-6](stories/WEB-6.md).
- **B-7** (9 Mar 2027, triage): **a new stock logs an ERROR for
  something expected.** Read in the code. **Trigger:** it comes again.
"""


class Names(unittest.TestCase):
    def name(self, source, label, text=""):
        return alerts.name_of(source, label, text)[1]

    def test_a_cause_is_named_in_words_and_never_by_its_code(self):
        title = "Sources answer Due now. [watchdog] Sources answer\n\nDue now.\n\nStatus: " + RAW
        self.assertEqual(self.name("ops alert", "watchdog_sources_working_warning (warning, delivered=None)", title), "The check “Sources answer” did not pass")
        self.assertEqual(self.name("ops alert", "watchdog_sources_working_warning_after_5093630616 (warning, delivered=None)", title), "The check “Sources answer” did not pass")
        self.assertEqual(self.name("ops alert", "watchdog_sources_working_resolved (info, delivered=None)", title), "The check “Sources answer” passed again")
        self.assertEqual(self.name("ops alert", "watchdog_heartbeat (info, delivered=None)", "Watchdog heartbeat"), "Notice: watchdog heartbeat")
        self.assertEqual(self.name("ops alert", "job_partial_output_daily_review (warning, delivered=True)"), "The job “daily review” finished with parts missing")
        self.assertEqual(self.name("ops alert", "job_crashed_brief (critical, delivered=True)"), "The job “brief” crashed")
        self.assertEqual(self.name("ops alert", "audit_min_rate_60d (warning, delivered=True)"), "Alert: audit min rate 60d")
        self.assertEqual(self.name("witness", "rl_review down (Healthchecks)", "partial 41/42"), "The job “rl review” was reported down")
        self.assertEqual(self.name("ERROR log", "ERROR core.agents.feedback_agent"), "Errors in the log of “feedback agent”")
        self.assertEqual(self.name("app backlog", "WARNING core.agents.feedback_agent"), "Warnings in the log of “feedback agent”")
        self.assertEqual(self.name("HTTP metrics", "GET /menu slow"), "The address /menu answered slowly")
        self.assertEqual(self.name("HTTP metrics", "GET /menu ended 4xx/5xx after over 10 s"), "The address /menu failed after more than 10 seconds")

    def test_a_source_nobody_wrote_a_rule_for_keeps_its_label(self):
        self.assertEqual(alerts.name_of("something new", "a label", ""), ("other", "a label"))
        self.assertEqual(alerts.name_of(None, None, None), ("other", "Not named"))


class List(unittest.TestCase):
    def setUp(self):
        self.got = alerts.entries_of(LIST)

    def test_every_entry_is_read_from_the_table_and_from_the_bullets(self):
        self.assertEqual(sorted(self.got), ["B-1", "B-2", "B-3", "B-4", "B-5", "B-6", "B-7"])

    def test_the_title_is_the_bold_sentence_and_never_a_note_on_its_state(self):
        self.assertEqual({k: e["title"] for k, e in self.got.items()}, {
            "B-1": 'A cut answer reads as "all well"', "B-2": None, "B-3": "The first morning counts as a failure", "B-4": "Mails were lost",
            "B-5": "The page opens slowly after a deploy", "B-6": None, "B-7": "A new stock logs an ERROR for something expected"})

    def test_what_was_written_since_stands_apart_the_newest_first(self):
        one = self.got["B-1"]
        self.assertEqual(one["what"], "max=300 in menu.py; the rest is lost.")
        self.assertEqual(one["notes"], ["Seen again 9 Mar 2027 (triage): 1 more.", "Seen 7 Mar 2027: a new kind.", "Seen again 5 Mar 2027 (triage): 2 more."])
        self.assertEqual(one["trigger"], "It costs a sale")
        self.assertEqual(self.got["B-5"]["notes"], ["8 Mar, read: still slow once.", "Fixed 7 Mar in WEB-9 (kept on disk)."])
        self.assertEqual((self.got["B-7"]["what"], self.got["B-7"]["trigger"]), ("Read in the code.", "it comes again."))
        self.assertEqual(self.got["B-2"]["notes"], ["Seen again 6 Mar 2027 (triage): the shop still has no key. It was so before."])

    def test_an_entry_is_closed_or_handed_to_a_task_only_when_it_says_so_itself(self):
        self.assertEqual({k: (e["closed"], e["via"]) for k, e in self.got.items()}, {
            "B-1": (False, None), "B-2": (False, None), "B-3": (True, "WEB-3"), "B-4": (True, None), "B-5": (False, None), "B-6": (True, "WEB-6"),
            "B-7": (False, None)})            # new ones are written under "Closed" too, with their trigger


class Triage(Proven):
    """An invented triage folder beside the invented log, and the list of findings beside the invented plan."""
    DAYS = ["2027-03-01", "2027-03-02", "2027-03-03", "2027-03-04", "2027-03-05", "2027-03-07", "2027-03-08", "2027-03-09", "2027-03-10"]        # none on the 6th

    def setUp(self):
        super().setUp()
        self.folder = self.harness.path / "triage"
        self.folder.mkdir()
        (self.harness.path / "flags").mkdir()
        self.causes, self.files = {}, {d: [] for d in self.DAYS}
        self.runs(*self.DAYS)
        self.last(until_utc="2027-03-10T13:00:20+00:00", day="2027-03-10")
        (self.plan.parent / "BACKLOG.md").write_text(LIST)

    def runs(self, *days, **more):
        (self.folder / "runs.jsonl").write_text("".join(json.dumps({"day": d, "alerts": 2, "error_rows": 1, "http_requests": 9, **more}) + "\n" for d in days))

    def last(self, **what):
        (self.folder / "last_run.json").write_text(json.dumps(what))

    def cause(self, fp, handled, *days, source="ERROR log", label="ERROR core.menu", **more):
        self.causes[fp] = {"first": days[0], "last": days[-1], "days": len(days), "total": 2 * len(days), "handled": handled, "handled_on": days[-1] if handled else None,
                           "source": source, "label": label, "text": RAW, **more}
        for d in days:
            self.files.setdefault(d, []).append(fp)

    def data(self, now=NOW, seen=None):
        receipts._kept.clear()
        (self.folder / "seen.json").write_text(json.dumps(self.causes))
        for d, fps in self.files.items():
            (self.folder / f"{d}.md").write_text("# Triage\n\n" + "".join(f"- `{fp}` · ERROR log · x2 · new\n  ```text\n  {RAW}\n  - `feed` · {RAW}\n  ```\n" for fp in fps))
        return alerts.alerts_data(alerts.Places(self.harness.path, self.plan, self.path), now=now, seen=seen)

    def forget(self):
        self.causes.clear()
        for path in self.folder.glob("*.md"):
            path.unlink()
        self.files = {d: [] for d in self.DAYS}

    def one(self, ident, **more):
        self.got = self.data(**more)
        return next(p for p in self.got["problems"] if p["id"] == ident)

    def fixed(self, ident, out, live="pending", at="2027-03-04T05:00:00Z", **more):
        """A task that is done; `out`: when its code went out, None: not yet."""
        self.plan_is(*self.tasks, task(ident, "done", production_verification={"status": live, **more}))
        sha = self.product.commit(f"{ident}: the fix", "core/menu.py", at=at)
        if out:
            self.product.push(out, sha)
    tasks = ()


class Noted(Triage):
    """What sessions wrote in an entry, beside what the readings saw."""

    def test_a_day_a_session_noted_is_told_apart_from_one_a_reading_saw(self):
        self.cause("a1", "B-1", "2027-03-02", "2027-03-09")
        got = self.one("B-1")
        self.assertEqual((got["seen"], got["noted"]), (["2027-03-02", "2027-03-09"], ["2027-03-05", "2027-03-07"]))          # 9 March is both

    def test_the_days_of_a_note_are_those_it_begins_with(self):
        for note, days in (("Seen again 11 and 12 Mar 2027 (triage): text on 14 Mar.", ["2027-03-11", "2027-03-12"]), ("Seen 7 Mar: a new kind.", ["2027-03-07"]), ("Seen again 30 Feb 2027.", []),
                           ("8 Mar, read: still slow once.", []), ("Fixed 7 Mar in WEB-9.", []), ("22 Mar 2027: seen first on Sat 12 Mar at 12:30.", ["2027-03-12"]),
                           ("Seen again 9 Mar 2027 (triage): 1 more, a different one: see B-9", [])):
            self.assertEqual(alerts.noted_in(note, 2027), days, note)

    def test_the_newest_note_is_told_in_words_without_codes_and_places_in_the_code(self):
        for note, told in (
            ("Seen again 9 Mar 2027 (evening triage): 3 of 22 calls failed (causes 397e48895f8906d8, 16:33 IST, and 12661e11dc4a5eb3); a warning was lost.", ("2027-03-09", "3 of 22 calls failed; a warning was lost.")),
            ("Seen again 9 Mar 2027 (triage: the weekly reminder, two shops named first).", ("2027-03-09", "The weekly reminder, two shops named first.")),
            ("Seen again 9 Mar 2027 (triage, the weekly reminder of 8 Mar): one is left.", ("2027-03-09", "One is left.")),
            ("8 Mar, read: still slow once. The rest (menu.py:12-14) holds.", ("2027-03-08", "Still slow once. The rest holds.")),
            ("Seen again 9 Mar 2027 (triage, cause 27baf19099): named by the notice 3e81572b67 and by 11 people.", ("2027-03-09", "Named by the notice and by 11 people.")),
            ("Seen again 9 Mar 2027 (triage): regressed (3d8ea88fbcea376d).", ("2027-03-09", "Regressed.")),
        ):
            got = alerts.newest_of([note], 2027)
            self.assertEqual((got["day"], got["text"]), told)
        self.assertIsNone(alerts.newest_of([], 2027))

    def test_a_finding_with_no_note_is_told_by_its_own_words_the_same_way(self):
        self.cause("b7", "B-7", "2027-03-10")
        self.cause("a1", "B-1", "2027-03-10")
        self.assertEqual((self.one("B-7")["entry"]["newest"], self.one("B-7")["entry"]["brief"]), (None, "Read in the code."))
        self.assertEqual(alerts.told("A line is logged (guest.py::_review, then so). `x` No trade reads it."), "A line is logged. `x` No trade reads it.")

    def test_a_check_that_only_says_something_new_came_does_not_name_the_fault(self):
        self.fixed("WEB-3", out=None)
        self.cause("c3", "WEB-3", "2027-03-02", source="ops alert", label="watchdog_new_kinds_warning (warning)", text="[watchdog] New kinds of warning\n\nDue now.")
        self.assertEqual(self.one("WEB-3")["title"], "A new kind of warning: Title of WEB-3")

    def test_a_note_that_the_lists_condition_is_met_is_found_and_one_that_it_is_not_is_none(self):
        self.assertEqual(alerts.met_in(["9 Mar 2027: nothing.", "Seen again 8 Mar 2027 (triage): text. The promote condition is met (twice)."], 2027), "2027-03-08")
        self.assertIsNone(alerts.met_in(["Seen again 8 Mar 2027: the trigger is not met."], 2027))

    def test_the_lists_condition_names_a_task_that_is_done(self):
        self.plan_is(task("WEB-5", "done"))
        self.cause("c1", "B-5", "2027-03-02")
        self.assertEqual(self.one("B-5")["entry"]["done"], ["WEB-5"])
        self.plan_is(task("WEB-5", "todo"))
        self.assertEqual(self.one("B-5")["entry"]["done"], [])

    def test_a_fix_the_list_names_did_not_hold_when_the_fault_came_after_it(self):
        self.fixed("WEB-9", out="2027-03-04T19:00:00Z")
        self.cause("c1", "B-5", "2027-03-02", "2027-03-07")
        self.assertEqual([(b["id"], b["out"]) for b in self.one("B-5")["before"]], [("WEB-9", "2027-03-05")])

    def test_and_with_no_word_of_the_fault_since_nothing_is_said_of_it(self):
        self.fixed("WEB-9", out="2027-03-04T19:00:00Z")
        self.cause("c1", "B-5", "2027-03-02")
        self.assertEqual(self.one("B-5")["before"], [])

    def test_a_fix_is_not_proven_while_a_session_noted_the_fault_after_it(self):
        fix = {"stands": "done", "push": "pushed", "live": "seen", "again": [], "out": "2027-03-05", "after": 4}
        self.assertEqual(alerts.stands(None, fix, "no", 4), "fixed")
        self.assertEqual(alerts.stands(None, fix, "no", 4, ["2027-03-08"]), "out")
        self.assertEqual(alerts.stands(None, fix, "no", 4, ["2027-03-05"]), "fixed")

    def test_a_task_is_no_name_for_a_fault(self):
        self.fixed("WEB-3", out=None)
        self.cause("c3", "WEB-3", "2027-03-02")
        got = self.one("WEB-3")
        self.assertEqual(got["title"], got["causes"][0]["name"])
        self.assertNotEqual(got["title"], got["fix"]["title"])

    def test_a_check_judged_no_fault_that_still_does_not_pass_says_so(self):
        text = "[watchdog] The copy is safe\n\nDue now."
        self.cause("n1", "noise", "2027-03-02", "2027-03-10", source="ops alert", label="watchdog_copy_warning (warning)", text=text)
        self.cause("n2", "noise", "2027-03-02", source="ops alert", label="watchdog_till_warning (warning)", text=text.replace("copy", "till"))
        self.cause("n3", "noise", "2027-03-10", source="ERROR log", label="ERROR core.menu")
        self.assertEqual({n["name"]: n["failing"] for n in self.data()["noise"]}, {"The check “The copy is safe” did not pass": True, "The check “The till is safe” did not pass": False, "Errors in the log of “menu”": False})


class Problems(Triage):
    def test_the_causes_that_one_task_holds_are_one_problem(self):
        self.cause("a1", "B-1", "2027-03-02", "2027-03-04")
        self.cause("a2", "B-1", "2027-03-04", "2027-03-10")
        self.cause("a3", "B-1", "2027-03-05", source="ops alert", label="job_crashed_menu (critical)")
        got = self.one("B-1")
        self.assertEqual(len(self.got["problems"]), 1)
        self.assertEqual((got["title"], got["state"], got["first"], got["last"]), ('A cut answer reads as "all well"', "open", "2027-03-02", "2027-03-10"))
        self.assertEqual(got["seen"], ["2027-03-02", "2027-03-04", "2027-03-05", "2027-03-10"])
        self.assertEqual([(c["name"], c["count"], c["days"], c["last"]) for c in got["causes"]],
                         [("Errors in the log of “menu”", 2, 3, "2027-03-10"), ("The job “menu” crashed", 1, 1, "2027-03-05")])

    def test_no_text_of_a_log_or_of_an_alert_leaves_the_machine(self):
        self.cause("a1", "B-1", "2027-03-02")
        self.cause("a2", "", "2027-03-10", source="witness", label="menu down (Healthchecks)")
        self.cause("a3", "noise", "2027-03-10", source="ops alert", label="menu_odd (warning)")
        text = json.dumps(self.data())
        self.assertNotIn("SECRET_ROW", text)
        self.assertNotIn("feed", text)                # a line inside a quoted block is no cause

    def test_a_cause_that_no_session_has_looked_at_is_a_problem_of_its_own(self):
        self.cause("a1", "", "2027-03-10")
        self.cause("a2", "", "2027-03-10")
        self.assertEqual([(p["id"], p["state"], p["title"], p["task"]) for p in self.data()["problems"]],
                         [("a2", "new", "Errors in the log of “menu”", None), ("a1", "new", "Errors in the log of “menu”", None)])

    def test_what_was_judged_no_fault_stands_apart_one_line_a_name(self):
        self.cause("a1", "noise", "2027-03-02")
        self.cause("a2", "noise", "2027-03-02", "2027-03-05")
        got = self.data()
        self.assertEqual(got["problems"], [])
        self.assertEqual(got["noise"], [{"name": "Errors in the log of “menu”", "kind": "log", "count": 2, "seen": ["2027-03-02", "2027-03-05"], "last": "2027-03-05", "failing": False}])

    def test_an_entry_with_no_sentence_of_its_own_is_called_by_what_was_seen_most(self):
        self.cause("a1", "B-2", "2027-03-02")
        self.cause("a2", "B-2", "2027-03-02", "2027-03-05", label="WARNING core.shop")
        self.assertEqual(self.one("B-2")["title"], "Warnings in the log of “shop”")

    def test_a_day_read_twice_keeps_one_list_so_the_count_of_days_tells_the_other(self):
        self.runs(*self.DAYS, "2027-03-05")
        self.cause("a1", "B-1", "2027-03-02", "2027-03-09")
        self.causes["a1"]["days"] = 3
        self.assertEqual(self.one("B-1")["seen"], ["2027-03-02", "2027-03-05", "2027-03-09"])
        self.causes["a1"]["days"] = 2
        self.assertEqual(self.one("B-1")["seen"], ["2027-03-02", "2027-03-09"])

    def test_the_days_are_those_of_a_good_reading(self):
        got = self.data()
        self.assertEqual([d["day"] for d in got["days"]], self.DAYS)

    def test_lines_that_cannot_be_read_are_left_out_and_a_missing_folder_is_said(self):
        with (self.folder / "runs.jsonl").open("a") as f:
            f.write("{half\n[]\n")
        self.assertEqual(len(self.data()["days"]), len(self.DAYS))
        with self.assertRaises(OSError):
            alerts.alerts_data(alerts.Places(self.harness.path / "nowhere", self.plan, self.path), now=NOW)


class Seen(Triage):
    def seen(self, ident="B-1"):
        got = self.one(ident)
        return got["lately"], got["quiet"]

    def test_lately_is_one_of_the_last_three_readings(self):
        self.cause("a1", "B-1", "2027-03-08")
        self.assertEqual(self.seen(), ("yes", 2))
        self.forget()
        self.cause("a1", "B-1", "2027-03-07")
        self.assertEqual(self.seen(), ("no", 3))

    def test_the_silence_of_the_apps_own_list_proves_nothing(self):
        self.cause("a1", "B-1", "2027-03-02", source="app backlog")
        self.assertEqual(self.seen(), ("unknown", None))
        self.cause("a2", "B-1", "2027-03-02")                      # another sensor saw it too: that one's silence counts
        self.assertEqual(self.seen(), ("no", 7))
        self.forget()
        self.cause("a1", "B-1", "2027-03-10", source="app backlog")
        self.assertEqual(self.seen()[0], "yes")

    def test_a_slow_address_is_not_seen_only_where_the_addresses_were_read(self):
        self.runs(*self.DAYS, http_requests=None)
        self.cause("a1", "B-1", "2027-03-02", source="HTTP metrics", label="GET /menu slow")
        self.assertEqual(self.seen(), ("unknown", 0))


class Fixes(Triage):
    def test_a_finding_on_the_list_is_not_fixed_whatever_a_note_says(self):
        self.cause("a1", "B-5", "2027-03-02")
        got = self.one("B-5")
        self.assertEqual((got["state"], got["fix"], got["entry"]["notes"][0]), ("open", None, "8 Mar, read: still slow once."))

    def test_a_finding_handed_to_a_task_stands_as_that_task_does(self):
        self.cause("a1", "B-3", "2027-03-02")
        self.assertEqual((self.one("B-3")["state"], self.one("B-3")["fix"]), ("open", None))          # the task is in no file
        for status, state in (("todo", "open"), ("in_progress", "doing"), ("review_required", "doing")):
            self.plan_is(task("WEB-3", status))
            got = self.one("B-3")
            self.assertEqual((got["state"], got["fix"]["id"], got["fix"]["title"]), (state, "WEB-3", "Title of WEB-3"))

    def test_one_that_was_closed_without_a_task_is_closed(self):
        self.cause("a1", "B-4", "2027-03-02")
        self.assertEqual(self.one("B-4")["state"], "closed")

    def test_a_closed_one_that_is_seen_again_is_back(self):
        self.cause("a1", "B-4", "2027-03-02", "2027-03-10")
        self.assertEqual(self.one("B-4")["state"], "back")

    def test_a_fix_that_is_not_out_is_only_made(self):
        self.fixed("WEB-3", None)
        self.cause("a1", "WEB-3", "2027-03-02")
        got = self.one("WEB-3")
        self.assertEqual((got["state"], got["fix"]["title"], got["fix"]["out"]), ("made", "Title of WEB-3", None))

    def test_a_fix_is_proven_by_its_live_check_and_by_three_readings_without_the_fault(self):
        for live, last, state in (("verified", "2027-03-02", "fixed"), ("pending_deployment", "2027-03-02", "out"), ("not_applicable", "2027-03-02", "fixed")):
            with self.subTest(live=live):
                self.forget()
                self.fixed("WEB-3", "2027-03-04T19:00:00Z", live)             # 5 March, 00:30 IST
                self.cause("a1", "WEB-3", last)
                got = self.one("WEB-3")
                self.assertEqual((got["state"], got["fix"]["out"], got["fix"]["after"]), (state, "2027-03-05", 4))

    def test_too_few_readings_since_it_went_out_prove_nothing(self):
        self.fixed("WEB-3", "2027-03-07T19:00:00Z", "verified")                # 8 March: read on the 9th and the 10th
        self.cause("a1", "WEB-3", "2027-03-02")
        got = self.one("WEB-3")
        self.assertEqual((got["state"], got["fix"]["after"]), ("out", 2))

    def test_silence_that_proves_nothing_does_not_prove_a_fix(self):
        self.fixed("WEB-3", "2027-03-04T19:00:00Z", "not_applicable")
        self.cause("a1", "WEB-3", "2027-03-02", source="app backlog")
        self.assertEqual(self.one("WEB-3")["state"], "out")
        self.fixed("WEB-3", "2027-03-04T19:00:00Z", "verified")                # somebody looked
        self.assertEqual(self.one("WEB-3")["state"], "fixed")

    def test_seen_again_after_the_fix_went_out_it_came_back(self):
        self.fixed("WEB-3", "2027-03-04T19:00:00Z", "verified")
        self.cause("a1", "WEB-3", "2027-03-02", "2027-03-09")
        got = self.one("WEB-3")
        self.assertEqual((got["state"], got["fix"]["again"]), ("back", ["2027-03-09"]))

    def test_the_reading_of_the_day_it_went_out_covers_hours_before_it(self):
        self.fixed("WEB-3", "2027-03-09T19:00:00Z", "pending")
        self.cause("a1", "WEB-3", "2027-03-02", "2027-03-10")
        self.assertEqual((self.one("WEB-3")["state"], self.one("WEB-3")["fix"]["again"]), ("out", []))

    def test_seen_after_it_and_quiet_since_is_not_back_but_is_said(self):
        self.fixed("WEB-3", "2027-03-02T19:00:00Z", "pending")
        self.cause("a1", "WEB-3", "2027-03-02", "2027-03-04")
        got = self.one("WEB-3")
        self.assertEqual((got["state"], got["fix"]["again"]), ("out", ["2027-03-04"]))

    def test_a_live_check_that_failed_goes_on_as_the_finding_it_led_to(self):
        self.fixed("WEB-3", "2027-03-04T19:00:00Z", "failed", evidence="Still slow. Routed to BACKLOG B-5.")
        self.cause("a1", "WEB-3", "2027-03-02")
        self.cause("a2", "B-5", "2027-03-08")
        got = self.one("B-5")
        self.assertEqual(len(self.got["problems"]), 1)
        self.assertEqual((got["state"], got["seen"], [b["id"] for b in got["before"]]), ("open", ["2027-03-02", "2027-03-08"], ["WEB-3"]))
        self.assertEqual(got["title"], "The page opens slowly after a deploy")

    def test_a_live_check_that_failed_and_led_nowhere_did_not_hold(self):
        self.fixed("WEB-3", "2027-03-04T19:00:00Z", "failed", evidence="Still slow.")
        self.cause("a1", "WEB-3", "2027-03-02")
        self.assertEqual(self.one("WEB-3")["state"], "back")

    def test_records_that_cannot_be_read_are_named_and_nothing_is_called_fixed(self):
        self.fixed("WEB-3", "2027-03-04T19:00:00Z", "verified")
        self.cause("a1", "WEB-3", "2027-03-02")
        self.cause("a2", "B-1", "2027-03-02")
        (self.plan.parent / "BACKLOG.md").unlink()
        self.plan.write_text("{")
        got = self.data()
        self.assertEqual(got["unread"], ["list", "plan"])
        self.assertEqual({p["id"]: p["state"] for p in got["problems"]}, {"WEB-3": "unknown", "B-1": "unknown"})


class Reading(Triage):
    def read(self, **more):
        return self.data(**more)["read"]

    def test_when_production_was_read_and_when_it_is_next(self):
        self.assertEqual(self.read(), {"at": "2027-03-10T13:00:20Z", "next": "2027-03-11T13:00:00Z", "late": False, "failed": False, "off": False, "waiting": False})

    def test_an_hour_after_the_time_it_is_late(self):
        self.assertFalse(self.read(now=datetime(2027, 3, 11, 13, 59, tzinfo=timezone.utc))["late"])
        self.assertTrue(self.read(now=datetime(2027, 3, 11, 14, 1, tzinfo=timezone.utc))["late"])

    def test_a_failed_reading_a_list_that_waits_and_a_reading_switched_off(self):
        self.last(until_utc="2027-03-10T13:00:20+00:00", day="2027-03-10", failed_day="2027-03-11")
        (self.harness.path / "triage-for-handoff.md").write_text(RAW)
        (self.harness.path / "flags" / "evening_off").write_text("")
        got = self.read()
        self.assertEqual((got["failed"], got["waiting"], got["off"], got["next"]), (True, True, True, None))

    def test_no_good_reading_yet(self):
        (self.folder / "last_run.json").unlink()
        self.assertEqual((self.read()["at"], self.read()["late"]), (None, True))


class Served(Triage):
    def test_the_page_gets_it_and_what_it_already_has_is_not_sent_again(self):
        self.cause("a1", "B-1", "2027-03-02")
        first = self.data()
        self.assertEqual(self.data(seen=first["seen"]), {"now": first["now"], "seen": first["seen"], "same": True})
        self.cause("a2", "B-1", "2027-03-03")
        self.assertNotIn("same", self.data(seen=first["seen"]))

    def ask(self, **more):
        httpd = server.make_server(0, db=self.path, plan_file=self.plan)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        conn = HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=20)
        conn.request("GET", "/alerts.json")
        reply = conn.getresponse()
        return reply.status, json.loads(reply.read())

    def test_the_server_reads_the_folder_beside_the_log(self):
        self.cause("a1", "B-1", "2027-03-02")
        self.data()
        status, got = self.ask()
        self.assertEqual((status, [p["id"] for p in got["problems"]]), (200, ["B-1"]))

    def test_a_folder_that_is_not_there_is_an_error_in_words(self):
        self.folder.rename(self.folder.with_name("gone"))
        status, got = self.ask()
        self.assertEqual((status, got), (503, {"error": "The daily reading of production cannot be read."}))


if __name__ == "__main__":
    unittest.main()
