#!/usr/bin/env python3
"""Free a phase that waits on something that will never come (owner, 9 Dec 2026: "i want these
fixed and monitoring to happen automatically").

On 9 Dec, phase 1209-1356-p3 sat idle 2 h 45 min. It had left two background shells waiting with
`while pgrep -f "guarded_suite.py"; do sleep 15; done`. The pattern is in the waiting shell's own
command line (and in the phase's prompt, which Claude carries in its arguments), so pgrep always
found something, though the suite had passed at 14:59. The phase's turn had ended; it would wake
only when its shells ended.

  rescue.py --root PID [--kill]    the phase under PID (the tmux pane's shell, or Claude itself):
                                   print its stale wait loops, and with --kill end them, so
                                   Claude sees them end and goes on. Also ends orphaned
                                   Claude shells on the box that only sleep (a dead session's
                                   poller), older than ORPHAN_MIN.
  rescue.py --root PID --list      one line per background shell of the phase: age, what it runs
  rescue.py --root PID --busy      exit 0 if a background shell still runs real work
  rescue.py --root PID --waits     exit 0 if a background shell of the phase names live work outside
                                   the pane (HARNESS-19): a bench or replay driver (their own tmux
                                   server), or a real process by its pgrep pattern or literal PID
  rescue.py --active PATH MIN      exit 0 if the transcript at PATH has a turn entry, or a subagent's
                                   file was written, in the last MIN minutes

Stale wait loop: a Claude background shell, older than STALE_MIN, whose command tests
`pgrep -f PATTERN`, while no process matches PATTERN apart from Claude, Claude's shell wrappers,
and the loop's own processes. Nothing else is ended: a shell that runs real work (any process
that is not a sleep or a pgrep) is never touched.

Prints one line per shell ended. Exit 0 if it ended any (or a question above is yes), 1 otherwise.
Reads /proc and, for --active, the transcript; no network, no files written.
"""
from __future__ import annotations

import glob
import json
import os
import re
import signal
import sys
import time
from datetime import datetime

STALE_MIN = 10     # a wait loop younger than this is left alone: what it waits for may be starting
ORPHAN_MIN = 180   # an orphaned Claude shell that only sleeps this long is a dead session's poller
WRAPPER = "/shell-snapshots/"   # Claude Code's background shells source a snapshot from here
WAITING = {"sleep", "pgrep", "timeout", "tail", "cat", "true"}   # what a waiting loop runs
DRIVERS = {"bench_run.py", "replay.py"}   # the harness's long runs, started in their own tmux server
OWN_RUNS = {"prepush-suite.sh", "story-suite.sh"}    # the push's suite and a story's, on their own (HARNESS-31)
_OWN_NAMED = re.compile(r"autopilot\.sh\s+pushing\s+wait|runs/suite/")     # how a wait names one of them
# how a wait loop names one of them: its tmux socket or session, its script or its results folder
_DRIVER_NAMED = re.compile(r"-L\s*replay\b|bench_run\.py|replay\.py|bench-driver|bench-runs/")
_WAITED_PID = re.compile(r"(?:\bkill\s+-0\s+|--pid[= ])(\d+)\b")   # literal only: a $VAR is not seen
TAIL_B = 1 << 20   # how much of a transcript's end is read for its newest turn


def read_procs() -> dict[int, dict]:
    """pid -> {ppid, age (s), argv, text}, from /proc."""
    hz = os.sysconf("SC_CLK_TCK")
    with open("/proc/uptime") as fh:
        up = float(fh.read().split()[0])
    out = {}
    for d in os.listdir("/proc"):
        if not d.isdigit():
            continue
        try:
            with open(f"/proc/{d}/stat") as fh:
                st = fh.read()
            with open(f"/proc/{d}/cmdline", "rb") as fh:
                argv = [a.decode(errors="replace") for a in fh.read().split(b"\0") if a]
        except OSError:
            continue
        rest = st[st.rfind(")") + 2:].split()
        out[int(d)] = {"ppid": int(rest[1]), "age": up - int(rest[19]) / hz,
                       "argv": argv, "text": " ".join(argv)}
    return out


