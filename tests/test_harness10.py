"""HARNESS-10: the runner reads the product's harness.toml in place of fixed values.

What must hold: the phase script and prompt are byte for byte what the runner before this story wrote for
the same inputs; the push window answers as before; a missing or bad file stops the start and says why.
Everything here is invented: throwaway repositories, a tmux server of their own, a stand-in for Claude.

The "before" runner is main's autopilot.sh, for as long as main's does not read harness.toml. After the merge
there is nothing older on main to compare with and those tests skip; HARNESS_BASELINE=<revision> names one.
"""
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_box_events import SOURCE, Sandbox, harness_toml, script  # noqa: E402

FIXED_ID = "1226-0230"


def shown(revision: str, path: str) -> str | None:
    done = subprocess.run(["git", "-C", str(SOURCE), "show", f"{revision}:{path}"], capture_output=True, text=True)
    return done.stdout if done.returncode == 0 else None


def baseline() -> tuple[str | None, str]:
    """(the runner before this story, why there is none)."""
    revision = os.environ.get("HARNESS_BASELINE") or "main"
    text = shown(revision, "autopilot.sh")
    if text is None:
        return None, f"{revision} has no autopilot.sh"
    if "config.py" in text:
        return None, f"{revision}'s runner reads harness.toml already: nothing older to compare with"
    return text, ""


BEFORE, NO_BASELINE = baseline()


class Product(Sandbox):
    """The sandbox's repository with its harness.toml committed on main; every run id is FIXED_ID."""

    def setUp(self):
        super().setUp()
        self.make_repo()
        self.quiet_log()
        date = self.root / "bin" / "date"
        text = date.read_text()
        date.write_text(text.replace('case "$*" in', 'case "$*" in\n'
                                     f'  +%m%d-%H%M) echo "${{TZ:-none}}" >> "$SCEN/zones"; echo {FIXED_ID} ;;', 1))
        shutil.copy2(SOURCE / "agents.json", self.ap / "agents.json")

    def git(self, *args: str) -> str:
        return subprocess.run(["git", "-C", str(self.repo), *args], env=self.env, check=True,
                              capture_output=True, text=True).stdout.strip()

    def commit_toml(self, text: str | None, push: bool = True) -> None:
        path = self.repo / "harness.toml"
        if text is None:
            self.git("rm", "-q", "harness.toml")
        else:
            path.write_text(text)
            self.git("add", "harness.toml")
        self.git("commit", "-q", "-m", "harness.toml")
        if push:
            self.git("push", "-q", "origin", "main")

    def toml(self, old: str, new: str) -> str:
        text = harness_toml(self.root, self.ap)
        self.assertEqual(text.count(old), 1, f"{old!r} is not once in the fixture")
        return text.replace(old, new)


