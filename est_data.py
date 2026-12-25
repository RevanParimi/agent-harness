#!/usr/bin/env python3
"""The estimator's data (HARNESS-8): one row per task and one per job in it, from the harness log.

    python3 -B est_data.py --config <config.json> [--log harness.db] [--out estimator.db]

Reads harness.db read only, the planning state (and its git history, for the size given before the work),
the run folders of the lanes that are not runner phases, and the runner's log (usage limits). Writes the
est_* tables of estimator.db, all of them again each time; other tables there are left alone.
docs/ESTIMATOR.md says how each column is worked out and what the log cannot tell. Calls no model."""
import argparse
import glob
import gzip
import hashlib
import json
import os
import re
import sqlite3
import subprocess
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import token_report as T

# fresh input, cache write 5 min, cache write 1 h, cache read, output: the price weights of one work unit
WEIGHTS = (1, 1.25, 2, 0.05, 5)
COUNTS = ("fresh_input", "cache_write_5m", "cache_write_1h", "cache_read", "output")
WAITS = ("limit", "lock", "owner", "idle")          # in this order where two cover the same second
JOBS = ("start", "plan", "build", "check", "fix", "review", "shared")
FILE_TOOLS = ("Read", "Write", "Edit", "Glob", "Grep", "NotebookEdit")
FILE_TOOL_MAX = 30          # seconds; a file tool that takes longer sat at a permission prompt
COMMAND_MAX = 660           # a foreground command cannot run longer than its 10 minute timeout
MODEL_BASE, MODEL_RATE = 120, 20    # a reply takes at most this many seconds, plus its output tokens / rate
MARK_SLACK = 120            # a usage-limit line may be written this long before or after the gap it explains
OWNER_WAIT_MAX = 3600       # an owner's message later than this after a finished turn: the session was left open

# waiting for a suite or a lock that is not the session's own
LOCK = re.compile(r"grep[^;|&]*(pytest|guarded_suit|suit\[e\]|playwright)|\[p\]ytest|\[g\]uarded|guard_plugin|\bflock\b|\.lock\b|"
                  r"\b(no|other|another)\b[^.;]{0,30}\bsuite|\bbox to be free|\bfree box|\bfor the lock", re.I)
OTHERS = r"has-session"     # waiting on another session; a box can add its own words (config: "watches_others")
LOOP = re.compile(r"\b(until|while)\b.*\bsleep\b|(^|[;&|]\s*)sleep\s+\d|\bflock\s+-w\b|\bwait[\w-]*\.sh\b|"
                  r"end=\$\(\(\s*\$\(date \+%s\)")
WAIT_NOTE = re.compile(r"^\s*(wait|watch|poll|sleep|hold|pause|check back)", re.I)
LOOP_FIRST = re.compile(r"^\s*(cd\s+\S+\s*(;|&&)\s*)?((until|while)\b.*\bsleep\b|sleep\s+\d)")
SERVER = re.compile(r"http\.server|\bserver\.py\b|\buvicorn\b|--serve\b|chrom(e|ium)\b.*--remote-debugging")
CHECK = re.compile(r"\b(check|checker|review|verif|audit)", re.I)
SUMS = (*COUNTS, "units", "calls")
TIMES = ("working_s", "model_s", "tool_s", "wait_limit_s", "wait_lock_s", "wait_owner_s", "wait_idle_s", "waiting_s",
         "left_open_s")
# the columns of each table, so that a table with no row is made all the same
TABLES = {
    "est_stories": (("task", "track", *SUMS, "sessions", "model", "effort", "first_at", "last_at", *TIMES, "between_s",
                     "sum_job_working_s", "card", "risk", "finished", "points", "points_now", "points_before_start"),
                    "task"),
    "est_jobs": (("task", "job", *SUMS, "sessions", "model", "effort", "first_at", "last_at", *TIMES), "task, job"),
    "est_job_models": (("task", "job", "model", "effort", *SUMS), "task, job, model, effort"),
    "est_sessions": (("session_id", "parent_id", "task", "track", "model", "effort", "first_at", "last_at", *SUMS,
                      *TIMES), "session_id"),
    "est_meta": (("key", "value"), "key"),
}
REVIEW = re.compile(r"((second|third|final) )?((fresh|hard) )?review\b", re.I)
NOTIFIED = re.compile(r"<tool-use-id>([\w-]+)</tool-use-id>")
PATH = r"[^\s'\"<>|;&()]+\.(?:py|js|mjs|cjs|ts|tsx|sh|html|css|yaml|yml|toml|json|sql|md)\b"
WRITTEN = [re.compile(p) for p in (
    rf"\b(?:cat|tee)\s+(?:-a\s+)?>{{1,2}}\s*['\"]?({PATH})", rf">{{1,2}}\s*['\"]?({PATH})['\"]?\s*<<",
    rf"\btee\s+(?:-a\s+)?['\"]?({PATH})", rf"\bsed\s+-i[^|;&]*?\s['\"]?({PATH})",
    rf"\bp(?:ath)?\s*=\s*(?:Path\()?['\"]({PATH})['\"]", rf"open\(\s*['\"]({PATH})['\"]\s*,\s*['\"][wa]",
    rf"Path\(\s*['\"]({PATH})['\"]\s*\)\.write_")]
