/* The Proof page: one receipt per task, the gaps first, the finished ones folded by week; one receipt with its evidence on a screen of its own.
   It draws what prooflogic.js worked out from receipts.json and receipt.json. Everything from the records is put on the page as text, never as HTML. */
(function () {
'use strict';
const L = ProofLogic;
const { $, el, button, tip, count, keyed, mark } = Parts;
const { plain, dayOf } = TaskLogic, { begun } = DecisionLogic;
const { filters } = Shell, { filter } = filters;
const FEW = 3;                              // gaps before all are asked for
const FIRST = 6, MORE = 20;                 // receipts of a week before "more"
const WEEKS = 6;                            // before the older ones are asked for
const ASKED = 5, ALL = 12;                  // lines of what was asked, before all of them; matches that are few enough to stand there unfolded

const chosen = { weeks: {}, older: false, gaps: false, sums: false };      // `weeks`: how many receipts of one are shown, 0 when it was shut. Back brings it again
let got = null, view = null;
let reads = 0, drawn = null;               // of what the page was drawn; null: it is not there

/* a task's name stays on one line */
const { whole } = Receipt;
const words = (cls, text) => el('span', cls, text);
const own = () => new URLSearchParams(location.search).get('task');
const addressOf = id => 'proof?task=' + encodeURIComponent(id);

/* ---------- the page ---------- */

const row = (r, where, cls, ...inside) => { const key = `${where}:${r.id}`, b = keyed(key, button('tk ' + cls, null, () => shelf.read(r.id, key))); b.append(...inside); return b; };

/* what is wrong comes first, and what was done about it */
function gaps() {
  const p = el('section', 'p'), all = chosen.gaps || view.gaps.length <= FEW + 1, head = el('div', 'ph');
  p.id = 'gaps';
  head.append(el('h2', '', 'Look at these first'), el('span', 'mut', count(view.gaps.length, 'task')));
  p.append(head, ...(all ? view.gaps : view.gaps.slice(0, FEW)).map(r => row(r, 'gap', 'flat op', words('name', r.title), words('why', whole(L.gapLine(r))), words('sub', r.id))));
  if (view.gaps.length > FEW + 1) {
    const b = keyed('gaps', button('rest', all ? 'Show fewer' : `Show all ${view.gaps.length}`, () => { chosen.gaps = !all; redraw('#gaps', gaps); }));
    b.setAttribute('aria-expanded', all);
    p.append(b);
  }
  return p;
}

/* the four checks over what is finished: a bar each, and its parts in words */
function sums() {
  const p = el('section', 'p'), box = el('div', 'four');
  p.id = 'checks4';
  const head = el('div', 'ph');
  head.append(el('h2', '', 'How each check came out'), el('span', 'mut', count(view.done, 'finished task')));
  const picked = view.sums.some(s => s.parts.some(x => x.on)), short = !chosen.sums && !picked, turn = () => { chosen.sums = short; redraw('#checks4', sums); };
  // on a phone the receipts come first, and this is one row until it is asked for
  if (Shell.phone()) {
    p.append(Parts.folder('sums', !short, picked ? () => { filter.check = []; chosen.sums = false; render(); } : turn, el('b', '', 'How each check came out')));
    if (short) return p;
  } else p.append(head);
  for (const s of view.sums) {
    const part = el('section'), bar = el('div', 'meter tall'), ul = el('ul');
    bar.setAttribute('aria-hidden', 'true');
    const say = x => [mark(x.level), words('', x.short), el('b', '', x.count)];
    for (const x of s.parts) {
      const i = el('i', x.level), li = el('li');
      i.style.flexGrow = x.count;
      bar.append(i);
      const b = keyed('sum:' + x.id, button('sum', null, () => pick(x.id, b)));
      b.setAttribute('aria-pressed', x.on);
      b.append(...say(x));
      li.append(b);
      ul.append(li);
    }
    part.append(el('h3', '', s.name), bar);
    // at first the four bars and the worst of each
    if (short) { const li = el('p', 'worst'); li.append(...say(s.worst)); part.append(li); } else part.append(ul);
    box.append(part);
  }
  p.append(box);
  if (!Shell.phone() && !picked) {
    const b = keyed('sums', button('rest', short ? 'Show every answer' : 'Show less', turn));
    b.setAttribute('aria-expanded', !short);
    p.append(b);
  }
  return p;
}

/* the receipts with one answer of a check */
function pick(id, b) {
  filter.check = filter.check.includes(id) ? filter.check.filter(k => k !== id) : [...filter.check, id];
  chosen.weeks = {};
  // the press is seen at once, the lists come with the next picture: on a slow phone both together take too long
  b.setAttribute('aria-pressed', filter.check.includes(id));
  requestAnimationFrame(() => requestAnimationFrame(() => {
    if (!view) return;
    render();
    if (Shell.phone() && filter.check.length) $('#receipts').scrollIntoView();
  }));
}

/* one task: its name, and a mark for each check. What a mark means stands in the opened receipt; its name is there for who cannot see it, and under the mouse */
function receipt(r) {
  const task = el('span', 'what');
  task.append(words('name', r.title), words('sub', [r.id, r.at && L.date(r.at, got.now)].filter(Boolean).join(' · ')));
  return row(r, 'receipt', 'flat rc', task, ...Object.keys(L.CHECKS).map(k => {
    const c = L.cell(k, r.checks[k], got.now), e = el('span', 'ck');
    e.append(mark(c.level), words('vh', `${L.CHECKS[k]}: ${c.short}. `));
    e.title = `${L.CHECKS[k]}: ${c.short}`;
    return e;
  }));
}

/* a week as one row: how many were finished, and how many of them have a gap or wait for something. The newest stands open */
function week(w, first) {
  const box = el('section', 'aweek'), n = w.list.length, shown = chosen.weeks[w.key] ?? (first || (view.filtered && view.seen.length <= ALL) ? FIRST : 0), few = n <= shown + 1 ? n : shown, bar = el('span', 'meter tall');
  const show = k => { chosen.weeks[w.key] = k; redraw(box, () => week(w, first)); };
  bar.setAttribute('aria-hidden', 'true');
  for (const x of w.bar) { const i = el('i', x.level); i.style.flexGrow = x.count; bar.append(i); }
  const h = Parts.folder('week:' + w.key, !!shown, () => show(shown ? 0 : FIRST), el('b', '', w.name), words('', w.says.replace(/(\d) /g, '$1\u00a0')), bar);
  box.append(h, ...(shown ? w.list.slice(0, few).map(receipt) : []), ...(shown && few < n ? [keyed('more:' + w.key, button('all', n - few <= MORE ? `Show the other ${n - few}` : `Show ${MORE} more of ${n - few}`, () => show(few + MORE)))] : []));
  return box;
}

/* a tick and a cross need no words; the other three do */
function means() {
  const p = el('p', 'skey means');
  for (const [level, text] of [['na', 'Not needed'], ['open', 'Still to come'], ['thin', 'Thin record']]) { const s = el('span', '', text); s.prepend(mark(level)); p.append(s); }
  return p;
}

function receipts() {
  const p = el('section', 'p'), head = el('div', 'rc head'), all = L.weeks(view.seen, got.now, view.filtered ? view.all : null), few = chosen.older || all.length <= WEEKS + 1 ? all.length : WEEKS, newest = all.find(w => w.key !== 'doing') || all[0];
  p.id = 'receipts';
  head.append(el('h2', '', view.filtered ? 'Receipts' : 'By the week they were finished'), ...Object.values(L.CHECKS).map(name => words('', name)));
  for (const e of head.querySelectorAll('span')) e.setAttribute('aria-hidden', 'true');
  p.append(head, el('p', 'mut marks4', 'The marks of a task: tests, review, pushed, seen live.'), means(), ...all.slice(0, few).map(w => week(w, w === newest)));
  if (few < all.length) {
    const b = keyed('older', button('all', `Show ${count(all.length - few, 'older week')}`, () => {
      const more = all.slice(few).map(w => week(w, false));
      chosen.older = true;
      b.replaceWith(...more);
      drawn = of();
      more[0].querySelector('button').focus({ preventScroll: true });
    }));
    p.append(b);
  }
  return p;
}

/* what only unfolds: that part alone is drawn again, so that a press is answered at once */
function redraw(where, draw) {
  const held = document.activeElement && document.activeElement.dataset.k;
  (typeof where === 'string' ? $(where) : where).replaceWith(draw());
  drawn = of();
  shelf.focusOn(held);
}
const of = () => [got.seen, dayOf(got.now), JSON.stringify([filter, chosen]), Shell.phone()].join('|');

/* ---------- one receipt ---------- */

/* the way through the receipts goes as the page does: from a gap to the next gap, else from the newest to the oldest */
const order = ({ id, from }) => { const list = !view ? [] : /^gap:/.test(from || '') ? view.gaps : view.seen; return (list.some(r => r.id === id) ? list : view ? view.all : []).map(r => r.id); };
const read = mine => mine.data && !mine.data.error ? mine.data : null;
const shelf = Screen.shelf({
  kind: 'Receipt', out: 'Back to the receipts', own, address: addressOf, home: () => 'proof', order, page: () => render(),
  name: id => view.all.find(r => r.id === id).title,
  load: mine => Shell.read('receipt.json?id=' + encodeURIComponent(mine.id)),
  error: mine => mine.data && mine.data.error,
  say(mine) { const r = read(mine); return r && got && L.one(r, got.now); },
  fill(part, mine) {
    const r = read(mine), paper = Receipt.of({ now: got.now, open: mine.parts, render: shelf.redraw, known: id => view.all.some(x => x.id === id), read: id => shelf.read(id, 'led:' + id), visit: shelf.visit });
    if (part in L.CHECKS) return paper.check(r, part);
    if (part === 'made') return paper.made(r).slice(1);          // its row has said what it is
    if (part === 'asked') return [...paper.asked(r, ASKED).slice(1), ...(r.origin ? [el('h3', '', 'Where it came from'), el('p', 'words', whole(begun(plain(r.origin))))] : [])];
    if (part === 'runs') return [paper.total(r, 12)];
    return paper.some('decided', r.decided, 5, paper.line);
  },
});

/* ---------- reading and drawing ---------- */

function draw() {
  view = L.view(got, filter);
  const v = view;
  Shell.title('Proof');
  // a number stays with its word, and a task's name on one line
  Shell.headline(whole(v.headline.replace(/(\d) (?=[a-z])/g, '$1\u00a0')), v.subLine);
  if (v.all.length) filters.draw(v, 'Every receipt'); else filters.hide();
  const grid = el('div', 'grid');
  if (!v.seen.length) grid.append(el('p', 'none', v.all.length ? 'No receipt here.' : 'The first one comes with the first task that is begun.'));
  else {
    if (v.gaps.length && !v.filtered) grid.append(gaps());
    if (!(v.gaps.length && !v.filtered)) grid.classList.add('nogap');
    if (v.done > 1 || v.facets.check) grid.append(sums());
    grid.append(receipts());
  }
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
  const stood = view, asked = own();
  leave();
  const { open: left, row: from, story, ...rest } = was || {};
  Object.assign(chosen, was ? rest : { weeks: {}, older: false, gaps: false, sums: false });
  // the task that Cost chose when it was opened from here goes again
  if (was) filter.story = story;
  if (got && stood && drawn === of()) { view = stood; Shell.title('Proof'); shelf.sheet(); }       // it lies there as it was drawn
  else if (got) render();
  else {
    $('#page').textContent = '';
    Shell.waiting();
  }
  if (!asked) { shelf.focusOn(from); return load(); }
  return Promise.all([shelf.again({ ...(left && left.id === asked ? left : { id: asked }), ...(from && { link: from }) }), load()]);
}

async function load() {
  const mine = ++reads;
  try {
    const now = await Shell.read('receipts.json' + (got ? '?seen=' + encodeURIComponent(got.seen) : ''));
    if (mine !== reads) return;
    const news = !now.same || !view;
    got = now.same ? { ...got, ...now } : now;
    Shell.unread(null);
    // drawn again only when something changed, so the page does not move while it is read
    if (news) { render(); shelf.fresh(); }
    else $('#sub').textContent = L.view(got, filter).subLine;
  } catch (error) {
    if (mine !== reads) return;
    render();
    Shell.unread(error, got && got.now, 'record');
    if (!got) { Shell.headline('The receipts cannot be shown.'); filters.hide(); }
  }
}

Shell.page('proof', { open, close() { leave(); drawn = null; }, changed: () => { chosen.weeks = {}; render(); }, tick: load, key: e => Screen.key(e),
  kept: how => ({ ...chosen, weeks: { ...chosen.weeks }, story: filter.story, ...shelf.kept(how) }) });
})();
