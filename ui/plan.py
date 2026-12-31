#!/usr/bin/env python3
"""What is in progress, what can start, what waits and for what: the Tasks page. Read-only, from the planning file;
only how far a task in progress is comes from the log, as its newest summary says it.

    python3 ui/plan.py                # the whole plan
    python3 ui/plan.py --id WEB-41    # one task

The planning file is the product's STATE.json; which task can start follows the product's own rule for it (AGENTS.md, step 2, as
its phase_brief.py reads it). The rules are in RULES.md; change both together.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import night
from night import stamp

STATE = Path(__file__).resolve().parents[2] / "StockAgent" / "docs" / "planning" / "PI-2026-09" / "STATE.json"
IST = timezone(timedelta(hours=5, minutes=30))
IN_HAND = ("in_progress", "changes_requested", "review_required")
AGAIN_S = 0.3              # the file is written while it is read: once more, a moment later

MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
DAY = r"(\d{1,2}) (" + "|".join(MONTHS) + r")[a-z]*"
# what holds a task until a day: only these words do, any other date in a reason holds nothing
HELD = re.compile(rf"\b(?:not before|no earlier than|not\b[^.()]{{0,60}}\buntil)\s+(?:[a-z]{{3}} )?{DAY} (\d{{4}})(?:,? (\d\d):(\d\d))?", re.I)
# the reason begins with the owner, not in brackets, not in a later sentence, but for "WEB-0 is done. Waits for the owner …";
# "Owner, 3 Mar 2027 ("yes"): …" says who decided it and when, and asks nothing
OWNERS = re.compile(rf"^(?:[^.:]{{1,60}} (?:is|are) done\. )?(?:(?:waits?|starts?|needs?|blocked)\b[^.()]*?\bthe owner\b"
                    rf"|(?:the )?owner\b(?!,? (?:on )?{DAY}(?: \d{{4}})?(?:[^:.()]|\([^()]*\))*:))", re.I)
# the owner put it off, so it asks nothing of them now
PUT_OFF = re.compile(r"\bthe owner (?:deferred|put (?:it|this|them) off)\b|\bdo not ask again\b", re.I)
LAST = re.compile(rf"(?:\bdeadline |^by )(?:[a-z]{{3}} )?{DAY}(?: (\d{{4}}))?", re.I)
# a day that was put later: "deadline now 2027-01-15", "deadline 8 Jan 2027", "Extended to Thu 31 Dec 2026"
LATER = re.compile(rf"(?:\bdeadline (?:now )?|\bextended to )(?:(\d{{4}})-(\d\d)-(\d\d)|(?:[a-z]{{3}} )?{DAY} (\d{{4}}))", re.I)
# the autopilot's note may name a task by its number alone, "024", or a row of them, "076 to 090"
NUMBER = re.compile(r"(?<![\w,.:-])(\d{3})(?: to (\d{3}))?(?![\w:-]|[.,]\d)")
# the card that took over what a live check found
CARD = re.compile(r"\bcard ([A-Z][A-Z\d]*(?:-[A-Z\d]+)*-\d+)")
# a check that begins with the owner is theirs to make: "Needs eyes, the owner: …", "The owner runs …", not "The owner's page shows …"
THEIRS = re.compile(r"^(?:needs?\b[^.:;(]{0,20}\bthe owner|the owner)\b(?!['’])", re.I)


class NotFound(Exception):
    pass


def day_of(d: str, month: str, year: str | int) -> date | None:
    try:
        return date(int(year), MONTHS[month.lower()[:3]], int(d))
    except ValueError:
        return None


def held_until(reason: str) -> datetime | None:
    m = HELD.search(reason or "")
    day = m and day_of(*m.group(1, 2, 3))
    try:
        return datetime(day.year, day.month, day.day, int(m[4] or 0), int(m[5] or 0), tzinfo=IST) if day else None
    except ValueError:
        return None


def last_day(due: str | None, today: date) -> str | None:
    """The day of "deadline Fri 18 Dec"; with no year in it, the one nearest to today."""
    m = LAST.search(due or "")
    if not m:
        return None
    found = [d for y in ([m[3]] if m[3] else [today.year - 1, today.year, today.year + 1]) if (d := day_of(m[1], m[2], y))]
    return min(found, key=lambda d: abs(d - today)).isoformat() if found else None


def put_later(check: dict, last: str | None) -> str | None:
    """The last day, moved to the newest one that the check's own record sets; never to an earlier one."""
    days = [last] if last else []
    for text in (check.get("extended"), check.get("progress_note")):
        for m in LATER.finditer(text if isinstance(text, str) else ""):
            try:
                day = date(int(m[1]), int(m[2]), int(m[3])) if m[1] else day_of(m[4], m[5], m[6])
            except ValueError:
                day = None
            if day:
                days.append(day.isoformat())
    return max(days, default=None)


