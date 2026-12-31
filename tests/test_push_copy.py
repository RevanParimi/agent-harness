"""HARNESS-16: unfinished work never blocks a push. The runner pushes main from its own clean copy.

Run: python3 -B -m unittest discover -s /home/coder/project/autopilot/tests

The real autopilot.sh runs on throwaway repositories (test_box_events.Sandbox); the stand-in for the
suite writes down where it ran and what it found there.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_box_events import Sandbox, script  # noqa: E402

LOOK = '''{ echo "at $(pwd -P)"; echo "commit $(git rev-parse HEAD)"; echo "files $(ls -A | tr '\\n' ' ')"
echo "done.py $(cat done.py 2>/dev/null)"; echo "args $*"; } >> "$SCEN/seen.log"'''
ANOMALY = 'echo "$(/bin/date -u +%FT%TZ) ANOMALY anon=2600MB" >> "$AUTOPILOT_EVENTS_LOG"'


class Pushes(Sandbox):
    def setUp(self):
        super().setUp()
        self.make_repo()
        self.copy = self.root / "home" / "autopilot-push" / "StockAgent"
        self.commit_file("done.py", "v = 1\n")
        self.git("push", "-q", "origin", "main")
        self.quiet_log()
        self.scenario("during_suite.sh", LOOK)

    def git(self, *args: str, cwd: Path | None = None) -> str:
        return subprocess.run(["git", "-C", str(cwd or self.repo), *args], env=self.env, check=True,
                              capture_output=True, text=True).stdout.strip()

    def commit_file(self, name: str, text: str) -> str:
        (self.repo / name).write_text(text)
        self.git("add", name)
        self.git("commit", "-q", "-m", f"finished: {name}")
        return self.git("rev-parse", "HEAD")

    def pushed(self) -> str:
        return self.git("rev-parse", "main", cwd=self.origin)

    def seen(self) -> str:
        path = self.scen / "seen.log"
        return path.read_text() if path.exists() else ""

    def the_checkout(self) -> tuple:
        """Everything a push must leave alone: the branch, the index, each file's bytes."""
        files = {str(p.relative_to(self.repo)): p.read_bytes() for p in self.repo.rglob("*")
                 if p.is_file() and ".git" not in p.relative_to(self.repo).parts}
        return (self.git("rev-parse", "--abbrev-ref", "HEAD"), self.git("rev-parse", "HEAD"),
                self.git("status", "--porcelain"), self.git("diff", "--cached"), files)


