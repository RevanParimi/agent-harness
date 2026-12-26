/* The Rules page: what the harness may do by itself, within which limits, and what it never does; the hours of the app, the models, and the owner's own
   decisions. Shown, never changed here. At first the name and the condition in a few words; the sentence, the proof and the whole of a list open beside the
   page. It draws what rulelogic.js worked out from rules.json. A rule, a decision and each of those lists has an address of its own (?rule=…).
   Everything from the files is put on the page as text, never as HTML. */
(function () {
'use strict';
const L = RuleLogic;
const { $, el, svg, button, keyed, colour } = Parts;

let got = null, view = null, reads = 0;
let reading = null, back = null;                       // what is open beside the page: { id, from, up }, `up` the list there that it was opened from; and that list, with how far it was read

const asked = () => new URLSearchParams(location.search).get('rule');
const addressOf = id => 'rules?rule=' + encodeURIComponent(id);
const words = (cls, text) => el('span', cls, text);

/* a shut lock: code holds it. A note: it is only written. */
const MARKS = { half: 'M5.5 8.2h7v5h-7zM7 8.2V6.4a2 2 0 0 1 3.9-.5', lock: 'M5.5 8.2h7v5h-7zM7 8.2V6.6a2 2 0 0 1 4 0v1.6', note: 'M6 6.4h6M6 9h6M6 11.6h3.5', free: 'M5 9.4l2.7 2.7L13 6.6', gap: 'M6 6l6 6M12 6l-6 6', thin: 'M6 9h.01M9 9h.01M12 9h.01' };
function mark(kind) {
  const s = svg('svg', { viewBox: '0 0 18 18', class: 'rk ' + kind, 'aria-hidden': 'true' });
  svg('circle', { cx: 9, cy: 9, r: 8.25 }, s);
  svg('path', { d: MARKS[kind] }, s);
  return s;
}

const panel = (id, title, side) => {
  const p = el('section', 'p'), head = el('div', 'ph');
  p.id = id;
  head.append(el('h2', '', title), ...(side ? [el('span', 'mut', side)] : []));
  p.append(head);
  return p;
};
/* a row that opens what it names; `inner`: it stands in a list beside the page, to which its Back leads */
function row(id, inside, { inner, key } = {}) {
  const k = key || (inner ? 'in:' : 'rule:') + id, b = keyed(k, button('tk flat op', null, () => read(id, k, inner && reading)));
  b.append(...inside);
  return b;
}
/* what is only named here, and told in full beside the page */
const more = (id, text) => keyed('rule:' + id, button('rest', text, () => read(id, 'rule:' + id)));

/* ---------- what it may do ---------- */

function may() {
  const p = panel('may', 'What it may do'), key = el('p', 'rkey'), box = el('div', 'mays');
  for (const k of view.key) { const s = words('', k.says); s.prepend(mark(k.mark)); key.append(s); }
  p.firstChild.append(key);
  for (const place of view.places) {
    const col = el('section', 'mcol ' + (place.key === 'ask' ? 'asked' : place.key)), list = el('ul');
    const add = (id, kind, name, sub, extra, how) => { const li = el('li'), what = words('what'); what.append(name, ...(sub ? [words('sub', sub)] : []), ...extra); li.append(row(id, [mark(kind), what], how)); list.append(li); };
    if (place.key === 'ask') for (const [n, a] of (view.asks || []).entries()) add('asks', 'note', words('name', a.name), a.more, [], { key: 'rule:asks:' + n });
    for (const r of place.list) {
      const name = words('name', r.name);
      if (r.mark !== 'free') name.append(words('vh', ` (${r.word.toLowerCase()})`));
      add(r.id, r.mark, name, r.short, ['gap', 'off', 'gone', 'unknown'].includes(r.state) ? [words('bad', r.word)] : []);
    }
    col.append(el('h3', '', place.name), list);
    if (place.key === 'ask') col.append(el('p', 'mut', view.asks ? 'Only written, not held by code.' : 'What it must ask you cannot be read.'));
    box.append(col);
  }
  p.append(box, el('p', 'mut foot1', view.reach));
  return p;
}
function asksFull(root) {
  const ul = el('ul');
  for (const a of view.asks || []) ul.append(el('li', '', a.name + (a.more ? `: ${a.more[0].toLowerCase()}${a.more.slice(1)}` : '') + '.'));
  root.append(el('h2', '', 'It has to ask you for'), ...(view.asks ? [ul] : [el('p', 'words', 'Your instructions cannot be read.')]),
    el('p', 'words', 'Only written, in your instructions: each session has to keep to it. Code stops only some of it, such as deleting production data without a backup.'));
}

/* ---------- the hours of the app ---------- */

function track(h, d) {
  const t = words('wt' + (h.other ? ' both' : ''));
  t.setAttribute('aria-hidden', 'true');               // the hours stand beside it in figures
  for (const [cls, list] of [['wo', d.open], ['ww', d.written]]) for (const x of list) { const i = el('i', cls); i.style.left = x.left + '%'; i.style.width = x.width + '%'; t.append(i); }
  if (d.now != null) { const i = el('i', 'wn'); i.style.left = d.now + '%'; t.append(i); }
  return t;
}
function axis() {
  const x = el('div', 'hx');
  x.setAttribute('aria-hidden', 'true');
  for (const at of [0, 6, 12, 18, 24]) { const s = words('', String(at).padStart(2, '0')); s.style.left = at / 24 * 100 + '%'; x.append(s); }
  return x;
}
/* a day: its name, its bar, and under the bar its hours in figures */
function day(h, d) {
  const line = el('div', 'wd');
  line.append(words('wl', d.name), track(h, d), words('ws', d.says));
  return line;
}
function state(h) {
  const now = el('p', 'state1');
  now.append(el('strong', h.start === 'now' ? 'is' : '', h.state), words('', h.next));
  return now;
}

function hours() {
  const h = view.hours, p = panel('hours', 'When the app may go out');
  if (!h) { p.append(el('p', 'mut', 'The hours cannot be read.')); return p; }
  const week = el('div', 'week');
  week.append(axis(), day(h, h.week[0]));
  p.append(state(h), week, more('week', h.more));
  return p;
}
function weekFull(root) {
  const h = view.hours;
  root.append(el('h2', '', 'When the app may go out'));
  if (!h) { root.append(el('p', 'words', 'The hours cannot be read.')); return; }
  const key = el('p', 'skey'), one = (cls, text) => { const s = words('', text); s.prepend(el('i', cls)); key.append(s); }, week = el('div', 'week');
  one('seen', 'Open');
  if (h.other) one('noted', 'In your instructions only');
  one('out', 'Now');
  week.append(axis(), ...h.week.map(d => day(h, d)));
  root.append(state(h), week, key);
  if (h.note) root.append(el('p', 'note1', h.note));
  root.append(...h.rules.map(text => el('p', 'words', text)));
  if (h.pushes) root.append(el('h3', '', 'What went out'), el('p', 'words', [h.pushes, h.outside].filter(Boolean).join(' ')));
}

/* ---------- which model does which work ---------- */

const dot = f => { const i = el('i', 'mdot'); i.style.background = colour('model', f); return i; };
function models() {
  const m = view.models, p = panel('who', 'Which model does what'), dl = el('dl');
  for (const r of m.rows) { const one = el('div'), dd = el('dd'); dd.append(dot(r.family), r.name); one.append(el('dt', '', r.few), dd); dl.append(one); }
  p.append(dl, ...(m.ran ? [] : [el('p', 'mut', 'What really ran cannot be read.')]), more('models', m.more));
  return p;
}
function modelsFull(root) {
  const m = view.models, dl = el('dl', 'who1');
  for (const r of m.rows) { const dd = el('dd'); dd.append(dot(r.family), el('strong', '', r.name), words('sub', r.effort)); dl.append(el('dt', '', r.what), dd); }
  root.append(el('h2', '', 'Which model does what'), ...(view.account ? [el('p', 'mut', `Account ${view.account}`)] : []), dl, el('h3', '', 'What really ran'));
  if (!m.ran) { root.append(el('p', 'words', 'What really ran cannot be read.')); return; }
  if (m.ran.n) {
    const bar = el('div', 'meter tall'), list = el('ul', 'ranby');
    bar.setAttribute('aria-hidden', 'true');
    for (const x of m.ran.parts) {
      const i = el('i'), li = el('li');
      i.style.flexGrow = x.n;
      i.style.background = colour('model', x.family);
      bar.append(i);
      li.append(dot(x.family), words('', x.says));
      list.append(li);
    }
    root.append(bar, list);
  }
  root.append(el('p', 'words', [m.ran.says, m.ran.other].filter(Boolean).join(' ')));
}

/* ---------- waiting, and the owner's decisions ---------- */

const pairs = (cls, list) => { const dl = el('dl', cls); for (const [value, text] of list) { const one = el('div'); one.append(el('dt', '', value), el('dd', '', text)); dl.append(one); } return dl; };
function waits() {
  const w = view.waits, calls = w.list.filter(x => x.calls), p = panel('halts', 'When a stuck session calls you');
  p.append(calls.length ? pairs('', calls.map(x => [x.value, x.calls])) : el('p', 'mut', 'These numbers could not be found.'));
  if (w.rest) p.append(more('halts', w.rest));
  return p;
}
const waitsFull = root => root.append(el('h2', '', 'How long it goes on, and when a stuck session calls you'), pairs('halts1', view.waits.list.map(x => [x.value, x.text])));

/* a decision is never its title alone: "Not now" says nothing */
const decision = (x, inner) => { const what = words('what'); what.append(words('name', x.name), words('sub', [x.day, x.says].filter(Boolean).join(' · ')), words('sub gist', x.text)); return row(x.id, [what], { inner }); };
function decisions() {
  const d = view.decisions, p = panel('yours', 'What you decided', d && `${d.all.length} on record`);
  if (!d) { p.append(el('p', 'mut', 'Your instructions cannot be read.')); return p; }
  const box = el('div', 'first3');
  box.append(...d.first.map(x => decision(x)));
  p.append(box);
  if (d.rest) p.append(more('yours', d.rest));
  return p;
}
function decisionsFull(root) {
  const d = view.decisions;
  root.append(el('h2', '', 'What you decided'));
  if (!d) { root.append(el('p', 'words', 'Your instructions cannot be read.')); return; }
  for (const g of d.groups) root.append(el('h3', '', `${g.name}: ${g.list.length}`), ...g.list.map(x => decision(x, true)));
}

const LISTS = { asks: asksFull, week: weekFull, models: modelsFull, halts: waitsFull, yours: decisionsFull };

/* ---------- one rule, or one decision ---------- */

function read(id, from, up) {
  if (up) back = { id: up.id, y: $('#detail').scrollTop, from };
  reading = { id, from: from || (reading && reading.from) || 'rule:' + id, up };
  sheet();
  $('#detail .dx').focus({ preventScroll: true });
}
function shut() {
  const { from, up } = reading;
  if (up && !Shell.left()) { history.back(); return; }       // to the list it was opened from: that has an address too
  reading = null;
  sheet();
  if (asked() && !Shell.left()) Shell.move('rules', () => {}, { instead: true });
  const again = from && document.querySelector(`[data-k="${CSS.escape(from)}"]`);
  if (again) again.focus({ preventScroll: true });
}

/* what opens beside the page leaves the page as it is, but for the row that is marked: a tap answers at once on a slow phone */
function sheet() {
  const root = $('#detail');
  for (const b of document.querySelectorAll('#page .tk')) b.classList.toggle('on', !!reading && b.dataset.k === 'rule:' + reading.id);
  if (!reading && root.hidden) return;
  const same = !root.hidden && root.dataset.id === (reading ? reading.id : ''), scrolled = root.scrollTop;
  root.dataset.id = reading ? reading.id : '';
  root.textContent = '';
  root.hidden = !reading;
  root.classList.toggle('slip', !!reading);
  Shell.over(reading && shut, reading && addressOf(reading.id));
  if (!reading) return;
  root.setAttribute('aria-label', 'Rule');
  const top = el('div', 'dtop'), r = view.rules.find(x => x.id === reading.id), d = !r && view.decisions && view.decisions.all.find(x => x.id === reading.id);
  top.append(keyed('d:back', button('dx', reading.up ? 'Back to the list' : 'Back to the rules', shut)));
  root.append(top);
  if (LISTS[reading.id]) LISTS[reading.id](root);
  else if (d) {
    root.append(el('h2', '', d.name), el('p', 'trust', d.says + '.'), ...(d.day ? [el('p', 'mut', `The newest date in it: ${d.day}`)] : []), el('h3', '', 'As it is written'), el('p', 'words', d.text));
  } else if (r) {
    const is = el('p', 'held1');
    is.append(mark(r.mark), words('', r.word));
    root.append(is, el('h2', '', r.name), el('p', 'trust', r.say));
    if (r.id === 'push' && view.hours) root.append(el('h3', '', 'The hours'), el('p', 'words', `${view.hours.state}. ${view.hours.next}`), el('p', 'words', view.hours.week[0].line));
    if (r.lately) root.append(el('h3', '', 'Lately'), el('p', 'words', r.lately));
    if (r.tries.length) {
      const ul = el('ul', 'tries');
      for (const t of r.tries) {
        const li = el('li'), how = t.refused == null ? 'The guard gave no answer.' : t.refused ? 'It was refused.' : !t.wired ? 'No guard looks at it.' : 'It was let through.';
        li.append(el('code', '', t.asked), words('', how), ...(t.said ? [words('quote', t.said)] : []));
        ul.append(li);
      }
      root.append(el('h3', '', `The guard, tried with ${r.tries.length > 1 ? 'made-up commands' : 'a made-up command'}`), ul, el('p', 'mut', 'How often it refused something is not on record.'));
    }
    if (r.quote) root.append(el('h3', '', 'What your instructions say'), el('p', 'words quote', r.quote.said), el('p', 'mut', `Under “${r.quote.in.replace(/^\d+\. /, '').replace(/ \(.*/, '')}”`));
    if (r.state === 'part' && r.quote) root.append(el('p', 'words', 'The rest is only written: it holds as long as each session keeps to it.'));
    if (r.state === 'words') root.append(el('p', 'words', 'No code checks it. It holds as long as each session reads it and keeps to it.'));
    if (r.state === 'gone') root.append(el('p', 'words', 'The sentence this rested on is no longer in your instructions.'));
    if (r.but) root.append(el('h3', '', 'What it cannot do'), el('p', 'words', r.but));
    if (r.from) root.append(el('p', 'mut from1', `Kept in ${r.from}`));
  } else root.append(el('p', 'mut', 'This rule is not on record. It may have ended since.'));
  const to = back && back.id === reading.id ? back : null;
  root.scrollTop = same ? scrolled : to ? to.y : 0;
  if (to) {                                            // back in a list: at the row that was read
    back = null;
    setTimeout(() => { const again = root.querySelector(`[data-k="${CSS.escape(to.from)}"]`); if (again) again.focus({ preventScroll: true }); });
  }
}

/* ---------- reading and drawing ---------- */

function draw() {
  const v = view = L.view(got);
  Shell.headline(v.headline, v.subLine);
  Shell.filters.hide();                                // no choice of the other pages fits a rule
  const grid = el('div', 'grid');
  if (v.warn) grid.append(el('p', 'p warn1', v.warn));
  grid.append(may(), hours(), models(), waits(), decisions());
  $('#page').replaceChildren(grid);
  sheet();
}

function render() {
  const held = document.activeElement && document.activeElement.dataset.k;
  if (got) draw();
  const again = held && document.querySelector(`[data-k="${CSS.escape(held)}"]`);
  if (again) again.focus({ preventScroll: true });
}

function leave() {
  reads++;
  view = reading = null;
  $('#detail').classList.remove('slip');
}

function open() {
  leave();
  if (got) render();
  else {
    $('#page').textContent = '';
    Shell.headline('Reading the rules…');
  }
  const id = asked(), show = () => id && got && asked() === id && !reading && read(id);
  show();
  return load().then(show);
}

async function load() {
  const mine = ++reads;
  try {
    const now = await Shell.read('rules.json');
    if (mine !== reads) return;
    got = now;
    Shell.unread(null);
    render();
  } catch (error) {
    if (mine !== reads) return;
    render();
    Shell.unread(error, got && got.now, 'record');
    if (!got) { Shell.headline('The rules cannot be shown.'); Shell.filters.hide(); }
  }
}

Shell.page('rules', { open, close: leave, changed: render, tick: load });
})();
