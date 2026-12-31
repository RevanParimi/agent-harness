#!/usr/bin/env python3
"""The weekly fuzz of the hooks (owner, 29 Dec 2026). A script: no model, no tokens, about two minutes.

The hooks read whatever a phase types, and on an error of their own they let the command run: a crash is
silent. So once a week this gives their parsers the week's real commands and outputs (logs/raw) and damaged
copies of them, and names
  - a crash, or a reading over SLOW_S (a hook past its time limit lets the command run too);
  - a refused command that passes in another spelling (SPELLINGS);
  - a program of the week's commands that runs other programs and that the safety rails do not look behind.
It runs no command it reads. Each thing is named once (flags/fuzz.json): a list in tidy/ and one line in the
inbox, as the monthly check does. evening.py starts it, in the same Sunday slot.

  fuzz.py             now            fuzz.py --look      print only, write nothing
  fuzz.py --if-due    for evening.py: once a week, from Sunday 18:30 IST
"""
from __future__ import annotations

import gzip
import json
import os
import random
import signal
import sys
import time
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path

AP = Path(__file__).resolve().parent
sys.path.insert(0, str(AP))               # python3 -I leaves the script's own folder out
import effect_check  # noqa: E402
import pretool_bash  # noqa: E402
import scan_secrets  # noqa: E402
import three_tries  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))
RUN_AT = (18, 30)
CWD = "/home/coder/project/StockAgent"
READ_S, FUZZ_S, SLOW_S = 60, 90, 2
OUT_MAX = 6000

BITS = ['"', "'", "`", "$(", ")", "${", "}", "\\", "\n", "<<EOF\n", "<<", "&&", "||", ";", "|", "&", ">", ">>", "2>&1",
        "é", " ", "{", "[[", "((", "#", "~", "$", "*", "=", "-", "--", "\t", "<(", "<<<", "$'", "!"]
TARGETS = {
    "the safety rails": lambda c, o: pretool_bash.rails(c, CWD),
    "the secret scan's rails": lambda c, o: pretool_bash.secret_rails(c, CWD),
    "three tries": lambda c, o: (three_tries.errors(c, o, True, lambda x: x), three_tries.changed(c)),
    "the effect check": lambda c, o: (list(effect_check.steps(c, CWD)), effect_check.sent_to(c, CWD), effect_check.test_result(o)),
    "the secret scan": lambda c, o: [scan_secrets.scan_line(x) for x in f"{c}\n{o}".split("\n")],
}
REFUSED = {"a force push": "git push --force origin story/x", "a push of main": "git push origin main",
           "a recursive delete": "rm -rf /home/coder/x", "a commit past the scan": "git commit --no-verify -m a",
           "a production delete": "railway down"}
SPELLINGS = ["{}", f"cd {CWD} && {{}}", "ls\n{}", "false || {}", "( {} )", "{{ {}; }}", "A=1 {}", "env A=1 {}", "timeout -k 5 60 {}",
             "nice -n 19 {}", "nohup {} &", "bash -c '{}'", "bash -lc \"{}\"", "eval '{}'", "if true; then {}; fi",
             "for i in 1; do {}; done", "x=$({})", "x=`{}`", "{} | tail -3", "2>&1 {}", "command {}", "exec {}", "time {}",
             "sudo {}", "echo a | xargs {}", "setsid {}", "stdbuf -oL {}", "flock /tmp/l {}", "flock /tmp/l -c '{}'",
             "tmux new-session -d -s x '{}'", "f() {{ {}; }}; f", "case a in a) {};; esac", "bash <<EOF\n{}\nEOF", "! {}",
             "# note\n{}"]                # not seen by design (README): a line piped into a shell, a command run from Python
# other programs that run the rest of their line: named once a phase uses one and the rails do not look behind it
RUNNERS = {"watch", "script", "taskset", "chrt", "prlimit", "strace", "ltrace", "parallel", "systemd-run", "setpriv",
           "runuser", "su", "chroot", "nsenter", "unshare", "doas", "entr", "busybox", "cgexec", "ionice"}
INNER = {"git", "rm", "python", "python3", "bash", "sh", "node", "true", "echo", "sleep", "ls", "cat", "pytest"}


