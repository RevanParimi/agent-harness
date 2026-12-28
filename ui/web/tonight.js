/* The Tonight page. It draws what logic.js worked out from night.json, with the parts of parts.js,
   inside the shell (shell.js). Everything from the log is put on the page as text, never as HTML. */
(function () {
'use strict';
const { hm, dur, barOf, BUDGET } = Logic;
const { $, el, svg, button, badge, spark, tile, stepFor, money, count, ist, RESULT, MARK, NAMES, colour, nameOf, paint } = Parts;
const { filters } = Shell, { filter } = filters;       // the filter is the whole app's
const ALL = '*';
const NAMED = 6;                           // task names listed under the headline, per group
const NAMED_PHONE = 2;                     // more than these are one line on a phone, which opens them

/* what the viewer chose; it survives the reload every minute */
const chosen = { measure: 'ctx', by: 'work', sort: 'late', allSessions: false, allQuestions: false, tasks: null, open: null };      // tasks: a phone's sheet of them, ALL or the name of one
let data = null, view = null, drawChart = null, opener = null;

const taskName = s => s.story || 'Task not recorded';
const sessionName = s => s.step ? `${taskName(s)}, ${s.step}` : taskName(s);
const titleOf = story => (story && view.titles[story]) || null;       // the plan's name for a task; null: it has none, or is not known yet
/* a task by its title with the id small after it, or by its id alone; `more` goes with the id */
const called = (story, id = story) => Parts.called(titleOf(story), id);
/* "Review by Opus", or what of it the log holds */
const whoDid = s => {
  const model = s.model === 'unknown' ? '' : nameOf('model', s.model);
  if (s.work !== 'unknown') return NAMES.work[s.work] + (model ? ' by ' + model : '');
  return model ? `${model}, kind of work not recorded` : 'Kind of work not recorded';
};
const CLOSED = { settled: 'settled', again: 'asked again' };
const closed = s => s.result === 'you' && CLOSED[s.asks];       // what became of its question
const badgeOf = s => closed(s) ? el('span', 'bd', `${RESULT.you} · ${closed(s)}`) : badge(s.result);
const marked = s => !closed(s) && MARK[s.result];
const askedWhen = q => 'asked ' + ist(q.asked_at, { weekday: 'short', hour: '2-digit', minute: '2-digit' })
  + (q.since ? ` · ${count(q.since, 'session')} ${q.since === 1 ? 'has' : 'have'} run since` : '');

/* a choice that redraws the page */
const segmented = (options, current, pick, label) => Parts.segmented(options, current, key => { pick(key); render(); }, label);

function tip(session, x, y) {
  if (!session) { Parts.tip(null); return; }
  const parts = [hm(session.t0), Logic.ranFor(session), (RESULT[session.result] || session.result).toLowerCase()];
  if (session.cost != null) parts.push(Logic.costText(session) + (session.part ? ' in these hours' : ''));
  if (session.peak != null) parts.push(session.peak + 'K context');
  const title = titleOf(session.story);
  Parts.tip(title || sessionName(session), (title ? sessionName(session) + ' · ' : '') + parts.join(', '), x, y);
}

/* ---------- one session in detail ---------- */

/* `from` is the data-k of the button that opened it, so that closing gives the focus back */
function openSession(id, from) {
  if (from || !chosen.open) opener = from || null;
  chosen.open = id;
  tip(null);
  render();
  const back = $('#detail .dx');
  if (back) back.focus({ preventScroll: true });
}

const focusOn = k => { const e = document.querySelector(`[data-k="${CSS.escape(k)}"]`) || $('#detail .dx'); if (e) e.focus({ preventScroll: true }); };

/* one step back: from a session to the tasks it was opened from, from one task's sessions to all tasks, and at last to the page.
   `all` is true: to the page at once */
function closeSession(all) {
  if (all !== true && chosen.tasks && (chosen.open || chosen.tasks !== ALL)) {
    const was = view.all.find(s => s.id === chosen.open);
    const to = chosen.tasks === ALL ? 'task:' + (was && was.story) : was ? 'in:' + was.id : 'task:' + chosen.tasks;
    if (chosen.open) chosen.open = null; else chosen.tasks = ALL;
    render();
    focusOn(to);
    return;
  }
  chosen.open = null;
  if (Shell.phone()) chosen.allQuestions = false;        // there the questions lie in the same sheet
  chosen.tasks = null;
  render();
  const again = opener && document.querySelector(`[data-k="${CSS.escape(opener)}"]`);
  if (again) again.focus({ preventScroll: true });
  opener = null;
}

/* the sessions of one task, in the order they ran */
const own = story => view.all.filter(s => s.story === story).sort((a, b) => a.t0 - b.t0);

/* the session before or after the open one: of the night, or only of the task whose list it was opened from. null: there is none */
function beside(k) {
  if (!chosen.tasks || chosen.tasks === ALL) return Logic.step(view, chosen.open, k);
  const its = own(chosen.tasks), next = its[its.findIndex(s => s.id === chosen.open) + k];
  return next ? next.id : null;
}

function stepSession(k) {
  const next = beside(k);
  if (!next) return;
  chosen.open = next;
  render();
}

function detail() {
  const root = $('#detail'), s = view.all.find(x => x.id === chosen.open);
  const asks = !s && chosen.allQuestions && view.questions.length && Shell.phone(), tasks = !s && !asks && chosen.tasks && Shell.phone() && namesInFull();
  const id = s ? s.id : asks ? 'asks' : tasks ? 'tasks:' + chosen.tasks : '';
  const same = root.dataset.id === id, scrolled = root.scrollTop;
  root.textContent = '';
  root.hidden = !id;
  const within = !Shell.phone() || (!s && !tasks) ? null : chosen.tasks;
  Shell.over(id && closeSession, '', !within ? 1 : (within === ALL ? 1 : 2) + (s ? 1 : 0));
  root.dataset.id = id;
  root.classList.toggle('whole', !!s);                   // on a phone one session fills the screen; a few questions or names are a sheet
  root.setAttribute('aria-label', asks ? 'Questions' : tasks ? 'Tasks' : 'Session');
  if (!s) chosen.open = null;
  chosen.tasks = within;
  if (!id) return;
  const top = el('div', 'dtop');
  const from = chosen.tasks === ALL ? s : chosen.tasks;       // what lies under it in the sheet
  const back = button('dx', !from ? 'Back to the night' : s && chosen.tasks !== ALL ? 'Back to the task' : 'Back to the tasks', closeSession);
  if (asks || tasks) {
    back.dataset.k = 'd:back';
    top.append(back);
    const h = el('h2');
    h.append(...(asks ? ['Needs you'] : chosen.tasks === ALL ? [count(view.done.length + view.notDone.length, 'task')] : called(chosen.tasks)));
    root.append(top, h, ...(asks ? [...questionsInFull().children] : tasks));
    root.scrollTop = same ? scrolled : 0;
    return;
  }
  const before = button('dn', '‹', () => stepSession(-1)), after = button('dn', '›', () => stepSession(1));
  before.setAttribute('aria-label', 'Earlier session');
  after.setAttribute('aria-label', 'Later session');
  back.dataset.k = 'd:back';
  before.dataset.k = 'd:before';
  after.dataset.k = 'd:after';
  before.disabled = !beside(-1);
  after.disabled = !beside(1);
  top.append(back, before, after);
  const result = el('p');
  result.append(badgeOf(s));
  const when = s.result === 'running' ? `since ${hm(s.t0)}` : `${hm(s.t0)} to ${hm(s.endAt)}`;
  const name = el('h2');
  name.append(...called(s.story, sessionName(s)));
  root.append(top, result, name, el('p', 'mut', `${whoDid(s)}, ${when}${s.paused ? `, ${dur(s.paused)} of it paused for the usage limit` : ''}`));
  if (s.toOpus) root.append(el('p', 'mut', 'The work needed Opus, so it was handed to the next session.'));

  const figures = el('dl', 'dnum');
  for (const [value, name] of [
    [dur(s.worked), s.result === 'running' ? 'so far' : 'worked'],
    [s.cost != null ? money(s.cost) : s.result === 'running' ? 'Not yet' : 'Not recorded', 'at API prices'],
    [s.peak != null ? s.peak + 'K' : 'Not recorded', 'highest context'],
    [s.tools != null ? String(s.tools) : 'Not recorded', 'tool calls'],
  ]) {
    const d = el('div'), dd = el('dd', value.startsWith('Not') ? 'no' : '', value);
    d.append(dd, el('dt', '', name));
    figures.append(d);
  }
  root.append(figures);

  const list = (title, items) => {
    const ul = el('ul');
    for (const item of items) ul.append(el('li', '', item));
    root.append(el('h3', '', title), ul);
  };
  for (const q of view.questions.filter(q => q.id === s.id)) list('Needs you', q.items);
  if (s.did.length) list(s.result === 'running' ? 'So far' : 'What it did', s.did);
  else root.append(el('p', 'mut', 'No summary was recorded for this session.'));

  const whole = button('dall', 'See what filled it', () => Shell.visit('sessions?session=' + encodeURIComponent(s.id), { state: { from: 'tonight' } }));
  whole.dataset.k = 'd:whole';
  if (s.peak != null) root.append(whole);
  if (view.reach[s.story]) root.append(receipt(s.story, 'dall', `${view.reach[s.story]}: see its receipt`));

  const siblings = view.all.filter(x => s.story && x.story === s.story).length;
  if (siblings > 1 && filter.story !== s.story && chosen.tasks !== s.story) {
    const all = button('dall', `Show all ${siblings} sessions of this task`, () => {
      if (Shell.phone()) { into({ open: null, tasks: s.story, allQuestions: false }); return; }       // there they are a sheet, not a filter on the page behind it
      filters.clear();
      filter.story = s.story;
      chosen.allSessions = true;
      chosen.tasks = null;
      closeSession();
    });
    all.dataset.k = 'd:all';
    root.append(all);
  }
  root.scrollTop = same ? scrolled : 0;
}

/* how far out a task is, and the way to all that shows it */
function receipt(story, look, text) {
  const b = button(look, text, () => Shell.visit('proof?task=' + encodeURIComponent(story), { state: { from: 'tonight' } }));
  b.dataset.k = 'receipt:' + story;
  return b;
}

/* ---------- the page ---------- */

/* what waits from any night, with the way to it: always there, or a night without a question would read as "nothing to do" */
function stillOpen() {
  if (!view.still) return '';
  const p = el('p', 'still'), way = (k, text, to) => { const b = button('quiet', text, () => Shell.visit(to, { state: { from: 'tonight' } })); b.dataset.k = 'still:' + k; return b; };
  p.append(el('span', '', 'Still open:'));
  if (view.still.plan) p.append(way('plan', view.still.plan, 'tasks'));
  if (view.still.recent) p.append(way('recent', view.still.recent, 'decisions'));
  return p;
}

function needsYou() {
  const q = view.questions, p = el('section', 'p' + (q.length ? '' : ' calm'));
  p.id = 'you';
  p.append(el('p', 'mut', 'Needs you'));
  // a chat's questions are not the autopilot's: they are on Decisions, with the day after the night
  const others = view.elsewhere ? button('quiet', `${count(view.elsewhere, 'question')} from other sessions`, () => Shell.visit('decisions?night=' + view.night, { state: { from: 'tonight', list: 'asks' } })) : '';
  if (others) others.dataset.k = 'elsewhere';
  if (!q.length) {
    p.append(el('p', 't', others ? 'The autopilot asks nothing new' : 'Nothing new needs you'), el('p', 'mut', others ? `${view.elsewhere > 1 ? 'Others have' : 'One other has'} no answer on record.` : 'No question from this night is open.' + (view.open ? '' : ' Earlier nights are not counted.')), others, stillOpen());
    return p;
  }
  const open = chosen.allQuestions && !Shell.phone();
  p.append(el('p', 't', `${q.length} ${Logic.questionsSay(view)}`));
  const by = el('p', 'mut');
  by.append(...called(q[0].story), ' · ' + askedWhen(q[0]));
  p.append(el('p', 'mut clamp', q[0].items[0]), by);
  const b = button('', open ? 'Show less' : q.length === 1 ? 'Read it' : 'Read them', () => {
    chosen.allQuestions = !open;
    if (Shell.phone()) opener = 'questions';
    render();
    if (Shell.phone()) $('#detail .dx').focus({ preventScroll: true });
  });
  b.dataset.k = 'questions';
  b.setAttribute('aria-expanded', open);
  p.append(b, others, stillOpen());
  return p;
}

/* every question in full, in a row of its own above the grid, so nothing below it moves */
function questionsInFull() {
  const box = el('section');
  box.id = 'asks';
  box.setAttribute('aria-label', 'Every question in full');
  for (const one of view.questions) {
    const d = el('div', 'q'), head = el('p'), ul = el('ul');
    const name = el('strong');
    name.append(...called(one.story));
    head.append(name, ' ', ...(one.optional ? [el('span', 'bd', 'Optional')] : []), el('span', 'mut', ' ' + askedWhen(one)));
    for (const item of one.items) ul.append(el('li', '', item));
    d.append(head, ul);
    if (view.all.some(s => s.id === one.id)) {
      const go = button('go', 'Open the session', () => openSession(one.id, Shell.phone() ? 'questions' : `open:ask:${one.id}`));
      go.dataset.k = `open:ask:${one.id}`;
      d.append(go);
    }
    box.append(d);
  }
  return box;
}

function failed() {
  const f = view.failed, p = el('section', 'p' + (f.length ? '' : ' calm'));
  p.id = 'bad';
  if (!f.length) {
    p.append(el('h2', '', 'No session failed'), el('p', 'mut', view.runningAll ? count(view.runningAll, 'session') + ' still running.' : 'Every session ended on its own.'));
    return p;
  }
  const s = f[0], r = el('div', 'r');
  r.append(badge('failed'), `${hm(s.t0)} to ${hm(s.endAt)}`);
  p.append(r, opens('strong', s, 'bad'), el('p', 'mut clamp', s.note || 'No note was recorded.'));
  if (f.length > 1) {
    const rest = button('rest', `and ${f.length - 1} more`, e => {
      e.stopPropagation();                        // the card around it opens the first one
      filters.clear();
      filter.result = ['failed'];
      chosen.allSessions = true;
      render();
    });
    rest.dataset.k = 'bad:rest';
    p.append(rest);
  }
  p.classList.add('tap');
  p.onclick = () => openSession(s.id, `open:bad:${s.id}`);
  return p;
}

/* a session's name as a button, so the keyboard can open it too (the click reaches the card around it) */
function opens(tag, s, where) {
  const [name, id] = called(s.story, sessionName(s)), title = el(tag), b = button('open', null, null);
  b.append(name);
  b.dataset.k = `open:${where}:${s.id}`;
  title.append(b, id || '');
  return title;
}

function costTile() {
  const left = [];
  if (view.running) left.push(`${view.running} running, not counted yet`);
  if (view.uncosted) left.push(`${view.uncosted} with no cost recorded`);
  return tile('Cost', money(view.cost), ['at API prices', ...left].join('; '), spark(view.costLine, 'cost-line'));
}

function contextTile() {
  const sub = view.highest == null ? 'no session recorded it'
    : view.over ? `${view.over} over the ${BUDGET}K budget` : 'all within budget';
  return tile('Highest context', view.highest == null ? 'None' : view.highest + 'K', sub, spark(view.contextLine, 'context-line'));
}

function rings() {
  const r = view.rings, rv = view.reviews;
  const rows = [
    [r.finished, view.tasks ? `${view.finished} of ${count(view.tasks, 'task')} finished${view.going ? ' so far' : ' by morning'}` : view.filtered ? 'no task in view' : 'no task recorded', '#12A594', '#3CC8AE'],
    [r.working, view.narrowed ? `of ${hm(view.a)} to ${view.going && view.b > view.elapsed ? 'now' : hm(view.b)} spent working` : view.going ? 'of the night so far spent working' : 'of the night spent working', '#6D44C9', '#9A6FE8'],
    [r.accepted, rv.judged ? `${rv.accepted} of ${count(rv.judged, 'review')} accepted` : 'no review gave a verdict', '#2E86C1', '#62B4E6'],
  ];
  const box = el('section', 'p');
  box.id = 'rings';
  const v = svg('svg', { viewBox: '0 0 170 320', 'aria-hidden': 'true' }, box), defs = svg('defs', {}, v);
  const dl = el('dl');
  rows.forEach(([share, text, dark, light], i) => {
    const radius = 132 - i * 31;
    const arc = (f, attrs) => {
      const t = -Math.PI / 2 + Math.PI * f;
      svg('path', { d: `M20 ${160 - radius}A${radius} ${radius} 0 0 1 ${20 + Math.cos(t) * radius} ${160 + Math.sin(t) * radius}`, fill: 'none', 'stroke-width': 17, 'stroke-linecap': 'round', ...attrs }, v);
    };
    const g = svg('linearGradient', { id: 'ring' + i, x1: 0, y1: 0, x2: 0, y2: 1 }, defs);
    svg('stop', { 'stop-color': light }, g);
    svg('stop', { offset: 1, 'stop-color': dark }, g);
    arc(1, { stroke: '#ECE7F7' });
    if (share > 0) arc(Math.max(.01, share), { stroke: `url(#ring${i})` });
    const row = el('div'), dd = el('dd'), dot = el('i');
    dot.style.background = dark;
    dd.append(dot, share == null ? 'None' : Math.round(share * 100) + '%');
    row.append(dd, el('dt', '', text));
    dl.append(row);
  });
  box.append(dl);
  return box;
}

const MEASURE = {
  ctx: { name: 'Context', lead: 'One bar per session. Taller means more context used, wider means longer.', write: v => Math.round(v) + 'K', axis: v => v ? v + 'K' : '0' },
  cost: { name: 'Cost', lead: 'One bar per session. Taller means it cost more, wider means longer.', write: money, axis: v => '$' + v },
  tools: { name: 'Tool calls', lead: 'One bar per session. Taller means more tool calls, wider means longer.', write: v => String(v), axis: v => String(v) },
};

function chartPanel() {
  const p = el('section', 'p');
  p.id = 'line';
  const head = el('div', 'ph');
  const names = Object.fromEntries(Object.entries(MEASURE).map(([k, m]) => [k, m.name]));
  head.append(el('h2', '', 'Through the night'), segmented(names, chosen.measure, k => chosen.measure = k, 'Bar height'));
  const canvas = el('canvas');
  canvas.setAttribute('role', 'img');
  canvas.setAttribute('aria-label', `${count(view.sessions.length, 'session')} through the night. Each one is listed under Sessions, where it opens.`);
  const key = el('div', 'key');
  for (const k of [...new Set(view.sessions.map(s => s[chosen.by]))]) {
    const item = el('span'), mark = el('i');
    mark.style.background = chosen.by === 'result' ? paint(k) : colour(chosen.by, k);
    item.append(mark, nameOf(chosen.by, k));
    key.append(item);
  }
  if (view.pushes.length) key.append(el('span', '', '↑ Pushed, with its commits'));
  if (view.limits.some(l => l.end > view.a && l.start < view.b)) {
    const item = el('span');
    item.append(el('i', 'pause'), 'Paused for a usage limit');
    key.append(item);
  }
  const budgetKey = el('span', 'bkey', `Budget ${BUDGET}K`);     // shown when the chart has no room for it
  budgetKey.hidden = true;
  key.append(budgetKey);
  const by = el('span', 'cby');
  by.append(el('span', 'mut', 'Colour by'), segmented({ work: 'Work', result: 'Result', model: 'Model' }, chosen.by, k => chosen.by = k, 'Colour by'));
  key.append(by);
  const lost = view.sessions.filter(s => barOf(s, chosen.measure).kind === 'none').length;
  const why = view.narrowed ? 'no figure for these hours' : 'no figure recorded';
  const lead = MEASURE[chosen.measure].lead + (lost ? ` ${count(lost, 'session')} with ${why}: no bar.` : '');
  p.append(head, el('p', 'mut lead', lead), canvas, key);
  drawChart = () => chart(canvas, budgetKey);
  return p;
}

function chart(canvas, budgetKey) {
  const W = canvas.clientWidth, H = canvas.clientHeight, ratio = Math.min(2, devicePixelRatio || 1), g = canvas.getContext('2d');
  const m = MEASURE[chosen.measure], from = view.a, to = view.b;
  // under the baseline: a band for the pushes, then the hours
  const small = W < 480, left = 46, right = 6, top = 34, base = H - 46;
  const X = t => left + (t - from) / (to - from) * (W - left - right);
  const of = s => barOf(s, chosen.measure).value;
  const drawn = view.bars.filter(s => barOf(s, chosen.measure).kind !== 'none');
  const lit = drawn.filter(s => s.hit);
  // the scale is the whole night's, so a filter never makes a small bar look tall
  const known = view.all.map(of).filter(v => v != null);
  const highest = Math.max(...known, chosen.measure === 'ctx' ? BUDGET + 20 : 0, chosen.measure === 'cost' ? .5 : 1);
  const step = stepFor(highest), max = Math.ceil(highest / step) * step;
  const Y = f => base - f * (base - top);
  const box = s => {
    const a = X(s.from), b = X(s.to), w = Math.max(small ? 4 : 6, b - a - (small ? 1.5 : 3));
    return [Math.min(W - right - w, a + Math.max(0, (b - a - w) / 2)), w];
  };
  // a running session with no figure yet shows as a short hollow bar
  const height = s => { const v = of(s); return v == null ? 18 : Math.max(3, v / max * (base - top)); };
  const best = lit.filter(s => of(s) != null).reduce((a, s) => !a || of(s) > of(a) ? s : a, null);
  const picked = lit.find(s => s.id === chosen.open) || null;
  let hover = null;
  const shape = (x, y, w, h) => {
    const r = Math.min(w / 2, 8, h);
    g.beginPath();
    g.roundRect(x, y, w, h, [r, r, Math.min(3, r), Math.min(3, r)]);
  };

  function draw() {
    g.setTransform(ratio, 0, 0, ratio, 0, 0);
    g.clearRect(0, 0, W, H);
    g.font = '400 13px F, system-ui, sans-serif';
    g.textBaseline = 'middle';
    // a night still going: what is right of the last reading has not happened yet
    const now = view.readAt != null && view.readAt >= from && view.readAt < to ? X(view.readAt) : null;
    if (now != null) { g.fillStyle = '#FAF9FD'; g.fillRect(now, top, W - right - now, base - top); }
    for (let i = 0; i * step <= max + .001; i++) {
      const v = +(i * step).toFixed(2), y = Y(v / max);
      g.strokeStyle = v ? '#EEEBF5' : '#CFC9DF';
      g.lineWidth = 1;
      g.beginPath(); g.moveTo(left, y); g.lineTo(W - right, y); g.stroke();
      g.fillStyle = '#655F80'; g.textAlign = 'right';
      g.fillText(m.axis(v), left - 9, y);
    }
    g.fillStyle = '#655F80'; g.textAlign = 'left';
    let edge = -99;
    const length = to - from, every = Logic.hoursApart(length, W - left - right, g.measureText('00:00').width);
    for (let t = Math.ceil(from / every) * every; t <= to; t += every) {
      const w = g.measureText(hm(t)).width, x = Math.max(left - 4, Math.min(W - w - 2, X(t) - w / 2));
      if (x < edge + 10) continue;
      edge = x + w;
      g.fillText(hm(t), x, H - 10);
    }
    const focus = hover || picked;
    // the peak's figure (or the pointed one's), measured first so that nothing else is written over it
    const labelled = focus ? lit.find(s => s.id === focus.id) : best;
    let tag = null;
    if (labelled && of(labelled) != null) {
      const [x, w] = box(labelled), text = m.write(of(labelled));
      const y = Math.max(12, base - height(labelled) - (marked(labelled) && !focus ? 35 : 17));
      g.font = '600 14px F, system-ui, sans-serif';
      const tw = g.measureText(text).width + 18, cx = Math.max(left + tw / 2, Math.min(W - right - tw / 2, x + w / 2));
      g.font = '400 13px F, system-ui, sans-serif';
      tag = { text, y, tw, cx, area: [cx - tw / 2, y - 12, cx + tw / 2, y + 12] };
    }
    const clear = (a, b) => !tag || tag.area[1] > 22 || b < tag.area[0] || a > tag.area[2];     // along the top edge
    const written = [];                                   // what is already along the top edge, [from, to]
    const above = (text, x) => {
      const w = g.measureText(text).width, a = Math.max(left, Math.min(W - right - w, x));
      if (!clear(a, a + w) || written.some(([l, r]) => a < r + 8 && a + w > l - 8)) return;
      written.push([a, a + w]);
      g.fillStyle = '#655F80'; g.textAlign = 'left';
      g.fillText(text, a, 12);
    };
    if (now != null) {
      g.setLineDash([3, 4]); g.strokeStyle = '#655F80'; g.lineWidth = 1.2;
      g.beginPath(); g.moveTo(now, 22); g.lineTo(now, base); g.stroke(); g.setLineDash([]);
      const text = 'Log read ' + hm(view.readAt), w = g.measureText(text).width;
      above(text, now + 6 + w <= W - right ? now + 6 : now - 6 - w);
    }
    const shown = view.pushes.map(push => ({ commits: String(push.commits), at: (push.start + push.end) / 2 }))
      .filter(push => push.at >= from && push.at <= to).sort((p, q) => p.at - q.at);
    const room = Logic.roomFor(shown.map(push => [X(push.at), g.measureText(push.commits).width]));
    shown.forEach((push, i) => {
      const x = X(push.at);
      g.strokeStyle = '#8E86A8'; g.lineWidth = 1.6; g.lineCap = 'round';
      g.beginPath(); g.moveTo(x, base + 18); g.lineTo(x, base + 6); g.moveTo(x - 4, base + 10); g.lineTo(x, base + 6); g.lineTo(x + 4, base + 10); g.stroke();
      if (!room[i]) return;                              // two counts would run together
      g.fillStyle = '#655F80'; g.textAlign = 'left';
      g.fillText(push.commits, x + 6, base + 13);
    });
    for (const s of drawn) {
      const [x, w] = box(s), h = height(s), y = base - h;
      const c = chosen.by === 'result' ? colour('result', s.result) : colour(chosen.by, s[chosen.by]);
      g.globalAlpha = !s.hit ? .12 : focus && focus.id !== s.id ? .34 : 1;
      shape(x, y, w, h);
      g.fillStyle = '#fff'; g.fill();
      if (s.result === 'running') {
        g.setLineDash([3, 3]); g.strokeStyle = '#655F80'; g.lineWidth = 1.5; g.stroke(); g.setLineDash([]);
      } else {
        const shade = g.createLinearGradient(0, y, 0, base);
        shade.addColorStop(0, c); shade.addColorStop(1, c + 'A6');
        g.fillStyle = shade; g.fill();
      }
      if (chosen.measure === 'ctx' && s.result !== 'running' && s.peak > BUDGET) {
        g.save(); shape(x, y, w, h); g.clip();
        g.fillStyle = '#D2334C'; g.fillRect(x, y, w, Y(BUDGET / max) - y - 1);
        g.fillStyle = '#fff'; g.fillRect(x, Y(BUDGET / max) - 1, w, 2);
        g.restore();
      }
      g.globalAlpha = 1;
    }
    // over the bars: a session stays open through a pause, and nobody works in it. Its outline still shows that it was open
    const quiet = [];
    for (const pause of view.limits) {
      const a = X(Math.max(from, pause.start)), b = X(Math.min(to, pause.end));
      if (b - a < 4) continue;
      g.fillStyle = 'rgba(245,242,251,.86)';
      g.beginPath(); g.rect(a, top, b - a, base - top); g.fill();
      if (b - a > 58) {
        let y = chosen.measure === 'ctx' ? (Y(BUDGET / max) + base) / 2 : (top + base) / 2;        // clear of the budget's line
        if (tag && tag.area[0] < (a + b) / 2 + 34 && tag.area[2] > (a + b) / 2 - 34 && Math.abs(tag.y - y) < 34) y = tag.y < y ? tag.y + 36 : tag.y - 36;
        g.fillStyle = '#4A4466'; g.textAlign = 'center';
        g.fillText('Paused', (a + b) / 2, y - 9);
        g.fillText(dur(pause.end - pause.start), (a + b) / 2, y + 9);
        quiet.push([(a + b) / 2 - 34, y - 18, (a + b) / 2 + 34, y + 18]);
      } else {
        const text = 'Paused ' + dur(pause.end - pause.start);
        above(text, (a + b) / 2 - g.measureText(text).width / 2);
      }
    }
    for (const s of drawn) {
      const [x, w] = box(s), y = base - height(s);
      g.globalAlpha = focus && focus.id !== s.id ? .34 : 1;
      if (s.hit && marked(s) && !(focus && focus.id === s.id)) {
        const cx = x + w / 2, cy = y - 13;
        g.beginPath(); g.arc(cx, cy, 9, 0, 7);
        g.fillStyle = s.result === 'you' ? '#FFD257' : '#D2334C'; g.fill();
        g.fillStyle = s.result === 'you' ? '#2B2000' : '#fff';
        g.font = '700 13px F, system-ui, sans-serif'; g.textAlign = 'center';
        g.fillText(MARK[s.result], cx, cy + .5);
        g.font = '400 13px F, system-ui, sans-serif';
      }
      g.globalAlpha = 1;
    }
    if (chosen.measure === 'ctx') {
      g.setLineDash([4, 5]); g.strokeStyle = '#D2334C'; g.lineWidth = 1.2;
      g.beginPath(); g.moveTo(left, Y(BUDGET / max)); g.lineTo(W - right, Y(BUDGET / max)); g.stroke(); g.setLineDash([]);
      g.font = '500 13px F, system-ui, sans-serif';
      const text = `Budget ${BUDGET}K`, w = g.measureText(text).width, y = Y(BUDGET / max) - 11;
      const taken = [...quiet, ...(tag ? [tag.area] : [])];
      for (const s of drawn) {
        const [x, wide] = box(s), tip = base - height(s);
        taken.push([x, tip, x + wide, base]);
        if (s.hit && marked(s)) taken.push([x + wide / 2 - 9, tip - 22, x + wide / 2 + 9, tip - 4]);
      }
      const spot = Logic.labelSpot(taken, left, W - right, y, w);
      budgetKey.hidden = !!spot;
      if (spot) {
        const x = spot === 'right' ? W - right - w : left + 6;
        g.textAlign = 'left'; g.strokeStyle = '#fff'; g.lineWidth = 6; g.lineJoin = 'round';
        g.strokeText(text, x, y);
        g.fillStyle = '#A81F37';
        g.fillText(text, x, y);
      }
    }
    if (tag) {
      const { text, y, tw, cx } = tag;
      g.font = '600 14px F, system-ui, sans-serif';
      g.textAlign = 'center';
      if (focus) {
        g.fillStyle = '#1D1738'; g.beginPath(); g.roundRect(cx - tw / 2, y - 12, tw, 24, 7); g.fill();
        g.fillStyle = '#fff';
      } else {
        g.strokeStyle = '#fff'; g.lineWidth = 6; g.lineJoin = 'round'; g.strokeText(text, cx, y + .5);
        g.fillStyle = '#1D1738';
      }
      g.fillText(text, cx, y + .5);
    }
  }

  canvas.width = W * ratio;
  canvas.height = H * ratio;
  const under = e => {
    const x = e.clientX - canvas.getBoundingClientRect().left;
    return [...lit].reverse().find(s => { const [a, w] = box(s); return x >= a - 2 && x <= a + w + 2; }) || null;
  };
  canvas.onpointermove = e => {
    const s = under(e);
    canvas.style.cursor = s ? 'pointer' : 'default';
    if (s && e.pointerType === 'mouse') {
      const r = canvas.getBoundingClientRect(), [x, w] = box(s);
      tip(s, r.left + x + w - 4, r.top + Math.max(base - height(s), 90));
    } else tip(null);
    if (s !== hover) { hover = s; draw(); }
  };
  canvas.onpointerleave = () => { hover = null; tip(null); draw(); };
  canvas.onclick = e => { const s = under(e); if (s) openSession(s.id); };
  draw();
}

function sessionList() {
  const all = view.sessions;
  const box = el('section');
  box.id = 'late';
  const head = el('div', 'ph');
  head.append(el('h2', '', count(all.length, 'session')), segmented({ late: 'Latest', cost: 'Costliest' }, chosen.sort, k => chosen.sort = k, 'Order'));
  const strip = el('div', 'segs'), legend = el('ul', 'legend');
  strip.setAttribute('aria-hidden', 'true');
  for (const k in RESULT) {
    const n = all.filter(s => s.result === k).length;
    if (!n) continue;
    const part = el('i'), li = el('li'), dot = el('i');
    part.style.flex = n;
    part.style.background = paint(k);
    dot.style.background = paint(k);
    strip.append(part);
    li.append(dot, `${n} ${RESULT[k].toLowerCase()}`);
    legend.append(li);
  }
  box.append(head, strip, legend);
  if (!all.length) box.append(el('p', 'none', 'No session matches. Clear a filter to see them.'));
  const sorted = [...all].sort((a, b) => chosen.sort === 'late' ? b.t0 - a.t0 : (b.cost || 0) - (a.cost || 0));
  for (const s of chosen.allSessions ? sorted : sorted.slice(0, 2)) {
    const card = el('article', 's tap' + (chosen.open === s.id ? ' sel' : ''));
    card.style.setProperty('--c', paint(s.result));
    card.onclick = () => openSession(s.id, `open:card:${s.id}`);
    const row = el('div', 'r');
    row.append(badgeOf(s), `${hm(s.t0)}, ${Logic.ranFor(s)}`, el('em', '', Logic.costText(s) || (s.result === 'running' ? '' : 'cost not recorded')));
    card.append(row, opens('strong', s, 'card'));
    if (s.note) card.append(el('p', 'note clamp', s.note));
    card.append(el('div', 'r', whoDid(s)));
    box.append(card);
  }
  if (all.length > 2) {
    const more = button('all', chosen.allSessions ? 'Show fewer' : `See all ${all.length}`, () => { chosen.allSessions = !chosen.allSessions; render(); });
    more.dataset.k = 'sessions';
    more.setAttribute('aria-expanded', chosen.allSessions);
    box.append(more);
  }
  return box;
}

/* which tasks, by name: each one shows its sessions */
const groups = () => [['Finished', view.done], ['Not finished', view.notDone]];

/* A phone's sheet: every task of the night with what its newest session says it did. A tap opens its session, or lists them when it has
   more than one. null: there is none */
const into = to => { Object.assign(chosen, to); render(); $('#detail .dx').focus({ preventScroll: true }); };
function namesInFull() {
  const row = (k, act, name, did, sub) => {
    const b = button('tk', null, act);
    b.dataset.k = k;
    const n = el('span', 'name');
    n.append(...[].concat(name));
    b.append(n, ...(did ? [el('span', 'told2', did)] : []), el('span', 'sub', sub));
    return b;
  };
  const its = chosen.tasks === ALL ? [] : own(chosen.tasks);
  if (its.length) return its.map(s => row('in:' + s.id, () => into({ open: s.id }), s.step || 'Session', s.did[0], `${RESULT[s.result] || s.result}, ${hm(s.t0)}${s.result === 'running' ? '' : ` to ${hm(s.endAt)}`}`));
  chosen.tasks = ALL;                                    // the task is not in view any more
  const all = [];
  for (const [title, list] of groups()) {
    if (!list.length) continue;
    all.push(el('h3', '', title));
    for (const story of list) {
      const of = own(story), last = of.findLast(s => s.did.length), ends = of.at(-1).ends;
      // "Finished the first part" under "Not finished" reads as a contradiction, and so does "Started it" under "Finished": how it ended stands with it
      const one = el('div', 'tkr');
      one.append(row('task:' + story, () => into(of.length > 1 ? { tasks: story } : { open: of[0].id }), called(story), last && last.did[0], count(of.length, 'session') + (ends ? ': ' + ends : '')));
      if (view.reach[story]) one.append(receipt(story, 'far', view.reach[story]));
      all.push(one);
    }
  }
  return all.length ? all : null;
}

function names() {
  const box = $('#names'), n = view.done.length + view.notDone.length;
  box.textContent = '';
  box.classList.toggle('many', n > NAMED_PHONE);
  if (n > NAMED_PHONE) {                                 // on a phone one line opens them; the computer lists them (page.css shows the one or the other)
    const say = !view.notDone.length ? `${n} finished tasks` : !view.done.length ? `${n} tasks, none finished` : `${n} tasks: ${view.done.length} finished, ${view.notDone.length} not`;
    const all = button('nall', say, () => { opener = 'names'; into({ tasks: ALL }); });
    all.dataset.k = 'names';
    all.setAttribute('aria-haspopup', 'dialog');
    box.append(all);
  }
  for (const [title, list] of groups()) {
    if (!list.length) continue;
    const group = el('span', 'ng');
    group.append(title + ': ');
    list.slice(0, NAMED).forEach((story, i) => {
      const b = button('', null, () => { filters.clear(); filter.story = story; chosen.allSessions = true; render(); });
      b.append(...called(story));
      b.dataset.k = 'name:' + story;
      const one = el('span', 'nn');                      // the comma stays on the line of its name
      one.append(b, i < Math.min(list.length, NAMED) - 1 && !titleOf(story) ? ',' : '');
      group.append(i ? ' ' : '', one);
    });
    if (list.length > NAMED) group.append(` and ${list.length - NAMED} more`);
    box.append(group);
  }
  box.hidden = !box.children.length;
  // "finished" is not "out": said right under it, with the way to what waits
  const out = $('#out');
  out.hidden = !view.out;
  out.replaceChildren(...(view.out ? [view.out + ' ', keyed('out', button('', 'See the pushes', () => Shell.visit('health', { state: { from: 'tonight', to: 'pushes' } })))] : []));
}
const keyed = (k, e) => { e.dataset.k = k; return e; };

function render() {
  if (!data) return;
  view = Logic.view(data, filter);
  const held = document.activeElement && document.activeElement.dataset.k;
  tip(null);
  drawChart = null;
  const q = view.questions.length;
  Shell.badge('tonight', data.tonight_asks);            // the badge is Tonight's, whichever night is shown
  Shell.open(data.around);
  Shell.headline(view.headline, view.subLine);
  Shell.status(view.runLine);
  Shell.behind(view.behind && data.collected_at);
  names();
  shown = { night: view.night, tonight: view.tonight };
  drawNight(view.night, view);
  if (view.all.length) filters.draw(view, 'Whole night, all work'); else filters.hide();

  const page = $('#page'), grid = el('div', 'grid');
  page.textContent = '';
  if (chosen.allQuestions && q && !Shell.phone()) page.append(questionsInFull());
  page.append(grid);
  if (!view.all.length) {
    grid.append(needsYou(), el('p', 'none', view.going ? 'The night has begun. Nothing has run yet.' : 'No session ran this night.'));
  } else {
    grid.append(needsYou(), costTile(), rings(), failed(), contextTile(), chartPanel(), sessionList());
    drawChart();
  }
  detail();
  if (held) {
    const again = document.querySelector(`[data-k="${CSS.escape(held)}"]`);
    if (again && again.disabled) $('#detail .dx').focus({ preventScroll: true });        // the last arrow of a task
    else if (again) again.focus({ preventScroll: true });
  }
}

/* ---------- which night ---------- */

const asked = () => new URLSearchParams(location.search).get('night');
const { dateOf } = Shell;
const nightName = night => 'Night of ' + dateOf(night);
let shown = { night: null, tonight: null };     // the last night that was read
let ways = {};                                  // where the arrows lead now

/* the night in the header, also while it is being read or could not be */
function drawNight(night, to) {
  ways = to || {};
  const elsewhere = !!shown.tonight && night !== shown.tonight;
  const real = Shell.drawNight(night, { ...ways, today: elsewhere && 'Tonight' });
  Shell.away(real && elsewhere);
  Shell.carry(real && elsewhere ? night : null);
  Shell.title(real && night !== shown.tonight ? nightName(night) : 'Tonight');
  $('#earlier').disabled = !ways.earlier;
  $('#later').disabled = !ways.later;
}

/* the night that could not be read: one arrow goes back to the night you came from */
function drawLostNight() {
  const night = asked() || shown.tonight, from = shown.night;
  drawNight(night, from && night ? { earlier: from < night ? from : null, later: from > night ? from : null } : {});
}

/* what belongs to one night only */
function forgetNight() {
  chosen.open = null;
  chosen.allSessions = chosen.allQuestions = false;
  chosen.tasks = null;
  filter.story = null;                    // a task of one night is seldom in the next
}

/* The nights read since the app was opened, in the page's memory only and never on the phone's disk: with no
   connection they are still there. The one read longest ago goes first. */
const kept = new Map(), KEEP = 12;
const keep = (key, got) => { kept.delete(key); kept.set(key, got); if (kept.size > KEEP) kept.delete(kept.keys().next().value); };
let lost = null;                          // the last reading did not reach the harness: how it failed

/* no use leaving a night you can read for one that cannot be read now: it stays, and says why */
function stays(night) {
  if (!lost || !view || kept.has(night)) return false;
  const what = night === shown.tonight ? 'Tonight' : `The night of ${dateOf(night)}`;
  Shell.unread(Object.assign(new Error(`${lost.message} ${what} cannot be read now.`), { away: lost.away }), data.collected_at);
  return true;
}

/* Tonight has no date in the address, so a page left open moves on to the next night by itself. */
function go(night) {
  if (stays(night)) return;
  Shell.move(night === shown.tonight ? location.pathname : '?night=' + night, () => Shell.reading(openNight()));
}

/* leave the night on screen; an answer still on its way is no longer wanted */
function leave() {
  reads++;
  data = view = drawChart = null;
  lastRead = '';
  forgetNight();
  tip(null);
  $('#detail').hidden = true;
  Shell.over();
  $('#page').textContent = '';
  filters.hide();
  $('#names').hidden = $('#out').hidden = true;
}

function openNight(kept) {
  leave();
  if (kept) Object.assign(chosen, kept);
  drawNight(asked() || shown.tonight);
  Shell.waiting();
  return load();
}

let lastRead = '', reads = 0, onPhone = Shell.phone();
async function load() {
  const mine = ++reads;
  try {
    const got = await Shell.read('night.json' + location.search);
    if (mine !== reads) return;          // an answer about a night since left
    lost = null;
    keep(got.night, got);
    Shell.unread(null);
    // redraw only when something changed, so an open page does not jump while it is read
    const seen = JSON.stringify({ ...got, now: null });
    if (view && seen === lastRead && !view.going) return;
    lastRead = seen;
    if (data && got.night !== data.night) forgetNight();     // a page left open has moved to the next night
    data = got;
    render();
  } catch (error) {
    if (mine !== reads) return;
    lost = error.away ? error : null;
    const before = !view && kept.get(asked() || shown.tonight);
    if (before) { lastRead = ''; data = before; render(); }
    Shell.unread(error, view && data.collected_at);     // an old or empty page never passes for the night
    if (!view) {
      Shell.headline('The night cannot be shown.');
      drawLostNight();
    }
  }
}

Shell.page('tonight', {
  open: openNight,
  // a chosen task goes along to the other pages, as every filter does; another night drops it
  close() { const task = filter.story; leave(); filter.story = task; },
  changed: render,
  tick: load,
  stays: () => stays(shown.tonight),
  night(way) { const to = way === 'today' ? shown.tonight : ways[way]; if (to) go(to); },
  kept: () => ({ allSessions: chosen.allSessions, sort: chosen.sort }),
  resize() {
    if (onPhone !== Shell.phone()) { onPhone = Shell.phone(); render(); }        // the questions change their place
    else if (drawChart) drawChart();
  },
  key(e) {
    if (!chosen.open) return;
    if (!(e.altKey || e.ctrlKey || e.metaKey) && !e.target.closest('input') && (e.key === 'ArrowLeft' || e.key === 'ArrowRight')) {
      e.preventDefault();
      stepSession(e.key === 'ArrowLeft' ? -1 : 1);
    }
  },
});
})();
