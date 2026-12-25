"""HARNESS-8, the runner's side: before a phase the record of estimates is brought up to date and the phase's
story is shown with its estimate, in the runner's log and in `status`. It never holds a phase. The runner
tests run the real autopilot.sh with a stand-in for est_record.py. Everything here is invented."""
import contextlib
import io
import json
import shutil
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import est_record as R  # noqa: E402
import test_est_data as D  # noqa: E402
from test_box_events import SOURCE, Sandbox  # noqa: E402
from test_est_record import Queue  # noqa: E402

# Called by the runner as the real one is, and refuses any other arguments. It writes down each call;
# "$SCEN/record.sh" replaces what a record does, "$SCEN/show.sh" what a look does.
STUB = """import os, subprocess, sys
scen, args = os.environ["SCEN"], sys.argv[1:]
story = args[3] if len(args) == 4 and args[2] == "--show" else None
if args[:1] != ["--config"] or not os.path.isfile(args[1]) or len(args) != (4 if story else 2):
    sys.exit("unexpected arguments: " + " ".join(args))
with open(scen + "/order", "a") as order:
    order.write(("show " + story if story else "record") + "\\n")
instead = scen + ("/show.sh" if story else "/record.sh")
if os.path.exists(instead):
    sys.exit(subprocess.run(["bash", instead]).returncode)
if story:
    print("estimate " + story.upper() + " (whole story, not proven): 2.5 units, up to 5.9")
"""
LINE = "estimate AB-1 (whole story, not proven): 2.5 units, up to 5.9"


class Shown(Queue):
    """The one line est_record.py gives the runner."""

    def show(self, task="AB-1"):
        return R.shown(self.db.db, task)

    def test_the_line_has_the_storys_own_figures_and_says_it_is_not_proven(self):
        self.run_record()
        row = self.rows("AB-1")[0]
        line = self.show()
        self.assertEqual(line.splitlines(), [line], "one line")
        self.assertTrue(line.startswith("estimate AB-1 (whole story, not proven): "), line)
        self.assertIn(f"{row['units_mid']:.1f} units, up to {row['units_up']:.1f}", line)
        self.assertIn(f"{row['hours_mid']:.1f} h at work, up to {row['hours_up']:.1f}", line)
        self.assertNotIn("$", line)

    def test_the_newest_estimate_is_shown_and_the_id_may_be_in_any_case(self):
        self.run_record()
        self.db.db.executescript("DROP TRIGGER est8_record_no_change")
        self.db.db.execute("UPDATE est8_record SET units_mid = 1.0 WHERE task = 'AB-1'")
        values = list(self.db.db.execute("SELECT * FROM est8_record WHERE task = 'AB-1'").fetchone())
        names = [c[1] for c in self.db.db.execute("PRAGMA table_info(est8_record)")]
        values[names.index("n")], values[names.index("units_mid")] = 2, 7.0
        self.db.db.execute(f"INSERT INTO est8_record VALUES ({','.join('?' * len(values))})", values)
        self.assertIn(": 7.0 units", self.show("ab-1"))
        self.assertTrue(self.show("ab-1").startswith("estimate AB-1 "))

    def test_a_card_done_in_part_says_so(self):
        self.tasks([{"id": "AB-9", "status": "todo", "points": 3, "lane": "light", "scope": "planned"}])
        self.lane("lane", [("S1", "done"), ("S2", "done")])
        self.run_record()
        self.assertIn("(whole card, part already done, not proven)", self.show("AB-9"))

    def test_no_range_gives_no_upper_end(self):
        self.run_record()
        self.db.db.executescript("DROP TRIGGER est8_record_no_change")
        self.db.db.execute("UPDATE est8_record SET units_up = NULL, hours_up = NULL")
        self.assertNotIn("up to", self.show())

    def test_a_story_with_none_kept_is_said(self):
        self.assertEqual(self.show("ZZ-1"), "estimate ZZ-1: none was kept before its start")
        self.run_record()
        self.assertEqual(self.show("ZZ-1"), "estimate ZZ-1: none was kept before its start")


class ShowCommand(D.Box):
    def run_command(self, *more):
        with contextlib.redirect_stdout(io.StringIO()) as said:
            R.main(["--config", str(self.root / "config.json"), *more])
        return said.getvalue()

    def test_show_reads_and_writes_nothing(self):
        self.story_phase()
        self.log.done()
        out = self.root / "estimator.db"
        (self.root / "config.json").write_text(
            json.dumps({**self.config, "log": str(self.root / "harness.db"), "out": str(out)}))
        self.assertEqual(self.run_command("--show", "ab-2"), "estimate AB-2: none was kept before its start\n")
        self.assertFalse(out.exists(), "nothing was made for a look")
        self.run_command()
        before = out.read_bytes()
        self.assertEqual(self.run_command("--show", "ab-2"), "estimate AB-2: none was kept before its start\n")
        self.assertEqual(out.read_bytes(), before)


