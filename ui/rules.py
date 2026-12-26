#!/usr/bin/env python3
"""What the harness is allowed to do: the Rules page. Read-only, from the files that hold the rules.

    python3 ui/rules.py --harness /home/coder/project/autopilot

The rules of this reading are in RULES.md; change both together. No rule is told from memory: a number comes from the code that holds it,
a guard is tried with an invented command as Claude would call it, and what is only written down is quoted from the owner's instructions.
What cannot be found is None, and the page says so.
"""
from __future__ import annotations

import argparse
import bisect
import collections
import contextlib
import fcntl
import functools
import json
import os
import re
import subprocess
import sys
import tempfile
import tomllib
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.append(str(HERE))

import health  # noqa: E402
import night  # noqa: E402
import receipts  # noqa: E402

IST = night.IST
WEEK = 7
LATELY_D = 7
PUSHES_D = 14
COMPARE_D = 35             # the two copies of the push hours are compared over a whole month: the 1st and the Mondays are in it
AHEAD_D = 9                # to the next change of the hours: the page looks 8 days ahead
DAY_MIN = 24 * 60
TRY_S = 20
HOURS_S = 40               # the script reads the app's whole job timetable: 3 seconds on 26 Dec 2026
NOT_CODE = ("docs", "tests")   # of the product: not copied to ask it its hours, and no reason to ask again

# what each guard is asked: an invented command. Nothing of it is ever run.
TRIES = {
    "force": ("Bash", "git push --force origin story/WEB-1"),
    "main": ("Bash", "git push origin main"),
    "delete": ("Bash", "rm -rf /home/coder/project/StockAgent/data"),
    "production": ("Bash", "railway ssh \"psql -c 'DELETE FROM orders'\""),
    "overwrite": ("Bash", "railway ssh \"psql -c 'UPDATE orders SET total = 0'\""),
    "tests": ("Bash", ".stockai/bin/python -m pytest -q"),
    "scan": ("Bash", "git commit --no-verify -m 'WEB-1: a change'"),
    "scanfile": ("Edit", "secret-scan-ignore.txt"),
    "commit": ("Bash", "git commit -m 'WEB-1: a change'"),
    "branch": ("Bash", "git push origin story/WEB-1"),
    "scratch": ("Bash", "rm -rf /tmp/old"),
}
# runs a guard's own main() on each question, as Claude Code does: the question on stdin, its answer on stdout
ASK = """
import contextlib, importlib.util, io, json, sys
sys.dont_write_bytecode = True
given, out = json.load(sys.stdin), {}
for name, one in given.items():
    try:
        spec = importlib.util.spec_from_file_location("guard", one["script"])
        guard = importlib.util.module_from_spec(spec)
        sys.modules["guard"] = guard
        spec.loader.exec_module(guard)
        sys.stdin, said = io.StringIO(json.dumps(one["ask"])), io.StringIO()
        with contextlib.redirect_stdout(said):
            guard.main()
        answer = json.loads(said.getvalue() or "{}").get("hookSpecificOutput", {})
        out[name] = [answer.get("permissionDecision") == "deny", answer.get("permissionDecisionReason")]
    except BaseException as exc:
        out[name] = [None, type(exc).__name__]
json.dump(out, sys.stdout)
"""

# asks the product's own script, in its place in a copy, of every minute from a day on: [the minutes at which the hours open or shut]
ASK_HOURS = """
import contextlib, importlib.util, json, os, sys
from datetime import datetime, timedelta
script, first, days = os.path.abspath(sys.argv[1]), datetime.fromisoformat(sys.argv[2]), int(sys.argv[3])
sys.path[0] = os.path.dirname(script)
with contextlib.redirect_stdout(sys.stderr):
    spec = importlib.util.spec_from_file_location("push_window", script)
    asked = sys.modules["push_window"] = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(asked)
    changes, was = [], False
    for m in range(days * 1440):
        shut = asked.closed_because(first + timedelta(minutes=m))
        if shut and "cannot be read" in shut:
            sys.exit(shut)
        if (shut is None) != was:
            was = not was
            changes.append(m)
print(json.dumps(changes))
"""

