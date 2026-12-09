#!/usr/bin/env python3
"""PreToolUse hook for the autopilot's Bash calls: refuse commands known to trap a phase.

Rule 1 (9 Dec 2026): a wait loop on `pgrep -f`. Phase 1209-1356-p3 waited 2 h 45 min on
`until ! pgrep -f guarded_suite.py; do sleep 15; done`: the pattern is in the waiting shell's own
command line and in Claude's prompt, so pgrep never comes back empty. A bracket ("[g]uarded")
does not help, since the prompt still matches. rescue.py frees a phase caught this way; this
hook stops the loop being written.

Reads the hook's JSON on stdin; prints a deny decision, or nothing (allowed). Never fails the
call on its own error.
"""
from __future__ import annotations

import json
import re
import sys

PGREP_LOOP = re.compile(r"\b(?:while|until)\b[^;\n]*?\bpgrep\b[^;\n]*?\s-[A-Za-z]*f")
WHY = ("Refused by the autopilot (rescue rule, 9 Dec 2026): a while/until loop on `pgrep -f` "
       "matches its own shell and Claude's prompt, so it never ends; a phase sat 2 h 45 min on "
       "one. Instead start the long command with run_in_background and wait for its "
       "notification, or wait on its PID: `while kill -0 $PID 2>/dev/null; do sleep 15; done`, "
       "or on a file it writes when done.")


def decide(command: str) -> str | None:
    return WHY if PGREP_LOOP.search(command or "") else None


def main() -> int:
    try:
        data = json.load(sys.stdin)
        if data.get("tool_name") != "Bash":
            return 0
        why = decide(str(data.get("tool_input", {}).get("command", "")))
    except Exception:  # a broken hook must not stop the phase
        return 0
    if why:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse",
                                                 "permissionDecision": "deny",
                                                 "permissionDecisionReason": why}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
