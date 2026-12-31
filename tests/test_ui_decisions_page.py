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

    def shelves(self, data=ALL, **more):
        return self.call("shelves", self.view(data, **more))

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
        night = self.call("shelves", got)[0]
        self.assertEqual((night["count"], night["drafted"], self.call("holding", night)), (3, 2, "3 decisions and 2 proposals"))
        # one task: what is only proposed stands apart from what is decided
        self.assertEqual([(t["draft"], len(t["items"])) for t in night["parts"][0]["tasks"]], [(True, 2), (False, 3)])
        only = self.shelves(log(entry("x", took=["A."], draft=True)))[0]
        self.assertEqual(self.call("holding", only), "1 proposal")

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
        self.assertEqual([e["texts"] for e in got["list"]], [["Kept the old name: nobody reads it."]])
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
        lanes = log({**ONE, "lane": "decision"}, {**TWO, "lane": "light"}, DONE)
        self.assertEqual([(o["name"], o["count"]) for o in self.view(lanes)["facets"]["lane"]], [("Money or access", 2), ("Light work", 1), ("Not named", 1)])
        self.assertEqual(self.view(lanes, chosen={"lane": ["decision"]})["headline"], "2 decisions and 1 question match.")
        self.assertEqual([o["count"] for o in facets["when"]], [3, 4, 4])
        asks = self.view(what="asks", chosen={"work": ["build"]})["facets"]
        self.assertEqual({o["key"]: (o["count"], o["on"]) for o in asks["work"]}, {"build": (2, True), "review": (0, False), "unknown": (1, False)})
        self.assertNotIn("when", self.view(night="2027-03-10")["facets"])
        self.assertEqual(self.view(chosen={"when": ["d1"]}, night="2027-03-08")["took"], 1, "on one night the time is not applied")

    def test_the_button_of_the_phones_filter_says_what_it_shows(self):
        self.assertEqual(self.view()["show"], "Show 4 decisions")
        self.assertEqual(self.view(what="asks", chosen={"story": "WEB-41"})["show"], "Show 2 questions")
        self.assertEqual(self.view(chosen={"q": "zzz"})["show"], "Nothing matches")

    def test_the_questions_are_by_night_and_a_night_says_all_it_has(self):
        got = self.call("nights", self.view(what="asks"), 2)
        self.assertEqual([(g["night"], g["count"], [e["id"] for e in g["list"]]) for g in got], [("2027-03-10", 1, ["a"]), ("2027-03-08", 1, ["d"])])
        many = [entry(f"m{i}", asks=["x?"]) for i in range(3)]
        self.assertEqual([(g["count"], len(g["list"])) for g in self.call("nights", self.view(log(*many), what="asks"), 2)], [(3, 2)])


