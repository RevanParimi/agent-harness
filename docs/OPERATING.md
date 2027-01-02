# Operating guide

Every command, hook and setting of the harness, as it runs its first product (StockAgent) on its owner's box.
What the project is: the [README](../README.md).

Runs StockAgent's "continue" (AGENTS.md) one phase per fresh Claude session, in the tmux session
`autopilot`. Each phase is a Remote Control session, listed in the Claude app as
"Autopilot N · <id>".

| Command | Effect |
|---|---|
| `autopilot/autopilot.sh test` | One cheap session that sends a test push to your phone. Run this first. |
| `autopilot/autopilot.sh start [N]` | Start; at most N phases (default 6), then it pauses. |
| `autopilot/autopilot.sh status` | What is running or waiting, every Claude session at work on the box however it was started (`sessions.py`, HARNESS-33), the box's last 5 events and its memory now, the last phases with their model calls and tokens, and the last log lines. |
| `autopilot/autopilot.sh check` | Has the box restarted or run short of memory since the owner last looked? Exit 0: nothing new. |
| `autopilot/autopilot.sh seen` | The owner has seen those events: `start` works again. A session runs it only at the owner's word. |
| `autopilot/autopilot.sh health` | Append yesterday's box health line to `SESSION_LOG.md`, once a day. `health --day 2026-11-26` prints that day's line and writes nothing. |
| `autopilot/autopilot.sh triage` | What the production triage found; reads only if the evening run was missed (`--force` reads now, `--status`, `--report` the observations, `--handled FP ID`, which also acknowledges an app backlog issue in the app). |
| `autopilot/autopilot.sh tidy [--look]` | What is new since the clean-up review (CLEAN-008); moves and deletes nothing. |
| `autopilot/autopilot.sh sweep [--look]` | Removes our own finished runs' leftovers in /tmp now; `--look` only counts them. The scheduler does it daily at 18:30 IST. |
| `autopilot/autopilot.sh evening [on\|off]` | The daily scheduler (18:30 IST): start it if missing and say its state; `off` keeps it down until `on`. |
| `autopilot/autopilot.sh start triage [N] [a\|b]` | One phase that files the triage's causes as tasks, then phases only for a P0. The scheduler passes N=1: it files only; fixes wait for the owner's start. |
| `autopilot/autopilot.sh login a\|b` | Renew that account's Claude sign-in, without it landing on the wrong account (below). |
| `autopilot/autopilot.sh stop` | Let the current phase finish, then stop. |
| `autopilot/autopilot.sh stop now` | Stop at once. The conversation is kept (`claude --resume`). |
| `autopilot/autopilot.sh pushcopy [on\|off]` | Where `main` is pushed from: the runner's clean copy (`on`, the default) or the checkout itself (`off`). Holds from the next push, without a restart. |
| `autopilot/autopilot.sh suite start\|result\|status\|stop` | A story's full suite on a named commit, in a clean copy of its own, detached, so the checkout stays free (below). |
| `autopilot/autopilot.sh push [off\|on]` | When the waiting commits go out. They go by themselves, with or without an autopilot run; `off` holds every push (the owner's switch), `on` lets them go and tries a held commit again. |
| `autopilot/autopilot.sh pushing [wait\|next]` | Is a push under way (its suite runs beside the phases); `wait`: until none is; `next`: exit 0 while a push waits for the box and goes first. |
| `autopilot/autopilot.sh page` | Start the phone's status page and the Tonight page if they are not running, and say their addresses. |

What it does:

- **Next phase:** when a session writes `DONE`, the runner closes it and opens a fresh session with "continue". `DONE` means only that a fresh session can carry on, so the end line in `autopilot.log` and `status` adds the story and what STATE says of it (HARNESS-40): finished; built, its fresh review is owed; blocked; NOT finished: context budget reached; NOT finished (status); or STATE gives no status for it. The phase names its story in `runs/<id>.story` (the first id there counts; `none` for a phase with no story); where it names none, the story STATE named at its start is shown, said to be that, and never blamed on the context budget. Tests: `tests/test_harness40.py`.
- **Models and effort (23-24 Nov; effort by lane 3 Dec 2026, TOKEN-1):** the runner picks Opus when the next story's lane in STATE.json starts with "decision path", and Sonnet otherwise. Opus phases (decision-path building and fresh reviews) run at `xhigh`; Sonnet phases (light work) at `high`, except a story awaiting a fresh review, which keeps `xhigh`. A Sonnet session that selects decision-path work changes nothing, writes `NEEDS_OPUS`, and the runner restarts that phase on Opus. When Sonnet changes code, an Opus subagent reviews the diff at `xhigh` before the commit (`protocol.md`): the `checker` agent in `agents.json`, which the runner passes to every phase as `--agents`, started from the packet `bench_packet.py` builds (HARNESS-22, measured by HARNESS-20). No daily cap: usage limits are waited out. The settings are at the top of `autopilot.sh`.
- **Reading less (TOKEN-1, 3 Dec 2026):** a phase's cost grows as model calls times context. `protocol.md` has each phase start with the phase brief (`StockAgent/scripts/docs/phase_brief.py`, one call under 6 KB); reading in batches is AGENTS.md's rule. `token_report.py [days]` prints the median calls, peak context and tokens re-read per phase, once per model call and, beside it, per transcript line as before TOKEN-2 (the baselines' way; 3 Dec: 259 / 355K / 55M, about twice the true calls and re-read).
- **Context budget and meter (TOKEN-2, 5 Dec 2026):** `CONTEXT_BUDGET` at the top of `autopilot.sh` (200,000 tokens; 0: never). After a tool call `context_budget.py` (a `PostToolUse` hook in `settings.json`) reads the latest call's context from the phase's transcript; past the budget it tells the phase, once, to finish its step, write the next one into the records and end with `DONE`; the runner opens a fresh phase, which counts toward N. It waits while a merge or rebase is open or a git commit, merge, pull, push, rebase, cherry-pick, revert or the guarded suite is running (the first wait is logged), and ignores subagents' tool calls. The budget is read at `start` (`CONTEXT_BUDGET=300000 autopilot.sh start` for one run). When a phase ends the runner writes its calls, peak context, tokens re-read and output (counts only; subagents not counted) to `autopilot.log`, `runs/<id>.meter` and under the phase's `SESSION_LOG.md` entry; `status` shows them.
- **An estimate shown before a phase (HARNESS-8, 25 Dec 2026):** before each phase the runner collects the log and runs `est_record.py`, which keeps an estimate (units and hours at work, "not proven") for the stories that wait (what is left out: `docs/ESTIMATOR.md`); the phase's story is shown with its own in `autopilot.log`, `runs/<id>.estimate` and `status`. It calls no model and holds no phase. No spending limit (owner, 22 Dec 2026). What an estimate is and what is judged: `docs/ESTIMATOR.md`, "The record". Tests: `tests/test_harness8.py`, `tests/test_est_record.py`.
- **Three failed tries at one error (HARNESS-9, 23 Dec 2026; built, on only when `settings.json` names it):** `three_tries.py`, a `PostToolUse` and `PostToolUseFailure` hook, counts per error, not per call: a failing test by its name and error line, a crash by its traceback's last line, any other failed command by its program, error line and output. A test or crash counts again only after code changed (an inline script: after it changed); polling waits, timeouts, empty searches, safety-rail refusals and subagents count nothing; a pass of the same tests, or of the same program and subcommand, resets. On the third try the phase is told to stop: record the question with the recommended option the message gives, push "Needs you" and end the phase. State: `runs/<id>.tries.json` (redacted error lines and hashes, no command text). It only tells: nothing is blocked. Not seen: a failed command that runs no test or script, piped into another (`deploy | tail` exits 0), a background run's result, a log only read with `tail` or `grep`, the summary-only "FAILED" of a whole-folder run, a deliberate red (a test written first, a mutation check) is counted like any other. Nor: a change only to a `.md` or `.txt` file a test reads, or under `/tmp`, is no change; two failures that print the same words are one error (a `curl` 404 for two addresses; pytest's cut summary with no `E` line shown). A scratch file named through a variable or a `/tmp` folder (`cat > $S/probe.py`, `cp x /tmp/s/`) is taken for code. Tests: `tests/test_three_tries.py`.
- **Did it really happen (HARNESS-24, 24 Dec 2026; on when `settings.json` names it):** `effect_check.py`, a `PreToolUse`, `PostToolUse` and `PostToolUseFailure` hook (give it `timeout: 45`), looks at the effect and says one line: `EFFECT CHECK: confirmed: …`, `not known: …` / `not known yet: …` (no answer, nothing to read; never "it happened" or "no change") or `no change: don't retry blindly, don't assume it worked (…)`.
  - **A test run:** its output (or a file the command wrote anew) shows tests ran; no test, or a test file that did not load, is no change. Errors with no test named read as not known, as do `go`, `cargo` and `npm` failures.
  - **The suite:** its guard log has a verdict for a run started by this call, with the commit ("uncommitted or new files" named; a part of the suite is called that; a git step before it in the line means the commit is not told). A background run is said once, on a later tool call; its own refusal is read from the file it writes, and a run that waits first is followed for 95 min.
  - **A push:** `git ls-remote` shows the branch at the pushed commit; a push with nothing to send is no change.
  - **A deploy:** the runner's push (`runs/last_push`) is followed on later tool calls of any phase: origin's `main`, then `railway deployment list --json` (at most every 10 min, for a day) until the live deployment is that commit or holds it. A session's own `railway up`/`redeploy` must have started a new one.
  - **A step behind one that can fail** (`test -f x && …`, `…; git push`, `if …; then`) is "no change" only when something shows it ran (git's own words, a run in the suite's log); otherwise it is not known.
  - **It only reads:** it never pushes, deploys or runs anything again and never blocks. Each call has 15 s (under `timeout`, so it ends even if the hook is killed), the hook 40 s; a failure lets the phase go on.
  - **HARNESS-9's count:** a "no change" behind a command that reported success is a try (same file, same stop), so a push that failed behind a pipe now counts. A failed command stays `three_tries.py`'s to count.
  - **By hand:** `python3 -I effect_check.py push REPO BRANCH [COMMIT]` and `… deploy REPO [COMMIT]` (exit 0 happened, 1 no change, 2 not known).
  - **Covered elsewhere and left as it was:** the runner's own push (`git push`'s exit), the pre-push suite (its exit), `proof.py` (a test fails without the change), StockAgent's `check_github_ci.py` (CI's verdict).
  - **Bench and review runs** (`AUTOPILOT_RUN_ID=work`) are left alone: `bench_run.make_settings` leaves the hook out, and the hook itself does nothing there.
  - **Not seen:** a command inside `bash -c`, `flock -c` or a script, or started by tmux; a background single test file or push; a deploy when no phase runs after the push. Not known by design: a push of every branch, tags or a delete, `--git-dir`, a `pushurl`, a folder named by an unset variable, a deploy to another service.
  - Tests: `tests/test_effect_check.py`.
- **`decide.py` (HARNESS-11; `autopilot.sh` still decides, decide.py only runs beside it):** what the runner does next, as plain functions, facts in and one action out, with no tmux, git, clock or files: a phase's turns, the retry, how a phase ends, the next phase, `start`, the push and the wait for a window. It copies the runner, also in the places judged wrong. `tests/test_decide.py` runs the runner's own functions beside it on the same facts: a change to a decision those tests vary fails there until `decide.py` says the same. They do not see what a stand-in replaces, nor what `decide.py` says it leaves out (model and effort, P0 choice, the push copy).
- **The shadow record (HARNESS-12, 25 Dec 2026):** the runner appends what it saw and did to `shadow/runner-<start>.trace` (between phases, the push, the wait) and `shadow/<run id>.trace` (each turn of a phase), with shell builtins that cannot fail. After each phase, and after its last push, it starts `shadow.py`, detached and never waited for, from the copy of it and `decide.py` that the runner made in `shadow/code/` as it started (errors: `shadow/replay.err`). It asks `decide.py` with the same facts and writes `shadow/report.txt` (every difference, both answers) and, after 5 nights with phases, `shadow/done`. By hand: `TZ=Asia/Kolkata python3 -I shadow.py shadow` (the zone decides which night a phase counts for). Not recorded: `start`, the box look before a phase, how the run ends, the waiter's sleep. `shadow/` stays out of git.
- **A story's suite in a clean copy (HARNESS-31, 24 Dec 2026):** `suite start <commit>` makes a copy the way the push's is made (`push_copy`), in its own folder, `<push copy's parent>/story/<name>`, so the push can make its copy anew whatever runs there. `story-suite.sh` then runs the suite command from that commit's `harness.toml`, through the product's memory guard and its one-suite lock, in a session of its own, so it goes on after the phase that started it. It prints the `waits_for_run` value for the story's row. `suite result <commit>` exits 0 only for a pass on exactly that commit (1 not a pass, 2 no such commit, 3 still running). Never a pass: a red, refused or killed suite, `suite stop` or `stop now`, a copy whose commit or files changed or that is gone, a box event, a verdict that could not be written (a full disk). One story suite at a time. While it runs: the push waits for it (its proof runs tests too), a phase that starts is told to do light work only, and the context budget does not wait for it. `autopilot.sh proof` is refused while a suite runs. A push that had to wait goes before the next story suite, or suites back to back could hold it all night. **HARNESS-38 (31 Dec 2026):** the same when any other guarded run held the box, and browser checks wait too: `harness-ui/run/box.sh` asks `autopilot.sh pushing next` (exit 0 while a push waits and could still go: a runner, commits on main, the window open for the suite's minutes, its one push not had). Once under 45 minutes of the window are left (with `push.check`; a fixed window counts to its end), or no look at the push has renewed the mark for 90 minutes, it counts for nothing. A browser check steps back for 90 minutes in all (`BACK_S`), then takes its turn: PAPER-3's driver reads no mark, nor does a phase's own guarded run or a script that locks the file itself, so one that only stepped back could wait for the whole window. The push itself still looks only between phases, so the box can stand free until the running phase ends. `autopilot.sh status` has one line for the box: who holds it and who waits. Tests: `tests/test_harness38.py`. Records: `runs/suite/<sha>.result`, `.done`, `.log`. The phase's rules are in `protocol.md`. Tests: `tests/test_story_suite.py`.
- **The next phase starts while a push is tested (HARNESS-31, part 2; owner, 24 Dec 2026):** between phases the runner makes the clean copy, starts the gate and the suite on that commit beside itself and opens the next phase, which is told so (no test, proof, packet or second suite until it ends). One push at a time (`flags/push.lock`, which the suite inherits); exactly the tested commit is pushed, though main moves on, and not if main was rewritten and no longer holds it. `stop`, the last phase and a box event let the runner end only when the push has; `stop now` ends it and logs how many commits still wait. A story's suite started meanwhile waits for it. With `pushcopy off` the push runs from the checkout, before the phase, as before.
- **Needs you:** the session pushes "Needs you: …" and waits. Answer in that session in the Claude app; it carries on.
- **Permission prompts (owner, 30 Nov 2026; 9 Dec):** `settings.json` allows phases to read their own memory folder, and since 9 Dec (owner: "always allow it") to write it with Write and Edit, never a Bash redirect (the read rule was unproven in interactive sessions: a headless test could not reproduce the prompt). Any Claude dialog that waits 5 min on a phase's screen ("Esc to cancel", "Allow this …?", "Do you want to …") sends one phone alert through a small Haiku session, as `test` does; the runner never answers a prompt itself. `--add-dir` for the memory folder was tried and removed: it opens a trust question at startup that held a phase 43 min.
- **Safety rails (HARNESS-3, the owner's beta grant of 9 Dec 2026: phases run in `bypassPermissions`):** the same `pretool_bash.py` refuses, in phases and their subagents, a git force push (`--force`, `-f`, `--force-with-lease`, `+refspec`, `--mirror`), a recursive `rm` outside `/tmp`, `/var/tmp`, `~/replay-scratch` and rebuildable caches (also `find -delete`/`-exec rm` and `git clean -f` outside them; `find -type d -empty -delete` passes), marking box events seen (`autopilot.sh seen`, `box_events.py seen`: the owner's word, HARNESS-35), and a command that deletes production data (`railway ssh` with an `rm` outside its `/tmp`, a file-removing call, `DELETE FROM`/`DROP`; `railway down`/`delete`) unless it carries `BACKUP_RECEIPT=<a non-empty file written in the last 24 h>`. **Only the runner pushes StockAgent's `main` (HARNESS-5, the owner's inbox of 14 Dec 2026):** the same hook refuses a push whose destination is `main` or `master` (or a pattern, or `--all`), and a push with no refspec or `HEAD` while `main` is checked out, from StockAgent's folder or any worktree of it (found by its git directory, not its name; an unknown folder or an unrunnable git counts as StockAgent). A story branch (`git push origin story/<ID>`) and the `agent-harness` repository stay open; the runner's own push does not pass through the hook. The owner's way: a session started with these settings (`--settings autopilot/settings.json`; an ordinary session has no hook and needs nothing) and `AUTOPILOT_OWNER_PUSH=1` in its environment (read from the hook's environment, never from the command; ignored whenever `AUTOPILOT_RUN_ID` is set, and each phase script unsets it, since tmux hands a new session its server's first environment); a force push stays refused even then. Also seen: `-c push.*`/`remote.*.push`, saved `push.default=matching` or a pushing/mirror remote, a branch set to push to main, abbreviated long options (`--al`), `--git-dir`/`GIT_DIR`, a remote whose address names StockAgent, `xargs git push`, and since 29 Dec 2026, for every rail, a command behind `flock` or `unshare`, or started by `tmux new-session`, `new-window`, `split-window`, `respawn-*` or `run-shell`. Not seen: a branch name built by `$(echo main)`, `git -C a -C b`, aliases, `env -C`, `git rebase story/X main`, a hook that crashes on 1,000 nested `$(` and then judges only the first folder. A `git checkout`/`switch` earlier on the same line is followed when it is `&&`-chained to the push in the same folder (a branch it creates, or `main`, which holds for the whole worktree and through `( )`; a checkout of an existing story branch is not trusted, so push from a branch that is already checked out). Also not seen: a checkout or `git config` inside `bash -c`/`eval` carried to the push outside it, or the reverse; a branch name from a loop variable or `${B:-main}`; a later `;`-separated checkout replacing an earlier main one; a config write, `branch -u … main` or `remote add/set-url` earlier on the line is taken as a risk. A guard against mistakes, not against someone trying to get past it; what it does not see is in StockAgent's `stories/HARNESS-3.md` (a push from a script file, `gh pr merge`, a line piped into a shell, a command run from Python). Manual sessions do not have it. Tests: `tests/test_pretool_bash.py`.
- **No connector call waits for a click (owner, 30 Dec 2026):** `pretool_connectors.py` refuses at once the `claude-code-remote`
  calls that show an approval card (seen to hold a turn for up to 3,950 s) and every tool there nobody has seen answer; in a phase
  also the owner's claude.ai connectors. Wired in `settings.json` for phases, and in `~/.claude/settings.json` for chats.
