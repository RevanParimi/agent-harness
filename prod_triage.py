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
  * the witness (SA-042, owner 9 Dec 2026): Healthchecks.io checks that are down, with the body
    of their last failure ping (e.g. "partial:reviews 42/43"), read with the read-only API key in
    ~/.hc_api_key. A job that never ran sends no app alert; only the witness sees it.
Each cause gets a fingerprint. One not seen before, one back after 3 quiet days, one no phase
has marked handled yet, and an alert or witness that comes again with a different text after it
was handled (8 Dec "1/43" was FIX-059; 9 Dec "42/43" is what is left, owner 9 Dec 2026) go into triage-for-handoff.md, which the next phase works (protocol.md):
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
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

AP = Path(__file__).resolve().parent
REPO = Path(os.environ.get("AUTOPILOT_REPO", "/home/coder/project/StockAgent"))
RAILWAY = os.environ.get("AUTOPILOT_RAILWAY", "/home/coder/.local/bin/railway")
DIR = AP / "triage"
SEEN = DIR / "seen.json"
LAST = DIR / "last_run.json"
RUNS = DIR / "runs.jsonl"              # one line per successful read: the observations' history
OBS = DIR / "observations.json"        # detected, tasks, resolved: what a dashboard reads
VERIFY_RUNS = 3         # a cause with a task is resolved after this many good reads without it
STILL_DAYS = 3          # a cause with a task still seen this long after it was handled: shown again
PENDING = AP / "triage-for-handoff.md"
IST = timezone(timedelta(hours=5, minutes=30))
QUIET_DAYS = 3          # a handled cause back after this many quiet days is shown again
MAX_HOURS = 48          # never read further back than this
LIMIT_S = int(os.environ.get("AUTOPILOT_TRIAGE_LIMIT_S", "150"))
MAX_CAUSES = 30         # at most this many causes go to a phase a day; the rest are counted
HC_KEY = Path(os.environ.get("AUTOPILOT_HC_KEY_FILE", str(Path.home() / ".hc_api_key")))
HC_API = "https://healthchecks.io/api/v3"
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


