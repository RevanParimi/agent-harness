"""What the Cost page says and adds up (SCR-3): ui/web/costlogic.js, run in node. Invented figures only."""
from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

LOGIC = Path(__file__).resolve().parents[1] / "ui" / "web" / "costlogic.js"
RUN = ("const L = require(process.argv[1]);"
       "const [name, ...args] = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
       "const got = L[name](...args); process.stdout.write(JSON.stringify(got === undefined ? null : got))")
GROUPS = ["start", "read", "command"]
MODELS = [{"id": "claude-opus-5-6", "family": "opus", "version": "5.6", "price": [4, 5, 8, 0.2, 20]},
          {"id": "claude-haiku-5-5", "family": "haiku", "version": "5.5", "price": None},
          {"id": "claude-opus-5-5", "family": "opus", "version": "5.5", "price": [4, 5, 8, 0.2, 20]}]


def session(ident, **more):
    return {"id": ident, "kind": "phase", "story": "WEB-41", "step": "build", "work": "build", "result": "done", "text": "Did it.",
            "account": "a", "at": "2027-03-10T19", "recorded": True, **more}


def use(ident, hour="2027-03-10T19", again=1_000_000, model=0, helper=0, new=0, w5=0, w1=0, out=0, made=None):
    return {"id": ident, "hour": hour, "f": [new, w5, w1, again, out], "model": model, "helper": helper, "made": made}


def log(sessions, uses, now="2027-03-11T04:00:00Z", read="2027-03-11T03:50:00Z"):
    hours = sorted({u["hour"] for u in uses})
    ids = [s["id"] for s in sessions]
    return {"now": now, "collected_at": read, "sessions": sessions, "hours": hours, "groups": GROUPS, "models": MODELS,
            "rows": [[ids.index(u["id"]), hours.index(u["hour"]), u["model"], u["helper"], *u["f"],
                      *(u["made"] or [sum(u["f"][:4]), 0, 0])] for u in uses]}


