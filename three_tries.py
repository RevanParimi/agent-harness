#!/usr/bin/env python3
"""HARNESS-9: after 3 failed tries at the same error, a phase stops and asks the owner.

A hook of autopilot sessions, for PostToolUse (Bash and the file tools) and PostToolUseFailure
(Bash). A try is counted per error, never per identical call:

  * a failing test, by its name and its last error line (unittest and pytest, piped or not);
  * a run that shows only "FAILED" or "N failed", for the test files its command names;
  * a crash, by the last line of its traceback;
  * any other command that exits non-zero, by its program and the last line that names an error.

A failing test or a crash counts again only after a file was changed: looking at the same failure
twice is not a second try. Waiting does not count (sleep and wait loops, timeouts, a run another run
holds, a call moved to the background), nor do searches and listings that find nothing, a refusal by
a safety rail, or a subagent's calls. A pass resets: the same test file (or the whole folder) passing,
or the same command succeeding.

On the third try the phase is told to stop and ask, with a recommended option; each later try of
the same error gets a short reminder. It never blocks a tool and always exits 0. Its state is
runs/<id>.tries.json: the redacted error lines and counts, no command text.

Does nothing outside an autopilot phase (no AUTOPILOT_RUN_ID).
"""
from __future__ import annotations

import fcntl
import hashlib
import json
import os
import re
import sys
from pathlib import Path

AP = Path(__file__).resolve().parent
sys.path.insert(0, str(AP))                 # -I leaves the script's own folder out

TRIES = 3
KEPT = 200                                  # errors remembered in one phase
NAMED = 3                                   # errors a message names
WAIT_EXITS = (124, 137, 143)                # a timeout or a kill: not a try
FILE_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")

ANSI = re.compile(r"\x1b\[[0-9;]*m")
HEREDOC = re.compile(r"<<-?[ \t]*(['\"]?)(\w+)\1([^\n]*)\n.*?^\t*\2[ \t]*$", re.S | re.M)
SPLIT = re.compile(r"&&|\|\||[;|\n]|(?<![>&\d])&(?![>&\d])")
WRAPPERS = re.compile(r"^(?:[({!\s]+|\w+=(?:\"[^\"]*\"|'[^']*'|\S*)\s+|(?:nice(?:\s+-n)?(?:\s+-?\d+)?|timeout(?:\s+-\S+(?:\s+\d+\w?)?)*\s+\d+\w?"
                      r"|time|env|nohup|setsid|stdbuf(?:\s+-\S+)*|then|do|else|if|while|until)\s+)+")
QUIET = {"cd", "echo", "printf", "true", "false", "export", "set", "unset", "source", ".", ":", "sleep", "wait", "pwd",
         "date", "mkdir", "touch", "done", "fi", "for", "}", ")", "exit", "read", "local", "trap", "kill", "pgrep"}
READS = {"cat", "ls", "grep", "egrep", "rg", "find", "head", "tail", "sed", "awk", "wc", "stat", "test", "[", "diff",
         "which", "file", "du", "df", "jq", "sort", "uniq", "cut", "tr", "less", "more", "column", "cmp"}
RUNNERS = re.compile(r"^(?:python[\d.]*|pytest|node|npm|make|bash|sh)$")

WAITS = re.compile(r"(?:^|[;&|(\n]|\bdo\s)\s*(?:sleep|while|until|wait|pgrep)\b")
BUSY = re.compile(r"(?i)already running|still running|holds it|command timed out")
SOURCE_FILE = r"[\w./$~{}-]*\.(?:py|sh|js|mjs|ts|tsx|jsx|yaml|yml|json|toml|html|css|md|sql|cfg|ini)\b"
CHANGES = re.compile(r"\bsed\s+(?:-\w+\s+)*-i|\bgit\s+apply\b|(?:^|[;&|]\s*)patch\s|(?:>>?|\btee\s+(?:-a\s+)?)\s*[\"']?"
                     + SOURCE_FILE + r"|\.write_text\(|\bopen\([^)\n]*,\s*['\"][wax]b?\+?['\"]|\.write\(")

