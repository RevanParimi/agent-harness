#!/usr/bin/env python3
"""HARNESS-24: after a test run, a push or a deploy, check it really happened and say so in one line.

The effect itself is looked at, not the command's exit: the suite's log has a verdict for this run; a
test run's output shows that tests ran; the remote's branch is at the pushed commit; the deployment is
that commit. It answers "confirmed", "not known" (no network, no answer, nothing to read) or "no change:
don't retry blindly, don't assume it worked". It only reads: it never pushes, deploys or runs anything
again, never blocks a tool, and as a hook always exits 0.

As a hook of autopilot sessions: PreToolUse (Bash) notes what a suite or deploy run starts from;
PostToolUse and PostToolUseFailure check. A background suite run is said on a later tool call, once. The
runner's push of main (runs/last_push) is followed to its deployment on later tool calls of any phase.

For a session or the runner:  effect_check.py push REPO BRANCH [COMMIT] [--remote NAME]
                              effect_check.py deploy REPO [COMMIT]
                              exit 0 it happened, 1 no change, 2 not known.

A "no change" is a try in HARNESS-9's count (three_tries.py: the same file and the same stop), unless
three_tries counts that call itself.
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import shlex
import shutil
import signal
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import NamedTuple

AP = Path(__file__).resolve().parent
sys.path.insert(0, str(AP))                 # -I leaves the script's own folder out

SENTENCE = "no change: don't retry blindly, don't assume it worked"
DONE, NO, UNKNOWN, WAIT = "confirmed", "no", "not known", "not known yet"
CODES = {DONE: 0, NO: 1, UNKNOWN: 2, WAIT: 2}
FIRST_PRODUCT = "/home/coder/project/StockAgent"
SUITE_DEFAULT = ("guarded_suite.py", "analysis_data/test-guard/guard.log")
IST = timezone(timedelta(hours=5, minutes=30))
CALL_S = 15                 # one git or deployment-list call (EFFECT_TIMEOUT_S)
ALL_S = 40                  # the whole hook
START_S = 60                # a background suite writes "run started" within this
DEPLOY_WAIT_S = 900         # a deployment of a pushed commit appears within this
LOOK_S = 600                # a deployment not settled is asked about again after this (EFFECT_LOOK_S)
FOLLOW_S = 86400            # a push older than this is left alone

ANSI = re.compile(r"\x1b\[[0-9;]*m")
MAYBE = re.compile(r"push|test|suite|railway")      # a command with none of these has nothing to check
TEST_FILE = re.compile(r"(?:^|/)(?:test_\w+|\w+_test)\.py$")
NO_RUN = {"--version", "-V", "--help", "-h", "--collect-only", "--co", "--fixtures", "--markers"}
BACKGROUND = re.compile(r"(?<![&>\d|])&\s*(?:\n|$)|\b(?:nohup|setsid)\b")
TO_FILE = re.compile(r"(?<![\d&<>])(?:1?>>?|&>>?)\s*([^\s;&|<>()]+)")
# The tools' own lines, from the start of a line: the same words quoted in a file or a test's message are not them.
NOT_LOADED = re.compile(r"^(?:ImportError: Failed to import test module|!+ Interrupted: \d+ errors? during collection)", re.M)
NONE_RAN = re.compile(r"^(?:Ran 0 tests? in\b|(?:=+ )?no tests ran in [\d.]+s|collected 0 items\b|(?:#|ℹ) tests 0\s*$)", re.M)
BROKE = re.compile(r"^(?:(?:FAIL|ERROR): \w+ \((?!unittest\.loader)[\w.]+\)|FAILED [^\s:]+\.py::)", re.M)
BARE_COUNT = re.compile(r"^\d+ (?:passed|failed)\b", re.M)
RAN = re.compile(r"^(?:Ran (\d+) tests? in\b|(?:#|ℹ) tests (\d+)\s*$)", re.M)
PYTEST_END = re.compile(r"^(?:=+ )?(\d+ (?:passed|failed|errors?|skipped|xfailed|xpassed|deselected|warnings?|rerun)\b"
                        r"[^\n]*?) in [\d.]+s", re.M)
EXECUTED = re.compile(r"(\d+) (?:passed|failed|errors?|xfailed|xpassed)\b")
RED = re.compile(r"^FAILED\b|\b[1-9]\d* (?:failed|errors?)\b|^(?:#|ℹ) fail [1-9]", re.M)
LIVE = {"SUCCESS", "SLEEPING"}
BUILDING = {"QUEUED", "WAITING", "INITIALIZING", "BUILDING", "DEPLOYING"}
ENDED_BADLY = {"FAILED", "CRASHED", "SKIPPED"}


class Answer(NamedTuple):
    kind: str
    detail: str
    key: str = ""           # what HARNESS-9's count knows this effect by
    counts: bool = True     # False: waiting, or not this phase's try


def line(answer: Answer) -> str:
    detail = " ".join(answer.detail.split())
    if answer.kind == NO:
        return f"EFFECT CHECK: {SENTENCE} ({detail})."
    return f"EFFECT CHECK: {answer.kind}: {detail}."


def setting(name: str, default: int) -> float:
    try:
        return float(os.environ[name])
    except (KeyError, ValueError):
        return default


def run(argv: list[str], cwd: str | None = None) -> tuple[int | None, str]:
    """(exit code, stdout); (None, "") when it could not run or did not answer in time. Never asks
    for a password, takes no lock, and its whole process group ends with it."""
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "SSH_ASKPASS_REQUIRE": "never", "GIT_OPTIONAL_LOCKS": "0"}
    try:
        child = subprocess.Popen(argv, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                 stderr=subprocess.DEVNULL, text=True, errors="replace", start_new_session=True)
    except OSError:
        return None, ""
    try:
        out, _ = child.communicate(timeout=setting("EFFECT_TIMEOUT_S", CALL_S))
        return child.returncode, out
    except BaseException as exc:
        try:
            os.killpg(child.pid, signal.SIGKILL)
        except OSError:
            pass
        child.wait()
        if not isinstance(exc, subprocess.TimeoutExpired):
            raise
        return None, ""


def git(where: str, *args: str) -> str | None:
    code, out = run(["git", "-C", where, *args])
    return out.strip() if code == 0 else None


# -- the command ------------------------------------------------------------------------------------

def steps(command: str, cwd: str | None):
    """(program, its arguments, the folder it runs in, the program as written) for each command of the
    line, read as pretool_bash.py reads it."""
    from pretool_bash import ASSIGN, parse, resolve, unwrap
    env = {"HOME": os.environ.get("HOME", "/")}
    here, stack = cwd, []
    for found in parse(command):
        if found.mark == "(":
            stack.append(here)
            continue
        if found.mark == ")":
            here = stack.pop() if stack else here
            continue
        words, _ = unwrap(found.words)
        for word in found.words[:len(found.words) - len(words)]:
            assigned = ASSIGN.match(word)
            if assigned:
                env[assigned[1]] = assigned[2]
        if not words:
            continue
        head, args = os.path.basename(words[0]), words[1:]
        if head in ("cd", "pushd"):
            here = resolve(next((a for a in args if not a.startswith("-")), env["HOME"]), here, env)
            continue
        yield head, args, here, words[0]


@lru_cache(maxsize=None)
def suite_names(repo: str) -> tuple[str, str]:
    """(the suite's script, its log in the repository): the product's harness.toml, else the first one's."""
    try:
        import config
        values = config.load(repo, str(AP))
        script = next(Path(w).name for w in reversed(values["CFG_SUITE"]) if w.endswith((".py", ".sh")))
        return script, values["CFG_SUITE_LOG"] or SUITE_DEFAULT[1]
    except Exception:
        return SUITE_DEFAULT


def test_step(head: str, args: list[str], written: str, repo: str) -> tuple[str, str] | None:
    """("suite", the script as written) or ("test", what it runs) when this command runs tests."""
    rest, script = args, ""
    if re.match(r"^python[\d.]*$", head):
        if "-m" in args[:-1]:
            at = args.index("-m")
            module, rest = args[at + 1], args[at + 2:]
            if module not in ("pytest", "unittest") or NO_RUN & set(rest):
                return None
            return "test", " ".join([module, *(a for a in rest if not a.startswith("-"))])
        if "-c" in args:
            return None
        script = next((a for a in args if not a.startswith("-")), "")
        rest = args[args.index(script) + 1:] if script else []
    elif head.endswith((".py", ".sh")):
        script = written
    elif head == "pytest" or (head == "node" and "--test" in args) or (head in ("go", "cargo") and args[:1] == ["test"]) \
            or (head == "npm" and (args[:1] == ["test"] or (args[:1] == ["run"] and "".join(args[1:2]).startswith("test")))):
        return None if NO_RUN & set(args) else ("test", " ".join([head, *(a for a in args if not a.startswith("-"))]))
    if not script or NO_RUN & set(rest):
        return None
    if script.endswith(".py") or script.endswith(".sh"):
        if Path(script).name == suite_names(repo)[0]:
            return "suite", script
        if TEST_FILE.search(script):
            return "test", Path(script).name
    return None


def deploy_step(head: str, args: list[str]) -> bool:
    plain, skip = [], False
    for a in args:
        if not skip and not a.startswith("-"):
            plain.append(a)
        skip = a in ("-s", "--service", "-e", "--environment", "-p", "--project")
    return head == "railway" and plain[:1] in (["up"], ["redeploy"], ["deploy"]) and not NO_RUN & set(args)


# -- test runs --------------------------------------------------------------------------------------

def test_result(out: str) -> Answer | None:
    """What a test run's own output says ran, or None when it shows no result."""
    unloaded = len(NOT_LOADED.findall(out))
    ran = sum(int(a or b) for a, b in RAN.findall(out))
    ends = PYTEST_END.findall(out)
    executed = sum(int(n) for end in ends for n in EXECUTED.findall(end))
    if unloaded:                        # unittest counts each file it could not load as one test run
        ran, executed = max(ran - unloaded, 0), 0 if "during collection" in out and not BARE_COUNT.search(out) else executed
    total = ran + executed
    red = bool(RED.search(out) or BROKE.search(out))
    empty = "a test file did not load, so its tests did not run" if unloaded else \
            "no test ran" if NONE_RAN.search(out) else ""
    rows = [row.strip() for row in out.split("\n") if row.strip()]
    if total:
        said = f"the test run wrote a result: {total} tests, {'with failures' if red else 'no failure shown'}"
    elif BROKE.search(out):
        said = "the test run wrote a result, with failures"
    elif empty:
        return Answer(NO, empty)
    elif ends:
        return Answer(NO, "no test ran, they were all skipped or left out")
    elif any(row.startswith("FAILED (") for row in rows):
        said = "the test run wrote a result, with failures"
    elif BARE_COUNT.search(out):
        said = f"the test run wrote a result, {'with failures' if red else 'no failure shown'}"
    elif rows and re.match(r"^OK(?: \(.*\))?$", rows[-1]):
        said = "the test run wrote a result: OK"
    else:
        return None
    return Answer(DONE, said + (f"; but in part of it {empty}" if empty else ""))


def from_file(command: str, cwd: str | None, started: float | None) -> str:
    """The end of the file the command sent its output to, when that was written during this call."""
    if started is None:
        return ""
    env = {**{k: os.environ[k] for k in ("HOME", "TMPDIR") if k in os.environ},
           **dict(re.findall(r"(?:^|[\s;&])([A-Za-z_]\w*)=([^\s;&|'\"$`]+)", command))}
    for target in reversed(TO_FILE.findall(command)):
        path = Path(re.sub(r"\$\{?(\w+)\}?", lambda m: env.get(m[1], m[0]), target.strip("'\"")))
        path = path if path.is_absolute() else Path(cwd or "/nowhere") / path
        try:
            if str(path).startswith("/dev/") or not path.is_file() or path.stat().st_mtime < started - 2:
                continue
            with path.open("rb") as sent:
                sent.seek(max(0, path.stat().st_size - 8000))
                return ANSI.sub("", sent.read().decode(errors="replace"))
        except OSError:
            continue
    return ""


def run_answer(what: str, command: str, out: str, code: int | None, cwd: str | None, started: float | None) -> Answer:
    """A test run that is not the suite. `code`: the exit status of a failed call, else None."""
    key = f"a test run wrote no result ({what[:120]})"
    answer = test_result(out) or test_result(from_file(command, cwd, started))
    if not answer:
        hidden = re.search(r"[|;\n>]", re.sub(r"\d?>&\d", "", command))
        if code is None or hidden:
            return Answer(UNKNOWN, "the output shows no test result, so whether the tests ran cannot be told", key)
        answer = Answer(NO, "the test run ended without writing a result")
    return answer._replace(key=key, counts=code not in (124, 137, 143))


# -- the suite --------------------------------------------------------------------------------------

def suite_start(command: str, script: str, cwd: str | None, repo: str) -> dict | None:
    """What a suite run starts from: its script, its log, the commit."""
    from pretool_bash import resolve
    env = {"HOME": os.environ.get("HOME", "/")}
    path = resolve(script, cwd, env)
    if not path or not os.path.isfile(path):
        return None
    root = git(os.path.dirname(path), "rev-parse", "--show-toplevel")
    sha = git(root, "rev-parse", "--short=7", "HEAD") if root else None
    if not sha:
        return None
    named = re.search(r"\s--log[= ]+([^\s;&|<>]+)", command)
    log = resolve(named[1].strip("'\""), cwd, env) if named else os.path.join(root, suite_names(repo)[1])
    dirty = git(root, "status", "--porcelain", "--untracked-files=no")
    return {"script": os.path.realpath(path), "log": log, "sha": sha, "dirty": dirty != "", "started": time.time()}


def running(script: str) -> bool:
    name = os.path.basename(script)
    for entry in Path("/proc").iterdir():
        if not entry.name.isdigit():
            continue
        try:
            argv = (entry / "cmdline").read_bytes().decode(errors="replace").split("\0")
            if not os.path.basename(argv[0]).startswith(("python", name)):
                continue
            here = os.readlink(entry / "cwd")
            if any(a.endswith(name) and os.path.realpath(os.path.join(here, a)) == script for a in argv):
                return True
        except OSError:
            continue
    return False


def suite_answer(start: dict, ended: bool) -> Answer | None:
    """The verdict the log holds for this run. None: not ended yet, nothing to say."""
    name = start["sha"] + (" with uncommitted changes" if start["dirty"] else "")
    key = "the suite wrote no result"
    try:
        rows = Path(start["log"]).read_text(errors="replace").splitlines()
    except FileNotFoundError:
        rows = []
    except (OSError, TypeError):
        return Answer(UNKNOWN, f"the suite's log for {name} cannot be read", key)
    said = []
    for row in rows:
        found = re.match(r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) IST  (.*)", row)
        if found:
            at = datetime.strptime(found[1], "%Y-%m-%d %H:%M:%S").replace(tzinfo=IST).timestamp()
            said.append((at, found[2]))
    first = next((i for i, (at, text) in enumerate(said)
                  if text.startswith("run started") and at >= int(start["started"]) - 1), None)
    if first is not None:
        for _, text in said[first + 1:]:
            if text.startswith("verdict:"):
                return Answer(DONE, f"the suite wrote a result for {name}: {text[8:].strip()}", key)
            if text.startswith("run started"):
                break
    if not ended and (running(start["script"]) or (first is None and time.time() - start["started"] < START_S)):
        return None
    if first is None:
        return Answer(NO, f"the suite wrote no result for {name}: its log shows no run since the command", key,
                      counts=ended)         # in the background it may only have waited for another run
    return Answer(NO, f"the suite wrote no result for {name}: the run has no verdict in its log", key)


# -- pushes -----------------------------------------------------------------------------------------

def at_remote(where: str, remote: str, ref: str, sha: str, label: str, shown: str) -> Answer:
    """Does the remote's ref hold this commit? Asked of the remote itself."""
    key = f"push to {label} moved nothing"
    code, out = run(["git", "-C", where, "ls-remote", "--", remote, ref])
    if code != 0:
        return Answer(UNKNOWN, f"{shown} did not answer, so whether {sha[:7]} arrived cannot be told", key)
    theirs = next((row.split("\t")[0] for row in out.splitlines() if row.endswith(f"\t{ref}")), None)
    if theirs == sha:
        return Answer(DONE, f"{label} is at {sha[:7]}", key)
    if theirs is None:
        return Answer(NO, f"{label} is not there: {sha[:7]} did not arrive", key)
    if git(where, "cat-file", "-e", f"{theirs}^{{commit}}") is None:
        return Answer(UNKNOWN, f"{label} is at {theirs[:7]}, which this clone does not have; fetch to see "
                               f"whether {sha[:7]} is in it", key)
    if git(where, "merge-base", "--is-ancestor", sha, theirs) is not None:
        return Answer(DONE, f"{label} has {sha[:7]} (it is at {theirs[:7]} now)", key)
    return Answer(NO, f"{label} is at {theirs[:7]}, not at {sha[:7]}", key)


def push_answer(call: list[str], where: str | None, out: str, switched: bool) -> Answer | None:
    """`call`: "push" and its arguments. None: the command sends nothing."""
    from pretool_bash import PUSH_VALUE_OPTS
    plain, repo, skip, other = [], None, False, False
    for a in call[1:]:
        if skip:
            skip = False
            repo = a if repo == "" else repo
        elif a.startswith("--repo"):
            repo, skip = (a.split("=", 1)[1], False) if "=" in a else ("", True)
        elif a in PUSH_VALUE_OPTS:
            skip = True
        elif a == "--dry-run" or re.match(r"^-[^-o]*n", a):
            return None
        elif a in ("--delete", "--all", "--branches", "--mirror", "--tags", "--prune") or re.match(r"^-[^-o]*d", a):
            other = True
        elif not a.startswith("-"):
            plain.append(a)
    remote = repo or (plain[0] if plain else "")
    refspecs = plain if repo else plain[1:]
    unchecked = "so what it changed is not checked"
    if other:
        return Answer(UNKNOWN, f"this form of push (delete, tags or every branch) is one the check does not read, {unchecked}")
    if where is None or git(where, "rev-parse", "--git-dir") is None:
        return Answer(UNKNOWN, f"the repository of this push cannot be told, {unchecked}")
    if any("$" in a or "`" in a for a in [remote, *refspecs]):
        return Answer(UNKNOWN, f"the push names a variable or a command, {unchecked}")
    current = git(where, "symbolic-ref", "-q", "--short", "HEAD")
    if not remote:
        remote = next(filter(None, (git(where, "config", key) for key in (
            f"branch.{current}.pushRemote", "remote.pushDefault", f"branch.{current}.remote"))), "origin")
    shown = remote if re.match(r"^[\w.-]+$", remote) else "the remote"     # an address may hold a password
    if not refspecs:
        refspecs = ["HEAD"]
    worst = None
    for spec in refspecs:
        source, _, dest = spec.lstrip("+").partition(":")
        if not dest:
            dest = current if source == "HEAD" else source
        if not source or not dest or (switched and source == "HEAD"):
            return Answer(UNKNOWN, f"which branch was pushed to cannot be told, {unchecked}")
        sha = git(where, "rev-parse", "-q", "--verify", source)
        if not sha:
            answer = Answer(NO if "does not match any" in out else UNKNOWN,
                            f"there is no {source[:60]} here to have been pushed", f"push of {source[:60]} moved nothing")
        else:
            tag = git(where, "rev-parse", "-q", "--verify", f"refs/tags/{source}") is not None
            ref = dest if dest.startswith("refs/") else f"refs/{'tags' if tag else 'heads'}/{dest}"
            label = f"{shown}/{dest.removeprefix('refs/heads/')}"
            answer = at_remote(where, remote, ref, sha, label, shown)
            if answer.kind == DONE and "Everything up-to-date" in out:
                answer = Answer(NO, f"{label} was already at {sha[:7]}; nothing was sent", answer.key)
        if worst is None or (NO, UNKNOWN, DONE).index(answer.kind) < (NO, UNKNOWN, DONE).index(worst.kind):
            worst = answer
    return worst


# -- deployments ------------------------------------------------------------------------------------

def deployments(repo: str) -> list[tuple[float, str, str]] | None:
    """(created, status, commit) newest first, or None when the list cannot be read."""
    named = os.environ.get("EFFECT_DEPLOY_CMD")
    command = shlex.split(named) if named else [
        shutil.which("railway") or os.path.expanduser("~/.local/bin/railway"), "deployment", "list", "--json"]
    code, out = run(command, cwd=repo)
    if code != 0:
        return None
    try:
        rows = [(datetime.fromisoformat(row["createdAt"].replace("Z", "+00:00")).timestamp(),
                 str(row["status"]).upper(), str((row.get("meta") or {}).get("commitHash") or ""))
                for row in json.loads(out)]
    except (ValueError, KeyError, TypeError, AttributeError):
        return None
    return sorted(rows, reverse=True) or None


def holds(repo: str, commit: str, sha: str) -> bool | None:
    """Is `sha` in `commit`? None when this clone cannot tell."""
    if commit == sha:
        return True
    if not re.match(r"^[0-9a-f]{7,40}$", commit) or git(repo, "cat-file", "-e", f"{commit}^{{commit}}") is None:
        return None
    code, _ = run(["git", "-C", repo, "merge-base", "--is-ancestor", sha, commit])
    return True if code == 0 else False if code == 1 else None


def deploy_answer(repo: str, sha: str, age: float) -> Answer:
    """Is the deployment the pushed commit (or one that holds it)? `age`: seconds since the push."""
    short = sha[:7]
    rows = deployments(repo)
    if rows is None:
        return Answer(UNKNOWN, f"the deployment list could not be read, so whether {short} is live cannot be told")
    has = [holds(repo, commit, sha) for _, _, commit in rows]
    live = next((i for i, row in enumerate(rows) if row[1] in LIVE), None)
    mine = next((i for i, yes in enumerate(has) if yes), None)
    if live is not None and has[live]:
        commit = rows[live][2]
        return Answer(DONE, f"the live deployment is {commit[:7]} (SUCCESS)"
                            + ("" if commit == sha else f", which holds the pushed {short}"))
    unread = Answer(UNKNOWN, f"a deployment is of a commit this clone does not have, so whether {short} is in it "
                             "cannot be told; fetch and look again")
    if mine is None:
        if None in has:
            return unread
        if age < DEPLOY_WAIT_S:
            return Answer(WAIT, f"there is no deployment of {short} yet")
        return Answer(NO, f"there is no deployment of {short}; the newest is of {rows[0][2][:7]} ({rows[0][1]})")
    if None in has[:mine]:
        return unread
    status = rows[mine][1]
    if status in BUILDING:
        return Answer(WAIT, f"the deployment of {short} is {status}, not live yet")
    if status in ENDED_BADLY or (status == "REMOVED" and live is not None):
        on = f"; live is {rows[live][2][:7]}" if live is not None else ""
        return Answer(NO, f"the deployment of {short} ended {status}{on}")
    return Answer(UNKNOWN, f"the deployment of {short} reads {status}, so whether it is live cannot be told")


def new_deployment(repo: str, started: float | None) -> Answer:
    """After a session's own deploy command: did a deployment start?"""
    key = "a deploy command started no deployment"
    rows = deployments(repo)
    if rows is None or started is None:
        return Answer(UNKNOWN, "whether the deploy command started a deployment cannot be read", key)
    created, status, _ = rows[0]
    if created < started - 5:
        return Answer(NO, "no new deployment: the newest one is from before the command", key)
    if status in ENDED_BADLY:
        return Answer(NO, f"the new deployment ended {status}", key)
    return Answer(DONE, f"a new deployment has started; it reads {status}", key)


def pushed_record() -> tuple[float, str] | None:
    """(when, commit) of the runner's last push of main, from runs/last_push."""
    try:
        found = re.match(r"^(\d{4}-\d\d-\d\d \d\d:\d\d) (\w+), \d+ commit\(s\) up to ([0-9a-f]{7,40});",
                         (AP / "runs" / "last_push").read_text())
    except OSError:
        return None
    if not found:
        return None
    zone = timezone.utc if found[2] == "UTC" else IST
    return datetime.strptime(found[1], "%Y-%m-%d %H:%M").replace(tzinfo=zone).timestamp(), found[3]


def locked(path: Path, change):
    """change(data) on a small JSON file under its lock; what it returns."""
    path.parent.mkdir(exist_ok=True)
    with path.with_suffix(".lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        try:
            data = json.loads(path.read_text())
            assert isinstance(data, dict)
        except (OSError, ValueError, AssertionError):
            data = {}
        before = json.dumps(data)
        said = change(data)
        if json.dumps(data) != before:
            part = path.with_suffix(".part")
            part.write_text(json.dumps(data))
            part.replace(path)
    return said


def deploy_due(repo: str, phase: str) -> Answer | None:
    """The runner's last push, followed to its deployment: said when the answer is new to this phase."""
    record = pushed_record()
    if not record or time.time() - record[0] > FOLLOW_S:
        return None
    at, short = record
    name, state = f"{int(at)} {short}", AP / "runs" / "effects.deploy.json"

    def claim(data: dict) -> bool:
        if data.get("push") != name:
            data.clear()
            data["push"] = name
        if data.get("done") or time.time() - data.get("looked", 0) < setting("EFFECT_LOOK_S", LOOK_S):
            return False
        data["looked"] = time.time()      # two tool calls ending at once ask once
        return True

    if not locked(state, claim):
        return None
    sha = git(repo, "rev-parse", "-q", "--verify", f"{short}^{{commit}}")
    if not sha:
        answer = Answer(UNKNOWN, f"the pushed commit {short} is not in this clone")
    else:
        answer = at_remote(repo, "origin", "refs/heads/main", sha, "origin/main", "origin")
        if answer.kind == DONE:
            answer = deploy_answer(repo, sha, time.time() - at)
    answer = answer._replace(detail=f"the runner's push of {short}: {answer.detail}", counts=False, key="")

    def said(data: dict) -> bool:
        if data.get("push") != name:
            return False
        data["done"] = answer.kind == DONE
        news = f"{phase}|{answer.kind}|{answer.detail}"
        new, data["said"] = data.get("said") != news, news
        return new

    return answer if locked(state, said) else None


# -- HARNESS-9's count ------------------------------------------------------------------------------

def count(phase: str, command: str, out: str, code: int | None, answer: Answer) -> str | None:
    """A "no change" is a try in the three-tries count; a confirmed effect clears it. The message at the
    third, or None. A call three_tries.py counts itself is not counted again."""
    if not answer.key or (answer.kind == NO and not answer.counts) or answer.kind not in (NO, DONE):
        return None
    try:
        import three_tries
        from agentlog import Redactor
        redact = Redactor()
        text = three_tries.normal(redact(f"effect check: {answer.key}"))
        if answer.kind == DONE:
            if (AP / "runs" / f"{phase}.tries.json").exists():
                three_tries.with_state(phase, lambda state: state["errors"].pop(text, None))
            return None
        seen = three_tries.clipped(out)
        if three_tries.BUSY.search(seen) or three_tries.errors(command, seen, code is not None, redact):
            return None
        error = {"text": text, "kind": "effect", "key": three_tries.digest(text)}
        return three_tries.with_state(phase, lambda state: three_tries.tally(state, [error]))
    except Exception as exc:                # the answer is still said
        print(f"effect_check: not counted: {type(exc).__name__}", file=sys.stderr)
        return None


# -- the hook ---------------------------------------------------------------------------------------

def before(command: str, cwd: str | None, repo: str) -> dict:
    """What to remember of a call that is about to run."""
    note = {}
    for head, args, here, written in steps(command, cwd):
        found = test_step(head, args, written, repo)
        if found:
            note["started"] = time.time()
            if found[0] == "suite":
                start = suite_start(command, found[1], here, repo)
                if start:
                    note["suite"] = start
        if deploy_step(head, args):
            note["started"] = time.time()
    return note


def check(command: str, out: str, code: int | None, cwd: str | None, note: dict, repo: str) -> list[Answer]:
    """The effects of one call that has ended."""
    from pretool_bash import git_call, resolve
    found = list(steps(command, cwd))
    answers, tests = [], None
    for i, (head, args, here, written) in enumerate(found):
        if head == "git":
            folder, call = git_call(args)
            if call[:1] == ["push"]:
                where = resolve(folder, here, {"HOME": os.environ.get("HOME", "/")}) if folder else here
                switched = any(h == "git" and git_call(a)[1][:1] in (["checkout"], ["switch"])
                               for h, a, _, _ in found[i + 1:])
                answers.append(push_answer(call, where, out, switched))
        elif deploy_step(head, args):
            answers.append(new_deployment(repo, note.get("started")))
        else:
            tests = test_step(head, args, written, repo) or tests
    if tests and tests[0] == "suite":
        refused = re.search(r"\[guard\] not started: .*(?:already running|holds)", out)
        if refused:
            answers.append(Answer(NO, "the suite did not start: another guarded run holds the box",
                                  "the suite did not start", counts=False))
        elif "suite" in note:
            answers.append(suite_answer(note["suite"], ended=True))
        else:
            answers.append(Answer(UNKNOWN, "what this suite run started from was not noted, so its result is not checked"))
    elif tests:
        answers.append(run_answer(tests[1], command, out, code, cwd, note.get("started")))
    return [a for a in answers if a]


def hook(data: dict, env: dict) -> str | None:
    phase, event = env.get("AUTOPILOT_RUN_ID", ""), data.get("hook_event_name")
    if not phase or "/" in phase or data.get("agent_id"):
        return None
    args = data.get("tool_input") if isinstance(data.get("tool_input"), dict) else {}
    command = str(args.get("command") or "") if data.get("tool_name") == "Bash" else ""
    cwd, repo = data.get("cwd"), env.get("AUTOPILOT_PHASE_REPO") or env.get("AUTOPILOT_REPO") or FIRST_PRODUCT
    state, call = AP / "runs" / f"{phase}.effects.json", str(data.get("tool_use_id") or "last")
    if event == "PreToolUse":
        note = before(command, cwd, repo) if MAYBE.search(command) else {}
        if note:
            locked(state, lambda held: held.setdefault("calls", {}).__setitem__(call, note))
        return None
    if event not in ("PostToolUse", "PostToolUseFailure"):
        return None

    said: list[tuple[Answer, str, int | None]] = []
    note = locked(state, lambda held: held.get("calls", {}).pop(call, {})) if command and state.exists() else {}
    if command and MAYBE.search(command) and not data.get("is_interrupt"):
        code = None
        if event == "PostToolUseFailure":
            error = str(data.get("error") or "")
            found = re.match(r"Exit code (\d+)\n?", error)
            code, out = (int(found[1]), error[found.end():]) if found else (None, "")
            ran = found is not None             # otherwise the command never ran
        else:
            got = data.get("tool_response") if isinstance(data.get("tool_response"), dict) else {}
            out = f"{got.get('stdout') or ''}\n{got.get('stderr') or ''}"
            ran = not got.get("interrupted")
            if got.get("backgroundTaskId") or BACKGROUND.search(command):
                ran = False
                if "suite" in note:
                    locked(state, lambda held: held.setdefault("waiting", []).append(note["suite"]))
        if ran:
            out = "\n".join(row[:2000] for row in ANSI.sub("", out).split("\n"))
            said += [(answer, out, code) for answer in check(command, out, code, cwd, note, repo)]

    if state.exists():
        def ended(held: dict) -> list[Answer]:
            answers, still = [], []
            for start in held.get("waiting", []):
                answer = suite_answer(start, ended=False)
                if answer:
                    answers.append(answer)
                else:
                    still.append(start)
            if "waiting" in held:
                held["waiting"] = still
            return answers
        said += [(answer, "", None) for answer in locked(state, ended)]
    if command:
        due = deploy_due(repo, phase)
        said += [(due, "", None)] if due else []

    lines = []
    for answer, out, code in said:
        lines.append(line(answer))
        stop = count(phase, command, out, code, answer)
        lines += [stop] if stop else []
    return "\n".join(lines) or None


# -- the command line -------------------------------------------------------------------------------

def cli(argv: list[str]) -> int:
    remote = "origin"
    if "--remote" in argv[:-1]:
        at = argv.index("--remote")
        remote, argv = argv[at + 1], argv[:at] + argv[at + 2:]
    if argv[:1] == ["push"] and len(argv) in (3, 4):
        repo, branch = argv[1], argv[2]
        sha = git(repo, "rev-parse", "-q", "--verify", f"{argv[3] if len(argv) == 4 else branch}^{{commit}}")
        shown = remote if re.match(r"^[\w.-]+$", remote) else "the remote"
        answer = at_remote(repo, remote, f"refs/heads/{branch}", sha, f"{shown}/{branch}", shown) if sha \
            else Answer(UNKNOWN, f"that commit is not in {repo}")
    elif argv[:1] == ["deploy"] and len(argv) in (2, 3):
        repo, record = argv[1], pushed_record()
        named = argv[2] if len(argv) == 3 else record[1] if record else "origin/main"
        sha = git(repo, "rev-parse", "-q", "--verify", f"{named}^{{commit}}")
        # With no record of when it was pushed, a missing deployment is "not known yet", never "no change".
        age = time.time() - record[0] if record and sha and sha.startswith(record[1]) else 0
        answer = deploy_answer(repo, sha, age) if sha else Answer(UNKNOWN, f"that commit is not in {repo}")
    else:
        print(__doc__.split("For a session or the runner:")[1].split("A \"no change\"")[0].strip(), file=sys.stderr)
        return 2
    print(line(answer))
    return CODES[answer.kind]


def late(*_) -> None:
    raise TimeoutError("the effect check ran out of time")


def main(argv: list[str]) -> int:
    if argv:
        try:
            return cli(argv)
        except Exception as exc:
            print(line(Answer(UNKNOWN, f"the check could not run ({type(exc).__name__})")))
            return 2
    try:
        data = json.load(sys.stdin)
        signal.signal(signal.SIGALRM, late)
        signal.alarm(ALL_S)
        said = hook(data, dict(os.environ))
        if said:
            print(json.dumps({"hookSpecificOutput": {
                "hookEventName": data["hook_event_name"], "additionalContext": said}}))
    except Exception as exc:                      # a hook must never stop a phase
        print(f"effect_check: {type(exc).__name__}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
