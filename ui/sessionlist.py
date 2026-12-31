#!/usr/bin/env python3
"""Every session of the harness, and one of them in full: what the Sessions page shows. Read-only.

    python3 ui/sessionlist.py                   # the list
    python3 ui/sessionlist.py --id 0310-2100-p1 # one session: a phase by its run, any other by its session id

The rules (what filled a session, what a cut is, who started it) are in RULES.md; change both together.
"""
from __future__ import annotations

import argparse
import contextlib
import json
import re
import sqlite3
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import night
from night import CONTEXT, parse, stamp, still_open

BUDGET = 200_000         # tokens of context a phase is asked to stay under
BARS = 60                # of one session's growth
CUT = 20_000             # a context that shrinks by more than this at once was cut back
STEPS = 8                # the biggest calls kept, per tool
FAILURES = 12            # the failed calls kept, over all tools
NOTE, FIRST = 240, 160   # characters, in the list
QUESTION, ANSWER = 1200, 3000

TOKENS = ("coalesce(input,0) + coalesce(cache_write_5m,0) + coalesce(cache_write_1h,0) + coalesce(cache_read,0)"
          " + coalesce(output,0)")
# a helper is what another session started; the log calls the helper of a trial a trial too
KIND = "CASE WHEN parent_id IS NULL THEN kind ELSE 'subagent' END"
FAMILY = re.compile(r"claude-([a-z]+)-?([\d-]*)")
MARKS = re.compile(r"\*\*|`|^#+ +", re.M)      # how a text is laid out, not what it says
# in one line: the date a last answer was filed under, and its first heading (the task and step stay: it is the only place they are)
FILED = re.compile(r"\A\d{4}-\d\d-\d\d(?: \d\d:\d\d IST)? · |^What I did *$", re.M)
FOLDER = re.compile(r"\br[0-9a-f]{10}\b")      # a trial's scratch copy
# how a session beside the autopilot is started: "Do the next step of the WEB-41 research, then stop." Several tasks: "(WEB-9, 10, 11)"
STARTED_FOR = re.compile(r"Do the next \w+ of\b")
SEVERAL = re.compile(r"\b([A-Z]{2,}(?:-[A-Z]+)*-)(\d+)((?:(?:, and|,| and) \d+\b)*)")
IMAGE = re.compile(r"\[image\]\s*")

# what a tool's answer is to a reader: the group it fills the context with
GROUPS = {
    "Read": "read", "NotebookRead": "read",
    "Bash": "command", "bash": "command", "Monitor": "command", "BashOutput": "command", "TaskOutput": "command",
    "Grep": "search", "Glob": "search",
    "WebFetch": "web", "WebSearch": "web",
    "Agent": "helper", "Task": "helper", "SendMessage": "helper", "SubagentHandback": "helper",
    "Edit": "edit", "Write": "edit", "NotebookEdit": "edit",
    "Skill": "guide", "ToolSearch": "guide",
}


class NotFound(LookupError):
    """No session of this id is in the log."""


def group_of(tool: str) -> str:
    if tool in GROUPS:
        return GROUPS[tool]
    if not tool.startswith("mcp__"):
        return "other"
    return "browser" if "chrome" in tool or "playwright" in tool else "service"


def tool_name(tool: str) -> str:
    """"mcp__chrome-devtools__take_screenshot" as "chrome-devtools: take screenshot"."""
    parts = tool.split("__", 2)
    return f"{parts[1]}: {parts[2].replace('_', ' ')}" if len(parts) == 3 and parts[0] == "mcp" else tool


def model_of(name: str | None) -> tuple[str | None, str | None]:
    """"claude-opus-5-6" as its family, "opus", and its version, "5.6"."""
    found = FAMILY.match(name or "")
    return (found.group(1), found.group(2).strip("-").replace("-", ".") or None) if found else (name or None, None)


def short(text: str | None, most: int) -> str | None:
    text = " ".join((text or "").split())
    return (text if len(text) <= most else text[:most - 1].rstrip() + "…") or None


