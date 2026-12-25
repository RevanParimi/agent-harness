#!/usr/bin/env python3
"""The box's task guard (owner, 30 Nov 2026: "add guard", with logs that show why).

The container allows 1,000 processes and threads together (pids.max). At that cap nothing new
starts and the Remote Control links crash, as at 07:03 IST on 30 Nov. This watches the count,
keeps what led up to trouble, and ends a runaway command before the box reaches the cap.

Writes only in taskguard/ beside this file (never in ~/devbox):
  guard.log    a sample a minute, every 2 s while the count is high, link and monitor events
  events.log   TASK_KILL and TASK_LIMIT lines; they hold the autopilot until "seen"
              (not the TASK_LIMIT of 700 tasks with nothing refused: a warning)
  incidents/   one report each: the processes, thread names, working folder, the script that
               ran, who started it, and the two minutes before

It never signals the editor, Claude, tmux or the box and autopilot scripts. It is one process
with one thread, so it needs nothing new from a box that is already full.
"""
from __future__ import annotations

import argparse
import collections
import fcntl
import os
import re
import signal
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.realpath(__file__))
IST = timezone(timedelta(hours=5, minutes=30))
HOME = "/home/coder"

# Measured 30 Nov 2026, a full test run with the editor and 3 chats open: the box peaked at 327
# tasks (124 before it), and the whole test command held about 200. See README "Task guard".
# 700, not higher: at about 500 new threads a second (the 07:03 script) the count passes the
# trigger by about 90 before the command is stopped.
KILL_AT = 700          # tasks in the box at which a runaway is ended
HIGH_AT = 500          # tasks from which every 2 s is logged
MIN_VICTIM = 300       # a command smaller than this is never ended (a test run is about 200)
POLL_S = 0.2
SCAN_S = 1.0
SETTLE_S = 2.0         # after ending a command, the wait before another may be ended
SAMPLE_S = 60.0
HIGH_SAMPLE_S = 2.0
HISTORY = 120          # one-second samples kept for a report
LIMIT_EVERY_S = 600.0  # at most one TASK_LIMIT event in this long
LOG_BYTES = 5_000_000

BOX_SCRIPTS = (f"{HOME}/devbox/", f"{HOME}/.local/bin/rc-b-loop", f"{HOME}/project/autopilot/")
LINKS = {"a": "rc", "b": "rc-b"}                 # account -> tmux session of its link
MEMLOG = f"{HOME}/devbox/memlog.sh"
BOOT = f"{HOME}/devbox/boot.sh"
NOTABLE = re.compile(r"Session failed|Error|Aborted|panic|crashed|fork:|timed out|Reconnect", re.I)
URL = re.compile(r"https://claude\.ai/\S+")
SECRET = re.compile(r"(?i)((?:token|secret|password|api[_-]?key|authorization)[\"']?\s*[=: ]\s*)\S+")


def clean(text: str, limit: int = 300) -> str:
    text = SECRET.sub(r"\1***", URL.sub("<claude.ai link>", text))
    text = "".join(c if c.isprintable() else " " for c in text)
    return text if len(text) <= limit else text[:limit] + "…"


class Proc:
    __slots__ = ("pid", "ppid", "pgrp", "threads", "state", "start", "argv", "exe")

    def __init__(self, pid, ppid, pgrp, threads, state="S", start=0, argv=(), exe=""):
        self.pid, self.ppid, self.pgrp, self.threads = pid, ppid, pgrp, threads
        self.state, self.start, self.argv, self.exe = state, start, list(argv), exe

    def command(self, limit: int = 300) -> str:
        return clean(" ".join(self.argv) or f"[{self.state}]", limit)


def read_proc(pid: int) -> Proc | None:
    try:
        with open(f"/proc/{pid}/stat", "rb") as fh:
            fields = fh.read().rsplit(b")", 1)[1].split()
        with open(f"/proc/{pid}/cmdline", "rb") as fh:
            argv = [a.decode("utf-8", "replace") for a in fh.read().split(b"\0") if a]
    except (OSError, IndexError):
        return None
    try:
        exe = os.readlink(f"/proc/{pid}/exe")
    except OSError:
        exe = ""
    return Proc(pid, int(fields[1]), int(fields[2]), int(fields[17]), fields[0].decode(),
                int(fields[19]), argv, exe)


def scan() -> dict[int, Proc]:
    found = {}
    for name in os.listdir("/proc"):
        if name.isdigit():
            proc = read_proc(int(name))
            if proc:
                found[proc.pid] = proc
    return found