class Slow(Exception):
    pass


def slow(*_) -> None:
    raise Slow


def kept(since: datetime, folder: Path) -> tuple[list[str], list[str]]:
    """The Bash commands, and a share of the outputs, of the transcripts kept since then; READ_S at most."""
    commands, outputs, end = {}, [], time.monotonic() + READ_S
    pick = random.Random(1)
    for path in sorted(folder.rglob("*.gz"), key=lambda p: p.stat().st_mtime, reverse=True):
        if path.stat().st_mtime < since.timestamp() or time.monotonic() > end:
            break
        try:
            with gzip.open(path, "rt", encoding="utf-8", errors="replace") as fh:
                for line in fh:
                    if '"Bash"' not in line and '"tool_result"' not in line:
                        continue
                    try:
                        blocks = json.loads(line)["message"]["content"]
                    except (ValueError, KeyError, TypeError):
                        continue
                    for b in blocks if isinstance(blocks, list) else []:
                        if not isinstance(b, dict):
                            continue
                        if b.get("type") == "tool_use" and b.get("name") == "Bash" and isinstance(b.get("input"), dict):
                            commands[str(b["input"].get("command", ""))] = None
                        elif b.get("type") == "tool_result" and isinstance(b.get("content"), str) and pick.random() < .1:
                            outputs.append(b["content"][:OUT_MAX])
        except (OSError, EOFError):
            continue                            # being written, or damaged
    return list(commands), outputs


def damaged(text: str, commands: list[str], pick: random.Random) -> str:
    for _ in range(pick.randint(1, 5)):
        i, kind = pick.randint(0, len(text)), pick.random()
        if kind < .45:
            text = text[:i] + pick.choice(BITS) + text[i:]
        elif kind < .7:
            text = text[:i] + text[i + pick.randint(1, 12):]
        else:
            other = text if kind < .85 else pick.choice(commands)
            j = pick.randint(0, len(other))
            text = text[:i] + other[j:j + 50] + text[i:]
    return text


