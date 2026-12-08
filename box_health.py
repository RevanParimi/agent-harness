#!/usr/bin/env python3
"""The box's daily health line (StockAgent OPS-005).

One line about the IST day before, appended to SESSION_LOG.md at the first start of a day: the
autopilot's (`autopilot.sh start`, and before each phase) or a session's (CLAUDE.md section 8,
`autopilot.sh health`). It reads the box's logs under ~/devbox and never writes them. No daemon,
no state file and no log of its own: the line in SESSION_LOG.md is the record, so a later start
finds it and writes nothing.

  (no argument)     append yesterday's line, unless SESSION_LOG.md already holds it
  --day YYYY-MM-DD  print that IST day's line; write nothing

peak anon    the highest of mem.log's samples, one a minute (a shorter peak can be missed)
OOM kills    the kernel's out-of-memory kills, as events.log counts them
restarts     restarts of the box: a BOOT line's time less its pid1_up, each restart once
RC exits     RC_EXIT lines of events.log (link A, account A's remote control; B's are not here)
sweep freed  how far the file cache fell over each of sweep.log's sweeps, added up

A log that does not reach the day says "not recorded", never 0; one that begins or ends inside
it says from or to when. A day with no memory sample says its counts may miss events.

Exit 0: the line is written, or was there. Exit 1: SESSION_LOG.md could not be written.
Overrides for tests: AUTOPILOT_MEM_LOG, AUTOPILOT_EVENTS_LOG, AUTOPILOT_SWEEP_LOG,
AUTOPILOT_OWNER_LOG, AUTOPILOT_NOW (a UTC time such as 2026-11-27T00:15:00Z).
"""
from __future__ import annotations

import argparse
import fcntl
import os
import re
import sys
import time
from datetime import date, datetime, timedelta, timezone

sys.dont_write_bytecode = True      # no __pycache__ beside the scripts
sys.path.append(os.path.dirname(os.path.realpath(__file__)))    # python3 -I leaves it out
import box_events  # noqa: E402  (OPS-004: the events log, read and dated the same way)

MEM_LOG = os.environ.get("AUTOPILOT_MEM_LOG") or os.path.expanduser("~/devbox/mem.log")
SWEEP_LOG = os.environ.get("AUTOPILOT_SWEEP_LOG") or os.path.expanduser("~/devbox/sweep.log")

STAMP = r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z)"
# A sample's first line; the process lines under it start with a memory figure.
SAMPLE = re.compile(rf"^== {STAMP} .*?\banon=(\d+)MB\b")
SWEEP = re.compile(rf"^{STAMP} file (\d+)MB -> (\d+)MB\b")
SAMPLE_SLACK_S = 120    # samples are a minute apart: a longer gap at either end of a day is said
BOOT_KILLS = re.compile(r"\boom_kill=(\d+)\b")
KILL_COUNT = re.compile(r"\bcount=(\d+) \(was (\d+)\)")


def epoch(stamp: str) -> int | None:
    try:
        when = datetime.strptime(stamp, "%Y-%m-%dT%H:%M:%SZ")
    except ValueError:
        return None
    return int(when.replace(tzinfo=timezone.utc).timestamp())


def read_matches(path: str, pattern: re.Pattern) -> tuple[list[tuple[int, re.Match]], str]:
    """The log's lines that match, each with its time, and '' - or why it cannot be read."""
    try:
        with open(path, "rb") as fh:
            text = fh.read().decode("utf-8", "replace")
    except OSError as exc:
        return [], exc.strerror or type(exc).__name__
    found = []
    for line in text.split("\n"):
        match = pattern.match(line)
        if match and (when := epoch(match[1])) is not None:
            found.append((when, match))
    return found, ""


# --- the figures, each over one IST day: start <= time < end ---------------------------------

def clock(when: int) -> str:
    return datetime.fromtimestamp(when, box_events.IST).strftime("%H:%M")


def peak_part(start: int, end: int) -> str:
    samples, why = read_matches(MEM_LOG, SAMPLE)
    if why:
        return f"peak anon not known, mem.log cannot be read ({why})"
    today = [(int(m[2]), when) for when, m in samples if start <= when < end]
    if not today:
        return "peak anon: no samples for this day in mem.log, so the counts may miss events"
    anon, when = max(today, key=lambda sample: sample[0])
    times = [t for _, t in today]
    notes = ["1 sample" if len(today) == 1 else f"{len(today):,} samples"]
    if min(times) > start + SAMPLE_SLACK_S:
        notes.append(f"from {clock(min(times))} IST")
    if max(times) < end - SAMPLE_SLACK_S:
        notes.append(f"to {clock(max(times))} IST")
    return f"peak anon {anon:,} MB at {clock(when)} IST ({', '.join(notes)})"


