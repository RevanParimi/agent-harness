"""HARNESS-31, part 2 (owner, 24 Dec 2026): the next phase starts while the runner tests and makes a push.

Run: python3 -B -m unittest discover -s /home/coder/project/autopilot/tests

The real autopilot.sh on throwaway repositories (test_box_events.Sandbox, its own tmux socket). The stand-in
for the suite logs each run's beginning, says so if two overlap, and waits, when a test says so, until it is
let go: never more than a minute. Every test ends what it started.
"""
from __future__ import annotations

import os
import signal
import sys
import time
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_box_events import SOURCE  # noqa: E402
from test_push_copy import ANOMALY  # noqa: E402
from test_story_suite import Story, processes_of  # noqa: E402

STAND_IN = r'''echo "begin $(pwd -P) $(git rev-parse HEAD)" >> "$SCEN/runs.log"
mkdir "$SCEN/running" 2>/dev/null || echo overlap >> "$SCEN/runs.log"
[ -f "$SCEN/act.sh" ] && . "$SCEN/act.sh"
i=0; while [ -f "$SCEN/hold" ] && [ $i -lt 600 ]; do /bin/sleep 0.1; i=$((i+1)); done
rmdir "$SCEN/running" 2>/dev/null
echo "end $(pwd -P)" >> "$SCEN/runs.log"'''
# in a phase: wait, at most a minute, for something to be true
UNTIL = 'until_() { i=0; while ! eval "$1" && [ $i -lt 600 ]; do /bin/sleep 0.1; i=$((i+1)); done; }'
ORIGIN = 'git -C "$AUTOPILOT_ORIGIN" rev-parse main'


class Beside(Story):
    def setUp(self):
        super().setUp()
        self.env["AUTOPILOT_ORIGIN"] = str(self.origin)
        self.scenario("during_suite.sh", STAND_IN)
        self.old = self.pushed()
        self.finished = self.commit_file("done.py", "v = 2\n")

    def phase_script(self, n: int, *lines: str) -> None:
        self.scenario(f"phase{n}.sh", "\n".join((UNTIL, *lines)))

    def read(self, name: str) -> str:
        path = self.scen / name
        return path.read_text() if path.exists() else ""

    def runs_of(self, what: str) -> list[str]:
        return [line for line in self.read("runs.log").splitlines() if line.startswith(what)]

    def prompt(self, n: int) -> str:
        found = [i for i in self.run_ids() if i.endswith(f"-p{n}")]
        return (self.ap / "runs" / f"{found[0]}.prompt").read_text()


