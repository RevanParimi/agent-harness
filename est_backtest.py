#!/usr/bin/env python3
"""The estimate on past runs of 10 and of 20 stories, each made before its first story began (HARNESS-8, EST6).

    python3 -B est_backtest.py --config <config.json>

Writes est6_runs (one row a past run) and est6_figures of the estimator's database. Calls no model.
The pass line: real use at or under the upper end in at least 9 of 10 runs, and the upper end at most 1.5 times the middle."""
import argparse
import json
import sqlite3
import statistics as st
import time
from pathlib import Path

import estimate as M

SIZES = (10, 20)
SHARE = 0.9             # real use at or under the upper end
WIDTH = 1.5             # the upper end against the middle
ROW = ("size", "measure", "start", "task", "newest_known_end", "use", "real", "base", "low", "mid", "up")


def judge(stories, n, measure, history=None, plain=False, cases=()):
    """One size and one measure: the rows, the share under the upper end, the widest range, and the verdict. `plain`: the
    stories are only counted, so no lane or size is used. `cases`: the record's closed stories (estimate.proven)."""
    history = history or M.History(stories)
    rows, at_index = [], []
    for i in range(len(history.stories) - n + 1):
        start = history.stories[i]["first"]
        seen = history.seen(i)
        if len(seen) < M.MIN:
            continue
        use = None if plain else M.choose(stories, cases, start)["use"]     # from what was known then, no look ahead
        got = M.spread(stories, n, measure, use, start, history)
        if "up" not in got:
            continue
        real, base = history.run(i, n, measure, use)
        if real <= 0 or base * got["mid"] <= 0:                             # nothing to compare: no work was seen
            continue
        at_index.append(i)
        rows.append({"size": n, "measure": measure, "start": start, "task": history.stories[i]["task"],
                     "newest known end": max(s["last"] for s in seen), "use": use, "real": real, "base": base,
                     "low": base * got["low"], "mid": base * got["mid"], "up": base * got["up"]})
    if not rows:
        return {"runs": 0, "separate": 0, "verdict": "too few to say", "rows": []}
    under = [r["real"] <= r["up"] * (1 + 1e-9) for r in rows]
    # the separate runs: every start a set of non-overlapping ones can have
    held = dict(zip(at_index, under))
    sets = []
    for offset in range(n):
        mine, free = [], at_index[0] + offset
        for i in at_index:
            if i >= free:
                mine.append(held[i])
                free = i + n
        if mine:
            sets.append(st.mean(mine))
    share, worst = st.mean(under), max(r["up"] / r["mid"] for r in rows)
    out = {"runs": len(rows), "separate": M.separate(at_index, n), "from": rows[0]["start"],
           "share under upper": round(share, 3), "separate sets, worst": round(min(sets), 3),
           "separate sets, middle": round(st.median(sets), 3),
           "share under lower": round(st.mean(r["real"] < r["low"] for r in rows), 3),
           "worst upper/middle": round(worst, 3), "middle upper/middle": round(st.median(r["up"] / r["mid"] for r in rows), 3),
           "real/middle: middle, lowest, highest": [round(f(r["real"] / r["mid"] for r in rows), 3)
                                                    for f in (st.median, min, max)],
           "typical error of the middle": round(st.median(abs(r["mid"] - r["real"]) / r["real"] for r in rows), 3),
           "typical error of the plain mean": round(st.median(abs(r["base"] - r["real"]) / r["real"] for r in rows), 3),
           "runs that used lane or size": sum(r["use"] is not None for r in rows), "rows": rows}
    passed = share >= SHARE and worst <= WIDTH + 1e-9
    out["verdict"] = "too few to say" if out["separate"] < M.MIN else "passed" if passed else "failed"
    out["line"] = "met" if passed else "not met"                            # what the figures say, however few
    return out


def run(db):
    """Every size and measure, with lane or size and as a plain count; kept in est6_runs and est6_figures. Returns
    {"<size> <measure>[, plain count]": figures}."""
    stories = M.load(db)
    history, cases = M.History(stories), M.proven(db)
    out = {f"{n} {measure}{', plain count' if plain else ''}": judge(stories, n, measure, history, plain, cases)
           for n in SIZES for measure in M.MEASURES for plain in (False, True)}
    now = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
    with db:
        db.execute("DROP TABLE IF EXISTS est6_runs")
        db.execute(f"CREATE TABLE est6_runs(plain, {', '.join(ROW)})")
        db.execute("CREATE TABLE IF NOT EXISTS est6_figures(name TEXT PRIMARY KEY, value TEXT, at TEXT)")
        db.execute("DELETE FROM est6_figures")
        for name, got in out.items():
            db.executemany(f"INSERT INTO est6_runs VALUES (?,{','.join('?' * len(ROW))})",
                           [[int(name.endswith("plain count")), *(r[c.replace("newest_known_end", "newest known end")]
                                                                   for c in ROW)] for r in got["rows"]])
            figures = {k: v for k, v in got.items() if k != "rows"} | {"stories": len(stories), "method": M.METHOD}
            db.execute("INSERT INTO est6_figures VALUES (?,?,?)", (name, json.dumps(figures), now))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--config", required=True)
    args = ap.parse_args(argv)
    db = sqlite3.connect(json.loads(Path(args.config).read_text())["out"], timeout=900)
    try:
        got = run(db)
    finally:
        db.close()
    for name, figures in got.items():
        print(name, json.dumps({k: v for k, v in figures.items() if k != "rows"}))


if __name__ == "__main__":
    main()
