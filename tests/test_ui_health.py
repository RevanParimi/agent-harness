"""The Health page's data (SCR-8): ui/health.py on invented box logs, and the runner's lines as night.py reads them."""
from __future__ import annotations

import contextlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "ui"))

import agentlog  # noqa: E402
import health  # noqa: E402
import night  # noqa: E402
import server  # noqa: E402

NOW = datetime(2027, 3, 10, 6, 0, tzinfo=timezone.utc)          # Wed 11:30 IST
CHAT = "/home/x/.local/bin/claude --remote-control Autopilot 7 · 0310-1100-p7 · opus · a --pe"


def sample(when, anon, cur=2000, file=600, *lines):
    return "\n".join([f"== 2027-03-{when}Z cur={cur}MB anon={anon}MB file={file}MB slab=90MB", *lines]) + "\n"


def guard(when, tasks, anon, top="editor=34, claude chat=20", kind="SAMPLE"):
    return f"2027-03-{when} IST  {kind} tasks={tasks} anon={anon}MB refused=0 top: {top}\n"


MEMORY = ("B\n256344   03:32:58 /cut/off\n"                                          # the log is cut at its start, in the middle of a line
          + sample("09T05:00:00", 900) + sample("09T18:29:00", 1500, 3000, 900, f"921600   01:00 {CHAT}", "512000 00:10 python3 -I /a/b/seen.py x", "307200 00:10 python3 -I /a/b/seen.py x")
          + sample("09T18:31:00", 1100) + sample("10T05:59:00", 1000, 2500, 700, "junk line"))
GUARD_OLD = guard("08 10:00:00", 150, 1300) + guard("08 10:01:00", 160, 1200)
GUARD = (guard("09 13:43:38", 700, 1400, "chrome about:blank=200, chrome-headless-shell --type=x=350, python pytest=60, editor=34, claude chat=20", "HIGH")
         + "2027-03-09 13:44:00 IST  LINK_NOTE a something tasks=999 anon=9999MB\n" + guard("10 11:29:30", 250, 1600))
EVENTS = """2027-03-07T04:00:00Z BOOT pid1_up=5s oom_kill=0 last_sample_before=[2027-03-07T03:59:10Z cur=2000MB anon=800MB file=1MB]
2027-03-08T04:00:00Z BOOT pid1_up=86405s oom_kill=0 last_sample_before=[2027-03-08T03:59:10Z cur=2000MB anon=700MB file=1MB]
2027-03-08T05:00:00Z ANOMALY anon=4100MB > 4000MB
200056   20:06:49 something
2027-03-09T06:00:00Z OOM_KILL count=2 (was 0) cur=7000MB anon=4200MB
2027-03-09T20:00:00Z RC_EXIT code=0
"""
GUARD_EVENTS = "2027-03-09T08:13:38Z TASK_LIMIT tasks=700 no single runaway command to end; incidents/x.txt\n"
RUNNER = """2027-03-07 23:00 IST  runner started on account b (at most 6 phases)
2027-03-07 23:01 IST  phase 1 started: 0307-2301-p1 on opus, effort xhigh, account b (Claude app: 'x')
2027-03-07 23:30 IST  usage limit; trying again in 30 min
2027-03-08 00:00 IST  usage limit; trying again in 30 min
2027-03-08 00:20 IST  phase 1 started: 0307-2301-p1 on opus, effort xhigh, account a (Claude app: 'x')
2027-03-08 00:40 IST  push: full suite on aaaaaaa before pushing 12 commit(s)
2027-03-08 01:10 IST  pushed 12 commit(s) to main
2027-03-08 02:00 IST  push: full suite on bbbbbbb before pushing 1 commit(s), in the clean copy
2027-03-08 02:40 IST  pushed 1 commit(s) to main (bbbbbbb); stayed behind: 2 unfinished file(s): a.py, b.py
2027-03-08 03:00 IST  push: full suite on ccccccc before pushing 3 commit(s)
2027-03-08 03:30 IST  push: suite failed; not pushed (autopilot/last_suite.log)
2027-03-08 05:50 IST  push: full suite on ddddddd before pushing 3 commit(s)
2027-03-08 06:21 IST  push: the window closed during the suite; next window
2027-03-08 09:00 IST  push: 3 commit(s) wait for a job-free window
2027-03-09 01:00 IST  push: uncommitted changes in the checkout; next time
2027-03-09 02:00 IST  push: full suite on eeeeeee before pushing 5 commit(s)
2027-03-09 05:00 IST  phase 4 ended: DONE
2027-03-10 01:10 IST  push: 6 commit(s) wait for a job-free window
2027-03-10 11:10 IST  usage limit; trying again in 30 min
"""
DAILY = """### 2027-03-06 10:00 IST · a summary that names ### Box health 2027-03-06 (IST day) · peak anon 9 MB
### Box health 2027-03-05 (IST day) · peak anon 2,157 MB at 18:50 IST (722 samples, from 11:59 IST) · OOM kills 0 · restarts 1 · x
### Box health 2027-03-06 (IST day) · peak anon: no samples for this day in mem.log, so the counts may miss events · x
### Box health 2027-03-08 (IST day) · peak anon 1,250 MB at 09:00 IST (1,440 samples) · OOM kills 0 · x
"""


