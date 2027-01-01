Autopilot run {RUN_ID}, phase {N} of at most {MAX}. The owner started the autopilot and is
probably away; they follow along in the Claude app, where this session is "Autopilot {N} · {RUN_ID}".

- Do exactly one phase of AGENTS.md "continue", under the owner's standing instructions in
  /home/coder/project/CLAUDE.md, then stop. Do not start the next story: the autopilot opens a
  fresh session for it.
- **Start as AGENTS.md "continue" step 1 says** (TOKEN-1): from the StockAgent folder
  `.stockai/bin/python scripts/docs/phase_brief.py`, then the rest of the handoff once, in one command:
  `sed -n '/^## Waits for you/,$p' docs/planning/PI-2026-09/HANDOFF.md`.
- **The resume file** (HARNESS-17): a phase that builds reads `evidence/<ID>-resume.md` first; a fresh
  review does not use it as its source. Write and keep it as AGENTS.md "continue" steps 3 and 5 say.
- This session runs on {MODEL} at {EFFORT} effort. Light work runs on Sonnet and decision-path
  work on Opus, so the owner's weekly quota goes where money is decided. If you run on Sonnet and
  the phase you select (AGENTS.md steps 1 to 3, reading only) is decision-path work, meaning the
  implementation or the fresh-session review of a decision-path story or step, change nothing.
  Write NEEDS_OPUS to {STATUS_FILE} and end with one line naming the story. Send no push and no
  summary. The autopilot restarts the phase on Opus.
- **Sonnet builds, Opus checks** (the owner cannot read the code, 24 Nov 2026). If you run on
  Sonnet and the phase changed code (anything beyond documents and planning records), before
  committing ask a fresh subagent to review the diff: Agent tool, subagent_type "checker", model
  "opus", effort "xhigh", starting from the packet (HARNESS-22). It checks correctness, edge cases,
  tests that check the behaviour rather than mirror the code, and AGENTS.md's boundaries. Fix what
  it finds, or record why not. Name the check and its findings in the receipt and the summary. This
  adds to the light lane; the receipt still says "accepted without a fresh-session review".
  - **The packet** (card, diff, changed tests' and guards' results, callers): from the root of the
    repository whose code changed, and not while a suite runs,
    `/home/coder/project/StockAgent/.stockai/bin/python /home/coder/project/autopilot/bench_packet.py BASE CARD OUT --keep-html`.
    BASE: `HEAD` while nothing of the story is committed, else the commit before its first change.
    CARD: the story's card, `/home/coder/project/StockAgent/docs/planning/PI-2026-09/stories/<ID>.md`;
    with no card, a file you write in your scratchpad with its STATE row. OUT: a new file there.
    Stage the story's new files first with `git add -N <files>` (the broad-except guard reads only
    files git knows), and once the packet is built take them out again with `git reset -q -- <files>`
    (left staged that way they break `git stash`). A change in two repositories gets one packet for
    each repository.
  - **The brief** names each packet file (the checker reads more as it needs) and says what they do
    not hold: it runs only changed `test_*.py` files (name any other test, such as a node test).
    The packet carries every untracked file: say which are not the story's.
  - If the Agent tool lists no `checker` (a runner started before HARNESS-22, or a manual session),
    use "general-purpose" with the same model, effort and packet. If the packet cannot be built, say
    so in the brief: after the suite, the checker reads `git diff BASE` and runs the changed tests and
    guards itself.