def name(p: dict) -> str:
    return os.path.basename(p["argv"][0]) if p["argv"] else ""


def descendants(procs: dict, pid: int) -> list[int]:
    kids: dict[int, list[int]] = {}
    for q, p in procs.items():
        kids.setdefault(p["ppid"], []).append(q)
    out, todo = [], [pid]
    while todo:
        for k in kids.get(todo.pop(), []):
            out.append(k)
            todo.append(k)
    return out


def is_claude(p: dict) -> bool:
    """Claude Code: the `claude` launcher, or the versioned binary it may run under."""
    return name(p) == "claude" or "/claude/versions/" in (p["argv"][0] if p["argv"] else "")


def is_wrapper(p: dict) -> bool:
    return name(p) in ("bash", "sh") and WRAPPER in p["text"]


def shells(procs: dict, root: int) -> list[int]:
    """The Claude background shells under root (root may be Claude, or the pane's shell)."""
    tree = [root] + descendants(procs, root)
    claudes = [q for q in tree if q in procs and is_claude(procs[q])]
    return [q for c in claudes for q in descendants(procs, c)
            if procs[q]["ppid"] == c and is_wrapper(procs[q])]


_PGREP = re.compile(r"""\bpgrep\s+(?:-[A-Za-z]+\s+)*?-[A-Za-z]*f[A-Za-z]*\s+(?:-[A-Za-z]+\s+)*"""
                    r"""(?:"([^"]+)"|'([^']+)'|([^\s;|&)]+))""")


def patterns(text: str) -> list[str]:
    text = text.replace("'\"'\"'", "'")          # the shell's quoting of ' inside eval '...'
    return [a or b or c for a, b, c in _PGREP.findall(text)]


def works(procs: dict, pid: int) -> bool:
    """Does the shell run anything but waiting (sleep, pgrep and friends)?"""
    return any(name(procs[q]) not in WAITING and not is_wrapper(procs[q])
               for q in descendants(procs, pid) if q in procs)


def live(procs: dict, pats: list[str], skip: set[int], unread: bool = True,
         never: frozenset[str] = frozenset({"pgrep"})) -> bool:
    """Does a real process (not Claude or a shell wrapper, not named in never, not in skip) match a
    pattern? A pattern that cannot be read answers `unread`: rescue leaves what it cannot judge."""
    for pat in pats:
        try:
            rx = re.compile(pat)
        except re.error:
            if unread:
                return True
            continue
        if any(rx.search(o["text"]) for q, o in procs.items()
               if not (q in skip or is_claude(o) or is_wrapper(o) or name(o) in never)):
            return True
    return False


def driver(p: dict) -> bool:
    """A bench or replay run's own process: python running one of DRIVERS."""
    return name(p).startswith("python") and any(os.path.basename(a) in DRIVERS for a in p["argv"][1:])


def waits_outside(procs: dict, root: int, mine: list[int]) -> bool:
    """Does a background shell of the phase wait on live work that is not a child of its pane
    (HARNESS-19, 17 Dec 2026: a phase waiting on the bench driver was called idle)? Only what the
    shell names counts, so a phase stuck on something else is not held by a bench that happens to
    run. A tmux server's command line is its first client's, not work."""
    tree = {root, *descendants(procs, root)}
    driving = any(driver(p) for q, p in procs.items() if q not in tree)
    own = any(name(p) in ("bash", "sh") and any(os.path.basename(a) in OWN_RUNS for a in p["argv"][1:3])
              for q, p in procs.items() if q not in tree)
    for s in mine:
        text = procs[s]["text"]
        if driving and _DRIVER_NAMED.search(text) or own and _OWN_NAMED.search(text):
            return True
        if any(int(q) in procs and int(q) not in tree for q in _WAITED_PID.findall(text)):
            return True
        if live(procs, patterns(text), tree, unread=False, never=frozenset({"pgrep", "tmux"})):
            return True
    return False


