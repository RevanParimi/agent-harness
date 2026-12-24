"""HARNESS-11: what the runner does next. Facts in, one action out.

autopilot.sh still decides. This is wired in only as a shadow (HARNESS-12): shadow.py gives it what the
runner recorded and writes both answers side by side; nothing acts on an answer from here. No tmux, git,
clock or files here: the caller reads the facts, and carries the action out. Each function stands for
one place in autopilot.sh, which it copies, also where that is judged wrong (the story's receipt
lists those); tests/test_decide.py runs both side by side.

Where a place in the runner remembers something from turn to turn, the memory goes in and a new one
comes back. Where it has to do something before it knows the rest (end a stale wait loop, make the
push copy), that is the action, and it is asked again with what came of it. What a caller has to do
with an action, and what it may read again, is said at each function: the answer is the runner's only
with that.

Not covered, so still the runner's alone: which P0 is next and its 3 tries (p0_next), the model and
effort of a phase (pick_model, effort_for), how the push copy is made, the arguments of `start`, the
runner's own refusal of a bad settings file (_run), marking a phase a box event cut off
(box_events.py), and that a push from the clean copy runs beside the next phase, under a lock of its own
(HARNESS-31: push_now, push_beside, push_finish).
"""
from __future__ import annotations

from typing import NamedTuple

FINAL = ("DONE", "NOTHING_LEFT", "BLOCKED", "NEEDS_OPUS")   # a phase's last word
RETRY_S = {"usage limit": 30 * 60, "API error": 5 * 60}
IDLE_MIN = 15
MAX_NUDGES = 3
STUCK_ALERT_MIN = 60
WAIT_MAX_MIN = 360
PROMPT_ALERT_MIN = 5
RESCUE_AGAIN_S = 300
DOCS_STALE_S = 20 * 3600
WAITER_ROUNDS = 576              # of the end-of-run wait, 5 min each: 48 h


class Action(NamedTuple):
    name: str
    why: str = ""


WAIT = Action("wait")


# --- while a phase runs (run_phase) -----------------------------------------------------------

class Turn(NamedTuple):
    """What one look at a running phase finds. Times are seconds since 1970."""
    now: int
    status: str = ""                 # the status file, without its spaces
    box_clear: bool = True
    auth: str = ""                   # the login flag's words
    limit: bool = False              # the usage-limit flag
    retry: bool = False              # the API-error flag
    exited: bool = False             # Claude's session has ended
    stopped_at: int | None = None    # when the last turn ended
    worked_lately: bool = False      # it has worked since then
    pane: bool = True                # the phase's terminal can be found
    freed: bool | None = None        # None: rescue not tried this turn
    waits: bool = False              # a background shell waits on live work outside the terminal
    busy: bool = False               # a background shell still runs real work
    wait_grace_s: int = 300
    waits_at_alert: bool | None = None   # `waits`, looked at again as the alert is worded; None: as `waits`


class Memory(NamedTuple):
    held: bool = False               # a box event holds the phase; "seen" lifts it at once
    held_idle: int | None = None     # the turn end not reminded because of the hold
    waiting: bool = False            # it asked for the owner
    nudges: int = 0
    idle_for: int | None = None      # the turn end already acted on
    rescued_at: int = 0
    waited_at: int = 0
    waited_for: int | None = None
    busy_at: int = 0
    busy_for: int | None = None
    stuck_for: int | None = None
    prompt_since: int | None = None
    prompt_alerted: bool = False


def prompt(memory: Memory, on_screen: bool, now: int) -> tuple[Action, Memory]:
    """A permission question on the screen ends no turn, so it has its own look, before `turn`."""
    if not on_screen:
        return WAIT, memory._replace(prompt_since=None, prompt_alerted=False)
    since = now if memory.prompt_since is None else memory.prompt_since
    memory = memory._replace(prompt_since=since)
    if not memory.prompt_alerted and now - since >= PROMPT_ALERT_MIN * 60:
        return Action("alert_prompt"), memory._replace(prompt_alerted=True)
    return WAIT, memory


