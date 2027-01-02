#!/usr/bin/env bash
# The test run the autopilot makes before it pushes; non-zero holds the push. Runs in the folder it is
# started in: the runner's clean copy of main (HARNESS-16), or the repository itself the old way. All
# three checks below are about the commit checked out there, by its hash: a branch name could move.
# autopilot.sh runs this file afresh each time, so a change here also reaches a runner that is
# already going. First and last it asks whether the box's events allow a push (OPS-004): a restart,
# an out-of-memory kill or a memory anomaly the owner has not seen exits 90, and the reason is above.
# The run is the product's suite command, from the harness.toml of the commit being tested (HARNESS-10).
# StockAgent's is its memory guard (scripts/ci/guarded_suite.py): the tests in two steps, stopped over
# 2,400 MB anon, and its timeout_s is only the backstop behind the guard's own 5,400 s limit.
# One guarded run at a time on the box (HARNESS-1): exit 6 means another held it and nothing ran.
AP=$(dirname "$(readlink -f "$0")")
"$AP/autopilot.sh" check || exit 90
# The proof below runs tests, so nothing starts beside a guarded run of the product's (HARNESS-34: a daytime
# window can fall inside another session's suite). The lock is the guard's (guarded_suite.py DEFAULT_LOCK).
LOCK=$HOME/.cache/stockagent-guarded-suite.lock
# It is held for the whole proof, not only looked at: on 31 Dec 2026 another run began beside an 18-minute proof,
# two browser tests ran out of time, and a good push was held. The suite below takes it again by itself.
mkdir -p "${LOCK%/*}"
exec 9<>"$LOCK"
flock -w 2 9 || { echo "another guarded run holds the box; nothing ran" >&2; exit 6; }   # 2 s: a look at the lock is no run
: > "$LOCK"; printf '{"what": "the proof before a push", "pid": %s, "repo": "%s", "since": "%s"}' "$$" "$PWD" "$(TZ=Asia/Kolkata date +%FT%T+05:30)" >&9
SHA=$(git rev-parse --verify -q 'HEAD^{commit}') || { echo "no commit is checked out in $PWD; push held" >&2; exit 1; }
# Exit 9: harness.toml of this commit is missing or bad, so there is no suite to run.
CFG=$(python3 -I "$AP/config.py" "$PWD" "$AP" "$SHA") || { printf '%s\npush held\n' "$CFG" >&2; exit 9; }
eval "$CFG"
# The notes' own checks first: they take a second, and the suite finds the same fault only after half an hour
# (30 Dec 2026: a resume file over its 2 KB cost a push its window). Standard library only; a product without them has none.
# check_reviewed_code.py (HARNESS-42) only reports until its own date, then holds the push here.
for check in scripts/ci/check_resume.py scripts/ci/check_handoff_size.py scripts/ci/check_reviewed_code.py; do
  [ ! -f "$check" ] || python3 -I "$check" || { echo "a note fails its own check ($check, above); the suite did not run, push held" >&2; exit 1; }
done
# CI's other document steps (HARNESS-43; 2 Jan 2027: one broken link, CI red, the deployment skipped). They need the
# product's packages, so its own Python runs them (harness.toml). Only a failing one is printed: its end says why.
for check in scripts/docs/check_kt_docs.py scripts/ci/check_watches.py tools/architecture_map/model/check.py; do
  [ ! -f "$check" ] || said=$("$CFG_PYTHON" -I "$check" 2>&1) ||
    { tail -n 30 <<<"$said" >&2; echo "a document fails CI's check ($check, above); the suite did not run, push held" >&2; exit 1; }
done
# No fix or story change goes out without a test that fails without it (owner, 10 Dec 2026; HARNESS-6; proof.py). Exit 7 holds
# the push, and the owner's inbox then asks the next phase for the missing test.
if [ -f "$AP/proof.py" ]; then python3 -I "$AP/proof.py" --inbox "origin/main..$SHA" 9>&- || exit 7; fi
exec 9>&-                # the guard takes the box by itself; whoever comes between: exit 6, and the proof is kept
# No secret leaves the box (HARNESS-15): the commits to push are read once more, whatever hook made them.
# A hit exits 8, holds the push, and puts one line in the owner's inbox (never the value).
# 8 = held: a hit, a hook or the ignore file that is not as committed, or a scan that could not run (then no INBOX line).
if [ -f "$AP/scan_secrets.py" ]; then
  # a runner that started before the hooks existed never installed them: the gate does (idempotent)
  "$AP/autopilot.sh" secretscan install
  python3 -I "$AP/scan_secrets.py" --integrity --expect-hooks --repo "$PWD" || { echo "secret scan: the hooks or the ignore file are not as committed; push held" >&2; exit 8; }
  python3 -I "$AP/scan_secrets.py" --inbox --range "origin/main..$SHA"; src=$?
  if [ "$src" != 0 ]; then
    [ "$src" = 1 ] || echo "secret scan: could not run (exit $src); push held" >&2
    exit 8
  fi
elif [ -d "$AP/githooks" ] || git -C "$AP" cat-file -e HEAD:scan_secrets.py 2>/dev/null; then
  echo "secret scan: scan_secrets.py is missing while the hooks or the committed scanner exist; push held" >&2
  exit 8
fi
# The guard's log stays the repository's own, wherever the suite runs: the copy is made new for each push.
MAIN=$(dirname "$(git rev-parse --path-format=absolute --git-common-dir)")
[ -z "$CFG_SUITE_LOG" ] || CFG_SUITE+=(--log "$MAIN/$CFG_SUITE_LOG")
# CI-1's trial: GitHub is given the same commit on a branch of its own, after the secret scan above, and the box's
# verdict is noted beside it (the product's scripts/ci/ci_trial.py; a product without it has no trial). Neither step
# can hold a push or change the suite's verdict.
[ ! -f scripts/ci/ci_trial.py ] || timeout 90 python3 -I scripts/ci/ci_trial.py start "$SHA" || true
timeout -k 60 "$CFG_SUITE_TIMEOUT" "${CFG_SUITE[@]}"
rc=$?
[ ! -f scripts/ci/ci_trial.py ] || timeout 60 python3 -I scripts/ci/ci_trial.py box "$SHA" "$rc" "$CFG_STATE_DIR/last_suite.log" || true
"$AP/autopilot.sh" check || exit 90
exit "$rc"
