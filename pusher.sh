#!/usr/bin/env bash
# The push runner (owner, 1 Jan 2027: "you should not ask any users on these things"). Tested commits go out in
# the next window by themselves, with no phase, no session and no tokens. It lives in tmux `pusher`; autopilot.sh
# starts it at `page` (which the box's boot script runs), before each phase, at `push`, and once a day from evening.py. Every look is a fresh
# autopilot.sh, so new code needs no restart. `autopilot.sh push off` holds the pushes, `push on` lets them go.
AP=$(dirname "$(readlink -f "$0")")
while :; do
  "$AP/autopilot.sh" _push_look >/dev/null 2>&1
  sleep 300
done