class Order(Page):
    DATA = log(entry("late", at="2027-03-10T20:00:00Z", took=["A.", "B."], lane="light"), entry("chat", at="2027-03-10T19:00:00Z", took=["C."], lane=None, beside=True),
               entry("hand", at="2027-03-10T18:00:00Z", took=["D."], lane=None), entry("money", at="2027-03-10T15:00:00Z", took=["E."], lane="decision"),
               entry("before", at="2027-03-09T15:00:00Z", night="2027-03-09", took=["F."], lane="decision"))

    def test_the_work_that_decides_about_money_is_first_in_its_night(self):
        self.assertEqual([e["id"] for e in self.view(self.DATA)["list"]], ["money", "hand", "late", "chat", "before"])
        got = self.shelves(self.DATA)
        self.assertEqual([(g["key"], g["count"], g["money"]) for g in got], [("n:2027-03-10", 5, 1), ("n:2027-03-09", 1, 1)])
        self.assertEqual([[(p["name"], p["count"]) for p in g["parts"]] for g in got],
                         [[("Work that touches money or access", 1), ("Other work", 1), ("Light work and other chats", 3)], [("Work that touches money or access", 1)]])

    def test_a_folded_night_says_how_much_of_it_is_about_money_or_access(self):
        self.assertEqual([self.call("holding", g) for g in self.shelves(self.DATA)], ["5 decisions, money or access: 1", "1 decision"])
        self.assertEqual(self.call("holding", self.shelves(self.DATA)[0], True), "5 decisions")          # unfolded, its first part says it
        self.assertEqual(self.call("holding", self.shelves(log(ONE))[0]), "2 decisions")

    def test_what_several_summaries_of_one_task_decided_stands_under_its_name_once(self):
        got = self.shelves(log(entry("n", at="2027-03-10T20:00:00Z", took=["A.", "B."]), entry("o", at="2027-03-10T19:00:00Z", story="API-9", took=["C."]),
                               entry("p", at="2027-03-10T18:00:00Z", took=["D."]), entry("c1", story=None, took=["E."]), entry("c2", story=None, took=["F."])))
        self.assertEqual([(t["story"], t["at"][11:13], [x["id"] for x in t["items"]]) for t in got[0]["parts"][0]["tasks"]],
                         [("WEB-41", "20", ["n.0", "n.1", "p.0"]), ("API-9", "19", ["o.0"]), (None, "14", ["c1.0"]), (None, "14", ["c2.0"])])      # two chats with no task are two

    def test_a_search_leaves_a_decision_its_own_address(self):
        got = self.shelves(log(entry("a", took=["Red.", "Blue.", "Red again."])), chosen={"q": "again"})
        self.assertEqual((got[0]["count"], got[0]["parts"][0]["tasks"][0]["items"]), (1, [{"id": "a.2", "text": "Red again."}]))

    def open(self, data, *how, **more):
        """What stands unfolded: of each part each task's decisions in sight."""
        got = self.call("unfolded", self.shelves(data, **more), *how)
        return {k.split("|")[0][7:]: v for k, v in got.items() if k[0] == "t"}, [k for k in got if k[0] != "t"]

    def test_the_newest_stands_unfolded_until_enough_is_in_sight(self):
        many = log(*(entry(f"{s}{d}", at=f"2027-03-{d}T15:00:00Z", night=f"2027-03-{d}", story=s, took=list("ABCDEFG"), lane="decision") for d in ("10", "09") for s in ("A", "B", "C")))
        self.assertEqual(self.open(many, 6), ({"03-10:0:A": 3, "03-10:0:B": 3}, ["n:2027-03-10", "p:2027-03-10:0"]))        # some of each task, so that one long task does not hide the next
        self.assertEqual(self.open(many, 10)[0], {"03-10:0:A": 3, "03-10:0:B": 3, "03-10:0:C": 3, "03-09:0:A": 3})
        self.assertEqual(self.open(many, 10, True, True)[0], {"03-10:0:A": 7, "03-10:0:B": 3})              # these very decisions were asked for
        self.assertEqual(self.call("unfolded", [], 6), {})

    def test_light_work_stays_a_row_beside_other_work_unless_it_was_asked_for(self):
        light = entry("late", at="2027-03-10T20:00:00Z", story="L", took=list("ABCDE"), lane="light")
        money = [entry(f"m{i}", at="2027-03-10T15:00:00Z", story=f"M{i}", took=["E."], lane="decision") for i in range(3)]
        self.assertEqual(self.open(log(light, *money), 9)[0], {"03-10:0:M0": 1, "03-10:0:M1": 1, "03-10:0:M2": 1})
        self.assertEqual(self.open(log(light, *money), 9, True)[0]["03-10:2:L"], 3)
        self.assertEqual(self.open(log(light, money[0]), 9)[0], {"03-10:0:M0": 1})
        self.assertEqual(self.open(log(light), 9)[0], {"03-10:2:L": 3})        # alone it is what the night has

    def test_a_rest_of_one_is_no_rest(self):
        self.assertEqual([self.call("fit", n, 3) for n in (2, 3, 4, 5)], [2, 3, 4, 3])

    def test_a_chats_name_leaves_out_what_its_heading_says(self):
        self.assertEqual(self.call("inShort", entry("x", beside=True) | {"name": "the seat map (owner's chat, not a StockAgent task)", "step": None}), "The seat map")
        self.assertEqual(self.call("inShort", entry("x") | {"name": "WEB-1 (part 2)"}), "WEB-1 (part 2)")

    def test_questions_stay_newest_first(self):
        asks = log(entry("m", at="2027-03-10T15:00:00Z", asks=["1?"], lane="decision"), entry("l", at="2027-03-10T20:00:00Z", asks=["2?"], lane="light"))
        self.assertEqual([e["id"] for e in self.view(asks, what="asks")["list"]], ["l", "m"])


