/* The Health page: is the machine all right? How far memory, processes and disk are from their limits, what happened to the machine, the
   pauses for the usage limit, and how every push ended. One day has an address of its own (?day=…). It draws what healthlogic.js
   worked out from health.json. Everything from the logs is put on the page as text, never as HTML. */
(function () {
'use strict';
const L = HealthLogic;
const { $, el, button, keyed, tip } = Parts;
const { amount, dur, num, some } = L;
const FEW = 6, EVENTS = 4, MORE = 20;                  // of a list, shown before "more"
const MEASURE = { memory: 'Memory', tasks: 'Processes' }, SPAN = { hours: '24 hours', days: 'Every day' };
const WHAT = { memory: 'What the running processes hold. The file cache is not in it.', tasks: 'Processes and their threads, counted together.' };
const MARK = { restart: '↻', killed: '✕', limit: '✕', memory: '!', over: '!', stopped: '✕', full: '!' };
const KEY = { memory: { '↻': 'Restarted', '!': 'Over that day’s warning line', '✕': 'Out of memory' }, tasks: { '↻': 'Restarted', '!': 'Close to the limit', '✕': 'At the limit, or a command stopped' } };

const fresh = { measure: 'memory', span: 'days', events: EVENTS, pushes: FEW, pauses: 5 };
const chosen = { ...fresh };               // Back brings it again
let log = null, view = null, reads = 0, picked = {};           // picked: the bar a finger chose, by chart

const param = () => { const d = new URLSearchParams(location.search).get('day'); return d && /^\d{4}-\d\d-\d\d$/.test(d) && !Number.isNaN(Date.parse(d)) ? d : null; };
const addressOf = day => 'health' + (day ? '?day=' + day : '');

const panel = (id, title, ...more) => {
  const p = el('section', 'p');
  p.id = id;
  p.append(...[title && el('h2', '', title), ...more].filter(Boolean));
  return p;
};
const nil = text => el('p', 'mut', text);

/* ---------- what holds the autopilot ---------- */

function holds(v) {
  const p = panel('held', 'Needs you'), list = el('div', 'heldlist');
  for (const e of v.holds) {
    const one = el('div');
    one.append(el('strong', '', `${e.title}, ${e.when}`), e.text ? el('span', '', e.text) : '');
    list.append(one);
  }
  const way = el('p', 'way', 'Until you mark this as seen, no phase starts and nothing is pushed. Say “mark the box events as seen” in any session, or run ');
  way.append(el('code', '', 'autopilot.sh seen'), '.');
  p.append(list, way);
  return p;
}

/* ---------- how far from the edge ---------- */

const at = share => Math.min(100, share * 100) + '%';
function edge(v) {
  const p = panel('edge', 'How far from the limits');
  for (const e of v.edges) {
    const row = el('div', 'limit' + (e.over ? ' over' : '')), head = el('div', 'lh'), track = el('div', 'track');
    head.append(el('h3', '', e.name));
    if (e.used == null) { row.append(head, nil('Not recorded: its log cannot be read or holds no reading.')); p.append(row); continue; }
    const big = el('p', 'lbig');
    big.append(el('strong', '', e.big), ' ' + e.of);
    head.append(big);
    if (e.all) { const all = el('i', 'all1'); all.style.width = at(e.all.share); track.append(all); }
    const fill = el('i', 'fill1');
    fill.style.width = at(e.share);
    track.append(fill);
    if (e.high) { const m = el('i', 'high1'); m.style.left = at(e.high.share); track.append(m); }
    if (e.line) { const m = el('i', 'line1'); m.style.left = at(e.line.share); track.append(m); }
    track.setAttribute('aria-hidden', 'true');
    const said = el('p', 'lsaid'), note = (cls, text) => { const s = el('span', cls, text); s.prepend(el('i')); said.append(s); };
    if (e.high) note('khigh', e.high.said);
    if (e.line) note('kline', e.key === 'memory' ? `Warning at ${num(e.line.v)}` : `At ${num(e.line.v)} the guard steps in`);
    if (e.all) note('kall', `With file cache ${num(e.all.v)}, which gives way`);
    if (e.key === 'tasks') said.append(el('span', '', 'Threads count too'));
    if (e.old) said.append(el('span', '', e.old));
    row.append(head, track);
    if (said.children.length) row.append(said);
    p.append(row);
  }
  return p;
}

function since(v) {
  const p = panel('since', 'Without a restart'), r = v.restart;
  if (v.unread.includes('events')) { p.append(nil('Not known: the log of events cannot be read.')); return p; }
  if (r) p.append(el('p', 'big', r.days ? some(r.days, 'day') : some(r.hours, 'hour')), el('p', 'mut', `Since ${r.when}`));
  else p.append(el('p', 'much', 'None on record'));
  const from = log.events_from && L.short(SessionLogic.dayOf(log.events_from)), dl = el('dl');
  const after = day => day && day > SessionLogic.dayOf(log.events_from) ? ` (since ${L.short(day).slice(4)})` : '', later = after(v.watched);       // the log of processes began after the log of events
  for (const [kinds, what] of [[['killed'], 'ran out of memory'], [['memory'], 'went over the memory line, warning given'], [['over'], 'went over the memory line, no warning given' + after(v.read)], [['limit'], 'reached the process limit' + later], [['full', 'stopped'], 'came close to it' + later], [['restart'], 'restarted']]) {
    const n = kinds.reduce((a, k) => a + v.counts[k], 0), d = el('div');
    d.append(el('dt', '', what), el('dd', '', n ? L.times(n) : /limit|over/.test(kinds) && v.unread.includes('guard') || kinds.includes('over') && !(v.read && log.memory && log.memory.warn) ? 'not known' : 'never'));
    dl.append(d);
  }
  p.append(el('p', 'foot', `Since ${from}, when the log begins, it`), dl);
  return p;
}

/* ---------- bars ----------
   `list`: [{ name, v }], null for no reading; `line`: a limit to draw; `told(x)`: the line read out; `open(x)`: where a bar leads */
const HIGH = 10;                                       // of a hundred of the chart's height: what a mark takes on a phone
/* how high each mark stands: on its bar, or over the mark of a day beside it, for on a phone a mark is wider than a bar */
function marksAt(list, top) {
  const put = [], step = Math.min(600, innerWidth - 116) / list.length;                 // from one bar to the next, at the least
  list.forEach((x, i) => {
    if (!x.marks || !x.marks.length) return;
    let at = (x.v || 0) / top * 100;
    const near = put.filter(m => (i - m.i) * step < 15).sort((a, b) => a.at - b.at);
    for (const mark of new Set(x.marks.map(m => MARK[m]))) {
      for (const m of near) if (Math.abs(m.at - at) < HIGH) at = m.at + HIGH;
      put.push({ i, at, mark });
      at += HIGH;
    }
  });
  return put;
}

function bars(p, { id, list, line, axis, told, hint, label, open, under, tall = 0 }) {
  const highest = Math.max(tall, line ? line.v : 0, ...list.map(x => x.v || 0)) * 1.06 || 1, over = Math.max(0, ...marksAt(list, highest).map(m => m.at)) + HIGH;
  const top = highest * Math.max(1, over / 110), stand = marksAt(list, top), plot = el('div', 'plot hb'), box = el('div', 'bars' + (open ? ' opens' : '')), lines = el('div', 'axis');
  for (const { at: a, text } of axis(top)) { const s = el('span', a ? '' : 'zero', text); s.style.bottom = a / top * 100 + '%'; lines.append(s); }
  box.setAttribute('role', 'img');
  box.setAttribute('aria-label', label);
  if (list.length > 60) box.classList.add('thin');
  for (const [i, x] of list.entries()) {
    const one = el('span', 'hbar'), bar = el('i');
    bar.style.height = x.v ? Math.max(.6, x.v / top * 100) + '%' : 0;
    if (x.v == null) one.classList.add('nil');
    for (const { at, mark } of stand.filter(m => m.i === i)) { const m = el('b', '', mark); m.style.bottom = at + '%'; one.append(m); }
    one.append(bar);
    box.append(one);
  }
  plot.append(lines, box);
  if (line) { const b = el('div', 'budget'); b.style.bottom = line.v / top * 100 + '%'; if (!line.told) b.append(el('b', '', line.name)); plot.append(b); }
  const ends = el('p', 'ends hb'), said = el('p', 'told'), foot = el('div', 'tell'), n = list.length;
  ends.append(...under.map(t => el('span', '', t)));
  said.setAttribute('aria-live', 'polite');
  const go = open && keyed('open:' + id, button('rest', 'See this day', () => open(list[picked[id]])));
  const show = i => {
    [...box.children].forEach((b, k) => b.classList.toggle('on', k === i));
    box.classList.toggle('picked', i != null);
    said.textContent = i == null ? hint : told(list[i]);
    if (go) go.hidden = i == null || picked[id] !== i;
  };
  const place = e => { const r = box.getBoundingClientRect(); return Math.max(0, Math.min(n - 1, Math.floor((e.clientX - r.left) / r.width * n))); };
  const mouse = e => e.pointerType === 'mouse', kept = () => picked[id] == null || picked[id] >= n ? null : picked[id];
  box.onpointermove = e => { if (mouse(e)) show(place(e)); };
  box.onpointerleave = e => { if (mouse(e)) show(kept()); };
  // as on Cost: a mouse has read the bar already, so its click opens the day; a finger's tap says what it is, with the way there
  box.onclick = e => {
    const i = place(e);
    if (mouse(e) && open) { open(list[i]); return; }
    picked[id] = picked[id] === i ? null : i;
    show(kept());
  };
  Parts.slides(box, place, i => { picked[id] = i; show(i); });
  foot.append(said, ...(id === 'peaks' ? [Parts.slideHint()] : []), ...(go ? [go] : []));
  p.append(plot, ends, foot);
  show(kept());
  return p;
}

/* the warning line was moved more than once: a day's own chart has the one its event tells of, and a chart of many days says that it is today's */
const lineOf = (key, warned, many) => { const now = log[key]; if (key === 'memory' && warned) return { v: warned, name: `Warning at ${num(warned)} MB` }; return key === 'memory' ? now && now.warn && { v: now.warn, name: many ? `Warning today: ${num(now.warn)} MB` : `Warning at ${num(now.warn)} MB` } : now && { v: now.act, name: `The guard steps in at ${num(now.act)}` }; };
const steps = top => CostLogic.axis(top).map(({ at: a }) => ({ at: a, text: num(a) }));
const largest = (key, by) => by && by.length ? ` Largest then: ${L.and(by.map(b => `${b.name.replace(/^(A|The) /, w => w.toLowerCase())} (${num(b.n)}${key === 'memory' ? ' MB' : ''})`))}.` : '';

/* the days a phone can show, the newest; and a line that says so */
const DAYS = 45;
const fits = list => Shell.phone() ? list.slice(-DAYS) : list;
const cut = list => list.length > fits(list).length ? nil(`The last ${DAYS} of ${list.length} days. A wider screen shows them all.`) : '';

function peaks(v) {
  const p = panel('peaks'), key = chosen.measure, span = chosen.span, head = el('div', 'ph'), both = el('div', 'segs2');
  const pick = (name, value) => { chosen[name] = value; picked = {}; render(); };
  both.append(Parts.segmented(MEASURE, key, k => pick('measure', k), 'Measure'), Parts.segmented(SPAN, span, k => pick('span', k), 'Time'));
  head.append(el('h2', '', span === 'days' ? `${MEASURE[key]}, the highest of each day` : `${MEASURE[key]}, the last 24 hours`), both);
  p.append(head);
  const every = v.series[key][span], list = span === 'days' ? fits(every) : every, known = list.filter(x => x.v != null);
  if (!known.length) { p.append(nil('No reading of it is on record.')); return p; }
  const high = known.reduce((a, x) => x.v > a.v ? x : a);
  const most = x => `${largest(key, x.by)}${x.also ? ` ${x.also}` : ''}`;
  const said = x => x.v == null ? `${x.name}: no reading on record.${x.also ? ` ${x.also}` : ''}` : span === 'days' ? `${x.name}: ${amount(key, x.v)} at ${L.clock(x.at)}${x.over}.${most(x)}` : `${x.name}: ${amount(key, x.v)} at most.`;
  const hint = span === 'days' ? `Highest: ${amount(key, high.v)} ${high.on} at ${L.clock(high.at)}${high.over}.${most(high)}` : `Highest: ${amount(key, high.v)}, between ${high.name.replace(' to ', ' and ')}.`;
  const marks = span === 'days' ? [...new Set(list.flatMap(x => x.marks.map(m => MARK[m])))] : [];
  const line = lineOf(key, null, span === 'days'), k = el('p', 'marks');
  if (line) { const one = el('span', 'mline', line.name); one.prepend(el('i')); k.append(one); }          // here and not on the line, where a day's mark can stand
  if (marks.length) k.append(...Object.keys(KEY[key]).filter(m => marks.includes(m)).map(m => { const one = el('span', '', KEY[key][m]); one.prepend(el('b', '', m)); return one; }));
  if (k.children.length) p.append(k);
  if (span === 'days') p.append(cut(every));
  return bars(p, { id: 'peaks', list, line: line && { ...line, told: true }, axis: steps, told: said, hint, tall: key === 'tasks' ? log.tasks && log.tasks.act : 0,
    label: `${p.querySelector('h2').textContent}. ${hint}`, open: span === 'days' ? x => Shell.visit(addressOf(x.day)) : null,
    under: span === 'days' ? ends(list) : [0, 48, 95].map(i => L.when(list[i].from, v.now)) });
}
const ends = list => list.length < 3 ? list.map(x => x.name) : [list[0].name, list[list.length >> 1].name, 'Today'];

/* one day: both measures under each other, on the same quarters of an hour */
function dayPeaks(v, key) {
  const p = panel('day-' + key, MEASURE[key], nil(WHAT[key])), list = v.series[key].hours, top = v.one[key];
  p.classList.add('daypeak');
  if (!list.some(x => x.v != null)) {
    p.append(el('p', 'much', top ? `Highest: ${amount(key, top.peak)} at ${L.clock(top.at)}` : 'Not recorded'));
    if (top) p.append(nil('The readings of the day are gone; its highest was kept.'));
    return p;
  }
  return bars(p, { id: 'day-' + key, list, line: lineOf(key, v.warned), axis: steps, told: x => x.v == null ? `${x.name}: no reading.` : `${x.name}: ${amount(key, x.v)} at most.`,
    hint: `Highest: ${amount(key, top.peak)} at ${L.clock(top.at)}${key === 'memory' ? v.over : ''}.${largest(key, top.by)}${v.gone[key] ? ' That reading itself is gone; the highest was kept.' : ''}`, label: `${MEASURE[key]} on this day. Highest: ${amount(key, top.peak)}`, tall: key === 'tasks' ? log.tasks && log.tasks.act : 0,
    under: ['00:00', '12:00', '24:00'] });
}

/* ---------- lists ---------- */

function some1(p, list, key, draw) {
  const left = list.length - chosen[key];
  p.append(...list.slice(0, chosen[key]).map(draw));
  if (left > 0) p.append(keyed('more:' + key, button('all', left <= MORE ? `Show the other ${left}` : `Show ${MORE} more of ${left}`, () => { chosen[key] += MORE; render(); })));
  return p;
}

function events(v) {
  const p = panel('events', v.day ? 'What happened' : 'What happened to the machine');
  if (v.unread.includes('events')) { p.append(nil('The log of events cannot be read.')); return p; }
  if (!v.events.length) { p.append(nil(v.day ? 'Nothing is on record for this day.' : 'Nothing is on record.')); return p; }
  return some1(p, v.events, 'events', e => {
    const row = el('div', 'ev' + (e.fault ? '' : ' calm')), name = el('strong', '', e.title);
    row.append(el('span', 'emark', MARK[e.kind] || '·'), el('span', 'ewhen', v.day ? (e.before ? 'before ' : '') + L.clock(e.at) : e.when), name, el('span', 'etext', e.text));
    row.firstChild.setAttribute('aria-hidden', 'true');
    if (!e.seen) row.append(el('span', 'bd you', 'Not seen yet'));
    return row;
  });
}

function pauses(v) {
  const p = panel('pauses', 'Waiting for the usage limit');
  if (v.unread.includes('runner')) { p.append(nil('The runner’s log cannot be read.')); return p; }
  if (!v.day && v.paused.length) {
    const all = v.paused.reduce((a, x) => a + x.v, 0), days = v.paused.filter(x => x.v).length;
    p.append(el('p', 'mut', all ? `${dur(all)} in all since ${v.paused[0].name}, on ${some(days, 'day')}.` : `None since ${v.paused[0].name}.`));
    const list = fits(v.paused);
    if (all) p.append(cut(v.paused));
    if (all) bars(p, { id: 'pauses', list, axis: top => CostLogic.axis(top / 60).map(({ at: a }) => ({ at: a * 60, text: a + 'h' })), told: x => `${x.name}: ${x.v ? dur(x.v) : 'none'}.`,
      hint: 'How long the usage limit held the autopilot each day.', label: `Time lost to the usage limit, by day. ${dur(all)} in all`, open: x => Shell.visit(addressOf(x.day)), under: ends(list) });
  }
  if (!v.pauses.length) { if (v.day) p.append(nil('None on this day.')); return p; }
  return some1(p, v.pauses, 'pauses', x => {
    const row = el('div', 'pz');
    row.append(el('strong', '', `${x.when} to ${x.going ? 'now' : x.until}`), el('b', '', dur(x.minutes)), el('span', '', [x.account && `Account ${x.account}`, x.going && `tries again at ${x.again}`].filter(Boolean).join(', ') || 'Account not recorded'));
    return row;
  });
}

function pushes(v) {
  const p = panel('pushes', v.day ? 'Pushes' : 'Pushes, and what became of the deploy'), d = v.deploys;
  Object.assign(p.querySelector('h2'), { tabIndex: -1 }).dataset.k = 'h:pushes';       // Tonight leads here, and a new reading keeps the place
  if (v.unread.includes('runner')) { p.append(nil('The runner’s log cannot be read.')); return p; }
  if (!v.day) {
    if (v.waiting) p.append(el('p', 'waits1', L.waits(v.waiting, v.now)), keyed('way:rules', button('rest', 'When the app may go out', () => Shell.visit('rules'))));
    p.append(el('p', 'mut', v.unread.includes('deploys') ? 'What sessions wrote on the deploys cannot be read now.'
      : d.of ? `The deploy itself is not in the machine’s logs. For ${d.known} of ${some(d.of, 'push', 'pushes')} a session wrote down how it went${d.known ? `: ${d.up === d.known ? (d.up === 1 ? 'it came up' : 'all came up') : `${d.up} came up, ${d.known - d.up} had not when it was read`}` : ''}.` : 'No push has gone out yet.'));
  }
  if (v.unread.includes('sent')) p.append(nil('Pushes that a session sent by itself cannot be read now.'));
  if (!v.pushes.length) { if (v.day) p.append(nil('None on this day.')); return p; }
  return some1(p, v.pushes, 'pushes', x => {
    const row = el('div', 'pu'), [tone, mark] = x.mark, dep = x.deploy;
    row.append(el('span', 'bd ' + tone, mark), el('strong', '', x.name), el('span', 'ewhen', v.day ? L.clock(x.at) : x.when),
      el('span', 'etext', [x.text, x.took != null && `Tests ran ${dur(x.took)}.`, x.left ? `${some(x.left, 'unfinished file')} stayed here.` : '', x.sha].filter(Boolean).join(' ')));
    if (x.how === 'out' && !v.unread.includes('deploys')) {
      const said = el('span', 'dep' + (dep ? '' : ' no'));
      said.append(dep ? el('strong', '', dep.good ? 'Deploy came up: ' : 'Deploy, as a session read it: ') : '', dep ? `“${dep.said}”` : 'No word found on its deploy.');
      row.append(said);
    }
    return row;
  });
}

/* ---------- reading and drawing ---------- */

function draw() {
  const day = param(), v = view = L.view(log, day);
  Shell.headline(v.headline, v.subLine);
  Shell.away(!!day);
  Shell.drawNight(day, { earlier: v.earlier, later: v.later || day, label: 'Now', today: day && 'Now', unit: 'day' });
  Shell.title(['Health', day && Shell.dateOf(day)].filter(Boolean).join(', '));
  Shell.filters.hide();
  const grid = el('div', 'grid');
  if (day && !v.one) grid.append(el('p', 'none', 'Another day, or now, is one tap away.'));
  else if (day) {
    const main = el('div', 'plan8'), side = el('div', 'plan4');
    main.append(dayPeaks(v, 'memory'), dayPeaks(v, 'tasks'));
    (log.quarters[day] ? side : main).append(pushes(v));          // a day whose readings are gone has no charts, so there is room beside the events
    side.prepend(events(v));
    side.append(pauses(v));
    grid.append(main, side);
  } else {
    if (v.holds.length) grid.append(holds(v));
    grid.append(edge(v), since(v), peaks(v), events(v), pushes(v), pauses(v));
  }
  $('#page').replaceChildren(grid);
}

/* Tonight's "See the pushes" leads to them, not to the top of a long page. Once: a new reading moves nothing */
function lead() {
  const { to, ...rest } = history.state || {}, there = to && document.getElementById(to);
  if (!there) return;
  history.replaceState(rest, '');
  const h = there.querySelector('h2');
  h.focus({ preventScroll: true });
  there.scrollIntoView({ block: 'start' });
}

function render() {
  const held = document.activeElement && document.activeElement.dataset.k;
  tip(null);
  if (log) draw();
  const again = held && document.querySelector(`[data-k="${CSS.escape(held)}"]`);
  if (again) again.focus({ preventScroll: true });
}

function leave() {
  reads++;
  view = null;
  picked = {};
}

function open(was) {
  leave();
  Object.assign(chosen, fresh, was);
  if (log) { render(); queueMicrotask(lead); }       // after the shell has gone to the top
  else {
    $('#page').textContent = '';
    Shell.drawNight(param(), { label: 'Now', unit: 'day' });
    Shell.waiting();
  }
  return load();
}

async function load() {
  const mine = ++reads;
  try {
    const got = await Shell.read('health.json');
    if (mine !== reads) return;
    log = got;
    Shell.unread(null);
    render();
    lead();
  } catch (error) {
    if (mine !== reads) return;
    render();
    Shell.unread(error, log && log.now, 'page');
    if (!log) { Shell.headline('The machine’s health cannot be shown.'); Shell.filters.hide(); }
  }
}

Shell.page('health', {
  open,
  close: leave,
  tick: load,
  night(way) {
    const to = way === 'today' || (way === 'later' && !view.later) ? null : view && view[way];
    Shell.visit(addressOf(to));
  },
  kept: () => ({ ...chosen }),
});
})();