def capped(text: str | None, most: int) -> tuple[str | None, int]:
    """A stored text for reading, and how many characters of it were left out."""
    text = (text or "").strip()
    return (text or None, 0) if len(text) <= most else (text[:most].rstrip(), len(text) - most)


def opening(text: str | None) -> str | None:
    """What a chat began with. Its pictures are not in the log."""
    words = IMAGE.sub("", text or "").strip()
    return short(words, FIRST) if words else "A picture" if text else None


def started_for(text: str | None) -> list[str]:
    """The tasks that a session outside the autopilot was started to work on, by its first words; mostly none."""
    if not STARTED_FOR.match(text or ""):
        return []
    return [head + n for head, one, more in SEVERAL.findall(text) for n in (one, *re.findall(r"\d+", more))]


def last_answers(db: sqlite3.Connection, session_id: str | None = None) -> dict[str, str]:
    """Per session, the last answer on record: all that is known of a phase that wrote no summary."""
    rows = db.execute("SELECT session_id, answer FROM qa WHERE coalesce(answer, '') != '' AND (? IS NULL OR session_id = ?)"
                      " ORDER BY n", (session_id, session_id))
    return {row["session_id"]: MARKS.sub("", row["answer"]) for row in rows}


def trial_name(run: str | None, step: str | None, folder: str | None, project: str | None) -> str | None:
    """A trial by its run and step; while the log has none, by the code of the folder it ran in."""
    if run:
        return short(" · ".join(p for p in (run, step) if p), FIRST)
    code = folder or next(iter(FOLDER.findall(project or "")), None)
    return f"Trial {code}" if code else None


def last_reading(db: sqlite3.Connection) -> str | None:
    found = db.execute("SELECT value FROM meta WHERE key = 'last_collect'").fetchone()
    return found[0] if found else None


def rows_of(db: sqlite3.Connection, now: datetime, collected: str | None) -> list[dict]:
    """Every phase, chat and bench trial, newest first. A helper is inside the session that started it."""
    helpers: dict[str, list[int]] = defaultdict(lambda: [0, 0])
    for parent, tokens in db.execute(f"SELECT parent_id, {TOKENS} FROM sessions WHERE {KIND} = 'subagent'"):
        helpers[parent][0] += 1
        helpers[parent][1] += tokens
    own = {row["session_id"]: row for row in db.execute(
        f"SELECT session_id, kind, project, started, ended, model, context_peak, tool_calls, cost_usd, {TOKENS} AS tokens"
        f" FROM sessions WHERE {KIND} != 'subagent'")}
    began = db.execute("SELECT min(started) FROM phases").fetchone()[0]
    became = night.needs_you(db, parse(began))[1] if began else {}

    def figures(session_id: str | None) -> dict:
        row = own.get(session_id)
        if row is None:
            return {"peak": None, "tokens": None, "tools": None, "cost_usd": None, "helpers": 0}
        number, more = helpers.get(session_id, (0, 0))
        return {"peak": row["context_peak"], "tokens": row["tokens"] + more, "tools": row["tool_calls"],
                "cost_usd": row["cost_usd"], "helpers": number}

    pauses = night.pauses_of(db)[1]
    out, seen, answers = [], set(), last_answers(db)
    for row, told in (night.phases_of(db, parse(began), now + timedelta(days=1)) if began else []):
        seen.add(row["session_id"])
        real = own.get(row["session_id"])
        out.append({
            "id": row["run_id"], "kind": "phase", "start": row["started"],
            "end": row["ended"] or (real["ended"] if real else None),
            "paused": paused(pauses, row["started"], row["ended"] or (real["ended"] if real else None)),
            "model": model_of(real["model"])[0] if real and real["model"] else row["model"],
            "story": told["story"], "step": told["step"], "work": told["work"], "result": told["result"],
            "finished": told["finished"], "to_opus": told["to_opus"], "shared": None, "asks": became.get(row["run_id"]), "text": short(told["note"] or FILED.sub("", answers.get(row["session_id"], "")), NOTE),
            **figures(row["session_id"])})
    first = dict(db.execute("SELECT session_id, question FROM qa WHERE asked_by = 'owner' ORDER BY n DESC").fetchall())
    trial = {row["session_id"]: row for row in db.execute("SELECT session_id, folder, run, step FROM bench")}
    for ident, row in own.items():
        if ident in seen or not row["started"]:
            continue
        bench = trial.get(ident)
        tasks = started_for(first.get(ident)) if row["kind"] == "manual" else []
        out.append({
            "id": ident, "kind": row["kind"], "start": row["started"], "end": row["ended"], "paused": 0, "model": model_of(row["model"])[0],
            "story": tasks[0] if len(tasks) == 1 else None, "shared": tasks if len(tasks) > 1 else None,       # of several, whose is not known
            "step": "beside the autopilot" if len(tasks) == 1 else None, "work": "outside" if len(tasks) == 1 else None, "finished": False, "to_opus": False, "asks": None,
            "result": "running" if still_open(row["cost_usd"], row["ended"], collected) else None,
            "text": trial_name(*(bench[k] if bench else None for k in ("run", "step", "folder")), row["project"]) if row["kind"] == "bench"
            else opening(first.get(ident)), **figures(ident)})
    return sorted(out, key=lambda s: (s["start"], s["id"]), reverse=True)


