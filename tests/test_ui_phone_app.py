"""The app on a phone's home screen (MOB-2): what the server gives for it, and how old a reading may be.

No browser here: the sheets, Back and being offline are driven in tests/test_ui_phone_shell.py.
"""
from __future__ import annotations

import json
import re
import shutil
import struct
import sys
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ui"))
sys.path.insert(0, str(ROOT / "tests"))

import server  # noqa: E402
from test_ui_page import Page, night, session  # noqa: E402

WEB = ROOT / "ui" / "web"


class Served(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.httpd = server.make_server(0, db=self.tmp / "none.db", font=self.tmp / "none")
        thread = threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def get(self, path):
        conn = HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=10)
        try:
            conn.request("GET", path)
            reply = conn.getresponse()
            return reply.status, dict(reply.getheaders()), reply.read()
        finally:
            conn.close()

    def test_the_manifest_opens_the_app_as_its_own_window_wherever_it_lives(self):
        status, headers, body = self.get("/app.webmanifest")
        self.assertEqual((status, headers["Content-Type"]), (200, "application/manifest+json; charset=utf-8"))
        got = json.loads(body)
        self.assertEqual(got["display"], "standalone")
        # behind code-server the app lives at /proxy/<port>/, so no address may begin at the root
        for address in (got["start_url"], got["scope"], got["id"], *(i["src"] for i in got["icons"])):
            self.assertNotRegex(address, r"^(/|http)")
        self.assertTrue(got["name"] and got["theme_color"] and got["background_color"])

    def test_the_icons_have_the_sizes_the_manifest_says(self):
        icons = json.loads(self.get("/app.webmanifest")[2])["icons"]
        self.assertTrue({"192x192", "512x512"} <= {i["sizes"] for i in icons})
        self.assertIn("maskable", {i.get("purpose") for i in icons})
        for name, size in [*((i["src"], i["sizes"]) for i in icons), ("icon-180.png", "180x180")]:
            status, headers, body = self.get("/" + name)
            self.assertEqual((status, headers["Content-Type"], body[:8]), (200, "image/png", b"\x89PNG\r\n\x1a\n"), name)
            self.assertEqual("%dx%d" % struct.unpack(">II", body[16:24]), size, name)

    def test_the_page_names_the_manifest_with_the_login_and_the_iphones_icon(self):
        page = self.get("/")[2].decode()
        # without "use-credentials" the browser asks for it signed out, and code-server answers with its login page
        self.assertRegex(page, r'<link rel="manifest" href="app.webmanifest" crossorigin="use-credentials">')
        self.assertIn('<link rel="apple-touch-icon" href="icon-180.png">', page)
        self.assertRegex(page, r'<meta name="theme-color" content="#\w{6}">')
        self.assertIn("viewport-fit=cover", page)

    def test_every_answer_names_the_apps_version_and_the_page_carries_the_same(self):
        _, headers, page = self.get("/")
        version = headers["X-Harness-App"]
        self.assertRegex(version, r"^[0-9a-f]{12}$")
        self.assertIn(f'<meta name="version" content="{version}">', page.decode())
        for path in ("/shell.js", "/night.json", "/sessions", "/sw.js"):
            self.assertEqual(self.get(path)[1]["X-Harness-App"], version, path)

    def test_the_version_changes_with_any_file_of_the_app(self):
        copy = self.tmp / "ui"
        shutil.copytree(WEB, copy / "web")
        with mock.patch.object(server, "HERE", copy):
            seen = {server.version()}
            for name in ("page.css", "sw.js", "tonight.js"):
                (copy / "web" / name).write_text((copy / "web" / name).read_text() + "\n")
                seen.add(server.version())
        self.assertEqual(len(seen), 4)

    def test_what_the_phone_keeps_is_the_app_and_never_the_log(self):
        text = (WEB / "sw.js").read_text()
        kept = re.search(r"const APP = \[(.*?)\]", text, re.S).group(1)
        names = set(re.findall(r"'([^']+)'", kept))
        files = {n for n, _ in server.FILES.values() if not n.endswith(".js")} - {"index.html", "customer.html"}
        packs = {"app.js?page=tonight", "app.js?but=tonight", "app.js?page=customer"}          # every script is in one of these (tests/test_ui_speed.py)
        self.assertEqual(names, files | packs | {"./", "customer", "outfit.woff2"})        # the two pages by their addresses
        self.assertFalse([n for n in names if "json" in n])


class Behind(Page):
    """How long the log has gone unread, as far as the night on screen is concerned."""

    def behind(self, now, read, **more):
        return self.view({**night(session("a", 0, 30), now=now), "collected_at": read, **more})["behind"]

    def test_a_reading_of_the_last_hour_is_not_old(self):
        self.assertIsNone(self.behind("2027-03-10T20:00:00Z", "2027-03-10T19:00:00Z"))      # it is read every half hour

    def test_a_night_still_running_with_an_old_reading_says_how_old(self):
        self.assertEqual(self.behind("2027-03-10T20:00:00Z", "2027-03-10T16:30:00Z"), 210)

    def test_a_night_that_ended_is_whole_once_the_log_was_read_after_it(self):
        self.assertIsNone(self.behind("2027-03-12T20:00:00Z", "2027-03-11T02:30:00Z"))

    def test_a_night_whose_end_was_never_read_says_so(self):
        self.assertEqual(self.behind("2027-03-11T06:00:00Z", "2027-03-11T00:00:00Z"), 360)

    def test_a_log_with_no_reading_at_all_gives_no_age(self):
        self.assertIsNone(self.behind("2027-03-10T20:00:00Z", None))

    def test_a_night_that_has_not_begun_misses_nothing(self):
        self.assertIsNone(self.behind("2027-03-10T10:00:00Z", "2027-03-10T05:00:00Z"))


if __name__ == "__main__":
    unittest.main()
