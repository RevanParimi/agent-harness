**PARKED (owner, 7 Dec 2026): parity first, savings second.** A few percent is not worth any risk of a
visible difference, so this card is not queued. Its replay would cost about 100M tokens to protect a
saving of about 0.47M per session. Kept as a record of the finding (study 6.6).

# TOKEN-6: trim the unused part of the lean start (lever A2), tested like TOKEN-5

Owner, 7 Dec 2026, on the 14K-per-call trim: "I don't want to lose any accuracy or efficiency without
knowing what it is ... I take your expertise." Lane: light (autopilot start settings only). Queue:
right after TOKEN-5 is decided, and only if lean passed there (one lever at a time, so the effects do
not mix). The first phase that reads this copies it to docs/planning/PI-2026-09/stories/TOKEN-6.md and
adds its STATE row. Every decision below is agreed in advance: no step waits for the owner.

## Why

The study (paper/token-study/TOKEN-STUDY.md, 6.6) shows that even the lean start carries about 14K
tokens per call that the autopilot hardly uses. Only part of it should go:

| Part | Tokens per call | Uses in 196 sessions | This card |
|---|---|---|---|
| AskUserQuestion, ScheduleWakeup, ReportFindings | 4.4K | 0, 1, 0 | remove (--disallowedTools, as for Artifact) |
| The 14 claude.ai skills (anthropic-skills: Word, PowerPoint, browsers, ...) | 3.4K | 0 | remove, only with a switch Claude Code documents; if there is none, skip this part and say so |
| SendFeedback | 1.9K | 9 | keep: the phases' channel for reporting Claude Code bugs |
| Skills built into Claude Code | 2.6K | 0 | keep: no documented switch |
| tool-radar, dataviz and 2 others | 1.0K | 3 | keep: used |

Expected: about 7.8K fewer per call, about 0.47M tokens per 60-call session (about 6%).

## Steps

1. **Before any change, measure H1 and H2.** Record the start at call 2 for two short sessions, one
   as lean starts now and one trimmed, and say which switch was used. If the trimmed start is less
   than 3K smaller, stop: TOKEN-6 is done, and the receipt says why.
2. **Check for missing tools.** Look for any use of the removed tools and skills since the study's
   count (196 sessions, 7 Dec). A use since then that the autopilot needed stops the card for that
   part.
3. **Replay with TOKEN-5's harness, balanced order,** lean against lean-trimmed: 3 stories x 4 runs.
   If TOKEN-5 found σ of 0.15 or less, the pilot is enough. Otherwise add stories by the study's
   formula (8.4), with the same cap.
4. **Decide by TOKEN-5's pass rule** (task work at most 20% more, held-back tests and guards no worse,
   zero missing-tool errors) **without waiting.** Pass: the trim goes into LEAN_ARGS and the lean
   settings. Fail: it stays out, and the receipt says why.
5. **Update the study:** section 6.6 with the measured start, plus the change log.

## Acceptance

- Tests: the trimmed start's arguments are as listed; a phase can still use SendFeedback, the
  built-in skills and tool-radar.
- The full guarded suite and the guards pass; no quality rule changes.
- The receipt holds the numbers from steps 1 and 2, the replay rows and the decision.
