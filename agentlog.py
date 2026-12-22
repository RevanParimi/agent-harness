#!/usr/bin/env python3
"""The harness log (owner, 10 Dec 2026: "good logging mechanism ... metrics, summaries, q/a on user
queries ... For now, lets log data carefully"). One SQLite file a UI can read later; LOGGING.md says
what each table and column means.

It writes no log line of its own during a session: Claude Code, the runner and the sessions already
leave records. This collects them before they are lost (Claude Code deletes a transcript after 30
days), in one shape, again and again without doubles:
  ~/.claude*/projects/-home-coder-project*/**/*.jsonl   sessions, calls, tools, qa
  ~/.claude*/projects/<a bench copy>/**/*.jsonl         the same, kind bench
  bench-runs/, replay/, behaviour/ *.jsonl      bench (which run and step each bench session was)
  runs/<id>.*                                            phases
  autopilot.log, triage/runs.jsonl                       events
  SESSION_LOG.md                                         summaries

  agentlog.py collect [--all]   read what changed since the last time (--all: everything again)
  agentlog.py status            one line: how much is held, how fresh, what failed

Content: the owner's questions, the answers and the summaries are kept as text, with secrets and
e-mail addresses replaced. Of a tool call only its name, target, sizes, time and error flag are kept,
never its output. Everything stays in logs/ on this box (folder 700, files 600, ignored by git).
logs/raw/ holds a compressed copy of each finished transcript, as it was: the source for a question
nobody has thought of yet. Nothing here calls a model or the network.
"""
from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys
import time
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

AP = Path(__file__).resolve().parent
HOME = Path.home()
ACCOUNTS = {"a": HOME / ".claude", "b": HOME / ".claude-b"}
PROJECTS = ("-home-coder-project", "-home-coder-project-StockAgent")   # the owner's and the phases' folders
# The bench's and replay's scratch copies (HARNESS-21): one folder per attempt, kept after the copy is gone.
BENCH_PROJECT = re.compile(r"-home-coder-(?:work-(r[0-9a-f]{10})|replay-scratch-([\w-]+))-StockAgent")
BENCH_RESULTS = ("bench-runs/results.jsonl", "bench-runs/checks.jsonl", "replay/results.jsonl", "replay/checks.jsonl",
                 "behaviour/results.jsonl")
OWNER_LOG = Path(os.environ.get("AUTOPILOT_OWNER_LOG", "/home/coder/project/SESSION_LOG.md"))
SECRET_FILES = [HOME / ".hc_api_key", HOME / ".hc_ping_key"]
IST = timezone(timedelta(hours=5, minutes=30))
SCHEMA = 1
TEXT_MAX = 40_000          # characters kept of one question, answer or summary; a cut is marked
RAW_IDLE_H = 24            # a transcript untouched this long is finished: its raw copy is made