class TheNextPhase(Beside):
    def test_it_starts_while_the_push_is_tested_and_exactly_that_commit_is_pushed(self):
        self.hold()
        self.phase_script(1,
            "until_ 'grep -q ^begin \"$SCEN/runs.log\"'",
            f'{ORIGIN} > "$SCEN/midway"',                          # the suite holds: nothing is pushed yet
            '"$SANDBOX_AP/autopilot.sh" pushing > "$SCEN/said"',
            '"$SANDBOX_AP/autopilot.sh" proof > "$SCEN/proof"; echo "rc $?" >> "$SCEN/proof"',   # it runs tests
            'commit',                                              # and main moves on meanwhile
            'git -C "$AUTOPILOT_REPO" rev-parse HEAD > "$SCEN/later"',
            'rm -f "$SCEN/hold"',
            "until_ '[ \"$(git -C \"$AUTOPILOT_ORIGIN\" rev-parse main)\" != " + self.old + " ]'",
            f'{ORIGIN} > "$SCEN/first"',
            'finish NOTHING_LEFT')
        self.run_autopilot(max_phases=1)
        log = self.runner_log()
        self.assertEqual(self.read("midway").strip(), self.old, log)
        self.assertEqual(self.read("first").strip(), self.finished, log)
        later = self.read("later").strip()
        self.assertEqual(self.pushed(), later, log)              # the end of the run carries the rest,
        self.assertEqual([line.split()[2] for line in self.runs_of("begin")], [self.finished, later])   # tested too
        self.assertIn(f"testing a push of {self.finished[:7]}", self.read("said"))
        self.assertIn("# The runner is testing a push", self.prompt(1))
        self.assertIn(self.finished[:7], self.prompt(1))
        self.assertIn("no test, proof", self.prompt(1))
        for part in ("browser, screenshots, bench", "the app redeploys", "start no production write",
                     "do not edit the harness scripts the push runs"):
            self.assertIn(part, self.prompt(1))
        self.assertIn("proof not run", self.read("proof"))
        self.assertIn("rc 6", self.read("proof"))

    def test_one_push_and_one_suite_at_a_time_over_several_phases(self):
        self.hold()
        self.phase_script(1, "until_ 'grep -q ^begin \"$SCEN/runs.log\"'", 'commit', 'finish DONE')
        self.phase_script(2, 'grep -c ^begin "$SCEN/runs.log" > "$SCEN/during2"', 'commit', 'finish DONE')
        self.phase_script(3, 'rm -f "$SCEN/hold"', "until_ 'grep -q ^end \"$SCEN/runs.log\"'", 'finish NOTHING_LEFT')
        self.run_autopilot(max_phases=3)
        self.assertEqual(self.read("during2").strip(), "1", self.runner_log())
        self.assertNotIn("overlap", self.read("runs.log"))
        self.assertEqual(self.pushed(), self.git("rev-parse", "main"), self.runner_log())
        for n in (2, 3):                                         # each phase beside it is told
            self.assertIn("# The runner is testing a push", self.prompt(n))

    def test_a_commit_taken_off_main_during_the_suite_is_not_pushed(self):
        self.hold()
        self.phase_script(1,
            "until_ 'grep -q ^begin \"$SCEN/runs.log\"'",
            'git -C "$AUTOPILOT_REPO" reset -q --hard HEAD~1; commit',      # the phase took it back
            'rm -f "$SCEN/hold"',
            "until_ 'grep -q ^end \"$SCEN/runs.log\"'", 'finish NOTHING_LEFT')
        self.run_autopilot(max_phases=1)
        self.assertIn("push: main was rewritten during the suite", self.runner_log())
        sent = self.git("log", "--format=%H", "main", cwd=self.origin)
        self.assertNotIn(self.finished, sent)

    def test_the_pushs_note_waits_for_the_phase_it_ran_beside(self):
        # a note in the middle of a phase would part that phase's entry from the token line the runner adds after it
        self.phase_script(1, f"until_ '[ \"$({ORIGIN})\" != {self.old} ]'",
                          "until_ '[ ! -e \"$SANDBOX_AP/flags/push_testing\" ]'", '/bin/sleep 0.5',
                          f'cp "{self.owner}" "$SCEN/midway"', 'echo "### the phase entry" >> "' + str(self.owner) + '"',
                          'finish NOTHING_LEFT')
        self.run_autopilot(max_phases=1)
        self.assertNotIn("Pushed 1 waiting commit", self.read("midway"))
        notes = self.notes()
        self.assertIn("Pushed 1 waiting commit", notes, self.runner_log())
        self.assertLess(notes.index("### the phase entry"), notes.index("Pushed 1 waiting commit"))

    def test_a_suite_stopped_for_memory_is_not_called_a_red_test(self):
        self.scenario("suite_rc", "3")
        self.phase_script(1, "until_ 'grep -q ^end \"$SCEN/runs.log\"'", 'finish NOTHING_LEFT')
        self.run_autopilot(max_phases=1)
        self.assertEqual(self.pushed(), self.old)
        self.assertIn("exit 3: the guard stopped it for memory, not a red test", self.runner_log())
        self.assertIn("not a red test", self.notes())

    def test_a_red_suite_beside_a_phase_pushes_nothing(self):
        self.scenario("suite_rc", "1")
        self.phase_script(1, "until_ 'grep -q ^end \"$SCEN/runs.log\"'", 'finish NOTHING_LEFT')
        self.run_autopilot(max_phases=1)
        self.assertEqual(self.pushed(), self.old)
        self.assertIn("push: suite failed; not pushed", self.runner_log())

    def test_a_box_event_during_the_suite_holds_the_push_and_the_next_phase(self):
        self.scenario("act.sh", 'i=0; while [ ! -f "$SCEN/count" ] && [ $i -lt 600 ]; do /bin/sleep 0.1; i=$((i+1)); done\n'
                      + ANOMALY)                                  # once the phase beside it has started
        self.phase_script(1, "until_ 'grep -q ^end \"$SCEN/runs.log\"'", 'finish DONE')
        self.run_autopilot(max_phases=2)
        self.assertEqual(self.pushed(), self.old, self.runner_log())
        self.assertEqual(self.launched(), 1)

    def test_with_the_clean_copy_off_the_push_is_still_made_first(self):
        self.ap_sh("pushcopy", "off")
        self.phase_script(1, f'{ORIGIN} > "$SCEN/at_start"', 'finish NOTHING_LEFT')
        self.run_autopilot(max_phases=1)
        self.assertEqual(self.read("at_start").strip(), self.finished, self.runner_log())
        self.assertNotIn("# The runner is testing a push", self.prompt(1))


