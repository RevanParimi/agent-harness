#!/usr/bin/env python3
"""One receipt per task: what was asked, its tests, its review, whether it went out and was seen working: the Proof page. Read-only.

    python3 ui/receipts.py                # every task that is done or in hand
    python3 ui/receipts.py --id WEB-41    # one receipt, with its evidence

It puts side by side what five records say: the planning file, the two git repositories, the proofs the push gate keeps, the reviewers' own
files and the harness log. The rules are in RULES.md; change both together.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import json
import os
import re
import sqlite3
import subprocess
import sys
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path

import night
import plan
import sessionlist
from night import parse, stamp

GIT_S = 60
AFTER_MIN = 5              # a commit this soon after a review's end is still the review's own
CRITERIA = 12              # of the card, at most
COMMITS = 40               # shown on one receipt
WORDS = 600                # of the reviewer's verdict, and of each criterion

LEAD = re.compile(rf"^(?:wip:? )?(?:[a-z]+(?:\([^)]*\))?!?: )?({night.STORY_ID.pattern})", re.I)
BRACKETS = re.compile(rf"\(({night.STORY_ID.pattern}(?:(?:, | and ){night.STORY_ID.pattern})*)")
TEST = re.compile(r"^tests/")
# documents, and the registers and maps that the harness's own proof.py leaves out too
DOC = re.compile(r"\.(?:md|pdf)$|^(?:docs|analysis)/|^tools/architecture_map/|^config/(?:milestones|expiries|decision_changes)\.yaml$|^scripts/ci/\w+\.txt$")
SAID = r"(not accepted|accepted|changes[ _]requested|rejected)\b"
VERDICT = re.compile(rf"\bverdict\b\W{{0,40}}{SAID}|^#[^\n]*\breview\W{{1,12}}{SAID}", re.I | re.M)
WAIVED = re.compile(r"\bno fresh-session review\b|\breview waived by the owner\b", re.I)
FOLLOWS = re.compile(rf"\b(?:cards?|follow-ups?|backlog|routed to)\b:? ((?:B-\d+|{night.STORY_ID.pattern})(?:(?:, | and )(?:B-\d+|{night.STORY_ID.pattern}))*)", re.I)
# a number of the backlog right before a bracket ends: "the box said 9 Mar (B-7)"; only the backlog has such numbers
NOTED = re.compile(r"(?:\(|, )(B-\d+)\)")
SUITE = re.compile(r"push: full suite on ([0-9a-f]{7,40})\b")
CARD = re.compile(r"^(#+) *(?:acceptance|done when)\b[^\n]*\n(.*?)(?=^#|\Z)", re.I | re.M | re.S)
# in what a session wrote: what the change does, something made, and what every session does first
DOES = re.compile(r"What [^:.]{2,90}:")
MADE = re.compile(r"(?:Built|Finished|Fixed|Implemented|Made|Closed)\b")
PART = re.compile(r"\b(?:step|part|phase) (?:[A-Z]?\d|[A-Z]\b)|self-review|\bevery finding\b|\bfaults?, each\b|not accepted")
NAMING = 3                 # so many words of a task's title make a line one about it
COMMON = set("about after again also before from have into more only over that their them then they this what when where which with without your".split())
UNFINISHED = re.compile(r"\b(?:part|phase|in progress|handed over|goes on)\b", re.I)
CHORE = re.compile(r"Box check|Took |Waited |Resumed |Read the (?:whole|(?:phase )?brief)\b|\(?autopilot\b|Merged main|Verified the diff", re.I)
LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")

LEVEL = {
    "tests": {"proven": "good", "earlier": "thin", "run": "good", "nocode": "na", "only": "na", "next": "open", "said": "thin", "nothing": "thin", "missing": "gap"},
    "review": {"accepted": "good", "light": "na", "waived": "na", "waits": "open", "unknown": "thin", "missing": "gap", "back": "gap", "changed": "gap"},
    "push": {"pushed": "good", "part": "open", "waits": "open", "branch": "open", "nothing": "thin"},
    "live": {"seen": "good", "unneeded": "na", "closed": "na", "waits": "open", "unknown": "thin", "failed": "gap", "repaired": "good"},
}
LIVE = {"verified": "seen", "passed": "seen", "failed": "failed", "not_applicable": "unneeded", "closed": "closed", "not_started": "waits"}


# ---------- git ----------

def git(repo: Path, *args: str) -> str:
    run = subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, errors="replace", timeout=GIT_S,
                         env={**os.environ, "GIT_OPTIONAL_LOCKS": "0"})
    if run.returncode:
        raise OSError(f"git {args[0]}: {run.stderr.strip()[:200]}")
    return run.stdout


def root_of(path: Path) -> Path | None:
    """The repository a file lies in."""
    return next((p for p in path.resolve().parents if (p / ".git").exists()), None)


def named_in(subject: str) -> set[str]:
    """The tasks a commit belongs to: the one that leads its subject, or else those a bracket begins with. Any other is only mentioned."""
    lead = LEAD.match(subject)
    return set(night.STORY_ID.findall(lead[1])) if lead else {i for text in BRACKETS.findall(subject) for i in night.STORY_ID.findall(text)}


def kind_of(path: str) -> str:
    return "test" if TEST.match(path) else "doc" if DOC.search(path) else "code"


def pushes_of(repo: Path) -> list[tuple[str, str, bool]]:
    """Each place origin/main has been, oldest first, since when, and whether this machine pushed it there: a pull only learns that it was out. The record is this copy's own."""
    try:
        lines = git(repo, "log", "-g", "--date=unix", "--format=%H %gd %gs", "refs/remotes/origin/main").splitlines()
    except OSError:                                             # it was never pushed
        return []
    return [(line.split()[0], stamp(datetime.fromtimestamp(int(re.search(r"\{(\d+)\}", line)[1]), timezone.utc)), line.endswith(" update by push")) for line in reversed(lines)]


