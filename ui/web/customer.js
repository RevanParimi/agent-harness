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
const NEXT = 'M9.5 6l6 6-6 6', TICK = 'M5 12.5l4.5 4.5L19 7.5', CROSS = 'M7 7l10 10M17 7L7 17', EYE = 'M3 12s3.5-6 9-6 9 6 9 6-3.5 6-9 6-9-6-9-6zM12 14.5a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5z', WAIT = 'M12 7v5l3 2M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z', LOCK = 'M8 11V8a4 4 0 0 1 8 0v3M5.5 11h13v9h-13z';
/* a list whose marks mean something: done, never, now, to come, left alone (a lock: a cross beside it would look like a button that takes the line away);
   a line can have a smaller one under it */
const MARKS = { yes: TICK, no: CROSS, left: LOCK, see: EYE, now: WAIT, todo: NEXT, done: TICK };
function list(rows) {
  const ul = el('ul', 'marks');
  for (const [kind, text, more] of rows) {
    const li = el('li', kind);
    li.append(icon(MARKS[kind]), add(el('span', '', text), more && el('small', '', more)));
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
/* what is wrong with a field stands at the field, not at the top */
const atField = s => ['empty', 'no-words', 'no-lines', 'unheard'].includes(s.told) || (['invite', 'whose', 'key'].includes(now.step) && !!s.told);
const go = (name, given) => () => {
  flush();
  const { step, state } = J.act(now.step, now.state, name, given);
  if (step !== now.step) return show(step, state);
  now.state = state;
  keep();
  draw(false);
  fresh();
  if (atField(state)) $('#words').focus();
  else {
    const said = $('#screen .told-once');
    (said || $('#screen h2')).focus({ preventScroll: true });
    if (said) said.scrollIntoView({ block: 'nearest' });          // whoever read down the page first still sees what their tap did
  }
};
/* ---------- under a finger ---------- */

/* Every screen has its button in the same place, so the second of two quick taps would press the next one unread: "Put it live" and
   then GitHub's yes. What came at a tap takes none for half a second. With a mouse only a double click is held back. */
const UNREAD = 500;
let came = -UNREAD, down = null;                             // when the screen last changed at a tap; the pointer that went down last
let brought = 0;                                             // until when a scroll is the page's own, not the finger's
const fresh = () => { came = performance.now(); };
function guard(e) {
  const by = down;
  down = null;                                               // a press by a key or a screen reader comes without one, and always counts
  if (!by || !e.target.closest('#screen') || by.at - came > UNREAD || !(by.type === 'mouse' ? e.detail > 1 : true)) return;
  e.preventDefault();
  e.stopPropagation();
}
/* a folded part that opens near the foot would open behind it: it is brought up as far as its own name stays on the screen.
   Its button ("Delete the change") can then lie under the finger that opened it, so it is unread until half a second after it stands still. */
function reveal(part) {
  if (!part.open) return;
  const box = $('#screen .in'), own = !NARROW.matches && !full, edge = box.getBoundingClientRect();          // beside the path the screen scrolls by itself
  const end = own ? edge.bottom : Math.min(innerHeight, NARROW.matches ? $('#screen .foot').getBoundingClientRect().top : innerHeight), r = part.getBoundingClientRect();
  const by = Math.min(r.bottom + 10 - end, r.top - (own ? edge.top : 0) - 10);
  brought = performance.now() + 1000;
  if (by > 0) (own ? box : window).scrollBy({ top: by, behavior: matchMedia('(prefers-reduced-motion:reduce)').matches ? 'auto' : 'smooth' });
}
/* the keyboard came up and the window is lower: what is typed into is not left behind the foot (Android; an iPhone brings it up itself) */
function typing() {
  const e = document.activeElement;
  if (NARROW.matches && e && e.matches('#screen input:not([type=radio],[type=checkbox]),#screen textarea')) e.scrollIntoView({ block: 'nearest' });
}

/* the step a screen lights: the account belongs to Connect, but opened from the settings to home */
const place = () => (now.step === 'account' && now.state.back === 'settings') || (now.step === 'key' && now.state.back && now.state.scanned) ? J.HOME : J.stepOf(now.step);
const main = (text, name, given) => button('main', text, go(name, given));
const quiet = (text, name, given) => button('quiet', text, typeof name === 'function' ? name : go(name, given));
/* not a part of the product: in the example, time passes at a tap */
const example = (text, name) => button('later', 'Example: ' + text, go(name));
const later = minutes => example(`${J.lasts(minutes)} later`, 'later');

/* ---------- the customer's app as a map ----------
   Four parts and how an order goes through them. A finding, a change and its result are shown where they are.
   Beside them stand the errors: a dashed box until the app reports them, as nobody sees them before that. */
const PARTS = { shop: [54, 34, 'Shop'], order: [166, 34, 'Orders'], mail: [278, 34, 'Emails'], data: [166, 112, 'Database'], report: [278, 112, 'Errors'] };
const LINKS = [['shop', 'order', 'M100 34H120'], ['order', 'mail', 'M212 34H232'], ['order', 'data', 'M166 58V88']];
function map(marks, label, seen) {
  const s = svg('svg', { viewBox: '0 0 332 140', class: 'amap', role: 'img', 'aria-label': label });
  for (const [, to, d] of LINKS) svg('path', { d, class: 'link' + (marks[to] && marks[to].broken ? ' broken' : '') }, s);
  for (const id in PARTS) {
    const [x, y, name] = PARTS[id], m = marks[id] || {};
    svg('rect', { x: x - 46, y: y - 24, width: 92, height: 48, rx: 12, class: 'part ' + (m.kind || '') + (id === 'report' && !seen && !/mended|change/.test(m.kind) ? ' unseen' : '') }, s);
    svg('text', { x, y: y + 5, 'text-anchor': 'middle' }, s).textContent = name;
    if (!m.text && !m.kind) continue;
    svg('circle', { cx: x + 42, cy: y - 22, r: 11, class: 'dot ' + m.kind }, s);
    if (m.kind && m.kind.endsWith('waits')) svg('path', { d: `M${x + 42} ${y - 27.5}v5.5l3.6 2.2`, class: 'tick' }, s);
    else if (m.kind.startsWith('mended')) svg('path', { d: `M${x + 37} ${y - 22}l3.6 3.6 6.4-7`, class: 'tick' }, s);
    else if (m.kind === 'change') svg('path', { d: `M${x + 37} ${y - 22}h10M${x + 42} ${y - 27}v10`, class: 'tick' }, s);
    else svg('text', { x: x + 42, y: y - 17, 'text-anchor': 'middle', class: 'n' }, s).textContent = m.text;
  }
  return s;
}
const partName = goal => PARTS[goal.part][2];
const partsOf = goal => [goal.part, goal.also].filter(Boolean);
const mended = state => Object.fromEntries(J.goals.filter(g => state.done.includes(g.id)).map(g => [g.part, { kind: 'mended' + (J.handedOver(state, g.id) ? ' unsure waits' : J.unsure(state, g.id) ? ' unsure' : '') }]));

/* ---------- signing in and connecting ---------- */

const off = b => { b.disabled = true; return b; };
/* a part that opens at a tap */
const fold = (cls, name, ...inside) => add(el('details', cls), add(el('summary'), el('span', '', name), icon('M6 9.5l6 6 6-6', 'more')), ...inside);
/* One line to write and its button at the foot. What was typed stays where it was wrong, but never a key */
function lineOf(name, act, text, more) {
  const box = el('input'), label = el('label', '', name), form = el('form', 'write'), send = el('button', 'main', text);
  Object.assign(box, { type: 'text', id: 'words', autocomplete: 'off', spellcheck: false, enterKeyHint: 'send', ...more });
  box.setAttribute('autocapitalize', 'none');
  label.htmlFor = 'words';
  form.noValidate = true;
  form.id = 'lineform';
  form.onsubmit = e => {
    e.preventDefault();
    const typed = box.value, step = now.step, secret = box.type === 'password', place = now.state.place;
    go(act, typed)();
    const again = $('#words');
    if (now.step === step && now.state.place === place && again && !secret) again.value = typed;
  };
  send.type = 'submit';
  send.setAttribute('form', 'lineform');
  if (atField(now.state)) box.setAttribute('aria-invalid', 'true');
  return { form: add(form, label, box, nothing(now.state, box)), send };
}
/* what comes, in its order */
function then(rows) {
  const ol = el('ol', 'then');
  rows.forEach(([name, text, more], i) => ol.append(add(el('li'), el('i', '', i + 1), add(el('div'), el('b', '', name), p('', text), more))));
  return ol;
}
/* one connection: to whom, what is connected, how it stands, and what one can do about it */
function link(to, name, text, how, more, stands) {
  const e = el('div', 'link-to ' + how), state = stands || { on: 'Connected', waits: 'Waits' }[how] || 'Not connected';
  const head = add(el('div', 'who'), el('span', '', to), add(el('span', 'how'), icon({ on: TICK, waits: WAIT }[how] || 'M7 12h10'), state));
  return add(e, head, el('b', '', name), p('', text), more);
}
function copier(words) {
  const copy = quiet('Copy', async () => {
    try { await navigator.clipboard.writeText(words); copy.textContent = 'Copied'; } catch { copy.textContent = 'Not allowed here: select the words above'; }
  });
  copy.setAttribute('aria-live', 'polite');
  return copy;
}
/* what the customer can send to the one who decides */
function forOwner(s) {
  const words = `Hello, GitHub has asked you to let “Harness” read ${s.repo}. It can read that one repository and change nothing. The request is in your GitHub mail.`;
  return add(el('details', 'ask'), add(el('summary'), el('span', '', 'What you could write to them'), icon('M6 9.5l6 6 6-6', 'more')), add(el('blockquote'), p('', words)), copier(words));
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
const WHEN = [['now', 'Now', EYE], ['connect', 'Once you connect it', NEXT], ['later', 'Later, only if you say so', WAIT], ['away', 'Not possible yet', CROSS], ['never', 'Never', CROSS]];
function rightsOf(s) {
  const all = J.rights(s), box = add(el('section', 'rights'), el('h3', 'title', 'What it may do'));
  for (const [when, name, mark] of WHEN) {
    const some = all.filter(r => r.when === when);
    if (!some.length && when !== 'now') continue;
    const group = add(el('div', 'when is-' + when), el('h4', '', when === 'away' ? `${name} ${s.runs === 'Somewhere else' ? 'where your app runs' : `at ${s.runs}`}` : name));
    if (!some.length) group.append(p('none', s.cut ? 'Nothing. It can no longer see your app.' : 'Nothing. It has not seen your app.'));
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
  if (!atField(s)) return null;
  const wrong = p('wrong', J.toldOf(s));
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
  if (mail) return main({ undone: 'Say what was wrong with the emails', broke: 'See what broke' }[at < 0 ? '' : s.kept[at].fell] || (at >= 0 && s.kept[at].halt != null ? 'Go on with the order emails' : s.failing ? 'Fix the order emails' : 'See to the order emails'), ...(at < 0 ? ['pick', 'mail'] : ['wait', at]));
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
    const drop = button('drop', 'Remove', () => { flush(); stay(name, now.state[name].filter((_, n) => n !== i)); $(`#screen [data-add=${name}]`).focus({ preventScroll: true }); });
    drop.setAttribute('aria-label', 'Remove: ' + t);
    ul.append(add(el('li', kind + ' own'), icon(MARKS[kind]), el('span', '', t), drop));
  });
  const box = block(title, ul);
  if (adding !== name) {
    const more = quiet('Add one of your own', () => { flush(); adding = name; draw(false); $('#more').focus(); });
    more.dataset.add = name;
    if (own.length < 5) box.append(more);
    return box;
  }
  const form = el('form', 'adder'), text = el('input'), send = el('button', 'put', 'Add');
  Object.assign(text, { type: 'text', id: 'more', enterKeyHint: 'done', maxLength: 160, placeholder: hint });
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
const number = (g, n) => el('i', g.bad ? 'bad' : 'risk', n);
const END = { live: [TICK, 'Live'], undone: ['M5 9h9a5 5 0 0 1 0 10h-3M5 9l4-4M5 9l4 4', 'Undone'], stopped: [CROSS, 'Stopped at its limit, work deleted'], halted: [CROSS, 'Stopped by you, work deleted'],
  handed: [TICK, 'Done on a copy, not live from here'], dropped: [CROSS, 'Not put live, work deleted'], cut: [CROSS, 'Ended with GitHub, work deleted'], broke: ['M5 9h9a5 5 0 0 1 0 10h-3M5 9l4-4M5 9l4 4', 'Put back by itself'] };

/* a goal that waits for its start, or that stopped at its limit */
function waits(s, k, i, numbers) {
  const e = el('div', 'link-to'), work = k.stopped || k.fell, busy = work && s.stands, name = J.wordsOf(k), n = numbers[k.goal];
  const start = quiet(k.fell === 'undone' ? 'Say what was wrong' : k.fell ? 'See what broke' : k.stopped ? (k.halt != null ? 'Let it go on' : 'Go on with it') : s.stands ? 'Open' : 'Open and start', 'wait', i), drop = !work && quiet('Remove', 'drop', i);
  start.setAttribute('aria-label', start.textContent + ': ' + name);
  if (drop) drop.setAttribute('aria-label', 'Remove: ' + name);
  // what was paid for goes only after a second tap
  const gone = work && add(el('details', 'gone'), add(el('summary'), el('span', '', 'Delete this work'), icon('M6 9.5l6 6 6-6', 'more')),
    p('', `This deletes the change it wrote. The ${J.tokens(k.fell ? k.paid : J.costOf(k))} tokens stay used.`), button('delete', 'Delete it now', go('drop', i)));
  return add(e, add(el('div', 'waiting'), n && number(J.goalOf(k), n), el('b', '', name)),
    p('', work ? `${k.fell === 'undone' ? 'Undone' : k.fell ? 'It broke, and the old version was put back' : k.halt != null ? `You stopped it at ${J.tokens(k.halt)} of ${J.tokens(k.limit)}` : `Stopped at ${J.tokens(k.limit)}`}. What it did is kept.${busy ? ' It can go on when the other goal is done.' : ''}` : `${k.asker ? `Suggested by ${k.asker}. ` : ''}Not started. Its limit is ${J.tokens(k.limit)}.`),
    (drop || !busy) && add(el('div', 'row'), !busy && start, drop), gone);
}
/* the app: where it needs care, what is mended, and where it works now */
function theApp(s, all) {
  const marks = mended(s);
  all.forEach((g, i) => { marks[g.part] = { text: i + 1, broken: g.bad, kind: g.bad ? 'bad' : 'risk' }; });
  if (s.stands) { const g = J.goalOf(s); for (const id of partsOf(g)) marks[id] = { kind: 'change', broken: g.bad && s.stands !== 'watching' }; }
  const said = [s.stands && `It works on ${partName(J.goalOf(s))}`, ...all.map((g, i) => `${i + 1}, ${partName(g)}: ${g.title}`), ...J.goals.filter(g => s.done.includes(g.id)).map(g => `${partName(g)}: mended`)];
  return map(marks, 'Your app as a map. ' + said.filter(Boolean).join('. ') + (J.reports(s) ? '' : '. Its errors cannot be seen yet'), J.reports(s));
}

/* ---------- people ---------- */

const PEOPLE = 'M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7zM2.5 20c0-3.6 2.9-6 6.5-6s6.5 2.4 6.5 6M16 4.6a3.5 3.5 0 0 1 0 6M18 14.6c2.1.8 3.5 2.7 3.5 5.4', PLUG = 'M9 3v5M15 3v5M6.5 8h11v3a5.5 5.5 0 0 1-11 0zM12 16.5V21',
  GAUGE = 'M4.5 18a9 9 0 1 1 15 0M12 14l4-5', PERSON = 'M12 12a4 4 0 1 0 0-8 4 4 0 0 0 0 8zM4.5 20.5c0-4 3.3-6.5 7.5-6.5s7.5 2.5 7.5 6.5';
/* a person as a letter: filled is you, a clock is somebody who has not come yet */
function face(q) {
  const e = el('i', 'face' + (q.you ? ' you' : q.in ? '' : ' wait'), q.in ? q.mail[0].toUpperCase() : '');
  e.setAttribute('aria-hidden', 'true');
  if (!q.in) e.append(icon(WAIT));
  return e;
}
/* what was changed, the newest first; six, and the rest at a tap */
function acts(s) {
  const rows = [...s.acts].reverse().map(a => ['done', a.text, a.day]), more = rows.slice(6), both = document.createDocumentFragment();
  both.append(list(rows.slice(0, 6)));
  if (more.length) both.append(add(el('details', 'gone rest'), add(el('summary'), el('span', '', `Show ${more.length} more`), icon('M6 9.5l6 6 6-6', 'more')), list(more)));
  return both;
}
/* one role of several: the band is as wide as what it allows */
function roles(some, current) {
  const box = el('div', 'picks');
  box.setAttribute('role', 'radiogroup');
  box.setAttribute('aria-label', 'What may they do?');
  for (const r of some) {
    const row = el('label', `pick role r-${r.id}${r.id === current ? ' on' : ''}`), dot = el('input');
    Object.assign(dot, { type: 'radio', name: 'role', checked: r.id === current });
    dot.onchange = () => { stay('role', r.id); $('#screen .role input:checked').focus({ preventScroll: true }); };
    box.append(add(row, el('i'), add(el('span'), el('b', '', r.name), el('small', '', r.can)), dot));
  }
  return box;
}

/* ---------- the question ---------- */

/* today, and after the yes: the one thing to understand before anything else */
function turn(g, again, later) {
  const half = (cls, name, text) => add(el('div', cls), el('h3', '', name), p('', text));
  return again ? add(el('div', 'turn'), half('after', later ? 'Once it is live' : 'After your yes', g.after)) : add(el('div', 'turn'), half('today', 'Today', g.today), icon('M12 5v14M6 13l6 6 6-6'), half('after', later ? 'Once it is live' : 'After your yes', g.after));
}
/* a change for somebody who puts it live elsewhere: words the customer can send */
function forThem(s, g) {
  const words = `Hello, there is a tested change for ${J.REPOS[0]}: ${J.wordsOf(s)} It touches ${g.files.length} files. Could you put it live? In the real product the link to it stands here.`;
  return add(el('details', 'ask'), add(el('summary'), el('span', '', 'What you could write to them'), icon('M6 9.5l6 6 6-6', 'more')), add(el('blockquote'), p('', words)), copier(words));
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

/* what it notices by itself: only an app that reports its errors is heard */
const breaks = s => J.sees(s) ? 'If something breaks' : 'If it stops answering';
/* before the app reports, only the customer can bring what stands in Railway's log */
function failsNow(s) {
  const box = el('textarea'), label = el('label', '', 'Lines from your log at Railway');
  Object.assign(box, { id: 'words', rows: 3, maxLength: 4000, value: s.pasted, spellcheck: false, placeholder: 'Copy the red lines and paste them here' });
  label.htmlFor = 'words';
  box.oninput = () => { now.state = J.act('scan', now.state, 'pasted', box.value).state; keep(); };
  const part = fold('ask lines', 'Does something fail right now?', p('fine', 'Errors it cannot see: Railway shows us none. You can bring them: open your project there, then “Logs”.'), add(el('div', 'write'), label, box, nothing(s, box)),
    add(el('div', 'row'), quiet('Read these lines', () => go('lines', $('#words').value)()), button('later', 'Example: a line to try', () => { box.value = 'ERROR order 1042: email to anna@example.com not sent'; box.oninput(); box.focus(); })), p('fine', 'Names and addresses are blanked out before it reads them.'));
  part.open = !!s.pasted || atField(s);
  return part;
}
/* an undo that cannot wait for a yes at GitHub */
function handUndo(state) {
  const by = J.byHand(state);
  if (!by) return null;
  const part = fold('ask hand', 'If it cannot wait: by hand, at Railway', by.can ? then([['Open your project there', 'Then “Deployments”, the list of versions.'], ['Find the version before this change', 'In its menu tap “Rollback”.'], ['Undo it here as well, later', 'The code at GitHub still has the change, so the next version would bring it back.']]) : p('', 'Railway keeps old versions for about 5 days, and this change is older. Only the way over GitHub is left.'),
    by.can && p('fine', `It goes back within a minute or two. It also brings back the settings of that day${by.newer ? ', and takes back every change that went live after this one' : ''}.`));
  part.open = J.undoAsked(state) || ['no-undo', 'stuck'].includes(state.told);
  return part;
}

/* ---------- the screens ----------
   Each gives { title, body, foot }; side: what stands beside the body on a computer, and under it on a phone. */
const screens = {
  signin: () => ({
    title: 'Look after your app without a developer',
    body: [p('lead', 'Connect the app you already have. It finds what is wrong, fixes it when you say so, and shows you the proof.'),
      block('Before you connect anything', list([['yes', 'It sees nothing of your app'], ['yes', 'No card for us, and no password to remember'], ['yes', 'Signing in gives it your name and email address, not your code']]))],
    side: [block('What you get: your app as a map, and what is wrong with it', add(el('div', 'taste'), map({ mail: { text: '!', kind: 'risk' }, report: { text: '!', kind: 'risk' }, data: { text: '!', kind: 'risk' }, shop: { text: '!', kind: 'risk' } }, 'An example of such a map: the parts of an app, with four findings on them'),
        p('fine', 'An example: order emails may not arrive, and nobody hears when something fails.'))),
      block('How you get there', then([['Connect', 'You let it read your app. It can change nothing.'], ['A key for the model', `You get it at Anthropic, with a card there, and pay them for what it uses. The first reading: up to ${J.tokens(J.READ.most)} tokens, ${J.dollars(J.READ.most)}.`], ['It reads', 'About 6 minutes. You can close the page.'], ['You choose', 'It shows what is wrong. You say what comes first, and what it may use.']]))],
    foot: [main('Continue with GitHub', 'github'), quiet('Continue with an email link', 'email')],
  }),

  'github-in': () => away('github-in'),

  email: s => {
    const box = el('input'), label = el('label', '', 'Your email address');
    Object.assign(box, { type: 'email', id: 'words', autocomplete: 'email', placeholder: J.MAIL, value: s.mail || '' });
    box.setAttribute('inputmode', 'email');
    box.enterKeyHint = 'send';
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
    // what goes with it is said before the second tap; once there is a home, Connections says it
    const cut = (tool, way, text) => s.scanned ? quiet('Disconnect ' + tool, way) : fold('gone', 'Disconnect ' + tool, p('', text), button('delete', 'Disconnect it now', go(way)));
    const cutCode = () => cut('GitHub', 'offCode', 'If you disconnect it, it can no longer read your code. It has read nothing of it yet. Your app runs as before.' + J.onlyThey(s));
    const ready = J.ready(s), left = !ready ? 'code' : !s.cloud && !s.runs ? 'cloud' : null, host = !ready && J.hostOf(s);
    const code = s.code === 'asked' ? link('GitHub', s.repo, 'Waits for its owner, whom GitHub has asked. You can close this page: we email you when they answer.', 'waits', add(el('div'), forOwner(s), quiet('Choose another repository', 'code')))
      : s.code === 'answered' ? link('GitHub', s.repo, 'Its owner said yes at GitHub. That alone connects nothing: you finish it here.', 'waits', null, 'Answered')
      : host ? link('GitHub', 'Your code, in the account of ' + s.host, !host.in ? 'Only they can let it in. We sent them a link to this app.' : host.role !== 'own' ? 'They are here now. Only an owner can connect an app, so make them one.' : 'They can connect it now, from their own page. You can close this: we email you when it is done.', 'waits', quiet('The code is somewhere else', 'whose'))
      : s.code === 'all' && !s.repo ? link('GitHub', 'All your repositories', 'It needs only one. Which one is your app?', 'waits', which(s), 'Choose one')
      : s.code === 'all' ? link('GitHub', s.repo, 'Your code. GitHub would also let it into your other repositories.', 'on', add(el('div'), quiet('Let it into one only', 'code'), cutCode()))
      : s.code ? link('GitHub', s.repo, s.codeBy ? `Your code, this one repository. ${s.codeBy} let it in.` : 'Your code, this one repository', 'on', cutCode())
      : link('GitHub', 'Your code', 'It is kept there in a folder called a repository. GitHub opens next: choose “Only select repositories”, then the one with your app. The others stay shut.', '', quiet('It is in somebody else’s account', 'whose'));
    const cloud = s.cloud ? link('Railway', J.REPOS[0], 'Whether your live app runs, this one project', 'on', cut('Railway', 'offCloud', 'If you disconnect it, it can no longer see whether your app runs, and nothing can go live until you connect it again. Railway still lists Harness after that: take it off there under “Account settings”, “Authorized apps”.'))
      : s.runs ? link(s.runs === 'Somewhere else' ? 'Another place' : s.runs, 'Your live app', 'It cannot be connected yet. It reads your code and works on a copy, but puts nothing live.', '', quiet('It runs at Railway after all', 'cloud'), 'Not possible yet')
      : link('Railway', 'Your live app', left === 'cloud' ? 'Whether it runs, and which version. Railway opens next: pick this one project, and no other. It shows us no errors.' : 'Whether it runs. You can add it after your code.', '',
        left === 'cloud' && fold('ask', 'It runs somewhere else', add(el('div', 'places'), ...J.PLACES.map(name => quiet(name, 'elsewhere', name)))));
    const read = J.hasKey(s) ? 'Read my app' : 'Next: a key for the model';
    return {
      title: { code: 'Connect your app', cloud: 'Now the place where it runs', null: 'It can read your app' }[left],
      body: [p('lead', 'It only reads. It cannot change or break your app. Any change needs your yes, later.'), add(el('div', 'links'), code, cloud),
        s.code === 'asked' && orElse([['refuses', 'the owner says no']]),
        ready && p('fine', `Reading your app uses up to ${J.tokens(J.READ.most)} tokens, ${J.dollars(J.READ.most)}, paid to Anthropic with your own key.`)],
      side: [rightsOf(s)],
      foot: s.code === 'asked' ? [example('the owner says yes', 'owner')]
        : s.code === 'answered' ? [main('Finish connecting', 'finish')]
        : host ? !host.in ? [example('they open the link', 'came')] : host.role !== 'own' ? [p('fine next', 'They can then do all you can: spend with your key, put changes live, and change what you may do.'), main('Make them an owner too', 'own')] : [example('they let it in at GitHub', 'lets')]
        : s.code === 'all' && !s.repo ? [off(main('Choose your app first', 'read'))]
        : left === 'code' ? [main('Choose a repository at GitHub', 'code')]
        : left === 'cloud' ? [main('Connect Railway', 'cloud'), quiet('Go on with the code alone', 'read')] : [main(read, 'read')],
    };
  },

  /* GitHub lets nobody ask for code in another person's own account: whose it is decides who has to come */
  whose: s => {
    const other = quiet('Another address', 'other');
    if (!s.place) {
      const { form, send } = lineOf('Its address at GitHub', 'look', 'See whose it is', { placeholder: 'github.com/name/repository', inputMode: 'url' });
      return {
        title: 'Where is your code?',
        body: [form, p('fine', 'Open the code in your browser and copy the address from there. The name after github.com/ is the account.'),
          fold('or', 'Example: addresses to try', add(el('div'), ...['github.com/maria/crumb-orders', 'github.com/crumb/crumb-orders'].map(a => button('later', a, go('look', a)))))],
        foot: [send, quiet('Not now', 'back')],
      };
    }
    if (s.place.kind === 'org') return {
      title: `The code belongs to ${s.place.name}`,
      body: [p('lead', 'That is an organisation, not one person. If you may not let apps in there, GitHub asks its owner by email. We tell you when they have answered.'), add(el('div', 'row'), other)],
      foot: [main('Choose it at GitHub', 'code'), quiet('Not now', 'back')],
    };
    const { form, send } = lineOf('Their email address', 'ask', 'Invite them', { type: 'email', placeholder: 'maria@crumb.example', inputMode: 'email' });
    return {
      title: `The code is in ${s.place.name}’s own account`,
      body: [p('lead', 'Only that person can let it in. GitHub does not even let you ask there.'), form, add(el('div', 'row'), quiet('That account is mine', 'code'), other),          // the field stays over the keyboard
        block('How they let it in', then([['You invite them', 'They get a link by email, and may only look at first.'], ['You make them an owner here', 'Only an owner can connect an app. An owner can also spend with your key and put changes live. Once the code is connected you can take that back.'], ['They connect it', 'They pick this one repository at GitHub.']]))],
      foot: [send, quiet('Not now', 'back')],
    };
  },

  /* the hardest step for who does not program: what to do there, then one field */
  key: s => {
    const again = !!s.key, { form, send } = lineOf('Paste the key here', 'put', 'Use this key', { type: 'password', placeholder: 'sk-ant-…', autocomplete: 'off' });
    const there = add(el('div', 'row'), quiet('Open platform.claude.com', 'open'));
    return {
      title: again ? 'Put in a new key' : 'A key for the model',
      body: [p('lead', s.key === 'on' ? 'Make a new one at Anthropic. The old one works until the new one was tried.' : again ? 'Make a new one at Anthropic, and paste it here.' : 'Harness thinks with Claude, a model made by Anthropic. You get a key there, and pay Anthropic for what it uses.'),
        then(again ? [['Open your workspace Harness there', 'Its limit stays as you set it.', there], ['Make a new key in it', 'Under “API keys”. It is shown once, so copy it at once.']]
          : [['Open an account and buy credit', `$10 is enough for the first reading and one goal. A plan for the Claude app is something else and does not work here.`, there],
            ['Make a workspace, and set its limit', 'Call it Harness. $30 a month is enough for all that is planned here. We cannot go past it.'], ['Make a key in that workspace', 'Under “API keys”. It is shown once, so copy it at once.']]),
        form, p('fine', 'We try it with one very short question, and keep it locked away. No agent sees it, and no page shows it again.'),
        add(el('div', 'example'), p('fine', 'Example: this page sends nothing. Do not paste a real key.'), button('later', 'Example: fill in a key to try', () => { $('#words').value = 'sk-ant-example'; $('#words').focus(); }), orElse([['unknown', 'Anthropic does not know the key'], ['unpaid', 'the account there has no money yet'], ['wide', 'the key may manage the whole account']]))],
      side: [block('What you will pay Anthropic', facts([!s.scanned && ['The first reading', `Up to ${J.tokens(J.READ.most)} tokens`, `${J.dollars(J.READ.most)[0].toUpperCase()}${J.dollars(J.READ.most).slice(1)}, once.`], ['A goal', '10 to 20M tokens', 'About $4 to $9. You set a limit for each, and it stops there.'], ['A month', `At most ${J.tokens(s.month)} for goals`, `${J.dollars(s.month).replace('about', 'About')}. You can change it.`]].filter(Boolean)))],
      foot: [send, quiet('Not now', 'not')],
    };
  },
  'github-who': () => away('github-who'),

  account: s => ({
    title: 'Your account',
    body: [facts([s.by === 'email' ? ['Signed in', s.mail || J.MAIL, 'With a link by email. We keep this address and nothing else about you.'] : ['Signed in', 'With GitHub', 'We keep your name and email address, and nothing else about you.'],
      ['It may now', J.mayNow(s).account, [J.ready(s) && s.repo + ' at GitHub', s.cloud && 'one project at Railway', J.hasKey(s) && 'a key for the model'].filter(Boolean).join(', ') || 'Nothing is connected.']]),
      quiet('Sign out', 'out'),
      add(el('details', 'gone'), add(el('summary'), el('span', '', 'Delete my account'), icon('M6 9.5l6 6 6-6', 'more')),
        ...(J.mayGo(s) ? [p('', J.goneSays(s)), button('delete', 'Delete it now', go('gone'))] : [p('', 'It is watching a change that just went live. You can delete your account once it has stopped, in 30 minutes at most: until then it must be able to put the old version back.')]))],
    foot: [main(s.back === 'settings' ? 'Back to settings' : 'Back to your app', 'back')],
  }),

  'github-code': () => away('github-code'),
  railway: () => away('railway'),

  reading: s => ({
    title: 'Reading your app',
    body: [p('lead', 'About 6 minutes. You can close this: a message comes when it is ready.'),
      list([['yes', 'Read 148 files'], ['yes', 'Found the parts: shop, orders, emails, database'], ['now', 'Looking for what is missing'], ['todo', 'Putting what it found in order']]),
      p('fine', `It only reads. Nothing in your app changes. ${J.reports(s) ? '' : 'Errors of the live app it cannot see: Railway shows us none.'}`)],
    foot: [later(6)],
  }),

  scan: s => {
    const found = J.found(s), marks = mended(s), rows = el('div', 'picks');
    rows.setAttribute('role', 'radiogroup');
    rows.setAttribute('aria-label', 'What it found');
    found.forEach((g, i) => {
      const on = g.id === s.goal;
      marks[g.part] = { text: i + 1, broken: g.bad, kind: g.bad ? 'bad' : 'risk' };
      const row = el('label', 'pick find' + (on ? ' on' : '')), box = el('input');
      box.type = 'radio';
      box.name = 'finding';
      box.checked = on;
      box.onchange = () => { stay('pick', g.id); $('#screen input:checked').focus({ preventScroll: true }); };
      rows.append(add(row, el('i', g.bad ? 'bad' : 'risk', i + 1), add(el('span'), el('b', '', g.title), el('small', '', g.seen)), box));
    });
    // the worst first, also in the title
    const care = n => `${['No', 'One', 'Two', 'Three', 'Four'][n]} thing${n === 1 ? ' needs' : 's need'} care.`;
    const title = !found.length ? 'Nothing else stands out' : found[0].id === 'mail' ? `${found[0].bad ? 'Orders come in, but their emails do not go out.' : 'Order emails may not arrive.'}${found.length > 1 ? ' ' + care(found.length - 1).replace(' thing', ' more thing') : ''}` : care(found.length);
    const said = found.map((g, i) => `${i + 1}, ${partName(g)}: ${g.title}`).join('. ');
    return {
      title,
      body: [map(marks, `Your app: the shop sends orders, orders send emails and go to the database. ${said}`, J.reports(s)), found.length ? rows : p('lead', 'It goes on watching, and tells you when something does.'),
        !J.reports(s) && !s.failing && failsNow(s),
        !s.cloud && !s.runs && add(el('div', 'hint'), p('', 'Railway is not connected. It cannot see whether your app runs, and can put nothing live.'), quiet('Connect Railway', 'cloud'))],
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
      side: [growing('It is done when', 'more', 'yes', g.doneWhen, 'I see it on my own phone'), growing('It leaves alone', 'leave', 'left', g.leaves.split(/, | and /).map(t => t[0].toUpperCase() + t.slice(1)), 'The words on the order page')],
      foot: [main('See what it takes', 'next')],
    };
  },

  budget: s => {
    const g = J.goalOf(s), [low, high] = g.guess;
    const room = Object.fromEntries(J.limits(s)), [from, to] = J.hours(s), can = J.fits(s), ahead = can && J.ahead(s);
    const seg = segmented(Object.fromEntries(J.LIMITS.map(n => [n, J.tokens(n)])), String(s.limit), n => { stay('limit', +n); $(`#screen [data-k="Limit:${n}"]`).focus({ preventScroll: true }); }, 'Limit');
    seg.classList.add('priced');
    for (const b of seg.children) { const n = b.dataset.k.slice(6); b.disabled = !room[n]; b.append(el('small', '', J.dollars(+n))); }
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
      body: [p('for-goal', `“${J.wordsOf(s)}”`), add(el('div', 'say'), p('fine', 'Its guess for this goal'), p('big', `${low} to ${high}M tokens`), p('fine', `${J.dollars(low).replace('about', 'About')} to ${J.dollars(high).replace('about ', '')}, paid to Anthropic, and ${from} to ${to} hours of work`)),
        s.runs && !s.cloud && p('told', `Your app runs at ${J.runsAt(s)}, which cannot be connected yet. It can do the work and prove it on a copy, but not put it live.`),
        add(el('div', 'block'), el('h3', '', 'Your limit for this goal'), seg, bar, p('told', J.limitSays(s))),
        block('Your limit for this month', month(s, ahead), quiet('Change it', 'usage'), ahead.past && p('told', 'Both goals together could pass your month. It checks again before this one starts.')),
        !s.log.length && !s.under && p('fine', 'Is your account at Anthropic new? Then it lets less through at once, and a first goal can take longer.')],
      side: [block('It stops and asks you', list([['now', `When it reaches ${J.tokens(s.limit)}`], ['now', 'When it would have to touch something it leaves alone'], ['now', 'When a check fails three times']])),
        s.more.length > 0 && block('Done only when also, as you asked', list(s.more.map(t => ['yes', t]))),
        block('It leaves alone', list([g.leaves, ...s.leave].map(t => ['left', t]))),
        block('What it may do once you start', list([['yes', 'Change its own copy of your app'], ['no', 'Touch the live app: that needs your word']]))],
      foot: [can || s.under ? main(s.under ? 'Put it next' : J.hasKey(s) ? 'Start' : 'Put in a key first', 'start') : off(main('Start', 'start')), !s.under && quiet('Keep it for later', 'keep')],
    };
  },

  working: s => {
    const g = J.goalOf(s), { kind, now: far, minutes } = J.leg(s);
    if (J.waitsForKey(s)) return {
      asks: 'It stopped where it was',
      title: { refused: 'Anthropic no longer takes your key', full: 'Your own limit at Anthropic is reached' }[s.key] || 'It has no key for the model',
      body: [add(el('blockquote'), p('', J.wordsOf(s))), p('lead', s.key === 'full' ? 'Raise the limit of the workspace at Anthropic, then tap Go on. Nothing is lost, and until then nothing is used.' : 'Put in a new one, and it goes on from there. Nothing is lost, and until then nothing is used.'), s.key === 'full' && add(el('div', 'row'), quiet('Open my limits at Anthropic', 'open')), meter(s, far)],
      foot: [s.key === 'full' ? main('Go on', 'on') : main(s.key === 'off' ? 'Put in a key' : 'Put in a new key', 'key')],
    };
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
        list(doing), meter(s, far),
        kind !== 'again' && fold('gone stop', 'Stop this work', p('', J.stopSays(s)), button('delete', 'Stop it now', go('stop'))), kind !== 'again' && orElse([['full', 'your own limit at Anthropic is reached'], ['refused', 'Anthropic no longer takes the key']])],
      foot: [later(minutes)],
    };
  },

  limit: s => s.halt != null ? short(s) : ({
    asks: `It stopped at your limit, ${J.tokens(s.limit)}`,
    title: 'May it go on?',
    body: [add(el('blockquote'), p('', J.wordsOf(s))), list([['yes', 'The change is written and kept'], ['yes', 'The live app is as it was'], ['todo', 'Left: the last checks, and the second agent’s reading']]), meter(s, s.limit),
      p('fine', J.raised(s) > s.limit ? 'If it stops here, nothing goes live. You can take it up again later.' : `Your limit for the month is used up: ${J.tokens(J.left(s))} left of ${J.tokens(s.month)}, and this goal has them. Stop here and take it up again next month, or change the month’s limit.`)],
    foot: J.raised(s) > s.limit ? [main(`Allow up to ${J.tokens(J.raised(s))}, ${J.dollars(J.raised(s))}`, 'more'), quiet('Stop here', 'stop')] : [main('Stop here', 'stop'), quiet('Change the month’s limit', 'usage')],
  }),

  approve: s => {
    const g = J.goalOf(s), host = J.yesBy(s), nowhere = J.nowhere(s), asked = s.asked && !nowhere;
    return {
      quietly: asked,
      asks: nowhere ? 'Done on a copy. We cannot put it live.' : asked ? `Asked. It waits for ${J.askedOf(s)}.` : s.sent ? s.said.at(-1).it ? 'Put right. It waits for you.' : 'Changed as you asked. It waits for you.' : 'Ready. It waits for you.',
      title: J.wordsOf(s),
      body: [s.sent > 0 && whatIsNew(s), turn(g, s.sent > 0, nowhere || asked),
        nowhere && block('How it gets live', p('', `Your app runs at ${J.runsAt(s)}, where we cannot put anything live. Whoever looks after it there has to do that. The change and its files are kept here.`), forThem(s, g)),
        facts([['Risk', level(g.risk), (s.said.some(w => w.it) ? 'It broke once. That case is a check of its own now. ' : '') + `${g.why} At worst: ${g.worst[0].toLowerCase()}${g.worst.slice(1)}`],
          !nowhere && ['Undo', 'One tap for 30 minutes', `After that ${host || asked ? `${host || 'the owner'} has to say yes at GitHub` : 'GitHub asks you first'}. Takes 2 minutes. ${g.stays}`],
          ['Cost', `${J.tokens(J.used(s))} of ${J.tokens(s.limit)} tokens`, `${J.dollars(J.used(s)).replace('about', 'About')}. ${nowhere ? '' : `Going live uses nothing more. ${g.bill}`}`]].filter(Boolean)),
        host && asked && orElse([['host', `${host} says yes`]]),
        !nowhere && p('fine', 'It waits as long as you like. If your app changes meanwhile, every check runs again before you can put this live.')],
      side: [block('What it changed', map(Object.fromEntries(partsOf(g).map(id => [id, { kind: 'change' }])), `What changes: ${partsOf(g).map(id => PARTS[id][2]).join(' and ')}. The other parts stay as they are.`, J.reports(s)),
          list(J.changed(s).filter((t, i) => i !== s.sent - 1).map(t => ['yes', t]))),
        block('Proved on its own copy', list([...(s.sent ? [['yes', s.said.at(-1).it ? 'What broke is now a check of its own' : 'What you sent back is now a check of its own', 'It failed before, and passes now']] : []), ...g.doneWhen.map((t, i) => ['yes', t, g.proved[i]]), ...s.more.map(t => ['yes', t, 'Also checked, as you asked']),
          ['yes', `${J.checked(s)[0]} checks passed, ${J.checked(s)[1]} of them new`, 'A second agent, which did not write it, read the change']])),
        block('Left alone', list([g.leaves, ...s.leave].map(t => ['left', t]))),
        !nowhere && block(host || asked ? 'After their yes' : 'After your yes', then([...(s.cloud ? [] : [['Railway asks you', 'It has to see whether your app runs. Without that nobody would notice if it stops.']]), asked && !host ? ['You put it live here', 'GitHub lets us change this one repository then. We use that for this change alone, and take it off 30 minutes after it is live.'] : [host ? `GitHub asks ${host}` : 'GitHub asks you', host ? 'The code is in their account, so only they can say yes there. The right is used for this change alone, and taken off 30 minutes after it is live.' : `Pick only ${J.REPOS[0]} there. GitHub then lets it change anything in it. We use that for this change alone, and take it off 30 minutes after it is live.`], ['It goes live', 'In about 2 minutes. Nobody has to stop ordering.'], ['It watches for 30 minutes', `${breaks(s)}, it puts the old version back by itself and tells you.${J.sees(s) ? '' : ' Errors it cannot see yet.'}`]])),
        files(g)],
      foot: nowhere ? [main('I have handed it over', 'handed'), quiet(s.note ? 'Go on with what you wrote' : 'Send it back', 'back')]
        : asked ? [s.told !== 'asked-write' && p('fine next', 'We email you when they answer.'), quiet(host ? 'Ask again' : 'They said yes: put it live', 'live'), quiet(s.note ? 'Go on with what you wrote' : 'Send it back', 'back')]
        : [p('fine next', !s.cloud ? 'Next, Railway asks for your yes, and then GitHub.' : host ? `Next, ${host} has to say yes at GitHub.` : 'Next, GitHub asks for your yes.'), main(!s.cloud ? 'Connect Railway first' : host ? 'Ask them to put it live' : 'Put it live', 'live'), quiet(s.note ? 'Go on with what you wrote' : 'Send it back', 'back')],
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
        list([...(newer ? [[testing ? 'now' : 'yes', testing ? 'Tests your app without this change' : 'Your app works without this change']] : []), [testing ? 'todo' : 'now', 'Puts the old version back'], ...(s.cloud === false ? [] : [['todo', 'Looks whether your app answers']])]),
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
      body: [p('lead', `It watches your app for 30 minutes. ${breaks(s)}, it puts the old version back and tells you.`),
        list([...g.live.map(t => ['yes', t]), ['now', 'Looks again every minute']]),
        g.unseen && block('What it cannot see', p('', g.unseen)),
        p('fine', `Until ${J.at(s, 'receipt')} one tap takes it back, in about 2 minutes. After that ${J.yesBy(s) ? `${J.yesBy(s)} has to say yes at GitHub` : 'GitHub asks you'} first.`), orElse([['broke', J.sees(s) || g.id === 'report' ? 'something breaks after 4 minutes' : 'your app stops answering after 4 minutes']])],
      foot: [later(30), quiet('Undo now', 'undo')],
    };
  },

  receipt: state => {
    const s = J.shown(state), past = state.look != null, g = J.goalOf(s), live = s.end === 'live';
    const asked = block(s.asker ? `${s.asker} asked, and you started it` : 'You asked', p('', J.wordsOf(s))), use = ['Used', `${J.tokens(J.used(s))} of ${J.tokens(s.limit)} tokens`, `${J.dollars(J.used(s)).replace('about', 'About')}. Paid to Anthropic. The first reading is not in it.`];
    const may = words => !past && ['It may now', 'Read only', words], back = text => main(past ? 'Back' : text, 'home');
    // what did not stay live: what it is now, and what is left of the work
    const rest = J.asBefore(state) ? 'Your app is as it was.' : 'Everything else it did stays live.', after = J.sequel(state), kept = state.kept.some(k => k.goal === s.goal && (k.fell || k.stopped));
    const waiting = kept ? 'The change is kept, and waits for you on your home page.' : 'You can give it the same goal again.';
    const gone = {
      undone: { title: `Undone. ${rest}`, now: g.returns, left: past ? waiting : 'The change is kept in its own copy. If you say what was wrong, it goes on from there, now or later.' },
      broke: { title: 'Something broke, so it put the old version back', now: `${g.fault} Four minutes after it went live it had put the old version back. ${g.returns}`,
        left: past ? waiting : `The change is kept in its own copy. It knows why it broke and can put that right. ${J.backSays(s)} Then it asks you again.` },
      handed: { title: 'Done on a copy. We could not put it live.', now: state.confirmed.includes(s.goal) ? 'You said that you handed it over, and that you saw it work.' : `You said that you handed it over. Whether it is live there, we cannot see.${g.id === 'mail' ? ' Order something yourself and look.' : ' Look for yourself.'}`, left: 'The change and its files are kept here.' },
      dropped: { title: 'Not put live. Your app stayed as it was.', left: 'Nothing: you deleted the change. You can give it the same goal again.' },
      cut: { title: 'Ended when you disconnected GitHub. Nothing went live.', left: 'Nothing: what it had made from your code was deleted with it. You can give it the same goal again.' },
      stopped: { title: `${s.halt != null ? 'You stopped it' : 'Stopped at your limit'}. ${J.wasLive(s) ? 'Nothing of it is live.' : 'Nothing went live.'}`, left: past ? 'Nothing: you deleted the change it wrote.' : 'The change so far is kept in its own copy. It can go on from there.' },
    }[s.end];
    if (after) return {
      title: `${{ broke: 'Put back', undone: 'Undone', dropped: 'Not put live', cut: 'Ended', stopped: 'Stopped', handed: 'Handed over' }[s.end]} on ${s.day}. ${!after.live ? { approve: 'It was changed, and waits for you.', limit: 'It stopped at your limit, and waits for you.' }[after.stands] || 'It is being worked on again.' : after.since ? `Live since ${after.since}.` : 'It is live now.'}`,
      body: [asked, block('What came after', p('', after.live ? 'It was worked on once more after this, and then went live.' : 'The same goal was taken up again. Nothing of it is live.')), facts([use])],
      foot: [back('Back'), after.at != null && quiet('See the one that is live', 'newer')],
    };
    const open = !!g.unseen && !state.confirmed.includes(s.goal);          // nobody has seen it work
    if (!live) return {
      title: gone.title,
      body: [s.end === 'undone' && list([['yes', 'The old version is back'], ...(s.cloud === false ? [] : [['yes', 'Your app answers']])]), asked, gone.now && block(s.end === 'broke' ? 'What happened' : 'What that means', p('', gone.now)), s.end === 'handed' && !state.confirmed.includes(s.goal) && add(el('div', 'row'), quiet(g.mine || 'I looked, and it works', 'came')), block('What is left of it', p('', gone.left)), s.end === 'handed' && add(el('div'), forThem(s, g), files(g)), facts([use, may(s.end !== 'stopped' ? 'Its right to change your app has ended.' : `It no longer works on its copy. ${J.wasLive(s) ? 'Your app is as it was.' : 'This goal never touched your app.'}`)].filter(Boolean))],
      foot: past ? [back('Back')] : { stopped: s.halt != null ? [main('Back to your app', 'home'), quiet(`Let it go on from ${J.tokens(s.halt)}`, 'on')] : [main(`Go on from ${J.tokens(s.limit)}`, 'on'), quiet('Back to your app', 'home')], broke: [main('Let it put that right', 'retry'), quiet('Back to your app', 'home')],
        undone: [main('Say what was wrong', 'wrong'), quiet('Back to your app', 'home')] }[s.end],
    };
    return {
      title: open ? 'Live, and your app answers' : 'Done, and it works',
      body: [map({ ...mended(s), [g.part]: { kind: open ? 'mended unsure' : 'mended' } }, `${partName(g)}: ${open ? 'changed, not seen to work yet' : 'mended'}`, J.sees(s)), add(el('div', 'say'), g.unseen && p('fine', 'Proved on its own copy'), p('big', g.proof), p('fine', `Live since ${past ? s.day : J.at(s, 'watching')}, watched for 30 minutes`)),
        open && add(block('What it cannot see', p('', g.unseen)), add(el('div', 'row'), !state.cut && quiet(g.mine, 'came'), J.choices(state).some(c => c.id === 'report') && quiet('Let your app report it', 'report'))), asked,
        facts([['Checked', `${J.checked(s)[0]} checks passed`, 'A second agent read the change.'], use, may('Its right to put live ended with this change.')].filter(Boolean)),
        block('Not done', p('', g.left))],
      foot: [back('Choose what is next'), !state.cut && quiet('Undo this change', 'undo')].filter(Boolean),
    };
  },

  undo: state => {
    const s = J.shown(state), g = J.goalOf(s), { others, watches } = J.undoSays(state), asked = J.undoAsked(state), host = J.yesBy(state);
    return {
      title: asked ? `The undo waits for ${J.askedOf(state)}` : 'Undo this change?',
      body: [add(el('blockquote'), p('', J.wordsOf(s))),
        facts([['What happens', g.returns], ['Stays', g.stays], ['Takes', J.newer(state) ? 'About 12 minutes' : 'About 2 minutes', `From ${asked || host ? 'their' : 'your'} yes at GitHub${J.newer(state) ? ', the test first' : ''}. It uses no tokens.`]]),
        others && p('', others),
        host && asked && orElse([['host', `${J.yesBy(state)} says yes`]]),
        !asked && p('fine', `The right to write ended 30 minutes after this went live, so ${J.yesBy(state) ? `${J.yesBy(state)} has to say yes at GitHub again.` : `GitHub asks you again: pick only ${J.REPOS[0]} there.`}${watches ? ' Then it checks that your app answers.' : ' Railway is not connected, so it cannot see whether your app runs after that. Look at it yourself.'}`), handUndo(state)],
      foot: asked ? [p('fine next', 'We email you when they answer.'), quiet(host ? 'Ask again' : 'They said yes: undo it', 'yes'), quiet('Leave it live', 'not')] : [main(host ? 'Ask them to undo it' : 'Undo it at GitHub', 'yes'), quiet('Leave it live', 'not')],
    };
  },

  home: s => s.cut ? blind(s) : lit(s),

  /* ---------- the settings ---------- */

  settings: s => {
    const says = J.settingsSays(s);
    return {
      title: says.title,
      body: [add(el('div', 'picks'), opens(icon(PEOPLE), 'People', says.people, 'people'), opens(icon(PLUG), 'Connections', says.links, 'links'), opens(icon(GAUGE), 'Limits and use', says.usage, 'usage'), opens(icon(PERSON), 'Your account', says.account, 'account'))],
      side: [block('What was changed here', s.acts.length ? acts(s) : p('', 'Nothing yet. Who changes a role, a connection or a limit stands here afterwards.'))],
      foot: [main('Back to your app', 'home')],
    };
  },

  /* four steps, the highest first: the band is as wide as what they may do, as on the path */
  people: s => {
    const ol = el('ol', 'ladder'), all = J.team(s);
    for (const role of J.ROLES) {
      const here = all.filter(q => q.role === role.id), ul = el('ul');
      for (const q of here) {
        const b = button('someone', null, go('open', q.you ? null : q.mail));
        ul.append(add(el('li'), add(b, face(q), add(el('span'), el('b', '', q.mail), (q.you || !q.in) && el('small', '', q.you ? 'You' : q.old ? 'The link ran out' : `Invited on ${q.sent}, not here yet`)), icon(NEXT))));
      }
      ol.append(add(el('li', 'r-' + role.id), el('i'), add(el('div'), el('h3', '', role.name), p('fine', role.can), here.length > 0 && ul)));
    }
    return {
      title: J.peopleSays(s),
      body: [p('fine', 'Each may also do all that stands below.'), ol],
      foot: [main('Invite someone', 'invite'), quiet('Back to settings', 'back')],
    };
  },

  invite: s => {
    const box = el('input'), label = el('label', '', 'Their email address'), form = el('form', 'write'), send = el('button', 'main', 'Send the invitation');
    Object.assign(box, { type: 'email', id: 'words', autocomplete: 'off', placeholder: 'ines@crumb.example', value: s.guest.mail });
    box.setAttribute('inputmode', 'email');
    box.enterKeyHint = 'send';
    box.oninput = () => { now.state = J.act('invite', now.state, 'typing', box.value).state; keep(); };
    label.htmlFor = 'words';
    form.noValidate = true;
    form.id = 'mailform';
    form.onsubmit = e => { e.preventDefault(); go('send', box.value)(); };
    send.type = 'submit';
    send.setAttribute('form', 'mailform');
    if (atField(s)) box.setAttribute('aria-invalid', 'true');
    return {
      title: 'Who should come in?',
      body: [add(form, label, box, nothing(s, box)), block('What may they do? Each includes what stands below it.', roles(J.ROLES.filter(r => r.id !== 'own'), s.guest.role)), s.guest.role === 'decide' && p('fine', J.atGitHub(s)),
        p('fine', 'They get a link that works once, for 7 days, and only for this address. You can change what they may do at any time, also make them an owner once they are here.')],
      foot: [send, quiet('Not now', 'back')],
    };
  },

  person: s => {
    const q = J.personOf(s);
    if (!q) return {
      title: 'You own this app here',
      body: [add(el('div', 'who-is'), face(J.team(s)[0]), p('', J.team(s)[0].mail)), p('lead', 'You may do everything here. Nobody can change their own role, so the app always has an owner.'),
        p('fine', s.people.some(o => o.in && o.role === 'own') ? 'The other owner can change what you may do.' : 'To hand it over, make somebody else an owner first. They can then change what you may do.')],
      foot: [main('Back to people', 'back')],
    };
    const wish = s.wish || q.role, can = q.in && J.maySuggest(q) && J.choices(s).length > 0;
    return {
      title: q.in ? `${q.mail} ${J.roleOf(q.role).says}` : q.old ? `The link for ${q.mail} ran out` : `${q.mail} has not come yet`,
      body: [!q.in && p('lead', q.old ? 'They did not open it in time. Send a new one, or leave it.' : `We sent the link on ${q.sent}. It works once, for 7 days, and only for this address.`),
        !q.in && !q.old && add(el('div', 'row'), quiet('Send it again', 'again')),
        block('What may they do? Each includes what stands below it.', roles(J.ROLES.filter(r => q.in || r.id !== 'own'), wish)),
        wish === 'decide' && p('fine', J.atGitHub(s)),
        add(el('details', 'gone'), add(el('summary'), el('span', '', q.in ? 'Take away their access' : 'Take the invitation back'), icon('M6 9.5l6 6 6-6', 'more')),
          p('', q.in ? 'They are out at once. Goals they gave stay on your list, and what they started goes on. What they may do at GitHub or Railway themselves is not changed by this.' : 'The link stops working at once.'), button('delete', q.in ? 'Take it away now' : 'Take it back now', go('remove'))),
        (can || (!q.in && !q.old)) && orElse([can ? ['suggest', 'they suggest a goal'] : ['old', 'they do not open it for 7 days']])],
      foot: s.wish ? [s.wish === 'own' && p('fine next', 'They can then also change what you may do, and take away your access.'), main(J.roleOf(s.wish).let, 'save'), quiet('Leave it as it is', 'role', q.role)].filter(Boolean) : q.in ? [main('Back to people', 'back')] : [q.old ? main('Send a new link', 'again') : example('they open the link', 'accept'), quiet('Back to people', 'back')],
    };
  },

  /* one card for each tool: what it allows, whether it works, who connected it, and what one can do. After disconnecting: what is left to do there */
  links: s => {
    const seen = J.ready(s), watched = s.stands === 'watching';
    const cut = (name, text, way) => fold('gone', name, p('', text), button('delete', 'Disconnect it now', go(way)));
    const now = which => p('stands', `${J.seen(s, which)}. Connected by ${J.madeBy(s, which)}, ${s.since[which] || 'Wednesday'}.`);
    const tries = (which, ...more) => add(el('div', 'row'), s.tried === which ? off(quiet('Tried just now', 'try', which)) : quiet('Try now', 'try', which), ...more);
    const name = (b, tool) => { b.setAttribute('aria-label', `${b.textContent}: ${tool}`); return b; };
    const todo = (which, title, text) => s.todo[which] && add(el('div', 'todo'), el('b', '', title), p('', text), name(quiet('I have done it', 'done', which), title));
    const choose = s.code === 'all' && !seen, host = !seen && J.hostOf(s), waits = s.code === 'asked' ? 'Waits for its owner, whom GitHub has asked.' : s.code === 'answered' ? 'Its owner said yes. You finish it.' : host ? `Waits for ${s.host}, in whose account the code is.` : s.code === 'all' && 'GitHub lets it into all of them. Which one is your app?';
    const code = !seen ? link('GitHub', 'Your code', waits || (s.cut ? 'You disconnected it. What it had read is deleted, and at GitHub nothing is left to do.' : 'It cannot read your code.'), waits ? 'waits' : '', null, choose ? 'Choose one' : s.code === 'answered' && 'Answered')
      : link('GitHub', s.repo, s.code === 'all' ? 'Read your code. GitHub would also let it into your other repositories.' : 'Read your code, this one repository', 'on', add(el('div'), now('code'), tries('code', s.code === 'all' && quiet('Let it into one only', 'narrow')), !watched && cut('Disconnect GitHub', J.cutSays(s), 'offCode')), 'Works');
    const cloud = s.cloud ? link('Railway', J.REPOS[0], 'See whether your app runs, this one project', 'on', add(el('div'), now('cloud'), tries('cloud'), !watched && cut('Disconnect Railway', 'If you disconnect it, it can no longer see whether your app runs, and what it had read there is deleted at once. It can still read the code and work on goals. Nothing goes live until you connect it again: nobody would notice if your app stops.', 'offCloud')), 'Works')
      : s.lost ? link('Railway', 'Your live app', `Since ${s.lost} Railway no longer lets it in. Somebody may have taken the right back there. It cannot see whether your app runs.`, 'waits', tries('cloud'), 'Ended')
      : link(s.runs === 'Somewhere else' ? 'Another place' : s.runs || 'Railway', 'Your live app', s.runs ? 'It cannot be connected yet, so nothing can go live from here.' : 'Whether it runs. Without it nothing can go live.', '', todo('cloud', 'Still to do at Railway', 'Our way in is deleted. Railway still lists Harness: take it off under “Account settings”, “Authorized apps”. Only you can.'));
    const means = 'Think with your key, up to your limits', old = todo('key', 'Still to do at Anthropic', `Our copy is deleted, but the ${s.todo.key === 'old' ? 'old ' : ''}key still works there. Delete it in the Console, under “API keys”.`);
    const away = `No goal can start or go on without it.${s.stands === 'working' ? ' The one at work stops where it is, and nothing of it is lost.' : ''} What waits for your yes can still go live.`;
    const model = s.key === 'on' ? link('Anthropic', 'The key for the model', means, 'on', add(el('div'), now('key'), tries('key', quiet('Put in a new key', 'key')), old, cut('Take the key away', away, 'offKey')), 'Works')
      : s.key === 'refused' ? link('Anthropic', 'The key for the model', 'Anthropic no longer takes it. It ran out, was deleted there, or is not paid. No goal can go on.', 'waits', tries('key', quiet('Put in a new key', 'key')), 'Refused')
      : s.key === 'full' ? link('Anthropic', 'The key for the model', 'Your own limit there is reached. Raise it at Anthropic, and the goal can go on.', 'waits', tries('key', quiet('Put in a new key', 'key')), 'Limit reached')
      : link('Anthropic', 'The key for the model', 'Without a key no goal can start.', '', add(el('div'), old, quiet('Put in a key', 'key')));
    const strange = [s.cloud && !watched && ['lost', 'Railway ends it without a word'], J.hasKey(s) && ['refused', 'Anthropic no longer takes the key']].filter(Boolean);
    return {
      title: J.mayNow(s).links,
      body: [add(el('div', 'links'), ...(J.hasKey(s) ? [code, cloud, model] : [model, code, cloud])), watched && p('told', 'GitHub and Railway can be disconnected once it has stopped watching, in 30 minutes at most. Until then it must be able to put the old version back. At their own pages you can take back a right at any time.'),
        strange.length > 0 && orElse(strange)],
      side: [rightsOf(s)],
      foot: !seen ? [main(choose ? 'Choose your app' : waits ? 'See how it stands' : 'Connect GitHub again', 'code'), quiet('Back to settings', 'back')] : !s.cloud && !s.runs ? [main(s.lost ? 'Connect Railway again' : 'Connect Railway', 'cloud'), quiet('Back to settings', 'back')] : ['off', 'refused'].includes(s.key) ? [main(s.key === 'off' ? 'Put in a key' : 'Put in a new key', 'key'), quiet('Back to settings', 'back')] : [main('Back to settings', 'back')],
    };
  },

  usage: s => {
    const pick = s.wish || s.month, rows = J.where(s), went = el('ul', 'went');
    const seg = segmented(Object.fromEntries(J.months(s).map(([n]) => [n, J.tokens(n)])), String(pick), n => { stay('pick', +n); $(`#screen [data-k="Limit for a month:${n}"]`).focus({ preventScroll: true }); }, 'Limit for a month');
    seg.classList.add('priced');
    for (const [n, ok] of J.months(s)) { const b = seg.querySelector(`[data-k$=":${n}"]`); b.disabled = !ok; b.append(el('small', '', J.dollars(n))); }
    for (const r of rows) {
      const bar = el('i');
      bar.style.width = r.n / s.month * 100 + '%';          // against the month, as the bar above
      went.append(add(el('li'), add(el('div'), el('span', '', r.words), el('b', '', J.tokens(r.n))), add(el('div', 'track'), bar)));
    }
    return {
      title: `At most ${J.tokens(s.month)} tokens a month for goals, ${J.dollars(s.month)}`,
      body: [month(s), block('The most it may use in a month', seg, p('told', J.usageSays(s))),
        block('What always holds', list([['yes', 'Each goal has a limit of its own, and stops there to ask'], ['yes', 'No goal starts that the month has no room for'], ['yes', `Every owner gets an email at ${J.tokens(s.month * .8)}, and when nothing more can start`]]))],
      side: [block('Where it went this month', rows.length ? went : p('', 'No goal has used anything yet.')), block('On top, once', p('', `Reading your app: ${J.tokens(J.READ.used)} tokens, ${J.dollars(J.READ.used)}. It is no goal, and not in the numbers here.`)),
        block('Your own wall at Anthropic', p('', 'You pay Anthropic for all of it, with your key. The limit you set for the workspace there holds too, whatever stands here.'))],
      foot: s.wish ? [main(`Set it to ${J.tokens(s.wish)}`, 'save'), quiet(`Leave it at ${J.tokens(s.month)}`, 'leave')] : [main({ home: 'Back to your app', budget: 'Back to this goal', limit: 'Back to the question' }[s.back] || 'Back to settings', 'back')],
    };
  },
};

/* a goal they stopped by hand may go on, but the month has not the room for all they had allowed: nothing of that changes without their word */
function short(s) {
  const says = J.shortSays(s), room = J.roomFor(s), later = quiet('Leave it for later', 'stop'), raise = room < s.limit;
  return {
    asks: says.asks, title: says.title,
    body: [add(el('blockquote'), p('', J.wordsOf(s))), p('lead', says.text), meter(s, s.halt)],
    foot: room > s.halt ? [main(`Go on up to ${J.tokens(room)}, ${J.dollars(room)}`, 'more'), raise && quiet('Change the month’s limit', 'usage'), later] : [main('Change the month’s limit', 'usage'), later],
  };
}
/* home while GitHub is disconnected: what it knew is gone, so it says only what it did */
const blind = s => ({
  title: J.homeSays(s).title,
  body: [p('lead', J.ready(s) ? 'It reads it once, in about 6 minutes and with up to 2M tokens, and then goes on here. Your app runs as before.' : s.code === 'all' ? 'GitHub lets it in. Say which repository is your app, and it can read it.' : s.code ? 'It is not connected yet: GitHub waits for an answer. Your app runs as before.' : 'GitHub is disconnected, and what it had read is deleted. Your app runs as before.'),
    s.kept.length > 0 && block('Waits until it can read your code again', list(s.kept.map(k => ['now', J.wordsOf(k), k.asker && 'Suggested by ' + k.asker])))],
  side: [thisMonth(s), didBlock(s)],
  foot: [main(J.ready(s) ? 'Let it read your app' : s.code === 'all' ? 'Choose your app' : s.code ? 'See how it stands' : 'Connect GitHub again', 'connect')],
});
const thisMonth = s => block('This month', month(s), J.monthSays(s) && p('told', J.monthSays(s)), quiet('Change the limit', 'usage'));
const didBlock = s => block('What it did', s.log.length ? add(el('div', 'did'), ...s.log.map((e, i) => opens(icon(END[e.end][0], e.end + (e.end === 'live' && s.done.includes(e.goal) && J.unsure(s, e.goal) ? ' unsure' : '')), J.wordsOf(e), `${END[e.halt != null ? 'halted' : e.end][1]}, ${e.day}. ${e.paid ? `${J.tokens(e.used - e.paid)} tokens more, ${J.tokens(e.used)} in all` : `${J.tokens(e.used)} tokens`}`, 'look', i)).reverse()) : p('', J.didSays(s)));
function lit(s) {
  const { asks, title } = J.homeSays(s), asked = s.stands === 'approve' && !!s.asked && !J.nowhere(s), key = J.keyTrouble(s), all = J.open(s), numbers = Object.fromEntries(all.map((g, i) => [g.id, i + 1])), free = all.filter(g => J.found(s).some(f => f.id === g.id)), broken = free.filter(g => g.id === 'mail'), care = free.filter(g => g.id !== 'mail');
  const more = J.choices(s).length > 0, live = J.liveSays(s), fault = broken.length > 0 && block(broken[0].bad ? 'Broken now' : 'May be broken', add(el('div', 'picks'), ...broken.map(g => opens(number(g, numbers[g.id]), g.title, g.seen, 'pick', g.id)))), leg = s.stands === 'working' && J.leg(s);
  const under = {
    approve: () => [p('lead', asked ? 'Nothing is live yet. We email you when they answer.' : 'Nothing goes live until you have looked at it.')],
    limit: () => [add(el('blockquote'), p('', J.wordsOf(s))), p('lead', 'The change so far is kept. The live app is as it was.')],
    working: () => [add(el('blockquote'), p('', J.wordsOf(s))), meter(s, leg.now), p('lead', key ? 'It stopped where it was. Nothing is lost, and until then nothing is used.' : 'This goal needs nothing from you. A message comes when it is ready, or if it needs you.')],
    watching: () => [add(el('blockquote'), p('', J.wordsOf(s))), p('lead', `${breaks(s)}, it puts the old version back and tells you.`)],
  }[s.stands] || (key && (() => [p('lead', 'No goal can start or go on until then. Your app runs as before.')])) || (s.lost && (() => [p('lead', `Since ${s.lost} it cannot see whether your app runs, and can put nothing live. What it knew stays below.`)]));
  // what is broken comes first of what waits; and it stands under the field, but before it when it is about what is broken now
  const waiting = s.kept.length > 0 && block(s.stands ? 'Next, when you start it' : s.kept.some(k => k.stopped || k.fell) ? 'Waits for you' : 'Waits for your start', add(el('div', 'links'), ...s.kept.map((k, i) => [k, i]).sort((a, b) => (b[0].goal === 'mail') - (a[0].goal === 'mail')).map(([k, i]) => waits(s, k, i, numbers))));
  const soon = !s.stands && s.kept.some(k => k.goal === 'mail' && k.fell);
  return {
    asks, title, quietly: asked,
    // what is broken stands first; but a question about a goal keeps that goal's own lines beside it
    body: [...(asks ? [...under(), fault] : under ? [fault, ...under()] : [fault, soon && waiting, field(s, 'What should it do next?'), more && tries()]),
      !soon && waiting,
      under && more && add(el('div', 'row'), quiet('Write the next goal', 'new')), !under && !more && again()],
    side: [add(el('div', 'app'), theApp(s, all), live && p('live', live), !J.reports(s) && J.choices(s).some(g => g.id === 'report') && quiet('Let your app report them', 'pick', 'report')),
      care.length > 0 && block('Could be better', add(el('div', 'picks'), ...care.map(g => opens(number(g, numbers[g.id]), g.title, null, 'pick', g.id)))),
      s.cloud === false && !(s.lost && !s.stands) && add(el('div', 'hint'), p('', s.lost ? `Since ${s.lost} Railway no longer lets it in. It cannot see whether your app runs, and can put nothing live.` : s.runs ? `Your app runs at ${J.runsAt(s)}, which cannot be connected yet. Nothing can go live from here.` : 'Railway is not connected. It cannot see whether your app runs, and can put nothing live.'), !s.runs && quiet(s.lost ? 'Connect it again' : 'Connect Railway', 'cloud')),
      thisMonth(s), didBlock(s)],
    foot: key ? [s.key === 'full' ? main('Go on', 'on') : main(s.key === 'off' ? 'Put in a key' : 'Put in a new key', 'key'), s.stands && quiet('See how far it is', 'open')].filter(Boolean) : s.stands ? [(asked ? quiet : main)({ approve: 'Look at the change', limit: 'See what is left', working: 'See how far it is', watching: 'See what it watches' }[s.stands], 'open'), leg ? later(Math.ceil(leg.minutes * .4)) : s.stands === 'watching' && later(30)].filter(Boolean)
      : [s.lost ? main('Connect Railway again', 'cloud') : first(s)],
  };
}

/* the month against its limit: what is used, and in a lighter tone what may still come */
function month(s, ahead) {
  const n = J.monthUsed(s), m = el('div', 'meter'), bar = el('div', 'track'), part = (cls, v) => { const i = el('i', cls); i.style.width = Math.min(100, v / s.month * 100) + '%'; return i; };
  bar.append(part('', n));
  if (ahead) bar.append(part('may', ahead.most - n));
  return add(m, add(p(''), el('b', '', J.tokens(n)), ` of ${J.tokens(s.month)} tokens used`, ahead ? `, up to ${J.tokens(ahead.most)} with ${ahead.both ? 'both goals' : 'this goal'}. ${J.costSays(s, ahead.most).replace('about', 'About')}` : `, ${J.costSays(s)}`), bar);
}

/* tokens used against the limit, one bar */
function meter(s, n) {
  const m = el('div', 'meter'), bar = el('div', 'track'), i = el('i');
  i.style.width = Math.min(100, n / s.limit * 100) + '%';
  bar.append(i);
  return add(m, add(p(''), el('b', '', J.tokens(n)), ` of ${J.tokens(s.limit)} tokens used, ${J.dollars(n)}`), bar);
}

/* ---------- the screen, and the steps under it ---------- */

function drawScreen() {
  const box = $('#screen'), { asks, quietly, at: whose, title, body, side, foot } = screens[now.step](now.state);
  const of = place(), { told } = now.state;
  const head = whose ? add(el('div', 'top theirs'), el('span', '', `${whose}’s own page`))
    : add(el('div', 'top'), svgLogo(), el('span', '', of.id === 'signin' || (of.id === 'connect' && !J.ready(now.state)) ? 'Harness' : APP),
      now.step === 'home' ? button('me', 'Settings', go('settings')) : now.step === 'connect' && now.state.scanned ? button('me', 'Home', go('app')) : J.leads(now.step, 'account') && now.step !== 'settings' ? button('me', 'Account', go('account')) : J.leads(now.step, 'home') && button('me', 'Home', go('home')));
  const h2 = el('h2', '', title);
  h2.tabIndex = -1;
  const once = told && !atField(now.state) && p('told-once', J.toldOf(now.state));          // an empty field says so itself
  if (once) { once.id = 'told'; once.tabIndex = -1; once.setAttribute('role', 'status'); }
  const beside = side && add(el('div', 'b'), ...side), wide = full && !NARROW.matches;
  const inside = add(el('div', 'in'), add(el('div', 'a'), once, told === 'dropped' && now.state.taken && add(el('div', 'row'), quiet('Put it back', 'back')), asks ? add(el('div', 'asks' + (quietly ? ' theirs' : '')), p('', asks), now.step === 'approve' ? long(h2) : h2) : h2, ...body), beside);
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
    const { at, minutes } = times[step.id] || { at: 'Later' }, on = !!now.step && place().id === step.id;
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
  ['It shows what it knows before it asks for a goal.', 'The scan needs only the right to read, and a key for the model. The customer sees that it understands the app before a goal or a limit comes up.'],
  ['The key comes after Connect.', 'It is the hardest step for somebody who does not program. By then they have seen what it may do, and the next thing they see is their own app.'],
  ['A right is given at the step that needs it.', 'Reading at Connect, its own copy at Budget, the live app at Approve, for this one change. After that it can only read again.'],
  ['The limit comes after the goal.', 'A guess needs a goal to guess about. Before that a limit would be a number from nowhere.'],
  ['A person taps before anything goes live.', 'For the first change always. Later the customer may let small ones through by a rule.'],
];
const OPEN = [
  ['Who signs in first?', 'This path is for one person with a live app, who invites others later, from Settings. A company would first add its team and its own rules, as one more screen after Connect.'],
  ['Is one yes enough?', 'Here one person who decides can start a goal and put it live. Safer for a team: a second person must say yes, or never the one who gave the goal. For a shop with two people that would mostly mean waiting.'],
  ['Whose key for the model?', 'Here the customer’s own: it is the only way that Anthropic’s terms allow for sure today. If Anthropic lets us use ours, the step can go, and the first reading can be on us.'],
  ['Repository and cloud account together?', 'Here both on one screen, and the cloud can wait. Without it nothing can go live, so Approve asks for it again.'],
  ['Errors first, or the emails first?', 'Here the emails, as they may cost orders today. With the errors first, each later change could be seen to work with real customers.'],
  ['One app at GitHub, or two?', 'GitHub gives an app the same rights at every customer. Here it is two: one that only reads, and one that may write, asked for at each Approve and taken off after it. One app would hold the right to write from the first day.'],
  ['One goal at a time?', 'Here yes: a second goal waits, and starts only at a tap. Two at once would be faster, but two changes can get in each other’s way, and the limits are harder to follow.'],
  ['Live at once, or at a quiet hour?', 'Here at once, after the yes: the customer is there and can look. A quiet hour would disturb fewer people, but the right to write would last longer, and nobody would be awake.'],
  ['What is the first limit for a month?', 'Here 60M tokens (about $26), about four goals. It must be there before the first start, so that nobody is surprised; the customer can change it in the settings.'],
  ['When does the customer pay us?', 'No screen asks for it yet. The likely place is Budget, before the start, once pricing is decided.'],
];
function drawWhy() {
  const part = (title, rows, cls) => {
    const s = el('div', 'reasons ' + cls), dl = el('dl');
    for (const [name, text] of rows) dl.append(add(el('div'), el('dt', '', name), el('dd', '', text)));
    return add(s, el('h2', '', title), dl);
  };
  $('#why').replaceChildren(part('Why in this order', WHY, 'order'), part('Chosen for now: say no to any of them', OPEN, 'open-now'));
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
  fresh();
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
  // before the page was read there is nothing newer to keep
  const was = now.step && kept && J.returned(step || 'home', kept, now.step, now.state);
  now = was && was.state !== kept ? J.opened(step ? was.step : null, was.state) || { step: null, state: was.state } : J.opened(step, kept) || { step: null, state: J.opened('signin', kept).state };
  if (was && was.state !== kept) history.replaceState({ ...history.state, state: now.state }, '', address(now.step));
  adding = null;
}

function start() {
  history.scrollRestoration = 'manual';
  $('h1').tabIndex = -1;
  era = (history.state && history.state.era) || 0;
  read();
  if (!history.state || !history.state.state) history.replaceState({ ...history.state, state: now.state, era }, '');          // also the entry the visit began with knows its state, so that Back can tell what came after it
  drawWhy();
  draw(true);
  addEventListener('popstate', e => { read(); arrive(true, (e.state && e.state.y) || 0); });
  NARROW.addEventListener('change', () => draw(false));
  $('#page').setAttribute('aria-busy', false);
  let width = innerWidth, again = 0;
  // the finger's own time: on a slow phone it can be down already while the new screen is still being drawn
  addEventListener('pointerdown', e => { down = { at: e.timeStamp, type: e.pointerType }; }, true);
  addEventListener('pointercancel', () => { down = null; }, true);          // it was a swipe
  addEventListener('click', guard, true);
  $('#screen').addEventListener('click', e => { const s = e.target.closest('summary'); if (s) { fresh(); requestAnimationFrame(() => reveal(s.parentElement)); } });
  addEventListener('scroll', () => { if (performance.now() < brought) fresh(); }, true);
  addEventListener('resize', typing);
  addEventListener('resize', () => { if (innerWidth !== width) { width = innerWidth; clearTimeout(again); again = setTimeout(Glass.glass, 250); } });
  document.fonts.load('500 14px F').catch(() => {}).then(() => requestAnimationFrame(() => setTimeout(Glass.glass, 0)));
}
document.addEventListener('DOMContentLoaded', start);
})();
