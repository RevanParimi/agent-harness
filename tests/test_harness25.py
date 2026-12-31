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
echo "tmux: ${TMUX:-none} ${TMUX_PANE:-none}" > "$(dirname "$0")/tmux"
[ -e "$(dirname "$0")/broken" ] && exit 1
cat "$(dirname "$0")/said"
"""

# What `autopilot.sh status` printed on 24 Dec 2026, shortened: the owner's phone cut it after some 550 characters.
SAID = """RUNNING: runner p3
account: a (a = claude, b = claude-b)
--- push: from the runner's clean copy · last: 2026-12-24 06:08 IST, 3 commit(s) up to 00999d5; stayed behind: nothing
    now: 28 commit(s) on main wait · only in the checkout: branch story/FIX-1 (2 commit(s) not on main)
--- story suite: none running; last: passed on 93ff40c
--- Claude sessions on this box: 3
  Claude sign-in in ~/.claude:
    working · acme-0f · task not known · by hand, from the Claude app · last write 0 min ago
    waiting for a test run · Autopilot 3 · 1224-2225-p3 · sonnet · a · task FIX-1 · branch story/FIX-1 · the autopilot · last write 12 min ago
    idle · Harness UI 2 · 1224-214754-u2 · b · task CUS-3 · another track (ui) · last write 2 min ago
--- box
box memory now: anon 1,460 MB, file 3,128 MB
--- task guard: running; tasks 284 of 1000
--- expiries: nothing within 7 days · next: a sign-in ends in 11 days
--- harness log: 12 sessions; bench: 9 sessions in 2 runs, $4.20 (1 calls unpriced); collected 1 min ago
--- last phases
  1224-2225-p3: running · 32 calls · peak context 142K
  1224-2016-p2: DONE · 53 calls · peak context 240K
--- log
2026-12-24 21:05 IST  phase 2 ended: DONE
"""
APP_SHOWS = 540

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
        self.say(SAID)
        (self.repo / "window.py").write_text(CHECK)
        (self.repo / "harness.toml").write_text(TOML.format(work=self.work, harness=self.harness, root=self.root))
        for args in (("init", "-q", "-b", "main"), ("add", "."),
                     ("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "made")):
            subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True)
        self.env = {**os.environ, "AUTOPILOT_REPO": str(self.repo), "HOME": str(self.home)}

    def say(self, text):
        (self.harness / "said").write_text(text)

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
    def test_autopilot_status_is_a_few_short_lines_and_no_model_is_asked(self):
        said = self.ask("Autopilot  status?")
        self.assertEqual(said["decision"], "block")
        self.assertEqual(said["reason"].splitlines(), [
            "Autopilot is on phase 3 · account a",
            "Now: FIX-1, waiting for a test run (last write 12 min ago)",
            "Also: Harness UI 2, CUS-3, idle",
            "Last ended: phase 2, DONE",
            "Push: 28 commits wait, window opens 20:10",
            "Alerts: none",
            "",
            "(Answered by a script: no model was asked.)"])
        self.assertTrue(said["hookSpecificOutput"]["suppressOriginalPrompt"])
        self.assertEqual(self.calls(), ["status"])

    def test_what_needs_a_look_comes_second_and_the_answer_still_fits(self):
        self.say("CANNOT START OR PUSH: " + "x" * 300 + "\n" + SAID.replace(
            "task guard: running", "task guard: NOT RUNNING (autopilot.sh guard starts it)").replace(
            "nothing within 7 days", "a sign-in ends in 2 days").replace(
            "box memory now", "3 event(s) not seen: the autopilot starts nothing\nbox memory now"))
        said = self.ask("autopilot status")["reason"]
        self.assertLess(len("UserPromptSubmit operation blocked by hook: " + said), APP_SHOWS)
        lines = said.splitlines()
        self.assertTrue(lines[1].startswith("LOOK: CANNOT START OR PUSH"), said)
        self.assertEqual(lines[2], "LOOK: 3 event(s) not seen: the autopilot starts nothing")
        self.assertEqual(lines[3], "LOOK: 2 more on the status page")
        self.assertNotIn("Alerts: none", said)

    def test_no_phase_and_not_running_are_told_apart(self):
        self.say(SAID.replace("runner p3", "runner ").replace("28 commit", "0 commit"))
        said = self.ask("autopilot status")["reason"]
        self.assertIn("Autopilot: no phase now, its runner is still up · account a", said)
        self.assertIn("Push: nothing waits", said)
        for now, told in (("nothing waits", "Push: nothing waits"),
                          ("3 commit(s) held: pushes are off (autopilot.sh push on)", "Push: 3 commit(s) held: pushes are off"),
                          ("3 commit(s) held 2 times; a task is in the inbox", "Push: 3 commit(s) held 2 times\n"),
                          ("3 commit(s) go out by themselves in the next window", "Push: 3 commits wait")):
            self.say(SAID.replace("28 commit(s) on main wait", now))
            self.assertIn(told, self.ask("autopilot status")["reason"])
        self.assertNotIn("Now:", said)
        self.say(SAID.replace("RUNNING: runner p3", "NOT RUNNING"))
        said = self.ask("autopilot status")["reason"]
        self.assertTrue(said.startswith("Autopilot is not running · account a"), said)
        self.assertIn("Alerts: none", said)

    def test_a_push_check_that_fails_costs_only_the_window(self):
        (self.repo / "broken").touch()
        self.assertIn("Push: 28 commits wait\n", self.ask("autopilot status")["reason"])

    def test_a_status_it_does_not_understand_is_shown_as_it_is_without_dollars(self):
        self.say("a new layout\n--- harness log: 12 sessions; bench: $4.20 (1 calls unpriced); 1 file(s) FAILED\n")
        said = self.ask("autopilot status")["reason"]
        self.assertIn("a new layout\n--- harness log: 12 sessions; 1 file(s) FAILED", said)
        self.assertNotIn("$4.20", said)

    def test_the_chats_own_tmux_server_is_not_passed_to_the_script(self):
        self.env.update(TMUX="/tmp/tmux-1000/other,1,0", TMUX_PANE="%7")
        self.ask("autopilot status")
        self.assertEqual((self.harness / "tmux").read_text().strip(), "tmux: none none")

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
