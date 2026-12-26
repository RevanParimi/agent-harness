/* The Rules page: what the harness may do by itself, within which limits, and what it never does; the hours of the app, the models, and the owner's own
   decisions. Shown, never changed here. It draws what rulelogic.js worked out from rules.json. One rule or decision has an address of its own (?rule=…).
   Everything from the files is put on the page as text, never as HTML. */
(function () {
'use strict';
const L = RuleLogic;
const { $, el, svg, button, keyed, colour } = Parts;
const FEW = 6;                                         // decisions shown before "more"

const chosen = { more: false, day: null };             // Back brings the first again; the day whose times are told, null: what is left of today
let got = null, view = null, reads = 0, reading = null;                        // reading: what is open beside the page, { id, from }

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
/* a row that opens what it names */
function row(id, inside) {
  const k = 'rule:' + id, b = keyed(k, button('tk flat', null, () => read(id, k)));
  if (reading && reading.id === id) b.classList.add('on');
  b.append(...inside);
  return b;
}

/* ---------- what it may do ---------- */

function may() {
  const p = panel('may', 'What it may do'), key = el('p', 'rkey'), box = el('div', 'mays'), there = new Set(view.rules.map(r => r.mark));
  for (const [kind, text] of [['lock', 'Held by code'], ['half', 'In part'], ['note', 'Only written'], ['gap', 'Not held'], ['thin', 'Cannot be told']]) if (there.has(kind)) { const s = words('', text); s.prepend(mark(kind)); key.append(s); }
  p.firstChild.append(key);
  for (const place of view.places) {
    const col = el('section', 'mcol ' + place.key), list = el('ul');
    for (const r of place.list) {
      const li = el('li'), what = words('what');
      what.append(words('name', r.name), words('sub', r.say));
      if (['gap', 'off', 'gone', 'unknown'].includes(r.state)) what.append(words('bad', r.word));
      const m = mark(r.mark), b = row(r.id, [m, what]);
      if (r.mark !== 'free') what.firstChild.append(words('vh', ` (${r.word.toLowerCase()})`));
      li.append(b);
      list.append(li);
    }
    col.append(el('h3', '', place.name), list);
    if (place.key === 'free' && view.asks && view.asks.length) {
      const ask = el('div', 'askfor'), ul = el('ul');
      for (const a of view.asks) ul.append(el('li', '', `${a[0].toUpperCase()}${a.slice(1)}.`));
      const h = el('h3', '', 'It has to ask you for');
      h.prepend(mark('note'));
      ask.append(h, ul, el('p', 'mut', 'Only written, in your instructions: each session has to keep to it. Code stops only some of it, such as deleting production data without a backup.'));
      col.append(ask);
    }
    box.append(col);
  }
  p.append(box, el('p', 'mut foot1', view.reach + ' How often it refused something is not on record.'));
  return p;
}

/* ---------- the hours of the app ---------- */

function hours() {
  const h = view.hours, p = panel('hours', 'When the app may go out');
  if (!h) { p.append(el('p', 'mut', 'The hours cannot be read.')); return p; }
  const now = el('p', 'state1');
  now.append(el('strong', h.start === 'now' ? 'is' : '', h.state), words('', h.next));
  const at = h.week.find(d => d.day === chosen.day), told = at ? at.line : h.left, times = el('p', 'told', told);
  times.setAttribute('aria-live', 'polite');
  p.append(now, times);
  const key = el('p', 'skey'), one = (cls, text) => { const s = words('', text); s.prepend(el('i', cls)); key.append(s); };
  one('seen', 'Open');
  if (h.other) one('noted', 'In your instructions only');
  one('out', 'Now');
  const week = el('div', 'week'), axis = el('div', 'hx');
  axis.setAttribute('aria-hidden', 'true');
  for (const at of [0, 6, 12, 18, 24]) { const s = words('', String(at).padStart(2, '0')); s.style.left = at / 24 * 100 + '%'; axis.append(s); }
  for (const d of h.week) {
    const line = keyed('day:' + d.day, button('wd' + (d === at ? ' on' : ''), null, () => { chosen.day = d === at ? null : d.day; render(); })), track = words('wt' + (h.other ? ' both' : ''));
    track.setAttribute('role', 'img');
    track.setAttribute('aria-label', `${d.name}: ${d.says}`);
    for (const [cls, list] of [['wo', d.open], ['ww', d.written]]) for (const x of list) { const i = el('i', cls); i.style.left = x.left + '%'; i.style.width = x.width + '%'; track.append(i); }
    if (d.now != null) { const i = el('i', 'wn'); i.style.left = d.now + '%'; track.append(i); }
    line.setAttribute('aria-pressed', d === at);
    line.onpointerenter = e => { if (e.pointerType === 'mouse') times.textContent = d.line; };
    line.onpointerleave = () => { times.textContent = told; };
    line.append(words('wl', d.name), track);
    week.append(line);
  }
  week.append(axis);
  p.append(week, key);
  if (h.note) p.append(el('p', 'note1', h.note));
  p.append(...h.rules.map(text => el('p', 'mut why', text)));
  if (h.pushes) p.append(el('p', 'mut why', [h.pushes, h.outside].filter(Boolean).join(' ')));
  return p;
}

/* ---------- which model does which work ---------- */

function models() {
  const m = view.models, p = panel('who', 'Which model does what', view.account ? `Account ${view.account}` : null), dl = el('dl');
  for (const r of m.rows) {
    const dd = el('dd'), dot = el('i');
    dot.style.background = colour('model', r.family);
    dd.append(dot, el('strong', '', r.name), words('sub', r.effort));
    dl.append(el('dt', '', r.what), dd);
  }
  p.append(dl);
  if (!m.ran) { p.append(el('p', 'mut', 'What really ran cannot be read.')); return p; }
  if (m.ran.n) {
    const bar = el('div', 'meter tall'), list = el('ul', 'ranby');
    bar.setAttribute('aria-hidden', 'true');
    for (const x of m.ran.parts) {
      const i = el('i'), li = el('li'), dot = el('i');
      i.style.flexGrow = x.n;
      i.style.background = dot.style.background = colour('model', x.family);
      bar.append(i);
      li.append(dot, words('', x.says));
      list.append(li);
    }
    p.append(el('h3', '', 'What really ran'), bar, list);
  }
  p.append(el('p', 'mut' + (m.ran.off ? ' strong1' : ''), m.ran.says));
  return p;
}

/* ---------- waiting, and the owner's decisions ---------- */

function waits() {
  const p = panel('halts', 'How long it goes on, and when it calls you'), dl = el('dl');
  for (const x of view.waits.list) { const one = el('div'); one.append(el('dt', '', x.value), el('dd', '', x.text)); dl.append(one); }
  p.append(dl);
  return p;
}

function decisions() {
  const d = view.decisions, p = panel('yours', 'What you decided', d && `${d.all.length} on record`);
  if (!d) { p.append(el('p', 'mut', 'Your instructions cannot be read.')); return p; }
  const sides = el('div', 'halves');
  for (const g of d.groups) {
    const list = chosen.more ? g.list : g.list.slice(0, FEW), side = el('section', 'g-' + g.key);
    side.append(el('h3', '', g.name), ...list.map(x => {
      const what = words('what');
      what.append(words('name', x.name), ...(g.key !== 'standing' ? [words('sub', x.says)] : []), words('sub gist', x.text));
      return row(x.id, [what, words('since', x.day || '')]);
    }));
    sides.append(side);
  }
  p.append(sides);
  const left = d.groups.reduce((n, g) => n + (chosen.more ? 0 : Math.max(0, g.list.length - FEW)), 0);
  if (left) p.append(keyed('more', button('all', `Show the other ${left}`, () => { chosen.more = true; render(); })));
  return p;
}

/* ---------- one rule, or one decision ---------- */

function read(id, from) {
  reading = { id, from: from || (reading && reading.from) || 'rule:' + id };
  render();
  $('#detail .dx').focus({ preventScroll: true });
}
function shut() {
  const { from } = reading;
  reading = null;
  render();
  if (asked() && !Shell.left()) Shell.move('rules', () => {}, { instead: true });
  const again = from && document.querySelector(`[data-k="${CSS.escape(from)}"]`);
  if (again) again.focus({ preventScroll: true });
}

function sheet() {
  const root = $('#detail');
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
  top.append(keyed('d:back', button('dx', 'Back to the rules', shut)));
  root.append(top);
  if (d) {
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
        li.append(el('code', '', t.asked), words('', how));
        ul.append(li);
      }
      root.append(el('h3', '', 'The guard, tried with a made-up command'), ul);
      const said = r.tries.find(t => t.said);
      if (said) root.append(el('h3', '', 'What it answers'), el('p', 'words quote', said.said));
    }
    if (r.quote) root.append(el('h3', '', 'What your instructions say'), el('p', 'words quote', r.quote.said), el('p', 'mut', `Under “${r.quote.in.replace(/^\d+\. /, '').replace(/ \(.*/, '')}”`));
    if (r.state === 'part' && r.quote) root.append(el('p', 'words', 'The rest is only written: it holds as long as each session keeps to it.'));
    if (r.state === 'words') root.append(el('p', 'words', 'No code checks it. It holds as long as each session reads it and keeps to it.'));
    if (r.state === 'gone') root.append(el('p', 'words', 'The sentence this rested on is no longer in your instructions.'));
    if (r.but) root.append(el('h3', '', 'What it cannot do'), el('p', 'words', r.but));
    if (r.from) root.append(el('p', 'mut from1', `Kept in ${r.from}`));
  } else root.append(el('p', 'mut', 'This rule is not on record. It may have ended since.'));
  root.scrollTop = same ? scrolled : 0;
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

function open(was) {
  leave();
  chosen.more = !!(was && was.more);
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

Shell.page('rules', { open, close: leave, changed: render, tick: load, kept: () => ({ more: chosen.more }) });
})();
