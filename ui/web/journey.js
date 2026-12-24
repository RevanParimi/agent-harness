/* The customer's journey on an invented example: its steps in their order, what the harness may do at each, how long
   each takes, and where every choice leads. Nothing here reads the harness's log, and nothing is sent anywhere.

   A state is a small plain object, kept in the browser's history, so that Back brings each choice again:
     { by, mail, code, repo, cloud, told, back, goal, words, limit, from, sent, said, end, done }
   by     how the customer signed in          mail   the address the link went to
   code   GitHub let it into 'one' repository or 'all' of them, or has 'asked' the owner; null: not connected
   repo   the repository that is the app      cloud  the cloud account is connected; false: left out, null: not yet
   told   what is said once at the top (TOLD) back   where Railway's page leads, if not to Connect
   goal   the finding they chose              words  the goal in their own words, null: as proposed
   limit  in millions of tokens               sent   how often they sent the change back, said: with which words, one for each
   from   what was used when the work went on: after the limit was raised, or after a sending back
   end    'live', 'undone' or 'stopped'       done   the goals finished before this one
   ui/RULES.md, "The customer's screens"; tests/test_ui_journey.py. */
(function (root) {
'use strict';

const BEGINS = 19 * 60;                    // the example begins at 19:00
const RATE = 0.43;                         // dollars for a million tokens in the example
const AGAIN = { tokens: 2.1, minutes: 25 };           // what one sending back costs
const LIMITS = [10, 20, 30];

/* may: 0 nothing, 1 read, 2 change its own copy, 3 put this one change live */
const MAY = ['Nothing', 'Read only', 'Change its own copy', 'Put this one change live'];

const steps = [
  { id: 'signin', who: 'you', name: 'Sign in', asks: 'Can I look first, before I give it anything?', minutes: 1, may: 0,
    decides: 'how to sign in',
    ifNot: 'They leave. Nothing was read, so nothing has to be deleted.' },
  { id: 'connect', who: 'you', name: 'Connect', asks: 'What will it see, and can it break anything?', minutes: 3, may: 1,
    decides: 'which repository, and the cloud account',
    ifNot: 'With no cloud account the scan reads the code alone, and says what it could not see.' },
  { id: 'reading', who: 'harness', name: 'Reads the app', minutes: 6, may: 1,
    what: 'It reads the code and the errors. The customer can close the page and gets a message.' },
  { id: 'scan', who: 'you', name: 'First scan', asks: 'Does it understand my app, and what is wrong with it?', minutes: 2, may: 1,
    decides: 'which finding comes first',
    ifNot: 'They keep the map and the findings. No finding: it says so, and asks for a goal instead.' },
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
    ifNot: 'They send it back in their own words, and it works on that. Nothing goes live without this tap.' },
  { id: 'watching', who: 'harness', name: 'Watches it live', minutes: 30, may: 3,
    what: 'It puts the change live and looks for new errors. If something breaks, it puts the old version back and says so.' },
  { id: 'receipt', who: 'you', name: 'Receipt', asks: 'Did it really work, and what did it use?', minutes: 1, may: 1,
    ifNot: 'They can still undo it here. The receipt also says what was not done.' },
];

/* screens between: they belong to a step, have an address of their own, and stand on no line of the path */
const subs = {
  'github-in': { of: 'signin', name: 'At GitHub' },
  email: { of: 'signin', name: 'Email link' },
  mailed: { of: 'signin', name: 'Look in your mail' },
  'github-code': { of: 'connect', name: 'At GitHub' },
  railway: { of: 'connect', name: 'At Railway' },
  account: { of: 'connect', name: 'Your account' },
  limit: { of: 'working', name: 'At the limit' },
};

steps.filter(s => s.who === 'you').forEach((s, i) => { s.n = i + 1; });

const goals = [
  { id: 'mail', part: 'mail', cloud: true, title: 'Order emails have not arrived since Monday',
    seen: '41 orders, no email sent. The app still calls an address the mail service closed on Monday.',
    words: 'Make the order emails arrive again, and tell me if they ever stop.',
    doneWhen: ['A test order gets its email within a minute', 'If an email fails, you hear of it the same hour'],
    leaves: 'Prices, payments and your customers’ data',
    guess: [11, 16], uses: 13.2, minutes: 131, files: 4, checks: [214, 6],
    changes: ['Order emails go out through the mail service’s new address', 'An email that fails is tried three more times', 'You get a message if it still fails'],
    risk: 'Low', why: 'Only emails change. If they fail, orders still go through.',
    live: ['The shop answers as before', 'No new errors', '2 orders so far, 2 emails arrived'],
    proof: '9 orders since, 9 emails arrived', left: '41 customers got no email. It did not write to them; your app can list them for you.' },
  { id: 'backup', part: 'data', cloud: false, title: 'There is no backup of the orders',
    seen: 'Nothing in the code makes a copy. One lost disk would lose every order.',
    words: 'Back up the orders every night, and prove that a backup can be restored.',
    doneWhen: ['A copy is made every night at 03:00', 'One copy is restored, with the same number of orders'],
    leaves: 'The shop, prices and payments',
    guess: [9, 14], uses: 11.4, minutes: 96, files: 3, checks: [217, 9],
    changes: ['All orders are copied every night at 03:00', 'Copies are kept for 30 days in your own cloud account', 'Once a week one copy is restored as a test'],
    risk: 'Low', why: 'No order changes. Your own app makes the copies, and they stay in your account.',
    live: ['The shop answers as before', 'No new errors', 'The first copy is made'],
    proof: 'First copy restored: 2,318 of 2,318 orders', left: 'Orders lost before today cannot be brought back.' },
  { id: 'speed', part: 'shop', cloud: false, title: 'The order page is slow on a phone',
    seen: 'It loads 38 photos at full size, 64 MB, before it shows the menu.',
    words: 'Make the order page open in under 3 seconds on a phone.',
    doneWhen: ['The menu shows within 3 seconds on a slow phone', 'Every photo still looks sharp'],
    leaves: 'Your photos, prices and payments',
    guess: [7, 12], uses: 8.9, minutes: 84, files: 6, checks: [213, 5],
    changes: ['The menu shows first, the photos follow', 'A phone gets photos in the size it needs', 'Your own photos stay as they are'],
    risk: 'Medium', why: 'Every customer sees this page. It was checked on four phone sizes.',
    live: ['The shop answers as before', 'No new errors', 'The page opens in 2.4 seconds'],
    proof: 'Opens in 2.4 seconds, before 9.1', left: 'The page for past orders is still slow. That would be another goal.' },
];

/* ---------- signing in and connecting ---------- */

const MAIL = 'hello@crumb.example', REPO = 'crumb-orders';
const REPOS = [REPO, 'crumb-website', 'recipes', 'old-shop'];

/* The pages of GitHub and Railway, which are not ours: what they say, and what it means here.
   GitHub's words are from its documentation (24 Dec 2026); the pages themselves are seen first with a real app (INT-1). */
const AWAY = {
  'github-in': { at: 'GitHub', title: 'GitHub asks if it is you', says: [
    ['Verify your GitHub identity', 'It gets your name and email address, so that you can come back.'],
    ['Know which resources you can access', 'It learns which repositories you could connect. It cannot open one yet.'],
    ['Act on your behalf', 'GitHub writes this for every app of this kind. It can never do more than what you allow at the next step.']],
    yes: 'you allow it' },
  'github-code': { at: 'GitHub', title: 'GitHub asks which repositories', pick: ['Choose “Only select repositories”', `Pick ${REPO}`, 'Tap “Install”'], says: [
    ['Read access to code', 'It can open the files and their history. It cannot change them.']],
    yes: `you pick ${REPO}`, or: [['all', 'you let it into all your repositories'], ['asked', 'you are not the owner, so GitHub asks them']] },
  railway: { at: 'Railway', title: 'Railway asks which project', pick: [`Pick the project ${REPO}, and no other`, 'Allow it'], says: [
    ['Viewer', 'It can look at this project. Railway shows a Viewer no settings and no passwords, and lets it change nothing.']],
    yes: `you pick ${REPO}` },
};

/* said once, at the top of the screen one comes back to */
const TOLD = {
  'no-in': 'GitHub did not sign you in. Nothing was shared.',
  'no-code': 'You came back without choosing a repository. It can read nothing new.',
  'no-cloud': 'Railway was not connected. Everything else is as it was.',
  bad: 'This is not a whole email address. It looks like name@shop.com.',
  other: `In this example the app is in ${REPO}. Choose that one.`,
  out: 'You are signed out. What you connected stays connected until you disconnect it.',
  gone: 'Your account is deleted, and with it both connections and everything it had read. Your app is as it was.',
  old: 'That link was more than 15 minutes old. We sent a new one.',
  again: 'Sent again. Only the newest link works.',
  owner: `The owner said yes. It can read ${REPO} now.`,
  'off-code': 'GitHub is disconnected. It can no longer read your code, and what it had read is deleted.',
  'off-cloud': 'Railway is disconnected. It can no longer see your errors, and what it had read is deleted.',
};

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
    { id: 'errors', when: state.cloud ? 'now' : 'connect', by: 'Railway', name: 'Read errors and counts of the live app',
      can: 'See what fails and how often, and how many orders and emails went through. Numbers only.', cannot: 'See who ordered what, restart the app or change it.',
      know: 'An error can hold the name or address of a customer. Those are blanked out before it reads them.',
      called: 'Railway calls it “Viewer”, for one project.', ends: 'When you disconnect Railway.' },
    { id: 'copy', when: 'later', by: 'when you start a goal', name: 'Change a copy of its own',
      can: 'Try a change and test it on a copy that no customer sees.', cannot: 'Touch your repository or the live app.',
      called: 'Nothing new at GitHub or Railway: the copy is with us.', ends: 'When the goal is done, or you stop it.' },
    { id: 'live', when: 'later', by: 'each time you approve', name: 'Put one change live',
      can: 'Save the change you approved in your repository. Railway then puts it live.', cannot: 'Put anything else live.',
      called: 'GitHub calls it “Contents: read and write”, and asks you on its own page each time.', ends: '30 minutes after the change went live: we take this right off at GitHub ourselves. To undo it later is a new yes.' },
    ...(wide ? [] : [{ id: 'others', when: 'never', name: 'Open your other repositories', why: 'GitHub opens only the one you pick.' }]),
    { id: 'secrets', when: 'never', name: 'See the settings and passwords kept at Railway', why: 'Railway shows them to no Viewer. If a fix needs one, you type it in there yourself. A password written in your code is different: it can read that, and tells you.' },
    { id: 'data', when: 'never', name: 'Open the database with customers and orders', why: 'It gets no way in. It sees numbers in what the app reports, not names.' },
  ];
}

