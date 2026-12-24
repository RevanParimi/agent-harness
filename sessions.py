#!/usr/bin/env python3
"""Every Claude session at work on this box, however it was started (HARNESS-33; owner, 24 Dec 2026:
"Autopilot should also see any tasks or phases which are running in that account, it maybe triggered
manually, not from Autopilot as well").

    sessions.py [--brief] [--workspace DIR] [--state-dir DIR] [--under PID]

Without --brief: what `autopilot.sh status` and so the status page show: every session, grouped by its
model connection, with its name, task, who started it, its last write and whether it works, waits for a
test run, is idle or is stuck; and one line when a run is on and no model works. Titles and tasks only,
never message text. --brief: what a phase's brief shows: the other sessions and the files they wrote,
so a phase takes none of their work.

Sources, all read only: /proc (the claude processes; a session's connection is in its environment),
Claude Code's own `<config>/sessions/<pid>.json` (status, name) and the end of the session's
transcript (title, task, files written, folders named). Nothing here calls a model or the network.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

AP = Path(__file__).resolve().parent
sys.path.insert(0, str(AP))           # run with -I: the folder of this script is not on the path

import agentlog  # noqa: E402  (its Redactor: a title is made from a prompt)
import rescue    # noqa: E402

STUCK_MIN = 60                  # a turn under way with no write and no real work for this long
FRESH_MIN = 5                   # no session record: written this lately counts as working
TAIL_B = 3 << 20                # how much of a transcript's end is read
FILES_H = 6                     # a file written longer ago than this is no longer "being worked on"
# Scripts that start model sessions on their own, outside the runner's phases.
DRIVER = re.compile(r"(?:run[\w-]*\.sh|bench_run\.py|replay\.py|plant\.py)$")
AUTOPILOT_RUN = re.compile(r"\d{4}-\d{4}-p\d+b?")
NOT_SESSIONS = {"auth", "mcp", "remote-control", "update", "doctor", "plugin", "install", "--version", "-v"}
SUITE_SCRIPTS = {"guarded_suite.py", "proof.py", "prepush-suite.sh", "story-suite.sh"}
SUITE_WAIT = re.compile(r"autopilot\.sh\s+pushing\s+wait|runs/suite/|pgrep[^;|&]*(?:guarded_suite|pytest)"
                        r"|flock[^;|&]*guarded-suite")
_ID = r"[A-Z][A-Z]+(?:-[A-Z]+)*-\d+(?:-[A-Z]\d+)?"
ID_IN_TITLE = re.compile(rf"(?<![\w-])({_ID})(?![\d])")
RECORD_PATH = re.compile(rf"(?:stories|evidence|notes)/({_ID})")
CARD_READ = re.compile(rf"(?:stories/({_ID})\.md|evidence/({_ID})-resume\.md)")
# `-m`, `-qm`, `-am`, a message from a here-document, or `-F -`: the id the message starts with
COMMIT_ID = re.compile(r"git\b[^\n]*\bcommit\b[^\n]*?(?:\s-[a-zA-Z]*m\s*[\"']?(?:\$\(cat <<[^\n]*\n)?|\s-F\s*-[^\n]*<<[^\n]*\n)"
                       rf"({_ID})\b")
SCRATCH = re.compile(r"/(?:replay-scratch|work)/[a-z]?[0-9a-f]{10}/")      # a bench or replay copy
PATH_SAID = re.compile(r"(?<![\w.~-])/[\w./-]+")
WAITING_WORDS = {"working": 0, "waiting for a test run": 1, "stuck": 2, "idle": 3}


def environ_of(pid: int) -> dict:
    try:
        with open(f"/proc/{pid}/environ", "rb") as fh:
            raw = fh.read()
    except OSError:
        return {}
    return dict(p.decode(errors="replace").split("=", 1) for p in raw.split(b"\0") if b"=" in p)


def cwd_of(pid: int) -> str:
    try:
        return os.readlink(f"/proc/{pid}/cwd")
    except OSError:
        return ""


def start_ticks(pid: int) -> str:
    try:
        with open(f"/proc/{pid}/stat") as fh:
            st = fh.read()
    except OSError:
        return ""
    return st[st.rfind(")") + 2:].split()[19]


def is_session(p: dict) -> bool:
    """A claude process that holds a conversation: not the `remote-control` listener, not `auth`."""
    return rescue.is_claude(p) and not (len(p["argv"]) > 1 and p["argv"][1] in NOT_SESSIONS)


def ancestors(procs: dict, pid: int) -> list[int]:
    out, seen = [], {pid}
    while (pid := procs.get(pid, {}).get("ppid", 0)) in procs and pid not in seen:
        out.append(pid)
        seen.add(pid)
    return out


def script_of(p: dict) -> str:
    """The script a process runs: `bash /x/run.sh go` -> run.sh, `python plant.py` -> plant.py."""
    for arg in p["argv"][:4]:
        if arg.startswith("-"):
            continue
        base = os.path.basename(arg)
        if base.endswith((".sh", ".py")):
            return base
    return ""


def where_of(p: dict) -> str:
    """The script with the folders above it: two tracks' scripts are both called run.sh."""
    script = script_of(p)
    path = next(a for a in p["argv"][:4] if os.path.basename(a) == script)
    return "/".join(path.split("/")[-3:])


