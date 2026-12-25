/* The Models page: what one passed result takes on each model against the base model, job by job; the same tasks try by try; how sure that is;
   what the corrected grades change; dollars last. One task has an address (?task=…). It draws what modellogic.js worked out from
   models.json. Everything from the records is put on the page as text, never as HTML. */
(function () {
'use strict';
const L = ModelLogic, { $, el, button, keyed, tip, segmented, stepFor, colour } = Parts;
const WHAT = { units: 'Units', hours: 'Working time' };
const LANES = [22, 50, 78];                // three tries lie on three heights, so that neighbours do not cover each other

const chosen = { what: 'units', job: 'build' };          // Back brings it again
let got = null, view = null, reads = 0, reading = null;       // reading: the task being read, { id, from }

const asked = () => new URLSearchParams(location.search).get('task');
const addressOf = id => 'models?task=' + encodeURIComponent(id);
const said = (cls, text) => el('span', cls, text);
const pc = v => v * 100 + '%';
const mouse = e => e.pointerType === 'mouse';

const panel = (id, title, ...more) => {
  const p = el('section', 'p'), head = el('div', 'ph');
  p.id = id;
  head.append(el('h2', '', title), ...more);
  p.append(head);
  return p;
};
const swatch = key => { const i = el('i', 'md-sw'); i.style.background = colour('model', key); i.setAttribute('aria-hidden', 'true'); return i; };
const named = (key, name) => { const s = said('name'); s.append(swatch(key), name); return s; };
function legend(...parts) {
  const k = el('p', 'md-key');
  for (const [cls, text] of parts) { const s = said('', text); s.prepend(el('i', cls)); k.append(s); }
  return k;
}
function way(key, text, href) {
  const a = keyed(key, el('a', 'go', text));
  a.href = href;
  a.addEventListener('click', e => {
    if (e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;                 // a new tab is the browser's
    e.preventDefault();
    Shell.visit(href);
  });
  return a;
}

/* side by side with a dot between them; on a phone each on its line (page.css) */
function facts(r) { const s = said('sub md-facts'); s.append(said('', r.tried), said('sep', ' · '), said('', r.tokens)); return s; }

/* ---------- the jobs: a bar for the range, a mark for the figure, and one line through all rows where the base is ---------- */

function axis(name) {
  const line = el('div', 'md-row md-axis'), plot = el('div', 'md-plot');
  line.setAttribute('aria-hidden', 'true');
  for (const t of view.scale.ticks) { const s = said('', t.text); s.style.left = pc(t.at); plot.append(s); }
  line.append(el('div'), plot, said('sub', `times ${name}, each step twice as much`));
  return line;
}
function jobs() {
  const p = panel('md-jobs', 'What one passed result takes', segmented(WHAT, chosen.what, k => { chosen.what = k; render(); }, 'Measure')), base = got.base && view.jobs[0].rows.find(r => r.base);
  if (base) p.append(legend(['line', base.name], ['tick', 'Measured, as times ' + base.name], ['band', 'Where the true figure likely lies']));
  const box = el('div', 'md-rows');
  for (const j of view.jobs) {
    const g = el('section', 'md-job');
    // "5-point" stays on one line
    g.append(el('h3', '', j.name), el('p', 'md-says', j.says.replace(/(\d)-point/g, '$1\u2060-\u2060point')), el('p', 'mut', j.means));
    for (const r of j.rows) {
      const row = el('div', 'md-row ' + r.says), what = el('div', 'what'), plot = el('div', 'md-plot'), fig = el('div', 'fig');
      what.append(named(r.key, r.name), facts(r));
      if (view.scale.one != null && got.base) { const u = el('u'); u.style.left = pc(view.scale.one); plot.append(u); }
      if (r.from != null) { const b = el('i', 'band'); b.style.left = pc(r.from); b.style.width = pc(r.to - r.from); b.style.background = colour('model', r.key); plot.append(b); }
      if (r.at != null) { const d = el('i', 'tick'); d.style.left = pc(r.at); d.style.background = colour('model', r.key); plot.append(d); }
      plot.setAttribute('aria-hidden', 'true');
      fig.append(el('b', '', r.big), ...(r.range ? [' ', said('sub', r.range)] : []), said('word', r.word));
      row.append(what, plot, fig);
      g.append(row);
    }
    if (got.base) g.append(axis(base.name));               // on a phone each job has its own (page.css)
    box.append(g);
  }
  if (got.base) box.append(axis(base.name));
  p.append(box, el('p', 'mut foot', (chosen.what === 'units' ? 'Units weigh tokens the same way for every model: 1 unit is as much as a million fresh input tokens. They are not a price. ' : 'Working time is a model or its tools at work, without waiting. ')
    + 'A passed result pays for the failed tries too.'));
  if (got.base) p.append(way('to:estimate', 'Estimate a story with these figures', 'estimate'));
  return p;
}

/* ---------- the same tasks, try by try ---------- */

function marks(m, top) {
  const plot = el('div', 'md-plot');
  m.dots.forEach((d, i) => {
    const x = el('i', 'try ' + d.state);
    x.style.left = pc(d.value / top);
    x.style.top = LANES[i % LANES.length] + '%';
    if (d.state !== 'failed') x.style.setProperty('--c', colour('model', m.key));          // a failed one is a cross (page.css)
    plot.append(x);
  });
  plot.setAttribute('role', 'img');
  plot.setAttribute('aria-label', `${m.name}: ${m.dots.map(d => `${d.text}, ${d.state === 'failed' ? 'failed' : 'passed'}`).join('; ')}`);
  return plot;
}
function tasks() {
  const t = view.tasks, p = panel('md-tasks', 'The same task on every model', segmented(t.names, t.job, k => { chosen.job = k; render(); }, 'Job')), top = t.top * 1.04, box = el('div', 'md-rows');
  p.append(el('p', 'mut', t.means), legend(['dot', 'A try that passed'], ...(t.righted ? [['ring', 'Passed after its grade was corrected']] : []), ...(t.failed ? [['cross', 'A try that failed']] : [])));
  for (const r of t.rows) {
    const k = 'task:' + r.id, b = keyed(k, button('md-task', null, () => read(r.id, k))), head = said('md-head');
    if (reading && reading.id === r.id) b.classList.add('on');
    head.append(said('name', r.name), said('sub', r.size));
    b.append(head);
    for (const m of r.models) { const row = said('md-try'); row.append(named(m.key, m.name), marks(m, top), el('b', '', m.big)); b.append(row); }
    box.append(b);
  }
  const line = el('div', 'md-try md-axis'), plot = el('div', 'md-plot'), minutes = chosen.what === 'hours', most = minutes ? top * 60 : top, step = stepFor(most);
  for (let a = 0; a <= most; a += step) { const s = said('', a ? +a.toFixed(1) + (minutes ? ' min' : '') : '0'); s.style.left = pc(a / most); plot.append(s); }
  line.setAttribute('aria-hidden', 'true');
  line.append(el('span'), plot, said('sub', 'a try'));
  box.append(line);
  p.append(box);
  return p;
}

/* ---------- beside them ---------- */

function table(heads, rows, cls) {
  const t = el('table', 'pt-table ' + cls), top = el('tr');
  top.append(el('td'), ...heads.map(h => { const th = el('th', '', h); th.scope = 'col'; return th; }));
  t.append(top);
  for (const r of rows) {
    const tr = el('tr'), th = el('th', '', r.name);
    th.scope = 'row';
    tr.append(th, ...r.cells.map(c => el('td', '', c)));
    t.append(tr);
  }
  return t;
}
function sure() {
  const s = view.sure, p = panel('md-sure', 'How sure is this?');
  p.append(el('p', '', s.text), table(s.heads, s.rows, 'md-need'), el('h3', '', 'What it leaves open'));
  const ul = el('ul');
  for (const n of s.notes) ul.append(el('li', '', n));
  p.append(ul);
  return p;
}
function grades() {
  const g = view.grades, p = panel('md-grades', g.title);
  p.append(el('p', '', g.says), ...(g.helps ? [el('p', '', g.helps)] : []));
  if (g.rows.length) p.append(table(['As first graded', 'Now'], g.rows.map(r => ({ name: r.name, cells: [r.was, r.now] })), 'md-was'));
  return p;
}
function money() {
  const m = view.money, p = panel('md-money', 'Dollars, last');
  if (m.says) p.append(el('p', '', m.says));
  p.append(table(m.heads, m.rows, 'md-paid'), ...(m.jump ? [el('p', '', m.jump)] : []), el('p', 'mut foot', 'For one passed result of these small tasks, at API prices: it measures use and is no bill.'));
  return p;
}

/* ---------- one task ---------- */

function read(id, from) {
  reading = { id, from: from || (reading && reading.from) || 'task:' + id };
  render();
  $('#detail .dx').focus({ preventScroll: true });
}
function shut() {
  const { from } = reading;
  reading = null;
  render();
  if (asked() && !Shell.left()) Shell.move('models', () => {}, { instead: true });
  const again = from && document.querySelector(`[data-k="${CSS.escape(from)}"]`);
  if (again) again.focus({ preventScroll: true });
}
function sheet() {
  const root = $('#detail');
  if (!reading && root.hidden) return;
  const same = !root.hidden && root.dataset.id === (reading ? reading.id : ''), scrolled = root.scrollTop;
  root.dataset.id = reading ? reading.id : '';
  root.textContent = '';
  root.hidden = !reading;
  root.classList.toggle('slip', !!reading);
  Shell.over(reading && shut, reading && addressOf(reading.id));
  if (!reading) return;
  root.setAttribute('aria-label', 'Task');
  const top = el('div', 'dtop'), t = L.one(got, reading.id, chosen.what);
  top.append(keyed('d:back', button('dx', 'Back to the models', shut)));
  root.append(top);
  if (!t) { root.append(el('p', 'mut', `${reading.id} is not among the tasks that every model did.`)); return; }
  root.append(el('h2', '', t.name), el('p', 'mut', t.sub), el('p', 'words', t.means));
  for (const m of t.models) {
    const h = el('h3'), ul = el('ul', 'md-runs');
    h.append(swatch(m.key), m.name);
    for (const r of m.runs) {
      const li = el('li', r.state);
      li.append(said('n', r.n), el('b', '', (r.state === 'failed' ? '✕ ' : '') + r.word), said('sub', r.text), ...(r.said ? [said('sub', r.said)] : []));
      ul.append(li);
    }
    root.append(h, el('p', 'mut', m.says), ul);
  }
  if (t.why.length) root.append(el('h3', '', 'Why its grade was corrected'), el('p', 'mut', 'In the words of the session that corrected it:'), ...t.why.map(w => el('p', 'words', w)));
  root.scrollTop = same ? scrolled : 0;
}

/* ---------- reading and drawing ---------- */

function draw() {
  view = L.view(got, chosen.what, chosen.job);
  Shell.headline(view.headline.replace(/(\d) times/g, '$1\u00a0times'), view.subLine);
  Shell.title('Models');
  Shell.filters.hide();
  const grid = el('div', 'grid md');
  if (view.jobs.length) {
    grid.append(jobs(), tasks(), ...(view.sure ? [sure()] : []), ...(view.grades ? [grades()] : []), ...(view.money ? [money()] : []));
  } else grid.append(el('p', 'none', 'It fills once the same tasks have been done by more than one model.'));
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
  view = reading = null;
  $('#detail').classList.remove('slip');
  tip(null);
}
function open(was) {
  leave();
  Object.assign(chosen, was || { job: 'build' });
  if (got) render();
  else {
    $('#page').textContent = '';
    Shell.headline('Comparing the models…');
  }
  const id = asked(), show = () => id && got && asked() === id && !reading && read(id);
  show();
  return load().then(show);
}
async function load() {
  const mine = ++reads;
  try {
    const now = await Shell.read('models.json' + (got ? '?seen=' + encodeURIComponent(got.seen) : ''));
    if (mine !== reads) return;
    const news = !now.same || !view;
    got = now.same ? { ...got, ...now } : now;
    Shell.unread(null);
    if (news) render();                                // so the page does not move while it is read
  } catch (error) {
    if (mine !== reads) return;
    render();
    Shell.unread(error, got && got.now, 'record');
    if (!got) { Shell.headline('The models cannot be compared here.'); Shell.filters.hide(); }
  }
}

Shell.page('models', { open, close: leave, tick: load, kept: () => ({ ...chosen }) });
})();
