#!/usr/bin/env python3
"""TOKEN-2 (owner, 5 Dec 2026): a phase hands over when its context passes the budget.

The PostToolUse hook of autopilot sessions (settings.json). After a tool call it
  * writes where the phase's transcript is, into runs/<id>.transcript, for the meter;
  * once the context of the latest model call is over AUTOPILOT_CONTEXT_BUDGET (tokens), tells the
    phase, once, to finish its step, put the next one into the records and end with DONE.

It waits while a merge or rebase is open, or a git step (GIT_STEPS) or the guarded suite is running,
and logs the first such wait: a later tool call asks again. A subagent's tool calls
are ignored, so a reviewer is never told to hand over. It never blocks a tool and always exits 0.
It reads counts from the transcript and prints no content of it.

Does nothing outside an autopilot phase (no AUTOPILOT_RUN_ID); with no budget, or 0, it only notes
the transcript (a runner started before TOKEN-2 exports no budget).
"""
from __future__ import annotations

import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

AP = Path(__file__).resolve().parent
TAIL_BYTES = 4 * 1024 * 1024                 # the latest usage is looked for in this much of the end
ENDED = ("DONE", "NOTHING_LEFT", "BLOCKED", "NEEDS_OPUS")
OPEN_STATES = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply")
GIT_STEPS = ("commit", "merge", "pull", "push", "rebase", "cherry-pick", "revert", "am")

MESSAGE = (
    "AUTOPILOT HANDOVER (TOKEN-2): this phase's context is {used:,} tokens, over its budget of "
    "{budget:,}. Finish the step you are on: a running suite, review, commit, merge or push is "
    "finished, never cut. Then start no new step. Commit what the rules already let you commit "
    "(never skip a test, guard or review to get there) and leave the rest in the tree. Write into "
    "the records what is done, the exact next step, and which files are uncommitted and on which "
    "branch (STATE next_phase and HANDOFF 'Now', or the story's receipt), and, if you are building, "
    "replace the story's resume file (evidence/<ID>-resume.md, at most 2 KB; a review cut off "
    "before its verdict writes its notes to the review receipt and leaves that file alone). The "
    "story keeps its "
    "true status. A fresh review with only its verdict and records left is finished here; "
    "otherwise write what it covered and found, for a session that did not implement, which reads "
    "the whole diff again. Then end the phase as the autopilot protocol says (summary, the "
    "headline phone push, status DONE with the story's id in `.story` beside it; a git push keeps "
    "to its window). If you are already "
    "ending, just finish. This is said once."
)


def say(line: str) -> None:
    ist = timezone(timedelta(hours=5, minutes=30))
    try:
        with (AP / "autopilot.log").open("a") as fh:
            fh.write(f"{datetime.now(ist):%Y-%m-%d %H:%M} IST  {line}\n")
    except OSError:
        pass                                  # a log that cannot be written stops nothing


