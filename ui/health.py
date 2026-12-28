#!/usr/bin/env python3
"""Is the machine all right: the Health page. Read-only, from the box's own logs and the runner's.

    python3 ui/health.py --harness /home/coder/project/autopilot

The rules are in RULES.md; change both together. How the box's logs are read (what a restart is, which events hold the autopilot) is not
written again here: it is the harness's own box_events.py, box_health.py and taskguard.py.
"""
from __future__ import annotations

import argparse
import bisect
import contextlib
import functools
import json
import os
import re
import sqlite3
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
for folder in (HERE, HERE.parent):
    if str(folder) not in sys.path:
        sys.path.append(str(folder))

import night  # noqa: E402
import receipts  # noqa: E402

try:                       # the harness's own readers, beside this folder: without them this page says so, and the others go on
    import box_events
    import box_health
    import taskguard
    LACKS = None
except ImportError as exc:
    LACKS = exc

IST = night.IST
MB = 1_048_576
SLOT_MIN = 15              # a day is drawn in quarters of an hour
SLOTS = 24 * 60 // SLOT_MIN
BIGGEST = 3                # what was largest at a peak
RUN_ON_S = 600             # starts refused this soon after each other are one event
WARNS_S = 600              # the monitor gives one warning in ten minutes at most
LOOKS_S = 120              # it looks once a minute: within two it has seen what lasts, or missed it
DEPLOY_H = 48              # a session's word on a push comes at most this long after it
RESTART_WORDS = re.compile(r"last_sample_before=\[(\S+) .*?\banon=(\d+)MB")
MEASURE = re.compile(r"\b(tasks|anon|count|code)=(\d+)")
GUARD = re.compile(r"(\d{4}-\d\d-\d\d) (\d\d:\d\d):(\d\d) IST  (?:SAMPLE|HIGH) tasks=(\d+) anon=(\d+)MB(?:.*?\brefused=(\d+))?(?:.*? top: (.*))?")
RUNNER = re.compile(r"(\d{4}-\d\d-\d\d \d\d:\d\d) IST  (.*)")
# the daily line that box_health.py keeps: the only record of a day whose samples are gone
DAILY = re.compile(r"### Box health (\d{4}-\d\d-\d\d) \(IST day\) · peak anon ([\d,]+) MB at (\d\d:\d\d) IST \(([\d,]+) samples?\b")
WARN = re.compile(r"ANON_WARN_MB:-(\d+)")
LIVE = re.compile(r"\bdeploy(?:s|ed|ment)?\b|/health\b|\bwent live\b", re.I)
CAME_UP = re.compile(r"\bwent live\b|\bdeploy(?:ment)? OK\b|\bsuccess\b|\bsucceeded\b|\bdeployed\b|\bhealthy\b|\bis live\b", re.I)
OTHER = re.compile(r"\b(?:push|deploy)\w*\s+(?:of|for|at)\b|\b\d\d:\d\d\s+(?:IST\s+)?(?:push|deploy)", re.I)      # a sentence that tells of a push of its own
RUNS_ON = re.compile(r"\n[ \t]+(?![-*] )")          # a line that goes on with the one before
REFUSED = re.compile(r"(\d[\d,]*) \(starts refused\)")
NOT_YET = re.compile(r"\bnot\b|\bfail(?:s|ed|ure)?\b|\bwaiting\b|\bred\b|\bcrash", re.I)


class Places:
    """Where the logs lie. Everything is read, nothing is written."""

    def __init__(self, harness: Path, box: Path | None = None, owner_log: Path | None = None, cgroup: Path = Path("/sys/fs/cgroup"), disk: Path | None = None,
                 product: Path | None = None):
        self.box = box or Path(os.path.expanduser("~/devbox"))
        self.memory, self.events, self.monitor = self.box / "mem.log", self.box / "events.log", self.box / "memlog.sh"
        self.guard = harness / "taskguard" / "guard.log"
        self.guard_events = harness / "taskguard" / "events.log"
        self.runner = harness / "autopilot.log"
        self.seen = harness / "box-events.json"
        self.db = harness / "logs" / "harness.db"
        self.owner_log = owner_log or harness.parent / "SESSION_LOG.md"
        self.cgroup, self.disk = cgroup, disk or self.box
        self.product = product or harness.parent / "StockAgent"          # the repository that is pushed


