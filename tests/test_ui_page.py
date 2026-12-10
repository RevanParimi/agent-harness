"""What the Tonight page says and adds up (HARNESS-UI-1, slice 2): ui/web/logic.js, run in node.

Invented sessions only: no real task, no real words.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

LOGIC = Path(__file__).resolve().parents[1] / "ui" / "web" / "logic.js"
RUN = ("const L = require(process.argv[1]);"
       "const [name, ...args] = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
       "process.stdout.write(JSON.stringify(L[name](...args)))")


def session(ident, start, end, story="WEB-41", result="done", finished=False, work="build", cost=2.0,
            peak=100000, tools=10, model="sonnet", context=None):
    return {"id": ident, "start": start, "end": end, "model": model, "story": story, "step": "build",
            "work": work, "result": result, "finished": finished, "note": "Did the thing.", "cost_usd": cost,
            "peak_context": peak, "tool_calls": tools, "context": context or []}


def night(*sessions, needs=(), now="2027-03-11T04:00:00Z", pushes=(), limits=()):
    """The night of 10 Mar 2027; by default read after it ended."""
    return {"night": "2027-03-10", "from": "2027-03-10T12:30:00Z", "to": "2027-03-11T02:30:00Z",
            "minutes": 840, "now": now, "collected_at": now, "sessions": list(sessions),
            "needs_you": [{"story": s, "id": "x", "asked_at": at, "items": [text]} for s, at, text in needs],
            "pushes": list(pushes), "limits": list(limits)}


ASK = ("WEB-44", "2027-03-10T20:00:00Z", "Choose a layout.")


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Page(unittest.TestCase):
    def call(self, name, *args):
        run = subprocess.run(["node", "-e", RUN, str(LOGIC)], input=json.dumps([name, *args]), capture_output=True,
                             text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def view(self, data):
        return self.call("view", data)


class Headline(Page):
    def test_it_says_what_finished_what_failed_and_what_needs_you(self):
        got = self.view(night(session("a", 0, 30, finished=True),
                              session("b", 40, 70, story="WEB-42", finished=True),
                              session("c", 80, 90, story="WEB-43", result="failed"), needs=[ASK]))
        self.assertEqual(got["headline"], "Two tasks finished. One session failed and one new question waits for you.")

    def test_a_quiet_night_says_nothing_new_needs_you(self):
        got = self.view(night(session("a", 0, 30, finished=True)))
        self.assertEqual(got["headline"], "One task finished. Nothing new needs you.")

    def test_questions_and_failures_are_each_named_alone(self):
        two = [ASK, ("WEB-45", "2027-03-10T21:00:00Z", "Say yes or no.")]
        self.assertEqual(self.view(night(session("a", 0, 30), needs=two))["headline"],
                         "No task finished. Two new questions wait for you.")
        self.assertEqual(self.view(night(session("a", 0, 30, result="failed"),
                                         session("b", 31, 40, result="failed")))["headline"],
                         "No task finished. Two sessions failed. Nothing new needs you.")

    def test_a_night_with_no_session(self):
        self.assertEqual(self.view(night())["headline"], "Nothing ran this night. Nothing new needs you.")
        running = night(now="2027-03-10T13:00:00Z")
        self.assertEqual(self.view(running)["headline"], "Nothing has run yet tonight. Nothing new needs you.")

    def test_a_night_still_going_says_so_far(self):
        got = self.view(night(session("a", 0, 30, finished=True), now="2027-03-10T14:30:00Z"))
        self.assertEqual(got["headline"], "One task finished so far. Nothing new needs you.")


    def test_a_night_that_has_not_begun(self):
        got = self.view(night(now="2027-03-10T09:00:00Z"))
        self.assertEqual(got["headline"], "This night has not begun.")


class AsOf(Page):
    """The log is read every half hour: the page must say when, not speak of now."""

    def test_running_is_said_as_of_the_last_reading(self):
        data = night(session("a", 0, 30))
        data["collected_at"] = "2027-03-10T20:25:00Z"        # 01:55 IST on Thursday the 11th
        got = self.view(data)
        self.assertEqual(got["runLine"], "No session running at 01:55")
        self.assertEqual(got["subLine"], "1 session, 30m of work. Log read Thu 01:55.")
        data["sessions"].append(session("b", 40, None, result="running", cost=None))
        self.assertEqual(self.view(data)["runLine"], "1 session running at 01:55")

    def test_a_log_that_was_never_read_gives_no_time(self):
        data = night(session("a", 0, 30))
        data["collected_at"] = None
        got = self.view(data)
        self.assertEqual((got["runLine"], got["subLine"]), ("No session running", "1 session, 30m of work."))


class Tasks(Page):
    def test_a_task_counts_once_however_many_sessions_it_took(self):
        got = self.view(night(session("a", 0, 30, result="handed"), session("b", 31, 60, finished=True)))
        self.assertEqual((got["tasks"], got["finished"]), (1, 1))

    def test_a_later_send_back_or_failure_reopens_a_finished_task(self):
        for later in ("back", "failed", "you"):
            got = self.view(night(session("a", 0, 30, finished=True), session("b", 31, 60, result=later)))
            self.assertEqual(got["finished"], 0, later)

    def test_a_later_session_that_only_hands_over_does_not_reopen_it(self):
        got = self.view(night(session("a", 0, 30, finished=True), session("b", 31, 60, result="handed")))
        self.assertEqual(got["finished"], 1)

    def test_finishing_again_after_a_send_back_counts(self):
        got = self.view(night(session("a", 0, 30, result="back"), session("b", 31, 60, finished=True)))
        self.assertEqual(got["finished"], 1)

    def test_a_session_with_no_task_recorded_is_a_session_but_no_task(self):
        got = self.view(night(session("a", 0, 30, story=None)))
        self.assertEqual((got["tasks"], len(got["sessions"])), (0, 1))
        self.assertEqual(got["headline"], "One session ran. Nothing new needs you.")


class Numbers(Page):
    def test_times_are_clipped_to_the_night(self):
        got = self.view(night(session("a", 800, 900, context=[[800, 50000], [880, 90000]])))
        s = got["sessions"][0]
        self.assertEqual((s["t0"], s["t1"], s["minutes"]), (800, 840, 40))

    def test_a_session_that_ran_past_eight_keeps_its_real_length_in_words(self):
        s = self.view(night(session("a", 822, 901)))["sessions"][0]
        self.assertEqual((s["t0"], s["t1"]), (822, 840))          # drawn inside the night
        self.assertEqual((s["ran"], s["endAt"]), (79, 901))       # said as it was

    def test_a_figure_that_was_not_recorded_gets_no_bar(self):
        known = self.view(night(session("a", 0, 30, peak=120000)))["sessions"][0]
        lost = self.view(night(session("a", 0, 30, peak=None, cost=None, tools=None)))["sessions"][0]
        running = self.view(night(session("a", 0, None, result="running", peak=None, cost=None),
                                  now="2027-03-10T13:00:00Z"))["sessions"][0]
        self.assertEqual(self.call("barOf", known, "ctx"), {"kind": "value", "value": 120})
        for measure in ("ctx", "cost", "tools"):
            self.assertEqual(self.call("barOf", lost, measure), {"kind": "none", "value": None}, measure)
        self.assertEqual(self.call("barOf", running, "cost"), {"kind": "running", "value": None})

    def test_a_running_session_ends_now(self):
        got = self.view(night(session("a", 60, None, result="running", cost=None, peak=None, tools=None),
                              now="2027-03-10T14:00:00Z"))      # minute 90
        s = got["sessions"][0]
        self.assertEqual((s["t0"], s["t1"]), (60, 90))
        self.assertEqual((s["cost"], s["peak"], s["tools"]), (None, None, None))
        self.assertEqual(got["running"], 1)

    def test_a_finished_session_with_no_end_recorded_gets_its_last_call(self):
        got = self.view(night(session("a", 60, None, result="failed", context=[[61, 50000], [75, 60000]])))
        self.assertEqual(got["sessions"][0]["t1"], 75)

    def test_cost_adds_up_and_says_how_many_are_not_counted(self):
        got = self.view(night(session("a", 0, 30, cost=1.25), session("b", 40, 60, cost=2.5),
                              session("c", 70, 80, cost=None, result="failed")))
        self.assertAlmostEqual(got["cost"], 3.75)
        self.assertEqual(got["uncosted"], 1)
        self.assertAlmostEqual(got["costLine"][-1], 3.75)
        self.assertEqual(got["costLine"], sorted(got["costLine"]))

    def test_highest_context_and_how_many_passed_the_budget(self):
        got = self.view(night(session("a", 0, 30, peak=219603), session("b", 40, 60, peak=200000),
                              session("c", 70, 80, peak=None)))
        self.assertEqual((got["highest"], got["over"]), (220, 1))

    def test_overlapping_sessions_are_not_counted_twice(self):
        got = self.view(night(session("a", 0, 60), session("b", 30, 90), session("c", 100, 110)))
        self.assertEqual(got["busy"], 100)
        self.assertAlmostEqual(got["rings"]["working"], 100 / 840)

    def test_while_the_night_runs_working_is_a_share_of_the_hours_gone(self):
        got = self.view(night(session("a", 0, 60), now="2027-03-10T14:30:00Z"))     # minute 120
        self.assertAlmostEqual(got["rings"]["working"], 0.5)

    def test_reviews_count_only_those_that_gave_a_verdict(self):
        got = self.view(night(session("a", 0, 10, work="review"), session("b", 20, 30, work="review", result="back"),
                              session("c", 40, 50, work="review", result="handed")))
        self.assertEqual(got["reviews"], {"accepted": 1, "judged": 2})
        self.assertIsNone(self.view(night(session("a", 0, 10)))["rings"]["accepted"])

    def test_the_newest_question_comes_first(self):
        got = self.view(night(needs=[ASK, ("WEB-45", "2027-03-10T21:00:00Z", "Say yes or no.")]))
        self.assertEqual([q["story"] for q in got["questions"]], ["WEB-45", "WEB-44"])


if __name__ == "__main__":
    unittest.main()
