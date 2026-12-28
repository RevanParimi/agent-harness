"""What Tonight says of its tasks beside the harness's log: their titles, what went out, and all that still waits for the owner.
From the planning file, the receipts (git), Decisions and the runner's lines, as the pages Tasks, Proof, Decisions and Health tell them. The rules are
in RULES.md; change both together.

Working it out takes seconds after a change, and Tonight is the first thing opened in the morning: so the server makes it ahead (server.read_ahead),
and the night brings along what was made last. Until there is any, the page does without.
"""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import decisions
import health
import night
import plan
import receipts

NAME = 60                  # characters of a task's name in the harness's own list: a longer one is a description
DUE_DAYS = 7               # a check whose last day is no further off stands in the headline

_last: dict[tuple[str, str], dict] = {}


def key_of(db: Path, plan_file: Path) -> tuple[str, str]:
    return str(Path(db).resolve()), str(Path(plan_file).resolve())


def due_of(checks: list[dict], now: datetime) -> dict | None:
    """The live checks for the owner whose last day comes within a week, or is over: how many, and the last of those days."""
    until = (now.astimezone(night.IST).date() + timedelta(days=DUE_DAYS)).isoformat()
    days = [c["last"] for c in checks if c["yours"] and c["last"] and c["last"] <= until]
    return {"count": len(days), "by": max(days)} if days else None


def make(db: Path, plan_file: Path, places: health.Places, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    key = key_of(db, plan_file)
    try:
        _, book = receipts.book_of(db, plan_file, now)
        stand, checks = plan.sorted_out(book.state["tasks"], now), plan.checks_of(book.state, now)
        tasks = {}
        for t in book.state["tasks"]:
            row = book.rows.get(t["id"])
            tasks[t["id"]] = {"title": receipts.plain(t.get("title") or "") or None, "done": stand[t["id"]]["state"] == "done", **{k: row["checks"][k]["state"] if row else None for k in ("tests", "push", "live")}}
        waiting = health.waiting_now(places)
        got = {"tasks": tasks, "commits": waiting and waiting["commits"],
               "open": {"words": sum(p["state"] == "waits" and p["why"]["kind"] == "you" for p in stand.values()), "checks": sum(c["yours"] for c in checks), "recent": decisions.recent(db, now), "due": due_of(checks, now)}}
    except Exception:
        _last.pop(key, None)                 # what was so once is not told as if it still were
        raise
    _last[key] = got
    return got


def list_of(db: Path) -> Path:
    """The list of the harness's own screens, which the plan does not hold: it lies beside the harness, whose log this is."""
    return Path(db).resolve().parent.parent.parent / "harness-ui" / "TASKS.md"


def names_in(text: str) -> dict[str, str]:
    """What a list of tasks calls each of them: its tables' column "Name", wherever it stands. A table without one names none; nor does a row with more
    or fewer cells than its table, where another cell stands in that place; nor one whose name is too long to be a name."""
    out, at, wide = {}, None, 0
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")] if line.startswith("|") else []
        if not cells:
            at = None                        # the table is over
        elif cells[0] == "ID":
            at, wide = cells.index("Name") if "Name" in cells else None, len(cells)
        elif at is not None and len(cells) == wide and len(name := receipts.plain(cells[at])) <= NAME:
            out[cells[0]] = name
    return out


def titles_of(db: Path, plan_file: Path, stories) -> dict[str, str]:
    """The titles of these tasks, read here and now from the plan, and from the harness's own list what the plan does not name: that takes a hundredth
    of a second, so what a page says first has them already and nothing moves when they come. A file that cannot be read, or that does not know a
    task, leaves it with its id."""
    known = {}
    try:
        known = names_in(list_of(db).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        pass
    try:
        state, _ = plan.read(plan_file)
        known |= {t["id"]: name for t in state["tasks"] if (name := receipts.plain(t.get("title") or "")) and name != t["id"]}
    except Exception:  # noqa: BLE001 - these pages are of the log: they stand without the plan
        pass
    out = {}
    for story in dict.fromkeys(filter(None, stories)):
        ident = story if story in known else story.split(" (")[0]            # "SCR-10R (harness screens)"
        if known.get(ident) and known[ident] != ident:
            out[story] = known[ident]
    return out


def titled(db: Path, plan_file: Path, got: dict, rows: str) -> dict:
    """A page's answer with the titles of the tasks its rows name. One that only says "still the same" stays as it is."""
    return got if got.get("same") else {**got, "titles": titles_of(db, plan_file, [r.get("story") for r in got[rows]])}


def of(db: Path, plan_file: Path, stories: list[str | None]) -> dict | None:
    """What was made last, for these tasks. None: nothing yet, or the plan cannot be read."""
    got = _last.get(key_of(db, plan_file))
    return got and {**got, "tasks": {i: got["tasks"][i] for i in dict.fromkeys(stories) if i in got["tasks"]},
                    "names": titles_of(db, plan_file, [i for i in stories if i not in got["tasks"]])}         # of these nothing but the name is known
