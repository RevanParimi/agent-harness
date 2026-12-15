"""HARNESS-17: the protocol and the handover message tell a phase about the resume file.

Run: python3 -B -m unittest discover -s /home/coder/project/autopilot/tests
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

import sys

AP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AP))

import context_budget  # noqa: E402


def bullet(text: str, key: str) -> str:
    """The protocol's top-level bullet holding `key`."""
    for block in re.split(r"\n(?=- )", text):
        if key in block:
            return block
    raise AssertionError(f"no bullet holds {key!r}")


class ProtocolResume(unittest.TestCase):
    def setUp(self):
        self.text = (AP / "protocol.md").read_text(encoding="utf-8")
        self.rule = " ".join(bullet(self.text, "The resume file").split())

    def test_a_building_phase_reads_the_file_first_and_opens_what_it_names(self):
        self.assertIn("evidence/<ID>-resume.md", self.rule)
        self.assertIn("reads it first", self.rule)
        self.assertIn("opens the files it names", self.rule)

    def test_a_fresh_review_does_not_use_it_as_its_source(self):
        self.assertIn("A fresh review does not use it as its source", self.rule)

    def test_the_file_is_written_replaced_within_2_kb_and_goes_with_the_done_story(self):
        for words in ("at most 2 KB", "replacing it, never adding", "exact next step",
                      "loses its file in the same commit", "check_resume.py"):
            self.assertIn(words, self.rule)

    def test_it_keeps_the_resuming_and_finishing_session_rules_and_the_reviewers_exception(self):
        for words in ("Resuming and finishing-session rules", "the uncommitted diff is read before adding to it",
                      "self-reviews the whole story diff", "leaves the builder's file alone",
                      "only when it ends with changes requested"):
            self.assertIn(words, self.rule)

    def test_the_placeholders_the_runner_fills_are_unchanged(self):
        for name in ("{RUN_ID}", "{N}", "{MAX}", "{MODEL}", "{EFFORT}", "{STATUS_FILE}"):
            self.assertIn(name, self.text)


class HandoverMessage(unittest.TestCase):
    def test_the_handover_message_asks_for_the_resume_file(self):
        msg = " ".join(context_budget.MESSAGE.split())
        self.assertIn("resume file", msg)
        self.assertIn("evidence/<ID>-resume.md", msg)
        self.assertIn("2 KB", msg)
        self.assertIn("a review cut off before its verdict writes its notes to the review receipt", msg)
        # the message is a format string; it must still format
        context_budget.MESSAGE.format(used=1, budget=2)


if __name__ == "__main__":
    unittest.main()
