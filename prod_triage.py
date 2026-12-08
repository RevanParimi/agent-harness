#!/usr/bin/env python3
"""Daily production triage (owner, 8 Dec 2026: "Add alert to one of the daily scheduler ... we
need to be careful with the rest of the alerts as well. Also we need to read the errors in
production logs ... read only error logs").

Once an IST day, read production, read-only, through the Railway CLI:
  * the ops alerts the app sent since the last triage (data/delivery/alerts_sent.jsonl), all
    kinds; the text only of ops alerts (no symbol, no advice row), counts only for the rest, which
    can name a member's holdings;
  * the ERROR and CRITICAL rows of app_logs (data/telemetry.db, the app's own level, opened
    mode=ro), grouped by logger and a normalised template. WARNING and INFO are not read.
Each cause gets a fingerprint. One not seen before, one back after 3 quiet days, and one no phase
has marked handled yet go into triage-for-handoff.md, which the next phase works (protocol.md):
find the cause, then a BACKLOG entry, a fix story, or "noise", and `--handled FP ID`.

Writes only under autopilot/: triage/<date>.md, triage/seen.json, triage/last_run.json and
triage-for-handoff.md. Never writes, sends or spends anything in production; no secrets printed.

  prod_triage.py               once a day (a second run that day says what is pending)
  prod_triage.py --force       run again now
  prod_triage.py --handled FP ID [FP ID ...]   a phase marks causes handled (ID, or "noise")
  prod_triage.py --status      one line: last run, pending causes
"""
from __future__ import annotations

import base64
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

AP = Path(__file__).resolve().parent
REPO = Path(os.environ.get("AUTOPILOT_REPO", "/home/coder/project/StockAgent"))
RAILWAY = os.environ.get("AUTOPILOT_RAILWAY", "/home/coder/.local/bin/railway")
DIR = AP / "triage"
SEEN = DIR / "seen.json"
LAST = DIR / "last_run.json"
PENDING = AP / "triage-for-handoff.md"
IST = timezone(timedelta(hours=5, minutes=30))
QUIET_DAYS = 3          # a handled cause back after this many quiet days is shown again
MAX_HOURS = 48          # never read further back than this
LIMIT_S = int(os.environ.get("AUTOPILOT_TRIAGE_LIMIT_S", "150"))
MAX_CAUSES = 30         # at most this many causes go to a phase a day; the rest are counted
MAX_ROWS = 200000       # ERROR rows read at most per run (owner, 8 Dec: never whole logs to a model)

# Runs in production under `python -B -`: standard library only, no product module (BACKLOG
# B-41), logging off, SQLite read-only, prints one JSON line.
PROBE = r'''
import json, logging, os, re, sqlite3, sys
logging.disable(logging.CRITICAL)
SINCE = "__SINCE__"            # UTC ISO
SINCE_DAY = "__SINCE_DAY__"    # IST date of SINCE
OPS = re.compile(r"^(job_|watchdog_|llm_|provider_budget_|preopen_|ops_|error_|delivery_|outbox_)")
out = {"alerts": [], "other_alerts": {}, "errors": [], "notes": []}
def norm(s):
    s = re.sub(r"[\w.+-]+@[\w-]+\.[\w.]+", "<email>", s)
    s = re.sub(r"\b[0-9a-f]{8}-[0-9a-f-]{27,}\b", "<id>", s)
    s = re.sub(r"\b[0-9a-f]{12,}\b", "<id>", s)
    s = re.sub(r"\d+(\.\d+)?", "#", s)
    return s
ap = os.path.join("data", "delivery", "alerts_sent.jsonl")
try:
    seen = {}
    with open(ap, encoding="utf-8") as fh:
        for line in fh:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if str(r.get("date", "")) < SINCE_DAY:
                continue
            kind = str(r.get("kind", "?"))
            ops = OPS.match(kind) or (not r.get("symbol") and not r.get("advice_ref"))
            if not ops:
                out["other_alerts"][kind] = out["other_alerts"].get(kind, 0) + 1
                continue
            key = (r.get("date"), kind)
            if key in seen:              # the same alert to each member: once
                continue
            seen[key] = 1
            msg = " ".join(str(r.get(k) or "") for k in ("title", "headline", "message")).strip()
            out["alerts"].append({"date": r.get("date"), "kind": kind,
                                  "severity": r.get("severity"), "delivered": r.get("delivered"),
                                  "text": norm(msg)[:600], "raw_head": msg[:400]})
except FileNotFoundError:
    out["notes"].append("no alerts_sent.jsonl")
except Exception as e:
    out["notes"].append("alerts unreadable: " + type(e).__name__)
db = os.environ.get("TELEMETRY_DB_PATH") or os.path.join("data", "telemetry.db")
try:
    con = sqlite3.connect("file:" + db + "?mode=ro", uri=True, timeout=10)
    rows = con.execute(
        "SELECT ts, level, logger, message, ticker FROM app_logs "
        "WHERE ts >= ? AND level IN ('ERROR','CRITICAL') ORDER BY ts LIMIT __MAX_ROWS__",
        (SINCE,)).fetchall()
    if len(rows) >= __MAX_ROWS__:
        out["notes"].append("ERROR rows capped at __MAX_ROWS__: more were logged")
    groups = {}
    for ts, level, logger, msg, ticker in rows:
        first = (msg or "").splitlines()[0] if msg else ""
        exc = re.findall(r"^(\w+(?:\.\w+)*(?:Error|Exception|Exit|Interrupt))\b", msg or "", re.M)
        t = norm(first)
        t = re.sub(r"\b[A-Z][A-Z0-9&-]{2,}\b", "<T>", t)
        t = re.sub(r"'[^']*'|\"[^\"]*\"", "'…'", t)[:200]
        if exc:
            t += " | " + exc[-1]
        g = groups.setdefault((logger, t), {"logger": logger, "level": level, "template": t,
                                            "count": 0, "first": ts, "last": ts, "tickers": set(),
                                            "sample": norm(first)[:300]})
        g["count"] += 1; g["last"] = ts
        if ticker:
            g["tickers"].add(ticker)
    for g in groups.values():
        g["tickers"] = len(g["tickers"])
        out["errors"].append(g)
    out["errors"].sort(key=lambda g: -g["count"])
    out["error_rows"] = len(rows)
except Exception as e:
    out["notes"].append("app_logs unreadable: " + type(e).__name__)
print("TRIAGE_JSON " + json.dumps(out, default=str))
'''


