/* The Tasks page: what is in progress, what can start, what waits and for what. It draws what tasklogic.js worked out from
   plan.json. Everything from the planning file is put on the page as text, never as HTML. */
(function () {
'use strict';
const L = TaskLogic;
const { $, el, button, tip, count, nameOf, keyed } = Parts;
const { begun } = DecisionLogic;
const { filters } = Shell, { filter } = filters;
const CHECKS = 6, DONE = 20;               // shown before "more"
const LISTS = { plan: 'open', aside: 'set aside', done: 'done' };
const FOR = { you: 'Your word', date: 'A set day', turn: 'Its turn, in your order', run: 'A background run', task: 'Another task', stuck: 'A task that was set aside', said: 'Another reason' };

const chosen = { what: 'plan', done: DONE, checks: false, note: false };        // Back brings it again
let reading = null;                        // the task being read: { id, from, data or error }
let plan = null, view = null;
let reads = 0, lastRead = '', arrived = false;

const panel = (id, title, ...more) => {
  const p = el('section', 'p');
  p.id = id;
  p.append(...[title && el('h2', '', title), ...more].filter(Boolean));
  return p;
};
const words = (cls, text) => el('span', cls, text);
const meta = (t, ...more) => [t.id, t.priority, ...more].filter(Boolean).join(' · ');
const behind = t => t.behind ? `${t.behind} ${t.behind > 1 ? 'wait' : 'waits'} behind it` : '';

/* one task: the whole row opens it */
function row(t, where, cls, ...inside) {
  const key = `${where}:${t.id}`, b = keyed(key, button('tk ' + cls, null, () => read(t.id, key)));
  b.append(...inside.filter(Boolean));
  if (reading && reading.id === t.id) b.classList.add('on');
  return b;
}

async function read(id, from) {
  const mine = reading = { id, from: from || (reading && reading.from) };
  render();
  $('#detail .dx').focus({ preventScroll: true });
  try { mine.data = await Shell.read('task.json?id=' + encodeURIComponent(id)); } catch (error) { mine.error = error.message; }
  if (reading === mine) render();
}

function shut() {
  const { from } = reading;
  reading = null;
  render();
  const again = from && document.querySelector(`[data-k="${CSS.escape(from)}"]`);
  if (again) again.focus({ preventScroll: true });
}

/* ---------- the plan ---------- */

/* what waits for the owner is said first, whatever the filter; why it waits is in the task itself */
function yours() {
  const n = view.yours.length, p = panel('word', null), feet = el('div', 'wfeet');
  p.append(el('h2', 't', `${count(n, 'task')} ${n > 1 ? 'wait' : 'waits'} for your word`));
  for (const t of view.yours) feet.append(row(t, 'yours', 'pill', words('name', t.title), words('ident', t.id)));
  p.append(feet);
  return p;
}

function now() {
  const p = panel('now', 'In progress');
  for (const t of view.doing) {
    const latest = t.latest && el('span', 'said2');
    if (latest) latest.append(el('strong', '', L.dayName(t.latest.date, L.dayOf(view.now)) + ' '), words('', L.gist(t.latest.text, t.id)));
    p.append(row(t, 'now', 'big1', words('name', t.title), words('sub', meta(t, t.lane === 'unknown' ? '' : nameOf('lane', t.lane), behind(t))),
      t.status === 'in_progress' ? null : words('bd running', L.stateName(t)), latest));
  }
  if (!view.doing.length) p.append(el('p', 'mut', 'No task is in progress in the planning file.'));
  return p;
}

function ready() {
  const p = panel('ready', 'Can start now'), v = view;
  p.append(el('p', 'mut', v.filtered ? 'Of those that match.'
    : (v.named ? 'First the one that the autopilot’s own note names, then the planning file’s order.' : 'In the planning file’s order.') + ' A new request of yours can go before them.'));
  v.next.forEach((t, i) => p.append(row(t, 'next', 'step1' + (t.id === v.expected ? ' first' : ''), v.filtered ? null : words('num', i + 1),
    words('name', t.title), words('sub', meta(t, t.id === v.expected ? 'should come next' : '', behind(t))),
    (t.reason || t.note) && words('why clamp', begun(t.reason || t.note)))));
  if (!v.next.length) p.append(el('p', 'mut', 'Nothing can start now: every open task is in progress or waits.'));
  return p;
}

/* a line down the left joins each task to the one it waits for */
function link(r) {
  const b = row(r.task, 'waits', 'link' + (r.first ? ' root' : ''));
  b.style.setProperty('--l', r.level);
  const line = (cls, level) => { const i = el('i', cls); i.style.setProperty('--at', level); b.append(i); };
  for (const l of r.past) line('by', l);
  if (r.set) line('bend', r.level - 1);
  if (r.up) line('up', r.level);
  if (r.down) line('down', r.level);
  line('dot', r.level);
  b.append(words('name', r.task.title), words('sub', meta(r.task, r.first ? behind(r.task) : '', r.also.length ? `also needs ${L.and(r.also)}` : '')));
  if (r.first) b.append(words('why clamp3', r.why));
  return b;
}

function waiting() {
  const p = panel('waiting', null), head = el('div', 'ph'), box = el('div', 'holds');
  head.append(el('h2', '', `What waits, and for what`), el('span', 'mut', count(view.waiting, 'task')));
  p.append(head);
  for (const g of view.groups) {
    const card = el('section', 'hold ' + g.kind), top = el('h3', '', FOR[g.kind]);
    if (g.rows.length > 1) top.append(el('b', '', g.rows.length));
    card.append(top, ...g.rows.map(link));
    box.append(card);
  }
  p.append(box);
  return p;
}

function noted() {
  const p = panel('noted', 'The autopilot’s own note'), text = el('p', 'said2' + (chosen.note ? '' : ' clamp7'), view.said);
  p.append(text);
  if (view.said.length > 260) {
    const b = keyed('note', button('rest', chosen.note ? 'Show less' : 'Read all of it', () => { chosen.note = !chosen.note; render(); }));
    b.setAttribute('aria-expanded', chosen.note);
    p.append(b);
  }
  return p;
}

function checks() {
  const { list, past, soon } = view.checks, p = panel('live', 'Checks in the live app');
  const says = [past && `${past} past ${past > 1 ? 'their' : 'its'} last day`, soon && `${soon} due within 7 days`].filter(Boolean);
  p.append(el('p', 'mut', `${list.length} still to make` + (says.length ? `: ${L.and(says)}.` : '.')));
  for (const c of chosen.checks ? list : list.slice(0, CHECKS)) {
    p.append(row({ id: c.task }, 'check:' + c.id, 'check', words('name', c.title), words('sub' + (c.when === 'past' ? ' over' : ''), `${c.id} · ${c.says}`)));
  }
  if (list.length > CHECKS) {
    const b = keyed('checks', button('rest', chosen.checks ? 'Show fewer' : `Show all ${list.length}`, () => { chosen.checks = !chosen.checks; render(); }));
    b.setAttribute('aria-expanded', chosen.checks);
    p.append(b);
  }
  return p;
}

/* ---------- the other two lists ---------- */

function aside() {
  return view.aside.map(g => {
    const p = panel('', null), h = el('h2', '', g.name);
    p.className = 'p plain';
    h.append(el('b', '', g.tasks.length));
    p.append(h, ...g.tasks.map(t => row(t, 'aside', 'flat', words('name', t.title), words('sub', meta(t)))));
    return p;
  });
}

function done() {
  const p = panel('', 'Done'), left = view.done.length - chosen.done;
  p.className = 'p plain wide';
  p.append(el('p', 'mut', 'In the planning file’s order, which is not the order they were finished in.'));
  const two = el('div', 'two');
  for (const t of view.done.slice(0, chosen.done)) two.append(row(t, 'done', 'flat', words('name', t.title), words('sub', meta(t, L.live(t.live)))));
  p.append(two);
  if (left > 0) p.append(keyed('more', button('all', `Show ${Math.min(40, left)} more of ${left}`, () => { chosen.done += 40; render(); })));
  return p;
}

/* ---------- one task ---------- */

function others(title, list) {
  const box = el('div', 'near');
  box.append(el('h3', '', title));
  for (const t of list) {
    const b = keyed('near:' + t.id, button('tk flat', null, () => read(t.id)));
    b.disabled = !t.state;
    b.append(words('name', t.title ? L.plain(t.title) : 'Not in the planning file'), words('sub', [t.id, t.state && (t.state === 'waits' ? 'Waits' : L.stateName(t))].filter(Boolean).join(' · ')));
    box.append(b);
  }
  return box;
}

function sheet() {
  const root = $('#detail'), on = !!reading;
  if (!on && root.hidden) return;
  const same = !root.hidden && root.dataset.id === (on ? reading.id : ''), scrolled = root.scrollTop;
  root.dataset.id = on ? reading.id : '';
  root.textContent = '';
  root.hidden = !on;
  Shell.over(on && shut);
  if (!on) return;
  root.setAttribute('aria-label', 'Task');
  const top = el('div', 'dtop'), { data: t, error } = reading;
  top.append(keyed('d:back', button('dx', 'Back to the tasks', shut)));
  root.append(top);
  if (!t) { root.append(el('p', 'mut', error || 'Reading the task…')); return; }
  const mine = view.all.find(x => x.id === t.id) || t, text = (title, words) => words && root.append(el('h3', '', title), el('p', 'words', begun(words)));
  const facts = el('p', 'mut', [t.id, t.priority, t.points && count(t.points, 'point'), t.lane && nameOf('lane', t.lane)].filter(Boolean).join(' · '));
  root.append(el('span', 'bd ' + ({ done: 'done', doing: 'running' }[t.state] || (t.why && t.why.kind === 'you' ? 'you' : '')), L.stateName(t)), el('h2', '', L.plain(t.title)), facts);
  if (t.live && L.live(t.live)) root.append(el('p', 'mut', L.live(t.live) + (t.live === 'failed' ? ':' : '.')));
  if (t.live === 'failed' && t.live_said) root.append(el('p', 'words', t.live_said));
  if (mine.state === 'waits') {
    const says = L.why(mine, view.all, view.now);
    text('Why it waits', says);
    if (t.reason && says !== begun(t.reason)) root.append(el('p', 'words', begun(t.reason)));
  } else text('What is recorded about its start', mine.state === 'done' ? null : t.reason);
  if (t.waits_for.length) root.append(others(t.why && t.why.kind === 'turn' ? 'It comes after' : 'It needs', t.waits_for));
  text('Its place in the order', mine.state === 'done' ? null : t.note);
  if (t.holds.length) root.append(others('These wait for it', t.holds));
  text('Where it came from', t.origin);
  if (t.decided.length) {
    const ul = el('ul');
    for (const d of t.decided) ul.append(el('li', '', begun(d)));
    root.append(el('h3', '', 'What you decided'), ul);
  }
  for (const c of t.checks) root.append(el('h3', '', `Live check ${c.id}`), el('p', 'words', begun(c.check || 'What to look at is not recorded.')), el('p', 'mut', c.due ? 'When: ' + c.due : 'When is not recorded.'));
  if (t.history.length) {
    const ul = el('ul', 'record');
    for (const h of t.history.slice(0, 8)) { const li = el('li'); li.append(el('strong', '', h.date ? L.dayName(h.date, L.dayOf(view.now)) : 'No date'), words('', h.text)); ul.append(li); }
    root.append(el('h3', '', 'What the planning file recorded'), ul);
    if (t.history.length > 8) root.append(el('p', 'mut', `The newest 8 of ${t.history.length}.`));
  }
  if (t.state === 'doing' || t.state === 'done' || t.history.length) {
    const a = keyed('d:cost', el('a', 'go', 'Its tokens and sessions'));
    a.href = 'cost?task=' + encodeURIComponent(t.id);
    a.addEventListener('click', e => {
      if (e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;            // a new tab is the browser's
      e.preventDefault();
      Shell.visit(a.getAttribute('href'));
    });
    root.append(a);
  }
  root.scrollTop = same ? scrolled : 0;
}

/* ---------- reading and drawing ---------- */

function show(what) {
  Object.assign(chosen, { what, done: DONE });
  render();
}

function draw() {
  view = L.view(plan, filter, chosen.what);
  // come from a page where a task was chosen: to the list it is in
  if (!arrived && filter.story && view.elsewhere) { chosen.what = view.elsewhere; view = L.view(plan, filter, chosen.what); }
  arrived = true;
  const v = view;
  // a number stays with its word, and a task's name on one line
  Shell.headline(v.headline.replace(/(\d) (?=[a-z])/g, '$1\u00a0').replace(/([A-Z\d])-(?=[A-Z\d])/g, '$1\u2060-\u2060'), v.subLine);
  Shell.title(['Tasks', chosen.what !== 'plan' && LISTS[chosen.what]].filter(Boolean).join(', '));
  if (v.all.length) filters.draw(v, 'Every task'); else filters.hide();
  const grid = el('div', 'grid');
  if (!v.all.length) grid.append(el('p', 'none', 'It fills with the first task that is planned.'));
  else {
    const top = el('div', '');
    top.id = 'lists';
    top.append(Parts.segmented(Object.fromEntries(Object.keys(LISTS).map(k => [k, `${v.counts[k]} ${LISTS[k]}`])), chosen.what, show, 'List'));
    if (v.yours.length) grid.append(yours());
    grid.append(top);
    if (v.elsewhere || !v.counts[chosen.what]) {
      const none = el('div', 'none', chosen.what === 'plan' ? 'No open task here.' : chosen.what === 'done' ? 'No finished task here.' : 'No task here was set aside.');
      if (v.elsewhere) none.append(' ', keyed('elsewhere', button('rest', `See the ${v.counts[v.elsewhere]} ${LISTS[v.elsewhere]}`, () => show(v.elsewhere))));
      grid.append(none);
    } else if (chosen.what === 'plan') {
      const main = el('div', 'plan8'), side = el('div', 'plan4');
      if (v.doing.length || !v.filtered) main.append(now());
      if (v.next.length || !v.filtered) main.append(ready());
      if (v.said && !v.filtered) side.append(noted());
      if (v.checks.list.length) side.append(checks());
      if (main.children.length) grid.append(main);
      if (side.children.length) grid.append(side);
      if (v.waiting) grid.append(waiting());
      grid.classList.toggle('lone', !main.children.length);
    } else if (chosen.what === 'aside') grid.append(...aside()); else grid.append(done());
  }
  $('#page').replaceChildren(grid);
  sheet();
}

function render() {
  const held = document.activeElement && document.activeElement.dataset.k;
  tip(null);
  if (plan) draw();
  const again = held && document.querySelector(`[data-k="${CSS.escape(held)}"]`);
  if (again) again.focus({ preventScroll: true });
}

function leave() {
  reads++;
  view = reading = null;
  arrived = false;
  tip(null);
}

function open(was) {
  leave();
  // the task that Cost chose when it was opened from here goes again
  if (was) { const { story, ...rest } = was; Object.assign(chosen, rest); filter.story = story; }
  else Object.assign(chosen, { what: 'plan', done: DONE, checks: false, note: false });
  arrived = !!was;
  if (plan) render();
  else {
    $('#page').textContent = '';
    Shell.headline('Reading the plan…');
  }
  return load();
}

async function load() {
  const mine = ++reads;
  try {
    const got = await Shell.read('plan.json' + (plan ? '?seen=' + encodeURIComponent(plan.seen) : ''));
    if (mine !== reads) return;
    plan = got.same ? { ...plan, ...got } : got;
    Shell.unread(null);
    // drawn again only when something changed, so the page does not move while it is read; a new day changes the words of the checks
    const seen = [plan.seen, plan.changed_at, L.dayOf(plan.now)].join();
    if (view && seen === lastRead) return;
    lastRead = seen;
    render();
  } catch (error) {
    if (mine !== reads) return;
    render();
    Shell.unread(error, plan && plan.now, 'plan');
    if (!plan) { Shell.headline('The plan cannot be shown.'); filters.hide(); }
  }
}

Shell.page('tasks', { open, close: leave, changed: () => { chosen.done = DONE; render(); }, tick: load, kept: () => ({ ...chosen, story: filter.story }) });
})();