# records of the work, not the work itself; and scratch files
RECORDS = re.compile(r"STATE[\w.-]*\.json|SESSION_LOG|HANDOFF|BACKLOG|STEPS\.md|TASKS\.md|(^|/)LOG\.md|INBOX|"
                     r"MEMORY|/memory/|(^|/)notes/|scratchpad|^/tmp/|^\$|docs/planning/")


def units(counts):
    """Work units of one call or a sum of calls: (fresh, write 5 min, write 1 h, read, output) tokens."""
    return sum((c or 0) * w for c, w in zip(counts, WEIGHTS)) / 1e6


def seconds_of(ts):
    return datetime.fromisoformat(ts.replace("Z", "+00:00")).timestamp()


def stamp(seconds):
    return datetime.fromtimestamp(seconds, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def union(spans):
    out = []
    for a, b in sorted(s for s in spans if s[1] > s[0]):
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], b))
        else:
            out.append((a, b))
    return out


def subtract(spans, takes):
    out, takes = [], union(takes)
    for a, b in union(spans):
        for x, y in takes:
            if y <= a or x >= b:
                continue
            if x > a:
                out.append((a, x))
            a = max(a, y)
            if a >= b:
                break
        if a < b:
            out.append((a, b))
    return out


def length(spans):
    return sum(b - a for a, b in spans)


def is_edit(name, target):
    """Whether a tool call wrote a deliverable: code, a design or a test; not a planning record."""
    target = target or ""
    if name in ("Edit", "Write", "NotebookEdit"):
        return not RECORDS.search(target)
    if name != "Bash":
        return False
    if re.search(r"\bgit apply\b|\bapply_patch\b", target):
        return True
    return any(not RECORDS.search(found) for pattern in WRITTEN for found in pattern.findall(target))


def waiting(name, target, note, others=OTHERS):
    """'lock' (a suite or lock not its own) or 'idle' (another session) for a command that only waits on
    someone else, else None: a session that sleeps while its own run works has a tool at work."""
    if name not in ("Bash", "Monitor"):
        return None
    target, note = target or "", note or ""
    # the description is trusted when there is one: a command that waits its turn and then runs is work
    if not (name == "Monitor" or WAIT_NOTE.search(note) or LOOP_FIRST.search(target)
            or (not note and LOOP.search(target))):
        return None
    text = f"{target} {note}"
    return "lock" if LOCK.search(text) else "idle" if re.search(others, text) else None


def timeline(calls, tools, prompts, marks, closed=None, ended=None, others=OTHERS):
    """One session's time as (from, to, class, call number): class is 'model' or 'tool' (working), or one
    of WAITS, or 'open' (the session was only left open: no one's working or waiting time). Everything between
    the first and the last thing the session did is in one of them. closed: when the runner ended the phase.
    calls: {n, ts, output}; tools: {id, call_n, ts, name, target, note, seconds};
    prompts: {asked_at, by, question, answered_at}; marks: when a usage limit was noted;
    ended: {tool use id: when its background run ended}."""
    calls = sorted(calls, key=lambda c: c["n"])
    busy, waits, by_id = [], [], {t["id"]: t for t in tools}
    last_use = {}
    for t in tools:
        last_use[t["call_n"]] = max(last_use.get(t["call_n"], 0), t["ts"])
    for p in prompts:                    # the last text of a turn ends the last call before it
        if p["answered_at"] is None:
            continue
        before = [c for c in calls if c["ts"] <= p["answered_at"]]
        # only a text of that same reply: a later one (a usage-limit message) is not part of the call
        if before and p["answered_at"] - before[-1]["ts"] <= MODEL_BASE + (before[-1].get("output") or 0) / MODEL_RATE:
            last_use[before[-1]["n"]] = max(last_use.get(before[-1]["n"], 0), p["answered_at"])
    finished = dict(ended or {})         # {tool use id: when its background run ended}
    for p in prompts:
        found = NOTIFIED.search(p["question"] or "")
        if found:
            finished.setdefault(found.group(1), p["asked_at"])
    ends = sorted((t["ts"] + (t["seconds"] or 0), t["call_n"]) for t in tools)
    asked = sorted(p["asked_at"] for p in prompts)
    replied, previous = {}, None
    for c in calls:
        use = max(c["ts"], last_use.get(c["n"], 0))
        ready = [e for e, n in ends if n < c["n"] and e <= c["ts"]] + [a for a in asked if a <= c["ts"]]
        if previous is not None:
            ready.append(min(previous, c["ts"]))
        start = max(ready, default=c["ts"])
        start = max(start, use - (MODEL_BASE + (c.get("output") or 0) / MODEL_RATE))
        busy.append((start, use, "model", c["n"]))
        replied[c["n"]] = previous = use
    for t in tools:
        a, took, n = t["ts"], t["seconds"] or 0, t["call_n"]
        b = a + took
        wait = waiting(t["name"], t["target"], t["note"], others)
        if t["name"] in ("Agent", "SendMessage"):
            continue                     # a subagent's time is its own session's
        if t["name"] == "AskUserQuestion":
            waits.append((a, b, "owner", n))
        elif wait:
            waits.append((a, b, wait, n))
        elif t["name"] in FILE_TOOLS and took > FILE_TOOL_MAX:
            busy.append((a, a + 1, "tool", n))
            waits.append((a + 1, b, "owner", n))
        elif took > COMMAND_MAX and not finished.get(t["id"], 0) > b:      # a later notice: it ran all along
            busy.append((a, a + COMMAND_MAX, "tool", n))
            waits.append((a + COMMAND_MAX, b, "idle", n))
        else:
            busy.append((a, b, "tool", n))
    for ident, over in sorted(finished.items()):     # a background command, from its start to its notice
        t = by_id.get(ident)
        if not t or t["name"] not in ("Bash", "Monitor"):    # a notice later than the call's end: it ran on
            continue
        if SERVER.search(t["target"]):
            continue
        a = t["ts"] + (t["seconds"] or 0)
        wait = waiting(t["name"], t["target"], t["note"], others)
        (waits if wait else busy).append((a, over, wait or "tool", t["call_n"]))
    points = [x for a, b, *_ in busy + waits for x in (a, b)] + asked + [c["ts"] for c in calls]
    if not points:
        return []
    span = [(min(points), max(points))]
    out = [s for s in busy if s[1] > s[0]]
    taken = union((a, b) for a, b, *_ in busy)
    for cls in ("lock", "owner", "idle"):
        for a, b, c, n in waits:
            if c == cls:
                for x, y in subtract([(a, b)], taken):
                    out.append((x, y, cls, n))
        taken = union(taken + [(a, b) for a, b, c, _ in waits if c == cls])
    for a, b in subtract(span, taken):
        cut = [a] + [x for x in asked if a < x < b] + [b]
        for x, y in zip(cut, cut[1:]):
            n = max((n for n, at in replied.items() if at <= x + 1), default=calls[0]["n"] if calls else 1)
            owner = any(p["by"] == "owner" and y - 1 <= p["asked_at"] <= y + 1 for p in prompts)
            if closed is not None and x >= closed - MARK_SLACK:
                cls = "open"
            elif any(x - MARK_SLACK <= m <= y + MARK_SLACK for m in marks):
                cls = "limit"
            elif owner:
                cls = "open" if y - x > OWNER_WAIT_MAX else "owner"
            else:
                cls = "idle"
            out.append((x, y, cls, n))
    # a usage limit inside a wait that was already named is the limit all the same
    return [(a, b, "limit" if c in ("owner", "idle", "lock") and b - a > MARK_SLACK
             and any(a <= m <= b for m in marks) else c, n) for a, b, c, n in out]