@unittest.skipIf(BEFORE is None, NO_BASELINE)
class ByteIdentical(Product):
    def phase_files(self, runner: str, case: dict) -> dict[str, bytes]:
        """One phase of `runner` in this sandbox: every file it wrote to start it."""
        script(self.ap / "autopilot.sh", runner)
        for old in (self.ap / "runs").iterdir():
            old.unlink()
        for name in ("count", "zones"):
            (self.scen / name).unlink(missing_ok=True)
        (self.ap / "lean-ab.tsv").unlink(missing_ok=True)
        (self.ap / "autopilot.log").unlink(missing_ok=True)
        self.scenario("phase1.sh", case.get("phase1", "finish DONE"))
        for key, value in case.get("env", {}).items():
            self.env[key] = value
        try:
            started = self.ap_sh("start", *case["args"])
            self.assertEqual(started.returncode, 0, started.stdout + started.stderr)
            self.wait_for(lambda: not self.running(), "the runner to end")
        finally:
            for key in case.get("env", {}):
                self.env.pop(key)
        made = {p.name: p.read_bytes() for p in sorted((self.ap / "runs").iterdir())
                if p.name.endswith((".sh", ".prompt", ".settings.json"))}
        self.assertIn(f"{FIXED_ID}-p1.sh", made, self.runner_log())
        self.assertIn(f"{FIXED_ID}-p1.prompt", made, self.runner_log())
        return made

    def same(self, **case) -> dict[str, bytes]:
        case.setdefault("args", ["1", "a"])
        for name in ("context_budget.py", "token_report.py", "hook.sh", "protocol-triage.md"):
            shutil.copy2(SOURCE / name, self.ap / name)
        old = self.phase_files(BEFORE, case)
        new = self.phase_files((SOURCE / "autopilot.sh").read_text(), case)
        self.assertEqual(sorted(new), sorted(old))
        for name in old:
            self.assertEqual(new[name], old[name], name)
        return new

    def lane(self, lane: str) -> None:
        state = self.repo / "docs/planning/PI-2026-09/STATE.json"
        state.write_text('{"next_task": "X", "tasks": [{"id": "OPS-002", "status": "done"}, '
                         f'{{"id": "X", "status": "todo", "lane": "{lane}"}}]}}')

    def test_a_light_phase_on_account_a(self):
        made = self.same()
        text = made[f"{FIXED_ID}-p1.sh"].decode()
        self.assertIn("--add-dir /home/coder/project \\\n", text)
        self.assertIn("--model \"sonnet\" --effort \"high\"", text)

    def test_a_decision_path_phase_on_account_b_with_another_budget(self):
        self.lane("decision path")
        made = self.same(args=["1", "b"], env={"CONTEXT_BUDGET": "123456"})
        text = made[f"{FIXED_ID}-p1.sh"].decode()
        self.assertIn("--model \"opus\" --effort \"xhigh\"", text)
        self.assertIn("CLAUDE_CONFIG_DIR=", text)

    def test_a_lean_phase_and_its_settings(self):
        made = self.same(env={"LEAN_START": "on"})
        self.assertIn(f"{FIXED_ID}-p1.settings.json", made)

    def test_the_triage_run_and_its_p0_phase(self):
        state = self.repo / "docs/planning/PI-2026-09/STATE.json"
        state.write_text('{"next_task": "X", "tasks": [{"id": "OPS-002", "status": "done"}, '
                         '{"id": "FIX-900", "status": "todo", "lane": "light"}]}')
        case = {"args": ["triage", "2", "a"],
                "phase1": f'echo FIX-900 > "$SANDBOX_AP/runs/{FIXED_ID}-p1.p0"; finish DONE'}
        self.scenario("phase2.sh", "finish DONE")
        made = self.same(**case)
        self.assertIn(f"{FIXED_ID}-p2.sh", made)
        self.assertIn(b"# This phase: FIX-900", made[f"{FIXED_ID}-p2.prompt"])

    def test_the_run_id_is_dated_in_the_products_zone(self):
        self.same()
        self.assertEqual((self.scen / "zones").read_text().split()[0], "Asia/Kolkata")


@unittest.skipIf(BEFORE is None, NO_BASELINE)
class SameWindow(Product):
    """in_window, old against new, on the edges of the window, the 1st and the Monday gap."""

    def answers(self, runner: str) -> list[str]:
        start = runner.index("\nin_window() {")
        function = runner[start:runner.index("\n}\n", start) + 3]
        probe = self.root / "probe.sh"
        probe.write_text(f"""set -u
CFG_ZONE=Asia/Kolkata CFG_PUSH_FROM=10 CFG_PUSH_TO=380 CFG_PUSH_NEVER_DOM="1" CFG_PUSH_BLACKOUT="1:180:240" CFG_ERR=""
date() {{ case "$*" in +%u) echo $U ;; +%d) echo $D ;; +%H) echo $H ;; +%M) echo $M ;; *) command date "$@" ;; esac; }}
{function}
for D in 01 02 26; do for U in 1 2 7; do
  for at in "00 00" "00 09" "00 10" "02 59" "03 00" "03 59" "04 00" "06 19" "06 20" "12 00" "23 59"; do
    set -- $at; H=$1; M=$2
    if in_window; then echo "$D $U $H:$M open"; else echo "$D $U $H:$M shut"; fi
  done
done; done
""")
        done = subprocess.run(["bash", str(probe)], capture_output=True, text=True, timeout=60, check=True)
        return done.stdout.splitlines()

    def test_it_answers_as_before(self):
        old, new = self.answers(BEFORE), self.answers((SOURCE / "autopilot.sh").read_text())
        self.assertEqual(len(old), 99)
        self.assertEqual(new, old)
        self.assertIn("26 1 03:00 shut", new)
        self.assertIn("26 2 03:00 open", new)


