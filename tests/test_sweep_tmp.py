"""The daily sweep of /tmp (sweep_tmp.py). Everything happens in a made-up /tmp; the real one is never read.

Run: python3 -B -m unittest discover -s /home/coder/project/autopilot/tests
"""
from __future__ import annotations

import fcntl
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from test_tidy import load

LONG_AGO = 40 * 86400


class Sweep(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="sweep-test-"))
        self.addCleanup(shutil.rmtree, self.base, True)
        self.tmp, self.root = self.base / "tmp", self.base / "project"
        self.tmp.mkdir()
        self.root.mkdir()
        self.m = load("sweep_tmp")
        self.m.TMP, self.m.ROOT = self.tmp, self.root
        self.m.STATE, self.m.LOG = self.base / "flags" / "s.json", self.base / "a.log"
        self.m.LOCK = self.base / "lock"
        # a file's change time cannot be set back, so the clock goes forward instead
        self.later = time.time() + LONG_AGO

    def make(self, name, text="x"):
        d = self.tmp / name
        d.mkdir(parents=True)
        (d / "f").write_text(text)
        return d

    def goes(self, now=None):
        go, kept = self.m.judge(self.tmp, now or self.later)
        return {str(p.relative_to(self.tmp)) for p, _ in go}, kept

    def git(self, at, *a):
        r = subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", "-C", str(at), *a], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        return r.stdout.strip()

    def repo(self):
        at = self.root / "StockAgent"
        at.mkdir()
        self.git(at, "init", "-q")
        (at / "a").write_text("1")
        self.git(at, "add", "a")
        self.git(at, "commit", "-qm", "one")
        return at

    def test_our_leftovers_go_and_everything_else_stays(self):
        ours = {"tmpab12cd_9", "nse-ab12cd_9", "sa-test-guard-ab12cd_9", "stockagent-tests-ab12cd_9", "harness34-ab12cd_9",
                ".org.chromium.Chromium.aB12cD", "playwright-artifacts-aB12cD", "pytest-of-me/pytest-12",
                "claude-1000/s/123456789012", "archive/tmpab12cd_9"}
        others = ["tmp", "tmpfiles", "tmpAB12CD_9", "nse-data", "my-notes", "archive/report", "claude-1000/-home-me/1234/scratchpad",
                  "claude-1000/s/notes", "pytest-of-me/pytest-keep", "cc-socks"]
        for n in [*ours, *others]:
            self.make(n)
        self.assertEqual(self.goes()[0], ours)

    def test_the_newest_file_inside_decides_not_the_folder(self):
        d = self.make("tmpab12cd_9")
        now = time.time() + 30 * 3600
        self.assertEqual(self.goes(now)[0], {"tmpab12cd_9"})
        os.utime(d / "f", (now - 3600, now - 3600))
        os.utime(d, (1, 1))
        got, kept = self.goes(now)
        self.assertEqual((got, kept["too new"]), (set(), 1))

    def test_a_session_keeps_its_scratch_for_three_days(self):
        self.make("claude-1000/s/123456789012")
        self.assertEqual(self.goes(time.time() + 70 * 3600)[0], set())
        self.assertEqual(self.goes(time.time() + 74 * 3600)[0], {"claude-1000/s/123456789012"})

    def test_what_a_program_uses_stays(self):
        held, named, inside = self.make("tmpheld_123"), self.make("tmpnamed_12"), self.make("tmpcwd_1234")
        self.make("tmpfree_123")
        program = "import sys,time; f=open(sys.argv[1]); print(1, flush=True); time.sleep(60)"
        p = subprocess.Popen([sys.executable, "-c", program, str(held / "f")], cwd=inside, stdout=subprocess.PIPE,
                             env={**os.environ, "WORK": str(named)})
        self.addCleanup(p.stdout.close)
        self.addCleanup(p.wait)
        self.addCleanup(p.kill)
        p.stdout.readline()
        got, kept = self.goes()
        self.assertEqual((got, kept["in use"]), ({"tmpfree_123"}, 3))

    def test_nothing_goes_when_the_programs_or_the_work_copies_cannot_be_read(self):
        self.make("tmpab12cd_9")
        with mock.patch.object(self.m, "PROC", self.base / "none"):
            self.assertEqual(self.goes()[0], set())
        (self.root / "StockAgent").mkdir()                  # no repository: git cannot answer
        with mock.patch.dict(os.environ, {"GIT_CEILING_DIRECTORIES": str(self.root)}):
            self.assertEqual(self.goes()[0], set())

    def test_a_listed_work_copy_stays(self):
        at = self.repo()
        self.git(at, "worktree", "add", "-q", "--detach", str(self.tmp / "proof-ab12cd_9" / "tree"))
        got, kept = self.goes()
        self.assertEqual((got, kept["a work copy"]), (set(), 1))

    def test_a_copy_goes_only_when_we_have_all_its_commits(self):
        at = self.repo()
        for n in ("tmpsame_123", "tmpmore_123", "tmpside_123"):
            subprocess.run(["git", "clone", "-q", str(at), str(self.tmp / n)], check=True)
        self.git(self.tmp / "tmpmore_123", "commit", "-q", "--allow-empty", "-m", "only here")
        side = self.tmp / "tmpside_123"
        self.git(side, "checkout", "-qb", "side")
        self.git(side, "commit", "-q", "--allow-empty", "-m", "on a branch only")
        self.git(side, "checkout", "-q", "-")
        toy = self.make("tmptoy_1234")                      # a test's own repository is no work of ours
        self.git(toy, "init", "-q")
        self.git(toy, "commit", "-q", "--allow-empty", "-m", "toy")
        got, kept = self.goes()
        self.assertEqual(got, {"tmpsame_123", "tmptoy_1234"})
        self.assertEqual(kept["holds a commit that is nowhere else"], 2)

    def test_a_link_is_never_followed(self):
        far = self.base / "precious"
        far.mkdir()
        (far / "f").write_text("keep")
        (self.make("tmpab12cd_9") / "out").symlink_to(far)
        (self.tmp / "tmplink_123").symlink_to(far)
        with mock.patch.object(self.m.time, "time", lambda: self.later):
            self.m.sweep(self.tmp, look=False)
        self.assertEqual(sorted(os.listdir(self.tmp)), [])
        self.assertEqual((far / "f").read_text(), "keep")

    def test_a_folder_that_cannot_be_read_stays(self):
        if os.getuid() == 0:
            self.skipTest("root reads everything")
        d = self.make("tmpab12cd_9") / "shut"
        d.mkdir()
        d.chmod(0)
        self.addCleanup(d.chmod, 0o700)
        got, kept = self.goes()
        self.assertEqual((got, kept["cannot be read"]), (set(), 1))

    def test_look_removes_nothing_and_a_sweep_waits_for_the_suite(self):
        d = self.make("tmpab12cd_9")
        self.m.LOCK.write_text("")
        with mock.patch.object(self.m.time, "time", lambda: self.later), mock.patch("builtins.print"):
            self.assertEqual(self.m.main(["--look"]), 0)
            self.assertTrue(d.exists())
            self.assertFalse(self.m.STATE.exists())
            with self.m.LOCK.open() as fh:
                fcntl.flock(fh, fcntl.LOCK_EX)
                self.m.main([])
                self.assertTrue(d.exists())
                self.assertFalse(self.m.STATE.exists(), "it is asked again, not counted as the day's")
            self.m.main([])
        self.assertFalse(d.exists())
        self.assertIn("1 leftovers removed", self.m.LOG.read_text())

    def test_due_once_a_day_from_1830(self):
        at = lambda d, h, mi: datetime(2026, 12, d, h, mi, tzinfo=self.m.IST)
        self.assertFalse(self.m.due(at(30, 18, 29)))
        self.assertTrue(self.m.due(at(30, 18, 30)))
        with mock.patch.object(self.m, "now_ist", lambda: at(30, 18, 40)), mock.patch("builtins.print"):
            self.m.main(["--if-due"])
        self.assertFalse(self.m.due(at(30, 23, 0)))
        self.assertTrue(self.m.due(at(31, 18, 30)))

    def test_the_scheduler_calls_it(self):
        self.assertIn("sweep_tmp.py", [script for script, _ in load("evening").SUNDAY])


if __name__ == "__main__":
    unittest.main()