def put(folder: Path, notes=(), **more) -> health.Places:
    """The invented logs, each in its place; `more` replaces one (None: it is not there)."""
    harness, box, cgroup = folder / "autopilot", folder / "devbox", folder / "cgroup"
    for d in (harness / "taskguard", harness / "logs", box, cgroup):
        d.mkdir(parents=True, exist_ok=True)
    files = {"memory": (box / "mem.log", MEMORY), "events": (box / "events.log", EVENTS), "monitor": (box / "memlog.sh", "ANON_WARN_MB=${ANON_WARN_MB:-4000}   # x\n"),
             "guard_old": (harness / "taskguard" / "guard.log.1", GUARD_OLD), "guard": (harness / "taskguard" / "guard.log", GUARD),
             "guard_events": (harness / "taskguard" / "events.log", GUARD_EVENTS), "runner": (harness / "autopilot.log", RUNNER), "daily": (folder / "SESSION_LOG.md", DAILY),
             "seen": (harness / "box-events.json", json.dumps({"recorded": {}, "seen": {"through": int(datetime(2027, 3, 9, 6, 0, tzinfo=timezone.utc).timestamp()), "at": [], "restarts": [int(datetime(2027, 3, 7, 3, 59, 55, tzinfo=timezone.utc).timestamp())]}})),
             "limit": (cgroup / "memory.max", "8000000000\n"), "pids": (cgroup / "pids.max", "1000\n")}
    for name, (path, text) in files.items():
        text = more.get(name, text)
        if text is not None:
            path.write_text(text)
    db = sqlite3.connect(harness / "logs" / "harness.db")
    db.executescript(agentlog.TABLES)
    db.executemany("INSERT INTO summaries(id, ts, title, story, run_id, body) VALUES (?, ?, 't', 's', NULL, ?)", [(str(i), ts, body) for i, (ts, body) in enumerate(notes)])
    db.commit()
    db.close()
    product = folder / "product"
    subprocess.run(["git", "init", "-q", str(product)], check=True, timeout=30)
    return health.Places(harness, box=box, cgroup=cgroup, product=product)


def sent(product: Path, *steps) -> list[str]:
    """Commits and where origin/main then was, as git itself keeps it: (when, commits, how)."""
    heads = []
    for when, count, how in steps:
        env = {**os.environ, **{f"GIT_{who}_{what}": v for who in ("AUTHOR", "COMMITTER") for what, v in (("NAME", "x"), ("EMAIL", "x@example.org"), ("DATE", when))}}
        run = lambda *a: subprocess.run(["git", "-C", str(product), *a], env=env, check=True, capture_output=True, text=True, timeout=30).stdout.strip()  # noqa: E731
        for _ in range(count):
            run("commit", "-q", "--allow-empty", "-m", "x")
        run("update-ref", "--create-reflog", "-m", how, "refs/remotes/origin/main", "HEAD")
        heads.append(run("rev-parse", "HEAD"))
    return heads


