#!/usr/bin/env python3
"""The box's crash and anomaly log, read for the autopilot (StockAgent OPS-004).

Reads ~/devbox/events.log and, beside it, the task guard's taskguard/events.log (30 Nov
2026), and writes neither. A BOOT (a restart), OOM_KILL, ANOMALY, TASK_KILL (the guard ended a
runaway command) or TASK_LIMIT (the box refused to start something) line holds the autopilot (no next
phase, no retry, no push) until the owner has seen it. The guard's TASK_LIMIT when nothing was
refused is written down once and holds nothing (HARNESS-35). Other lines, RC_EXIT among them, are only listed.

  check [--runner-down]  write down new events once and mark a phase they cut off
                         exit 0 clear, 10 an event is not seen, 11 the log cannot be read
  seen  [--runner-down]  the same, then mark the events as seen: the autopilot may start again
  status                 memory now and 5 events at most, the unseen ones first (writes nothing)

--runner-down: no autopilot runner is alive, so a phase without a final status is dead.
Overrides for tests: AUTOPILOT_EVENTS_LOG, AUTOPILOT_GUARD_EVENTS, AUTOPILOT_OWNER_LOG, AUTOPILOT_MEMORY_STAT.
Beside this file it writes runs/<id>.status (INTERRUPTED), box-events.json (what is written
down and seen; it does not grow) and box-event-for-handoff.md (the newest 20 lines).
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.realpath(__file__))
RUNS = os.path.join(HERE, "runs")
STATE = os.path.join(HERE, "box-events.json")
LOCK = os.path.join(HERE, "box-events.lock")
HANDOFF = os.path.join(HERE, "box-event-for-handoff.md")
EVENTS_LOG = os.environ.get("AUTOPILOT_EVENTS_LOG") or os.path.expanduser("~/devbox/events.log")
OWNER_LOG = os.environ.get("AUTOPILOT_OWNER_LOG") or "/home/coder/project/SESSION_LOG.md"
MEMORY_STAT = os.environ.get("AUTOPILOT_MEMORY_STAT") or "/sys/fs/cgroup/memory.stat"
# The task guard's incidents. Absent until it has one, so its absence says nothing.
GUARD_LOG = os.environ.get("AUTOPILOT_GUARD_EVENTS") or os.path.join(HERE, "taskguard", "events.log")

IST = timezone(timedelta(hours=5, minutes=30))
STOP_KINDS = ("BOOT", "OOM_KILL", "ANOMALY", "TASK_KILL", "TASK_LIMIT")
# The task guard's TASK_LIMIT when nothing was refused (700 tasks, no command to end): a warning, not a stop.
WARNING_ONLY = "no single runaway command to end"
FINAL = ("DONE", "NOTHING_LEFT", "BLOCKED", "NEEDS_OPUS", "INTERRUPTED", "STOPPED")
SAME_RESTART_S = 30   # two BOOT lines whose restart times are this close tell of one restart
KEPT_RESTARTS = 20
KEPT_HANDOFF_LINES = 20
SHOWN = 5
TEXT_SHOWN = 160
CLEAR, NOT_SEEN, UNREADABLE = 0, 10, 11

# An event line starts with its UTC time and kind. The process lines memlog writes under an
# OOM_KILL or ANOMALY start with a memory figure, so they are not events.
LINE = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z) ([A-Z][A-Z0-9_]*)(?: (.*))?$")
PID1_UP = re.compile(r"\bpid1_up=(\d+)s\b")


class Event:
    def __init__(self, logged: int, kind: str, text: str, line: str):
        self.logged = logged                     # when the line was written
        self.kind = kind
        self.text = "".join(c if c.isprintable() else " " for c in text)
        self.key = hashlib.sha256(line.encode("utf-8")).hexdigest()[:16]
        up = PID1_UP.search(text) if kind == "BOOT" else None
        # When it happened: a BOOT line can be written hours after the restart it reports.
        self.when = logged - int(up.group(1)) if up else logged


def parse(data: bytes) -> list[Event]:
    events = []
    for line in data.decode("utf-8", "replace").split("\n"):
        found = LINE.match(line)
        if not found:
            continue
        try:
            stamp = datetime.strptime(found[1], "%Y-%m-%dT%H:%M:%SZ")
        except ValueError:
            continue
        logged = int(stamp.replace(tzinfo=timezone.utc).timestamp())
        events.append(Event(logged, found[2], found[3] or "", line))
    return events


def read_events() -> tuple[list[Event], str]:
    """Both logs' events, oldest first, and '' - or no events and why a log cannot be read."""
    try:
        with open(EVENTS_LOG, "rb") as fh:
            events = parse(fh.read())
    except OSError as exc:
        return [], exc.strerror or type(exc).__name__
    # The monitor writes a BOOT line each time it starts, so a good log is never without one.
    if not events:
        return [], "it holds no event line"
    try:
        with open(GUARD_LOG, "rb") as fh:
            events += parse(fh.read())
    except FileNotFoundError:
        pass
    except OSError as exc:
        return [], f"the task guard's log: {exc.strerror or type(exc).__name__}"
    return sorted(events, key=lambda ev: ev.logged), ""


