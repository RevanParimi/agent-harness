"""The Sunday slot (owner, 29 Dec 2026: "group into compatible schedulers instead of having too many"):
the weekly fuzz of the hooks (fuzz.py), the monthly check's three new parts (leftovers.py through tidy.py),
and evening.py, which starts both. Invented commands and repositories; nothing real is read or written.

Run: python3 -B -m unittest discover -s /home/coder/project/autopilot/tests
"""
from __future__ import annotations

import gzip
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import test_tidy
from test_tidy import SOURCE, load

UNUSED, TESTED = "Functions nothing uses", "Functions only tests use"
GONE, STILL = "Documents that name something gone", "Switches nobody has moved for months"
KEY = "sk-ant-" + "api03-" + "Q7x" * 12


class Fuzz(unittest.TestCase):
    def setUp(self):
        self.ap = Path(tempfile.mkdtemp(prefix="fuzz-"))
        self.addCleanup(shutil.rmtree, self.ap, True)
        p = mock.patch.dict(os.environ, {"AUTOPILOT_RUN_ID": "fuzz"})
        p.start()
        self.addCleanup(p.stop)
        self.m = load("fuzz")
        self.m.AP, self.m.FUZZ_S = self.ap, 20
        self.addCleanup(setattr, self.m.pretool_bash, "WRAPPERS", dict(self.m.pretool_bash.WRAPPERS))
        (self.ap / "INBOX.md").write_text("# Owner's inbox\n\n## New\n\n## Taken\n")
        self.keep("ls -la", "git status && echo 'a b'", "python3 - <<'EOF'\nprint(1)\nEOF")

    def keep(self, *commands, name="s.jsonl"):
        rows = [{"message": {"content": [{"type": "tool_use", "name": "Bash", "input": {"command": c}}]}} for c in commands]
        rows += ["not a row", {"message": "text"}, {"message": {"content": [{"type": "tool_result", "content": "1 passed"}]}}]
        path = self.ap / "logs/raw/b" / (name + ".gz")
        path.parent.mkdir(parents=True, exist_ok=True)
        with gzip.open(path, "wt") as fh:
            fh.writelines((r if isinstance(r, str) else json.dumps(r)) + "\n" for r in rows)
        return path

    def at(self, day, hour=19):
        return datetime(2027, 1, day, hour, 0, tzinfo=self.m.IST)              # 3 Jan 2027 is a Sunday

    def run_(self, day=3):
        for path in (self.ap / "logs/raw").rglob("*.gz"):                       # written "this week"
            os.utime(path, (self.at(day).timestamp() - 3600,) * 2)
        return self.m.run(self.at(day))

    def lines(self):
        return [l for l in (self.ap / "INBOX.md").read_text().splitlines() if l.startswith("- ")]

    def test_the_hooks_as_they_are_name_nothing_and_leave_one_log_line(self):
        rc, said = self.run_()
        self.assertEqual((rc, said), (0, "nothing new, 6 inputs from 3 commands of the week"))
        self.assertEqual(self.lines(), [])
        self.assertFalse((self.ap / "tidy").exists())
        self.assertEqual((self.ap / "autopilot.log").read_text().count("\n"), 1)

    def test_a_crash_is_named_once_with_a_redacted_example(self):
        self.keep(f"curl -H 'x-api-key: {KEY}' boom")
        def broken(command, output):
            if "boom" in command:
                raise KeyError("x")
        with mock.patch.dict(self.m.TARGETS, {"three tries": broken}):
            self.assertIn("1 new", self.run_(3)[1])
            [listed] = (self.ap / "tidy").iterdir()
            text = listed.read_text()
            self.assertIn("three tries: KeyError in ", text)
            self.assertIn("boom", text)
            self.assertNotIn(KEY, text)
            [line] = self.lines()
            self.assertIn(str(listed), line)
            self.assertIn("nothing new", self.run_(10)[1])
            self.assertEqual(len(self.lines()), 1)
        self.run_(17)                                                           # mended, so forgotten
        with mock.patch.dict(self.m.TARGETS, {"three tries": broken}):
            self.assertIn("1 new", self.run_(24)[1])

    def test_a_reading_that_never_ends_is_cut_and_named(self):
        def endless(command, output):
            while True:
                pass
        self.m.SLOW_S = .05
        with mock.patch.dict(self.m.TARGETS, {"the secret scan": endless}):
            self.run_()
        self.assertIn("the secret scan: a reading over", next((self.ap / "tidy").iterdir()).read_text())

    def test_a_spelling_the_rails_no_longer_see_is_named(self):
        self.assertEqual(self.m.spelled(), {})
        del self.m.pretool_bash.WRAPPERS["flock"]
        found = self.m.spelled()
        self.assertIn("a recursive delete passes as `flock /tmp/l …`", found)
        self.assertIn("a force push passes as `flock /tmp/l …`", found)

    def test_a_runner_the_rails_do_not_know_is_named_when_a_phase_uses_it(self):
        self.assertEqual(self.m.behind(["taskset -c 0 python3 a.py", "grep taskset x"]).keys(),
                         {"the safety rails do not look behind `taskset`"})
        self.assertEqual(self.m.behind(["ionice -c 3 python3 a.py", "unshare -rn ls", "echo taskset python3"]), {})

    def test_an_old_transcript_and_a_damaged_one_are_left_out(self):
        self.keep("old one", name="old.jsonl")
        (self.ap / "logs/raw/b/bad.jsonl.gz").write_bytes(b"\x1f\x8bnot a gzip file")
        os.utime(self.ap / "logs/raw/b/old.jsonl.gz", (1, 1))
        commands, _ = self.m.kept(datetime(2026, 1, 1, tzinfo=self.m.IST), self.ap / "logs/raw")
        self.assertEqual(sorted(commands)[0][:2], "gi")
        self.assertNotIn("old one", commands)

    def test_it_runs_no_command_it_reads(self):
        mark = self.ap / "ran"
        self.keep(f"touch {mark}", f"git status; touch {mark}")
        self.run_()
        self.assertFalse(mark.exists())

    def test_due_once_a_week_from_sunday_1830_and_later_if_the_box_was_off(self):
        self.assertTrue(self.m.due(self.at(3, 19)))
        self.run_(3)
        for day, hour, due in ((3, 20, False), (9, 23, False), (10, 18, False), (10, 19, True), (12, 9, True)):
            with self.subTest(day=day, hour=hour):
                self.assertEqual(self.m.due(self.at(day, hour)), due)
        with mock.patch.object(self.m, "run", side_effect=AssertionError("not due")):
            self.assertEqual(self.m.main(["--if-due"], self.at(9)), 0)

    def test_an_inbox_without_its_heading_is_said_and_tried_again(self):
        (self.ap / "INBOX.md").write_text("empty\n")
        del self.m.pretool_bash.WRAPPERS["flock"]
        self.assertEqual(self.run_()[0], 1)
        self.assertTrue(self.m.due(self.at(3)))

    def test_it_starts_as_evening_starts_it(self):
        r = subprocess.run([sys.executable, "-I", str(SOURCE / "fuzz.py"), "--nothing"], capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stderr), (2, ""))


