"""HARNESS-7: a story id is read whole, so HARNESS-UI-1, PORT-UI-1 and UI-1 are three stories.

Run: python3 -B -m unittest discover -s /home/coder/project/autopilot/tests

The report is run as the owner runs it (--stories) on TOKEN-3's fake box: invented phase logs and a
throwaway repository holding one commit per story, each of a different size.
"""
from __future__ import annotations

import unittest

from test_token3 import Box, header, said

IDS = ("HARNESS-UI-1", "PORT-UI-1", "UI-1")


class WholeIds(Box):
    def test_three_ids_that_end_alike_are_three_stories_each_with_its_own_cost_and_size(self):
        self.state(HARNESS_UI_1="done", PORT_UI_1="done", UI_1="done")
        for files, story in enumerate(IDS, start=1):
            self.commit(f"{story}: its change", {f"core/{story}_{n}.py": "x\n" for n in range(files)})
        # one phase for HARNESS-UI-1, two for PORT-UI-1, three for UI-1, a reply of 1M re-read each
        for phases, story in enumerate(IDS, start=1):
            for n in range(phases):
                self.session(f"{story}-{n}", said(header(story, f"implement {n}")))
        found = self.lines()
        for count, story in enumerate(IDS, start=1):
            self.assertIn(story, found)
            self.assertIn(f"{story}: {count} phase", found[story])
            self.assertIn(f"re-read {count}.0M", found[story])
            self.assertIn(f"· {count} files · {count} lines", found[story])
            self.assertTrue(found[story].endswith("· accepted"), found[story])
        self.assertIn("accepted stories: 3 ", found["accepted stories"])


if __name__ == "__main__":
    unittest.main()
