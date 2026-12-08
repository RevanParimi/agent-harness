"""TOKEN-1: effort by lane, and the status page for the phone.

Run: python3 -B -m unittest discover -s /home/coder/project/autopilot/tests

The runner tests use OPS-004's sandbox (a tmux server of their own, stand-ins for Claude, sleep,
the clock and the suite). The page is served on a free local port. Nothing under ~/devbox is read
or written.
"""
from __future__ import annotations

import json
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

from test_box_events import SOURCE, Sandbox, script

sys.path.insert(0, str(SOURCE))
import status_page  # noqa: E402


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


DIRECT = urllib.request.build_opener(urllib.request.ProxyHandler({}))   # never through a proxy


def fetch(port: int, path: str = "/", seconds: float = 20):
    """GET once the page is up."""
    end = time.time() + seconds
    while True:
        try:
            return DIRECT.open(f"http://127.0.0.1:{port}{path}", timeout=10)
        except urllib.error.HTTPError:
            raise
        except OSError:
            if time.time() > end:
                raise
            time.sleep(0.1)


class EffortByLane(Sandbox):
    """The owner, 3 Dec 2026: light phases at high; decision-path work stays at xhigh."""

    def setUp(self):
        super().setUp()
        self.make_repo()
        self.quiet_log()

    def set_story(self, lane: str, status: str = "todo") -> None:
        state = self.repo / "docs/planning/PI-2026-09/STATE.json"
        state.write_text(json.dumps({"next_task": "X", "tasks": [
            {"id": "OPS-002", "status": "done"}, {"id": "X", "status": status, "review_lane": lane}]}))

    def launchers(self) -> list[tuple[str, str, str]]:
        """(model, effort, the prompt's line about them) of each phase, in the order started."""
        out = []
        paths = sorted((self.ap / "runs").glob("*.sh"), key=lambda p: (p.stat().st_mtime_ns, p.name))
        for path in paths:
            m = re.search(r'--model "([^"]+)" --effort "([^"]+)"', path.read_text())
            prompt = path.with_suffix(".prompt").read_text()
            said = re.search(r"This session runs on (\S+) at (\S+) effort", prompt)
            self.assertIsNotNone(m, path.read_text())
            out.append((m.group(1), m.group(2), f"{said.group(1)} {said.group(2)}"))
        return out

    def test_a_light_phase_runs_at_high_and_is_told_so(self):
        self.set_story("light: operations")
        self.run_autopilot(max_phases=1)
        self.assertEqual(self.launchers(), [("sonnet", "high", "sonnet high")])
        self.assertIn("on sonnet, effort high", (self.ap / "autopilot.log").read_text())

    def test_a_light_story_awaiting_a_fresh_review_keeps_xhigh_on_sonnet(self):
        self.set_story("light: a review the owner asked for", "review_required")
        self.run_autopilot(max_phases=1)
        self.assertEqual(self.launchers(), [("sonnet", "xhigh", "sonnet xhigh")])

    def test_a_decision_path_phase_runs_at_xhigh(self):
        self.set_story("decision path: what is bought")
        self.run_autopilot(max_phases=1)
        self.assertEqual(self.launchers(), [("opus", "xhigh", "opus xhigh")])

    def test_a_light_phase_that_hands_back_restarts_on_opus_at_xhigh(self):
        self.set_story("light")
        self.scenario("phase1.sh", "finish NEEDS_OPUS")
        self.run_autopilot(max_phases=1)
        self.assertEqual([row[:2] for row in self.launchers()],
                         [("sonnet", "high"), ("opus", "xhigh")])

    def test_the_protocol_keeps_the_opus_check_at_xhigh_whatever_the_phase_runs_at(self):
        text = (SOURCE / "protocol.md").read_text()
        self.assertIn('model "opus", effort "xhigh"', " ".join(text.split()))


