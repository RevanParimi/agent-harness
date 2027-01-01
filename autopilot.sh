#!/usr/bin/env bash
# StockAgent autopilot: AGENTS.md "continue", one phase per fresh Claude session, in tmux.
# Each phase is a Remote Control session, so it shows in the Claude app and can push to the phone.
#
#   autopilot.sh start [N] [a|b]  start in tmux session "autopilot", at most N phases (default 6),
#                            on account a (claude) or b (claude-b); default: the account of the caller
#   autopilot.sh start triage [N] [a|b]  work the production triage's list only, then any P0 it files
#                            (the evening scheduler passes N=1: it files, the owner starts the fixes)
#   autopilot.sh stop        let the current phase finish, then stop
#   autopilot.sh stop now    stop at once (the running conversation is kept and can be resumed)
#   autopilot.sh status      what is running, waiting or finished; every Claude session at work on the box,
#                            however it was started (sessions.py); the box's events and memory;
#                            each last phase's model calls and tokens
#   autopilot.sh login a|b   renew that account's Claude sign-in: made beside, put in place only if it is the
#                            same account (login.py); the link approves whoever is signed in to the browser
#   autopilot.sh test [a|b]  one cheap session that sends a test push to the phone
#   autopilot.sh check       has the box restarted or run short of memory? (exit 0: nothing new)
#   autopilot.sh seen        the owner has seen those events: the autopilot may start again
#   autopilot.sh health      yesterday's box health line into SESSION_LOG.md, once a day
#   autopilot.sh triage      what the production triage found; reads only if the evening run was missed
#   autopilot.sh evening [on|off]  the daily scheduler (18:30 IST): start it if missing, and say its state
#   autopilot.sh tidy [--look]  what is new since the clean-up review (CLEAN-008): moves and deletes nothing;
#                            --look writes nothing. The evening scheduler runs it on the month's first Sunday
#   autopilot.sh proof [RANGE]  does each fix have a test that fails without it? (exit 7: no)
#   autopilot.sh secretscan install|on|off|status|history  the secret scan (HARNESS-15): hooks in both repositories;
#                            on, off and install are the owner's, a phase cannot run them
#   autopilot.sh pushcopy [on|off]  main is pushed from the runner's own clean copy (on, the default) or, as
#                            before HARNESS-16, from the checkout itself (off); holds for the next push, no restart
#   autopilot.sh suite start COMMIT | result COMMIT | status | stop   a story's full suite on that commit, in a
#                            clean copy of its own, detached: the checkout stays free (story-suite.sh)
#   autopilot.sh pushing [wait|next]  is a push under way (its suite runs beside the phases); wait: until none
#                            is; next: exit 0 while a push waits for the box and goes first (HARNESS-38)
#   autopilot.sh push [off|on]  look now, and say when the waiting commits go out. They go by themselves (pusher.sh)
#                            in the next window, no runner needed; off holds them (the owner's), on lets them go
#   autopilot.sh guard       start the task guard if it is not running, and show its log
#   autopilot.sh page        start the phone's status page and the Tonight page if missing, and say where
set -u
AP=$(dirname "$(readlink -f "$0")")
# The product: the one path the runner needs before it can read anything. Everything else that is the
# product's own comes from the harness.toml committed on its main (HARNESS-10; config.py, below).
REPO=${AUTOPILOT_REPO:-/home/coder/project/StockAgent}      # these overrides are for tests
CLAUDE=${AUTOPILOT_CLAUDE:-/home/coder/.local/bin/claude}
SES=autopilot
PREPUSH=$AP/prepush-suite.sh   # the test run before a push; run afresh each time, so a story can change it
MAX_DEFAULT=6
LIMIT_RETRY_MIN=30   # while usage-limited, try again this often
# Owner, 5 Dec 2026 (TOKEN-2): past this context a phase is asked, once, to finish its step, write
# the next one into the records and end with DONE (context_budget.py, a PostToolUse hook); 0: never.
CONTEXT_BUDGET=${CONTEXT_BUDGET:-200000}   # tokens
# Lever A (TOKEN-3, owner 5 Dec 2026): a leaner start, without the connectors, the engineering
# plugin and the Artifact tool, which phases hardly use. off: as before; on: every phase lean; ab:
# the A/B, each story getting a side when its first phase starts (lean, full, by turns;
# lean-ab.tsv). Anything else counts as off. In on and ab a phase's side is written to
# runs/<id>.lean (on: lean, full: not); off writes nothing.
# Off since 7 Dec 2026, and TOKEN-3 closed on it: the replay (TOKEN-5) did not prove a lean start
# does the same work, and the owner's rule is to keep the full start then. Not to be set to on or
# ab without a new proof of that and the owner's word.
LEAN_START=${LEAN_START:-off}
LEAN_ARGS="--strict-mcp-config --disallowedTools Artifact ArtifactData ArtifactComments"
LEAN_PLUGIN=engineering@synced
IDLE_NUDGE_MIN=15    # a turn that ended this long ago without a status: free it (rescue.py) or remind it
# Owner, 9 Dec 2026 ("i want these fixed and monitoring to happen automatically"), after phase 3
# sat 2 h 45 min on two wait loops that matched themselves: each idle turn is looked at, not only
# the first; at most this many reminders a phase; an idle stretch this long with no real work
# running in its background shells -> one phone alert.
MAX_NUDGES=3
STUCK_ALERT_MIN=60
# HARNESS-19 (owner, 17 Dec 2026), after a "nothing running" alert while phase 9 waited on the bench:
# a phase waiting on live work outside its pane is neither reminded nor alerted, unless idle this
# long; after that work goes, it has WAIT_GRACE_S to wake by itself.
WAIT_MAX_MIN=360
WAIT_GRACE_S=${AUTOPILOT_WAIT_GRACE_S:-300}       # override: tests
case "$WAIT_GRACE_S" in ''|*[!0-9]*) WAIT_GRACE_S=300 ;; esac   # anything else would silence the alert
RESCUE=${AUTOPILOT_RESCUE:-$AP/rescue.py}
# Owner, 30 Nov 2026 ("fix both"), after phases sat 3 h (28 Nov) and 7.5 h (29-30 Nov) on a
# "read outside the working directories" prompt for their own memory notes:
MEMORY_DIR=/home/coder/.claude/projects/-home-coder-project-StockAgent/memory    # the real folder
MEMORY_LINK=/home/coder/.claude-b/projects/-home-coder-project-StockAgent/memory # account b's link to it
PROMPT_ALERT_MIN=5   # a permission question on a phase's screen this long ─► one phone alert
PROMPT_RE='Esc to cancel|Allow this [a-z ]+\?|Do you want to (proceed|make|create|allow|run)'  # any Claude dialog
HEALTH_LIMIT_S=${AUTOPILOT_HEALTH_LIMIT_S:-60}   # the daily health line is given up after this (override: tests)
GUARD=${AUTOPILOT_GUARD:-$AP/taskguard.py}        # the task guard (owner, 30 Nov 2026); absent in test copies
# The box may use 2 CPUs but shows 48: without this, numpy and friends start a thread per CPU
# (96 in one test process on 30 Nov). The suite before a push runs from here.
export OPENBLAS_NUM_THREADS=${OPENBLAS_NUM_THREADS:-2} OMP_NUM_THREADS=${OMP_NUM_THREADS:-2}
# The status page for the phone (TOKEN-1, 3 Dec 2026): looking costs no tokens. status_page.py;
# absent in test copies. code-server shows it, behind its own login, at /proxy/<port>/.
PAGE=${AUTOPILOT_PAGE:-$AP/status_page.py}
PAGE_PORT=${AUTOPILOT_PAGE_PORT:-8766}
# The Tonight page (HARNESS-UI-1): the last night, from the harness log. It starts as the status
# page does; absent in test copies. Port 8767 (the design mock-up's until 11 Dec 2026).
TONIGHT=${AUTOPILOT_TONIGHT:-$AP/ui/server.py}
TONIGHT_PORT=${AUTOPILOT_TONIGHT_PORT:-8767}
# Models (owner, 23-24 Nov 2026: Opus everywhere used the Pro weekly limit in 3 days; quality
# stays first, with an Opus check at xhigh on code Sonnet writes, see protocol.md) and effort by
# lane (owner, 3 Dec 2026, TOKEN-1; until then every phase ran at xhigh):
LIGHT_MODEL=sonnet   # light phases, records, pushes
MONEY_MODEL=opus     # decision-path phases and fresh reviews
LIGHT_EFFORT=high    # light phases
MONEY_EFFORT=xhigh   # the decision-path model's phases, and any fresh review
effort_for() {  # $1 model, $2 story. A story awaiting its fresh review keeps xhigh whatever its lane
  if [ "$1" = "$MONEY_MODEL" ] || [ "$(next_story status "${2:-}")" = review_required ]; then echo "$MONEY_EFFORT"
  else echo "$LIGHT_EFFORT"; fi
}
# Accounts (owner, 26 Nov 2026): a = ~/.claude (claude), b = ~/.claude-b (claude-b). The owner
# picks one per start; the runner never switches by itself.
ACCOUNT_B_DIR=${AUTOPILOT_ACCOUNT_B:-/home/coder/.claude-b}     # override: tests
ACCT=a
acct_env() { [ "$1" = b ] && echo "export CLAUDE_CONFIG_DIR=$ACCOUNT_B_DIR" || echo "unset CLAUDE_CONFIG_DIR"; }
caller_acct() { [ "${CLAUDE_CONFIG_DIR:-}" = "$ACCOUNT_B_DIR" ] && echo b || echo a; }
# The product's settings (HARNESS-10): paths, time zone, tracker, push window and hold story (the suite command
# is read by prepush-suite.sh from the commit it tests). Read once, when a command starts; a runner keeps them
# until the next start. CFG_ERR: the file is missing or bad. Then nothing starts and nothing is pushed, while
# stop, status, check and the pages still work on the harness's own folder.
CFG_ERR="" CFG_ZONE=UTC CFG_STATE_DIR=$AP CFG_WORKSPACE="" CFG_OWNER_LOG=/dev/null CFG_PUSH_COPY="" CFG_PUSH_LINKS=""
CFG_PYTHON="" CFG_TRACKER="" CFG_PUSH_CHECK=() CFG_PUSH_FROM=0 CFG_PUSH_TO=0 CFG_PUSH_NEVER_DOM="" CFG_PUSH_BLACKOUT="" CFG_DOCS_LATE=0 CFG_HOLD_STORY=""
if cfg=$(python3 -I "$AP/config.py" "$REPO" "$AP"); then eval "$cfg"
else CFG_ERR=${cfg:-"harness.toml was not read: config.py could not run"}; fi
# The push copy is the runner's own clean checkout of main's exact commit (HARNESS-16): the proof, the suite
# and the push run in it, so unfinished files or another branch in $REPO hold no push. Made new for each push.
OWNER_LOG=${AUTOPILOT_OWNER_LOG:-$CFG_OWNER_LOG}
PUSH_COPY=${AUTOPILOT_PUSH_COPY:-$CFG_PUSH_COPY}
# A story's suite has a copy of its own (HARNESS-31), so a push can make its copy anew whatever runs there.
STORY_COPY=$(dirname "$PUSH_COPY")/story/$(basename "$PUSH_COPY")
LOG=$CFG_STATE_DIR/autopilot.log
FLAGS=$CFG_STATE_DIR/flags
mkdir -p "$CFG_STATE_DIR/runs" "$FLAGS"