def reach(commits: dict[str, dict], sha: str, seen: dict, mark) -> None:
    todo = [sha]
    while todo:
        one = todo.pop()
        if one in commits and one not in seen:
            seen[one] = mark
            todo += commits[one]["parents"]


def commits_of(repo: Path, suites: list[str]) -> list[dict]:
    """Every commit that names a task, newest first, merges left out: where it is, what kinds of file it changed, when it went out (None when that is not on
    record: `by` then, at the latest) and whether every test had passed on what was pushed (`suite`)."""
    found: dict[str, dict] = {}
    text = git(repo, "log", "--branches", "--remotes=origin/main", "--no-renames", "--name-only", "--format=%x01%H%x09%P%x09%at%x09%s")
    for part in text.split("\x01")[1:]:
        head, *files = part.split("\n")
        sha, parents, at, subject = head.split("\t", 3)
        found[sha] = {"sha": sha, "parents": parents.split(), "time": int(at), "subject": subject, "files": [f for f in files if f]}
    pushes = pushes_of(repo)
    out: dict[str, dict] = {}
    for i, (sha, at, pushed) in enumerate(pushes):                # what was there when the record begins went out before it
        reach(found, sha, out, {"out": at if i and pushed else None, "by": at, "suite": any(sha.startswith(s) for s in suites)})
    main: dict[str, bool] = {}
    with contextlib.suppress(OSError):
        reach(found, git(repo, "rev-parse", "--verify", "refs/heads/main").strip(), main, True)
    rows = []
    for c in found.values():
        tasks = named_in(c["subject"]) if len(c["parents"]) < 2 else set()
        if not tasks:
            continue
        files = defaultdict(int)
        for f in c["files"]:
            files[kind_of(f)] += 1
        rows.append({"sha": c["sha"], "subject": c["subject"], "tasks": tasks, "at": stamp(datetime.fromtimestamp(c["time"], timezone.utc)), "files": dict(files),
                     "tests": [f for f in c["files"] if kind_of(f) == "test"], "where": "pushed" if c["sha"] in out else "main" if c["sha"] in main else "branch",
                     **out.get(c["sha"], {"out": None, "by": None, "suite": False}), "repo": repo.name})
    return rows


# ---------- the other records ----------

def suites_of(db: sqlite3.Connection) -> list[str]:
    """The commits on which every test passed just before they were pushed, from the runner's own lines."""
    passed, on = [], None
    for (text,) in db.execute("SELECT text FROM events WHERE source = 'runner' AND text LIKE 'push%' ORDER BY ts, rowid"):
        begun = SUITE.match(text)
        if begun:
            on = begun[1]
        elif text.startswith("pushed "):
            passed += [on] if on else []
            on = None
        elif "wait for a job-free window" not in text:            # it failed, or the window closed
            on = None
    return passed


