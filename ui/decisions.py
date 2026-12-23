#!/usr/bin/env python3
"""Every decision taken for the owner and every question asked of them, with what became of it: the Decisions page. Read-only.

    python3 ui/decisions.py

Both are written in a session's summary, under "Decisions I took" and "Needs you". The rules are in RULES.md; change both together.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import re
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import night
import sessions
from night import parse, stamp

OPEN_DAYS = 7              # a question this old with no answer on record is "old": it was mostly answered in a chat
# a subject that names nothing: two entries called so are not about the same thing
GENERAL = re.compile(r"(?:manual(?: session)?|autopilot|chat|q&a|questions?)(?: *\([^)]*\))?", re.I)
NO_DECISION = re.compile(r"none\b|nothing(?: new)?\W*$", re.I)
CUT = re.compile(r"\s*\[cut: \d+ more characters\]$")                                       # agentlog.py's mark on a long text
ASIDE = re.compile(r"\((?:nothing|none|neither)\b[^)]*\)\.?$|Tokens \(autopilot", re.I)     # beside the question, not part of it


def taken(body: str) -> list[str]:
    return [d for d in night.bullets(night.section(body, "Decisions I took") or "") if not NO_DECISION.match(d) and not ASIDE.match(d)]


def asked(body: str) -> list[str] | None:
    """The question's words; empty: "nothing"; None: the summary has no such part."""
    part = night.section(body, "Needs you")
    if part is None:
        return None
    items = night.bullets(part)
    items = [i for i in items if not ASIDE.match(i)] or items
    return [] if night.is_nothing(items) else items


def fates(rows: list[dict]) -> dict[int, tuple[str, int]]:
    """Of each question (its place in `rows`) that has one: "settled" or "again", and by which later summary.
    The rule is Tonight's (night.needs_you), but here one written by hand is listed too, so it can be asked again."""
    waiting: dict[str, int] = {}
    out: dict[int, tuple[str, int]] = {}
    for i, row in enumerate(rows):
        named = set(night.SETTLED_ID.findall((night.section(row["body"], "Settles") or "").split("\n")[0]))
        for key in [k for k in waiting if (ids := set(night.SETTLED_ID.findall(k))) and ids <= named]:
            out[waiting.pop(key)] = ("settled", i)
        if row["asked"] is None or not row["key"]:
            continue
        if row["key"] in waiting:
            out[waiting.pop(row["key"])] = ("again" if row["asked"] else "settled", i)
        if row["asked"]:
            waiting[row["key"]] = i
    return out


def entries_of(db: sqlite3.Connection, now: datetime) -> list[dict]:
    phases = {r["run_id"]: r for r in db.execute("SELECT run_id, started, kind FROM phases")}
    rows = night.summaries_of(db)
    # until then a summary was filed with no run id, whoever wrote it
    since = min((r["ts"] for r in rows if r["run_id"] and not r.get("linked")), default="")
    for row in rows:
        by_hand = night.is_manual(row["title"])
        row["phase"] = None if by_hand else phases.get(row["run_id"])
        row["kind"] = "phase" if row["run_id"] and not by_hand else "manual" if by_hand or (since and row["ts"] >= since) else None
        key = CUT.sub("…", night.task_of(row))
        row["key"] = None if GENERAL.fullmatch(key) else key
        parts = [p.strip() for p in row["title"].split("·")]
        about = parts[1] if len(parts) > 2 and parts[1].lower() != "manual" else key      # "manual · the login · done"
        row["name"] = CUT.sub("…", row["key"] or about)
        # of two parts the second is how it ended: "Why it slowed down · done"
        row["step"] = (night.title_parts(row["title"])[1] or None) if row["key"] and len(parts) > 2 else None
        row["took"], row["asked"] = taken(row["body"]), asked(row["body"])
    fate = fates(rows)

    out = []
    for i, row in enumerate(rows):
        if not row["took"] and not row["asked"]:
            continue
        phase, question = row["phase"], None
        if row["asked"]:
            state, by = fate.get(i, (None, None))
            later = rows[by] if by is not None else None
            old = now - parse(row["ts"]) > timedelta(days=OPEN_DAYS)
            question = {"items": row["asked"], "state": state or ("old" if old else "open"),
                        "then": later and {"name": later["name"], "at": later["ts"], "session": later["run_id"] if later["phase"] else None}}
        out.append({
            "id": row["id"], "at": row["ts"], "night": night.night_of(parse(phase["started"] if phase else row["ts"])),
            "story": row["key"], "name": row["name"], "step": row["step"],
            "work": night.work_of(phase["kind"] if phase else None, row["title"]), "kind": row["kind"],
            "session": row["run_id"] if phase else None, "took": row["took"], "asks": question,
        })
    return sorted(out, key=lambda e: e["at"], reverse=True)


def decisions_data(path: Path = night.DB, seen: str | None = None, now: datetime | None = None) -> dict:
    """`seen` is the reading the page already has: when the log is no newer, only that is said."""
    now = now or datetime.now(timezone.utc)
    with contextlib.closing(night.connect(path)) as db:
        db.execute("BEGIN")
        collected = sessions.last_reading(db)
        head = {"now": stamp(now), "collected_at": collected, "tonight": night.night_of(now), "open_days": OPEN_DAYS}
        if seen and seen == collected:
            return {**head, "same": True}
        return {**head, "entries": entries_of(db, now)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Every decision and every question of the harness as JSON (read-only).")
    ap.add_argument("--db", type=Path, default=night.DB)
    args = ap.parse_args(argv)
    try:
        data = decisions_data(args.db)
    except sqlite3.Error as exc:
        print(f"decisions: {exc}", file=sys.stderr)
        return 1
    json.dump(data, sys.stdout, ensure_ascii=False, indent=1)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
