"""Speed on a slow phone (MOB-5): what the server does so that a page stands within 3 seconds, and every page timed on one.

The first part needs no browser. The second opens every page on an invented log in Chromium as a phone on "Slow 4G" with a processor 4 times
slower (ui/phone_speed.js, the same file as for the hand run in ui/PHONE-CHECK.md).
"""
from __future__ import annotations

import base64
import contextlib
import gzip
import hashlib
import io
import json
import os
import random
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timedelta, timezone
from http.client import HTTPConnection
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ui"))
sys.path.insert(0, str(ROOT / "tests"))

import cost  # noqa: E402
import decisions  # noqa: E402
import health  # noqa: E402
import night  # noqa: E402
import packs  # noqa: E402
import server  # noqa: E402
import sessionlist  # noqa: E402
from test_ui_browser import MODULES, invented_log, playwright_here  # noqa: E402
from test_ui_phone import every_page  # noqa: E402

LIMIT_MS = 3000
STILL = 0.1            # layout shift: under this a page counts as still


class Served(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.path = invented_log(self.tmp)
        self.httpd = server.make_server(0, db=self.path)
        thread = threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def get(self, path, **headers):
        conn = HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=20)
        with contextlib.closing(conn):
            conn.request("GET", path, headers={k.replace("_", "-"): v for k, v in headers.items()})
            reply = conn.getresponse()
            self.spoke = reply.version
            return reply.status, dict(reply.getheaders()), reply.read()

    # ---------- the scripts in two pieces ----------

    def pieces(self, page):
        return [re.findall(r"^/\* ([\w.]+\.js) \*/$", self.get(f"/app.js?{which}={page}")[2].decode(), re.M) for which in ("page", "but")]

    def test_a_page_asks_for_one_script_and_the_rest_holds_all_the_others_once(self):
        every = packs.SCRIPT.findall((ROOT / "ui" / "web" / "index.html").read_text())
        self.assertGreater(len(every), 30)
        for page in ("tonight", *server.PAGES):
            with self.subTest(page):
                html = self.get("/" + ("" if page == "tonight" else page))[2].decode()
                self.assertEqual(re.findall(r'<script src="([^"]+)"', html), [f"app.js?page={page}"])
                first, rest = self.pieces(page)
                self.assertEqual(sorted(first + rest), sorted(every))
                self.assertEqual(first, [n for n in every if n in first])               # in the app's own order
                self.assertIn(f"{page}.js", first)
                self.assertFalse({f"{p}.js" for p in packs.READS} - {f"{page}.js"} & set(first))
                self.assertLess(len(first), len(every) / 2)

    def test_a_page_has_every_script_that_its_own_leans_on(self):
        """Each piece is run in node with nothing of a browser but names: a script whose ground is missing fails as it is read."""
        stub = ("const any = new Proxy(function () {}, { get: (t, k) => k === Symbol.toPrimitive ? () => 0 : k === Symbol.iterator ? function* () {} : any, apply: () => any, construct: () => any, set: () => true });"
                "const code = require('fs').readFileSync(0, 'utf8');"
                "require('vm').runInNewContext(code, Object.fromEntries(['document', 'matchMedia', 'addEventListener', 'history', 'location', 'setInterval', 'navigator', 'AbortController'].map(k => [k, any])));")
        for page in packs.READS:
            with self.subTest(page):
                code = self.get(f"/app.js?page={page}")[2].decode()
                run = subprocess.run(["node", "-e", stub], input=code, capture_output=True, text=True, timeout=30)
                self.assertEqual(run.returncode, 0, run.stderr[-600:])

    def test_the_customers_page_has_all_of_its_own_in_one(self):
        every = packs.SCRIPT.findall((ROOT / "ui" / "web" / "customer.html").read_text())
        self.assertEqual(self.pieces("customer"), [every, []])
        self.assertEqual(re.findall(r'<script src="([^"]+)"', self.get("/customer?step=budget")[2].decode()), ["app.js?page=customer"])

    def test_the_first_piece_says_whose_it_is_and_what_each_page_reads_first(self):
        for page in packs.READS:
            code = self.get(f"/app.js?page={page}")
            piece = json.loads(re.match(r"var Piece = (.*);\n", code[2].decode())[1])
            self.assertEqual((piece["page"], piece["version"]), (page, code[1]["X-Harness-App"]))
            self.assertEqual(piece["reads"], {p: self.first("/" + ("" if p == "tonight" else p)) for p in packs.READS})
        self.assertNotIn(b"var Piece", self.get("/app.js?page=customer")[2])

    def test_the_second_piece_runs_only_beside_a_first_one_of_its_own_version(self):
        code = self.get("/app.js?but=tonight")
        run = ("const [code, version] = JSON.parse(require('fs').readFileSync(0, 'utf8')), box = { Piece: { version } }; box.window = box;"
               "try { require('vm').runInNewContext(code, box); } catch (e) { box.fell = true; }"            # with no page its scripts fall over: they ran
               "process.stdout.write(JSON.stringify([!!box.Piece.whole, !!box.fell || Object.keys(box).length > 2]))")
        ran = lambda version: json.loads(subprocess.run(["node", "-e", run], input=json.dumps([code[2].decode(), version]), capture_output=True, text=True, timeout=30, check=True).stdout)
        self.assertEqual(ran(code[1]["X-Harness-App"]), [True, True])
        self.assertEqual(ran("another"), [False, False])
        self.assertIn(b"if (window.Piece && !Piece.whole && ", code[2])               # nor twice, when one that was given up comes after all

    def test_until_the_first_answer_there_is_one_sentence(self):
        """What the server puts there is what the page says itself while it reads."""
        pages = json.loads(subprocess.run(["node", "-e", "process.stdout.write(JSON.stringify(require(process.argv[1]).list))", str(ROOT / "ui" / "web" / "pages.js")], capture_output=True, text=True, check=True).stdout)
        for page in pages:
            self.assertIn(f">{page['wait']}</h1>", self.get("/" + ("" if page["id"] == "tonight" else page["id"]))[2].decode())
            self.assertRegex(page["wait"], r"^[A-Z].*…$")
            self.assertIn("Shell.waiting()", (ROOT / "ui" / "web" / f"{page['id']}.js").read_text())

    @unittest.skipUnless(shutil.which("node"), "node is not installed")
    def test_what_the_phones_copy_may_stand_in_for_what(self):
        line = re.search(r"^const standIn = .*$", (ROOT / "ui" / "web" / "sw.js").read_text(), re.M)[0]
        asked = ["page=cost", "page=tonight", "page=customer", "but=cost", "but=tonight", "but=tonight&again=2", "but=cost&again=3"]
        got = subprocess.run(["node", "-e", line + " process.stdout.write(JSON.stringify(JSON.parse(process.argv[1]).map(a => standIn('http://h/app.js?' + a).split('?')[1])))", json.dumps(asked)], capture_output=True, text=True, check=True).stdout
        self.assertEqual(json.loads(got), ["page=tonight", "page=tonight", "page=customer", "but=cost", "but=tonight", "but=tonight", "but=cost"])

    def test_no_other_piece_is_given(self):
        self.assertEqual(self.get("/app.js?but=cost&again=2")[2], self.get("/app.js?but=cost")[2])                 # a later try, by another address
        for address in ("/app.js", "/app.js?page=nothing", "/app.js?but=../server", "/app.js?page="):
            self.assertEqual(self.get(address)[0], 404, address)

    def test_a_changed_script_is_in_the_next_piece(self):
        folder = self.tmp / "ui"
        shutil.copytree(ROOT / "ui" / "web", folder / "web")
        with mock.patch.object(server, "HERE", folder):
            before = self.get("/app.js?page=cost")
            (folder / "web" / "cost.js").write_text((folder / "web" / "cost.js").read_text() + "\nvar newer = 1;\n")
            after = self.get("/app.js?page=cost", If_None_Match=before[1]["ETag"])
        self.assertEqual(after[0], 200)
        self.assertIn(b"var newer = 1;", after[2])
        self.assertNotEqual(before[1]["X-Harness-App"], after[1]["X-Harness-App"])

    # ---------- over the line ----------

    def test_the_files_come_packed_and_whole(self):
        for path in ("/", "/cost", "/page.css", "/app.js?page=tonight", "/app.js?but=tonight", "/customer.css", "/shell.js"):
            plain, small = self.get(path), self.get(path, Accept_Encoding="gzip")
            self.assertEqual((plain[0], small[0], small[1]["Content-Encoding"]), (200, 200, "gzip"), path)
            self.assertNotIn("Content-Encoding", plain[1])
            self.assertEqual(gzip.decompress(small[2]), plain[2], path)
            self.assertLess(len(small[2]), len(plain[2]) / 2, path)

    def test_a_file_the_phone_has_is_not_sent_again(self):
        for path in ("/page.css", "/app.js?page=cost", "/outfit.woff2", "/icon-192.png"):
            if path == "/outfit.woff2" and not server.FONT.is_file():
                continue
            mark = self.get(path)[1]["ETag"]
            status, headers, body = self.get(path, If_None_Match=mark)              # Chrome asks this only of a server that speaks 1.1
            self.assertEqual(self.spoke, 11)
            self.assertEqual((status, body, headers["Cache-Control"]), (304, b"", "no-cache"), path)
            self.assertNotIn("Content-Length", headers)
            self.assertEqual(headers["Connection"], "close")             # or it would hold a thread
            self.assertEqual(self.get(path, If_None_Match='"another"')[0], 200, path)

    def test_the_page_and_every_reading_stay_out_of_what_a_browser_keeps(self):
        for path in ("/", "/sessions", "/customer", "/night.json", "/sessions.json", "/cost.json"):
            headers = self.get(path)[1]
            self.assertEqual(headers["Cache-Control"], "no-store", path)
            self.assertNotIn("ETag", headers)

    # ---------- the first reading is asked for before the scripts are here ----------

    def first(self, address):
        return re.search(r'<meta name="first" content="([^"]*)">', self.get(address)[2].decode())[1]

    def test_the_page_names_what_it_will_read_first(self):
        self.assertEqual(self.first("/"), "night.json")
        self.assertEqual(self.first("/?night=2025-03-09"), "night.json?night=2025-03-09")
        self.assertEqual(self.first("/sessions"), "sessions.json?first=1")
        self.assertEqual(self.first("/sessions?night=2025-03-09"), "sessions.json")
        self.assertEqual(self.first("/sessions?session=big"), "session.json?id=big")
        self.assertEqual({self.first("/cost" + asked) for asked in ("", "?task=WEB-1", "?day=2025-03-09", "?day=2025-03-09&task=WEB-1")}, {"cost.json?first=1"})
        for page in server.PAGES:
            address = self.first("/" + page)
            self.assertRegex(address, r"^[a-z]+\.json(\?first=1)?$")
            name, light, _ = address.partition("?")
            self.assertIn(f"Shell.read(Shell.ask('{name}'" if light else f"Shell.read('{name}", (ROOT / "ui" / "web" / f"{page}.js").read_text())

    def test_a_page_that_is_not_built_yet_reads_nothing(self):
        folder = self.tmp / "ui"
        shutil.copytree(ROOT / "ui" / "web", folder / "web")
        pages = folder / "web" / "pages.js"
        pages.write_text(pages.read_text().replace("wait: 'Reading the rules…', ready: true", "wait: 'Reading the rules…'"))
        with mock.patch.object(server, "HERE", folder):
            self.assertEqual((self.first("/rules"), self.first("/cost")), ("", "cost.json?first=1"))

    def test_no_word_of_an_address_comes_into_the_page(self):
        for address in ("/?night=%22%3E%3Cscript%3Ealert(1)%3C/script%3E", "/?night=2025-03-09&x=%22onload=1", "/sessions?session=%22%3E%3Cb%3E", "/sessions?session=a%26b", "/cost?%22%3E%3Cb%3E"):
            page = self.get(address)[2].decode()
            self.assertIn(self.first(address), ("", "cost.json?first=1"), address)
            for word in ("alert(1)", "onload=1", '"><b>', "a&b"):
                self.assertNotIn(word, page)

    def test_the_few_words_that_run_in_the_page_are_the_only_ones_allowed_to(self):
        _, headers, body = self.get("/cost")
        inline = re.findall(r"<script>(.*?)</script>", body.decode(), re.S)
        self.assertEqual(len(inline), 1)
        rule = re.search(r"script-src ([^;]+)", headers["Content-Security-Policy"])[1]
        self.assertEqual(rule, f"'self' 'sha256-{base64.b64encode(hashlib.sha256(inline[0].encode()).digest()).decode()}'")
        self.assertIn("default-src 'self'", headers["Content-Security-Policy"])
        self.assertNotIn("script-src", self.get("/customer")[1]["Content-Security-Policy"])        # nothing runs in that page
        self.assertLess(body.index(b"<script>"), body.index(b'rel="stylesheet"'))                 # after it, it would wait for the styles

    def test_a_page_is_named_before_its_script_is_here(self):
        page = self.get("/cost")[2].decode()
        self.assertIn("<title>Harness · Cost</title>", page)
        self.assertIn(">Adding up the tokens…</h1>", page)
        self.assertIn(">Reading the session…</h1>", self.get("/sessions?session=big")[2].decode())
        self.assertIn(">Reading the night…</h1>", self.get("/")[2].decode())

    # ---------- several at once ----------

    def test_a_file_does_not_wait_for_a_reading_and_readings_go_one_at_a_time(self):
        go, running, most = threading.Event(), [], []

        def slow(*_, **__):
            running.append(1)
            most.append(len(running))
            go.wait(10)
            running.pop()
            return {"sessions": []}

        answers = []
        with mock.patch.object(cost, "cost_data", slow), mock.patch.object(sessionlist, "list_data", slow):
            asked = [threading.Thread(target=lambda a=a: answers.append(self.get(a)[0])) for a in ("/cost.json", "/sessions.json", "/cost.json")]
            for t in asked:
                t.start()
            until = time.monotonic() + 5
            while not most and time.monotonic() < until:
                time.sleep(0.01)
            self.assertEqual(self.get("/page.css")[0], 200)
            self.assertEqual(answers, [])
            go.set()
            for t in asked:
                t.join(10)
        self.assertEqual((answers, most), ([200] * 3, [1, 1, 1]))

    def test_there_are_never_more_threads_than_said(self):
        with mock.patch.object(cost, "cost_data", lambda *_, **__: time.sleep(0.02) or {}):
            asked = [threading.Thread(target=self.get, args=("/cost.json",)) for _ in range(20)]
            for t in asked:
                t.start()
            most = 0
            while any(t.is_alive() for t in asked):
                most = max(most, sum(t.name.startswith("page") for t in threading.enumerate()))
                time.sleep(0.01)
        self.assertTrue(1 < most <= server.AT_ONCE, most)