def newest_turn(transcript: str) -> float | None:
    """The time of the newest turn entry (assistant or user, by the entry's own time: Claude Code
    appends other entries to an idle session's file), read from the end, further back while none
    is whole in what was read."""
    size = TAIL_B
    while True:
        try:
            with open(transcript, "rb") as fh:
                end = fh.seek(0, os.SEEK_END)
                fh.seek(max(0, end - size))
                lines = fh.read().split(b"\n")
        except OSError:
            return None
        for line in reversed(lines):
            try:
                entry = json.loads(line)
                if entry.get("type") in ("assistant", "user"):
                    return datetime.fromisoformat(entry["timestamp"].replace("Z", "+00:00")).timestamp()
            except (ValueError, KeyError, AttributeError):
                pass
        if size >= end:
            return None
        size *= 4


def active(transcript: str, minutes: float, now: float | None = None) -> bool:
    """Has the session worked in the last `minutes`? Its newest turn entry, or a subagent's file."""
    if not transcript:
        return False
    now = time.time() if now is None else now
    at = newest_turn(transcript)
    if at is not None and now - at < minutes * 60:
        return True
    for sub in glob.glob(glob.escape(transcript.removesuffix(".jsonl")) + "/subagents/*.jsonl"):
        try:
            if now - os.path.getmtime(sub) < minutes * 60:
                return True
        except OSError:
            pass
    return False


def stale(procs: dict, pid: int, min_age_s: float = STALE_MIN * 60) -> bool:
    p = procs[pid]
    pats = patterns(p["text"])
    if not pats or p["age"] < min_age_s or works(procs, pid):
        return False
    return not live(procs, pats, {pid, *descendants(procs, pid)})   # something real matches: a true wait


def orphans(procs: dict, min_age_s: float = ORPHAN_MIN * 60) -> list[int]:
    """Claude shells whose session is gone (parent is init) and that only sleep, or wait stale."""
    out = []
    for q, p in procs.items():
        if p["ppid"] != 1 or not is_wrapper(p) or works(procs, q):
            continue
        if p["age"] >= min_age_s or stale(procs, q):
            out.append(q)
    return out


def short(p: dict, width: int = 110) -> str:
    m = re.search(r"eval '(.*?)' < /dev/null", p["text"], re.S)
    s = (m.group(1) if m else p["text"]).replace("'\"'\"'", "'")
    s = " ".join(s.split())
    return s if len(s) <= width else s[:width - 1] + "…"


def age(p: dict) -> str:
    m = int(p["age"] // 60)
    return f"{m // 60} h {m % 60} min" if m >= 60 else f"{m} min"


def end(procs: dict, pid: int) -> None:
    for q in [pid] + descendants(procs, pid):
        try:
            os.kill(q, signal.SIGTERM)
        except OSError:
            pass


def main(argv: list[str], procs: dict | None = None) -> int:
    if "--active" in argv:
        path, minutes = argv[argv.index("--active") + 1:][:2]
        return 0 if active(path, float(minutes)) else 1
    if "--root" not in argv:
        print(__doc__.strip().splitlines()[0])
        return 2
    root = int(argv[argv.index("--root") + 1])
    procs = read_procs() if procs is None else procs
    mine = [s for s in shells(procs, root) if s in procs]
    if "--list" in argv:
        for s in mine:
            print(f"pid {s}, {age(procs[s])}{', running work' if works(procs, s) else ''}: "
                  f"{short(procs[s])}")
        return 0 if mine else 1
    if "--busy" in argv:
        return 0 if any(works(procs, s) for s in mine) else 1
    if "--waits" in argv:
        return 0 if waits_outside(procs, root, mine) else 1
    found = [(s, "stale wait loop of this phase") for s in mine if stale(procs, s)]
    found += [(s, "orphaned poller of a finished session") for s in orphans(procs)]
    for s, why in found:
        if "--kill" in argv:
            end(procs, s)
        print(f"{'ended' if '--kill' in argv else 'would end'} pid {s} ({why}, {age(procs[s])}): "
              f"{short(procs[s], 80)}")
    return 0 if found else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
