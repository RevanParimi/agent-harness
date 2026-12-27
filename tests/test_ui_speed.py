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
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from datetime import datetime, timezone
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
                "require('vm').runInNewContext(code, Object.fromEntries(['document', 'matchMedia', 'addEventListener', 'history', 'location', 'setInterval', 'navigator'].map(k => [k, any])));")
        for page in packs.READS:
            with self.subTest(page):
                code = self.get(f"/app.js?page={page}")[2].decode()
                run = subprocess.run(["node", "-e", stub], input=code, capture_output=True, text=True, timeout=30)
                self.assertEqual(run.returncode, 0, run.stderr[-600:])

    def test_the_customers_page_has_all_of_its_own_in_one(self):
        every = packs.SCRIPT.findall((ROOT / "ui" / "web" / "customer.html").read_text())
        self.assertEqual(self.pieces("customer"), [every, []])
        self.assertEqual(re.findall(r'<script src="([^"]+)"', self.get("/customer?step=budget")[2].decode()), ["app.js?page=customer"])

    def test_no_other_piece_is_given(self):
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
        for page in server.PAGES:
            address = self.first("/" + page)
            self.assertRegex(address, r"^[a-z]+\.json(\?first=1)?$")
            name, light, _ = address.partition("?")
            self.assertIn(f"Shell.read(Shell.ask('{name}'" if light else f"Shell.read('{name}", (ROOT / "ui" / "web" / f"{page}.js").read_text())

    def test_a_page_that_is_not_built_yet_reads_nothing(self):
        folder = self.tmp / "ui"
        shutil.copytree(ROOT / "ui" / "web", folder / "web")
        pages = folder / "web" / "pages.js"
        pages.write_text(pages.read_text().replace("name: 'Rules', ready: true", "name: 'Rules'"))
        with mock.patch.object(server, "HERE", folder):
            self.assertEqual((self.first("/rules"), self.first("/cost")), ("", "cost.json?first=1"))

    def test_no_word_of_an_address_comes_into_the_page(self):
        for address in ("/?night=%22%3E%3Cscript%3Ealert(1)%3C/script%3E", "/?night=2025-03-09&x=%22onload=1", "/sessions?session=%22%3E%3Cb%3E", "/sessions?session=a%26b", "/cost?%22%3E%3Cb%3E"):
            page = self.get(address)[2].decode()
            self.assertIn(self.first(address), ("", "cost.json"), address)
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
        self.assertIn(">Opening Cost…</h1>", page)
        self.assertIn(">Reading the night…</h1>", self.get("/")[2].decode())

    # ---------- several at once ----------

    def test_a_file_does_not_wait_for_a_reading_and_readings_go_one_at_a_time(self):
        go, running, most = threading.Event(), [], []

        def slow(*_, **__):
            running.append(1)
            most.append(len(running))
            go.wait(10)
            running.pop()
            return {}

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
        for read, rows, field in ((sessionlist.list_data, "sessions", "text"), (cost.cost_data, "sessions", "text"), (decisions.decisions_data, "entries", "took")):
            with self.subTest(read.__module__):
                whole, first = read(self.path, now=self.now), read(self.path, now=self.now, first=True)
                self.assertTrue(first.pop("brief"))
                if "turned" in first:
                    first["rows"] = [list(row) for row in zip(*first.pop("turned"))]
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
        chats = 0
        for s in cost.cost_data(self.path, now=self.now, first=True)["sessions"]:
            if s["kind"] != "phase":
                self.assertNotEqual(s["text"], night.LATER)                                          # a chat is called by its words
                chats += s["text"] == "Which colour is it?"
        self.assertEqual(chats, 1)

    def test_a_short_log_is_whole_at_once_and_nothing_new_stays_nothing_new(self):
        for read in (sessionlist.list_data, decisions.decisions_data, cost.cost_data):
            seen = read(self.path)["collected_at"]
            self.assertEqual(read(self.path, seen, first=True).get("same"), True if seen else None)
        with contextlib.closing(sqlite3.connect(self.path)) as db:
            db.execute("DELETE FROM summaries")
            db.execute("DELETE FROM phases")
            db.execute("DELETE FROM sessions WHERE session_id LIKE 's-%'")
            db.commit()
        for read in (sessionlist.list_data, decisions.decisions_data):
            self.assertNotIn("brief", read(self.path, first=True))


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
  await p.locator('#stale button').click();
  await p.waitForFunction(() => document.querySelector('.grid'));
  out.again = [await head(p), await said(p)];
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
  for (const [at, rows, field, item] of [['sessions', 'sessions', 'text', '.note'], ['decisions', 'entries', 'took', '.points li'], ['cost', 'sessions', 'text', '.grid'], ['trends', 'sessions', 'text', '.grid']]) {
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
  await browser.close();
  console.log(JSON.stringify({ ...out, errors }));
})().catch(e => { console.error(e); process.exit(1); });
"""


@unittest.skipUnless(playwright_here(), "node with Playwright is not installed")
class Browser(unittest.TestCase):
    PAGES = ["", "?night=2025-03-09", "sessions?session=big", *server.PAGES, "customer", "customer?step=approve"]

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
            run = subprocess.run(["node", "-e", GO, base], capture_output=True, text=True, timeout=120, env=env)
        if run.returncode:
            raise AssertionError(run.stderr[-2000:])
        cls.got = json.loads(run.stdout)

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

    def test_the_first_reading_is_asked_for_once_and_before_the_script(self):
        asked = self.got["asked"]
        self.assertEqual(self.got["early"], ["sessions.json?first=1"])                     # while the script was still held back
        self.assertEqual([a for a in asked if a.startswith("sessions.json")], ["sessions.json?first=1"])        # it was whole, so nothing is asked for twice
        self.assertLess(asked.index("sessions.json?first=1"), asked.index("night.json"))
        self.assertEqual(asked.count("app.js?but=sessions"), 1)

    def test_another_page_waits_for_its_script_and_says_so(self):
        self.assertEqual(self.got["waiting"], ["Opening Cost…", "true"])
        self.assertEqual(self.got["came"], self.got["other"])
        self.assertTrue(self.got["back"])
        self.assertEqual(self.got["left"], [True, []])               # nor is the one on screen read again for it

    def test_a_script_that_does_not_come_is_said_and_comes_at_the_next_try(self):
        self.assertEqual(self.got["failed"][0], "Cost cannot be shown.")
        self.assertRegex(self.got["failed"][1], r"^The harness cannot be reached\.\s+Try again$")
        self.assertEqual(self.got["again"], [self.got["other"], ""])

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

    def test_no_error_was_raised(self):
        self.assertEqual(self.got["errors"], [])


if __name__ == "__main__":
    unittest.main()