- **No secret leaves the box (HARNESS-15, the owner's inbox of 14 Dec 2026):** `scan_secrets.py` (standard library only) scans what a commit or a push would publish with a short list of high-confidence rules (private-key headers, the key shapes of the services in use, `.env` and key files, secret-looking assignments, bearer tokens, URL passwords) and prints the file, line and rule, never the value. `githooks/` (pre-commit, pre-merge-commit, commit-msg, pre-push) runs it in StockAgent and in this repository (`core.hooksPath`, set by `autopilot.sh secretscan install`, which the runner and the push gate also run); `prepush-suite.sh` scans `origin/main..main` once more before the suite (exit 8 holds the push and writes one INBOX line, or, if the scan could not run, a message only) and checks that the hooks and `secret-scan-ignore.txt` are as committed. `pretool_bash.py` (rule 6) and `pretool_files.py` refuse a phase's `--no-verify`, a changed `core.hooksPath`, and any write to the ignore file, the hooks, the switch or git's own config. The ignore file (`repo | path | rule | fingerprint | until | reason`) changes only at the owner's word. The way back is one switch, `scan_secrets.py --switch off` (the owner's; `autopilot.sh secretscan status` shows it). A hit: take the value out; a false alarm: `git stash` the change and write it under "Needs you". Not seen (named in `evidence/HARNESS-15.md`): values under 20 characters, camelCase names, JWTs, `Basic` auth; the Bash rail is a guard against mistakes, the hooks and the gate are the real line. Tests: `tests/test_scan_secrets.py`, `tests/test_pretool_secretscan.py`.
- **A phase idle without a status (owner, 9 Dec 2026: "fixed and monitoring ... automatically"):** 15 min after a turn ends, and every 5 min while it stays idle, `rescue.py` (reads `/proc` only) ends the phase's stale wait loops: a Claude background shell, over 10 min old, testing `pgrep -f PATTERN` while nothing real matches the pattern (the loop, Claude and its shell wrappers do not count; a shell running any real work is never touched). Claude sees the shell end and goes on. It also ends orphaned Claude shells of finished sessions that only sleep, after 3 h. Otherwise the phase gets a reminder listing its background shells, at most 3 a phase (was once). An idle stretch of 60 min with nothing running in its shells sends one phone alert; a phase found busy then is looked at again, so it is alerted if its work ends and nothing wakes it. A phase that waits on live work outside its terminal (a background shell that names it: a bench or replay driver in its own tmux server, or a real process by its `pgrep` pattern or literal PID; a `$VAR` PID, another tmux session or a watched web job is not seen; a pattern as broad as `python3` also matches the box's always-on processes) is neither reminded nor alerted, for up to 6 h; after that work goes it has 5 min to wake by itself (HARNESS-19, 17 Dec 2026: a phase waiting on the bench was called idle). A session that has worked since its last turn ended (its transcript, or a subagent's) is not idle. None of it while a box event holds. On 9 Dec phase 3 sat 2 h 45 min on two such loops (the pattern was in their own command line and in Claude's prompt). A `PreToolUse` hook (`pretool_bash.py`) refuses such loops in phases: start long work with `run_in_background`, or wait on a PID. The runner's part takes effect when a runner starts; the hook at each phase start.
- **Usage limit:** a `StopFailure` hook flags it; the runner types "continue" into the same session every 30 min until it works.
- **Claude login problem:** the runner stops and writes the reason to `SESSION_LOG.md`. It cannot push, since pushing needs Claude. `autopilot.sh login a|b` renews the sign-in.
- **Decisions:** sessions take the recommended option and list it in the summary. Questions only you can answer are recorded and the next ready story goes on; a phase waits only when nothing else can proceed.
- **Nobody is asked for a push (owner, 1 Jan 2027: "you should not ask any users on these things"):** `pusher.sh`, in tmux `pusher`, looks
  every 5 minutes while no autopilot run is there, starts no session and spends no tokens, and pushes through the same gate in the next
  window. A held push is tried again in the next window, and at once when `main` has new code; the second hold is one line in the inbox,
  and so are commits that waited 36 hours for any reason. After two holds of the same code it is tried once a day. The runner, `page` (after a box restart) and the evening scheduler (twice an hour) start it again if it has gone.
  "stop autopilot" does not stop it: `push off` does. The proof before the suite holds the box, so no other run slows its tests, and a
  failed proof names the test (the whole output: `runs/proofs/last-failed.log`).
- **Commits and pushes:** sessions commit without asking. Main is pushed (fast-forward only, after the full suite passes on that exact commit) only when the product says it may be, and outside that only at the owner's word (owner, 30 Nov 2026). The product says it with `push.check` in its `harness.toml` (HARNESS-34, 24 Dec 2026), or with the fixed `window`, `never_day_of_month` and `blackout` in its place. StockAgent's check is `scripts/ci/push_window.py`: no job of the app runs and none is due in the next 40 minutes, worked out from the app's own job timetable. The runner asks it in the clean copy of the commit that goes out, so unfinished work in the checkout cannot answer for it: before the suite (`--for 45 --live`: still open when the suite ends, and the app asked) and again just before the push (`--live`); any answer but open pushes nothing and is asked again. A window has one push, and while a guarded run holds the box nothing is asked. The gate first runs the product's one-second checks of its notes (`check_resume.py`, `check_handoff_size.py` and `check_reviewed_code.py`, where it has them; the last only reports until 16 Jan 2027, HARNESS-42), so a note over its size limit is named at once and not after a half-hour suite (30 Dec 2026). The commit hook refuses such a note already when it is saved (`check_notes.py`, on what is staged). The gate then also runs CI's other document steps with the product's own Python (HARNESS-43, 2 Jan 2027: one broken link went red on CI and the deployment was skipped): `scripts/docs/check_kt_docs.py`, `check_watches.py` and the architecture map's `check.py`, where the product has them; a failing one prints its last lines and holds the push. CI's code guards are not repeated here, since the suite runs them on the real tree. A document step added to CI is added to the gate's list by hand. No proof or suite starts beside another guarded run (the prepush gate exits 6). **Unfinished work holds no push (HARNESS-16, 14 Dec 2026):** the runner makes its own clean checkout of `main`'s exact commit, `~/autopilot-push/StockAgent`, new for each push, and the proof, the secret scan, the suite and the push run there; uncommitted or untracked files and another branch in the checkout stay behind, untouched, and `status`, the log and `SESSION_LOG.md` name them. `.stockai` and the `node_modules` beside each `package.json` are links to the checkout's, so the tests use the packages installed there. A copy that cannot be made holds the push and says why; a folder in its place that is not the runner's is moved to `StockAgent.aside-<time>`, never deleted. The way back, read at each push: `autopilot.sh pushcopy off` (the checkout itself, only when it is on `main` with no unfinished file; TOKEN-2). Otherwise commits wait and the runner pushes them between phases, or at the end (waiting up to 48 h for a window). **Documents wait for code (HARNESS-30, 23 Dec 2026):** when all that waits changes only StockAgent's `docs/` and the `.md` files at its root, the runner holds it for the next code push, at most until `docs_alone_from` (StockAgent: 04:00 IST; with a check they go alone only in the 4 h from then) or until one is 20 h old, so documents no longer run the suite and redeploy the app on their own. That wait never blocks work (owner, 5 Dec 2026): a `start` while the runner only waits for a window takes it over within about 10 s (flags `push_wait` and `takeover`), and the new run pushes in the window between its phases. A runner in a phase, the pre-push suite or a push is never taken over. The test run before a push is `prepush-suite.sh`, which runs the suite under StockAgent's memory guard (`scripts/ci/guarded_suite.py`: two steps, stopped over 2,400 MB anon; its log is `StockAgent/analysis_data/test-guard/guard.log`). **CI-1's trial (31 Dec 2026):** where the product has `scripts/ci/ci_trial.py`, the gate gives the commit to GitHub on `ci-trial/<sha>` just before the suite, after the secret scan, and notes the suite's verdict after it; neither step can hold a push, and the script stops after ten compared pushes. Tests: `tests/test_goals.py`.
- **Ends:** after N phases, on `NOTHING_LEFT` or `BLOCKED`, after two sessions in a row exit without a status, or on a box event (below).
- **Cost per story (TOKEN-3, 5 Dec 2026):** `python3 -I token_report.py --stories [--since "YYYY-MM-DD HH:MM"]` (IST) adds up every `continue` phase of a story, on both accounts, from the story named in the phase's last `SESSION_LOG.md` header: phases, tokens re-read, calls, output, and the story's size from its commits on `main` (files and lines changed, tests added; planning records and the generated map left out). Accepted means `done` in `STATE.json`. A phase cut off before its summary names no story and is listed on its own line, so its story reads too cheap. Subagents are not counted.
- **Cost per accepted story (EFF-50, 17 Dec 2026):** `python3 -I token_report.py --cost [--since "YYYY-MM-DD HH:MM"] [--each]` reads `logs/harness.db` (kept after the transcripts are deleted) and prices every model call, subagents included, at API prices (a measure of use, not a bill): dollars and tokens per accepted story, by lane and by workflow (who built, who checked), by token type, by model, an estimate of where the tokens come from, a check against Claude Code's own session totals, and what the log lacks. The yardstick EFF-50's bench is judged by.
- **Lean start, lever A (TOKEN-3):** `LEAN_START` at the top of `autopilot.sh`: `off` (as now, since 7 Dec 2026: the replay did not prove parity, so every phase starts full; TOKEN-3 closed on it), `on`, or `ab` (each story gets a side when its first phase starts, lean then full by turns, in `lean-ab.tsv`). `on` and `ab` need a new proof of parity and the owner's word. The value in the file counts, read when a runner starts: a runner already running keeps the one it loaded. A lean phase starts with `--strict-mcp-config`, the `engineering@synced` plugin off and the Artifact tools disallowed. `token_report.py --ab` shows both sides (re-read per file changed, the median context at call 2, missing-tool errors by name, tests added) and whether each side has 4 accepted stories.
- **Replay pilot (TOKEN-5, 7 Dec 2026):** `python3 -I replay.py order|next [--max N]|run STORY SIDE K [--check]|report`. One run is one fresh interactive `claude` session in tmux (its own server, `tmux -L replay`; Sonnet, high; account b only) in a scratch clone under `~/replay-scratch` at the story's parent commit (no remote, later commits pruned, `git push`, `railway` and `gh` refused, no Railway or Claude Code session variables), lean or full; afterwards its measures (n, S, W, R, warm or cold), the held-back tests and the guards go, as counts, into `replay/results.jsonl` (`checks.jsonl` for the trial) and the clone is deleted. One at a time (`replay/lock`); a phase runs `next --max 4` in the background and never with a suite or a push. Closed 7 Dec: 3 of 12 counted, parity not proven, the full start is kept; run no more without a new plan. The plan and pass rule: StockAgent `docs/planning/PI-2026-09/evidence/TOKEN-5.md`; tests `tests/test_token5.py`.

## The product's settings: `harness.toml` (HARNESS-10, 23 Dec 2026)

What is the product's own sits in `harness.toml` at the root of its repository, read by `config.py` (standard
library); `harness.toml.example` is a commented example. The runner finds the repository by `AUTOPILOT_REPO`
(default: the first product's) and reads everything else from the file: the time zone, the workspace, the
state folder, the owner log, the push copy and what is linked into it, the tracker, the suite command with its
log and time limit, the push window with its exceptions, the documents-only hour and the hold story.

- It is read **as committed on `main`**: an unfinished edit or another branch in the checkout changes nothing.
  A runner keeps what it read until its next start; `prepush-suite.sh` reads the suite command afresh from the
  commit it is about to test.
- Every setting is required and no other is accepted, so a mistyped name cannot silently drop a rule.
- Missing or bad: `start` says why and starts nothing; the push gate exits 9; `status` shows the reason;
  `stop`, `check` and the pages still work.
- The state folder must still be the harness's own: the hooks and tools write beside their code.
- **The push gate's command is now the product's:** a commit that changes `harness.toml` changes what gates the next
  push. Bare pytest is refused when it is named as a program or module; that catches the plain mistake and no more.
- Not yet read from it: the other tools' own paths (`prod_triage.py`, `proof.py`, `evening.py`, the hooks,
  `settings.json`), the prompts, and the account folders. `agentlog.py` still reads only log lines stamped `IST`, so
  a product in another zone, and a refusal for a bad file (stamped `UTC`), do not reach the harness log.

