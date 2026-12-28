"""Sessions, Cost, Decisions and Trends call a task by its title, its id after it (SCR-15): what the server sends, and what the pages say. An invented plan and log."""
from __future__ import annotations

import json
import shutil
import subprocess
import sys
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ui"))
sys.path.insert(0, str(ROOT / "tests"))

import around  # noqa: E402
import server  # noqa: E402
import test_ui_cost_page as cost_page  # noqa: E402
import test_ui_decisions_page as decisions_page  # noqa: E402
import test_ui_sessions_page as sessions_page  # noqa: E402
import test_ui_trends_page as trends_page  # noqa: E402
from test_ui_plan import task  # noqa: E402
from test_ui_receipts import Proven  # noqa: E402

LONG = "The words that let an announcement change the menu are read more exactly than before"
TITLES = {"WEB-41": "The menu jumps", "API-9": LONG, "WEB-9": LONG}


class Sent(Proven):
    def setUp(self):
        super().setUp()
        around._last.clear()                 # nothing was made ahead: the titles do not wait for that
        self.plan_is(task("WEB-41", "done", title="The `menu` **jumps**"), task("WEB-42", "done", title="Not in the log"), task("WEB-43", "todo", title="WEB-43"))
        for n, story in enumerate(("WEB-41", "WEB-43", "API-9")):
            self.phase(f"p{n}", f"2025-03-10T1{n}:00:00Z", f"2025-03-10T1{n}:30:00Z")
            self.summary(f"p{n}", f"2025-03-10T1{n}:30:00Z", f"{story} · implement · light · done", story, needs="- Blue or green?")
        self.add("meta", key="last_collect", value="2025-03-10T14:00:00Z")
        self.httpd = server.make_server(0, db=self.path, plan_file=self.plan)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def ask(self, address):
        conn = HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=20)
        conn.request("GET", "/" + address)
        return json.loads(conn.getresponse().read())

    def test_the_very_first_answer_has_the_titles_of_the_tasks_it_names_and_no_others(self):
        for page in ("sessions", "cost", "decisions"):
            for address in (f"{page}.json?first=1", f"{page}.json"):
                with self.subTest(address):
                    self.assertEqual(self.ask(address)["titles"], {"WEB-41": "The menu jumps"})        # one that only repeats its id is none

    def test_an_answer_that_nothing_changed_stays_as_small_as_it_was(self):
        seen = self.ask("decisions.json")["collected_at"]
        for page in ("sessions", "cost", "decisions"):
            got = self.ask(f"{page}.json?seen={seen}")
            self.assertEqual((got["same"], "titles" in got), (True, False))

    def test_one_session_has_its_tasks_title(self):
        self.assertEqual([self.ask(f"session.json?id=p{n}")["title"] for n in range(3)], ["The menu jumps", None, None])

    def test_a_plan_that_cannot_be_read_leaves_the_ids_and_the_page(self):
        for broken in ("{", '{"tasks": [{"title": "no id"}]}', None):
            if broken is None:
                self.plan.unlink()
            else:
                self.plan.write_text(broken)
            with self.subTest(broken):
                got = self.ask("sessions.json")
                self.assertEqual((got["titles"], len(got["sessions"])), ({}, 3))
                self.assertIsNone(self.ask("session.json?id=p0")["title"])

    def test_a_new_title_is_there_at_the_next_answer(self):
        self.ask("sessions.json")
        self.plan_is(task("WEB-41", "done", title="The menu stands still"))
        self.assertEqual(self.ask("sessions.json")["titles"], {"WEB-41": "The menu stands still"})


