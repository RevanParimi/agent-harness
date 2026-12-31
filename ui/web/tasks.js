/* The Tasks page: what is in progress, what can start, what waits and for what, in one card from the top down; each list opens
   beside the page, and one task on a screen of its own. It draws what tasklogic.js worked out from plan.json. Everything from the planning file is put on the page as text, never as HTML. */
(function () {
'use strict';
const L = TaskLogic;
const { $, el, button, tip, count, nameOf, keyed } = Parts;
const { begun } = DecisionLogic;
const { filters } = Shell, { filter } = filters;
const DONE = 20;                            // shown before "more"
const FEW = 3, MATCHES = 8;                 // tasks of a step on the page, before all are asked for (never for one more); matches that wait and are shown one by one
const LISTS = { plan: 'open', aside: 'set aside', done: 'done' };
const FOR = { you: 'Your word', date: 'A set day', turn: 'Its turn, in your order', run: 'A background run', task: 'Another task', stuck: 'A task that was set aside', said: 'Another reason', later: 'You put it off' };
const BY = { past: 'Past their last day', soon: 'Within 7 days', later: 'Later, or no day' };

const chosen = { what: 'plan', done: DONE };        // Back brings it again
let reading = null;                        // what is open: a task { id, from, under, part, parts, data, receipt or error }, `under` what lay open before it; or a list { list, from, row, y }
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
const active = t => t.id === view.active && t.state === 'doing' && 'the active task';
const behind = t => t.behind ? `${t.behind} ${t.behind > 1 ? 'wait' : 'waits'} behind it` : '';

/* one task: the whole row opens it, and an arrow says so */
function row(t, where, cls, ...inside) {
  const key = `${where}:${t.id}`, b = keyed(key, button('tk op ' + cls, null, () => read(t.id, key)));
  b.append(...inside.filter(Boolean));
  if (reading && reading.id === t.id) b.classList.add('on');
  return b;
}
/* what opens a list beside the page */
function opens(list, cls, ...inside) {
  const b = keyed(list, button(cls, null, () => look(list)));
  if (reading && reading.list === list) b.classList.add('on');
  b.append(...inside);
  return b;
}

const addressOf = id => 'tasks?task=' + encodeURIComponent(id);
const own = () => new URLSearchParams(location.search).get('task');
const shown = () => $('#detail');

/* A task has an address, so the browser's Back leads from it to what lay there before: the page, a list, or the task it was opened from. The page behind it
   waits, so only the screen is drawn. */
function read(id, from) {
  const under = opened(), t = view.all.find(t => t.id === id);
  // from the list of what waits, the question is why: that part is open already, so that its whole reason is two presses away
  const part = under && /^hold:/.test(under.list) && t && (t.why && t.why.kind === 'you' ? 'yours' : 'story');
  reading = { id, from, under, part: part || undefined, parts: {} };
  sheet();
  shown().querySelector('.dx').focus({ preventScroll: true });
  return fill(reading);
}
/* the plan's part and the receipt's come each in its time: what is known already stands there at once */
async function fill(mine) {
  const get = async (key, address) => {
    let got;
    try { got = await Shell.read(address + encodeURIComponent(mine.id)); } catch (error) { got = { error: error.message }; }
    if (reading !== mine) return;
    mine[key] = got;
    redraw();
  };
  const t = view && view.all.find(t => t.id === mine.id);
  if (!t) return;                       // not in the plan: that is said, and nothing is asked
  await Promise.all([get('data', 'task.json?id='), get('receipt', 'receipt.json?waits=1&id=')]);
}
/* the ones before and after it, in the order of the page; one that the filter leaves out stands among all of its kind */
function order(id) {
  const t = view.all.find(t => t.id === id), v = view, same = x => (x.state === 'done' || x.state === 'aside' ? x.state : 'plan');
  const list = !t ? [] : t.state === 'done' ? v.done : t.state === 'aside' ? v.aside.flatMap(g => g.tasks) : [...v.doing, ...(v.comes ? [v.comes] : []), ...v.others, ...v.groups.flatMap(g => g.rows.map(r => r.task))];
  return (list.includes(t) ? list : v.all.filter(x => t && same(x) === same(t))).map(t => t.id);
}
/* the next one takes the place of this one, so that ten of them are still one Back; the part that was open stays the open one */
function turn(way) {
  const id = ScreenLogic.beside(order(reading.id), reading.id)[way === 'before' ? 0 : 1];
  if (!id) return;
  Shell.move(addressOf(id), () => {
    reading = { id, from: reading.from, under: reading.under, part: reading.part, parts: {} };
    sheet();
    fill(reading);
    const b = shown().querySelector(`[data-k="d:${way}"]`);
    (b.disabled ? shown().querySelector('.dx') : b).focus({ preventScroll: true });
  }, { instead: true });
}

/* Back brings what lay open here: a list, or the task's part that was open, as far down as it was read */
async function again({ y, link, ...was }, loaded) {
  const mine = reading = was.list ? { ...was, y } : { ...was, parts: was.parts || {} };
  if (plan) render();
  if (!was.id) return;
  if (!plan) await loaded;              // which of its records there are, the plan says
  if (reading !== mine) return;
  await fill(mine);
  if (reading !== mine || !plan) return;
  shown().scrollTop = y || 0;
  const from = link && document.querySelector(`#detail [data-k="${CSS.escape(link)}"]`);
  if (from) from.focus({ preventScroll: true });
  else if (!shown().contains(document.activeElement)) { shown().tabIndex = -1; shown().focus({ preventScroll: true }); }      // the next Tab is in the window, not on the page behind it
}
/* what Back needs for that: never what was read, that is read again */
const opened = () => reading && { id: reading.id, list: reading.list, from: reading.from, row: reading.row, under: reading.under, part: reading.part, parts: reading.parts, link: reading.link, y: shown().scrollTop };
function look(list) {
  reading = { list, from: list };
  render();
  shown().querySelector('.dx').focus({ preventScroll: true });
}

const focusOn = key => { const row = key && document.querySelector(`#detail:not([hidden]) [data-k="${CSS.escape(key)}"], #page [data-k="${CSS.escape(key)}"]`); if (row) row.focus({ preventScroll: true }); };
function shut() {
  const { id, from } = reading, before = history.state && history.state.address;
  if (id && !Shell.left() && before) { history.back(); return; }          // it was opened here: Back knows what lay before it
  reading = null;
  if (id && Shell.left()) { sheet(); return; }          // the browser went there already, and draws it
  render();
  if (id && own()) Shell.move('tasks', () => {}, { instead: true });         // come by its address: nothing lies before it
  focusOn(from);
}

/* ---------- the plan ---------- */

/* a task's card: its name, its number and one line, of what it asks, how far it is or why it waits. The whole stands on its own screen */
function card(t, cls = 'line') {
  const says = ScreenLogic.card(t, view), sub = words('sub', t.id);
  if (says && cls === 'line') sub.append(' · ', words(cls, says));
  return [words('name', t.title), ...(says && cls !== 'line' ? [words(cls, says)] : []), sub];
}
/* the first few of a list, never all but one, and a button that opens the rest beside the page */
const some = (list, few, key, name, draw, cls = 'rest') => [...list.slice(0, list.length > few + 1 ? few : list.length).map(draw), ...(list.length > few + 1 ? [opens(key, cls, name(list.length))] : [])];

/* what only the owner can do is said first, whatever the filter: each task with what it asks in a line, and their own checks as one */
function yours() {
  const p = panel('word', null), feet = el('div', 'wfeet'), mine = view.checks.yours, today = L.dayOf(view.now), late = mine.filter(c => c.when === 'past').length, now = mine.filter(c => c.last === today).length, next = mine.find(c => c.last > today);
  const by = [late && `${late} past ${late > 1 ? 'their' : 'its'} last day`, now && `${now} ${now > 1 ? 'end' : 'ends'} today`].filter(Boolean).join(', ') || (next ? `Next last day: ${L.dayName(next.last, today)}` : 'No last day is set');
  p.append(el('h2', 't' + (view.filtered ? '' : ' heard'), 'Needs you'));         // without a filter the headline has just said it
  feet.append(...some(view.yours, FEW, 'asks', n => words('name', `All ${n} that wait for your word`), t => row(t, 'yours', 'pill', ...card(t, 'asks')), 'tk op pill short'));
  if (mine.length) feet.append(opens('mine', 'tk op pill short', words('name', `${count(mine.length, 'live check')} for you`), words('asks', by)));
  p.append(feet);
  return p;
}

/* the order of the work, from the top down: in progress, next, what can also start, then what waits and for what */
function queue() {
  const v = view, p = panel('queue', null), step = (id, name, ...rows) => {
    const part = el('section', 'step');
    part.id = id;
    part.append(el('h2', '', name), ...rows.filter(Boolean));
    p.append(part);
  };
  const [marked] = L.stages(v.doing);
  if (v.doing.length) step('now', 'In progress', marked && v.doing.length > FEW + 1 && el('p', 'mut', marked + '.'), ...some(v.doing, FEW, 'doing', n => `All ${n} in progress`, t => row(t, 'now', '', ...card(t))));
  else if (!v.filtered) step('now', 'In progress', el('p', 'mut', 'No task is in progress in the planning file.'));
  const t = v.comes;
  if (t || !v.filtered) step('next', 'Should come next', t ? row(t, 'next', '', words('name', t.title), words('sub', [t.id, behind(t)].filter(Boolean).join(' · ')))
    : el('p', 'mut', 'Nothing can start now: every open task is in progress or waits.'), v.said && !v.filtered && opens('note', 'rest', 'The autopilot’s note'));
  // a phone's first screen holds one of the two: the one the page is there for
  if (Shell.phone() && p.querySelector('#now') && p.querySelector('#next')) p.prepend(p.querySelector('#next'));
  if (v.others.length) step('ready', v.filtered ? 'Can start' : 'Can also start', ...(v.filtered || v.others.length < 2 ? some(v.others, MATCHES, 'others', n => `All ${n} that can start`, t => row(t, 'next', '', ...card(t)))
    : [opens('others', 'tk op num', words('n', v.others.length), words('name', v.others[0].title), words('sub', `and ${v.others.length - 1} more, in the planning file’s order`))]));
  if (v.waiting) step('waiting', `${count(v.waiting, 'task')} ${v.waiting > 1 ? 'wait' : 'waits'}`, ...(v.filtered && v.waiting <= MATCHES
    ? v.groups.flatMap(g => [el('h3', 'for ' + g.kind, FOR[g.kind]), ...g.rows.map(link)])
    : v.groups.map(g => opens('hold:' + g.kind, 'tk op num ' + g.kind, words('n', g.own), words('name', FOR[g.kind]), words('sub', (g.kind === 'you' && !v.filtered ? 'Named above' : g.first) + (g.tail ? ` · ${g.tail} more behind ${g.own > 1 ? 'them' : 'it'}` : ''))))));
  return p;
}
/* one in progress, with how far its newest summary says it is, or else the newest line of the file's record about it */
function working(t, cls) {
  const latest = (t.ends || t.latest) && el('span', 'said2');
  if (t.ends) latest.append(el('strong', '', `${L.dayName(L.dayOf(t.ends.at), L.dayOf(view.now))} ${L.clock(t.ends.at)} `), words('', L.how(t.ends.text)));
  else if (latest) latest.append(el('strong', '', L.dayName(t.latest.date, L.dayOf(view.now)) + ' '), words('', L.gist(t.latest.text, t.id)));
  return row(t, 'now', cls, words('name', t.title), words('sub', meta(t, active(t), t.status !== 'in_progress' ? L.stateName(t) : t.lane !== 'unknown' && nameOf('lane', t.lane), behind(t))), latest);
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
  const says = r.first && ScreenLogic.card(r.task, view);
  if (says) b.append(words('why', says));
  return b;
}

const check = c => {
  const b = row({ id: c.task }, 'check:' + c.id, 'flat', words('name', c.title), words('sub', `${c.id} · ${c.says}`));
  if (c.when === 'past') b.lastChild.classList.add('late');
  if (c.known) return b;
  // its task is not in the file, so there is none to open: the row says the check itself, and a press shows all of it
  const all = keyed('check:' + c.id, button('tk flat', null, () => all.setAttribute('aria-expanded', !all.firstChild.classList.toggle('clamp3'))));
  all.setAttribute('aria-expanded', false);
  all.append(words('name clamp3', c.title), words('sub', b.lastChild.textContent));
  return all;
};

/* the live app: what is done and failed there first, then how many checks the autopilot still has to make, by their last day */
function checks() {
  const { groups, count: n } = view.checks, bad = view.failed.length, p = panel('live', 'Checks in the live app'), bar = el('div', 'meter tall');
  if (bad) p.append(opens('failed', 'tk op num failed1', words('n', bad), words('name', `finished ${bad > 1 ? 'tasks' : 'task'} failed ${bad > 1 ? 'theirs' : 'its own'}`), ...(view.filtered ? [words('sub', view.failedHere === bad ? 'All of them match' : `${view.failedHere || 'None'} of them ${view.failedHere > 1 ? 'match' : 'matches'}`)] : [])));
  if (!n) return p;
  p.append(el('p', 'mut', `The autopilot still has to make ${n}${view.filtered ? ' of those that match' : ''}.`));
  bar.setAttribute('aria-hidden', 'true');
  for (const g of groups) { const i = el('i', 'c-' + g.key); i.style.flexGrow = g.list.length; bar.append(i); }
  p.append(bar, ...groups.map(g => opens('day:' + g.key, 'tk op num', words('n', g.list.length), words('name', BY[g.key]))));
  for (const [i, g] of groups.entries()) p.querySelectorAll('[data-k^="day:"]')[i].querySelector('.name').prepend(el('i', 'c-' + g.key));
  return p;
}

const alarm = t => t.live === 'failed' && !t.repaired;
const finished = where => t => row(t, where, 'flat', words('name', t.title), words('sub', meta(t, alarm(t) ? '' : t.live_says)), alarm(t) && words('bd failed', t.live_says), where === 'failed' && t.live_said && words('why', ScreenLogic.seen(t.live_said)));

/* a list beside the page: its name and what stands in it; null when it has nothing (any more) */
function listed(id) {
  const [kind, key] = id.split(':'), v = view, note = text => el('p', 'mut', text);
  if (id === 'note') return v.said ? ['The autopilot’s own note', el('p', 'words', begun(L.plain(v.said)))] : null;
  if (id === 'mine') return v.checks.yours.length ? ['Only you can make these checks', note('Open one to read what to do.'), ...v.checks.yours.map(check)] : null;
  if (id === 'doing') return v.doing.length ? ['In progress', note(`${count(v.doing.length, 'task')}. ${L.stages(v.doing)[1]}`), ...v.doing.map(t => working(t, 'flat'))] : null;
  if (id === 'others') return v.others.length ? ['Can also start', note('In the planning file’s order. A new request of yours can go before them.'),
    ...v.others.map(t => row(t, 'next', 'flat', words('name', t.title), words('sub', meta(t, behind(t))), ScreenLogic.card(t, view) && words('why', ScreenLogic.card(t, view))))] : null;
  if (id === 'asks') return v.yours.length ? ['These wait for your word', note('Open one to read all of what it asks.'), ...v.yours.map(t => row(t, 'asks', 'flat', ...card(t, 'why')))] : null;
  if (id === 'failed') return v.failed.length ? ['Finished, but failed in the live app', note('The check in the live app failed after the task was done.'), ...v.failed.map(finished('failed')),
    ...(v.repaired.length ? [el('h3', '', 'Repaired since'), ...v.repaired.map(finished('failed'))] : [])] : null;
  if (kind === 'hold') { const g = v.groups.find(g => g.kind === key); return g ? ['Waits for: ' + FOR[key][0].toLowerCase() + FOR[key].slice(1), note(count(g.own, 'task') + (g.rows.length > g.own ? `, and ${g.rows.length - g.own} behind ${g.own > 1 ? 'them' : 'it'}` : '')), ...g.rows.map(link)] : null; }
  const g = v.checks.groups.find(g => g.key === key);
  return g ? ['Checks ' + BY[key][0].toLowerCase() + BY[key].slice(1), note(`${count(g.list.length, 'check')} the autopilot still has to make in the live app`), ...g.list.map(check)] : null;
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
  const failed = view.done.some(alarm);
  p.append(el('p', 'mut', (failed ? 'First those whose check in the live app failed, then the' : 'The') + ' planning file’s order, which is not the order they were finished in.'));
  const two = el('div', 'two');
  two.append(...view.done.slice(0, chosen.done).map(finished('done')));
  p.append(two);
  if (left > 0) p.append(keyed('more', button('all', `Show ${Math.min(40, left)} more of ${left}`, () => { chosen.done += 40; render(); })));
  return p;
}

/* ---------- one task ---------- */

function others(title, list, from) {
  const box = el('div', 'near');
  box.append(el('h3', '', title));
  for (const t of list) {
    const b = keyed('near:' + t.id, button('tk flat' + (t.state ? ' op' : ''), null, () => read(t.id, 'near:' + t.id)));
    b.disabled = !t.state;
    b.append(words('name', t.title ? L.plain(t.title) : 'Not in the planning file'), words('sub', [t.id, t.state && (t.state === 'waits' ? 'Waits' : L.stateName(t))].filter(Boolean).join(' · ')));
    box.append(b);
  }
  return box;
}

const toCheck = c => [el('h3', c.yours ? 'open-ask' : '', c.yours ? `Your check, ${c.id}` : `Live check ${c.id}`),
  el('p', 'words', c.check ? begun(L.plain(c.check)) : 'What to look at is not recorded.'), el('p', 'mut', c.due ? 'When: ' + L.plain(c.due) : 'When is not recorded.'), ...(c.moved && c.last ? [el('p', 'words', `Its last day was moved to ${L.dayName(c.last, L.dayOf(view.now))}.`)] : [])];

/* a line of the record: first what it says of this task, and the rest of it behind a press */
function said(h, id, i) {
  const m = ScreenLogic.mine(h.text, id), key = 'whole:' + i, all = !!reading.parts[key];
  if (!m.whole) return [words('', m.own)];
  const b = keyed('d:' + key, button('rest', all ? 'Show only what is about this task' : 'Show the whole entry', () => { reading.parts[key] = !all; redraw(); }));
  b.setAttribute('aria-expanded', all);
  return [...(m.about ? [words('sub', `From an entry that begins with ${m.about}`)] : []), words('', all ? m.whole : m.own), b];
}

/* what stands behind each press; `t` the page's row, `d` task.json, `r` the receipt, when there is one */
function part(id, t, d, r, say) {
  const wait = [el('p', 'mut', 'Reading…')], text = (title, words) => words ? [el('h3', '', title), el('p', 'words', begun(L.plain(words)))] : [];
  if (!d) return wait;
  const paper = Receipt.of({ now: view.now, open: reading.parts, render: redraw, known: id => view.all.some(t => t.id === id), read: id => read(id, 'led:' + id), visit: (href, key) => { reading.link = key; Shell.visit(href, { behind: true, state: { from: 'tasks' } }); } });
  const mine = t.why && t.why.kind === 'you', lost = reading.receipt && reading.receipt.error;
  const before = r && !r.begun;          // what was noted about it while nobody had begun it
  const why = mine || t.state === 'done' ? [] : text(t.state === 'waits' ? 'Why it waits' : 'What is recorded about its start', d.reason);
  if (id === 'story') return [...(t.state === 'waits' ? why : []), ...(r && !before ? paper.made(r) : []), ...text('How far it is, by its newest summary', say.whole.how), ...(r ? paper.asked(r, 5) : []),
    ...(t.state === 'waits' ? [] : why), ...text('Where it came from', d.origin), ...(t.state === 'done' ? [] : text('Its place in the order', d.note)), ...(before ? paper.made(r) : [])];
  if (id === 'yours') return [...d.checks.filter(c => c.yours).flatMap(toCheck), ...(mine ? [el('h3', 'open-ask', 'What it asks of you'), el('p', 'words', L.with_done(L.why(t, view.all, view.now), view.all, t.id))] : []),
    ...(d.decided.length ? [el('h3', '', 'What you decided'), ...paper.some('decided', d.decided, 5, paper.line)] : [])];
  if (id === 'proof') return lost ? [el('p', 'words', lost)] : [...(r ? [el('p', 'trust', Receipt.whole(say.trust)), ...paper.checks(r)] : reading.receipt === undefined ? wait : []), ...(t.live_says ? [el('p', 'mut', t.live_says + '.')] : []), ...d.checks.filter(c => !c.yours).flatMap(toCheck),
    ...(r && say.hand ? [paper.way('proof', 'Its receipt on the page Proof', 'proof?task=' + encodeURIComponent(t.id))] : [])];
  if (id === 'runs') return lost ? [el('p', 'words', lost)] : r ? [paper.total(r, 12)] : wait;
  if (id === 'around') {
    const way = t.state === 'waits' && L.way(view.all, t.id), further = ScreenLogic.further(t.id, view.all);
    return [...(d.waits_for.length ? [others(t.why && t.why.kind === 'turn' ? 'It comes after' : 'It needs', d.waits_for)] : []), ...(way ? [el('p', 'words', way)] : []), ...(d.holds.length ? [others('These wait for it', d.holds)] : []), ...(further.length ? [others('And these wait for those', further)] : [])];
  }
  return [...paper.some('record', d.history, 8, h => { const li = el('li'); li.append(el('strong', '', h.date ? L.dayName(h.date, L.dayOf(view.now)) : 'No date'), ...said(h, t.id, d.history.indexOf(h))); return li; }, 'record')];
}

/* the screen alone is drawn again, and what had the focus has it still */
function redraw() {
  const held = document.activeElement && document.activeElement.dataset.k;
  sheet();
  focusOn(held);
}

function sheet() {
  const root = shown(), on = !!reading;
  if (!on && root.hidden) return;
  if (on && reading.id && !view) return;                // come by its address: the plan is still on its way
  const is = on ? reading.id || reading.list : '', same = !root.hidden && root.dataset.id === is, scrolled = root.scrollTop;
  root.dataset.id = is;
  root.hidden = !on;
  Shell.over(on && shut, on && reading.id ? addressOf(reading.id) : '', 1, !!(on && reading.id));
  if (!on || reading.list) { Screen.clear(); root.textContent = ''; }
  if (!on) return;
  if (reading.list) {
    root.setAttribute('aria-label', 'List');
    const top = el('div', 'dtop'), [name, ...rest] = listed(reading.list) || ['Nothing here any more', el('p', 'mut', 'The planning file changed, or the filter leaves none.')];
    top.append(keyed('d:back', button('dx', 'Back to the tasks', () => shut())));
    root.append(top, el('h2', '', name), ...rest);
    root.scrollTop = same ? scrolled : reading.y || 0;
    return;
  }
  const t = view.all.find(t => t.id === reading.id), d = reading.data && !reading.data.error ? reading.data : null, got = reading.receipt, r = got && !got.error ? got : null;
  const under = reading.under, say = t && ScreenLogic.task(t, d, got || null, view), [before, after] = ScreenLogic.beside(t ? order(t.id) : [], reading.id), name = id => id && view.all.find(t => t.id === id).title;
  Screen.draw({ kind: 'Task', say, back: !under ? 'Back to the tasks' : under.list ? 'Back to the list' : `Back to ${under.id}`, shut, step: turn, before: name(before), after: name(after), place: t ? [order(t.id).indexOf(t.id) + 1, order(t.id).length] : null, open: reading.part, press: id => Screen.hold(id, () => { reading.part = reading.part === id ? null : id; redraw(); }),
    fill: id => part(id, t, d, r, say), error: `“${reading.id}” is not in the planning file.` });
  if (t && reading.data && reading.data.error) root.querySelector('.shead').append(el('p', 'mut', reading.data.error));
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
  Shell.asks(v.yours.length + v.checks.yours.length);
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
    if (v.yours.length || v.checks.yours.length) grid.append(yours());
    grid.append(top);
    if (v.elsewhere || !v.counts[chosen.what]) {
      const none = el('div', 'none', chosen.what === 'plan' ? 'No open task here.' : chosen.what === 'done' ? 'No finished task here.' : 'No task here was set aside.');
      if (v.elsewhere) none.append(' ', keyed('elsewhere', button('rest', `See the ${v.counts[v.elsewhere]} ${LISTS[v.elsewhere]}`, () => show(v.elsewhere))));
      grid.append(none);
    } else if (chosen.what === 'plan') {
      grid.append(queue());
      if (v.checks.count || (v.failed.length && !v.filtered)) grid.append(checks()); else grid.classList.add('lone');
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
  Shell.asks(null);
  Screen.clear();
  arrived = false;
  tip(null);
}

function open(was) {
  leave();
  // the task that Cost chose when it was opened from here goes again
  const { story, open: left, row, ...rest } = was || {}, asked = own();
  if (was) { Object.assign(chosen, rest); filter.story = story; }
  else Object.assign(chosen, { what: 'plan', done: DONE });
  arrived = !!was;
  if (!plan) {
    $('#page').textContent = '';
    Shell.waiting();
  }
  if (asked) {
    const loaded = load();
    return Promise.all([loaded, again({ ...(left && left.id === asked ? left : { id: asked }), ...(row && { link: row }) }, loaded)]);
  }
  if (left && left.list) again(left); else if (plan) render();
  focusOn(row);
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
    if (reading && reading.data) fill(reading);          // the task that is open is of the plan before this one
  } catch (error) {
    if (mine !== reads) return;
    render();
    Shell.unread(error, plan && plan.now, 'plan');
    if (!plan) { Shell.headline('The plan cannot be shown.'); filters.hide(); }
  }
}

Screen.turned(() => reading && redraw());       // what is open may be another page's
Shell.page('tasks', { open, close: leave, changed: () => { chosen.done = DONE; render(); }, tick: load, key: e => Screen.key(e),
  kept: left => ({ ...chosen, story: filter.story, open: left === 'under' ? reading && reading.under : left ? opened() : null, row: left === 'under' && reading ? reading.from : null }) });
})();
