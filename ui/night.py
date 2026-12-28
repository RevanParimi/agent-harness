#!/usr/bin/env python3
"""One night of the harness, as JSON: what the Tonight page shows. Read-only on the harness log.

    python3 ui/night.py                      # the current or last night
    python3 ui/night.py --night 2026-12-10   # the night that began that evening

The rules that turn rows into work, result and "needs you" are in RULES.md; change both together.
"""
from __future__ import annotations

import argparse
import contextlib
import functools
import json
import re
import sqlite3
import sys
import threading
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import quote

DB = Path(__file__).resolve().parents[1] / "logs" / "harness.db"
IST = timezone(timedelta(hours=5, minutes=30))
MINUTES = 14 * 60          # 18:00 to 08:00 IST
CONTEXT = ("coalesce(input,0) + coalesce(cache_read,0) + coalesce(cache_write_5m,0)"
           " + coalesce(cache_write_1h,0)")      # a call's whole input
POINTS = 40                # of one session's context line
OPUS_GAP_MIN = 10          # a NEEDS_OPUS session's task is that of the Opus one starting this soon after
PUSH_SUITE_MIN = 90        # a push's suite began at most this long before it
OPEN_MIN = 45            # a chat with no cost yet and a call this long before the log's last reading still runs
LIMIT_RETRY_MIN = 30       # the runner tries again this long after a usage limit

STORY_ID = re.compile(r"[A-Z]{2,}(?:-[A-Z]+)*-\d+(?:-[A-Z]+\d+)*\b")      # WEB-41, and its watch WEB-41-W1
# on a "Settles" line only, where nothing but ids is written: a single capital counts too (B-12-W1)
SETTLED_ID = re.compile(r"\b[A-Z]+(?:-[A-Z]+)*-\d+(?:-[A-Z]+\d+)*\b")
STILL = re.compile(r"\bstill (open|yours|waits?|waiting|stands?)\b", re.I)
CARE = re.compile(r"\b(records?|watch(es)?|triage|read(s|-only)?|probe|status)\b")
BUILD = re.compile(r"\b(implement\w*|build|built|finish\w*|fix|tests|design|replay|bench|analysis)\b")
REVIEW = re.compile(r"((second|another) )?(fresh )?review\b")      # at the start of the step
SENT_BACK = re.compile(r"changes[ _]requested|sent back|not accepted|rejected")
HANDED = re.compile(r"hand(ed)?[ -]?over|in progress|goes on|not finished|not yet (accepted|committed|finished)")
ASKED = re.compile(r"\b(blocked|waits?|waiting)\b.*\b(you|your|the owner)\b")
PART = re.compile(r"\b(?:slice|stage|step|part|phase) (\d+|(?-i:[A-Z])\b)(?: of (\d+))?", re.I)   # one part of a task
# the line most phases open with: it says nothing of the work
HOUSEKEEPING = re.compile(r"(?:ran the )?(?:box check|phase brief)\b", re.I)
# a phase that wrote its summary by hand puts its run's name before the task
RUN_NAME = re.compile(r"autopilot \d{4}-\d{4}-p\w+", re.I)
IN_RUN = re.compile(r"\s*\(autopilot[^()]*\)")
HEADING = re.compile(r"#* *(\d{4}-\d\d-\d\d \d\d:\d\d) IST · (.+)")      # of a summary, as a phase closes with it
LANES = ("light", "decision path")
# the parts of a summary; one of these names in bold is a heading in the middle of a line too, after a full stop
PARTS = "What I did|What went wrong|Decisions I took|Commits and pushes|Tests|Settles|Needs you|Next"
INLINE = r"(?<=[.!?;)] )"
ONE_WAY = re.compile(r"\d{4}-\d\d-\d\d")


