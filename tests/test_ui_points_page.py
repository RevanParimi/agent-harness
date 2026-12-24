"""What the Story points page says and adds up (SCR-11): ui/web/pointlogic.js, run in node. Invented figures only."""
from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

LOGIC = Path(__file__).resolve().parents[1] / "ui" / "web" / "pointlogic.js"
RUN = ("const L = require(process.argv[1]);"
       "const [name, ...args] = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
       "const got = L[name](...args); process.stdout.write(JSON.stringify(got === undefined ? null : got))")
M = 1_000_000


def story(ident, given, size, hours=1.0, jobs=None, **more):
    jobs = jobs or {"build": size * .6, "check": size * .4}
    return {"id": ident, "title": f"The work of {ident}", "points": given, "now": None, "first": "2027-03-01T04:00:00Z", "at": "2027-03-08T04:00:00Z", "model": "opus",
            "lane": "light", "sessions": 2, "tokens": size * M, "units": size / 20, "hours": hours, "waiting": None,
            "jobs": {k: {"tokens": v * M, "hours": (hours or 0) / 2} for k, v in jobs.items()}, "rated": None, **more}


def some(given, sizes, kind="WEB", **more):
    return [story(f"{kind}-{given}{i}", given, size, **more) for i, size in enumerate(sizes)]


def data(stories, **more):
    return {"now": "2027-03-11T04:00:00Z", "filled_at": "2027-03-11T03:30:00Z", "collected_at": "2027-03-11T03:00:00Z", "left": {"late": 0, "none": 0, "steps": 0},
            "foretell": {"tokens": None, "hours": None}, "stories": stories, **more}


