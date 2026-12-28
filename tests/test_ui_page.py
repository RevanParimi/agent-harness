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


class Names(Page):
    def test_the_finished_and_unfinished_tasks_are_named(self):
        got = self.view(night(session("a", 0, 30, finished=True), session("b", 40, 70, story="WEB-42"),
                              session("c", 80, 90, story="WEB-43", finished=True), session("d", 95, 99, story=None)))
        self.assertEqual((got["done"], got["notDone"]), (["WEB-41", "WEB-43"], ["WEB-42"]))

    def test_the_names_follow_the_filter(self):
        got = self.call("view", night(session("a", 0, 30, finished=True), session("b", 40, 70, story="WEB-42")),
                        {"story": "WEB-42"})
        self.assertEqual((got["done"], got["notDone"]), ([], ["WEB-42"]))


class Now(Page):
    def test_a_night_still_going_says_where_the_log_was_read(self):
        got = self.view(night(session("a", 0, 30), now="2027-03-10T22:25:00Z"))   # 03:55 IST
        self.assertEqual(got["readAt"], 595)

    def test_before_the_nights_first_reading_no_place_is_marked(self):
        data = night(now="2027-03-10T12:40:00Z")                 # 18:10 IST
        data["collected_at"] = "2027-03-10T12:15:00Z"            # read at 17:45, before the night began
        self.assertIsNone(self.view(data)["readAt"])

    def test_a_night_that_ended_marks_no_such_place(self):
        self.assertIsNone(self.view(night(session("a", 0, 30)))["readAt"])


class BudgetLabel(Page):
    # taken boxes are [left, top, right, bottom]; the plot runs from 46 to 600; the label is 80 wide
    def spot(self, *taken):
        return self.call("labelSpot", list(taken), 46, 600, 100, 80)

    def test_it_sits_at_the_right_end_when_that_is_free(self):
        self.assertEqual(self.spot([100, 50, 140, 300]), "right")

    def test_a_bar_through_it_moves_it_to_the_left_end(self):
        self.assertEqual(self.spot([560, 50, 580, 300]), "left")

    def test_a_bar_that_ends_below_it_is_no_obstacle(self):
        self.assertEqual(self.spot([560, 120, 580, 300]), "right")

    def test_with_both_ends_taken_it_goes_to_the_key(self):
        self.assertIsNone(self.spot([560, 50, 580, 300], [60, 80, 70, 300]))


class PushCounts(Page):
    # each push is (where its arrow is, how wide its count is)
    def test_a_count_with_room_before_the_next_arrow_is_written(self):
        self.assertEqual(self.call("roomFor", [[100, 14], [150, 7]]), [True, True])

    def test_a_count_that_would_run_into_the_next_arrow_is_left_out(self):
        self.assertEqual(self.call("roomFor", [[100, 14], [120, 7], [160, 7]]), [False, True, True])

    def test_the_hours_are_an_even_step_apart_at_which_every_label_has_room(self):
        self.assertEqual(self.call("hoursApart", 840, 620, 35), 120)       # a computer: every two hours
        self.assertEqual(self.call("hoursApart", 840, 300, 35), 180)
        self.assertEqual(self.call("hoursApart", 840, 250, 35), 360)       # 360 px wide: three hours would drop 21:00
        self.assertEqual(self.call("hoursApart", 120, 620, 35), 30)        # two chosen hours
        self.assertEqual(self.call("hoursApart", 840, 20, 35), 720)


class Headline(Page):
    def test_it_says_what_finished_what_failed_and_what_needs_you(self):
        got = self.view(night(session("a", 0, 30, finished=True),
                              session("b", 40, 70, story="WEB-42", finished=True),
                              session("c", 80, 90, story="WEB-43", result="failed"), needs=[ASK]))
        self.assertEqual(got["headline"], "Two tasks finished. One session failed and one new question waits for you.")

    def test_a_quiet_night_says_nothing_new_needs_you(self):
        got = self.view(night(session("a", 0, 30, finished=True)))
        self.assertEqual(got["headline"], "One task finished. Nothing new needs you.")

    def test_with_questions_of_other_sessions_nothing_is_said_of_the_autopilot_only(self):
        self.assertEqual(self.view({**night(), "elsewhere": 2})["headline"], "Nothing ran this night. The autopilot asks nothing new.")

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


