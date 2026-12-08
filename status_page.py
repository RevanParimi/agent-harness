#!/usr/bin/env python3
"""The status page for the phone (TOKEN-1, step A; owner, 3 Dec 2026): `autopilot.sh status` as a
small web page, so looking at the autopilot costs no Claude tokens.

    status_page.py [--port 8766] [--autopilot <path to autopilot.sh>]

It listens on 127.0.0.1 only. code-server shows it, behind its own login, at
<code-server address>/proxy/<port>/. `autopilot.sh status` runs only when someone looks, at most
once every CACHE_S, and the page reloads itself every RELOAD_S. Nothing is written by the page
itself; `status` writes down a new box event once, as it does in a terminal. One request is served
at a time, so the page can never pile up processes.
"""
from __future__ import annotations

import argparse
import html
import os
import signal
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

IST = timezone(timedelta(hours=5, minutes=30))
PORT = 8766
CACHE_S = 30
RELOAD_S = 60
RUN_LIMIT_S = 30      # `status` is given up after this
CLIENT_LIMIT_S = 10   # a client that sends nothing cannot hold the page

PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="refresh" content="{reload}">
<title>Autopilot status</title>
<style>
:root {{ color-scheme: light dark; }}
body {{ margin: 16px; font: 15px/1.5 system-ui, sans-serif; }}
h1 {{ font-size: 18px; margin: 0 0 4px; overflow-wrap: anywhere; }}
p {{ margin: 0 0 12px; opacity: .7; }}
pre {{ font: 13px/1.45 ui-monospace, monospace; white-space: pre-wrap; overflow-wrap: anywhere; margin: 0; }}
</style>
</head>
<body>
<h1>{head}</h1>
<p>Read {read} IST. Reloads every minute.</p>
<pre>{body}</pre>
</body>
</html>
"""


def run_status(autopilot: Path, limit_s: float = RUN_LIMIT_S) -> str:
    """What `autopilot.sh status` printed. A run that fails or hangs says so; it never looks quiet."""
    try:
        proc = subprocess.Popen([str(autopilot), "status"], stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, start_new_session=True)
    except OSError as exc:
        return f"STATUS UNREADABLE\n{exc}"
    try:
        out, _ = proc.communicate(timeout=limit_s)
    except subprocess.TimeoutExpired:
        try:
            os.killpg(proc.pid, signal.SIGKILL)       # the run's own children too
        except ProcessLookupError:
            pass
        proc.communicate()
        return f"STATUS UNREADABLE\nautopilot.sh status gave no answer in {limit_s:g} s"
    text = out.decode("utf-8", "replace").rstrip("\n")
    if proc.returncode != 0:
        return f"STATUS UNREADABLE\nautopilot.sh status exited {proc.returncode}\n{text}"
    return text


def render(status: str, read_at: datetime) -> str:
    """The page. Everything `status` printed is escaped: it quotes logs and process lines."""
    head = status.split("\n", 1)[0] if status.strip() else "STATUS EMPTY"
    return PAGE.format(reload=RELOAD_S, head=html.escape(head),
                       read=read_at.astimezone(IST).strftime("%a %d %b %H:%M:%S"),
                       body=html.escape(status))


class Page:
    """The newest page, made again only when it is older than `cache_s`."""

    def __init__(self, autopilot: Path, cache_s: float = CACHE_S, clock=time.monotonic):
        self.autopilot, self.cache_s, self.clock = autopilot, cache_s, clock
        self._made: float | None = None
        self._page = b""

    def get(self) -> bytes:
        if self._made is None or self.clock() - self._made >= self.cache_s:
            self._page = render(run_status(self.autopilot), datetime.now(IST)).encode("utf-8")
            self._made = self.clock()
        return self._page


def make_server(port: int, page: Page) -> HTTPServer:
    class Handler(BaseHTTPRequestHandler):
        timeout = CLIENT_LIMIT_S

        def do_GET(self) -> None:                      # noqa: N802 (the base class's name)
            if self.path.split("?", 1)[0] != "/":
                self.send_error(404)
                return
            body = page.get()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                             "default-src 'none'; style-src 'unsafe-inline'")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args) -> None:          # a reload a minute is not worth a log
            pass

    return HTTPServer(("127.0.0.1", port), Handler)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--port", type=int, default=PORT)
    ap.add_argument("--autopilot", type=Path,
                    default=Path(__file__).resolve().with_name("autopilot.sh"))
    args = ap.parse_args(argv)
    try:
        server = make_server(args.port, Page(args.autopilot))
    except OSError as exc:
        print(f"status page: port {args.port} cannot be used: {exc}", file=sys.stderr)
        return 1
    print(f"status page on 127.0.0.1:{args.port}", flush=True)
    with server:
        server.serve_forever()
    return 0


if __name__ == "__main__":
    sys.exit(main())
