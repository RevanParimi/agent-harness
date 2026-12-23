#!/usr/bin/env bash
# HARNESS-31: a story's full suite on a named commit, in a clean copy of its own, detached, so the checkout
# stays free for the next phase. Reached as `autopilot.sh suite ...`. Run afresh each time, as prepush-suite.sh is.
#
#   start COMMIT   make the copy, start the run, print what the story's STATE row says (waits_for_run)
#   result COMMIT  exit 0 only when a run on exactly this commit passed; 1 not a pass, 2 no such commit, 3 still running
#   status         one line
#   stop           end the run that is going; it is not a pass
#
# The run is the product's suite command, from the harness.toml of the commit, so it goes through the product's
# memory guard and takes the box's one-suite lock. One run at a time here too: the lock below is held by the
# run for its whole life, so nobody replaces the copy under it. For each commit, in runs/suite/:
# <sha>.result (written whole or not at all), <sha>.done (there once the run has ended) and <sha>.log.
set -u
AP=$(dirname "$(readlink -f "$0")")
REPO=${AUTOPILOT_REPO:-/home/coder/project/StockAgent}
RUNS=$AP/runs/suite
LOCK=$RUNS/lock          # holds "pid sha date time" of the run that holds it

busy() { [ -e "$LOCK" ] && ! flock -n -s "$LOCK" true 2>/dev/null; }
field() { sed -n "s/^$2 //p" "$1" 2>/dev/null; }
commit_of() { git -C "$REPO" rev-parse -q --verify "$1^{commit}" 2>/dev/null; }
record() {  # $1 sha, $2 state, $3 what happened, then more lines. Fails, leaving the old record, if unwritable.
  local f=$RUNS/$1.result text
  text=$(printf 'commit %s\nstate %s\nsaid %s\n' "$1" "$2" "$3"; shift 3; [ $# = 0 ] || printf '%s\n' "$@")
  printf '%s\n' "$text" > "$f.part" && mv -f "$f.part" "$f" || { rm -f "$f.part"; return 1; }
}

case "${1:-}" in
  start)
    [ -n "${2:-}" ] || { echo "suite start <commit>"; exit 1; }
    sha=$(commit_of "$2") || { echo "suite not started: there is no commit '$2' in $REPO"; exit 2; }
    said=$("$AP/autopilot.sh" check) || { echo "suite not started: $said"; exit 1; }
    cfg=$(python3 -I "$AP/config.py" "$REPO" "$AP" "$sha") || { echo "suite not started: $cfg"; exit 1; }
    eval "$cfg"
    mkdir -p "$RUNS" && exec {lock}>>"$LOCK" || { echo "suite not started: $RUNS cannot be written"; exit 1; }
    flock -w 2 "$lock" || { read -r _ on since < "$LOCK"
      echo "suite not started: one is already running, on ${on:0:7} since $since. One at a time: wait for it, or autopilot.sh suite stop."; exit 1; }
    since=$(TZ="$CFG_ZONE" date '+%F %H:%M')
    echo "$$ $sha $since" > "$LOCK" ||    # who holds it while the copy is made
      { echo "suite not started: $LOCK cannot be written (full disk?)"; exit 1; }
    rm -f "$RUNS/$sha.done" || { echo "suite not started: $RUNS/$sha.done cannot be removed"; exit 1; }
    copy=$("$AP/autopilot.sh" _storycopy "$sha" {lock}>&-) || { echo "suite not started: the clean copy could not be made ($copy)"; exit 1; }
    record "$sha" running "no verdict yet" "started $since" ||
      { echo "suite not started: the record $RUNS/$sha.result cannot be written (full disk?)"; exit 1; }
    # A session of its own, so the end of the phase that started it (its tmux window) does not end it. Every
    # signal back to its default, as in the checkout; the marker tells context_budget.py not to wait for it.
    AUTOPILOT_DETACHED_RUN=1 AUTOPILOT_REPO="$REPO" env --default-signal setsid -f "$AP/story-suite.sh" _run "$sha" "$copy" \
      </dev/null >"$RUNS/$sha.log" 2>&1
    for _ in $(seq 1 100); do read -r pid _ < "$LOCK"; [ "$pid" = "$$" ] || break; /bin/sleep 0.1; done    # its own line
    [ "$pid" != "$$" ] || { record "$sha" failed "the run did not start"; echo "suite not started: see $RUNS/$sha.log"; exit 1; }
    # The guard refuses a box that is taken at once: said now, so no phase hands over to a run that never was.
    for _ in $(seq 1 50); do [ -e "$RUNS/$sha.done" ] && break; /bin/sleep 0.1; done
    ! grep -q '^said it did not run' "$RUNS/$sha.result" 2>/dev/null ||
      { echo "suite not started: $(field "$RUNS/$sha.result" said). Start it when that run has ended."; exit 1; }
    ahead_of_it=0; flock -n -s "$AP/flags/push.lock" true 2>/dev/null || ahead_of_it=$CFG_SUITE_TIMEOUT   # a push's suite first
    look=$(TZ="$CFG_ZONE" date -d "+$((ahead_of_it + CFG_SUITE_TIMEOUT + 600)) seconds" '+%F %H:%M')
    echo "suite started on $sha in $copy"
    echo "its output: $RUNS/$sha.log · its verdict: autopilot.sh suite result $sha"
    echo "waits_for_run: {\"done_file\": \"$RUNS/$sha.done\", \"look_at\": \"$look\"}" ;;