class Filters(Page):
    """Slice 3: the filters, the search and the hours. A night of four sessions on three tasks."""
    def data(self, **more):
        return night(session("a", 0, 60, story="WEB-41", finished=True, cost=6.0, tools=60, peak=250000,
                             context=[[10, 250000], [50, 90000]]),
                     session("b", 100, 130, story="WEB-41", work="review", model="opus", finished=True, cost=3.0),
                     session("c", 200, 230, story="API-7", result="failed", cost=1.0),
                     session("d", 300, 360, story="OPS-2", work="care", cost=2.0), **more)

    def view(self, data, chosen=None):
        return self.call("view", data, chosen or {})

    def ids(self, got):
        return [s["id"] for s in got["sessions"]]

    def test_no_filter_shows_the_whole_night(self):
        got = self.view(self.data())
        self.assertEqual(self.ids(got), ["a", "b", "c", "d"])
        self.assertFalse(got["filtered"])
        self.assertEqual(got["cost"], 12.0)

    def test_filters_combine_and_every_number_follows_them(self):
        got = self.view(self.data(), {"work": ["build", "review"], "model": ["sonnet"]})
        self.assertEqual(self.ids(got), ["a", "c"])
        self.assertTrue(got["filtered"])
        self.assertEqual(got["cost"], 7.0)
        self.assertEqual(got["tasks"], 2)
        self.assertEqual(got["busy"], 90)
        self.assertEqual(got["reviews"], {"accepted": 0, "judged": 0})
        self.assertEqual(got["headline"], "Two sessions in view. One of two tasks finished by morning.")
        self.assertIn("2 sessions, 1h 30m of work, filtered.", got["subLine"])

    def test_needs_you_and_failed_stay_whatever_the_filter(self):
        got = self.view(self.data(needs=[ASK]), {"work": ["care"]})
        self.assertEqual(self.ids(got), ["d"])
        self.assertEqual([s["id"] for s in got["failed"]], ["c"])
        self.assertEqual([q["story"] for q in got["questions"]], ["WEB-44"])

    def test_a_task_is_judged_on_all_its_sessions_not_only_those_in_view(self):
        # only the review is in view, and a later session of the night sent the task back
        data = night(session("b", 0, 30, work="review", finished=True), session("e", 40, 50, result="back"))
        got = self.view(data, {"work": ["review"]})
        self.assertEqual((got["tasks"], got["finished"]), (1, 0))
        self.assertEqual(got["headline"], "One session in view. The task is not finished.")

    def test_the_headline_under_a_filter(self):
        say = lambda chosen: self.view(self.data(), chosen)["headline"]
        self.assertEqual(say({"work": ["review"]}), "One session in view. The task finished by morning.")
        self.assertEqual(say({"work": ["care", "build"], "result": ["failed"]}), "One session in view. The task is not finished.")
        self.assertEqual(say({"result": ["done"], "work": ["care"], "model": ["opus"]}),
                         "Nothing matches. Loosen a filter to see the night again.")
        none = night(session("a", 0, 30), session("b", 40, 50, story="WEB-42"))
        self.assertEqual(self.view(none, {"work": ["build"]})["headline"],
                         "Two sessions in view. None of the two tasks finished by morning.")

    def test_each_filter_counts_what_the_others_leave(self):
        got = self.view(self.data(), {"work": ["review"]})
        work = {o["key"]: o["count"] for o in got["facets"]["work"]}
        model = {o["key"]: o["count"] for o in got["facets"]["model"]}
        self.assertEqual(work, {"build": 2, "review": 1, "care": 1}, "its own choice does not shrink its counts")
        self.assertEqual(model, {"opus": 1, "sonnet": 0})
        self.assertEqual([o["key"] for o in got["facets"]["work"] if o["on"]], ["review"])

    def test_a_value_the_night_has_is_offered_and_one_it_lacks_is_not(self):
        got = self.view(night(session("a", 0, 30, work="unknown", model="unknown")))
        self.assertIn("unknown", [o["key"] for o in got["facets"]["work"]])
        self.assertNotIn("running", [o["key"] for o in got["facets"]["result"]])

    def test_search_finds_a_task_by_its_id_step_or_note_in_any_case(self):
        self.assertEqual(self.ids(self.view(self.data(), {"q": "  api-7 "})), ["c"])
        data = self.data()
        data["sessions"][3]["note"] = "Rotated the Backup."
        self.assertEqual(self.ids(self.view(data, {"q": "backup"})), ["d"])
        self.assertEqual(self.ids(self.view(data, {"q": "nowhere"})), [])

    def test_one_task_can_be_shown_alone(self):
        self.assertEqual(self.ids(self.view(self.data(), {"story": "WEB-41"})), ["a", "b"])

    def test_the_hours_keep_the_sessions_that_ran_inside_them(self):
        got = self.view(self.data(), {"a": 120, "b": 240})
        self.assertEqual(self.ids(got), ["b", "c"])
        self.assertTrue(got["filtered"])

    def test_a_session_the_hours_cut_counts_its_share_by_time(self):
        got = self.view(self.data(), {"a": 30, "b": 90})      # the second half of "a" only
        (a,) = got["sessions"]
        self.assertEqual((a["cost"], a["tools"], a["minutes"]), (3.0, 30, 30))
        self.assertEqual(a["peak"], 90, "the highest context inside the hours, not the one before them")
        self.assertEqual(got["over"], 0)
        self.assertEqual(got["cost"], 3.0)
        self.assertEqual(got["busy"], 30)
        self.assertEqual(got["rings"]["working"], 0.5, "30 of the 60 chosen minutes")
        self.assertAlmostEqual(got["costLine"][-1], 3.0)
        self.assertEqual(a["ran"], 60, "what is said of the session stays as it was")
        self.assertIn("counts its share by time", got["subLine"])

    def test_a_cut_session_with_no_context_reading_inside_says_none_not_a_guess(self):
        (a,) = self.view(self.data(), {"a": 55, "b": 90})["sessions"]
        self.assertIsNone(a["peak"])
        self.assertEqual(self.call("barOf", a, "ctx"), {"kind": "none", "value": None})

    def test_a_session_of_under_a_minute_does_not_vanish(self):
        data = night(session("z", 0, 0))
        self.assertEqual(self.ids(self.view(data)), ["z"])
        self.assertEqual(self.ids(self.view(data, {"a": 0, "b": 60})), ["z"])
        self.assertEqual(self.ids(self.view(data, {"a": 60, "b": 120})), [])

    def test_the_chart_keeps_the_filtered_out_sessions_of_the_hours_to_fade_them(self):
        got = self.view(self.data(), {"work": ["review"], "a": 0, "b": 240})
        self.assertEqual([(s["id"], s["hit"]) for s in got["bars"]], [("a", False), ("b", True), ("c", False)])


