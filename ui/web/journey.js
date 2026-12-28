/* The customer's journey on an invented example: its steps in their order, what the harness may do at each, how long
   each takes, and where every choice leads. Nothing here reads the harness's log, and nothing is sent anywhere.

   A state is a small plain object, kept in the browser's history, so that Back brings each choice again:
     { by, mail, code, repo, cloud, scanned, told, back, goal, words, wrote, more, leave, limit, from, sent, said, note, about, held, stopped, end, done, stands, under, kept, log, look, typed,
       asker, people, who, guest, wish, month, lost, cut, acts }
   by     how the customer signed in          mail   the address the link went to
   code   GitHub let it into 'one' repository or 'all' of them, or has 'asked' the owner; null: not connected
   repo   the repository that is the app      cloud  the cloud account is connected; false: left out, null: not yet
   told   what is said once at the top (TOLD) back   where Railway's page leads, if not to Connect
   goal   the finding they chose              words  the goal in their own words, null: as proposed
   limit  in millions of tokens               sent   how often the change went back, said: why, one for each { text, about, it: true when it found that itself }
   note   what is written for sending it back and not sent yet, about: the lines of the change it is about
   from   what was used when the work went on: after the limit was raised, or after a sending back
   end    'live', 'undone', 'broke' (put back by itself), 'dropped' (refused) or 'stopped'       done   the goals finished before this one
   wrote  what they wrote when it had to ask  typed  what stands in the field and is no goal yet
   more   what must also be true at the end   leave  what else it leaves alone, both in their words
   stands at home: where the goal is that is under way ('working', 'limit', 'approve', 'watching'); null: none
   under  the goal under way while another one is written        kept   goals that wait for their start, or that stopped at a limit
   taken  the goal just taken off the list, to be put back
   log    what was done, with what it used    look   the past receipt that is open
   held   it waited before                    stopped  it stopped at its limit, or by the customer's hand, and what it did is kept
   halt   what was used when the customer stopped it by hand, null: it stopped at its limit, or did not stop
   fell   work that is kept after it was 'undone' or 'broke'      paid   how much of what was used is in the log already
   recheck  the change waits for its checks once more, as an older one was undone under it
   tested   the app was tested without the change that is being undone
   gone   millions that the work used which was just deleted
   people who else is here: { mail, role, in: they came, sent: the day of the invitation, old: its link ran out }
   who    whose page is open, null: your own       guest  the invitation that is being written: { mail, role }
   wish   a role or a month's limit that is chosen and not saved yet
   month  the limit for all goals of a month       asker  who suggested the goal, null: you
   lost   the day the cloud account was lost, by nobody's tap here      cut  GitHub was disconnected, and the app is not read again yet
   acts   what was changed in the settings: { text, day }
   turn   one more each time the app was read again after GitHub was cut off: what came before that is over
   was    the goal's limit before a lower month took it down
   key    the customer's key for the model: 'on', 'off' (taken away here), 'refused' (Anthropic no longer takes it) or 'full' (their own limit there is reached); null: not yet. The key itself is in no state
   ends   the day the key runs out, if they said one       hub    who signed in by email has said who they are at GitHub
   place  whose account the code is in: { name, kind: 'person' or 'org' }       host   the address of that person, who has to let it in
   codeBy who let it in, null: you        runs   the app runs at a place that cannot be connected yet
   failing  it is known that the order emails do not go out       pasted  lines from Railway's log, not read yet
   saw    on a line of the log: the app reported its errors that day       tried  the connection that was tried just now
   since  the day each connection was made anew     todo   what is still to be done at the tool itself: { cloud, key }
   ui/RULES.md, "The customer's screens"; tests/test_ui_journey.py. */
