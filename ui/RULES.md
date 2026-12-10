# The Tonight page's data: how a row becomes what the page shows

`night.py` reads the harness log (`../logs/harness.db`, see `../LOGGING.md`) read-only and prints one night:

    python3 ui/night.py --night 2027-03-10

The code and this file change together. Tests: `python3 -m unittest tests.test_ui_night` (an invented database).

## The night
18:00 to 08:00 IST (the log is in UTC). A session belongs to the night its phase **started** in; one that starts
between 08:00 and 18:00 belongs to no night. Times in the JSON are minutes after 18:00. "Tonight" asked for in
the daytime is the night that just ended. `earlier` and `later` name the nearest nights that have a session.

## Sessions and numbers
One session per row of `phases`, joined to its `sessions` row. `totals.no_session` counts phases with none.
`cost_usd` is the session's own total and already includes its subagents; it is empty while the session runs
(`totals.no_cost` counts finished ones without it). `peak_context` and `tool_calls` come from the same row.
`context` is each call's whole input (new, cache read, cache written), thinned to 40 points, peaks kept.

## The phase's summary
The newest `summaries` row with the phase's run id, leaving out hand-written ones (a title with a `manual` part,
or just `autopilot`). A title reads `TASK · step · lane · state`. The note is the first bullet of "What I did"
that does not open with "Box check" or "Phase brief" (unless there is no other).

## Kind of work (first that fits)
| Kind | When |
|---|---|
| review | the **step** begins with "review", "fresh review" or "second fresh review" |
| build | the step says implement, build, finish, fix, tests, design, replay, bench or analysis |
| care (upkeep) | the task or step says records, watch, triage, read, probe or status; or the phase is a triage phase |
| build | the title names a task id |
| not recorded | anything else, and a phase with no summary |

## Result of the session (first that fits)
| Result | When |
|---|---|
| running | no status, the session's cost not yet written, and no phase has started since |
| failed | `BLOCKED`, `INTERRUPTED`, or no status and not running (it died without a word) |
| needs you | `NEEDS_OWNER`, or `NOTHING_LEFT` (nothing can proceed without the owner) |
| handed over | `NEEDS_OPUS` (a handover to Opus, not a failure) or `STOPPED` (the owner stopped it, or the sign-in failed) |
| sent back | a review whose state says changes requested, sent back, not accepted or rejected |
| handed over | the state says handed over, in progress, or not yet accepted/committed/finished; or the step says "handed over" |
| needs you | the state says blocked or waiting, and then "you", "your" or "the owner" |
| completed | otherwise |

`finished` is about the task, not the session: completed **and** the state starts with "done" or "accepted" and
mentions no review. A build that waits for its review is a completed session of an unfinished task. So is one
part of a task: a task or step naming a slice, stage, step, part or phase with a number or a capital letter
("step B") finishes nothing, unless it is the last ("slice 4 of 4").

A phase with no summary shows what its status word says (`DONE` is "completed") and no task or kind. That is
every phase before 5 Dec 2026, when summaries began to carry the run id.

A `NEEDS_OPUS` session writes no summary. It takes the task and kind of the session that started within 10
minutes after it ended (the runner restarts the same phase on Opus), and carries `to_opus: true`.

## Needs you
The "Needs you" part of a summary, unless it starts with "nothing" or "none". It shows on the night of the phase
that asked; a phase of the daytime counts to the night that had just ended. It is **settled**, and disappears, once any later summary of the same task has its own "Needs you"
part (nothing, or a newer question): a hand-written one counts too. A task is its id (`WEB-41 (stage 2)` is
`WEB-41`, and so is `triage + WEB-41`; its watch `WEB-41-W1` is a task of its own). Not covered: an answer that no later summary of that task records; the question stays on that night.

## Pushes and usage-limit pauses
From the runner's lines in `events`. A push runs from "push: full suite on …" (at most 90 minutes before) to
"pushed N commit(s)". Repeated "usage limit" retries (at most 45 minutes apart) are one pause, ending when a
phase starts, or 30 minutes after the last retry (the runner writes no line when it resumes a phase). The collector runs every 30 minutes, so the newest lines can be missing:
`collected_at` says how fresh the night is.

## For the page
A session's `end` and its context minutes can pass 840 (it ran past 08:00): the page clips them for drawing
and for "time worked", and says the real length and end in words. A session that began before 18:00 is on no
night, even if it ran into one.

## What the page says (`web/logic.js`, tests `tests/test_ui_page.py`)
- **A task** is every session of one task id on this night. It is **finished** if one of them finished it and no
  later one was sent back, failed or needs the owner. A session with no task recorded counts as a session only.
- **Headline:** tasks finished, sessions failed, questions waiting. "New question" and "Nothing new needs you":
  only questions asked on this night are counted; earlier ones stay on their own night.
- **Time worked** is the time any session was running (overlaps once), as a share of the night, or of the hours
  gone while it runs. **Reviews accepted** counts only reviews that gave a verdict (completed or sent back).
- **Cost** leaves out running sessions and those with none recorded, and says how many.
- **The chart** draws no bar for a figure that was not recorded, and says how many have none.
- **"Running"** is as of the log's last reading, up to half an hour old, and says that time.

## Left out
The mock-up's step strip (Read, Plan, Write, Test) and its A/B choice: the log does not hold them. Task titles in
plain words are not in the log either; the page has the task id, the step and the note.
