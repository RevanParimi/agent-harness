#!/usr/bin/env python3
"""Where every token of the harness went, by hour: what the Cost page adds up and filters. Read-only.

    python3 ui/cost.py

One row per session, hour, model and helper-or-not. The page does the sums, so a filter needs no new reading.
The rules (what a kind of token is, what the context was made of) are in RULES.md; change both together.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import sqlite3
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from itertools import groupby
from pathlib import Path

import night
import sessionlist
from night import stamp

# what a context is made of, as sessionlist.py names it
MADE = ("start", "kept", "read", "command", "search", "web", "helper", "edit", "guide", "browser", "service", "other", "own", "message")
PRICE = "input, cache_write_5m, cache_write_1h, cache_read, output"
AHEAD = timedelta(hours=5, minutes=30)


def hour_of(text: str) -> str:
    """The hour of the owner's clock (IST) that a moment lies in: "2027-03-10T23"."""
    return (datetime.fromisoformat(text[:19]) + AHEAD).isoformat()[:13]


def whole(parts: dict[str, float], total: int) -> list[int]:
    """The parts in whole tokens, adding up to the total: what rounding leaves goes to the largest."""
    out = [round(parts.get(key, 0)) for key in MADE]
    out[out.index(max(out))] += total - sum(out)
    return out


def made_of(calls: list[tuple], tools: dict[int, list[sqlite3.Row]]):
    """Before each call, what its context was made of: every part that came in is read again at every later call."""
    adds, cuts, _, _ = sessionlist.came_in(calls, tools)
    cut_at = {c["i"] for c in cuts}
    parts: dict[str, float] = {}
    for i, call in enumerate(calls):
        if i == 0 or i in cut_at:
            parts = {"kept" if i else "start": call[2]}
        else:
            for key, tokens in adds[i].items():
                parts[key] = parts.get(key, 0) + tokens
            if parts.get("own", 0) < 0:          # it lost more than its own writing: the rest shrinks evenly
                rest = sum(n for key, n in parts.items() if key != "own")
                parts = {key: n * call[2] / rest for key, n in parts.items() if key != "own"} if rest else {}
        yield parts


def rows_of(db: sqlite3.Connection, now: datetime, collected: str | None) -> dict:
    listed = sessionlist.rows_of(db, now, collected)
    record = dict(db.execute("SELECT run_id, session_id FROM phases"))
    own = {r["session_id"]: r for r in db.execute(f"SELECT session_id, parent_id, account, {sessionlist.KIND} AS kind, started FROM sessions")}
    out, place = [], {}

    def enter(session_id: str | None, s: dict) -> None:
        row = own.get(session_id)
        place[session_id] = len(out)
        out.append({**{k: s[k] for k in ("id", "kind", "story", "step", "work", "result", "text")},
                    "account": row["account"] if row else None, "at": hour_of(s["start"]), "recorded": row is not None})

    for s in listed:
        enter(record.get(s["id"], s["id"]), s)      # a phase is listed by its run; one whose row is not written yet, by its session

    tools: dict[str, dict[int, list[sqlite3.Row]]] = defaultdict(lambda: defaultdict(list))
    for t in db.execute("SELECT session_id, call_n, tool_use_id, name, out_chars FROM tools ORDER BY ts, call_n"):
        tools[t["session_id"]][t["call_n"]].append(t)

    models: dict[str, int] = {}
    sums: dict[tuple, list] = {}
    every = db.execute(f"SELECT session_id, n, ts, {night.CONTEXT} AS context, coalesce(output,0) AS output, model, coalesce(input,0),"
                       " coalesce(cache_write_5m,0), coalesce(cache_write_1h,0), coalesce(cache_read,0) FROM calls ORDER BY session_id, ts, n")
    for ident, calls in groupby(map(tuple, every), key=lambda c: c[0]):
        calls, row = [c[1:] for c in calls], own.get(ident)
        if row is None:
            continue
        helper = row["kind"] == "subagent"
        root = row["parent_id"] if helper and row["parent_id"] in place else ident
        if root not in place:                    # a helper whose session is gone
            enter(root, {"id": ident, "kind": row["kind"], "start": row["started"] or calls[0][1],
                         **dict.fromkeys(("story", "step", "work", "result", "text"))})
        for call, parts in zip(calls, made_of(calls, tools.get(ident, {}))):
            key = (hour_of(call[1]), place[root], int(helper), models.setdefault(call[4], len(models)))
            mine = sums.setdefault(key, [[0] * 5, defaultdict(float)])
            for k, n in enumerate((*call[5:9], call[3])):
                mine[0][k] += n
            for part, n in parts.items():
                mine[1][part] += n

    prices = {r[0]: list(r)[1:] for r in db.execute(f"SELECT model, {PRICE} FROM prices")}
    hours = sorted({key[0] for key in sums})
    at = {hour: i for i, hour in enumerate(hours)}
    return {
        "sessions": out, "hours": hours, "groups": MADE,
        "models": [{"id": m, **dict(zip(("family", "version"), sessionlist.model_of(m))), "price": prices.get(m)} for m in models],
        # session, hour, model, helper; new, written for 5 minutes, for an hour, read again, output; then the groups
        "rows": [[session, at[hour], model, helper, *figures, *whole(parts, sum(figures[:4]))]
                 for (hour, session, helper, model), (figures, parts) in sorted(sums.items(), key=lambda kv: kv[0])],
    }


