"""The app's files as they go over the line (MOB-5): packed, in as few pieces as a page needs, and not sent twice.

A slow phone waits more than half a second for every answer, and asks for six things at most at once. So a page does not ask for its
34 scripts one by one: `index.html` still names them, in their order, and the server puts two in their place.

    app.js?page=cost    what that page needs before it can show something: the shared parts, its own script, and what those lean on
    app.js?but=cost     every other script of the app; the page asks for it once it stands (web/shell.js, `others`)

The first piece says of which page and version it is (`Piece`): the phone's own copy may stand in for it (web/sw.js), and is then another page's. The second
one asked for is always the one that belongs to it, and it runs only beside a first one of its own version.

What a script leans on is read from the scripts themselves, so nobody keeps a list. Both hold for the customer's page too, which needs all of its own.
"""
from __future__ import annotations

import base64
import gzip
import hashlib
import html
import json
import re
import threading
from pathlib import Path
from urllib.parse import parse_qs

SCRIPT = re.compile(r'<script src="([\w.-]+\.js)"></script>\n?')
INLINE = re.compile(r"<script>(.*?)</script>", re.S)
GIVES = re.compile(r"\broot\.([A-Z]\w*) = \w+;")
LEANS = re.compile(r"(?:\broot\.|= |, |\()((?:[A-Z]\w*)?Logic)\b|\b((?:[A-Z]\w*)?Logic|Receipt|Screen)\.")
SOME = ("receipt.js", "screen.js")         # parts of some pages only: they come with a page that leans on them, as the …Logic scripts do
# what each page reads first, so that the reading is asked for before its scripts are here; one that does not fit is only asked for again
READS = {"tonight": "night", "sessions": "sessions", "cost": "cost", "decisions": "decisions", "trends": "sessions", "tasks": "plan", "proof": "receipts",
         "health": "health", "alerts": "alerts", "rules": "rules", "points": "points", "estimate": "queue", "models": "models", "record": "record"}

LIGHT = {"sessions", "cost", "decisions", "trends", "estimate"}      # their first answer of a visit is another than the later ones (night.LATER)
# A line that is only a comment, and the room before a line, are for who reads the source: they are a fifth of what a phone would wait for
NOTE = re.compile(r"^[ \t]*/\*[\s\S]*?\*/[ \t]*\n|^[ \t]*//.*\n", re.M)
ROOM = re.compile(r"^[ \t]+", re.M)


def bare(text: str) -> str:
    return ROOM.sub("", NOTE.sub("", text))


def first_reading(page: str, query: str) -> str:
    """The address the page will read first, or nothing where its own address says more than is known here."""
    asked = parse_qs(query)
    if page in LIGHT and (not query or page == "cost"):          # Cost has all but the hours of an older day and the single sessions in it
        return READS[page] + ".json?first=1"
    if page == "tonight" and query:
        return f"night.json?{query}" if re.fullmatch(r"night=\d{4}-\d\d-\d\d", query) else ""
    if page == "sessions" and "session" in asked:
        return f"session.json?id={asked['session'][0]}" if re.fullmatch(r"[\w.-]+", asked["session"][0]) else ""
    return READS[page] + ".json" if page in READS else ""


class Packs:
    """Made once for each version of the files, and again when one of them changes."""

    def __init__(self, folder: Path, names: list[str]):
        self.folder, self.names = folder, sorted(set(names))
        self.marks = self.version = None
        self.lock = threading.RLock()            # several files are asked for at once

    def look(self) -> str:
        """The version of the app's files as they are now. Reading them all for every answer would cost more than most answers."""
        with self.lock:
            marks = [(name, (stat := (self.folder / name).stat()).st_mtime_ns, stat.st_size) for name in self.names]
            if marks != self.marks:
                files = {name: (self.folder / name).read_bytes() for name in self.names}
                found = hashlib.sha256()
                for name in self.names:
                    found.update(name.encode() + b"\0" + files[name])
                self.files, self.version, self.marks, self.made = files, found.hexdigest()[:12], marks, {}
            return self.version

    def once(self, key, make):
        with self.lock:
            self.look()
            if key not in self.made:
                self.made[key] = make()
            return self.made[key]

    def text(self, name: str) -> str:
        return self.files[name].decode()

    def scripts(self, sheet: str) -> list[str]:
        return SCRIPT.findall(self.text(sheet))

    def needed(self, page: str) -> list[str]:
        """The scripts that page cannot do without, in the order the app names them."""
        every = self.scripts("index.html")
        gives = {g: name for name in every for g in GIVES.findall(self.text(name))}
        own = {p: [n for n in every if n == f"{p}.js"] for p in READS}
        others = {n for p, names in own.items() if p != page for n in names} | {n for n in every if n.endswith("logic.js") or n in SOME}
        want = [n for n in every if n not in others]              # the shared parts, and this page's own
        for name in want:                                         # it grows while it is walked
            for found in LEANS.findall(self.text(name)):
                leans = gives.get(next(filter(None, found)))
                if leans and leans not in want:
                    want.append(leans)
        return [n for n in every if n in want]

    def script(self, page: str, rest: bool) -> bytes | None:
        """One of the two pieces, packed; None for a page that is not there."""
        if page == "customer":
            names = [] if rest else self.scripts("customer.html")
        elif page in READS:
            needed = self.needed(page)
            names = [n for n in self.scripts("index.html") if n not in needed] if rest else needed
        else:
            return None
        text = "\n".join(f"/* {n} */\n{bare(self.text(n))}" for n in names)
        if page != "customer":
            text = (f'if (window.Piece && !Piece.whole && Piece.version === "{self.version}") {{ Piece.whole = true;\n{text}\n}}' if rest else
                    f"var Piece = {json.dumps({'page': page, 'version': self.version, 'reads': {p: first_reading(p, '') for p in READS}}, separators=(',', ':'))};\n{text}")
        return packed(text.encode())

    def page(self, name: str, page: str, query: str) -> tuple[bytes, str]:
        """The page itself, with one script in place of the many, and the sum of the few words that stand in it and run (for the browser's own rule on scripts)."""
        self.look()
        first = True

        def one(match: re.Match) -> str:
            nonlocal first
            was, first = first, False
            return f'<script src="app.js?page={page}"></script>\n' if was else ""

        named = re.search(rf"id: '{page}', name: '([^']+)', wait: '([^']+)'(, ready: true)?", self.files.get("pages.js", b"").decode())
        reads = first_reading(page, query) if named and named[3] else ""          # one that is not built yet reads nothing
        text = SCRIPT.sub(one, self.text(name)).replace("{{version}}", self.version).replace("{{page}}", page).replace("{{first}}", html.escape(reads))
        if reads.startswith("session.json"):
            text = text.replace(">Reading the night…</h1>", ">Reading the session…</h1>")
        if named and page != "tonight":          # what stands there until the scripts come is already of this page
            text = text.replace("<title>Harness · Tonight</title>", f"<title>Harness · {named[1]}</title>").replace(">Reading the night…</h1>", f">{named[2] if named[3] else named[1]}</h1>")
        inline = INLINE.search(text)
        return packed(text.encode()), f"'sha256-{base64.b64encode(hashlib.sha256(inline[1].encode()).digest()).decode()}'" if inline else ""


def packed(body: bytes) -> bytes:
    return gzip.compress(body, 6, mtime=0)