# --- reading ------------------------------------------------------------------------------------

def read_log(path):
    db = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    try:
        sessions = {r[0]: dict(zip(("parent", "kind", "started", "model", "effort"), r[1:])) for r in db.execute(
            "SELECT session_id, parent_id, kind, started, model, effort FROM sessions")}
        calls, tools, qa = defaultdict(list), defaultdict(list), defaultdict(list)
        for sid, n, ts, model, *counts in db.execute(
                "SELECT session_id, n, ts, model, input, cache_write_5m, cache_write_1h, cache_read, output "
                "FROM calls ORDER BY session_id, n"):
            if ts:
                calls[sid].append({"n": n, "ts": seconds_of(ts), "model": model,
                                   "counts": tuple(c or 0 for c in counts), "output": counts[4] or 0})
        for sid, ident, n, ts, name, target, note, took in db.execute(
                "SELECT session_id, tool_use_id, call_n, ts, name, target, note, seconds FROM tools ORDER BY ts"):
            if ts:
                tools[sid].append({"id": ident, "call_n": n, "ts": seconds_of(ts), "name": name,
                                   "target": target or "", "note": note or "", "seconds": took})
        for sid, asked, by, question, answered, answer in db.execute(
                "SELECT session_id, asked_at, asked_by, question, answered_at, answer FROM qa ORDER BY session_id, n"):
            if asked:
                qa[sid].append({"asked_at": seconds_of(asked), "by": by, "question": question or "",
                                "answered_at": seconds_of(answered) if answered else None, "answer": answer or ""})
        phases = db.execute("SELECT run_id, session_id, kind FROM phases").fetchall()
        closed = {sid: seconds_of(ended) for sid, ended in
                  db.execute("SELECT session_id, ended FROM phases WHERE session_id IS NOT NULL AND ended IS NOT NULL")}
        collected = next((v for v, in db.execute("SELECT value FROM meta WHERE key='last_collect'")), "never")
    finally:
        db.close()
    return {"sessions": sessions, "calls": calls, "tools": tools, "qa": qa, "phases": phases,
            "collected": collected, "closed": closed}


def notice_of(row):
    """The background notice a transcript line is, or ''. A tool that only printed one is not one."""
    if row.get("type") == "queue-operation":
        said = row.get("content")
    elif row.get("type") == "user":
        said = (row.get("message") or {}).get("content")
    elif row.get("type") == "attachment":
        said = (row.get("attachment") or {}).get("prompt")
    else:
        return ""
    if isinstance(said, list):
        said = "".join(b.get("text", "") for b in said if isinstance(b, dict) and b.get("type") == "text")
    return said if isinstance(said, str) and said.lstrip().startswith("<task-notification>") else ""


def transcript_notices(path):
    """{tool use id: when its background run ended} of one transcript (or its .gz copy)."""
    found = {}
    opened = gzip.open if str(path).endswith(".gz") else open
    with opened(path, "rb") as fh:
        for line in fh:
            if b"<task-notification>" not in line:
                continue
            try:
                row = json.loads(line)
                said, when = notice_of(row), row.get("timestamp")
            except (ValueError, AttributeError):
                continue
            tool = NOTIFIED.search(said)
            if tool and when:
                at = seconds_of(when)
                found[tool.group(1)] = min(at, found.get(tool.group(1), at))
    return found