def witness() -> list[dict]:
    """Healthchecks.io checks that are down, read-only. Raises when it cannot read them."""
    if not HC_KEY.exists():
        raise RuntimeError(f"no key at {HC_KEY}")
    key = HC_KEY.read_text().strip()

    def get(url: str) -> bytes:
        req = urllib.request.Request(url, headers={"X-Api-Key": key})
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.read()

    out = []
    for c in json.loads(get(HC_API + "/checks/")).get("checks", []):
        if c.get("status") != "down":
            continue
        ping, body = {}, ""
        if c.get("uuid"):
            pings = json.loads(get(f"{HC_API}/checks/{c['uuid']}/pings/")).get("pings", [])
            ping = pings[0] if pings else {}
            if ping.get("type") == "fail" and ping.get("body_url"):
                body = get(ping["body_url"])[:300].decode(errors="replace")
        out.append({"name": c.get("name", "?"), "schedule": c.get("schedule"), "tz": c.get("tz"),
                    "last_ping": c.get("last_ping"), "ping_type": ping.get("type"),
                    "body": " ".join(body.split())[:200]})
    return out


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
    try:
        down = witness()
    except Exception as e:  # the witness is one sensor: its failure is a note, never the triage's
        down = []
        data.setdefault("notes", []).append(f"witness unreadable: {type(e).__name__}: {str(e)[:120]}")

    seen = load(SEEN, {})
    causes = []
    for a in data.get("alerts", []):
        # An alert is read by its day, so the next read can meet it again: count it once.
        if a.get("date") in seen.get(fp("alert", a["kind"]), {}).get("dates", []):
            continue
        causes.append({"fp": fp("alert", a["kind"]), "source": "ops alert",
                       "label": f"{a['kind']} ({a.get('severity')}, delivered={a.get('delivered')})",
                       "count": 1, "date": a.get("date"), "text": a.get("text") or "",
                       "detail": " ".join(str(a["raw_head"]).split())})
    for w in down:
        day = (datetime.fromisoformat(w["last_ping"]).astimezone(IST).date().isoformat()
               if w.get("last_ping") else today)
        if day in seen.get(fp("witness", w["name"]), {}).get("dates", []):
            continue
        how = (f"its last ping was a failure: {w['body'] or '(no body)'}" if w.get("ping_type") == "fail"
               else "no ping in time: the job did not run, or did not report")
        causes.append({"fp": fp("witness", w["name"]), "source": "witness",
                       "label": f"{w['name']} down (Healthchecks)", "count": 1, "date": day,
                       "text": w.get("body") or how,
                       "detail": f"{how} (last ping {w.get('last_ping') or 'never'}; schedule "
                                 f"{w.get('schedule')} {w.get('tz')})"})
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
        if c.get("text"):
            m["text"] = c["text"]                # the latest
        if c.get("date"):
            m.setdefault("dates", set()).add(c["date"])
    pending = []
    for c in sorted(merged.values(), key=lambda c: -c["count"]):
        s = seen.get(c["fp"])
        if s is None:
            c["why"] = "new"
        elif not s.get("handled"):
            c["why"] = "not yet handled"
        elif (datetime.fromisoformat(today) - datetime.fromisoformat(s["last"])).days > QUIET_DAYS:
            c["why"] = f"back after {s['last']} (handled as {s['handled']})"
        elif (s["handled"] != "noise"
              and days_between(s.get("handled_on"), today) >= STILL_DAYS
              and days_between(s.get("resurfaced_on"), today) >= STILL_DAYS):
            c["why"] = (f"still seen {days_between(s.get('handled_on'), today)} days after it was "
                        f"handled as {s['handled']}: is the fix deployed, and does it work?")
        elif (c["source"] in ("ops alert", "witness") and s["handled"] != "noise"
              and c.get("text") and c["text"] != s.get("text")):
            c["why"] = (f"came again with a different text after it was handled as {s['handled']} "
                        f"on {s.get('handled_on')}: a cause left over, or a new one?")
        else:
            c["why"] = ""
        if c["why"]:
            pending.append(c)
        s = seen.setdefault(c["fp"], {"first": today, "handled": "", "source": c["source"],
                                      "label": c["label"]})
        if s.get("last") != today:
            s["days"] = s.get("days", 0) + 1
        s["last"] = today
        s["total"] = s.get("total", 0) + c["count"]
        if c.get("text"):
            s["text"] = c["text"][:600]
        if c.get("dates"):
            s["dates"] = sorted(set(s.get("dates", [])) | c["dates"])[-10:]
        if c["why"].startswith("back after"):
            s["handled"] = ""
            s.pop("resolved_on", None)
        if c["why"].startswith("still seen"):
            s["resurfaced_on"] = today
    save(SEEN, seen)
    with RUNS.open("a") as fh:
        fh.write(json.dumps({"day": today, "until_utc": now.isoformat(),
                             "alerts": len(data.get("alerts", [])),
                             "error_rows": data.get("error_rows"), "causes": len(merged),
                             "new": sum(c["why"] == "new" for c in merged.values()),
                             "pending": len(pending)}) + "\n")
    obs = observe()

    window = (f"{since.astimezone(IST):%d %b %H:%M} to {now.astimezone(IST):%d %b %H:%M} IST")
    lines = [f"# Production triage {today} ({window})", "",
             "Read-only, at the owner's word (8 Dec 2026; CLAUDE.md section 9): ops alerts sent, "
             "app_logs rows at ERROR or CRITICAL, and the witness's checks that are down. Nothing "
             "written, sent or spent in production.",
             "", f"- ops alerts: {len(data.get('alerts', []))}; other alerts (counts only): "
             f"{json.dumps(data.get('other_alerts', {}))}",
             f"- ERROR/CRITICAL rows: {data.get('error_rows', '?')} in {len(data.get('errors', []))} groups",
             f"- witness checks down: {len(down)}",
             f"- causes to work: {len(pending)}",
             f"- so far: {obs['totals']['detected']} causes detected, {obs['totals']['tasks']} "
             f"with a task, {obs['totals']['resolved']} resolved, {obs['totals']['open']} not yet "
             f"worked, {obs['totals']['noise']} noise"]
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


