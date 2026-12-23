"""What the Trends page says and adds up (SCR-5): ui/web/trendlogic.js, run in node. Invented figures only."""
from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from datetime import date, timedelta
from pathlib import Path

LOGIC = Path(__file__).resolve().parents[1] / "ui" / "web" / "trendlogic.js"
RUN = ("const L = require(process.argv[1]);"
       "const [name, ...args] = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
       "const got = L[name](...args); process.stdout.write(JSON.stringify(got === undefined ? null : got))")
M = 1_000_000
# Mondays; "now" is Wednesday 31 March 2027, so the week of the 29th is still going
WEEKS = ["2027-03-08", "2027-03-15", "2027-03-22", "2027-03-29"]


def ses(ident, week, story="WEB-1", tokens=10 * M, n=0, **more):
    """A session of a week, by its place in WEEKS; `n`: hours after Monday 10:30 IST."""
    day = date.fromisoformat(WEEKS[week]) if isinstance(week, int) else date.fromisoformat(week)
    return {"id": ident, "kind": "phase", "start": f"{day + timedelta(days=n // 24)}T{5 + n % 18:02}:00:00Z", "end": None, "model": "opus", "story": story,
            "step": "build", "work": "build", "result": "done", "finished": True, "to_opus": False, "shared": None, "tokens": tokens, "text": "Did it.", **more}


def log(sessions, now="2027-03-31T04:00:00Z", read="2027-03-31T03:50:00Z"):
    return {"now": now, "collected_at": read, "sessions": sorted(sessions, key=lambda s: s["start"], reverse=True)}


def tasks(week, sizes, kind="WEB", at=0):
    return [ses(f"{kind}{week}-{i}", week, f"{kind}-{week * 100 + at + i}", size * M, n=i) for i, size in enumerate(sizes)]


