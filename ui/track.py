#!/usr/bin/env python3
"""Can I trust the estimate: the Track record page. Read-only, from the estimator's own database and the lists of what waits.

    python3 ui/track.py --estimator /path/to/estimator.db

The rules are in RULES.md; change both together. Which estimate is judged, and against what, is est_record.py's; how it did on past runs is
est_backtest.py's. Neither is worked out again here (docs/ESTIMATOR.md).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import sqlite3
import subprocess
import sys
from contextlib import closing
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
for folder in (HERE, HERE.parent):
    if str(folder) not in sys.path:
        sys.path.append(str(folder))

import estimates  # noqa: E402
from points import DB, Unread  # noqa: E402

MEASURES, BOUNDS = ("units", "hours"), ("low", "mid", "up")


def tables(db: sqlite3.Connection) -> set[str]:
    return {name for name, in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def kept(db: sqlite3.Connection) -> dict[str, list[dict]]:
    """Every estimate, by story, the first one first."""
    out: dict[str, list[dict]] = {}
    figures = [f"{m}_{b}" for m in MEASURES for b in BOUNDS]
    for task, n, queue, lane, size, method, made, known, detail, *row in db.execute(
            f"SELECT task, n, queue, lane, size, method, made_at, known, detail, {', '.join(figures)} FROM est8_record ORDER BY task, n"):
        found, held = dict(zip(figures, row)), json.loads(detail or "{}")
        out.setdefault(task, []).append({"n": n, "where": queue, "lane": lane, "size": size, "method": method, "made_at": made, "known": known, "use": held.get("use"), "ten": held.get("ten") or {},
                                         "jobs": held.get("jobs", {}), **{m: {b: found[f"{m}_{b}"] for b in BOUNDS} for m in MEASURES}})
    return out


def places(path: Path, db: sqlite3.Connection) -> tuple[dict[str, str] | None, dict[str, str]]:
    """What the lists say of a story that is not closed: `waits` or `begun`; one they no longer hold is not in it. None: they cannot be read. And the names."""
    config = estimates.beside(path, estimates.CONFIG)
    if not config:
        return None, {}
    try:
        found, left = estimates.est_record.queued(config, db)
        named = estimates.titles(config)
    except (OSError, ValueError, KeyError, TypeError, AttributeError, subprocess.CalledProcessError):
        return None, {}
    out = {s["task"]: "waits" for s in found}
    for task, why in left.items():
        if why in ("started", "work already in the log"):
            out[task] = "begun"
    return out, named


def stories_of(path: Path, db: sqlite3.Connection, judged: list[dict]) -> list[dict]:
    record = estimates.est_record
    counted = {row["task"]: row["n"] for row in judged}
    used = {task: row for task, *row in db.execute("SELECT task, units, hours, first_at, last_at, closed_at FROM est8_used")}
    late, partly = set(record.late(db)), set(record.partly(db))
    finished = dict(db.execute("SELECT task, finished FROM est_stories"))
    jobs: dict[str, dict] = {}
    for task, job, units, working in db.execute("SELECT task, job, units, working_s FROM est_jobs WHERE task IN (SELECT task FROM est8_record)"):
        jobs.setdefault(task, {})[job] = {"units": units, "hours": (working or 0) / 3600}
    lists, named = places(path, db)

    def stands(task: str) -> str:
        if task in counted:
            return "judged"
        if task in used:
            return "reopened" if finished.get(task) == 0 else "late" if task in late else "partly" if task in partly else "unknown"
        if finished.get(task):                          # its use is known, and closed at the next run of est_record.py
            return "gone"
        return "unknown" if lists is None else lists.get(task, "gone")

    out = []
    for task, all_of_it in kept(db).items():
        mine = next((e for e in all_of_it if e["n"] == counted.get(task)), all_of_it[-1])
        units, hours, first, last, closed = used.get(task, (None,) * 5)
        out.append({"id": task, "title": named.get(task), "stands": stands(task), "where": mine["where"], "size": mine["size"], "lane": mine["lane"],
                    "estimate": {k: mine[k] for k in ("made_at", "known", "method", "use", "ten", "jobs", *MEASURES)},
                    "again": [{k: e[k] for k in ("made_at", "size", *MEASURES)} for e in all_of_it if e is not mine],
                    "used": {"units": units, "hours": hours, "jobs": jobs.get(task, {})} if task in used else None, "first": first, "last": last, "closed_at": closed})
    return out


def past_of(db: sqlite3.Connection, use: str | None) -> list[dict]:
    """The runs of past stories the way of estimating was tried on: what each used against its own middle, and where that lies in its own range."""
    if "est6_runs" not in tables(db):
        return []
    out = []
    for one in estimates.tested(db, use):
        rows = db.execute("SELECT 1.0 * real / mid, 1.0 * low / mid, 1.0 * up / mid FROM est6_runs WHERE plain = ? AND size = ? AND measure = ? ORDER BY 1", (int(not use), one["of"], one["measure"])).fetchall()
        if rows:
            out.append({**one, "used": [round(r[0], 3) for r in rows], "places": [round(within(*r), 3) for r in rows]})
    return out


def within(used: float, low: float, up: float) -> float:
    """Where a run came out in its own range, all of them in times its middle: 0 is the lower end, 1 the middle, 2 the upper end."""
    side = up - 1 if used >= 1 else 1 - low
    return 1 + (used - 1) / side if side > 0 else 1.0


def of_ten(stories: list[dict], measure: str) -> dict | None:
    """The range of ten stories together, before enough tens are judged: how far its upper end lies from its middle, at the least and at the
    most, by the part of a ten that each estimate kept; and ten stories like the widest. One that is never judged is not in it."""
    parts = [s["estimate"]["ten"][measure] for s in stories if s["stands"] not in ("late", "partly") and s["estimate"]["ten"].get(measure)]
    parts = sorted((up / mid, mid, up) for mid, up in parts if mid > 0)
    if not parts:
        return None
    wide, mid, up = parts[-1]
    ten = estimates.est_record.TEN
    return {"narrow": parts[0][0], "wide": wide, "mid": mid * ten, "up": up * ten}


def worked_out(path: Path, db: sqlite3.Connection) -> dict:
    record = estimates.est_record
    if not {"est8_record", "est8_used"} <= tables(db):
        return {"kept": 0, "stories": [], "use": None, "line": {m: {"cases": 0, "under": 0, "tens": 0, "tens_under": 0, "lost": 0, "ten": None} for m in MEASURES}, "past": past_of(db, None)}
    judged = record.judged(db)
    stories = stories_of(path, db, judged)
    latest = db.execute("SELECT detail FROM est8_record ORDER BY made_at DESC, task LIMIT 1").fetchone()
    use = json.loads(latest[0] or "{}").get("use") if latest else None
    # groups of ten that can never count: an estimate that kept no part of a ten takes the range from its whole group, and so many lie in at least so many groups
    lost = {m: math.ceil(sum(not json.loads(row["detail"] or "{}").get("ten", {}).get(m) for row in judged) / record.TEN) for m in MEASURES}
    line = {m: {**record.summary(judged, m), "lost": lost[m], "ten": of_ten(stories, m)} for m in MEASURES}
    return {"kept": db.execute("SELECT COUNT(*) FROM est8_record").fetchone()[0], "stories": stories, "use": use, "line": line, "past": past_of(db, use)}


def record_data(path: Path = DB, seen: str | None = None, now: datetime | None = None) -> dict:
    """What the page is drawn from. `seen`: the reading the page holds; when it is still so, only that is said."""
    record = estimates.est_record
    try:
        with closing(estimates.reading(path)) as db:
            meta = dict(db.execute("SELECT key, value FROM est_meta"))
            got = {"filled_at": meta.get("filled_at"), "collected_at": meta.get("log_collected"), "cases": record.CASES, "ten": record.TEN, "method": record.M.METHOD, "under": record.UNDER, "width": record.WIDTH, **worked_out(path, db)}
    except sqlite3.Error as exc:
        raise Unread(f"{type(exc).__name__}: {exc}") from exc
    mark = hashlib.sha256(json.dumps(got).encode()).hexdigest()[:16]
    head = {"now": estimates.now_of(now), "seen": mark}
    return {**head, "same": True} if seen == mark else {**head, **got}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Every estimate kept, and what its story used, as JSON (read-only).")
    ap.add_argument("--estimator", type=Path, default=DB)
    json.dump(record_data(ap.parse_args(argv).estimator), sys.stdout, indent=1, ensure_ascii=False)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