class Leftovers(test_tidy.Tidy):
    """On test_tidy's small project."""

    def names(self, kind):
        return [i.split(" ", 1)[0].split("::")[-1] for i in self.found()[kind]]

    def test_a_function_nothing_uses_and_one_only_tests_use(self):
        self.write("StockAgent/core/used.py", "X = 1\ndef alone():\n    return 1\ndef tried(): pass\ndef called(): pass\n"
                   "class Kept:\n    def forgotten(self): pass\n    def __repr__(self): return ''\n    def visit_Name(self): pass\n"
                   "@app.get('/x')\ndef route(): pass\ndef page(): pass\n")
        self.write("StockAgent/core/app.py", "from core import used\nused.called(); used.Kept()\n")
        self.write("StockAgent/web/a.js", "fetch('page')\n")
        self.write("StockAgent/tests/test_used.py", "used.tried()\ndef helper(): pass\n")
        self.write("StockAgent/docs/planning/BACKLOG.md", "alone is unused\n")
        self.commit(self.repo)
        self.assertEqual(self.names(UNUSED), ["alone", "forgotten"])
        self.assertEqual(self.names(TESTED), ["tried"])
        self.assertIn("StockAgent/core/used.py::alone (2 lines)", self.found()[UNUSED])
        self.known["kept_at_step3"] = {"StockAgent/core/used.py::alone": "called by hand"}
        self.assertEqual(self.names(UNUSED), ["forgotten"])

    def test_a_document_that_names_something_gone(self):
        self.write("autopilot/autopilot.sh", "case $1 in\n  status)\n    x ;;\n  start|stop) y ;;\nesac\n")
        self.write("autopilot/README.md", "`autopilot.sh status`, `autopilot.sh stop now` and `autopilot.sh dance`\n")
        self.write("StockAgent/docs/guide.md", "`core/app.py` calls `core/lost.py`\n")
        self.write("StockAgent/docs/2026-07-01-plan.md", "`core/app.py` calls `core/lost.py`\n")      # a record of its day
        self.write("StockAgent/docs/index.md", "guide.md 2026-07-01-plan.md\n")
        self.commit(self.repo)
        self.commit(self.ap)
        self.assertEqual(self.found()[GONE], ["StockAgent/docs/guide.md names core/lost.py",
                                              "autopilot/README.md names autopilot.sh dance"])

    def test_a_switch_with_a_rollback_note_that_nobody_moved(self):
        self.write("StockAgent/config.yaml", "run: core/app.py\nshelf:\n  # ROLLBACK LINE: enabled: false\n  enabled: true\n"
                   "  size: 3\n  plain: true\nprobe:\n  mode: true   # false is the rollback\n")
        with mock.patch.dict(os.environ, {"GIT_COMMITTER_DATE": "2026-09-01T00:00:00Z"}):
            self.commit(self.repo)
        def said(*when):
            return [i.split(" ", 1)[0] for i in self.m.check(self.root, self.known, {}, self.at(*when))[0][STILL]]
        self.assertEqual(said(2026, 10, 1), [])
        self.assertEqual(said(2026, 11, 5), ["StockAgent/config.yaml::shelf.enabled", "StockAgent/config.yaml::probe.mode"])