class UnfinishedWork(Pushes):
    """The card's three cases, and all of them at once."""

    def push_past(self, unfinished) -> str:
        finished = self.commit_file("done.py", "v = 2\n")
        unfinished()
        before = self.the_checkout()
        self.run_autopilot(max_phases=1)
        log = self.runner_log()
        self.assertEqual(self.pushed(), finished, log)
        self.assertEqual(self.the_checkout(), before)
        self.assertIn(f"at {self.copy.resolve()}\ncommit {finished}\n", self.seen())   # the suite's folder and commit
        self.assertIn("done.py v = 2", self.seen())
        self.assertNotIn("half", self.seen())
        sent = self.git("ls-tree", "-r", "--name-only", "main", cwd=self.origin)
        self.assertNotIn("half", sent + self.git("grep", "-c", "", "main", "--", "done.py", cwd=self.origin))
        return log

    def test_an_uncommitted_change_stays_behind(self):
        def unfinished():
            (self.repo / "done.py").write_text("v = 2\nhalf = written\n")
        log = self.push_past(unfinished)
        self.assertIn("pushed 1 commit(s) to main (", log)
        self.assertIn("stayed behind: 1 unfinished file(s): done.py", log)
        self.assertIn("Stayed behind in the checkout: 1 unfinished file(s): done.py.", self.notes())

    def test_a_staged_change_stays_behind(self):
        def unfinished():
            (self.repo / "half_staged.py").write_text("half\n")
            self.git("add", "half_staged.py")
        self.assertIn("1 unfinished file(s): half_staged.py", self.push_past(unfinished))

    def test_an_untracked_file_stays_behind(self):      # TOKEN-2's case: until HARNESS-16 it held the push
        log = self.push_past(lambda: (self.repo / "half_new.py").write_text("half\n"))
        self.assertIn("stayed behind: 1 unfinished file(s): half_new.py", log)

    def test_a_checkout_on_a_story_branch_stays_behind(self):      # until HARNESS-16: held without a log line
        def unfinished():
            self.git("checkout", "-q", "-b", "story/X")
            self.commit_file("half_story.py", "half\n")
        log = self.push_past(unfinished)
        self.assertIn("stayed behind: branch story/X (1 commit(s) not on main)", log)
        branches = self.git("for-each-ref", "--format=%(refname)", cwd=self.origin)
        self.assertEqual(branches, "refs/heads/main")

    def test_all_at_once(self):
        def unfinished():
            self.git("checkout", "-q", "-b", "story/X")
            self.commit_file("half_story.py", "half\n")
            (self.repo / "done.py").write_text("half\n")
            for n in range(6):
                (self.repo / f"half{n}.py").write_text("half\n")
        log = self.push_past(unfinished)
        self.assertIn("branch story/X (1 commit(s) not on main); 7 unfinished file(s): done.py, ", log)
        self.assertIn(" and 2 more", log)

    def test_nothing_unfinished_is_said_too(self):
        self.assertIn("stayed behind: nothing", self.push_past(lambda: None))

    def test_a_commit_made_during_the_suite_waits_for_its_own_suite(self):
        finished = self.commit_file("done.py", "v = 2\n")
        self.scenario("during_suite.sh", LOOK + '\n[ -f "$SCEN/once" ] || { touch "$SCEN/once"; '
                      'git -C "$AUTOPILOT_REPO" commit -q --allow-empty -m later; '
                      'git -C "$AUTOPILOT_ORIGIN" rev-parse main >> "$SCEN/first"; }')
        self.env["AUTOPILOT_ORIGIN"] = str(self.origin)
        self.scenario("phase1.sh", '"$SANDBOX_AP/autopilot.sh" pushing wait >/dev/null; '      # it runs beside (HARNESS-31)
                      'git -C "$AUTOPILOT_ORIGIN" rev-parse main >> "$SCEN/first"; finish NOTHING_LEFT')
        self.run_autopilot(max_phases=1)
        self.assertEqual((self.scen / "first").read_text().split()[-1], finished, self.runner_log())
        self.assertEqual(self.pushed(), self.git("rev-parse", "main"))       # the end of the run carries it
        self.assertEqual(self.seen().count("commit "), 2)