UNIT = re.compile(r"^(?:ERROR|FAIL): (\w+) \(([\w.]+)\)", re.M)
UNIT_END = re.compile(r"^(?:-{20,}\nRan |={20,})", re.M)
PYTEST = re.compile(r"^(?:FAILED|ERROR) ([^\s:]+\.py(?:::[^\s\[]+(?:\[.*?\])?)*)(?: - (.*))?$", re.M)
RAISED = re.compile(r"^(?:[\w.]*(?:Error|Exception|Exit|Interrupt|Warning|Failure|Timeout)\b|[\w.]+: ).*$", re.M)
MODULE = re.compile(r"\b(test_\w+)(?=\.[A-Z]|\.py)")
SUMMARY = re.compile(r"^FAILED \(|^(?:=+ )?\d+ failed\b", re.M)
PASSED = re.compile(r"^OK(?: \(.*\))?\s*$|\b\d+ passed\b", re.M)
FAILED = re.compile(r"^FAILED|\b\d+ (?:failed|errors?)\b", re.M)
ERROR_WORD = re.compile(r"(?i)\b(?:error|fatal|fail(?:ed|ure|s)?|refused|denied|not found|no such|cannot|can't|unable"
                        r"|invalid|unauthorized|forbidden|unreachable)\b|\w+Error\b")

LOGIN = re.compile(r"(?i)unauthori[sz]ed|forbidden|permission denied|not logged in|\blog ?in\b|authentication"
                   r"|credential|token (?:has )?(?:expired|invalid)|\b40[13]\b")
NETWORK = re.compile(r"(?i)connection (?:refused|reset|timed out)|could not resolve|unreachable|temporary failure"
                     r"|\b50[234]\b")
OPTIONS = (
    (LOGIN, "the owner logs in or grants the access (give the exact command); meanwhile leave this story blocked and "
            "take the next ready one."),
    (NETWORK, "leave it for a later phase: the other end is not answering. Record it and take the next ready story."),
)
PARK = ("park the story: commit the unfinished change on story/<ID> (never on main), write what the three tries were "
        "into its receipt, set it blocked, and take the next ready story.")


def normal(line: str) -> str:
    """The error line without what changes from try to try."""
    line = re.sub(r"0x[0-9a-fA-F]+", "0x?", line)
    line = re.sub(r"\bline \d+", "line ?", line)
    line = re.sub(r"\d{4}-\d\d-\d\d[T ]\d\d:\d\d(?::\d\d(?:[.,]\d+)?)?(?:Z|[+-]\d\d:?\d\d)?", "<time>", line)
    line = re.sub(r"\b\d+(?:\.\d+)?\s?(?:ms|s|seconds)\b", "<duration>", line)
    line = re.sub(r"/tmp/[^\s:'\"]+", "/tmp/…", line)
    line = re.sub(r"\b(?=[0-9a-f]*\d)[0-9a-f]{8,40}\b", "<hex>", line)
    return " ".join(line.split())[:240]


def programs(command: str) -> list[tuple[str, str]]:
    """(program, its arguments) of each step of a shell line, without heredoc bodies."""
    found = []
    for step in SPLIT.split(HEREDOC.sub(r"\3", command)):
        words = WRAPPERS.sub("", step.strip()).split(maxsplit=1)
        if words:
            found.append((words[0].rsplit("/", 1)[-1], words[1] if len(words) > 1 else ""))
    return found


def label(steps: list[tuple[str, str]]) -> str | None:
    """The program a failure is put down to: the first step that does more than read or move about."""
    for name, rest in steps:
        if name in QUIET or name in READS or not re.match(r"^[\w.+-]+$", name):
            continue
        script = re.search(r"([\w-]+\.(?:py|sh|js))\b", rest)
        return f"{name} {script[1]}" if script else name
    return None