def run_until(task: dict, now: datetime) -> datetime | None:
    """When a background run that nobody watches is looked at again; None: it has ended, its time has come, or there is none."""
    wait = task.get("waits_for_run")
    try:
        late = datetime.strptime(wait["look_at"], "%Y-%m-%d %H:%M").replace(tzinfo=IST)
        return None if now >= late or Path(wait["done_file"]).expanduser().exists() else late
    except (KeyError, TypeError, ValueError, OSError, RuntimeError):
        return None


def lane_of(task: dict) -> str | None:
    said = str(task.get("lane") or task.get("review_lane") or "")
    return "decision" if re.match(r"decision[ _]path", said) else "light" if said.startswith("light") else None


def names(ident: str, text: str) -> int:
    """Where a text names a task, -1: nowhere. "WEB-30" and "WEB-3-W1" do not name WEB-3."""
    m = re.search(rf"(?<![\w-]){re.escape(ident)}(?![\w]|-\w)", text or "")
    return m.start() if m else -1


def speaks_of(ident: str, text: str) -> bool:
    """As `names`, and by its watches too: what is said of WEB-3-W1 belongs to WEB-3."""
    return bool(re.search(rf"(?<![\w-]){re.escape(ident)}(?:-[A-Z]\d+)?(?![\w]|-\w)", text or ""))


def sorted_out(tasks: list[dict], now: datetime) -> dict[str, dict]:
    """Of each task: its place (`state`), why it waits, what it still needs, and what it comes after."""
    status = {t["id"]: t.get("status") for t in tasks}
    scope = {t["id"]: t.get("scope") for t in tasks}
    left = lambda t: [d for d in t.get("depends_on") or [] if status.get(d) != "done"]  # noqa: E731
    in_hand = [t for t in tasks if t.get("status") in IN_HAND and not run_until(t, now)]
    free = [t for t in tasks if t.get("status") == "todo" and t.get("scope") == "planned" and not left(t) and not run_until(t, now)]
    live = {t["id"] for t in in_hand + free}
    after = lambda t: [i for i in t.get("comes_after") or [] if i in live]  # noqa: E731
    holds = bool(in_hand) or any(not after(t) for t in free)          # an order that would stop everything holds nothing
    out = {}
    for t in tasks:
        ident, reason, needs, behind = t["id"], t.get("blocked_reason") or "", left(t), []
        until, place, why = None, "waits", None
        if t.get("status") == "done":
            place, needs = "done", []
        elif t.get("scope") != "planned" and t.get("status") not in IN_HAND:
            place = "aside"
        elif until := run_until(t, now):
            why = "run"
        elif t.get("status") in IN_HAND:
            place = "doing"
        elif needs:
            why = "stuck" if any(d not in status or (scope[d] != "planned" and status[d] not in IN_HAND) for d in needs) else "task"
        elif t.get("status") == "blocked" and OWNERS.match(reason):
            why = "later" if PUT_OFF.search(reason) else "you"
        elif (until := held_until(reason)) and (until > now or t.get("status") == "blocked"):
            why = "date" if until > now else "past"
        elif t.get("status") != "todo":
            why, until = "said", None
        elif holds and after(t):
            why, behind = "turn", after(t)
        else:
            place = "next"
        out[ident] = {"state": place, "why": why and {"kind": why, **({"until": stamp(until)} if until else {})}, "needs": needs, "after": behind}
    return out


