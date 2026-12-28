"""What the Decisions page says and counts (SCR-4): ui/web/decisionlogic.js, run in node. Invented texts only."""
from __future__ import annotations

import json
import shutil
import subprocess
import unittest
from pathlib import Path

LOGIC = Path(__file__).resolve().parents[1] / "ui" / "web" / "decisionlogic.js"
RUN = ("const L = require(process.argv[1]);"
       "const [name, ...args] = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
       "const got = L[name](...args); process.stdout.write(JSON.stringify(got === undefined ? null : got))")


def entry(ident, at="2027-03-10T14:30:00Z", night="2027-03-10", story="WEB-41", took=(), asks=None, state="open", then=None, **more):
    return {"id": ident, "at": at, "night": night, "story": story, "name": story or "the login", "step": "implement", "work": "build",
            "kind": "phase", "session": ident, "took": list(took), "asks": {"items": asks, "state": state, "then": then} if asks else None, **more}


ONE = entry("a", took=["Kept the old name: nobody reads it.", "One page, not two."], asks=["Which colour?", "Blue or red?"])
TWO = entry("b", at="2027-03-10T09:00:00Z", night="2027-03-09", story="API-9", took=["No new library: 40 lines do."], work="review")
OLD = entry("c", at="2027-02-20T09:00:00Z", night="2027-02-19", story=None, step=None, work=None, kind="manual", session=None,
            asks=["May it be deleted?"], state="old")
DONE = entry("d", at="2027-03-08T14:00:00Z", night="2027-03-08", asks=["Go on?"], took=["Waited."], state="settled",
             then={"name": "WEB-41", "at": "2027-03-10T14:30:00Z", "session": "a"})


def log(*entries, now="2027-03-11T04:00:00Z", read="2027-03-11T03:50:00Z"):
    return {"now": now, "collected_at": read, "tonight": "2027-03-10", "open_days": 7, "entries": list(entries)}


