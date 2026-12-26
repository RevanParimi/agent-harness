"""The Rules page's data (SCR-10): ui/rules.py on an invented harness, its guards, the owner's instructions, a log and a product repository."""
from __future__ import annotations

import contextlib
import fcntl
import io
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from contextlib import closing
from datetime import datetime, timezone
from http.client import HTTPConnection
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "ui")]

import agentlog  # noqa: E402
import rules  # noqa: E402
import server  # noqa: E402

NOW = datetime(2027, 3, 11, 4, 0, tzinfo=timezone.utc)          # Thursday, 09:30 IST
RUNNER = """#!/bin/bash
MAX_DEFAULT=6
LIMIT_RETRY_MIN=30   # again
CONTEXT_BUDGET=${CONTEXT_BUDGET:-200000}   # tokens
LEAN_START=${LEAN_START:-off}
IDLE_NUDGE_MIN=15
MAX_NUDGES=3
STUCK_ALERT_MIN=60
PROMPT_ALERT_MIN=5
LIGHT_MODEL=sonnet   # light
MONEY_MODEL=opus
LIGHT_EFFORT=high
MONEY_EFFORT=xhigh
in_window() {
  local d dom t
  [ "$dom" = 1 ] && return 1
  (( t >= 10 && t < 380 )) || return 1
  [ "$d" = 1 ] && (( t >= 180 && t < 240 )) && return 1
  return 0
}
P0_MAX=3; P0=""
x() { "$CLAUDE" --permission-mode bypassPermissions --model x; }
"""
WINDOW = """from datetime import datetime, timedelta, timezone
IST = timezone(timedelta(hours=5, minutes=30))
def closed_because(moment):
    t = moment.astimezone(IST)
    m = t.hour * 60 + t.minute
    if t.day == 1: return "first"
    if not 10 <= m < CLOSES: return "hours"
    if t.weekday() == 0 and 180 <= m < 240: return "monday"
    return None
"""
IN_SETTINGS = """in_window() {
  local d dom t x day from to
  [ -z "$CFG_ERR" ] || return 1
  (( t >= CFG_PUSH_FROM && t < CFG_PUSH_TO )) || return 1
  return 0
}
"""
SETTINGS = """[push]
window = "00:10-06:20"   # the old window
never_day_of_month = [1]
blackout = ["Mon 03:00-04:00"]
docs_alone_from = "04:45"
"""
# HARNESS-34: the runner asks a script, which works the hours out from the app's own job timetable and needs its place in the repository
ASKING = IN_SETTINGS.replace('  (( t >=', """  if [ -n "${CFG_PUSH_CHECK:-}" ]; then
    PUSH_SAID=$(cd "$REPO" && timeout 60 "${CFG_PUSH_CHECK[@]}" "$@" </dev/null) || rc=$?
    [ "$rc" = 0 ]; return
  fi
  (( t >=""")
CHECKED = f"""[push]
check = ["{sys.executable}", "scripts/ci/window.py"]   # no job running or due
docs_alone_from = "04:00"
"""
TIMETABLE = """from __future__ import annotations
import os, sys
from dataclasses import dataclass
from datetime import timedelta, timezone
from pathlib import Path
ROOT = Path(__file__).resolve().parents[2]
IST = timezone(timedelta(hours=5, minutes=30))
@dataclass
class Job:
    first: int
    last: int
def closed_because(moment):
    sys.path.insert(0, str(ROOT))
    print("reading the jobs")
    try:
        from services.jobs import JOBS
        until = int((ROOT / "config.yaml").read_text())
    except Exception as exc:
        return f"the job timetable cannot be read ({type(exc).__name__})"
    t = moment.astimezone(IST)
    m = t.hour * 60 + t.minute
    if m >= until or any(j.first <= m < j.last for j in [Job(*j) for j in JOBS]):
        return "a job"
    return None
"""
JOBS = {"scripts/ci/window.py": TIMETABLE, "services/jobs.py": "JOBS = [(0, 10), (347, 545), (601, 1210)]\n", "config.yaml": "1340\n", "harness.toml": CHECKED}
GUARD = """import json, os, sys
RECEIPT_AGE_S = 24 * 3600
def main():
    d = json.load(sys.stdin)
    c = d["tool_input"].get("command", "")
    bad = [w for w in ("--force", "origin main", "/project/", "DELETE", "--no-verify") if w in c]
    if bad and os.environ.get("AUTOPILOT_RUN_ID"):
        print(json.dumps({"hookSpecificOutput": {"permissionDecision": "deny", "permissionDecisionReason": "No: " + bad[0]}}))
    return 0
"""
FILES = GUARD.replace('get("command", "")', 'get("file_path", "")').replace('"--force"', '"secret-scan-ignore"')
CLAUDE = """# Instructions

## 2. Decide, don't wait

Do not hold a session for routine choices. Take the recommended option.

Ask the owner only for:
- what only they can do: their mailbox, a login;
- jobs, messages to users (data and flags go ahead under
  the grant, section 9);
- scope the owner set: a story, changing their targets;
- anything that cannot
  be undone.

Even then, go on.

## 3. Commits and pushes

- Commit without asking once the phase's checks pass. More words.
- Push main without asking, only when none is due. The windows, IST:
  - Monday to Friday 00:10-05:45, 12:05-14:20; closed from 14:20 until the 16:30 review
  - Saturday 08:05-09:20
  - Sunday 00:10-05:45
  - on Mondays not 02:50-03:40 (the cleanup); on the 1st only from 12:05 (the forecast)
  **Until then, the code holds the old window** (00:10-06:20).

## 6. Logins

Never start an interactive login (a, b) while the owner may be away: codes expire.

## 7. Autopilot

**Which account (owner):** "start" starts it on yours. Never switch
accounts on your own, also not at a limit. More.

## 9. The owner's grants

Intro.

- **Beta grant (owner, 9 Dec 2026)**, goes ahead by the card's recommendation and is recorded. Not covered: logins. [standing]
- **Read-only production reads (28 Nov):** a check runs without asking. [standing]
- **Evening triage (10 Dec 2026: "go"):** no fix phase starts by itself, a P0 neither (owner, 12 Dec
  2026; the key ends on 10 Jun 2027; 30 Feb 2027). [standing]
- **The bench, after the paper (owner, 1 Mar 2027):** once. [until: WEB-1, WEB-2]
- **A night (9 Mar 2027):** once. [until: 2027-03-10]
- **Go on, until 11 Mar 06:30 IST (owner, 10 Mar 2027):** go. [until: 2027-03-11]
- **Go on, until 11 Mar 21:00 IST (owner, 10 Mar 2027):** Through x. [until: 2027-03-11]
- **An old thing (9 Mar 2027):** was done. [done: WEB-3]
"""


