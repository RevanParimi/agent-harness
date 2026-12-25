"""HARNESS-33: the status and the phase brief list every Claude session at work on the box, however it
was started (owner, 24 Dec 2026).

The session rows are built from a made process table, so who started what does not depend on who runs
the tests; one test starts a real process and reads the real /proc.
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone
from pathlib import Path

AP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AP))

import sessions  # noqa: E402

SAID = "PRIVATE-MESSAGE-TEXT of the owner"


def proc(ppid, *argv):
    return {"ppid": ppid, "age": 100.0, "argv": list(argv), "text": " ".join(argv)}


class Box(unittest.TestCase):
    """A made box: a config folder in a temporary home, and a process table."""

    def setUp(self):
        held = tempfile.TemporaryDirectory()
        self.addCleanup(held.cleanup)
        self.home = Path(held.name)
        self.cfg = self.home / ".claude"
        self.work = str(self.home / "project")
        self.envs, self.now = {}, time.time()

    def session(self, pid, status="busy", title="A title", tools=(), age_min=0.0, **env):
        sid = f"sid-{pid}"
        (self.cfg / "sessions").mkdir(parents=True, exist_ok=True)
        if status is not None:
            (self.cfg / "sessions" / f"{pid}.json").write_text(json.dumps(
                {"pid": pid, "sessionId": sid, "status": status, "name": "derived-name", "procStart": "7"}))
        folder = self.cfg / "projects" / "p"
        folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.fromtimestamp(self.now - age_min * 60, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
        rows = [{"type": "ai-title", "aiTitle": title},
                {"type": "user", "message": {"content": SAID}},
                {"type": "assistant", "timestamp": stamp, "message": {"content": [
                    {"type": "text", "text": SAID}, *({"type": "tool_use", "name": n, "input": i} for n, i in tools)]}}]
        path = folder / f"{sid}.jsonl"
        path.write_text("".join(json.dumps(r) + "\n" for r in rows))
        os.utime(path, (self.now - age_min * 60,) * 2)
        self.envs[pid] = {"HOME": str(self.home), **env}

    def collect(self, procs):
        return sessions.collect(procs, self.now, env_of=lambda pid: self.envs.get(pid, {"HOME": str(self.home)}),
                                dir_of=lambda pid: self.work, ticks_of=lambda pid: "7", workspace=self.work)

    def app_box(self):
        """A chat opened from the Claude app: under the `remote-control` listener, no run id."""
        return {1: proc(0, "init"), 10: proc(1, "/bin/claude", "remote-control", "--capacity", "3"),
                11: proc(10, "/x/claude/versions/2.1", "--print", "--session-id", "sid-11")}


class Outside(Box):
    def test_a_chat_opened_from_the_claude_app_is_listed_and_the_listener_is_not(self):
        card = f"{self.work}/StockAgent/docs/planning/PI-2026-09/evidence/FIX-999-resume.md"
        self.session(11, title="Look at the ledger", tools=[("Edit", {"file_path": card})])
        got = self.collect(self.app_box())
        self.assertEqual([s["pid"] for s in got], [11])
        row = got[0]
        self.assertEqual((row["title"], row["task"], row["by"], row["state"], row["connection"]),
                         ("Look at the ledger", "FIX-999", "by hand, from the Claude app", "working",
                          "Claude sign-in in ~/.claude"))

    def test_a_card_only_read_is_a_guess_and_several_at_once_name_nothing(self):
        cards = f"{self.work}/StockAgent/docs/planning/PI-2026-09/stories"
        self.session(11, tools=[("Read", {"file_path": f"{cards}/FIX-901.md"}),
                                ("Bash", {"command": f"cat {cards}/FIX-902.md {cards}/FIX-903.md"})])
        got = self.collect(self.app_box())
        self.assertEqual((got[0]["task"], got[0]["guess"]), ("", "FIX-901"))
        self.assertIn("task FIX-901? (the card it read)", sessions.status_text(got, None, self.now))

    def test_neither_the_status_nor_the_brief_shows_message_text_or_a_key(self):
        self.session(11, tools=[("Bash", {"command": f"echo '{SAID}' > {self.work}/a/note.txt"})],
                     ANTHROPIC_API_KEY="sk-" + "ant-fake-test-" + "0" * 12)
        got = self.collect(self.app_box())
        self.assertEqual(got[0]["connection"], "API key (~/.claude)")
        for text in (sessions.status_text(got, None, self.now),
                     sessions.brief_text(got, set(), self.now, self.work)):
            self.assertNotIn("PRIVATE-MESSAGE-TEXT", text)
            self.assertNotIn("sk-ant", text)

    def test_a_title_made_from_a_prompt_has_its_address_taken_out(self):
        self.session(11, title="Mail someone@example.com about it")
        self.assertEqual(self.collect(self.app_box())[0]["title"], "Mail <email> about it")

    def test_sessions_are_grouped_by_their_model_connection(self):
        self.session(11)
        self.session(20, CLAUDE_CONFIG_DIR=str(self.cfg), ANTHROPIC_BASE_URL="https://user:pw@gate.example/v1")
        procs = {**self.app_box(), 20: proc(1, "claude")}
        text = sessions.status_text(self.collect(procs), None, self.now)
        self.assertIn("  Claude sign-in in ~/.claude:\n", text)
        self.assertIn("  endpoint gate.example (~/.claude):\n", text)
        self.assertNotIn("pw@", text)

    def test_who_started_it(self):
        procs = {1: proc(0, "init"),
                 2: proc(1, "bash", "/a/autopilot/runs/1224-1545-p10.sh"), 3: proc(2, "claude"),
                 4: proc(1, "claude"),
                 5: proc(1, "python", "plant.py", "keep"), 6: proc(5, "claude", "-p"),
                 7: proc(1, "claude"), 8: proc(3, "bash", "-c", "x"), 9: proc(8, "claude", "-p")}
        phase = {"AUTOPILOT_RUN_ID": "1224-1545-p10"}
        self.assertEqual(sessions.started_by(procs, 3, phase), "the autopilot")
        self.assertEqual(sessions.started_by(procs, 4, {}), "by hand, in a terminal")
        self.assertEqual(sessions.started_by(procs, 6, phase), "another track (plant.py)")   # an inherited run id
        self.assertEqual(sessions.started_by(procs, 7, {"AUTOPILOT_RUN_ID": "lane2-1224-1540-l11"}),
                         "another track (lane2)")
        self.assertEqual(sessions.started_by(procs, 9, phase), "another session")
        self.assertEqual(sessions.started_by(procs, 4, {}, "/h/replay-scratch/cfebf9c70d6/Repo"), "a bench run")

    def test_the_record_of_an_earlier_process_with_the_same_pid_is_not_used(self):
        self.session(11, status="waiting")
        got = sessions.collect(self.app_box(), self.now, env_of=lambda pid: self.envs[pid],
                               dir_of=lambda pid: self.work, ticks_of=lambda pid: "8", workspace=self.work)
        self.assertNotEqual(got[0]["state"], "stuck")


class Records(Box):
    def task(self, command):
        self.session(11, tools=[("Bash", {"command": command})])
        return self.collect(self.app_box())[0]["task"]

    def test_every_usual_way_of_committing_names_the_task(self):
        for command in ('git commit -m "FIX-901: x"', 'git commit -qm "FIX-901: x"', "git commit -am 'FIX-901: x'",
                        "git commit -q -F - <<'EOF'\nFIX-901: x\nEOF",
                        'git commit -q -m "$(cat <<\'EOF\'\nFIX-901: x\nEOF\n)"'):
            self.assertEqual(self.task(command), "FIX-901", command)

    def test_a_follow_up_id_is_kept_whole_and_a_tracks_note_counts(self):
        self.assertEqual(self.task('git commit -m "HARNESS-16-W1: read"'), "HARNESS-16-W1")
        self.session(11, tools=[("Write", {"file_path": f"{self.work}/harness-ui/notes/SCR-11.md"})])
        self.assertEqual(self.collect(self.app_box())[0]["task"], "SCR-11")

    def test_a_branch_left_for_main_is_no_longer_shown(self):
        self.session(11)
        path = self.cfg / "projects" / "p" / "sid-11.jsonl"
        with path.open("a") as fh:
            fh.write(json.dumps({"type": "user", "gitBranch": "story/FIX-901"}) + "\n")
        self.assertEqual(self.collect(self.app_box())[0]["branch"], "story/FIX-901")
        with path.open("a") as fh:
            fh.write(json.dumps({"type": "user", "gitBranch": "main"}) + "\n")
        self.assertEqual(self.collect(self.app_box())[0]["branch"], "")

    def test_one_session_that_cannot_be_read_does_not_hide_the_others(self):
        self.session(11, title="Seen")
        self.session(20)

        def env_of(pid):
            if pid == 20:
                raise TypeError("odd")
            return self.envs.get(pid, {})

        got = sessions.collect({**self.app_box(), 20: proc(1, "claude")}, self.now, env_of=env_of,
                               dir_of=lambda pid: self.work, ticks_of=lambda pid: "7", workspace=self.work)
        self.assertEqual([s["title"] for s in got], ["Seen", "a session that could not be read (TypeError)"])


class States(Box):
    def state(self, child=None, **session):
        self.session(11, **session)
        procs = self.app_box()
        if child:
            procs.update({30 + n: proc(11 if n == 0 else 29 + n, *argv) for n, argv in enumerate(child)})
        return self.collect(procs)[0]["state"]

    SHELL = ("bash", "-c", "source /h/.claude/shell-snapshots/s.sh; eval 'x'")

    def test_a_turn_under_way_is_working_and_a_silent_one_is_stuck(self):
        self.assertEqual(self.state(age_min=30), "working")
        self.assertEqual(self.state(age_min=61), "stuck")

    def test_a_silent_turn_with_real_work_running_is_not_stuck(self):
        self.assertEqual(self.state(age_min=61, child=[self.SHELL, ("node", "bench.js")]), "working")

    def test_a_question_on_the_screen_is_stuck(self):
        self.assertEqual(self.state(status="waiting"), "stuck")

    def test_a_suite_under_it_or_waited_on_is_waiting_for_a_test_run(self):
        self.assertEqual(self.state(age_min=10, child=[self.SHELL, ("python", "scripts/ci/guarded_suite.py")]),
                         "waiting for a test run")
        wait = ("bash", "-c", "source /h/.claude/shell-snapshots/s.sh; eval '/a/autopilot.sh pushing wait'")
        self.assertEqual(self.state(status="idle", child=[wait]), "waiting for a test run")

    def test_a_model_writing_beside_the_suite_its_turn_waits_for_is_working(self):
        """A checker beside the suite: the status must not say that no model works."""
        self.session(11, age_min=0.1)
        suite = proc(11, "python", "scripts/ci/guarded_suite.py")
        got = self.collect({**self.app_box(), 30: suite})
        self.assertEqual((got[0]["state"], got[0]["why"]), ("working", "a test run beside it"))
        self.assertIsNone(sessions.no_model_line(got, True, [], self.home / "autopilot.log"))

    def test_the_other_shell_form_is_read_too(self):
        """Claude Code also starts a shell that evals its command from a variable."""
        self.session(11, status="idle")
        shell = proc(11, "bash", "-c", '\\eval "$__CLAUDE_CC_COMMAND_TEXT"')
        procs = {**self.app_box(), 30: shell, 31: proc(30, "node", "bench.js")}
        self.assertEqual(self.collect(procs)[0]["state"], "working")
        self.envs[30] = {"__CLAUDE_CC_COMMAND_TEXT": "/a/autopilot.sh pushing wait"}
        self.assertEqual(self.collect({**self.app_box(), 30: shell})[0]["state"], "waiting for a test run")

    def test_a_headless_run_with_no_record_is_working_however_quiet(self):
        self.session(11, status=None, age_min=20)
        self.assertEqual(self.collect(self.app_box())[0]["state"], "working")

    def test_a_shell_that_only_mentions_pytest_is_no_test_run(self):
        look = ("bash", "-c", "source /h/.claude/shell-snapshots/s.sh; eval 'grep -r pytest .'")
        self.assertEqual(self.state(status="idle", child=[look, ("sleep", "5")]), "idle")

    def test_a_finished_turn_is_idle_and_working_while_its_background_run_goes(self):
        self.assertEqual(self.state(status="idle"), "idle")
        self.assertEqual(self.state(status="idle", child=[self.SHELL, ("node", "bench.js")]), "working")


class NoModel(Box):
    def line(self, runner=True, drivers=(), **session):
        self.session(11, **session)
        log = self.home / "autopilot.log"
        log.write_text("2026-12-24 10:00 IST  old\n2026-12-24 11:00 IST  usage limit; trying again in 30 min\n")
        return sessions.no_model_line(self.collect(self.app_box()), runner, list(drivers), log)

    PHASE = {"AUTOPILOT_RUN_ID": "1224-1545-p10"}

    def test_a_chat_opened_by_hand_is_not_why_the_autopilot_stands_still(self):
        line = self.line(status="waiting")
        self.assertIn("usage limit; trying again in 30 min", line)
        self.assertNotIn("A title", line)

    def test_a_run_with_every_session_idle_says_why(self):
        line = self.line(status="idle")
        self.assertIn("NO MODEL IS WORKING, though the autopilot is on", line)
        self.assertIn("usage limit; trying again in 30 min", line)

    def test_the_runs_own_session_that_holds_it_is_the_reason(self):
        self.assertIn("A title: stuck (it asks a question)", self.line(status="waiting", **self.PHASE))

    def test_no_line_while_a_model_works_or_when_nothing_is_on(self):
        self.assertIsNone(self.line(status="busy"))
        self.assertIsNone(self.line(runner=False, status="idle"))

    def test_another_tracks_script_counts_as_a_run(self):
        self.assertIn("though plant.py is on", self.line(runner=False, drivers=["plant.py"], status="idle"))
        procs = {1: proc(0, "init"), 2: proc(1, "bash", "/h/ui/run/run.sh", "go"),
                 3: proc(1, "bash", "/a/autopilot.sh", "_run", "20"), 4: proc(1, "claude"),
                 5: proc(4, "bash", "/tmp/run-mine.sh"), 6: proc(1, "bash", "/a/autopilot/runs/1224-1545-p10.sh"),
                 7: proc(1, "bash", "/h/lane/run/run.sh")}
        here = Path("/a/autopilot.sh")
        self.assertEqual(sessions.runs_on(procs, runner_sh=here), (True, ["ui/run/run.sh", "lane/run/run.sh"]))
        self.assertFalse(sessions.runs_on(procs, runner_sh=Path("/elsewhere/autopilot.sh"))[0])   # a test's copy


class Brief(Box):
    def test_the_brief_leaves_out_its_own_session_and_names_what_the_others_write(self):
        mine = f"{self.work}/mine/a.py"
        theirs = f"{self.work}/autopilot/sessions.py"
        self.session(11, title="Me", tools=[("Write", {"file_path": mine})])
        self.session(20, title="Them", tools=[("Write", {"file_path": theirs}),
                                              ("Bash", {"command": f"cd {self.work}/devops/docs && ls"})])
        text = sessions.brief_text(self.collect({**self.app_box(), 20: proc(1, "claude")}), {11},
                                   self.now, self.work)
        self.assertIn("Them", text)
        self.assertIn("wrote: autopilot/sessions.py", text)
        self.assertIn("devops/docs", text)
        self.assertNotIn("Me ·", text)
        self.assertNotIn("mine/", text)

    def test_the_busiest_session_comes_first_whatever_its_connection(self):
        """The brief is cut to its size: what is cut must be the least of it."""
        self.session(11, title="Old chat", status="idle", age_min=60,
                     tools=[("Write", {"file_path": f"{self.work}/a/x.py"})])
        self.session(20, title="At work", ANTHROPIC_API_KEY="k" * 20,
                     tools=[("Write", {"file_path": f"{self.work}/b/y.py"})])
        text = sessions.brief_text(self.collect({**self.app_box(), 20: proc(1, "claude")}), set(),
                                   self.now, self.work)
        self.assertLess(text.index("At work"), text.index("Old chat"))

    def test_a_file_written_long_ago_is_no_longer_held(self):
        self.session(20, status="idle", age_min=7 * 60,
                     tools=[("Write", {"file_path": f"{self.work}/old/a.py"})])
        text = sessions.brief_text(self.collect({1: proc(0, "init"), 20: proc(1, "claude")}), set(),
                                   self.now, self.work)
        self.assertNotIn("old/a.py", text)
        self.assertIn("idle, wrote nothing in 6 h", text)


class RealProcess(unittest.TestCase):
    def test_a_session_started_outside_the_autopilot_is_read_from_the_real_box(self):
        with tempfile.TemporaryDirectory() as held:
            cfg = Path(held) / "cfg"
            env = {k: v for k, v in os.environ.items() if not k.startswith(("AUTOPILOT_", "ANTHROPIC_"))}
            child = subprocess.Popen(["claude", "30"], executable="/bin/sleep",
                                     env={**env, "CLAUDE_CONFIG_DIR": str(cfg)})
            try:
                (cfg / "sessions").mkdir(parents=True)
                (cfg / "projects" / "p").mkdir(parents=True)
                (cfg / "sessions" / f"{child.pid}.json").write_text(json.dumps({"sessionId": "s1", "status": "busy"}))
                (cfg / "projects" / "p" / "s1.jsonl").write_text(
                    json.dumps({"type": "ai-title", "aiTitle": "Opened by hand"}) + "\n")
                out = subprocess.run([sys.executable, "-I", str(AP / "sessions.py"), "--under", str(os.getpid())],
                                     capture_output=True, text=True, timeout=30)
            finally:
                child.kill()
                child.wait()
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("working · Opened by hand", out.stdout)
        self.assertIn(str(cfg), out.stdout)


if __name__ == "__main__":
    unittest.main()