## Every session on the box (HARNESS-33, 24 Dec 2026)

`sessions.py` lists every Claude session at work, however it was started: the autopilot, another track's script, a bench
run, by hand in a terminal or from the Claude app. It reads `/proc` (the connection is in the process's environment),
Claude Code's own `<config>/sessions/<pid>.json` and the end of each transcript; it calls no model. `status`, and so
the status page, groups the rows by model connection: working, waiting for a test run, idle or stuck (a question on
screen, or a turn with no write and no real work for 60 min), the task, who started it and its last write, plus one
line when a run is on and no model works. Titles and tasks only, never message text. A task is one the session wrote a
record or a commit for, or is named for; otherwise a card it read, shown with a `?`. The phase brief shows the other
sessions with the files and folders they touched in the last 6 h. Not seen: a file written by a command whose path
is not in it, and a session on another machine. Tests: `tests/test_harness33.py`.

## Requests a script answers (HARNESS-25, 24 Dec 2026)

In a chat started in the harness's workspace, these whole requests are answered by a script and no
model is asked (zero tokens); capitals and a closing `?` or `.` do not matter:

| Say | Answer |
|---|---|
| `autopilot status`, or `status` before the session's first reply | `autopilot.sh status` in a few short lines: phase and task, what needs a look, the last phase, the waiting push. The Claude app cuts an answer after some 550 characters; the whole text is on the status page |
| `push window`, or `is the push window open` | the last line of the product's own `push.check` |

Anything else goes to the model, also a longer sentence with those words and a later `status`, which
asks Claude how its own work stands. So does every failure: the installed command ends in `|| true`.
Closing old sessions stays with a session: only its `archive_session` tool can archive one.

**It is off** (owner, 24 Dec 2026, after trying it on the phone): the app frames an answer as a stopped message, and
the owner prefers Claude's own status table. Do not switch it on again unless the owner asks.
`python3 -I answer.py on|off|show` adds, removes or shows the `UserPromptSubmit` hook in each
`~/.claude*/settings.json` (a linked one once); Claude Code reloads hooks, so running sessions get the
change too. A prompt with a file or picture goes to the model. A product with a fixed push window and
no `push.check` gets no window answer. Tests: `tests/test_harness25.py`.

## The status page (TOKEN-1, 3 Dec 2026)

`status_page.py` serves `autopilot.sh status` as a small page on `127.0.0.1:8766`. Open it at
`<code-server address>/proxy/8766/`, behind code-server's own login: looking costs no tokens.
`status` runs only when someone looks, at most once in 30 s, and the page reloads each minute.
One request is served at a time. It runs in tmux `statuspage`: `start`, each phase and
`autopilot.sh page` bring it up if it is missing, and one line in `~/devbox/boot.sh` after a box
restart (the owner's word of 3 Dec). Stop it with `tmux kill-session -t statuspage`.

## The Tonight page (HARNESS-UI-1, 11 Dec 2026)

`ui/server.py` shows one night of the autopilot (18:00 to 08:00 IST) from the harness log: what
finished, what failed, what needs the owner, cost and context, and each session in detail. Open it at
`<code-server address>/proxy/8767/`. It reads the log read-only and loads nothing from any other
site. How a row becomes words: `ui/RULES.md`. It runs in tmux `tonight-ui` and comes up as the
status page does (`start`, each phase, `autopilot.sh page`, so also after a box restart); its errors
go to `logs/tonight-ui.log`. After a change to its Python files, stop it
(`tmux kill-session -t tonight-ui`) and run `autopilot.sh page`; the page's own files are read on
each load.

## Box events (OPS-004, 26 Nov 2026)

The box writes `~/devbox/events.log`; `box_events.py` reads it and never writes it. At the start of
every phase and before every push, a `BOOT` (a restart), `OOM_KILL` or `ANOMALY` (anonymous memory
over 4,000 MB) that is not yet marked as seen **holds** the autopilot. `RC_EXIT` alone does not. A
log that is missing, unreadable or without a single event line holds it too: that is not "all clear".

While held:

- no next phase and no push, also not after the last phase;
- nothing is typed into a phase: no retry after a usage limit or an API error, no reminder;
- a phase that is still working may finish; then the runner ends. A phase that cannot go on (a
  restart, a usage limit, an API error, an exit) is marked `INTERRUPTED`; its conversation is kept
  (`claude --resume`). No time limit ends an idle phase: if one is stuck, `stop now`;
- a phase ended on purpose (`stop now`, a login problem) reads `STOPPED`, never interrupted;
- the event goes into `SESSION_LOG.md` and into `box-event-for-handoff.md`, which the next phase
  moves into HANDOFF.md;
- `autopilot.sh seen` lifts the hold at once, also in the middle of a phase: a reminder
  that was held is sent (HARNESS-35).

**To go on:** look (`autopilot.sh status`), then `autopilot.sh seen`, then `autopilot.sh start`.
`start` refuses while an event is not seen, so a restart is never resumed from by itself.

## The daily health line (OPS-005, 26 Nov 2026)

`box_health.py` appends one line about the IST day before to `SESSION_LOG.md`, at the first start of
a day: `autopilot.sh start`, before each phase, or a session's `autopilot.sh health` (the owner's
`CLAUDE.md`, section 8). No daemon, no state file: a start that finds the line writes nothing. A
day's line is written only by a start on the next day: if nothing starts then, that day gets none,
and it is not filled in later (`health --day` can still print it while the logs hold it). It reads
`~/devbox` and never writes it. The runner gives it 60 s.

| In the line | From |
|---|---|
| peak anon, when, samples | `mem.log`, one sample a minute, so a shorter peak can be missed; a full day is about 1,440 |
| OOM kills | `events.log`: how far the kernel's counter moved (`OOM_KILL`, and `BOOT`'s `oom_kill=`) |
| restarts | `events.log`: a `BOOT` line's time less `pid1_up`, each restart once |
| RC exits (link A) | `events.log` `RC_EXIT`, account A's link; account B's exits go to `~/.claude-b/rc-exit.log` and are not counted |
| sweep freed | `sweep.log`: the fall in file cache over each sweep, added up; "not recorded" for a day it does not reach |