def oom_kills(events: list[box_events.Event], start: int, end: int) -> int:
    """An OOM_KILL line says how far the kernel's counter moved. A BOOT line says where it stood
    when the monitor started, which adds the kills no line has counted yet. Each restart of the
    box starts the counter again at 0."""
    total, life, counter, killed = 0, None, 0, None
    for ev in events:
        if ev.kind == "BOOT":
            if life is None or abs(ev.when - life) > box_events.SAME_RESTART_S:
                # A log cut short can begin with kills of the very restart its first BOOT line
                # speaks of: those are counted already, so the counter stays.
                if not (life is None and killed is not None and killed >= ev.when):
                    counter = 0
                life = ev.when
            found = BOOT_KILLS.search(ev.text)
            now = int(found[1]) if found else counter
            kills = max(0, now - counter)
        elif ev.kind == "OOM_KILL":
            found = KILL_COUNT.search(ev.text)
            now, was = (int(found[1]), int(found[2])) if found else (counter + 1, counter)
            kills = max(1, now - was)
            killed = ev.logged
        else:
            continue
        counter = max(counter, now)
        if start <= ev.logged < end:
            total += kills
    return total


def restarts(events: list[box_events.Event], start: int, end: int) -> int:
    """Counted by when the box restarted, not by when its line was written."""
    seen: list[int] = []
    for ev in events:
        if ev.kind == "BOOT" and not box_events.known_restart(ev.when, seen):
            seen.append(ev.when)
    return sum(start <= when < end for when in seen)


def events_part(start: int, end: int) -> str:
    events, why = box_events.read_events()
    if why:
        return f"OOM kills, restarts and RC exits not known, events.log cannot be read ({why})"
    came_back = restarts(events, start, end)
    first = min(ev.logged for ev in events)
    if first >= end:
        gone = "not recorded (events.log holds nothing this old)"
        if came_back:       # a line written later can still tell of a restart on this day
            return f"OOM kills and RC exits {gone} · restarts {came_back}"
        return f"OOM kills, restarts and RC exits {gone}"
    exits = sum(ev.kind == "RC_EXIT" and start <= ev.logged < end for ev in events)
    since = f" (events.log from {clock(first)} IST)" if first > start else ""
    return (f"OOM kills {oom_kills(events, start, end)} · restarts {came_back} · "
            f"RC exits (link A) {exits}{since}")


def sweep_part(start: int, end: int) -> str:
    sweeps, why = read_matches(SWEEP_LOG, SWEEP)
    if why:
        return f"sweep freed: not recorded (sweep.log cannot be read: {why})"
    # The sweeper writes a line only when it sweeps, and keeps the newest 2,000.
    first = min((when for when, _ in sweeps), default=end)
    if first >= end:
        return "sweep freed: not recorded (sweep.log holds nothing this old)"
    today = [(int(m[2]), int(m[3])) for when, m in sweeps if start <= when < end]
    if not today:
        return "sweep freed 0 MB (no sweep logged)"
    freed = sum(max(0, before - after) for before, after in today)
    count = "1 sweep" if len(today) == 1 else f"{len(today):,} sweeps"
    since = f", sweep.log from {clock(first)} IST" if first > start else ""
    return f"sweep freed {freed:,} MB ({count}{since})"


# --- the line ---------------------------------------------------------------------------------

def heading(day: date) -> str:
    return f"### Box health {day.isoformat()} (IST day)"


def health_line(day: date) -> str:
    start = int(datetime(day.year, day.month, day.day, tzinfo=box_events.IST).timestamp())
    end = start + 86_400
    parts = [heading(day), peak_part(start, end), events_part(start, end), sweep_part(start, end)]
    return " · ".join(parts)


def append_once(day: date) -> str:
    """Append the day's line unless SESSION_LOG.md holds one, and return it ('' when it did).

    The lock is on the log itself, so two starts at one moment cannot write two lines, and no
    other file is made."""
    with open(box_events.OWNER_LOG, "a+", encoding="utf-8", errors="replace") as fh:
        fcntl.flock(fh, fcntl.LOCK_EX)
        fh.seek(0)
        text = fh.read()
        if any(held.startswith(heading(day) + " ") for held in text.split("\n")):
            return ""
        line = health_line(day)
        gap = "" if not text or text.endswith("\n\n") else "\n" if text.endswith("\n") else "\n\n"
        fh.write(f"{gap}{line}\n")
    return line


def today_ist() -> date:
    stamp = os.environ.get("AUTOPILOT_NOW")
    now = epoch(stamp) if stamp else time.time()
    if now is None:
        raise SystemExit(f"box health: AUTOPILOT_NOW is not a UTC time: {stamp}")
    return datetime.fromtimestamp(now, box_events.IST).date()


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="The box's daily health line")
    parser.add_argument("--day", type=date.fromisoformat,
                        help="print that IST day's line; write nothing")
    args = parser.parse_args(argv)
    if args.day:
        print(health_line(args.day))
        return 0
    day = today_ist() - timedelta(days=1)
    try:
        line = append_once(day)
    except OSError as exc:
        print(f"box health: the line for {day} is not written ({box_events.OWNER_LOG}: "
              f"{exc.strerror or type(exc).__name__})", file=sys.stderr)
        return 1
    print(line or f"box health: the line for {day} is already there")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
