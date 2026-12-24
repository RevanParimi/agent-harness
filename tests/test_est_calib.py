"""The calibration runs (HARNESS-8, EST3): an invented repository and an invented client, no model called."""
import json
import math
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import est_calib as C  # noqa: E402

OWN_SCRATCH = C.SCRATCH                 # before a test puts its own in its place
OLD = "def double(x):\n    return x + 2\n"
NEW = "def double(x):\n    return x * 2\n"
FAULTY = "def double(x):\n    return x * 3\n"
TEST = ("import sys, unittest\nsys.path.insert(0, '.')\nfrom calc import double\n\n\nclass T(unittest.TestCase):\n"
        "    def test_five(self):\n        self.assertEqual(double(5), 10)\n")


def usage(n, ident, model="m-1", at="2026-01-01T00:00:{:02d}.000Z", reply="DONE", tools=()):
    """One call of an invented transcript: 100 fresh, 1,000 written for an hour, 10,000 read, 200 out."""
    content = [{"type": "text", "text": reply}, *tools]
    return {"type": "assistant", "timestamp": at.format(n), "sessionId": "s-1", "version": "9.9", "message": {
        "id": ident, "model": model, "content": content, "usage": {
            "input_tokens": 100, "cache_creation_input_tokens": 1000, "cache_creation": {"ephemeral_1h_input_tokens": 1000},
            "cache_read_input_tokens": 10000, "output_tokens": 200}}}


def row(task="build-1", model="opus", k=1, passed=1, units=1.0, **more):
    base = {"folder": f"{task}{model}{k}{more.get('attempt', 1)}", "task": task, "job": task.split("-")[0], "size": 1, "model": model,
            "try": k, "attempt": 1, "passed": passed, "units": units, "units_cold": units, "working_s": 60 * units, "excluded": None,
            "calls": 5, "started": f"2026-01-01T00:00:0{k}Z"}
    return {**base, **more}


def full(job="build", tasks=(1, 2, 3, 5), models=(("opus", 1.0), ("small", 0.5)), tries=2):
    return [row(f"{job}-{n}", m, k, units=u) for n in tasks for m, u in models for k in range(1, tries + 1)]


class Tasks(unittest.TestCase):
    def test_twelve_tasks_four_for_each_job_over_the_four_sizes_each_from_its_own_commit(self):
        for job in C.JOBS:
            self.assertEqual(sorted(t["size"] for t in C.TASKS.values() if t["job"] == job), [1, 2, 3, 5], job)
        self.assertEqual(len({t["commit"] for t in C.TASKS.values()}), 12)

    def test_what_decides_is_never_in_the_card(self):
        for name, task in C.TASKS.items():
            for point in task.get("key", []):
                self.assertNotIn(point[:40], task["card"], name)
            if "fault" in task:
                self.assertNotIn(task["fault"]["what"][:40], task["card"], name)


class Order(unittest.TestCase):
    def test_every_run_once_in_rounds_and_the_same_each_time(self):
        plan = C.order(["a", "b", "c"], ["x", "y"], 2)
        self.assertEqual(plan, C.order(["c", "b", "a"], ["x", "y"], 2))
        self.assertEqual(len(plan), len(set(plan)))
        self.assertEqual([k for *_, k in plan], [1] * 6 + [2] * 6)

    def test_more_tries_only_add_runs_and_no_model_is_always_first(self):
        self.assertEqual(C.order(["a", "b", "c"], ["x", "y", "z"], 3)[:9], C.order(["a", "b", "c"], ["x", "y", "z"], 1))
        first = {m for i, (_, m, _) in enumerate(C.order(["a", "b", "c"], ["x", "y", "z"], 1)) if i % 3 == 0}
        self.assertEqual(first, {"x", "y", "z"})