A log that cannot be read, or holds nothing as old as the day, is said so, never counted as 0. A
log that begins inside the day says from when (and `mem.log` also to when it reaches). A day without
a memory sample says its counts may miss events. The line holds, starts and ends nothing.

## Task guard (30 Nov 2026)

The box allows 1,000 processes and threads in all. At the cap nothing new starts and both Remote
Control links crash (30 Nov 07:03: `taskguard/incidents/20261130-0703-root-cause.md`).
`taskguard.py` runs in tmux `taskguard` (`autopilot.sh guard`; `start` and each phase start it if it
is missing; it does not start by itself after a box restart).

| At | It |
|---|---|
| every minute | logs tasks, memory and who holds them (`taskguard/guard.log`) |
| 500 tasks | logs every 2 s |
| 700 tasks | stops, reports and ends the largest runaway command of 300 tasks or more; writes `TASK_KILL` |
| a refused start, or 700 with no such command | writes a report and `TASK_LIMIT` |
| a link server exits | logs `LINK_EXIT`, then the screen's last lines (the crash text) |
| the memory logger is gone | logs it and runs `~/devbox/boot.sh` |

`TASK_KILL` and a `TASK_LIMIT` with a refused start hold the autopilot like a box event. The `TASK_LIMIT`
of 700 tasks with nothing refused ("no single runaway command to end") is written down once in
`SESSION_LOG.md`, shows in `status`, and holds nothing (HARNESS-35, 24 Dec 2026). A report in
`taskguard/incidents/` names the processes, thread names, working folder, the script that ran, who
started it and the two minutes before. It never ends the editor, Claude, tmux or the box and
autopilot scripts. Thresholds come from a full test run on 30 Nov (peak 327 tasks, the test command
about 200); at about 500 new threads a second it overshoots its trigger by about 90.

