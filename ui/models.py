#!/usr/bin/env python3
"""Which model for which job: the Models page. Read-only, from the estimator's own database.

    python3 ui/models.py --estimator /path/to/estimator.db

The rules are in RULES.md; change both together. The runs are est_calib.py's (est3_runs), the factors, their ranges and what it takes to be
surer est_factors.py's (est7_*). None of it is worked out again here (docs/ESTIMATOR.md).
"""
from __future__ import annotations

import argparse
import json
import re
import sqlite3
import statistics as st
import sys
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
for folder in (HERE, HERE.parent):
    if str(folder) not in sys.path:
        sys.path.append(str(folder))

from points import COUNTS, DB, Unread, family  # noqa: E402

try:                            # the tasks' cards, for their names; without them a task has its id only
    from est_tasks import TASKS as CARDS
except ImportError:
    CARDS = {}

JOBS = ("plan", "build", "review")
FAMILIES = ("opus", "sonnet", "haiku")
MEASURES = {"units": "units_cold", "hours": "working_s"}      # as est_factors.py measures: the first call as if nothing had been in the cache
GRADED, CORRECTED = "as graded", "corrected"
DIFFERS = .05                   # est_factors.py's: a factor differs from task to task when chance does it less often


def title(task: str) -> str | None:
    first = (CARDS.get(task) or {}).get("card", "").partition("\n")[0]
    return first.lstrip("# ").strip() or None


def said(text: str | None) -> dict | None:
    """What decided, from the grader's own line: tests run and failed, points of the answer key, or the line itself."""
    if not text:
        return None
    ran = re.findall(r": (\d+) ran, (\d+) failed", text)
    if ran:
        return {"tests": sum(int(n) for n, _ in ran), "failed": sum(int(n) for _, n in ran)}
    key = re.match(r"(\d+) of (\d+) points, (\d+) needed", text)
    if key:
        return dict(zip(("points", "of", "needed"), map(int, key.groups())))
    return {"text": text[:200]}


def use(run: sqlite3.Row, measure: str) -> float:
    return run[MEASURES[measure]] / (3600 if measure == "hours" else 1)


def counted(runs: list[sqlite3.Row], grades: dict[str, int]) -> dict:
    """One model's runs of one job, added up. A passed result pays for the failed tries too."""
    passed = sum(grades.get(r["folder"], r["passed"]) for r in runs)
    return {"runs": len(runs), "graded": sum(r["passed"] for r in runs), "passed": passed, **{m: st.mean(use(r, m) for r in runs) for m in MEASURES},
            "tokens": round(st.mean(r["tokens"] for r in runs)), "calls": round(st.mean(r["calls"] for r in runs)),
            "result": {m: sum(use(r, m) for r in runs) / passed if passed else None for m in MEASURES}}


def one_run(run: sqlite3.Row, grades: dict[str, int], kept: dict) -> dict:
    return {"try": run["try"], **{m: use(run, m) for m in MEASURES}, "tokens": run["tokens"], "calls": run["calls"], "graded": run["passed"],
            "passed": grades.get(run["folder"], run["passed"]), "said": said(run["detail"]), "kept": run["folder"] in kept}


def factors_of(rows: list[sqlite3.Row]) -> dict:
    """{measure: {"now": the factor that counts, "graded": the one before any grade was corrected}}"""
    out: dict[str, dict] = {}
    for basis, name in ((GRADED, "graded"), (GRADED, "now"), (CORRECTED, "now")):
        for r in rows:
            if r["basis"] == basis:
                out.setdefault(r["measure"], {})[name] = {"why": r["why"]} if r["factor"] is None else {k: r[k] for k in ("factor", "low", "high", "tasks", "undrawn")}
    return out


def enough_of(rows: list[sqlite3.Row]) -> dict:
    """What it takes to be surer: [too few, enough] tasks, None when no number tried was enough; and whether more tries of the same tasks would do."""
    return {r["measure"]: {"held": r["tasks"], "tasks": json.loads(r["tasks_passes_too"]), "tries": json.loads(r["tries_passes_too"]) is not None, "differs": r["chance"] < DIFFERS} for r in rows}


def own(db: sqlite3.Connection, job: str) -> dict | None:
    """The same job in our own finished stories: the middle one of those that had it."""
    rows = db.execute("SELECT j.units, j.working_s, j.effort FROM est_jobs j JOIN est_stories s ON s.task = j.task WHERE s.finished = 1 AND j.job = ? AND j.units > 0", (job,)).fetchall()
    efforts = Counter()
    for units, _, effort in rows:
        efforts[effort] += units
    return {"n": len(rows), "units": st.median(r[0] for r in rows), "hours": st.median(r[1] or 0 for r in rows) / 3600,
            "effort": {k: round(v / sum(efforts.values()), 3) for k, v in efforts.items() if k}} if rows else None


def prompt_of(db: sqlite3.Connection) -> int | None:
    """What a call in our own finished stories reads, on average: some models cost more above a length."""
    read, calls = db.execute(f"SELECT SUM({' + '.join('j.' + c for c in COUNTS if c != 'output')}), SUM(j.calls) FROM est_jobs j JOIN est_stories s ON s.task = j.task WHERE s.finished = 1 AND j.calls > 0").fetchone()
    return round(read / calls) if read and calls else None


def held_in(path: Path) -> dict:
    try:
        got = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return got if isinstance(got, dict) else {}


