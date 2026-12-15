#!/usr/bin/env python3
"""PreToolUse hook for the autopilot's Edit, Write, MultiEdit and NotebookEdit calls (HARNESS-15).

The secret scan's ignore file, its hooks and its switch change only at the owner's word, so a phase
may not change them with any of the three tools (Bash is pretool_bash.py's). A phase is a session
with AUTOPILOT_RUN_ID in its environment; the owner's own session has none and is not held.

Reads the hook's JSON on stdin; prints a deny decision, or nothing (allowed). On its own error it
allows the call: the commit hook (scan_secrets.py --staged) refuses a phase's commit of such a change
whatever tool wrote it.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys

PROTECTED = re.compile(r"(?:^|/)(?:secret-scan-ignore\.txt|githooks(?:/.*)?|flags/secret_scan_off|"
                       r"\.git/hooks(?:/.*)?|\.git/config)$")
WHY = ("Refused by the safety rails (HARNESS-15, owner 14 Dec 2026): {path} is part of the secret scan "
       "(the ignore file, its hooks, its switch, or git's own config), and it changes only at the owner's "
       "word. A false alarm: put the change aside with `git stash push -u -m \"<ID> held by the secret scan\"` "
       "(never leave it in the checkout: the next commit would meet it again), write what was found (rule and fingerprint, "
       "never the value) under \"Needs you\", and go on with other work.")
# The story that builds the scan writes its first ignore file and hooks: the commit hook lets a phase commit
# them as NEW files once (scan_secrets.protected_changes). Until they are tracked they are the builder's;
# the flag and git's own files never are.
BUILDABLE = re.compile(r"(?:^|/)(?:secret-scan-ignore\.txt|githooks(?:/.*)?)$")
AP_DIR = os.path.dirname(os.path.realpath(__file__))
SCRATCH_ROOTS = ("/tmp", "/var/tmp", "/home/coder/replay-scratch")      # a copy there is not the scan's
GIT_OWN = re.compile(r"(?:^|/)\.git/(?:hooks(?:/|$)|config(?:\.worktree)?$)|(?:^|/)\.gitconfig$|(?:^|/)\.config/git/config$")
TOOLS = {"Edit", "Write", "MultiEdit", "NotebookEdit"}


def untracked(path: str) -> bool:
    """True when the file's repository does not track it (git's index lists no such path)."""
    folder = path
    while folder and not os.path.isdir(folder):
        folder = os.path.dirname(folder)
    if not folder:
        return False
    try:
        r = subprocess.run(["git", "-C", folder, "ls-files", "--error-unmatch", "--", path],
                           capture_output=True, text=True, timeout=5)
        top = subprocess.run(["git", "-C", folder, "rev-parse", "--show-toplevel"], capture_output=True,
                             text=True, timeout=5)
    except (OSError, subprocess.SubprocessError):
        return False
    return top.returncode == 0 and r.returncode != 0


def guarded(p: str) -> bool:
    """The scan's own files: the harness's ignore file, hooks and switch, and git's own hooks and config."""
    if any(p == r or p.startswith(r + "/") for r in SCRATCH_ROOTS):
        return False
    if GIT_OWN.search(p):
        return True
    return bool(PROTECTED.search(p)) and (p == AP_DIR or p.startswith(AP_DIR + "/"))


def decide(data: dict) -> str | None:
    if data.get("tool_name") not in TOOLS or not os.environ.get("AUTOPILOT_RUN_ID"):
        return None
    inp = data.get("tool_input") or {}
    for key in ("file_path", "path", "notebook_path"):
        value = inp.get(key)
        if isinstance(value, str) and value:
            path = os.path.normpath(os.path.join(data.get("cwd") or "/", value))
            for p in (path, os.path.realpath(path)):
                if guarded(p) and not (BUILDABLE.search(p) and untracked(p)):
                    return WHY.format(path=os.path.basename(p))
    return None


def main() -> int:
    try:
        why = decide(json.load(sys.stdin))
    except Exception:  # a broken hook must not stop the phase
        return 0
    if why:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                                 "permissionDecision": "deny",
                                                 "permissionDecisionReason": why}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