class Line(Page):
    """A decision in one line, and what is left for the press."""
    def says(self, text):
        got = self.call("gist", text)
        return got["says"], got["why"]

    def test_the_line_ends_where_the_reason_begins(self):
        for text, line, why in (
                ("The old name of the seat map is kept: nobody reads it, and a new one costs a day.", "The old name of the seat map is kept", "Nobody reads it, and a new one costs a day."),
                ("no second lock is built beside theirs; the first one holds, as the test shows.", "No second lock is built beside theirs", "The first one holds, as the test shows."),
                ("The seat map waits for the new hall in the old town. It opens on 3 May.", "The seat map waits for the new hall in the old town", "It opens on 3 May."),
                ("The new page is built on the branch, because its tests need both of the halls.", "The new page is built on the branch", "Because its tests need both of the halls."),
                ("Accepted on the condition that all of it passes, as main had changed one file.", "Accepted on the condition that all of it passes", "As main had changed one file.")):
            self.assertEqual(self.says(text), (line, why))

    def test_it_says_where_more_than_a_reason_is_left_out(self):
        more = lambda text: self.call("gist", text)["more"]
        self.assertFalse(more("The old name of the seat map is kept: nobody reads it, and a new one costs a day."))
        self.assertTrue(more("The old name of the seat map is kept: nobody reads it. The new one waits for May."))
        self.assertTrue(more("No second lock is built beside theirs; the first one is taken out on Monday."))
        self.assertTrue(more("The seat map waits for the new hall in the old town. It opens on 3 May."))

    def test_a_sentence_that_takes_back_the_first_is_not_cut_off_from_it(self):
        text = "The first map showed the seats of the old hall only. It now shows every hall, and goes before the page of prices, which waits for the end of the month."
        got = self.call("gist", text)
        self.assertEqual((got["says"], got["broken"], got["why"]), ("The first map showed the seats of the old hall only. It now shows every hall, and…", True, text))
        self.assertTrue(self.says("The seat map of the old hall is kept as it is. Button and colour are new, and the prices follow in the month of May, by then.")[0].endswith("as it is"))

    def test_one_that_asks_the_owner_says_so(self):
        asks = lambda text: self.call("gist", text)["asks"]
        self.assertTrue(asks("The seat map of the old hall goes first. Say if the prices should."))
        self.assertTrue(asks("Kept it: that is your call."))
        self.assertTrue(asks("A new page for the prices. It waits for your word."))
        self.assertTrue(asks("Left step 4 alone: it needs your word."))
        self.assertFalse(asks("All as recommended, by your word of 26 March."))
        self.assertFalse(asks("The prices are not read: the standing rule needs your word in the same session."))

    def test_five_words_before_a_colon_are_a_label_and_what_is_left_is_said(self):
        got = self.call("gist", "The cost I have accepted: two of the seats that are held wait a day longer, also where the fall of the price is a real one.")
        self.assertEqual((got["says"], got["broken"]), ("The cost I have accepted: two of the seats that are held wait a day longer, also…", True))
        more = lambda text: self.call("gist", text)["more"]
        self.assertTrue(more("One rare case is filed as a note, not built: such a seat shows a price that is too high."))
        self.assertTrue(more("The cost I have accepted, as the hall had asked for: two of the seats that are held wait a day longer."))
        self.assertFalse(more("One rare case is filed as a note for May: such a seat shows a price that is too high."))

    def test_a_short_one_stands_as_it_is_written(self):
        self.assertEqual(self.says("Kept the old name: nobody reads it."), ("Kept the old name: nobody reads it", None))
        self.assertEqual(self.says("And so on..."), ("And so on...", None))
        self.assertEqual(self.says("The old name of the map is kept: nobody reads it."), ("The old name of the map is kept: nobody reads it", None))
        long = "The seat map keeps the colours that the old hall had on its own printed plan."
        self.assertEqual(self.says(long), (long[:-1], None))

    def test_a_label_before_a_colon_says_nothing_alone(self):
        self.assertEqual(self.says("Left as limits: the push still looks only between two phases; nothing else reads the mark.")[0],
                         "Left as limits: the push still looks only between two phases")

        self.assertEqual(self.says("Accepted on conditions, because this review could only read: the hall was shut.")[0], "Accepted on conditions")       # before another end a few words are enough
        self.assertEqual(self.says("Kept it, because the page of the old hall is read by many: they would miss it.")[0], "Kept it, because the page of the old hall is read by many")

    def test_a_line_is_not_ended_inside_brackets_or_a_quote(self):
        self.assertEqual(self.says("Put the seats of the hall (red; blue; green) on one page: it is read on a phone.")[0], "Put the seats of the hall (red; blue; green) on one page")
        self.assertEqual(self.says('The page of the hall says "it is full: come back" and no more; it was asked for.')[0], 'The page of the hall says "it is full: come back" and no more')

    def test_one_with_no_such_place_is_broken_off_and_says_so_and_the_press_has_all_of_it(self):
        whole = "The seat map of the old hall and the one of the new hall are drawn from the same list of seats, never edited by hand"
        self.assertEqual(self.says(whole), (whole, None))                       # two lines hold it
        text = "The seat map of the old hall and the one of the new hall are drawn from the same list of seats and are never edited by hand by anybody"
        line, why = self.says(text)
        self.assertEqual((line, why), ("The seat map of the old hall and the one of the new hall are drawn from the same…", text))
        self.assertLessEqual(len(line), 86)


