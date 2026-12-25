#!/usr/bin/env python3
"""What broke in production, and is it fixed: the Alerts page. Read-only, from the daily triage's own files.

    python3 ui/alerts.py --harness /home/coder/project/autopilot --plan <STATE.json>

The triage (prod_triage.py, every evening) groups what went wrong into causes; a session then gives each cause a task, or calls it no fault. Here the
causes of one task are one problem, and beside it stands what the list of findings, the planning file and git say of its fix. The rules are in RULES.md;
change both together. No text of a log or of an alert is given out: a cause is named by the kind of thing it is.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import re
import sqlite3
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

import night
import plan
import receipts
import sessionlist
from night import parse, stamp

IST = plan.IST
READ_AT = (18, 30)         # the evening scheduler's own time
LATE_H = 1
LATELY = 3                 # the triage's own measure: three good readings without it, and it calls a cause resolved
WORDS = 1500
TOLD = 300
BACKLOG = "app backlog"    # the app's own list of errors: one that is marked there is not listed again, so its silence says nothing
SLOW = "HTTP metrics"

SEEN_LINE = re.compile(r"^- `([0-9a-f]+|[\w-]+)` · ", re.M)
AFTER_RUN = re.compile(r"_after_[0-9a-f]+$")
SEVERITY = re.compile(r"_(?:warning|critical|error|info|resolved)$")
JOB = {"crashed": "crashed", "cut": "was cut off", "missed": "did not run", "partial_output": "finished with parts missing", "zero_output": "finished with nothing"}
TASK = night.STORY_ID.pattern

ROW = re.compile(r"^\| *(B-\d+) *\|(.*)\|[ \t]*$", re.M)
BULLET = re.compile(r"^- \*\*(B-\d+)\*\*(.*(?:\n(?![-#]).*)*)", re.M)
# what an entry says of its own state, at its very beginning, in bold or in brackets
HANDED = re.compile(rf"^\W*(?:Done|Closed|Promoted|Fixed)\b[^.:]{{0,40}}?\b(?:by|to|into)\W+({TASK})")
SHUT = re.compile(r"^\W*(?:Done|Closed)\b")
GONE_ON = re.compile(rf"\b(?:promoted (?:in)?to|closed by|closed with)\W+({TASK})", re.I)
STATE_NOTE = re.compile(r"^\s*(?:\*\*(?:Done|Closed|Promoted|Fixed)\b.*?\*\*(?:\s*\([^)]*\))?\s*(?:\*\*\.\*\*)?|\((?:Done|Closed|Promoted|Fixed)\b[^)]*\))\s*")
# what was added later: "Seen again 5 Mar", "**8 Mar, read: ...**"
LATER = re.compile(r"(?=(?:\*\*)?Seen again \d)|(?=\*\*(?:Fixed )?\d{1,2} [A-Z][a-z]{2}\b)")
LATER_TOO = re.compile(LATER.pattern + r"|(?=\bSeen \d{1,2} [A-Z])")
DATED = re.compile(plan.DAY + r"\b(?: (\d{4}))?", re.I)
# a note that says a session saw it: "Seen again 11 and 12 Dec 2026"; the head of any note; and what only a programmer reads in it
NOTED = re.compile(r"^Seen(?: again)? ((?:\d{1,2}(?:, | and | to )?)+) ([A-Z][a-z]{2})[a-z]*\b(?: (\d{4}))?")
HEAD = re.compile(r"^(?:Seen(?: again)? |Fixed )?(?:\d{1,2}(?:, | and | to )?)+ [A-Z][a-z]{2}[a-z]*\b(?: \d{4})?(?:, read)?\s*[:.]?\s*")
INNER = re.compile(r"^\(([^()]*)\)\s*[:.]?\s*(.*)$", re.S)
CODES = re.compile(r"\s*\((?=[^()]*(?:\b(?=\w*\d)[0-9a-f]{8,16}\b|\w\.py\b))[^()]*\)")
BARE = re.compile(r"\s*\b(?=\w*\d)(?=\w*[a-f])[0-9a-f]{8,16}\b")
FIRST = re.compile(r"^\d{1,2} [A-Z][a-z]{2}[a-z]* \d{4}: seen first on (?:[A-Z][a-z]{2} )?(\d{1,2}) ([A-Z][a-z]{2})")
OTHER = re.compile(r"\ba different (?:one|fault|failure)\b")
CATCH_ALL = "New kinds of warning"      # a check that says only that something new came
FIXED_IN = re.compile(rf"^Fixed \d[^.:]{{0,24}}? (?:in|by) ({TASK})")
MET = re.compile(r"\b(?:trigger|condition) (?:is |was |has been )?met\b")


@dataclass
class Places:
    harness: Path
    plan: Path
    db: Path


# ---------- what a cause is called ----------

def said(code: str) -> str:
    return code.replace("_", " ").strip()


def name_of(source: str | None, label: str | None, text: str | None) -> tuple[str, str]:
    """(kind, name) of a cause, from its code. Of an alert's text only the title of the check is used, never what it reports."""
    label = label or ""
    if source == "ops alert":
        code, _, rest = label.partition(" (")
        severity = rest.split(",")[0].strip(" )")
        code = AFTER_RUN.sub("", code)
        title = re.search(r"\[watchdog\] ([^\n]{3,120})", text or "")
        if code.startswith("watchdog_") and title:
            return "check", f"The check “{title[1].strip()}” {'passed again' if code.endswith('_resolved') or severity == 'info' else 'did not pass'}"
        for how, words in JOB.items():
            if code.startswith(f"job_{how}_"):
                return "job", f"The job “{said(code[len(how) + 5:])}” {words}"
        return "alert", f"{'Notice' if severity == 'info' else 'Alert'}: {said(SEVERITY.sub('', code))}"
    if source == "witness" and label:
        return "job", f"The job “{said(label.split(' down (')[0])}” was reported down"
    if source in ("ERROR log", BACKLOG) and " " in label:
        level, logger = label.split(" ", 1)
        return "log", f"{'Warnings' if level == 'WARNING' else 'Errors'} in the log of “{said(logger.rsplit('.', 1)[-1])}”"
    slow = re.fullmatch(r"[A-Z]+ (\S+) (slow|ended .* after over (\d+) s)", label) if source == SLOW else None
    if slow:
        return "address", f"The address {slow[1]} " + (f"failed after more than {slow[3]} seconds" if slow[3] else "answered slowly")
    return "other", label or "Not named"


