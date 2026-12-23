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