def proofs_of(folder: Path | None) -> dict[str, list[dict]]:
    """What the push gate kept: with these commits taken back the tests fail, with them they pass."""
    out = defaultdict(list)
    for path in sorted(folder.glob("*.json"), key=lambda p: p.stat().st_mtime) if folder and folder.is_dir() else []:
        try:
            kept = json.loads(path.read_text(encoding="utf-8"))
            if kept["ok"] and kept["commits"]:
                out[kept["fix"]].append({"commits": [str(c) for c in kept["commits"]], "tests": kept.get("tests") or [], "why": kept.get("why") or ""})
        except (OSError, ValueError, KeyError, TypeError):
            continue                                            # one being written, or of another kind: it proves nothing
    return out


def text_of(repo: Path | None, name: str | None) -> str:
    """A document the planning file names, only from inside its repository."""
    if not repo or not isinstance(name, str) or not name.strip():
        return ""
    path = (repo / name.split("#")[0].split()[0]).resolve()
    if not path.is_relative_to(repo.resolve()) or not path.is_file():
        return ""
    return path.read_text(encoding="utf-8", errors="replace")


def plain(text: str) -> str:
    return re.sub(r"\s+", " ", LINK.sub(r"\1", text).replace("*", "").replace("`", "")).strip(" -|#")


def verdict_of(text: str) -> dict:
    """The verdict in a reviewer's file, which can hold several reviews in either order: accepted once is accepted, as a task is done only after it."""
    found = [(m, (m[1] or m[2]).lower()) for m in VERDICT.finditer(text or "")]
    yes, no = [m for m, w in found if w == "accepted"], [m for m, w in found if w != "accepted"]
    words, chosen = None, (yes or no or [None])[0]
    if chosen:
        start = chosen.start()
        end = text.find("\n\n", chosen.end())
        words = sessionlist.short(plain(text[start:end if end >= 0 else len(text)]), WORDS)
    return {"state": "accepted" if yes else "back" if no else None, "before": bool(yes and no), "words": words}


def criteria_of(text: str) -> list[str]:
    m = CARD.search(text)
    return [sessionlist.short(plain(b), WORDS) for b in night.bullets(m[2])] if m else []


# ---------- the four checks ----------

def tests_of(code: list[dict], every: list[dict], proofs: list[dict]) -> dict:
    files = {f for c in every for f in c["tests"]}
    kept = [c for p in proofs for c in p["commits"]]
    covered = [any(c["sha"].startswith(k) for k in kept) for c in code]
    # the suite ran on the commit that was pushed, which carried this one
    tried = code or [c for c in every if c["tests"]]
    suite = bool(tried) and all(c["suite"] for c in tried)
    out = bool(tried) and all(c["where"] == "pushed" for c in tried)
    if not every:
        state = "nothing"
    elif not code:
        state = "nocode" if not files else "said" if out and not suite else "only"
    elif proofs:
        state = "proven" if all(covered) else "earlier"
    elif not files:
        state = "missing"
    elif suite:
        state = "run"
    else:
        state = "said" if out else "next"
    return {"state": state, "suite": suite, "files": len(files), "out": out}


def review_of(task: dict, finished: bool, lane: str | None, verdict: dict, runs: list[dict], code: list[dict]) -> dict:
    ended = sorted((r for r in runs if r["work"] == "review" and r["result"] in ("done", "back") and r["end"]), key=lambda r: r["end"])
    last = ended[-1] if ended else None
    state = verdict["state"] or (last and {"done": "accepted", "back": "back"}[last["result"]])
    got = {"before": verdict["before"] or (state == "accepted" and any(r["result"] == "back" for r in ended)), "at": last["end"] if last else None, "session": last["id"] if last else None}
    # a file can hold a later review than the log: one that sent the work back is not the one that accepted it
    if state == "accepted" and last and last["result"] == "done":
        limit = stamp(parse(last["end"]) + timedelta(minutes=AFTER_MIN))
        if any(c["at"] > limit for c in code):
            state = "changed"
    if not state:
        said = " ".join(str(task.get(k) or "") for k in ("lane", "review_lane", "origin"))
        state = "waived" if WAIVED.search(said) else "light" if lane == "light" else "unknown" if lane is None else "missing" if finished else "waits"
    return {"state": state, **got}


def push_of(code: list[dict], every: list[dict]) -> dict:
    # its records can follow later: what counts is its code, or for a task of documents all of it
    rows = code or every
    where = {c["where"] for c in rows}
    state = "nothing" if not rows else where.pop() if len(where) == 1 else "part"
    state = {"main": "waits"}.get(state, state)
    last = max((c for c in rows if c["where"] == "pushed"), key=lambda c: c["by"], default=None) if state == "pushed" else None
    return {"state": state, "at": last and last["out"], "by": last["by"] if last and not last["out"] else None,
            "left": sum(c["where"] != "pushed" for c in rows)}