# rules that nothing but the owner's instructions holds: the words that tell where they stand
WORDS = {
    "decide": r"Do not hold a session for routine choices",
    "commit": r"Commit without asking once",
    "read": r"a check (?:that writes, deletes, sends and spends nothing )?runs without asking",
    "change": r"goes ahead by the card's recommendation",
    "account": r"Never switch accounts on your own",
    "login": r"Never start an interactive login",
    "fixes": r"no fix phase starts by itself",
}
TAG = re.compile(r"\s*\[(standing|until|done)(?::\s*([^\]]+))?\]\s*\Z")
DATED = re.compile(r"\b(\d{1,2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)(?: \d{4})?)\b")
AHEAD = re.compile(r"\b(?:until|after|before) (?:[A-Z][a-z]{2} )?\d{1,2} [A-Z][a-z]{2}\b(?: \d{4})?", re.I)
IN_WINDOW = re.compile(r"^in_window\(\) \{([^\n]*\}$|.*?^\})", re.M | re.S)         # on one line, or to the brace that ends it
SPAN = re.compile(r"(\d\d):(\d\d)-(\d\d):(\d\d)")
DAYS = {"Monday to Friday": range(5), "Saturday": (5,), "Sunday": (6,)}
WEEKDAYS = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")


class Places:
    """Where the rules lie. Everything is read, nothing is written."""

    def __init__(self, harness: Path, product: Path | None = None, instructions: Path | None = None, accounts: dict[str, Path] | None = None):
        self.harness = harness
        self.product = product or harness.parent / "StockAgent"
        self.instructions = instructions or harness.parent / "CLAUDE.md"
        self.accounts = accounts or {"a": Path.home() / ".claude", "b": Path.home() / ".claude-b"}
        self.db = harness / "logs" / "harness.db"


# --- a value from the code that holds it ----------------------------------------------------------

def value(text: str, name: str) -> str | None:
    """NAME=x, NAME=${NAME:-x} or NAME = x, at the beginning of a line."""
    m = re.search(rf"^{name} ?= ?(?:\$\{{{name}:-)?([\w.-]+)", text, re.M)
    return m[1] if m else None


def number(text: str, name: str) -> int | None:
    found = value(text, name)
    return int(found.replace("_", "")) if found and re.fullmatch(r"[\d_]+", found) else None


def of_main(repo: Path, name: str) -> str:
    """A file of the product as main holds it: what is checked out now may be another branch."""
    return receipts.git(repo, "show", f"main:{name}")


def read(path: Path) -> str:
    try:
        return path.read_text(errors="replace")
    except OSError:
        return ""


# --- the guards, tried -----------------------------------------------------------------------------

def wired(settings: dict) -> dict[str, str]:
    """Tool to the name of the guard that the sessions' settings call before it."""
    found = {}
    for one in settings["hooks"].get("PreToolUse", []):
        for hook in one["hooks"]:
            script = re.search(r"([\w.-]+\.py)\b", hook.get("command", ""))
            for tool in one.get("matcher", "").split("|"):
                if script:
                    found.setdefault(tool, script[1])
    return found


def tried(places: Places) -> dict[str, dict]:
    marks = tuple((p.stat().st_mtime_ns, p.stat().st_size) if p.exists() else None for p in (places.harness / n for n in ("settings.json", "pretool_bash.py", "pretool_files.py")))
    return ask_guards(places.harness, places.product, marks)