const start = () => ({ by: null, mail: null, code: null, repo: null, cloud: null, told: null, back: null, goal: 'mail', words: null, limit: 20, from: 0, sent: 0, said: [], end: null, done: [] });

/* the step of the path that a screen belongs to */
const stepOf = id => find(subs[id] ? subs[id].of : id);
const find = id => steps.find(s => s.id === id) || null;
const goalOf = state => goals.find(g => g.id === state.goal);
/* what the scan shows: what is broken while the app runs needs the cloud account */
const found = state => goals.filter(g => !state.done.includes(g.id) && (state.cloud !== false || !g.cloud));
const wordsOf = state => state.words || goalOf(state).words;

/* millions of tokens: what the whole work takes; at the limit it is the limit itself */
const needs = state => +(goalOf(state).uses + AGAIN.tokens * state.sent).toFixed(1);
const over = state => needs(state) > state.limit;
/* what a new run begins with */
const FRESH = { from: 0, sent: 0, said: [] };

/* The stretch of work that is under way: from what was used to where it is done or stopped, how far it is when it is shown,
   and how long it takes. What was used never gets less. */
function leg(state) {
  const goal = goalOf(state), to = Math.min(needs(state), state.limit), rate = state.sent ? AGAIN.minutes / AGAIN.tokens : goal.minutes / goal.uses;
  return { from: state.from, to, now: +(state.from + (to - state.from) * .6).toFixed(1), minutes: Math.max(1, Math.round((to - state.from) * rate)),
    kind: !state.from ? 'first' : state.sent && state.from === needs({ ...state, sent: state.sent - 1 }) ? 'sent' : 'limit' };
}
const checked = state => goalOf(state).checks.map(n => n + state.sent);           // each sending back adds a check of its own
const used = (state, step) => step === 'limit' || state.end === 'stopped' ? Math.min(state.limit, needs(state)) : needs(state);

