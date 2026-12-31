/* The Decisions page: what was decided for the owner, and what waits for them. The open questions first, then every decision by night, one line each, or every
   question, with the shared filter. A press on a decision opens its reason and what else its summary holds on a screen of its own, with an address (?decision=…).
   It draws what decisionlogic.js worked out from decisions.json.
   Everything from the log is put on the page as text, never as HTML. */
(function () {
'use strict';
const L = DecisionLogic;
const { $, el, button, tip, ist, count, nameOf, colour, called, keyed, folder } = Parts;
const { filters } = Shell, { filter } = filters;
const step = () => Shell.phone() ? 10 : 20;   // how many more at a press: a slow phone draws ten in time
const page = () => Shell.phone() ? 6 : 20;   // questions before "more"; few on a phone, where the bars and the tasks come after them
const asked = () => !!(view.night || view.words.length || filter.story);
const first = () => asked() ? (Shell.phone() ? 12 : 30) : Shell.phone() ? 5 : 6;      // decisions in sight before a press: more where the owner asked for something
const NIGHTS = 5, ROWS = 8;                // and nights, and tasks of a part of one
const TASKS = 6;                           // tasks before "more"
const FIRST = () => Shell.phone() ? 3 : 4; // open questions on the page itself
const { STATE } = L;
const LISTS = { took: 'Decisions', asks: 'Questions' };

/* `folds`: the rows that a press opened or shut; `more`: how many decisions of a task, or tasks of a part, by its key; `nights`: how many of them. Back brings it again */
const fresh = () => ({ shown: page(), folds: {}, more: {}, nights: 0, tasks: false });
const chosen = { what: 'took', state: 'all', ...fresh() };
let reading = null;                        // the summary being read: { id, from, data or error }
let all = null;                            // every open question is read beside the page: { from } the key of what opened it, { at } the one it begins with
let log = null, view = null, picked = null, ways = {}, drawn = null;        // picked: the bar a finger chose; drawn: of what the page was drawn, null: it is not there
let groups = [], start = {};               // the decisions by night, and what of them stands unfolded at first
let reads = 0, lastRead = '';

const param = name => new URLSearchParams(location.search).get(name);
const night = () => { const n = param('night'); return n && /^\d{4}-\d\d-\d\d$/.test(n) && !Number.isNaN(Date.parse(n)) ? n : null; };
const addressOf = n => 'decisions' + (n ? '?night=' + n : '');
const own = () => param('decision');
const place = id => addressOf(night()) + (night() ? '&' : '?') + 'decision=' + encodeURIComponent(id);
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
  return called(view.titles[e.story], L.begun(e.name) + (step && e.step ? ', ' + e.step : ''), words);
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
const focusOn = key => { const e = key && document.querySelector(`[data-k="${CSS.escape(key)}"]`); if (e) e.focus({ preventScroll: true }); };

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
  if (others.length && !folded) feet.append(keyed('others', button('quiet', `${others.length} from your other chats`, () => showAll({ from: 'others', at: others[0].id }))));
  if (view.old && !folded) feet.append(keyed('old', button('quiet', `${view.old} older, no answer`, () => {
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
  root.append(...told(data));
}
/* a table of a summary: a block for each row, each cell under the name of its column, as a phone has no room for five columns */
function tabled([names, ...rows]) {
  return rows.map(([first, ...rest]) => {
    const dl = el('dl', 'asrow');
    dl.append(el('dt', 'vh', names[0]), el('dd', 'first', first));
    rest.forEach((cell, i) => cell && dl.append(el('dt', '', names[i + 1] || ''), el('dd', '', cell)));
    return dl;
  });
}
/* a summary, part by part */
function told(data) {
  const out = [];
  for (const part of data.parts) {
    if (part.title) out.push(el('h3', part.title === 'Needs you' ? 'open-ask' : '', part.title));
    const ul = el('ul');
    for (const item of part.items) ul.append(el('li', '', L.begun(item)));
    if (part.items.length) out.push(ul);
    if (part.table) out.push(...tabled(part.table));
  }
  return out;
}

/* beside the page, on a phone in a sheet: a summary, or every open question; `y`: how far the questions were read before the summary */
function sheet(y) {
  if (shelf.is()) { shelf.sheet(); return; }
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

/* one question of the list, whole */
function row(e, day) {
  const card = el('article', 'dec'), title = el('h3'), who = el('p', 'who'), when = el('p', 'when'), name = about(e, true);
  card.style.setProperty('--c', colour('work', e.work));
  when.append(el('strong', '', time(e.at)), ...(day ? [el('span', '', day)] : []));
  title.append(e.session ? toSession(e.session, 'open:' + e.id, 'open', ...name) : toSummary(e.id, 'open:' + e.id, 'open', ...name));
  who.append(el('span', 'bd ' + (e.asks.state === 'open' ? 'you' : e.asks.state), STATE[e.asks.state]), ...optional(e), el('span', '', by(e).join(' · ')));
  const ul = el('ul', 'points'), became = L.became(e, view.titles);
  ul.append(...e.texts.map(text => words(el('li'), L.begun(text))));
  card.append(when, title, who, ul);
  if (became) {
    const p = el('p', 'then');
    p.append(e.asks.then && e.asks.then.session ? toSession(e.asks.then.session, 'then:' + e.id, '', became) : became);
    card.append(p);
  }
  return card;
}
/* who wrote a summary, and for which kind of work */
const by = e => [e.kind === 'phase' ? nameOf('kind', 'phase') : e.kind === 'manual' ? 'Outside the autopilot' : '', e.work === 'unknown' ? '' : nameOf('work', e.work)].filter(Boolean);

function list() {
  const box = el('section'), head = el('div', 'ph');
  box.id = 'took';
  head.append(Parts.segmented({ took: `${view.took.toLocaleString('en-GB')} ${view.took === 1 ? 'decision' : 'decisions'}`, asks: count(view.asked, 'question') },
    chosen.what, k => { Object.assign(chosen, { what: k, state: 'all', shown: page() }); picked = null; render(); }, 'List'));
  box.append(head);
  box.classList.toggle('lines', view.what === 'took');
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
  if (view.what === 'asks') questions(box, 0); else shelves(box);
  return box;
}

/* ---------- the decisions ---------- */

const isOpen = (key, first) => chosen.folds[key] ?? !!first;
const dated = n => 'Night of ' + ist(n + 'T12:00:00+05:30', { weekday: 'short', day: 'numeric', month: 'short' });

/* the nights as rows, the newest unfolded as far as there is room (`start`): a search that finds one a night brings as many nights as it needs */
function shelves(box) {
  const most = Math.max(chosen.nights, NIGHTS, groups.filter(g => start[g.key]).length), all = groups.length <= most + 1, shown = all ? groups : groups.slice(0, most), left = groups.length - shown.length;
  box.append(...shown.map(oneNight));
  if (left) {
    const more = Math.min(left, step());
    box.append(keyed('nights', button('all', more === left ? `Show the ${left} earlier nights` : `Show ${more} more of ${left} earlier nights`, () => { chosen.nights = most + more; relist(); })));
  }
}
function oneNight(g) {
  const box = el('div', 'day'), is = !!view.night || isOpen(g.key, start[g.key]);
  box.dataset.night = g.night;
  if (!view.night) box.append(folder(g.key, is, () => turn(g, g.key, is), el('b', '', dated(g.night)), el('span', '', L.holding(g))));
  if (is) for (const p of g.parts) box.append(...onePart(g, p));
  return box;
}
/* a part of a night: its name with its count, and its decisions under their tasks */
function onePart(g, p) {
  // a night that was unfolded by a press shows its first part at once
  const single = g.parts.length === 1, is = single || isOpen(p.key, start[p.key] || (!start[g.key] && p === g.parts[0])), out = [];
  if (!single) out.push(folder(p.key, is, () => turn(g, p.key, is), el('b', '', p.name), el('span', 'n', L.amount(p))));
  if (!is) return out;
  const most = L.fit(p.tasks.length, Math.max(chosen.more[p.key] || ROWS, p.tasks.filter(t => start[t.key]).length)), left = p.tasks.length - most;
  // where a press unfolded the part, its first task shows some of its decisions at once
  const some = !p.tasks.some(t => start[t.key]);
  for (const t of p.tasks.slice(0, most)) out.push(oneTask(g, t, start[t.key] || (some && t === p.tasks[0] ? L.LEAST : 0)));
  if (left) {
    const more = Math.min(left, step());
    out.push(keyed('more:' + p.key, button('all', more === left ? `Show the other ${left} tasks` : `Show ${more} more of ${left} tasks`, () => { chosen.more[p.key] = most + more; again(g); })));
  }
  return out;
}
/* One task's decisions, a line each: its name with their number is a row that folds them, one alone stands there at once. What a search found is there whole, as the word may be in
   the reason. `at_first`: how many are in sight before a press */
function oneTask(g, t, at_first) {
  const n = t.items.length, is = n === 1 || isOpen(t.key, at_first), box = el('section', 'whose' + (is ? '' : ' shut')), when = el('span', 'when', time(t.at)), h = el('h4');
  const name = [...called(view.titles[t.story], t.name, words), ...(t.draft ? [' ', el('span', 'bd', 'Only proposed')] : [])];
  if (n === 1) h.append(...name);
  else {
    const b = keyed(t.key, button('', null, () => turn(g, t.key, is))), what = el('span', 'what');
    what.append(...name);
    b.setAttribute('aria-expanded', is);
    b.append(what, ' ', el('b', '', n));
    h.append(b);
  }
  box.append(when, h);
  if (!is) return box;
  const most = L.fit(n, chosen.more[t.key] || (chosen.folds[t.key] ? step() : at_first) || 1), ul = el('ul');
  for (const item of t.items.slice(0, most)) {
    const li = el('li'), key = 'take:' + item.id, { says, why, more, asks } = L.gist(item.text), found = view.words.length > 0, b = keyed(key, button('one' + (why || found ? '' : ' bare'), null, () => shelf.read(item.id, key)));
    words(b, found ? L.begun(item.text) : says);
    if (more && !found) b.append(' ', el('span', 'sub', '+\u00a0more'));
    if (asks) b.append(' ', el('span', 'bd you', 'Asks you'));
    li.append(b);
    ul.append(li);
  }
  if (most < n) {
    const li = el('li'), more = Math.min(n - most, step());
    li.append(keyed('more:' + t.key, button('rest', more === n - most ? `${more} more of this task` : `${more} of ${n - most} more of this task`, () => { chosen.more[t.key] = most + more; again(g, 'take:' + t.items[most].id); })));
    ul.append(li);
  }
  box.append(ul);
  return box;
}
/* what only unfolds: that night alone is drawn again, or the list */
function turn(g, key, is) { chosen.folds[key] = !is; again(g); }
function again(g, to) {
  const held = document.activeElement && document.activeElement.dataset.k, box = $(`#took [data-night="${g.night}"]`), at = box.querySelectorAll('.whose').length;
  const now = oneNight(g);
  box.replaceWith(now);
  drawn = of();
  if (to) focusOn(to);                       // the button is gone or goes on: the first of what it brought
  else if (/^more:p:/.test(held)) now.querySelectorAll('.whose')[at].querySelector('button').focus({ preventScroll: true });
  else focusOn(held);
}
function relist() {
  const at = document.querySelectorAll('#took .day').length;
  $('#took').replaceWith(list());
  drawn = of();
  const b = $('#took [data-k=nights]') || document.querySelectorAll('#took .day')[at].querySelector('button');
  b.focus({ preventScroll: true });
}

/* ---------- one decision ---------- */

/* the summary it stands in: read when it is asked for */
function wholeSummary(mine) {
  const { e } = L.pick(view, mine.id), got = mine.parts.summary;
  if (!got) {
    const ask = mine.parts.summary = {}, done = more => { Object.assign(ask, more); shelf.redraw(); };
    Shell.read('summary.json?id=' + encodeURIComponent(e.id)).then(data => done({ data }), error => { done({ error: error.message }); mine.parts.summary = null; });
  }
  return !got || (!got.data && !got.error) ? [el('p', 'mut', 'Reading the summary…')] : got.error ? [el('p', 'mut', got.error)] : told(got.data);
}
function fill(id, mine) {
  const { e, i } = L.pick(view, mine.id);
  if (id === 'summary') return wholeSummary(mine);
  const ul = el('ul'), became = id === 'asks' && L.became(e, view.titles);
  ul.append(...(id === 'asks' ? e.asks.items : e.took.filter((_, k) => k !== i)).map(text => el('li', '', L.begun(text))));
  return [ul, ...(became ? [el('p', 'mut', became)] : [])];
}
const shelf = Screen.shelf({
  kind: 'Decision', out: 'Back to the decisions', own, address: place, home: () => addressOf(night()), fill, page: () => render(),
  // the arrows go through the decisions of its part of the night, as the list has them: "2 of 72" is of those about money or access
  order(mine) { for (const g of groups) for (const p of g.parts) { const ids = p.tasks.flatMap(t => t.items).map(x => x.id); if (ids.includes(mine.id)) return ids; } return []; },
  name: id => L.gist(L.pick(view, id).text).says,
  say(mine) { const e = known(mine.id); return e && L.one(view, mine.id, by(e)); },
  picture(mine) {
    const e = known(mine.id), a = e.session && keyed('d:session', el('a', 'go', 'Open the session that decided it'));
    if (!a) return null;
    a.href = 'sessions?session=' + encodeURIComponent(e.session);
    a.addEventListener('click', event => {
      if (event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;            // a new tab is the browser's
      event.preventDefault();
      shelf.visit(a.getAttribute('href'), 'd:session');
    });
    return a;
  },
  error: () => view && !log.brief && 'This decision is not on record.',
});
/* its summary, once its words are here (the first answer of a visit has only the newest) */
const known = id => { const found = view && L.pick(view, id); return found && !(log.brief && found.text === '…') ? found.e : null; };

/* ---------- the questions ---------- */

/* the list from the `from`th on: more of it is put under what stands there, and the rest of the page is left as it is */
function questions(box, from) {
  let at = 0;
  for (const group of L.nights(view, chosen.shown)) {
    const start = at, begun = start < from;
    at += group.list.length;
    if (at <= from) continue;
    const part = begun ? box.querySelector('.day:last-of-type') : el('div', 'day');
    if (!view.night && !begun) {
      const h = el('p', 'dayhead');
      h.append(el('strong', '', dated(group.night)), el('span', 'mut', count(group.count, 'question')));
      part.append(h);
    }
    let i = start, said = null;              // the day stands where it changes, not in every row
    part.append(...group.list.map(e => { const day = ist(e.at, { weekday: 'short', day: 'numeric', month: 'short' }), is = day !== said; said = day; return i++ >= from && row(e, is && day); }).filter(Boolean));
    if (!begun) box.append(part);
  }
  const left = view.list.length - chosen.shown;
  if (left > 0) {
    box.append(keyed('more', button('all', `Show ${Math.min(step(), left)} more of ${left} questions`, () => {
      const from = chosen.shown;
      chosen.shown += step();
      box.querySelector('[data-k=more]').remove();
      questions(box, from);
      drawn = of();
      const next = box.querySelector('[data-k=more]');
      if (next) next.focus({ preventScroll: true });
    })));
  }
}

/* ---------- when, and for which tasks ---------- */

/* the tasks, and on a phone the bars too, are a row that a press unfolds; true: it is open */
function lifted(p, key, title, draw) {
  const is = isOpen(key);
  p.append(folder(key, is, () => { chosen.folds[key] = !is; $('#' + p.id).replaceWith(draw()); drawn = of(); focusOn(key); }, el('b', '', title)));
  return is;
}

function chart() {
  const v = view, n = v.bars.length, noun = LISTS[v.what], title = v.unit === 'week' ? `${noun} week by week` : `${noun} night by night`, p = panel('when1', !Shell.phone() && title);
  if (Shell.phone() && !lifted(p, 'chart', title, chart)) return p;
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
  const title = `Tasks with the most ${LISTS[v.what].toLowerCase()}`, p = panel('by');
  if (!lifted(p, 'most', title, tasks)) return p;
  p.append(el('p', 'mut', 'Choose one to see only those.'));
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

const titled = () => Shell.title(night() ? `Decisions, night of ${Shell.dateOf(night())}` : 'Decisions');
const of = () => [log.collected_at, log.tonight, log.brief, log.lost, night(), JSON.stringify([filter, chosen]), Shell.phone()].join('|');

function draw() {
  const n = night();
  view = L.view(log, filter, n, chosen.what, chosen.what === 'asks' ? chosen.state : 'all');
  groups = chosen.what === 'took' ? L.shelves(view) : [];
  start = L.unfolded(groups, first(), asked(), view.words.length > 0 || !!filter.story);
  Shell.headline(view.headline.replace(/(\d) (?=[a-z])/g, '$1\u00a0'), view.subLine);        // a number stays with its word
  let instead = null;                        // what stands in place of a search that cannot be told yet
  if (view.words.length && Shell.missing(log)) [view, instead] = Shell.unsure(view, log);
  Shell.behind(view.behind);
  ways = { earlier: view.earlier, later: view.later || (n && 'every') };       // after the newest night comes every night
  Shell.away(!!n);
  Shell.drawNight(n, { ...ways, label: 'Every night', today: n && 'Every night' });
  Shell.carry(n === log.tonight ? null : n);
  titled();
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
  drawn = of();
  sheet();
}

function render() {
  const held = document.activeElement && document.activeElement.dataset.k;
  tip(null);
  if (log) draw(); else shelf.sheet();
  const again = held && document.querySelector(`[data-k="${CSS.escape(held)}"]`);
  if (again) again.focus({ preventScroll: true });
}

function changed() {
  Object.assign(chosen, { shown: page(), folds: { chart: chosen.folds.chart, most: chosen.folds.most }, more: {}, nights: 0 });
  picked = null;
  render();
}

function leave() {
  reads++;
  view = picked = reading = all = null;
  shelf.leave();
  tip(null);
}

function open(was) {
  const stood = view, id = own(), { open: left, row: from, ...rest } = was || {};
  leave();
  Object.assign(chosen, was ? rest : fresh());
  // Tonight leads to the questions of its night
  if (!was && (history.state || {}).list) Object.assign(chosen, { what: history.state.list, state: 'all' });
  if (log && stood && drawn === of()) { view = stood; Shell.away(!!night()); titled(); sheet(); }        // it lies there as it was drawn
  else if (log) render();
  else {
    $('#page').textContent = '';
    Shell.drawNight(night(), { label: 'Every night' });
    Shell.waiting();
  }
  if (!id) { shelf.focusOn(from); return load(); }
  return Promise.all([shelf.again({ ...(left && left.id === id ? left : { id }), ...(from && { link: from }) }), load()]);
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
  close() { leave(); drawn = null; },
  changed,
  tick: load,
  key: e => Screen.key(e),
  night(way) {
    const to = way === 'today' ? 'every' : ways[way];
    if (!to) return;
    Object.assign(chosen, fresh());
    Shell.visit(addressOf(to === 'every' ? null : to));
  },
  kept: how => ({ ...chosen, folds: { ...chosen.folds }, more: { ...chosen.more }, ...shelf.kept(how) }),
});
})();