class Health(unittest.TestCase):
    def read(self, notes=(), now=NOW, **more):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.places = put(Path(tmp.name), notes, **more)
        self.got = health.health_data(self.places, now)
        self.days = {d["day"][5:]: d for d in self.got["days"]}
        return self.got

    # --- now
    def test_now_is_the_newest_sample_against_the_boxs_own_limits(self):
        got = self.read()
        self.assertEqual(got["memory"], {"at": "2027-03-10T05:59:00Z", "used": 1000, "all": 2500, "cache": 700, "limit": 7629, "warn": 4000, "high_24h": {"v": 1600, "at": "2027-03-10T05:59:30Z"}})
        self.assertEqual(got["tasks"], {"at": "2027-03-10T05:59:30Z", "used": 250, "limit": 1000, "high": 500, "act": 700, "high_24h": {"v": 700, "at": "2027-03-09T08:13:38Z"}})
        self.assertTrue(0 < got["disk"]["used"] < got["disk"]["limit"])
        self.assertEqual(got["unread"], [])

    def test_a_limit_that_is_not_set_is_not_known(self):
        got = self.read(limit="max\n", pids=None, monitor="nothing\n")
        self.assertEqual((got["memory"]["limit"], got["memory"]["warn"], got["tasks"]["limit"]), (None, None, None))

    # --- the days
    def test_a_days_peak_is_the_highest_reading_of_all_that_were_taken(self):
        self.read()
        peak = lambda d, k="memory": (self.days[d][k] or {}).get("peak")  # noqa: E731
        self.assertEqual([peak(d) for d in ("03-05", "03-06", "03-07", "03-08", "03-09", "03-10")], [2157, None, None, 1300, 1500, 1600])      # the daily line; none; none; the guard; the monitor; the guard
        self.assertEqual([peak(d, "tasks") for d in ("03-07", "03-08", "03-09", "03-10")], [None, 160, 700, 250])
        self.assertEqual(self.days["03-05"]["memory"]["at"], "2027-03-05T13:20:00Z")

    def test_a_day_is_the_clocks_day_in_india(self):
        self.read()
        self.assertEqual(self.days["03-09"]["memory"]["at"], "2027-03-09T18:29:00Z")          # 23:59 IST; 18:31 is the next day's

    def test_what_was_largest_at_the_peak_counts_one_name_once(self):
        self.read()
        self.assertEqual(self.days["03-09"]["memory"]["by"], [{"name": "Claude, Autopilot 7", "n": 900}, {"name": "The script seen.py", "n": 800}])
        self.assertEqual(self.days["03-09"]["tasks"]["by"], [{"name": "A test browser", "n": 550}, {"name": "A test run", "n": 60}, {"name": "The editor", "n": 34}])

    def test_a_day_is_drawn_in_quarters_of_an_hour_with_gaps_where_nothing_was_read(self):
        q = self.read()["quarters"]
        self.assertEqual(set(q), {"2027-03-08", "2027-03-09", "2027-03-10"})
        self.assertEqual({i: v for i, v in enumerate(q["2027-03-09"]["memory"]) if v is not None}, {42: 900, 54: 1400, 95: 1500})
        self.assertEqual({i: v for i, v in enumerate(q["2027-03-09"]["tasks"]) if v is not None}, {54: 700})
        self.assertEqual(len(q["2027-03-09"]["memory"]), 96)
        self.assertEqual((q["2027-03-08"]["memory"][40], q["2027-03-08"]["tasks"][40]), (1300, 160))      # the highest of a quarter, not its last

    def test_restarts_and_kills_by_day_and_unknown_before_the_log_begins(self):
        self.read()
        self.assertEqual([self.days[d]["restarts"] for d in ("03-06", "03-07", "03-08", "03-09")], [None, 1, 0, 0])
        self.assertEqual([self.days[d]["kills"] for d in ("03-06", "03-07", "03-09")], [None, 0, 2])

    def test_the_days_run_without_a_gap_to_today(self):
        self.read()
        self.assertEqual([d["day"][8:] for d in self.got["days"]], ["05", "06", "07", "08", "09", "10"])

    # --- events
    def test_every_event_once_newest_first_and_what_is_not_seen(self):
        got = [(e["kind"], e["at"][8:16], e["seen"]) for e in self.read()["events"]]
        self.assertEqual(got, [("link", "09T20:00", True), ("full", "09T08:13", True), ("killed", "09T06:00", False), ("memory", "08T05:00", True), ("restart", "07T03:59", True)])

    def test_an_event_says_what_was_measured(self):
        full, _, memory, restart = self.read()["events"][1:]
        self.assertEqual((full["tasks"], memory["memory"], memory["line"], restart["gap_s"], restart["memory"]), (700, 4100, 4000, 45, 800))

    def test_without_the_mark_nothing_was_seen_as_the_harness_has_it(self):
        self.assertEqual([e["seen"] for e in self.read(seen="{")["events"]], [True, True, False, False, False])

    def test_close_to_the_limit_holds_only_when_a_start_was_refused(self):
        """HARNESS-35: with nothing refused it is a warning, by the runner's own rule."""
        full = self.read()["events"][1]
        self.assertEqual((full["kind"], full["warning"], full["seen"]), ("full", True, True))
        full = self.read(guard_events="2027-03-09T08:13:38Z TASK_LIMIT tasks=998 the box refused 3 start(s); incidents/x.txt\n")["events"][1]
        self.assertEqual((full["kind"], full["warning"], full["seen"], full["tasks"]), ("full", False, False, 998))

    # --- over the warning line, and the monitor gave no warning (seen 25 Dec: a peak over the line on a day with no "!")
    def over(self, memory=(), readings=(), now=NOW, **more):
        """The events of this kind, from [(time of day 9 March in India, MB)] of the monitor and of the guard."""
        utc = lambda t: (datetime.fromisoformat(f"2027-03-{t if ' ' in t else '09 ' + t}") - timedelta(minutes=330)).strftime("%dT%H:%M:%S")  # noqa: E731
        got = self.read(now=now, **{"memory": "".join(sample(utc(t), mb) for t, mb in memory), "guard_old": None, "guard_events": None,
                                    "guard": "".join(guard(t if " " in t else "09 " + t, 300, mb) for t, mb in readings), **more})
        return [(e["at"][8:], e["memory"], e["line"], e["monitor"]) for e in reversed(got["events"]) if e["kind"] == "over"]

    AROUND = [("17:41:49", 2010), ("17:42:49", 3962), ("17:43:49", 3098), ("17:46:00", 3999)]

    def test_a_reading_over_the_line_that_the_monitor_missed_is_an_event_that_holds_nothing(self):
        self.assertEqual(self.over(self.AROUND, [("17:42:05", 2588), ("17:43:05", 4151), ("17:44:06", 1818)]), [("09T12:13:05Z", 4151, 4000, 3962)])
        self.assertEqual([e["seen"] for e in self.got["events"] if e["kind"] == "over"], [True])
        self.assertEqual((self.days["03-09"]["memory"]["peak"], self.days["03-09"]["memory"]["at"]), (4151, "2027-03-09T12:13:05Z"))        # the same reading, the same minute

    def test_on_the_line_is_not_over_it(self):
        self.assertEqual(self.over(self.AROUND, [("17:43:05", 4000)]), [])

    def test_a_warning_near_it_is_its_warning(self):
        warned = lambda clock, line=4000: EVENTS + f"2027-03-09T{clock}Z ANOMALY anon=4100MB > {line}MB\n"  # noqa: E731
        at_all = lambda clock: len(self.over(self.AROUND, [("17:43:05", 4151)], events=warned(clock)))  # noqa: E731
        # 12:13:05: the monitor looks within a minute after it, and is quiet for ten minutes after a warning
        self.assertEqual([at_all(c) for c in ("12:03:00", "12:03:06", "12:13:49", "12:15:05", "12:15:06")], [1, 0, 0, 0, 1])

    def test_a_warning_given_across_midnight_is_not_denied(self):
        for warning, reading in (("18:28:00", "10 00:01:00"), ("18:30:20", "09 23:59:50")):          # 23:58 and 00:00:20
            with self.subTest(warning):
                self.assertEqual(self.over((), [(reading, 4200)], events=EVENTS + f"2027-03-09T{warning}Z ANOMALY anon=4100MB > 4000MB\n"), [])

    def one(self, *args, **more):
        self.over(*args, **more)
        return next(e for e in self.got["events"] if e["kind"] == "over")

    def test_how_long_at_most_from_the_readings_on_both_sides(self):
        self.assertEqual(self.one(self.AROUND, [("17:43:05", 4151)])["within_s"], 60)          # the monitor at 17:42:49 and 17:43:49
        self.assertEqual(self.one((), [("17:40:00", 4000), ("17:43:05", 4151), ("17:44:05", 4100), ("17:44:35", 900)])["within_s"], 275)
        self.assertEqual(self.one((), [("17:42:05", 900), ("17:43:05", 4151), ("17:44:05", 900), ("17:45:05", 4100), ("17:46:05", 900)])["within_s"], 240)       # twice over it, one event
        self.assertIsNone(self.one((), [("17:43:05", 4151), ("17:44:05", 900)])["within_s"])
        self.assertIsNone(self.one((), [("17:42:05", 900), ("17:43:05", 4151)])["within_s"])

    def test_when_the_monitors_readings_are_gone_the_daily_line_still_has_its_highest(self):
        daily = "### Box health 2027-03-09 (IST day) · peak anon 3,962 MB at 17:42 IST (1,440 samples) · x\n"
        self.assertEqual([(e["monitor"], e["monitor_day"]) for e in (self.one([("10 11:00:00", 900)], [("17:43:05", 4151)], daily=daily), self.one([("10 11:00:00", 900)], [("17:43:05", 4151)], daily=""))],
                         [(None, 3962), (None, None)])

    def test_readings_within_ten_minutes_are_one_event_at_the_highest_and_a_new_day_begins_a_new_one(self):
        self.assertEqual([x[:2] for x in self.over((), [("17:43:00", 4100), ("17:53:00", 4300), ("18:03:00", 4200), ("18:13:01", 4050)])], [("09T12:23:00Z", 4300), ("09T12:43:01Z", 4050)])
        self.assertEqual([x[:2] for x in self.over((), [("09 23:59:00", 4100), ("10 00:01:00", 4200)])], [("09T18:29:00Z", 4100), ("09T18:31:00Z", 4200)])

    def test_the_monitors_own_reading_around_then_or_none(self):
        self.assertEqual([x[3] for x in self.over([("17:41:04", 3990), ("17:41:05", 3100), ("17:45:05", 3200), ("17:45:06", 3990)], [("17:43:05", 4151)])], [3200])
        self.assertEqual([x[3] for x in self.over([("10:00:00", 900)], [("17:43:05", 4151)])], [None])
        self.assertEqual(self.over([("17:43:00", 4200)], ()), [("09T12:13:00Z", 4200, 4000, 4200)])       # it saw it itself, and its log has no warning

    def test_a_day_has_the_line_that_its_own_warning_tells_of(self):
        events = EVENTS + "2027-03-09T02:00:00Z ANOMALY anon=2600MB > 2500MB\n"
        self.assertEqual([x[:3] for x in self.over((), [("17:43:05", 2600), ("10 09:00:00", 2600), ("10 10:00:00", 4000)], events=events)], [("09T12:13:05Z", 2600, 2500)])

    def test_nothing_is_said_of_a_warning_that_may_still_come_or_cannot_be_known(self):
        at = lambda s: datetime(2027, 3, 9, 12, 13, 5, tzinfo=timezone.utc) + timedelta(seconds=s)  # noqa: E731
        self.assertEqual([len(self.over((), [("17:43:05", 4151)], now=at(s))) for s in (120, 121)], [0, 1])
        self.assertEqual(self.over((), [("17:43:05", 4151)], events=None), [])                              # the log of warnings cannot be read
        self.assertEqual(self.over((), [("17:43:05", 4151)], events="2027-03-09T12:20:00Z RC_EXIT code=0\n"), [])      # nor does it reach back so far
        self.assertEqual(self.over((), [("17:43:05", 4151)], monitor="nothing\n"), [])                     # and no line is known

    # --- the process limit itself: the counter of refused starts
    def refused(self, *counts, first="2027-03-08 09:59:00 IST  START pid 7; logs closely\n"):
        lines = [guard(f"08 {10 + i // 60:02}:{i % 60:02}:00", 150, 1300).replace("refused=0", f"refused={n}") for i, n in counts]
        got = self.read(guard_old=None, guard=first + "".join(lines), events=EVENTS, guard_events=None)
        return [(e["at"][11:16], e["refused"], e["before"]) for e in reversed(got["events"]) if e["kind"] == "limit"]

    def test_starts_refused_before_the_guard_was_first_switched_on_are_an_event(self):
        self.assertEqual(self.refused((0, 40737), (1, 40737), (60, 40737)), [("04:30", 40737, True)])
        self.assertEqual(self.got["events"][-2]["kind"], "limit")            # among the others by its time, and it does not hold the autopilot
        self.assertTrue(self.got["events"][-2]["seen"])
        self.assertEqual(self.got["tasks_from"], "2027-03-08T04:30:00Z")

    def test_every_rise_of_the_counter_is_an_event_and_minutes_after_each_other_are_one(self):
        self.assertEqual(self.refused((0, 0), (1, 5), (2, 9), (8, 12), (40, 13)), [("04:31", 12, False), ("05:10", 1, False)])

    def test_a_restart_sets_the_counter_back_and_is_no_event(self):
        self.assertEqual(self.refused((0, 0), (1, 5), (30, 0), (60, 3)), [("04:31", 5, False), ("05:30", 3, False)])
        self.assertEqual(self.refused((0, 0), (1, 5), (30, 3)), [("04:31", 5, False), ("05:00", 3, False)])

    def test_a_log_whose_beginning_was_cut_off_does_not_say_when_the_first_were_refused(self):
        self.assertEqual(self.refused((0, 7), (1, 7), first=""), [])

    def test_the_written_incident_keeps_the_event_when_the_log_has_moved_on(self):
        def limits(**more):
            self.read(events=EVENTS, guard_events=None, **more)
            notes = self.places.guard.parent / "incidents"
            notes.mkdir()
            (notes / "20270307-0703-root-cause.md").write_text("# x\n- `pids.peak` 1000, `pids.events` max 40737 (starts refused).\n")
            (notes / "20270307-0800-TASK_LIMIT.txt").write_text("7 (starts refused)")
            (notes / "20270307-0900-other.md").write_text("nothing was refused")
            return [(e["at"], e["refused"], e["before"]) for e in health.health_data(self.places, NOW)["events"] if e["kind"] == "limit"]
        told = ("2027-03-07T01:33:00Z", 40737, False)
        self.assertEqual(limits(), [told])                                       # the guard's log begins later and tells of none
        first = "2027-03-08 09:59:00 IST  START pid 7; logs closely\n" + guard("08 10:00:00", 150, 1300).replace("refused=0", "refused=40737")
        self.assertEqual(limits(guard_old=None, guard=first), [told])             # one event, not two, at the time that is known better
        rise = guard("07 07:02:00", 150, 1300) + guard("07 07:04:00", 1000, 1300).replace("refused=0", "refused=40737")
        self.assertEqual(limits(guard_old=None, guard=rise), [("2027-03-07T01:34:00Z", 40737, False)])      # the log itself has it

    # --- the runner
    def test_how_every_push_ended(self):
        got = [(p["how"], p["commits"], p["sha"], p["began"][11:16], p["at"] and p["at"][11:16]) for p in reversed(self.read()["pushes"])]
        self.assertEqual(got, [("out", 12, "aaaaaaa", "19:10", "19:40"), ("out", 1, "bbbbbbb", "20:30", "21:10"), ("failed", 3, "ccccccc", "21:30", "22:00"),
                               ("closed", 3, "ddddddd", "00:20", "00:51"), ("held", None, None, "19:30", "19:30"), (None, 5, "eeeeeee", "20:30", None)])
        held = self.got["pushes"][1]
        self.assertEqual(held["why"], "uncommitted changes in the checkout; next time")
        self.assertEqual([p.get("behind") for p in self.got["pushes"] if p["how"] == "out"], ["2 unfinished file(s): a.py, b.py", None])

    def test_what_waits_is_the_newest_word_since_the_last_push(self):
        self.assertEqual(self.read()["waiting"], {"commits": 6, "at": "2027-03-09T19:40:00Z", "documents": False, "why": "hours"})
        for line, waits in (("pushed 6 commit(s) to main (fffffff); stayed behind: nothing", None), ("push: 7 commit(s) of documents only wait for the next code push; alone from 04:45 IST", (7, True)),
                            ("runner waits for a job-free window to push 8 commit(s); a start takes it over", (8, False))):
            got = self.read(runner=RUNNER + f"2027-03-10 11:20 IST  {line}\n")["waiting"]
            self.assertEqual(got and (got["commits"], got["documents"]), waits, line)

    def test_why_it_waits_is_the_runners_own_newest_word(self):
        for words, why in (("wait for a job-free window (push window: closes at Wed 10 Mar 11:20 IST, under 45 minutes from now)", "hours"), ("wait: a story's suite holds the box", "tests"),
                           ("wait: a guarded run holds the box", "tests"), ("wait: something new", None), ("of documents only wait for the next code push; alone from 04:00 IST", "code")):
            self.assertEqual(self.read(runner=RUNNER + f"2027-03-10 11:20 IST  push: 7 commit(s) {words}\n")["waiting"]["why"], why, words)

    def test_a_pause_counts_whole_minutes_of_the_clock_as_tonight_does(self):
        a, b = datetime(2027, 3, 8, 15, 4, 0, tzinfo=timezone.utc), datetime(2027, 3, 8, 15, 24, 54, tzinfo=timezone.utc)
        self.assertEqual(health.minutes_of(a.timestamp(), b.timestamp()), 20)
        self.assertEqual(health.minutes_of(a.timestamp(), b.timestamp()), night.paused_in([{"start": a, "end": b}], a, b))

    def test_a_pause_has_its_account_and_ends_with_the_next_phase(self):
        got = [(p["start"][8:16], p["end"][8:16], p["account"], p["going"]) for p in self.read()["pauses"]]
        self.assertEqual(got, [("10T05:40", "10T06:10", "a", True), ("07T18:00", "07T18:50", "b", False)])
        self.assertEqual([self.days[d]["paused"] for d in ("03-05", "03-07", "03-08", "03-10")], [None, 30, 20, 20])         # over midnight; up to now

    def test_a_pause_ends_at_the_first_call_after_the_retry_as_tonight_counts_it(self):
        self.read()
        with contextlib.closing(sqlite3.connect(self.places.db)) as db:
            db.execute("INSERT INTO phases(run_id, session_id, started) VALUES ('0307-2301-p1', 's', '2027-03-07T17:31:00Z')")
            db.execute("INSERT INTO calls(session_id, call_id, n, ts) VALUES ('s', 'c', 1, '2027-03-07T18:40:00Z')")
            db.commit()
        got = health.health_data(self.places, NOW)
        self.assertEqual([p["end"][8:16] for p in got["pauses"]], ["10T06:10", "07T18:40"])
        self.assertEqual({d["day"][5:]: d["paused"] for d in got["days"]}["03-08"], 10)

    def test_without_the_log_a_pause_still_has_its_estimated_end(self):
        self.read()
        self.places.db.unlink()
        self.assertEqual([p["end"][8:16] for p in health.health_data(self.places, NOW)["pauses"]], ["10T06:10", "07T18:50"])

    # --- pushes that a session sent
    def test_a_push_that_the_runner_did_not_send_is_told_too(self):
        self.read()
        a, b, c, d = sent(self.places.product, ("2027-03-07T18:30:00Z", 3, "fetch: fast-forward"), ("2027-03-08T21:00:00Z", 2, "update by push"), ("2027-03-08T21:30:00Z", 1, "update by push"), ("2027-03-10T05:50:00Z", 4, "update by push"))
        self.places.runner.write_text(RUNNER.replace("bbbbbbb", b[:7]))
        got = health.health_data(self.places, NOW)
        out = [(p["sha"][:7], p["commits"], p["at"], p.get("by")) for p in got["pushes"] if p["how"] == "out"]
        self.assertEqual(out, [(d[:7], 4, "2027-03-10T05:50:00Z", "session"), (c[:7], 1, "2027-03-08T21:30:00Z", "session"), (b[:7], 1, "2027-03-07T21:10:00Z", None), ("aaaaaaa", 12, "2027-03-07T19:40:00Z", None)])
        self.assertEqual([p["began"] for p in got["pushes"]], sorted((p["began"] for p in got["pushes"]), reverse=True))
        self.assertIsNone(got["waiting"])                                     # what waited at 01:10 went out with it
        self.assertEqual(got["unread"], [])

    def test_a_word_on_the_deploy_finds_a_sessions_push_too(self):
        self.read([("2027-03-08T22:00:00Z", "- Pushed at 03:00 IST. Railway 1234 SUCCESS, /health 200.")])
        sent(self.places.product, ("2027-03-08T21:30:00Z", 1, "update by push"))
        self.assertEqual([p["deploy"]["good"] for p in health.health_data(self.places, NOW)["pushes"] if "deploy" in p], [True])

    def test_without_the_repository_the_pushes_of_sessions_are_not_known(self):
        self.read()
        shutil.rmtree(self.places.product)
        got = health.health_data(self.places, NOW)
        self.assertEqual((got["unread"], len(got["pushes"])), ([{"what": "sent"}], 6))

    # --- the deploy: only a sentence that names the push
    def deploy(self, *notes):
        self.read(notes)
        return {p["sha"][0]: (p["deploy"]["said"], p["deploy"]["good"]) for p in self.got["pushes"] if "deploy" in p}

    def test_a_word_on_the_deploy_belongs_to_the_push_it_names(self):
        self.assertEqual(self.deploy(("2027-03-08T03:00:00Z", "**What I did**\n- Read `bbbbbbb`: deployed, /health 200. Nothing else.\n- Deploy checked: the 01:10 push reads SUCCESS.")),
                         {"b": ("Read bbbbbbb: deployed, /health 200.", True), "a": ("Deploy checked: the 01:10 push reads SUCCESS.", True)})

    def test_a_half_sentence_after_a_semicolon_belongs_to_the_push_before_it(self):
        self.assertEqual(self.deploy(("2027-03-08T03:00:00Z", "- Brief clean. The runner pushed 12 commits at 01:10 IST (`aaaaaaa`); Railway `961fccda` SUCCESS, `/health` 200 at 12:03.")),
                         {"a": ("The runner pushed 12 commits at 01:10 IST (aaaaaaa); Railway 961fccda SUCCESS, /health 200 at 12:03.", True)})

    def test_went_live_is_a_good_word(self):
        self.assertTrue(self.deploy(("2027-03-08T03:00:00Z", "- Recorded that PR-4 went live with the runner's 01:10 push."))["a"][1])

    def test_a_sentence_that_runs_over_two_lines_is_read_whole(self):
        self.assertEqual(self.deploy(("2027-03-08T03:00:00Z", "- aaaaaaa: deployed, /health 200,\n  GitHub CI green. More.\n- Next.")), {"a": ("aaaaaaa: deployed, /health 200, GitHub CI green.", True)})

    def test_a_sentence_can_begin_with_a_commit(self):
        self.assertEqual(self.deploy(("2027-03-08T03:00:00Z", "- Pushed 01:10. Railway SUCCESS,\n  /health 200. bbbbbbb (pushed at 02:40) was also green.")), {"a": ("Railway SUCCESS, /health 200.", True)})

    def test_deploy_ok_is_a_good_word(self):
        self.assertTrue(self.deploy(("2027-03-08T03:00:00Z", "- Six stories went out at 01:10 IST today (deploy OK, /health 200)."))["a"][1])

    def test_the_result_in_the_next_sentence_belongs_to_the_push_just_named(self):
        self.assertEqual(self.deploy(("2027-03-08T03:00:00Z", "- The runner pushed 12 commits at 01:10. I checked the deploy: SUCCESS, `/health` 200. PR-1 is live.")),
                         {"a": ("I checked the deploy: SUCCESS, /health 200.", True)})
        # not over another line, not past a sentence between them, not when the sentence before tells of no push, and never against a name of its own
        for body in ("- The runner pushed at 01:10.\n- I checked the deploy: SUCCESS.", "- No deploy waits. The runner pushed at 01:10.\n- I checked the deploy: SUCCESS.",
                     "- The runner pushed at 01:10. Then I read. The deploy succeeded.", "- At 01:10 I began. The deploy succeeded.",
                     "- The runner pushed at 01:10. The deploy of 1234567 succeeded.", "- The runner pushed at 01:10. The 05:10 deploy succeeded."):
            self.assertEqual(self.deploy(("2027-03-08T03:00:00Z", body)), {}, body)

    def test_a_commit_goes_before_a_time(self):
        self.assertEqual(self.deploy(("2027-03-08T03:00:00Z", "- The 01:10 push (bbbbbbb) deployed.")), {"b": ("The 01:10 push (bbbbbbb) deployed.", True)})

    def test_a_commit_of_an_older_push_is_not_taken_for_the_push_of_that_time(self):
        self.assertEqual(self.deploy(("2027-03-09T20:30:00Z", "- The 02:40 deploy of aaaaaaa succeeded.")), {})

    def test_a_word_of_success_that_is_denied_is_not_good(self):
        self.assertFalse(self.deploy(("2027-03-08T03:00:00Z", "- The deploy of aaaaaaa did not end in success."))["a"][1])

    def test_a_word_that_names_no_push_or_comes_days_later_or_before_counts_for_nothing(self):
        self.assertEqual(self.deploy(("2027-03-08T03:00:00Z", "- Last night's deploy succeeded, /health 200.\n- After the deploy: read the page at 01:10."),
                                     ("2027-03-11T03:00:00Z", "- aaaaaaa deployed."), ("2027-03-07T19:00:00Z", "- aaaaaaa deployed.")), {})

    def test_not_yet_is_not_good_until_a_later_word_says_so(self):
        first = ("2027-03-08T03:00:00Z", "- The deploy of aaaaaaa still read WAITING, so it is not confirmed live.")
        self.assertFalse(self.deploy(first)["a"][1])
        self.assertEqual(self.deploy(first, ("2027-03-08T04:00:00Z", "- aaaaaaa deployed."))["a"], ("aaaaaaa deployed.", True))
        self.assertTrue(self.deploy(("2027-03-08T03:00:00Z", "- aaaaaaa deployed."), ("2027-03-08T04:00:00Z", "- The deploy of aaaaaaa: CI failed."))["a"][1])

    # --- a log that is not there
    def test_one_log_that_cannot_be_read_is_said_and_the_others_still_show(self):
        got = self.read(memory=None)
        self.assertEqual((got["unread"], got["memory"], got["tasks"]["used"]), ([{"what": "memory"}], None, 250))
        self.assertEqual(self.days["03-09"]["memory"]["peak"], 1400)              # the guard read it too
        got = self.read(events="")
        self.assertEqual((got["unread"], got["events"], self.days["03-09"]["restarts"]), ([{"what": "events"}], [], None))
        got = self.read(guard=None, guard_old=None, runner=None, daily=None)
        self.assertEqual([u["what"] for u in got["unread"]], ["guard", "runner", "daily"])
        self.assertEqual((got["tasks"], got["pushes"], got["waiting"]), (None, [], None))

    def test_no_word_on_a_deploy_can_be_read_without_the_log_and_the_page_says_so(self):
        self.read()
        self.places.db.unlink()
        got = health.health_data(self.places, NOW)
        self.assertEqual(got["unread"], [{"what": "deploys"}])
        self.assertFalse(self.places.db.exists())

    def test_nothing_is_written(self):
        self.read()
        folder = self.places.box.parent
        look = lambda: {p: (p.stat().st_mtime_ns, p.stat().st_size) for p in folder.rglob("*")}  # noqa: E731
        before = look()
        health.health_data(self.places, NOW)
        self.assertEqual(look(), before)


