/* The Track record page: every estimate kept before the work began against what the work used, all in one picture; a row for each place they came out, the misses first, that a press
   unfolds; the line it has to pass, how it did on past stories and how it is counted, folded too; and the estimates that cannot be judged yet. One story has a screen and an
   address (?story=…). It draws what recordlogic.js worked out from record.json. Everything from the records is put on the page as text, never as HTML. */
(function () {
'use strict';
const L = RecordLogic, { $, el, button, keyed, tip, segmented, folder, unfold, nameOf } = Parts;
const { filters } = Shell, { filter } = filters;
const FEW = 8, MORE = 20, SOME = 5, NAMES = 6;        // of the judged and of a group that waits, shown before "more"; and how many half ranges a scale may span with all its names
const WHAT = { units: 'Units', hours: 'Working time' };
const STATE = { met: 'Met', not: 'Not met', open: 'Open' };

const fresh = () => ({ more: {}, folds: {} });
const chosen = { what: 'units', ...fresh() };             // `folds`: the rows that a press opened or shut. Back brings it again
let got = null, view = null, reads = 0, drawn = null;     // drawn: of what the page was drawn, null: it is not there

const asked = () => new URLSearchParams(location.search).get('story');
const addressOf = id => 'record?story=' + encodeURIComponent(id);
const whole = text => text.replace(/([A-Z\d])-(?=[A-Z\d])/g, '$1\u2060-\u2060');              // a story's name stays on one line
const said = (cls, text) => el('span', cls, text);
const isOpen = (key, first = false) => chosen.folds[key] ?? first;
const press = (key, is, again) => () => { chosen.folds[key] = !is; again(); };
/* a row with how many stand under it */
const counted = (key, is, again, name, says, n) => { const what = said('gn'); what.append(el('b', '', name), ...(says ? [said('sub', says)] : [])); return folder(key, is, press(key, is, again), what, said('n', n)); };
const at = (x, top) => Math.min(1, x / top) * 100 + '%';

const panel = (id, title, ...more) => {
  const p = el('section', 'p'), head = el('div', 'ph');
  p.id = id;
  head.append(el('h2', '', title), ...more);
  p.append(head);
  return p;
};

/* the one drawing of this page: the range as a bar, the middle as a line, what was used as a dot. All of it in times the middle, so that
   the line stands at the same place in every row */
function strip(x, top, dots, out) {
  const s = said('tr-strip'), plot = said('tr-plot');
  if (x.to != null) { const r = el('i', 'band'); r.style.left = at(x.from, top); r.style.width = (x.to - x.from) / top * 100 + '%'; plot.append(r); }
  const m = el('i', 'mid');
  m.style.left = at(1, top);
  plot.append(m);
  dots.forEach(d => { const i = el('i', 'dot' + (out ? ' out' : '') + (d > top ? ' edge' : '')); i.style.left = at(d, top); plot.append(i); });
  s.append(plot);
  s.setAttribute('aria-hidden', 'true');
  return s;
}
/* dark on this page is outside the range, violet inside it */
const missed = x => x.landed === 'over' || x.landed === 'under';
/* the past runs, each at its place in its own range: 0 is the lower end, 1 the middle, 2 the upper end */
function spread(places, from, to) {
  const at = x => (x - from) / (to - from) * 100 + '%', box = said('tr-strip'), plot = said('tr-plot'), line = said('tr-scale'), names = said('tr-plot'), band = el('i', 'band'), mid = el('i', 'mid');
  band.style.left = at(0);
  band.style.width = 2 / (to - from) * 100 + '%';
  mid.style.left = at(1);
  plot.append(band, mid);
  places.forEach((x, n) => { const i = el('i', 'dot'); i.style.left = at(x); i.style.top = 14 + n * 2 % 5 * 18 + '%'; plot.append(i); });
  const wide = to - from <= NAMES;                          // else the three names would run into each other: the line is the middle, as in the list's key
  ['lower', 'middle', 'upper'].forEach((text, i) => { if (i === 1 && !wide) return; const t = said('', text); t.style.left = at(i); names.append(t); });
  box.append(plot);
  line.append(names);
  for (const e of [box, line]) e.setAttribute('aria-hidden', 'true');
  return [box, line];
}
/* `few`: a row's own is narrow, so its last step stands for the others; `far`: how far a dot at the edge really went, in place of the steps beside it */
function scale(top, few, far) {
  const line = said('tr-scale'), plot = said('tr-plot'), step = Math.ceil((top - 1) / 4) || 1;
  const add = (x, text) => { const t = said('', text); t.style.left = at(x, top); plot.append(t); };
  add(0, '0');
  add(1, 'estimated');
  for (let x = 1 + step; x <= top; x += step) if (!few || x + step > top) add(x, `${x} times`);
  if (far) { [...plot.children].filter(t => parseFloat(t.style.left) > 66).forEach(t => t.remove()); plot.append(said('far', far)); }
  line.append(plot);
  line.setAttribute('aria-hidden', 'true');
  return line;
}
function key(...parts) {
  const k = el('p', 'tr-key');
  for (const [cls, text] of parts) { const s = said('', text); s.prepend(el('i', cls)); k.append(s); }
  return k;
}

/* ---------- the judged ones ---------- */

const measure = () => segmented(WHAT, chosen.what, k => { chosen.what = k; render(); }, 'Measure');

/* every judged one as a dot at its place, those outside their range darker */
function cloud() {
  const box = said('tr-cloud'), plot = said('tr-plot'), c = L.cloudOf(view.list, view.top, Shell.phone() ? .036 : .024), mid = el('i', 'mid');
  mid.style.left = at(1, view.top);
  plot.append(mid);
  plot.style.height = c.lanes * 12 + 14 + 'px';
  for (const d of c.dots) { const i = el('i', 'dot' + (d.out ? ' out' : '') + (d.beyond ? ' edge' : '')); i.style.left = d.at * 100 + '%'; i.style.bottom = d.lane * 12 + 7 + 'px'; plot.append(i); }
  box.append(plot, scale(view.top, false, c.far));
  box.setAttribute('role', 'img');
  box.setAttribute('aria-label', `${view.list.length} judged ${view.list.length === 1 ? 'task' : 'tasks'}, by what each used against its estimate. ${view.tallyLine}`);
  return box;
}
function judged() {
  const p = panel('tr-list', 'Estimated, and what it used', measure()), v = view;
  if (!v.tally.all) { p.append(el('p', 'tr-says', v.filtered ? 'None of these is judged yet.' : 'The first ones appear here once a task with an estimate is finished.')); return p; }
  p.append(key(['dot', 'A task, inside its range'], ['dot out', 'Outside it'], ['mid', 'What was estimated']), cloud());
  for (const g of v.lands) {
    const k = 'land:' + g.key, is = isOpen(k, v.filtered);
    p.append(counted(k, is, listed, g.name, g.says, g.list.length));
    if (is) p.append(landed(g));
  }
  return p;
}
function landed(g) {
  const box = el('div', 'fbody'), rows = el('div', 'tr-rows'), few = chosen.more[g.key] || FEW, left = g.list.length - few, head = el('div', 'tr-row tr-top');
  head.append(said('sub', g.list.length > 1 ? 'The farthest off first' : ''), scale(view.top, true), said(''));
  rows.append(head);
  for (const s of g.list.slice(0, few)) {
    const k = 'story:' + s.id, b = keyed(k, button('tr-row', null, () => shelf.read(s.id, k))), what = said('what'), fig = said('fig');
    what.append(said('name', whole(s.name)), said('sub', whole(s.sub)), ...(s.why ? [said('sub', s.why.replace(/^(Above|Below) its range\. ?/, ''))] : []));
    fig.append(el('b', '', s.big), said('sub', s.off));
    b.append(what, strip(s, view.top, [s.ratio], missed(s)), fig);
    rows.append(b);
  }
  box.append(key(['band', 'The range estimated'], ['mid', 'Its middle'], ['dot' + (missed(g.list[0]) ? ' out' : ''), 'What the task used']), rows);
  if (left > 0) box.append(keyed('more:' + g.key, button('all', left <= MORE ? `Show the other ${left}` : `Show ${MORE} more of ${left}`, () => { chosen.more[g.key] = few + MORE; listed(); })));
  return box;
}

/* ---------- the line, and the past ---------- */

function test() {
  const ul = el('ul');
  for (const x of view.test.lines) {
    const li = el('li', x.state);
    li.append(said('bdg', STATE[x.state]), said('name', x.head), said('sub', x.text));
    ul.append(li);
  }
  return [ul, el('p', 'mut', 'Written down before any estimate was judged. On 25 December it was changed to count tasks in tens, in the order they began: the upper end of one task is over twice its middle, so no task alone could pass.' + (view.filtered ? ' This is always of all tasks.' : ''))];
}
/* while nothing is judged this stands in the list's place, with the switch */
function past(first) {
  const v = view.past, runs = el('div', 'tr-runs'), out = [el('p', 'mut', 'Each run of finished tasks was estimated from what had been finished before it began. A dot is one run: where what it used lies in its own range. ' + v.tried), runs];
  for (const r of v.rows) {
    const box = el('div', 'tr-run');
    box.append(el('h4', '', r.name), el('p', 'typical', `Typically ${r.typical}`), ...spread(r.places, v.from, v.to), el('p', 'sub', r.text));
    runs.append(box);
  }
  if (!first) return out;
  const p = panel('tr-past', 'Tried on past tasks', measure());
  p.append(el('p', 'tr-says', v.says), ...out);
  return p;
}
function how() {
  return [...(view.older ? [el('p', '', view.older)] : []), el('p', '', 'An estimate is made before the work begins, and every one is kept: when a task is estimated again, the last one counts. Once the task is finished, what it used is set beside it.'),
    el('p', '', chosen.what === 'units' ? '1 unit costs as much as a million fresh input tokens.' : 'Working time is a model or its tools at work, not the time until it is done. It is a rough figure.')];
}
function rest(first) {
  const row = (key, name, says, fill) => unfold(key, isOpen(key), press(key, isOpen(key), () => redraw('#tr-more', () => rest(first))), name, says, fill);
  const p = el('section', 'p folds');
  p.id = 'tr-more';
  p.append(...row('test', 'The line it has to pass', view.test.says, test), ...(!first && view.past ? row('past', 'Tried on past tasks', view.past.says, () => past(false)) : []), ...row('how', 'How it is counted', view.counted, how));
  return p;
}

/* ---------- those that are not judged ---------- */

function open_() {
  const p = panel('tr-open', 'Kept, not judged');
  view.open.forEach((g, i) => {
    const k = 'open:' + g.key, is = isOpen(k, view.filtered);
    p.append(counted(k, is, opened, g.name, '', g.stories.length));
    if (!is) return;
    const box = el('div', 'fbody'), list = el('div', 'tr-cells'), all = chosen.more[g.key], shown = all ? g.stories : g.stories.slice(0, SOME + 1);
    for (const s of shown) {
      const k = 'story:' + s.id, b = keyed(k, button('tr-cell', null, () => shelf.read(s.id, k))), what = said('what'), fig = said('fig');
      what.append(said('name', whole(s.name)), said('sub', whole(s.sub)));
      fig.append(el('b', '', s.big), said('sub', s.range));
      b.append(what, fig);
      list.append(b);
    }
    box.append(el('p', 'mut', g.text));
    if (view.same && i === view.open.length - 1) { const why = el('p', 'mut', view.same + ' '); why.append(way('why', 'See why on the Estimate page', 'estimate')); box.append(why); }
    box.append(list);
    if (g.stories.length > SOME + 1) box.append(keyed('more:' + g.key, button('all', all ? 'Show fewer' : `Show the other ${g.stories.length - shown.length}`, () => { chosen.more[g.key] = !all; opened(); })));
    p.append(box);
  });
  return p;
}

/* ---------- one story ---------- */

function way(k, text, href) {
  const a = keyed('d:' + k, el('a', 'go', whole(text)));
  a.href = href;
  a.addEventListener('click', e => {
    if (e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;                 // a new tab is the browser's
    e.preventDefault();
    if (shelf.is()) shelf.visit(href, 'd:' + k); else Shell.visit(href);
  });
  return a;
}
const story = mine => got && L.one(got, mine.id, chosen.what);
/* both measures side by side: what it used, what was estimated, and the ways to what it is made of */
function picture(mine) {
  const s = story(mine), on = el('div', 'tr-two'), box = el('div', 'tr'), ways = el('div', 'ways');
  for (const m of s.measures) {
    const box = el('div', 'tr-measure'), dl = el('dl');
    for (const [name, value] of [['Used', m.used || 'Not known yet'], ['Estimated', m.estimate], ['Likely', m.range || 'No range']]) dl.append(el('dt', '', name), el('dd', '', value));
    box.append(el('h3', '', WHAT[m.what]), strip(m, m.top, m.ratio == null ? [] : [m.ratio], missed(m)), dl);
    on.append(box);
  }
  if (s.measures[0].used != null) ways.append(way('cost', 'See its sessions and tokens', 'cost?task=' + encodeURIComponent(s.id)), ...(s.where === 'state' ? [way('proof', 'See its proof', 'proof?task=' + encodeURIComponent(s.id))] : []));
  else if (s.stands === 'waits') ways.append(way('estimate', 'Estimate it anew', 'estimate?stories=' + encodeURIComponent(s.id)));
  box.append(on, ...(ways.children.length ? [ways] : []));
  return box;
}
function part(id, s) {
  if (id === 'when') return [el('p', 'words', s.when), ...(s.again.length ? [el('p', 'words', `Estimated before that, and kept: ${s.again.join('; ')}.`)] : [])];
  const most = Math.max(...s.jobs.flatMap(j => [j.used, j.expected])), ul = el('ul', 'pt-jobs'), known = s.measures[0].used != null, amount = v => v ? L.amount(chosen.what, v) : 'none';
  for (const j of s.jobs) {
    const li = el('li'), meter = el('span', 'pt-meter'), i = el('i'), u = el('u');
    meter.setAttribute('aria-hidden', 'true');
    i.style.width = (known ? j.used : j.expected) / most * 100 + '%';
    if (known ? j.used : j.expected) meter.append(i);              // nothing has no bar
    if (known) { u.style.left = j.expected / most * 100 + '%'; meter.append(u); }
    li.append(said('', PointLogic.JOB[j.job]), el('b', '', amount(known ? j.used : j.expected)), meter, ...(known ? [said('sub', `expected ${amount(j.expected)}`)] : []));
    ul.append(li);
  }
  return [...(known ? [el('p', 'mut', 'The line marks what was expected.')] : []), ul];
}
const shelf = Screen.shelf({
  kind: 'Task', out: 'Back to the record', own: asked, address: addressOf, home: () => 'record', picture, page: () => render(),
  order(mine) {
    const lists = view ? [...view.lands.map(g => g.list), ...view.open.map(g => g.stories)] : [];
    return (lists.find(l => l.some(s => s.id === mine.id)) || []).map(s => s.id);
  },
  name: id => L.one(got, id).name,
  say(mine) {
    const s = story(mine);
    return s && { badge: ['', s.state], title: whole(s.name), facts: whole([s.titled && s.id, s.size == null ? 'no size' : PointLogic.sized(s.size), s.lane && nameOf('lane', s.lane)].filter(Boolean).join(' · ')), now: s.said, next: '', steps: [],
      parts: [...(s.jobs.length ? [{ id: 'jobs', name: s.measures[0].used != null ? 'Where it differed' : 'What is expected of each job', says: s.why }] : []), { id: 'when', name: 'When it was estimated', says: s.made }] };
  },
  fill: (id, mine) => part(id, story(mine)),
  error: mine => view && whole(`No estimate was kept for ${mine.id}.`),
});

/* ---------- reading and drawing ---------- */

const of = () => [got.seen, JSON.stringify([filter, chosen]), Shell.phone()].join('|');
const titled = () => Shell.title('Track record');
/* what only unfolds: its panel alone is drawn again */
function redraw(where, draw) {
  const held = document.activeElement && document.activeElement.dataset.k;
  $(where).replaceWith(draw());
  drawn = of();
  shelf.focusOn(held);
}
const listed = () => redraw('#tr-list', judged), opened = () => redraw('#tr-open', open_);
function draw() {
  const v = view = L.view(got, filter, chosen.what);
  Shell.headline(whole(v.headline), v.subLine);
  titled();
  if (got.stories.length) filters.draw(v, 'Every estimate'); else filters.hide();
  const grid = el('div', 'grid tr'), first = !v.tally.all && !!v.past;
  if (v.sessions.length) grid.append(first ? past(true) : judged(), rest(first), ...(v.open.length ? [open_()] : []));
  else grid.append(el('p', 'none', v.filtered ? 'No task fits what is chosen.' : 'It fills once a task that waits has an estimate.'), ...(v.past ? [past(true)] : []));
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
function changed() {
  Object.assign(chosen, fresh());
  render();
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
  const { open: left, row: from, story, ...rest } = was || {};
  Object.assign(chosen, fresh(), rest);
  if (was) filter.story = story || null;                      // Cost chose the story it was opened on for every page: Back takes it off again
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
    const now = await Shell.read('record.json' + (got ? '?seen=' + encodeURIComponent(got.seen) : ''));
    if (mine !== reads) return;
    const news = !now.same || !view;
    got = now.same ? { ...got, ...now } : now;
    Shell.unread(null);
    if (news) render();                                // so the page does not move while it is read
  } catch (error) {
    if (mine !== reads) return;
    render();
    Shell.unread(error, got && got.collected_at, 'record');
    if (!got) { Shell.headline('The track record cannot be shown.'); filters.hide(); }
  }
}

Shell.page('record', {
  open,
  close() { leave(); drawn = null; },
  changed,
  tick: load,
  key: e => Screen.key(e),
  kept: how => ({ what: chosen.what, more: { ...chosen.more }, folds: { ...chosen.folds }, story: filter.story, ...shelf.kept(how) }),
});
})();
