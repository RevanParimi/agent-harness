"""HARNESS-25: a routine request is answered by a script before any model is called (owner, 19 Dec 2026:
"with scripts before any model is called, at zero tokens").

Each test runs the hook as Claude Code does, the event on stdin, against a made harness folder: a stub
autopilot.sh that notes every call, and a product repository with its own push check. A blocked prompt
is one no model sees; no output at all is a prompt that goes on to the model.
"""
import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

AP = Path(__file__).resolve().parents[1]

STUB = """#!/usr/bin/env bash
echo "$*" >> "$(dirname "$0")/calls"
echo "RUNNING: runner p3"
echo "tmux: ${TMUX:-none} ${TMUX_PANE:-none}"
[ -e "$(dirname "$0")/broken" ] && exit 1
echo "--- harness log: 12 sessions; bench: 9 sessions in 2 runs, $4.20 (1 calls unpriced); 1 file(s) FAILED"
echo "--- log"
"""

CHECK = """import pathlib, sys
print("push window: closed, an invented job runs; opens at 20:10")
sys.exit(2 if pathlib.Path("broken").exists() else 1)
"""

TOML = """
[product]
name = "acme"
timezone = "Europe/London"
[paths]
workspace = "{work}"
state = "{harness}"
owner_log = "{work}/SESSION_LOG.md"
push_copy = "{root}/push/acme"
push_links = []
python = ".venv/bin/python"
[tracker]
file = "STATE.json"
[suite]
command = ["python3", "suite.py"]
log = ""
timeout_s = 60
[push]
check = ["python3", "window.py"]
docs_alone_from = "03:30"
hold_story = ""
"""


