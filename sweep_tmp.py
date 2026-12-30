#!/usr/bin/env python3
"""The daily sweep of /tmp (owner, 30 Dec 2026: "Things like these should also be included in scheduler to check
and remove"). Railway bills memory, and Linux keeps every file it has seen in memory: 300,000 leftovers of our own
test runs lay in /tmp. A script: no model, no tokens.

It removes only what is all of these: a kind our own tools make (LITTER, or a Claude session's scratch folder); this
user's; untouched, the newest file in it too, for DAY_H hours (pytest's: PYTEST_H; a session's scratch: SCRATCH_DAYS); named by no running
program (its open files, folder, command line or environment); no work copy a repository still lists; and holding no
git commit that is nowhere else. Anything else stays, and what it cannot read stays. It never follows a link and never
leaves /tmp. It waits while a guarded suite holds the box.

  sweep_tmp.py            sweep now (autopilot.sh sweep)
  sweep_tmp.py --look     print what a sweep would remove, and remove nothing
  sweep_tmp.py --if-due   for evening.py: once a day, from 18:30 IST
"""
from __future__ import annotations

import collections
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

AP = Path(__file__).resolve().parent
ROOT = AP.parent
TMP = Path("/tmp")
STATE = AP / "flags" / "sweep-tmp.json"
LOG = AP / "autopilot.log"
LOCK = Path.home() / ".cache" / "stockagent-guarded-suite.lock"
PROC = Path("/proc")
REPOS = ("StockAgent", "autopilot", "harness-ui/app", "devops-product/b-24dec/app", "exam")
IST = timezone(timedelta(hours=5, minutes=30))
RUN_AT = (18, 30)
DAY_H = 24
PYTEST_H = 12                             # a suite takes about an hour
SCRATCH_DAYS = 3                          # a phase that has handed over never comes back to its scratch
# Top-level names in /tmp, by the tool that makes them. A new kind is added here, never guessed.
LITTER = re.compile(r"""(?x)^(
    tmp[a-z0-9_]{8} | tmp\.[A-Za-z0-9]{10}               # Python's tempfile, mktemp
  | (nse|gate-home|proof|stockagent-tests|sa-test-guard)-[A-Za-z0-9_]{8}
  | (harness|ops)\d+-[A-Za-z0-9_]{8}
  | \.org\.chromium\.Chromium\.[A-Za-z0-9]{6}
  | (playwright_chromiumdev_profile|playwright-artifacts|chrome-devtools-mcp)-[A-Za-z0-9]{6}
)$""")
PYTEST = re.compile(r"^pytest-\d+$")
SCRATCH = re.compile(r"^\d{9,15}$")                       # /tmp/claude-1000/s/<number>


def now_ist() -> datetime:
    return datetime.now(IST)


def log(text: str) -> None:
    with LOG.open("a") as fh:
        fh.write(f"{now_ist():%Y-%m-%d %H:%M} IST  sweep of /tmp: {text}\n")


def candidates(tmp: Path) -> list[tuple[Path, float]]:
    """(path, hours it must have been untouched). Only names; nothing is judged here."""
    out = [(tmp / n, DAY_H) for n in sorted(os.listdir(tmp)) if LITTER.match(n)]
    if not (tmp / "archive").is_symlink():                   # a test of early December put its files beside its own folder
        out += [(p, DAY_H) for p in sorted(tmp.glob("archive/*")) if LITTER.match(p.name)]
    for p in sorted(tmp.glob("pytest-of-*/pytest-*")):
        if PYTEST.match(p.name) and not p.parent.is_symlink():
            out.append((p, PYTEST_H))
    for p in sorted(tmp.glob("claude-*/s/*")):
        if SCRATCH.match(p.name) and not p.parent.is_symlink():
            out.append((p, SCRATCH_DAYS * 24))
    return out


def in_use(tmp: Path) -> set[str] | None:
    """Every path under tmp a running program names. None when the programs cannot be listed."""
    base, out, seen = str(tmp).encode(), set(), 0
    for p in PROC.glob("[0-9]*"):
        links = [p / "cwd", p / "root", p / "exe"]
        try:
            links += list((p / "fd").iterdir())
        except OSError:
            pass
        for link in links:
            try:
                out.add(os.readlink(link).removesuffix(" (deleted)"))
            except OSError:
                continue
        for name in ("cmdline", "environ", "maps"):
            try:
                data = (p / name).read_bytes()
            except OSError:
                continue
            seen += 1
            out |= {m.decode(errors="replace") for m in re.findall(re.escape(base) + rb"/[^\s\0'\":;,)]+", data)}
    return {x for x in out if x.startswith(str(tmp) + "/")} if seen else None


def work_copies() -> set[str] | None:
    """The folders our repositories list as work copies. None when a repository does not answer."""
    out = set()
    for r in REPOS:
        if not (ROOT / r).is_dir():
            continue
        got = subprocess.run(["git", "-C", str(ROOT / r), "worktree", "list", "--porcelain"], capture_output=True, text=True)
        if got.returncode:
            return None
        out |= {line[9:] for line in got.stdout.splitlines() if line.startswith("worktree ")}
    return out


def touches(path: Path, others: set[str]) -> bool:
    p = str(path)
    return any(o == p or o.startswith(p + "/") for o in others)