def live_of(task: dict) -> dict:
    status = (task.get("production_verification") or {}).get("status") or ""
    return {"state": "waits" if status.startswith("pending") else LIVE.get(status, "unknown")}


def stands(finished: bool, checks: list[dict]) -> str:
    """The worst of its checks: a gap, something still to come, a record too thin to tell, or whole."""
    levels = {c["level"] for c in checks}
    return "doing" if not finished else next((x for x in ("gap", "open", "thin") if x in levels), "whole")


# ---------- the book ----------

class Book:
    """Everything read once; the page's list and one receipt come from the same reading."""

    def __init__(self, db_path: Path, plan_path: Path, now: datetime):
        self.product, self.harness = root_of(plan_path), root_of(db_path)
        self.state, _ = plan.read(plan_path)
        with contextlib.closing(night.connect(db_path)) as db:
            db.execute("BEGIN")
            self.collected = sessionlist.last_reading(db)
            self.runs = sessionlist.rows_of(db, now, self.collected)
            suites = suites_of(db)
            self.summaries = night.summaries_of(db)
        self.proofs = proofs_of(self.harness and self.harness / "runs" / "proofs")
        self.commits: dict[str, list[dict]] = defaultdict(list)
        repos = {r: None for r in (self.product, self.harness) if r}
        for repo in repos:
            for c in commits_of(repo, suites):
                for ident in c["tasks"]:
                    self.commits[ident].append(c)
        self.by: dict[str, list[dict]] = defaultdict(list)
        self.shared: set[str] = set()
        for r in self.runs:
            if r["story"]:
                self.by[r["story"]].append(r)
            self.shared |= set(r["shared"] or ())
        self.tasks = {t["id"]: t for t in self.state["tasks"] if t.get("status") == "done" or t.get("status") in plan.IN_HAND}
        self.rows = {i: self.row(t) for i, t in self.tasks.items()}
        self.every = {t["id"]: t for t in self.state["tasks"]}

    def own(self, ident: str) -> tuple[list[dict], list[dict]]:
        """Its commits, and those of them with code; one left on a branch counts only when nothing of the task is on main."""
        every = self.commits.get(ident, [])
        real = [c for c in every if c["where"] != "branch"]
        code = [c for c in real if c["files"].get("code")]
        left = [c for c in every if c["files"].get("code")]
        if not code and left:
            return every, left
        return real or every, code

    def verdict(self, task: dict) -> dict:
        """From the reviewer's file; one that is the builder's own receipt is no review."""
        name = task.get("review_receipt")
        return verdict_of(text_of(self.product, name) if name != task.get("implementation_receipt") else "")

    def row(self, task: dict) -> dict:
        ident, finished = task["id"], task["status"] == "done"
        every, code = self.own(ident)
        runs, lane = self.by.get(ident, []), plan.lane_of(task)
        checks = {"tests": tests_of(code, every, self.proofs.get(ident, [])),
                  "review": review_of(task, finished, lane, self.verdict(task), runs, code), "push": push_of(code, every), "live": live_of(task)}
        if self.repaired(task):
            checks["live"]["state"] = "repaired"
        for name, got in checks.items():
            got["level"] = LEVEL[name][got["state"]]
        # of an unfinished task the tests cover only what is committed so far
        checks["tests"]["so_far"] = not finished and checks["tests"]["state"] in ("proven", "earlier", "run", "said")
        if checks["tests"]["so_far"]:
            checks["tests"]["level"] = "open"
        ends = [r["end"] for r in runs if r["finished"] and r["end"]]
        known = [r["tokens"] for r in runs if r["tokens"]]
        return {"id": ident, "title": task.get("title") or ident, "priority": task.get("priority"), "lane": lane, "state": stands(finished, list(checks.values())),
                "status": task["status"], "at": max(ends) if ends else max((c["at"] for c in code or every), default=None), "checks": checks,
                "led_to": self.led_to(task) if checks["live"]["state"] in ("failed", "repaired") else [],
                "tokens": sum(known) if known and ident not in self.shared else None, "shared": ident in self.shared, "sessions": len(runs), "missing": len(runs) - len(known)}

    def repaired(self, task: dict) -> str | None:
        """The card that mended what its live check found, once that is done and was itself seen working: the same rule as on Tasks."""
        of = {t["id"]: t for t in self.state["tasks"]}
        card = plan.card_of(task, of) if live_of(task)["state"] == "failed" else None
        return card if card and of[card].get("status") == "done" and (of[card].get("production_verification") or {}).get("status") in ("verified", "passed") else None

    def led_to(self, task: dict) -> list[dict]:
        """Where a failed live check says its fault went ("card WEB-42", "backlog B-7", "(B-7)"), and how each stands. A task it only mentions is none."""
        text, of = str((task.get("production_verification") or {}).get("evidence") or ""), {t["id"]: t for t in self.state["tasks"]}
        found = dict.fromkeys([*(i for words in FOLLOWS.findall(text) for i in re.split(", | and ", words)), *NOTED.findall(text)])
        return [{"id": i, "done": of[i].get("status") == "done", "live": live_of(of[i])["state"], "listed": False} if i in of else {"id": i, "done": False, "live": "unknown", "listed": True}
                for i in found if i in of or i.startswith("B-")]

    def made(self, ident: str) -> dict | None:
        """What was done, as a session wrote it. `whole`: a line of it sums the task up ("What it does: ...", or something made that names the task or its title), or only one session built it.
        Else it is what the last session did, and the page says that. What is about another task is left out."""
        words = {w for w in re.findall(r"[a-z]{4,}", self.every[ident].get("title", "").lower())} - COMMON
        named = re.compile(rf"\b{re.escape(ident)}\b(?![-'’])")

        def other(item: str) -> bool:
            found = night.STORY_ID.search(item)
            return bool(found and found[0] != ident and re.fullmatch(r"(?:[A-Z][a-z]+ )?", item[:found.start()]))

        def sums(item: str, title: str) -> bool:
            # a branch's name does not count; a line that shares only the title's words can be about a part, unless its session finished the task
            about = named.search(re.split(r"[.:;]", item.replace(f"story/{ident}", ""))[0]) or not UNFINISHED.search(title) and len(words & set(re.findall(r"[a-z]{4,}", item.lower()))) >= min(NAMING, len(words) or 1)
            return bool(MADE.match(item) and about and not PART.search(item))

        def names(item: str, _title: str) -> bool:
            return bool(named.match(item) and not PART.search(item))

        rows = []
        for s in reversed(self.summaries):
            if night.task_of(s) == ident and (work := night.work_of(None, s["title"])) in ("build", "review"):
                items = [i for i in night.bullets(night.section(s["body"], "What I did") or "") if not other(i)]
                rows += [(s, work, items)] if items else []
        if not rows:
            return None
        built = [r for r in rows if r[1] == "build"]
        does, made = (lambda i, _: DOES.match(i)), (lambda i, _: MADE.match(i) and not PART.search(i))
        starts, whole = (does, sums, names, made, lambda i, _: not CHORE.match(i), lambda i, _: True), True
        found = next((r for tell, among in ((does, rows), (sums, built), (names, built)) for r in among if any(tell(i, r[0]["title"]) for i in r[2])), None)
        if not found:
            found, whole = (built or rows)[0], len(built) == 1
        row, work, items = found
        first = next(n for start in starts for n, i in enumerate(items) if start(i, row["title"]))
        return {"at": row["ts"], "by": work, "whole": whole, "of": len(rows), "session": self.phase(row), "items": [sessionlist.short(i, WORDS) for i in items[first:] + items[:first]]}

    def phase(self, summary: dict) -> str | None:
        """The session a summary was written in, when it has a page."""
        return summary["run_id"] if any(r["id"] == summary["run_id"] and r["kind"] == "phase" for r in self.runs) else None

    def told(self, ident: str) -> dict | None:
        """What a session itself said of its tests: the newest that built, else the newest that says anything."""
        rows = [(s, night.bullets(night.section(s["body"], "Tests") or "")) for s in reversed(self.summaries) if night.task_of(s) == ident]
        rows = [(s, items) for s, items in rows if items]
        built = [r for r in rows if night.work_of(None, r[0]["title"]) == "build"]
        if not rows:
            return None
        row, items = (built or rows)[0]
        return {"at": row["ts"], "session": self.phase(row), "items": [sessionlist.short(i, WORDS) for i in items]}

    def one(self, ident: str, waits: bool = False) -> dict:
        """`waits`: also of a task that is not in hand, as a blocked one can have been worked on; `begun`: a session worked on it, or code of it was committed; a document alone can be the note that it is planned."""
        if ident not in (self.every if waits else self.tasks):
            raise NotFound(ident)
        task, (every, code) = self.every[ident], self.own(ident)
        decided = task.get("owner_decisions") or []
        criteria = criteria_of(text_of(self.product, task.get("story")))
        return {**(self.rows.get(ident) or self.row(task)), "begun": bool(code or self.by.get(ident)), "origin": task.get("origin") or task.get("routed_from"), "criteria": criteria[:CRITERIA], "more_criteria": max(0, len(criteria) - CRITERIA),
                "decided": [plan.said(d) for d in (decided if isinstance(decided, list) else [decided])],
                "proofs": [{"said": self.passed(p["why"]), "tests": p["tests"]} for p in reversed(self.proofs.get(ident, []))], "told": self.told(ident), "made": self.made(ident),
                "verdict": self.verdict(task)["words"], "live_said": (task.get("production_verification") or {}).get("evidence"),
                "deployed": sessionlist.short(told, WORDS) if isinstance(told := (task.get("production_verification") or {}).get("deployed"), str) and told else None,
                "commits": [{"id": c["sha"][:8], **{k: c[k] for k in ("subject", "where", "at", "files", "repo")}} for c in every[:COMMITS]], "more_commits": max(0, len(every) - COMMITS),
                "runs": [{k: r[k] for k in ("id", "kind", "start", "end", "model", "step", "work", "result", "tokens")} for r in self.by.get(ident, [])]}

    @staticmethod
    def passed(why: str) -> str | None:
        m = re.search(r"passes with it \((\d+ passed)", why)
        return m[1] if m else None


