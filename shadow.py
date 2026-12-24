"""HARNESS-12: decide.py runs beside the bash runner and only logs.

autopilot.sh appends what it saw and what it did to shadow/*.trace, with shell builtins only (shadow()).
This reads those files, asks decide.py with the same facts and writes, per file, both answers side by side
(<name>.log) and report.txt. The runner starts it detached after each phase and after its last push, and
never reads what it says, so nothing that goes wrong here reaches it. It runs from the copy the runner made
in shadow/code/ as it started, and a file that has not grown since its .log was written is not judged again
(delete the .log to judge it again). By hand, in the runner's time zone, which decides a phase's night:

  TZ=Asia/Kolkata python3 -I shadow.py <the shadow folder>

A phase's file is replayed turn by turn, with decide.py's own memory, as a runner built on it would have
it. A runner-<start>.trace holds the decisions between phases, of the push and of the end-of-run wait, one a
line. The last turn of a phase with no end recorded (a stop, a killed runner) may be half written: it is left out.
Not recorded, each a yes-or-no that test_decide.py runs in every combination: start, the box look before
a phase, how the run ends, and the sleep of the waiter.

`done` appears in the folder once phases of NIGHTS_NEEDED nights are recorded: the story's sign to look.
A phase counts for one night, the one (noon to noon) its first turn is in.
"""
from __future__ import annotations

import os
import sys
import time
from pathlib import Path
from typing import NamedTuple

sys.path.insert(0, str(Path(__file__).resolve().parent))      # -I leaves the script's folder out
import decide as d  # noqa: E402

NIGHTS_NEEDED = 5
SHOWN = 20                   # differences written out in report.txt, per file
RUNNER = "runner"            # how the name of a file of decisions outside a phase begins
MARK = "DIFFERS  "           # what a line of a .log begins with when the two answers differ
RC = {"done": 0, "stop": 1, "needs_strong": 3, "held": 4}
OUTCOME = {0: "done", 1: "stop", 2: "no_status", 3: "needs_strong", 4: "held"}
WAITS = {"waits outside": "waits-outside", "busy": "busy", "rescued": "rescued",
         "held, not reminded": "held", "reminders used": "reminders-used"}


class Turn(NamedTuple):
    number: int
    now: int
    bash: list[str]
    mine: list[str]


class Choice(NamedTuple):
    kind: str
    bash: str
    mine: str
    line: str


def records(lines: list[str]):
    """(kind, {key: value}) per line. A line cut short or unreadable gives what can be read of it."""
    for line in lines:
        words = line.split()
        if words:
            yield words[0], dict(w.split("=", 1) for w in words[1:] if "=" in w)


def number(value: str | None, or_else: int | None = None) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return or_else


def said(act: str) -> str:
    """A recorded action in test_decide.py's words."""
    if act.startswith("ret_"):
        return "ret " + act[4:]
    return act.replace("_", " ") if act.startswith("interrupt:") else act


# --- a phase ----------------------------------------------------------------------------------

def replay_phase(lines: list[str]) -> list[Turn]:
    grace, groups = 300, []
    for kind, f in records(lines):
        if kind == "phase":
            grace = number(f.get("grace"), grace)
        elif kind == "turn":
            if number(f.get("now")) is not None:
                groups.append([(kind, f)])
        elif groups:
            groups[-1].append((kind, f))
    memory, turns = d.Memory(), []
    for n, group in enumerate(groups, 1):
        if not any(kind == "look" for kind, _ in group):
            continue                                        # cut off before the runner saw anything
        now = int(group[0][1]["now"])
        mine, memory = replay_turn(memory, now, group, grace)
        turns.append(Turn(n, now, [said(f["did"]) for kind, f in group if kind == "act" and "did" in f], mine))
    return turns


