#!/usr/bin/env python3
"""Answer the harness's routine requests with its own scripts, before any model is called (HARNESS-25;
owner, 19 Dec 2026: "with scripts before any model is called, at zero tokens").

    answer.py                   the UserPromptSubmit hook: Claude Code's event on stdin
    answer.py on | off | show   add, remove or show that hook in each Claude config folder

Only a prompt that is, as a whole, one of the requests below is answered: it is then blocked and the
script's output is shown, so no model is asked. Everything else, and everything that fails, goes to the
model as before: the installed command ends in `|| true`, so no fault here can hold a prompt back.
Bare "status" is answered only before the session's first reply; later it asks Claude how its work
stands. Closing old sessions is not here: only a session has the tool that archives one.
"""
from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

import_from = Path(__file__).resolve().parent
sys.path.insert(0, str(import_from))     # `python3 -I` leaves the script's own folder out

import config  # noqa: E402

AP = import_from
REPO = os.environ.get("AUTOPILOT_REPO") or "/home/coder/project/StockAgent"    # as autopilot.sh has it
HOOK_S, SCRIPT_S = 30, 25
MOST = 9000      # characters of an answer
MARK = f"python3 -I {shlex.quote(str(AP / 'answer.py'))} || true"
FOOT = "(Answered by a script: no model was asked. To ask Claude instead, say more than that.)"


def said(command: list[str], folder: str, codes: tuple[int, ...]) -> str | None:
    # Not the chat's tmux: a session on another server has its TMUX set, and there autopilot.sh would find
    # no runner, say so and mark the running phase as cut off.
    env = {name: value for name, value in os.environ.items() if name not in ("TMUX", "TMUX_PANE")}
    done = subprocess.run(command, cwd=folder, capture_output=True, text=True, stdin=subprocess.DEVNULL,
                          env=env, timeout=SCRIPT_S)
    return done.stdout.strip() or None if done.returncode in codes else None


def status() -> str | None:
    out = said([str(AP / "autopilot.sh"), "status"], str(AP), (0,))
    # Dollar figures stay in the logs (owner, 22 Dec 2026): they are the bench's part of the harness log's line.
    return out and re.sub(r"; bench: [^;\n]*", "", out)


def window() -> str | None:
    """The last line of the product's own push check (exit 0 open, 1 closed), by the job timetable: before a
    push the runner also has it ask the app, which takes longer than a hook may."""
    check = config.load(REPO, str(AP))["CFG_PUSH_CHECK"]
    out = check and said(check, REPO, (0, 1))
    return out.splitlines()[-1] if out else None


REQUESTS = {"autopilot status": status, "status": status,
            "push window": window, "is the push window open": window}


def replied(transcript: object) -> bool:
    """Has a model answered in this session? A transcript not written yet is a new session; with no
    path at all it cannot be told, and the answer is yes."""
    if not isinstance(transcript, str) or not transcript:
        return True
    if not os.path.exists(transcript):
        return False
    with open(transcript, errors="replace") as lines:
        return any(json.loads(line).get("type") == "assistant" for line in lines if line.strip())


def answer(event: dict) -> str | None:
    cwd, prompt = event.get("cwd"), event.get("prompt")
    if event.get("agent_id") or not isinstance(cwd, str) or not isinstance(prompt, str):
        return None
    if event.get("attachments"):      # blocking would lose the image or file sent with the words
        return None
    if not Path(cwd).resolve().is_relative_to(AP.parent):      # only chats in the harness's workspace
        return None
    if "\n" in prompt.strip():
        return None
    asked = " ".join(prompt.lower().split()).rstrip("?.! ")
    if asked not in REQUESTS or (asked == "status" and replied(event.get("transcript_path"))):
        return None
    return REQUESTS[asked]()


def hook() -> None:
    text = answer(json.load(sys.stdin))
    if text:
        print(json.dumps({"decision": "block", "reason": f"{text[:MOST]}\n\n{FOOT}",
                          "hookSpecificOutput": {"hookEventName": "UserPromptSubmit",
                                                 "suppressOriginalPrompt": True}}))


def configs() -> list[Path]:
    """Each settings file once, links followed: moving a new file over a link would part the two accounts."""
    home = Path.home()
    found = (p / "settings.json" for p in (home / ".claude", *sorted(home.glob(".claude-*"))))
    return list(dict.fromkeys(path.resolve() for path in found if path.is_file()))


def ours(entry: dict) -> bool:
    return any(h.get("command") == MARK for h in entry.get("hooks", []))


def without_ours(entry: dict) -> list[dict]:
    """The entry with our hook taken out, another's in the same entry kept; nothing when none is left."""
    if not ours(entry):
        return [entry]
    rest = [h for h in entry["hooks"] if h.get("command") != MARK]
    return [{**entry, "hooks": rest}] if rest else []


def switch(word: str) -> None:
    for path in configs():
        data = json.loads(path.read_text())
        hooks = data.get("hooks", {})
        entries = hooks.get("UserPromptSubmit", [])
        if word == "show":
            print(f"{path}: {'on' if any(map(ours, entries)) else 'off'}")
            continue
        kept = [left for e in entries for left in without_ours(e)]
        if word == "on":
            kept.append({"hooks": [{"type": "command", "timeout": HOOK_S, "command": MARK}]})
        if kept:
            data.setdefault("hooks", {})["UserPromptSubmit"] = kept
        elif "UserPromptSubmit" in hooks:
            del hooks["UserPromptSubmit"]
            if not hooks:
                del data["hooks"]
        # Beside the file and moved over it: a session starting now reads the old settings or the new.
        handle, made = tempfile.mkstemp(dir=path.parent, prefix=".settings-")
        with os.fdopen(handle, "w") as out:
            out.write(json.dumps(data, indent=2) + "\n")
        os.chmod(made, path.stat().st_mode & 0o777)
        os.replace(made, path)
        print(f"{path}: {word}")


if __name__ == "__main__":
    if len(sys.argv) == 1:
        hook()
    elif sys.argv[1:] in (["on"], ["off"], ["show"]):
        switch(sys.argv[1])
    else:
        sys.exit("usage: answer.py [on | off | show]")
