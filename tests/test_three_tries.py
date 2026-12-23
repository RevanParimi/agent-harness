"""HARNESS-9: after 3 failed tries at the same error, stop and ask the owner.

Run: python3 -B -m unittest discover -s tests

The hook is run as Claude Code runs it (its JSON on stdin) in a throwaway copy of the folder. Every
command, error and name here is invented.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SOURCE = Path(__file__).resolve().parent.parent
RUN = "1201-090000-p1"
STOP = "AUTOPILOT STOP (HARNESS-9)"
TEST_CMD = "python3 -B -m unittest tests.test_basket 2>&1 | tail -n 30"


def unit_output(*failures: tuple[str, str], line: int = 12, took: str = "0.004") -> str:
    """unittest's report of (test name, last line of its traceback)."""
    blocks = "".join(
        "======================================================================\n"
        f"FAIL: {name} (tests.test_basket.Basket.{name})\n"
        "----------------------------------------------------------------------\n"
        "Traceback (most recent call last):\n"
        f'  File "/srv/shop/tests/test_basket.py", line {line}, in {name}\n'
        "    self.assertEqual(total(basket), 5)\n"
        f"{error}\n\n" for name, error in failures)
    return (blocks + "----------------------------------------------------------------------\n"
            f"Ran 4 tests in {took}s\n\nFAILED (failures={len(failures)})\n")


ONE = unit_output(("test_total", "AssertionError: 4 != 5"))
PASSED = "....\n----------------------------------------------------------------------\nRan 4 tests in 0.003s\n\nOK\n"