def replay_turn(memory: d.Memory, now: int, group: list, grace: int) -> tuple[list[str], d.Memory]:
    """What decide.py does with one turn's record, in the same words as the record's own actions."""
    facts, seen, turned, rescue_at, turned_at, waited = {}, {}, False, None, None, False
    for i, (kind, f) in enumerate(group):
        if kind == "fact":
            facts.update(f)
        elif kind == "look":
            seen = f
        elif kind == "turned" and seen and not waited:      # a box event after the turn's first look
            turned, turned_at = True, i                     # (one seen after a retry wait is in "after")
        elif kind == "act" and f.get("did") == "rescue":
            rescue_at = i
        elif kind == "act" and f.get("did", "").startswith("retry_wait"):
            waited = True
    last = {kind: f for kind, f in group if kind in ("after", "late", "closed")}
    status = seen.get("status", "")
    out = []
    idle_at = number(facts.get("idleat"), now)      # idle minutes are counted when the runner counts them
    stopped = number(facts.get("stopped"))
    if stopped is None and number(facts.get("idle"), -1) >= 0:
        stopped = idle_at - number(facts["idle"]) * 60     # bash only reads the time itself once it acts

    action, memory = d.prompt(memory, facts.get("prompt") == "1", now)
    if action.name != "wait":
        out.append(action.name)
    turn = d.Turn(now=idle_at, status=status, box_clear=seen.get("box") != "0", auth=seen.get("auth", ""),
                  limit=seen.get("limit") == "1", retry=seen.get("retry") == "1",
                  exited=seen.get("exited") == "1", stopped_at=stopped,
                  worked_lately=facts.get("worked") == "1", pane=facts.get("pane") != "0",
                  waits=facts.get("waits") == "1", busy=facts.get("busy") == "1", wait_grace_s=grace,
                  waits_at_alert=facts.get("alertwaits") == "1")
    asked_before = memory.waiting

    def ask(before, turn, box_turned):
        """The runner looks at the box again before it acts; turned: asked afresh."""
        action, after = d.turn(before, turn)
        if box_turned and action.name not in ("close", "stop_auth") and action.why != "rescued":
            action, after = d.turn(d.look(before, turn.box_clear), turn._replace(box_clear=False))
        return action, after

    action, memory = ask(memory, turn, turned and (rescue_at is None or turned_at < rescue_at))
    if memory.waiting and not asked_before:
        out.append("wait:owner")
    if action.name == "rescue":
        out.append("rescue")
        action, memory = ask(memory, turn._replace(freed=facts.get("freed") == "1"), turned)

    if action.name == "wait":
        if action.why:
            out.append("wait:" + WAITS[action.why])
    elif action.name == "remind":
        out.append("remind")
    elif action.name == "alert_stuck":
        out.append("alert_stuck:" + ("nothing" if action.why == "nothing running" else "waiting"))
    elif action.name == "interrupt":
        late = last.get("late", {}).get("status", status)
        if d.confirm_interrupt(late, action.why).name == "interrupt":
            out += [f"interrupt:{action.why}", "ret 4"]
    elif action.name == "retry_wait":
        out.append(f"retry_wait:{d.RETRY_S[action.why]}")
        after = last.get("after", {})
        then, memory = d.after_retry_wait(memory, action.why, after.get("status", ""), after.get("box") != "0")
        if then.name == "interrupt":
            out += [f"interrupt:{then.why}", "ret 4"]
        elif then.name == "type_continue":
            out.append("type_continue")
    elif action.name == "stop_auth":
        out.append("ret 1")
    elif action.name == "no_status":
        out.append("ret 2")
    elif action.name == "close":
        ended = d.closed(action.why, last.get("closed", {}).get("box") != "0").name
        out.append(f"ret {RC[ended]}")
    return out, memory


# --- the decisions outside a phase -------------------------------------------------------------

def replay_runner(lines: list[str]) -> list[Choice]:
    """runner.trace: each line holds its facts and what bash did (did=). A line that cannot be read is left out."""
    out = []
    for line in lines:
        for kind, f in records([line]):
            if "did" not in f or kind not in DECIDES:
                continue
            try:
                out.append(Choice(kind, f["did"].replace("_", " ") if kind == "push" else f["did"],
                                  DECIDES[kind](f), line))
            except (KeyError, ValueError, TypeError):
                continue
    return out


def between(f: dict) -> str:
    action = d.between(stop=f["stop"] == "1", n=int(f["n"]), most=int(f["max"]), kind=f.get("kind", ""),
                       p0_left=f["p0left"] == "1")
    return "go_on" if action.name == "go_on" else "end:" + action.why.replace(" ", "_")


def after(f: dict) -> str:
    action, fails = d.after_phase(OUTCOME[int(f["rc"])], f["box"] == "1", f["strong"] == "1", int(f["fails"]),
                                  f.get("kind", ""))
    return f"{action.name}/{fails}"


def waiter(f: dict) -> str:
    if "result" in f:
        return d.waiter_after_push("retry_later" if f["result"] == "6" else "hold").name
    ahead = number(f.get("ahead"))
    return d.waiter(ahead=ahead, box_clear=f.get("box") != "0", story_done=f.get("story") != "0",
                    window_open=f.get("window") != "0", round_no=int(f["round"]),
                    check=f.get("check") == "1").name


def push(f: dict) -> str:
    """The facts name what did not pass; all else passed. In the words of test_decide.py's trace."""
    flag = lambda key, default: f.get(key, default) == "1"                              # noqa: E731
    check = flag("check", "0")
    facts = d.Push(fetched=flag("fetched", "1"), ahead=None if f.get("main") == "0" else number(f.get("ahead"), 1),
                   box_clear=flag("box", "1"), story_done=flag("story", "1"), window_open=flag("window", "1"),
                   origin_behind=flag("origin", "1"), docs_wait=flag("docs", "0"), copy_on=flag("copy", "1"),
                   story_suite=flag("suite", "0"), box_busy=flag("busy", "0"), branch=f.get("branch", "main"),
                   status_read=flag("status", "1"), dirty=flag("dirty", "0"), check=check,
                   window_had=flag("had", "0"), open_for_suite=flag("open", "1"))
    action = d.push(facts)
    if action.name == "make_copy":
        action = d.push(facts._replace(copy_ok=flag("copied", "1")))
    if "rc" in f:                                           # the suite ran
        if action.name != "run_suite":
            return said_push(action)
        action = d.after_suite(int(f["rc"]), flag("box_after", "1"), flag("window_after", "1"),
                               flag("onmain", "1"), check)
    return said_push(action)