# --- what is already written down, and what the owner has seen -------------------------------

def empty_mark() -> dict:
    return {"through": None, "at": [], "restarts": []}


def load_state() -> dict:
    """A missing or damaged file means nothing is known yet: every event counts as new."""
    try:
        with open(STATE, encoding="utf-8") as fh:
            raw = json.load(fh)
        state = {}
        for name in ("recorded", "seen"):
            mark = raw[name]
            through = mark["through"]
            state[name] = {
                "through": None if through is None else int(through),
                "at": [str(k) for k in mark["at"]],
                "restarts": [int(r) for r in mark["restarts"]],
            }
        return state
    except (OSError, ValueError, KeyError, TypeError):
        return {"recorded": empty_mark(), "seen": empty_mark()}


def save_state(state: dict) -> None:
    with open(STATE + ".new", "w", encoding="utf-8") as fh:
        json.dump(state, fh)
        fh.write("\n")
    os.replace(STATE + ".new", STATE)


def known_restart(when: int, restarts: list[int]) -> bool:
    return any(abs(when - other) <= SAME_RESTART_S for other in restarts)


def holds(ev: Event) -> bool:
    return ev.kind in STOP_KINDS and not (ev.kind == "TASK_LIMIT" and WARNING_ONLY in ev.text)


def new_events(events: list[Event], mark: dict) -> list[Event]:
    """The lines of a stop kind, warnings too, that the mark does not cover, each restart once.

    A line counts by when it was written, so a late line is not missed; a restart counts by
    when it happened, so a second line about the same restart is not counted twice."""
    found: list[Event] = []
    restarts = list(mark["restarts"])
    through = mark["through"]
    for ev in events:
        if ev.kind not in STOP_KINDS:
            continue
        if through is not None and (ev.logged < through
                                    or (ev.logged == through and ev.key in mark["at"])):
            continue
        if ev.kind == "BOOT":
            if known_restart(ev.when, restarts):
                continue
            restarts.append(ev.when)
        found.append(ev)
    return found


def new_stops(events: list[Event], mark: dict) -> list[Event]:
    """Those that hold the autopilot."""
    return [ev for ev in new_events(events, mark) if holds(ev)]


def cover(mark: dict, events: list[Event]) -> None:
    for ev in events:
        if ev.kind not in STOP_KINDS:
            continue
        if mark["through"] is None or ev.logged > mark["through"]:
            mark["through"], mark["at"] = ev.logged, []
        if ev.logged == mark["through"] and ev.key not in mark["at"]:
            mark["at"].append(ev.key)
        if ev.kind == "BOOT" and not known_restart(ev.when, mark["restarts"]):
            mark["restarts"] = (mark["restarts"] + [ev.when])[-KEPT_RESTARTS:]


# --- the phase an event cut off ---------------------------------------------------------------

def first_word(path: str) -> str:
    try:
        with open(path, encoding="utf-8", errors="replace") as fh:
            return "".join(fh.read().split())
    except FileNotFoundError:
        return ""


def mark_interrupted(ev: Event, runner_down: bool) -> str:
    """Mark the phase this event cut off and return its id, or '' if it cut none off.

    A restart ends every process, so the phase running then was cut off. After an OOM_KILL or
    ANOMALY a phase may still be working, so it is judged only when no runner is alive."""
    if ev.kind != "BOOT" and not runner_down:
        return ""
    try:
        names = os.listdir(RUNS)
    except FileNotFoundError:
        return ""
    started = [(os.stat(os.path.join(RUNS, n)).st_mtime, n[:-3]) for n in names if n.endswith(".sh")]
    before = [p for p in started if p[0] <= ev.when]
    if not before:
        return ""
    run = max(before)[1]          # one phase runs at a time: the latest one started before it
    base = os.path.join(RUNS, run)
    if first_word(base + ".status") in FINAL:
        return ""
    if os.path.exists(base + ".exited") and os.stat(base + ".exited").st_mtime < ev.when:
        return ""                 # its session had already ended
    with open(base + ".status", "w", encoding="utf-8") as fh:
        fh.write("INTERRUPTED\n")
    return run


# --- words ------------------------------------------------------------------------------------

def ist(epoch: float) -> str:
    return datetime.fromtimestamp(epoch, IST).strftime("%d %b %H:%M IST")


def describe(ev: Event) -> str:
    text = ev.text if len(ev.text) <= TEXT_SHOWN else ev.text[:TEXT_SHOWN] + "…"
    if ev.kind == "BOOT":
        return f"BOOT: the box restarted at {ist(ev.when)} (logged {ist(ev.logged)}) {text}".rstrip()
    return f"{ev.kind} at {ist(ev.logged)} {text}".rstrip()


def newest(events: list[Event]) -> list[str]:
    lines = [describe(ev) for ev in events[-SHOWN:]]
    if len(events) > SHOWN:
        lines.insert(0, f"{len(events) - SHOWN} earlier event(s) not listed here")
    return lines