def paused(pauses: list[dict], start: str | None, end: str | None) -> int:
    """Of a phase's time, the minutes it only waited for the usage limit. A chat's own waits are in no log."""
    return night.paused_in(pauses, parse(start), parse(end)) if start and end else 0


def read_list(path: Path, now: datetime) -> tuple[str | None, list[dict]]:
    with contextlib.closing(night.connect(path)) as db:
        db.execute("BEGIN")                  # one moment of the log
        collected = last_reading(db)
        return collected, rows_of(db, now, collected)


AT_ONCE = 60          # so many of the newest are sent with their words at first; the list shows 14 rows, and the sessions of one task are one of them


def named_by_words(row: dict) -> bool:
    """A chat, or a phase whose task is not recorded: its row in the list has no other name than its words. They can lie past the first 60 and still be in sight."""
    return not row["story"] and row["kind"] != "bench"



def list_data(path: Path = night.DB, seen: str | None = None, now: datetime | None = None, first: bool = False) -> dict:
    """Every session. `seen` is the reading the page already has: when the log is no newer, only that is said. `first`: the older ones without their words."""
    now = now or datetime.now(timezone.utc)
    collected, rows = night.kept(path, "sessions " + night.night_of(now), lambda: read_list(path, now))
    head = {"now": stamp(now), "collected_at": collected, "tonight": night.night_of(now), "budget": BUDGET}
    return {**head, "same": True} if seen and seen == collected else {**head, **({"brief": True, "sessions": [*rows[:AT_ONCE], *(r if named_by_words(r) else {**r, "text": r["text"] and night.LATER} for r in rows[AT_ONCE:])]} if first and len(rows) > AT_ONCE else {"sessions": rows})}


# ---------- one session ----------

def came_in(calls: list[tuple], tools: dict[int, list[sqlite3.Row]]) -> tuple[list[dict[str, float]], list[dict], dict[str, float], list]:
    """What came into the context before each call, by group; where it was cut back; what each tool call brought; and
    the biggest of these before each call.

    The size before each call is measured. What came between two calls is split by a rule: first the
    model's own writing (its measured output), and the rest to the answers of the tools it called there,
    by their length; with no tool there, it is a message. `calls` are (n, ts, context, output), and may hold more.
    """
    brought: dict[str, float] = {}         # per tool call, the tokens its answer added
    adds: list[dict[str, float]] = [{} for _ in calls]
    cuts, best = [], [None] * len(calls)
    for i, (before, after) in enumerate(zip(calls, calls[1:]), start=1):
        grew = after[2] - before[2]
        if grew < -CUT:
            cuts.append({"n": after[0], "at": after[1], "from": before[2], "to": after[2], "i": i})
            continue
        own = min(before[3] or 0, grew) if grew > 0 else grew      # a small loss: thinking that was dropped
        adds[i]["own"] = own
        rest, answers = grew - own, tools.get(before[0], [])
        if not rest:
            continue
        if not answers:
            adds[i]["message"] = rest
            continue
        length = sum(t["out_chars"] or 0 for t in answers)
        for t in answers:
            part = rest * ((t["out_chars"] or 0) / length if length else 1 / len(answers))
            brought[t["tool_use_id"]] = part
            key = group_of(t["name"])
            adds[i][key] = adds[i].get(key, 0) + part
            if best[i] is None or part > best[i][1]:
                best[i] = (t, part)
    return adds, cuts, brought, best


