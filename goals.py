#!/usr/bin/env python3
"""Two goals, measured once a week in the evening loop's Sunday slot (CI-1, part 3).

  pages   GET /portfolio and GET /ui/bootstrap answer in under 500 ms: every request of the last 7 days
  ci      main's runs on GitHub take under 5 minutes: the p90 of the last 7 days

It only measures. A goal missed is one line in the inbox, said again only after it was met in between, and
no code changes by itself. Production is read as the triage reads it (prod_triage.http_read: method, path,
status, duration and time; read-only), GitHub without a token.

  goals.py            measure, tell the inbox
  goals.py --look     measure and print; write nothing
  goals.py --if-due   for evening.py: once a week, from Sunday 18:30 IST
"""
from __future__ import annotations

import importlib.util
import json
import math
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

AP = Path(__file__).resolve().parent
sys.path.insert(0, str(AP))

import prod_triage  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))
PAGES = ("/portfolio", "/ui/bootstrap")
PAGE_LIMIT_MS = 500
CI_LIMIT_MIN = 5
DAYS = 7


def github_check():
    spec = importlib.util.spec_from_file_location(
        "check_github_ci", prod_triage.REPO / "scripts" / "ci" / "check_github_ci.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def pages(records: list[dict], now: datetime) -> tuple[bool | None, str]:
    """(missed, what was seen); None when there was no open to judge."""
    since = (now.astimezone(timezone.utc) - timedelta(days=DAYS)).strftime("%Y-%m-%dT%H:%M:%S")
    opens = [r for r in records if r["method"] == "GET" and r["path"] in PAGES and r["t"] >= since]
    took = [r["ms"] for r in opens if r["status"] == 200]
    other = len(opens) - len(took)
    left_out = f"; {other} not answered 200 left out" if other else ""
    if not took:
        return None, f"pages: no open in 7 days{left_out}"
    slow = sum(ms >= PAGE_LIMIT_MS for ms in took)
    return slow > 0, (f"pages: {slow} of {len(took)} opens of Portfolio or Today took {PAGE_LIMIT_MS} ms "
                      f"or more (slowest {max(took)} ms){left_out}")


def ci(runs: list[dict], now: datetime) -> tuple[bool | None, str]:
    """(missed, what was seen) from GitHub's list of the workflow's runs on main."""
    since = now.astimezone(timezone.utc) - timedelta(days=DAYS)

    def at(text: str) -> datetime:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))

    # a re-run keeps the first run's creation time: its length is not one run's
    minutes = sorted((at(r["updated_at"]) - at(r["created_at"])).total_seconds() / 60 for r in runs
                     if r.get("conclusion") in ("success", "failure") and r.get("run_attempt", 1) == 1
                     and at(r["created_at"]) >= since)
    if not minutes:
        return None, "ci: no run in 7 days"
    p90 = minutes[math.ceil(0.9 * len(minutes)) - 1]
    return p90 >= CI_LIMIT_MIN, f"ci: p90 {p90:.1f} min over {len(minutes)} run(s), goal under {CI_LIMIT_MIN}"


def measure(now: datetime) -> tuple[dict[str, tuple[bool | None, str]], list[str]]:
    """Each goal that could be read, and what could not be."""
    found, unread = {}, []
    try:
        bad = prod_triage.railway_target_ok()
        if bad:
            raise RuntimeError(bad)
        records, notes = prod_triage.http_read(now - timedelta(days=DAYS), days=DAYS, now=now)
        missed, said = pages(records, now)
        partial = [n for n in notes if "partial" in n]
        # a slow open in the part that was read is a miss; no slow one in a part proves nothing
        found["pages"] = (None if partial and missed is False else missed), said
        unread += partial
    except Exception as exc:  # swallow-ok: said below, and the exit code is not 0
        unread.append(f"pages not read ({type(exc).__name__}: {str(exc)[:160]})")
    try:
        check = github_check()
        slug = check.slug_of(check.git("remote", "get-url", "origin"))
        listed = check.fetch_json(f"{check.API}/{slug}/actions/workflows/ci.yml/runs?branch=main&per_page=100")
        found["ci"] = ci(listed["workflow_runs"], now)
    except Exception as exc:  # swallow-ok: said below, and the exit code is not 0
        unread.append(f"ci not read ({type(exc).__name__}: {str(exc)[:160]})")
    return found, unread


def sunday(now: datetime) -> datetime:
    """The last Sunday 18:30 that has passed."""
    last = now.replace(hour=18, minute=30, second=0, microsecond=0) - timedelta(days=(now.weekday() + 1) % 7)
    return last if last <= now else last - timedelta(days=7)


def state() -> dict:
    try:
        held = json.loads((AP / "flags" / "goals.json").read_text())
        return held if isinstance(held, dict) else {}
    except (OSError, ValueError):
        return {}


def run(now: datetime, look: bool = False) -> tuple[int, str]:
    found, unread = measure(now)
    said = "; ".join([text for _, text in found.values()] + unread) or "nothing read"
    rc = 1 if unread else 0
    if look:
        return rc, said
    held = state()
    told = set(held.get("missed", []))
    new = [text for name, (missed, text) in found.items() if missed and name not in told]
    told = (told | {n for n, (m, _) in found.items() if m}) - {n for n, (m, _) in found.items() if m is False}
    inbox, flag = AP / "INBOX.md", AP / "flags" / "goals.json"
    try:
        if new:
            text = inbox.read_text()
            if "## New\n" not in text:
                return 1, f"not told: {inbox} has no '## New' line"
            line = (f"- (weekly goals) **A goal is missed:** {'; '.join(new)}. Only a measure: if no task is open "
                    "for it, file one; change nothing otherwise.\n")
            inbox.write_text(text.replace("## New\n", f"## New\n\n{line}", 1))
        flag.parent.mkdir(exist_ok=True)
        # the week is done only when both were read: an unread one is tried again the next day
        week = f"{sunday(now):%Y-%m-%d}" if not unread else held.get("week", "")
        tmp = flag.with_suffix(".tmp")
        tmp.write_text(json.dumps({"week": week, "missed": sorted(told), "tried": f"{now:%Y-%m-%d}"}, indent=1))
        tmp.replace(flag)
        with (AP / "autopilot.log").open("a") as fh:
            fh.write(f"{now:%Y-%m-%d %H:%M} IST  weekly goals: {said}\n")
    except OSError as exc:
        return 1, f"not told: what it measured cannot be written ({type(exc).__name__} under {AP})"
    return rc, said


def main(argv: list[str], now: datetime | None = None) -> int:
    now = now or datetime.now(IST)
    if argv not in ([], ["--look"], ["--if-due"]):
        print("goals.py, goals.py --look or goals.py --if-due")
        return 2
    # once a day at most: the evening loop asks every half hour, and a read can fail all week
    held = state() if argv == ["--if-due"] else {}
    if held and (str(held.get("week", "")) >= f"{sunday(now):%Y-%m-%d}" or held.get("tried") == f"{now:%Y-%m-%d}"):
        return 0
    rc, said = run(now, look=argv == ["--look"])
    print(said)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
