/* The Proof page's sums: the JSON of receipts.py in, what the page says out. No DOM here, so the tests run it in node.
   The rules are in ../RULES.md; change both together. */
(function (root) {
  'use strict';
  const node = typeof module !== 'undefined' && module.exports;
  const T = node ? require('./tasklogic.js') : root.TaskLogic, S = node ? require('./sessionlogic.js') : root.SessionLogic;
  const { plain, dayName, dayOf, some, and } = T;
  const DAY = 86400000, IST = 330 * 60000;
  const WHEN = { d7: 7 * DAY, d30: 30 * DAY };
  const GROUPS = ['proof', 'prio', 'lane', 'when', 'check'];
  const STATES = ['gap', 'open', 'thin', 'whole', 'doing'];
  const LEVELS = ['good', 'na', 'open', 'thin', 'gap'];
  const CHECKS = { tests: 'Tests', review: 'Review', push: 'Pushed', live: 'Seen live' };
  const ITS = { tests: 'its tests', review: 'its review', push: 'its push', live: 'its live check' };

  const clock = text => new Date(Date.parse(text) + IST).toISOString().slice(11, 16);
  const date = (at, now) => { const name = dayName(dayOf(at), now && dayOf(now)); return name.slice(name.indexOf(' ') + 1); };       // "10 Mar"

  /* what each state of a check is called: in a cell, and in a sentence */
  const SAYS = {
    tests: {
      proven: ['Proven', 'With the change taken back its tests fail, and with it they pass.'],
      earlier: ['Proven in part', 'Its tests fail with the change taken back, but that was tried on an earlier copy, or on a part of it.'],
      run: ['All passed', 'It brought tests, and every test passed on exactly what was pushed.'],
      nocode: ['No code', 'It changed no code, so there was nothing to test.'],
      only: ['Tests only', 'It changed no code, but it brought tests.'],
      next: ['Before the push', 'It brought tests. Every test runs again before the push.'],
      said: ['Not on record', 'It brought tests, but no run of them is on record here: there is only what the session wrote.'],
      nothing: ['No commit', 'No commit names this task, so what it changed is not known.'],
      missing: ['No test', 'It changed code, and no test came with it.'],
    },
    review: {
      accepted: ['Accepted', 'A fresh session that did not build it accepted it.'],
      light: ['Not needed', 'A light task: your rules ask for no separate review.'],
      waived: ['Not needed', 'The planning file says that no separate review is needed.'],
      waits: ['To come', 'It is on the decision path, and its fresh review is still to come.'],
      unknown: ['Not on record', 'No review is on record, nor whether it needed one.'],
      missing: ['Missing', 'It is on the decision path and done, but no review is on record.'],
      back: ['Sent back', 'The last review on record sent it back, and none after it accepted it.'],
      changed: ['Changed since', 'Its code was changed after the review had accepted it.'],
    },
    push: {
      pushed: ['Pushed', 'It is out.'],
      part: ['In part', 'A part of it is out, the rest waits for the next push.'],
      waits: ['Waits', 'It waits for the next push.'],
      branch: ['On a branch', 'It is still on a branch of its own.'],
      nothing: ['No commit', 'No commit names this task, so there is nothing to follow.'],
    },
    live: {
      seen: ['Seen working', 'It was seen working in the live app.'],
      unneeded: ['Not needed', 'Nothing of it runs in the live app.'],
      closed: ['Closed', 'It was closed without a look at the live app.'],
      waits: ['To come', 'It has not been looked at in the live app yet.'],
      unknown: ['Not on record', 'Whether it works in the live app is not on record.'],
      failed: ['Failed', 'Its check in the live app failed.'],
      repaired: ['Repaired', 'Its check in the live app failed. What was made to repair it was seen working there.'],
    },
  };
  const GAP = { missing: { tests: 'no test came with its code', review: 'it is on the decision path and no review is on record' }, back: { review: 'its last review sent it back' },
    changed: { review: 'its code changed after the review' }, failed: { live: 'its live check failed' } };

  /* what makes a record thin */
  const THIN = { tests: { earlier: 'its tests are proven only in part', said: 'no run of its tests is on record', nothing: 'no commit names it' }, push: { nothing: 'no commit names it' },
    review: { unknown: 'no review is on record' }, live: { unknown: 'whether it works in the live app is not known' } };
  const WORST = ['gap', 'open', 'thin', 'na', 'good'];
  const thinOf = r => [...new Set(at(r, 'thin').map(k => THIN[k][r.checks[k].state]))];

  const shortOf = (name, got) => SAYS[name][got.state][0];
  const checkKey = (name, got) => `${name}:${shortOf(name, got)}`;          // two states with the same word are one choice

  function cell(name, got, now) {
    let [short, long] = SAYS[name][got.state];
    if (name === 'push' && got.state === 'pushed') {
      if (got.at) { short = date(got.at, now); long = `It went out on ${dayName(dayOf(got.at), now && dayOf(now))} at ${clock(got.at)}.`; }
      else if (got.by) long = `It was out by ${dayName(dayOf(got.by), now && dayOf(now))}. This machine’s push record does not show the day.`;
    }
    if (name === 'review' && got.state === 'accepted' && got.before) long = 'A fresh session that did not build it accepted it, after an earlier review had sent it back.';
    if (name === 'tests' && got.state === 'only' && !got.out) long += ' Every test runs again before the push.';
    if (got.so_far) { short = { proven: 'Proven so far', run: 'Passed so far' }[got.state] || short; long += ' This covers only what is committed: it is not finished.'; }
    return { level: got.level, short, long };
  }

  const at = (r, level) => Object.keys(CHECKS).filter(k => r.checks[k].level === level);
  const gapsOf = r => at(r, 'gap').map(k => GAP[r.checks[k].state][k]);

  const WITH = { open: 'still to come', thin: 'with a thin record', whole: 'with all of it on record', doing: 'not finished' };

  /* the whole receipt in a sentence */
  function says(r) {
    const gaps = gapsOf(r), open = at(r, 'open').map(k => ITS[k]), thin = thinOf(r);
    if (r.state === 'doing') return 'It is not finished yet.';
    if (gaps.length) return `It has ${gaps.length === 1 ? 'a gap' : `${['two', 'three', 'four'][gaps.length - 2]} gaps`}: ${gaps.length === 2 ? gaps.join(', and ') : and(gaps)}.`;
    // never "nothing is wrong": that is more than a record can tell
    if (open.length) return `No gap so far. Still to come: ${and(open)}.${thin.length ? ` The record is thin: ${and(thin)}.` : ''}`;
    if (thin.length) return `The record is thin: ${and(thin)}.`;
    return 'All its proof is on record.';
  }

  /* what was done about a live check that failed */
  const how = t => t.listed ? 'in the backlog' : !t.done ? 'not done yet' : t.live === 'seen' ? 'done and seen working' : t.live === 'waits' ? 'done but not yet seen working' : 'done';
  function followed(r) {
    const led = r.led_to;
    if (!led.length) return 'What was done about it is not on record.';
    return led.length === 1 ? `It went to ${led[0].id}, which is ${how(led[0])}.` : `It went to ${and(led.map(t => `${t.id} (${how(t)})`))}.`;
  }

  /* what is wrong with it, in the line of a card */
  function gapLine(r) {
    const text = gapsOf(r).join(', and '), led = r.led_to;
    return text[0].toUpperCase() + text.slice(1) + '.' + (r.checks.live.state !== 'failed' ? '' : led.length ? ` It went to ${and(led.map(t => `${t.id} (${how(t)})`))}.` : ' ' + followed(r));
  }

  /* whose words "what was done" are */
  function madeBy(made, now) {
    const day = date(made.at, now);
    return made.whole ? `In the words of the session that ${made.by === 'review' ? 'reviewed' : 'built'} it, ${day}.`
      : `${some(made.of, 'session')} worked on it, and none sums up the whole. This is from the last one that ${made.by === 'review' ? 'reviewed' : 'built'} it, ${day}.`;
  }

  /* ---------- the receipts, folded by the week they were finished in ---------- */

  const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
  const plus = (day, n) => new Date(Date.parse(day) + n * DAY).toISOString().slice(0, 10);
  const monday = day => plus(day, -((new Date(day).getUTCDay() + 6) % 7));
  function weekName(from, today) {
    const now = monday(today), to = plus(from, 6), [a, b, y] = [from, to, today].map(d => d.slice(0, 4)), month = d => ' ' + MONTHS[d.slice(5, 7) - 1];
    if (from === now) return 'This week';
    if (from === plus(now, -7)) return 'Last week';
    return `${+from.slice(8)}${from.slice(0, 7) !== to.slice(0, 7) ? month(from) : ''}${a !== b && a !== y ? ' ' + a : ''} to ${+to.slice(8)}${month(to)}${b !== y ? ' ' + b : ''}`;
  }
  const FOLDED = { gap: ['gap', 'with a gap'], open: ['open', 'still to come'], thin: ['thin', 'with a thin record'], whole: ['good'] };
  /* `seen` the newest first. Folded, a week still says how many of its tasks have a gap, wait for something or have a thin record */
  /* `all`: every receipt, when `seen` is only what a filter left: then a week says how many of its own match, and never that so few were finished */
  function weeks(seen, now, all) {
    const groups = new Map(), today = dayOf(now), of = r => r.state === 'doing' ? 'doing' : r.at ? monday(dayOf(r.at)) : 'none', whole = {};
    for (const r of all || []) whole[of(r)] = (whole[of(r)] || 0) + 1;
    const match = (key, n) => n === whole[key] ? (n === 1 ? 'the one there is matches' : `all ${n} match`) : `${n} of ${whole[key]} ${n === 1 ? 'matches' : 'match'}`;
    for (const r of seen) {
      const key = of(r);
      if (!groups.has(key)) groups.set(key, []);
      groups.get(key).push(r);
    }
    const place = k => k === 'doing' ? '9999' : k === 'none' ? '' : k;
    return [...groups].sort(([a], [b]) => place(a) < place(b) ? 1 : -1).map(([key, list]) => {
      if (key === 'doing') return { key, name: 'Not finished yet', list, says: all ? match(key, list.length) : some(list.length, 'task'), bar: [] };
      const bar = Object.entries(FOLDED).map(([state, [level, words]]) => ({ level, words, count: list.filter(r => r.state === state).length })).filter(p => p.count), told = bar.filter(p => p.words);
      return { key, name: key === 'none' ? 'No day on record' : weekName(key, today), list, bar: bar.map(({ level, count }) => ({ level, count })),
        says: [all ? match(key, list.length) : `${list.length} finished`, ...(told.length ? told.map(p => `${p.count} ${p.words}`) : [all && list.length === 1 ? 'on record' : 'all on record'])].join(' · ') };
    });
  }

  /* ---------- one receipt on its own screen ---------- */

  const BADGE = { gap: ['failed', 'A gap in it'], open: ['', 'Still to come'], thin: ['', 'A thin record'], whole: ['done', 'All on record'], doing: ['running', 'Not finished'] };
  const LANE = { decision: 'Decision path', light: 'Light' };
  /* `r` receipt.json. Its four checks are its first four parts, the one with the gap before the others: there each mark has its word */
  function one(r, now) {
    const said = says(r), thin = said.indexOf(' The record is thin'), on = r.state === 'doing', row = (id, name, text, empty, level) => ({ id, name, says: text, empty: !!empty, ...(level && { level }) });
    const checks = Object.keys(CHECKS).sort((a, b) => (r.checks[b].level === 'gap') - (r.checks[a].level === 'gap')).map(k => { const c = cell(k, r.checks[k], now); return row(k, CHECKS[k], c.short, false, c.level); });
    const points = r.criteria.length + (r.more_criteria || 0), n = r.decided.length;
    return {
      badge: BADGE[r.state], title: plain(r.title), facts: [r.id, r.priority, LANE[r.lane], on ? 'not finished' : r.at ? `finished ${date(r.at, now)}` : 'no day on record'].filter(Boolean).join(' · '),
      now: thin > 0 ? said.slice(0, thin) : said, next: thin > 0 ? said.slice(thin + 1) : r.checks.live.state === 'failed' ? followed(r) : '', steps: [],
      parts: [...checks,
        row('made', r.made && !r.made.whole ? 'What was done last' : on ? 'What is done so far' : 'What was done', !r.made ? 'Not on record' : r.made.whole ? 'In its session’s words' : 'No session sums up the whole', !r.made),
        row('asked', !points ? 'What was asked' : r.status === 'done' ? 'What it had to do' : 'What it has to do', points ? some(points, 'point') + (r.origin ? ', and where it came from' : '') : r.origin ? 'Where it came from' : 'Not on record', !points && !r.origin),
        row('runs', 'Sessions and tokens', !r.sessions ? 'None in the log' : `${some(r.sessions, 'session')}, ${r.tokens == null ? 'tokens not on record' : S.tokens(r.tokens) + ' tokens'}`, !r.sessions),
        row('decided', 'Your decisions', n ? `${n} on record` : 'None recorded', !n)],
    };
  }

  function headline(v, f) {
    if (!v.all.length) return 'No task has a receipt yet.';
    if (f.story && !f.words.length && !GROUPS.some(g => f[g].length)) {
      const r = v.all.find(r => r.id === f.story);
      if (!r) return `“${f.story}” has no receipt: it is not begun, or not in the planning file.`;
      return r.id + (r.state === 'gap' ? ` has a gap: ${gapsOf(r).join(', and ')}.` : { whole: ' has all its proof on record.', doing: ' is not finished yet.' }[r.state] || `: ${says(r)[0].toLowerCase()}${says(r).slice(1)}`);
    }
    const HAVE = { gap: ['has a gap', 'have a gap'], open: ['has something still to come', 'have something still to come'], thin: ['has a thin record', 'have a thin record'], whole: ['has all its proof on record', 'have all their proof on record'], doing: ['is not finished', 'are not finished'] };
    const n = v.seen.length, gaps = v.seen.filter(r => r.state === 'gap').length;
    if (f.on) return !n ? 'Nothing matches. Change the search or the filter to see the receipts again.'
      : `${some(n, 'receipt')} ${n > 1 ? 'match' : 'matches'}. ` + (n === 1 ? `It ${HAVE[v.seen[0].state][0]}.`
        : v.states[0].count === n ? `All ${HAVE[v.states[0].key][1]}.` : `${v.states[0].count} ${HAVE[v.states[0].key][v.states[0].count > 1 ? 1 : 0]}.`);
    const done = n - v.doing, open = v.seen.filter(r => r.state === 'open').length;
    if (!done) return 'No task is finished yet.';
    const wait = !open ? '' : ` ${open}${gaps ? ' more' : ''} ${open > 1 ? 'are' : 'is'} still to go out or to be seen live.`;
    return (gaps ? `${gaps} of ${some(done, 'finished task')} ${gaps > 1 ? 'have' : 'has'} a gap in ${gaps > 1 ? 'their' : 'its'} proof.` : `No gap in the proof of ${done > 1 ? `${done} finished tasks` : 'the one finished task'}.`) + wait;
  }

  function view(data, chosen) {
    const c = chosen || {}, f = { story: c.story || null, words: (c.q || '').trim().toLowerCase().split(/\s+/).filter(Boolean) }, now = Date.parse(data.now);
    for (const g of GROUPS) f[g] = c[g] || [];
    f.on = !!(f.story || f.words.length || GROUPS.some(g => f[g].length));
    const all = data.receipts.map(r => ({ ...r, title: plain(r.title), check: r.state === 'doing' ? [] : Object.keys(CHECKS).map(k => checkKey(k, r.checks[k])), proof: r.state, prio: r.priority || 'unknown', lane: r.lane || 'unknown' }));
    const is = (r, g, key) => g === 'when' ? !!r.at && now - Date.parse(r.at) <= WHEN[key] : r[g] === key;
    // of one check any of the chosen answers will do, but of two checks both must be so
    const checked = (r, skip) => Object.keys(CHECKS).every(k => { if (k === skip) return true; const of = f.check.filter(x => x.startsWith(k + ':')); return !of.length || of.some(x => r.check.includes(x)); });
    const fits = (r, skip) => GROUPS.every(g => g === skip || (g === 'check' ? checked(r, skip) : !f[g].length || f[g].some(k => is(r, g, k)))) && (!f.story || r.id === f.story)
      && f.words.every(w => `${r.id} ${r.title}`.toLowerCase().includes(w));
    // the choices this page does not know (a time of another page's) hold nothing back
    f.when = f.when.filter(k => WHEN[k]);
    f.check = f.check.filter(k => CHECKS[k.split(':')[0]]);
    const seen = all.filter(r => fits(r)).sort((a, b) => (b.at || '') < (a.at || '') ? -1 : (b.at || '') > (a.at || '') ? 1 : 0);

    const facets = {}, FIXED = { proof: STATES, lane: ['decision', 'light', 'unknown'], when: Object.keys(WHEN) };
    for (const g of GROUPS.filter(g => g !== 'check')) {
      const there = new Set([...all.map(r => r[g]), ...f[g]]);
      const keys = g === 'when' ? FIXED.when : FIXED[g] ? FIXED[g].filter(k => there.has(k)) : [...there].sort((a, b) => (a === 'unknown') - (b === 'unknown') || (a < b ? -1 : 1));
      facets[g] = keys.map(key => ({ key, on: f[g].includes(key), count: all.filter(r => is(r, g, key) && fits(r, g)).length }));
    }

    // an answer of a check is chosen in the panel of the four checks; among the filters it stands only once it is chosen
    if (f.check.length) facets.check = f.check.map(key => ({ key, name: key.replace(':', ': ').replace(/^\w+/, k => CHECKS[k]), on: true, count: seen.filter(r => r.check.includes(key)).length }));

    // how each check came out, over what is finished; one line for each word of the cells
    const done = seen.filter(r => r.state !== 'doing');
    const sums = Object.entries(CHECKS).map(([key, name]) => {
      const parts = new Map();
      // the other answers of a check that was chosen from stay, so that one can be added
      for (const r of f.check.some(x => x.startsWith(key + ':')) ? all.filter(r => r.state !== 'doing' && fits(r, key)) : done) {
        const got = r.checks[key], short = shortOf(key, got), id = checkKey(key, got);
        if (!parts.has(id)) parts.set(id, { id, level: got.level, short, count: 0, on: f.check.includes(id) });
        parts.get(id).count++;
      }
      const list = [...parts.values()].sort((a, b) => LEVELS.indexOf(a.level) - LEVELS.indexOf(b.level) || b.count - a.count);
      return { key, name, parts: list, worst: WORST.map(l => list.find(p => p.level === l)).find(Boolean) };
    });

    const v = { now: data.now, all, seen, facets, filtered: f.on, narrowed: false, sums, done: done.length, doing: seen.length - done.length, gaps: seen.filter(r => r.state === 'gap'),
      sessions: seen, find: 'Task or word', to: '#receipts', show: seen.length ? `Show ${some(seen.length, 'receipt')}` : 'No receipt matches' };
    // the worst first: the headline says that one, the line below it the others
    v.states = STATES.map(key => ({ key, count: seen.filter(r => r.state === key).length })).filter(s => s.count);
    v.headline = headline(v, f);
    const whole = done.filter(r => r.state === 'whole').length, thin = done.filter(r => r.state === 'thin').length, day = dayName(dayOf(data.now));
    v.subLine = [f.on && !f.story && v.states.length > 1 ? and(v.states.slice(1).map(s => `${s.count} ${WITH[s.key]}`)) + '.' : '', done.length && (f.on ? '' : `${whole} ${whole === 1 ? 'has' : 'have'} all of it on record${thin ? `, and ${thin} a thin record` : ''}.`), `Read ${day.slice(0, 3)} ${clock(data.now)}.`].filter(Boolean).join(' ');
    return v;
  }

  const api = { view, cell, says, followed, gapLine, madeBy, gapsOf, weeks, one, date, CHECKS };
  if (node) module.exports = api;
  else root.ProofLogic = api;
})(this);
