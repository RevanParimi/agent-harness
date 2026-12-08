"""TOKEN-2: hand over at a context budget, and meter every phase.

Run: python3 -B -m unittest discover -s /home/coder/project/autopilot/tests

The hook is run as Claude Code runs it (its JSON on stdin) in a throwaway copy of the folder, with
a stand-in for /proc. The runner tests use OPS-004's sandbox.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_box_events import SOURCE, Sandbox

BUDGET = 200_000


def reply(ident: str, context: int, out: int = 10, blocks: int = 1, **extra) -> list[dict]:
    """The transcript lines of one model call: one per block, each repeating the call's usage."""
    usage = {"input_tokens": 2, "cache_creation_input_tokens": 998,
             "cache_read_input_tokens": context - 1000, "output_tokens": out}
    return [{"type": "assistant", "timestamp": "2026-12-05T08:00:00Z", **extra,
             "message": {"id": ident, "usage": usage}} for _ in range(blocks)]


def transcript(path: Path, *replies: list[dict], tail: str = "") -> Path:
    rows = [{"type": "user", "timestamp": "2026-12-05T07:59:00Z", "message": {"content": "continue"}}]
    for lines in replies:
        rows.extend(lines)
    path.write_text("".join(json.dumps(row) + "\n" for row in rows) + tail)
    return path


def process(proc: Path, pid: int, *argv: str) -> None:
    (proc / str(pid)).mkdir(parents=True)
    (proc / str(pid) / "cmdline").write_bytes(b"\0".join(a.encode() for a in argv) + b"\0")


