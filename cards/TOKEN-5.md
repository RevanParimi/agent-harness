# TOKEN-5: replay pilot - does a lean start change the agent's work? (H3 of the token study)

Owner, 7 Dec 2026: "I am okay with replay"; on its place in the queue: "I also take your suggestion on
where to put it, so go as per recommendation". Lane: light (autopilot tooling and runs in a scratch
copy; no buy, sell, size, grade, ledger, access or production change). Queue (owner, 7 Dec):
next, ahead of the reads due 8 Dec (those still run on their dates). Live phases start full meanwhile
(LEAN_START off); TOKEN-3's lean decision comes from this card. The first phase that
reads this copies it to docs/planning/PI-2026-09/stories/TOKEN-5.md and adds its STATE row. Every
decision below is agreed in advance: no step waits for the owner.

## Why

The study (/home/coder/project/paper/token-study/TOKEN-STUDY.md) shows the start part of the saving
directly: 12.2K or 25.1K tokens fewer per call (sections 6.1 and 7, H1 and H2). It cannot show H3: that a
lean start leaves the agent's task work W and its quality unchanged. Different stories cannot be
compared, so the replay builds the same story several times from the same commit, lean and full.
TOKEN-3's A/B by queue order needs 4 accepted stories per side and still mixes story kinds; the replay
gives TOKEN-3 a fair comparison of the task part.

## Steps

1. **Write the plan down before any run.** Hypotheses H3, the margin (log 1.20), the pass rule, the
   exclusion rules and the balanced order of runs (seed written down) go into the receipt, with a commit
   hash as timestamp. Nothing below changes after the first run.
   The order is balanced (owner, 7 Dec): each story runs lean, full, full, lean or full, lean, lean,
   full, alternating between stories, the first drawn at random (study 8.2a).
2. **Replay harness** (autopilot/, with tests). One replay run = one fresh session, run by the runner in
   a phase slot (one at a time; never with a phase, a suite or a push):
   - a scratch clone outside /home/coder/project at the story's parent commit, its remote removed;
     the session also has `git push` and `railway` refused (--disallowedTools); no production access;
   - the tests the story's real commit added are held back from the clone, and added after the run;
   - the same model, effort and settings as an autopilot phase; only the start type differs
     (LEAN_ARGS and the lean settings, or the full start);
   - input: the story's card and "build this story in this copy; commit locally; do not push";
   - afterwards: split.py's measures (n, S, W, R, output; the level full-L or full-H), subagent tokens
     added to R, missing-tool errors, the held-back tests (pass or fail), the guards; then the clone is
     deleted.
   Check the harness once on the smallest story before the pilot; that run does not count.
3. **Pilot: 3 stories x 4 runs = 12 runs.** FIX-046, FIX-051, FIX-053 (accepted, single-session, with
   tests of their own); per story 2 lean and 2 full, in the balanced order of step 1;
   each run records whether its start was warm or cold in the cache (call 1: cache read above 0).
   If one cannot be replayed
   (its parent commit no longer builds), take the next accepted single-session light story with tests
   and say why in the receipt.
4. **Measure σ and set N** (study section 8.4): σ = the pooled run-to-run standard deviation of log W
   within a story; N = 6.18 x σ² / 0.0091 (margin log 1.10), rounded up. The pilot's 3 stories count toward N.
   - N <= 3: decide now (step 5).
   - N > 3: the further N - 3 stories (chosen the same way) go into the queue as the next TOKEN-5 runs,
     at most 12 runs a night; decide when they are done. N above 23 (92 runs): stop, record that parity
     cannot be proven within the cap, and keep the full start (TOKEN-3 switches lean off).
5. **Decide by the rule below, without waiting,** and pass the result to TOKEN-3's decision as its
   evidence on task work and quality.
6. **Write the results into the study:** section 8 (σ, N, d per story with its interval, the decision),
   section 6.4 if multi-session runs show hand-overs, and the change log.

## Research extras (owner, 7 Dec: "be aggressive on the research side")

The runs exist anyway, so measure more from them, at no extra runs:
- **How much the agent varies:** σ of log W, of calls and of wall time per story, for full and lean
  alike. That is a property of the agent worth publishing on its own.
- **How differently it solves the same story:** per run, the files touched and the overlap of its
  changed lines with the real commit's; how often repeated runs agree with each other.
- **Where the tokens go, per run:** study's tools.py split (start, own output, file reads, ...),
  compared lean against full.
- **Cache:** warm or cold per run, and the price-weighted cost alongside tokens.
All go into the study (sections 6 and 8) with the scripts that produce them.

## Pass rule (fixed in step 1; the owner's priority, 7 Dec: parity first, savings second)

A run on the lean start must be indistinguishable from a run on the full start. When parity is not
proven, the full start is kept.
- Accuracy, hard gates (any one failure fails lean): in every story the held-back tests pass in at
  least as many lean runs as full runs, with no failure that happens only in lean runs; the guards pass
  in every lean run where they pass for that story's full runs; zero missing-tool errors and no failed
  ToolSearch for a removed tool.
- Efficiency, a 10% margin: the upper bound of the one-sided 95% confidence interval of the mean d
  (log W lean - log W full, per story) is below log 1.10; the mean calls and wall-clock time per run
  are not more than 10% above full.
Pass: H3 holds, and TOKEN-3 may keep LEAN_START on by its own rule. Fail, or σ too large to prove
within the cap: say so in the receipt and in the study; TOKEN-3 switches it off.

## Acceptance

- Tests for the harness: the clone has no remote and starts at the parent commit; the held-back tests
  are absent during the run and present after; a run is measured with split.py's counting; the clone
  is removed.
- The full guarded suite and the guards pass; no quality rule changes.
- The receipt holds the plan of step 1 with its hash, the 12 pilot rows, σ, N and the decision or the
  queued runs.
