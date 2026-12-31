/* The Alerts page: what broke in production, as the daily reading grouped it, and whether it is fixed: a row for each place a problem can stand in, what still comes unfolded; one problem on a screen of its own. One problem (?problem=…) and one day (?day=…)
   have an address of their own. It draws what alertlogic.js worked out from alerts.json. Everything from the records is put on the page as text, never as HTML. */
(function () {
'use strict';
const L = AlertLogic;
const { $, el, button, keyed, tip, count, mark, folder } = Parts;
const { plain, dayName, dayOf } = TaskLogic, { begun } = DecisionLogic;
const { filters } = Shell, { filter } = filters;
const FEW = 6, MORE = 20;                              // of a list, shown before "more"

const fresh = () => ({ more: {}, folds: {}, found: false });
const chosen = fresh();                                // `folds`: the rows that a press opened or shut. Back brings it again
let got = null, view = null, reads = 0, picked = null, drawn = null;         // picked: the bar a finger chose; drawn: of what the page was drawn, null: it is not there
let day = null;                                        // the day the list was last on: while a problem is open its address is there, with the day

const asked = name => new URLSearchParams(location.search).get(name);
const own = () => asked('problem');
const param = () => { const d = asked('day'); return d && /^\d{4}-\d\d-\d\d$/.test(d) && !Number.isNaN(Date.parse(d)) ? d : null; };
const base = () => 'alerts' + (param() ? '?day=' + param() : '');
const addressOf = id => base() + (param() ? '&' : '?') + 'problem=' + encodeURIComponent(id);
const whole = text => text.replace(/([A-Z\d])-(?=[A-Z\d])/g, '$1\u2060-\u2060');              // a task's name stays on one line
const words = (cls, text) => el('span', cls, text);
const short = day => dayName(day, dayOf(got.now)).replace(/^\w+ /, '');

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

/* ---------- each day's reading ---------- */

function chart() {
  const phone = Shell.phone(), title = 'Seen in each day’s reading', p = phone ? el('section', 'p') : panel('found', title), list = view.bars, high = Math.max(1, ...list.map(b => b.known + b.fresh)), n = list.length;
  p.id = 'found';
  if (phone) {                             // the problems come first there
    p.append(folder('found', chosen.found, () => { chosen.found = !chosen.found; redraw('#found', chart); }, el('b', '', title)));
    if (!chosen.found) return p;
  }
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
  if (phone) p.append(k); else p.firstChild.append(k);
  p.append(plot, ends, foot);
  show(picked);
  return p;
}

/* ---------- the problems ---------- */

/* `x` a problem, or a kind that is no fault: its name, a quieter line, on which days it was seen (not on a phone: there that is one press away), and the last of them */
function line(tag, x, name, sub, hit) {
  const what = words('what'), last = words('last', `last ${short(x.last)}`), under = words('sub', whole(sub));
  if (!x.failing) under.append(words('last1', `${sub ? ' · ' : ''}last seen ${short(x.last)}`));          // on a phone, in place of the other; a check that failed has said the day
  what.append(words('name', whole(name)), under, ...(hit ? [words('sub hit', whole(hit))] : []));
  tag.append(what, strip(x.strip), last);
  return tag;
}
const isOpen = (key, first) => chosen.folds[key] ?? first;
/* the first of a list, never all but one, and a button for the rest */
function firsts(list, name, draw) {
  const few = chosen.more[name] || FEW, left = list.length > few + 1 ? list.length - few : 0;
  return [...(left ? list.slice(0, few) : list).map(draw),
    ...(left ? [keyed('more:' + name, button('all', left <= MORE ? `Show the other ${left}` : `Show ${MORE} more of ${left}`, () => { chosen.more[name] = few + MORE; redraw(...(name === 'noise' ? ['#nofault', noise] : ['#problems', problems])); }))] : [])];
}

/* a folded row says when something under it still comes */
function named(g) { const e = words('gn'); e.append(el('b', '', g.name)); if (g.note) e.append(words('sub', g.note)); return e; }

function problems() {
  const p = panel('problems', param() ? 'What was seen' : 'Is it fixed?', view.filtered ? '' : count(view.sessions.length, 'problem')), bar = el('div', 'meter tall');
  bar.setAttribute('aria-hidden', 'true');
  for (const g of view.groups) { const i = el('i', g.level); i.style.flexGrow = g.list.length; bar.append(i); }
  p.append(bar);
  if (view.sum) p.append(el('p', 'sum1', view.sum));
  for (const g of view.groups) {
    const is = isOpen(g.key, g.open), box = el('section', 'agroup');
    box.append(folder('group:' + g.key, is, () => { chosen.folds[g.key] = !is; redraw('#problems', problems); }, mark(g.level), named(g), words('n', g.list.length)));
    if (is && g.key === 'fixed') box.append(el('p', 'mut', 'Fixed means: its check in production passed, and 3 readings since did not see it again.'));
    if (is) box.append(...firsts(g.list, g.key, x => { const k = 'problem:' + x.id, c = L.cure(x); return line(keyed(k, button('tk flat al', null, () => shelf.read(x.id, k))), x, plain(x.title), [x.task, g.told && g.told.ids.includes(x.id) && g.told.says, c && 'its task: ' + c].filter(Boolean).join(' · '), L.hit(x, filter.q)); }));
    p.append(box);
  }
  if (view.groups.some(g => isOpen(g.key, g.open))) p.append(key(...view.sessions.map(x => x.strip)));
  return p;
}

/* what a session decided needs no fix: folded, it says how much of it still does not pass */
function noise() {
  const p = el('section', 'p'), is = isOpen('noise', false);
  p.id = 'nofault';
  p.append(folder('noise', is, () => { chosen.folds.noise = !is; redraw('#nofault', noise); }, el('b', '', 'Looked at, and no fix planned'), words('', view.quiet.says)));
  if (is) p.append(el('p', 'mut', 'A session decided that these need no fix. That does not make them harmless.'),
    ...firsts(view.noise, 'noise', x => line(el('div', 'flat al'), x, x.name, [x.count > 1 && `${x.count} different ones`, `seen on ${count(x.seen.length, 'day')}`, x.failing && `not passed on ${short(x.last)}`].filter(Boolean).join(' · '))),
    key(...view.noise.map(x => x.strip)));
  return p;
}

/* what only unfolds: that part alone is drawn again */
function redraw(where, draw) {
  const held = document.activeElement && document.activeElement.dataset.k;
  $(where).replaceWith(draw());
  drawn = of();
  shelf.focusOn(held);
}
const of = () => [got.seen, dayOf(got.now), day, JSON.stringify([filter, chosen, got.read]), Shell.phone()].join('|');

/* ---------- one problem ---------- */

function way(key, text, href) {
  const a = keyed('d:' + key, el('a', 'go', whole(text)));
  a.href = href;
  a.addEventListener('click', e => {
    if (e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;                 // a new tab is the browser's
    e.preventDefault();
    shelf.visit(href, 'd:' + key);
  });
  return a;
}
/* a task that is begun has a receipt; one that is not has its own screen on Tasks */
const taskWay = f => f.stands === 'done' || f.stands === 'doing' ? way('fix:' + f.id, `See the proof of ${f.id}`, 'proof?task=' + encodeURIComponent(f.id))
  : way('fix:' + f.id, `See the task ${f.id}`, 'tasks?task=' + encodeURIComponent(f.id));

/* what is on the list waits there: the words of the list are its own, and not a promise */
function untaken(p) {
  const e = p.entry, out = [el('p', 'words', whole(`It starts when it gets one. To have it done, ask for it by its name, ${p.task}.`))];
  if (!e || !e.trigger) return out;
  out.push(el('p', 'mut', 'The list’s own condition for a task, as written:'), el('p', 'words', whole(begun(e.trigger))));
  if (e.met) out.push(el('p', 'words', `A session wrote on ${short(e.met)} that this has happened.`));
  if (e.done.length) out.push(el('p', 'words', whole(`${TaskLogic.and(e.done)}, named there, ${e.done.length > 1 ? 'are' : 'is'} done.`)));
  return out;
}

/* what stands behind each press */
function part(id, p, mine) {
  const e = p.entry, text = (title, ...more) => [el('h3', '', title), ...more];
  if (id === 'fix') return [...(p.fix ? [el('p', 'words', whole(begun(plain(p.fix.title)) + '.')), taskWay(p.fix)] : p.state === 'open' && p.task ? untaken(p) : []),
    ...(p.before.length ? text(p.before.length > 1 ? 'The fixes that did not hold' : 'The fix that did not hold', ...p.before.map(b => taskWay({ id: b.id, stands: 'done' }))) : [])];
  if (id === 'raised') {
    const ul = el('ul', 'record');
    for (const c of p.causes) {
      const li = el('li');
      li.append(words('', c.name), words('sub', [c.count > 1 && `${c.count} different ones`, `on ${count(c.days, 'day')}`, `last ${short(c.last)}`].filter(Boolean).join(' · ')));
      ul.append(li);
    }
    return [ul];
  }
  const out = e.newest ? text(`The last of it${e.newest.day ? ', on ' + short(e.newest.day) : ''}`, el('p', 'words', whole(e.newest.text))) : e.brief ? [el('p', 'words', whole(e.brief))] : [];
  if (e.what && e.what !== e.brief) out.push(...text('What was found', el('p', 'words', whole(begun(e.what)))));
  if (e.notes.length) {
    const all = mine.parts.notes || e.notes.length <= 3, notes = el('ul', 'notes');
    for (const n of all ? e.notes : e.notes.slice(0, 2)) notes.append(el('li', '', whole(n)));
    out.push(...text('Written since, the newest first', notes));
    if (e.notes.length > 3) {
      const b = keyed('d:words', button('rest', all ? 'Show fewer' : `Show all ${e.notes.length}`, () => { mine.parts.notes = !all; shelf.redraw(); }));
      b.setAttribute('aria-expanded', !!all);
      out.push(b);
    }
  }
  return out;
}
const problem = mine => view && view.all.find(x => x.id === mine.id);
/* on which days it was seen, and when a fix went out: whether it still comes is seen there at once */
function picture(mine) {
  const p = problem(mine), on = el('div', 'days1'), ends = el('p', 'dates');
  ends.append(words('', short(view.time[0])), words('', short(view.time[view.time.length - 1])));
  on.append(strip(p.strip), ends, key(p.strip));
  return on;
}
const shelf = Screen.shelf({
  kind: 'Problem', out: 'Back to the problems', own, address: addressOf, home: base, picture, page: () => render(),
  order(mine) { const list = view ? view.groups.flatMap(g => g.list) : []; return (list.some(x => x.id === mine.id) ? list : view ? view.all : []).map(x => x.id); },
  name: id => plain(view.all.find(x => x.id === id).title),
  say(mine) { const p = problem(mine); return p && L.one(p, got.read, got.now); },
  fill: (id, mine) => part(id, problem(mine), mine),
  error: () => view && 'This problem is not on record. It may have been given to a task since.',
});

/* ---------- reading and drawing ---------- */

const titled = () => Shell.title(['Alerts', day && Shell.dateOf(day)].filter(Boolean).join(', '));
function draw() {
  day = param();
  const v = view = L.view(got, filter, day);
  Shell.headline(whole(v.headline.replace(/(\d) (?=[a-z])/g, '$1\u00a0')), v.subLine);
  Shell.away(!!day);
  Shell.drawNight(day, { earlier: v.earlier, later: v.later || day, label: 'Every day', today: day && 'Every day', unit: 'day' });
  titled();
  if (v.all.length) filters.draw(v, 'Every problem'); else filters.hide();
  const grid = el('div', 'grid'), beside = el('div', 'albeside');
  // on a phone the button of the header is not there
  if (day && Shell.phone()) grid.append(keyed('everyday', button('all', 'See every day', () => Shell.visit('alerts'))));
  if (v.warn) { const w = el('p', 'p warn1', v.warn); grid.append(w); }
  if (v.sessions.length) grid.append(problems());
  else grid.append(el('p', 'none', v.filtered ? 'No problem fits what is chosen.' : day ? 'Another day, or every day, is one tap away.' : 'What the next readings find will stand here.'));
  if (!day && v.all.length) beside.append(chart());
  if (!v.filtered && v.quiet) beside.append(noise());
  if (beside.children.length) grid.append(beside);
  $('#page').replaceChildren(grid);
  drawn = of();
  shelf.sheet();
}

function render() {
  const held = document.activeElement && document.activeElement.dataset.k;
  tip(null);
  if (got) draw(); else shelf.sheet();
  const again = held && document.querySelector(`[data-k="${CSS.escape(held)}"]`);
  if (again) again.focus({ preventScroll: true });
}

function leave() {
  reads++;
  view = picked = null;
  shelf.leave();
  tip(null);
}

function open(was) {
  const stood = view, id = own();
  leave();
  const { open: left, row: from, ...rest } = was || {};
  Object.assign(chosen, fresh(), rest);
  const same = got && stood && day === param() && drawn === of();
  day = param();
  if (same) { view = stood; Shell.away(!!day); titled(); shelf.sheet(); }       // it lies there as it was drawn
  else if (got) render();
  else {
    $('#page').textContent = '';
    Shell.drawNight(day, { label: 'Every day', unit: 'day' });
    Shell.waiting();
  }
  if (!id) { shelf.focusOn(from); return load(); }
  return Promise.all([shelf.again({ ...(left && left.id === id ? left : { id }), ...(from && { link: from }) }), load()]);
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
  close() { leave(); drawn = null; },
  changed: () => { Object.assign(chosen, { more: {}, folds: {} }); render(); },
  tick: load,
  key: e => Screen.key(e),
  night(way) {
    const to = way === 'today' || (way === 'later' && !view.later) ? null : view && view[way];
    Shell.visit('alerts' + (to ? '?day=' + to : ''));
  },
  kept: how => ({ more: { ...chosen.more }, folds: { ...chosen.folds }, found: chosen.found, ...shelf.kept(how) }),
});
})();