def add_to_owner_log(title: str, lines: list[str]) -> None:
    stamp = datetime.now(IST).strftime("%Y-%m-%d %H:%M")
    with open(OWNER_LOG, "a", encoding="utf-8") as fh:
        fh.write(f"\n### {stamp} IST · autopilot · {title}\n" + "".join(f"- {x}\n" for x in lines))


def add_to_handoff(lines: list[str]) -> None:
    try:
        with open(HANDOFF, encoding="utf-8", errors="replace") as fh:
            old = fh.read().splitlines()
    except FileNotFoundError:
        old = []
    kept = (old + [f"- {x}" for x in lines])[-KEPT_HANDOFF_LINES:]
    with open(HANDOFF + ".new", "w", encoding="utf-8") as fh:
        fh.write("\n".join(kept) + "\n")
    os.replace(HANDOFF + ".new", HANDOFF)


# --- commands ---------------------------------------------------------------------------------

def unreadable(why: str) -> int:
    print(f"box: the events log cannot be read ({EVENTS_LOG}: {why})")
    print("  This is not all clear: the autopilot starts nothing and pushes nothing.")
    print("  Look at the monitor: tmux session memlog.")
    return UNREADABLE


def check(runner_down: bool, then_seen: bool = False) -> int:
    events, why = read_events()
    if why:
        return unreadable(why)
    state = load_state()
    pending = new_stops(events, state["seen"])
    cut = [run for run in (mark_interrupted(ev, runner_down) for ev in pending) if run]
    new = new_events(events, state["recorded"])
    unrecorded = [ev for ev in new if holds(ev)]
    warnings = [ev for ev in new if not holds(ev)]
    if warnings:
        add_to_owner_log("box warning, nothing is held", newest(warnings))
    if unrecorded or cut:
        facts = newest(unrecorded) + [f"Phase {r} was interrupted; it is not resumed." for r in cut]
        add_to_handoff(facts)
        add_to_owner_log("box event", facts + [
            "Until it is marked as seen (autopilot.sh seen), the autopilot starts nothing and pushes nothing."])
    if unrecorded or cut or warnings:
        cover(state["recorded"], events)
        save_state(state)
    if not pending:
        print("box: nothing new")
        return CLEAR
    kinds = ", ".join(sorted({ev.kind for ev in pending}))
    head = "marked as seen" if then_seen else "not seen, the autopilot holds"
    print(f"box: {len(pending)} event(s) {head}: {kinds}")
    for line in newest(pending):
        print(f"  {line}")
    for run in cut:
        print(f"  Phase {run} was interrupted; it is not resumed.")
    if then_seen:
        cover(state["seen"], events)
        save_state(state)
        add_to_owner_log("box event marked as seen", newest(pending))
        print("  The autopilot may start again: autopilot.sh start")
        return CLEAR
    print("  When the owner has seen them: autopilot.sh seen, then autopilot.sh start")
    return NOT_SEEN


def memory_now() -> str:
    try:
        with open(MEMORY_STAT, encoding="ascii") as fh:
            stat = dict(line.split() for line in fh if line.strip())
        anon, file = (int(stat[k]) // 1048576 for k in ("anon", "file"))
    except (OSError, ValueError, KeyError):
        return f"box memory now: cannot be read ({MEMORY_STAT})"
    return f"box memory now: anon {anon:,} MB, file {file:,} MB"


def status() -> int:
    print(memory_now())
    events, why = read_events()
    if why:
        return unreadable(why)
    pending = {ev.key for ev in new_stops(events, load_state()["seen"])}
    listed: list[Event] = []
    restarts: list[int] = []
    for ev in events:
        if ev.kind == "BOOT":
            if known_restart(ev.when, restarts):
                continue
            restarts.append(ev.when)
        listed.append(ev)
    # Events not seen are never pushed off the list by later ones.
    shown = [ev for ev in listed if ev.key in pending][-SHOWN:]
    others = [ev for ev in listed if ev.key not in pending]
    room = SHOWN - len(shown)
    shown = sorted(shown + (others[-room:] if room else []), key=lambda ev: ev.logged)
    print(f"box events, {len(shown)} of {len(listed)}, newest last ({EVENTS_LOG}):")
    for ev in shown:
        print(f"  {'NOT SEEN  ' if ev.key in pending else ''}{describe(ev)}")
    if pending:
        print(f"{len(pending)} event(s) not seen: the autopilot starts nothing and pushes nothing "
              "(autopilot.sh seen)")
    return CLEAR


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="The box's events, for the autopilot")
    parser.add_argument("command", choices=("check", "seen", "status"))
    parser.add_argument("--runner-down", action="store_true")
    args = parser.parse_args(argv)
    if args.command == "status":
        return status()
    with open(LOCK, "w", encoding="ascii") as lock:     # a runner and a status may ask at once
        fcntl.flock(lock, fcntl.LOCK_EX)
        return check(args.runner_down, then_seen=args.command == "seen")


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
