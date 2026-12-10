#!/usr/bin/env python3
"""The box's side of the expiry calendar (EXPIRY-1; owner, 9 Dec 2026): one line for `autopilot.sh status`.

The calendar is StockAgent's config/expiries.yaml, which the app's watchdog reads each morning. Here each
Claude sign-in's end date is read from its sign-in file (that one date, never a token) and used over the
calendar's, so a renewed sign-in is not warned about and a calendar left behind is named.

Run with StockAgent's Python (the box's own has no YAML):  <StockAgent>/.stockai/bin/python -I expiry.py
"""
from __future__ import annotations

import dataclasses
import importlib.util
import json
import os
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

REPO = Path(os.environ.get("AUTOPILOT_REPO", "/home/coder/project/StockAgent"))
SIGNIN_FILES = {
    "a": Path(os.environ.get("AUTOPILOT_SIGNIN_A", "/home/coder/.claude/.credentials.json")),
    "b": Path(os.environ.get("AUTOPILOT_SIGNIN_B", "/home/coder/.claude-b/.credentials.json")),
}
IST = timezone(timedelta(hours=5, minutes=30))


def calendar_code():
    """The app's own reader of the calendar, loaded by its path."""
    spec = importlib.util.spec_from_file_location("stockagent_expiry", REPO / "core" / "ops" / "expiry.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module          # its dataclass looks itself up here
    spec.loader.exec_module(module)
    return module


def signin_end(path: Path) -> date | None:
    """The day a sign-in ends, or None. Nothing else of the file leaves this function, errors included."""
    try:
        ms = json.loads(path.read_text())["claudeAiOauth"]["refreshTokenExpiresAt"]
        return datetime.fromtimestamp(ms / 1000, IST).date()
    except (OSError, ValueError, KeyError, TypeError, OverflowError):
        return None


def line(today: date) -> str:
    code = calendar_code()
    warn_days, items = code.load(REPO / "config" / "expiries.yaml")
    notes = []
    for n, item in enumerate(items):
        if not item.signin:
            continue
        real = signin_end(SIGNIN_FILES[item.signin])
        if real is None:
            notes.append(f"sign-in {item.signin}'s own date unreadable (the calendar's is used)")
        elif real != item.expires:
            notes.append(f"config/expiries.yaml says {code.day(item.expires)} for sign-in {item.signin}, "
                         f"the sign-in itself says {code.day(real)}: correct it")
            items[n] = dataclasses.replace(item, expires=real)
    soon = code.due(items, today, warn_days)
    if soon:
        head = "expiries: ENDING SOON: " + " · ".join(code.when(i, today) for i in soon)
    else:
        following = min(items, key=lambda i: i.expires)
        head = f"expiries: nothing within {warn_days} days · next: {code.when(following, today)}"
    return " · ".join([head, *notes])


def main(argv: list[str]) -> int:
    try:
        print(line(datetime.now(IST).date()))
    except Exception as exc:        # status must show that the list is not being read
        print(f"expiries: CANNOT BE READ ({type(exc).__name__}) · see {REPO}/config/expiries.yaml")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