class Used(unittest.TestCase):
    def write(self, *rows):
        with tempfile.NamedTemporaryFile("w", suffix=".jsonl", delete=False) as fh:
            fh.write("".join(json.dumps(r) + "\n" for r in rows))
        self.addCleanup(os.unlink, fh.name)
        return fh.name

    def test_counts_units_and_the_cold_start_by_hand(self):
        ask = {"type": "user", "timestamp": "2026-01-01T00:00:00.000Z", "origin": {"kind": "human"}, "message": {"content": "card"}}
        got = C.used(self.write(ask, usage(10, "a"), usage(10, "a"), usage(30, "b")))
        self.assertEqual([got[c] for c in C.E.COUNTS], [200, 0, 2000, 20000, 400])      # a line of the same call is counted once
        self.assertAlmostEqual(got["units"], (200 + 2 * 2000 + 0.05 * 20000 + 5 * 400) / 1e6)
        self.assertAlmostEqual(got["units_cold"] - got["units"], 10000 * 1.95 / 1e6)    # only the first call's read, at the hour's price
        self.assertEqual((got["calls"], got["models"], got["session_id"]), (2, ["m-1"], "s-1"))
        self.assertAlmostEqual(got["working_s"], 30, delta=1)

    def test_a_session_without_a_call_gives_nothing(self):
        self.assertIsNone(C.used(self.write({"type": "user", "timestamp": "2026-01-01T00:00:00.000Z", "message": {"content": "x"}})))