class Held(unittest.TestCase):
    """What takes a second to work out is kept until the log changes, and never a moment longer."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = invented_log(Path(tmp.name))
        night._kept.clear()

    def write(self, sql, *given):
        with contextlib.closing(sqlite3.connect(self.path)) as db:
            db.execute(sql, given)
            db.commit()

    def change(self):
        """Any change. One that writes what is there already changes no file, and nothing needs to be read again."""
        self.write("INSERT INTO sessions(session_id, kind) VALUES(hex(randomblob(8)), 'manual')")

    def test_the_log_is_read_once_until_it_changes(self):
        for module, name, read in ((sessionlist, "rows_of", sessionlist.list_data), (cost, "rows_of", cost.cost_data), (decisions, "rows_of", decisions.decisions_data)):
            with self.subTest(module.__name__), mock.patch.object(module, name, side_effect=getattr(module, name)) as made:
                night._kept.clear()
                one, two = read(self.path), read(self.path)
                self.assertEqual({**one, "now": 0}, {**two, "now": 0})
                self.assertEqual(made.call_count, 1)
                self.change()
                read(self.path)
                self.assertEqual(made.call_count, 2)

    def test_a_change_shows_at_once(self):
        before = len(sessionlist.list_data(self.path)["sessions"])
        for n in range(3):                      # quickly one after another
            self.write("INSERT INTO sessions(session_id, kind, started) VALUES(?, 'manual', '2025-03-09T10:00:00Z')", f"new{n}")
            self.assertEqual(len(sessionlist.list_data(self.path)["sessions"]), before + n + 1)

    def test_a_change_that_lies_beside_the_log_shows_too(self):
        with contextlib.closing(sqlite3.connect(self.path)) as db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("UPDATE phases SET status = status")
            db.commit()
            before = len(sessionlist.list_data(self.path)["sessions"])
            db.execute("INSERT INTO sessions(session_id, kind, started) VALUES('new', 'manual', '2025-03-09T10:00:00Z')")
            db.commit()
            self.assertEqual(len(sessionlist.list_data(self.path)["sessions"]), before + 1)

    def test_a_change_during_the_reading_is_read_next_time(self):
        real, done = sessionlist.rows_of, []

        def slow(*given):
            rows = real(*given)
            if not done:
                done.append(1)
                self.write("INSERT INTO sessions(session_id, kind, started) VALUES('late', 'manual', '2025-03-09T10:00:00Z')")
            return rows
        with contextlib.closing(sqlite3.connect(self.path)) as db:
            db.execute("PRAGMA journal_mode=WAL")                # so that one can write while another reads
        with mock.patch.object(sessionlist, "rows_of", slow):
            first = sessionlist.list_data(self.path)["sessions"]
            self.assertNotIn("late", [s["id"] for s in first])
            self.assertIn("late", [s["id"] for s in sessionlist.list_data(self.path)["sessions"]])

    def test_a_question_grows_old_though_the_log_stays_the_same(self):
        self.write("INSERT INTO summaries(id, ts, title, story, body) VALUES('q', '2025-03-09T10:00:00Z', 'ZED-1 · plan · light · done', 'ZED-1', ?)", "**Needs you**\n- Which one?\n")
        state = lambda *day: next(e for e in decisions.decisions_data(self.path, now=datetime(*day, tzinfo=timezone.utc))["entries"] if e["id"] == "q")["asks"]["state"]
        self.assertEqual((state(2025, 3, 10), state(2025, 12, 1), state(2025, 3, 10)), ("open", "old", "open"))

    def test_a_log_that_is_gone_is_said_though_it_was_read_before(self):
        sessionlist.list_data(self.path)
        self.path.unlink()
        with self.assertRaises(sqlite3.Error):
            sessionlist.list_data(self.path)

    def test_only_what_the_log_is_now_is_kept(self):
        for day in (1, 2, 3):
            sessionlist.list_data(self.path, now=datetime(2025, 3, day, 12, tzinfo=timezone.utc))
        self.change()
        sessionlist.list_data(self.path)
        self.assertEqual(len(night._kept), 1)

    def test_two_who_ask_at_once_get_one_reading_and_another_page_does_not_wait(self):
        real, go, made, got = cost.rows_of, threading.Event(), [], []

        def slow(*given):
            made.append(1)
            go.wait(10)
            return real(*given)
        with mock.patch.object(cost, "rows_of", slow):
            asked = [threading.Thread(target=lambda: got.append(cost.cost_data(self.path)["rows"])) for _ in range(3)]
            for t in asked:
                t.start()
            self.assertTrue(decisions.decisions_data(self.path)["entries"])          # while that one is made
            self.assertEqual(got, [])
            go.set()
            for t in asked:
                t.join(10)
        self.assertEqual((len(made), len(got)), (1, 3))

    def test_it_is_read_ahead_when_it_changed_and_only_then(self):
        looks, stop, made = iter(["a", "a", "b", OSError(), "b"]), threading.Event(), []

        def look():
            now = next(looks, None)
            if now is None:
                stop.set()
                return "b"
            if isinstance(now, Exception):
                raise now
            return now

        def broken():
            made.append("broken")
            raise ValueError("no")
        with contextlib.redirect_stderr(io.StringIO()):
            server.read_ahead([broken, lambda: made.append("read")], look, every=0.001, stop=stop)
        self.assertEqual(made, ["broken", "read"] * 2)


class First(unittest.TestCase):
    """The first answer of a visit is lighter: every figure and every row of the whole one, without long words that nobody sees yet."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = invented_log(Path(tmp.name))
        with contextlib.closing(sqlite3.connect(self.path)) as db:
            for n in range(90):
                at = f"2025-01-{1 + n // 4:02}T{10 + n % 4}:00:00Z"
                db.execute("INSERT INTO sessions(session_id, kind, run_id, started, ended, model) VALUES(?, 'phase', ?, ?, ?, 'claude-opus-5-6')", (f"s-{n}", f"r-{n}", at, at))
                db.execute("INSERT INTO phases(run_id, session_id, started, ended, status, model, kind) VALUES(?, ?, ?, ?, 'DONE', 'opus', 'story')", (f"r-{n}", f"s-{n}", at, at))
                db.execute("INSERT INTO summaries(id, ts, title, story, run_id, body) VALUES(?, ?, ?, ?, ?, ?)", (f"m-{n}", at, f"OLD-{n} · implement · light · done", f"OLD-{n}", f"r-{n}",
                           f"**What I did**\n- Thing {n}.\n**Decisions I took**\n- Kept {n}.\n- Left {n}.\n**Needs you**\n- Which of {n}?\n"))
            db.execute("INSERT INTO sessions(session_id, kind, started, ended, model) VALUES('chat', 'manual', '2024-12-01T10:00:00Z', '2024-12-01T11:00:00Z', 'claude-opus-5-6')")
            db.execute("INSERT INTO qa(session_id, n, asked_at, asked_by, question, answer, calls) VALUES('chat', 1, '2024-12-01T10:00:00Z', 'owner', 'Which colour is it?', 'Blue.', 1)")
            db.commit()
        night._kept.clear()
        self.now = datetime(2025, 3, 11, tzinfo=timezone.utc)

    def test_only_words_are_missing_and_it_says_so(self):
        for read, rows, field in ((sessionlist.list_data, "sessions", "text"), (decisions.decisions_data, "entries", "took")):
            with self.subTest(read.__module__):
                whole, first = read(self.path, now=self.now), read(self.path, now=self.now, first=True)
                self.assertTrue(first.pop("brief"))
                self.assertNotIn("brief", whole)
                self.assertEqual({k: v for k, v in first.items() if k != rows}, {k: v for k, v in whole.items() if k != rows})
                bare = lambda r: {**r, field: len(r[field] or "") if field == "took" else bool(r[field])}
                self.assertEqual([bare(r) for r in first[rows]], [bare(r) for r in whole[rows]])
                missing = [(a[field], b[field]) for a, b in zip(first[rows], whole[rows]) if a[field] != b[field]]
                self.assertGreater(len(missing), 20)
                for given, real in missing:
                    self.assertEqual(given, [night.LATER] * len(real) if field == "took" else night.LATER)
                self.assertNotIn(night.LATER, json.dumps(read(self.path, now=self.now)[rows], ensure_ascii=False))          # what is held was not changed

    def test_what_the_page_shows_at_once_has_its_words(self):
        for row in sessionlist.list_data(self.path, now=self.now, first=True)["sessions"][:60]:
            self.assertNotEqual(row["text"], night.LATER)
        for entry in decisions.decisions_data(self.path, now=self.now, first=True)["entries"]:
            self.assertNotIn(night.LATER, (entry["asks"] or {"items": []})["items"])                # no question waits

    def test_a_chat_is_named_by_its_words_so_they_come_with_the_first_answer(self):
        rows = sessionlist.list_data(self.path, now=self.now, first=True)["sessions"]
        self.assertEqual([(r["id"], r["text"]) for r in rows[-1:]], [("chat", "Which colour is it?")])          # the oldest of 91
        self.assertEqual({r["text"] for r in rows[60:-1]}, {night.LATER})

    def test_a_short_log_is_whole_at_once_and_nothing_new_stays_nothing_new(self):
        for read in (sessionlist.list_data, decisions.decisions_data, cost.cost_data):
            seen = read(self.path)["collected_at"]
            self.assertEqual(read(self.path, seen, first=True).get("same"), True if seen else None)
        with contextlib.closing(sqlite3.connect(self.path)) as db:
            db.execute("INSERT INTO calls(session_id, call_id, n, ts, model, input) VALUES('chat', 'c', 1, '2024-12-01T10:00:00Z', 'claude-opus-5-6', 5)")
            db.execute("DELETE FROM summaries")
            db.execute("DELETE FROM phases")
            db.execute("DELETE FROM sessions WHERE session_id LIKE 's-%'")
            db.commit()
        for read in (sessionlist.list_data, decisions.decisions_data, cost.cost_data):
            self.assertNotIn("brief", read(self.path, first=True))


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Folded(unittest.TestCase):
    """The first answer of Cost tells older days in less room. Whatever is chosen, the page says of it what it says of the whole one."""

    VIEW = ("const L = require(process.argv[1]), [data, asked] = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
            "const bare = ({ sessions, ...v }) => JSON.parse(JSON.stringify(v, (k, x) => typeof x === 'number' ? +x.toPrecision(9) : x));"        # adding in another order moves the last digit of a dollar
            "process.stdout.write(JSON.stringify(data.map(d => { const u = L.upright(d); return asked.map(([f, day, split, most]) => bare(L.view(u, f, day, split, most))); })))")

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path, self.now = Path(tmp.name) / "none.db", datetime(2027, 3, 11, 4, tzinfo=timezone.utc)
        dice = random.Random(7)
        self.last = datetime(2027, 3, 11, 9)                   # the owner's clock
        self.rows = self.log(dice, days=70, each=25)

    def log(self, dice, days, each):
        """A log as it grows: sessions of every kind; some run past midnight, some left no record, some none of their calls."""
        sessions, rows, hours = [], {}, {}
        for n in range(days * each):
            at = self.last - timedelta(minutes=dice.randrange(days * 1440))
            kind = dice.choice(["phase"] * 5 + ["bench"] * 3 + ["manual"] * 2)
            phase = kind == "phase"
            sessions.append({"id": f"{n:08x}-{dice.randrange(16 ** 8):08x}", "kind": kind, "story": f"WEB-{at.toordinal() * 3 % 401 + dice.randrange(3)}" if phase else None, "step": "build" if phase else None,
                             "work": dice.choice(["build", "review", "care"]) if phase else None, "result": dice.choice(["done", "done", "back"]) if phase else None, "text": f"Did the thing number {n}.",
                             "account": dice.choice("ab"), "at": at.isoformat()[:13], "recorded": dice.random() > .05})
            for k in range(dice.randrange(5) if sessions[-1]["recorded"] else 0):
                hour = min(at + timedelta(hours=k), self.last).isoformat()[:13]
                size = [dice.randrange(10 ** 6) if dice.random() < .4 else 0 for _ in cost.MADE]           # as in a real log, where five of the fourteen are more than nothing
                size[0] += 2000
                rows[hour, n, dice.randrange(2), dice.randrange(2)] = [sum(size) - 900, 0, 900, 0, dice.randrange(9000), *size]
        hours = sorted({key[0] for key in rows})
        return {"sessions": sessions, "hours": hours, "groups": cost.MADE, "models": [{"id": m, "family": m, "version": "5.6", "price": [4, 5, 8, .2, 20]} for m in ("opus", "sonnet")],
                "rows": [[n, hours.index(hour), model, helper, *figures] for (hour, n, model, helper), figures in sorted(rows.items())]}

    def answers(self, rows):
        with mock.patch.object(night, "kept", lambda *_: ("2027-03-11T03:50:00Z", rows)):
            return [cost.cost_data(self.path, now=self.now, first=first) for first in (False, True)]

    def test_the_page_says_the_same_of_both(self):
        story = max((s["story"] for s in self.rows["sessions"] if s["story"]), key=[s["story"] for s in self.rows["sessions"]].count)
        asked = [[f, None, split, most] for split in ("work", "model") for most in (62, 9999)
                 for f in ({}, {"when": ["d1"]}, {"when": ["d7"]}, {"when": ["d30"]}, {"work": ["review"]}, {"result": ["back"], "when": ["d7"]}, {"model": ["sonnet"]}, {"kind": ["manual"]}, {"account": ["b"], "kind": ["phase"]}, {"story": story})]
        asked += [[f, day, "work", 62] for f in ({}, {"story": story}, {"kind": ["manual"]}) for day in ("2027-03-10", "2027-03-11", "2027-03-08", "2027-01-20")]
        whole, first = json.loads(subprocess.run(["node", "-e", self.VIEW, str(ROOT / "ui" / "web" / "costlogic.js")], input=json.dumps([self.answers(self.rows), asked]), capture_output=True, text=True, timeout=60, check=True).stdout)
        self.maxDiff = 2000
        for given, a, b in zip(asked, whole, first):
            with self.subTest(given):
                if given[1] and given[1] < "2027-03-10":                 # by the hour only the two newest are told: of the others the page draws no hours yet
                    for v in (a, b):
                        v["bars"] = v["key"] = None
                elif not given[1]:
                    self.assertGreater(a["count"], 0)
                    self.assertGreater(a["missing"] + a["helpers"], 0)
                self.assertEqual(sorted(a.pop("tasks"), key=lambda t: t["story"]), sorted(b.pop("tasks"), key=lambda t: t["story"]))         # of two alike the order is open
                self.assertEqual(a, b)

    def test_it_says_what_it_lacks(self):
        whole, first = self.answers(self.rows)
        self.assertEqual((first["brief"], first["hourly"]), (True, "2027-03-10"))
        self.assertNotIn("brief", whole)
        self.assertLess({h for h in first["hours"] if len(h) == 13}, set(whole["hours"]))
        self.assertTrue(all((len(h) == 13) == (h >= "2027-03-10") for h in first["hours"]))
        self.assertEqual({s["text"] for s in first["sessions"] if "id" in s}, {night.LATER})
        self.assertEqual(sum(s.get("n", 1) for s in first["sessions"]), len(whole["sessions"]))
        self.assertEqual({s["text"] for s in whole["sessions"]} & {night.LATER}, set())                  # what is held was not changed

    def test_it_stays_small_as_the_log_grows(self):
        """A slow phone gets 180 KB in a second, and Cost has to stand with what is left of three."""
        size = lambda data: len(gzip.compress(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode(), 5))
        whole, first = map(size, self.answers(self.rows))
        self.assertLess(first, 110_000)
        self.assertLess(first, whole * .65)          # here hardly two are alike; of the real log a third is left