class StoppingIt(Beside):
    def test_stop_lets_the_push_finish_before_the_runner_ends(self):
        self.hold()
        self.phase_script(1, "until_ 'grep -q ^begin \"$SCEN/runs.log\"'", 'touch "$SANDBOX_AP/flags/stop"', 'finish DONE')
        self.assertEqual(self.ap_sh("start", "4").returncode, 0)
        self.wait_for(lambda: "runner waits for the push under way to end" in self.runner_log(), "the wait")
        self.assertTrue(self.running())                          # it does not end over a push under way
        self.assertEqual(self.pushed(), self.old)
        self.release()
        self.wait_for(lambda: not self.running(), "the runner to end")
        self.assertEqual(self.pushed(), self.finished, self.runner_log())
        self.assertEqual(self.launched(), 1)

    def test_stop_now_ends_it_and_says_what_reached_origin(self):
        self.hold()
        self.phase_script(1, 'read -r _')                        # a phase that is still working
        self.assertEqual(self.ap_sh("start", "1").returncode, 0)
        self.wait_for(lambda: bool(self.runs_of("begin")) and self.launched() == 1, "the suite and the phase")
        done = self.ap_sh("stop", "now")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.wait_for(lambda: not self.running(), "the runner to end")
        self.wait_for(lambda: not [p for p in processes_of(str(self.ap))
                                   if "prepush-suite" in self.cmdline(p)], "the suite to end", 20)
        self.assertEqual(self.pushed(), self.old)
        self.assertIn("stop now ended the push under way; 1 commit(s) still wait", self.runner_log())
        self.assertIn("no push is running", self.ap_sh("pushing").stdout)
        time.sleep(1)
        self.assertEqual(self.pushed(), self.old)                # nothing of it goes on to push
        self.release()
        self.phase_script(1, 'finish NOTHING_LEFT')              # and the next start pushes as usual
        (self.scen / "count").unlink()
        self.scenario("during_suite.sh", "true")
        self.run_autopilot(max_phases=1)
        self.assertEqual(self.pushed(), self.finished, self.runner_log())

    def lock_holders(self) -> list[int]:
        lock, held = os.stat(self.ap / "flags" / "push.lock"), []
        for pid in processes_of(str(self.ap)):
            try:
                if any(os.path.samestat(os.stat(fd), lock) for fd in Path(f"/proc/{pid}/fd").iterdir()):
                    held.append(pid)
            except OSError:
                pass
        return held

    def suite_processes(self) -> list[int]:
        return [p for p in processes_of(str(self.ap)) if "prepush-suite" in self.cmdline(p)]

    def ended_by_stop_now(self) -> None:
        done = self.ap_sh("stop", "now")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.wait_for(lambda: not self.suite_processes(), "the push's suite to end", 20)
        self.wait_for(lambda: not self.running(), "the runner to end")
        self.assertIn("no push is running", self.ap_sh("pushing").stdout)
        time.sleep(1)
        self.assertEqual(self.pushed(), self.old)
        self.assertIn("commit(s) still wait", self.runner_log())

    def test_stop_now_also_writes_the_note_of_a_push_that_had_ended(self):
        self.phase_script(1, 'read -r _')
        self.assertEqual(self.ap_sh("start", "1").returncode, 0)
        self.wait_for(lambda: self.pushed() != self.old and self.launched() == 1
                      and "no push is running" in self.ap_sh("pushing").stdout, "the push to end beside the phase")
        self.assertNotIn("Pushed 1 waiting commit", self.notes())      # it waits for the phase's own entry
        self.assertEqual(self.ap_sh("stop", "now").returncode, 0)
        self.wait_for(lambda: not self.running(), "the runner to end")
        self.assertIn("Pushed 1 waiting commit", self.notes(), self.runner_log())

    def test_stop_now_ends_the_push_the_runner_makes_at_its_end(self):
        self.git("push", "-q", "origin", "main")
        self.old = self.pushed()
        self.phase_script(1, 'commit', 'touch "$SCEN/hold"', 'finish NOTHING_LEFT')
        self.assertEqual(self.ap_sh("start", "1").returncode, 0)
        self.wait_for(lambda: bool(self.runs_of("begin")), "the suite of the push at the end")
        self.ended_by_stop_now()

    def test_stop_now_ends_the_suite_of_a_push_whose_leader_is_gone(self):
        self.hold()
        self.phase_script(1, 'read -r _')
        self.assertEqual(self.ap_sh("start", "1").returncode, 0)
        self.wait_for(lambda: bool(self.runs_of("begin")) and self.launched() == 1, "the suite and the phase")
        leaders = [p for p in self.lock_holders() if "autopilot.sh" in self.cmdline(p)]     # the push job
        self.assertTrue(leaders)
        for pid in leaders:
            os.kill(pid, signal.SIGKILL)
        self.assertTrue(self.suite_processes())                  # its suite lives on and holds the lock
        self.ended_by_stop_now()

    @staticmethod
    def cmdline(pid: int) -> str:
        try:
            return Path(f"/proc/{pid}/cmdline").read_bytes().decode(errors="replace")
        except OSError:
            return ""


