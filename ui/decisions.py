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
import sessionlist
from night import is_optional, parse, stamp

OPEN_DAYS = 7              # a question this old with no answer on record is "old": it was mostly answered in a chat
# a subject that names nothing: two entries called so are not about the same thing
GENERAL = re.compile(r"(?:manual(?: session)?|autopilot|chat|q&a|questions?)(?: *\([^)]*\))?", re.I)
NO_DECISION = re.compile(r"none\b|nothing(?: new)?\W*$", re.I)
ASIDE = re.compile(r"\((?:nothing|none|neither)\b[^)]*\)\.?$|Tokens \(autopilot", re.I)     # beside the question, not part of it


REMARK = re.compile(r"\([^()]*\)\.?")       # "(all proposals in a draft; nothing is decided)" is about the list, no decision of it
BESIDE = re.compile(r"\bnot an? [A-Z]\w+ task\b")      # the owner's chat about something else says so in its title


def beside(title: str) -> bool:
    return bool(BESIDE.search(title or ""))


LANE = re.compile(r"(decision)[- ]path\b|(light)(?=$|,| \()", re.I)


def lane_of(title: str) -> str | None:
    """The lane a summary's title names after its subject; None: it names none (a chat, another track's session)."""
    found = next((m for part in title.split("·")[1:] if (m := LANE.match(part.strip()))), None)
    return (found[1] or found[2]).lower() if found else None


def give_lanes(rows: list[dict]) -> None:
    """The lane each summary's title names; one that names none has its task's, when all of the task's others that name one agree."""
    of: dict[str, set[str]] = {}
    for row in rows:
        row["lane"] = lane_of(row["title"])
        if row["lane"] and row["key"]:
            of.setdefault(row["key"], set()).add(row["lane"])
    for row in rows:
        if not row["lane"] and len(of.get(row["key"], ())) == 1:
            row["lane"] = next(iter(of[row["key"]]))


def remark(body: str) -> str | None:
    said = [d for d in night.bullets(night.section(body, "Decisions I took") or "") if REMARK.fullmatch(d) and not ASIDE.match(d)]
    return " ".join(d.rstrip(".").strip("()") for d in said) or None


DRAFT = re.compile(r"\bnothing is decided\b|\ball proposals\b", re.I)


def is_draft(said: str | None) -> bool:
    """What such a remark stands above is proposed, not decided."""
    return bool(DRAFT.search(said or ""))


def taken(body: str) -> list[str]:
    return [d for d in night.bullets(night.section(body, "Decisions I took") or "") if not NO_DECISION.match(d) and not ASIDE.match(d) and not REMARK.fullmatch(d)]


def asked(body: str) -> list[str] | None:
    """The question's words; empty: "nothing"; None: the summary has no such part."""
    part = night.section(body, "Needs you")
    if part is None:
        return None
    items = night.bullets(part)
    items = [i for i in items if not ASIDE.match(i)] or items
    return [] if night.is_nothing(items) else items


def fates(rows: list[dict]) -> dict[int, tuple[str, int, bool]]:
    """Of each question (its place in `rows`) that has one: "settled" or "again", by which later summary, and whether that one
    names it on a "Settles" line. The rule is Tonight's (night.needs_you), but here one written by hand is listed too."""
    waiting: dict[str, int] = {}
    out: dict[int, tuple[str, int, bool]] = {}
    for i, row in enumerate(rows):
        for key in [k for k in waiting if night.settles(row["body"], k)]:
            out[waiting.pop(key)] = ("settled", i, True)
        if row["asked"] is None or not row["key"]:
            continue
        if row["key"] in waiting:
            if row["stands"]:
                continue
            out[waiting.pop(row["key"])] = ("again" if row["asked"] else "settled", i, False)
        if row["asked"]:
            waiting[row["key"]] = i
    return out


def rows_of(db: sqlite3.Connection) -> list[dict]:
    """Every summary in time, with who wrote it, its task, its name, and what it decided and asked."""
    phases = {r["run_id"]: r for r in db.execute("SELECT run_id, started, kind FROM phases")}
    rows = night.summaries_of(db)
    # until then a summary was filed with no run id, whoever wrote it
    since = min((r["ts"] for r in rows if r["run_id"] and not r.get("linked")), default="")
    for row in rows:
        by_hand = night.is_manual(row["title"])
        row["phase"] = None if by_hand else phases.get(row["run_id"])
        row["kind"] = "phase" if row["run_id"] and not by_hand else "manual" if by_hand or (since and row["ts"] >= since) else None
        key = night.CUT.sub("…", night.task_of(row))
        row["key"] = None if GENERAL.fullmatch(key) else key
        parts = [p.strip() for p in row["title"].split("·")]
        about = parts[1] if len(parts) > 2 and parts[1].lower() != "manual" else key      # "manual · the login · done"
        row["name"] = night.CUT.sub("…", row["key"] or about)
        # of two parts the second is how it ended: "Why it slowed down · done"
        row["step"] = (night.title_parts(row["title"])[1] or None) if row["key"] and len(parts) > 2 else None
        row["took"], row["asked"] = taken(row["body"]), asked(row["body"])
        row["stands"] = night.stands(night.bullets(night.section(row["body"], "Needs you") or ""))
        row["work"] = night.work_of(row["phase"]["kind"] if row["phase"] else None, row["title"])
        row["session"] = row["run_id"] if row["phase"] else None
        row["night"] = night.night_of(parse(row["phase"]["started"] if row["phase"] else row["ts"]))
    return rows