def hang(places: dict[str, dict]) -> None:
    """Each waiting task hangs under one of those it waits for, the last of them to come, so it is drawn and counted once."""
    def above(i: str) -> list[str]:
        p = places[i]
        if not p["why"]:
            return []
        if p["why"]["kind"] == "task":
            return [d for d in p["needs"] if d in places]
        # in its turn: under another that waits too; one after what can run now stands for itself
        return [d for d in p["after"] if places[d]["why"]]

    def depth(i: str, seen: tuple = ()) -> int:
        return 0 if i in seen else 1 + max((depth(d, (*seen, i)) for d in above(i)), default=0)

    for i, p in places.items():
        p["under"] = max(above(i), key=depth, default=None)
        p["behind"] = 0
    for i, p in places.items():
        path, up = [i], p["under"]
        while up and up not in path:
            path.append(up)
            up = places[up]["under"]
        if up == i:                          # a circle: it is drawn from here
            p["under"] = None
            path = [i]
        for j in path[1:]:
            places[j]["behind"] += 1


def named_first(ready: list[str], note: str) -> str | None:
    """The task that can start and that the note names first, by its name or by its number alone; None: none, or it may be either of two."""
    at = [(names(i, note), [i]) for i in ready if names(i, note) >= 0]
    number = {i: int(m[1]) for i in ready if (m := re.search(r"-(\d+)$", i))}
    for m in NUMBER.finditer(note):
        low, high = int(m[1]), int(m[2] or m[1])
        inside = sorted((i for i in number if low <= number[i] <= high), key=lambda i: number[i])
        if inside:
            at.append((m.start(), [i for i in inside if i.rsplit("-", 1)[0] != inside[0].rsplit("-", 1)[0]] and inside or inside[:1]))
    first = min(at, key=lambda x: x[0], default=(0, []))[1]
    return first[0] if len(first) == 1 else None


def comes_next(state: dict, places: dict[str, dict]) -> dict | None:
    """The task that should start next: the one the autopilot's own hint or note names first, else the first in the file."""
    ready = [i for i, p in places.items() if p["state"] == "next"]
    note = state.get("next_phase") or ""
    named = state.get("next_task") if state.get("next_task") in ready else named_first(ready, note)
    return {"id": named or ready[0], "named": bool(named)} if ready else None


def checks_of(state: dict, now: datetime) -> list[dict]:
    today = now.astimezone(IST).date()
    rows = []
    for c in state.get("pending_production_checks") or []:
        if c.get("status") != "pending":
            continue
        first = last_day(c.get("due_ist"), today)
        last = put_later(c, first)
        rows.append({"id": c.get("id"), "task": c.get("story"), "last": last, "moved": last != first, "due": c.get("due_ist"), "check": c.get("check"),
                     "timed": bool(c.get("due_ist")), "yours": bool(THEIRS.match(c.get("check") or ""))})
    return sorted(rows, key=lambda c: (c["last"] is None, c["last"] or ""))


def when(event: dict) -> tuple[str, str]:
    """The file holds its record in two orders, so an event's place is its day and the run it names ("autopilot 1223-1854-p15"), if any."""
    day, run = event.get("date") or "", re.search(r"\bautopilot (\d\d)(\d\d)-(\d{4})\b", event.get("event") or "", re.I)
    if not run or not re.match(r"\d{4}-\d\d", day):
        return day, ""
    year = int(day[:4]) - (run[1] == "12" and day[5:7] == "01")       # a run of New Year's Eve told on New Year's Day
    return day, f"{year}-{run[1]}-{run[2]} {run[3]}"