class Hook(unittest.TestCase):
    def setUp(self):
        self.ap = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.ap, True)
        for name in ("three_tries.py", "agentlog.py"):
            if (SOURCE / name).exists():
                shutil.copy(SOURCE / name, self.ap / name)

    def send(self, data: dict, env: dict | None = None, raw: str | None = None) -> str:
        env = {"AUTOPILOT_RUN_ID": RUN} if env is None else env
        done = subprocess.run(["python3", "-I", str(self.ap / "three_tries.py")],
                              input=json.dumps(data) if raw is None else raw, capture_output=True, text=True,
                              env={"PATH": os.environ["PATH"], "HOME": str(self.ap), **env}, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        if not done.stdout.strip():
            return ""
        out = json.loads(done.stdout)["hookSpecificOutput"]
        self.assertEqual(out["hookEventName"], data["hook_event_name"])
        return out["additionalContext"]

    def broke(self, command: str, output: str, code: int = 1, **extra) -> str:
        return self.send({"hook_event_name": "PostToolUseFailure", "tool_name": "Bash",
                          "tool_input": {"command": command}, "error": f"Exit code {code}\n{output}",
                          "is_interrupt": False, **extra})

    def ran(self, command: str, stdout: str, **extra) -> str:
        return self.send({"hook_event_name": "PostToolUse", "tool_name": "Bash",
                          "tool_input": {"command": command},
                          "tool_response": {"stdout": stdout, "stderr": "", "interrupted": False}, **extra})

    def edit(self, path: str = "/srv/shop/basket.py", tool: str = "Edit", **extra) -> str:
        return self.send({"hook_event_name": "PostToolUse", "tool_name": tool,
                          "tool_input": {"file_path": path}, "tool_response": {}, **extra})

    def tries(self, n: int, output: str = ONE, command: str = TEST_CMD) -> list[str]:
        """n failed tries: a change, then the failing run."""
        said = []
        for _ in range(n):
            self.edit()
            said.append(self.ran(command, output))
        return said


class TheCard(Hook):
    def test_three_failures_of_one_error_stop_and_the_message_names_it_and_an_option(self):
        said = self.tries(3)
        self.assertEqual(said[:2], ["", ""])
        self.assertIn(STOP, said[2])
        self.assertIn("test_total", said[2])
        self.assertIn("AssertionError: 4 != 5", said[2])
        self.assertRegex(said[2], r"Recommended: \S.{20,}")
        self.assertIn("Needs you", said[2])

    def test_three_different_errors_do_not_stop(self):
        for name, error in (("test_total", "AssertionError: 4 != 5"), ("test_tax", "AssertionError: 1 != 2"),
                            ("test_empty", "KeyError: 'items'")):
            self.edit()
            self.assertEqual(self.ran(TEST_CMD, unit_output((name, error))), "")

    def test_the_same_test_failing_with_a_new_message_is_a_new_error(self):
        for error in ("AttributeError: no total", "AssertionError: 0 != 5", "AssertionError: 4 != 5"):
            self.edit()
            self.assertEqual(self.ran(TEST_CMD, unit_output(("test_total", error))), "")

    def test_a_long_wait_does_not_count(self):
        waits = (("until [ -f done ]; do sleep 30; done", "still running", 1),
                 ("sleep 600 && test -f report.txt", "error: report not found", 1),
                 ("python3 guarded_suite.py", "error: another run holds it (already running)", 6),
                 ("python3 long_job.py", "error: job failed", 124),
                 ("python3 long_job.py", "error: job failed", 143),
                 ("while pgrep -f job.py; do sleep 5; done; grep -q ready state", "error: not ready", 1))
        for command, output, code in waits:
            for _ in range(4):
                self.edit()
                self.assertEqual(self.broke(command, output, code), "", command)

    def test_an_interrupted_call_and_a_call_moved_to_the_background_do_not_count(self):
        for _ in range(4):
            self.edit()
            self.assertEqual(self.broke("python3 build.py", "error: build failed", is_interrupt=True), "")
            self.assertEqual(self.ran(TEST_CMD, ""), "")

    def test_waiting_between_two_tries_adds_nothing(self):
        self.tries(2)
        for _ in range(5):
            self.broke("sleep 60; test -f done", "")
        self.assertIn(STOP, self.tries(1)[0])

    def test_a_fix_that_passes_resets_the_count(self):
        self.tries(2)
        self.edit()
        self.assertEqual(self.ran(TEST_CMD, PASSED), "")
        self.assertEqual(self.tries(2), ["", ""])
        self.assertIn(STOP, self.tries(1)[0])

    def test_a_pass_of_another_test_file_does_not_reset(self):
        self.tries(2)
        self.ran("python3 -B -m unittest tests.test_menu", PASSED)
        self.assertIn(STOP, self.tries(1)[0])

    def test_a_pass_of_the_whole_folder_resets(self):
        self.tries(2)
        self.ran("python3 -B -m unittest discover -s tests", PASSED)
        self.assertEqual(self.tries(2), ["", ""])

    def test_a_pass_of_one_other_test_by_name_does_not_reset(self):
        for name in ("-k test_tax", "tests/test_basket.py::test_tax"):
            command = f"python3 -m pytest tests/test_basket.py {name}" if name.startswith("-k") else f"python3 -m pytest {name}"
            line = "FAILED tests/test_basket.py::test_total - AssertionError: 4 != 5\n1 failed in 0.1s\n"
            self.tries(2, line, "python3 -m pytest tests/test_basket.py")
            self.ran(command, "1 passed in 0.1s\n")
            self.assertIn(STOP, self.tries(1, line, "python3 -m pytest tests/test_basket.py")[0], name)
            self.ran("python3 -m pytest tests/test_basket.py", "4 passed in 0.1s\n")


class WhatIsATry(Hook):
    def test_looking_again_at_a_failure_without_a_change_is_not_a_try(self):
        for _ in range(5):
            self.assertEqual(self.ran(TEST_CMD, ONE), "")
        self.assertEqual(self.tries(1), [""])
        self.assertIn(STOP, self.tries(1)[0])

    def test_a_change_made_in_the_shell_counts_as_a_change(self):
        for change in ("sed -i 's/4/5/' basket.py", "python3 - <<'E'\nopen('basket.py','w').write('x')\nE",
                       "cat > basket.py <<'E'\nx\nE"):
            self.assertEqual(self.ran(change, ""), "")
            said = self.ran(TEST_CMD, ONE)
        self.assertIn(STOP, said)

    def test_a_redirect_into_a_log_file_is_not_a_change(self):
        command = "python3 -m unittest tests.test_basket > run.log 2>&1; tail -n 30 run.log"
        for _ in range(5):
            self.assertEqual(self.ran(command, ONE), "")

    def test_line_numbers_and_durations_do_not_make_a_new_error(self):
        for line, took in ((12, "0.004"), (19, "0.120")):
            self.edit()
            self.assertEqual(self.ran(TEST_CMD, unit_output(("test_total", "AssertionError: 4 != 5"), line=line,
                                                            took=took)), "")
        self.edit()
        self.assertIn(STOP, self.ran(TEST_CMD, unit_output(("test_total", "AssertionError: 4 != 5"), line=40)))

    def test_pytest_lines_are_read(self):
        line = "FAILED tests/test_basket.py::test_total - AssertionError: assert 4 == 5\n1 failed in 0.2s\n"
        said = self.tries(3, line, "python3 -m pytest -q tests/test_basket.py 2>&1 | tail -n 3")
        self.assertIn("tests/test_basket.py::test_total", said[2])

    def test_a_pytest_line_cut_of_its_message_is_read_from_the_failure_above_it(self):
        def report(error):
            return ("=================================== FAILURES ===================================\n"
                    "__________________________________ test_total __________________________________\n"
                    f"    def test_total():\n>       assert total() == 5\nE       {error}\n\n"
                    "tests/test_basket.py:12: AssertionError\n"
                    "=========================== short test summary info ============================\n"
                    "FAILED tests/test_basket.py::test_total\n1 failed in 0.2s\n")
        command = "python3 -m pytest -q tests/test_basket.py"
        for error in ("AttributeError: no total", "assert 0 == 5", "assert 4 == 5"):
            self.edit()
            self.assertEqual(self.ran(command, report(error)), "", error)
        self.tries(1, report("assert 4 == 5"), command)
        self.assertIn("assert 4 == 5", self.tries(1, report("assert 4 == 5"), command)[0])

    def test_a_crash_is_read_by_its_last_line(self):
        crash = ('Traceback (most recent call last):\n  File "/srv/shop/load.py", line 3, in <module>\n'
                 "    rows = read()\nValueError: bad row in the price list\n")
        said = self.tries(3, crash, "python3 load.py | head -n 20")
        self.assertIn("ValueError: bad row in the price list", said[2])

    def test_a_crash_without_a_message_in_three_scripts_is_three_errors(self):
        crash = ('Traceback (most recent call last):\n  File "<stdin>", line 1, in <module>\nAssertionError\n')
        for script in ("python3 one.py", "python3 two.py", "python3 three.py"):
            self.edit()
            self.assertEqual(self.broke(script, crash), "")

    def test_reading_a_log_that_holds_a_failure_is_not_a_try(self):
        for command in ("tail -n 40 run.log", "cat /tmp/pytest.log", "grep -A3 FAIL suite.log | head"):
            for _ in range(3):
                self.edit()
                self.assertEqual(self.ran(command, ONE), "", command)

    def test_a_run_that_shows_only_its_summary_counts_for_a_named_test_file(self):
        summary = "Ran 4 tests in 0.004s\n\nFAILED (failures=1)\n"
        said = self.tries(3, summary, "python3 -m unittest tests.test_basket 2>&1 | tail -n 3")
        self.assertEqual(said[:2], ["", ""])
        self.assertIn("test_basket", said[2])

    def test_a_summary_of_the_whole_folder_names_no_error_and_does_not_count(self):
        summary = "Ran 90 tests in 9.1s\n\nFAILED (failures=1)\n"
        self.assertEqual(self.tries(4, summary, "python3 -m unittest discover -s tests 2>&1 | tail -n 3"),
                         ["", "", "", ""])

    def test_a_refused_login_retried_as_it_is_counts_and_recommends_the_owner_logs_in(self):
        said = [self.broke("cloudctl deploy shop", "Error: Unauthorized. Please run `cloudctl login` again.")
                for _ in range(3)]
        self.assertEqual(said[:2], ["", ""])
        self.assertIn(STOP, said[2])
        self.assertIn("cloudctl", said[2])
        self.assertRegex(said[2], r"Recommended: .*(log|access)")

    def test_a_host_that_does_not_answer_recommends_a_later_phase(self):
        said = [self.broke("cloudctl ping", "error: connection refused by shop.example") for _ in range(3)]
        self.assertRegex(said[2], r"Recommended: .*later")

    def test_a_command_that_then_succeeds_resets_its_error(self):
        for _ in range(2):
            self.broke("cloudctl ping", "error: connection refused")
        self.ran("cloudctl ping", "pong\n")
        self.assertEqual([self.broke("cloudctl ping", "error: connection refused") for _ in range(2)], ["", ""])

    def test_a_piped_success_that_still_shows_the_error_resets_nothing(self):
        for _ in range(2):
            self.broke("cloudctl ping | head", "error: connection refused")
        self.ran("cloudctl ping | head", "error: connection refused\n")
        self.assertIn(STOP, self.broke("cloudctl ping | head", "error: connection refused"))

    def test_a_search_or_listing_that_finds_nothing_is_not_a_try(self):
        for command in ("cat notes/todo.txt", "cd /srv/shop && ls build", "grep -rn total src | head",
                        "test -f out/report && cat out/report"):
            for _ in range(4):
                self.assertEqual(self.broke(command, "error: No such file or directory", 2), "", command)

    def test_an_exit_code_with_no_error_text_is_not_counted(self):
        for output in ("", "3 rows\nshop", "  "):
            for _ in range(4):
                self.assertEqual(self.broke("python3 count.py", output), "")

    def test_a_refusal_by_a_safety_rail_is_not_a_try(self):
        for _ in range(4):
            self.assertEqual(self.send({"hook_event_name": "PostToolUseFailure", "tool_name": "Bash",
                                        "tool_input": {"command": "git push -f"}, "is_interrupt": False,
                                        "error": "PreToolUse:Bash hook error: refused: a force push is not allowed"}), "")


class TheMessage(Hook):
    def test_after_the_stop_a_further_failure_gets_a_short_reminder(self):
        full = self.tries(3)[2]
        again = self.tries(1)[0]
        self.assertIn(STOP, again)
        self.assertIn("4 tries", again)
        self.assertIn("test_total", again)
        self.assertLess(len(again), len(full) / 2)

    def test_errors_that_reach_three_together_are_said_in_one_message(self):
        many = unit_output(*[(f"test_{n}", f"AssertionError: {n} != 0") for n in "abcde"])
        said = self.tries(3, many)[2]
        self.assertEqual(said.count(STOP), 1)
        for name in ("test_a", "test_b", "test_c"):
            self.assertIn(name, said)
        self.assertIn("2 more", said)
        self.assertNotIn("test_e", said)

    def test_a_key_in_the_error_is_not_repeated(self):
        for _ in range(3):
            said = self.broke("cloudctl deploy shop", "error: bad token=abcd1234efgh5678 for this project")
        self.assertIn(STOP, said)
        self.assertNotIn("abcd1234efgh5678", said)
        self.assertNotIn("abcd1234efgh5678", (self.ap / "runs" / f"{RUN}.tries.json").read_text())


class WhenItStaysOut(Hook):
    def test_a_subagents_calls_are_not_the_phases_tries(self):
        for _ in range(4):
            self.edit()
            self.assertEqual(self.ran(TEST_CMD, ONE, agent_id="a1"), "")
        self.assertEqual(self.tries(2), ["", ""])

    def test_outside_an_autopilot_phase_nothing_is_done(self):
        for env in ({}, {"AUTOPILOT_RUN_ID": "../x"}):
            for _ in range(4):
                self.assertEqual(self.send({"hook_event_name": "PostToolUseFailure", "tool_name": "Bash",
                                            "tool_input": {"command": "cloudctl ping"},
                                            "error": "Exit code 1\nerror: refused"}, env=env), "")
        self.assertFalse((self.ap / "runs").exists())

    def test_one_phases_tries_are_not_the_next_phases(self):
        self.tries(2)
        for _ in range(2):
            self.assertEqual(self.send({"hook_event_name": "PostToolUse", "tool_name": "Bash",
                                        "tool_input": {"command": TEST_CMD},
                                        "tool_response": {"stdout": ONE}}, env={"AUTOPILOT_RUN_ID": "1201-100000-p2"}), "")

    def test_bad_input_and_a_broken_state_file_never_stop_a_tool(self):
        self.assertEqual(self.send({"hook_event_name": "PostToolUse"}, raw="not json"), "")
        self.assertEqual(self.send({"hook_event_name": "PostToolUse"}, raw="[1, 2]"), "")
        (self.ap / "runs").mkdir(exist_ok=True)
        (self.ap / "runs" / f"{RUN}.tries.json").write_text("{half")
        self.assertEqual(self.tries(2), ["", ""])
        self.assertIn(STOP, self.tries(1)[0])


if __name__ == "__main__":
    unittest.main()