class TheWindowFromTheFile(Product):
    """The file's window, never-days and blackout, through config.py into the runner's in_window. It needs no
    older runner, so it still holds after the merge. `date` answers only in the product's zone."""

    def answers(self, zone: str, rows: list[tuple[str, int, str]]) -> list[str]:
        made = subprocess.run([sys.executable, "-I", str(self.ap / "config.py"), str(self.repo), str(self.ap)],
                              env=self.env, capture_output=True, text=True, timeout=60)
        self.assertEqual(made.returncode, 0, made.stdout + made.stderr)
        runner = (SOURCE / "autopilot.sh").read_text()
        start = runner.index("\nin_window() {")
        function = runner[start:runner.index("\n}\n", start) + 3]
        probe = self.root / "probe.sh"
        calls = "\n".join(f"ask {dom} {dow} {at[:2]} {at[3:]}" for dom, dow, at in rows)
        probe.write_text(f"""set -u
CFG_ERR=""
{made.stdout}
date() {{ [ "${{TZ:-}}" = {zone} ] || {{ echo wrong-zone >&2; kill $$; }}
  case "$*" in +%u) echo $U ;; +%d) echo $D ;; +%H) echo $H ;; +%M) echo $M ;; esac; }}
{function}
ask() {{ D=$1 U=$2 H=$3 M=$4; if in_window; then echo open; else echo shut; fi; }}
{calls}
""")
        done = subprocess.run(["bash", str(probe)], capture_output=True, text=True, timeout=60)
        self.assertEqual((done.returncode, done.stderr), (0, ""))
        return done.stdout.split()

    def table(self, zone: str, expected: list[tuple[str, int, str, str]]) -> None:
        got = self.answers(zone, [row[:3] for row in expected])
        self.assertEqual([(*row[:3], a) for row, a in zip(expected, got)], expected)
        self.assertEqual(len(got), len(expected))

    def test_the_first_the_monday_gap_and_the_edges(self):
        self.table("Asia/Kolkata", [
            ("26", 4, "00:09", "shut"), ("26", 4, "00:10", "open"), ("26", 4, "06:19", "open"),
            ("26", 4, "06:20", "shut"), ("01", 4, "02:00", "shut"), ("02", 4, "02:00", "open"),
            ("26", 1, "02:59", "open"), ("26", 1, "03:00", "shut"), ("26", 1, "03:59", "shut"),
            ("26", 1, "04:00", "open"), ("26", 2, "03:30", "open"), ("26", 7, "03:30", "open")])

    def test_another_products_days_and_gaps(self):
        text = self.toml('timezone = "Asia/Kolkata"', 'timezone = "Europe/London"')
        text = text.replace('window = "00:10-06:20"', 'window = "01:00-07:00"')
        text = text.replace('never_day_of_month = [1]', 'never_day_of_month = [2, 15]')
        text = text.replace('blackout = ["Mon 03:00-04:00"]', 'blackout = ["Tue 02:00-03:00", "Sun 05:00-06:00"]')
        self.commit_toml(text, push=False)
        self.table("Europe/London", [
            ("01", 4, "02:00", "open"), ("02", 4, "02:00", "shut"), ("15", 4, "02:00", "shut"),
            ("26", 2, "02:30", "shut"), ("26", 1, "02:30", "open"), ("26", 7, "05:30", "shut"),
            ("26", 6, "05:30", "open"), ("26", 4, "00:59", "shut"), ("26", 4, "07:00", "shut")])


