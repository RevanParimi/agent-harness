/* One thing's own screen (EASE-4): a wide window over the page on a computer, the whole screen on a phone. At once its name, where it stands, what comes next and
   its steps; the rest lies in parts, each a row that says what is in it, and one is open at a time. What it says is worked out by a page (screenlogic.js); this only draws.
   Only the pages that lean on it bring it (ui/packs.py). */
(function (root) {
'use strict';
const { $, el, button, keyed, mark } = Parts;
const BESIDE = matchMedia('(min-width:1000px) and (min-height:501px)');       // what a press opens stands beside the rows; on a smaller screen it unfolds under its row
const SWIPE = 60, EDGE = 24;               // px: how far a finger goes, and what is left to the browser's own swipe back
const MARKS = { ok: 'good', na: 'na', to: 'open', thin: 'thin', gap: 'gap', is: 'is', wait: 'open' };
const DONE = { ok: 'done', wait: 'still being read' };        // for a screen reader, where the mark alone says it
let on = null;                             // what is drawn: { step }

/* `say`: { badge, title, facts (`long`: the title is a whole text; `quiet`: `now` has nothing to tell; `wants`: a second badge), now, next, asks, steps, parts }; `back`: the words of its way out; `shut()`; `step(way)` with `before` and `after`, the names of the ones beside it or null, and `place`, [which one it is, of how many];
   `picture`: what is drawn between those and the parts; a part with a `level` wears the mark of a check;
   `open`: the id of the part that is open; `press(id)` on a part's row; `fill(id)` gives what stands in it */
function draw({ kind, say, back, shut, step, before, after, place, picture, open, press, fill, error }) {
  const box = $('#detail');
  box.textContent = '';
  box.classList.add('screen');
  box.setAttribute('aria-label', kind);
  on = { step, before, after };
  const top = el('div', 'dtop');
  top.append(keyed('d:back', button('dx', back, shut)));
  for (const [way, name, sign] of [['before', before, '‹'], ['after', after, '›']]) {
    const b = keyed('d:' + way, button('hop', sign, () => step(way)));
    b.setAttribute('aria-label', name ? `${way === 'before' ? 'Before' : 'After'} it: ${name}` : `Nothing ${way} it`);
    b.disabled = !name;
    if (name) b.title = name;
    if (way === 'after' && place) top.append(el('span', 'place', `${place[0]} of ${place[1]}`));
    top.append(b);
  }
  box.append(top);
  if (!say) { box.append(el('p', 'mut', error || 'Reading…')); return; }
  const head = el('div', 'shead'), list = el('ol', 'steps'), parts = el('div', 'sparts'), beside = BESIDE.matches, body = el('div', 'sbody');
  box.classList.toggle('beside', beside);
  body.id = 'opened';
  const badge = el('span', 'bd ' + say.badge[0], say.badge[1]), badges = el('div', 'badges');
  if (say.wants) badges.append(badge, ' ', el('span', 'bd you', say.wants));
  head.append(say.wants ? badges : badge, el('h2', say.long ? 'long' : '', say.title), el('p', 'mut', say.facts));
  if (say.now) head.append(el('p', say.quiet ? 'mut' : 'snow', say.now));
  const next = el('p', 'snext' + (say.asks ? ' asks' : ''), say.next);
  if (say.next) head.append(next);
  for (const s of say.steps) {
    const li = el('li', 's-' + s.level), text = el('div');
    text.append(el('b', '', s.name), ...(s.says ? [' ', el('span', '', s.says)] : DONE[s.level] ? [' ', el('span', 'vh', DONE[s.level])] : []));
    li.append(mark(MARKS[s.level]), text);
    list.append(li);
  }
  list.setAttribute('aria-label', 'Its steps');
  if (say.steps.length) head.append(list);
  if (picture) head.append(picture);
  for (const p of say.parts) {
    const sec = el('section', 'spart'), is = open === p.id && !p.empty, name = el('b', '', p.name), says = el('span', '', p.says);
    if (p.empty) { const row = el('p', 'srow none1'); row.append(name, ' ', says); sec.append(row); parts.append(sec); continue; }
    const h = el('h3'), b = keyed('part:' + p.id, button('srow', null, () => press(p.id)));
    b.setAttribute('aria-expanded', is);
    if (p.level) { b.classList.add('marked'); b.append(mark(p.level)); }
    b.append(name, ' ', says);
    h.append(b);
    sec.append(h);
    if (is) {
      b.setAttribute('aria-controls', 'opened');
      body.append(...fill(p.id));
      if (beside) { body.setAttribute('role', 'region'); body.setAttribute('aria-label', p.name); } else sec.append(body);
    }
    parts.append(sec);
  }
  box.append(head, parts);
  if (!beside) return;
  if (!body.children.length) { body.classList.add('none2'); body.append(el('p', 'mut', 'Choose one.')); }
  box.append(body);
}

/* Beside the rows what is pressed opens at its beginning, and no row moves. Under its row: that stays under the finger as far as the page can be scrolled, though the part above it
   was shut; where what it opened would not be seen, it goes up */
function hold(id, change) {
  const box = $('#detail'), row = () => box.querySelector(`[data-k="part:${id}"]`), was = row().getBoundingClientRect().top;
  change();
  const b = row(), body = box.querySelector('.sbody'), at = () => b.getBoundingClientRect(), view = box.getBoundingClientRect(), bar = box.querySelector('.dtop').getBoundingClientRect();
  if (box.classList.contains('beside')) {
    const over = bar.bottom - body.getBoundingClientRect().top;
    if (over > 0) box.scrollTop -= over;
    return;
  }
  box.scrollTop += at().top - was;
  if (!body) return;
  const head = bar.top <= view.top + 1 ? bar.bottom : view.top, foot = bar.top <= view.top + 1 ? view.bottom : bar.top;
  const under = body.getBoundingClientRect().bottom - foot;
  if (under > 0) box.scrollTop += Math.min(under, at().top - head - 4);
}

/* true: the key was for the one before or after it */
function key(e) {
  if (!on || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey || /^(INPUT|TEXTAREA|SELECT)$/.test(e.target.tagName)) return false;
  const way = { ArrowLeft: 'before', ArrowRight: 'after' }[e.key];
  if (!way || !on[way]) return false;
  on.step(way);
  return true;
}

function clear() {
  on = null;
  $('#detail').classList.remove('screen', 'beside');
}

let from = null;
const box = $('#detail');
box.addEventListener('touchstart', e => { const t = e.touches[0]; from = on && e.touches.length === 1 && t.clientX > EDGE && t.clientX < innerWidth - EDGE ? [t.clientX, t.clientY] : null; }, { passive: true });
box.addEventListener('touchend', e => {
  if (!from || !on) return;
  const t = e.changedTouches[0], x = t.clientX - from[0], y = t.clientY - from[1], way = x > 0 ? 'before' : 'after';
  from = null;
  if (Math.abs(x) >= SWIPE && Math.abs(y) < Math.abs(x) / 2 && on[way]) on.step(way);
}, { passive: true });

const turned = again => BESIDE.addEventListener('change', () => on && again());

/* What a page keeps of the thing that is open, where each has an address: it opens one, goes to the one beside it, shuts it, and brings it again after Back, as Tasks and Sessions do.
   `out`: the words of the way out; `own()`: the id in the address, `address(id)` its own and `home()` the list's; `order(mine)`: the ids in the order of the page, from where it was opened; `name(id)` for the arrows;
   `load(mine)`: what has to be read of it, if anything; `say(mine)`: what stands there at once, null until it is known; `fill(part, mine)`; `error(mine)`; `page()` draws the page */
const FROM = { tonight: 'Back to the night', tasks: 'Back to the task', alerts: 'Back to the problem' };
function shelf({ kind, out, own, address, home, order, name, load, say, picture, fill, error, page }) {
  let reading = null;                      // { id, from, under, part, parts, data }; `under` what lay open before it
  const cameFrom = () => (history.state || {}).from;
  const focusOn = key => { const row = key && document.querySelector(`#detail:not([hidden]) [data-k="${CSS.escape(key)}"], #page [data-k="${CSS.escape(key)}"]`); if (row) row.focus({ preventScroll: true }); };
  const opened = () => reading && { id: reading.id, from: reading.from, under: reading.under, part: reading.part, parts: reading.parts, link: reading.link, y: box.scrollTop };

  function sheet() {
    if (!reading) { if (!box.hidden) { box.hidden = true; Shell.over(); clear(); box.textContent = ''; } return; }
    const mine = reading, same = !box.hidden && box.dataset.id === mine.id, scrolled = box.scrollTop, ids = order(mine), i = ids.indexOf(mine.id), what = say(mine), from = cameFrom();
    box.dataset.id = mine.id;
    box.hidden = false;
    Shell.over(shut, address(mine.id), 1, true);
    draw({ kind, say: what, back: mine.under ? `Back to ${mine.under.id}` : from ? FROM[from] || 'Back' : out, shut, step: turn, before: i > 0 ? name(ids[i - 1]) : null, after: i >= 0 && i < ids.length - 1 ? name(ids[i + 1]) : null,
      place: i < 0 ? null : [i + 1, ids.length], picture: what && picture && picture(mine), open: mine.part, press: id => hold(id, () => { mine.part = mine.part === id ? null : id; redraw(); }), fill: id => fill(id, mine), error: error(mine) });
    if (what) Shell.title(what.title);
    box.scrollTop = same ? scrolled : 0;
  }
  /* the screen alone is drawn again, and what had the focus has it still */
  function redraw() {
    const held = document.activeElement && document.activeElement.dataset.k;
    sheet();
    focusOn(held);
  }
  async function fetched(mine) {
    if (!load) return;
    let got;
    try { got = await load(mine); } catch (error) { got = { error: error.message }; }
    if (reading !== mine) return;
    if (!got.error || !mine.data) mine.data = got;           // what was read before stays readable
    redraw();
  }
  /* the page behind it waits, so only the screen is drawn */
  function read(id, from) {
    reading = { id, from, under: opened(), parts: {} };
    sheet();
    box.querySelector('.dx').focus({ preventScroll: true });
    return fetched(reading);
  }
  /* the next one takes the place of this one, so that ten of them are still one Back; the part that was open stays the open one */
  function turn(way) {
    const ids = order(reading), id = ids[ids.indexOf(reading.id) + (way === 'before' ? -1 : 1)];
    if (!id) return;
    Shell.move(address(id), () => {
      reading = { id, from: reading.from, under: reading.under, part: reading.part, parts: {} };
      sheet();
      fetched(reading);
      const b = box.querySelector(`[data-k="d:${way}"]`);
      (b.disabled ? box.querySelector('.dx') : b).focus({ preventScroll: true });
    }, { instead: true });
  }
  function shut() {
    const before = history.state && history.state.layer;        // a phone has a step of its own for one that came by its address
    if (!Shell.left() && (before || cameFrom())) { history.back(); return; }          // Back knows what lay before it
    reading = null;
    if (Shell.left()) { sheet(); return; }          // the browser went there already, and draws it
    if (own()) Shell.move(home(), () => {}, { instead: true });         // come by its address: nothing lies before it
    page();
  }
  /* Back brings what lay open here, with its part that was open, as far down as it was read */
  async function again({ y, link, ...was }) {
    const mine = reading = { ...was, parts: was.parts || {} };
    sheet();
    await fetched(mine);
    if (reading !== mine) return;
    box.scrollTop = y || 0;
    const from = link && box.querySelector(`[data-k="${CSS.escape(link)}"]`);
    if (from) from.focus({ preventScroll: true });
    else if (!box.contains(document.activeElement)) { box.tabIndex = -1; box.focus({ preventScroll: true }); }      // the next Tab is in the window, not on the page behind it
  }
  turned(() => reading && redraw());       // what is open may be another page's
  return {
    read, sheet, redraw, again, focusOn,
    fresh: () => reading && fetched(reading),          // the page has read newer figures
    leave() { reading = null; clear(); },
    is: () => reading && reading.id,
    /* to another page from a link in it: Back leads into it again, to that link */
    visit(href, key) { reading.link = key; Shell.visit(href, { behind: true, state: { from: Pages.at(location.pathname).id } }); },
    /* for the page's `kept`: what is open, and the row it was opened from */
    kept: how => ({ open: how === 'under' ? reading && reading.under : how ? opened() : null, row: how === 'under' && reading ? reading.from : null }),
  };
}

const api = { draw, hold, key, clear, shelf, turned };
root.Screen = api;
})(this);