ONES, TWOS = some(1, [8, 9, 10, 11, 12, 13]), some(2, [20, 25, 30, 35, 40, 45])
THREES, FIVES = some(3, [21, 26, 31, 36, 41, 90]), some(5, [22, 27, 32, 37, 42, 47])
FLAT = data([*ONES, *TWOS, *THREES, *FIVES])            # one point is small; the rest took alike


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Page(unittest.TestCase):
    def call(self, name, *args):
        run = subprocess.run(["node", "-e", RUN, str(LOGIC)], input=json.dumps([name, *args]), capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def view(self, got=FLAT, chosen=None, what="tokens"):
        return self.call("view", got, chosen, what)


class Sizes(Page):
    def test_a_size_has_its_middle_its_middle_half_and_every_story(self):
        row = self.view()["rows"][1]
        self.assertEqual({k: row[k] for k in ("points", "n", "typical", "low", "high", "few")},
                         {"points": 2, "n": 6, "typical": 32.5 * M, "low": 26.25 * M, "high": 38.75 * M, "few": False})
        self.assertEqual([d["id"] for d in row["dots"]], [f"WEB-2{i}" for i in range(6)])

    def test_what_the_points_promise_is_so_many_times_the_smallest_size(self):
        rows = self.view()["rows"]
        self.assertEqual([r["promise"] for r in rows], [10.5 * M, 21 * M, 31.5 * M, 52.5 * M])
        self.assertAlmostEqual(rows[3]["times"], 34.5 / 10.5)

    def test_one_story_far_out_does_not_press_the_others_together(self):
        got = self.view(data([*ONES, *TWOS, *some(3, [21, 26, 31, 36, 41, 900])]))
        self.assertLessEqual(got["top"], 50 * M)
        self.assertEqual([[d["id"] for d in r["beyond"]] for r in got["rows"]], [[], [], ["WEB-35"]])
        self.assertTrue(all(r["high"] <= got["top"] and r["typical"] <= got["top"] for r in got["rows"]))

    def test_one_a_little_past_the_others_is_still_drawn(self):
        got = self.view(data([*ONES, *some(2, [20 + i for i in range(30)]), *some(3, [50, 50, 50, 60, 200])]))
        self.assertEqual((got["top"], [d["id"] for r in got["rows"] for d in r["beyond"]]), (60 * M * 1.06, ["WEB-34"]))

    def test_a_size_with_fewer_than_five_stories_is_named_and_not_drawn(self):
        got = self.view(data([*ONES, *TWOS, *some(8, [500, 600, 700, 800])]))
        self.assertEqual(([r["points"] for r in got["rows"]], got["few"]), ([1, 2], [{"points": 8, "n": 4}]))
        self.assertEqual([r["points"] for r in self.view(data([*ONES, *some(8, [500, 600, 700, 800, 900])]))["rows"]], [1, 8])

    def test_with_no_size_large_enough_all_are_shown_without_a_middle(self):
        got = self.view(data([*some(1, [8, 9]), *some(2, [20])]))
        self.assertEqual([(r["points"], r["few"], r["typical"], len(r["dots"])) for r in got["rows"]], [(1, True, None, 2), (2, True, None, 1)])
        self.assertEqual(got["pairs"], [])
        self.assertEqual(got["headline"], "Too few stories of any one size to say what a point means.")

    def test_hours_leave_out_a_story_whose_time_is_not_recorded_and_say_so(self):
        got = self.view(data([*ONES, *TWOS, story("API-1", 2, 30, hours=None)]), what="hours")
        self.assertEqual((got["rows"][1]["n"], got["rows"][1]["typical"], got["untimed"]), (6, 1, 1))


class Apart(Page):
    def test_of_two_sizes_it_counts_how_often_the_larger_one_took_more(self):
        got = self.view()["pairs"]
        self.assertEqual([(p["a"], p["b"], p["ends"]) for p in got], [(1, 2, False), (2, 3, False), (3, 5, False), (2, 5, True), (1, 5, True)])       # 2 and 5 too: the headline speaks of them
        self.assertEqual((got[0]["share"], got[0]["says"]), (1, "more"))
        self.assertAlmostEqual(got[1]["share"], 21 / 36)               # each of the six threes against each of the six twos
        self.assertEqual(got[1]["says"], "same")

    def test_a_tie_counts_half_and_a_larger_size_that_took_less_is_said(self):
        got = self.view(data([*some(1, [10] * 6), *some(2, [10] * 6)]))["pairs"][0]
        self.assertEqual((got["share"], got["says"]), (.5, "same"))
        got = self.view(data([*some(1, [30, 31, 32, 33, 34]), *some(2, [10, 11, 12, 13, 14])]))
        self.assertEqual((got["pairs"][0]["share"], got["pairs"][0]["says"]), (0, "less"))
        self.assertEqual(got["headline"], "By tokens, more points do not mean more: stories of 2 points took fewer than those of 1.")

    def test_over_all_pairs_of_different_size_small_sizes_too(self):
        got = self.view(data([story("A-1", 1, 10), story("A-2", 1, 20), story("A-3", 2, 15), story("A-4", 8, 30)]))
        self.assertEqual((got["overall"], got["compared"]), (.8, 5))    # 15 beats 10 of two, 30 beats all three
        self.assertIsNone(self.view(data(ONES))["overall"])
        self.assertEqual(self.view(data([story("A-1", 1, 10), story("A-2", 2, 10)]))["overall"], .5)


class Headline(Page):
    def test_the_sizes_that_cannot_be_told_apart_are_named(self):
        got = self.view()
        self.assertEqual(got["headline"], "By tokens, our points only set 1-point stories apart: 2, 3 and 5 cannot be told from each other.")
        self.assertEqual(got["subLine"], "Of two stories of different size, the larger took more tokens in 79 of 100 pairs, and more working time in 50. By chance it would be 50. 24 finished stories, from the log as of 11 March, 08:30.")

    def test_none_all_and_only_some(self):
        self.assertEqual(self.view(data([*TWOS, *THREES, *FIVES]))["headline"], "By tokens, our points set no size apart: 2, 3 and 5 cannot be told from each other.")
        up = data([*ONES, *TWOS, *some(3, [60, 61, 62, 63, 64])])
        self.assertEqual(self.view(up)["headline"], "By tokens, our points mean something: each size took clearly more than the one below it.")
        low = data([*some(1, [20, 25, 30, 35, 40]), *some(2, [21, 26, 31, 36, 41]), *some(3, [60, 61, 62, 63, 64])])
        self.assertEqual(self.view(low)["headline"], "By tokens, our points set only some sizes apart: not 1 from 2 points.")

    def test_two_small_sizes_that_stand_apart_are_not_said_to_differ_only_from_each_other(self):
        got = data([*ONES, *TWOS, *some(3, [60, 61, 62, 63, 64]), *some(5, [60.5, 61.5, 62.5, 63.5, 64.5])])
        self.assertEqual(self.view(got)["headline"], "By tokens, 1, 2 and 3 points differ, but 3 and 5 cannot be told from each other.")

    def test_under_a_filter_it_does_not_speak_of_our_points_as_a_whole(self):
        up = data([*ONES, *TWOS, *some(3, [60, 61, 62, 63, 64])])
        for chosen in ({"q": "web"}, {"model": ["opus"]}):
            self.assertEqual(self.view(up, chosen)["headline"], "Among these stories, by tokens, each of these sizes took clearly more than the one below it.")
        self.assertEqual(self.view(chosen={"q": "web"})["headline"], "Among these stories, by tokens, of these sizes only 1-point stories stand apart: 2, 3 and 5 cannot be told from each other.")
        self.assertEqual(self.view(chosen={"q": "web", "points": ["2", "3"]})["headline"], "Among these stories, 2- and 3-point stories cannot be told apart by their tokens: 58 of 100 pairs.")
        self.assertEqual(self.view(chosen={"q": "web", "points": ["3"]})["headline"], "Among these stories, a typical 3-point story took 33.5M tokens. The middle half took 27.3M to 39.8M.")

    def test_a_slow_rise_is_not_called_no_difference(self):
        # neighbours overlap, but the first and the last of them do not
        got = self.view(data([*some(1, [10, 20, 30, 40, 50]), *some(2, [24, 34, 44, 54, 64]), *some(3, [40, 50, 60, 70, 80])]))
        self.assertEqual([p["says"] for p in got["pairs"]], ["same", "same", "more"])
        self.assertEqual(got["headline"], "By tokens, our points set only far sizes apart: 1 from 3 points, but no size from the next.")

    def test_one_size_chosen_is_what_it_speaks_of_and_the_others_stay_to_compare(self):
        got = self.view(chosen={"points": ["3"]})
        self.assertEqual(got["headline"], "A typical 3-point story took 33.5M tokens. The middle half took 27.3M to 39.8M.")
        self.assertEqual(([r["points"] for r in got["rows"]], [r["on"] for r in got["rows"]], len(got["sessions"])), ([1, 2, 3, 5], [False, False, True, False], 6))

    def test_two_sizes_chosen_are_all_it_speaks_of_and_the_share_is_theirs(self):
        got = self.view(chosen={"points": ["1", "5"]})
        self.assertEqual(got["headline"], "5-point stories clearly took more tokens than 1-point ones: in 100 of 100 pairs.")
        self.assertIn("more tokens in 100 of 100 pairs", got["subLine"])
        self.assertIn("12 finished stories", got["subLine"])
        got = self.view(chosen={"points": ["2", "3"]})
        self.assertEqual(got["headline"], "2- and 3-point stories cannot be told apart by their tokens: 58 of 100 pairs.")
        self.assertIn("more tokens in 58 of 100 pairs", got["subLine"])
        self.assertEqual(round(got["overall"], 2), .79)                  # the panel's own foot stays of all sizes, and says so
        up = data([*some(1, [10, 11, 12, 13, 14]), *some(2, [20, 21, 22, 23, 24]), *some(3, [30, 31, 32, 33, 34])])
        self.assertIn((1, 3), [(p["a"], p["b"]) for p in self.view(up, {"points": ["1", "3"]})["pairs"]])
        up["stories"] += some(5, [40, 41, 42, 43, 44])
        self.assertEqual([(p["a"], p["b"]) for p in self.view(up, {"points": ["2", "5"]})["pairs"]], [(1, 2), (2, 3), (3, 5), (2, 5), (1, 5)])

    def test_three_sizes_chosen_say_nothing_of_our_points_as_a_whole(self):
        self.assertEqual(self.view(chosen={"points": ["2", "3", "5"]})["headline"], "By tokens, 2, 3 and 5 points cannot be told from each other.")
        self.assertEqual(self.view(chosen={"points": ["1", "2", "3"]})["headline"], "By tokens, of these sizes only 1-point stories stand apart: 2 and 3 cannot be told from each other.")

    def test_one_story_found_is_the_headline(self):
        got = self.view(chosen={"q": "web-35"})
        self.assertEqual(got["headline"], "WEB-35 took 90.0M tokens, 2.7 times what is typical of 3 points.")
        self.assertEqual(got["subLine"], "1 finished story, from the log as of 11 March, 08:30.")
        self.assertEqual(self.view(data([*ONES, story("API-1", 8, 90)]), {"q": "api-1"}, "hours")["headline"], "API-1 took 1.0 h of work. Too few stories have 8 points to say what is typical.")

    def test_with_fewer_than_two_sizes_to_compare_no_share_is_told(self):
        self.assertNotIn("pairs", self.view(data([*ONES, story("API-1", 8, 5)]))["subLine"])

    def test_a_pair_that_only_the_price_tells_apart_is_named(self):
        self.assertEqual(self.view()["dearer"], [])
        stories = [*some(1, [20, 25, 30, 35, 40]), *some(2, [21, 26, 31, 36, 41])]
        for s in stories[5:]:
            s["units"] = 50
        self.assertEqual(self.view(data(stories))["dearer"], [{"a": 1, "b": 2}])

    def test_hours_nothing_and_an_empty_database(self):
        slow = data([*some(1, [8] * 5, hours=1), *some(2, [8] * 5, hours=2)])
        self.assertEqual(self.view(slow, what="hours")["headline"], "By working time, our points mean something: each size took clearly more than the one below it.")
        self.assertEqual(self.view(chosen={"q": "zzz"})["headline"], "Nothing matches. Loosen a filter to see the stories again.")
        self.assertEqual(self.view(data([]))["headline"], "No finished story has points yet.")
        self.assertEqual(self.view(data([*ONES, *some(2, [20])]))["headline"], "Only 1 point has enough stories, so there is no other size to compare.")


class Broke(Page):
    def test_more_than_twice_or_less_than_half_of_its_sizes_typical_story(self):
        got = self.view(data([*some(3, [30, 30, 30, 30, 60, 61, 15, 14]), story("API-1", 8, 900)]))
        self.assertEqual([(s["id"], round(s["ratio"], 2)) for s in got["over"]], [("WEB-35", 2.03)])
        self.assertEqual([(s["id"], round(s["ratio"], 2)) for s in got["under"]], [("WEB-37", .47)])     # exactly twice, or half, is not

    def test_how_many_broke_it_is_said_as_a_share_and_follows_the_filter(self):
        stories = [*some(3, [30] * 8 + [70, 10]), story("API-1", 8, 900), *some(2, [20] * 6, model="sonnet")]
        got = self.view(data(stories))
        self.assertEqual((got["broke"], got["judged"], got["brokeLine"]), (2, 16, "2 of 16 stories, about one in 8, took more than twice or less than half of what is typical of their size."))
        self.assertEqual(self.view(data(stories), {"model": ["sonnet"]})["brokeLine"], "None of 6 stories took more than twice or less than half of what is typical of their size.")
        self.assertEqual(self.view(data([story("API-1", 8, 900)]))["brokeLine"], "")
        self.assertEqual(self.view(data(stories), {"q": "web-38"})["brokeLine"], "")          # one story is no share
        self.assertIn("4 of 15 stories, about one in four,", self.view(data(some(3, [30] * 11 + [70, 80, 10, 9])))["brokeLine"])

    def test_the_farthest_comes_first_in_both(self):
        got = self.view(data(some(3, [30, 30, 30, 30, 30, 70, 90, 10, 5])))
        self.assertEqual(([s["tokens"] / M for s in got["over"]], [s["tokens"] / M for s in got["under"]]), ([90, 70], [5, 10]))

    def test_a_filter_picks_among_them_and_does_not_move_what_is_typical(self):
        stories = [*some(3, [30, 30, 30, 30, 30]), story("API-1", 3, 90, model="sonnet"), story("API-2", 3, 80)]
        got = self.view(data(stories), {"model": ["sonnet"]})
        self.assertEqual([(s["id"], s["typical"]) for s in got["over"]], [("API-1", 30 * M)])

    def test_it_names_the_work_that_took_most_beyond_the_usual(self):
        usual = [story(f"WEB-{i}", 3, 30, jobs={"build": 20, "check": 10}) for i in range(6)]
        got = self.view(data([*usual, story("API-1", 3, 90, jobs={"build": 30, "check": 20, "fix": 40}), story("API-2", 3, 80, jobs={"build": 70, "check": 10}),
                              story("API-3", 3, 12, jobs={"build": 2, "check": 10})]))
        self.assertEqual([(s["id"], s["cause"]) for s in got["over"]], [("API-1", {"job": "fix", "value": 40 * M, "usual": 0}), ("API-2", {"job": "build", "value": 70 * M, "usual": 20 * M})])
        self.assertEqual(got["under"][0]["cause"], {"job": "build", "value": 2 * M, "usual": 20 * M})
        self.assertEqual(got["causes"], [{"job": "fix", "n": 1}, {"job": "build", "n": 1}])
        self.assertEqual(self.call("why", got["over"][0], "tokens"), "Fixing took 40.0M. Most of its size needed none.")
        self.assertEqual(self.call("why", got["over"][1], "tokens"), "Building took 70.0M, usually 20.0M.")
        self.assertEqual(self.call("why", got["under"][0], "tokens"), "Building took only 2.0M, usually 20.0M.")

    def test_a_job_that_did_not_happen_is_said_so(self):
        usual = [story(f"WEB-{i}", 3, 30, jobs={"build": 10, "fix": 20}) for i in range(6)]
        got = self.view(data([*usual, story("API-3", 3, 10, jobs={"build": 10})]))
        self.assertEqual(self.call("why", got["under"][0], "tokens"), "No fixing, which usually takes 20.0M.")

    def test_how_far_off_it_is_in_words(self):
        for ratio, said in ((6.72, "6.7 times"), (2.04, "2.0 times"), (12.4, "12 times"), (.47, "47%"), (.004, "under 1%")):
            self.assertEqual(self.call("far", ratio), said)


class Filter(Page):
    def test_the_choices_their_counts_and_what_holds(self):
        stories = [*ONES, *TWOS, story("API-1", 2, 30, model="sonnet", lane="decision", at="2027-01-01T04:00:00Z")]
        got = self.view(data(stories), {"model": ["sonnet"]})
        self.assertEqual({g: [(o["key"], o["count"], o["on"]) for o in got["facets"][g]] for g in ("points", "model", "lane", "when")},
                         {"points": [("1", 0, False), ("2", 1, False)], "model": [("opus", 12, False), ("sonnet", 1, True)], "lane": [("decision", 1, False), ("light", 0, False)],
                          "when": [("d7", 0, False), ("d30", 0, False)]})
        self.assertEqual((got["filtered"], [s["id"] for s in got["sessions"]], got["show"]), (True, ["API-1"], "Show 1 story"))
        self.assertEqual(len(self.view(data(stories), {"when": ["d7"]})["sessions"]), 12)

    def test_the_search_reads_the_name_and_the_title_and_other_pages_choices_wait(self):
        stories = [*ONES, story("API-1", 2, 30, title="A blue menu")]
        self.assertEqual([s["id"] for s in self.view(data(stories), {"q": "menu BLUE"})["sessions"]], ["API-1"])
        self.assertEqual([s["id"] for s in self.view(data(stories), {"story": "API-1"})["sessions"]], ["API-1"])
        got = self.view(data(stories), {"work": ["review"], "when": ["d1"]})
        self.assertEqual((got["filtered"], len(got["sessions"])), (False, 7))


class Better(Page):
    def test_the_forecast_in_one_true_sentence(self):
        for says, said in (("unsure", "Knowing the points is no proven help."), ("worse", "Knowing the points made the estimates worse."), ("better", "Knowing the points brings the estimate closer.")):
            told = {"older": 100, "newest": 49, "from": "2026-12-10T12:26:50Z", "without": .497, "with": .59, "range": [.438, .868], "says": says}
            got = self.view(data(FLAT["stories"], foretell={"tokens": told, "hours": None}))["foretell"]
            self.assertEqual((got["head"], got["without"], got["with"]), (said, .497, .59))
        self.assertIsNone(self.view()["foretell"])

    def test_the_written_rule_is_held_against_our_points_on_the_same_stories(self):
        pair = lambda a, b: [{"by": "opus", "size": a}, {"by": "sonnet", "size": b}]  # noqa: E731
        stories = [story("A-1", 1, 10, rated=pair(3, 5)), story("A-2", 2, 20, rated=pair(2, 2)), story("A-3", 3, 30, rated=pair(3, 3)), story("A-4", 8, 1)]
        got = self.view(data(stories))["rule"]
        # the larger of two that differ: 5, 2, 3. Ours put all three pairs right; the rule only that A-3 is larger than A-2
        self.assertEqual({k: got[k] for k in ("n", "same", "step", "ours", "theirs")}, {"n": 3, "same": 2, "step": 1, "ours": 1, "theirs": 1 / 3})
        self.assertIsNone(self.view()["rule"])

    def test_the_written_rule_is_judged_only_when_the_gap_is_not_chance(self):
        def rated(size, given, rule, i):
            return story(f"R-{i}", given, size, hours=size, rated=[{"by": "opus", "size": rule}, {"by": "sonnet", "size": rule}])
        sizes, given = [1, 2, 3, 5], []
        for i in range(48):
            given.append((10 * (i % 4 + 1) + i % 7, sizes[i % 4], sizes[(i * 7 + i // 4) % 4]))
        ours = self.view(data([rated(t, a, b, i) for i, (t, a, b) in enumerate(given)]))["rule"]
        theirs = self.view(data([rated(t, b, a, i) for i, (t, a, b) in enumerate(given)]))["rule"]
        self.assertEqual((ours["says"], ours["head"]), ("worse", "No: it does worse than our points."))
        self.assertEqual((theirs["says"], theirs["head"]), ("better", "Yes: it does better than our points."))
        close = [(10 * (i % 4 + 1) + i * 13 % 37, sizes[i % 4], sizes[i % 4 if i % 9 else (i + 1) % 4]) for i in range(48)]
        got = self.view(data([rated(t, a, b, i) for i, (t, a, b) in enumerate(close)]))["rule"]
        self.assertNotEqual(got["ours"], got["theirs"])
        self.assertEqual((got["says"], got["head"]), ("same", "Not proven: it did no better than our points."))
        # and it follows the measure
        turned = data([{**rated(t, a, b, i), "hours": 100 - t} for i, (t, a, b) in enumerate(given)])
        self.assertAlmostEqual(self.view(turned, what="hours")["rule"]["ours"], 1 - self.view(turned)["rule"]["ours"])

    def test_the_ratings_of_one_story_in_words(self):
        self.assertEqual(self.call("ruled", {"rated": [{"by": "opus", "size": 3}, {"by": "sonnet", "size": 5}]}), "By the written rule it is 5 points: Opus says 3, Sonnet 5.")
        self.assertEqual(self.call("ruled", {"rated": [{"by": "opus", "size": 3}, {"by": "sonnet", "size": 3}]}), "By the written rule it is 3 points: Opus and Sonnet agree.")
        self.assertIsNone(self.call("ruled", {"rated": None}))


class One(Page):
    def test_one_story_against_its_size_in_both_measures_and_job_by_job(self):
        usual = [story(f"WEB-{i}", 3, 30, jobs={"build": 20, "check": 10}, hours=2) for i in range(5)]
        got = self.call("one", data([*usual, story("API-1", 3, 90, jobs={"start": 1, "build": 30, "fix": 59}, hours=5)]), "API-1")
        self.assertEqual([(m["what"], m["value"], m["typical"], m["ratio"]) for m in got["measures"]], [("tokens", 90 * M, 30 * M, 3), ("hours", 5, 2, 2.5)])
        self.assertEqual([(j["job"], j["value"], j["usual"]) for j in got["jobs"]], [("build", 30 * M, 20 * M), ("check", 0, 10 * M), ("fix", 59 * M, 0), ("start", 1 * M, 0)])
        self.assertEqual((got["of"], got["sessions"]), (6, 2))
        self.assertIsNone(self.call("one", FLAT, "NO-1"))

    def test_of_a_rare_size_nothing_is_typical(self):
        got = self.call("one", data([*ONES, story("API-1", 8, 90)]), "API-1")
        self.assertEqual([(m["typical"], m["ratio"]) for m in got["measures"]], [(None, None), (None, None)])


if __name__ == "__main__":
    unittest.main()
