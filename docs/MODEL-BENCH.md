# The model bench: which model for which job, tested on your own work

Design, 18 Dec 2026. **Not built as one feature yet**: its parts exist (listed at the end). Grew out
of EFF-50 (half the cost per accepted story, at equal quality) and HARNESS-20 (the check-only test).

## What it is for

A new model arrives (say Sonnet 5.6), or a cheap one (Haiku 5.5) may be good enough for some jobs.
Today the choice rests on public leaderboards or a hunch. The bench answers it on **this project's own
past work**, in scratch copies, before anything changes:

> Can model B do job X as well as model A, and what does it cost per accepted result?

It runs **when the owner asks**, not on a schedule:

    bench compare --job checker --a opus-5.5 --b sonnet-5.6 --level 1      (proposed command)

## The jobs a model can hold

```
a story
├── builder    writes the change                    today: Sonnet (light), Opus (decision path)
├── checker    reviews the builder's change         today: Opus at xhigh
├── reviewer   fresh-session review before merge    today: Opus
└── small jobs triage of errors, grouping logs,     candidates for a cheap model (Haiku)
               summaries, document checks
```

Each job is tested on its own. A model that passes as a checker has not passed as a builder.

## How a comparison runs

```
1. Pick the question: one job, two arms (A = today, B = the candidate). Change ONE thing:
   same harness to compare models, same model to compare harness changes.
2. Write the pass rule BEFORE any run, e.g. "B catches every fault A catches, and costs
   at least 10% less, with no rule breach".
3. Tasks come from the project's own accepted history:
   ├── planted faults: a real past fix, undone in one or two lines (the bug comes back)
   ├── hidden tests: the tests that came with the fix, kept from the model
   └── whole stories: the original request, replayed from the commit before it
4. Run both arms on every task, in scratch copies (never the real checkout, never production).
5. A blind grader, who does not know which arm wrote a report, scores each one.
6. Every planned run finishes. A run lost to a usage limit is run again, not dropped.
   A paid run stops at 3x its estimate.
7. Report: caught / missed per arm, cost per accepted result (tokens and dollars apart),
   the pass rule's verdict. Disagreements on a task are run twice more on both arms.
8. On a pass: switch, with a way back, and keep the old setup on every fifth story
   as a watch on quality (a small bench cannot rule out a modest rise in misses).
```

## Three levels, cheapest first

| Level | What runs | Cost per run (measured, Dec 2026, API prices) | Use it for |
|---|---|---|---|
| 1. Check only | the checker on a finished change with a planted fault | about $1 to $4 | checker and reviewer models; check-side harness changes |
| 2. Whole story | build, check, fix, review, on a replayed story | about $6 to $12 | builder models; the full cost per accepted story |
| 3. Outside comparison | one product built from one description by several tools | not measured | comparing with other products |

Start at level 1. Go to level 2 only for what level 1 cannot answer (a builder, or the full cost).
A level 1 pass is then taken as known, so level 2 tests fewer things and needs fewer runs.

## Example: a new Sonnet, and how far Haiku can go

```
Sonnet 5.6 arrives
├── level 1: Sonnet 5.6 as checker vs Opus 5.5 as checker, 16 planted faults, 32 runs
│   └── pass?  ── no ──► stays a builder; nothing changes
│        yes
├── level 2: stories built by Sonnet 5.6 and checked by Sonnet 5.6 vs today
│   └── pass?  ── yes ─► switch the checker, keep Opus on every fifth story
│
Haiku 5.5
├── level 1 on small jobs only: triage, log grouping, summaries
│   (graded against today's output on the same inputs)
└── never a builder, checker or reviewer on the decision path without passing its own test
```

## What we learned so far (HARNESS-20, 18 Dec 2026, 11 of 16 faults, measured)

- Same model (Opus at xhigh) on both arms. The candidate check starts from a prepared brief (the
  card, the diff, the test results, the callers) instead of finding them itself.
- Both arms caught all 11 faults so far. The brief arm cost about $1.93 a run against $3.00.
- Not final: 5 faults remain, and the pass rule is read only when every planned run has finished.

## Why this is not common (to our knowledge, Dec 2026)

Parts of it exist elsewhere: mutation testing (planting bugs to test tests) is decades old; teams
build private benchmarks from their own pull requests; planted-defect suites for AI reviewers have
been proposed. What we have not seen in a coding-agent product is the combination:

- tasks drawn from the project's own accepted history, with planted faults from its real past fixes;
- a model chosen **per job** (builder, checker, reviewer, small jobs), not one model for everything;
- cost per **accepted** result, both arms run, the pass rule written before the run;
- a switch with a way back and a standing quality watch after it.

This is a reading of public sources, not a survey; it is not a claim of novelty.

## The parts that exist today (this repository)

| File | What it does |
|---|---|
| `bench_tasks.py` | the stories and the planted faults (a fault is a past fix undone) |
| `bench_run.py` | scratch copies, sessions, prices, the blind grader |
| `check_bench.py` | level 1 for the checker: arms T and K, the run order, the pass rule, the money stop |
| `replay.py` | replays a past story in a scratch copy |
| `token_report.py`, `logs/harness.db` | cost per story and per job, by model |

## What building the feature would take

1. Arms as data, not code: `{job, model, effort, harness options}` per arm, so a new model needs a
   line of configuration, not a new script.
2. One command for any job and level (above), reusing `bench_run.py` and `check_bench.py`.
3. A task list for small jobs (triage, summaries), with graded reference outputs.
4. A report in one shape for every comparison, kept beside its pass rule.
5. Its own tests, as every harness change has.

Public repository: no secret, production value or private data goes in tasks, reports or this file.
