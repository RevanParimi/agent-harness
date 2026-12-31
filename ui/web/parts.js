/* The parts every page is made of: the colours with their meaning, text as text, the badge, the small
   charts, the hover card and the one filter bar. Everything from the log is put on the page as text
   (textContent), never as HTML. */
(function (root) {
'use strict';
const { hm } = Logic;
const HOUR_STEP = 10;                      // the hours move in tens of minutes

const RESULT = { done: 'Completed', you: 'Stopped for you', failed: 'Failed', back: 'Sent back', handed: 'Handed over', running: 'Running', none: 'No result' };
const MARK = { you: '?', failed: '✕' };
const NAMES = {
  work: { build: 'Build', review: 'Review', care: 'Upkeep', outside: 'Beside the autopilot', unknown: 'Not recorded' },
  result: RESULT,
  model: { opus: 'Opus', sonnet: 'Sonnet', haiku: 'Haiku', unknown: 'Not recorded' },
  kind: { phase: 'Autopilot', manual: 'Chat', bench: 'Bench trial', subagent: 'Helper' },
  size: { s: 'Under 100K', m: '100 to 200K', l: '200 to 300K', x: 'Over 300K', unknown: 'Not recorded' },
  account: { a: 'Account a', b: 'Account b', unknown: 'Not recorded' },
  prio: { unknown: 'Not recorded' },
  lane: { decision: 'Decision path', light: 'Light', unknown: 'Not recorded' },
  proof: { gap: 'Has a gap', open: 'Still to come', thin: 'Thin record', whole: 'All on record', doing: 'Not finished' },
  points: {},                               // the page names them itself
  stands: {},                               // the page names them itself
  lately: {},
  when: { d1: 'Last 24 hours', d7: 'Last 7 days', d30: 'Last 30 days' },
};
const GREY = '#C9C5D8';
const COLOUR = {
  work: { build: '#6D44C9', review: '#2A8FCB', care: '#CF5A9A' },
  result: { done: '#12A594', you: '#EDB11E', failed: '#D2334C', back: '#4D4670', handed: '#8E86A8', running: '#655F80' },
  model: { opus: '#3A2670', sonnet: '#A08BE0', haiku: '#B5762A' },
};
/* A finger that slides along the bars reads them one after another; up and down still moves the page (touch-action: pan-y).
   `at(event)` is the bar under it, `read(bar)` says it. A finger that only trembles is a tap, and that is the click's. */
const TREMBLE = 8;                         // px
function slides(bars, at, read) {
  let from = null, last = null;
  bars.addEventListener('pointerdown', e => { from = e.clientX; last = null; });
  bars.addEventListener('pointermove', e => {
    if (e.pointerType === 'mouse' || (last === null && Math.abs(e.clientX - from) < TREMBLE)) return;
    const i = at(e);
    if (i !== last) read(last = i);
  });
  // lifting it after a slide is no tap: what was read last stays
  bars.addEventListener('click', e => { if (last !== null) { last = null; e.stopImmediatePropagation(); } }, true);
}
const slideHint = () => el('p', 'mut slide', 'Slide a finger along the bars to read each one.');       // on a phone, under a page's first chart
const colour = (group, key) => (COLOUR[group] || {})[key] || GREY;
const nameOf = (group, key) => NAMES[group][key] || key;
const STRIPES = 'repeating-linear-gradient(45deg,#655F80 0 2px,#fff 2px 5px)';
const paint = result => result === 'running' ? STRIPES : colour('result', result);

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
const count = (n, word) => `${n.toLocaleString('en-US')} ${word}${n === 1 ? '' : 's'}`;
const ist = (text, options) => new Date(text).toLocaleString('en-GB', { timeZone: 'Asia/Kolkata', ...options });
const button = (cls, text, click) => {
  const b = el('button', cls, text);
  b.type = 'button';
  b.onclick = click;
  return b;
};
const badge = result => el('span', 'bd ' + result, RESULT[result] || result);

/* what a session is called: its task, or the words it began with */
function nameFor(s) {
  if (s.story) return s.step ? `${s.story}, ${s.step}` : s.story;
  if (s.kind === 'manual') return s.text || 'A chat with no words recorded';
  if (s.kind === 'bench') return s.text || 'A trial with no name in the log';
  if (s.kind === 'subagent') return s.text || 'A helper';
  return s.result === 'running' ? 'Running, named when it ends' : 'Task not recorded';
}
/* a task by its title with the id small after it, or by its id alone while there is no title; `id` can hold the step too. `write` puts a text in, where
   what was searched for is marked. A `bdi`, as many a list has a look of its own for the spans in its rows */
function called(title, id, write = (e, text) => { e.append(text); return e; }) {
  if (!title) return [write(el('bdi'), id)];
  const small = el('small', 'id', ' '), at = (id + ',').indexOf(',');
  small.append(write(el('bdi', 'nb'), id.slice(0, at)));          // "PR-24" is never broken at its hyphen; the step after it may go to the next line
  if (at < id.length) write(small, id.slice(at));
  return [write(el('bdi', 'tt'), title), small];
}
/* a session likewise: `titles` are the plan's, by task */
const named = (s, titles) => called(s.story && titles && titles[s.story], nameFor(s));
/* a control that keeps the focus when the page is drawn again */
const keyed = (key, e) => { e.dataset.k = key; return e; };

/* how a check or a step came out, as a mark; a word beside it says the same */
const MARKS = { good: 'M5 9.4l2.7 2.7L13 6.6', na: 'M5.5 9h7', open: '', thin: 'M6 9h.01M9 9h.01M12 9h.01', gap: 'M6 6l6 6M12 6l-6 6' };
function mark(level) {
  const s = svg('svg', { viewBox: '0 0 18 18', class: 'mk ' + level, 'aria-hidden': 'true' });
  svg('circle', { cx: 9, cy: 9, r: 8 }, s);
  if (MARKS[level]) svg('path', { d: MARKS[level] }, s);
  return s;
}

/* a row that unfolds what stands under it, as a heading of its page */
function folder(key, is, press, ...inside) {
  const h = el('h3', 'fold'), b = keyed(key, button('srow', null, press));
  b.setAttribute('aria-expanded', is);
  b.append(...inside);
  h.append(b);
  return h;
}

/* rows that say in a few words what a press brings: the name, that line, and, unfolded, what `fill()` gives under it */
function unfold(key, is, press, name, says, fill) {
  const row = folder(key, is, press, el('b', '', name), el('span', '', says));
  if (!is) return [row];
  const body = el('div', 'fbody');
  body.append(...fill());
  return [row, body];
}

/* a small choice of which exactly one is on; `pick` gets its key */
function segmented(options, current, pick, label) {
  const s = el('div', 'seg');
  s.setAttribute('role', 'group');
  s.setAttribute('aria-label', label);
  for (const key in options) {
    const b = button('', options[key], () => pick(key));
    b.setAttribute('aria-pressed', key === current);
    b.dataset.k = `${label}:${key}`;
    s.append(b);
  }
  return s;
}

/* the card beside the pointer: a name and one line; no name hides it */
function tip(title, text, x, y) {
  const t = $('#tip');
  if (!title) { t.hidden = true; return; }
  t.textContent = '';
  t.append(el('strong', '', title), el('span', '', text));
  t.hidden = false;
  t.style.left = Math.max(8, Math.min(innerWidth - t.offsetWidth - 8, x + 14)) + 'px';
  t.style.top = Math.max(8, Math.min(innerHeight - t.offsetHeight - 8, y - t.offsetHeight - 12)) + 'px';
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
  d.append(el('h2', '', title), el('p', 'big', big), el('p', 'mut', sub));
  p.append(d, line);
  return p;
}

/* a round step that gives at most five lines */
function stepFor(top) {
  for (let ten = 0.1; ; ten *= 10) {
    for (const k of [1, 2, 5]) if (top / (k * ten) <= 5) return +(k * ten).toFixed(2);
  }
}

/* ---------- the filter bar: built once, so a slider being dragged or a word being typed stays ----------
   One bar and one filter for the whole app: what is chosen on a page is still chosen on the next.
   `changed` is called after every choice. `draw` takes a page's view: `facets` (its choices with their
   counts), `sessions` (those in view; `show` and `find` are its own words for the sheet's button and the search, `to` what that button leads to), `filtered`, `narrowed`, `waits` (its counts are not known yet), and the hours `a` to `b` of `span`; a view with no
   span has no hours. A page is offered only the groups that its `facets` hold; the others wait, unseen, for the page they
   were chosen on.
   On a phone the same choices are a sheet: `phone` gives the place of its button and the shell's `lift` and `lower`. */
const GROUPS = { points: 'Points', proof: 'Proof', work: 'Work', result: 'Result', model: 'Model', kind: 'Started by', size: 'Context', when: 'Time', account: 'Account', prio: 'Priority', lane: 'Lane', check: 'Check', stands: 'Fixed?', lately: 'Seen lately?' };
const SINGLE = ['when'];                   // of these only one can be chosen
const nothing = () => ({ ...Object.fromEntries(Object.keys(GROUPS).map(g => [g, []])), story: null, q: '', a: 0, b: null });

function filterBar(root, changed, phone) {
  const filter = nothing();
  const bar = { facets: {} };
  let view = null, small = false;          // small: a phone's screen

  function clear() {
    Object.assign(filter, nothing());
    bar.find.value = '';
  }

  function toggle(group, key) {
    filter[group] = filter[group].includes(key) ? filter[group].filter(k => k !== key) : SINGLE.includes(group) ? [key] : [...filter[group], key];
    changed();
  }

  /* shuts an open menu and gives its button back */
  function closeMenus() {
    let was = null;
    for (const g in bar.facets) {
      const f = bar.facets[g];
      if (!f.pop.hidden) was = f.button;
      f.pop.hidden = true;
      f.button.setAttribute('aria-expanded', false);
    }
    return was;
  }

  /* a phone's sheet of choices */
  function sheet(open) {
    if (bar.sheet.classList.contains('open') === open) return;
    bar.sheet.classList.toggle('open', open);
    bar.button.setAttribute('aria-expanded', open);
    if (open) phone.lift('filter', () => sheet(false)); else phone.lower('filter');
    // to the sheet, not to its search field, which would bring up the keyboard
    (open ? bar.sheet : bar.button).focus({ preventScroll: true });
  }

  /* the same choices lie in the bar on a computer and in the sheet on a phone: moved, so nothing chosen is lost */
  function place(isSmall) {
    small = isSmall;
    closeMenus();
    if (small) {
      bar.box.prepend(bar.find);
      bar.foot.prepend(bar.clear);           // under the thumb
      bar.sheet.setAttribute('role', 'dialog');
      document.body.append(bar.sheet);
    } else {
      bar.box.append(bar.find, bar.clear);
      bar.sheet.removeAttribute('role');
      root.append(bar.sheet);
    }
  }

  function build() {
    bar.button = button('pf', null, () => sheet(true));
    bar.button.setAttribute('aria-expanded', false);
    bar.button.setAttribute('aria-haspopup', 'dialog');
    bar.button.hidden = true;
    phone.dock.append(bar.button);
    bar.chips = el('div', 'chips');
    bar.sheet = el('div', 'fsheet');
    bar.sheet.tabIndex = -1;
    bar.sheet.setAttribute('aria-label', 'Filter');
    const facets = bar.box = el('div', 'facets');
    for (const g in GROUPS) {
      const wrap = el('div', 'facet'), pop = el('div', 'pop');
      const b = button('fbtn', GROUPS[g], () => {
        const open = pop.hidden;
        closeMenus();
        pop.hidden = !open;
        pop.classList.remove('back');           // from the button's left edge; from its right one where that leaves the screen
        if (open && pop.getBoundingClientRect().right > document.documentElement.clientWidth - 8) pop.classList.add('back');
        b.setAttribute('aria-expanded', open);
      });
      b.setAttribute('aria-expanded', false);
      pop.hidden = true;                     // a phone's sheet shows them all (page.css)
      pop.setAttribute('role', 'group');
      pop.setAttribute('aria-label', GROUPS[g]);
      wrap.append(b, el('h3', 'fname', GROUPS[g]), pop);
      facets.append(wrap);
      bar.facets[g] = { wrap, button: b, pop, options: {} };
    }
    bar.find = el('input', 'find');
    bar.find.type = 'search';
    bar.find.name = 'find';
    bar.find.placeholder = 'Find a task';
    bar.find.setAttribute('aria-label', 'Find a task');
    bar.find.oninput = () => { filter.q = bar.find.value; changed(); };
    // the button hides itself, so the focus goes to the search box beside it, or on a phone to the sheet
    bar.clear = button('clear', 'Clear', () => { clear(); changed(); (small ? bar.sheet : bar.find).focus({ preventScroll: true }); });
    facets.append(bar.find, bar.clear);

    const hours = el('div', 'range'), track = el('div', 'rt');
    const ends = ['From', 'Until'].map((name, i) => {
      const input = el('input');
      input.type = 'range';
      input.name = name.toLowerCase();
      input.min = 0;
      input.step = HOUR_STEP;
      input.setAttribute('aria-label', name);
      input.oninput = () => {
        Object.assign(filter, Logic.hours(filter, i ? 'b' : 'a', +input.value, view.span));
        changed();
      };
      track.append(input);
      return { input, label: el('output') };
    });
    hours.append(ends[0].label, track, ends[1].label);
    bar.hours = { root: hours, track, ends };
    const rolls = el('div', 'froll'), foot = bar.foot = el('div', 'ffoot');
    bar.show = button('fshow', '', () => {
      sheet(false);
      // to what it promised, where a page has something above it
      const to = view.to && view.filtered && $(view.to);
      if (to) to.scrollIntoView({ block: 'start' });
    });
    foot.append(bar.show);
    rolls.append(facets, hours);
    bar.sheet.append(rolls, foot);
    root.append(bar.chips, bar.sheet);
  }

  /* a choice's own name on this page, else the usual one */
  const label = (g, key) => ((view.facets[g] || []).find(o => o.key === key) || {}).name || nameOf(g, key);

  /* `whole` says what is in view when nothing is chosen, if that needs saying */
  function draw(v, whole) {
    view = v;
    root.hidden = bar.button.hidden = false;
    for (const g in GROUPS) {
      bar.facets[g].wrap.hidden = !view.facets[g];
      if (!view.facets[g]) continue;
      const f = bar.facets[g], picked = filter[g].map(k => label(g, k));
      f.button.textContent = !picked.length ? GROUPS[g] : picked.length === 1 ? picked[0] : g === 'check' ? `${picked.length} answers` : `${picked.length} of ${GROUPS[g].toLowerCase()}`;
      f.button.classList.toggle('on', !!picked.length);
      for (const key in f.options) f.options[key].button.hidden = true;
      for (const o of view.facets[g]) {
        if (!f.options[o.key]) {
          const b = button('opt', null, () => toggle(g, o.key)), mark = el('i'), n = el('b');
          mark.style.background = g === 'result' ? paint(o.key) : colour(g, o.key);
          mark.hidden = !COLOUR[g];          // only what has a colour of its own shows one
          b.append(mark, el('span'), n);
          f.pop.append(b);
          f.options[o.key] = { button: b, count: n };
        }
        const { button: b, count: n } = f.options[o.key];
        b.hidden = false;
        b.querySelector('span').textContent = label(g, o.key);
        n.textContent = view.waits ? '' : o.count;          // not counted yet
        b.setAttribute('aria-pressed', o.on);
        b.disabled = !view.waits && !o.count && !o.on;
      }
    }
    if (bar.find.value.trim() !== filter.q.trim()) bar.find.value = filter.q;       // a page can fill it in too
    bar.clear.hidden = !view.filtered;
    // which task: left out of the button where a line has no room for it (page.css)
    bar.clear.replaceChildren('Clear', ...(filter.story ? [el('span', '', ' ' + filter.story)] : []));
    bar.clear.setAttribute('aria-label', filter.story ? `Clear ${filter.story}` : 'Clear');
    bar.hours.root.hidden = !view.span;
    if (view.span) {
      bar.hours.ends.forEach(({ input, label }, i) => {
        const t = i ? view.b : view.a;
        input.max = view.span;
        input.value = t;
        input.setAttribute('aria-valuetext', hm(t));
        label.textContent = hm(t);
      });
      bar.hours.track.style.setProperty('--a', view.a / view.span);
      bar.hours.track.style.setProperty('--b', view.b / view.span);
    }

    /* on a phone the choices are out of sight: say on the page what is chosen, each removable with one tap */
    bar.chips.textContent = '';
    const chip = (text, remove, title) => {
      const c = button('chip', null, () => { remove(); changed(); bar.button.focus({ preventScroll: true }); });
      if (title) c.append(el('span', 'ct', title), ' ');
      c.append(text + ' ×');
      c.setAttribute('aria-label', `Remove ${title ? title + ' ' : ''}${text}`);
      bar.chips.append(c);
    };
    for (const g in GROUPS) for (const k of view.facets[g] ? filter[g] : []) chip(label(g, k), () => filter[g] = filter[g].filter(x => x !== k));
    if (filter.story) chip(filter.story, () => filter.story = null, (view.titles || {})[filter.story]);
    if (filter.q.trim()) chip(`“${filter.q.trim()}”`, () => { filter.q = ''; bar.find.value = ''; });
    if (view.narrowed) chip(`${hm(view.a)} to ${hm(view.b)}`, () => { filter.a = 0; filter.b = null; });
    const chosen = bar.chips.children.length;
    bar.button.replaceChildren('Filter', ...(chosen ? [el('b', '', chosen)] : []));
    bar.button.setAttribute('aria-label', chosen ? `Filter, ${chosen} chosen` : 'Filter');
    bar.show.textContent = view.show || (view.sessions.length ? `Show ${count(view.sessions.length, 'session')}` : 'No session matches');
    // what a page finds by it
    bar.find.placeholder = view.find || 'Find a task';
    bar.find.setAttribute('aria-label', bar.find.placeholder);
    if (chosen > 1) {
      bar.chips.prepend(button('chip', 'Clear all', () => { clear(); changed(); bar.button.focus({ preventScroll: true }); }));
    }
    if (!view.filtered && whole) bar.chips.append(el('span', 'mut', whole));
  }

  function hide() {
    closeMenus();
    if (bar.sheet.classList.contains('open')) sheet(false);
    root.hidden = bar.button.hidden = true;
  }

  build();
  return { filter, clear, closeMenus, draw, hide, place };
}

root.Parts = { $, el, svg, button, badge, segmented, tip, spark, tile, stepFor, filterBar, money, count, ist, nameFor, called, named, keyed, mark, folder, unfold, slides, slideHint,
  RESULT, MARK, NAMES, colour, nameOf, paint };
})(this);
