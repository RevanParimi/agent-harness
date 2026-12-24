#!/usr/bin/env python3
"""Do our story points mean anything: the Story points page. Read-only, from the estimator's own database.

    python3 ui/points.py --estimator /path/to/estimator.db

The rules are in RULES.md; change both together. What a story took, and which session belongs to it, is worked out by est_data.py; how an
estimate is made and tested is est_points.py's. Neither is written again here (docs/ESTIMATOR.md).
"""
from __future__ import annotations

import argparse
import functools
import json
import math
import re
import sqlite3
import sys
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
for folder in (HERE, HERE.parent):
    if str(folder) not in sys.path:
        sys.path.append(str(folder))

DB = HERE.parents[1] / "devops-product" / "estimator" / "data" / "estimator.db"
COUNTS = ("fresh_input", "cache_write_5m", "cache_write_1h", "cache_read", "output")
LEAST = 60                 # stories, before anything is foretold (est_points.report asks for as many)
SURE = .95                 # of the draws, before one way of estimating is called better than another


class Unread(Exception):
    """The estimator's database is not there, or is not one."""


def family(model: str | None) -> str:
    found = re.match(r"claude-([a-z]+)", model or "")
    return found[1] if found else "unknown"


def hours(seconds: float | None) -> float | None:
    return round(seconds / 3600, 4) if seconds else None


def ratings(db: sqlite3.Connection) -> dict[str, list[dict]]:
    """The two sizes of a story by the written rule: only when both raters sized the card as it now reads."""
    import est_points
    marks = {task: est_points.mark_of(est_points.question(title, lane, text))
             for task, title, lane, text in db.execute("SELECT task, title, lane, text FROM est2_cards WHERE left_out IS NULL")}
    found: dict[str, list[dict]] = {}
    for task, model, size, asked in db.execute("SELECT task, model, size, asked FROM est2_ratings ORDER BY task, rater"):
        if marks.get(task) == asked:
            found.setdefault(task, []).append({"by": family(model), "size": size})
    return {task: both for task, both in found.items() if len(both) >= 2}


def stories_of(db: sqlite3.Connection) -> tuple[list[dict], dict]:
    """Every finished story that had points when its work began, oldest first; and how many finished ones are left out, and why."""
    tables = {name for name, in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    cards = {task: (title, given) for task, title, given in db.execute("SELECT task, title, points FROM est2_cards")} if "est2_cards" in tables else {}
    rated = ratings(db) if {"est2_cards", "est2_ratings"} <= tables else {}
    jobs: dict[str, dict] = {}
    for task, job, tokens, working in db.execute(f"SELECT task, job, {' + '.join(COUNTS)}, working_s FROM est_jobs"):
        jobs.setdefault(task, {})[job] = {"tokens": tokens, "hours": hours(working)}
    out, left = [], {"late": 0, "none": 0, "steps": 0}
    for row in db.execute(f"SELECT *, {' + '.join(COUNTS)} AS tokens FROM est_stories WHERE finished = 1 AND track != 'shared' ORDER BY first_at, task"):
        title, on_card = cards.get(row["task"], (None, None))
        if row["card"] not in (None, row["task"]):       # a step of a larger card is no story of its own: six steps would count one card six times
            left["steps"] += 1
            continue
        if not row["points"] or not row["points_before_start"]:
            left["late" if row["points"] else "none"] += 1
            continue
        given = on_card or row["points"]             # a story can be sized again before its work: the size on its card then is the one that counts
        out.append({"id": row["task"], "title": title, "points": given, "now": row["points_now"] if row["points_now"] not in (None, given) else None,
                    "first": row["first_at"], "at": row["last_at"], "model": family(row["model"]), "lane": row["risk"] or "unknown", "sessions": row["sessions"],
                    "tokens": row["tokens"], "units": row["units"], "hours": hours(row["working_s"]), "waiting": hours(row["waiting_s"]),
                    "jobs": jobs.get(row["task"], {}), "rated": rated.get(row["task"])})
    return out, left


def foretell(stories: list[dict], measure: str) -> dict | None:
    """The newest third of the stories estimated from the older ones, without their points and with them (est_points.held_out): how far off."""
    import est_points
    rows = [{"first": s["first"], "last": s["at"], "y": s[measure], "points": s["points"]} for s in stories if s[measure]]
    if len(rows) < LEAST:
        return None
    without = est_points.held_out([{**r, "x": [0]} for r in rows], est_points.HALF)
    using = est_points.held_out([{**r, "x": [math.log2(r["points"])]} for r in rows], est_points.HALF)
    low, high, wins = est_points.drawn(using, without)
    older, newest = est_points.split(rows)
    return {"older": len(older), "newest": len(newest), "from": newest[0]["first"], "without": round(est_points.typical(without), 3),
            "with": round(est_points.typical(using), 3), "range": [low, high], "says": "better" if wins >= SURE else "worse" if wins <= 1 - SURE else "unsure"}


@functools.lru_cache(maxsize=2)
def worked_out(path: str, seen: str) -> dict:
    with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)) as db:
        db.row_factory = sqlite3.Row
        stories, left = stories_of(db)
    return {"stories": stories, "left": left, "foretell": {m: foretell(stories, m) for m in ("tokens", "hours")}}


def points_data(path: Path = DB, seen: str | None = None, now: datetime | None = None) -> dict:
    """What the page is drawn from. `seen`: the reading the page holds; one that is no newer answers only that."""
    try:
        with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)) as db:
            meta = dict(db.execute("SELECT key, value FROM est_meta"))
            sized = "none"
            if db.execute("SELECT 1 FROM sqlite_master WHERE name = 'est2_ratings'").fetchone():
                sized = "{}, {}".format(*db.execute("SELECT COUNT(*), MAX(rated_at) FROM est2_ratings").fetchone())
        mark = f"{meta.get('filled_at')}|{sized}"
        told = {"now": (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ"), "seen": mark,
                "filled_at": meta.get("filled_at"), "collected_at": meta.get("log_collected")}
        if seen == mark:
            return {**told, "same": True}
        return {**told, **worked_out(str(path), mark)}
    except sqlite3.Error as exc:
        raise Unread(f"{type(exc).__name__}: {exc}") from exc


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="What stories of each size took, as JSON.")
    ap.add_argument("--estimator", type=Path, default=DB)
    json.dump(points_data(ap.parse_args(argv).estimator), sys.stdout, indent=1, ensure_ascii=False)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