  _run)                        # the run itself, detached; holds the lock `start` took
    sha=$2 copy=$3
    started=$(field "$RUNS/$sha.result" started)
    stopped="" child="" rc=1 counts=()
    trap 'stopped=1; [ -z "$child" ] || kill -TERM "$child" 2>/dev/null' TERM INT HUP
    finish() {  # $1 passed or failed, $2 what happened
      record "$sha" "$1" "$2" "started $started" "ended $(TZ="${CFG_ZONE:-UTC}" date '+%F %H:%M %Z')" ${counts[@]+"${counts[@]}"} ||
        echo "the verdict ($1: $2) could not be written to $RUNS (full disk?): this run counts as not passed"
      : > "$RUNS/$sha.done" || echo "$RUNS/$sha.done could not be written"
      exit 0
    }
    echo "$$ $sha $started" > "$LOCK" || finish failed "it did not run: $LOCK cannot be written (full disk?)"
    wait_child() {  # waits for $child, also past a signal the trap took; sets rc
      [ -z "$stopped" ] || kill -TERM "$child" 2>/dev/null
      wait "$child"; rc=$?
      while kill -0 "$child" 2>/dev/null; do wait "$child"; rc=$?; done
    }
    cd "$copy" || finish failed "the copy $copy is not there"
    cfg=$(python3 -I "$AP/config.py" "$copy" "$AP" "$sha") || finish failed "$cfg"
    eval "$cfg"
    [ -z "$CFG_SUITE_LOG" ] || CFG_SUITE+=(--log "$REPO/$CFG_SUITE_LOG")   # the repository's own, as the push's
    # One full suite at a time: while the runner tests a push, this run waits for it, not the runner for this one.
    if [ -z "$stopped" ] && ! flock -n -s "$AP/flags/push.lock" true 2>/dev/null; then
      echo "waiting for the push's suite to end"
      flock -s -w 10800 "$AP/flags/push.lock" true & child=$!
      wait_child
      [ "$rc" = 0 ] || [ -n "$stopped" ] || finish failed "it did not run: the push's suite did not end in 3 h"
    fi
    if [ -z "$stopped" ]; then
      env --default-signal=INT,QUIT timeout -k 60 "$CFG_SUITE_TIMEOUT" "${CFG_SUITE[@]}" &
      child=$!
      wait_child
    fi
    cd /
    while IFS= read -r line; do counts+=("counts $line"); done < <(grep -aE '^(=+ )?[0-9]+ [a-z]+(, [0-9]+ [a-z]+)* in [0-9.]+s' "$RUNS/$sha.log")
    [ -z "$stopped" ] || finish failed "stopped before it ended (suite stop, stop now or a signal)"
    case "$rc" in
      0) ;;
      1) finish failed "the suite failed (exit 1)" ;;
      6) finish failed "it did not run: another guarded run held the box (exit 6)" ;;
      124|137) finish failed "it did not end: killed, or over its time limit of $CFG_SUITE_TIMEOUT s (exit $rc)" ;;
      *) finish failed "the suite did not pass (exit $rc); the output says why" ;;
    esac
    # A pass counts only when the copy still is that commit, and the box saw nothing go wrong meanwhile.
    [ "$(git -C "$copy" rev-parse HEAD 2>/dev/null)" = "$sha" ] && git -C "$copy" diff --quiet HEAD 2>/dev/null &&
      [ -n "$(commit_of "$sha")" ] ||
      finish failed "the copy no longer holds commit ${sha:0:7} as it was: its files or its HEAD changed, or it is gone"
    "$AP/autopilot.sh" check || finish failed "the box restarted or ran short of memory meanwhile (autopilot.sh status): not counted"
    finish passed "the suite passed" ;;

  result)
    [ -n "${2:-}" ] || { echo "suite result <commit>"; exit 1; }
    sha=$(commit_of "$2") || { echo "no result counts: there is no commit '$2' in $REPO (gone, or mistyped)"; exit 2; }
    f=$RUNS/$sha.result
    [ -f "$f" ] || { echo "no suite run on ${sha:0:7} in a clean copy: nothing counts for it ($sha)"; exit 1; }
    [ "$(field "$f" commit)" = "$sha" ] || { echo "$f does not name $sha: not a pass"; exit 1; }
    state=$(field "$f" state)
    if [ "$state" = running ]; then
      on=""; ! busy || read -r _ on _ < "$LOCK"
      [ "$on" = "$sha" ] && { echo "suite on $sha: still running since $(field "$f" started); output $RUNS/$sha.log"; exit 3; }
      state=$(field "$f" state)                 # it may have ended between the two looks
      [ "$state" != running ] || { echo "suite on $sha: NOT a pass: cut off before it wrote a verdict (killed, a box restart or a full disk). Output: $RUNS/$sha.log"; exit 1; }
    fi
    [ "$state" = passed ] && word=passed || word="NOT a pass"
    echo "suite on $sha: $word: $(field "$f" said) (started $(field "$f" started), ended $(field "$f" ended); output $RUNS/$sha.log)"
    field "$f" counts
    [ "$state" = passed ] ;;

  status)
    if busy; then
      read -r pid on since < "$LOCK"
      echo "story suite: running on ${on:0:7} since $since (pid $pid; output $RUNS/$on.log)"
    elif f=$(ls -t "$RUNS"/*.result 2>/dev/null | head -n 1) && [ -n "$f" ]; then
      sha=$(field "$f" commit); state=$(field "$f" state)
      [ "$state" != running ] || state="cut off, no verdict"
      echo "story suite: none running; last: $state on ${sha:0:7}"
    else echo "story suite: none run"; fi ;;

  stop)
    busy || { echo "no story suite is running"; exit 0; }
    read -r pid on _ < "$LOCK"
    case "$pid" in ''|*[!0-9]*|0|1) echo "the lock names no run ($LOCK); nothing was signalled"; exit 1 ;; esac   # 0 would be our own
    # the run is the leader of its own session: what is in it is its own, also after the leader has gone
    if grep -qa story-suite.sh "/proc/$pid/cmdline" 2>/dev/null; then kill -TERM "$pid"; fi
    for _ in $(seq 1 60); do busy || break; sleep 1; done
    if busy; then pkill -TERM -s "$pid"; sleep 10; fi
    if busy; then pkill -KILL -s "$pid"; sleep 2; fi
    busy && { echo "the story suite on ${on:0:7} could not be stopped (session $pid)"; exit 1; }
    echo "stopped the story suite on ${on:0:7}. Its record says:"
    AUTOPILOT_REPO="$REPO" "$AP/story-suite.sh" result "$on" | head -n 1 ;;

  *) sed -n '2,/^set -u/{/^#/p}' "$0" ;;
esac