class TheCopy(Pushes):
    def push(self) -> str:
        finished = self.commit_file("done.py", f"v = '{self.seen().count('at ')}'\n")
        self.run_autopilot(max_phases=1)
        self.assertEqual(self.pushed(), finished, self.runner_log())
        self.assertEqual(self.seen().splitlines()[-4], f"commit {finished}")
        return self.seen().splitlines()[-3]                  # the files the suite found

    def test_it_is_made_new_for_each_push(self):
        self.push()
        (self.copy / "done.py").write_text("changed by somebody\n")
        (self.copy / "left.py").write_text("left by the last run\n")
        self.assertNotIn("left.py", self.push())
        self.assertEqual(self.git("worktree", "list").count("\n"), 1, "one copy, not one a push")

    def test_a_copy_cut_off_halfway_is_put_aside(self):
        self.push()
        (self.copy / ".git").unlink()                        # what a killed `git worktree remove` can leave
        (self.copy / "left.py").write_text("x\n")
        self.assertNotIn("left.py", self.push())
        aside = list(self.copy.parent.glob("StockAgent.aside-*"))
        self.assertEqual(len(aside), 1)
        self.assertTrue((aside[0] / "left.py").exists(), "moved, never deleted: it may be somebody's")

    def test_a_copy_that_is_gone_or_locked_is_made_again(self):
        self.push()
        shutil.rmtree(self.copy)
        self.push()
        self.git("worktree", "lock", str(self.copy))         # a killed `git worktree add` leaves it locked
        self.push()

    def test_the_tests_tools_come_from_the_checkout_and_survive_the_next_copy(self):
        (self.repo / ".git/info/exclude").write_text(".stockai/\nnode_modules/\n__pycache__/\n")
        self.commit_file("done.py", "v = 0\n")
        (self.repo / "tools/viewer").mkdir(parents=True)
        self.commit_file("tools/viewer/package.json", "{}\n")
        self.commit_file("package.json", "{}\n")
        for folder in ("node_modules", "tools/viewer/node_modules", "unfinished/node_modules", "__pycache__"):
            (self.repo / folder / "pkg").mkdir(parents=True)
            (self.repo / folder / "pkg/index.js").write_text(folder)
        self.push()
        self.push()                                          # removing the first copy removed the links, not what they name
        for folder in ("node_modules", "tools/viewer/node_modules"):
            self.assertTrue((self.copy / folder).is_symlink(), folder)
            self.assertEqual((self.copy / folder / "pkg/index.js").read_text(), folder)
        self.assertTrue((self.copy / ".stockai").is_symlink())
        self.assertFalse((self.copy / "__pycache__").exists())
        self.assertFalse((self.copy / "unfinished").exists())

    def test_an_unfinished_gitignore_drops_no_tool(self):
        # without node_modules the browser tests only skip, so a push would go out without them and say nothing
        self.commit_file(".gitignore", ".stockai/\nnode_modules/\n")
        self.commit_file("package.json", "{}\n")
        (self.repo / "node_modules/pkg").mkdir(parents=True)
        (self.repo / "node_modules/pkg/index.js").write_text("x\n")
        (self.repo / ".gitignore").write_text("# half written\n")
        self.push()
        self.assertTrue((self.copy / "node_modules").is_symlink())
        self.assertTrue((self.copy / ".stockai").is_symlink())

    def refused(self, why: str) -> None:
        self.commit()
        before = self.the_checkout()
        self.run_autopilot(max_phases=1)
        self.assertIn("push: the clean copy could not be made (", self.runner_log())
        self.assertIn(why, self.runner_log())
        self.assertIn(why, self.notes())
        self.assertIn("pushcopy off", self.notes())
        self.assertEqual(self.unpushed(), 1)
        self.assertEqual(self.seen(), "")
        self.assertEqual(self.the_checkout(), before)

    def test_a_repository_in_its_place_is_never_replaced(self):
        subprocess.run(["git", "init", "-q", str(self.copy)], env=self.env, check=True)
        (self.copy / "mine.py").write_text("x\n")
        self.refused("is a repository of its own")
        self.assertTrue((self.copy / "mine.py").exists())

    def test_a_link_to_somebodys_worktree_is_moved_not_followed(self):
        theirs = self.root / "theirs"
        self.git("worktree", "add", "-q", "-b", "story/Y", str(theirs))
        (theirs / "half.py").write_text("x\n")
        self.copy.parent.mkdir()
        self.copy.symlink_to(theirs)
        self.push()
        self.assertTrue((theirs / "half.py").exists())
        self.assertFalse(self.copy.is_symlink())

    def test_the_repository_or_a_folder_that_holds_it_is_never_the_copy(self):
        link = self.root / "link"
        link.symlink_to(self.repo)
        for place in (self.repo, self.root, link):
            with self.subTest(place=place):
                self.env["AUTOPILOT_PUSH_COPY"] = str(place)
                (self.ap / "autopilot.log").unlink(missing_ok=True)
                self.git("reset", "-q", "--hard", "origin/main")
                self.refused("holds the repository itself")

    def test_a_tool_that_cannot_be_linked_holds_the_push(self):
        # a missing node_modules only skips the browser tests: the suite would pass without them
        (self.repo / ".git/info/exclude").write_text(".stockai/\nnode_modules/\n")
        self.commit_file("package.json", "{}\n")
        self.git("push", "-q", "origin", "main")
        (self.repo / "node_modules").mkdir()
        (self.repo / "node_modules/a.js").write_text("x\n")
        real = shutil.which("ln")
        script(self.root / "bin/ln", f'#!/bin/sh\ncase "$*" in *node_modules*) exit 1 ;; esac\nexec {real} "$@"\n')
        self.refused("node_modules could not be linked")