class Runs(unittest.TestCase):
    """The runner's lines that the Tonight page reads by the same rule."""

    def tries(self, *lines):
        t0 = datetime(2027, 3, 8, tzinfo=timezone.utc)
        return [(t["how"], t["commits"]) for t in night.runs_of([(t0 + timedelta(minutes=m), text) for m, text in lines])[0]]

    def test_a_suite_with_no_word_after_it_is_not_given_the_next_pushs_result(self):
        suite = "push: full suite on aaaaaaa before pushing 2 commit(s)"
        self.assertEqual(self.tries((0, suite), (200, "pushed 9 commit(s) to main")), [(None, 2), ("out", 9)])
        self.assertEqual(self.tries((0, suite), (50, suite)), [(None, 2), (None, 2)])
        self.assertEqual(self.tries((0, suite), (20, "push: 3 commit(s) wait for a job-free window")), [(None, 2)])

    def test_waiting_for_its_hour_is_no_try(self):
        self.assertEqual(self.tries((0, "push: 3 commit(s) wait for a job-free window"), (1, "push: 3 commit(s) of documents only wait for the next code push; alone")), [])

    def test_every_other_end_has_its_name(self):
        suite = "push: full suite on aaaaaaa before pushing 2 commit(s)"
        for line, how in (("push failed (see above)", "refused"), ("push: the secret scan held the push (a hit)", "held"), ("push: another guarded run held the box; not pushed", "held"),
                          ("push of 2 commit(s) held: box: 1 event(s) not seen", "held")):
            self.assertEqual(self.tries((0, suite), (30, line)), [(how, 2)], line)


