/* The Estimate page: what the stories that wait, or a new requirement, would take in units and hours, as one picture; a model for each job, how far to
   trust it, how it was worked out and, last, dollars are rows that a press unfolds. What is chosen is in the address. It draws what estimatelogic.js worked out from queue.json, estimate.json and split.json.
   Everything from the records is put on the page as text, never as HTML. */
(function () {
'use strict';
const L = EstimateLogic, { $, el, button, keyed, segmented, unfold } = Parts;
const { modelName } = RuleLogic;
const POLL_MS = 1500, PAUSE_MS = 120;      // a split is asked after; a row of taps is one question

let q = null, s = L.START, e = null, split = null;                   // what can be picked, what is chosen, its estimate, the typed requirement
let other = L.START;                       // the choice of the other tab, brought back with it
let words = '', repo = null, trouble = '';                           // of the form: kept while the app is open
let folds = {};                            // the rows a press opened or shut. Back brings them again
let more = {}, seen = [], asks = 0, reads = 0, sent = 0, later = 0, poll = 0, waits = false, failed = false;        // failed: the last question had no answer

const said = (cls, text) => el('span', cls, text);
const whole = text => text.replace(/([A-Z\d])-(?=[A-Z\d])/g, '$1\u2060-\u2060');              // a story's name stays on one line
const panel = (id, title, ...rest) => {
  const p = el('section', 'p'), head = el('div', 'ph');
  p.id = id;
  head.append(el('h2', '', title), ...rest);
  p.append(head);
  return p;
};

/* ---------- the answer: a bar from the lower to the upper end, a line at the middle ---------- */

function answer(v) {
  const p = panel('es-answer', v.title);
  for (const r of v.ranges) {
    const row = el('div', 'es-range'), track = el('div', 'es-track'), line = el('div', 'es-plot'), at = x => x * 100 + '%';
    if (r.low != null) { const i = el('i', 'half'); i.style.left = at(r.low); i.style.width = at(r.up - r.low); line.append(i); }
    const m = el('i', 'typ');
    m.style.left = at(r.mid);
    line.append(m);
    track.append(line);
    track.setAttribute('role', 'img');
    track.setAttribute('aria-label', r.low == null ? `${r.big}, with no range` : `${r.big}, likely ${r.from} to ${r.to}`);
    if (r.low != null) {
      const ends = el('div', 'es-ends');
      ends.setAttribute('aria-hidden', 'true');
      for (const [x, text] of [[r.low, r.from], [r.up, r.to]]) { const t = said('', text); t.style.left = at(x); t.classList.toggle('first', x < .1); ends.append(t); }
      track.append(ends);
    }
    const name = el('h3', '', r.title);
    if (r.about) name.append(said('', ' · ' + r.about));
    row.append(name, el('p', 'big', r.big), track);
    p.append(row);
  }
  p.append(el('p', 'es-held', v.held), ...(v.warn ? [el('p', 'es-held', v.warn)] : []), ...(v.gone ? [el('p', 'es-held', whole(v.gone))] : []));
  return p;
}

/* ---------- what is estimated ---------- */

function tick(k, on, title, sub, act, name) {
  const b = keyed(k, button('es-row', null, act)), what = said('what');
  b.setAttribute('role', 'checkbox');
  b.setAttribute('aria-checked', on);
  what.append(said('name', whole(title)), ...(sub ? [said('sub', whole(sub))] : []));
  b.append(el('i', 'box'), what);
  if (name) b.setAttribute('aria-label', name);
  return b;
}

function chooser(v) {
  const listing = s.mode === 'waits' && v.of > 0;
  const p = panel('es-pick', 'What to estimate', ...(listing ? [said('sub', `${v.picked} of ${v.of}`), keyed('every', button('es-all', v.picked ? 'Clear all' : 'Pick all', () => set(v.picked ? { ...s, stories: [] } : L.whole(q, s, null))))] : [])), sum = el('p', 'es-sum');
  if (q.split) p.append(segmented({ waits: 'Not begun yet', typed: 'A new requirement' }, s.mode, mode => { if (mode === s.mode) return; const was = s; set({ ...other, mode, models: s.models }); other = was; }, 'Of'));
  if (s.mode === 'typed') typed(p, v); else listed(p, v);
  if (v.ranges.length && (s.mode === 'typed' || v.groups.some(open_))) {
    // on a phone the answer is above, out of sight while one picks
    sum.append(...v.short.map(t => said('', t)), ...(e.total ? [] : [said('', 'with the models of the past')]));
    sum.setAttribute('aria-hidden', 'true');
    p.append(sum);
  }
  return p;
}

function listed(p, v) {
  if (!q.queue) { p.append(el('p', 'mut', 'The lists of what waits cannot be read.')); return; }
  if (q.missing.length) p.append(el('p', 'mut', `Not here: ${q.missing.join(', ')}, as its list is missing.`));
  if (!v.groups.length) p.append(el('p', 'mut', 'Every task has begun.'));
  for (const g of v.groups) {
    p.append(...unfold('group:' + g.where, open_(g), () => fold('group:' + g.where, open_(g)), g.name, g.says, () => list(g)));
  }
}
const open_ = g => folds['group:' + g.where] ?? g.open;
function fold(key, is) { folds[key] = !is; draw(); }

function list(g) {
  const box = el('div', 'es-group'), all = g.picked === g.stories.length, every = keyed('all:' + g.where, button('es-all', all ? 'Pick none' : 'Pick all', () => { folds['group:' + g.where] = true; set(L.whole(q, s, g.where)); }));
  every.setAttribute('aria-label', `${all ? 'None' : 'All'} of ${g.name}`);
  box.append(every);
  const shown = more[g.where] ? g.stories : L.shown(g.stories, seen), left = g.stories.filter(x => !shown.includes(x)), hidden = left.filter(x => x.on).length;
  seen.push(...shown.map(x => x.id).filter(id => !more[g.where] && !seen.includes(id)));
  for (const x of shown) box.append(tick('pick:' + x.id, x.on, x.title, x.sub, () => { folds['group:' + g.where] = true; set(L.toggle(q, s, x.id)); }));
  if (left.length) box.append(keyed('more:' + g.where, button('all', `Show the other ${left.length}${hidden ? `, ${hidden} picked` : ''}`, () => { more[g.where] = true; draw(); })));
  else if (more[g.where] && L.shown(g.stories, []).length < g.stories.length) box.append(keyed('more:' + g.where, button('all', 'Show fewer', () => { more[g.where] = false; seen = []; draw(); $(`[data-k="${CSS.escape('all:' + g.where)}"]`).scrollIntoView({ block: 'nearest' }); })));
  return [box];
}

function typed(p, v) {
  const how = q.split, name = modelName(how.model);
  if (split && split.state === 'done') {
    const quote = el('blockquote', 'es-words clamp', split.words), box = el('div', 'es-group'), head = el('div', 'es-head');
    head.append(el('h3', '', `As ${name} splits it`), said('sub', `${v.left.length} of ${split.stories.length}`));
    box.append(head);
    split.stories.forEach((x, i) => box.append(tick('part:' + (i + 1), v.left.includes(i + 1), x.title, x.what, () => set(L.without(s, i + 1)))));
    p.append(quote, box, keyed('again', button('all', 'Change the words', () => { words = split.words; split = null; set({ ...s, split: null, without: [] }, 'words'); })));
    return;
  }
  const runs = !!split && split.state === 'running', field = keyed('words', el('textarea', 'es-field'));
  field.value = runs ? split.words : words;
  field.rows = 5;
  field.name = 'words';
  field.placeholder = 'For example: customers can pay by card, and get a receipt by email';
  field.setAttribute('aria-label', 'What you want');
  field.disabled = runs;
  field.oninput = () => { words = field.value; };
  p.append(field);
  if (how.repos.length > 1) {
    const line = el('div', 'es-repo');
    line.append(said('', 'In which code?'), segmented(Object.fromEntries(how.repos.map(r => [r, r[0].toUpperCase() + r.slice(1)])), repo || how.repos[0], r => { repo = r; draw(); }, 'Code'));
    p.append(line);
  }
  const go = keyed('split', button('es-go', runs ? 'Splitting it…' : 'Split it into tasks', ask));
  go.disabled = runs;
  p.append(go);
  if (trouble) { const t = el('p', 'es-trouble', trouble); t.setAttribute('role', 'alert'); p.append(t); }
  p.append(el('p', 'mut foot', `${name} reads your words and the names of the code’s files, and nothing else. It takes about ${Math.round(how.seconds)} seconds and ${how.units < .01 ? 'less than 0.01' : how.units.toFixed(2)} units. Your words are not kept once the app is started again.`));
}

async function ask() {
  const text = words.trim();
  if (text.length < 12) { trouble = 'Say in a sentence or more what you want.'; draw(); return; }
  trouble = '';
  const mine = ++sent;
  try {
    const got = await Shell.read('split', { words: text, repo: repo || q.split.repos[0] });
    if (mine !== sent) return;
    split = got;
    set({ ...s, split: got.id, without: [] });
    follow();
  } catch (error) { if (mine === sent) { trouble = error.message; draw(); } }
}

/* the split is worked on by the harness: asked after until it has ended, here or when the page is opened again */
async function follow() {
  clearTimeout(poll);
  if (s.mode !== 'typed' || !s.split) return;
  const id = s.split;
  try {
    const got = split && split.id === id && split.state !== 'running' ? split : await Shell.read('split.json?id=' + encodeURIComponent(id));
    if (s.split !== id || s.mode !== 'typed') return;
    const news = !split || split.state !== got.state;
    split = got;
    if (got.state === 'running') poll = setTimeout(follow, POLL_MS);
    if (got.state === 'failed') { words = words || got.words; trouble = 'The model gave no tasks that can be used. Try again, or say it in other words.'; }
    if (news) { draw(); await work(); }
  } catch (error) {
    if (s.split !== id) return;
    if (error.away) { poll = setTimeout(follow, POLL_MS * 4); return; }
    split = null;
    trouble = error.message;
    set({ ...s, split: null, without: [] });
  }
}

/* ---------- a model for each job ---------- */

function select(k, options, value, label, pick) {
  const box = keyed(k, el('select', 'es-model'));
  for (const [id, name] of options) { const o = el('option', '', name); o.value = id; box.append(o); }
  if (value == null) { const o = el('option', '', 'Mixed'); o.value = 'mixed'; o.disabled = true; box.prepend(o); value = 'mixed'; }
  box.value = value;
  box.setAttribute('aria-label', label);
  box.onchange = () => pick(box.value);
  return box;
}
function jobs(v) {
  const every = el('label', 'es-every');
  every.append(said('', 'Every job'), select('model:every', v.options, v.every, 'A model for every job', m => set({ ...s, models: m ? Object.fromEntries(L.JOBS.map(j => [j, m])) : {} })));
  const top = Math.max(...v.jobs.map(j => j.share));
  const list = el('ul', 'es-list');
  for (const j of v.jobs) {
    const li = el('li', j.measured ? '' : 'unsure'), what = el('div', 'what'), bar = el('span', 'es-bar'), i = el('i'), fig = el('div', 'fig');
    i.style.width = j.share / top * 100 + '%';
    bar.append(i);
    bar.setAttribute('aria-hidden', 'true');
    what.append(said('name', j.name), said('sub', j.sub));
    fig.append(el('b', '', j.measured ? j.units + (j.units === '1.0' ? ' unit' : ' units') : j.units), ...(j.hours ? [said('sub', j.hours)] : []));
    li.append(what, bar, fig);
    if (j.key) li.append(select('model:' + j.key, v.options, j.choice, `Model for ${j.name.toLowerCase()}`, m => { const models = { ...s.models }; if (m) models[j.key] = m; else delete models[j.key]; set({ ...s, models }); }));
    list.append(li);
  }
  return [every, ...(v.note ? [el('p', 'mut', v.note)] : []), list, way('to:models', 'See how the models compare', 'models')];
}

function way(key, text, href) {
  const a = keyed(key, el('a', 'go', text));
  a.href = href;
  a.addEventListener('click', event => { if (event.button || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return; event.preventDefault(); Shell.visit(href); });
  return a;
}
const SEE = { points: 'See the Points page', record: 'See the track record', models: 'See how the models compare' };
function trust(v) {
  const dl = el('dl');
  for (const t of v.trust) {
    const dd = el('dd', '', whole(t.text));
    if (t.href) dd.append(way('to:' + t.href, SEE[t.href], t.href));
    dl.append(el('dt', '', t.head), dd);
  }
  return [dl];
}
/* what the answer is made of, each a row that a press unfolds */
function rest(v) {
  const p = el('section', 'p folds'), row = (key, name, fill, is = folds[key] ?? false) => p.append(...unfold(key, is, () => fold(key, is), name, v.folds[key], fill));
  p.id = 'es-more';
  row('trust', 'How far can I trust it?', () => trust(v));
  row('jobs', 'Which model does which job?', () => jobs(v), folds.jobs ?? Object.keys(s.models).length > 0);
  row('how', 'How it was worked out', () => [el('p', '', v.yard), el('p', '', '1 unit costs as much as a million fresh input tokens. Working time is a model or its tools at work, not the time until it is done.')]);
  row('money', 'In dollars', () => [el('p', '', v.money.text)]);
  return p;
}

/* ---------- choosing, reading and drawing ---------- */

/* what is chosen goes into the address in place of the one before: a tick is no step to go back over */
function set(next, focus) {
  s = next;
  if (Shell.left()) return;
  Shell.move(L.address(s), () => {}, { instead: true });
  draw(focus);
  clearTimeout(later);
  waits = !!L.question(q, s, split);
  dim();
  later = setTimeout(work, PAUSE_MS);
}
/* the figures of the choice before stay, paler, until the new ones are here */
const dim = () => { for (const id of ['#es-answer', '#es-more']) { const p = $(id); if (p) p.classList.toggle('was', waits); } };

function draw(focus) {
  if (!q) return;
  const held = focus || (document.activeElement && document.activeElement.dataset.k), field = document.activeElement, typing = field && field.tagName === 'TEXTAREA' ? [field.selectionStart, field.selectionEnd, field.selectionDirection] : null;
  const asked = L.question(q, s, split), v = L.view(q, s, asked || (e && !e.count) ? e : null, split);
  if (failed) Shell.headline('The estimate cannot be shown.'); else Shell.headline(whole(v.headline), whole(v.subLine));
  Shell.title('Estimate');
  Shell.filters.hide();
  const grid = el('div', 'grid es');
  if (v.ranges.length) grid.append(answer(v));
  grid.append(chooser(v));
  if (v.ranges.length) grid.append(rest(v));
  $('#page').replaceChildren(grid);
  dim();
  const again = held && document.querySelector(`[data-k="${CSS.escape(held)}"]`);
  if (again) { again.focus({ preventScroll: true }); if (typing && again.tagName === 'TEXTAREA') again.setSelectionRange(...typing); }
}

/* the estimate of what is chosen; only the last question's answer is drawn */
async function work() {
  const mine = ++asks, address = q && L.question(q, s, split);
  failed = false;
  if (!address) { e = null; waits = false; draw(); return; }
  try {
    const came = address === 'estimate.json' && q.estimate;          // with the list, at the first visit
    q.estimate = null;
    const got = came || await Shell.read(address);
    if (mine !== asks) return;
    e = got;
    waits = false;
    Shell.unread(null);
    draw();
  } catch (error) {
    if (mine !== asks) return;
    waits = false;
    failed = true;
    e = null;
    draw();
    Shell.unread(error, null);
  }
}

async function load() {
  const mine = ++reads;
  try {
    const now = await Shell.read(Shell.ask('queue.json', q, q && q.seen));
    if (mine !== reads) return;
    const news = !now.same || !e;
    if (!now.same) q = now;
    Shell.unread(null);
    if (!news) return;                     // so the page does not move while it is read
    if (!q.split && s.mode === 'typed') s = { ...L.START, models: s.models };
    if (document.activeElement && document.activeElement.tagName === 'TEXTAREA') return;         // nor while one types
    if (s.mode === 'typed' && s.split && !split) await follow(); else await work();
  } catch (error) {
    if (mine !== reads) return;
    Shell.unread(error, q && q.collected_at, 'record');
    if (!q) Shell.headline('The estimate cannot be shown.');
  }
}

function close() {
  asks++; reads++; sent++;
  clearTimeout(later);
  clearTimeout(poll);
  e = null;
  waits = false;
}

function open(was) {
  close();
  folds = { ...(was && was.folds) };
  s = L.parse(location.search);
  if (!s.split || !split || split.id !== s.split) split = null;
  trouble = '';
  more = {};
  seen = [];
  other = L.START;
  $('#page').textContent = '';
  Shell.waiting();
  return load();
}

Shell.page('estimate', { open, close, tick: () => load(), kept: () => ({ folds: { ...folds } }) });
})();