class Sessions(sessions_page.Page):
    DATA = {**sessions_page.log(sessions_page.session("a"), sessions_page.session("b", story="API-9", peak=300000), sessions_page.session("c", story="WEB-7")), "titles": TITLES}

    def test_the_headline_of_a_task_names_it_and_the_id_stands_under_it(self):
        got = self.view(self.DATA, {"story": "WEB-41"})
        self.assertEqual(got["headline"], "1 session of “The menu jumps”. None went over the 200K budget.")
        self.assertTrue(got["subLine"].startswith("WEB-41 · 1 by the autopilot."), got["subLine"])
        self.assertEqual(self.view(self.DATA, {"story": "WEB-41"}, night="2027-03-10")["headline"],
                         "1 session of “The menu jumps” on the night of 10 March. None went over the 200K budget.")
        self.assertEqual(self.view(self.DATA, {"story": "API-9"})["headline"],
                         "1 session of “The words that let an announcement change the menu are read …”. It went over the 200K budget.")

    def test_a_task_without_a_title_keeps_its_id(self):
        got = self.view(self.DATA, {"story": "WEB-7"})
        self.assertEqual(got["headline"], "1 session of WEB-7. None went over the 200K budget.")
        self.assertTrue(got["subLine"].startswith("1 by the autopilot."), got["subLine"])
        self.assertEqual(self.view(sessions_page.log(sessions_page.session("a")), {"story": "WEB-41"})["headline"], "1 session of WEB-41. None went over the 200K budget.")

    def test_with_another_choice_beside_it_the_sessions_match(self):
        self.assertEqual(self.view(self.DATA, {"story": "WEB-41", "work": ["build"]})["headline"], "1 session matches. None went over the 200K budget.")

    def test_the_search_finds_a_task_by_its_title_and_the_counts_follow(self):
        got = self.view(self.DATA, {"q": "MENU jumps"})
        self.assertEqual([s["id"] for s in got["sessions"]], ["a"])
        self.assertEqual([o["count"] for o in got["facets"]["work"] if o["key"] == "build"], [1])
        self.assertEqual(self.ids(self.DATA, {"q": "web-41"}), ["a"])

    def test_the_figures_are_said_of_the_session_never_of_its_task(self):
        for peak, says in ((150000, "stayed within the budget, at 150K."), (217000, "grew to 217K, 17K past the budget.")):       # two sessions of one task
            self.assertEqual(self.call("one", sessions_page.detail(peak=peak, filled=[], title="The menu jumps"))["headline"], f"“The menu jumps”: this session {says}")
        self.assertEqual(self.call("one", sessions_page.detail(peak=150000, filled=[], title=None, kind="manual"))["headline"], "WEB-41: this chat stayed within the budget, at 150K.")

    def test_on_a_phone_a_titled_headline_leaves_what_filled_it_to_its_panel(self):
        both = [self.call("one", sessions_page.detail(title="The menu jumps"), short)["headline"] for short in (False, True)]
        self.assertEqual(both, ["“The menu jumps”: this session grew to 383K, 183K past the budget. The files it read filled most of it.",
                                "“The menu jumps”: this session grew to 383K, 183K past the budget."])

    def test_one_session_is_called_by_the_title_of_its_task(self):
        say = lambda **more: self.call("one", sessions_page.detail(filled=[], **more))["headline"]  # noqa: E731
        self.assertEqual(say(title="The menu jumps"), "“The menu jumps”: this session grew to 383K, 183K past the budget.")
        self.assertEqual(say(title=LONG), "“The words that let an announcement change the menu are read …”: this session grew to 383K, 183K past the budget.")
        self.assertEqual(say(title=None), "WEB-41: this session grew to 383K, 183K past the budget.")
        self.assertEqual(say(title=None, story=None), "This session grew to 383K, 183K past the budget.")


class Cost(cost_page.Page):
    DATA = {**cost_page.FIVE, "titles": TITLES}

    def test_the_headline_of_a_task_names_it_and_the_id_stands_under_it(self):
        got = self.view(self.DATA, {"story": "WEB-41"})
        self.assertEqual(got["headline"], "“The menu jumps” used 5.0M tokens, 50% of all.")
        self.assertTrue(got["subLine"].startswith("WEB-41 · $"), got["subLine"])
        plain = self.view(cost_page.FIVE, {"story": "WEB-41"})
        self.assertEqual(plain["headline"], "WEB-41 used 5.0M tokens, 50% of all.")
        self.assertTrue(plain["subLine"].startswith("$"), plain["subLine"])
        self.assertFalse(self.view(self.DATA)["subLine"].startswith("WEB"))

    def test_the_search_finds_a_task_by_its_title(self):
        self.assertEqual(self.view(self.DATA, {"q": "menu jumps"})["total"], 5_000_000)
        gone = {**self.DATA, "sessions": [*self.DATA["sessions"], cost_page.session("g", recorded=False)]}
        self.assertEqual(self.view(gone, {"q": "menu jumps"})["missing"], 1)


