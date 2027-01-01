"""The evening triage (owner, 10 Dec 2026): one daily scheduler, and the runner's triage run.

Run: python3 -B -m unittest discover -s /home/coder/project/autopilot/tests

Nothing real is touched: the scheduler's commands and the witness are replaced; the runner tests
use OPS-004's sandbox (its own tmux server, a stand-in for Claude).
"""
from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from test_box_events import SOURCE, Sandbox
from test_prod_triage import error, load_module


class Scheduler(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="evening-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        spec = importlib.util.spec_from_file_location("evening_under_test", SOURCE / "evening.py")
        self.m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.m)
        m = self.m
        m.AP = self.tmp
        m.STATE, m.OFF = self.tmp / "flags/evening.json", self.tmp / "flags/evening_off"
        m.PENDING, m.TAKEN = self.tmp / "triage-for-handoff.md", self.tmp / "triage-for-handoff.taken"
        m.LOG, m.OWNER_LOG = self.tmp / "autopilot.log", self.tmp / "SESSION_LOG.md"
        (self.tmp / "flags").mkdir()
        (self.tmp / "account").write_text("b\n")
        self.pings, self.reads, self.starts = [], [], []
        m.ping = lambda ok, word: self.pings.append((ok, word))
        self.read_rc, self.causes = [0], True         # the last rc repeats
        self.running, self.dirty, self.start = False, "", (0, "autopilot started on account b")
        m.command = self.command

    def command(self, args, limit_s, cwd=None):
        if args[0] == "tmux":
            return (0 if self.running else 1), ""
        if args[0] == "git":
            return 0, self.dirty
        if args[0].endswith("autopilot.sh"):
            self.starts.append(args[1:])
            return self.start
        self.reads.append(args[3:])
        rc = self.read_rc.pop(0) if len(self.read_rc) > 1 else self.read_rc[0]
        if rc == 0 and self.causes or rc and "--retry" not in args:
            self.m.PENDING.write_text("a cause\n")
        return rc, "triage line"

    def at(self, hour, minute=0, day=10):
        self.m.tick(datetime(2026, 12, day, hour, minute, tzinfo=self.m.IST))

    def state(self):
        return json.loads(self.m.STATE.read_text())

    def test_it_reads_once_a_day_from_1830_and_starts_one_run_on_the_last_account(self):
        self.at(6); self.at(18, 29)
        self.assertEqual(self.reads, [])
        self.at(18, 30); self.at(18, 31); self.at(23, 59)
        self.assertEqual(len(self.reads), 1)
        self.assertEqual(self.starts, [["start", "triage", "1", "b"]], "files only: fixes wait for the owner")
        self.assertEqual(self.pings, [(True, "ok")])
        self.at(9, day=11)                              # the next morning: nothing
        self.assertEqual(len(self.reads), 1)
        self.at(18, 30, day=11)
        self.assertEqual((len(self.reads), len(self.starts)), (2, 2))

    def test_a_box_that_was_down_at_1830_catches_up_the_same_evening(self):
        self.at(21, 5)
        self.assertEqual((len(self.reads), len(self.starts)), (1, 1))

    def test_a_new_version_of_the_file_is_taken_up_without_a_restart_by_hand(self):
        class Stop(BaseException):
            pass
        m, started = self.m, []
        own = self.tmp / "evening.py"
        shutil.copy(SOURCE / "evening.py", own)
        turns = iter([lambda: None, lambda: own.write_text(own.read_text() + "\nbroken("),      # half written: not taken
                      lambda: own.write_text((SOURCE / "evening.py").read_text() + "\n# new\n")])
        def sleep(_):
            next(turns, lambda: self.fail("the new version was not taken up"))()
        def execv(program, args):
            started.append(args)
            raise Stop
        with mock.patch.object(m, "OWN", own), mock.patch.object(m, "tick"), mock.patch.object(m, "collect_log", lambda s: ""), \
                mock.patch.object(m, "tidy_grants", lambda s: ""), mock.patch.object(m, "sunday_checks", lambda s: {}), \
                mock.patch.object(m.time, "sleep", sleep), mock.patch.object(m.os, "execv", execv), self.assertRaises(Stop):
            m.main([])
        self.assertEqual([a[1:] for a in started], [["-I", str(own)]])
        self.assertIn("new version", m.LOG.read_text())

    def test_no_cause_starts_nothing(self):
        self.causes = False
        self.at(18, 30); self.at(18, 31)
        self.assertEqual(self.starts, [])
        self.assertEqual(self.pings, [(True, "ok")])
        self.assertEqual(self.state()["phase"], "none")

    def test_a_run_the_owner_stopped_is_not_started_again(self):
        self.at(18, 30)
        self.assertTrue(self.m.PENDING.exists(), "the list is still there, as after `stop now`")
        for minute in range(31, 60):
            self.at(18, minute)
        self.assertEqual(len(self.starts), 1)

    def test_a_short_failure_is_retried_and_leaves_no_cause(self):
        self.read_rc, self.causes = [3, 0], False
        self.at(18, 30); self.at(18, 35)
        self.assertEqual(len(self.reads), 1, "not before ten minutes")
        self.at(18, 40)
        self.assertEqual(self.reads, [["--force", "--retry"]] * 2)
        self.assertEqual((self.pings, self.starts), ([(True, "ok")], []))

    def test_three_failures_fail_the_witness_once_and_reach_a_phase(self):
        self.read_rc = [3]
        for minute in (30, 40, 50, 59):
            self.at(18, minute)
        self.assertEqual(self.reads, [["--force", "--retry"], ["--force", "--retry"], ["--force"]])
        self.assertEqual(self.pings, [(False, "failed:read")])
        self.assertEqual(len(self.starts), 1)

    def test_uncommitted_work_holds_the_start_until_the_checkout_is_clean(self):
        self.dirty = " M core/x.py"
        for minute in (30, 31, 32):
            self.at(18, minute)
        self.assertEqual(self.starts, [])
        self.assertEqual(self.m.LOG.read_text().count("uncommitted files"), 1, "said once")
        self.dirty = ""
        self.at(19)
        self.assertEqual(len(self.starts), 1)

    def test_a_running_autopilot_takes_the_list_itself(self):
        self.running = True
        self.at(18, 30)
        self.assertEqual(self.starts, [])
        self.m.PENDING.unlink()                         # its next phase moved it
        self.at(18, 50)
        self.assertEqual((self.starts, self.state()["phase"]), ([], "taken"))

    def test_a_runner_that_only_waits_to_push_is_taken_over(self):
        self.running = True
        (self.tmp / "flags/push_wait").touch()
        self.at(18, 30)
        self.assertEqual(len(self.starts), 1)

    def test_a_list_nobody_could_work_fails_the_witness_and_is_written_down(self):
        self.start = (1, "box event\nNot started.")
        self.at(18, 30); self.at(23, 59)
        self.assertEqual(self.pings, [(True, "ok")])
        self.at(0, 31, day=11); self.at(0, 32, day=11)
        self.assertEqual(self.pings, [(True, "ok"), (False, "failed:list not worked")])
        self.assertEqual(self.m.OWNER_LOG.read_text().count("Not started."), 1)
        self.assertTrue(self.m.PENDING.exists())

    def test_a_list_a_cut_off_phase_had_taken_waits_again(self):
        self.causes = False
        self.m.TAKEN.write_text("yesterday's cause\n")
        self.at(18, 30)
        self.assertIn("yesterday's cause", self.m.PENDING.read_text())
        self.assertFalse(self.m.TAKEN.exists())
        self.assertEqual(len(self.starts), 1)

    def test_a_taken_list_is_left_alone_while_a_phase_works_it(self):
        self.causes, self.running = False, True
        self.m.TAKEN.write_text("in work\n")
        self.at(18, 30)
        self.assertTrue(self.m.TAKEN.exists())

    def test_the_harness_log_is_collected_and_a_failure_is_said_once(self):
        answers = [(1, "2 failed"), (1, "2 failed"), (0, "fine"), (1, "again")]
        self.m.command = lambda args, limit_s, cwd=None: (self.assertEqual(args[-1], "collect"), answers.pop(0))[1]
        said = ""
        for _ in range(4):
            said = self.m.collect_log(said)
        self.assertEqual(self.m.LOG.read_text().count("was not collected whole"), 2)

    def test_off_means_off(self):
        self.m.OFF.touch()
        self.at(18, 30)
        self.assertEqual(self.reads, [])
        self.assertIn("OFF", self.m.status_line())