def look(memory: Memory, box_clear: bool) -> Memory:
    """The box as it is now. When a hold lifts, a turn skipped under it is looked at again."""
    if not box_clear:
        return memory._replace(held=True)
    if not memory.held:
        return memory
    if memory.idle_for == memory.held_idle:
        memory = memory._replace(idle_for=None)
    return memory._replace(held=False, held_idle=None)


def turn(memory: Memory, f: Turn) -> tuple[Action, Memory]:
    """close, stop_auth, retry_wait, interrupt, no_status, rescue, remind, alert_stuck or wait.

    A flag and the time of the last turn end stay until the caller removes them, and the runner:
    - retry_wait: removes the one flag named by `why` (usage limit: limit; API error: retry) before
      it waits RETRY_S[why], then asks after_retry_wait. A second flag is left, and counts next turn;
    - interrupt: removes that flag too, reads the status again and asks confirm_interrupt;
    - at the start of a phase removes all three flags.
    The runner looks at the box again before it acts on any answer but close, stop_auth and wait
    "rescued": if it has turned since, ask again, with look(the memory first given, the first answer) and box_clear=False.
    The turn in which memory.waiting first becomes true is the one the runner logs "waits for you"."""
    memory = look(memory, f.box_clear)
    if f.status in FINAL:
        return Action("close", f.status), memory
    if f.status == "NEEDS_OWNER":
        memory = memory._replace(waiting=True)
    if f.auth:
        return Action("stop_auth", f.auth), memory
    if f.limit or f.retry:
        why = "usage limit" if f.limit else "API error"
        return Action("interrupt" if memory.held else "retry_wait", why), memory
    if f.exited:
        if memory.held:
            return Action("interrupt", "Claude exited without a status"), memory
        return Action("no_status"), memory
    return _idle(memory, f)


def _idle(memory: Memory, f: Turn) -> tuple[Action, Memory]:
    """A turn that ended without a status."""
    at = f.stopped_at
    minutes = -1 if at is None else (f.now - at) // 60
    if memory.waiting or minutes < IDLE_MIN or f.worked_lately:
        return WAIT, memory
    if f.pane and not memory.held and (at != memory.idle_for or f.now - memory.rescued_at >= RESCUE_AGAIN_S):
        if f.freed is None:
            return Action("rescue"), memory
        memory = memory._replace(rescued_at=f.now)
        if f.freed:
            return Action("wait", "rescued"), memory._replace(idle_for=at)
    holds = False
    if minutes < WAIT_MAX_MIN:
        if f.pane and f.waits:
            holds, memory = True, memory._replace(waited_at=f.now)
        else:
            holds = f.now - memory.waited_at < f.wait_grace_s
    if holds:
        if memory.waited_for != at:
            return Action("wait", "waits outside"), memory._replace(waited_for=at)
        return WAIT, memory
    if at != memory.idle_for:
        memory = memory._replace(idle_for=at)
        if memory.held:
            return Action("wait", "held, not reminded"), memory._replace(held_idle=at)
        if memory.nudges < MAX_NUDGES:
            return Action("remind"), memory._replace(nudges=memory.nudges + 1)
        return Action("wait", "reminders used"), memory
    if minutes >= STUCK_ALERT_MIN and memory.stuck_for != at and not memory.held:
        if f.pane and f.busy:
            first = memory.busy_for != at
            return Action("wait", "busy" if first else ""), memory._replace(busy_at=f.now, busy_for=at)
        if f.now - memory.busy_at >= f.wait_grace_s:
            waits = f.waits if f.waits_at_alert is None else f.waits_at_alert
            what = "still waiting on work outside it" if f.pane and waits else "nothing running"
            return Action("alert_stuck", what), memory._replace(stuck_for=at)
    return WAIT, memory


def confirm_interrupt(status: str, why: str) -> Action:
    """Just before a held phase is marked INTERRUPTED: one that has given its last word is left (wait)."""
    return WAIT if status in FINAL else Action("interrupt", why)


def after_retry_wait(memory: Memory, why: str, status: str, box_clear: bool) -> tuple[Action, Memory]:
    """type_continue, interrupt, or wait (held, but the phase finished meanwhile). `status` and
    `box_clear` are read after the wait. On type_continue the caller removes the time of the last turn
    end before it types."""
    memory = look(memory, box_clear)
    if not memory.held:
        return Action("type_continue"), memory
    return confirm_interrupt(status, why), memory