CLEAR = log(tasks(0, [30, 31, 32]) + tasks(1, [33, 34, 35]) + tasks(2, [10, 11, 12]) + tasks(3, [13, 14, 15]))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Page(unittest.TestCase):
    def call(self, name, *args):
        run = subprocess.run(["node", "-e", RUN, str(LOGIC)], input=json.dumps([name, *args]), capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def view(self, data=CLEAR, chosen=None, week=None):
        return self.call("view", data, chosen, week)

    def compared(self, data, chosen=None):
        return {c["key"]: c for c in self.view(data, chosen)["compare"]}


class Tasks(Page):
    def week(self, sessions, i=-1, **more):
        return self.view(log(sessions), **more)["weeks"][i]

    def test_a_finished_task_takes_all_its_sessions_and_counts_in_the_week_it_finished(self):
        got = self.view(log([ses("a", 0, finished=False, result="handed", tokens=5 * M), ses("b", 1, work="review", tokens=2 * M), ses("c", 1, "WEB-2", finished=False)]))["weeks"]
        self.assertEqual([[(t["story"], t["tokens"], t["sessions"]) for t in w["tasks"]] for w in got], [[], [("WEB-1", 7 * M, 2)], [], []])

    def test_one_that_was_reopened_after_is_not_finished_and_one_finished_twice_counts_once_at_the_last(self):
        back = [ses("a", 0), ses("b", 1, work="review", result="back", finished=False)]
        self.assertEqual([len(w["tasks"]) for w in self.view(log(back))["weeks"]], [0, 0, 0, 0])
        for result in ("failed", "you", "handed"):
            self.assertEqual(self.week([ses("a", 3), ses("b", 3, n=1, result=result, finished=False)])["tasks"], [])
        self.assertEqual([len(w["tasks"]) for w in self.view(log([*back, ses("c", 2)]))["weeks"]], [0, 0, 1, 0])

    def test_upkeep_alone_is_no_task_to_compare_and_is_counted_apart(self):
        got = self.week([ses("a", 3, "WEB-1-W1", work="care"), ses("b", 3, "WEB-2"), ses("c", 3, "WEB-2", n=1, work="care", tokens=M)])
        self.assertEqual(([t["story"] for t in got["tasks"]], got["tasks"][0]["tokens"], got["upkeep"]), (["WEB-2"], 11 * M, 1))

    def test_typical_is_the_middle_one_and_the_average_adds_up_by_work(self):
        got = self.week([*tasks(3, [1, 2, 9, 20]), ses("r", 3, "WEB-300", 4 * M, n=9, work="review")])
        self.assertEqual((got["typical"], got["average"]), (7 * M, 9 * M))              # 2, 5, 9, 20
        self.assertEqual([(p["key"], p["tokens"]) for p in got["parts"]], [("build", 8 * M), ("review", 1 * M)])

    def test_a_task_with_a_session_whose_tokens_are_not_on_record_has_no_figure_and_is_said(self):
        got = self.week([ses("a", 3, tokens=None), ses("b", 3, n=1), ses("c", 3, "WEB-2", 4 * M)])
        self.assertEqual((len(got["tasks"]), got["typical"], got["unmeasured"]), (2, 4 * M, 1))
        self.assertIsNone(self.week([ses("a", 3, tokens=None)])["typical"])

    def test_work_on_a_task_beside_the_autopilot_counts_with_it_and_not_as_a_session_of_the_autopilot(self):
        beside = ses("c", 3, tokens=30 * M, kind="manual", work=None, result=None, finished=False)
        got = self.week([ses("a", 3, tokens=4 * M), beside])
        self.assertEqual((got["typical"], got["tasks"][0]["sessions"], got["sessions"]), (34 * M, 2, 1))
        self.assertEqual([(w["key"], w["tokens"]) for w in got["tasks"][0]["works"]], [("build", 4 * M), ("outside", 30 * M)])
        self.assertEqual(self.view(log([ses("a", 3, tokens=4 * M), beside]), {"work": ["build"]})["weeks"][-1]["typical"], 4 * M)

    def test_work_beside_it_on_several_tasks_at_once_leaves_them_without_a_figure(self):
        got = self.week([*tasks(3, [4, 6]), ses("c", 3, None, kind="manual", work=None, result=None, finished=False, shared=["WEB-300", "WEB-77"])])
        self.assertEqual((len(got["tasks"]), got["typical"], got["unmeasured"]), (2, 6 * M, 1))

    def test_what_is_in_no_figure_is_counted(self):
        got = self.view(log([*tasks(3, [4]), ses("n", 3, None), ses("t", 0, "WEB-2", tokens=None)]))
        self.assertEqual(got["missing"], {"n": 2, "of": 3})

    def test_chats_and_trials_are_not_here(self):
        got = self.week([ses("a", 3), ses("c", 3, None, kind="manual", work=None, result=None, finished=False), ses("t", 3, None, kind="bench", work=None, result=None, finished=False)])
        self.assertEqual(got["sessions"], 1)


class Weeks(Page):
    def test_a_week_begins_on_monday_of_the_owners_clock_and_an_empty_one_keeps_its_place(self):
        late, early = ses("a", 0), ses("b", 0, "WEB-2")
        late["start"], early["start"] = "2027-03-14T18:29:59Z", "2027-03-14T18:30:00Z"        # Sunday 23:59:59 and Monday 00:00 IST
        got = self.view(log([late, early]))["weeks"]
        self.assertEqual([(w["key"], w["sessions"], w["going"]) for w in got],
                         [("2027-03-08", 1, False), ("2027-03-15", 1, False), ("2027-03-22", 0, False), ("2027-03-29", 0, True)])

    def test_only_the_last_twelve_are_drawn_and_it_says_so(self):
        got = self.view(log([ses("a", "2026-11-02"), ses("b", 3, "WEB-2")]))
        self.assertEqual((len(got["weeks"]), got["weeks"][0]["key"], got["older"]), (12, "2027-01-11", 10))
        self.assertEqual(self.view()["older"], 0)

    def test_what_sent_back_failed_and_handed_over_are_shares_of(self):
        got = self.view(log([ses("a", 3), ses("b", 3, result="failed", finished=False), ses("c", 3, work="review"), ses("d", 3, work="review", result="back", finished=False),
                             ses("e", 3, work="review", result="handed", finished=False), ses("f", 3, result="handed", finished=False, to_opus=True), ses("g", 3, result="running", finished=False)]))["weeks"][-1]
        # a review handed over gave no verdict; a running session has no result yet
        self.assertEqual((got["sessions"], got["ended"], got["verdicts"], got["opus"]), (7, 6, 2, 1))
        self.assertEqual({k: (got[k]["n"], got[k]["of"], round(got[k]["share"], 3)) for k in ("back", "failed", "handed")}, {"back": (1, 2, .5), "failed": (1, 6, .167), "handed": (2, 6, .333)})

    def test_a_share_of_nothing_is_no_share(self):
        got = self.view()["weeks"][0]
        self.assertEqual((got["back"]["of"], got["back"]["share"]), (0, None))


class Compare(Page):
    def test_this_week_and_last_against_the_two_before(self):
        got = self.compared(CLEAR)
        self.assertEqual((got["tokens"]["before"], got["tokens"]["now"], got["tokens"]["change"], round(got["tokens"]["by"], 3)), (32.5 * M, 12.5 * M, "less", -.615))
        self.assertEqual((got["finished"]["before"], got["finished"]["now"]), (6, 6))
        self.assertEqual(self.view()["spans"], ["8 to 21 March", "22 March to today"])

    def test_a_change_that_chance_could_make_is_not_called_one(self):
        self.assertEqual(self.compared(log(tasks(0, [10, 30, 50, 70]) + tasks(1, [20]) + tasks(2, [9, 29, 49, 60]) + tasks(3, [18])))["tokens"]["change"], "same")

    def test_the_rank_test_is_the_textbook_one(self):
        # 6 against 6, wholly apart: U = 0, z = -18 / sqrt(39)
        self.assertAlmostEqual(self.call("rank", [1, 2, 3, 4, 5, 6], [7, 8, 9, 10, 11, 12]), -2.882, places=3)
        self.assertEqual(self.call("rank", [1, 1], [1, 1]), 0)
        # Fisher's tea: 3 of 4 against 1 of 4, both sides
        self.assertAlmostEqual(self.call("fisher", 3, 4, 1, 4), .4857, places=4)
        self.assertAlmostEqual(self.call("fisher", 10, 20, 0, 20), .000436, places=6)

    def test_fewer_than_five_on_a_side_is_too_few_to_tell(self):
        self.assertEqual(self.compared(log(tasks(0, [30, 31, 32, 33, 34]) + tasks(3, [1, 2, 3, 4])))["tokens"]["change"], "few")
        got = self.compared(log([ses("a", 0, work="review", result="back", finished=False), ses("b", 3, work="review")]))
        self.assertEqual((got["back"]["change"], got["back"]["before"], got["back"]["now"]), ("few", 1, 0))

    def test_shares_are_compared_by_their_counts(self):
        some = lambda week, failed: [ses(f"{week}-{i}", week, f"WEB-{week}{i}", n=i, **({"result": "failed", "finished": False} if i < failed else {})) for i in range(20)]
        got = self.compared(log(some(0, 10) + some(3, 0)))
        self.assertEqual((got["failed"]["change"], got["handed"]["change"]), ("less", "same"))
        self.assertEqual(self.compared(log(some(0, 1) + some(3, 0)))["failed"]["change"], "same")

    def test_with_no_weeks_before_there_is_nothing_to_compare(self):
        got = self.view(log(tasks(2, [10] * 6)))
        self.assertEqual(got["compare"][0]["change"], "none")
        self.assertEqual(got["headline"], "A finished task takes 10.0M tokens. It is too early to compare.")


class Head(Page):
    def test_a_clear_change_is_said_with_its_size_and_whether_the_same_kind_shows_it(self):
        self.assertEqual(self.view()["headline"], "A finished task takes 12.5M tokens, 62% less than in the two weeks before. WEB tasks alone show it too.")

    def test_a_change_that_only_another_mix_of_work_made_is_said(self):
        """Large tasks of one kind in the weeks before, none now: the fall is theirs, not that of like against like."""
        data = log(tasks(0, [60, 61, 62, 63, 64, 65] * 2, "MAP") + tasks(1, [18, 22, 26, 20, 24]) + tasks(2, [19, 23, 25, 21]) + tasks(3, [20, 24]))
        got = self.view(data)
        self.assertEqual(got["headline"], "Not clearly better. A finished task takes 22.0M tokens, against 61.0M before, but without 12 MAP tasks there is no clear change.")
        self.assertEqual((got["fair"]["left"], got["fair"]["names"], got["fair"]["tokens"]["before"], got["fair"]["tokens"]["change"]), (12, ["MAP"], 22 * M, "same"))

    def test_a_change_that_stays_without_them_is_said_so(self):
        got = self.view(log(tasks(0, [60, 61, 62, 63, 64], "MAP") + tasks(1, [40, 41, 42, 43, 44, 45]) + tasks(3, [10, 11, 12, 13, 14, 15])))
        self.assertEqual(got["headline"], "A finished task takes 12.5M tokens, 72% less than in the two weeks before, also with 5 MAP tasks left out.")

    def test_a_largest_kind_that_does_not_show_it_comes_before_the_figure(self):
        # API has two in the last weeks, so it is no kind of one side only; WEB, the largest in both, stays as it was
        got = self.view(log(tasks(0, [60, 61, 62, 63, 64, 65] * 2, "API") + tasks(1, [18, 22, 26, 20, 24]) + tasks(2, [19, 23, 25, 21]) + tasks(3, [20, 24]) + tasks(3, [21, 22], "API", 50)))
        self.assertEqual(got["headline"], "Not clearly better. A finished task takes 21.5M tokens, against 61.0M before, but WEB tasks alone show no clear change.")
        self.assertEqual((got["doubt"], self.view()["doubt"]), (True, False))

    def test_a_dearer_one_is_not_clearly_worse_either(self):
        got = self.view(log(tasks(1, [18, 22, 26, 20, 24]) + tasks(3, [19, 23, 25, 21, 20]) + tasks(2, [60, 61, 62, 63, 64, 65] * 2, "MAP")))
        self.assertTrue(got["headline"].startswith("Not clearly worse. A finished task takes"), got["headline"])

    def test_no_kind_with_enough_tasks_in_both_is_said_too(self):
        got = self.view(log(tasks(0, [60, 61, 62, 63, 64, 65], "MAP") + tasks(3, [18, 19, 20, 21, 22, 23])))
        self.assertEqual(got["headline"], "Not clearly better. A finished task takes 20.5M tokens, against 62.5M before, but without 6 MAP and 6 WEB tasks too few are left to compare.")

    def test_no_clear_change_too_few_and_more_are_said(self):
        self.assertEqual(self.view(log(tasks(0, [10, 30, 50, 70, 20]) + tasks(3, [9, 29, 49, 60, 18])))["headline"], "A finished task takes 29.0M tokens. That is no clear change from the two weeks before.")
        self.assertEqual(self.view(log(tasks(0, [30] * 6) + tasks(3, [10])))["headline"], "A finished task takes 10.0M tokens. One finished task is too few to compare.")
        self.assertEqual(self.view(log(tasks(0, [30]) + tasks(3, [10] * 6)))["headline"], "A finished task takes 10.0M tokens. Too few finished in the two weeks before to compare.")
        self.assertTrue(self.view(log(tasks(0, [10, 11, 12, 13, 14, 15]) + tasks(3, [30, 31, 32, 33, 34, 35])))["headline"].startswith("A finished task takes 32.5M tokens, 160% more than"))

    def test_one_kind_of_task_chosen_is_named(self):
        self.assertEqual(self.view(chosen={"q": "WEB-"})["headline"], "A finished WEB task takes 12.5M tokens, 62% less than in the two weeks before.")
        self.assertTrue(self.view(chosen={"q": "WEB-", "work": ["build"]})["headline"].startswith("The part of a finished task that matches is 12.5M"))
        self.assertTrue(self.view(chosen={"model": ["opus"]})["headline"].startswith("Opus’s part of a finished task is 12.5M tokens, 62% less than"))

    def test_nothing_is_said_as_nothing(self):
        self.assertEqual(self.view(log([]))["headline"], "The log holds no session of the autopilot yet.")
        self.assertEqual(self.view(log(tasks(0, [10])))["headline"], "No task has finished since 22 March.")
        self.assertEqual(self.view(chosen={"q": "zzz"})["headline"], "Nothing matches. Loosen a filter to see the weeks again.")

    def test_the_line_under_it_says_what_was_counted(self):
        self.assertEqual(self.view()["subLine"], "12 finished tasks and 12 sessions of the autopilot since 8 March. Log read Wed 09:20.")

    def test_a_log_not_read_for_an_hour_is_said(self):
        self.assertIsNone(self.view()["behind"])
        self.assertEqual(self.view({**CLEAR, "now": "2027-03-31T04:51:00Z"})["behind"], "2027-03-31T03:50:00Z")


class Kinds(Page):
    def test_a_kind_is_the_first_word_of_the_name_and_the_small_ones_are_left_out(self):
        got = self.view(log(tasks(0, [30, 40, 50]) + tasks(3, [10, 20]) + tasks(1, [5] * 4, "API") + [ses("p", 3, "PORT-UI-2"), ses("n", 3, "a job with no name")]))
        self.assertEqual([(k["key"], k["n"], k["weeks"]) for k in got["kinds"]], [("WEB", 5, [40 * M, None, None, 15 * M])])
        self.assertEqual(got["otherKinds"], 6)

    def test_a_kind_that_is_chosen_leaves_the_others_beside_it(self):
        data = log([*CLEAR["sessions"], *tasks(3, [1] * 6, "API")])
        self.assertEqual([k["key"] for k in self.view(data, {"q": "API-"})["kinds"]], ["WEB", "API"])
        self.assertEqual([k["key"] for k in self.view(data, {"q": "api-3"})["kinds"]], ["API"])

    def test_each_kind_is_compared_like_the_whole(self):
        got = self.view()["kinds"][0]
        self.assertEqual((got["before"], got["now"], got["change"]), (32.5 * M, 12.5 * M, "less"))


class Filters(Page):
    DATA = log([ses("a", 3, tokens=8 * M, finished=False, result="handed"), ses("b", 3, n=1, work="review", model="sonnet", tokens=2 * M), ses("c", 3, "API-9", n=2, tokens=4 * M)])

    def test_a_work_or_a_model_takes_only_those_sessions_of_each_finished_task(self):
        got = self.view(self.DATA, {"work": ["review"]})["weeks"][-1]
        self.assertEqual([(t["story"], t["tokens"], t["sessions"]) for t in got["tasks"]], [("WEB-1", 2 * M, 1)])       # still judged finished on all of them
        self.assertEqual({t["story"]: t["tokens"] for t in self.view(self.DATA, {"model": ["opus"]})["weeks"][-1]["tasks"]}, {"WEB-1": 8 * M, "API-9": 4 * M})
        self.assertEqual(got["sessions"], 1)

    def test_the_search_is_in_the_name_of_the_task(self):
        got = self.view(self.DATA, {"q": " api "})
        self.assertEqual(([t["story"] for t in got["weeks"][-1]["tasks"]], got["weeks"][-1]["sessions"], got["filtered"]), (["API-9"], 1, True))
        self.assertEqual(self.view(self.DATA, {"story": "WEB-1"})["weeks"][-1]["sessions"], 2)

    def test_a_choice_of_another_page_is_neither_offered_nor_applied(self):
        got = self.view(self.DATA, {"kind": ["manual"], "result": ["failed"], "when": ["d1"], "account": ["b"], "size": ["x"]})
        self.assertEqual((sorted(got["facets"]), got["filtered"], got["weeks"][-1]["sessions"]), (["model", "work"], False, 3))

    def test_the_menus_count_sessions_under_the_other_filters(self):
        got = self.view(self.DATA, {"work": ["build"]})["facets"]
        self.assertEqual([(o["key"], o["count"], o["on"]) for o in got["work"]], [("build", 2, True), ("review", 1, False)])
        self.assertEqual([(o["key"], o["count"]) for o in got["model"]], [("opus", 2), ("sonnet", 0)])

    def test_the_headline_says_it_speaks_of_a_part(self):
        self.assertEqual(self.view(self.DATA, {"work": ["review"]})["headline"], "The review part of a finished task is 2.0M tokens. It is too early to compare.")


class OneWeek(Page):
    DATA = log([*tasks(1, [30, 10, 20]), ses("f", 1, "WEB-7", result="failed", finished=False, n=5), ses("h", 1, "WEB-8", result="handed", finished=False, n=6), ses("z", 3)])

    def test_it_names_its_tasks_largest_first_and_what_went_wrong(self):
        got = self.view(self.DATA, week="2027-03-15")
        self.assertEqual([t["tokens"] // M for t in got["week"]["tasks"]], [30, 20, 10])
        self.assertEqual({k: [s["id"] for s in got["week"]["lists"][k]] for k in ("back", "failed", "handed")}, {"back": [], "failed": ["f"], "handed": ["h"]})
        self.assertEqual(got["headline"], "3 tasks finished in the week of 15 March, a typical one with 20.0M tokens. One session failed.")

    def test_the_arrows_go_to_the_weeks_that_have_a_session(self):
        got = self.view(self.DATA, week="2027-03-15")
        self.assertEqual((got["earlier"], got["later"]), (None, "2027-03-29"))
        self.assertEqual((self.view(self.DATA)["earlier"], self.view(self.DATA, week="2027-03-29")["later"]), ("2027-03-29", None))

    def test_the_week_that_is_going_says_so_far_and_an_empty_one_says_nothing_ran(self):
        self.assertEqual(self.view(self.DATA, week="2027-03-29")["headline"], "One task finished this week so far, with 10.0M tokens.")
        self.assertEqual(self.view(self.DATA, week="2027-03-22")["headline"], "No session ran in the week of 22 March.")
        self.assertEqual(self.view(self.DATA, week="2027-03-15", chosen={"q": "zzz"})["headline"], "Nothing matches. Loosen a filter to see the week again.")

    def test_a_filter_is_named_in_the_weeks_headline(self):
        self.assertTrue(self.view(self.DATA, {"q": "WEB-"}, "2027-03-15")["headline"].startswith("3 WEB tasks finished in the week"))
        self.assertTrue(self.view(self.DATA, {"work": ["build"]}, "2027-03-15")["headline"].startswith("3 matching tasks finished in the week"))

    def test_any_day_leads_to_its_week(self):
        self.assertEqual(self.view(self.DATA, week="2027-03-18")["week"]["key"], "2027-03-15")


if __name__ == "__main__":
    unittest.main()
