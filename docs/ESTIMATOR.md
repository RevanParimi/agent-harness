# The estimator's data (HARNESS-8)

## The hand check, and its pass line (written 24 Dec 2026, before any figure of the table was read)

Five finished tasks, of different kinds, checked against their transcripts. All must hold for each:
1. The four token counts and the units equal a separate SQL sum over the task's sessions, exactly.
2. Working time + waiting time = the time its sessions were open (their union), within 1 second.
3. Working time is within 15% of a second figure worked out another way: the client's own turn durations from the transcript
   (`system` lines of subtype `turn_duration`), with subagents and background runs added and the waits inside turns taken off by hand.
4. The sessions listed for the task are the ones the runner's or the lane's records and SESSION_LOG.md name, and no other task's.

**The pass line is failed.** Counts, units and the sessions of a task held in every check; working time did not, and the sum of the
times once missed by just over a second (the client writes lines after a last reply that the log does not keep). A task run by runner
phases without waits of its own making agreed closely; a task whose session slept on scripts or waiters could be far off, upwards. Use
**units** as the sure figure and working time as a rough one. The figures of each check are kept beside the real data, not here.

The second figure is weak in two places too: the client records no turn duration for a turn that a usage limit cut, and a background
run that first waits and then works has no split.

## The command

    python3 -B est_data.py --config <config.json>        # fills the est_* tables again; other tables are left alone

It reads `harness.db` read only, so what it holds is as fresh as the last `agentlog.py collect` (the runner does one every 30
minutes; `est_meta.log_collected` says when). About 30 seconds; the first time about 2.5 minutes, because every transcript is read once.