class TheValuesAreUsed(Product):
    """Another product's values reach the runner: nothing here equals StockAgent's."""

    def run_one(self) -> None:
        self.scenario("phase1.sh", "finish NOTHING_LEFT")
        self.run_autopilot(max_phases=1)

    def test_the_workspace_and_the_tracker(self):
        state = self.repo / "plan/board.json"
        state.parent.mkdir()
        state.write_text('{"next_task": "Z", "tasks": [{"id": "Z", "status": "todo", "lane": "decision path"}, '
                         '{"id": "GATE-7", "status": "done"}]}')
        self.git("add", "plan/board.json")
        text = self.toml('workspace = "/home/coder/project"', 'workspace = "/srv/acme work"')
        text = text.replace('file = "docs/planning/PI-2026-09/STATE.json"', 'file = "plan/board.json"')
        text = text.replace('hold_story = "OPS-002"', 'hold_story = "GATE-7"')
        self.commit_toml(text, push=False)
        self.run_one()
        phase = next((self.ap / "runs").glob("*-p1.sh")).read_text()
        self.assertIn("--add-dir /srv/acme\\ work \\\n", phase)
        self.assertIn('--model "opus"', phase)                       # the lane was read from the board
        self.assertEqual(self.unpushed(), 0, self.runner_log())      # GATE-7 is done: nothing held

    def test_a_hold_story_that_is_not_done_holds_the_push(self):
        self.commit_toml(self.toml('hold_story = "OPS-002"', 'hold_story = "GATE-7"'), push=False)
        self.run_one()
        self.assertIn("held until GATE-7 is done", self.runner_log())
        self.assertEqual(self.unpushed(), 1)

    def test_an_empty_hold_story_holds_nothing_whatever_the_tracker_says(self):
        """HARNESS-35: StockAgent holds no push for a story."""
        self.commit_toml(self.toml('hold_story = "OPS-002"', 'hold_story = ""'), push=False)
        (self.repo / "docs/planning/PI-2026-09/STATE.json").write_text("not json")
        self.git("commit", "-q", "-am", "an unreadable tracker")
        self.scenario("phase1.sh", "finish NOTHING_LEFT")
        self.run_autopilot(max_phases=1)
        self.assertEqual(self.unpushed(), 0, self.runner_log())
        self.assertNotIn("held until", self.runner_log())

    def test_a_window_that_is_shut_holds_the_push(self):
        self.commit_toml(self.toml('window = "00:10-06:20"', 'window = "03:00-04:00"'), push=False)
        self.scenario("phase1.sh", "finish NOTHING_LEFT")
        self.assertEqual(self.ap_sh("start", "1", "a").returncode, 0)            # the sandbox clock says 02:30
        self.wait_for(lambda: "runner waits for a job-free window" in self.runner_log(), "the wait")
        self.ap_sh("stop", "now")
        self.assertEqual(self.unpushed(), 1)
        self.assertFalse((self.scen / "suite.log").exists())

    def test_the_suite_command_its_arguments_and_its_log(self):
        script(self.repo / "tools/check", '#!/bin/sh\necho "$@" >> "$SCEN/suite.args"\n')
        self.git("add", "tools/check")
        text = self.toml('command = [".stockai/bin/python", "scripts/ci/guarded_suite.py"]',
                         'command = ["tools/check", "all of them", "--quick"]')
        text = text.replace('log = "analysis_data/test-guard/guard.log"', 'log = "out/check.log"')
        self.commit_toml(text, push=False)
        self.run_one()
        self.assertEqual((self.scen / "suite.args").read_text(),
                         f"all of them --quick --log {self.repo.resolve()}/out/check.log\n", self.runner_log())
        self.assertFalse((self.scen / "suite.log").exists())
        self.assertEqual(self.unpushed(), 0, self.runner_log())

    def test_the_push_reads_the_clock_in_the_products_zone_also_for_documents(self):
        date = self.root / "bin" / "date"
        date.write_text(date.read_text().replace('case "$*" in', 'case "$*" in +%H) echo "${TZ:-none}" >> '
                                                 '"$SCEN/zones_h" ;; esac\ncase "$*" in', 1))
        (self.repo / "NOTES.md").write_text("x\n")
        self.git("add", "NOTES.md")
        self.git("commit", "-q", "-m", "documents only")
        self.scenario("phase1.sh", "finish NOTHING_LEFT")
        self.assertEqual(self.ap_sh("start", "1", "a").returncode, 0)
        self.wait_for(lambda: "documents only wait" in self.runner_log(), "the documents' wait")
        self.ap_sh("stop", "now")
        self.assertIn("alone from 04:45 IST", self.runner_log())
        self.assertEqual(set((self.scen / "zones_h").read_text().split()), {"Asia/Kolkata"})

    def test_the_owner_log_of_the_file_gets_the_runners_notes(self):
        # box_events.py falls back to the real log when the override is unset: the sandbox's copy must not
        real = "/home/coder/project/SESSION_LOG.md"
        events = self.ap / "box_events.py"
        self.assertIn(real, events.read_text())
        events.write_text(events.read_text().replace(real, str(self.root / "tools-log.md")))
        self.commit_toml(self.toml(f'owner_log = "{self.root}/SESSION_LOG.md"', f'owner_log = "{self.root}/mine.md"'))
        del self.env["AUTOPILOT_OWNER_LOG"]
        self.scenario("phase1.sh", "finish BLOCKED")
        self.run_autopilot(max_phases=1)
        self.assertIn("Autopilot stopped: phase 1 ended BLOCKED", (self.root / "mine.md").read_text())

    def test_a_commit_that_breaks_the_file_during_a_run_holds_the_push(self):
        self.scenario("phase1.sh", 'echo "[paths" > "$AUTOPILOT_REPO/harness.toml"; '
                      'git -C "$AUTOPILOT_REPO" commit -q -m broken harness.toml; finish NOTHING_LEFT')
        self.run_autopilot(max_phases=1)
        self.assertIn("harness.toml is missing or bad; not pushed", self.runner_log())
        self.assertIn("Push held: harness.toml", self.notes())
        self.assertFalse((self.scen / "suite.log").exists())
        self.assertEqual(self.unpushed(), 1)

    def test_the_environment_of_the_suite_is_not_overwritten(self):
        names = ("WORKSPACE", "STATE_DIR", "TRACKER", "SUITE_LOG", "SUITE_CMD", "PUSH_FROM")
        for name in names:
            self.env[name] = f"mine-{name}"
        script(self.repo / ".stockai/bin/python",
               "#!/bin/sh\n" + "".join(f'echo "{n}=${n}" >> "$SCEN/env.suite"\n' for n in names))
        self.commit()
        self.run_one()
        self.assertEqual((self.scen / "env.suite").read_text().split(), [f"{n}=mine-{n}" for n in names],
                         self.runner_log())

    def test_a_link_written_with_a_slash_is_still_linked(self):
        self.commit_toml(self.toml('push_links = [".stockai"]', 'push_links = [".stockai/"]'), push=False)
        self.run_one()
        self.assertTrue((self.scen / "suite.log").exists(), self.runner_log())
        self.assertEqual(self.unpushed(), 0, self.runner_log())

    def test_the_suite_of_the_commit_counts_not_an_unfinished_edit(self):
        self.commit()
        (self.repo / "harness.toml").write_text(self.toml('command = [".stockai/bin/python",', 'command = ["true",'))
        self.run_one()
        self.assertTrue((self.scen / "suite.log").exists(), self.runner_log())


