/* The Story points page's sums: the stories of points.py in, what the page says out. No DOM here, so the tests run it in node.
   The rules are in ../RULES.md; change both together. */
(function (root) {
  'use strict';
  const node = typeof module !== 'undefined' && module.exports;
  const S = node ? require('./sessionlogic.js') : root.SessionLogic, C = node ? require('./costlogic.js') : root.CostLogic, T = node ? require('./trendlogic.js') : root.TrendLogic;
  const { tokens, date, dayOf } = S, { percent } = C;
  const LEAST = 5;                         // stories of a size, or nothing is said of it
  const SURE = 1.96;                       // a difference this large comes by chance once in twenty times (Trends has the same)
  const OVER = 2, UNDER = .5;              // of its size's typical story: beyond these it broke the pattern
  const WITHIN = .95, FAR = 1.3, AIR = 1.06;     // the scale holds this share of the stories, and those not far past it
  const GROUPS = ['points', 'model', 'lane', 'when'];
  const DAY = 86400000, WHEN = { d7: 7 * DAY, d30: 30 * DAY };
  const MODEL = ['opus', 'sonnet', 'haiku', 'unknown'], LANE = ['decision', 'light', 'unknown'];
  const SIZES = [1, 2, 3, 5, 8];           // the written rule's
  const JOB = { plan: 'Planning', build: 'Building', check: 'Checking', fix: 'Fixing', review: 'Reviewing', start: 'Starting its sessions' };
  const WHAT = {
    tokens: { by: 'By tokens', their: 'their tokens', more: 'more tokens', fewer: 'fewer' },
    hours: { by: 'By working time', their: 'their working time', more: 'more working time', fewer: 'less' },
  };
  const COUNT = ['', 'one', 'two', 'three', 'four', 'five', 'six'];
  const PROVEN = 1.645;                    // as 95 of 100 draws would have it on one side

  const some = (n, word) => `${n.toLocaleString('en-US')} ${n === 1 ? word : /story$/.test(word) ? word.slice(0, -1) + 'ies' : word + 's'}`;
  const and = list => list.length < 2 ? list.join('') : list.slice(0, -1).join(', ') + ' and ' + list[list.length - 1];
  const sized = n => `${n} point${n === 1 ? '' : 's'}`;
  const duration = h => h < 1 ? Math.max(1, Math.round(h * 60)) + ' min' : (h < 9.95 ? h.toFixed(1) : Math.round(h)) + ' h';
  const amount = (what, v) => what === 'hours' ? duration(v) : tokens(v);
  const far = ratio => ratio < 1 ? percent(ratio) : (ratio < 9.95 ? ratio.toFixed(1) : Math.round(ratio)) + ' times';

  const against = ratio => far(ratio) + (ratio < 1 ? ' of' : '');

  /* the value at a share of a sorted list, between two of them where it falls between */
  function at(list, share) {
    const i = share * (list.length - 1), low = Math.floor(i);
    return list[low] + (i - low) * ((list[low + 1] ?? list[low]) - list[low]);
  }
  const sorted = list => [...list].sort((a, b) => a - b);
  const middle = list => at(sorted(list), .5);

  /* of every two stories of different size: how often the larger size took more; a tie counts half */
  function overall(list, size, value) {
    let n = 0, wins = 0;
    const its = list.map(() => [0, 0]);          // each story's own pairs, and those won
    list.forEach((a, i) => list.forEach((b, j) => {
      if (size(a) >= size(b)) return;
      const won = value(b) > value(a) ? 1 : value(b) === value(a) ? .5 : 0;
      n++; wins += won;
      for (const k of [i, j]) { its[k][0]++; its[k][1] += won; }
    }));
    return { n, share: n ? wins / n : null, without: its.map(([m, w]) => n > m ? (wins - w) / (n - m) : null) };
  }

  function apart(a, b, ends) {
    const x = a.values, y = b.values, z = T.rank(y, x);
    const wins = y.reduce((s, v) => s + x.reduce((t, u) => t + (v > u ? 1 : v === u ? .5 : 0), 0), 0) / (x.length * y.length);
    return { a: a.points, b: b.points, ends, share: wins, says: Math.abs(z) < SURE ? 'same' : z > 0 ? 'more' : 'less' };
  }

  /* what is typical of each size, for all of it and for each job: of all stories, whatever the filter */
  function usual(all, what) {
    const by = new Map();
    for (const s of all) if (s[what] != null) by.set(s.points, [...(by.get(s.points) || []), s]);
    const out = new Map();
    for (const [points, list] of by) {
      out.set(points, list.length < LEAST ? { n: list.length, typical: null, jobs: {} } : { n: list.length, typical: middle(list.map(s => s[what])),
        jobs: Object.fromEntries(Object.keys(JOB).map(j => [j, middle(list.map(s => (s.jobs[j] || {})[what] || 0))])) });
    }
    return out;
  }

  /* the job that lies farthest from the usual one, in the direction the story does */
  function causeOf(s, size, what, over) {
    const list = Object.keys(JOB).map(job => ({ job, value: (s.jobs[job] || {})[what] || 0, usual: size.jobs[job] })), way = over ? 1 : -1;
    return list.reduce((a, b) => (b.value - b.usual) * way > (a.value - a.usual) * way ? b : a);
  }
  function why(s, what) {
    const { job, value, usual: often } = s.cause, name = JOB[job], a = v => amount(what, v);
    if (s.ratio > 1) return often ? `${name} took ${a(value)}, usually ${a(often)}.` : `${name} took ${a(value)}. Most of its size needed none.`;
    return value ? `${name} took only ${a(value)}, usually ${a(often)}.` : `No ${name.toLowerCase()}, which usually takes ${a(often)}.`;
  }

  /* sizes in a row of which none can be told from the next */
  function runsOf(rows) {
    const runs = rows.length ? [[rows[0]]] : [];
    rows.slice(1).forEach((r, i) => apart(rows[i], r).says === 'same' ? runs[runs.length - 1].push(r) : runs.push([r]));
    return runs;
  }
  const took = (what, v) => amount(what, v) + (what === 'tokens' ? ' tokens' : ' of work');

  function headline(v, f, what) {
    const chose = f.on, sizes = f.points.length > 0, lead = f.other ? 'Among these stories, ' : '', w = { ...WHAT[what], by: lead ? lead + WHAT[what].by.toLowerCase() : WHAT[what].by };     // under a filter it never speaks of our points as a whole
    if (!v.all.length) return 'No finished story has points yet.';
    if (!v.sessions.length) return 'Nothing matches. Loosen a filter to see the stories again.';
    if (f.on && v.sessions.length === 1) {
      const s = v.sessions[0], start = `${s.id} took ${took(what, s.value)}`;
      return s.ratio == null ? `${start}. Too few stories have ${sized(s.points)} to say what is typical.` : `${start}, ${against(s.ratio)} what is typical of ${sized(s.points)}.`;
    }
    if (f.points.length === 1) {
      const r = v.rows.find(r => r.on && !r.few);
      return r ? `${lead ? lead + 'a' : 'A'} typical ${r.points}-point story took ${took(what, r.typical)}. The middle half took ${amount(what, r.low)} to ${amount(what, r.high)}.`
        : `${some(v.sessions.length, 'story')} of ${sized(f.points[0])} are too few to say what is typical.`;
    }
    const rows = v.spoken, next = rows.slice(1).map((r, i) => apart(rows[i], r));
    if (rows.length < 2) return rows.length ? `Only ${sized(rows[0].points)} has enough stories, so there is no other size to compare.` : 'Too few stories of any one size to say what a point means.';
    if (f.points.length && rows.length === 2) {
      const [{ a, b, says, share }] = next, of = `${Math.round(share * 100)} of 100 pairs`;
      return says === 'same' ? `${lead}${a}- and ${b}-point stories cannot be told apart by ${w.their}: ${of}.`
        : `${lead}${b}-point stories clearly took ${says === 'more' ? w.more : `${w.fewer} ${w.more.slice(5)}`} than ${a}-point ones: ${says === 'more' ? 'in' : 'they took more in only'} ${of}.`;
    }
    const less = next.find(p => p.says === 'less');
    if (less) return `${w.by}, more points do not mean more: stories of ${sized(less.b)} took ${w.fewer} than those of ${less.a}.`;
    if (next.every(p => p.says === 'more')) return `${w.by}, ${sizes ? 'each of these sizes' : chose ? 'each size' : 'our points mean something: each size'} took clearly more than the one below it.`;
    const runs = runsOf(rows), last = runs[runs.length - 1], names = list => and(list.map(r => r.points)), rises = run => run.length > 2 && apart(run[0], run[run.length - 1]).says !== 'same';
    const alike = `${names(last)}${chose && runs.length === 1 ? ' points' : ''} cannot be told from each other`;
    if (runs.length === 1) {
      return rises(last) ? `${w.by}, ${sizes ? 'of these sizes only the far ones stand apart' : chose ? 'only far sizes stand apart' : 'our points set only far sizes apart'}: ${last[0].points} from ${last[last.length - 1].points} points, but no size from the next.`
        : chose ? `${w.by}, ${alike}.` : `${w.by}, our points set no size apart: ${alike}.`;
    }
    if (last.length > 1 && runs.slice(0, -1).every(run => run.length === 1) && !rises(last)) {
      if (runs.length > 2) return `${w.by}, ${and([...runs.slice(0, -1).map(([r]) => r.points), last[0].points])} points differ, but ${alike}.`;
      const alone = `${runs[0][0].points}-point stories`;
      return `${w.by}, ${sizes ? `of these sizes only ${alone} stand apart` : chose ? `only ${alone} stand apart` : `our points only set ${alone} apart`}: ${alike}.`;
    }
    return `${w.by}, ${sizes ? 'only some of these sizes stand apart' : chose ? 'only some sizes stand apart' : 'our points set only some sizes apart'}: not ${next.filter(p => p.says === 'same').map(p => `${p.a} from ${p.b} points`).join(', nor ')}.`;
  }

  const HEAD = { unsure: 'Knowing the points is no proven help.', worse: 'Knowing the points made the estimates worse.', better: 'Knowing the points brings the estimate closer.' };

  /* our points and the written rule's, on the stories that have both. Whether the gap between them is more than chance: each story is left out in
     turn (the jackknife), which tells how far the gap would move with other stories */
  function ruleOf(all, what) {
    const list = all.filter(s => s.rated && s[what] != null), rule = s => Math.max(...s.rated.map(r => r.size)), own = s => s.points, value = s => s[what];
    const steps = s => Math.abs(SIZES.indexOf(s.rated[0].size) - SIZES.indexOf(s.rated[1].size)), n = list.length;
    if (!n) return null;
    const a = overall(list, own, value), b = overall(list, rule, value), ours = a.share, theirs = b.share;
    const without = list.map((_, i) => a.without[i] == null || b.without[i] == null ? null : b.without[i] - a.without[i]);
    let says = 'same';
    if (n >= LEAST && !without.includes(null)) {
      const mean = without.reduce((a, b) => a + b, 0) / n, spread = Math.sqrt((n - 1) / n * without.reduce((a, b) => a + (b - mean) ** 2, 0)), gap = theirs - ours;
      if (Math.abs(gap) >= PROVEN * spread && gap) says = gap > 0 ? 'better' : 'worse';
    }
    const head = says === 'better' ? 'Yes: it does better than our points.' : says === 'worse' ? 'No: it does worse than our points.'
      : theirs > ours ? 'Not proven: it did a little better, which may be chance.' : 'Not proven: it did no better than our points.';
    return { n, same: list.filter(s => !steps(s)).length, step: list.filter(s => steps(s) === 1).length, ours, theirs, says, head };
  }
  const NAME = { opus: 'Opus', sonnet: 'Sonnet', haiku: 'Haiku' };
  function ruled(s) {
    if (!s.rated) return null;
    const [a, b] = s.rated, who = r => NAME[r.by] || r.by, size = Math.max(a.size, b.size);
    return `By the written rule it is ${sized(size)}: ` + (a.size === b.size ? `${who(a)} and ${who(b)} agree.` : `${who(a)} says ${a.size}, ${who(b)} ${b.size}.`);
  }

  function view(data, chosen, what = 'tokens') {
    const c = chosen || {}, now = Date.parse(data.now), f = { story: c.story || null, words: (c.q || '').trim().toLowerCase().split(/\s+/).filter(Boolean) };
    for (const g of GROUPS) f[g] = c[g] || [];
    f.when = f.when.filter(k => WHEN[k]);          // a time of another page's holds nothing back here
    f.on = !!(f.story || f.words.length || GROUPS.some(g => f[g].length));
    f.other = !!(f.story || f.words.length || GROUPS.some(g => g !== 'points' && f[g].length));     // more than sizes chosen
    const sizes = usual(data.stories, what), timed = data.stories.filter(s => s[what] != null);
    const all = timed.map(s => {
      const size = sizes.get(s.points), ratio = size.typical ? s[what] / size.typical : null, off = ratio != null && (ratio > OVER || ratio < UNDER);
      return { ...s, value: s[what], typical: size.typical, ratio, cause: off ? causeOf(s, size, what, ratio > 1) : null };
    });
    const is = (s, g, key) => g === 'when' ? now - Date.parse(s.at) <= WHEN[key] : String(s[g]) === key;
    const fits = (s, skip) => GROUPS.every(g => g === skip || !f[g].length || f[g].some(k => is(s, g, k))) && (!f.story || s.id === f.story)
      && f.words.every(w => `${s.id} ${s.title || ''}`.toLowerCase().includes(w));
    const base = all.filter(s => fits(s, 'points')), seen = all.filter(s => fits(s));

    const facets = {}, FIXED = { model: MODEL, lane: LANE, when: Object.keys(WHEN) };
    for (const g of GROUPS) {
      const there = new Set([...all.map(s => String(s[g])), ...f[g]]);
      const keys = g === 'when' ? FIXED.when : g === 'points' ? [...there].sort((a, b) => a - b) : FIXED[g].filter(k => there.has(k));
      facets[g] = keys.map(key => ({ key, on: f[g].includes(key), count: all.filter(s => is(s, g, key) && fits(s, g)).length, ...(g === 'points' ? { name: sized(+key) } : {}) }));
    }

    // the sizes, each with its stories; those with too few are only named, unless all are so
    const groups = [...new Set(base.map(s => s.points))].sort((a, b) => a - b).map(points => ({ points, list: base.filter(s => s.points === points).sort((a, b) => a.value - b.value) }));
    const large = groups.filter(g => g.list.length >= LEAST), drawn = large.length ? large : groups;
    const rows = drawn.map(({ points, list }) => {
      const values = list.map(s => s.value), few = values.length < LEAST;
      return { points, n: values.length, few, values, on: f.points.includes(String(points)), typical: few ? null : at(values, .5), low: few ? null : at(values, .25), high: few ? null : at(values, .75) };
    });
    const every = sorted(rows.flatMap(r => r.values)), most = every[every.length - 1] || 1;
    const held = Math.max(every[Math.floor(WITHIN * (every.length - 1))] || 1, ...rows.map(r => r.high || 0)), top = (large.length ? Math.max(held, ...every.filter(x => x <= held * FAR)) : most) * AIR;
    rows.forEach((r, i) => {
      const dots = drawn[i].list.map(s => ({ id: s.id, title: s.title, value: s.value })), first = rows[0];
      r.dots = dots.filter(d => d.value <= top);
      r.beyond = dots.filter(d => d.value > top);
      r.promise = first.few ? null : first.typical / first.points * r.points;
      r.times = first.few || r.few ? null : r.typical / first.typical;
    });
    const pairs = rows.some(r => r.few) ? [] : rows.slice(1).map((r, i) => apart(rows[i], r, false));
    // and what the headline leans on: the ends of sizes that run into each other, two chosen ones, the smallest and the largest
    const spoken = rows.filter(r => !r.few && (!f.points.length || r.on)), add = (a, b) => { if (a !== b && !pairs.some(p => p.a === a.points && p.b === b.points)) pairs.push(apart(a, b, true)); };
    if (pairs.length) {
      for (const run of runsOf(rows)) add(run[0], run[run.length - 1]);
      if (f.points.length && spoken.length === 2) add(...spoken);
      add(rows[0], rows[rows.length - 1]);
    }
    const dear = new Map(rows.map((r, i) => [r.points, { points: r.points, values: drawn[i].list.map(s => s.units) }]));
    const dearer = what === 'tokens' ? pairs.filter(p => p.says === 'same' && apart(dear.get(p.a), dear.get(p.b)).says === 'more').map(({ a, b }) => ({ a, b })) : [];

    const whole = overall(base, s => s.points, s => s.value), weighed = overall(base, s => s.points, s => s.units);
    const over = seen.filter(s => s.ratio > OVER).sort((a, b) => b.ratio - a.ratio), under = seen.filter(s => s.ratio != null && s.ratio < UNDER).sort((a, b) => a.ratio - b.ratio);
    const causes = Object.keys(JOB).map(job => ({ job, n: over.filter(s => s.cause.job === job).length })).filter(x => x.n)
      .sort((a, b) => b.n - a.n || over.findIndex(s => s.cause.job === a.job) - over.findIndex(s => s.cause.job === b.job));
    const told = data.foretell[what], judged = seen.filter(s => s.ratio != null).length, broke = over.length + under.length, one = broke && Math.round(judged / broke);
    const brokeLine = judged < LEAST ? '' : `${broke || 'None'} of ${some(judged, 'story')}${one > 1 && judged >= 10 ? `, about one in ${COUNT[one] || one},` : ''} took more than twice or less than half of what is typical of their size.`;

    const v = { what, all, sessions: seen, facets, filtered: f.on, narrowed: false, find: 'Task or word', to: '#pt-broke', show: seen.length ? `Show ${some(seen.length, 'story')}` : 'No story matches',
      rows, top, few: large.length ? groups.filter(g => g.list.length < LEAST).map(g => ({ points: g.points, n: g.list.length })) : [], untimed: data.stories.length - timed.length,
      pairs, spoken, dearer, judged, broke, brokeLine, overall: whole.share, compared: whole.n, weighed: weighed.share, over, under, causes, left: data.left, rule: ruleOf(data.stories, what), foretell: told && { ...told, head: HEAD[told.says] } };
    v.headline = headline(v, f, what);
    const read = data.collected_at, clock = new Date(read).toLocaleTimeString('en-GB', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit' });
    const other = what === 'tokens' ? 'hours' : 'tokens', mine = overall(seen, s => s.points, s => s.value), its = overall(seen.filter(s => s[other] != null), s => s.points, s => s[other]);
    const share = o => Math.round(o.share * 100);
    v.subLine = [spoken.length > 1 ? `Of two stories of different size, the larger took ${WHAT[what].more} in ${share(mine)} of 100 pairs${its.n ? `, and ${WHAT[other].more} in ${share(its)}` : ''}. By chance it would be 50.` : '',
      `${some(seen.length, 'finished story')}${read ? `, from the log as of ${date(dayOf(read))}, ${clock}` : ''}.`].filter(Boolean).join(' ');
    return v;
  }

  /* one story against the others of its size: both measures, and the chosen one job by job */
  function one(data, id, what = 'tokens') {
    const s = data.stories.find(s => s.id === id);
    if (!s) return null;
    const size = usual(data.stories, what).get(s.points) || { jobs: {} };
    return { ...s, of: data.stories.filter(x => x.points === s.points).length,
      measures: ['tokens', 'hours'].map(m => { const u = usual(data.stories, m).get(s.points), typical = u ? u.typical : null; return { what: m, value: s[m], typical, ratio: typical && s[m] != null ? s[m] / typical : null }; }),
      jobs: Object.keys(JOB).map(job => ({ job, value: (s.jobs[job] || {})[what] || 0, usual: size.jobs[job] ?? null })).filter(j => j.value || j.usual) };
  }

  const api = { view, one, why, far, ruled, amount, duration, sized, some, and, JOB, LEAST };
  if (node) module.exports = api;
  else root.PointLogic = api;
})(this);