The config (JSON): `log`, `out`, `raw` (compressed transcript copies), `state_repo` and `state_file` (the planning state, read with
its git history), `state_ref` (the branch whose history gives the first size; without it, whatever is checked out; also read when
the state file is half written), `sizes` (a tab file of `task size written_at`, sizes given before the work), `runner_log`, `watches_others` (words
that show a command is watching another session), and `lanes`: one entry for each runner of its own, `{name, dir, list}` with
optional `task` (every session is this task), `prompt_task` (a pattern that reads the task from the session's prompt) and `cards`.
**A new lane needs an entry; runner phases and hand sessions are picked up by themselves.**

## Tables

| Table | One row for | Columns beside the key |
|---|---|---|
| `est_stories` | a task (a story, or a lane's step), and each kind of shared work (`shared:...`) | track, card, risk lane, finished, points (given before), points_now, points_before_start, model, effort (the ones carrying most units), sessions, calls, the five counts, units, first_at, last_at, the times, between_s, sum_job_working_s |
| `est_jobs` | a task and a job | the counts, units, calls, sessions, model, effort, first_at, last_at, the times |
| `est_job_models` | a task, job, model and effort | the counts, units, calls: what a price list is applied to |
| `est_sessions` | a session or a subagent | task, track, parent, model, effort, the counts, units, the times |
| `est_points`, `est_points_*`, `est_background`, `*_read`, `est_agents` | caches | first recorded size; when each background run ended; which call started each subagent |

**Counts:** `fresh_input`, `cache_write_5m`, `cache_write_1h` (the two are one cache-write figure at two prices), `cache_read`, `output`.
**Units:** fresh x 1 + 5-minute write x 1.25 + 1-hour write x 2 + read x 0.05 + output x 5, per million tokens.

## Which task a session belongs to

- A session named by hand: the config's `named`, `{session id: task}`, for one the log files under the wrong task (a review that printed another
  task's summary). It wins over every rule below.
- A runner phase: the id in its last summary header (`token_report.cost_stories`). A header that only SESSION_LOG stamped on it by
  time, and that names a lane's task, is not believed.
- A lane session: the task its prompt names; else the first listed task its answers name, newest first; else the one its commands name most.
- A hand session: the id in its header, only when no phase and no lane worked that task; else shared work.
- A subagent: its parent's. Its effort is its own where the log has one, else its parent's.
- Which `Agent` call started a subagent: the call id in the client's `.meta.json` beside its transcript; without that file, the
  nearest call before it (two started at once can then be swapped).

## Jobs

Each model call is in exactly one job, so the jobs of a task add up to the task.

| Job | Calls |
|---|---|
| start | the first call of every session and subagent |
| plan | before the task's first edit of a deliverable (code, design, test; not a planning record or a scratch file) |
| build | from that edit on |
| check | a subagent that checks (the `checker` agent, or one asked to check, review, verify or audit) |
| fix | from the first edit after a check reported (a check that reported before the first edit checked a plan and starts nothing), and every later build phase after a review; wrap-up after it included |
| review | a session whose header says review (or a step named like `X1V`), with its subagents |
| shared | triage, watch reads, phases naming no task, hand chats, bench runs; and what the owner asked a phase after the runner ended it |

A helper subagent (search, web) belongs to the job of the call that started it.
A subagent that edits a deliverable was given the work: all of it is build or fix, by when it first edited, and its edits count as the
task's edits.

## Time

A session's time, from the first to the last thing it did, is cut into pieces; each second has one class.

| Class | What it is | How it is seen |
|---|---|---|
| working: model | writing a reply | from the last tool result or prompt to the reply's last block; at most 120 s + output / 20 |
| working: tool | a tool at work | a tool's own start and end, at most 11 minutes in the foreground; a background command from its start to its notice; sleeping while its own run works |
| waiting: limit | a usage limit | a gap in which the runner's or a lane's log notes the limit |
| waiting: lock | another's suite or lock | a command that only waits and names a suite, a lock or a test process |
| waiting: owner | the owner | a question, a permission prompt (a file tool over 30 s), a reply within an hour of the session's last answer |
| waiting: idle | nothing named | the rest, and a command that watches another session |
| left open | not the task's time | after the runner ended the phase, or the owner came back more than an hour later |

- A task's `working_s` is when **any** of its sessions was working, and it is waiting only when none was, so a parent that waits for
  its working subagent is not waiting. Jobs that run at once overlap: their working times add to more (`sum_job_working_s`).
- `between_s` is calendar time between a task's sessions. It is not in waiting: the box was doing other tasks.

## What the log cannot tell

- What a sleeping command waits for: its own run or another's. It is read from the command's first 300 characters and its
  description; a script's inside is not seen. This is the largest miss found in working time. The
  transcript holds the whole command, so reading it there is the next thing to try, on tasks not used so far.
- Background commands started with `&` or `nohup`, which send no notice: only the sleeping beside them shows.
- Whether a gap with no mark was thinking the client did not record, a dead connection or idle time.
- Edits made by commands that do not show the file in their first 300 characters: the plan/build line can be late.
- The split between planning, building and fixing inside one call, and which job a session's reading served.
- Work done before the log began or by a session that left no record: such a task has no row (`est_meta` counts them).
- Sizes: a task may have none, or one recorded after its first session began (`points_before_start`).
- Why a check happened: a second check is one job with the first.

# Sizes from a card (EST2)

A size only helps if it is known before the work starts and two people (or two models) give the same one. `est_points.py` tests that
on the finished stories of the log.

    python3 -B est_points.py cards  --config <config.json>        # each story's card as it stood before its first session
    python3 -B est_points.py rate   --config <config.json> --rater one=<model> --rater two=<model>
    python3 -B est_points.py report --config <config.json>        # the figures, printed and kept in est2_figures

The config is `est_data.py`'s with one more entry, `cards`: the path of a card in the planning repository, with `{card}` in it.

**The rule** is `RULE` in the file. Six facts a card shows are graded 0 to 3 and added; the program works out the size, not the rater.

| Fact | What it asks | Sum | Size |
|---|---|---|---|
| places | how many separate parts change or are written about | 0 to 3 | 1 |
| unknowns | what must be found out or decided on the way | 4 to 6 | 2 |
| risk | what a mistake would do | 7 to 9 | 3 |
| tests | the proof the card asks for | 10 to 12 | 5 |
| screens | what a person sees change | 13 or more | 8 |
| services | systems outside the code | | |

**Which card counts:** the last version committed before the story's first logged session. A story is left out, with its reason, when it
had no card by then or its state said that work had begun. The size the card was given is cut out of the text.

**The raters** see the rule, the title, the lane and the card: no tools, no settings, an empty folder, one call a card. An answer that
cannot be read is asked again; a card without an answer keeps no row, and the next run asks for it. When the rule or a card's text
changes, the card is sized again. `report` stops while a card lacks two sizes, unless `--part` is given. The raters' tokens are in
`est2_ratings`; the calls leave no transcript, so `harness.db` does not have them.

**The test** estimates each of the newest third of the stories from older ones only (those that had ended before the first of the third
began), a story's weight halving every 20 stories back. The typical error is the median of |estimate - real| / real.
Beside each error stand its 90% range (the test stories drawn again 2,000 times) and how often it beats an estimate that ignores the
size: **a size that does not beat that is no use for estimating**, however well two raters agree on it. Ways of estimating are chosen on
the older stories only.

# The same tasks on every model (EST3)

Models do not use the same number of tokens for the same work. `est_calib.py` measures it: twelve small tasks from accepted commits of
this repository (`est_tasks.py`), the same for every model, each in a scratch copy that holds no later commit.

    python3 -B est_calib.py verify                                      # the tasks are sound; no model is called
    python3 -B est_calib.py run    --config <config.json> --tries N --stop U    # every run not done yet, one at a time
    python3 -B est_calib.py regrade --config <config.json>              # answers whose grade is missing
    python3 -B est_calib.py report --config <config.json> [--base opus]

| Job | What the session gets | What decides |
|---|---|---|
| build | the parent of the commit and a card | the commit's own tests, which it never sees |
| review | the finished work with one fault planted | a grader: do its findings (ten at most) name the fault? |
| plan | the parent and a card; it writes no code | a grader: does the plan hold enough points of a written key? |

**The config** needs one more entry, `calib`: `dir` (answers and the lock), `effort` (one for all), `grader` (a model id) and `models`, a name for each model id.
A model of another provider is a row there too: `{"model": id, "env": {variable: the name of the variable that holds its value}}`.

**One row a run**, in `est3_runs`: task, job, size, model, effort, try, the counts, units, calls, working time, passed or not, and why a run does not count.
- `units` are as used; `units_cold` prices what the first call read from the cache as written, because that depends on what ran just before. **Compare models by `units_cold`.**
- A run that failed counts: its units are part of what a passed result costs. A run lost to a usage limit, a crash or a cleared copy is kept with its reason and done again.
- `working_s` is `est_data.py`'s: a model or its tools at work. On a busy box tools are slower, for every model alike.
- The grader is told neither the model nor the run. It is a model too, and may favour text like its own. Its cost is in `grade_usd`, in no other figure.

**A factor** (a model against the base, for one job) is units per passed result against units per passed result. It is stated only for a job with at least 4 tasks and 2
counted tries of each on both models; else "not measured". Its range comes from drawing the tasks, and the tries in each, again 2,000 times (the middle 90%).

**Units are not dollars for every model.** The weights are those of a price list where a cache read costs 0.05 of fresh input. A model with other ratios, or with a higher
price above some prompt length, is priced from the counts, call by call (`session_id` leads to them in the harness log), never from the units.

# How many stories a requirement becomes (EST5)

An estimate starts with a requirement, and a model splits it into stories. `est_split.py` tests how far that number can be trusted: past
requirements are split again by a model that does not know what happened, and compared with the stories really built.

    python3 -B est_split.py load   --config <config.json>                     # the words, that day's outline, the real stories
    python3 -B est_split.py split  --config <config.json> --model <model>     # every requirement, twice
    python3 -B est_split.py match  --config <config.json> --model <model>     # which planned story asked for each real one
    python3 -B est_split.py report --config <config.json>                     # the figures, printed and kept in est5_figures

The config is `est_data.py`'s with `cards` and one more entry, `split`: the path of the requirements file. **That file holds a person's
words: it stays outside every repository.** Its form (invented):

    {"repos": {"shop": {"path": "/path/to/shop", "ref": "main"}},
     "lists": ["/path/to/TASKS.md"],                                    tables of tasks that the planning state does not hold (optional)
     "requirements": [
      {"id": "R1", "name": "bread online", "repo": "shop",
       "words": [{"session": "ab12", "n": 3},                           the log's question 3 of the session that starts with ab12
                 {"session": "ab12", "n": 5, "parts": [{"from": "sell", "to": "bread"}]}],     only these parts of it
       "stories": ["SHOP-1", "SHOP-2"], "repairs": ["FIX-1"], "found": ["FIX-2"]},
      {"id": "R2", "name": "cakes", "asked_at": "2030-01-02T12:00:00Z", "repo": "shop", "text": "sell cakes too", "stories": ["SHOP-3"]}]}

- **stories**: filed for the requirement, or added later for the same aim. **repairs**: mend what one of them broke. **found**: old
  faults met on the way; never in the ratio, shown beside it.
- **The splitter sees** the words, and the folders and code file names of the last commit before them. Documents, tests and planning files are
  counted and not named, because a title may tell what came next (their folders are). It grades each story on the six facts of EST2; the program works out the size.
- **The judge** reads the planned stories and the real ones' cards, repairs included, old faults not. "Planned and never built" can therefore
  hold a story that only an old fault's repair covers.
- An answer belongs to its question: when the words, the outline, the rule, a card or the model change, it is asked again, and `report`
  stops while a split is missing or old. A requirement whose matches are missing, old or by two judges is listed under `unmatched`.
- **Ratio** = real stories (repairs included) / planned ones (the mean of the tries). Each requirement is judged by the others only: their
  median is its middle, their 90% bound its upper end. Below 19 cases that bound is simply the largest, so one odd case sets it.
- `ratio(db)` gives the estimate `{low, middle, high, cases, passed}`. `passed` is false when the pass line failed: show such a range as
  "not proven".

# The estimate (EST6)

`estimate.py` answers: what will these stories cost? It reads the `est_*` tables, writes nothing and calls no model.

    python3 -B estimate.py --config <config.json> --stories 10
    python3 -B estimate.py --db estimator.db --list stories.json [--model build=<model id>] [--factors factors.json]
                           [--prices prices.json] [--planned] [--as-of 2030-01-31T00:00:00Z] [--json]
    python3 -B est_backtest.py --config <config.json>          # the estimate on past runs; writes est6_runs and est6_figures

**In.** A number of stories, or a list: `[{"lane": "decision", "size": 3}, {}]`. `--model` takes `job=model`, or one model for every job
(start, plan, build, check, fix, review, shared).

**One story** is the mean of the finished stories known at that time; a story's weight halves every 20 stories back. **This plain count is
what is used.** A lane or a size comes back only when the record (EST8) has proved it: at least 10 of its closed stories carry it, as their
card showed it before the work, and on those, each estimated from what had ended before it began, its typical error of one story in units is
below the plain count's. A size also never comes back while a larger size would get a lower middle than a smaller one, in units or in
hours. With a size in use, one that has fewer than 10 known stories takes the mean of all, held between the means of the nearest smaller and
larger sizes that have 10, so that a rare size is not priced out of its place. Every asked story must give it (the better one when both pass). Else the output
says why it is not used, and the range is that of plain counts.

Why (24 Dec 2026): the first version took a lane or a size when it helped on the older two thirds of the stories. On stories it had not
been chosen on, size made the estimate worse, and a 5-point story was priced below a 3-point one.

**The range** comes from past errors, not from the spread of past stories. Every earlier run of as many stories as asked, all ended by
then and each estimated as of its own start, gives real / estimate. Lower, middle and upper are the 10%, 50% and 90% points of those
ratios times the estimate. With fewer than 10 such runs there is no range; with fewer than 10 that do not overlap it is marked
"too few to say". The output also says how the method did at its last backtest.

**Jobs** share the middle by their newest-weighted share of past units and, apart, of hours; a job that fewer than 10 past stories had
is marked "too few to say". **Shared work** is the sessions of no story and of unfinished stories, as a share of the finished stories of
the last 40 stories' time, always at the past's models. Chats tied to no story and benchmark runs are said and not added.
**`--as-of`** sees only what had ended by then; a story still open then counts as unfinished.

**Models.** Past work was done by some mix of models for each job. Asking for another model needs a measured factor for that job, for it
and for each model of the past mix. Without one the job says "not measured", there is no total for the models asked, and the total at the
past's models is shown and named as such. Nothing is ever taken as 1 in silence. A model with under 5% of a job's past units is left out
of the mix, and the output says so. The factors file (not in the repository; EST7 writes it):

    {"base": "large-1", "same_as": {"large-0": "large-1"},          "same_as": a choice made by hand, printed with every estimate
     "jobs": {"build": {"small-1": {"units": [1.1, 1.4, 1.9], "hours": 0.8, "cases": 12}}}}

A factor is units (or hours) per passed result against the base: one number above 0, or [low, middle, high]. `cases` is the number of
tasks behind it; under 10, or not given, the job is marked "too few to say". From one past model to another the range is the widest the
two factors allow. Hours are converted by the models' shares of units, the only split the tables hold.

**Dollars** come last, from the four token counts of each job's past mix and a price list, `{model: {"input", "cache_write_5m",
"cache_write_1h", "cache_read", "output"}}` in dollars a million tokens. A model asked for is priced at its own prices. One price a model:
a second price above some prompt length (`over`) is not used here, only named: the dollars are then too low.

**`--planned`** says the stories are a split of a requirement: the range is multiplied by the measured ratio of EST5 (low by low, upper by
high, so both bad cases together).

**The backtest** (`est_backtest.py`) estimates every past run of 10 and of 20 stories from what had ended before its first story began,
the choice of lane or size included (only what the record had closed by then), and once more as a plain count. **Pass line:** real use at or under the upper end in at least 9 of 10 runs, and the upper end at most
1.5 times the middle in every run; fewer than 10 runs that do not overlap is "too few to say", whatever the figures.

**It failed this pass line** on the log it was built on: the upper end was wider than the line allows, and the middle ran high. The figures are
kept beside the real data, not here. The plain count of 25 Dec does not repair this: it gives the figures the plain count already gave on past
runs. Every estimate is "not proven".

# The model factors (EST7)

`est_factors.py` turns the calibration runs into what `estimate.py` needs: one passed result of each model against the base model, in units and in working time, for each job.

    python3 -B est_factors.py --config <config.json> [--base opus] [--grades regrades.json] [--prices prices.json]      # prints, writes nothing
    python3 -B est_factors.py ... --out factors.json [--same-as OLD=NEW ...]                                            # and writes the factors file and the est7_* tables

**Three figures stand beside each other**, each with its range (the middle 90% when tasks and tries are drawn again):
- *as graded*: units of all counted runs over the passed ones. Always shown first.
- *corrected*: the same after grades corrected by hand, only when `--grades` is given: `{"runs": {folder: {"passed": 1, "why": "the card allows two readings, the hidden test one"}}}`. A correction needs a counted run and a reason, is printed with
  it, and never changes `est3_runs`. A second entry, `"kept": {folder: why}`, names grades that were looked at and stay. Leave the option out to have every figure as graded. The factors file takes the corrected figures when there are any and names
  the tasks (`grades_corrected`); every estimate that uses such a factor says so.
- *every run*: no grade counts. This is what a run uses, not what a result costs. When it is far from the other two, the factor comes from who passed, not from how much was used.

**The true share of passes** is given with its range (5% on each side): 12 of 12 passed still allows a true share of 78%.

**From task to task.** Each task's own factor (every run) is set against the scatter between tries by an F test: p under 0.05 is "differs from task to task". With one task for each size, a difference may be the size or the task: the runs cannot tell.

**To be surer** (a range within 1.25 times either way), two counts: for use alone, from the spread between tasks and between tries; and for a passed result, by drawing more tasks or more tries from the runs there are, passes and fails as they came. The search goes in steps, so its answer is a
bracket ("9 to 12 tasks"). Both lean on the spread seen in few tasks: a planning figure, not a promise. A job below the pass line of EST3 gets neither.

**The factors file** holds only what is measured, by model id, with `cases` = tasks and `no_pass`, the share of the drawings without a passed result: they are left out of the range, so above 5% the estimate says that the range is too narrow. Every job of
`estimate.py` without a factor stands under `not_measured`, those outside the calibration (start, check, fix, shared) too: a review's factor is not a check's until it is measured.
`--same-as` counts a past model as another one; it is a choice by hand, and every estimate prints it.

**Dollars** come last, call by call: a price list entry may hold `"over": {"prompt": tokens, and the five prices}` for a second price above some prompt length. `estimate.py` has only sums to price, so it takes the lower price and says that it is too low.

| Table | One row for |
|---|---|
| `est7_factors` | job, model, measure and kind of figure: factor, range, tasks, runs |
| `est7_sizes` | task, model and measure: size, passes, use of a run, the task's own factor |
| `est7_spread` | job, model and measure: spread between tasks and between tries, p, what it takes to be surer |
| `est7_grades` | a corrected grade and its reason |
| `est7_dollars` | job, model and kind of figure: dollars a passed result |

# The record (EST8)

`est_record.py` keeps every estimate before the work starts and closes it with what was used. It calls no model, reads the log
and the state file, and writes only the estimator's database.

    python3 -B est_record.py --config <config.json>             # fill the est_* tables from the log, close, keep
    python3 -B est_record.py --config <config.json> --report    # what is kept and how far off it was; writes nothing
    python3 -B est_record.py --config <config.json> --show ID    # one story's newest estimate in one line; writes nothing

**The runner runs it before each phase** (25 Dec 2026): `agentlog.py collect`, then the record, then `--show` for the story
the phase takes (STATE's active story, else its next one; a P0 phase takes the P0 story; a triage phase has none). The line is in the runner's log, in
`runs/<id>.estimate` and under that phase in `autopilot.sh status`. The config is
`devops-product/estimator/data/config.json` beside the harness (`AUTOPILOT_EST_CONFIG` names another; without the file nothing
runs). A step that fails or runs out of time (5 minutes each for the first two, 30 seconds for the look) is said in the
runner's log and the phase starts all the same; what the last phase's steps printed is in `logs/estimates.log`. A runner keeps the code it started with, so this runs from its next start.

**What waits** and gets an estimate: state-file tasks that are `todo` or `blocked`, their scope not paused, removed or stretch,
and the `todo` or `waits` rows of each lane's list. A task that stands in both takes its lane and size from the state file.
Left out, and said: tasks under way or done (by either list's status, or because the log already holds work for them: an estimate
made then would not be one made before); a card a lane works step by step, while one of its steps is not done (its steps are
estimated, and a step that the config names and the list does not hold counts as not done; if the card then goes back to `todo`,
what is left of it gets an estimate at the card's size, marked `part_done` and never judged, and while it stays `blocked` it gets
none); a story that a lane of its own works, once a step of it is under way or done; every state-file task while a lane's list
cannot be read; a size that is not a number; a lane
whose list is missing.

**What is kept** (`est8_record`, one row for an estimate): story, size, lane, units and hours as low, middle and upper, the method
version, when it was made, how fresh the log was, how many finished stories it rested on, and in `detail` the jobs, the past's
models and how the method did on past runs. The figures are the story's own: shared work is not in them, so that they can be set
against what the story used. The size is the one in the sizes file, else the state file's points that day.
**A row is never changed, replaced or removed** (the database refuses it). A story sized again, or a new method version, before the work
starts adds a second row beside the first.

**What was used** (`est8_used`): units and working hours of a finished story, the same figures the estimate was fitted on. The log
is collected behind the work, so a later run may raise them; when it was first closed stays. A story done with no session in the
log stays open.

**What is judged:** for each closed story the last estimate made before its first call in the log. An estimate made after that
(the log had not shown the start yet) is kept and never judged. A story opened again is not judged until it is finished again.
Read the judged rows through `est_record.judged()`, which holds these rules.

**The pass line** (written 24 Dec 2026, before any estimate was closed), for units and for hours apart: used at or under the upper
end in at least 9 of 10 cases, and the upper end at most 1.5 times the middle in each. Under 10 cases is "too few to say". The two halves are
said apart. **A case is ten closed stories, in the order they began** (changed 25 Dec): one story's range is far wider than 1.5 times its
middle, so the line could never be met story by story, and it is the line set for a whole requirement. Single stories are still counted
(how many stayed under their own upper end). Each new estimate keeps its part of a run of ten (`detail.ten`: its middle and upper figure
made with the range of past runs of ten); a ten's middle and upper end are the sums of its parts. A ten with an estimate that kept no part
(made before 25 Dec, or with too few past runs) has no range.

**This is not the backtest's test.** Each part is made before its own story, not before the first of its ten, so a ten is somewhat easier
than a past run of ten. The tens are cut again at every report: a story that began early and was closed late moves them, and the verdict
can change.

**The one table that cannot be filled again** is `est8_record`: do not delete the database to refill the others.
