/* The Trends page: is it getting better? Tokens per finished task, what was sent back, failed and handed over, week by week, and the
   last two weeks against the two before. One week has an address of its own (?week=…). It draws what trendlogic.js worked out
   from sessions.json, the list that the Sessions page has. Everything from the log is put on the page as text, never as HTML. */
(function () {
'use strict';
const L = TrendLogic, { tokens, date } = SessionLogic, { percent, axis } = CostLogic;
const { el, button, tip, ist, colour, nameOf, called, named, keyed, count } = Parts;
const { filters } = Shell, { filter } = filters;
const FEW = 8, MORE = 20;                  // of a list, shown before "more"
const NAMED = 7;                           // so many weeks have room for a figure over each bar

const chosen = { how: 'typical', tasks: FEW, back: FEW, failed: FEW, handed: FEW };       // Back brings it again
let log = null, view = null, picked = null;                    // picked: the week a finger chose, by its place
let reads = 0, ways = {}, lastRead = '', charts = [];

const param = name => new URLSearchParams(location.search).get(name);
const week = () => { const w = param('week'); return w && /^\d{4}-\d\d-\d\d$/.test(w) && !Number.isNaN(Date.parse(w)) ? w : null; };
const addressOf = w => 'trends' + (w ? '?week=' + w : '');
const short = d => ist(d + 'T12:00:00+05:30', { day: 'numeric', month: 'short' });
const million = n => n == null ? '' : n >= 1e7 ? Math.round(n / 1e6) + 'M' : tokens(n);         // over a bar: "28M", "8.4M"

const panel = (id, title, ...more) => {
  const p = el('section', 'p');
  p.id = id;
  p.append(el('h2', '', title), ...more.filter(Boolean));
  return p;
};

/* ---------- bars by week ----------
   Every chart has the same weeks in the same places. Pointing at a week in one of them reads it out under all. */

const weekName = w => w.going ? 'This week, so far' : `Week of ${date(w.key)}`;

/* `value(w)`: how high, null for no figure; `parts(w)`: what the bar is made of, [share, colour]; `figure(w)`: the text over it;
   `told(w)`: the line read out; `hint`: what stands there before; `top`: a scale shared with other charts */
function chart(p, { value, parts, figure, told, hint, label, top }) {
  const weeks = view.weeks, high = (top || Math.max(...weeks.map(w => value(w) || 0)) || 1);
  const plot = el('div', 'plot weeks'), bars = el('div', 'bars stack opens');
  bars.setAttribute('role', 'img');
  bars.setAttribute('aria-label', `${label}. ${weeks.map(told).join(' ')}`);
  const roomy = weeks.length <= NAMED;
  if (roomy) plot.classList.add('named');
  else {
    const lines = el('div', 'axis');
    for (const { at, text } of top ? [0, .25, .5, .75, 1].filter(x => x <= high).map(at => ({ at, text: Math.round(at * 100) + '%' })) : axis(high)) {
      const one = el('span', at ? '' : 'zero', text);
      one.style.bottom = at / high * 100 + '%';
      lines.append(one);
    }
    plot.append(lines);
  }
  for (const w of weeks) {
    const box = el('span', 'wk'), bar = el('i'), v = value(w);
    bar.style.height = v ? v / high * 100 + '%' : 0;
    if (roomy) {
      const said = el('b', v ? '' : 'nil', figure(w));
      said.style.bottom = bar.style.height;          // on the bar, taking no room from it
      box.append(said);
    }
    for (const [part, paint] of v ? parts(w) : []) {
      const u = el('u');
      u.style.height = part * 100 + '%';
      u.style.background = paint;
      bar.append(u);
    }
    box.append(bar);
    bars.append(box);
  }
  plot.append(bars);

  const under = el('p', weeks.length <= 7 ? 'each' : 'ends'), n = weeks.length;
  under.append(...(n <= 7 ? weeks : [weeks[0], weeks[n >> 1], weeks[n - 1]]).map(w => el('span', '', (w.going ? 'This week' : short(w.key)).replace(' ', '\n'))));
  const said = el('p', 'told'), foot = el('div', 'tell');
  said.setAttribute('aria-live', 'polite');
  const open = keyed('open:' + p.id, button('rest', 'See this week', () => Shell.visit(addressOf(weeks[picked].key))));
  const show = (i, mine) => {
    [...bars.children].forEach((b, k) => b.classList.toggle('on', k === i));
    bars.classList.toggle('picked', i != null);
    said.textContent = i == null ? hint : told(weeks[i]);
    if (mine != null) open.hidden = !mine || picked == null;
  };
  charts.push(show);
  const all = (i, mine) => charts.forEach(one => one(i, mine == null ? null : one === show && mine));
  const at = e => { const r = bars.getBoundingClientRect(); return Math.max(0, Math.min(n - 1, Math.floor((e.clientX - r.left) / r.width * n))); };
  const mouse = e => e.pointerType === 'mouse';
  bars.onpointermove = e => { if (mouse(e)) all(at(e)); };
  bars.onpointerleave = e => { if (mouse(e)) all(picked); };
  // as on Cost: a mouse has read the bar already, so its click opens the week; a finger's tap says what it is, with the way there
  bars.onclick = e => {
    const i = at(e);
    if (mouse(e)) { Shell.visit(addressOf(weeks[i].key)); return; }
    picked = picked === i ? null : i;
    all(picked, true);
  };
  Parts.slides(bars, at, i => { picked = i; all(i, true); });
  foot.append(said, ...(p.id === 'per' ? [Parts.slideHint()] : []), open);
  p.append(plot, under, foot);
  show(null, false);
  return p;
}

const HOW = { typical: 'Typical', average: 'Average' };
function perTask(v) {
  const p = el('section', 'p'), head = el('div', 'ph'), typical = chosen.how === 'typical';
  p.id = 'per';
  head.append(el('h2', '', 'Tokens per finished task'), Parts.segmented(HOW, chosen.how, k => { chosen.how = k; render(); }, 'Figure'));
  p.append(head);
  chart(p, {
    label: 'Tokens per finished task', value: w => w[chosen.how], figure: w => million(w[chosen.how]) || 'none',
    parts: w => typical ? [[1, colour('work', 'build')]] : w.parts.map(x => [x.tokens / w.average, colour('work', x.key)]),
    hint: typical ? 'Typical: half of a week’s tasks took more, half less. A task counts in the week it finished, with all its sessions.'
      : 'Average: all tokens of a week’s finished tasks, by number of tasks. A few large ones lift it.',
    told: w => `${weekName(w)}: ${w.tasks.length ? count(w.tasks.length, 'finished task') : 'no finished task'}`
      + (w[chosen.how] == null ? '.' : typical ? `, a typical one with ${tokens(w.typical)}.`
        : `, ${tokens(w.average)} each. ${w.parts.map(x => `${nameOf('work', x.key)} ${tokens(x.tokens)}`).join(', ')}.`)
      + (w.unmeasured ? ` For ${w.unmeasured} of them the tokens are not all known.` : ''),
  });
  if (!typical) {
    const key = el('p', 'key');
    for (const k of ['build', 'review', 'care', 'unknown', 'outside'].filter(k => v.weeks.some(w => w.parts.some(x => x.key === k)))) {
      const one = el('span'), mark = el('i');
      mark.style.background = colour('work', k);
      one.append(mark, nameOf('work', k));
      key.append(one);
    }
    p.querySelector('.tell').before(key);
  }
  const m = v.missing;
  p.append(el('p', 'mut', (m.n ? `${m.n} of ${count(m.of, 'session')} ${m.n === 1 ? 'is' : 'are'} in no task’s figure: no task or no tokens on record. ` : '') + 'Bench trials and most chats belong to no task.'));
  return p;
}

/* ---------- the last two weeks against the two before ---------- */

const MEASURE = { tokens: 'Tokens, typical finished task', each: 'Sessions per finished task, average', finished: 'Tasks finished', back: 'Reviews that sent work back', failed: 'Sessions that failed', handed: 'Sessions handed over' };
const CHANGE = { less: 'Fewer', more: 'More', same: 'No clear change', few: 'Too few to tell', none: '' };
const reads2 = (c, side) => c[side] == null ? '–' : c.key === 'tokens' ? tokens(c[side]) : c.key === 'each' ? c[side].toFixed(1) : c.key === 'finished' ? String(c[side]) : percent(c[side]);

function against(v) {
  const p = panel('against', 'The last two weeks against the two before'), table = el('table'), head = el('tr'), short3 = s => s.replace(/([A-Z][a-z]{2})[a-z]+/g, '$1');
  // on a phone each line is a card (page.css); the roles keep it a table for a screen reader
  const as = (e, role) => { e.setAttribute('role', role); return e; };
  as(table, 'table');
  as(head, 'row');
  head.append(as(el('td'), 'cell'));
  for (const s of v.spans) { const th = as(el('th', '', short3(s)), 'columnheader'); th.scope = 'col'; head.append(th); }
  table.append(head);
  for (const c of v.compare) {
    const row = as(el('tr'), 'row'), name = as(el('th', '', MEASURE[c.key]), 'rowheader'), moved = c.change === 'less' || c.change === 'more';
    const alike = v.fair && moved && v.fair[c.key], sure = moved && (!alike || alike.change === c.change) && !(c.key === 'tokens' && v.doubt);     // moved by another mix of work: said, not stressed
    name.scope = 'row';
    const word = c.key === 'tokens' && moved ? `${L.howFar(c.by)} ${c.change}` : c.key === 'finished' ? 'This week is not over' : c.key === 'handed' && moved ? `${CHANGE[c.change]}, no fault by itself` : CHANGE[c.change];
    if (word) name.append(el('small', sure ? 'sure' : '', word));
    row.append(name);
    ['before', 'now'].forEach((side, i) => {
      const cell = as(el('td', side, reads2(c, side)), 'cell');
      if (c.counts) cell.append(el('small', '', `${c.counts[i].n} of ${c.counts[i].of}`));
      row.append(cell);
    });
    table.append(row);
    if (!alike) continue;
    const rest = as(el('tr', 'rest1'), 'row'), what = as(el('th', '', `Without ${v.fair.said}`), 'rowheader');
    what.scope = 'row';
    what.append(el('small', '', alike.change === c.change ? `Still ${alike.change === 'less' ? 'fewer' : 'more'}` : CHANGE[alike.change]));
    rest.append(what, ...['before', 'now'].map(side => as(el('td', side, reads2({ ...alike, key: c.key }, side)), 'cell')));
    table.append(rest);
  }
  p.append(el('p', 'mut spans', `Before: ${short3(v.spans[0])}. Now: ${short3(v.spans[1])}.`), table, el('p', 'mut foot', 'A change is named only when chance would make it less than once in twenty times.'));
  return p;
}

/* ---------- sent back, failed, handed over ---------- */

const RATE = {
  back: ['Sent back', 'Reviews that refused the work. A fault the review itself had fixed is not on record here.', 'review', 'with a verdict'],
  failed: ['Failed', 'Sessions that broke off or were blocked.', 'session', ''],
  handed: ['Handed over', 'The work went on in a next session, mostly to keep the context small. No failure.', 'session', ''],
};
function rates(v) {
  // with one or two weeks to show, a line says more than a chart
  const all = Object.keys(RATE), few = all.filter(k => v.weeks.filter(w => w[k].n).length <= 2), box = el('div', 'fewer');
  for (const key of few) {
    const [title, what, word, more] = RATE[key], hit = v.weeks.filter(w => w[key].n), of = v.weeks.reduce((a, w) => a + w[key].of, 0), n = hit.reduce((a, w) => a + w[key].n, 0);
    const p = panel(key, title, el('p', 'much', of ? `${n || 'None'} of ${count(of, word)}${more ? ' ' + more : ''}` : `No ${word}${more ? ' ' + more : ''}`));
    p.classList.add('rate');
    if (hit.length) p.append(el('p', '', hit.map(w => w.going ? 'this week' : `in the week of ${date(w.key)}`).join(' and ').replace(/^./, c => c.toUpperCase()) + '.'));
    p.append(el('p', 'mut', what));
    box.append(p);
  }
  return [...(few.length ? [box] : []), ...charts3(v, all.filter(k => !few.includes(k)))];
}
function charts3(v, keys) {
  const top = Math.max(.1, ...v.weeks.flatMap(w => Object.keys(RATE).map(k => w[k].share || 0)));      // one scale, so the three can be compared
  return keys.map(key => {
    const [title, what, word, more] = RATE[key], p = panel(key, title);
    p.classList.add('rate', ...(keys.length === 1 ? ['alone'] : []));
    return chart(p, {
      label: `${title}, by week`, top, value: w => w[key].share, figure: w => w[key].of ? percent(w[key].share).replace('under ', '<') : '–',
      parts: () => [[1, colour('result', key)]], hint: what,
      told: w => `${weekName(w)}: ` + (w[key].of ? `${w[key].n || 'none'} of ${count(w[key].of, word)}${more ? ' ' + more : ''}.${key === 'handed' && w.opus ? ` ${w.opus} of them to Opus.` : ''}` : `no ${word}${more ? ' ' + more : ''}.`),
    });
  });
}

/* ---------- like for like ---------- */

function kinds(v) {
  const p = panel('alike', 'The same kind of task', el('p', 'mut', 'Another mix of work changes the figure above by itself; one kind of task does not. Choose one to see only that.'));
  const top = Math.max(...v.kinds.flatMap(k => k.weeks.map(x => x || 0)));
  const head = el('div', 'like head');
  head.setAttribute('aria-hidden', 'true');
  head.append(el('span', '', ''), el('span', '', `Typical, by week since ${date(v.weeks[0].key)}`), el('span', '', 'Before'), el('span', '', 'Last two weeks'), el('span'));
  p.append(head);
  for (const k of v.kinds) {
    const on = filter.q.trim().toUpperCase() === k.key + '-', row = keyed('kind:' + k.key, button('like', null, () => { filter.q = on ? '' : k.key + '-'; changed(); if (Shell.phone()) scrollTo(0, 0); }));       // the answer is at the top
    row.setAttribute('aria-pressed', on);
    const name = el('strong', '', k.key), mini = el('span', 'mini');
    name.append(el('small', '', count(k.n, 'task')));
    mini.setAttribute('aria-hidden', 'true');
    k.weeks.forEach((x, i) => {
      const bar = el('i', x == null ? 'nil' : '');
      if (x != null) bar.style.height = Math.max(4, x / top * 100) + '%';
      const box = el('span');
      if (x != null && k.weeks.length <= NAMED) { const said = el('b', '', million(x)); said.style.bottom = bar.style.height; box.append(said); }       // a phone has no pointer to ask with
      box.append(bar);
      box.onpointermove = e => { if (e.pointerType === 'mouse') tip(weekName(v.weeks[i]), x == null ? `No ${k.key} task finished` : `${count(k.each[i], 'task')}, a typical one with ${tokens(x)}`, e.clientX, e.clientY); };
      box.onpointerleave = () => tip(null);
      mini.append(box);
    });
    const side = (value, n, cls) => { const s = el('span', 'fig ' + cls, value == null ? '–' : tokens(value)); s.append(el('small', '', n ? count(n, 'task') : 'none')); return s; };
    const sure = k.change === 'less' || k.change === 'more';
    const from = el('span', 'from2');
    from.setAttribute('aria-hidden', 'true');
    from.append(el('span', '', short(v.weeks[0].key)), ' ', el('span', '', v.weeks.at(-1).going ? 'This week' : short(v.weeks.at(-1).key)));
    row.append(name, mini, from, side(k.before, k.counts[0], 'was'), side(k.now, k.counts[1], 'is'), el('span', 'word' + (sure ? ' sure' : ''), sure ? `${percent(Math.abs(k.by))} ${k.change}` : CHANGE[k.change]));
    p.append(row);
  }
  if (v.otherKinds) p.append(el('p', 'mut foot', `${count(v.otherKinds, 'more finished task')} of kinds with fewer than ${L.LEAST}.`));
  return p;
}

/* ---------- one week ---------- */

function link(e, href) {
  e.href = href;
  e.addEventListener('click', ev => {
    if (ev.button || ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.altKey) return;          // a new tab is the browser's
    ev.preventDefault();
    Shell.visit(href, { state: { from: 'trends' } });
  });
  return e;
}
/* the first few of a list, and the way to the rest */
function some(p, list, key, draw) {
  const rows = el('div', 'rows'), left = list.length - chosen[key];
  rows.append(...list.slice(0, chosen[key]).map(draw));
  p.append(rows);
  if (left > 0) p.append(keyed('more:' + key, button('all', left <= MORE ? `Show the other ${left}` : `Show ${MORE} more of ${left}`, () => { chosen[key] += MORE; render(); })));
  return p;
}

function finished(w) {
  const p = panel('ended', 'The tasks that finished', w.tasks.length ? el('p', 'mut', 'Largest first, with all their sessions, also those of weeks before.') : el('p', 'mut', 'None.'));
  const top = w.tasks.length ? w.tasks[0].tokens : 0;
  some(p, w.tasks, 'tasks', t => {
    const e = keyed('task:' + t.story, link(el('a', 'part'), 'cost?task=' + encodeURIComponent(t.story))), name = el('span', 'name'), meter = el('span', 'meter');
    name.append(...called(view.titles[t.story], t.story), el('small', '', [count(t.sessions, 'session'), ...t.works.map(x => `${nameOf('work', x.key)}${t.works.length > 1 ? ' ' + tokens(x.tokens) : ''}`)].join(' · ')));
    for (const x of t.works) { const i = el('i'); i.style.width = x.tokens / top * 100 + '%'; i.style.background = colour('work', x.key); meter.append(i); }
    e.append(name, el('b', '', t.tokens == null ? 'Not recorded' : tokens(t.tokens)), meter);
    return e;
  });
  if (w.unmeasured) p.append(el('p', 'mut foot', `${count(w.unmeasured, 'task')} not in the typical figure: a session has no tokens on record, or worked on several tasks at once.`));
  if (w.upkeep) p.append(el('p', 'mut foot', `${count(w.upkeep, 'task')} of upkeep alone (watches, triage) ${w.upkeep === 1 ? 'is' : 'are'} not counted here.`));
  return p;
}

function figures(w) {
  const p = panel('sums', w.going ? 'This week, so far' : 'The week'), dl = el('dl');
  const say = (value, what) => { const d = el('div'); d.append(el('dd', '', value), el('dt', '', what)); dl.append(d); };
  if (w.typical != null) { say(tokens(w.typical), 'a typical finished task'); say(tokens(w.average), 'the average'); }
  if (w.each != null) say(w.each.toFixed(1), 'sessions per finished task');
  say(String(w.sessions), 'sessions began');
  for (const [key, what] of [['back', 'reviews sent work back'], ['failed', 'sessions failed'], ['handed', 'sessions handed over']]) {
    if (w[key].of) say(w[key].n ? `${w[key].n} of ${w[key].of}` : 'None', w[key].n ? what : `of ${w[key].of} ${what}`);
  }
  p.append(dl);
  return p;
}

function list(w, key) {
  const p = panel('l-' + key, RATE[key][0], el('p', 'mut', `${count(w.lists[key].length, 'session')}, newest first.`));
  return some(p, w.lists[key], key, s => {
    const e = keyed('open:' + s.id, link(el('a', 'tool'), 'sessions?session=' + encodeURIComponent(s.id)));
    const name = el('strong');
    name.append(...named(s, view.titles));
    e.append(name, el('b', '', s.tokens == null ? '' : tokens(s.tokens)), el('span', '', `${ist(s.start, { weekday: 'short', day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' })}${s.to_opus ? ' · to Opus' : ''}`));
    return e;
  });
}

function oneWeek(w) {
  const side = el('div', 'side2');
  side.append(figures(w), ...['failed', 'back', 'handed'].filter(k => w.lists[k].length).map(k => list(w, k)));
  return [finished(w), side];
}

/* ---------- reading and drawing ---------- */

function draw() {
  const w = week();
  charts = [];
  view = L.view(log, filter, w);
  Shell.headline(view.headline, view.subLine);
  Shell.behind(view.behind);
  ways = { earlier: view.earlier, later: view.later || (w && 'every') };        // after the newest week comes every week
  Shell.away(!!w);
  Shell.drawNight(w && view.week.key, { ...ways, label: 'Every week', today: w && 'Every week', unit: 'week' });
  Shell.title(['Trends', w && 'week of ' + Shell.dateOf(view.week.key)].filter(Boolean).join(', '));
  if (log.sessions.some(s => s.kind === 'phase')) filters.draw(view, ''); else filters.hide();
  const grid = el('div', 'grid');
  if (!view.sessions.length && !(w && view.week.tasks.length)) grid.append(el('p', 'none', view.filtered ? 'Clear a filter to see how it went.' : w ? 'Another week, or every week, is one tap away.' : 'It fills with the first session of the autopilot.'));
  else if (w) grid.append(...oneWeek(view.week));
  else {
    grid.append(perTask(view), against(view), ...(view.kinds.length ? [kinds(view)] : []), ...rates(view));        // the headline's proof first
    if (view.older) grid.append(el('p', 'mut older', `The last ${view.weeks.length} weeks. The ${count(view.older, 'week')} before are reached with the arrow beside “Every week”.`));
  }
  document.querySelector('#page').replaceChildren(grid);
}

function render() {
  const held = document.activeElement && document.activeElement.dataset.k;
  tip(null);
  if (log) draw();
  const again = held && document.querySelector(`[data-k="${CSS.escape(held)}"]`);
  if (again) again.focus({ preventScroll: true });
}

const fresh = () => Object.assign(chosen, { tasks: FEW, back: FEW, failed: FEW, handed: FEW });
function changed() {
  fresh();
  picked = null;
  render();
}

function leave() {
  reads++;
  view = picked = null;
  charts = [];
  tip(null);
}

function open(was) {
  leave();
  // Cost, opened on a task from here, chose that task for every page: Back takes it off again
  if (was) { const { story, ...rest } = was; Object.assign(chosen, rest); filter.story = story; } else fresh();
  if (log) render();
  else {
    document.querySelector('#page').textContent = '';
    Shell.drawNight(week(), { label: 'Every week', unit: 'week' });
    Shell.waiting();
  }
  return load();
}

async function load() {
  const mine = ++reads;
  try {
    const got = await Shell.read(Shell.ask('sessions.json', log, log && log.collected_at));
    if (mine !== reads) return;
    log = got.same ? Object.assign(log, { now: got.now }) : got;
    Shell.unread(null);
    // drawn again only when something changed, so the page does not move while it is read
    const seen = [log.collected_at, SessionLogic.dayOf(log.now), log.brief].join();
    if (log.brief) Shell.later(load);
    if (view && seen === lastRead) { Shell.behind(L.view(log, filter, week()).behind); return; }
    lastRead = seen;
    render();
  } catch (error) {
    if (mine !== reads) return;
    render();
    Shell.unread(error, log && log.collected_at);
    if (!log) { Shell.headline('The trends cannot be shown.'); filters.hide(); }
  }
}

Shell.page('trends', {
  open,
  close: leave,
  changed,
  tick: load,
  night(way) {
    const to = way === 'today' ? 'every' : ways[way];
    if (to) Shell.visit(addressOf(to === 'every' ? null : to));
  },
  kept: () => ({ ...chosen, story: filter.story }),
});
})();