class Refused(Product):
    def refused(self, *words: str) -> str:
        started = self.ap_sh("start", "1", "a")
        said = started.stdout + started.stderr
        self.assertEqual(started.returncode, 1, said)
        self.assertFalse(self.running(), "no runner may start")
        self.assertEqual(list((self.ap / "runs").glob("*.sh")), [])
        self.assertIn("harness.toml", said.strip().splitlines()[-1])     # the scheduler keeps only the last line
        self.assertTrue(said.strip().splitlines()[-1].startswith("Not started: "), said)
        for word in ("harness.toml", *words):
            self.assertIn(word, said)
        self.assertNotIn("Traceback", said)
        self.assertIn("harness.toml", self.runner_log())
        return said

    def test_no_file_on_main(self):
        self.commit_toml(None, push=False)
        self.refused("not committed on main")

    def test_a_file_that_is_only_in_the_working_folder_does_not_count(self):
        self.commit_toml(None, push=False)
        (self.repo / "harness.toml").write_text(harness_toml(self.root, self.ap))
        self.refused("not committed on main")

    def test_a_checkout_on_another_branch_still_starts(self):
        self.git("checkout", "-q", "-b", "story/OLD")
        self.git("rm", "-q", "harness.toml")
        self.git("commit", "-q", "-m", "a branch from before the file")
        self.scenario("phase1.sh", "finish NOTHING_LEFT")
        self.run_autopilot(max_phases=1)
        self.assertTrue(list((self.ap / "runs").glob("*-p1.sh")), self.runner_log())

    def test_not_toml(self):
        self.commit_toml("[paths\n")
        self.refused("not valid TOML")

    def test_bad_values(self):
        cases = [
            ('hold_story = "OPS-002"\n', "", "push.hold_story is missing"),
            ('timezone = "Asia/Kolkata"', 'timezone = "Asia/Nowhere"', "product.timezone"),
            ('timezone = "Asia/Kolkata"', 'timezone = 5', "product.timezone"),
            ('window = "00:10-06:20"', 'window = "06:20-00:10"', "push.window"),
            ('window = "00:10-06:20"', 'window = "0010-0620"', "push.window"),
            ('never_day_of_month = [1]', 'never_day_of_month = [32]', "push.never_day_of_month"),
            ('never_day_of_month = [1]', 'never_day_of_month = [true]', "push.never_day_of_month"),
            ('blackout = ["Mon 03:00-04:00"]', 'blackout = ["Monday 03:00-04:00"]', "push.blackout"),
            ('blackout = ["Mon 03:00-04:00"]', 'blackout = ["Mon 04:00-03:00"]', "push.blackout"),
            ('docs_alone_from = "04:45"', 'docs_alone_from = "25:00"', "push.docs_alone_from"),
            ('blackout = [', 'blackot = [', "push.blackot is not a setting"),
            ('[tracker]', '[trackr]', "trackr"),
            ('command = [".stockai/bin/python", "scripts/ci/guarded_suite.py"]', 'command = "pytest"',
             "suite.command"),
            ('command = [".stockai/bin/python", "scripts/ci/guarded_suite.py"]', 'command = []', "suite.command"),
            ('command = [".stockai/bin/python", "scripts/ci/guarded_suite.py"]',
             'command = [".venv/bin/pytest", "-q"]', "bare pytest"),
            ('command = [".stockai/bin/python", "scripts/ci/guarded_suite.py"]',
             'command = ["python3", "-m", "pytest"]', "bare pytest"),
            ('command = [".stockai/bin/python", "scripts/ci/guarded_suite.py"]',
             'command = ["uv", "run", "pytest"]', "bare pytest"),
            ('command = [".stockai/bin/python", "scripts/ci/guarded_suite.py"]',
             'command = ["env", "pytest", "-q"]', "bare pytest"),
            ('command = [".stockai/bin/python", "scripts/ci/guarded_suite.py"]',
             'command = ["python3", "-Im", "pytest"]', "bare pytest"),
            ('push_copy = "~/autopilot-push/StockAgent"', f'push_copy = "{self.repo}"', "paths.push_copy"),
            ('push_copy = "~/autopilot-push/StockAgent"', f'push_copy = "{self.root}"', "paths.push_copy"),
            ('push_copy = "~/autopilot-push/StockAgent"', 'push_copy = "~"', "paths.push_copy"),
            ('push_copy = "~/autopilot-push/StockAgent"', f'push_copy = "{self.ap}/"', "paths.push_copy"),
            ('push_links = [".stockai"]', 'push_links = ["."]', "paths.push_links"),
            ('timeout_s = 5700', 'timeout_s = 0', "suite.timeout_s"),
            ('file = "docs/planning/PI-2026-09/STATE.json"', 'file = "/etc/state.json"', "tracker.file"),
            ('file = "docs/planning/PI-2026-09/STATE.json"', 'file = "../STATE.json"', "tracker.file"),
            ('owner_log = "', 'owner_log = "relative/', "paths.owner_log"),
            ('push_links = [".stockai"]', 'push_links = ["a\\nb"]', "paths.push_links"),
            (f'state = "{self.ap}"', f'state = "{self.root}/elsewhere"', "paths.state"),
        ]
        for old, new, words in cases:
            with self.subTest(words=words, new=new):
                text = self.toml(old, new)
                (self.ap / "autopilot.log").unlink(missing_ok=True)
                self.commit_toml(text, push=False)
                self.refused(words)

    def test_the_runner_itself_refuses_too(self):
        self.commit_toml(None, push=False)
        ran = self.ap_sh("_run", "1", "a", "0")
        self.assertEqual(ran.returncode, 1, ran.stdout + ran.stderr)
        self.assertIn("not committed on main", self.runner_log())
        self.assertEqual(list((self.ap / "runs").glob("*.sh")), [])

    def test_stop_status_and_check_still_work_and_status_says_why(self):
        self.commit_toml(None, push=False)
        (self.ap / "autopilot.log").write_text("")        # `status` ends on the log's tail: exit 1 with none
        status = self.ap_sh("status")
        self.assertEqual(status.returncode, 0, status.stderr)
        self.assertIn("not committed on main", status.stdout)
        self.assertIn("NOT RUNNING", status.stdout)
        self.assertNotIn("unbound variable", status.stderr)
        self.assertNotIn("held until", status.stdout)
        for args in (("stop",), ("stop", "now"), ("check",), ("pushcopy",)):
            with self.subTest(args=args):
                done = self.ap_sh(*args)
                self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
                self.assertNotIn("unbound variable", done.stderr)

    def test_the_push_gate_refuses_and_runs_no_suite(self):
        self.commit_toml("[paths\n", push=False)
        gate = subprocess.run([str(self.ap / "prepush-suite.sh")], cwd=self.repo, env=self.env,
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(gate.returncode, 9, gate.stdout + gate.stderr)
        self.assertIn("not valid TOML", gate.stderr)
        self.assertFalse((self.scen / "suite.log").exists())


class TheExample(unittest.TestCase):
    def test_the_example_file_is_a_good_file(self):
        with tempfile.TemporaryDirectory(prefix="harness10-") as tmp:
            repo = Path(tmp)
            text = (SOURCE / "harness.toml.example").read_text().replace("/srv/acme/harness", str(SOURCE))
            (repo / "harness.toml").write_text(text)
            run = lambda *a: subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True,
                                            env={**os.environ, "GIT_CONFIG_GLOBAL": "/dev/null"})
            run("init", "-q", "-b", "main")
            run("add", "harness.toml")
            run("-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "x")
            done = subprocess.run([sys.executable, "-I", str(SOURCE / "config.py"), str(repo), str(SOURCE)],
                                  capture_output=True, text=True)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertNotIn("StockAgent", text)


if __name__ == "__main__":
    unittest.main()
