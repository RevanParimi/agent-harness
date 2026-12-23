"""HARNESS-24: after a test run, a push or a deploy, the effect itself is checked and said in one line.

Run: python3 -B -m unittest discover -s tests -p test_effect_check.py

The hook is run as Claude Code runs it (its JSON on stdin) in a throwaway copy of the folder, against
throwaway repositories: a bare "origin" on disk, a stand-in suite and a stand-in deployment list.
Nothing here reaches a network or a real service, and every name is invented.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import time
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

SOURCE = Path(__file__).resolve().parent.parent
COPIED = ("effect_check.py", "three_tries.py", "agentlog.py", "pretool_bash.py", "config.py")
RUN = "1201-090000-p1"
NO = "no change: don't retry blindly, don't assume it worked"
UNKNOWN = "not known"
STOP = "AUTOPILOT STOP (HARNESS-9)"
IST = timezone(timedelta(hours=5, minutes=30))
OK4 = "....\n----------------------------------------------------------------------\nRan 4 tests in 0.003s\n\nOK\n"
NONE_RAN = "\n----------------------------------------------------------------------\nRan 0 tests in 0.000s\n\nOK\n"
REJECTED = " ! [rejected]        main -> main (non-fast-forward)\nerror: failed to push some refs\n"
# Stands in for the deployment list: prints what the test wrote, and counts that it was asked.
DEPLOYS = "#!/bin/sh\necho x >> \"$0.asked\"\ncat \"$0.json\" || exit 1\n"


def git(where: Path, *args: str) -> str:
    done = subprocess.run(["git", "-C", str(where), "-c", "user.name=t", "-c", "user.email=t@example.invalid",
                           "-c", "commit.gpgsign=false", "-c", "core.hooksPath=/dev/null", *args],
                          capture_output=True, text=True, timeout=30)
    assert done.returncode == 0, f"git {args}: {done.stderr}"
    return done.stdout.strip()


class Box(unittest.TestCase):
    """A copy of the harness, a product repository with an origin, and the stand-ins."""

    def setUp(self):
        top = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, top, True)
        self.top, self.ap = top, top / "ap"
        self.ap.mkdir()
        (self.ap / "runs").mkdir()
        for name in COPIED:
            if (SOURCE / name).exists():
                shutil.copy(SOURCE / name, self.ap / name)
        self.origin, self.repo = top / "origin.git", top / "shop"
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(self.origin)], check=True, timeout=30)
        subprocess.run(["git", "init", "-q", "-b", "main", str(self.repo)], check=True, timeout=30)
        (self.repo / ".gitignore").write_text("analysis_data/\n")
        (self.repo / "basket.py").write_text("total = 0\n")
        suite = self.repo / "scripts" / "ci" / "guarded_suite.py"
        suite.parent.mkdir(parents=True)
        suite.write_text("import time, sys\ntime.sleep(float(sys.argv[1]) if len(sys.argv) > 1 else 0)\n")
        git(self.repo, "add", "-A")
        git(self.repo, "commit", "-qm", "start")
        git(self.repo, "remote", "add", "origin", str(self.origin))
        git(self.repo, "push", "-q", "-u", "origin", "main")
        self.log = self.repo / "analysis_data" / "test-guard" / "guard.log"
        self.deploys = top / "deploys.sh"
        self.deploys.write_text(DEPLOYS)
        self.deploys.chmod(0o755)
        self.calls = 0

    # -- helpers --------------------------------------------------------------------------------
    def env(self, **more) -> dict:
        return {"PATH": os.environ["PATH"], "HOME": str(self.top), "AUTOPILOT_RUN_ID": RUN,
                "AUTOPILOT_PHASE_REPO": str(self.repo), "EFFECT_DEPLOY_CMD": str(self.deploys), **more}

    def hook(self, data: dict, env: dict | None = None, raw: str | None = None, script: str = "effect_check.py") -> str:
        done = subprocess.run(["python3", "-I", str(self.ap / script)], input=json.dumps(data) if raw is None else raw,
                              capture_output=True, text=True, env=self.env() if env is None else env,
                              cwd=self.top, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        if not done.stdout.strip():
            return ""
        out = json.loads(done.stdout)["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], data["hook_event_name"])
        return out["additionalContext"]

    def data(self, event: str, command: str, **more) -> dict:
        return {"hook_event_name": event, "tool_name": "Bash", "tool_input": {"command": command},
                "tool_use_id": f"toolu_{self.calls}", "cwd": str(self.repo), **more}

    def before(self, command: str, **more) -> str:
        self.calls += 1
        return self.hook(self.data("PreToolUse", command), **more)

    def after(self, command: str, stdout: str = "", background: bool = False, env: dict | None = None,
              **more) -> str:
        response = {"stdout": stdout, "stderr": "", "interrupted": False}
        if background:
            response["backgroundTaskId"] = "b1"
        return self.hook(self.data("PostToolUse", command, tool_response=response, **more), env=env)

    def broke(self, command: str, output: str, code: int = 1) -> str:
        return self.hook(self.data("PostToolUseFailure", command, error=f"Exit code {code}\n{output}",
                                   is_interrupt=False))

    def run_call(self, command: str, stdout: str = "", **more) -> str:
        """One call that ran and exited 0: the hook before it, then the hook after it."""
        self.before(command)
        return self.after(command, stdout, **more)

    def commit(self, text: str = "total = 1\n") -> str:
        (self.repo / "basket.py").write_text(text)
        git(self.repo, "commit", "-qam", f"change {time.time_ns()}")
        return git(self.repo, "rev-parse", "HEAD")

    def head(self) -> str:
        return git(self.repo, "rev-parse", "--short=7", "HEAD")

    def assert_line(self, said: str, *parts: str):
        self.assertTrue(said.startswith("EFFECT CHECK: "), said)
        self.assertNotIn("\n", said)
        for part in parts:
            self.assertIn(part, said)

    def tries(self) -> dict:
        path = self.ap / "runs" / f"{RUN}.tries.json"
        return json.loads(path.read_text())["errors"] if path.exists() else {}


class TestRuns(Box):
    CMD = "python3 -B -m unittest tests.test_basket 2>&1 | tail -n 30"

    def test_a_result_is_confirmed(self):
        said = self.run_call(self.CMD, OK4)
        self.assert_line(said, "confirmed", "4 tests")
        self.assertNotIn("no change", said)

    def test_a_red_result_is_a_result(self):
        said = self.run_call(self.CMD, "Ran 4 tests in 0.1s\n\nFAILED (failures=1)\n")
        self.assert_line(said, "confirmed", "failures")

    def test_no_test_ran_is_no_change(self):
        for command, out in ((self.CMD, NONE_RAN),
                             ("python3 -m pytest tests -k nothing -q | tail -n 3", "2 deselected in 0.01s\n"),
                             ("pytest tests/test_none.py | tail", "collected 0 items\n\n=== no tests ran in 0.01s ===\n"),
                             ("node --test tests/ | tail -n 9", "# tests 0\n# pass 0\n# fail 0\n")):
            with self.subTest(command):
                self.assert_line(self.run_call(command, out), NO, "no test")

    def test_a_test_file_that_does_not_load_is_no_change(self):
        said = self.run_call("pytest tests/test_basket.py 2>&1 | tail",
                             "ERROR tests/test_basket.py\n!!! Interrupted: 1 error during collection !!!\n"
                             "=== 1 error in 0.09s ===\n")
        self.assert_line(said, NO)

    def test_a_run_that_crashes_before_any_test_is_no_change(self):
        self.before("python3 -m unittest tests.test_basket")
        said = self.broke("python3 -m unittest tests.test_basket",
                          "Traceback (most recent call last):\n  File \"x.py\", line 1\nSyntaxError: invalid syntax\n")
        self.assert_line(said, NO)

    def test_one_empty_run_beside_one_that_ran_is_named_not_called_no_change(self):
        for out in (NONE_RAN + OK4,
                    "no tests ran in 0.01s\n26 passed in 2.00s\n",
                    "ImportError: Failed to import test module: test_gone\nRan 9 tests in 1.0s\n\nFAILED (errors=1)\n"):
            with self.subTest(out):
                said = self.run_call("pytest tests/a.py; pytest tests/b.py | tail", out)
                self.assert_line(said, "confirmed", "but in part of it", "test")
                self.assertNotIn("no change", said)

    def test_a_tools_words_quoted_mid_line_are_not_its_result(self):
        said = self.run_call("python3 -m pytest tests -q | grep -n tests",
                             "12:    # says 'no tests ran' and 'collected 0 items' on a bad path\n3 passed in 0.1s\n")
        self.assert_line(said, "confirmed", "3 tests")
        self.assertNotIn("no test", said)

    def test_a_failing_tests_line_shows_that_tests_ran(self):
        for out in ("FAIL: test_total (tests.test_basket.Basket.test_total)\n",
                    "FAILED tests/test_basket.py::test_total - assert 4 == 5\n"):
            with self.subTest(out):
                self.assert_line(self.run_call("python3 -m pytest tests 2>&1 | grep FAIL", out),
                                 "confirmed", "failures")

    def test_a_result_sent_to_a_file_named_through_a_variable(self):
        command = f"S={self.top}; python3 -m unittest tests.test_basket > $S/run.log 2>&1"
        self.before(command)
        (self.top / "run.log").write_text(OK4)
        self.assert_line(self.after(command), "confirmed", "4 tests")

    def test_output_that_shows_no_result_is_not_known(self):
        said = self.run_call("python3 -m pytest tests 2>&1 | grep -i warning", "")
        self.assert_line(said, UNKNOWN)
        self.assertNotIn("no change", said)
        self.assertNotIn("confirmed", said)

    def test_a_result_sent_to_a_file_is_read_there(self):
        command = f"python3 -m unittest tests.test_basket > {self.top}/run.log 2>&1"
        self.before(command)
        (self.top / "run.log").write_text(OK4)
        self.assert_line(self.after(command), "confirmed", "4 tests")

    def test_an_old_file_is_not_this_runs_result(self):
        (self.top / "run.log").write_text(OK4)
        os.utime(self.top / "run.log", (time.time() - 3600,) * 2)
        said = self.run_call(f"python3 -m unittest tests.test_basket > {self.top}/run.log 2>&1")
        self.assert_line(said, UNKNOWN)

    def test_commands_that_run_no_test_say_nothing(self):
        for command in ("grep -rn test_total tests", "cat tests/test_basket.py", "ls tests",
                        "git commit -qm 'run pytest later'", "pytest --version", "echo 'npm test'"):
            with self.subTest(command):
                self.assertEqual(self.run_call(command, "test_basket.py\n"), "")


class Suite(Box):
    CMD = "python3 scripts/ci/guarded_suite.py 2>&1 | tail -n 20"

    def write_log(self, *lines: str, ago: int = 0):
        at = datetime.now(IST) - timedelta(seconds=ago)
        self.log.parent.mkdir(parents=True, exist_ok=True)
        with self.log.open("a") as out:
            out.writelines(f"{at:%Y-%m-%d %H:%M:%S} IST  {line}\n" for line in lines)

    def suite(self, *lines: str, command: str = CMD, stdout: str = "") -> str:
        self.before(command)
        self.write_log(*lines)
        return self.after(command, stdout)

    def test_a_written_verdict_is_confirmed_for_this_commit(self):
        said = self.suite("run started: main; limit 100 MB anon", "verdict: PASS (exit 0)")
        self.assert_line(said, "confirmed", self.head(), "PASS")
        self.assertNotIn("uncommitted", said)

    def test_a_red_verdict_is_a_result(self):
        said = self.suite("run started: main; limit 100 MB anon", "verdict: FAIL (exit 1)")
        self.assert_line(said, "confirmed", "FAIL")

    def test_uncommitted_changes_are_named(self):
        (self.repo / "basket.py").write_text("total = 9\n")
        said = self.suite("run started: main", "verdict: PASS (exit 0)")
        self.assert_line(said, self.head(), "uncommitted")

    def test_no_new_verdict_is_no_change_though_the_log_has_an_old_one(self):
        self.write_log("run started: main", "verdict: PASS (exit 0)", ago=900)
        said = self.suite()
        self.assert_line(said, NO, self.head())

    def test_a_run_that_ends_without_a_verdict_is_no_change(self):
        said = self.suite("run started: main", "step main: started")
        self.assert_line(said, NO, "no verdict")

    def test_a_run_another_run_holds_off_is_no_change_and_not_a_try(self):
        refused = "[guard] not started: the full suite is already running since 02:00 IST, pid 1 (/x). One at a time.\n"
        for _ in range(3):
            said = self.suite(stdout=refused)
            self.assert_line(said, NO, "another")
            self.assertNotIn(STOP, said)
        self.assertEqual(self.tries(), {})

    def test_a_background_run_is_said_when_it_has_ended_and_once(self):
        self.before(self.CMD)
        running = subprocess.Popen(["python3", str(self.repo / "scripts/ci/guarded_suite.py"), "30"])
        self.addCleanup(running.wait)
        self.addCleanup(running.kill)
        self.assertEqual(self.after(self.CMD, background=True), "")
        self.write_log("run started: main")
        self.assertEqual(self.run_call("ls", "basket.py\n"), "")          # still running: nothing to say
        self.write_log("verdict: PASS (exit 0)")
        self.assert_line(self.run_call("ls", "basket.py\n"), "confirmed", self.head(), "PASS")
        self.assertEqual(self.run_call("ls", "basket.py\n"), "")

    def test_a_background_run_that_died_is_no_change(self):
        self.before(self.CMD)
        self.assertEqual(self.after(self.CMD, background=True), "")
        self.write_log("run started: main")
        said = self.run_call("ls", "basket.py\n")                        # no such process runs
        self.assert_line(said, NO, "no verdict")

    def test_a_background_run_is_seen_from_another_tool_too(self):
        self.before(self.CMD)
        self.after(self.CMD, background=True)
        self.write_log("run started: main", "verdict: PASS (exit 0)")
        said = self.hook({"hook_event_name": "PostToolUse", "tool_name": "Read", "cwd": str(self.repo),
                          "tool_input": {"file_path": "/tmp/x"}, "tool_response": {}})
        self.assert_line(said, "confirmed")


class Push(Box):
    def test_a_push_that_moved_the_branch_is_confirmed(self):
        sha = self.commit()
        git(self.repo, "push", "-q")
        for command in ("git push -q origin main", "git push", f"git -C {self.repo} push origin HEAD:main",
                        f"cd {self.repo} && git push origin main 2>&1 | tail -n 3"):
            with self.subTest(command):
                self.assert_line(self.run_call(command), "confirmed", sha[:7], "origin/main")

    def test_a_new_story_branch_is_confirmed(self):
        git(self.repo, "checkout", "-qb", "story/AB-1")
        self.commit()
        git(self.repo, "push", "-q", "-u", "origin", "story/AB-1")
        self.assert_line(self.run_call("git push -u origin story/AB-1"), "confirmed", "origin/story/AB-1")

    def test_a_piped_push_that_failed_is_no_change(self):
        self.commit()                                                     # never reaches origin
        said = self.run_call("git push origin main 2>&1 | tail -n 3", REJECTED)
        self.assert_line(said, NO, "origin/main")

    def test_a_branch_that_never_arrived_is_no_change(self):
        git(self.repo, "checkout", "-qb", "story/AB-2")
        self.assert_line(self.run_call("git push -u origin story/AB-2 | cat"), NO)

    def test_a_push_with_nothing_to_send_is_no_change(self):
        said = self.run_call("git push origin main 2>&1", "Everything up-to-date\n")
        self.assert_line(said, NO, "already")

    def test_origin_with_newer_commits_on_top_still_has_it(self):
        first = self.commit()
        self.commit("total = 2\n")
        git(self.repo, "push", "-q")
        git(self.repo, "checkout", "-qb", "back", first)
        git(self.repo, "branch", "-f", "main", first)
        self.assert_line(self.run_call("git push origin main"), "confirmed")

    def test_origin_at_a_commit_this_clone_does_not_have_is_not_known(self):
        other = self.top / "other"
        subprocess.run(["git", "clone", "-q", str(self.origin), str(other)], check=True, timeout=30)
        (other / "basket.py").write_text("total = 7\n")
        git(other, "commit", "-qam", "theirs")
        git(other, "push", "-q")
        self.commit()
        said = self.run_call("git push origin main | cat")
        self.assert_line(said, UNKNOWN)
        self.assertNotIn("no change", said)

    def test_an_origin_that_does_not_answer_is_not_known(self):
        git(self.repo, "remote", "set-url", "origin", str(self.top / "gone.git"))
        said = self.run_call("git push origin main | cat")
        self.assert_line(said, UNKNOWN)
        self.assertNotIn("no change", said)
        self.assertNotIn("confirmed", said)

    def test_an_origin_that_hangs_is_given_up_on(self):
        git(self.repo, "remote", "set-url", "origin", "ssh://git@example.invalid/x.git")
        env = self.env(GIT_SSH_COMMAND="sleep 40 #", EFFECT_TIMEOUT_S="2")
        began = time.monotonic()
        said = self.after("git push origin main | cat", env=env)
        self.assertLess(time.monotonic() - began, 20)
        self.assert_line(said, UNKNOWN)

    def test_a_remote_address_is_never_repeated(self):
        word = "-".join(("fake", "test", "word"))
        url = "file://user:" + word + f"@{self.top}/gone.git"
        said = self.run_call(f"git push {url} main | cat")
        self.assert_line(said)
        self.assertNotIn(word, said)

    def test_what_sends_nothing_or_is_no_push_says_nothing(self):
        for command in ("git push --dry-run origin main", "git push -n", "git log --oneline",
                        "echo 'git push origin main'", "git commit -qm 'then git push'"):
            with self.subTest(command):
                self.assertEqual(self.run_call(command), "")

    def test_a_form_it_cannot_check_is_not_known(self):
        for command in ("git push origin --delete story/AB-1", "git push --all origin", 'git push origin "$BRANCH"'):
            with self.subTest(command):
                self.assert_line(self.run_call(command), UNKNOWN)

    def test_the_check_only_reads(self):
        self.commit()
        before = (git(self.origin, "for-each-ref"), git(self.repo, "for-each-ref"), git(self.repo, "rev-parse", "HEAD"))
        self.run_call("git push origin main | cat", REJECTED)
        self.assertEqual(before, (git(self.origin, "for-each-ref"), git(self.repo, "for-each-ref"),
                                  git(self.repo, "rev-parse", "HEAD")))

    def test_the_command_line_for_a_session_and_the_runner(self):
        sha = git(self.repo, "rev-parse", "HEAD")
        def cli(*args: str) -> tuple[int, str]:
            done = subprocess.run(["python3", "-I", str(self.ap / "effect_check.py"), *args],
                                  capture_output=True, text=True, env=self.env(), timeout=60)
            return done.returncode, done.stdout.strip()
        self.assertEqual(cli("push", str(self.repo), "main", sha)[0], 0)
        code, said = cli("push", str(self.repo), "main", self.commit())
        self.assertEqual(code, 1)
        self.assertIn(NO, said)
        git(self.repo, "remote", "set-url", "origin", str(self.top / "gone.git"))
        self.assertEqual(cli("push", str(self.repo), "main", sha)[0], 2)


class Deploy(Box):
    def setUp(self):
        super().setUp()
        self.sha = self.commit()
        git(self.repo, "push", "-q")
        self.old = git(self.repo, "rev-parse", "HEAD~1")

    def pushed(self, sha: str | None = None, ago: int = 60):
        """The runner's own record of its push."""
        at = datetime.now(IST) - timedelta(seconds=ago)
        (self.ap / "runs" / "last_push").write_text(
            f"{at:%Y-%m-%d %H:%M} IST, 1 commit(s) up to {(sha or self.sha)[:7]}; stayed behind: nothing\n")

    def deployments(self, *rows: tuple[str, str], at: int = 0):
        """(commit, status), newest first."""
        now = datetime.now(timezone.utc) + timedelta(seconds=at)
        Path(f"{self.deploys}.json").write_text(json.dumps(
            [{"id": f"d{i}", "status": status, "createdAt": f"{now - timedelta(minutes=i):%Y-%m-%dT%H:%M:%S.000Z}",
              "meta": {"commitHash": sha, "branch": "main"}} for i, (sha, status) in enumerate(rows)]))

    def look(self, **env) -> str:
        self.calls += 1
        return self.hook(self.data("PostToolUse", "ls", tool_response={"stdout": "x", "stderr": ""}),
                         env=self.env(**env))

    def asked(self) -> int:
        path = Path(f"{self.deploys}.asked")
        return len(path.read_text().split()) if path.exists() else 0

    def test_the_live_deployment_is_the_pushed_commit_said_once(self):
        self.pushed()
        self.deployments((self.sha, "SUCCESS"), (self.old, "REMOVED"))
        self.assert_line(self.look(), "confirmed", self.sha[:7], "SUCCESS")
        self.assertEqual(self.look(EFFECT_LOOK_S="0"), "")
        self.assertEqual(self.asked(), 1)

    def test_still_building_is_not_known_yet_and_looked_at_again_later(self):
        self.pushed()
        self.deployments((self.sha, "BUILDING"), (self.old, "SUCCESS"))
        said = self.look()
        self.assert_line(said, UNKNOWN, "BUILDING")
        self.assertNotIn("no change", said)
        self.assertEqual(self.look(), "")                                 # not asked again so soon
        self.assertEqual(self.asked(), 1)
        self.assertEqual(self.look(EFFECT_LOOK_S="0"), "")                # asked, and nothing new to say
        self.deployments((self.sha, "SUCCESS"), (self.old, "REMOVED"))
        self.assert_line(self.look(EFFECT_LOOK_S="0"), "confirmed")

    def test_a_failed_deployment_is_no_change(self):
        self.pushed()
        self.deployments((self.sha, "FAILED"), (self.old, "SUCCESS"))
        self.assert_line(self.look(), NO, "FAILED", self.old[:7])

    def test_no_deployment_of_the_commit(self):
        self.pushed(ago=60)
        self.deployments((self.old, "SUCCESS"))
        self.assert_line(self.look(), UNKNOWN)                            # a minute on, it may still come
        self.pushed(ago=1500)
        self.assert_line(self.look(EFFECT_LOOK_S="0"), NO, "no deployment")

    def test_a_later_deployment_that_holds_the_commit_counts(self):
        later = self.commit("total = 3\n")
        self.pushed()
        self.deployments((later, "SUCCESS"), (self.sha, "REMOVED"))
        self.assert_line(self.look(), "confirmed", later[:7])

    def test_an_answer_that_cannot_be_read_is_not_known(self):
        self.pushed()
        for text in ("Unauthorized. Please login\n", "{}", "[]", None):
            with self.subTest(text):
                path = Path(f"{self.deploys}.json")
                path.unlink(missing_ok=True)
                if text is not None:
                    path.write_text(text)
                (self.ap / "runs" / "effects.deploy.json").unlink(missing_ok=True)
                said = self.look()
                self.assert_line(said, UNKNOWN)
                self.assertNotIn("no change", said)
                self.assertNotIn("confirmed", said)

    def test_a_commit_that_is_not_on_origin_is_no_change(self):
        local = self.commit("total = 4\n")
        self.pushed(local)
        self.deployments((self.sha, "SUCCESS"))
        self.assert_line(self.look(), NO, "origin/main")

    def test_an_old_push_and_no_push_are_left_alone(self):
        self.assertEqual(self.look(), "")
        self.pushed(ago=3 * 86400)
        self.assertEqual(self.look(EFFECT_LOOK_S="0"), "")
        self.assertEqual(self.asked(), 0)

    def test_a_redeploy_command_that_started_nothing_is_no_change(self):
        self.deployments((self.sha, "SUCCESS"), at=-3600)
        said = self.run_call("railway redeploy --yes 2>&1 | tail -n 2")
        self.assert_line(said, NO)

    def test_a_redeploy_command_that_started_one_is_confirmed(self):
        command = "railway redeploy --yes"
        self.before(command)
        self.deployments((self.sha, "BUILDING"), at=1)
        self.assert_line(self.after(command), "confirmed", "BUILDING")

    def test_the_command_line(self):
        self.deployments((self.sha, "SUCCESS"))
        done = subprocess.run(["python3", "-I", str(self.ap / "effect_check.py"), "deploy", str(self.repo), self.sha],
                              capture_output=True, text=True, env=self.env(), timeout=60)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn(self.sha[:7], done.stdout)


