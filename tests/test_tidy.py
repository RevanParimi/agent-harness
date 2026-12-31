"""The monthly clean-up check (CLEAN-008 step 3; card `devops-product/docs/CLEANUP-REVIEW.md`): a new
unused file is named once; a known one is not; a used old file is not; an unreadable folder is
reported, not skipped silently. It moves and deletes nothing.

Run: python3 -B -m unittest discover -s /home/coder/project/autopilot/tests

A small project folder with two git repositories, made per test; nothing real is touched.
"""
from __future__ import annotations

import importlib.util
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

SOURCE = Path(__file__).resolve().parent.parent
FILES = "Files nothing refers to"
TOP = "New top-level files and folders that nothing names"
DOCS = "Documents whose code is all gone"
BRANCHES = "Merged branches"
COPIES = "Finished work copies (merged, nothing uncommitted; ignored files not looked at)"
GROWN = "Folders grown by more than 200 MB"


def load(name: str):
    spec = importlib.util.spec_from_file_location(f"{name}_under_tidy", SOURCE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class Tidy(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="tidy-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.m = load("tidy")
        self.m.ROOT, self.m.AP = self.root, self.root / "autopilot"
        self.repo, self.ap = self.root / "StockAgent", self.root / "autopilot"
        tasks = {"tasks": [{"id": "FIX-1", "status": "done"}, {"id": "PR-2", "status": "todo"}]}
        self.write("StockAgent/docs/planning/PI-2026-09/STATE.json", json.dumps(tasks))
        self.write("StockAgent/core/__init__.py", "")
        self.write("StockAgent/core/app.py", "from core import used\n")
        self.write("StockAgent/core/used.py", "X = 1\n")
        self.write("StockAgent/config.yaml", "run: core/app.py\n")
        self.write("StockAgent/.gitignore", "analysis_data/\n")
        self.write("StockAgent/core/known_unused.py", "")
        self.write("StockAgent/core/seeds/auto.yaml", "a: 1\n")
        self.write("autopilot/autopilot.sh", "echo\n")
        self.write("autopilot/README.md", "`autopilot.sh` starts it.\n")
        self.write("autopilot/INBOX.md", "# Owner's inbox\n\n## New\n\n## Taken\n")
        self.write("autopilot/.gitignore", "INBOX.md\nflags/\ntidy/\nautopilot.log\n")
        for repo in (self.repo, self.ap):
            self.git(repo, "init", "-q", "-b", "main")
            self.git(repo, "config", "user.email", "t@t")
            self.git(repo, "config", "user.name", "t")
            self.commit(repo)
        self.known = {
            "judged_at": "2026-12-24 09:50 IST",
            "top_level": {".": ["StockAgent", "autopilot", "devops-product"],
                          "StockAgent": [".git", "core", "docs", "config.yaml", "analysis_data"],
                          "StockAgent/analysis_data": [],
                          "autopilot": [".git", ".gitignore", "autopilot.sh", "README.md", "INBOX.md", "flags",
                                        "autopilot.log"]},
            "size_mb": {".": 1, "StockAgent": 1, "StockAgent/analysis_data": 0},
            "unnamed_but_kept": ["core/seeds/auto.yaml"],
            "items": [{"id": "Q", "verdict": "ask", "paths": ["StockAgent/core/known_unused.py"]}],
        }
        self.save_known()

    # ---- helpers
    def write(self, rel: str, text: str = "") -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def git(self, repo: Path, *args: str) -> None:
        subprocess.run(["git", "-C", str(repo), "-c", "core.hooksPath=/dev/null", *args], check=True,
                       capture_output=True)

    def commit(self, repo: Path) -> None:
        self.git(repo, "add", "-A")
        self.git(repo, "commit", "-q", "--allow-empty", "-m", "c")

    def save_known(self):
        self.write("devops-product/docs/cleanup-known.json", json.dumps(self.known))

    def at(self, *when) -> datetime:
        return datetime(*when, tzinfo=self.m.IST)

    def run_check(self, day: int = 25) -> tuple[int, str]:
        return self.m.run(self.at(2026, 12, day, 9, 0))

    def found(self) -> dict:
        state = self.m.load(self.ap / "flags/tidy.json")
        found, errors, _ = self.m.check(self.root, self.known, state)
        self.assertEqual(errors, [])
        return found

    def inbox_lines(self) -> list[str]:
        return [l for l in (self.ap / "INBOX.md").read_text().splitlines() if l.startswith("- ")]

    def tree(self) -> set[str]:
        """Every file outside what the check itself writes."""
        out = set()
        for here, _, names in os.walk(self.root):
            for name in names:
                rel = os.path.relpath(os.path.join(here, name), self.root)
                if not rel.startswith(("autopilot/tidy/", "autopilot/flags/", "autopilot/.git/",
                                       "StockAgent/.git/")) and rel != "autopilot/autopilot.log":
                    out.add(rel)
        return out

    # ---- the card's four
    def test_a_quiet_project_names_nothing_and_writes_one_log_line(self):
        self.assertEqual(self.run_check(), (0, "nothing new since the review"))
        self.assertEqual(self.inbox_lines(), [])
        self.assertFalse((self.ap / "tidy").exists())
        self.assertEqual((self.ap / "autopilot.log").read_text().count("\n"), 1)

    def test_a_new_unused_file_is_named_once(self):
        self.write("StockAgent/core/lonely.py", "Y = 1\n")
        self.commit(self.repo)
        before = self.tree()
        rc, said = self.run_check()
        self.assertEqual(rc, 0)
        self.assertIn("1 new", said)
        [listed] = (self.ap / "tidy").iterdir()
        self.assertIn("- StockAgent/core/lonely.py\n", listed.read_text())
        [line] = self.inbox_lines()
        self.assertIn(str(listed), line)
        self.assertLess((self.ap / "INBOX.md").read_text().index(line), (self.ap / "INBOX.md").read_text().index("## Taken"))
        self.assertEqual(self.run_check(26), (0, "nothing new since the review"))
        self.assertEqual(len(self.inbox_lines()), 1)
        self.assertEqual(self.tree(), before, "it moves and deletes nothing")

    def test_what_went_away_and_came_back_is_named_again(self):
        path = self.write("StockAgent/core/lonely.py", "Y = 1\n")
        self.commit(self.repo)
        self.run_check()
        path.unlink()
        self.commit(self.repo)
        self.run_check(26)
        self.write("StockAgent/core/lonely.py", "Y = 2\n")
        self.commit(self.repo)
        self.assertIn("1 new", self.run_check(27)[1])

    def test_known_files_are_not_named(self):
        self.write("StockAgent/core/seeds/bank.yaml", "b: 1\n")     # its folder is loaded by name
        self.write("StockAgent/core/kept.py", "")
        self.known["kept_at_step3"] = {"StockAgent/core/kept.py": "cited by date"}
        self.commit(self.repo)
        self.assertEqual(self.found()[FILES], [])

    def test_used_files_are_not_named(self):
        self.write("StockAgent/core/pkg/__init__.py", "")
        self.write("StockAgent/core/pkg/a.py", "from .b import thing\n")
        self.write("StockAgent/core/pkg/b.py", "thing = 1\n")
        self.write("StockAgent/core/deep.py", "")
        self.write("StockAgent/core/late.py", "\ufeffdef f():\n    from core import deep\n")   # a BOM, a late import
        self.write("StockAgent/core/patched.py", "")
        self.write("StockAgent/scripts/run.sh", "")
        self.write("StockAgent/scripts/sib.py", "")
        self.write("StockAgent/scripts/main.py", "import sib\n")
        self.write("StockAgent/.github/ci.yml", "run: bash scripts/run.sh\n")
        self.write("StockAgent/tests/test_x.py", "mock('core.patched.f'); 'core/pkg/a.py'; 'late.py'; 'main.py'\n")
        self.write("StockAgent/docs/guide.md", "# g\n")
        self.write("StockAgent/docs/index.md", "[g](guide.md)\n")
        self.write("StockAgent/docs/planning/note.md", "see index.md\n")
        self.commit(self.repo)
        self.assertEqual(self.found()[FILES], [])

    def test_a_mention_in_planning_records_or_a_list_of_files_is_no_use_of_code(self):
        self.write("StockAgent/core/lonely.py", "")
        self.write("StockAgent/docs/planning/BACKLOG.md", "`core/lonely.py` is unused\n")
        self.write("StockAgent/docs/PRODUCT_MAP.md", "core/lonely.py\n")
        self.write("StockAgent/tools/architecture_map/model/model.json", '["core/lonely.py"]')
        self.commit(self.repo)
        self.assertEqual(self.found()[FILES], ["StockAgent/core/lonely.py"])

    def test_an_unreadable_folder_is_said_at_every_run(self):
        locked = self.root / "StockAgent/analysis_data/locked"
        locked.mkdir(parents=True)
        os.chmod(locked, 0)
        self.addCleanup(os.chmod, locked, 0o700)
        if os.access(locked, os.R_OK):
            self.skipTest("this user reads every folder")
        self.write("StockAgent/core/app2.py", "'analysis_data/locked'\n")
        self.write("StockAgent/core/app.py", "from core import used, app2\n")
        self.commit(self.repo)
        for day in (25, 26):
            rc, said = self.run_check(day)
            self.assertEqual(rc, 0)
            self.assertIn("1 new", said)
        text = sorted((self.ap / "tidy").iterdir())[-1].read_text()
        self.assertIn("cannot read StockAgent/analysis_data/locked/", text)

    # ---- the rest of what it names
    def test_new_top_level_things_nothing_names(self):
        self.write("stray.txt")
        self.write("scratch/x")
        self.write("StockAgent/analysis_data/pr050/x")
        self.write("StockAgent/analysis_data/forgotten/x")
        self.write("StockAgent/docs/planning/receipt.md", "Outputs in `analysis_data/pr050/`.\n")
        self.commit(self.repo)
        self.assertEqual(self.found()[TOP], ["scratch/", "stray.txt", "StockAgent/analysis_data/forgotten/"])

    def test_documents_whose_code_is_all_gone(self):
        self.write("StockAgent/docs/old.md", "`core/removed.py` does it, see scripts/gone.sh\n")
        self.write("StockAgent/docs/half.md", "`core/removed.py` and `core/used.py`\n")
        self.write("autopilot/protocol.md", "run `core/used.py` in the product\n")   # the other repository's file
        self.write("StockAgent/core/app.py", "from core import used\n# docs: old.md half.md protocol.md\n")
        self.commit(self.repo)
        self.commit(self.ap)
        self.assertEqual(self.found()[DOCS], ["StockAgent/docs/old.md"])

    def test_merged_branches_and_finished_copies(self):
        for branch in ("story/FIX-1", "story/PR-2", "lane"):
            self.git(self.repo, "branch", branch)
        self.git(self.repo, "checkout", "-q", "-b", "open")
        self.commit(self.repo)
        self.git(self.repo, "checkout", "-q", "main")
        outside = Path(tempfile.mkdtemp(prefix="tidy-wt-"))
        self.addCleanup(shutil.rmtree, outside, True)
        self.git(self.ap, "worktree", "add", "-q", "-b", "done-lane", str(outside / "clean"))
        self.git(self.ap, "worktree", "add", "-q", "-b", "busy-lane", str(outside / "busy"))
        (outside / "busy/new.txt").write_text("unfinished")
        found = self.found()
        self.assertEqual(found[BRANCHES], ["StockAgent: lane", "StockAgent: story/FIX-1"])
        self.assertEqual(found[COPIES], [f"{(outside / 'clean').resolve()} (done-lane)"])

    def grow(self, rel: str, mb: int):
        path = self.write(rel)
        os.truncate(path, mb * 1_000_000)        # sparse: no disk used
        return path

    def test_growth_over_200_mb_names_the_folder_that_grew_once(self):
        self.write("StockAgent/core/app.py", "from core import used\n# analysis_data/big\n")
        self.commit(self.repo)
        big = self.grow("StockAgent/analysis_data/big/blob", 199)
        self.assertEqual(self.found()[GROWN], [])
        os.truncate(big, 250_000_000)
        self.run_check()
        [listed] = (self.ap / "tidy").iterdir()
        self.assertIn("StockAgent/analysis_data/: 0 MB then, 250 MB now", listed.read_text())
        self.assertNotIn("- ./", listed.read_text())
        self.assertNotIn("- StockAgent/:", listed.read_text())
        os.truncate(big, 300_000_000)
        self.assertEqual(self.run_check(26)[1], "nothing new since the review")

    def test_a_folder_that_shrank_is_measured_from_there(self):
        self.write("StockAgent/core/app.py", "from core import used\n# analysis_data/big\n")
        self.commit(self.repo)
        self.known["size_mb"]["StockAgent/analysis_data"] = 500
        self.save_known()
        big = self.grow("StockAgent/analysis_data/big/blob", 10)
        self.run_check()
        os.truncate(big, 260_000_000)
        self.assertIn("1 new", self.run_check(26)[1])

    # ---- what the Opus check found
    def lock(self, rel: str) -> Path:
        path = self.root / rel
        path.mkdir(parents=True, exist_ok=True)
        os.chmod(path, 0)
        self.addCleanup(os.chmod, path, 0o700)
        if os.access(path, os.R_OK):
            self.skipTest("this user reads every folder")
        return path

    def listed(self) -> str:
        return "".join(p.read_text() for p in sorted((self.ap / "tidy").iterdir()))

    def test_an_unreadable_folder_of_tracked_files_is_reported_not_a_crash(self):
        self.lock("StockAgent/core")
        rc, _ = self.run_check()
        self.assertEqual(rc, 0)
        self.assertIn("cannot read StockAgent/core", self.listed())

    def test_a_common_folder_name_written_elsewhere_does_not_hide_a_new_one(self):
        self.write("StockAgent/docs/planning/note.md", "empty/old, backup/restore and `loose/` were looked at\n")
        for name in ("old", "backup", "loose"):
            self.write(f"StockAgent/analysis_data/{name}/x")
        self.commit(self.repo)
        self.assertEqual(self.found()[TOP], ["StockAgent/analysis_data/backup/", "StockAgent/analysis_data/old/"])

    def test_a_kept_top_level_entry_is_not_named(self):
        self.write("stray.txt")
        self.known["kept_at_step3"] = {"stray.txt": "kept"}
        self.assertEqual(self.found()[TOP], [])

    def test_a_folder_that_goes_away_during_the_walk_is_not_unreadable(self):
        real = os.walk
        self.addCleanup(setattr, self.m.os, "walk", real)

        def walk(top, onerror=None):
            onerror(FileNotFoundError(2, "gone", str(self.root / "StockAgent/analysis_data/test_checkout_x")))
            return real(top, onerror=onerror)

        self.m.os.walk = walk
        errors: list = []
        _, broken = self.m.sizes(self.root, ["."], {}, errors)
        self.assertEqual((errors, broken), ([], set()))

    def test_growth_is_still_named_beside_an_unreadable_folder(self):
        self.write("StockAgent/core/app.py", "from core import used\n# analysis_data/big analysis_data/locked\n")
        self.commit(self.repo)
        self.lock("StockAgent/analysis_data/locked")
        self.grow("StockAgent/analysis_data/big/blob", 300)
        self.run_check()
        self.assertIn("StockAgent/analysis_data/: 0 MB then, 300 MB now", self.listed())

    def test_a_folder_that_may_grow_freely_is_left_out_of_every_size(self):
        self.write("StockAgent/core/app.py", "from core import used\n# analysis_data/logs\n")
        self.commit(self.repo)
        self.known["grows_freely"] = {"StockAgent/analysis_data/logs": "kept on purpose"}
        self.save_known()
        self.grow("StockAgent/analysis_data/logs/blob", 900)
        self.assertEqual(self.found()[GROWN], [])

    def test_a_folder_of_kept_tests_does_not_keep_every_new_file_beside_them(self):
        self.write("StockAgent/tests/test_kept.py", "")
        self.write("StockAgent/tests/lonely.py", "")
        self.known["unnamed_but_kept"].append("tests/test_kept.py")
        self.commit(self.repo)
        self.assertEqual(self.found()[FILES], ["StockAgent/tests/lonely.py"])

    def test_a_scheduled_run_that_cannot_report_says_the_same_line_and_writes_nothing(self):
        self.write("stray.txt")
        self.write("autopilot/INBOX.md", "# Owner's inbox\n\n## New \n")
        first = self.m.run(self.at(2027, 1, 3, 18, 30))
        self.assertEqual(first, self.m.run(self.at(2027, 1, 3, 19, 0)))
        self.assertEqual(first[0], 1)
        self.assertIn("## New", first[1])
        self.assertFalse((self.ap / "tidy").exists())
        self.assertFalse((self.ap / "autopilot.log").exists(), "the scheduler says it, once")
        self.assertTrue(self.m.due(self.at(2027, 1, 3, 19, 0)))

    def test_no_inbox_line_when_what_was_named_cannot_be_saved(self):
        self.write("stray.txt")
        (self.ap / "flags/tidy.tmp").mkdir(parents=True)
        rc, said = self.run_check()
        self.assertEqual(rc, 1)
        self.assertIn("cannot be written", said)
        self.assertEqual(self.inbox_lines(), [])

    def test_a_list_that_cannot_be_written_says_the_same_line_each_time(self):
        self.write("stray.txt")
        self.write("autopilot/tidy", "a file where the folder should be")
        first = self.m.run(self.at(2027, 1, 3, 18, 30))
        self.assertEqual(first, self.m.run(self.at(2027, 1, 3, 19, 0)))
        self.assertEqual(first[0], 1)
        self.assertEqual(self.inbox_lines(), [])

    def test_two_runs_in_a_day_share_one_list_and_lose_nothing(self):
        self.write("first.txt")
        self.run_check()
        self.write("second.txt")
        self.m.run(self.at(2026, 12, 25, 17, 0))
        [listed] = (self.ap / "tidy").iterdir()
        self.assertIn("- first.txt\n", listed.read_text())
        self.assertIn("- second.txt\n", listed.read_text())

    def test_a_folder_not_read_whole_keeps_its_higher_baseline(self):
        self.write("StockAgent/core/app.py", "from core import used\n# analysis_data/big analysis_data/locked\n")
        self.commit(self.repo)
        self.known["size_mb"]["StockAgent"] = 2000
        self.save_known()
        self.lock("StockAgent/analysis_data/locked")
        self.grow("StockAgent/analysis_data/big/blob", 300)
        self.run_check()
        self.assertEqual(self.m.load(self.ap / "flags/tidy.json")["sizes"]["StockAgent"], 2000)

    def test_a_folder_kept_as_the_list_prints_it_is_not_named(self):
        self.write("scratch/x")
        self.known["kept_at_step3"] = {"scratch/": "kept"}
        self.assertEqual(self.found()[TOP], [])

    def test_a_name_in_the_other_repository_does_not_hide_a_folder(self):
        self.write("autopilot/README.md", "`autopilot.sh` starts it; see old/a.py\n")
        self.write("StockAgent/analysis_data/old/x")
        self.commit(self.ap)
        self.assertEqual(self.found()[TOP], ["StockAgent/analysis_data/old/"])

    def test_an_unreadable_folder_is_one_line_however_many_files_it_holds(self):
        self.write("StockAgent/core/more.py", "")
        self.commit(self.repo)
        self.lock("StockAgent/core")
        errors: list = []
        self.m.index(self.root, self.m.repo_files(self.root, errors), errors)
        self.assertEqual(sorted(set(errors)), ["cannot read StockAgent/core/ (PermissionError)"])

    # ---- how it runs
    def test_look_writes_nothing(self):
        self.write("stray.txt")
        rc, said = self.m.run(self.at(2026, 12, 25, 9, 0), look=True)
        self.assertEqual(rc, 0)
        self.assertIn("stray.txt", said)
        self.assertFalse((self.ap / "flags").exists())
        self.assertFalse((self.ap / "autopilot.log").exists())
        self.assertEqual(self.inbox_lines(), [])

    def test_without_the_known_file_it_checks_nothing_and_says_so(self):
        (self.root / "devops-product/docs/cleanup-known.json").unlink()
        rc, said = self.run_check()
        self.assertEqual(rc, 1)
        self.assertIn("missing or unreadable", said)

    def test_it_is_due_from_the_months_first_sunday_once_a_month(self):
        due = self.m.due
        self.assertFalse(due(self.at(2026, 12, 25, 19, 0)), "the review's own month")
        self.assertFalse(due(self.at(2027, 1, 2, 23, 0)))
        self.assertFalse(due(self.at(2027, 1, 3, 18, 29)))
        self.assertTrue(due(self.at(2027, 1, 3, 18, 30)))
        self.assertTrue(due(self.at(2027, 1, 20, 9, 0)), "a box that was off catches up")
        self.assertEqual(self.m.main(["--if-due"], self.at(2027, 1, 3, 18, 30)), 0)
        self.assertFalse(due(self.at(2027, 1, 20, 9, 0)))
        self.assertTrue(due(self.at(2027, 2, 7, 18, 30)))
        self.assertEqual(self.m.main(["--if-due"], self.at(2027, 1, 4, 9, 0)), 0)
        self.assertEqual((self.ap / "autopilot.log").read_text().count("\n"), 1, "not due: nothing is done")

    def test_a_run_by_hand_does_not_use_up_the_months_run(self):
        self.m.main([], self.at(2027, 1, 3, 9, 0))
        self.assertTrue(self.m.due(self.at(2027, 1, 3, 18, 30)))


class Scheduler(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="tidy-evening-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.m = load("evening")
        self.m.AP, self.m.LOG = self.tmp, self.tmp / "autopilot.log"
        self.calls, self.answer = [], (0, "")
        self.m.command = lambda args, limit_s, cwd=None: (self.calls.append(args), self.answer)[1]

    def test_the_loop_asks_the_check_whether_it_is_due(self):
        class Stop(BaseException):
            pass

        def stop(_):
            raise Stop

        self.m.collect_log = self.m.tidy_grants = lambda said: ""
        self.m.tick = lambda: None
        real = self.m.time.sleep
        self.m.time.sleep = stop
        self.addCleanup(setattr, self.m.time, "sleep", real)
        with self.assertRaises(Stop):
            self.m.main([])
        self.assertEqual([c[-2:] for c in self.calls],
                         [[str(self.tmp / "tidy.py"), "--if-due"], [str(self.tmp / "fuzz.py"), "--if-due"],
                          [str(self.tmp / "goals.py"), "--if-due"],
                          [str(self.tmp / "sweep_tmp.py"), "--if-due"]])

    def test_a_failed_check_is_logged_once(self):
        self.answer = (1, "not checked: no file")
        said = self.m.sunday_checks({})
        self.assertEqual(self.m.sunday_checks(said), said)
        self.assertEqual((self.tmp / "autopilot.log").read_text().count("not checked"), len(self.m.SUNDAY), "each once")


if __name__ == "__main__":
    unittest.main()