ALL = log(ONE, TWO, DONE, OLD)


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Page(unittest.TestCase):
    def call(self, name, *args):
        run = subprocess.run(["node", "-e", RUN, str(LOGIC)], input=json.dumps([name, *args]), capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def view(self, data=ALL, chosen=None, night=None, what="took", state="all"):
        return self.call("view", data, chosen, night, what, state)

    def ids(self, **more):
        return [e["id"] for e in self.view(**more)["list"]]


class Head(Page):
    def test_the_open_questions_first_then_the_decisions(self):
        got = self.view()
        self.assertEqual(got["headline"], "1 recent question has no answer on record. 2 decisions were taken for you since Wednesday evening.")
        self.assertEqual(got["subLine"], "4 decisions since 20 February, read from the summaries the sessions wrote. Log read Thu 09:20.")
        self.assertEqual(self.view(log(TWO))["headline"], "No recent question waits for an answer. 1 decision was taken for you on the night of 9 March.")
        self.assertEqual(self.view(log())["headline"], "The log holds no decision and no question yet.")

    def test_one_night_with_the_day_after_it(self):
        got = self.view(night="2027-03-10")
        self.assertEqual(got["headline"], "2 decisions were taken for you on the night of 10 March. 1 question was asked, and has no answer on record.")
        self.assertEqual(got["subLine"], "The night and the day after it, until 18:00. Log read Thu 09:20.")
        self.assertEqual(self.view(night="2027-03-09")["headline"], "1 decision was taken for you on the night of 9 March. No question was asked.")
        self.assertEqual(self.view(night="2027-03-08")["headline"], "1 decision was taken for you on the night of 8 March. 1 question was asked, and is no longer asked.")
        self.assertEqual(self.view(night="2027-03-01")["headline"], "No decision and no question on the night of 1 March.")
        # an old one has no answer either: Tonight says so of that night too
        self.assertEqual(self.view(night="2027-02-19")["headline"],
                         "No decision was taken for you on the night of 19 February. 1 question was asked, and has no answer on record.")
        both = log(ONE, entry("e", asks=["Now?"], state="again", then=None))
        self.assertEqual(self.view(both, night="2027-03-10")["headline"],
                         "2 decisions were taken for you on the night of 10 March. 2 questions were asked: 1 has no answer on record.")

    def test_with_a_filter_it_says_what_matches(self):
        self.assertEqual(self.view(chosen={"work": ["build"]})["headline"], "3 decisions and 2 questions match.")
        self.assertEqual(self.view(chosen={"q": "library"})["headline"], "1 decision and no question match.")
        self.assertEqual(self.view(chosen={"q": "library"}, night="2027-03-09")["headline"], "1 decision and no question match on the night of 9 March.")
        self.assertEqual(self.view(chosen={"q": "zzz"})["headline"], "Nothing matches. Change the search or a filter to see the decisions again.")
        self.assertEqual(self.view(chosen={"story": "WEB-41"})["headline"], "WEB-41: 3 decisions and 2 questions.")
        self.assertEqual(self.view(chosen={"when": ["d7"]})["headline"], "4 decisions and 2 questions in the last 7 days.")

    def test_an_old_log_is_said(self):
        self.assertIsNone(self.view()["behind"])
        self.assertEqual(self.view({**ALL, "now": "2027-03-11T04:51:00Z"})["behind"], "2027-03-11T03:50:00Z")


class Waiting(Page):
    def test_the_open_ones_stay_whatever_the_filter_or_the_night(self):
        for more in ({}, {"chosen": {"q": "zzz"}}, {"night": "2027-03-08"}, {"what": "asks", "state": "settled"}):
            got = self.view(**more)
            self.assertEqual(([e["id"] for e in got["open"]], got["old"]), (["a"], 1), more)

    def test_newest_first(self):
        data = log(entry("x", at="2027-03-09T14:00:00Z", asks=["1?"]), entry("y", asks=["2?"]))
        self.assertEqual([e["id"] for e in self.view(data)["open"]], ["y", "x"])


class Asked(Page):
    def test_a_question_of_another_chat_is_counted_apart(self):
        got = self.view(log(entry("x", asks=["1?"], beside=True), entry("y", asks=["2?"])))
        self.assertEqual(([e["id"] for e in got["open"]], [e["id"] for e in got["others"]]), (["y"], ["x"]))
        # with a night chosen the counts agree with it, and say whose the others are
        night = self.view(log(entry("x", asks=["1?"], beside=True), entry("y", asks=["2?"]), entry("z", asks=["3?"], state="settled")), night="2027-03-10", what="asks")
        self.assertTrue(night["headline"].endswith(" 3 questions were asked: 1 has no answer on record, 1 is from other chats."), night["headline"])
        self.assertEqual({s["key"]: s["count"] for s in night["states"]}, {"all": 3, "open": 1, "beside": 1, "old": 0, "again": 0, "settled": 1})
        only = self.view(log(entry("x", asks=["1?"], beside=True)), night="2027-03-10")
        self.assertTrue(only["headline"].endswith(" 1 question was asked, in another chat."), only["headline"])
        self.assertTrue(got["headline"].startswith("One recent question has") or got["headline"].startswith("1 recent question has"), got["headline"])

    def test_a_nights_questions_in_few_words(self):
        def says(**n):
            made = [entry(f"{k}{i}", asks=["1?"], **({"beside": True} if k == "chat" else {"state": k})) for k, many in n.items() for i in range(many)]
            return self.view(log(*made), night="2027-03-10")["headline"].split(". ", 1)[1]
        self.assertEqual(says(open=9, chat=12, settled=1), "22 questions were asked: 9 have no answer on record, 12 are from other chats.")
        self.assertEqual(says(open=2), "2 questions were asked: none has an answer on record.")
        self.assertEqual(says(settled=2), "2 questions were asked: none is asked any more.")
        self.assertEqual(says(chat=2), "2 questions were asked, all in other chats.")
        self.assertEqual(says(chat=2, settled=1), "3 questions were asked: 2 are from other chats, and no other waits for an answer.")

    def test_an_optional_question_is_counted_and_its_row_does_not_say_it_twice(self):
        some = entry("x", asks=["Optional: blue?"])
        some["asks"]["optional"] = True
        self.assertEqual(self.view(log(some, entry("y", asks=["2?"])))["optional"], 1)
        self.assertEqual(self.view(ALL)["optional"], 0)
        self.assertEqual(self.call("asking", ["Optional: blue again?", "To know: red is gone."], True), "Blue again? ·\u00a0and\u00a01\u00a0more")
        self.assertEqual(self.call("asking", ["optional, a minute: say yes."], True), "A minute: say yes.")
        self.assertEqual(self.call("asking", ["Optional: blue?", "Sign in."]), "Optional: blue? ·\u00a0and\u00a01\u00a0more")

    def test_a_question_in_one_row_is_the_first_thing_asked_whole_and_how_many_more(self):
        for items, says in ((["when you read it, two choices at its top:", "Is it `blue`? Recommended: yes, as red is loud.", "now or later?"], "Is it `blue`? ·\u00a0and\u00a01\u00a0more"),
                            (["three choices, at the top of that page; nothing waits: one lock or two? Recommended: two."], "One lock or two?"),
                            (["(optional, silence keeps it)", "delete the copies (5 MB)?"], "Delete the copies (5 MB)?"),
                            (["start it again on Sat: it is ready."], "Start it again on Sat: it is ready."),            # no question mark: all of it
                            (["see rules?rule=a and say yes"], "See rules?rule=a and say yes"), (["choose one:"], "Choose one:")):
            self.assertEqual(self.call("asking", items), says)
        self.assertEqual(self.call("asking", ["run.sh again?"]), "run.sh again?")


class Speed(Page):
    def test_a_long_log_is_summed_in_a_moment(self):
        many = log(*(entry(f"e{i}", night=f"2027-{1 + i % 56 // 28:02}-{1 + i % 28:02}", took=["A."]) for i in range(3000)))
        run = "const fs=require('fs'),[of,d]=[require(process.argv[1]),JSON.parse(fs.readFileSync(0,'utf8'))];of.view(d,{},null,'took','all');let best=1e9;for(let i=0;i<8;i++){const t=performance.now();of.view(d,{},null,'took','all');best=Math.min(best,performance.now()-t)}console.log(best)"
        took = float(subprocess.run(["node", "-e", run, str(LOGIC)], input=json.dumps(many), capture_output=True, text=True, timeout=30, check=True).stdout)
        self.assertLess(took, 60)                   # the best of eight, as the host is shared: about 10 ms; 96 when each summary works out each bar's days


class Drafts(Page):
    DATA = log(entry("x", took=["A.", "B."], draft=True, remark="nothing is decided"), entry("y", took=["C.", "D.", "E."]))

    def test_proposals_are_listed_but_not_counted_as_decisions(self):
        got = self.view(self.DATA)
        self.assertEqual((got["took"], got["drafted"], [e["id"] for e in got["list"]], got["latest"]["took"]), (3, 2, ["x", "y"], 3))
        self.assertIn("3 decisions were taken for you", got["headline"])
        self.assertTrue(got["subLine"].startswith("3 decisions since"))
        self.assertEqual((sum(b["count"] for b in got["bars"]), got["tasks"][0]["count"]), (3, 3))
        self.assertEqual([(n["count"], n["drafted"]) for n in self.call("nights", got, 20)], [(3, 2)])

    def test_a_search_that_finds_only_proposals_says_so(self):
        got = self.view(self.DATA, chosen={"q": "b."})
        self.assertEqual(got["headline"], "No decision matches, but 1 proposal does.")

    def test_a_search_names_the_proposals_it_found_beside_the_rest(self):
        self.assertEqual(self.view(self.DATA, chosen={"q": "web-41"})["headline"], "3 decisions, 2 proposals and no question match.")
        self.assertEqual(self.view(self.DATA, chosen={"story": "WEB-41"})["headline"], "WEB-41: 3 decisions, 2 proposals and no question.")
        self.assertEqual(self.view(self.DATA, chosen={"when": ["d7"]})["headline"], "3 decisions, 2 proposals and no question in the last 7 days.")

    def test_a_night_with_proposals_only_says_so(self):
        only = log(entry("x", took=["A.", "B."], draft=True))
        self.assertEqual(self.view(only, night="2027-03-10")["headline"], "No decision and no question on the night of 10 March, but 2 proposals.")
        self.assertTrue(self.view(self.DATA, night="2027-03-10")["subLine"].startswith("The night and the day after it, until 18:00. 2 proposals stand in the list too. Log read"))


class Listed(Page):
    def test_decisions_and_questions_are_two_lists(self):
        self.assertEqual(self.ids(), ["a", "b", "d"])
        self.assertEqual(self.ids(what="asks"), ["a", "d", "c"])
        got = self.view()
        self.assertEqual((got["took"], got["asked"]), (4, 3))

    def test_a_question_by_what_became_of_it(self):
        got = self.view(what="asks", state="old")
        self.assertEqual([e["id"] for e in got["list"]], ["c"])
        self.assertEqual(got["states"], [{"key": "all", "count": 3}, {"key": "open", "count": 1}, {"key": "beside", "count": 0}, {"key": "old", "count": 1},
                                         {"key": "again", "count": 0}, {"key": "settled", "count": 1}])
        self.assertEqual([s["count"] for s in self.view(what="asks", state="old", chosen={"work": ["build"]})["states"]], [2, 1, 0, 0, 0, 1])
        self.assertEqual(self.view(what="took", state="old")["took"], 4, "it narrows the questions only")

    def test_a_search_finds_all_its_words_in_the_text_or_the_task(self):
        self.assertEqual(self.ids(chosen={"q": "NAME kept"}), ["a"])
        got = self.view(chosen={"q": "kept"})
        self.assertEqual([(e["texts"], e["left"]) for e in got["list"]], [(["Kept the old name: nobody reads it."], 1)])
        self.assertEqual(got["took"], 1)
        # a word of the task's name brings all its decisions, and one more word narrows them
        self.assertEqual(self.view(chosen={"q": "web-41"})["took"], 3)
        self.assertEqual(self.view(chosen={"q": "web-41 page"})["took"], 1)
        # a question is one: it is found by a word in any of its lines, and shown whole
        self.assertEqual(self.view(what="asks", chosen={"q": "blue"})["list"][0]["texts"], ["Which colour?", "Blue or red?"])

    def test_a_filter_counts_what_the_list_shows(self):
        facets = self.view()["facets"]
        self.assertEqual({o["key"]: o["count"] for o in facets["work"]}, {"build": 3, "review": 1, "unknown": 0})
        self.assertEqual({o["key"]: o["count"] for o in facets["kind"]}, {"phase": 4, "manual": 0})
        self.assertEqual([o["count"] for o in facets["when"]], [3, 4, 4])
        asks = self.view(what="asks", chosen={"work": ["build"]})["facets"]
        self.assertEqual({o["key"]: (o["count"], o["on"]) for o in asks["work"]}, {"build": (2, True), "review": (0, False), "unknown": (1, False)})
        self.assertNotIn("when", self.view(night="2027-03-10")["facets"])
        self.assertEqual(self.view(chosen={"when": ["d1"]}, night="2027-03-08")["took"], 1, "on one night the time is not applied")

    def test_the_button_of_the_phones_filter_says_what_it_shows(self):
        self.assertEqual(self.view()["show"], "Show 4 decisions")
        self.assertEqual(self.view(what="asks", chosen={"story": "WEB-41"})["show"], "Show 2 questions")
        self.assertEqual(self.view(chosen={"q": "zzz"})["show"], "Nothing matches")

    def test_the_list_is_by_night_and_a_night_says_all_it_has(self):
        got = self.call("nights", self.view(), 2)
        self.assertEqual([(g["night"], g["count"], [e["id"] for e in g["list"]]) for g in got], [("2027-03-10", 2, ["a"]), ("2027-03-09", 1, ["b"])])
        many = [entry(f"m{i}", took=["x"]) for i in range(3)]
        self.assertEqual([(g["count"], len(g["list"])) for g in self.call("nights", self.view(log(*many)), 2)], [(3, 2)])


class Order(Page):
    DATA = log(entry("late", at="2027-03-10T20:00:00Z", took=["A.", "B."], lane="light"), entry("chat", at="2027-03-10T19:00:00Z", took=["C."], lane=None, beside=True),
               entry("hand", at="2027-03-10T18:00:00Z", took=["D."], lane=None), entry("money", at="2027-03-10T15:00:00Z", took=["E."], lane="decision"),
               entry("before", at="2027-03-09T15:00:00Z", night="2027-03-09", took=["F."], lane="decision"))

    def test_the_work_that_decides_about_money_is_first_in_its_night(self):
        got = self.view(self.DATA)
        self.assertEqual([e["id"] for e in got["list"]], ["money", "hand", "late", "chat", "before"])
        self.assertEqual([e["id"] for e in got["list"] if e["line"]], ["late", "chat"])
        self.assertEqual([(g["night"], g["count"]) for g in self.call("nights", got, 20)], [("2027-03-10", 5), ("2027-03-09", 1)])
        # each part of a night is named where a night has more than one
        self.assertEqual([[p["name"] for p in g["parts"]] for g in self.call("nights", got, 20)],
                         [["Work that touches money or access", "Other work", "Light work and other chats, in short"], [None]])

    def test_a_part_is_named_the_same_however_much_of_the_night_is_shown(self):
        first = self.call("nights", self.view(self.DATA), 1)
        self.assertEqual([(p["name"], [e["id"] for e in p["list"]]) for p in first[0]["parts"]], [("Work that touches money or access", ["money"])])

    def test_the_later_parts_of_a_night_are_known_before_they_are_drawn(self):
        got = self.call("nights", self.view(self.DATA), 1)[0]
        self.assertEqual([(p["short"], p["count"], p["drafted"], p["at"]) for p in got["all"]], [("Money or access", 1, 0, 0), ("Other work", 1, 0, 1), ("Light and chats", 3, 0, 2)])
        self.assertEqual(self.call("nights", self.view(self.DATA), 20)[1]["all"], [])

    def test_a_night_of_light_work_only_is_shown_whole(self):
        light = [entry(f"l{i}", took=["A."], lane="light") for i in range(3)]
        got = self.view(log(*light))
        self.assertEqual([e["line"] for e in got["list"]], [False] * 3)
        # what the filter leaves counts, not what the night held
        some = self.view(log(*light, entry("m", took=["B."], lane="decision", work="review")), chosen={"work": ["build"]})
        self.assertEqual([e["line"] for e in some["list"]], [False] * 3)

    def test_a_short_line_leaves_out_what_its_heading_says(self):
        self.assertEqual(self.call("inShort", entry("x", beside=True) | {"name": "the seat map (owner's chat, not a StockAgent task)", "step": None}), "The seat map")
        self.assertEqual(self.call("inShort", entry("x") | {"name": "WEB-1 (part 2)"}), "WEB-1 (part 2), implement")

    def test_what_was_searched_for_or_one_task_is_in_no_single_line(self):
        for chosen in ({"q": "web-41"}, {"story": "WEB-41"}):
            self.assertEqual([e["id"] for e in self.view(self.DATA, chosen=chosen)["list"] if e["line"]], [], chosen)
        self.assertTrue(any(e["line"] for e in self.view(self.DATA, chosen={"work": ["build"]})["list"]))

    def test_questions_stay_newest_first_and_whole(self):
        asks = log(entry("m", at="2027-03-10T15:00:00Z", asks=["1?"], lane="decision"), entry("l", at="2027-03-10T20:00:00Z", asks=["2?"], lane="light"))
        got = self.view(asks, what="asks")
        self.assertEqual([(e["id"], e["line"]) for e in got["list"]], [("l", False), ("m", False)])


class Chart(Page):
    def test_a_bar_for_every_night_also_one_with_none(self):
        got = self.view(log(ONE, TWO, DONE))
        self.assertEqual((got["unit"], [(b["key"], b["count"]) for b in got["bars"]]),
                         ("night", [("2027-03-08", 1), ("2027-03-09", 1), ("2027-03-10", 2)]))

    def test_the_bars_follow_the_filter_and_the_list_but_not_the_night(self):
        data = log(ONE, TWO, DONE)
        self.assertEqual([b["count"] for b in self.view(data, night="2027-03-09")["bars"]], [1, 1, 2])
        self.assertEqual([b["on"] for b in self.view(data, night="2027-03-09")["bars"]], [False, True, False])
        self.assertEqual([b["count"] for b in self.view(data, what="asks")["bars"]], [1, 0, 1])
        self.assertEqual([b["count"] for b in self.view(data, what="asks", state="settled")["bars"]], [1, 0, 0])
        self.assertEqual([b["count"] for b in self.view(data, {"work": ["review"]})["bars"]], [0, 1, 0])

    def test_a_long_log_is_drawn_by_the_week(self):
        got = self.view(log(ONE, entry("z", at="2027-01-01T14:00:00Z", night="2027-01-01", took=["x"])))
        self.assertEqual((got["unit"], got["bars"][0], got["bars"][-1]),
                         ("week", {"key": "2026-12-28", "count": 1, "on": False}, {"key": "2027-03-08", "count": 2, "on": False}))
        self.assertEqual(self.call("told", got, got["bars"][0]), "Week of 28 December: 1 decision.")

    def test_what_was_the_most_also_when_nights_tie_or_nothing_matches(self):
        self.assertEqual(self.call("most", self.view()), "The most: 2 decisions, night of Wed 10 March, so far.")
        self.assertEqual(self.call("most", self.view(log(TWO, DONE))), "The most: 1 decision, on 2 nights.")
        self.assertIsNone(self.call("most", self.view(chosen={"q": "zzz"})))

    def test_a_bar_in_words(self):
        got = self.view()
        self.assertEqual(self.call("told", got, got["bars"][-1]), "Night of Wed 10 March: 2 decisions, so far.")
        self.assertEqual(self.call("told", got, got["bars"][1]), "Night of Sat 20 February: no decision.")


class Tasks(Page):
    def test_the_tasks_with_the_most_and_the_chosen_one_keeps_the_others(self):
        got = self.view()
        self.assertEqual(got["tasks"], [{"story": "WEB-41", "count": 3, "on": False}, {"story": "API-9", "count": 1, "on": False}])
        self.assertEqual(self.view(chosen={"story": "API-9"})["tasks"], [{"story": "WEB-41", "count": 3, "on": False}, {"story": "API-9", "count": 1, "on": True}])
        self.assertEqual(self.view(what="asks")["tasks"], [{"story": "WEB-41", "count": 2, "on": False}])


class Words(Page):
    def test_a_decision_is_its_choice_and_why(self):
        self.assertEqual(self.call("halves", "Kept the old name: nobody reads it."), ["Kept the old name:", " nobody reads it."])
        for text in ("One page, not two.", "At 10:30 it was left.", "It is: so", "x" * 100 + ": long"):
            self.assertEqual(self.call("halves", text), [None, text])

    def test_a_text_begins_with_a_capital_but_a_name_stays_as_it_is(self):
        self.assertEqual([self.call("begun", t) for t in ("may I stop it?", "run.sh is gone", "later: the rest", "x", "Kept")],
                         ["May I stop it?", "run.sh is gone", "Later: the rest", "x", "Kept"])

    def test_large_figures_are_grouped(self):
        many = log(entry("m", took=[f"Choice {i}" for i in range(1963)]))
        self.assertIn("1,963 decisions were taken", self.view(many)["headline"])

    def test_what_was_searched_is_marked(self):
        self.assertEqual(self.call("marked", "Kept the kept. (a+b)", "KEPT"), [["Kept", True], [" the ", False], ["kept", True], [". (a+b)", False]])
        self.assertEqual(self.call("marked", "Use a+b", "a+b use"), [["Use", True], [" ", False], ["a+b", True]])
        self.assertEqual(self.call("marked", "Kept", " "), [["Kept", False]])

    def test_what_became_of_a_question(self):
        self.assertEqual(self.call("became", DONE), "Not asked again by this task, Wed 10 Mar 20:00.")
        named = {**DONE, "asks": {**DONE["asks"], "then": {**DONE["asks"]["then"], "named": True}}}
        self.assertEqual(self.call("became", named), "Settled by this task, Wed 10 Mar 20:00.")
        again = {**DONE, "asks": {**DONE["asks"], "state": "again"}}
        self.assertEqual(self.call("became", again), "Asked again by this task, Wed 10 Mar 20:00.")
        self.assertEqual(self.call("became", OLD), "No answer on record.")
        self.assertIsNone(self.call("became", ONE))


if __name__ == "__main__":
    unittest.main()
