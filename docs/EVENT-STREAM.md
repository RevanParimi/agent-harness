# The runner's event stream (HARNESS-26): design

**Status: a design. Nothing here is built.** A build is a separate task, at the owner's word.

One file that says what the runner is doing: one event per line, exactly one `task.done` or `task.error` for each task, and
fixed exit codes. A later MCP server and a VS Code extension read it instead of the runner's files and log text.

"Today" means `main` at commit `c84e721`, read from the code. Every example below is invented.

Landed after that commit, and not mapped below: HARNESS-24 (the effect check: its lines go to the session, not to the runner),
HARNESS-25 (script answers) and HARNESS-12 (`shadow/`, the runner's own record for replay). A build reads `main` again first,
the trace of HARNESS-12 in particular, since it already records what the runner sees and does.

## 1. Words

| Word | Meaning |
|---|---|
| runner run | one life of the runner, from `start` to its end. Id: `run`. |
| task | one piece of work the runner starts and that ends once. Kinds: `phase` (one agent session), `push` (one tested push of main), `suite` (one story's full test run). Id: `task`. |
| story | the tracker's item. It can take many tasks. The stream names it where it knows it. It never says a story is done: the tracker does. |
| event | one line of the stream. |

A task is not a story: the runner sees a session or a push end, not a story. A retry after a usage limit is the same task.
A session that asks for the stronger model ends its task, and the next session is a new task that names it in `follows`.

## 2. The file

- `<state folder>/events/events.jsonl`. UTF-8, one JSON object per line, lines end in a newline, at most 4,096 bytes each.
- Only appended to. Never rewritten. Readable by the owner only. The state folder is today the harness's own repository folder,
  so a build adds `events/` to `.gitignore`.
- Writers take a lock (`events/lock`) and append through one function. The runner, its hooks, the suite script and the box check
  use it. An agent session does not: it keeps writing its one status word, and the runner translates.
  The hook that refuses risky writes should also refuse a session's writes under `events/` (a guard against mistakes, not against
  intent).
- `seq` rises by one per line and is never reused. A reader resumes from the last `seq` it has.
- A line cut off by a crash or a full disk has no newline. A reader ignores a last line without one. The next writer starts a
  new line first. A line that does not parse is skipped and counted, never fatal.

## 3. The envelope

| Field | Always | Value |
|---|---|---|
| `v` | yes | schema version, `1` |
| `seq` | yes | integer |
| `ts` | yes | UTC, `2030-01-05T09:12:44Z` |
| `type` | yes | a name from section 4 |
| `run` | yes | the runner run it belongs to; `null` for an event from outside a run |
| `task` | task events | the task's id |
| `data` | yes | an object, may be empty |

A reader ignores types and fields it does not know. A removed field, or one whose meaning changes, raises `v`.

Text in `data` is made of the runner's own words, ids, numbers and times. No command text, no output, no transcript or summary
text, no secret. The one value that comes from a file a session can edit, the story id, is passed only when it matches the
tracker's id pattern. A client that hands events to a model therefore hands it no free text an agent or a test wrote.

## 4. Event types

| Type | When | `data` |
|---|---|---|
| `runner.started` | a runner run begins | `max`, `mode` (`normal`, `triage`) |
| `runner.waiting` | the run has no more phases and waits for a push window; a new `start` takes it over | `on`: `push_window` |
| `runner.stopped` | the run's last event, after any push it still makes | `reason`: `max_reached`, `no_p0`, `stop_requested`, `nothing_left`, `blocked`, `failures`, `strong_refused`, `login`, `box_event`, `takeover`, `lost`; `exit` |
| `task.started` | a session opens, a push starts testing, a suite starts | `kind`; phase: `n`, `tier` (`light`, `strong`), `effort`, `story`, `session` (the title the runner gave it), `follows`; push and suite: `commit`, `commits` |
| `task.waiting` | it cannot go on by itself for now | `on`: `owner`, `permission_prompt`, `usage_limit`, `api_error`, `outside_work`, `box_event`, `push`; `retry_at` |
| `task.resumed` | the runner retried or saw it go on | |
| `task.notice` | something a person may want to know | `what`: `reminded`, `handover_asked`, `alert_sent`, `three_tries`, `unknown_status`, `hook_error`; `count` or `tokens` |
| `task.done` | it reached an end of its own | `result` (section 5), `usage` |
| `task.error` | any other end | `code` (section 5), `by`, `exit`, `usage` |
| `push.held` | commits wait and no push task starts | `reason`: `window`, `once_per_window`, `documents_only`, `busy`, `story_hold`, `origin_moved`, `copy_failed`, `fetch_failed`, `main_unreadable`, `checkout`, `box_event`; `commits` |
| `box.event` | the box check finds something new | `kind`: `BOOT`, `OOM_KILL`, `ANOMALY`, `TASK_KILL`, `TASK_LIMIT`, `UNREADABLE` (the events log); `holds` |
| `box.seen` | the owner marks them seen | |

`story` in `task.started` is the story the runner expects from the tracker when it picks the model. The session may work another.
`usage` is what the meter counts today (`calls`, `peak_context`, `reread`, `output`) and is left out when not measured.
`push.held` is written when the reason or the commit changes, not at every look.
`task.waiting` and `task.resumed` need not pair: after a wait for the owner, the next event can be the end.

## 5. Exactly one end

**Results of `task.done`:** `done`, `nothing_left`, `needs_strong_model` (phase); `pushed` (push); `passed` (suite).

**Codes of `task.error`:**

| Code | Meaning |
|---|---|
| `blocked` | the session says something is broken that a fresh one cannot fix |
| `no_status` | the agent ended without a final status word |
| `interrupted` | a box event cut it off |
| `stopped` | stopped on request; `by` is `owner` or `session` where known |
| `not_run` | the test never ran: it could not start, the guard could not run it, or the push it waited for did not end |
| `login` | the account's login failed |
| `lost` | its process is gone and nothing says why |
| `suite_failed`, `suite_memory`, `suite_time`, `suite_signal` | the test run is red, or the guard stopped it |
| `busy` | another run held the box; nothing ran |
| `not_proven` | a change has no test that fails without it |
| `secret_scan` | the secret scan held the push |
| `settings` | the settings file of that commit is missing or bad |
| `copy_changed` | the clean copy no longer is the commit that was asked for |
| `window_closed`, `rewritten`, `push_failed` | tests passed, the push did not happen |

A push that passed its tests and could not be sent is an error: `done` for a push means the remote has the commit.

**How "exactly one" is kept:**

1. Each runner run holds a lock of its own for its whole life, holding its `run` id and closed to its child processes. A push
   writes its task id into the push lock it holds. The suite lock already names its holder. So "alive" always means "this
   holder", never "some holder": a window, a process id or a held lock alone does not prove it (a phase's window outlives the
   runner's, and a takeover keeps the process id).
2. A task's file `events/open/<task>` is created **first**, then `task.started` is written.
3. A `task.done` or `task.error` is written under the stream's lock, only while that file exists; then the file is removed. A
   second end for the same task is refused and logged.
4. While its owner lives (the runner for a phase or a push, the suite script for a suite), only the owner writes the end, except
   at `stop now` (below). A live runner also ends a phase whose window has gone without the agent saying it exited.
5. **Reconcile** acts only on an open task whose owner is gone. It takes the first of these that answers:
   1. The stream has no start for it: remove the file.
   2. The stream already has its end (a crash between the two steps of 3): remove the file.
   3. **The runner's own records.** A final status word (one that section 7 maps to an end), a suite verdict (`passed`, `failed`), or the commit being on the
      remote's main: write the end that matches.
   4. A recorded stop request names it: `stopped`.
   5. A box event that holds, newer than the start: `interrupted`. A warning does not count.
   6. Otherwise `lost`.

| Kind | Reconcile may act when |
|---|---|
| phase | the runner that started it is gone, and there is a final status word, or the agent has exited, or its window is gone |
| push | the push lock is free, or names another task |
| suite | the suite lock is free, or names another run |

Reconcile is a command of its own that only adds missing ends and removes their files. It also runs when a runner starts,
before each phase, at `status`, in `wait`, and in `suite start` and `suite result`. A reader of the stream runs it before
showing open tasks. So the promise is: **never two ends; one end as soon as reconcile has run after the worker is gone.** While
a box is down, a task can be open with no end. A runner run has an open file too, so a killed runner gets
`runner.stopped`, `lost`.

`stop now` cannot reconcile after its kill, because the caller may die with the runner. So before it signals anything it
records the request (which tasks, by whom) and writes the phase's end. A push is settled afterwards by looking at the remote: if
the commit is there it ends `task.done`, `pushed`. A phase that had already given its last word keeps that end.

A status word that is not one of the known ones ends nothing: it is a `task.notice`, `unknown_status`, and the task stays open.

## 6. Exit codes

For every runner command, including a new `wait <task>`:

| Code | Meaning | Used today |
|---|---|---|
| 0 | it did what was asked; for `wait` and `suite result`, the task is done | yes |
| 1 | failed; for `wait` and `suite result`, not a pass or an error | yes |
| 2 | bad request: unknown command or argument, a missing one, no such commit or task | `suite result` for no such commit |
| 3 | still running | `suite result` |
| 6 | busy: another run holds the box, or a runner is already running | the guard, the push gate, `proof` |
| 7 | a change is not proven by a test | `proof`, the push gate |
| 8 | the secret scan holds | the push gate |
| 9 | settings missing or bad | the push gate |
| 10 | a box event is not seen | the box check |
| 11 | the box's events log cannot be read | the box check |
| 12 | the account is not logged in | no |

The push gate's own 90 for "a box event" is inside the runner and is never an exit code of a command: it becomes 10 or 11.

A finer reason is in the stream, not in the number. The product's own test command and push check have their own codes (a memory
guard may use 2 to 5, a time limit 124 or 137): the runner puts them in `data.exit` and never passes them on as its own.

