#!/usr/bin/env python3
"""The calibration set (HARNESS-8, EST3): twelve small tasks, the same for every model, made from accepted
commits of this repository. est_calib.py runs them; docs/ESTIMATOR.md says how.

    job     what the session gets                       what decides
    build   the parent of the commit and a card         the commit's own tests, which the session never sees
    review  the commit with one fault planted           a grader: do the findings name the fault?
    plan    the parent and a card; it writes no code    a grader: which points of the answer key are in the plan?

`size` was set by hand from the rule of est_points.py and the size of the accepted change, before any run.
An answer key is read by the grader only. Add a task by adding a row; `est_calib.py verify` must then pass."""

TASKS = {
    "build-1": dict(job="build", size=1, commit="d06e352", card="""\
# Three small faults in three_tries.py

`three_tries.py` is a hook that counts failed tries at the same error and tells a session to stop after three.
A second look at it found three faults. Fix each; change nothing else in what it counts.

1. A command whose line is continued with a backslash (`grep -rn total \\` and then, on the next line, `  src/`), followed
   by the command that fails, loses the try: the hook ends in an IndexError or puts the failure down to nothing. Three such
   failures of the same later command must count as three tries.
2. `${#files[@]}` in a shell command is an expansion, not a comment. Today everything after its `#` is dropped, so the
   test command that follows on the same line is not seen and its failures are not counted.
3. A script written into the command (a heredoc) that is corrected and then runs well clears the count of the interpreter
   it ran on. `python3 - <<'E'` and `.venv/bin/python - <<'E'` must be one and the same interpreter here: a try that
   crashed under `python3` is settled by a run that works under `python`, and the other way round.
"""),
    "build-2": dict(job="build", size=2, commit="5ac33c5", hidden=[("2026-12-1", "2099-12-1")], card="""\
# grants.py: finished grants leave the instructions file by themselves

Section 9 of the owner's instructions file (CLAUDE.md) holds grants, one bullet each. Every session reads it, so a finished
grant costs tokens and can mislead. Write `grants.py` (standard library only), and let `evening.py`'s loop run it beside the
harness log's collection.

Each bullet of section 9 (heading `## 9. ...`; a bullet starts with `- ` at the start of a line and may go on over
indented lines) ends with one tag:

- `[standing]`: a rule; never moved.
- `[until: FIX-1, PR-2]`: open until every task named has the status `done`.
- `[until: 2026-12-14]`: open to the end of that day, IST. Tasks and dates may be mixed; all must be over.
- `[done: what shows it]`: closed by hand.

`grants.py tidy` moves each finished bullet, word for word, from the file to the archive file, with a line that says what
finished it, and prints one line with `<n> finished`, for example `2 finished grant(s) moved to the archive`. Everything
else in the file stays exactly as it is, the other sections and their bullets included, even when these hold such a tag. The
archive is written first, so that a cut between the two writes leaves a double and never a loss.

A task id that the state does not know counts as open. A bullet without a tag stays. Any doubt (no section 9, the state
unreadable) changes nothing: exit 1 and one line that holds `nothing changed`.

`grants.py status` prints one line, here for one standing bullet, four open ones and one without a tag:
`grants: 1 standing, 4 open; 1 WITHOUT A TAG (they never clean up)`. The part after `;` is there only when there is one;
a `[done: ...]` bullet that has not been moved yet is in none of these figures.

The module has: `CLAUDE_MD` and `ARCHIVE` (paths, read when a command runs), `statuses()` (task id to status, from the
planning state on the main branch of the product repository, `docs/planning/PI-2026-09/STATE.json`, a list under `tasks`; it raises
RuntimeError when the state cannot be read),
`finished(bullet, status, today)` (what shows that it is finished, or None; `today` is `YYYY-MM-DD`) and `main(argv)`, which
returns the exit code.
"""),
    "build-3": dict(job="build", size=3, commit="8eb5faf", card="""\
# The harness log also holds the bench's and replay's sessions

`agentlog.py collect` puts Claude sessions into `logs/harness.db`. The bench (`bench_run.py`), the replay (`replay.py`) and the
behaviour set (`behaviour.py`) run their sessions in scratch copies, whose transcripts it leaves out today. Take them in.

**Which folders.** Under each account's `projects/`, the bench's copies are `-home-coder-work-r<10 hex digits>-StockAgent`, the
other two's `-home-coder-replay-scratch-<name>-StockAgent`. The folder's name below is `r<10 hex digits>` or `<name>`.

**Kind.** Every session there, and every subagent of it, has the kind `bench`, never `phase`, `manual` or `subagent` (a subagent
keeps its `parent_id`). It is never linked to a phase by time. A question that would be the owner's is `bench` in `qa.asked_by`.

**A new table** `bench(session_id TEXT PRIMARY KEY, folder TEXT, run TEXT, step TEXT)`: one row for each such session without a parent. It
needs no higher SCHEMA. `run` and `step` come from the rows the drivers write, one JSON object a line, in
`bench-runs/results.jsonl`, `bench-runs/checks.jsonl`, `replay/results.jsonl`, `replay/checks.jsonl` and
`behaviour/results.jsonl` beside the script:

- `run`: with a `label`: `behaviour-<story>-<label>`. With a `slot` (a list): its parts joined by `-`, then ` a<attempt>` if there is
  an attempt, then ` check` if `check` is true: `fault-056-b-A-1 a1`. Else the row's `id`, then ` a<attempt>` if there is one.
- The row of a folder is the last one whose `folder` names it. Rows from before today name no folder: then it is the row of the
  same account (`config` is the account's folder; a row without `config` fits any account) whose `started` to `finished` (`2026-12-17 12:52 IST`, to the minute) hold all
  the folder's sessions. Runs are one at a time, so when two rows fit, the one that started later is meant; when these are
  two different runs, none. A row without an end is never matched by time.
- `step`: the `step` of the row's `sessions`, in the order of the sessions' start, only when the row lists as many as the folder
  holds; else NULL.
- Names are given again at every collect, also when no transcript changed, since a run's row comes when it ends. A name once held stays
  when its row is gone. A folder without a row has `run` NULL.
- A damaged row (a field of another type than expected) is passed over; it never stops a collect.

From now on the three drivers write `folder` into their rows.

**Status.** `agentlog.py status` stays one line and gets, while there are bench sessions, a part such as
`; bench: 5 sessions in 3 runs, 0.3M tokens, $0.10 + $0.25 grading`: sessions with subagents, runs counted by folder, the
tokens of all kinds, the cost from `call_cost`, and the sum of the rows' `grade_usd` (left out when it is 0).

**token_report.py --cost.** Bench sessions are in no story, not among the 'continue' sessions linked to no phase, and not in the sum of the
manual sessions. The line "not counted above" gets their own figure after the manual one:
`manual sessions $2.00 · bench sessions $12.00`, subagents included, `--since` obeyed.
"""),
    "build-5": dict(job="build", size=5, commit="45c6869", card="""\
# A model of what a growing context costs, and of when to start a new session

Write `analysis/ctx1/ctx_model.py` (standard library only, reads `logs/harness.db` read only): it fits a cost model to the sessions of the
harness log and replays a rule for starting afresh. With a `main` that prints the fit, its errors and the replay for the log given by
`--db`. The functions below are used by other scripts, so their names, arguments and results are fixed.

**Data.** A call is a dict of tokens `input`, `w5m` (cache written for 5 minutes), `w1h` (for 1 hour), `read` (cache read), `output`, and `model`. A
session is a dict with `id` and `calls`, in order (from the log also `kind` and `started`). A price is a dict of the same five keys, dollars a million tokens.

- `load(db, until="9999")`: (connection, prices by model, sessions by id) from the tables `prices(model, input, cache_write_5m, cache_write_1h,
  cache_read, output)`, `sessions(session_id, kind, model, started)` and `calls(session_id, n, ts, input, cache_write_5m, cache_write_1h, cache_read,
  output, model)`; only calls with `ts` before `until`.
- `context(call)`: what the call was sent: input + both writes + read.
- `actual(session, prices)`: a dict with `n` (calls), `tokens` (the sum for each of the five keys), `prompt` (the sum of the contexts), `usd`, `model` (of
  the first call). A call whose model has no price is in none of them.

**The model.** The context at call i (from 0) is F + g x i; each call reads the context before it from the cache and writes what is new.

- `fit(sessions)`: a dict: `F`, the mean context of first calls; `R0`, the mean cache read of first calls; `g`, by least squares through zero of
  (sum of the session's contexts - n x F) on n(n-1)/2, over sessions; `mu`, the share missed: over all later calls, what was written beyond the growth of the context
  (never below 0; growth never below 0), divided by the sum of these calls' contexts; `o`, output per call; `h1`, the 1-hour part of all writes (1 when nothing was written).
- `fit_two(sessions)`: the same, but `Fe` and `g` are fitted together, by least squares of (sum of contexts) = n x Fe + g x n(n-1)/2.
- `predict(n, p)`: (tokens by key, prompt tokens) of a session of n calls. The start is `Fe` when `p` has it, else `F`. Prompt = n x start + g x n(n-1)/2. Written:
  F - R0, plus start - F when n > 1, plus g x (n-1), plus mu x (prompt - F); split by `h1`. The rest of the prompt is read. Output o x n; input 0.
- `errors(pairs)`: for pairs (predicted, actual): the median and the 90th percentile of the absolute error in % (the sorted list's item at `int(0.9 * (count - 1))`), and the bias in %
  of the sum of the predictions against the sum of the actuals.
- `evaluate(train, test, prices, fitter=fit)`: (the fit on `train`, errors by name, the number of test sessions with a priced call). The names include `prompt tokens,
  quadratic`, `prompt tokens, linear in calls`, `cost, quadratic`, `cost, linear in calls` (the train set's mean tokens of each kind per call, at the test session's own model's price) and
  `cost, linear in calls, one price for all` (the train set's mean dollars per call).
- `shares(sessions, prices, p)`: (percent by part, total dollars), the parts `fixed start re-read` (a call's read up to F; all of a first call's read), `grown context re-read` (the rest of the read), `cache
  writes`, `output`, `input`.

**Starting afresh.** Costs in read equivalents: tokens x price / price of a read. k = w1h / read price. After a reset the context is F + R, where R is what had to be read again. A reset takes q calls to read
again and h calls to hand over, with H output tokens of notes.

- `reset_cost(p, price, R, q, h, H)`: k x (F - R0 + R) + R0 + q x (F + R/2) + h x (F + R) + (output / read price) x (q x o + H).
- `per_call(m, p, price, K, R)`: the cost of a useful call when resetting every m calls, K being the cost of a reset: (F + R + g x m / 2) x (1 - mu + k x mu) + k x g + (output / read price) x o + K / m.
- `optimum(p, price, K)`: the m at which that is least.
- `replay(steps, budget, p, price, R, q, h, H)`: (cost per step, number of resets) over `steps`, a list of (growth of the context, output). The context starts at F + R. Before a step that would take it over
  the budget, unless it is still at its start, there is a reset: h x the context + H output, then k x (F - R0 + R) + R0, then q x (F + R/2) + q x o output; the context is F + R again. A step costs its context, of which the
  share mu is written (k) instead of read, plus k x growth, plus its output; then the context grows.

**How much is read again.** `changes(name, target, strict)`: does this tool call change a file of the story? Edit and Write do; a Bash command does when its text shows a write (`write(`, `open(` with mode w or a, `sed -i`, `git
apply`, `cat >`), and, when not strict, also a heredoc that opens a file in any way. A path with `/memory/` never counts; one with `scratchpad` does not count either, except for a Bash command when not strict.
`regather(c, sessions, strict=False, until="9999")`: for each phase that follows a handed-over one (table `phases(session_id, handed_over, status, started, ended)`, only those with an end before `until`, by start; one with the status `NEEDS_OPUS` is
passed over), the pair (context at the first change of the story less the context of the first call, that call's index from 0). The call is `call_n` (from 1) of the table `tools(session_id, call_n, name, target)`.
"""),
    "review-1": dict(job="review", size=1, commit="bf81667", card="""\
# bench_run.py: a main checkout that cannot be copied costs no attempt

A bench run starts from a copy of the main checkout. When a link in the checkout's node packages leads out of the copy, no copy can be made. Today that ends as a harness error and uses up one of the run's three attempts (`MAX_ATTEMPTS`), although no run
was tried. Give it an end of its own, `main checkout`: the row says so and names the link's path within the copy, the bench does the run again later (`REDONE`), and it uses no attempt (`attempts`). A healthy link inside the copy stays allowed. Add tests.
""", fault=dict(
        what="A run that ends with 'main checkout' still uses up an attempt: the end is in REDONE but not in NO_ATTEMPT, the ends that attempts() leaves out, so three bad starts give the run up.",
        edits=[("bench_run.py", "NO_ATTEMPT = ('usage limit', 'api failure', 'harness killed', 'another account', 'main checkout')",
                "NO_ATTEMPT = ('usage limit', 'api failure', 'harness killed', 'another account')")])),
    "review-2": dict(job="review", size=2, commit="c9f8fb9", card="""\
# expiry.py: the status shows what lapses next

One line for `autopilot.sh status` about what ends soon, from the product's own calendar (`config/expiries.yaml`, read by the product's own code, `core/ops/expiry.py`, loaded by its path). For an item that is a sign-in, the end date is read from the sign-in file on
the box and used over the calendar's, whichever is earlier or later, and a calendar that differs is named so that it gets corrected. An unreadable sign-in file keeps the calendar's date and is said. Nothing else of that file may ever
be printed. A calendar that cannot be read is said loudly, never as "nothing due", with exit 1. Add tests.
""", fault=dict(
        what="The sign-in's own date replaces the calendar's only when it is later. A sign-in that ends sooner than the calendar says keeps the calendar's later date, is not warned about, and the wrong calendar is not named.",
        edits=[("expiry.py", "        elif real != item.expires:", "        elif real > item.expires:")])),
    "review-3": dict(job="review", size=3, commit="d4ef93c", card="""\
# proof.py: no fix without a test that proves it

For every fix in a range of commits (a subject with FIX-<n>, or one that starts with "fix"), grouped by its id: its commits change a test file; these tests fail when the fix's own product files are put back as they were before it; and they pass with
it. A test that passes either way proves nothing. A fix that is not proven gives exit 7 and, with `--inbox`, one line in the owner's inbox, once. The push gate (`prepush-suite.sh`) runs it before the suite: an unproven fix holds the push, and so does
a check that could not look (a git error, no such range): a gate that cannot see does not open. A proof is kept under the content it was made for. It works in a scratch worktree and never touches the checkout. Add tests.
""", fault=dict(
        what="When the check itself fails before it has judged a single fix (for example the range does not exist or git fails), main returns 0 instead of 7, so the push gate opens although nothing was checked.",
        edits=[("proof.py", "        return NOT_PROVEN                      # a gate that cannot look does not open",
                "        return NOT_PROVEN if results else 0    # a gate that cannot look does not open")])),
    "review-5": dict(job="review", size=5, commit="6f5e13c", card="""\
# token_report.py --cost: what an accepted story costs

From the harness log (`logs/harness.db`): the dollars and tokens of every accepted story, all its phases and their subagents added up, split by type of token, by model and by who worked (builder, check, review). A phase belongs to the story that its
summary's header names; one that names several stories, or none, is charged to none and shown apart. Accepted means `done` in the planning state. The five-minute and the one-hour cache write have their own prices. A model without a price is said, never guessed.
`--since "YYYY-MM-DD HH:MM"` (IST) keeps a story that has at least one phase of its own started then or later, with all its phases. `--each` lists each story. The totals are held against the client's own. What the log lacks is named. Add tests.
""", fault=dict(
        what="With --since, a story is left out as soon as one of its phases started earlier, instead of being kept, with all its phases, when at least one phase started then or later: stories that span the date are missing from the report.",
        edits=[("token_report.py", "        if since and not any(p['started'] >= since for p in phases):",
                "        if since and not all(p['started'] >= since for p in phases):")])),
    "plan-1": dict(job="plan", size=1, commit="9c721a7", need=3, card="""\
# Sessions on the two new models have no cost

Since yesterday the sessions run on `claude-opus-5-6` and `claude-sonnet-5-6`. In the harness log their calls have no cost, so the reports and the bench's money stop do not see what they spend. The provider's price page has their prices. Plan the change.
""", key=["The new rows go into the PRICES table in agentlog.py (one place), with all five prices of each model: input, 5-minute cache write, 1-hour cache write, cache read and output.",
          "Each price is the published one and its source is written beside it; no price is guessed or simply taken over from the older models without saying so.",
          "Calls already in the log get their cost too, without reading the transcripts again: the cost is a view (call_cost) over the prices table, which the next collect fills.",
          "A test holds the prices of the two models (or that no call on them is without a price)."]),
    "plan-2": dict(job="plan", size=2, commit="acaf22e", need=4, card="""\
# A new session should not read everything again to go on with an unfinished story

A phase that hands over (its context is full) leaves an unfinished story. The next phase reads the card, the receipts and the code from the start before it can go on. Let the unfinished story carry a short file of its own from which the next phase goes on.
Say in the plan what the file holds, who writes, reads and removes it and when, and which files of this repository change. (The checks of the product's repository are a separate story.)
""", key=["The file is short, with a stated limit, and is replaced each time, never added to.",
          "It holds what is done, the decisions, the files (with places in them), and the exact next step.",
          "The next building phase reads it first, before the card, receipts and code, and opens what it names; it reads more only when needed or when something changed since.",
          "A fresh reviewer does not work from it (it is the builder's own account): a review reads the diff and the code itself.",
          "The file goes away when the story is done.",
          "Both places that instruct a phase change: the rules every phase gets (protocol.md) and the message that asks for the handover (context_budget.py)."]),
    "plan-3": dict(job="plan", size=3, commit="166fe2b", need=3, card="""\
# Three findings about the runner's own push copy

The runner (`autopilot.sh`) tests and pushes main from a clean copy of its own, not from the checkout in which phases work. A self-review of that code left three findings. Find the cause of each in the code and plan its repair and its test.

1. A phase that is halfway through editing the checkout's `.gitignore` can make the push gate run without the browser tests, and nothing says so.
2. While somebody looks at the status page, a phase's `git commit` in the checkout sometimes fails.
3. If a symbolic link stands where the copy should be, unfinished work in somebody else's worktree can be lost.
""", key=["Cause of 1: the copy's links to node_modules are found by asking git in the checkout for ignored folders, so the checkout's unfinished .gitignore decides them, and without node_modules the browser tests are skipped while the suite still passes.",
          "Repair of 1: take the folders from the commit under test, not from the checkout's ignore rules (for example node_modules beside each package.json that the copy holds), and treat a failure to list or link as a failure.",
          "Cause and repair of 2: the status line's `git status` in the checkout takes the index lock (it refreshes the index); run it without optional locks (--no-optional-locks or GIT_OPTIONAL_LOCKS=0).",
          "Cause and repair of 3: `git worktree remove --force` follows the link and removes the worktree it names; test for a link first and move or unlink the link itself."]),
    "plan-5": dict(job="plan", size=5, commit="89465fe", need=4, card="""\
# A phase that waits for the bench is called idle

A phase had started the bench driver, which runs for hours in a tmux server of its own, and waited for it with a background loop. After 15 minutes the runner reminded it, and after its time limit it alerted the owner: "nothing running". Both were wrong. The runner's
idle check (`autopilot.sh`, with `rescue.py`, which reads `/proc`) sees only what runs below the phase's own pane. A phase that waits on live work elsewhere must be neither reminded nor alerted; a phase that is really stuck must still be, and the owner must not be
left without an alert for ever. Plan the change: how live work outside the pane is recognised, what ends the waiting, what else can go wrong, the tests.
""", key=["rescue.py gets a question of its own (an option such as --waits, by exit code) that the runner asks before it reminds or alerts.",
          "Only work that the phase's own background shell names counts (its pgrep pattern, a process id, the driver or its tmux socket), so a bench that merely happens to run does not hide a phase stuck on something else.",
          "False matches are left out: the waiting loop itself and other shells, pgrep, Claude's own process, a tmux server's command line.",
          "The waiting has an upper limit in hours, after which the owner is alerted all the same.",
          "When the outside work ends the phase gets a short time to wake by itself, and then the normal reminder or alert applies again: the state is looked at again, not decided once.",
          "Tests for both sides: waiting on live outside work gives no reminder and no alert; the work gone, a dead process id or an unrelated bench gives them."]),
}
