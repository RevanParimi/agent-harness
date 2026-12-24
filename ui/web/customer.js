/* The customer's journey, drawn: the path of steps on one side, and beside it the customer's screen, which works. On a
   phone the path is the page, and a screen opens as a page of its own.
   On a computer a screen can also be shown at full size, as the customer has it there (`&size=full`).
   An address is `customer` or `customer?step=budget`. Every step is one in the browser's history and carries the state of
   the example (journey.js), so Back takes back a choice too. The page asks for nothing and sends nothing. */
(function () {
'use strict';
const J = Journey;
const { $, el, svg, button, segmented } = Parts;
const NARROW = matchMedia('(max-width:920px),(max-height:500px) and (max-width:1000px)');        // one thing at a time; the same words as in customer.css
const APP = 'Crumb & Co orders';

let now = { step: null, state: J.start() };                 // step null: the path alone, on a phone
let era = 0;                                                 // one more each time the customer signs out: Back opens nothing from before it
let full = false;                                            // the screen at the size of a computer, without the path
const opened = new Set();                                    // the rights whose words are open
let adding = null;                                           // the list of the goal that gets one more line: 'more' or 'leave'

/* ---------- small parts ---------- */

const add = (e, ...all) => { e.append(...all.filter(Boolean)); return e; };
const p = (cls, text) => el('p', cls, text);
const icon = (d, cls) => { const s = svg('svg', { viewBox: '0 0 24 24', class: 'ic ' + (cls || ''), 'aria-hidden': 'true' }); svg('path', { d }, s); return s; };
const NEXT = 'M9.5 6l6 6-6 6', TICK = 'M5 12.5l4.5 4.5L19 7.5', CROSS = 'M7 7l10 10M17 7L7 17', EYE = 'M3 12s3.5-6 9-6 9 6 9 6-3.5 6-9 6-9-6-9-6zM12 14.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z', WAIT = 'M12 7v5l3 2M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z';
/* a list whose marks mean something: done, never, now, to come; a line can have a smaller one under it */
function list(rows) {
  const ul = el('ul', 'marks');
  for (const [kind, text, more] of rows) {
    const li = el('li', kind);
    li.append(icon({ yes: TICK, no: CROSS, see: EYE, now: WAIT, todo: NEXT }[kind]), add(el('span', '', text), more && el('small', '', more)));
    ul.append(li);
  }
  return ul;
}
const block = (title, ...inside) => add(el('div', 'block'), el('h3', '', title), ...inside);
const facts = rows => {
  const dl = el('dl', 'facts');
  for (const [name, value, more] of rows) {
    const d = el('div');
    dl.append(add(d, el('dt', '', name), add(typeof value === 'string' ? el('dd', '', value) : add(el('dd'), value), more && el('small', '', more))));
  }
  return dl;
};
/* a line that is written and not yet added belongs to the goal, whatever is tapped next */
function flush() {
  const line = $('#more'), name = adding;
  adding = null;
  if (name && line && line.value.trim()) { now.state = J.act('goal', now.state, name, [...now.state[name], line.value]).state; keep(); }          // in this step's own place in the history, so that Back has it
}
const go = (name, given) => () => {
  flush();
  const { step, state } = J.act(now.step, now.state, name, given);
  if (step !== now.step) return show(step, state);
  now.state = state;
  keep();
  draw(false);
  if (['empty', 'no-words'].includes(state.told)) $('#words').focus();
  else ($('#screen .told-once') || $('#screen h2')).focus({ preventScroll: true });
};
const main = (text, name, given) => button('main', text, go(name, given));
const quiet = (text, name, given) => button('quiet', text, typeof name === 'function' ? name : go(name, given));
/* not a part of the product: in the example, time passes at a tap */
const example = (text, name) => button('later', 'Example: ' + text, go(name));
const later = minutes => example(`${J.lasts(minutes)} later`, 'later');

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
const partsOf = goal => [goal.part, goal.also].filter(Boolean);
const mended = state => Object.fromEntries(J.goals.filter(g => state.done.includes(g.id)).map(g => [g.part, { kind: 'mended' }]));

/* ---------- signing in and connecting ---------- */

const off = b => { b.disabled = true; return b; };
/* what comes, in its order */
function then(rows) {
  const ol = el('ol', 'then');
  rows.forEach(([name, text], i) => ol.append(add(el('li'), el('i', '', i + 1), add(el('div'), el('b', '', name), p('', text)))));
  return ol;
}
/* one connection: to whom, what is connected, how it stands, and what one can do about it */
function link(to, name, text, how, more, stands) {
  const e = el('div', 'link-to ' + how), state = stands || { on: 'Connected', waits: 'Waits' }[how] || 'Not connected';
  const head = add(el('div', 'who'), el('span', '', to), add(el('span', 'how'), icon({ on: TICK, waits: WAIT }[how] || 'M7 12h10'), state));
  return add(e, head, el('b', '', name), p('', text), more);
}
/* what the customer can send to the one who decides */
function forOwner(s) {
  const words = `Hello, GitHub has asked you to let “Harness” read ${s.repo}. It can read that one repository and change nothing. The request is in your GitHub mail.`;
  const copy = quiet('Copy', async () => {
    try { await navigator.clipboard.writeText(words); copy.textContent = 'Copied'; } catch { copy.textContent = 'Not allowed here: select the words above'; }
  });
  copy.setAttribute('aria-live', 'polite');
  return add(el('details', 'ask'), add(el('summary'), el('span', '', 'What you could write to them'), icon('M6 9.5l6 6 6-6', 'more')), add(el('blockquote'), p('', words)), copy);
}
/* let into all of them: it asks which one is the app, and opens no other */
function which(s) {
  const box = el('div', 'which');
  box.setAttribute('role', 'radiogroup');
  box.setAttribute('aria-label', 'Which one is your app?');
  for (const name of J.REPOS) {
    const row = el('label'), dot = el('input');
    Object.assign(dot, { type: 'radio', name: 'repo', checked: s.repo === name });
    dot.onchange = go('repo', name);
    box.append(add(row, dot, el('span', '', name)));
  }
  return box;
}
/* A page that is not ours: whose it is stands at its top, its words on one side and what they mean here under them. */
const orElse = rows => add(el('details', 'or'), add(el('summary'), el('span', '', 'Example: what else can happen here'), icon('M6 9.5l6 6 6-6', 'more')),
  add(el('div'), ...rows.map(([name, text]) => button('later', text[0].toUpperCase() + text.slice(1), go(name)))));
function away(id) {
  const { at, title, pick, says, yes, or = [] } = J.AWAY[id], dl = el('dl', 'says');
  for (const [words, means] of says) dl.append(add(el('div'), el('dt', '', words), el('dd', '', means)));
  return {
    at, title,
    body: [p('lead', `You are at ${at} now. This page is theirs, so we only tell you what it says.`),
      pick && block('What you do there', then(pick.map(text => ['', text]))), block('What it says, and what that means', dl), orElse([...or, ['no', 'you go back without allowing it']])],
    foot: [example(yes, 'yes')],
  };
}
/* What it may do, in four groups. A right moves up when it is given, and back when it is taken. */
const WHEN = [['now', 'Now', EYE], ['connect', 'Once you connect it', NEXT], ['later', 'Later, only if you say so', WAIT], ['never', 'Never', CROSS]];
function rightsOf(s) {
  const all = J.rights(s), box = add(el('section', 'rights'), el('h3', 'title', 'What it may do'));
  for (const [when, name, mark] of WHEN) {
    const some = all.filter(r => r.when === when);
    if (!some.length && when !== 'now') continue;
    const group = add(el('div', 'when is-' + when), el('h4', '', name));
    if (!some.length) group.append(p('none', 'Nothing. It has not seen your app.'));
    for (const r of some) {
      const d = el('details'), head = el('summary');
      d.open = opened.has(r.id);
      d.ontoggle = () => opened[d.open ? 'add' : 'delete'](r.id);
      add(head, icon(mark), add(el('span'), r.name, r.by && when !== 'now' && el('small', '', when === 'connect' ? 'with ' + r.by : r.by)), icon('M6 9.5l6 6 6-6', 'more'));
      const dl = el('dl');
      for (const [k, v] of [['It can', r.can], ['It cannot', r.cannot], ['Good to know', r.know], ['Its name there', r.called], ['It ends', r.ends]]) if (v) dl.append(add(el('div'), el('dt', '', k), el('dd', '', v)));
      group.append(add(d, head, r.why ? p('because', r.why) : dl));
    }
    box.append(group);
  }
  return box;
}

/* ---------- giving it a goal ---------- */

/* the field for a goal in their own words, on home and on a screen of its own */
function field(s, name) {
  const box = el('textarea'), label = el('label', '', name);
  Object.assign(box, { id: 'words', rows: 3, maxLength: 600, value: s.typed, placeholder: 'For example: let customers choose when they pick up' });
  box.oninput = () => {
    now.state = J.act(now.step, now.state, 'typing', box.value).state;
    keep();
    if (now.step === 'home') $('#screen .foot .main').replaceWith(first(now.state));
  };
  label.htmlFor = 'words';
  return add(el('div', 'write'), label, box, nothing(s, box));
}
/* tapped with nothing written: the field says so itself */
function nothing(s, box) {
  if (!['empty', 'no-words'].includes(s.told)) return null;
  const wrong = p('wrong', J.TOLD[s.told]);
  wrong.id = 'wrong';
  wrong.setAttribute('role', 'status');
  box.setAttribute('aria-describedby', 'wrong');
  return wrong;
}
const give = text => button('main', text, () => go('write', $('#words').value)());
/* the one strong button of home while nothing is at work: what is written, else what is broken, else what waits */
function first(s) {
  const mail = J.open(s).some(g => g.id === 'mail'), at = s.kept.findIndex(k => k.goal === 'mail');
  if (s.typed.trim()) return give('Give it this goal');
  if (mail) return main({ undone: 'Say what was wrong with the emails', broke: 'See what broke' }[at < 0 ? '' : s.kept[at].fell] || 'Fix the order emails', ...(at < 0 ? ['pick', 'mail'] : ['wait', at]));
  if (!J.choices(s).length && s.kept.length) return main(s.kept[0].stopped || s.kept[0].fell ? 'Go on with the first one' : 'Open the first one', 'wait', 0);
  return give('Give it this goal');
}
const again = () => button('later', 'Example: start again', () => show('signin', J.start()));
/* words to try, folded away: the example's, not the product's */
const tries = () => add(el('details', 'or'), add(el('summary'), el('span', '', 'Example: words to try'), icon('M6 9.5l6 6 6-6', 'more')),
  add(el('div'), ...['Let customers choose when they pick up', 'Make it better'].map(t => button('later', `“${t}”`, go('write', t)))));

/* a list of the goal's that the customer can add to */
function growing(title, name, kind, rows, hint) {
  const own = now.state[name], ul = list(rows.map(t => [kind, t]));
  own.forEach((t, i) => {
    const drop = button('drop', null, () => { flush(); stay(name, now.state[name].filter((_, n) => n !== i)); $(`#screen [data-add=${name}]`).focus({ preventScroll: true }); });
    drop.append(icon(CROSS));
    drop.setAttribute('aria-label', 'Remove: ' + t);
    ul.append(add(el('li', kind + ' own'), icon(kind === 'yes' ? TICK : CROSS), el('span', '', t), drop));
  });
  const box = block(title, ul);
  if (adding !== name) {
    const more = quiet('Add one of your own', () => { flush(); adding = name; draw(false); $('#more').focus(); });
    more.dataset.add = name;
    if (own.length < 5) box.append(more);
    return box;
  }
  const form = el('form', 'adder'), text = el('input'), send = el('button', 'put', 'Add');
  Object.assign(text, { type: 'text', id: 'more', maxLength: 160, placeholder: hint });
  text.setAttribute('aria-label', title + ': one more');
  send.type = 'submit';
  form.onsubmit = e => {
    e.preventDefault();
    adding = null;
    stay(name, [...own, text.value]);
    $(`#screen [data-add=${name}]`).focus({ preventScroll: true });
  };
  return add(box, add(form, text, send));
}

/* ---------- home ---------- */

/* a row that opens something: a mark, a name, a line under it */
function opens(mark, name, text, way, given) {
  const b = button('pick find to', null, go(way, given));
  return add(b, mark, add(el('span'), el('b', '', name), text && el('small', '', text)), icon(NEXT));
}
const number = (g, n) => el('i', g.id === 'mail' ? 'bad' : 'risk', n);
const END = { live: [TICK, 'Live'], undone: ['M5 9h9a5 5 0 0 1 0 10h-3M5 9l4-4M5 9l4 4', 'Undone'], stopped: [CROSS, 'Stopped at its limit, work deleted'],
  dropped: [CROSS, 'Not put live, work deleted'], broke: ['M5 9h9a5 5 0 0 1 0 10h-3M5 9l4-4M5 9l4 4', 'Put back by itself'] };

/* a goal that waits for its start, or that stopped at its limit */
function waits(s, k, i, numbers) {
  const e = el('div', 'link-to'), work = k.stopped || k.fell, busy = work && s.stands, name = J.wordsOf(k), n = numbers[k.goal];
  const start = quiet(k.fell === 'undone' ? 'Say what was wrong' : k.fell ? 'See what broke' : k.stopped ? 'Go on with it' : s.stands ? 'Open' : 'Open and start', 'wait', i), drop = !work && quiet('Remove', 'drop', i);
  start.setAttribute('aria-label', start.textContent + ': ' + name);
  if (drop) drop.setAttribute('aria-label', 'Remove: ' + name);
  // what was paid for goes only after a second tap
  const gone = work && add(el('details', 'gone'), add(el('summary'), el('span', '', 'Delete this work'), icon('M6 9.5l6 6 6-6', 'more')),
    p('', `This deletes the change it wrote. The ${J.tokens(k.fell ? k.paid : k.limit)} tokens stay used.`), button('delete', 'Delete it now', go('drop', i)));
  return add(e, add(el('div', 'waiting'), n && number(J.goalOf(k), n), el('b', '', name)),
    p('', work ? `${k.fell === 'undone' ? 'Undone' : k.fell ? 'It broke, and the old version was put back' : `Stopped at ${J.tokens(k.limit)}`}. What it did is kept.${busy ? ' It can go on when the other goal is done.' : ''}` : `Not started. Its limit is ${J.tokens(k.limit)}.`),
    (drop || !busy) && add(el('div', 'row'), !busy && start, drop), gone);
}
/* the app: where it needs care, what is mended, and where it works now */
function theApp(s, all) {
  const marks = mended(s);
  all.forEach((g, i) => { marks[g.part] = { text: i + 1, broken: g.id === 'mail', kind: g.id === 'mail' ? 'bad' : 'risk' }; });
  if (s.stands) { const g = J.goalOf(s); for (const id of partsOf(g)) marks[id] = { kind: 'change', broken: g.id === 'mail' && s.stands !== 'watching' }; }
  const said = [s.stands && `It works on ${partName(J.goalOf(s))}`, ...all.map((g, i) => `${i + 1}, ${partName(g)}: ${g.title}`), ...J.goals.filter(g => s.done.includes(g.id)).map(g => `${partName(g)}: mended`)];
  return map(marks, 'Your app as a map. ' + said.filter(Boolean).join('. '));
}

/* ---------- the question ---------- */

/* today, and after the yes: the one thing to understand before anything else */
function turn(g, again) {
  const half = (cls, name, text) => add(el('div', cls), el('h3', '', name), p('', text));
  return again ? add(el('div', 'turn'), half('after', 'After your yes', g.after)) : add(el('div', 'turn'), half('today', 'Today', g.today), icon('M12 5v14M6 13l6 6 6-6'), half('after', 'After your yes', g.after));
}
/* why it went back: their words and what they are about, or what it found itself */
const wentBack = ({ text, about, it }) => add(el('blockquote'), it && p('fine', 'What broke'), p('', text), about.length > 0 && p('fine', 'About: ' + about.join('. ')));
/* asked a second time: what went back, and what it did about it */
function whatIsNew(s) {
  const { text, about, it } = s.said.at(-1), e = el('div', 'new');
  return add(e, add(el('div'), el('h3', '', it ? 'It broke' : 'You said'), long(p('', text)), about.length > 0 && p('fine', 'About: ' + about.join('. '))),
    add(el('div'), el('h3', '', 'Now'), it ? p('', J.goalOf(s).mended) : p('stands-for', 'Example: here it says in a sentence or two what it did about your words.')));
}
/* the customer's own words, when they are many: three lines, and the rest at a tap */
function long(e) {
  if (e.textContent.length < 120) return e;
  e.classList.add('cut');
  const more = button('all-of-it', 'Show all', () => { const cut = e.classList.toggle('cut'); more.textContent = cut ? 'Show all' : 'Show less'; more.setAttribute('aria-expanded', !cut); });
  more.setAttribute('aria-expanded', false);
  const both = document.createDocumentFragment();
  both.append(e, more);
  return both;
}
/* how much can go wrong, in three bars and a word */
function level(word) {
  const e = el('span', 'level'), bars = el('i'), n = { Low: 1, Medium: 2, High: 3 }[word];
  bars.setAttribute('aria-hidden', 'true');
  for (let i = 0; i < 3; i++) bars.append(el('b', i < n ? 'on' : ''));
  return add(e, word, bars);
}
/* the files, for who reads code: folded away */
function files(g) {
  const ul = el('ul', 'files');
  for (const [name, more, less] of g.files) ul.append(add(el('li'), el('span', '', name), el('small', '', [more && `${more} new`, less && `${less} gone`].filter(Boolean).join(', '))));
  return add(el('details', 'gone'), add(el('summary'), el('span', '', `For a developer: the ${g.files.length} files`), icon('M6 9.5l6 6 6-6', 'more')), p('fine', 'Lines that are new, and lines that are gone.'), ul);
}

/* ---------- the screens ----------
   Each gives { title, body, foot }; side: what stands beside the body on a computer, and under it on a phone. */
const screens = {
  signin: () => ({
    title: 'Look after your app without a developer',
    body: [p('lead', 'Connect the app you already have. It finds what is wrong, fixes it when you say so, and shows you the proof.'),
      block('Before you connect anything', list([['yes', 'It sees nothing of your app'], ['yes', 'No card, and no password to remember'], ['yes', 'Signing in gives it your name and email address, not your code']]))],
    side: [block('What you get: your app as a map, and what is wrong with it', add(el('div', 'taste'), map({ mail: { text: 1, broken: true, kind: 'bad' }, data: { text: 2, kind: 'risk' }, shop: { text: 3, kind: 'risk' } }, 'An example of such a map: four parts of an app, with three findings on them'),
        p('fine', 'An example: orders come in, but their emails do not go out.'))),
      block('How you get there', then([['Connect', 'You let it read your app. It can change nothing.'], ['It reads', 'About 6 minutes. You can close the page.'], ['You choose', 'It shows what is wrong. You say what comes first, and what it may use.']]))],
    foot: [main('Continue with GitHub', 'github'), quiet('Continue with an email link', 'email')],
  }),

  'github-in': () => away('github-in'),

  email: s => {
    const box = el('input'), label = el('label', '', 'Your email address');
    Object.assign(box, { type: 'email', id: 'words', autocomplete: 'email', placeholder: J.MAIL, value: s.mail || '' });
    box.setAttribute('inputmode', 'email');
    label.htmlFor = 'words';
    const form = el('form', 'write');
    form.noValidate = true;                    // the page says it itself, in its own words
    form.onsubmit = e => {
      e.preventDefault();
      const typed = box.value;
      go('send', typed)();
      if (now.step === 'email') { const again = $('#words'); again.value = typed; again.setAttribute('aria-invalid', 'true'); again.setAttribute('aria-describedby', 'told'); again.focus(); }
    };
    form.id = 'mailform';
    const send = el('button', 'main', 'Send me the link');
    send.type = 'submit';
    send.setAttribute('form', 'mailform');
    return {
      title: 'Sign in with a link',
      body: [add(form, label, box), p('fine', 'We send you a link that signs you in. There is no password. Your code still comes from GitHub: you connect that next.')],
      foot: [send, quiet('Continue with GitHub instead', () => show('github-in', { ...now.state, told: null }))],
    };
  },

  mailed: s => ({
    title: 'Look in your mail',
    body: [p('lead', `We sent a link to ${s.mail}. It works once, for 15 minutes.`), p('fine', 'Nothing there after a minute? Look in the spam folder, or send it again.'),
      add(el('div', 'row'), quiet('Send it again', 'again'), quiet('Use another address', 'other')), orElse([['old', 'the link is too old']])],
    foot: [example('you open the link', 'open')],
  }),

  connect: s => {
    const ready = J.ready(s), left = !ready ? 'code' : !s.cloud ? 'cloud' : null;
    const code = s.code === 'asked' ? link('GitHub', s.repo, 'Waits for its owner, whom GitHub has asked. You can close this page: we email you when they answer.', 'waits', add(el('div'), forOwner(s), quiet('Choose another repository', 'code')))
      : s.code === 'all' && !s.repo ? link('GitHub', 'All your repositories', 'It needs only one. Which one is your app?', 'waits', which(s), 'Choose one')
      : s.code === 'all' ? link('GitHub', s.repo, 'Your code. GitHub would also let it into your other repositories.', 'on', add(el('div', 'row'), quiet('Let it into one only', 'code'), quiet('Disconnect GitHub', 'offCode')))
      : s.code ? link('GitHub', s.repo, 'Your code, this one repository', 'on', quiet('Disconnect GitHub', 'offCode'))
      : link('GitHub', 'Your code', 'It is kept there in a folder called a repository. GitHub opens next: choose “Only select repositories”, then the one with your app. The others stay shut.', '');
    const cloud = s.cloud ? link('Railway', J.REPOS[0], 'Your live app, this one project', 'on', quiet('Disconnect Railway', 'offCloud'))
      : link('Railway', 'Your live app', left === 'cloud' ? 'What fails while it runs. Railway opens next: pick this one project, and no other.' : 'What fails while it runs. You can add it after your code.', '');
    return {
      title: { code: 'Connect your app', cloud: 'Now the place where it runs', null: 'It can read your app' }[left],
      body: [p('lead', 'It only reads. It cannot change or break your app. Any change needs your yes, later.'), add(el('div', 'links'), code, cloud),
        left === 'cloud' && p('fine', 'Your app runs somewhere else? Only Railway can be connected so far. It can read the code alone.'),
        ready && p('fine', 'The first reading costs you nothing.')],
      side: [rightsOf(s)],
      foot: s.code === 'asked' ? [example('the owner says yes', 'owner')]
        : s.code === 'all' && !s.repo ? [off(main('Choose your app first', 'read'))]
        : left === 'code' ? [main('Choose a repository at GitHub', 'code')]
        : left === 'cloud' ? [main('Connect Railway', 'cloud'), quiet('Read the code alone', 'read')] : [main('Read my app', 'read')],
    };
  },

  account: s => ({
    title: 'Your account',
    body: [facts([s.by === 'email' ? ['Signed in', s.mail || J.MAIL, 'With a link by email. We keep this address and nothing else about you.'] : ['Signed in', 'With GitHub', 'We keep your name and email address, and nothing else about you.'],
      ['It may now', J.ready(s) || s.cloud ? 'Read only' : 'Nothing', [J.ready(s) && s.repo + ' at GitHub', s.cloud && 'one project at Railway'].filter(Boolean).join(', ') || 'Nothing is connected.']]),
      quiet('Sign out', 'out'),
      add(el('details', 'gone'), add(el('summary'), el('span', '', 'Delete my account'), icon('M6 9.5l6 6 6-6', 'more')),
        p('', 'This deletes your name and email address, both connections and everything it has read. Your app stays as it is. It cannot be taken back.'), button('delete', 'Delete it now', go('gone')))],
    foot: [main('Back to your app', 'back')],
  }),

  'github-code': () => away('github-code'),
  railway: () => away('railway'),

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
        !s.cloud && add(el('div', 'hint'), p('', 'It read the code only. What fails while the app runs, it could not see.'), quiet('Connect Railway and look again', 'cloud'))],
      foot: found.length ? [main('Start with this one', 'choose'), J.choices(s).some(g => g.own) && quiet('Something else first', 'own')] : [main('To your app', 'home')],
    };
  },

  own: s => ({
    title: 'What should it do?',
    body: [field(s, 'Say it in your own words'), p('fine', 'One goal at a time works best. If something is not clear, it asks you one question before it plans anything.'), tries()],
    foot: [give('Go on')],
  }),

  ask: s => !J.choices(s).length ? {
    title: 'The example ends here',
    body: [add(el('blockquote'), p('', s.typed)), p('lead', 'It knows four goals, and all of them are taken. A real one would read your words, or ask you one question about them.')],
    foot: [main('Back to your app', 'home'), again()],
  } : ({
    title: 'One question first',
    body: [add(el('blockquote'), p('', s.typed)), p('lead', 'It could not tell from this what to work on. What should be true when it is done?'),
      add(el('div', 'picks'), ...J.choices(s).map(g => add(button('pick to', null, go('pick', g.id)), add(el('span'), el('b', '', J.WISH[g.id])), icon(NEXT))))],
    foot: [quiet('None of these: say it in other words', 'own')],
  }),

  goal: s => {
    const g = J.goalOf(s), box = el('textarea');
    box.value = J.wordsOf(s);
    box.rows = 3;
    box.id = 'words';
    box.maxLength = 600;
    box.oninput = () => { now.state = J.act('goal', now.state, 'words', box.value).state; keep(); };
    const label = el('label', '', 'Your goal, in your own words');
    label.htmlFor = 'words';
    return {
      title: s.wrote || s.words || g.own ? 'Did it understand you?' : 'What should it do?',
      body: [s.wrote && p('fine', `You wrote “${s.wrote}” and chose “${J.WISH[g.id]}”. So the goal could say:`), add(el('div', 'write'), label, box), block(g.own ? 'How it is today' : 'What it saw', p('', g.seen))],
      side: [growing('It is done when', 'more', 'yes', g.doneWhen, 'I see it on my own phone'), growing('It leaves alone', 'leave', 'no', g.leaves.split(/, | and /).map(t => t[0].toUpperCase() + t.slice(1)), 'The words on the order page')],
      foot: [main('See what it takes', 'next')],
    };
  },

  budget: s => {
    const g = J.goalOf(s), [low, high] = g.guess;
    const room = Object.fromEntries(J.limits(s)), [from, to] = J.hours(s), can = J.fits(s), ahead = can && J.ahead(s);
    const seg = segmented(Object.fromEntries(J.LIMITS.map(n => [n, J.tokens(n)])), String(s.limit), n => { stay('limit', +n); $(`#screen [data-k="Limit:${n}"]`).focus({ preventScroll: true }); }, 'Limit');
    for (const b of seg.children) b.disabled = !room[b.dataset.k.slice(6)];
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
      body: [p('for-goal', `“${J.wordsOf(s)}”`), add(el('div', 'say'), p('fine', 'Its guess for this goal'), p('big', `${low} to ${high}M tokens`), p('fine', `${J.dollars(low).replace('about', 'About')} to ${J.dollars(high).replace('about ', '')}, and ${from} to ${to} hours of work`)),
        add(el('div', 'block'), el('h3', '', 'Your limit for this goal'), seg, bar, p('told', J.limitSays(s))),
        block('Your limit for this month', month(s, ahead), ahead.past && p('told', 'Both goals together could pass your month. It checks again before this one starts.'))],
      side: [block('It stops and asks you', list([['now', `When it reaches ${J.tokens(s.limit)}`], ['now', 'When it would have to touch something it leaves alone'], ['now', 'When a check fails three times']])),
        s.more.length > 0 && block('Done only when also, as you asked', list(s.more.map(t => ['yes', t]))),
        block('It leaves alone', list([g.leaves, ...s.leave].map(t => ['no', t]))),
        block('What it may do once you start', list([['yes', 'Change its own copy of your app'], ['no', 'Touch the live app: that needs your word']]))],
      foot: [can || s.under ? main(s.under ? 'Put it next' : 'Start', 'start') : off(main('Start', 'start')), !s.under && quiet('Keep it for later', 'keep')],
    };
  },

  working: s => {
    const g = J.goalOf(s), { kind, now: far, minutes } = J.leg(s);
    const doing = {
      first: [['yes', 'Wrote a test that fails today'], ['yes', `Changed ${g.files.length} files in its own copy`], ['now', 'Runs every check'], ['todo', 'A second agent reads the change']],
      limit: [['yes', 'The change is written'], ['yes', 'Most checks are done'], ['now', 'Runs the last checks'], ['todo', 'A second agent reads the change']],
      sent: [['yes', s.said.length && s.said.at(-1).it ? 'Found why it broke' : 'Read your words'], ['now', 'Changes its own copy'], ['todo', 'Runs every check again'], ['todo', 'A second agent reads what is new']],
      again: [['yes', 'The change is written'], ['yes', 'An older change was undone'], ['now', 'Runs every check on the version that is live now']],
    }[kind];
    return {
      title: { first: 'It is working', limit: 'It goes on where it stopped', sent: s.said.length && s.said.at(-1).it ? 'It puts that right' : 'It works on your words', again: 'It checks its change once more' }[kind],
      body: [kind === 'sent' && wentBack(s.said.at(-1)),
        p('lead', 'It needs nothing from you. You can close this: a message comes when it is ready, or if it needs you.'),
        list(doing), meter(s, far)],
      foot: [later(minutes)],
    };
  },

  limit: s => ({
    asks: `It stopped at your limit, ${J.tokens(s.limit)}`,
    title: 'May it go on?',
    body: [add(el('blockquote'), p('', J.wordsOf(s))), list([['yes', 'The change is written and kept'], ['yes', 'The live app is as it was'], ['todo', 'Left: the last checks, and the second agent’s reading']]), meter(s, s.limit),
      p('fine', J.raised(s) > s.limit ? 'If it stops here, nothing goes live. You can take it up again later.' : `Your limit for the month is used up: ${J.tokens(J.left(s))} left of ${J.tokens(J.MONTH)}, and this goal has them. Stop here, and take it up again next month.`)],
    foot: J.raised(s) > s.limit ? [main(`Allow up to ${J.tokens(J.raised(s))}`, 'more'), quiet('Stop here', 'stop')] : [main('Stop here', 'stop')],
  }),

  approve: s => {
    const g = J.goalOf(s);
    return {
      asks: s.sent ? s.said.at(-1).it ? 'Put right. It waits for you.' : 'Changed as you asked. It waits for you.' : 'Ready. It waits for you.',
      title: J.wordsOf(s),
      body: [s.sent > 0 && whatIsNew(s), turn(g, s.sent > 0),
        facts([['Risk', level(g.risk), (s.said.some(w => w.it) ? 'It broke once. That case is a check of its own now. ' : '') + `${g.why} At worst: ${g.worst[0].toLowerCase()}${g.worst.slice(1)}`],
          ['Undo', 'One tap for 30 minutes', `After that GitHub asks you first. Takes 2 minutes. ${g.stays}`],
          ['Cost', `${J.tokens(J.used(s))} of ${J.tokens(s.limit)} tokens`, `${J.dollars(J.used(s)).replace('about', 'About')}. Going live uses nothing more. ${g.bill}`]]),
        p('fine', 'It waits as long as you like. If your app changes meanwhile, every check runs again before you can put this live.')],
      side: [block('What it changed', map(Object.fromEntries(partsOf(g).map(id => [id, { kind: 'change' }])), `What changes: ${partsOf(g).map(id => PARTS[id][2]).join(' and ')}. The other parts stay as they are.`),
          list(J.changed(s).filter((t, i) => i !== s.sent - 1).map(t => ['yes', t]))),
        block('Proved on its own copy', list([...(s.sent ? [['yes', s.said.at(-1).it ? 'What broke is now a check of its own' : 'What you sent back is now a check of its own', 'It failed before, and passes now']] : []), ...g.doneWhen.map((t, i) => ['yes', t, g.proved[i]]), ...s.more.map(t => ['yes', t, 'Also checked, as you asked']),
          ['yes', `${J.checked(s)[0]} checks passed, ${J.checked(s)[1]} of them new`, 'A second agent, which did not write it, read the change']])),
        block('Left alone', list([g.leaves, ...s.leave].map(t => ['no', t]))),
        block('After your yes', then([...(s.cloud ? [] : [['Railway asks you', 'It has to see your live app. Without that nobody would notice if something breaks.']]), ['GitHub asks you', `Pick only ${J.REPOS[0]} there. GitHub then lets it change anything in it. We use that for this change alone, and take it off 30 minutes after it is live.`], ['It goes live', 'In about 2 minutes. Nobody has to stop ordering.'], ['It watches for 30 minutes', 'If something breaks, it puts the old version back by itself and tells you.']])),
        files(g)],
      foot: [p('fine next', s.cloud ? 'Next, GitHub asks for your yes.' : 'Next, Railway asks for your yes, and then GitHub.'), main(s.cloud ? 'Put it live' : 'Connect Railway first', 'live'), quiet(s.note ? 'Go on with what you wrote' : 'Send it back', 'back')],
    };
  },

  sendback: s => {
    const box = el('textarea'), label = el('label', '', s.end ? 'What was wrong?' : 'What should be different?'), picks = el('div', 'picks');
    Object.assign(box, { id: 'words', rows: 3, maxLength: 600, value: s.note, placeholder: 'One sentence is enough' });
    label.htmlFor = 'words';
    box.oninput = () => { now.state = J.act('sendback', now.state, 'typing', box.value).state; keep(); };
    J.changed(s).forEach((t, i) => {
      const row = el('label', 'pick tick' + (s.about.includes(i) ? ' on' : '')), tick = el('input');
      Object.assign(tick, { type: 'checkbox', checked: s.about.includes(i) });
      tick.onchange = () => { stay('about', i); document.querySelectorAll('#screen .tick input')[i].focus({ preventScroll: true }); };
      picks.append(add(row, add(el('span'), el('b', '', t)), tick));
    });
    return {
      title: s.end ? 'Say what was wrong' : 'Send it back',
      body: [add(el('div', 'write'), label, box, nothing(s, box)), block('Is it about one of these? You can leave this out.', picks),
        p('fine', `It works on your words in its own copy, then asks you again. ${J.backSays(s)} Nothing goes live.`),
        !s.end && add(el('details', 'gone'), add(el('summary'), el('span', '', 'Or drop this change'), icon('M6 9.5l6 6 6-6', 'more')),
          p('', `This deletes the change. Your app stays as it is, and the ${J.tokens(J.used(s))} tokens stay used. You can give it the same goal again.`), button('delete', 'Delete the change', go('drop')))],
      foot: [button('main', 'Send it back', () => go('send', $('#words').value)()), quiet('Not now', 'not')],
    };
  },

  undoing: state => {
    const s = J.shown(state), newer = J.newer(state), testing = newer && !state.tested;
    return {
      title: testing ? 'First it tests your app without this change' : 'Putting the old version back',
      body: [p('lead', testing ? 'About 10 minutes, on its own copy. Nothing in your live app has changed yet. You can close this: a message comes.' : 'About 2 minutes. Until then your customers still see the new one. You can close this: a message comes when it is done.'), add(el('blockquote'), p('', J.wordsOf(s))),
        list([...(newer ? [[testing ? 'now' : 'yes', testing ? 'Tests your app without this change' : 'Your app works without this change']] : []), [testing ? 'todo' : 'now', 'Puts the old version back'], ...(s.cloud === false ? [] : [['todo', 'Looks whether the shop answers']])]),
        orElse([['fails', testing ? 'a newer change needs this one' : 'the old version does not start']])],
      foot: [later(testing ? 10 : 2)],
    };
  },

  'github-live': () => away('github-live'),
  'github-undo': () => away('github-undo'),

  watching: s => {
    const g = J.goalOf(s);
    return {
      title: `Live since ${J.at(s, 'watching')}`,
      body: [p('lead', 'It watches your app for 30 minutes. If something breaks, it puts the old version back and tells you.'),
        list([...g.live.map(t => ['yes', t]), ['now', 'Looks again every minute']]),
        p('fine', `Until ${J.at(s, 'receipt')} one tap takes it back, in about 2 minutes. After that GitHub asks you first.`), orElse([['broke', 'something breaks after 4 minutes']])],
      foot: [later(30), quiet('Undo now', 'undo')],
    };
  },

  receipt: state => {
    const s = J.shown(state), past = state.look != null, g = J.goalOf(s), live = s.end === 'live';
    const asked = block('You asked', p('', J.wordsOf(s))), use = ['Used', `${J.tokens(J.used(s))} of ${J.tokens(s.limit)} tokens`, `${J.dollars(J.used(s)).replace('about', 'About')}. The first scan is not in it: it cost you nothing.`];
    const may = words => !past && ['It may now', 'Read only', words], back = text => main(past ? 'Back' : text, 'home');
    // what did not stay live: what it is now, and what is left of the work
    const rest = J.asBefore(state) ? 'Your app is as it was.' : 'Everything else it did stays live.', after = J.sequel(state), kept = state.kept.some(k => k.goal === s.goal && k.fell);
    const waiting = kept ? 'The change is kept, and waits for you on your home page.' : 'You can give it the same goal again.';
    const gone = {
      undone: { title: `Undone. ${rest}`, now: g.returns, left: past ? waiting : 'The change is kept in its own copy. If you say what was wrong, it goes on from there, now or later.' },
      broke: { title: 'Something broke, so it put the old version back', now: `${g.fault} Four minutes after it went live it had put the old version back. ${g.returns}`,
        left: past ? waiting : `The change is kept in its own copy. It knows why it broke and can put that right. ${J.backSays(s)} Then it asks you again.` },
      dropped: { title: 'Not put live. Your app stayed as it was.', left: 'Nothing: you deleted the change. You can give it the same goal again.' },
      stopped: { title: 'Stopped at your limit. Nothing went live.', left: past ? 'Nothing: you deleted the change it wrote.' : 'The change so far is kept in its own copy. It can go on from there.' },
    }[s.end];
    if (after) return {
      title: `${{ broke: 'Put back', undone: 'Undone', dropped: 'Not put live', stopped: 'Stopped' }[s.end]} on ${s.day}. ${!after.live ? { approve: 'It was changed, and waits for you.', limit: 'It stopped at your limit, and waits for you.' }[after.stands] || 'It is being worked on again.' : after.since ? `Live since ${after.since}.` : 'It is live now.'}`,
      body: [asked, block('What came after', p('', after.live ? 'It was worked on once more after this, and then went live.' : 'The same goal was taken up again. Nothing of it is live.')), facts([use])],
      foot: [back('Back'), after.at != null && quiet('See the one that is live', 'newer')],
    };
    if (!live) return {
      title: gone.title,
      body: [s.end === 'undone' && list([['yes', 'The old version is back'], ...(s.cloud === false ? [] : [['yes', 'The shop answers']])]), asked, gone.now && block(s.end === 'broke' ? 'What happened' : 'What that means', p('', gone.now)), block('What is left of it', p('', gone.left)), facts([use, may('Its right to change your app has ended.')].filter(Boolean))],
      foot: past ? [back('Back')] : { stopped: [main(`Go on from ${J.tokens(s.limit)}`, 'on'), quiet('Back to your app', 'home')], broke: [main('Let it put that right', 'retry'), quiet('Back to your app', 'home')],
        undone: [main('Say what was wrong', 'wrong'), quiet('Back to your app', 'home')] }[s.end],
    };
    return {
      title: 'Done, and it works',
      body: [map({ ...mended(s), [g.part]: { kind: 'mended' } }, `${partName(g)}: mended`), add(el('div', 'say'), p('big', g.proof), p('fine', `Live since ${past ? s.day : J.at(s, 'watching')}, watched for 30 minutes`)), asked,
        facts([['Checked', `${J.checked(s)[0]} checks passed`, 'A second agent read the change.'], use, may('Its right to put live ended with this change.')].filter(Boolean)),
        block('Not done', p('', g.left))],
      foot: [back('Choose what is next'), quiet('Undo this change', 'undo')],
    };
  },

  undo: state => {
    const s = J.shown(state), g = J.goalOf(s), { others, watches } = J.undoSays(state);
    return {
      title: 'Undo this change?',
      body: [add(el('blockquote'), p('', J.wordsOf(s))),
        facts([['What happens', g.returns], ['Stays', g.stays], ['Takes', J.newer(state) ? 'About 12 minutes' : 'About 2 minutes', `From your yes at GitHub${J.newer(state) ? ', the test first' : ''}. It uses no tokens.`]]),
        others && p('', others),
        p('fine', `The right to write ended 30 minutes after this went live, so GitHub asks you again: pick only ${J.REPOS[0]} there.${watches ? ' Then it checks that the shop answers.' : ' Railway is not connected, so it cannot see whether your app runs after that. Look at it yourself.'}`)],
      foot: [main('Undo it at GitHub', 'yes'), quiet('Leave it live', 'not')],
    };
  },

  home: s => {
    const { asks, title } = J.homeSays(s), all = J.open(s), numbers = Object.fromEntries(all.map((g, i) => [g.id, i + 1])), free = all.filter(g => J.found(s).includes(g)), broken = free.filter(g => g.id === 'mail'), care = free.filter(g => g.id !== 'mail');
    const more = J.choices(s).length > 0, live = J.liveSays(s), fault = broken.length > 0 && block('Broken now', add(el('div', 'picks'), ...broken.map(g => opens(number(g, numbers[g.id]), g.title, g.seen, 'pick', g.id)))), leg = s.stands === 'working' && J.leg(s);
    const under = {
      approve: () => [p('lead', 'Nothing goes live until you have looked at it.')],
      limit: () => [add(el('blockquote'), p('', J.wordsOf(s))), p('lead', 'The change so far is kept. The live app is as it was.')],
      working: () => [add(el('blockquote'), p('', J.wordsOf(s))), meter(s, leg.now), p('lead', 'This goal needs nothing from you. A message comes when it is ready, or if it needs you.')],
      watching: () => [add(el('blockquote'), p('', J.wordsOf(s))), p('lead', 'If something breaks, it puts the old version back and tells you.')],
    }[s.stands];
    // what is broken comes first of what waits; and it stands under the field, but before it when it is about what is broken now
    const waiting = s.kept.length > 0 && block(s.stands ? 'Next, when you start it' : s.kept.some(k => k.stopped || k.fell) ? 'Waits for you' : 'Waits for your start', add(el('div', 'links'), ...s.kept.map((k, i) => [k, i]).sort((a, b) => (b[0].goal === 'mail') - (a[0].goal === 'mail')).map(([k, i]) => waits(s, k, i, numbers))));
    const soon = !s.stands && s.kept.some(k => k.goal === 'mail' && k.fell);
    return {
      asks, title,
      // what is broken stands first; but a question about a goal keeps that goal's own lines beside it
      body: [...(asks ? [...under(), fault] : under ? [fault, ...under()] : [fault, soon && waiting, field(s, 'What should it do next?'), more && tries()]),
        !soon && waiting,
        under && more && add(el('div', 'row'), quiet('Write the next goal', 'new')), !under && !more && again()],
      side: [add(el('div', 'app'), theApp(s, all), live && p('live', live)),
        care.length > 0 && block('Could be better', add(el('div', 'picks'), ...care.map(g => opens(number(g, numbers[g.id]), g.title, null, 'pick', g.id)))),
        s.cloud === false && add(el('div', 'hint'), p('', 'It read the code only. What fails while the app runs, it cannot see.'), quiet('Connect Railway', 'cloud')),
        block('This month', month(s), J.monthSays(s) && p('told', J.monthSays(s))),
        block('What it did', s.log.length ? add(el('div', 'did'), ...s.log.map((e, i) => opens(icon(END[e.end][0], e.end), J.wordsOf(e), `${END[e.end][1]}, ${e.day}. ${e.paid ? `${J.tokens(e.used - e.paid)} tokens more, ${J.tokens(e.used)} in all` : `${J.tokens(e.used)} tokens`}`, 'look', i)).reverse()) : p('', J.didSays(s)))],
      foot: s.stands ? [main({ approve: 'Look at the change', limit: 'See what is left', working: 'See how far it is', watching: 'See what it watches' }[s.stands], 'open'), leg ? later(Math.ceil(leg.minutes * .4)) : s.stands === 'watching' && later(30)].filter(Boolean)
        : [first(s)],
    };
  },
};

