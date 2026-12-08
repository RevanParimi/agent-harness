# TOKEN-3: cost per accepted story, and a smaller fixed start (lever A), tested A/B

Owner, 5 Dec 2026: "write them in stories"; "on test, don't wait for me for anything, it is all we decide
before we proceed"; accuracy and efficiency must not drop. Lane: light (autopilot tooling; no buy, sell,
size, grade, ledger or access change). Queue: after FIX-048 (end of P1 in the 5 Dec order), before SA-036.
The first phase that reads this copies it to docs/planning/PI-2026-09/stories/TOKEN-3.md and adds its
STATE row. Every decision below is pre-agreed: no step waits for the owner.

## Why (measured 5 Dec, once per model call)

- Per phase, TOKEN-1 and TOKEN-2 cut re-read 65% (median 25.8M on 1-3 Dec to 8.9M on 5 Dec).
- Per accepted decision-path story only ~30% (about 35M to about 24M): the 200K handover adds phases.
- Every phase starts at 44-49K tokens before it reads anything: ~9K are our files (CLAUDE.md, AGENTS.md,
  memory index, protocol), ~35-40K is Claude Code itself (system prompt, tool definitions, connector and
  plugin lists). Carried over ~64 calls that is ~2.8M per phase, ~8.5M of a 3-phase story.
- The 55M baseline of 3 Dec counted transcript lines (about double); compare only counts made once per call.

## Steps

1. **Per-story meter.** token_report.py adds up all phases of one story (implement, handover, review) and
   prints cost per accepted story with its size: files changed, lines changed, tests added. Keep the
   per-phase line. Backfill 1-5 Dec from the transcripts (the 5 Dec table is the check: FIX-037 37.2M,
   FIX-039 33.9M, FIX-040 33.6M, FIX-041 37.5M, FIX-050 12.7M, FIX-043 22.5M, FIX-045 27.4M, FIX-044 24.4M).
2. **Measure the fixed start (no change yet).** Two tiny sessions ("reply OK", the cheapest model): one as
   a phase starts today, one without the connectors and plugins phases never use (Gmail, Docs, Calendar,
   Drive, the engineering plugin; keep PushNotification and every tool the protocol names). Record both
   call-1 contexts. Use only switches the Claude CLI documents; write which one in the receipt.
   - If the difference is under 5K tokens, stop here: record it, lever A is not worth it, TOKEN-3 is done.
3. **Lever A, A/B.** One flag at the top of autopilot.sh (LEAN_START, default off). The runner sets it on
   for every other story in queue order (on, off, on, off), recorded per phase in the meter, until each
   side has 4 accepted stories. Count every "tool not found" or missing-tool error per phase.
4. **Decide by the rule below, without waiting:** pass, so LEAN_START stays on; or fail, so it goes off and
   the receipt says why.

## Pass rule (all must hold, or the lever is switched off)

- Cost per accepted story at least 10% lower on the "on" side, compared by size (per file changed).
- Fresh reviews: acceptance on the first review not lower; no more medium or high findings.
- The same tests and guards pass; tests added per story not lower; no story reopened.
- Zero missing-tool errors on the "on" side.

## Acceptance

- Tests for the per-story meter (a fake set of transcripts gives the right sum and size) and for the flag.
- The full guarded suite and the guards pass; no quality rule changes.
- The receipt holds the step 2 numbers, the A/B table and the decision.
