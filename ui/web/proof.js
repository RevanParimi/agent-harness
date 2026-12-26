/* The Proof page: one receipt per task. It draws what prooflogic.js worked out from receipts.json, and one receipt with its evidence
   from receipt.json. Everything from the records is put on the page as text, never as HTML. */
(function () {
'use strict';
const L = ProofLogic;
const { $, el, svg, button, tip, count, nameOf, keyed } = Parts;
const { plain } = TaskLogic, { begun } = DecisionLogic, { tokens } = SessionLogic;
const { filters } = Shell, { filter } = filters;
const SHOWN = 20;                           // receipts before "more"
const FEW = () => Shell.phone() ? 2 : 5;   // gaps before all are asked for
const ASKED = 3;                            // lines of what was asked, before all of them
const COMMITS = 3;

const chosen = { shown: SHOWN, gaps: false, sums: false };      // Back brings it again
let reading = null;                        // the receipt being read: { id, from, data or error, open: { part: true } }
let got = null, view = null;
let reads = 0;

const MARKS = { good: 'M5 9.4l2.7 2.7L13 6.6', na: 'M5.5 9h7', open: '', thin: 'M6 9h.01M9 9h.01M12 9h.01', gap: 'M6 6l6 6M12 6l-6 6' };
function mark(level) {
  const s = svg('svg', { viewBox: '0 0 18 18', class: 'mk ' + level, 'aria-hidden': 'true' });
  svg('circle', { cx: 9, cy: 9, r: 8 }, s);
  if (MARKS[level]) svg('path', { d: MARKS[level] }, s);
  return s;
}
/* a task's name stays on one line */
const whole = text => text.replace(/([A-Z\d])-(?=[A-Z\d])/g, '$1\u2060-\u2060');
const big = name => name[0].toUpperCase() + name.slice(1);
const words = (cls, text) => el('span', cls, text);
const meta = (r, ...more) => [r.id, r.priority, r.lane !== 'unknown' && nameOf('lane', r.lane), ...more].filter(Boolean).join(' · ');
const finished = r => r.state === 'doing' ? 'Not finished' : r.at ? `Finished ${L.date(r.at, got.now)}` : 'No day on record';
const spent = r => r.tokens == null ? null : `${tokens(r.tokens)}\u00a0tokens`;

/* ---------- the page ---------- */

function row(r, where, cls, ...inside) {
  const key = `${where}:${r.id}`, b = keyed(key, button('tk ' + cls, null, () => read(r.id, key)));
  b.append(...inside.filter(Boolean));
  if (reading && reading.id === r.id) b.classList.add('on');
  return b;
}

/* what is wrong comes first, and what was done about it */
function gaps() {
  const p = el('section', 'p'), list = chosen.gaps ? view.gaps : view.gaps.slice(0, FEW());
  p.id = 'gaps';
  const head = el('div', 'ph');
  head.append(el('h2', '', 'Look at these first'), el('span', 'mut', count(view.gaps.length, 'task')));
  p.append(head);
  for (const r of list) {
    const live = r.checks.live.state === 'failed';
    p.append(row(r, 'gap', 'flat', words('name', r.title), words('why', whole(begun(L.gapsOf(r).join(', and ')) + '.' + (live ? ' ' + L.followed(r) : ''))), words('sub', meta(r, finished(r)))));
  }
  if (view.gaps.length > FEW()) {
    const b = keyed('gaps', button('rest', chosen.gaps ? 'Show fewer' : `Show all ${view.gaps.length}`, () => { chosen.gaps = !chosen.gaps; render(); }));
    b.setAttribute('aria-expanded', chosen.gaps);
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
  const phone = Shell.phone(), picked = view.sums.some(s => s.parts.some(x => x.on)), short = phone && !chosen.sums && !picked;
  for (const s of view.sums) {
    const part = el('section'), bar = el('div', 'meter tall'), ul = el('ul');
    bar.setAttribute('aria-hidden', 'true');
    const say = x => [mark(x.level), words('', x.short), el('b', '', x.count)];
    for (const x of s.parts) {
      const i = el('i', x.level), li = el('li');
      i.style.flexGrow = x.count;
      bar.append(i);
      const b = keyed('sum:' + x.id, button('sum', null, () => pick(x.id)));
      b.setAttribute('aria-pressed', x.on);
      b.append(...say(x));
      li.append(b);
      ul.append(li);
    }
    part.append(el('h3', '', s.name), bar);
    // on a phone the four bars and the worst of each, until all is asked for
    if (short) { const li = el('p', 'worst'); li.append(...say(s.worst)); part.append(li); } else part.append(ul);
    box.append(part);
  }
  p.append(head, box);
  if (phone && !picked) {
    const b = keyed('sums', button('rest', short ? 'Show every answer' : 'Show less', () => { chosen.sums = short; render(); }));
    b.setAttribute('aria-expanded', !short);
    p.append(b);
  }
  return p;
}

/* the receipts with one answer of a check */
function pick(id) {
  filter.check = filter.check.includes(id) ? filter.check.filter(k => k !== id) : [...filter.check, id];
  chosen.shown = SHOWN;
  render();
  if (Shell.phone() && filter.check.length) $('#receipts').scrollIntoView();
}

function receipts() {
  const p = el('section', 'p'), left = view.seen.length - chosen.shown, head = el('div', 'rc head');
  p.id = 'receipts';
  const top = el('div', 'ph');
  top.append(el('h2', '', 'Receipts'), el('span', 'mut', 'The newest first. Open one to see its evidence.'));
  head.setAttribute('aria-hidden', 'true');
  head.append(words('', 'Task'), ...Object.values(L.CHECKS).map(name => words('', name)));
  p.append(top, head);
  for (const r of view.seen.slice(0, chosen.shown)) {
    const task = el('span', 'what');
    task.append(words('name', r.title), words('sub', meta(r, finished(r), spent(r))));
    p.append(row(r, 'receipt', 'flat rc', task, ...Object.keys(L.CHECKS).map(k => {
      const c = L.cell(k, r.checks[k], got.now), e = el('span', 'ck ' + c.level);
      e.append(mark(c.level), el('small', '', L.CHECKS[k] + ' '), words('', c.short));
      return e;
    })));
  }
  if (left > 0) p.append(keyed('more', button('all', `Show ${Math.min(40, left)} more of ${left}`, () => { chosen.shown += 40; render(); })));
  return p;
}

/* ---------- one receipt ---------- */

const own = () => new URLSearchParams(location.search).get('task');

async function read(id, from) {
  const mine = reading = { id, from: from || (reading && reading.from) || 'receipt:' + id, open: {} };
  render();
  $('#detail .dx').focus({ preventScroll: true });
  try { mine.data = await Shell.read('receipt.json?id=' + encodeURIComponent(id)); } catch (error) { mine.error = error.message; }
  if (reading === mine) render();
}

const fromTask = () => (history.state || {}).from === 'tasks';           // opened from an open task on Tasks: the way out leads back to it
function shut() {
  if (fromTask() && !Shell.left()) { history.back(); return; }
  const { from } = reading;
  reading = null;
  render();
  // shut, the address is the page's own; left by Back, it is already another
  if (own() && !Shell.left()) Shell.move('proof', () => {}, { instead: true });
  const again = from && document.querySelector(`[data-k="${CSS.escape(from)}"]`);
  if (again) again.focus({ preventScroll: true });
}

function way(key, text, href) {
  const a = keyed('d:' + key, el('a', 'go', text));
  a.href = href;
  a.addEventListener('click', e => {
    if (e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;            // a new tab is the browser's
    e.preventDefault();
    Shell.visit(href);
  });
  return a;
}
const session = id => 'sessions?session=' + encodeURIComponent(id);

/* a list of which only the first are shown until all are asked for */
function some(part, list, few, draw, cls = '') {
  const all = reading.open[part], ul = el('ul', cls), out = [ul];
  for (const x of all ? list : list.slice(0, few)) ul.append(draw(x));
  if (list.length > few) {
    const b = keyed('d:' + part, button('rest', all ? 'Show fewer' : `Show all ${list.length}`, () => { reading.open[part] = !all; render(); }));
    b.setAttribute('aria-expanded', !!all);
    out.push(b);
  }
  return out;
}
const line = text => el('li', '', whole(begun(plain(text))));

const FILES = { code: ['file with code', 'files with code'], test: ['test file', 'test files'], doc: ['document', 'documents'] };
const WHERE = { pushed: 'out', main: 'waits', branch: 'on a branch' };

const EVIDENCE = {
  tests(r) {
    const out = [], proof = r.proofs[0], t = r.checks.tests;
    const more = [proof && proof.said && `The last try: ${proof.said} with it.`, ['proven', 'earlier', 'only'].includes(t.state) && t.suite && 'Every test passed again on what was pushed.',
      t.files && `${count(t.files, 'test file')} came with it.`].filter(Boolean).join(' ');
    if (more) out.push(el('p', 'mut', more));
    if (r.told && t.state !== 'nocode') out.push(el('h4', '', `What the session wrote, ${L.date(r.told.at, got.now)}`), ...some('told', r.told.items, 2, line));
    return out;
  },
  review(r) {
    const out = [], v = r.checks.review;
    if (r.verdict) out.push(el('h4', '', 'What the reviewer wrote'), el('p', 'words', whole(r.verdict)));
    if (v.session) out.push(way('review', 'Open the review’s session', session(v.session)));
    return out;
  },
  push(r) {
    const says = r.deployed ? [el('h4', '', 'What the planning file says'), el('p', 'words', whole(begun(plain(r.deployed))))] : [];
    if (!r.commits.length) return says;
    const files = {};
    for (const c of r.commits) for (const k in c.files) files[k] = (files[k] || 0) + c.files[k];
    const changed = Object.keys(FILES).filter(k => files[k]).map(k => `${files[k]} ${FILES[k][files[k] === 1 ? 0 : 1]}`);
    const out = [el('p', 'mut', `${count(r.commits.length + r.more_commits, 'commit')}` + (changed.length && !r.more_commits ? `, with ${TaskLogic.and(changed)}. A file counts once for each commit.` : '.'))];
    return [...says, ...out, ...some('commits', [...r.commits].sort((a, b) => !!b.files.code - !!a.files.code), COMMITS, c => {
      const li = el('li');
      li.append(words('clamp', begun(plain(c.subject))), words('sub', `${c.id} · ${L.date(c.at, got.now)} · ${WHERE[c.where]}`));
      return li;
    }, 'record')];
  },
  live(r) {
    const out = [];
    if (r.live_said) out.push(el('p', 'words', whole(begun(plain(r.live_said)))));
    if (r.checks.live.state === 'failed') {
      for (const t of r.led_to) if (view.all.some(x => x.id === t.id)) out.push(keyed('led:' + t.id, button('rest led', `Open ${t.id}`, () => read(t.id))));
    }
    return out;
  },
};

function sheet() {
  const root = $('#detail'), on = !!reading;
  if (!on && root.hidden) return;
  const same = !root.hidden && root.dataset.id === (on ? reading.id : ''), scrolled = root.scrollTop;
  root.dataset.id = on ? reading.id : '';
  root.textContent = '';
  root.hidden = !on;
  root.classList.toggle('slip', on);
  Shell.over(on && shut, on && 'proof?task=' + encodeURIComponent(reading.id));
  if (!on) return;
  root.setAttribute('aria-label', 'Receipt');
  const top = el('div', 'dtop'), { data: r, error } = reading;
  top.append(keyed('d:back', button('dx', fromTask() ? 'Back to the task' : 'Back to the receipts', shut)));
  root.append(top);
  if (!r) { root.append(el('p', 'mut', error || 'Reading the receipt…')); return; }
  root.append(el('span', 'bd ' + ({ gap: 'failed', whole: 'done', doing: 'running' }[r.state] || ''), nameOf('proof', r.state)), el('h2', '', plain(r.title)),
    el('p', 'mut', meta({ ...r, lane: r.lane || 'unknown' }, finished(r))), el('p', 'trust', whole(L.says(r) + (r.checks.live.state === 'failed' ? ' ' + L.followed(r) : ''))));
  root.append(el('h3', '', r.made && !r.made.whole ? 'What was done last' : r.state === 'doing' ? 'What is done so far' : 'What was done'));
  if (r.made) root.append(...some('made', r.made.items, 2, line), el('p', 'mut', L.madeBy(r.made, got.now)));
  else root.append(el('p', 'mut', 'Not on record: no session in the log says it.'));
  if (r.criteria.length) {
    root.append(el('h3', '', 'What it had to do'), ...some('asked', r.criteria, ASKED, line));
    if (r.more_criteria && reading.open.asked) root.append(el('p', 'mut', `Its card has ${r.more_criteria} more.`));
  } else if (r.origin) root.append(el('h3', '', 'What was asked'), el('p', 'words', whole(begun(plain(r.origin)))));
  // what is wrong stands first, the others in the order of the list
  for (const k of Object.keys(L.CHECKS).sort((a, b) => (r.checks[b].level === 'gap') - (r.checks[a].level === 'gap'))) {
    const c = L.cell(k, r.checks[k], got.now), box = el('section', 'proof ' + c.level), head = el('h3');
    head.append(mark(c.level), words('', L.CHECKS[k]), el('b', '', c.short));
    box.append(head, el('p', 'words', c.long), ...EVIDENCE[k](r));
    root.append(box);
  }
  const sum = el('section', 'proof total'), head = el('h3');
  head.append(words('', 'Tokens'), el('b', '', r.tokens == null ? 'Not on record' : tokens(r.tokens)));
  sum.append(head, el('p', 'mut', r.shared ? 'One of its sessions worked on several tasks, so its own part is not known.' : !r.sessions ? 'No session of it is in the log.'
    : `${count(r.sessions, 'session')}, with ${r.sessions === 1 ? 'its' : 'their'} helpers.${r.missing ? ` ${r.missing} of them left no figure.` : ''}`));
  sum.append(...some('runs', r.runs, 4, s => {
    const li = el('li'), a = way('run:' + s.id, big(s.step || nameOf('kind', s.kind)), session(s.id));
    li.append(a, words('sub', [L.date(s.start, got.now), s.model && nameOf('model', s.model), spent(s), s.result && nameOf('result', s.result)].filter(Boolean).join(' · ')));
    return li;
  }, 'record'));
  if (r.sessions) sum.append(way('cost', 'Where its tokens went', 'cost?task=' + encodeURIComponent(r.id)));
  root.append(sum);
  if (r.decided.length) root.append(el('h3', '', 'What you decided'), ...some('decided', r.decided, 3, line));
  if (r.criteria.length && r.origin) root.append(el('h3', '', 'Where it came from'), el('p', 'words', whole(begun(plain(r.origin)))));
  root.scrollTop = same ? scrolled : 0;
}

/* ---------- reading and drawing ---------- */

function draw() {
  view = L.view(got, filter);
  const v = view;
  // a number stays with its word, and a task's name on one line
  Shell.headline(whole(v.headline.replace(/(\d) (?=[a-z])/g, '$1\u00a0')), v.subLine);
  if (v.all.length) filters.draw(v, 'Every receipt'); else filters.hide();
  const grid = el('div', 'grid');
  if (!v.seen.length) grid.append(el('p', 'none', v.all.length ? 'No receipt here.' : 'The first one comes with the first task that is begun.'));
  else {
    if (v.gaps.length && !v.filtered) grid.append(gaps());
    if (v.done > 1 || v.facets.check) grid.append(sums());
    if (!(v.gaps.length && !v.filtered)) grid.classList.add('nogap');
    grid.append(receipts());
  }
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

function leave() {
  reads++;
  view = reading = null;
  $('#detail').classList.remove('slip');
  tip(null);
}

function open(was) {
  leave();
  Object.assign(chosen, was ? { shown: was.shown, gaps: was.gaps, sums: was.sums } : { shown: SHOWN, gaps: false, sums: false });
  // the task that Cost chose when it was opened from here goes again
  if (was) filter.story = was.story;
  if (got) render();
  else {
    $('#page').textContent = '';
    Shell.headline('Reading the receipts…');
  }
  const asked = own(), show = () => asked && got && own() === asked && !reading && read(asked);
  return Promise.all([show(), load().then(show)]);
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
    if (news) render();
    else $('#sub').textContent = L.view(got, filter).subLine;
  } catch (error) {
    if (mine !== reads) return;
    render();
    Shell.unread(error, got && got.now, 'record');
    if (!got) { Shell.headline('The receipts cannot be shown.'); filters.hide(); }
  }
}

Shell.page('proof', { open, close: leave, changed: () => { chosen.shown = SHOWN; render(); }, tick: load, kept: () => ({ ...chosen, story: filter.story }) });
})();
