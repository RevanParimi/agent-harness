# The app's rules

## The shell (`web/pages.js`, `web/shell.js`, `web/parts.js`; tests `tests/test_ui_shell.py`)
- **One list of pages**, `pages.js`: name, question, icon, address. The menu, the phone's bar, the titles and the
  addresses come from it; `server.py` answers the same ids. A page becomes a link the day `ready: true` is set.
  Until then the menu names it under "Not built yet", as plain text with no icon: no entry leads nowhere. Its address says so.
- **An address** is the page's id (`sessions`), Tonight's is the bare one; one session has its own (`sessions?session=<run or id>`), as a task has. All are relative, because behind
  code-server the app lives at `/proxy/<port>/`. Moving between pages keeps the app loaded; Back works; a click for
  a new tab is the browser's. Back returns to the same place on the page. The title names an earlier night.
- **One filter** for the whole app (`Shell.filters`): it stays on from page to page and is drawn by the same bar. A
  page gives it its choices with counts (`draw(view, whole)`); a view with no `span` has no hours. A group that a page's `facets`
  leave out is neither shown nor applied there; it waits for the page it was chosen on.
- **"All pages"** on a phone says under each page the question it answers (`pq`). Tasks and Decisions carry a badge of what is open now
  (`Shell.open`, from the night's `around`); a computer's side menu has it on Decisions only.
- **A planned piece of work is a "task" on every page.** The estimator's tables and the addresses (`?story=`, `?stories=`) say story: the same thing.
- **The menu's badge and "running" line** are true on every page: away from Tonight the shell reads them itself. "Running" is
  `running_now`: every phase, chat and trial of the whole log, as the Sessions page lists them, also what began by day.
- A page is one script that calls `Shell.page(id, { open, close, changed, tick, key, resize })`; what it was still
  reading when it is left never draws over the next page. Shared parts are in `parts.js`: use them, add to them.
- **On a phone** what the thumb needs lies at the foot of the screen (`#foot`), in this order: what may not be so (below), the
  night's arrows and Filter, the pages. The first four built pages sit in the bar; "All pages" lifts the menu as a sheet.
  Tapping the page you are on goes to its top; on an earlier night the Tonight tab is outlined, not filled, and goes to tonight. Held sideways the foot is one line.
- **On a computer every page is in sight in the menu**, also on a low screen (down to 1280x720), the customer's screens as well: with a mouse the entries share the room that is really left, 28 to 44 px high
  (page.css), however many lines what runs takes. What is touched keeps its 44 px, and the menu scrolls behind what runs.
- **A tablet held upright** (761 to 920 px) has the menu as a narrow rail of the built pages. "Not built yet" is left out there.
- **The filter on a phone is one sheet** with every choice, its counts and the hours, and a button that says what it would show
  ("Show 14 sessions"). On a computer the same elements lie in the bar with three menus: `filters.place` moves them.
  The focus goes to the sheet, never to the search field, which would bring up the keyboard.
- **A phone is** a screen up to 760 px wide, or one held sideways: up to 500 px high and 1,000 px wide. `page.css` and
  `shell.js` (`PHONE`) hold the same words; change both.
- **Every page passes the phone check** (`PHONE-CHECK.md`, `phone_check.js`, `tests/test_ui_phone.py`): add the page to
  the test's `pages`, and what it opens to `OWN` in the check.
- **What lies over a phone's page** (`lift`, `lower`; a page uses `Shell.over(shut)`) is one thing at a time: the menu, the
  filter, or what the page opened. The page behind it is dimmed and takes no tap. A tap outside, Escape and **the phone's Back**
  shut it: opening adds a step to the history, shutting it another way takes that step out again, and going to a page uses it up.
  What opens in levels (Tonight's tasks, one task's sessions, one of them; Decisions' questions, a summary) names its level,
  `Shell.over(shut, address, depth)`: each level has a step of its own, added by the tap that opened it. **No step is ever added while
  going Back**: Chrome's own Back passes over a page that adds one without a tap, and the owner would be out of the harness.
  On a computer a page's own panel opens beside the page, which stays live, and Back is Back. So a page changes its
  address only through `Shell.move(address, then)`, never by itself.
- **What has a screen of its own lies over a computer's page too** (`Shell.over(shut, address, 1, true)`, `Screen`): a wide window, the page and the menu wait behind it, and a press beside it shuts it. So opening it draws the screen alone, not the page again. What lay open before it (a list, another task) is kept with the step (`kept('under')`), so that Back opens it again.
- **Its way out is at its foot** (`reach` in the phone check). A page marks what else a thumb needs often with `data-thumb`.
- **Every reading goes through `Shell.read(address)`**, which fails with words for the owner: offline, cannot be reached, does not
  answer (20 seconds), signed out (code-server's login came instead), or the harness's own error. The page then
  calls `Shell.unread(error, when what is on screen was read)`, and with no error once it has read again.
- **One line says what may not be so**, the most pressing first: not read; the log is old (`Shell.behind`: more than an hour
  without a reading, and the night on screen not covered by one); the app has changed since it was opened (each answer carries
  `X-Harness-App`, a sum of the app's files). Red only for the harness's own failure. It is tried again every minute, when the
  phone wakes and when it is online again. Its time is the log's own reading, the same as under the headline.
- **Nights read since the app was opened stay in its memory** (12 at most, gone when it is shut): with no connection the arrows
  and Back still show them. A night never read is not gone to: the one on screen stays, and the line says why (the Tonight tab asks the page first: `stays`).
- **What a page opens is over the page on a phone**, never a panel that pushes it down. **One session, receipt, problem or other record
  fills the screen** (`#detail.whole`, `.screen`, `.slip`), its way back at the foot; what one chooses from (the filter, the night's tasks, one planned task,
  the questions) stays a sheet, with the page still to be seen above it.
- **Tables on a phone are cards** (tests: `tests/test_ui_phone_pages.py`): the name over the whole width and not cut by the page (this track's own rows are shortened by `estimates.py`, as they are whole descriptions), its figures under it, each with its
  own label. Where a real `table` is drawn as cards its parts carry their roles, so that a screen reader still finds a table. A matrix of
  three short columns (Models) stays a table: it fits.
- **Bars on a phone can be read one by one**: `Parts.slides` lets a finger run along them (up and down still moves the page), a tap still picks one, and a page's first chart says so
  until it is used. Never more than 45 days in a row at that width (under 6 px a day): Cost and Health then draw the last 45 and say of how many. Where
  the last 45 hold nothing (an old task alone on Cost), the 45 up to the last day with something are drawn.
  A small chart that a mouse would ask (Trends, by kind) has its figures written on the bars. The weeks under a chart are all written the same way, the day over the month.
- **On the home screen:** `app.webmanifest`, the icons (the menu's mark on the menu's pale violet, drawn once with Chromium) and `sw.js`.
  The phone keeps the app's own files, so it opens with no connection. **It never keeps a reading of the log**: a copy on the phone would lie
  outside the login. A new file of the app goes into `FILES` (server.py), and into `APP` (sw.js) unless it is a script: those are kept in the three pieces that hold them all. A test holds them together.
  Where the browser does not offer to add it, "All pages" says how in words. Not tried on a real phone, nor through code-server's login.
- **`#page` is `aria-busy`** until the page's `open()` has read what it shows, so `open()` gives its promise back.
- **"Needs you" is an open question** (the panel). A session that ended because it could not go on without the owner reads
  **"Stopped for you"** (the Result menu, the badge): the two are counted apart and named apart.
- **The chosen night is carried**: a page that shows one night calls `Shell.carry(night)`, and the links to the other pages with
  `nights` in `pages.js` lead to that night. `Shell.drawNight` draws the arrows; the page answers `night(way)`. With `unit: 'day'` or `'week'` they go by those.
- **Back brings a page as it was left**: `kept()` gives what to keep (a list's order, how much of it is shown) and `open(kept)` gets it. When another page is gone to it is asked `kept(true)`: a page
  may then add what it has open (`open`; Tasks does). A link in what is open that should lead back into it visits with `{ behind: true }`: on a phone its steps stay in the history, and Back adds none.
  `Shell.visit(address, { state: { from } })` opens one thing from a list; `{ instead: true }` puts it in the place of this one, so
  stepping through ten sessions is still one Back.
- **The night's tasks by name** are one line on a phone once there are more than two ("12 tasks: 9 finished, 3 not"); it opens them in a sheet, each with what its newest session says it did and how far the task is, in the words of its last summary when they say more than "done" (`ends`). The arrows of a session opened from one task stay within that task.
  A task there opens its session, or lists them when it has more than one; Back goes one step at a time, and nothing is filtered on the way.

## How soon a page stands (`packs.py`, `phone_speed.js`; tests `tests/test_ui_speed.py`)
**On a slow phone every page shows what it is for within 3 seconds** (Chrome's "Slow 4G", a processor 4 times slower, nothing kept from
before; `PHONE-CHECK.md` says how it is measured). There every answer takes over half a second to begin, so what counts is how often one thing waits for another:
- **One script per page.** `index.html` still names all scripts, in their order; the server gives one in their place, `app.js?page=<id>`, with the shared parts, the page's own script and
  what that leans on, which it reads from the scripts themselves (`Packs.needed`: `root.XLogic`, `XLogic.`). The others come in one more, `app.js?but=<id>`, once the page stands.
  A page gone to before that brings them (`bring`, shell.js), and asks for its own first reading beside them (`ahead`). So a script may use another only through its `…Logic` name, `Parts`, `Shell`, `Pages` or `Glass`.
- **A lost piece never leaves a page waiting for good.** The first piece says of which page and version it is (`Piece`), as the phone's own copy, Tonight's, may stand in for any page's (`sw.js`). The second one
  is asked for by that name, has no stand-in, and runs only beside a first one of its own version. What does not come, or does not answer within 20 seconds, is said, with a button: by the shell, or, when no script came at all, by the few words in `index.html`. They ask once more for a lost style sheet, then say it too.
  A later try for the second piece goes by an address of its own (`&again=`): Chrome lets the same address wait behind the one that never answers.
  No page waits more than 2 seconds for the font. An answer that breaks off half way is "cannot be reached"; "signed out" is only a whole answer that is not the harness's.
- **One sentence stands there until the first answer is drawn** (`wait` in pages.js): the server puts it into the page, and the page says the same while it reads (`Shell.waiting`).
- **The first reading is asked for by the page itself**, in the few words of script in `index.html`, while the scripts are still coming; `Shell.read` takes it when the page asks for the very same
  address (`packs.READS`, `first_reading`; a page with a new first reading changes that). Those words are the only ones that may run in the page: their sum stands in the security header.
- **The first answer of a visit is lighter** on Sessions, Cost, Decisions and Trends (`?first=1`, `Shell.ask`): every row and every figure, but "…" (`night.LATER`) in place of long words that nobody sees yet: what older
  sessions did, the decisions of older summaries. It says `brief`, and the page reads the whole right after (`Shell.later`), which also makes the search whole. A short log comes whole at once. On Cost older days are told in less room (`folded`, cost.py): before yesterday (`hourly`) by the day, and sessions of one day that are alike in all that can be chosen, and in their models,
  as one with their number `n`; every figure of the page stays the same, and the answer grows by about a third of what the log does. On Estimate the first answer brings the estimate that would be asked for next.
  An address that asks for something (`?night=`) gets the whole at once; not so on Cost, whose first answer has all of a day or a task but the hours and the single sessions.
- **What was asked of words that are not here yet has no count** (`Shell.missing`, `Shell.unsure`): a search on Sessions, Cost or Decisions says "Still reading the words to search…", and if they do not come, that not every
  word could be searched, with what was found in the rest. On Cost the hours of an older day and the single sessions say so in their own place; the rest of the page stands.
- **The page's own reading has the line to itself**: the menu's (`pulse`) begins after it, and nothing is read by the clock or a second tap while a page's script is on its way (`tick`). When a page is left, its long words, the menu's reading and what was asked for ahead are dropped if they are still on their way (`aside`, `extra`), and the next page, which may read the same address, asks for itself. Who asks for what is on its way already gets that one (`going`).
- **The font is asked for at once** too, as every page waits for it (the figures are measured with it).
- **Files come packed, without the lines that are only a comment, and are not sent twice**: the browser asks whether its copy is still right (`ETag`, the app's version; Chrome asks that only of a server that speaks HTTP/1.1). A reading and the page itself are never kept (`no-store`).
- **What can wait waits**: the other scripts, the glass, the phone's own copy of the app.
- **Eight requests at once, one reading at a time** (`Few`, `readings`): a file never waits for a reading of the log. There are never more threads than that.
- **What is worked out from the log is held until the log changes** (`night.kept`; the mark is SQLite's own count of changes). Nothing that depends on the time of day may lie in it: how old a question is, is worked out each time.
  `main` reads everything once more by itself within a minute of a change (`read_ahead`), so that nobody waits for it. Health and Rules read files that change every minute, so they are read each time.
- **A page may not move while it comes** (layout shift under 0.1). At the first visit on a phone the white sheet comes with what stands on it (`#page.coming`): an empty one was pushed down by the headline.

# The Tonight page's data: how a row becomes what the page shows

`night.py` reads the harness log (`../logs/harness.db`, see `../LOGGING.md`) read-only and prints one night:

    python3 ui/night.py --night 2027-03-10

The code and this file change together. Tests: `python3 -m unittest tests.test_ui_night` (an invented database).

## The night
18:00 to 08:00 IST (the log is in UTC). A session belongs to the night its phase **started** in; one that starts
between 08:00 and 18:00 belongs to no night. Times in the JSON are minutes after 18:00. "Tonight" asked for in
the daytime is the night that just ended. `earlier` and `later` name the nearest nights that have a session;
`tonight` names the night that is now, which the arrows reach even before it has one. Tonight's address has no
date, so a page left open moves on by itself.

## Sessions and numbers
One session per row of `phases`, joined to its `sessions` row. `totals.no_session` counts phases with none.
`cost_usd` is the session's own total and already includes its subagents; it is empty while the session runs
(`totals.no_cost` counts finished ones without it). `peak_context` and `tool_calls` come from the same row.
`context` is each call's whole input (new, cache read, cache written), thinned to 40 points, peaks kept.

## The phase's summary
The newest `summaries` row with the phase's run id, leaving out hand-written ones (a title with a `manual` part,
or just `autopilot`). A title reads `TASK · step · lane · state`. A phase that wrote it by hand puts its run's name first
("Autopilot 0310-2100-p1 · WEB-41 · …"): that name is dropped, and a lane is never taken for a step. The note is the first bullet of "What I did"
that does not open with "Box check" or "Phase brief" (unless there is no other).
Most summaries before 5 Dec 2026 were filed with no run id. Such a one belongs to the phase that closed with the same heading, to the
minute and the letter (`night.summaries_of`; 117 phases on 23 Dec). Two phases with one heading, or a heading worded otherwise, get none:
a link is read, never guessed. One filed under a phase that handed over to Opus is another session's (the runner's token line goes under the newest
summary): that phase wrote none, so the summary is treated as written outside the autopilot. A run's name at the end of a title is not its state. It tells the task, step, work, result and what was done, but **opens no question** on any night: so old a
question was mostly answered elsewhere. It settles an older one, as before.
One that was stopped for the owner shows its question on its own page, under "It needed you"; one that finished and asked something besides does not.
What became of these old questions is recorded nowhere here, so "Stopped for you" stands without a word on it; Decisions lists them as "older, no answer".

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
| needs you ("Stopped for you") | `NEEDS_OWNER`, or `NOTHING_LEFT` (nothing can proceed without the owner) |
| handed over | `NEEDS_OPUS` (a handover to Opus, not a failure) or `STOPPED` (the owner stopped it, or the sign-in failed) |
| sent back | a review whose state says changes requested, sent back, not accepted or rejected |
| handed over | the state says handed over, in progress, goes on, not finished, or not yet accepted/committed/finished; or the step says "handed over" |
| needs you | the state says blocked or waiting, and then "you", "your" or "the owner" |
| completed | otherwise |

`finished` is about the task, not the session: completed **and** the state starts with "done" or "accepted" and
mentions no review. A build that waits for its review is a completed session of an unfinished task. So is one
part of a task: a task or step naming a slice, stage, step, part or phase with a number or a capital letter
("step B") finishes nothing, unless it is the last ("slice 4 of 4").

A phase with no summary shows what its status word says (`DONE` is "completed") and no task or kind.

A `NEEDS_OPUS` session writes no summary. It takes the task and kind of the session that started within 10
minutes after it ended (the runner restarts the same phase on Opus), and carries `to_opus: true`.

## Needs you
The "Needs you" part of a summary, unless it starts with "nothing" or "none". It shows on the night of the phase
that asked; a phase of the daytime counts to the night that had just ended. It disappears once any later
summary of the same task has its own "Needs you" part: nothing **settles** it, a newer question of a session
**replaces** it ("asked again"). A newer question written by hand, or in a summary with no run id, is listed on
no night, so it settles the old one. A task is its id (`WEB-41 (stage 2)` is
`WEB-41`, and so is `triage + WEB-41`; its watch `WEB-41-W1` is a task of its own).
"Nothing new. Still open: …" settles nothing (`night.stands`).
A summary of **another** task settles it with its own line `**Settles** WEB-41, API-9` (ids on that one line, or a title without an id in quotes;
an id with a single capital counts there). A task named by several ids ("two watches (WEB-42, API-47)") is
settled when the line names all of them.
Not covered: an answer that no later summary records either way; the question stays on that night.
A session that asked reads "Stopped for you · settled" or "Stopped for you · asked again" (a newer question replaced it)
and loses its "?"; the panel says when a question was asked and how many sessions have started since the
one that asked.

## Pushes and usage-limit pauses
From the runner's lines in `events`. A push runs from "push: full suite on …" (at most 90 minutes before) to
"pushed N commit(s)"; one that ended after 08:00 is not this night's. Repeated "usage limit" retries (at most
45 minutes apart) are one pause. **It ends with the autopilot's (or its helper's) first model call after the
limit's line** (`first_call_of`; calls in that same minute do not count), because the runner writes no line when
it goes on. With no such call it ends when a phase starts, or 30 minutes after the last retry. Work between two
limits makes two pauses. Health and Sessions use the same rule, so the pages agree.
A session's `paused` is how much of it a pause covers: it is not work (`paused_in`).
The collector runs every 30 minutes, so the newest lines can be missing: `collected_at` says how fresh the night is.

## Around the night (`around.py`; tests `tests/test_ui_around.py`)
What the log does not hold and the night's page needs: each task's title, what its tests, push and live check
came to (the receipts' own states), the commits that wait, and what is open **now** (tasks for the owner's word,
live checks, those of them due within 7 days or past their day, recent questions). The server makes it ahead, whenever the log, the plan file or the runner's log
changes; `night.json` brings it along as `around`. It is `null` until it is made or when the plan cannot be read:
the page then shows ids alone and leaves those lines out. The first answer never waits for it.

**The titles on Sessions, Cost, Decisions and Trends** (`titles_of`, `titled`; tests `tests/test_ui_titles.py`, `tests/test_ui_titles_browser.py`) do not wait for
that work: they are read from the plan file at each answer (a hundredth of a second) and come with the rows, already in the first answer of a visit. So nothing is drawn twice and
nothing moves. Only the tasks the answer names are sent (about 200 titles, 6 KB on the way). A title changed in the plan shows with the log's next reading.

**The harness's own screens are not in the plan** (`list_of`, `names_in`): their names come from that track's list, `harness-ui/TASKS.md` beside the harness's folder, from the column
"Name" of its tables, at most 60 characters. The plan goes first where both know a task. A row without a name, one with more or fewer cells than
its table (another cell would stand there), a name over 60 characters, a table without that column and a list that cannot be read leave the id alone; a description never becomes a name. The names
say "harness", as the plan's titles beside them are of the product: "production" and "database" mean its own there. "SCR-10R (by hand)" is called as SCR-10R is. Tonight has these names under `names`, apart from `tasks`: nothing else is known of such a task, so nothing is
said of whether it is finished or out. The Estimate page takes the same column first, and only for a list without one the beginning of its words.

## How a task is called
- **Its title first, its id small after it** (`Parts.called`; a session with its step: `Parts.named`). By its id alone when neither the plan nor the harness's own list has a name
  for it, or they cannot be read: watches and triage have none.
- **An id is never broken** at its hyphen ("PR-" on one line, "24" on the next); the step after it may go to the next line. A title and its id stand whole in every row, whatever their length.
- **On Cost, on a phone**, a name has the row's whole width and its three figures stand under it in columns: beside them a title took six lines.
- **Inside a sentence** the title stands in quotes and is cut at 60 characters, at a word, when it has more than 70 (`Logic.quoted`); the id then opens the line under the headline. A title that was cut stands whole on
  the same page, in the rows.
- **One session's screen has its task's title whole and speaks of the session** ("This session grew to 287K"): another of the same task can have stayed within the budget.
- **The search** finds a task by a word of its title too.
- **The phone's filter chip** has the beginning of the title and the whole id. The "Clear" button has the id only.
- **A question that a later summary of the same task closed** says "by this task"; one closed by another names that one, as does one of a chat, whose name others share.

## For the page
A session's `end` and its context minutes can pass 840 (it ran past 08:00): the page clips them for drawing
and for "time worked", and says the real length and end in words. A session that began before 18:00 is on no
night, even if it ran into one.

## What the page says (`web/logic.js`, drawn by `web/tonight.js`; tests `tests/test_ui_page.py`)
- **A task** is every session of one task id on this night. It is **finished** if one of them finished it and no
  later one was sent back, failed or needs the owner. **And the plan does not have it open** (`around`'s `done`): a session filed
  under a task can do another job and end well. Until the plan is read, the log alone decides. Trends counts by the log. A session with no task recorded counts as a session only.
- **Headline:** tasks finished, sessions failed, questions waiting. "New question" and "Nothing new needs you":
  only questions asked on this night are counted; earlier ones stay on their own night.
- Under it, the tasks **by name**, finished and not finished (six of each at most); a name shows its sessions.
  The badge beside "Tonight" counts tonight's questions only, whichever night is on screen.
- With nothing to ask, the "Needs you" panel is plain white, so a failure is the loudest thing.
- **Titles:** a task is called by its title, its id small beside it; by its id alone while the plan is not read.
- **"Out"** (`outLine`): which of the night's finished tasks are pushed, and seen live, with a way to Health's pushes.
  The states, worst first in words: live check failed, repaired since, seen live, out, not out yet (`reachOf`).
- **A task the night left unfinished never reads "Out" alone** (`sinceOf`): the mark is of now, the list of that night. It says "Finished since, out",
  or, while the plan has it open, "Not finished yet", with "part of it is out" when some was pushed.
- **"See the pushes"** goes to that panel of Health (`state.to`), once: a new reading moves nothing.
- **The headline** names the tasks that wait for the owner's word and the live checks **due within 7 days** (`due_of`), not all nine: a sentence that never
  changes is not read. With neither: "Nothing is due in the next seven days." All stand under "Still open".
- **On an earlier night** its questions "have no answer on record"; they do not "wait", as they may be long over. One that calls itself optional is marked.
- **Still open** (`stillOpen`): under "Needs you", what waits today whichever night is on screen, each with its page. A
  condition in a question that is met since ("once pushed") is dropped from it (`met`). A past night with nothing open says "left no question open".
- **Time worked** is the time any session was running (overlaps once), **without the pauses for the usage limit**, as a share of the night, or of the hours
  gone while it runs. **Reviews accepted** counts only reviews that gave a verdict (completed or sent back).
- **Cost** leaves out running sessions and those with none recorded, and says how many.
- **The chart** draws no bar for a figure that was not recorded, and says how many have none. A pause is a veil over
  the bars it covers, its name clear of the budget line. "Budget 200K" is written at the right end of its line, or the left, or in the key: never over a bar. Pushes sit under the
  baseline; a count with no room is left out (the arrow stays). While the night runs, a dashed line marks
  "Log read HH:MM": right of it has not happened yet. Before the night's first reading there is no such line.
- **"Running"** is as of the log's last reading, up to half an hour old, and says that time.

## Filters, search and hours
- Work, Result and Model combine; inside one of them, any chosen value counts. The search looks in the task id,
  the step and the note. "Show all sessions of a task" shows that task alone.
- Each choice shows how many sessions it would give with the *other* filters as they are.
- The hours keep every session that ran inside them (one under a minute counts where it began). A session they
  cut counts **its share by time** of the cost and the tool calls, because the log holds only its totals, and the
  highest context read inside the hours (none read there: no figure, never a guess). The page says so, and its
  card reads "$4.00 of $8.00": the share, and the whole.
- A night with no session has no filter bar, and a filter left on says nothing there.
- Every number follows the filter, **except "Needs you" and "Failed"**, which always show the night's.
- A task is judged finished on all its sessions of the night, whichever are in view.
- The chart keeps the sessions of the hours that the filter leaves out, faded, on the whole night's scale.
- The filter stays from night to night; a single chosen task does not, also when a page left open moves on
  by itself. A night that cannot be read is still named, with one arrow back.

## One session
Its panel shows the whole session, whatever the hours: result, who did what and when, time, cost, highest
context, tool calls, its open question and the "What I did" bullets. The arrows (also the keys) go through the
sessions in view, round at the ends.

## Left out
The mock-up's step strip (Read, Plan, Write, Test) and its A/B choice: the log does not hold them. Task titles are
not in the log either: they come from the plan (`around.py`).

# The Sessions page's data (`sessionlist.py`; tests `tests/test_ui_sessions.py`)
    python3 ui/sessionlist.py                    # every session
    python3 ui/sessionlist.py --id 0310-2100-p1  # one: a phase by its run, any other by its session id

## Which sessions
Every phase (also one with no session record), every chat (`manual`) and every bench trial, newest first. A helper (it has a
`parent_id`; the log calls a trial's helper `bench` too: 41 of them on 23 Dec)
is not in the list: it is counted in the session that started it, and opens from there. `tokens` is all that was read and written
(new, cache written, cache read, output), **with** the helpers'; `peak`, `tools` and `cost_usd` are the session's own row (its cost
already includes them). Task, step, work, result and question come from the same rules as Tonight's (`night.phases_of`). A chat and a
trial have no result ("No result"), except **running**: no cost yet, and a call within 45 minutes of the log's last reading.
A chat is called by the owner's first words in it (or by its task, when it was started for one: "Do the next step of the WEB-41 …"), a trial by its run and step, or by the code of its folder ("Trial r0123456789") while the
log has none. A phase with no summary shows its **last answer** instead, under that name: all that is known of it, not a task read into it.
The page keeps the list and asks each minute with `?seen=<the last reading>`; a log that is no newer answers only that.

## What filled a session
The size of the context before each call is measured. What came between two calls is **worked out**:
1. the model's own writing first: the output of the call before, at most what was added (thinking, commands, files it wrote);
2. the rest to the tools called there, by the length of their answers (evenly when none has a length: a loaded guide or tool);
3. with no tool there, it is a message: a question, a note of the system.

On the real log of 23 Dec the rest came to 2.2 to 2.7 characters a token for eight of ten calls with one answer, commands and files alike, so
length is a fair measure. A context that shrinks by more than 20K at once **was cut back** (25 times in 45,000 calls); smaller losses go
against its own writing. "What filled it" runs from the start, or the last cut, up to the highest point, and adds up to it exactly.
"What each tool brought in" is over the whole session, so it can be more. A picture has no length of its own: with other
answers beside it, it is counted too low.
`growth` has 60 bars at most, each the highest of its calls, with all that came in (`added`) and the group that brought the most (`lead`). Kept per tool: its 8 biggest calls, and the first 12 that failed.
A question's growth is given only when the calls of all questions add up to the session's. Texts are cut at 1,200 and 3,000 characters, and say so.

## What the page says (`web/sessionlogic.js`, `web/sessions.js`; tests `tests/test_ui_sessions_page.py`, `tests/test_ui_sessions_browser.py`)
- **Past the budget** is more than 200,000 tokens of context, counted unrounded. Red is that part, nothing else.
- **The sizes** (under 100K, to 200K, to 300K, over) are bars and a filter in one. Their counts follow the other filters.
- **One line a session** (EASE-6; `line`): when it began, its task by title (the id and the step under it), how it ended, and how high its context went. A chat is its first words, eleven at most. How it ended is a quiet word when that is "completed" or
  "handed over", and a badge when it is more. What it did, its model, tokens, dollars and length are on its own screen, one press away or two; in the order "Most tokens" the figure is the tokens.
- **A day's sessions of one task are one row** (`days`, `group`), where its newest stands, though a chat or another task ran between them; so are a day's bench trials. It says how many, how the last ended, and how many failed, were sent back or stopped for the owner, so that folding hides
  nothing that went wrong; its size is the highest of them. A press opens them under it, each with the first words of what it did; twelve, then "Show all". Nothing is folded in the two orders of size, where one compares sessions, nor when one task alone is asked for.
- **14 rows, then "Show more"**, which counts the sessions left, not the rows. The first answer of a visit has the words of the newest 60 and of every chat (`named_by_words`): a chat has no other name, and 14 rows can reach far back.
- **Under its task a row leaves out what stands above it** (`brief`): after a verb or at the beginning the task's number is "it" or "its", elsewhere it stays; the brackets after it go when the sentence still says something without them. The whole text is on the session's own screen.
- **A search says where it found what a row does not show** (`around`): "Found:" and the few words around it, and the folded row it lies in is open; shut by a press, it stays shut for that search.
- **A night's bad ends stand under its headline** ("1 stopped for you · 1 failed", `ends`), each a press that filters, drawn as one: they may lie far down. Stops that are all settled say so. Not over the whole log, where they are history.
- **A size that is not recorded is not a small one**: the headline says so, and a day with no tokens on record names none.
- **One that failed or was sent back opens with what it did, whole** (`unfold`), as the reason stands somewhere in it and cannot be picked out safely. That is not carried to the next one.
- **On a phone "How big they grew" is one row** that opens the bars; shutting it takes its choice out of the filter.
- **The bars in the list** share one scale of 500K; the few longer ones are drawn cut off at the right, with their figure beside them. In the
  order "Highest context" the longest is the scale, for there it is what one compares. A phone shows the figure alone. Past the budget it is red, and says so to a screen reader.
- **A length** counts from the minute it began in to the minute it ended in, as Tonight does and as the times beside it say.
- **A session over more than one day** names the day at every moment, and its questions stand under the day they were asked.
- **A bar of the growth** says how much came in and which group brought the most of it, and only then the biggest single call.
- **A Read, Edit or Write that took ten minutes** did not work that long: it reads "probably waiting", for the log does not say on what.
- **Every night, or one**: the arrow left of "Every night" leads to the newest; right of the newest night comes every night again. On one
  night "Time" is not offered. The hours chosen on Tonight are not applied here, and are not shown as if they were.
- **One session has a screen of its own** (`Screen`, as a task has; `one`, `sections`), at its address, over the list. **At once:** how it ended, its task, who ran it and when, how big it grew and what filled most of it, and what it asked of the owner or else the first
  sentence of what it did. **Behind a press, one part open at a time:** what it did, how it grew (with what filled it), its figures, its tools (with its biggest calls), what it was told, its helpers. "Most of it" is said from half on, otherwise "the largest part". Parts under
  1% are one line. A tool shows its own calls; the notes of the system are left out until asked for.
- **The arrows** (keys, swipe) go through the list as it is filtered, in time, and stop at its ends; ten steps are one Back, and the part that was open stays the open one. A helper opens over the session that started it, and Back leads there. Opened from another page, its way out leads back to that page.
- **What was read stays readable** with no connection: the last 12 sessions opened are in the app's memory.
- `haiku` has the colour `#B5762A`, checked beside Opus and Sonnet with the validator (worst pair 22.9 for colour-blind eyes, 8 needed).

# The Cost page's data (`cost.py`; tests `tests/test_ui_cost.py`)
    python3 ui/cost.py

One row per session, hour, model and helper-or-not (about 1,500 on 23 Dec, 110 KB sent), so the page does the sums and a filter needs no new
reading. An hour, a day and a week are the owner's clock's (IST); a day runs from midnight, **not** from 18:00 like a night. A token counts in the
hour its call was made, so a session over midnight is on both days, each with its part. A helper's tokens belong to the session that started it.
- **Three kinds of token**, which add up to all: read again (from the cache), read for the first time (new, or written to the cache: also old text
  once the cache had run out, which the log does not tell apart), and written by the model.
- **Dollars** are each call's tokens at the log's own `prices`, as its view `call_cost` does. A model with no price (Haiku) is left out of them, and the page
  says so. Claude Code's own total of a session (the Sessions page) can differ: over the finished sessions of 23 Dec ours is 1.3% lower.
- **What the context was made of** is worked out: what came in before each call is split as on the Sessions page (`sessions.came_in`), and every
  part then counts again at every later call that read it, until a cut. After a cut, what was left is one part. A small loss goes against the model's own
  writing, and past that against all parts evenly. The parts of a row add up to its context exactly.

## What the page says (`web/costlogic.js`, `web/cost.js`; tests `tests/test_ui_cost_page.py`, `tests/test_ui_cost_browser.py`)
- **The headline**: how many tokens, since when, and what took the most of them. With a filter on: how many match, and their share of all in that time.
  "The last 7 days" is a time, not a filter: it says where the tokens of that time went.
- **Tokens first, dollars after**, in every line; a bar of dollars is grey. In the last list a bar is measured against the largest, and says so; elsewhere a full bar is all. A share is never rounded to nothing or to all ("under 1%", "over 99%").
- **The last 7 and 30 days** are whole days, today the last; the last 24 hours are clock hours. So on the Sessions page, which counts back from this minute
  by when a session began, the same choice can hold a few sessions more or less.
- **The bars**: by the hour for one day or 24 hours, by the day up to 62 days, then by the week from Monday (a phone keeps to days, the last 45). A day with nothing keeps its place, and the
  bars do not move under a filter. They are split by work (first, as the headline speaks of it) or by model; the lists below wear the same colours, the
  autopilot's bar being its kinds of work one after the other. Chats, trials and phases with no task are grey, and the Work menu names them so here and on Sessions.
- **One day** has an address (`cost?day=2027-03-10`). The arrows go by days that have a call; right of the newest comes every day. With a mouse a click
  on a bar opens its day; a finger's tap says what the bar is and offers the day under it.
- **"What for"** is who started it and, for the autopilot, which work; its last lines add up to all. In this list, the models and the accounts, choosing
  a line is the shared filter; the other lines stay, with what they would give. A second tap takes it off.
- **A task** in the last list has an address too (`cost?task=WEB-41`, with `day` if one is chosen): Back returns to the list, a new load keeps it. Its
  choice is the shared filter; taking it off takes it out of the address. A task chosen on Tonight or Sessions comes along and into the address. Then its sessions are listed,
  each with every model in its tokens, its helpers' too. Chats, trials and phases with no task are said as one line under it.
- **A phase with no session on record** (25 on 23 Dec, all before 5 Dec) has no tokens; the page says how many are missing, except under a model or an
  account, which are not known of it.
- Tokens per finished task and week against week are on Trends. **For the harness itself:** output of commands is the largest part of
  what is read again.

# The Decisions page's data (`decisions.py`; tests `tests/test_ui_decisions.py`)
    python3 ui/decisions.py

One entry per summary that names a decision or a question: about 560 on 23 Dec, 120 KB sent. Both are read, never judged: a decision is one bullet under
"Decisions I took" ("none" is none; "Nothing trimmed: …" is one), a question is the whole of "Needs you", whatever its lines.
- **A part of a summary** (`night.section`, for every page) begins at its name in bold, at the start of a line or after a full stop ("… none. **Needs you** - may I?"),
  or is the one plain bullet "- Needs you: …". It ends at the next such name. Before SCR-4 those in the middle of a line were missed.
- **What became of a question**, by Tonight's rule (same task, or a "Settles" line): **no longer asked** ("Settled by" when a line names it, "Not asked again by"
  when a later summary of the task asks nothing), **asked again**, and otherwise **no answer on record** for 7 days ("recent") and then **older, no answer**.
  It is never called open or waiting: on 23 Dec 13 of the 16 recent ones had been answered in summaries of other tasks, which no rule can read. So the page says how one is closed.
- **To close one**, a summary carries a line `**Settles** WEB-41, "Why it slowed down"`: the ids, or, for one with no id, its whole title in quotes.
- **"Nothing new. Still open: …"** (also "still yours", "still waits") asks nothing and closes nothing: the task's earlier question stays, on Tonight too.
- **Written by hand**, a question is on Decisions and not on Tonight, which knows the autopilot's only. So Tonight says "The autopilot asks nothing new" and how many
  others have no answer (`elsewhere` in night.json), and leads to them. The recent ones of phases are exactly Tonight's.
- **A question with no session to open** can be read whole here (`summary.json?id=…`): beside the page on a computer, in the sheet on a phone.
- **A subject that names nothing** ("manual", "autopilot", "chat") settles nothing and is no task; such an entry is called by the next part of its title.
- **A night here runs from 18:00 to 18:00**: what was decided by day belongs to the night that had just ended, as Tonight's questions do. A phase counts by when
  it began. (On Sessions a night ends at 08:00.)
- **Who wrote it**: the autopilot (it has a run id), or "Outside the autopilot" (a chat, or a session of another track: the summaries do not tell which).
  Before 5 Dec no summary had a run id: one that cannot be linked and does not say "manual" is "Not recorded".

## What the page says (`web/decisionlogic.js`, `web/decisions.js`; tests `tests/test_ui_decisions_page.py`, `tests/test_ui_decisions_browser.py`)
- **A question's row** holds the first thing asked, whole, and how many more; a lead ("three choices at its top:") and a remark in brackets are left to the full text. Questions from the owner's chats about other
  things ("not a StockAgent task" in the title) are counted and listed apart.
- **A remark in brackets** at the head of the decisions ("nothing is decided") is shown above them and is not counted. Where it says that nothing is decided, or that all are proposals, what stands under it is listed, and named and summed as proposals. Those from other chats have a state of their own in the list of questions.
- **The recent questions with no answer come first and follow no filter, night or search.** Four on a computer (six before EASE-9), three on a phone, newest first, a row each (two lines at most, three on a phone); a row, or "Read all", opens
  every one in full beside the page, at that one. With a filter, a search or a night chosen they are one line, so that what was asked for is in sight.
- **The headline** says those, and what was decided since the newest night began; the whole log's sum is the grey line under it.
- **A decision is one line, a press gives its reason** (EASE-9; `gist`). The line ends where the reason begins: a colon, "because", ", as", ", since", ", so"; or with its first sentence; never inside brackets or a quote. Fewer than six words before a colon are a label ("Left as limits:", "The cost I accepted:"): what follows is the content, so they do not end it.
  A line hides no second decision in silence: where a further sentence is left out, or what stands after the colon tells what was "not built" or "left", or a colon comes after the reason, it ends in "+ more", and a sentence that takes back the first ("It now …", "But …", "Only …") is not cut off from it. A text of 60 letters or less stands as it is written; one with no such place in its first 84 letters stands whole up to 120, else it
  is broken off with "…". "Say if", "tell me if", "your call" and "needs" or "waits for your word" are marked "Asks you", in the row and on its screen, but not the standing rule's word: those words only. A row that hides nothing has a paler arrow. On 3,166 real ones (1 Jan 2027) 281 are broken off, about 1,070 say "+ more", 19 ask; line and rest together hold every letter.
- **One decision has a screen and an address** (`decisions?decision=<summary>.<its place in it>`, the place counted before any search; `Screen.shelf`, `one`): the reason, its task, step, hour, who wrote it and which kind of work, whether its task touches money or
  access, the way to its session; and three parts: what was decided with it, what the summary asked and what became of that, the whole summary (read when that is pressed; its table is a block a row, `table_of`). What was broken off in the list is the title there, whole. Where a short line was all of it: "That is all that was written about it". Where the decision asks and the summary's questions do not: "Only in the decision above". The arrows go through
  its part of the night ("2 of 72").
- **The nights are rows** with what they hold ("173 decisions, money or access: 72"; unfolded only the first, as its first part says the second), and say "Night of": most of a night's decisions are taken on the day after it. From the newest down they stand unfolded until 4 decisions are in sight, three of each task at most, so that one long task does not hide the next; with a night chosen 30 (12); after a search or with a task chosen as many, and not three of a task but all.
  Light work stays a row where its night has other work too, so that it does not stand before what decides about money the night before (`unfolded`; `fit`: a rest of one has no button). Three nights, the earlier ones after a press. What was unfolded stays so on Back; a new filter begins again. Only the night that was pressed is drawn again.
- **Under a task its decisions of that part of the night stand once**, however many summaries they come from, with their number (the hour is on each one's screen); a press on the name folds them. Every task of an unfolded part is named, eight at first. Two chats without a task are two. What is only proposed stands apart and says "Only proposed". The step, the kind of work and who wrote it are on the decision's own screen.
- **The Lane filter** is Proof's, by the names of this page: money or access, light work, not named.
- **Decisions and Questions** are two lists of the same summaries, by night. Every count in the menus, the bars and the tasks is of the list on screen.
- **A night's grey line says its proposals**, as they are not in its sum.
- **A search's headline names the proposals too** ("9 decisions, 12 proposals and 13 questions match"), as the list shows them.
- **The search** wants every word, in the text or in the task's name and step, and marks them. A decision that was found stands there whole, as the word may be in its reason; the others of its summary are on its screen.
- **A question that calls itself optional** ("Optional: …" at the head of all it asks, or "(optional, …)" above it) wears the word "Optional" in its row, in the list beside the page and among the questions, and the panel says
  how many are. One that is optional only in part does not. "If you like" or "no rush" does not make one: that would be a guess.
- **In a night the decision path comes first** (what is bought, sold or sized, how it is graded, the ledger, who can read an account), then work that names no lane, then light work and other chats. Each part is a row with its count, where a night has more than one.
  The lane is the one in the summary's title, or, where that names none, the one all other summaries of the same task name; never judged from its words. It is the task's lane: a decision under "Work that touches
  money or access" can be about the order of the queue. Questions stay newest first and whole.
- **The day** stands in the first question of each day of a night, not in every one. **What opens beside the page does not draw the page again** (`sheet`, not `render`): a tap answers at once on a slow phone.
- A text begins with a capital; a name like `run.sh` stays as it is written.
- **The bars** are nights (weeks past 62), each in its place whatever the filter; a click opens the night, a finger's tap says what it is and offers it.
  With no match there is no chart, and a tie is said as one.
- **How a question closes** is said in the list beside the page; the panel says only that some may be answered already.
- **On a phone** the bars are one row under the list, as the tasks with the most are everywhere (`lifted`), and six questions are shown before "more". "Show 5 decisions" in the filter's sheet leads to the list (`to`).
- A page gives the filter bar its own words with `show` (the sheet's button) and `find` (the search field).
- **On a phone the filter's sheet has a least height**, so that its search field stays above the keyboard also with two groups of choices.

# The Trends page (`web/trendlogic.js`, `web/trends.js`; tests `tests/test_ui_trends_page.py`, `tests/test_ui_trends_browser.py`)
It reads the Sessions page's list (`sessions.json`) and has no reading of its own, so the two cannot disagree.
- **A week** runs from Monday to Sunday by the owner's clock. A session counts in the week it began, a task in the week that finished it. 12 weeks
  are drawn at most; the arrows reach the older ones. One week has an address (`trends?week=2027-03-08`; any day of it will do).
- **A finished task** is one that a session finished and none after that sent back, failed, asked the owner about **or handed over**. On Tonight, which
  judges one night, a later handover does not reopen it; over the whole log it means the work goes on (on 23 Dec: one task still running, one that was
  only looked at again). Of the 138 tasks left on 23 Dec, 137 are done in the planning file and one is not in it. It counts once, at its last finish, with **all**
  its sessions of any week, helpers too.
- **Work beside the autopilot** counts with its task when the session was started for that one task by the fixed words "Do the next … of the WEB-41 …"
  (`sessions.started_for`; its work is "Beside the autopilot", and it belongs to that task on Sessions and Cost too). Else work moved out of the autopilot would look like a saving: on 23 Dec one
  task read 3.8M in place of 53.9M. Such a session is none of the autopilot's in the shares. When the words name several tasks ("WEB-9, 10, 11"), whose tokens
  they were is not known: those tasks have no figure, and the page says so. A chat that only speaks of a task is not counted with it.
- **Not in any task's figure**, and said under the first chart: sessions that name no task or have no tokens on record (51 of 440), bench trials, chats.
- **Upkeep alone** (watches, triage) is not a task to compare: such small jobs would make the typical one look cheaper. They are counted under a week.
- **Typical** is the middle one: half took more, half less. **The average** is lifted by a few large ones; it is split by work. The headline speaks of the typical.
- **The comparison** is this week and the last against the two before them. A change is called one only when chance would make it less than once in twenty
  times: Mann and Whitney's rank test for the sizes and the sessions of a task, Fisher's exact test for the shares. Otherwise "No clear change"; with fewer than
  5 on a side "Too few to tell".
- **Another mix of work is no improvement.** A kind of task (the first word of its name: `FIX`) with 5 or more finished on one side and none on the other moves the
  typical one by itself. The comparison is then made again without those kinds, shown under the row, and **the headline claims a change only if it stays**: else it begins
  "Not clearly better". On 23 Dec: 25% less, but none without 19 large tasks of documenting the app. With no such kind, the largest kind that has
  enough on both sides decides in the same way: if its tasks alone do not show the change, the headline begins "Not clearly better" too. Kinds with fewer than 5 finished tasks are one line.
- **Choosing a kind** fills the search in (`FIX-`); the other kinds stay beside it. On a phone the page goes to its top, where the answer is.
- **Sent back** is a share of the reviews that gave a verdict, **failed** and **handed over** of the sessions that ended; what is drawn shares one scale. One with
  two weeks or fewer to show is a line, not a chart. A fault that a review had fixed by itself leaves no mark in the log, so "sent back" is rare (1 of 56 on 23 Dec) and
  does not say how good the work was. Handing over is no failure, so its change is said and not judged.
- **The filter**: Work and Model take their sessions' part of each finished task; the task is still judged on all of them. The search looks in the task's name only.
  A session's model is its own, its helpers' tokens included, as on Sessions (Cost splits them by call).
- **Pointing at a week** in one chart reads it out under all; a click opens it, a finger's tap offers it. **Back** also takes off the task that Cost chose
  when it was opened from here.
- **Left:** the kinds are shown by their code; plain names for them would be the owner's to give. **For MOB-5:** `sessions.json` took 13 seconds on a busy box
  (load 36), and a page gives up after 20.

# The Tasks page's data (`plan.py`; tests `tests/test_ui_plan.py`)
    python3 ui/plan.py                # the whole plan
    python3 ui/plan.py --id WEB-41    # one task

It reads the product's planning file (STATE.json, `--plan`), and from the log one thing only: how far a task in progress is. A file being written is read once more a moment later; one that
cannot be read is said, never shown as an empty plan. It is main's copy, read from git, with the time of its last commit: a story's branch holds the plan as it was when the story began. While main is checked out the file itself counts, also what is not committed yet. When main cannot be read, the page names the branch it shows.
- **Every task is in one place** (`state`), by the autopilot's own rule (AGENTS.md step 2, `phase_brief.py`): **in progress** (in progress, sent back, or
  waiting for its review), **can start** (todo, planned, all it needs is done, its turn has come), **waits**, **set aside** (its scope is not "planned":
  paused, stretch, dropped), **done**. On 61 earlier versions of the file (30 Nov to 23 Dec) both lists were the same as `phase_brief.py`'s, but for one
  task: its reason said "no earlier than 23 Dec", which that script leaves to the reader and this page counts as waiting until the day has come.
- **Why a task waits**, the first that fits: a background run; what it needs (`stuck` when one of those was set aside: it will not come by itself); **your
  word**, only when it is blocked and its reason *begins* with the owner ("Waits for the owner's choice of blue", also after "WEB-0 is done."). "Owner, 3 Mar 2027 about 10:10 ("yes"): a cloud session builds it" says who decided it and when, and asks nothing; a day, only after "not before", "no earlier than" or
  "not … until", with its year (its reason is on its own screen); **put off**, when the owner's own reason says the owner deferred it: it asks nothing of them; its turn (`comes_after`, only while one of those can run); else the reason as it is written.
- **What comes next** is the ready task that the file's own hint (`next_task`) or else its note (`next_phase`) names first, else the first in the file. Read on 260 versions of the
  file: of what started next, the first in the file was right 92 times, this rule 115 times; where they differed 29 against 6. A new request of the owner goes
  before either, so the page says "should".
- **A task hangs under one** of those it waits for, the last of them to come; `behind` counts all that hang below it. A need the line does not show is said ("also needs").
- **The record** (`history`) is written newest last in one part of the file and newest first in another: it is put in order by its day and the run it names.
  Under a task in progress stands the newest line that *begins* with its name; one that only mentions it is in the task itself.
- **A live check's last day** is read from "deadline Fri 18 Dec" or a text that begins "by Fri 18 Dec" (with no year: the nearest); any other wording has "no fixed last day", none at all "no last day recorded".
- **A live check is the owner's** (`yours`) only when its text begins with them: "Needs eyes, the owner: …", "The owner runs …".

## What the page says (`web/tasklogic.js`, `web/tasks.js`; tests `tests/test_ui_tasks_page.py`, `tests/test_ui_tasks_browser.py`)
- **"In progress" is the file's word, not "running"**: whether a session works on it this minute is the line at the foot of the menu, from the log.
- **A card is short** (EASE-5; `card` in `screenlogic.js`): the task's name, its number and one line of ten words at most: what is asked, how far it is, or why it waits. The line leaves out what is in brackets, who said it and when, branches and commits, and ends with "…"
  where words are missing. A reason that tells first what is done gives the part that says what it waits for (`because`). Where the file waits for a review and the newest summary says accepted, both are said (`differs`): which is right is not known here. The whole, and what a card does not say (priority, lane, that it is the active one, why it should come next, its reason, its note, its place among others), is on the task's own screen, two presses away at most. The rows of an opened list are as short.
- **What needs the owner stands above all, whatever the filter**: each task that waits for their word with what it asks in one line, in words to them ("Choose a blue. The last day is 11 Jan."; up to 20 words, with the day that stands in its brackets), three at most and then "All 5 that wait for your word", and the live checks only they can make as one
  row that opens their list, with how many are past their last day or end today, else the next last day. In the list of what waits they are counted, not named again. A task they put off is not in it: it stands in what waits, under "You put it off".
- **One card, from the top down** (EASE-2): in progress, what should come next, what can also start, what waits. Three tasks of a step at most, then "All 17 in progress". On a phone what should come next goes
  first, so that it is read without scrolling. What can also start is one row, with the first by name, that opens the others.
- **A task opened from a list of what waits** has its story open already (its questions, when it waits for the owner): why it waits is what one came for, and its whole reason is two presses away.
- **A failed live check in its list** says what was missed: the last entry of its record, from "Missed: …" or "Only … missed" on (`seen`).
- **The menu's number beside Tasks is this page's own while it is open** (`Shell.asks`): its reading of the plan is newer than the menu's, so the two never differ on one screen.
- **What should come next** is the ready task that the autopilot's note names first, by its name or by its number alone ("024", "076 to 090"). A number that fits two ready tasks names neither: then it is the first
  in the file, and the page says so. The task the file calls active stands first of those in progress.
- **How far those in progress are** is quoted, never summed: each row carries the end of its newest summary's title from the log ("built, full suite and fresh review owed"); its day and hour stand in the list of all and on the task's screen, and the list says whose words they are. One that waits for its review or was sent back says that.
  Where that says no more than "done", or the log cannot be read, the newest line of the file's record stands there as before. The file itself says it only by "review required" and "changes requested". What is built and waits for its tests it calls "in progress" too, in no field (a build's receipt is there from its first design,
  so it proves nothing built), so no count of it is given. What is marked is counted, on the card too when it does not show them all. A field for it is the autopilot's to add.
- **Back from its receipt, a session or its tokens** leads to the open task again, with the part that was open, as far down as it was read, and from there to its list. The other page is told where it was opened from (`state.from`): a receipt then adds no step of its own on a phone, and its way out reads "Back to the task".
- **What waits** is a row for each thing it waits for: how many, and the first by name. The large number is of those only; what waits behind them is told apart ("3 more behind them"). Under a filter with 8 or fewer they stand one by one; all that comes before one of them, in order (`way`), is on its own screen.
- **The autopilot's own live checks** are three counts (past their last day, within 7 days, later or no day); each opens its list. One whose task is not in the file says what to look at in place of a name.
  A check whose last day is over is said to be so, never "to come" (`live_says`). The last day is the newest one that the check's own record sets ("deadline now …", "extended to …"),
  never an earlier one. A failure whose card (`card FIX-069` in its evidence) is done and seen working is "repaired": listed, no alarm. Finished tasks that failed theirs are said under the headline and stand first in that card, whatever the filter.
- **Every row that opens has an arrow**, and what a list holds opens beside the page; from a task in it Back leads to its row. On a phone each is a level of its own.
- **The line** down the left of a list of what waits: the way with the most behind it goes straight on, the others are set in. A chain of eight stays one line on a phone.
- **Three lists**: open, set aside, done, each with its count under the filter. With nothing in the one on screen, the page names the one that has a match.
- **The filter** is the shared bar with two groups of its own (Priority, Lane), which no other page offers. A task chosen on another page comes along, to the list it is in.
- **Done** has first what failed its check in the live app, then the file's order: the file does not say when each was finished in a form that can be sorted. Trends does, from the log.
- **A page of a list and its records takes `Screen.shelf`** (EASE-7; Proof and Alerts): it holds what is open, reads it, and does the way out, Back, the arrows, the focus and "cannot be read". The page gives its address, its order, `say` (what stands there at once) and `fill` (one part). Tasks and Sessions came before it and have their own copy of the same.
- **One task has a screen of its own** (`screenlogic.js`, `screen.js`; tests `tests/test_ui_screen_page.py`), at its own address (`tasks?task=WEB-1`): a reload and a shared link open it again, and the browser's Back shuts it, on a computer too.
  - **At once:** its state, name, one sentence on where it stands, one on what it waits for or what comes next (in the colour of "needs you" when it is the owner's), and its five steps. A sentence is the first of its text, 24 words at most and then "…"; the whole stands behind a press.
  - **Behind a press, one part open at a time:** its story, your decisions, its proof, its sessions and tokens, what waits for it, its history. On a computer it stands beside the rows, and none of them moves; on a phone, or in a window under 1000 px, it unfolds under its row. Each row says what is in it; one with nothing in it says that and does not open. Any fact is two presses away at most.
  - **Where it stands:** in progress: the end of its newest summary's title, else the newest line of the record that begins with its name; waiting: for what, the one task it waits for by its name and how that one stands; with a background run: the next look, and the
    newest thing the record says of it; done: what it has come to in one sentence, a real gap first (`came`). How thin its record is stands with its proof, not here: that is the harness's own word.
  - **The steps** claim no more than the records, and never that there is nothing: a blocked task can have been worked on. So every task's receipt is read (`receipt.json?waits=1`; without `waits` only those done or in hand, as on Proof), and `begun` says whether a
    session worked on it or code of it was committed. "Built" is done only for a finished task, one the file says waits for its review, or one whose reason begins with "Built"; what is out of an unfinished task is "part out". What cannot run in the live app is "not
    needed", begun or not. A light task whose own card asks for a fresh review has one to come. A task set aside has no steps. While the receipt is read a step has no word; if it cannot be read: "not read", and the rest stands.
  - **A blocked task** whose reason begins with "Built", or with the owner's dated word that a cloud session builds it, says that in plain words (badge, sentence, steps): this log and this copy see nothing of such work, so nothing is "not begun". Any other reason stands there without
    what is in brackets and without who said it and when; whole under "Why it waits". A reload opens the task again with its parts shut.
  - **Its story** begins with what was done, else with what its card says it has to do; of a task that waits, with why it waits. **Its history**: a line of the file often tells the news of several tasks; one that begins with another task shows the sentences that name this one, the whole line behind a press (`mine`).
  - **The one before and after it** go by the order of the page, by arrow, key (← →) or a swipe; the new address takes the place of the old one, so ten steps are one Back, and the part that was open stays the open one. A swipe that begins within 24 px of the edge is the browser's.
  - **A pressed row stays under the finger** when the part above it shuts; it goes up only as far as is needed to see what it opened.
- **The page's own reading goes before the menu's** (`shell.js`, every page): the server makes one reading at a time, and the night took 7 seconds where the plan took half of one.
- **Left:** this track's own list (`harness-ui/TASKS.md`) is not in the file, so not here. The texts are the autopilot's: only its backticks are left out and its state words
  ("in_progress") said as words.

# The Proof page's data (`receipts.py`; tests `tests/test_ui_receipts.py`)
    python3 ui/receipts.py                # every task that is done or in hand
    python3 ui/receipts.py --id WEB-41    # one receipt with its evidence

It puts five records side by side, all read-only: the planning file, the two git repositories (the one the planning file lies in, the one the log lies in), the
proofs the push gate keeps (`runs/proofs`), the reviewers' own files, and the log. It runs nothing and judges no code: it says what is on record.
- **Whose a commit is**: the task that leads its subject, or, when none does, those a bracket begins with ("a blue menu (WEB-41)"). Any other mention counts for nothing: on 23 Dec one
  records commit that named three tasks in a bracket had made it look as if their code had changed after the review. Merges are left out.
- **Code** is what is neither a test nor a document (`.md`, `docs/`, `analysis/`, the map, the dated registers: as the harness's `proof.py` has it).
- **Tests**, the first that fits: no commit names it; **no code** changed, or **tests only** (once it is out with no full run on record: not on record, so thin); **proven** (a kept proof covers every commit with code: with the change taken back the tests fail), **proven in part** (a proof
  of the task, but of an earlier copy or of a part: a thin record); **no test** in any of its commits (a gap); **all passed** (the runner's full suite passed on exactly the commit that was pushed); else
  **before the push**, or, once it is out, **not on record**: there is only the session's word. The runner's lines begin on 17 Nov, the proofs on 10 Dec, and the harness's own repository has no suite on record. While a task is not finished they cover only what is committed: **so far**, never good.
- **Review**: the verdict in the reviewer's file (accepted once is accepted, whatever stands beside it), else the last review in the log. A receipt that is the builder's own is no review. With none: **not needed** (the light
  lane, or the file says it was waived), **missing** (the decision path and done: a gap), **not on record** (no lane either). **Changed since** (a gap): a commit with code more than 5 minutes after the end of the log's last review, if that one accepted.
- **Pushed**: where its commits with code are, or, for a task of documents, all of them; records that follow later do not count. The time is when this machine **pushed** it (`update by push` in the record of `origin/main`). A pull only learns that it was out: then the page says by when, that this machine's record does not show the day, and below it the planning file's own words on the deploy (never made into a date) (eight receipts had a wrong day until the review of 23 Dec). The same for what was out before that record begins.
  A copy left on a branch counts only when nothing with code is on main.
- **Seen live** is the planning file's own word (`production_verification`). Where a failed one went is read only after "card", "follow-up", "backlog" or "routed to".
- **What was done** is a session's own words, as a title says only what was wanted. It is the newest build or review with a line "What it does: ...", else the newest build with a line of something built that names the task or shares three words with its
  title (a step or a part of it does not count, nor a branch's name; a line that only shares the title's words counts only from a session that was not one of several parts), else a line that begins with the task, else the only session. With none of these the page says "What was done last" and that no session sums it up (28 of 216 on 24 Dec). What is about another task is left out, and
  what every session does first (reading the brief, the box check) comes last. 56 of 216 have no words on record, and the receipt says so.
- **Repaired:** a failed live check whose follow-up task is done and seen working is no gap (`Book.repaired`, the Tasks page's rule); the receipt names the task it led to (`led_to`).
- **How a receipt stands** is its worst check: a gap, still to come, a thin record, all on record. A task in progress is "not finished" and in no sum.
- **Finished on** the end of the last session that finished it, else its last commit with code. **Its tokens** are the Sessions page's (helpers, and work started beside the autopilot, too).
- The reading is kept until the log, the planning file, a branch or a proof changes (`seen`). One "Settles" line is now read once for all pages: a list of all sessions fell from 8 seconds to under 1.

## What the page says (`web/prooflogic.js`, `web/proof.js`; tests `tests/test_ui_proof_page.py`, `tests/test_ui_proof_browser.py`)
- **"A gap in its proof" is not "it is broken"**: the page never says a change is right or wrong, only what is on record of it. So never "nothing is wrong": "no gap so far", or what makes the record thin.
- **What has a gap stands first**, with where its fault went (`gapLine`, one sentence); three of them, the rest after a press; under a filter the list alone says it. In one receipt the check with the gap stands first too, the others in the order of the list.
- **The receipts are folded by the week they were finished in** (EASE-7; `weeks`, Monday to Sunday, by the harness's own time): a week is one row that says how many, how many have a gap, still wait or have a thin record, and draws it. The newest stands open with six; what is not finished yet has a row of its own, before all weeks. Six weeks, the older ones after a press. Under a filter that leaves twelve or fewer nothing is folded, and a week says how many of its own match ("2 of 20 match"), never that so few were finished. What was unfolded stays so on Back.
- **A receipt's evidence is drawn by `receipt.js`**, here and on a task's own screen, so the two cannot differ.
- **The four checks** over what is finished: a bar each and its parts in words, adding up to all of them. Colour is by how it came out (green, grey for "not needed", striped for "to come", red); each also has a mark and a word. A press on one lists its receipts (two answers of one check: either; of two checks: both); it stands among the filters once it is chosen. The other answers of that check stay, so that one can be added. At first the bars and the worst of each (a gap, then what is to come, then what is thin); every answer after a press. On a phone all of it is one row under the receipts.
- **A mark in the list has no word beside it:** the opened receipt says it (`one`: the first four of its parts are the checks, each with its mark and its answer). The word is still there for a screen reader, and under the mouse. On a computer the columns have heads; on a phone one line says the order of the four. The three marks that do not explain themselves have a key over the list.
- **One receipt has a screen of its own** (`proof?task=WEB-41`; `Screen.shelf`), over the list, also after a reload and from Tasks. At once: what is wrong or missing, in one sentence, and where it went. One part open at a time, and it stays open in the next receipt. The arrows go through the gaps when it was opened from there, else through the list. From one receipt to the next, to Cost or to a session: Back leads to the one before, with its part open.
- **A file counts once for each commit** that changed it, so the sums are of changes, not of files.
- **Left:** "What was done last" can open in the middle of a story. Taking the newest "Built ..." line of any session was tried and let a part stand for the whole (the second review, 24 Dec). GitHub's own test run and the deploy are not in any of the five records. This track's own tasks are not in the planning file, so have no receipt.

# The Health page's data (`health.py`; tests `tests/test_ui_health.py`)
    python3 ui/health.py --harness /home/coder/project/autopilot

All read-only: the box's logs (`~/devbox`: a memory sample a minute, events), the task guard's (`taskguard/`: processes and memory a minute, every 2 seconds while
the count is high), the runner's `autopilot.log`, the daily "Box health" lines of SESSION_LOG.md, the box's own limits (`/sys/fs/cgroup`) and the disk. What a restart
is and which events hold the autopilot is the harness's own rule: `box_events.py`, `box_health.py` and `taskguard.py` are called, not copied. Without them this page alone fails.
- **Memory** is what the running processes hold (anon), never the total: the file cache gives way. The warning line is read from the monitor's own script.
- **A day's highest** is the highest of every reading there is: the monitor's, the guard's and the daily line. So it can lie a little above the daily line (on 18 Dec 1,634 MB
  against 1,616), as the guard reads between the monitor's minutes. The monitor's log reaches back about five days, the guard's to 30 Nov; before that only the daily line is left.
- **A day is the clock's day in India**, as in the daily line, not a night.
- **What was largest at the peak**: of the largest processes the sample names, one name counts once and three are shown. Only as long as the monitor's log holds that minute. A name can be cut (the log cuts at 110 characters).
- **An event** is a line of the two events logs, a restart once however often it is told of. **Not seen** is `box-events.json`, by the runner's own rule (`box_events.new_stops`). Close to the process limit with nothing refused is a warning that holds nothing (`warning`, HARNESS-35).
- **Over the warning line, and no warning was given** (`unwarned`; seen 25 Dec): two logs read the memory at different seconds. Only the box's monitor gives a warning, and it looks once a minute; the guard looks in between.
  On 25 Dec the guard read 4,151 MB at 17:43:05, the monitor 3,962 MB sixteen seconds before and 3,098 MB after, so both the peak and "no warning" were true. Such a reading is an event of its own (`over`) that holds nothing. Readings within
  ten minutes of each other on one day are one. It was over the line for less than the time between the nearest readings on both sides that were not, which is said only as long as the monitor's own readings are there. A warning from ten minutes before (the monitor gives one in ten minutes) to two minutes after is its
  warning, also across midnight; so it is told only when two minutes have passed. It is told only as far back as the log of events reaches.
- **What the monitor saw then** is its highest within two minutes; its log keeps three to five days, after that the daily line's highest of that day; else "no longer kept".
- **Left:** a day is judged by the line that the page draws for it: its own warning's, else today's. The line was moved before (2,500, 8,000, 4,000 MB) and no log says when, so after the next move older days are measured by the new one. A bar over the
  line whose warning came on the other side of midnight has no mark. What the monitor misses still warns nobody: the harness itself is not changed.
- **The process limit itself** (1,000) leaves no event line: the box counts the starts it refused (`refused=` in the guard's log), from 0 at every restart. A rise is an event; rises within ten minutes
  of each other are one. What was counted when the guard was first switched on (40,737 on 30 Nov) is an event "before" that minute, as long as the log still begins with that start. The guard replaces its log every few weeks,
  so a written incident (`taskguard/incidents/20261130-0703-….md`, "40737 (starts refused)") counts too, at its own minute, once with what the log says of the same starts or the same day.
- **A push** (`night.runs_of`, the same rule as Tonight's): it begins with its tests and ends with the runner's next word on it. With no such word within 90 minutes: how it ended is not recorded.
  "Not started" is a push the runner would not begin (unfinished files, a hold). Waiting for its hour is no try; what waits is the newest word since the last push.
- **What has not gone out** is the runner's newest word on it, and so is why: the hours, another run of the tests on the machine, or documents that wait for code. Whether the app could go out by now is the Rules page's question, and the panel leads there.
- **A push that a session sent** is not in the runner's log. It is read from git's own record of origin/main in the StockAgent copy beside the harness (`receipts.pushes_of`): moved there by this machine, and not one
  of the runner's. That record forgets after 90 days. On 24 Dec: 80 pushes, 69 by the runner and 11 by sessions.
- **A pause for the usage limit** is Tonight's (`night.pauses_of`, above): to the first model call after it. Only without one is its end
  an estimate, 30 minutes after the last line or the next phase.
  Only the autopilot's own pauses: this track's and other sessions' are in no log.
- **The deploy** is not in any log of the machine. What a session wrote on it is shown in its own words, and only when the sentence names the push: by its commit, else by its time to the minute, within
  48 hours; or when it comes right after a sentence, on the same line, that told of that push, and names no other. "Last night's deploy succeeded" names none and counts for nothing. So many pushes (36 of 81) read "No word found on its deploy": that is a gap in the record, not a failed deploy.
- **One log that cannot be read** is said where it is missing; the rest of the page stands.

## What the page says (`web/healthlogic.js`, `web/health.js`; tests `tests/test_ui_health_page.py`, `tests/test_ui_health_browser.py`)
- **"The machine is all right" is said only when it can be known**: first a log that cannot be read, then an event that holds the autopilot, then a monitor silent for more than 5 minutes, then a limit
  that is close now, then a measure (memory, processes, disk) with no reading or one older than 5 minutes. What happened in the last 24 hours is said beside it.
- **How far from the limits**: the whole track is the limit, so the empty part is the room that is left. Violet is now, the ink mark the highest of 24 hours, the red dashes the line where the harness steps in, the stripes the file cache.
- **The bars** start with every day; the other choice is the last 24 hours in quarters of an hour. A quarter or a day with no reading is striped, never zero. The marks over a bar are that day's events of the chart's own measure, the gravest lowest (a mark for processes on a bar of memory looked like a warning far below its line); how often each came, and what happened to the other measure, is said in words.
  A bar over the line has its "!" also when no warning was given. When that event is the day's highest, both are told in one sentence.
  The warning line was moved (2,500 MB until 27 Nov): over many days it is named today's, and a day whose event tells of its own line has that one. The line is named in the key above the chart, not on it, where a day's mark can stand; marks that would touch stand over each other.
- **One day** has its address (`health?day=2027-03-09`); the arrows go by days, and after today comes "Now".
- **No filter here**: none of the shared groups fits a machine. What is chosen on another page waits.
- **Left:** the load on the processors is in no log. Restarts have no reason on record.

# The Alerts page's data (`alerts.py`; tests `tests/test_ui_alerts.py`)
    python3 ui/alerts.py --harness /home/coder/project/autopilot --plan <STATE.json>

What broke in production, and is it fixed. All read-only, from the daily triage's own files (`triage/`: `seen.json`, `runs.jsonl`, each day's list, `last_run.json`), then the list of findings
(`BACKLOG.md` beside the plan), the plan, and git's record of what went out (`receipts.book_of`, the Proof page's rule).
- **Never a line of a log, nor the text of an alert.** A cause is named by what kind of thing it is: a check, a job, an alert, the log of a part, an address. Of an alert's text only the check's title is used.
- **A problem** is every cause that was given to one task. A cause no session has looked at stands alone. What was judged no fault is kept apart, at the foot.
- **A reading** is a day on which the triage read production to the end. A failed one is none: the day is striped, never "not seen".
- **The days it was seen** come from each day's list. A second reading of a day writes over the first one's list; a cause whose own count of days is higher than what is found was on such a day.
- **Lately** is one of the last 3 readings, the triage's own measure. The app's own list of errors leaves out what was marked there once, so its silence proves nothing; an address counts only the days the addresses were read.
- **What became of it**, the first that fits: not looked at; closed on the list without a task (seen again lately: came back); its task not begun or at work; made but not out; its live check failed, or it was seen after the day it went out and lately: came back;
  **fixed** only when the fix is out, its live check passed or is not needed, and 3 readings since did not see it; else "fix out, not proven". The reading of the day it went out does not count: it covers hours before it.
- **A fix whose live check failed** goes on under the finding it led to, and is named there as an earlier fix.
- **An entry of the list** is one row of its table or one bullet. Only words at its very beginning say it is done or closed; words further in may tell of another task. What was added later ("Seen again 5 Mar") is a note, newest first.
- **What a session noted** ("Seen again 11 and 12 Dec 2026", at the beginning of a note) is a day of its own kind: the triage gave that day's causes to another task, or the session looked itself. It is never counted as a reading,
  as such a note can also tell of a different failure; when it says so itself ("a different one") it is no day of this one. A fix is not called fixed while a note saw the fault after it went out.
- **The fixes that did not hold**: the one whose live check led to the finding, and one the list calls "Fixed 16 Dec in …" when the fault was seen or noted after its code went out. With no word of the fault since, nothing is claimed; the note stands in the sessions' words.
- **The name of a problem** is the bold sentence of its entry. Without one it is the cause seen on most days, never the title of its task: that tells the cure ("The same alerts stop coming back"), not the fault. One cause names nothing: the check that only says something new came; there the task's title follows it.
- **The newest note** is told without its head, the codes of causes and the places in the code, 300 characters at most; with no note, the finding is told the same way. The whole of it is one tap away.
- **The list's condition for a task** is shown as the list's words. That it is met is said only when a note says so, with the day; that a task it names is done comes from the plan.
- **What is judged no fault** can still warn: a check that one of the last 3 readings found not passed says so, with the day.
- **What cannot be read** (the list, the plan, git's record) is said, and a problem that hangs on it "cannot be told". Without the triage's own files this page alone fails.

## What the page says (`web/alertlogic.js`, `web/alerts.js`; tests `tests/test_ui_alerts_page.py`, `tests/test_ui_alerts_browser.py`)
- **The first line answers whether anything still comes** (`comes`): seen in the last 3 readings, and of a fix that went out only what was seen after it. A folded row says it too ("1 still comes", "1 seen again after its fix"), and the problem it speaks of stands first in it and says so. Where it cannot be told of some, the line says "At least 3 of 24", or "none is known to still come".
- **No task** is said in the sentence over the list (`sum`) and on the problem: nobody takes it up until it gets one.
- **The sum** says first what is not in order, and "fixed" only of what is proven. A quiet problem is "not fixed, but not seen lately": silence is no fix.
- **What still comes stands open, the rest is one row with its count** (EASE-7; `OPEN`): nobody looked, came back, not fixed and still seen. A press unfolds a row. Under a filter, on a day, or with one state only, all stand open. The bar over them is the sum; there is no second list of the same counts.
- **The order:** nobody looked, came back, not fixed and still seen, not fixed but quiet, not fixed and not to be told (only the app's own list named it), being fixed, its fix made but not out yet, out but not proven, fixed, closed. In each, the one seen on most days first.
- **The strip** of a problem is the last 28 days: seen, only noted by a session (half as high), read and not seen, not read (striped), and a line on the day each of its fixes went out.
- **The bars** are problems seen that day, not errors: the new ones on top. A day with no reading is striped, never zero.
- **In the list of a phone** the strip is left out: the opened problem has it, with its days. The chart of the days and what is no fault are one row each there.
- **What is no fault** is one row: how many kinds, and how many of them are checks that still do not pass.
- **One problem has a screen of its own** (`Screen.shelf`; `alertlogic.one`): is it fixed, in one sentence, and why it can be said; its strip; and three parts: its fix or how to have one, what a session wrote, what raised it.
- **A search says where it found something** that the row does not show (`hit`).
- **One problem** (`alerts?problem=B-20`) and **one day** (`alerts?day=2027-03-10`) have an address.
- **A warning** stands when the reading is switched off, failed or late: what broke since is then not on the page.
- **The filter**: Fixed?, Seen lately? and search. What another page chose waits.
- **Left:** why a session judged a cause no fault, and which risk the owner accepted (the triage's file does not say: the page can only say that the check still does not pass); how often a cause came in a day (the daily lists hold it as raw text only), and who saw it: neither of these two is needed to tell whether it is fixed.

# The Rules page's data (`rules.py`; tests `tests/test_ui_rules.py`)
    python3 ui/rules.py --harness /home/coder/project/autopilot

What the harness may do. All read-only, and **no rule is told from memory**: each comes from the file that holds it, at the time it is read. What is not found is said to be missing, never the old value.
- **A number** (budget, minutes, MB, processes) is read by its name from the runner, the task guard, the evening reading and, as main holds them, the product's test guard and spending cap. The checked-out branch does not count.
- **A command guard is tried**, not only read: eleven invented commands are given to the script that the sessions' settings name, as Claude Code gives them, with a run id. Six must be refused, three let through; two more (overwriting production data, a plain test run) show what the guards do not stop today, and the page says so only as long as it is so. Nothing of a command is ever run, and nothing is written.
  The answers are kept until one of the three files changes. A guard that is not wired in the settings refuses nothing: that is "Not held". One that breaks is "Cannot be told".
- **The hours of the app** are the runner's own (`in_window`), as it does the pushing: written in its code, or in `[push]` of the product's `harness.toml` as main holds it, where HARNESS-10 put them. `push_window.py`, which tells sessions the hours, is compared with them over 35 days.
  Since HARNESS-34 the runner asks a script instead (`[push] check` in `harness.toml`): then the script's count, and there is nothing to compare.
- **The script is asked in a copy of main's code**, made for it and thrown away, with the Python that `check` names and none of this process's environment: it works the hours out from the app's own job timetable, so its place in the repository must be there, and what is checked out may be another branch. It is asked of every minute, 15 days back (for the pushes) and 9 ahead. Its answer is kept until main's code changes (documents and tests do not count) or the day does; asking takes about 3 seconds.
  A script that fails, says that something "cannot be read", or knows no open minute at all in these days has told no hours: the page says they cannot be read, never "closed all week". What the running app itself says (`--live`) is not asked.
- **Whether a release can begin now** is another question than whether the hours are open. The runner asks for so many open minutes ahead (`in_window --for`, read from it) and sends one in a window: its flag `pushed_in` keeps the words of the last window it sent in, and is held against the present one. When it went out comes from the runner's log, only if that was in these same hours. The next time is the next opening long enough for it. A release that is being tested is told first: the runner's file `push_testing` stands and its lock is held; the file alone may be left over.
- **Why it is closed** is told from the names the script gives (`QUIET`, `MIN_OPEN`, `REVIEW_HELD`, `MONTHLY`): without `QUIET` nothing is said.
- **Hours that the owner's instructions list** and the code does not hold are shown beside them. Which of the two is behind cannot be told, only that the code's count. They are only read as the list they are now (weekdays, Saturday, Sunday); in any other form nothing is said.
- **Pushes** of the last 14 days, the runner's and those of sessions (Health's rule), against the hours as they are today: after a change of the hours older pushes can lie outside them.
- **A rule that is only written** is quoted, sentence and heading, from the owner's instructions (`CLAUDE.md`). If its sentence is gone the page says "No longer written".
- **What the owner decided** is their section of grants, one row a bullet; how long it holds is the bullet's own tag. The day is the newest one in it that has come, whoever's words stand beside it; a day after "until", "after" or "before" is its end, not its day. What has ended stands apart, last. When its title names an hour ("until 24 Dec 06:30"), it ends then, not with the day of its tag.
- **Models** are the runner's two and the checker's; the version is the one the account's settings pin (only these two keys are read). What really ran is the log's phases of 7 days. A light story that waits for its review runs on the light model with the reviewer's effort: that is the rule too.
- **Reached the budget** is a phase that was asked to hand over.

## What the page says (`web/rulelogic.js`, `web/rules.js`; tests `tests/test_ui_rules_page.py`, `tests/test_ui_rules_browser.py`)
- **A guard that let something through, or is switched off, is the headline.** Else: whether it works without asking, and how many of its limits code holds whole (a guard still does not see what a script hides: each rule says so).
- **Held by code, in part, or only written** is the page's main point. A lock is only for what code holds for every session it is meant for. "In part": the guard only asks (the budget), holds only when it is used (paid runs, tests), or holds one half (the evening's one session).
  Nothing stops a session that misses a written rule, and what it must ask the owner for is only written. Rights ("By itself") are not counted as limits.
- **What really ran** counts phases that asked for a model; a suite or a bench in the background asks for none. Another version of the same model is said, and is no fault.
- **What went out** at an hour that is closed today was perhaps allowed on its day: that is told with the week, never on the page alone.
- **At first a few words, the rest beside the page** (EASE-2): each rule is its name and its condition (`short`); the whole sentence (`say`), the proof and the source open with it. Both are written in `rulelogic.js`:
  change them together. The week, the models, the waiting times and the decisions are named with what they hold and open as lists with an address (`rules?rule=week`).
- **Four columns:** by itself, after asking you, within a limit, never. The marks are counted once, in their key; what it must ask for is counted there as only written.
- **The hours:** the panel's big words and the line under the headline say whether a release can begin: "Open now", "Being tested", "Already used", "Too late to start" or "Closed now", and when the next one can.
  Every day has its hours in figures under its bar.
- **What it must ask for** is the instructions' own list, said to the owner ("your mailbox"); a pointer into the file is left out. Of each thing only its first sentence: what follows tells what a session need not ask for.
- **A decision is never its title alone** ("Not now" says nothing): two lines of its text stand with it. From one in the list Back leads to its row.
- **Each command the guard was tried with** has its own answer under it.
- **What a guard cannot do** is said with it: it reads the command, so it does not see what a script deletes once it runs.
- **One rule or decision** has an address (`rules?rule=push`). **No filter**: none of the shared groups fits a rule.
- **Left:** how often a command guard refused something is in no log. The product's own rules (`AGENTS.md`) are not here. Nothing can be changed on this page.

# The Points page's data (`points.py`; tests `tests/test_ui_points.py`)
    python3 ui/points.py --estimator /path/to/estimator.db

Do our points mean anything. Read-only, from the estimator's own database (`docs/ESTIMATOR.md`): what a story took is `est_data.py`'s, how an estimate is made and tested is `est_points.py`'s;
neither is written again. The server takes `--estimator`; without that file this page alone fails.
- **A story** is a finished task that had points before its work began. Finished ones without are counted, not shown (on 24 Dec 150 shown, 14 never had points, 12 got them late).
- **A step of a larger card is no story** (its `card` is another task): one card must not count six times. Such steps are left out and counted (9 on 24 Dec, of HARNESS-8, HARNESS-36 and CLEAN-008).
- **Its size** is the one on its card when the work began (`est2_cards`), else the first recorded. One changed later says so.
- **Tokens** are all read and written, its helpers' too, as on Cost. The work unit (`units`) only gives the one "weighed by price" line. **Working time** is the estimator's, and rough: the page says so.
- **As fresh as the estimator's last filling**: the runner fills it before each phase (from its first start after 25 Dec). So the line under the headline names the time of the log it was filled from.
- **The written rule's sizes** count only when both raters sized the card as it now reads; of two that differ the larger counts, as in the estimator's report.
- **Do they help to estimate**: the newest third of the stories estimated from the older ones, with and without the points (`est_points.held_out`, `drawn`), from 60 stories on. "Helps" or "made it worse" only when it is so in 95 of 100 draws.
  In work units this gives the estimator report's figure (40% and 35% on 149 stories, 41% and 35% on its 144); in plain tokens both are higher.

## What the page says (`web/pointlogic.js`, `web/points.js`; tests `tests/test_ui_points_page.py`, `tests/test_ui_points_browser.py`)
- **Typical** is the middle story, **the middle half** a quarter to three quarters. A size with fewer than 5 stories is named and not drawn, unless every size is so small: then only the dots stand.
- **Told apart**: of one story of each size, how often the larger took more; a tie is half. "Clearly" only when chance would do it less than once in twenty times (`TrendLogic.rank`), else "no clear difference". Not proven different is never called "the same".
- **The headline** says by which measure it speaks, and names the sizes in a row that cannot be told from the next. When the first and the last of such a row do differ, it says "only far sizes apart". Every pair it leans on
  stands in the panel. The line under it gives both measures. **With sizes chosen it speaks only of them**, never of "our points" as a whole; under any other filter it begins "Among these stories"; with one story left, of that story.
- **Weighed by price** a pair can be clearly different that is not so by plain tokens: the panel's foot names it.
- **The dashed line** is what the points promise ("if 5 points were 5 times 1 point"), from the typical story of the smallest size drawn.
- **The scale** holds 95 of 100 stories and those up to 1.3 times past them; the rest are counted at the right edge ("+5"), never pressed in.
- **Broke the pattern** is more than twice, or less than half, of what is typical of its size among **all** stories: a filter picks among them and does not move the line. The share that did is said first.
- **Why** names the job that lies furthest from the usual one of its size (the middle story's, with none as 0). It says where the tokens went, not whose fault it was.
- **A size is chosen on its row** or in the filter; the other sizes stay drawn, to compare. "Do they help" and "stricter rule" follow no filter, and say so; they do follow the measure.
- **A stricter rule** is called better or worse than our points only when the gap is more than chance: each story is left out in turn (the jackknife), and 95 of 100 is the line. Else "not proven".
- **One story** has an address (`points?story=WEB-41`). A dot is too small for a thumb: a tap on the row takes the nearest, names it and offers it right under that row, clear of the bar at the foot.
- **Left:** the last 24 hours are not offered as a time; which stories share a cause beyond the job is not looked into. Points of this track's own tasks do not exist, so none of them is here.

# The Estimate page's data (`estimates.py`; tests `tests/test_ui_estimate.py`)
    python3 ui/estimates.py --estimator /path/to/estimator.db [--stories WEB-41,WEB-42 | --stories all | --planned 6] [--model build=<model>]

What will this take. Nothing is worked out twice: the figures are `estimate.py`'s, which stories wait is `est_record.queued()`'s, a split is `est_split.py`'s (`docs/ESTIMATOR.md`).
Read beside the database: `config.json` (lists, models, repositories), `prices.json`, and `factors.json` once EST7 has measured any. Without a config nothing can be picked; without factors a changed model is "not measured".
- **What waits** is `todo`, `blocked` or `waits` in the planning file and in the lanes' lists, with no work in the log yet: the same stories the record of estimates holds. A row's name is what stands before its first colon, bracket or full stop, and more of it when that is a bare word.
- **`queue.json`** is what can be picked, **`estimate.json?stories=…&model=build:…`** the estimate (no `stories`: all that wait), **`estimate.json?planned=6`** that of planned stories. A story that no longer waits is left out and named (`gone`).
- **A planned story is only counted.** How many real stories a planned one becomes was measured (EST5); how good the sizes in a split are was not, so they are neither used nor shown.
- **What the estimator refuses** (too few stories, a factors file that cannot be right) is its own sentence, in `cannot`.
- **How it did on past runs** is that of the same way of estimating: with sizes, or as a plain count. It says on which day that was tried (`at`).
- **Whether points or a lane count** is the estimator's decision, from the record's judged stories alone (`proof`: how many, and how far off with and without; `chosen`: the better one that passed; `use`: the one used, `null` when a picked story does not give it).
- **`notes`** are the estimator's own remarks on the chosen models (grades corrected by hand, a range too narrow, a second price for long calls), word for word. Left out: whom a model counts as, which the page says itself, and what is under 5% of the past's work.

**The one thing a page can start: `POST /split`.** The typed words go to the model the split was tested with, through the `claude` program and the account this server was started with, with no tools (`est_split.call`),
beside the names of the folders and code files of the chosen repository. One at a time. Words and stories stay in the server's memory (the last 20), are written nowhere, and are gone when it starts again. The same words are not asked twice.
Another site cannot start one: it needs a header that a foreign page cannot send, and a browser that says "cross-site" is refused. Everything else the server does is still reading.

## What the page says (`web/estimatelogic.js`, `web/estimate.js`; tests `tests/test_ui_estimate_page.py`, `tests/test_ui_estimate_browser.py`)
- **The answer stands alone** (EASE-8): the sentence, the two ranges, and rows that a press unfolds (`Parts.unfold`, `foldsOf`): how far to trust it, which model does which job, how it was worked out, dollars last. Each row says in a line what is in it,
  and **what changes how the answer is read is in that line, never only behind it**: the test that failed, a job not measured, a note on a chosen model. What is left out stands under the ranges. A model in the address has the jobs open. Back brings the rows as they were; a new visit has them shut.
- **A list to pick from is one line** ("All 17 tasks picked") while that says it all; it stands open while only some are picked, or nothing is (`groups`, `open`). The dark line of a phone is there only while a list is open.
- **It opens on all that waits**, so it answers before anything is picked. What is chosen is in the address (`estimate?stories=…&model=build:…`, `estimate?new=1&split=…&without=2`); a tick takes the place of the address before, so Back leaves the page.
- **The page is drawn anew under someone who types**: the field gets its focus, caret and selection back (`draw`). Without the selection, words typed over others landed beside them.
- **Units first, working time second, dollars last.** The bar runs from the lower to the upper end, the line is the middle; both scales begin at nothing. Beside each name stands what keeps a first reader from misreading it: a unit is so many tokens, working time is not the time until it is done. A failed test stands under the ranges in a sentence, never behind a press alone.
- **It always says "an estimate, not proven"**, as its test on past runs failed (24 Dec: the range is too wide). The row "How far can I trust it?" begins with this estimate's own width (upper end / middle, against the line of 1.5), then the tests on past runs, of units and of hours, and that the split's own test failed. Change these words only when `est6_figures` says "passed".
- **"8 in 10"** is what the range is made of: the 10% and the 90% point of how far past runs of as many stories were off. With fewer than ten runs that share no story it says "too few to lean on".
- **What of a story counts** gives the record's figures as the reason, also when nothing counts (25 Dec: points were further off than the plain count, so every story counts the same). With points in use it adds what the Points page found on the newest stories (`newer`, its own verdict).
  A larger story can no longer lower the estimate: the estimator does not use points while they would do so, and holds a rare size between its neighbours. A test holds that.
- **The yardstick** is this estimate's own average a story. The middle past story stands beside it when the average is far above, as a few long stories pull it up.
- **A picked story is never out of sight**: a list that is not opened shows its first six and those picked, or its button says how many more are. One taken off stays where it is. Each tab keeps its own choice until the page is left.
- **Not measured** is said for a job whose model was never compared, in the headline too. A job's past models are named with their version, a line for each family, or "only Opus" would seem to contradict it. The figures shown then are those of the models of the past, and every one of them says so. Never take an unknown factor as 1.
- **The jobs and the shared work add up to the middle.** A grey bar is a job that is not measured.
- **On a phone** the answer comes first; while one picks, it stands in a dark line above the bar at the foot (upright only).
- **Left:** a price of the split itself is not shown in the estimate; a requirement cannot be added to stories that wait; how past estimates turned out is on Track record, how models compare on Models.

# The Models page's data (`models.py`; tests `tests/test_ui_models.py`)
    python3 ui/models.py --estimator /path/to/estimator.db

Which model for which job. Read-only. The runs are `est_calib.py`'s (`est3_runs`), the factors, their ranges and what it takes to be surer `est_factors.py`'s (`est7_*` tables, `docs/ESTIMATOR.md`). Only plain sums are made here; no factor is worked out again.
- **Units of a try** are `units_cold`: its first call counted as if nothing had been in the cache, as the factors are made. A try that does not count (`excluded`) is in no figure.
- **The factor that counts** is the one after grades were corrected later (`corrected`), as in the estimator's factors file, so this page and Estimate speak of the same one. The one as first graded stands beside it. Dollars follow the same grades.
- **A passed result** pays for the failed tries too: all that was used, over the tries that passed.
- **Our own stories** (`story`) are the middle finished story that had the job: they show how small the tasks are.
- **Who judged**: the grader of plans and reviews is the config's (`calib.grader`); the session that corrected grades is found by the task its file names (`regrades.json`, `checked`). Unknown is left out.
- **`prompt`** is what a call in our own finished stories reads on average, and `over` a second price for long calls (`prices.json`): Haiku's is five times higher above 100,000 tokens.
- **`newer`** counts tries that came after the factors were worked out. Without `est7_*` the tries are shown and nothing is compared.

## What the page says (`web/modellogic.js`, `web/models.js`; tests `tests/test_ui_models_page.py`, `tests/test_ui_models_browser.py`)
- **More, less, or no clear difference**: more only when the whole range lies above 1, less only when it lies below. A range that touches 1 is never called "the same". The headline names each model's clear jobs with their figure and follows the measure.
- **One picture** (EASE-8): each job with what the base took, and the others' bars on one shared scale. Beside a figure stands at once what would change how it is read: how many tries passed when not all did, and a task it never passed.
  A press on the job unfolds the tokens, the ranges in figures, what "passed" means and the same tasks try by try, with a scale of its own. How sure it is, the corrected grades, how it is counted and, last, dollars are rows; their line says how many figures rest on enough
  tasks, whom the corrected grades help, and that the cheapest model is dearer in long calls.
- **One task has the shared screen** (`Screen.shelf`): every try at once, each model's tries a part; the arrows go through the tasks of its job.
- **"A first reading, not proof"** as long as a factor rests on fewer than 10 tasks (`est_factors.FEW`). It names no winner.
- **Units are work, not price**, and every sentence says of what a model used more. The line under the headline says which model cost the most in dollars, or fewer units would read as cheaper. For Haiku a unit is no price at all: its cache prices have another ratio.
- **A model that never passed a task** is named in its job's sentence: the factor alone would suggest that paying more gets a pass.
- **Judged by one of the compared**: the page says that Opus graded plans and reviews, and that an Opus session corrected the grades and helped Opus most.
- **At another effort**: our own work ran mostly at xhigh, the tries at high. "4 will do" holds for tasks like these only.
- **One scale for all jobs**, on which twice as much is as far to the right as half is to the left; the line through all rows is the base model. On a phone each job has the scale under it. The jobs where a model differs clearly stand first, by units, so the switch moves none. Within 5% of 1 a figure has two decimals, or a clear range could read "1.0".
- **"or more"** at a range: over 5% of the draws behind it had no passed result, so it is too narrow (`est_factors.py` leaves them out).
- **The order in dollars is another one** than in units (Haiku uses most to build and to review, and costs least), and the page says so, last. It also says that Haiku's figure does not carry over to our longer calls.
- **How many tasks to be sure** (within a quarter) comes from drawing more tasks or tries out of those there are; "over 96" is as far as it looked. "Not be enough" for more tries is said only when it is so for every figure still open.
- **A failed try** is a red cross, one whose grade was corrected a ring; the reason stands on the task's own screen.
- **Left:** the harder faults, checking, fixing and starting a session were never compared; the tasks are the harness's own and small.

# The Track record page's data (`track.py`; tests `tests/test_ui_track.py`)
    python3 ui/track.py --estimator /path/to/estimator.db

Can I trust the estimate. Read-only. Which estimate counts, which stories are judged and the line to pass are `est_record.py`'s (`judged`, `late`, `partly`, `summary`); how it did on past runs is `est_backtest.py`'s. Neither is worked out again.
- **One entry a story**: the estimate that counts (the last one made before its first work, else the newest), the others made for it beside it (`again`), what it used, and both by job. Without the record's tables the page says that nothing is kept.
- **`stands`**: `judged`; `late` and `partly` (closed, never judged); `reopened`; `begun`; `waits`; `gone` (finished or off its list, and its use not read yet); `unknown` (the lists cannot be read). What is open comes from `est_record.queued()`, so it is of this minute while the figures are of the record's last filling.
- **As fresh as `est_record.py`'s last run**: the runner starts it before each phase (from its first start after 25 Dec). The line under the headline names the time of the log and how many stories have finished or left their lists since.
- **`past`** holds the runs of the same way of estimating as the newest kept one (with sizes, or as a plain count), each as what it used against its own middle.
- **`line`** is `est_record.summary()`: `cases` and `under` count single stories, `tens` and `tens_under` the groups of ten that are judged. Added here: `lost` (groups that can never count: the estimates of before 25 Dec kept no part of a ten, and 13 of them always lie in at least 2 groups) and `ten` (the range of ten stories together, by the
  part of a ten that each estimate kept: the narrowest, the widest, and ten stories like the widest; estimates never judged are not in it).
- **`method`** and `use` are today's, and each estimate has its own: the record also holds the estimates of earlier methods.

## What the page says (`web/recordlogic.js`, `web/record.js`; tests `tests/test_ui_track_page.py`, `tests/test_ui_track_browser.py`)
- **One picture** (EASE-8, `cloudOf`): every judged story is a dot at what it used in times its own middle, darker outside its range. A dot is never moved along the scale: where two would touch, one stands higher. Under it a row for each place they came out (`landsOf`), the misses
  first, with their count and how far the farthest went; a press lists them. The line to pass, the past runs, how it is counted and those not judged are rows too. A filter unfolds what it finds; a new filter starts from there again.
- **One story has the shared screen** (`Screen.shelf`): both measures and the ways to its sessions and proof at once; where it differed and when it was estimated are parts. The arrows go through the row it stands in. Back finds it as it was left.
- **Every row is drawn in times its own middle**, so one line runs through all rows: the bar is the range, the line its middle, the dot what the story used. The scale is that of all judged stories, so a filter moves nothing; it follows a story up to 4 times its middle, and one past the scale stands at the edge with a flat side, with how far the farthest went written there. Dark is outside the range and violet inside it, in the picture, the rows and on a story.
- **The worst miss first**: farthest from the middle, whether more or less (0.25 is as far as 4). Within 5% of the middle reads "as estimated".
- **Inside, above, below** its range; the ends belong to it. The range is made to hold 8 in 10 (the 10% and 90% point of past errors), but the page names one target only, the line to pass: three shares side by side confused.
- **Why** names the job farthest from what was expected of it, in the direction the story went. It says where, not whose fault.
- **The headline** says first what waiting cannot mend: while every kept estimate's range for ten stories is wider than the line allows, "not yet: even ten stories together have too wide a range to rely on"; the line under it says how many stories are judged and how many the test takes at least (`needed`: ten groups of ten, beside the groups that can never count).
  With narrow ranges and under ten judged groups "too few to say", with how the stories came out so far. From ten groups on "yes", "not yet" (the ranges are too wide) or "no" (too many went past the upper end). It follows the measure, and with a filter speaks only of what is chosen.
- **The line to pass** has two parts, and is judged on **groups of ten stories, in the order they began** (`est_record.tens`), since 25 Dec: one story's upper end is over twice its middle, so the line of 1.5 could never be met story by story. The page says that this was changed after the line was written.
  The width can be known before anything is judged: it "cannot pass as it is" only when the narrowest kept range for ten is already too wide; when only some are, it is open. Its widths have two decimals, as 1.53 against a line of 1.5 would read "1.5". A group that holds an estimate kept without a range for ten
  counts for nothing, and the page says so. "Judged" is said of stories only; a group "counts" or is "full". The groups are cut again at each filling, so a verdict can change. The line and the past follow the measure, not the filter.
- **With nothing judged** (or nothing under the filter) the past runs take the list's place, with the switch. A dot there is one run at its place in **its own** range (lower end, middle, upper end), never against another run's range: that made a true sentence look false. Runs with too few separate ones say so in their own row.
- **Estimates of an earlier method** are counted on the row "How it is counted" and explained under it, as they say little about today's. The first version let points count and put 5 points below 3; as long as the list shows that, the page says it with the figures, and that it is repaired.
- **"Every story counts the same for now"** stands with the stories that wait when points do not count, or nobody would see why 8 points have the estimate of 2. It counts those of an earlier method apart.
- **The past's reason** comes only from the tests that failed: one with too few separate runs says nothing, also not why (on both pages).
- **A place where none came out** has no row, and nothing used has no bar.
- **An estimate never judged is in no figure of the judged**, though its use is shown when the story is opened.
- **Left:** a chart over time waits for more judged stories; shared work is in no single story's estimate, so nothing here speaks of it.

# The customer's screens (`web/customer.html`, `customer.css`, `customer.js`, `journey.js`; tests `tests/test_ui_journey.py`, `tests/test_ui_journey_browser.py`, `tests/test_ui_home.py`, `tests/test_ui_home_browser.py`, `tests/test_ui_approve.py`, `tests/test_ui_approve_browser.py`, `tests/test_ui_settings.py`, `tests/test_ui_settings_browser.py`, `tests/test_ui_customer_touch.py`, `tests/test_ui_tools.py`, `tests/test_ui_tools_browser.py`, `tests/test_ui_stop.py`, `tests/test_ui_stop_browser.py`)
A product of its own at the address `customer`: an invented bakery with an ordering app. It is not in `pages.js`: the menu names it apart ("Customer screens, an invented example").
It asks for nothing but its own files, reads nothing of the log and sends nothing; a test holds that. Never put a name, a number or a sentence of a real product in it.
- **CUS-1 is the path**: eight screens (sign in, connect, a key for the model since CUS-6, first scan, first goal, budget, approve, receipt) and three stretches in which the harness works alone. A first,
  working version of each screen stands beside it. CUS-2 to CUS-5 build them out: change the screen in `customer.js`, keep its place in `journey.js`.
- **`journey.js` holds the order, the example and every way** (`act`: step, state, what was tapped ─► the next step and state). No drawing there, no fact in `customer.js`: a new way gets its test in node.
- **Signing in and connecting (CUS-2)** are screens on two steps. Those between (`subs`: at GitHub (who you are, sign-in, one repository), whose account the code is in, the email link twice, at Railway, the account) have an address of their own and light the step they belong to (`stepOf`).
  A tap that stays on the screen makes no new entry in the history; what it says stands once at the top (`TOLD`) and goes with the next tap.
- **A page that is not ours never looks like ours** (`AWAY`): no logo, a dashed line under "GitHub's own page", its words first and what they mean under them. In the real product GitHub and Railway show their own page there.
  GitHub's three sentences at sign-in and the two choices of repositories are in its documentation (read 24 Dec 2026); "Read access to code" is not, and nor is the look of Railway's page: check both with a real app (INT-1).
- **What to choose at GitHub or Railway is said on Connect**, before the customer leaves: their pages are not ours to write on. The stand-in repeats it for the example only.
- **The rights have one list** (`rights` in `journey.js`): what each allows, what not, its name at GitHub or Railway, and how it ends. Four groups: now, once you connect it, later if you say so, never. A right moves as it is given or taken.
  Let into every repository, "your other repositories" stands under *now*, not *never*: GitHub would let it in, and the page says so.
- **Home (CUS-3) stands after the path, not on it** (`HOME`): eight screens lead to the first proven change, and home is where the customer lands every time after. The receipt leads there, "Home" at the top of every screen from the scan on, and signing in again.
  Its first sentence is `homeSays`: what waits for the customer, else what it is doing, else how the app is. "Your app works" is said only when the app reports its own errors (`sees`, CUS-6); with Railway alone "Your app runs", without it only what the code shows. What is broken stands first, also in the headline while it works on something else. Only a question about a goal comes before it, with that goal's words, so that a yes is never given for the wrong one.
  The one strong button (`first`): what is written in the field, else the repair of what is broken, else a goal that waits when the example knows no more. It is never the example's own.
  The numbers on the map are those of the lists. The counts of the last hour follow what is mended; while the emails are watched they are those of the watching screen. "It has only read your app" is said only before the first start (`didSays`).
  A long goal is cut to three lines on home; Approve shows it whole.
- **One goal is at work at a time.** The goal's fields are `RUN`; while a second one is written the first lies in `under`, and every way out brings it back. What waits is in `kept` and starts only at a tap; work that stopped at its limit waits there too, with what it used. A goal is on one list only.
  Leaving by "Home" keeps a goal that was changed and forgets one that was only looked at (`touched`).
- **Their own words** (`write`): the example knows its four goals by a few words (`ABOUT`). One fits: understood, and the words stay theirs. None or several: one question with the goals that are left, and "none of these". The answer turns into a goal that can be checked, with what they wrote above it. A real one reads the sentence; the note says so.
  **No typed word is lost**: a line not yet added is added by whatever is tapped next (`flush`), and the field keeps its words until they are given as a goal.
  A wish the scan did not find (`own`) is never listed as found.
- **Budget and limits**: a limit for this goal, one for the month (`month`, first `MONTH`; all goals together, also undone ones), and what stops it. A limit the month has no room for cannot be tapped; at the limit it can go up only by what is left; with nothing left nothing starts, and home says so. While another goal is at work the budget counts the rest of that one's limit too (`ahead`).
  A goal not started is taken off with one tap and can be put back; work that was paid for goes only after a second tap, and its tokens stay counted. What "done" means and what it leaves alone can each get up to five lines of the customer's; both come back at Approve.
- **Work can be stopped by hand (CUS-7)**: "Stop this work" on the working screen, folded; the second tap stands under what was used, in tokens and dollars, and that it is kept. `halt` is what was used then, and `costOf` what a goal that stopped has used, at its limit or before it: never count a stopped goal by its `limit`.
  It waits at home as other stopped work does and goes on from there without a question, as its limit was agreed to. Where the month has not the room for the whole of that limit it asks first (`onward`, `shortSays`): how far it can go this month, or that the month is used up. **A limit never goes down by itself**, and what was stopped by hand is never said to have stopped at a limit; left for later it is the same row as before. Its receipt leads home first, since stopping was the wish. Not offered while only checks run (they use nothing) or while it stands still for want of a key.
  For the product: a call to the model that is under way when they tap is still paid for, so the number may rise once more; say it again on the receipt.
- **Every limit has its dollars under it** (`priced`), at the budget as in "Limits and use"; the month's line gives what is used, the limit, and what it comes to at most with this goal.
- **What a second tap would do is said as what would be** ("If you disconnect it, ..."): as a plain sentence it reads as done after the first tap. Before the first reading nothing was read, so no message says that something was deleted.
- **A mark at the left of a line is never a cross where the line can be taken away**: "It leaves alone" has a lock, at the goal, the budget and Approve, and "Remove" is a word.
- The lines the customer added stand at Approve as "Also checked, as you asked" and under "Left alone".
- **Approve (CUS-4) says before the first scroll of a phone what a yes is given for**: today and after it, risk with the worst that can happen, undo, cost. A test measures it at 390 px for all four goals; on a narrower phone the last ones are one short scroll away. Under it: what it changed on the map, each line of "done when" with its proof, what it left alone, what comes after the yes.
  A goal gives all of it (`today`, `after`, `why`, `worst`, `stays`, `returns`, `bill`, `proved`, one for each `doneWhen`). What touches a second part names it (`also`). It has no way to real orders, so its own tests are with made-up ones.
- **Asked a second time**, what is new stands first: what the customer said, or what broke, and what it did about it. The example cannot answer free words and says so there.
- **The right to write is asked for on GitHub's page** (`github-live`), after Railway where that is missing. GitHub's right is for the whole repository; that we use it for one change is our promise, and both screens say which is which. A no changes nothing. Where the owner has to say yes, the customer taps "Put it live" again after it.
- **Sending back** is a screen of its own (`sendback`): words, and if they like the lines it is about. It says what it uses and whether the limit will stop it. Words not sent stay (`note`, `about`), also over home, over what broke and over another goal. It can be refused for good there, after a second tap.
- **Undo** is one tap while it watches; after that GitHub asks again (`undo`, `github-undo`), from the receipt at any time later, also while another goal is at work. It takes two minutes and says so (`undoing`), and it can fail: a newer change that needs this one, or an old version that does not start. Then nothing is undone.
  With something newer live, also while that is watched (`newer`), the app is first tested without this one, and a refusal names what stands in the way. A change that waits at Approve goes back through its checks (`recheck`), so nothing goes live that was tried on another version. The owner of the repository is told which change to take back, never "the last one".
- **For the product**: while it undoes there is no way home yet; there the customer should be able to leave, and home should say what is being undone, with a way back to it.
- **When something breaks it puts the old version back by itself** (end `broke`), says what broke, and can put that right. Its own finding is never shown as the customer's words (`said[].it`).
- **Paid work is never lost without a word**: what was undone or broke waits at home (`fell`) as work that stopped at its limit does, goes on from there, and goes only after a second tap. The log has its use once: `paid` is how much of a goal's use is in it already, so the month counts only what came after.
  A line in "What it did" that goes on from an earlier one says what it added. A past receipt never says what is no longer so: `sequel` knows whether its goal is at work or live again.
  Taken up again it never passes what the month has left. `ended` is the one place where a goal leaves the path.
- **The settings (CUS-5) stand behind Home** (`settings`, and from it `people`, `invite`, `person`, `links`, `usage`, `account`). Their first sentence is who decides and what it may do at this moment; that answer has one place (`mayNow`), and Settings, Connections and the account all take it from there; each row says how that part stands.
  A choice (`wish`) changes nothing until its own button is tapped, and is forgotten on leaving. What was changed is written down with its day (`acts`), also a connection that came back or was lost; looking writes nothing.
- **Back changes the screen, never what was done in the settings** (`returned`): an entry of the history older than the last such change is shown with the people, the month and the connections of now, and is rewritten so. A connection takes work with it, so there a screen of that work leads home. `turn` counts each new reading after a cut, as the connections alone look the same again after a reconnection. The entry a visit began with has its state too. Elsewhere in the example Back still takes back a choice; the product must not do that for anything that was really done. For the product too: several old entries can lead to the same Home one after the other, which looks as if Back is stuck; skip those.
- **Roles are four steps** (`ROLES`), each with all that is below it: look, suggest, decide, own. The violet band is as wide as the right, as beside the path. An invitation starts at the least; an owner is made only of somebody who is here; nobody changes their own role, so there is always an owner.
  Somebody else's goal waits like one's own, with their address (`asker`), starts at a tap of who decides, and keeps the address up to its receipt. A person is known by the address alone: who signs in by email gives no name.
- **A connection ends three ways.** By the customer, after a second tap (on Connect too, before the first reading: CUS-7) that names what goes with it (`cutSays`; the account's own deletion says the same, `goneSays`): with GitHub every change made from the code, at work or kept (log end `cut`, with what it used until then), not a goal that has not started, nor what is live. Home then says it is blind (`cut`) until the app is read again.
  By itself (`lost`, Railway in the example): it stands first at home, what it knew stays, and "Broken now" becomes "when it last looked". Not at all while a change is watched, as it must be able to put the old version back; the page says so, and that GitHub's and Railway's own settings always work. The last owner cannot delete the account then either (`mayGo`).
  Connected again is not read again: until the reading, home says exactly that, and what waits is listed without a start.
- **The month's limit** cannot go below what is used and what the goal at work may still take (`floor`). It is reached also from where it stands in the way (budget, limit, home), and `back` leads there again; a goal's limit that no longer fits goes down with it, says so, and comes back with the room unless the customer chose another (`fitted`, `was`). Dollars stand beside the tokens, second, on every screen that names the month. "Where it went" (`where`) adds up to the month's number, on the same scale.
- **What the documentation allows** (24 Dec 2026): a GitHub App has one set of rights for all its customers, so "read first, write at Approve" takes two apps, or one with the right to write from the first day (the page lists the choice). A key can be made
  for one repository and fewer rights, and lives an hour; the app can remove itself at GitHub. Railway's `project:viewer` lets the customer pick projects, and a Viewer sees no variables: so "the names of settings" of CUS-1 is gone. A Viewer
  gets no logs (INT-1, decided 26 Dec), so CUS-6 took every such claim off the screens. How a customer takes Railway's access back at Railway is not written either.
- **Promises these screens make, for PROD-3 to keep or strike out**: names and addresses in an error are blanked out before a model reads them; what was read is deleted on disconnecting; a sign-in link works once, for 15 minutes; the right to put live ends 30 minutes after the change, taken off at GitHub by the app itself (its documentation has a call for that), so GitHub asks at each Approve; it is used for the approved change only; when the app changed while a change waited, every check runs again before it can go live; an undo is tested first when something newer is live;
  an invitation works once, for 7 days, for its own address only; who is removed is out at once, also on pages that are open; every owner gets an email at 80% of the month, and when nothing more can start; that a connection was lost is noticed the same day;
  deleting the account deletes all three connections, unless there is another owner; the first reading is outside the month's limit, at most 2M tokens, once; the key is never shown again, never in a log or a page's state, and gone at a tap; we email when a repository's owner has answered.
- **No "never" that another right breaks**: a password kept at Railway is never seen, one written in the code can be, and both rows say so. No order, count or log line is read at Railway (CUS-6).
- **After signing out or deleting the account, Back opens Sign in**, never a screen from before (`era` in `customer.js`).
- **The tools as they are (CUS-6, after INT-1 and INT-2)**, chosen 26 Dec 2026: Railway's Viewer, and the customer's own key at Anthropic.
  - **What it cannot see is said, never guessed.** With a Viewer's right it knows that the app answers, not whether an order's email came. So "Order emails may not arrive" until it is known (`failing`: the customer pasted a line of the log, or the app reports its errors); one part of the map is dashed ("Errors", `unseen`) and the receipt has "What it cannot see". The scan shows no red then.
    The way to see it is a goal like any other (`report`): the app sends its own errors. From then on `sees` is true and the older words come back. `known` and `blind` in a goal are its words for the two cases; draw a goal only as `as(state, g)` gives it, and compare goals by their `id`, as `as` makes a new one each time (a list on home stayed empty because of that).
  - **Pasted lines** are looked through for an error and not kept: only that something fails is in the state, not the text.
  - **The key is a step of its own** (`key`), after the code and before the reading, as the reading already costs tokens. Its field is covered, never filled in again, and what was typed is never in a state, an address or a message. What a wrong key can be (none, unknown, unpaid, for too much) is said at the field. The way there at Anthropic is written on the screen, with a limit of their own to set.
    When it stops working (`off`, `refused`, `full`) a goal at work stops where it is and goes on after a new one; home says it first; nothing starts, but what waits for a yes can still go live.
  - **Whose account the code is in** (`whose`): a person's, where only that person can let us in, so they are asked in, made an owner and connect it themselves (three steps, two of them theirs); or an organisation's, where its owner is asked by GitHub. "Answered" is not "Connected": the customer finishes it (`finish`). At Approve and undo it says who has to say yes (`yesBy`).
  - **Undo by hand** (`handUndo`): where GitHub's yes is not theirs to give, or we cannot be reached, Railway's own "Rollback" is written out in steps, with what it does not take back. It is folded, and open by itself when our own undo is not possible.
  - **Connections has a card for each tool**: how it stands, when it was last seen, who connected it, "Try now", and what is left to do at the tool after a cut or a new key (`todo`), as we cannot do that for them.
  - **An app that runs elsewhere** (`runs`, `nowhere`) is read and changed in a copy, and nothing goes live from here. Connect says it before the key is asked for, and the question then reads "Done on a copy. We cannot put it live.": no undo, no bill, no "after your yes". The customer hands it over (end `handed`): it leaves the path, so that it does not block the next goal, and its use stays counted. It may never go live there, so home names it (`handedOver`, a clock on the map) until the customer says that it works, and its receipt keeps the message and the files. The two rights that need Railway stand apart as "Not possible yet" (`when: 'away'`).
  - **Asked is said, not asked again** (`asked`, for an undo `pending`): once somebody else has to say yes, the question waits for them by name, also at home and after a new load, without the strong button and without the gradient (`quietly`, CUS-7): the same panel, white with a line around it. Everything else on that screen says "they" too, also after a no at GitHub. Sending it back or "Leave it live" ends that.
  - **A green tick only for what somebody has seen to work** (`unsure`): the app's own report, or the customer ("I ordered, and the email came", `confirmed`). Until then the tick is grey, on the receipt, on home and for what was handed over.
  - **What owner means is said before it is given**: spend with the key, put live, change rights; and that it can be taken back once the code is connected.
  - **Money at Anthropic**: credit has to be bought before a key works, so it is step 1, with a sum that is enough for the first goal. A second key goes into the same workspace, as its limit is the customer's own ceiling.
  - **A message at a field has an ink bar**: nothing is broken when something is not filled in.
  - **What the step costs, tried by touch in DevTools at 390 px against the drawing without it (27 Dec)**: one screen, one button and one field more (from Connect to the reading 6 buttons instead of 5, and the paste), and 130 words to read, which is some 35 seconds (with the list of what one will pay 180 words, 45 seconds). The time at Anthropic (account, card, workspace, key) cannot be tried from here; the example's 6 minutes are a guess. It is the hardest step of the path; keep it, as the customer's own key was chosen, and measure where customers leave.
  - **Left:** the state between "saved at GitHub" and "live at Railway"; "cannot be seen since 14:05" for a tool that is down for a while; the last day of a key, if it has one; that a person who is removed may still know the key.
- **On a computer** (`size=full`, "On a computer" under the screen): the screen is a window of its own on the glass, without the path. A screen that gives a `side` has two columns there (sign in, connect, a goal, its budget, home);
  the others stay one column until their task gives them one. On a phone the `side` stands under the body.
- **The state is in the browser's history**, one entry a step, so Back takes back a choice and a new load keeps it. `opened` gives an address that is opened by itself a state that can be
  (the receipt of a change that went live; a limit that was reached).
- **What it may do** rises and falls with the step (`may`): nothing, read, change its own copy, put this one change live, and back to reading. The band on the right of the path is that number, and nothing else.
- **The clock** is the sum of the example's minutes; the sentence under the headline adds them up. They are made up and the page says so. The guess and what was used follow the size of a real task here (about 10 to 20M tokens); dollars are one rate.
- **Off the straight way**: no cloud account (the findings are the same, but going live asks for it), a limit that is too low (it stops and asks), sent back (time and tokens go up), undone, stopped, a goal in the customer's own words.
- **The dashed button is the example's, not the product's**: in it, time passes. A real screen will change by itself and send a message.
- **Red is only for what is broken**, the gradient only for what waits for the customer, violet for what one taps and the small charts, a green tick on the map for what was mended.
- **A phone shows one thing at a time**: the path, or one screen with its button at the foot. `NARROW` in `customer.js` and the query in `customer.css` hold the same words.
- **By touch only (MOB-4, `tests/test_ui_customer_touch.py`)**: the way from Sign in to the receipt with a finger alone, at 390 and 360 px and held sideways. What it holds:
  - **Two quick taps go one screen.** Every screen has its button in the same place, so a second tap within half a second would press the next one unread ("Put it live", then GitHub's yes). What came at a tap takes none for that time (`guard`, `UNREAD`), counted by the finger's own time, as a slow phone may still be drawing; with a mouse only a double click is held back, a key or a screen reader's press never.
    A test that taps twice within that time has to wait as a person would.
    For the product: hold this on the server too, a yes names the version of the change that was on the screen.
  - **A folded part opens in sight** (`reveal`): one just above the foot would open behind it. It is brought up as far as its own name stays on the screen.
    Its button ("Delete the change", "Disconnect it now") can then lie under the finger that opened it: a part just opened takes no second tap either, until half a second after it stands still (`brought`).
  - **Held sideways, Approve says what a yes is for before the first swipe**: today beside after, the whole of "After your yes", and the word for the risk; the line about GitHub stands beside the buttons. Undo and cost come with a swipe there.
  - **The keyboard**: on Android the page gets lower with it (`interactive-widget=resizes-content`), so the field and its button both stay in sight (`typing`); held sideways too little is left for both, there the button comes with a swipe.
    An iPhone lays its keyboard over the page: the button is behind it until the keyboard is shut. Not tried on either phone.
- **For PROD-1**: a customer, a sign-in, a connection with its rights and their end, a scan and its findings, a goal (words, what was asked and answered, done when, leaves alone, which lines are the customer's, waiting or not), a limit and each time it was raised, a limit for the month, a run, a change with its checks and its reading, an approval (who, when, for which version of the change) or a sending back with its words and lines, words not sent yet, a refusal, each right to write with its end, a release, its watching, what broke, an undo (asked, done or failed), work that is kept, a receipt; a member (address, role, since when), an invitation (role, sent, ran out, taken back), who suggested a goal and who started it, a change of a setting (who, what, when), a connection that was lost.
- **What was used never gets less** (`leg`): after a raised limit or a sending back the work goes on from there, for the time that is left. A step tapped on the path goes through `opened` too.
- **The example keeps the promises of Connect**: at Railway it sees whether the app runs and which version, never an error, a count, who ordered what, nor a setting; a fix that needed a password would need a screen for it.
- **Not decided** (the page says so, with what was taken here): who signs in first, repository and cloud account on one screen, and when the customer pays (no screen asks for it yet).