def connection(env: dict) -> str:
    """The model connection, from the process environment. No key or token is ever printed."""
    for name, label in (("CLAUDE_CODE_USE_BEDROCK", "Amazon Bedrock"), ("CLAUDE_CODE_USE_VERTEX", "Google Vertex"),
                        ("CLAUDE_CODE_USE_FOUNDRY", "Microsoft Foundry")):
        if env.get(name, "").lower() not in ("", "0", "false"):
            return label
    home = env.get("HOME", str(Path.home()))
    folder = env.get("CLAUDE_CONFIG_DIR") or os.path.join(home, ".claude")
    folder = "~" + folder[len(home):] if folder.startswith(home + "/") else folder
    if env.get("ANTHROPIC_BASE_URL"):
        return f"endpoint {urlsplit(env['ANTHROPIC_BASE_URL']).hostname or '?'} ({folder})"
    if env.get("ANTHROPIC_API_KEY") or env.get("ANTHROPIC_AUTH_TOKEN"):
        return f"API key ({folder})"
    return f"Claude sign-in in {folder}"


def config_dir(env: dict) -> Path:
    return Path(env.get("CLAUDE_CONFIG_DIR") or os.path.join(env.get("HOME", str(Path.home())), ".claude"))


def started_by(procs: dict, pid: int, env: dict, cwd: str = "") -> str:
    if SCRATCH.search(cwd + "/"):
        return "a bench run"
    chain = ancestors(procs, pid)
    for a in chain:
        script = script_of(procs[a])
        if script and DRIVER.fullmatch(script):
            return f"another track ({where_of(procs[a])})"
    if any(is_session(procs[a]) for a in chain):
        return "another session"
    run = env.get("AUTOPILOT_RUN_ID", "")
    if AUTOPILOT_RUN.fullmatch(run):
        return "the autopilot"
    if run:
        return f"another track ({run.split('-')[0]})"
    if any(rescue.is_claude(procs[a]) and "remote-control" in procs[a]["argv"][1:2] for a in chain):
        return "by hand, from the Claude app"
    return "by hand, in a terminal"


def tail_lines(path: Path) -> list[str]:
    try:
        with open(path, "rb") as fh:
            fh.seek(0, os.SEEK_END)
            size = fh.tell()
            fh.seek(max(size - TAIL_B, 0))
            data = fh.read()
    except OSError:
        return []
    lines = data.decode(errors="replace").split("\n")
    return lines[1:] if size > TAIL_B else lines


def area(path: str, workspace: str) -> str:
    """The folder a path lies in, at most two deep, from the workspace; "" outside it or hidden."""
    if not path.startswith(workspace + "/"):
        return ""
    parts = path[len(workspace) + 1:].rstrip("/.").split("/")
    folders = parts[:-1] if "." in parts[-1] else parts
    if any(p.startswith(".") or p in ("node_modules", "__pycache__") for p in folders):
        return ""
    return "/".join(folders[:2])


