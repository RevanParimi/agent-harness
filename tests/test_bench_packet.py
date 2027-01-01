"""bench_packet.py: the reviewer is shown what changed in the card's acceptance since the card was first
written (HARNESS-42)."""
import importlib.util
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("bench_packet_t", HERE / "bench_packet.py")
packet = importlib.util.module_from_spec(spec)
spec.loader.exec_module(packet)

CARD = "# X-1\n\n## Why\n\nbecause\n\n## Done when\n\n- every sale is counted\n\n## Care\n\nnone\n"


class Acceptance(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(prefix="harness-packet-")
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name)
        self.env = {**os.environ, "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
        self.git("init", "-q")
        (self.repo / "stories").mkdir()
        self.card = self.repo / "stories" / "X-1.md"

    def git(self, *args):
        subprocess.run(["git", "-C", str(self.repo), *args], env=self.env, check=True, capture_output=True)

    def commit(self, text):
        self.card.write_text(text, encoding="utf-8")
        self.git("add", "-A")
        self.git("commit", "-qm", "card")

    def test_a_weakened_acceptance_line_is_shown(self):
        self.commit(CARD)
        self.commit(CARD.replace("every sale", "most sales"))
        said = packet.acceptance_changes(str(self.card))
        self.assertIn("-- every sale is counted", said)
        self.assertIn("+- most sales is counted", said)

    def test_an_uncommitted_change_is_shown_too(self):
        self.commit(CARD)
        self.card.write_text(CARD.replace("every sale", "one sale"), encoding="utf-8")
        self.assertIn("+- one sale is counted", packet.acceptance_changes(str(self.card)))

    def test_a_change_outside_the_acceptance_is_not(self):
        self.commit(CARD)
        self.commit(CARD.replace("because", "a longer reason").replace("none", "some"))
        self.assertIn("unchanged since", packet.acceptance_changes(str(self.card)))

    def test_the_other_headings_cards_use_count(self):
        for heading in ("## Acceptance", "## Acceptance criteria", "## Acceptance criteria (revised)"):
            with self.subTest(heading):
                self.assertEqual(packet.acceptance(f"{heading}\n\n- a\n\n## Next\n\n- b\n"), [heading, "", "- a", ""])

    def test_a_card_git_does_not_know_and_one_without_a_section_are_said_so(self):
        self.card.write_text(CARD, encoding="utf-8")
        self.assertIn("not in git", packet.acceptance_changes(str(self.card)))
        self.commit("# X-1\n\n## Why\n\nbecause\n")
        self.assertIn("no acceptance section", packet.acceptance_changes(str(self.card)))

    def test_the_packet_carries_the_section(self):
        self.commit(CARD)
        self.commit(CARD.replace("every sale", "most sales"))
        out = self.repo.parent / f"{self.repo.name}.out"
        self.addCleanup(out.unlink, missing_ok=True)
        before = os.getcwd()
        os.chdir(self.repo)
        try:
            packet.main(["packet", "HEAD", str(self.card), str(out)])
        finally:
            os.chdir(before)
        text = out.read_text(encoding="utf-8")
        self.assertIn("# The card's acceptance since it was first written", text)
        self.assertIn("+- most sales is counted", text)


if __name__ == "__main__":
    unittest.main()