TABLES = """
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS sources(path TEXT PRIMARY KEY, size INTEGER, mtime REAL, read_at TEXT, error TEXT);
CREATE TABLE IF NOT EXISTS sessions(
  session_id TEXT PRIMARY KEY, parent_id TEXT, account TEXT, kind TEXT, run_id TEXT, project TEXT,
  started TEXT, ended TEXT, model TEXT, effort TEXT, version TEXT, branch TEXT,
  calls INTEGER, input INTEGER, cache_write_5m INTEGER, cache_write_1h INTEGER, cache_read INTEGER,
  output INTEGER, context_first INTEGER, context_peak INTEGER, tool_calls INTEGER, tool_errors INTEGER,
  cost_usd REAL, bad_lines INTEGER, collected_at TEXT);
CREATE TABLE IF NOT EXISTS calls(
  session_id TEXT, call_id TEXT, n INTEGER, ts TEXT, model TEXT, input INTEGER, cache_write_5m INTEGER,
  cache_write_1h INTEGER, cache_read INTEGER, output INTEGER, PRIMARY KEY(session_id, call_id));
CREATE TABLE IF NOT EXISTS tools(
  session_id TEXT, tool_use_id TEXT, call_n INTEGER, ts TEXT, name TEXT, target TEXT, note TEXT,
  in_chars INTEGER, out_chars INTEGER, error INTEGER, seconds REAL, PRIMARY KEY(session_id, tool_use_id));
CREATE TABLE IF NOT EXISTS qa(
  session_id TEXT, n INTEGER, asked_at TEXT, asked_by TEXT, question TEXT, answered_at TEXT, answer TEXT,
  calls INTEGER, PRIMARY KEY(session_id, n));
CREATE TABLE IF NOT EXISTS phases(
  run_id TEXT PRIMARY KEY, session_id TEXT, started TEXT, ended TEXT, status TEXT, model TEXT, effort TEXT,
  account TEXT, kind TEXT, handed_over INTEGER, p0 TEXT, linked TEXT);
CREATE TABLE IF NOT EXISTS events(
  id TEXT PRIMARY KEY, ts TEXT, source TEXT, run_id TEXT, text TEXT);
CREATE TABLE IF NOT EXISTS summaries(
  id TEXT PRIMARY KEY, ts TEXT, title TEXT, story TEXT, run_id TEXT, body TEXT);
CREATE TABLE IF NOT EXISTS bench(session_id TEXT PRIMARY KEY, folder TEXT, run TEXT, step TEXT);
CREATE TABLE IF NOT EXISTS prices(
  model TEXT PRIMARY KEY, input REAL, cache_write_5m REAL, cache_write_1h REAL, cache_read REAL, output REAL, note TEXT);
CREATE VIEW IF NOT EXISTS call_cost AS SELECT c.*, (c.input * p.input + c.cache_write_5m * p.cache_write_5m
  + c.cache_write_1h * p.cache_write_1h + c.cache_read * p.cache_read + c.output * p.output) / 1e6 AS usd
  FROM calls c LEFT JOIN prices p ON p.model = c.model;
CREATE INDEX IF NOT EXISTS sessions_started ON sessions(started);
CREATE INDEX IF NOT EXISTS calls_ts ON calls(ts);
CREATE INDEX IF NOT EXISTS tools_name ON tools(name);
CREATE INDEX IF NOT EXISTS events_ts ON events(ts);
"""

# USD per million tokens. Solved from Claude Code's own session totals on this box (10 Dec 2026, 333
# sessions, median error 0). A model not listed has no cost in call_cost (NULL), never a guess.
NOTE = "solved from Claude Code's cost-state totals, 10 Dec 2026"
LIST = "platform.claude.com pricing, read 22 Dec 2026"
PRICES = [("claude-opus-5-5", 4, 5, 8, 0.2, 20, NOTE), ("claude-sonnet-5-5", 2, 2.5, 4, 0.1, 10, NOTE),
          ("claude-opus-5-6", 4, 5, 8, 0.2, 20, LIST), ("claude-sonnet-5-6", 2, 2.5, 4, 0.1, 10, LIST)]

