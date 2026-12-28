/* The Sessions page: every session with the shared filter, and one of them in full at an address of its own
   (?session=…). It draws what sessionlogic.js worked out from sessions.json and session.json.
   Everything from the log is put on the page as text, never as HTML. */
(function () {
'use strict';
const L = SessionLogic;
const { $, el, button, badge, tip, money, count, ist, RESULT, colour, nameOf, paint, nameFor, called, named, keyed } = Parts;
const { filters } = Shell, { filter } = filters;
const PAGE = 30, FEW = 3, ROWS = 6, STEPS = 6, TALK = 6;       // shown before "more": sessions, points, tools, calls, questions
const WIDE = matchMedia('(min-width:1121px)');
const EFFORT = { xhigh: 'very high' };
const KEEP = 12;                           // sessions read since the app was opened, in memory only

const chosen = { order: 'late', shown: PAGE };                 // of the list; Back brings it again
let one = {};                              // what is unfolded in the session on screen
let log = null, view = null, data = null;  // the list as read, as filtered, and the session on screen
let reads = 0, ways = {}, lastRead = '';
const kept = new Map();
let wide = WIDE.matches;
let listNight = null;                      // the night the list was last on

const param = name => new URLSearchParams(location.search).get(name);
const night = () => { const n = param('night'); return n && /^\d{4}-\d\d-\d\d$/.test(n) && !Number.isNaN(Date.parse(n)) ? n : null; };
const addressOf = id => 'sessions?session=' + encodeURIComponent(id);
const listAddress = () => 'sessions' + (listNight ? '?night=' + listNight : '');

const time = text => ist(text, { hour: '2-digit', minute: '2-digit' });
const day = text => ist(text, { weekday: 'short', day: 'numeric', month: 'short' });
const figure = (v, write = String) => v == null ? 'Not recorded' : write(v);
const STATE = { settled: 'settled', again: 'asked again' };
const badgeOf = s => s.result === 'you' && STATE[s.asks] ? el('span', 'bd', `${RESULT.you} · ${STATE[s.asks]}`) : badge(s.result);

const byWhom = s => [nameOf('kind', s.kind), s.work && s.work !== 'unknown' ? nameOf('work', s.work) : '',
  s.model && s.model !== 'unknown' ? nameOf('model', s.model) : ''].filter(Boolean).join(' · ');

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

function row(s) {
  const card = el('article', 'ses tap');
  card.style.setProperty('--c', s.result === 'none' ? '#C9C5D8' : paint(s.result));
  const link = keyed('open:' + s.id, el('a', 'open'));
  link.append(...named(s, view.titles));
  link.href = addressOf(s.id);
  const go = () => Shell.visit(link.getAttribute('href'), { state: { from: 'sessions' } });
  card.addEventListener('click', e => {
    if (e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;            // a new tab is the browser's
    e.preventDefault();
    go();
  });
  const title = el('h3'), when = el('p', 'when'), said = el('p', 'who'), size = el('p', 'size');
  title.append(link);
  when.append(el('strong', '', (chosen.order === 'late' ? '' : ist(s.start, { day: 'numeric', month: 'short' }) + ', ') + time(s.start)), el('span', '', s.result === 'running' ? 'running' : s.minutes == null ? '' : L.long(s.minutes)));
  if (s.result !== 'none') said.append(badgeOf(s));
  said.append(el('span', '', byWhom(s) + (s.paused ? ` · ${L.long(s.paused)} of it paused` : '')));
  size.append(level(s.peak, view.scale), el('strong', '', s.peak == null ? 'Not recorded' : L.tokens(s.peak)));
  const sum = el('p', 'sum');
  // the word stands over the column on a computer, beside the figure on a phone; both figures keep their place when one is missing
  sum.append(el('strong', '', s.tokens == null ? '' : L.tokens(s.tokens)), el('span', '', s.cost_usd == null ? '' : money(s.cost_usd)));
  if (s.tokens != null) sum.firstChild.append(el('span', 'w', ' tokens'));
  card.append(when, title, said);
  if (s.kind === 'phase' && s.text) card.append(el('p', 'note clamp', s.text));
  card.append(size, sum);
  return card;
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
  box.append(el('h2', '', 'How big they grew'), el('p', 'mut', `By highest context. Red is past the ${log.budget / 1000}K budget. Choose one to see only those.`), plot);
  return box;
}

function list() {
  const box = el('section', chosen.order === 'late' ? '' : 'dated');
  box.id = 'list';
  const head = el('div', 'ph');
  head.append(el('h2', '', count(view.sessions.length, 'session')), Parts.segmented({ late: 'Latest', peak: 'Highest context', tokens: 'Most tokens' },
    chosen.order, k => { chosen.order = k; chosen.shown = PAGE; render(); }, 'Order'));
  box.append(head);
  if (!view.sessions.length) box.append(el('p', 'none', 'No session matches. Clear a filter to see them.'));
  if (view.sessions.length) {
    const heads = el('div', 'sesh');
    heads.setAttribute('aria-hidden', 'true');           // each figure says it itself, by its word
    heads.append(el('span', 'size', 'Highest context'), el('span', 'sum'));
    heads.lastChild.append(el('strong', '', 'Tokens'), el('span', '', 'Dollars'));
    box.append(heads);
  }
  for (const group of L.days(view, chosen.order, chosen.shown)) {
    const part = el('div', 'day');
    if (group.day) {
      const h = el('p', 'dayhead');
      h.append(el('strong', '', day(group.day + 'T12:00:00+05:30')), el('span', 'mut', `${count(group.count, 'session')} · ${L.tokens(group.tokens)} tokens`));
      part.append(h);
    }
    part.append(...group.sessions.map(row));
    box.append(part);
  }
  const left = view.sessions.length - chosen.shown;
  if (left > 0) {
    box.append(keyed('more', button('all', `Show ${Math.min(PAGE, left)} more of ${left}`, () => { chosen.shown += PAGE; render(); })));
  }
  return box;
}

function drawList() {
  const n = night();
  view = L.view(log, filter, n, chosen.order);
  Shell.headline(view.headline, view.subLine);
  let instead = null;                        // what stands in place of a search that cannot be told yet
  if (filter.q.trim() && Shell.missing(log)) [view, instead] = Shell.unsure(view, log);
  Shell.behind(view.behind);
  ways = { earlier: view.earlier, later: view.later || (n && 'every') };       // after the newest night comes every night
  Shell.away(!!n);
  Shell.drawNight(n, { ...ways, label: 'Every night', today: n && 'Every night' });
  Shell.carry(n === log.tonight ? null : n);
  listNight = n;
  Shell.title(n ? `Sessions, night of ${Shell.dateOf(n)}` : 'Sessions');
  $('#one').hidden = true;
  if (view.all.length) filters.draw(view, n ? 'The whole night' : 'Every session'); else filters.hide();
  const grid = el('div', 'grid');
  if (instead) grid.append(instead);
  else if (view.all.length) grid.append(sizes(), list());
  else grid.append(el('p', 'none', 'Another night, or every night, is one tap away.'));
  $('#page').replaceChildren(grid);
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
  const b = keyed('fold:' + key, button('rest', one[key] ? 'Show fewer' : `Show all ${n}`, () => { one[key] = !one[key]; render(); }));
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
  const p = panel('did', null), head = el('p', 'r');
  if (data.result) head.append(badgeOf(data));
  head.append(el('span', '', byWhom(data)));
  p.append(head);
  if (data.title && L.cutName(data.title) !== data.title) {              // the headline has only its beginning
    const whole = el('p', 'whole');
    whole.append(...called(data.title, data.story));
    p.append(whole);
  }
  if (data.kind === 'subagent') {
    const up = keyed('up', button('rest', 'Open the session that started it', () => Shell.visit(addressOf(data.parent), { state: { from: 'sessions' } })));
    p.append(el('h2', '', 'It was asked to'), el('p', 'said', data.text || 'What it was asked is not recorded.'), up);
    return p;
  }
  if (data.kind === 'bench') {
    p.append(el('h2', '', 'A bench trial'), el('p', 'said', data.text || 'The run it belongs to is not recorded.'));
    return p;
  }
  if (data.kind === 'manual') {
    p.append(el('h2', '', 'It began with'), el('p', 'said', data.text || 'No words were recorded.'));
    return p;
  }
  if (data.needs_items.length) {
    const said = { open: 'Needs you', settled: 'It needed you · settled', again: 'It needed you · asked again' }[data.asks] || 'It needed you';
    p.append(el('h2', data.asks === 'open' ? 'open-ask' : '', said), ...points(data.needs_items, 'needs').filter(Boolean));
  }
  if (!data.done_items.length && data.last_answer) {
    const text = data.last_answer, whole = one.last || text.length < 500, more = keyed('fold:last', button('rest', whole ? 'Show less' : 'Read in full', () => { one.last = !one.last; render(); }));
    more.hidden = text.length < 500;
    p.append(el('h2', '', 'Its last answer'), el('p', 'mut', data.result === 'running' ? 'Its summary comes when it ends.' : 'No summary is linked to this session, so this is the best there is on what it did.'),
      el('p', 'last' + (whole ? '' : ' clamp7'), text), more);
    if (whole && data.last_answer_cut) p.append(el('p', 'mut', `${data.last_answer_cut.toLocaleString('en-GB')} more characters are in the log.`));
  } else p.append(el('h2', '', data.result === 'running' ? 'So far' : 'What it did'));
  if (data.done_items.length) p.append(...points(data.done_items, 'did').filter(Boolean));
  else if (!data.last_answer) p.append(el('p', 'mut', 'No summary was recorded for this session.'));
  const same = data.story && log ? log.sessions.filter(s => s.story === data.story).length : 0;
  if (same > 1) p.append(keyed('same', button('rest', `See all ${same} sessions of this task`, () => {
    filters.clear();
    filter.story = data.story;
    Object.assign(chosen, { order: 'late', shown: PAGE });
    listNight = null;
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
  const p = panel('grow', 'How it grew', el('p', 'mut', n === 1 ? 'One call to the model.' : `Each bar is ${each === 1 ? 'one call' : `${each} calls`} to the model, as high as the context was.`));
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
  const p = panel('tools', 'Its tools', el('p', 'mut', 'What each one brought in, over the whole session. Choose one to see its calls.'));
  const all = data.by_tool;
  for (const t of one.tools ? all : all.slice(0, ROWS)) {
    const on = one.tool === t.tool, b = keyed('tool:' + t.tool, button('tool' + (on ? ' on' : ''), null, () => { one.tool = on ? null : t.tool; render(); toSteps(); }));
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
  if (r.top < 0 || r.top > innerHeight * .7) $('#steps').scrollIntoView({ block: Shell.phone() ? 'start' : 'center' });
}

function stepsPanel() {
  const failed = data.failed, head = el('div', 'ph');
  const title = one.tool === L.FAILED ? 'The calls that failed' : one.tool ? `The biggest calls of ${one.tool}` : 'The biggest single calls';
  head.append(el('h2', '', title));
  if (one.tool || failed) head.append(Parts.segmented({ all: 'All tools', ...(one.tool && one.tool !== L.FAILED ? { [one.tool]: one.tool } : {}), ...(failed ? { [L.FAILED]: `${failed} failed` } : {}) },
    one.tool || 'all', k => { one.tool = k === 'all' ? null : k; render(); }, 'Calls'));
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
  const p = panel('asked', data.kind === 'manual' ? 'What you asked' : 'What it was told',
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
  if (v.noted.length) feet.append(keyed('noted', button('rest', one.noted ? 'Hide the notes of the system' : `With ${count(v.noted.length, 'note')} of the system`, () => { one.noted = !one.noted; render(); })));
  if (feet.children.length) p.append(feet);
  return p;
}

function helpersPanel() {
  const p = panel('help', 'Its helpers', el('p', 'mut', 'Sessions it started. Each has a context of its own.'));
  for (const h of data.helpers) {
    const a = keyed('help:' + h.id, el('a', 'tool'));
    a.href = addressOf(h.id);
    a.addEventListener('click', e => {
      if (e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;
      e.preventDefault();
      Shell.visit(a.getAttribute('href'), { state: { from: 'sessions' } });
    });
    a.append(el('strong', '', h.what || 'What it was asked is not recorded'), el('b', '', figure(h.peak, L.tokens)),
      el('span', '', [h.model ? nameOf('model', h.model) : '', L.tokens(h.tokens) + ' tokens', count(h.tools || 0, 'tool call')].filter(Boolean).join(' · ')));
    p.append(a);
  }
  return p;
}

function drawOne() {
  const v = L.one(data, Shell.phone() && !!data.title);          // there a title takes the lines; the panel "What filled" says the rest
  view = log ? L.view(log, filter, listNight, chosen.order) : null;
  const step = data.step && data.step[0].toUpperCase() + data.step.slice(1);
  Shell.headline(v.headline, [data.title && data.story, step || (data.story ? '' : nameFor(data)), data.model ? nameOf('model', data.model) + (data.version ? ' ' + data.version : '') + (data.effort ? ` at ${EFFORT[data.effort] || data.effort} effort` : '') : '',
    data.account ? `account ${data.account}` : '', `${day(data.start)}, ${time(data.start)}${data.result === 'running' ? ', still running' : data.end ? ' to ' + (L.dayOf(data.end) === L.dayOf(data.start) ? '' : day(data.end) + ', ') + time(data.end) : ''}`].filter(Boolean).join(' · '));
  Shell.behind(data.collected_at && Date.parse(data.now) - Date.parse(data.collected_at) > 3600000 ? data.collected_at : null);
  Shell.title(L.cutName(data.title || nameFor(data)));
  drawWays();
  const say = did(), all = { did: say };
  if (data.has_session) {
    all.figures = figures(v);
    if (v.bars.length) all.grow = growthPanel(v);
    if (v.filled.length) all.fill = filledPanel(v);
    if (data.by_tool.length) Object.assign(all, { tools: toolsPanel(), steps: stepsPanel() });
    if (data.questions.length) all.asked = askedPanel(v);
    if (data.helpers.length) all.help = helpersPanel();
  } else all.figures = panel('figures', 'Not recorded', el('p', 'mut', 'The log has no session for this phase, so its size, tools and questions are not known.'));
  // side by side where there is room, each column as long as it is; else one under the other in this order
  const box = el('div', WIDE.matches ? 'pair' : 'pile');
  if (WIDE.matches) {
    const [left, right] = (data.kind === 'manual' ? [['did', 'grow', 'asked', 'steps'], ['figures', 'fill', 'tools', 'help']]
      : data.helpers && data.helpers.length ? [['did', 'grow', 'steps', 'asked'], ['figures', 'fill', 'tools', 'help']]
        : [['did', 'grow', 'steps'], ['figures', 'fill', 'tools', 'asked']]).map(ids => {
      const col = el('div', 'pile');
      col.append(...ids.map(id => all[id]).filter(Boolean));
      return col;
    });
    box.append(left, right);
  } else {
    const order = data.kind === 'manual' ? ['did', 'figures', 'grow', 'fill', 'asked', 'tools', 'steps', 'help'] : ['did', 'figures', 'grow', 'fill', 'tools', 'steps', 'help', 'asked'];
    box.append(...order.map(id => all[id]).filter(Boolean));
  }
  $('#page').replaceChildren(box);
}

/* the way back, and the sessions beside this one in the list as it was filtered */
function drawWays() {
  const from = (history.state || {}).from;
  Shell.drawNight(null);
  $('#one').hidden = false;
  $('#leave').textContent = from === 'tonight' ? 'Back to the night' : from ? 'Back' : 'All sessions';
  $('#leave').onclick = () => from ? history.back() : Shell.visit(listAddress());
  for (const [button, k] of [['#before', -1], ['#after', 1]]) {
    const to = view && data ? L.beside(view, data.id, k) : null;
    $(button).disabled = !to;
    $(button).onclick = () => to && Shell.visit(addressOf(to), { instead: true });
  }
}

/* ---------- reading and drawing ---------- */

function render() {
  const held = document.activeElement && document.activeElement.dataset.k;
  tip(null);
  if (param('session')) { if (data) drawOne(); }
  else if (log) drawList();
  const again = held && document.querySelector(`[data-k="${CSS.escape(held)}"]`);
  if (again) again.focus({ preventScroll: true });
}

function changed() {
  chosen.shown = PAGE;
  render();
}

async function readList() {
  const got = await Shell.read(Shell.ask('sessions.json', log, log && log.collected_at));
  log = got.same ? { ...log, now: got.now, tonight: got.tonight } : got;
}

function leave() {
  reads++;
  data = view = null;
  lastRead = '';
  tip(null);
  $('#page').textContent = '';
}

function open(was) {
  leave();
  one = {};
  const id = param('session');
  $('#one').hidden = !id;
  if (id) {
    filters.hide();
    drawWays();
    Shell.away(true);
    Shell.carry(null);
    Shell.headline('Reading the session…');
  } else {
    if (was) Object.assign(chosen, was);
    if (log) render(); else { Shell.drawNight(night(), { label: 'Every night' }); Shell.waiting(); }
  }
  return load();
}

async function load() {
  const mine = ++reads, id = param('session');
  try {
    // the session first: the list is only needed for its arrows
    if (id && (!data || data.collected_at !== (log && log.collected_at))) {
      const got = await Shell.read('session.json?id=' + encodeURIComponent(id));
      if (mine !== reads) return;
      kept.delete(id);
      kept.set(id, got);
      if (kept.size > KEEP) kept.delete(kept.keys().next().value);
      data = got;
      render();
    }
    await readList();
    if (mine !== reads) return;
    Shell.unread(null);
    // drawn again only when something changed, so the page does not move while it is read
    const seen = [log.collected_at, log.tonight, id, log.brief].join();
    if (log.brief) Shell.later(load);
    if (view && seen === lastRead) return;
    lastRead = seen;
    render();
  } catch (error) {
    if (mine !== reads) return;
    if (log) log.lost = true;
    if (id && !data && kept.has(id)) data = kept.get(id);
    render();
    Shell.unread(error, id ? data && data.collected_at : log && log.collected_at);
    if (id ? !data : !log) {
      Shell.headline(id ? 'The session cannot be shown.' : 'The sessions cannot be shown.');
      if (!id) filters.hide();
    }
  }
}

function tick() {
  return load();
}

Shell.page('sessions', {
  open,
  close: leave,
  changed,
  tick,
  resize() { if (data && WIDE.matches !== wide) { wide = WIDE.matches; render(); } },
  night(way) {
    const to = way === 'today' ? 'every' : ways[way];
    if (!to) return;
    chosen.shown = PAGE;
    Shell.visit(to !== 'every' ? 'sessions?night=' + to : 'sessions');
  },
  kept: () => param('session') ? null : { ...chosen },
  key(e) {
    if (!param('session') || e.altKey || e.ctrlKey || e.metaKey || e.target.closest('input')) return;
    const b = { ArrowLeft: '#before', ArrowRight: '#after' }[e.key];
    if (b) { e.preventDefault(); $(b).click(); }
  },
});
})();
