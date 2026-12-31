/* The Sessions page: every session, one line each, a day's sessions of one task folded into one row; and one of them on a screen of its own at an address
   of its own (?session=…). It draws what sessionlogic.js worked out from sessions.json and session.json.
   Everything from the log is put on the page as text, never as HTML. */
(function () {
'use strict';
const L = SessionLogic;
const { $, el, button, tip, money, count, ist, RESULT, nameOf, paint, keyed } = Parts;
const { filters } = Shell, { filter } = filters;
const PAGE = 14, MOST = 12, FEW = 3, ROWS = 6, STEPS = 6, TALK = 6;       // shown before "more": rows, sessions of a folded one, points, tools, calls, questions
const KEEP = 12;                           // sessions read since the app was opened, in memory only

const chosen = { order: 'late', shown: PAGE, unfolded: [], whole: [], sizes: false };       // of the list: `unfolded` the rows that are open, `whole` those with all of theirs. Back brings it again
let reading = null;                        // the session on screen: { id, from, under, part, parts, data or error }; `under` what lay open before it
let one = {}, data = null;                 // of that session: what is unfolded in its parts, and what was read
let log = null, view = null;               // the list as read, and as filtered
let reads = 0, ways = {}, lastRead = '';
const known = new Map();
let drawn = null;                          // of what the list on the page was drawn; null: it is not there
let listNight = null;                      // the night the list was last on

const param = name => new URLSearchParams(location.search).get(name);
/* while a session is open its address is there, and the list behind it is on the night it was on */
const night = () => { const n = param('session') ? listNight : param('night'); return n && /^\d{4}-\d\d-\d\d$/.test(n) && !Number.isNaN(Date.parse(n)) ? n : null; };
const addressOf = id => 'sessions?session=' + encodeURIComponent(id);
const listAddress = () => 'sessions' + (listNight ? '?night=' + listNight : '');
const shown = () => $('#detail');

const time = text => ist(text, { hour: '2-digit', minute: '2-digit' });
const day = text => ist(text, { weekday: 'short', day: 'numeric', month: 'short' });
const figure = (v, write = String) => v == null ? 'Not recorded' : write(v);
const STATE = { settled: 'settled', again: 'asked again' };
const badgeOf = s => s.result === 'you' && STATE[s.asks] ? ['', `${RESULT.you} · ${STATE[s.asks]}`] : [s.result, RESULT[s.result]];

const byWhom = s => [nameOf('kind', s.kind), s.work && s.work !== 'unknown' ? nameOf('work', s.work) : '',
  s.model && s.model !== 'unknown' ? nameOf('model', s.model) : ''].filter(Boolean).join(' · ');
/* a plain click only: a new tab is the browser's */
const follows = (a, go) => { a.addEventListener('click', e => { if (e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return; e.preventDefault(); go(); }); return a; };

/* how high the context went, as a bar with the budget marked: inside it violet, past it red */
function level(peak, scale) {
  const bar = el('span', 'lvl' + (peak > scale ? ' longer' : ''));
  bar.setAttribute('aria-hidden', 'true');
  const inside = el('i'), past = el('i', 'past'), line = el('b');
  inside.style.width = Math.min(peak || 0, log.budget) / scale * 100 + '%';
  past.style.width = Math.max(0, Math.min(peak || 0, scale) - log.budget) / scale * 100 + '%';
  line.style.left = log.budget / scale * 100 + '%';
  bar.append(inside, past, line);
  return bar;
}

/* ---------- every session ---------- */

const LOUD = ['you', 'failed', 'back', 'running'];        // how it ended, where that is more than a quiet word
/* when, what, how it ended, how big: the same places for one session and for a folded row */
function fill(box, { story, start, name, says, marks, quiet, peak, tokens, last, hit }) {
  const by = chosen.order === 'tokens', size = by ? tokens : peak, said = el('span', 'who'), big = el('span', 'size');
  box.style.setProperty('--c', last === 'none' ? '#C9C5D8' : paint(last));
  const id = view.titles[story] && says.startsWith(story);          // a number is never broken at its hyphen
  const words = [says, quiet].filter(Boolean).join(' · ');
  if (id) { said.append(el('span', 'id')); said.firstChild.append(el('span', 'nb', story)); }
  said.append(id ? words.slice(story.length) : words);
  for (const [cls, text] of marks) said.append(...(said.textContent ? [' '] : []), el('span', 'bd ' + cls, text));
  if (!by) big.append(level(peak, view.scale));
  big.append(el('strong', !by && peak > log.budget ? 'over' : '', size == null ? 'Not recorded' : L.tokens(size)));
  if (!by && peak > log.budget) big.append(el('span', 'vh', ' past the budget'));
  box.append(el('span', 'when', (chosen.order === 'late' ? '' : ist(start, { day: 'numeric', month: 'short' }) + ', ') + time(start)), name, said, big, ...(hit ? [el('span', 'hit', hit)] : []));
  return box;
}

/* one session: the whole row opens it */
function row(s, within) {
  const { name, says } = L.line(s, view.titles, within), a = follows(keyed('open:' + s.id, el('a', 'ses' + (within === 'in' ? ' in' : ''))), () => read(s.id, 'open:' + s.id));
  a.href = addressOf(s.id);
  const loud = LOUD.includes(s.result), above = within ? `${s.story || ''} ${view.titles[s.story] || ''}` : '';
  return fill(a, { ...s, name: el('strong', 'name' + (!within && view.titles[s.story] ? ' tt' : ''), name), says, marks: loud ? [badgeOf(s)] : [], quiet: loud || s.result === 'none' ? '' : RESULT[s.result], last: s.result, hit: L.around(s, view.q, `${name} ${says} ${above}`) });
}

/* several of one task: the row unfolds them under it */
function folded(r) {
  const g = L.group(r.sessions), first = r.sessions[0];
  // a search opens the row whose own words do not say why it was found; what is remembered of that one is that it was shut
  const found = view.q && r.sessions.some(s => L.around(s, view.q, `${first.story || ''} ${view.titles[first.story] || ''}`)), key = found ? `shut ${view.q} ${r.key}` : r.key;
  const pressed = chosen.unfolded.includes(key), is = pressed !== !!found, all = chosen.whole.includes(r.key), title = first.kind !== 'bench' && view.titles[first.story];
  const b = keyed('fold:' + r.key, button('ses grp', null, () => { chosen.unfolded = pressed ? chosen.unfolded.filter(k => k !== key) : [...chosen.unfolded, key]; relist(); }));
  b.setAttribute('aria-expanded', is);
  fill(b, { ...g, story: first.story, start: first.start, name: el('strong', 'name' + (title ? ' tt' : ''), g.name || title || first.story), says: [title && first.story, g.says].filter(Boolean).join(' · ') });
  if (!is) return [b];
  const box = el('div', 'inside'), n = r.sessions.length, some = all || n <= MOST + 1 ? r.sessions : r.sessions.slice(0, MOST);
  box.append(...some.map(s => row(s, 'in')));
  if (some.length < n) box.append(keyed('all:' + r.key, button('rest', `Show all ${n}`, () => { chosen.whole = [...chosen.whole, r.key]; relist(); })));
  return [b, box];
}

function sizes() {
  const box = el('section', 'p');
  box.id = 'sizes';
  const most = Math.max(1, ...view.sizes.map(o => o.count)), plot = el('div', 'cols');
  for (const o of view.sizes) {
    const b = keyed('size:' + o.key, button('col' + (o.on ? ' on' : ''), null, () => {
      filter.size = o.on ? filter.size.filter(k => k !== o.key) : [...filter.size, o.key];
      changed();
    }));
    b.setAttribute('aria-pressed', o.on);
    b.disabled = !o.count && !o.on;
    const bar = el('i', o.key === 'l' || o.key === 'x' ? 'past' : o.key === 'unknown' ? 'blank' : '');
    bar.style.height = `calc((100% - 26px) * ${o.count / most})`;        // 26: the room for its count
    const pole = el('span', 'pole');
    pole.append(el('b', '', o.count), bar);
    b.append(pole, el('span', 'under', nameOf('size', o.key)));
    plot.append(b);
  }
  if (Shell.phone()) {                       // the list comes first there
    const on = chosen.sizes || !!filter.size.length, b = keyed('sizes', button('srow', null, () => { chosen.sizes = !on; if (on && filter.size.length) { filter.size = []; changed(); } else relist('#sizes', sizes); }));
    b.setAttribute('aria-expanded', on);
    b.append(el('b', '', 'How big they grew'));
    box.append(b);
    if (!on) return box;
  } else box.append(el('h2', '', 'How big they grew'));
  box.append(el('p', 'mut', `By highest context. Red is past the ${log.budget / 1000}K budget. Choose one to see only those.`), plot);
  return box;
}

function list() {
  const box = el('section', chosen.order === 'late' ? '' : 'dated');
  box.id = 'list';
  const head = el('div', 'ph');
  head.append(el('h2', '', count(view.sessions.length, 'session')), Parts.segmented({ late: 'Latest', peak: 'Highest context', tokens: 'Most tokens' },
    chosen.order, k => { chosen.order = k; chosen.shown = PAGE; view = L.view(log, filter, night(), k); relist(); }, 'Order'));
  box.append(head);
  if (!view.sessions.length) box.append(el('p', 'none', 'No session matches. Clear a filter to see them.'));
  if (view.sessions.length) {
    if (chosen.order === 'late') box.append(el('p', 'sesh', 'Highest context'));        // in another order the pressed button says what the figures are
  }
  const { days, left, older } = L.days(view, chosen.order, chosen.shown);
  for (const group of days) {
    const part = el('div', 'day');
    if (group.day) {
      const h = el('p', 'dayhead');
      h.append(el('strong', '', day(group.day + 'T12:00:00+05:30')), el('span', 'mut', count(group.count, 'session') + (group.tokens == null ? '' : ` · ${L.tokens(group.tokens)} tokens`)));
      part.append(h);
    }
    for (const r of group.rows) part.append(...(r.sessions.length > 1 ? folded(r) : [row(r.sessions[0], view.alone)]));
    box.append(part);
  }
  if (left) box.append(keyed('more', button('all', `Show more: ${older.toLocaleString('en-US')} ${chosen.order === 'late' ? 'older' : 'left'}`, () => { chosen.shown += 2 * PAGE; relist(); })));
  return box;
}

/* what only unfolds: that part alone is drawn again, as the sums stay as they are */
function relist(where = '#list', draw = list) {
  const held = document.activeElement && document.activeElement.dataset.k;
  $(where).replaceWith(draw());
  drawn = of();
  focusOn(held);
}

/* the list lies behind an open session as it was drawn: shutting that one draws it again only when it would be another */
const of = () => [log.collected_at, log.brief, log.lost, night(), JSON.stringify([filter, chosen])].join('|');
const titled = n => Shell.title(n ? `Sessions, night of ${Shell.dateOf(n)}` : 'Sessions');

function drawList() {
  const n = night();
  view = L.view(log, filter, n, chosen.order);
  Shell.headline(view.headline, view.subLine);
  let instead = null;                        // what stands in place of a search that cannot be told yet
  if (filter.q.trim() && Shell.missing(log)) [view, instead] = Shell.unsure(view, log);
  Shell.behind(view.behind);
  const out = $('#out');                    // how a night's bad ends are found, however far down they stand
  out.hidden = !view.ends.length || !!instead;
  out.replaceChildren(...view.ends.map(([key, n, over]) => keyed('end:' + key, button('end', `${n} ${RESULT[key].toLowerCase()}${over ? ', settled' : ''}`, () => { filter.result = [key]; changed(); }))));
  ways = { earlier: view.earlier, later: view.later || (n && 'every') };       // after the newest night comes every night
  Shell.away(!!n);
  Shell.drawNight(n, { ...ways, label: 'Every night', today: n && 'Every night' });
  Shell.carry(n === log.tonight ? null : n);
  listNight = n;
  titled(n);
  if (view.all.length) filters.draw(view, n ? 'The whole night' : 'Every session'); else filters.hide();
  const grid = el('div', 'grid');
  if (instead) grid.append(instead);
  else if (view.all.length) grid.append(sizes(), list());
  else grid.append(el('p', 'none', 'Another night, or every night, is one tap away.'));
  $('#page').replaceChildren(grid);
  drawn = of();
  sheet();
}

/* ---------- one session ---------- */

const panel = (id, title, ...more) => {
  const p = el('section', 'p');
  p.id = id;
  if (title) p.append(el('h2', '', title));
  p.append(...more.filter(Boolean));
  return p;
};

/* "Show all 12" for a list that is longer than it shows */
function fold(key, n, most) {
  if (n <= most) return null;
  const b = keyed('fold:' + key, button('rest', one[key] ? 'Show fewer' : `Show all ${n}`, () => { one[key] = !one[key]; redraw(); }));
  b.setAttribute('aria-expanded', !!one[key]);
  return b;
}

function points(items, key) {
  const ul = el('ul', 'points');
  for (const item of one[key] ? items : items.slice(0, FEW)) {
    const li = el('li');
    li.append(el('span', one[key] ? '' : 'clamp3', item));
    ul.append(li);
  }
  const b = fold(key, items.length, FEW) || (!one[key] && items.some(t => t.length > 200) ? fold(key, Infinity, 0) : null);
  if (b && !one[key] && items.length <= FEW) b.textContent = 'Read in full';
  return [ul, b];
}

function did() {
  const p = panel('did', null, el('p', 'r', byWhom(data) + (data.paused ? ` · ${L.long(data.paused)} of it paused` : '')));
  if (data.kind === 'subagent') {
    p.append(el('p', 'said', data.text || 'What it was asked is not recorded.'), keyed('up', button('rest', 'Open the session that started it', () => read(data.parent, 'up'))));
    return p;
  }
  if (data.kind === 'bench' || data.kind === 'manual') {
    p.append(el('p', 'said', data.text || (data.kind === 'bench' ? 'The run it belongs to is not recorded.' : 'No words were recorded.')));
    return p;
  }
  if (data.needs_items.length) {
    const said = { open: 'Needs you', settled: 'It needed you · settled', again: 'It needed you · asked again' }[data.asks] || 'It needed you';
    p.append(el('h2', data.asks === 'open' ? 'open-ask' : '', said), ...points(data.needs_items, 'needs').filter(Boolean));
    if (data.done_items.length) p.append(el('h2', '', 'What it did'));
  }
  if (!data.done_items.length && data.last_answer) {
    const text = data.last_answer, whole = one.last || text.length < 500, more = keyed('fold:last', button('rest', whole ? 'Show less' : 'Read in full', () => { one.last = !one.last; redraw(); }));
    more.hidden = text.length < 500;
    p.append(el('h2', '', 'Its last answer'), el('p', 'mut', data.result === 'running' ? 'Its summary comes when it ends.' : 'No summary is linked to this session, so this is the best there is on what it did.'),
      el('p', 'last' + (whole ? '' : ' clamp7'), text), more);
    if (whole && data.last_answer_cut) p.append(el('p', 'mut', `${data.last_answer_cut.toLocaleString('en-GB')} more characters are in the log.`));
  }
  if (data.done_items.length) p.append(...points(data.done_items, 'did').filter(Boolean));
  else if (!data.last_answer) p.append(el('p', 'mut', 'No summary was recorded for this session.'));
  const same = data.story && log ? log.sessions.filter(s => s.story === data.story).length : 0;
  if (same > 1) p.append(keyed('same', button('rest', `See all ${same} sessions of this task`, () => {
    filters.clear();
    filter.story = data.story;
    Object.assign(chosen, { order: 'late', shown: PAGE, unfolded: [], whole: [] });
    Shell.visit('sessions');
  })));
  return p;
}

function figures(v) {
  const p = panel('figures', null), dl = el('dl');
  const cell = (value, name, more, big) => {
    const d = el('div', big ? 'lead' : ''), dd = el('dd', value === 'Not recorded' ? 'no' : '', value), dt = el('dt', '', name);
    if (more) dt.append(el('span', '', more));
    d.append(dd, dt);
    dl.append(d);
  };
  const over = v.over > 0 ? `${L.tokens(v.over)} past the ${data.budget / 1000}K budget` : data.peak == null ? '' : `inside the ${data.budget / 1000}K budget`;
  cell(figure(data.peak, L.tokens), 'highest context', over, true);
  const t = data.own_tokens, all = data.tokens;
  cell(figure(all, L.tokens), data.helpers.length ? 'tokens, with its helpers' : 'tokens in all',
    t && all ? `${Math.round(t.again / (t.new + t.written + t.again + t.output || 1) * 100)}% read again from the cache` : '', true);
  const open = data.kind === 'manual' ? 'from first to last word' : data.result === 'running' ? 'so far' : 'from start to end';
  cell(figure(v.size), open, data.paused ? `${L.long(data.paused)} of it paused for the usage limit` : '');
  cell(figure(data.calls), 'calls to the model');
  cell(figure(data.tools), 'tool calls', data.failed ? `${data.failed} failed` : '');
  cell(data.cost_usd == null ? 'Not recorded' : money(data.cost_usd), 'at API prices');
  p.append(dl);
  return p;
}

const at = text => L.moment(data, text);      // with its day when the session lies on more than one

function growthPanel(v) {
  const n = v.bars.length, each = n ? v.bars[0].last - v.bars[0].n + 1 : 0;
  const p = panel('grow', null, el('p', 'mut', n === 1 ? 'One call to the model.' : `Each bar is ${each === 1 ? 'one call' : `${each} calls`} to the model, as high as the context was.`));
  const plot = el('div', 'plot'), axis = el('div', 'axis'), bars = el('div', 'bars');
  bars.setAttribute('role', 'img');
  bars.setAttribute('aria-label', `The context at each of ${data.calls} calls, from ${L.tokens(data.first ?? v.bars[0].size)} to ${L.tokens(data.peak)} at its highest.`);
  const step = Parts.stepFor(v.top / 1000) * 1000;
  for (let t = 0; t <= v.top; t += step) {
    const line = el('span', t ? '' : 'zero', t ? t / 1000 + 'K' : '0');
    line.style.bottom = t / v.top * 100 + '%';
    axis.append(line);
  }
  const budget = el('span', 'budget');
  budget.style.bottom = v.line * 100 + '%';
  budget.append(el('b', '', `Budget ${data.budget / 1000}K`));
  for (const b of v.bars) {
    const bar = el('i'), past = el('u');
    bar.style.height = (b.inside + b.past) * 100 + '%';
    past.style.height = b.past / (b.inside + b.past || 1) * 100 + '%';
    if (b.past) bar.append(past);
    bars.append(bar);
  }
  plot.append(axis, bars, budget);
  const ends = el('p', 'ends');
  ends.append(el('span', '', at(v.bars[0].at)), el('span', '', `${data.calls} calls`), el('span', '', at(v.bars[n - 1].at)));
  const said = el('p', 'told', '');
  said.setAttribute('aria-live', 'polite');
  const show = i => {
    [...bars.children].forEach((b, k) => b.classList.toggle('on', k === i));
    bars.classList.toggle('picked', i != null);
    said.textContent = i == null ? hint : L.told(data, v.bars[i]);
  };
  const top = v.bars.reduce((a, b) => b.size > a.size ? b : a), hint = `${Shell.phone() ? 'Tap a bar, or slide along them,' : 'Point at a bar'} to see what came in. Highest: ${L.tokens(top.size)} at ${at(top.at)}.`;
  const under = e => { const r = bars.getBoundingClientRect(); return Math.max(0, Math.min(n - 1, Math.floor((e.clientX - r.left) / r.width * n))); };
  bars.onpointermove = e => { if (e.pointerType === 'mouse') show(under(e)); };
  bars.onpointerleave = e => { if (e.pointerType === 'mouse') show(null); };
  bars.onclick = e => show(under(e));
  Parts.slides(bars, under, show);
  p.append(plot, ends, said);
  show(null);
  for (const c of data.cuts) p.append(el('p', 'mut', `At ${at(c.at)} it was cut back from ${L.tokens(c.from)} to ${L.tokens(c.to)}.`));
  return p;
}

function filledPanel(v) {
  const p = panel('fill', `What filled the ${L.tokens(data.peak)}`, el('p', 'mut', 'Up to its highest point. The sizes are measured; how they split is worked out from the length of each answer.'));
  const dl = el('dl');
  for (const f of v.filled) {
    const d = el('div'), whole = el('dd', 'bar'), bar = el('i');
    whole.setAttribute('aria-hidden', 'true');
    whole.append(bar);
    bar.style.width = Math.max(1, f.share * 100) + '%';
    const dd = el('dd');
    dd.append(el('strong', '', L.tokens(f.tokens)), el('span', '', ` ${f.share < .01 ? 'under 1' : Math.round(f.share * 100)}%`));
    d.append(el('dt', '', f.name), dd, whole);
    dl.append(d);
  }
  p.append(dl);
  return p;
}

function toolsPanel() {
  const p = panel('tools', null, el('p', 'mut', 'What each one brought in, over the whole session. Choose one to see its calls.'));
  const all = data.by_tool;
  for (const t of one.tools ? all : all.slice(0, ROWS)) {
    const on = one.tool === t.tool, b = keyed('tool:' + t.tool, button('tool' + (on ? ' on' : ''), null, () => { one.tool = on ? null : t.tool; redraw(); toSteps(); }));
    b.setAttribute('aria-pressed', on);
    b.append(el('strong', '', t.tool), el('b', '', L.tokens(t.tokens)), el('span', '', L.toolLine(t)));
    p.append(b);
  }
  const more = fold('tools', all.length, ROWS);
  if (more) p.append(more);
  return p;
}

/* the calls just chosen may lie off the screen */
function toSteps() {
  const r = $('#steps').getBoundingClientRect();
  if (r.top < 0 || r.top > innerHeight * (Shell.phone() ? .45 : .7)) $('#steps').scrollIntoView({ block: Shell.phone() ? 'start' : 'center' });
}

function stepsPanel() {
  const failed = data.failed, head = el('div', 'ph');
  const title = one.tool === L.FAILED ? 'The calls that failed' : one.tool ? `The biggest calls of ${one.tool}` : 'The biggest single calls';
  head.append(el('h2', '', title));
  if (one.tool || failed) head.append(Parts.segmented({ all: 'All tools', ...(one.tool && one.tool !== L.FAILED ? { [one.tool]: one.tool } : {}), ...(failed ? { [L.FAILED]: `${failed} failed` } : {}) },
    one.tool || 'all', k => { one.tool = k === 'all' ? null : k; redraw(); }, 'Calls'));
  const p = panel('steps', null, head), some = L.steps(data, one.tool, one.tool === L.FAILED ? 99 : STEPS), ol = el('ol');
  for (const s of some) {
    const li = el('li'), what = el('div');
    const [first, then] = L.about(s);
    what.append(el('p', 'clamp', first));
    if (then) what.append(el('p', 'mut one-line', then));
    what.append(el('p', 'mut', [s.tool, `call ${s.n}`, at(s.at), s.seconds == null ? '' : s.seconds < 1 ? 'under 1s' : s.seconds < 60 ? Math.round(s.seconds) + 's' : L.long(s.seconds / 60), s.failed && one.tool !== L.FAILED ? 'failed' : ''].filter(Boolean).join(' · ')));
    li.append(el('strong', '', '+' + L.tokens(s.tokens)), what);
    ol.append(li);
  }
  p.append(some.length ? ol : el('p', 'mut', 'None of its calls brought anything in.'));
  if (one.tool === L.FAILED && failed > some.length) p.append(el('p', 'mut', `The first ${some.length} are listed.`));
  return p;
}

const ASKED = { owner: 'You', runner: 'The autopilot', bench: 'The bench', system: 'The system' };
function talk(q, i) {
  const d = keyed('talk:' + i, el('details', 'talk')), sum = el('summary'), head = el('p', 'r');
  d.open = !!(one.open || {})[i];
  d.addEventListener('toggle', () => { (one.open = one.open || {})[i] = d.open; });
  head.append(el('strong', '', ASKED[q.by] || q.by), el('span', '', time(q.at) + (q.calls ? ` · ${count(q.calls, 'call')}` : '')), el('em', '', q.grew > 0 ? '+' + L.tokens(q.grew) : ''));
  sum.append(head, el('p', 'ask', q.question || 'No words were recorded.'));
  d.append(sum);
  const cut = n => n ? el('p', 'mut', `${n.toLocaleString('en-GB')} more characters are in the log.`) : null;
  d.append(...[cut(q.question_cut), el('p', 'mut', 'The last answer'), el('p', 'ans', q.answer || 'No answer was recorded.'), cut(q.answer_cut)].filter(Boolean));
  return d;
}

function askedPanel(v) {
  const p = panel('asked', null,
    el('p', 'mut', 'The figure on the right is what the context grew by until the next one. Open one to read the answer.'));
  const list = one.noted ? data.questions : v.asked, shown = one.asked ? list : list.slice(0, TALK);
  if (!list.length) p.append(el('p', 'mut', 'Nothing but notes of the system.'));
  // over more than one day, each day has its heading
  let last = data.end && L.dayOf(data.start) === L.dayOf(data.end) ? L.dayOf(data.start) : null;
  for (const q of shown) {
    if (L.dayOf(q.at) !== last) p.append(el('h3', 'daytalk', day(q.at)));
    last = L.dayOf(q.at);
    p.append(talk(q, data.questions.indexOf(q)));
  }
  const feet = el('p', 'feet'), more = fold('asked', list.length, TALK);
  if (more) feet.append(more);
  if (v.noted.length) feet.append(keyed('noted', button('rest', one.noted ? 'Hide the notes of the system' : `With ${count(v.noted.length, 'note')} of the system`, () => { one.noted = !one.noted; redraw(); })));
  if (feet.children.length) p.append(feet);
  return p;
}

function helpersPanel() {
  const p = panel('help', null, el('p', 'mut', 'Sessions it started. Each has a context of its own.'));
  for (const h of data.helpers) {
    const a = follows(keyed('help:' + h.id, el('a', 'tool')), () => read(h.id, 'help:' + h.id));
    a.href = addressOf(h.id);
    a.append(el('strong', '', h.what || 'What it was asked is not recorded'), el('b', '', figure(h.peak, L.tokens)),
      el('span', '', [h.model ? nameOf('model', h.model) : '', L.tokens(h.tokens) + ' tokens', count(h.tools || 0, 'tool call')].filter(Boolean).join(' · ')));
    p.append(a);
  }
  return p;
}

/* what stands behind each press */
function part(id, v) {
  const has = { did: () => [did()], figures: () => [figures(v)], size: () => [v.bars.length && growthPanel(v), v.filled.length && filledPanel(v)],
    tools: () => [toolsPanel(), stepsPanel()], asked: () => [askedPanel(v)], help: () => [helpersPanel()] }[id];
  const pile = el('div', 'pile');
  pile.append(...has().filter(Boolean));
  return [pile];
}

/* A session has an address, so the browser's Back leads from it to what lay there before: the list, or the session it was opened from. The list behind it
   waits, so only the screen is drawn. */
function read(id, from) {
  reading = { id, from, under: opened(), parts: {} };
  sheet();
  shown().querySelector('.dx').focus({ preventScroll: true });
  return fetched(reading);
}
/* one that failed or was sent back says why somewhere in what it did: that part is open, and whole, until another is pressed */
function unfold(mine) {
  const d = mine.data;
  if (mine.part !== undefined || d.kind !== 'phase' || !['back', 'failed'].includes(d.result) || !(d.done_items.length || d.last_answer)) return;
  Object.assign(mine, { part: 'did', itself: true, parts: { ...mine.parts, did: true, last: true } });
}
/* what was read of it since the app was opened stands there at once, and is read again when the log is newer */
async function fetched(mine) {
  const had = known.get(mine.id);
  if (had && !mine.data) { mine.data = had; unfold(mine); redraw(); }
  if (mine.data && log && mine.data.collected_at === log.collected_at) return;
  let got;
  try { got = await Shell.read('session.json?id=' + encodeURIComponent(mine.id)); } catch (error) { got = { error: error.message }; }
  if (!got.error) {
    known.delete(mine.id);
    known.set(mine.id, got);
    if (known.size > KEEP) known.delete(known.keys().next().value);
  }
  if (reading !== mine) return;
  mine.error = got.error;
  if (!got.error) { const fresh = !mine.data; mine.data = got; if (fresh) unfold(mine); }
  redraw();
}
/* the ones before and after it go by time, among those of the list; the next takes the place of this one, so that ten of them are still one Back */
const beside = k => view && L.beside(view, reading.id, k);
function turn(way) {
  const id = beside(way === 'before' ? -1 : 1);
  if (!id) return;
  Shell.move(addressOf(id), () => {
    reading = { id, from: reading.from, under: reading.under, part: reading.itself ? undefined : reading.part, parts: {} };
    sheet();
    fetched(reading);
    const b = shown().querySelector(`[data-k="d:${way}"]`);
    (b.disabled ? shown().querySelector('.dx') : b).focus({ preventScroll: true });
  }, { instead: true });
}
/* Back brings what lay open here: a session, its part that was open, as far down as it was read */
async function again({ y, link, ...was }) {
  const mine = reading = { ...was, parts: was.parts || {} };
  sheet();
  await fetched(mine);
  if (reading !== mine) return;
  shown().scrollTop = y || 0;
  const from = link && document.querySelector(`#detail [data-k="${CSS.escape(link)}"]`);
  if (from) from.focus({ preventScroll: true });
  else if (!shown().contains(document.activeElement)) { shown().tabIndex = -1; shown().focus({ preventScroll: true }); }      // the next Tab is in the window, not on the page behind it
}
/* what Back needs for that: never what was read */
const opened = () => reading && { id: reading.id, from: reading.from, under: reading.under, part: reading.part, itself: reading.itself, parts: reading.parts, y: shown().scrollTop };

const cameFrom = () => (history.state || {}).from;            // the page it was opened from: the way out leads back to it
const focusOn = key => { const row = key && document.querySelector(`#detail:not([hidden]) [data-k="${CSS.escape(key)}"], #page [data-k="${CSS.escape(key)}"]`); if (row) row.focus({ preventScroll: true }); };
function shut() {
  const { from } = reading, before = history.state && history.state.layer;        // a phone has a step of its own for one that came by its address
  if (!Shell.left() && (before || cameFrom())) { history.back(); return; }          // Back knows what lay before it
  reading = null;
  if (Shell.left()) { sheet(); return; }          // the browser went there already, and draws it
  if (param('session')) Shell.move(listAddress(), () => {}, { instead: true });         // come by its address: nothing lies before it
  render();
  focusOn(from);
}

/* the screen alone is drawn again, and what had the focus has it still */
function redraw() {
  const held = document.activeElement && document.activeElement.dataset.k;
  sheet();
  focusOn(held);
}

function sheet() {
  const root = shown();
  if (!reading) { data = null; if (!root.hidden) { root.hidden = true; Shell.over(); Screen.clear(); root.textContent = ''; } return; }
  const same = !root.hidden && root.dataset.id === reading.id, scrolled = root.scrollTop, mine = reading, from = cameFrom();
  data = mine.data || null;
  one = mine.parts;
  root.dataset.id = mine.id;
  root.hidden = false;
  Shell.over(shut, addressOf(mine.id), 1, true);
  const v = data && L.one(data), name = id => { const s = id && view.all.find(s => s.id === id); return s ? L.line(s, view.titles).name + ', ' + time(s.start) : null; };
  const say = v && { badge: data.result ? badgeOf(data) : ['', nameOf('kind', data.kind)], title: v.title, facts: v.facts, now: v.now, next: v.next, asks: v.asks, steps: [], parts: v.parts };
  Screen.draw({ kind: 'Session', say, back: mine.under ? 'Back to the session' : from === 'tonight' ? 'Back to the night' : from === 'tasks' ? 'Back to the task' : from ? 'Back' : 'Back to the sessions', shut, step: turn,
    before: name(beside(-1)), after: name(beside(1)), open: mine.part, press: id => Screen.hold(id, () => { mine.part = mine.part === id ? null : id; mine.itself = false; redraw(); }), fill: id => part(id, v), error: mine.error });
  if (say) Shell.title(v.title);
  root.scrollTop = same ? scrolled : 0;
}

/* ---------- reading and drawing ---------- */

function render() {
  const held = document.activeElement && document.activeElement.dataset.k;
  tip(null);
  if (log) drawList(); else sheet();
  const again = held && document.querySelector(`[data-k="${CSS.escape(held)}"]`);
  if (again) again.focus({ preventScroll: true });
}

function changed() {
  chosen.shown = PAGE;
  render();
}

function leave() {
  reads++;
  view = reading = null;
  Screen.clear();
  tip(null);
}

async function open(was) {
  const stood = view;
  leave();
  const { open: left, row, ...rest } = was || {}, id = param('session'), mine = reads;
  Object.assign(chosen, rest);
  if (log && stood && drawn === of()) {
    view = stood;
    titled(listNight);
    Shell.away(!!listNight);
    sheet();
  } else if (log) render();
  else {
    $('#page').textContent = '';
    if (id) Shell.headline('Reading the session…'); else { Shell.drawNight(night(), { label: 'Every night' }); Shell.waiting(); }
  }
  if (id) {                                // the session first: the list is only needed for its arrows, and to lie behind it
    await again({ ...(left && left.id === id ? left : { id }), ...(row && { link: row }) });
    if (mine !== reads) return;
  } else focusOn(row);
  return load();
}

async function load() {
  const mine = ++reads;
  try {
    const got = await Shell.read(Shell.ask('sessions.json', log, log && log.collected_at));
    if (mine !== reads) return;
    log = got.same ? { ...log, now: got.now, tonight: got.tonight } : got;
    Shell.unread(null);
    // drawn again only when something changed, so the page does not move while it is read
    const seen = [log.collected_at, log.tonight, log.brief].join();
    if (log.brief) Shell.later(load);
    if (reading && (!reading.data || reading.data.collected_at !== log.collected_at)) fetched(reading);
    if (view && seen === lastRead) return;
    lastRead = seen;
    render();
  } catch (error) {
    if (mine !== reads) return;
    if (log) log.lost = true;
    render();
    Shell.unread(error, log && log.collected_at);
    if (!log) { Shell.headline('The sessions cannot be shown.'); filters.hide(); }
  }
}

Screen.turned(() => reading && redraw());       // what is open may be another page's
Shell.page('sessions', {
  open,
  close() { leave(); drawn = null; },
  changed,
  tick: load,
  key: e => Screen.key(e),
  night(way) {
    const to = way === 'today' ? 'every' : ways[way];
    if (!to) return;
    chosen.shown = PAGE;
    Shell.visit(to !== 'every' ? 'sessions?night=' + to : 'sessions');
  },
  kept: how => ({ ...chosen, open: how === 'under' ? reading && reading.under : how ? opened() : null, row: how === 'under' && reading ? reading.from : null }),
});
})();