def said_push(action: d.Action) -> str:
    word = {"hold": "hold:", "retry_later": "later:"}.get(action.name)
    return word + action.why if word else action.name


DECIDES = {"between": between, "after": after, "waiter": waiter, "push": push}


# --- the report --------------------------------------------------------------------------------

def night(now: float) -> str:
    """The date a phase's night began: noon to noon, in the zone the runner passes (TZ)."""
    return time.strftime("%Y-%m-%d", time.localtime(now - 12 * 3600))


def clock(now: int) -> str:
    return time.strftime("%m-%d %H:%M:%S", time.localtime(now))


def acts(actions: list[str]) -> str:
    return ", ".join(actions) or "-"


def whole_turns(lines: list[str]) -> tuple[list[str], int]:
    """A phase with no end recorded was cut off, or still runs: without its last turn, and how many that is."""
    starts = [i for i, line in enumerate(lines) if line.startswith("turn ")]
    if not starts or any(line.startswith("act did=ret_") for line in lines):
        return lines, 0
    return lines[:starts[-1]], 1


def judge(path: Path) -> tuple[dict[str, str], list[str]]:
    """A file's record asked over again: the counts of its .log's header, and the lines under it."""
    lines = path.read_text(errors="replace").splitlines()
    side, nights, cut, skipped = [], set(), 0, 0
    if path.stem.startswith(RUNNER):
        rows = replay_runner(lines)
        skipped = sum(1 for line in lines if line.strip()) - len(rows)
        for r in rows:
            text = f"{r.kind}  bash: {r.bash} | decide: {r.mine}"
            side.append(text if r.bash == r.mine else f"{MARK}{text}  [{r.line}]")
    else:
        lines, cut = whole_turns(lines)
        rows = replay_phase(lines)
        if rows:
            nights.add(night(rows[0].now))           # one phase, one night: also one that runs over noon
        for r in rows:
            text = f"{clock(r.now)} turn {r.number}  bash: {acts(r.bash)} | decide: {acts(r.mine)}"
            if r.bash != r.mine:
                side.append(MARK + text)
            elif r.bash:
                side.append(text)
    head = dict(judged=len(rows), cut=cut, skipped=skipped, nights=",".join(sorted(nights)))
    return {key: str(value) for key, value in head.items()}, side


def one_file(path: Path) -> tuple[str, list[str], set[str]]:
    """Writes <name>.log, both answers side by side; returns the summary line, the differences and the nights."""
    size = str(path.stat().st_size)                       # before it is read: what grows meanwhile is judged next time
    log = path.with_suffix(".log")
    head, side = {}, []
    if log.exists():
        first, *side = log.read_text(errors="replace").splitlines() or [""]
        head = next((f for kind, f in records([first]) if kind == "log"), {})
    if head.get("bytes") != size:
        head, side = judge(path)
        head["bytes"] = size
        header = "log " + " ".join(f"{key}={value}" for key, value in head.items())
        part = log.with_name(f"{log.name}.{os.getpid()}")   # whole or not at all: a replay can be ended mid-write
        part.write_text("".join(line + "\n" for line in [header, *side]))
        part.replace(log)
    differ = [line[len(MARK):] for line in side if line.startswith(MARK)]
    what = "decisions" if path.stem.startswith(RUNNER) else "turns"
    summary = f"{path.stem}: {head.get('judged')} {what}, {len(differ)} differ"
    if head.get("cut", "0") != "0":
        summary += ", last turn cut off"
    if head.get("skipped", "0") != "0":
        summary += f", {head['skipped']} line(s) not judged"
    return summary, differ, set(filter(None, head.get("nights", "").split(",")))


def write_report(folder: Path) -> None:
    body, nights, total, unjudged = [], set(), 0, 0
    for path in sorted(folder.glob("*.trace")):
        try:
            summary, differ, seen = one_file(path)
        except Exception as exc:                             # one bad file must not hide the others
            body.append(f"{path.stem}: NOT READ ({type(exc).__name__}: {str(exc)[:200]})")
            unjudged += 1
            continue
        body.append(summary)
        unjudged += "not judged" in summary
        body += [f"    {line}" for line in differ[:SHOWN]]
        if len(differ) > SHOWN:
            body.append(f"    and {len(differ) - SHOWN} more in {path.stem}.log")
        nights |= seen
        total += len(differ)
    left = f", {unjudged} file(s) not wholly judged" if unjudged else ""
    head = [f"decide.py beside the runner: {total} difference(s){left}, nights with phases: {len(nights)} "
            f"of {NIGHTS_NEEDED} ({', '.join(sorted(nights)) or 'none yet'})"]
    text = "\n".join(head + body) + "\n"
    (folder / "report.txt").write_text(text)
    if len(nights) >= NIGHTS_NEEDED and not (folder / "done").exists():
        (folder / "done").write_text(text)


if __name__ == "__main__":
    write_report(Path(sys.argv[1]))