def protected(proc: Proc, me: int) -> bool:
    """Judged by the program that runs, never by words in its arguments: a runaway script in
    /tmp/claude-1000 is not Claude."""
    if proc.pid in (1, me):
        return True
    exe = proc.exe.removesuffix(" (deleted)")
    first = proc.argv[0] if proc.argv else ""
    program = os.path.basename(exe or first.split(" ")[0])
    if exe.startswith("/usr/lib/code-server/"):
        return True
    if "/.local/share/claude/versions/" in exe or exe.endswith("/native-binary/claude"):
        return True
    if program in ("tmux", "tmux: server", "dumb-init") or first.startswith("tmux"):
        return True
    if program in ("bash", "dash", "sh", "zsh") and len(proc.argv) > 1:
        return proc.argv[1].startswith(BOX_SCRIPTS)
    return False


def descends(pid: int, ancestor: int, procs: dict[int, Proc]) -> bool:
    seen = set()
    while pid in procs and pid not in seen:
        seen.add(pid)
        pid = procs[pid].ppid
        if pid == ancestor:
            return True
    return False


def commands(procs: dict[int, Proc], me: int, only_under: int | None = None) -> list[list[Proc]]:
    """The unprotected processes, grouped into commands, largest first.

    A command is a process tree under a protected parent; trees that share a process group are
    one command, so children handed to PID 1 are still counted together."""
    free = {pid: p for pid, p in procs.items()
            if not protected(p, me) and (only_under is None or descends(pid, only_under, procs))}
    groups: dict[int, list[Proc]] = collections.defaultdict(list)
    for proc in free.values():
        root, seen = proc, set()
        while root.ppid in free and root.pid not in seen:
            seen.add(root.pid)
            root = free[root.ppid]
        groups[root.pgrp].append(proc)
    return sorted(groups.values(), key=lambda g: sum(p.threads for p in g), reverse=True)


def label(group: list[Proc]) -> str:
    """The largest member, said short: program and the first script or word it was given."""
    top = max(group, key=lambda p: p.threads)
    if not top.argv:
        return "?"
    words = [a for a in top.argv[1:] if not a.startswith("-")]
    return clean(f"{os.path.basename(top.argv[0])} {os.path.basename(words[0]) if words else ''}".strip(), 60)


def holders(procs: dict[int, Proc], me: int) -> list[tuple[int, str]]:
    """Tasks by holder, protected ones too, for the log."""
    totals: collections.Counter = collections.Counter()
    free = set()
    for group in commands(procs, me):
        totals[label(group)] += sum(p.threads for p in group)
        free.update(p.pid for p in group)
    for proc in procs.values():
        if proc.pid in free:
            continue
        if "code-server" in proc.exe:
            name = "editor"
        elif "claude" in proc.exe:
            name = "claude link" if "remote-control" in proc.argv else "claude chat"
        else:
            name = "box scripts"
        totals[name] += proc.threads
    return [(n, name) for name, n in totals.most_common()]


def stamp() -> str:
    return datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S IST")


