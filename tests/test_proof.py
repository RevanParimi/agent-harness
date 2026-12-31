"""No fix without a test that proves it (owner, 10 Dec 2026). A throwaway repository."""
from __future__ import annotations

import contextlib
import importlib.util
import io
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_box_events import Sandbox

SRC = Path(__file__).resolve().parents[1] / "proof.py"
BUG, GOOD = "def double(x):\n    return x + 2\n", "def double(x):\n    return x * 2\n"
HEAD = "import sys; sys.path.insert(0, '.')\nfrom core.calc import double\n"
CATCHES = HEAD + "def test_double():\n    assert double(5) == 10\n"
BLIND = HEAD + "def test_double():\n    assert double(2) == 4\n"


class Repo(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="proof-test-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        spec = importlib.util.spec_from_file_location("proof_under_test", SRC)
        self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)
        self.repo = self.m.REPO = self.root / "repo"
        self.m.PROOFS, self.m.INBOX = self.root / "proofs", self.root / "INBOX.md"
        self.m.INBOX.write_text("# Inbox\n\n## New\n\n- the owner's line\n\n## Taken\n")
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        python = self.repo / ".stockai/bin/python"
        python.parent.mkdir(parents=True)
        python.write_text(f'#!/bin/sh\nexec /home/coder/project/StockAgent/.stockai/bin/python "$@"\n')
        python.chmod(0o755)
        self.commit("base", {"core/calc.py": BUG, ".gitignore": ".stockai/\n"})
        self.git("tag", "base")

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                       check=True, capture_output=True)

    def commit(self, subject, files):
        for name, text in files.items():
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        self.git("add", "-A")
        self.git("commit", "-q", "--allow-empty", "-m", subject)

    def head(self):
        return subprocess.run(["git", "-C", str(self.repo), "rev-parse", "HEAD"], capture_output=True, text=True).stdout[:9]

    def check(self, *args):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            rc = self.m.main(["base..HEAD", *args])
        return rc, out.getvalue()


class Proof(Repo):
    def test_a_test_that_fails_without_the_fix_proves_it_and_is_not_run_twice(self):
        self.commit("FIX-1: double doubles", {"core/calc.py": GOOD, "tests/test_calc.py": CATCHES})
        rc, said = self.check()
        self.assertEqual(rc, 0, said)
        self.assertIn("proven  FIX-1: fails without the fix", said)
        self.m.run_tests = lambda *a: self.fail("an unchanged fix is not run again")
        self.commit("docs", {"docs/x.md": "x"})
        self.assertIn("[kept]", self.check()[1])
        trees = subprocess.run(["git", "-C", str(self.repo), "worktree", "list"], capture_output=True, text=True).stdout
        self.assertEqual(len(trees.splitlines()), 1, "no scratch worktree left")

    def test_a_fix_without_a_test_is_held_and_asks_the_next_phase_once(self):
        self.commit("fix: FIX-2 double", {"core/calc.py": GOOD})
        for _ in range(2):
            rc, said = self.check("--inbox")
            self.assertEqual(rc, 7)
            self.assertIn("no test", said)
        new = self.m.INBOX.read_text().split("## Taken")[0]
        self.assertEqual(new.count("FIX-2 is not proven"), 1)
        self.assertIn("the owner's line", new)

    def test_a_test_that_passes_either_way_proves_nothing(self):
        self.commit("FIX-3: double", {"core/calc.py": GOOD, "tests/test_calc.py": BLIND})
        rc, said = self.check()
        self.assertEqual(rc, 7)
        self.assertIn("do not catch the bug", said)

    def test_a_test_that_fails_with_the_fix_is_no_proof(self):
        self.commit("FIX-4: double", {"core/calc.py": BUG + "# tried\n", "tests/test_calc.py": CATCHES})
        rc, said = self.check()
        self.assertEqual(rc, 7)
        self.assertIn("do not pass with the fix", said)

    def test_a_test_added_in_a_later_commit_of_the_same_fix_counts(self):
        self.commit("FIX-5: double", {"core/calc.py": GOOD})
        self.commit("PR-9: a note", {"docs/note.md": "x"})
        self.commit("FIX-5: the test it lacked", {"tests/test_calc.py": CATCHES})
        self.assertEqual(self.check()[0], 0)

    def test_records_and_other_work_are_not_fixes(self):
        self.commit("FIX-6 done: records", {"docs/x.md": "x"})
        self.commit("PR-7: a feature, which routes what it found as FIX-8", {"core/new.py": "x = 1\n"})
        rc, said = self.check()
        self.assertNotIn("NOT PROVEN  FIX-", said)
        self.assertIn("NOT PROVEN  PR-7", said, "the feature is a story change, not a fix of FIX-8")

    def test_a_check_that_cannot_look_does_not_open_the_gate(self):
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(self.m.main(["nowhere..HEAD"]), 7)


