#!/usr/bin/env python3
"""The harness's own pages, from the harness log: Tonight, Sessions, Cost, Decisions, Trends; from the planning file: Tasks; from both, git and the kept proofs: Proof; from the box's logs and the runner's: Health; from the daily triage: Alerts; from the files that hold the rules: Rules; from the estimator's database: Story points, Estimate, Models and Track record. The customer's screens (web/customer.html) are an invented example.

    python3 ui/server.py [--port 8768]

It listens on 127.0.0.1 only. code-server shows it, behind its own login, at
<code-server address>/proxy/<port>/. It reads the log read-only (night.py, sessionlist.py, cost.py, decisions.py) and the planning file (plan.py; receipts.py also the repositories) and the machine's logs (health.py) and the triage's files (alerts.py) and the rules (rules.py) and the estimator's database (points.py, estimates.py, models.py, track.py), and writes nothing. One
thing it starts: a requirement typed on the Estimate page is split into stories by a model (estimates.Splits), one at a time. The
page asks no other site for anything. A few requests are served at once, so that a file never waits for a
reading of the log; the readings themselves go one at a time, and no more threads than that are ever made. The font is the locked design's, kept outside this repository; without it the page uses
the device's own.
"""
from __future__ import annotations

import argparse
import gzip
import json
import sqlite3
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import alerts  # noqa: E402
import around  # noqa: E402
import cost  # noqa: E402
import decisions  # noqa: E402
import estimates  # noqa: E402
import health  # noqa: E402
import models  # noqa: E402
import night  # noqa: E402
import packs  # noqa: E402
import plan  # noqa: E402
import points  # noqa: E402
import receipts  # noqa: E402
import rules  # noqa: E402
import sessionlist  # noqa: E402
import track  # noqa: E402

