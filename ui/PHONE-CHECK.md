# The phone check

Run on every page before it is called done, on real data, with the Chrome DevTools tool. It answers one
question: does this page truly work under a thumb? The measuring is done by `phone_check.js`; the looking is not.

## The sizes
| Held | Small phone | Phone | Large phone | Tablet |
|---|---|---|---|---|
| Upright | `360x800x3,mobile,touch` | `390x844x3,mobile,touch` | `430x932x3,mobile,touch` | `768x1024x2,mobile,touch` |
| Sideways | `800x360x3,mobile,touch,landscape` | `844x390x3,mobile,touch,landscape` | `932x430x3,mobile,touch,landscape` | `1024x768x2,mobile,touch,landscape` |
| Sideways, short | `800x290x3,mobile,touch,landscape` | `667x375x2,mobile,touch,landscape` | | |

The tests read this table: a size added here is tested too. The first two rows are whole screens. In a browser tab the
address bar takes some of that; sideways it matters most, so the last row takes 70 px off the small phone (an allowance), and adds an old small phone.

## The steps
1. No StockAgent suite may be running (the track's rules say how to see it). Start the app on a free port:
   `python3 ui/server.py --port 8771 --db /home/coder/project/autopilot/logs/harness.db --plan /home/coder/project/StockAgent/docs/planning/PI-2026-09/STATE.json --font /home/coder/project/harness-ui/fonts/outfit.woff2`
   (the defaults are for the folder the app is served from, not for a worktree).
2. `new_page` with the page's address. Tonight takes a night: `?night=2027-03-10`. Choose a full one, then repeat step 3 on an
   empty one and one with a question open (`python3 ui/night.py --db <the log> --night <the date>` tells: `sessions`, `needs_you`).
3. For each of the ten sizes, with the page's own `pageId`:
   1. `emulate` with the `viewport` from the table;
   2. `navigate_page`, type `reload` (the page must also start at this size, not only shrink to it);
   3. `evaluate_script` with `sourcePath` set to the full path of `ui/phone_check.js`. Pass: `faults` is empty.
      `full` must be `true` for a full night (`false`: it had nothing to show). Read `skipped` too: it names what was not
      there to open, so it was **not** checked;
   4. `list_console_messages` with types `error` and `warn`, and `includePreservedMessages`: none. Not later: a new load forgets them.
4. `take_screenshot` and look, at 360 upright, 844 sideways and 768: as it opens, with the filter open, with one
   session open. Is the first thing on the screen the thing that matters? Does anything look squeezed or lost?
5. `lighthouse_audit`, device `mobile`: accessibility 100 and best practices 100. SEO does not count: the page is private.
6. `close_page`. Write one row per page under "Runs", with no word from the log.

## What `phone_check.js` looks for
It opens what a thumb would open (the filter's sheet, or its menus on a tablet, a filter on, the menu of all pages, and the page's own list
and detail), looks at each, and shuts it again. A page with something of its own to open adds it to `OWN` there,
and names in `must` what has to open when the page is full.

| Rule | A fault is |
|---|---|
| not ready | the page is still reading after 10 seconds, or says that it could not read |
| not opened | the page is full, and a part it must be able to open did not open |
| sideways | anything past the left or right edge, unless it sits in a part that scrolls or cuts by itself |
| target | a control, or a part with the hand's pointer, under 40 px in width or height; a card that opens as a whole counts as the card |
| covered | a control whose middle, or a point towards one of its sides, is under something else or cannot be brought onto the screen |
| reach | held upright, what is used most (the tabs, the night's arrows, Filter, Clear, the way out of a sheet) begins in the upper half; a page marks its own with `data-thumb` |
| behind | on a phone, a control of the page that still takes a tap while a sheet is open over it |
| unseen | a menu, a sheet or a panel that opens where the screen does not show its beginning |
| text | words under 13 px, as drawn: also in a picture that shrinks, and words from the style sheet |
| drawn text | the same, for words drawn on a chart |
| field | a field under 16 px: an iPhone then zooms the page when it is tapped |
| keyboard | a field that, while typing, would be behind the keyboard or under a bar |
| too tall | a part that stays in place, is taller than the screen, and does not scroll by itself |
| room | bars that stay in place and leave the page less than half of the screen, as it opens and with a filter on |
| end | on a page scrolled to its end, words still under a bar that stays |
| collision | words that run into other words |
| cut | words cut off at the side with no "…", or through their height; a picture or a control past the edge of a box that cuts it |

## What it cannot tell
- It is Chrome's idea of a phone. Say "checked in Chrome only", never "works on iPhone".
- There is no real keyboard: it allows 380 px upright for the keyboard and the browser's bars, 210 px sideways, and
  430 px on a tablet held sideways, 150 px at 800x290 where the bars are already off. These are allowances, not measurements.
- A bar in the chart can be thinner than 40 px. Every session is also in the list below it, where it is a full target.
- It does not see a part that takes a tap but has neither a control's tag nor the hand's pointer, text inside an image file,
  text made small by a CSS `transform`, an outline or shadow that is cut, a badge lying over words, two controls that
  overlap a little, or a plain block (not a picture) cut by its box. Look for these by eye.
- Contrast and names for a screen reader are Lighthouse's part (step 5), in the state the page opens in.

## How soon it stands
On Chrome's "Slow 4G" (562 ms before an answer begins, 180 KB a second) and a processor 4 times slower, at 390 x 844, a page must show its headline's answer and its first panel within
**3,000 ms** of the tap, and move by less than 0.1 while it comes. The times mean something only on a quiet machine, so it goes through `run/box.sh`, like every browser:

    echo '{"base": "http://127.0.0.1:8771/", "pages": ["", "cost", ">cost"], "runs": 3, "second": true, "total": true}' | NODE_PATH=<StockAgent>/node_modules node ui/phone_speed.js

`useful` is the time that counts, the middle of the runs; `done` when the page's first answer is drawn; `paint` the first thing drawn; `moved` the layout shift, with what moved in `shifts`;
`kb` what came over the line until then; `total` (when asked for) what came in all, with the longer answer, the other scripts and the menu's reading, which come after it; `second` the visit after it.
`">cost"` is a tap on Cost the moment Tonight stands, counted from the tap: also within 3,000 ms. With `SAY=1` each page is said as it is done.
Only this script measures it: the DevTools tool's "Slow 4G" had no effect here on 27 Dec 2026, so a time read there is that of a fast line.
It leaves out what lies between the phone and this machine: code-server's login and its proxy are not in it.

## Runs
A row per page. Fixed faults are named, so the next page does not repeat them.

| Date | Page | Nights | Faults found, then fixed | Now | Lighthouse (phone): access, practice |
|---|---|---|---|---|---|
| 23 Dec 2026 | Tonight | full, with a question; empty | Small switches 36 px high from 761 px up; search field 15 px there; marks on the chart 12 px; the last choice of a long menu under the tabs at 800x360; sideways, the menus opened below the screen and the open filter with the tabs took more than half of it; the cost chart cut off at 768; the page still live behind an open session | no fault at all ten sizes | 100 (was 98: a heading level was skipped), 100 |
| 23 Dec 2026 | Sessions, and one session (SCR-2) | every night; one night; a phase with helpers; the longest chat | The last two menus opened past the right edge of a tablet. By eye only: the bars of the sizes were not as high as their counts | no fault at all ten sizes | 100 (was 96: a list badly built), 100 |
| 23 Dec 2026 | Cost (SCR-3) | every day; two single days | None by the check. By eye only: on a tablet names broke in the middle of a word, the dollars ran past their panel, a row's detail was squeezed beside its figures | no fault at all ten sizes | 100, 100 |
| 23 Dec 2026 | Decisions (SCR-4) | every night; two single nights | The links to a session 20 px high, then a line over their edge; on one night the filter's sheet was so short that its search field lay behind the keyboard (now a least height, for every page) | no fault at all ten sizes | 100, 100 |
| 23 Dec 2026 | Tonight in the phone shell (MOB-2) | full, with a question; one session | The filter's Clear and the way out of a session at the top, out of a thumb's reach; the questions opened above their own button; held sideways the hours shared a line with a menu and shrank | no fault at all ten sizes | 100, 100 |
| 23 Dec 2026 | Trends (SCR-5) | every week; one week; made-up logs of 7 and 14 weeks | The figures over the bars ran into each other on a tablet held upright (three charts in a row there; now one under the other). By eye only: the figure took its room from the bar, so 48% and 58% were drawn the same height; with a seventh week the week names touched at 360 | no fault at all ten sizes | 100, 100 |
| 23 Dec 2026 | Tasks (SCR-6) | the open plan; one task; set aside; done; the filter | By eye only: the bar at the foot lay over the name of what comes next, which the first test missed as it measured against the window; a long reason pushed the rows out over the violet panel; two class names met older ones and coloured a list red | no fault at all ten sizes | 100, 100 |
| 23 Dec 2026 | Proof (SCR-7) | every receipt; one receipt with a gap | None by the check. By eye only: a mark did not say which check it was (no column heads on a phone); held sideways the four checks took two lines each; a task's name broke at its hyphen. The check itself named the menus by their place, so a new menu shifted them all: now each by its own words. After its reviews: a button under the line below it, a session's name 33 px wide | no fault at all ten sizes | 100, 100 (before the reviews' fixes) |
| 24 Dec 2026 | Health (SCR-8) | now; one day | The count beside a mark 12 px; a day's mark ran into the name of the line when its bar reached it (found on invented logs only: the name now stands in the key). By eye only: a day's lists were squeezed into one narrow column; a mark stood far above its bar. The check first ran on logs of another year, so the page was empty and it said so | no fault at all ten sizes | 100, 100 (before the last four small fixes) |
| 24 Dec 2026 | Alerts (SCR-9) | every day; one day; one problem | None by the check. By eye only: the zero rows of the sum pushed the problems off a phone's first screen (left out there now); words ran together in a problem's sheet. After its review: the day cells were painted over the way back, held sideways | no fault at all ten sizes | 100, 100 (also with a problem open) |
| 24 Dec 2026 | Rules (SCR-10) | every rule; one rule; one decision | None by the check. By eye only: three class names met older ones (a violet panel, outlines over the bars, the half-held mark squashed to a dot); now its own names, and a test measures every mark | no fault at all ten sizes | 100, 100 (before the review's fixes) |
| 24 Dec 2026 | Points (SCR-11) | every story; one story | None by the check. By eye only: at 360 “48 stories” broke in two; the page's name took two lines in a tablet's rail. By the reviewer: a tapped dot's answer lay under the bar at the foot | no fault at all ten sizes (real data: before the last two commits) | 100, 100 (before the review’s fixes) |
| 24 Dec 2026 | Customer screens (CUS-1): the path, seven screens, three stretches, the limit | invented example, no log | The step names 32 px high; numbers on the small map 12.9 px at 1024. By eye only: the buttons did not stay at the foot; a long address in the customer's words made the page 629 px wide | no fault at all ten sizes | 100, 100 |
| 24 Dec 2026 | Sign in and connect (CUS-2): eight screens, every right open | invented example, no log | The words in the small map 12.3 px in the narrow column at 1024; held sideways the email field lay behind the keyboard. By eye only: a right said "your other 3" before one was chosen; two class names met older ones. After its review: a long email address crushed the logo | no fault at all ten sizes | 100, 100 |
| 24 Dec 2026 | Estimate (SCR-12): all that waits; a typed requirement, split | real data | The text field behind the keyboard on a tablet held sideways and at 800x290: the page was too short to bring it up. By eye only: the low end of a wide range stood outside its panel; a long label ran into the bar | no fault at all ten sizes | 100, 100 |
| 24 Dec 2026 | Track record (SCR-14): six judged; none judged yet | real data, on a copy filled that night and as it stood | None by the check. By eye only: a class name met an older one and drew every range the same length; the page's name took two lines in a tablet's rail (now “Record”); the words pushed the first story off the smallest screen; with none judged the main place stood empty. By the reviewer: with no judged story left the filter's “Show” led to nothing and threw an error | no fault at all ten sizes | 100, 100 |
| 25 Dec 2026 | Home and a goal (CUS-3): 16 states, among them a goal at work, one that waits, the question, the budget, every goal taken | invented example, no log | “Open” 34 px wide. By eye only: a class name met an older one and pushed “Add one of your own” to the right. By the reviewer: a goal of 570 characters filled the first screen (now three lines there) | no fault at all ten sizes | 100, 100 |
| 25 Dec 2026 | Approve, send back, undo (CUS-4): 33 states, among them asked a second time, it broke, an undo tested first, refused | invented example, no log | None by the check. By eye: long words sent back stood twice and pushed the facts down (three lines now). By the reviewer: risk, undo and cost did not all fit above the button for every goal (the words have the whole width there now; at 360 px the last ones still need a short scroll) | no fault at all ten sizes | 100, 100 |
| 25 Dec 2026 | Settings (CUS-5): 31 states, among them a team, a role to be saved, GitHub gone and back, Railway ended by itself, limits with a goal at work | invented example, no log | None by the check. By eye: a class name met `body.one` and put every bold figure on a line of its own; a bar beside one goal alone looked like a month used up. By the reviewer: the warning before making somebody an owner lay under the button's edge (it stands above the button now) | no fault at all ten sizes | 100, 100 |
| 25 Dec 2026 | Models (SCR-13): the scales by job, the tasks under them, one task open | real data, the calibration runs of 24 and 25 Dec | The crosses of failed tries touched each other at all ten sizes; they are drawn, not written, now. By the reviewer: on a phone the scale stood only once at the top, far from the last job (it is under each job now) | no fault at all ten sizes | 100, 100 |
| 25 Dec 2026 | Track record and Estimate again (SCR-12R): the estimator's repaired method, fifteen judged | real data | None by the check. By eye: a new line touched the buttons under it, and past runs that spread wider made two names of a scale run into each other; both fixed. After the review only words changed. | 10 sizes, 2 pages, no fault, no page error; 360, 390 and 1440 looked at | 100, 100 |
| 25 Dec 2026 | Every page on the harness's log once more (MOB-3): 14 pages, two nights, one session | real data | None by the check. By eye only: an empty line in every session's card (a class name met Proof's `.sum`); the week names of Trends in one line or two; story names cut to half the card on Track record; charts by kind with no figure; a session's sheet left a strip of the page | no fault at all ten sizes, 160 checks | 100, 100 |
| 26 Dec 2026 | Rules once more (SCR-10R): the hours, a day tapped, the release's rule | real data | None by the check. By eye only: the longest day's times took a line more and pushed the bars down (the room is kept now). By the reviewer: under a mouse that move told the next day's times | no fault at 360 and 390 by hand; all ten sizes on invented data by the test | 100, 100 |
| 26 Dec 2026 | Customer screens by touch only (MOB-4): sign in to the receipt, by GitHub and by email, sent back once | invented example, no log | By the touch test: a second quick tap pressed the next screen's button unread; a folded part opened behind the foot; the keyboard hid the field or its button. By the reviewer: “Or drop this change” moved up as it opened, and a second quick tap deleted the change; held sideways “Put it live” stood there before what it does could be read | the whole way by finger at 390, 360 and 800x360; no fault on sign in, approve and email by hand | 100, 100 |
| 27 Dec 2026 | Customer screens after the list of tools (CUS-6): the key, whose account, what cannot be seen, undo by hand, Connections | invented example, 34 states | The field for the owner's email lay under the keyboard (it stands before the steps now). By the browser tests: home listed no finding any more. By the reviewer: a paid change that cannot go live said “Ready. It waits for you”; a request already sent was asked again; credit was not named before the key failed for want of it; a green tick for what nobody had seen work | no fault at all ten sizes | 100, 100 |
| 27 Dec 2026 | Customer screens, five older points (CUS-7): work stopped by hand, dollars at the limits, asked and waiting, Disconnect, what is left alone | invented example, 15 states | By eye: a line to come stood in a pale box since CUS-6, a long line of the customer's own touched the one above it, and that the owner was asked was said three times. By the reviewer: with a short month, stopped work went on with a lower limit and no word about it | no fault at all ten sizes; "Stop this work" stands above the foot before any scroll | 100, 100 |
| 28 Dec 2026 | How soon every page stands (MOB-5) | the whole log; a tap from page to page; a task and an older day of Cost; lines that break, stall or stop | Before: 7.1 to 9.9 s. After the first build, by its reviews: a lost script left a page waiting for good; a tap took over 3 s; a search before all words were here gave counts too low; Cost with a task took 3.3 s; what never answers was waited for without end, and "Try again" then waited behind it; an answer that broke off was called "signed out"; a page left while its script came never read again; Trends right after Sessions got the reading that was dropped, also once the script was there | in the middle of 3 to 5 runs every page timed stands within 3 s (the slowest, Trends, 2.96 s; most within 2.6 s), opened or tapped, and moves by less than 0.1. The machine was busy all day: once each, Sessions (3.1 s) and Cost (3.2 s) were over in the middle, and 2.4 to 2.7 s when timed again. Chrome only: no iPhone, and without code-server's login and proxy | not run |
| 28 Dec 2026 | The whole product (FIN-1), measured by a script with the same check, Lighthouse with the DevTools tool: 14 harness pages and all 34 customer screens, also at 1440x900, 1366x768 and 1920x1080 | the real log; the invented example | On a PC the last entry of the menu was half hidden; two buttons on Decisions were read out in other words than they show; the check wanted a summary open where all are links | no fault at all ten sizes, nothing sideways on a PC | 100, 100 (the 14 harness pages, and Approve) |
| 31 Dec 2026 | One task's own screen (EASE-4), by a script with the same check; the look and Lighthouse with the DevTools tool | a copy of the whole log; 16 tasks | By the browser tests: the arrows' class met a kind of waiting called "turn", whose row shrank to 44 px. By the reviewer: work that was done read as "to come", yellow asked nothing of the owner, a history line began with another task's news, and its lines ran together | no fault at all ten sizes; the longest first view 116 words on a phone, one screen each | 100, 100 |

Seen by eye in that run and fixed: a phone held sideways got the computer's layout; at 768 px the cost touched its
chart; the rings filled the sideways screen; a comma could start a line; at 360 the hour
21:00 was dropped, so the steps looked even and were not. Each has a test now. Left for MOB-5: the page moves while it loads
(Lighthouse, layout shift 0.174; after MOB-2 0.133).

In the SCR-2 run the ten sizes were measured in the installed Chromium by a script (`phone_check.js`, the same file, 50 checks, no console error), and 360, 768,
844 and 1440 looked at with the DevTools tool. The check itself was wrong once: begun before the page had read, it took a phone for a
computer. It waits first now. A figure that is drawn (a bar's height) is not checked by it: each page tests that itself.

Run the check on an address that opens with nothing over the page. With a sheet open already (`alerts?problem=…`, `proof?task=…`) it measures the page behind the sheet and calls it covered; it opens the sheet itself in its own turn.

A summary on Decisions with a session of its own is a link to it, and only the others open over the page: the check asks for "one summary" only where there is one of those (28 Dec 2026).