class TheSuiteBeside(Beside):
    def test_it_runs_with_every_signal_as_in_the_foreground(self):
        self.scenario("act.sh", 'grep SigIgn /proc/self/status >> "$SCEN/signals"')
        self.phase_script(1, "until_ 'grep -q ^end \"$SCEN/runs.log\"'", 'finish NOTHING_LEFT')
        self.run_autopilot(max_phases=1)
        self.assertEqual(int(self.read("signals").split()[1], 16) & 0b110, 0, "SIGINT or SIGQUIT is ignored")


class ItsOwnSuite(Beside):
    def test_a_phase_that_needs_a_suite_waits_for_the_lock_not_the_runner(self):
        self.hold()
        self.phase_script(1,
            "until_ 'grep -q ^begin \"$SCEN/runs.log\"'",
            '"$SANDBOX_AP/autopilot.sh" pushing wait > "$SCEN/waited" & waiter=$!',
            '/bin/sleep 1; kill -0 $waiter && echo still > "$SCEN/still"',
            'rm -f "$SCEN/hold"', 'wait $waiter; echo "rc $?" >> "$SCEN/waited"', 'finish NOTHING_LEFT')
        self.run_autopilot(max_phases=1)
        self.assertEqual(self.read("still").strip(), "still")
        self.assertIn("rc 0", self.read("waited"))

    def test_a_storys_suite_started_during_a_push_runs_after_it(self):
        self.hold()
        self.phase_script(1,
            "until_ 'grep -q ^begin \"$SCEN/runs.log\"'",
            f'"$SANDBOX_AP/autopilot.sh" suite start {self.finished} > "$SCEN/started"',
            '/bin/sleep 1; grep -c ^begin "$SCEN/runs.log" > "$SCEN/during"',
            'rm -f "$SCEN/hold"',
            f"until_ '[ -e \"$SANDBOX_AP/runs/suite/{self.finished}.done\" ]'", 'finish NOTHING_LEFT')
        self.run_autopilot(max_phases=1)
        self.assertEqual(self.read("during").strip(), "1", self.runner_log())
        self.assertNotIn("overlap", self.read("runs.log"))
        where = [line.split()[1] for line in self.runs_of("begin")]
        self.assertEqual(where[:2], [str(self.copy.resolve()), str(self.story.resolve())])
        self.result(self.finished, 0)


class ProtocolRules(unittest.TestCase):
    def test_a_phase_is_told_how_to_work_beside_a_push(self):
        text = " ".join((SOURCE / "protocol.md").read_text().split())
        for part in ("The runner may be testing a push when your phase starts", "`autopilot.sh pushing wait`",
                     "do not amend or rebase", "no test, no proof"):
            self.assertIn(part, text)


if __name__ == "__main__":
    unittest.main()