def closed(word: str, box_clear: bool) -> Action:
    """How a phase that gave its last word ended: done, needs_strong, stop or held. `box_clear` is
    read after its session is closed, which can be minutes after the turn that saw the word."""
    if not box_clear:
        return Action("held")
    return Action({"DONE": "done", "NEEDS_OPUS": "needs_strong"}.get(word, "stop"))


# --- between phases, at the end, and at start (the runner's loop and `start`) -----------------

def between(stop: bool, n: int, most: int, kind: str, p0_left: bool) -> Action:
    """go_on or end, asked once before each phase. Then, in this order: gate (the box), the push,
    gate again, and the phase starts. Stop, count and P0 are not looked at again after the push.
    On "stop requested" the caller removes the stop flag."""
    if stop:
        return Action("end", "stop requested")
    if n >= most:
        return Action("end", "max phases")
    if kind == "p0" and not p0_left:
        return Action("end", "no P0 left")
    return Action("go_on")


def gate(box_clear: bool) -> Action:
    """go_on or end_held."""
    return Action("go_on" if box_clear else "end_held")


def after_phase(outcome: str, box_clear: bool, on_strong_retry: bool, fails: int,
                kind: str) -> tuple[Action, int]:
    """(restart_strong, next_phase, end or end_held; phases in a row without a status).
    `outcome`: done, stop, needs_strong, held or no_status."""
    if outcome == "needs_strong":
        if on_strong_retry:
            return Action("end", "asked for the strong model while on it"), fails
        return Action("restart_strong" if box_clear else "end_held"), fails
    if outcome == "held":
        return Action("end_held"), fails
    if outcome == "stop":
        return Action("end", "the phase stopped the runner"), fails
    if outcome == "no_status":
        if fails + 1 >= 2:
            return Action("end", "two phases without a status"), fails + 1
        return Action("next_phase"), fails + 1
    return Action("next_phase", "work P0" if kind == "triage" else ""), 0


def at_end(held_end: bool, box_clear: bool) -> Action:
    """push_wait or end_held."""
    return Action("push_wait" if not held_end and box_clear else "end_held")


def after_push_wait(takeover: bool) -> Action:
    """take_over (a `start` came while the runner only waited: it becomes that run) or end. On
    take_over the caller removes the takeover and waiting marks."""
    return Action("take_over" if takeover else "end")


def start(running: bool, push_waiting: bool, box_clear: bool, config_ok: bool, logged_in: bool,
          budget_ok: bool = True) -> Action:
    """already_running, refuse, takeover or start. `push_waiting`: the runner's waiting mark (see
    waiter). On takeover and start the caller first removes the stop flag, so that an old one does not
    end the new run. On takeover it then asks the waiting runner, looks for 30 rounds of 2 s, or until
    that runner has ended, and asks takeover_result."""
    if running and not push_waiting:
        return Action("already_running")
    for ok, why in ((box_clear, "box"), (config_ok, "config"), (logged_in, "login"), (budget_ok, "budget")):
        if not ok:
            return Action("refuse", why)
    return Action("takeover" if running else "start")


def takeover_result(picked_up: bool, running: bool) -> Action:
    """taken_over, already_running (it began a push just now) or start (it ended meanwhile). Where
    the takeover flag was not picked up, the caller removes it first, or the old runner would still
    become the new run after its push."""
    if picked_up:
        return Action("taken_over")
    return Action("already_running" if running else "start")


# --- the push ---------------------------------------------------------------------------------

def window(weekday: int, day: int, minute: int, never_days: tuple[int, ...], opens: int, closes: int,
           blackout: tuple[tuple[int, int, int], ...]) -> bool:
    """Is a push allowed now? weekday 1 is Monday, minute is after midnight, both in the product's zone."""
    if day in never_days or not opens <= minute < closes:
        return False
    return not any(weekday == d and a <= minute < b for d, a, b in blackout)


def docs_wait(minute: int, alone_from: int, only_docs: bool, oldest_age_s: int | None,
              check: bool = False) -> bool:
    """Do commits that hold only documents still wait for the next code push (HARNESS-30)? With the
    product's own push check there are windows all day, so "alone from" ends again 4 h later (HARNESS-34)."""
    early = minute < alone_from or (check and minute >= alone_from + 240)
    return early and only_docs and oldest_age_s is not None and oldest_age_s < DOCS_STALE_S