for name in dir(test_tidy.Tidy):                  # its own tests run in test_tidy, not a second time here
    if name.startswith("test_"):
        setattr(Leftovers, name, None)


class Slot(unittest.TestCase):
    def test_the_scheduler_starts_each_and_one_that_fails_holds_up_no_other(self):
        m = load("evening")
        ran, logged = [], []
        with mock.patch.object(m, "log", logged.append), \
                mock.patch.object(m, "command", lambda args, limit: (ran.append(Path(args[3]).name) or (1, "broken") if "tidy" in args[3] else (0, ""))):
            ran.clear()
            said = m.sunday_checks({})
            self.assertEqual(m.sunday_checks(said), said)
        self.assertEqual(logged, ["the monthly clean-up check failed (exit 1): broken"], "said once")

    def test_every_check_is_in_the_one_slot(self):
        m = load("evening")
        ran = []
        with mock.patch.object(m, "command", lambda args, limit: ran.append((Path(args[3]).name, args[4])) or (0, "")):
            m.sunday_checks({})
        self.assertEqual(ran, [("tidy.py", "--if-due"), ("fuzz.py", "--if-due"), ("goals.py", "--if-due"),
                               ("sweep_tmp.py", "--if-due")])


if __name__ == "__main__":
    unittest.main()
