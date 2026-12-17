"""The harness log (owner, 10 Dec 2026). Throwaway folders only; made-up secrets."""
from __future__ import annotations

import contextlib
import gzip
import importlib.util
import io
import json
import os
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "agentlog.py"
USAGE = {"input_tokens": 2, "cache_creation_input_tokens": 1000, "cache_read_input_tokens": 50_000,
         "output_tokens": 100, "cache_creation": {"ephemeral_1h_input_tokens": 900}}


def ask(text, at, source="sdk", kind="human", **extra):
    return {"type": "user", "timestamp": at, "sessionId": "s", "origin": {"kind": kind}, "promptSource": source,
            "message": {"content": text}, **extra}


def say(ident, at, *blocks, out=100):
    return [{"type": "assistant", "timestamp": at, "effort": "high", "message": {
        "id": ident, "model": "claude-opus-5-5", "usage": {**USAGE, "output_tokens": out}, "content": [b]}} for b in blocks]


def text(t):
    return {"type": "text", "text": t}


class Log(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        spec = importlib.util.spec_from_file_location("agentlog_under_test", SRC)
        self.m = m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        m.AP = self.root / "ap"
        (m.AP / "runs").mkdir(parents=True)
        m.ACCOUNTS = {"a": self.root / "claude"}
        m.OWNER_LOG, m.SECRET_FILES = self.root / "SESSION_LOG.md", [self.root / "key"]
        (self.root / "key").write_text("plainvaluekey\n")
        self.dir = self.root / "claude/projects/-home-coder-project-StockAgent"
        self.dir.mkdir(parents=True)

    def write(self, name, rows, tail=""):
        path = self.dir / f"{name}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(r) + "\n" for r in rows) + tail)
        return path

    def collect(self, *args, rc=0):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            self.assertEqual(self.m.main(["collect", *args]), rc, out.getvalue())
        return out.getvalue()

    def rows(self, sql):
        db = sqlite3.connect(self.m.AP / "logs/harness.db")
        try:
            return db.execute(sql).fetchall()
        finally:
            db.close()

    SESSION = [
        ask("Is it up?", "2026-12-10T01:00:00.000Z"),
        *say("m1", "2026-12-10T01:00:05.000Z", text("Looking."),
             {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "cat x", "description": "Read x"}}),
        {"type": "user", "timestamp": "2026-12-10T01:00:07.500Z", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "t1", "is_error": True, "content": "PRIVATE OUTPUT"}]}},
        *say("m2", "2026-12-10T01:00:09.000Z", text("Yes, it is up.")),
        ask("<task-notification> done", "2026-12-10T01:05:00.000Z", "system", "task-notification"),
        ask("a reminder", "2026-12-10T01:05:01.000Z", isMeta=True),
    ]

    def test_a_session_becomes_calls_tools_and_questions_with_their_answers(self):
        self.write("s1", [*self.SESSION, {"type": "cost-state", "totalCostUSD": 1.25}])
        self.collect()
        self.assertEqual(self.rows("SELECT kind, account, calls, input, cache_write_5m, cache_write_1h, cache_read, output, "
                                   "context_first, tool_calls, tool_errors, cost_usd, effort FROM sessions"),
                         [("manual", "a", 2, 4, 200, 1800, 100_000, 200, 51_002, 1, 1, 1.25, "high")],
                         "a reply's blocks repeat its usage: counted once")
        self.assertEqual(self.rows("SELECT name, target, note, out_chars, error, seconds FROM tools"),
                         [("Bash", "cat x", "Read x", 14, 1, 2.5)])
        self.assertEqual(self.rows("SELECT asked_by, question, answer, calls FROM qa ORDER BY n"),
                         [("owner", "Is it up?", "Yes, it is up.", 2), ("system", "<task-notification> done", None, 0)])
        usd = (4 * 4 + 200 * 5 + 1800 * 8 + 100_000 * .2 + 200 * 20) / 1e6
        self.assertAlmostEqual(self.rows("SELECT sum(usd) FROM call_cost")[0][0], usd)
        self.assertFalse(b"PRIVATE OUTPUT" in (self.m.AP / "logs/harness.db").read_bytes())

    def test_collecting_again_never_doubles_and_a_longer_session_is_replaced(self):
        self.write("s1", self.SESSION)
        (self.m.AP / "autopilot.log").write_text("2026-12-10 06:00 IST  same line\n" * 2)
        self.m.OWNER_LOG.write_text("# x\n\n### 2026-12-10 06:22 IST · FIX-1 · done\nbody\n")
        self.collect(); self.assertIn("0 transcript(s) read", self.collect())
        self.write("s1", [*self.SESSION, *say("m3", "2026-12-10T01:06:00.000Z", text("Noted."))])
        self.collect(); self.collect("--all")
        self.assertEqual(self.rows("SELECT calls FROM sessions"), [(3,)])
        self.assertEqual(self.rows("SELECT answer FROM qa WHERE n = 2"), [("Noted.",)])
        self.assertEqual(self.rows("SELECT count(*) FROM events"), [(2,)], "two equal lines are two events")
        self.assertEqual(self.rows("SELECT ts, story, body FROM summaries"), [("2026-12-10T00:52:00Z", "FIX-1", "body")])

    def test_the_log_outlives_a_deleted_transcript_and_keeps_a_raw_copy(self):
        path = self.write("s1", self.SESSION)
        raw = path.read_bytes()
        os.utime(path, (time.time() - 90_000,) * 2)
        self.collect()
        path.unlink()
        self.collect()
        self.assertEqual(self.rows("SELECT count(*) FROM sessions"), [(1,)])
        self.assertEqual(gzip.decompress((self.m.AP / "logs/raw/a/s1.jsonl.gz").read_bytes()), raw)

    def test_a_half_written_line_is_counted_and_a_broken_file_stops_nothing(self):
        self.write("s1", self.SESSION, tail='{"type": "assist')
        self.write("s0", [{"type": "assistant", "timestamp": "x", "message": "not a dict"}])
        self.assertIn("1 failed", self.collect(rc=1))
        self.assertEqual(self.rows("SELECT session_id, bad_lines FROM sessions"), [("s1", 1)])
        self.assertIn("1 file(s) FAILED", self.m.status())
        self.write("s0", self.SESSION)
        self.collect()
        self.assertEqual(self.rows("SELECT count(*) FROM sources WHERE error IS NOT NULL"), [(0,)])

    def test_a_phase_its_runner_prompts_and_its_subagents(self):
        path = self.write("s1", [ask("continue", "2026-12-10T01:00:00.000Z", "typed"),
                                 ask("use B", "2026-12-10T01:01:00.000Z", "sdk")])
        self.write("s1/subagents/agent-1", say("x1", "2026-12-10T01:00:30.000Z", text("r")))
        self.write("old", [ask("continue", "2026-12-04T00:30:20.000Z", "typed")])
        runs = self.m.AP / "runs"
        for ident in ("1210-0630-p1", "1204-0600-p1"):
            (runs / f"{ident}.sh").write_text(""); (runs / f"{ident}.status").write_text("DONE\n")
        (runs / "1210-0630-p1.transcript").write_text(f"{path}\n")
        (self.m.AP / "autopilot.log").write_text(
            "2026-12-04 06:00 IST  phase 1 started: 1204-0600-p1 (Claude app: 'x')\n"
            "2026-12-10 06:30 IST  phase 1 started: 1210-0630-p1 (p0 FIX-9) on sonnet, effort high, full start, account a (Claude app: 'x')\n")
        self.collect()
        self.assertEqual(self.rows("SELECT run_id, session_id, status, model, effort, account, kind, linked FROM phases ORDER BY 1"),
                         [("1204-0600-p1", "old", "DONE", None, None, None, "story", "time"),
                          ("1210-0630-p1", "s1", "DONE", "sonnet", "high", "a", "p0", "transcript")])
        self.assertEqual(self.rows("SELECT session_id, kind, parent_id FROM sessions ORDER BY 1"),
                         [("old", "phase", None), ("s1", "phase", None), ("s1.agent-1", "subagent", "s1")])
        self.assertEqual(self.rows("SELECT question, asked_by FROM qa ORDER BY asked_at"),
                         [("continue", "runner"), ("continue", "runner"), ("use B", "owner")])

    def bench_folder(self, name, rows, kind="work"):
        """One session file in a scratch copy's transcript folder, named as Claude names it."""
        folder = self.root / f"claude/projects/-home-coder-{kind}-{name.split('/')[0]}-StockAgent"
        path = folder / f"{name.split('/', 1)[1]}.jsonl"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(r) + "\n" for r in rows))
        return path

    def results(self, *rows, file="bench-runs/results.jsonl"):
        path = self.m.AP / file
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps(r) + "\n" for r in rows))

    @staticmethod
    def one(ident, at):
        return [ask("continue", at, "sdk"), *say(ident, at, text("ok"))]

    def test_bench_sessions_are_collected_once_as_bench_and_named_by_run_and_step(self):
        a, b = "r0123456789", "rabcdef0123"
        # 12:52-13:35 IST is 07:22-08:05 UTC; the second run starts in the minute the first ends
        self.bench_folder(f"{a}/s1", self.one("a1", "2026-12-17T07:23:00.000Z"))
        self.bench_folder(f"{a}/s2", self.one("a2", "2026-12-17T07:40:00.000Z"))
        self.bench_folder(f"{a}/s2/subagents/agent-9", say("a3", "2026-12-17T07:41:00.000Z", text("r")))
        self.bench_folder(f"{b}/s3", self.one("b1", "2026-12-17T08:05:30.000Z"))
        self.bench_folder("check-FIX-046-lean-1/s4", self.one("c1", "2026-12-07T03:29:00.000Z"), kind="replay-scratch")
        self.write("work", self.one("w1", "2026-12-17T07:25:00.000Z"))
        row = dict(slot=["fault", "056-b", "A", 1], attempt=1, check=False, started="2026-12-17 12:52 IST",
                   finished="2026-12-17 13:35 IST", config=str(self.root / "claude"),
                   sessions=[{"step": "review 1"}, {"step": "fix 1"}], grade_usd=0.25)
        later = dict(row, slot=["fault", "056-b", "B", 1], started="2026-12-17 13:35 IST",
                     finished="2026-12-17 14:13 IST", sessions=[{"step": "review 1"}], grade_usd=None)
        other = dict(later, slot=["fault", "056-b", "C", 1], config=str(self.root / "claude-b"))
        self.results(row, later, other)
        self.results(dict(id="check-FIX-046-lean-1", started="2026-12-07 08:58 IST",
                          finished="2026-12-07 09:17 IST"), file="replay/checks.jsonl")
        self.collect(); self.collect("--all")
        self.assertEqual(self.rows("SELECT session_id, kind, parent_id FROM sessions ORDER BY 1"),
                         [("s1", "bench", None), ("s2", "bench", None), ("s2.agent-9", "bench", "s2"),
                          ("s3", "bench", None), ("s4", "bench", None), ("work", "manual", None)])
        self.assertEqual(self.rows("SELECT session_id, folder, run, step FROM bench ORDER BY 1"),
                         [("s1", a, "fault-056-b-A-1 a1", "review 1"), ("s2", a, "fault-056-b-A-1 a1", "fix 1"),
                          ("s3", b, "fault-056-b-B-1 a1", "review 1"),
                          ("s4", "check-FIX-046-lean-1", "check-FIX-046-lean-1", None)])
        self.assertEqual(self.rows("SELECT DISTINCT asked_by FROM qa WHERE session_id IN ('s1','s2','s3','s4')"),
                         [("bench",)])
        # by hand: 5 calls of 100 output at $20/M, 2 fresh at $4/M, 100 5 minute write at $5/M,
        # 900 hour write at $8/M, 50,000 read at $0.2/M: $0.019708 a call, plus $0.25 of grading
        line = self.m.status()
        self.assertIn("bench: 5 sessions in 3 runs, 0.3M tokens, $0.10 + $0.25 grading", line)
        self.assertNotIn("\n", line)

    def test_a_bench_folder_named_by_its_row_needs_no_time_and_an_unknown_one_is_left_unnamed(self):
        self.bench_folder("r1111111111/s1", self.one("a1", "2026-12-17T07:23:00.000Z"))
        self.bench_folder("r2222222222/s2", self.one("a2", "2026-12-18T07:23:00.000Z"))
        self.results(dict(slot=["build", "046", "A", 1], attempt=2, check=True, folder="r1111111111",
                          started="2026-01-01 00:00 IST", finished="2026-01-01 00:01 IST",
                          sessions=[{"step": "build"}, {"step": "check"}]))
        self.collect()
        self.assertEqual(self.rows("SELECT session_id, run, step FROM bench ORDER BY 1"),
                         [("s1", "build-046-A-1 a2 check", None), ("s2", None, None)])
        self.assertEqual(self.rows("SELECT kind FROM sessions ORDER BY session_id"), [("bench",), ("bench",)])

    def test_a_behaviour_trial_is_named_by_its_folder_and_never_by_its_start_minute(self):
        """Its row holds a start and a length but no end: two trials a minute apart both fit a session."""
        self.bench_folder("r3333333333/s1", self.one("a1", "2026-12-09T03:07:30.000Z"), kind="replay-scratch")
        self.bench_folder("r4444444444/s2", self.one("a2", "2026-12-09T03:13:30.000Z"), kind="replay-scratch")
        self.results(dict(label="trial", story="box-event", started="2026-12-09 08:37 IST", seconds=55),
                     dict(label="trial2", story="box-event", started="2026-12-09 08:43 IST", seconds=60,
                          folder="r4444444444"), file="behaviour/results.jsonl")
        self.collect()
        self.assertEqual(self.rows("SELECT session_id, run FROM bench ORDER BY 1"),
                         [("s1", None), ("s2", "behaviour-box-event-trial2")])

    def test_a_trial_is_named_when_its_row_arrives_and_keeps_the_name_when_the_row_is_gone(self):
        self.bench_folder("r0123456789/s1", self.one("a1", "2026-12-17T07:23:00.000Z"))
        self.collect()
        self.assertEqual(self.rows("SELECT run, step FROM bench"), [(None, None)])
        self.results(dict(slot=["fault", "056-b", "A", 1], attempt=1, folder="r0123456789", sessions=[{"step": "review 1"}]))
        self.collect()                                   # no transcript changed: the row alone names it
        self.assertEqual(self.rows("SELECT run, step FROM bench"), [("fault-056-b-A-1 a1", "review 1")])
        (self.m.AP / "bench-runs/results.jsonl").unlink()
        self.collect()
        self.assertEqual(self.rows("SELECT run, step FROM bench"), [("fault-056-b-A-1 a1", "review 1")])

    def test_a_damaged_results_row_is_passed_over_and_stops_nothing(self):
        self.bench_folder("r0123456789/s1", self.one("a1", "2026-12-17T07:23:00.000Z"))
        good = dict(slot=["fault", "056-b", "A", 1], attempt=1, folder="r0123456789", sessions=[{"step": "review 1"}],
                    grade_usd=0.5)
        bad = [dict(good, sessions=["review 1"]), dict(good, sessions=7), dict(good, slot=3), dict(good, grade_usd="0.5"),
               dict(good, sessions=[{"step": ["review", 1]}], grade_usd=None),
               {"config": 5, "started": "2026-12-17 12:52 IST", "finished": "2026-12-17 13:35 IST"}]
        self.results(good, *bad)
        self.collect()
        self.assertEqual(self.rows("SELECT run, step FROM bench"), [("fault-056-b-A-1 a1", "review 1")])
        self.assertIn("$0.50 grading", self.m.status())
        self.assertEqual(self.rows("SELECT count(*) FROM meta WHERE key = 'last_collect'"), [(1,)])

    def test_a_bench_session_is_never_taken_for_a_phase(self):
        self.bench_folder("r0123456789/s1", self.one("a1", "2026-12-04T00:30:20.000Z"))
        (self.m.AP / "runs/1204-0600-p1.sh").write_text("")
        (self.m.AP / "autopilot.log").write_text("2026-12-04 06:00 IST  phase 1 started: 1204-0600-p1 (Claude app: 'x')\n")
        self.collect()
        self.assertEqual(self.rows("SELECT session_id FROM phases"), [(None,)])
        self.assertEqual(self.rows("SELECT kind FROM sessions"), [("bench",)])

    def test_secrets_never_reach_the_file(self):
        secrets = ["plainvaluekey", "sk-ant-" + "a1B2" * 8, "ghp_" + "Ab12" * 9, "hunter2hunter2", "me.x@example.com",
                   "dPq7" * 12, "abc123def456ghi"]
        said = (f"key {secrets[0]} and {secrets[1]} {secrets[2]} PASSWORD={secrets[3]} mail {secrets[4]} "
                f"code {secrets[5]} Authorization: Bearer {secrets[6]}")
        self.write("s1", [ask(said, "2026-12-10T01:00:00.000Z"), *say("m", "2026-12-10T01:00:01.000Z", text(said), {
            "type": "tool_use", "id": "t", "name": "Bash", "input": {"command": said, "description": said}})])
        (self.m.AP / "autopilot.log").write_text(f"2026-12-10 06:00 IST  {said}\n")
        self.m.OWNER_LOG.write_text(f"### 2026-12-10 06:22 IST · {said}\n{said}\n")
        self.collect()
        held = (self.m.AP / "logs/harness.db").read_bytes()
        for s in secrets:
            self.assertFalse(s.encode() in held, s)
        logs = self.m.AP / "logs"
        self.assertEqual([oct(p.stat().st_mode & 0o777) for p in (logs, logs / "harness.db")], ["0o700", "0o600"])

    def test_ordinary_words_are_left_alone(self):
        keep = ("commit 9d11965af0c1e2d3b4a5968778695a4b3c2d1e0f tokens=200000 the token: was read; password reset; "
                "/home/coder/project/StockAgent/docs/planning/PI-2026-09/HANDOFF.md 9a81f4ff-1a8e-52f4-9716-00c97977f6d7")
        self.assertEqual(self.m.Redactor(files=[], env={})(keep), keep)

    def test_another_schema_is_refused_never_dropped(self):
        self.write("s1", self.SESSION); self.collect()
        db = sqlite3.connect(self.m.AP / "logs/harness.db")
        db.execute("UPDATE meta SET value = '99' WHERE key = 'schema'"); db.commit(); db.close()
        with self.assertRaises(RuntimeError):
            self.m.main(["collect"])
        self.assertEqual(self.rows("SELECT count(*) FROM sessions"), [(1,)])


if __name__ == "__main__":
    unittest.main()
