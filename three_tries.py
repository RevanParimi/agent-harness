#!/usr/bin/env python3
"""HARNESS-9: after 3 failed tries at the same error, a phase stops and asks the owner.

A hook of autopilot sessions, for PostToolUse (Bash and the file tools) and PostToolUseFailure
(Bash). A try is counted per error, never per identical call:

  * a failing test, by its name and its error line (unittest and pytest, piped or not);
  * a run that shows only "FAILED" or "N failed", by the test files its command names and the counts;
  * a crash, by the last line of its traceback;
  * any other command that exits non-zero, by its program, the last line that names an error and the
    rest of what it printed (digits left out).

A failing test or a crash counts again only after code changed (or, for a script written into the
command, after the script did): looking at the same failure twice is not a second try. Waiting does
not count (polling loops, a sleep of 30 s or more, timeouts, a run another run holds, a call moved to
the background), nor do searches and listings that find nothing, a refusal by a safety rail, or a
subagent's calls. A pass resets: the same tests (or the whole folder) passing, or the same program
and subcommand succeeding.

On the third try the phase is told to stop and ask, with a recommended option; each later try of
the same error gets a short reminder. It never blocks a tool and always exits 0. Its state is
runs/<id>.tries.json: the redacted error lines, counts and hashes, no command text.

Does nothing outside an autopilot phase (no AUTOPILOT_RUN_ID).
"""
from __future__ import annotations

import fcntl
import fnmatch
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
LINE_MAX = 2000                             # characters of an output line that are looked at
WAIT_EXITS = (124, 137, 143)                # a timeout or a kill: not a try
FILE_TOOLS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
NOT_CODE = re.compile(r"(?:\.(?:md|txt|log|out|rst|csv|jsonl)|(?:^|/)STATE\.json)$")

ANSI = re.compile(r"\x1b\[[0-9;]*m")
HEREDOC = re.compile(r"<<-?[ \t]*(['\"]?)(\w+)\1([^\n]*)\n.*?^\t*\2[ \t]*$", re.S | re.M)
QUOTED = re.compile(r"'[^']*'|\"(?:\\.|[^\"\\])*\"")
SPLIT = re.compile(r"&&|\|\||[;|\n]|(?<![>&\d])&(?![>&\d])")
HIDES_EXIT = re.compile(r"[|;\n]")
WRAPPERS = re.compile(r"^(?:[({!\s]+|\w+=(?:\"[^\"]*\"|'[^']*'|\S*)\s+|(?:nice(?:\s+-n)?(?:\s+-?\d+)?|timeout(?:\s+-\S+(?:\s+\d+\w?)?)*\s+\d+\w?"
                      r"|time|env|nohup|setsid|stdbuf(?:\s+-\S+)*|then|do|else|if|while|until)\s+)+")
QUIET = {"cd", "echo", "printf", "true", "false", "export", "set", "unset", "source", ".", ":", "sleep", "wait", "pwd",
         "date", "mkdir", "touch", "done", "fi", "for", "}", ")", "exit", "read", "local", "trap", "kill", "pgrep"}
READS = {"cat", "ls", "grep", "egrep", "rg", "find", "head", "tail", "sed", "awk", "wc", "stat", "test", "[", "diff",
         "which", "file", "du", "df", "jq", "sort", "uniq", "cut", "tr", "less", "more", "column", "cmp"}
RUNNERS = re.compile(r"^(?:python[\d.]*|pytest|node|npm|make|bash|sh)$")
INLINE = re.compile(r"\b(?:python[\d.]*|node|bash|sh)\s+(?:-\w+\s+)*-[ce]\b")

