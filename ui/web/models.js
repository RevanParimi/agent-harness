/* The Models page: what one passed result takes on each model against the base model, as one picture; a press on a job unfolds its figures and the same tasks try by try; how sure
   that is, what the corrected grades change, how it is counted and, last, dollars are rows that a press unfolds. One task has a screen and an address (?task=…). It draws what
   modellogic.js worked out from models.json. Everything from the records is put on the page as text, never as HTML. */
(function () {
'use strict';
const L = ModelLogic, { $, el, button, keyed, tip, segmented, unfold, stepFor, colour } = Parts;
const WHAT = { units: 'Units', hours: 'Working time' };
const LANES = [22, 50, 78];                // three tries lie on three heights, so that neighbours do not cover each other

const chosen = { what: 'units', folds: {} };             // `folds`: the rows that a press opened. Back brings it again
let got = null, view = null, reads = 0, drawn = null;    // drawn: of what the page was drawn, null: it is not there

const asked = () => new URLSearchParams(location.search).get('task');
const addressOf = id => 'models?task=' + encodeURIComponent(id);
const said = (cls, text) => el('span', cls, text);
const pc = v => v * 100 + '%';
const row = (key, name, says, fill) => unfold(key, !!chosen.folds[key], () => { chosen.folds[key] = !chosen.folds[key]; if (/^job:/.test(key)) redraw('#md-jobs', jobs); else redraw('#md-more', rest); }, name, says, fill);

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
/* a row says the figure and what it means; where its job is unfolded also how many passed, the tokens and the range */
function line(r, full) {
  const e = el('div', 'md-row ' + r.says), what = el('div', 'what'), plot = el('div', 'md-plot'), fig = el('div', 'fig');
  what.append(named(r.key, r.name), ...(full ? [facts(r)] : r.short ? [said('sub', fives(r.short))] : []));
  if (view.scale.one != null && got.base) { const u = el('u'); u.style.left = pc(view.scale.one); plot.append(u); }
  if (r.from != null) { const b = el('i', 'band'); b.style.left = pc(r.from); b.style.width = pc(r.to - r.from); b.style.background = colour('model', r.key); plot.append(b); }
  if (r.at != null) { const d = el('i', 'tick'); d.style.left = pc(r.at); d.style.background = colour('model', r.key); plot.append(d); }
  plot.setAttribute('aria-hidden', 'true');
  fig.append(el('b', '', r.big), ...(full && r.range ? [' ', said('sub', r.range)] : []), said('word', r.word));
  e.append(what, plot, fig);
  return e;
}
const fives = text => text.replace(/(\d)-point/g, '$1\u2060-\u2060point');       // "5-point" stays on one line
function jobs() {
  const p = panel('md-jobs', 'What one passed result takes', segmented(WHAT, chosen.what, k => { chosen.what = k; render(); }, 'Measure')), base = got.base && view.jobs[0].rows.find(r => r.base), box = el('div', 'md-rows');
  if (base) p.append(legend(['line', base.name], ['tick', 'Measured, as times ' + base.name], ['band', 'Where the true figure likely lies']));
  for (const j of view.jobs) {
    const g = el('section', 'md-job'), full = !!chosen.folds['job:' + j.job], rows = j.rows.filter(r => full || !r.base).map(r => line(r, full));
    const [head, body] = row('job:' + j.job, j.name, fives(j.head), () => [el('p', 'md-says', fives(j.says)), el('p', 'mut', j.means), ...rows, ...(got.base ? [axis(base.name)] : []), ...tasks(j)]);
    g.append(head, ...(body ? [body] : rows), ...(got.base && !body && Shell.phone() ? [axis(base.name)] : []));
    box.append(g);
  }
  if (got.base && !Shell.phone() && view.jobs.some(j => !chosen.folds['job:' + j.job])) box.append(axis(base.name));
  p.append(box);
  if (got.base) p.append(way('to:estimate', 'Estimate a task with these figures', 'estimate'));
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
function tasks(j) {
  const t = j.tasks, top = t.top * 1.04;
  return [el('h4', '', 'The same tasks, try by try'), triesKey(t.rows.flatMap(r => r.models)),
    ...t.rows.map(r => {
      const k = 'task:' + r.id, b = keyed(k, button('md-task', null, () => shelf.read(r.id, k))), head = said('md-head');
      head.append(said('name', r.name), said('sub', r.size));
      b.append(head, ...tries(r.models, top));
      return b;
    }), below(top)];
}
function triesKey(models) {
  const has = state => models.some(m => m.dots.some(d => d.state === state));
  return legend(['dot', 'A try that passed'], ...(has('righted') ? [['ring', 'Passed after its grade was corrected']] : []), ...(has('failed') ? [['cross', 'A try that failed']] : []));
}
const tries = (models, top) => models.map(m => { const e = said('md-try'); e.append(named(m.key, m.name), marks(m, top), el('b', '', m.big)); return e; });
function below(top) {
  const e = el('div', 'md-try md-axis'), plot = el('div', 'md-plot'), minutes = chosen.what === 'hours', most = minutes ? top * 60 : top, step = stepFor(most);
  for (let a = 0; a <= most; a += step) { const s = said('', a ? +a.toFixed(1) + (minutes ? ' min' : '') : '0'); s.style.left = pc(a / most); plot.append(s); }
  e.setAttribute('aria-hidden', 'true');
  e.append(el('span'), plot, said('sub', 'a try'));
  return e;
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
function rest() {
  const p = el('section', 'p folds'), s = view.sure, g = view.grades, m = view.money;
  p.id = 'md-more';
  if (s) p.append(...row('sure', 'How sure is this?', s.says, () => { const ul = el('ul'); ul.append(...s.notes.map(n => el('li', '', n))); return [el('p', '', s.text), table(s.heads, s.rows, 'md-need'), el('h4', '', 'What it leaves open'), ul]; }));
  if (g) p.append(...row('grades', g.title, g.brief, () => [el('p', '', g.says), ...(g.helps ? [el('p', '', g.helps)] : []), ...(g.rows.length ? [table(['As first graded', 'Now'], g.rows.map(r => ({ name: r.name, cells: [r.was, r.now] })), 'md-was')] : [])]));
  p.append(...row('counted', 'How it is counted', chosen.what === 'units' ? 'A passed result pays for the failed tries too' : 'Work without the waiting', () => [el('p', '', (chosen.what === 'units' ? 'Units weigh tokens the same way for every model: 1 unit is as much as a million fresh input tokens. They are not a price. ' : 'Working time is a model or its tools at work, without waiting. ')
    + 'A passed result pays for the failed tries too.')]));
  if (m) p.append(...row('money', 'In dollars', m.brief, () => [...(m.says ? [el('p', '', m.says)] : []), table(m.heads, m.rows, 'md-paid'), ...(m.jump ? [el('p', '', m.jump)] : []), el('p', 'mut', 'For one passed result of these small tasks, at API prices: it measures use and is no bill.')]));
  return p;
}

/* ---------- one task ---------- */

const task = mine => got && got.jobs.length ? L.one(got, mine.id, chosen.what) : undefined;
function runs(m) {
  const ul = el('ul', 'md-runs');
  for (const r of m.runs) {
    const li = el('li', r.state);
    li.append(said('n', r.n), el('b', '', (r.state === 'failed' ? '✕ ' : '') + r.word), said('sub', r.text), ...(r.said ? [said('sub', r.said)] : []));
    ul.append(li);
  }
  return [ul];
}
const shelf = Screen.shelf({
  kind: 'Task', out: 'Back to the models', own: asked, address: addressOf, home: () => 'models', page: () => render(),
  order(mine) { const j = view && view.jobs.find(j => j.tasks.rows.some(r => r.id === mine.id)); return j ? j.tasks.rows.map(r => r.id) : []; },
  name: id => L.one(got, id).name,
  say(mine) {
    const t = task(mine);
    return t && { badge: t.badge, title: t.name, facts: t.sub, now: t.now, next: t.means, steps: [],
      parts: [...t.models.map(m => ({ id: m.key, name: m.name, says: `${m.passed} · ${m.says}` })), ...(t.why.length ? [{ id: 'why', name: 'Why its grade was corrected', says: 'In the words of the session that did it' }] : [])] };
  },
  picture(mine) { const t = task(mine), box = el('div', 'md md-pic'); box.append(triesKey(t.plot), ...tries(t.plot, t.top * 1.04), below(t.top * 1.04)); return box; },
  fill(id, mine) { const t = task(mine); return id === 'why' ? t.why.map(w => el('p', 'words', w)) : runs(t.models.find(m => m.key === id)); },
  error: mine => view && `${mine.id} is not among the tasks that every model did.`,
});

/* ---------- reading and drawing ---------- */

const of = () => [got.seen, JSON.stringify(chosen), Shell.phone()].join('|');
const titled = () => Shell.title('Models');
/* what only unfolds: its panel alone is drawn again */
function redraw(where, draw) {
  const held = document.activeElement && document.activeElement.dataset.k;
  $(where).replaceWith(draw());
  drawn = of();
  shelf.focusOn(held);
}
function draw() {
  view = L.view(got, chosen.what);
  Shell.headline(view.headline.replace(/(\d) times/g, '$1\u00a0times'), view.subLine);
  titled();
  Shell.filters.hide();
  const grid = el('div', 'grid md');
  if (view.jobs.length) grid.append(jobs(), rest()); else grid.append(el('p', 'none', 'It fills once the same tasks have been done by more than one model.'));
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
  view = null;
  shelf.leave();
  tip(null);
}
function open(was) {
  const stood = view, id = asked();
  leave();
  const { open: left, row: from, ...rest } = was || {};
  Object.assign(chosen, { folds: {} }, rest);
  if (got && stood && drawn === of()) { view = stood; titled(); shelf.sheet(); }       // it lies there as it was drawn
  else if (got) render();
  else {
    $('#page').textContent = '';
    Shell.waiting();
  }
  if (!id) { shelf.focusOn(from); return load(); }
  return Promise.all([shelf.again({ ...(left && left.id === id ? left : { id }), ...(from && { link: from }) }), load()]);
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

Shell.page('models', {
  open,
  close() { leave(); drawn = null; },
  tick: load,
  key: e => Screen.key(e),
  kept: how => ({ what: chosen.what, folds: { ...chosen.folds }, ...shelf.kept(how) }),
});
})();
