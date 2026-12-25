"""The server of the Tonight page (HARNESS-UI-1, slice 2), on an invented database."""
from __future__ import annotations

import json
import sys
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path

AP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(AP / "ui"))
sys.path.insert(0, str(AP / "tests"))

import server  # noqa: E402
from test_ui_night import NIGHT, Base  # noqa: E402


class Names(unittest.TestCase):
    def test_no_module_of_the_app_has_the_name_of_a_program_beside_it(self):
        """Both folders are searched for modules (the estimator's programs stand beside this one), so the first found would be taken for the other."""
        self.assertEqual({p.name for p in (AP / "ui").glob("*.py")} & {p.name for p in AP.glob("*.py")}, set())


class Served(Base):
    def setUp(self):
        super().setUp()
        self.font = Path(self.tmp.name) / "font.woff2"
        self.font.write_bytes(b"wOF2-invented")
        self.httpd = self.start(self.path, self.font)

    def start(self, db, font):
        httpd = server.make_server(0, db=db, font=font)
        thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(httpd.server_close)
        self.addCleanup(httpd.shutdown)
        return httpd

    def get(self, path, method="GET", httpd=None):
        conn = HTTPConnection("127.0.0.1", (httpd or self.httpd).server_address[1], timeout=10)
        try:
            conn.request(method, path)
            reply = conn.getresponse()
            return reply.status, dict(reply.getheaders()), reply.read()
        finally:
            conn.close()

    def test_it_listens_on_this_machine_only(self):
        self.assertEqual(self.httpd.server_address[0], "127.0.0.1")

    def test_the_page_and_its_files(self):
        for path, kind in (("/", "text/html"), ("/page.css", "text/css"), ("/logic.js", "text/javascript"),
                           ("/pages.js", "text/javascript"), ("/parts.js", "text/javascript"),
                           ("/shell.js", "text/javascript"), ("/tonight.js", "text/javascript"), ("/outfit.woff2", "font/woff2")):
            status, headers, body = self.get(path)
            self.assertEqual(status, 200, path)
            self.assertTrue(headers["Content-Type"].startswith(kind), path)
            self.assertTrue(body, path)

    def test_every_file_the_page_names_is_served_by_a_relative_address(self):
        """Behind code-server the page lives at /proxy/<port>/, so an address starting at / would miss."""
        import re
        page = self.get("/")[2].decode()
        named = [n for n in re.findall(r'(?:src|href)="([^"]+)"', page) if n != "data:,"]
        self.assertTrue(named)
        for name in named:
            self.assertFalse(name.startswith(("/", "http")), name)
            self.assertEqual(self.get("/" + name)[0], 200, name)
        for name in ("page.css", "parts.js", "shell.js", "tonight.js"):
            text = self.get("/" + name)[2].decode()
            self.assertNotRegex(text, r"url\(['\"]?(/|http)|fetch\(['\"`](/|http)", name)

    def test_the_browser_is_told_to_load_nothing_from_anywhere_else(self):
        for path in ("/", "/night.json"):
            headers = self.get(path)[1]
            self.assertIn("default-src 'self'", headers["Content-Security-Policy"])
            self.assertNotIn("http", headers["Content-Security-Policy"])
            self.assertNotIn("unsafe", headers["Content-Security-Policy"])
            self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
            self.assertEqual(headers["Cache-Control"], "no-store")

    def test_the_night_as_json(self):
        self.phase("a", "2027-03-10T13:00:00Z", "2027-03-10T13:30:00Z")
        self.summary("a", "2027-03-10T13:30:00Z", "WEB-41 · implement · light · done", "WEB-41",
                     did="<img src=x onerror=alert(1)>")
        status, headers, body = self.get(f"/night.json?night={NIGHT}")
        self.assertEqual(status, 200)
        self.assertTrue(headers["Content-Type"].startswith("application/json"))
        got = json.loads(body)
        self.assertEqual((got["night"], [s["id"] for s in got["sessions"]]), (NIGHT, ["a"]))
        self.assertEqual(got["sessions"][0]["note"], "<img src=x onerror=alert(1)>")

    def test_no_night_asked_for_means_the_last_one(self):
        status, _, body = self.get("/night.json")
        self.assertEqual(status, 200)
        self.assertRegex(json.loads(body)["night"], r"^\d{4}-\d\d-\d\d$")

    def test_a_night_that_is_no_date_is_refused(self):
        for bad in ("tomorrow", "2027-13-40", "../etc", "9999-12-31", "20270310", "2027-W10-3"):
            self.assertEqual(self.get(f"/night.json?night={bad}")[0], 400, bad)

    def test_a_log_that_cannot_be_read_says_so_and_makes_no_file(self):
        missing = Path(self.tmp.name) / "no-such.db"
        status, _, body = self.get("/night.json", httpd=self.start(missing, self.font))
        self.assertEqual(status, 503)
        self.assertIn("error", json.loads(body))
        self.assertNotIn(str(missing), body.decode())
        self.assertFalse(missing.exists())

    def test_nothing_else_is_served(self):
        for path in ("/night.py", "/../night.py", "/%2e%2e/night.py", "/web/shell.js", "/etc/passwd", "/logs/harness.db"):
            self.assertEqual(self.get(path)[0], 404, path)

    def test_it_only_reads(self):
        for method in ("PUT", "DELETE"):
            self.assertEqual(self.get("/night.json", method=method)[0], 501, method)
        for page in ("/", "/night.json", "/estimate.json", "/split.json"):          # the one thing that can be asked for is /split (test_ui_estimate)
            self.assertEqual(self.get(page, method="POST")[0], 404, page)

    def test_without_the_font_the_page_still_comes(self):
        bare = self.start(self.path, Path(self.tmp.name) / "no-font.woff2")
        self.assertEqual(self.get("/outfit.woff2", httpd=bare)[0], 404)
        self.assertEqual(self.get("/", httpd=bare)[0], 200)


del Base      # its own tests run in test_ui_night

if __name__ == "__main__":
    unittest.main()
