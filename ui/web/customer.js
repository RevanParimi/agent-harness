/* The customer's journey, drawn: the path of steps on one side, and beside it the customer's screen, which works. On a
   phone the path is the page, and a screen opens as a page of its own.
   An address is `customer` or `customer?step=budget`. Every step is one in the browser's history and carries the state of
   the example (journey.js), so Back takes back a choice too. The page asks for nothing and sends nothing. */
(function () {
'use strict';
const J = Journey;
const { $, el, svg, button, segmented } = Parts;
const NARROW = matchMedia('(max-width:920px),(max-height:500px) and (max-width:1000px)');        // one thing at a time; the same words as in customer.css
const APP = 'Crumb & Co orders';

let now = { step: null, state: J.start() };                 // step null: the path alone, on a phone
let saying = false;                                          // the words for sending back are being written

/* ---------- small parts ---------- */

const add = (e, ...all) => { e.append(...all.filter(Boolean)); return e; };
const p = (cls, text) => el('p', cls, text);
const icon = (d, cls) => { const s = svg('svg', { viewBox: '0 0 24 24', class: 'ic ' + (cls || ''), 'aria-hidden': 'true' }); svg('path', { d }, s); return s; };
const NEXT = 'M9.5 6l6 6-6 6', TICK = 'M5 12.5l4.5 4.5L19 7.5', CROSS = 'M7 7l10 10M17 7L7 17', EYE = 'M3 12s3.5-6 9-6 9 6 9 6-3.5 6-9 6-9-6-9-6zM12 14.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z', WAIT = 'M12 7v5l3 2M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z';
/* a list whose marks mean something: done, never, now, to come */
function list(rows) {
  const ul = el('ul', 'marks');
  for (const [kind, text] of rows) {
    const li = el('li', kind);
    li.append(icon({ yes: TICK, no: CROSS, see: EYE, now: WAIT, todo: NEXT }[kind]), el('span', '', text));
    ul.append(li);
  }
  return ul;
}
const block = (title, ...inside) => add(el('div', 'block'), el('h3', '', title), ...inside);
const facts = rows => {
  const dl = el('dl', 'facts');
  for (const [name, value, more] of rows) {
    const d = el('div');
    dl.append(add(d, el('dt', '', name), add(el('dd', '', value), more && el('small', '', more))));
  }
  return dl;
};
const go = (name, given) => () => { const got = J.act(now.step, now.state, name, given); show(got.step, got.state); };
const main = (text, name, given) => button('main', text, go(name, given));
const quiet = (text, name, given) => button('quiet', text, typeof name === 'function' ? name : go(name, given));
/* not a part of the product: in the example, time passes at a tap */
const later = minutes => button('later', `Example: ${J.lasts(minutes)} later`, go('later'));

/* ---------- the customer's app as a map ----------
   Four parts and how an order goes through them. A finding, a change and its result are shown where they are. */
const PARTS = { shop: [54, 34, 'Shop'], order: [166, 34, 'Orders'], mail: [278, 34, 'Emails'], data: [166, 112, 'Database'] };
const LINKS = [['shop', 'order', 'M100 34H120'], ['order', 'mail', 'M212 34H232'], ['order', 'data', 'M166 58V88']];
function map(marks, label) {
  const s = svg('svg', { viewBox: '0 0 332 140', class: 'amap', role: 'img', 'aria-label': label });
  for (const [, to, d] of LINKS) svg('path', { d, class: 'link' + (marks[to] && marks[to].broken ? ' broken' : '') }, s);
  for (const id in PARTS) {
    const [x, y, name] = PARTS[id], m = marks[id] || {};
    svg('rect', { x: x - 46, y: y - 24, width: 92, height: 48, rx: 12, class: 'part ' + (m.kind || '') }, s);
    svg('text', { x, y: y + 5, 'text-anchor': 'middle' }, s).textContent = name;
    if (!m.text && !m.kind) continue;
    svg('circle', { cx: x + 42, cy: y - 22, r: 11, class: 'dot ' + m.kind }, s);
    if (m.kind === 'mended') svg('path', { d: `M${x + 37} ${y - 22}l3.6 3.6 6.4-7`, class: 'tick' }, s);
    else if (m.kind === 'change') svg('path', { d: `M${x + 37} ${y - 22}h10M${x + 42} ${y - 27}v10`, class: 'tick' }, s);
    else svg('text', { x: x + 42, y: y - 17, 'text-anchor': 'middle', class: 'n' }, s).textContent = m.text;
  }
  return s;
}
const partName = goal => PARTS[goal.part][2];
const mended = state => Object.fromEntries(J.goals.filter(g => state.done.includes(g.id)).map(g => [g.part, { kind: 'mended' }]));

/* ---------- the screens ----------
   Each gives { title, body, foot }. */
const screens = {
  signin: () => ({
    title: 'Look after your app without a developer',
    body: [p('lead', 'Connect the app you already have. It finds what is wrong, fixes it when you say so, and shows you the proof.'),
      block('Before you connect anything', list([['yes', 'It sees nothing of your app'], ['yes', 'No card, and no password to remember'], ['yes', 'You can leave, and nothing is left behind']])),
      block('What happens then', list([['todo', 'You connect the app, for reading only'], ['todo', 'It reads for about 6 minutes'], ['todo', 'You see what it found, and choose']]))],
    foot: [main('Continue with GitHub', 'github'), quiet('Continue with an email link', 'email')],
  }),

  connect: s => {
    const cloud = el('label', 'pick cloud' + (s.cloud ? ' on' : '')), box = el('input');
    box.type = 'checkbox';
    box.checked = s.cloud;
    box.onchange = () => { stay('cloud', box.checked); $('#screen .cloud input').focus({ preventScroll: true }); };
    add(cloud, add(el('span'), el('b', '', 'Railway'), el('small', '', s.cloud ? 'Where your app runs' : 'Where your app runs. You can add it later.')), box);
    const code = add(el('div', 'pick on'), add(el('span'), el('b', '', 'crumb-orders'), el('small', '', 'Your code, on GitHub')), icon(TICK));
    return {
      title: 'Connect your app',
      body: [code, cloud,
        block('What it may do now', list([['see', 'Read the code of this one repository'], ...(s.cloud ? [['see', 'Read errors and counts, and the names of settings, not their values']] : []),
          ['no', 'Change anything, anywhere'], ['no', 'See who your customers are, or what they ordered']])),
        p('fine', 'Reading uses at most 2M tokens, about $1. You can take these rights back at any time.')],
      foot: [main('Read my app', 'read')],
    };
  },

  reading: s => ({
    title: 'Reading your app',
    body: [p('lead', 'About 6 minutes. You can close this: a message comes when it is ready.'),
      list([['yes', 'Read 148 files'], ['yes', 'Found the parts: shop, orders, emails, database'], ['now', s.cloud ? 'Looking at the errors of the last 7 days' : 'Looking for what is missing'], ['todo', 'Putting what it found in order']]),
      p('fine', 'It only reads. Nothing in your app changes.')],
    foot: [later(6)],
  }),

  scan: s => {
    const found = J.found(s), marks = mended(s), rows = el('div', 'picks');
    rows.setAttribute('role', 'radiogroup');
    rows.setAttribute('aria-label', 'What it found');
    found.forEach((g, i) => {
      const on = g.id === s.goal;
      marks[g.part] = { text: i + 1, broken: g.id === 'mail', kind: g.id === 'mail' ? 'bad' : 'risk' };
      const row = el('label', 'pick find' + (on ? ' on' : '')), box = el('input');
      box.type = 'radio';
      box.name = 'finding';
      box.checked = on;
      box.onchange = () => { stay('pick', g.id); $('#screen input:checked').focus({ preventScroll: true }); };
      rows.append(add(row, el('i', g.id === 'mail' ? 'bad' : 'risk', i + 1), add(el('span'), el('b', '', g.title), el('small', '', g.seen)), box));
    });
    // the worst first, also in the title
    const care = n => `${['No', 'One', 'Two', 'Three'][n]} thing${n === 1 ? ' needs' : 's need'} care.`;
    const title = !found.length ? 'Nothing else stands out' : found[0].id === 'mail' ? `Orders come in, but their emails do not go out.${found.length > 1 ? ' ' + care(found.length - 1).replace(' thing', ' more thing') : ''}` : care(found.length);
    const said = found.map((g, i) => `${i + 1}, ${partName(g)}: ${g.title}`).join('. ');
    return {
      title,
      body: [map(marks, `Your app: the shop sends orders, orders send emails and go to the database. ${said}`), found.length ? rows : p('lead', 'It goes on watching, and tells you when something does.'),
        !s.cloud && add(el('div', 'hint'), p('', 'It read the code only. What fails while the app runs, it could not see.'), quiet('Connect Railway and look again', 'cloud', true))],
      foot: [found.length ? main('Start with this one', 'choose') : button('main', 'Start the example again', () => show('signin', J.start()))],
    };
  },

  goal: s => {
    const g = J.goalOf(s), box = el('textarea');
    box.value = J.wordsOf(s);
    box.rows = 3;
    box.id = 'words';
    box.oninput = () => { now.state = J.act('goal', now.state, 'words', box.value).state; keep(); };
    const label = el('label', '', 'Your goal, in your own words');
    label.htmlFor = 'words';
    return {
      title: 'What should it do?',
      body: [add(el('div', 'write'), label, box), block('It is done when', list(g.doneWhen.map(t => ['yes', t]))), block('It leaves alone', p('', g.leaves + '.'))],
      foot: [main('See what it takes', 'next')],
    };
  },

  budget: s => {
    const g = J.goalOf(s), [low, high] = g.guess;
    const seg = segmented(Object.fromEntries(J.LIMITS.map(n => [n, J.tokens(n)])), String(s.limit), n => { stay('limit', +n); $(`#screen [data-k="Limit:${n}"]`).focus({ preventScroll: true }); }, 'Limit');
    // its guess against the limit: the bar is the limit chosen, or the guess where that is more
    const top = Math.max(...J.LIMITS), bar = el('div', 'guess');
    const span = el('i'), line = el('u');
    span.style.left = low / top * 100 + '%';
    span.style.width = (high - low) / top * 100 + '%';
    line.style.left = s.limit / top * 100 + '%';
    bar.append(span, line);
    bar.setAttribute('role', 'img');
    bar.setAttribute('aria-label', `Its guess, ${low} to ${high} million tokens, against your limit of ${s.limit} million`);
    return {
      title: 'What may it use?',
      body: [add(el('div', 'say'), p('fine', 'Its guess for this goal'), p('big', `${low} to ${high}M tokens`), p('fine', `${J.dollars(low)} to ${J.dollars(high).replace('about ', '')}`)),
        add(el('div', 'block'), el('h3', '', 'Your limit'), seg, bar, p('told', J.limitSays(s))),
        block('What it may do from now', list([['yes', 'Change its own copy of your app'], ['no', 'Touch the live app: that needs your word']]))],
      foot: [main('Start', 'start')],
    };
  },

  working: s => {
    const g = J.goalOf(s), { kind, now: far, minutes } = J.leg(s);
    const doing = {
      first: [['yes', 'Wrote a test that fails today'], ['yes', `Changed ${g.files} files in its own copy`], ['now', 'Runs every check'], ['todo', 'A second agent reads the change']],
      limit: [['yes', 'The change is written'], ['yes', 'Most checks are done'], ['now', 'Runs the last checks'], ['todo', 'A second agent reads the change']],
      sent: [['yes', 'Read your words'], ['now', 'Changes its own copy'], ['todo', 'Runs every check again'], ['todo', 'A second agent reads what is new']],
    }[kind];
    return {
      title: { first: 'It is working', limit: 'It goes on where it stopped', sent: 'It works on your words' }[kind],
      body: [kind === 'sent' && add(el('blockquote'), p('', s.said.at(-1))),
        p('lead', 'It needs nothing from you. You can close this: a message comes when it is ready, or if it needs you.'),
        list(doing), meter(s, far)],
      foot: [later(minutes)],
    };
  },

  limit: s => ({
    asks: `It stopped at your limit, ${J.tokens(s.limit)}`,
    title: 'May it go on?',
    body: [list([['yes', 'The change is written and kept'], ['yes', 'The live app is as it was'], ['todo', 'Left: the last checks, and the second agent’s reading']]), meter(s, s.limit),
      p('fine', 'If it stops here, nothing goes live. You can take it up again later.')],
    foot: [main(`Allow up to ${J.tokens(s.limit + 10)}`, 'more'), quiet('Stop here', 'stop')],
  }),

  approve: s => {
    const g = J.goalOf(s);
    if (saying) {
      const box = el('textarea');
      box.rows = 4;
      box.id = 'words';
      const label = el('label', '', 'What should be different?');
      label.htmlFor = 'words';
      const send = button('main', 'Send it back', () => { saying = false; go('back', box.value.trim())(); });
      send.disabled = true;
      box.oninput = () => { send.disabled = !box.value.trim(); };
      return { title: 'Send it back', body: [add(el('div', 'write'), label, box), p('fine', 'It works on your words in its own copy, then asks you again. That uses about 2M tokens more. Nothing goes live.')],
        foot: [send, quiet('Not now', () => { saying = false; draw(true); })] };
    }
    return {
      asks: s.sent ? 'Changed as you asked. It waits for you.' : 'Ready. It waits for you.',
      title: J.wordsOf(s),
      body: [map({ [g.part]: { kind: 'change' } }, `What changes: ${partName(g)}. The other parts stay as they are.`),
        block('What changes', list([...s.said.map(t => ['yes', `Changed after your words: “${t}”`]), ...g.changes.map(t => ['yes', t])])),
        facts([['Risk', g.risk, g.why], ['Undo', 'One tap', 'The old version is back within 2 minutes.'],
          ['Checked', `${J.checked(s)[0]} checks passed`, `${J.checked(s)[1]} of them new. A second agent read the change.`], ['Used', `${J.tokens(J.used(s))} of ${J.tokens(s.limit)}`, J.dollars(J.used(s))]])],
      foot: [main(s.cloud ? 'Put it live' : 'Connect Railway and put it live', 'live'), quiet('Send it back', () => { saying = true; draw(true); })],
    };
  },

  watching: s => {
    const g = J.goalOf(s);
    return {
      title: `Live since ${J.at(s, 'watching')}`,
      body: [p('lead', 'It watches your app for 30 minutes. If something breaks, it puts the old version back and tells you.'),
        list([...g.live.map(t => ['yes', t]), ['now', 'Looks again every minute']])],
      foot: [later(30), quiet('Undo now', 'undo')],
    };
  },

  receipt: s => {
    const g = J.goalOf(s), live = s.end === 'live', rest = J.found({ ...s, done: live ? [...s.done, g.id] : s.done }).length;
    const asked = block('You asked', p('', J.wordsOf(s))), use = ['Used', `${J.tokens(J.used(s))} of ${J.tokens(s.limit)}`, `${J.dollars(J.used(s))}. The first scan is counted apart: at most 2M.`];
    const on = rest > 0 && main(live ? 'Choose what is next' : 'Back to what it found', 'again');
    if (!live) return {
      title: s.end === 'undone' ? 'Undone. Your app is as it was.' : 'Stopped at your limit. Nothing went live.',
      body: [asked, block('What is left of it', p('', s.end === 'undone' ? 'The change is kept in its own copy, if you want it again.' : 'The change so far is kept in its own copy. It can go on from there.')), facts([use, ['It may now', 'Read only', 'Its right to change your app has ended.']])],
      foot: s.end === 'stopped' ? [main(`Go on from ${J.tokens(s.limit)}`, 'on'), rest > 0 && quiet('Back to what it found', 'again')] : [on],
    };
    return {
      title: 'Done, and it works',
      body: [map({ ...mended(s), [g.part]: { kind: 'mended' } }, `${partName(g)}: mended`), add(el('div', 'say'), p('big', g.proof), p('fine', `Live since ${J.at(s, 'watching')}, watched for 30 minutes`)), asked,
        facts([['Checked', `${J.checked(s)[0]} checks passed`, 'A second agent read the change.'], use, ['It may now', 'Read only', 'Its right to put live ended with this change.']]),
        block('Not done', p('', g.left))],
      foot: [on || button('main', 'Start the example again', () => show('signin', J.start())), quiet('Undo this change', 'undo')],
    };
  },
};

/* tokens used against the limit, one bar */
function meter(s, n) {
  const m = el('div', 'meter'), bar = el('div', 'track'), i = el('i');
  i.style.width = Math.min(100, n / s.limit * 100) + '%';
  bar.append(i);
  return add(m, add(p(''), el('b', '', J.tokens(n)), ` of ${J.tokens(s.limit)} tokens used`), bar);
}

/* ---------- the screen, and the steps under it ---------- */

function drawScreen() {
  const box = $('#screen'), { asks, title, body, foot } = screens[now.step](now.state);
  const head = add(el('div', 'top'), svgLogo(), el('span', '', now.step === 'signin' ? 'Harness' : APP));
  const h2 = el('h2', '', title);
  h2.tabIndex = -1;
  const inside = add(el('div', 'in'), asks ? add(el('div', 'asks'), p('', asks), h2) : h2, ...body);
  inside.dataset.step = now.step;
  box.replaceChildren(head, inside, add(el('div', 'foot'), ...foot));
  const step = J.find(now.step);
  // the example's own words, on a phone only: beside the path they stand in the row
  if (step && step.ifNot && (step.decides || now.state.end === 'live')) inside.append(add(el('div', 'else'), el('b', '', notGoing(step)), p('', step.ifNot)));

  const at = J.steps.findIndex(s => s.id === (now.step === 'limit' ? 'working' : now.step)), here = J.steps[at];
  const move = (to, text, d) => {
    const b = button('', null, () => jump(to.id));
    b.append(icon(d));
    b.setAttribute('aria-label', text + (to ? ': ' + to.name : ''));
    b.disabled = !to;
    return b;
  };
  const all = button('all', 'The journey', () => jump(null));
  $('#walk').replaceChildren(all, el('span', '', here.n ? `Screen ${here.n} of ${J.sums(now.state).screens}` : 'In between'),
    move(J.steps[at - 1] || false, 'Earlier step', 'M14.5 5.5L8 12l6.5 6.5'), move(J.steps[at + 1] || false, 'Next step', 'M9.5 5.5L16 12l-6.5 6.5'));
}
function svgLogo() {
  const s = svg('svg', { viewBox: '0 0 30 30', class: 'logo', 'aria-hidden': 'true' });
  svg('path', { d: 'M5 25V9a4 4 0 0 1 8 0v12a4 4 0 0 0 8 0V5' }, s);
  return s;
}

/* what is told beside a step: the way off it, or after the last one what is still possible */
const notGoing = step => step.decides ? 'If not' : 'Afterwards';

/* ---------- the path ---------- */

const RIGHTS = { connect: 'May read', budget: 'May change its own copy', approve: 'May put this one change live', receipt: 'Back to reading' };

function drawPath() {
  const times = Object.fromEntries(J.clock(now.state).map(r => [r.id, r])), box = $('#path');
  const head = el('div', 'st head');
  head.append(el('span', 'time', 'Time'), add(el('span', 'rail'), el('b', '', 'Customer'), el('b', '', 'Harness')), el('span'), el('span', 'may', 'What it may do'));
  const ol = el('ol');
  for (const step of J.steps) {
    const { at, minutes } = times[step.id], on = now.step === step.id || (now.step === 'limit' && step.id === 'working');
    const li = el('li', `st ${step.who} m${step.may}` + (on ? ' on' : ''));
    const rail = el('span', 'rail');
    rail.append(step.who === 'you' ? el('i', '', step.n) : el('i'));
    const b = button('open', step.name, () => jump(step.id));
    b.dataset.step = step.id;
    if (on) b.setAttribute('aria-current', 'step');
    const what = add(el('div', 'what'), el('h2'), p('q', step.asks ? `“${step.asks}”` : step.what));
    what.firstChild.append(b, el('span', 'mins', J.lasts(minutes)));
    if (step.asks) what.append(add(p('decides', ''), el('b', '', step.decides ? 'Decides: ' : ''), step.decides || 'Nothing to decide.'));
    if (RIGHTS[step.id]) what.append(p('from', RIGHTS[step.id]));
    if (on && step.ifNot) what.append(add(p('ifnot', ''), el('b', '', notGoing(step) + ': '), step.ifNot));
    const may = add(el('span', 'may'), RIGHTS[step.id] && el('span', '', RIGHTS[step.id]), el('i'));
    li.append(el('span', 'time', at), rail, what, may);
    ol.append(li);
  }
  box.replaceChildren(head, ol);
}

const WHY = [
  ['It shows what it knows before it asks for anything.', 'The scan needs only the right to read. The customer sees that it understands the app before a goal or a limit comes up.'],
  ['A right is given at the step that needs it.', 'Reading at Connect, its own copy at Budget, the live app at Approve, for this one change. After that it can only read again.'],
  ['The limit comes after the goal.', 'A guess needs a goal to guess about. Before that a limit would be a number from nowhere.'],
  ['A person taps before anything goes live.', 'For the first change always. Later the customer may let small ones through by a rule.'],
];
const OPEN = [
  ['Who signs in first?', 'This path is for one person with a live app. A company would first add its team and its own rules, as one more screen after Connect.'],
  ['Who pays for the first scan?', 'Here the customer does, at most 2M tokens, said before it starts. The other way is a free first scan, which we pay for.'],
  ['Repository and cloud account together?', 'Here both on one screen, and the cloud can wait. Without it the worst finding of the example would stay unseen.'],
  ['When does the customer pay?', 'No screen asks for it yet. The likely place is Budget, before the start, once pricing is decided.'],
];
function drawWhy() {
  const part = (title, rows, cls) => {
    const s = el('div', 'reasons ' + cls), dl = el('dl');
    for (const [name, text] of rows) dl.append(add(el('div'), el('dt', '', name), el('dd', '', text)));
    return add(s, el('h2', '', title), dl);
  };
  $('#why').replaceChildren(part('Why in this order', WHY, 'order'), part('Still open, for you to choose', OPEN, 'open-now'));
}

/* ---------- where am I ---------- */

const WORDS = ['no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight'];
const word = n => WORDS[n] || String(n);

function draw(moved) {
  if (!now.step && !NARROW.matches) now.step = 'signin';
  const { you, alone, decisions, screens: many } = J.sums(now.state);
  const first = word(many);
  $('h1').textContent = `${first[0].toUpperCase() + first.slice(1)} screens and ${word(decisions)} decisions, from sign-in to a first change that is proven`;
  $('#sub').textContent = `An invented bakery with an ordering app. In this example the customer is needed for ${J.lasts(you)}, and the harness works ${J.lasts(alone)} alone. These times and figures are made up, not measured.`;
  document.body.classList.toggle('one', !!now.step);
  document.title = (now.step ? (J.find(now.step) || { name: 'At the limit' }).name + ' · ' : '') + 'The customer’s journey, an invented example';
  drawPath();
  if (now.step) {
    const top = $('#screen .in') ? $('#screen .in').scrollTop : 0;
    drawScreen();
    $('#screen .in').scrollTop = moved ? 0 : top;
    $('#note').textContent = 'Invented example. It works by tapping; nothing is sent.' + ((now.state.words || now.state.sent) && ['budget', 'working', 'approve', 'watching', 'receipt'].includes(now.step) ? ' Your own words are carried along; the change shown stays the example’s.' : '');
  }
}

const address = step => step ? '?step=' + step : location.pathname.slice(location.pathname.lastIndexOf('/') + 1);
const keep = () => history.replaceState({ ...history.state, state: now.state }, '');

/* another step: a new one in the history */
function show(step, state) {
  history.replaceState({ ...history.state, y: scrollY }, '');
  saying = false;
  now = { step, state };
  history.pushState({ state }, '', address(step));
  arrive(true);
}
/* a step chosen on the path or with the arrows, not reached by the screen's own button: shown in a state that can be */
const jump = step => show(step, step ? J.opened(step, now.state).state : now.state);
/* a choice on the same step: no new one */
function stay(name, given) {
  now.state = J.act(now.step, now.state, name, given).state;
  keep();
  draw(false);
}
function arrive(moved, y = 0) {
  draw(moved);
  if (NARROW.matches) scrollTo(0, y);
  if (moved) (now.step ? $('#screen h2') : $('h1')).focus({ preventScroll: true });
}

function read() {
  const step = new URLSearchParams(location.search).get('step'), kept = history.state && history.state.state;
  now = J.opened(step, kept) || { step: null, state: J.opened('goal', kept).state };
  saying = false;
}

function start() {
  history.scrollRestoration = 'manual';
  $('h1').tabIndex = -1;
  read();
  drawWhy();
  draw(true);
  addEventListener('popstate', e => { read(); arrive(true, (e.state && e.state.y) || 0); });
  NARROW.addEventListener('change', () => draw(false));
  $('#page').setAttribute('aria-busy', false);
  let width = innerWidth, again = 0;
  addEventListener('resize', () => { if (innerWidth !== width) { width = innerWidth; clearTimeout(again); again = setTimeout(Glass.glass, 250); } });
  document.fonts.load('500 14px F').catch(() => {}).then(() => requestAnimationFrame(() => setTimeout(Glass.glass, 0)));
}
document.addEventListener('DOMContentLoaded', start);
})();