def ist(day: str, clock: str) -> int:
    return int(datetime.fromisoformat(f"{day}T{clock}").replace(tzinfo=IST).timestamp())


OFFSET_S, DAY_S = 19_800, 86_400          # the owner's clock runs 5 h 30 ahead and is never changed, so a sample's day is a division


@functools.lru_cache(maxsize=4096)
def named_day(n: int) -> str:
    return (date(1970, 1, 1) + timedelta(days=n)).isoformat()


def day_of(when: float) -> str:
    return named_day(int((when + OFFSET_S) // DAY_S))


def begin(day: str) -> int:
    return ist(day, "00:00")


def at(when: float) -> str:
    return night.stamp(datetime.fromtimestamp(when, timezone.utc))


def slot(when: float) -> int:
    return int((when + OFFSET_S) % DAY_S // (SLOT_MIN * 60))


# --- what is largest, in words -----------------------------------------------------------------

def name_of(command: str) -> str:
    """A process by what it is to the owner. The monitor cuts a command at 110 characters, so a name can be cut too."""
    if m := re.search(r"--remote-control (.+)", command):
        return "Claude, " + m[1].split(" · ")[0].strip()
    if "claude" in command.split(" ")[0]:
        return "A Claude chat"
    if "code-server" in command:
        return "The editor"
    if "pytest" in command:
        return "A test run"
    if re.search(r"chrom(e|ium)", command, re.I):
        return "A test browser"
    words = command.split()
    script = next((w for w in words[1:] if not w.startswith("-")), "")
    if script and re.match(r"(?:python[\d.]*|node|bash|sh)$", os.path.basename(words[0])):
        return "The script " + os.path.basename(script)[:50]
    return " ".join(os.path.basename(w) for w in (words[:1] + [script])).strip()[:60]


HOLDERS = {"claude chat": "Claude chats", "claude link": "The links to the Claude app", "editor": "The editor", "box scripts": "The machine's own scripts"}


def holder(name: str) -> str:
    return HOLDERS.get(name) or ("A test browser" if re.match(r"chrom", name) else "A test run" if "pytest" in name else name)


def sums(pairs) -> list[dict]:
    """The same name counts once, the largest first."""
    got: dict[str, int] = {}
    for name, n in pairs:
        got[name] = got.get(name, 0) + n
    return [{"name": k, "n": n} for k, n in sorted(got.items(), key=lambda x: -x[1])[:BIGGEST] if n]


# --- the samples ---------------------------------------------------------------------------------

@functools.lru_cache(maxsize=4)
def read_memory(path: Path, size: int, changed: int) -> list[tuple]:
    """[(when, processes MB, all MB, file cache MB, its process lines)], a sample a minute."""
    found, lines = [], []
    for line in path.read_bytes().decode("utf-8", "replace").split("\n"):
        if line.startswith("== "):
            m = box_health.SAMPLE.match(line)
            when = box_health.epoch(m[1]) if m else None
            lines = []
            if when is not None:
                rest = {k: int(v) for k, v in re.findall(r"\b(cur|file)=(\d+)MB", line)}
                found.append((when, int(m[2]), rest.get("cur"), rest.get("file"), lines))
        elif line.strip():
            lines.append(line)
    return found


@functools.lru_cache(maxsize=4)          # the older of the two files never changes
def read_guard(path: Path, size: int, changed: int) -> list[tuple]:
    """[(when, tasks, processes MB, who held them, starts refused since the box began)], a sample a minute, closer while the count is high."""
    found = []
    for line in path.read_bytes().decode("utf-8", "replace").split("\n"):
        if m := GUARD.match(line):
            found.append((ist(m[1], m[2]) + int(m[3]), int(m[4]), int(m[5]), m[7] or "", m[6] and int(m[6])))
    return found


def first_line(path: Path) -> str:
    with path.open(errors="replace") as f:
        return f.readline()


def whole(reader, path: Path) -> list[tuple]:
    stat = path.stat()
    return reader(path, stat.st_size, stat.st_mtime_ns)


def memory_by(lines: list[str]) -> list[dict]:
    pairs = []
    for line in lines:
        words = line.split(None, 2)
        if len(words) == 3 and words[0].isdigit():
            pairs.append((name_of(words[2]), int(words[0]) // 1024))
    return sums(pairs)


def tasks_by(top: str) -> list[dict]:
    return sums((holder(m[1].strip()), int(m[2])) for m in re.finditer(r"(.+?)=(\d+)(?:, |$)", top))


def refusals(guard: list[tuple], begun: bool) -> list[dict]:
    """When the process limit itself was reached: the box counts the starts it refused, from 0 at every restart. `begun`: the log is whole from
    the day the guard was first switched on, so that what was counted by then is told on that day, as before it."""
    found, was = [], None
    for when, _, _, _, count in guard:
        if count is None:
            continue
        more = count - was if was is not None and count >= was else count
        if more and (was is not None or begun):
            if found and when - found[-1]["last"] <= RUN_ON_S:
                found[-1] |= {"refused": found[-1]["refused"] + more, "last": when}
            else:
                found.append({"at": at(when), "kind": "limit", "seen": True, "refused": more, "before": was is None, "last": when})
        was = count
    return [{k: v for k, v in one.items() if k != "last"} for one in found]


def unwarned(memory: list[tuple], guard: list[tuple], happened: list[dict], daily: dict, warn: int | None, first: int | None, now: float) -> list[dict]:
    """Memory over the warning line, and no warning of the monitor: it looks once a minute, and the guard can look in between. One event for readings
    within ten minutes of each other on one day. `first`: when the log of warnings begins; before it none can be missed."""
    if not warn or first is None:
        return []
    warnings = [(night.parse(e["at"]).timestamp(), e["line"]) for e in happened if e["kind"] == "memory"]
    lines = {day_of(t): line for t, line in warnings if line}          # as the page draws a day: by the line its own warning tells of
    lowest, runs = min([warn, *lines.values()]), []
    every = sorted([(x[0], x[1]) for x in memory] + [(x[0], x[2]) for x in guard])
    for when, mb in every:
        if mb <= lowest or when < first:
            continue
        day = day_of(when)
        if mb <= lines.get(day, warn):
            continue
        if runs and when - runs[-1][-1][0] <= WARNS_S and day_of(runs[-1][-1][0]) == day:
            runs[-1].append((when, mb))
        else:
            runs.append([(when, mb)])
    found = []
    for run in runs:
        (begun, _), (ended, _) = run[0], run[-1]
        day = day_of(begun)
        if now - ended <= LOOKS_S or any(begun - WARNS_S <= t <= ended + LOOKS_S for t, _ in warnings):
            continue
        top, line, own = max(run, key=lambda x: x[1]), lines.get(day, warn), daily.get(day)
        # it was over the line for less than the time between the nearest readings that were not
        before = next((t for t, mb in reversed(every[:bisect.bisect_left(every, (begun, 0))]) if mb <= line), None)
        after = next((t for t, mb in every[bisect.bisect_right(every, (ended, 1e9)):] if mb <= line), None)
        found.append({"at": at(top[0]), "kind": "over", "seen": True, "memory": top[1], "line": line, "within_s": after - before if before and after else None,
                      "monitor_day": int(own[2].replace(",", "")) if own else None,          # the monitor's log keeps a few days, the daily line its highest
                      "monitor": max((x[1] for x in memory if begun - LOOKS_S <= x[0] <= ended + LOOKS_S), default=None)})
    return found


def with_incidents(found: list[dict], folder: Path) -> list[dict]:
    """The same with what the written incidents say (`20261130-0703-….md`): the guard's log is replaced every few weeks, and they stay."""
    written = []
    for path in sorted(folder.glob("*.md")) if folder.exists() else ():
        name, count = re.match(r"(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d)-", path.name), REFUSED.search(path.read_text(errors="replace"))
        if name and count:
            y, m, d, hour, minute = name.groups()
            written.append({"at": at(ist(f"{y}-{m}-{d}", f"{hour}:{minute}")), "kind": "limit", "seen": True, "refused": int(count[1].replace(",", "")), "before": False})
    counts = {w["refused"] for w in written}
    kept = [e for e in found if not (e["before"] and e["refused"] in counts)]          # the same starts, at a time that is known better
    of = {day_of(night.parse(e["at"]).timestamp()) for e in kept}
    return kept + [w for w in written if day_of(night.parse(w["at"]).timestamp()) not in of]


def by_day(samples: list[tuple], value: int) -> dict[str, dict]:
    """Of each IST day the highest sample and the highest of each quarter of an hour."""
    days: dict[str, dict] = {}
    for one in samples:
        day = days.setdefault(day_of(one[0]), {"top": one, "slots": [None] * SLOTS, "n": 0})
        day["n"] += 1
        if one[value] > day["top"][value]:
            day["top"] = one
        i = slot(one[0])
        day["slots"][i] = max(one[value], day["slots"][i] or 0)
    return days


# --- events ----------------------------------------------------------------------------------------

KIND = {"BOOT": "restart", "OOM_KILL": "killed", "ANOMALY": "memory", "TASK_KILL": "stopped", "TASK_LIMIT": "full", "RC_EXIT": "link"}


def told(ev: box_events.Event, unseen: set[str]) -> dict:
    figures = {k: int(v) for k, v in MEASURE.findall(ev.text)}
    got = {"at": at(ev.when), "kind": KIND[ev.kind], "seen": ev.key not in unseen}
    if ev.kind == "BOOT":
        if m := RESTART_WORDS.search(ev.text):
            last = box_health.epoch(m[1])
            # a line of a monitor that began later tells of a sample after the restart
            if last is not None and last <= ev.when + box_events.SAME_RESTART_S:
                got |= {"gap_s": max(0, ev.when - last), "memory": int(m[2])}
    elif ev.kind == "ANOMALY":
        line = re.search(r"> (\d+)MB", ev.text)
        got |= {"memory": figures.get("anon"), "line": int(line[1]) if line else None}
    elif ev.kind in ("TASK_KILL", "TASK_LIMIT"):
        got |= {"tasks": figures.get("tasks")}
        if ev.kind == "TASK_LIMIT":
            got["warning"] = not box_events.holds(ev)          # nothing was refused: it holds nothing
    return got


def events_of(places: Places) -> tuple[list[box_events.Event], set[str]]:
    """Every event, a restart once, oldest first; and the keys of those that hold the autopilot until they are seen."""
    events = box_events.parse(places.events.read_bytes())
    if not events:
        raise ValueError("it holds no event line")
    if places.guard_events.exists():
        events += box_events.parse(places.guard_events.read_bytes())
    events.sort(key=lambda ev: ev.logged)
    try:
        mark = json.loads(places.seen.read_text())["seen"]
        mark = {"through": mark["through"], "at": list(mark["at"]), "restarts": list(mark["restarts"])}
    except (OSError, ValueError, KeyError, TypeError):      # as the harness has it: then nothing was seen
        mark = box_events.empty_mark()
    return events, {ev.key for ev in box_events.new_stops(events, mark)}


def once(events: list[box_events.Event]) -> list[box_events.Event]:
    kept, restarts = [], []
    for ev in events:
        if ev.kind == "BOOT":
            if box_events.known_restart(ev.when, restarts):
                continue
            restarts.append(ev.when)
        if ev.kind in KIND:
            kept.append(ev)
    return kept


# --- the runner: pushes, and the pauses for the usage limit --------------------------------------

def runner_of(path: Path) -> list[tuple[datetime, str]]:
    rows = []
    for line in path.read_bytes().decode("utf-8", "replace").split("\n"):
        if m := RUNNER.match(line):
            rows.append((datetime.strptime(m[1], "%Y-%m-%d %H:%M").replace(tzinfo=IST), m[2]))
    return rows


def minutes_of(start: float, end: float) -> int:
    """By the clock's whole minutes, as Tonight counts a pause (night.paused_in)."""
    return int(end // 60) - int(start // 60)


def runs_of(log: Path, rows: list[tuple[datetime, str]]) -> tuple[list[dict], list[dict]]:
    """The tries to push and the pauses. The harness's log knows when the work went on after a pause, as on Tonight; without it the end is an estimate."""
    try:
        with contextlib.closing(night.connect(log)) as db:
            return night.runs_of(rows, night.first_call_of(db))
    except sqlite3.Error:
        return night.runs_of(rows)


@functools.lru_cache(maxsize=512)
def commits_between(repo: Path, old: str, new: str) -> int:
    return int(receipts.git(repo, "rev-list", "--count", f"{old}..{new}"))


def by_sessions(repo: Path, tries: list[dict]) -> list[dict]:
    """The pushes from this machine that the runner's log does not have: a session sent them. git keeps where origin/main was, and who moved it."""
    if not (repo / ".git").exists():
        raise FileNotFoundError("the repository that is pushed")
    ours = {t["sha"][:7] for t in tries if t["how"] == "out" and t["sha"]}
    been, found = receipts.pushes_of(repo), []
    for n, (sha, when, here) in enumerate(been):
        if here and sha[:7] not in ours:
            t = night.parse(when)
            found.append({"began": t, "at": t, "sha": sha, "commits": commits_between(repo, been[n - 1][0], sha) if n else None, "behind": None, "how": "out", "by": "session"})
    return found


def waiting_of(rows: list[tuple[datetime, str]]) -> dict | None:
    """What waits for its hour since the last push, by the runner's newest word on it."""
    for when, text in reversed(rows):
        if text.startswith("pushed "):
            return None
        if m := re.match(r"(?:push: (\d+) commit\(s\) (?:of documents only )?wait\b|runner waits for a job-free window to push (\d+) commit)", text):
            return {"commits": int(m[1] or m[2]), "at": night.stamp(when), "documents": "documents only" in text,
                    "why": "code" if "documents only" in text else "tests" if "holds the box" in text else "hours" if "window" in text else None}
    return None


def not_sent(waiting: dict | None, own: list[dict]) -> dict | None:
    """What waits, unless it went out with a session's push."""
    return None if waiting and any(night.stamp(t["at"]) >= waiting["at"] for t in own) else waiting


def waiting_now(places: Places) -> dict | None:
    """What waits for its hour, for a page that asks nothing else. Not known when the runner's lines or the repository cannot be read."""
    try:
        rows = runner_of(places.runner)
        return not_sent(waiting_of(rows), by_sessions(places.product, night.runs_of(rows)[0]))
    except Exception as exc:  # noqa: BLE001
        print(f"health: waiting: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
        return None


def deploys(places: Places, tries: list[dict]) -> None:
    """What a session wrote on the deploy of a push. Only a sentence that names the push counts, by its commit or its time to
    the minute, or the one right after a sentence that told of that push."""
    out = [t for t in tries if t["how"] == "out"]
    if not out:
        return
    db = night.connect(places.db)
    try:
        notes = db.execute("SELECT ts, body FROM summaries WHERE ts >= ? ORDER BY ts", (night.stamp(out[0]["at"]),)).fetchall()
    finally:
        db.close()
    for ts, body in notes:
        when = night.parse(ts)
        near = [t for t in out if timedelta(0) <= when - t["at"] <= timedelta(hours=DEPLOY_H)]
        for line in RUNS_ON.sub(" ", body or "").split("\n") if near else ():
            if not LIVE.search(line):
                continue
            before: list[dict] = []                 # the push that the sentence just before told of
            for said in re.split(r"(?<=\.)\s+(?=[A-Z`*]|[0-9a-f]{7,40}\b)", line.strip().lstrip("-* ")):
                named = [t for t in near if t["sha"] and t["sha"][:7] in said]
                if not named and not any(t["sha"] and t["sha"][:7] in said for t in out):
                    clocks = set(re.findall(r"\b\d\d:\d\d\b", said))
                    for off in (0, 1, -1):          # to the minute, else one beside it; the newest such push
                        named = named or [t for t in near if (t["at"] + timedelta(minutes=off)).astimezone(IST).strftime("%H:%M") in clocks][-1:]
                    if not named and not OTHER.search(said):
                        named = before
                before = named if re.search(r"\bpush", said, re.I) else []
                if not LIVE.search(said) or not (CAME_UP.search(said) or NOT_YET.search(said)):
                    continue
                for t in named:
                    good = bool(CAME_UP.search(said)) and not NOT_YET.search(said)
                    # a later word that it came up goes before an earlier one that it had not yet
                    if "deploy" not in t or good and not t["deploy"]["good"]:
                        t["deploy"] = {"said": said.replace("`", "").replace("**", "").strip(), "at": ts, "good": good}


# --- now ---------------------------------------------------------------------------------------------

def number(path: Path) -> int | None:
    try:
        return int(path.read_text())
    except (OSError, ValueError):            # "max": no limit is set
        return None


def disk_of(path: Path) -> dict | None:
    try:
        s = os.statvfs(path)
    except OSError:
        return None
    return {"used": (s.f_blocks - s.f_bfree) * s.f_frsize // MB, "limit": (s.f_blocks - s.f_bfree + s.f_bavail) * s.f_frsize // MB}


def health_data(places: Places, now: datetime | None = None) -> dict:
    if LACKS:
        raise LACKS
    now = now or datetime.now(timezone.utc)
    unread: list[dict] = []

    def reading(what: str, work, otherwise):
        """One log that cannot be read is said; the others are still shown."""
        try:
            return work()
        except Exception as exc:  # noqa: BLE001
            print(f"health: {what}: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
            unread.append({"what": what})
            return otherwise

    memory = reading("memory", lambda: whole(read_memory, places.memory), [])
    old = places.guard.with_name(places.guard.name + ".1")
    logs = [p for p in (old, places.guard) if p.exists() or p != old]
    guard = reading("guard", lambda: [x for p in logs for x in whole(read_guard, p)], [])
    events, unseen = reading("events", lambda: events_of(places), ([], set()))
    rows = reading("runner", lambda: runner_of(places.runner), [])
    daily = reading("daily", lambda: {m[1]: m for m in map(DAILY.match, places.owner_log.read_bytes().decode("utf-8", "replace").split("\n")) if m}, {})
    tries, pauses = runs_of(places.db, rows)
    waiting = waiting_of(rows)
    own = reading("sent", lambda: by_sessions(places.product, tries), [])
    waiting = not_sent(waiting, own)
    tries = sorted(tries + own, key=lambda t: t["began"])
    reading("deploys", lambda: deploys(places, tries), None)

    begun = bool(guard) and " START " in first_line(logs[0])
    happened = [told(ev, unseen) for ev in once(events)] + reading("incidents", lambda: with_incidents(refusals(guard, begun), places.guard.parent / "incidents"), [])
    warn = re.search(WARN, places.monitor.read_text(errors="replace")) if places.monitor.exists() else None
    warn = int(warn[1]) if warn else None
    first_event = min((ev.logged for ev in events), default=None)
    happened += unwarned(memory, guard, happened, daily, warn, first_event, now.timestamp())
    happened.sort(key=lambda e: e["at"], reverse=True)

    mem, tasks = by_day(memory, 1), by_day(guard, 1)
    # the guard reads the memory too, and went on on days that the monitor's own log no longer holds
    guarded = by_day(guard, 2)
    known = [*mem, *tasks, *daily, *([day_of(first_event)] if events else []), *([day_of(rows[0][0].timestamp())] if rows else [])]
    today = day_of(now.timestamp())
    days, quarters = [], {}
    day = min(known, default=today)
    while day <= today:
        start, end = begin(day), begin(day) + 86_400
        one: dict = {"day": day, "memory": None, "tasks": None}
        tops = []
        if day in mem:
            top = mem[day]["top"]
            tops.append((top[1], 2, {"peak": top[1], "at": at(top[0]), "by": memory_by(top[4])}))
        if day in guarded:
            top = guarded[day]["top"]
            tops.append((top[2], 1, {"peak": top[2], "at": at(top[0]), "by": []}))
        if day in daily:
            line = daily[day]
            peak = int(line[2].replace(",", ""))
            tops.append((peak, 0, {"peak": peak, "at": at(ist(day, line[3])), "by": []}))
        if tops:
            one["memory"] = max(tops, key=lambda t: t[:2])[2]
        if day in tasks:
            top = tasks[day]["top"]
            one["tasks"] = {"peak": top[1], "at": at(top[0]), "by": tasks_by(top[3])}
        if day in mem or day in guarded:
            a, b = (mem.get(day) or {}).get("slots") or [None] * SLOTS, (guarded.get(day) or {}).get("slots") or [None] * SLOTS
            quarters[day] = {"memory": [max((v for v in (x, y) if v is not None), default=None) for x, y in zip(a, b)],
                             "tasks": tasks[day]["slots"] if day in tasks else [None] * SLOTS}
        on_record = first_event is not None and first_event < end
        one["restarts"] = box_health.restarts(events, start, end) if on_record else None
        one["kills"] = box_health.oom_kills(events, start, end) if on_record else None
        spans = [(max(start, p["start"].timestamp()), min(end, p["end"].timestamp(), now.timestamp())) for p in pauses]
        one["paused"] = sum(minutes_of(a, b) for a, b in spans if b > a) if rows and rows[0][0].timestamp() < end else None
        days.append(one)
        day = (date.fromisoformat(day) + timedelta(days=1)).isoformat()

    def high(*reads: list[tuple[int, int]]) -> dict | None:
        """The highest reading of the last 24 hours, to its own minute."""
        got = [(v, when) for some in reads for when, v in some if now.timestamp() - 86_400 <= when]
        return (lambda top: {"v": top[0], "at": at(top[1])})(max(got, key=lambda x: x[0])) if got else None

    limit = number(places.cgroup / "memory.max")
    last, held = memory[-1] if memory else None, guard[-1] if guard else None
    return {
        "now": night.stamp(now), "unread": unread,
        "memory": last and {"at": at(last[0]), "used": last[1], "all": last[2], "cache": last[3], "limit": limit and limit // MB, "warn": warn,
                            "high_24h": high([(x[0], x[1]) for x in memory], [(x[0], x[2]) for x in guard])},
        "tasks": held and {"at": at(held[0]), "used": held[1], "limit": number(places.cgroup / "pids.max"), "high": taskguard.HIGH_AT, "act": taskguard.KILL_AT, "high_24h": high([(x[0], x[1]) for x in guard])},
        "disk": disk_of(places.disk),
        "events": happened, "events_from": at(first_event) if events else None, "tasks_from": at(guard[0][0]) if guard else None,
        "days": days, "quarters": quarters, "slot": SLOT_MIN,
        "pauses": [{"start": night.stamp(p["start"]), "end": night.stamp(p["end"]), "account": p["account"], "going": p["end"] > now} for p in reversed(pauses)],
        "pushes": [{**{k: v for k, v in t.items() if k not in ("began", "at")}, "began": night.stamp(t["began"]), "at": t["at"] and night.stamp(t["at"])} for t in reversed(tries)],
        "waiting": waiting, "runner_from": night.stamp(rows[0][0]) if rows else None, "runner_at": night.stamp(rows[-1][0]) if rows else None,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="The machine's health as JSON (read-only).")
    ap.add_argument("--harness", type=Path, default=HERE.parent)
    args = ap.parse_args(argv)
    json.dump(health_data(Places(args.harness)), sys.stdout, ensure_ascii=False, indent=1)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
