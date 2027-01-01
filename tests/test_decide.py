"""HARNESS-11: decide.py takes facts and gives the one action the bash runner takes. Not wired in.

Run: python3 -B -m unittest discover -s tests -p test_decide.py

PastCases: one test per kind of thing that has happened to the runner, with invented values.
SameAsBash: the runner's own functions, cut out of autopilot.sh as they are, run with stand-ins for
tmux, git, the clock, the box check and Claude; decide.py gets the same facts, and the two lists of
actions must be the same. No tmux server, no network, one bash process at a time.
A change to a decision these tests vary makes SameAsBash fail until decide.py says the same. They do
not see what a stand-in replaces, nor the parts decide.py says it leaves out.
"""
from __future__ import annotations

import ast
import itertools
import random
import re
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE))
import decide as d  # noqa: E402
import shadow as sh  # noqa: E402  HARNESS-12: what the runner records is replayed in every comparison here

RUNNER = (SOURCE / "autopilot.sh").read_text()
T0 = 1_800_000_000                       # an invented "now", in seconds


def function(name: str) -> str:
    """A function of autopilot.sh, word for word: a one-liner, or up to its closing brace at column 1."""
    one = re.search(rf"^{name}\(\)[ ]*\{{[^\n]*\}}(?:[ \t]*#[^\n]*)?$", RUNNER, re.M)
    if one:
        return one.group(0)
    found = re.search(rf"^{name}\(\) \{{.*?^\}}$", RUNNER, re.M | re.S)
    if not found:
        raise AssertionError(f"autopilot.sh has no function {name}")
    return found.group(0)


def arm(name: str, last: str) -> str:
    """The body of a `case` arm of autopilot.sh, up to the line `last` that closes it."""
    found = re.search(rf"^  {name}\)\n(.*?){re.escape(last)} ;;\n", RUNNER, re.M | re.S)
    if not found:
        raise AssertionError(f"autopilot.sh has no arm {name}) ending in {last}")
    return found.group(1) + last + "\n"


def value(name: str) -> int:
    return int(re.search(rf"^{name}=(\d+)", RUNNER, re.M).group(1))


def bash(script: str, cwd: Path) -> str:
    (cwd / "run.sh").write_text(script)                  # too long for one argument
    done = subprocess.run(["bash", "run.sh"], cwd=cwd, capture_output=True, text=True,
                          timeout=600, env={"PATH": "/usr/local/bin:/usr/bin:/bin", "LANG": "C.UTF-8"})
    if done.returncode:
        raise AssertionError(f"bash exit {done.returncode}: {done.stderr[-2000:]}")
    # HARNESS-12: a function with no stand-in (HARNESS-34's box_busy) only printed an error here, and the
    # comparison passed without the branch ever running.
    missing = sorted({line for line in done.stderr.splitlines()
                      if "command not found" in line or "unbound variable" in line})
    if missing:
        raise AssertionError("the stand-ins miss something the runner uses: " + "; ".join(missing[:5]))
    return done.stdout


# --- one kind of thing that happened ---------------------------------------------------------

def turn(memory=None, **facts):
    facts.setdefault("now", T0)
    return d.turn(memory or d.Memory(), d.Turn(**facts))


class PastCases(unittest.TestCase):
    def test_usage_limit_waits_half_an_hour_and_types_continue(self):
        action, memory = turn(limit=True)
        self.assertEqual(action, ("retry_wait", "usage limit"))
        self.assertEqual(d.RETRY_S[action.why], 1800)
        self.assertEqual(d.after_retry_wait(memory, action.why, "", True)[0].name, "type_continue")

    def test_an_api_error_waits_five_minutes(self):
        action, _ = turn(retry=True)
        self.assertEqual((action, d.RETRY_S[action.why]), (("retry_wait", "API error"), 300))

    def test_a_login_error_stops_the_runner(self):
        action, _ = turn(auth="authentication_failed", limit=True)     # it goes before a retry
        self.assertEqual(action, ("stop_auth", "authentication_failed"))

    def test_after_a_box_restart_nothing_starts_until_the_owner_has_seen_it(self):
        self.assertEqual(d.start(running=False, push_waiting=False, box_clear=False,
                                 config_ok=True, logged_in=True), ("refuse", "box"))
        self.assertEqual(d.start(running=False, push_waiting=False, box_clear=True,
                                 config_ok=True, logged_in=True).name, "start")

    def test_a_box_event_during_a_phase_interrupts_it_at_a_usage_limit(self):
        action, memory = turn(box_clear=False, limit=True)
        self.assertEqual(action, ("interrupt", "usage limit"))
        self.assertTrue(memory.held)
        self.assertEqual(d.between(stop=False, n=1, most=6, kind="", p0_left=False).name, "go_on")
        self.assertEqual(d.gate(False).name, "end_held")

    def test_seen_lifts_a_hold_in_the_middle_of_a_phase_and_the_turn_is_looked_at_again(self):
        stopped = T0 - 1000
        action, memory = turn(box_clear=False, stopped_at=stopped)
        self.assertEqual(action, ("wait", "held, not reminded"))
        action, memory = turn(memory, now=T0 + 20, stopped_at=stopped, freed=False)
        self.assertFalse(memory.held)
        self.assertEqual(action.name, "remind")

    def test_a_permission_prompt_alerts_after_five_minutes_and_once(self):
        memory, seen = d.Memory(), []
        for after in (0, 200, 299, 300, 320, 4000):
            action, memory = d.prompt(memory, True, T0 + after)
            seen.append(action.name)
        self.assertEqual(seen, ["wait", "wait", "wait", "alert_prompt", "wait", "wait"])

    def test_an_idle_turn_is_rescued_first_then_reminded(self):
        stopped = T0 - 20 * 60
        action, memory = turn(stopped_at=stopped)
        self.assertEqual(action.name, "rescue")
        freed, _ = turn(memory, stopped_at=stopped, freed=True)
        self.assertEqual(freed, ("wait", "rescued"))
        nothing, _ = turn(memory, stopped_at=stopped, freed=False)
        self.assertEqual(nothing.name, "remind")

    def test_a_long_idle_turn_with_nothing_running_alerts_the_owner(self):
        stopped = T0 - 2 * 3600
        _, memory = turn(stopped_at=stopped, freed=False)              # reminded
        action, _ = turn(memory, now=T0 + 20, stopped_at=stopped)
        self.assertEqual(action, ("alert_stuck", "nothing running"))

    def test_a_phase_waiting_on_the_bench_is_not_called_idle(self):
        """17 Dec 2026: a phase waiting on a long run outside its pane was alerted."""
        action, memory = turn(stopped_at=T0 - 2 * 3600, freed=False, waits=True)
        self.assertEqual(action, ("wait", "waits outside"))
        later, _ = turn(memory, now=T0 + 320, stopped_at=T0 - 2 * 3600, freed=False, waits=True)
        self.assertNotIn(later.name, ("remind", "alert_stuck"))

    def test_done_goes_on_to_the_next_phase(self):
        action, memory = turn(status="DONE")
        self.assertEqual(action, ("close", "DONE"))
        self.assertEqual(d.closed("DONE", True).name, "done")
        self.assertEqual(d.after_phase("done", True, False, 1, ""), (("next_phase", ""), 0))

    def test_blocked_and_nothing_left_stop_the_runner(self):
        for word in ("BLOCKED", "NOTHING_LEFT"):
            self.assertEqual(d.closed(word, True).name, "stop")
        self.assertEqual(d.after_phase("stop", True, False, 0, "")[0].name, "end")

    def test_needs_opus_restarts_the_phase_once_on_the_strong_model(self):
        self.assertEqual(d.closed("NEEDS_OPUS", True).name, "needs_strong")
        self.assertEqual(d.after_phase("needs_strong", True, False, 0, "")[0].name, "restart_strong")
        self.assertEqual(d.after_phase("needs_strong", True, True, 0, "")[0].name, "end")
        self.assertEqual(d.after_phase("needs_strong", False, False, 0, "")[0].name, "end_held")

    def test_two_phases_without_a_status_end_the_run(self):
        action, fails = d.after_phase("no_status", True, False, 0, "")
        self.assertEqual((action.name, fails), ("next_phase", 1))
        self.assertEqual(d.after_phase("no_status", True, False, fails, "")[0].name, "end")

    def test_a_held_push_says_what_holds_it(self):
        good = dict(fetched=True, ahead=2, box_clear=True, story_done=True, window_open=True,
                    origin_behind=True, docs_wait=False, copy_on=True, copy_ok=True)
        self.assertEqual(d.push(d.Push(**good)).name, "run_suite")
        for change, why in ((dict(box_clear=False), "box"), (dict(story_done=False), "held story"),
                            (dict(origin_behind=False), "origin moved"), (dict(copy_ok=False), "copy")):
            self.assertEqual(d.push(d.Push(**{**good, **change})), ("hold", why))
        self.assertEqual(d.after_suite(1, True, True), ("hold", "suite failed"))
        self.assertEqual(d.after_suite(6, True, True).name, "retry_later")

    def test_a_closed_window_holds_the_push_and_the_runner_waits(self):
        # StockAgent's shape: 00:10-06:20, never the 1st, not Monday 03:00-04:00
        shape = dict(never_days=(1,), opens=10, closes=380, blackout=((1, 180, 240),))
        self.assertTrue(d.window(4, 26, 150, **shape))
        for weekday, day, minute in ((4, 26, 720), (4, 1, 150), (1, 26, 210), (4, 26, 380), (4, 26, 9)):
            self.assertFalse(d.window(weekday, day, minute, **shape), (weekday, day, minute))
        waiting = dict(ahead=2, box_clear=True, story_done=True, round_no=1)
        self.assertEqual(d.waiter(window_open=False, **waiting).name, "sleep")
        self.assertEqual(d.waiter(window_open=True, **waiting).name, "push_now")

    def test_a_window_that_closes_during_the_suite_holds_the_push(self):
        self.assertEqual(d.after_suite(0, True, False), ("hold", "window closed during the suite"))


    # --- what the runner does that is judged wrong: copied, not changed (the story's receipt) ----

    def test_judged_wrong_the_waiter_gives_up_after_a_push_that_could_be_tried_again(self):
        """Early Dec 2026: the last push of a run outlasted the window and the runner ended."""
        self.assertEqual(d.after_suite(0, True, False).name, "hold")
        self.assertEqual(d.waiter_after_push("hold").name, "end")

    def test_judged_wrong_a_stop_during_the_push_between_phases_still_starts_one(self):
        self.assertEqual(d.gate(True).name, "go_on")                  # after the push, only the box

    def test_judged_wrong_a_phase_on_the_strong_model_that_asks_for_it_runs_once_more(self):
        self.assertEqual(d.after_phase("needs_strong", True, False, 0, "")[0].name, "restart_strong")

    def test_judged_wrong_a_phase_that_once_asked_for_the_owner_is_never_looked_at_again(self):
        _, memory = turn(status="NEEDS_OWNER")
        later, _ = turn(memory, now=T0 + 9 * 3600, stopped_at=T0 + 3600)     # answered, worked, idle
        self.assertEqual(later, ("wait", ""))

    def test_judged_wrong_continue_is_typed_into_a_phase_that_finished_during_the_wait(self):
        _, memory = turn(limit=True)
        self.assertEqual(d.after_retry_wait(memory, "usage limit", "DONE", True)[0].name, "type_continue")