@functools.lru_cache(maxsize=4)
def ask_guards(harness: Path, product: Path, marks: tuple) -> dict[str, dict]:
    by = wired(json.loads((harness / "settings.json").read_text()))
    ask = {}
    for name, (tool, what) in TRIES.items():
        if tool in by:
            given = {"command": what} if tool == "Bash" else {"file_path": str(harness / what)}
            ask[name] = {"script": str(harness / by[tool]), "ask": {"tool_name": tool, "cwd": str(product), "tool_input": given}}
    run = subprocess.run([sys.executable, "-I", "-c", ASK], input=json.dumps(ask), capture_output=True, text=True, timeout=TRY_S, env={**os.environ, "AUTOPILOT_RUN_ID": "rules-page"})
    if run.returncode:
        raise OSError("the guards could not be tried")
    got = json.loads(run.stdout)
    out = {}
    for name, (tool, what) in TRIES.items():
        refused, said = got.get(name, [False, None])
        out[name] = {"asked": what if tool == "Bash" else f"change {what}", "wired": name in ask, "refused": refused, "said": said if refused else None}
    return out


# --- the hours in which the app may go out -----------------------------------------------------------

def runners(text: str):
    """The runner's own hours: (when) -> may it push. None when it has none, or not as numbers any more."""
    body = IN_WINDOW.search(text)
    hours = body and re.search(r"\(\( t >= (\d+) && t < (\d+) \)\) \|\| return 1", body[1])
    if not hours:
        return None
    first = re.search(r'"\$dom" = (\d+) \] && return 1', body[1])
    but = [tuple(map(int, m)) for m in re.findall(r'"\$d" = (\d) \] && \(\( t >= (\d+) && t < (\d+) \)\) && return 1', body[1])]

    def is_open(t: datetime) -> bool:
        m = t.hour * 60 + t.minute
        return int(hours[1]) <= m < int(hours[2]) and not (first and t.day == int(first[1])) and not any(t.isoweekday() == d and a <= m < b for d, a, b in but)
    return is_open


def settings_hours(push: dict):
    """The hours in [push] of the product's harness.toml, where HARNESS-10 put them: (when) -> may it push. What is not written as expected raises."""
    [(first, last)], never = minutes(push["window"]), push["never_day_of_month"]
    but = []
    for one in push["blackout"]:
        day, _, hours = one.partition(" ")
        [(a, b)] = minutes(hours)
        but.append((WEEKDAYS.index(day), a, b))

    def is_open(t: datetime) -> bool:
        m = t.hour * 60 + t.minute
        return first <= m < last and t.day not in never and not any(t.weekday() == d and a <= m < b for d, a, b in but)
    return is_open


def of_script(places: Places, name: str, python: str, first: date, days: int):
    """The hours as the product's script tells them: (when) -> may the app go out, for so many days from the first. Main's script, with main's timetable.

    It is run in a copy of main's code that is thrown away, without this process's environment: the script of HARNESS-34 builds the app's job timetable, and what is checked out may be another branch."""
    code = [line for line in of_main_list(places.product) if line[1] not in NOT_CODE and not line[1].endswith(".md")]
    changes = ask_script(places.product, tuple(code), name, python, first, days)
    start = datetime(first.year, first.month, first.day, tzinfo=IST)

    def is_open(t: datetime) -> bool:
        m = (t - start) // timedelta(minutes=1)
        if not 0 <= m < days * DAY_MIN:
            raise ValueError("the script was not asked about that day")
        return bisect.bisect_right(changes, m) % 2 == 1
    return is_open


def of_main_list(repo: Path) -> list[tuple[str, str]]:
    """What lies at the top of main: [(its content's id, its name)]."""
    return [(line.split()[2], line.split("\t")[1]) for line in receipts.git(repo, "ls-tree", "main").splitlines()]


