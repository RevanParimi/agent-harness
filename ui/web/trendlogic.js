/* The Trends page's sums: the list of sessionlist.py in, what the page says out. No DOM here, so the tests run it in node.
   The rules are in ../RULES.md; change both together. */
(function (root) {
  'use strict';
  const node = typeof module !== 'undefined' && module.exports;
  const S = node ? require('./sessionlogic.js') : root.SessionLogic, C = node ? require('./costlogic.js') : root.CostLogic;
  const { tokens, date, dayOf } = S, { monday, plus, percent } = C;
  const SHOWN = 12;                        // weeks drawn
  const LEAST = 5;                         // tasks or sessions on each side, or nothing is compared
  const SURE = 1.96, CHANCE = .05;         // a difference this large comes by chance once in twenty times
  const WORK = ['build', 'review', 'care', 'unknown', 'outside'],      // outside: beside the autopilot, by a session started for the task
    MODEL = ['opus', 'sonnet', 'haiku', 'unknown'];
  const REOPENS = ['back', 'failed', 'you', 'handed'];      // work handed over after a "done" goes on (Tonight, of one night, lets that stand)
  const NAMED = /^([A-Z]{2,})(?:-[A-Z]+)*-\d/;        // "FIX-41" is one of the FIX tasks

  const sum = (list, of) => list.reduce((a, x) => a + of(x), 0);
  const some = (n, word) => `${n === 1 ? 'One' : n.toLocaleString('en-US')} ${word}${n === 1 ? '' : 's'}`;
  const plain = (n, word) => `${n} ${word}${n === 1 ? '' : 's'}`;
  const weekOf = s => monday(dayOf(s.start));
  function middle(list) {
    if (!list.length) return null;
    const l = [...list].sort((a, b) => a - b), h = l.length >> 1;
    return l.length % 2 ? l[h] : (l[h - 1] + l[h]) / 2;
  }

  /* Mann and Whitney's rank test, as a z: below 0 when `a` is the smaller. No shape of the figures is assumed */
  function rank(a, b) {
    const n = a.length, m = b.length, wins = sum(a, x => sum(b, y => x > y ? 1 : x === y ? .5 : 0));
    return n && m ? (wins - n * m / 2) / Math.sqrt(n * m * (n + m + 1) / 12) : 0;
  }
  /* Fisher's exact test, both sides: how often chance alone would part x of n and y of m this far or farther */
  function fisher(x, n, y, m) {
    const log = [0];
    for (let i = 1; i <= n + m; i++) log.push(log[i - 1] + Math.log(i));
    const pick = (a, k) => log[a] - log[k] - log[a - k], k = x + y;
    const at = i => Math.exp(pick(n, i) + pick(m, k - i) - pick(n + m, k)), here = at(x) * (1 + 1e-7);
    let p = 0;
    for (let i = Math.max(0, k - m); i <= Math.min(n, k); i++) if (at(i) <= here) p += at(i);
    return Math.min(1, p);
  }

  function filterOf(chosen) {
    const c = chosen || {}, f = { work: c.work || [], model: c.model || [], story: c.story || null, q: (c.q || '').trim().toLowerCase() };
    f.on = !!(f.work.length || f.model.length || f.story || f.q);
    return f;
  }
  const KIND_OF = /^[a-z]{2,}-$/;          // "fix-" asks for a kind of task, by its id
  const fits = (s, f, skip) => (skip === 'work' || !f.work.length || f.work.includes(s.work)) && (skip === 'model' || !f.model.length || f.model.includes(s.model))
    && (!f.story || s.story === f.story) && (!f.q || `${s.story || ''} ${KIND_OF.test(f.q) ? '' : s.title || ''}`.toLowerCase().includes(f.q));

  /* The finished tasks, each in the week that finished it. Judged on all their sessions; the filter then takes its part of the tokens */
  function tasksOf(all, f) {
    const by = new Map(), tasks = [], upkeep = [], shared = new Set(all.flatMap(s => s.shared || []));
    for (const s of all) if (s.story) by.set(s.story, [...(by.get(s.story) || []), s]);
    for (const [story, list] of by) {
      let end = null;
      for (const s of list) if (s.finished) end = s; else if (REOPENS.includes(s.result)) end = null;
      if (!end) continue;
      const mine = list.filter(s => fits(s, f));
      if (!mine.length) continue;
      if (!list.some(s => s.work === 'build' || s.work === 'review')) { upkeep.push(weekOf(end)); continue; }
      const kind = NAMED.exec(story);
      tasks.push({ story, week: weekOf(end), kind: kind && kind[1], sessions: mine.length,
        tokens: shared.has(story) || mine.some(s => s.tokens == null) ? null : sum(mine, s => s.tokens),
        works: WORK.map(key => ({ key, tokens: sum(mine.filter(s => s.work === key), s => s.tokens || 0) })).filter(w => w.tokens) });
    }
    return { tasks, upkeep };
  }

  const share = (list, of) => ({ n: list.length, of, share: of ? list.length / of : null });
  /* what a stretch of time comes to: one week, or two */
  function figures(tasks, sessions) {
    const known = tasks.filter(t => t.tokens != null), ended = sessions.filter(s => s.result !== 'running'), result = key => sessions.filter(s => s.result === key);
    const verdicts = sessions.filter(s => s.work === 'review' && (s.result === 'done' || s.result === 'back')).length;
    return {
      tasks, sizes: known.map(t => t.tokens), unmeasured: tasks.length - known.length,
      typical: middle(known.map(t => t.tokens)), average: known.length ? sum(known, t => t.tokens) / known.length : null,
      parts: WORK.map(key => ({ key, tokens: sum(known, t => sum(t.works.filter(w => w.key === key), w => w.tokens)) / known.length })).filter(p => p.tokens),
      each: tasks.length ? sum(tasks, t => t.sessions) / tasks.length : null,
      sessions: sessions.length, ended: ended.length, verdicts, opus: sessions.filter(s => s.to_opus).length,
      back: share(result('back'), verdicts), failed: share(result('failed'), ended.length), handed: share(result('handed'), ended.length),
    };
  }

  /* 'less' or 'more' only when chance would seldom do it; 'same': no clear change; 'few': too few on a side; 'none': nothing was before */
  const way = (z, sure) => sure ? (z < 0 ? 'less' : 'more') : 'same';
  function ranked(before, now) {
    const z = rank(now, before), was = middle(before), is = middle(now);
    return { before: was, now: is, by: was ? is / was - 1 : null,
      change: before.length < LEAST || now.length < LEAST ? 'few' : way(z, Math.abs(z) >= SURE && was !== is) };
  }
  function shared(before, now) {
    return { before: before.share, now: now.share, counts: [before, now],
      change: before.of < LEAST || now.of < LEAST ? 'few' : way(now.share - before.share, fisher(now.n, now.of, before.n, before.of) < CHANCE) };
  }

  function compare(before, now, anything) {
    const each = ranked(before.tasks.map(t => t.sessions), now.tasks.map(t => t.sessions));
    const list = [
      { key: 'tokens', ...ranked(before.sizes, now.sizes) }, { key: 'each', ...each, before: before.each, now: now.each },
      { key: 'finished', before: before.tasks.length, now: now.tasks.length, change: null },
      ...['back', 'failed', 'handed'].map(key => ({ key, ...shared(before[key], now[key]) }))];
    return anything ? list : list.map(c => ({ ...c, change: 'none' }));
  }

  /* The same comparison without the kinds of task that stand on one side only: five or more there, none on the other. Such a kind moves the
     typical task by itself, and says nothing of whether the work got cheaper. null when there is none */
  function fairly(before, now, kinds) {
    const gone = kinds.filter(k => Math.min(...k.counts) === 0 && Math.max(...k.counts) >= LEAST);
    if (!gone.length) return null;
    const names = gone.map(k => k.key), rest = list => list.filter(t => !names.includes(t.kind)), a = rest(before.tasks), b = rest(now.tasks);
    const size = list => list.filter(t => t.tokens != null).map(t => t.tokens), each = list => list.map(t => t.sessions);
    const mean = list => list.length ? sum(list, t => t.sessions) / list.length : null;
    return { names, left: before.tasks.length - a.length + now.tasks.length - b.length, said: gone.map(k => `${Math.max(...k.counts)} ${k.key}`).join(' and ') + ' tasks',
      tokens: ranked(size(a), size(b)), each: { ...ranked(each(a), each(b)), before: mean(a), now: mean(b) } };
  }

  /* does the largest kind of task that has enough on both sides show the same change? Another mix of work can make one by itself */
  function alike(v, change) {
    const kind = v.kinds.filter(k => k.change === 'less' || k.change === 'more' || k.change === 'same').sort((a, b) => Math.min(...b.counts) - Math.min(...a.counts))[0];
    return { kind, said: !kind ? 'No kind of task has enough in both to check it like for like'
      : `${kind.key} tasks alone show ${kind.change === change ? 'it too' : kind.change === 'same' ? 'no clear change' : 'the opposite'}` };
  }

  /* the search for one kind of task, as the page's own rows fill it in: "FIX-" */
  const onlyKind = f => !f.work.length && !f.model.length && !f.story && KIND_OF.test(f.q) ? f.q.slice(0, -1).toUpperCase() : null;

  /* whose tokens the headline speaks of */
  const PART = { build: 'The build part', review: 'The review part', care: 'The upkeep part', opus: 'Opus’s part', sonnet: 'Sonnet’s part', haiku: 'Haiku’s part' };
  function subject(f) {
    const kind = onlyKind(f), one = [...f.work, ...f.model];
    if (!f.on || f.story) return 'A finished task takes';
    if (kind) return `A finished ${kind} task takes`;
    return `${!f.q && one.length === 1 && PART[one[0]] ? PART[one[0]] + ' of a finished task' : 'The part of a finished task that matches'} is`;
  }
  const howFar = by => by > 1 ? Math.round(by * 100) + '%' : percent(Math.abs(by));

  function headline(v, f, any, from) {
    if (!any) return 'The log holds no session of the autopilot yet.';
    if (!v.total) return 'Nothing matches. Loosen a filter to see the weeks again.';
    const c = v.compare[0], n = v.now.sizes.length, kind = onlyKind(f), fair = v.fair;
    if (c.now == null) return `No task has finished since ${date(from)}${f.on ? ' that matches' : ''}.`;
const head = `${subject(f)} ${tokens(c.now)} tokens`;
    if (c.change === 'none') return `${head}. It is too early to compare.`;
    if (c.change === 'few') return `${head}. ` + (n < LEAST ? `${some(n, 'finished task')} ${n === 1 ? 'is' : 'are'} too few to compare.` : 'Too few finished in the two weeks before to compare.');
    if (c.change === 'same') return `${head}. That is no clear change from the two weeks before.`;
    const change = `${head}, ${howFar(c.by)} ${c.change} than in the two weeks before`;
    const like = !fair && !kind && alike(v, c.change);
    // the largest kind of task says otherwise: that comes before the figure
    if (like && like.kind && like.kind.change !== c.change) return `Not clearly ${c.change === 'less' ? 'better' : 'worse'}. ${head}, against ${tokens(c.before)} before, but ${like.said}.`;
    if (!fair) return `${change}.${like ? ` ${like.said}.` : ''}`;
    if (fair.tokens.change === c.change) return `${change}, also with ${fair.said} left out.`;
    return `Not clearly ${c.change === 'less' ? 'better' : 'worse'}. ${head}, against ${tokens(c.before)} before, but without ${fair.said} ${fair.tokens.change === 'few' ? 'too few are left to compare' : 'there is no clear change'}.`;
  }

  function weekHeadline(w, f) {
    const when = w.going ? 'this week so far' : `in the week of ${date(w.key)}`, n = w.tasks.length;
    const which = onlyKind(f) ? onlyKind(f) + ' task' : f.on ? 'matching task' : 'task';
    if (!w.sessions && !n) return f.on && w.ran ? 'Nothing matches. Loosen a filter to see the week again.' : `No session ran ${when}.`;
    const first = !n ? `No ${which} finished ${when}.`
      : `${some(n, which)} finished ${when}${w.typical == null ? '' : n === 1 ? `, with ${tokens(w.typical)} tokens` : `, a typical one with ${tokens(w.typical)} tokens`}.`;
    return [first, w.failed.n ? `${some(w.failed.n, 'session')} failed.` : '', w.back.n ? `${some(w.back.n, 'review')} sent work back.` : ''].filter(Boolean).join(' ');
  }

  /* `week`: any day of the one to show, null for all of them */
  function view(data, chosen, week) {
    const f = filterOf(chosen), today = monday(dayOf(data.now));
    // the autopilot's own, and what was started beside it for a task: that counts with its task and nowhere else
    const every = data.sessions.map(s => ({ ...s, title: (data.titles || {})[s.story] })).filter(s => s.kind === 'phase' || s.kind === 'manual' && (s.story || s.shared)).map(s => ({ ...s, work: s.kind === 'phase' ? s.work || 'unknown' : 'outside', model: s.model || 'unknown', week: weekOf(s) }))
      .sort((a, b) => a.start < b.start ? -1 : a.start > b.start ? 1 : a.id < b.id ? -1 : 1);
    const all = every.filter(s => s.kind === 'phase'), seen = all.filter(s => fits(s, f)), { tasks, upkeep } = tasksOf(every, f);
    const over = (from, to) => figures(tasks.filter(t => t.week >= from && t.week <= to), seen.filter(s => s.week >= from && s.week <= to));
    const first = all.length ? all[0].week : today, open = week ? monday(week) : null;

    const keys = [];
    for (let k = first; k <= today; k = plus(k, 7)) keys.push(k);
    const older = Math.max(0, keys.length - SHOWN), shown = keys.slice(-SHOWN);
    const weekly = key => ({ key, going: key === today, upkeep: upkeep.filter(w => w === key).length, ran: all.some(s => s.week === key), ...over(key, key) });
    const weeks = shown.map(weekly);

    // this week and the one before it, against the two before those
    const half = plus(today, -7), start = plus(today, -21), now = over(half, today), before = over(start, plus(today, -14));
    // with one kind chosen the others stay beside it, to go from one to the next
    const mine = (onlyKind(f) ? tasksOf(every, { ...f, q: '' }).tasks : tasks).filter(t => t.week >= shown[0]), names = [...new Set(mine.map(t => t.kind).filter(Boolean))];
    const kinds = names.map(key => {
      const own = mine.filter(t => t.kind === key && t.tokens != null), sizes = list => list.map(t => t.tokens);
      const a = sizes(own.filter(t => t.week >= start && t.week < half)), b = sizes(own.filter(t => t.week >= half));
      return { key, n: own.length, weeks: shown.map(w => middle(sizes(own.filter(t => t.week === w)))), each: shown.map(w => own.filter(t => t.week === w).length),
        counts: [a.length, b.length], ...ranked(a, b) };
    }).filter(k => k.n >= LEAST).sort((a, b) => b.n - a.n);
    const fair = onlyKind(f) ? null : fairly(before, now, kinds), drawn = all.filter(s => s.week >= shown[0]);

    const facet = (group, order) => [...new Set([...order.filter(k => all.some(s => s[group] === k)), ...f[group]])].map(key => ({ key, on: f[group].includes(key),
      ...(key === 'unknown' ? { name: 'Not recorded' } : {}), count: all.filter(s => s[group] === key && fits(s, f, group)).length }));
    const ran = [...new Set(all.map(s => s.week))];
    const v = {
      titles: data.titles || {}, weeks, older, total: seen.length, kinds, fair, missing: { n: drawn.filter(s => !s.story || s.tokens == null).length, of: drawn.length }, otherKinds: mine.length - sum(kinds, k => k.n), now, before,
      spans: [`${span(start, plus(half, -1))}`, `${date(half)} to today`],
      compare: compare(before, now, all.some(s => s.week < half)),
      facets: { work: facet('work', WORK), model: facet('model', MODEL) }, filtered: f.on, narrowed: false, sessions: seen,
      earlier: ran.filter(w => !open || w < open).pop() || null, later: open ? ran.find(w => w > open) || null : null,
    };
    v.doubt = !fair && !onlyKind(f) && ['less', 'more'].includes(v.compare[0].change) && (k => !!k && k.change !== v.compare[0].change)(alike(v, v.compare[0].change).kind);
    if (open) {
      const w = weekly(open), of = key => seen.filter(s => s.week === open && s.result === key).reverse();
      v.week = { ...w, tasks: [...w.tasks].sort((a, b) => (b.tokens || 0) - (a.tokens || 0)), lists: { back: of('back'), failed: of('failed'), handed: of('handed') } };
      v.sessions = seen.filter(s => s.week === open);
    }
    v.headline = open ? weekHeadline(v.week, f) : headline(v, f, all.length, half);
    const t = data.collected_at && new Date(Date.parse(data.collected_at) + 330 * 60000);
    const count = open ? `${plain(v.sessions.length, 'session')} of the autopilot.` : `${plain(tasks.length, 'finished task')} and ${plain(seen.length, 'session')} of the autopilot since ${date(dayOf((all[0] || data.now).start || data.now))}.`;
    v.subLine = ((v.sessions.length ? count : '') + (t ? ` Log read ${t.toUTCString().slice(0, 3)} ${t.toISOString().slice(11, 16)}.` : '')).trim();
    v.behind = data.collected_at && Date.parse(data.now) - Date.parse(data.collected_at) > 3600000 ? data.collected_at : null;
    return v;
  }

  /* "8 to 21 March", "30 November to 13 December" */
  function span(from, to) {
    const a = date(from), b = date(to);
    return `${a.split(' ')[1] === b.split(' ')[1] ? a.split(' ')[0] : a} to ${b}`;
  }

  const api = { view, rank, fisher, howFar, LEAST };
  if (node) module.exports = api;
  else root.TrendLogic = api;
})(this);