class PageText(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="token1-"))
        self.addCleanup(shutil.rmtree, self.root, True)

    def fake(self, body: str) -> Path:
        path = self.root / "autopilot.sh"
        script(path, "#!/bin/sh\n" + body + "\n")
        return path

    def test_the_page_shows_what_status_printed_with_everything_escaped(self):
        sh = self.fake("[ \"$1\" = status ] || exit 7\n"
                       "echo 'RUNNING: runner p1'\n"
                       "echo '<script>alert(1)</script> & \"q\"' \necho '  last line'")
        text = status_page.run_status(sh)
        page = status_page.render(text, datetime(2026, 12, 3, 18, 0, tzinfo=timezone.utc))
        self.assertIn("<h1>RUNNING: runner p1</h1>", page)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt; &amp; &quot;q&quot;\n  last line</pre>", page)
        self.assertNotIn("<script>", page)
        self.assertIn("Read Thu 03 Dec 23:30:00 IST", page)     # 18:00 UTC
        self.assertIn('<meta http-equiv="refresh" content="60">', page)

    def test_a_status_that_fails_or_hangs_or_is_missing_is_never_quiet(self):
        failed = status_page.run_status(self.fake("echo broke; exit 3"))
        self.assertEqual(failed.split("\n")[0], "STATUS UNREADABLE")
        self.assertIn("exited 3", failed)
        self.assertIn("broke", failed)
        started = time.time()
        hung = status_page.run_status(self.fake("sleep 30"), limit_s=0.5)
        self.assertLess(time.time() - started, 10)
        self.assertIn("gave no answer", hung)
        missing = status_page.run_status(self.root / "nowhere.sh")
        self.assertEqual(missing.split("\n")[0], "STATUS UNREADABLE")
        self.assertIn("STATUS EMPTY", status_page.render("", datetime.now(timezone.utc)))

    def test_status_runs_only_when_looked_at_and_at_most_once_per_cache_time(self):
        count = self.root / "count"
        sh = self.fake(f"echo ran >> '{count}'; echo 'NOT RUNNING'")
        now = [100.0]
        page = status_page.Page(sh, cache_s=30, clock=lambda: now[0])
        self.assertFalse(count.exists(), "nothing runs until someone looks")
        page.get()
        now[0] = 129.9
        page.get()
        self.assertEqual(count.read_text().count("ran"), 1)
        now[0] = 130.0
        page.get()
        self.assertEqual(count.read_text().count("ran"), 2)

    def test_over_http_only_the_page_is_served_and_only_on_this_machine(self):
        sh = self.fake("echo 'NOT RUNNING'")
        server = status_page.make_server(0, status_page.Page(sh))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        self.assertEqual(server.server_address[0], "127.0.0.1")
        port = server.server_address[1]
        got = fetch(port)
        self.assertEqual(got.status, 200)
        self.assertIn(b"<h1>NOT RUNNING</h1>", got.read())
        self.assertEqual(got.headers["Cache-Control"], "no-store")
        self.assertIn("default-src 'none'", got.headers["Content-Security-Policy"])
        self.assertEqual(fetch(port, "/?x=1").status, 200)
        for path in ("/autopilot.sh", "/../CLAUDE.md", "/status.html"):
            with self.assertRaises(urllib.error.HTTPError, msg=path) as caught:
                fetch(port, path)
            self.assertEqual(caught.exception.code, 404)
        with self.assertRaises(urllib.error.HTTPError) as posted:
            DIRECT.open(urllib.request.Request(
                f"http://127.0.0.1:{port}/", data=b"x", method="POST"), timeout=10)
        self.assertEqual(posted.exception.code, 501)

    def test_a_client_that_sends_nothing_does_not_hold_the_page(self):
        sh = self.fake("echo 'NOT RUNNING'")
        server = status_page.make_server(0, status_page.Page(sh))
        server.RequestHandlerClass.timeout = 0.5
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        port = server.server_address[1]
        with socket.create_connection(("127.0.0.1", port)):
            self.assertEqual(fetch(port).status, 200)


class PageCommand(Sandbox):
    def setUp(self):
        super().setUp()
        self.make_repo()
        self.quiet_log()
        shutil.copy2(SOURCE / "status_page.py", self.ap / "status_page.py")
        self.port = free_port()
        self.env["AUTOPILOT_PAGE_PORT"] = str(self.port)

    def test_page_starts_it_once_says_where_and_serves_what_status_prints(self):
        self.env["VSCODE_PROXY_URI"] = "https://box.example/proxy/{{port}}/"
        first = self.ap_sh("page")
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        self.assertIn(f"running, at https://box.example/proxy/{self.port}/", first.stdout)
        body = fetch(self.port).read().decode()
        self.assertIn("<h1>NOT RUNNING</h1>", body)
        self.assertIn("--- box", body)
        self.assertIn("--- last phases", body)
        again = self.ap_sh("page")
        self.assertEqual(again.returncode, 0)
        log = (self.ap / "autopilot.log").read_text()
        self.assertEqual(log.count("status page started"), 1)

    def test_start_brings_the_page_up_and_a_port_in_use_is_said(self):
        self.run_autopilot(max_phases=1)
        self.assertIn("status page started", (self.ap / "autopilot.log").read_text())
        self.assertEqual(fetch(self.port).status, 200)
        self.ap_sh("stop", "now")
        taken = socket.socket()
        self.addCleanup(taken.close)
        self.port = free_port()
        taken.bind(("127.0.0.1", self.port))
        taken.listen()
        self.env["AUTOPILOT_PAGE_PORT"] = str(self.port)
        self.scenario("on_sleep_1.sh", "/bin/sleep 2")          # the real page needs a moment to fail
        subprocess.run([shutil.which("tmux"), "-L", self.socket, "kill-session", "-t", "=statuspage"],
                       env=self.env, capture_output=True)
        refused = self.ap_sh("page")
        self.assertEqual(refused.returncode, 1, refused.stdout)
        self.assertIn("NOT RUNNING", refused.stdout)
        log = (self.ap / "autopilot.log").read_text()
        self.assertIn(f"status page could not be started (is port {self.port} taken?)", log)
        self.assertNotIn(f"status page started on port {self.port}", log)


if __name__ == "__main__":
    unittest.main()
