/* The Story points page: what stories of each size took, whether two sizes can be told apart, the stories that broke the pattern, and whether
   the points help to estimate. One story has an address (?story=…). It draws what pointlogic.js worked out from points.json.
   Everything from the records is put on the page as text, never as HTML. */
(function () {
'use strict';
const L = PointLogic, { percent, axis } = CostLogic, { tokens } = SessionLogic;
const { $, el, button, keyed, tip, segmented, nameOf, stepFor } = Parts;
const { filters } = Shell, { filter } = filters;
const FEW = 6, MORE = 20;                  // of a list, shown before "more"
const LANES = 5;                           // rows of dots in one size, so that neighbours do not lie on each other
const WHAT = { tokens: 'Tokens', hours: 'Working time' }, SIDE = { over: 'Took far more', under: 'Took far less' };

const chosen = { what: 'tokens', side: 'over', more: {} };          // Back brings it again
let got = null, view = null, reads = 0, reading = null, picked = null;       // reading: the story being read, { id, from }; picked: the dot a finger chose

const asked = () => new URLSearchParams(location.search).get('story');
const addressOf = id => 'points?story=' + encodeURIComponent(id);
const whole = text => text.replace(/([A-Z\d])-(?=[A-Z\d])/g, '$1\u2060-\u2060');              // a story's name stays on one line
const words = (cls, text) => el('span', cls, text);
const amount = v => L.amount(chosen.what, v);
const outOf = share => `${Math.round(share * 100)} of 100`;
const mouse = e => e.pointerType === 'mouse';

const panel = (id, title, ...more) => {
  const p = el('section', 'p'), head = el('div', 'ph');
  p.id = id;
  head.append(el('h2', '', title), ...more);
  p.append(head);
  return p;
};

/* ---------- the sizes: a dot for each story, the middle half as a bar, the typical one as a line ---------- */

const ticks = top => chosen.what === 'tokens' ? axis(top) : (() => { const s = stepFor(top), out = []; for (let a = 0; a <= top; a += s) out.push({ at: a, text: a ? +a.toFixed(1) + ' h' : '0' }); return out; })();

function sizes() {
  const p = panel('pt-sizes', 'What stories of each size took', segmented(WHAT, chosen.what, k => { chosen.what = k; chosen.more = {}; picked = null; render(); }, 'Measure'));
  const { rows, top } = view, first = rows[0], key = el('p', 'pt-key'), at = v => v / top * 100 + '%';
  const one = (cls, text) => { const s = words('', text); s.prepend(el('i', cls)); key.append(s); };
  one('dot', 'One story');
  if (!first.few) { one('half', 'The middle half'); one('typ', 'The typical one'); }
  const last = rows[rows.length - 1], fold = +(last.points / first.points).toFixed(1);
  if (!first.few && rows.length > 1) one('prom', `Where it would be if ${L.sized(last.points)} were ${fold} times ${L.sized(first.points)}`);
  p.append(key);

  const told = el('p', 'told'), go = keyed('open:dot', button('rest', 'See this story', () => read(picked, 'open:dot'))), marks = new Map();
  told.setAttribute('aria-live', 'polite');
  const hint = 'Each dot is one finished story, with everything it took from its first session to its last.';
  const say = d => `${whole(d.id)}: ${amount(d.value)}${d.title ? `. ${d.title}` : ''}`;
  const light = id => { for (const [k, m] of marks) m.classList.toggle('on', k === id); };
  const box = el('div', 'pt-rows'), foot = el('div', 'tell');
  // under the row that was tapped, or a thumb would not see it: on a phone the foot of the panel is off the screen
  const pick = (d, row) => {
    picked = d && picked !== d.id ? d.id : null;
    if (picked && row) row.after(foot); else box.after(foot);
    foot.classList.toggle('here', !!(picked && row));
    light(picked);
    told.textContent = picked ? say(d) : hint;
    go.hidden = !picked;
  };

  for (const r of rows) {
    const row = el('div', 'pt-row' + (r.on ? ' on' : '')), name = keyed('size:' + r.points, button('pt-size', null, () => toggle(r.points))), track = el('div', 'pt-track'), plot = el('div', 'pt-plot'), fig = el('div', 'pt-fig');
    name.append(el('strong', '', L.sized(r.points)), words('sub', L.some(r.n, 'story')));
    name.setAttribute('aria-pressed', r.on);
    if (!r.few) {
      const half = el('i', 'half');
      half.style.left = at(r.low);
      half.style.width = at(r.high - r.low);
      plot.append(half);
    }
    const all = [...r.dots, ...r.beyond];
    r.dots.forEach((d, i) => {
      const m = el('i', 'dot');
      m.style.left = at(d.value);
      m.style.top = 14 + i * 2 % LANES * 18 + '%';
      marks.set(d.id, m);
      plot.append(m);
    });
    if (r.promise != null && r !== first && r.promise <= top) { const m = el('i', 'prom'); m.style.left = at(r.promise); plot.append(m); }
    if (!r.few) { const m = el('i', 'typ'); m.style.left = at(r.typical); plot.append(m); }
    track.append(plot);
    if (r.beyond.length) { const more = el('span', 'pt-more', '+' + r.beyond.length); marks.set(r.beyond[r.beyond.length - 1].id, more); track.append(more); }
    track.setAttribute('role', 'img');
    track.setAttribute('aria-label', `${L.sized(r.points)}: ${L.some(r.n, 'story')}` + (r.few ? '.' : `, a typical one ${amount(r.typical)}, the middle half ${amount(r.low)} to ${amount(r.high)}.`)
      + (r.beyond.length ? ` ${r.beyond.length} took more than ${amount(top)}, up to ${amount(r.beyond[r.beyond.length - 1].value)}.` : ''));
    // the dot nearest to the pointer; past the edge, the largest
    const near = e => {
      const b = plot.getBoundingClientRect(), x = e.clientX - b.left, y = e.clientY - b.top;
      if (x > b.width + 2 && r.beyond.length) return r.beyond[r.beyond.length - 1];
      let best = null, least = Infinity;
      r.dots.forEach((d, i) => { const dx = d.value / top * b.width - x, dy = (14 + i * 2 % LANES * 18) / 100 * b.height - y, far = dx * dx + dy * dy; if (far < least) { least = far; best = d; } });
      return best || all[0];
    };
    track.onpointermove = e => {
      if (!mouse(e)) return;
      const d = near(e), past = r.beyond.includes(d);
      light(d.id);
      tip(whole(d.id), `${amount(d.value)}${past && r.beyond.length > 1 ? `, the largest of ${r.beyond.length} past the edge` : ''}${d.title ? '. ' + d.title : ''}`, e.clientX, e.clientY);
    };
    track.onpointerleave = e => { if (mouse(e)) { light(picked); tip(null); } };
    // as on every chart: a mouse has read it already, so its click opens; a finger's tap says what it is, with the way there
    track.onclick = e => { const d = near(e); if (mouse(e)) { tip(null); read(d.id, 'size:' + r.points); } else { pick(d, row); if (picked) foot.scrollIntoView({ block: 'nearest' }); } };
    if (r.few) fig.append(...(r.n === 1 ? [el('b', '', amount(all[0].value)), words('sub', 'the only one')] : [el('b', '', '–'), words('sub', 'too few')]));
    else fig.append(el('b', '', amount(r.typical)), words('sub', r === first || r.times == null ? 'typical' : `${r.times.toFixed(1)} times ${L.sized(first.points)}`));
    row.append(name, track, fig);
    box.append(row);
  }
  const line = el('div', 'pt-axis'), scale = el('div', 'pt-plot');
  line.setAttribute('aria-hidden', 'true');
  for (const t of ticks(top)) { const s = words('', t.text); s.style.left = at(t.at); scale.append(s); }
  line.append(scale);
  box.append(line);
  foot.append(told, go);
  p.append(box);
  // the dot a finger chose, or the one story that the filter leaves
  const want = picked || (view.filtered && view.sessions.length === 1 ? view.sessions[0].id : null), i = rows.findIndex(r => [...r.dots, ...r.beyond].some(d => d.id === want));
  picked = null;
  pick(i < 0 ? null : [...rows[i].dots, ...rows[i].beyond].find(d => d.id === want), i < 0 ? null : box.children[i]);

  const few = view.few.map(x => `${L.some(x.n, 'story')} of ${L.sized(x.points)}`), { late, none, steps } = view.left, out = [];
  if (few.length) out.push(`Not drawn, as too few: ${L.and(few)}.`);
  if (view.untimed) out.push(`For ${L.some(view.untimed, 'story')} the time is not recorded.`);
  if (!view.filtered && (late || none || steps)) out.push(`Left out: ${L.and([none && `${L.some(none, 'finished task')} that never had points`, late && `${none ? '' : 'finished stories, '}${late} that got them only after the work had begun`, steps && `${L.some(steps, 'step')} of larger cards`].filter(Boolean))}.`);
  if (chosen.what === 'hours') out.push('Working time is a rough figure: a wait hidden inside a script counts as work.');
  if (out.length) p.append(el('p', 'mut foot', out.join(' ')));
  return p;
}
function toggle(points) {
  const k = String(points);
  filter.points = filter.points.includes(k) ? filter.points.filter(x => x !== k) : [...filter.points, k];
  changed();
}

/* ---------- can two sizes be told apart ---------- */

function pairs() {
  const p = panel('pt-pairs', 'Can two sizes be told apart?'), took = chosen.what === 'tokens' ? 'more tokens' : 'longer';
  if (!view.pairs.length) { p.append(el('p', 'mut', `It takes two sizes with ${L.LEAST} stories each.`)); return p; }
  p.append(el('p', 'mut', `Take one story of each size. How often did the larger one take ${took}? By chance it would be 50 of 100.`));
  const ul = el('ul');
  for (const x of view.pairs) {
    const li = el('li', x.says === 'same' ? 'unsure' : ''), bar = el('span', 'pt-half'), fill = el('i');
    fill.style.width = x.share * 100 + '%';
    bar.append(fill, el('u'));
    bar.setAttribute('aria-hidden', 'true');
    li.append(words('name', `${x.b} against ${L.sized(x.a)}`), el('b', '', outOf(x.share)), bar, words('sub', x.says === 'same' ? 'No clear difference' : x.says === 'less' ? 'Clearly the other way round' : 'Clearly different'));
    ul.append(li);
  }
  p.append(ul);
  if (chosen.what === 'tokens' && view.weighed != null) p.append(el('p', 'mut foot', `Over all sizes it is ${outOf(view.overall)}. Weighed by price, where text read again counts far less, it is ${Math.round(view.weighed * 100)}${view.dearer.length ? `, and ${L.and(view.dearer.map(x => `${x.b} against ${L.sized(x.a)}`))} ${view.dearer.length > 1 ? 'are' : 'is'} then clearly different` : ''}.`));
  return p;
}

/* ---------- the stories that broke the pattern ---------- */

/* what it took, on one scale for the list, with a line where its size's typical story lies */
function against(value, usual, top) {
  const m = el('span', 'pt-meter'), i = el('i');
  m.setAttribute('aria-hidden', 'true');
  i.style.width = Math.min(1, value / top) * 100 + '%';
  if (value) m.append(i);                                  // nothing has no bar
  if (usual != null) { const u = el('u'); u.style.left = Math.min(1, usual / top) * 100 + '%'; m.append(u); }
  return m;
}
function broke() {
  const list = view[chosen.side], p = panel('pt-broke', 'The stories that broke the pattern',
    segmented(Object.fromEntries(Object.entries(SIDE).map(([k, v]) => [k, `${v} (${view[k].length})`])), chosen.side, k => { chosen.side = k; chosen.more = {}; render(); }, 'List'));
  if (view.brokeLine) p.append(el('p', 'pt-says', view.brokeLine));
  if (!list.length) { p.append(el('p', 'mut', `${view.filtered ? 'None of these' : 'No story'} took ${chosen.side === 'over' ? 'more than twice' : 'less than half of'} what is typical of its size.`)); return p; }
  p.append(el('p', 'mut', `${chosen.side === 'over' ? 'These took more than twice' : 'These took less than half of'} the typical, the farthest first.`));
  if (chosen.side === 'over' && list.length > 1) {
    const [a, ...rest] = view.causes;
    p.append(el('p', 'pt-why', `What went furthest past the usual: ${[`${L.JOB[a.job].toLowerCase()} in ${a.n}`, ...rest.map(x => `${L.JOB[x.job].toLowerCase()} in ${x.n}`)].join(', ')}.`));
  }
  const top = Math.max(...list.flatMap(s => [s.value, s.typical])), shown = chosen.more[chosen.side] || FEW, left = list.length - shown;
  for (const s of list.slice(0, shown)) {
    const k = 'story:' + s.id, b = keyed(k, button('tk flat pt-st', null, () => read(s.id, k))), what = words('what'), fig = words('fig');
    if (reading && reading.id === s.id) b.classList.add('on');
    what.append(words('name', whole(s.title || s.id)), words('sub', whole(`${s.title ? s.id + ' · ' : ''}${L.sized(s.points)}`)), words('sub', L.why(s, chosen.what)));
    fig.append(el('b', '', amount(s.value)), words('sub', L.far(s.ratio) + (s.ratio > 1 ? ' the typical' : ' of the typical')));
    b.append(what, against(s.value, s.typical, top), fig);
    p.append(b);
  }
  if (left > 0) p.append(keyed('more:broke', button('all', left <= MORE ? `Show the other ${left}` : `Show ${MORE} more of ${left}`, () => { chosen.more[chosen.side] = shown + MORE; render(); })));
  return p;
}

/* ---------- would they help to estimate ---------- */

function better() {
  const box = el('div', 'pt-side'), f = view.foretell, r = view.rule;
  if (f) {
    const p = panel('pt-foretell', 'Do they help to estimate?'), dl = el('dl'), top = Math.max(f.with, f.without, 1);
    p.append(el('p', 'pt-says', f.head));
    for (const [name, v] of [['Points not used', f.without], ['Points used', f.with]]) dl.append(el('dt', '', name), el('dd', '', `${percent(v)} off`), against(v, null, top));
    p.append(dl, el('p', 'mut foot', `Half of the estimates missed by more than this. The newest ${f.newest} stories were estimated from the ${f.older} before them. ${f.says === 'unsure' ? `The gap between the two may be chance: ${f.newest} stories are too few to tell.` : 'Chance would seldom make a gap this large.'}`));
    box.append(p);
  }
  if (r) {
    const p = panel('pt-rule', 'Would a stricter rule help?'), a = Math.round(r.ours * 100), b = Math.round(r.theirs * 100);
    p.append(el('p', 'pt-says', r.head),
      el('p', '', `Two models sized ${L.some(r.n, 'story')} from the cards by one written rule, without seeing our points. They agreed on ${r.same}${r.step ? ` and were one step apart on ${r.step}` : ''}. The larger size took ${chosen.what === 'tokens' ? 'more tokens' : 'longer'} in ${b} of 100 pairs, with our points in ${a}.`));
    box.append(p);
  }
  if (view.filtered && box.children.length) box.prepend(el('p', 'mut', 'These two are always of all stories.'));
  return box.children.length ? box : null;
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
  if (asked() && !Shell.left()) Shell.move('points', () => {}, { instead: true });
  const again = from && document.querySelector(`[data-k="${CSS.escape(from)}"]`);
  if (again) again.focus({ preventScroll: true });
}
function way(key, text, href) {
  const a = keyed('d:' + key, el('a', 'go', whole(text)));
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
  top.append(keyed('d:back', button('dx', 'Back to the sizes', shut)));
  root.append(top);
  if (!s) { root.append(el('p', 'mut', whole(`${reading.id} is not among the finished stories that had points before their work began.`))); return; }
  const m = s.measures.find(m => m.what === chosen.what), said = m.value == null ? 'Its working time is not recorded.'
    : m.ratio == null ? `It took ${amount(m.value)}. ${s.of === 1 ? 'No other story has' : `Only ${s.of} stories have`} ${L.sized(s.points)}, so nothing is typical of its size.`
      : `It took ${amount(m.value)}, ${m.ratio >= 1.05 ? `${L.far(m.ratio)} what is typical of its size` : m.ratio <= .95 ? `${L.far(m.ratio)} of what is typical of its size` : 'as is typical of its size'}.`;
  root.append(words('bd', L.sized(s.points)), el('h2', '', whole(s.title || s.id)), el('p', 'mut', whole([s.title && s.id, nameOf('lane', s.lane), 'mostly ' + nameOf('model', s.model), 'finished ' + Shell.dateOf(SessionLogic.dayOf(s.at))].filter(Boolean).join(' · '))), el('p', 'trust', said));
  if (s.now != null) root.append(el('p', 'words', `Its size was changed later: the plan now says ${L.sized(s.now)}.`));

  const table = el('table', 'pt-table'), head = el('tr');
  head.append(el('td'), ...['This story', `Typical of ${L.sized(s.points)}`].map(t => { const th = el('th', '', t); th.scope = 'col'; return th; }));
  table.append(head);
  for (const x of s.measures) {
    const row = el('tr'), th = el('th', '', WHAT[x.what]);
    th.scope = 'row';
    row.append(th, el('td', '', x.value == null ? 'Not recorded' : L.amount(x.what, x.value)), el('td', '', x.typical == null ? '–' : L.amount(x.what, x.typical)));
    table.append(row);
  }
  root.append(table);
  if (s.jobs.length && m.value != null) {
    const most = Math.max(...s.jobs.flatMap(j => [j.value, j.usual || 0])), ul = el('ul', 'pt-jobs');
    for (const j of s.jobs) {
      const li = el('li');
      li.append(words('', L.JOB[j.job]), el('b', '', j.value ? amount(j.value) : 'none'), against(j.value, j.usual, most));
      if (j.usual != null) li.append(words('sub', j.usual ? `usually ${amount(j.usual)}` : 'usually none'));
      ul.append(li);
    }
    root.append(el('h3', '', 'Where it went'), el('p', 'mut', (m.ratio == null ? '' : 'The line marks what is usual for its size.') + (chosen.what === 'hours' ? ' Work done side by side counts in each.' : '')), ul);
  }
  const facts = [L.some(s.sessions, 'session') + ' and their helpers worked on it.', s.waiting ? `Its sessions also waited ${L.duration(s.waiting)}, which is not in its working time.` : ''].filter(Boolean).join(' ');
  root.append(el('h3', '', 'Also on record'), el('p', 'words', facts));
  const rule = L.ruled(s);
  if (rule) root.append(el('p', 'words', rule));
  root.append(way('cost', 'See its sessions and tokens', 'cost?task=' + encodeURIComponent(s.id)), way('proof', 'See its proof', 'proof?task=' + encodeURIComponent(s.id)));
  root.scrollTop = same ? scrolled : 0;
}

/* ---------- reading and drawing ---------- */

function draw() {
  const v = view = L.view(got, filter, chosen.what);
  Shell.headline(whole(v.headline.replace(/(\d,?) (?=[a-z\d])/g, '$1\u00a0')), v.subLine);
  Shell.title('Story points');
  if (v.all.length) filters.draw(v, 'Every finished story'); else filters.hide();
  const grid = el('div', 'grid');
  if (v.sessions.length) { const last = better(); grid.append(sizes(), pairs(), broke(), ...(last ? [last] : [])); }
  else grid.append(el('p', 'none', v.filtered ? 'No story fits what is chosen.' : 'It fills once stories with points have finished.'));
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
/* a filter that leaves none on the side of the list on screen shows the other */
function turn() {
  if (!got) return;
  const v = L.view(got, filter, chosen.what), other = chosen.side === 'over' ? 'under' : 'over';
  if (v.filtered && !v[chosen.side].length && v[other].length) chosen.side = other;
}
function changed() {
  chosen.more = {};
  picked = null;
  turn();
  render();
}

function leave() {
  reads++;
  view = reading = picked = null;
  $('#detail').classList.remove('slip');
  tip(null);
}

function open(was) {
  leave();
  if (was) { const { story, ...rest } = was; Object.assign(chosen, rest, { more: { ...rest.more } }); filter.story = story; } else chosen.more = {};       // Cost chose the story it was opened on for every page: Back takes it off again
  if (got) render();
  else {
    $('#page').textContent = '';
    Shell.headline('Comparing the sizes…');
  }
  const id = asked(), show = () => id && got && asked() === id && !reading && read(id);
  show();
  return load().then(show);
}

async function load() {
  const mine = ++reads;
  try {
    const now = await Shell.read('points.json' + (got ? '?seen=' + encodeURIComponent(got.seen) : ''));
    if (mine !== reads) return;
    const news = !now.same || !view;
    got = now.same ? { ...got, ...now } : now;
    Shell.unread(null);
    if (news) { turn(); render(); }                                // so the page does not move while it is read
  } catch (error) {
    if (mine !== reads) return;
    render();
    Shell.unread(error, got && got.collected_at, 'record');
    if (!got) { Shell.headline('The story points cannot be shown.'); filters.hide(); }
  }
}

Shell.page('points', { open, close: leave, changed, tick: load, kept: () => ({ ...chosen, more: { ...chosen.more }, story: filter.story }) });
})();