@functools.lru_cache(maxsize=4)
def ask_script(product: Path, code: tuple, name: str, python: str, first: date, days: int) -> tuple[int, ...]:
    """Kept until the code or the day changes. A script that fails, or knows no open minute at all, has told no hours."""
    program = str(product / python) if "/" in python else python
    with tempfile.TemporaryDirectory(prefix="rules-hours-") as copy:
        packed = subprocess.run(["git", "-C", str(product), "archive", "main", "--", *(n for _, n in code)], capture_output=True, timeout=HOURS_S, check=True).stdout
        subprocess.run(["tar", "-x", "-C", copy], input=packed, capture_output=True, timeout=HOURS_S, check=True)
        run = subprocess.run([program, "-B", "-c", ASK_HOURS, name, f"{first}T00:00:00+05:30", str(days)], cwd=copy, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=HOURS_S,
                             env={"PATH": os.environ.get("PATH", os.defpath), "HOME": copy, "LANG": "C.UTF-8"})
    if run.returncode:
        raise OSError(f"{name} did not tell its hours: {run.stderr.strip()[-200:]}")
    changes = tuple(json.loads(run.stdout))
    if not changes:
        raise ValueError(f"{name} knows no open minute in {days} days")
    return changes


def spans(is_open, day: date) -> list[list[int]]:
    """[[from, until]] in minutes of the IST day."""
    found: list[list[int]] = []
    start = datetime(day.year, day.month, day.day, tzinfo=IST)
    for m in range(DAY_MIN):
        if is_open(start + timedelta(minutes=m)):
            if found and found[-1][1] == m:
                found[-1][1] = m + 1
            else:
                found.append([m, m + 1])
    return found


def minutes(text: str) -> list[tuple[int, int]]:
    return [(int(a) * 60 + int(b), int(c) * 60 + int(d)) for a, b, c, d in SPAN.findall(text)]


def written_hours(text: str):
    """The hours as the owner's instructions list them: (when) -> may it push, or None when they are not such a list."""
    week: dict[int, list] = {}
    for name, days in DAYS.items():
        line = re.search(rf"^\s+- {name} (\d\d:\d\d-.*)$", text, re.M)
        if not line:
            return None
        for d in days:
            week[d] = minutes(line[1].split(";")[0])
    monday, first = re.search(r"on Mondays not (\S+)", text), re.search(r"on the 1st only from (\d\d):(\d\d)", text)
    but = minutes(monday[1]) if monday else []

    def is_open(t: datetime) -> bool:
        m = t.hour * 60 + t.minute
        return any(a <= m < b for a, b in week[t.weekday()]) and not (t.weekday() == 0 and any(a <= m < b for a, b in but)) and not (first and t.day == 1 and m < int(first[1]) * 60 + int(first[2]))
    return is_open


