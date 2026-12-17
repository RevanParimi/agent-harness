"""EFF-50: cost per accepted story (token_report.py --cost).

Run: python3 -B -m unittest discover -s /home/coder/project/autopilot/tests -p 'test_eff50.py'

An invented harness.db (the real schema, from agentlog.py) and an invented STATE.json. Every dollar
below is worked out by hand from the prices: opus 4/5/8/0.2/20 and sonnet 2/2.5/4/0.1/10 USD per
million tokens (fresh input, 5 minute write, 1 hour write, cache read, output).
"""
from __future__ import annotations

import json
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SOURCE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SOURCE))
import agentlog  # noqa: E402

OPUS, SONNET, HAIKU = "claude-opus-5-5", "claude-sonnet-5-5", "claude-haiku-5-5"
M = 1_000_000


def header(story: str, kind: str = "implement", lane: str = "light", status: str = "done") -> str:
    return f"### 2026-12-10 10:00 IST · {story} · {kind} · {lane} · {status}\nWhat I did\n"


class Box(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="eff50-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.db = sqlite3.connect(self.root / "harness.db")
        self.addCleanup(self.db.close)
        self.db.executescript(agentlog.TABLES)
        self.db.executemany("INSERT INTO prices VALUES (?,?,?,?,?,?,?)", agentlog.PRICES)
        self.db.execute("INSERT INTO meta VALUES ('last_collect', '2026-12-17T00:00:00Z')")
        self.tasks: dict[str, tuple[str, str]] = {}
        self.ids = 0

    def session(self, sid: str, calls: list, parent: str | None = None, kind: str = "phase",
                started: str = "2026-12-10T05:00:00Z", cost: float | None = None) -> None:
        """calls: (model, fresh input, 5 minute write, 1 hour write, cache read, output)."""
        row = dict(session_id=sid, parent_id=parent, kind="subagent" if parent else kind,
                   started=started, cost_usd=cost)
        self.db.execute(f"INSERT INTO sessions({','.join(row)}) VALUES ({','.join('?' * len(row))})", list(row.values()))
        for n, call in enumerate(calls, 1):
            self.db.execute("INSERT INTO calls VALUES (?,?,?,?,?,?,?,?,?,?)", (sid, f"c{n}", n, started, *call))

    def phase(self, sid: str, calls: list, says: str | None = None, kind: str = "story",
              started: str = "2026-12-10T05:00:00Z", cost: float | None = None) -> None:
        self.session(sid, calls, started=started, cost=cost)
        self.db.execute("INSERT INTO phases(run_id, session_id, started, kind) VALUES (?,?,?,?)",
                        (f"run-{sid}", sid, started, kind))
        if says:
            self.ids += 1
            self.db.execute("INSERT INTO qa(session_id, n, answer) VALUES (?,?,?)", (sid, self.ids, says))

    def report(self, *args: str, ok: bool = True) -> list[str]:
        self.db.commit()
        folder = self.root / "repo/docs/planning/PI-2026-09"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "STATE.json").write_text(json.dumps(
            {"tasks": [{"id": k, "status": s, "lane": lane} for k, (s, lane) in self.tasks.items()]}))
        done = subprocess.run(["python3", "-I", str(SOURCE / "token_report.py"), "--cost", *args],
                              capture_output=True, text=True, timeout=30,
                              env={"PATH": "/usr/bin:/bin", "HOME": str(self.root),
                                   "AUTOPILOT_DB": str(self.root / "harness.db"),
                                   "AUTOPILOT_REPO": str(self.root / "repo")})
        if ok:
            self.assertEqual(done.returncode, 0, done.stderr)
        return (done.stdout if ok else done.stderr).splitlines()

    def line(self, out: list[str], start: str) -> str:
        found = [x for x in out if x.strip().startswith(start)]
        self.assertEqual(len(found), 1, f"{start!r} in:\n" + "\n".join(out))
        return found[0].strip()