class Pauses(Page):
    """FIN-1: while the autopilot waits for the usage limit nobody works, though its session stays open."""
    PAUSE = {"start": 30, "end": 270}

    def data(self, **more):
        a = {**session("a", 0, 300, cost=6.0, tools=60, context=[[10, 90000], [280, 150000]]), "paused": 240}
        return night(a, session("b", 310, 340, story="WEB-42", cost=1.0), limits=[self.PAUSE], **more)

    def view(self, data, chosen=None):
        return self.call("view", data, chosen or {})

    def test_the_pause_is_not_counted_as_work(self):
        got = self.view(self.data())
        self.assertEqual((got["busy"], got["paused"]), (90, 240))
        self.assertAlmostEqual(got["rings"]["working"], 90 / 840)
        self.assertTrue(got["subLine"].startswith("2 sessions, 1h 30m of work, 4h paused for the usage limit."), got["subLine"])

    def test_a_session_says_what_it_worked_and_what_it_waited(self):
        a = self.view(self.data())["sessions"][0]
        self.assertEqual((a["ran"], a["paused"], a["worked"]), (300, 240, 60))
        self.assertEqual(self.call("ranFor", a), "5h, 4h of it paused")
        self.assertEqual(self.call("ranFor", self.view(self.data())["sessions"][1]), "30m")

    def test_a_night_without_a_pause_says_nothing_of_one(self):
        got = self.view(night(session("a", 0, 30)))
        self.assertEqual(got["paused"], 0)
        self.assertNotIn("paused", got["subLine"])

    def test_the_cost_stands_still_while_nothing_runs(self):
        got = self.view(self.data())
        # slots are an hour apart: 60, 120, 180 and 240 lie in the pause, 300 is the end of the session
        self.assertEqual([round(c, 6) for c in got["costLine"][:7]], [0, 3, 3, 3, 3, 6, 7])

    def test_hours_inside_the_pause_hold_no_cost_and_no_work(self):
        got = self.view(self.data(), {"a": 60, "b": 180})
        self.assertEqual((got["busy"], got["paused"], got["cost"], got["rings"]["working"]), (0, 120, 0, 0))

    def test_hours_that_cut_only_the_pause_hold_the_whole_cost(self):
        (a,) = self.view(self.data(), {"a": 0, "b": 305})["sessions"]
        self.assertEqual((a["cost"], a["part"]), (6.0, False))
        (a,) = self.view(self.data(), {"a": 100, "b": 305})["sessions"]
        self.assertEqual((a["cost"], a["part"], a["minutes"]), (3.0, True, 30))

    def test_a_session_that_only_waited_costs_where_it_began(self):
        data = night({**session("a", 40, 200, cost=0.5), "paused": 160}, limits=[self.PAUSE])
        self.assertEqual((self.view(data)["cost"], self.view(data)["busy"], self.view(data)["costLine"][-1]), (0.5, 0, 0.5))
        self.assertEqual(self.view(data, {"a": 0, "b": 60})["cost"], 0.5)
        self.assertEqual(self.view(data, {"a": 60, "b": 180})["cost"], 0)

    def test_a_filter_counts_only_the_pause_of_the_sessions_in_view(self):
        self.assertIn("30m of work, filtered", self.view(self.data(), {"story": "WEB-42"})["subLine"])
        self.assertIn("1h of work, 4h paused for the usage limit, filtered", self.view(self.data(), {"story": "WEB-41"})["subLine"])

    def test_a_pause_between_two_sessions_counts_too(self):
        got = self.view(night(session("a", 0, 30), session("b", 270, 300), limits=[self.PAUSE]))
        self.assertEqual((got["busy"], got["paused"]), (60, 240))