class Holds(Pushes):
    """What held a push before still does, now with unfinished work about and through the copy."""

    def setUp(self):
        super().setUp()
        self.finished = self.commit_file("done.py", "v = 2\n")
        self.git("checkout", "-q", "-b", "story/X")
        (self.repo / "half.py").write_text("half\n")

    def held(self, *words: str) -> None:
        self.assertNotEqual(self.pushed(), self.finished)
        for text in words:
            self.assertIn(text, self.runner_log())
        self.assertFalse((self.ap / "runs/last_push").exists())

    def test_a_red_suite(self):
        self.scenario("suite_rc", "1")
        self.run_autopilot(max_phases=1)
        self.held("push: suite failed; not pushed")
        self.assertIn(f"the full suite failed on {self.finished[:7]}", self.notes())

    def test_a_closed_window(self):
        self.scenario("hour", "12")
        self.scenario("phase1.sh", 'cp "$SANDBOX_AP/autopilot.log" "$SCEN/between"; finish NOTHING_LEFT')
        self.scenario("on_sleep_10.sh", '[ -f "$SANDBOX_AP/flags/push_wait" ] && ' + ANOMALY + "; true")
        self.run_autopilot(max_phases=1)
        self.held("push: 1 commit(s) wait for a job-free window")
        self.assertEqual(self.seen(), "")

    def test_a_window_that_closes_during_the_suite(self):
        self.scenario("during_suite.sh", LOOK + '\necho 12 > "$SCEN/hour"')
        self.scenario("on_sleep_10.sh", '[ -f "$SANDBOX_AP/flags/push_wait" ] && ' + ANOMALY + "; true")
        self.run_autopilot(max_phases=1)
        self.held("push: the window closed during the suite")

    def test_a_box_event_before_and_during_the_suite(self):
        self.scenario("during_suite.sh", LOOK + "\n" + ANOMALY)
        self.run_autopilot(max_phases=1)
        self.held("held: ")
        self.assertEqual(self.seen().count("at "), 1)
        self.assertEqual(self.ap_sh("start", "1").returncode, 1)        # and no second try until it is seen

    def test_a_story_that_must_be_done_first(self):
        self.git("stash", "-q", "-u")
        self.git("checkout", "-q", "main")
        state = self.repo / "docs/planning/PI-2026-09/STATE.json"
        self.finished = self.commit_file(str(state.relative_to(self.repo)), state.read_text().replace("done", "todo"))
        self.run_autopilot(max_phases=1)
        self.held("held until OPS-002 is done")

    def test_an_origin_that_moved(self):
        other = self.root / "other"
        subprocess.run(["git", "clone", "-q", str(self.origin), str(other)], env=self.env, check=True)
        self.git("commit", "-q", "--allow-empty", "-m", "elsewhere", cwd=other)
        self.git("push", "-q", "origin", "main", cwd=other)
        self.run_autopilot(max_phases=1)
        self.held("push: origin/main moved; left for a session to rebase")
        self.assertEqual(self.seen(), "")

    def test_an_origin_that_moves_during_the_suite_is_not_overwritten(self):
        other = self.root / "other"
        subprocess.run(["git", "clone", "-q", str(self.origin), str(other)], env=self.env, check=True)
        self.git("commit", "-q", "--allow-empty", "-m", "elsewhere", cwd=other)
        self.scenario("during_suite.sh", LOOK + f'\ngit -C "{other}" push -q origin main 2>/dev/null')
        self.run_autopilot(max_phases=1)
        self.held("push failed (see above)")
        self.assertEqual(self.pushed(), self.git("rev-parse", "HEAD", cwd=other))

    def test_a_main_or_an_origin_that_cannot_be_read(self):
        # broken during the phase: a start with no readable main reads no harness.toml and starts nothing (HARNESS-10)
        self.scenario("phase1.sh", '"$SANDBOX_AP/autopilot.sh" pushing wait >/dev/null; '      # it runs beside (HARNESS-31)
                      'git -C "$AUTOPILOT_REPO" branch -q -m main gone; finish DONE')
        self.scenario("suite_rc", "1")           # so that the push before the phase leaves the commit waiting
        self.run_autopilot(max_phases=2)
        self.held("push: main could not be read in", "; next time")
        self.git("branch", "-q", "-m", "gone", "main")
        (self.scen / "phase1.sh").unlink()
        (self.scen / "suite_rc").unlink()
        (self.scen / "count").unlink()
        (self.ap / "autopilot.log").unlink()
        self.git("remote", "set-url", "origin", str(self.root / "nowhere"))
        self.run_autopilot(max_phases=1)
        self.held("push: fetch failed")


