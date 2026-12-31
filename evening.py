#!/usr/bin/env python3
"""The evening triage: the one daily scheduler for production's errors (owner, 10 Dec 2026: "one
scheduler is fine ... Go ahead").

Every day at 18:30 IST, after the 16:30 review (it ended 17:37 on 9 Dec), it
  1. runs `prod_triage.py --force`: a script, no model, read-only on production;
  2. tells the witness (Healthchecks.io, check `evening_triage`, which messages the owner on
     Discord) that the read was done or failed, so a day without a run is noticed;
  3. only when causes wait in triage-for-handoff.md: `autopilot.sh start triage 1`, once: one phase
     that files the tasks (Sonnet), and nothing more. The fixes, a P0 too, wait for the owner's
     `autopilot.sh start` (owner, 12 Dec 2026: "the autopilot should be my command").
No cause: no session, no tokens.

  evening.py             the loop, in tmux `evening` (autopilot.sh evening starts it; so do `page`,
                         which the box runs after a restart, `start` and each phase)
  evening.py --status    one line
  evening.py --tick      one step, then exit (tests)

It never edits StockAgent, and it starts nothing while somebody works there: it waits while the
checkout has uncommitted files or the autopilot runs (a running phase takes the list by itself).
After WAIT_H hours it gives up for the day, says so in SESSION_LOG.md and fails the witness; the
list stays for the next phase. `autopilot.sh evening off` stops it until `evening on`.
State: flags/evening.json. The ping key is never printed.

The same loop keeps the harness log fresh (agentlog.py, every LOG_EVERY_MIN minutes; no model, no
network): Claude Code deletes transcripts after 30 days, the log keeps what they said. It
also moves the owner's finished grants out of CLAUDE.md (grants.py), and has one Sunday slot from RUN_AT for
every check that is a script and only tells the inbox: each week the hooks' fuzz (fuzz.py) and the two goals
(goals.py), and on the month's first Sunday what may be cleaned up (tidy.py with leftovers.py). A new check goes into SUNDAY or into tidy.py. Beside
them, every day from RUN_AT, the one that removes: our own runs' leftovers in /tmp (sweep_tmp.py).
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

OWN = Path(__file__).resolve()
AP = OWN.parent
REPO = Path(os.environ.get("AUTOPILOT_REPO", "/home/coder/project/StockAgent"))
OWNER_LOG = Path(os.environ.get("AUTOPILOT_OWNER_LOG", "/home/coder/project/SESSION_LOG.md"))
STATE = AP / "flags" / "evening.json"
OFF = AP / "flags" / "evening_off"
PENDING = AP / "triage-for-handoff.md"
TAKEN = AP / "triage-for-handoff.taken"
LOG = AP / "autopilot.log"
PING_KEY = Path(os.environ.get("AUTOPILOT_HC_PING_KEY_FILE", str(Path.home() / ".hc_ping_key")))
PING_URL = os.environ.get("AUTOPILOT_HC_PING_URL", "https://hc-ping.com")
SLUG = "evening_triage"
IST = timezone(timedelta(hours=5, minutes=30))

RUN_AT = (18, 30)       # IST, every day
TRIES = 3               # reads of production before the day counts as failed
RETRY_MIN = 10
WAIT_H = 6              # how long a list waits for a free checkout before the day is given up
READ_LIMIT_S = 300      # prod_triage.py bounds its own calls; this is the outer bound
START_LIMIT_S = 400     # `start` may first write the health line and take over a waiting runner
TICK_S = 60
LOG_EVERY_MIN = 30      # agentlog.py collect
LOG_LIMIT_S = 900
TIDY_LIMIT_S = 600
SUNDAY = (("tidy.py", "monthly clean-up check"), ("fuzz.py", "weekly fuzz"),      # from Sunday 18:30, each once when due
          ("goals.py", "weekly goals"),
          ("sweep_tmp.py", "daily sweep of /tmp"))                                # every day from 18:30


def now_ist() -> datetime:
    return datetime.now(IST)


def log(text: str) -> None:
    with LOG.open("a") as fh:
        fh.write(f"{now_ist():%Y-%m-%d %H:%M} IST  evening triage: {text}\n")


def load() -> dict:
    try:
        state = json.loads(STATE.read_text())
        return state if isinstance(state, dict) else {}
    except (OSError, ValueError):
        return {}


def save(state: dict) -> None:
    STATE.parent.mkdir(exist_ok=True)
    tmp = STATE.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, indent=1, sort_keys=True))
    tmp.replace(STATE)


def ping(ok: bool, word: str) -> None:
    """One check-in with the witness. A failure is logged by its class, never with the URL (the key
    is in it), and never holds the run."""
    try:
        key = PING_KEY.read_text().strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,100}", key):
            raise ValueError("malformed key")
        url = f"{PING_URL}/{key}/{SLUG}" + ("" if ok else "/fail")
        urllib.request.urlopen(urllib.request.Request(url, data=word[:100].encode()), timeout=10).close()
    except Exception as exc:
        log(f"the witness was not told ({type(exc).__name__})")


def command(args: list[str], limit_s: int, cwd: Path | None = None) -> tuple[int, str]:
    try:
        r = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=limit_s,
                           stdin=subprocess.DEVNULL)
        return r.returncode, (r.stdout + r.stderr).strip()
    except subprocess.TimeoutExpired:
        return 124, f"gave up after {limit_s} s"
    except OSError as exc:
        return 127, type(exc).__name__


def autopilot_running() -> bool:
    return command(["tmux", "has-session", "-t", "=autopilot"], 10)[0] == 0


def recover_taken() -> None:
    """A phase cut off while it worked the list leaves the .taken file: its causes wait again.
    An alert is counted once by its day, so nothing else would bring them back."""
    if TAKEN.exists() and not autopilot_running():
        with PENDING.open("a") as fh:
            fh.write(TAKEN.read_text() + "\n")
        TAKEN.unlink()
        log("a list that a cut-off phase had taken waits again")


def account() -> str:
    """The account of the last start (the owner picks it there); this never switches accounts."""
    try:
        name = (AP / "account").read_text().strip()
    except OSError:
        name = ""
    return name if name in ("a", "b") else "a"


def hand_over() -> tuple[str, str]:
    """Start the phases for a waiting list. ("started" | "waiting", why)."""
    if autopilot_running() and not (AP / "flags" / "push_wait").exists():
        return "waiting", "the autopilot is running"
    rc, dirty = command(["git", "-C", str(REPO), "status", "--porcelain"], 60)
    if rc != 0:
        return "waiting", "git status unreadable"
    if dirty:
        return "waiting", "uncommitted files in the checkout"
    # One phase only: it files the tasks; fixes wait for the owner's start (owner, 12 Dec 2026).
    rc, out = command([str(AP / "autopilot.sh"), "start", "triage", "1", account()], START_LIMIT_S)
    last = (out.splitlines() or ["no output"])[-1][:160]
    if rc == 0 and "autopilot started" in out:
        return "started", last
    return "waiting", f"not started: {last}"


def tick(now: datetime | None = None) -> None:
    now = now or now_ist()
    if OFF.exists():
        return
    state, today = load(), now.date().isoformat()
    if (now.hour, now.minute) >= RUN_AT and state.get("day") != today:
        state = {"day": today, "read": "trying", "tries": 0, "retry_at": now.isoformat(), "phase": ""}
        save(state)
    if state.get("read") == "trying" and now >= datetime.fromisoformat(state["retry_at"]):
        recover_taken()
        again = [] if state["tries"] + 1 >= TRIES else ["--retry"]      # only the last failure becomes a cause
        rc, out = command([sys.executable, "-I", str(AP / "prod_triage.py"), "--force", *again], READ_LIMIT_S)
        last = (out.splitlines() or ["no output"])[-1][:200]
        state["tries"] += 1
        if rc != 0 and state["tries"] < TRIES:
            state["retry_at"] = (now + timedelta(minutes=RETRY_MIN)).isoformat()
            save(state)
            log(f"read {state['tries']} of {TRIES} failed, again in {RETRY_MIN} min: {last}")
            return
        state["read"] = "ok" if rc == 0 else "failed"
        state["phase"] = "waiting" if PENDING.exists() else "none"
        state["since"] = now.isoformat()
        save(state)                                   # before the ping and the start: each happens once
        log(f"{last}" if rc == 0 else f"production could not be read: {last}")
        ping(rc == 0, "ok" if rc == 0 else "failed:read")
    if state.get("phase") != "waiting":
        return
    if not PENDING.exists():
        state["phase"], state["why"] = "taken", "a running phase took the list"
        log("a running phase took the list")
    elif now - datetime.fromisoformat(state["since"]) > timedelta(hours=WAIT_H):
        state["phase"] = "left"
        why = state.get("why") or "unknown"
        log(f"no phase started in {WAIT_H} h ({why}); the list waits for the next phase")
        with OWNER_LOG.open("a") as fh:
            fh.write(f"\n### {now:%Y-%m-%d %H:%M} IST · evening triage\n- The list of production causes was "
                     f"not worked: {why}. It waits in autopilot/triage-for-handoff.md for the next phase.\n")
        ping(False, "failed:list not worked")
    else:
        phase, why = hand_over()
        if phase == "waiting" and why == state.get("why"):
            return                                    # said once, not every minute
        state["phase"], state["why"] = phase, why
        log(why if phase == "started" else f"the list waits: {why}")
    save(state)


def collect_log(said: str) -> str:
    """One pass of the harness log. Returns the failure already written down, so it is said once."""
    rc, out = command(["nice", sys.executable, "-I", str(AP / "agentlog.py"), "collect"], LOG_LIMIT_S)
    last = "" if rc == 0 else (out.splitlines() or ["no output"])[-1][:160]
    if last and not said:
        log(f"the harness log was not collected whole (exit {rc}): {last}")
    return last


def tidy_grants(said: str) -> str:
    """The owner's finished grants leave CLAUDE.md (grants.py). What it says is logged when it changes."""
    _, out = command([sys.executable, "-I", str(AP / "grants.py"), "tidy"], 90)
    last = (out.splitlines() or ["no output"])[-1][:160]
    if last != said and not last.startswith("0 finished"):
        log(last)
    return last