def transcripts(log_path):
    """[(path, session id)] of the transcripts the log was read from."""
    db = sqlite3.connect(f"file:{log_path}?mode=ro", uri=True)
    try:
        sources = [p for p, in db.execute("SELECT path FROM sources WHERE path LIKE '%.jsonl'")]
    finally:
        db.close()
    out = []
    for source in sources:
        path = Path(source)
        sid = f"{path.parts[path.parts.index('subagents') - 1]}.{path.stem}" if "subagents" in path.parts else path.stem
        out.append((path, sid))
    return out


def agent_calls(log_path, out):
    """{subagent session: the id of the tool call that started it}, from the client's note beside its
    transcript. Kept in est_agents: a transcript and its note can be deleted."""
    out.execute("CREATE TABLE IF NOT EXISTS est_agents(session_id TEXT PRIMARY KEY, tool_use_id TEXT)")
    for path, sid in transcripts(log_path):
        if "subagents" not in path.parts:
            continue
        try:
            tool = json.loads(path.with_suffix(".meta.json").read_text())["toolUseId"]
        except (OSError, ValueError, KeyError, TypeError):
            continue
        out.execute("INSERT OR REPLACE INTO est_agents VALUES (?,?)", (sid, tool))
    return dict(out.execute("SELECT * FROM est_agents"))


def notices(log_path, raw, out):
    """{session: {tool use id: ended}}. The log keeps only the notices that arrived as prompts, so the
    transcripts it was read from are read for the rest; kept in est_background, a file is read again only
    when it changed. A transcript that is gone is read from the log's raw copy."""
    out.execute("CREATE TABLE IF NOT EXISTS est_background_read(path TEXT PRIMARY KEY, size INTEGER, mtime REAL)")
    out.execute("CREATE TABLE IF NOT EXISTS est_background(session_id TEXT, tool_use_id TEXT, ended REAL, "
                "PRIMARY KEY(session_id, tool_use_id))")
    held = {p: (size, mtime) for p, size, mtime in out.execute("SELECT * FROM est_background_read")}
    for path, sid in transcripts(log_path):
        if not path.is_file():
            copies = glob.glob(os.path.join(raw, "*", f"{sid}.jsonl.gz")) if raw else []
            if not copies:
                continue
            path = Path(copies[0])
        stat = path.stat()
        if held.get(str(path)) == (stat.st_size, stat.st_mtime):
            continue
        out.executemany("INSERT OR REPLACE INTO est_background VALUES (?,?,?)",
                        [(sid, tool, at) for tool, at in transcript_notices(path).items()])
        out.execute("INSERT OR REPLACE INTO est_background_read VALUES (?,?,?)",
                    (str(path), stat.st_size, stat.st_mtime))
    ended = defaultdict(dict)
    for sid, tool, at in out.execute("SELECT * FROM est_background"):
        ended[sid][tool] = at
    return ended


def from_log_line(text):
    """'2030-01-01 15:42 IST  ...' as seconds."""
    ist = timezone(timedelta(hours=5, minutes=30))
    return datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=ist).timestamp()


def lines(path):
    try:
        return Path(path).read_text(errors="replace").splitlines()
    except OSError:
        return []


def list_rows(path):
    """{task: status} of a lane's markdown table: the first cell is the task, the last its status."""
    out = {}
    for line in lines(path):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("|") and len(cells) > 2 and re.fullmatch(r"[A-Z][A-Z0-9-]*\d[A-Z]?", cells[0]):
            out[cells[0]] = cells[-1]
    return out


def lane_sessions(lane, log):
    """({session: task}, {task: status}, {session: [limit marks]}) of one lane's run folder."""
    folder = Path(lane["dir"])
    listed = list_rows(folder / lane["list"])
    tasks, by_run = {}, {}
    ids = re.compile(r"(?<![\w-])(" + "|".join(sorted(map(re.escape, listed), key=len, reverse=True)) + r")(?![\w-])") \
        if listed else None
    for launcher in sorted(glob.glob(str(folder / "run" / "state" / "*.transcript")) +
                           glob.glob(str(folder / "state" / "*.transcript"))):
        run = launcher[:-len(".transcript")]
        named = "".join(lines(launcher)).strip()
        sid = Path(named).stem
        if not sid:
            continue
        by_run[os.path.basename(run)] = sid
        if lane.get("task"):
            tasks[sid] = lane["task"]
            continue
        task = None
        if lane.get("prompt_task"):
            found = re.search(lane["prompt_task"], "\n".join(lines(run + ".prompt")))
            task = found.group(1) if found else None
        if not task and ids:
            # the task its answers name first (the newest answer first), else the one its commands name most
            for answer in [q["answer"] for q in log["qa"].get(sid, [])][::-1]:
                found = ids.search(answer)
                if found:
                    task = found.group(1)
                    break
        if not task and ids:
            counted = defaultdict(int)
            for t in log["tools"].get(sid, []):
                for found in ids.findall(f"{t['target']} {t['note']}"):
                    counted[found] += 1
            task = max(counted, key=counted.get) if counted else None
        if task:
            tasks[sid] = task
    marks = defaultdict(list)
    for path in (folder / "run" / "run.log", folder / "run.log"):
        current = {}                       # session number: the session it is now
        for line in lines(path):
            found = re.match(r"(\S+ \d\d:\d\d) IST\s+session (\d+)(.*)", line)
            if not found:
                continue
            when, number, said = found.groups()
            if "started:" in said:
                current[number] = next((sid for run, sid in by_run.items()
                                        if re.search(rf"(?<![\w-]){re.escape(run)}(?![\w-])", said)), None)
            elif "usage limit" in said and current.get(number):
                marks[current[number]].append(from_log_line(when))
    return tasks, listed, marks