class NoEffects(unittest.TestCase):
    def test_no_tmux_git_clock_or_files_inside_it(self):
        tree = ast.parse((SOURCE / "decide.py").read_text())
        imported = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
        imported |= {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
        self.assertLessEqual(imported, {"__future__", "typing"})
        called = {n.func.id for n in ast.walk(tree) if isinstance(n, ast.Call) and isinstance(n.func, ast.Name)}
        self.assertEqual(called & {"open", "print", "input", "exec", "eval", "__import__"}, set())

    def test_the_numbers_written_inside_the_runners_lines_are_the_same(self):
        for mine, pattern in ((d.Turn(now=0).wait_grace_s, r"AUTOPILOT_WAIT_GRACE_S:-(\d+)"),
                              (d.RESCUE_AGAIN_S, r"rescued_at \)\) -ge (\d+)"),
                              (d.RETRY_S["API error"], r'why="API error"; pause=(\d+)'),
                              (d.WAITER_ROUNDS, r"for i in \$\(seq 1 (\d+)\); do +# 48 h")):
            self.assertEqual(mine, int(re.search(pattern, RUNNER).group(1)), pattern)
        hours = int(re.search(r"^DOCS_STALE=\$\(\((\d+) \* 3600\)\)", RUNNER, re.M).group(1))
        self.assertEqual(d.DOCS_STALE_S, hours * 3600)

    def test_its_numbers_are_the_runners(self):
        for mine, theirs in (("MAX_NUDGES", "MAX_NUDGES"), ("IDLE_MIN", "IDLE_NUDGE_MIN"),
                             ("STUCK_ALERT_MIN", "STUCK_ALERT_MIN"), ("WAIT_MAX_MIN", "WAIT_MAX_MIN"),
                             ("PROMPT_ALERT_MIN", "PROMPT_ALERT_MIN")):
            self.assertEqual(getattr(d, mine), value(theirs), theirs)
        self.assertEqual(d.RETRY_S["usage limit"], value("LIMIT_RETRY_MIN") * 60)


# --- the runner's own functions, side by side with decide.py ----------------------------------

# Stand-ins for everything run_phase touches outside its own decisions. Each turn of its loop begins
# with `sleep 20`: that is where the next turn's facts are put in place. Actions go to the trace.
PHASE_STUBS = r"""
set -u
CFG_ZONE=UTC CONTEXT_BUDGET=0 ACCT=a SES=none LEAN_ARGS="" CLAUDE=none REPO=. CFG_WORKSPACE=.
LIGHT_MODEL=light MONEY_MODEL=strong LIGHT_EFFORT=high P0=""
date() { case "$*" in +%s) echo "$NOW" ;; *) command date "$@" ;; esac; }
say() { echo "$*" >> "$TRACE"; }
log() { case "$1" in
    *"waits for you"*) say wait:owner ;;
    *"waits on live work"*) say wait:waits-outside ;;
    *"run real work: no alert"*) say wait:busy ;;
    *"not reminded, a box event"*) say wait:held ;;
    *"reminders used"*) say wait:reminders-used ;;
    *"rescue ended"*) say wait:rescued ;;
  esac; }
note() { :; }; meter() { :; }; secret_hooks() { :; }; mark_stopped() { :; }; estimate_story() { :; }
shadow_now() { SHADOW_NOW=$NOW; }                  # the runner's own asks the shell for the time
next_story() { :; }; outcome() { :; }              # HARNESS-40: no tracker here, and no action hangs on it
acct_env() { :; }; story_note() { :; }; push_note() { :; }
lean_side() { echo off; }; effort_for() { echo high; }; tokens_of() { :; }
tmux() { case "$1" in display-message) echo "$PANE" ;; esac; return 0; }
send() { case "$2" in "Autopilot check"*) say remind ;; continue) say type_continue ;; /exit) BOX=$BOXC BN=0 ;; esac; }
# LATE: the phase writes its last word just after the runner read the status file
rm() { command rm "$@"; case "$*" in *flags/limit) [ "$LATE" = 1 ] && printf DONE > "$CFG_STATE_DIR/runs/$PHASE_ID.status" ;; esac; }
alert_owner() { case "$1" in
    *"permission prompt"*) say alert_prompt ;;
    *"nothing running"*) say alert_stuck:nothing ;;
    *) say alert_stuck:waiting ;;
  esac; }
prompt_on_screen() { [ "$PROMPT" = 1 ]; }
# the first look of a turn finds BOX, a later one BOXL; LATE: the phase's last word lands just then
box_check() { box_gate; }
box_gate() { BN=$((BN + 1)); local v=$BOX; [ "$BN" = 1 ] || v=$BOXL
  [ "$v" = 1 ] && return 0
  [ "$BN" = 1 ] || [ "$LATE" != 1 ] || printf DONE > "$CFG_STATE_DIR/runs/$PHASE_ID.status"
  return 1; }
interrupt() { say "interrupt:$2"; }
worked_lately() { [ "$WORKED" = 1 ]; }
rescue_says() { [ -n "$1" ] || return 1
  case "$2" in --busy) [ "$BUSY" = 1 ] ;; --waits) [ "$WAITS" = 1 ] ;; esac; }
python3() { case " $* " in
    *" --kill "*) say rescue; [ "$FREED" = 1 ] && { echo "ended one"; return 0; }; return 1 ;;
  esac; return 1; }
sleep() { case "$1" in
    20) T=$((T + 1))
        [ -f "$SCEN/turn$T.sh" ] || { say "end-of-scenario"; exit 0; }
        say "turn $T"; . "$SCEN/turn$T.sh" ;;
    1800|300) say "retry_wait:$1"; . "$SCEN/after$T.sh" ;;
  esac; }
"""


def scene(turns: list[dict]) -> dict[str, str]:
    """The files of one scenario. A turn says what is new: a flag raised, a turn ended, the session
    gone. As on the box, a flag and .stopped then stay until the runner removes them."""
    out = {}
    for i, t in enumerate(turns, 1):
        run = '"$CFG_STATE_DIR/runs/$PHASE_ID'
        lines = [f"NOW={t['now']} PROMPT={int(t['prompt'])} BOX={int(t['box'])} WORKED={int(t['worked'])}",
                 f"PANE={'77' if t['pane'] else ''} FREED={int(t['freed'])} WAITS={int(t['waits'])} "
                 f"BUSY={int(t['busy'])} BOXC={int(t['box_close'])} BOXL={int(t['box_late'])} LATE={int(t['late'])} BN=0",
                 f'printf %s "{t["status"]}" > {run}.status"']
        lines += [f'echo x > "$FLAGS/{flag}"' for flag in ("limit", "retry") if t[flag]]
        if t["auth"]:
            lines.append(f'echo {t["auth"]} > "$FLAGS/auth"')
        if t["exited"]:
            lines.append(f'touch {run}.exited"')
        if t["stopped"] is not None:
            lines.append(f'touch -d @{t["stopped"]} {run}.stopped"')
        out[f"turn{i}.sh"] = "\n".join(lines) + "\n"
        out[f"after{i}.sh"] = (f"BOX={int(t['box_after'])} BN=0\n"
                               f'printf %s "{t["status_after"]}" > {run}.status"\n')
    return out


def decided(turns: list[dict], grace: int) -> list[str]:
    """The same scenario through decide.py, in the trace's own words. This is also the caller's side
    of the contract: what it has to remove, and what it reads again."""
    memory, out = d.Memory(), []
    limit = retry = exited = False
    auth, stopped = "", None
    for i, t in enumerate(turns, 1):
        out.append(f"turn {i}")
        limit, retry, exited = limit or t["limit"], retry or t["retry"], exited or t["exited"]
        auth, stopped = t["auth"] or auth, t["stopped"] if t["stopped"] is not None else stopped
        action, memory = d.prompt(memory, t["prompt"], t["now"])
        if action.name != "wait":
            out.append(action.name)
        facts = d.Turn(now=t["now"], status=t["status"], box_clear=t["box"], auth=auth,
                       limit=limit, retry=retry, exited=exited, stopped_at=stopped,
                       worked_lately=t["worked"], pane=t["pane"], waits=t["waits"], busy=t["busy"],
                       wait_grace_s=grace)
        asked_before = memory.waiting

        def ask(before, facts):
            """The runner looks at the box again before it acts; turned: asked afresh."""
            action, after = d.turn(before, facts)
            if not t["box_late"] and action.name not in ("close", "stop_auth") and action.why != "rescued":
                action, after = d.turn(d.look(before, facts.box_clear), facts._replace(box_clear=False))
            return action, after

        action, memory = ask(memory, facts)
        if memory.waiting and not asked_before:
            out.append("wait:owner")
        if action.name == "rescue":
            out.append("rescue")
            action, memory = ask(memory, facts._replace(freed=t["freed"]))
        if action.name == "wait":
            if action.why:
                out.append("wait:" + {"waits outside": "waits-outside", "busy": "busy", "rescued": "rescued",
                                      "held, not reminded": "held", "reminders used": "reminders-used"}[action.why])
        elif action.name == "remind":
            out.append("remind")
        elif action.name == "alert_stuck":
            out.append("alert_stuck:" + ("nothing" if action.why == "nothing running" else "waiting"))
        elif action.name == "interrupt":
            late = "DONE" if t["late"] and (limit or not t["box_late"]) else t["status"]   # a held box is looked at again
            if action.why != "Claude exited without a status":
                limit, retry = (False, retry) if limit else (limit, False)
            if d.confirm_interrupt(late, action.why).name == "interrupt":
                return out + [f"interrupt:{action.why}", "ret 4"]
        elif action.name == "retry_wait":
            limit, retry = (False, retry) if action.why == "usage limit" else (limit, False)
            out.append(f"retry_wait:{d.RETRY_S[action.why]}")
            then, memory = d.after_retry_wait(memory, action.why, t["status_after"], t["box_after"])
            if then.name == "interrupt":
                return out + [f"interrupt:{then.why}", "ret 4"]
            if then.name == "type_continue":
                out.append("type_continue")
                stopped = None
        elif action.name == "stop_auth":
            return out + ["ret 1"]
        elif action.name == "no_status":
            return out + ["ret 2"]
        elif action.name == "close":
            ended = d.closed(action.why, t["box_close"]).name
            return out + [f"ret { {'done': 0, 'stop': 1, 'needs_strong': 3, 'held': 4}[ended]}"]
        else:
            raise AssertionError(action)
    return out + ["end-of-scenario"]


def quiet(now: int, **over) -> dict:
    t = dict(now=now, status="", prompt=False, box=True, auth="", limit=False, retry=False,
             exited=False, stopped=None, worked=False, pane=True, freed=False, waits=False, busy=False,
             late=False)
    t.update(over)
    t.setdefault("box_late", t["box"])
    t.setdefault("box_after", t["box_late"])
    t.setdefault("box_close", t["box"])
    t.setdefault("status_after", t["status"])
    return t


def random_turns(rng: random.Random) -> list[dict]:
    """Mostly quiet turns, so that the idle and reminder paths are reached many turns deep."""
    now, turns, box = T0, [], True
    for i in range(rng.randint(3, 14)):
        now += rng.choice((20, 20, 20, 200, 300, 320, 900, 1500, 3600, 7200))
        stopped = None                                  # None: no new turn has ended
        if i == 0 or rng.random() < 0.30:
            stopped = now - rng.choice((0, 600, 899, 900, 901, 1800, 3599, 3600, 5000, 21599, 21600, 30000))
        box = (box and rng.random() > 0.04) or rng.random() < 0.1    # "seen" lifts a hold
        word = rng.choices(("", "NEEDS_OWNER", "DONE", "NOTHING_LEFT", "BLOCKED", "NEEDS_OPUS", "done"),
                           (84, 6, 2, 2, 2, 2, 2))[0]
        limit, retry = rng.random() < 0.06, rng.random() < 0.05
        t = quiet(now, status=word, stopped=stopped, box=box, limit=limit, retry=retry,
                  auth="authentication_failed" if rng.random() < 0.02 else "",
                  exited=rng.random() < 0.02, prompt=rng.random() < 0.35, worked=rng.random() < 0.08,
                  pane=rng.random() > 0.05, freed=rng.random() < 0.12, waits=rng.random() < 0.20,
                  busy=rng.random() < 0.25, late=rng.random() < 0.2)
        t["box_late"] = box and rng.random() > 0.04
        box = t["box_late"]                             # a box event stays
        t["box_after"] = box and rng.random() > 0.2
        t["box_close"] = box and rng.random() > 0.2
        t["status_after"] = rng.choice((word, word, word, "DONE"))
        turns.append(t)
    return turns


class SameAsBash(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory(prefix="decide-")
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        (self.root / "ap").mkdir()
        (self.root / "ap/protocol.md").write_text("x\n")

    def phase_script(self, grace: int) -> str:
        parts = [PHASE_STUBS]
        for name in ("MAX_NUDGES", "IDLE_NUDGE_MIN", "STUCK_ALERT_MIN", "WAIT_MAX_MIN",
                     "PROMPT_ALERT_MIN", "LIMIT_RETRY_MIN"):
            parts.append(f"{name}={value(name)}")
        parts.append(f"WAIT_GRACE_S={grace} AP={self.root}/ap RESCUE={self.root}/ap/rescue.py")
        parts += [function(n) for n in ("shadow", "shadow_marks", "age_min", "word", "finished", "held_now",
                                        "run_phase")]
        return "\n".join(parts)

    def run_scenarios(self, scenarios: list[list[dict]], grace: int = 300) -> list[list[str]]:
        for n, turns in enumerate(scenarios):
            folder = self.root / f"s{n}"
            (folder / "runs").mkdir(parents=True)
            (folder / "flags").mkdir()
            (folder / "shadow").mkdir()
            for name, text in scene(turns).items():
                (folder / name).write_text(text)
        bash(self.phase_script(grace) + f"""
for i in $(seq 0 {len(scenarios) - 1}); do
  ( SCEN={self.root}/s$i CFG_STATE_DIR={self.root}/s$i FLAGS={self.root}/s$i/flags TRACE={self.root}/s$i/trace
    NOW={T0} T=0 PROMPT=0 BOX=1 BOXC=1 BOXL=1 BN=0 LATE=0
    run_phase 1 6 light; say "ret $?" ) >/dev/null
done
""", self.root)
        return [(self.root / f"s{n}/trace").read_text().splitlines() for n in range(len(scenarios))]

    def assert_same(self, scenarios, grace=300):
        theirs = self.run_scenarios(scenarios, grace)
        for n, (turns, trace) in enumerate(zip(scenarios, theirs)):
            self.assertEqual(decided(turns, grace), trace, f"scenario {n}: {turns}")
            self.assert_shadow_of_phase(self.root / f"s{n}" / "shadow", trace, f"scenario {n}: {turns}")
        return theirs

    def assert_shadow_of_phase(self, folder: Path, trace: list[str], say: str):
        """The runner's record of the same scenario: what it says bash did is what bash did here, and
        decide.py, asked with the recorded facts alone, does the same."""
        files = sorted(folder.glob("*.trace"))
        self.assertEqual(len(files), 1, say)
        rows = sh.replay_phase(files[0].read_text().splitlines())
        acted = [line for line in trace if not line.startswith("turn ") and line != "end-of-scenario"]
        self.assertEqual([x for r in rows for x in r.bash], acted, say)
        self.assertEqual([r.mine for r in rows], [r.bash for r in rows], say)

    def test_the_past_cases_turn_by_turn(self):
        later = lambda n: T0 + 20 * n                                     # noqa: E731
        idle = dict(stopped=T0 - 2 * 3600)
        cases = [
            [quiet(later(1), limit=True), quiet(later(2), status="DONE")],                  # usage limit
            [quiet(later(1), limit=True, box_after=False)],                  # an event during the wait
            [quiet(later(1), limit=True, box_after=False, status_after="DONE"),
             quiet(later(2), status="DONE", box=False)],
            [quiet(later(1), limit=True, status_after="DONE")],         # finished during the wait
            [quiet(later(1), auth="authentication_failed", limit=True)],
            [quiet(later(1), retry=True), quiet(later(2), status="DONE")],                  # API error
            [quiet(later(1), box=False, retry=True)],
            [quiet(later(1), exited=True)], [quiet(later(1), box=False, exited=True)],
            [quiet(later(1), prompt=True), quiet(later(17), prompt=True), quiet(later(18), prompt=True)],
            [quiet(later(n), **idle) for n in range(1, 4)],                                 # idle turn
            [quiet(later(1), freed=True, **idle), quiet(later(2), **idle)],
            [quiet(later(n), waits=True, **idle) for n in range(1, 4)],
            [quiet(later(1), **idle), quiet(later(2), busy=True, **idle), quiet(later(40), **idle)],
            [quiet(later(n), stopped=T0 - 1000 - n) for n in range(1, 6)],          # 3 reminders, no more
            [quiet(later(1), status="NEEDS_OWNER", **idle), quiet(later(2), **idle)],
            [quiet(later(1), status="DONE")], [quiet(later(1), status="BLOCKED")],
            [quiet(later(1), status="NOTHING_LEFT")], [quiet(later(1), status="NEEDS_OPUS")],
            [quiet(later(1), status="DONE", box=False)],
            [quiet(later(1), status="DONE", box_close=False)],          # an event while it closes
            # both flags at once: two waits; and .stopped is gone after "continue"
            [quiet(later(1), limit=True, retry=True, stopped=T0 - 2 * 3600), quiet(later(2)), quiet(later(3))],
            [quiet(later(1), box=False, limit=True, late=True), quiet(later(2), status="DONE", box=False)],
            [quiet(later(1), status="NEEDS_OWNER", retry=True), quiet(later(2), status="NEEDS_OWNER")],
            # 7 h idle and still waiting on work outside: reminded, then alerted as such
            [quiet(later(n), waits=True, stopped=T0 - 7 * 3600) for n in range(1, 4)],
            # seen in mid-phase: the turn skipped while held is reminded
            [quiet(later(1), box=False, **idle), quiet(later(2), **idle), quiet(later(3), **idle)],
            [quiet(later(1), box=False), quiet(later(2), limit=True), quiet(later(3), status="DONE")],
            # an exit and a retry flag in one turn: the wait comes first
            [quiet(later(1), limit=True, exited=True), quiet(later(2))],
            # the box turns between the turn's first look and the act
            [quiet(later(1), exited=True, box_late=False, late=True), quiet(later(2), status="DONE", box=False)],
            [quiet(later(1), retry=True, box_late=False)],
            [quiet(later(1), box_late=False, **idle)],
            [quiet(later(1), box_late=False, pane=False, **idle), quiet(later(2), box=False, pane=False, **idle)],
        ]
        traces = self.assert_same(cases)
        said = {line for trace in traces for line in trace}
        for must in ("rescue", "remind", "alert_prompt", "alert_stuck:nothing", "type_continue",
                     "retry_wait:1800", "retry_wait:300", "wait:waits-outside", "wait:busy", "alert_stuck:waiting",
                     "wait:reminders-used", "wait:rescued", "wait:owner", "interrupt:usage limit", "interrupt:API error",
                     "interrupt:Claude exited without a status", "ret 0", "ret 1", "ret 2", "ret 3", "ret 4"):
            self.assertIn(must, said, "the scenarios no longer reach it in bash: the comparison is empty there")

    def test_random_turns_give_the_same_actions(self):
        rng = random.Random(11)
        scenarios = [random_turns(rng) for _ in range(150)]
        traces = self.assert_same(scenarios)
        said = [line for trace in traces for line in trace]
        for must, at_least in (("remind", 30), ("alert_stuck:nothing", 5),
                               ("alert_prompt", 20), ("wait:waits-outside", 10), ("wait:busy", 3),
                               ("wait:rescued", 5), ("type_continue", 10), ("wait:held", 1)):
            self.assertGreaterEqual(said.count(must), at_least, must)

    def test_random_turns_with_no_grace(self):
        rng = random.Random(12)
        self.assert_same([random_turns(rng) for _ in range(60)], grace=0)

    # --- between phases, at the end, and at start -------------------------------------------

    def test_the_runner_loop(self):
        body = arm("_run", '    tmux kill-session -t "$SES" 2>/dev/null')
        rng = random.Random(13)
        cases = []
        for _ in range(400):
            cases.append(dict(most=rng.randint(1, 4), stop_at=rng.choice((0, 0, 0, 1, 2)),
                              stop_push=rng.choice((0, 0, 0, 1, 2, 3)), takeover=int(rng.random() < 0.15),
                              kind=rng.choice(("", "", "triage")), p0=rng.randint(0, 3),
                              box=[int(rng.random() > 0.06) for _ in range(30)],
                              rcs=[rng.choices((0, 1, 2, 3, 4), (10, 2, 4, 5, 1))[0] for _ in range(14)]))
        (self.root / "ap/autopilot.sh").write_text("#!/bin/sh\necho take_over\n")
        (self.root / "ap/autopilot.sh").chmod(0o755)
        script = [f"AP={self.root}/ap", r"""
set -u
SES=none CONTEXT_BUDGET=0 CFG_ERR="" MONEY_MODEL=strong LIGHT_MODEL=light LIGHT_EFFORT=high
log() { :; }; note() { :; }; say() { echo "$*"; }
health_line() { :; }; ensure_guard() { :; }; ensure_page() { :; }; ensure_tonight() { :; }
ensure_evening() { :; }; ensure_pusher() { :; }; tmux() { :; }
maybe_push() { M=$((M + 1)); [ "$STOP_PUSH" = "$M" ] && touch "$FLAGS/stop"; return 0; }
push_beside() { maybe_push; }; push_finish() { :; }; flush_notes() { :; }
push_wait() { say push_wait; [ "$TAKEOVER" = 0 ] || echo "1 a 0 " > "$FLAGS/takeover"; }
pick_model() { echo light; }
box_gate() { local v=${BOX[$B]:-1}; B=$((B + 1)); [ "$v" = 1 ]; }
p0_read() { :; }
p0_next() { [ "$P0LEFT" -gt 0 ] || return 1; P0LEFT=$((P0LEFT - 1)); P0=X; }
run_phase() { local rc=${RCS[$R]:-1}; R=$((R + 1)); PHASE_ID=id$R
  [ "$STOP_AT" = "$R" ] && touch "$FLAGS/stop"; say "phase $1 $3"; return "$rc"; }
""", function("shadow"), 'shadow_start() { say pin; }; shadow_report() { say report; }\nrunner() {\n' + body + "}\n"]
        for n, c in enumerate(cases):
            script.append(f"""
( CFG_STATE_DIR={self.root} FLAGS={self.root}/f{n}; mkdir -p "$FLAGS"; B=0 R=0 M=0 P0="" P0_LIST=""
  SHADOW_FILE={self.root}/f{n}/runner.trace
  P0LEFT={c['p0']} STOP_AT={c['stop_at']} STOP_PUSH={c['stop_push']} TAKEOVER={c['takeover']}
  BOX=({' '.join(map(str, c['box']))}); RCS=({' '.join(map(str, c['rcs']))})
  echo "case {n}"; runner _run {c['most']} a 0 {c['kind']} )
[ ! -f {self.root}/f{n}/stop ] || echo stop_left""")
        theirs = bash("\n".join(script), self.root).split("case ")[1:]
        self.assertEqual(len(theirs), len(cases))
        said = set()
        for n, (c, text) in enumerate(zip(cases, theirs)):
            self.assertEqual(self.loop(c), text.splitlines()[1:], f"case {n}: {c}")
            said |= set(text.splitlines()[1:])
            rows = sh.replay_runner((self.root / f"f{n}/runner.trace").read_text().splitlines())
            self.assertEqual([r.mine for r in rows], [r.bash for r in rows], f"case {n}: {c}")
            self.assertEqual(sum(r.kind == "after" for r in rows),
                             sum(x.startswith("phase ") for x in text.splitlines()), f"case {n}: {c}")
        self.assertLessEqual({"take_over", "push_wait", "phase 1 strong", "stop_left"}, said)

    @staticmethod
    def loop(c: dict) -> list[str]:
        box, rcs, out = iter(c["box"]), iter(c["rcs"]), ["pin"]            # the replay is pinned first
        clear = lambda: bool(next(box, 1))                                # noqa: E731
        kind, n, fails, p0, stop, ran, pushes = c["kind"], 0, 0, c["p0"], False, 0, 0
        outcome_of = {0: "done", 1: "stop", 2: "no_status", 3: "needs_strong", 4: "held"}
        held = False
        while True:
            left = True
            if kind == "p0" and not stop and n < c["most"]:
                left = p0 > 0
                p0 -= left
            action = d.between(stop=stop, n=n, most=c["most"], kind=kind, p0_left=left)
            if action.name == "go_on":
                action = d.gate(clear())
            if action.name == "go_on":
                pushes += 1                                               # the push between phases
                stop = stop or c["stop_push"] == pushes
                action = d.gate(clear())
            if action.name != "go_on":
                held = action.name == "end_held"
                if action.why == "stop requested":
                    stop = False                                          # the caller removes the flag
                break
            n += 1
            model, strong = "light", False
            while True:
                out.append(f"phase {n} {model}")
                rc = next(rcs, 1)
                ran += 1
                stop = stop or c["stop_at"] == ran
                asked = clear() if rc == 3 and not strong else True
                action, fails = d.after_phase(outcome_of[rc], asked, strong, fails, kind)
                if action.name != "restart_strong":
                    break
                model, strong = "strong", True
            if not (rc == 3 and not strong and not asked):                # a box event before the restart
                out.append("report")
            if action.name != "next_phase":
                held = action.name == "end_held"
                break
            if action.why == "work P0":
                kind = "p0"
        if d.at_end(held, held or clear()).name == "push_wait":           # asked only when not held
            out += ["push_wait", "report"]                                # what the last push recorded, too
            if d.after_push_wait(bool(c["takeover"])).name == "take_over":
                out.append("take_over")
        else:
            out.append("report")                                          # a box event: still its own replay
        return out + (["stop_left"] if stop else [])

    def test_start(self):
        body = arm("start", '    echo "autopilot started on account $acct (at most $max phases). '
                            'Watch it: tmux attach -t $SES"')
        script = [r"""
set -u
CFG_STATE_DIR=$PWD MAX_DEFAULT=6 SES=none AP=. REPO=. ACCOUNT_B_DIR=/none
log() { :; }; health_line() { :; }; ensure_guard() { :; }; ensure_page() { :; }; ensure_tonight() { :; }
ensure_evening() { :; }; ensure_pusher() { :; }; caller_acct() { echo a; }
box_check() { BOX_MSG=box; [ "$BOX" = 1 ]; }
claude_stub() { [ "$LOGIN" = 1 ] && echo '{"loggedIn": true}'; }
CLAUDE=claude_stub
env() { while [[ $1 == -u ]]; do shift 2; done; "$@"; }
# the waiting runner: PICK=picked takes the flag over once it is there; gone ends; never does neither
sleep() { [ "$PICK" != picked ] || rm -f "$FLAGS/takeover"; }
tmux() { case "$1" in
    has-session) H=$((H + 1)); [ "$RUNNING" = 1 ] && { [ "$PICK" != gone ] || [ "$H" = 1 ]; } ;;
    new-session) echo ACTION start ;;
  esac; }
starting() {
""" + body + "}\n"]
        cases = [c for c in itertools.product((0, 1), (0, 1), (0, 1), (0, 1), (0, 1), (0, 1),
                                              ("picked", "never", "gone"))
                 if c[6] == "picked" or (c[0] and c[1])]
        for n, (running, waiting, box, config, login, budget, pick) in enumerate(cases):
            script.append(f"""
echo "case {n}"
mkdir -p {self.root}/g{n}; touch {self.root}/g{n}/stop
( FLAGS={self.root}/g{n}; [ {waiting} = 1 ] && touch "$FLAGS/push_wait"
  RUNNING={running} BOX={box} LOGIN={login} CFG_ERR="{'' if config else 'bad file'}"
  CONTEXT_BUDGET={0 if budget else 'x'} PICK={pick} H=0
  starting start )
[ ! -f {self.root}/g{n}/stop ] || echo STOP_LEFT
[ ! -f {self.root}/g{n}/takeover ] || echo TAKEOVER_LEFT""")
        theirs = bash("\n".join(script), self.root).split("case ")[1:]
        self.assertEqual(len(theirs), len(cases))
        seen = set()
        for (running, waiting, box, config, login, budget, pick), text in zip(cases, theirs):
            mine = d.start(running=bool(running), push_waiting=bool(waiting), box_clear=bool(box),
                           config_ok=bool(config), logged_in=bool(login), budget_ok=bool(budget))
            goes_on = mine.name in ("start", "takeover")     # the runner removes the stop flag then
            self.assertEqual("STOP_LEFT" in text, not goes_on, text)
            self.assertNotIn("TAKEOVER_LEFT", text)
            if mine.name == "takeover":
                mine = d.takeover_result(picked_up=pick == "picked", running=pick == "never")
            said = ("refuse:box" if "box\nNot started." in text else
                    "refuse:config" if "Not started: bad file" in text else
                    "refuse:login" if "is not logged in" in text else
                    "refuse:budget" if "CONTEXT_BUDGET must be" in text else
                    "taken_over" if "taking over" in text else
                    "already_running" if "already running" in text else
                    "start" if "ACTION start" in text else text)
            self.assertEqual(f"{mine.name}:{mine.why}" if mine.why else mine.name, said,
                             (running, waiting, box, config, login, budget, pick, text))
            seen.add(said)
        self.assertEqual(seen, {"refuse:box", "refuse:config", "refuse:login", "refuse:budget", "taken_over",
                                "already_running", "start"})

    def test_the_push(self):
        good = dict(fetch=1, main=1, ahead=2, box=1, clear=1, window=1, ancestor=1, docs=0, copy=1,
                    copy_ok=1, branch="main", status=1, dirty=0, rc=0, window2=1, box2=1, pushed=1)
        before = [dict(zip(("fetch", "main", "ahead", "box", "clear", "window", "ancestor", "docs"), v))
                  for v in itertools.product((1, 0), (1, 0), (2, 0), (1, 0), (1, 0), (1, 0), (1, 0), (0, 1))]
        how = [dict(copy=1, copy_ok=ok) for ok in (1, 0)]
        how += [dict(copy=0, branch=b, status=s, dirty=x)
                for b, s, x in itertools.product(("main", "story/X"), (1, 0), (0, 1))]
        cases = [{**good, **first, **then} for first in before for then in how]
        cases += [{**good, "rc": rc, "window2": w, "box2": b, "pushed": p}
                  for rc in (0, 1, 6, 8, 9, 90) for w in (0, 1) for b in (0, 1) for p in (0, 1)]
        cases += [{**good, "story": 1, "docs": n, "window": w, "copy": c}      # HARNESS-31
                  for n in (0, 1) for w in (0, 1) for c in (0, 1)]
        cases += [{**good, "on_main": 0, "rc": rc, "window2": w, "box2": b}
                  for rc in (0, 1) for w in (0, 1) for b in (0, 1)]
        # HARNESS-34: a guarded run on the box, and the product's own push check with one push a window
        cases += [{**good, "box_busy": 1, "docs": n, "story": t} for n in (0, 1) for t in (0, 1)]
        names = ("fetch", "copy", "copy_ok", "docs", "box_busy", "had", "open", "story")
        cases += [{**good, "check": 1, **dict(zip(names, v))}
                  for v in itertools.product((1, 0), (1, 0), (1, 0), (0, 1), (0, 1), (0, 1), (1, 0), (0, 1))]
        cases += [{**good, "check": 1, "window": w, "rc": rc, "window2": w2, "box2": b}
                  for w in (0, 1) for rc in (0, 1, 6) for w2 in (0, 1) for b in (0, 1)]
        cases += [{**good, "check": 1, "copy": 0, "branch": br, "dirty": x, "had": h}
                  for br in ("main", "story/X") for x in (0, 1) for h in (0, 1)]
        script = [r"""
set -u
CFG_HOLD_STORY=X CFG_STATE_DIR=$PWD CFG_ZONE=UTC CFG_DOCS_LATE=285 REPO=$PWD PUSH_COPY=$PWD LOG=/dev/null
say() { echo "$*"; }
later_or_hold() { if [ -n "${CFG_PUSH_CHECK:-}" ]; then say "later:$1"; else say "hold:$1"; fi; }
log() { case "$1" in
    *"full suite on"*) say run_suite ;;
    *"a guarded run holds the box"*) say "later:box busy" ;;
    *"this window has had its push"*) say "later:window had its push" ;;
    *"fetch failed"*) later_or_hold "fetch failed" ;;
    *"main could not be read"*) say "hold:main unreadable" ;;
    *"held until"*) say "hold:held story" ;;
    *"wait for a job-free window"*) later_or_hold window ;;
    *"origin/main moved"*) say "hold:origin moved" ;;
    *"documents only"*) say "later:documents only" ;;
    *"a story's suite holds the box"*) say "later:story suite" ;;
    *"clean copy could not be made"*) later_or_hold copy ;;
    *"not main, and the clean copy is off"*) say "hold:not on main" ;;
    *"git status unreadable"*) say "hold:status unreadable" ;;
    *"uncommitted or untracked"*) say "hold:unfinished files" ;;
    *"another guarded run"*) say "later:another run" ;;
    *"harness.toml is missing or bad"*) say "hold:settings" ;;
    *"secret scan held"*) say "hold:secret scan" ;;
    *"suite failed"*) say "hold:suite failed" ;;
    *"window closed during"*) later_or_hold "window closed during the suite" ;;
    *"main was rewritten"*) say "hold:main rewritten" ;;
    "pushed "*) : ;;
    "push failed"*) say push_failed ;;
  esac; }
note() { :; }; left_behind() { echo nothing; }
ahead() { echo "$AHEAD"; [ "$MAIN" = 1 ]; }
box_gate() { BOXN=$((BOXN + 1)); local v=$BOX1; [ "$BOXN" = 1 ] || v=$BOX2
  [ "$v" = 1 ] || { say hold:box; return 1; }; }
push_clear() { [ "$CLEAR" = 1 ]; }
now() { :; }
box_busy() { [ "$BOXBUSY" = 1 ]; }
# without a check: the guard's look, then the one after the suite. With one: its timetable and --live
# looks before the suite, and --live after it.
in_window() { case "$*" in
    "--for 45") PUSH_SAID=open-window ;;
    "--for 45 --live") [ "$OPEN" = 1 ] ;;
    *) WN=$((WN + 1)); if [ -z "${CFG_PUSH_CHECK:-}" ] && [ "$WN" = 1 ]; then [ "$W1" = 1 ]; else [ "$W2" = 1 ]; fi ;;
  esac; }
docs_wait() { [ "$DOCS" = 1 ]; }
copy_on() { [ "$COPY" = 1 ]; }
story_busy() { [ "$STORY" = 1 ]; }
FLAGS=$PWD
push_copy() { [ "$COPY_OK" = 1 ] || { echo why; return 1; }; }
suite() { return "$RC"; }
PREPUSH=suite
git() { case " $* " in
    *" fetch "*) [ "$FETCH" = 1 ] ;;
    *" --abbrev-ref "*) echo "$BRANCH" ;;
    *" rev-parse "*) [ "$MAIN" = 1 ] && echo 0123456789abcdef ;;
    *" merge-base --is-ancestor origin/main "*) [ "$ANCESTOR" = 1 ] ;;
    *" merge-base "*) [ "$ONMAIN" = 1 ] ;;
    *" status "*) [ "$STATUS" = 1 ] || return 1; [ "$DIRTY" = 0 ] || echo " M a.py" ;;
    *" push "*) say push; [ "$PUSHED" = 1 ] ;;
  esac; }
""", function("shadow"), function("said_once"), function("mark_next"), function("maybe_push")]
        for n, c in enumerate(cases):
            script.append(f"""
echo "case {n}"
rm -f "$FLAGS"/*_said "$FLAGS/pushed_in"             # each case is a new runner: it has said nothing yet
[ {c.get('had', 0)} = 0 ] || echo open-window > "$FLAGS/pushed_in"
( CFG_PUSH_CHECK=({'the-check' if c.get('check') else ''}) PUSH_SAID="" BOXBUSY={c.get('box_busy', 0)} OPEN={c.get('open', 1)}
  BOXN=0 WN=0 FETCH={c['fetch']} MAIN={c['main']} AHEAD={c['ahead']} BOX1={c['box']} CLEAR={c['clear']}
  W1={c['window']} ANCESTOR={c['ancestor']} DOCS={c['docs']} COPY={c['copy']} COPY_OK={c['copy_ok']}
  SHADOW_FILE={self.root}/push{n}.trace BRANCH={c['branch']} STATUS={c['status']} DIRTY={c['dirty']} RC={c['rc']} W2={c['window2']}
  BOX2={c['box2']} PUSHED={c['pushed']} STORY={c.get('story', 0)} ONMAIN={c.get('on_main', 1)}
  maybe_push; say "rc $?" )""")
        theirs = bash("\n".join(script), self.root).split("case ")[1:]
        self.assertEqual(len(theirs), len(cases))
        for n, (c, text) in enumerate(zip(cases, theirs)):
            self.assertEqual(self.pushing(c), text.splitlines()[1:], f"case {n}: {c}")
            said = [x for x in text.splitlines()[1:] if x not in ("run_suite", "push_failed") and not x.startswith("rc ")]
            record = self.root / f"push{n}.trace"
            rows = sh.replay_runner(record.read_text().splitlines()) if record.exists() else []
            self.assertEqual([r.bash for r in rows], said, f"case {n}: {c}")
            self.assertEqual([r.mine for r in rows], said, f"case {n}: {c}")

    @staticmethod
    def pushing(c: dict) -> list[str]:
        facts = d.Push(fetched=bool(c["fetch"]), ahead=c["ahead"] if c["main"] else None,
                       box_clear=bool(c["box"]), story_done=bool(c["clear"]), window_open=bool(c["window"]),
                       origin_behind=bool(c["ancestor"]), docs_wait=bool(c["docs"]), copy_on=bool(c["copy"]),
                       branch=c["branch"], status_read=bool(c["status"]), dirty=bool(c["dirty"]),
                       story_suite=bool(c.get("story", 0)), box_busy=bool(c.get("box_busy", 0)),
                       check=bool(c.get("check", 0)), window_had=bool(c.get("had", 0)),
                       open_for_suite=bool(c.get("open", 1)))
        action, out = d.push(facts), []
        if action.name == "make_copy":
            action = d.push(facts._replace(copy_ok=bool(c["copy_ok"])))
        if action.name == "run_suite":
            out.append("run_suite")
            box2 = bool(c["box2"])
            action = d.after_suite(c["rc"], box2, bool(c["window2"]), bool(c.get("on_main", 1)),
                                   bool(c.get("check", 0)))
            # bash asks the box once after the suite, but not when a green run meets a closed window
        if action.name == "push":
            out.append("push")
            if not c["pushed"]:
                out.append("push_failed")
        if action.name == "hold":
            out.append(f"hold:{action.why}")
        if action.name == "retry_later":
            out.append(f"later:{action.why}")
        return out + [f"rc {6 if action.name == 'retry_later' else 0}"]

    def test_the_waiter(self):
        rng = random.Random(14)
        cases = []
        for _ in range(300):
            steps = [dict(ahead=rng.choices((2, 0), (9, 1))[0], main=int(rng.random() > 0.04),
                          box=int(rng.random() > 0.08), clear=int(rng.random() > 0.08),
                          window=int(rng.random() > 0.6), result=rng.choice((0, 6)),
                          takeover=int(rng.random() < 0.05)) for _ in range(12)]
            steps.append(dict(ahead=0, main=1, box=1, clear=1, window=0, result=0, takeover=0))
            cases.append(steps)
        cases.append([])                                   # no window for good: it gives up after 48 h
        checks = [int(rng.random() < 0.3) for _ in cases[:-1]] + [0]
        script = [r"""
set -u
CFG_HOLD_STORY=X REPO=.
say() { echo "$*"; }
log() { :; }; git() { :; }
box_gate() { [ "$box" = 1 ]; }
push_clear() { [ "$clear" = 1 ]; }
in_window() { [ "$window" = 1 ]; }
mark() { [ -f "$FLAGS/push_wait" ] && echo marked || echo unmarked; }
maybe_push() { say "push_now $(mark)"; return "$result"; }
push_now() { maybe_push; }
sleep() { TICK=$((TICK + 1)); if [ "$TICK" = 1 ]; then say "sleep $(mark)"; [ "$takeover" = 1 ] && command touch "$FLAGS/takeover"; fi
  [ "$TICK" = 30 ] && { TICK=0; I=$((I + 1)); load; }; return 0; }
load() { read -r ahead main box clear window result takeover <<<"${STEPS[$I]:-$LAST}"; }
ahead() { echo "$ahead"; [ "$main" = 1 ]; }
""", function("shadow"), function("push_wait")]
        for n, steps in enumerate(cases):
            rows = " ".join('"' + " ".join(str(s[k]) for k in
                            ("ahead", "main", "box", "clear", "window", "result", "takeover")) + '"'
                            for s in steps)
            script.append(f"""
echo "case {n}"
( FLAGS={self.root}/w{n}; mkdir -p "$FLAGS"; I=0 TICK=0; STEPS=({rows}); SHADOW_FILE={self.root}/w{n}/runner.trace; CFG_PUSH_CHECK=({'c' if checks[n] else ''})
  LAST="{0 if steps else 2} 1 1 1 0 0 0"; load; push_wait )""")
        theirs = bash("\n".join(script), self.root).split("case ")[1:]
        self.assertEqual(len(theirs), len(cases))
        for n, (steps, text) in enumerate(zip(cases, theirs)):
            mine, forever = [], dict(ahead=2, main=1, box=1, clear=1, window=0, result=0, takeover=0)
            for turn_no, s in enumerate(steps or [forever] * 600, 1):
                action = d.waiter(ahead=s["ahead"] if s["main"] else None, box_clear=bool(s["box"]),
                                  story_done=bool(s["clear"]), window_open=bool(s["window"]), round_no=turn_no,
                                  check=bool(checks[n]))
                if action.name == "push_now":
                    mine.append("push_now unmarked")
                    action = d.waiter_after_push("retry_later" if s["result"] == 6 else "hold")
                if action.name == "end":
                    break
                mine.append("sleep marked")
                if d.asleep(bool(s["takeover"])).name == "end":
                    break
            self.assertEqual(mine, text.splitlines()[1:], f"case {n}: {steps}")
            record = self.root / f"w{n}/runner.trace"
            rows = sh.replay_runner(record.read_text().splitlines()) if record.exists() else []
            self.assertEqual([r.mine for r in rows], [r.bash for r in rows], f"case {n}: {steps}")
            self.assertEqual(sum(r.kind == "waiter" and r.bash == "push_now" for r in rows),
                             sum(x.startswith("push_now") for x in text.splitlines()), f"case {n}: {steps}")
        self.assertEqual(len(theirs[-1].splitlines()) - 1, d.WAITER_ROUNDS)

    def test_the_window_and_the_documents_that_wait(self):
        rng = random.Random(15)
        shapes = [((1,), 10, 380, ((1, 180, 240),))]
        shapes += [(tuple(rng.sample(range(1, 29), rng.randint(0, 2))), *sorted(rng.sample(range(0, 1440), 2)),
                    tuple((rng.randint(1, 7), *sorted(rng.sample(range(0, 1440), 2)))
                          for _ in range(rng.randint(0, 2)))) for _ in range(20)]
        script = [r"""
set -u
CFG_ERR="" CFG_ZONE=UTC
date() { case "$*" in +%u) echo "$DU" ;; +%d) printf '%02d\n' "$DD" ;; +%H) printf '%02d\n' $((DM / 60)) ;;
  +%M) printf '%02d\n' $((DM % 60)) ;; +%s) echo "$NOW" ;; esac; }
""", function("in_window"), function("docs_wait"),
                  'docs_only() { [ "$ONLY" = 1 ]; }\ngit() { [ -z "$OLD" ] || echo "$OLD"; }\nREPO=.\n',
                  re.search(r"^DOCS_STALE=.*$", RUNNER, re.M).group(0)]
        points = []
        for never, opens, closes, blackout in shapes:
            script.append(f"CFG_PUSH_FROM={opens} CFG_PUSH_TO={closes} CFG_PUSH_NEVER_DOM='{' '.join(map(str, never))}' "
                          f"CFG_PUSH_BLACKOUT='{' '.join(f'{w}:{a}:{b}' for w, a, b in blackout)}'")
            edges = [opens - 1, opens, closes - 1, closes] + [e for _, a, b in blackout for e in (a - 1, a, b - 1, b)]
            for _ in range(40):
                weekday = rng.choice([1, 4] + [w for w, _, _ in blackout])
                day = rng.choice([26, 9, *never])
                minute = min(1439, max(0, rng.choice(edges + [rng.randrange(1440)])))
                points.append(("window", (weekday, day, minute, never, opens, closes, blackout)))
                script.append(f"DU={weekday} DD={day} DM={minute}; in_window && echo 1 || echo 0")
        for _ in range(200):
            minute, late = rng.choice((0, 284, 285, 286, 524, 525, 600)), rng.choice((0, 285))
            check = int(rng.random() < 0.5)
            only, age = rng.random() < 0.7, rng.choice((None, 0, 71999, 72000, 90000))
            points.append(("docs", (minute, late, only, age, bool(check))))
            script.append(f"CFG_PUSH_CHECK=({'c' if check else ''}) DM={minute} CFG_DOCS_LATE={late} ONLY={int(only)} NOW={T0} "
                          f"OLD={'' if age is None else T0 - age}; docs_wait x && echo 1 || echo 0")
        theirs = bash("\n".join(script), self.root).split()
        self.assertEqual(len(theirs), len(points))
        for (which, args), answer in zip(points, theirs):
            if which == "window":
                mine = d.window(args[0], args[1], args[2], never_days=args[3], opens=args[4],
                                closes=args[5], blackout=args[6])
            else:
                mine = d.docs_wait(*args)
            self.assertEqual(int(mine), int(answer), (which, args))
        self.assertEqual({a for a in theirs}, {"0", "1"})


if __name__ == "__main__":
    unittest.main()