class TheSwitch(Pushes):
    """`pushcopy off`: the way it was before, from the checkout itself."""

    def test_it_goes_back_to_the_checkout_and_forth(self):
        self.assertIn("pushcopy: on", self.ap_sh("pushcopy").stdout)
        self.assertIn("pushcopy: OFF", self.ap_sh("pushcopy", "off").stdout)
        self.assertEqual(self.ap_sh("pushcopy", "of").returncode, 1)
        first = self.commit_file("done.py", "v = 2\n")
        self.run_autopilot(max_phases=1)
        self.assertEqual(self.pushed(), first, self.runner_log())
        self.assertIn(f"at {self.repo.resolve()}\ncommit {first}\n", self.seen())
        self.assertFalse(self.copy.exists())
        self.assertIn("pushcopy: on", self.ap_sh("pushcopy", "on").stdout)
        second = self.commit_file("done.py", "v = 3\n")
        self.run_autopilot(max_phases=1)
        self.assertEqual(self.pushed(), second, self.runner_log())
        self.assertIn(f"at {self.copy.resolve()}\ncommit {second}\n", self.seen())

    def test_off_holds_for_unfinished_files_and_for_a_branch_and_says_so(self):
        self.ap_sh("pushcopy", "off")
        before = self.pushed()
        self.commit_file("done.py", "v = 2\n")
        (self.repo / "half.py").write_text("half\n")
        self.run_autopilot(max_phases=1)
        self.assertIn("push: uncommitted or untracked files in the checkout (first: half.py)", self.runner_log())
        (self.repo / "half.py").unlink()
        self.git("checkout", "-q", "-b", "story/X")
        self.run_autopilot(max_phases=1)
        self.assertIn("push: the checkout is on story/X, not main", self.runner_log())
        self.assertEqual(self.pushed(), before)
        self.assertEqual(self.seen(), "", "no suite on a tree that is not the commit")


class Told(Pushes):
    def test_looking_takes_no_lock_in_the_checkout(self):
        # the phone's status page runs `status` while a phase works: a `git status` that rewrites the index
        # holds index.lock, and the phase's own `git add` or `git commit` at that moment fails
        os.utime(self.repo / "done.py", (1, 1))
        index = self.repo / ".git/index"
        before = index.read_bytes()
        self.assertIn("only in the checkout: nothing", self.ap_sh("status").stdout)
        self.assertEqual(index.read_bytes(), before)
        self.git("status")
        self.assertNotEqual(index.read_bytes(), before, "the control: a plain git status does rewrite it")

    def test_status_names_what_was_pushed_and_what_stayed_behind(self):
        status = self.ap_sh("status").stdout
        self.assertIn("--- push: from the runner's clean copy · last: none recorded", status)
        self.assertIn("now: nothing waits · only in the checkout: nothing", status)
        finished = self.commit_file("done.py", "v = 2\n")
        (self.repo / "half.py").write_text("half\n")
        self.run_autopilot(max_phases=1)
        (self.repo / "half.py").unlink()                     # what stayed behind then is still said later
        self.commit()
        self.git("checkout", "-q", "-b", "story/X")
        self.commit()
        status = self.ap_sh("status").stdout
        self.assertRegex(status, rf"last: \S+ \S+ IST, 1 commit\(s\) up to {finished[:7]}; stayed behind: "
                                 r"1 unfinished file\(s\): half.py\n")
        self.assertIn("now: 1 commit(s) go out in this window, once the box is free · only in the checkout: "
                      "branch story/X (1 commit(s) not on main)",
                      status)
        self.ap_sh("pushcopy", "off")
        self.assertIn("from the checkout (pushcopy is off)", self.ap_sh("status").stdout)


class ThePrepushRun(Pushes):
    def test_the_checks_name_the_exact_commit_and_the_guards_log_stays_in_the_repository(self):
        for name in ("proof.py", "scan_secrets.py"):
            (self.ap / name).write_text(f"import sys\nprint('{name}', *sys.argv[1:])\n")
        script(self.repo / ".stockai/bin/python", '#!/bin/sh\necho "suite $*"\n')
        finished = self.commit_file("done.py", "v = 2\n")
        self.git("checkout", "-q", "-b", "story/X")          # HEAD in the checkout is another commit
        self.commit_file("half.py", "half\n")
        self.run_autopilot(max_phases=1)
        self.assertEqual(self.pushed(), finished, self.runner_log())
        said = (self.ap / "last_suite.log").read_text()
        self.assertIn(f"proof.py --inbox origin/main..{finished}\n", said)
        self.assertIn(f"scan_secrets.py --inbox --range origin/main..{finished}\n", said)
        self.assertIn(f"scan_secrets.py --integrity --expect-hooks --repo {self.copy}\n", said)
        self.assertIn(f"guarded_suite.py --log {self.repo.resolve()}/analysis_data/test-guard/guard.log\n", said)


if __name__ == "__main__":
    unittest.main()