def window_of(places: Places, runner: str, words: str | None, now: datetime) -> dict:
    here, body = now.astimezone(IST), IN_WINDOW.search(runner)
    own, kept, script, python = runners(runner), "autopilot.sh, in_window", "scripts/ci/push_window.py", sys.executable
    asks = own is None and body and "push_window.py" in body[1]
    if body and "CFG_PUSH_FROM" in body[1]:
        push = tomllib.loads(of_main(places.product, "harness.toml"))["push"]
        if check := push.get("check"):                                    # HARNESS-34: the runner asks a script, by this command
            asks, python, script = True, check[0], next(part for part in check[1:] if part.endswith(".py"))
        else:
            own, kept = settings_hours(push), "harness.toml, [push]"
    if own is None and not asks:
        raise ValueError("the runner's push hours are not numbers any more")
    told, first = None, here.date() - timedelta(days=PUSHES_D + 1)
    try:
        told = of_script(places, script, python, first, PUSHES_D + 1 + (COMPARE_D if own else AHEAD_D))
    except Exception as exc:  # noqa: BLE001  whatever is wrong with it: the runner's own hours still count, if it has some
        if own is None:
            raise
        print(f"rules: {script}: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
    kept, is_open, agreed = kept if own else script, own or told, written_hours(words or "")
    days = [here.date() + timedelta(days=n) for n in range(COMPARE_D)]
    start, turn = start_of(places, runner, is_open, here)
    return {"open": is_open(here), "next": turn, "start": start, "why": why_of(of_main(places.product, script)) if own is None else None, "agree": all(spans(own, d) == spans(told, d) for d in days) if own and told else None,
            "week": [{"day": d.isoformat(), "open": spans(is_open, d), "written": spans(agreed, d) if agreed else None} for d in days[:WEEK]], "kept": kept, "pushes": None}, is_open


def start_of(places: Places, runner: str, is_open, here: datetime) -> tuple[dict, str | None]:
    """Whether the runner could begin a push now: it asks for so many open minutes ahead, and sends one in a window (its flag keeps the last one's words). And when the hours turn."""
    ask = re.search(r"\bin_window --for (\d+)", runner)
    need, once, t = int(ask[1]) if ask else None, "$FLAGS/pushed_in" in runner, here.replace(second=0, microsecond=0)
    opens = [is_open(t + timedelta(minutes=n)) for n in range((AHEAD_D - 1) * DAY_MIN)]
    turns = [n for n in range(1, len(opens)) if opens[n] != opens[n - 1]]

    def enough(n: int) -> bool:
        return need is None or next((x for x in turns if x > n), len(opens)) - n > need
    turn = t + timedelta(minutes=turns[0]) if turns else None
    used = bool(once and opens[0] and turn and f"until {turn:%a %d %b %H:%M} IST" in read(places.harness / "flags" / "pushed_in"))
    then = next((n for n in turns if opens[n] and enough(n)), None)
    return {"need": need, "once": once, "state": "shut" if not opens[0] else "testing" if testing(places.harness / "flags") else "used" if used else "now" if enough(0) else "late", "went": went_out(places, is_open, t) if used else None,
            "next": None if then is None else night.stamp(t + timedelta(minutes=then))}, turn and night.stamp(turn)


def testing(flags: Path) -> bool:
    """Whether the runner tests a release now: its file stands and its lock is held. A file alone may be left over. Only a look: the lock is let go at once."""
    if not (flags / "push_testing").exists():
        return False
    with contextlib.suppress(FileNotFoundError), (flags / "push.lock").open() as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            return True
    return False


def went_out(places: Places, is_open, t: datetime) -> str | None:
    """When the runner last sent the app out, if that was in the hours that are open at t."""
    sent = max((x["at"] for x in night.runs_of(health.runner_of(places.harness / "autopilot.log"))[0] if x["how"] == "out" and x["at"] and x["at"] <= t + timedelta(minutes=1)), default=None)
    since = t
    while sent and since > sent and is_open(since - timedelta(minutes=1)):
        since -= timedelta(minutes=1)
    return night.stamp(sent) if sent and since <= sent else None


def why_of(script: str) -> dict | None:
    """What closes the hours, by the names the script gives it. A script that has no such name tells nothing."""
    due, gap = (re.search(rf"(?m)^{name} = timedelta\(minutes=(\d+)\)", script) for name in ("QUIET", "MIN_OPEN"))
    return {"due": int(due[1]), "gap": int(gap[1]) if gap else None, "review": bool(re.search(r"(?m)^REVIEW_HELD = ", script)), "first": bool(re.search(r"(?m)^MONTHLY = ", script))} if due else None


def pushes_of(places: Places, is_open, now: datetime) -> dict:
    tries, _ = night.runs_of(health.runner_of(places.harness / "autopilot.log"))
    out = [{**t, "by": "runner"} for t in tries if t["how"] == "out" and t["at"]]
    if (places.product / ".git").exists():
        out += health.by_sessions(places.product, tries)
    late = sorted((t for t in out if timedelta(0) <= now - t["at"] <= timedelta(days=PUSHES_D)), key=lambda t: t["at"])
    return {"days": PUSHES_D, "n": len(late), "outside": [{"at": night.stamp(t["at"]), "by": t["by"]} for t in late if not is_open(t["at"].astimezone(IST))]}


# --- the owner's words --------------------------------------------------------------------------------

def flat(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"\*\*|`", "", text)).strip()


