# TOKEN-2: hand over at a context budget, and meter every phase

Owner, 5 Dec 2026: "Yes go ahead" (after the TOKEN-2 proposal). Lane: light (operations; no buy, sell,
size, grade, ledger or access change). Queue: right after FIX-050, before the P1 fixes (CLAUDE.md §9,
5 Dec order). The first phase that reads this copies the card to docs/planning/PI-2026-09/stories/TOKEN-2.md
and adds its STATE row. It is autopilot tooling for StockAgent, like TOKEN-1, and also the first working
proof for the owner's harness product (devops-product/docs/VISION-NOTES.md, build path steps 1 and 4).

## Why (measured)

Cost grows with calls x context. 3 Dec baseline: 259 calls, 355K peak, 55M re-read per phase. After TOKEN-1
(3 phases, 4-5 Dec): 187 calls, 304K peak, 40M re-read. Phases spend most of their tokens in the late,
large-context part. About 90 phases are ahead (5 Dec estimate).

## Steps

1. **Meter every phase.** At each phase end the runner records one line in autopilot.log and the phase's
   SESSION_LOG entry: model calls, peak context, tokens re-read, output tokens (counts only, from that
   phase's own transcript in the account's config folder; reuse autopilot/token_report.py). `autopilot.sh
   status` shows the last phases' numbers.
2. **Handover at a budget.** A setting at the top of autopilot.sh (CONTEXT_BUDGET, default 200000 tokens).
   When a phase's context passes it (e.g. a PostToolUse hook in autopilot/settings.json reading the
   transcript's latest usage), the phase is told once: finish the current step, commit or save what is
   done, write the next step into the records (STATE next_phase, HANDOFF or the receipt), then end with
   DONE. The runner then opens a fresh phase that resumes from the records.
   - Never interrupt mid-commit, mid-merge, mid-push or mid-suite; the message waits for the step to end.
   - A fresh review that hands over stays independent: the next session is again not the implementer.
   - Uncommitted work on a story branch stays in the tree and is named in the records.

## Acceptance

- Tests for the hook and the meter (a fake transcript over and under budget; the message fires once).
- A handover test: a phase cut by the budget mid-story; the next phase resumes with nothing lost or redone.
- The full guarded suite and the guards pass; no quality rule changes.
- After 5 phases: token_report.py compared with TOKEN-1's numbers (187 / 304K / 40M) in the receipt.
  Target: re-read per phase down a further 25-35%, first-try acceptance not down.
