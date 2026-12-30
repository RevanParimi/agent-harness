"""check_notes.py through the real pre-commit hook: a note over its limit is not committed (30 Dec 2026)."""
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
EVIDENCE = "docs/planning/PI-1/evidence"
RESUME = "LIMIT_BYTES = 2 * 1024\n"
HANDOFF = ("from pathlib import Path\nROOT = Path(__file__).resolve().parents[2]\n"
           "HANDOFF = ROOT / 'docs/planning/PI-1/HANDOFF.md'\nLIMIT_BYTES = 100\n"
           "def section_bytes(text):\n    return len(text.split('\\n# ')[0].encode('utf-8'))\n")


class Notes(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix="harness-notes-")
        self.addCleanup(self.tmp.cleanup)
        ap, self.repo = Path(self.tmp.name) / "ap", Path(self.tmp.name) / "repo"
        ap.mkdir()
        for name in ("scan_secrets.py", "check_notes.py"):
            shutil.copy(HERE / name, ap)
        shutil.copytree(HERE / "githooks", ap / "githooks")
        (ap / "secret-scan-ignore.txt").write_text("# none\n")
        self.repo.mkdir()
        for args in (["init", "-q"], ["config", "user.name", "t"], ["config", "user.email", "t@t"],
                     ["config", "core.hooksPath", str(ap / "githooks")]):
            subprocess.run(["git", "-C", str(self.repo), *args], check=True)
        self.write("scripts/ci/check_resume.py", RESUME)
        self.write("scripts/ci/check_handoff_size.py", HANDOFF)
        self.assertEqual(self.commit().returncode, 0)

    def write(self, name, text):
        path = self.repo / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def commit(self, *args):
        if not args:
            subprocess.run(["git", "-C", str(self.repo), "add", "-A"], check=True)
        return subprocess.run(["git", "-C", str(self.repo), "commit", "-qm", "c", *args], capture_output=True, text=True)

    def count(self):
        return int(subprocess.run(["git", "-C", str(self.repo), "rev-list", "--count", "HEAD"], capture_output=True, text=True).stdout)

    def test_a_note_over_the_limit_is_refused_and_named_and_one_at_the_limit_goes_in(self):
        self.write(f"{EVIDENCE}/X-1-resume.md", "x" * 2056)           # today's case, to the byte
        r = self.commit()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("X-1-resume.md is 2,056 bytes, over 2,048: take out 8 or more", r.stderr)
        self.assertEqual(self.count(), 1)
        self.write(f"{EVIDENCE}/X-1-resume.md", "x" * 2048)
        self.assertEqual(self.commit().returncode, 0)

    def test_bytes_count_not_characters(self):
        self.write(f"{EVIDENCE}/X-1-resume.md", "₹" * 700)
        self.assertNotEqual(self.commit().returncode, 0)

    def test_what_is_staged_counts_not_the_file_in_the_folder(self):
        self.write(f"{EVIDENCE}/X-1-resume.md", "x" * 3000)
        subprocess.run(["git", "-C", str(self.repo), "add", "-A"], check=True)
        self.write(f"{EVIDENCE}/X-1-resume.md", "short")
        self.assertNotEqual(self.commit("--allow-empty").returncode, 0)

    def test_an_old_long_note_holds_no_other_commit_and_can_be_deleted(self):
        self.write(f"{EVIDENCE}/X-1-resume.md", "x" * 3000)
        subprocess.run(["git", "-C", str(self.repo), "add", "-A"], check=True)
        self.assertEqual(self.commit("--no-verify").returncode, 0)
        self.write("a.py", "x = 1\n")
        self.assertEqual(self.commit().returncode, 0)
        (self.repo / EVIDENCE / "X-1-resume.md").unlink()
        self.assertEqual(self.commit().returncode, 0)

    def test_the_handoffs_current_section_counts_and_its_history_does_not(self):
        self.write("docs/planning/PI-1/HANDOFF.md", "# Now\n" + "x" * 50 + "\n# Before\n" + "y" * 500)
        self.assertEqual(self.commit().returncode, 0)
        self.write("docs/planning/PI-1/HANDOFF.md", "# Now\n" + "x" * 150)
        r = self.commit()
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("HANDOFF.md: its current section is 156 bytes, over 100", r.stderr)

    def test_a_product_without_the_checks_and_a_check_that_cannot_be_read_hold_nothing(self):
        self.write("scripts/ci/check_resume.py", "raise RuntimeError('broken')\n")
        self.write(f"{EVIDENCE}/X-1-resume.md", "x" * 3000)
        r = self.commit()
        self.assertEqual(r.returncode, 0)
        self.assertIn("could not run", r.stderr)
        for name in ("check_resume.py", "check_handoff_size.py"):
            (self.repo / "scripts/ci" / name).unlink()
        self.write(f"{EVIDENCE}/X-2-resume.md", "x" * 3000)
        self.assertEqual(self.commit().returncode, 0)


if __name__ == "__main__":
    unittest.main()