PORT = 8768
LONGEST = 100_000        # bytes of what a page may send
CLIENT_LIMIT_S = 10      # a client that sends nothing cannot hold the page
AT_ONCE = 8              # requests served at once: the browser asks for six
AHEAD_S = 60             # how often the server looks whether the log changed, to read it before somebody asks
FONT = HERE.parents[1] / "harness-ui" / "fonts" / "outfit.woff2"
FILES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/page.css": ("page.css", "text/css; charset=utf-8"),
    "/logic.js": ("logic.js", "text/javascript; charset=utf-8"),
    "/pages.js": ("pages.js", "text/javascript; charset=utf-8"),
    "/parts.js": ("parts.js", "text/javascript; charset=utf-8"),
    "/glass.js": ("glass.js", "text/javascript; charset=utf-8"),
    "/shell.js": ("shell.js", "text/javascript; charset=utf-8"),
    "/tonight.js": ("tonight.js", "text/javascript; charset=utf-8"),
    "/sessionlogic.js": ("sessionlogic.js", "text/javascript; charset=utf-8"),
    "/sessions.js": ("sessions.js", "text/javascript; charset=utf-8"),
    "/costlogic.js": ("costlogic.js", "text/javascript; charset=utf-8"),
    "/cost.js": ("cost.js", "text/javascript; charset=utf-8"),
    "/decisionlogic.js": ("decisionlogic.js", "text/javascript; charset=utf-8"),
    "/decisions.js": ("decisions.js", "text/javascript; charset=utf-8"),
    "/trendlogic.js": ("trendlogic.js", "text/javascript; charset=utf-8"),
    "/trends.js": ("trends.js", "text/javascript; charset=utf-8"),
    "/tasklogic.js": ("tasklogic.js", "text/javascript; charset=utf-8"),
    "/tasks.js": ("tasks.js", "text/javascript; charset=utf-8"),
    "/prooflogic.js": ("prooflogic.js", "text/javascript; charset=utf-8"),
    "/receipt.js": ("receipt.js", "text/javascript; charset=utf-8"),
    "/screenlogic.js": ("screenlogic.js", "text/javascript; charset=utf-8"),
    "/screen.js": ("screen.js", "text/javascript; charset=utf-8"),
    "/proof.js": ("proof.js", "text/javascript; charset=utf-8"),
    "/healthlogic.js": ("healthlogic.js", "text/javascript; charset=utf-8"),
    "/health.js": ("health.js", "text/javascript; charset=utf-8"),
    "/alertlogic.js": ("alertlogic.js", "text/javascript; charset=utf-8"),
    "/alerts.js": ("alerts.js", "text/javascript; charset=utf-8"),
    "/rulelogic.js": ("rulelogic.js", "text/javascript; charset=utf-8"),
    "/rules.js": ("rules.js", "text/javascript; charset=utf-8"),
    "/pointlogic.js": ("pointlogic.js", "text/javascript; charset=utf-8"),
    "/points.js": ("points.js", "text/javascript; charset=utf-8"),
    "/estimatelogic.js": ("estimatelogic.js", "text/javascript; charset=utf-8"),
    "/estimate.js": ("estimate.js", "text/javascript; charset=utf-8"),
    "/modellogic.js": ("modellogic.js", "text/javascript; charset=utf-8"),
    "/models.js": ("models.js", "text/javascript; charset=utf-8"),
    "/recordlogic.js": ("recordlogic.js", "text/javascript; charset=utf-8"),
    "/record.js": ("record.js", "text/javascript; charset=utf-8"),
    # the customer's screens, on an invented example: a page of their own, which reads nothing
    "/customer": ("customer.html", "text/html; charset=utf-8"),
    "/customer.css": ("customer.css", "text/css; charset=utf-8"),
    "/journey.js": ("journey.js", "text/javascript; charset=utf-8"),
    "/customer.js": ("customer.js", "text/javascript; charset=utf-8"),
    # for a phone's home screen
    "/app.webmanifest": ("app.webmanifest", "application/manifest+json; charset=utf-8"),
    "/sw.js": ("sw.js", "text/javascript; charset=utf-8"),
    "/icon-180.png": ("icon-180.png", "image/png"),
    "/icon-192.png": ("icon-192.png", "image/png"),
    "/icon-512.png": ("icon-512.png", "image/png"),
    "/icon-512-full.png": ("icon-512-full.png", "image/png"),
}
# every page's address brings the same shell, which then shows the page (web/pages.js holds the list)
PAGES = ("sessions", "cost", "decisions", "trends", "tasks", "proof", "health", "alerts", "rules", "points", "estimate", "models", "record")
FILES.update({"/" + page: FILES["/"] for page in PAGES})
NO_PLAN = "The planning file cannot be read."
HEADERS = {
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; "
                               "base-uri 'none'; form-action 'none'; frame-ancestors 'self'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


_packs: dict[Path, packs.Packs] = {}


def app() -> packs.Packs:
    return _packs.setdefault(HERE, packs.Packs(HERE / "web", [name for name, _ in FILES.values()]))


def version() -> str:
    """Of the app's files as they are now: an app left open on a phone sees by it that it is out of date."""
    return app().look()


class Few(HTTPServer):
    """A fixed number of requests at once. What comes above it waits its turn, as everything did when there was one."""

    def __init__(self, *args):
        super().__init__(*args)
        self.pool = ThreadPoolExecutor(AT_ONCE, thread_name_prefix="page")

    def process_request(self, request, client_address) -> None:
        self.pool.submit(self.one, request, client_address)

    def one(self, request, client_address) -> None:
        try:
            self.finish_request(request, client_address)
        except Exception:  # noqa: BLE001 - as the base class does: one bad request ends alone
            self.handle_error(request, client_address)
        finally:
            self.shutdown_request(request)

    def handle_error(self, request, client_address) -> None:
        if not isinstance(sys.exc_info()[1], (ConnectionError, TimeoutError)):      # a page that was left before its answer came
            super().handle_error(request, client_address)

    def server_close(self) -> None:
        super().server_close()
        self.pool.shutdown(wait=True, cancel_futures=True)


def make_server(port: int = PORT, db: Path = night.DB, font: Path = FONT, plan_file: Path = plan.STATE, places: health.Places | None = None, estimator: Path = points.DB, split_call=None) -> HTTPServer:
    places = places or health.Places(db.parent.parent, product=receipts.root_of(plan_file))      # the harness's own logs lie beside its database
    splits = estimates.Splits(estimator, split_call)
    readings = threading.Lock()              # one reading at a time: the machine has two processors, and what a reading keeps is not made twice

    class Handler(BaseHTTPRequestHandler):
        timeout = CLIENT_LIMIT_S
        protocol_version = "HTTP/1.1"            # a browser asks "is my copy still right?" only from 1.1 on; every answer still ends its connection

        def send(self, status: int, kind: str, body: bytes, packed: bool = False, **more: str) -> None:
            self.send_response(status)
            if packed:
                self.send_header("Content-Encoding", "gzip")
            self.send_header("Content-Type", kind)
            if status != 304:                        # there it would tell of an answer that is not sent
                self.send_header("Content-Length", str(len(body)))
            for name, value in {**HEADERS, **{k.replace("_", "-"): v for k, v in more.items()}}.items():
                self.send_header(name, value)
            self.send_header("X-Harness-App", version())
            self.send_header("Connection", "close")          # one that stays open would hold a thread
            self.end_headers()
            self.wfile.write(body)

        def packs(self) -> bool:
            return "gzip" in self.headers.get("Accept-Encoding", "")

        def send_packed(self, kind: str, body: bytes, **more: str) -> None:
            """`body` is packed already; who cannot unpack it gets it plain."""
            self.send(200, kind, body if self.packs() else gzip.decompress(body), self.packs(), **more)

        def send_file(self, kind: str, body, packed: bool) -> None:
            """A file of the app. The browser may keep it, and asks each time whether it is still the same: then only that is said, and nothing is sent again."""
            mark = f'"{version()}"'
            if self.headers.get("If-None-Match") == mark:
                self.send(304, kind, b"", ETag=mark, Cache_Control="no-cache")
            elif packed:
                self.send_packed(kind, body(), ETag=mark, Cache_Control="no-cache")
            else:
                self.send(200, kind, body(), ETag=mark, Cache_Control="no-cache")

        def send_json(self, status: int, data: dict) -> None:
            body = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
            packed = self.packs()                    # the list of all sessions is long
            self.send(status, "application/json; charset=utf-8", gzip.compress(body, 5) if packed else body, packed)

        def do_GET(self) -> None:
            url = urlsplit(self.path)
            first = "first" in parse_qs(url.query)           # the first answer of a visit: only what the page shows at once (night.LATER)
            if url.path == "/night.json":
                self.night_json(parse_qs(url.query).get("night", [None])[0])
            elif url.path == "/sessions.json":
                seen = parse_qs(url.query).get("seen", [None])[0]
                self.answer(lambda: around.titled(db, plan_file, sessionlist.list_data(db, seen, first=first), "sessions"), "The sessions cannot be worked out.")
            elif url.path == "/cost.json":
                seen = parse_qs(url.query).get("seen", [None])[0]
                self.answer(lambda: around.titled(db, plan_file, cost.cost_data(db, seen, first=first), "sessions"), "The cost cannot be worked out.")
            elif url.path == "/decisions.json":
                seen = parse_qs(url.query).get("seen", [None])[0]
                self.answer(lambda: around.titled(db, plan_file, decisions.decisions_data(db, seen, first=first), "entries"), "The decisions cannot be worked out.")
            elif url.path == "/summary.json":
                ident = parse_qs(url.query).get("id", [""])[0]
                self.answer(lambda: decisions.summary_data(db, ident), "The summary cannot be worked out.")
            elif url.path == "/plan.json":
                seen = parse_qs(url.query).get("seen", [None])[0]
                self.answer(lambda: plan.plan_data(plan_file, seen, db=db), NO_PLAN)
            elif url.path == "/task.json":
                ident = parse_qs(url.query).get("id", [""])[0]
                self.answer(lambda: plan.task_data(plan_file, ident), NO_PLAN)
            elif url.path == "/receipts.json":
                seen = parse_qs(url.query).get("seen", [None])[0]
                self.answer(lambda: receipts.receipts_data(db, plan_file, seen), "The receipts cannot be worked out.")
            elif url.path == "/receipt.json":
                asked = parse_qs(url.query)
                ident, waits = asked.get("id", [""])[0], "waits" in asked
                self.answer(lambda: receipts.receipt_data(db, plan_file, ident, waits=waits), "The receipt cannot be worked out.")
            elif url.path == "/health.json":
                self.answer(lambda: health.health_data(places), "The machine's logs cannot be read.")
            elif url.path == "/alerts.json":
                seen = parse_qs(url.query).get("seen", [None])[0]
                self.answer(lambda: alerts.alerts_data(alerts.Places(db.parent.parent, plan_file, db), seen=seen), "The daily reading of production cannot be read.")
            elif url.path == "/rules.json":
                self.answer(lambda: rules.rules_data(rules.Places(db.parent.parent, receipts.root_of(plan_file))), "The harness's rules cannot be read.")
            elif url.path == "/points.json":
                seen = parse_qs(url.query).get("seen", [None])[0]
                self.answer(lambda: points.points_data(estimator, seen), "The estimator’s data cannot be read.")
            elif url.path == "/queue.json":
                seen = parse_qs(url.query).get("seen", [None])[0]
                self.answer(lambda: estimates.queue_data(estimator, seen, first=first), "The estimator’s data cannot be read.")
            elif url.path == "/estimate.json":
                self.answer(lambda: estimates.estimate_data(estimator, **estimates.question(estimator, parse_qs(url.query))), "The estimate cannot be worked out.")
            elif url.path == "/models.json":
                seen = parse_qs(url.query).get("seen", [None])[0]
                self.answer(lambda: models.models_data(estimator, seen), "The estimator’s data cannot be read.")
            elif url.path == "/record.json":
                seen = parse_qs(url.query).get("seen", [None])[0]
                self.answer(lambda: track.record_data(estimator, seen), "The estimator’s data cannot be read.")
            elif url.path == "/split.json":
                ident = parse_qs(url.query).get("id", [""])[0]
                self.answer(lambda: splits.one(ident), "The split cannot be read.")
            elif url.path == "/session.json":
                ident = parse_qs(url.query).get("id", [""])[0]
                self.answer(lambda: self.one(ident), "The session cannot be worked out.")
            elif url.path == "/app.js":
                asked = parse_qs(url.query)
                rest, page = "but" in asked, asked.get("but", asked.get("page", [""]))[0]
                if page != "customer" and page not in packs.READS:
                    self.send(404, "text/plain; charset=utf-8", b"Not here.\n")
                else:
                    self.send_file("text/javascript; charset=utf-8", lambda: app().once((page, rest), lambda: app().script(page, rest)), True)
            elif url.path in FILES:
                name, kind = FILES[url.path]
                if name.endswith(".html"):
                    page = url.path.strip("/")
                    body, runs = app().page(name, "tonight" if page in ("", "index.html") else page, url.query)
                    self.send_packed(kind, body, Content_Security_Policy=HEADERS["Content-Security-Policy"] + (f"; script-src 'self' {runs}" if runs else ""))
                elif kind == "image/png":
                    self.send_file(kind, lambda: (HERE / "web" / name).read_bytes(), False)
                else:
                    self.send_file(kind, lambda: app().once(name, lambda: packs.packed((HERE / "web" / name).read_bytes())), True)
            elif url.path == "/outfit.woff2" and font.is_file():
                self.send_file("font/woff2", font.read_bytes, False)
            else:
                self.send(404, "text/plain; charset=utf-8", b"Not here.\n")

        def do_POST(self) -> None:
            """The one thing a page can start. Another site can make a browser send a form here, but not these headers, so it can start nothing."""
            size = self.headers.get("Content-Length", "")
            if urlsplit(self.path).path != "/split":
                self.send_json(404, {"error": "Not here."})
            elif (self.headers.get("Content-Type", "").split(";")[0] != "application/json" or not self.headers.get("X-Harness-Page")
                    or self.headers.get("Sec-Fetch-Site", "same-origin") != "same-origin"):
                self.send_json(403, {"error": "Only the harness’s own page can ask for this."})
            elif not size.isdigit() or int(size) > LONGEST:
                self.send_json(413, {"error": "That is too long."})
            else:
                try:
                    asked = json.loads(self.rfile.read(int(size)))
                    words, repo = asked.get("words"), asked.get("repo")
                except (ValueError, AttributeError):
                    self.send_json(400, {"error": "This question cannot be read."})
                    return
                self.answer(lambda: splits.ask(words, repo), "The requirement cannot be split.")

        def one(self, ident: str) -> dict:
            got = sessionlist.one_data(db, ident)
            return {**got, "title": around.titles_of(db, plan_file, [got["story"]]).get(got["story"])}

        def night_json(self, day: str | None) -> None:
            if day is not None:
                try:
                    night.window(day)
                except (ValueError, OverflowError):
                    self.send_json(400, {"error": "A night is a date, like 2027-03-10."})
                    return
            def work() -> dict:
                got = night.night_data(db, day)
                return {**got, "elsewhere": decisions.elsewhere(db, got["night"]), "around": around.of(db, plan_file, [s["story"] for s in got["sessions"]])}

            self.answer(work, "The night cannot be worked out.")

        def answer(self, work, otherwise: str) -> None:
            try:
                with readings:
                    data = work()
            except sessionlist.NotFound:
                self.send_json(404, {"error": f"This {'summary' if self.path.startswith('/summary') else 'session'} is not in the log."})
                return
            except plan.NotFound:
                self.send_json(404, {"error": "This task is not in the planning file."})
                return
            except receipts.NotFound:
                self.send_json(404, {"error": "This task has no receipt: it is not in the planning file, or not begun."})
                return
            except estimates.NotFound:
                self.send_json(404, {"error": "This split is no longer held. Split the requirement again."})
                return
            except estimates.Refused as exc:
                self.send_json(400, {"error": str(exc)})
                return
            except Exception as exc:  # the page must say it could not read, never look like a quiet night
                print(f"{urlsplit(self.path).path}: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
                self.send_json(503, {"error": "The harness log cannot be read." if isinstance(exc, sqlite3.Error) else otherwise})
                return
            self.send_json(200, data)

        def log_message(self, *args) -> None:   # one line a minute from an open page is noise
            pass

    return Few(("127.0.0.1", port), Handler)


def read_ahead(works: list, look, every: float = AHEAD_S, stop: threading.Event | None = None) -> None:
    """Whenever what `look` gives has changed, every reading is made once, so that what is kept of it is there before a page asks.
    A page does not wait for all of this, only for its own reading if that is being made just now (night.kept)."""
    stop, was = stop or threading.Event(), None
    while True:
        try:
            now = look()
        except (OSError, sqlite3.Error):     # the log is gone for a moment: the page says it, not this
            now = was
        if now != was:
            for work in works:
                try:
                    work()
                except Exception:  # noqa: BLE001 - whoever opens that page is told
                    pass
        was = now
        if stop.wait(every):
            return


def changed(path: Path) -> float | None:
    """When a file was last written; one that is gone is a change too."""
    return path.stat().st_mtime if path.exists() else None


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Serve the harness's Tonight page on this machine.")
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--db", type=Path, default=night.DB)
    ap.add_argument("--font", type=Path, default=FONT)
    ap.add_argument("--plan", type=Path, default=plan.STATE)
    ap.add_argument("--estimator", type=Path, default=points.DB)
    args = ap.parse_args(argv)
    httpd = make_server(args.port, db=args.db, font=args.font, plan_file=args.plan, estimator=args.estimator)
    db = args.db
    places = health.Places(db.parent.parent, product=receipts.root_of(args.plan))
    works = [lambda: night.night_data(db), lambda: around.make(db, args.plan, places), lambda: decisions.decisions_data(db), lambda: sessionlist.list_data(db), lambda: cost.cost_data(db),
             lambda: receipts.receipts_data(db, args.plan), lambda: health.health_data(places),
             lambda: rules.rules_data(rules.Places(db.parent.parent, receipts.root_of(args.plan)))]
    threading.Thread(target=read_ahead, args=(works, lambda: (night.mark(db), changed(args.plan), changed(places.runner))), daemon=True).start()
    print(f"Tonight page on http://127.0.0.1:{httpd.server_address[1]}/", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