# A long wait: a polling loop, or a sleep of half a minute or more. A short pause before a check is not one.
WAITS = re.compile(r"\b(?:while|until)\b[\s\S]*\b(?:sleep|pgrep)\b|\bsleep\s+(?:[3-9]\d|\d{3,}|\d+[mh])\b")
BUSY = re.compile(r"(?i)already running|still running|holds it|command timed out")
SOURCE_FILE = r"[\w./$~{}-]*\.(?:py|sh|js|mjs|ts|tsx|jsx|yaml|yml|json|toml|html|css|sql|cfg|ini)\b"
CHANGES = re.compile(
    r"\bsed\s+(?:-\w+\s+)*-i|\bperl\s+-\w*i|\bruff\b[^\n;|&]*--fix|(?:^|[;&|\n]\s*)patch\s"
    r"|\bgit\s+(?:-C\s+\S+\s+)?(?:apply\b|restore\b|revert\b|cherry-pick\b|rebase\b|pull\b|merge(?![\w-])|reset\s+--hard"
    r"|stash\s+(?:pop|apply)|checkout\s[^\n;|&]*\s--\s)"
    r"|(?:^|[;&|\n]\s*)(?:cp|mv)\s[^\n;|&]*" + SOURCE_FILE
    # written to by the shell; output dumped into /tmp is not a change of code
    + r"|(?:>>?|\btee\s+(?:-a\s+)?)\s*[\"']?(?!/tmp/[\w./-]*\.(?:json|html|yaml|yml|sql|css)\b)" + SOURCE_FILE
    + r"|\.write_text\(|\bopen\([^)\n]*,\s*['\"][wax]b?\+?['\"]|\.write\(")

UNIT = re.compile(r"^(?:ERROR|FAIL): (\w+) \(([\w.]+)\)", re.M)
UNIT_END = re.compile(r"^(?:-{20,}\nRan |={20,})", re.M)
PYTEST = re.compile(r"^(?:FAILED|ERROR) ([^\s:]+\.py(?:::[^\s\[:]+(?:\[.*?\])?)*)(?: - (.*))?$", re.M)
RAISED = re.compile(r"^(?:[\w.]*(?:Error|Exception|Exit|Interrupt|Warning|Failure|Timeout)\b|[\w.]+: ).*$", re.M)
MODULE = re.compile(r"\b(test_\w+)(?=\.[A-Z]|\.py)")
SUMMARY = re.compile(r"^FAILED \(|^(?:=+ )?\d+ failed\b", re.M)
COUNTS = re.compile(r"\b(?:failures=\d+|errors=\d+|\d+ failed|\d+ errors?)\b")
PASSED = re.compile(r"^OK(?: \(.*\))?\s*$|\b\d+ passed\b", re.M)
FAILED = re.compile(r"^FAILED|\b\d+ (?:failed|errors?)\b", re.M)
ERROR_WORD = re.compile(r"(?i:\b(?:error|fatal|fail(?:ed|ure|s)?|refused|denied|not found|no such|cannot|can't|unable"
                        r"|invalid|unauthorized|forbidden|unreachable)\b)|Error\b")

LOGIN = re.compile(r"(?i)unauthori[sz]ed|forbidden|permission denied|not logged in|login required|please (?:log|sign) ?in"
                   r"|authentication|(?:invalid|missing|expired|no) credentials?|token (?:has )?(?:expired|invalid)")
NETWORK = re.compile(r"(?i)connection (?:refused|reset|timed out)|could not resolve|unreachable|temporary failure"
                     r"|\b50[234] (?:bad gateway|service unavailable|gateway)")
OPTIONS = (
    (LOGIN, "the owner logs in or grants the access (give the exact command); leave this story blocked and end the "
            "phase, so the next one does other ready work."),
    (NETWORK, "leave it for a later phase: the other end is not answering. Record it and end the phase."),
)
PARK = ("park the story: commit the unfinished change on story/<ID> (never on main), write what the three tries were "
        "into its receipt, set it blocked, and end the phase.")


def digest(text: str) -> str:
    return hashlib.sha1(" ".join(text.split()).encode()).hexdigest()[:16]


