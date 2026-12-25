"""The estimator's data (HARNESS-8): an invented harness log, invented task lists, no real data."""
import gzip
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import est_data as E  # noqa: E402

SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE sources(path TEXT PRIMARY KEY, size INTEGER, mtime REAL, read_at TEXT, error TEXT);
CREATE TABLE sessions(session_id TEXT PRIMARY KEY, parent_id TEXT, account TEXT, kind TEXT, run_id TEXT, project TEXT,
  started TEXT, ended TEXT, model TEXT, effort TEXT, version TEXT, branch TEXT, calls INTEGER, input INTEGER,
  cache_write_5m INTEGER, cache_write_1h INTEGER, cache_read INTEGER, output INTEGER, context_first INTEGER,
  context_peak INTEGER, tool_calls INTEGER, tool_errors INTEGER, cost_usd REAL, bad_lines INTEGER, collected_at TEXT);
CREATE TABLE calls(session_id TEXT, call_id TEXT, n INTEGER, ts TEXT, model TEXT, input INTEGER, cache_write_5m INTEGER,
  cache_write_1h INTEGER, cache_read INTEGER, output INTEGER);
CREATE TABLE tools(session_id TEXT, tool_use_id TEXT, call_n INTEGER, ts TEXT, name TEXT, target TEXT, note TEXT,
  in_chars INTEGER, out_chars INTEGER, error INTEGER, seconds REAL);
CREATE TABLE qa(session_id TEXT, n INTEGER, asked_at TEXT, asked_by TEXT, question TEXT, answered_at TEXT, answer TEXT,
  calls INTEGER);
CREATE TABLE phases(run_id TEXT PRIMARY KEY, session_id TEXT, started TEXT, ended TEXT, status TEXT, model TEXT,
  effort TEXT, account TEXT, kind TEXT, handed_over INTEGER, p0 TEXT, linked TEXT);
CREATE TABLE summaries(id TEXT PRIMARY KEY, ts TEXT, title TEXT, story TEXT, run_id TEXT, body TEXT);
CREATE TABLE prices(model TEXT PRIMARY KEY, input REAL, cache_write_5m REAL, cache_write_1h REAL, cache_read REAL,
  output REAL, note TEXT);
