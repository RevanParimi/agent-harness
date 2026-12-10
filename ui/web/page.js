/* The Tonight page. It draws what logic.js worked out from night.json. Everything from the log is
   put on the page as text (textContent), never as HTML. */
(function () {
'use strict';
const { hm, dur, barOf, BUDGET } = Logic;
const RELOAD_MS = 60000;

const RESULT = { done: 'Completed', you: 'Needs you', failed: 'Failed', back: 'Sent back', handed: 'Handed over', running: 'Running' };
const MARK = { you: '?', failed: '✕' };
const NAMES = {
  work: { build: 'Build', review: 'Review', care: 'Upkeep', unknown: 'Not recorded' },
  result: RESULT,
  model: { opus: 'Opus', sonnet: 'Sonnet', unknown: 'Not recorded' },
};
const GREY = '#C9C5D8';
const COLOUR = {
  work: { build: '#6D44C9', review: '#2A8FCB', care: '#CF5A9A' },
  result: { done: '#12A594', you: '#EDB11E', failed: '#D2334C', back: '#4D4670', handed: '#8E86A8', running: '#655F80' },
  model: { opus: '#3A2670', sonnet: '#A08BE0' },
};
const colour = (group, key) => COLOUR[group][key] || GREY;
const nameOf = (group, key) => NAMES[group][key] || key;
const STRIPES = 'repeating-linear-gradient(45deg,#655F80 0 2px,#fff 2px 5px)';
const paint = result => result === 'running' ? STRIPES : colour('result', result);

/* what the viewer chose; it survives the reload every minute */
const chosen = { measure: 'ctx', by: 'work', sort: 'late', allSessions: false, allQuestions: false };
let view = null, drawChart = null;

const $ = s => document.querySelector(s);
const el = (tag, cls, text) => {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
};
const SVG = 'http://www.w3.org/2000/svg';
const svg = (tag, attrs, parent) => {
  const e = document.createElementNS(SVG, tag);
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  if (parent) parent.append(e);
  return e;
};
const money = v => '$' + v.toFixed(2);
const count = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
const ist = (text, options) => new Date(text).toLocaleString('en-GB', { timeZone: 'Asia/Kolkata', ...options });
const taskName = s => s.story || 'Task not recorded';
const sessionName = s => s.step ? `${taskName(s)}, ${s.step}` : taskName(s);
const button = (cls, text, click) => {
  const b = el('button', cls, text);
  b.type = 'button';
  b.onclick = click;
  return b;
};
const badge = result => el('span', 'bd ' + result, RESULT[result] || result);

function segmented(options, current, pick, label) {
  const s = el('div', 'seg');
  s.setAttribute('role', 'group');
  s.setAttribute('aria-label', label);
  for (const key in options) {
    const b = button('', options[key], () => { pick(key); render(); });
    b.setAttribute('aria-pressed', key === current);
    b.dataset.k = `${label}:${key}`;
    s.append(b);
  }
  return s;
}

function tip(session, x, y) {
  const t = $('#tip');
  if (!session) { t.hidden = true; return; }
  const parts = [hm(session.t0), dur(session.ran), (RESULT[session.result] || session.result).toLowerCase()];
  if (session.cost != null) parts.push(money(session.cost));
  if (session.peak != null) parts.push(session.peak + 'K context');
  t.textContent = '';
  t.append(el('strong', '', sessionName(session)), el('span', '', parts.join(', ')));
  t.hidden = false;
  t.style.left = Math.max(8, Math.min(innerWidth - t.offsetWidth - 8, x + 14)) + 'px';
  t.style.top = Math.max(8, Math.min(innerHeight - t.offsetHeight - 8, y - t.offsetHeight - 12)) + 'px';
}

function needsYou() {
  const q = view.questions, p = el('section', 'p');
  p.id = 'you';
  p.append(el('p', 'mut', 'Needs you'));
  if (!q.length) {
    p.append(el('p', 't', 'Nothing new needs you'), el('p', 'mut', 'No question from this night is open. Earlier nights are not counted.'));
    return p;
  }
  const open = chosen.allQuestions;
  p.append(el('p', 't', count(q.length, 'new question') + (q.length === 1 ? ' waits for you' : ' wait for you')));
  p.append(el('p', 'mut clamp', `${q[0].story}: ${q[0].items[0]}`));
  const b = button('', open ? 'Show less' : q.length === 1 ? 'Read it' : 'Read them', () => { chosen.allQuestions = !open; render(); });
  b.dataset.k = 'questions';
  b.setAttribute('aria-expanded', open);
  p.append(b);
  return p;
}

/* every question in full, in a row of its own above the grid, so nothing below it moves */
function questionsInFull() {
  const box = el('section');
  box.id = 'asks';
  box.setAttribute('aria-label', 'Every question in full');
  for (const one of view.questions) {
    const d = el('div', 'q'), head = el('p'), ul = el('ul');
    head.append(el('strong', '', one.story), el('span', 'mut', ' asked ' + ist(one.asked_at, { weekday: 'short', hour: '2-digit', minute: '2-digit' })));
    for (const item of one.items) ul.append(el('li', '', item));
    d.append(head, ul);
    box.append(d);
  }
  return box;
}

function failed() {
  const f = view.failed, p = el('section', 'p' + (f.length ? '' : ' calm'));
  p.id = 'bad';
  if (!f.length) {
    p.append(el('h3', '', 'No session failed'), el('p', 'mut', view.running ? count(view.running, 'session') + ' still running.' : 'Every session ended on its own.'));
    return p;
  }
  const s = f[0], r = el('div', 'r');
  r.append(badge('failed'), `${hm(s.t0)} to ${hm(s.endAt)}`);
  p.append(r, el('strong', '', sessionName(s)), el('p', 'mut clamp', s.note || 'No note was recorded.'));
  if (f.length > 1) p.append(el('p', 'mut', `and ${f.length - 1} more`));
  return p;
}

function spark(values, id) {
  const s = svg('svg', { viewBox: '0 0 160 146', preserveAspectRatio: 'none', 'aria-hidden': 'true' });
  const max = Math.max(...values, 1), n = values.length - 1 || 1;
  const points = values.map((v, i) => [i / n * 160, 124 - v / max * 84]);
  let d = `M${points[0]}`;
  for (let i = 1; i < points.length; i++) {
    const [a, b] = points[i - 1], [c, e] = points[i], h = (a + c) / 2;
    d += `C${h} ${b} ${h} ${e} ${c} ${e}`;
  }
  const g = svg('linearGradient', { id, x1: 0, y1: 0, x2: 0, y2: 1 }, svg('defs', {}, s));
  svg('stop', { 'stop-color': '#6D44C9', 'stop-opacity': .28 }, g);
  svg('stop', { offset: 1, 'stop-color': '#6D44C9', 'stop-opacity': 0 }, g);
  svg('path', { d: d + 'L160 146L0 146Z', fill: `url(#${id})` }, s);
  svg('path', { d, fill: 'none', stroke: '#6D44C9', 'stroke-width': 2.4, 'vector-effect': 'non-scaling-stroke' }, s);
  return s;
}

function tile(title, big, sub, line) {
  const p = el('section', 'p tile'), d = el('div');
  d.append(el('h3', '', title), el('p', 'big', big), el('p', 'mut', sub));
  p.append(d, line);
  return p;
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
    [r.finished, view.tasks ? `${view.finished} of ${count(view.tasks, 'task')} finished${view.going ? ' so far' : ' by morning'}` : 'no task recorded', '#12A594', '#3CC8AE'],
    [r.working, view.going ? 'of the night so far spent working' : 'of the night spent working', '#6D44C9', '#9A6FE8'],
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

/* a round step that gives at most five lines */
function stepFor(top) {
  for (let ten = 0.1; ; ten *= 10) {
    for (const k of [1, 2, 5]) if (top / (k * ten) <= 5) return +(k * ten).toFixed(2);
  }
}

function chartPanel() {
  const p = el('section', 'p');
  p.id = 'line';
  const head = el('div', 'ph');
  const names = Object.fromEntries(Object.entries(MEASURE).map(([k, m]) => [k, m.name]));
  head.append(el('h3', '', 'Through the night'), segmented(names, chosen.measure, k => chosen.measure = k, 'Bar height'));
  const canvas = el('canvas');
  canvas.setAttribute('role', 'img');
  canvas.setAttribute('aria-label', `${count(view.sessions.length, 'session')} through the night. Each one is listed under Sessions.`);
  const key = el('div', 'key');
  for (const k of [...new Set(view.sessions.map(s => s[chosen.by]))]) {
    const item = el('span'), mark = el('i');
    mark.style.background = chosen.by === 'result' ? paint(k) : colour(chosen.by, k);
    item.append(mark, nameOf(chosen.by, k));
    key.append(item);
  }
  if (view.pushes.length) key.append(el('span', '', '↑ Pushed, with its commits'));
  const by = el('span', 'cby');
  by.append(el('span', 'mut', 'Colour by'), segmented({ work: 'Work', result: 'Result', model: 'Model' }, chosen.by, k => chosen.by = k, 'Colour by'));
  key.append(by);
  const lost = view.sessions.filter(s => barOf(s, chosen.measure).kind === 'none').length;
  const lead = MEASURE[chosen.measure].lead + (lost ? ` ${count(lost, 'session')} recorded no figure and ${lost === 1 ? 'has' : 'have'} no bar.` : '');
  p.append(head, el('p', 'mut lead', lead), canvas, key);
  drawChart = () => chart(canvas);
  return p;
}

function chart(canvas) {
  const W = canvas.clientWidth, H = canvas.clientHeight, ratio = Math.min(2, devicePixelRatio || 1), g = canvas.getContext('2d');
  const m = MEASURE[chosen.measure], span = view.span;
  const small = W < 480, left = 46, right = 6, top = 34, base = H - 30;
  const X = t => left + t / span * (W - left - right);
  const of = s => barOf(s, chosen.measure).value;
  const drawn = view.sessions.filter(s => barOf(s, chosen.measure).kind !== 'none');
  const known = drawn.map(of).filter(v => v != null);
  const highest = Math.max(...known, chosen.measure === 'ctx' ? BUDGET + 20 : 0, chosen.measure === 'cost' ? .5 : 1);
  const step = stepFor(highest), max = Math.ceil(highest / step) * step;
  const Y = f => base - f * (base - top);
  const box = s => {
    const a = X(s.t0), b = X(s.t1), w = Math.max(small ? 4 : 6, b - a - (small ? 1.5 : 3));
    return [Math.min(W - right - w, a + Math.max(0, (b - a - w) / 2)), w];
  };
  // a running session with no figure yet shows as a short hollow bar
  const height = s => { const v = of(s); return v == null ? 18 : Math.max(3, v / max * (base - top)); };
  const best = drawn.filter(s => of(s) != null).reduce((a, s) => !a || of(s) > of(a) ? s : a, null);
  let focus = null;
  const bar = (x, y, w, h) => {
    const r = Math.min(w / 2, 8, h);
    g.beginPath();
    g.roundRect(x, y, w, h, [r, r, Math.min(3, r), Math.min(3, r)]);
  };

  function draw() {
    g.setTransform(ratio, 0, 0, ratio, 0, 0);
    g.clearRect(0, 0, W, H);
    g.font = '400 13px F, system-ui, sans-serif';
    g.textBaseline = 'middle';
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
    for (let t = 0; t <= span; t += small ? 180 : 120) {
      const w = g.measureText(hm(t)).width, x = Math.max(left - 4, Math.min(W - w - 2, X(t) - w / 2));
      if (x < edge + 10) continue;
      edge = x + w;
      g.fillText(hm(t), x, H - 10);
    }
    for (const pause of view.limits) {
      const a = X(pause.start), b = X(pause.end);
      if (b - a < 4) continue;
      g.fillStyle = '#F5F2FB';
      g.beginPath(); g.roundRect(a, top, b - a, base - top, 10); g.fill();
      if (b - a > 58) {
        g.fillStyle = '#655F80'; g.textAlign = 'center';
        g.fillText('Paused', (a + b) / 2, (top + base) / 2 - 9);
        g.fillText(dur(pause.end - pause.start), (a + b) / 2, (top + base) / 2 + 9);
      }
    }
    for (const push of view.pushes) {
      const x = X((push.start + push.end) / 2);
      g.strokeStyle = '#8E86A8'; g.lineWidth = 1.6; g.lineCap = 'round';
      g.beginPath(); g.moveTo(x, base - 8); g.lineTo(x, base - 22); g.moveTo(x - 5, base - 17); g.lineTo(x, base - 22); g.lineTo(x + 5, base - 17); g.stroke();
      g.fillStyle = '#655F80'; g.textAlign = 'center';
      g.fillText(String(push.commits), x, base - 34);
    }
    for (const s of drawn) {
      const [x, w] = box(s), h = height(s), y = base - h;
      const c = chosen.by === 'result' ? colour('result', s.result) : colour(chosen.by, s[chosen.by]);
      g.globalAlpha = focus && focus !== s ? .34 : 1;
      bar(x, y, w, h);
      g.fillStyle = '#fff'; g.fill();
      if (s.result === 'running') {
        g.setLineDash([3, 3]); g.strokeStyle = '#655F80'; g.lineWidth = 1.5; g.stroke(); g.setLineDash([]);
      } else {
        const shade = g.createLinearGradient(0, y, 0, base);
        shade.addColorStop(0, c); shade.addColorStop(1, c + 'A6');
        g.fillStyle = shade; g.fill();
      }
      if (chosen.measure === 'ctx' && s.result !== 'running' && s.peak > BUDGET) {
        g.save(); bar(x, y, w, h); g.clip();
        g.fillStyle = '#D2334C'; g.fillRect(x, y, w, Y(BUDGET / max) - y - 1);
        g.fillStyle = '#fff'; g.fillRect(x, Y(BUDGET / max) - 1, w, 2);
        g.restore();
      }
      if (MARK[s.result] && focus !== s) {
        const cx = x + w / 2, cy = y - 13;
        g.beginPath(); g.arc(cx, cy, 9, 0, 7);
        g.fillStyle = s.result === 'you' ? '#FFD257' : '#D2334C'; g.fill();
        g.fillStyle = s.result === 'you' ? '#2B2000' : '#fff';
        g.font = '700 12px F, system-ui, sans-serif'; g.textAlign = 'center';
        g.fillText(MARK[s.result], cx, cy + .5);
        g.font = '400 13px F, system-ui, sans-serif';
      }
      g.globalAlpha = 1;
    }
    if (chosen.measure === 'ctx') {
      g.setLineDash([4, 5]); g.strokeStyle = '#D2334C'; g.lineWidth = 1.2;
      g.beginPath(); g.moveTo(left, Y(BUDGET / max)); g.lineTo(W - right, Y(BUDGET / max)); g.stroke(); g.setLineDash([]);
      g.fillStyle = '#A81F37'; g.textAlign = 'right'; g.font = '500 13px F, system-ui, sans-serif';
      g.fillText(`Budget ${BUDGET}K`, W - right, Y(BUDGET / max) - 11);
    }
    const labelled = focus || best;
    if (labelled && of(labelled) != null) {
      const [x, w] = box(labelled), text = m.write(of(labelled));
      const y = Math.max(12, base - height(labelled) - (MARK[labelled.result] && !focus ? 35 : 17));
      g.font = '600 14px F, system-ui, sans-serif';
      const tw = g.measureText(text).width + 18, cx = Math.max(left + tw / 2, Math.min(W - right - tw / 2, x + w / 2));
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
    return [...drawn].reverse().find(s => { const [a, w] = box(s); return x >= a - 2 && x <= a + w + 2; }) || null;
  };
  canvas.onpointermove = canvas.onpointerdown = e => {
    const s = under(e);
    if (s) {
      const r = canvas.getBoundingClientRect(), [x, w] = box(s);
      tip(s, r.left + x + w - 4, r.top + Math.max(base - height(s), 90));
    } else tip(null);
    if (s !== focus) { focus = s; draw(); }
  };
  canvas.onpointerleave = () => { focus = null; tip(null); draw(); };
  draw();
}

function sessionList() {
  const all = view.sessions;
  const box = el('section');
  box.id = 'late';
  const head = el('div', 'ph');
  head.append(el('h3', '', count(all.length, 'session')), segmented({ late: 'Latest', cost: 'Costliest' }, chosen.sort, k => chosen.sort = k, 'Order'));
  const bar = el('div', 'segs'), legend = el('ul', 'legend');
  bar.setAttribute('aria-hidden', 'true');
  for (const k in RESULT) {
    const n = all.filter(s => s.result === k).length;
    if (!n) continue;
    const part = el('i'), li = el('li'), dot = el('i');
    part.style.flex = n;
    part.style.background = paint(k);
    dot.style.background = paint(k);
    bar.append(part);
    li.append(dot, `${n} ${RESULT[k].toLowerCase()}`);
    legend.append(li);
  }
  box.append(head, bar, legend);
  const sorted = [...all].sort((a, b) => chosen.sort === 'late' ? b.t0 - a.t0 : (b.cost || 0) - (a.cost || 0));
  for (const s of chosen.allSessions ? sorted : sorted.slice(0, 2)) {
    const card = el('article', 's');
    card.style.setProperty('--c', paint(s.result));
    const row = el('div', 'r');
    row.append(badge(s.result), `${hm(s.t0)}, ${dur(s.ran)}`, el('em', '', s.cost == null ? (s.result === 'running' ? '' : 'cost not recorded') : money(s.cost)));
    card.append(row, el('strong', '', sessionName(s)));
    if (s.note) card.append(el('p', 'note clamp', s.note));
    const who = el('div', 'r');
    const model = s.model === 'unknown' ? '' : nameOf('model', s.model);
    who.append(s.work === 'unknown' ? [model, 'kind of work not recorded'].filter(Boolean).join(', ')
      : NAMES.work[s.work] + (model ? ' by ' + model : ''));
    card.append(who);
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

function render() {
  const held = document.activeElement && document.activeElement.dataset.k;
  tip(null);
  drawChart = null;
  const q = view.questions.length, badgeEl = $('#tonight b');
  badgeEl.textContent = q;
  badgeEl.hidden = !q;
  const h1 = $('h1');
  if (h1.textContent !== view.headline) h1.textContent = view.headline;   // else a screen reader repeats it every minute
  $('#sub').textContent = view.subLine;
  $('#night').textContent = 'Night of ' + ist(view.night + 'T12:00:00+05:30', { day: 'numeric', month: 'long' });
  const run = $('#run');
  run.textContent = '';
  run.append(el('strong', '', view.runLine));

  const page = $('#page'), grid = el('div', 'grid');
  page.textContent = '';
  if (chosen.allQuestions && q) page.append(questionsInFull());
  page.append(grid);
  if (!view.sessions.length) {
    grid.append(needsYou(), el('p', 'none', view.going ? 'The night has begun. Nothing has run yet.' : 'No session ran this night.'));
  } else {
    grid.append(needsYou(), costTile(), rings(), failed(), contextTile(), chartPanel(), sessionList());
    drawChart();
  }
  if (held) {
    const again = document.querySelector(`[data-k="${CSS.escape(held)}"]`);
    if (again) again.focus({ preventScroll: true });
  }
}

let lastRead = '';
async function load() {
  const stale = $('#stale');
  try {
    const reply = await fetch('night.json' + location.search, { cache: 'no-store' });
    const data = await reply.json().catch(() => ({}));
    if (!reply.ok) throw new Error(data.error || `The server answered ${reply.status}.`);
    stale.hidden = true;
    // redraw only when something changed, so an open page does not jump while it is read
    const seen = JSON.stringify({ ...data, now: null });
    if (view && seen === lastRead && !view.going) return;
    lastRead = seen;
    view = Logic.view(data);
    render();
  } catch (error) {
    // never let an old or empty page pass for the night: say what failed
    stale.textContent = `Could not read the night: ${error.message}` + (view ? ' What you see is the last good reading.' : '');
    stale.hidden = false;
    if (!view) $('h1').textContent = 'The night cannot be shown.';
  }
}

/* The glass behind the window, from the locked design word for word: drawn once, then a still image. */
function glass(){const out=$('#glass'),c=document.createElement('canvas'),q=Math.min(1.5,devicePixelRatio||1),gl=c.getContext('webgl',{preserveDrawingBuffer:true});if(!gl)return;c.width=innerWidth*q;c.height=innerHeight*q;
 const fs=`precision highp float;uniform vec2 r;mat2 R(float a){float c=cos(a),s=sin(a);return mat2(c,-s,s,c);}
 float tor(vec3 p,float a,float b,float fl,float tw){float an=atan(p.z,p.x);vec2 q=vec2(length(p.xz)-a,p.y);q*=R(an*tw);q.x/=fl;float d=pow(pow(abs(q.x),2.6)+pow(abs(q.y),2.6),1./2.6)-b;return d*.5;}
 float map(vec3 p){vec3 a=p-vec3(.55,.62,0.);a.yz*=R(1.12);a.xy*=R(.35);float d=tor(a,1.18,.13,3.4,1.);vec3 b=p-vec3(-2.05,-.75,.2);b.yz*=R(.85);b.xy*=R(-.6);d=min(d,tor(b,1.05,.12,3.8,1.5));vec3 e=p-vec3(2.35,-.7,-.3);e.yz*=R(1.3);e.xy*=R(.9);return min(d,tor(e,.95,.12,3.6,1.));}
 vec3 nrm(vec3 p){vec2 e=vec2(.0015,0);return normalize(vec3(map(p+e.xyy)-map(p-e.xyy),map(p+e.yxy)-map(p-e.yxy),map(p+e.yyx)-map(p-e.yyx)));}
 vec3 bg(vec2 u){vec3 a=mix(vec3(.74,.50,.86),vec3(.66,.74,.93),smoothstep(-1.5,.5,u.x+u.y*.25));return mix(a,vec3(.75,.91,.90),smoothstep(.3,1.9,u.x-u.y*.3));}
 vec3 env(vec3 d){float t=d.y*.5+.5;vec3 c=mix(vec3(.40,.28,.88),vec3(.66,.48,.98),smoothstep(0.,.45,t));c=mix(c,vec3(.28,.84,.83),smoothstep(.38,.62,t+.16*sin(d.x*4.)));c=mix(c,vec3(.93,.80,.98),smoothstep(.66,.95,t));c+=smoothstep(.82,.97,sin(d.x*5.+d.y*7.+1.))*.45;return c;}
 void main(){vec3 s=vec3(0);for(int k=0;k<2;k++){vec2 f=gl_FragCoord.xy+vec2(float(k)*.5);vec2 u=(f*2.-r)/r.y;if(r.x<r.y)u=u*1.55+vec2(.86,-.50);vec3 ro=vec3(0,0,4.2),rd=normalize(vec3(u,-3.2));float t=2.,h=1.;for(int i=0;i<110;i++){h=map(ro+rd*t);if(h<.0012||t>7.5)break;t+=h;}vec3 c=bg(u);if(t<7.5){vec3 p=ro+rd*t,n=nrm(p),v=-rd;float fr=pow(1.-max(0.,dot(n,v)),2.4);vec3 e=env(reflect(rd,n));vec3 th=.5+.5*cos(6.283*(vec3(.80,.48,.22)+dot(n,v)*.85+p.x*.10));vec3 tr=bg(u+n.xy*.55);c=mix(tr*vec3(.88,.88,1.04),e,.46+.4*fr);c=mix(c,th*vec3(.86,.92,1.12)+.06,.24);vec3 l=normalize(vec3(-.4,.9,.7));c+=pow(max(0.,dot(reflect(-l,n),v)),48.)*.75;c+=fr*.30;c*=.90+.12*smoothstep(-.6,.7,n.y);}s+=c;}gl_FragColor=vec4(s/2.,1);}`;
 const sh=(t,x)=>{const o=gl.createShader(t);gl.shaderSource(o,x);gl.compileShader(o);if(!gl.getShaderParameter(o,gl.COMPILE_STATUS))console.error(gl.getShaderInfoLog(o));return o},P=gl.createProgram();gl.attachShader(P,sh(gl.VERTEX_SHADER,'attribute vec2 p;void main(){gl_Position=vec4(p,0,1);}'));gl.attachShader(P,sh(gl.FRAGMENT_SHADER,fs));gl.linkProgram(P);gl.useProgram(P);gl.bindBuffer(gl.ARRAY_BUFFER,gl.createBuffer());gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),gl.STATIC_DRAW);const l=gl.getAttribLocation(P,'p');gl.enableVertexAttribArray(l);gl.vertexAttribPointer(l,2,gl.FLOAT,false,0,0);gl.viewport(0,0,c.width,c.height);gl.uniform2f(gl.getUniformLocation(P,'r'),c.width,c.height);gl.drawArrays(gl.TRIANGLES,0,3);out.width=c.width;out.height=c.height;out.getContext('2d').drawImage(c,0,0);const x=gl.getExtension('WEBGL_lose_context');x&&x.loseContext()}

let width = innerWidth;
addEventListener('resize', () => {
  if (drawChart) drawChart();
  if (innerWidth !== width) { width = innerWidth; glass(); }
});
addEventListener('scroll', () => tip(null), { passive: true });
const ready = document.fonts.load('500 14px F').catch(() => {});
ready.then(() => { load(); requestAnimationFrame(glass); });
setInterval(() => { if (!document.hidden) load(); }, RELOAD_MS);
document.addEventListener('visibilitychange', () => { if (!document.hidden) load(); });
})();