def stamp(t: datetime) -> str:
    return t.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def parse(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def night_of(t: datetime) -> str:
    """The evening a moment's night began. Between 08:00 and 18:00 IST: the night that just ended."""
    local = t.astimezone(IST)
    return (local.date() - timedelta(days=0 if local.hour >= 18 else 1)).isoformat()


def window(day: str) -> tuple[datetime, datetime]:
    if not ONE_WAY.fullmatch(day):      # fromisoformat takes other spellings, which then compare wrongly as text
        raise ValueError(f"a night is written YYYY-MM-DD, not {day!r}")
    d = date.fromisoformat(day)
    start = datetime(d.year, d.month, d.day, 18, tzinfo=IST).astimezone(timezone.utc)
    return start, start + timedelta(minutes=MINUTES)


def in_a_night(t: datetime) -> bool:
    hour = t.astimezone(IST).hour
    return hour >= 18 or hour < 8


def connect(path: Path) -> sqlite3.Connection:
    """Read-only: a missing file is an error, never a new one."""
    db = sqlite3.connect(f"file:{quote(str(Path(path).resolve()))}?mode=ro", uri=True, timeout=10)
    db.row_factory = sqlite3.Row
    return db


def mark(path: Path) -> tuple:
    """Changes with every change of the log: SQLite's own count of them in the file's head, and the file beside it that holds what is not in it yet."""
    path = Path(path)
    try:
        with path.open("rb") as f:
            f.seek(24)
            count = f.read(4)
        beside = path.with_name(path.name + "-wal")
        return (count, *((s.st_mtime_ns, s.st_size, s.st_ino) for s in (p.stat() for p in (path, beside) if p.exists())))
    except OSError as exc:                   # said as any other log that cannot be read
        raise sqlite3.OperationalError("unable to open database file") from exc


# What stands in the first answer of a visit in place of words that no page shows at once: they come right after, in the whole answer.
# On a slow phone they are half of the time that the page would take. An answer that lacks some says `brief`.
LATER = "…"


_kept: dict[tuple, tuple] = {}
_making: dict[str, threading.RLock] = {}      # per reading: whoever asks while it is made waits for it, and nobody makes it twice


def kept(path: Path, what: str, make):
    """What `make` reads from the log and works out, held until the log changes: it takes a second or two, and every page would wait for it.
    `make` opens the log itself, after the mark is taken: so a change during the work is read next time, and what is held is of one moment.
    What depends on the time belongs in `what`, or is worked out after it; nobody may change what comes back."""
    key = (str(Path(path).resolve()), what)
    with _making.setdefault(what.split()[0], threading.RLock()):
        now = mark(path)
        found = _kept.get(key)
        if found is None or found[0] != now:
            found = (now, make())
            for old, (then, _) in list(_kept.items()):
                if old[0] != key[0] or then != now:
                    _kept.pop(old, None)
            _kept[key] = found
    return found[1]


def is_manual(title: str) -> bool:
    """A hand-written entry, which may carry the id of a phase that ran next to it."""
    parts = [p.strip().lower() for p in title.split("·")]
    return "manual" in parts or parts == ["autopilot"]


CUT = re.compile(r"\s*\[cut: \d+ more characters\]$")      # agentlog.py's mark on a long text


def title_parts(title: str) -> tuple[str, str, str]:
    """"WEB-41 · implement · light · done" as subject, step and state."""
    parts = [p.strip() for p in IN_RUN.sub("", title).split("·")]
    parts = [p for p in parts if not RUN_NAME.fullmatch(p)] or parts          # the run's name says nothing of the task
    step = parts[1] if len(parts) > 1 and parts[1].lower() not in LANES else ""
    state = parts[-1] if len(parts) > 2 else ""
    return parts[0], step, state


def ends_as(title: str | None) -> str | None:
    """How far a task is, in its last summary's own words ("built, waits for its fresh review"). None: it says no more than done."""
    state = title_parts(title or "")[2].replace("_", " ")
    return None if state.lower() in ("", "done", *LANES) else state


def story_key(story: str) -> str:
    """"WEB-41 (stage 2)", "triage + WEB-41" and "WEB-41" are one task. A name that begins with no id
    and holds none, or several, is its own."""
    found = STORY_ID.match(story or "")
    if found:
        return found.group(0)
    named = set(STORY_ID.findall(story or ""))
    return named.pop() if len(named) == 1 else (story or "").strip()


def task_of(summary: dict) -> str:
    """The task a summary is about. The log's own column holds the title's first part, also when that is
    only the run's name, and cuts it when it is long: then the title says it whole."""
    story = summary["story"] or ""
    return story_key(title_parts(summary["title"])[0] if RUN_NAME.fullmatch(story.strip()) or CUT.search(story) else story)


def section(body: str, name: str) -> str | None:
    """One part of a summary: under its heading in bold, or else the one plain bullet that begins with its name."""
    found = (re.search(rf"(?:^|{INLINE})\*\*{name}:?\*\*[ \t:—-]*(.*?)(?=^\*\*|{INLINE}\*\*(?:{PARTS}):?\*\*|\Z)", body or "", re.M | re.S)
             or re.search(rf"^[-*] {name}:[ \t]*(.*?)(?=^[-*#]|{INLINE}(?:{PARTS}):|\Z)", body or "", re.M | re.S))
    return found.group(1).strip() if found else None


def bullets(text: str) -> list[str]:
    items: list[str] = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line:
            continue
        new = re.match(r"(?:[-*•]|\d+\.)\s+", line)
        if new or not items:
            items.append(line[new.end():] if new else line)
        else:
            items[-1] += " " + line
    return [i.replace("**", "").replace("`", "") for i in items]


def is_nothing(items: list[str]) -> bool:
    return not items or bool(re.match(r"(nothing|none)\b", items[0].strip().lower()))


def stands(items: list[str]) -> bool:
    """"Nothing new. Still open: …" asks nothing, and says that what was asked before is not settled."""
    return is_nothing(items) and bool(STILL.search(" ".join(items)))


@functools.lru_cache(maxsize=4096)
def settling(body: str) -> tuple[frozenset[str], str]:
    """A summary's "Settles" line: the ids on it, and its words. Every open question asks it of every later summary, so it is read once."""
    line = (section(body, "Settles") or "").split("\n")[0]
    return frozenset(SETTLED_ID.findall(line)), line.lower()


def settles(body: str, key: str) -> bool:
    """Whether a summary's "Settles" line names this task: all its ids, or, when it has none, its whole title in quotes."""
    named, line = settling(body or "")
    ids = set(SETTLED_ID.findall(key))
    return ids <= named if ids else f'"{key.lower()}"' in line


def work_of(kind: str | None, title: str | None) -> str | None:
    if title:
        subject, step, _ = title_parts(title)
        step = step.lower()
        if REVIEW.match(step):
            return "review"
        if BUILD.search(step):
            return "build"
        if CARE.search(f"{subject.lower()} {step}"):
            return "care"
    if kind == "triage":
        return "care"
    return "build" if title and STORY_ID.search(title_parts(title)[0]) else None


def result_of(status: str | None, alive: bool, title: str | None) -> str:
    if not status:
        return "running" if alive else "failed"
    if status in ("NEEDS_OWNER", "NOTHING_LEFT"):      # the second: nothing can proceed without the owner
        return "you"
    if status in ("BLOCKED", "INTERRUPTED"):
        return "failed"
    if status in ("NEEDS_OPUS", "STOPPED"):
        return "handed"
    if title:
        _, step, state = title_parts(title)
        state = state.lower()
        if REVIEW.match(step.lower()) and SENT_BACK.search(state):
            return "back"
        # "(handed over ...)" in the step too, but not "(finished from the handover)"
        if HANDED.search(state) or "handed over" in step.lower():
            return "handed"
        if ASKED.search(state):
            return "you"
    return "done"


def finished(result: str, title: str | None) -> bool:
    """The task, not the session: a build that still waits for its review is not finished, and
    neither is a task of which only a part is done ("slice 4 of 4" is its last part)."""
    if result != "done" or not title:
        return False
    subject, step, state = title_parts(title)
    if any(number != total for number, total in PART.findall(f"{subject} · {step}")):
        return False
    state = state.lower()
    return state.startswith(("done", "accepted")) and "review" not in state


def thin(points: list[tuple[int, int]]) -> list[list[int]]:
    """At most POINTS of them, each the highest of its stretch, and the last one as it was."""
    if len(points) <= POINTS:
        return [list(p) for p in points]
    head, size = points[:-1], len(points) - 1
    cuts = [round(i * size / (POINTS - 1)) for i in range(POINTS)]
    return [list(max(head[a:b], key=lambda p: p[1])) for a, b in zip(cuts, cuts[1:])] + [list(points[-1])]


def summaries_of(db: sqlite3.Connection) -> list[dict]:
    """Every summary in time. One filed with no run id gets that of the phase that closed with the same heading,
    to the minute and the letter (it is then `linked`); a phase that has a summary of its own, or shares the heading, gets none.
    One filed under a phase that handed over to Opus is not that phase's: it wrote none, and the runner's token line went under another's."""
    rows = [dict(r) for r in db.execute("SELECT id, ts, title, story, run_id, body FROM summaries ORDER BY ts, rowid")]
    wrote_none = {r[0] for r in db.execute("SELECT run_id FROM phases WHERE status = 'NEEDS_OPUS'")}
    for row in rows:
        if row["run_id"] in wrote_none:
            row["run_id"] = None
    has = {r["run_id"] for r in rows if r["run_id"]}
    closed: dict[tuple[str, str], set[str]] = {}
    for run, answer in db.execute("SELECT p.run_id, substr(q.answer, 1, 1000) FROM phases p JOIN qa q ON q.session_id = p.session_id"
                                  " WHERE q.answer LIKE '%20__-__-__ __:__ IST%'"):
        found = HEADING.match(answer)
        if found and run not in has:
            at = datetime.strptime(found.group(1), "%Y-%m-%d %H:%M").replace(tzinfo=IST)
            closed.setdefault((stamp(at.astimezone(timezone.utc)), found.group(2).strip()), set()).add(run)
    for row in rows:
        runs = closed.get((row["ts"], (row["title"] or "").strip()), ())
        if not row["run_id"] and len(runs) == 1:
            row["run_id"], row["linked"] = next(iter(runs)), True
    return rows


def phases_of(db: sqlite3.Connection, start: datetime, end: datetime) -> list[tuple[sqlite3.Row, dict]]:
    """Every phase that started in this time, each with what its summary and status say of it."""
    # past the end too, for the one an 07:59 handover to Opus points to
    rows = db.execute(
        "SELECT p.run_id, p.started, p.ended, p.status, p.model, p.kind, s.session_id, s.cost_usd,"
        " s.context_peak, s.tool_calls FROM phases p LEFT JOIN sessions s ON s.session_id = p.session_id"
        " WHERE p.started >= ? AND p.started < ? ORDER BY p.started, p.run_id",
        (stamp(start), stamp(end + timedelta(minutes=OPUS_GAP_MIN)))).fetchall()
    summaries: dict[str, dict | None] = {row["run_id"]: None for row in rows}
    for found in summaries_of(db):
        if found["run_id"] in summaries and not is_manual(found["title"]):
            summaries[found["run_id"]] = found
    last = db.execute("SELECT max(started) FROM phases").fetchone()[0]

    out = []
    for i, row in enumerate(rows):
        if parse(row["started"]) >= end:
            break
        summary, to_opus = summaries[row["run_id"]], row["status"] == "NEEDS_OPUS"
        told = summary
        if to_opus and not told and i + 1 < len(rows) and row["ended"]:
            after = rows[i + 1]
            if parse(after["started"]) - parse(row["ended"]) <= timedelta(minutes=OPUS_GAP_MIN):
                told = summaries[after["run_id"]]
        title = told["title"] if told else None
        # Still running: no status word, the session's cost not yet written, and no phase started since.
        # (A phase that dies leaves no end either: the collector takes the end from the status word.)
        alive = not row["status"] and not row["ended"] and row["cost_usd"] is None and last <= row["started"]
        result = result_of(row["status"], alive, summary["title"] if summary else None)
        did = bullets(section(summary["body"], "What I did") or "") if summary else []
        out.append((row, {
            "story": (task_of(told) or None) if told else None,
            "step": (title_parts(title)[1] or None) if title else None,
            "work": work_of(row["kind"], title),
            "result": result,
            "finished": finished(result, summary["title"] if summary else None),
            "ends": ends_as(summary["title"] if summary else None),
            "to_opus": to_opus,
            "status": row["status"],
            "note": next((d for d in did if not HOUSEKEEPING.match(d)), did[0] if did else None),
            "done_items": did,
        }))
    return out


def sessions_of(db: sqlite3.Connection, start: datetime, end: datetime, pauses: list[dict], now: datetime) -> list[dict]:
    def minute(text: str) -> int:
        return int((parse(text) - start).total_seconds() // 60)

    out = []
    for row, told in phases_of(db, start, end):
        calls = db.execute(f"SELECT ts, {CONTEXT} FROM calls WHERE session_id = ? ORDER BY ts, n",
                           (row["session_id"],)).fetchall()
        out.append({
            "id": row["run_id"],
            "start": minute(row["started"]),
            "end": minute(row["ended"]) if row["ended"] else None,
            "paused": paused_in(pauses, parse(row["started"]), parse(row["ended"]) if row["ended"] else now if told["result"] == "running" else parse(calls[-1][0]) if calls else parse(row["started"])),
            "model": row["model"],
            **told,
            "has_session": row["session_id"] is not None,
            "cost_usd": row["cost_usd"],
            "peak_context": row["context_peak"],
            "tool_calls": row["tool_calls"],
            "context": thin([(minute(ts), size) for ts, size in calls]),
        })
    return out


def still_open(cost: float | None, ended: str | None, collected: str | None) -> bool:
    """A chat or a trial leaves no word when it ends, only its cost."""
    return (cost is None and bool(ended and collected)
            and parse(collected) - parse(ended) <= timedelta(minutes=OPEN_MIN))


def running_now(db: sqlite3.Connection, collected: str | None) -> int:
    """What ran at the last reading, whichever night or day it began: the last phase, chats and trials."""
    last = db.execute("SELECT p.status, p.ended, s.cost_usd FROM phases p LEFT JOIN sessions s USING(session_id)"
                      " ORDER BY p.started DESC, p.run_id DESC LIMIT 1").fetchone()
    others = db.execute("SELECT cost_usd, ended FROM sessions WHERE kind IN ('manual', 'bench') AND parent_id IS NULL AND cost_usd IS NULL")
    return (bool(last and not last["status"] and not last["ended"] and last["cost_usd"] is None)
            + sum(still_open(row["cost_usd"], row["ended"], collected) for row in others))


def needs_you(db: sqlite3.Connection, start: datetime) -> tuple[list[dict], dict[str, str]]:
    """The open questions asked by phases of this night, or of the day after it, and what became of
    the others: per phase, "settled" (answered since) or "again" (a newer question replaced it).

    The day belongs to the night that just ended, as in night_of: else a daytime question shows nowhere.
    A later summary settles a task's question with its own "Needs you" part, or, from another task's
    summary, with a "Settles" line naming it.
    """
    newest: dict[str, tuple] = {}
    waiting: dict[str, list[str]] = {}       # per task, the phases whose question has no answer yet
    became: dict[str, str] = {}

    def answered(key: str, how: str) -> list[str]:
        runs = waiting.pop(key, [])
        became.update({run: how for run in runs})
        return runs

    # a linked one tells what its phase did, but opens no question: what came of it is mostly told elsewhere
    for row in ({**r, "run_id": None if r.get("linked") else r["run_id"]} for r in summaries_of(db) if r["ts"] >= stamp(start)):
        for key in [k for k in newest if settles(row["body"], k)]:
            answered(key, "settled")
            del newest[key]
        asked = section(row["body"], "Needs you")
        if asked is None:
            continue
        key, items = task_of(row), bullets(asked)
        if stands(items) and key in newest:
            continue
        newest[key] = (row, items)
        # a question written by hand or filed with no run id is listed on no night: "asked again" would point nowhere
        if is_nothing(items) or is_manual(row["title"]) or not row["run_id"]:
            answered(key, "settled")
        else:
            waiting[key] = answered(key, "again") + [row["run_id"]]
    ran = {r[0] for r in db.execute("SELECT run_id FROM phases WHERE started >= ? AND started < ?",
                                    (stamp(start), stamp(start + timedelta(hours=24))))}
    # counted from when the asking session started: its summary's heading time is often minutes later
    later = "SELECT count(*) FROM phases WHERE started > (SELECT started FROM phases WHERE run_id = ?)"
    open_ones = [{"story": key, "id": row["run_id"], "asked_at": row["ts"], "items": items, "optional": is_optional(items),
                  "since": db.execute(later, (row["run_id"],)).fetchone()[0]}
                 for key, (row, items) in sorted(newest.items(), key=lambda kv: kv[1][0]["ts"])
                 if row["run_id"] in ran and not is_manual(row["title"]) and not is_nothing(items)]
    became.update({runs[-1]: "open" for runs in waiting.values()})      # the earlier ones were asked again
    return open_ones, became


PUSH_ENDS = (              # how a push that began with its suite ended, from the runner's next words on it
    ("failed", "push: suite failed"), ("closed", "push: the window closed"), ("held", "push: another guarded run"),
    ("held", "push: the secret scan"), ("held", "push of "), ("refused", "push failed"))
PUSH_WAITS = re.compile(r"push: \d+ commit\(s\) (?:of documents only )?wait\b")      # its hour has not come: no try


def first_call_of(db: sqlite3.Connection):
    """Asks for the autopilot's first call to a model in a stretch of time, its helpers' too: only that shows that a pause was over."""
    ours = {r[0] for r in db.execute("SELECT session_id FROM phases UNION SELECT session_id FROM sessions WHERE parent_id IN (SELECT session_id FROM phases)")}

    def ask(after: datetime, before: datetime) -> datetime | None:
        rows = db.execute("SELECT ts, session_id FROM calls WHERE ts >= ? AND ts < ? ORDER BY ts", (stamp(after), stamp(before)))
        found = next((ts for ts, session in rows if session in ours), None)
        return parse(found) if found else None
    return ask


def is_optional(items: list[str]) -> bool:
    """Whether a question calls itself so: "(optional, …)" above all of it, or "Optional: …" at the head of everything it asks."""
    says = lambda text: bool(re.match(r"\(?optional\b", text, re.I))  # noqa: E731
    return says(items[0]) and (items[0].startswith("(") or all(says(i) or re.match(r"to know\b", i, re.I) for i in items))


def paused_in(pauses: list[dict], start: datetime, end: datetime) -> int:
    """How many minutes of this time were a pause, by the clock's whole minutes as every time is written."""
    whole = lambda t: int(t.timestamp() // 60)  # noqa: E731
    return sum(max(0, min(whole(end), whole(p["end"])) - max(whole(start), whole(p["start"]))) for p in pauses)


def runs_of(rows, first_call=None) -> tuple[list[dict], list[dict]]:
    """Every try to push and every pause for the usage limit in the runner's lines [(when, text)], oldest first.

    A try: `began` (its suite), `at` (when it ended), `commits`, `sha`, `behind` (what stayed), `how`: out, failed, closed (the window),
    held (`why` says it), refused, or None when the lines do not say. A pause: `start`, `end`, `account`. The runner writes no line when
    the work goes on: `first_call` (first_call_of) finds it, and without a call the end is an estimate."""
    tries: list[dict] = []
    pauses: list[dict] = []
    suite: dict | None = None                # the try whose suite runs
    pause: list[datetime] | None = None      # when the limit was met, and met again
    account = None

    def close(at: datetime | None) -> None:
        nonlocal pause
        if pause:
            until = pause[-1] + timedelta(minutes=LIMIT_RETRY_MIN)
            until, own = min(until, at) if at else until, []
            for met, then in zip(pause, [*pause[1:], until]):
                # the limit's line stands to the minute: a call in that minute is the one that met it
                end = first_call and first_call(met + timedelta(minutes=1), then) or then
                if own and own[-1]["end"] == met:
                    own[-1]["end"] = end
                else:
                    own.append({"start": met, "end": end, "account": account})
            pauses.extend(p for p in own if p["end"] > p["start"])
            pause = None

    def ended(at: datetime, how: str | None, **more) -> None:
        nonlocal suite
        if suite and at - suite["began"] > timedelta(minutes=PUSH_SUITE_MIN):      # nothing was written on how it went
            tries.append({**suite, "how": None})
            suite = None
        if suite or how:
            tries.append({**(suite or {"began": at, "commits": None, "sha": None}), "at": at, "how": how, **more})
        suite = None

    for at, text in rows:
        if text.startswith("push: full suite on "):
            if suite:
                tries.append({**suite, "how": None})
            m = re.match(r"push: full suite on (\w+)(?: before pushing (\d+) commit)?", text)
            suite = {"began": at, "at": None, "sha": m and m[1], "commits": int(m[2]) if m and m[2] else None}
        elif m := re.match(r"pushed (\d+) commit\(s\)[^(;]*(?:\((\w+)\))?(?:; stayed behind: (.*))?", text):
            sha = m[2] or (suite and suite["sha"])
            ended(at, "out", commits=int(m[1]), sha=sha, behind=None if m[3] in (None, "nothing") else m[3])
        elif text.startswith(("push:", "push failed", "push of ")):
            how = next((h for h, words in PUSH_ENDS if text.startswith(words)), None)
            if how or not suite and not PUSH_WAITS.match(text):
                ended(at, how or "held", **({} if how in ("failed", "closed", "refused") else {"why": re.sub(r"^push(?: of \d+ commit\(s\) held)?: ", "", text)}))
            else:
                ended(at, None)
        elif text.startswith("usage limit"):
            if pause and at - pause[-1] > timedelta(minutes=LIMIT_RETRY_MIN + 15):
                close(None)
            pause = [*(pause or ()), at]
        elif m := re.match(r"(?:phase \d+|runner) started(?:.* account ([ab])\b)?", text):
            if text.startswith("phase"):
                close(at)
            account = m[1]
    if suite:
        tries.append({**suite, "how": None})
    close(None)
    return tries, pauses


def pauses_of(db: sqlite3.Connection, since: datetime | None = None, until: datetime | None = None) -> tuple[list[dict], list[dict]]:
    """runs_of() on the log's own copy of the runner's lines, all of them or those of a stretch of time."""
    rows = db.execute("SELECT ts, text FROM events WHERE source = 'runner' AND ts >= ? AND ts < ? ORDER BY ts",
                      (stamp(since) if since else "", stamp(until) if until else "~"))
    return runs_of(((parse(ts), text) for ts, text in rows.fetchall()), first_call_of(db))


def events_of(db: sqlite3.Connection, start: datetime, end: datetime, now: datetime) -> tuple[list[dict], list[dict], list[dict]]:
    """The night's pushes and usage-limit pauses, in minutes from 18:00; and the pauses as they were, also past the night: a session can be in one then."""
    def minute(t: datetime) -> int:
        return max(0, min(MINUTES, int((t - start).total_seconds() // 60)))

    tries, pauses = pauses_of(db, start - timedelta(minutes=PUSH_SUITE_MIN), end + timedelta(hours=24))
    pauses = [{**p, "end": min(p["end"], now)} for p in pauses if p["start"] < now]
    return ([{"start": minute(t["began"]), "end": minute(t["at"]), "commits": t["commits"]} for t in tries if t["how"] == "out" and start <= t["at"] < end],
            [{"start": minute(p["start"]), "end": minute(p["end"])} for p in pauses if p["end"] > start and p["start"] < end], pauses)


def neighbours(db: sqlite3.Connection, day: str) -> tuple[str | None, str | None]:
    nights = sorted({night_of(parse(r[0])) for r in db.execute("SELECT started FROM phases WHERE started IS NOT NULL")
                     if in_a_night(parse(r[0]))})
    return (next((n for n in reversed(nights) if n < day), None),
            next((n for n in nights if n > day), None))


def night_data(path: Path = DB, day: str | None = None, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    day = day or night_of(now)
    start, end = window(day)
    with contextlib.closing(connect(path)) as db:
        db.execute("BEGIN")          # one moment of the log, also while the collector writes
        pushes, limits, pauses = events_of(db, start, end, now)
        sessions = sessions_of(db, start, end, pauses, now)
        earlier, later = neighbours(db, day)
        collected = db.execute("SELECT value FROM meta WHERE key = 'last_collect'").fetchone()
        questions, became = needs_you(db, start)
        # the badge beside "Tonight" is the same whichever night is asked for
        tonight = night_of(now)
        running_all = running_now(db, collected[0] if collected else None)
        tonight_asks = len(questions if day == tonight else needs_you(db, window(tonight)[0])[0])
    for s in sessions:
        s["asks"] = became.get(s["id"])      # None: no question of this session is on record
    running = [s for s in sessions if s["result"] == "running"]
    return {
        "night": day, "from": stamp(start), "to": stamp(end), "minutes": MINUTES,
        "now": stamp(now), "collected_at": collected[0] if collected else None,
        "earlier": earlier, "later": later, "tonight": tonight, "tonight_asks": tonight_asks, "running_now": running_all,
        "totals": {
            "sessions": len(sessions),
            "cost_usd": round(sum(s["cost_usd"] or 0 for s in sessions), 2),
            "running": len(running),
            "no_session": sum(not s["has_session"] for s in sessions),
            "no_cost": sum(s["cost_usd"] is None and s["result"] != "running" for s in sessions),
        },
        "needs_you": questions,
        "sessions": sessions,
        "pushes": pushes,
        "limits": limits,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="One night of the harness as JSON (read-only).")
    ap.add_argument("--night", help="the evening it began, YYYY-MM-DD (default: the current or last one)")
    ap.add_argument("--db", type=Path, default=DB)
    args = ap.parse_args(argv)
    try:
        data = night_data(args.db, args.night)
    except (sqlite3.Error, ValueError) as exc:
        print(f"night: {exc}", file=sys.stderr)
        return 1
    json.dump(data, sys.stdout, ensure_ascii=False, indent=1)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