class Served(unittest.TestCase):
    def test_the_server_reads_the_logs_beside_the_harness_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            places = put(Path(tmp))
            httpd = server.make_server(0, db=places.db, font=Path(tmp) / "none", places=places)
            thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
            thread.start()
            try:
                conn = HTTPConnection("127.0.0.1", httpd.server_address[1], timeout=10)
                conn.request("GET", "/health.json")
                reply = conn.getresponse()
                got = json.loads(reply.read())
                conn.close()
            finally:
                httpd.shutdown()
                httpd.server_close()
                thread.join(5)
        self.assertEqual((reply.status, len(got["pushes"]), got["memory"]["limit"]), (200, 6, 7629))

    def test_without_the_harness_own_readers_only_this_page_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            shutil.copytree(ROOT / "ui", Path(tmp) / "ui", ignore=shutil.ignore_patterns("__pycache__"))
            run = subprocess.run([sys.executable, "-c", "import server, health\nserver.make_server(0).server_close()\ntry: health.health_data(None)\nexcept ImportError as e: print(e.name)"],
                                 cwd=Path(tmp) / "ui", capture_output=True, text=True, timeout=30)
        self.assertEqual((run.returncode, run.stdout.strip()), (0, "box_events"), run.stderr)


if __name__ == "__main__":
    unittest.main()