class Made(unittest.TestCase):
    def setUp(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.root = Path(held.name).resolve()
        self.work = self.root / "work"
        self.harness = self.work / "autopilot"
        self.repo = self.work / "product"
        self.home = self.root / "home"
        for folder in (self.harness, self.repo, self.home):
            folder.mkdir(parents=True)
        for name in ("answer.py", "config.py"):
            shutil.copy(AP / name, self.harness / name)
        stub = self.harness / "autopilot.sh"
        stub.write_text(STUB)
        stub.chmod(0o755)
        (self.repo / "window.py").write_text(CHECK)
        (self.repo / "harness.toml").write_text(TOML.format(work=self.work, harness=self.harness, root=self.root))
        for args in (("init", "-q", "-b", "main"), ("add", "."),
                     ("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "made")):
            subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True)
        self.env = {**os.environ, "AUTOPILOT_REPO": str(self.repo), "HOME": str(self.home)}

    def event(self, prompt, **fields):
        return json.dumps({"hook_event_name": "UserPromptSubmit", "cwd": str(self.repo), "prompt": prompt,
                           "transcript_path": str(self.root / "new-session.jsonl"), **fields})

    def ask(self, prompt, **fields):
        done = subprocess.run(["python3", "-I", str(self.harness / "answer.py")], input=self.event(prompt, **fields),
                              capture_output=True, text=True, env=self.env, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout) if done.stdout.strip() else None

    def calls(self):
        noted = self.harness / "calls"
        return noted.read_text().split() if noted.exists() else []


class Answered(Made):
    def test_autopilot_status_is_the_scripts_own_output_and_no_model_is_asked(self):
        said = self.ask("Autopilot  status?")
        self.assertEqual(said["decision"], "block")
        self.assertIn("RUNNING: runner p3", said["reason"])
        self.assertIn("no model was asked", said["reason"])
        self.assertNotIn("$4.20", said["reason"])            # dollar figures stay in the logs
        self.assertIn("--- harness log: 12 sessions; 1 file(s) FAILED", said["reason"])
        self.assertTrue(said["hookSpecificOutput"]["suppressOriginalPrompt"])
        self.assertEqual(self.calls(), ["status"])

    def test_the_chats_own_tmux_server_is_not_passed_to_the_script(self):
        self.env.update(TMUX="/tmp/tmux-1000/other,1,0", TMUX_PANE="%7")
        self.assertIn("tmux: none none", self.ask("autopilot status")["reason"])

    def test_the_push_window_is_what_the_products_own_check_says(self):
        for prompt in ("push window", "Is the push window open?"):
            said = self.ask(prompt)
            self.assertEqual(said["decision"], "block", prompt)
            self.assertIn("push window: closed, an invented job runs; opens at 20:10", said["reason"])
        self.assertEqual(self.calls(), [])

    def test_bare_status_is_answered_only_before_the_sessions_first_reply(self):
        self.assertEqual(self.ask("status")["decision"], "block")     # no transcript written yet
        transcript = self.root / "session.jsonl"
        transcript.write_text(json.dumps({"type": "user", "message": {"content": '"type":"assistant"'}}) + "\n")
        self.assertEqual(self.ask("status", transcript_path=str(transcript))["decision"], "block")
        with transcript.open("a") as out:
            out.write(json.dumps({"type": "assistant", "message": {"content": "working"}}) + "\n")
        self.assertIsNone(self.ask("status", transcript_path=str(transcript)))     # now it asks Claude
        self.assertIsNone(self.ask("status", transcript_path=None))                # unsure: the model
        self.assertIsNotNone(self.ask("autopilot status", transcript_path=str(transcript)))


class GoesToTheModel(Made):
    def test_anything_but_the_whole_request_runs_nothing(self):
        for prompt in ("what is the status of FIX-1", "autopilot status and then stop", "push\nwindow",
                       "start autopilot", "stop autopilot", "close my old sessions", "push the window",
                       "push window tonight please", ""):
            self.assertIsNone(self.ask(prompt), prompt)
        self.assertEqual(self.calls(), [])

    def test_a_chat_outside_the_workspace_and_a_subagent_are_left_alone(self):
        self.assertIsNone(self.ask("autopilot status", cwd=str(self.root)))
        self.assertIsNone(self.ask("autopilot status", cwd=str(self.work) + "-other"))
        self.assertIsNone(self.ask("autopilot status", agent_id="a1"))
        self.assertEqual(self.calls(), [])

    def test_a_picture_sent_with_the_words_is_not_lost(self):
        self.assertIsNone(self.ask("autopilot status", attachments=[{"type": "image"}]))
        self.assertEqual(self.calls(), [])

    def test_a_script_that_fails_leaves_the_request_to_the_model(self):
        (self.harness / "broken").touch()
        (self.repo / "broken").touch()
        self.assertIsNone(self.ask("autopilot status"))
        self.assertIsNone(self.ask("push window"))     # a line and then exit 2 is a fault, not "closed"


class SwitchedOnAndOff(Made):
    OWN = {"model": "sonnet", "hooks": {"UserPromptSubmit": [{"hooks": [{"type": "command", "command": "true"}]}],
                                        "Stop": [{"hooks": [{"type": "command", "command": "true"}]}]}}

    def setUp(self):
        super().setUp()
        self.files = [self.home / name / "settings.json" for name in (".claude", ".claude-b")]
        for path, data in zip(self.files, (self.OWN, {"model": "opus"})):
            path.parent.mkdir()
            path.write_text(json.dumps(data))
            path.chmod(0o600)

    def switch(self, word):
        return subprocess.run(["python3", "-I", str(self.harness / "answer.py"), word], capture_output=True,
                              text=True, env=self.env, timeout=60, check=True).stdout

    def installed(self, path):
        entries = json.loads(path.read_text())["hooks"]["UserPromptSubmit"]
        return [h["command"] for e in entries for h in e["hooks"] if "answer.py" in h["command"]]

    def run_installed(self, command, prompt):
        return subprocess.run(["sh", "-c", command], input=self.event(prompt), capture_output=True, text=True,
                              env=self.env, timeout=60)

    def test_on_adds_one_hook_to_each_config_folder_and_off_takes_only_it_away(self):
        self.switch("on")
        self.switch("on")
        for path in self.files:
            self.assertEqual(len(self.installed(path)), 1, path)
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        kept = json.loads(self.files[0].read_text())
        self.assertEqual(kept["model"], "sonnet")
        self.assertEqual(kept["hooks"]["Stop"], self.OWN["hooks"]["Stop"])
        self.assertIn(self.OWN["hooks"]["UserPromptSubmit"][0], kept["hooks"]["UserPromptSubmit"])
        self.assertEqual(self.switch("show").count(": on"), 2)
        self.switch("off")
        self.assertEqual(json.loads(self.files[0].read_text()), self.OWN)
        self.assertEqual(json.loads(self.files[1].read_text()), {"model": "opus"})
        self.assertEqual(self.switch("show").count(": off"), 2)

    def test_a_linked_settings_file_stays_a_link(self):
        self.files[1].unlink()
        self.files[1].symlink_to(self.files[0])
        for word in ("on", "off"):
            self.switch(word)
            self.assertTrue(self.files[1].is_symlink(), word)
        self.assertEqual(json.loads(self.files[1].read_text()), self.OWN)

    def test_off_keeps_anothers_hook_that_shares_our_entry(self):
        self.switch("on")
        data = json.loads(self.files[1].read_text())
        data["hooks"]["UserPromptSubmit"][0]["hooks"].append({"type": "command", "command": "true"})
        self.files[1].write_text(json.dumps(data))
        self.switch("off")
        left = json.loads(self.files[1].read_text())["hooks"]["UserPromptSubmit"]
        self.assertEqual(left, [{"hooks": [{"type": "command", "command": "true"}]}])

    def test_the_installed_command_answers_and_never_blocks_when_the_script_is_gone(self):
        self.switch("on")
        command = self.installed(self.files[1])[0]
        said = self.run_installed(command, "autopilot status")
        self.assertEqual(json.loads(said.stdout)["decision"], "block")
        (self.harness / "answer.py").unlink()      # python exits 2 for a missing file: that would block every prompt
        gone = self.run_installed(command, "fix the bug")
        self.assertEqual((gone.returncode, gone.stdout), (0, ""))


if __name__ == "__main__":
    unittest.main()