def normal(line: str) -> str:
    """The error line without what changes from try to try."""
    line = re.sub(r"0x[0-9a-fA-F]+", "0x?", line)
    line = re.sub(r"\bline \d+", "line ?", line)
    line = re.sub(r"\d{4}-\d\d-\d\d[T ]\d\d[:_]\d\d(?:[:_]\d\d(?:[.,_]\d+)?)?(?:Z|[+-]\d\d:?\d\d)?", "<time>", line)
    line = re.sub(r"\b\d+(?:\.\d+)?\s?(?:ms|s|seconds)\b", "<duration>", line)
    line = re.sub(r"/tmp/[^\s:'\"]+", "/tmp/…", line)
    line = re.sub(r"\b(?=[0-9a-f]*\d)[0-9a-f]{8,40}\b", "<hex>", line)
    return " ".join(line.split())[:240]


def bare(command: str) -> str:
    """The command without heredoc bodies and quoted text: what the shell itself would split."""
    return QUOTED.sub('""', HEREDOC.sub(r"\3", command))


def programs(command: str) -> list[tuple[str, str]]:
    """(program, its arguments) of each step of a shell line."""
    found = []
    for step in SPLIT.split(bare(command)):
        words = WRAPPERS.sub("", step.strip()).split(maxsplit=1)
        if words:
            found.append((words[0].rsplit("/", 1)[-1], words[1] if len(words) > 1 else ""))
    return found


def is_run(steps: list[tuple[str, str]]) -> bool:
    """Does the command run code? One that only reads prints what happened before."""
    return any(RUNNERS.match(name) or name.endswith((".py", ".sh")) for name, _ in steps)


def culprit(steps: list[tuple[str, str]]) -> tuple[str, str] | None:
    """The step a failure is put down to: the first that does more than read or move about."""
    for name, rest in steps:
        if name not in QUIET and name not in READS and re.match(r"^[\w.+-]+$", name):
            return name, rest
    return None


def label(step: tuple[str, str]) -> str:
    script = re.search(r"([\w-]+\.(?:py|sh|js))\b", step[1])
    return f"{step[0]} {script[1]}" if script else step[0]


def verb(step: tuple[str, str]) -> str:
    """Program and subcommand: `git commit`, `python3 load.py`. The same with other arguments is the same work."""
    name, words = step[0], step[1].split()
    while name == "git" and len(words) > 1 and words[0] in ("-C", "-c"):
        words = words[2:]
    first = next((word for word in words if word[0] not in "-\"<>0123456789"), "")
    return f"{name} {first}".strip()


def said_above(out: str, test: str) -> str | None:
    """pytest cuts the message off a long summary line: the failure's first "E" line, under its own heading."""
    name = test.split("::", 1)[-1].replace("::", ".")
    block = re.search(rf"^_+ {re.escape(name)} _+$(.*?)(?=^_{{3,}} |^={{3,}}|\Z)", out, re.S | re.M)
    line = re.search(r"^E +(\S.*)$", block[1], re.M) if block else None
    return line[1] if line else None


def test_errors(out: str, command: str = "") -> list[tuple[str, list[str]]]:
    """(error, the test modules it belongs to) for each failing test the output names."""
    found = []
    heads = list(UNIT.finditer(out))
    for i, head in enumerate(heads):
        block = out[head.end():heads[i + 1].start() if i + 1 < len(heads) else len(out)]
        raised = RAISED.findall(UNIT_END.split(block)[0])
        modules = MODULE.findall(head[2] + ".X")
        if head[2].startswith("__main__"):        # a test file run as a script: its name is in the command
            modules = re.findall(r"\b(test_\w+)\.py", command)
        found.append((f"{head[2]}.{head[1]}: {raised[-1] if raised else 'failed'}", modules))
    for line in ([] if heads else PYTEST.finditer(out)):
        said = line[2]
        if not said or said.endswith("..."):
            said = said_above(out, line[1]) or said or "failed"
        found.append((f"{line[1]}: {said}", MODULE.findall(line[1])))
    return found