def latest_context(transcript: Path) -> int | None:
    """Tokens the main conversation's latest model call read: new, written to cache and re-read."""
    with transcript.open("rb") as fh:
        fh.seek(0, os.SEEK_END)
        fh.seek(max(0, fh.tell() - TAIL_BYTES))
        lines = fh.read().split(b"\n")
    for line in reversed(lines):
        if b'"usage"' not in line:
            continue
        try:
            row = json.loads(line)
            if row.get("type") != "assistant" or row.get("isSidechain"):
                continue
            usage = row["message"]["usage"]
            used = sum(int(usage.get(k) or 0) for k in
                       ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens"))
        except (ValueError, KeyError, TypeError, AttributeError):
            continue                          # a cut or foreign line
        if used:                              # a line Claude Code writes itself reads 0
            return used
    return None


def git_dir(start: Path) -> Path | None:
    """The git folder of the checkout that holds `start` (a worktree's own, too)."""
    for folder in (start, *start.parents):
        dot = folder / ".git"
        if dot.is_dir():
            return dot
        if dot.is_file():
            text = dot.read_text().strip()
            if text.startswith("gitdir:"):
                return (folder / text[len("gitdir:"):].strip()).resolve()
            return None
    return None


def git_step(args: list[str]) -> str | None:
    """The subcommand of a `git` command line, if it is a step that must not be cut."""
    i = 0
    while i < len(args):
        if args[i] in ("-C", "-c", "--git-dir", "--work-tree", "--namespace"):
            i += 2
        elif args[i].startswith("-"):
            i += 1
        else:
            return args[i] if args[i] in GIT_STEPS else None
    return None


def on_its_own(entry: Path) -> bool:
    """Part of a run the harness started on its own, a story's suite or a push beside the phase (HARNESS-31)?
    A hand-over cuts nothing of it."""
    try:
        return b"AUTOPILOT_DETACHED_RUN=1" in (entry / "environ").read_bytes().split(b"\0")
    except OSError:
        return False                              # unknown: waiting is the safe side


def running_step(proc: Path) -> str | None:
    """A commit, push or suite now running anywhere on the box. Waiting is the safe side."""
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        try:
            raw = (entry / "cmdline").read_bytes()
        except OSError:
            continue                          # it ended meanwhile
        argv = [a.decode("utf-8", "replace") for a in raw.split(b"\0") if a]
        if not argv:
            continue
        name = os.path.basename(argv[0])
        if name == "git" and git_step(argv[1:]) and not on_its_own(entry):
            return f"git {git_step(argv[1:])}"
        # An argument that is the script's path, not a long text that only names it (a prompt).
        if name.startswith("python") and any(
                a.endswith("guarded_suite.py") and len(a) < 300 and "\n" not in a for a in argv[1:]) and not on_its_own(entry):
            return "the guarded suite"
    return None


def mid_step(folders: list[Path], proc: Path) -> str | None:
    for folder in folders:
        found = git_dir(folder)
        if found:
            for name in OPEN_STATES:
                if (found / name).exists():
                    return f"{name} in {found}"
    return running_step(proc)


def handover(data: dict, env: dict) -> str | None:
    """The message for the phase, or None. Notes the transcript on the way."""
    run = env.get("AUTOPILOT_RUN_ID", "")
    if not run or "/" in run or data.get("agent_id"):
        return None
    runs = AP / "runs"
    runs.mkdir(exist_ok=True)
    transcript = data.get("transcript_path") or ""
    if not transcript:
        return None
    note = runs / f"{run}.transcript"
    if not note.exists() or note.read_text().strip() != transcript:
        note.write_text(transcript + "\n")
    budget = int(env.get("AUTOPILOT_CONTEXT_BUDGET") or 0)
    marker = runs / f"{run}.handover"
    if budget <= 0 or marker.exists():
        return None
    status = runs / f"{run}.status"
    if status.exists() and status.read_text().strip() in ENDED:
        return None
    used = latest_context(Path(transcript))
    if used is None or used <= budget:
        return None
    folders = [Path(p) for p in (env.get("AUTOPILOT_PHASE_REPO"), data.get("cwd")) if p]
    waits_for = mid_step(folders, Path(env.get("AUTOPILOT_PROC") or "/proc"))
    if waits_for:                             # asked again after a later tool call
        waiting = runs / f"{run}.waiting"
        if not waiting.exists():
            waiting.write_text(waits_for + "\n")
            say(f"{run}: context {used} tokens, over the budget of {budget}; not asked yet: {waits_for}")
        return None
    try:
        with marker.open("x") as fh:          # two tool calls at once: one of them says it
            fh.write(f"{used}\n")
    except FileExistsError:
        return None
    say(f"{run}: context {used} tokens, over the budget of {budget}; asked to hand over")
    return MESSAGE.format(used=used, budget=budget)


def main() -> int:
    try:
        message = handover(json.load(sys.stdin), dict(os.environ))
        if message:
            print(json.dumps({"hookSpecificOutput": {
                "hookEventName": "PostToolUse", "additionalContext": message}}))
    except Exception as exc:                  # a hook must never stop a phase; the log says it once
        run = os.environ.get("AUTOPILOT_RUN_ID", "")
        flag = AP / "runs" / f"{run}.hookerror"
        try:
            if run and not flag.exists():
                flag.write_text("")
                say(f"{run}: the context budget hook failed ({type(exc).__name__}: {exc}); "
                    "this phase may not be asked to hand over")
        except OSError:
            pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