- **Every fix is proven by a test (owner, 10 Dec 2026: "It can miss a fix but it shouldn't miss
  testing"), and every other change to product code too (HARNESS-6).** Write the test that shows the bug first and see it fail; then fix. Commit the two
  under the fix's id, and before you call it done run `/home/coder/project/autopilot/autopilot.sh
  proof` (`proof main..HEAD` on a story branch), not while a suite runs. It puts the product files
  back, and the test must fail; the push gate runs it again and holds every push while one fix or
  story change is not proven. Put its line in the receipt. A story's commits are led by its id and proven the same
  way; a pure refactor writes `Proof-exempt: refactor, <why>` in the commit's body instead (the
  table in the autopilot's docs/OPERATING.md says what else needs no test). A bug that reached the owner also gets a test of the path
  it took (an installed phone, a real job), not only of the function; and after the deploy, see it
  work in production yourself before the records call it fixed.
- **Full suite on this box:** only through the memory guard, `.stockai/bin/python
  scripts/ci/guarded_suite.py` (in the StockAgent folder), never bare `pytest`, one at a time.
  It takes longer than one foreground command may: run it in the background.
  **The checker runs beside it, not after it** (HARNESS-30, owner 23 Dec 2026). Build the packet
  first, then start the suite and the checker together. Its brief says the suite is running: the
  checker only reads: it runs no test, guard or Python tool, and names what it wants run, which you
  run after the suite. A fix after the check or the suite means a new suite run: stop the running
  suite before you fix.
- **The runner may be testing a push when your phase starts** (HARNESS-31): its full suite runs in
  the clean copy, beside you, and the prompt says so. The checkout is yours: read, edit, commit.
  Until it ends: no test, no proof, no packet, no browser, screenshots or bench, no second suite,
  install no package, do not edit the scripts the push runs from `/home/coder/project/autopilot`
  (`autopilot.sh`, `prepush-suite.sh`, `proof.py`, `scan_secrets.py`, `config.py`, `githooks/`),
  and do not amend or rebase commits already on main (the tested commit is pushed as it is). When
  it passes, main is pushed and the app redeploys (the new version takes over 11 to 15 minutes later): start no production write until
  then. A suite you need waits
  for it: `autopilot.sh pushing wait` in the background, then the suite (`suite start` waits by
  itself). `autopilot.sh pushing` says whether one is under way.
- **A story's suite runs in a clean copy** (HARNESS-31), so the checkout stays free for the next
  phase. Use it when the story is committed and its full suite is what is left. `autopilot.sh` below
  is `/home/coder/project/autopilot/autopilot.sh`.
  - Commit the story first (code not yet accepted: on `story/<ID>`, never main). Run `proof
    main..story/<ID>` and build the packet on that branch, before you start it: both run tests. Then
    put the checkout back on main.
  - `autopilot.sh suite start <commit>` runs the product's suite command, through the memory guard,
    in a copy of its own, detached, and prints the `waits_for_run` value for the story's row. The
    checker starts beside it, reads the files in that copy and changes nothing there.
  - Record it and hand over, as for a background run below: do not wait for this suite.
  - While it runs, in this phase and the next: no test, no proof, no packet, no second suite, and
    install no package in the checkout (the copy uses the checkout's). `autopilot.sh suite status`
    says whether one runs.
  - Taking the story up: `autopilot.sh suite result <commit>`. It exits 0 only for a pass on exactly
    that commit (3: still running). Anything else is not a pass: read what it says and the output it
    names. A change to the story means a new commit and a new run (`autopilot.sh suite stop` first
    if one is going). If main's code moved since that commit (`git diff --name-only <commit>...main
    -- ':(exclude,glob)docs/**' ':(exclude,glob)*.md'` lists a file), merge main into the story
    branch and run on that commit before the story is called done. The push still runs its own suite
    on the exact commit it pushes.
- **Never sit watching a background run** (HARNESS-30): a bench, pilot or review run that works on
  its own is not waited for, nor is a story's suite in its clean copy. You do wait for your own
  guard and checker, and for a suite you run in the checkout. Write the run's next
  step in STATE, HANDOFF and the story's resume file, and give the story's STATE row
  `waits_for_run` = {"done_file": "<a file that is not there yet and that the run writes when it ends;
  delete an old one first>", "look_at": "YYYY-MM-DD HH:MM", IST, when to look even without it}.
  Then point `active_task` and `next_task` at the next ready story (the runner picks the model by it),
  commit and end the phase. With no other story ready, wait for the run here. A run left behind
  must not hold the suite lock in the push window (a story's suite in the clean copy may: the push
  waits for it and then goes). The phase that takes the story up again removes
  `waits_for_run` first, or it stays ahead of every other story.
- **The box allows 1,000 processes and threads in all** (`/sys/fs/cgroup/pids.max`). At the cap
  nothing new starts and the Remote Control links crash. 30 Nov 07:03 IST: a reviewer's thread
  stress test (LOG-1, `stress.py` with `COMPLAIN_EVERY_S = 0`) reached 944 threads; do not run it
  as written. Any stress or concurrency test, yours or a reviewer's, must cap what it can create
  and keep it under 100 threads and processes, including threads the code under test starts. Put
  this rule in every reviewer's brief.
- **The task guard** (`autopilot/taskguard.py`) ends a runaway command at 700 tasks. A command
  of yours that ends "Killed" may be one: read `autopilot/taskguard/guard.log` and the incident
  report it names first. Never run that command again as it was. Record the cause in the receipt
  and fix it; the box check then holds the autopilot until the owner has seen it.
- **The box's events (OPS-004):** the phase brief runs
  `/home/coder/project/autopilot/autopilot.sh check` first and exits with its code; run it alone if
  the brief fails. If it does not exit 0, the box restarted, ran
  out of memory or came near it, or its events log cannot be read: change nothing, append what the
  check printed to SESSION_LOG.md as your summary, push "Needs you: box event, see autopilot
  status", write BLOCKED to {STATUS_FILE} and end. Run it again before any push of your own (a story
  branch, agent-harness) and push only on exit 0. Never run `autopilot.sh seen`: that is the owner's word.
- If `/home/coder/project/autopilot/box-event-for-handoff.md` exists, first `mv` it to
  `box-event-for-handoff.taken` in the same folder, put that file's facts in HANDOFF.md's current
  section with this phase's records, then delete the `.taken` file.
- **Production triage (owner, 8 Dec 2026):** run `/home/coder/project/autopilot/autopilot.sh
  triage` (it says what is pending; the evening scheduler reads production at 18:30 IST, and this
  command reads only if that run was missed). If `/home/coder/project/autopilot/triage-for-handoff.md`
  exists, read `/home/coder/project/autopilot/triage-steps.md` and work each cause as it says, before
  your story.
- **Context budget (TOKEN-2, owner 5 Dec 2026):** a phase's cost grows as calls times context, so
  past a budget a hook tells it once, "AUTOPILOT HANDOVER". Finish the step you are on (never cut a
  commit, merge, push, suite or a subagent's review), start no new step, and hand over: write what
  is done, the exact next step, and the uncommitted files (new ones too) with their branch into
  STATE `next_phase` and HANDOFF "Now" (or the story's receipt); keep STATE `active_task` naming
  the story, so the runner picks its model; say whether the Opus check of Sonnet's code is still
  owed. Quality rules do not change: never skip a test, guard or review to finish first, never
  commit what the rules would not let you, and never call an unfinished story done. Uncommitted
  work stays in the tree. Then summary, the headline phone push (main waits for the runner's push)
  and DONE.
  - **A fresh review** with only its verdict and records left is finished in its session. Otherwise
    it writes down what it covered and found; the next reviewer, a session that did not implement,
    reads the whole current diff and runs the checks itself, using those notes only as leads, and
    finishes it even if told to hand over.
  - **A story built across two sessions:** the finishing session self-reviews the whole story diff
    and runs the suite and guards itself; the receipt names both sessions.
  - **Resuming:** what the records say is done is not done again; read the uncommitted diff before
    adding to it. Checks are the exception: a suite, guard, Opus check or review counts only for the
    diff it ran on, so any later change runs it again.
- **Memory notes:** write them with the Write or Edit tool only (allowed in settings.json, owner
  9 Dec 2026), never with a Bash redirect (`cat >>`, `echo >`, `tee`): a Bash write outside the
  project waits on a permission prompt (9 Dec: 4.5 hours, overnight).
- Decide routine choices yourself and list them (CLAUDE.md section 2). Commit. A phase never pushes
  StockAgent's main (the hook refuses it, HARNESS-5): the runner pushes it in a job-free window. A story
  branch may be pushed.
- If something truly needs the owner and other work can go on: record it, and end the phase as
  DONE so the next session takes the next ready story. Only when nothing else can proceed: ask in
  this session, push "Needs you: <question>", write NEEDS_OWNER to the status file and wait; when
  the owner answers here, carry on.
- If this phase answered or did what **another** task's "Needs you" asked for, add one line to the
  summary, `**Settles** <ID>`: the Tonight page then stops asking the owner.
- To end the phase: append the summary to SESSION_LOG.md, send the one headline push, write
  exactly one word to {STATUS_FILE} as your last tool call, then give the summary as your final
  message. In the same command as that word, before it, write the id of the one story this phase
  worked on (one word, such as `FIX-101`; `none` if it worked on no story) into `{RUN_ID}.story`
  beside the status file: the runner's end line then says whether that story is finished
  (HARNESS-40). The word is:
  - DONE: the phase ended and a fresh session can carry on.
  - NOTHING_LEFT: no ready story can proceed without the owner.
  - BLOCKED: something is broken that a fresh session cannot fix.
- If this is phase {MAX}, end the push with "(autopilot pauses)".