class Cost(Box):
    def two_stories(self):
        """FIX-901 (accepted): a sonnet build ($1: 10M cache read) with an opus check ($20: 1M output)
        and a second phase ($2: 1M fresh input). FIX-902 (not accepted): $4. No story: $8. Triage: $0.10."""
        self.tasks = {"FIX-901": ("done", "light"), "FIX-902": ("review_required", "light")}
        self.phase("build", [(SONNET, 0, 0, 0, 10 * M, 0)], header("FIX-901"))
        self.session("check", [(OPUS, 0, 0, 0, 0, M)], parent="build")
        self.phase("finish", [(SONNET, M, 0, 0, 0, 0)], header("FIX-901", "finish"))
        self.phase("open", [(OPUS, M, 0, 0, 0, 0)], header("FIX-902", status="review_required"))
        self.phase("lost", [(OPUS, 0, 0, M, 0, 0)])
        self.phase("triage", [(SONNET, 0, 0, 0, M, 0)], header("evening triage", "records"), kind="triage")

    def test_a_story_is_its_phases_and_their_subagents_and_only_accepted_ones_count(self):
        self.two_stories()
        out = self.report()
        self.assertIn("accepted stories: 1 · $23.00 median, $23.00 mean · 12.0M tokens median · 2.0 phases mean",
                      out)
        # loaded: 23 + 4 (not accepted) + 8 (no story) + 0.10 (triage), over 1 accepted story
        self.assertTrue(self.line(out, "loaded").endswith("$35.10"))
        self.assertEqual(self.line(out, "their tokens"),
                         "their tokens per story (mean): fresh input 1.00M, cache write 0.00M, "
                         "cache read 10.00M, output 1.00M")
        self.assertIn("1 stories not accepted $4.00 · 1 phases naming no story $8.00 · 1 triage phases $0.10",
                      self.line(out, "not in an accepted story"))

    def test_dollars_and_tokens_are_split_by_type_by_model_and_by_who(self):
        self.two_stories()
        out = self.report()
        # story phases only: $27 = build 1 + check 20 + finish 2 + open 4
        self.assertIn("all story phases (3, with subagents): $27.00, by token type:", out)
        self.assertEqual(self.line(out, "fresh input:"), "fresh input: $6.00 (22%) · 2.0M tokens")
        self.assertEqual(self.line(out, "cache write:"), "cache write: $0.00 (0%) · 0.0M tokens")
        self.assertEqual(self.line(out, "cache read:"), "cache read: $1.00 (4%) · 10.0M tokens")
        self.assertEqual(self.line(out, "output:"), "output: $20.00 (74%) · 1.0M tokens")
        self.assertEqual(self.line(out, "phase session, opus:"), "phase session, opus: $4.00 (15%) · 1.0M tokens")
        self.assertEqual(self.line(out, "phase session, sonnet:"), "phase session, sonnet: $3.00 (11%) · 11.0M tokens")
        self.assertEqual(self.line(out, "its subagents, opus:"), "its subagents, opus: $20.00 (74%) · 1.0M tokens")

    def test_the_five_minute_and_one_hour_writes_have_their_own_prices(self):
        self.tasks = {"FIX-901": ("done", "light")}
        self.phase("a", [(OPUS, 0, M, M, 0, 0)], header("FIX-901"))
        self.assertEqual(self.line(self.report(), "cache write:"), "cache write: $13.00 (100%) · 2.0M tokens")

    def test_each_whole_story_id_is_its_own_story(self):
        self.tasks = {k: ("done", "light") for k in ("HARNESS-UI-1", "PORT-UI-1", "UI-1")}
        for n, name in enumerate(self.tasks):
            self.phase(f"p{n}", [(SONNET, (n + 1) * M, 0, 0, 0, 0)], header(name))
        out = self.report("--each")
        for name, dollars in (("HARNESS-UI-1", "$2.00"), ("PORT-UI-1", "$4.00"), ("UI-1", "$6.00")):
            self.assertIn(dollars, self.line(out, f"{name}:"))
        self.assertIn("accepted stories: 3 ·", "\n".join(out))

    def test_workflow_says_the_lane_who_built_and_who_checked(self):
        self.tasks = {"FIX-901": ("done", "light"), "FIX-902": ("done", "decision"), "FIX-903": ("done", "light")}
        self.phase("a", [(SONNET, M, 0, 0, 0, 0)], header("FIX-901"))
        self.session("acheck", [(OPUS, M, 0, 0, 0, 0)], parent="a")
        self.phase("b", [(OPUS, M, 0, 0, 0, 0)], header("FIX-902", lane="decision path", status="review_required"))
        self.phase("c", [(OPUS, M, 0, 0, 0, 0)], header("FIX-902", "fresh review", "decision path"))
        self.phase("d", [(SONNET, M, 0, 0, 0, 0)], header("FIX-903"))
        self.session("dhaiku", [(HAIKU, M, 0, 0, 0, 0)], parent="d")        # a haiku helper is no opus check
        out = "\n".join(self.report())
        self.assertIn("light · sonnet builds · opus check: 1 ·", out)
        self.assertIn("decision · opus builds · fresh review: 1 ·", out)
        self.assertIn("light · sonnet builds · no second model: 1 ·", out)
        self.assertIn("  light: 2 ·", out)
        self.assertIn("  decision: 1 ·", out)

    def test_a_model_with_no_price_counts_tokens_and_is_said_not_guessed(self):
        self.tasks = {"FIX-901": ("done", "light")}
        self.phase("a", [(SONNET, M, 0, 0, 0, 0), (HAIKU, 3 * M, 0, 0, 0, 0)], header("FIX-901"))
        out = self.report()
        self.assertIn("accepted stories: 1 · $2.00 median, $2.00 mean · 4.0M tokens median", "\n".join(out))
        self.assertIn("calls of a model with no price: 1 (3.0M tokens)", self.line(out, "not counted above"))
        self.assertEqual(self.line(out, "phase session, haiku:"), "phase session, haiku: $0.00 (0%) · 3.0M tokens")

    def test_since_keeps_a_story_with_a_later_phase_and_counts_all_its_phases(self):
        self.tasks = {"FIX-901": ("done", "light"), "FIX-902": ("done", "light")}
        self.phase("old", [(SONNET, M, 0, 0, 0, 0)], header("FIX-902"), started="2026-12-01T05:00:00Z")
        self.phase("first", [(SONNET, M, 0, 0, 0, 0)], header("FIX-901"), started="2026-12-01T05:00:00Z")
        self.phase("later", [(SONNET, M, 0, 0, 0, 0)], header("FIX-901"), started="2026-12-10T05:00:00Z")
        out = "\n".join(self.report("--since", "2026-12-05 00:00"))
        self.assertIn("accepted stories: 1 · $4.00 median", out)
        self.assertNotIn("FIX-902", out)

    def test_the_summary_log_names_a_story_whose_reply_has_no_header_and_manual_work_is_apart(self):
        self.tasks = {"FIX-901": ("done", "light")}
        self.phase("a", [(SONNET, M, 0, 0, 0, 0)], "no header here")
        self.db.execute("INSERT INTO summaries(id, ts, title, run_id) VALUES ('s', '2026-12-10', "
                        "'FIX-901 · implement · light · done', 'run-a')")
        self.session("chat", [(OPUS, M, 0, 0, 0, 0)], kind="manual")
        out = self.report()
        self.assertIn("accepted stories: 1 · $2.00 median", "\n".join(out))
        self.assertIn("manual sessions $4.00", self.line(out, "not counted above"))

    def test_the_totals_are_checked_against_claude_codes_own(self):
        self.tasks = {"FIX-901": ("done", "light")}
        self.phase("a", [(SONNET, M, 0, 0, 0, 0)], header("FIX-901"), cost=6.0)
        self.session("acheck", [(OPUS, M, 0, 0, 0, 0)], parent="a")
        self.assertIn("1 phases, priced/own median 1.000", self.line(self.report(), "checked against"))

    def test_the_gaps_of_the_log_are_named(self):
        self.tasks = {"FIX-901": ("done", "light"), "FIX-950": ("done", "light")}
        self.phase("a", [(SONNET, M, 0, 0, 0, 0)], header("FIX-901"))
        self.db.execute("INSERT INTO phases(run_id, session_id, started, kind) VALUES ('gone', NULL, "
                        "'2026-12-10T05:00:00Z', 'story')")
        self.assertEqual(self.line(self.report(), "the log lacks"),
                         "the log lacks: 1 runner phases are linked to no session (0 'continue' sessions linked to no runner "
                         "phase, counted as phases) · 1 accepted stories with no phase")

    def test_where_the_tokens_come_from_follows_the_tool_that_grew_the_context(self):
        self.tasks = {"FIX-901": ("done", "light")}
        # the second call's context is 10,000 tokens more than the first: 100 the first call wrote, the
        # rest what reading a source file returned
        self.phase("a", [(SONNET, 0, 10_000, 0, 0, 100), (SONNET, 0, 10_100, 0, 10_000, 100),
                         (SONNET, 0, 0, 0, 20_100, 100)], header("FIX-901"))
        self.db.execute("INSERT INTO tools(session_id, tool_use_id, call_n, name, target, out_chars) VALUES "
                        "('a', 't', 1, 'Read', '/x/core/thing.py', 40000)")
        out = self.report()
        # by hand: 56,260 millionths of a dollar in all, which is what the three calls cost
        self.assertIn("ESTIMATE", self.line(out, "where it comes from"))
        self.assertIn("covers 100%", self.line(out, "where it comes from"))
        self.assertEqual(self.line(out, "the fixed start (first call):"), "the fixed start (first call): 48.0%")
        self.assertEqual(self.line(out, "read: source code:"), "read: source code: 46.2%")
        self.assertEqual(self.line(out, "output written:"), "output written: 5.3%")

    def test_no_log_says_so(self):
        self.db.close()
        (self.root / "harness.db").unlink()
        self.db = sqlite3.connect(":memory:")
        self.assertIn("no harness log", "\n".join(self.report(ok=False)))
        self.assertFalse((self.root / "harness.db").exists())         # read only: nothing is made