def told(state: dict, ident: str) -> list[dict]:
    """What the file's own record says of a task, newest first."""
    rows = sorted((h for h in state.get("history") or [] if speaks_of(ident, h.get("event"))), key=when, reverse=True)
    return [{"date": h.get("date"), "text": h.get("event")} for h in rows]


def ended(db: Path | None) -> dict[str, dict]:
    """Of each task how far it is, in the words its newest summary's title ends with, and when that was written. Empty when the log cannot be read:
    the plan is shown without it."""
    if not db:
        return {}
    out: dict[str, dict] = {}
    try:
        with contextlib.closing(night.connect(db)) as log:
            for ts, title, story in log.execute("SELECT ts, title, story FROM summaries ORDER BY ts, rowid"):
                text = night.ends_as(title)
                out[night.task_of({"title": title or "", "story": story})] = {"text": text, "at": ts} if text else None
    except sqlite3.Error:
        return {}
    return {k: v for k, v in out.items() if v}


def card_of(task: dict, there) -> str | None:
    """The card that a failed live check says took it over; None when it names none of the file's."""
    seen = (task.get("production_verification") or {}).get("evidence")
    card = CARD.search(seen) if isinstance(seen, str) else None
    return card[1] if card and card[1] in there else None


def rows_of(state: dict, now: datetime, ends: dict[str, dict] | None = None) -> list[dict]:
    places = sorted_out(state["tasks"], now)
    hang(places)
    out = []
    for t in state["tasks"]:
        row = {"id": t["id"], "title": t.get("title") or t["id"], "status": t.get("status"), "scope": t.get("scope"), "priority": t.get("priority"),
               "lane": lane_of(t), "live": (t.get("production_verification") or {}).get("status"), **places[t["id"]]}
        if row["state"] != "done":
            row.update(reason=t.get("blocked_reason"), note=t.get("sequencing_note"))
        if row["state"] == "done" and row["live"] == "failed":
            seen = (t.get("production_verification") or {}).get("evidence")
            row.update(live_said=seen, card=card_of(t, places))
        if row["state"] == "doing":
            row["ends"] = (ends or {}).get(t["id"])
            row["latest"] = next((h for h in told(state, t["id"]) if names(t["id"], h["text"]) == 0), None)
        out.append(row)
    return out


def plan_of(state: dict, now: datetime, ends: dict[str, dict] | None = None) -> dict:
    tasks = rows_of(state, now, ends)
    there = {t["id"] for t in tasks}
    return {"said": state.get("next_phase") or None, "active": state.get("active_task") or None, "next": comes_next(state, {t["id"]: t for t in tasks}), "tasks": tasks,
            # what to look at is read in the task; a check whose task is not in the file has no other place to say it
            "checks": [{k: v for k, v in c.items() if k != "due" and (k != "check" or c["task"] not in there)} for c in checks_of(state, now)]}


_main: dict[Path, tuple[str, dict, float]] = {}        # the last copy of main that was read, by the name git gives its content