def days_between(a: str | None, b: str) -> int:
    """Whole days from IST date a to b; a large number when a is unset."""
    if not a:
        return 10 ** 6
    return (datetime.fromisoformat(b) - datetime.fromisoformat(a)).days


def runs() -> list[dict]:
    out = []
    try:
        for line in RUNS.read_text().splitlines():
            try:
                out.append(json.loads(line))
            except ValueError:
                continue
    except OSError:
        pass
    return out


def observe() -> dict:
    """Observations for a dashboard (owner, 8 Dec 2026: how many detected, what they are, which
    tasks were created, how many are resolved). Status per cause:
      open      no phase has worked it yet
      noise     worked, judged not a defect
      task      a task (story or BACKLOG entry) holds it, and it was seen within the last
                VERIFY_RUNS good reads
      resolved  a task holds it and VERIFY_RUNS good reads since it was last seen did not see it
                (absence counts only while the reads go on; a failed read is no evidence)
    Writes triage/observations.json and returns it."""
    seen, history = load(SEEN, {}), runs()
    causes, tasks = [], {}
    for f, s in sorted(seen.items(), key=lambda kv: kv[1].get("first", "")):
        h = s.get("handled", "")
        after = [r["day"] for r in history if r.get("day", "") > s.get("last", "")]
        if not h:
            status = "open"
        elif h == "noise":
            status = "noise"
        elif len(after) >= VERIFY_RUNS:
            status = "resolved"
            s["resolved_on"] = after[VERIFY_RUNS - 1]
        else:
            status = "task"
        if h and h != "noise":
            tasks.setdefault(h, []).append(f)
        causes.append({"fp": f, "status": status, "source": s.get("source"),
                       "label": s.get("label"), "first": s.get("first"), "last": s.get("last"),
                       "days_seen": s.get("days"), "total": s.get("total"), "task": h or None,
                       "handled_on": s.get("handled_on"), "resolved_on": s.get("resolved_on")})
    count = lambda st: sum(c["status"] == st for c in causes)
    obs = {"generated": now_ist().isoformat(timespec="minutes"),
           "totals": {"detected": len(causes), "open": count("open"), "tasks": len(tasks),
                      "with_task": count("task") + count("resolved"), "resolved": count("resolved"),
                      "noise": count("noise"), "reads": len(history)},
           "tasks": {k: v for k, v in sorted(tasks.items())},
           "causes": causes,
           "reads": history[-30:]}
    DIR.mkdir(exist_ok=True)
    save(OBS, obs)
    return obs


def print_report() -> int:
    o = observe()
    t = o["totals"]
    print(f"Production triage, {t['reads']} good read(s): {t['detected']} causes detected · "
          f"{t['tasks']} task(s) created for {t['with_task']} · {t['resolved']} resolved · "
          f"{t['open']} not yet worked · {t['noise']} noise")
    for c in o["causes"]:
        print(f"  {c['status']:<8} {c['fp']}  {c['task'] or '-':<9} {c['label']}  "
              f"(first {c['first']}, last {c['last']}, {c['total'] or '?'} seen)")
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
    observe()
    print(f"marked {len(pairs) // 2} handled")
    return 0


def status_line() -> str:
    last = load(LAST, {})
    open_ = [k for k, v in load(SEEN, {}).items() if not v.get("handled")]
    t = load(OBS, {}).get("totals", {})
    tally = (f" · {t.get('detected', 0)} detected, {t.get('tasks', 0)} tasks, "
             f"{t.get('resolved', 0)} resolved" if t else "")
    return (f"triage: last run {last.get('day', 'never')}, {len(open_)} cause(s) not yet handled{tally}"
            + (f"; {PENDING.name} waits for a phase" if PENDING.exists() else ""))


def main(argv: list[str]) -> int:
    if argv[:1] == ["--handled"]:
        if argv[1:2] == ["triage-failed"]:
            return 0
        return handled(argv[1:])
    if argv[:1] == ["--report"]:
        return print_report()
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
