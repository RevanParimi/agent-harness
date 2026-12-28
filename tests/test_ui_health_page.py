"""What the Health page says and counts (SCR-8): ui/web/healthlogic.js, run in node on what ui/health.py makes of invented logs."""
from __future__ import annotations

import copy
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ui"))
sys.path.insert(0, str(ROOT / "tests"))

import health  # noqa: E402
from test_ui_health import NOW, put  # noqa: E402

LOGIC = ROOT / "ui" / "web" / "healthlogic.js"
RUN = ("const L = require(process.argv[1]);"
       "const [name, ...args] = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
       "const got = L[name](...args); process.stdout.write(JSON.stringify(got === undefined ? null : got))")


def event(kind, at, seen=True, **more):
    return {"kind": kind, "at": at, "seen": seen, **more}


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Page(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            cls.data = health.health_data(put(Path(tmp), [("2027-03-08T03:00:00Z", "- The 01:10 push deployed."), ("2027-03-08T03:00:00Z", "- bbbbbbb: the deploy failed.")]), NOW)

    def view(self, day=None, **more):
        d = copy.deepcopy(self.data)
        for name, value in more.items():
            d[name] = {**d[name], **value} if isinstance(value, dict) and d[name] else value
        run = subprocess.run(["node", "-e", RUN, str(LOGIC)], input=json.dumps(["view", d, day]), capture_output=True, text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def quiet(self, day=None, **more):
        return self.view(day, **{"events": [event("restart", "2027-03-07T03:59:55Z", gap_s=45, memory=800)], "pauses": [], **more})


class Head(Page):
    def test_all_right_says_how_long_without_a_restart(self):
        got = self.quiet()
        self.assertEqual((got["headline"], got["subLine"]), ("The machine is all right.", "Last reading 11:29. 3 days without a restart."))

    def test_what_happened_in_the_last_day_is_said_with_it_and_older_is_not(self):
        say = lambda *events: self.quiet(events=list(events))["headline"]  # noqa: E731
        self.assertEqual(say(event("full", "2027-03-09T08:13:38Z", tasks=700)), "The machine is all right now. In the last 24 hours it came close to its process limit once.")
        self.assertEqual(say(event("full", "2027-03-10T01:00:00Z", tasks=700), event("full", "2027-03-09T08:00:00Z", tasks=700), event("restart", "2027-03-09T07:00:00Z")),
                         "The machine is all right now. In the last 24 hours it restarted and came close to its process limit twice.")
        self.assertEqual(say(event("killed", "2027-03-09T05:59:00Z"), event("link", "2027-03-10T05:00:00Z")), "The machine is all right.")

    def test_what_holds_the_autopilot_goes_before_everything_but_a_log_that_cannot_be_read(self):
        one = event("restart", "2027-03-09T20:00:00Z", seen=False)
        self.assertEqual(self.quiet(events=[one], memory={"used": 5000})["headline"], "The autopilot holds until you have seen this: the machine restarted, 01:30.")
        self.assertEqual([h["kind"] for h in self.view()["holds"]], ["killed"])               # close to the limit with nothing refused is only a warning
        two = [one, event("full", "2027-03-09T08:13:38Z", seen=False, tasks=998, warning=False)]
        self.assertEqual(self.quiet(events=two)["headline"], "The autopilot holds until you have seen 2 events of the machine.")
        self.assertEqual(self.quiet(events=[one], unread=[{"what": "events"}])["headline"], "The machine’s log of events cannot be read, so this page cannot say that it is all right.")
        self.assertEqual(self.quiet(unread=[{"what": "memory"}, {"what": "events"}])["headline"], "The machine’s own logs cannot be read, so this page cannot say that it is all right.")

    def test_a_silent_monitor_is_never_all_right(self):
        self.assertEqual(self.quiet(memory={"at": "2027-03-10T05:55:00Z"})["headline"], "The machine is all right.")
        got = self.quiet(memory={"at": "2027-03-09T05:54:00Z", "used": 5000})
        self.assertEqual(got["headline"], "The machine’s monitor has been silent since Tue 9 Mar, 11:24, so nobody knows whether it is all right.")
        self.assertEqual(got["edges"][0]["old"], "As of Tue 9 Mar, 11:24: nothing newer was read")

    def test_a_process_count_that_nobody_reads_is_never_all_right(self):
        end = "so this page cannot say that the machine is all right."
        self.assertEqual(self.quiet(unread=[{"what": "guard"}], tasks=None)["headline"], f"The log of processes cannot be read, {end}")
        self.assertEqual(self.quiet(tasks=None)["headline"], f"The log of processes holds no reading, {end}")
        self.assertEqual(self.quiet(tasks={"at": "2027-03-10T05:55:00Z"})["headline"], "The machine is all right.")
        self.assertEqual(self.quiet(tasks={"at": "2027-03-10T05:50:00Z", "used": 900})["headline"], f"The process count has not been read since 11:20, {end}")
        self.assertEqual(self.quiet(tasks={"at": "2027-03-10T05:50:00Z"})["subLine"], "Memory was last read at 11:29. 3 days without a restart.")
        self.assertEqual(self.quiet(tasks=None)["subLine"], "Memory was last read at 11:29. 3 days without a restart.")
        self.assertEqual(self.quiet(memory=None)["headline"], f"The log of memory holds no reading, {end}")
        self.assertEqual(self.quiet(disk=None)["headline"], f"The disk cannot be read, {end}")

    def test_close_to_an_edge_now(self):
        self.assertEqual(self.quiet(memory={"used": 4001})["headline"], "Memory is past its warning line now: 4,001 of 7,629 MB.")
        self.assertEqual(self.quiet(memory={"used": 4000})["headline"], "The machine is all right.")
        self.assertEqual(self.quiet(tasks={"used": 701})["headline"], "The machine is close to its process limit now: 701 of 1,000.")
        self.assertEqual(self.quiet(disk={"used": 46000, "limit": 47000})["headline"], "The disk is almost full: 45 of 46 GB.")

    def test_a_pause_now_and_a_push_that_did_not_go_out_are_added(self):
        self.assertEqual(self.quiet(pauses=self.data["pauses"])["headline"], "The machine is all right. The autopilot waits for the usage limit and tries again at 11:40.")
        failed = [p for p in self.data["pushes"] if p["how"] == "failed"]
        self.assertEqual(self.quiet(pushes=failed)["headline"], "The machine is all right. The last push did not go out.")


class Waits(Page):
    def test_what_has_not_gone_out_says_what_it_waits_for(self):
        """Whether the app may go out now is told on the Rules page: here never "the night's window", which it is not."""
        for why, n, says in (("hours", 113, "113 commits wait for the next hours in which the app may go out, as of 10:51."), ("tests", 2, "2 commits wait for the machine: another run of the tests held it, as of 10:51."),
                             ("code", 1, "1 commit waits for the next push of code: documents only, as of 10:51."), (None, 1, "1 commit waits to go out, as of 10:51.")):
            run = subprocess.run(["node", "-e", RUN, str(LOGIC)], input=json.dumps(["waits", {"commits": n, "at": "2027-03-10T05:21:00Z", "why": why}, "2027-03-10T06:00:00Z"]), capture_output=True, text=True, timeout=30)
            self.assertEqual(json.loads(run.stdout), says)


class Now(Page):
    def test_each_edge_has_what_is_used_the_line_and_the_highest_of_a_day(self):
        memory, tasks, disk = self.quiet(disk={"used": 13393, "limit": 46610})["edges"]
        self.assertEqual((memory["says"], round(memory["share"], 3), round(memory["line"]["share"], 3), memory["high"]["said"]), ("1,000 of 7,629 MB", .131, .524, "24-hour high: 1,600, 11:29"))
        self.assertEqual((tasks["says"], tasks["line"]["v"], tasks["high"]["v"], tasks["high"]["said"]), ("250 of 1,000", 700, 700, "24-hour high: 700, Tue 9 Mar, 13:43"))
        self.assertEqual((disk["says"], "high" in disk), ("13 of 46 GB", False))

    def test_what_is_not_recorded_is_said(self):
        got = self.quiet(tasks=None, memory={"limit": None})
        self.assertEqual([e["says"] for e in got["edges"][:2]], ["1,000 MB", "Not recorded"])

    def test_the_last_24_hours_end_with_the_running_quarter(self):
        hours = self.quiet()["series"]["memory"]["hours"]
        self.assertEqual((len(hours), hours[-1]["name"], hours[0]["name"], hours[-1]["v"]), (96, "11:30 to 11:45", "Tue 9 Mar, 11:45 to 12:00", None))
        self.assertEqual([(h["name"], h["v"]) for h in hours if h["v"]], [("Tue 9 Mar, 13:30 to 13:45", 1400), ("Tue 9 Mar, 23:45 to 00:00", 1500), ("00:00 to 00:15", 1100), ("11:15 to 11:30", 1600)])

    def test_every_day_from_the_first_with_a_reading(self):
        got = self.view()["series"]
        self.assertEqual([(d["name"], d["v"], d["marks"]) for d in got["memory"]["days"]], [("Fri 5 Mar", 2157, []), ("Sat 6 Mar", None, []), ("Sun 7 Mar", None, ["restart"]),
                         ("Mon 8 Mar", 1300, ["memory"]), ("Tue 9 Mar", 1500, ["killed"]), ("Today, so far", 1600, [])])
        self.assertEqual(got["tasks"]["days"][0]["name"], "Mon 8 Mar")
        self.assertEqual([d["also"] for d in got["memory"]["days"][-3:]], ["Also that day: memory passed the warning line (10:30).", "Also that day: a process was ended for want of memory (11:30) and close to the process limit (13:43).", ""])

    def test_a_kind_that_came_often_on_a_day_is_said_once(self):
        got = self.quiet(events=[event("restart", f"2027-03-08T0{h}:00:00Z") for h in (7, 5, 4)])["series"]["memory"]["days"][3]
        self.assertEqual((got["marks"], got["also"]), (["restart"] * 3, "Also that day: the machine restarted (3 times)."))

    def test_the_highest_of_all_is_said_with_its_day(self):
        got = self.view()["series"]["memory"]["days"]
        self.assertEqual((got[0]["on"], got[-1]["on"]), ("on Fri 5 Mar", "today"))

    def test_the_process_limit_itself(self):
        one = event("limit", "2027-03-08T04:30:00Z", refused=40737, before=True)
        got = self.quiet(events=[one])
        self.assertEqual((got["events"][0]["title"], got["events"][0]["when"], got["events"][0]["text"], got["events"][0]["fault"], got["counts"]["limit"]),
                         ("The process limit was reached", "Mon 8 Mar, before 10:00", "40,737 starts of a process were refused before the log of processes began.", True, 1))
        self.assertEqual(self.quiet("2027-03-08", events=[one])["headline"], "Mon 8 Mar: the machine reached its process limit once.")
        one = event("limit", "2027-03-10T04:30:00Z", refused=1, before=False)
        self.assertEqual((self.quiet(events=[one])["headline"], self.quiet(events=[one])["events"][0]["text"]),
                         ("The machine is all right now. In the last 24 hours it reached its process limit once.", "1 start of a process was refused."))

    def test_events_in_words(self):
        full, killed, memory, restart = [e for e in self.view()["events"] if e["kind"] != "link"]
        self.assertEqual((full["title"], full["text"], full["when"]), ("Close to the process limit", "700 of 1,000 processes. No single command was large enough to stop, and nothing was refused: a warning only.", "Tue 9 Mar, 13:43"))
        refused = self.quiet(events=[event("full", "2027-03-09T08:13:38Z", seen=False, tasks=998, warning=False)])["events"][0]
        self.assertEqual(refused["text"], "998 of 1,000 processes. The box refused to start something, so the autopilot holds new work and pushes until this is seen.")
        refused = self.quiet(events=[event("full", "2027-03-09T08:13:38Z", tasks=998, warning=False)])["events"][0]
        self.assertTrue(refused["text"].endswith("so the autopilot held new work and pushes until this was seen."))
        self.assertEqual(killed["title"], "A process was ended for want of memory")
        self.assertEqual(memory["text"], "4,100 MB in use; the line was at 4,000 MB.")
        self.assertEqual(restart["text"], "800 MB were in use 45 seconds before. The machine’s log does not say why.")

    OVER = event("over", "2027-03-09T12:13:05Z", memory=4151, line=4000, monitor=3962, monitor_day=3962, within_s=60)

    def test_over_the_warning_line_with_no_warning(self):
        """25 Dec: a bar stood over the line, no mark stood on it, and the page counted no warning. Both logs were right."""
        got = self.quiet(events=[self.OVER])
        self.assertEqual(got["headline"], "The machine is all right now. In the last 24 hours it went over its memory warning line once (no warning was given).")
        self.assertEqual((got["events"][0]["title"], got["events"][0]["text"], got["events"][0]["fault"], got["holds"]), ("Memory went over the warning line; no warning was given",
                         "4,151 MB, over the line of 4,000 MB for less than a minute. The check that gives warnings runs once a minute and saw 3,962 MB at most. This did not hold the autopilot.", True, []))
        self.assertEqual((got["counts"]["over"], got["counts"]["memory"]), (1, 0))
        got = self.quiet("2027-03-09", events=[self.OVER])
        self.assertEqual((got["headline"], got["warned"]), ("Tue 9 Mar: the machine went over its memory warning line once (no warning was given).", 4000))

    def test_what_is_said_of_it_when_less_is_known(self):
        text = lambda **more: self.quiet(events=[{**self.OVER, **more}])["events"][0]["text"].removesuffix(" This did not hold the autopilot.")  # noqa: E731
        rest = " The check that gives warnings runs once a minute and saw 3,962 MB at most."
        self.assertEqual([text(within_s=n) for n in (61, 180, None, 3601)], [f"4,151 MB, over the line of 4,000 MB{how}.{rest}" for how in (" for less than 2 minutes", " for less than 3 minutes", "", "")])
        self.assertEqual(text(monitor=4100), "4,151 MB, over the line of 4,000 MB for less than a minute. The check that gives warnings saw it too, and gave none.")
        begin = "4,151 MB, over the line of 4,000 MB."          # without the monitor's readings the guard's alone stand too far apart: the same event would grow longer
        self.assertEqual(text(monitor=None), f"{begin} The check that gives warnings saw 3,962 MB at most on that day.")
        self.assertEqual(text(monitor=None, monitor_day=None), f"{begin} What the check that gives warnings saw then is no longer kept.")
        self.assertEqual(text(monitor=None, monitor_day=4100), f"{begin} What the check that gives warnings saw then is no longer kept.")

    def test_the_days_highest_and_the_event_are_told_as_one(self):
        d = copy.deepcopy(self.data["days"])
        day = next(x for x in d if x["day"] == "2027-03-09")
        day["memory"] = {"peak": 4151, "at": "2027-03-09T12:13:05Z", "by": []}
        full = event("full", "2027-03-09T08:13:38Z", tasks=700)
        told = lambda *events, key="memory": {k: self.quiet(events=list(events), days=d)["series"][key]["days"][-2][k] for k in ("over", "also")}  # noqa: E731
        self.assertEqual(told(self.OVER), {"over": ", over the warning line; no warning was given", "also": ""})
        self.assertEqual(told(self.OVER, full)["also"], "Also that day: close to the process limit (13:43).")
        self.assertEqual(told(self.OVER, key="tasks"), {"over": "", "also": "Also that day: memory went over the warning line; no warning was given (17:43)."})
        self.assertEqual(told({**self.OVER, "at": "2027-03-09T10:00:00Z"}), {"over": "", "also": "Also that day: memory went over the warning line; no warning was given (15:30)."})      # another reading than the highest
        self.assertEqual((self.quiet("2027-03-09", events=[self.OVER], days=d)["over"], self.quiet("2027-03-09", events=[], days=d)["over"]), (", over the warning line; no warning was given", ""))

    def test_each_chart_has_the_marks_of_its_own_measure(self):
        """A mark for processes on a bar of memory looked like a warning of memory far below its line."""
        events = [event(k, "2027-03-09T12:13:05Z", memory=4151, line=4000, monitor=1, refused=1) for k in ("over", "memory", "full", "limit", "killed", "stopped", "restart", "link")]
        got = self.quiet(events=events)
        self.assertEqual([got["series"][key]["days"][-2]["marks"] for key in ("memory", "tasks")], [["killed", "restart", "memory", "over"], ["limit", "stopped", "restart", "full"]])
        self.assertTrue(got["headline"].endswith("passed its memory warning once and went over its memory warning line once (no warning was given)."))

    def test_since_when_a_reading_over_the_line_can_be_known(self):
        got = self.quiet(events=[event("limit", "2027-03-07T01:33:00Z", refused=4)])          # an older event of the process limit says nothing of the memory
        self.assertEqual((got["read"], got["watched"], self.quiet(tasks_from=None)["read"]), ("2027-03-08", "2027-03-07", None))

    def test_a_link_that_broke_off_twice_in_a_minute_is_one_row(self):
        events = [event("link", "2027-03-09T20:01:00Z"), event("link", "2027-03-09T20:00:00Z"), event("link", "2027-03-09T10:00:00Z")]
        self.assertEqual([(e["title"], e["when"]) for e in self.quiet(events=events)["events"]], [("The link to the Claude app broke off, twice", "01:30"), ("The link to the Claude app broke off", "Tue 9 Mar, 15:30")])

    def test_pushes_in_words(self):
        got = self.view()["pushes"]
        self.assertEqual([(p["mark"][1], p["name"], p["took"], p["left"]) for p in got], [("Not recorded", "5 commits", None, 0), ("Not started", "A push", None, 0), ("Too late", "3 commits", 31, 0),
                         ("A test failed", "3 commits", 30, 0), ("Went out", "1 commit", 40, 2), ("Went out", "12 commits", 30, 0)])
        self.assertEqual(got[1]["text"], "Unfinished files in the work folder.")
        self.assertEqual(self.view()["deploys"], {"of": 2, "known": 2, "up": 1})

    def test_since_when_the_process_limit_is_on_record(self):
        self.assertEqual(self.quiet()["watched"], "2027-03-08")
        self.assertEqual(self.quiet(events=[event("limit", "2027-03-07T01:33:00Z", refused=4)])["watched"], "2027-03-07")          # the log has moved on, the event was kept
        self.assertIsNone(self.quiet(events=[], tasks_from=None)["watched"])

    def test_a_push_that_a_session_sent(self):
        push = {"how": "out", "began": "2027-03-09T21:00:00Z", "at": "2027-03-09T21:00:00Z", "commits": 2, "sha": "c" * 40, "by": "session"}
        got = self.view(pushes=[push])["pushes"][0]
        self.assertEqual((got["mark"], got["text"], got["took"], got["sha"]), (["done", "Went out"], "Sent by a session, not the autopilot.", None, "ccccccc"))

    def test_a_push_is_being_tested_only_while_that_can_be_so(self):
        began = lambda t: self.view(pushes=[{"how": None, "began": t, "at": None, "commits": 2, "sha": "a"}])["pushes"][0]["how"]  # noqa: E731
        self.assertEqual((began("2027-03-10T05:00:00Z"), began("2027-03-10T04:00:00Z")), ("going", "none"))

    def test_the_time_the_usage_limit_took_by_day(self):
        got = self.view()
        self.assertEqual([(p["name"], p["v"], p["n"]) for p in got["paused"] if p["v"]], [("Sun 7 Mar", 30, 1), ("Mon 8 Mar", 20, 0), ("Today, so far", 20, 1)])
        self.assertEqual([p["minutes"] for p in got["pauses"]], [20, 50])

    def test_a_pause_that_ends_on_another_day_says_which(self):
        got = self.view()["pauses"]
        self.assertEqual((got[1]["when"], got[1]["until"]), ("Sun 7 Mar, 23:30", "Mon 8 Mar, 00:20"))
        over = self.view(pauses=[{"start": "2027-03-09T18:00:00Z", "end": "2027-03-09T19:00:00Z", "account": "a", "going": False}, {"start": "2027-03-08T08:00:00Z", "end": "2027-03-08T09:00:00Z", "account": "a", "going": False}])["pauses"]
        self.assertEqual([(p["when"], p["until"]) for p in over], [("Tue 9 Mar, 23:30", "today, 00:30"), ("Mon 8 Mar, 13:30", "14:30")])


class Day(Page):
    def test_a_day_has_only_its_own(self):
        got = self.view("2027-03-08")
        self.assertEqual((got["earlier"], got["later"]), ("2027-03-07", "2027-03-09"))
        self.assertEqual(got["headline"], "Mon 8 Mar: the machine passed its memory warning once.")
        self.assertEqual(got["subLine"], "The usage limit held the autopilot for 20m. 2 pushes went out.")
        self.assertEqual(([e["kind"] for e in got["events"]], [p["how"] for p in got["pushes"]], len(got["pauses"])), (["memory"], ["closed", "failed", "out", "out"], 1))
        self.assertEqual([(h["name"], h["v"]) for h in got["series"]["tasks"]["hours"] if h["v"]], [("10:00 to 10:15", 160)])

    def test_today_a_day_before_the_logs_and_a_day_that_no_log_reaches(self):
        self.assertEqual(self.quiet("2027-03-10")["headline"], "Today: no trouble of the machine on record.")
        self.assertIsNone(self.quiet("2027-03-10")["later"])
        self.assertEqual(self.quiet("2027-03-05")["headline"], "Fri 5 Mar: the log of the machine’s events begins later.")
        self.assertEqual(self.quiet("2027-03-07", events=[])["headline"], "Sun 7 Mar: no trouble of the machine on record; the log of processes does not reach this day.")
        self.assertEqual(self.quiet("2027-03-08", events=[])["headline"], "Mon 8 Mar: no trouble of the machine on record.")
        far = self.quiet("2026-03-05")
        self.assertEqual((far["headline"], far["earlier"], far["later"]), ("No log of the machine reaches 5 March.", None, None))

    def test_a_day_is_not_called_quiet_when_a_log_cannot_be_read(self):
        self.assertEqual(self.quiet("2027-03-08", unread=[{"what": "events"}], events=[])["headline"], "Mon 8 Mar: the log of the machine’s events cannot be read.")
        self.assertEqual(self.quiet("2027-03-08", unread=[{"what": "guard"}])["headline"], "Mon 8 Mar: no trouble of the machine on record, but the log of processes cannot be read.")

    def test_a_day_has_the_warning_line_that_held_then(self):
        line = lambda *e, day="2027-03-08": self.quiet(day, events=list(e))["warned"]  # noqa: E731
        self.assertEqual(line(event("memory", "2027-03-08T05:00:00Z", memory=2600, line=2500)), 2500)
        self.assertEqual((line(event("memory", "2027-03-07T05:00:00Z", memory=2600, line=2500)), line(event("memory", "2027-03-08T05:00:00Z", memory=2600, line=None))), (None, None))

    def test_a_highest_whose_own_reading_is_gone_is_marked_so(self):
        gone = lambda day: self.quiet(day)["gone"]  # noqa: E731
        self.assertEqual((gone("2027-03-09"), gone("2027-03-05")), ({"memory": False, "tasks": False}, {"memory": True, "tasks": False}))
        d = copy.deepcopy(self.data["quarters"])
        d["2027-03-09"]["memory"][95] = None                    # the reading of 23:59
        self.assertEqual(self.quiet("2027-03-09", quarters=d)["gone"], {"memory": True, "tasks": False})

    def test_now_leads_back_to_today(self):
        got = self.view()
        self.assertEqual((got["earlier"], got["later"]), ("2027-03-10", None))


if __name__ == "__main__":
    unittest.main()