def crash_line(out: str) -> str | None:
    if "Traceback (most recent call last):" not in out:
        return None
    for line in out.rsplit("Traceback (most recent call last):", 1)[1].split("\n")[1:]:
        if line and not line[0].isspace():
            return None if line.startswith("BrokenPipeError") else line      # `| head` closing the pipe
    return None


def errors(command: str, out: str, failed: bool, redact) -> list[dict]:
    """The errors of one Bash call. `failed`: it exited non-zero."""
    steps = programs(command)
    # Exit 0 is a success unless a pipe or a second command hid the status, and a reader only repeats.
    if not failed and not (is_run(steps) and HIDES_EXIT.search(bare(command).strip())):
        return []

    def error(text: str, kind: str, **more) -> dict:
        return {"text": normal(redact(text[:LINE_MAX])), "kind": kind, **more}

    named = test_errors(out, command)
    if named:
        return [error(text, "test", modules=modules) for text, modules in named]
    if not failed and PASSED.search(out) and not FAILED.search(out):
        return []                                 # a green run that logs a traceback is green
    if SUMMARY.search(out) and re.search(r"\b(?:pytest|unittest)\b", command):
        targets = sorted(set(re.findall(r"\b(test_\w+)", command)))
        counts = ", ".join(COUNTS.findall(out))
        return [error(f"tests failed in {' '.join(targets)} ({counts})", "test", modules=targets)] if targets else []
    step = culprit(steps)
    inline = bool(HEREDOC.search(command) or INLINE.search(command))
    reset_by = digest(command if inline or not step else verb(step))
    line = crash_line(out)
    if line:
        if ":" not in line:                       # no message of its own: two scripts are two errors
            line = f"{line} (in {label(step) if step else 'a script'}, command {digest(command)[:6]})"
        return [error(line, "crash", key=reset_by, code=digest(command) if inline else "")]
    if not failed or not step or WAITS.search(bare(command)):
        return []
    rows = [row[:LINE_MAX] for row in out.split("\n") if row.strip()]
    hits = [row for row in rows if ERROR_WORD.search(row)]
    if not hits:
        return []
    output = digest("\n".join(re.sub(r"\d+", "N", normal(row)) for row in rows[-200:]))
    return [error(f"{label(step)}: {hits[-1]}", "exit", key=reset_by, output=output)]


def covers(command: str, error: str, modules: list[str]) -> bool:
    """Does a passing run of this command show that this test error is gone?"""
    chosen = [chain.rsplit("::", 1)[-1] for chain in re.findall(r"(?:::\w+)+", command)]
    chosen += [test or cls for cls, test in re.findall(r"\btest_\w+\.([A-Z]\w*)(?:\.(test_\w+))?", command)]
    picked = re.search(r"\s-k[= ]*(\"[^\"]*\"|'[^']*'|\w+)", command)
    if picked:
        words = re.findall(r"\w+", picked[1])
        if "not" in words:
            return False
        chosen += [word for word in words if word not in ("and", "or")]
    if chosen and not any(re.search(rf"\b{re.escape(word)}\b", error) for word in chosen):
        return False
    pattern = re.search(r"\s-p[= ]*[\"']?([\w*?.\[\]]*\.py)", command)
    if re.search(r"\bdiscover\b", command):
        if pattern:
            return any(fnmatch.fnmatch(f"{name}.py", pattern[1]) for name in modules)
        return not picked
    if "guarded_suite" in command:
        return True
    if re.search(r"\bpytest\b", command) and "test_" not in command and not picked and " -m " not in command.split("pytest", 1)[1]:
        folders = re.findall(r"(?<!\S)(?!-)((?:[\w.-]+/)+[\w.-]*|tests)(?!\S)", command.split("pytest", 1)[1])
        return not folders or any(error.startswith(folder.rstrip("/") + "/") for folder in folders)
    return any(re.search(rf"\b{re.escape(name)}\b", command) for name in modules)


