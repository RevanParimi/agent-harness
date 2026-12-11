"""The Tonight page comes up by itself (HARNESS-UI-1, slice 4): with `autopilot.sh page`, which the
box start runs, and with the runner, as the status page does."""
from __future__ import annotations

import shutil
import socket
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_token1 import SOURCE, Sandbox, fetch, free_port  # noqa: E402


class TonightPage(Sandbox):
    def setUp(self):
        super().setUp()
        self.make_repo()
        self.quiet_log()
        shutil.copy2(SOURCE / "status_page.py", self.ap / "status_page.py")
        shutil.copytree(SOURCE / "ui", self.ap / "ui", ignore=shutil.ignore_patterns("__pycache__"))
        self.env["AUTOPILOT_PAGE_PORT"] = str(free_port())
        self.port = free_port()
        self.env["AUTOPILOT_TONIGHT_PORT"] = str(self.port)

    def log(self) -> str:
        return (self.ap / "autopilot.log").read_text()

    def kill(self, session: str) -> None:
        subprocess.run([shutil.which("tmux"), "-L", self.socket, "kill-session", "-t", f"={session}"],
                       env=self.env, capture_output=True)

    def test_page_starts_it_once_and_says_where(self):
        self.env["VSCODE_PROXY_URI"] = "https://box.example/proxy/{{port}}/"
        first = self.ap_sh("page")
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        self.assertIn(f"Tonight page: running, at https://box.example/proxy/{self.port}/", first.stdout)
        self.assertIn("<title>Harness · Tonight</title>", fetch(self.port).read().decode())
        self.assertEqual(self.ap_sh("page").returncode, 0)
        self.assertEqual(self.log().count("Tonight page started"), 1)

    def test_it_comes_back_after_it_is_gone(self):
        self.assertEqual(self.ap_sh("page").returncode, 0)
        self.kill("tonight-ui")                                  # what a box restart does
        self.assertEqual(self.ap_sh("page").returncode, 0)
        self.assertEqual(fetch(self.port).status, 200)
        self.assertEqual(self.log().count("Tonight page started"), 2)

    def test_the_runner_brings_it_up(self):
        self.run_autopilot(max_phases=1)
        self.assertIn(f"Tonight page started on port {self.port}", self.log())
        self.assertEqual(fetch(self.port).status, 200)
        self.ap_sh("stop", "now")

    def test_the_runner_brings_it_back_between_phases(self):
        # `start` brings it up too, so only a page lost during a phase shows that the loop looks again
        self.scenario("phase1.sh", "tmux kill-session -t '=tonight-ui'; finish DONE")
        self.run_autopilot(max_phases=2)
        self.assertEqual(self.launched(), 2)
        self.assertEqual(self.log().count(f"Tonight page started on port {self.port}"), 2)
        self.assertEqual(fetch(self.port).status, 200)
        self.ap_sh("stop", "now")

    def test_a_page_that_cannot_start_does_not_stop_the_runner(self):
        taken = socket.socket()
        self.addCleanup(taken.close)
        taken.bind(("127.0.0.1", self.port))
        taken.listen()
        self.scenario("on_sleep_1.sh", "/bin/sleep 2")           # the real page needs a moment to fail
        self.scenario("phase1.sh", "finish DONE")
        self.run_autopilot(max_phases=2)
        self.assertEqual(self.launched(), 2)
        self.assertIn(f"Tonight page could not be started (is port {self.port} taken?)", self.log())

    def test_a_port_in_use_is_said(self):
        taken = socket.socket()
        self.addCleanup(taken.close)
        taken.bind(("127.0.0.1", self.port))
        taken.listen()
        self.scenario("on_sleep_1.sh", "/bin/sleep 2")           # the real page needs a moment to fail
        refused = self.ap_sh("page")
        self.assertEqual(refused.returncode, 1, refused.stdout)
        self.assertIn("Tonight page: NOT RUNNING", refused.stdout)
        self.assertIn("status page: running", refused.stdout)    # one failing does not hide the other
        self.assertIn(f"Tonight page could not be started (is port {self.port} taken?)", self.log())
        self.assertNotIn("Tonight page started", self.log())


if __name__ == "__main__":
    unittest.main()