class Runner(Sandbox):
    def setUp(self):
        super().setUp()
        self.make_repo()
        self.quiet_log()
        (self.ap / "est_record.py").write_text(STUB)
        self.config = self.root / "devops-product/estimator/data/config.json"   # where the runner looks by itself
        self.config.parent.mkdir(parents=True)
        self.config.write_text("{}")
        state = self.repo / "docs/planning/PI-2026-09/STATE.json"
        state.write_text(json.dumps({"next_task": "AB-1", "tasks": [{"id": "AB-1", "status": "todo"},
                                                                     {"id": "OPS-002", "status": "done"}]}))
        self.scenario("phase1.sh", 'echo phase >> "$SCEN/order"; finish NOTHING_LEFT')

    def order(self) -> list[str]:
        path = self.scen / "order"
        return path.read_text().splitlines() if path.exists() else []

    def test_the_story_is_shown_with_its_estimate_before_the_phase_starts(self):
        self.run_autopilot(max_phases=1)
        self.assertEqual(self.order(), ["record", "show AB-1", "phase"], self.runner_log())
        log = self.runner_log()
        self.assertIn(f"phase 1: {LINE}", log)
        self.assertLess(log.index(LINE), log.index("phase 1 started:"))
        kept = sorted((self.ap / "runs").glob("*.estimate"))
        self.assertEqual([p.read_text() for p in kept], [LINE + "\n"])
        status = self.ap_sh("status").stdout
        self.assertIn(f"{kept[0].stem}: NOTHING_LEFT", status)
        self.assertIn(f"      {LINE}\n", status)

    def test_a_record_that_fails_holds_no_phase(self):
        self.scenario("record.sh", "exit 1")
        self.run_autopilot(max_phases=1)
        self.assertEqual(self.order(), ["record", "show AB-1", "phase"], self.runner_log())
        self.assertIn("phase 1: the estimates were not updated", self.runner_log())

    def test_a_record_that_hangs_is_given_up(self):
        self.env["AUTOPILOT_EST_LIMIT_S"] = "1"
        self.scenario("record.sh", "/bin/sleep 30")
        self.run_autopilot(max_phases=1)
        self.assertEqual(self.order()[-1], "phase", self.runner_log())
        self.assertIn("the estimates were not updated", self.runner_log())

    def test_without_a_config_nothing_is_asked(self):
        self.config.unlink()
        self.run_autopilot(max_phases=1)
        self.assertEqual(self.order(), ["phase"], self.runner_log())
        self.assertNotIn("estimate", self.runner_log())

    def collector(self, then: str = "") -> None:
        """A stand-in for agentlog.py: it writes down the command it was given."""
        (self.ap / "agentlog.py").write_text(
            'import os, sys, time\nopen(os.environ["SCEN"] + "/order", "a").write(" ".join(sys.argv[1:]) + "\\n")\n'
            + then + "\n")

    def test_a_collect_that_fails_is_said_and_holds_no_phase(self):
        self.collector("sys.exit(1)")
        self.run_autopilot(max_phases=1)
        self.assertEqual(self.order(), ["collect", "record", "show AB-1", "phase"], self.runner_log())
        self.assertIn("phase 1: the harness log was not collected whole (exit 1", self.runner_log())

    def test_a_collect_that_hangs_is_given_up_and_said(self):
        self.env["AUTOPILOT_EST_LIMIT_S"] = "1"
        self.collector("time.sleep(30)")
        self.run_autopilot(max_phases=1)
        self.assertEqual(self.order()[-1], "phase", self.runner_log())
        self.assertIn("phase 1: the harness log was not collected whole (exit 124", self.runner_log())

    def test_a_look_that_fails_is_said_and_holds_no_phase(self):
        self.scenario("show.sh", "exit 1")
        self.run_autopilot(max_phases=1)
        self.assertEqual(self.order(), ["record", "show AB-1", "phase"], self.runner_log())
        self.assertIn("phase 1: no estimate could be read for AB-1 (exit 1", self.runner_log())
        self.assertEqual(list((self.ap / "runs").glob("*.estimate")), [])

    def test_only_this_phases_report_is_kept(self):
        report = self.ap / "logs" / "estimates.log"
        report.parent.mkdir(exist_ok=True)
        report.write_text("an older phase's report\n")
        self.scenario("record.sh", "echo the newer report")
        self.run_autopilot(max_phases=1)
        self.assertEqual(report.read_text(), "the newer report\n")

    def test_the_log_is_collected_first(self):
        self.collector()
        self.run_autopilot(max_phases=1)
        self.assertEqual(self.order(), ["collect", "record", "show AB-1", "phase"], self.runner_log())

    def test_a_triage_run_updates_the_record_and_shows_no_story(self):
        shutil.copy2(SOURCE / "protocol-triage.md", self.ap / "protocol-triage.md")
        started = self.ap_sh("start", "1", "triage")
        self.assertEqual(started.returncode, 0, started.stdout)
        self.wait_for(lambda: not self.running(), "the runner to end")
        self.assertEqual(self.order(), ["record", "phase"], self.runner_log())

    def test_a_p0_phase_is_shown_with_the_p0_storys_estimate(self):
        shutil.copy2(SOURCE / "protocol-triage.md", self.ap / "protocol-triage.md")
        state = self.repo / "docs/planning/PI-2026-09/STATE.json"
        state.write_text(json.dumps({"next_task": "AB-1", "tasks": [{"id": "AB-1", "status": "todo"},
                                                                     {"id": "FIX-900", "status": "todo"}]}))
        self.scenario("phase1.sh", 'echo phase >> "$SCEN/order"; '
                                   'echo FIX-900 > "$SANDBOX_AP/runs/$AUTOPILOT_RUN_ID.p0"; finish DONE')
        self.scenario("phase2.sh", 'echo phase >> "$SCEN/order"; finish NOTHING_LEFT')
        started = self.ap_sh("start", "2", "triage")
        self.assertEqual(started.returncode, 0, started.stdout)
        self.wait_for(lambda: not self.running(), "the runner to end")
        self.assertEqual(self.order(), ["record", "phase", "record", "show FIX-900", "phase"], self.runner_log())


if __name__ == "__main__":
    unittest.main()