now()  { TZ="$CFG_ZONE" date '+%F %H:%M %Z'; }      # date, time and the zone's short name (IST)
log()  { echo "$(now)  $*" | tee -a "$LOG"; }
note() { printf '\n### %s · autopilot\n- %s\n' "$(now)" "$*" >> "$OWNER_LOG"; }
age_min() { [ -e "$1" ] && echo $(( ($(date +%s) - $(stat -c %Y "$1")) / 60 )) || echo -1; }
# HARNESS-12: decide.py runs beside the runner and only logs. shadow() records what was seen and done,
# shadow.py replays it; nothing here reads an answer. shadow/runner-<start>.trace, and a file of its own per phase.
SHADOW_FILE=""          # set by a runner (shadow_start): any other command records nothing
shadow() {  # one line of the record: builtins only, says nothing and never fails
  printf '%s\n' "$*" 2>/dev/null >>"${SHADOW_FILE:-/dev/null}"; return 0
}
shadow_now() { printf -v SHADOW_NOW '%(%s)T' -1; }      # the time, with no new process
shadow_marks() {  # $1 run id: what a turn's look finds beside the status, as words of the record in SHADOW_MARKS
  local f
  SHADOW_MARKS=""
  for f in auth limit retry; do [ ! -f "$FLAGS/$f" ] || SHADOW_MARKS+="$f=1 "; done
  [ ! -f "$CFG_STATE_DIR/runs/$1.exited" ] || SHADOW_MARKS+="exited=1 "
}
shadow_start() {  # this runner's own record, and the replay as it was when the runner started: a later
                  # edit of either file is not held against a runner that still runs the functions of before
  local code=$CFG_STATE_DIR/shadow/code
  mkdir -p "$code" 2>/dev/null
  rm -f "$code/shadow.py" "$code/decide.py" 2>/dev/null
  cp "$AP/shadow.py" "$AP/decide.py" "$code/" 2>/dev/null
  SHADOW_FILE=$CFG_STATE_DIR/shadow/runner-$(TZ="$CFG_ZONE" date +%m%d-%H%M%S).trace
  return 0
}
shadow_report() {  # the replay, in a session of its own: nothing it does or says reaches the runner
  local dir=$CFG_STATE_DIR/shadow
  [ -f "$dir/code/shadow.py" ] || return 0
  TZ="$CFG_ZONE" setsid timeout 120 python3 -I -B "$dir/code/shadow.py" "$dir" </dev/null >/dev/null 2>>"$dir/replay.err" &
  return 0
}
word() { cat "$CFG_STATE_DIR/runs/$1.status" 2>/dev/null | tr -d '[:space:]'; }   # $1 run id
finished() { case "$(word "$1")" in DONE|NOTHING_LEFT|BLOCKED|NEEDS_OPUS) return 0 ;; esac; return 1; }
mark_stopped() {  # $1 run id: ended on purpose, so no later box event calls it interrupted
  finished "$1" || [ "$(word "$1")" = INTERRUPTED ] || echo STOPPED > "$CFG_STATE_DIR/runs/$1.status"
}
send() { tmux send-keys -t "$SES:$1" -l "$2" 2>/dev/null; sleep 1; tmux send-keys -t "$SES:$1" Enter 2>/dev/null; }
prompt_on_screen() { tmux capture-pane -p -t "$SES:$1" 2>/dev/null | grep -qE "$PROMPT_RE"; }
alert_owner() {  # $1: under 200 characters. A small Haiku session sends one phone push, as `test` does
  local pre; [ "$ACCT" = b ] && pre="CLAUDE_CONFIG_DIR=$ACCOUNT_B_DIR " || pre="env -u CLAUDE_CONFIG_DIR "
  tmux kill-session -t apalert 2>/dev/null
  tmux new-session -d -s apalert -c "$REPO" "${pre}CLAUDE_CODE_DISABLE_NOTIFICATION_PRESENCE_CHECK=1 timeout 600 $CLAUDE --remote-control 'Autopilot alert' --model haiku --permission-mode auto 'Call PushNotification once with exactly this message, then reply FINISHED and do nothing else: $1'"
}

