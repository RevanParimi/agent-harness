/* The Decisions page: what was decided for the owner, and what waits for them. The open questions first, then every
   decision or question by night, with the shared filter. It draws what decisionlogic.js worked out from decisions.json.
   Everything from the log is put on the page as text, never as HTML. */
(function () {
'use strict';
const L = DecisionLogic;
const { $, el, button, tip, ist, count, nameOf, colour, called, keyed } = Parts;
const { filters } = Shell, { filter } = filters;
const step = () => Shell.phone() ? 10 : 20;   // and how many more at a press: a slow phone draws ten in time
const page = () => Shell.phone() ? 6 : 20;   // summaries before "more"; few on a phone, where the bars and the tasks come after them
const FEW = 4, TASKS = 6;                  // shown before "more": decisions of one summary, tasks
const FIRST = () => Shell.phone() ? 3 : 6; // open questions on the page itself
const STATE = { open: 'No answer on record', beside: 'From other chats', old: 'Older, no answer', again: 'Asked again', settled: 'No longer asked' };
const LISTS = { took: 'Decisions', asks: 'Questions' };

const chosen = { what: 'took', state: 'all', shown: page(), whole: {}, tasks: false };         // Back brings it again
let reading = null;                        // the summary being read: { id, from, data or error }
let all = null;                            // every open question is read beside the page: { from } the key of what opened it, { at } the one it begins with
let log = null, view = null, picked = null, ways = {};        // picked: the bar a finger chose
let reads = 0, lastRead = '';

const param = name => new URLSearchParams(location.search).get(name);
const night = () => { const n = param('night'); return n && /^\d{4}-\d\d-\d\d$/.test(n) && !Number.isNaN(Date.parse(n)) ? n : null; };
const addressOf = n => 'decisions' + (n ? '?night=' + n : '');
const time = text => ist(text, { hour: '2-digit', minute: '2-digit' });

const panel = (id, title, ...more) => {
  const p = el('section', 'p');
  p.id = id;
  p.append(...[title && el('h2', '', title), ...more].filter(Boolean));
  return p;
};

/* a text with what was searched for marked in it */
const words = (parent, text) => {
  for (const [part, hit] of L.marked(text, view.words)) parent.append(hit ? el('mark', '', part) : part);
  return parent;
};

/* what a summary is about: its task by title with the id small after it, or its own name. What was searched for is marked in both */
const about = (e, step) => {
  const title = view.titles[e.story], id = L.begun(e.name) + (step && e.step ? ', ' + e.step : '');
  return title ? [words(el('span'), title), words(el('small', 'id', ' '), id)] : [words(el('span'), id)];
};

/* a link to the session that wrote it */
function toSession(id, key, cls, ...inside) {
  const a = keyed(key, el('a', cls));
  a.href = 'sessions?session=' + encodeURIComponent(id);
  a.append(...inside);
  a.addEventListener('click', e => {
    if (e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;            // a new tab is the browser's
    e.preventDefault();
    Shell.visit(a.getAttribute('href'), { state: { from: 'decisions' } });
  });
  return a;
}

/* one written by hand has no session to open: its summary is read here, beside the page or in a phone's sheet */
const toSummary = (id, key, cls, ...inside) => {
  const b = keyed(key, button(cls, null, () => readSummary(id, key)));
  b.append(...inside);
  return b;
};

/* what opens beside the page leaves the page as it is: only that part is drawn */
async function readSummary(id, from) {
  const mine = reading = { id, from, y: $('#detail').scrollTop };
  sheet();
  $('#detail .dx').focus({ preventScroll: true });
  try { mine.data = await Shell.read('summary.json?id=' + encodeURIComponent(id)); } catch (error) { mine.error = error.message; }
  if (reading === mine) sheet();
}

function shutSummary(whole) {
  const { from, y } = reading, key = whole === true && all ? all.from : from;
  reading = null;
  if (whole === true) all = null;            // the questions under it too
  sheet(y);
  focusOn(key);
}
const focusOn = key => { const e = document.querySelector(`[data-k="${CSS.escape(key)}"]`); if (e) e.focus({ preventScroll: true }); };

/* ---------- what waits ---------- */

/* a question that calls itself optional is marked so, wherever it stands */
const optional = e => e.asks.optional ? [el('span', 'bd', 'Optional'), ' '] : [];

/* a question as one row of the panel: what is asked, then by which task and when; a press reads it whole */
function brief(e) {
  const key = 'q:' + e.id, b = keyed(key, button('tk op pill', null, () => showAll({ from: key, at: e.id })));
  const sub = el('span', 'sub');
  sub.append(...optional(e), ...about(e), ` · ${L.moment(e.at)}`);
  b.append(el('span', 'name clamp3', L.asking(e.asks.items, e.asks.optional)), sub);
  return b;
}
function question(e) {
  const card = el('article', 'ask1'), said = el('div', 'said1');
  card.dataset.id = e.id;
  const when = el('p', 'mut');
  when.append(...optional(e), 'asked ' + L.moment(e.at));
  const name = el('h3');
  name.append(...about(e));
  card.append(name, when);
  for (const item of e.asks.items) said.append(el('p', '', L.begun(item)));
  card.append(said);
  card.append(e.session ? toSession(e.session, 'ask:' + e.id, 'go', 'Open the session') : toSummary(e.id, 'ask:' + e.id, 'go', 'Read the summary'));
  return card;
}

function showAll(on) {
  const from = all && all.from;
  all = on;
  sheet();
  if (on) $('#detail .dx').focus({ preventScroll: true }); else focusOn(from);
}

const title = n => n ? `${count(n, 'recent question')} with no answer on record` : 'No recent question waits for an answer';

const rule = () => el('p', 'mut', `Asked in the last ${log.open_days} days. One closes only when a later summary of the same task, or one that says “Settles”, closes it: some may be answered already.`);

function waits() {
  const open = view.open, n = open.length, p = panel('waits', null), head = el('div', 'whead'), says = el('div'), first = open.slice(0, FIRST());
  const folded = view.filtered || !!view.night;      // what was chosen is not pushed off the screen
  p.classList.toggle('folded', folded);
  if (!n) p.classList.add('calm');
  says.append(el('h2', 't', !folded && n > first.length ? `The newest ${first.length} of ${n} recent questions` : title(n)));
  if (!folded && n) says.append(el('p', 'mut', `${!view.optional ? '' : view.optional === n ? (n > 1 ? 'All are optional. ' : 'It is optional. ') : `${view.optional} of the ${n} ${view.optional > 1 ? 'are' : 'is'} optional. `}Some may be answered already.`));
  head.append(says);
  p.append(head);
  const feet = el('div', 'wfeet');
  if (n) {
    if (!folded) { const rows = el('div', 'asks2'); rows.append(...first.map(brief)); p.append(rows); }
    feet.append(keyed('waits', button('', folded ? (n > 1 ? 'Read them' : 'Read it') : n > 1 ? `Read all ${n} in full` : 'Read it in full', () => showAll({ from: 'waits' }))));
  }
  const others = view.others;
  if (others.length && !folded) feet.append(keyed('others', button('quiet', `${count(others.length, 'question')} from your chats about other things`, () => showAll({ from: 'others', at: others[0].id }))));
  if (view.old && !folded) feet.append(keyed('old', button('quiet', `${count(view.old, 'older one')} with no answer on record`, () => {
    // all of them, so no filter or night may hide some
    filters.clear();
    Object.assign(chosen, { what: 'asks', state: 'old', shown: page() });
    picked = null;
    if (night()) Shell.visit(addressOf(null)); else render();
    $('#took').scrollIntoView({ block: 'start' });
  })));
  if (feet.children.length) p.append(feet);
  return p;
}

function summary(root) {
  const top = el('div', 'dtop'), { data, error } = reading;
  top.append(keyed('d:back', button('dx', all ? 'Back to the questions' : 'Back to the decisions', shutSummary)));
  root.append(top);
  if (!data) { root.append(el('p', 'mut', error || 'Reading the summary…')); return; }
  const name = el('h2');
  name.append(...(view.titles[data.name] ? called(view.titles[data.name], data.name) : [L.begun(data.name)]));
  root.append(name, el('p', 'mut', [L.moment(data.at), data.step].filter(Boolean).join(' · ')));
  for (const part of data.parts) {
    if (part.title) root.append(el('h3', part.title === 'Needs you' ? 'open-ask' : '', part.title));
    const ul = el('ul');
    for (const item of part.items) ul.append(el('li', '', L.begun(item)));
    root.append(ul);
  }
}

/* beside the page, on a phone in a sheet: a summary, or every open question; `y`: how far the questions were read before the summary */
function sheet(y) {
  const root = $('#detail'), asks = !reading && all && view.open.length + view.others.length > 0, on = !!reading || asks;
  if (!on && root.hidden) return;                // nothing is open and nothing was: on a phone the rest would measure the page
  const what = reading ? reading.id : 'asks', same = !root.hidden && root.dataset.id === what, scrolled = root.scrollTop;
  root.dataset.id = on ? what : '';
  root.textContent = '';
  root.hidden = !on;
  Shell.over(on && (reading ? shutSummary : () => showAll(null)), '', reading && all ? 2 : 1);
  if (!on) return;
  root.setAttribute('aria-label', reading ? 'Summary' : 'Questions with no answer');
  if (reading) { summary(root); root.scrollTop = same ? scrolled : 0; return; }
  const top = el('div', 'dtop');
  top.append(keyed('d:back', button('dx', 'Back to the decisions', () => showAll(null))));
  root.append(top, el('h2', '', title(view.open.length)), rule(), ...view.open.map(question),
    ...(view.others.length ? [el('h3', 'apart', `From your chats about other things: ${view.others.length}`), ...view.others.map(question)] : []));
  const at = !same && y == null && all.at && root.querySelector(`[data-id="${CSS.escape(all.at)}"]`);
  root.scrollTop = same ? scrolled : y || 0;
  if (at && at !== root.querySelector('.ask1')) at.scrollIntoView({ block: 'start' });
}

/* ---------- the list ---------- */

function decided(text) {
  const li = el('li'), [choice, rest] = L.halves(L.begun(text));
  if (view.what === 'asks') return words(li, L.begun(text));
  if (choice) li.append(words(el('strong'), choice));
  return words(li, rest);
}

const hour = (e, day) => { const when = el('p', 'when'); when.append(el('strong', '', time(e.at)), ...(day ? [el('span', '', day)] : [])); return when; };

/* light work in short: what it was and how much it decided; a press opens it where it stands, and only that is drawn */
function lined(e, day) {
  const card = el('article', 'dec line'), b = keyed('line:' + e.id, button('one', null, () => unfold(card, e, day, true)));
  card.style.setProperty('--c', colour('work', e.work));
  b.setAttribute('aria-expanded', false);
  const name = el('span', 'name');
  name.append(...(view.titles[e.story] ? about(e, true) : [L.inShort(e)]));
  b.append(name, ' ', el('span', 'dot', '· '), el('span', 'sub', count(e.texts.length, e.draft ? 'proposal' : 'decision')));
  card.append(hour(e, day), b);
  return card;
}
function unfold(card, e, day, on) {
  chosen.whole['line' + e.id] = on;
  card.replaceWith(row(e, day));
  focusOn((on ? 'open:' : 'line:') + e.id);
}

function row(e, day) {
  if (e.line && !chosen.whole['line' + e.id]) return lined(e, day);
  const card = el('article', 'dec'), title = el('h3'), who = el('p', 'who'), when = hour(e, day);
  card.style.setProperty('--c', colour('work', e.work));
  const name = about(e, true);
  title.append(e.session ? toSession(e.session, 'open:' + e.id, 'open', ...name) : toSummary(e.id, 'open:' + e.id, 'open', ...name));
  if (view.what === 'asks') who.append(el('span', 'bd ' + (e.asks.state === 'open' ? 'you' : e.asks.state), STATE[e.asks.state]), ...optional(e));
  who.append(el('span', '', [e.kind === 'phase' ? nameOf('kind', 'phase') : e.kind === 'manual' ? 'Outside the autopilot' : '',
    e.work === 'unknown' ? '' : nameOf('work', e.work)].filter(Boolean).join(' · ')));
  card.append(when, title, who);
  const ul = el('ul', 'points'), whole = chosen.whole[view.what + e.id] || view.words.length > 0, n = e.texts.length;      // what was searched for is never folded
  ul.append(...(whole ? e.texts : e.texts.slice(0, n > FEW + 1 ? FEW : n)).map(decided));
  if (e.remark && view.what === 'took') card.append(el('p', 'mut', L.big(e.remark) + '.'));
  card.append(ul);
  if (n > FEW + 1 && !view.words.length) {
    const b = keyed('fold:' + e.id, button('rest', whole ? 'Show fewer' : `Show all ${n}`, () => { chosen.whole[view.what + e.id] = !whole; render(); }));
    b.setAttribute('aria-expanded', !!whole);
    card.append(b);
  }
  if (e.line) card.append(keyed('line:' + e.id, button('rest', 'In short again', () => unfold(card, e, day, false))));
  if (e.left) card.append(el('p', 'mut', `${count(e.left, 'more decision')} of this summary ${e.left > 1 ? 'do' : 'does'} not match.`));
  const became = view.what === 'asks' && e.asks.then && L.became(e, view.titles);
  if (became) {
    const p = el('p', 'then');
    p.append(e.asks.then.session ? toSession(e.asks.then.session, 'then:' + e.id, '', became) : became);
    card.append(p);
  }
  return card;
}

function list() {
  const box = el('section'), head = el('div', 'ph');
  box.id = 'took';
  head.append(Parts.segmented({ took: `${view.took.toLocaleString('en-GB')} ${view.took === 1 ? 'decision' : 'decisions'}`, asks: count(view.asked, 'question') },
    chosen.what, k => { Object.assign(chosen, { what: k, state: 'all', shown: page() }); picked = null; render(); }, 'List'));
  box.append(head);
  if (view.what === 'asks') {
    const states = el('div', 'states');
    states.setAttribute('role', 'group');
    states.setAttribute('aria-label', 'What became of it');
    for (const s of view.states) {
      if (!s.count && s.key !== view.state) continue;
      const b = keyed('state:' + s.key, button('chip1', s.key === 'all' ? 'All' : STATE[s.key], () => { Object.assign(chosen, { state: s.key, shown: page() }); picked = null; render(); }));
      b.append(el('b', '', s.count));
      b.setAttribute('aria-pressed', s.key === view.state);
      states.append(b);
    }
    box.append(states);
  }
  if (!view.list.length) {
    box.append(el('p', 'none', view.what === 'took' ? (view.asked ? 'No decision here. There are questions, one tap away.' : 'No decision here.')
      : view.took ? 'No question here. There are decisions, one tap away.' : 'No question here.'));
  }
  summaries(box, 0);
  return box;
}
const amount = g => [(g.count || !g.drafted) && count(g.count, view.what === 'took' ? 'decision' : 'question'), g.drafted && count(g.drafted, 'proposal')].filter(Boolean).join(' and ');
/* to a later part of a night, which is drawn first when it is not yet */
function jump(box, night, p) {
  if (chosen.shown <= p.at) {
    const from = chosen.shown;
    chosen.shown = p.at + step();
    box.querySelector('[data-k=more]').remove();
    summaries(box, from);
  }
  const head = box.querySelector(`[data-k="part:${night}:${p.key}"]`);
  head.scrollIntoView({ block: 'start' });
  head.focus({ preventScroll: true });
}
/* the list from the `from`th on: more of it is put under what stands there, and the rest of the page is left as it is */
function summaries(box, from) {
  let at = 0;
  for (const group of L.nights(view, chosen.shown)) {
    const start = at, begun = start < from;
    at += group.list.length;
    if (at <= from) continue;
    const part = begun ? box.querySelector('.day:last-of-type') : el('div', 'day'), h = el('p', 'dayhead');
    if (!view.night && !begun) {
      h.append(el('strong', '', 'Night of ' + ist(group.night + 'T12:00:00+05:30', { weekday: 'short', day: 'numeric', month: 'short' })),
        el('span', 'mut', amount(group)));
      part.append(h);
    }
    // the later parts of a night can be far down: they are named, with what they hold, before the first
    if (!begun && group.all.length) {
      const to = el('div', 'states jumps');
      to.setAttribute('role', 'group');
      to.setAttribute('aria-label', 'Further down in this night');
      for (const p of group.all.slice(1)) {
        const b = keyed(`to:${group.night}:${p.key}`, button('chip1', '↓ ' + p.short, () => jump(box, group.night, p))), n = el('b', ''), whole = count(p.count, 'decision');
        // read out as it is seen, with the word that the number leaves out
        if (p.count || !p.drafted) n.append(whole.slice(0, whole.indexOf(' ')), el('span', 'vh', whole.slice(whole.indexOf(' '))));
        if (p.drafted) n.append((p.count ? ' + ' : '') + count(p.drafted, 'proposal'));
        b.append(' ', n);
        to.append(b);
      }
      part.append(to);
    }
    let i = start;
    for (const { name, list, ...p } of group.parts) {
      let said = null;                       // the day stands where it changes, not in every row
      if (name && i >= from) { const head = keyed(`part:${group.night}:${p.key}`, el('p', 'lanehead', `${name}: ${amount(p)}`)); head.tabIndex = -1; part.append(head); }
      part.append(...list.map(e => { const day = ist(e.at, { weekday: 'short', day: 'numeric', month: 'short' }), is = day !== said; said = day; return i++ >= from && row(e, is && day); }).filter(Boolean));
    }
    if (!begun) box.append(part);
  }
  const left = view.list.length - chosen.shown;
  if (left > 0) {
    box.append(keyed('more', button('all', `Show ${Math.min(step(), left)} more of ${left} ${view.what === 'took' ? 'summaries' : 'questions'}`, () => {
      const from = chosen.shown;
      chosen.shown += step();
      box.querySelector('[data-k=more]').remove();
      summaries(box, from);
      const next = box.querySelector('[data-k=more]');
      if (next) next.focus({ preventScroll: true });
    })));
  }
}

/* ---------- when, and for which tasks ---------- */

function chart() {
  const v = view, n = v.bars.length, noun = LISTS[v.what];
  const p = panel('when1', v.unit === 'week' ? `${noun} week by week` : `${noun} night by night`);
  const most = L.most(v), top = Math.max(1, ...v.bars.map(b => b.count)) * 1.06, step = Math.max(1, Parts.stepFor(top));
  const plot = el('div', 'plot'), axis = el('div', 'axis'), bars = el('div', 'bars');
  bars.setAttribute('role', 'img');
  bars.setAttribute('aria-label', most);
  for (let t = 0; t <= top; t += step) {
    const line = el('span', t ? '' : 'zero', String(t));
    line.style.bottom = t / top * 100 + '%';
    axis.append(line);
  }
  for (const b of v.bars) {
    const bar = el('i');
    bar.style.height = b.count / top * 100 + '%';
    bars.append(bar);
  }
  plot.append(axis, bars);
  const short = k => ist(k + 'T12:00:00+05:30', { day: 'numeric', month: 'short' }), ends = el('p', 'ends');
  ends.append(...(n > 2 ? [v.bars[0], v.bars[n >> 1], v.bars[n - 1]] : v.bars).map(b => el('span', '', short(b.key))));
  const here = v.bars.findIndex(b => b.on), rest = here < 0 ? null : here;
  const said = el('p', 'told'), foot = el('div', 'tell');
  said.setAttribute('aria-live', 'polite');
  const see = keyed('see', button('rest', 'See this night', () => Shell.visit(addressOf(v.bars[picked].key))));
  const opens = i => v.unit === 'night' && i != null && i !== here && v.bars[i].count > 0;
  const show = i => {
    [...bars.children].forEach((b, k) => b.classList.toggle('on', k === i));
    bars.classList.toggle('picked', i != null);
    said.textContent = i == null ? most : L.told(v, v.bars[i]);
    see.hidden = picked == null || !opens(picked);
  };
  const under = e => { const r = bars.getBoundingClientRect(); return Math.max(0, Math.min(n - 1, Math.floor((e.clientX - r.left) / r.width * n))); };
  const mouse = e => e.pointerType === 'mouse', still = () => show(picked == null ? rest : picked);
  bars.onpointermove = e => { if (mouse(e)) { show(under(e)); bars.classList.toggle('opens', opens(under(e))); } };
  bars.onpointerleave = e => { if (mouse(e)) still(); };
  // as on the Cost page: a mouse's click opens the night, a finger's tap says what the bar is and offers it
  bars.onclick = e => {
    const i = under(e);
    if (mouse(e) && opens(i)) { Shell.visit(addressOf(v.bars[i].key)); return; }
    picked = picked === i ? null : i;
    still();
  };
  foot.append(said, see);
  p.append(plot, ends, foot);
  still();
  return p;
}

function tasks() {
  const v = view, n = v.tasks.length, shown = chosen.tasks ? v.tasks.slice(0, 40) : v.tasks.slice(0, TASKS);
  const on = v.tasks.find(t => t.on);
  if (on && !shown.includes(on)) shown.push(on);
  const p = panel('by', `Tasks with the most ${LISTS[v.what].toLowerCase()}`, el('p', 'mut', 'Choose one to see only those.'));
  for (const t of shown) {
    const b = keyed('task:' + t.story, button('part bare' + (t.on ? ' on' : ''), null, () => { filter.story = t.on ? null : t.story; changed(); if (Shell.phone()) $('#took').scrollIntoView({ block: 'start' }); }));
    b.setAttribute('aria-pressed', t.on);
    const meter = el('span', 'meter'), bar = el('i');
    meter.setAttribute('aria-hidden', 'true');
    bar.style.width = t.count / v.tasks[0].count * 100 + '%';
    meter.append(bar);
    const name = el('span', 'name');
    name.append(...called(view.titles[t.story], L.begun(t.story)));
    b.append(name, el('b', '', t.count), meter);
    p.append(b);
  }
  if (n > TASKS) {
    const b = keyed('tasks', button('rest', chosen.tasks ? 'Show fewer' : n > 40 ? `Show 40 of ${n}` : `Show all ${n}`, () => { chosen.tasks = !chosen.tasks; render(); }));
    b.setAttribute('aria-expanded', chosen.tasks);
    p.append(b);
  }
  return p;
}

/* ---------- reading and drawing ---------- */

function draw() {
  const n = night();
  view = L.view(log, filter, n, chosen.what, chosen.what === 'asks' ? chosen.state : 'all');
  Shell.headline(view.headline.replace(/(\d) (?=[a-z])/g, '$1\u00a0'), view.subLine);        // a number stays with its word
  let instead = null;                        // what stands in place of a search that cannot be told yet
  if (view.words.length && Shell.missing(log)) [view, instead] = Shell.unsure(view, log);
  Shell.behind(view.behind);
  ways = { earlier: view.earlier, later: view.later || (n && 'every') };       // after the newest night comes every night
  Shell.away(!!n);
  Shell.drawNight(n, { ...ways, label: 'Every night', today: n && 'Every night' });
  Shell.carry(n === log.tonight ? null : n);
  Shell.title(n ? `Decisions, night of ${Shell.dateOf(n)}` : 'Decisions');
  $('#one').hidden = true;
  if (log.entries.length) filters.draw(view, n ? 'The whole night' : 'Everything'); else filters.hide();
  const grid = el('div', 'grid');
  if (instead) grid.append(waits(), instead);            // what waits for the owner does not hang on the search
  else if (log.entries.length) {
    const side = el('div', 'side1');
    if (L.most(view)) side.append(chart());        // nothing matches: no bar to draw
    if (view.tasks.length) side.append(tasks());
    grid.append(waits(), side, list());
  } else grid.append(el('p', 'none', 'It fills with the first summary a session writes.'));
  $('#page').replaceChildren(grid);
  sheet();
}

function render() {
  const held = document.activeElement && document.activeElement.dataset.k;
  tip(null);
  if (log) draw();
  const again = held && document.querySelector(`[data-k="${CSS.escape(held)}"]`);
  if (again) again.focus({ preventScroll: true });
}

function changed() {
  chosen.shown = page();
  picked = null;
  render();
}

function leave() {
  reads++;
  view = picked = reading = all = null;
  tip(null);
}

function open(was) {
  leave();
  if (was) Object.assign(chosen, was); else Object.assign(chosen, { shown: page(), whole: {}, tasks: false });
  // Tonight leads to the questions of its night
  if (!was && (history.state || {}).list) Object.assign(chosen, { what: history.state.list, state: 'all' });
  if (log) render();
  else {
    $('#page').textContent = '';
    Shell.drawNight(night(), { label: 'Every night' });
    Shell.waiting();
  }
  return load();
}

async function load() {
  const mine = ++reads;
  try {
    const got = await Shell.read(Shell.ask('decisions.json', log, log && log.collected_at));
    if (mine !== reads) return;
    log = got.same ? { ...log, now: got.now, tonight: got.tonight } : got;
    Shell.unread(null);
    // drawn again only when something changed, so the page does not move while it is read
    const seen = [log.collected_at, log.tonight, log.brief].join();
    if (log.brief) Shell.later(load);
    if (view && seen === lastRead) { Shell.behind(L.view(log, filter, night(), chosen.what, 'all').behind); return; }
    lastRead = seen;
    render();
  } catch (error) {
    if (mine !== reads) return;
    if (log) log.lost = true;
    render();
    Shell.unread(error, log && log.collected_at);
    if (!log) { Shell.headline('The decisions cannot be shown.'); filters.hide(); }
  }
}

Shell.page('decisions', {
  open,
  close: leave,
  changed,
  tick: load,
  night(way) {
    const to = way === 'today' ? 'every' : ways[way];
    if (!to) return;
    chosen.shown = page();
    Shell.visit(addressOf(to === 'every' ? null : to));
  },
  kept: () => ({ ...chosen }),
});
})();