def test_errors(out: str) -> list[tuple[str, list[str]]]:
    """(error, the test modules it belongs to) for each failing test the output names."""
    found = []
    heads = list(UNIT.finditer(out))
    for i, head in enumerate(heads):
        block = out[head.end():heads[i + 1].start() if i + 1 < len(heads) else len(out)]
        raised = RAISED.findall(UNIT_END.split(block)[0])
        found.append((f"{head[2]}.{head[1]}: {raised[-1] if raised else 'failed'}", MODULE.findall(head[2] + ".X")))
    for line in ([] if heads else PYTEST.finditer(out)):
        found.append((f"{line[1]}: {line[2] or said_above(out, line[1]) or 'failed'}", MODULE.findall(line[1])))
    return found


def said_above(out: str, test: str) -> str | None:
    """pytest cuts the message off a long summary line: the failure's last "E" line, under its own heading."""
    name = test.split("::", 1)[-1].replace("::", ".")
    block = re.search(rf"^_+ {re.escape(name)} _+$(.*?)(?=^_{{3,}} |^={{3,}}|\Z)", out, re.S | re.M)
    lines = re.findall(r"^E +(\S.*)$", block[1], re.M) if block else []
    return lines[-1] if lines else None


def crash_line(out: str) -> str | None:
    if "Traceback (most recent call last):" not in out:
        return None
    for line in out.rsplit("Traceback (most recent call last):", 1)[1].split("\n")[1:]:
        if line and not line[0].isspace():
            return line
    return None


def errors(command: str, out: str, failed: bool, code_key: str) -> list[tuple[str, str, list[str]]]:
    """(error, kind, test modules) of one Bash call. `failed`: it exited non-zero."""
    out = ANSI.sub("", out)
    steps = programs(command)
    # What a command that only reads prints is something that happened before, not a new try.
    if not failed and not any(RUNNERS.match(name) or name.endswith((".py", ".sh")) for name, _ in steps):
        return []
    named = test_errors(out)
    if named:
        return [(normal(text), "test", modules) for text, modules in named]
    if SUMMARY.search(out) and re.search(r"\b(?:pytest|unittest)\b", command):
        targets = sorted(set(re.findall(r"\b(test_\w+)", command)))
        return [(f"tests failed in {' '.join(targets)}"[:240], "test", targets)] if targets else []
    line = crash_line(out)
    if line:
        text = normal(line)
        if ":" not in line:                       # no message of its own: two scripts are two errors
            text = f"{text} (in {label(steps) or 'a script'}, command {code_key[:6]})"
        return [(text, "crash", [])]
    program = label(steps) if failed else None
    if not program or WAITS.search(command):
        return []
    hits = [row for row in out.split("\n") if ERROR_WORD.search(row)]
    return [(f"{program}: {normal(hits[-1])}", "exit", [])] if hits else []


def covers(command: str, error: str, modules: list[str]) -> bool:
    """Does a passing run of this command show that this test error is gone?"""
    if re.search(r"\bdiscover\b|guarded_suite", command):
        return True
    if "pytest" in command and "test_" not in command and " -k" not in command:
        return True
    if not any(re.search(rf"\b{re.escape(name)}\b", command) for name in modules):
        return False
    chosen = re.findall(r"-k[= ]+[\"']?(\w+)|::(\w+)|\.[A-Z]\w*\.(test_\w+)", command)
    return not chosen or any(word in error for match in chosen for word in match if word)