class Around(Page):
    """FIN-1: titles, what went out, and what still waits for the owner (ui/around.py), beside the night's own log."""
    OPEN = {"words": 1, "checks": 9, "recent": 21, "due": {"count": 3, "by": "2027-03-13"}}

    def data(self, *states, open=OPEN, commits=113, ends=None, sessions=None, done=True, finished=True, **more):
        """One finished task for each (push, live)."""
        ids = [f"WEB-{41 + i}" for i in range(len(states))]
        runs = sessions or [{**session(f"s{i}", i * 40, i * 40 + 30, story=ident, finished=finished), "ends": ends} for i, ident in enumerate(ids)]
        tasks = {i: {"title": f"The title of {i}", "done": done, "tests": "run", "push": push, "live": live} for i, (push, live) in zip(ids, states)}
        return {**night(*runs, **more), "tonight": "2027-03-10", "around": {"tasks": tasks, "commits": commits, "open": open}}

    def view(self, data, chosen=None):
        return self.call("view", data, chosen or {})

    def out(self, *states, **more):
        return self.view(self.data(*states, **more))["out"]

    def test_nothing_is_said_of_all_this_while_it_is_not_known(self):
        got = self.view(night(session("a", 0, 30, finished=True)))
        self.assertEqual((got["out"], got["still"], got["titles"]), (None, None, {}))
        self.assertEqual(got["headline"], "One task finished. Nothing new needs you.")

    def test_a_task_has_its_title(self):
        self.assertEqual(self.view(self.data(("waits", "waits")))["titles"], {"WEB-41": "The title of WEB-41"})

    def test_a_title_that_says_only_the_name_is_none(self):
        data = self.data(("waits", "waits"))
        data["around"]["tasks"]["WEB-41"]["title"] = "WEB-41"
        self.assertEqual(self.view(data)["titles"], {})

    def test_a_task_the_plan_does_not_hold_has_its_name_and_nothing_is_said_of_how_far_it_is(self):
        data = self.data(("waits", "waits"), sessions=[session("a", 0, 30, story="WEB-41", finished=True), session("b", 40, 70, story="SCR-9", finished=False)])
        data["around"]["names"] = {"SCR-9": "The way in"}
        got = self.view(data)
        self.assertEqual((got["titles"], got["reach"]), ({"WEB-41": "The title of WEB-41", "SCR-9": "The way in"}, {"WEB-41": "Not out yet"}))

    def test_finished_is_not_out(self):
        w, p = ("waits", "waits"), ("pushed", "waits")
        self.assertEqual(self.out(w, w, w), "None of the three is in the live app yet. 113 commits wait.")
        self.assertEqual(self.out(w, w, commits=1), "Neither of the two is in the live app yet. 1 commit waits.")
        self.assertEqual(self.out(w, commits=None), "It is not in the live app yet.")
        self.assertEqual(self.out(w, p, ("part", "waits")), "Two of the three are not in the live app yet. 113 commits wait.")
        self.assertEqual(self.out(p, p, p), "All three went out.")
        self.assertEqual(self.out(p, ("pushed", "seen")), "Both went out.")
        self.assertEqual(self.out(p), "It went out.")

    def test_what_never_runs_in_the_live_app_is_not_missed_there(self):
        self.assertIsNone(self.out(("waits", "unneeded")))
        self.assertEqual(self.out(("waits", "unneeded"), ("waits", "waits"), ("branch", "waits")), "Two of the three are not in the live app yet. 113 commits wait.")
        self.assertIsNone(self.out(("pushed", "unneeded"), ("pushed", "waits")), "the whole is not known to be out")
        self.assertIsNone(self.out(("nothing", "unknown")))

    def test_each_task_says_how_far_out_it_is(self):
        got = self.view(self.data(("waits", "waits"), ("pushed", "waits"), ("pushed", "seen"), ("pushed", "failed"), ("nothing", "unknown"), (None, None), ("pushed", "repaired")))["reach"]
        self.assertEqual(got, {"WEB-47": "Repaired since", "WEB-41": "Not out yet", "WEB-42": "Out", "WEB-43": "Seen live", "WEB-44": "Live check failed"})

    def test_a_task_not_finished_that_night_never_reads_out_as_if_it_had_been(self):
        reach = lambda *states, **more: list(self.view(self.data(*states, finished=False, **more))["reach"].values())  # noqa: E731
        self.assertEqual(reach(("pushed", "waits"), ("pushed", "seen"), ("pushed", "failed"), ("pushed", "repaired"), ("waits", "waits"), ("nothing", "unknown")),
                         ["Finished since, out", "Finished since, seen live", "Finished since, live check failed", "Finished and repaired since", "Finished since, not out yet", "Finished since"])
        self.assertEqual(reach(("pushed", "waits"), ("part", "waits"), ("waits", "waits"), (None, None), done=False),
                         ["Not finished yet, part of it is out", "Not finished yet, part of it is out", "Not finished yet", "Not finished yet"])

    def test_what_still_waits_is_counted_and_the_headline_does_not_say_nothing(self):
        got = self.view(self.data(("waits", "waits")))
        self.assertEqual(got["still"], {"plan": "1 task waits for your word, 9 live checks need you", "recent": "21 recent questions", "tasks": 10})
        self.assertEqual(got["headline"], "One task finished. One task waits for your word, three live checks are due by Saturday.")
        say = lambda **o: self.view(self.data(("waits", "waits"), open={**self.OPEN, **o}))["headline"].split(". ")[1]  # noqa: E731
        self.assertEqual(say(checks=0, due=None), "One task waits for your word.")
        self.assertEqual(say(words=2, due=None), "Two tasks wait for your word.")
        self.assertEqual(say(words=0, due={"count": 1, "by": "2027-03-11"}), "One live check is due today.")
        self.assertEqual(say(words=0, due={"count": 2, "by": "2027-03-12"}), "Two live checks are due by tomorrow.")
        self.assertEqual(say(words=0, due={"count": 2, "by": "2027-03-18"}), "Two live checks are due by next Thursday.")
        self.assertEqual(say(words=0, due={"count": 1, "by": "2027-03-08"}), "One live check is past its day.")
        self.assertEqual(say(words=0, due=None), "Nothing is due in the next seven days.")
        self.assertEqual(say(words=0, checks=0), "Nothing new needs you.")

    def test_a_new_question_comes_before_what_was_open_already(self):
        got = self.view(self.data(("waits", "waits"), needs=[ASK]))
        self.assertEqual(got["headline"], "One task finished. One new question waits for you.")

    def test_an_earlier_night_speaks_of_itself_only(self):
        got = self.view({**self.data(("waits", "waits")), "tonight": "2027-03-14"})
        self.assertEqual(got["headline"], "One task finished. It left no question open.")
        self.assertIsNotNone(got["still"])

    def test_a_task_that_the_plan_has_open_is_not_finished_whatever_its_session_did(self):
        data = self.data(("pushed", "waits"), ("pushed", "waits"))
        data["around"]["tasks"]["WEB-42"]["done"] = False            # its session did another job, and ended well
        got = self.view(data)
        self.assertEqual((got["done"], got["notDone"], got["finished"], got["tasks"]), (["WEB-41"], ["WEB-42"], 1, 2))
        self.assertEqual(got["headline"].split(". ")[0], "One task finished")
        self.assertEqual(got["reach"], {"WEB-41": "Out", "WEB-42": "Not finished yet, part of it is out"})
        self.assertEqual(got["out"], "It went out.")

    def test_a_question_of_an_earlier_night_does_not_wait_as_if_it_were_new(self):
        asks = [ASK, ("WEB-45", "2027-03-10T21:00:00Z", "Say yes or no.")]
        say = lambda needs, **more: self.view({**night(*more.get("runs", [session("a", 0, 30, finished=True)]), needs=needs), "tonight": "2027-03-14"})["headline"]  # noqa: E731
        self.assertEqual(say(asks), "One task finished. Two questions have no answer on record.")
        self.assertEqual(say(asks[:1]), "One task finished. One question has no answer on record.")
        self.assertEqual(say(asks, runs=[session("a", 0, 30, result="failed")]), "No task finished. One session failed and two questions have no answer on record.")

    def test_no_line_for_what_is_not_there(self):
        self.assertIsNone(self.view(self.data(("waits", "waits"), open={"words": 0, "checks": 0, "recent": 0}))["still"])
        self.assertEqual(self.view(self.data(("waits", "waits"), open={"words": 0, "checks": 0, "recent": 1}))["still"], {"plan": None, "recent": "1 recent question", "tasks": 0})

    def test_a_condition_that_was_met_is_dropped(self):
        words = "accepted if tonight's full suite passes"
        ends = lambda *state, **more: self.view(self.data(state, ends=more.get("ends", words)))["all"][0]["ends"]  # noqa: E731
        self.assertEqual(ends("pushed", "waits"), "accepted")
        self.assertEqual(ends("waits", "waits"), words, "the suite before the push is still to run")
        self.assertEqual(ends("pushed", "waits", ends="built and checked, full suite running"), "built and checked")
        self.assertEqual(ends("pushed", "waits", ends="built, waits for its review"), "built, waits for its review")
        self.assertEqual(ends("pushed", "waits", ends="accepted if the owner agrees"), "accepted if the owner agrees")