A runner reads `autopilot.sh` as it goes, so replace the file with `mv`, never edit it in place. A
runner keeps the rules it started with; a new rule reaches it at the next `start` (`protocol.md` and
`prepush-suite.sh` are read afresh, so those reach it at once).

Files: `autopilot.log` (runner), `runs/` (per-phase prompt, launcher, status), `flags/` (hook to runner),
`box_events.py` with `box-events.json` (what is written down and seen; it does not grow) and
`box_health.py` (the daily line), `status_page.py` (the phone's page), `token_report.py` (tokens per
phase), `context_budget.py` (the hand-over hook), `box-event-for-handoff.md` (at most 20 lines, until a phase takes it), `tests/` (run with
`python3 -B -m unittest discover -s /home/coder/project/autopilot/tests`),
`/home/coder/project/SESSION_LOG.md` (the 20-40 line summary of every phase, which is also each
session's last message in the Claude app; the push is its one-line headline).

## The daily production triage (owner, 8 Dec 2026)

`prod_triage.py` reads production read-only through the Railway CLI (`railway ssh`, a piped probe
that imports no product module): every alert in `data/delivery/alerts_sent.jsonl` since the last
triage (text for ops alerts; counts only for alerts about members' stocks) and the `app_logs` rows at
ERROR or CRITICAL (the app's own level; WARNING and INFO are not read), grouped by logger and a
normalised template. Since 9 Dec it also reads the witness (SA-042): Healthchecks.io checks that are
down, with their last failure ping's body (e.g. `partial:reviews 42/43`), through the API key in
`~/.hc_api_key` (never printed); a job that never ran sends no app alert, so only the witness sees
it; an unreadable witness is a note (the read was partial), never a failed triage.
Since 9 Dec (PERF-1, owner: "add such things which are not errors") it also reads the app's HTTP
requests of the last 7 days with `railway logs --http --json`, one call per deployment in the window (listed with `railway deployment list`; the CLI shows one
deployment's requests, keeps the newest 5,000 lines and refuses more; the whole read has a 100 s deadline): per method and path, p50 and p95 of
the judged window (the last 24 h, or since the last read if longer). A path (at least 3 requests) with p95 over 3 s, or over 3x its median of the days
before (at least 10 requests, and over 500 ms), and every 4xx/5xx that took over 10 s, is a cause
like an error (source "HTTP metrics"). Path ids are folded to `:id`; only method, path, status,
duration and time are kept. An unreadable read, or a capped one whose kept lines do not reach the judged window, is a note and the partial banner (a cap that only shortens the baseline is a plain note), and a
partial read reaches a phase even with no cause. The first sensor of devops-product's
HARNESS-ARCHITECTURE 2.5; the phone-size synthetic check is a later card. Each cause has a fingerprint in `triage/seen.json`. New causes, causes back after
3 quiet days, and causes no phase has marked handled go to `triage-for-handoff.md`; the next phase
works them first (`protocol.md`): a P0 FIX when a daily job's output stops, a BACKLOG entry for
another defect, or "noise", then `triage --handled FP ID`. The evening scheduler runs it once a day
(below); `start`, each phase and `autopilot.sh health` read only when the last good read is over 30 h
old, so a missed evening is made up for and an earlier read never takes the evening's place; the day's report is
`triage/<date>.md`; `status` shows a line. It stops if `railway status` does not name
carefree-renewal. A report: it never holds, starts or ends a phase.

### The evening scheduler (owner, 10 Dec 2026: "one scheduler is fine ... Go ahead")

`evening.py`, in tmux `evening`, every day at 18:30 IST (`RUN_AT`), after the 16:30 review:

1. `prod_triage.py --force`: a script, no model, no tokens. Up to 3 tries, 10 min apart.
2. One check-in with the witness (Healthchecks.io `evening_triage`, 1 h grace, the owner's Discord):
   done, or failed. A day without a run is a missing check-in. The triage skips this one check.
3. Only when causes wait: `autopilot.sh start triage 1`, once a day, on the account of the last start.
   - One phase, Sonnet at `high`, records only (`protocol-triage.md`): a FIX story, a BACKLOG entry or
     noise for each cause. A P0 goes to `runs/<id>.p0`. Then the runner ends.
   - No fix phase starts by itself, a P0 neither (owner, 12 Dec 2026: "Let the triage run and store the
     tasks for fixes required. But the autopilot should be my command"). The log says which P0 waits;
     the owner's `autopilot.sh start` works it. Commits wait for the push window as always.
   - By hand, `autopilot.sh start triage` (no N) still works the P0s: at most 3, `P0_MAX` (3) phases
     each, 6 in the whole run.

It starts nothing while the checkout has uncommitted files (somebody works there) or the autopilot
runs (its next phase takes the list). After 6 h it gives up for the day: a line in `SESSION_LOG.md`, a
failed check-in, and the list stays. A list a cut-off phase had taken (`.taken`) waits again at the
next run. `start`, each phase and `page` bring the scheduler up if it is missing; `~/devbox/boot.sh`
runs `page`, so it is back after a box restart. Known limit: a review that never started turns DOWN
only at 19:30 (its 3 h grace), so Discord says it that evening and the triage a day later.

The same loop, every 30 minutes, collects the harness log (`agentlog.py`, see `LOGGING.md`) and moves the
owner's finished grants out of CLAUDE.md section 9 (`grants.py`): each bullet there ends with
`[standing]`, `[until: <task ids or a date>]` or `[done: ...]`; a finished one goes word for word to the
archive, an unknown id counts as open, and `status` names bullets without a tag.

**One Sunday slot for every check that only reports (owner, 29 Dec 2026: "group into compatible schedulers instead of
having too many").** `evening.py` runs what is listed in `SUNDAY` from Sunday 18:30 IST, each when it is due, all scripts
without a model. A find is one list in `tidy/` and one line in the inbox; no phase starts. A new check becomes a part of
`tidy.py` (monthly) or a line in `SUNDAY`. The scheduler takes up a new version of its own file within a minute, so it
needs no restart by hand; after a box restart `autopilot.sh page` brings it up.

| When | Script | Names |
|---|---|---|
| each Sunday | `fuzz.py` (`--look` prints only) | what the hooks read wrongly: a crash or a slow reading on the week's real commands and damaged copies, a refused command that passes in another spelling, a program a phase uses that the rails do not look behind. It runs none of the commands |
| each Sunday | `goals.py` (`--look` prints only) | a goal that is missed: `GET /portfolio` or `/ui/bootstrap` taking 500 ms or more in production's last 7 days (read-only, as the triage reads it), or main's GitHub runs at a p90 of 5 minutes or more. One line in the inbox, said again only after the goal was met in between (CI-1) |
| the month's first Sunday | `tidy.py` with `leftovers.py` | files, documents, branches, copies and folders to clean up (below); functions nothing uses or only tests use; documents that name something gone; config switches with a rollback note that nobody has moved for 60 days |

| every day | `sweep_tmp.py` (`--look` counts only) | it **removes**, and only our own runs' leftovers in /tmp: kinds listed in `LITTER`, untouched for a day (pytest's 12 hours, a session's scratch 3 days), used by no running program, no work copy, no commit that is nowhere else. One line in the log. Why: Railway bills the memory that holds them |

Tests: `tests/test_routines.py`, `tests/test_tidy.py`, `tests/test_sweep_tmp.py`, `tests/test_goals.py`.

**The monthly clean-up check (CLEAN-008 step 3; owner, 24 Dec 2026).** `tidy.py`, from the month's first Sunday at
18:30 IST (a box that was off then catches up), also by hand: `autopilot.sh tidy`. No model. It compares the project
folder with `devops-product/docs/cleanup-known.json`, what the full review judged, and names only what is new: a
top-level file or folder that nothing names, a file nothing refers to, a document whose code is all gone, a merged
branch, a finished work copy, a folder grown by more than 200 MB, a folder it cannot read. It moves and deletes
nothing. A find goes to `tidy/` with one line in the inbox; nothing new is one line in the log. Each thing is named
once (`flags/tidy.json`). To keep something it named wrongly, add its path (for a function or switch the line's first word, `repo/file::name`) to `kept_at_step3` in the
known file. A folder under `grows_freely` there (the harness log) counts in no size.

### The expiry calendar (EXPIRY-1; owner, 9 Dec 2026)

`status` has one line from `expiry.py`: what ends within 7 days, else what comes next. The list is
StockAgent's `config/expiries.yaml`, which the app's watchdog warns from each morning. For the two
Claude sign-ins it reads the end date from the sign-in file (that one date, never a token), uses it
over the calendar's and says when the calendar needs correcting.

**Renewing one (HARNESS-39, 1 Jan 2027):** `autopilot.sh login a|b` (`login.py`). The sign-in link approves whoever is
signed in to the browser, so that day b's folder became account a. The command names the email to sign in with and makes the
sign-in in an empty folder of its own. Only when its email and organisation are those of the account's folder is it put in place
(the connectors' own sign-ins stay). Otherwise the old one stays as it was and the account that came is named. A session
that runs it for the owner does so in a tmux window (`tmux -L login`), hands over the link and types in the code they send back;
then it writes the new end date, which the command prints, into the calendar.

### No fix or feature without a test that proves it (owner, 10 Dec 2026; HARNESS-6)

`proof.py` (`autopilot.sh proof [RANGE]`, default `origin/main..HEAD`). Each **fix** in the range (a
subject led by `FIX-<n>`, or starting "fix") and, since HARNESS-6, every **other commit**, grouped by
the story id that leads its subject (else by its own hash), must change a test if it changes a product
file. In a scratch worktree that test must pass with the change and fail with the group's product files
put back. `prepush-suite.sh` runs it before the full suite: exit 7 holds the push and writes one line
into `INBOX.md`, so the next phase writes the test.

| Case (story changes) | Rule |
|---|---|
| Code: `core/`, `services/`, `src/`, `scripts/`, `tools/`; the served screens in `src/frontend/prototypes/` | needs a test |
| Settings: `config.yaml`, `config/` (lenses too), `Dockerfile`, `requirements*.txt` and `.lock` | needs a test; never exempt |
| Documents: `.md` anywhere, `docs/`, the architecture map (`tools/architecture_map/`, its own guards check it) | none |
| Records: `config/milestones.yaml`, `expiries.yaml`, `decision_changes.yaml`; `scripts/ci/*.txt` | none |
| Generated: the map's `model.json` and pages (under `docs/` or the map) | none |
| A `.py` or `.yaml` file that means the same (comments and layout), or ends the range as it began | none |
| A refactor, dead code included | a test, or the line below |
| Tests only | none |

For a refactor, a line in the commit's body, with a reason of four words or more, printed at every run:
`Proof-exempt: refactor, <why>`; or for a commit already made, in an empty commit of the same range:
`Proof-exempt: refactor <hash>, <why>` (a rebase changes the hash: write it again; a line not honoured prints `NOTE` and why). A **fix** has no
exemption and answers for every product file; the one thing left out is a dated register in a commit whose subject starts with
"Records" or "docs" and which changes no other product file (a watch added or closed; B-377). A commit with no story id is its own group; a later
subject led by its hash (`<hash>: its test`) joins it.

So that a test proves what it says, it must fail twice: with the group's product files put back, and
with the files the drift guards read beside the code (the map, its `model.json`, the registers, the
baselines) put back too; the map's own tests (`tests/unit/architecture_map/`,
`tests/frontend/architecture_map*` and `atlas*`) prove only a change to the map. Each file goes back to
before the group's first commit that has to answer for it, so an exempt move stays in place; in a group
with an exempt commit, Python tests that only fail to load are no proof. A revert is a change like any
other: give it a test of the state it returns to.

Limits: one test proves a whole story; a test that imports a new module or name fails without the
change whatever it asserts; putting files back also undoes what another commit between the group's
first and last did to the same files. Proofs are kept in `runs/proofs/`.

The rule behind it (owner, 8 Dec 2026): never pass whole logs to a model. Failures are logged at
ERROR; a level filter and regular expressions find and group them; at most 30 causes a day (the
largest first, at most 200,000 rows read) reach a phase, which turns each into a fix or a backlog
entry. A triage that cannot read production (the app down, the CLI logged out, the wrong project)
is a cause of its own, written once a day, and it tries again before the next phase.

**Only what is new reaches a phase.** Each read starts where the last good one ended (at most 48 h
back); an alert met again in the next window is counted once. A worked cause stays quiet, except:
back after 3 quiet days (reopened), or a cause with a task still seen 3 days after it was worked
("is the fix deployed, and does it work?", then every 3 days while it lasts), or an alert or witness
that comes again with a different text after it was worked (owner, 9 Dec 2026: 8 Dec "1/43" was
FIX-059; 9 Dec "42/43" is a cause left over). Noise stays quiet.

**Observations** (owner, 8 Dec 2026, for the harness product's dashboard): every read updates
`triage/observations.json` and appends to `triage/runs.jsonl`. Per cause: status (`open` not yet
worked, `task` a story or BACKLOG entry holds it, `resolved` 3 good reads since without it, `noise`),
first and last seen, days seen, total, the task, when it was worked and resolved; totals (detected,
open, tasks, resolved, noise, reads); tasks to causes; the last 30 reads. A failed read is never
evidence of a fix. `autopilot.sh triage --report` prints it. A cause from a weekly job can read
resolved before its next run; if it comes back it reopens.