class Hook(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="token2-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.ap, self.proc, self.repo = self.root / "ap", self.root / "proc", self.root / "repo"
        for folder in (self.ap, self.proc, self.repo / ".git"):
            folder.mkdir(parents=True)
        shutil.copy2(SOURCE / "context_budget.py", self.ap / "context_budget.py")
        self.log = self.root / "t.jsonl"
        transcript(self.log, reply("m1", BUDGET + 1))
        self.env = {"PATH": "/usr/bin:/bin", "AUTOPILOT_RUN_ID": "r1",
                    "AUTOPILOT_CONTEXT_BUDGET": str(BUDGET), "AUTOPILOT_PHASE_REPO": str(self.repo),
                    "AUTOPILOT_PROC": str(self.proc)}

    def call(self, raw: str | None = None, **data) -> str | None:
        """The message the hook hands to the model after this tool call, or None."""
        data = {"transcript_path": str(self.log), "cwd": str(self.root), "tool_name": "Bash", **data}
        done = subprocess.run(["python3", "-I", str(self.ap / "context_budget.py")],
                              input=json.dumps(data) if raw is None else raw,
                              env=self.env, capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        if not done.stdout:
            return None
        out = json.loads(done.stdout)["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], "PostToolUse")
        return out["additionalContext"]

    def logged(self) -> str:
        path = self.ap / "autopilot.log"
        return path.read_text() if path.exists() else ""

    def asked(self) -> bool:
        return (self.ap / "runs" / "r1.handover").exists()

    def test_over_the_budget_the_phase_is_told_once(self):
        message = self.call()
        self.assertIn("200,001 tokens, over its budget of 200,000", message)
        for rule in ("never cut", "never skip a test", "did not implement", "reads the whole diff again",
                     "a git push keeps to its window", "status DONE"):
            self.assertIn(rule, message)
        self.assertEqual((self.ap / "runs" / "r1.handover").read_text(), "200001\n")
        transcript(self.log, reply("m2", 260_000))
        self.assertIsNone(self.call())
        self.assertEqual(self.logged().count("asked to hand over"), 1)

    def test_at_or_under_the_budget_nothing_is_said_but_the_transcript_is_noted(self):
        for context in (50_000, BUDGET):
            transcript(self.log, reply("m1", context))
            self.assertIsNone(self.call())
        self.assertFalse(self.asked())
        self.assertEqual((self.ap / "runs" / "r1.transcript").read_text().strip(), str(self.log))

    def test_only_the_latest_call_of_the_main_conversation_counts(self):
        synthetic = [{"type": "assistant", "message": {"id": "s", "usage": {"input_tokens": 0}}}]
        side = reply("x", 900_000, isSidechain=True)
        transcript(self.log, reply("m1", 900_000), reply("m2", 80_000), side)    # compacted since
        self.assertIsNone(self.call())
        transcript(self.log, reply("m1", 80_000), reply("m2", 210_000), synthetic, side,
                   tail='{"type": "assistant", "message": {"usage": ')          # half written
        self.assertIn("210,000 tokens", self.call())

    def test_a_long_transcript_is_read_from_its_end(self):
        big = {"type": "user", "message": {"content": "y" * (5 * 1024 * 1024)}}
        transcript(self.log, reply("m1", 10_000), [big], reply("m2", 230_000))
        self.assertIn("230,000 tokens", self.call())

    def test_a_subagents_tool_call_never_gets_the_message(self):
        self.assertIsNone(self.call(agent_id="acd115", agent_type="general-purpose"))
        self.assertFalse(self.asked())
        self.assertIsNotNone(self.call())

    def test_it_waits_while_a_merge_or_rebase_is_open_and_asks_afterwards(self):
        for name in ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply"):
            state = self.repo / ".git" / name
            state.mkdir()
            self.assertIsNone(self.call(), name)
            self.assertFalse(self.asked(), name)
            state.rmdir()
        self.assertIsNotNone(self.call())

    def test_it_sees_a_merge_open_in_the_worktree_the_session_stands_in(self):
        gitdir = self.root / "wt-git"
        tree = self.root / "wt" / "deeper"
        gitdir.mkdir()
        tree.mkdir(parents=True)
        (self.root / "wt" / ".git").write_text(f"gitdir: {gitdir}\n")
        (gitdir / "MERGE_HEAD").write_text("abc\n")
        self.assertIsNone(self.call(cwd=str(tree)))
        (gitdir / "MERGE_HEAD").unlink()
        self.assertIsNotNone(self.call(cwd=str(tree)))

    def test_a_wait_is_logged_once_with_what_it_waits_for(self):
        (self.repo / ".git" / "MERGE_HEAD").write_text("abc\n")
        self.assertIsNone(self.call())
        self.assertIsNone(self.call())
        self.assertEqual(self.logged().count("not asked yet: MERGE_HEAD"), 1, self.logged())

    def test_a_log_that_cannot_be_written_does_not_swallow_the_message(self):
        (self.ap / "autopilot.log").mkdir()
        self.assertIn("AUTOPILOT HANDOVER", self.call())

    def test_a_worktree_whose_git_file_gives_a_relative_path_is_followed(self):
        (self.root / "wt").mkdir()
        (self.root / "real" / "rebase-merge").mkdir(parents=True)
        (self.root / "wt" / ".git").write_text("gitdir: ../real\n")
        self.assertIsNone(self.call(cwd=str(self.root / "wt")))

    def test_it_waits_while_a_commit_push_or_suite_runs(self):
        busy = (("git", "commit", "-q"), ("/usr/bin/git", "-c", "credential.username=x", "push", "origin"),
                ("git", "-C", "/somewhere", "merge", "--no-ff", "story/X"), ("git", "rebase", "origin/main"),
                ("git", "pull", "--rebase"), ("git", "--namespace", "x", "push"), ("git", "revert", "HEAD"),
                (".stockai/bin/python", "scripts/ci/guarded_suite.py"),
                ("python3", "-I", "/home/x/StockAgent/scripts/ci/guarded_suite.py"))
        for pid, argv in enumerate(busy, 100):
            process(self.proc, pid, *argv)
            self.assertIsNone(self.call(), argv)
            shutil.rmtree(self.proc / str(pid))
        self.assertFalse(self.asked())

    def test_a_quiet_git_command_or_a_prompt_that_names_the_suite_does_not_hold_it(self):
        process(self.proc, 1, "git", "status", "--porcelain")
        process(self.proc, 2, "git", "log", "--grep", "push")
        process(self.proc, 3, "claude", "--append-system-prompt", "run scripts/ci/guarded_suite.py")
        process(self.proc, 4, "python3", "-c", "x" * 400 + " guarded_suite.py")
        process(self.proc, 5, "vim", "scripts/ci/guarded_suite.py")
        (self.proc / "6").mkdir()                          # ended while being read
        self.assertIsNotNone(self.call())

    def test_a_phase_that_has_written_its_word_is_left_alone(self):
        (self.ap / "runs").mkdir()
        for word in ("DONE", "NOTHING_LEFT", "BLOCKED", "NEEDS_OPUS"):
            (self.ap / "runs" / "r1.status").write_text(word + "\n")
            self.assertIsNone(self.call(), word)
        (self.ap / "runs" / "r1.status").write_text("NEEDS_OWNER\n")      # it may go on working
        self.assertIsNotNone(self.call())

    def test_outside_a_phase_or_without_a_budget_nothing_is_said(self):
        del self.env["AUTOPILOT_RUN_ID"]
        self.assertIsNone(self.call())
        self.assertFalse((self.ap / "runs").exists())
        self.env["AUTOPILOT_RUN_ID"] = "r1"
        for budget in (None, "", "0"):
            self.env.pop("AUTOPILOT_CONTEXT_BUDGET", None)
            if budget is not None:
                self.env["AUTOPILOT_CONTEXT_BUDGET"] = budget
            self.assertIsNone(self.call(), budget)
        self.assertTrue((self.ap / "runs" / "r1.transcript").exists())    # the meter still can
        self.assertFalse(self.asked())

    def test_a_failure_never_stops_a_tool_and_is_logged_once(self):
        self.assertIsNone(self.call(transcript_path=str(self.root / "gone.jsonl")))
        self.assertIsNone(self.call(raw="not json"))
        self.assertIsNone(self.call(transcript_path=str(self.root / "gone.jsonl")))
        self.assertEqual(self.logged().count("the context budget hook failed"), 1)

    def test_the_autopilots_settings_run_this_hook_after_every_tool(self):
        hooks = json.loads((SOURCE / "settings.json").read_text())["hooks"]["PostToolUse"]
        self.assertEqual(len(hooks), 1)
        self.assertNotIn("matcher", hooks[0])
        command = hooks[0]["hooks"][0]["command"]
        self.assertTrue(command.startswith("python3 -I "), command)
        self.assertEqual(Path(command.split()[-1]), SOURCE / "context_budget.py")


class Meter(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="token2-"))
        self.addCleanup(shutil.rmtree, self.root, True)

    def report(self, *args: str, home: Path | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(["python3", "-I", str(SOURCE / "token_report.py"), *args],
                              env={"PATH": "/usr/bin:/bin", "HOME": str(home or self.root)},
                              capture_output=True, text=True, timeout=30)

    def test_a_call_written_over_several_lines_is_counted_once(self):
        path = transcript(self.root / "t.jsonl", reply("a", 100_000, out=1000, blocks=3),
                          reply("b", 150_000, out=2000, blocks=1),
                          reply("side", 800_000, isSidechain=True),
                          [{"type": "assistant", "message": {"id": "syn", "usage": {"input_tokens": 0}}}])
        done = self.report("--phase", str(path))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip(),
                         "2 calls · peak context 150K · re-read 0.2M · output 3K")

    def test_a_missing_or_empty_transcript_is_said_not_counted_as_nothing(self):
        gone = self.report("--phase", str(self.root / "none.jsonl"))
        self.assertNotEqual(gone.returncode, 0)
        self.assertIn("transcript unreadable", gone.stderr)
        empty = self.report("--phase", str(transcript(self.root / "e.jsonl")))
        self.assertNotEqual(empty.returncode, 0)
        self.assertIn("no model calls", empty.stderr)
        self.assertEqual(gone.stdout + empty.stdout, "")

    def test_the_report_prints_the_true_figures_and_the_baselines_way(self):
        folder = self.root / ".claude/projects/-home-coder-project-StockAgent"
        folder.mkdir(parents=True)
        transcript(folder / "a.jsonl", *[reply(f"m{i}", 1_000_000, out=1000, blocks=2) for i in range(10)])
        transcript(folder / "short.jsonl", reply("m", 1_000_000, blocks=15))      # 15 lines: not a phase
        done = self.report("3", home=self.root)
        self.assertEqual(done.returncode, 0, done.stderr)
        first, second = done.stdout.splitlines()
        self.assertIn("1 phases", first)
        self.assertIn("once per model call: calls 10, output incl. thinking 10K, peak context 1000K, "
                      "re-read 10.0M", first)
        self.assertIn("per transcript line, as before TOKEN-2: calls 20, output incl. thinking 20K, "
                      "peak context 1000K, re-read 20.0M", second)


# The stand-in phase: a transcript at $1 tokens, then the real hook, as Claude Code calls it after a tool.
TOOL_CALL = r'''
T=$SCEN/phase$n.jsonl
tool_call() {  # $1 context tokens; prints what the hook says
  printf '{"type":"assistant","message":{"id":"m%s","usage":{"input_tokens":2,"cache_creation_input_tokens":0,"cache_read_input_tokens":%s,"output_tokens":500}}}\n' "$1" "$1" >> "$T"
  printf '{"transcript_path":"%s","cwd":"%s","tool_name":"Bash"}' "$T" "$AUTOPILOT_REPO" |
    python3 -I "$SANDBOX_AP/context_budget.py"
}
echo "$AUTOPILOT_CONTEXT_BUDGET $AUTOPILOT_PHASE_REPO" > "$SCEN/env$n"
cd "$AUTOPILOT_REPO"
'''
# A story of three steps. A phase reads the records, does the next steps until done or told to hand over.
STORY = TOOL_CALL + r'''
step=$(cat NEXT 2>/dev/null || echo 1)
[ -f draft ] && cp draft "$SCEN/draft_seen_by_phase$n"
context=100000
while [ "$step" -le 3 ]; do
  echo "step $step by phase $n" >> steps
  context=$((context + 70000)); said=$(tool_call "$context")
  tool_call "$context" >> "$SCEN/said_again$n"
  step=$((step + 1)); echo "$step" > NEXT
  if [ -n "$said" ]; then
    echo "$said" > "$SCEN/said$n"
    echo "half of step $step" > draft                      # uncommitted work stays in the tree
    git add steps NEXT && git commit -q -m "steps to $((step - 1))"
    break
  fi
done
if [ "$step" -gt 3 ]; then finish NOTHING_LEFT; else finish DONE; fi
'''


class Runner(Sandbox):
    def setUp(self):
        super().setUp()
        self.make_repo()
        self.quiet_log()
        for name in ("context_budget.py", "token_report.py", "hook.sh"):
            shutil.copy2(SOURCE / name, self.ap / name)
        (self.root / "proc").mkdir()                    # the box's own processes must not hold a test
        self.env["AUTOPILOT_PROC"] = str(self.root / "proc")

    def runs(self, suffix: str) -> list[Path]:
        return sorted((self.ap / "runs").glob(f"*{suffix}"), key=lambda p: p.name.split("-p")[1])

    def test_a_phase_cut_by_the_budget_is_resumed_with_nothing_lost_or_redone(self):
        self.scenario("phase1.sh", STORY)
        self.scenario("phase2.sh", STORY)
        self.run_autopilot(max_phases=4)
        self.assertEqual((self.scen / "env1").read_text().split(), ["200000", str(self.repo)])
        self.assertEqual((self.repo / "steps").read_text().splitlines(),
                         ["step 1 by phase 1", "step 2 by phase 1", "step 3 by phase 2"])
        self.assertIn("over its budget of 200,000", (self.scen / "said1").read_text())
        self.assertEqual((self.scen / "said_again1").read_text(), "", "told once")
        self.assertFalse((self.scen / "said2").exists(), "a fresh phase starts small")
        self.assertEqual((self.scen / "draft_seen_by_phase2").read_text(), "half of step 3\n")
        self.assertEqual((self.scen / "count").read_text().strip(), "2")

        log, notes = (self.ap / "autopilot.log").read_text(), self.notes()
        first, second = self.runs(".meter")
        self.assertEqual(first.read_text().strip(), "2 calls · peak context 240K · re-read 0.4M · "
                         "output 1K · asked to hand over at 240002 tokens")
        self.assertIn(f"tokens {first.stem}: {first.read_text().strip()}", log)
        self.assertIn(f"- Tokens (autopilot {first.stem}): {first.read_text().strip()}", notes)
        self.assertIn(f"- Tokens (autopilot {second.stem}): 1 calls · peak context 170K", notes)
        self.assertNotIn("asked to hand over", second.read_text())
        status = self.ap_sh("status").stdout
        self.assertIn(f"{first.stem}: DONE · {first.read_text().strip()}", status)
        self.assertIn(f"{second.stem}: NOTHING_LEFT · {second.read_text().strip()}", status)

    def test_the_budget_is_the_setting_at_the_top(self):
        self.assertIn("CONTEXT_BUDGET=${CONTEXT_BUDGET:-200000}",
                      "\n".join((SOURCE / "autopilot.sh").read_text().splitlines()[:50]))
        self.env["CONTEXT_BUDGET"] = "300000"
        self.scenario("phase1.sh", STORY)
        self.run_autopilot(max_phases=1)
        self.assertEqual((self.scen / "env1").read_text().split()[0], "300000")
        self.assertEqual((self.repo / "steps").read_text().count("phase 1"), 3)

    def test_a_budget_given_at_start_reaches_a_runner_on_a_tmux_server_already_up(self):
        subprocess.run([shutil.which("tmux"), "-L", self.socket, "new-session", "-d", "-s", "other",
                        "/bin/sleep 120"], env=self.env, check=True, capture_output=True)
        self.env["CONTEXT_BUDGET"] = "123456"
        self.scenario("phase1.sh", STORY)
        self.run_autopilot(max_phases=1)
        self.assertEqual((self.scen / "env1").read_text().split()[0], "123456")

    def test_a_budget_that_is_not_a_number_is_refused_at_start(self):
        self.env["CONTEXT_BUDGET"] = "200k"
        refused = self.ap_sh("start", "1")
        self.assertEqual(refused.returncode, 1, refused.stdout)
        self.assertIn("must be a number of tokens", refused.stdout)
        self.assertFalse(self.running())

    def test_the_meters_line_sits_under_the_phases_entry_not_the_runners_note(self):
        self.scenario("phase1.sh", TOOL_CALL + 'printf "### phase entry\\n" >> "$AUTOPILOT_OWNER_LOG"\n'
                      "tool_call 40000 >/dev/null; finish NOTHING_LEFT")
        self.run_autopilot(max_phases=1)
        notes = self.notes()
        self.assertLess(notes.index("### phase entry"), notes.index("- Tokens (autopilot "), notes)
        self.assertLess(notes.index("- Tokens (autopilot "), notes.index("Autopilot stopped"), notes)

    def test_a_file_left_untracked_by_a_handover_holds_the_push(self):
        self.commit()
        (self.repo / "new_module.py").write_text("half written\n")
        self.run_autopilot(max_phases=1)
        log = (self.ap / "autopilot.log").read_text()
        self.assertIn("push: uncommitted or untracked files in the checkout (first: new_module.py)", log)
        self.assertFalse((self.scen / "suite.log").exists(), "no suite on a tree that is not the commit")
        self.assertEqual(self.unpushed(), 1)
        (self.repo / "new_module.py").unlink()
        self.run_autopilot(max_phases=1)
        self.assertEqual(self.unpushed(), 0, (self.ap / "autopilot.log").read_text())

    def test_a_phase_that_hands_back_to_opus_is_metered_as_well_as_its_restart(self):
        self.scenario("phase1.sh", TOOL_CALL + "tool_call 40000 >/dev/null; finish NEEDS_OPUS")
        self.scenario("phase2.sh", TOOL_CALL + "tool_call 90000 >/dev/null; finish NOTHING_LEFT")
        self.run_autopilot(max_phases=1)
        notes = self.notes()
        self.assertEqual(notes.count("- Tokens (autopilot "), 2, notes)
        self.assertIn("peak context 40K", notes)
        self.assertIn("peak context 90K", notes)

    def test_a_phase_without_a_transcript_is_said_not_measured_and_the_run_goes_on(self):
        self.scenario("phase1.sh", "finish DONE")
        self.run_autopilot(max_phases=2)
        log = (self.ap / "autopilot.log").read_text()
        self.assertEqual(log.count("not measured: no transcript recorded"), 2, log)
        self.assertNotIn("Tokens (autopilot", self.notes())
        self.assertIn("phase 2 ended: NOTHING_LEFT", log)

    def test_status_reads_a_phase_the_runner_has_not_metered(self):
        self.phase("1205-1000-p1", started_ago=60)
        t = transcript(self.root / "t.jsonl", reply("a", 120_000, out=3000))
        (self.ap / "runs" / "1205-1000-p1.transcript").write_text(f"{t}\n")
        out = self.ap_sh("status").stdout
        self.assertIn("1205-1000-p1: no status (not running) · 1 calls · peak context 120K · "
                      "re-read 0.1M · output 3K (read now)", out)

    def test_the_stop_hook_notes_the_transcript_for_the_meter(self):
        done = subprocess.run([str(self.ap / "hook.sh"), "stop"], input='{"transcript_path": "/x/y.jsonl"}',
                              env={**self.env, "AUTOPILOT_RUN_ID": "r9"}, capture_output=True,
                              text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual((self.ap / "runs" / "r9.transcript").read_text(), "/x/y.jsonl\n")
        self.assertTrue((self.ap / "runs" / "r9.stopped").exists())


class Protocol(unittest.TestCase):
    def test_the_protocol_tells_a_phase_how_to_hand_over_and_how_to_resume(self):
        text = " ".join((SOURCE / "protocol.md").read_text().split())
        for words in ("AUTOPILOT HANDOVER", "active_task", "never skip a test, guard or review",
                      "is not done again", "did not implement", "reads the whole current diff",
                      "self-reviews the whole story diff", "counts only for the diff it ran on"):
            self.assertIn(words, text)
        # a runner started before TOKEN-2 reads this file afresh and fills only these
        import re
        self.assertEqual(set(re.findall(r"\{[A-Z_]+\}", text)),
                         {"{RUN_ID}", "{N}", "{MAX}", "{STATUS_FILE}", "{MODEL}", "{EFFORT}"})


if __name__ == "__main__":
    unittest.main()