class EdgesOfTheFilter(Page):
    """Found by the second check of slice 3."""
    def view(self, data, chosen=None):
        return self.call("view", data, chosen or {})

    def test_a_night_with_no_session_never_asks_to_loosen_a_filter(self):
        # the filter stayed on from another night, and the bar is not shown on an empty one
        got = self.view(night(), {"work": ["build"]})
        self.assertEqual(got["headline"], "Nothing ran this night. Nothing new needs you.")
        self.assertIn("No session between 18:00 and 08:00.", got["subLine"])

    def test_a_cut_session_says_its_share_of_the_cost_and_the_whole(self):
        data = night(session("a", 0, 60, cost=8.0))
        (cut,) = self.view(data, {"a": 0, "b": 60})["sessions"]
        (whole,) = self.view(data)["sessions"]
        self.assertEqual(self.call("costText", cut), "$8.00", "the hours hold all of it")
        (cut,) = self.view(data, {"a": 30, "b": 90})["sessions"]
        self.assertEqual(self.call("costText", cut), "$4.00 of $8.00")
        self.assertEqual(self.call("costText", whole), "$8.00")
        (none,) = self.view(night(session("a", 0, 60, cost=None)))["sessions"]
        self.assertIsNone(self.call("costText", none))

    def test_the_two_ends_of_the_hours_stay_an_hour_apart_and_inside_the_night(self):
        move = lambda a, b, which, to: self.call("hours", {"a": a, "b": b}, which, to, 840)
        self.assertEqual(move(0, None, "a", 300), {"a": 300, "b": None})
        self.assertEqual(move(0, None, "a", 840), {"a": 780, "b": None})
        self.assertEqual(move(300, 400, "a", 390), {"a": 340, "b": 400})
        self.assertEqual(move(300, 400, "b", 0), {"a": 300, "b": 360})
        self.assertEqual(move(0, 400, "b", 840), {"a": 0, "b": None}, "the end of the night is 'no end chosen'")

    def test_a_running_session_the_hours_cut_still_has_no_cost(self):
        data = night(session("a", 0, None, result="running", cost=None), now="2027-03-10T14:30:00Z")
        got = self.view(data, {"a": 60, "b": 180})
        self.assertEqual((got["running"], got["cost"], got["uncosted"]), (1, 0, 0))

    def test_a_session_that_ran_past_eight_counts_all_of_it_unless_the_hours_cut_it(self):
        data = night(session("a", 780, 900, cost=4.0))
        self.assertEqual(self.view(data, {"a": 700})["cost"], 4.0)
        self.assertEqual(self.view(data, {"a": 810})["cost"], 2.0, "half of its hour inside the night")

    def test_the_edges_of_the_hours(self):
        data = night(session("ends", 0, 60), session("instant", 120, 120))
        self.assertEqual([s["id"] for s in self.view(data, {"a": 60, "b": 120})["sessions"]], [],
                         "one that ends as the hours begin, and one at the moment they end")

    def test_the_filter_counts_follow_the_hours(self):
        data = night(session("a", 0, 30), session("b", 300, 330, work="review"))
        work = {o["key"]: o["count"] for o in self.view(data, {"a": 240})["facets"]["work"]}
        self.assertEqual((work["build"], work["review"]), (0, 1))

    def test_the_context_line_shows_only_what_was_read_inside_the_hours(self):
        data = night(session("a", 0, 120, peak=190000, context=[[55, 190000], [65, 80000]]))
        self.assertEqual(max(self.view(data, {"a": 60, "b": 120})["contextLine"]), 80)