def now_ist() -> datetime:
    return datetime.now(IST)


def load(p: Path, default):
    try:
        return json.loads(p.read_text())
    except (OSError, ValueError):
        return default


def save(p: Path, obj) -> None:
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=1, sort_keys=True))
    tmp.replace(p)


def fp(*parts: str) -> str:
    import hashlib
    return hashlib.sha1("|".join(parts).encode()).hexdigest()[:10]


def probe(since_utc: datetime) -> dict:
    code = (PROBE.replace("__SINCE__", since_utc.isoformat())
            .replace("__SINCE_DAY__", since_utc.astimezone(IST).date().isoformat())
            .replace("__MAX_ROWS__", str(MAX_ROWS)))
    b64 = base64.b64encode(code.encode()).decode()
    cmd = [RAILWAY, "ssh", f"echo {b64} | base64 -d | (cd /app && python -B -)"]
    r = subprocess.run(cmd, cwd=REPO, capture_output=True, text=True, timeout=LIMIT_S)
    for line in r.stdout.splitlines():
        if line.startswith("TRIAGE_JSON "):
            return json.loads(line[len("TRIAGE_JSON "):])
    tail = (r.stderr or r.stdout).strip().splitlines()[-1:] or ["no output"]
    raise RuntimeError(f"probe gave no result (exit {r.returncode}): {tail[0][:200]}")


def railway_target_ok() -> str | None:
    r = subprocess.run([RAILWAY, "status"], cwd=REPO, capture_output=True, text=True, timeout=60)
    if "responsible-motivation" in r.stdout:
        return "railway status names responsible-motivation: stopped (CLAUDE.md section 6)"
    if "carefree-renewal" not in r.stdout:
        return "railway status does not name carefree-renewal: stopped"
    return None