function minutesOf(step, state) {
  if (step.id === 'working') return goalOf(state).minutes + AGAIN.minutes * state.sent;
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

const lasts = n => [n >= 60 && `${Math.floor(n / 60)} h`, n % 60 && `${n % 60} min`].filter(Boolean).join(' ');
const tokens = n => `${+n.toFixed(1)}M`;
const dollars = n => Math.round(n * RATE) < 1 ? 'under $1' : `about $${Math.round(n * RATE)}`;
const limitSays = state => (goalOf(state).guess[1] > state.limit
  ? `That is less than it may need: it will probably stop at ${tokens(state.limit)} and ask you.`
  : `At ${tokens(state.limit)} it stops and asks you.`) + ' What is done by then is kept.';

/* what was chosen must be something that was found */
const chosen = state => found(state).some(g => g.id === state.goal) || !found(state).length ? state : { ...state, goal: found(state)[0].id, words: null, ...FRESH };

/* where an act of the customer leads: { step, state }. 'later' is the example's own: time has passed */
const ways = {
  signin: { github: s => ['github-in', s], email: s => ['email', s] },
  'github-in': { yes: s => ['connect', { ...s, by: 'github' }], no: s => ['signin', { ...s, told: 'no-in' }] },
  email: { send: (s, mail) => mailOk(mail.trim()) ? ['mailed', { ...s, mail: mail.trim() }] : ['email', { ...s, told: 'bad' }] },
  mailed: {
    open: s => ['connect', { ...s, by: 'email' }],
    old: s => ['mailed', { ...s, told: 'old' }],
    again: s => ['mailed', { ...s, told: 'again' }],
    other: s => ['email', s],
  },
  connect: {
    code: s => ['github-code', s],
    repo: (s, repo) => ['connect', s.code !== 'all' ? s : repo === REPO ? { ...s, repo } : { ...s, told: 'other' }],          // the example knows one app
    owner: s => ['connect', s.code === 'asked' ? { ...s, code: 'one', told: 'owner' } : s],
    cloud: s => ['railway', { ...s, back: null }],
    account: s => ['account', s],
    offCode: s => ['connect', { ...s, code: null, repo: null, told: 'off-code' }],
    offCloud: s => ['connect', { ...s, cloud: null, told: 'off-cloud' }],
    read: s => ready(s) ? ['reading', chosen({ ...s, cloud: !!s.cloud })] : ['connect', s],
  },
  account: {
    back: s => ['connect', s],
    out: s => ['signin', { ...s, by: null, told: 'out' }],
    gone: () => ['signin', { ...start(), told: 'gone' }],
  },
  'github-code': {
    yes: s => ['connect', { ...s, code: 'one', repo: REPO }],
    all: s => ['connect', { ...s, code: 'all', repo: null }],
    asked: s => ['connect', { ...s, code: 'asked', repo: REPO }],
    no: s => ['connect', { ...s, told: 'no-code' }],
  },
  railway: {
    yes: s => [s.back === 'scan' ? 'reading' : s.back || 'connect', { ...s, cloud: true, back: null }],
    no: s => [s.back || 'connect', { ...s, told: 'no-cloud', back: null }],
  },
  reading: { later: s => ['scan', chosen(s)] },
  scan: {
    pick: (s, goal) => ['scan', goal === s.goal ? s : { ...s, goal, words: null, ...FRESH }],
    cloud: s => ['railway', { ...s, back: 'scan' }],
    choose: s => ['goal', s],
  },
  goal: { words: (s, words) => ['goal', { ...s, words: words.trim() && words !== goalOf(s).words ? words : null }], next: s => ['budget', s] },
  budget: { limit: (s, limit) => ['budget', { ...s, limit }], start: s => ['working', { ...s, ...FRESH }] },
  working: { later: s => [over(s) ? 'limit' : 'approve', s] },
  limit: { more: s => ['working', { ...s, limit: s.limit + 10, from: s.limit }], stop: s => ['receipt', { ...s, end: 'stopped' }] },
  approve: {
    live: s => s.cloud === false ? ['railway', { ...s, back: 'approve' }] : ['watching', s],          // it cannot watch what it cannot see
    back: (s, say) => ['working', { ...s, from: needs(s), sent: s.sent + 1, said: [...s.said, say] }],
  },
  watching: { later: s => ['receipt', { ...s, end: 'live' }], undo: s => ['receipt', { ...s, end: 'undone' }] },
  receipt: {
    undo: s => ['receipt', { ...s, end: 'undone' }],
    on: s => s.end === 'stopped' ? ['limit', { ...s, end: null }] : ['receipt', s],           // the work that stopped is still there
    again: s => ['scan', chosen({ ...start(), by: s.by, mail: s.mail, code: s.code, repo: s.repo, cloud: s.cloud, done: s.end === 'live' ? [...s.done, s.goal] : s.done })],
  },
};
function act(step, state, name, given) {
  const way = (ways[step] || {})[name];
  if (!way) return { step, state };
  const [next, after] = way({ ...state, told: null }, given);
  return { step: next, state: after };
}

/* An address opened by itself, or a step chosen on the path: the state it is shown in must be one that can be. */
function opened(step, kept) {
  if (!ways[step]) return null;
  const state = { ...start(), ...(kept && kept.goal && kept.done && kept.said ? kept : {}) };
  const past = steps.indexOf(stepOf(step)) > 1;
  if (past || stepOf(step).id === 'connect') state.by = state.by || 'github';
  if (past && !ready(state)) Object.assign(state, { code: 'one', repo: REPO });
  if (past && state.cloud === null) state.cloud = true;
  if (step === 'mailed') state.mail = state.mail || MAIL;
  if (step === 'limit' && !over(state)) Object.assign(state, FRESH, { goal: 'mail', limit: LIMITS[0] });
  state.end = step === 'receipt' ? state.end || 'live' : null;
  if (['approve', 'watching', 'receipt'].includes(step) && state.end !== 'stopped') while (over(state)) state.limit += 10;
  if (state.from >= Math.min(needs(state), state.limit)) state.from = 0;
  return { step, state };
}

const api = { steps, subs, goals, AWAY, TOLD, REPOS, MAIL, mailOk, ready, rights, stepOf, MAY, LIMITS, start, find, goalOf, found, wordsOf, leg, checked, used, over, clock, at, sums, lasts, tokens, dollars, limitSays, act, opened };
if (typeof module !== 'undefined' && module.exports) module.exports = api;
else root.Journey = api;
})(this);
