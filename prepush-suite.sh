#!/usr/bin/env bash
# The test run the autopilot makes before it pushes. Runs in the repository; non-zero holds the push.
# autopilot.sh runs this file afresh each time, so a change here also reaches a runner that is
# already going. First and last it asks whether the box's events allow a push (OPS-004): a restart,
# an out-of-memory kill or a memory anomaly the owner has not seen exits 90, and the reason is above.
# The run is StockAgent's memory guard (scripts/ci/guarded_suite.py): the tests in two steps,
# stopped over 2,400 MB anon. `timeout` is only the backstop behind the guard's own 5,400 s limit.
# One guarded run at a time on the box (HARNESS-1): exit 6 means another held it and nothing ran.
AP=$(dirname "$(readlink -f "$0")")
"$AP/autopilot.sh" check || exit 90
# No fix goes out without a test that fails without it (owner, 10 Dec 2026; proof.py). Exit 7 holds
# the push, and the owner's inbox then asks the next phase for the missing test.
if [ -f "$AP/proof.py" ]; then python3 -I "$AP/proof.py" --inbox origin/main..main || exit 7; fi
timeout -k 60 5700 .stockai/bin/python scripts/ci/guarded_suite.py
rc=$?
"$AP/autopilot.sh" check || exit 90
exit "$rc"