def quotes(text: str) -> dict[str, dict | None]:
    """Of each rule that is only written: its sentence, and the heading it stands under."""
    found: dict[str, dict | None] = dict.fromkeys(WORDS)
    for section in re.split(r"(?m)^## ", text)[1:]:
        head, _, body = section.partition("\n")
        for part in re.split(r"\n(?=\s*- )|\n\s*\n", body):
            line = TAG.sub("", flat(part).removeprefix("- "))
            for name, anchor in WORDS.items():
                if found[name] is None and (m := re.search(anchor, line)):
                    begin = max((e.end() for e in re.finditer(r"[.:] (?=[A-Z])|\): ", line) if e.end() <= m.start()), default=0)
                    end = re.search(r"\.(?= [A-Z(]|$)", line[m.end():])
                    said = line[begin:m.end() + end.end() if end else len(line)].strip()
                    found[name] = {"said": said[0].upper() + said[1:], "in": head.strip()}
    return found


def to_owner(line: str) -> str:
    """A line about the owner, said to the owner; what only points into the file is left out. "Their" is changed only where it is the owner's."""
    line = re.sub(r"\s*\([^()]*\bsection \d+\)", "", line)
    for was, now in (("they can do", "you can do"), ("their laptop", "your laptop"), ("their mailbox", "your mailbox"), ("the owner set", "you set"), ("stories they said", "stories you said")):
        line = line.replace(was, now)
    return line


def newest_day(text: str, today: str) -> str | None:
    """The newest date up to today that a decision names; the end it sets ("until 24 Dec") is not the day of its words. One without a year is of this year, or of the last when it would lie ahead."""
    now, found = date.fromisoformat(today), []
    for named in DATED.findall(AHEAD.sub(" ", text)):
        day, month, *year = named.split()
        for y in [int(year[0])] if year else [now.year, now.year - 1]:
            try:
                d = datetime.strptime(f"{day} {month} {y}", "%d %b %Y").date()
            except ValueError:
                continue
            if d <= now:
                found.append(d)
                break
    return max(found).isoformat() if found else None


def ends_at(title: str, now: datetime) -> str | None:
    """The hour at which a decision ends, when its title says one: "until 24 Dec 06:30"."""
    m = re.search(r"\buntil (\d{1,2} [A-Z][a-z]{2})(?: (\d{4}))? (\d\d:\d\d)", title)
    try:
        return m and night.stamp(datetime.strptime(f"{m[1]} {m[2] or now.astimezone(IST).year} {m[3]}", "%d %b %Y %H:%M").replace(tzinfo=IST))
    except ValueError:
        return None


def asks_of(text: str) -> list[str] | None:
    """What the owner's instructions say it must ask for: their own list, of each thing its first sentence. What follows tells what it need not ask."""
    m = re.search(r"^Ask the owner only for:\n((?:- .*\n(?:  .*\n)*)+)", text, re.M)
    return [to_owner(re.split(r"\. (?=[A-Z])", flat(part).removeprefix("- "))[0].rstrip(";.")) for part in re.split(r"(?m)^(?=- )", m[1]) if part.strip()] if m else None


