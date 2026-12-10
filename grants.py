#!/usr/bin/env python3
"""The owner's grants clean themselves up (owner, 10 Dec 2026: "it shouldn't be a static thing ...
it should handle itself").

CLAUDE.md section 9 is read by every session, so a finished grant there costs tokens and can mislead.
Each bullet ends with one tag:
  [standing]                    a rule; never moved
  [until: FIX-1, PR-2]          open until every task named is `done` in STATE.json on main
  [until: 2026-12-14]           open to the end of that day (IST)
  [done: what shows it]         a session closed it by hand
A finished bullet moves word for word to CLAUDE-archive.md, with what finished it. An id STATE does
not know counts as open, never as done; a bullet without a tag stays and is reported. Any doubt (no
section, STATE unreadable) changes nothing. evening.py runs `tidy` with the harness log.

  grants.py tidy      move what is finished
  grants.py status    one line
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

AP = Path(__file__).resolve().parent
CLAUDE_MD = Path(os.environ.get("AUTOPILOT_CLAUDE_MD", "/home/coder/project/CLAUDE.md"))
ARCHIVE = AP / "CLAUDE-archive.md"
REPO = Path(os.environ.get("AUTOPILOT_REPO", "/home/coder/project/StockAgent"))
STATE = "docs/planning/PI-2026-09/STATE.json"
IST = timezone(timedelta(hours=5, minutes=30))
TAG = re.compile(r"\[(standing|until|done)(?::\s*([^\]]+))?\]\s*\Z")


def statuses() -> dict[str, str]:
    """Task id to status as main holds it: a story branch may call itself done before its review."""
    r = subprocess.run(["git", "-C", str(REPO), "show", f"main:{STATE}"], capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise RuntimeError("STATE.json on main is unreadable")
    return {t["id"]: t["status"] for t in json.loads(r.stdout)["tasks"]}


def split(text: str) -> tuple[str, list[str], str]:
    """(everything before the first bullet of section 9, its bullets, the sections after it)"""
    start = re.search(r"(?m)^## 9\. .*$", text)
    if not start:
        raise RuntimeError("CLAUDE.md has no section 9")
    after = re.search(r"(?m)^## ", text[start.end():])
    end = start.end() + after.start() if after else len(text)
    parts = re.split(r"(?m)^(?=- )", text[start.start():end])
    return text[:start.start()] + parts[0], parts[1:], text[end:]


def finished(bullet: str, status: dict[str, str], today: str) -> str | None:
    """What shows this grant is finished, or None while it is open, standing or untagged."""
    tag = TAG.search(bullet.rstrip())
    if not tag or tag[1] == "standing" or not tag[2]:
        return None
    if tag[1] == "done":
        return tag[2].strip()
    names = [n.strip() for n in tag[2].split(",") if n.strip()]
    for name in names:
        if re.fullmatch(r"\d{4}-\d\d-\d\d", name):
            if today <= name:
                return None
        elif status.get(name) != "done":
            return None
    return f"{', '.join(names)}: done or past" if names else None


def replace(path: Path, text: str) -> None:
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text)
    if path.exists():
        os.chmod(tmp, path.stat().st_mode & 0o777)
    tmp.replace(path)


def tidy() -> str:
    text = CLAUDE_MD.read_text()
    head, bullets, rest = split(text)
    today = datetime.now(IST).date().isoformat()
    status = statuses()
    moved = [(b, why) for b in bullets if (why := finished(b, status, today))]
    if moved:
        archive = ARCHIVE.read_text() if ARCHIVE.exists() else "# CLAUDE.md's finished grants, word for word\n"
        for bullet, why in moved:
            archive = archive.rstrip("\n") + f"\n\n## Moved {today} by grants.py\n\nFinished: {why}.\n\n{bullet.rstrip()}\n"
        replace(ARCHIVE, archive)              # first: a cut between the two leaves a double, never a loss
        gone = [b for b, _ in moved]
        kept = "".join(b for b in bullets if b not in gone)
        if CLAUDE_MD.read_text() != text:
            return "CLAUDE.md changed meanwhile; next time"
        replace(CLAUDE_MD, head + kept + rest)
    return f"{len(moved)} finished grant(s) moved to the archive"


def status_line() -> str:
    _, bullets, _ = split(CLAUDE_MD.read_text())
    kinds = [t[1] if (t := TAG.search(b.rstrip())) else "untagged" for b in bullets]
    untagged = kinds.count("untagged")
    return (f"grants: {kinds.count('standing')} standing, {kinds.count('until')} open"
            + (f"; {untagged} WITHOUT A TAG (they never clean up)" if untagged else ""))


def main(argv: list[str]) -> int:
    try:
        if argv[:1] == ["tidy"]:
            print(tidy())
        elif argv[:1] == ["status"]:
            print(status_line())
        else:
            print(__doc__)
            return 2
        return 0
    except (OSError, RuntimeError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        print(f"grants: nothing changed ({type(exc).__name__}: {str(exc)[:120]})")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