# May main be pushed now? (owner: outside a window only at their word; every push redeploys the app.)
# With push.check in harness.toml (HARNESS-34) the product says: its command, run in $CHECK_AT (else the
# repository) with the arguments given here, exit 0 open and anything else closed; PUSH_SAID keeps its line.
# Without it, the file's fixed window in the product's zone.
CHECK_LIMIT_S=${AUTOPILOT_CHECK_LIMIT_S:-300}   # StockAgent's --live asks the app up to 3 times, 60 s each
PUSH_SAID=""
in_window() {
  local d dom t x day from to rc=0
  PUSH_SAID=""
  [ -z "$CFG_ERR" ] || return 1
  if [ -n "${CFG_PUSH_CHECK:-}" ]; then
    PUSH_SAID=$(cd "${CHECK_AT:-$REPO}" && timeout "$CHECK_LIMIT_S" "${CFG_PUSH_CHECK[@]}" "$@" </dev/null 2>>"$LOG") || rc=$?
    PUSH_SAID=$(tail -n 1 <<<"$PUSH_SAID")
    [ "$rc" = 0 ]; return
  fi
  d=$(TZ="$CFG_ZONE" date +%u); dom=$((10#$(TZ="$CFG_ZONE" date +%d)))
  t=$((10#$(TZ="$CFG_ZONE" date +%H) * 60 + 10#$(TZ="$CFG_ZONE" date +%M)))
  for x in $CFG_PUSH_NEVER_DOM; do [ "$dom" = "$x" ] && return 1; done
  (( t >= CFG_PUSH_FROM && t < CFG_PUSH_TO )) || return 1
  for x in $CFG_PUSH_BLACKOUT; do          # weekday (1: Monday):from:to, minutes after midnight
    IFS=: read -r day from to <<<"$x"
    [ "$d" = "$day" ] && (( t >= from && t < to )) && return 1
  done
  return 0
}
# The box's events (OPS-004; box_events.py reads ~/devbox/events.log and never writes it). A
# restart, an out-of-memory kill or a memory anomaly the owner has not seen holds everything: no
# next phase, nothing typed into a phase, no push. Anything but a clean answer holds too.
box_check() {  # $1: check (default) or seen. Sets BOX_MSG; exit 0 only when nothing holds
  local down=()
  tmux has-session -t "$SES" 2>/dev/null || down=(--runner-down)
  BOX_MSG=$(python3 -I "$AP/box_events.py" "${1:-check}" ${down[@]+"${down[@]}"} 2>&1)
}
box_gate() {  # $1: what would happen next. False, and logged, while the events hold it
  box_check && return 0
  log "$1 held: $(head -n 1 <<<"$BOX_MSG")"; return 1
}
# The daily health line (OPS-005; box_health.py): yesterday's box figures into the owner's log,
# at the first start of a day. A report: it never holds, starts or ends anything.
health_line() {
  local out
  out=$(timeout "$HEALTH_LIMIT_S" python3 -I "$AP/box_health.py" 2>&1) ||
    log "box health line not written (exit $?): $(tail -n 1 <<<"$out")"
  triage_daily
}
# The production triage (owner, 8 Dec 2026; prod_triage.py): ops alerts sent and ERROR rows,
# read-only; new causes go to triage-for-handoff.md for a phase to work. Since 10 Dec 2026 the
# evening scheduler reads once a day; here it reads only when that run was missed (no read for 30 h).
TRIAGE_LIMIT_S=${AUTOPILOT_TRIAGE_LIMIT_S:-200}
triage_daily() {
  [ -f "$AP/prod_triage.py" ] || return 0      # absent in test copies
  local out
  out=$(timeout "$TRIAGE_LIMIT_S" python3 -I "$AP/prod_triage.py" 2>&1)
  case "$out" in "triage: last run"*) ;; *) log "$(tail -n 1 <<<"$out")" ;; esac
}
# The task guard ends a runaway command before the box's 1,000 tasks are used up, and logs why.
guard_running() { tmux has-session -t '=taskguard' 2>/dev/null; }
ensure_guard() {
  [ -f "$GUARD" ] || return 0
  guard_running && return 0
  if tmux new-session -d -s taskguard "python3 -I '$GUARD'" 2>/dev/null; then log "task guard started"
  else log "task guard could not be started"; fi
}
page_running() { tmux has-session -t '=statuspage' 2>/dev/null; }
# HARNESS-15: both repositories take their commit and push hooks from the harness folder (the secret
# scan, scan_secrets.py). Idempotent; the runner does it before each phase, a phase cannot (pretool_bash.py).
secret_hooks() {
  [ -f "$AP/scan_secrets.py" ] && [ -d "$AP/githooks" ] || return 0
  local r
  for r in "$REPO" "$AP"; do
    [ "$(git -C "$r" config --get core.hooksPath 2>/dev/null)" = "$AP/githooks" ] \
      || git -C "$r" config core.hooksPath "$AP/githooks" 2>/dev/null \
      || log "secret hooks: could not set core.hooksPath for $r (the commit and push hooks are NOT installed there)"
  done
}
# The evening triage (owner, 10 Dec 2026; evening.py): the one daily scheduler. absent in test copies.
EVENING=${AUTOPILOT_EVENING:-$AP/evening.py}
evening_running() { tmux has-session -t '=evening' 2>/dev/null; }
ensure_evening() {
  [ -f "$EVENING" ] || return 0
  [ -f "$FLAGS/evening_off" ] && return 0
  evening_running && return 0
  if tmux new-session -d -s evening "python3 -I '$EVENING'" 2>/dev/null; then log "evening triage scheduler started"
  else log "evening triage scheduler could not be started"; fi
}
pusher_running() { (unset TMUX TMUX_PANE; tmux has-session -t '=pusher' 2>/dev/null); }
ensure_pusher() {
  [ -f "$AP/pusher.sh" ] && [ -z "$CFG_ERR" ] || return 0      # a copy in another worktree must not take the one name
  pusher_running && return 0
  if (unset TMUX TMUX_PANE; tmux new-session -d -s pusher "exec bash '$AP/pusher.sh'" 2>/dev/null); then log "push runner started"
  else log "push runner could not be started"; fi
}
ensure_page() {
  [ -f "$PAGE" ] || return 0
  page_running && return 0
  if tmux new-session -d -s statuspage "python3 -I '$PAGE' --port $PAGE_PORT --autopilot '$AP/autopilot.sh'" &&
     sleep 1 && page_running; then      # a page that cannot use its port ends at once
    log "status page started on port $PAGE_PORT"
  else log "status page could not be started (is port $PAGE_PORT taken?)"; fi
}
tonight_running() { tmux has-session -t '=tonight-ui' 2>/dev/null; }
ensure_tonight() {
  [ -f "$TONIGHT" ] || return 0
  tonight_running && return 0
  mkdir -p "$CFG_STATE_DIR/logs"
  if tmux new-session -d -s tonight-ui "exec python3 -I '$TONIGHT' --port $TONIGHT_PORT >> '$CFG_STATE_DIR/logs/tonight-ui.log' 2>&1" &&
     sleep 1 && tonight_running; then
    log "Tonight page started on port $TONIGHT_PORT"
  else log "Tonight page could not be started (is port $TONIGHT_PORT taken?)"; fi
}
page_url() {  # $1 port: code-server's own address for a local port, when this shell knows it
  local u=${VSCODE_PROXY_URI:-} port=${1:-$PAGE_PORT}
  if [ -n "$u" ]; then echo "${u//'{{port}}'/$port}"; else echo "<code-server address>/proxy/$port/"; fi
}
ahead() { git -C "$REPO" rev-list --count origin/main..main 2>/dev/null || { echo 0; return 1; }; }
push_clear() {  # $1: a commit. True with no hold story, else only if STATE.json in it says it is done; unreadable holds
  [ -n "$CFG_HOLD_STORY" ] || return 0
  git -C "$REPO" show "$1:$CFG_TRACKER" 2>/dev/null | python3 -I -c '
import json, sys
tasks = json.load(sys.stdin)["tasks"]
sys.exit(0 if any(t["id"] == sys.argv[1] and t["status"] == "done" for t in tasks) else 1)
' "$CFG_HOLD_STORY" 2>/dev/null
}
copy_on() { [ ! -e "$FLAGS/push_copy_off" ]; }
push_copy() {  # $1 commit, $2 folder (the push's own, else): make it a clean checkout of exactly $1; else fail, with the reason on stdout
  local said d tools PUSH_COPY=${2:-$PUSH_COPY}
  # Never a folder with a repository of its own, nor one that holds $REPO: what is there gets replaced.
  case "$(readlink -f "$REPO")/" in "$(readlink -m "$PUSH_COPY")"/*) echo "$PUSH_COPY holds the repository itself"; return 1 ;; esac
  [ ! -d "$PUSH_COPY/.git" ] || { echo "$PUSH_COPY is a repository of its own"; return 1; }
  [ -L "$PUSH_COPY" ] ||                                   # git would follow a link, to somebody's worktree
    git -C "$REPO" worktree remove --force --force "$PUSH_COPY" >/dev/null 2>&1
  if [ -e "$PUSH_COPY" ] || [ -L "$PUSH_COPY" ]; then      # no worktree of ours, or a removal cut off halfway
    d="$PUSH_COPY.aside-$(date +%s)"; mv "$PUSH_COPY" "$d" 2>/dev/null || { echo "$PUSH_COPY is in the way and could not be moved"; return 1; }
  fi
  said=$(git -C "$REPO" worktree add --force --force -q --detach "$PUSH_COPY" "$1" 2>&1) ||
    { echo "git worktree add: $(tail -n 1 <<<"$said" | cut -c1-200)"; return 1; }
  # What git ignores but the tests need comes from the checkout: push_links, and the node_modules beside each
  # package.json of the commit (the checkout's own .gitignore may be unfinished, so it is not asked). A missing
  # node_modules only skips the browser tests, and the suite would still pass, so a link that fails is a failure here.
  tools=$(git -C "$PUSH_COPY" ls-files -- ':(glob)**/package.json' 2>/dev/null) || { echo "$PUSH_COPY could not be listed"; return 1; }
  while IFS= read -r d; do
    [ -n "$d" ] && [ -d "$REPO/$d" ] || continue                   # not installed in the checkout either
    ln -s "$REPO/$d" "$PUSH_COPY/$d" 2>/dev/null || { echo "$d could not be linked"; return 1; }
  done < <(printf '%s\n' "$CFG_PUSH_LINKS"; sed -n 's#package\.json$#node_modules#p' <<<"$tools")
  [ "$(git -C "$PUSH_COPY" rev-parse HEAD 2>/dev/null)" = "$1" ] && git -C "$PUSH_COPY" diff --quiet HEAD 2>/dev/null ||
    { echo "$PUSH_COPY is not a clean checkout of ${1:0:7}"; return 1; }
}
left_behind() {  # one line: what the checkout holds that a push of main does not carry. It takes no lock there:
                 # the status page asks while a phase works, and a held index.lock would fail the phase's commit
  local b n files out=""
  b=$(git -C "$REPO" rev-parse --abbrev-ref HEAD 2>/dev/null) && files=$(git -C "$REPO" --no-optional-locks -c core.quotePath=false status --porcelain 2>/dev/null) ||
    { echo "unknown (the checkout could not be read)"; return 0; }
  if [ "$b" != main ]; then
    out="branch $b ($(git -C "$REPO" rev-list --count main..HEAD 2>/dev/null || echo '?') commit(s) not on main)"
  fi
  if [ -n "$files" ]; then
    n=$(wc -l <<<"$files"); files=$(head -n 5 <<<"$files" | cut -c4- | paste -sd, | sed 's/,/, /g')
    [ "$n" -le 5 ] || files="$files and $((n - 5)) more"
    out="${out:+$out; }$n unfinished file(s): $files"
  fi
  echo "${out:-nothing}"
}
# HARNESS-31: is a story's suite running in its clean copy? The run holds that lock for its whole life.
story_busy() { [ -e "$CFG_STATE_DIR/runs/suite/lock" ] && ! flock -n -s "$CFG_STATE_DIR/runs/suite/lock" true 2>/dev/null; }
story_note() {  # for a phase that starts beside one
  story_busy || return 0
  printf '\n# A story suite is running\n\n%s. Until it ends: no test, proof, packet, browser, screenshots, bench or second suite on this box, and install no package in the checkout. Light work only (protocol: a story'"'"'s suite runs in a clean copy).\n' "$("$AP/story-suite.sh" status)"
}
# HARNESS-31, part 2 (owner, 24 Dec 2026): a push from the clean copy runs beside the next phase. One push at a
# time: its lock, which its suite inherits. $FLAGS/push_testing is there while that suite runs, and names the commit.
PUSH_PID=""
said_once() {  # $1 flag, $2 value: true the first time; in a file, for the push beside runs in a subshell
  [ "$(cat "$FLAGS/$1" 2>/dev/null)" != "$2" ] && echo "$2" > "$FLAGS/$1"
}
# Any guarded run of the product's on this box: another session's suite, a long experiment (HARNESS-34).
BOX_LOCK=${AUTOPILOT_BOX_LOCK:-$HOME/.cache/stockagent-guarded-suite.lock}   # guarded_suite.py DEFAULT_LOCK
box_busy() { [ -e "$BOX_LOCK" ] && ! flock -n -s "$BOX_LOCK" true 2>/dev/null; }
push_busy() { [ -e "$FLAGS/push.lock" ] && ! flock -n -s "$FLAGS/push.lock" true 2>/dev/null; }
# HARNESS-38: a push that waits for a held box and could still go in this window is next in line: the next
# story suite (`suite start`) and browser check (harness-ui/run/box.sh, `pushing next`) wait for it.
mark_next() {  # not a push this window has had already
  ! { in_window --for 45 && { [ -z "${PUSH_SAID:-}" ] || [ "$(cat "$FLAGS/pushed_in" 2>/dev/null)" != "${PUSH_SAID:-}" ]; }; } ||
    touch "$FLAGS/push_held"
}
# The mark counts only while the push could go: a runner to push, an open window, commits that wait. Nor once it
# is old: the push looks between phases only, and a runner that sits out a usage limit does not look for hours.
NEXT_MAX_S=5400
push_is_next() {
  local at
  [ ! -f "$FLAGS/push_off" ] && at=$(stat -c %Y "$FLAGS/push_held" 2>/dev/null) && (( $(date +%s) - at < NEXT_MAX_S )) &&
    # asked from another tmux server too (the UI track's), where a plain has-session finds no runner
    { pusher_running || (unset TMUX TMUX_PANE; tmux has-session -t "$SES" 2>/dev/null); } && in_window --for 45 && [ "$(ahead)" -gt 0 ]
}
box_waiters() {  # $1: the holder's pid. Checks queued in box.sh: each keeps the lock's file open on 9
  local d pid ppid n=0 found=" "
  for d in /proc/[0-9]*; do
    [ "$d/fd/9" -ef "$BOX_LOCK" ] || continue
    pid=${d#/proc/}
    ! tr '\0' '\n' 2>/dev/null < "$d/cmdline" | grep -qE '(^|/)box\.sh$' || found+="$pid "
  done
  for pid in $found; do      # its own subshells are not checks of their own
    read -r _ _ _ ppid _ 2>/dev/null < "/proc/$pid/stat" || continue
    [[ $pid == "$1" || $found == *" $ppid "* ]] || n=$((n + 1))
  done
  echo "$n"
}
box_line() {  # one line: who holds the box, and who waits for it
  local held=free holder="" n waits=""
  if box_busy; then      # guarded_suite.py and box.sh write who they are into the lock
    held=$(python3 -I -c 'import json, sys
try:
    h = json.JSONDecoder().raw_decode(open(sys.argv[1]).read())[0]
    open("/proc/%d/stat" % int(h["pid"])).close()      # a name left by a run that has gone is not the holder
    print(int(h["pid"]), "held by %s (since %s)" % (str(h["what"])[:80], str(h["since"])[11:16]))
except Exception:
    print(0, "held by a run that left no name")' "$BOX_LOCK")
    holder=${held%% *} held=${held#* }
  fi
  ! push_is_next || waits+=", the push (next in line)"
  ! { story_busy && push_busy; } || waits+=", a story's suite (after the push's)"
  n=$(box_waiters "$holder")
  [ "$n" = 0 ] || waits+=", $n browser check(s)"
  echo "--- the box: $held${waits:+ · waiting: ${waits#, }}"
}
push_now() {  # maybe_push under that lock; 6 also when another push holds it
  local fd rc
  exec {fd}>>"$FLAGS/push.lock"
  flock -w 2 "$fd" || { exec {fd}>&-; return 6; }        # 2 s: a look at the lock is not a push
  rm -f "$FLAGS/push_testing"
  maybe_push; rc=$?
  rm -f "$FLAGS/push_testing"
  exec {fd}>&-
  return $rc
}
# The push runner's look (pusher.sh, every 5 minutes). While an autopilot runner is there, that one pushes. A held
# push is tried again after PUSH_AGAIN_S, so in the next window, and at once when main has new code; held twice with
# the same code, once a day, as the cause may lie outside main. The second hold since the last push is a task for
# the next phase, one line in the inbox, and so are commits that waited PUSH_LATE_S for whatever reason.
# flags/push_tries: the commit, the holds since the last push, those with this code, the time of the last.
PUSH_AGAIN_S=9000 PUSH_DAILY_S=72000 PUSH_LATE_S=129600
push_look() {
  local a sha was="" n=0 same=0 at=0 r wait=$PUSH_AGAIN_S
  [ ! -f "$FLAGS/push_off" ] || return 0
  git -C "$REPO" fetch -q origin main 2>/dev/null; r=$?
  a=$(ahead) || return 0                           # main unreadable: no reason to forget what waits
  if [ "$a" = 0 ]; then rm -f "$FLAGS/push_since" "$FLAGS/push_tries"; return 0; fi
  [ $r = 0 ] || ! said_once fetch_said "$(date +%F)" || log "push: fetch failed; tried again every 5 minutes"
  push_late
  [ -z "$CFG_ERR" ] || return 0
  ! tmux has-session -t "=$SES" 2>/dev/null && ! push_busy && [ $r = 0 ] || return 0
  sha=$(git -C "$REPO" rev-parse -q --verify 'refs/heads/main^{commit}') || return 0
  read -r was n same at 2>/dev/null < "$FLAGS/push_tries" || :
  if [ -n "$was" ]; then
    # documents alone are no repair that has to go at once: a red main would cost a suite for each record
    if git -C "$REPO" diff --quiet "$was" "$sha" -- . ':(exclude)docs' ':(exclude,glob)*.md' 2>/dev/null; then
      [ "$same" -lt 2 ] || [ "$was" != "$sha" ] || wait=$PUSH_DAILY_S      # a note or a proof exemption can be the repair
      (( $(date +%s) - at >= wait )) || return 0
    else same=0; fi
  fi
  box_check || return 0                            # status says it; the owner's `seen` lets it go on
  # Asked first, so no copy is made every 5 minutes outside a window: in the clean copy, as the checkout may be
  # unfinished. A "closed" counts only from a whole copy of this very commit: an older or half-made one could say it
  # for good. maybe_push asks again, in what goes out. With a fixed window it takes a closed one for a hold.
  if [ -z "${CFG_PUSH_CHECK:-}" ]; then in_window || return 0
  elif [ "$(git -C "$PUSH_COPY" rev-parse HEAD 2>/dev/null)" = "$sha" ]; then
    CHECK_AT=$PUSH_COPY in_window --for 45 || [ -z "$PUSH_SAID" ] || return 0
  fi
  PUSH_RAN=""; push_now; r=$?
  [ $r != 6 ] || [ -n "$PUSH_RAN" ] || return 0    # not now: the window, the box, documents that wait
  git -C "$REPO" merge-base --is-ancestor "$sha" origin/main 2>/dev/null && { rm -f "$FLAGS/push_tries" "$FLAGS/push_since"; return 0; }
  [ ! -f "$FLAGS/push_off" ] || return 0           # switched off during the suite: no fault of the commit
  n=$((n + 1)) same=$((same + 1)); echo "$sha $n $same $(date +%s)" > "$FLAGS/push_tries"
  [ $n != 2 ] || push_task "The push of ${sha:0:7} was held twice"
}
push_late() {  # commits that wait longer than any gap between windows: nobody would be told of a fetch, copy or box fault
  local since
  [ ! "$CFG_STATE_DIR/runs/last_push" -nt "$FLAGS/push_since" ] || rm -f "$FLAGS/push_since"      # one went out meanwhile
  since=$(cat "$FLAGS/push_since" 2>/dev/null) || { date +%s > "$FLAGS/push_since"; return 0; }
  [[ $since =~ ^[0-9]+$ ]] || return 0             # said: "told", until the next push
  (( $(date +%s) - since >= PUSH_LATE_S )) || return 0
  push_task "$(ahead) commit(s) have waited $(( ($(date +%s) - since) / 3600 )) hours to be pushed${CFG_ERR:+; the settings cannot be read: ${CFG_ERR:0:200}}"
  echo told > "$FLAGS/push_since"
}
push_task() {  # $1: what is wrong, one line in the inbox
  python3 -I - "$AP/INBOX.md" "$1" "$(grep -E ' push( failed| of [0-9]+ commit\(s\) held)?:? ' "$LOG" 2>/dev/null | tail -n 1 | cut -c1-300)" <<'PY'
import sys
from pathlib import Path
path, what, last = Path(sys.argv[1]), *sys.argv[2:]
text = path.read_text() if path.exists() else "# Owner's inbox\n\n## New\n\n## Taken\n"
line = (f"- (push runner) **{what}.** Last in the log: {last or 'nothing'}. Find the cause. A repair on main goes out by "
        "itself; when main is not at fault: `autopilot.sh push on` tries again at once, else it is tried once a day.\n")
if "## New\n" in text:
    path.write_text(text.replace("## New\n", f"## New\n\n{line}", 1))
PY
}
push_when() {  # one line for status, page and `push`: when the waiting commits go out
  local a sha was="" n=0 same=0 at=0
  a=$(ahead) || { echo "main could not be read"; return 0; }
  [ "$a" -gt 0 ] || { echo "nothing waits"; return 0; }
  if [ -f "$FLAGS/push_off" ]; then
    echo "$a commit(s) held: pushes are off (autopilot.sh push on)$(! push_busy || echo '; the test under way ends without a push')"; return 0
  fi
  ! push_busy || { echo "$a commit(s): a push is under way"; return 0; }
  box_check || { echo "$a commit(s) held by a box event (autopilot.sh status)"; return 0; }
  read -r was n same at 2>/dev/null < "$FLAGS/push_tries" || :
  sha=$(git -C "$REPO" rev-parse main 2>/dev/null)
  if [ "$was" = "$sha" ] && [ "$same" -ge 2 ]; then echo "$a commit(s) held $same times; a task is in the inbox, and they go out after its repair"; return 0; fi
  if in_window --for 45; then echo "$a commit(s) go out in this window, once the box is free${PUSH_SAID:+ ($PUSH_SAID)}"
  else echo "$a commit(s) go out by themselves in the next window${PUSH_SAID:+ ($PUSH_SAID)}"; fi
}
push_beside() {  # between phases: start the push and go on to the phase once its suite runs in the copy
  # from the checkout itself: nothing may work in it meanwhile, nor beside a push of the push runner's
  copy_on || { flock -s -w 10800 "$FLAGS/push.lock" true; push_now; return 0; }
  push_busy && return 0                  # the one under way; the next look is after the next phase
  [ -z "$PUSH_PID" ] || wait "$PUSH_PID"
  flush_notes
  rm -f "$FLAGS/push_testing"
  # the marker is for context_budget.py; its notes wait in a file of their own (flush_notes)
  ( export AUTOPILOT_DETACHED_RUN=1; OWNER_LOG=$FLAGS/push_notes; push_now ) </dev/null & PUSH_PID=$!
  while kill -0 "$PUSH_PID" 2>/dev/null && [ ! -e "$FLAGS/push_testing" ]; do sleep 1; done
}
push_finish() {  # before the runner ends: the push under way is waited for, so it ends in a clear state
  [ -n "$PUSH_PID" ] || return 0
  ! kill -0 "$PUSH_PID" 2>/dev/null || log "runner waits for the push under way to end"
  wait "$PUSH_PID"; PUSH_PID=""
}
flush_notes() {  # after a phase's own entry and token line, so no push note parts them (agentlog.py reads by entry)
  [ -s "$FLAGS/push_notes" ] && mv "$FLAGS/push_notes" "$FLAGS/push_notes.taken" || return 0
  cat "$FLAGS/push_notes.taken" >> "$OWNER_LOG" && rm -f "$FLAGS/push_notes.taken"
}
push_holders() {  # the push's own processes: each holds its lock open, inherited. A look at the lock (flock) is none.
  local fd pid                      # so also a suite whose leader has gone, and never a number read earlier
  for fd in /proc/[0-9]*/fd/*; do
    [ "$fd" -ef "$FLAGS/push.lock" ] || continue
    pid=${fd#/proc/}; pid=${pid%%/*}
    [ "$(cat "/proc/$pid/comm" 2>/dev/null)" = flock ] || echo "$pid"
  done 2>/dev/null | sort -u
}
push_note() {  # for a phase that starts beside a push's suite
  [ -e "$FLAGS/push_testing" ] && push_busy || return 0
  printf '\n# The runner is testing a push\n\nThe full suite on %s runs in the clean copy, beside this phase. The checkout is yours: read, edit, commit. Until it ends: no test, proof, packet, browser, screenshots, bench or second suite, install no package, do not amend or rebase commits already on main, and do not edit the harness scripts the push runs (autopilot.sh, prepush-suite.sh, proof.py, scan_secrets.py, config.py, githooks/ in the live folder). A suite of your own waits for it (autopilot.sh pushing wait). When it passes, main is pushed and the app redeploys (the new version takes over 11 to 15 minutes later): start no production write until then.\n' "$(cat "$FLAGS/push_testing")"
}
# HARNESS-30 (owner, 23 Dec 2026): commits that hold only documents wait and go out with the next code
# push. They go out alone from CFG_DOCS_LATE (push.docs_alone_from; StockAgent's 04:00; with a check only in
# the 4 h from then), or in any window once one is DOCS_STALE old: the runner looks only between phases,
# so that hour can fall inside one long phase. Only docs/ and the .md files at the root count:
# anything else, a prompt kept as .md too, is code. In doubt it is code, so it is only ever pushed sooner.
DOCS_STALE=$((20 * 3600))
docs_only() {  # $1 commit: true when all that it changes over origin/main is documents
  local files
  files=$(git -C "$REPO" -c core.quotePath=false diff --no-renames --name-only origin/main "$1" 2>/dev/null) || return 1
  ! grep -qvE '^docs/|^[^/]+\.md$' <<<"$files"
}
docs_wait() {  # $1 commit: true while its documents wait
  local t oldest
  t=$((10#$(TZ="$CFG_ZONE" date +%H) * 60 + 10#$(TZ="$CFG_ZONE" date +%M)))
  # with push.check there are windows all day, so "alone from" also ends, 4 h later (HARNESS-34)
  { (( t < CFG_DOCS_LATE )) || { [ -n "${CFG_PUSH_CHECK:-}" ] && (( t >= CFG_DOCS_LATE + 240 )); }; } &&
    docs_only "$1" || return 1
  oldest=$(git -C "$REPO" log --format=%ct "origin/main..$1" 2>/dev/null | sort -n | head -n 1)
  [ -n "$oldest" ] && (( $(date +%s) - oldest < DOCS_STALE ))
}
maybe_push() {  # fast-forward pushes of main only, inside a window; never forces. Every hold writes a log line.
  local a sha at=$REPO why left rc=0 later=0 CHECK_AT="" fx="" passing=hold      # fx: the record's facts
  [ -z "${CFG_PUSH_CHECK:-}" ] || { later=6 passing=later fx=" check=1"; }     # a check's "no" passes: push_wait asks again
  rm -f "$FLAGS/push_held"      # set again below if this attempt, too, waits for the box
  git -C "$REPO" fetch -q origin main 2>/dev/null || { shadow "push$fx fetched=0 did=$passing:fetch_failed"; log "push: fetch failed"; return "$later"; }
  sha=$(git -C "$REPO" rev-parse -q --verify 'refs/heads/main^{commit}' 2>/dev/null) && a=$(ahead) ||
    { shadow "push$fx main=0 did=hold:main_unreadable"; log "push: main could not be read in $REPO; next time"; return 0; }
  [ "$a" -gt 0 ] || return 0
  [ ! -f "$FLAGS/push_off" ] || return 6           # the owner holds every push (autopilot.sh push off)
  box_gate "push of $a commit(s)" || { shadow "push$fx box=0 did=hold:box"; return 0; }
  push_clear "$sha" || { shadow "push$fx story=0 did=hold:held_story"; log "push: $a commit(s) held until $CFG_HOLD_STORY is done (owner, 26 Nov)"; return 0; }
  [ -n "${CFG_PUSH_CHECK:-}" ] || in_window || { shadow "push$fx window=0 did=hold:window"; log "push: $a commit(s) wait for a job-free window"; return 0; }
  git -C "$REPO" merge-base --is-ancestor origin/main "$sha" || { shadow "push$fx origin=0 did=hold:origin_moved"; log "push: origin/main moved; left for a session to rebase"; return 0; }
  if docs_wait "$sha"; then        # 6: not now, so push_wait goes on waiting
    shadow "push$fx docs=1 did=later:documents_only"
    ! said_once docs_said "$sha" || log "push: $a commit(s) of documents only wait for the next code push; alone from $(printf '%02d:%02d' $((CFG_DOCS_LATE / 60)) $((CFG_DOCS_LATE % 60))) $(TZ="$CFG_ZONE" date +%Z) or once one is 20 h old"
    return 6
  fi
  if story_busy; then      # 6: not now. It holds the box, and the proof before ours would run beside it (HARNESS-31)
    shadow "push$fx suite=1 did=later:story_suite"
    mark_next
    ! said_once story_said "$sha" || log "push: $a commit(s) wait: a story's suite holds the box"
    return 6
  fi
  if box_busy; then        # 6: nothing could run beside it, so neither the app is asked nor a copy made
    shadow "push$fx busy=1 did=later:box_busy"
    mark_next              # HARNESS-38: any guarded run, not only a story's suite
    ! said_once box_said "$sha" || log "push: $a commit(s) wait: a guarded run holds the box"
    return 6
  fi
  if copy_on; then
    why=$(push_copy "$sha") || {
      shadow "push$fx copied=0 did=$passing:copy"
      ! said_once copy_said "$sha $why" || { log "push: the clean copy could not be made ($why); not pushed, next time"
        note "Push held: the runner's clean copy of main could not be made ($why). The old way: autopilot.sh pushcopy off."; }
      return "$later"; }
    at=$PUSH_COPY
  else                       # the old way: the suite runs on the checkout, so it must be main and nothing else
    fx+=" copy=0"
    why=$(git -C "$REPO" rev-parse --abbrev-ref HEAD 2>/dev/null)
    [ "$why" = main ] || { shadow "push$fx branch=${why:--} did=hold:not_on_main"; log "push: the checkout is on ${why:-an unreadable branch}, not main, and the clean copy is off; next time"; return 0; }
    why=$(git -C "$REPO" status --porcelain 2>/dev/null) || { shadow "push$fx status=0 did=hold:status_unreadable"; log "push: git status unreadable; next time"; return 0; }
    [ -z "$why" ] || { shadow "push$fx dirty=1 did=hold:unfinished_files"; log "push: uncommitted or untracked files in the checkout (first: $(head -n 1 <<<"$why" | cut -c4-)) and the clean copy is off; next time"; return 0; }
  fi
  if [ -n "${CFG_PUSH_CHECK:-}" ]; then
    # asked in what goes out, so unfinished work or another branch in the checkout holds no push (HARNESS-16).
    # 45: the suite's minutes, so the window is still open when it ends. The timetable first: the running app
    # (--live) is asked only when this window's one push is still to be had.
    CHECK_AT=$at
    if in_window --for 45 && [ -n "$PUSH_SAID" ] && [ "$(cat "$FLAGS/pushed_in" 2>/dev/null)" = "$PUSH_SAID" ]; then
      shadow "push$fx had=1 did=later:window_had_its_push"
      ! said_once once_said "$sha $PUSH_SAID" || log "push: $a commit(s) wait: this window has had its push"
      return 6                                    # one push a window
    fi
    in_window --for 45 --live || {
      shadow "push$fx open=0 did=later:window"
      ! said_once wait_said "$sha $PUSH_SAID" || log "push: $a commit(s) wait for a job-free window${PUSH_SAID:+ ($PUSH_SAID)}"
      return 6; }
  fi
  log "push: full suite on ${sha:0:7} before pushing $a commit(s)$([ "$at" = "$REPO" ] || echo ", in the clean copy")"
  echo "${sha:0:7}" > "$FLAGS/push_testing"
  (cd "$at" && "$PREPUSH" >"$CFG_STATE_DIR/last_suite.log" 2>&1) || rc=$?
  [ "$rc" = 6 ] || PUSH_RAN=1                      # for push_look: a real try, also when the window closed meanwhile
  if [ "$rc" != 0 ]; then
    box_gate "push of $a commit(s)" || { shadow "push$fx rc=$rc box_after=0 did=hold:box"; return 0; }   # the run before the push met a box event
    # 6: the guard ran nothing, another guarded run held the box (HARNESS-1); not a failed suite.
    # Handed back to push_wait, which tries again instead of ending the run.
    [ "$rc" = 6 ] && { mark_next; shadow "push$fx rc=6 did=later:another_run"; log "push: another guarded run held the box; not pushed, next time (autopilot/last_suite.log)"; return 6; }
    [ "$rc" = 9 ] && { shadow "push$fx rc=9 did=hold:settings"; log "push: the commit's harness.toml is missing or bad; not pushed (autopilot/last_suite.log)"
      note "Push held: harness.toml in ${sha:0:7} is missing or bad. See autopilot/last_suite.log."; return 0; }
    # 8: the secret scan found a possible secret in the commits to push (HARNESS-15); the inbox has the line.
    [ "$rc" = 8 ] && { shadow "push$fx rc=8 did=hold:secret_scan"; log "push: the secret scan held the push (a hit, hooks or ignore file not as committed, or the scan could not run: autopilot/last_suite.log; a hit also writes INBOX.md)"
      note "Push held by the secret scan (autopilot/last_suite.log; INBOX.md for a hit)."; return 0; }
    # 3, 4 and 5 are the guard's: a stop, not a red test (a phase may work beside the suite and add to the memory)
    shadow "push$fx rc=$rc did=hold:suite_failed"
    why=""; case "$rc" in 3) why="the guard stopped it for memory" ;; 4) why="the guard stopped it for time" ;; 5) why="a signal stopped it" ;; esac
    log "push: suite failed${why:+ (exit $rc: $why, not a red test)}; not pushed (autopilot/last_suite.log)"
    note "Push held: the full suite failed on ${sha:0:7}${why:+ (exit $rc: $why, not a red test)}. See autopilot/last_suite.log."; return 0
  fi
  CHECK_AT=$at
  in_window --live || { shadow "push$fx rc=0 window_after=0 did=$passing:window_closed_during_the_suite"; log "push: the window closed during the suite; next window${PUSH_SAID:+ ($PUSH_SAID)}"; return "$later"; }
  box_gate "push of $a commit(s)" || { shadow "push$fx rc=0 box_after=0 did=hold:box"; return 0; }     # an event during the suite
  # a phase may have worked beside the suite: what it took off main again is not pushed
  git -C "$REPO" merge-base --is-ancestor "$sha" refs/heads/main ||
    { shadow "push$fx rc=0 onmain=0 did=hold:main_rewritten"; log "push: main was rewritten during the suite, ${sha:0:7} is not on it any more; not pushed"; return 0; }
  [ ! -f "$FLAGS/push_off" ] || { log "push: held after its suite: pushes are off"; return 6; }
  shadow "push$fx rc=0 did=push"
  if git -C "$at" push -q origin "$sha:refs/heads/main" 2>>"$LOG"; then
    [ -z "${PUSH_SAID:-}" ] || echo "$PUSH_SAID" > "$FLAGS/pushed_in"
    left=$(left_behind)
    echo "$(now), $a commit(s) up to ${sha:0:7}; stayed behind: $left" > "$CFG_STATE_DIR/runs/last_push"
    log "pushed $a commit(s) to main (${sha:0:7}); stayed behind: $left"
    note "Pushed $a waiting commit(s) to main in a job-free window (Railway redeploys). Stayed behind in the checkout: $left."
  else log "push failed (see above)"; fi
}
push_wait() {  # at the end: wait up to 48 h for a window, then push what is waiting
  # While it only sleeps here, the runner marks itself $FLAGS/push_wait, so `start` hands it
  # $FLAGS/takeover and it becomes a new run at once (owner, 5 Dec 2026: waiting to push must
  # never block a new start; a new run pushes between its phases and at its end anyway).
  # The mark is off while it runs the pre-push suite or pushes, so nothing cuts those.
  local i k r
  for i in $(seq 1 576); do          # 48 h: documents can wait past the 1st, closed until midday
    git -C "$REPO" fetch -q origin main 2>/dev/null
    k=$(ahead) || { shadow "waiter ahead= round=$i did=end"; log "push: main could not be read in $REPO; not waiting for a window"; return 0; }
    [ "$k" -gt 0 ] || { shadow "waiter ahead=0 round=$i did=end"; return 0; }
    box_gate "push of $k commit(s)" || { shadow "waiter ahead=$k box=0 round=$i did=end"; return 0; }
    push_clear main || { shadow "waiter ahead=$k story=0 round=$i did=end"; log "push: $(ahead) commit(s) held until $CFG_HOLD_STORY is done; not waiting for a window"; return 0; }
    # with a check maybe_push asks it itself, in what goes out. 6: try again after the wait below (the window
    # closed, the box held, documents waiting)
    if [ -n "${CFG_PUSH_CHECK:-}" ] || in_window; then
      shadow "waiter ahead=$k round=$i check=${CFG_PUSH_CHECK:+1} did=push_now"
      push_now; r=$?
      [ $r = 6 ] || { shadow "waiter result=$r did=end"; return 0; }
      shadow "waiter result=6 did=sleep"
    else shadow "waiter ahead=$k window=0 round=$i did=sleep"; fi
    [ "$i" = 1 ] && log "runner waits for a job-free window to push $(ahead) commit(s); a start takes it over"
    touch "$FLAGS/push_wait"
    for k in $(seq 1 30); do
      [ -f "$FLAGS/takeover" ] && { rm -f "$FLAGS/push_wait"; return 0; }
      sleep 10
    done
    rm -f "$FLAGS/push_wait"
  done
}

next_story() {  # $1: lane, status or id, of story $2, or else of STATE's active story (or its next
                # one); empty if unreadable
  python3 -I - "$REPO/$CFG_TRACKER" "$1" "${2:-}" <<'PY' 2>/dev/null
import json, sys
s = json.load(open(sys.argv[1]))
t = sys.argv[3] or s.get("active_task") or s.get("next_task")
t = t.get("id") if isinstance(t, dict) else t
task = next((x for x in s.get("tasks", []) if x.get("id") == t), {})
v = (task.get("review_lane") or task.get("lane")) if sys.argv[2] == "lane" else task.get(sys.argv[2])
print((v or "").strip().lower()[:40])
PY
}
outcome() {  # $1 run id, $2 the story the phase began with. What a DONE phase left of its story (HARNESS-40):
             # DONE only says a fresh session can carry on. The phase names its story in runs/<id>.story,
             # since it may take another than STATE named at its start: the first id there counts, `none` for
             # no story
  local story said st early=""
  said=$( { head -n 1 "$CFG_STATE_DIR/runs/$1.story" | tr 'a-z' 'A-Z'; } 2>/dev/null )
  [ "${said//[[:space:]]/}" != NONE ] || { echo " · no story of its own"; return 0; }
  story=$(grep -oE '[A-Z][A-Z0-9]*-[A-Z0-9]+(-[A-Z0-9]+)*' <<<"$said" | head -n 1)
  [ -n "$story" ] || { story=$2 early=" (the story at its start: it named none)"; }
  [ -n "$story" ] || return 0
  st=$(next_story status "$story")
  case "$st" in
    done) st="finished" ;;
    review_required) st="built, its fresh review is owed" ;;
    blocked) ;;
    '') story="$story:" st="STATE gives no status for it" ;;
    *) # the handover is the phase's own: it is not said of a story the phase did not name
       if [ -z "$early" ] && [ -e "$CFG_STATE_DIR/runs/$1.handover" ]; then st="NOT finished: context budget reached"
       else st="NOT finished ($st)"; fi ;;
  esac
  echo " · $story $st$early"
}
lean_side() {  # the phase about to start: "on" (lean), "full" (the A/B's other side) or "off" (no A/B)
  case "$LEAN_START" in on) echo on; return ;; ab) ;; *) echo off; return ;; esac
  local story side ab=$CFG_STATE_DIR/lean-ab.tsv
  story=$(next_story id | tr 'a-z' 'A-Z')
  [ -n "$story" ] || { echo off; return; }
  side=$(awk -v s="$story" '$1 == s { print $2; exit }' "$ab" 2>/dev/null)
  if [ -z "$side" ]; then
    if [ "$(tail -n 1 "$ab" 2>/dev/null | cut -f2)" = on ]; then side=off; else side=on; fi
    printf '%s\t%s\n' "$story" "$side" >> "$ab" || { echo off; return; }
  fi
  [ "$side" = on ] && echo on || echo full
}
lean_settings() {  # $1 where to write: the autopilot's settings with the unused plugin off
  python3 -I - "$AP/settings.json" "$1" "$LEAN_PLUGIN" <<'PY' 2>/dev/null
import json, sys
s = json.load(open(sys.argv[1]))
s.setdefault("enabledPlugins", {})[sys.argv[3]] = False
json.dump(s, open(sys.argv[2], "w"), indent=1)
PY
}
pick_model() {  # $1 story, else the next one. Opus when its lane is the decision path, else Sonnet. A Sonnet
                # session that selects decision-path work hands it back (NEEDS_OPUS).
  case "$(next_story lane "${1:-}")" in decision*) echo "$MONEY_MODEL" ;; *) echo "$LIGHT_MODEL" ;; esac
}

# A triage run (owner, 10 Dec 2026): phase 1 files the causes as tasks; then, for each P0 it wrote to
# runs/<id>.p0, phases until that story is done (build, fresh review, a hand-over), at most P0_MAX.
P0_MAX=3; P0=""; P0_LIST=""; P0_TRIES=0
p0_read() { P0_LIST=$(grep -oE '^[A-Z][A-Z0-9-]{1,30}$' "$CFG_STATE_DIR/runs/$1.p0" 2>/dev/null | head -n 3 | tr '\n' ' '); }
p0_next() {  # sets P0; false when none is left to work
  while [ -n "$P0_LIST" ]; do
    P0=${P0_LIST%% *}
    case "$(next_story status "$P0")" in
      todo|in_progress|review_required|changes_requested)
        [ $P0_TRIES -lt $P0_MAX ] && { P0_TRIES=$((P0_TRIES + 1)); return 0; }
        log "$P0 is not done after $P0_MAX phases; left to the next run" ;;
    esac
    P0_LIST=${P0_LIST#"$P0 "}; P0_TRIES=0
  done
  P0=""; return 1
}

# The meter (TOKEN-2): counts only, from the phase's own transcript, whose path the hooks wrote
# down. It reports; it never holds, starts or ends anything.
tokens_of() {  # $1 run id: its line, or fail with the reason
  local t; t=$(cat "$CFG_STATE_DIR/runs/$1.transcript" 2>/dev/null)
  [ -n "$t" ] || { echo "no transcript recorded"; return 1; }
  timeout 30 python3 -I "$AP/token_report.py" --phase "$t" 2>&1
}
started_as() {  # $1 run id: says so when it started lean (runs/<id>.lean holds on or full)
  [ "$(cat "$CFG_STATE_DIR/runs/$1.lean" 2>/dev/null)" != on ] || echo " · lean start"
}
handed() { [ ! -e "$CFG_STATE_DIR/runs/$1.handover" ] || echo " · asked to hand over at $(cat "$CFG_STATE_DIR/runs/$1.handover") tokens"; }
meter() {  # $1 run id of a phase that is over
  local out
  out=$(tokens_of "$1") || { log "tokens $1: not measured: $(tail -n 1 <<<"$out")"; return 0; }
  out=$out$(started_as "$1")$(handed "$1"); echo "$out" > "$CFG_STATE_DIR/runs/$1.meter"
  log "tokens $1: $out"
  printf -- '- Tokens (autopilot %s): %s\n' "$1" "$out" >> "$OWNER_LOG"   # under the phase's entry
}

held_now() {  # uses run_phase's n, held, held_idle and idle_for. Looked at afresh each time, so `seen` lifts a hold at once
  if [ "$held" = 1 ]; then
    box_check || return 0                                # still held: said once, not every turn
    log "phase $n: the box check is clear again; no longer held"
    [ "$idle_for" != "$held_idle" ] || idle_for=""       # a turn not reminded while held is looked at again
    held=0 held_idle=""; return 1
  fi
  box_gate "phase $n: typing into it, the next phase and any push" && return 1
  held=1; shadow turned; return 0
}
interrupt() {  # $1 run id, $2 why. Uses run_phase's n. Marks the phase and leaves it unresumed
  echo INTERRUPTED > "$CFG_STATE_DIR/runs/$1.status"
  log "phase $n interrupted ($2); not resumed"
  note "Phase $1 was interrupted ($2) while a box event holds the autopilot. It is not resumed; its conversation is kept (claude --resume)."
  meter "$1"
}

worked_lately() {  # $1 run id: has its session worked in the last IDLE_NUDGE_MIN (a turn since .stopped)?
  python3 -I "$RESCUE" --active "$(cat "$CFG_STATE_DIR/runs/$1.transcript" 2>/dev/null)" "$IDLE_NUDGE_MIN" >/dev/null 2>&1
}
rescue_says() {  # $1 pane pid, $2 --busy or --waits
  [ -n "$1" ] && python3 -I "$RESCUE" --root "$1" "$2" >/dev/null 2>&1
}

# HARNESS-8: before a phase the estimator keeps an estimate for each story that waits (est_record.py reads the
# harness log and the state file and calls no model), and the phase's story is shown with its own, in the log and
# in `status`. It holds nothing: a run that fails or takes too long is said, and the phase starts.
EST_CONFIG=${AUTOPILOT_EST_CONFIG:-$AP/../devops-product/estimator/data/config.json}
EST_LIMIT_S=${AUTOPILOT_EST_LIMIT_S:-300}   # the longest each of its two steps may take (override: tests)
estimate_story() {  # $1 run id, $2 the phase's kind. Uses run_phase's n
  [ -f "$AP/est_record.py" ] && [ -f "$EST_CONFIG" ] || return 0     # absent in test copies
  local out=$CFG_STATE_DIR/logs/estimates.log line story=""
  mkdir -p "$CFG_STATE_DIR/logs"
  : > "$out"   # only this phase's report is kept
  [ ! -f "$AP/agentlog.py" ] || timeout "$EST_LIMIT_S" nice python3 -I "$AP/agentlog.py" collect >>"$out" 2>&1 ||
    log "phase $n: the harness log was not collected whole (exit $?; logs/estimates.log)"
  timeout "$EST_LIMIT_S" nice python3 -B "$AP/est_record.py" --config "$EST_CONFIG" >>"$out" 2>&1 ||
    log "phase $n: the estimates were not updated (exit $?; logs/estimates.log)"
  case "$2" in triage) ;; p0) story=$P0 ;; *) story=$(next_story id | tr 'a-z' 'A-Z') ;; esac
  [ -n "$story" ] || return 0
  line=$(timeout 30 python3 -B "$AP/est_record.py" --config "$EST_CONFIG" --show "$story" 2>>"$out") ||
    { log "phase $n: no estimate could be read for $story (exit $?; logs/estimates.log)"; return 0; }
  [ -n "$line" ] || return 0
  printf '%s\n' "$line" > "$CFG_STATE_DIR/runs/$1.estimate"
  log "phase $n: $line"
}

run_phase() {  # $1 phase number, $2 max, $3 model, $4 kind (triage, p0 or empty). 0 go on, 1 stop the runner, 2 no status, 3 needs Opus,
               # 4 a box event: stop the runner, push nothing.
  local n=$1 max=$2 model=${3:-$LIGHT_MODEL} kind=${4:-} id w st s effort ask=continue
  case "$kind" in triage) effort=$LIGHT_EFFORT ;; p0) effort=$(effort_for "$model" "$P0") ;; *) effort=$(effort_for "$model") ;; esac
  id=$(TZ="$CFG_ZONE" date +%m%d-%H%M)-p$n; [ -e "$CFG_STATE_DIR/runs/$id.sh" ] && id=${id}b
  w=p$n; st=$CFG_STATE_DIR/runs/$id.status; PHASE_ID=$id
  local SHADOW_FILE=$CFG_STATE_DIR/shadow/$id.trace
  [ -d "$CFG_STATE_DIR/shadow" ] || mkdir -p "$CFG_STATE_DIR/shadow" 2>/dev/null
  shadow "phase n=$n grace=$WAIT_GRACE_S"
  rm -f "$FLAGS"/limit "$FLAGS"/retry "$FLAGS"/auth
  sed -e "s#{RUN_ID}#$id#g; s#{N}#$n#g; s#{MAX}#$max#g; s#{STATUS_FILE}#$st#g; s#{MODEL}#$model#g; s#{EFFORT}#$effort#g" \
      "$AP/protocol.md" > "$CFG_STATE_DIR/runs/$id.prompt"
  case "$kind" in
    triage) ask="Evening triage: work the production triage list, then stop."
      sed -e "s#{P0_FILE}#$CFG_STATE_DIR/runs/$id.p0#g" "$AP/protocol-triage.md" >> "$CFG_STATE_DIR/runs/$id.prompt" ;;
    p0) printf '\n# This phase: %s\n\nThe evening triage filed %s at P0 (owner, 10 Dec 2026): continue with that story, ahead of the queue, whatever STATE names next.\n' "$P0" "$P0" >> "$CFG_STATE_DIR/runs/$id.prompt" ;;
  esac
  { story_note; push_note; } >> "$CFG_STATE_DIR/runs/$id.prompt"
  secret_hooks
  estimate_story "$id" "$kind"
  local began=""
  case "$kind" in triage) ;; p0) began=$P0 ;; *) began=$(next_story id | tr 'a-z' 'A-Z') ;; esac
  local lean settings=$AP/settings.json lean_args=""
  lean=$(lean_side)
  if [ "$lean" = on ]; then
    if lean_settings "$CFG_STATE_DIR/runs/$id.settings.json"; then settings=$CFG_STATE_DIR/runs/$id.settings.json; lean_args=$LEAN_ARGS
    else lean=full; log "phase $n: the lean settings could not be written; it starts as before"; fi
  fi
  [ "$lean" = off ] || echo "$lean" > "$CFG_STATE_DIR/runs/$id.lean"
  local agents_arg=""   # HARNESS-22: the `checker` that protocol.md has Sonnet's code checked by
  if python3 -I -c 'import json, sys
d = json.load(open(sys.argv[1]))      # claude exits 1 on a definition it refuses
assert list(d) == ["checker"]
a = d["checker"]
assert all(isinstance(a.get(k), str) and a[k] for k in ("description", "prompt"))
assert isinstance(a.get("tools", []), list) and all(isinstance(t, str) for t in a.get("tools", []))
assert a.get("effort") in (None, "low", "medium", "high", "xhigh", "max")' "$AP/agents.json" 2>/dev/null; then
    agents_arg="--agents \"\$(cat \"$AP/agents.json\")\""
  else log "phase $n: agents.json cannot be read; it starts without the checker agent"; fi
  cat > "$CFG_STATE_DIR/runs/$id.sh" <<EOF
#!/usr/bin/env bash
cd "$REPO" || exit 1
export AUTOPILOT_RUN_ID="$id"
unset AUTOPILOT_OWNER_PUSH   # HARNESS-5: the owner's push grant never reaches a phase (tmux hands on a server's first environment)
export AUTOPILOT_CONTEXT_BUDGET="$CONTEXT_BUDGET" AUTOPILOT_PHASE_REPO="$REPO"
$(acct_env "$ACCT")
export CLAUDE_CODE_DISABLE_NOTIFICATION_PRESENCE_CHECK=1   # tmux input would count as "you are here" and skip pushes
"$CLAUDE" --remote-control "Autopilot $n · $id · $model · $ACCT" --permission-mode bypassPermissions \\
  --model "$model" --effort "$effort" $lean_args $agents_arg \\
  --settings "$settings" --add-dir $(printf '%q' "$CFG_WORKSPACE") \\
  --append-system-prompt "\$(cat "$CFG_STATE_DIR/runs/$id.prompt")" "$ask"
touch "$CFG_STATE_DIR/runs/$id.exited"
sleep 3600
EOF
  chmod +x "$CFG_STATE_DIR/runs/$id.sh"
  tmux new-window -d -t "$SES" -n "$w" "$CFG_STATE_DIR/runs/$id.sh"
  log "phase $n started: $id${kind:+ ($kind${P0:+ $P0})} on $model, effort $effort, $([ "$lean" = on ] && echo lean || echo full) start, account $ACCT (Claude app: 'Autopilot $n · $id · $model · $ACCT')"

  local waiting=0 nudges=0 idle_for="" stuck_alerted="" rescued_at=0 idle stop_t freed pane held=0 held_idle="" why pause prompt_since="" prompt_alerted=0
  local holds what waited_at=0 waited_for="" busy_at=0 busy_for="" stuck
  while :; do
    sleep 20
    shadow_now; shadow "turn now=$SHADOW_NOW"
    if prompt_on_screen "$w"; then   # a permission question ends no turn, so the idle check cannot see it
      shadow "fact prompt=1"
      [ -n "$prompt_since" ] || prompt_since=$(date +%s)
      if [ $prompt_alerted = 0 ] && [ $(( $(date +%s) - prompt_since )) -ge $((PROMPT_ALERT_MIN * 60)) ]; then
        log "phase $n has waited $PROMPT_ALERT_MIN min on a permission prompt; alerting the owner"
        alert_owner "Needs you: Autopilot phase $n waits on a permission prompt. Answer it in the Claude app (Autopilot $n · $id) or tmux attach -t autopilot."
        shadow "act did=alert_prompt"
        prompt_alerted=1
      fi
    else prompt_since=""; prompt_alerted=0; fi
    held_now    # looked at on every turn, so an event is written down soon after it appears
    s=$( { tr -d '[:space:]' < "$st"; } 2>/dev/null )   # braces: no "No such file" line per loop before the status exists
    shadow_marks "$id"; shadow "look box=$((1 - held)) status=$s $SHADOW_MARKS"
    case "$s" in
      DONE|NOTHING_LEFT|BLOCKED|NEEDS_OPUS)
        local k                                    # let it finish its summary message
        for k in $(seq 1 60); do [ "$CFG_STATE_DIR/runs/$id.stopped" -nt "$st" ] && break; sleep 10; done
        send "$w" "/exit"; sleep 10; tmux kill-window -t "$SES:$w" 2>/dev/null
        local said=""                              # HARNESS-40; `status` reads the same line
        if [ "$s" = DONE ] && [ "$kind" != triage ]; then said=$(outcome "$id" "$began"); fi
        [ -z "$said" ] || echo "$said" > "$CFG_STATE_DIR/runs/$id.outcome"
        log "phase $n ended: $s$said"
        meter "$id"                                # before any note of the runner's own
        held_now && { shadow "closed box=0"; shadow "act did=ret_4"; return 4; }
        [ "$s" = DONE ] && { shadow "act did=ret_0"; return 0; }
        [ "$s" = NEEDS_OPUS ] && { shadow "act did=ret_3"; return 3; }
        shadow "act did=ret_1"
        note "Autopilot stopped: phase $n ended $s. See the entry above."; return 1 ;;
      NEEDS_OWNER)
        [ $waiting = 0 ] && { log "phase $n waits for you: answer in the Claude app ('Autopilot $n · $id')"; shadow "act did=wait:owner"; }
        waiting=1 ;;
    esac
    if [ -f "$FLAGS/auth" ]; then
      log "Claude login problem ($(cat "$FLAGS/auth")); runner stops"
      mark_stopped "$id"; meter "$id"
      shadow "act did=ret_1"
      note "Autopilot stopped: Claude login problem on account $ACCT ($(cat "$FLAGS/auth")). Renew it: autopilot.sh login $ACCT. Then: autopilot.sh start"
      return 1
    elif [ -f "$FLAGS/limit" ] || [ -f "$FLAGS/retry" ]; then
      if [ -f "$FLAGS/limit" ]; then why="usage limit"; pause=$((LIMIT_RETRY_MIN * 60)); rm -f "$FLAGS/limit"
      else why="API error"; pause=300; rm -f "$FLAGS/retry"; fi
      if held_now; then
        finished "$id" && { shadow "late status=$(word "$id")"; continue; }
        shadow "act did=interrupt:${why// /_}"; interrupt "$id" "$why"; shadow "act did=ret_4"; return 4
      fi
      log "$why; trying again in $((pause / 60)) min"
      shadow "act did=retry_wait:$pause"
      sleep "$pause"
      if held_now; then                                            # an event during the wait
        shadow "after box=0 status=$(word "$id")"
        finished "$id" && continue
        shadow "act did=interrupt:${why// /_}"; interrupt "$id" "$why"; shadow "act did=ret_4"; return 4
      fi
      shadow "act did=type_continue"
      rm -f "$CFG_STATE_DIR/runs/$id.stopped"; send "$w" "continue"; continue
    fi
    if [ -f "$CFG_STATE_DIR/runs/$id.exited" ]; then
      if held_now; then
        finished "$id" && { shadow "late status=$(word "$id")"; continue; }
        shadow "act did=interrupt:Claude_exited_without_a_status"
        interrupt "$id" "Claude exited without a status"; shadow "act did=ret_4"; return 4
      fi
      shadow "act did=ret_2"
      log "phase $n: Claude exited without a status"; tmux kill-window -t "$SES:$w" 2>/dev/null
      meter "$id"
      return 2
    fi
    shadow_now; shadow "fact idleat=$SHADOW_NOW"
    idle=$(age_min "$CFG_STATE_DIR/runs/$id.stopped")
    shadow "fact idle=$idle"           # also when bash then does nothing: decide.py must say the same
    # .stopped is the last turn's end: a session that worked since (it woke by itself) is not idle
    if [ $waiting = 0 ] && [ "$idle" -ge $IDLE_NUDGE_MIN ] && ! { worked_lately "$id" && shadow "fact worked=1"; }; then
      stop_t=$(stat -c %Y "$CFG_STATE_DIR/runs/$id.stopped" 2>/dev/null)
      shadow "fact stopped=$stop_t"
      pane=$(tmux display-message -p -t "$SES:$w" '#{pane_pid}' 2>/dev/null)
      [ -n "$pane" ] || shadow "fact pane=0"
      # Rescue first, and again every 5 min while idle: a wait loop turns stale when its job ends
      # (9 Dec: the suite passed at 14:59, the loops waited on). /proc reads only; never with a box event.
      if [ -n "$pane" ] && { [ "$stop_t" != "$idle_for" ] || [ $(( $(date +%s) - rescued_at )) -ge 300 ]; } && ! held_now; then
        rescued_at=$(date +%s)
        shadow "act did=rescue"
        if freed=$(python3 -I "$RESCUE" --root "$pane" --kill 2>/dev/null) && [ -n "$freed" ]; then
          log "phase $n idle $idle min: rescue ended what it waited on in vain (Claude sees it end and goes on): $(tr '\n' ';' <<<"$freed")"
          idle_for=$stop_t
          shadow "fact freed=1"; shadow "act did=wait:rescued"
          continue
        fi
      fi
      holds=0
      if [ "$idle" -lt $WAIT_MAX_MIN ]; then
        if rescue_says "$pane" --waits; then waited_at=$(date +%s); holds=1; shadow "fact waits=1"
        elif [ $(( $(date +%s) - waited_at )) -lt "$WAIT_GRACE_S" ]; then holds=1; fi
      fi
      if [ $holds = 1 ]; then                    # not acted on: looked at again, until that work is gone
        [ "$waited_for" = "$stop_t" ] || { waited_for=$stop_t; log "phase $n idle $idle min, but it waits on live work outside its pane: not reminded, no alert"; shadow "act did=wait:waits-outside"; }
      elif [ "$stop_t" != "$idle_for" ]; then    # a turn that ended without a status: act once on it
        idle_for=$stop_t
        if held_now; then   # no time limit ends it: "idle" may be a phase back at work after its own wait
          held_idle=$stop_t
          log "phase $n idle without a status; not reminded, a box event holds. If it is stuck: autopilot.sh stop now"
          shadow "act did=wait:held"
        elif [ $nudges -lt $MAX_NUDGES ]; then
          nudges=$((nudges + 1))
          send "$w" "Autopilot check: if this phase is finished, write the status file as the autopilot protocol says. If you need me, send the 'Needs you' push and write NEEDS_OWNER. If you wait on a background shell, make sure what it waits for still runs; stop it if not. Your background shells: $( [ -n "$pane" ] && python3 -I "$RESCUE" --root "$pane" --list 2>/dev/null | tr '\n' ';' ) (blank: none)."
          log "phase $n idle without a status; reminded ($nudges of $MAX_NUDGES)"
          shadow "act did=remind"
        else
          log "phase $n idle without a status; $MAX_NUDGES reminders used, not reminded again"
          shadow "act did=wait:reminders-used"
        fi
      elif [ "$idle" -ge $STUCK_ALERT_MIN ] && [ "$stuck_alerted" != "$stop_t" ] && ! held_now; then
        if rescue_says "$pane" --busy; then      # looked at again: that work may end and nothing wake it
          busy_at=$(date +%s); shadow "fact busy=1"
          [ "$busy_for" = "$stop_t" ] || { busy_for=$stop_t; log "phase $n idle $idle min, but its background shells run real work: no alert"; shadow "act did=wait:busy"; }
        elif [ $(( $(date +%s) - busy_at )) -ge "$WAIT_GRACE_S" ]; then
          stuck_alerted=$stop_t                  # with a box event the hold speaks for itself: no time limit
          what="nothing running" stuck=nothing
          rescue_says "$pane" --waits && { what="still waiting on work outside it" stuck=waiting; shadow "fact alertwaits=1"; }
          log "phase $n idle $idle min without a status and $what; alerting the owner"
          alert_owner "Needs you: Autopilot phase $n idle $idle min, no status, $what. Look: Claude app (Autopilot $n · $id) or tmux attach -t autopilot."
          shadow "act did=alert_stuck:$stuck"
        fi
      fi
    fi
  done
}

case "${1:-}" in
  start)
    takeover=0
    if tmux has-session -t "$SES" 2>/dev/null; then
      [ -f "$FLAGS/push_wait" ] || { echo "autopilot is already running"; exit 0; }
      takeover=1                   # it only waits for a push window: the new run takes it over
    fi
    max=$MAX_DEFAULT; acct=$(caller_acct); mode=""
    for a in "${@:2}"; do case "$a" in a|b) acct=$a ;; triage) mode=triage ;; *[!0-9]*|'') echo "unknown argument: $a"; exit 1 ;; *) max=$a ;; esac; done
    health_line                    # also when the start is refused
    ensure_guard
    ensure_page
    ensure_tonight
    ensure_evening
    box_check || { echo "$BOX_MSG"; echo "Not started."; exit 1; }
    [ -z "$CFG_ERR" ] || { log "not started: $CFG_ERR"; echo "Not started: $CFG_ERR"; exit 1; }   # last: evening.py
    if [ "$acct" = b ]; then st=$(CLAUDE_CONFIG_DIR=$ACCOUNT_B_DIR "$CLAUDE" auth status 2>/dev/null); else st=$(env -u CLAUDE_CONFIG_DIR "$CLAUDE" auth status 2>/dev/null); fi
    grep -q '"loggedIn": true' <<<"$st" || { echo "account $acct is not logged in: run autopilot.sh login $acct"; exit 1; }
    case "$CONTEXT_BUDGET" in ''|*[!0-9]*) echo "CONTEXT_BUDGET must be a number of tokens (0: never), not '$CONTEXT_BUDGET'"; exit 1 ;; esac
    rm -f "$FLAGS"/stop; echo "$acct" > "$CFG_STATE_DIR/account"
    if [ $takeover = 1 ]; then
      echo "$max $acct $CONTEXT_BUDGET $mode" > "$FLAGS/takeover"
      for k in $(seq 1 30); do     # the waiting runner looks every 10 s
        [ -f "$FLAGS/takeover" ] || { echo "autopilot started on account $acct (at most $max phases), taking over the runner that waited to push; it still pushes in the window. Watch it: tmux attach -t $SES"; exit 0; }
        tmux has-session -t "$SES" 2>/dev/null || break     # it ended meanwhile: start fresh below
        sleep 2
      done
      rm -f "$FLAGS/takeover"
      tmux has-session -t "$SES" 2>/dev/null && { echo "autopilot is already running (it began a push just now; start again after it)"; exit 0; }
    fi
    tmux new-session -d -s "$SES" -n runner -c "$REPO" "$AP/autopilot.sh _run $max $acct $CONTEXT_BUDGET $mode"
    echo "autopilot started on account $acct (at most $max phases). Watch it: tmux attach -t $SES" ;;
  stop)
    if [ "${2:-}" = now ]; then
      running=0; ! tmux has-session -t "$SES" 2>/dev/null || running=1    # before the runner is ended below
      if story_busy; then "$AP/story-suite.sh" stop; fi       # first: what follows may kill us
      if push_busy; then     # the runner first, so it starts nothing more; then the push: whatever holds its lock
        rp=$(tmux list-panes -t "$SES:runner" -F '#{pane_pid}' 2>/dev/null)
        [ -z "$rp" ] || kill -KILL "$rp" 2>/dev/null
        kill -TERM $(push_holders) 2>/dev/null
        for _ in $(seq 1 60); do push_busy || break; sleep 1; done
        if push_busy; then kill -KILL $(push_holders) 2>/dev/null; sleep 2; fi      # looked up again
        git -C "$REPO" fetch -q origin main 2>/dev/null
        # the push runner does not start it again a moment later
        echo "$(git -C "$REPO" rev-parse main 2>/dev/null) 1 1 $(date +%s)" > "$FLAGS/push_tries"
        if push_busy; then log "stop now: a process of the push still holds its lock and could not be ended; $(ahead) commit(s) still wait"
        elif [ "$(ahead)" = 0 ]; then log "stop now: the push had already gone through; nothing waits"
          note "stop now: the push under way had already gone through (Railway redeploys)."
        else log "stop now ended the push under way; $(ahead) commit(s) still wait"; fi
      fi
      flush_notes                                   # also the note of a push that ended while the phase ran
      if [ $running = 1 ]; then
        i=$(ls -t "$AP"/runs/*.sh 2>/dev/null | head -n 1); i=${i##*/}; i=${i%.sh}   # the phase running now
        [ -n "$i" ] && [ ! -e "$CFG_STATE_DIR/runs/$i.exited" ] && mark_stopped "$i"           # first: this may kill us
        log "stopped at once by the owner"; tmux kill-session -t "$SES" 2>/dev/null || :   # gone already, with the runner
      else echo "autopilot is not running"; fi
    else
      touch "$FLAGS/stop"; echo "autopilot stops after the current phase"
    fi ;;
  status)
    [ -z "$CFG_ERR" ] || echo "CANNOT START OR PUSH: $CFG_ERR"
    box_check    # writes down a new event and marks a phase it cut off, before the list below
    if tmux has-session -t "$SES" 2>/dev/null; then running=1
      echo "RUNNING: $(tmux list-windows -t "$SES" -F '#W' | tr '\n' ' ')"
    else running=0; echo "NOT RUNNING"; fi
    [ -f "$FLAGS/stop" ] && echo "stop requested: ends after the current phase"
    echo "account: $(cat "$CFG_STATE_DIR/account" 2>/dev/null || echo a) (a = claude, b = claude-b)"
    [ -z "$CFG_ERR" ] && [ "$(ahead)" -gt 0 ] && ! push_clear main && echo "push: $(ahead) commit(s) held until $CFG_HOLD_STORY is done"
    echo "--- push: $(copy_on && echo "from the runner's clean copy" || echo "from the checkout (pushcopy is off)") · last: $(cat "$CFG_STATE_DIR/runs/last_push" 2>/dev/null || echo "none recorded")"
    echo "    now: $(push_when)$(pusher_running || [ ! -f "$AP/pusher.sh" ] || echo ' · push runner NOT RUNNING (autopilot.sh push starts it)') · only in the checkout: $(left_behind)"
    ! push_busy || echo "    a push is under way: $(cat "$FLAGS/push_testing" 2>/dev/null || echo 'its copy is being made')"
    box_line
    [ ! -d "$CFG_STATE_DIR/runs/suite" ] || echo "--- $("$AP/story-suite.sh" status)"
    # HARNESS-33: every Claude session at work, however it was started (titles and tasks only)
    [ ! -f "$AP/sessions.py" ] || timeout 10 python3 -I "$AP/sessions.py" --state-dir "$CFG_STATE_DIR" --workspace "${CFG_WORKSPACE:-$AP/..}" 2>&1 ||
      echo "--- Claude sessions on this box: UNREADABLE (sessions.py failed or gave no answer in 10 s)"
    echo "--- box"; python3 -I "$AP/box_events.py" status 2>&1
    if [ -f "$GUARD" ]; then
      guard_running && g=running || g='NOT RUNNING (autopilot.sh guard starts it)'
      echo "--- task guard: $g; tasks $(cat /sys/fs/cgroup/pids.current 2>/dev/null) of $(cat /sys/fs/cgroup/pids.max 2>/dev/null)"
      [ -f "$AP/prod_triage.py" ] && echo "--- $(python3 -I "$AP/prod_triage.py" --status 2>&1 | tail -n 1)"
      [ -f "$EVENING" ] && echo "--- $(python3 -I "$EVENING" --status 2>&1 | tail -n 1)$(evening_running || [ -f "$FLAGS/evening_off" ] || echo ' · NOT RUNNING (autopilot.sh evening starts it)')"
      [ -f "$AP/grants.py" ] && echo "--- $(python3 -I "$AP/grants.py" status 2>&1 | tail -n 1)"
      [ -f "$AP/expiry.py" ] && [ -z "$CFG_ERR" ] && echo "--- $("$REPO/$CFG_PYTHON" -I "$AP/expiry.py" 2>&1 | tail -n 1)"
      [ -f "$AP/agentlog.py" ] && echo "--- $(python3 -I "$AP/agentlog.py" status 2>&1 | tail -n 1)"
      grep -E ' (TASK_KILL|TASK_LIMIT|LINK_EXIT|LINK_NOTE|MEMLOG_DOWN|ERROR) ' "$CFG_STATE_DIR/taskguard/guard.log" 2>/dev/null | tail -n 4 | cut -c1-200
    fi
    echo "--- last phases"
    ls -t "$AP"/runs/*.sh 2>/dev/null | head -5 | { newest=1; while read -r f; do
      i=$(basename "$f" .sh); s=$(cat "$CFG_STATE_DIR/runs/$i.status" 2>/dev/null)
      if [ -z "$s" ]; then
        if [ $running = 1 ] && [ $newest = 1 ] && [ ! -e "$CFG_STATE_DIR/runs/$i.exited" ]; then s=running
        else s="no status (not running)"; fi
      fi
      m=$(cat "$CFG_STATE_DIR/runs/$i.meter" 2>/dev/null)
      if [ -z "$m" ] && [ -e "$CFG_STATE_DIR/runs/$i.transcript" ]; then    # running, or ended without the runner's meter
        m=$(tokens_of "$i") && m="$m$(started_as "$i")$(handed "$i") (read now)" || m=""
      fi
      echo "  $i: $s$(cat "$CFG_STATE_DIR/runs/$i.outcome" 2>/dev/null)${m:+ · $m}"
      [ ! -f "$CFG_STATE_DIR/runs/$i.estimate" ] || sed 's/^/      /' "$CFG_STATE_DIR/runs/$i.estimate"
      newest=0; done; }
    echo "--- log"; tail -n 8 "$LOG" 2>/dev/null ;;
  check)
    box_check; rc=$?; echo "$BOX_MSG"; exit $rc ;;
  seen)
    box_check seen; rc=$?; echo "$BOX_MSG"; exit $rc ;;
  health)
    python3 -I "$AP/box_health.py" "${@:2}"; rc=$?
    [ $# -gt 1 ] || triage_daily
    exit $rc ;;
  triage)
    python3 -I "$AP/prod_triage.py" "${@:2}" ;;
  tidy)
    python3 -I "$AP/tidy.py" "${@:2}" ;;
  sweep)
    python3 -I "$AP/sweep_tmp.py" "${@:2}" ;;
  proof)                       # it runs tests: not beside a suite (HARNESS-31). The push calls proof.py itself
    if story_busy || push_busy; then echo "proof not run: a suite is running on the box (autopilot.sh suite status, pushing). Wait for it."; exit 6; fi
    python3 -I "$AP/proof.py" "${@:2}" ;;
  secretscan)
    # HARNESS-15: install | on | off | status | history. on, off and install are the owner's (a phase is refused).
    case "${2:-status}" in
      install) secret_hooks ;;
      on|off) python3 -I "$AP/scan_secrets.py" --switch "$2" ;;
      history) rc=0; for r in "$REPO" "$AP"; do echo "== $r"; python3 -I "$AP/scan_secrets.py" --repo "$r" --history || rc=1; done; exit $rc ;;
      status) python3 -I "$AP/scan_secrets.py" --switch status
        for r in "$REPO" "$AP"; do echo "$r: hooks from $(git -C "$r" config --get core.hooksPath 2>/dev/null || echo NOTHING)"; done ;;
      *) echo "secretscan install | on | off | status | history"; exit 1 ;;
    esac ;;
  pushcopy)
    case "${2:-}" in
      on) rm -f "$FLAGS/push_copy_off" ;;
      off) touch "$FLAGS/push_copy_off" ;;
      '') ;;
      *) echo "pushcopy, pushcopy on or pushcopy off"; exit 1 ;;
    esac
    if copy_on; then echo "pushcopy: on. Main is pushed from the runner's clean copy, $PUSH_COPY"
    else echo "pushcopy: OFF. Main is pushed from the checkout, only when it is on main with no unfinished file"; fi ;;
  _push_look) push_look ;;
  push)
    [ -z "$CFG_ERR" ] || { echo "CANNOT PUSH: $CFG_ERR"; exit 1; }
    case "${2:-}" in
      off) touch "$FLAGS/push_off" ;;
      on) rm -f "$FLAGS/push_off" "$FLAGS/push_tries" ;;
      '') ;;
      *) echo "push, push off or push on"; exit 1 ;;
    esac
    ensure_pusher
    echo "push: $(push_when)"
    pusher_running || { echo "push runner: NOT RUNNING"; exit 1; } ;;
  pushing)                     # HARNESS-31: is a push under way, or (wait) until none is
    # next (HARNESS-38): exit 0 while a push waits for the box and could still go; then others wait
    if [ "${2:-}" = next ]; then push_is_next && echo "a push of $(ahead) commit(s) waits for the box and goes first"; exit; fi
    if [ "${2:-}" = wait ]; then
      flock -s -w 10800 "$FLAGS/push.lock" true || { echo "a push is still under way after 3 h"; exit 1; }
    fi
    if push_busy; then echo "the runner is testing a push of $(cat "$FLAGS/push_testing" 2>/dev/null || echo '(its copy is being made)')"
    else echo "no push is running"; fi ;;
  suite)
    # HARNESS-31. A push that waited for the box goes first, or suites back to back could hold it all night.
    if [ "${2:-}" = start ] && push_is_next; then
      echo "suite not started: $(ahead) commit(s) have waited for the box to be pushed; the runner pushes them between phases, first. Record the next step and end the phase."; exit 1
    fi
    AUTOPILOT_REPO="$REPO" exec "$AP/story-suite.sh" "${@:2}" ;;
  _storycopy)                  # story-suite.sh: the story's clean copy, made as the push's is
    [ -z "$CFG_ERR" ] || { echo "$CFG_ERR"; exit 1; }
    push_copy "$2" "$STORY_COPY" || exit 1
    echo "$STORY_COPY" ;;
  guard)
    ensure_guard
    guard_running && echo "task guard: running" || echo "task guard: NOT RUNNING"
    tail -n 12 "$CFG_STATE_DIR/taskguard/guard.log" 2>/dev/null | cut -c1-220 ;;
  evening)
    case "${2:-}" in
      off) touch "$FLAGS/evening_off"; tmux kill-session -t '=evening' 2>/dev/null ;;
      on|'') [ "${2:-}" = on ] && rm -f "$FLAGS/evening_off"; ensure_evening ;;
      *) echo "evening, evening on or evening off"; exit 1 ;;
    esac
    python3 -I "$EVENING" --status
    evening_running || [ -f "$FLAGS/evening_off" ] || { echo "evening triage scheduler: NOT RUNNING"; exit 1; } ;;
  page)
    ensure_page
    ensure_tonight
    ensure_evening                 # ~/devbox/boot.sh runs `page` after a box restart: all four come back
    ensure_pusher
    rc=0
    if page_running; then echo "status page: running, at $(page_url)"
    else echo "status page: NOT RUNNING"; rc=1; fi
    if [ -f "$TONIGHT" ]; then
      if tonight_running; then echo "Tonight page: running, at $(page_url "$TONIGHT_PORT")"
      else echo "Tonight page: NOT RUNNING"; rc=1; fi
    fi
    exit $rc ;;
  login)                       # exec: a closed window's signal reaches it, and it clears up
    exec python3 -I "$AP/login.py" "$CLAUDE" "$ACCOUNT_B_DIR" "${@:2}" ;;
  test)
    tmux kill-session -t aptest 2>/dev/null
    acct=${2:-$(caller_acct)}; [ "$acct" = b ] && pre="CLAUDE_CONFIG_DIR=$ACCOUNT_B_DIR " || pre="env -u CLAUDE_CONFIG_DIR "
    tmux new-session -d -s aptest -c "$REPO" "${pre}CLAUDE_CODE_DISABLE_NOTIFICATION_PRESENCE_CHECK=1 $CLAUDE --remote-control 'Autopilot test' --model haiku --permission-mode auto 'The owner is testing phone notifications. Call PushNotification once with the message: Autopilot test - notifications work. Then reply FINISHED.'; sleep 900" \
      && echo "test started: expect a push and an 'Autopilot test' session in the Claude app. Look: tmux attach -t aptest. Remove: tmux kill-session -t aptest" ;;
  _run)
    [ -z "$CFG_ERR" ] || { log "runner not started: $CFG_ERR"; exit 1; }
    max=${2:-$MAX_DEFAULT}; ACCT=${3:-a}; n=0; fails=0; held_end=0; mode=${5:-}; kind=$mode
    CONTEXT_BUDGET=${4:-$CONTEXT_BUDGET}   # as `start` read it: a running tmux server passes no environment on
    rm -f "$FLAGS/push_wait" "$FLAGS/takeover" "$FLAGS/docs_said" "$FLAGS/story_said" "$FLAGS/box_said" "$FLAGS/wait_said" "$FLAGS/copy_said"    # a new runner says it again
    log "runner started on account $ACCT (at most $max phases${mode:+, $mode})"
    shadow_start
    while :; do
      [ -f "$FLAGS/stop" ] && { shadow "between stop=1 n=$n max=$max kind=$kind p0left=1 did=end:stop_requested"; log "stop requested; runner ends"; rm -f "$FLAGS/stop"; break; }
      if [ $n -ge "$max" ]; then
        shadow "between stop=0 n=$n max=$max kind=$kind p0left=1 did=end:max_phases"
        [ "$kind" = p0 ] && [ -n "$P0_LIST" ] && log "triage run: P0 filed, waits for the owner's start: $P0_LIST"
        log "ran $max phases; runner ends"; note "Autopilot paused after $max phases. Start again: autopilot.sh start"; break
      fi
      if [ "$kind" = p0 ]; then p0_next || { shadow "between stop=0 n=$n max=$max kind=p0 p0left=0 did=end:no_P0_left"; log "triage run: no P0 left to work; runner ends"; break; }; fi
      shadow "between stop=0 n=$n max=$max kind=$kind p0left=1 did=go_on"
      health_line                  # a run that goes past midnight writes the new day's line
      ensure_guard
      ensure_page
      ensure_tonight
      ensure_evening
      ensure_pusher
      box_gate "next phase" || { held_end=1; break; }
      push_beside
      box_gate "next phase" || { held_end=1; break; }   # an event during a push's quick steps or its suite
      case "$kind" in triage) model=$LIGHT_MODEL ;; p0) model=$(pick_model "$P0") ;; *) model=$(pick_model) ;; esac
      n=$((n + 1)); run_phase "$n" "$max" "$model" "$kind"; rc=$?; strong=0
      flush_notes
      if [ $rc = 3 ]; then
        box_gate "phase $n on $MONEY_MODEL" || { shadow "after rc=3 box=0 strong=0 fails=$fails kind=$kind did=end_held/$fails"; held_end=1; break; }
        shadow "after rc=3 box=1 strong=0 fails=$fails kind=$kind did=restart_strong/$fails"
        log "phase $n is decision-path work; restarting it on $MONEY_MODEL"
        run_phase "$n" "$max" "$MONEY_MODEL" "$kind"; rc=$?; strong=1
      fi
      shadow_report                # HARNESS-12: what the phase recorded, replayed beside the runner
      [ $rc = 3 ] && { shadow "after rc=3 box=1 strong=1 fails=$fails kind=$kind did=end/$fails"; note "Autopilot stopped: phase $n asked for Opus while running on Opus. See autopilot/autopilot.log."; break; }
      [ $rc = 4 ] && { shadow "after rc=4 box=1 strong=$strong fails=$fails kind=$kind did=end_held/$fails"; held_end=1; break; }
      [ $rc = 1 ] && { shadow "after rc=1 box=1 strong=$strong fails=$fails kind=$kind did=end/$fails"; break; }
      was=$fails did=next_phase
      if [ $rc = 2 ]; then fails=$((fails + 1)); else fails=0; fi
      [ $fails -lt 2 ] || did=end
      shadow "after rc=$rc box=1 strong=$strong fails=$was kind=$kind did=$did/$fails"
      [ $rc = 0 ] && [ "$kind" = triage ] && { p0_read "$PHASE_ID"; kind=p0; }
      [ $fails -ge 2 ] && { log "two phases in a row ended without a status; runner ends"; note "Autopilot stopped: two sessions in a row ended without a status. Look at: tmux attach -t $SES, or autopilot/autopilot.log"; break; }
    done
    push_finish; flush_notes
    if [ $held_end = 0 ] && box_gate "any push at the end"; then
      push_wait
      if [ -f "$FLAGS/takeover" ]; then   # a start while it only waited to push: become that run
        shadow_report              # HARNESS-12: this run's record, before the runner becomes that run
        read -r t_max t_acct t_budget t_mode < "$FLAGS/takeover"; rm -f "$FLAGS/takeover" "$FLAGS/push_wait"
        log "a start took over the runner that waited to push; it pushes in the window between phases"
        exec "$AP/autopilot.sh" _run "$t_max" "$t_acct" "$t_budget" "$t_mode"
      fi
    else
      log "runner ends on a box event or an unreadable events log"
      note "Autopilot stopped: a box event holds it, or the events log cannot be read. Nothing more starts or is pushed. Look: autopilot.sh status. When seen: autopilot.sh seen, then autopilot.sh start."
    fi
    # HARNESS-12: the last replay, by this runner's copy (a later runner may have other code). The session
    # ends next, and its hang-up would take a replay that has not left this process group yet. Ignored for
    # the replay alone: the runner must still die with its session, or it reads on in this file.
    ( trap '' HUP; shadow_report )
    tmux kill-session -t "$SES" 2>/dev/null ;;
  *) sed -n '2,/^set -u/{/^#/p}' "$0" ;;
esac