def runner_marks(path, phases):
    run_of = {run: sid for run, sid, _ in phases if sid}
    marks = defaultdict(list)
    for line in lines(path):
        found = re.match(r"(\S+ \d\d:\d\d) IST\s+hook: (\S+) stopped on 'rate_limit'", line)
        if found and found.group(2) in run_of:
            marks[run_of[found.group(2)]].append(from_log_line(found.group(1)))
    return marks


def git(repo, *args, data=None):
    return subprocess.run(["git", "-C", repo, *args], input=data, capture_output=True, check=True).stdout


def first_points(repo, path, out, ref="HEAD"):
    """{task: (points, when)}: the first points the state file's history on `ref` recorded for each task.
    What each commit recorded is kept, so that a refill reads only new commits; the answer is put together
    from the ref's history every time, so a history that was written again is followed. Reads git only."""
    out.execute("CREATE TABLE IF NOT EXISTS est_points_commits(commit_id TEXT PRIMARY KEY, map TEXT)")
    out.execute("CREATE TABLE IF NOT EXISTS est_points_maps(map TEXT PRIMARY KEY, points TEXT)")
    out.execute("DROP TABLE IF EXISTS est_points_read")          # the cache of the first version
    log = git(repo, "log", "--reverse", "--date-order", "--format=%H %cI", ref, "--", path).decode()
    history = [line.split(" ", 1) for line in log.split("\n") if line]
    held = dict(out.execute("SELECT commit_id, map FROM est_points_commits"))
    new = [commit for commit, _ in history if commit not in held]
    for i in range(0, len(new), 200):
        chunk = new[i:i + 200]
        blobs = git(repo, "cat-file", "--batch", data="".join(f"{c}:{path}\n" for c in chunk).encode())
        at = 0
        for commit in chunk:
            end = blobs.index(b"\n", at)
            head = blobs[at:end].split()
            at = end + 1
            found = {}
            if head[-1] != b"missing":
                size = int(head[-1])
                body, at = blobs[at:at + size], at + size + 1
                try:
                    found = {t["id"]: t["points"] for t in json.loads(body)["tasks"]
                             if isinstance(t, dict) and isinstance(t.get("points"), (int, float))}
                except (ValueError, KeyError, TypeError):
                    pass
            text = json.dumps(found, sort_keys=True)
            held[commit] = hashlib.sha1(text.encode()).hexdigest()
            out.execute("INSERT OR IGNORE INTO est_points_maps VALUES (?,?)", (held[commit], text))
            out.execute("INSERT INTO est_points_commits VALUES (?,?)", (commit, held[commit]))
    maps = {key: json.loads(text) for key, text in out.execute("SELECT * FROM est_points_maps")}
    first = {}
    for commit, when in history:
        seen_at = datetime.fromisoformat(when).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        for task, points in maps[held[commit]].items():
            first.setdefault(task, (points, seen_at))
    out.execute("DROP TABLE IF EXISTS est_points")
    out.execute("CREATE TABLE est_points(task TEXT PRIMARY KEY, points REAL, first_seen TEXT)")
    out.executemany("INSERT INTO est_points VALUES (?,?,?)", [(t, p, w) for t, (p, w) in first.items()])
    return first


def sizes_before(path):
    """{task: (size, when it was written or None)} of the sizes file."""
    out = {}
    for line in lines(path):
        cells = line.split("\t")
        if len(cells) >= 2 and not line.startswith("#"):
            try:
                size = float(cells[1])
            except ValueError:
                continue
            try:
                when = stamp(seconds_of(cells[2].strip()))
            except (IndexError, ValueError):
                when = None
            out[cells[0]] = (size, when)
    return out


# --- tasks and jobs -----------------------------------------------------------------------------

