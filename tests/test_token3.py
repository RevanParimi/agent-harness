"""TOKEN-3: cost per accepted story.

Run: python3 -B -m unittest discover -s /home/coder/project/autopilot/tests

A fake HOME holds transcripts; a throwaway repository holds the commits and STATE.json.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_box_events import SOURCE, Sandbox
from test_token2 import TOOL_CALL, reply

ENV = {"PATH": "/usr/bin:/bin", "GIT_CONFIG_GLOBAL": "/dev/null", "GIT_CONFIG_NOSYSTEM": "1",
       "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
       "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}


def header(story: str, phase: str = "implement") -> str:
    return f"### 2026-12-05 19:16 IST · {story} · {phase} · light · done\n**What I did**\n- x"


def said(text: str) -> list[dict]:
    """A last reply holding `text`, costing 1M re-read."""
    rows = reply(f"final-{abs(hash(text))}", 1_001_000, out=1000)
    rows[0]["message"]["content"] = [{"type": "text", "text": text}]
    return rows


def wrote(text: str, path: str = "/home/coder/project/SESSION_LOG.md") -> list[dict]:
    rows = reply(f"tool-{abs(hash(text + path))}", 1_001_000, out=1000)
    rows[0]["message"]["content"] = [{"type": "tool_use", "name": "Bash",
                                      "input": {"command": f"cat >> {path} <<'E'\n{text}\nE"}}]
    return rows


class Box(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="token3-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.folder = self.root / "home/.claude/projects/-home-coder-project-StockAgent"
        self.other = self.root / "home/.claude-b/projects/-home-coder-project-StockAgent"
        self.repo = self.root / "repo"
        for folder in (self.folder, self.other, self.repo / "docs/planning/PI-2026-09"):
            folder.mkdir(parents=True)
        self.git("init", "-q", "-b", "main")

    # --- the fake box ---------------------------------------------------------------------------

    def git(self, *args: str, date: str = "2026-12-05T10:00:00+05:30") -> None:
        subprocess.run(["git", "-C", str(self.repo), *args], check=True, capture_output=True,
                       env={**ENV, "GIT_AUTHOR_DATE": date, "GIT_COMMITTER_DATE": date})

    def commit(self, subject: str, files: dict[str, str], **kw) -> None:
        for name, text in files.items():
            path = self.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text)
        self.git("add", "-A", **kw)
        self.git("commit", "-q", "-m", subject, **kw)

    def state(self, **status: str) -> None:
        tasks = [{"id": k.replace("_", "-"), "status": v} for k, v in status.items()]
        self.commit("docs: state", {"docs/planning/PI-2026-09/STATE.json": json.dumps({"tasks": tasks})})

    def session(self, name: str, *replies, first: str = "continue", folder: Path | None = None,
                began: str = "2026-12-05T08:00:00Z") -> None:
        rows = [{"type": "user", "timestamp": began, "message": {"content": first}}]
        for lines in replies:
            rows.extend(lines)
        ((folder or self.folder) / f"{name}.jsonl").write_text("".join(json.dumps(r) + "\n" for r in rows))

    def report(self, *args: str, repo: Path | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(["python3", "-I", str(SOURCE / "token_report.py"), "--stories", *args],
                              env={**ENV, "HOME": str(self.root / "home"),
                                   "AUTOPILOT_REPO": str(repo or self.repo)},
                              capture_output=True, text=True, timeout=30)

    def lines(self, *args: str) -> dict[str, str]:
        done = self.report(*args)
        self.assertEqual(done.returncode, 0, done.stderr)
        return {line.split(":")[0]: line for line in done.stdout.splitlines()}


class Stories(Box):
    # --- the tests ------------------------------------------------------------------------------

    def test_a_story_is_the_sum_of_all_its_phases_on_both_accounts_with_its_size(self):
        self.state(FIX_901="done", FIX_902="review_required")
        self.commit("fix: FIX-901 first part", {
            "core/a.py": "one\ntwo\n",
            "tests/unit/test_a.py": "def test_old():\n    pass\n\nasync def test_new():\n    pass\n",
            "docs/planning/PI-2026-09/HANDOFF.md": "record\n" * 50,
            "docs/architecture-map/model.json": "generated\n" * 50})
        self.commit("docs: FIX-901 second part, after FIX-902", {
            "core/a.py": "one\nthree\n",
            "tests/frontend/a.test.js": "test('a click', () => {});\n"})
        self.commit("fix: FIX-902", {"core/b.py": "b\n"})
        self.session("implement", reply("m1", 2_001_000, out=2000, blocks=3),
                     said(header("FIX-901")))
        self.session("review", reply("m2", 3_001_000, out=3000), said(header("FIX-901", "fresh review")),
                     folder=self.other)
        self.session("second", said(header("FIX-902")))
        self.session("chat", said(header("FIX-901")), first="how is FIX-901?")      # not a phase
        found = self.lines()
        # 2M + 1M + 3M + 1M re-read, a call written over three lines counted once; core/a.py and the
        # two test files; core/a.py 2 added, then 1 added and 1 removed; the tests 5 and 1.
        self.assertEqual(found["FIX-901"],
                         "FIX-901: 2 phases · re-read 7.0M · 4 calls · output 7K · 3 files · 10 lines"
                         " · 3 tests added · 2.3M per file · accepted")
        self.assertIn("FIX-902: 1 phase · re-read 1.0M", found["FIX-902"])
        self.assertIn("not accepted", found["FIX-902"])
        self.assertEqual(found["accepted stories"],
                         "accepted stories: 1 · median re-read per story 7.0M · by size 2.3M per file "
                         "changed (1 stories with files)")

    def test_a_moved_or_edited_test_is_not_a_new_one(self):
        self.commit("fix: seed", {"tests/unit/test_a.py": "def test_kept():\n    assert 1\n",
                                  "core/helpers.py": "x = 1\n"})
        self.state(FIX_903="done")
        (self.repo / "tests/unit/test_a.py").unlink()
        self.commit("fix: FIX-903 move", {
            "tests/unit/test_b.py": "def test_kept():\n    assert 2\n\ndef test_added():\n    pass\n",
            "core/helpers.py": "def test_connection():\n    pass\n"})      # not in a test file
        self.session("p", said(header("FIX-903")))
        self.assertIn("· 1 tests added ·", self.lines()["FIX-903"])

    def test_the_replys_header_wins_then_the_one_written_to_the_session_log(self):
        self.state(FIX_904="done", FIX_905="done", FIX_906="done")
        # an older story's header read back or quoted in an earlier call does not win over the reply
        self.session("a", wrote(header("FIX-905")), said(header("FIX-904")))
        self.session("b", wrote(header("FIX-905")), said("Done."))
        # a header written into another file is not this phase's summary
        self.session("c", wrote(header("FIX-906"), path="/tmp/notes.md"), said("Done."))
        done = self.report()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("FIX-904: 1 phase · re-read 2.0M", done.stdout)
        self.assertIn("FIX-905: 1 phase · re-read 2.0M", done.stdout)
        self.assertNotIn("FIX-906", done.stdout)
        self.assertIn("name no story in a summary header, in no line above: 1, re-read 2.0M: "
                      "05 Dec 13:30 c 2.0M", done.stdout)

    def test_since_keeps_the_stories_worked_on_since_then_whole(self):
        self.state(FIX_907="done", FIX_908="done")
        self.session("old", said(header("FIX-907")), began="2026-12-01T08:00:00Z")
        self.session("new", said(header("FIX-907")), began="2026-12-05T08:00:00Z")
        self.session("past", said(header("FIX-908")), began="2026-12-01T08:00:00Z")
        done = self.report("--since", "2026-12-04 00:00")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("FIX-907: 2 phases · re-read 2.0M", done.stdout)
        self.assertNotIn("FIX-908", done.stdout)
        self.assertIn("no files in this repository", done.stdout)

    def test_a_repository_that_cannot_be_read_is_said_not_reported_as_nothing_accepted(self):
        self.session("p", said(header("FIX-909")))
        done = self.report(repo=self.root / "nowhere")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("the repository cannot be read", done.stderr)
        self.assertEqual(done.stdout, "")


def tool(call: str, name: str, said, error: bool = False) -> list[dict]:
    """A tool call and the tool's answer."""
    rows = reply(f"call-{call}", 1_001_000)
    rows[0]["message"]["content"] = [{"type": "tool_use", "id": call, "name": name, "input": {}}]
    answer = {"type": "tool_result", "tool_use_id": call, "content": said}
    if error:
        answer["is_error"] = True
    return rows + [{"type": "user", "message": {"content": [answer]}}]


