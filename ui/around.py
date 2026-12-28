"""What Tonight says of its tasks beside the harness's log: their titles, what went out, and all that still waits for the owner.
From the planning file, the receipts (git), Decisions and the runner's lines, as the pages Tasks, Proof, Decisions and Health tell them. The rules are
in RULES.md; change both together.

Working it out takes seconds after a change, and Tonight is the first thing opened in the morning: so the server makes it ahead (server.read_ahead),
and the night brings along what was made last. Until there is any, the page does without.
"""
from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path

import decisions
import health
import plan
import receipts

_last: dict[tuple[str, str], dict] = {}


def key_of(db: Path, plan_file: Path) -> tuple[str, str]:
    return str(Path(db).resolve()), str(Path(plan_file).resolve())


def make(db: Path, plan_file: Path, places: health.Places, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    key = key_of(db, plan_file)
    try:
        _, book = receipts.book_of(db, plan_file, now)
        stand, checks = plan.sorted_out(book.state["tasks"], now), plan.checks_of(book.state, now)
        tasks = {}
        for t in book.state["tasks"]:
            row = book.rows.get(t["id"])
            tasks[t["id"]] = {"title": receipts.plain(t.get("title") or "") or None, **{k: row["checks"][k]["state"] if row else None for k in ("tests", "push", "live")}}
        waiting = health.waiting_now(places)
        got = {"tasks": tasks, "commits": waiting and waiting["commits"],
               "open": {"words": sum(p["state"] == "waits" and p["why"]["kind"] == "you" for p in stand.values()), "checks": sum(c["yours"] for c in checks), "recent": decisions.recent(db, now)}}
    except Exception:
        _last.pop(key, None)                 # what was so once is not told as if it still were
        raise
    _last[key] = got
    return got


def of(db: Path, plan_file: Path, stories: list[str | None]) -> dict | None:
    """What was made last, for these tasks. None: nothing yet, or the plan cannot be read."""
    got = _last.get(key_of(db, plan_file))
    return got and {**got, "tasks": {i: got["tasks"][i] for i in dict.fromkeys(stories) if i in got["tasks"]}}
