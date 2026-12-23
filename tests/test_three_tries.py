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
import time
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
            for extra in ({"backgroundTaskId": "b1"}, {"interrupted": True}):
                self.assertEqual(self.send({"hook_event_name": "PostToolUse", "tool_name": "Bash",
                                            "tool_input": {"command": TEST_CMD},
                                            "tool_response": {"stdout": ONE, **extra}}), "", extra)

    def test_polling_for_something_slow_is_a_wait_but_a_short_pause_before_a_check_is_not(self):
        for command in ("sleep 120; python3 status.py", "while ! python3 ready.py; do sleep 5; done",
                        "until python3 ready.py; do sleep 2; done"):
            for _ in range(4):
                self.assertEqual(self.broke(command, "error: not ready"), "", command)
        said = [self.broke("python3 server.py & sleep 2; curl -fsS localhost:8000/health",
                           "curl: (7) Failed to connect: connection refused") for _ in range(3)]
        self.assertIn(STOP, said[2])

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
            whole = "python3 -m pytest tests/test_basket.py | tail -n 5"
            self.tries(2, line, whole)
            self.ran(command, "1 passed in 0.1s\n")
            self.assertIn(STOP, self.tries(1, line, whole)[0], name)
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
        command = "python3 -m pytest -q tests/test_basket.py | tail -n 20"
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