"""


def at(minute, second=0):
    """A time on one invented day, minutes after 10:00."""
    total = 10 * 3600 + minute * 60 + second
    return f"2030-01-01T{total // 3600:02d}:{total % 3600 // 60:02d}:{total % 60:02d}Z"


class Log:
    """An invented harness.db, one session at a time."""

    def __init__(self, path):
        self.path = path
        self.db = sqlite3.connect(path)
        self.db.executescript(SCHEMA)

    def session(self, sid, kind="phase", parent=None, model="claude-sonnet-9", effort="high", started=at(0)):
        self.db.execute("INSERT INTO sessions(session_id, parent_id, kind, started, model, effort) VALUES (?,?,?,?,?,?)",
                        (sid, parent, kind, started, model, effort))

    def call(self, sid, n, ts, tokens=(10, 0, 100, 1000, 200), model="claude-sonnet-9"):
        self.db.execute("INSERT INTO calls VALUES (?,?,?,?,?,?,?,?,?,?)", (sid, f"{sid}-{n}", n, ts, model, *tokens))

    def tool(self, sid, ident, call_n, ts, name="Bash", target="ls", note="", seconds=1.0):
        self.db.execute("INSERT INTO tools VALUES (?,?,?,?,?,?,?,0,0,0,?)",
                        (sid, ident, call_n, ts, name, target, note, seconds))

    def ask(self, sid, n, asked_at, by="runner", question="continue", answered_at=None, answer=None):
        self.db.execute("INSERT INTO qa VALUES (?,?,?,?,?,?,?,0)",
                        (sid, n, asked_at, by, question, answered_at, answer))

    def phase(self, run, sid, started=at(0), kind="story"):
        self.db.execute("INSERT INTO phases(run_id, session_id, started, kind) VALUES (?,?,?,?)", (run, sid, started, kind))

    def done(self):
        self.db.commit()
        self.db.close()


def header(task, what="implement"):
    return f"### 2030-01-01 10:00 IST · {task} · {what} · light · done"


class Units(unittest.TestCase):
    def test_work_units_weigh_the_four_counts(self):
        # fresh x1, cache write 5 min x1.25, 1 h x2, cache read x0.05, output x5, per million
        self.assertAlmostEqual(E.units((1_000_000, 1_000_000, 1_000_000, 1_000_000, 1_000_000)), 9.3)


class Intervals(unittest.TestCase):
    def test_union_and_subtract(self):
        self.assertEqual(E.union([(5, 7), (0, 2), (1, 3)]), [(0, 3), (5, 7)])
        self.assertEqual(E.subtract([(0, 10)], [(2, 4), (6, 20)]), [(0, 2), (4, 6)])


class Edits(unittest.TestCase):
    def test_what_counts_as_a_deliverable_edit(self):
        yes = [("Edit", "/w/app/thing.py"), ("Write", "/w/docs/design.md"),
               ("Bash", "cd /w; python3 - <<'E' p='app/thing.py' s=open(p).read()"),
               ("Bash", "cat > web/page.js <<'EOF' x"), ("Bash", "sed -i 's/a/b/' core/rules.py")]
        no = [("Edit", "/w/docs/planning/STATE.json"), ("Bash", "cat >> /w/SESSION_LOG.md <<'EOF'"),
              ("Bash", "cat > /tmp/x/scratch.py <<'EOF'"), ("Bash", "grep -rn foo core/rules.py"),
              ("Read", "/w/app/thing.py"), ("Bash", "sed -i 's/todo/doing/' STEPS.md")]
        for name, target in yes:
            self.assertTrue(E.is_edit(name, target), target)
        for name, target in no:
            self.assertFalse(E.is_edit(name, target), target)

    def test_only_a_wait_for_someone_else_is_waiting(self):
        lock = [('ps -eo args | grep -c [p]ytest; sleep 540', ""),
                ("flock -w 900 /x/suite.lock -c true", ""), ("bash /tmp/x.sh", "Wait for no suite to be running")]
        for target, note in lock:
            self.assertEqual(E.waiting("Bash", target, note or "Wait"), "lock", target)
        self.assertEqual(E.waiting("Bash", "sleep 60; tmux has-session -t other", ""), "idle")
        # sleeping while its own run works is that run at work
        for target, note in (("sleep 585; date", ""), ("sleep 5; grep -q OK out.txt", ""),
                             ("bash /tmp/x/wait.sh", "Wait for the test run to report")):
            self.assertIsNone(E.waiting("Bash", target, note), target)
        # a command that first waits its turn and then does the work is work, when its description says so
        self.assertIsNone(E.waiting("Bash", "cd /w; sleep 30; pytest", "Run the full suite"))
        self.assertIsNone(E.waiting("Bash", "python3 -m pytest -q", "Run the tests"))


class Timeline(unittest.TestCase):
    def segments(self, calls, tools=(), qa=(), marks=()):
        return E.timeline([dict(n=n, ts=E.seconds_of(ts), output=out) for n, ts, out in calls],
                          [dict(id=i, call_n=c, ts=E.seconds_of(ts), name=name, target=target, note="", seconds=s)
                           for i, c, ts, name, target, s in tools],
                          [dict(asked_at=E.seconds_of(a), by=by, question=q, answered_at=None) for a, by, q in qa],
                          [E.seconds_of(m) for m in marks])

    def total(self, segments, cls):
        return sum(b - a for a, b, c, _ in segments if c == cls)

    def test_model_time_runs_from_the_last_result_to_the_next_reply(self):
        got = self.segments([(1, at(1), 100), (2, at(2, 30), 100)], [("t1", 1, at(1), "Bash", "ls", 60)],
                            [(at(0), "runner", "continue")])
        self.assertEqual(self.total(got, "model"), 60 + 30)
        self.assertEqual(self.total(got, "tool"), 60)
        self.assertEqual(sum(self.total(got, c) for c in ("lock", "limit", "owner", "idle")), 0)

    def test_a_loop_on_the_suite_is_waiting_for_the_lock(self):
        got = self.segments([(1, at(0), 100), (2, at(10), 100)],
                            [("t1", 1, at(0), "Bash", "sleep 590; ps -eo args | grep -c [g]uarded_suite", 600)])
        self.assertEqual(self.total(got, "lock"), 600)
        self.assertEqual(self.total(got, "tool"), 0)

    def test_a_gap_with_a_limit_mark_is_the_limit(self):
        got = self.segments([(1, at(0, 10), 100), (2, at(40, 10), 100)], qa=[(at(0), "runner", "continue"),
                                                                             (at(40), "runner", "continue")],
                            marks=[at(1)])
        self.assertEqual(self.total(got, "limit"), 40 * 60 - 10)
        self.assertEqual(self.total(got, "model"), 20)

    def test_a_gap_before_the_owner_writes_is_the_owner(self):
        got = self.segments([(1, at(0, 10), 100), (2, at(20, 10), 100)],
                            qa=[(at(0), "owner", "do it"), (at(20), "owner", "go on")])
        self.assertEqual(self.total(got, "owner"), 20 * 60 - 10)

    def test_a_session_left_open_is_not_the_task_waiting(self):
        calls = [(1, at(0, 10), 100), (2, at(300, 10), 100)]
        late = self.segments(calls, qa=[(at(0), "owner", "do it"), (at(300), "owner", "archive this")])
        self.assertEqual(self.total(late, "open"), 300 * 60 - 10)
        self.assertEqual(self.total(late, "owner"), 0)

    def test_a_long_file_tool_is_a_permission_wait(self):
        got = self.segments([(1, at(0), 100)], [("t1", 1, at(0), "Read", "/w/a.py", 3600)])
        self.assertEqual(self.total(got, "owner"), 3599)
        self.assertEqual(self.total(got, "tool"), 1)

    def test_a_background_suite_is_work_and_a_background_wait_is_not(self):
        note = "<task-notification> <tool-use-id>toolu_bg</tool-use-id>"
        calls = [(1, at(0, 10), 100), (2, at(30, 10), 100)]
        prompts = [(at(0), "runner", "continue"), (at(30), "system", note)]
        suite = self.segments(calls, [("toolu_bg", 1, at(0, 10), "Bash", "run the guarded_suite.py", 1)], prompts)
        self.assertEqual(self.total(suite, "tool"), 30 * 60 - 10)
        loop = self.segments(calls, [("toolu_bg", 1, at(0, 10), "Bash", "sleep 1800; tmux has-session -t x", 1)], prompts)
        self.assertEqual(self.total(loop, "tool"), 0)
        self.assertEqual(self.total(loop, "idle"), 30 * 60 - 10)

    def test_the_limit_message_does_not_stretch_the_call_before_it(self):
        got = E.timeline([dict(n=1, ts=E.seconds_of(at(0, 10)), output=100)], [],
                         [dict(asked_at=E.seconds_of(at(0)), by="runner", question="continue",
                               answered_at=E.seconds_of(at(30)))], [E.seconds_of(at(30))])
        self.assertEqual(sum(b - a for a, b, c, _ in got if c == "model"), 10)

    def test_a_server_left_running_is_not_work(self):
        got = self.segments([(1, at(0, 10), 100), (2, at(30, 10), 100)],
                            [("toolu_s", 1, at(0, 10), "Bash", "python3 -m http.server 8771", 1)],
                            [(at(0), "runner", "continue"),
                             (at(30), "system", "<task-notification> <tool-use-id>toolu_s</tool-use-id>")])
        self.assertLess(self.total(got, "tool"), 5)

    def test_a_model_call_far_longer_than_its_reply_is_not_all_work(self):
        got = self.segments([(1, at(60), 200)], qa=[(at(0), "runner", "continue")])
        self.assertEqual(self.total(got, "model"), 130)          # 120 s and output / 20
        self.assertEqual(self.total(got, "idle"), 3600 - 130)


class Box(unittest.TestCase):
    """An invented box."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        r = self.root
        for sub in ("repo/plan", "lane/state", "screens/state"):
            (r / sub).mkdir(parents=True)
        self.state = r / "repo" / "plan" / "STATE.json"
        self.git("init", "-q")
        self.commit_state([{"id": "AB-1", "status": "todo", "points": 2, "lane": "light"}], "2029-12-31T00:00:00Z")
        self.commit_state([{"id": "AB-1", "status": "done", "points": 8, "lane": "light"},
                           {"id": "AB-2", "status": "todo", "points": 3, "lane": "decision"}], "2030-01-02T00:00:00Z")
        (r / "lane" / "STEPS.md").write_text("| ID | Step | Status |\n|---|---|---|\n| S1 | make | done |\n"
                                             "| S1V | review it | todo |\n")
        (r / "screens" / "TASKS.md").write_text("| ID | Task | Status |\n|---|---|---|\n| SCR-1 | a page | doing |\n")
        (r / "lane" / "state" / "u1.prompt").write_text("Rules. Your step is S1. Do only that.")
        (r / "lane" / "state" / "u1.transcript").write_text("/x/laneone.jsonl\n")
        (r / "lane" / "run.log").write_text("2030-01-01 15:41 IST  session 1 started: S1, u1 on x\n"
                                            "2030-01-01 15:42 IST  session 1: usage limit on b; it goes on\n")
        (r / "screens" / "state" / "v1.prompt").write_text("Do the next task.")
        (r / "screens" / "state" / "v1.transcript").write_text("/x/screen.jsonl\n")
        (r / "sizes.tsv").write_text("# given before\ntask\tsize\twritten_at\nS1\t5\t2029-12-30T00:00Z\n")
        self.log = Log(r / "harness.db")
        self.config = {"state_repo": str(r / "repo"), "state_file": "plan/STATE.json", "sizes": str(r / "sizes.tsv"),
                       "runner_log": str(r / "autopilot.log"), "lanes": [
                           {"name": "lane", "dir": str(r / "lane"), "list": "STEPS.md",
                            "prompt_task": r"Your step is (\w+)\.", "cards": {"S1": "AB-9", "S1V": "AB-9"}},
                           {"name": "screens", "dir": str(r / "screens"), "list": "TASKS.md"}]}

    def tearDown(self):
        self.tmp.cleanup()

    def git(self, *args, **env):
        subprocess.run(["git", "-C", str(self.root / "repo"), "-c", "user.name=t", "-c", "user.email=t@t", *args],
                       check=True, env={**os.environ, **env}, capture_output=True)

    def commit_state(self, tasks, when):
        self.state.write_text(json.dumps({"tasks": tasks}))
        self.git("add", "-A")
        self.git("commit", "-qm", "s", GIT_COMMITTER_DATE=when, GIT_AUTHOR_DATE=when)

    def story_phase(self):
        """A phase that plans, edits, has a check subagent, then fixes."""
        log = self.log
        log.session("p1")
        log.phase("r1", "p1")
        log.ask("p1", 1, at(0), answered_at=at(9), answer=header("AB-1"))
        for n, minute in ((1, 1), (2, 2), (3, 3), (4, 4), (5, 8), (6, 9)):
            log.call("p1", n, at(minute))
        log.tool("p1", "a", 2, at(2), "Bash", "grep -rn x app/", seconds=5)
        log.tool("p1", "b", 3, at(3), "Edit", "/w/app/x.py", seconds=1)
        log.tool("p1", "c", 4, at(4), "Agent", "checker", "Opus check", seconds=200)
        log.tool("p1", "d", 5, at(8), "Edit", "/w/app/x.py", seconds=1)
        log.session("c1", kind="subagent", parent="p1", model="claude-opus-9", started=at(4))
        log.ask("c1", 1, at(4), by="system", question="check")
        log.call("c1", 1, at(4, 30), model="claude-opus-9")
        log.call("c1", 2, at(7), model="claude-opus-9")

    def fill(self):
        self.log.done()
        before = (self.root / "harness.db").read_bytes()
        out = self.root / "estimator.db"
        E.fill(self.config, self.root / "harness.db", out)
        self.assertEqual((self.root / "harness.db").read_bytes(), before)     # read, never written
        db = sqlite3.connect(out)
        db.row_factory = sqlite3.Row
        self.addCleanup(db.close)
        return db

    def jobs(self, db, task):
        return {r["job"]: r for r in db.execute("SELECT * FROM est_jobs WHERE task = ?", (task,))}

    def story(self, db, task):
        return db.execute("SELECT * FROM est_stories WHERE task = ?", (task,)).fetchone()