def judges(db: sqlite3.Connection, folder: Path) -> tuple[str | None, str | None, dict]:
    """The model that graded plans and reviews (est_data.py's config names it), and the model of the session that corrected grades later
    (its file names the task it was done under). Both can be one of the models compared, so the page says it.
    And the runs whose grade was looked at and stayed."""
    calib = held_in(folder / "config.json").get("calib") or {}
    again = held_in(Path(calib["dir"], "regrades.json")) if calib.get("dir") else {}
    task = str(again.get("checked") or "").split(",")[0]
    by = db.execute("SELECT model FROM est_stories WHERE task = ?", (task,)).fetchone()
    return family(calib["grader"]) if calib.get("grader") else None, family(by[0]) if by else None, again.get("kept") or {}


def jump(price: dict | None) -> dict | None:
    """A second price for long calls: from what length, and how many times as much."""
    over = (price or {}).get("over")
    return {"prompt": over["prompt"], "times": round(over["input"] / price["input"], 1)} if over else None


def worked_out(db: sqlite3.Connection, tables: set[str], folder: Path) -> dict:
    read = lambda table: db.execute(f"SELECT * FROM {table}").fetchall() if table in tables else []      # noqa: E731
    every = db.execute(f"SELECT *, {' + '.join(COUNTS)} AS tokens FROM est3_runs ORDER BY size, task, \"try\", started").fetchall() if "est3_runs" in tables else []
    runs = [r for r in every if r["excluded"] is None]
    factors, spread, sizes, dollars, corrected = (read(f"est7_{name}") for name in ("factors", "spread", "sizes", "dollars", "grades"))
    grades = {r["folder"]: r["passed"] for r in corrected}
    base = factors[0]["base"] if factors else None
    ids = {r["model"]: r["model_id"] for r in sorted(runs, key=lambda r: r["model"])}
    order = sorted(ids, key=lambda m: (m != base, FAMILIES.index(m) if m in FAMILIES else len(FAMILIES), m))
    paid = {(r["job"], r["model"]): r["dollars_a_passed_result"] for basis in (GRADED, CORRECTED) for r in dollars if r["basis"] == basis}
    alone = {(r["task"], r["model"], r["measure"]): r["factor_every_run"] for r in sizes}
    prices, (grader, corrected_by, kept) = held_in(folder / "prices.json"), judges(db, folder)
    jobs = []
    for job in sorted({r["job"] for r in runs}, key=lambda j: (JOBS.index(j) if j in JOBS else len(JOBS), j)):
        mine = {m: [r for r in runs if r["job"] == job and r["model"] == m] for m in order}
        of = lambda rows, m: [r for r in rows if r["job"] == job and r["model"] == m]      # noqa: E731, B023
        tasks = {r["task"]: r["size"] for r in runs if r["job"] == job}
        jobs.append({
            "job": job, "story": own(db, job),
            "models": {m: {**counted(rows, grades), "factors": factors_of(of(factors, m)), "enough": enough_of(of(spread, m)), "dollars": paid.get((job, m))} for m, rows in mine.items() if rows},
            "tasks": [{"id": task, "title": title(task), "size": size, "models": {
                m: {**{measure: st.mean(use(r, measure) for r in held) for measure in MEASURES}, "factor": {measure: alone.get((task, m, measure)) for measure in MEASURES},
                    "runs": [one_run(r, grades, kept) for r in held]}
                for m, rows in mine.items() if (held := [r for r in rows if r["task"] == task])}} for task, size in tasks.items()]})
    began = [r["started"] for r in runs]
    return {"base": base, "models": [{"key": m, "id": ids[m], "over": jump(prices.get(ids[m]))} for m in order], "grader": grader, "corrected_by": corrected_by, "prompt": prompt_of(db),
            "effort": sorted({r["effort"] for r in runs}), "from": min(began, default=None), "to": max(began, default=None),
            "left": dict(Counter(r["excluded"] for r in every if r["excluded"] is not None)), "newer": max(0, len(runs) - sum(r["runs"] for r in sizes if r["measure"] == "units")) if factors else 0,
            "jobs": jobs, "grades": [{k: r[k] for k in ("task", "model", "try", "was", "passed", "why")} for r in corrected]}


def models_data(path: Path = DB, seen: str | None = None, now: datetime | None = None) -> dict:
    """What the page is drawn from. `seen`: the reading the page holds; one that is no newer answers only that."""
    try:
        with closing(sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=10)) as db:
            db.row_factory = sqlite3.Row
            tables = {name for name, in db.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
            made = db.execute("SELECT MAX(made_at) FROM est7_factors").fetchone()[0] if "est7_factors" in tables else None
            held = "{}, {}".format(*db.execute("SELECT COUNT(*), MAX(finished) FROM est3_runs").fetchone()) if "est3_runs" in tables else "none"
            filled = db.execute("SELECT value FROM est_meta WHERE key = 'filled_at'").fetchone()
            beside = [f.stat().st_mtime_ns if f.is_file() else 0 for f in (path.parent / "config.json", path.parent / "prices.json")]
            mark = f"{made}|{held}|{filled and filled[0]}|{beside[0]}|{beside[1]}"
            told = {"now": (now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ"), "seen": mark}
            return {**told, "same": True} if seen == mark else {**told, "made_at": made, **worked_out(db, tables, path.parent)}
    except sqlite3.Error as exc:
        raise Unread(f"{type(exc).__name__}: {exc}") from exc


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="The same tasks on every model, as JSON (read-only).")
    ap.add_argument("--estimator", type=Path, default=DB)
    json.dump(models_data(ap.parse_args(argv).estimator), sys.stdout, indent=1, ensure_ascii=False)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
