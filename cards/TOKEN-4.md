# TOKEN-4: fewer handovers per story (lever C), tested A/B

Owner, 5 Dec 2026: same words as TOKEN-3 (decide by the pre-agreed rule, never wait; accuracy and
efficiency must not drop). Lane: light. Queue: right after TOKEN-3 is decided (one lever at a time, so the
effects do not mix). The first phase that reads this copies it to
docs/planning/PI-2026-09/stories/TOKEN-4.md and adds its STATE row.

## Why

At a 200K budget a decision-path story often runs 3 phases (implement, implement after a handover,
review), and each phase pays the fixed start again. At 250K many would run 2 phases: about 6M less per
story. The cost: a phase runs longer, so its context grows higher, and a model can be less sharp late in a
long context. Only a test shows which effect wins.

## Steps

1. **A/B.** CONTEXT_BUDGET 250000 for every other story in queue order, 200000 for the rest (with
   TOKEN-3's lever as TOKEN-3 decided it, the same on both sides), until each side has 4 accepted
   decision-path stories. The meter records the budget per phase.
2. **Decide by the rule below, without waiting.** Pass: the budget stays at 250000. Fail: back to 200000;
   the receipt says why.

## Pass rule (all must hold)

- Cost per accepted story at least 10% lower at 250K, compared by size (TOKEN-3's per-story meter).
- Fresh reviews: acceptance on the first review not lower; no more medium or high findings, also in the
  late part of a phase (findings on code written after 200K are listed apart).
- The same tests and guards pass; tests added per story not lower; no story reopened; no work lost.

## Acceptance

- The A/B table and the decision in the receipt; the full guarded suite and the guards pass.