class Harness:
    """A folder tree as the real one: project/autopilot, project/CLAUDE.md, project/StockAgent and the two accounts' settings."""

    def __init__(self, root: Path):
        self.root, self.path = root, root / "project" / "autopilot"
        for folder in ("flags", "logs", "taskguard"):
            (self.path / folder).mkdir(parents=True)
        self.product = root / "project" / "StockAgent"
        self.write("autopilot.sh", RUNNER)
        self.write("account", "a")
        self.write("autopilot.log", "")
        self.write("pretool_bash.py", GUARD)
        self.write("pretool_files.py", FILES)
        self.write("taskguard.py", "KILL_AT = 700  # x\nMIN_VICTIM = 300\n")
        self.write("evening.py", "RUN_AT = (18, 30)       # IST\nrun([\"x\", \"start\", \"triage\", \"1\", a])\n")
        self.write("prod_triage.py", "MAX_CAUSES = 30\n")
        self.write("scan_secrets.py", "x = 1\n")
        self.write("agents.json", json.dumps({"checker": {"model": "opus", "effort": "xhigh"}}))
        self.wire("Edit|Write|MultiEdit|NotebookEdit", "Bash")
        self.write("../CLAUDE.md", CLAUDE)
        for name in ("a", "b"):
            (root / name).mkdir()
            (root / name / "settings.json").write_text(json.dumps({"env": {"ANTHROPIC_DEFAULT_OPUS_MODEL": "claude-opus-5-6", "ANTHROPIC_DEFAULT_SONNET_MODEL": "claude-sonnet-5-6", "KEY": "TOP_SECRET"}}))
        files = {"scripts/ci/push_window.py": WINDOW.replace("CLOSES", "380"), "scripts/ci/guarded_suite.py": "LIMIT_ANON_MB = 2400  # x\nMAX_RUN_S = 5400\n", "scripts/spend_cap.py": "FACTOR = 3\n"}
        self.commit(files)
        db = sqlite3.connect(self.path / "logs" / "harness.db")
        db.executescript(agentlog.TABLES)
        db.commit()
        db.close()

    def write(self, name, text):
        (self.path / name).write_text(text)

    def change(self, name, old, new):
        text = (self.path / name).read_text()
        assert old in text, old
        self.write(name, text.replace(old, new))

    def wire(self, files, bash):
        hook = lambda m, s: {"matcher": m, "hooks": [{"type": "command", "command": f"python3 -I /anywhere/{s}"}]}  # noqa: E731
        self.write("settings.json", json.dumps({"hooks": {"PostToolUse": [hook("", "context_budget.py")], "PreToolUse": [hook(files, "pretool_files.py"), hook(bash, "pretool_bash.py")]}}))

    def commit(self, files):
        for name, text in files.items():
            (self.product / name).parent.mkdir(parents=True, exist_ok=True)
            (self.product / name).write_text(text)
        git = ["git", "-C", str(self.product), "-c", "user.name=x", "-c", "user.email=x@example.com", "-c", "core.hooksPath=/dev/null"]
        if not (self.product / ".git").exists():
            subprocess.run([*git[:3], "init", "-q", "-b", "main"], check=True)
        subprocess.run([*git, "add", "-A"], check=True)
        subprocess.run([*git, "commit", "-qm", "x"], check=True)

    def phase(self, run, started, model="sonnet", effort="high", ran="claude-sonnet-5-6", handed=None):
        with closing(sqlite3.connect(self.path / "logs" / "harness.db")) as db, db:
            db.execute("INSERT INTO phases(run_id, session_id, started, model, effort, handed_over) VALUES(?, ?, ?, ?, ?, ?)", (run, run, started, model, effort, handed))
            db.execute("INSERT INTO sessions(session_id, started, model) VALUES(?, ?, ?)", (run, started, ran))

    def places(self):
        return rules.Places(self.path, accounts={"a": self.root / "a", "b": self.root / "b"})