class Fill(Box):
    """The whole command on an invented box."""

    def test_jobs_of_a_story(self):
        self.story_phase()
        db = self.fill()
        jobs = self.jobs(db, "AB-1")
        self.assertEqual({k: v["calls"] for k, v in jobs.items()},
                         {"start": 2, "plan": 1, "build": 2, "fix": 2, "check": 1})
        self.assertEqual(jobs["check"]["model"], "claude-opus-9")
        story = self.story(db, "AB-1")
        self.assertEqual((story["finished"], story["risk"], story["calls"], story["sessions"]), (1, "light", 8, 2))
        self.assertEqual((story["output"], story["cache_read"]), (1600, 8000))
        self.assertAlmostEqual(story["units"], 8 * E.units((10, 0, 100, 1000, 200)))
        self.assertAlmostEqual(sum(j["units"] for j in jobs.values()), story["units"])

    def test_the_first_points_recorded_are_the_ones_given_before_the_work(self):
        self.story_phase()
        story = self.story(self.fill(), "AB-1")
        self.assertEqual((story["points"], story["points_now"], story["points_before_start"]), (2, 8, 1))

    def test_waiting_for_a_subagent_that_works_is_not_waiting(self):
        self.story_phase()
        story = self.story(self.fill(), "AB-1")
        self.assertAlmostEqual(story["working_s"] + story["waiting_s"], 9 * 60, delta=1)
        # the parent waits from 4:00 to 8:00 while the check works from 4:00 to 7:00
        self.assertLessEqual(story["waiting_s"], 9 * 60 - 3 * 60)

    def test_lanes_name_their_task_and_the_limit_is_counted(self):
        log = self.log
        log.session("laneone", kind="manual")          # 15:40 IST is 10:10 UTC
        log.ask("laneone", 1, at(10), by="owner", question="Do step S1.")
        log.call("laneone", 1, at(10, 10))
        log.ask("laneone", 2, at(40), by="owner", question="continue")
        log.call("laneone", 2, at(40, 10))
        log.session("screen", kind="manual")
        log.ask("screen", 1, at(0), by="owner", answered_at=at(1), answer="SCR-1 (a page) is being built")
        log.call("screen", 1, at(1))
        log.session("chat", kind="manual")
        log.ask("chat", 1, at(0), by="owner", question="hello")
        log.call("chat", 1, at(1))
        db = self.fill()
        step = self.story(db, "S1")
        self.assertEqual((step["track"], step["card"], step["finished"], step["points"]), ("lane", "AB-9", 1, 5))
        self.assertGreater(step["wait_limit_s"], 29 * 60)
        self.assertEqual((self.story(db, "SCR-1")["track"], self.story(db, "SCR-1")["finished"]), ("screens", 0))
        shared = self.jobs(db, "shared:manual chat")
        self.assertEqual(shared["shared"]["calls"], 1)

    def test_a_review_phase_and_the_rework_after_it(self):
        log = self.log
        for sid, run, start, what in (("p1", "r1", 0, "implement"), ("p2", "r2", 10, "fresh review"),
                                      ("p3", "r3", 20, "rework")):
            log.session(sid, started=at(start))
            log.phase(run, sid, started=at(start))
            log.ask(sid, 1, at(start), answered_at=at(start + 2), answer=header("AB-2", what))
            log.call(sid, 1, at(start + 1))
            log.call(sid, 2, at(start + 2))
            log.tool(sid, sid + "e", 2, at(start + 2), "Edit", "/w/app/x.py")
        db = self.fill()
        self.assertEqual({k: v["calls"] for k, v in self.jobs(db, "AB-2").items()},
                         {"start": 3, "build": 1, "review": 1, "fix": 1})
        self.assertEqual(self.story(db, "AB-2")["risk"], "decision")
        self.assertGreater(self.story(db, "AB-2")["between_s"], 0)

    def test_filling_again_gives_the_same_rows_and_keeps_other_tables(self):
        self.story_phase()
        db = self.fill()
        first = [tuple(r) for r in db.execute("SELECT * FROM est_jobs ORDER BY task, job")]
        db.execute("CREATE TABLE another(x)")
        db.commit()
        E.fill(self.config, self.root / "harness.db", self.root / "estimator.db")
        self.assertEqual([tuple(r) for r in db.execute("SELECT * FROM est_jobs ORDER BY task, job")], first)
        db.execute("SELECT * FROM another")

    def test_the_owners_chat_after_a_phase_ended_is_shared_work(self):
        self.story_phase()
        self.log.db.execute("UPDATE phases SET ended = ? WHERE run_id = 'r1'", (at(10),))
        self.log.ask("p1", 2, at(12), by="owner", question="what did you do?")
        self.log.call("p1", 7, at(12, 20))
        db = self.fill()
        self.assertEqual(self.jobs(db, "AB-1")["shared"]["calls"], 1)
        story = self.story(db, "AB-1")
        self.assertEqual(story["wait_owner_s"], 0)
        self.assertGreater(story["left_open_s"], 0)

    def test_a_header_stamped_on_a_phase_by_time_does_not_give_it_a_lanes_task(self):
        log = self.log
        log.session("p9")
        log.phase("r9", "p9")
        log.ask("p9", 1, at(0), answered_at=at(1), answer="not mine to do; nothing changed")
        log.call("p9", 1, at(1))
        log.db.execute("INSERT INTO summaries VALUES ('x', ?, ?, 'SCR-1', 'r9', '')", (at(1), "SCR-1 · build · light"))
        db = self.fill()
        self.assertIsNone(self.story(db, "SCR-1"))
        self.assertEqual(self.story(db, "shared:no story")["calls"], 1)

    def test_a_background_runs_end_is_read_from_the_transcript(self):
        transcript = self.root / "projects" / "p5.jsonl"
        transcript.parent.mkdir()
        notice = "<task-notification>\n<tool-use-id>toolu_bg</tool-use-id>\n</task-notification>"
        quoted = {"type": "user", "timestamp": at(50),       # a tool that printed the words: no notice
                  "message": {"content": [{"type": "tool_result", "content": notice}]}}
        ended = {"type": "queue-operation", "operation": "enqueue", "timestamp": at(20), "content": notice}
        transcript.write_text(json.dumps(quoted) + "\n" + json.dumps(ended) + "\n")
        log = self.log
        log.db.execute("INSERT INTO sources(path, size, mtime) VALUES (?, 1, 1)", (str(transcript),))
        log.session("p5")
        log.phase("r5", "p5")
        log.ask("p5", 1, at(0), answered_at=at(1), answer=header("AB-1"))
        log.call("p5", 1, at(0, 10))
        log.tool("p5", "toolu_bg", 1, at(0, 10), "Bash", "python3 run_all.py", "Run the whole set", seconds=1)
        log.call("p5", 2, at(21))
        db = self.fill()
        self.assertAlmostEqual(self.story(db, "AB-1")["tool_s"], 20 * 60 - 10, delta=2)

    def test_a_chat_about_a_story_that_has_phases_is_shared_work(self):
        self.story_phase()
        self.log.session("chat", kind="manual")
        self.log.ask("chat", 1, at(30), by="owner", question="status?", answered_at=at(31), answer=header("AB-1"))
        self.log.call("chat", 1, at(31))
        db = self.fill()
        self.assertEqual(self.story(db, "AB-1")["calls"], 8)
        self.assertEqual(self.story(db, "shared:manual chat")["calls"], 1)

    def test_a_session_named_by_hand_goes_to_that_task_whatever_header_it_showed(self):
        self.story_phase()
        log = self.log
        log.session("rv")                                       # a review that printed another task's header
        log.phase("r2", "rv", started=at(20))
        log.ask("rv", 1, at(20), answered_at=at(21), answer=header("AB-1"))
        log.call("rv", 1, at(20, 30))
        log.call("rv", 2, at(21))
        log.db.execute("INSERT INTO summaries VALUES ('y', ?, ?, 'RS-9', 'r2', '')",
                       (at(21), "RS-9 · fresh review · light"))
        self.config["named"] = {"rv": "RS-9", "gone": "RS-9"}   # a name for a session the log does not hold is ignored
        db = self.fill()
        self.assertEqual(self.story(db, "AB-1")["calls"], 8)
        self.assertEqual(self.story(db, "RS-9")["calls"], 2)
        self.assertIn("review", self.jobs(db, "RS-9"))       # its own summary's words say what it was

    def test_a_session_named_by_hand_leaves_the_other_hand_sessions_of_its_task(self):
        log = self.log
        for n, sid in enumerate(("h1", "h2", "h3")):
            log.session(sid, kind="manual", started=at(10 * n))
            log.ask(sid, 1, at(10 * n), by="owner", answered_at=at(10 * n + 1),
                    answer=header("AB-5") if sid != "h3" else "no header here")
            log.call(sid, 1, at(10 * n + 1))
        log.session("s1", kind="subagent", parent="h3", started=at(21))
        log.call("s1", 1, at(22))
        self.config["named"] = {"h3": "AB-5", "s1": "AB-2"}     # a subagent goes with its parent, whatever is named
        db = self.fill()
        self.assertEqual(self.story(db, "AB-5")["calls"], 4)
        self.assertIsNone(self.story(db, "AB-2"))

    def test_a_lane_session_named_by_hand_still_counts_as_work_on_its_task(self):
        self.log.session("screen", kind="manual")
        self.log.ask("screen", 1, at(0), by="owner", answered_at=at(1), answer="SCR-1 is done")
        self.log.call("screen", 1, at(1))
        self.log.session("chat", kind="manual", started=at(30))
        self.log.ask("chat", 1, at(30), by="owner", question="status?", answered_at=at(31), answer=header("SCR-1"))
        self.log.call("chat", 1, at(31))
        (self.root / "screens" / "state" / "v1.transcript").write_text("/x/screen.jsonl\n")
        self.config["named"] = {"screen": "SCR-1"}
        db = self.fill()
        self.assertEqual(self.story(db, "SCR-1")["calls"], 1)
        self.assertEqual(self.story(db, "shared:manual chat")["calls"], 1)

    def test_every_call_lands_somewhere(self):
        self.story_phase()
        log = self.log
        log.session("t1")
        log.phase("r9", "t1", kind="triage")
        log.call("t1", 1, at(1))
        log.session("b1", kind="bench")
        log.call("b1", 1, at(1))
        db = self.fill()
        self.assertEqual(db.execute("SELECT SUM(calls) FROM est_jobs").fetchone()[0], 10)
        self.assertEqual({r[0] for r in db.execute("SELECT task FROM est_jobs WHERE job = 'shared'")},
                         {"shared:triage", "shared:bench"})


