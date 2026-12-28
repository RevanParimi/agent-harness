/* The Cost page: where the tokens go, by day, kind of token, work, model, account and task; dollars second. One day has
   an address of its own (?day=…), and so has one task (?task=…). It draws what costlogic.js worked out from cost.json.
   Everything from the log is put on the page as text, never as HTML. */
(function () {
'use strict';
const L = CostLogic;
const { $, el, button, tip, ist, colour, nameOf, called, named, keyed, count, slides, slideHint } = Parts;
const { filters } = Shell, { filter } = filters;
const DAYS = 45;                           // a phone draws the last ones: thinner bars cannot be told apart. As on Health
const FEW = 8, MORE = 20;                  // tasks or sessions shown before "more"
const { tokens, dollars, percent } = L;

const chosen = { split: 'work', most: 'tasks', shown: FEW, parts: false };  // Back brings it again
let log = null, view = null, picked = null;                    // picked: the bar a finger chose
let reads = 0, ways = {}, lastRead = '';
let named = null;                          // the task that the address, not the filter, brought

const param = name => new URLSearchParams(location.search).get(name);
const day = () => { const d = param('day'); return d && /^\d{4}-\d\d-\d\d$/.test(d) && !Number.isNaN(Date.parse(d)) ? d : null; };
/* of a day, and of the task on screen when it is in the address too */
const addressOf = (d, task = param('task')) => {
  const all = [d && 'day=' + d, task && 'task=' + encodeURIComponent(task)].filter(Boolean);
  return 'cost' + (all.length ? '?' + all.join('&') : '');
};
const short = d => ist(d + 'T12:00:00+05:30', { day: 'numeric', month: 'short' });
const usd = v => v == null ? 'no price' : dollars(v);

const panel = (id, title, ...more) => {
  const p = el('section', 'p');
  p.id = id;
  p.append(el('h2', '', title), ...more.filter(Boolean));
  return p;
};
/* a bar of one or more parts: [share, colour] each; no colour is the violet of small charts */
const meter = (parts, cls) => {
  const whole = el('span', 'meter' + (cls ? ' ' + cls : ''));
  whole.setAttribute('aria-hidden', 'true');
  for (const [share, paint] of parts) {
    const bar = el('i');
    bar.style.width = share * 100 + '%';
    if (paint) bar.style.background = paint;
    whole.append(bar);
  }
  return whole;
};

/* ---------- day by day ---------- */

function underBars(v) {
  const n = v.bars.length, name = b => v.unit === 'hour' ? b.key.slice(11) + ':00' : short(b.key);
  const foot = el('p', n <= 7 ? 'each' : 'ends');
  const lines = n <= 7 && v.unit !== 'hour' ? name => name.replace(' ', '\n') : name => name;       // on a phone the day over the month
  foot.append(...(n <= 7 ? v.bars : [v.bars[0], v.bars[n >> 1], v.bars[n - 1]]).map(b => el('span', '', lines(name(b)))));
  return foot;
}

function chart(whole) {
  const n = whole.bars.length, cut = whole.unit === 'day' && Shell.phone() && n > DAYS;
  // the last days; when nothing was used in them (an old task alone) the days up to the last that has something
  const used = whole.bars.findLastIndex(b => b.tokens > 0) + 1, end = !cut || !used || used > n - DAYS ? n : Math.max(DAYS, used), v = cut ? { ...whole, bars: whole.bars.slice(end - DAYS, end) } : whole;
  const title = { hour: 'Hour by hour', day: 'Day by day', week: 'Week by week' }[v.unit];
  const head = el('div', 'ph');
  head.append(el('h2', '', title), Parts.segmented({ work: 'Work', model: 'Model' }, chosen.split, k => { chosen.split = k; render(); }, 'Split by'));
  const p = el('section', 'p'), plot = el('div', 'plot'), axis = el('div', 'axis'), bars = el('div', 'bars stack');
  p.id = 'days';
  // a chat on a task and one on none are both grey: the first is striped
  const shade = key => chosen.split === 'work' && key === 'outside' ? 'repeating-linear-gradient(135deg,#A9A3BF 0 1.5px,#fff 1.5px 4px)' : colour(chosen.split, key);
  const high = v.bars.reduce((a, b) => b.tokens > a.tokens ? b : a), top = high.tokens * 1.06;
  bars.setAttribute('role', 'img');
  bars.setAttribute('aria-label', `${title}: the most is ${L.told(v, high)}`);
  for (const { at, text } of L.axis(top)) {
    const line = el('span', at ? '' : 'zero', text);
    line.style.bottom = at / top * 100 + '%';
    axis.append(line);
  }
  if (v.bars.length > 40) bars.classList.add('close');
  for (const b of v.bars) {
    const bar = el('i');
    bar.style.height = b.tokens / top * 100 + '%';
    for (const part of b.parts) {
      const u = el('u');
      u.style.height = part.tokens / b.tokens * 100 + '%';
      u.style.background = shade(part.key);
      bar.append(u);
    }
    bars.append(bar);
  }
  plot.append(axis, bars);

  const key = el('p', 'key');
  for (const { key: k, name } of v.key) {
    const one = el('span'), mark = el('i');
    mark.style.background = shade(k);
    one.append(mark, name);
    key.append(one);
  }

  const said = el('p', 'told'), foot = el('div', 'tell');
  said.setAttribute('aria-live', 'polite');
  const open = keyed('open-day', button('rest', 'See this day', () => Shell.visit(addressOf(v.bars[picked].key))));
  const hint = `The most: ${L.told(v, high)}`;
  const opens = i => v.unit === 'day' && i != null && v.bars[i].tokens > 0;
  const show = i => {
    [...bars.children].forEach((b, k) => b.classList.toggle('on', k === i));
    bars.classList.toggle('picked', i != null);
    said.textContent = i == null ? hint : L.told(v, v.bars[i]);
    open.hidden = picked == null || !opens(picked);
  };
  const under = e => { const r = bars.getBoundingClientRect(); return Math.max(0, Math.min(v.bars.length - 1, Math.floor((e.clientX - r.left) / r.width * v.bars.length))); };
  const mouse = e => e.pointerType === 'mouse';
  bars.onpointermove = e => { if (mouse(e)) { show(under(e)); bars.classList.toggle('opens', opens(under(e))); } };
  bars.onpointerleave = e => { if (mouse(e)) show(picked); };
  // a mouse has read the bar already, so its click opens the day; a finger's tap says what it is, with the way there under it
  bars.onclick = e => {
    const i = under(e);
    if (mouse(e) && opens(i)) { Shell.visit(addressOf(v.bars[i].key)); return; }
    picked = picked === i ? null : i;
    show(picked);
  };
  slides(bars, under, i => { picked = i; show(i); });
  foot.append(said, slideHint(), open);
  p.append(head, ...(cut ? [el('p', 'mut', `${end === n ? `The last ${DAYS} of ${n} days.` : `${DAYS} of ${n} days, up to ${short(v.bars.at(-1).key)}.`} A wider screen shows ${n > L.WEEKS_FROM ? 'all of them by the week' : 'them all'}.`)] : []), plot, underBars(v), key, foot);
  show(picked);
  return p;
}

/* ---------- the parts ---------- */

const KIND = {
  again: ['Context read again', 'Every call reads the whole conversation again, from the cache.'],
  fresh: ['Context read for the first time', 'New text, and old text once the cache has run out.'],
  output: ['Written by the model', 'Its thinking, answers, commands and files.'],
};
function kinds(v) {
  const p = panel('kinds', 'Which kind of token');
  for (const k of v.kinds) {
    const [name, what] = KIND[k.key], d = el('div', 'kind'), dl = el('dl');
    const share = (part, of, cls) => {
      const row = el('div');
      row.append(meter([[part]], cls), el('dd', '', percent(part)), el('dt', '', of));
      dl.append(row);
    };
    d.append(el('h3', '', name), el('b', '', tokens(k.tokens)), el('p', 'mut', what), el('span', 'usd', k.usd == null ? '' : dollars(k.usd)));
    share(k.share, 'of the tokens');
    if (k.usd != null) share(k.cost, 'of the dollars', 'pale');
    d.append(dl);
    p.append(d);
  }
  p.append(el('p', 'mut foot', 'Dollars are at API prices: they measure use, they are not a bill.'
    + (v.unpriced.tokens ? ` ${v.unpriced.models.map(m => nameOf('model', m)).join(' and ')} has no price in the log, so its ${tokens(v.unpriced.tokens)} tokens are not in them.` : '')));
  return p;
}

/* one line of a list: what, how much, its share, its dollars, and a bar. With `act` it is a choice, or a way there */
function line(o, { act, href, key, cls } = {}) {
  const e = href ? el('a', 'part') : act ? button('part', null, act) : el('div', 'part');
  if (key) keyed(key, e);
  if (href) {
    e.href = href;
    e.addEventListener('click', ev => {
      if (ev.button || ev.ctrlKey || ev.metaKey || ev.shiftKey || ev.altKey) return;         // a new tab is the browser's
      ev.preventDefault();
      Shell.visit(href, { state: { from: 'cost' } });
    });
  }
  if (cls) e.classList.add(cls);
  if (o.open != null) e.setAttribute('aria-expanded', o.open);
  if (o.on != null) { e.setAttribute('aria-pressed', o.on); e.classList.toggle('on', o.on); }
  const name = el('span', 'name');
  name.append(...[].concat(o.name));
  if (o.sub) name.append(el('small', '', o.sub));
  e.append(name, el('b', '', tokens(o.tokens)), el('span', 'share', percent(o.share)));
  if ('usd' in o) e.append(el('span', 'usd', usd(o.usd)));
  if (o.more) e.append(el('small', 'more', o.more));
  e.append(meter(Array.isArray(o.bar) ? o.bar : [[o.bar == null ? o.share : o.bar, o.paint]]));
  return e;
}

function made(v) {
  const p = panel('made', 'What the context was made of', el('p', 'mut', 'What is read early is read again at every later call, and counts each time. Worked out from the length of each answer.'));
  for (const m of v.made) {
    if (!m.parts) { p.append(line(m, { cls: 'bare' })); continue; }
    p.append(line({ ...m, open: chosen.parts }, { cls: 'bare', key: 'parts', act: () => { chosen.parts = !chosen.parts; render(); } }));
    if (chosen.parts) p.append(...m.parts.map(one => { const e = line(one, { cls: 'bare' }); e.classList.add('leaf'); return e; }));
  }
  return p;
}

/* choosing one takes the place of what was chosen in the same list; choosing it again takes it off */
const choose = (pick, on) => () => {
  for (const g in pick) filter[g] = on ? [] : [...pick[g]];
  changed();
};

const PURPOSE = { phase: 'Autopilot', 'phase/unknown': 'No task recorded', manual: 'Chats', bench: 'Bench trials', subagent: 'Helpers, session gone' };
function purposes(v) {
  const p = panel('for', 'What for', el('p', 'mut', 'Choose one to see only that.'));
  // the colours of the chart by work; the autopilot's bar is its kinds of work one after the other
  const leaves = v.purposes.filter(o => o.key.includes('/')), paint = o => colour('work', o.key.split('/')[1] || 'unknown');
  for (const o of v.purposes) {
    p.append(line({ ...o, bar: o.key === 'phase' ? leaves.map(x => [x.share, paint(x)]) : [[o.share, paint(o)]], name: PURPOSE[o.key] || nameOf('work', o.key.split('/')[1]) }, { act: choose(o.pick, o.on), key: 'for:' + o.key, cls: o.key.includes('/') ? 'leaf' : '' }));
  }
  const notes = [v.helpers ? `The helpers they started used ${tokens(v.helpers)} of it, ${percent(v.helpers / v.total)}.` : '',
    v.missing ? `${count(v.missing, 'phase')} left no record of ${v.missing === 1 ? 'its' : 'their'} tokens and ${v.missing === 1 ? 'is' : 'are'} missing here.` : ''].filter(Boolean);
  if (notes.length) p.append(el('p', 'mut foot', notes.join(' ')));
  return p;
}

function sides(v) {
  const box = el('div', 'sides');
  const models = panel('models', 'Which model'), accounts = panel('accounts', 'Which account');
  for (const m of v.models) {
    models.append(line({ ...m, paint: colour('model', m.key), name: nameOf('model', m.key), sub: m.versions.join(', ') }, { act: choose({ model: [m.key] }, m.on), key: 'model:' + m.key }));
  }
  for (const a of v.accounts) accounts.append(line({ ...a, name: nameOf('account', a.key) }, { act: choose({ account: [a.key] }, a.on), key: 'account:' + a.key }));
  box.append(models, accounts);
  return box;
}

/* ---------- what took the most ---------- */

/* the parts of a row's tokens, each word kept with its figure; one part alone needs none */
const each = (parts, group) => parts.map(p => nameOf(group, p.key) + (parts.length > 1 ? '\u00a0' + tokens(p.tokens) : ''));

function most(v) {
  // one task, or none: only its sessions say more
  const both = v.tasks.length > 1, tasks = both && chosen.most === 'tasks', list = tasks ? v.tasks : v.sessions;
  const head = el('div', 'ph'), p = el('section', 'p'), top = list[0].tokens;
  p.id = 'most';
  head.append(el('h2', '', tasks ? 'The tasks that took the most' : 'The sessions that took the most'));
  if (both) head.append(Parts.segmented({ tasks: 'Tasks', sessions: 'Sessions' }, tasks ? 'tasks' : 'sessions', k => { chosen.most = k; chosen.shown = FEW; render(); }, 'List'));
  p.append(head);
  if (!tasks && Shell.missing(log)) {                      // older ones are told together in the first answer
    p.append(el('p', 'none', Shell.missing(log) === 'wait' ? 'Each session comes right after the first figures…' : 'The single sessions could not be read.'));
    return p;
  }
  p.append(el('p', 'mut', 'Each bar is measured against the largest here.'));
  const rows = el('div', 'rows');
  for (const o of list.slice(0, chosen.shown)) {
    const told = { tokens: o.tokens, share: o.tokens / v.total, usd: o.usd, bar: o.tokens / top };
    rows.append(tasks
      ? line({ ...told, name: called(v.titles[o.story], o.story), more: [count(o.sessions, 'session'), ...each(o.works, 'work')].join(' · ') }, { key: 'task:' + o.story, act: () => Shell.visit(addressOf(day(), o.story)) })
      : line({ ...told, name: named(o, v.titles), more: [nameOf('kind', o.kind), short(o.at.slice(0, 10)), ...each(o.models, 'model')].join(' · ') },
        { key: 'open:' + o.id, href: 'sessions?session=' + encodeURIComponent(o.id) }));
  }
  p.append(rows);
  const left = list.length - chosen.shown, feet = el('div', 'feet');
  if (left > 0) feet.append(keyed('more', button('all', `Show ${Math.min(MORE, left)} more of ${left}`, () => { chosen.shown += MORE; render(); })));
  if (filter.story) feet.append(keyed('same', button('all', 'Open this task on the Sessions page', () => Shell.visit('sessions'))));
  if (feet.children.length) p.append(feet);
  if (tasks && v.untasked) p.append(el('p', 'mut foot', `${tokens(v.untasked)} more, ${percent(v.untasked / v.total)}, belongs to no task: chats, trials and phases with none recorded.`));
  return p;
}

/* ---------- reading and drawing ---------- */

function draw() {
  const d = day();
  view = L.view(log, filter, d, chosen.split, Shell.phone() ? Infinity : undefined);
  Shell.headline(view.headline, view.subLine);
  let instead = null;                        // what stands in place of figures that cannot be told yet
  if (filter.q.trim() && Shell.missing(log)) [view, instead] = Shell.unsure(view, log);
  Shell.behind(view.behind);
  ways = { earlier: view.earlier, later: view.later || (d && 'every') };       // after the newest day comes every day
  Shell.away(!!d || !!param('task'));
  Shell.drawNight(d, { ...ways, label: 'Every day', today: d && 'Every day', unit: 'day' });
  Shell.title(['Cost', param('task') && L.cutName(view.titles[param('task')] || param('task')), d && Shell.dateOf(d)].filter(Boolean).join(', '));
  $('#one').hidden = true;
  if (log.rows.length) filters.draw(view, d ? 'The whole day' : 'Every token'); else filters.hide();
  const grid = el('div', 'grid');
  if (instead) grid.append(instead);
  else if (view.total) grid.append(d && d < log.hourly && Shell.missing(log) ? noHours() : chart(view), kinds(view), made(view), purposes(view), sides(view), most(view));
  else grid.append(el('p', 'none', view.filtered ? 'Clear a filter to see where the tokens went.' : log.rows.length ? 'Another day, or every day, is one tap away.' : 'It fills with the first session.'));
  $('#page').replaceChildren(grid);
}

/* the first answer tells an older day whole, not by the hour */
const noHours = () => panel('days', 'Hour by hour', el('p', 'none', Shell.missing(log) === 'wait' ? 'Still reading the hours of this day…' : 'The hours of this day could not be read.'));

function render() {
  const held = document.activeElement && document.activeElement.dataset.k;
  tip(null);
  if (log) draw();
  const again = held && document.querySelector(`[data-k="${CSS.escape(held)}"]`);
  if (again) again.focus({ preventScroll: true });
}

function changed() {
  chosen.shown = FEW;
  picked = null;
  // the task of the address was taken off: the address says so too
  if (param('task') && filter.story !== param('task')) { named = null; Shell.move(addressOf(day(), null), render, { instead: true }); return; }
  render();
}

function leave() {
  reads++;
  view = picked = null;
  tip(null);
}

function open(was) {
  leave();
  // a task in the address is chosen; back on an address without one, that choice goes again
  const task = param('task');
  if (task) filter.story = task; else if (named && filter.story === named) filter.story = null;
  named = filter.story;
  // one chosen on another page comes into the address too, so a new load keeps it
  if (!task && filter.story) Shell.move(addressOf(day(), filter.story), () => {}, { instead: true });
  if (was) Object.assign(chosen, was); else chosen.shown = FEW;
  if (log) render();
  else {
    $('#page').textContent = '';
    Shell.drawNight(day(), { label: 'Every day', unit: 'day' });
    Shell.waiting();
  }
  return load();
}

async function load() {
  const mine = ++reads;
  try {
    const got = await Shell.read(Shell.ask('cost.json', log, log && log.collected_at));
    if (mine !== reads) return;
    log = got.same ? Object.assign(log, { now: got.now }) : L.upright(got);
    Shell.unread(null);
    // drawn again only when something changed, so the page does not move while it is read
    const seen = [log.collected_at, L.hour(log.now), log.brief].join();
    if (log.brief) Shell.later(load);
    if (view && seen === lastRead) { Shell.behind(L.view(log, filter, day(), chosen.split).behind); return; }
    lastRead = seen;
    render();
  } catch (error) {
    if (mine !== reads) return;
    if (log) log.lost = true;
    render();
    Shell.unread(error, log && log.collected_at);
    if (!log) { Shell.headline('The cost cannot be shown.'); filters.hide(); }
  }
}

Shell.page('cost', {
  open,
  close() { leave(); named = null; },
  changed,
  tick: load,
  night(way) {
    const to = way === 'today' ? 'every' : ways[way];
    if (to) Shell.visit(addressOf(to === 'every' ? null : to));
  },
  kept: () => ({ ...chosen }),
});
})();