class Witness(unittest.TestCase):
    """The check-in itself, against a server on this box."""

    def test_the_key_goes_to_the_witness_only_and_a_failure_never_holds_the_run(self):
        import http.server
        import threading
        got = []

        class Handler(http.server.BaseHTTPRequestHandler):
            def do_POST(self):
                got.append((self.path, self.rfile.read(int(self.headers["Content-Length"]))))
                self.send_response(200); self.end_headers()

            def log_message(self, *a):
                pass

        server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        spec = importlib.util.spec_from_file_location("evening_ping", SOURCE / "evening.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        with tempfile.TemporaryDirectory() as tmp:
            m.LOG, m.PING_KEY = Path(tmp) / "log", Path(tmp) / "key"
            m.PING_KEY.write_text("SeCrEt-1\n")
            m.PING_URL = f"http://127.0.0.1:{server.server_port}"
            m.ping(True, "ok"); m.ping(False, "failed:read")
            server.shutdown(); server.server_close()
            self.assertEqual(got, [("/SeCrEt-1/evening_triage", b"ok"),
                                   ("/SeCrEt-1/evening_triage/fail", b"failed:read")])
            m.ping(True, "ok")                          # the witness is gone
            self.assertIn("was not told", m.LOG.read_text())
            self.assertNotIn("SeCrEt-1", m.LOG.read_text())


class Reads(unittest.TestCase):
    """prod_triage.py: an earlier read of the day no longer takes the evening's place."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.m = load_module(Path(self._tmp.name))
        self.calls = 0
        self.m.probe = self.probe

    def probe(self, since):
        self.calls += 1
        return {"alerts": [], "errors": [error("yfinance", "t")], "other_alerts": {}, "notes": [],
                "error_rows": 3}

    def aged(self, hours):
        last = json.loads(self.m.LAST.read_text())
        last["until_utc"] = (datetime.fromisoformat(last["until_utc"]) - timedelta(hours=hours)).isoformat()
        last["day"] = "2026-12-01"
        self.m.LAST.write_text(json.dumps(last))

    def test_a_session_reads_only_when_the_evening_run_was_missed(self):
        self.m.main(["--force"])
        self.m.main([])
        self.aged(29)
        self.m.main([])
        self.assertEqual(self.calls, 1, "a new day alone is no reason to read")
        self.aged(2)
        self.m.main([])
        self.assertEqual(self.calls, 2, "31 h old: made up for")

    def test_the_evening_run_reads_whatever_was_read_that_day(self):
        self.m.main([]); self.m.main(["--force"])
        self.assertEqual(self.calls, 2)

    def test_a_failed_read_that_is_tried_again_leaves_no_note(self):
        def broken(since):
            raise RuntimeError("no route")
        self.m.probe = broken
        self.assertEqual(self.m.main(["--force", "--retry"]), 3)
        self.assertFalse(self.m.PENDING.exists())
        self.m.railway_target_ok = lambda: "wrong project"
        self.assertEqual(self.m.main(["--force", "--retry"]), 2)
        self.assertFalse(self.m.PENDING.exists())
        self.assertEqual(self.m.main(["--force"]), 2)
        self.assertIn("COULD NOT READ", self.m.PENDING.read_text())

    def test_two_reads_of_one_day_count_as_one_day_without_the_cause(self):
        self.m.DIR.mkdir()
        self.m.SEEN.write_text(json.dumps({"f": {"first": "2026-12-01", "last": "2026-12-01",
                                                 "handled": "B-1", "source": "ERROR log"}}))
        self.m.RUNS.write_text("".join(json.dumps({"day": d}) + "\n" for d in
                                       ("2026-12-02", "2026-12-02", "2026-12-03")))
        self.assertEqual(self.m.observe()["causes"][0]["status"], "task")


class OwnCheck(unittest.TestCase):
    def test_the_schedulers_own_check_is_no_cause(self):
        import io
        import unittest.mock
        spec = importlib.util.spec_from_file_location("triage_witness", SOURCE / "prod_triage.py")
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        checks = {"checks": [{"name": n, "slug": n, "status": "down"} for n in ("evening_triage", "rl_daily_review")]}
        with tempfile.TemporaryDirectory() as tmp:
            m.HC_KEY = Path(tmp) / "k"; m.HC_KEY.write_text("k")
            with unittest.mock.patch.object(m.urllib.request, "urlopen",
                                            lambda req, timeout: io.BytesIO(json.dumps(checks).encode())):
                self.assertEqual([c["name"] for c in m.witness()], ["rl_daily_review"])


class TriageRun(Sandbox):
    def setUp(self):
        super().setUp()
        self.make_repo()
        self.quiet_log()
        shutil.copy2(SOURCE / "protocol-triage.md", self.ap / "protocol-triage.md")
        self.story("todo")

    def story(self, status, lane="light"):
        state = self.repo / "docs/planning/PI-2026-09/STATE.json"
        state.write_text(json.dumps({"next_task": "X", "tasks": [
            {"id": "OPS-002", "status": "done"}, {"id": "X", "status": "todo", "lane": "decision path"},
            {"id": "FIX-900", "status": status, "lane": lane}]}))

    def set_status(self, status):              # what a phase does to STATE, in the stand-in for Claude
        return (f"sed -i 's/\"FIX-900\", \"status\": \"[a-z_]*\"/\"FIX-900\", \"status\": \"{status}\"/' "
                '"$AUTOPILOT_REPO/docs/planning/PI-2026-09/STATE.json"\n')

    def go(self, *args):
        started = self.ap_sh("start", "triage", *args)
        self.assertEqual(started.returncode, 0, started.stdout + started.stderr)
        self.wait_for(lambda: not self.running(), "the runner to end")

    def phases(self):
        out = []
        for path in sorted((self.ap / "runs").glob("*.sh"), key=lambda p: (p.stat().st_mtime_ns, p.name)):
            text = path.read_text()
            model = text.split('--model "')[1].split('"')[0]
            effort = text.split('--effort "')[1].split('"')[0]
            asked = text.split('.prompt")" "')[1].split('"')[0]
            out.append((model, effort, asked, path.with_suffix(".prompt").read_text()))
        return out

    P0 = 'echo FIX-900 > "$SANDBOX_AP/runs/$AUTOPILOT_RUN_ID.p0"\n'

    def test_without_a_p0_one_sonnet_phase_and_no_story(self):
        self.scenario("phase1.sh", "finish DONE")
        self.go()
        (phase,) = self.phases()
        self.assertEqual(phase[:2], ("sonnet", "high"), "whatever lane STATE's next story has")
        self.assertTrue(phase[2].startswith("Evening triage"))
        self.assertIn("the evening triage, and nothing else", phase[3])
        self.assertNotIn("{P0_FILE}", phase[3])
        self.assertIn("no P0 left to work; runner ends", self.runner_log())

    def test_the_evening_start_files_a_p0_and_leaves_it_for_the_owner(self):
        self.scenario("phase1.sh", self.P0 + "finish DONE")
        self.scenario("phase2.sh", self.set_status("done") + "finish DONE")
        self.go("1")
        self.assertEqual(len(self.phases()), 1, "no fix phase starts by itself")
        self.assertIn("P0 filed, waits for the owner's start: FIX-900", self.runner_log())

    def test_a_light_p0_gets_one_phase_more(self):
        named = 'echo FIX-900 > "$SANDBOX_AP/runs/$AUTOPILOT_RUN_ID.story"\n'
        self.scenario("phase1.sh", self.P0 + named + "finish DONE")
        self.scenario("phase2.sh", self.set_status("done") + "finish DONE")
        self.go()
        # HARNESS-40: a triage phase has no story; a P0 phase began with the P0, whatever STATE names
        self.assertIn("phase 1 ended: DONE\n", self.runner_log())
        self.assertIn("phase 2 ended: DONE · FIX-900 finished (the story at its start", self.runner_log())
        _, fix = self.phases()
        self.assertEqual(fix[:3], ("sonnet", "high", "continue"))
        self.assertIn("This phase: FIX-900", fix[3])
        self.assertNotIn("and nothing else", fix[3])

    def test_a_decision_path_p0_is_built_and_reviewed_by_opus_in_fresh_sessions(self):
        self.story("todo", "decision path: the review")
        self.scenario("phase1.sh", self.P0 + "finish DONE")
        self.scenario("phase2.sh", self.set_status("review_required") + "finish DONE")
        self.scenario("phase3.sh", self.set_status("done") + "finish DONE")
        self.go()
        self.assertEqual([p[:2] for p in self.phases()],
                         [("sonnet", "high"), ("opus", "xhigh"), ("opus", "xhigh")])

    def test_a_p0_that_does_not_finish_stops_after_three_phases(self):
        self.scenario("phase1.sh", self.P0 + "finish DONE")
        for n in (2, 3, 4, 5):
            self.scenario(f"phase{n}.sh", "finish DONE")
        self.go()
        self.assertEqual(self.launched(), 4)
        self.assertIn("FIX-900 is not done after 3 phases", self.runner_log())

    def test_a_p0_unknown_to_state_or_malformed_starts_nothing(self):
        self.scenario("phase1.sh", 'printf "FIX-999\\n$(touch x)\\nrm -rf /\\n" > "$SANDBOX_AP/runs/$AUTOPILOT_RUN_ID.p0"\nfinish DONE')
        self.go()
        self.assertEqual(self.launched(), 1)

    def test_a_triage_phase_that_dies_is_tried_once_more_as_triage(self):
        self.scenario("phase1.sh", "exit 0")
        self.scenario("phase2.sh", "finish DONE")
        self.go()
        self.assertEqual([p[2][:14] for p in self.phases()], ["Evening triage"] * 2)

    def test_an_ordinary_start_is_as_before(self):
        self.run_autopilot(max_phases=1)
        (phase,) = self.phases()
        self.assertEqual(phase[:3], ("opus", "xhigh", "continue"))
        self.assertNotIn("# This phase", phase[3])

    def test_page_and_start_bring_the_scheduler_up_and_off_keeps_it_down(self):
        (self.ap / "evening.py").write_text(
            "import sys, time\nif '--status' in sys.argv: print('evening triage: next')\nelse: time.sleep(60)\n")
        up = lambda: subprocess.run([shutil.which("tmux"), "-L", self.socket, "has-session", "-t", "=evening"],
                                    env=self.env, capture_output=True).returncode == 0
        self.ap_sh("page")
        self.assertTrue(up(), "a box restart runs `page`")
        self.assertEqual(self.ap_sh("evening", "off").returncode, 0)
        self.assertFalse(up())
        self.ap_sh("page")
        self.assertFalse(up())
        self.assertEqual(self.ap_sh("evening", "on").returncode, 0)
        self.assertTrue(up())


if __name__ == "__main__":
    unittest.main()
