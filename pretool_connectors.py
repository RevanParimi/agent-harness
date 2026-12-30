#!/usr/bin/env python3
"""PreToolUse hook for connector calls (owner, 30 Dec 2026: "it would be a failure if it is left unattended and
waiting for user approvals").

Some connector tools show the owner an "Allow once" card and hold the whole turn until it is clicked; the server
asks for it, so no permission mode of ours switches it off. Measured on 30 Dec 2026: delete_trigger waited 709 s and
3,950 s. A hook runs before the card, so a refusal here comes back at once and the work goes on.

- claude-code-remote: only the tools seen to answer without a card pass, in every session. A new tool is refused
  until it has been seen, because one that asks costs hours and one refused wrongly costs a line.
- the owner's claude.ai connectors (mail, documents, Railway): refused in an autopilot phase only. In the owner's own
  chat they are the owner's to use.

Reads the hook's JSON on stdin; prints a deny decision, or nothing (allowed). On its own error it allows the call.
"""
from __future__ import annotations

import json
import os
import sys

REMOTE = "mcp__claude-code-remote__"
ACCOUNT = "mcp__claude_ai_"
# Seen in our own transcripts to answer in under 2 seconds when called alone (30 Dec 2026). get_environment is a read
# and still asks, so "it only reads" is not a reason to add a name here.
ANSWERS_ALONE = {"get_session", "get_trigger", "list_computer_folders", "list_environments", "list_events",
                 "list_sessions", "list_triggers", "report_preview_port", "send_later"}
# The owner's "close my old sessions" (CLAUDE.md section 7): 3 of 4 answered at once, 1 never did.
CHAT_ONLY = {"archive_session"}
WHY = ("Refused at once, so that nothing waits for a click: {tool} can show the owner an approval card that holds the "
       "whole turn. Do not try another connector for the same thing. To start work in the cloud use the RemoteTrigger "
       "tool; to wait, a background command. A clean-up (a spent reminder, an idle session) is left as it is. If only "
       "this call will do, write it under \"Needs you\" and go on with other work.")


def decide(data: dict) -> str | None:
    tool = data.get("tool_name")
    if not isinstance(tool, str):
        return None
    phase = bool(os.environ.get("AUTOPILOT_RUN_ID"))
    if tool.startswith(REMOTE):
        name = tool[len(REMOTE):]
        passes = name in ANSWERS_ALONE or (name in CHAT_ONLY and not phase)
        return None if passes else WHY.format(tool=tool)
    if tool.startswith(ACCOUNT) and phase:
        return WHY.format(tool=tool)
    return None


def main() -> int:
    try:
        why = decide(json.load(sys.stdin))
    except Exception:  # a broken hook must not stop the session
        return 0
    if why:
        print(json.dumps({"hookSpecificOutput": {"hookEventName": "PreToolUse", "permissionDecision": "deny",
                                                 "permissionDecisionReason": why}}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