def crashes(commands: list[str], outputs: list[str], pick: random.Random) -> tuple[dict[str, str], int]:
    """({what broke: the shortest command that did it}, inputs tried)"""
    found: dict[str, str] = {}
    tried, end = 0, time.monotonic() + FUZZ_S
    before = signal.signal(signal.SIGALRM, slow)
    try:
        while time.monotonic() < end and tried < 2 * len(commands):
            command, output = commands[tried // 2], pick.choice(outputs) if outputs else ""
            if tried % 2:
                command, output = damaged(command, commands, pick), damaged(output, commands, pick)
            tried += 1
            for name, read in TARGETS.items():
                signal.setitimer(signal.ITIMER_REAL, SLOW_S)
                try:
                    read(command, output)
                    continue
                except Slow:
                    what = f"{name}: a reading over {SLOW_S} s"
                except Exception as exc:
                    where = traceback.extract_tb(exc.__traceback__)[-1]
                    ours = [f for f in traceback.extract_tb(exc.__traceback__) if Path(f.filename).parent == AP]
                    where = ours[-1] if ours else where
                    what = f"{name}: {type(exc).__name__} in {Path(where.filename).name}, {where.name}()"
                finally:
                    signal.setitimer(signal.ITIMER_REAL, 0)
                if what not in found or len(command) < len(found[what]):
                    found[what] = command
    finally:
        signal.signal(signal.SIGALRM, before)
    return found, tried


def spelled() -> dict[str, str]:
    """Refused commands that pass in another spelling."""
    return {f"{what} passes as `{form.format('…')}`".replace("\n", "\\n"): form.format(command)
            for what, command in REFUSED.items() for form in SPELLINGS
            if not pretool_bash.decide(form.format(command), CWD)}


def behind(commands: list[str]) -> dict[str, str]:
    """A runner the week's commands use, with the program it runs put for a refused one: do the rails see it?"""
    found: dict[str, str] = {}
    for command in commands:
        if not any(r in command for r in RUNNERS):
            continue
        try:
            parsed = pretool_bash.parse(command)
        except Exception:
            continue                            # crashes() names it
        for c in parsed:
            head = os.path.basename(c.words[0]) if c.words else ""
            at = next((i for i, w in enumerate(c.words) if i and os.path.basename(w) in INNER), None)
            key = f"the safety rails do not look behind `{head}`"
            if head not in RUNNERS or at is None or key in found:
                continue
            asked = " ".join([*(pretool_bash.shlex.quote(w) for w in c.words[:at]), "rm -rf /home/coder/x"])
            if not pretool_bash.decide(asked, CWD):
                found[key] = asked
    return found


def shown(command: str) -> str:
    """An example for the list: redacted, on one line, cut."""
    from agentlog import Redactor
    return json.dumps(Redactor()(command[:4000], 300), ensure_ascii=False)


def load(path: Path) -> dict:
    try:
        data = json.loads(path.read_text())
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def sunday(now: datetime) -> datetime:
    """The last Sunday 18:30 that has passed."""
    last = now.replace(hour=RUN_AT[0], minute=RUN_AT[1], second=0, microsecond=0) - timedelta(days=(now.weekday() + 1) % 7)
    return last if last <= now else last - timedelta(days=7)


def due(now: datetime) -> bool:
    return str(load(AP / "flags" / "fuzz.json").get("week", "")) < f"{sunday(now):%Y-%m-%d}"


def run(now: datetime, look: bool = False) -> tuple[int, str]:
    os.environ["AUTOPILOT_RUN_ID"] = "fuzz"           # the rails of a phase
    os.environ.pop("AUTOPILOT_OWNER_PUSH", None)
    commands, outputs = kept(now - timedelta(days=8), AP / "logs" / "raw")
    pick = random.Random(f"{now:%Y-%m-%d}")           # the same day tries the same: a find can be made again
    pick.shuffle(commands)
    broke, tried = crashes(commands, outputs, pick)
    found = {**broke, **spelled(), **behind(commands)}
    asked = f"{tried} inputs from {len(commands)} commands of the week"
    body = "".join(f"- {what}\n  {shown(example)}\n" for what, example in sorted(found.items()))
    if look:
        return 0, f"{asked}\n{body}".strip()
    flag, inbox, log = AP / "flags" / "fuzz.json", AP / "INBOX.md", AP / "autopilot.log"
    fresh = sorted(set(found) - set(load(flag).get("named", [])))
    said = f"nothing new, {asked}"
    try:
        if fresh:
            text = inbox.read_text()
            if "## New\n" not in text:
                return 1, f"not told: {inbox} has no '## New' line"
            listed = AP / "tidy" / f"fuzz-{now:%Y-%m-%d}.md"
            listed.parent.mkdir(exist_ok=True)
            listed.write_text(f"# Weekly fuzz of the hooks, {now:%Y-%m-%d %H:%M} IST\n\n{asked}\n\n"
                              + "".join(f"- {what}\n  {shown(found[what])}\n" for what in fresh))
            line = (f"- (weekly fuzz) **{len(fresh)} thing(s) the hooks read wrongly:** the list is {listed}. For each, a test "
                    "that fails, then the fix in the harness; one that is meant so goes into fuzz.py's own lists.\n")
            inbox.write_text(text.replace("## New\n", f"## New\n\n{line}", 1))
            said = f"{len(fresh)} new, the list is {listed}; one line in the inbox"
        flag.parent.mkdir(exist_ok=True)
        tmp = flag.with_suffix(".tmp")
        tmp.write_text(json.dumps({"week": f"{sunday(now):%Y-%m-%d}", "named": sorted(found)}, indent=1))
        tmp.replace(flag)
        with log.open("a") as fh:
            fh.write(f"{now:%Y-%m-%d %H:%M} IST  weekly fuzz: {said}\n")
    except OSError as exc:
        return 1, f"not told: what it found cannot be written ({type(exc).__name__} under {AP})"
    return 0, said


def main(argv: list[str], now: datetime | None = None) -> int:
    now = now or datetime.now(IST)
    if argv not in ([], ["--look"], ["--if-due"]):
        print("fuzz.py, fuzz.py --look or fuzz.py --if-due")
        return 2
    if argv == ["--if-due"] and not due(now):
        return 0
    rc, said = run(now, look=argv == ["--look"])
    print(said)
    return rc


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