/* the month against its limit: what is used, and in a lighter tone what may still come */
function month(s, ahead) {
  const n = J.monthUsed(s), m = el('div', 'meter'), bar = el('div', 'track'), part = (cls, v) => { const i = el('i', cls); i.style.width = Math.min(100, v / J.MONTH * 100) + '%'; return i; };
  bar.append(part('', n));
  if (ahead) bar.append(part('may', ahead.most - n));
  return add(m, add(p(''), el('b', '', J.tokens(n)), ` of ${J.tokens(J.MONTH)} tokens used`, ahead ? `, up to ${J.tokens(ahead.most)} with ${ahead.both ? 'both goals' : 'this goal'}` : ''), bar);
}

/* tokens used against the limit, one bar */
function meter(s, n) {
  const m = el('div', 'meter'), bar = el('div', 'track'), i = el('i');
  i.style.width = Math.min(100, n / s.limit * 100) + '%';
  bar.append(i);
  return add(m, add(p(''), el('b', '', J.tokens(n)), ` of ${J.tokens(s.limit)} tokens used`), bar);
}

/* ---------- the screen, and the steps under it ---------- */

function drawScreen() {
  const box = $('#screen'), { asks, at: whose, title, body, side, foot } = screens[now.step](now.state);
  const of = J.stepOf(now.step), { told } = now.state;
  const head = whose ? add(el('div', 'top theirs'), el('span', '', `${whose}’s own page`))
    : add(el('div', 'top'), svgLogo(), el('span', '', of.id === 'signin' || (of.id === 'connect' && !J.ready(now.state)) ? 'Harness' : APP),
      J.leads(now.step, 'account') ? button('me', 'Account', go('account')) : J.leads(now.step, 'home') && button('me', 'Home', go('home')));
  const h2 = el('h2', '', title);
  h2.tabIndex = -1;
  const once = told && !['empty', 'no-words'].includes(told) && p('told-once', J.toldOf(now.state));          // an empty field says so itself
  if (once) { once.id = 'told'; once.tabIndex = -1; once.setAttribute('role', 'status'); }
  const beside = side && add(el('div', 'b'), ...side), wide = full && !NARROW.matches;
  const inside = add(el('div', 'in'), add(el('div', 'a'), once, told === 'dropped' && now.state.taken && add(el('div', 'row'), quiet('Put it back', 'back')), asks ? add(el('div', 'asks'), p('', asks), now.step === 'approve' ? long(h2) : h2) : h2, ...body), beside);
  box.className = (side ? 'two' : '') + (whose ? ' away' : '');
  box.dataset.on = inside.dataset.step = now.step;
  box.replaceChildren(head, inside, add(el('div', 'foot'), ...foot));
  if (wide && beside) box.append(beside);          // the button stands on the left there, so the keyboard reaches it before the right side
  const step = J.find(now.step), stage = $('#stage');
  stage.dataset.of = of.id;
  // the example's own words, on a phone only: beside the path they stand in the row
  if (step && step.ifNot && (step.decides || now.state.end === 'live')) inside.append(add(el('div', 'else'), el('b', '', 'Note on the example. ' + notGoing(step) + ':'), p('', step.ifNot)));

  const line = [...J.steps, J.HOME], at = line.findIndex(s => s.id === of.id), here = line[at];
  const move = (to, text, d) => {
    const b = button('', null, () => jump(to.id));
    b.append(icon(d));
    b.setAttribute('aria-label', text + (to ? ': ' + to.name : ''));
    b.disabled = !to;
    return b;
  };
  const all = button('all', 'The journey', () => jump(null));
  const size = button('size', full ? 'Beside the path' : 'On a computer', () => { full = !full; show(now.step, now.state); $('#walk .size').focus(); });
  $('#walk').replaceChildren(all, size, el('span', '', here === J.HOME ? 'Home' : here.n ? `Screen ${here.n} of ${J.sums(now.state).screens}` : 'In between'),
    move(line[at - 1] || false, 'Earlier step', 'M14.5 5.5L8 12l6.5 6.5'), move(line[at + 1] || false, 'Next step', 'M9.5 5.5L16 12l-6.5 6.5'));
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
  const times = Object.fromEntries(J.clock(J.first(now.step, now.state)).map(r => [r.id, r])), box = $('#path');
  const head = el('div', 'st head');
  head.append(el('span', 'time', 'Time'), add(el('span', 'rail'), el('b', '', 'Customer'), el('b', '', 'Harness')), el('span'), el('span', 'may', 'What it may do'));
  const ol = el('ol');
  for (const step of [...J.steps, J.HOME]) {
    const { at, minutes } = times[step.id] || { at: 'Later' }, on = !!now.step && J.stepOf(now.step).id === step.id;
    const li = el('li', `st ${step.who} m${step.may}` + (on ? ' on' : '') + (step === J.HOME ? ' after' : ''));
    const rail = el('span', 'rail');
    rail.append(step === J.HOME ? add(el('i'), icon('M5 11l7-6 7 6v8h-5v-5h-4v5H5z')) : step.who === 'you' ? el('i', '', step.n) : el('i'));
    const b = button('open', step.name, () => jump(step.id));
    b.dataset.step = step.id;
    if (on) b.setAttribute('aria-current', 'step');
    const what = add(el('div', 'what'), el('h2'), p('q', step.asks ? `“${step.asks}”` : step.what));
    what.firstChild.append(b, el('span', 'mins', minutes ? J.lasts(minutes) : 'every time after that'));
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
  ['Who pays for the first scan?', 'Here we do, at most 2M tokens (about $1), so no card is asked for before the customer has seen something. The other way: the customer pays, and a card comes before the scan.'],
  ['Repository and cloud account together?', 'Here both on one screen, and the cloud can wait. Without it the worst finding of the example would stay unseen.'],
  ['One app at GitHub, or two?', 'GitHub gives an app the same rights at every customer. Here it is two: one that only reads, and one that may write, asked for at each Approve and taken off after it. One app would hold the right to write from the first day.'],
  ['One goal at a time?', 'Here yes: a second goal waits, and starts only at a tap. Two at once would be faster, but two changes can get in each other’s way, and the limits are harder to follow.'],
  ['Live at once, or at a quiet hour?', 'Here at once, after the yes: the customer is there and can look. A quiet hour would disturb fewer people, but the right to write would last longer, and nobody would be awake.'],
  ['What is the first limit for a month?', 'Here 60M tokens (about $26), about four goals. It must be there before the first start, so that nobody is surprised; the customer can change it in the settings.'],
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
  const { you, alone, decisions, screens: many } = J.sums(J.first(now.step, now.state));
  const first = word(many);
  $('h1').textContent = `${first[0].toUpperCase() + first.slice(1)} screens and ${word(decisions)} decisions, from sign-in to a first change that is proven`;
  $('#sub').textContent = `An invented bakery with an ordering app. In this example the customer is needed for ${J.lasts(you)}, and the harness works ${J.lasts(alone)} alone. These times and figures are made up, not measured.`;
  document.body.classList.toggle('one', !!now.step);
  document.body.classList.toggle('full', !!now.step && full && !NARROW.matches);
  document.title = (now.step ? (J.subs[now.step] || J.stepOf(now.step)).name + ' · ' : '') + 'The customer’s journey, an invented example';
  drawPath();
  if (now.step) {
    const top = $('#screen .in') ? $('#screen .in').scrollTop : 0;
    drawScreen();
    $('#screen .in').scrollTop = moved ? 0 : top;
    $('#note').textContent = 'Invented example. It works by tapping; nothing is sent.' + (now.step === 'ask' ? ' It knows only these goals; a real one asks about your own words.' : (now.state.words || now.state.sent || now.state.more.length || now.state.leave.length) && ['budget', 'working', 'approve', 'watching', 'receipt'].includes(J.stepOf(now.step).id) ? ' Your own words are carried along; the change shown stays the example’s.' : '');
  }
}

const address = step => step ? '?step=' + step + (full ? '&size=full' : '') : location.pathname.slice(location.pathname.lastIndexOf('/') + 1);
const keep = () => history.replaceState({ ...history.state, state: now.state }, '');

/* another step: a new one in the history */
function show(step, state) {
  history.replaceState({ ...history.state, y: scrollY }, '');
  adding = null;
  now = { step, state };
  if (['out', 'gone'].includes(state.told)) era++;
  history.pushState({ state, era }, '', address(step));
  arrive(true);
}
/* a step chosen on the path or with the arrows, not reached by the screen's own button: shown in a state that can be */
const jump = step => (flush(), step === 'home' && J.leads(now.step, 'home') ? go('home')() : show(step, step ? J.opened(step, now.state).state : now.state));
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
  const asked = new URLSearchParams(location.search), step = asked.get('step'), kept = history.state && history.state.state;
  full = asked.get('size') === 'full';
  if (kept && (history.state.era || 0) < era) {
    now = { step: step && 'signin', state: J.start() };
    history.replaceState({ state: now.state, era }, '', address(now.step));
    return;
  }
  now = J.opened(step, kept) || { step: null, state: J.opened('signin', kept).state };
  adding = null;
}

function start() {
  history.scrollRestoration = 'manual';
  $('h1').tabIndex = -1;
  era = (history.state && history.state.era) || 0;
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
