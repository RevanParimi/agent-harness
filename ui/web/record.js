/* The Track record page: every estimate kept before the work began against what the work used, the farthest off first; the line it has to pass;
   how it did on past stories; and the estimates that cannot be judged yet. One story has an address (?story=…). It draws what recordlogic.js
   worked out from record.json. Everything from the records is put on the page as text, never as HTML. */
(function () {
'use strict';
const L = RecordLogic, { $, el, button, keyed, tip, segmented, nameOf } = Parts;
const { filters } = Shell, { filter } = filters;
const FEW = 8, MORE = 20, SOME = 5, NAMES = 6;        // of the judged and of a group that waits, shown before "more"; and how many half ranges a scale may span with all its names
const WHAT = { units: 'Units', hours: 'Working time' }, LAND = { all: 'All', over: 'Above', inside: 'Inside', under: 'Below' };
const STATE = { met: 'Met', not: 'Not met', open: 'Open' };

const chosen = { what: 'units', land: 'all', shown: FEW, more: {} };          // Back brings it again
let got = null, view = null, reads = 0, reading = null;       // reading: the story being read, { id, from }

const asked = () => new URLSearchParams(location.search).get('story');
const addressOf = id => 'record?story=' + encodeURIComponent(id);
const whole = text => text.replace(/([A-Z\d])-(?=[A-Z\d])/g, '$1\u2060-\u2060');              // a story's name stays on one line
const said = (cls, text) => el('span', cls, text);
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
function strip(x, top, dots) {
  const s = said('tr-strip'), plot = said('tr-plot');
  if (x.to != null) { const r = el('i', 'band'); r.style.left = at(x.from, top); r.style.width = (x.to - x.from) / top * 100 + '%'; plot.append(r); }
  const m = el('i', 'mid');
  m.style.left = at(1, top);
  plot.append(m);
  dots.forEach(d => { const i = el('i', 'dot' + (d > top ? ' edge' : '')); i.style.left = at(d, top); plot.append(i); });
  s.append(plot);
  s.setAttribute('aria-hidden', 'true');
  return s;
}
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
function scale(top) {
  const line = said('tr-scale'), plot = said('tr-plot'), step = Math.ceil((top - 1) / 4) || 1;
  const add = (x, text) => { const t = said('', text); t.style.left = at(x, top); plot.append(t); };
  add(0, '0');
  add(1, 'estimated');
  for (let x = 1 + step; x <= top; x += step) add(x, `${x} times`);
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

function judged() {
  const p = panel('tr-list', 'Estimated, and what it used', measure()), v = view;
  if (!v.tally.all) { p.append(el('p', 'tr-says', v.filtered ? 'None of these is judged yet.' : 'The first ones appear here once a story with an estimate is finished.')); return p; }
  if (v.tallyLine) p.append(el('p', 'tr-says', v.tallyLine));
  if (v.older) p.append(el('p', 'mut tr-more', v.older));
  const lands = segmented(Object.fromEntries(Object.entries(LAND).map(([k, name]) => [k, `${name} (${v.tally[k]})`])), chosen.land, k => { chosen.land = k; chosen.shown = FEW; render(); }, 'Landed');
  Object.keys(LAND).forEach((k, i) => { lands.children[i].disabled = !v.tally[k]; });
  p.append(lands);
  p.append(key(['band', 'The range estimated'], ['mid', 'Its middle'], ['dot', 'What the story used']));
  const rows = el('div', 'tr-rows'), left = v.list.length - chosen.shown;
  const head = el('div', 'tr-row tr-top');
  head.append(said('sub', v.list.length > 1 ? 'The farthest off first' : ''), scale(v.top), said(''));
  rows.append(head);
  for (const s of v.list.slice(0, chosen.shown)) {
    const k = 'story:' + s.id, b = keyed(k, button('tr-row', null, () => read(s.id, k))), what = said('what'), fig = said('fig');
    if (reading && reading.id === s.id) b.classList.add('on');
    what.append(said('name', whole(s.name)), said('sub', whole(s.sub)), ...(s.why ? [said('sub', s.why)] : []));
    fig.append(el('b', '', s.big), said('sub', s.off));
    b.append(what, strip(s, v.top, [s.ratio]), fig);
    rows.append(b);
  }
  p.append(rows);
  if (left > 0) p.append(keyed('more:list', button('all', left <= MORE ? `Show the other ${left}` : `Show ${MORE} more of ${left}`, () => { chosen.shown += MORE; render(); })));
  p.append(el('p', 'mut foot', chosen.what === 'units' ? '1 unit costs as much as a million fresh input tokens.' : 'Working time is a model or its tools at work, not the time until it is done. It is a rough figure.'));
  return p;
}

/* ---------- the line, and the past ---------- */

function test() {
  const p = panel('tr-test', 'The line it has to pass'), ul = el('ul');
  p.append(el('p', 'tr-says', view.test.says));
  for (const x of view.test.lines) {
    const li = el('li', x.state);
    li.append(said('bdg', STATE[x.state]), said('name', x.head), said('sub', x.text));
    ul.append(li);
  }
  p.append(ul, el('p', 'mut foot', 'Written down before any estimate was judged. On 25 December it was changed to count stories in tens, in the order they began: the upper end of one story is over twice its middle, so no story alone could pass.' + (view.filtered ? ' This is always of all stories.' : '')));
  return p;
}
/* while nothing is judged this stands in the list's place, with the switch */
function past(first) {
  const v = view.past, p = panel('tr-past', 'Tried on past stories', ...(first ? [measure()] : [])), runs = el('div', 'tr-runs');
  p.classList.toggle('first', first);
  p.append(el('p', 'tr-says', v.says), el('p', 'mut', 'Each run of finished stories was estimated from what had been finished before it began. A dot is one run: where what it used lies in its own range. ' + v.tried));
  for (const r of v.rows) {
    const box = el('div', 'tr-run');
    box.append(el('h3', '', r.name), el('p', 'typical', `Typically ${r.typical}`), ...spread(r.places, v.from, v.to), el('p', 'sub', r.text));
    runs.append(box);
  }
  p.append(runs);
  return p;
}

const side = (...panels) => { const box = el('div', 'tr-side'); box.append(...panels.filter(Boolean)); return box; };

/* ---------- those that are not judged ---------- */

function open_() {
  const p = panel('tr-open', 'Kept, not judged');
  p.append(el('p', 'mut', 'An estimate is made before the work begins, and every one is kept: when a story is estimated again, the last one counts. Once the story is finished, what it used is set beside it.'));
  if (view.same) { const more = el('p', 'mut tr-more', view.same + ' '); more.append(way('why', 'See why on the Estimate page', 'estimate')); p.append(more); }
  for (const g of view.open) {
    const box = el('div', 'tr-group'), head = el('div', 'tr-head'), list = el('div', 'tr-cells'), all = chosen.more[g.key], shown = all ? g.stories : g.stories.slice(0, SOME + 1);
    head.append(el('h3', '', g.name), said('sub', String(g.stories.length)));
    for (const s of shown) {
      const k = 'story:' + s.id, b = keyed(k, button('tr-cell', null, () => read(s.id, k))), what = said('what'), fig = said('fig');
      if (reading && reading.id === s.id) b.classList.add('on');
      what.append(said('name', whole(s.name)), said('sub', whole(s.sub)));
      fig.append(el('b', '', s.big), said('sub', s.range));
      b.append(what, fig);
      list.append(b);
    }
    box.append(head, el('p', 'mut', g.text), list);
    if (g.stories.length > SOME + 1) box.append(keyed('more:' + g.key, button('all', all ? 'Show fewer' : `Show the other ${g.stories.length - shown.length}`, () => { chosen.more[g.key] = !all; render(); })));
    p.append(box);
  }
  return p;
}

/* ---------- one story ---------- */

function read(id, from) {
  reading = { id, from: from || (reading && reading.from) || 'story:' + id };
  render();
  $('#detail .dx').focus({ preventScroll: true });
}
function shut() {
  const { from } = reading;
  reading = null;
  render();
  if (asked() && !Shell.left()) Shell.move('record', () => {}, { instead: true });
  const again = from && document.querySelector(`[data-k="${CSS.escape(from)}"]`);
  if (again) again.focus({ preventScroll: true });
}
function way(k, text, href) {
  const a = keyed('d:' + k, el('a', 'go', whole(text)));
  a.href = href;
  a.addEventListener('click', e => {
    if (e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;                 // a new tab is the browser's
    e.preventDefault();
    Shell.visit(href);
  });
  return a;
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
  root.setAttribute('aria-label', 'Story');
  const top = el('div', 'dtop'), s = L.one(got, reading.id, chosen.what);
  top.append(keyed('d:back', button('dx', 'Back to the record', shut)));
  root.append(top);
  if (!s) { root.append(el('p', 'mut', whole(`No estimate was kept for ${reading.id}.`))); return; }
  root.append(said('bd', s.state), el('h2', '', whole(s.name)), el('p', 'mut', whole([s.titled && s.id, s.size == null ? 'no size' : PointLogic.sized(s.size), s.lane && nameOf('lane', s.lane)].filter(Boolean).join(' · '))), el('p', 'trust', s.said));
  for (const m of s.measures) {
    const box = el('div', 'tr-measure');
    box.append(el('h3', '', WHAT[m.what]), strip(m, m.top, m.ratio == null ? [] : [m.ratio]));
    const dl = el('dl');
    for (const [name, value] of [['Used', m.used || 'Not known yet'], ['Estimated', m.estimate], ['Likely', m.range || 'No range']]) dl.append(el('dt', '', name), el('dd', '', value));
    box.append(dl);
    root.append(box);
  }
  if (s.jobs.length) {
    const most = Math.max(...s.jobs.flatMap(j => [j.used, j.expected])), ul = el('ul', 'pt-jobs'), known = s.measures[0].used != null;
    for (const j of s.jobs) {
      const li = el('li'), meter = el('span', 'pt-meter'), i = el('i'), u = el('u');
      meter.setAttribute('aria-hidden', 'true');
      i.style.width = (known ? j.used : j.expected) / most * 100 + '%';
      if (known ? j.used : j.expected) meter.append(i);              // nothing has no bar
      if (known) { u.style.left = j.expected / most * 100 + '%'; meter.append(u); }
      const amount = v => v ? L.amount(chosen.what, v) : 'none';
      li.append(said('', PointLogic.JOB[j.job]), el('b', '', amount(known ? j.used : j.expected)), meter, ...(known ? [said('sub', `expected ${amount(j.expected)}`)] : []));
      ul.append(li);
    }
    root.append(el('h3', '', known ? 'Where it differed' : 'What is expected of each job'), ...(known ? [el('p', 'mut', 'The line marks what was expected.')] : []), ul);
  }
  root.append(el('h3', '', 'On record'), el('p', 'words', s.when));
  if (s.again.length) root.append(el('p', 'words', `Estimated before that, and kept: ${s.again.join('; ')}.`));
  if (s.measures[0].used != null) root.append(way('cost', 'See its sessions and tokens', 'cost?task=' + encodeURIComponent(s.id)), ...(s.where === 'state' ? [way('proof', 'See its proof', 'proof?task=' + encodeURIComponent(s.id))] : []));
  else if (s.stands === 'waits') root.append(way('estimate', 'Estimate it anew', 'estimate?stories=' + encodeURIComponent(s.id)));
  root.scrollTop = same ? scrolled : 0;
}

/* ---------- reading and drawing ---------- */

function draw() {
  let v = view = L.view(got, filter, chosen.what, chosen.land);
  if (chosen.land !== 'all' && !v.tally[chosen.land]) { chosen.land = 'all'; v = view = L.view(got, filter, chosen.what); }
  Shell.headline(whole(v.headline), v.subLine);
  Shell.title('Track record');
  if (got.stories.length) filters.draw(v, 'Every estimate'); else filters.hide();
  const grid = el('div', 'grid tr'), first = !v.tally.all && !!v.past;
  if (v.sessions.length) grid.append(first ? past(true) : judged(), side(test(), !first && v.past && past(false)), ...(v.open.length ? [open_()] : []));
  else grid.append(el('p', 'none', v.filtered ? 'No story fits what is chosen.' : 'It fills once a story that waits has an estimate.'), ...(v.past ? [past(true)] : []));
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
function changed() {
  chosen.shown = FEW;
  render();
}
function leave() {
  reads++;
  view = reading = null;
  $('#detail').classList.remove('slip');
  tip(null);
}
function open(was) {
  leave();
  if (was) { const { story, ...rest } = was; Object.assign(chosen, rest, { more: { ...rest.more } }); filter.story = story; } else Object.assign(chosen, { land: 'all', shown: FEW, more: {} });       // Cost chose the story it was opened on for every page: Back takes it off again
  if (got) render();
  else {
    $('#page').textContent = '';
    Shell.headline('Comparing the estimates…');
  }
  const id = asked(), show = () => id && got && asked() === id && !reading && read(id);
  show();
  return load().then(show);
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

Shell.page('record', { open, close: leave, changed, tick: load, kept: () => ({ ...chosen, more: { ...chosen.more }, story: filter.story }) });
})();