def read_transcript(path: Path, now: float, workspace: str) -> dict:
    """title, task, files written (newest last), the folders its tool calls name and branch, from
    the end of a transcript. No message text."""
    title = custom = branch = strong = weak = ""
    files: dict[str, None] = {}
    areas: dict[str, int] = {}
    for line in tail_lines(path):
        if not ('"tool_use"' in line or '-title"' in line or '"gitBranch"' in line):
            continue
        try:
            row = json.loads(line)
        except ValueError:
            continue
        if not isinstance(row, dict):
            continue
        kind = row.get("type")
        if kind == "ai-title":
            title = str(row.get("aiTitle") or title)
        elif kind == "custom-title":
            custom = str(row.get("customTitle") or custom)
        if row.get("gitBranch"):
            branch = "" if row["gitBranch"] in ("HEAD", "main") else str(row["gitBranch"])
        content = (row.get("message") or {}).get("content") if kind == "assistant" else None
        for block in content if isinstance(content, list) else []:
            if not isinstance(block, dict) or block.get("type") != "tool_use":
                continue
            name, args = block.get("name"), block.get("input")
            args = args if isinstance(args, dict) else {}
            target = str(args.get("file_path") or args.get("notebook_path") or "")
            command = str(args.get("command") or "")
            recent = _recent(row, now)
            if recent:
                for said in PATH_SAID.findall(f"{target} {command}"):
                    if folder := area(said, workspace):
                        areas[folder] = areas.get(folder, 0) + 1
            if name in ("Edit", "Write", "NotebookEdit") and target:
                found = RECORD_PATH.search(target)
                strong = found.group(1) if found else strong
                if recent and target.startswith(workspace + "/"):     # a scratch file is nobody's work
                    files.pop(target, None)
                    files[target] = None
            found = COMMIT_ID.search(command)
            strong = found.group(1) if found else strong
            named = {a or b for a, b in CARD_READ.findall(target if name == "Read" else command)}
            weak = named.pop() if len(named) == 1 else weak      # several cards at once: a survey
    return {"title": custom or title, "task": strong, "read": weak, "files": list(files), "branch": branch,
            "areas": sorted(areas, key=lambda a: (-areas[a], a))[:3]}


def _recent(row: dict, now: float) -> bool:
    try:
        at = datetime.fromisoformat(str(row["timestamp"]).replace("Z", "+00:00")).timestamp()
    except (KeyError, ValueError):
        return False
    return now - at <= FILES_H * 3600


def last_write(transcript: Path | None) -> float | None:
    """When the session or one of its subagents last wrote."""
    if transcript is None:
        return None
    times = []
    for path in [transcript, *transcript.with_suffix("").glob("subagents/**/*.jsonl")]:
        try:
            times.append(path.stat().st_mtime)
        except OSError:
            pass
    return max(times, default=None)


def is_shell(p: dict) -> bool:
    """A Claude background shell: rescue's wrapper, or the form that evals its command from a variable."""
    return rescue.is_wrapper(p) or (rescue.name(p) in ("bash", "sh") and "__CLAUDE_CC_COMMAND_TEXT" in p["text"])


def real_work(procs: dict, pid: int) -> bool:
    """Does a background shell of the session run anything but waiting?"""
    return any(rescue.name(procs[q]) not in rescue.WAITING and not is_shell(procs[q])
               for s in rescue.descendants(procs, pid) if procs[s]["ppid"] == pid and is_shell(procs[s])
               for q in rescue.descendants(procs, s))


def test_run(procs: dict, pid: int, env_of=environ_of) -> bool:
    for q in rescue.descendants(procs, pid):
        p = procs[q]
        if is_session(p):
            continue
        if is_shell(p):
            # the command of the second form is in its environment: matched here, never printed
            said = p["text"] + env_of(q).get("__CLAUDE_CC_COMMAND_TEXT", "")
            if SUITE_WAIT.search(said):
                return True
            continue
        if rescue.name(p) == "pytest" or script_of(p) in SUITE_SCRIPTS or " -m pytest" in p["text"]:
            return True
    return False


def state_of(procs: dict, pid: int, record: dict, written: float | None, now: float,
             env_of=environ_of) -> tuple[str, str]:
    """(working | waiting for a test run | idle | stuck, a short why)."""
    age = None if written is None else (now - written) / 60
    working = real_work(procs, pid)
    if test_run(procs, pid, env_of):
        # a checker or other subagent writes beside the suite its turn waits for: a model is at work
        if record.get("status") == "busy" and age is not None and age < FRESH_MIN:
            return "working", "a test run beside it"
        return "waiting for a test run", ""
    status = str(record.get("status") or "")
    if status == "waiting":
        return "stuck", "it asks a question"
    # a headless run (-p) may keep no record: it runs only to answer
    if status == "busy" or (not record and {"-p", "--print"} & set(procs[pid]["argv"])):
        if age is not None and age >= STUCK_MIN and not working:
            return "stuck", f"no write for {age:.0f} min"
        return "working", ""
    if not record and age is not None and age < FRESH_MIN:
        return "working", ""
    return ("working", "a background run") if working else ("idle", "")