def group(config, log, log_path):
    """{task: {'track', 'sessions': [(main session, is review, header fields)]}} and the limit marks.
    Every session with calls is in exactly one task or one 'shared:...' row."""
    report = T.read_log(str(log_path))
    repo_tasks = state_tasks(config)
    stories, unnamed, triage, shared, _ = T.cost_stories(report, {k: (v[0], v[1]) for k, v in repo_tasks.items()}, None)
    tasks, placed, marks = {}, {}, defaultdict(list)
    lane_info, listed_status = {}, {}
    for lane in config.get("lanes", []):
        found, listed, lane_marks = lane_sessions(lane, log)
        for sid, when in lane_marks.items():
            marks[sid] += when
        listed_status.update({task: (status, lane) for task, status in listed.items()})
        for sid, task in found.items():
            lane_info[sid] = (task, lane["name"])
    for sid, when in runner_marks(config.get("runner_log", ""), log["phases"]).items():
        marks[sid] += when

    def add(task, track, sid, fields):
        if sid in placed or sid not in log["sessions"]:
            return
        placed[sid] = task
        tasks.setdefault(task, {"track": track, "sessions": []})["sessions"].append((sid, fields))

    named = config.get("named", {})                     # {session: task}: by hand, where the log names the wrong one
    run_of = {sid: run for run, sid, _ in log["phases"]}
    for sid, task in named.items():
        if log["sessions"].get(sid, {}).get("parent"):
            continue                                    # a subagent goes with its parent
        titles = report["titles"].get(run_of.get(sid), [])
        add(task, "runner" if sid in run_of else "by hand", sid, [f.strip() for f in titles[-1].split(" · ")] if titles else [])
    for row in stories:
        for phase in row["phases"]:
            own = any(T.TITLE.search(q["answer"]) for q in log["qa"].get(phase["sid"], []))
            if not own and row["story"] in listed_status:
                # its header came from SESSION_LOG by time and is a lane's: another session wrote it
                add("shared:no story", "shared", phase["sid"], [])
            else:
                add(row["story"], "runner", phase["sid"], phase["fields"])
    for sid, (task, track) in lane_info.items():
        add(task, track, sid, [])
        if placed.get(sid) == task:
            tasks[task]["track"] = track
    for name, phases in (("shared:no story", unnamed), ("shared:triage", triage), ("shared:watch or several", shared)):
        for phase in phases:
            add(name, "shared", phase["sid"], [])
    # by hand: a header naming one task that no phase and no lane worked, else shared. A chat about a task
    # that has its own sessions mostly reports on it, and would be counted as the task's work
    worked = {task for task, info in tasks.items()      # a hand session named above does not make its task one a phase worked
              if any(sid not in named or sid in run_of or sid in lane_info for sid, _ in info["sessions"])}
    for sid, s in log["sessions"].items():
        if s["parent"] or sid in placed:
            continue
        if s["kind"] == "bench":
            add("shared:bench", "shared", sid, [])
            continue
        story, fields = T.phase_title(report, None, sid)
        if story and story not in worked:
            add(story, "by hand", sid, fields)
        else:
            add("shared:manual chat", "shared", sid, [])
    return tasks, placed, marks, repo_tasks, listed_status


def state_tasks(config):
    """{task: (done, lane)} from the state file."""
    try:
        with open(os.path.join(config["state_repo"], config["state_file"])) as fh:
            tasks = json.load(fh)["tasks"]
    except (OSError, ValueError, KeyError):              # another session may be writing it: the last commit
        committed = git(config["state_repo"], "show", f"{config.get('state_ref', 'HEAD')}:{config['state_file']}")
        tasks = json.loads(committed)["tasks"]

    def lane(t):
        text = str(t.get("lane") or t.get("review_lane") or "").lower()
        return "decision" if text.startswith("decision") else "light" if text.startswith("light") else None

    return {t["id"]: (t.get("status") == "done", lane(t), t.get("points")) for t in tasks}


def after_end(sid, log):
    """When the owner first wrote to a phase the runner had ended; calls from then on are shared work."""
    closed = log["closed"].get(sid)
    if closed is None:
        return float("inf")
    return min((q["asked_at"] for q in log["qa"].get(sid, []) if q["by"] == "owner" and q["asked_at"] > closed),
               default=float("inf"))


def jobs_of(task, info, log, children, ended=None):
    """{(session, call number): job} for one task, the job of every call in every session."""
    sessions = sorted(info["sessions"], key=lambda x: log["sessions"][x[0]]["started"] or "")
    if task.startswith("shared:"):
        return {(x, c["n"]): "shared" for sid, _ in sessions for x in [sid, *children.get(sid, [])]
                for c in log["calls"].get(x, [])}
    reviews = {sid for sid, fields in sessions
               if re.fullmatch(r"[A-Z]+\d+V", task) or (len(fields) > 1 and REVIEW.match(fields[1]))}
    starts = {sid: (log["calls"].get(sid) or [{"ts": float("inf")}])[0]["ts"] for sid, _ in sessions}
    first_review = min((starts[s] for s in reviews), default=None)
    agents = {}                                  # subagent session: the Agent call that started it
    for sid, _ in sessions:
        spawns = {t["id"]: t for t in log["tools"].get(sid, []) if t["name"] == "Agent"}
        named = {c: spawns[i] for c in children.get(sid, []) if (i := log.get("agents", {}).get(c)) in spawns}
        agents.update(named)
        free = [t for t in spawns.values() if t not in named.values()]
        for child in sorted(set(children.get(sid, [])) - set(named),     # no note: the nearest call before it
                            key=lambda x: (log["sessions"][x]["started"] or "", x)):
            began = seconds_of(log["sessions"][child]["started"]) if log["sessions"][child]["started"] else 0
            near = [t for t in free if t["ts"] <= began + 2]
            if near:
                agents[child] = max(near, key=lambda t: t["ts"])
                free.remove(agents[child])
    checks = {c for c, t in agents.items() if t["target"] == "checker" or CHECK.search(f"{t['target']} {t['note']}")}
    reported = []                                # when each check's report came back
    for sid, _ in sessions:
        for child in children.get(sid, []):
            if child in checks and sid not in reviews:
                tool = agents[child]
                notice = [q["asked_at"] for q in log["qa"].get(sid, [])
                          if (m := NOTIFIED.search(q["question"])) and m.group(1) == tool["id"]]
                last = log["calls"].get(child)
                if (ended or {}).get(sid, {}).get(tool["id"]):
                    notice.append(ended[sid][tool["id"]])
                reported.append(min(notice) if notice else max(last[-1]["ts"] if last else 0,
                                                              tool["ts"] + (tool["seconds"] or 0)))
    # when a deliverable was edited: by a session of the task, or by a subagent it gave the work to
    edits, built = {}, {}                        # session: its calls that edited; subagent: when it first did
    for sid, _ in sessions:
        if sid in reviews:
            continue
        for x in [sid, *children.get(sid, [])]:
            if x in checks:
                continue
            edits[x] = {t["call_n"] for t in log["tools"].get(x, []) if is_edit(t["name"], t["target"])}
            first = min((c["ts"] for c in log["calls"].get(x, []) if c["n"] in edits[x]), default=None)
            if x != sid and first is not None:
                built[x] = first
    edited = sorted(c["ts"] for x, found in edits.items() for c in log["calls"].get(x, []) if c["n"] in found)
    first_edit = edited[0] if edited else float("inf")
    # a check that reported before the first edit checked a plan, and starts no fixing
    fix_from = next((e for e in edited if any(first_edit < r < e for r in reported)), float("inf"))

    def at_time(ts):
        return "fix" if ts >= fix_from else "build" if ts >= first_edit else "plan"

    out = {}
    for sid, _ in sessions:
        rework = first_review is not None and sid not in reviews and starts[sid] > first_review
        later = after_end(sid, log)
        for c in log["calls"].get(sid, []):
            if c["ts"] > later:
                job = "shared"
            elif c["n"] == 1:
                job = "start"
            else:
                job = "review" if sid in reviews else "fix" if rework else at_time(c["ts"])
            out[(sid, c["n"])] = job
        for child in children.get(sid, []):
            tool = agents.get(child)
            for c in log["calls"].get(child, []):
                if c["ts"] > later:
                    job = "shared"
                elif sid in reviews:
                    job = "review"
                elif child in checks:
                    job = "check"
                elif child in built and not rework:
                    job = at_time(built[child])
                else:
                    job = out.get((sid, tool["call_n"]), "build") if tool else "build"
                    job = "build" if job == "start" else job
                out[(child, c["n"])] = "start" if c["n"] == 1 and job != "shared" else job
    return out