class LeanAB(Box):
    def side(self, name: str, side: str | None, *replies, folder: Path | None = None) -> None:
        self.session(name, *replies, folder=folder)
        if side:
            runs = self.root / "runs"
            runs.mkdir(exist_ok=True)
            (runs / f"id-{name}.lean").write_text(side + "\n")
            (runs / f"id-{name}.transcript").write_text(f"{(folder or self.folder) / name}.jsonl\n")

    def ab(self, *args: str) -> str:
        done = subprocess.run(["python3", "-I", str(SOURCE / "token_report.py"), *args],
                              env={**ENV, "HOME": str(self.root / "home"), "AUTOPILOT_REPO": str(self.repo),
                                   "AUTOPILOT_RUNS": str(self.root / "runs")},
                              capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def test_only_a_tools_own_refusal_counts_as_a_missing_tool(self):
        self.session("p", tool("a", "Artifact", "<tool_use_error>Error: No such tool available: Artifact"
                                "</tool_use_error>", error=True),
                     tool("b", "ToolSearch", "No matching deferred tools found"),
                     tool("c", "Skill", [{"type": "text", "text": "Unknown skill: engineering:debug"}], True),
                     # words in a file a phase read, and an ordinary failure, are not missing tools
                     tool("d", "Bash", "No matching deferred tools found"),
                     tool("e", "Read", "No such tool available: x"),
                     tool("f", "Bash", "Exit code 1\nNo such tool available", error=True))
        sub = self.folder / "p/subagents"
        sub.mkdir(parents=True)
        (sub / "agent-1.jsonl").write_text("".join(
            json.dumps(r) + "\n" for r in tool("g", "Artifact", "Error: No such tool available: Artifact", True)))
        out = self.ab("--phase", str(self.folder / "p.jsonl"))
        self.assertTrue(out.strip().endswith("· missing-tool errors 4"), out)

    def test_each_side_is_compared_by_size_and_mixed_stories_are_left_out(self):
        self.state(FIX_911="done", FIX_912="done", FIX_913="done", FIX_914="done")
        self.commit("fix: FIX-911", {"core/a.py": "a\n", "core/b.py": "b\n",
                                     "tests/unit/test_a.py": "def test_a():\n    pass\n"})
        self.commit("fix: FIX-912", {"core/c.py": "c\n"})
        self.commit("fix: FIX-913", {"core/d.py": "d\n"})
        self.commit("fix: FIX-914", {"core/e.py": "e\n"})
        self.side("lean1", "on", said(header("FIX-911")))                          # 1M over 3 files
        self.side("full1", "full", said(header("FIX-912")), folder=self.other)      # 1M over 1 file
        self.side("mix1", "on", said(header("FIX-913")))
        self.side("mix2", "full", said(header("FIX-913", "fresh review")))
        self.side("old", None, said(header("FIX-914")))                             # before the A/B
        self.side("late", "on", said(header("FIX-914")))
        out = self.ab("--ab").splitlines()
        self.assertEqual(out[0], "lean start: 3 phases, missing-tool errors 0 · median context at call 2 "
                                 "1001.0K · accepted stories with files 1 of 4 (FIX-911) · re-read 0.33M per file changed · tests added "
                                 "per story 1.0")
        self.assertEqual(out[1], "full start: 2 phases, missing-tool errors 0 · median context at call 2 "
                                 "1001.0K · accepted stories with files 1 of 4 (FIX-912) · re-read 1.00M per file changed · tests added "
                                 "per story 0.0")
        self.assertEqual(out[2], "in neither side (phases of both kinds, or from before the A/B): "
                                 "FIX-913, FIX-914")
        # owner, 6 Dec 2026: the cost bar is the start at call 2; cost per file is reported, not judged
        self.assertEqual(out[3], "lean starts 0.0K below full at call 2 (the card asks for at least 5K)")
        self.assertEqual(out[4], "lean costs 67% less per file changed (reported, not judged)")
        self.assertEqual(out[5], "ready to decide: no")
        stories = self.ab("--stories")
        self.assertIn("accepted · start lean", stories)
        self.assertIn("accepted · start full", stories)
        self.assertIn("accepted · start mixed", stories)

    def test_ready_only_when_each_side_has_four_accepted_stories_with_files(self):
        ids = [f"FIX-92{i}" for i in range(8)]
        self.state(**{i.replace("-", "_"): "done" for i in ids})
        for n, story in enumerate(ids):
            self.commit(f"fix: {story}", {f"core/{n}.py": "x\n"})
            if n < 7:
                self.side(f"s{n}", "on" if n % 2 == 0 else "full", said(header(story)))
        self.assertIn("ready to decide: no", self.ab("--ab"))
        self.side("s7", "full", said(header(ids[7])))
        self.assertIn("ready to decide: yes", self.ab("--ab"))

    def test_a_phase_run_with_no_ab_is_on_neither_side(self):
        self.state(FIX_931="done", FIX_932="done")
        self.commit("fix: FIX-931", {"core/a.py": "a\n"})
        self.commit("fix: FIX-932", {"core/b.py": "b\n"})
        self.side("before", "off", said(header("FIX-931")))      # a runner loaded with the A/B off
        self.side("full1", "full", said(header("FIX-932")))
        out = self.ab("--ab").splitlines()
        self.assertTrue(out[0].startswith("lean start: 0 phases"), out)
        self.assertTrue(out[1].startswith("full start: 1 phases"), out)
        self.assertIn("accepted stories with files 1 of 4 (FIX-932)", out[1])
        self.assertNotIn("FIX-931", "\n".join(out))
        self.assertNotIn("start", self.lines_of(self.ab("--stories"))["FIX-931"])

    def test_a_story_not_yet_accepted_is_counted_on_no_side(self):
        self.state(FIX_933="review_required")
        self.commit("fix: FIX-933", {"core/a.py": "a\n"})
        self.side("p", "on", said(header("FIX-933")))
        out = self.ab("--ab").splitlines()
        self.assertIn("1 phases", out[0])
        self.assertIn("accepted stories with files 0 of 4", out[0])
        self.assertNotIn("FIX-933", "\n".join(out))

    def test_each_side_names_its_missing_tools_and_its_start(self):
        self.side("p", "on",
                  reply("one", 40_000),
                  tool("a", "Artifact", "<tool_use_error>Error: No such tool available: Artifact."
                       "</tool_use_error>", error=True),
                  tool("b", "ToolSearch", "No matching deferred tools found"),
                  tool("c", "Skill", "Unknown skill: engineering:debug", error=True))
        self.side("q", "on", reply("one", 30_000), reply("two", 52_000), reply("three", 900_000))
        first = self.ab("--ab").splitlines()[0]
        self.assertIn("missing-tool errors 3 (Artifact x1, ToolSearch x1, engineering:debug x1)", first)
        # the second call of each phase: 1,001,000 and 52,000, whose median is 526,500
        self.assertIn("median context at call 2 526.5K", first)

    def test_the_last_story_header_stands_and_a_reply_without_one_does_not_erase_it(self):
        self.state(FIX_934="done", FIX_935="done")
        self.session("p", said(header("FIX-934") + "\n\n" + header("FIX-935")), said("Done."))
        out = self.lines_of(self.ab("--stories"))
        self.assertIn("FIX-935", out)
        self.assertNotIn("FIX-934", out)

    @staticmethod
    def lines_of(text: str) -> dict[str, str]:
        return {line.split(":")[0]: line for line in text.splitlines()}


class LeanRunner(Sandbox):
    def setUp(self):
        super().setUp()
        self.make_repo()
        self.quiet_log()
        (self.ap / "settings.json").write_text(json.dumps({"hooks": {"Stop": []}, "permissions": {"allow": ["x"]}}))
        for name in ("context_budget.py", "token_report.py", "hook.sh"):
            shutil.copy2(SOURCE / name, self.ap / name)
        (self.root / "proc").mkdir()                    # the box's own processes must not hold a test
        self.env["AUTOPILOT_PROC"] = str(self.root / "proc")

    def story(self, ident: str) -> None:
        state = self.repo / "docs/planning/PI-2026-09/STATE.json"
        state.write_text(json.dumps({"next_task": ident, "tasks": [
            {"id": "OPS-002", "status": "done"}, {"id": ident, "status": "todo", "lane": "light"}]}))

    def phases(self, *stories: str, lean: str | None = "ab") -> list[tuple[str, str]]:
        """Runs one phase per story; (recorded side, launcher) of each, in order."""
        if lean is None:                                # the value shipped in autopilot.sh
            self.env.pop("LEAN_START", None)
        else:
            self.env["LEAN_START"] = lean
        subprocess.run(["git", "-C", str(self.repo), "update-index", "--skip-worktree",
                        "docs/planning/PI-2026-09/STATE.json"], env=self.env, check=True)
        out = []
        for ident in stories:
            for old in (self.ap / "runs").iterdir():       # run ids repeat within a minute
                old.unlink()
            self.story(ident)
            (self.scen / "count").unlink(missing_ok=True)
            self.scenario("phase1.sh", "finish DONE")
            self.run_autopilot(max_phases=1)
            new = list((self.ap / "runs").glob("*.sh"))
            self.assertEqual(len(new), 1, self.runner_log())
            self.settings = [p.read_text() for p in (self.ap / "runs").glob("*.settings.json")] or getattr(self, "settings", [])
            record = new[0].with_suffix(".lean")
            out.append((record.read_text().strip() if record.exists() else None, new[0].read_text()))
        return out

    def test_stories_take_turns_and_a_story_keeps_its_side(self):
        got = self.phases("FIX-1", "FIX-2", "FIX-1", "FIX-3", "FIX-2")
        self.assertEqual([side for side, _ in got], ["on", "full", "on", "on", "full"])
        self.assertEqual((self.ap / "lean-ab.tsv").read_text(), "FIX-1\ton\nFIX-2\toff\nFIX-3\ton\n")

    def test_a_lean_phase_drops_the_unused_tools_and_keeps_the_hooks(self):
        (side, lean), (other, full) = self.phases("FIX-1", "FIX-2")
        self.assertIn("--strict-mcp-config --disallowedTools Artifact ArtifactData ArtifactComments", lean)
        self.assertIn(".settings.json", lean)
        made = json.loads(self.settings[0])
        self.assertEqual(made["enabledPlugins"], {"engineering@synced": False})
        self.assertEqual((made["hooks"], made["permissions"]), ({"Stop": []}, {"allow": ["x"]}))
        for text in (lean, full):                       # the prompt is still the last argument
            self.assertRegex(text, r'--append-system-prompt "\$\(cat "[^"]+"\)" "continue"\n')
        self.assertNotIn("--strict-mcp-config", full)
        self.assertNotIn("--disallowedTools", full)
        self.assertIn(f'--settings "{self.ap}/settings.json"', full)
        log = (self.ap / "autopilot.log").read_text()
        self.assertIn("lean start, account", log)
        self.assertIn("full start, account", log)

    def test_as_shipped_every_phase_starts_full_and_no_side_is_recorded(self):
        # TOKEN-3 closed 7 Dec 2026: TOKEN-5 did not prove parity, so the full start is kept.
        got = self.phases("FIX-1", "FIX-2", lean=None)
        self.assertEqual([side for side, _ in got], [None, None])
        for _, text in got:
            self.assertNotIn("--strict-mcp-config", text)
            self.assertNotIn("--disallowedTools", text)
            self.assertIn(f'--settings "{self.ap}/settings.json"', text)
        self.assertFalse((self.ap / "lean-ab.tsv").exists())

    def test_off_or_an_unknown_value_starts_as_before_and_records_no_side(self):
        for ident, value in (("FIX-1", "off"), ("FIX-2", "yes")):
            (side, text), = self.phases(ident, lean=value)
            self.assertIsNone(side, value)
            self.assertNotIn("--strict-mcp-config", text)
        self.assertFalse((self.ap / "lean-ab.tsv").exists())

    def test_on_makes_every_phase_lean(self):
        self.assertEqual([s for s, _ in self.phases("FIX-1", "FIX-2", lean="on")], ["on", "on"])
        self.assertFalse((self.ap / "lean-ab.tsv").exists())

    def test_settings_that_cannot_be_written_start_the_phase_as_before(self):
        (self.ap / "settings.json").write_text("not json")
        (side, text), = self.phases("FIX-1", lean="on")
        self.assertEqual(side, "full")
        self.assertNotIn("--strict-mcp-config", text)
        self.assertIn("could not be written", (self.ap / "autopilot.log").read_text())

    def test_the_ab_with_no_readable_story_starts_as_before_and_records_no_side(self):
        self.env["LEAN_START"] = "ab"
        state = self.repo / "docs/planning/PI-2026-09/STATE.json"
        subprocess.run(["git", "-C", str(self.repo), "update-index", "--skip-worktree",
                        "docs/planning/PI-2026-09/STATE.json"], env=self.env, check=True)
        state.write_text("not json")
        self.scenario("phase1.sh", "finish NOTHING_LEFT")
        self.run_autopilot(max_phases=1)
        self.assertEqual(list((self.ap / "runs").glob("*.lean")), [])
        self.assertFalse((self.ap / "lean-ab.tsv").exists())
        self.assertIn("full start, account", (self.ap / "autopilot.log").read_text())

    def test_a_phases_meter_line_says_when_it_started_lean_and_only_then(self):
        for value, said_lean in (("on", True), ("off", False)):
            for old in (self.ap / "runs").glob("*"):
                old.unlink()
            (self.scen / "count").unlink(missing_ok=True)
            self.env["LEAN_START"] = value
            self.scenario("phase1.sh", TOOL_CALL + "tool_call 40000 >/dev/null; finish NOTHING_LEFT")
            self.run_autopilot(max_phases=1)
            (meter,) = (self.ap / "runs").glob("*.meter")
            self.assertEqual("· lean start" in meter.read_text(), said_lean, meter.read_text())


if __name__ == "__main__":
    unittest.main()