# ---------- the list of findings ----------

def begun(text: str) -> str:
    return text[:1].upper() + text[1:]


def note_day(text: str) -> tuple[int, int, int]:
    m = DATED.search(text)
    return (int(m[3] or 0), plan.MONTHS[m[2].lower()], int(m[1])) if m else (0, 0, 0)


def newest_first(notes: list[str]) -> list[str]:
    """By the day each names; one with no year has the year of the others."""
    years = [y for y, _, _ in map(note_day, notes) if y]
    when = lambda t: ((d := note_day(t))[0] or max(years, default=0), *d[1:])  # noqa: E731
    return [n for _, n in sorted(enumerate(notes), key=lambda x: (when(x[1]), x[0]), reverse=True)]


def entry_of(finding: str, trigger: str, bullet: bool) -> dict:
    lead = re.sub(r"^\s*\([^)]*\):?\s*", "", finding) if bullet else finding
    handed = HANDED.match(finding) or bullet and GONE_ON.search(finding)
    closed = bool(handed or SHUT.match(finding))
    while (cut := STATE_NOTE.match(lead)) and cut.end():
        lead = lead[cut.end():]
    first, *later = [p for p in LATER.split(lead) if p.strip()] or [""]
    if LATER.match(first):
        first, later = "", [first, *later]
    title = re.match(r"\s*\*\*(.+?)\*\*", first, re.S)
    if title:
        first = first[title.end():]
    first_trigger, *more = LATER_TOO.split(trigger) if trigger else [""]
    clean = lambda t: sessionlist.short(receipts.plain(t), WORDS)  # noqa: E731
    return {"title": begun(receipts.plain(title[1]).rstrip(".")) if title else None, "what": clean(first), "notes": newest_first([n for n in map(clean, later + more) if n]),
            "trigger": clean(first_trigger), "closed": closed, "via": handed[1] if handed else None}


def entries_of(text: str) -> dict[str, dict]:
    """Each entry of the list: a row of its table (finding, where from, when to promote), or a bullet with its trigger."""
    out = {}
    for ident, row in ROW.findall(text):
        cells = [c.strip() for c in re.split(r"(?<!\\)\|", row)]
        out[ident] = entry_of(" | ".join(cells[:-2]) if len(cells) > 2 else cells[0], cells[-1] if len(cells) > 2 else "", False)
    for ident, body in BULLET.findall(text):
        finding, _, trigger = re.sub(r"\s+", " ", body).partition("**Trigger:**")
        out[ident] = entry_of(finding, trigger, True)
    return out