def git(folder: Path, *args: str) -> str | None:
    """What git says; None when it cannot: no repository, no such branch."""
    try:
        run = subprocess.run(["git", "-C", str(folder), *args], capture_output=True, text=True, timeout=10, env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"})
        return run.stdout if run.returncode == 0 else None
    except (OSError, subprocess.TimeoutExpired):
        return None


def whole(text: str) -> dict:
    state = json.loads(text)
    if not (isinstance(state, dict) and isinstance(state.get("tasks"), list)):
        raise ValueError("no list of tasks")
    return state


def current(path: Path) -> tuple[dict, float, str | None]:
    """The plan, when it changed, and the branch it is of when that is not main. A story's branch holds the plan as it was when the
    story began, so while one is checked out main's copy is read from git; on main the file itself is, also what is not committed yet."""
    branch = (git(path.parent, "symbolic-ref", "--short", "-q", "HEAD") or "").strip() or (git(path.parent, "rev-parse", "--short", "HEAD") or "").strip()
    if branch in ("", "main"):
        return *read_file(path), None
    of = (git(path.parent, "rev-parse", "--verify", "-q", f"main:./{path.name}") or "").strip()
    if of:
        kept = _main.get(path)
        if kept and kept[0] == of:
            return kept[1], kept[2], None
        text, at = git(path.parent, "cat-file", "blob", of), (git(path.parent, "log", "-1", "--format=%ct", "main", "--", path.name) or "").strip()
        try:
            _main[path] = (of, whole(text or ""), float(at))
            return *_main[path][1:], None
        except ValueError:
            pass
    return *read_file(path), branch


def read(path: Path) -> tuple[dict, float]:
    return current(path)[:2]


def read_file(path: Path) -> tuple[dict, float]:
    for last in (False, True):
        changed = path.stat().st_mtime
        try:
            return whole(path.read_text(encoding="utf-8")), changed
        except ValueError:
            if last:
                raise
            time.sleep(AGAIN_S)
    raise AssertionError


def plan_data(path: Path = STATE, seen: str | None = None, now: datetime | None = None, db: Path | None = None) -> dict:
    """`seen` is what the page already has: when that is still so, only that is said."""
    now = now or datetime.now(timezone.utc)
    state, changed, branch = current(path)
    got = plan_of(state, now, ended(db))
    # of what it says, not of the file: a date can come while the file stays as it is
    mark = hashlib.sha256(json.dumps(got).encode()).hexdigest()[:16]
    head = {"now": stamp(now), "changed_at": stamp(datetime.fromtimestamp(changed, timezone.utc)), "seen": mark, "branch": branch}
    return {**head, "same": True} if seen == mark else {**head, **got}


def said(decision) -> str:
    """One of the owner's decisions, with their own words when the file has them apart."""
    return f"{decision.get('decision') or ''} (“{decision['words']}”)".strip() if isinstance(decision, dict) and decision.get("words") else str(decision)


def task_data(path: Path, ident: str, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    state, _ = read(path)
    rows = {t["id"]: t for t in rows_of(state, now)}
    if ident not in rows:
        raise NotFound(ident)
    row, task = rows[ident], next(t for t in state["tasks"] if t["id"] == ident)
    short = lambda i: {k: rows[i][k] for k in ("id", "title", "state", "scope")} if i in rows else {"id": i, "title": None, "state": None, "scope": None}  # noqa: E731
    decided = task.get("owner_decisions") or []
    return {**row, "reason": task.get("blocked_reason"), "note": task.get("sequencing_note"), "points": task.get("points"), "origin": task.get("origin"),
            "live_said": (task.get("production_verification") or {}).get("evidence"),
            "decided": [said(d) for d in (decided if isinstance(decided, list) else [decided])],
            "waits_for": [short(i) for i in [*row["needs"], *row["after"]]],
            "holds": [short(i) for i, t in rows.items() if t["state"] == "waits" and ident in [*t["needs"], *t["after"]]],
            "checks": [c for c in checks_of(state, now) if c["task"] == ident], "history": told(state, ident)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="The plan, or one task of it, as JSON (read-only).")
    ap.add_argument("--plan", type=Path, default=STATE)
    ap.add_argument("--id")
    args = ap.parse_args(argv)
    try:
        data = task_data(args.plan, args.id) if args.id else plan_data(args.plan)
    except NotFound:
        print(f"plan: {args.id} is not in the planning file", file=sys.stderr)
        return 1
    except (OSError, ValueError) as exc:
        print(f"plan: {exc}", file=sys.stderr)
        return 1
    json.dump(data, sys.stdout, ensure_ascii=False, indent=1)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