def times(busy, waits, taken):
    """working, model, tool and waiting seconds; `taken` is when anything of the task was at work."""
    out = {"working_s": length(union((a, b) for a, b, _ in busy))}
    for cls in ("model", "tool"):
        out[f"{cls}_s"] = length(union((a, b) for a, b, c in busy if c == cls))
    used = list(taken)
    for cls in WAITS:
        own = subtract([(a, b) for a, b, c in waits if c == cls], used)
        out[f"wait_{cls}_s"] = length(own)
        used += own
    out["waiting_s"] = sum(out[f"wait_{cls}_s"] for cls in WAITS)
    out["left_open_s"] = length(subtract([(a, b) for a, b, c in waits if c == "open"], used))
    return {k: round(v, 1) for k, v in out.items()}


def totals(calls):
    counts = [sum(c["counts"][i] for c in calls) for i in range(5)]
    return {**dict(zip(COUNTS, counts)), "units": units(counts), "calls": len(calls)}


def top(calls, value):
    """The value (model, effort) that carries the most units."""
    held = defaultdict(float)
    for c in calls:
        held[value(c)] += units(c["counts"])
    return max(held, key=held.get) if held else None


def rows_of(task, info, log, children, marks, ended, others=OTHERS):
    """(story row, job rows, job-model rows, session rows) of one task."""
    jobs = jobs_of(task, info, log, children, ended)
    ids = [x for sid, _ in info["sessions"] for x in [sid, *children.get(sid, [])] if log["calls"].get(x)]
    by_job, segments, spans, sessions = defaultdict(list), [], [], []
    for sid in ids:
        calls, meta = log["calls"][sid], log["sessions"][sid]
        parent = meta["parent"]
        own = timeline(calls, log["tools"].get(sid, []), log["qa"].get(sid, []),
                       marks.get(sid, []) + marks.get(parent, []), log["closed"].get(sid) or log["closed"].get(parent),
                       ended.get(sid), others)
        fallback = jobs[(sid, calls[0]["n"])]
        for a, b, cls, n in own:
            segments.append((a, b, cls, jobs.get((sid, n), fallback)))
        span = ((min(s[0] for s in own), max(s[1] for s in own)) if own
                else (calls[0]["ts"], calls[-1]["ts"]))     # one reply with nothing before it: no time
        spans.append(span)
        for c in calls:
            by_job[jobs[(sid, c["n"])]].append({**c, "sid": sid, "effort": meta["effort"]
                                                or log["sessions"].get(parent, {}).get("effort")})
        busy = [(a, b, c) for a, b, c, _ in own if c in ("model", "tool")]
        waits = [(a, b, c) for a, b, c, _ in own if c not in ("model", "tool")]
        sessions.append({"session_id": sid, "parent_id": parent, "task": task, "track": info["track"],
                         "model": meta["model"],
                         "effort": meta["effort"] or log["sessions"].get(parent, {}).get("effort"),
                         "first_at": stamp(span[0]), "last_at": stamp(span[1]), **totals(calls),
                         **times(busy, waits, union((a, b) for a, b, _ in busy))})
    working = union((a, b) for a, b, c, _ in segments if c in ("model", "tool"))
    job_rows, model_rows = [], []
    for job in JOBS:
        calls = by_job.get(job)
        if not calls:
            continue
        busy = [(a, b, c) for a, b, c, j in segments if j == job and c in ("model", "tool")]
        waits = [(a, b, c) for a, b, c, j in segments if j == job and c not in ("model", "tool")]
        job_rows.append({"task": task, "job": job, **totals(calls), "sessions": len({c["sid"] for c in calls}),
                         "model": top(calls, lambda c: c["model"]), "effort": top(calls, lambda c: c["effort"]),
                         "first_at": stamp(min(c["ts"] for c in calls)), "last_at": stamp(max(c["ts"] for c in calls)),
                         **times(busy, waits, working)})
        by_model = defaultdict(list)
        for c in calls:
            by_model[(c["model"], c["effort"])].append(c)
        model_rows += [{"task": task, "job": job, "model": m, "effort": e, **totals(found)}
                       for (m, e), found in sorted(by_model.items(), key=lambda kv: str(kv[0]))]
    everything = [c for found in by_job.values() for c in found]
    if not everything:
        return None, [], [], []
    first, last = min(a for a, _ in spans), max(b for _, b in spans)
    story = {"task": task, "track": info["track"], **totals(everything), "sessions": len(ids),
             "model": top(everything, lambda c: c["model"]), "effort": top(everything, lambda c: c["effort"]),
             "first_at": stamp(first), "last_at": stamp(last),
             **times([(a, b, c) for a, b, c, _ in segments if c in ("model", "tool")],
                     [(a, b, c) for a, b, c, _ in segments if c not in ("model", "tool")], working),
             "between_s": round(last - first - length(union(spans)), 1)}
    story["sum_job_working_s"] = round(sum(j["working_s"] for j in job_rows), 1)
    return story, job_rows, model_rows, sessions