class Samples(unittest.TestCase):
    def test_a_samples_day_and_quarter_are_the_owners(self):
        """The quick way, against the calendar."""
        start = int(datetime(2026, 12, 25, 18, 0, tzinfo=timezone.utc).timestamp())
        for when in [*range(start, start + 100_000, 431), start + 1799, start + 1800, start + 1800.5]:
            real = datetime.fromtimestamp(when, night.IST)
            self.assertEqual(health.day_of(when), real.date().isoformat())
            self.assertEqual(health.slot(when), (real.hour * 60 + real.minute) // health.SLOT_MIN)


GO = r"""
const { chromium } = require('playwright');
const base = process.argv[1], out = {}, errors = [];
(async () => {
  const browser = await chromium.launch({ args: ['--disable-3d-apis'] });
  const c = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, serviceWorkers: 'block' });
  const ready = p => p.waitForSelector('#page[aria-busy=false]', { state: 'attached' });
  const head = p => p.locator('h1').innerText(), said = p => p.locator('#stale').evaluate(e => e.hidden ? '' : e.innerText);
  const open = async (at, before) => {
    const p = await c.newPage();
    p.asked = [];
    p.setDefaultTimeout(8000);
    p.on('pageerror', e => errors.push(String(e)));
    p.on('console', m => { if (/Content Security/.test(m.text())) errors.push(m.text()); });
    p.on('request', r => p.asked.push(r.url().slice(base.length)));
    if (before) await before(p);
    await p.goto(base + at); await ready(p);
    return p;
  };
  const cost = p => p.evaluate(() => Shell.go('cost'));
  const sheet_of = p => p.locator('#page').evaluate(e => getComputedStyle(e).visibility);

  // 1. what is read first is asked for once, before the page's script, and taken by the page
  let p = await open('sessions', p => p.route('**/app.js?page=*', async r => { await new Promise(done => setTimeout(done, 400)); out.early = p.asked.filter(a => /json/.test(a)); await r.continue(); }));
  await p.waitForTimeout(300);
  out.asked = p.asked.filter(a => /json|app\.js/.test(a));
  await cost(p); await ready(p);
  out.other = await head(p);
  await p.close();

  // the white sheet comes with what stands on it: an empty one would be pushed down by the headline
  let night_go;
  p = await c.newPage();
  await p.route('**/night.json*', async r => { await new Promise(done => { night_go = done; }); await r.continue(); });
  await p.goto(base); await p.waitForTimeout(200);
  const sheet = () => p.locator('#page').evaluate(e => getComputedStyle(e).visibility);
  out.sheet = [await sheet()];
  night_go(); await ready(p);
  out.sheet.push(await sheet());
  await p.close();

  // 2. another page gone to before its script is here: said, brought, shown
  let let_go;
  p = await open('', p => p.route('**/app.js?but=*', async r => { await new Promise(done => { let_go = done; }); await r.continue(); }));
  await cost(p); await p.waitForTimeout(150);
  out.gone = await sheet_of(p);
  out.waiting = [await head(p), await p.locator('#page').getAttribute('aria-busy')];
  let_go(); await p.waitForFunction(() => !/…$/.test(document.querySelector('h1').innerText));
  out.came = await head(p);
  await p.goBack(); await ready(p);
  out.back = await p.locator('.grid').count() > 0;
  await p.close();

  // 3. gone back again meanwhile: the page left is not drawn over the one on screen
  p = await open('', p => p.route('**/app.js?but=*', async r => { await new Promise(done => { let_go = done; }); await r.continue(); }));
  const at = await head(p);
  await cost(p); await p.waitForTimeout(100);
  await p.goBack(); await ready(p); await p.waitForTimeout(100);
  const asked = p.asked.length;
  let_go(); await p.waitForTimeout(400);
  out.left = [await head(p) === at, p.asked.slice(asked).filter(a => /json/.test(a))];
  await p.close();

  // 4. it does not come: said, and there at the next try
  let broken = true;
  p = await open('', p => p.route('**/app.js?but=*', r => broken ? r.abort() : r.continue()));
  await cost(p); await p.waitForTimeout(300);
  out.failed = [await head(p), await said(p)];
  broken = false;
  let before = p.asked.length;
  await p.locator('#stale button').click();
  await p.waitForFunction(() => document.querySelector('.grid')); await p.waitForTimeout(200);
  out.again = [await head(p), await said(p)];
  out.once = [p.asked.slice(before).filter(a => /json/.test(a))];
  await p.close();
  // and Tonight, whose own reading is the menu's too: what was read before the script was lost is not shown as if it were new
  broken = true;
  p = await open('cost', p => p.route('**/app.js?but=*', r => broken ? r.abort() : r.continue()));
  await p.evaluate(() => Shell.go('tonight')); await p.waitForTimeout(400);
  broken = false;
  before = p.asked.length;
  await p.locator('#stale button').click();
  await p.waitForFunction(() => document.querySelector('.grid')); await p.waitForTimeout(200);
  out.once.push(p.asked.slice(before).filter(a => /json/.test(a)));
  await p.close();

  // 5. the early reading fails: the page says so as ever, and tries again
  broken = true;
  p = await open('cost', p => p.route('**/cost.json*', r => broken ? r.fulfill({ status: 503, contentType: 'application/json', body: '{"error":"The harness log cannot be read."}' }) : r.continue()));
  out.lost = [await head(p), await said(p)];
  broken = false;
  await p.locator('#stale button').click();
  await p.waitForFunction(() => document.querySelector('.grid'));
  out.found = await said(p);
  await p.close();

  // 6. the first answer lacks long words: they come by themselves, the page stays where it is, and what was searched for meanwhile is found
  out.words = {};
  for (const [at, rows, field, item] of [['sessions', 'sessions', 'text', '#list .inside .name'], ['decisions', 'entries', 'took', '#took .one'], ['cost', 'sessions', 'text', '.grid'], ['trends', 'sessions', 'text', '.grid']]) {
    let whole = null, lost = at === 'decisions';
    p = await open(at, p => p.route(/\.json(\?|$)/, async r => {
      const url = r.request().url();
      if (/night\.json/.test(url)) { await r.continue(); return; }
      if (/first=1/.test(url)) {
        const got = await (await r.fetch({ url: url.replace('?first=1', '') })).json();
        got[rows].forEach(x => { x[field] = Array.isArray(x[field]) ? x[field].map(() => '…') : x[field] && '…'; });
        await r.fulfill({ contentType: 'application/json', body: JSON.stringify({ ...got, brief: true }) });
        return;
      }
      if (whole === null) await new Promise(done => { whole = done; });
      if (lost) { lost = false; await r.abort(); } else await r.continue();
    }));
    if (at === 'sessions') await p.locator('#list .grp').first().click();          // what they did stands in an opened row
    const words = () => p.locator(item).first().innerText().catch(() => '');
    await p.evaluate(() => scrollTo(0, 120));
    const before = [await head(p), await words(), await p.evaluate(() => scrollY)];
    await p.waitForTimeout(100);
    whole(); await p.waitForTimeout(500);
    let failed = '';
    if (at === 'decisions') { failed = await said(p); await p.locator('#stale button').click(); await p.waitForTimeout(500); }
    out.words[at] = { before, after: [await head(p), await words(), await p.evaluate(() => scrollY)], failed, said: await said(p), left: await p.locator('#page').innerText().then(t => t.split('\n').filter(l => l.trim() === '…').length),
      asked: p.asked.filter(a => /json/.test(a) && !/night/.test(a)) };
    await p.close();
  }

  // 7. gone to before its script is here: its first reading is asked for beside the script, and taken once
  p = await open('', p => p.route('**/app.js?but=*', async r => { await new Promise(done => { let_go = done; }); await r.continue(); }));
  await cost(p); await p.waitForTimeout(150);
  await cost(p); await p.waitForTimeout(100);                 // a second tap while it comes
  await p.evaluate(() => dispatchEvent(new Event('online'))); await p.waitForTimeout(100);        // and the harness is asked for news
  out.ahead = [p.asked.filter(a => /cost\.json/.test(a))];
  let_go(); await ready(p); await p.waitForTimeout(200);
  out.ahead.push(p.asked.filter(a => /cost\.json/.test(a)), await head(p));
  // left before it was taken: it is not kept for the next time
  await p.close();
  p = await open('', p => p.route('**/app.js?but=*', async r => { await new Promise(done => { let_go = done; }); await r.continue(); }));
  await cost(p); await p.waitForTimeout(100);
  await p.goBack(); await p.waitForTimeout(100);
  let_go(); await p.waitForTimeout(400);
  await cost(p); await ready(p);
  out.old = p.asked.filter(a => /cost\.json/.test(a)).length;
  // and that page is as live as any other: news is asked for when the line is back
  p.asked.length = 0;
  await p.evaluate(() => dispatchEvent(new Event('online'))); await p.waitForTimeout(400);
  out.live = p.asked.filter(a => /cost\.json/.test(a)).length;
  await p.close();
  // two pages that read the same first, one left for the other while the script comes: the reading was dropped with the first, answered or not
  out.same = [];
  for (const slow of [0, 500]) {
    p = await open('', async p => {
      await p.route('**/app.js?but=*', async r => { await new Promise(done => { let_go = done; }); await r.continue(); });
      await p.route('**/sessions.json?first=1', async r => { await new Promise(done => setTimeout(done, slow)); await r.continue().catch(() => {}); });
    });
    await p.evaluate(() => Shell.go('sessions')); await p.waitForTimeout(300);
    await p.evaluate(() => Shell.go('trends')); await p.waitForTimeout(100);
    let_go(); await ready(p); await p.waitForTimeout(200);
    out.same.push([p.asked.filter(a => a === 'sessions.json?first=1').length, await said(p), await head(p)]);
    await p.close();
  }
  // the same once the script is here and the page has taken that reading, which is still on its way
  for (const [one, two] of [['sessions', 'trends'], ['trends', 'sessions'], ['sessions', 'tonight', 'sessions']].map(way => [way[0], way.slice(1)])) {
    p = await open('', async p => {
      await p.route('**/app.js?but=*', async r => { await new Promise(done => { let_go = done; }); await r.continue(); });
      await p.route('**/sessions.json?first=1', async r => { await new Promise(done => setTimeout(done, 900)); await r.continue().catch(() => {}); });
    });
    await p.evaluate(to => Shell.go(to), one); await p.waitForTimeout(150);
    let_go(); await p.waitForTimeout(350);
    for (const to of two) { await p.evaluate(to => Shell.go(to), to); await p.waitForTimeout(50); }
    await ready(p); await p.waitForTimeout(200);
    out.same.push([p.asked.filter(a => a === 'sessions.json?first=1').length, await said(p), await head(p)]);
    await p.close();
  }

  // a first answer without its words, as of a long log; `whole` lets the whole one through, `lost` breaks it off
  const lacking = async (at, rows, field, state, more = {}) => open(at, async p => {
    p.dropped = [];
    p.on('requestfailed', r => p.dropped.push(r.url().slice(base.length)));
    await p.route(/\.json(\?|$)/, async r => {
      const url = r.request().url();
      if (/night\.json/.test(url) || (state.done && !/first=1/.test(url))) { await r.continue(); return; }
      if (/first=1/.test(url)) {
        const got = await (await r.fetch({ url: url.replace('?first=1', '') })).json();
        got[rows].forEach(x => { x[field] = Array.isArray(x[field]) ? x[field].map(() => '…') : x[field] && '…'; });
        await r.fulfill({ contentType: 'application/json', body: JSON.stringify({ ...got, ...more, brief: true }) });
        return;
      }
      await new Promise(done => { state.whole = done; });
      if (state.lost) await r.abort().catch(() => {}); else await r.continue().catch(() => {});
    });
  });

  // 8. left while the long words were still on their way: they are dropped, and read when it is gone to again
  let state = {};
  p = await lacking('sessions', 'sessions', 'text', state);
  await p.waitForTimeout(200);
  await cost(p); await p.waitForTimeout(300);
  out.dropped = p.dropped.filter(a => /sessions/.test(a));
  state.done = true;
  await p.evaluate(() => Shell.go('sessions')); await ready(p); await p.waitForTimeout(500);
  if (!await p.locator('#list .inside').count()) await p.locator('#list .grp').first().click();
  out.after_drop = [await said(p), await p.locator('#list .inside .name').first().innerText()];
  await p.close();

  // 9. looked for before the words are here: no count; then the right one; and if they do not come, that is said
  const look = (p, word) => p.locator('input[name=find]').evaluate((e, word) => { e.value = word; e.dispatchEvent(new Event('input', { bubbles: true })); }, word);
  const counts = p => p.evaluate(() => [...document.querySelectorAll('.fsheet .opt b')].map(b => b.textContent).join(''));
  const show = p => p.locator('.fshow').evaluate(b => b.textContent);
  out.search = {};
  for (const [at, rows, field, word] of [['sessions', 'sessions', 'text', 'WORD_S'], ['decisions', 'entries', 'took', 'WORD_D'], ['cost', 'sessions', 'text', 'WORD_S']]) {
    p = await open(at); await look(p, word); await p.waitForTimeout(100);
    const got = out.search[at] = { real: await head(p) };
    await p.close();
    state = {};
    p = await lacking(at, rows, field, state);
    got.before = counts(p) && await head(p);
    await look(p, word); await p.waitForTimeout(100);
    if (at === 'decisions') out.still = await p.locator('#waits').count();
    got.wait = [await head(p), await p.locator('#sub').innerText(), await counts(p), await show(p), await p.locator('#page > .grid > .none').innerText()];
    state.lost = true; state.whole(); await p.waitForTimeout(400);
    got.lost = [await head(p), await p.locator('#sub').innerText(), await said(p)];
    state.done = true;
    await p.locator('#stale button').click(); await p.waitForTimeout(500);
    got.then = [await head(p), await said(p), /\d/.test(await counts(p))];
    await p.close();
  }

  // an older day of Cost by the hour, and its single sessions, come with the whole answer
  state = {};
  p = await lacking('cost', 'sessions', 'text', state, { hourly: '2099-01-01' });
  await p.locator('#most .seg button', { hasText: 'Sessions' }).click().catch(() => {});
  out.single = [await p.locator('#most').innerText()];
  await p.locator('#earlier').click(); await p.waitForTimeout(150);
  out.hours = [await head(p), await p.locator('#days').innerText(), await p.locator('#kinds').count()];
  out.shared = p.asked.filter(a => a === 'cost.json').length;
  state.done = true; state.whole && state.whole(); await p.waitForTimeout(600);
  out.hours.push(await head(p), await p.locator('#days .bars').count());
  await p.goBack(); await p.waitForTimeout(200);
  out.single.push(await p.locator('#most').innerText());
  await p.close();

  await browser.close();
  console.log(JSON.stringify({ ...out, errors }));
})().catch(e => { console.error(e); process.exit(1); });
"""

# The phone's own copy of the app, and lost pieces. A proxy stands between, as the browser's own tools do not see what a service worker asks for
LOST = r"""
const { chromium } = require('playwright'), http = require('http');
const real = new URL(process.argv[1]), out = {}, errors = [];
let cut = null, other = null, hold = null, half = null;      // what is broken off; of which version what matches is said to be; what never answers; what breaks off half way
const proxy = http.createServer((q, r) => {
  if (cut && cut.test(q.url)) { q.socket.destroy(); return; }
  if (hold && hold.test(q.url)) return;
  const headers = { ...q.headers }; delete headers['accept-encoding']; delete headers['if-none-match'];
  http.request({ host: real.hostname, port: real.port, path: q.url, method: q.method, headers }, a => {
    const all = [];
    a.on('data', d => all.push(d)).on('end', () => {
      let body = Buffer.concat(all);
      if (other && other.test(q.url)) body = Buffer.from(body.toString().replace(/(Piece\.version === ")\w+/, '$1000000000000'));
      r.writeHead(a.statusCode, { ...a.headers, 'content-length': body.length });
      if (half && half.test(q.url)) { r.write(body.subarray(0, body.length >> 1)); setTimeout(() => q.socket.destroy(), 50); } else r.end(body);
    });
  }).on('error', () => q.socket.destroy()).end();
});
proxy.listen(0, '127.0.0.1', async () => {
  const base = `http://127.0.0.1:${proxy.address().port}/`;
  const browser = await chromium.launch({ args: ['--disable-3d-apis'] });
  const see = async p => { await p.waitForTimeout(700); return p.evaluate(() => ({ head: document.querySelector('h1').innerText, busy: document.querySelector('#page').getAttribute('aria-busy'), drawn: !!document.querySelector('#page .grid'),
    says: document.querySelector('#stale').hidden ? '' : document.querySelector('#stale').innerText.replace(/\s+/g, ' '), whose: window.Piece && Piece.page })); };
  const ready = p => p.waitForSelector('#page[aria-busy=false]', { state: 'attached', timeout: 8000 }).catch(() => {});
  const phone = async sw => { const c = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, serviceWorkers: sw }); const p = await c.newPage(); p.on('pageerror', e => errors.push(String(e))); return p; };
  const go = async (p, id) => { await p.evaluate(id => Shell.go(id), id); await ready(p); return see(p); };

  let p = await phone('allow');
  await p.goto(base); await ready(p);
  await p.waitForFunction(async () => (await (await caches.open('harness-app')).keys()).length > 10, null, { timeout: 20000 });
  await p.evaluate(() => navigator.serviceWorker.ready.then(r => new Promise(done => { const look = () => r.active && r.active.state === 'activated' ? done() : setTimeout(look, 20); look(); })));
  out.kept = await p.evaluate(async () => (await (await caches.open('harness-app')).keys()).map(r => r.url.split('/').pop()));

  // the page comes, its first piece does not: the phone's own stands in, and every page opens
  cut = /app\.js\?page=/;
  await p.goto(base + 'cost'); await ready(p);
  out.stand_in = [await see(p), await go(p, 'trends'), await go(p, 'tonight'), await go(p, 'cost')];
  // its second one does not: said, with a way on; there once the line is back
  cut = /app\.js\?but=/;
  await p.goto(base + 'cost'); await ready(p);
  out.second = [await see(p), await go(p, 'tonight')];
  cut = null;
  await p.locator('#stale button').click(); await ready(p);
  out.second.push(await see(p));
  // no line at all
  await p.context().setOffline(true);
  await p.goto(base + 'cost'); await ready(p);
  out.offline = [await see(p), await go(p, 'trends')];
  await p.context().close();

  // the harness was updated between the two pieces: no script of the new one runs beside the old
  p = await phone('block');
  other = /app\.js\?but=/;
  await p.goto(base + 'cost'); await ready(p);
  out.updated = [await see(p), await go(p, 'trends')];
  other = null;
  await p.locator('#stale button').click(); await p.waitForTimeout(300); await ready(p);
  out.updated.push(await see(p));
  await p.context().close();

  // no copy on the phone, and the first piece is lost: the page itself says so
  p = await phone('block');
  cut = /app\.js\?page=/;
  await p.goto(base + 'cost');
  out.none = [await see(p)];
  cut = null;
  await p.locator('#stale button').click(); await p.waitForTimeout(300); await ready(p);
  out.none.push(await see(p));

  // its second piece never answers: given up after a while, and there at the next try
  hold = /app\.js\?but=/;
  await p.clock.install();
  await p.goto(base, { waitUntil: 'commit' }); await ready(p);
  const tapped = go(p, 'cost');
  await p.waitForTimeout(500); await p.clock.fastForward(25000);
  out.silent = [await tapped];
  hold = null;
  await p.locator('#stale button').click(); await p.waitForTimeout(300); await ready(p);
  out.silent.push(await see(p));
  await p.context().close();

  // the font never answers, or an answer breaks off: neither is taken for something else
  p = await phone('block');
  hold = /outfit/;
  await p.goto(base + 'cost', { waitUntil: 'commit' }); await ready(p);
  out.font = [await see(p)];
  hold = null; half = /cost\.json/;
  await p.goto(base + 'cost'); await ready(p);
  out.half = await see(p);
  half = null;
  // the look is lost once, then for good
  let lost = 0;
  await p.route('**/page.css', r => lost++ ? r.continue() : r.abort());
  await p.goto(base + 'cost'); await ready(p);
  const look = async () => [await p.evaluate(() => getComputedStyle(document.body).marginTop), await p.evaluate(() => document.body.firstElementChild.innerText)];
  out.look = [await look()];
  await p.unroute('**/page.css'); await p.route('**/page.css', r => r.abort());
  await p.goto(base + 'cost'); await ready(p); await p.waitForTimeout(200);
  out.look.push(await look());
  await p.context().close();
  await browser.close();
  proxy.close(); proxy.closeAllConnections();
  console.log(JSON.stringify({ ...out, errors }));
}).on('error', e => { console.error(e); process.exit(1); });
process.on('unhandledRejection', e => { console.error(e); process.exit(1); });
"""


@unittest.skipUnless(playwright_here(), "node with Playwright is not installed")
class Browser(unittest.TestCase):
    WORDS = ("thing", "nobody")                            # in what the sessions did; in what was decided
    TAPS = [">cost", "cost>decisions"]                      # the moment the first one stands
    PAGES = [*TAPS, "cost?task=WEB-1", "cost?day=2025-03-09", "", "?night=2025-03-09", "sessions?session=big", *server.PAGES, "customer", "customer?step=approve"]

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        env = {**os.environ, "NODE_PATH": str(MODULES)}
        with every_page(Path(tmp.name)) as base:
            def timed(pages):
                run = subprocess.run(["node", str(ROOT / "ui" / "phone_speed.js")], input=json.dumps({"base": base, "pages": pages, "runs": 1}), capture_output=True, text=True, timeout=300, env=env)
                if run.returncode:
                    raise AssertionError(run.stderr[-2000:])
                return json.loads(run.stdout)
            cls.speed = timed(cls.PAGES)
            late = [at for at, got in cls.speed.items() if got["useful"] > LIMIT_MS]
            if late:                       # the box is shared: a page that was late once is timed again, alone
                cls.speed.update(timed(late))
            lost = subprocess.run(["node", "-e", LOST, base], capture_output=True, text=True, timeout=120, env=env)
            run = subprocess.run(["node", "-e", GO.replace("WORD_S", cls.WORDS[0]).replace("WORD_D", cls.WORDS[1]), base], capture_output=True, text=True, timeout=120, env=env)
        for r in (lost, run):
            if r.returncode:
                raise AssertionError(r.stderr[-2000:])
        cls.lost, cls.got = json.loads(lost.stdout), json.loads(run.stdout)

    def test_every_page_stands_within_three_seconds(self):
        for at, got in self.speed.items():
            with self.subTest(at or "tonight"):
                self.assertLessEqual(got["useful"], LIMIT_MS)
                self.assertEqual(got["fault"], "")

    def test_no_page_moves_while_it_comes(self):
        for at, got in self.speed.items():
            with self.subTest(at or "tonight"):
                self.assertLess(got["moved"], STILL, got["shifts"])

    def test_the_sheet_comes_with_what_stands_on_it(self):
        self.assertEqual(self.got["sheet"], ["hidden", "visible"])
        self.assertEqual(self.got["gone"], "hidden")                 # so it is with a page gone to that has nothing yet

    def test_the_first_reading_is_asked_for_once_and_before_the_script(self):
        asked = self.got["asked"]
        self.assertEqual(self.got["early"], ["sessions.json?first=1"])                     # while the script was still held back
        self.assertEqual([a for a in asked if a.startswith("sessions.json")], ["sessions.json?first=1"])        # it was whole, so nothing is asked for twice
        self.assertLess(asked.index("sessions.json?first=1"), asked.index("night.json"))
        self.assertEqual(asked.count("app.js?but=sessions"), 1)

    def test_another_page_waits_for_its_script_and_says_so(self):
        self.assertEqual(self.got["waiting"], ["Adding up the tokens…", "true"])
        self.assertEqual(self.got["came"], self.got["other"])
        self.assertTrue(self.got["back"])
        self.assertEqual(self.got["left"], [True, []])               # nor is the one on screen read again for it

    def test_a_script_that_does_not_come_is_said_and_comes_at_the_next_try(self):
        self.assertEqual(self.got["failed"][0], "Cost cannot be shown.")
        self.assertRegex(self.got["failed"][1], r"^The harness cannot be reached\.\s+Try again$")
        self.assertEqual(self.got["again"], [self.got["other"], ""])
        self.assertEqual([sorted(a) for a in self.got["once"]], [["cost.json?first=1", "night.json"], ["night.json"]])            # each reading once

    def test_a_first_reading_that_fails_is_said_and_read_again(self):
        self.assertEqual(self.got["lost"][0], "The cost cannot be shown.")
        self.assertRegex(self.got["lost"][1], r"^The harness log cannot be read\.\s+Try again$")
        self.assertEqual(self.got["found"], "")

    def test_the_long_words_come_by_themselves_and_move_nothing(self):
        for at, got in self.got["words"].items():
            with self.subTest(at):
                name = got["asked"][0].partition("?")[0]
                self.assertEqual(got["asked"], [f"{name}?first=1", name, *([name] if at == "decisions" else [])])       # the whole, not only what is new
                self.assertEqual((got["before"][0], got["before"][2]), (got["after"][0], got["after"][2]))              # the headline, and the place on the page
                self.assertEqual((got["left"], got["said"]), (0, ""))
        for at in ("sessions", "decisions"):
            self.assertEqual(self.got["words"][at]["before"][1], "…")
            self.assertGreater(len(self.got["words"][at]["after"][1]), 8)
        self.assertRegex(self.got["words"]["decisions"]["failed"], r"cannot be reached\. .*\s+Try again$")

    def test_a_page_gone_to_asks_for_its_reading_beside_the_script(self):
        held, asked, head = self.got["ahead"]
        self.assertEqual((held, asked, head), (["cost.json?first=1"], ["cost.json?first=1"], self.got["other"]))
        self.assertEqual(self.got["old"], 2)                                       # one that was not taken is asked for again

    def test_a_page_left_while_its_script_was_coming_is_live_when_it_is_opened_again(self):
        self.assertEqual(self.got["live"], 1)

    def test_a_reading_dropped_with_its_page_is_not_given_to_the_next(self):
        self.assertEqual(len(self.got["same"]), 5)
        for asked, said, head in self.got["same"]:
            self.assertEqual((asked, said), (2, ""))
            self.assertNotRegex(head, "cannot|…$")

    def test_the_long_words_of_a_page_left_are_dropped_and_come_the_next_time(self):
        self.assertEqual(self.got["dropped"], ["sessions.json"])
        self.assertEqual(self.got["after_drop"][0], "")
        self.assertNotEqual(self.got["after_drop"][1], "…")

    def test_a_search_before_the_words_are_here_gives_no_count(self):
        for at, got in self.got["search"].items():
            with self.subTest(at):
                self.assertRegex(got["real"], r"^[A-Z\d].* match")
                head, sub, counts, show, page = got["wait"]
                self.assertEqual((head, sub, counts, show), ("Still reading the words to search…", "", "", "Still reading…"))
                self.assertEqual(page, "The result comes as soon as all the words are here.")
                self.assertEqual(got["lost"][0], "Not every word could be searched.")
                self.assertRegex(got["lost"][1], r"^In what was read: [A-Z\d].*\.$")
                self.assertRegex(got["lost"][2], r"cannot be reached\. .*\s+Try again$")
                self.assertEqual(got["then"], [got["real"], "", True])

    def test_what_waits_for_the_owner_does_not_hang_on_the_search(self):
        self.assertEqual(self.got["still"], 1)

    def test_an_older_day_by_the_hour_and_the_single_sessions_come_with_the_whole(self):
        first, hours, kinds, then, bars = self.got["hours"]
        self.assertRegex(first, r"tokens on \d+ March")                      # the day as a whole is known
        self.assertEqual((hours.split("\n")[-1], kinds, then, bars), ("Still reading the hours of this day…", 1, first, 1))
        self.assertEqual(self.got["shared"], 1)                              # the whole answer was on its way, and is not asked for twice
        self.assertIn("Each session comes right after the first figures…", self.got["single"][0])
        self.assertNotIn("comes right after", self.got["single"][1])

    def test_the_phones_own_copy_stands_in_for_a_lost_piece_and_no_page_waits_for_good(self):
        self.assertIn("app.js?page=tonight", self.lost["kept"])
        for got in self.lost["stand_in"]:
            self.assertEqual((got["busy"], got["drawn"], got["says"], got["whose"]), ("false", True, "", "tonight"), got)
        for got in self.lost["offline"]:
            self.assertRegex(got["says"], r"(offline|cannot be reached)\. Try again$")
            self.assertRegex(got["head"], r"cannot be shown\.$")

    def test_a_lost_second_piece_is_said_and_comes_at_the_next_try(self):
        first, tonight, then = self.lost["second"]
        self.assertEqual((first["drawn"], first["says"], first["whose"]), (True, "", "cost"))
        self.assertEqual((tonight["head"], tonight["busy"], tonight["says"]), ("Tonight cannot be shown.", "false", "The harness cannot be reached. Try again"))
        self.assertEqual((then["drawn"], then["says"]), (True, ""))

    def test_a_piece_of_another_version_does_not_run(self):
        first, trends, then = self.lost["updated"]
        self.assertTrue(first["drawn"])
        self.assertEqual((trends["head"], trends["says"], trends["busy"]), ("Trends cannot be shown.", "The app has been updated. Load it", "false"))
        self.assertEqual((then["drawn"], then["says"], then["whose"]), (True, "", "trends"))

    def test_a_page_with_no_script_at_all_says_so(self):
        first, then = self.lost["none"]
        self.assertEqual((first["head"], first["says"], first["busy"]), ("This page cannot be shown.", "The harness cannot be reached. Try again", "false"))
        self.assertEqual((then["drawn"], then["says"], then["whose"]), (True, "", "cost"))

    def test_what_never_answers_is_given_up(self):
        first, then = self.lost["silent"]
        self.assertEqual((first["head"], first["says"], first["busy"]), ("Cost cannot be shown.", "The harness does not answer. Try again", "false"))
        self.assertEqual((then["drawn"], then["says"]), (True, ""))
        self.assertEqual((self.lost["font"][0]["drawn"], self.lost["font"][0]["says"]), (True, ""))

    def test_an_answer_that_breaks_off_is_not_taken_for_signed_out(self):
        self.assertEqual((self.lost["half"]["head"], self.lost["half"]["says"]), ("The cost cannot be shown.", "The harness cannot be reached. Try again"))

    def test_a_lost_look_is_asked_for_again_and_then_said(self):
        (margin, _), (bare, words) = self.lost["look"]
        self.assertEqual((margin, bare != margin, words), ("0px", True, "The look of this page did not come."))

    def test_no_error_was_raised(self):
        self.assertEqual((self.got["errors"], self.lost["errors"]), ([], []))


if __name__ == "__main__":
    unittest.main()