class Push(NamedTuple):
    """What maybe_push looks at, in its order."""
    fetched: bool
    ahead: int | None                # commits on main that wait; None: main cannot be read
    box_clear: bool
    story_done: bool                 # the hold story
    window_open: bool
    origin_behind: bool              # origin/main is part of main
    docs_wait: bool
    copy_on: bool
    story_suite: bool = False        # a story's suite runs in its clean copy (HARNESS-31)
    copy_ok: bool | None = None      # None: the clean copy is not made yet
    branch: str = "main"             # these three: the checkout, when the copy is off
    status_read: bool = True
    dirty: bool = False
    box_busy: bool = False           # a guarded run holds the box (HARNESS-34)
    check: bool = False              # the product has its own push check (push.check, HARNESS-34), and then:
    window_had: bool = False         # this window has had its one push
    open_for_suite: bool = True      # open for the suite's minutes, asked in what goes out


def push(f: Push) -> Action:
    """none, hold, retry_later, make_copy or run_suite. With a check `window_open` is not looked at, and
    what may pass by itself (the fetch, the copy, the window) is retry_later, so the waiter asks again."""
    passing = "retry_later" if f.check else "hold"
    if not f.fetched:
        return Action(passing, "fetch failed")
    if f.ahead is None:
        return Action("hold", "main unreadable")
    if f.ahead <= 0:
        return Action("none")
    for ok, why in ((f.box_clear, "box"), (f.story_done, "held story"), (f.check or f.window_open, "window"),
                    (f.origin_behind, "origin moved")):
        if not ok:
            return Action("hold", why)
    if f.docs_wait:
        return Action("retry_later", "documents only")
    if f.story_suite:                # it holds the box, and the proof before the push's suite is heavy too
        return Action("retry_later", "story suite")
    if f.box_busy:
        return Action("retry_later", "box busy")
    if f.copy_on:
        if f.copy_ok is None:
            return Action("make_copy")
        if not f.copy_ok:
            return Action(passing, "copy")
    elif f.branch != "main":
        return Action("hold", "not on main")
    elif not f.status_read:
        return Action("hold", "status unreadable")
    elif f.dirty:
        return Action("hold", "unfinished files")
    if f.check:
        if f.window_had:
            return Action("retry_later", "window had its push")
        if not f.open_for_suite:
            return Action("retry_later", "window")
    return Action("run_suite")


def after_suite(rc: int, box_clear: bool, window_open: bool, on_main: bool = True,
                check: bool = False) -> Action:
    """push, hold or retry_later."""
    if rc != 0:
        if not box_clear:
            return Action("hold", "box")
        if rc == 6:                  # another guarded run held the box: nothing ran
            return Action("retry_later", "another run")
        return Action("hold", {9: "settings", 8: "secret scan"}.get(rc, "suite failed"))
    if not window_open:
        return Action("retry_later" if check else "hold", "window closed during the suite")
    if not box_clear:
        return Action("hold", "box")
    return Action("push") if on_main else Action("hold", "main rewritten")


def waiter(ahead: int | None, box_clear: bool, story_done: bool, window_open: bool,
           round_no: int, check: bool = False) -> Action:
    """One round of push_wait, at the end of a run: end, push_now or sleep. On push_now the caller
    pushes and asks waiter_after_push; after each sleep, asleep, and then the next round (from 1).
    While it sleeps, and only then, the caller keeps the waiting mark that `start` reads. With a push
    check the push asks it itself, in what goes out, so every round tries (HARNESS-34)."""
    if round_no > WAITER_ROUNDS or ahead is None or ahead <= 0 or not box_clear or not story_done:
        return Action("end")
    return Action("push_now" if window_open or check else "sleep")


def waiter_after_push(result: str) -> Action:
    """The waiter goes on only when the push said "later"; after anything else it ends."""
    return Action("sleep" if result == "retry_later" else "end")


def asleep(takeover: bool) -> Action:
    """While the waiter sleeps, every 10 s: end when a `start` takes it over, else sleep on."""
    return Action("end" if takeover else "sleep")