class Stories(Repo):
    """HARNESS-6: a feature needs a test as a fix does; what does not, is named and printed."""

    def test_a_feature_without_a_test_is_held_and_asks_once(self):
        self.commit("PR-7: double doubles", {"core/calc.py": GOOD})
        for _ in range(2):
            rc, said = self.check("--inbox")
            self.assertEqual(rc, 7, said)
            self.assertIn("NOT PROVEN  PR-7: it changes 1 product file(s) and no test", said)
        new = self.m.INBOX.read_text().split("## Taken")[0]
        self.assertEqual(new.count("PR-7 is not proven"), 1)
        self.assertIn("Proof-exempt: refactor", new)

    def test_a_feature_with_a_test_that_fails_without_it_passes(self):
        self.commit("feat: PORT-UI-4, double", {"core/calc.py": GOOD, "tests/test_calc.py": CATCHES})
        rc, said = self.check()
        self.assertEqual(rc, 0, said)
        self.assertIn("proven  PORT-UI-4: fails without the change", said)

    def test_a_feature_with_a_blind_test_is_held(self):
        self.commit("PR-7: double", {"core/calc.py": GOOD, "tests/test_calc.py": BLIND})
        rc, said = self.check()
        self.assertEqual(rc, 7)
        self.assertIn("do not catch the change", said)

    def test_the_parts_of_one_story_are_proven_together(self):
        self.commit("WIP SA-9: part one", {"core/calc.py": GOOD})
        self.commit("SA-9 part two: its test", {"tests/test_calc.py": CATCHES})
        rc, said = self.check()
        self.assertEqual(rc, 0, said)
        self.assertEqual(said.count("proven  SA-9"), 1)

    def test_a_commit_that_names_no_story_is_held_under_its_own_hash(self):
        self.commit("make double double", {"config.yaml": "a: 1\n"})
        rc, said = self.check()
        self.assertEqual(rc, 7, said)
        self.assertIn(f"NOT PROVEN  {self.head()}", said)

    def test_documents_records_and_the_map_need_no_test(self):
        self.commit("PR-7 done: records", {"docs/x.md": "x", "src/frontend/UI_SPEC.md": "x",
                                           "config/milestones.yaml": "a: 1\n", "config/expiries.yaml": "a: 1\n",
                                           "config/decision_changes.yaml": "a: 1\n",
                                           "scripts/ci/broad_except_baseline.txt": "x\n",
                                           "tools/architecture_map/model/curated/a.yaml": "a: 1\n"})
        rc, said = self.check()
        self.assertEqual(rc, 0, said)
        self.assertNotIn("PR-7", said)

    def test_the_served_screens_and_the_settings_are_product(self):
        self.commit("PR-7: a screen", {"src/frontend/prototypes/index.html": "<p>"})
        self.commit("PR-8: a lens", {"config/lenses/a.yaml": "a: 1\n"})
        said = self.check()[1]
        self.assertIn("NOT PROVEN  PR-7", said)
        self.assertIn("NOT PROVEN  PR-8", said)

    def test_a_change_of_comments_and_layout_only_needs_no_test(self):
        self.commit("PR-7 review: say what it does", {"core/calc.py": "# twice\ndef double(x):\n    return (x + 2)\n"})
        rc, said = self.check()
        self.assertEqual(rc, 0, said)
        self.assertNotIn("PR-7", said)

    def test_a_refactor_with_a_reason_is_let_through_and_printed(self):
        self.commit("PR-7: rename\n\nProof-exempt: refactor, the name only, same result",
                    {"core/calc.py": "def double(n):\n    return n + 2\n"})
        rc, said = self.check()
        self.assertEqual(rc, 0, said)
        self.assertIn(f"EXEMPT  PR-7: {self.head()} refactor: the name only, same result", said)

    def test_a_refactor_committed_without_the_line_can_be_named_later(self):
        self.commit("PR-7: rename", {"core/calc.py": "def double(n):\n    return n + 2\n"})
        sha = self.head()
        self.git("commit", "-q", "--allow-empty", "-m", f"PR-7: why no test\n\nProof-exempt: refactor {sha}, the name only, same result")
        rc, said = self.check()
        self.assertEqual(rc, 0, said)
        self.assertIn(f"EXEMPT  PR-7: {sha} refactor", said)

    def test_no_reason_or_another_kind_exempts_nothing(self):
        self.commit("PR-7: x\n\nProof-exempt: refactor", {"core/calc.py": GOOD})
        self.commit("PR-8: x\n\nProof-exempt: trivial, it is a very small change", {"core/b.py": "x = 1\n"})
        rc, said = self.check()
        self.assertEqual(rc, 7)
        self.assertIn("NOT PROVEN  PR-7", said)
        self.assertIn("NOT PROVEN  PR-8", said)

    def test_an_exemption_never_covers_a_setting(self):
        self.commit("PR-7: tidy\n\nProof-exempt: refactor, moved the key only", {"config.yaml": "a: 2\n"})
        rc, said = self.check()
        self.assertEqual(rc, 7, said)
        self.assertIn("NOT PROVEN  PR-7", said)

    def test_one_exemption_does_not_cover_the_story_beside_it(self):
        self.commit("PR-7: tidy\n\nProof-exempt: refactor, moved a helper only", {"core/helper.py": "x = 1\n"})
        self.commit("PR-7: double", {"core/calc.py": GOOD})
        rc, said = self.check()
        self.assertEqual(rc, 7, said)
        self.assertIn("NOT PROVEN  PR-7: it changes 1 product file(s) and no test", said)

    def test_a_fix_cannot_be_exempted(self):
        self.commit("FIX-2: double\n\nProof-exempt: refactor, the name only, same result", {"core/calc.py": GOOD})
        rc, said = self.check()
        self.assertEqual(rc, 7, said)
        self.assertNotIn("EXEMPT", said)


    # ---- the Opus check of 23 Dec

    def rename(self, subject="PR-7: move"):
        return self.commit(subject + "\n\nProof-exempt: refactor, moved to another module only",
                           {"core/new.py": "def double(x):\n    return x + 2\n", "core/calc.py": "from core.new import double\n"})

    def test_a_later_records_commit_on_main_does_not_take_the_code_away(self):
        self.git("checkout", "-q", "-b", "story")
        self.commit("PR-7: double", {"core/calc.py": GOOD, "tests/test_calc.py": CATCHES})
        self.git("checkout", "-q", "main")
        self.commit("PR-7: waiting for review", {"docs/x.md": "x"})
        self.git("merge", "-q", "--no-ff", "story", "-m", "merge")
        rc, said = self.check()
        self.assertEqual(rc, 0, said)
        self.assertIn("proven  PR-7", said)

    def test_the_maps_own_tests_prove_no_change_of_code(self):
        guard = "from pathlib import Path\ndef test_map():\n    assert Path('docs/architecture-map/model.json').read_text() in Path('core/calc.py').read_text()\n"
        self.commit("PR-7: double", {"core/calc.py": GOOD + "# v2\n", "docs/architecture-map/model.json": "v2",
                                     "tests/unit/architecture_map/test_guard.py": guard})
        rc, said = self.check()
        self.assertEqual(rc, 7, said)
        self.assertIn("no test", said)

    def test_a_register_goes_back_with_the_code_so_its_guard_proves_nothing(self):
        guard = ("from pathlib import Path\ndef test_reg():\n    reg = Path('config/milestones.yaml')\n"
                 "    assert not reg.exists() or reg.read_text().strip() in Path('core/calc.py').read_text()\n")
        self.commit("PR-7: double", {"core/calc.py": GOOD + "# w9\n", "config/milestones.yaml": "w9\n",
                                     "tests/test_reg.py": guard})
        rc, said = self.check()
        self.assertEqual(rc, 7, said)
        self.assertIn("do not catch the change", said)

    def test_an_exempt_move_does_not_turn_a_blind_test_into_proof(self):
        self.rename()
        self.commit("PR-7: double", {"core/new.py": "def double(x):\n    return x * 2\n", "tests/test_calc.py": BLIND})
        rc, said = self.check()
        self.assertEqual(rc, 7, said)
        self.assertIn("do not catch the change", said)

    def test_a_commit_led_by_the_hash_joins_the_commit_that_named_no_story(self):
        for subject in ("make double double", "fix: double"):
            with self.subTest(subject):
                self.git("reset", "-q", "--hard", "base")
                self.commit(subject, {"core/calc.py": GOOD})
                self.commit(f"{self.head()}: its test", {"tests/test_calc.py": CATCHES})
                rc, said = self.check()
                self.assertEqual(rc, 0, said)

    def test_a_capital_prefix_and_a_lettered_story_keep_their_id(self):
        self.commit("Records: PR-7 and more", {"core/calc.py": GOOD})
        self.commit("HARNESS-2b: double", {"core/b.py": "x = 1\n"})
        said = self.check()[1]
        self.assertIn("NOT PROVEN  PR-7", said)
        self.assertIn("NOT PROVEN  HARNESS-2b", said)

    def test_a_revert_is_a_change_like_any_other(self):
        self.commit("FIX-9: double", {"core/calc.py": GOOD, "tests/test_calc.py": CATCHES})
        self.git("tag", "-f", "base")
        sha = self.head()
        self.git("revert", "--no-edit", "HEAD")
        rc, said = self.check()
        self.assertEqual(rc, 7, said)
        self.git("reset", "-q", "--hard", "base")
        self.commit(f"FIX-9: put the right rule back\n\nThis reverts commit {sha}.", {"core/calc.py": BUG})
        self.assertIn("NOT PROVEN  FIX-9", self.check()[1])

    def test_the_browser_map_tests_and_a_register_reader_prove_no_change_of_code(self):
        lists = "import {test} from 'node:test';\nimport assert from 'node:assert';\nimport fs from 'node:fs';\ntest('lists', () => assert.equal(fs.readFileSync('docs/architecture-map/model.json','utf8'), 'v2'));\n"
        self.commit("PR-7: double", {"core/calc.py": GOOD, "docs/architecture-map/model.json": "v2",
                                     "tests/frontend/architecture_map_logic.test.mjs": lists})
        self.assertIn("NOT PROVEN  PR-7: it changes 1 product file(s) and no test", self.check()[1])
        self.git("reset", "-q", "--hard", "base")
        reads = "from pathlib import Path\ndef test_listed():\n    assert Path('config/milestones.yaml').read_text() == 'w9\\n'\n"
        self.commit("PR-8: double", {"core/calc.py": GOOD, "config/milestones.yaml": "w9\n", "tests/test_reg.py": reads})
        rc, said = self.check()
        self.assertEqual(rc, 7, said)
        self.assertIn("do not catch the change", said)

    def test_an_exempt_commit_elsewhere_does_not_hold_a_story_with_a_new_module(self):
        self.commit("PR-7: drop a helper\n\nProof-exempt: refactor, a dead helper removed", {"core/dead.py": "x = 1\n"})
        test = "import sys; sys.path.insert(0, '.')\nfrom core.triple import triple\ndef test_t():\n    assert triple(2) == 6\n"
        self.commit("PR-7: triple", {"core/triple.py": "def triple(x):\n    return x * 3\n", "tests/test_triple.py": test})
        rc, said = self.check()
        self.assertEqual(rc, 0, said)

    def test_an_exempt_rename_after_a_blind_change_does_not_prove_it(self):
        use = "from core.calc import {0}\ndef run(x):\n    return {0}(x)\n"
        self.commit("PR-6: base of the use", {"core/use.py": use.format("double")})
        self.git("tag", "-f", "base")
        self.commit("PR-7: double", {"core/calc.py": GOOD})
        self.commit("PR-7: rename\n\nProof-exempt: refactor, the name only, same result",
                    {"core/calc.py": GOOD.replace("double", "twice"), "core/use.py": use.format("twice"),
                     "tests/test_calc.py": "import sys; sys.path.insert(0, '.')\nfrom core.use import run\ndef test_run():\n    assert run(2) == 4\n"})
        rc, said = self.check()
        self.assertEqual(rc, 7, said)
        self.assertIn("fail to load", said)

    def test_yaml_comments_and_a_change_taken_back_need_no_test(self):
        self.commit("PR-6: base of the setting", {"config.yaml": "a: 1\n"})
        self.git("tag", "-f", "base")
        self.commit("PR-7 review: say why", {"config.yaml": "# why\na: 1\n"})
        self.commit("PR-8: try", {"core/calc.py": GOOD})
        self.commit("PR-8: take it back", {"core/calc.py": BUG})
        rc, said = self.check()
        self.assertEqual(rc, 0, said)
        self.assertNotIn("PR-", said.split("proof:")[0])
        self.commit("PR-9: a value", {"config.yaml": "# why\na: true\n"})
        self.assertIn("NOT PROVEN  PR-9", self.check()[1])

    def test_a_hash_written_another_way_exempts_nothing_and_says_so(self):
        for form in ("refactor `3f9a1c2b4`, a rename", "refactor of 3f9a1c2b4, only a rename",
                     "refactor (3f9a1c2b4) was only a rename", "refactor commit 1234567: only a rename here"):
            with self.subTest(form):
                self.git("reset", "-q", "--hard", "base")
                self.commit(f"PR-8: a feature\n\nProof-exempt: {form}", {"core/calc.py": GOOD})
                said = self.check()[1]
                self.assertIn("NOT PROVEN  PR-8", said)
                self.assertNotIn("EXEMPT", said)
                self.assertIn("NOTE  ", said)
        self.git("reset", "-q", "--hard", "base")
        self.commit("PR-8: tidy\n\nProof-exempt: refactor, 1200 lines of dead code removed", {"core/b.py": "x = 1\n"})
        self.assertIn("EXEMPT  PR-8", self.check()[1])

    def test_a_mistyped_exemption_covers_no_other_commit(self):
        self.commit("PR-7: tidy", {"core/helper.py": "x = 1\n"})
        sha = self.head()
        self.commit(f"PR-8: a feature\n\nProof-exempt: refactor, 3f9a1c was only a rename", {"core/calc.py": GOOD})
        rc, said = self.check()
        self.assertIn("NOT PROVEN  PR-8", said)
        self.assertNotIn("EXEMPT", said)
        self.commit(f"PR-9: why\n\nProof-exempt: refactor, {sha} was only a rename", {"docs/x.md": "x"})
        said = self.check()[1]
        self.assertIn(f"EXEMPT  PR-7: {sha}", said)
        self.assertIn("NOT PROVEN  PR-8", said)

    def test_what_is_never_exempt_and_the_reason_it_takes(self):
        for n, name in enumerate(("Dockerfile", "requirements.txt", "requirements.lock", "config/a.yaml")):
            self.commit(f"PR-{n}: tidy\n\nProof-exempt: refactor, moved some lines only", {name: "x: 1\n"})
        self.commit("PR-9: tidy\n\nProof-exempt: refactor, names only in here", {"core/b.py": "x = 1\n"})
        self.commit("PR-10: tidy\n\nProof-exempt: refactor, names only here", {"core/c.py": "x = 1\n"})
        said = self.check()[1]
        for n in (0, 1, 2, 3, 10):
            self.assertIn(f"NOT PROVEN  PR-{n}:", said)
        self.assertIn("EXEMPT  PR-9", said)

    def test_a_fix_answers_for_registers_and_documents_under_product_folders(self):
        self.commit("FIX-2: a date", {"config/milestones.yaml": "a: 1\n"})
        self.commit("FIX-3: words", {"src/frontend/UI_SPEC.md": "x"})
        said = self.check()[1]
        self.assertIn("NOT PROVEN  FIX-2", said)
        self.assertIn("NOT PROVEN  FIX-3", said)

    # ---- B-377: a records commit that names a fix held every push (26 Dec 2026)

    def test_records_that_close_a_watch_are_no_fix_whatever_fix_they_name(self):
        self.commit("Records: FIX-76 built with its checks passed; FIX-14-W1 passed", {"config/milestones.yaml": "a: 1\n", "docs/x.md": "x"})
        self.commit("records: FIX-69 closed, seen in production", {"config/expiries.yaml": "a: 1\n"})
        self.commit("docs: FIX-70 accepted by its fresh review; watch FIX-70-W1", {"config/decision_changes.yaml": "a: 1\n"})
        rc, said = self.check()
        self.assertEqual(rc, 0, said)
        self.assertNotIn("NOT PROVEN", said)

    def test_the_word_records_lets_nothing_else_through(self):
        for n, name in enumerate(("core/calc.py", "config.yaml", "config/a.yaml", "scripts/ci/broad_except_baseline.txt",
                                  "tools/a.py", "requirements.txt", "src/frontend/UI_SPEC.md", "config/milestones.yaml.py")):
            self.commit(f"Records: FIX-{n} built; its watch", {name: "x: 1\n", "config/milestones.yaml": f"a: {n}\n"})
        self.commit("FIX-20: records of a date", {"config/milestones.yaml": "b: 1\n"})
        self.commit("fix: records of FIX-21", {"config/milestones.yaml": "c: 1\n"})
        self.commit("Recordsets: FIX-22", {"config/milestones.yaml": "d: 1\n"})
        rc, said = self.check()
        self.assertEqual(rc, 7, said)
        for n in (*range(8), 20, 21, 22):
            self.assertIn(f"NOT PROVEN  FIX-{n}:", said)

    def test_records_do_not_cover_the_fix_they_name(self):
        self.commit("FIX-5: double", {"core/calc.py": GOOD})
        self.commit("Records: FIX-5 accepted; watch FIX-5-W1", {"config/milestones.yaml": "a: 1\n"})
        rc, said = self.check()
        self.assertEqual(rc, 7, said)
        self.assertIn("NOT PROVEN  FIX-5: it changes 1 product file(s) and no test", said)
        self.commit("Records: FIX-5 closed, with its test", {"config/milestones.yaml": "a: 2\n", "tests/test_calc.py": CATCHES})
        rc, said = self.check()
        self.assertEqual(rc, 0, said)
        self.assertIn("proven  FIX-5: fails without the fix", said)

    def test_a_register_the_records_changed_still_goes_back_with_the_fix(self):
        reads = "from pathlib import Path\ndef test_listed():\n    assert Path('config/milestones.yaml').read_text() == 'w9\\n'\n"
        self.commit("FIX-5: double", {"core/calc.py": GOOD})
        self.commit("Records: FIX-5 accepted; its watch", {"config/milestones.yaml": "w9\n", "tests/test_reg.py": reads})
        rc, said = self.check()
        self.assertEqual(rc, 7, said)
        self.assertIn("do not catch the bug", said)

    def test_each_story_gets_its_inbox_line_and_a_kept_proof_its_name(self):
        self.commit("PORT-UI-4: x", {"core/b.py": "x = 1\n"})
        self.commit("UI-4: y", {"core/c.py": "x = 1\n"})
        self.check("--inbox")
        new = self.m.INBOX.read_text().split("## Taken")[0]
        self.assertIn("**UI-4 is not proven", new)
        self.assertIn("**PORT-UI-4 is not proven", new)
        self.git("reset", "-q", "--hard", "base")
        self.commit("PR-7: double", {"core/calc.py": GOOD, "tests/test_calc.py": CATCHES})
        self.check()
        self.git("commit", "-q", "--amend", "-m", "PR-8: double")
        self.assertIn("proven  PR-8: ", self.check()[1])


class Gate(Sandbox):
    """The runner's push, with the check's answer stubbed: the real script decides, the gate obeys."""

    def push_with(self, code):
        self.make_repo()
        self.quiet_log()
        self.commit()
        (self.ap / "proof.py").write_text(f"import sys\nprint('args', *sys.argv[1:])\nsys.exit({code})\n")
        self.run_autopilot(max_phases=1)

    def test_an_unproven_fix_holds_the_push_before_the_suite_is_spent(self):
        self.push_with(7)
        self.assertEqual(self.unpushed(), 1, self.runner_log())
        self.assertFalse((self.scen / "suite.log").exists())
        head = subprocess.run(["git", "-C", str(self.repo), "rev-parse", "main"], capture_output=True, text=True).stdout.strip()
        self.assertIn(f"args --inbox origin/main..{head}\n", (self.ap / "last_suite.log").read_text())

    def test_proven_fixes_go_out(self):
        self.push_with(0)
        self.assertEqual(self.unpushed(), 0, self.runner_log())


if __name__ == "__main__":
    unittest.main()