class FoundByTheCheck(Hook):
    """Each of these stopped a phase that was not stuck, or missed one that was."""

    CRASH = ('Traceback (most recent call last):\n  File "/srv/shop/load.py", line 3, in <module>\n'
             "    rows = read()\nValueError: price list is empty\n")

    def test_a_green_run_that_logs_a_traceback_is_a_pass(self):
        self.tries(2)
        self.ran(TEST_CMD, self.CRASH + PASSED)
        self.assertEqual(self.tries(2), ["", ""])
        for _ in range(4):
            self.edit()
            self.assertEqual(self.ran(TEST_CMD, self.CRASH + PASSED), "")

    def test_a_run_whose_exit_status_is_not_hidden_and_is_zero_did_not_crash(self):
        self.assertEqual(self.tries(4, self.CRASH, "bash nightly.sh report"), [""] * 4)

    def test_a_broken_pipe_from_head_is_not_a_crash(self):
        pipe = self.CRASH.replace("ValueError: price list is empty", "BrokenPipeError: [Errno 32] Broken pipe")
        self.assertEqual(self.tries(4, pipe, "python3 report.py | head -n 3"), [""] * 4)

    def test_a_pass_of_something_else_resets_nothing(self):
        line = "FAILED tests/test_basket.py::Basket::test_total - AssertionError: 4 != 5\n1 failed in 0.1s\n"
        command = "python3 -m pytest tests/test_basket.py | tail -n 5"
        for other in ("python3 -m unittest discover -s tests -p test_menu.py",
                      "python3 -m pytest tests/test_basket.py::Basket::test_tax",
                      "python3 -m unittest tests.test_basket.Other",
                      "python3 -m pytest tests/frontend",
                      "grep -n \"pytest\" notes/receipt.md"):
            self.tries(2, line, command)
            self.ran(other, "41 passed in 1s\nOK\n")
            self.assertIn(STOP, self.tries(1, line, command)[0], other)
            self.ran(command, "4 passed in 0.1s\n")

    def test_messages_cut_short_or_ending_in_a_hint_do_not_merge_different_errors(self):
        def report(error):
            return ("_______________________ test_total_with_tax _______________________\n"
                    f"E       {error}\nE       Use -v to get more diff\n\n"
                    "=========================== short test summary info ============================\n"
                    "FAILED tests/test_basket.py::test_total_with_tax - AssertionErro...\n1 failed in 0.2s\n")
        for error in ("AssertionError: no price for tea", "AssertionError: tax is missing", "assert 4 == 5"):
            self.edit()
            self.assertEqual(self.ran("python3 -m pytest -q tests/test_basket.py | tail -n 20", report(error)), "")

    def test_fewer_failures_each_time_is_progress(self):
        command = "python3 -m unittest tests.test_basket 2>&1 | tail -n 3"
        for count in (3, 2, 1):
            self.edit()
            self.assertEqual(self.ran(command, f"Ran 4 tests in 0.1s\n\nFAILED (failures={count})\n"), "")

    def test_a_status_code_in_a_test_recommends_parking_not_a_login(self):
        for error in ("AssertionError: 401 != 200", "AssertionError: 503 != 200"):
            said = self.tries(3, unit_output(("test_login", error)))[2]
            self.assertRegex(said, r"Recommended: park")
            self.ran(TEST_CMD, PASSED)

    def test_no_option_tells_a_phase_to_start_the_next_story_itself(self):
        said = self.tries(3)[2]
        self.assertNotIn("take the next", said)
        self.assertIn("end the phase", said)

    def test_a_very_long_line_is_read_quickly(self):
        began = time.monotonic()
        for output in ("a1" * 60_000, "FAILED a.py" + "::x" * 30 + " !", "x@" * 30_000 + " error"):
            self.broke("python3 dump.py", output)
            self.ran("python3 -m pytest x | cat", output)
        self.assertLess(time.monotonic() - began, 10)

    def test_different_outputs_that_end_in_the_same_line_are_different_errors(self):
        for message in ("a.py:3:1: unused import os", "a.py:9:5: name is not defined", "b.py:1:1: missing colon"):
            self.assertEqual(self.broke("lint check .", f"{message}\nFound 1 error."), "")

    def test_a_success_of_the_same_subcommand_resets(self):
        for n in range(5):
            self.assertEqual(self.broke(f'git commit -m "part {n}"', "error: the hook refused this commit"), "", n)
            self.ran(f'git commit -m "part {n}, again"', "[chain/x 1a2b3c4] part\n")

    def test_writing_notes_or_dumps_is_not_a_change(self):
        self.ran(TEST_CMD, ONE)
        for path in ("docs/notes.md", "/srv/shop/run.log"):
            self.edit(path, tool="Write")
            self.assertEqual(self.ran(TEST_CMD, ONE), "")
        self.ran("python3 dump.py > /tmp/rows.json", "")
        for _ in range(3):
            self.assertEqual(self.ran(TEST_CMD, ONE), "")

    def test_an_inline_script_that_is_rewritten_and_fails_the_same_way_is_tried_again(self):
        crash = self.CRASH.replace("ValueError: price list is empty", "KeyError: 'price'")
        said = [self.broke(f"python3 - <<'E'\nrows = read({n})\nprint(rows['price'])\nE", crash) for n in range(3)]
        self.assertEqual(said[:2], ["", ""])
        self.assertIn(STOP, said[2])

    def test_other_ways_of_changing_a_file_count(self):
        for change in ("cp fixed/basket.py basket.py", "perl -pi -e 's/4/5/' basket.py",
                       "git checkout HEAD~1 -- basket.py", "git stash pop", "ruff check --fix .", "mv a.py basket.py"):
            self.ran(change, "")
            said = self.ran(TEST_CMD, ONE)
            self.ran(change, "")
            self.ran(TEST_CMD, ONE)
            self.ran(change, "")
            self.assertIn("tries have", self.ran(TEST_CMD, ONE), change)
            self.ran(TEST_CMD, PASSED)

    def test_a_log_name_with_a_time_in_it_is_the_same_error(self):
        said = [self.broke("npm run build", f"npm error A complete log: /home/x/.npm/2026-01-0{n}T07_10_1{n}_123Z-debug.log")
                for n in (1, 2, 3)]
        self.assertIn(STOP, said[2])

    def test_a_known_value_never_reaches_the_message_or_the_state_in_part(self):
        for value in ("1234abcd-4b2e-4d6a-9f1c-77aa88bb99cc", "qwertyzuiopasdfghjkl-invented-value-000111222"):
            line = "error: " + "x " * 100 + f"rejected {value}"
            for _ in range(3):
                said = self.send({"hook_event_name": "PostToolUseFailure", "tool_name": "Bash",
                                  "tool_input": {"command": "cloudctl push"}, "is_interrupt": False,
                                  "error": f"Exit code 1\n{line}\nerror: {value}"},
                                 env={"AUTOPILOT_RUN_ID": RUN, "SHOP_TOKEN": value})
            state = (self.ap / "runs" / f"{RUN}.tries.json").read_text()
            for part in (value[:12], value[-12:]):
                self.assertNotIn(part, state + said)

    def test_a_test_file_run_as_a_script_resets_when_it_passes(self):
        output = ONE.replace("tests.test_basket.Basket", "__main__.Basket")
        self.tries(2, output, "python3 tests/test_basket.py 2>&1 | tail -n 20")
        self.ran("python3 tests/test_basket.py 2>&1 | tail -n 20", PASSED)
        self.assertEqual(self.tries(2, output, "python3 tests/test_basket.py 2>&1 | tail -n 20"), ["", ""])

    def test_a_pattern_with_a_bar_in_quotes_is_not_a_run(self):
        self.assertEqual(self.tries(4, ONE, 'grep -nE "make|python3 |FAIL|Error" run.log'), [""] * 4)


