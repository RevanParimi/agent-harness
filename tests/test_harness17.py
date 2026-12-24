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

    def test_the_protocol_points_to_the_rule_and_keeps_who_reads_it(self):
        """HARNESS-35: the rule is said once, in AGENTS.md (tested in StockAgent's test_resume_file_harness17.py)."""
        for words in ("a phase that builds reads `evidence/<ID>-resume.md` first",
                      "a fresh review does not use it as its source", 'AGENTS.md "continue" steps 3 and 5'):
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