def newest(path: Path) -> tuple[float, int, list[Path]] | None:
    """(the newest change in it, entries, the .git in it); None when a part cannot be read or is another user's."""
    uid, st = os.getuid(), path.lstat()
    if st.st_uid != uid:
        return None
    # A move or a changed right touches ctime only, so both are read.
    last, n, gits, bad = max(st.st_mtime, st.st_ctime), 1, [], []
    if path.is_symlink() or not path.is_dir():
        return last, n, gits
    for at, dirs, files in os.walk(path, onerror=bad.append, followlinks=False):
        if ".git" in dirs or ".git" in files:
            gits.append(Path(at))
        if at.endswith(".git") and "HEAD" in files and "objects" in dirs and Path(at).name != ".git":
            gits.append(Path(at))                          # a bare repository
        for name in dirs + files:
            s = os.lstat(os.path.join(at, name))
            if s.st_uid != uid:
                return None
            last, n = max(last, s.st_mtime, s.st_ctime), n + 1
    return None if bad else (last, n, gits)


def only_here(repo: Path) -> bool:
    """Does this copy hold a commit that none of our repositories has? What git cannot answer counts as yes. A test's
    toy repository (made in the test, no remote) is not work: only a copy of one of ours is asked."""
    def git(*a, at=repo, text=None):
        return subprocess.run(["git", "-c", "safe.directory=*", "-C", str(at), *a], capture_output=True, text=True, input=text)
    tips = git("for-each-ref", "--format=%(objectname)")
    head = git("rev-parse", "--verify", "-q", "HEAD")
    if tips.returncode:
        return True
    shas = set(tips.stdout.split()) | set(head.stdout.split())
    if not shas:
        return False
    roots = git("rev-list", "--max-parents=0", *shas)
    if roots.returncode:
        return True
    left, ours = set(shas), False
    for r in REPOS:
        if not (ROOT / r).is_dir():
            continue
        mine = git("rev-list", "--max-parents=0", "--all", at=ROOT / r)
        if mine.returncode:
            return True
        ours |= bool(set(mine.stdout.split()) & set(roots.stdout.split()))
        known = git("cat-file", "--batch-check", at=ROOT / r, text="\n".join(left) + "\n").stdout
        left -= {line.split()[0] for line in known.splitlines() if line.endswith(tuple("0123456789")) and " missing" not in line}
    shallow = (repo / ".git" / "shallow").exists()
    return bool(left) and (ours or shallow)


def judge(tmp: Path, now: float) -> tuple[list[tuple[Path, int]], collections.Counter]:
    used, copies = in_use(tmp), work_copies()
    kept, go = collections.Counter(), []
    if used is None or copies is None:
        kept["the running programs or our work copies cannot be read"] += 1
        return go, kept
    for path, hours in candidates(tmp):
        try:
            seen = newest(path)
        except OSError:
            seen = None
        if seen is None:
            kept["cannot be read"] += 1
        elif now - seen[0] < hours * 3600:
            kept["too new"] += 1
        elif touches(path, used):
            kept["in use"] += 1
        elif touches(path, copies):
            kept["a work copy"] += 1
        elif any(only_here(g) for g in seen[2]):
            kept["holds a commit that is nowhere else"] += 1
        else:
            go.append((path, seen[1]))
    return go, kept


def remove(path: Path) -> bool:
    try:
        if path.is_symlink() or not path.is_dir():
            path.unlink()
        else:
            shutil.rmtree(path)
        return True
    except OSError:
        return False


def suite_running() -> bool:
    if not LOCK.exists():
        return False
    with LOCK.open() as fh:
        try:
            fcntl.flock(fh, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except OSError:
            return True
    return False


def due(now: datetime) -> bool:
    try:
        last = json.loads(STATE.read_text()).get("day", "")
    except (OSError, ValueError):
        last = ""
    return (now.hour, now.minute) >= RUN_AT and last != f"{now:%Y-%m-%d}"


def sweep(tmp: Path, look: bool) -> str:
    go, kept = judge(tmp, time.time())
    done = [(p, n) for p, n in go if look or remove(p)]
    if look:
        kinds = collections.Counter()
        for p, n in done:
            kinds["a session's scratch" if SCRATCH.match(p.name) else re.sub(r"[-.][^-.]*$|(?<=^tmp).*", "", p.name) or p.name] += n
        print("\n".join(f"{n:8,d}  {k}" for k, n in kinds.most_common()))
    said = f"{len(done):,} leftovers {'would go' if look else 'removed'}, {sum(n for _, n in done):,} files and folders"
    if len(done) < len(go):
        said += f"; {len(go) - len(done)} could not be removed"
    return said + "".join(f"; kept {n:,}: {why}" for why, n in kept.most_common())


def main(argv: list[str]) -> int:
    if argv not in ([], ["--look"], ["--if-due"]):
        print("sweep_tmp.py, sweep_tmp.py --look or sweep_tmp.py --if-due")
        return 2
    now = now_ist()
    if argv == ["--if-due"] and not due(now):
        return 0
    if argv != ["--look"] and suite_running():
        if not argv:
            print("a guarded suite holds the box; nothing removed")
        return 0                                           # the next call asks again
    said = sweep(TMP, argv == ["--look"])
    if argv != ["--look"]:
        STATE.parent.mkdir(exist_ok=True)
        STATE.write_text(json.dumps({"day": f"{now:%Y-%m-%d}", "said": said}))
        log(said)
    print(said)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