class Guard:
    def __init__(self, args):
        self.args = args
        self.me = os.getpid()
        self.out = args.out
        os.makedirs(os.path.join(self.out, "incidents"), exist_ok=True)
        self.history: collections.deque = collections.deque(maxlen=HISTORY)
        self.refused = self.read_refused()
        self.last_scan = self.last_sample = self.last_links = self.last_slow = 0.0
        self.last_limit = self.last_nokill = -1e9
        self.last_memlog_start = -1e9
        self.settled_at = 0.0
        self.links: dict[int, tuple[str, float]] | None = None
        self.captures: list[list] = []                 # [session, tries left, next try]
        self.noted: set[str] | None = None

    # --- reading and writing ------------------------------------------------------------------
    def read_number(self, name: str) -> int:
        with open(os.path.join(self.args.cgroup, name)) as fh:
            return int(fh.read().split()[0])

    def read_refused(self) -> int:
        try:
            with open(os.path.join(self.args.cgroup, "pids.events")) as fh:
                return int(fh.read().split()[1])
        except (OSError, ValueError, IndexError):
            return 0

    def memory(self) -> str:
        try:
            with open(os.path.join(self.args.cgroup, "memory.stat")) as fh:
                stat = dict(line.split() for line in fh if line.strip())
            return f"anon={int(stat['anon']) // 1048576}MB"
        except (OSError, ValueError, KeyError):
            return "anon=?"

    def append(self, name: str, text: str) -> None:
        path = os.path.join(self.out, name)
        try:
            if name == "guard.log" and os.path.getsize(path) > LOG_BYTES:
                os.replace(path, path + ".1")
        except OSError:
            pass
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(text + "\n")

    def log(self, kind: str, text: str) -> None:
        self.append("guard.log", f"{stamp()}  {kind} {text}")

    def event(self, kind: str, text: str) -> None:
        utc = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        self.append("events.log", f"{utc} {kind} {text}")

    def summary(self, procs, tasks: int) -> str:
        top = ", ".join(f"{name}={n}" for n, name in holders(procs, self.me)[:5])
        return f"tasks={tasks} {self.memory()} refused={self.read_refused()} top: {top}"

    # --- reports and ending a runaway ----------------------------------------------------------
    def report(self, title: str, tasks: int, procs, victim: list[Proc] | None) -> str:
        name = datetime.now(IST).strftime("%Y%m%d-%H%M%S") + f"-{title}.txt"
        out = [f"{title} at {stamp()}",
               f"tasks {tasks} of the box's cap; guard ends commands from {self.args.kill_at}",
               f"{self.memory()}; starts refused by the box so far: {self.read_refused()}",
               "", "WHO HELD THE TASKS"]
        out += [f"  {n:5d}  {holder}" for n, holder in holders(procs, self.me)[:12]]
        if victim:
            out += ["", "THE COMMAND (threads, pid, parent, state, working folder, command)"]
            scripts = {}
            for proc in sorted(victim, key=lambda p: p.threads, reverse=True)[:40]:
                try:
                    cwd = os.readlink(f"/proc/{proc.pid}/cwd")
                except OSError:
                    cwd = "?"
                out.append(f"  {proc.threads:5d}  {proc.pid}  {proc.ppid}  {proc.state}  {cwd}\n"
                           f"         {proc.command(600)}")
                if proc.threads >= 20:
                    out.append("         thread names: " + self.thread_names(proc.pid))
                for arg in proc.argv[1:]:
                    path = os.path.join(cwd, arg)
                    if re.search(r"\.(py|sh|mjs|js)$", arg) and len(scripts) < 4:
                        try:
                            if os.path.getsize(path) <= 65536:
                                with open(path, encoding="utf-8", errors="replace") as fh:
                                    scripts[path] = fh.read()
                        except OSError:
                            pass
            out += ["", "STARTED BY (nearest first)"]
            ids = {p.pid for p in victim}
            pid = next((p.ppid for p in victim if p.ppid not in ids), 0)
            for _ in range(6):
                if pid not in procs:
                    break
                out.append(f"  {pid}  {procs[pid].command(300)}")
                pid = procs[pid].ppid
            runs = {r for p in victim if (r := self.run_id(p.pid))}
            if runs:
                out.append(f"  autopilot phase: {', '.join(sorted(runs))}")
            for path, text in scripts.items():
                out += ["", f"SCRIPT {path}", clean_block(text)]
        out += ["", f"BEFORE (one line a second, up to {HISTORY})"]
        out += [f"  {line}" for line in self.history]
        with open(os.path.join(self.out, "incidents", name), "w", encoding="utf-8") as fh:
            fh.write("\n".join(out) + "\n")
        return f"incidents/{name}"

    @staticmethod
    def thread_names(pid: int) -> str:
        names: collections.Counter = collections.Counter()
        try:
            for tid in os.listdir(f"/proc/{pid}/task"):
                try:
                    with open(f"/proc/{pid}/task/{tid}/comm") as fh:
                        names[fh.read().strip()] += 1
                except OSError:
                    pass
        except OSError:
            return "?"
        return ", ".join(f"{n} x{c}" for n, c in names.most_common(8))

    @staticmethod
    def run_id(pid: int) -> str:
        """Only this one name is read from a process's environment."""
        try:
            with open(f"/proc/{pid}/environ", "rb") as fh:
                for item in fh.read().split(b"\0"):
                    if item.startswith(b"AUTOPILOT_RUN_ID="):
                        return clean(item.split(b"=", 1)[1].decode("utf-8", "replace"), 60)
        except OSError:
            pass
        return ""

    @staticmethod
    def signal_all(group: list[Proc], sig: int) -> int:
        sent = 0
        for proc in group:
            now = read_proc(proc.pid)
            if now is None or now.start != proc.start:     # gone, or the number reused
                continue
            try:
                os.kill(proc.pid, sig)
                sent += 1
            except OSError:
                pass
        return sent

    def end_runaway(self, tasks: int) -> bool:
        """True if a command was ended."""
        procs = scan()
        found = commands(procs, self.me, self.args.only_under)
        if not found or sum(p.threads for p in found[0]) < self.args.min_victim:
            if time.monotonic() - self.last_nokill > LIMIT_EVERY_S:
                self.last_nokill = time.monotonic()
                where = self.report("TASK_LIMIT", tasks, procs, found[0] if found else None)
                self.log("HIGH_NO_VICTIM", f"{self.summary(procs, tasks)}; nothing ended; {where}")
                self.event("TASK_LIMIT", f"tasks={tasks} no single runaway command to end; {where}")
            return False
        victim = found[0]
        for _ in range(5):                                  # freeze it, and what it just started
            self.signal_all(victim, signal.SIGSTOP)
            procs = scan()
            roots = {p.pid for p in victim}
            fresh = [p for p in procs.values() if p.pid not in roots and p.ppid in roots
                     and not protected(p, self.me)]
            victim = [procs[p.pid] for p in victim if p.pid in procs] + fresh
            if not fresh:
                break
        size, what = sum(p.threads for p in victim), label(victim)
        try:
            where = self.report("TASK_KILL", tasks, procs, victim)
        except Exception as exc:                            # a report never delays the ending
            where = f"report failed: {type(exc).__name__}: {exc}"
        ended = self.signal_all(victim, signal.SIGKILL)
        self.log("TASK_KILL", f"tasks={tasks} ended {ended} process(es), {size} tasks: {what}; {where}")
        self.event("TASK_KILL", f"tasks={tasks} ended {size} tasks: {what}; {where}")
        return True

    # --- links and the memory logger ---------------------------------------------------------
    def tmux_pane(self, session: str) -> list[str] | None:
        try:
            done = subprocess.run(["tmux", "capture-pane", "-p", "-J", "-S", "-300", "-t", f"={session}:"],
                                  capture_output=True, text=True, errors="replace", timeout=5)
        except (OSError, subprocess.SubprocessError):
            return None                                     # a full box cannot start tmux: retry
        if done.returncode != 0:
            return None
        return [clean(line.rstrip(), 240) for line in done.stdout.splitlines() if line.strip()]

    def watch_links(self, procs, tasks: int) -> None:
        now = {}
        for proc in procs.values():
            if "remote-control" in proc.argv and "--capacity" in proc.argv and "claude" in proc.exe:
                parent = " ".join(procs[proc.ppid].argv) if proc.ppid in procs else ""
                account = "b" if "rc-b-loop" in parent else "a" if "rc-loop.sh" in parent else "?"
                known = self.links.get(proc.pid) if self.links else None
                now[proc.pid] = (account, known[1] if known else time.monotonic())
        if self.links is not None:
            for pid, (account, since) in self.links.items():
                if pid not in now:
                    recent = max((int(line.split("tasks=")[1].split()[0]) for line in
                                  list(self.history)[-60:] if "tasks=" in line), default=tasks)
                    self.log("LINK_EXIT", f"account {account} pid {pid} after "
                             f"{(time.monotonic() - since) / 60:.0f} min seen; {self.summary(procs, tasks)}; "
                             f"highest tasks in the last minute {recent}")
                    if account in LINKS:
                        self.captures.append([LINKS[account], 24, time.monotonic() + 2])
            for pid, (account, _) in now.items():
                if pid not in self.links:
                    self.log("LINK_UP", f"account {account} pid {pid}")
        self.links = now

    def capture_pending(self) -> None:
        for item in list(self.captures):
            session, tries, due = item
            if time.monotonic() < due:
                continue
            lines = self.tmux_pane(session)
            if lines is None and tries > 1:
                item[1], item[2] = tries - 1, time.monotonic() + 5
                continue
            self.captures.remove(item)
            body = "\n".join("      " + line for line in (lines or ["(the screen could not be read)"])[-40:])
            self.log("LINK_SCREEN", f"{session}, last lines after the exit:\n{body}")

    def watch_slow(self, procs) -> None:
        """Once a minute: errors on the link screens, and the memory logger."""
        fresh = self.noted is None
        self.noted = self.noted or set()
        for account, session in LINKS.items():
            for line in self.tmux_pane(session) or []:
                if NOTABLE.search(line) and f"{session} {line}" not in self.noted:
                    self.noted.add(f"{session} {line}")
                    if not fresh:
                        self.log("LINK_NOTE", f"account {account}: {line}")
        running = any(len(p.argv) > 1 and p.argv[1] == MEMLOG for p in procs.values())
        if not running and os.path.exists(BOOT) and time.monotonic() - self.last_memlog_start > 600:
            self.last_memlog_start = time.monotonic()
            self.log("MEMLOG_DOWN", "the memory logger is not running; starting it with boot.sh")
            try:
                subprocess.run([BOOT], timeout=30, capture_output=True)
            except (OSError, subprocess.SubprocessError) as exc:
                self.log("MEMLOG_DOWN", f"boot.sh failed: {type(exc).__name__}")

    # --- the loop ----------------------------------------------------------------------------------
    def step(self) -> None:
        clock = time.monotonic()
        tasks = self.read_number("pids.current")
        if tasks >= self.args.kill_at and clock >= self.settled_at:
            if self.end_runaway(tasks):
                # The ended tasks need a moment to leave the count: judge no second command yet.
                self.settled_at = time.monotonic() + SETTLE_S
            tasks = self.read_number("pids.current")
        if clock - self.last_scan >= SCAN_S:
            self.last_scan = clock
            procs = scan()
            top = holders(procs, self.me)[:3]
            self.history.append(f"{datetime.now(IST):%H:%M:%S} tasks={tasks} "
                                + ", ".join(f"{name}={n}" for n, name in top))
            every = HIGH_SAMPLE_S if tasks >= self.args.high_at else SAMPLE_S
            if clock - self.last_sample >= every:
                self.last_sample = clock
                self.log("HIGH" if tasks >= self.args.high_at else "SAMPLE", self.summary(procs, tasks))
            if not self.args.no_links:
                self.watch_links(procs, tasks)
                if clock - self.last_slow >= SAMPLE_S:
                    self.last_slow = clock
                    self.watch_slow(procs)
        refused = self.read_refused()
        if refused > self.refused:
            more, self.refused = refused - self.refused, refused
            if clock - self.last_limit > LIMIT_EVERY_S:
                self.last_limit = clock
                procs = scan()
                found = commands(procs, self.me)
                where = self.report("TASK_LIMIT", tasks, procs, found[0] if found else None)
                self.log("TASK_LIMIT", f"the box refused {more} start(s); {self.summary(procs, tasks)}; {where}")
                self.event("TASK_LIMIT", f"tasks={tasks} the box refused {more} start(s); {where}")
        self.capture_pending()

    def run(self) -> None:
        self.log("START", f"pid {self.me}; ends a command from {self.args.kill_at} tasks "
                          f"(commands of {self.args.min_victim}+ only); logs closely from {self.args.high_at}")
        until = time.monotonic() + self.args.seconds if self.args.seconds else None
        last_error = -1e9
        while until is None or time.monotonic() < until:
            try:
                self.step()
            except Exception as exc:                        # the guard must outlive any one failure
                if time.monotonic() - last_error > 60:
                    last_error = time.monotonic()
                    try:
                        self.log("ERROR", f"{type(exc).__name__}: {exc}")
                    except OSError:
                        pass
            time.sleep(self.args.poll)


def clean_block(text: str) -> str:
    return "\n".join("    " + clean(line, 400) for line in text.splitlines()[:200])


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description="The box's task guard")
    parser.add_argument("--out", default=os.path.join(HERE, "taskguard"))
    parser.add_argument("--cgroup", default="/sys/fs/cgroup")
    parser.add_argument("--kill-at", type=int, default=KILL_AT)
    parser.add_argument("--high-at", type=int, default=HIGH_AT)
    parser.add_argument("--min-victim", type=int, default=MIN_VICTIM)
    parser.add_argument("--poll", type=float, default=POLL_S)
    parser.add_argument("--only-under", type=int, help="tests: end only this process's descendants")
    parser.add_argument("--seconds", type=float, help="tests: stop after this long")
    parser.add_argument("--no-links", action="store_true", help="tests: leave links and memlog alone")
    args = parser.parse_args(argv)
    os.umask(0o077)
    os.makedirs(args.out, exist_ok=True)
    lock = open(os.path.join(args.out, "lock"), "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("task guard: already running")
        return 0
    Guard(args).run()
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