A runner without the stream answers an unknown command with help and exit 0. So a client first checks that the stream file
exists before it trusts `wait`.

## 7. How today's files and log map onto it

Phase, from `runs/<id>.*`:

| Today | Event |
|---|---|
| `.sh` and `.prompt` written, the log's "phase started" line | `task.started` (`kind` phase) |
| status `DONE` | `task.done`, `done` |
| status `NOTHING_LEFT` | `task.done`, `nothing_left`, then `runner.stopped` |
| status `NEEDS_…` (the word that asks for the stronger model; it carries a model's name) | `task.done`, `needs_strong_model` |
| status `BLOCKED` | `task.error`, `blocked` |
| status `NEEDS_OWNER` | `task.waiting`, `owner`; if the agent then exits, `task.error`, `no_status` |
| status `STOPPED` | `task.error`, `stopped`, or `login` when the login flag was set |
| status `INTERRUPTED` | `task.error`, `interrupted` |
| `.exited` with no final status word | `task.error`, `no_status` |
| `.meter` | `usage` in the end event, so the end is written after the meter |
| `.handover` | `task.notice`, `handover_asked` |
| `.tries.json` reaching the third try | `task.notice`, `three_tries` |
| flag `limit`, flag `retry`, then the typed retry | `task.waiting`, then `task.resumed` |
| flag `auth` | `task.error`, `login`; `runner.stopped`, `login` |
| permission prompt on screen, idle reminder, phone alert | `task.waiting`; `task.notice` |
| `.hookerror` | `task.notice`, `hook_error` |
| `.stopped`, `.transcript`, `.waiting`, `.lean`, `.p0`, `.story`, `.outcome`, `.settings.json`, `.tries.lock`, `runs/proofs/` | none: working files |

Push and suite:

| Today | Event |
|---|---|
| the log's "full suite before pushing" line, `flags/push_testing` | `task.started` (`kind` push) |
| pushed, `runs/last_push` | `task.done`, `pushed` |
| the log's lines for a red suite, the guard's stops, the scan, bad settings, a closed window, a rewritten main, a failed push | `task.error` with the code |
| a box event during the push's test (the gate's 90) | `task.error`, `interrupted` |
| the log's lines for commits that wait; the flags `push_held`, `pushed_in` | `push.held` |
| `runs/suite/<sha>.result` with state `running`, `passed`, `failed` | `task.started`, `task.done`, `task.error` (`kind` suite) |
| a suite that "did not run" (could not start, the push's suite did not end, its lock not writable) | `task.error`, `not_run` or `busy` |
| a suite waiting for a push's suite to end | `task.waiting`, `push` |
| a suite refused before it wrote `running` | none: the exit code says it |
| `runs/suite/<sha>.log`, `.done` | unchanged; `.done` stays the wake-up file of a waiting story |

Box and runner:

| Today | Event |
|---|---|
| the box check's findings, `seen` | `box.event`, `box.seen` |
| the task guard's kill and limit lines | `box.event` |
| an events log that cannot be read | `box.event`, `UNREADABLE`, `holds` |
| the log's "runner started" line | `runner.started` |
| flag `push_wait`, flag `takeover` | `runner.waiting`; `runner.stopped`, `takeover` |
| the runner's end, after its last push (not the earlier "runner ends" log line), flag `stop` | `runner.stopped` |
| flag `push_copy_off` | none: a setting |

The status files, the log and the session log stay as they are: the stream is added beside them. Past runs are not turned into
events.

## 8. What today's runner does differently

On `main`:

1. **There is no stream.** State is spread over a status word per phase, marker files, flags, a text log, a meter file and the
   suite's records. A reader has to know all of them.
2. **A phase can end with no final status word.** When the agent exits without one, its exit marker and meter are left and only
   a log line says it ended. When the runner alone is killed, nothing says so until a later box event finds it with no runner.
3. **A push that fails has no record of its own.** A successful one writes `last_push`. The other endings are log lines, some
   shared, and a push cut by a box restart leaves only its start.
4. **A box event marks phases only.** A push beside the phase gets no mark. A story suite that ends after an event is recorded
   as failed; one that is cut off keeps `running` in its record, and `result` and `status` print it as cut off.
5. **A change with no test is reported as a red suite** by the push: the gate exits 7 and the runner names only 6, 8, 9 and the
   guard's 3, 4 and 5.
6. **The agent's exit code is thrown away.** The phase script only touches `.exited`.
7. **Exit codes are not fixed across commands.** `start` exits 0 when a runner is already running, and 1 for a box event, bad
   settings and a missing login alike. `pushing wait` exits 1 on time-out. An unknown command exits 0. `suite result` with no
   commit exits 1. The runner's own exit cannot be read: it runs detached and ends its own terminal.
8. **The log has several writers and is free text** (runner, a hook, the context-budget hook, the evening scheduler). Those three
   others stamp a fixed time zone while the runner uses the product's; the log collector reads one zone name only.
9. **`STOPPED` covers two things:** the owner's stop and a login failure.
10. **Nothing proves which runner is alive, and a phase whose window vanishes is not noticed.** The check is "the terminal
    session exists", which a phase's window also satisfies, and the loop that watches a phase does not look for its window.

What branch `chain/harness-31` changes (merged into `main` on 24 Dec 2026; the points above are `main` with it):

| Before it | With it | What the contract needs |
|---|---|---|
| one thing at a time: a phase, or the push before it | the next phase starts while a push is tested | several tasks open at once, lines interleaved: a reader keys on `task`, never on order |
| a story's full suite ran in the checkout, inside a phase | `suite start` runs it detached in a clean copy, outliving the phase | its own task kind, started and ended by the suite script |
| no record of a suite | a result file per commit, `result` exits 0, 1, 2 or 3 | codes 0, 1 and 3 kept; 2 also for a missing argument |
| `stop now` ended the runner and its phase | it also ends the push and the suite | each gets its own end; a push that had gone through is `task.done` |

Branch `chain/harness-24` (merged into `main` on 24 Dec 2026) added a hook that says whether a test run, push or deploy took
effect. If a build wants it in the stream, that is one more `task.notice`, not a change to the contract.

## 9. What the two readers read

Both read `events.jsonl` and nothing else of the runner's, and run one command of it, reconcile, before they show what is open.
The present state is a fold over the stream: the open tasks and what each waits on, the last end of each kind, the last
`push.held`, box events not yet seen. No second state file is written.

**A later MCP server** (local, for the same user):

| Offers | From |
|---|---|
| `status`: the fold | the stream |
| `events(after_seq, limit)`, `task(id)` | the stream |
| `wait(task, seconds)`: the end event, or "still running" | the stream |

Read only, apart from reconcile. No tool starts, stops or pushes, and none ever marks box events seen: that is the owner's own word. An agent can be
the caller, so it must not be able to change the runner through it.

**A later VS Code extension:** watches the file and reads from its last `seq`. A status bar line (running, waiting, held), a
list of tasks with their ends, and a notification for a wait on the owner or a permission prompt, a `task.error` and a holding
`box.event`. It names the session to open by its title: the runner has no link to it today. Start and stop, if ever offered,
call the runner's own commands and show the exit code from section 6.

## 10. An invented example

```json
{"v":1,"seq":41,"ts":"2030-01-05T09:00:02Z","type":"runner.started","run":"r-0105a","data":{"max":3,"mode":"normal"}}
{"v":1,"seq":42,"ts":"2030-01-05T09:00:09Z","type":"task.started","run":"r-0105a","task":"0105-1430-p1","data":{"kind":"phase","n":1,"tier":"light","effort":"high","story":"DEMO-12","session":"Autopilot 1"}}
{"v":1,"seq":43,"ts":"2030-01-05T09:21:40Z","type":"task.waiting","run":"r-0105a","task":"0105-1430-p1","data":{"on":"usage_limit","retry_at":"2030-01-05T09:51:40Z"}}
{"v":1,"seq":44,"ts":"2030-01-05T09:51:41Z","type":"task.resumed","run":"r-0105a","task":"0105-1430-p1","data":{}}
{"v":1,"seq":45,"ts":"2030-01-05T10:12:03Z","type":"task.done","run":"r-0105a","task":"0105-1430-p1","data":{"result":"done","usage":{"calls":40,"peak_context":90000,"reread":2100000,"output":31000}}}
{"v":1,"seq":46,"ts":"2030-01-05T10:12:10Z","type":"task.started","run":"r-0105a","task":"push-1111111","data":{"kind":"push","commit":"1111111111111111111111111111111111111111","commits":2}}
{"v":1,"seq":47,"ts":"2030-01-05T10:12:15Z","type":"task.started","run":"r-0105a","task":"0105-1542-p2","data":{"kind":"phase","n":2,"tier":"strong","effort":"xhigh","story":"DEMO-13","session":"Autopilot 2"}}
{"v":1,"seq":48,"ts":"2030-01-05T10:40:00Z","type":"task.error","run":"r-0105a","task":"push-1111111","data":{"code":"suite_failed","exit":1}}
{"v":1,"seq":49,"ts":"2030-01-05T11:02:30Z","type":"task.error","run":"r-0105a","task":"0105-1542-p2","data":{"code":"no_status","exit":1}}
```

A push task's id is `push-<short commit>-<seq of its start>` when the same commit is tried again; a suite's likewise. An id is
never reused.

## 11. Tests a build would owe

Two writers at once keep lines whole and `seq` rising. A second end is refused. A killed runner, phase, push and suite each get
one end at the next reconcile, and the right one when their own records say they passed. A suite started after a dead one does
not keep the dead one open. A `status` during the meter writes nothing. `stop now` on a push that had gone through ends it done.
A crash between the open file and the start, or between the end and the removal of the file, gives neither a missing nor a
second end. A cut last line is
skipped. Each status word, flag and push outcome maps to the row in section 7, on invented run folders. Each exit code in
section 6. No event carries text from a command or a session.

## 12. Not designed

Rotating or trimming the file (a guess: a few hundred lines a day at most). Two runners on one state folder. Reading from another
machine. A client that changes anything.