def sunday_checks(said: dict[str, str]) -> dict[str, str]:
    """The checks that share the Sunday slot (owner, 29 Dec 2026: "group into compatible schedulers"): scripts,
    no model; each knows whether it is due, and tells the inbox by itself. Returns the failures already
    written down, so each is said once. One that fails holds up no other."""
    now_said = {}
    for script, name in SUNDAY:
        rc, out = command(["nice", sys.executable, "-I", str(AP / script), "--if-due"], TIDY_LIMIT_S)
        last = "" if rc == 0 else (out.splitlines() or ["no output"])[-1][:160]
        if last and last != said.get(script):
            log(f"the {name} failed (exit {rc}): {last}")
        now_said[script] = last
    return now_said


def keep_pusher() -> None:
    """The push runner is started again within half an hour if it has gone (owner, 1 Jan 2027: nobody is asked)."""
    if (AP / "pusher.sh").exists():
        command([str(AP / "autopilot.sh"), "push"], 120)


def renewed(first: bytes) -> bool:
    """Has this file a new version, whole (it compiles)? The loop holds its code from its start, so on 29 Dec 2026
    a merged check would never have run."""
    now = OWN.read_bytes()
    if now == first:
        return False
    try:
        compile(now, str(OWN), "exec")
        return True
    except (SyntaxError, ValueError):
        return False