class Review(Box):
    """What the Opus check of the first build found (17 Dec 2026)."""

    def test_a_continue_session_no_phase_is_linked_to_is_a_phase_not_a_manual_chat(self):
        self.tasks = {"FIX-901": ("done", "light")}
        self.phase("a", [(SONNET, M, 0, 0, 0, 0)], header("FIX-901"))
        self.session("orphan", [(SONNET, 2 * M, 0, 0, 0, 0)], kind="manual")
        self.db.execute("INSERT INTO qa(session_id, n, question, answer) VALUES ('orphan', 1, 'continue', ?)",
                        (header("FIX-901"),))
        self.session("chat", [(SONNET, M, 0, 0, 0, 0)], kind="manual")
        self.db.execute("INSERT INTO qa(session_id, n, question, answer) VALUES ('chat', 1, 'how is it?', ?)",
                        (header("FIX-901"),))
        out = self.report()
        self.assertIn("accepted stories: 1 · $6.00 median", "\n".join(out))
        self.assertIn("2.0 phases mean", "\n".join(out))
        self.assertIn("manual sessions $2.00", self.line(out, "not counted above"))
        self.assertIn("1 'continue' sessions linked to no runner phase, counted as phases",
                      self.line(out, "the log lacks"))

    def test_bench_sessions_are_in_no_story_and_no_manual_sum_and_have_their_own_figure(self):
        self.tasks = {"FIX-901": ("done", "light")}
        self.phase("a", [(SONNET, M, 0, 0, 0, 0)], header("FIX-901"))
        self.session("chat", [(SONNET, M, 0, 0, 0, 0)], kind="manual")
        self.session("trial", [(OPUS, 2 * M, 0, 0, 0, 0)], kind="bench")
        self.db.execute("INSERT INTO qa(session_id, n, question, answer) VALUES ('trial', 1, 'continue', ?)",
                        (header("FIX-901"),))
        self.db.execute("INSERT INTO sessions(session_id, parent_id, kind, started) VALUES "
                        "('trial.sub', 'trial', 'bench', '2026-12-10T05:00:00Z')")
        self.db.execute("INSERT INTO calls VALUES ('trial.sub', 'x', 1, '2026-12-10T05:00:00Z', ?, ?, 0, 0, 0, 0)",
                        (OPUS, M))
        out = self.report()
        self.assertIn("accepted stories: 1 · $2.00 median", "\n".join(out))
        self.assertIn("1.0 phases mean", "\n".join(out))
        self.assertIn("manual sessions $2.00 · bench sessions $12.00", self.line(out, "not counted above"))
        self.assertIn("0 'continue' sessions linked to no runner phase", self.line(out, "the log lacks"))

    def test_a_watch_read_or_a_phase_naming_several_stories_is_charged_to_none(self):
        self.tasks = {"FIX-901": ("done", "light"), "FIX-902": ("done", "light")}
        self.phase("build", [(SONNET, M, 0, 0, 0, 0)], header("FIX-901"))
        self.phase("old", [(SONNET, M, 0, 0, 0, 0)], header("FIX-902"), started="2026-12-01T05:00:00Z")
        self.phase("watch", [(SONNET, 2 * M, 0, 0, 0, 0)], header("FIX-902-W1", "production read"))
        self.phase("both", [(SONNET, 3 * M, 0, 0, 0, 0)], header("watch reads (FIX-901-W1, FIX-902-W1)"))
        self.phase("pair", [(SONNET, 4 * M, 0, 0, 0, 0)], header("FIX-901 and FIX-902 backfills"))
        out = self.report("--since", "2026-12-05 00:00")
        self.assertIn("accepted stories: 1 · $2.00 median", "\n".join(out))
        self.assertIn("3 watch-read or several-story phases $18.00", self.line(out, "not in an accepted story"))
        self.assertTrue(self.line(out, "loaded").endswith("$20.00"))

    def test_an_opus_helper_of_an_opus_builder_is_not_a_check_and_a_fix_after_review_is_a_build(self):
        self.tasks = {"FIX-901": ("done", "light")}
        self.phase("a", [(SONNET, M, 0, 0, 0, 0)], header("FIX-901", "fix after the fresh review"))
        self.phase("b", [(OPUS, M, 0, 0, 0, 0)], header("FIX-901"))
        self.session("bhelp", [(OPUS, M, 0, 0, 0, 0)], parent="b")
        self.assertIn("light · opus+sonnet builds · no second model: 1 ·", "\n".join(self.report()))

    def test_a_second_review_is_a_review_and_fixing_review_findings_is_a_build(self):
        self.tasks = {"FIX-901": ("done", "light"), "FIX-902": ("done", "light")}
        self.phase("a", [(SONNET, M, 0, 0, 0, 0)], header("FIX-901"))
        self.phase("b", [(OPUS, M, 0, 0, 0, 0)], header("FIX-901", "second fresh review"))
        self.phase("c", [(SONNET, M, 0, 0, 0, 0)], header("FIX-902"))
        self.phase("d", [(OPUS, M, 0, 0, 0, 0)], header("FIX-902", "fix review findings"))
        out = "\n".join(self.report())
        self.assertIn("light · sonnet builds · fresh review: 1 ·", out)
        self.assertIn("light · opus+sonnet builds · no second model: 1 ·", out)

    def test_a_first_call_read_from_the_cache_is_priced_as_read(self):
        self.tasks = {"FIX-901": ("done", "light")}
        # half of the first call was already cached: it cost 5000*2.5 + 5000*0.1, not 10000*2.5
        self.phase("a", [(SONNET, 0, 5_000, 0, 5_000, 100), (SONNET, 0, 100, 0, 10_000, 100)], header("FIX-901"))
        self.assertIn("covers 100%", self.line(self.report(), "where it comes from"))

    def test_since_is_read_as_ist(self):
        self.tasks = {"FIX-901": ("done", "light"), "FIX-902": ("done", "light")}
        self.phase("a", [(SONNET, M, 0, 0, 0, 0)], header("FIX-901"), started="2026-12-04T19:00:00Z")  # 00:30 IST 5th
        self.phase("b", [(SONNET, M, 0, 0, 0, 0)], header("FIX-902"), started="2026-12-04T18:00:00Z")  # 23:30 IST 4th
        out = "\n".join(self.report("--since", "2026-12-05 00:00", "--each"))
        self.assertIn("FIX-901:", out)
        self.assertNotIn("FIX-902", out)

    def test_what_lands_early_beyond_the_tools_output_is_the_connectors(self):
        self.tasks = {"FIX-901": ("done", "light")}
        self.phase("a", [(SONNET, 0, 10_000, 0, 0, 100), (SONNET, 0, 6_100, 0, 10_000, 100)], header("FIX-901"))
        self.db.execute("INSERT INTO tools(session_id, tool_use_id, call_n, name, target, out_chars) VALUES "
                        "('a', 't', 1, 'Read', '/x/core/thing.py', 3500)")
        self.assertIn("connectors and reminders after the first call: ", "\n".join(self.report()))


if __name__ == "__main__":
    unittest.main()