def day_in(day: int, month: str, year: int) -> str | None:
    with contextlib.suppress(ValueError, KeyError):
        return datetime(year, plan.MONTHS[month.lower()], day).date().isoformat()
    return None


def noted_in(note: str, year: int) -> list[str]:
    """The days on which a session saw it, by the words a note begins with. `year` is meant where none is named."""
    if OTHER.search(note):
        return []
    if m := FIRST.match(note):
        return [d] if (d := day_in(int(m[1]), m[2], year)) else []
    m = NOTED.match(note)
    return sorted({d for n in re.findall(r"\d+", m[1]) if (d := day_in(int(n), m[2], int(m[3] or year)))}) if m else []


def day_of_note(note: str, year: int) -> str | None:
    y, month, day = note_day(note)
    names = {v: k for k, v in plan.MONTHS.items()}
    return day_in(day, names[month], y or year) if day else None


def told(text: str) -> str:
    """For one who reads no code: without the codes of causes and the places in the code."""
    return sessionlist.short(begun(BARE.sub("", CODES.sub("", text)).strip(" :,")), TOLD)


def newest_of(notes: list[str], year: int) -> dict | None:
    """The newest note, for one who reads no code: without its head, the codes of causes and the places in the code."""
    if not notes:
        return None
    text = BARE.sub("", CODES.sub("", HEAD.sub("", notes[0]))).lstrip(" :.,")
    if m := INNER.match(text):                             # "(triage): what it says", or all of it inside: "(triage: what it says)."
        text = m[2] or re.sub(r"^[^:,]*[:,]\s*", "", m[1]) + "."
    return {"day": day_of_note(notes[0], year), "text": sessionlist.short(begun(text.strip()), TOLD) or "Seen again."}


def met_in(notes: list[str], year: int) -> str | None:
    """The day of the newest note that says the list's own condition for a task is met."""
    return next((day_of_note(n, year) for n in notes if MET.search(n)), None)


# ---------- the triage's files ----------

def lines_of(path: Path) -> list[dict]:
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        with contextlib.suppress(ValueError):
            if isinstance(row := json.loads(line), dict) and re.fullmatch(r"\d{4}-\d\d-\d\d", str(row.get("day"))):
                out.append(row)
    return out


def days_of(rows: list[dict]) -> list[dict]:
    """The days with a good reading. `web`: the addresses were read too."""
    by: dict[str, dict] = {}
    for r in rows:
        d = by.setdefault(r["day"], {"day": r["day"], "times": 0, "web": False})
        d["times"] += 1
        d["web"] = d["web"] or r.get("http_requests") is not None
    return [by[d] for d in sorted(by)]


def seen_on(folder: Path, causes: dict[str, dict], days: list[dict]) -> dict[str, set[str]]:
    """The days each cause was seen, from each day's list. A second reading of a day writes over the first one's list: a cause whose own count of days is
    higher than what is found was on such a day."""
    out = {fp: {c["first"], c["last"]} for fp, c in causes.items()}
    for path in folder.glob("????-??-??.md"):
        for fp in SEEN_LINE.findall(path.read_text(encoding="utf-8", errors="replace")):
            if fp in out:
                out[fp].add(path.stem)
    twice = [d["day"] for d in days if d["times"] > 1]
    for fp, c in causes.items():
        lost = [d for d in twice if c["first"] < d < c["last"] and d not in out[fp]]
        if 0 < len(lost) <= (c.get("days") or 0) - len(out[fp]):
            out[fp].update(lost)
    return out


def reading_of(places: Places, now: datetime) -> dict:
    last = {}
    with contextlib.suppress(OSError, ValueError):
        last = json.loads((places.harness / "triage" / "last_run.json").read_text())
    here = now.astimezone(IST)
    due = here.replace(hour=READ_AT[0], minute=READ_AT[1], second=0, microsecond=0)
    before = lambda t: due if due <= t else due - timedelta(days=1)  # noqa: E731
    at = datetime.fromisoformat(last["until_utc"]) if last.get("until_utc") else None
    off = (places.harness / "flags" / "evening_off").exists()
    return {"at": at and stamp(at.replace(microsecond=0)), "next": None if off else stamp(due if due > here else due + timedelta(days=1)),
            "late": at is None or at < before(here - timedelta(hours=LATE_H)), "failed": bool(last.get("failed_day")), "off": off,
            "waiting": any((places.harness / f"triage-for-handoff.{end}").exists() for end in ("md", "taken"))}


# ---------- a problem ----------