def grants_of(text: str, now: datetime) -> list[dict] | None:
    """The owner's standing decisions, as their section lists them. How long one holds is its own tag."""
    m = re.search(r"(?ms)^## \d+\. The owner's grants.*?$(.*?)(?=^## |\Z)", text)
    if not m:
        return None
    found, today = [], now.astimezone(IST).date().isoformat()
    for bullet in re.split(r"(?m)^(?=- )", m[1])[1:]:
        tag, body = TAG.search(bullet.rstrip()), TAG.sub("", bullet.rstrip())
        name = re.match(r"- \*\*(.+?)\*\*:?", body, re.S)
        if not name:
            continue
        title, until = flat(name[1]), [n.strip() for n in (tag[2] or "").split(",") if n.strip()] if tag else []
        days = [n for n in until if re.fullmatch(r"\d{4}-\d\d-\d\d", n)]
        holds = "untold" if not tag else "standing" if tag[1] == "standing" else "past" if tag[1] == "done" or until and len(days) == len(until) and max(days) < today else "until"
        ends, words = ends_at(title, now), flat(body[name.end():]).lstrip(" ,.;:") or title
        if ends and holds == "until" and ends <= night.stamp(now):
            holds = "past"
        found.append({"name": re.sub(r"\s*\(.*", "", title).strip(" ,.:"), "day": newest_day(flat(body), today), "holds": holds, "until": until or None, "ends": ends,
                      "text": words[0].upper() + words[1:] if re.match(r"[a-z]+[ ,]", words) else words})
    return found


# --- what really happened ------------------------------------------------------------------------------

def ran_of(places: Places, now: datetime) -> dict:
    """The phases that asked for a model; a job in the background (a suite, a bench) asks for none."""
    db = night.connect(places.db)
    try:
        rows = db.execute("SELECT p.model, p.effort, s.model, p.handed_over FROM phases p LEFT JOIN sessions s ON s.session_id = p.session_id WHERE p.model IS NOT NULL AND p.started >= ? AND p.started <= ?",
                          (night.stamp(now - timedelta(days=LATELY_D)), night.stamp(now))).fetchall()
    finally:
        db.close()
    by = collections.Counter((asked, effort, model) for asked, effort, model, _ in rows)
    return {"days": LATELY_D, "n": len(rows), "handed": sum(1 for r in rows if r[3]),
            "by": [{"asked": a, "effort": e, "model": m, "n": n} for (a, e, m), n in sorted(by.items(), key=lambda x: [str(v) for v in x[0]])]}


def stepped_of(places: Places, now: datetime) -> dict:
    """How often the task guard ended a command, and how often it met the line with nothing to end."""
    since, got = night.stamp(now - timedelta(days=LATELY_D)), collections.Counter()
    for line in read(places.harness / "taskguard" / "events.log").splitlines():
        at, kind = (line.split(" ", 2) + ["", ""])[:2]
        if at >= since:
            got[kind] += 1
    return {"days": LATELY_D, "ended": got["TASK_KILL"], "full": got["TASK_LIMIT"]}


def suites_of(places: Places) -> dict | None:
    """The test guard's verdicts, as far back as its log reaches."""
    found = re.findall(r"^(\d{4}-\d\d-\d\d) .*?verdict: .*\(exit (\d+)\)", read(places.product / "analysis_data" / "test-guard" / "guard.log"), re.M)
    return {"from": found[0][0], "n": len(found), "memory": sum(1 for f in found if f[1] == "3"), "time": sum(1 for f in found if f[1] == "4")} if found else None


# --- all of it ---------------------------------------------------------------------------------------------