class Rules(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.h = Harness(Path(tmp.name))

    def read(self, now=NOW):
        return rules.rules_data(self.h.places(), now)

    def test_models_are_the_runners_with_the_version_the_account_pins(self):
        got = self.read()
        self.assertEqual(got["models"], {"light": {"model": "sonnet", "effort": "high"}, "money": {"model": "opus", "effort": "xhigh"}, "checker": {"model": "opus", "effort": "xhigh"}})
        self.assertEqual(got["pins"], {"opus": "claude-opus-5-6", "sonnet": "claude-sonnet-5-6"})
        self.assertEqual((got["account"], got["unread"]), ("a", []))
        self.assertNotIn("TOP_SECRET", json.dumps(got))
        self.assertIs(got["chats"], False)
        self.h.write("account", "b")
        (self.h.root / "b" / "settings.json").write_text(json.dumps({"env": {"ANTHROPIC_DEFAULT_OPUS_MODEL": "claude-opus-6"}}))
        got = self.read()
        self.assertEqual((got["account"], got["pins"]), ("b", {"opus": "claude-opus-6", "sonnet": None}))

    def test_the_limits_are_read_from_the_code_that_holds_them(self):
        self.assertEqual(self.read()["limits"], {"context": 200000, "phases": 6, "limit_retry": 30, "prompt_alert": 5, "idle": 15, "nudges": 3, "stuck": 60, "p0": 3,
                                                "suite_mb": 2400, "suite_s": 5400, "tasks": 700, "victim": 300, "causes": 30, "spend": 3, "evening": "18:30", "backup_h": 24})
        self.h.change("autopilot.sh", "CONTEXT_BUDGET:-200000", "CONTEXT_BUDGET:-150000")
        self.h.change("autopilot.sh", "MAX_NUDGES=3", "REMINDERS=3")
        got = self.read()["limits"]
        self.h.change("pretool_bash.py", "24 * 3600", "6 * 3600")
        self.assertEqual(self.read()["limits"]["backup_h"], 6)
        self.assertEqual((got["context"], got["nudges"]), (150000, None))          # a value that is no longer there is not known, never the old one

    def test_the_product_is_read_as_main_holds_it(self):
        (self.h.product / "scripts/ci/guarded_suite.py").write_text("LIMIT_ANON_MB = 9999\nMAX_RUN_S = 1\n")
        self.assertEqual(self.read()["limits"]["suite_mb"], 2400)

    def test_the_guards_are_tried_as_claude_would_call_them(self):
        got = self.read()["tried"]
        self.assertEqual({k: v["refused"] for k, v in got.items()}, {"force": True, "main": True, "delete": True, "production": True, "scan": True, "scanfile": True, "overwrite": False, "tests": False, "commit": False, "branch": False, "scratch": False})
        self.assertEqual(got["force"]["said"], "No: --force")
        self.assertIn("git push --force", got["force"]["asked"])
        self.assertIsNone(got["commit"]["said"])

    def test_a_guard_that_lets_something_through_shows(self):
        self.h.change("pretool_bash.py", '"--force", ', "")
        self.assertIs(self.read()["tried"]["force"]["refused"], False)

    def test_a_guard_that_is_not_wired_or_breaks_is_told(self):
        self.h.wire("Edit|Write", "Read")
        got = self.read()["tried"]
        self.assertEqual((got["force"]["refused"], got["force"]["wired"], got["scanfile"]["refused"]), (False, False, True))
        self.h.wire("Edit|Write", "Bash")
        self.h.write("pretool_bash.py", "import nothing_like_this\n")
        got = self.read()["tried"]
        self.assertEqual((got["force"]["refused"], got["force"]["wired"], got["scanfile"]["refused"]), (None, True, True))
        self.h.write("settings.json", "{")
        got = self.read()
        self.assertEqual((got["tried"], got["unread"]), ({}, ["guards"]))

    def test_trying_writes_nothing(self):
        def files():
            return {str(p): p.stat().st_mtime_ns for p in self.h.root.rglob("*") if ".git/" not in str(p)}
        before = files()
        self.read()
        self.assertEqual(files(), before)

    def test_the_real_guards_refuse_what_the_page_says(self):
        got = dict(rules.ask_guards(ROOT, self.h.product, ("the real ones",)))
        got.pop("main")                                              # that one knows the product by its real place
        self.assertEqual({k for k, v in got.items() if v["refused"]}, {"force", "delete", "production", "scan", "scanfile"})

    def test_switches_are_the_harnesss_own_flags(self):
        self.assertEqual(self.read()["on"], {"evening": True, "scan": True, "copy": True, "lean": "off", "bypass": True, "budget": True, "one_phase": True})
        for name in ("evening_off", "secret_scan_off", "push_copy_off"):
            self.h.write("flags/" + name, "")
        self.h.change("autopilot.sh", "LEAN_START:-off", "LEAN_START:-ab")
        self.assertEqual(self.read()["on"], {"evening": False, "scan": False, "copy": False, "lean": "ab", "bypass": True, "budget": True, "one_phase": True})
        self.h.write("evening.py", "RUN_AT = (18, 30)\n")
        self.h.write("settings.json", json.dumps({"hooks": {"PreToolUse": []}}))
        got = self.read()["on"]
        self.assertEqual((got["budget"], got["one_phase"]), (False, False))

    # --- the hours

    def test_the_hours_of_a_week_as_the_code_holds_them(self):
        got = self.read()["window"]
        self.assertEqual([d["day"] for d in got["week"]], [f"2027-03-{n}" for n in range(11, 18)])
        self.assertEqual(got["week"][0]["open"], [[10, 380]])
        self.assertEqual(got["week"][4]["open"], [[10, 180], [240, 380]])                                  # Monday 15 March
        self.assertEqual((got["open"], got["next"], got["agree"]), (False, "2027-03-11T18:40:00Z", True))

    def test_open_says_until_when(self):
        got = self.read(datetime(2027, 3, 11, 20, 0, tzinfo=timezone.utc))["window"]                       # Friday 01:30
        self.assertEqual((got["open"], got["next"]), (True, "2027-03-12T00:50:00Z"))

    def test_the_first_of_a_month_is_shut(self):
        got = self.read(datetime(2027, 3, 31, 4, 0, tzinfo=timezone.utc))["window"]
        self.assertEqual((got["week"][1]["day"], got["week"][1]["open"], got["next"]), ("2027-04-01", [], "2027-04-01T18:40:00Z"))

    def test_what_is_written_but_not_built_is_told_beside_it(self):
        got = self.read()["window"]["week"]
        self.assertEqual(got[0]["written"], [[10, 345], [725, 860]])
        self.assertEqual(got[2]["written"], [[485, 560]])                                                  # Saturday
        self.assertEqual(got[4]["written"], [[10, 170], [220, 345], [725, 860]])                           # Monday without the cleanup
        first = self.read(datetime(2027, 3, 31, 4, 0, tzinfo=timezone.utc))["window"]["week"][1]
        self.assertEqual(first["written"], [[725, 860]])                                                   # a Thursday, the 1st: only from 12:05

    def test_hours_that_are_not_written_as_a_list_are_not_guessed(self):
        self.h.change("../CLAUDE.md", "  - Saturday 08:05-09:20\n", "")
        self.assertEqual({d["written"] for d in self.read()["window"]["week"]}, {None})

    def test_the_two_copies_of_the_window_are_compared_and_the_runners_counts(self):
        self.h.change("autopilot.sh", "t < 380", "t < 300")
        got = self.read()["window"]
        self.assertEqual((got["agree"], got["week"][0]["open"]), (False, [[10, 300]]))
        self.h.change("autopilot.sh", "in_window() {", "in_window() { python3 -I scripts/ci/push_window.py; }\nold() {")
        got = self.read()["window"]
        self.assertEqual((got["agree"], got["week"][0]["open"]), (None, [[10, 380]]))                      # the runner asks the script itself

    def test_the_hours_are_read_from_the_products_settings_when_the_runner_takes_them_there(self):
        # HARNESS-10 moved them out of the runner's code into harness.toml, as main holds it
        old = self.read()["window"]
        self.h.write("autopilot.sh", RUNNER[:RUNNER.index("in_window() {")] + IN_SETTINGS + RUNNER[RUNNER.index("P0_MAX"):])
        got = self.read()
        self.assertEqual((got["window"], got["unread"]), (None, ["window"]))                               # no settings: nothing is guessed
        self.h.commit({"harness.toml": SETTINGS})
        got = self.read()["window"]
        self.assertEqual((old["kept"], got["kept"]), ("autopilot.sh, in_window", "harness.toml, [push]"))
        self.assertEqual({**got, "kept": None}, {**old, "kept": None})
        first = self.read(datetime(2027, 3, 31, 4, 0, tzinfo=timezone.utc))["window"]["week"][1]
        self.assertEqual((first["day"], first["open"]), ("2027-04-01", []))
        (self.h.product / "harness.toml").write_text("[push]\n")
        self.assertEqual(self.read()["window"]["agree"], True)                                             # a file that is not on main does not count
        self.h.commit({"harness.toml": SETTINGS.replace("06:20", "05:45")})
        got = self.read()["window"]
        self.assertEqual((got["agree"], got["week"][0]["open"]), (False, [[10, 345]]))
        self.h.commit({"harness.toml": SETTINGS.replace("Mon 03", "Moon 03")})
        self.assertEqual(self.read()["unread"], ["window"])

    def asking(self):
        """The harness and the product as they are since HARNESS-34."""
        self.h.write("autopilot.sh", RUNNER[:RUNNER.index("in_window() {")] + ASKING + RUNNER[RUNNER.index("P0_MAX"):])
        self.h.commit(JOBS)

    def test_the_hours_are_asked_of_the_script_that_the_runner_asks(self):
        self.asking()
        got = self.read()
        self.assertEqual(got["unread"], [])
        got = got["window"]
        self.assertEqual((got["kept"], got["agree"], [d["open"] for d in got["week"]]), ("scripts/ci/window.py", None, [[[10, 347], [545, 601], [1210, 1340]]] * 7))       # to the minute
        self.assertEqual((got["open"], got["next"]), (True, "2027-03-11T04:31:00Z"))                       # 09:30, open until 10:01
        self.assertEqual(got["week"][0]["written"], [[10, 345], [725, 860]])
        got = self.read(datetime(2027, 3, 11, 18, 0, tzinfo=timezone.utc))["window"]                       # 23:30
        self.assertEqual((got["open"], got["next"]), (False, "2027-03-11T18:40:00Z"))

    def starting(self):
        """The runner as it pushes: with 45 minutes left, and once in a window."""
        self.asking()
        self.h.change("autopilot.sh", "P0_MAX=3;", """push() { if in_window --for 45 && [ "$(cat "$FLAGS/pushed_in" 2>/dev/null)" = "$PUSH_SAID" ]; then return; fi; in_window --for 45 --live; }
P0_MAX=3;""")

    def start(self, hour, minute):
        got = self.read(datetime(2027, 3, 11, hour, minute, 30, tzinfo=rules.IST))
        self.assertEqual(got["unread"], [])
        return got["window"]["start"]

    def test_a_release_can_start_only_with_the_minutes_the_runner_asks_for(self):
        self.starting()
        late = {"need": 45, "once": True, "state": "late", "went": None, "next": "2027-03-11T14:40:00Z"}
        self.assertEqual(self.start(9, 15), {**late, "state": "now"})                                      # open until 10:01
        self.assertEqual(self.start(9, 16), late)
        self.assertEqual(self.start(10, 1), {**late, "state": "shut"})
        self.h.commit({"services/jobs.py": "JOBS = [(0, 10), (347, 545), (601, 700), (745, 1210)]\n"})
        self.assertEqual(self.start(10, 1)["next"], "2027-03-11T14:40:00Z")                                # 11:40 to 12:25 is a minute too short
        self.h.commit({"services/jobs.py": "JOBS = [(0, 10), (347, 545), (601, 700), (746, 1210)]\n"})
        self.assertEqual(self.start(10, 1)["next"], "2027-03-11T06:10:00Z")

    def test_hours_that_had_their_release_are_used(self):
        self.starting()
        (self.h.path / "flags").mkdir(exist_ok=True)
        self.h.write("flags/pushed_in", "push window: open until Thu 11 Mar 05:47 IST\n")
        self.assertEqual(self.start(9, 10)["state"], "now")                                                # the last one was in the hours before
        self.h.write("flags/pushed_in", "push window: open until Thu 11 Mar 10:01 IST\n")
        self.assertEqual((self.start(9, 10)["state"], self.start(9, 10)["went"], self.start(9, 10)["next"]), ("used", None, "2027-03-11T14:40:00Z"))
        log = "".join(f"2027-03-11 {at} IST  push: full suite on aaaaaaa before pushing 2 commit(s), in the clean copy\n2027-03-11 {at} IST  pushed 2 commit(s) to main (aaaaaaa); stayed behind: nothing\n" for at in ("05:20", "09:07"))
        self.h.write("autopilot.log", log)
        self.assertEqual(self.start(9, 10)["went"], "2027-03-11T03:37:00Z")
        self.h.write("autopilot.log", log[:len(log) // 2])                                                 # only the one of the hours before: not told as this one's
        self.assertIsNone(self.start(9, 10)["went"])
        self.assertEqual(self.start(10, 1)["state"], "shut")

    def test_a_release_that_is_being_tested_is_told_first(self):
        self.starting()
        self.h.write("flags/push_testing", "aaaaaaa\n")
        self.assertEqual(self.start(9, 30)["state"], "late")                                               # no lock at all: left over
        self.h.write("flags/push.lock", "")
        self.assertEqual(self.start(9, 30)["state"], "late")                                               # nobody holds it
        with (self.h.path / "flags" / "push.lock").open("a") as held:
            fcntl.flock(held, fcntl.LOCK_EX)
            self.assertEqual((self.start(9, 30)["state"], self.start(10, 1)["state"]), ("testing", "shut"))
            (self.h.path / "flags" / "push_testing").unlink()
            self.assertEqual(self.start(9, 30)["state"], "late")                                           # a copy is being made, or a look
        with (self.h.path / "flags" / "push.lock").open("a") as free:
            fcntl.flock(free, fcntl.LOCK_EX | fcntl.LOCK_NB)                                               # the page did not keep it

    def test_a_runner_without_such_rules_has_none(self):
        self.asking()
        self.assertEqual(self.start(10, 0), {"need": None, "once": False, "state": "now", "went": None, "next": "2027-03-11T14:40:00Z"})

    def test_why_it_is_closed_is_read_from_the_script(self):
        self.asking()
        self.assertIsNone(self.read()["window"]["why"])                                                    # this one does not say
        self.h.commit({"scripts/ci/window.py": TIMETABLE + "QUIET = timedelta(minutes=35)   # soon\nREVIEW = 'daily'\n"})
        self.assertEqual(self.read()["window"]["why"], {"due": 35, "gap": None, "review": False, "first": False})
        self.h.commit({"scripts/ci/window.py": TIMETABLE + "QUIET = timedelta(minutes=35)\nMIN_OPEN = timedelta(minutes=60)\nREVIEW_HELD = timedelta(minutes=90)\nMONTHLY = ('a',)\n"})
        self.assertEqual(self.read()["window"]["why"], {"due": 35, "gap": 60, "review": True, "first": True})

    def test_the_script_is_asked_as_main_holds_it_and_so_is_its_timetable(self):
        self.asking()
        (self.h.product / "services/jobs.py").write_text("JOBS = [(0, 1440)]\n")                           # another branch's, or not finished
        (self.h.product / "scripts/ci/window.py").write_text("closed_because = lambda t: None\n")
        self.assertEqual(self.read()["window"]["week"][0]["open"][0], [10, 347])
        self.h.commit({**JOBS, "services/jobs.py": "JOBS = [(0, 60)]\n"})                                  # a job that moved moves the hours
        self.assertEqual(self.read()["window"]["week"][0]["open"], [[60, 1340]])
        self.h.commit({"config.yaml": "1300\n"})
        self.assertEqual(self.read()["window"]["week"][0]["open"], [[60, 1300]])
        subprocess.run(["git", "-C", str(self.h.product), "checkout", "-q", "-b", "story/WEB-1"], check=True)
        self.h.commit({"config.yaml": "1200\n"})                                                           # committed, but not on main
        rules.ask_script.cache_clear()
        self.assertEqual(self.read()["window"]["week"][0]["open"], [[60, 1300]])

    def test_the_script_is_asked_again_only_when_the_code_or_the_day_changes(self):
        self.asking()
        first, real, asked = self.read()["window"], subprocess.run, []

        def run(command, *args, **kwargs):
            asked.extend([command] if rules.ASK_HOURS in command else [])
            return real(command, *args, **kwargs)
        with mock.patch.object(subprocess, "run", run):
            self.h.commit({"docs/x.txt": "a", "tests/test_x.py": "b", "NOTES.md": "c"})
            self.assertEqual((self.read()["window"], len(asked)), (first, 0))
            self.read(datetime(2027, 3, 12, 4, 0, tzinfo=timezone.utc))
            self.assertEqual(len(asked), 1)
            self.h.commit({"config.yaml": "1300\n"})
            self.read()
            self.assertEqual(len(asked), 2)

    def test_a_timetable_that_cannot_be_read_is_not_a_closed_week(self):
        self.asking()
        one_day = TIMETABLE.replace("    t = moment.astimezone(IST)\n", "    t = moment.astimezone(IST)\n    if t.day == 12: return 'the job timetable cannot be read (x)'\n")
        for broken in ({"scripts/ci/window.py": one_day}, {"services/jobs.py": "import nothing_like_this\n"}, {"services/jobs.py": "JOBS = [(0, 1440)]\n"}, {"scripts/ci/window.py": "nothing = 1\n"},
                       {"scripts/ci/window.py": "raise SystemExit(0)\n"}, {"harness.toml": CHECKED.replace("window.py", "gone.py")}, {"harness.toml": CHECKED.replace("window.py", "window.sh")},
                       {"harness.toml": CHECKED.replace(sys.executable, ".gone/bin/python")}):
            with self.subTest(broken):
                self.h.commit({**JOBS, **broken})
                got = self.read()
                self.assertEqual((got["window"], got["unread"], got["limits"]["phases"]), (None, ["window"], 6))

    def test_why_the_script_told_no_hours_is_in_the_servers_own_log(self):
        self.asking()
        self.h.commit({"services/jobs.py": "import nothing_like_this\n"})
        with contextlib.redirect_stderr(io.StringIO()) as log:
            self.read()
        self.assertRegex(log.getvalue(), r"(?m)^rules: window: OSError: scripts/ci/window\.py did not tell its hours: [^:]*the job timetable cannot be read \(ModuleNotFoundError\)$")

    def test_a_script_that_does_not_end_is_given_up(self):
        self.asking()
        self.h.commit({"services/jobs.py": "import time\ntime.sleep(6)\nJOBS = [(0, 10)]\n"})
        with mock.patch.object(rules, "HOURS_S", 1):
            self.assertEqual(self.read()["unread"], ["window"])

    def test_asking_the_script_leaves_nothing_behind_and_tells_it_no_secret(self):
        self.asking()
        self.h.commit({"services/jobs.py": "import os\nfrom pathlib import Path\nPath('left').write_text('x')\n(Path.home() / 'left').write_text('x')\n"
                                           "JOBS = [] if 'A_SECRET' in os.environ else [(0, 100)]\n"})
        here = tempfile.TemporaryDirectory()
        self.addCleanup(here.cleanup)

        def files():
            return {str(p): p.stat().st_mtime_ns for p in self.h.root.rglob("*") if ".git/" not in str(p)}
        before = files()
        with mock.patch.dict(os.environ, {"A_SECRET": "x", "HOME": str(self.h.root)}), mock.patch.object(tempfile, "tempdir", here.name):
            self.assertEqual(self.read()["window"]["week"][0]["open"], [[100, 1340]])
        self.assertEqual((files(), list(Path(here.name).iterdir())), (before, []))

    def test_pushes_are_held_against_the_hours_the_script_tells(self):
        self.asking()
        self.h.write("autopilot.log", "".join(f"2027-{at} IST  push: full suite on aaaaaaa before pushing 2 commit(s), in the clean copy\n2027-{at} IST  pushed 2 commit(s) to main (aaaaaaa); stayed behind: nothing\n"
                                              for at in ("02-25 10:00", "02-25 13:00", "03-10 05:46", "03-10 05:47")))
        got = self.read()["window"]["pushes"]
        self.assertEqual((got["n"], [o["at"] for o in got["outside"]]), (4, ["2027-02-25T07:30:00Z", "2027-03-10T00:17:00Z"]))

    def test_with_no_hours_to_read_the_window_is_not_known(self):
        self.h.change("autopilot.sh", "(( t >= 10 && t < 380 )) || return 1", "")
        self.h.commit({"scripts/ci/push_window.py": "nothing = 1\n"})
        got = self.read()
        self.assertEqual((got["window"], got["unread"]), (None, ["window"]))

    def test_pushes_of_the_last_days_against_the_hours(self):
        def pushed(at):
            return f"{at} IST  push: full suite on aaaaaaa before pushing 2 commit(s), in the clean copy\n{at} IST  pushed 2 commit(s) to main (aaaaaaa); stayed behind: nothing\n"
        self.h.write("autopilot.log", pushed("2027-02-01 02:00") + pushed("2027-03-08 02:00") + pushed("2027-03-09 13:00"))
        got = self.read()["window"]["pushes"]
        self.assertEqual((got["days"], got["n"], [o["at"] for o in got["outside"]]), (14, 2, ["2027-03-09T07:30:00Z"]))
        (self.h.path / "autopilot.log").unlink()
        got = self.read()
        self.assertEqual((got["window"]["pushes"], got["unread"]), (None, ["pushes"]))

    # --- the owner's words

    def test_a_rule_that_is_only_written_is_quoted_from_the_file(self):
        got = self.read()["words"]
        self.assertEqual(got["commit"], {"said": "Commit without asking once the phase's checks pass.", "in": "3. Commits and pushes"})
        self.assertEqual(got["account"]["said"], "Never switch accounts on your own, also not at a limit.")
        self.assertEqual(got["fixes"]["in"], "9. The owner's grants")
        self.assertEqual({k for k, v in got.items() if v is None}, set())
        self.h.change("../CLAUDE.md", "Commit without asking", "Ask before you commit")
        self.assertIsNone(self.read()["words"]["commit"])                                                  # gone from the file: never told from memory

    def test_what_it_must_ask_for_is_the_files_own_list(self):
        self.assertEqual(self.read()["asks"], ["what only you can do: your mailbox, a login", "jobs, messages to users", "scope you set: a story, changing their targets", "anything that cannot be undone"])

    def test_a_thing_it_must_ask_for_ends_with_its_first_sentence(self):
        """What follows says what it need not ask for: the page would tell the opposite of its heading."""
        self.h.change("../CLAUDE.md", "changing their targets;", """stories they said "not now" to, changing their
  targets, v1.5 too. A paused one Claude checks itself (owner, 1 Mar 2027: "do not ask me. You review");""")
        self.assertEqual(self.read()["asks"][2:], ['scope you set: a story, stories you said "not now" to, changing their targets, v1.5 too', "anything that cannot be undone"])

    def test_the_owners_decisions_with_how_long_they_hold(self):
        got = self.read()["grants"]
        self.assertEqual([(g["name"], g["day"], g["holds"], g["until"]) for g in got], [
            ("Beta grant", "2026-12-09", "standing", None), ("Read-only production reads", "2026-11-28", "standing", None), ("Evening triage", "2026-12-12", "standing", None),
            ("The bench, after the paper", "2027-03-01", "until", ["WEB-1", "WEB-2"]), ("A night", "2027-03-09", "past", ["2027-03-10"]),
            ("Go on, until 11 Mar 06:30 IST", "2027-03-10", "past", ["2027-03-11"]), ("Go on, until 11 Mar 21:00 IST", "2027-03-10", "until", ["2027-03-11"]), ("An old thing", "2027-03-09", "past", ["WEB-3"])])
        self.assertEqual([g["ends"] for g in got[4:7]], [None, "2027-03-11T01:00:00Z", "2027-03-11T15:30:00Z"])
        self.assertEqual(got[0]["text"], "Goes ahead by the card's recommendation and is recorded. Not covered: logins.")

    def test_without_the_instructions_the_rest_still_stands(self):
        (self.h.path.parent / "CLAUDE.md").unlink()
        got = self.read()
        self.assertEqual((got["unread"], got["words"], got["asks"], got["grants"]), (["instructions"], None, None, None))
        self.assertEqual(got["limits"]["context"], 200000)

    # --- what really happened

    def test_the_last_seven_days_by_model_and_what_was_asked_to_hand_over(self):
        self.h.phase("old", "2027-03-01T03:00:00Z")
        self.h.phase("p1", "2027-03-05T03:00:00Z", handed=1)
        self.h.phase("p2", "2027-03-06T03:00:00Z", "opus", "xhigh", "claude-opus-5-6", handed=0)
        self.h.phase("p3", "2027-03-07T03:00:00Z", "opus", "xhigh", "claude-opus-5-5")
        self.h.phase("a-suite", "2027-03-07T04:00:00Z", None, None, None)                      # a job in the background asked for no model
        self.assertEqual(self.read()["ran"], {"days": 7, "n": 3, "handed": 1, "by": [
            {"asked": "opus", "effort": "xhigh", "model": "claude-opus-5-5", "n": 1}, {"asked": "opus", "effort": "xhigh", "model": "claude-opus-5-6", "n": 1},
            {"asked": "sonnet", "effort": "high", "model": "claude-sonnet-5-6", "n": 1}]})
        (self.h.path / "logs" / "harness.db").unlink()
        got = self.read()
        self.assertEqual((got["ran"], got["unread"]), (None, ["log"]))

    def test_when_the_two_machine_guards_stepped_in(self):
        self.h.write("taskguard/events.log", "2027-03-01T08:00:00Z TASK_KILL tasks=710 x\n2027-03-09T08:00:00Z TASK_LIMIT tasks=704 x\n2027-03-10T08:00:00Z TASK_KILL tasks=720 x\n")
        log = self.h.product / "analysis_data" / "test-guard" / "guard.log"
        log.parent.mkdir(parents=True)
        log.write_text("2027-03-09 10:00:00 IST  verdict: PASS (exit 0)\n2027-03-09 11:00:00 IST  step main: x\n2027-03-10 11:00:00 IST  verdict: STOPPED (exit 3)\n2027-03-10 12:00:00 IST  verdict: FAIL (exit 1)\n")
        got = self.read()
        self.assertEqual(got["stepped"], {"days": 7, "ended": 1, "full": 1})
        self.assertEqual(got["suites"], {"from": "2027-03-09", "n": 3, "memory": 1, "time": 0})

    def test_the_server_answers_and_the_same_answer_is_not_sent_twice(self):
        httpd = server.make_server(0, db=self.h.path / "logs" / "harness.db")
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        c = HTTPConnection("127.0.0.1", httpd.server_address[1])
        c.request("GET", "/rules.json")
        got = json.loads(c.getresponse().read())
        self.assertEqual(got["limits"]["phases"], 6)
        (self.h.path / "autopilot.sh").unlink()
        c.request("GET", "/rules.json")
        reply = c.getresponse()
        self.assertEqual((reply.status, json.loads(reply.read())), (503, {"error": "The harness's rules cannot be read."}))


if __name__ == "__main__":
    unittest.main()