class One(Page):
    DATA = {**log(entry("a", took=["The old name of the seat map is kept: nobody reads it at all.", "One page."], asks=["Which colour?"], lane="decision"), entry("b", took=["Yes."], draft=True, remark="nothing is decided")),
            "titles": {"WEB-41": "The menu jumps"}}

    def one(self, ident, chosen=None):
        return self.call("one", self.view(self.DATA, chosen), ident, ["Autopilot", "Build"])

    def test_a_decision_says_its_reason_and_where_it_comes_from(self):
        got = self.one("a.0")
        self.assertEqual((got["badge"][1], got["title"], got["now"]), ("Decision", "The old name of the seat map is kept", "Nobody reads it at all."))
        self.assertEqual(got["facts"], "The menu jumps (WEB-41) · implement · Wed 10 Mar 20:00 · Autopilot · Build")
        self.assertEqual(got["next"], "It belongs to work that touches money or access.")
        self.assertEqual([(p["id"], p["says"], p.get("empty", False)) for p in got["parts"]],
                         [("beside", "1 more in the same summary", False), ("asks", "No answer on record", False), ("summary", "What the session wrote at its end", False)])

    def test_one_that_is_all_said_and_one_only_proposed(self):
        self.assertEqual([self.one("a.1")[k] for k in ("title", "now", "quiet", "long")], ["One page", "That is all that was written about it.", True, False])
        self.assertEqual([self.one("a.0")[k] for k in ("quiet", "long")], [False, False])
        whole = self.call("one", self.view(log(entry("w", took=["The seat map of the old hall and the one of the new hall are drawn from the same list of seats, never edited by hand"]))), "w.0", [])
        self.assertEqual((whole["now"], whole["wants"]), ("", False))                # the title gives its reason itself
        wants = self.call("one", self.view(log(entry("q", took=["The old map goes first. Say if not."]))), "q.0", [])
        self.assertEqual((wants["wants"], next(x["says"] for x in wants["parts"] if x["id"] == "asks")), ("Asks you", "Only in the decision above"))
        text = "The seat map of the old hall and the one of the new hall are drawn from the same list of seats and are never edited by hand by anybody"
        got = self.call("one", self.view(log(entry("t", took=[text]))), "t.0", [])
        self.assertEqual((got["title"], got["long"], got["quiet"]), (text, True, True))              # what was broken off is the title, whole, and is not said twice
        got = self.one("b.0")
        self.assertEqual((got["badge"][1], got["next"]), ("Proposal", "Nothing is decided."))
        self.assertEqual([p["empty"] for p in got["parts"][:2]], [True, True])

    def test_a_filter_hides_none_from_its_address_and_a_wrong_one_finds_none(self):
        self.assertEqual(self.one("a.1", {"q": "zzz"})["title"], "One page")
        for wrong in ("a.2", "a", "zz.0", "a.x", ""):
            self.assertIsNone(self.call("pick", self.view(self.DATA), wrong), wrong)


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