(function (root) {
'use strict';

const BEGINS = 19 * 60;                    // the example begins at 19:00
const RATE = 0.43;                         // dollars for a million tokens in the example
const BROKE = 4;                           // minutes until something breaks, where the example lets it
const AGAIN = { tokens: 2.1, minutes: 25 };           // what one sending back costs
const LIMITS = [10, 20, 30];
const MONTH = 60, MONTHS = [30, 60, 90, 120];          // the limit for all goals of a month, in millions: the first one, and those that can be chosen
const DAYS = ['Wednesday', 'Thursday', 'Friday', 'Saturday', 'Sunday', 'Monday', 'Tuesday'];          // each goal of the example has an evening of its own

/* may: 0 nothing, 1 read, 2 change its own copy, 3 put this one change live */
const MAY = ['Nothing', 'Read only', 'Change its own copy', 'Put this one change live'];

const steps = [
  { id: 'signin', who: 'you', name: 'Sign in', asks: 'Can I look first, before I give it anything?', minutes: 1, may: 0,
    decides: 'how to sign in',
    ifNot: 'They leave. Nothing was read, so nothing has to be deleted.' },
  { id: 'connect', who: 'you', name: 'Connect', asks: 'What will it see, and can it break anything?', minutes: 3, may: 1,
    decides: 'which repository, and the cloud account',
    ifNot: 'With no cloud account it reads the code all the same. Before anything goes live it asks again.' },
  { id: 'key', who: 'you', name: 'A key for the model', asks: 'Why another account, and what will it cost me?', minutes: 6, may: 1,
    decides: 'the key, and a limit of their own there',
    ifNot: 'Nothing is read. This is the hardest step of the path, and some will leave here.' },
  { id: 'reading', who: 'harness', name: 'Reads the app', minutes: 6, may: 1,
    what: 'It reads the code. The customer can close the page and gets a message.' },
  { id: 'scan', who: 'you', name: 'First scan', asks: 'Does it understand my app, and what is wrong with it?', minutes: 2, may: 1,
    decides: 'which finding comes first',
    ifNot: 'They keep the map and the findings. Errors of the live app it cannot see yet, and says so.' },
  { id: 'goal', who: 'you', name: 'First goal', asks: 'Has it understood what I want?', minutes: 2, may: 1,
    decides: 'the goal, and when it is done',
    ifNot: 'They write a goal of their own. If it is too vague, it asks one question before it guesses.' },
  { id: 'budget', who: 'you', name: 'Budget', asks: 'What will this cost me, at the very most?', minutes: 1, may: 2,
    decides: 'the limit, and the start',
    ifNot: 'Nothing starts. The goal waits as a draft.' },
  { id: 'working', who: 'harness', name: 'Does the work', minutes: null, may: 2,
    what: 'It changes a copy, tests it, and has a second agent read it. At the limit it stops and asks.' },
  { id: 'approve', who: 'you', name: 'Approve', asks: 'What changes for my customers, and can I undo it?', minutes: 2, may: 3,
    decides: 'put it live, or send it back',
    ifNot: 'They send it back in their own words, or drop it. Nothing goes live without this tap and a yes at GitHub.' },
  { id: 'watching', who: 'harness', name: 'Watches it live', minutes: 30, may: 3,
    what: 'It puts the change live and looks whether the app answers. If not, it puts the old version back and says so.' },
  { id: 'receipt', who: 'you', name: 'Receipt', asks: 'Did it really work, and what did it use?', minutes: 1, may: 1,
    ifNot: 'They can still undo it, now or later, with a new yes at GitHub. The receipt also says what was not done.' },
];

/* where the customer lands every time after the first: it stands after the path, and takes none of its time */
const HOME = { id: 'home', who: 'you', name: 'Home', asks: 'Is my app all right, and does anything wait for me?', may: 1, decides: 'the next goal' };

/* screens between: they belong to a step, have an address of their own, and stand on no line of the path */
const subs = {
  'github-in': { of: 'signin', name: 'At GitHub' },
  email: { of: 'signin', name: 'Email link' },
  mailed: { of: 'signin', name: 'Look in your mail' },
  'github-who': { of: 'connect', name: 'At GitHub' },
  'github-code': { of: 'connect', name: 'At GitHub' },
  whose: { of: 'connect', name: 'Whose account' },
  railway: { of: 'connect', name: 'At Railway' },
  account: { of: 'connect', name: 'Your account' },
  own: { of: 'goal', name: 'A goal of your own' },
  ask: { of: 'goal', name: 'One question' },
  limit: { of: 'working', name: 'At the limit' },
  sendback: { of: 'approve', name: 'Send it back' },
  'github-live': { of: 'approve', name: 'At GitHub' },
  undo: { of: 'receipt', name: 'Undo' },
  undoing: { of: 'receipt', name: 'Undoing' },
  'github-undo': { of: 'receipt', name: 'At GitHub' },
  settings: { of: 'home', name: 'Settings' },
  people: { of: 'home', name: 'People' },
  invite: { of: 'home', name: 'Invite someone' },
  person: { of: 'home', name: 'One person' },
  links: { of: 'home', name: 'Connections' },
  usage: { of: 'home', name: 'Limits and use' },
};

/* Who may do what: four steps, the highest first. Each may do all that the ones below it may. */
const ROLES = [
  { id: 'own', name: 'Owner', can: 'Also invites people, connects and disconnects, and sets the limit for a month.', says: 'owns this app too', let: 'Make them an owner too' },
  { id: 'decide', name: 'Can decide', can: 'Also starts goals, puts changes live, sends them back and undoes them. May use up the whole limit for a month.', says: 'can decide', let: 'Let them decide' },
  { id: 'suggest', name: 'Can suggest', can: 'Also writes goals. They wait until somebody who decides starts them.', says: 'can suggest goals', let: 'Let them suggest goals' },
  { id: 'look', name: 'Can look', can: 'Sees your app, every goal and receipt, and what was used. Changes nothing.', says: 'can look', let: 'Let them only look' },
];

steps.filter(s => s.who === 'you').forEach((s, i) => { s.n = i + 1; });

/* `known` takes the place of a line once it is known that it is broken; `blind` as long as the app does not report its errors (`as`) */
const ANSWERS = ['The new version is out', 'Your app answers'];
const DOWN = { fault: 'Your app did not answer any more.', mended: 'Starting your app with this change is now a check of its own.' };
const goals = [
  { id: 'mail', called: 'The email fix', part: 'mail', title: 'Order emails may not arrive',
    seen: 'The app still calls an address that the mail service has closed. We cannot see whether emails go out all the same.',
    words: 'Make sure every order gets its email, and show me if one fails.',
    doneWhen: ['A test order gets its email within a minute', 'If an email fails, it stands beside its order'],
    leaves: 'Prices, payments and your customers’ data',
    guess: [11, 16], uses: 13.2, minutes: 131, checks: [214, 6],
    files: [['mail/send.py', 31, 12], ['mail/retry.py', 44, 0], ['order/list.html', 6, 1], ['settings.py', 3, 3], ['tests/test_mail.py', 58, 2]],
    proved: ['A test order got its email after 8 seconds', 'We made one fail: after 2 minutes it stood beside its order'],
    today: 'The app calls an address that is closed. Order emails may not arrive.', after: 'The email comes within a minute. If one fails, you see it beside the order.',
    changes: ['Order emails go out through the mail service’s new address', 'An email that fails is tried three more times', 'If it still fails, you see it beside the order'],
    risk: 'Low', why: 'Only the emails change. Orders go through whatever happens.',
    worst: 'An email comes twice, or not at all.', fault: 'An order got the same email twice.', mended: 'An order that has its email gets no second one.',
    returns: 'Your app calls the closed address again, so order emails may not arrive.', stays: 'Emails that were sent stay sent.', bill: 'Your bill at Railway stays as it is.',
    live: [...ANSWERS, 'No new errors', '2 orders so far, 2 emails arrived'],
    proof: '9 orders since, 9 emails arrived', left: 'Whoever ordered before this may have got no email. It did not write to them; your app can list those orders for you.',
    known: { title: 'Order emails do not go out', seen: 'Your app reports that it cannot send them. It still calls an address that the mail service has closed.', today: 'A customer orders, and no email comes.' },
    blind: { ...DOWN, live: ANSWERS, proof: 'A test order got its email after 8 seconds', mine: 'I ordered, and the email came', unseen: 'Whether the emails reach your customers. Order something yourself and look, or let your app report it.' } },
  { id: 'report', called: 'The error report', part: 'report', title: 'When something fails, nobody hears of it',
    seen: 'Your app writes its errors into a log at Railway. We may only look at Railway, and it does not show us that log.',
    words: 'Let my app report its errors, so that I hear when something fails.',
    doneWhen: ['An error made on purpose arrives within a minute', 'Names and addresses are blanked out before they leave your app'],
    leaves: 'Prices, payments and your customers’ data',
    guess: [6, 10], uses: 7.4, minutes: 72, checks: [212, 4],
    files: [['report/errors.py', 52, 0], ['report/blank.py', 31, 0], ['settings.py', 4, 0], ['tests/test_report.py', 47, 0]],
    proved: ['It arrived after 40 seconds', '20 of 20 made-up names were blanked out'],
    today: 'Errors stand in a log that you have to open yourself.', after: 'You hear of an error within the hour, in words. Your customers notice nothing.',
    changes: ['Your app sends its errors to Harness, in words, and how many orders and emails went through', 'Names and addresses are blanked out first', 'If Harness cannot be reached, your app goes on without waiting'],
    risk: 'Low', why: 'One small part is added. Orders go through whatever happens.',
    worst: 'An error is not reported.', fault: 'Pages opened a second later, as the app waited for its own reports.', mended: 'No page waits for a report any more.',
    returns: 'Errors stand only in Railway’s log again, and you do not hear of them.', stays: 'What it reported until then stays here.', bill: 'Your bill at Railway stays as it is.',
    live: [...ANSWERS, 'An error made on purpose arrived after 40 seconds'],
    proof: 'An error made on purpose arrived after 40 seconds', left: 'What failed before today stays unknown.' },
  { id: 'backup', called: 'The backup', part: 'data', title: 'There is no backup of the orders',
    seen: 'Nothing in the code makes a copy. One lost disk would lose every order.',
    words: 'Back up the orders every night, and prove that a backup can be restored.',
    doneWhen: ['A copy is made every night at 03:00', 'One copy is restored, with the same number of orders'],
    leaves: 'The shop, prices and payments',
    guess: [9, 14], uses: 11.4, minutes: 96, checks: [217, 9],
    files: [['backup/nightly.py', 62, 0], ['backup/restore.py', 48, 0], ['tests/test_backup.py', 71, 0]],
    proved: ['Started by hand on made-up orders: the copy was made', '500 of 500 made-up orders came back. It has no way to your real ones'],
    today: 'One lost disk would lose every order.', after: 'Every night a copy is made. Your customers notice nothing.',
    changes: ['All orders are copied every night at 03:00, and once as soon as this is live', 'Copies are kept for 30 days in your own cloud account', 'The first copy is restored as a test, and then one a week'],
    risk: 'Low', why: 'No order changes. The copies stay in your own cloud account.',
    worst: 'A night has no copy, and you hear of it.', fault: 'The first copy was not complete.', mended: 'A copy is made again until its count is right, and only then kept.',
    returns: 'No copy is made at night any more.', stays: 'Copies already made stay.', bill: 'The copies need space at Railway: under $1 a month.',
    live: [...ANSWERS, 'No new errors', 'The first copy is made'],
    proof: 'First copy restored: 2,318 of 2,318 orders', left: 'Orders lost before today cannot be brought back. The first nightly copy comes at 03:00.',
    blind: { ...DOWN, live: ANSWERS, worst: 'A night has no copy, and nobody notices.', proof: '500 of 500 made-up orders came back', mine: 'I looked, and the copy is there', unseen: 'Whether the copy is made each night. Look at Railway tomorrow, or let your app report it.' } },
  { id: 'speed', called: 'The faster page', part: 'shop', title: 'The order page is slow on a phone',
    seen: 'It loads 38 photos at full size, 64 MB, before it shows the menu.',
    words: 'Make the order page open in under 3 seconds on a phone.',
    doneWhen: ['The menu shows within 3 seconds on a slow phone', 'Every photo still looks sharp'],
    leaves: 'Your photos, prices and payments',
    guess: [7, 12], uses: 8.9, minutes: 84, checks: [213, 5],
    files: [['shop/photos.py', 40, 6], ['shop/menu.html', 22, 31], ['shop/menu.css', 9, 4], ['shop/menu.js', 18, 2], ['settings.py', 2, 0], ['tests/test_menu.py', 36, 0]],
    proved: ['It shows after 2.6 seconds, before 9.1', 'All 38 compared with yours, at four phone sizes'],
    today: 'On a phone the menu takes 9 seconds.', after: 'The menu is there in under 3 seconds, and the photos follow.',
    changes: ['The menu shows first, the photos follow', 'A phone gets photos in the size it needs', 'Your own photos stay as they are'],
    risk: 'Medium', why: 'Every customer sees this page. It was checked on four phone sizes.',
    worst: 'A photo is missing or looks wrong. Orders still go through.', fault: 'Two photos did not show.', mended: 'A photo that cannot be made smaller is shown as it is.',
    returns: 'The page takes 9 seconds on a phone again.', stays: 'Your own photos were never changed.', bill: 'Your bill at Railway stays as it is.',
    live: [...ANSWERS, 'No new errors', 'The page opens in 2.4 seconds'],
    proof: 'Opens in 2.4 seconds, before 9.1', left: 'The page for past orders is still slow. That would be another goal.',
    blind: { ...DOWN, live: [...ANSWERS, 'The page opens in 2.4 seconds'] } },          // that is seen from outside, as any visitor sees it
  // a wish, not a finding: the scan never shows it
  { id: 'pickup', called: 'The pick-up time', part: 'order', also: 'data', own: true, title: 'Customers cannot choose when to pick up',
    seen: 'An order has no time today. People come when they like.',
    words: 'Let customers choose when they pick up their order.',
    doneWhen: ['A customer can choose a half hour between 08:00 and 18:00', 'You see the time beside each order'],
    leaves: 'Prices, payments and the emails',
    guess: [12, 18], uses: 14.9, minutes: 142, checks: [221, 11],
    files: [['order/form.html', 27, 3], ['order/times.py', 39, 0], ['order/save.py', 12, 4], ['order/list.html', 8, 1], ['order/order.css', 11, 0], ['data/add_time.py', 14, 0], ['tests/test_times.py', 83, 0]],
    proved: ['Ordered once for each of the 20 half hours', 'The time stood beside all 20 test orders'],
    today: 'An order has no time. People come when they like.', after: 'Customers choose a half hour, and you see it beside the order.',
    changes: ['The order page asks for a pick-up time', 'Your database gets one new field, the pick-up time. Your app adds it; the harness still cannot open the database', 'Orders from before stay as they are'],
    risk: 'Medium', why: 'Every customer sees the new question. Orders without a time still go through.',
    worst: 'Somebody cannot finish an order.', fault: 'One order could not be finished.', mended: 'An order goes through also when no time was chosen.',
    returns: 'Customers can no longer choose a time.', stays: 'The new field and the times in it stay.', bill: 'Your bill at Railway stays as it is.',
    live: [...ANSWERS, 'No new errors', '2 orders so far, both with a time'],
    proof: '9 orders since, 8 with a pick-up time', left: 'It does not limit how many people choose the same half hour. That would be another goal.',
    blind: { ...DOWN, live: ANSWERS, proof: 'Ordered once for each of the 20 half hours', mine: 'I see the times beside the orders', unseen: 'Whether your customers choose a time. You see it beside each order, or let your app report it.' } },
];
/* a Viewer at Railway sees no errors: only an app that reports them itself is heard */
const reports = state => !!state.done && state.done.includes('report');          // a goal put aside carries only its own fields
const sees = state => state.saw != null ? state.saw : reports(state);
/* a goal as it can be told now: what is known to be broken, and what cannot be seen yet */
const as = (state, g) => ({ ...g, ...(state.failing ? g.known : null), ...(sees(state) ? null : g.blind), bad: g.id === 'mail' && !!state.failing });

/* What a customer's words are about. The example knows its four goals by a few words; a real one reads the sentence.
   One goal: it is understood. None or several: it asks one question before it guesses. */
const ABOUT = {
  mail: /\b(e-?)?mails?\b/i,
  report: /\b(errors?|fail(s|ed|ing|ures?)?|alerts?)\b/i,
  backup: /\bback(ed|ing)?[- ]?ups?\b|\b(lost|lose|restore)\b/i,
  speed: /\b(slow(er|ly)?|fast(er)?|quick(er|ly)?|speed|seconds?|loads?|loading)\b/i,
  pickup: /\bpick(ed|s|ing)?[- ]?(it |them )?up\b|\bcollect(s|ing)?\b/i,
};
/* the same goals as answers to that question */
const WISH = { mail: 'Every order gets its email', report: 'I hear when something fails', backup: 'No order can get lost', speed: 'The order page opens faster', pickup: 'Customers choose when they pick up' };

/* ---------- signing in and connecting ---------- */

const MAIL = 'hello@crumb.example', REPO = 'crumb-orders';
const REPOS = [REPO, 'crumb-website', 'recipes', 'old-shop'];

/* The pages of GitHub and Railway, which are not ours: what they say, and what it means here.
   GitHub's words are from its documentation (24 Dec 2026); the pages themselves are seen first with a real app (INT-1). */
const asksWrite = (title, use, yes) => ({ at: 'GitHub', title, pick: ['Choose “Only select repositories”', `Pick ${REPO}`, 'Tap “Install”'], says: [
  ['Read and write access to code', `For GitHub this is any change in ${REPO}, for as long as the right lasts. ${use}`]],
  yes, or: [['asked', 'you are not the owner, so GitHub asks them']] });
const AWAY = {
  'github-in': { at: 'GitHub', title: 'GitHub asks if it is you', says: [
    ['Verify your GitHub identity', 'It gets your name and email address, so that you can come back.'],
    ['Know which resources you can access', 'It learns which repositories you could connect. It cannot open one yet.'],
    ['Act on your behalf', 'GitHub writes this for every app of this kind. It can never do more than what you allow at the next step.']],
    yes: 'you allow it' },
  // who came by an email link has not been at GitHub yet, and GitHub has to say what this person may open there
  'github-who': { at: 'GitHub', title: 'First GitHub asks who you are', says: [
    ['Verify your GitHub identity', 'It learns your name there, so that you can only connect what is open to you.'],
    ['Act on your behalf', 'GitHub writes this for every app of this kind. It can never do more than what you allow at the next step.']],
    yes: 'you allow it' },
  'github-code': { at: 'GitHub', title: 'GitHub asks which repositories', pick: ['Choose “Only select repositories”', `Pick ${REPO}`, 'Tap “Install”'], says: [
    ['Read access to code', 'It can open the files and their history. It cannot change them.']],
    yes: `you pick ${REPO}`, or: [['all', 'you let it into all your repositories'], ['asked', 'you are not the owner, so GitHub asks them']] },
  railway: { at: 'Railway', title: 'Railway asks which project', pick: [`Pick the project ${REPO}, and no other`, 'Allow it'], says: [
    ['Viewer', 'It can see whether this project runs. Railway shows a Viewer no log, no settings and no passwords, and lets it change nothing.']],
    yes: `you pick ${REPO}` },
  'github-live': asksWrite('GitHub asks if it may write', 'We use it for the change you approved and nothing else, and take it off 30 minutes after that is live.', 'you allow it'),
  'github-undo': asksWrite('GitHub asks if it may write, to undo it', 'We use it to put the old version back and nothing else, and take it off within 30 minutes.', 'you allow it'),
};

/* said once, at the top of the screen one comes back to */
const TOLD = {
  'no-in': 'GitHub did not sign you in. Nothing was shared.',
  'no-code': 'You came back without choosing a repository. It can read nothing new. Was yours not on the list? Then it may be in somebody else’s account.',
  'no-cloud': 'Railway was not connected. Everything else is as it was.',
  bad: 'This is not a whole email address. It looks like name@shop.com.',
  other: `In this example the app is in ${REPO}. Choose that one.`,
  out: 'You are signed out. What you connected stays connected until you disconnect it.',
  gone: 'Your account is deleted, and with it every connection and everything it had read. Your app is as it was.',
  old: 'That link was more than 15 minutes old. We sent a new one.',
  again: 'Sent again. Only the newest link works.',
  owner: 'GitHub has answered: the owner said yes. One tap from you, and it is connected.',
  finish: `Connected. It can read ${REPO} now.`,
  'owner-no': 'GitHub has answered: the owner said no. It can read nothing.',
  'bad-place': 'This is not the address of a repository. It looks like github.com/name/repository.',
  'no-place': 'GitHub knows no such account. Look at the name after github.com/ once more.',
  'no-key': 'Paste the key first.',
  'odd-key': 'This is no key from Anthropic. Theirs begin with sk-ant-. It was not kept.',
  unknown: 'Anthropic does not know this key. It was not kept. Make a new one there, and copy the whole of it.',
  unpaid: 'Anthropic knows the key, but the account there has no money yet. It was not kept. Add some there, then paste the key again.',
  wide: 'This key may also manage your whole account at Anthropic. That is more than we want, so it was not kept. Make one for a workspace.',
  key: 'The key works. It is kept locked away, and no agent ever sees it.',
  'key-new': 'The new key works, and is used from now on.',
  'off-key': 'Our copy of the key is deleted. No goal can go on until there is a new one.',
  'cloud-on': 'Railway is connected. It can see whether your app runs.',
  'no-lines': 'Paste a line or two first.',
  heard: 'That helps: your app could not send an email. Names in the lines were blanked out before it read them.',
  unheard: 'It could not tell from these lines what is wrong. Nothing was kept of them.',
  known: 'Good. It works on from where it stopped.',
  handed: 'Handed over. The change and its files are kept under “What it did”.',
  confirmed: 'Good, then it works. You saw it yourself, and that counts.',
  opens: 'Example: here platform.claude.com opens, in a page of its own.',
  'off-code': 'GitHub is disconnected. It can no longer read your code, and what it had read is deleted.',
  'off-code-new': 'GitHub is disconnected. It had read nothing.',
  'off-cloud-new': 'Railway is disconnected. Railway still lists Harness: take it off there under “Account settings”, “Authorized apps”.',
  'off-cloud': 'Railway is disconnected. It can no longer see whether your app runs, and what it had read is deleted.',
  empty: 'Write what it should do first. One sentence is enough.',
  kept: 'Kept for later. Nothing has started and nothing is used.',
  next: 'Kept as the next one. It does one goal at a time; you start this one when you are ready.',
  dropped: 'Taken off your list.',
  'asked-write': `GitHub has asked the owner of ${REPO}. We email you when they answer. Then you put it live here.`,
  'no-undo': 'GitHub gave no right to write. Nothing was undone, and the change is still live.',
  'no-words': 'Write what should be different. One sentence is enough.',
  you: 'This is your own address. You are here already.',
  'gone-only': 'Your account is deleted. The app and its connections stay with its other owner.',
};
/* the same, with a name or a number in it */
const SAYS = {
  'no-write': s => s.asked ? `GitHub gave no right to write yet. Nothing went live, and the change still waits for ${askedOf(s)}.` : 'GitHub gave no right to write. Nothing went live, and the change still waits for you.',
  runs: s => `Noted: your app runs at ${runsAt(s)}. We count who asks for it. Until it can be connected, it can read your code and work on a copy, but put nothing live.`,
  'no-live': s => `Your app runs at ${runsAt(s)}, which cannot be connected yet. So nothing can go live from here. The change is kept.`,
  'invited-host': s => `We sent ${s.host} a link. It works once, for 7 days, and only for this address.`,
  'host-here': s => `${s.host} is here now.`,
  'host-own': s => `${s.host} owns this app too now, and can connect it.`,
  'let-in': s => `${s.host} let it in. It can read ${REPO} now.`,
  'host-write': s => `The code is in the account of ${s.host}, so only they can say yes at GitHub. We sent them an email. Nothing is live, and the change waits.`,
  'host-again': s => `We sent ${s.host} another email. Nothing is live, and the change waits.`,
  'undo-again': s => `We sent ${s.host} another email. The change is still live.`,
  'host-undo': s => `The code is in the account of ${s.host}, so only they can say yes at GitHub. We sent them an email. The change is still live.`,
  tried: s => ({ code: `GitHub answers. It can read ${REPO}.`, cloud: 'Railway answers. Your app runs.', key: 'Anthropic answers. The key works.' })[s.tried],
  'still-no': s => s.tried === 'key' ? s.key === 'full' ? 'Anthropic answers: your own limit there is still reached.' : 'Anthropic still does not take the key.' : 'Railway still does not let it in.',
  here: s => `${s.guest.mail.trim().toLowerCase()} is here already, or was invited. Open their name to change what they may do.`,
  invited: s => `We sent ${s.who} a link. It works once, for 7 days, and only for this address.`,
  'sent-again': s => `Sent again to ${s.who}. Only the newest link works.`,
  came: s => `${s.who} is here now, and ${roleOf(personOf(s).role).says}.`,
  role: s => `Saved. ${s.who} ${roleOf(personOf(s).role).says} from now on.`,
  removed: s => `${s.who} can no longer open anything here.`,
  'taken-back': s => `The invitation is taken back. The link we sent to ${s.who} no longer works.`,
  suggested: s => `${s.kept.at(-1).asker} suggests a goal. ${s.cut ? 'You can start it once it can read your code again.' : 'It waits on this page until you start it.'}`,
  more: s => `Your limit for this goal is ${tokens(s.limit)}${s.was ? ' now' : ' again'}.`,
  less: s => `Your limit for this goal is now ${tokens(s.limit)}, as ${tokens(left(s))} are left this month.`,
  month: s => `Saved. From now on it may use ${tokens(s.month)} tokens a month, ${dollars(s.month)}.`,
};
const toldOf = state => SAYS[state.told] ? SAYS[state.told](state) : state.told === 'proved' ? provedSays(goalOf({ ...state, ...state.log.at(-1) }))
  : state.told === 'asked-undo' ? `GitHub has asked the owner of ${REPO}, and we email you when they answer. The one to take back is ${sinceOf(state)}. If it cannot wait, you can go back by hand at Railway: see below.`
  : state.told === 'stuck' ? `Nothing was undone: ${newer(state) && !state.tested ? newerOf(state) + ', needs this one. Undo that one first' : 'the old version did not start. The change is still live, and your app runs as before. Try it once more'}, or give it a goal that takes this one out.`
  : state.told === 'left' ? `The change is deleted, and your app stays as it is. The ${tokens(state.log.at(-1).used)} tokens stay used.`
  : state.told === 'deleted' ? `Deleted. The ${tokens(state.gone)} tokens stay used.` : TOLD[state.told];

/* a change that could be watched only from outside has not shown itself with real customers yet */
const provedSays = g => g.unseen ? `Live, and your app answers. On its own copy: ${g.proof[0].toLowerCase()}${g.proof.slice(1)}.` : `Done, and it works. ${g.proof}.`;

const mailOk = mail => /^[^\s@]+@[^\s@]+\.[^\s@.]{2,}$/.test(mail);
const ready = state => (state.code === 'one' || state.code === 'all') && !!state.repo;

/* What it may do, and when: now, once connected, later at the customer's word, never. Everything the screen says about a right is here. */
function rights(state) {
  const repo = state.repo || 'one repository', wide = state.code === 'all';
  return [
    { id: 'code', when: ready(state) ? 'now' : 'connect', by: 'GitHub', name: `Read the code of ${repo}`,
      can: 'Open every file of this one repository, and what it looked like before.', cannot: 'Change a file.',
      know: 'A password that is written in the code can be read too. It tells you, so that you can change it.',
      called: 'GitHub calls it “Contents: read-only”.', ends: 'When you disconnect GitHub, here or in GitHub’s settings.' },
    ...(wide ? [{ id: 'others', when: 'now', by: 'GitHub', name: state.repo ? `Open your other ${REPOS.length - 1} repositories` : `Open all ${REPOS.length} of your repositories`,
      can: 'GitHub would let it in, because you chose all of them. It opens only the one you say is your app.', cannot: 'Change a file in them.',
      called: 'GitHub calls it “All repositories”.', ends: 'When you choose “Only select repositories” at GitHub.' }] : []),
    ...(nowhere(state) ? [{ id: 'runs', when: 'away', name: 'See whether your app runs', why: 'So far we can do this at Railway only. We count who asks for another place.' }] : [{ id: 'runs', when: state.cloud ? 'now' : 'connect', by: 'Railway', name: 'See whether your app runs',
      can: 'See which version is live, and whether it started.', cannot: 'Read errors or the log, see settings and passwords, restart the app or change it.',
      know: 'Seeing errors would need the role “Member”. That one also sees every password, so we do not ask for it.',
      called: 'Railway calls it “Viewer”, for one project.', ends: 'When you disconnect Railway. In Railway’s own list you then take Harness off yourself.' }]),
    { id: 'model', when: hasKey(state) ? 'now' : 'connect', by: 'Anthropic', name: 'Think with your key, up to your limits',
      can: 'Send the code it works on to the model, and use tokens that you pay for at Anthropic.', cannot: 'Open your account there, or raise the limit you set there.',
      know: 'The key is kept locked away. No agent sees it, and no page shows it again.',
      called: 'Anthropic calls it an API key.', ends: 'When you take the key away here, or delete it there.' },
    { id: 'copy', when: ['working', 'limit', 'approve'].includes(state.stands) ? 'now' : 'later', by: 'when you start a goal', name: 'Change a copy of its own',
      can: 'Try a change and test it on a copy that no customer sees.', cannot: 'Touch your repository or the live app.',
      called: 'Nothing new at GitHub or Railway: the copy is with us.', ends: 'When the goal is done, or you stop it.' },
    ...(nowhere(state) ? [{ id: 'live', when: 'away', name: 'Put a change live', why: 'Whoever looks after your app does that. You get the change with its files, tested on a copy.' }] : [{ id: 'live', when: state.stands === 'watching' ? 'now' : 'later', by: 'each time you approve', name: 'Put one change live',
      can: 'Save the change you approved in your repository. Railway then puts it live.', cannot: 'Put anything else live.',
      called: 'GitHub calls it “Contents: read and write”, and asks you on its own page each time.', ends: '30 minutes after the change went live: we take this right off at GitHub ourselves. To undo it later is a new yes.' }]),
    { id: 'reports', when: reports(state) ? 'now' : 'later', by: 'a change you approve first', name: 'Hear from your app what fails',
      can: 'Get errors in words, and how many orders and emails went through.', cannot: 'See who ordered what: names and addresses are blanked out in your app.',
      called: 'It is a small part in your own code, no right at GitHub or Railway.', ends: 'When you undo that change.' },
    ...(wide ? [] : [{ id: 'others', when: 'never', name: 'Open your other repositories', why: 'GitHub opens only the one you pick.' }]),
    { id: 'secrets', when: 'never', name: 'See the settings and passwords kept at Railway', why: 'Railway shows them to no Viewer. If a fix needs one, you type it in there yourself. A password written in your code is different: it can read that, and tells you.' },
    { id: 'data', when: 'never', name: 'Open the database with customers and orders', why: 'It gets no way in. If your app reports to it one day, that is errors and counts, not names.' },
  ];
}

const start = () => ({ by: null, mail: null, code: null, repo: null, cloud: null, scanned: false, told: null, back: null,
  goal: 'mail', words: null, wrote: null, more: [], leave: [], limit: 20, from: 0, sent: 0, said: [], note: '', about: [], held: false, stopped: false, fell: null, halt: null, paid: 0, recheck: false, stands: null,
  end: null, done: [], under: null, kept: [], taken: null, log: [], look: null, typed: '', gone: null, tested: false,
  asker: null, people: [], who: null, guest: { mail: '', role: 'look' }, wish: null, month: MONTH, lost: null, cut: false, acts: [], turn: 0, was: null,
  key: null, hub: false, place: null, host: null, codeBy: null, runs: null, failing: false, pasted: '', tried: null, since: {}, todo: {}, pending: null, confirmed: [] });

/* the step of the path that a screen belongs to */
const stepOf = id => { const of = subs[id] ? subs[id].of : id; return of === 'home' ? HOME : find(of); };
const find = id => steps.find(s => s.id === id) || null;
const goalOf = state => as(state, goals.find(g => g.id === state.goal));
/* the goals that can be chosen: not done, not waiting, not under way */
const choices = state => goals.filter(g => !state.done.includes(g.id) && !state.kept.some(k => k.goal === g.id)
  && !(state.under && state.under.goal === g.id) && !(state.stands && state.goal === g.id)).map(g => as(state, g));
/* what the scan found of them */
const found = state => choices(state).filter(g => !g.own);
const wordsOf = state => state.words || goalOf(state).words;

/* millions of tokens: what the whole work takes; at the limit it is the limit itself */
const needs = state => +(goalOf(state).uses + AGAIN.tokens * state.sent).toFixed(1);
const over = state => needs(state) > state.limit;
/* what a new run begins with */
const FRESH = { from: 0, sent: 0, said: [], note: '', about: [], asked: null };

/* The stretch of work that is under way: from what was used to where it is done or stopped, how far it is when it is shown,
   and how long it takes. What was used never gets less. */
function leg(state) {
  if (state.recheck) { const n = needs(state); return { from: n, to: n, now: n, minutes: 10, kind: 'again' }; }          // checks alone use no tokens
  const goal = goalOf(state), to = Math.min(needs(state), state.limit), rate = state.sent ? AGAIN.minutes / AGAIN.tokens : goal.minutes / goal.uses;
  return { from: state.from, to, now: +(state.from + (to - state.from) * .6).toFixed(1), minutes: Math.max(1, Math.round((to - state.from) * rate)),
    kind: !state.from ? 'first' : state.sent && state.from === needs({ ...state, sent: state.sent - 1 }) ? 'sent' : 'limit' };
}
const checked = state => goalOf(state).checks.map(n => n + state.sent);           // each sending back adds a check of its own
const used = (state, step) => state.used != null ? state.used : state.halt != null && (state.end === 'stopped' || step === 'limit') ? state.halt : step === 'limit' || state.end === 'stopped' ? Math.min(state.limit, needs(state)) : needs(state);          // a line of the log knows it

function minutesOf(step, state) {
  if (step.id === 'working') return goalOf(state).minutes + AGAIN.minutes * state.sent;
  if (step.id === 'watching' && state.end === 'broke') return BROKE;
  return step.id === 'approve' ? step.minutes * (1 + state.sent) : step.minutes;
}
const time = n => `${String(Math.floor(n / 60) % 24).padStart(2, '0')}:${String(n % 60).padStart(2, '0')}`;

/* when each step begins and how long it takes */
function clock(state) {
  let at = BEGINS;
  return steps.map(step => {
    const row = { id: step.id, at: time(at), minutes: minutesOf(step, state) };
    at += row.minutes;
    return row;
  });
}
const at = (state, id) => clock(state).find(r => r.id === id).at;

function sums(state) {
  const all = who => clock(state).filter(r => find(r.id).who === who).reduce((sum, r) => sum + r.minutes, 0);
  return { you: all('you'), alone: all('harness'), decisions: steps.filter(s => s.decides).length, screens: steps.filter(s => s.who === 'you').length };
}

/* the path tells of the first change; at home that one is over, and its times stay */
const first = (step, state) => step === 'home' && state.log.length ? { ...state, ...state.log[0] } : state;

const lasts = n => [n >= 60 && `${Math.floor(n / 60)} h`, n % 60 && `${n % 60} min`].filter(Boolean).join(' ');
const tokens = n => n ? `${+n.toFixed(1)}M` : '0';
const dollars = n => Math.round(n * RATE) < 1 ? 'under $1' : `about $${Math.round(n * RATE)}`;
const limitSays = state => !fits(state) ? `Nothing can start: you have ${tokens(left(state))} left this month. You can ${state.under ? 'put this goal next, and start it when your month has room' : 'keep this goal for later'}.` : (goalOf(state).guess[1] > state.limit
  ? `That is less than it may need: it will probably stop at ${tokens(state.limit)} and ask you.`
  : `At ${tokens(state.limit)} it stops and asks you.`) + ' What is done by then is kept.' + (LIMITS.at(-1) > left(state) ? ` You have ${tokens(left(state))} left this month.` : '');

/* ---------- the question, sending back, and undoing ---------- */

/* what the change does, line by line: what came of each sending back first */
const changed = state => [...state.said.map(w => w.it ? `Put right after it broke: ${w.text}` : `Changed after your words: “${w.text}”`), ...goalOf(state).changes];
/* it goes back to work, from what was used; the limit is asked about when it is reached */
function again(state, word) {
  const n = needs(state), log = state.end && n > state.paid ? { log: [...state.log, entry(state, state.end, n)], paid: n } : {};          // that it was undone, or broke, is said there also when it goes on at once
  return ['working', { ...state, ...log, from: n, sent: state.sent + 1, said: [...state.said, word], end: null, asked: null, ...(word.it ? {} : { note: '', about: [] }) }];          // words not sent yet are kept
}
function backSays(state) {
  const more = needs({ ...state, sent: state.sent + 1 });
  return `That uses about ${tokens(AGAIN.tokens)} more, ${dollars(AGAIN.tokens)}: ${tokens(needs(state))} so far, ` + (more > state.limit ? `and your limit is ${tokens(state.limit)}. It stops at ${tokens(state.limit)} and asks you.` : `about ${tokens(more)} of your ${tokens(state.limit)} then.`);
}
/* undoing a past change: something newer that is live stands on it, also while it is watched; and work under way was tried on it */
const named = run => wordsOf(run).replace(/\.$/, '');          // inside a sentence
const newerLive = state => state.log.findLast((e, i) => i > state.look && e.end === 'live');
const newer = state => state.look != null && (state.stands === 'watching' || !!newerLive(state));
const newerOf = state => state.stands === 'watching' ? `“${named(state)}”, live and still watched` : `“${named(newerLive(state))}”, live since ${newerLive(state).day}`;
/* nothing else is live beside a change that was taken back */
const asBefore = state => !state.done.length && !(state.look != null && state.stands === 'watching');
/* what came of a goal after the receipt that is open: at work again, or live again */
function sequel(state) {
  if (state.look == null) return null;
  const { goal } = state.log[state.look], at = state.log.findLastIndex((e, i) => i > state.look && e.goal === goal && e.end === 'live');
  if (at > 0) return { live: true, at, since: state.log[at].day, stands: null };
  return state.stands && state.goal === goal ? { live: state.stands === 'watching', at: null, since: null, stands: state.stands } : null;
}
const sinceOf = state => `“${named(shown(state))}”, live since ${state.look == null ? at(state, 'watching') : shown(state).day}`;
function undoSays(state) {
  const others = [newer(state) ? 'Newer changes are live. It first tests your app without this one: if they need it, nothing is undone and it tells you.' : state.done.some(g => g !== shown(state).goal) && 'Everything else it did stays live.',
    { working: 'It is working on another goal. That one goes on, and is checked on the old version before you see it.', limit: 'Your other goal waits at its limit. It is checked on the old version before you see it.',
      approve: 'After the undo, the change that waits for you is checked again, for about 10 minutes. Then it asks you again.' }[state.stands]].filter(Boolean).join(' ');
  return { others: others || null, watches: state.cloud !== false };
}

/* An undo by hand at Railway, when the yes at GitHub cannot wait. Railway keeps old versions for some days only, and goes back in one piece:
   what went live later goes with it. null: the app is not at Railway */
const KEPT_DAYS = 5;
function byHand(state) {
  if (state.runs) return null;
  const days = state.look == null ? 0 : state.log.length - 1 - state.look;          // each line of the log has a day of its own in the example
  return { can: days <= KEPT_DAYS, newer: newer(state) };
}

/* ---------- one goal after the other, and the month ---------- */

/* what belongs to one goal; the rest of the state belongs to the customer */
const RUN = ['goal', 'asker', 'words', 'wrote', 'more', 'leave', 'limit', 'from', 'sent', 'said', 'note', 'about', 'held', 'stopped', 'halt', 'fell', 'paid', 'recheck', 'was', 'stands', 'asked'];
const packed = state => Object.fromEntries(RUN.map(k => [k, state[k]]));

/* millions used by a goal that stopped: at its limit, or before it by the customer's hand */
const costOf = run => run.halt != null ? run.halt : run.limit;
/* millions used by a goal that stands there */
const spent = (run, stands) => !stands ? 0 : (stands === 'working' ? leg(run).now : used(run, stands)) - run.paid;
const monthUsed = state => +([...state.log.map(e => e.used - e.paid), ...state.kept.filter(k => k.stopped).map(k => costOf(k) - k.paid)].reduce((a, b) => a + b, 0)
  + (state.under ? spent(state.under, state.under.stands) : 0) + spent(state, state.stands)).toFixed(1);
const left = state => Math.max(0, +(state.month - monthUsed(state)).toFixed(1));
/* what a goal under way may still take, up to its own limit */
const rest = run => run.halt != null ? 0 : ['working', 'limit', 'approve'].includes(run.stands) ? Math.max(0, run.limit - run.paid - spent(run, run.stands)) : 0;
/* the month cannot go below this: what is used, and what was already allowed */
const floor = state => +(monthUsed(state) + rest(state) + (state.under ? rest(state.under) : 0)).toFixed(1);
const months = state => MONTHS.map(n => [n, n >= floor(state)]);
/* where it went, goal by goal, the most first; it adds up to what the month says */
function where(state) {
  const sum = {}, count = (run, n) => { if (n > 0) sum[run.goal] = { goal: run.goal, words: wordsOf(run), n: +((sum[run.goal] ? sum[run.goal].n : 0) + n).toFixed(1) }; };
  for (const e of state.log) count(e, e.used - e.paid);
  for (const k of state.kept) if (k.stopped) count(k, costOf(k) - k.paid);
  for (const run of [state.under, state]) if (run) count(run, spent(run, run.stands));
  return Object.values(sum).sort((a, b) => b.n - a.n);
}
/* what the chosen limit for a month means */
function usageSays(state) {
  const n = state.wish || state.month, least = months(state).filter(([, ok]) => !ok).at(-1), cost = m => Math.round(m * RATE), diff = Math.abs(cost(n) - cost(state.month));
  return `${diff ? `${dollars(n).replace('about', 'About')} a month at the very most, $${diff} ${n > state.month ? 'more' : 'less'} than now. ` : ''}It counts from 0 again on the 1st.`
    + (least ? ` ${tokens(least[0])} is not possible now: ${rest(state) + (state.under ? rest(state.under) : 0) ? `with what the goal at work may still take, it comes to ${tokens(floor(state))}` : `${tokens(monthUsed(state))} are used already`}.` : '');
}

/* the limits, and whether the month still has room for each */
const limits = state => LIMITS.map(n => [n, n <= left(state)]);
const firstLimit = state => {
  const can = LIMITS.filter(n => n <= left(state));
  return can.find(n => n >= goalOf(state).guess[1]) || can.at(-1) || LIMITS[0];
};
const fits = state => state.limit <= left(state);
/* the month changed: a goal's limit that no longer fits goes down with it, where the month has room for one at all, and comes back with the room */
function fitted(state) {
  const wanted = state.was || state.limit, limit = LIMITS.filter(n => n <= Math.min(wanted, left(state))).at(-1);
  return !limit || limit === state.limit ? state : { ...state, limit, was: limit === wanted ? null : wanted, told: limit < state.limit ? 'less' : 'more' };
}
/* at the limit: how far it can go up */
const raised = state => Math.max(state.limit, Math.min(state.limit + 10, Math.floor(left(state) + state.paid)));

/* a goal from its beginning */
function begin(state, goal, more) {
  const next = { ...state, goal, asker: null, was: null, words: null, wrote: null, more: [], leave: [], ...FRESH, held: false, stopped: false, fell: null, halt: null, paid: 0, recheck: false, stands: null, end: null, ...more };
  return { ...next, limit: firstLimit(next) };
}
const clear = state => { const [first] = [...found(state), ...choices(state)]; return begin(state, first ? first.id : state.goal); };
/* what was chosen must be something that can be */
const chosen = state => choices(state).some(g => g.id === state.goal) || !choices(state).length ? state : clear(state);

/* another goal is written: the one under way is put under it, and comes back after */
const aside = state => state.stands ? clear({ ...state, under: packed(state), stands: null }) : state;
const restored = state => state.under ? { ...state, ...state.under, under: null, end: null } : clear({ ...state, stands: null });
/* more than looked at */
const touched = s => !!(s.words || s.wrote || s.more.length || s.leave.length || s.held || s.limit !== firstLimit(s));
const keep = (state, told = 'kept') => ({ ...restored({ ...state, kept: [...state.kept, { ...packed(state), held: true, stands: null }] }), told });
const away = state => touched(state) ? keep(state) : restored(state);

/* a goal that ended goes to what was done; one that stopped at its limit waits, with what it did */
function ended(state) {
  if (state.end === 'stopped') return restored({ ...state, kept: [...state.kept, { ...packed(state), stopped: true, stands: null }] });
  if (['undone', 'broke'].includes(state.end)) return restored(fallen(state, state.end));
  return restored({ ...state, done: ['live', 'handed'].includes(state.end) ? [...state.done, state.goal] : state.done, failing: state.failing || (state.end === 'live' && state.goal === 'report'), log: [...state.log, entry(state, state.end, used(state))] });
}
/* undone, or put back by itself: the log says so once, and the work waits at home with what was paid for it */
function fallen(state, fell) {
  const n = needs(state);
  return { ...state, kept: [...state.kept, { ...packed(state), fell, paid: n, stands: null }], log: n > state.paid ? [...state.log, entry(state, fell, n)] : state.log };
}
/* taken up again: never past what the month has left */
const resumed = (state, run) => ({ ...state, ...run, fell: null, limit: Math.min(run.limit, +(left(state) + run.paid).toFixed(1)) });
/* stopped work goes on from what it used: by hand at once, where the month has room for all that was agreed to. Else it asks, and the limit stays as they set it */
function onward(state) {
  if (state.halt >= state.limit) return ['limit', { ...state, halt: null }];          // stopped so often that nothing of its limit is left
  const by = state.halt != null, whole = by && roomFor(state) === state.limit;
  return whole ? ['working', { ...state, fell: null, from: state.halt, halt: null }] : ['limit', state];
}
/* how far a goal stopped by hand may go this month: to its limit, or as far as the month has room */
const roomFor = state => Math.max(state.halt, Math.min(state.limit, +(left(state) + state.paid).toFixed(1)));
/* the question then: it did not stop at a limit, so it never says that */
function shortSays(state) {
  const room = roomFor(state), more = +(room - state.halt).toFixed(1), had = `You stopped it at ${tokens(state.halt)}. You had allowed ${tokens(state.limit)} for this goal.`;
  if (room === state.limit) return { asks: 'Your month has room for it', title: 'Let it go on?', text: had };
  if (!more) return { asks: 'Your month is used up', title: 'It cannot go on yet', text: `${had} It can go on next month, or once you raise the month’s limit.` };
  return { asks: `Your month has room for ${tokens(more)} more`, title: 'Let it go on that far?', text: `${had} This month it can go up to ${tokens(room)}. There it stops and asks you.` };
}
/* it was live, and was taken back, before the work that is shown */
const wasLive = state => state.paid > 0;
const stopSays = state => `It has used ${tokens(leg(state).now)} tokens so far, ${dollars(leg(state).now)}. You pay for those either way. What it did is kept, and you can let it go on from there, today or later. Nothing goes live.`;
const entry = (state, end, n) => ({ ...packed(state), stands: null, end, used: n, saw: reports(state), day: DAYS[state.log.length % DAYS.length] });          // saw: with the eyes it had that day
/* what a receipt shows: the goal that just ended, or a past one */
const shown = state => state.look == null ? state : { ...state, ...state.log[state.look] };

const without = (list, i) => list.filter((_, n) => n !== i);
/* a goal in the customer's own words */
function write(state, text, step) {
  const words = (text || '').trim();
  if (!words) return [step, { ...state, told: 'empty' }];
  const next = aside(state), about = goals.filter(g => ABOUT[g.id].test(words));
  return about.length === 1 && choices(next).some(g => g.id === about[0].id) ? ['goal', begin(next, about[0].id, { words, typed: '' })] : ['ask', { ...next, typed: words }];
}
const lines = list => list.map(t => t.trim()).filter(Boolean).slice(0, 5);

/* hours it may take, from the guess and how fast it works */
function hours(state) {
  const { guess, uses, minutes } = goalOf(state), [low, high] = guess.map(n => n / uses * minutes / 60);
  return [Math.max(1, Math.floor(low)), Math.ceil(high)];
}

/* ---------- what home says ---------- */

const working = state => state.stands && state.goal;
/* what still needs care, in the order of the scan: the same numbers on the map and in the lists */
const open = state => goals.filter(g => !g.own && !state.done.includes(g.id) && g.id !== working(state)).map(g => as(state, g));
const COUNT = ['No', 'One', 'Two', 'Three', 'Four'];
function homeSays(state) {
  if (state.stands === 'approve') return { asks: nowhere(state) ? 'Done on a copy. We cannot put it live.' : state.asked ? `Asked. It waits for ${askedOf(state)}.` : state.sent ? state.said.at(-1).it ? 'Put right. It waits for you.' : 'Changed as you asked. It waits for you.' : 'Ready. It waits for you.', title: wordsOf(state) };
  if (state.stands === 'limit') return { asks: `It stopped at your limit, ${tokens(state.limit)}`, title: 'May it go on?' };
  if (keyTrouble(state)) return { refused: { asks: 'Anthropic no longer takes your key', title: 'Put in a new one?' }, full: { asks: 'Your own limit at Anthropic is reached', title: 'Raise it there, then go on' } }[state.key] || { asks: state.stands ? 'It stopped: there is no key for the model' : 'There is no key for the model', title: 'Put one in?' };
  if (state.cut) return { title: ready(state) ? 'GitHub is connected again. It has not read your app yet.' : state.code === 'all' ? 'GitHub is connected again. Which one is your app?' : 'It can no longer see your app.' };
  if (state.lost && !state.stands) return { asks: 'Railway no longer lets it in', title: 'Connect it again?' };
  const all = open(state), n = all.length, mail = all.some(g => g.id === 'mail'), still = !mail ? '' : state.failing ? 'Order emails still do not go out. ' : 'Order emails may still not arrive. ';
  if (state.stands === 'working') return { title: still ? still + 'It is working on another goal.' : 'It is working on your goal' };
  if (state.stands === 'watching') return { title: still ? still + 'Another change is being watched.' : 'Your change is live, and it is being watched' };
  if (mail && state.failing) return { title: 'Orders come in, but their emails do not go out.' };
  if (mail) return { title: state.cloud === false ? 'Order emails may not arrive.' : 'Your app runs, but order emails may not arrive.' };
  if (state.cloud === false && handed(state).length) return { title: `${handed(state).length > 1 ? `${COUNT[handed(state).length]} changes are` : `${handed(state)[0].called} is`} handed over. ${n ? `${COUNT[n]} more thing${n === 1 ? ' needs' : 's need'} care.` : 'Nothing else stands out.'}` };
  if (state.cloud === false) return { title: n ? `${COUNT[n]} thing${n === 1 ? '' : 's'} in the code need${n === 1 ? 's' : ''} care.` : 'Nothing in the code stands out.' };
  // "works" is said only when the app itself tells of its errors; a Viewer sees that it runs
  const well = reports(state) ? 'works' : 'runs';
  return { title: n ? `Your app ${well}. ${COUNT[n]} thing${n === 1 ? '' : 's'} could be better.` : `Your app ${well}, and nothing stands out.` };
}
/* the list of what was done, while it is empty */
function didSays(state) {
  if (state.log.length) return null;
  const at = state.stands || (state.kept.some(k => k.stopped) && (state.kept.find(k => k.stopped).halt != null ? 'halt' : 'limit'));
  return at ? `Nothing finished yet. One goal ${{ working: 'is at work', approve: state.asked && !nowhere(state) ? `waits for ${askedOf(state)}` : 'waits for you', limit: 'stopped at its limit', halt: 'was stopped by you', watching: 'is live and being watched' }[at]}.` : 'Nothing yet. It has only read your app.';
}
const monthSays = state => limits(state).some(([, ok]) => ok) || state.stands ? null : `${tokens(left(state))} left: too little to start a goal this month.`;
/* the most the month can come to with this goal, and with the one at work up to its own limit */
function ahead(state) {
  const all = floor(state) + state.limit;
  return { most: +Math.min(state.month, all).toFixed(1), both: !!state.under, past: all > state.month };
}
/* counts of the live app: only the app itself can tell them. Until then it says that it cannot see, and never a zero */
function liveSays(state) {
  if (!reports(state)) return 'It cannot see errors yet.' + handed(state).map(g => ` ${g.called}: handed over. We cannot see whether it is live.`).join('') + (state.done.some(id => unsure(state, id) && !handedOver(state, id)) ? ' A grey tick: changed, but nobody has seen yet that it works.' : '');
  if (state.stands === 'watching' && state.goal === 'mail') return 'Since it went live: 2 orders, 2 emails arrived';
  return `Last hour: 9 orders, ${state.done.includes('mail') ? '9 emails sent, no new errors' : 'and no email sent'}`;
}

/* ---------- the settings ---------- */

const today = state => DAYS[Math.max(0, state.log.length - (state.stands || !state.log.length ? 0 : 1)) % DAYS.length];
const did = (state, text) => ({ ...state, acts: [...state.acts, { text, day: today(state) }] });
const roleOf = id => ROLES.find(r => r.id === id);
const mine = state => (state.by === 'email' && state.mail) || MAIL;
/* a connection that comes back, once there are settings */
const gotCode = (state, how = '') => state.cut ? did(state, 'You connected GitHub again' + how) : state;
/* whom a yes waits for, once they were asked; and whether the undo that is open was asked for */
const askedOf = state => yesBy(state) || `the owner of ${REPO}`;
const undoAsked = state => !!state.pending && state.pending === shown(state).goal;
/* where it runs, when we cannot reach it there; and whether a change can go live at all */
const runsAt = state => state.runs === 'Somewhere else' ? 'another place' : state.runs;
const nowhere = state => !!state.runs && !state.cloud;
/* live, or handed over, and nobody has seen that it works: not the app's own report, and not the customer */
const unsure = (state, id) => !state.confirmed.includes(id) && (!!as(state, goals.find(g => g.id === id)).unseen || (state.log.findLast(e => e.goal === id) || {}).end === 'handed');
const handedOver = (state, id) => state.done.includes(id) && !state.confirmed.includes(id) && (state.log.findLast(e => e.goal === id) || {}).end === 'handed';
const handed = state => goals.filter(g => handedOver(state, g.id));
const hasKey = state => state.key === 'on';
/* its goal stands still for want of a key; checks alone use no tokens and need none */
const stuck = state => state.stands === 'working' && !hasKey(state) && !state.recheck;
/* the key is what home asks about first; not while a change waits for a yes, or is watched: those need no key */
const keyTrouble = state => !state.cut && (stuck(state) || (!state.stands && ['off', 'refused', 'full'].includes(state.key)));
const waitsForKey = state => !hasKey(state) && !state.recheck;          // the same, seen from the screen of the work itself
const joined = (state, which) => ({ ...state, since: { ...state.since, [which]: today(state) } });
const tidy = (todo, which) => Object.fromEntries(Object.entries(todo).filter(([k]) => k !== which));
const gotCloud = state => state.scanned ? did(state, `You connected Railway${state.lost || state.acts.some(a => a.text.includes('Railway')) ? ' again' : ''}`) : state;
/* everybody, you first */
const team = state => [{ mail: mine(state), role: 'own', in: true, you: true }, ...state.people];
const personOf = state => state.people.find(p => p.mail === state.who) || null;
const setPerson = (state, more) => ({ ...state, people: state.people.map(p => p.mail === state.who ? { ...p, ...more } : p) });
const mayDecide = p => p.in && ['own', 'decide'].includes(p.role);
/* the person in whose own account at GitHub the code is */
const hostOf = state => state.people.find(q => q.mail === state.host) || null;
const setHost = (state, more) => ({ ...state, people: state.people.map(q => q.mail === state.host ? { ...q, ...more } : q) });
/* who alone can say yes to a change there, null: you, or the owner of the organisation whom GitHub asks */
const yesBy = state => state.codeBy && state.codeBy === state.host ? state.host : null;
const madeBy = (state, which) => which === 'code' && state.codeBy ? state.codeBy : 'you';
const atGitHub = state => yesBy(state) ? `The code is in the account of ${yesBy(state)}. To put a change live, only they can say yes at GitHub.`
  : `To put a change live, they also need this at GitHub: owner of the organisation, or administrator of ${REPO}. For anybody else GitHub asks the owner, each time.`;
/* when each connection last answered: made up, as every time here. The model is asked only when it is used */
const SEEN = { code: 'Seen at 15:20', cloud: 'Seen at 16:00', key: 'Last used at 14:10' };
const seen = (state, which) => state.tried === which ? 'Seen just now' : SEEN[which];
const maySuggest = p => p.in && p.role !== 'look';
const NUMBER = ['no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine'];
const number = n => NUMBER[n] || String(n), Word = n => number(n)[0].toUpperCase() + number(n).slice(1);
function peopleSays(state) {
  const here = team(state).filter(p => p.in).length, some = team(state).filter(mayDecide).length;
  return (some === 1 ? 'Only you decide' : some < here ? `${Word(some)} of ${number(here)} people decide` : some === 2 ? 'Both of you decide' : `All ${number(some)} of you decide`) + ' what goes live';
}
/* what it may do at this moment, for every screen that says it */
function mayNow(state) {
  if (!ready(state)) return { settings: state.cloud ? 'it cannot see your code' : 'it cannot see your app', account: state.cloud ? 'Read only' : 'Nothing', links: 'It cannot see your code' };
  if (state.stands === 'watching') return { settings: 'one change is live and being watched', account: 'Put one change live', links: 'Right now it may change your app, for one change' };
  const copy = !!state.stands;
  return { settings: copy ? 'it changes only its own copy' : 'it can only read', account: copy ? 'Change its own copy' : 'Read only',
    links: state.key === 'refused' ? 'Anthropic no longer takes your key' : state.key === 'full' ? 'Your own limit at Anthropic is reached' : state.lost ? 'Railway no longer lets it in' : `It can read your code, and change ${copy ? 'only its own copy' : 'nothing'}` };
}
/* the month in dollars, beside the tokens and after them */
const costSays = (state, most) => `about $${Math.round(monthUsed(state) * RATE)} of $${Math.round(state.month * RATE)}` + (most ? `, up to $${Math.round(most * RATE)}` : '');          // most: with the goal that is looked at
/* the settings on one page: a sentence, and how each part of them stands */
function settingsSays(state) {
  const some = team(state).filter(mayDecide).length, others = state.people.filter(p => p.in).length, wait = state.people.length - others;
  return {
    title: `${some === 1 ? 'Only you' : Word(some) + ' people'} decide, and ${mayNow(state).settings}`,
    people: (others ? `You and ${number(others)} other${others > 1 ? 's' : ''}` : 'Only you') + (wait ? `. ${Word(wait)} invitation${wait > 1 ? 's are' : ' is'} not answered` : ''),
    links: (ready(state) ? state.cloud ? 'GitHub and Railway' : `GitHub. Railway ${state.lost ? 'no longer lets it in' : 'is not connected'}` : state.code === 'all' ? `GitHub: choose your app${state.cloud ? '. Railway' : ''}` : (state.cloud ? 'Railway. ' : '') + (state.code === 'asked' ? 'GitHub waits for its owner' : hostOf(state) ? `GitHub waits for ${state.host}` : state.cloud ? 'GitHub is not connected' : 'No GitHub and no Railway'))
      + ({ on: '. The key for the model works', full: '. Your limit at Anthropic is reached', refused: '. The key for the model no longer works' }[state.key] || '. No key for the model'),
    usage: `${tokens(monthUsed(state))} of ${tokens(state.month)} tokens used this month, ${costSays(state)}`,
    account: state.by === 'email' ? `Signed in as ${mine(state)}` : 'Signed in with GitHub',
  };
}
/* an invitation gives the least unless more is chosen; an owner is made only of somebody who is here */
const GUEST = { mail: '', role: 'look' };
function invite(state, given) {
  const mail = (given || '').trim().toLowerCase(), no = told => ['invite', { ...state, guest: { ...state.guest, mail: given || '' }, told }];
  if (!mailOk(mail)) return no('bad');
  if (mail === mine(state).toLowerCase()) return no('you');
  if (state.people.some(p => p.mail === mail)) return no('here');
  const person = { mail, role: state.guest.role, in: false, sent: today(state), old: false };
  return ['people', did({ ...state, people: [...state.people, person], who: mail, guest: GUEST, told: 'invited' }, `You invited ${mail}: ${roleOf(person.role).name.toLowerCase()}`)];
}
/* somebody else writes a goal: it waits for a start like one of your own, beside what is at work */
function suggest(state) {
  const base = aside(state), goal = choices(base).at(-1), who = personOf(state);
  if (!who || !maySuggest(who) || !goal) return ['person', state];
  return ['home', { ...state, wish: null, kept: [...state.kept, { ...packed(begin(base, goal.id)), asker: who.mail, held: true }], told: 'suggested' }];
}
/* GitHub is disconnected: what was read is deleted, and with it every change made from it. What was paid stays counted. */
const madeOf = state => ({ now: ['working', 'limit', 'approve'].includes(state.stands), kept: state.kept.filter(k => k.stopped || k.fell) });
function cutCode(state) {
  const { now, kept } = madeOf(state), n = now ? +(spent(state, state.stands) + state.paid).toFixed(1) : 0;
  let log = now ? [...state.log, entry(state, 'cut', n)] : state.log;
  for (const k of kept) if (k.stopped) log = [...log, entry({ ...k, log }, 'stopped', costOf(k))];
  const next = { ...state, log, kept: state.kept.filter(k => !kept.includes(k)), stands: null, code: null, repo: null, codeBy: null, host: null, place: null, failing: reports(state), cut: true, told: 'off-code' };
  return did(clear(next), 'You disconnected GitHub');
}
/* what was paid for and goes with it, in words */
function lostWork(state) {
  const { now, kept } = madeOf(state), gone = [now && `the goal that is under way (${tokens(spent(state, state.stands) + state.paid)} tokens)`, kept.length > 0 && `the kept work of ${kept.length === 1 ? 'one goal' : number(kept.length) + ' goals'}`].filter(Boolean);
  return gone.length ? `${gone.join(' and ')}. The tokens stay used.` : null;
}
/* who let it in from their own account has to do it again */
const onlyThey = state => state.codeBy ? ` Only ${state.codeBy} can connect it again.` : '';
function cutSays(state) {
  const { kept } = madeOf(state), work = lostWork(state);
  return 'If you disconnect it, it can no longer read your code, and what it had read is deleted at once. Your app runs as before, and what is live stays live.'
    + (work ? ` Deleted with it, as it was made from your code: ${work}` : '') + (state.kept.length > kept.length ? ' Goals that have not started stay on your list.' : '') + onlyThey(state);
}
/* deleting an account: the app goes with its last owner */
/* the last one cannot go while a change is watched: nobody could put the old version back */
const mayGo = state => state.stands !== 'watching' || heirs(state).length > 0;
const heirs = state => state.people.filter(p => p.in && p.role === 'own');
function goneSays(state) {
  const heir = heirs(state)[0], n = state.people.length;
  if (heir) return `This deletes your name and email address. The app stays with ${heir.mail}, who owns it too, with its connections. It cannot be taken back.`;
  return `This deletes your name and email address, our copy of your key, every connection and everything it has read. Your app stays as it is. It cannot be taken back. Two things only you can do: take Harness off at Railway, and delete the key at Anthropic.` + (lostWork(state) ? ` Deleted with it: ${lostWork(state)}` : '') + (n ? ` ${n === 1 ? 'One other person loses' : Word(n) + ' other people lose'} their way in: to leave it to one of them, make them an owner first.` : '');
}

/* who signs in again and has something here comes home */
const landed = s => [ready(s) && (s.stands || s.log.length || s.kept.length) ? 'home' : 'connect', s];

/* the app is read, at the cost of the customer's tokens */
const toRead = s => ['reading', chosen(aside({ ...s, cloud: !!s.cloud, lost: null, back: null }))];
/* the most that the first reading takes, and what it took, in millions; it is no goal, and comes on top of the month */
const READ = { most: 2, used: 1.6 };
const PLACES = ['Vercel', 'Render', 'Amazon (AWS)', 'Somewhere else'];
/* The account in an address at GitHub. GitHub says openly whether it is a person or an organisation; the example knows these. */
const ACCOUNTS = { maria: 'person', crumb: 'org' };
const MINE = { place: null, host: null, codeBy: null };          // let in by who sits here
function placeOf(text) {
  const m = /^\s*(?:https?:\/\/)?(?:www\.)?github\.com\/([\w-]+)\/[\w.-]+/i.exec(text || '');
  return m && { name: m[1].toLowerCase(), kind: ACCOUNTS[m[1].toLowerCase()] || null };
}

/* where an act of the customer leads: { step, state }. 'later' is the example's own: time has passed */
const ways = {
  signin: { github: s => ['github-in', s], email: s => ['email', s] },
  'github-in': { yes: s => landed({ ...s, by: 'github' }), no: s => ['signin', { ...s, told: 'no-in' }] },
  email: { send: (s, mail) => mailOk(mail.trim()) ? ['mailed', { ...s, mail: mail.trim() }] : ['email', { ...s, told: 'bad' }] },
  mailed: {
    open: s => landed({ ...s, by: 'email' }),
    old: s => ['mailed', { ...s, told: 'old' }],
    again: s => ['mailed', { ...s, told: 'again' }],
    other: s => ['email', s],
  },
  connect: {
    code: s => [s.by === 'email' && !s.hub ? 'github-who' : 'github-code', s],
    whose: s => ['whose', s],
    repo: (s, repo) => ['connect', s.code !== 'all' ? s : repo === REPO ? { ...s, repo } : { ...s, told: 'other' }],          // the example knows one app
    // GitHub's answer after days: the owner's yes gives nothing by itself, whoever asked finishes it here
    owner: s => ['connect', s.code === 'asked' ? { ...s, code: 'answered', told: 'owner' } : s],
    refuses: s => ['connect', s.code === 'asked' ? { ...s, code: null, repo: null, told: 'owner-no' } : s],
    finish: s => ['connect', s.code === 'answered' ? joined(gotCode({ ...s, code: 'one', told: 'finish' }), 'code') : s],
    // the code is in somebody's own account: they come, are made an owner, and let it in themselves
    came: s => ['connect', hostOf(s) && !hostOf(s).in ? did({ ...setHost(s, { in: true }), told: 'host-here' }, `${s.host} came, by your invitation`) : s],
    own: s => ['connect', hostOf(s) && hostOf(s).in && hostOf(s).role !== 'own' ? did({ ...setHost(s, { role: 'own' }), told: 'host-own' }, `${s.host} ${roleOf('own').says} now`) : s],
    lets: s => ['connect', hostOf(s) && hostOf(s).in && hostOf(s).role === 'own' && !ready(s) ? joined(gotCode({ ...s, code: 'one', repo: REPO, codeBy: s.host, told: 'let-in' }), 'code') : s],
    cloud: s => ['railway', { ...s, back: null }],
    elsewhere: (s, name) => ['connect', PLACES.includes(name) ? { ...s, runs: name, told: 'runs' } : s],
    account: s => ['account', s],
    // once there is a home, what goes with a connection is said in the settings
    offCode: s => s.scanned ? ['links', s.under ? away(s) : s] : ['connect', { ...s, code: null, repo: null, told: 'off-code-new' }],
    offCloud: s => s.scanned ? ['links', s.under ? away(s) : s] : ['connect', { ...s, cloud: null, told: 'off-cloud-new' }],
    app: s => s.scanned ? ['home', s.under ? away(s) : s] : ['connect', s],
    read: s => !ready(s) ? ['connect', s] : hasKey(s) ? toRead(s) : ['key', { ...s, cloud: !!s.cloud, back: null }],
  },
  whose: {
    look: (s, text) => { const place = placeOf(text); return ['whose', { ...s, place: place && place.kind ? place : null, told: !place ? 'bad-place' : place.kind ? null : 'no-place' }]; },
    other: s => ['whose', { ...s, place: null }],
    ask: (s, given) => {
      const mail = (given || '').trim().toLowerCase(), no = told => ['whose', { ...s, told }];
      if (!s.place || s.place.kind !== 'person') return ['whose', s];
      if (!mailOk(mail)) return no('bad');
      if (mail === mine(s).toLowerCase()) return no('you');
      const here = s.people.some(q => q.mail === mail), next = { ...s, code: null, repo: null, host: mail };
      return ['connect', here ? next : did({ ...next, people: [...s.people, { mail, role: 'look', in: false, sent: today(s), old: false }], told: 'invited-host' }, `You invited ${mail}: ${roleOf('look').name.toLowerCase()}`)];
    },
    code: s => ways.connect.code(s),
    back: s => ['connect', s],
  },
  'github-who': { yes: s => ['github-code', { ...s, hub: true }], no: s => [s.back || 'connect', { ...s, told: 'no-in', back: null }] },
  // the key is looked at here, and only that it works goes on
  key: {
    put: (s, typed) => {
      const key = (typed || '').trim();
      if (!/^sk-ant-\S+$/.test(key)) return ['key', { ...s, told: key ? 'odd-key' : 'no-key' }];
      const next = joined({ ...s, key: 'on', back: null, tried: 'key', told: s.key ? 'key-new' : 'key', todo: s.key === 'on' ? { ...s.todo, key: 'old' } : s.key === 'refused' ? tidy(s.todo, 'key') : s.todo }, 'key');
      const got = s.scanned ? did(next, s.key === 'on' || s.key === 'refused' ? 'You put in a new key for the model' : 'You put in a key for the model') : next;
      return s.back ? [s.back, got] : ready(got) ? toRead(got) : ['connect', got];
    },
    open: s => ['key', { ...s, told: 'opens' }],
    unknown: s => ['key', { ...s, told: 'unknown' }],
    unpaid: s => ['key', { ...s, told: 'unpaid' }],
    wide: s => ['key', { ...s, told: 'wide' }],
    not: s => [s.back || 'connect', { ...s, back: null }],
  },
  account: {
    back: s => [s.back || 'connect', { ...s, back: null }],
    out: s => ['signin', { ...s, by: null, back: null, told: 'out' }],
    gone: s => mayGo(s) ? ['signin', { ...start(), told: heirs(s).length ? 'gone-only' : 'gone' }] : ['account', s],
  },
  'github-code': {
    yes: s => [s.back || 'connect', { ...(s.scanned && s.code === 'all' ? did(s, 'You let it into one repository only') : s.code ? s : joined(gotCode(s), 'code')), code: 'one', repo: REPO, back: null, ...MINE }],
    all: s => ['connect', { ...(s.code ? s : gotCode(s, ', with all your repositories')), code: 'all', repo: null, back: null, ...MINE }],
    asked: s => ['connect', { ...s, code: 'asked', repo: REPO, back: null, ...MINE }],
    no: s => [s.back || 'connect', { ...s, told: 'no-code', back: null }],
  },
  railway: {
    // a Viewer sees that the app runs: nothing new to read
    yes: s => [s.back || 'connect', { ...joined(gotCloud(s), 'cloud'), cloud: true, lost: null, runs: null, back: null, todo: tidy(s.todo, 'cloud'), told: ['scan', 'home', 'links'].includes(s.back) ? 'cloud-on' : null }],
    no: s => [s.back || 'connect', { ...s, told: 'no-cloud', back: null }],
  },
  reading: { later: s => ['scan', { ...chosen(s), scanned: true, cut: false, turn: s.turn + (s.cut ? 1 : 0) }] },
  scan: {
    pick: (s, goal) => ['scan', goal === s.goal ? s : begin(s, goal)],
    cloud: s => ['railway', { ...s, back: 'scan' }],
    // red lines the customer copies from Railway's log: nobody else can bring them before the app reports
    pasted: (s, pasted) => ['scan', { ...s, pasted }],
    lines: (s, text) => { const said = (text || '').trim(), mail = ABOUT.mail.test(said); return ['scan', { ...s, failing: s.failing || mail, pasted: mail ? '' : text || '', told: !said ? 'no-lines' : mail ? 'heard' : 'unheard' }]; },
    choose: s => ['goal', s],
    own: s => ['own', s],
    home: s => ['home', restored(s)],
  },
  own: { write: (s, text) => write(s, text, 'own'), typing: (s, typed) => ['own', { ...s, typed }], home: s => ['home', restored(s)] },
  ask: {
    pick: (s, goal) => choices(s).some(g => g.id === goal) ? ['goal', begin(s, goal, { wrote: s.typed, typed: '' })] : ['ask', s],
    own: s => ['own', s],
    home: s => ['home', restored(s)],
  },
  goal: {
    words: (s, words) => ['goal', { ...s, words: words.trim() && words !== goalOf(s).words ? words : null }],
    more: (s, list) => ['goal', { ...s, more: lines(list) }],
    leave: (s, list) => ['goal', { ...s, leave: lines(list) }],
    next: s => ['budget', s],
    home: s => ['home', away(s)],
  },
  budget: {
    limit: (s, limit) => ['budget', limit <= left(s) ? { ...s, limit, was: null } : s],
    usage: s => ['usage', { ...s, back: 'budget' }],
    start: s => !s.under && !hasKey(s) && fits(s) ? ['key', { ...s, back: 'budget' }] : s.under ? ['home', keep(s, 'next')] : fits(s) ? ['working', { ...s, ...FRESH }] : ['budget', s],          // one goal at a time
    keep: s => ['home', keep(s)],
    home: s => ['home', away(s)],
  },
  working: {
    later: s => waitsForKey(s) ? ['working', s] : [over(s) ? 'limit' : 'approve', { ...s, recheck: false }],
    key: s => ['key', { ...s, back: 'working' }],
    full: s => ['working', hasKey(s) ? { ...s, key: 'full' } : s],
    refused: s => ['working', hasKey(s) ? { ...s, key: 'refused' } : s],
    // by the customer's hand, at any time: not while only checks run, or while it stands still for want of a key
    stop: s => s.recheck || waitsForKey(s) ? ['working', s] : ['receipt', { ...s, halt: leg(s).now, end: 'stopped' }],
    open: s => ['working', { ...s, told: 'opens' }],
    on: s => ['working', s.key === 'full' ? { ...s, key: 'on', told: 'known' } : s],
    home: s => ['home', { ...s, stands: 'working' }],
  },
  limit: {
    more: s => s.halt != null ? roomFor(s) > s.halt ? ['working', { ...s, fell: null, limit: roomFor(s), from: s.halt, halt: null }] : ['limit', s] : raised(s) > s.limit ? ['working', { ...s, limit: raised(s), from: s.limit }] : ['limit', s],
    stop: s => s.halt != null ? ['home', ended({ ...s, end: 'stopped' })] : ['receipt', { ...s, end: 'stopped' }],          // by hand it was stopped before: it goes back to its place
    usage: s => ['usage', { ...s, stands: 'limit', back: 'limit' }],          // seen from there, its own use counts too
    home: s => s.halt != null ? ways.limit.stop(s) : ['home', { ...s, stands: 'limit' }],
  },
  approve: {
    live: s => s.runs && !s.cloud ? ['approve', { ...s, told: 'no-live' }] : s.cloud === false ? ['railway', { ...s, back: 'approve' }] : yesBy(s) ? ['approve', { ...s, asked: 'live', told: s.asked ? 'host-again' : 'host-write' }] : ['github-live', s],          // it cannot watch what it cannot see
    host: s => yesBy(s) && s.cloud ? ['watching', { ...s, asked: null }] : ['approve', s],          // the example's: the owner of the account opened this page and said yes
    // it runs where we cannot put anything live: whoever looks after it there takes the change, and it leaves the path
    handed: s => nowhere(s) ? ['home', { ...ended({ ...s, end: 'handed' }), told: 'handed' }] : ['approve', s],
    back: s => ['sendback', s],
    home: s => ['home', { ...s, stands: 'approve' }],
  },
  sendback: {
    typing: (s, note) => ['sendback', { ...s, note }],
    about: (s, i) => ['sendback', !changed(s)[i] ? s : { ...s, about: s.about.includes(i) ? s.about.filter(n => n !== i) : [...s.about, i].sort((a, b) => a - b) }],
    send: (s, text) => (text || '').trim() ? again(s, { text: text.trim(), about: s.about.map(i => changed(s)[i]) }) : ['sendback', { ...s, told: 'no-words' }],
    not: s => [s.end ? 'receipt' : 'approve', s],          // one that was undone does not wait for a yes
    drop: s => s.end ? ['sendback', s] : ['home', { ...ended({ ...s, end: 'dropped' }), told: 'left' }],
    home: s => ['home', s.end ? ended(s) : { ...s, stands: 'approve' }],
  },
  'github-live': { yes: s => ['watching', { ...s, asked: null }], no: s => ['approve', { ...s, told: 'no-write' }], asked: s => ['approve', { ...s, asked: 'live', told: 'asked-write' }] },
  undo: { yes: s => yesBy(s) ? ['undo', { ...s, pending: shown(s).goal, told: undoAsked(s) ? 'undo-again' : 'host-undo' }] : ['github-undo', { ...s, tested: false }], host: s => yesBy(s) ? ['undoing', { ...s, tested: false }] : ['undo', s], not: s => ['receipt', { ...s, pending: null }], home: s => ways.receipt.home(s) },
  undoing: {
    // a past one: its line in the log changes, what it mended is broken again, and the work waits at home
    later: s => {
      if (newer(s) && !s.tested) return ['undoing', { ...s, tested: true }];
      const now = { ...s, pending: null, confirmed: s.confirmed.filter(g => g !== shown(s).goal) };
      if (s.look == null) return ['receipt', { ...now, end: 'undone' }];
      const run = s.log[s.look];
      return ['receipt', { ...now, ...(s.stands === 'approve' ? { stands: 'working', recheck: true } : {}), log: s.log.map((e, i) => i === s.look ? { ...e, end: 'undone' } : e), done: s.done.filter(g => g !== run.goal), kept: [...s.kept, { ...packed(run), fell: 'undone', paid: run.used }] }];
    },
    fails: s => [s.look == null && !s.end ? 'watching' : 'undo', { ...s, told: 'stuck' }],
  },
  'github-undo': {
    yes: s => ['undoing', s],
    no: s => ['undo', { ...s, told: 'no-undo' }],
    asked: s => ['undo', { ...s, pending: shown(s).goal, told: 'asked-undo' }],
  },
  watching: { broke: s => ['receipt', { ...s, end: 'broke' }], later: s => ['receipt', { ...s, end: 'live' }], undo: s => ['undoing', s], home: s => ['home', { ...s, stands: 'watching' }] },
  receipt: {
    undo: s => [shown(s).end === 'live' && !s.cut ? 'undo' : 'receipt', s],
    came: s => ['receipt', unsure(s, shown(s).goal) && ['live', 'handed'].includes(shown(s).end) ? { ...s, confirmed: [...s.confirmed, shown(s).goal], told: 'confirmed' } : s],
    wrong: s => [s.end === 'undone' ? 'sendback' : 'receipt', s],
    report: s => { const to = s.look == null ? ended(s) : { ...s, look: null }; return choices(to).some(g => g.id === 'report') ? ways.home.pick(to, 'report') : ['receipt', s]; },
    newer: s => ['receipt', sequel(s) && sequel(s).at != null ? { ...s, look: sequel(s).at } : s],
    retry: s => s.end === 'broke' ? again(s, { text: goalOf(s).fault, about: [], it: true }) : ['receipt', s],
    on: s => s.end === 'stopped' ? onward({ ...s, end: null }) : ['receipt', s],           // the work that stopped is still there
    home: s => ['home', s.look == null ? ended(s) : { ...s, look: null }],
  },
  home: {
    open: s => s.stands ? [s.stands, { ...s, stands: null }] : ['home', s],
    later: s => ['home', stuck(s) ? s : s.stands === 'working' ? { ...s, stands: over(s) ? 'limit' : 'approve', recheck: false } : s.stands === 'watching' ? { ...ended({ ...s, end: 'live', stands: null }), told: 'proved' } : s],
    typing: (s, typed) => ['home', { ...s, typed }],
    write: (s, text) => write(s, text, 'home'),
    new: s => ['own', aside(s)],
    pick: (s, goal) => choices(s).some(g => g.id === goal) ? ['goal', begin(aside(s), goal)] : ['home', s],
    wait: (s, i) => {
      const goal = s.kept[i];
      if (!goal || ((goal.stopped || goal.fell) && s.stands)) return ['home', s];
      const next = { ...aside(s), ...goal, kept: without(s.kept, i) };
      if (goal.fell === 'undone') return ['sendback', { ...resumed(next, goal), end: 'undone' }];
      if (goal.fell) return ['receipt', { ...resumed(next, goal), end: 'broke' }];          // there it says what putting it right uses
      if (goal.stopped) return onward({ ...next, stopped: false });
      const now = fitted(next);
      return ['budget', fits(now) ? now : { ...now, limit: firstLimit(now) }];
    },
    drop: (s, i) => {
      const goal = s.kept[i];
      if (!goal) return ['home', s];
      return ['home', { ...s, kept: without(s.kept, i), log: goal.stopped ? [...s.log, { ...entry({ ...goal, log: s.log }, 'stopped', costOf(goal)) }] : s.log, told: goal.stopped || goal.fell ? 'deleted' : 'dropped', gone: goal.fell ? goal.paid : costOf(goal), taken: goal.stopped || goal.fell ? null : { goal, i } }];
    },
    back: s => ['home', s.taken && choices(s).some(g => g.id === s.taken.goal.goal) ? { ...s, kept: [...s.kept.slice(0, s.taken.i), s.taken.goal, ...s.kept.slice(s.taken.i)] } : s],
    look: (s, i) => s.log[i] ? ['receipt', { ...s, look: i }] : ['home', s],
    cloud: s => ['railway', { ...s, back: 'home' }],
    key: s => ['key', { ...s, back: 'home' }],
    on: s => ['home', s.key === 'full' ? { ...s, key: 'on', told: 'known' } : s],
    settings: s => ['settings', s],
    usage: s => ['usage', { ...s, back: 'home' }],
    connect: s => ['connect', s],
  },
  settings: {
    people: s => ['people', s], links: s => ['links', s], usage: s => ['usage', s],
    account: s => ['account', { ...s, back: 'settings' }],
    home: s => ['home', s],
  },
  people: {
    invite: s => ['invite', s],
    open: (s, mail) => ['person', { ...s, who: mail }],
    back: s => ['settings', { ...s, who: null }],
    home: s => ['home', { ...s, who: null }],
  },
  invite: {
    typing: (s, mail) => ['invite', { ...s, guest: { ...s.guest, mail } }],
    role: (s, role) => ['invite', roleOf(role) && role !== 'own' ? { ...s, guest: { ...s.guest, role } } : s],
    send: invite,
    back: s => ['people', { ...s, guest: GUEST }],
    home: s => ['home', { ...s, guest: GUEST }],
  },
  person: {
    role: (s, role) => ['person', personOf(s) && roleOf(role) && (role !== 'own' || personOf(s).in) ? { ...s, wish: role === personOf(s).role ? null : role } : s],
    save: s => ['person', s.wish && personOf(s) ? did({ ...setPerson(s, { role: s.wish }), wish: null, told: 'role' }, `${s.who} ${roleOf(s.wish).says} now`) : s],
    accept: s => ['person', personOf(s) && !personOf(s).in && !personOf(s).old ? did({ ...setPerson(s, { in: true }), told: 'came' }, `${s.who} came, by your invitation`) : s],
    old: s => ['person', personOf(s) && !personOf(s).in ? setPerson(s, { old: true }) : s],
    again: s => ['person', personOf(s) && !personOf(s).in ? { ...setPerson(s, { old: false, sent: today(s) }), told: 'sent-again' } : s],
    remove: s => {
      const p = personOf(s);
      return p ? ['people', did({ ...s, people: s.people.filter(q => q !== p), wish: null, told: p.in ? 'removed' : 'taken-back' }, p.in ? `You took away the access of ${p.mail}` : `You took back the invitation of ${p.mail}`)] : ['person', s];
    },
    suggest,
    back: s => ['people', { ...s, wish: null, who: null }],
    home: s => ['home', { ...s, wish: null, who: null }],
  },
  links: {
    code: s => ['connect', s],
    narrow: s => ['github-code', { ...s, back: 'links' }],
    cloud: s => ['railway', { ...s, back: 'links' }],
    key: s => ['key', { ...s, back: 'links' }],
    try: (s, which) => ['links', { ...s, tried: which, told: (which === 'code' && ready(s)) || (which === 'cloud' && s.cloud) || (which === 'key' && hasKey(s)) ? 'tried' : 'still-no' }],
    // the goal at work stops where it is; a change that is watched does not need the key
    offKey: s => ['links', s.key && s.key !== 'off' ? did({ ...s, key: 'off', told: 'off-key', todo: { ...s.todo, key: 'off' } }, 'You took away the key for the model') : s],
    refused: s => ['links', hasKey(s) ? did({ ...s, key: 'refused' }, 'Anthropic no longer takes the key') : s],
    done: (s, which) => ['links', { ...s, todo: tidy(s.todo, which) }],
    // while a change is watched it must be able to put the old version back
    offCode: s => ['links', ready(s) && s.stands !== 'watching' ? cutCode(s) : s],
    offCloud: s => ['links', s.cloud && s.stands !== 'watching' ? did({ ...s, cloud: false, told: 'off-cloud', todo: { ...s.todo, cloud: 'off' } }, 'You disconnected Railway') : s],
    lost: s => ['links', s.cloud && s.stands !== 'watching' ? did({ ...s, cloud: false, lost: today(s) }, 'Railway no longer lets it in') : s],
    back: s => ['settings', s],
    home: s => ['home', s],
  },
  usage: {
    pick: (s, n) => ['usage', months(s).some(([m, ok]) => ok && m === n) ? { ...s, wish: n === s.month ? null : n } : s],
    save: s => ['usage', s.wish ? did({ ...s, month: s.wish, wish: null, told: 'month' }, `You changed the month’s limit from ${tokens(s.month)} to ${tokens(s.wish)}`) : s],
    leave: s => ['usage', { ...s, wish: null }],
    back: s => {
      const next = { ...s, stands: s.back === 'limit' ? null : s.stands, back: null, wish: null };
      return [s.back || 'settings', s.back === 'budget' ? fitted(next) : next];
    },
    home: s => { const next = { ...s, back: null, wish: null }; return s.back === 'limit' && s.halt != null ? ways.limit.stop({ ...next, stands: null }) : ['home', s.back === 'budget' ? away(next) : next]; },
  },
};
const WITHOUT = ['look', 'settings', 'usage', 'connect', 'drop', 'back'];          // what home can still do when it cannot see the app
const leads = (step, name) => !!(ways[step] || {})[name];
function act(step, state, name, given) {
  const way = (ways[step] || {})[name];
  if (!way || (step === 'home' && state.cut && !WITHOUT.includes(name))) return { step, state };
  const [next, after] = way({ ...state, told: null, tried: null }, given);
  return { step: next, state: name === 'drop' ? after : { ...after, taken: null } };
}

/* An address opened by itself, or a step chosen on the path: the state it is shown in must be one that can be. */
function opened(step, kept) {
  if (!ways[step]) return null;
  const state = { ...start(), ...(kept && kept.goal && kept.done && kept.log && kept.about && kept.said && kept.said.every(w => w && w.text) ? kept : {}) };
  const home = stepOf(step) === HOME, at = home ? steps.length : steps.indexOf(stepOf(step)), past = at > 2;
  if (state.cut && !home && !['connect', 'key', 'reading'].includes(stepOf(step).id) && !state.log[state.look]) Object.assign(state, ready(state) ? state : gotCode(state), { cut: false, turn: state.turn + 1 });
  if (past || at === 2 || stepOf(step).id === 'connect') state.by = state.by || 'github';
  if (past && !ready(state) && !state.cut) Object.assign(state, { code: 'one', repo: REPO });
  if (at === 2 && !ready(state) && !state.back) Object.assign(state, { code: 'one', repo: REPO });          // the key comes after the code
  if (at >= 2 && state.cloud === null && !state.runs) state.cloud = true;
  if (past && state.key === null) state.key = 'on';
  // home and its settings as they are found the first time: one change is live
  if (home) return { step, state: state.scanned ? { ...state, look: null } : { ...ended({ ...state, end: 'live' }), scanned: true } };
  if (past && step !== 'reading') state.scanned = true;
  const before = state.log[state.look], of = stepOf(step).id;
  if (before && of === 'receipt') return { step: before.end === 'live' ? step : 'receipt', state };          // undone once is undone
  if (past) Object.assign(state, { look: null, stands: null });
  if (['working', 'approve', 'watching', 'receipt'].includes(of)) state.under = null;          // never two at work
  // the goal shown is not done yet and waits on no list, so that it can end only once
  if (step === 'limit' && !over(state) && state.halt == null) Object.assign(state, FRESH, { goal: 'mail', limit: LIMITS[0] });
  if (past && !['reading', 'scan'].includes(step)) {
    const other = g => g !== state.goal && g.goal !== state.goal;
    Object.assign(state, { done: state.done.filter(other), log: state.log.filter(e => other(e) || e.end !== 'live'), kept: state.kept.filter(other) });
  }
  if (step === 'ask') state.typed = state.typed || 'Make it better';
  if (step === 'mailed') state.mail = state.mail || MAIL;
  state.end = step === 'receipt' ? state.end || 'live' : step === 'undoing' ? state.end : of === 'receipt' ? 'live' : step === 'sendback' && state.end === 'undone' ? 'undone' : null;
  if (state.end !== 'stopped' && step !== 'limit') state.halt = null;
  if (['approve', 'watching', 'receipt'].includes(of) && state.end !== 'stopped') while (over(state)) state.limit += 10;
  if (state.from >= Math.min(needs(state), state.limit)) state.from = 0;
  return { step, state };
}

/* Back changes the screen, never what was done in the settings: an entry of the history from before such a change gets what is true now.
   People, the month and the list of changes stand beside every goal; a connection takes work with it, so there the goals are today's too. */
function returned(step, kept, at, state) {
  if (!kept || (kept.acts.length >= state.acts.length && kept.turn >= state.turn)) return { step, state: kept };
  const inside = stepOf(step) === HOME, same = ['code', 'repo', 'cloud', 'lost', 'turn'].every(k => kept[k] === state[k]);
  const now = { ...(same ? kept : leads(at, 'home') ? ways[at].home(state)[1] : restoredAt(state)), people: state.people, month: state.month, acts: state.acts, key: state.key, todo: state.todo, since: state.since, host: state.host, codeBy: state.codeBy, place: state.place, guest: GUEST, wish: null, told: null, taken: null };
  if (same || inside) Object.assign(now, { who: kept.who, back: same ? kept.back : null });
  const to = same || inside ? step : 'home';
  return { step: to === 'person' && kept.who && !personOf(now) ? 'people' : to, state: to === 'budget' ? fitted(now) : now };
}
const restoredAt = state => state.under ? restored(state) : state;

const api = { onlyThey, roomFor, shortSays, wasLive, costOf, stopSays, askedOf, undoAsked, handedOver, runsAt, nowhere, unsure, READ, PLACES, hasKey, stuck, keyTrouble, waitsForKey, reports, sees, seen, hostOf, yesBy, madeBy, atGitHub, byHand, returned, mayNow, mayGo, costSays, ROLES, roleOf, team, personOf, maySuggest, peopleSays, settingsSays, usageSays, floor, months, where, cutSays, goneSays, today, leads, steps, HOME, MONTH, subs, goals, choices, WISH, monthUsed, left, limits, fits, raised, hours, open, homeSays, liveSays, didSays, monthSays, ahead, shown, changed, backSays, undoSays, newer, asBefore, sequel, toldOf, AWAY, TOLD, REPOS, MAIL, mailOk, ready, rights, stepOf, MAY, LIMITS, start, find, goalOf, found, wordsOf, leg, checked, used, over, clock, at, sums, first, lasts, tokens, dollars, limitSays, act, opened };
if (typeof module !== 'undefined' && module.exports) module.exports = api;
else root.Journey = api;
})(this);