class Stepping(Page):
    def v(self, chosen=None):
        data = night(session("a", 0, 30), session("b", 40, 70, work="review"), session("c", 80, 90))
        return self.call("view", data, chosen or {})

    def test_the_arrows_go_to_the_session_before_and_after_and_round_the_ends(self):
        v = self.v()
        self.assertEqual(self.call("step", v, "b", 1), "c")
        self.assertEqual(self.call("step", v, "b", -1), "a")
        self.assertEqual(self.call("step", v, "c", 1), "a")
        self.assertEqual(self.call("step", v, "a", -1), "c")

    def test_from_a_session_the_filter_leaves_out_they_go_to_the_nearest_in_view(self):
        v = self.v({"work": ["build"]})
        self.assertEqual(self.call("step", v, "b", 1), "c")
        self.assertEqual(self.call("step", v, "b", -1), "a")


class Nights(Page):
    def test_tonight_is_one_step_from_an_earlier_night_even_before_it_has_a_session(self):
        data = night(session("a", 0, 30))
        data.update(tonight="2027-03-12", earlier="2027-03-08", later=None)
        got = self.view(data)
        self.assertEqual((got["earlier"], got["later"]), ("2027-03-08", "2027-03-12"))

    def test_there_is_no_later_night_than_tonight(self):
        data = night(session("a", 0, 30))
        data.update(tonight="2027-03-10", earlier=None, later=None)
        self.assertEqual((self.view(data)["earlier"], self.view(data)["later"]), (None, None))


if __name__ == "__main__":
    unittest.main()