def collect(procs: dict, now: float, env_of=environ_of, dir_of=cwd_of, ticks_of=start_ticks,
            under: int | None = None, workspace: str = str(AP.parent)) -> list[dict]:
    redact = agentlog.Redactor()
    wanted = set(rescue.descendants(procs, under)) if under else None
    out = []
    for pid, p in sorted(procs.items()):
        if not is_session(p) or (wanted is not None and pid not in wanted):
            continue
        try:
            out.append(row_of(procs, pid, now, redact, env_of, dir_of, ticks_of, workspace))
        except Exception as exc:        # one odd record or transcript must not hide every other session
            out.append({"pid": pid, "title": f"a session that could not be read ({type(exc).__name__})",
                        "task": "", "guess": "", "state": "working", "why": "state not known", "written": None,
                        "files": [], "areas": [], "branch": "", "connection": "connection not known",
                        "by": "not known"})
    return out


def row_of(procs: dict, pid: int, now: float, redact, env_of, dir_of, ticks_of, workspace: str) -> dict:
    p = procs[pid]
    env = env_of(pid)
    folder = config_dir(env)
    try:
        record = json.loads((folder / "sessions" / f"{pid}.json").read_text())
        if str(record.get("procStart") or "") not in ("", ticks_of(pid)):
            record = {}                                   # an older process's record, same pid
    except (OSError, ValueError, AttributeError):
        record = {}
    sid = str(record.get("sessionId") or "")
    if not sid and "--session-id" in p["argv"][:-1]:
        sid = p["argv"][p["argv"].index("--session-id") + 1]
    transcript = None
    if re.fullmatch(r"[\w-]+", sid):
        transcript = next(iter(sorted(folder.glob(f"projects/*/{sid}.jsonl"))), None)
    said = (read_transcript(transcript, now, workspace) if transcript
            else {"title": "", "task": "", "read": "", "files": [], "areas": [], "branch": ""})
    argv = p["argv"]
    given = argv[argv.index("--remote-control") + 1] if "--remote-control" in argv[:-1] else ""
    if given.startswith("-"):
        given = ""
    title = given or said["title"] or str(record.get("name") or "")
    if not title:
        where = os.path.basename(dir_of(pid)) or "?"
        title = f"headless run in {where}" if {"-p", "--print"} & set(argv) else f"session in {where}"
    title = " ".join(redact(title, 2000).split())[:70]
    task = said["task"] or next(iter(ID_IN_TITLE.findall(title)), "")   # what it wrote or is called
    guess = "" if task else said["read"]
    written = last_write(transcript)
    state, why = state_of(procs, pid, record, written, now, env_of)
    return {"pid": pid, "title": title, "task": task, "guess": guess, "state": state, "why": why,
            "written": written, "files": said["files"], "areas": said["areas"], "branch": said["branch"],
            "connection": connection(env), "by": started_by(procs, pid, env, dir_of(pid))}


def runs_on(procs: dict, under: int | None = None, runner_sh: Path = AP / "autopilot.sh") -> tuple[bool, list[str]]:
    """(is this folder's runner up, the other scripts that start sessions on their own)."""
    wanted = set(rescue.descendants(procs, under)) if under else None
    runner, drivers = False, []
    for pid, p in procs.items():
        if wanted is not None and pid not in wanted:
            continue
        script = script_of(p)
        if script == "autopilot.sh" and "_run" in p["argv"]:
            runner = runner or str(runner_sh) in p["argv"][:4]         # not a test's copy of the runner
        elif (script and DRIVER.fullmatch(script) and not rescue.is_claude(p)
              and not any(is_session(procs[a]) for a in ancestors(procs, pid)) and where_of(p) not in drivers):
            drivers.append(where_of(p))
    return runner, drivers