def lately_of(causes: list[dict], seen: list[str], days: list[dict]) -> tuple[str, int | None]:
    """Was it seen in one of the last three readings, and how many readings since did not see it (None: their silence says nothing)."""
    telling = {c["source"] for c in causes} - {BACKLOG}
    since = [d for d in days if d["day"] > seen[-1] and (telling != {SLOW} or d["web"])]
    quiet = len(since) if telling else None
    if seen[-1] in [d["day"] for d in days[-LATELY:]]:
        return "yes", quiet
    return ("no" if quiet is not None and quiet >= LATELY else "unknown"), quiet


def fix_of(ident: str, tasks: dict[str, dict], book, seen: list[str], days: list[dict]) -> dict | None:
    """The task that is to fix it: where it stands, the day its code went out, what its live check says, and what was seen after that day."""
    task = tasks.get(ident)
    if not task:
        return None
    checks = book.rows[ident]["checks"] if book and ident in book.rows else None
    push, out = checks and checks["push"], None
    if push and push["state"] == "pushed" and (push["at"] or push["by"]):
        out = parse(push["at"] or push["by"]).astimezone(IST).date().isoformat()
    # the reading of the day it went out still covers hours before it
    later = [d["day"] for d in days if out and d["day"] > out]
    return {"id": ident, "title": receipts.plain(task["title"]), "stands": task["state"], "push": push and push["state"], "out": out, "live": checks and checks["live"]["state"],
            "after": len(later), "again": [d for d in seen if out and d > out]}


def stands(entry: dict | None, fix: dict | None, lately: str, quiet: int | None, noted: list[str] = ()) -> str:
    if not fix or fix["stands"] != "done":
        if fix:
            return "doing" if fix["stands"] == "doing" else "open"
        # its words were written on the day it was closed, or before: seen in the last readings, it is not over
        return "open" if not entry or not entry["closed"] or entry["via"] else "back" if lately == "yes" else "closed"
    if fix["push"] in ("waits", "branch", "part"):
        return "made"
    if fix["live"] == "failed" or fix["again"] and lately == "yes":
        return "back"
    looked = fix["live"] == "seen"
    if any(fix["out"] and d > fix["out"] for d in noted):
        return "out"
    if fix["out"] and fix["after"] >= LATELY and (looked or fix["live"] in ("unneeded", "closed")) and (quiet is not None and quiet >= LATELY or looked and quiet is None):
        return "fixed"
    return "out"


def called(causes: list[dict], seen: dict[str, set[str]]) -> list[dict]:
    """The causes by name, the one seen on most days first."""
    by: dict[tuple[str, str], list[str]] = defaultdict(list)
    for c in causes:
        by[name_of(c.get("source"), c.get("label"), c.get("text"))].append(c["fp"])
    rows = [{"name": name, "kind": kind, "count": len(fps), "days": len(days := set().union(*(seen[f] for f in fps))), "last": max(days)} for (kind, name), fps in by.items()]
    return sorted(rows, key=lambda r: (-r["days"], -r["count"], r["name"]))


def problems_of(causes: dict[str, dict], seen: dict[str, set[str]], days: list[dict], entries: dict | None, tasks: dict | None, book) -> list[dict]:
    held: dict[str, list[dict]] = defaultdict(list)
    for fp, c in causes.items():
        if c.get("handled") != "noise":
            held[c.get("handled") or fp].append({**c, "fp": fp})
    # a fix whose live check failed goes on under the finding it led to
    before: dict[str, list[str]] = defaultdict(list)
    for ident in list(held):
        led = [t["id"] for t in book.rows[ident]["led_to"] if t["id"] in (entries or {})] if book and ident in book.rows else []
        if led and led[0] != ident:
            held[led[0]] += held.pop(ident)
            before[led[0]].append(ident)
    out, year = [], int(days[-1]["day"][:4]) if days else 0
    for ident, own in held.items():
        on = sorted(set().union(*(seen[c["fp"]] for c in own)))
        lately, quiet = lately_of(own, on, days)
        task = ident if own[0].get("handled") else None
        entry = (entries or {}).get(ident)
        listed = ident.startswith("B-")
        target = entry["via"] if entry else None if listed else task
        fix = fix_of(target, tasks or {}, book, on, days) if target else None
        names = called(own, seen)
        notes = entry["notes"] if entry else []
        noted = sorted({d for n in notes for d in noted_in(n, year) if days and days[0]["day"] <= d} - set(on))
        # what the list calls fixed and stands on it still: it did not hold when the fault was seen after it went out
        named = [m[1] for n in reversed(notes) if (m := FIXED_IN.match(n)) and m[1] not in (target, *before[ident])]
        tried = [f for i in [*before[ident], *named] if (f := fix_of(i, tasks or {}, book, on, days) or {"id": i, "title": i, "out": None}) and (i in before[ident] or f["out"] and max(on + noted) > f["out"])]
        lost = task and (listed and entries is None or not (listed and entry and not target) and (tasks is None or book is None))
        out.append({"id": ident, "task": task, "title": (entry and entry["title"]) or (f"A new kind of warning: {fix['title']}" if fix and f"“{CATCH_ALL}”" in names[0]["name"] else names[0]["name"]),
                    "state": "new" if not task else "unknown" if lost else stands(entry, fix, lately, quiet, noted), "lately": lately, "quiet": quiet, "first": on[0], "last": on[-1], "seen": on, "noted": noted,
                    "causes": names, "fix": fix, "before": [{k: f[k] for k in ("id", "title", "out")} for f in tried],
                    "entry": entry and {**entry, "newest": newest_of(notes, year), "brief": told(entry["what"] or "") or None, "met": met_in(notes, year), "done": [i for i in dict.fromkeys(re.findall(TASK, entry["trigger"] or "")) if (tasks or {}).get(i, {}).get("state") == "done"]}})
    return sorted(out, key=lambda p: (p["last"], len(p["seen"]), p["id"]), reverse=True)