class NotFound(Exception):
    pass


_kept: dict[str, Book] = {}


def mark_of(db_path: Path, plan_path: Path) -> str:
    """What a reading was made from: the log's last reading, the planning file, where the branches stand, and the kept proofs."""
    with contextlib.closing(night.connect(db_path)) as db:
        parts = [str(sessionlist.last_reading(db))]
    harness = root_of(db_path)
    kept = harness and harness / "runs" / "proofs"
    parts += [str(p.stat().st_mtime_ns) for p in (plan_path, kept) if p and p.exists()]
    for repo in (root_of(plan_path), harness):
        parts.append(git(repo, "for-each-ref", "--format=%(objectname) %(refname)", "refs/heads", "refs/remotes/origin/main") if repo else "")
    return hashlib.sha256("\n".join([str(db_path), str(plan_path), *parts]).encode()).hexdigest()[:16]


def book_of(db_path: Path, plan_path: Path, now: datetime) -> tuple[str, Book]:
    """Reading it all takes seconds, so the last one is kept while nothing it was made from has changed."""
    mark = mark_of(db_path, plan_path)
    if mark not in _kept:
        book = Book(db_path, plan_path, now)
        _kept.clear()
        _kept[mark] = book
    return mark, _kept[mark]


def receipts_data(db_path: Path = night.DB, plan_path: Path = plan.STATE, seen: str | None = None, now: datetime | None = None) -> dict:
    """`seen` is what the page already has: when nothing changed since, only that is said."""
    now = now or datetime.now(timezone.utc)
    mark, book = (seen, None) if seen and seen == mark_of(db_path, plan_path) else book_of(db_path, plan_path, now)
    head = {"now": stamp(now), "seen": mark}
    if book is None:
        return {**head, "same": True}
    return {**head, "collected_at": book.collected, "receipts": sorted(book.rows.values(), key=lambda r: (r["at"] or "", r["id"]), reverse=True)}


def receipt_data(db_path: Path, plan_path: Path, ident: str, now: datetime | None = None, waits: bool = False) -> dict:
    return book_of(db_path, plan_path, now or datetime.now(timezone.utc))[1].one(ident, waits)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="The receipts of all tasks, or one of them, as JSON (read-only).")
    ap.add_argument("--db", type=Path, default=night.DB)
    ap.add_argument("--plan", type=Path, default=plan.STATE)
    ap.add_argument("--id")
    args = ap.parse_args(argv)
    try:
        data = receipt_data(args.db, args.plan, args.id) if args.id else receipts_data(args.db, args.plan)
    except NotFound:
        print(f"receipts: {args.id} has no receipt", file=sys.stderr)
        return 1
    except (OSError, ValueError, sqlite3.Error) as exc:
        print(f"receipts: {exc}", file=sys.stderr)
        return 1
    json.dump(data, sys.stdout, ensure_ascii=False, indent=1)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