class FoundOnTheSecondLook(Hook):
    CRASH = ('Traceback (most recent call last):\n  File "<stdin>", line 2, in <module>\n'
             "KeyError: 'id'\n")

    def test_an_inline_script_that_is_corrected_and_passes_resets(self):
        for form in ("python3 - <<'E'\nprint(row{n}['id'])\nE", 'python3 -c "import shop.part{n}"'):
            for n in range(4):
                self.assertEqual(self.broke(form.format(n=n), self.CRASH), "", form)
                self.ran(form.format(n=f"{n}0"), "fine\n")

    def test_a_script_that_edits_a_file_is_not_the_corrected_script(self):
        said = []
        for n in range(3):
            self.ran("python3 - <<'E'\nopen('basket.py','w').write('x')\nE", "")
            said.append(self.broke(f"python3 - <<'E'\nprint(row{n}['id'])\nE", self.CRASH))
        self.assertIn(STOP, said[2])

    def test_a_commit_message_in_a_heredoc_is_not_an_inline_script(self):
        commit = "git commit -m \"$(cat <<'EOF'\npart {n}\nEOF\n)\""
        for n in range(4):
            self.assertEqual(self.broke(commit.format(n=n), "error: the hook refused this commit"), "", n)
            self.ran(commit.format(n=f"{n}, again"), "[chain/x 1a2b3c4] part\n")

    def test_an_id_or_a_hash_in_the_output_does_not_make_a_new_error(self):
        for ids in (("build?id=1f4c9a2e-77b1-4c0d-9e3a-5b6f7a8c9d0e", "build?id=aa31be90-1c2d-4e5f-8a9b-0c1d2e3f4a5b",
                     "build?id=9d8c7b6a-5e4f-4321-b0a9-f8e7d6c5b4a3"), ("commit 3fa9c1d", "commit 8be02af", "commit c41d9aa")):
            said = [self.broke("cloudctl deploy shop", f"Logs: {one}\nerror: deploy failed: no start command")
                    for one in ids]
            self.assertIn(STOP, said[2], ids[0])

    def test_another_subcommand_that_passes_resets_nothing(self):
        for failing, passing in (("python3 cli.py deploy", "python3 cli.py status"), ("npm run build", "npm run lint"),
                                 ('curl -fsS "https://shop.example/hook"', 'curl -fsS "https://shop.example/health"')):
            said = []
            for _ in range(3):
                said.append(self.broke(failing, f"error: {failing.split()[0]} was refused here"))
                self.ran(passing, "fine\n")
            self.assertIn(STOP, said[2], failing)

    def test_writing_a_scratch_probe_or_a_backup_is_not_a_change_of_code(self):
        self.ran(TEST_CMD, ONE)
        for n, change in enumerate(("cat > /tmp/s/probe0.py <<'E'\nprint(1)\nE", "cp basket.py /tmp/s/basket.bak.py",
                                    "sed -i 's/1/2/' /tmp/s/probe0.py")):
            self.ran(change, "")
            self.edit(f"/tmp/s/probe{n}.py", tool="Write")
            self.assertEqual(self.ran(TEST_CMD, ONE), "", change)
        self.ran("cp /tmp/s/fixed.py basket.py", "")
        self.ran(TEST_CMD, ONE)
        self.ran("cp /tmp/s/fixed.py basket.py", "")
        self.assertIn(STOP, self.ran(TEST_CMD, ONE))

    def test_a_scratch_script_that_is_the_thing_being_fixed_counts_its_own_edits(self):
        said = []
        for _ in range(3):
            self.edit("/tmp/s/probe.py")
            said.append(self.broke("python3 /tmp/s/probe.py", self.CRASH))
        self.assertIn(STOP, said[2])

    def test_a_pipe_inside_bash_c_and_an_apostrophe_in_a_comment_hide_nothing(self):
        for command in ('bash -c "python3 -m unittest tests.test_basket 2>&1 | tail -n 30"',
                        "# the test that's still red\npython3 -m unittest tests.test_basket 2>&1 | grep -E 'FAIL|Error|^'"):
            self.assertIn(STOP, self.tries(3, ONE, command)[2], command)
            self.ran(TEST_CMD, PASSED)

    def test_a_log_file_after_tee_is_not_a_test_folder(self):
        line = "FAILED tests/test_basket.py::test_total - AssertionError: 4 != 5\n1 failed in 0.1s\n"
        self.tries(2, line, "python3 -m pytest tests/test_basket.py | tail -n 5")
        self.ran("python3 -m pytest -q 2>&1 | tee logs/run.log", "41 passed in 3s\n")
        self.assertEqual(self.tries(2, line, "python3 -m pytest tests/test_basket.py | tail -n 5"), ["", ""])


    def test_a_line_continued_with_a_folder_still_counts(self):
        said = [self.broke("grep -rn total \\\n  src/\ncloudctl deploy shop", "error: deploy failed") for _ in range(3)]
        self.assertIn(STOP, said[2])

    def test_a_hash_in_a_shell_expansion_is_not_a_comment(self):
        command = 'echo ${#files[@]}; python3 -m unittest tests.test_basket 2>&1 | tail -n 30'
        self.assertIn(STOP, self.tries(3, ONE, command)[2])

    def test_python_and_python3_are_one_interpreter_to_a_corrected_script(self):
        for n in range(4):
            self.assertEqual(self.broke(f"python3 - <<'E'\nimport shop{n}\nE", self.CRASH), "", n)
            self.ran(f".venv/bin/python - <<'E'\nimport shop{n}\nE", "fine\n")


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