def run(force: bool) -> int:
    DIR.mkdir(exist_ok=True)
    today = now_ist().date().isoformat()
    last = load(LAST, {})
    if last.get("day") == today and not force:
        print(status_line())
        return 0
    bad = railway_target_ok()
    if bad:
        report_failure(bad)
        print(f"triage not run: {bad}")
        return 2
    now = datetime.now(timezone.utc)
    since = now - timedelta(hours=24)
    if last.get("until_utc"):
        since = max(datetime.fromisoformat(last["until_utc"]), now - timedelta(hours=MAX_HOURS))
    data = probe(since)

    seen = load(SEEN, {})
    causes = []
    for a in data.get("alerts", []):
        causes.append({"fp": fp("alert", a["kind"]), "source": "ops alert",
                       "label": f"{a['kind']} ({a.get('severity')}, delivered={a.get('delivered')})",
                       "count": 1, "detail": " ".join(str(a["raw_head"]).split())})
    for e in data.get("errors", []):
        causes.append({"fp": fp("error", e["logger"], e["template"]), "source": "ERROR log",
                       "label": f"{e['level']} {e['logger']}",
                       "count": e["count"],
                       "detail": f"{' '.join(e['sample'].split())} (template: {e['template']}; {e['count']} rows, "
                                 f"{e['tickers']} tickers, {e['first'][:16]} to {e['last'][:16]} UTC)"})
    merged: dict[str, dict] = {}
    for c in causes:
        m = merged.setdefault(c["fp"], dict(c, count=0))
        m["count"] += c["count"]
    pending = []
    for c in sorted(merged.values(), key=lambda c: -c["count"]):
        s = seen.get(c["fp"])
        if s is None:
            c["why"] = "new"
        elif not s.get("handled"):
            c["why"] = "not yet handled"
        elif (datetime.fromisoformat(today) - datetime.fromisoformat(s["last"])).days > QUIET_DAYS:
            c["why"] = f"back after {s['last']} (handled as {s['handled']})"
        else:
            c["why"] = ""
        if c["why"]:
            pending.append(c)
        s = seen.setdefault(c["fp"], {"first": today, "handled": "", "source": c["source"],
                                      "label": c["label"]})
        s["last"] = today
        if c["why"].startswith("back after"):
            s["handled"] = ""
    save(SEEN, seen)

    window = (f"{since.astimezone(IST):%d %b %H:%M} to {now.astimezone(IST):%d %b %H:%M} IST")
    lines = [f"# Production triage {today} ({window})", "",
             "Read-only, at the owner's word (8 Dec 2026; CLAUDE.md section 9): ops alerts sent, "
             "and app_logs rows at ERROR or CRITICAL. Nothing written, sent or spent in production.",
             "", f"- ops alerts: {len(data.get('alerts', []))}; other alerts (counts only): "
             f"{json.dumps(data.get('other_alerts', {}))}",
             f"- ERROR/CRITICAL rows: {data.get('error_rows', '?')} in {len(data.get('errors', []))} groups",
             f"- causes to work: {len(pending)}"]
    lines += [f"- note: {n}" for n in data.get("notes", [])]
    if any("unreadable" in n or "no alerts_sent" in n or "capped" in n for n in data.get("notes", [])):
        lines.append("- **the read was partial (see the notes): find out why, as a cause of its own**")
    lines += ["", "## Causes to work", ""]
    if len(pending) > MAX_CAUSES:
        lines.append(f"- {len(pending) - MAX_CAUSES} more cause(s) with fewer rows are left for "
                     f"tomorrow's list (the {MAX_CAUSES} largest are here)")
    for c in pending[:MAX_CAUSES]:
        lines.append(f"- `{c['fp']}` · {c['source']} · {c['label']} · x{c['count']} · {c['why']}\n"
                     f"  {c['detail']}")
    known = [c for c in merged.values() if not c["why"]]
    if known:
        lines += ["", "## Known and handled (seen again)", ""]
        lines += [f"- `{c['fp']}` · {c['label']} · x{c['count']} · {seen[c['fp']]['handled']}"
                  for c in known]
    report = "\n".join(lines) + "\n"
    (DIR / f"{today}.md").write_text(report)
    if pending:
        with PENDING.open("a") as fh:
            fh.write(report.split("## Known and handled")[0] + "\n")
    save(LAST, {"day": today, "until_utc": now.isoformat(), "pending": len(pending),
                "alerts": len(data.get("alerts", [])), "error_rows": data.get("error_rows")})
    print(f"triage {today}: {len(data.get('alerts', []))} ops alerts, "
          f"{data.get('error_rows', '?')} error rows; {len(pending)} cause(s) to work"
          + (f" -> {PENDING}" if pending else ""))
    return 0


def report_failure(reason: str) -> None:
    """A triage that cannot read production is a cause too, and a loud one: production may be
    down, or the CLI logged out. Once an IST day into the hand-off; the day is not marked run,
    so the next phase tries again."""
    DIR.mkdir(exist_ok=True)
    today = now_ist().date().isoformat()
    last = load(LAST, {})
    if last.get("failed_day") == today:
        return
    with PENDING.open("a") as fh:
        fh.write(f"# Production triage {today}: COULD NOT READ PRODUCTION\n\n"
                 f"- `triage-failed` · {reason}\n"
                 "  Check, read-only: the app's /health, `railway status` and the deploy. If the "
                 "app is down, that is a P0 cause; if the CLI needs a login, push \"Needs you: "
                 "railway login\" (CLAUDE.md section 6). Then `autopilot.sh triage --force`.\n\n")
    last["failed_day"] = today
    save(LAST, last)


def handled(pairs: list[str]) -> int:
    if len(pairs) % 2:
        print("give pairs: FP ID")
        return 1
    seen = load(SEEN, {})
    for f, i in zip(pairs[::2], pairs[1::2]):
        if f not in seen:
            print(f"unknown fingerprint {f}")
            return 1
        seen[f]["handled"] = i
        seen[f]["handled_on"] = now_ist().date().isoformat()
    save(SEEN, seen)
    print(f"marked {len(pairs) // 2} handled")
    return 0


def status_line() -> str:
    last = load(LAST, {})
    open_ = [k for k, v in load(SEEN, {}).items() if not v.get("handled")]
    return (f"triage: last run {last.get('day', 'never')}, {len(open_)} cause(s) not yet handled"
            + (f"; {PENDING.name} waits for a phase" if PENDING.exists() else ""))


def main(argv: list[str]) -> int:
    if argv[:1] == ["--handled"]:
        if argv[1:2] == ["triage-failed"]:
            return 0
        return handled(argv[1:])
    if argv[:1] == ["--status"]:
        print(status_line())
        return 0
    try:
        return run("--force" in argv)
    except Exception as exc:  # say why, loudly, but never break the runner
        reason = f"{type(exc).__name__}: {str(exc)[:200]}"
        try:
            report_failure(reason)
        except OSError:
            pass
        print(f"triage failed: {reason}")
        return 3


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