def read_all(path: Path) -> tuple[str | None, list[dict], dict[int, tuple[str, int, bool]]]:
    """The log's last reading, every summary, and what became of each question: all that does not depend on the time."""
    def read():
        with contextlib.closing(night.connect(path)) as db:
            db.execute("BEGIN")              # one moment of the log
            collected, rows = sessionlist.last_reading(db), rows_of(db)
        give_lanes(rows)
        return collected, rows, fates(rows)
    return night.kept(path, "summaries", read)


def entries_of(rows: list[dict], fate: dict[int, tuple[str, int, bool]], now: datetime) -> list[dict]:
    out = []
    for i, row in enumerate(rows):
        if not row["took"] and not row["asked"]:
            continue
        question = None
        if row["asked"]:
            state, by, named = fate.get(i, (None, None, False))
            later = rows[by] if by is not None else None
            old = now - parse(row["ts"]) > timedelta(days=OPEN_DAYS)
            question = {"items": row["asked"], **({"optional": True} if is_optional(row["asked"]) else {}), "state": state or ("old" if old else "open"),
                        "then": later and {"name": later["name"], "at": later["ts"], "session": later["session"], "named": named}}
        out.append({
            "id": row["id"], "at": row["ts"], "night": row["night"],
            "story": row["key"], "name": row["name"], "step": row["step"],
            "work": row["work"], "lane": row["lane"], "kind": row["kind"],
            "session": row["session"], "took": row["took"], "asks": question,
            **({"remark": said, "draft": is_draft(said)} if (said := remark(row["body"])) else {}), **({"beside": True} if beside(row["title"]) else {}),
        })
    return sorted(out, key=lambda e: e["at"], reverse=True)


AT_ONCE = 60          # so many of the newest summaries are sent with their decisions at first


def decisions_data(path: Path = night.DB, seen: str | None = None, now: datetime | None = None, first: bool = False) -> dict:
    """`seen` is the reading the page already has: when the log is no newer, only that is said. `first`: of the older ones only how many decisions they hold."""
    now = now or datetime.now(timezone.utc)
    collected, rows, fate = read_all(path)
    head = {"now": stamp(now), "collected_at": collected, "tonight": night.night_of(now), "open_days": OPEN_DAYS}
    if seen and seen == collected:
        return {**head, "same": True}
    entries = entries_of(rows, fate, now)
    if not first or not any(e["took"] for e in entries[AT_ONCE:]):
        return {**head, "entries": entries}
    return {**head, "brief": True, "entries": [*entries[:AT_ONCE], *({**e, "took": [night.LATER] * len(e["took"])} for e in entries[AT_ONCE:])]}


def elsewhere(path: Path, day: str, now: datetime | None = None) -> int:
    """How many questions of a night have no answer on record and are not on Tonight, which knows only the autopilot's."""
    _, rows, fate = read_all(path)
    return sum(e["night"] == day and not e["session"] and bool(e["asks"]) and e["asks"]["state"] in ("open", "old")
               for e in entries_of(rows, fate, now or datetime.now(timezone.utc)))


def recent(path: Path, now: datetime | None = None) -> int:
    """How many recent questions have no answer on record, as the headline of Decisions counts them: without those of other chats."""
    _, rows, fate = read_all(path)
    return sum(bool(e["asks"]) and e["asks"]["state"] == "open" and not e.get("beside") for e in entries_of(rows, fate, now or datetime.now(timezone.utc)))


def table_of(text: str) -> tuple[str, list[list[str]] | None]:
    """The text without its table, and the table's rows, its head first; None: it has none that can be read as one."""
    lines = text.splitlines()
    rows = [[cell.strip().replace("**", "").replace("`", "") for cell in line.strip().strip("|").split("|")] for line in lines if line.strip().startswith("|")]
    if len(rows) < 3 or not all(re.fullmatch(r":?-+:?", cell) for cell in rows[1]):
        return text, None
    return "\n".join(line for line in lines if not line.strip().startswith("|")), [rows[0], *rows[2:]]


def parts_of(body: str) -> list[dict]:
    """A summary in its parts: what stands before the first name in bold has no title."""
    lines = re.sub(rf"{night.INLINE}(?=\*\*(?:{night.PARTS}):?\*\*)", "\n", body or "")
    out = []
    for piece in re.split(r"^(?=\*\*[^*\n]+\*\*)", lines, flags=re.M):
        head = re.match(r"\*\*([^*\n]+?):?\*\*[ \t:—-]*", piece)
        body, table = table_of(piece[head.end():] if head else piece)
        items = night.bullets(body)
        if head or items or table:
            out.append({"title": head.group(1) if head else None, "items": items, **({"table": table} if table else {})})
    return out


def summary_data(path: Path, ident: str) -> dict:
    row = next((r for r in read_all(path)[1] if r["id"] == ident), None)
    if not row:
        raise sessionlist.NotFound(ident)
    return {"id": row["id"], "at": row["ts"], **{k: row[k] for k in ("name", "step", "work", "kind", "session")}, "parts": parts_of(row["body"])}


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