class Decisions(decisions_page.Page):
    DATA = {**decisions_page.ALL, "titles": TITLES}

    def test_the_headline_of_a_task_names_it_and_the_id_stands_under_it(self):
        got = self.view(self.DATA, {"story": "WEB-41"})
        self.assertEqual(got["headline"], "“The menu jumps”: 3 decisions and 2 questions.")
        self.assertTrue(got["subLine"].startswith("WEB-41 · 4 decisions since"), got["subLine"])
        self.assertEqual(self.view(chosen={"story": "WEB-41"})["headline"], "WEB-41: 3 decisions and 2 questions.")
        self.assertTrue(self.view(self.DATA)["subLine"].startswith("4 decisions since"))

    def test_a_word_of_the_title_counts_for_every_decision_of_the_task(self):
        got = self.view(self.DATA, {"q": "jumps kept"})
        self.assertEqual([(e["id"], e["texts"]) for e in got["list"]], [("a", ["Kept the old name: nobody reads it."])])
        self.assertEqual((got["took"], self.view(chosen={"q": "jumps"})["took"]), (1, 0))

    def test_what_closed_a_question_is_called_by_its_title(self):
        done = decisions_page.DONE
        self.assertEqual(self.call("became", done, TITLES), "Not asked again by this task, Wed 10 Mar 20:00.")
        other = {**done, "asks": {**done["asks"], "then": {**done["asks"]["then"], "name": "API-9", "named": True}}}
        self.assertEqual(self.call("became", other, TITLES), "Settled by “The words that let an announcement change the menu are read …” (API-9), Wed 10 Mar 20:00.")
        chat = {**done, "story": "Manual chat (account a)", "asks": {**done["asks"], "then": {**done["asks"]["then"], "name": "Manual chat (account a)"}}}
        self.assertEqual(self.call("became", chat, TITLES), "Not asked again by Manual chat (account a), Wed 10 Mar 20:00.")
        self.assertEqual(self.call("became", other, {}), "Settled by API-9, Wed 10 Mar 20:00.")


class Trends(trends_page.Page):
    DATA = {**trends_page.log([trends_page.ses("a", "2027-03-29", "WEB-1"), trends_page.ses("b", "2027-03-29", "FIX-2")]), "titles": {"WEB-1": "A fix-me list", "FIX-2": "The menu jumps"}}

    def finished(self, q):
        return [t["story"] for t in self.view(self.DATA, {"q": q}, "2027-03-29")["week"]["tasks"]]

    def test_the_search_finds_a_task_by_its_title_but_a_kind_of_task_by_its_id_alone(self):
        self.assertEqual((self.finished("menu j"), self.finished("fix-m"), self.finished("fix-")), (["FIX-2"], ["WEB-1"], ["FIX-2"]))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Cut(unittest.TestCase):
    def test_a_title_is_cut_at_a_word_and_only_past_seventy_letters(self):
        run = "const L = require(process.argv[1]); process.stdout.write(JSON.stringify(JSON.parse(process.argv[2]).map(L.cutName)))"
        got = json.loads(subprocess.run(["node", "-e", run, str(ROOT / "ui/web/logic.js"), json.dumps(["a" * 65 + " bcd", "a" * 57 + " bc " + "d" * 10, LONG])], capture_output=True, text=True, check=True).stdout)
        self.assertEqual(got, ["a" * 65 + " bcd", "a" * 57 + " …", "The words that let an announcement change the menu are read …"])


if __name__ == "__main__":
    unittest.main()
