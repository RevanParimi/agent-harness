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
    tokens: { by: 'their tokens', of: 'tokens', more: 'more tokens', fewer: 'fewer' },
    hours: { by: 'their working time', of: 'working time', more: 'more working time', fewer: 'less' },
  };

  const some = (n, word) => `${n} ${n === 1 ? word : /story$/.test(word) ? word.slice(0, -1) + 'ies' : word + 's'}`;
  const and = list => list.length < 2 ? list.join('') : list.slice(0, -1).join(', ') + ' and ' + list[list.length - 1];
  const sized = n => `${n} point${n === 1 ? '' : 's'}`;
  const duration = h => h < 1 ? Math.max(1, Math.round(h * 60)) + ' min' : (h < 9.95 ? h.toFixed(1) : Math.round(h)) + ' h';
  const amount = (what, v) => what === 'hours' ? duration(v) : tokens(v);
  const far = ratio => ratio < 1 ? percent(ratio) : (ratio < 9.95 ? ratio.toFixed(1) : Math.round(ratio)) + ' times';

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
    for (const a of list) for (const b of list) if (size(a) < size(b)) { n++; wins += value(b) > value(a) ? 1 : value(b) === value(a) ? .5 : 0; }
    return { n, share: n ? wins / n : null };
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

  function headline(v, f, what) {
    const w = WHAT[what];
    if (!v.all.length) return 'No finished story has points yet.';
    if (!v.sessions.length) return 'Nothing matches. Loosen a filter to see the stories again.';
    if (f.points.length === 1) {
      const r = v.rows.find(r => r.on && !r.few);
      return r ? `A typical ${r.points}-point story took ${amount(what, r.typical)}${what === 'tokens' ? ' tokens' : ' of work'}. The middle half took ${amount(what, r.low)} to ${amount(what, r.high)}.`
        : `${some(v.sessions.length, 'story')} of ${sized(f.points[0])} ${v.sessions.length === 1 ? 'is' : 'are'} too few to say what is typical.`;
    }
    const rows = v.rows.filter(r => !r.few && (!f.points.length || r.on)), next = rows.slice(1).map((r, i) => apart(rows[i], r));
    if (rows.length < 2) return rows.length ? `Only ${sized(rows[0].points)} has enough stories, so there is no other size to compare.` : 'Too few stories of any one size to say what a point means.';
    const less = next.find(p => p.says === 'less');
    if (less) return `More points do not mean more ${w.of}: stories of ${sized(less.b)} took ${w.fewer} than those of ${less.a}.`;
    if (next.every(p => p.says === 'more')) return `Our points mean something: each size took clearly ${w.more} than the one below it.`;
    // sizes in a row of which none can be told from the next
    const runs = [[rows[0]]];
    next.forEach((p, i) => p.says === 'same' ? runs[runs.length - 1].push(rows[i + 1]) : runs.push([rows[i + 1]]));
    const last = runs[runs.length - 1], names = list => and(list.map(r => r.points)) + ' points', rises = run => run.length > 2 && apart(run[0], run[run.length - 1]).says !== 'same';
    if (runs.length === 1) {
      return rises(last) ? `Our points tell only far sizes apart by ${w.by}: ${last[0].points} from ${last[last.length - 1].points} points, but no size from the next.`
        : `Our points say nothing about ${w.of}: stories of ${names(last)} cannot be told apart.`;
    }
    if (last.length > 1 && runs.slice(0, -1).every(run => run.length === 1) && !rises(last)) {
      return `Above ${sized(runs[runs.length - 2][0].points)} our points say little: stories of ${names(last)} cannot be told apart by ${w.by}.`;
    }
    return `Our points tell only some sizes apart by ${w.by}: not ${next.filter(p => p.says === 'same').map(p => `${p.a} from ${p.b} points`).join(', nor ')}.`;
  }

  const HEAD = { unsure: 'Knowing the points is no proven help.', worse: 'Knowing the points made the estimates worse.', better: 'Knowing the points brings the estimate closer.' };

  /* our points and the written rule's, on the stories that have both */
  function ruleOf(all) {
    const list = all.filter(s => s.rated), size = s => Math.max(...s.rated.map(r => r.size)), steps = s => Math.abs(SIZES.indexOf(s.rated[0].size) - SIZES.indexOf(s.rated[1].size));
    if (!list.length) return null;
    return { n: list.length, same: list.filter(s => !steps(s)).length, step: list.filter(s => steps(s) === 1).length,
      ours: overall(list, s => s.points, s => s.tokens).share, theirs: overall(list, size, s => s.tokens).share };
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
    if (pairs.length > 1) pairs.push(apart(rows[0], rows[rows.length - 1], true));

    const whole = overall(base, s => s.points, s => s.value), weighed = overall(base, s => s.points, s => s.units);
    const over = seen.filter(s => s.ratio > OVER).sort((a, b) => b.ratio - a.ratio), under = seen.filter(s => s.ratio != null && s.ratio < UNDER).sort((a, b) => a.ratio - b.ratio);
    const causes = Object.keys(JOB).map(job => ({ job, n: over.filter(s => s.cause.job === job).length })).filter(x => x.n)
      .sort((a, b) => b.n - a.n || over.findIndex(s => s.cause.job === a.job) - over.findIndex(s => s.cause.job === b.job));
    const told = data.foretell[what];

    const v = { what, all, sessions: seen, facets, filtered: f.on, narrowed: false, find: 'Task or word', to: '#pt-broke', show: seen.length ? `Show ${some(seen.length, 'story')}` : 'No story matches',
      rows, top, few: large.length ? groups.filter(g => g.list.length < LEAST).map(g => ({ points: g.points, n: g.list.length })) : [], untimed: data.stories.length - timed.length,
      pairs, overall: whole.share, compared: whole.n, weighed: weighed.share, over, under, causes, left: data.left, rule: ruleOf(data.stories), foretell: told && { ...told, head: HEAD[told.says] } };
    v.headline = headline(v, f, what);
    const read = data.collected_at, clock = new Date(read).toLocaleTimeString('en-GB', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit' });
    v.subLine = [seen.length && f.points.length !== 1 && whole.n ? `Of two stories of different size, the larger took ${WHAT[what].more} in ${Math.round(whole.share * 100)} of 100 pairs. By chance it would be 50.` : '',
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
