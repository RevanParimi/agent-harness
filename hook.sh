#!/usr/bin/env bash
# Hooks for autopilot sessions only (passed with --settings). Tells the runner when a turn ends,
# and why a turn stopped on an error.
AP=$(dirname "$(readlink -f "$0")")
F=$AP/flags
id=${AUTOPILOT_RUN_ID:-}
in=$(cat)
[ -n "$id" ] || exit 0
mkdir -p "$F" "$AP/runs"
case "${1:-}" in
  stop)
    t=$(jq -r '.transcript_path // empty' <<<"$in" 2>/dev/null)    # for the meter (TOKEN-2)
    [ -n "$t" ] && echo "$t" > "$AP/runs/$id.transcript"
    touch "$AP/runs/$id.stopped" ;;
  failure)
    err=$(jq -r '.error // "unknown"' <<<"$in" 2>/dev/null || echo unknown)
    case "$err" in
      rate_limit) echo "$err" > "$F/limit" ;;
      authentication_failed|oauth_org_not_allowed|account_on_hold|verification_required|billing_error)
                  echo "$err" > "$F/auth" ;;
      *)          echo "$err" > "$F/retry" ;;
    esac
    echo "$(TZ=Asia/Kolkata date '+%F %H:%M') IST  hook: $id stopped on '$err'" >> "$AP/autopilot.log" ;;
esac
exit 0