class SharedCount(Box):
    """HARNESS-9's count is the one count: the same file, the same stop, and no failure counted twice."""

    def test_the_third_push_that_moved_nothing_stops_the_phase(self):
        self.commit()
        said = [self.run_call("git push origin main 2>&1 | tail -n 3", REJECTED) for _ in range(3)]
        self.assertNotIn(STOP, said[1])
        self.assertIn(STOP, said[2])
        self.assertEqual([e["count"] for e in self.tries().values()], [3])

    def test_a_push_that_then_arrives_clears_it(self):
        self.commit()
        for _ in range(2):
            self.run_call("git push origin main 2>&1 | tail -n 3", REJECTED)
        git(self.repo, "push", "-q")
        self.run_call("git push origin main")
        self.assertEqual(self.tries(), {})

    def test_a_failure_the_three_tries_hook_sees_is_counted_once(self):
        self.commit()
        data = self.data("PostToolUseFailure", "git push origin main", error=f"Exit code 1\n{REJECTED}",
                         is_interrupt=False)
        self.hook(data, script="three_tries.py")
        self.assert_line(self.hook(data), NO)
        self.assertEqual([e["count"] for e in self.tries().values()], [1])

    def test_three_runs_that_ran_no_test_stop_the_phase(self):
        said = [self.run_call(TestRuns.CMD, NONE_RAN) for _ in range(3)]
        self.assertIn(STOP, said[2])


class NeverInTheWay(Box):
    def test_outside_an_autopilot_phase_it_says_nothing(self):
        env = self.env()
        del env["AUTOPILOT_RUN_ID"]
        self.commit()
        self.assertEqual(self.after("git push origin main | cat", REJECTED, env=env), "")

    def test_a_subagents_calls_are_left_alone(self):
        self.commit()
        self.assertEqual(self.after("git push origin main | cat", REJECTED, agent_id="a1"), "")

    def test_bad_input_lets_the_phase_go_on(self):
        for raw in ("", "not json", "[]", '{"hook_event_name": "PostToolUse", "tool_name": "Bash", "tool_input": 3}'):
            with self.subTest(raw):
                self.assertEqual(self.hook({}, raw=raw), "")

    def test_without_the_shared_counter_it_still_answers(self):
        (self.ap / "three_tries.py").unlink()
        self.commit()
        self.assert_line(self.run_call("git push origin main 2>&1 | tail", REJECTED), NO)

    def test_the_hook_before_a_call_never_answers(self):
        for command in ("git push origin main", "python3 scripts/ci/guarded_suite.py", "rm -rf /"):
            with self.subTest(command):
                self.assertEqual(self.before(command), "")


if __name__ == "__main__":
    unittest.main()