def reset(held: dict, command: str, out: str) -> None:
    """A successful call: drop the errors it shows to be gone."""
    steps = programs(command)
    passed = is_run(steps) and PASSED.search(out) and not FAILED.search(out)
    worked = {digest(command)} | {digest(verb(step)) for step in steps}
    seen = {normal(row) for row in out.split("\n")}
    for name, entry in list(held.items()):
        if entry["kind"] == "test":
            gone = passed and covers(command, entry["text"], entry["modules"])
        else:
            gone = entry["key"] in worked and not any(row and entry["text"].endswith(row) for row in seen)
        if gone:
            del held[name]


def judge(state: dict, command: str, out: str, failed: bool, redact) -> str | None:
    """Count one Bash call into the state; the message for the phase, or None."""
    held = state["errors"]
    if CHANGES.search(command):
        state["edits"] += 1
    found = errors(command, out, failed, redact)
    if not found:
        if not failed:
            reset(held, command, out)
        return None
    stop, again = [], []
    for error in found:
        name = f"{error['text']} #{error['output']}" if error["kind"] == "exit" else error["text"]
        entry = held.pop(name, None) or {"count": 0, "seen": -1, "code": "", "said": False}
        held[name] = entry                        # the newest last, so the oldest is dropped first
        rewritten = error.get("code", "") != entry["code"]
        entry.update({k: v for k, v in error.items() if k != "output"})
        if error["kind"] != "exit" and entry["seen"] == state["edits"] and not rewritten:
            continue                              # the same failure looked at again
        entry.update(count=entry["count"] + 1, seen=state["edits"])
        if entry["count"] >= TRIES:
            (again if entry["said"] else stop).append(entry)
            entry["said"] = True
    for name in list(held)[:-KEPT]:
        del held[name]
    if stop:
        return message(stop)
    if again:
        more = f" (and {len(again) - 1} more)" if len(again) > 1 else ""
        return (f"AUTOPILOT STOP (HARNESS-9), again: {again[0]['count']} tries have failed at\n  {again[0]['text']}{more}\n"
                "You were told to stop: record the question and the recommended option, and end the phase.")
    return None


def message(stop: list[dict]) -> str:
    first = stop[0]["text"]
    # A test's own words ("401 != 200", a class named Login) say nothing about a login or a host.
    option = PARK if stop[0]["kind"] == "test" else next((text for rule, text in OPTIONS if rule.search(first)), PARK)
    others = "".join(f"\n  also: {entry['text']}" for entry in stop[1:NAMED])
    if len(stop) > NAMED:
        others += f"\n  and {len(stop) - NAMED} more"
    return (f"AUTOPILOT STOP (HARNESS-9): {TRIES} tries have failed at the same error:\n  {first}{others}\n"
            "Stop trying it now: no fourth attempt. Ask the owner, with a recommended option.\n"
            f"Recommended: {option}\n"
            "Write the question (the error, what the tries were, this option, and yours if you have a better one) into "
            "the story's blocked_reason and under \"Needs you\" in your summary, and make the phone push \"Needs you: "
            "...\". If other work can go on, end the phase as DONE; only if nothing else can, write NEEDS_OWNER and "
            "wait, as the autopilot protocol says.")


def clipped(out: str) -> str:
    return "\n".join(line[:LINE_MAX] for line in ANSI.sub("", out).split("\n"))


def handle(data: dict, env: dict) -> str | None:
    run = env.get("AUTOPILOT_RUN_ID", "")
    if not run or "/" in run or data.get("agent_id"):
        return None
    tool, args = data.get("tool_name"), data.get("tool_input") or {}
    failed = data.get("hook_event_name") == "PostToolUseFailure"
    if tool in FILE_TOOLS:
        if failed or NOT_CODE.search(str(args.get("file_path") or args.get("notebook_path") or "")):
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
        out = clipped(out)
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