def growth(calls: list[tuple], tools: dict[int, list[sqlite3.Row]]) -> dict:
    """How the context grew, call by call, and what filled it up to its highest point."""
    if not calls:
        return {"bars": [], "filled": [], "cuts": [], "brought": {}}
    adds, cuts, brought, best = came_in(calls, tools)
    peak = max(range(len(calls)), key=lambda i: calls[i][2])
    start = max((c["i"] for c in cuts if c["i"] <= peak), default=0)
    filled: dict[str, float] = {"kept" if start else "start": calls[start][2]}
    for i in range(start + 1, peak + 1):
        for key, tokens in adds[i].items():
            filled[key] = filled.get(key, 0) + tokens

    bars, size = [], max(1, -(-len(calls) // BARS))
    for a in range(0, len(calls), size):
        part = range(a, min(a + size, len(calls)))
        top = max(part, key=lambda i: calls[i][2])
        most = max((best[i] for i in part if best[i]), key=lambda b: b[1], default=None)
        came: dict[str, float] = defaultdict(float)
        for i in part:
            for key, tokens in adds[i].items():
                came[key] += tokens
        lead = max(came, key=came.get, default=None)
        bars.append({"n": calls[a][0], "last": calls[part[-1]][0], "at": calls[top][1], "size": calls[top][2],
                     # what came in with these calls, and the group that brought the most of it
                     "added": round(sum(came.values())), "cut": any(c["i"] in part for c in cuts),
                     "lead": {"key": lead, "tokens": round(came[lead])} if lead and came[lead] >= 1 else None,
                     "top": {"tool": tool_name(most[0]["name"]), "what": short(most[0]["note"] or most[0]["target"], 90),
                             "tokens": round(most[1])} if most else None})
    return {
        "bars": bars, "brought": brought,
        "filled": sorted(({"key": k, "tokens": round(v)} for k, v in filled.items() if round(v)),
                         key=lambda f: -f["tokens"]),
        "cuts": [{k: c[k] for k in ("n", "at", "from", "to")} for c in cuts],
    }


def tools_of(rows: list[sqlite3.Row], brought: dict[str, float]) -> tuple[list[dict], list[dict]]:
    """Per tool: how often, how many failed, how long it took, what it brought in. And the calls worth reading:
    the biggest of each tool, and the ones that failed."""
    by_tool: dict[str, list[sqlite3.Row]] = defaultdict(list)
    for row in rows:
        by_tool[row["name"]].append(row)
    tools = [{"tool": tool_name(name), "calls": len(mine), "failed": sum(bool(r["error"]) for r in mine),
              "seconds": round(sum(r["seconds"] or 0 for r in mine)), "longest": round(max(r["seconds"] or 0 for r in mine)),
              "tokens": round(sum(brought.get(r["tool_use_id"], 0) for r in mine))} for name, mine in by_tool.items()]
    keep = {r["tool_use_id"]: r for mine in by_tool.values()
            for r in sorted(mine, key=lambda r: -brought.get(r["tool_use_id"], 0))[:STEPS]}
    keep.update({r["tool_use_id"]: r for r in [r for r in rows if r["error"]][:FAILURES]})
    steps = [{"tool": tool_name(r["name"]), "n": r["call_n"], "at": r["ts"], "note": short(r["note"], 160),
              "target": short(r["target"], 300), "seconds": r["seconds"], "failed": bool(r["error"]),
              "tokens": round(brought.get(ident, 0))} for ident, r in keep.items()]
    return (sorted(tools, key=lambda t: (-t["tokens"], -t["calls"], t["tool"])),
            sorted(steps, key=lambda s: (-s["tokens"], s["n"])))


def questions_of(rows: list[sqlite3.Row], calls: list[tuple]) -> list[dict]:
    """What the session was asked, with the answer and by how much its context grew over it."""
    whole = sum(row["calls"] or 0 for row in rows) == len(calls)      # else a call cannot be given to its question
    out, at = [], 0
    for row in rows:
        mine = calls[at:at + (row["calls"] or 0)] if whole else []
        at += row["calls"] or 0
        before = calls[at - len(mine) - 1][2] if mine and at > len(mine) else mine[0][2] if mine else None
        question, cut_q = capped(row["question"], QUESTION)
        answer, cut_a = capped(row["answer"], ANSWER)
        out.append({"by": row["asked_by"], "at": row["asked_at"], "question": question, "question_cut": cut_q,
                    "answer": answer, "answer_cut": cut_a, "calls": row["calls"],
                    "grew": mine[-1][2] - before if mine else None})
    return out


def helpers_of(db: sqlite3.Connection, session_id: str) -> list[dict]:
    """The sessions it started, each with the words it was started with."""
    asked = db.execute("SELECT ts, note, target FROM tools WHERE session_id = ? AND name IN ('Agent', 'Task') ORDER BY ts",
                       (session_id,)).fetchall()
    out = []
    for row in db.execute(f"SELECT session_id, started, ended, model, context_peak, tool_calls, {TOKENS} AS tokens"
                          " FROM sessions WHERE parent_id = ? ORDER BY started", (session_id,)):
        # the call is written when it is made, or when a helper that was waited for came back
        near = [a for a in asked if row["started"] and abs((parse(a["ts"]) - parse(row["started"])).total_seconds()) <= 60]
        told = min(near, key=lambda a: abs((parse(a["ts"]) - parse(row["started"])).total_seconds()), default=None)
        if told is not None:
            asked.remove(told)
        out.append({"id": row["session_id"], "start": row["started"], "end": row["ended"], "model": model_of(row["model"])[0],
                    "what": short(told["note"] or told["target"], 120) if told else None, "peak": row["context_peak"],
                    "tokens": row["tokens"], "tools": row["tool_calls"]})
    return out


def one_data(path: Path, ident: str, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    with contextlib.closing(night.connect(path)) as db:
        db.execute("BEGIN")
        collected = last_reading(db)
        phase = db.execute("SELECT * FROM phases WHERE run_id = ? OR session_id = ?", (ident, ident)).fetchone()
        row = db.execute(f"SELECT *, {KIND} AS is_a FROM sessions WHERE session_id = ?",
                         (phase["session_id"] if phase else ident,)).fetchone()
        if not phase and not row:
            raise NotFound(ident)
        model, version = model_of(row["model"] if row else None)
        out = {
            "now": stamp(now), "collected_at": collected, "tonight": night.night_of(now), "budget": BUDGET,
            "id": phase["run_id"] if phase else ident, "kind": "phase" if phase else row["is_a"],
            "start": phase["started"] if phase else row["started"],
            "end": (phase["ended"] if phase else None) or (row["ended"] if row else None),
            "paused": 0, "model": model or (phase["model"] if phase else None), "version": version,
            "effort": (row["effort"] if row else None) or (phase["effort"] if phase else None),
            "account": (row["account"] if row else None) or (phase["account"] if phase else None),
            "has_session": row is not None, "story": None, "step": None, "work": None, "result": None, "finished": False,
            "asks": None, "done_items": [], "needs_items": [], "text": None, "parent": None,
            "last_answer": None, "last_answer_cut": 0,
        }
        if phase:
            began = parse(phase["started"])
            told = next(t for r, t in night.phases_of(db, began, began + timedelta(seconds=1)) if r["run_id"] == phase["run_id"])
            out.update({k: told[k] for k in ("story", "step", "work", "result", "finished", "done_items", "to_opus")})
            out["paused"] = paused(night.pauses_of(db, began - timedelta(hours=24), parse(out["end"]) if out["end"] else now)[1], out["start"], out["end"])
            out["asks"] = night.needs_you(db, began)[1].get(phase["run_id"])
            out["needs_items"] = asked_by_it(db, phase["run_id"]) if out["asks"] or out["result"] == "you" else []
            if row and not out["done_items"]:
                out["last_answer"], out["last_answer_cut"] = capped(last_answers(db, row["session_id"]).get(row["session_id"]), ANSWER)
        elif still_open(row["cost_usd"], row["ended"], collected) and row["is_a"] != "subagent":
            out["result"] = "running"
        if not row:
            return out

        calls = [tuple(r) for r in db.execute(
            f"SELECT n, ts, {CONTEXT}, output FROM calls WHERE session_id = ? ORDER BY ts, n", (row["session_id"],))]
        tool_rows = db.execute("SELECT * FROM tools WHERE session_id = ? ORDER BY ts, call_n", (row["session_id"],)).fetchall()
        at_call: dict[int, list[sqlite3.Row]] = defaultdict(list)
        for t in tool_rows:
            at_call[t["call_n"]].append(t)
        grew = growth(calls, at_call)
        tools, steps = tools_of(tool_rows, grew.pop("brought"))
        asked = db.execute("SELECT * FROM qa WHERE session_id = ? ORDER BY n", (row["session_id"],)).fetchall()
        helpers = helpers_of(db, row["session_id"])
        mine = {"new": row["input"] or 0, "written": (row["cache_write_5m"] or 0) + (row["cache_write_1h"] or 0),
                "again": row["cache_read"] or 0, "output": row["output"] or 0}
        out.update({
            "calls": len(calls), "first": row["context_first"], "peak": row["context_peak"], "tools": row["tool_calls"],
            "failed": row["tool_errors"], "cost_usd": row["cost_usd"], "own_tokens": mine,
            "tokens": sum(mine.values()) + sum(h["tokens"] for h in helpers),
            **grew, "by_tool": tools, "steps": steps, "questions": questions_of(asked, calls), "helpers": helpers,
        })
        if row["is_a"] == "bench":
            trial = db.execute("SELECT run, step, folder FROM bench WHERE session_id = ?", (row["session_id"],)).fetchone()
            out["text"] = trial_name(*(trial or (None, None, None)), row["project"])
        elif row["is_a"] == "subagent" and row["parent_id"]:
            run = db.execute("SELECT run_id FROM phases WHERE session_id = ?", (row["parent_id"],)).fetchone()
            out["parent"] = run["run_id"] if run else row["parent_id"]
            out["text"] = next((h["what"] for h in helpers_of(db, row["parent_id"]) if h["id"] == ident), None)
        elif row["is_a"] == "manual":
            out["text"] = opening(next((q["question"] for q in asked if q["asked_by"] == "owner"), None))
        return out


def asked_by_it(db: sqlite3.Connection, run: str) -> list[str]:
    for row in reversed([r for r in night.summaries_of(db) if r["run_id"] == run]):
        items = night.bullets(night.section(row["body"], "Needs you") or "")
        if not night.is_manual(row["title"]) and not night.is_nothing(items):
            return items
    return []


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Every session of the harness, or one in full, as JSON (read-only).")
    ap.add_argument("--id", help="one session: a phase's run, or a session id")
    ap.add_argument("--db", type=Path, default=night.DB)
    args = ap.parse_args(argv)
    try:
        data = one_data(args.db, args.id) if args.id else list_data(args.db)
    except NotFound:
        print("sessions: no such session", file=sys.stderr)
        return 1
    except (sqlite3.Error, ValueError) as exc:
        print(f"sessions: {exc}", file=sys.stderr)
        return 1
    json.dump(data, sys.stdout, ensure_ascii=False, indent=1)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