def judge(state: dict, command: str, out: str, failed: bool, redact) -> str | None:
    """Count one Bash call into the state; the message for the phase, or None."""
    held = state["errors"]
    key = hashlib.sha1(" ".join(command.split()).encode()).hexdigest()[:16]
    if CHANGES.search(command):
        state["edits"] += 1
    found = errors(command, out, failed, key)
    if not found:
        if not failed:
            passed = PASSED.search(out) and not FAILED.search(out)
            seen = {normal(row) for row in out.split("\n")}
            for text, entry in list(held.items()):
                if entry["kind"] == "test":
                    gone = passed and covers(command, text, entry["modules"])
                else:
                    gone = key == entry["key"] and not any(row and text.endswith(row) for row in seen)
                if gone:
                    del held[text]
        return None
    stop, again = [], []
    for raw, kind, modules in found:
        text = redact(raw, 300)
        entry = held.pop(text, None) or {"count": 0, "seen": -1, "said": False}
        held[text] = entry                        # the newest last, so the oldest is dropped first
        entry.update(kind=kind, key=key, modules=modules)
        if kind != "exit" and entry["seen"] == state["edits"]:
            continue                              # the same failure looked at again
        entry.update(count=entry["count"] + 1, seen=state["edits"])
        if entry["count"] >= TRIES:
            (again if entry["said"] else stop).append(text)
            entry["said"] = True
    for text in list(held)[:-KEPT]:
        del held[text]
    if stop:
        return message(stop)
    if again:
        more = f" (and {len(again) - 1} more)" if len(again) > 1 else ""
        return (f"AUTOPILOT STOP (HARNESS-9), again: {held[again[0]]['count']} tries have failed at\n  {again[0]}{more}\n"
                "You were told to stop: record the question and the recommended option, and end the phase.")
    return None


def message(stop: list[str]) -> str:
    option = next((text for rule, text in OPTIONS if rule.search(stop[0])), PARK)
    others = "".join(f"\n  also: {text}" for text in stop[1:NAMED])
    if len(stop) > NAMED:
        others += f"\n  and {len(stop) - NAMED} more"
    return (f"AUTOPILOT STOP (HARNESS-9): {TRIES} tries have failed at the same error:\n  {stop[0]}{others}\n"
            "Stop trying it now: no fourth attempt. Ask the owner, with a recommended option.\n"
            f"Recommended: {option}\n"
            "Write the question (the error, what the tries were, this option, and yours if you have a better one) into "
            "the story's blocked_reason and under \"Needs you\" in your summary, and make the phone push \"Needs you: "
            "...\". If other work can go on, end the phase as DONE; only if nothing else can, write NEEDS_OWNER and "
            "wait, as the autopilot protocol says.")


def handle(data: dict, env: dict) -> str | None:
    run = env.get("AUTOPILOT_RUN_ID", "")
    if not run or "/" in run or data.get("agent_id"):
        return None
    tool, args = data.get("tool_name"), data.get("tool_input") or {}
    failed = data.get("hook_event_name") == "PostToolUseFailure"
    if tool in FILE_TOOLS:
        if failed:
            return None
        command, out = None, ""
    elif tool == "Bash":
        command = str(args.get("command") or "")
        if failed:
            error = str(data.get("error") or "")
            code = re.match(r"Exit code (\d+)\n?", error)
            if data.get("is_interrupt") or not code or int(code[1]) in WAIT_EXITS:
                return None                       # not a command that ran and failed
            out = error[code.end():]
        else:
            got = data.get("tool_response")
            got = got if isinstance(got, dict) else {}
            if got.get("interrupted") or got.get("backgroundTaskId"):
                return None
            out = f"{got.get('stdout') or ''}\n{got.get('stderr') or ''}"
        if BUSY.search(out) and not test_errors(out):
            return None
    else:
        return None
    runs = AP / "runs"
    runs.mkdir(exist_ok=True)
    with (runs / f"{run}.tries.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)          # two tool calls can end at once
        path = runs / f"{run}.tries.json"
        try:
            state = json.loads(path.read_text())
            state["edits"], state["errors"] = int(state["edits"]), dict(state["errors"])
        except (OSError, ValueError, KeyError, TypeError):
            state = {"edits": 0, "errors": {}}
        said = None
        if command is None:
            state["edits"] += 1
        else:
            from agentlog import Redactor
            said = judge(state, command, out, failed, Redactor())
        part = path.with_suffix(".part")
        part.write_text(json.dumps(state))
        part.replace(path)
    return said


def main() -> int:
    try:
        data = json.load(sys.stdin)
        said = handle(data, dict(os.environ))
        if said:
            print(json.dumps({"hookSpecificOutput": {
                "hookEventName": data["hook_event_name"], "additionalContext": said}}))
    except Exception as exc:                      # a hook must never stop a phase
        print(f"three_tries: {type(exc).__name__}: {exc}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
