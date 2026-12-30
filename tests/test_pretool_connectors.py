"""A connector call that would wait for the owner's click is refused at once (owner, 30 Dec 2026)."""
import json
import os
import re
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
HOOK = HERE / "pretool_connectors.py"
REMOTE = "mcp__claude-code-remote__"


def run(tool, phase=False, raw=None):
    env = {k: v for k, v in os.environ.items() if k != "AUTOPILOT_RUN_ID"}
    if phase:
        env["AUTOPILOT_RUN_ID"] = "test"
    out = subprocess.run([sys.executable, "-I", str(HOOK)], env=env, capture_output=True, text=True, timeout=20,
                         input=raw if raw is not None else json.dumps({"tool_name": tool, "tool_input": {}}))
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)["hookSpecificOutput"]["permissionDecision"] if out.stdout.strip() else "allowed"


class Connectors(unittest.TestCase):
    def test_the_calls_that_waited_are_refused_in_a_chat_and_in_a_phase(self):
        for name in ("get_environment", "delete_trigger", "create_session", "create_trigger", "send_message",
                     "interrupt_session", "update_trigger"):
            for phase in (False, True):
                self.assertEqual(run(REMOTE + name, phase), "deny", name)

    def test_a_tool_nobody_has_seen_is_refused(self):
        self.assertEqual(run(REMOTE + "some_new_tool"), "deny")

    def test_the_reads_and_the_reminder_that_never_waited_pass(self):
        for name in ("list_events", "get_session", "list_sessions", "send_later"):
            self.assertEqual(run(REMOTE + name, True), "allowed", name)
        self.assertEqual(run(REMOTE + "archive_session"), "allowed")
        self.assertEqual(run(REMOTE + "archive_session", True), "deny")

    def test_the_owners_connectors_are_the_owners_chats_only(self):
        self.assertEqual(run("mcp__claude_ai_Railway__get-bill", phase=True), "deny")
        self.assertEqual(run("mcp__claude_ai_Railway__get-bill"), "allowed")

    def test_other_tools_and_a_broken_input_pass(self):
        for tool in ("Bash", "RemoteTrigger", "mcp__chrome-devtools__take_screenshot"):
            self.assertEqual(run(tool, True), "allowed", tool)
        self.assertEqual(run("", raw="not json"), "allowed")

    def test_every_phase_has_the_hook_and_its_matcher_covers_both_kinds(self):
        pre = json.loads((HERE / "settings.json").read_text())["hooks"]["PreToolUse"]
        wired = [h for h in pre if "pretool_connectors.py" in json.dumps(h)]
        self.assertEqual(len(wired), 1)
        for tool in (REMOTE + "get_environment", "mcp__claude_ai_Gmail__reply"):
            self.assertTrue(re.fullmatch(wired[0]["matcher"], tool), tool)
        self.assertFalse(re.fullmatch(wired[0]["matcher"], "Bash"))


if __name__ == "__main__":
    unittest.main()