def noise_of(causes: dict[str, dict], seen: dict[str, set[str]], days: list[dict]) -> list[dict]:
    """`failing`: a check that one of the last readings still found not passed. No fault was found, but what it asks for is still not so."""
    by: dict[tuple[str, str], list[str]] = defaultdict(list)
    for fp, c in causes.items():
        if c.get("handled") == "noise":
            by[name_of(c.get("source"), c.get("label"), c.get("text"))].append(fp)
    rows = [{"name": name, "kind": kind, "count": len(fps), "seen": (on := sorted(set().union(*(seen[f] for f in fps)))), "last": on[-1],
             "failing": kind == "check" and name.endswith("did not pass") and on[-1] in [d["day"] for d in days[-LATELY:]]} for (kind, name), fps in by.items()]
    return sorted(rows, key=lambda r: (len(r["seen"]), r["last"], r["name"]), reverse=True)


def alerts_data(places: Places, now: datetime | None = None, seen: str | None = None) -> dict:
    """`seen` is what the page already has: when that is still so, only that is said."""
    now = now or datetime.now(timezone.utc)
    folder = places.harness / "triage"
    causes, days = json.loads((folder / "seen.json").read_text(encoding="utf-8")), days_of(lines_of(folder / "runs.jsonl"))
    unread, entries, tasks, book = [], None, None, None
    try:
        entries = entries_of((places.plan.parent / "BACKLOG.md").read_text(encoding="utf-8"))
    except OSError:
        unread.append("list")
    try:
        tasks = {t["id"]: t for t in plan.rows_of(plan.read(places.plan)[0], now)}
    except (OSError, ValueError, KeyError, TypeError):
        unread.append("plan")
    try:
        book = receipts.book_of(places.db, places.plan, now)[1] if tasks is not None else None
    except (OSError, ValueError, KeyError, sqlite3.Error):
        unread.append("fixes")
    on = seen_on(folder, causes, days)
    got = {"read": reading_of(places, now), "days": [{"day": d["day"]} for d in days], "problems": problems_of(causes, on, days, entries, tasks, book), "noise": noise_of(causes, on, days), "unread": unread}
    mark = hashlib.sha256(json.dumps(got, sort_keys=True).encode()).hexdigest()[:16]
    head = {"now": stamp(now), "seen": mark}
    return {**head, "same": True} if seen == mark else {**head, **got}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="What broke in production and what became of it, as JSON (read-only).")
    ap.add_argument("--harness", type=Path, default=night.DB.parent.parent)
    ap.add_argument("--plan", type=Path, default=plan.STATE)
    ap.add_argument("--count", action="store_true", help="only how many problems stand where")
    args = ap.parse_args(argv)
    try:
        data = alerts_data(Places(args.harness, args.plan, args.harness / "logs" / "harness.db"))
    except (OSError, ValueError) as exc:
        print(f"alerts: {exc}", file=sys.stderr)
        return 1
    json.dump(Counter(p["state"] for p in data["problems"]) if args.count else data, sys.stdout, ensure_ascii=False, indent=1)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
