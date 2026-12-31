/* A receipt's evidence, as the Proof page and a task's own screen both show it: the four checks with what is on record of each, then the sessions and tokens.
   Only the pages that lean on it bring it (ui/packs.py). Everything from the records is put on the page as text, never as HTML. */
(function (root) {
'use strict';
const L = ProofLogic;
const { el, button, count, nameOf, keyed, mark } = Parts;
const { plain } = TaskLogic, { begun } = DecisionLogic, { tokens } = SessionLogic;
const COMMITS = 3;
const FILES = { code: ['file with code', 'files with code'], test: ['test file', 'test files'], doc: ['document', 'documents'] };
const WHERE = { pushed: 'out', main: 'waits', branch: 'on a branch' };

/* a task's name stays on one line */
const whole = text => text.replace(/([A-Z\d])-(?=[A-Z\d])/g, '$1\u2060-\u2060');
const big = name => name[0].toUpperCase() + name.slice(1);
const words = (cls, text) => el('span', cls, text);
const line = text => el('li', '', whole(begun(plain(text))));
const session = id => 'sessions?session=' + encodeURIComponent(id);

/* `now` the time of the reading, `open` what of its lists is open whole ({ part: true }), `render` draws it again, `known(id)` whether a task can be opened here and
   `read(id)` opens it, `visit(address, key)` goes to another page (else as any link) */
function of({ now, open, render, known, read, visit = address => Shell.visit(address) }) {
  function way(key, text, href) {
    const a = keyed('d:' + key, el('a', 'go', text));
    a.href = href;
    a.addEventListener('click', e => {
      if (e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;            // a new tab is the browser's
      e.preventDefault();
      visit(href, 'd:' + key);
    });
    return a;
  }

  /* a list of which only the first are shown until all are asked for */
  function some(part, list, few, draw, cls = '') {
    const all = open[part], ul = el('ul', cls), out = [ul];
    for (const x of all ? list : list.slice(0, few)) ul.append(draw(x));
    if (list.length > few) {
      const b = keyed('d:' + part, button('rest', all ? 'Show fewer' : `Show all ${list.length}`, () => { open[part] = !all; render(); }));
      b.setAttribute('aria-expanded', !!all);
      out.push(b);
    }
    return out;
  }

  const EVIDENCE = {
    tests(r) {
      const out = [], proof = r.proofs[0], t = r.checks.tests;
      const more = [proof && proof.said && `The last try: ${proof.said} with it.`, ['proven', 'earlier', 'only'].includes(t.state) && t.suite && 'Every test passed again on what was pushed.',
        t.files && `${count(t.files, 'test file')} came with it.`].filter(Boolean).join(' ');
      if (more) out.push(el('p', 'mut', more));
      if (r.told && t.state !== 'nocode') out.push(el('h4', '', `What the session wrote, ${L.date(r.told.at, now)}`), ...some('told', r.told.items, 2, line));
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
        li.append(words('clamp', begun(plain(c.subject))), words('sub', `${c.id} · ${L.date(c.at, now)} · ${WHERE[c.where]}`));
        return li;
      }, 'record')];
    },
    live(r) {
      const out = [];
      if (r.live_said) out.push(el('p', 'words', whole(begun(plain(r.live_said)))));
      for (const t of r.led_to) if (known(t.id)) out.push(keyed('led:' + t.id, button('rest led', `Open ${t.id}`, () => read(t.id))));
      return out;
    },
  };

  /* one check: what its answer means, then what is on record of it */
  const check = (r, k) => [el('p', 'words', L.cell(k, r.checks[k], now).long), ...EVIDENCE[k](r)];
  /* what is wrong stands first, the others in the order of the list */
  function checks(r) {
    return Object.keys(L.CHECKS).sort((a, b) => (r.checks[b].level === 'gap') - (r.checks[a].level === 'gap')).map(k => {
      const c = L.cell(k, r.checks[k], now), box = el('section', 'proof ' + c.level), head = el('h3');
      head.append(mark(c.level), words('', L.CHECKS[k]), el('b', '', c.short));
      box.append(head, ...check(r, k));
      return box;
    });
  }

  /* its tokens as the sum, with its sessions */
  function total(r, few = 4) {
    const sum = el('section', 'proof total'), head = el('h3');
    head.append(words('', 'Tokens'), el('b', '', r.tokens == null ? 'Not on record' : tokens(r.tokens)));
    sum.append(head, el('p', 'mut', r.shared ? 'One of its sessions worked on several tasks, so its own part is not known.' : !r.sessions ? 'No session of it is in the log.'
      : `${count(r.sessions, 'session')}, with ${r.sessions === 1 ? 'its' : 'their'} helpers.${r.missing ? ` ${r.missing} of them left no figure.` : ''}`));
    sum.append(...some('runs', r.runs, few, s => {
      const li = el('li'), a = way('run:' + s.id, big(s.step || nameOf('kind', s.kind)), session(s.id));
      li.append(a, words('sub', [L.date(s.start, now), s.model && nameOf('model', s.model), s.tokens != null && `${tokens(s.tokens)}\u00a0tokens`, s.result && nameOf('result', s.result)].filter(Boolean).join(' · ')));
      return li;
    }, 'record'));
    if (r.sessions) sum.append(way('cost', 'Where its tokens went', 'cost?task=' + encodeURIComponent(r.id)));
    return sum;
  }

  /* what was done, in a session's own words, and what it had to do */
  function made(r) {
    if (!r.made && !r.sessions && r.status !== 'done') return [];          // of a task that no session of the log worked on nothing is missing
    return [el('h3', '', r.made && !r.made.whole ? 'What was done last' : r.begun === false ? 'Noted before it began' : r.state === 'doing' ? 'What is done so far' : 'What was done'),
      ...(r.made ? [...some('made', r.made.items, 2, line), el('p', 'mut', L.madeBy(r.made, now))] : [el('p', 'mut', 'Not on record: no session in the log says it.')])];
  }
  function asked(r, few) {
    if (!r.criteria.length) return [];
    return [el('h3', '', r.status === 'done' ? 'What it had to do' : 'What it has to do'), ...some('asked', r.criteria, few, line), ...(r.more_criteria && (open.asked || r.criteria.length <= few) ? [el('p', 'mut', `Its card has ${r.more_criteria} more.`)] : [])];
  }

  return { way, some, line, check, checks, total, made, asked };
}

const api = { of, whole };
root.Receipt = api;
})(this);
