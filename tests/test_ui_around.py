"""What Tonight takes from the plan, the receipts and the runner's lines (FIN-1): ui/around.py on an invented plan, log and git repository."""
from __future__ import annotations

import json
import sys
import threading
import unittest
from datetime import timedelta
from http.client import HTTPConnection
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ui"))
sys.path.insert(0, str(ROOT / "tests"))

import around  # noqa: E402
import health  # noqa: E402
import night  # noqa: E402
import server  # noqa: E402
from test_ui_plan import state, task  # noqa: E402
from test_ui_receipts import NOW, Proven  # noqa: E402


class Around(Proven):
    def setUp(self):
        super().setUp()
        around._last.clear()
        self.places = health.Places(self.harness.path, product=self.product.path)
        self.places.runner.write_text("2027-03-10 11:20 IST  push: 7 commit(s) wait for a job-free window\n")
        self.plan_is(task("WEB-41", "done", title="The `menu` jumps", production_verification={"status": "pending"}), task("WEB-42", "done", production_verification={"status": "verified"}),
                     task("WEB-43", "blocked", blocked_reason="Waits for the owner's word: blue or green?"), task("WEB-44", "blocked", blocked_reason="Waits for a part."),
                     pending_production_checks=[{"id": "W1", "story": "WEB-42", "status": "pending", "check": "The owner looks at the menu."}, {"id": "W2", "story": "WEB-42", "status": "pending", "check": "Read the count."}])

    def make(self):
        return around.make(self.path, self.plan, self.places, NOW)

    def test_each_task_has_its_title_and_whether_it_went_out(self):
        self.product.commit("WEB-42: a green menu", "app/green.py")
        self.product.push("2027-03-10T11:00:00Z")
        self.product.commit("WEB-41: a blue menu", "app/blue.py")
        got = self.make()["tasks"]
        self.assertEqual({k: got["WEB-41"][k] for k in ("title", "push", "live")}, {"title": "The menu jumps", "push": "waits", "live": "waits"})
        self.assertEqual((got["WEB-42"]["push"], got["WEB-42"]["live"]), ("pushed", "seen"))
        self.assertEqual([got[f"WEB-{n}"]["done"] for n in (41, 42, 43)], [True, True, False])
        self.assertEqual(got["WEB-43"]["push"], None)            # not begun: a title, and no receipt

    def test_what_waits_for_the_owner_is_counted_as_tasks_counts_it(self):
        self.assertEqual(self.make()["open"], {"words": 1, "checks": 1, "recent": 0, "due": None})

    def test_the_checks_due_within_seven_days_are_told_apart_with_their_last_day(self):
        def due(*days, whose="The owner looks."):
            self.plan_is(task("WEB-42", "done"), pending_production_checks=[{"id": f"W{i}", "story": "WEB-42", "status": "pending", "check": whose, "due_ist": f"deadline {d:%d %b %Y}"} for i, d in enumerate(days)])
            return self.make()["open"]["due"]
        today = NOW.astimezone(night.IST).date()
        day = lambda n: today + timedelta(days=n)  # noqa: E731
        self.assertEqual(due(day(3), day(7), day(8)), {"count": 2, "by": day(7).isoformat()})
        self.assertEqual(due(day(-2), day(1)), {"count": 2, "by": day(1).isoformat()})
        self.assertIsNone(due(day(8)))
        self.assertIsNone(due(day(1), whose="Read the count."))

    def test_a_recent_question_is_one_that_decisions_calls_so(self):
        self.phase("p1", "2027-03-18T14:00:00Z", "2027-03-18T15:00:00Z")
        self.summary("p1", "2027-03-18T15:00:00Z", "WEB-41 · implement · light · done", "WEB-41", needs="- Blue or green?")
        self.phase("p0", "2027-01-18T14:00:00Z", "2027-01-18T15:00:00Z")
        self.summary("p0", "2027-01-18T15:00:00Z", "WEB-9 · implement · light · done", "WEB-9", needs="- Old one?")
        self.assertEqual(self.make()["open"]["recent"], 1)

    def test_the_commits_that_wait_are_healths(self):
        self.assertEqual(self.make()["commits"], 7)
        self.assertEqual(health.health_data(self.places, NOW)["waiting"]["commits"], 7)
        self.places.runner.write_text("2027-03-10 11:20 IST  pushed 7 commit(s) to main\n")
        self.assertIsNone(self.make()["commits"])

    def test_without_the_runners_lines_the_rest_is_still_told(self):
        self.places.runner.unlink()
        got = self.make()
        self.assertIsNone(got["commits"])
        self.assertIn("WEB-41", got["tasks"])

    def test_a_night_gets_only_its_own_tasks_and_nothing_while_nothing_is_known(self):
        self.assertIsNone(around.of(self.path, self.plan, ["WEB-41"]))
        self.make()
        got = around.of(self.path, self.plan, ["WEB-41", "WEB-99", None])
        self.assertEqual(list(got["tasks"]), ["WEB-41"])
        self.assertEqual(got["open"]["words"], 1)

    def test_a_plan_that_cannot_be_read_any_more_is_forgotten_not_told_as_if_it_were_so(self):
        self.make()
        self.plan.write_text("{")
        with self.assertRaises(ValueError):
            self.make()
        self.assertIsNone(around.of(self.path, self.plan, ["WEB-41"]))

    def test_the_night_brings_it_along_and_does_not_wait_for_it(self):
        self.phase("p1", "2027-03-10T14:00:00Z", "2027-03-10T15:00:00Z")
        self.summary("p1", "2027-03-10T15:00:00Z", "WEB-41 · implement · light · done", "WEB-41")
        httpd = server.make_server(0, db=self.path, plan_file=self.plan)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)

        def ask():
            conn = HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=20)
            conn.request("GET", "/night.json?night=2027-03-10")
            return json.loads(conn.getresponse().read())["around"]

        self.assertIsNone(ask())
        self.make()
        self.assertEqual(ask()["tasks"]["WEB-41"]["title"], "The menu jumps")

    def test_the_server_looks_for_a_change_of_the_plan_too_also_when_it_is_gone(self):
        before = server.changed(self.plan)
        self.assertIsNotNone(before)
        self.plan.unlink()
        self.assertIsNone(server.changed(self.plan))


if __name__ == "__main__":
    unittest.main()
