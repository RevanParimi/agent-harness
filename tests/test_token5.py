"""TOKEN-5: the replay harness.

Run: python3 -B -m unittest discover -s /home/coder/project/autopilot/tests -p 'test_token5.py'

A throwaway repository stands in for StockAgent; a shell script stands in for `claude`, so no model
is called. Nothing here starts more than a handful of processes.
"""
from __future__ import annotations

import contextlib
import io
import json
import math
import os
import re
import stat
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import replay  # noqa: E402

ENV = {**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1",
       "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}
CARD = "docs/planning/PI-2026-09/stories/FIX-900.md"


def sh(cwd, *args):
    return subprocess.run(args, cwd=cwd, env=ENV, capture_output=True, text=True, check=True).stdout.strip()


def usage(i, ctx, out=10):
    return {"type": "assistant", "message": {"id": f"m{i}", "usage": {
        "input_tokens": 1, "cache_read_input_tokens": ctx - 1, "cache_creation_input_tokens": 0,
        "output_tokens": out}}}


def write_jsonl(path, rows):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text("".join(json.dumps(r) + "\n" for r in rows))


class Repo(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        t = Path(self.tmp.name)
        self.repo, self.scratch, self.out, self.cfg = t / "src", t / "scratch", t / "out", t / "cfg"
        self.repo.mkdir()
        sh(self.repo, "git", "init", "-q", "-b", "main")
        (self.repo / "code.py").write_text("x = 1\n")
        (self.repo / "tests").mkdir()
        (self.repo / "tests/test_old.py").write_text("def test_old():\n    pass\n")
        (self.repo / ".gitignore").write_text(".stockai/\nnode_modules/\n")        # as StockAgent: a folder pattern, blind to a link
        sh(self.repo, "git", "add", "-A")
        sh(self.repo, "git", "commit", "-qm", "base")
        (self.repo / CARD).parent.mkdir(parents=True)
        (self.repo / CARD).write_text("# FIX-900\nmake x = 2\n")
        sh(self.repo, "git", "add", "-A")
        sh(self.repo, "git", "commit", "-qm", "card")
        self.parent = sh(self.repo, "git", "rev-parse", "HEAD")
        (self.repo / "code.py").write_text("x = 2\n")
        (self.repo / "tests/test_new_fix900.py").write_text("def test_new():\n    assert True\n")
        (self.repo / "tests/test_old.py").write_text("def test_old():\n    pass\n\ndef test_old2():\n    pass\n")
        sh(self.repo, "git", "add", "-A")
        sh(self.repo, "git", "commit", "-qm", "FIX-900 real")
        self.real = sh(self.repo, "git", "rev-parse", "HEAD")
        sh(self.repo, "git", "commit", "-q", "--allow-empty", "-m", "later work")
        self.later = sh(self.repo, "git", "rev-parse", "HEAD")
        (self.repo / ".stockai/bin").mkdir(parents=True)
        py = self.repo / ".stockai/bin/python"          # stands in for pytest and the guards: all pass
        py.write_text("#!/bin/sh\necho '2 passed in 0.1s'\nexit 0\n")
        py.chmod(py.stat().st_mode | stat.S_IEXEC)
        (self.repo / "node_modules").mkdir()
        self.facts = replay.story_facts(str(self.repo), "FIX-900", self.real)

    def patch(self, **kw):
        old = {k: getattr(replay, k) for k in kw}
        for k, v in kw.items():
            setattr(replay, k, v)
        self.addCleanup(lambda: [setattr(replay, k, v) for k, v in old.items()])


class TestDraw(unittest.TestCase):
    def test_balanced_order_four_runs_a_story_together(self):
        d = replay.draw()
        self.assertEqual(len(d), 12)
        self.assertEqual([x[0] for x in d], ["FIX-046"] * 4 + ["FIX-047"] * 4 + ["FIX-053"] * 4)
        pats = [tuple(x[1] for x in d[i:i + 4]) for i in (0, 4, 8)]
        for p in pats:
            self.assertIn(p, (("lean", "full", "full", "lean"), ("full", "lean", "lean", "full")))
        self.assertEqual([pats[0], pats[2]], [pats[0], pats[0]])       # alternating between stories
        self.assertNotEqual(pats[0], pats[1])
        for story in replay.STORIES:                                    # k counts each side's runs 1, 2
            for side in ("lean", "full"):
                self.assertEqual([x[2] for x in d if x[:2] == (story, side)], [1, 2])
        self.assertEqual(d[:4], [("FIX-046", "lean", 1), ("FIX-046", "full", 1), ("FIX-046", "full", 2),
                                 ("FIX-046", "lean", 2)])              # the first, drawn by the seed: as in the plan

    def test_the_first_pattern_is_drawn_by_the_seed_alone(self):
        self.assertEqual(replay.draw(), replay.draw())
        firsts = {replay.draw(seed=f"s{i}")[0][1] for i in range(20)}
        self.assertEqual(firsts, {"lean", "full"})                      # both can come first
        more = replay.draw(stories=("A", "B", "C", "D"))
        self.assertEqual(len(more), 16)


class TestFacts(Repo):
    def test_parent_tests_and_card(self):
        self.assertEqual(self.facts["parent"], self.parent)
        self.assertEqual(sorted(self.facts["tests"]), ["tests/test_new_fix900.py", "tests/test_old.py"])
        self.assertEqual(self.facts["added"], ["tests/test_new_fix900.py"])
        self.assertIn("make x = 2", self.facts["card"])

    def test_a_card_written_in_the_real_commit_is_found(self):
        sh(self.repo, "git", "checkout", "-q", "-b", "other", self.parent)
        (self.repo / "docs/planning/PI-2026-09/stories/FIX-901.md").parent.mkdir(parents=True, exist_ok=True)
        (self.repo / "docs/planning/PI-2026-09/stories/FIX-901.md").write_text("card 901\n")
        (self.repo / "tests/test_x.py").write_text("def test_x():\n    pass\n")
        sh(self.repo, "git", "add", "-A")
        sh(self.repo, "git", "commit", "-qm", "FIX-901")
        f = replay.story_facts(str(self.repo), "FIX-901", "HEAD")
        self.assertIn("card 901", f["card"])

    def test_no_card_is_an_error(self):
        with self.assertRaises(RuntimeError):
            replay.story_facts(str(self.repo), "FIX-777", self.real)


class TestCopy(Repo):
    def test_copy_is_at_the_parent_alone(self):
        dest = str(self.scratch / "r" / "StockAgent")
        replay.prepare(str(self.repo), self.facts, dest)
        self.assertEqual(sh(dest, "git", "rev-parse", "HEAD"), self.parent)
        self.assertEqual(sh(dest, "git", "remote"), "")                       # nowhere to push
        self.assertEqual(sh(dest, "git", "branch", "--format=%(refname:short)"), "replay")
        for later in (self.real, self.later):                                  # no future to read
            self.assertNotEqual(subprocess.run(["git", "cat-file", "-e", later], cwd=dest, env=ENV).returncode, 0)
        self.assertEqual((Path(dest) / "code.py").read_text(), "x = 1\n")
        self.assertFalse((Path(dest) / "tests/test_new_fix900.py").exists())   # held back
        self.assertNotIn("test_old2", (Path(dest) / "tests/test_old.py").read_text())
        self.assertTrue(os.path.islink(Path(dest) / ".stockai"))
        self.assertEqual(sh(dest, "git", "status", "--porcelain"), "")        # the links are ignored

    def test_the_source_is_untouched(self):
        before = sh(self.repo, "git", "for-each-ref")
        dest = str(self.scratch / "r" / "StockAgent")
        replay.prepare(str(self.repo), self.facts, dest)
        replay.remove_copy(dest)
        self.assertEqual(sh(self.repo, "git", "for-each-ref"), before)
        self.assertTrue((self.repo / ".stockai/bin/python").exists())          # the link's target survived
        self.assertTrue((self.repo / "node_modules").exists())

    def test_remove_copy_deletes_the_run_folder(self):
        dest = str(self.scratch / "r" / "StockAgent")
        replay.prepare(str(self.repo), self.facts, dest)
        replay.remove_copy(dest)
        self.assertFalse((self.scratch / "r").exists())

    def test_an_existing_copy_is_never_reused(self):
        dest = self.scratch / "r" / "StockAgent"
        dest.mkdir(parents=True)
        with self.assertRaises(RuntimeError):
            replay.prepare(str(self.repo), self.facts, str(dest))

    def test_quality_puts_the_real_tests_back_and_counts(self):
        dest = str(self.scratch / "r" / "StockAgent")
        replay.prepare(str(self.repo), self.facts, dest)
        self.patch(GUARDS=["scripts/ci/check_broad_except.py", ".stockai/bin/python"])
        q = replay.quality(str(self.repo), self.facts, dest)
        self.assertIn("test_old2", (Path(dest) / "tests/test_old.py").read_text())
        self.assertTrue((Path(dest) / "tests/test_new_fix900.py").exists())
        self.assertEqual(q["held_back"], 2)
        self.assertEqual(q["tests"]["exit"], 0)
        self.assertEqual(q["tests"]["passed"], 2)
        self.assertEqual(q["guards"]["scripts/ci/check_broad_except.py"], "absent")
        self.assertEqual(q["guards"][".stockai/bin/python"], 0)


class TestSession(unittest.TestCase):
    def test_environment_has_no_railway_or_session_variables(self):
        os.environ.update({"RAILWAY_TOKEN": "x", "CLAUDECODE": "1", "CLAUDE_CODE_SESSION_ID": "s",
                           "CLAUDE_CODE_MESSAGING_TOKEN": "t", "GIT_DIR": "/x"})
        try:
            env = replay.session_env("/cfg")
        finally:
            for k in ("RAILWAY_TOKEN", "CLAUDECODE", "CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_MESSAGING_TOKEN", "GIT_DIR"):
                os.environ.pop(k, None)
        self.assertEqual(env["CLAUDE_CONFIG_DIR"], "/cfg")
        self.assertFalse([k for k in env if k.startswith(("RAILWAY", "CLAUDECODE", "GIT_DIR"))
                          or k in ("CLAUDE_CODE_SESSION_ID", "CLAUDE_CODE_MESSAGING_TOKEN")])
        self.assertEqual(env["OPENBLAS_NUM_THREADS"], "2")

    def script(self, side):
        d = tempfile.mkdtemp()
        self.addCleanup(lambda: __import__("shutil").rmtree(d, ignore_errors=True))
        path = replay.build_script(side, f"{d}/s.json", "THE CARD", "/dest", d, "/cfg")
        return Path(path).read_text(), Path(d)

    def test_both_sides_start_interactive_refuse_push_railway_gh_and_run_under_env_i(self):
        for side in ("lean", "full"):
            text, d = self.script(side)
            self.assertIn("exec env -i ", text)
            self.assertNotIn(" -p ", text)                                      # a real session, not print mode
            for refused in ("Bash(git push:*)", "Bash(railway:*)", "Bash(gh:*)", "PushNotification", "RemoteTrigger"):
                self.assertIn(refused, text)
            self.assertIn("--model sonnet", text)
            self.assertIn("--effort high", text)
            self.assertIn("--permission-mode auto", text)
            self.assertIn("THE CARD", (d / "task.txt").read_text())
            self.assertIn("do not push", (d / "task.txt").read_text())
            self.assertNotIn("RAILWAY", text)
            self.assertNotIn(side, "/dest")
        lean, _ = self.script("lean")
        full, _ = self.script("full")
        for text in (lean, full):                                               # R1: both sides are started like a phase
            self.assertRegex(text, r"--remote-control '?Replay \S+'?")
        self.assertNotIn("lean", re.search(r"--remote-control (\S+ \S+)", lean).group(1))
        self.assertIn("--strict-mcp-config", lean)
        self.assertNotIn("--strict-mcp-config", full)
        self.assertIn("ArtifactData", lean)
        self.assertNotIn("ArtifactData", full)

    def test_settings_have_only_the_marker_hooks_and_lean_turns_the_plugin_off(self):
        with tempfile.TemporaryDirectory() as d:
            lean = json.loads(Path(replay.make_settings("lean", f"{d}/l.json", d)).read_text())
            full = json.loads(Path(replay.make_settings("full", f"{d}/f.json", d)).read_text())
        for s in (lean, full):
            self.assertEqual(set(s["hooks"]), {"PreToolUse", "Stop", "StopFailure"})   # not the runner's hooks
            self.assertIn(f"{d}/stopped", s["hooks"]["Stop"][0]["hooks"][0]["command"])
            self.assertNotIn("hook.sh", json.dumps(s["hooks"]))
        self.assertFalse(lean["enabledPlugins"][replay.LEAN_PLUGIN])
        self.assertNotIn(replay.LEAN_PLUGIN, full.get("enabledPlugins", {}))
        self.assertEqual(lean["permissions"], full["permissions"])
        self.assertEqual(lean["hooks"], full["hooks"])


class TestMeasure(unittest.TestCase):
    def test_split_counting_with_subagents_added(self):
        with tempfile.TemporaryDirectory() as d:
            p = f"{d}/s.jsonl"
            shape = {"type": "api-request-shape", "shape": {"tools": [{"name": "Bash"}, {"name": "Read"}]}}
            rows = [shape, usage(1, 40_000), usage(2, 44_000), usage(3, 50_000), usage(3, 50_000, out=99)]
            side = {**usage(9, 99), "isSidechain": True}
            write_jsonl(p, rows + [side])                                      # a sidechain line is not main
            write_jsonl(f"{d}/s/subagents/agent-a.jsonl", [{**usage(7, 10_000), "isSidechain": True},
                                                           {**usage(8, 12_000), "isSidechain": True}])
            m = replay.measure(p)
        self.assertEqual(m["n"], 3)                                            # a repeated id counts once
        self.assertEqual(m["S"], 44_000)
        self.assertEqual(m["R_main"], 134_000)
        self.assertEqual(m["R_sub"], 22_000)
        # call 1 is the start's arrival, not work (H1): (44k-44k) + (50k-44k); the subagent's calls above its own first (H2): 2k
        self.assertEqual((m["W_main"], m["W_sub"], m["W"]), (6_000, 2_000, 8_000))
        self.assertEqual(m["W_split"], 134_000 - 44_000 * 3 + 22_000)         # split.py's figure, kept for the record
        self.assertEqual(m["level"], "lean")
        self.assertEqual(m["out"], 10 + 10 + 99)
        self.assertTrue(m["warm"])                                             # call 1 read the start from the cache

    def test_a_cold_start_reads_nothing_at_call_1(self):
        with tempfile.TemporaryDirectory() as d:
            cold = usage(1, 40_000)
            cold["message"]["usage"].update(cache_read_input_tokens=0, cache_creation_input_tokens=39_999)
            write_jsonl(f"{d}/s.jsonl", [cold, usage(2, 40_500)])
            self.assertFalse(replay.measure(f"{d}/s.jsonl")["warm"])

    def test_full_levels(self):
        with tempfile.TemporaryDirectory() as d:
            for tools, level in ((["Artifact", "Bash"], "full-H"), (["mcp__claude-artifacts__x"], "full-L")):
                write_jsonl(f"{d}/s.jsonl", [{"type": "api-request-shape", "shape": {"tools": [{"name": t} for t in tools]}},
                                             usage(1, 10), usage(2, 11)])
                self.assertEqual(replay.measure(f"{d}/s.jsonl")["level"], level)

    def test_said_done_reads_the_last_own_reply_only(self):
        def msg(text, side=False):
            return {"type": "assistant", "isSidechain": side, "message": {"id": text, "content": [{"type": "text", "text": text}]}}
        with tempfile.TemporaryDirectory() as d:
            f = f"{d}/s.jsonl"
            write_jsonl(f, [msg("DONE early"), msg("now a question?")])
            self.assertFalse(replay.said_done(f))                                # the last reply decides
            write_jsonl(f, [msg("working"), msg("DONE: built it"), msg("a subagent asks?", True)])
            self.assertTrue(replay.said_done(f))                                 # a subagent's reply is not the session's
            write_jsonl(f, [msg("a question", False), msg("DONE from a subagent", True)])
            self.assertFalse(replay.said_done(f))
            write_jsonl(f, [msg("Summary.\nDONE: one line")])
            self.assertTrue(replay.said_done(f))                                 # at the start of any line
            for text in ("Is it done?", "I've done the change. Should I also update the receipt?", "Not done yet: two tests fail.",
                         "Done reading AGENTS.md. Which file?", "abandoned the story", "done"):
                write_jsonl(f, [msg(text)])
                self.assertFalse(replay.said_done(f), text)                      # a word in a sentence is not the signal
            write_jsonl(f, [{"type": "assistant", "message": {"id": "t", "content": [{"type": "tool_use", "name": "Bash"}]}}])
            self.assertFalse(replay.said_done(f))

    def test_failed_searches_give_the_query_and_removed_hits_sort_the_kinds(self):
        with tempfile.TemporaryDirectory() as d:
            f = f"{d}/s.jsonl"
            use = lambda i, q: {"type": "assistant", "message": {"id": i, "content": [
                {"type": "tool_use", "id": i, "name": "ToolSearch", "input": {"query": q}}]}}
            res = lambda i, t: {"type": "user", "message": {"content": [{"type": "tool_result", "tool_use_id": i, "content": t}]}}
            write_jsonl(f, [use("a", "select:Artifact"), res("a", "No matching deferred tools found"),
                            use("b", "notebook"), res("b", "Found 1 tool"), use("c", "jupyter"), res("c", "No matching deferred tools found")])
            self.assertEqual(replay.failed_searches(f), ["select:Artifact", "jupyter"])
        row = {"missing_tools": ["ToolSearch", "unnamed", "mcp__claude_ai_Gmail__send"], "failed_searches": ["select:Artifact", "jupyter"]}
        self.assertEqual(replay.removed_hits(row), ["mcp__claude_ai_Gmail__send", "select:Artifact"])
        self.assertEqual(replay.removed_hits({"missing_tools": ["ToolSearch", "unnamed", "Bash"], "failed_searches": ["jupyter"]}), [])

    def test_next_stops_when_the_start_was_not_the_side_drawn(self):
        self.next_stops_on("the start was not the side drawn")

    def test_next_stops_when_the_connectors_were_not_the_starts(self):
        self.next_stops_on("the connectors were not the start's")      # else a changed account burns every attempt (A1)

    def next_stops_on(self, why):
        import io, contextlib
        calls = []
        def fake_run(story, side, k, *a, **kw):
            calls.append((story, side, k))
            return {"id": "x", "excluded": why, "attempt": 1}
        saved = (replay.run_slot, replay.undone)
        replay.run_slot, replay.undone = fake_run, lambda rows=None: [("FIX-046", "full", 1), ("FIX-046", "full", 2)]
        try:
            with contextlib.redirect_stdout(io.StringIO()) as out:
                replay.main(["replay.py", "next", "--max", "4"])
        finally:
            replay.run_slot, replay.undone = saved
        self.assertEqual(len(calls), 1)
        self.assertIn("stopping", out.getvalue())

    def test_the_production_connectors_are_refused_by_a_hook_on_both_sides(self):
        with tempfile.TemporaryDirectory() as d:
            for side in ("lean", "full"):
                st = json.loads(Path(replay.make_settings(side, f"{d}/{side}.json", d)).read_text())
                pre = st["hooks"]["PreToolUse"][0]
                for name in ("mcp__claude_ai_Railway__redeploy", "mcp__claude_ai_Railway__set-variables", "mcp__claude_ai_Datadog__x",
                             "mcp__claude-artifacts__db_str_replace", "mcp__claude-artifacts__copy_asset",
                             "mcp__claude_ai_Google_Drive__create", "mcp__claude_ai_Claude_Docs__update", "Artifact", "ArtifactData"):
                    for fn in (re.search, re.fullmatch):                      # however Claude Code anchors a matcher
                        self.assertTrue(fn(pre["matcher"], name), name)
                for name in ("Bash", "Edit", "Read", "Write", "Agent", "ToolSearch", "Grep", "mcp__easel__chart",
                             "mcp__plugin_claude-platform_docs__search_docs"):
                    for fn in (re.search, re.fullmatch):
                        self.assertFalse(fn(pre["matcher"], name), name)
                run = subprocess.run(pre["hooks"][0]["command"], shell=True, input="{}", capture_output=True, text=True)
                self.assertEqual(run.returncode, 2)                              # exit 2 blocks the call
                self.assertIn("refused", run.stderr)

    def test_slug_and_transcript_lookup(self):
        self.assertEqual(replay.slug("/home/a.b/c_d"), "-home-a-b-c-d")
        with tempfile.TemporaryDirectory() as d:
            write_jsonl(f"{d}/projects/-x-y/one.jsonl", [usage(1, 5)])
            self.assertTrue(replay.transcript_of(d, "/x/y").endswith("one.jsonl"))
            self.assertIsNone(replay.transcript_of(d, "/x/z"))


def delta(added=(), removed=(), **kw):
    return {"type": "attachment", "attachment": {"type": "deferred_tools_delta", "addedNames": list(added),
                                                 "removedNames": list(removed)}, **kw}


class TestToolList(unittest.TestCase):
    A, B, C = "mcp__easel__chart", "mcp__claude_ai_Railway__get-logs", "mcp__claude_ai_Gmail__authenticate"

    def read(self, rows):
        with tempfile.TemporaryDirectory() as d:
            write_jsonl(f"{d}/s.jsonl", rows)
            return replay.tool_list(f"{d}/s.jsonl")

    def test_what_arrives_before_call_2_is_the_start(self):
        # call 1, then the connectors arrive (their size is in call 2's context, so in S), then work
        start, late = self.read([delta(["WebSearch"]), usage(1, 10), delta([self.A, self.B], ["ArtifactData"]),
                                 usage(2, 20), usage(3, 30)])
        self.assertEqual((start, late), ({"easel": 1, "claude_ai_Railway": 1}, {}))

    def test_what_arrives_or_goes_after_call_2_is_late(self):
        start, late = self.read([usage(1, 10), delta([self.A]), usage(2, 20), delta([self.B, "NotebookEdit"]),
                                 usage(3, 30), delta(removed=[self.A])])
        self.assertEqual(start, {"easel": 1})
        self.assertEqual(late, {"claude_ai_Railway": 1, "built-in": 1, "easel": 1})

    def test_a_list_repeated_after_a_compaction_is_no_change(self):
        _, late = self.read([usage(1, 10), delta([self.A, self.B]), usage(2, 20), usage(3, 30),
                             delta([self.A, self.B])])
        self.assertEqual(late, {})

    def test_a_connector_taken_away_and_back_is_late(self):
        _, late = self.read([usage(1, 10), delta([self.A]), usage(2, 20), delta(removed=[self.A]), usage(3, 30),
                             delta([self.A])])
        self.assertEqual(late, {"easel": 2})

    def test_a_subagents_list_and_calls_are_not_the_sessions(self):
        start, late = self.read([usage(1, 10), {**usage(8, 5), "isSidechain": True}, delta([self.C], isSidechain=True),
                                 delta([self.A]), usage(2, 20)])
        self.assertEqual((start, late), ({"easel": 1}, {}))      # the sidechain call did not close the start


class TestExclusion(unittest.TestCase):
    def test_a_run_whose_connectors_are_not_its_sides_start_is_left_out_and_uses_an_attempt(self):
        base = {"end": "stop", "measured": True, "n": 30, "W": 5, "commits": 1, "level_matches_side": True, "late_tools": {}}
        full = {**base, "side": "full", "level": "full-H", "servers": {s: 1 for s in replay.SERVERS["full"]}}
        lean = {**base, "side": "lean", "level": "lean", "servers": {"easel": 1}}
        self.assertIsNone(replay.exclusion(full))
        self.assertIsNone(replay.exclusion(lean))
        why = "the connectors were not the start's"
        short = {k: v for k, v in full["servers"].items() if k != "claude-artifacts"}      # trial 7
        self.assertEqual(replay.exclusion({**full, "servers": short}), why)
        self.assertEqual(replay.exclusion({**full, "servers": {**full["servers"], "claude_ai_Google_Drive": 3}}), why)
        self.assertEqual(replay.exclusion({**lean, "servers": {"easel": 1, "claude_ai_Railway": 1}}), why)
        self.assertEqual(replay.exclusion({**lean, "servers": {}}), why)
        for r in (full, lean):
            self.assertEqual(replay.exclusion({**r, "late_tools": {"claude_ai_Railway": 114}}), "the tool list changed after the start")
        # the session ran and spent, so the cap of three attempts bounds the re-runs
        rows = [{"story": "FIX-046", "side": "full", "k": 1, "excluded": e, "end": "stop"}
                for e in (why, "the tool list changed after the start")]
        self.assertEqual(replay.attempts("FIX-046", "full", 1, rows), 2)

    def test_rules(self):
        ok = {"end": "stop", "measured": True, "n": 30, "W": 5, "commits": 1, "level_matches_side": True, "level": "lean"}
        self.assertIsNone(replay.exclusion(ok))
        # the wrong start comes before every other reason, a limit or a stall included (L1)
        for end in ("limit", "stalled", "crash", "stop"):
            self.assertEqual(replay.exclusion({**ok, "end": end, "level_matches_side": False}), "the start was not the side drawn")
        self.assertEqual(replay.exclusion({**ok, "level": None, "level_matches_side": None}), "the start could not be read")
        for end, why in (("limit", "usage limit"), ("failure", "api failure"), ("crash", "crash"),
                         ("timeout", "timeout"), ("stalled", "stalled")):
            self.assertEqual(replay.exclusion({**ok, "end": end}), why)
        self.assertTrue(replay.exclusion({**ok, "n": 2}))
        self.assertTrue(replay.exclusion({**ok, "measured": False}))
        self.assertEqual(replay.exclusion({**ok, "W": 0}), "no task work measured")
        self.assertEqual(replay.exclusion({**ok, "commits": 0}), "nothing committed")
        self.assertTrue(replay.exclusion({**ok, "level_matches_side": False}))
        self.assertIsNone(replay.exclusion({**ok, "level_matches_side": None}))   # level unknown: counts


def row(story, side, k, w, **kw):
    return {"id": f"{story}-{side}-{k}", "story": story, "side": side, "k": k, "W": w, "n": 20, "seconds": 600,
            "tests": {"exit": 0}, "guards": {"g": 0}, "missing_tools": [], **kw}


class TestAnalysis(unittest.TestCase):
    def setUp(self):
        p = mock.patch.object(replay, "STORIES", {n: "x" for n in ("A", "B", "C", "D", "FIX-046")})
        p.start()
        self.addCleanup(p.stop)

    def rows(self, ratio, noise=1.0, stories=("A", "B", "C")):
        out = []
        for i, s in enumerate(stories):
            base = 1_000_000 * (i + 1)
            for k, f in ((1, 1 / noise), (2, noise)):
                out.append(row(s, "full", k, base * f))
                out.append(row(s, "lean", k, base * f * ratio))
        return out

    def test_d_sigma_and_n(self):
        a = replay.analyse(self.rows(1.05, noise=1.2))
        for d in a["d"].values():
            self.assertAlmostEqual(d, math.log(1.05), places=9)
        self.assertAlmostEqual(a["sigma"], abs(math.log(1.2 * 1.2)) / math.sqrt(2), places=9)
        self.assertEqual(a["N"], math.ceil(6.18 * a["sigma"] ** 2 / 0.0091))      # the 10% margin's formula
        self.assertEqual(a["sigma_df"], 6)

    def test_pass_when_the_upper_bound_is_under_the_margin(self):
        v, why, a = replay.verdict(self.rows(1.0, noise=1.02), planned=12)
        self.assertEqual(v, "passed", why)
        self.assertLess(a["upper95"], replay.MARGIN)
        self.assertAlmostEqual(replay.MARGIN, math.log(1.10))

    def test_fail_when_lean_does_more_work_than_the_ten_percent_margin(self):
        v, why, a = replay.verdict(self.rows(1.15, noise=1.02), planned=12)     # fine under the old 20%
        self.assertEqual(v, "failed")
        self.assertGreater(a["upper95"], replay.MARGIN)

    def test_an_excluded_lean_run_that_reached_for_a_removed_tool_still_counts_against_lean(self):
        rows = self.rows(1.0, noise=1.02)
        extra = dict(next(r for r in rows if r["side"] == "lean"), excluded="stalled",
                     missing_tools=["Artifact"])
        self.assertEqual(replay.verdict(rows + [extra], planned=12)[0], "failed")
        extra["excluded"] = "the start was not the side drawn"                    # says nothing about the start
        self.assertEqual(replay.verdict(rows + [extra], planned=12)[0], "passed")
        extra["excluded"], extra["check"] = "harness error", False
        self.assertEqual(replay.verdict(rows + [extra], planned=12)[0], "passed")

    def test_more_unfinished_lean_runs_than_full_runs_blocks_a_pass(self):
        rows = self.rows(1.0, noise=1.02)
        lean = dict(next(r for r in rows if r["side"] == "lean"), excluded="nothing committed")
        self.assertEqual(replay.verdict(rows + [lean], planned=12)[0], "failed")
        full = dict(next(r for r in rows if r["side"] == "full"), excluded="nothing committed")
        self.assertEqual(replay.verdict(rows + [lean, full], planned=12)[0], "passed")

    def test_without_a_planned_count_the_comparative_rule_still_applies(self):
        rows = self.rows(1.0, noise=1.02)
        next(r for r in rows if r["side"] == "lean")["missing_tools"] = ["ToolSearch"]
        self.assertEqual(replay.verdict(rows)[0], "failed")

    def test_the_removed_query_covers_the_other_connectors_keywords(self):
        for q in ("railway logs", "claude docs create", "google calendar", "platform docs search", "select:Artifact"):
            self.assertTrue(replay.removed_hits({"failed_searches": [q]}), q)
        self.assertFalse(replay.removed_hits({"failed_searches": ["notebook jupyter", "select:Read,Edit", "easel chart"]}))   # easel is in lean too (L7)

    def test_fail_on_a_missing_tool_error_in_a_lean_run_at_once(self):
        rows = self.rows(1.0, noise=1.02)
        rows[1]["missing_tools"] = ["Artifact"]
        self.assertEqual(replay.verdict(rows[:6], planned=12)[0], "failed")       # before the planned runs are done

    def test_a_nameless_slip_in_lean_waits_for_the_comparison_and_a_failed_search_for_a_removed_tool_does_not(self):
        rows = self.rows(1.0, noise=1.02)
        lean = next(r for r in rows if r["side"] == "lean")
        lean["missing_tools"] = ["ToolSearch"]
        self.assertNotEqual(replay.verdict(rows[:6], planned=12)[0], "failed")    # not at once: full may do it too
        self.assertEqual(replay.verdict(rows, planned=12)[0], "failed")           # lean-only once all runs are in
        lean["missing_tools"] = []
        lean["failed_searches"] = ["select:mcp__claude_ai_Gmail__authenticate"]
        self.assertEqual(replay.verdict(rows[:6], planned=12)[0], "failed")
        lean["failed_searches"] = ["notebook jupyter"]                             # not a removed kind
        self.assertNotEqual(replay.verdict(rows[:6], planned=12)[0], "failed")

    def test_fail_when_lean_passes_a_story_s_held_back_tests_less_often(self):
        rows = self.rows(1.0, noise=1.02)
        rows[1]["tests"] = {"exit": 1}
        self.assertEqual(replay.verdict(rows, planned=12)[0], "failed")

    def test_a_failure_in_both_sides_is_not_a_lean_only_failure(self):
        rows = self.rows(1.0, noise=1.02)
        rows[0]["tests"] = {"exit": 1}              # full run 1 of A fails
        rows[1]["tests"] = {"exit": 1}              # lean run 1 of A fails
        v, why, _ = replay.verdict(rows, planned=12)
        self.assertEqual(v, "passed", why)
        rows[3]["tests"] = {"exit": 1}              # a second lean failure: lean passes less often
        self.assertEqual(replay.verdict(rows, planned=12)[0], "failed")

    def test_guards_are_judged_per_story(self):
        rows = self.rows(1.0, noise=1.02)
        rows[5]["guards"] = {"g": 1}                # a lean run of story B fails a guard that passes for full
        self.assertEqual(replay.verdict(rows, planned=12)[0], "failed")

    def test_calls_and_time_more_than_ten_percent_above_full_fail_it(self):
        rows = self.rows(1.0, noise=1.02)
        for r in rows:
            if r["side"] == "lean":
                r["n"] = 23                          # 15% more calls
        v, why, _ = replay.verdict(rows, planned=12)
        self.assertEqual(v, "failed")
        self.assertTrue(any("mean n" in w for w in why))
        rows = self.rows(1.0, noise=1.02)
        for r in rows:
            if r["side"] == "lean":
                r["seconds"] = 700
        self.assertEqual(replay.verdict(rows, planned=12)[0], "failed")

    def test_undecided_until_the_planned_runs_and_the_stories_sigma_asks_for(self):
        rows = self.rows(1.0, noise=1.02)
        self.assertEqual(replay.verdict(rows[:8], planned=12)[0], "undecided")
        noisy = self.rows(1.0, noise=1.15)          # sigma about 0.2: N far above 3
        v, why, a = replay.verdict(noisy, planned=12)
        self.assertGreater(a["N"], 3)
        self.assertIn(v, ("undecided", "failed"))

    def test_above_the_cap_the_full_start_is_kept(self):
        v, why, a = replay.verdict(self.rows(1.0, noise=1.5), planned=12)
        self.assertGreater(a["N"], replay.N_CAP)
        self.assertEqual(v, "failed")
        self.assertTrue(any("parity cannot be proven" in w for w in why))

    def test_excluded_and_check_runs_do_not_count(self):
        rows = self.rows(1.0, noise=1.02)
        rows.append(row("A", "lean", 3, 1, excluded="timeout"))
        rows.append(row("A", "lean", 4, 1, check=True))
        self.assertEqual(len(replay.counted(rows)), 12)

    def test_the_accuracy_gates_wait_for_a_story_s_runs_but_a_missing_tool_does_not(self):
        rows = self.rows(1.0, noise=1.02)
        story_a = [r for r in rows if r["story"] == "A"]
        part = [r for r in story_a if (r["side"], r["k"]) in (("lean", 1), ("full", 1))]
        part[1]["tests"] = {"exit": 1}                       # lean 1 fails, full 1 passes: the story is not finished
        self.assertNotEqual(replay.verdict(part, planned=12)[0], "failed")
        self.assertIn("hold so far", " ".join(replay.verdict(part, planned=12)[1]))
        part[1]["missing_tools"] = ["Artifact"]
        self.assertEqual(replay.verdict(part, planned=12)[0], "failed")

    def test_a_missing_tool_that_full_runs_reach_for_too_is_not_the_start_s_fault(self):
        rows = self.rows(1.0, noise=1.02)
        for r in rows:
            r["missing_tools"] = ["ToolSearch"]              # the agent's own slip, on both sides
        self.assertEqual(replay.verdict(rows, planned=12)[0], "passed")
        next(r for r in rows if r["side"] == "lean")["missing_tools"] = ["ToolSearch", "Artifact"]
        self.assertEqual(replay.verdict(rows, planned=12)[0], "failed")

    def test_the_upper_bound_value_from_sigma_and_from_the_spread(self):
        # every story: full runs 1e6 x e^-s, e^+s; lean = full x e^d_i  -> sigma = s*sqrt(2), d_i as set
        stories = mock.patch.object(replay, "STORIES", {f"S{i}": "x" for i in range(3)})
        stories.start()
        self.addCleanup(stories.stop)

        def build(ds, s):
            out = []
            for i, d in enumerate(ds):
                for k, sign in ((1, -1), (2, 1)):
                    w = 1e6 * math.exp(sign * s)
                    out += [row(f"S{i}", "full", k, w), row(f"S{i}", "lean", k, w * math.exp(d))]
            return out
        a = replay.analyse(build([0.03, 0.03, 0.03], 0.02))
        sigma = 0.02 * math.sqrt(2) * math.sqrt(6 / 6)       # 6 cells of 2 runs: variance of (-s, +s) is 2 s^2
        self.assertAlmostEqual(a["sigma"], sigma, places=9)
        by_sigma = 0.03 + replay.tq(6) * sigma * math.sqrt(3 * 2 / 2 * 1) / 3
        self.assertAlmostEqual(a["upper95"], by_sigma, places=9)                  # the spread of the d's is zero here
        spread = replay.analyse(build([0.0, 0.0, 0.09], 0.001))                   # d's differ: the spread bound is larger
        sd = __import__("statistics").stdev([0.0, 0.0, 0.09])
        self.assertAlmostEqual(spread["upper95"], 0.03 + replay.tq(2) * sd / math.sqrt(3), places=9)

    def test_t_quantiles_between_table_entries_round_the_degrees_of_freedom_down(self):
        self.assertEqual(replay.tq(6), 1.943)
        self.assertEqual(replay.tq(11), replay.tq(10))        # larger t than the true one: conservative
        self.assertEqual(replay.tq(500), replay.tq(30))
        self.assertEqual(replay.tq(0), float("inf"))

    def test_more_stories_asked_for_is_undecided_with_the_number(self):
        rows = self.rows(1.0, noise=1.05)                     # sigma 0.069: N = 4 stories, 3 done
        v, why, a = replay.verdict(rows, planned=12)
        self.assertEqual(a["N"], 4)
        self.assertEqual(v, "undecided")
        self.assertIn("1 more", " ".join(why))

    def test_a_slot_counts_once_the_first_counted_row(self):
        rows = self.rows(1.0, noise=1.02)
        rows.append(row("A", "lean", 1, 9_999_999))                       # a later re-run never replaces a counted result (M5)
        self.assertEqual(len(replay.counted(rows)), 12)
        self.assertNotIn(9_999_999, [r["W"] for r in replay.counted(rows)])

    def test_rows_of_a_story_no_longer_in_the_plan_do_not_count(self):
        rows = self.rows(1.0, noise=1.02) + [row("OLD", "lean", 1, 5), row("OLD", "full", 1, 5)]
        self.assertEqual(len(replay.counted(rows)), 12)
        gone = row("OLD", "lean", 1, 5, excluded="x", missing_tools=["Artifact"])
        self.assertNotIn("Artifact", "".join(replay.verdict(rows + [gone], planned=12)[1]))

    def test_a_run_outside_the_run_is_not_an_attempt(self):
        rows = [row("A", "lean", 1, 5, excluded=e) for e in ("usage limit", "api failure", "harness error", "harness killed", "another account")]
        self.assertEqual(replay.attempts("A", "lean", 1, rows), 0)
        rows += [row("A", "lean", 1, 5, excluded=e) for e in ("crash", "stalled", "nothing committed")]
        self.assertEqual(replay.attempts("A", "lean", 1, rows), 3)

    def test_undecided_without_both_sides(self):
        self.assertEqual(replay.verdict([row("A", "lean", 1, 5)])[0], "undecided")

    def test_a_story_with_one_run_a_side_still_gives_a_bound_from_the_spread(self):
        rows = [row(s, side, 1, w) for s, f in (("A", 1.0), ("B", 1.0)) for side, w in
                (("full", 1e6 * f), ("lean", 1.02e6 * f))]
        a = replay.analyse(rows)
        self.assertIsNone(a["sigma"])
        self.assertIsNotNone(a["upper95"])


class TestOneRun(Repo):
    """The whole flow with a fake `claude` in a real tmux session: it writes a transcript, commits in
    the copy and fires the Stop hook it was given in --settings, then idles like an interactive session."""

    def fake(self, body, tools="['Bash']"):
        p = Path(self.tmp.name) / "claude"
        p.write_text(
            "#!/usr/bin/python3\nimport json, os, re, subprocess, sys, time\n"
            "if '--version' in sys.argv:\n    print('9.9.9 (fake)'); sys.exit(0)\n"
            "def transcript(n=5, final='DONE: built'):\n"
            "    d = os.environ['CLAUDE_CONFIG_DIR'] + '/projects/' + re.sub('[^A-Za-z0-9]', '-', os.getcwd())\n"
            "    os.makedirs(d, exist_ok=True)\n"
            f"    rows = [{{'type': 'api-request-shape', 'shape': {{'tools': [{{'name': t}} for t in {tools}]}}}}]\n"
            "    for i in range(1, n + 1):\n"
            "        rows.append({'type': 'assistant', 'message': {'id': 'm%d' % i, 'usage': {'input_tokens': 1,\n"
            "            'cache_read_input_tokens': 40000 + i * 1000, 'cache_creation_input_tokens': 0, 'output_tokens': 5},\n"
            "            'content': [{'type': 'text', 'text': final if i == n else 'working'}]}})\n"
            f"    full = {sorted(replay.SERVERS['full'])!r}\n"
            "    servers = ['easel'] if '--strict-mcp-config' in sys.argv else full\n"
            "    rows.insert(2, {'type': 'attachment', 'attachment': {'type': 'deferred_tools_delta',\n"
            "        'addedNames': ['mcp__%s__t' % x for x in servers], 'removedNames': []}})\n"
            "    open(d + '/s.jsonl', 'w').write(''.join(json.dumps(r) + '\\n' for r in rows))\n"
            "    return d + '/s.jsonl'\n"
            "def commit():\n"
            "    open('code.py', 'w').write('x = 2\\n')\n"
            "    subprocess.run('git add -A && git commit -qm built', shell=True, check=True)\n"
            "def hook(event, payload):\n"
            "    s = json.load(open(sys.argv[sys.argv.index('--settings') + 1]))\n"
            "    subprocess.run(s['hooks'][event][0]['hooks'][0]['command'], shell=True, input=json.dumps(payload), text=True, check=True)\n"
            + body)
        p.chmod(0o755)
        return str(p)

    def setup_patch(self, script):
        os.environ["CLAUDE_CONFIG_DIR"] = str(self.cfg)
        self.addCleanup(lambda: os.environ.pop("CLAUDE_CONFIG_DIR", None))
        replay._VERSION.clear()
        self.patch(SCRATCH=str(self.scratch), OUT=str(self.out), RESULTS=str(self.out / "results.jsonl"),
                   CHECKS=str(self.out / "checks.jsonl"), LOCK=str(self.out / "lock"), CLAUDE=script,
                   STORIES={"FIX-900": self.real}, GUARDS=[".stockai/bin/python"], POLL_S=0.2, SETTLE_S=0.2, NUDGE_IDLE_S=1.5,
                   TIMEOUT_S=120, TMUX_SOCKET=f'replaytest{os.getpid()}', PILOT_CONFIG=str(self.cfg))
        self.addCleanup(lambda: subprocess.run(['tmux', '-L', replay.TMUX_SOCKET, 'kill-server'], capture_output=True))

    def sessions(self):
        r = subprocess.run(["tmux", "-L", replay.TMUX_SOCKET, "ls"], capture_output=True, text=True)
        return [l for l in r.stdout.splitlines() if l.startswith("replay-")]

    GOOD = ("assert 'lean' not in os.getcwd() and 'full' not in os.getcwd()\n"
            "assert not [k for k in os.environ if k.startswith(('RAILWAY', 'CLAUDECODE'))]\n"
            "assert '--permission-mode' in sys.argv and 'Build this story' in sys.argv[-1]\n"
            "t = transcript()\ncommit()\nhook('Stop', {'transcript_path': t})\ntime.sleep(300)\n")

    def test_a_good_lean_run_is_measured_checked_recorded_and_everything_removed(self):
        self.setup_patch(self.fake(self.GOOD))
        r = replay.run_slot("FIX-900", "lean", 1, repo=str(self.repo))
        self.assertIsNone(r.get("error"), r)
        self.assertIsNone(r["excluded"], r)
        self.assertEqual((r["end"], r["n"], r["commits"], r["level"]), ("stop", 5, 1, "lean"))
        self.assertTrue(r["held_back_absent"])
        self.assertEqual(r["tests"]["exit"], 0)
        self.assertEqual(r["missing_tools"], [])
        self.assertEqual(r["claude"], "9.9.9 (fake)")
        self.assertEqual(r["entrypoint"], "interactive tmux")
        self.assertEqual(list(self.scratch.iterdir()), [])                       # the copy and its folder are gone
        self.assertEqual(self.sessions(), [])                                    # the session never outlives the run
        saved = [json.loads(x) for x in (self.out / "results.jsonl").read_text().splitlines()]
        self.assertEqual([x["id"] for x in saved], ["FIX-900-lean-1"])
        self.assertEqual(len(replay.counted(saved)), 1)
        self.assertEqual(sh(self.repo, "git", "rev-parse", "HEAD"), self.later)

    def test_a_session_that_pauses_without_done_is_nudged_after_the_idle_time_measured_and_excluded(self):
        body = ("t = transcript(final='a question?')\ncommit()\nhook('Stop', {'transcript_path': t})\n"
                "t0 = time.time()\nline = sys.stdin.readline()\nassert line.startswith('Continue until'), line\n"
                "assert time.time() - t0 > 2.0, 'nudged at once'\n"
                "t = transcript(7)\nhook('Stop', {'transcript_path': t})\ntime.sleep(300)\n")
        self.setup_patch(self.fake(body))
        r = replay.run_slot("FIX-900", "lean", 1, repo=str(self.repo))
        self.assertEqual((r["n"], r["said_done"], r["nudged"]), (7, True, True))   # not cut at the first Stop
        self.assertEqual(r["excluded"], "needed a nudge to finish")                # its wait and turn would be in W and seconds

    def test_a_pause_with_activity_is_not_nudged_and_a_run_that_says_done_is_not_marked_nudged(self):
        # a turn that waits for a background agent keeps writing; no nudge is sent (the fake would fail on any input)
        body = ("t = transcript(final='waiting for the agent')\ncommit()\nhook('Stop', {'transcript_path': t})\n"
                "d = t[:-6] + '/subagents'\nos.makedirs(d, exist_ok=True)\n"
                "for i in range(12):\n    open(d + '/a.jsonl', 'a').write('{}\\n'); time.sleep(0.3)\n"
                "t = transcript(6)\nhook('Stop', {'transcript_path': t})\ntime.sleep(300)\n")
        self.setup_patch(self.fake(body))
        r = replay.run_slot("FIX-900", "lean", 1, repo=str(self.repo))
        self.assertIsNone(r["excluded"], r)
        self.assertFalse(r["nudged"])
        self.assertEqual(r["n"], 6)

    def test_a_session_that_never_says_done_is_excluded_after_one_nudge_and_one_more_idle_time(self):
        body = ("t = transcript(final='a question?')\ncommit()\nhook('Stop', {'transcript_path': t})\n"
                "sys.stdin.readline()\ntime.sleep(0.5)\nhook('Stop', {'transcript_path': t})\ntime.sleep(300)\n")
        self.setup_patch(self.fake(body))
        r = replay.run_slot("FIX-900", "lean", 1, repo=str(self.repo))
        self.assertEqual((r["end"], r["said_done"], r["nudged"], r["excluded"]),
                         ("stop", False, True, "ended without saying DONE after a nudge"))

    def test_a_killed_harness_s_session_and_folder_are_cleaned_by_the_next_run(self):
        self.setup_patch(self.fake(self.GOOD))
        stale = self.scratch / "r0123456789"
        (stale / "StockAgent").mkdir(parents=True)
        for keep in ("notmine", "readme", "rbackup", "r1", "reports-old"):
            (self.scratch / keep).mkdir()
        tm = lambda n: subprocess.run(["tmux", "-L", replay.TMUX_SOCKET, "new-session", "-d", "-s", n, "sleep 300"], check=True)
        tm("replay-r0123456789")                    # its folder is here: the harness's own leftover
        tm("replay-rabcdef0123")                    # a live pilot's session (its folder is not in THIS scratch)
        tm("replay-other")
        for n in ("replay-rabcdef0123", "replay-other"):
            pass
        r = replay.run_slot("FIX-900", "lean", 1, repo=str(self.repo))
        self.assertIsNone(r["excluded"], r)
        self.assertFalse(stale.exists())
        self.assertEqual(sorted(x.name for x in self.scratch.iterdir()), ["notmine", "r1", "rbackup", "readme", "reports-old"])
        left = sorted(x.split(":")[0] for x in self.sessions())
        self.assertEqual(left, ["replay-other", "replay-rabcdef0123"])           # a test never ends a live pilot's session

    def test_a_run_killed_leaves_a_row_that_is_no_attempt_and_frees_the_lock(self):
        self.setup_patch(self.fake(self.GOOD))
        with mock.patch.object(replay, "prepare", side_effect=SystemExit(143)):
            with self.assertRaises(SystemExit):
                replay.run_slot("FIX-900", "lean", 1, repo=str(self.repo))
        rows = replay.load()
        self.assertEqual([r["excluded"] for r in rows], ["harness killed"])
        self.assertEqual(replay.attempts("FIX-900", "lean", 1, rows), 0)
        self.assertEqual(self.sessions(), [])
        fd = replay.take_lock()                                              # the lock was freed
        os.close(fd)

    def test_a_pilot_run_on_any_but_the_plans_account_starts_nothing(self):
        self.setup_patch(self.fake(self.GOOD))
        self.patch(PILOT_CONFIG="/the/plans/account")              # no row exists yet: the first run is bound too
        r = replay.run_slot("FIX-900", "lean", 1, repo=str(self.repo))
        self.assertEqual(r["excluded"], "another account")
        self.assertNotIn("n", r)                                             # nothing was started
        self.assertEqual(replay.attempts("FIX-900", "lean", 1, [r]), 0)

    def test_a_run_whose_connectors_are_not_the_plans_is_left_out_end_to_end(self):
        self.setup_patch(self.fake(self.GOOD))
        self.patch(SERVERS={**replay.SERVERS, "lean": frozenset({"easel", "another"})})
        r = replay.run_slot("FIX-900", "lean", 1, repo=str(self.repo))
        self.assertEqual(r["excluded"], "the connectors were not the start's", r)
        self.assertEqual(replay.counted([r]), [])

    def test_work_left_on_a_side_branch_is_not_judged_on_a_tree_without_it(self):
        body = ("t = transcript()\nsubprocess.run('git checkout -qb story/x', shell=True, check=True)\ncommit()\n"
                "subprocess.run('git checkout -q replay && git commit -qm records --allow-empty', shell=True, check=True)\n"
                "hook('Stop', {'transcript_path': t})\ntime.sleep(300)\n")
        self.setup_patch(self.fake(body))
        r = replay.run_slot("FIX-900", "lean", 1, repo=str(self.repo))
        self.assertEqual((r["commits"], r["commits_off_head"]), (1, 1), r)
        self.assertEqual(r["excluded"], "work committed off the checked-out branch")

    def test_work_on_a_side_branch_that_stays_checked_out_counts(self):
        body = ("t = transcript()\nsubprocess.run('git checkout -qb story/x', shell=True, check=True)\ncommit()\n"
                "hook('Stop', {'transcript_path': t})\ntime.sleep(300)\n")
        self.setup_patch(self.fake(body))
        r = replay.run_slot("FIX-900", "lean", 1, repo=str(self.repo))
        self.assertEqual((r["commits_off_head"], r["excluded"]), (0, None), r)

    def test_an_interrupted_run_is_never_a_counted_row(self):
        self.setup_patch(self.fake(self.GOOD))
        with mock.patch.object(replay, "quality", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                replay.run_slot("FIX-900", "lean", 1, repo=str(self.repo))
        rows = replay.load()
        self.assertEqual([r["excluded"] for r in rows], ["harness killed"])
        self.assertEqual(replay.counted(rows), [])

    def test_a_harness_error_after_the_session_ran_uses_an_attempt(self):
        self.setup_patch(self.fake(self.GOOD))
        with mock.patch.object(replay, "quality", side_effect=RuntimeError("boom")):
            r = replay.run_slot("FIX-900", "lean", 1, repo=str(self.repo))
        self.assertEqual((r["excluded"], replay.attempts("FIX-900", "lean", 1, [r])), ("harness error", 1))

    def test_a_counted_slot_is_not_run_again_by_hand(self):
        self.setup_patch(self.fake(self.GOOD))
        self.assertIn(("FIX-900", "lean", 1), replay.undone())              # open before it is counted
        good = {"story": "FIX-900", "side": "lean", "k": 1, "W": 5, "excluded": None}
        self.out.mkdir(parents=True, exist_ok=True)
        (self.out / "results.jsonl").write_text(json.dumps(good) + "\n")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = replay.main(["replay.py", "run", "FIX-900", "lean", "1"])
        self.assertEqual(code, 2)
        self.assertIn("counted or given up", out.getvalue())
        self.assertEqual(len(replay.load()), 1)

    def test_a_good_run_records_that_the_real_checkout_was_not_touched(self):
        self.setup_patch(self.fake(self.GOOD))
        r = replay.run_slot("FIX-900", "lean", 1, repo=str(self.repo))
        self.assertIs(r["main_checkout_changed"], False)

    def test_a_dialog_on_the_screen_is_never_typed_into(self):
        body = ("t = transcript(final='a question?')\ncommit()\nhook('Stop', {'transcript_path': t})\n"
                "print('Do you want to proceed?', flush=True)\nline = sys.stdin.readline()\n"
                "open('typed', 'w').write(line)\ntime.sleep(300)\n")
        self.setup_patch(self.fake(body))
        r = replay.run_slot("FIX-900", "lean", 1, repo=str(self.repo))
        self.assertEqual((r["end"], r["nudged"], r["excluded"]), ("stalled", False, "stalled"))

    def test_metadata_lines_written_while_idle_do_not_postpone_the_nudge(self):
        body = ("t = transcript(final='a question?')\ncommit()\nhook('Stop', {'transcript_path': t})\n"
                "import threading\n"
                "def noise():\n    while True:\n        open(t, 'a').write('{\"type\": \"cost-state\"}\\n'); time.sleep(0.3)\n"
                "threading.Thread(target=noise, daemon=True).start()\n"
                "sys.stdin.readline()\ntranscript(7)\nhook('Stop', {'transcript_path': t})\ntime.sleep(300)\n")
        self.setup_patch(self.fake(body))
        r = replay.run_slot("FIX-900", "lean", 1, repo=str(self.repo))
        self.assertTrue(r["nudged"], r)

    def test_work_resuming_after_a_stop_lifts_the_pause_and_the_stall_check_returns(self):
        body = ("t = transcript(final='a question?')\ncommit()\nhook('Stop', {'transcript_path': t})\n"
                "time.sleep(1)\nopen(t, 'a').write('x' * 6000 + '\\n')\ntime.sleep(300)\n")   # work resumed, then silence
        self.setup_patch(self.fake(body))
        self.patch(STALL_S=2)
        r = replay.run_slot("FIX-900", "lean", 1, repo=str(self.repo))
        self.assertEqual((r["end"], r["nudged"]), ("stalled", False))

    def test_a_subagent_at_work_is_not_a_stall(self):
        sub = ("t = transcript()\ncommit()\nd = t[:-6] + '/subagents'\nos.makedirs(d, exist_ok=True)\n"
               "for i in range(8):\n    open(d + '/a.jsonl', 'a').write('{}\\n'); time.sleep(0.4)\n"
               "hook('Stop', {'transcript_path': t})\ntime.sleep(300)\n")
        self.setup_patch(self.fake(sub))
        self.patch(STALL_S=1.5)
        r = replay.run_slot("FIX-900", "lean", 1, repo=str(self.repo))
        self.assertEqual(r["end"], "stop", r)

    def test_a_full_run_with_the_artifact_tool_counts_as_full(self):
        self.setup_patch(self.fake(self.GOOD, tools="['Bash', 'Artifact']"))
        r = replay.run_slot("FIX-900", "full", 1, repo=str(self.repo))
        self.assertIsNone(r["excluded"], r)
        self.assertEqual(r["level"], "full-H")
        self.assertTrue(r["level_matches_side"])

    def test_a_full_run_that_shows_a_lean_tool_list_is_excluded(self):
        self.setup_patch(self.fake(self.GOOD))
        r = replay.run_slot("FIX-900", "full", 1, repo=str(self.repo))
        self.assertEqual(r["excluded"], "the start was not the side drawn")

    def test_a_run_that_commits_nothing_is_excluded(self):
        self.setup_patch(self.fake("t = transcript()\nhook('Stop', {'transcript_path': t})\ntime.sleep(300)\n"))
        self.assertEqual(replay.run_slot("FIX-900", "lean", 1, repo=str(self.repo))["excluded"], "nothing committed")

    def test_a_usage_limit_and_other_stop_failures(self):
        self.setup_patch(self.fake("transcript()\nhook('StopFailure', {'error': 'rate_limit'})\ntime.sleep(300)\n"))
        r = replay.run_slot("FIX-900", "lean", 2, check=True, repo=str(self.repo))
        self.assertEqual(r["excluded"], "usage limit")
        self.assertTrue((self.out / "checks.jsonl").exists())                    # a trial is written apart
        self.assertFalse((self.out / "results.jsonl").exists())
        self.setup_patch(self.fake("transcript()\nhook('StopFailure', {'error': 'server_error'})\ntime.sleep(300)\n"))
        self.assertEqual(replay.run_slot("FIX-900", "lean", 1, repo=str(self.repo))["excluded"], "api failure")

    def test_a_session_that_ends_without_stopping_is_a_crash(self):
        self.setup_patch(self.fake("transcript()\ncommit()\nsys.exit(1)\n"))
        self.assertEqual(replay.run_slot("FIX-900", "lean", 1, repo=str(self.repo))["excluded"], "crash")

    def test_timeout_and_stall_end_the_session_and_clean_up(self):
        self.setup_patch(self.fake("time.sleep(300)\n"))
        r = replay.run_slot("FIX-900", "lean", 1, repo=str(self.repo), timeout=1)
        self.assertEqual(r["excluded"], "timeout")
        self.assertEqual(self.sessions(), [])
        self.assertEqual(list(self.scratch.iterdir()), [])
        self.patch(STALL_S=1)
        r = replay.run_slot("FIX-900", "lean", 1, repo=str(self.repo))
        self.assertEqual(r["excluded"], "stalled")
        self.assertEqual(self.sessions(), [])

    def test_the_folder_trust_question_is_answered(self):
        body = ("print('Do you trust the files in this folder?', flush=True)\nsys.stdin.readline()\n" + self.GOOD)
        self.setup_patch(self.fake(body))
        r = replay.run_slot("FIX-900", "lean", 1, repo=str(self.repo))
        self.assertIsNone(r["excluded"], r)

    def test_a_deselected_held_back_case_is_left_out_and_the_others_still_decide(self):
        with tempfile.TemporaryDirectory() as d:
            repo, dest = Path(d) / "repo", Path(d) / "copy"
            repo.mkdir()
            (dest / ".stockai/bin").mkdir(parents=True)
            py = dest / ".stockai/bin/python"                       # the project's own pytest
            py.write_text(f'#!/bin/sh\nexec {replay.REPO}/.stockai/bin/python "$@"\n')
            py.chmod(0o755)
            sh(repo, "git", "init", "-q", "-b", "main")
            (repo / "test_x.py").write_text("import pytest\n@pytest.mark.parametrize('v', [None, 1])\n"
                                            "def test_v(v):\n    assert v == 1\n")
            sh(repo, "git", "add", "-A")
            sh(repo, "git", "commit", "-qm", "real")
            sh(dest, "git", "init", "-q")
            facts = {"real": "HEAD", "tests": ["test_x.py"]}
            with mock.patch.object(replay, "GUARDS", []):
                self.assertNotEqual(replay.quality(str(repo), facts, str(dest))["tests"]["exit"], 0)
                q = replay.quality(str(repo), {**facts, "deselect": ["test_x.py::test_v[None]"]}, str(dest))
        self.assertEqual((q["tests"]["exit"], q["tests"]["passed"]), (0, 1))

    def test_a_hanging_held_back_test_is_a_failure_not_an_exclusion(self):
        self.setup_patch(self.fake(self.GOOD))
        (self.repo / ".stockai/bin/python").write_text("#!/bin/sh\nsleep 30\n")
        self.patch(TESTS_TIMEOUT_S=1, GUARD_TIMEOUT_S=1)
        r = replay.run_slot("FIX-900", "lean", 1, repo=str(self.repo))
        self.assertIsNone(r["excluded"], r)
        self.assertEqual(r["tests"]["exit"], "timeout")
        self.assertEqual(r["guards"][".stockai/bin/python"], "timeout")

    def test_a_second_run_at_once_is_refused_and_leaves_the_first_alone(self):
        self.setup_patch(self.fake(self.GOOD))
        fd = replay.take_lock()                                                 # a run is going
        try:
            r = replay.run_slot("FIX-900", "lean", 1, repo=str(self.repo))
            self.assertIn("another replay run", r["error"])
            self.assertEqual(list(self.scratch.iterdir()) if self.scratch.exists() else [], [])
            with self.assertRaises(RuntimeError):
                replay.take_lock()
        finally:
            os.close(fd)
        os.close(replay.take_lock())                                            # freed when its holder is gone

    def test_an_empty_or_stale_lock_file_blocks_nothing(self):
        self.setup_patch(self.fake(self.GOOD))
        self.out.mkdir()
        (self.out / "lock").write_text("")
        os.close(replay.take_lock())
        (self.out / "lock").write_text("garbage 999999999")
        os.close(replay.take_lock())

    def test_a_slot_outside_the_plan_is_refused(self):
        self.setup_patch(self.fake(self.GOOD))
        for bad in (("FIX-777", "lean", 1), ("FIX-900", "both", 1), ("FIX-900", "lean", 3)):
            with self.assertRaises(ValueError):
                replay.run_slot(*bad, repo=str(self.repo))

    def test_the_session_is_killed_when_the_harness_is_terminated(self):
        self.setup_patch(self.fake("time.sleep(300)\n"))
        script = f"import sys; sys.path.insert(0, {str(Path(replay.__file__).parent)!r}); import replay; " \
                 f"replay.SCRATCH={str(self.scratch)!r}; replay.OUT={str(self.out)!r}; replay.LOCK={str(self.out / 'lock')!r}; " \
                 f"replay.RESULTS={str(self.out / 'results.jsonl')!r}; replay.CLAUDE={replay.CLAUDE!r}; " \
                 f"replay.STORIES={{'FIX-900': {self.real!r}}}; replay.POLL_S=0.2; replay.TMUX_SOCKET={replay.TMUX_SOCKET!r}; replay.PILOT_CONFIG={str(self.cfg)!r}; " \
                 f"replay.run_slot('FIX-900', 'lean', 1, repo={str(self.repo)!r})"
        env = {**os.environ, "CLAUDE_CONFIG_DIR": str(self.cfg)}
        p = subprocess.Popen([sys.executable, "-c", script], env=env)
        import time
        for _ in range(100):                                                    # wait until the session is up
            if self.sessions():
                break
            time.sleep(0.2)
        self.assertTrue(self.sessions())
        p.terminate()
        p.wait(timeout=30)
        self.assertEqual(self.sessions(), [])
        self.assertEqual(list(self.scratch.iterdir()), [])


class TestSlots(unittest.TestCase):
    def test_excluded_slots_come_back_until_the_attempt_cap_and_are_then_given_up(self):
        rows = [{"story": "FIX-046", "side": "lean", "k": 1, "excluded": "crash"}]
        self.assertEqual(replay.undone(rows)[0], ("FIX-046", "lean", 1))          # tried once: again, in its place
        rows *= 3
        self.assertNotIn(("FIX-046", "lean", 1), replay.undone(rows))
        self.assertEqual(replay.given_up(rows), [("FIX-046", "lean", 1)])
        rows.append(row("FIX-046", "lean", 1, 5))                                 # a counted run settles it
        self.assertEqual(replay.given_up(rows), [])
        self.assertEqual(replay.exclusions([{"side": "lean", "story": "A", "excluded": "crash"}] * 2),
                         {"lean: crash": 2})

    def test_the_draw_keeps_its_first_slots_when_a_story_is_added(self):
        self.assertEqual(replay.draw(stories=("A", "B", "C", "D"))[:12], replay.draw(stories=("A", "B", "C")))


if __name__ == "__main__":
    unittest.main()
