/* The Alerts page: what broke in production, as the daily reading grouped it, and whether it is fixed. One problem (?problem=…) and one day (?day=…)
   have an address of their own. It draws what alertlogic.js worked out from alerts.json. Everything from the records is put on the page as text, never as HTML. */
(function () {
'use strict';
const L = AlertLogic;
const { $, el, svg, button, keyed, tip, count } = Parts;
const { plain, dayName, dayOf } = TaskLogic, { begun } = DecisionLogic;
const { filters } = Shell, { filter } = filters;
const FEW = 6, NONE = 3, MORE = 20;                    // of a list, shown before "more"

const fresh = { more: {} };
const chosen = { ...fresh };                           // Back brings it again
let got = null, view = null, reads = 0, reading = null, picked = null;         // reading: the problem being read, { id, from, open }; picked: the bar a finger chose

const asked = name => new URLSearchParams(location.search).get(name);
const param = () => { const d = asked('day'); return d && /^\d{4}-\d\d-\d\d$/.test(d) && !Number.isNaN(Date.parse(d)) ? d : null; };
const base = () => 'alerts' + (param() ? '?day=' + param() : '');
const addressOf = id => base() + (param() ? '&' : '?') + 'problem=' + encodeURIComponent(id);
const whole = text => text.replace(/([A-Z\d])-(?=[A-Z\d])/g, '$1\u2060-\u2060');              // a task's name stays on one line
const words = (cls, text) => el('span', cls, text);
const short = day => dayName(day, dayOf(got.now)).replace(/^\w+ /, '');

const MARKS = { good: 'M5 9.4l2.7 2.7L13 6.6', open: '', thin: 'M6 9h.01M9 9h.01M12 9h.01', gap: 'M6 6l6 6M12 6l-6 6' };
function mark(level) {
  const s = svg('svg', { viewBox: '0 0 18 18', class: 'mk ' + level, 'aria-hidden': 'true' });
  svg('circle', { cx: 9, cy: 9, r: 8 }, s);
  if (MARKS[level]) svg('path', { d: MARKS[level] }, s);
  return s;
}

const panel = (id, title, side) => {
  const p = el('section', 'p'), head = el('div', 'ph');
  p.id = id;
  head.append(el('h2', '', title), ...(side ? [el('span', 'mut', side)] : []));
  p.append(head);
  return p;
};

/* ---------- a place for every day: seen, noted by a session, not seen, not read; a line where a fix went out ---------- */

function strip(cells) {
  const s = el('span', 'strip');
  s.setAttribute('aria-hidden', 'true');
  for (const c of cells) { const i = el('i', c.is + (c.out ? ' out' : '')); s.append(i); }
  return s;
}
function key(...strips) {
  const k = el('p', 'skey'), one = (cls, text) => { const s = el('span', '', text), i = el('i', cls); s.prepend(i); k.append(s); };
  const has = is => strips.some(s => s.some(is));
  one('seen', 'Seen');
  if (has(c => c.is === 'noted')) one('noted', 'Noted by a session');
  one('not', 'Not seen');
  if (view.bars.some(b => !b.read)) one('none', 'No reading');
  if (has(c => c.out)) one('out', 'A fix went out');
  return k;
}

/* ---------- the two sums ---------- */

function stand() {
  const p = panel('stand', 'Is it fixed?', count(view.all.length, 'problem')), bar = el('div', 'meter tall'), ul = el('ul');
  bar.setAttribute('aria-hidden', 'true');
  for (const x of view.parts) {
    const i = el('i', x.level), li = el('li'), b = keyed('stand:' + x.key, button('sum', null, () => pick(x.key)));
    i.style.flexGrow = x.count;
    if (x.count) bar.append(i);
    b.disabled = !x.count && !x.on;
    b.setAttribute('aria-pressed', x.on);
    const what = words('', x.name);
    if (x.sub) what.append(words('sub', x.sub));
    b.append(mark(x.level), what, el('b', '', x.count));
    li.append(b);
    ul.append(li);
  }
  p.append(bar, ul, el('p', 'mut how', 'Fixed means: its check in production passed, and 3 readings since did not see it again.'));
  return p;
}
function pick(k) {
  filter.stands = filter.stands.includes(k) ? filter.stands.filter(x => x !== k) : [...filter.stands, k];
  chosen.more = {};
  render();
  if (Shell.phone() && filter.stands.length) $('#problems').scrollIntoView();
}

function chart() {
  const p = panel('found', 'Seen in each day’s reading'), list = view.bars, high = Math.max(1, ...list.map(b => b.known + b.fresh)), n = list.length;
  const k = el('p', 'skey');
  for (const [cls, text] of [['seen', 'New'], ['known', 'Known already']]) { const s = el('span', '', text); s.prepend(el('i', cls)); k.append(s); }
  const steps = Parts.stepFor(high), top = Math.max(high * 1.08, Math.ceil(high / steps) * steps), plot = el('div', 'plot hb'), axis = el('div', 'axis'), box = el('div', 'bars opens');
  for (let a = 0; a <= top; a += Math.max(1, steps)) { const s = el('span', a ? '' : 'zero', a); s.style.bottom = a / top * 100 + '%'; axis.append(s); }
  for (const b of list) {
    const one = el('span', 'hbar' + (b.read ? '' : ' nil')), pile = el('span', 'pile1');
    pile.style.height = (b.known + b.fresh) / top * 100 + '%';
    for (const [cls, v] of [['fresh', b.fresh], ['known', b.known]]) if (v) { const i = el('i', cls); i.style.flexGrow = v; pile.append(i); }
    if (b.known + b.fresh) one.append(pile);
    box.append(one);
  }
  const told = b => !b.read ? `${dayName(b.day)}: production was not read.` : `${dayName(b.day)}: ` + (b.known + b.fresh ? `${count(b.known + b.fresh, 'problem')} seen, ${!b.fresh ? 'none' : b.fresh === b.known + b.fresh ? 'all' : b.fresh} for the first time.` : 'none seen.');
  const best = list.reduce((a, b) => b.known + b.fresh > a.known + a.fresh ? b : a), hint = best.known + best.fresh ? `Most on ${told(best)}` : 'None of these was seen.';
  box.setAttribute('role', 'img');
  box.setAttribute('aria-label', `Problems seen in each day’s reading. ${hint}`);
  const said = el('p', 'told'), foot = el('div', 'tell'), ends = el('p', 'ends hb'), go = keyed('open:day', button('rest', 'See this day', () => Shell.visit('alerts?day=' + list[picked].day)));
  said.setAttribute('aria-live', 'polite');
  ends.append(...(n > 2 ? [list[0], list[n >> 1], list[n - 1]] : list).map(b => words('', short(b.day))));
  const show = i => {
    [...box.children].forEach((b, j) => b.classList.toggle('on', j === i));
    box.classList.toggle('picked', i != null);
    said.textContent = i == null ? hint : told(list[i]);
    go.hidden = i == null || picked !== i;
  };
  const place = e => { const r = box.getBoundingClientRect(); return Math.max(0, Math.min(n - 1, Math.floor((e.clientX - r.left) / r.width * n))); }, mouse = e => e.pointerType === 'mouse';
  if (picked >= n) picked = null;
  box.onpointermove = e => { if (mouse(e)) show(place(e)); };
  box.onpointerleave = e => { if (mouse(e)) show(picked); };
  // as on Cost and Health: a mouse has read the bar already, so its click opens the day; a finger's tap says what it is, with the way there
  box.onclick = e => {
    const i = place(e);
    if (mouse(e)) { Shell.visit('alerts?day=' + list[i].day); return; }
    picked = picked === i ? null : i;
    show(picked);
  };
  foot.append(said, go);
  plot.append(axis, box);
  p.firstChild.append(k);
  p.append(plot, ends, foot);
  show(picked);
  return p;
}

/* ---------- the problems ---------- */

/* one that has no sentence on the list is called by what was seen: its task's name tells the cure, not the fault */
const cure = p => p.fix && !(p.entry && p.entry.title) && !p.title.endsWith(plain(p.fix.title)) ? 'its task: ' + plain(p.fix.title) : '';
const seenAs = p => p.causes[0].name === p.title ? '' : p.causes[0].name + (p.causes.length > 1 ? `, and ${p.causes.length - 1} more` : '');
const days = x => count(x.seen.length, 'day');

function line(tag, x, name, sub) {
  const what = words('what'), last = words('last');
  what.append(words('name', whole(name)), ...(sub ? [words('sub', whole(sub))] : []));
  last.append(words('', short(x.last)), words('sub', days(x)));
  last.firstChild.prepend(el('small', '', 'Last seen '));
  last.lastChild.prepend(el('small', '', 'on '));
  tag.append(what, strip(x.strip), last);
  return tag;
}
const head = first => {
  const h = el('div', 'al head'), ends = words('dates');
  h.setAttribute('aria-hidden', 'true');
  ends.append(words('', short(view.time[0])), words('', short(view.time[view.time.length - 1])));
  h.append(words('', first), ends, words('', 'Last seen'));
  return h;
};

/* the first of a list, and a button for the rest */
function firsts(list, name, few, draw) {
  const left = list.length - (chosen.more[name] || few);
  return [...list.slice(0, chosen.more[name] || few).map(draw),
    ...(left > 0 ? [keyed('more:' + name, button('all', left <= MORE ? `Show the other ${left}` : `Show ${MORE} more of ${left}`, () => { chosen.more[name] = (chosen.more[name] || few) + MORE; render(); }))] : [])];
}

function problems(day) {
  const p = panel('problems', day ? 'What was seen' : 'Problems');
  p.append(key(...view.sessions.map(x => x.strip)), head('Problem'));
  for (const g of view.groups) {
    const box = el('section', 'agroup'), h = el('h3');
    h.append(mark({ out: 'open', doing: 'open', fixed: 'good', closed: 'thin' }[g.key] || 'gap'), words('', g.name), el('b', '', g.list.length));
    box.append(h, ...firsts(g.list, g.key, FEW, x => {
      const k = 'problem:' + x.id, b = keyed(k, button('tk flat al', null, () => read(x.id, k)));
      if (reading && reading.id === x.id) b.classList.add('on');
      return line(b, x, plain(x.title), [x.task, cure(x), cure(x) ? '' : seenAs(x)].filter(Boolean).join(' · '));
    }));
    p.append(box);
  }
  return p;
}

function noise(day) {
  const list = day ? view.noise.filter(x => x.seen.includes(day)) : view.noise;
  if (!list.length) return null;
  const p = panel('nofault', 'Looked at, and no fix planned', count(list.length, 'kind'));
  p.append(el('p', 'mut', 'A session decided that these need no fix. That does not make them harmless.'), head('What it was'),
    ...firsts(list, 'noise', NONE, x => line(el('div', 'flat al'), x, x.name, [x.count > 1 && `${x.count} different ones`, x.failing && `not passed on ${short(x.last)}`].filter(Boolean).join(' · '))));
  return p;
}

/* ---------- one problem ---------- */

function read(id, from) {
  reading = { id, from: from || (reading && reading.from) || 'problem:' + id, open: {} };
  render();
  $('#detail .dx').focus({ preventScroll: true });
}
function shut() {
  const { from } = reading;
  reading = null;
  render();
  if (asked('problem') && !Shell.left()) Shell.move(base(), () => {}, { instead: true });
  const again = from && document.querySelector(`[data-k="${CSS.escape(from)}"]`);
  if (again) again.focus({ preventScroll: true });
}
function way(key, text, href, first) {
  const a = keyed('d:' + key, el('a', 'go', whole(text)));
  a.href = href;
  a.addEventListener('click', e => {
    if (e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;                 // a new tab is the browser's
    e.preventDefault();
    if (first) first();
    Shell.visit(href);
  });
  return a;
}
/* a task that is begun has a receipt; one that is not is found on Tasks, which has no address for one task */
const taskWay = f => f.stands === 'done' || f.stands === 'doing' ? way('fix:' + f.id, `See the proof of ${f.id}`, 'proof?task=' + encodeURIComponent(f.id))
  : way('fix:' + f.id, `See the task ${f.id}`, 'tasks', () => { filter.story = f.id; });

/* what is on the list waits there: the words of the list are its own, and not a promise */
function untaken(p) {
  const e = p.entry, out = [el('p', 'words', whole(`It starts when it gets one. To have it done, ask for it by its name, ${p.task}.`))];
  if (!e || !e.trigger) return out;
  out.push(el('p', 'mut', 'The list’s own condition for a task, as written:'), el('p', 'words', whole(begun(e.trigger))));
  if (e.met) out.push(el('p', 'words', `A session wrote on ${short(e.met)} that this has happened.`));
  if (e.done.length) out.push(el('p', 'words', whole(`${TaskLogic.and(e.done)}, named there, ${e.done.length > 1 ? 'are' : 'is'} done.`)));
  return out;
}

function sheet() {
  const root = $('#detail');
  if (reading && !view.all.some(p => p.id === reading.id)) reading.gone = true;
  if (!reading && root.hidden) return;
  const same = !root.hidden && root.dataset.id === (reading ? reading.id : ''), scrolled = root.scrollTop;
  root.dataset.id = reading ? reading.id : '';
  root.textContent = '';
  root.hidden = !reading;
  root.classList.toggle('slip', !!reading);
  Shell.over(reading && shut, reading && addressOf(reading.id));
  if (!reading) return;
  root.setAttribute('aria-label', 'Problem');
  const top = el('div', 'dtop'), p = view.all.find(x => x.id === reading.id);
  top.append(keyed('d:back', button('dx', 'Back to the problems', shut)));
  root.append(top);
  if (!p) { root.append(el('p', 'mut', 'This problem is not on record. It may have been given to a task since.')); return; }
  const [name, level] = L.STANDS[p.state], e = p.entry;
  root.append(el('span', 'bd ' + ({ gap: 'failed', good: 'done', open: 'running' }[level] || ''), name), el('h2', '', whole(plain(p.title))), ...(p.task ? [el('p', 'mut', whole(p.task))] : []),
    el('p', 'trust', whole(L.says(p, got.read, got.now))), ...(cure(p) ? [el('p', 'words', whole(begun(cure(p)) + '.'))] : []));
  if (p.fix) root.append(taskWay(p.fix));
  const on = el('div', 'days1'), ends = el('p', 'dates');
  ends.append(words('', short(view.time[0])), words('', short(view.time[view.time.length - 1])));
  on.append(strip(p.strip), ends, key(p.strip));
  root.append(el('h3', '', 'When it was seen'), el('p', 'mut', L.when(p, got.now) + '.'), on);
  if (p.state === 'open' && !p.fix && p.task) root.append(el('h3', '', 'It has no task yet'), ...untaken(p));
  if (e && e.newest) root.append(el('h3', '', `What a session wrote last${e.newest.day ? ', on ' + short(e.newest.day) : ''}`), el('p', 'words', whole(e.newest.text)));
  else if (e && e.brief) root.append(el('h3', '', 'What a session found'), el('p', 'words', whole(e.brief)));
  const ul = el('ul', 'record');
  for (const c of p.causes) {
    const li = el('li');
    li.append(words('', c.name), words('sub', [c.count > 1 && `${c.count} different ones`, `on ${count(c.days, 'day')}`, `last ${short(c.last)}`].filter(Boolean).join(' · ')));
    ul.append(li);
  }
  root.append(el('h3', '', 'What raised it'), ul);
  if (p.before.length) root.append(el('h3', '', p.before.length > 1 ? 'The fixes that did not hold' : 'The fix that did not hold'), ...p.before.map(b => taskWay({ id: b.id, stands: 'done' })));
  if (e && (e.what || e.notes.length)) {
    const all = reading.open.words, b = keyed('d:words', button('rest', all ? 'Hide the sessions’ own words' : 'Read the sessions’ own words', () => { reading.open.words = !all; render(); }));
    b.setAttribute('aria-expanded', !!all);
    root.append(b);
    if (all && e.what) root.append(el('h3', '', 'What was found'), el('p', 'words', whole(begun(e.what))));
    if (all && e.notes.length) {
      const notes = el('ul', 'notes');
      for (const n of e.notes) notes.append(el('li', '', whole(n)));
      root.append(el('h3', '', 'Written since, the newest first'), notes);
    }
  }
  root.scrollTop = same ? scrolled : 0;
}

/* ---------- reading and drawing ---------- */

function draw() {
  const day = param(), v = view = L.view(got, filter, day);
  Shell.headline(whole(v.headline.replace(/(\d) (?=[a-z])/g, '$1\u00a0')), v.subLine);
  Shell.away(!!day);
  Shell.drawNight(day, { earlier: v.earlier, later: v.later || day, label: 'Every day', today: day && 'Every day', unit: 'day' });
  Shell.title(['Alerts', day && Shell.dateOf(day)].filter(Boolean).join(', '));
  if (v.all.length) filters.draw(v, 'Every problem'); else filters.hide();
  const grid = el('div', 'grid');
  if (v.warn) { const w = el('p', 'p warn1', v.warn); grid.append(w); }
  if (!day && v.all.length) grid.append(stand(), chart());
  if (v.sessions.length) grid.append(problems(day));
  else grid.append(el('p', 'none', v.filtered ? 'No problem fits what is chosen.' : day ? 'Another day, or every day, is one tap away.' : 'What the next readings find will stand here.'));
  const quiet = !v.filtered && noise(day);
  if (quiet) grid.append(quiet);
  $('#page').replaceChildren(grid);
  sheet();
}

function render() {
  const held = document.activeElement && document.activeElement.dataset.k;
  tip(null);
  if (got) draw();
  const again = held && document.querySelector(`[data-k="${CSS.escape(held)}"]`);
  if (again) again.focus({ preventScroll: true });
}

function leave() {
  reads++;
  view = reading = picked = null;
  $('#detail').classList.remove('slip');
  tip(null);
}

function open(was) {
  leave();
  Object.assign(chosen, { more: was && was.more ? { ...was.more } : {} });
  if (got) render();
  else {
    $('#page').textContent = '';
    Shell.drawNight(param(), { label: 'Every day', unit: 'day' });
    Shell.headline('Reading what broke…');
  }
  const id = asked('problem'), show = () => id && got && asked('problem') === id && !reading && read(id);
  show();
  return load().then(show);
}

async function load() {
  const mine = ++reads;
  try {
    const now = await Shell.read('alerts.json' + (got ? '?seen=' + encodeURIComponent(got.seen) : ''));
    if (mine !== reads) return;
    const news = !now.same || !view;
    got = now.same ? { ...got, ...now } : now;
    Shell.unread(null);
    if (news) render();                                // so the page does not move while it is read
    else $('#sub').textContent = L.view(got, filter, param()).subLine;
  } catch (error) {
    if (mine !== reads) return;
    render();
    Shell.unread(error, got && got.now, 'record');
    if (!got) { Shell.headline('What broke cannot be shown.'); filters.hide(); }
  }
}

Shell.page('alerts', {
  open,
  close: leave,
  changed: () => { chosen.more = {}; render(); },
  tick: load,
  night(way) {
    const to = way === 'today' || (way === 'later' && !view.later) ? null : view && view[way];
    Shell.visit('alerts' + (to ? '?day=' + to : ''));
  },
  kept: () => ({ more: { ...chosen.more } }),
});
})();