BUILD, CHECK = session("b"), session("r", work="review", step="review", story="WEB-9", account="b", result="back")
CHAT = session("c", kind="manual", story=None, step=None, work=None, result=None, text="Why is it slow?")
TRIAL = session("t", kind="bench", story=None, step=None, work=None, result=None, text="fault-1")
DUMB = session("n", story=None, step=None, work=None, text=None)
FIVE = log([BUILD, CHECK, CHAT, TRIAL, DUMB], [
    use("b", again=5_000_000), use("r", "2027-03-09T10", 2_000_000, model=2), use("r", "2027-03-09T10", 500_000, model=1, helper=1),
    use("c", "2027-03-01T10", 1_500_000), use("t", "2027-02-01T10", 700_000), use("n", again=300_000)])


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Page(unittest.TestCase):
    def call(self, name, *args):
        run = subprocess.run(["node", "-e", RUN, str(LOGIC)], input=json.dumps([name, *args]), capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def view(self, data=FIVE, chosen=None, day=None, by="model"):
        return self.call("view", data, chosen, day, by)


class Head(Page):
    def test_it_says_how_much_since_when_and_what_for(self):
        self.assertEqual(self.view()["headline"], "10.0M tokens since 1 February. Half went to building.")
        self.assertEqual(self.view(day="2027-03-10")["headline"], "5.3M tokens on 10 March. 94% went to building.")
        self.assertEqual(self.view(chosen={"when": ["d7"]})["headline"], "7.8M tokens in the last 7 days. 64% went to building.")
        self.assertEqual(self.view(chosen={"when": ["d1"]})["headline"], "5.3M tokens in the last 24 hours. 94% went to building.")

    def test_a_thousand_sessions_are_written_with_a_comma(self):
        many = [session(f"s{i}") for i in range(1200)]
        got = self.view(log(many, [use(s["id"]) for s in many]))
        self.assertIn(" 1,200 sessions", got["subLine"])
        self.assertEqual(got["show"], "Show 1,200 sessions")

    def test_no_part_past_half_is_said_as_the_largest(self):
        data = log([BUILD, CHAT, TRIAL], [use("b", again=4_000_000), use("c", again=3_000_000), use("t", again=3_000_000)])
        self.assertEqual(self.view(data)["headline"], "10.0M tokens since 10 March. The largest part, 40%, went to building.")

    def test_a_filter_says_what_share_of_the_time_it_is(self):
        self.assertEqual(self.view(chosen={"model": ["opus"]})["headline"], "9.5M tokens match, 95% of all.")
        self.assertEqual(self.view(chosen={"work": ["review"], "when": ["d7"]})["headline"], "2.5M tokens match in the last 7 days, 32% of all in that time.")
        self.assertEqual(self.view(chosen={"kind": ["phase"]}, day="2027-03-10")["headline"], "5.3M tokens match on 10 March, 100% of all in that time.")
        self.assertEqual(self.view(chosen={"q": "zzz"})["headline"], "Nothing matches. Loosen a filter to see the tokens again.")

    def test_a_task_alone_is_named(self):
        self.assertEqual(self.view(chosen={"story": "WEB-41"})["headline"], "WEB-41 used 5.0M tokens, 50% of all.")
        self.assertEqual(self.view(chosen={"story": "WEB-41", "model": ["opus"]})["headline"], "5.0M tokens match, 50% of all.")

    def test_nothing_is_said_as_nothing(self):
        self.assertEqual(self.view(log([], []))["headline"], "The log holds no call to a model yet.")
        self.assertEqual(self.view(day="2027-03-08")["headline"], "No token was used on 8 March.")
        self.assertEqual(self.view(chosen={"when": ["d1"]}, data={**FIVE, "now": "2027-05-11T04:00:00Z"})["headline"], "No token was used in the last 24 hours.")

    def test_the_line_under_it_gives_the_dollars_second(self):
        # opus: 5 + 2 + 1.5 + 0.7 + 0.3 = 9.5M read again at $0.20 a million
        self.assertEqual(self.view()["subLine"], "$1.90 at API prices. 5 sessions, with their helpers. Log read Thu 09:20.")
        self.assertEqual(self.view(day="2027-03-10")["subLine"], "$1.06 at API prices. 2 sessions. Log read Thu 09:20.")

    def test_a_log_not_read_for_an_hour_is_said(self):
        self.assertIsNone(self.view()["behind"])
        self.assertEqual(self.view({**FIVE, "now": "2027-03-11T04:51:00Z"})["behind"], "2027-03-11T03:50:00Z")


class Sums(Page):
    def test_the_kinds_of_token_add_up_with_their_share_of_the_dollars(self):
        data = log([BUILD], [use("b", new=1_000_000, w5=1_000_000, w1=1_000_000, again=95_000_000, out=2_000_000)])
        got = self.view(data)["kinds"]
        self.assertEqual([(k["key"], k["tokens"], round(k["usd"], 2)) for k in got],
                         [("again", 95_000_000, 19.0), ("fresh", 3_000_000, 17.0), ("output", 2_000_000, 40.0)])
        self.assertEqual([round(k["share"], 3) for k in got], [.95, .03, .02])
        self.assertEqual([round(k["cost"], 3) for k in got], [.25, .224, .526])

    def test_a_model_with_no_price_is_left_out_of_the_dollars_and_said(self):
        got = self.view()
        self.assertEqual((got["unpriced"]["tokens"], got["unpriced"]["models"]), (500_000, ["haiku"]))
        self.assertIsNone(next(m for m in got["models"] if m["key"] == "haiku")["usd"])
        self.assertEqual(self.view(chosen={"model": ["opus"]})["unpriced"]["tokens"], 0)

    def test_what_for_is_a_tree_whose_leaves_add_up(self):
        got = {p["key"]: p for p in self.view()["purposes"]}
        self.assertEqual([(k, got[k]["tokens"]) for k in got], [("phase", 7_800_000), ("phase/build", 5_000_000), ("phase/review", 2_500_000),
                                                                ("phase/unknown", 300_000), ("manual", 1_500_000), ("bench", 700_000)])
        self.assertEqual(got["phase/build"]["pick"], {"kind": ["phase"], "work": ["build"]})
        self.assertEqual(got["manual"]["pick"], {"kind": ["manual"], "work": []})

    def test_a_chosen_part_keeps_the_others_in_sight(self):
        """What a choice leaves out is still offered beside it, as in the menus."""
        got = self.view(chosen={"kind": ["phase"], "work": ["build"]})
        self.assertEqual(got["total"], 5_000_000)
        self.assertEqual({p["key"]: (p["tokens"], p["on"]) for p in got["purposes"]}["manual"], (1_500_000, False))
        self.assertTrue(next(p for p in got["purposes"] if p["key"] == "phase/build")["on"])
        self.assertEqual([(m["key"], m["tokens"]) for m in got["models"]], [("opus", 5_000_000)])
        self.assertEqual([(a["key"], a["on"]) for a in self.view(chosen={"account": ["b"]})["accounts"]], [("a", False), ("b", True)])

    def test_the_versions_of_a_model_are_named(self):
        self.assertEqual({m["key"]: m["versions"] for m in self.view()["models"]}, {"opus": ["5.5", "5.6"], "haiku": ["5.5"]})

    def test_the_helpers_part_is_told(self):
        self.assertEqual(self.view()["helpers"], 500_000)

    def test_what_the_context_was_made_of_is_a_share_of_the_context_not_of_the_answers(self):
        data = log([BUILD], [use("b", again=1000, out=9000, made=[600, 5, 395])])
        self.assertEqual([(m["key"], m["tokens"], round(m["share"], 3)) for m in self.view(data)["made"]],
                         [("start", 600, .6), ("command", 395, .395), ("read", 5, .005)])

    def test_small_parts_of_the_context_are_one_line(self):
        data = log([BUILD], [use("b", again=100_000, made=[99_000, 500, 500])])
        self.assertEqual([(m["key"], m["name"], m["tokens"]) for m in self.view(data)["made"]],
                         [("start", "Loaded at the start: instructions, tools", 99_000), ("rest", "2 smaller parts", 1000)])
        self.assertEqual([p["name"] for p in self.view(data)["made"][1]["parts"]], ["Files they read", "Output of commands"])

    def test_tasks_and_sessions_are_by_tokens_and_the_rest_is_said(self):
        got = self.view()
        self.assertEqual([(t["story"], t["tokens"], t["sessions"]) for t in got["tasks"]], [("WEB-41", 5_000_000, 1), ("WEB-9", 2_500_000, 1)])
        self.assertEqual(got["tasks"][1]["works"], [{"key": "review", "tokens": 2_500_000}])
        self.assertEqual(got["untasked"], 2_500_000)
        self.assertEqual([s["id"] for s in got["sessions"]], ["b", "r", "c", "t", "n"])
        self.assertEqual(sum(s["tokens"] for s in got["sessions"]), got["total"])
        self.assertEqual(got["sessions"][1]["models"], [{"key": "opus", "tokens": 2_000_000}, {"key": "haiku", "tokens": 500_000}],
                         "its helpers' model too: their tokens are in the row")

    def test_a_phase_with_no_record_is_said_and_counts_nowhere(self):
        lost = session("x", recorded=False, story="WEB-8", at="2027-03-10T20")
        data = log([BUILD, lost], [use("b")])
        got = self.view(data)
        self.assertEqual((got["missing"], len(got["sessions"]), len(got["tasks"])), (1, 1, 1))
        self.assertEqual(self.view(data, day="2027-03-09")["missing"], 0)
        self.assertEqual(self.view(data, chosen={"work": ["review"]})["missing"], 0)
        self.assertEqual(self.view(data, chosen={"model": ["opus"]})["missing"], 0, "its model's tokens are not known")


class Filters(Page):
    def counts(self, group, **more):
        return {o["key"]: o["count"] for o in self.view(**more)["facets"][group]}

    def test_each_choice_counts_the_sessions_it_would_give_with_the_others_as_they_are(self):
        self.assertEqual(self.counts("work"), {"build": 1, "review": 1, "unknown": 3})
        self.assertEqual(self.counts("model"), {"opus": 5, "haiku": 1})
        self.assertEqual(self.counts("account"), {"a": 4, "b": 1})
        self.assertEqual(self.counts("when"), {"d1": 2, "d7": 3, "d30": 4})
        self.assertEqual(self.counts("work", chosen={"model": ["haiku"]}), {"build": 0, "review": 1, "unknown": 0})

    def test_the_choice_of_what_has_no_work_is_named_for_what_it_holds(self):
        self.assertEqual([o.get("name") for o in self.view()["facets"]["work"]], [None, None, "Chats, trials, no task"])

    def test_a_model_chosen_leaves_only_its_own_tokens_of_a_session_with_two(self):
        self.assertEqual(self.view(chosen={"model": ["haiku"]})["total"], 500_000)

    def test_result_task_and_search_apply(self):
        self.assertEqual(self.view(chosen={"result": ["back"]})["total"], 2_500_000)
        self.assertEqual(self.view(chosen={"story": "WEB-41"})["total"], 5_000_000)
        self.assertEqual(self.view(chosen={"q": "SLOW"})["total"], 1_500_000)

    def test_a_choice_of_another_page_is_not_applied(self):
        got = self.view(chosen={"size": ["x"], "a": 60})
        self.assertEqual((got["total"], got["filtered"], got["narrowed"]), (10_000_000, False, False))

    def test_on_one_day_the_time_is_not_offered_and_not_applied(self):
        got = self.view(chosen={"when": ["d1"]}, day="2027-03-01")
        self.assertEqual((got["total"], got["filtered"], "when" in got["facets"]), (1_500_000, False, False))

    def test_the_last_days_are_whole_days_of_the_owners_clock_and_24_hours_are_hours(self):
        # now is 09:30 on 11 March: the last 24 hours begin at 10:00 the day before, the last 7 days on 5 March
        data = log([BUILD], [use("b", h, 1) for h in ("2027-03-10T09", "2027-03-10T10", "2027-03-05T00", "2027-03-04T23")])
        self.assertEqual(self.view(data, {"when": ["d1"]})["total"], 1)
        self.assertEqual(self.view(data, {"when": ["d7"]})["total"], 3)


class Chart(Page):
    def test_every_day_has_a_bar_also_one_with_nothing(self):
        got = self.view(chosen={"when": ["d7"]})
        self.assertEqual([b["key"] for b in got["bars"]], [f"2027-03-{d:02}" for d in range(5, 12)])
        self.assertEqual([b["tokens"] for b in got["bars"]], [0, 0, 0, 0, 2_500_000, 5_300_000, 0])
        self.assertEqual(got["unit"], "day")

    def test_the_bars_stay_in_their_place_under_a_filter(self):
        self.assertEqual([b["key"] for b in self.view()["bars"]], [b["key"] for b in self.view(chosen={"work": ["review"]})["bars"]])

    def test_a_bar_is_split_by_model_or_work_in_a_fixed_order_and_adds_up(self):
        day = lambda by: next(b for b in self.view(by=by)["bars"] if b["key"] == "2027-03-10")
        self.assertEqual([(p["key"], p["tokens"]) for p in day("model")["parts"]], [("opus", 5_300_000)])
        self.assertEqual([(p["key"], p["tokens"]) for p in day("work")["parts"]], [("build", 5_000_000), ("unknown", 300_000)])
        for by in ("model", "work"):
            got = self.view(by=by)
            self.assertEqual(sum(p["tokens"] for b in got["bars"] for p in b["parts"]), got["total"])

    def test_the_key_keeps_one_order_whichever_came_first(self):
        data = log([BUILD], [use("b", "2027-03-01T10", model=1), use("b", "2027-03-02T10")])
        self.assertEqual([k["name"] for k in self.view(data)["key"]], ["Opus", "Haiku"])

    def test_one_day_is_shown_by_the_hour(self):
        got = self.view(day="2027-03-09")
        self.assertEqual((got["unit"], len(got["bars"]), got["bars"][10]["tokens"]), ("hour", 24, 2_500_000))
        last = self.view(chosen={"when": ["d1"]})["bars"]
        self.assertEqual((len(last), last[0]["key"], last[-1]["key"]), (24, "2027-03-10T10", "2027-03-11T09"))

    def test_a_long_log_is_shown_by_the_week_from_monday(self):
        data = log([BUILD], [use("b", "2027-01-01T10"), use("b", "2027-01-04T10"), use("b", "2027-03-10T10")])
        got = self.view(data)
        self.assertEqual((got["unit"], got["bars"][0]["key"], got["bars"][1]["key"], len(got["bars"])), ("week", "2026-12-28", "2027-01-04", 11))
        self.assertEqual(sum(b["tokens"] for b in got["bars"]), 3_000_000)

    def test_the_arrows_go_to_the_days_that_have_a_call(self):
        ways = lambda day: (self.view(day=day)["earlier"], self.view(day=day)["later"])
        self.assertEqual(ways(None), ("2027-03-10", None))
        self.assertEqual(ways("2027-03-09"), ("2027-03-01", "2027-03-10"))
        self.assertEqual(ways("2027-03-10"), ("2027-03-09", None))
        self.assertEqual(ways("2027-02-01"), (None, "2027-03-01"))

    def test_a_bar_is_told_in_words(self):
        got = self.view()
        tell = lambda key, v: self.call("told", v, next(b for b in v["bars"] if b["key"] == key))
        self.assertEqual(tell("2027-03-09", got), "Tue 9 March: 2.5M tokens, $0.40. Opus 2.0M, Haiku 500K.")
        self.assertEqual(tell("2027-03-08", got), "Mon 8 March: no token.")
        self.assertEqual(tell("2027-03-11", self.view(log([BUILD], [use("b", "2027-03-11T09")]))), "Thu 11 March, so far: 1.0M tokens, $0.20. Opus 1.0M.")
        hours = self.view(day="2027-03-09")
        self.assertEqual(tell("2027-03-09T10", hours), "10:00 to 11:00: 2.5M tokens, $0.40. Opus 2.0M, Haiku 500K.")

    def test_the_axis_is_written_in_round_figures(self):
        self.assertEqual([self.call("axis", top) for top in (706e6, 5.3e6, 90e3)],
                         [[{"at": n * 200e6, "text": t} for n, t in enumerate(["0", "200M", "400M", "600M"])],
                          [{"at": n * 2e6, "text": t} for n, t in enumerate(["0", "2M", "4M"])],
                          [{"at": n * 20e3, "text": t} for n, t in enumerate(["0", "20K", "40K", "60K", "80K"])]])
        self.assertEqual(self.call("axis", 2.6e9)[1]["text"], "1B")


class Words(Page):
    def test_dollars_are_short(self):
        self.assertEqual([self.call("dollars", v) for v in (3264.83, 99.996, 7.5, 0.004, 0)], ["$3,265", "$100", "$7.50", "under $0.01", "$0.00"])

    def test_a_share_is_never_rounded_to_nothing_or_to_all(self):
        self.assertEqual([self.call("percent", v) for v in (0, .001, .004, .5, .997, 1)], ["0%", "under 1%", "under 1%", "50%", "over 99%", "100%"])


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Turned(unittest.TestCase):
    def test_the_rows_of_a_first_answer_are_set_upright_again(self):
        run = subprocess.run(["node", "-e", "const L = require(process.argv[1]); process.stdout.write(JSON.stringify([L.upright({ now: 1, rows: [], turned: [[1, 2, 3], [4, 5, 6]] }), L.upright({ rows: [[7, 8]] })]))", str(LOGIC)],
                             capture_output=True, text=True, timeout=30)
        self.assertEqual(json.loads(run.stdout), [{"now": 1, "rows": [[1, 4], [2, 5], [3, 6]]}, {"rows": [[7, 8]]}])


if __name__ == "__main__":
    unittest.main()