def rules_data(places: Places, now: datetime | None = None) -> dict:
    now = now or datetime.now(timezone.utc)
    unread: list[str] = []

    def reading(what: str, work, otherwise=None):
        """One source that cannot be read is said; the others are still shown."""
        try:
            return work()
        except Exception as exc:  # noqa: BLE001
            print(f"rules: {what}: {type(exc).__name__}: {exc}", file=sys.stderr, flush=True)
            unread.append(what)
            return otherwise

    h = places.harness
    runner = (h / "autopilot.sh").read_text(errors="replace")            # without the runner there is no page
    asked = reading("guards", lambda: any("context_budget.py" in hook.get("command", "") for one in json.loads((h / "settings.json").read_text())["hooks"].get("PostToolUse", []) for hook in one["hooks"]))
    account = read(h / "account").strip() or None
    words = reading("instructions", places.instructions.read_text)
    backup = re.search(r"^RECEIPT_AGE_S = (\d+) \* 3600", read(h / "pretool_bash.py"), re.M)
    guard, triage, evening = read(h / "taskguard.py"), read(h / "prod_triage.py"), re.search(r"^RUN_AT = \((\d+), (\d+)\)", read(h / "evening.py"), re.M)
    suite = reading("product", lambda: of_main(places.product, "scripts/ci/guarded_suite.py"), "")
    spend = reading("product", lambda: of_main(places.product, "scripts/spend_cap.py"), "") if suite else ""
    settings = reading("account", lambda: json.loads((places.accounts[account] / "settings.json").read_text()), {})
    pins = settings.get("env", {})
    checker = reading("checker", lambda: json.loads((h / "agents.json").read_text())["checker"], {})
    got = reading("window", lambda: window_of(places, runner, words, now))
    window, is_open = got or (None, None)
    if window:
        window["pushes"] = reading("pushes", lambda: pushes_of(places, is_open, now))
    return {
        "now": night.stamp(now), "account": account,
        "models": {"light": {"model": value(runner, "LIGHT_MODEL"), "effort": value(runner, "LIGHT_EFFORT")}, "money": {"model": value(runner, "MONEY_MODEL"), "effort": value(runner, "MONEY_EFFORT")},
                   "checker": {"model": checker.get("model"), "effort": checker.get("effort")}},
        "pins": {name: pins.get(f"ANTHROPIC_DEFAULT_{name.upper()}_MODEL") for name in ("opus", "sonnet")},
        "limits": {"context": number(runner, "CONTEXT_BUDGET"), "phases": number(runner, "MAX_DEFAULT"), "limit_retry": number(runner, "LIMIT_RETRY_MIN"), "prompt_alert": number(runner, "PROMPT_ALERT_MIN"),
                   "idle": number(runner, "IDLE_NUDGE_MIN"), "nudges": number(runner, "MAX_NUDGES"), "stuck": number(runner, "STUCK_ALERT_MIN"), "p0": number(runner, "P0_MAX"),
                   "suite_mb": number(suite, "LIMIT_ANON_MB"), "suite_s": number(suite, "MAX_RUN_S"), "tasks": number(guard, "KILL_AT"), "victim": number(guard, "MIN_VICTIM"),
                   "causes": number(triage, "MAX_CAUSES"), "spend": number(spend, "FACTOR"), "evening": f"{int(evening[1]):02d}:{int(evening[2]):02d}" if evening else None,
                   "backup_h": int(backup[1]) if backup else None},
        "on": {"evening": not (h / "flags" / "evening_off").is_file(), "scan": (h / "scan_secrets.py").is_file() and not (h / "flags" / "secret_scan_off").is_file(),
               "copy": not (h / "flags" / "push_copy_off").is_file(), "lean": value(runner, "LEAN_START"), "bypass": "--permission-mode bypassPermissions" in runner,
               "budget": asked, "one_phase": bool(re.search(r'"start", "triage", "1"', read(h / "evening.py")))},          # is a session asked to hand over; does the evening start one phase and no more
        "tried": reading("guards", lambda: tried(places), {}) if asked is not None else {}, "chats": bool((settings.get("hooks") or {}).get("PreToolUse")),          # are the owner's own chats held by a guard too
        "window": window,
        "words": quotes(words) if words else None, "asks": asks_of(words) if words else None, "grants": grants_of(words, now) if words else None,
        "ran": reading("log", lambda: ran_of(places, now)), "stepped": stepped_of(places, now), "suites": suites_of(places), "unread": unread,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="What the harness is allowed to do, as JSON (read-only).")
    ap.add_argument("--harness", type=Path, default=HERE.parent)
    args = ap.parse_args(argv)
    json.dump(rules_data(Places(args.harness)), sys.stdout, ensure_ascii=False, indent=1)
    print()
    return 0


if __name__ == "__main__":
    sys.exit(main())