PATTERNS = [
    (re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----.*?(-----END [A-Z ]*PRIVATE KEY-----|\Z)", re.S), "<secret>"),
    (re.compile(r"\b(?:sk|pk|rk|ghp|gho|ghs|ghu|github_pat|xox[abprs]|hc[rw]|tvly|glpat)[-_][A-Za-z0-9_\-]{12,}"), "<secret>"),
    (re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}|\bAKIA[0-9A-Z]{16}\b|\beyJ[\w\-]{10,}\.[\w\-]{10,}\.[\w\-]*"), "<secret>"),
    (re.compile(r"(?i)\b(bearer|basic)\s+[A-Za-z0-9._~+/=\-]{12,}"), r"\1 <secret>"),
    (re.compile(r"(?i)([\w\-]*(?:api[_-]?key|ping[_-]?key|token|secret|passw(?:or)?d)[\w\-]*[\"']?\s*[=:]\s*[\"']?)"
                r"(?=[^\s\"'$<]*[0-9])[^\s\"'$<]{8,}"), r"\1<secret>"),
    (re.compile(r"://[^/\s:@]+:[^/\s@]+@"), "://<secret>@"),
    (re.compile(r"(?i)(discord(?:app)?\.com/api/webhooks/|hc-ping\.com/)[\w\-/]{8,}"), r"\1<secret>"),
    (re.compile(r"[\w.+\-]+@[\w\-]+\.[\w.\-]*\w"), "<email>"),
]


# A long run of mixed letters and digits is a login code or a key of a kind not listed above. Paths,
# commit hashes (no capitals) and ids with a readable prefix are not.
LONG = re.compile(r"(?<![\w\-/])(?!-home-|session_|toolu_|msg_|req_|env_|trig_)(?=[\w\-]*[A-Z])(?=[\w\-]*[a-z])(?=[\w\-]*\d)[\w\-]{40,}")


class Redactor:
    """Replaces the secrets this box knows by value, then whatever looks like one."""

    def __init__(self, files=None, env=None):
        known = set()
        for path in SECRET_FILES if files is None else files:
            try:
                known.add(Path(path).read_text().strip())
            except OSError:
                pass
        for name, value in (os.environ if env is None else env).items():
            if re.search(r"KEY|TOKEN|SECRET|PASSW", name) and not value.startswith("/"):
                known.add(value.strip())
        self.known = sorted((k for k in known if len(k) >= 8), key=len, reverse=True)

    def __call__(self, text: str, limit: int = TEXT_MAX) -> str:
        for value in self.known:
            text = text.replace(value, "<secret>")
        for pattern, by in PATTERNS:
            text = pattern.sub(by, text)
        text = LONG.sub("<secret>", text)
        return text if len(text) <= limit else text[:limit] + f"\n[cut: {len(text) - limit} more characters]"


def utc(ts: str | None) -> str | None:
    """A transcript's time as 2026-12-10T00:33:11Z; None stays None."""
    return ts[:19] + "Z" if ts else None


def from_ist(text: str) -> str:
    """'2026-12-10 06:22' IST as UTC."""
    return datetime.strptime(text, "%Y-%m-%d %H:%M").replace(tzinfo=IST).astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def seconds(a: str | None, b: str | None) -> float | None:
    try:
        return round((datetime.fromisoformat(b.replace("Z", "+00:00"))
                      - datetime.fromisoformat(a.replace("Z", "+00:00"))).total_seconds(), 1)
    except (AttributeError, ValueError):
        return None


def words(content) -> str:
    """The text of a message; an image is named, not kept."""
    if isinstance(content, str):
        return content
    out = []
    for b in content or []:
        if isinstance(b, dict):
            out.append(b.get("text", "") if b.get("type") == "text" else "[image]" if b.get("type") == "image" else "")
    return "\n".join(t for t in out if t)


def size(content) -> int:
    """Characters of a tool result's text (an image counts as nothing here)."""
    return len(content) if isinstance(content, str) else len(words(content))


def target(name: str, args: dict) -> str:
    """What a tool call was about: the file, or the command's first words. Never the whole input."""
    for key in ("file_path", "notebook_path", "skill", "subagent_type", "query", "url", "path"):
        if isinstance(args.get(key), str):
            return args[key][:300]
    if isinstance(args.get("command"), str):
        return " ".join(args["command"].split())[:300]
    return ""


def asker(row: dict, phase: bool) -> str | None:
    """owner, runner, or system; None when the line is no question (a reminder, a local command)."""
    if row.get("isMeta") or row.get("isSidechain"):
        return None
    kind = (row.get("origin") or {}).get("kind") if isinstance(row.get("origin"), dict) else None
    if kind == "human":
        # The runner types into a phase's terminal; the owner writes to a phase from the app.
        return "runner" if phase and row.get("promptSource") != "sdk" else "owner"
    return "system" if kind else None


def read_transcript(path: Path, redact: Redactor, phase: bool = False) -> dict:
    """One transcript as rows. Claude writes a line per block, each repeating the call's usage, so
    calls are kept by message id and the last line wins."""
    s = dict(started=None, ended=None, model=None, effort=None, version=None, branch=None, cost_usd=None,
             bad_lines=0, sid=None)
    calls, tools, qa, models = {}, {}, [], {}
    with path.open(encoding="utf-8", errors="replace") as fh:
        for line in fh:
            try:
                r = json.loads(line)
                if not isinstance(r, dict):
                    raise ValueError
            except ValueError:
                s["bad_lines"] += 1              # a line being written now, or a damaged one: counted
                continue
            kind, ts = r.get("type"), r.get("timestamp")
            s["sid"] = s["sid"] or r.get("sessionId")
            if kind == "cost-state" and isinstance(r.get("totalCostUSD"), (int, float)):
                s["cost_usd"] = r["totalCostUSD"]
            if kind not in ("user", "assistant"):
                continue
            if ts:
                s["started"], s["ended"] = s["started"] or ts, ts
            s["version"], s["branch"] = r.get("version") or s["version"], r.get("gitBranch") or s["branch"]
            m = r.get("message") or {}
            content = m.get("content")
            blocks = [b for b in content if isinstance(b, dict)] if isinstance(content, list) else []
            if kind == "assistant":
                u, ident = m.get("usage") or {}, m.get("id")
                if ident and m.get("model") != "<synthetic>":
                    split = u.get("cache_creation") or {}
                    written = u.get("cache_creation_input_tokens") or 0
                    hour = split.get("ephemeral_1h_input_tokens") or 0
                    first = calls.get(ident, {"n": len(calls) + 1, "ts": ts})
                    calls[ident] = dict(first, model=m.get("model"), input=u.get("input_tokens") or 0,
                                        w5=max(written - hour, 0), w1=hour,
                                        read=u.get("cache_read_input_tokens") or 0, out=u.get("output_tokens") or 0)
                    models[m.get("model")] = models.get(m.get("model"), 0) + 1
                    s["effort"] = r.get("effort") if isinstance(r.get("effort"), str) else s["effort"]
                for b in blocks:
                    if b.get("type") == "tool_use":
                        args = b.get("input") if isinstance(b.get("input"), dict) else {}
                        tools[b.get("id")] = dict(call_n=len(calls), ts=ts, name=b.get("name"),
                                                  target=redact(target(b.get("name"), args), 300),
                                                  note=redact(str(args.get("description") or ""), 200),
                                                  in_chars=len(json.dumps(args, ensure_ascii=False)),
                                                  out_chars=None, error=None, seconds=None)
                text = words([b for b in blocks if b.get("type") == "text"]).strip()
                if text and qa and not r.get("isSidechain"):
                    qa[-1]["answer"], qa[-1]["answered_at"] = text, ts      # the last words of the turn
                continue
            results = [b for b in blocks if b.get("type") == "tool_result"]
            for b in results:
                t = tools.get(b.get("tool_use_id"))
                if t:
                    t.update(out_chars=size(b.get("content")), error=int(bool(b.get("is_error"))),
                             seconds=seconds(t["ts"], ts))
            by = None if results else asker(r, phase)
            if by:
                qa.append(dict(asked_at=ts, asked_by=by, question=words(content), answer=None,
                               answered_at=None, at_call=len(calls)))
    for i, q in enumerate(qa):
        q["calls"] = (qa[i + 1]["at_call"] if i + 1 < len(qa) else len(calls)) - q["at_call"]
        q["question"], q["answer"] = redact(q["question"]), redact(q["answer"]) if q["answer"] else None
    s["model"] = max(models, key=models.get) if models else None
    return {"session": s, "calls": calls, "tools": tools, "qa": qa}


def store(db: sqlite3.Connection, ident: str, got: dict, **about) -> None:
    """Replace one session's rows, whole: a longer transcript never leaves half of the old ones."""
    s, calls, tools = got["session"], list(got["calls"].values()), got["tools"]
    context = [c["input"] + c["w5"] + c["w1"] + c["read"] for c in calls]
    total = lambda key: sum(c[key] for c in calls)
    for table in ("sessions", "calls", "tools", "qa"):
        db.execute(f"DELETE FROM {table} WHERE session_id = ?", (ident,))
    db.execute("INSERT INTO sessions VALUES (" + ",".join("?" * 25) + ")", (
        ident, about.get("parent"), about["account"], about["kind"], about.get("run_id"), about["project"],
        utc(s["started"]), utc(s["ended"]), s["model"], s["effort"], s["version"], s["branch"], len(calls),
        total("input"), total("w5"), total("w1"), total("read"), total("out"), context[0] if context else None,
        max(context, default=None), len(tools), sum(t["error"] or 0 for t in tools.values()), s["cost_usd"],
        s["bad_lines"], about["now"]))
    db.executemany("INSERT INTO calls VALUES (?,?,?,?,?,?,?,?,?,?)", [
        (ident, i, c["n"], utc(c["ts"]), c["model"], c["input"], c["w5"], c["w1"], c["read"], c["out"])
        for i, c in got["calls"].items()])
    db.executemany("INSERT INTO tools VALUES (?,?,?,?,?,?,?,?,?,?,?)", [
        (ident, i, t["call_n"], utc(t["ts"]), t["name"], t["target"], t["note"], t["in_chars"], t["out_chars"],
         t["error"], t["seconds"]) for i, t in tools.items()])
    db.executemany("INSERT INTO qa VALUES (?,?,?,?,?,?,?,?)", [
        (ident, n, utc(q["asked_at"]), q["asked_by"], q["question"], utc(q["answered_at"]), q["answer"], q["calls"])
        for n, q in enumerate(got["qa"], 1)])


def transcripts():
    """(path, account, project, parent session or None)"""
    for account, home in ACCOUNTS.items():
        copies = sorted(p.name for p in (home / "projects").glob("-home-coder-*") if BENCH_PROJECT.fullmatch(p.name))
        for project in (*PROJECTS, *copies):
            base = home / "projects" / project
            for path in sorted(base.glob("*.jsonl")):
                yield path, account, project, None
            for path in sorted(base.glob("*/subagents/**/*.jsonl")):
                yield path, account, project, path.relative_to(base).parts[0]


def keep_raw(path: Path, account: str, name: str) -> None:
    """A compressed copy of a finished transcript, made by temp file so a cut leaves no half copy."""
    to = AP / "logs" / "raw" / account / f"{name}.jsonl.gz"
    if to.exists() and to.stat().st_mtime >= path.stat().st_mtime:
        return
    to.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = to.with_suffix(".tmp")
    with path.open("rb") as src, gzip.open(tmp, "wb", compresslevel=6) as dst:
        shutil.copyfileobj(src, dst, 1 << 20)
    tmp.replace(to)


def phase_rows(redact: Redactor) -> list[tuple]:
    """runs/<id>.*: what the runner wrote about each phase. The log's own line gives the start."""
    started = {}
    for ts, text in log_lines():
        m = re.match(r"phase \d+ started: (\S+)(?: \((triage|p0)[^)]*\))?(?: on (\w+), effort (\w+),.*? account ([ab]))? \(Claude app", text)
        if m:
            started[m[1]] = (ts, m[2] or "story", m[3], m[4], m[5])
    out, runs = [], AP / "runs"
    for launcher in sorted(runs.glob("*.sh")):
        ident = launcher.stem
        word = lambda ext: (runs / f"{ident}.{ext}").read_text(errors="replace").strip() if (runs / f"{ident}.{ext}").exists() else None
        when = lambda ext: datetime.fromtimestamp((runs / f"{ident}.{ext}").stat().st_mtime, timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ") if (runs / f"{ident}.{ext}").exists() else None
        ts, kind, model, effort, account = started.get(ident, (when("sh"), None, None, None, None))
        path = word("transcript")
        status = word("status")
        out.append((ident, Path(path).stem if path else None, ts, when("status") if status else None, status, model,
                    effort, account, kind, int((runs / f"{ident}.handover").exists()), word("p0"),
                    "transcript" if path else None))
    return out


def log_lines() -> list[tuple[str, str]]:
    out = []
    try:
        for line in (AP / "autopilot.log").read_text(errors="replace").splitlines():
            m = re.match(r"(\d{4}-\d\d-\d\d \d\d:\d\d) IST  (.*)", line)
            if m:
                out.append((from_ist(m[1]), m[2]))
    except OSError:
        pass
    return out


def key(seen: dict, *parts: str) -> str:
    """A stable id for a line that may repeat word for word: its content and which repeat it is."""
    base = "|".join(parts)
    seen[base] = seen.get(base, 0) + 1
    return hashlib.sha1(f"{base}|{seen[base]}".encode()).hexdigest()[:16]


def event_rows(redact: Redactor) -> list[tuple]:
    seen, out = {}, []
    for ts, text in log_lines():
        m = re.search(r"\b(\d{4}-\d{4}-p\d+b?)\b", text)
        out.append((key(seen, "runner", ts, text), ts, "runner", m[1] if m else None, redact(text, 2000)))
    try:
        for line in (AP / "triage" / "runs.jsonl").read_text().splitlines():
            try:
                r = json.loads(line)
                out.append((key(seen, "triage", line), utc(r["until_utc"]), "triage", None, redact(line, 2000)))
            except (ValueError, KeyError, TypeError):
                continue
    except OSError:
        pass
    return out


def summary_rows(redact: Redactor) -> list[tuple]:
    try:
        text = OWNER_LOG.read_text(errors="replace")
    except OSError:
        return []
    seen, out = {}, []
    for part in re.split(r"(?m)^(?=### )", text):
        m = re.match(r"### (\d{4}-\d\d-\d\d) (\d\d:\d\d) IST · (.+)", part)
        if not m:
            continue
        run = re.search(r"Tokens \(autopilot (\S+)\)", part)
        out.append((key(seen, m[0]), from_ist(f"{m[1]} {m[2]}"), redact(m[3].strip(), 300),
                    redact(m[3].split(" · ")[0].strip(), 80), run[1] if run else None, redact(part.split("\n", 1)[-1].strip())))
    return out


def connect() -> sqlite3.Connection:
    folder = AP / "logs"
    folder.mkdir(exist_ok=True, mode=0o700)
    folder.chmod(0o700)
    db = sqlite3.connect(folder / "harness.db", timeout=30)
    os.chmod(folder / "harness.db", 0o600)
    db.executescript(TABLES)
    held = db.execute("SELECT value FROM meta WHERE key = 'schema'").fetchone()
    if held and int(held[0]) != SCHEMA:
        db.close()
        raise RuntimeError(f"logs/harness.db has schema {held[0]}, this script {SCHEMA}: migrate it, never drop it")
    db.execute("INSERT OR REPLACE INTO meta VALUES ('schema', ?)", (str(SCHEMA),))
    db.executemany("INSERT OR IGNORE INTO prices VALUES (?,?,?,?,?,?,?)", PRICES)
    db.commit()
    return db


def collect(everything: bool = False) -> int:
    """Read what changed. One broken file is noted and never stops the rest, and rows already held
    stay when their source is gone: the log outlives the transcripts."""
    began, redact, read, failed = time.time(), Redactor(), 0, 0
    now = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    with closing(connect()) as db:
        held = {p: (size_, mtime) for p, size_, mtime, error in db.execute("SELECT path, size, mtime, error FROM sources") if not error}
        phases = phase_rows(redact)
        run_of = {row[1]: row[0] for row in phases if row[1]}
        for path, account, project, parent in transcripts():
            try:
                stat = path.stat()
                name = f"{parent}.{path.stem}" if parent else path.stem
                if everything or held.get(str(path)) != (stat.st_size, stat.st_mtime):
                    run = run_of.get(parent or path.stem)
                    got = read_transcript(path, redact, phase=bool(run) and not parent)
                    kind = "bench" if BENCH_PROJECT.fullmatch(project) else "subagent" if parent else "phase" if run else "manual"
                    for q in got["qa"]:
                        if kind == "bench" and q["asked_by"] == "owner":      # the driver's prompt, never the owner's words
                            q["asked_by"] = "bench"
                    with db:
                        store(db, name, got, parent=parent, account=account, kind=kind, run_id=run, project=project, now=now)
                        db.execute("INSERT OR REPLACE INTO sources VALUES (?,?,?,?,NULL)", (str(path), stat.st_size, stat.st_mtime, now))
                    read += 1
                if time.time() - stat.st_mtime > RAW_IDLE_H * 3600:
                    keep_raw(path, account, name)
            except Exception as exc:
                failed += 1
                with db:
                    db.execute("INSERT OR REPLACE INTO sources VALUES (?,0,0,?,?)", (str(path), now, f"{type(exc).__name__}: {str(exc)[:200]}"))
        with db:
            db.executemany("INSERT OR REPLACE INTO phases VALUES (?,?,?,?,?,?,?,?,?,?,?,?)", phases)
            db.executemany("INSERT OR IGNORE INTO events VALUES (?,?,?,?,?)", event_rows(redact))
            db.executemany("INSERT OR REPLACE INTO summaries VALUES (?,?,?,?,?,?)", summary_rows(redact))
            link_by_time(db)
            link_bench(db)
            # A phase first read before its transcript was linked: the link settles what it is.
            db.execute("UPDATE sessions SET kind = 'phase', run_id = (SELECT run_id FROM phases p WHERE p.session_id = sessions.session_id) "
                       "WHERE kind = 'manual' AND session_id IN (SELECT session_id FROM phases WHERE session_id IS NOT NULL)")
            db.execute("UPDATE qa SET asked_by = 'runner' WHERE asked_by = 'owner' AND (question = 'continue' OR question LIKE 'Autopilot check:%') AND session_id IN (SELECT session_id FROM sessions WHERE kind = 'phase')")
            for k, v in (("last_collect", now), ("last_failed", failed), ("last_seconds", round(time.time() - began, 1))):
                db.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (k, str(v)))
    print(f"harness log: {read} transcript(s) read, {failed} failed, {time.time() - began:.0f} s")
    return 1 if failed else 0


def link_by_time(db: sqlite3.Connection) -> None:
    """Phases before 5 Dec 2026 named no transcript. Such a phase is the one session that began with
    "continue" from a minute before to four after its start; two candidates, or none: left unlinked."""
    for run, began in db.execute("SELECT run_id, started FROM phases WHERE session_id IS NULL").fetchall():
        t = datetime.fromisoformat(began.replace("Z", "+00:00"))
        edge = lambda minutes: (t + timedelta(minutes=minutes)).strftime("%Y-%m-%dT%H:%M:%SZ")
        found = db.execute("SELECT s.session_id FROM sessions s JOIN qa q ON q.session_id = s.session_id AND q.n = 1 WHERE q.question = 'continue' "
                           "AND s.parent_id IS NULL AND s.kind != 'bench' AND s.started BETWEEN ? AND ? AND s.session_id NOT IN (SELECT session_id FROM phases WHERE session_id IS NOT NULL)",
                           (edge(-1), edge(4))).fetchall()
        if len(found) == 1:
            db.execute("UPDATE phases SET session_id = ?, linked = 'time' WHERE run_id = ?", (found[0][0], run))


def sound(row) -> bool:
    """A results row whose fields are of the kinds read here: a damaged one is passed over, so that it
    never stops a collect."""
    kinds = {"slot": list, "config": str, "folder": str, "sessions": list, "grade_usd": (int, float)}
    return (isinstance(row, dict) and all(row.get(k) is None or isinstance(row[k], t) for k, t in kinds.items())
            and all(isinstance(s, dict) and isinstance(s.get("step"), (str, type(None))) for s in row.get("sessions") or []))


def bench_rows() -> list[dict]:
    """What the bench, replay and behaviour drivers wrote about their runs: a row when a run ends."""
    out = []
    for name in BENCH_RESULTS:
        try:
            lines = (AP / name).read_text(errors="replace").splitlines()
        except OSError:
            continue
        for line in lines:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if sound(row):
                out.append(row)
    return out


def run_name(row: dict) -> str:
    """'fault-056-b-A-1 a1' for a bench run, 'FIX-046-lean-1 a1' for a replay, 'behaviour-box-event-trial'."""
    if row.get("label"):
        return f"behaviour-{row.get('story')}-{row['label']}"
    name = "-".join(map(str, row["slot"])) if row.get("slot") else str(row.get("id"))
    return (name + (f" a{row['attempt']}" if row.get("attempt") else "")
            + (" check" if row.get("slot") and row.get("check") else ""))


def run_of_folder(rows: list[dict], folder: str, first: str, last: str, home: Path) -> dict | None:
    """The results row of the run whose sessions were in `folder`, from `first` to `last` (UTC): the row
    naming the folder, else (rows before 18 Dec 2026) the one of this account whose minutes hold them.
    A row with no end (behaviour.py's) is never matched by time.
    Runs are one at a time, so where one ends in the minute the next starts, the later one is meant."""
    named = [r for r in rows if r.get("folder") == folder]
    if named:
        return named[-1]
    held = []
    for r in rows:
        if r.get("folder") or r.get("config") and os.path.realpath(r["config"]) != os.path.realpath(home):
            continue
        try:
            start, end = from_ist(r["started"][:16]), from_ist(r["finished"][:16])
        except (KeyError, TypeError, ValueError):
            continue
        if start[:16] <= first[:16] and last[:16] <= end[:16]:
            held.append((start, r))
    latest = max((start for start, _ in held), default=None)
    found = [r for start, r in held if start == latest]
    return found[-1] if len({run_name(r) for r in found}) == 1 else None      # a row graded again repeats its run


def link_bench(db: sqlite3.Connection) -> None:
    """Names each bench session by its run and step, again at every collect: a trial still running
    has no row yet. A name once held stays when its row is gone. A step is named only when the row
    lists as many sessions as the folder holds."""
    folders: dict[tuple[str, str], list[tuple]] = {}
    for ident, account, project, start, end in db.execute(
            "SELECT session_id, account, project, started, ended FROM sessions WHERE kind = 'bench' "
            "AND parent_id IS NULL ORDER BY started, session_id"):
        folders.setdefault((account, project), []).append((ident, start, end))
    rows = bench_rows()
    for (account, project), sessions in folders.items():
        m = BENCH_PROJECT.fullmatch(project)
        folder = m[1] or m[2]
        times = [t for _, start, end in sessions for t in (start, end) if t]
        row = run_of_folder(rows, folder, min(times), max(times), ACCOUNTS.get(account, HOME)) if times else None
        steps = (row or {}).get("sessions") or []
        steps = [s.get("step") for s in steps] if len(steps) == len(sessions) else [None] * len(sessions)
        db.executemany(f"INSERT OR {'REPLACE' if row else 'IGNORE'} INTO bench VALUES (?,?,?,?)", [
            (ident, folder, run_name(row) if row else None, step) for (ident, _, _), step in zip(sessions, steps)])


def bench_line(db: sqlite3.Connection) -> str:
    """What the trials used, for the status line; nothing while none is held. The grader keeps no
    transcript: its dollars are the rows' own."""
    mine = "SELECT session_id FROM sessions WHERE kind = 'bench'"
    count, tokens = db.execute("SELECT COUNT(*), SUM(input + cache_write_5m + cache_write_1h + cache_read + output) "
                               "FROM sessions WHERE kind = 'bench'").fetchone()
    if not count:
        return ""
    usd, unpriced = db.execute(f"SELECT SUM(usd), COUNT(*) - COUNT(usd) FROM call_cost WHERE session_id IN ({mine})").fetchone()
    runs = db.execute("SELECT COUNT(DISTINCT folder) FROM bench").fetchone()[0]           # one folder per attempt
    graded = sum(r.get("grade_usd") or 0 for r in bench_rows())
    return (f"; bench: {count} sessions in {runs} runs, {(tokens or 0) / 1e6:.1f}M tokens, ${usd or 0:.2f}"
            + (f" + ${graded:.2f} grading" if graded else "") + (f" ({unpriced} calls unpriced)" if unpriced else ""))


def status() -> str:
    if not (AP / "logs" / "harness.db").exists():
        return "harness log: nothing collected yet"
    with closing(connect()) as db:
        count = lambda table: db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]
        meta = dict(db.execute("SELECT key, value FROM meta"))
        when = meta.get("last_collect")
        age = f"{(datetime.now(timezone.utc) - datetime.fromisoformat(when.replace('Z', '+00:00'))).total_seconds() / 60:.0f} min ago" if when else "never"
        bad = int(meta.get("last_failed") or 0)
        return (f"harness log: {count('sessions')} sessions, {count('calls')} calls, {count('tools')} tool calls, "
                f"{count('qa')} Q&A, {count('phases')} phases, {count('summaries')} summaries; collected {age}"
                + bench_line(db)
                + (f"; {bad} file(s) FAILED" if bad else ""))


def main(argv: list[str]) -> int:
    if argv[:1] == ["collect"]:
        return collect("--all" in argv)
    if argv[:1] == ["status"]:
        print(status())
        return 0
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