class Findings(Box):
    """What the check of 24 Dec found, and what had no test. Each test is one finding."""

    def test_a_command_moved_to_the_background_at_its_timeout_is_work_until_its_notice(self):
        got = E.timeline([dict(n=1, ts=E.seconds_of(at(0, 10)), output=100),
                          dict(n=2, ts=E.seconds_of(at(40, 10)), output=100)],
                         [dict(id="toolu_t", call_n=1, ts=E.seconds_of(at(0, 10)), name="Bash", note="Run the whole set",
                               target="python3 run_all.py", seconds=600.0)],
                         [dict(asked_at=E.seconds_of(at(30, 10)), by="system", answered_at=None,
                               question="<task-notification> <tool-use-id>toolu_t</tool-use-id>")], [])
        self.assertEqual(sum(b - a for a, b, c, _ in got if c == "tool"), 30 * 60)

    def one_phase(self, task="AB-1", sid="p1", run="r1", **session):
        self.log.session(sid, **session)
        self.log.phase(run, sid)
        self.log.ask(sid, 1, at(0), answered_at=at(1), answer=header(task))
        self.log.call(sid, 1, at(0, 10))

    def refill(self):
        E.fill(self.config, self.root / "harness.db", self.root / "estimator.db")

    def test_first_points_come_from_the_configured_branch_and_follow_a_rewritten_history(self):
        self.git("branch", "-M", "main")
        self.config["state_ref"] = "main"
        self.git("checkout", "-qb", "story/AB-2", "HEAD~1")
        self.commit_state([{"id": "AB-1", "status": "todo", "points": 2}, {"id": "AB-2", "status": "todo", "points": 13}],
                          "2029-12-31T12:00:00Z")          # a branch's figure, earlier than main's
        self.one_phase("AB-2")
        db = self.fill()
        self.assertEqual(self.story(db, "AB-2")["points"], 3)
        self.git("checkout", "-q", "main")
        self.git("reset", "-q", "--hard", "HEAD~1")        # main's history is written again
        self.commit_state([{"id": "AB-1", "status": "done", "points": 8}, {"id": "AB-2", "status": "todo", "points": 5}],
                          "2030-01-02T00:00:00Z")
        self.refill()
        self.assertEqual(self.story(db, "AB-2")["points"], 5)

    def test_new_commits_are_read_on_the_next_fill(self):
        self.one_phase("AB-3")
        self.one_phase("AB-1", sid="p2", run="r2")
        db = self.fill()
        self.assertIsNone(self.story(db, "AB-3")["points"])
        self.commit_state([{"id": "AB-3", "status": "done", "points": 1}], "2030-01-03T00:00:00Z")
        self.refill()
        story = self.story(db, "AB-3")
        self.assertEqual((story["points"], story["points_before_start"]), (1, 0))
        self.assertEqual(self.story(db, "AB-1")["points"], 2)       # from a commit read on the first fill

    def test_a_size_written_after_the_first_session_began_was_not_given_before(self):
        (self.root / "sizes.tsv").write_text("task\tsize\twritten_at\nS1\t5\t2030-01-01T10:05Z\nSCR-1\t3\n")
        for sid, step in (("laneone", "S1"), ("screen", "SCR-1")):
            self.log.session(sid, kind="manual")
            self.log.ask(sid, 1, at(0), by="owner", answered_at=at(1), answer=f"{step} done",
                         question="Do step S1." if step == "S1" else "next")
            self.log.call(sid, 1, at(1))
        db = self.fill()
        self.assertEqual(self.story(db, "S1")["points_before_start"], 0)
        self.assertEqual((self.story(db, "SCR-1")["points"], self.story(db, "SCR-1")["points_before_start"]), (3, None))

    def test_an_empty_log_still_makes_the_tables(self):
        db = self.fill()
        for table in ("est_stories", "est_jobs", "est_job_models", "est_sessions"):
            self.assertEqual(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], 0)
        db.execute("SELECT task, units, working_s, points_before_start FROM est_stories")
        db.execute("SELECT task, job, units, model, effort, waiting_s FROM est_jobs")

    def test_a_fill_that_fails_half_way_leaves_the_tables_as_they_were(self):
        self.story_phase()
        db = self.fill()
        before = db.execute("SELECT COUNT(*) FROM est_stories").fetchone()[0]
        real = E.write

        def broken(out, table, *rest):
            if table == "est_sessions":
                raise RuntimeError("stopped")
            real(out, table, *rest)

        E.write = broken
        self.addCleanup(setattr, E, "write", real)
        with self.assertRaises(RuntimeError):
            self.refill()
        for table in ("est_stories", "est_jobs", "est_sessions"):
            self.assertGreaterEqual(db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0], before)

    def subagent(self, name, tool_use_id, started, model):
        """A subagent of p1 with its transcript and the client's note of the call that started it."""
        folder = self.root / "projects" / "p1" / "subagents"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"{name}.jsonl").write_text("{}\n")
        (folder / f"{name}.meta.json").write_text(json.dumps({"toolUseId": tool_use_id}))
        self.log.db.execute("INSERT INTO sources(path, size, mtime) VALUES (?, 1, 1)", (str(folder / f"{name}.jsonl"),))
        sid = f"p1.{name}"
        self.log.session(sid, kind="subagent", parent="p1", model=model, started=started, effort=None)
        self.log.call(sid, 1, at(4), model=model)
        self.log.call(sid, 2, at(5), model=model)

    def test_two_subagents_started_at_once_are_not_swapped(self):
        self.one_phase()
        self.log.call("p1", 2, at(3))
        self.log.tool("p1", "toolu_a", 2, at(3), "Agent", "general-purpose", "look around", seconds=200)
        self.log.tool("p1", "toolu_b", 2, at(3, 1), "Agent", "checker", "Opus check", seconds=200)
        self.subagent("agent-1", "toolu_a", at(3, 2), "claude-haiku-9")     # by time alone: taken for the checker
        self.subagent("agent-2", "toolu_b", at(3, 3), "claude-opus-9")
        db = self.fill()
        self.assertEqual(self.jobs(db, "AB-1")["check"]["model"], "claude-opus-9")

    def test_a_subagent_with_no_effort_of_its_own_has_its_parents(self):
        self.one_phase(effort="xhigh")
        self.log.call("p1", 2, at(3))
        self.log.tool("p1", "toolu_b", 2, at(3), "Agent", "checker", "Opus check", seconds=200)
        self.subagent("agent-1", "toolu_b", at(3, 2), "claude-opus-9")
        db = self.fill()
        self.assertEqual(self.jobs(db, "AB-1")["check"]["effort"], "xhigh")
        self.assertEqual(db.execute("SELECT effort FROM est_sessions WHERE session_id = 'p1.agent-1'").fetchone()[0],
                         "xhigh")
        self.assertEqual(self.story(db, "AB-1")["effort"], "xhigh")

    def test_a_check_before_the_first_edit_does_not_turn_the_build_into_a_fix(self):
        log = self.log
        self.one_phase()
        log.call("p1", 2, at(2))
        log.tool("p1", "plan", 2, at(2), "Agent", "checker", "check the plan", seconds=60)
        log.call("p1", 3, at(4))
        log.tool("p1", "e", 3, at(4), "Edit", "/w/app/x.py")
        log.call("p1", 4, at(5))
        log.session("c1", kind="subagent", parent="p1", started=at(2))
        log.call("c1", 1, at(2, 30))
        db = self.fill()
        self.assertEqual({k: v["calls"] for k, v in self.jobs(db, "AB-1").items()},
                         {"start": 2, "plan": 1, "build": 2})

    def background_phase(self, transcript):
        self.log.db.execute("INSERT INTO sources(path, size, mtime) VALUES (?, 1, 1)", (str(transcript),))
        self.one_phase(sid="p5")
        self.log.tool("p5", "toolu_bg", 1, at(0, 10), "Bash", "python3 run_all.py", "Run the whole set", seconds=1)
        self.log.call("p5", 2, at(41))

    @staticmethod
    def notice_line(minute):
        return json.dumps({"type": "queue-operation", "timestamp": at(minute),
                           "content": "<task-notification>\n<tool-use-id>toolu_bg</tool-use-id>\n"}) + "\n"

    def test_a_transcript_that_grew_is_read_again(self):
        transcript = self.root / "p5.jsonl"
        transcript.write_text("{}\n")
        self.background_phase(transcript)
        db = self.fill()
        self.assertLess(self.story(db, "AB-1")["tool_s"], 60)
        transcript.write_text("{}\n" + self.notice_line(20))
        self.refill()
        self.assertAlmostEqual(self.story(db, "AB-1")["tool_s"], 20 * 60 - 10, delta=2)

    def test_a_transcript_that_is_gone_is_read_from_the_raw_copy(self):
        (self.root / "raw" / "a").mkdir(parents=True)
        with gzip.open(self.root / "raw" / "a" / "p5.jsonl.gz", "wt") as fh:
            fh.write(self.notice_line(20))
        self.config["raw"] = str(self.root / "raw")
        self.background_phase(self.root / "gone" / "p5.jsonl")
        db = self.fill()
        self.assertAlmostEqual(self.story(db, "AB-1")["tool_s"], 20 * 60 - 10, delta=2)

    def test_the_runners_limit_line_marks_the_phase_and_its_subagent(self):
        (self.root / "autopilot.log").write_text("2030-01-01 15:42 IST  hook: r1 stopped on 'rate_limit'\n")
        log = self.log
        self.one_phase()
        log.call("p1", 2, at(50))
        log.session("c1", kind="subagent", parent="p1", started=at(1))
        log.ask("c1", 1, at(1), by="system", question="check")
        log.call("c1", 1, at(2))
        log.call("c1", 2, at(50))
        db = self.fill()
        rows = {r["session_id"]: r for r in db.execute("SELECT * FROM est_sessions")}
        self.assertGreater(rows["p1"]["wait_limit_s"], 30 * 60)
        self.assertGreater(rows["c1"]["wait_limit_s"], 30 * 60)
        self.assertEqual(rows["c1"]["wait_idle_s"], 0)

    def test_a_lane_session_that_answers_nothing_takes_the_task_its_commands_name_most(self):
        log = self.log
        log.session("screen", kind="manual")
        log.ask("screen", 1, at(0), by="owner", question="Do the next task.")
        log.call("screen", 1, at(1))
        for n, target in enumerate(("cat SCR-1.md", "grep -n SCR-1 TASKS.md", "ls")):
            log.tool("screen", f"t{n}", 1, at(1), target=target)
        db = self.fill()
        self.assertEqual(self.story(db, "SCR-1")["calls"], 1)

    def test_a_command_cannot_be_at_work_longer_than_its_timeout(self):
        got = E.timeline([dict(n=1, ts=E.seconds_of(at(0)), output=0), dict(n=2, ts=E.seconds_of(at(20)), output=0)],
                         [dict(id="t", call_n=1, ts=E.seconds_of(at(0)), name="Bash", target="make all", note="",
                               seconds=1200.0)], [], [])
        self.assertEqual(sum(b - a for a, b, c, _ in got if c == "tool"), 660)
        self.assertEqual(sum(b - a for a, b, c, _ in got if c == "idle"), 540)

    def test_a_question_to_the_owner_is_waiting_for_the_owner(self):
        got = E.timeline([dict(n=1, ts=E.seconds_of(at(0)), output=0), dict(n=2, ts=E.seconds_of(at(20)), output=0)],
                         [dict(id="q", call_n=1, ts=E.seconds_of(at(0)), name="AskUserQuestion", target="", note="",
                               seconds=1100.0)], [], [])
        self.assertEqual(sum(b - a for a, b, c, _ in got if c == "owner"), 1100)

    def test_a_build_and_a_repair_done_by_subagents_are_build_and_fix(self):
        log = self.log
        self.one_phase()
        log.call("p1", 2, at(2))
        log.tool("p1", "toolu_b", 2, at(2), "Agent", "general-purpose", "build it", seconds=100)
        log.call("p1", 3, at(5))
        log.tool("p1", "toolu_c", 3, at(5), "Agent", "checker", "Opus check", seconds=100)
        log.call("p1", 4, at(8))
        log.tool("p1", "toolu_e", 4, at(8), "Edit", "/w/app/x.py")          # the repair, by the phase itself
        log.session("builder", kind="subagent", parent="p1", started=at(2))
        for n, minute in ((1, 2), (2, 3)):
            log.call("builder", n, at(minute, 30))
        log.tool("builder", "be", 2, at(3, 30), "Edit", "/w/app/x.py")
        log.session("c1", kind="subagent", parent="p1", started=at(5))
        log.call("c1", 1, at(6))
        db = self.fill()
        self.assertEqual({k: v["calls"] for k, v in self.jobs(db, "AB-1").items()},
                         {"start": 3, "plan": 1, "build": 2, "fix": 1})   # builder's 2nd call, p1's 3rd; p1's 4th

    def test_a_command_past_its_longest_foreground_that_ran_on_is_work_all_along(self):
        got = E.timeline([dict(n=1, ts=E.seconds_of(at(0)), output=0), dict(n=2, ts=E.seconds_of(at(40)), output=0)],
                         [dict(id="toolu_t", call_n=1, ts=E.seconds_of(at(0)), name="Bash", note="", target="make all",
                               seconds=1200.0)],
                         [dict(asked_at=E.seconds_of(at(30)), by="system", answered_at=None,
                               question="<task-notification> <tool-use-id>toolu_t</tool-use-id>")], [])
        self.assertEqual(sum(b - a for a, b, c, _ in got if c == "tool"), 30 * 60)

    def test_a_fill_that_fails_early_does_not_empty_the_cache_it_had(self):
        self.story_phase()
        self.fill()
        real = E.notices
        out = self.root / "estimator.db"

        def broken(*_):
            reader = sqlite3.connect(out)            # another reader, in the middle of the fill
            seen.append(reader.execute("SELECT COUNT(*) FROM est_points").fetchone()[0])
            reader.close()
            raise RuntimeError("stopped")

        seen = []
        E.notices = broken
        self.addCleanup(setattr, E, "notices", real)
        with self.assertRaises(RuntimeError):
            self.refill()
        db = sqlite3.connect(out)
        self.addCleanup(db.close)
        self.assertEqual((seen, db.execute("SELECT COUNT(*) FROM est_points").fetchone()[0]), ([2], 2))

    def test_a_half_written_state_file_is_read_from_the_branch(self):
        self.story_phase()
        self.state.write_text('{"tasks": [{"id": "AB-1", "sta')
        story = self.story(self.fill(), "AB-1")
        self.assertEqual((story["finished"], story["risk"]), (1, "light"))


if __name__ == "__main__":
    unittest.main()
