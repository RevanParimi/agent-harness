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

/* `say`: { badge, title, facts, now, next, asks, steps, parts }; `back`: the words of its way out; `shut()`; `step(way)` with `before` and `after`, the names of the ones beside it or null, and `place`, [which one it is, of how many];
   `open`: the id of the part that is open; `press(id)` on a part's row; `fill(id)` gives what stands in it */
function draw({ kind, say, back, shut, step, before, after, place, open, press, fill, error }) {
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
  head.append(el('span', 'bd ' + say.badge[0], say.badge[1]), el('h2', '', say.title), el('p', 'mut', say.facts), el('p', 'snow', say.now));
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
  for (const p of say.parts) {
    const sec = el('section', 'spart'), is = open === p.id && !p.empty, name = el('b', '', p.name), says = el('span', '', p.says);
    if (p.empty) { const row = el('p', 'srow none1'); row.append(name, ' ', says); sec.append(row); parts.append(sec); continue; }
    const h = el('h3'), b = keyed('part:' + p.id, button('srow', null, () => press(p.id)));
    b.setAttribute('aria-expanded', is);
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
  if (!body.children.length) { body.classList.add('none2'); body.append(el('p', 'mut', 'Press one to read it here.')); }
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

const api = { draw, hold, key, clear, turned: again => BESIDE.addEventListener('change', () => on && again()) };
root.Screen = api;
})(this);