def read_all(path: Path, now: datetime) -> tuple[str | None, dict]:
    with contextlib.closing(night.connect(path)) as db:
        db.execute("BEGIN")                  # one moment of the log
        collected = sessionlist.last_reading(db)
        return collected, rows_of(db, now, collected)


# What the first answer of a visit says of older sessions: those alike in all of this, on the same day and with the same models, are one with their number `n`
SHORT = 200           # rows: a log with no more comes whole at once
ALIKE = ("kind", "story", "work", "result", "account", "recorded")


def folded(rows: dict, now: datetime) -> dict:
    """The whole answer in less than half the room, so that it does not grow past what a slow phone can take: before yesterday (`hourly`) only days are told,
    not hours, and sessions that lie in one day and are alike are one. Every sum and every count stays what it was. What needs more waits for the whole answer,
    right after this one: one of these days by the hour, a session by itself, and its words."""
    line = (now + AHEAD - timedelta(days=1)).date().isoformat()          # "the last 24 hours" begins on that day or on this one
    hours, days, used = rows["hours"], defaultdict(set), defaultdict(set)
    for r in rows["rows"]:
        days[r[0]].add(hours[r[1]][:10])
        used[r[0]].add(r[2])
    sessions, place, alike = [], [], {}
    for i, s in enumerate(rows["sessions"]):
        day = s["at"][:10]
        if day >= line or days[i] - {day}:
            place.append(len(sessions))
            sessions.append({**s, "text": s["text"] and night.LATER})
            continue
        key = (day, frozenset(used[i]), *(s[k] for k in ALIKE))        # the page counts the sessions of a model, and none that used no token
        if key not in alike:
            alike[key] = len(sessions)
            sessions.append({**{k: s[k] for k in ALIKE}, "at": day, "n": 0})
        sessions[alike[key]]["n"] += 1
        place.append(alike[key])
    sums: dict[tuple, list[int]] = {}
    for session, hour, model, helper, *figures in rows["rows"]:
        at = hours[hour] if hours[hour] >= line else hours[hour][:10]
        mine = sums.setdefault((at, place[session], model, helper), [0] * len(figures))
        for k, n in enumerate(figures):
            mine[k] += n
    told = sorted({key[0] for key in sums})
    index = {at: i for i, at in enumerate(told)}
    turned = [[session, index[at], model, helper, *figures] for (at, session, model, helper), figures in sorted(sums.items())]
    # like figures side by side take less room on the way: turned back by the page (costlogic.js, `upright`)
    return {**rows, "brief": True, "hourly": line, "sessions": sessions, "hours": told, "rows": [], "turned": [list(column) for column in zip(*turned)]}


def cost_data(path: Path = night.DB, seen: str | None = None, now: datetime | None = None, first: bool = False) -> dict:
    """`seen` is the reading the page already has: when the log is no newer, only that is said. `first`: the older days in less room, and no words (`folded`)."""
    now = now or datetime.now(timezone.utc)
    collected, rows = night.kept(path, "cost " + night.night_of(now), lambda: read_all(path, now))
    head = {"now": stamp(now), "collected_at": collected}
    if seen and seen == collected:
        return {**head, "same": True}
    return {**head, **(folded(rows, now) if first and len(rows["rows"]) > SHORT else rows)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Where every token went, by hour, as JSON (read-only).")
    ap.add_argument("--db", type=Path, default=night.DB)
    args = ap.parse_args(argv)
    try:
        data = cost_data(args.db)
    except (sqlite3.Error, ValueError) as exc:
        print(f"cost: {exc}", file=sys.stderr)
        return 1
    json.dump(data, sys.stdout, ensure_ascii=False)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