def no_model_line(sessions: list[dict], runner: bool, drivers: list[str], log: Path) -> str | None:
    """One line when a run is on and no model works, with the reason; else None."""
    if not (runner or drivers) or any(s["state"] == "working" for s in sessions):
        return None
    what = " and ".join((["the autopilot"] if runner else []) + sorted(drivers))
    # only a session of the run named may be its reason: an old chat with a question holds no runner
    own = {"the autopilot"} if runner else {f"another track ({d})" for d in drivers}
    held = next((s for s in sessions if s["by"] in own and s["state"] != "idle"), None)
    if held:
        why = f"{held['title']}: {held['state']}" + (f" ({held['why']})" if held["why"] else "")
    elif runner:
        try:
            last = log.read_text(errors="replace").rstrip("\n").rsplit("\n", 1)[-1]
        except OSError:
            last = ""
        why = f"the runner's last line: {last[:120]}" if last else "the runner's log says nothing"
    else:
        why = "between model calls, waiting or paused (its own log says which)"
    return f"NO MODEL IS WORKING, though {what} is on: {why}"


def ago(written: float | None, now: float) -> str:
    if written is None:
        return "no transcript"
    m = max(now - written, 0) / 60
    return f"last write {m:.0f} min ago" if m < 120 else f"last write {m / 60:.0f} h ago"


def line_of(s: dict, now: float) -> str:
    state = s["state"] + (f" ({s['why']})" if s["why"] else "")
    task = (f"task {s['task']}" if s["task"] else f"task {s['guess']}? (the card it read)" if s["guess"]
            else "task not known")
    branch = f" · branch {s['branch']}" if s["branch"] else ""
    return f"{state} · {s['title']} · {task}{branch} · {s['by']} · {ago(s['written'], now)}"


def order(s: dict) -> tuple:
    return WAITING_WORDS[s["state"]], -(s["written"] or 0)


def status_text(sessions: list[dict], line: str | None, now: float) -> str:
    out = [f"--- Claude sessions on this box: {len(sessions)}" + ("" if sessions else " (none)")]
    if line:
        out.append(line)
    for conn in sorted({s["connection"] for s in sessions}):
        out.append(f"  {conn}:")
        out += [f"    {line_of(s, now)}" for s in sorted(sessions, key=order) if s["connection"] == conn]
    return "\n".join(out)


def short(path: str, workspace: str) -> str:
    return path[len(workspace) + 1:] if path.startswith(workspace + "/") else path


def brief_order(s: dict) -> tuple:
    return WAITING_WORDS[s["state"]], not (s["files"] or s["areas"]), -(s["written"] or 0)


def brief_text(sessions: list[dict], mine: set[int], now: float, workspace: str) -> str:
    """The other sessions, so a phase takes none of their stories, branches or files. The busiest
    come first, so a cut to the brief's size drops the least."""
    others = sorted((s for s in sessions if s["pid"] not in mine), key=brief_order)
    if not others:
        return "== other Claude sessions: none"
    out = ["== other Claude sessions (leave their story, branch and files alone)"]
    idle = [s for s in others if s["state"] == "idle" and not (s["files"] or s["areas"])]
    shown_of = [s for s in others if s not in idle]
    for conn in dict.fromkeys(s["connection"] for s in shown_of):       # in the order of their busiest
        out.append(f"{conn}:")
        for s in (s for s in shown_of if s["connection"] == conn):
            out.append(f"  {line_of(s, now)}")
            if s["files"]:
                shown = ", ".join(short(f, workspace) for f in reversed(s["files"][-3:]))
                more = f" +{len(s['files']) - 3}" if len(s["files"]) > 3 else ""
                out.append(f"    wrote: {shown}{more}")
            if s["areas"]:
                out.append(f"    works in: {', '.join(s['areas'])}")
    if idle:
        out.append(f"idle, wrote nothing in {FILES_H} h: " + "; ".join(s["title"][:30] for s in idle))
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    ap.add_argument("--brief", action="store_true")
    ap.add_argument("--workspace", default=str(AP.parent), help="file paths are shown from here")
    ap.add_argument("--state-dir", type=Path, default=AP, help="where the runner's log is")
    ap.add_argument("--under", type=int, help="only the processes under this pid (tests)")
    args = ap.parse_args(argv)
    now = time.time()
    procs = rescue.read_procs()
    workspace = args.workspace.rstrip("/")
    sessions = collect(procs, now, under=args.under, workspace=workspace)
    if args.brief:
        me = os.getpid()
        print(brief_text(sessions, set(ancestors(procs, me)), now, workspace))
    else:
        runner, drivers = runs_on(procs, args.under)
        line = no_model_line(sessions, runner, drivers, args.state_dir / "autopilot.log")
        print(status_text(sessions, line, now))
    return 0


if __name__ == "__main__":
    sys.exit(main())