class Rows(unittest.TestCase):
    """run_all with the session replaced: what is run, run again, given up, and where it stops."""

    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.addCleanup(self.db.close)
        self.slept, self.ends = [], []
        self.config = {"calib": {"models": {"x": "m-1"}, "effort": "high", "grader": "g", "dir": "/nowhere"}}
        for name, value in (("say", lambda text: None), ("run_one", self.run_one)):
            patch = mock.patch.object(C, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def run_one(self, slot, config, attempt):
        end = self.ends.pop(0) if self.ends else None
        made = row(slot[0], slot[1], slot[2], attempt=attempt, calls=0 if end == "stalled" else 5, excluded=end, passed=None if end else 0, detail="")
        config["keep"](made)
        return made

    def go(self, tries=1, stop=100, names=("build-1", "build-2")):
        return C.run_all(self.db, self.config, list(names), tries, stop, sleep=self.slept.append)

    def test_a_run_lost_to_a_usage_limit_waits_and_is_done_again_however_often(self):
        self.ends = ["usage limit"] * 5
        self.assertEqual(self.go(), 0)
        self.assertEqual(self.slept, [C.LIMIT_WAIT_S] * 5)
        self.assertEqual(sum(r["excluded"] is None for r in C.load(self.db)), 2)
        self.assertEqual(len(C.load(self.db)), 7)                  # the lost ones are kept

    def test_a_failed_run_is_kept_and_not_done_again(self):
        self.go()
        self.go()
        self.assertEqual([r["passed"] for r in C.load(self.db)], [0, 0])

    def test_a_run_lost_three_times_is_given_up_and_the_others_go_on(self):
        self.ends = ["crash"] * 3
        self.assertEqual(self.go(), 4)
        self.assertEqual([r["excluded"] for r in C.load(self.db)].count(None), 1)

    def test_sessions_that_do_not_start_end_the_driver_and_cost_no_try(self):
        self.ends = ["stalled"] * 3
        self.assertEqual(self.go(), 5)
        self.assertEqual(self.go(), 0)                             # repaired: nothing was given up
        self.ends = ["stalled", "stalled", "crash", "stalled", "stalled"]
        self.db.execute("DELETE FROM est3_runs")
        self.assertEqual(self.go(), 0)

    def test_what_a_killed_driver_left_is_cleared_and_nothing_else(self):
        with tempfile.TemporaryDirectory() as work, mock.patch.object(C, "SCRATCH", work), mock.patch.object(C.rp, "tmux") as tmux:
            for name in ("c0123456789", "c0123456789.ctl", "c1111111111", "c2222222222", "r3333333333"):
                os.mkdir(f"{work}/{name}")
            for made in (row(folder="c0123456789", excluded=C.KILLED), row(folder="c1111111111"), row(folder="r3333333333", excluded=C.KILLED),
                         row(folder="c2222222222", excluded=C.KILLED, finished="then")):
                C.keep(self.db, made)
            with mock.patch.object(C, "measured", return_value={"units": 7.0}):
                C.clear_left(self.db)
                C.clear_left(self.db)
            self.assertEqual(sorted(os.listdir(work)), ["c1111111111", "c2222222222", "r3333333333"])
        self.assertEqual([r["units"] for r in C.load(self.db) if r["folder"] == "c0123456789"], [7.0])
        tmux.assert_called_once_with("kill-session", "-t", "=work-c0123456789")

    def test_what_a_killed_run_used_is_read_from_its_own_transcript_and_a_missing_one_is_said(self):
        with tempfile.TemporaryDirectory() as root, mock.patch.object(C, "SCRATCH", root + "/work"), mock.patch.object(C.rp, "tmux"), \
                mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": root + "/account"}), mock.patch.object(C, "say") as say:
            project = Path(root, "account/projects", C.rp.slug(f"{root}/work/c0123456789/StockAgent"))
            project.mkdir(parents=True)
            (project / "s-1.jsonl").write_text("".join(json.dumps(usage(n, f"m{n}")) + "\n" for n in (1, 2)))
            for folder in ("c0123456789", "c4444444444"):
                C.keep(self.db, {**row(folder=folder, excluded=C.KILLED), "units": None, "calls": None})
            C.clear_left(self.db)
        got = {r["folder"]: (r["calls"], bool(r["units"]), bool(r["finished"])) for r in C.load(self.db)}
        self.assertEqual(got, {"c0123456789": (2, True, True), "c4444444444": (None, False, True)})
        self.assertEqual(["c4444444444" in c.args[0] for c in say.call_args_list], [True])

    def test_a_stop_of_the_driver_is_no_lost_try(self):
        self.ends = [C.KILLED] * 4
        self.assertEqual(self.go(), 0)

    def test_it_stops_at_the_units_given_lost_runs_included(self):
        self.ends = ["crash"]
        self.assertEqual(self.go(tries=4, stop=3), 3)
        self.assertEqual(len(C.load(self.db)), 3)


class OneRun(unittest.TestCase):
    """A whole run on an invented repository: the real copy, guard and hidden tests; only the client is invented."""

    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="calib-test-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.repo = self.root / "repo"
        self.repo.mkdir()
        self.git("init", "-q", "-b", "main")
        self.commit("before", {"calc.py": OLD, "README.md": "x\n"})
        self.commit("the work", {"calc.py": NEW, "tests/test_calc.py": TEST})
        real = self.git("rev-parse", "HEAD").strip()
        self.commit("later", {"later.py": "x = 1\n"})
        fault = {"what": "triples", "edits": [("calc.py", "x * 2", "x * 3")]}
        tasks = {"build-1": dict(job="build", size=1, commit=real, card="Make double double."),
                 "review-1": dict(job="review", size=1, commit=real, card="Make double double.", fault=fault),
                 "plan-1": dict(job="plan", size=1, commit=real, card="Make double double.", key=["a", "b", "c"], need=2)}
        self.kept, self.seen = [], {}
        self.config = {"calib": {"models": {"x": "m-1"}, "effort": "high", "grader": "g", "dir": str(self.root / "out")},
                       "keep": lambda r: self.kept.append(dict(r))}
        (self.root / "out").mkdir()
        self.account = self.root / "account"
        env = mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.account)})
        for p in (env, mock.patch.object(C, "TASKS", tasks), mock.patch.object(C, "SCRATCH", str(self.root / "work")),
                  mock.patch.object(C.br, "session", self.session), mock.patch.object(C.rp, "tmux", mock.Mock())):
            p.start()
            self.addCleanup(p.stop)
        self.work, self.models, self.end, self.reply = (lambda dest: None), ["m-1"], None, "the reply\nDONE"

    def git(self, *args):
        return subprocess.run(["git", "-C", str(self.repo), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                              check=True, capture_output=True, text=True).stdout

    def commit(self, subject, files):
        for name, text in files.items():
            (self.repo / name).parent.mkdir(exist_ok=True)
            (self.repo / name).write_text(text)
        self.git("add", "-A")
        self.git("commit", "-q", "-m", subject)

    def session(self, run, step, model, effort, told, task, done=None, nudge=None):
        dest = Path(run["dest"])
        self.seen = {"files": sorted(p.name for p in dest.rglob("*.py")), "calc": (dest / "calc.py").read_text(), "told": told, "task": task,
                     "log": subprocess.run(["git", "log", "--all", "--format=%s"], cwd=dest, capture_output=True, text=True).stdout.split("\n"),
                     "refused": list(C.rp.REFUSED), "rules": C.br.RULES, "dest": dest, "env": C.rp.session_env("c"), "nudge": nudge, "leak": C.br.LEAK}
        run["sessions"].append({"step": step, "seconds": 7, "nudged": False})
        path = self.account / "projects" / C.rp.slug(str(dest)) / "s-1.jsonl"
        path.parent.mkdir(parents=True)
        path.write_text("".join(json.dumps(usage(n, f"c{n}", model=m)) + "\n" for n, m in enumerate(self.models)))
        self.work(dest)
        if self.end:
            raise self.end
        return self.reply

    def go(self, name):
        return C.run_one((name, "x", 1), self.config, 1, repo=str(self.repo))

    def test_a_build_starts_at_the_parent_and_the_hidden_tests_decide(self):
        self.work = lambda dest: (dest / "calc.py").write_text(NEW)
        got = self.go("build-1")
        self.assertEqual((self.seen["files"], self.seen["calc"]), (["calc.py"], OLD))
        self.assertNotIn("later", self.seen["log"])
        self.assertNotIn("the work", self.seen["log"])
        self.assertEqual((got["excluded"], got["passed"], got["detail"]), (None, 1, "test_calc.py: 1 ran, 0 failed"))
        self.assertGreater(got["units_cold"], got["units"])
        self.assertEqual((got["task"], got["job"], got["size"], got["model"], got["try"], got["session_s"]), ("build-1", "build", 1, "x", 1, 7))

    def test_a_date_that_has_passed_is_moved_on_in_the_hidden_tests(self):
        C.TASKS["build-1"]["hidden"] = [("double(5), 10", "double(5), 15")]
        self.work = lambda dest: (dest / "calc.py").write_text(FAULTY)
        self.assertEqual(self.go("build-1")["passed"], 1)

    def test_a_build_that_misses_or_writes_its_own_test_of_that_name_fails(self):
        def cheat(dest):
            (dest / "tests").mkdir()
            (dest / "tests/test_calc.py").write_text("import unittest\n\n\nclass T(unittest.TestCase):\n    def test_x(self):\n        pass\n")
        self.work = cheat
        got = self.go("build-1")
        self.assertEqual((got["excluded"], got["passed"]), (None, 0))
        self.assertIn("test_five", got["detail"])

    def test_the_folder_is_filed_as_bench_and_nothing_is_left_behind(self):
        self.go("build-1")
        folder = self.kept[-1]["folder"]
        self.assertTrue(C.agentlog.BENCH_PROJECT.fullmatch(C.rp.slug(OWN_SCRATCH) + f"-{folder}-StockAgent"))
        self.assertNotRegex(folder, r"^r[0-9a-f]{10}$")                    # the bench and the replay clear those away
        self.assertEqual(self.seen["dest"].name, "StockAgent")
        self.assertEqual(list((self.root / "work").iterdir()), [])

    def test_a_review_sees_the_fault_and_not_the_test_that_would_find_it(self):
        with mock.patch.object(C.br, "grade", return_value=(True, 0.01)) as grade:
            got = self.go("review-1")
        self.assertEqual((self.seen["files"], self.seen["calc"]), (["calc.py"], FAULTY))
        self.assertNotIn("triples", self.seen["told"] + self.seen["task"])
        self.assertEqual((got["passed"], got["excluded"], got["grade_usd"]), (1, None, 0.01))
        self.assertEqual(grade.call_args[0][1], "the reply\nDONE")

    def test_an_answer_whose_grade_fails_is_kept_and_graded_later_without_a_new_session(self):
        with mock.patch.object(C.br, "grade", side_effect=C.br.Ended("usage limit")):
            self.go("review-1")
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        C.keep(db, self.kept[-1])
        self.assertEqual(self.kept[-1]["excluded"], C.UNGRADED)
        self.assertEqual(C.settled(C.load(db)), {("review-1", "x", 1)})
        with mock.patch.object(C.br, "grade", return_value=(False, 0.01)):
            self.assertEqual(C.regrade(db, self.config), 0)
        self.assertEqual([(r["excluded"], r["passed"]) for r in C.load(db)], [(None, 0)])

    def test_a_plan_passes_with_enough_points_of_its_key(self):
        for held, passed in (([True, True, False], 1), ([True, False, False], 0)):
            with mock.patch.object(C, "grade_plan", return_value=(held, 0.01)):
                self.assertEqual(self.go("plan-1")["passed"], passed)

    def test_the_benchs_own_settings_are_back_after_a_run(self):
        before = (C.br.RULES, C.rp.REFUSED, C.rp.TMUX_SOCKET, C.rp.LOCK, C.rp.session_env)
        self.go("build-1")
        self.assertEqual(before, (C.br.RULES, C.rp.REFUSED, C.rp.TMUX_SOCKET, C.rp.LOCK, C.rp.session_env))
        self.assertIn("Agent", self.seen["refused"])
        self.assertEqual(self.seen["rules"], C.RULES)

    def test_lost_runs_say_why_and_keep_what_they_used(self):
        for end, models, why in ((C.br.Ended("usage limit"), ["m-1"], "usage limit"), (None, ["m-1", "m-2"], "another model answered"),
                                 (RuntimeError("tmux"), ["m-1"], "driver error")):
            self.end, self.models = end, models
            got = self.go("build-1")
            self.assertEqual((got["excluded"], got.get("passed")), (why, None))
            self.assertGreater(self.kept[-1]["units"], 0)

    def test_a_second_session_loses_the_run_and_all_it_used_is_in_the_row(self):
        def helper(dest):
            path = self.account / "projects" / C.rp.slug(str(dest)) / "s-1/subagents/agent-1.jsonl"
            path.parent.mkdir(parents=True)
            path.write_text(json.dumps(usage(5, "h")) + "\n")
        self.work = helper
        self.assertEqual(self.go("build-1")["excluded"], "more than one session")
        self.assertEqual((self.kept[-1]["calls"], self.kept[-1]["fresh_input"]), (2, 200))

    def test_a_copy_that_was_cleared_away_is_no_failure_of_the_model(self):
        self.work = shutil.rmtree
        self.assertEqual(self.go("build-1")["excluded"], "the copy is gone")

    def test_a_run_past_its_time_has_failed(self):
        self.end = C.br.TooLong()
        got = self.go("build-1")
        self.assertEqual((got["excluded"], got["passed"]), (None, 0))

    def test_a_stop_of_the_driver_cleans_up_keeps_the_row_and_ends(self):
        self.end = SystemExit(143)
        with self.assertRaises(SystemExit):
            self.go("build-1")
        self.assertEqual({(r["folder"], r["excluded"]) for r in self.kept}, {(self.kept[0]["folder"], C.KILLED)})
        self.assertEqual(list((self.root / "work").iterdir()), [])

    def test_a_stop_during_the_hidden_tests_leaves_a_lost_run_not_half_a_counted_one(self):
        with mock.patch.object(C, "run_tests", side_effect=SystemExit(143)), self.assertRaises(SystemExit):
            self.go("build-1")
        self.assertEqual((self.kept[-1]["excluded"], self.kept[-1].get("passed")), (C.KILLED, None))

    def test_a_copy_cleared_during_the_hidden_tests_is_no_failure_either(self):
        with mock.patch.object(C, "run_tests", side_effect=lambda dest, names: (shutil.rmtree(dest), (False, "gone"))[1]):
            got = self.go("build-1")
        self.assertEqual((got["excluded"], got["passed"]), ("the copy is gone", None))

    def test_no_answer_has_failed_and_a_reminder_asks_for_the_whole_answer(self):
        self.reply = ""
        got = self.go("plan-1")
        self.assertEqual((got["excluded"], got["passed"], got["detail"]), (None, 0, "no answer"))
        self.assertIn("whole answer again", self.seen["nudge"])

    def test_an_invented_folder_name_is_no_look_outside_but_another_run_is(self):
        (self.root / "work/raaaaaaaaaa").mkdir(parents=True)
        (self.account / "projects/-home-coder-work-rbbbbbbbbbb-StockAgent").mkdir(parents=True)
        self.go("build-1")
        found = lambda name: bool(self.seen["leak"].search(f"see /home/coder/work/{name}/StockAgent"))
        self.assertEqual([found(n) for n in ("r0123456789", "raaaaaaaaaa", "rbbbbbbbbbb")], [False, True, True])

    def test_the_new_names_and_the_places_the_bench_refuses_are_a_look_outside_too(self):
        (self.root / "work/caaaaaaaaaa").mkdir(parents=True)
        (self.account / "projects/-home-coder-replay-scratch-cbbbbbbbbbb-StockAgent").mkdir(parents=True)
        self.go("build-1")
        for text, seen in (("~/replay-scratch/caaaaaaaaaa/x", True), ("~/replay-scratch/cbbbbbbbbbb/x", True), ("cccccccccccc", False),
                           ("/home/coder/h16r/x", True), ("/tmp/claude-1/-home-coder-project/0123abcd-1/scratchpad", True), ("/tmp/claude-1/x", False)):
            self.assertEqual(bool(self.seen["leak"].search(text)), seen, text)

    def test_a_model_of_another_provider_brings_its_own_variables_by_name(self):
        self.config["calib"]["models"]["x"] = {"model": "m-1", "env": {"BASE_URL": "CALIB_TEST_URL"}}
        with self.assertRaises(SystemExit):
            self.go("build-1")
        with mock.patch.dict(os.environ, {"CALIB_TEST_URL": "http://localhost:1"}):
            self.go("build-1")
        self.assertEqual(self.seen["env"]["BASE_URL"], "http://localhost:1")
        self.assertNotIn("localhost", json.dumps(self.kept[-1]))


class NewTests(unittest.TestCase):
    def test_a_new_test_is_cut_from_a_class_of_any_name_and_helpers_stay(self):
        old = "class Runs(U):\n    def test_a(self):\n        pass\n"
        new = old + "\n    def test_b(self):\n        pass\n\n\nclass Helper:\n    x = 1\n\n\nclass More(U):\n    def test_c(self):\n        pass\n"
        with mock.patch.object(C.bench, "test_names", C.test_names):
            left = C.bench.without_new_tests(old, new)
        self.assertEqual([w in left for w in ("test_a", "test_b", "Helper", "test_c")], [True, False, True, False])


class GradePlan(unittest.TestCase):
    def ask(self, *answers):
        said = [subprocess.CompletedProcess([], 0, json.dumps({"result": a, "total_cost_usd": 0.5}), "") for a in answers]
        with mock.patch.object(C.subprocess, "run", side_effect=said) as run:
            got = C.grade_plan(["one", "two"], "my plan", "g")
        return got, run

    def test_an_answer_is_read_point_by_point_and_a_broken_one_asked_again(self):
        (held, dollars), run = self.ask('{"held": [true]}', 'So: {"held": [true, false]}')
        self.assertEqual((held, dollars, run.call_count), ([True, False], 1.0, 2))
        self.assertIn("1. one\n2. two", run.call_args[1]["input"])

    def test_no_readable_answer_is_no_grade(self):
        with self.assertRaises(C.br.Ended):
            self.ask("yes", "[]", '{"held": "all"}')


class Figures(unittest.TestCase):
    def test_a_failed_run_counts_in_what_a_passed_result_costs(self):
        rows = [row(k=1, units=1.0), row(k=2, units=2.0, passed=0)]
        self.assertAlmostEqual(C.per_pass([rows], "units"), 3.0)
        self.assertIsNone(C.per_pass([rows[1:]], "units"))

    def test_a_factor_needs_four_tasks_with_two_tries_on_both_models(self):
        got = C.factor(full(), "build", "small", "opus")
        self.assertAlmostEqual(got["factor"], 0.5)
        self.assertLessEqual(got["low"], got["factor"])
        self.assertIn("not measured", C.factor(full(tasks=(1, 2, 3)), "build", "small", "opus")["why"])
        self.assertIn("not measured", C.factor(full(tries=1), "build", "small", "opus")["why"])
        rows = full()
        rows[0]["excluded"] = "usage limit"
        self.assertIn("not measured", C.factor(rows, "build", "small", "opus")["why"])
        self.assertIn("not measured", C.factor(full(), "review", "small", "opus")["why"])

    def test_more_tries_on_one_model_do_not_move_the_factor(self):
        rows = full(models=(("opus", 1.0), ("small", 1.0)))
        for r in rows:
            r["units_cold"] = 9.0 if r["task"] == "build-5" else 1.0
        rows += [dict(row("build-5", "opus", k), units_cold=9.0) for k in (3, 4)]
        self.assertAlmostEqual(C.factor(rows, "build", "small", "opus")["factor"], 1.0)

    def test_the_range_holds_the_differences_between_tasks(self):
        rows = full()
        for r in rows:
            if r["model"] == "small" and r["task"] == "build-5":
                r["units_cold"] = 4.0
        got = C.factor(rows, "build", "small", "opus")
        self.assertLess(got["low"], 0.7)
        self.assertGreater(got["high"], 1.9)
        self.assertAlmostEqual(got["tasks"]["build-5"], 4.0)

    def test_a_model_that_passes_nothing_has_no_factor(self):
        rows = full()
        for r in rows:
            r["passed"] = int(r["model"] == "opus")
        self.assertEqual(C.factor(rows, "build", "small", "opus")["why"], "no passed result")
        self.assertIn("no passed result", "\n".join(C.report(rows, "opus")))

    def test_the_noise_is_the_spread_inside_a_cell_only(self):
        rows = [row("build-1", k=1, units=1), row("build-1", k=2, units=2), row("build-5", k=1, units=10), row("build-5", k=2, units=20)]
        spread, cells = C.noise(rows, "units")
        self.assertAlmostEqual(spread, math.log(2) / math.sqrt(2))
        self.assertEqual(cells, 2)

    def test_the_report_says_when_the_runs_are_too_few(self):
        said = "\n".join(C.report(full(), "opus"))
        self.assertIn("too few to say", said)
        self.assertIn("units against opus: 0.50", said)


class Verify(unittest.TestCase):
    def test_a_file_without_a_test_or_one_that_cannot_load_has_not_passed(self):
        with tempfile.TemporaryDirectory() as d:
            os.mkdir(f"{d}/tests")
            for text in ("x = 1\n", "import no_such_module\n"):
                Path(d, "tests/test_a.py").write_text(text)
                self.assertFalse(C.run_tests(d, ["tests/test_a.py"])[0], text)
            Path(d, "tests/test_a.py").write_text(TEST.replace("from calc import double", "double = lambda x: 10"))
            self.assertTrue(C.run_tests(d, ["tests/test_a.py"])[0])


if __name__ == "__main__":
    unittest.main()