def write(db, table, rows):
    names, key = TABLES[table]
    db.execute(f"DROP TABLE IF EXISTS {table}")
    db.execute(f"CREATE TABLE {table}({', '.join(names)}, PRIMARY KEY({key}))")
    db.executemany(f"INSERT INTO {table} VALUES ({','.join('?' * len(names))})",
                   [[r[n] for n in names] for r in rows])


def fill(config, log_path, out_path):
    log = read_log(log_path)
    tasks, placed, marks, repo_tasks, listed = group(config, log, log_path)
    children = defaultdict(list)
    for sid, s in log["sessions"].items():
        if s["parent"]:
            children[s["parent"]].append(sid)
    before = sizes_before(config.get("sizes", ""))
    cards = {task: card for lane in config.get("lanes", []) for task, card in lane.get("cards", {}).items()}
    others = "|".join(filter(None, (OTHERS, config.get("watches_others"))))
    out = sqlite3.connect(out_path, timeout=30)
    try:
        with out:
            out.execute("BEGIN")        # sqlite3 begins one by itself for rows, not for DROP: all or nothing
            first = first_points(config["state_repo"], config["state_file"], out, config.get("state_ref", "HEAD"))
            log["agents"] = agent_calls(log_path, out)
            ended = notices(log_path, config.get("raw"), out)
            stories, jobs, models, sessions = [], [], [], []
            for task, info in sorted(tasks.items()):
                story, job_rows, model_rows, session_rows = rows_of(task, info, log, children, marks, ended, others)
                if not story:
                    continue
                done, risk, points_now = repo_tasks.get(task, (None, None, None))
                status = listed.get(task, (None, None))[0]
                points, points_when = first.get(task, (None, None))
                if task in before:
                    points, points_when = before[task]
                finished = bool(done) if done is not None else bool(status and status.startswith("done"))
                headers = [f for _, f in info["sessions"] if len(f) > 2]
                risk = risk or next((f[2].lower() for f in headers if f[2].lower() in ("light", "decision")), None)
                story.update(card=cards.get(task, task), risk=risk, finished=int(finished), points=points,
                             points_now=points_now if points_now is not None else points,
                             points_before_start=None if points_when is None else int(points_when <= story["first_at"]))
                stories.append(story)
                jobs += job_rows
                models += model_rows
                sessions += session_rows
            write(out, "est_stories", stories)
            write(out, "est_jobs", jobs)
            write(out, "est_job_models", models)
            write(out, "est_sessions", sessions)
            lost = sum(1 for sid, found in log["calls"].items() if found and sid not in
                       {s["session_id"] for s in sessions})
            no_phase = sum(1 for k, v in repo_tasks.items() if v[0] and k not in tasks)
            write(out, "est_meta", [{"key": k, "value": str(v)} for k, v in (
                ("filled_at", stamp(datetime.now(timezone.utc).timestamp())), ("log_collected", log["collected"]),
                ("sessions_read", len(sessions)), ("sessions_left_out", lost),
                ("done_tasks_with_no_session", no_phase), ("tasks", len(stories)),
                ("command", "python3 -B est_data.py --config <config.json>"))])
    finally:
        out.close()
    return {"tasks": len(stories), "sessions": len(sessions), "left_out": lost, "done_without": no_phase}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--config", required=True)
    ap.add_argument("--log", help="harness.db (default: the config's)")
    ap.add_argument("--out", help="estimator.db (default: the config's)")
    args = ap.parse_args(argv)
    config = json.loads(Path(args.config).read_text())
    got = fill(config, args.log or config["log"], args.out or config["out"])
    print(f"{got['tasks']} tasks, {got['sessions']} sessions; {got['left_out']} sessions with calls left out; "
          f"{got['done_without']} done tasks with no session in the log")


if __name__ == "__main__":
    main()