def status_line(now: datetime | None = None) -> str:
    now = now or now_ist()
    state = load()
    if OFF.exists():
        return "evening triage: OFF (autopilot.sh evening on)"
    due = now.replace(hour=RUN_AT[0], minute=RUN_AT[1], second=0, microsecond=0)
    if state.get("day") == now.date().isoformat():
        due += timedelta(days=1)
    said = {"none": "nothing to work", "started": "phases started", "taken": "a running phase took it",
            "left": "NOT worked"}.get(state.get("phase", ""), "")
    if state.get("phase") == "waiting":
        said = f"the list waits ({state.get('why') or 'starting'})"
    last = f"last {state['day']}: read {state.get('read')}" + (f", {said}" if said else "") if state.get("day") else "no run yet"
    return f"evening triage: next {due:%d %b %H:%M} IST; {last}"


def main(argv: list[str]) -> int:
    if argv[:1] == ["--status"]:
        print(status_line())
        return 0
    if argv[:1] == ["--tick"]:
        tick()
        return 0
    log(f"scheduler up; daily at {RUN_AT[0]}:{RUN_AT[1]:02d} IST")
    said, log_said, grants_said, sunday_said, log_at = "", "", "", {}, 0.0
    first = OWN.read_bytes()
    while True:
        if time.monotonic() - log_at >= LOG_EVERY_MIN * 60 or not log_at:
            log_at = time.monotonic()
            keep_pusher()
            try:
                log_said = collect_log(log_said)
                grants_said = tidy_grants(grants_said)
                sunday_said = sunday_checks(sunday_said)
            except Exception:         # never in the triage's way
                pass
        try:
            tick()
            said = ""
        except Exception as exc:      # the loop outlives any one step; a day without a run pages by the witness
            if said != type(exc).__name__:
                said = type(exc).__name__
                try:
                    log(f"a step failed ({said}: {str(exc)[:160]}); tried again every minute")
                except OSError:
                    pass
        time.sleep(TICK_S)
        try:
            new = renewed(first)
        except OSError:                # being replaced: looked at again in a minute
            new = False
        if new:
            log("a new version of evening.py: the scheduler goes on with it")
            os.execv(sys.executable, [sys.executable, "-I", str(OWN)])      # its state is in flags/evening.json


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
