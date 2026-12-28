/* The Cost page's sums: the JSON of cost.py in, what the page says out. No DOM here, so the tests run it in node.
   The rules are in ../RULES.md; change both together. */
(function (root) {
  'use strict';
  const S = typeof module !== 'undefined' && module.exports ? require('./sessionlogic.js') : root.SessionLogic;
  const { tokens, date, dayOf, quoted, wordsIn } = S;
  const DAY = 86400000;
  const GROUPS = ['work', 'result', 'model', 'kind', 'account', 'when'];
  const DAYS = { d7: 7, d30: 30 };         // whole days of the owner's clock, today the last of them; d1 is 24 hours
  const WEEKS_FROM = 62;                   // more days than this are drawn by the week
  const SMALL = .01;
  const KEYS = { result: ['done', 'you', 'failed', 'back', 'handed', 'running', 'none'], work: ['build', 'review', 'care', 'outside', 'unknown'],
    model: ['opus', 'sonnet', 'haiku'], kind: ['phase', 'manual', 'bench', 'subagent'], account: [], when: ['d1', 'd7', 'd30'] };
  const NAME = { opus: 'Opus', sonnet: 'Sonnet', haiku: 'Haiku', build: 'Build', review: 'Review', care: 'Upkeep', outside: 'Beside the autopilot', unknown: S.NO_TASK };
  const WENT = { 'phase/build': 'building', 'phase/review': 'reviews', 'phase/care': 'upkeep', 'phase/unknown': 'phases with no task recorded',
    manual: 'chats', bench: 'bench trials', subagent: 'helpers whose session is gone' };
  const MADE = {
    start: 'Loaded at the start: instructions, tools', kept: 'Kept after a session was shortened', read: 'Files they read', command: 'Output of commands', search: 'Searches',
    web: 'Web pages', helper: 'Answers of helpers', edit: 'Answers to edits', guide: 'Guides and tools they loaded', browser: 'The browser',
    service: 'Connected services', other: 'Other tools', own: 'Their own writing: thinking, commands, files', message: 'Messages to them',
  };

  const dollars = v => v >= 99.995 ? '$' + Math.round(v).toLocaleString('en-US') : v > 0 && v < .005 ? 'under $0.01' : '$' + v.toFixed(2);
  /* never rounded to nothing, nor to all */
  const percent = v => v <= 0 ? '0%' : v < SMALL ? 'under 1%' : v >= 1 ? '100%' : v > 1 - SMALL ? 'over 99%' : Math.round(v * 100) + '%';
  const some = (n, word) => `${n.toLocaleString('en-US')} ${word}${n === 1 ? '' : 's'}`;
  const sum = (list, of) => list.reduce((a, x) => a + of(x), 0);

  const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
  const utc = day => Date.parse(day + 'T00:00:00Z');
  const plus = (day, n) => new Date(utc(day) + n * DAY).toISOString().slice(0, 10);
  const weekday = day => WEEKDAYS[new Date(utc(day)).getUTCDay()];
  const monday = day => plus(day, -(new Date(utc(day)).getUTCDay() + 6) % 7);
  /* the hour of the owner's clock, as cost.py writes it */
  const hourOf = text => new Date(Date.parse(text) + 330 * 60000).toISOString().slice(0, 13);
  const hourPlus = (hour, n) => new Date(Date.parse(hour + ':00:00Z') + n * 3600000).toISOString().slice(0, 13);

  /* the first hour of a chosen time; '' is the beginning of the log */
  const since = (when, now) => when === 'd1' ? hourPlus(hourOf(now), -23) : DAYS[when] ? plus(dayOf(now), 1 - DAYS[when]) : '';
  const inTime = (hour, t) => t.day ? hour.slice(0, 10) === t.day : hour >= t.from;

  function filterOf(chosen, day) {
    const c = chosen || {}, f = { story: c.story || null, q: (c.q || '').trim().toLowerCase() };
    for (const g of GROUPS) f[g] = c[g] || [];
    if (day) f.when = [];                  // on one day "the last 7 days" says nothing: not offered, not applied
    // the time is not a filter of what is counted, but how far back: the headline tells the two apart
    f.picks = !!(f.story || f.q || GROUPS.some(g => g !== 'when' && f[g].length));
    f.on = f.picks || !!f.when.length;
    return f;
  }

  const ofSession = ['work', 'result', 'kind', 'account'];
  function fits(s, f, skip, titles) {
    for (const g of ofSession) if (!skip.includes(g) && f[g].length && !f[g].includes(s[g])) return false;
    if (f.story && s.story !== f.story) return false;
    return !f.q || wordsIn(s, titles).includes(f.q);
  }

  /* the rows as things with names; done once for a reading */
  /* the first answer of a visit has the rows as columns (cost.py) */
  function upright(data) {
    const { turned, ...rest } = data;
    return turned ? { ...rest, rows: turned[0].map((_, i) => turned.map(column => column[i])) } : data;
  }

  /* how many sessions these are: in a first answer one may stand for several that are alike (cost.py, `folded`) */
  const many = sessions => sessions.reduce((a, s) => a + (s.n || 1), 0);

  const read = new WeakMap();
  function rowsOf(data) {
    if (read.has(data)) return read.get(data);
    const sessions = data.sessions.map(s => ({ ...s, work: s.work || 'unknown', result: s.result || 'none', account: s.account || 'unknown' }));
    const rows = data.rows.map(r => {
      const [session, hour, model, helper, input, w5, w1, again, output] = r, m = data.models[model], price = m.price;
      const usd = price && { again: again * price[3] / 1e6, fresh: (input * price[0] + w5 * price[1] + w1 * price[2]) / 1e6, output: output * price[4] / 1e6 };
      const fresh = input + w5 + w1;
      return { s: sessions[session], hour: data.hours[hour], model: m.family || 'unknown', version: m.version, helper: !!helper,
        again, fresh, output, tokens: again + fresh + output, usd, cost: usd ? usd.again + usd.fresh + usd.output : 0, made: r.slice(9) };
    });
    const got = { sessions, rows };
    read.set(data, got);
    return got;
  }

  const by = (rows, key) => {
    const out = new Map();
    for (const r of rows) { const k = key(r); if (!out.has(k)) out.set(k, []); out.get(k).push(r); }
    return out;
  };
  const inOrder = (keys, order) => [...order.filter(k => keys.includes(k)), ...keys.filter(k => !order.includes(k)).sort()];
  /* dollars of rows; null when none of them has a price */
  const costOf = rows => rows.some(r => r.usd) ? sum(rows, r => r.cost) : null;

  function period(f, day) {
    const w = f.when[0];
    return day ? ` on ${date(day)}` : w === 'd1' ? ' in the last 24 hours' : w ? ` in the last ${DAYS[w]} days` : '';
  }

  function headline(v, f, all) {
    const when = period(f, v.day);
    if (!all.any) return 'The log holds no call to a model yet.';
    if (!all.total) return `No token was used${when}.`;
    if (!v.total) return 'Nothing matches. Loosen a filter to see the tokens again.';
    const task = f.story && !f.q && !GROUPS.some(g => g !== 'when' && f[g].length);      // a task alone is named
    if (f.picks) return `${task ? `${quoted(v.titles, f.story)} used ${tokens(v.total)} tokens` : `${tokens(v.total)} tokens match`}${when}, ${percent(v.total / all.total)} of all${when ? ' in that time' : ''}.`;
    const top = v.purposes.filter(p => p.leaf).reduce((a, p) => p.tokens > a.tokens ? p : a), share = top.tokens / v.total;
    const part = percent(share), went = `went to ${WENT[top.key] || top.key}`;
    return `${tokens(v.total)} tokens${when || ` since ${date(all.first)}`}. ` + (part === '50%' ? `Half ${went}.` : share > .5 ? `${part} ${went}.` : `The largest part, ${part}, ${went}.`);
  }

  /* every bar of the time, also one with nothing; they stay in their place whatever the filter */
  function frame(f, day, first, now, most) {
    const today = dayOf(now), from = since(f.when[0], now);
    if (day || f.when[0] === 'd1') {
      const start = day ? day + 'T00' : from;
      return { unit: 'hour', keys: Array.from({ length: 24 }, (_, i) => hourPlus(start, i)), of: hour => hour };
    }
    const start = from > first ? from : first, days = Math.round((utc(today) - utc(start)) / DAY) + 1;
    if (days <= most) return { unit: 'day', keys: Array.from({ length: Math.max(1, days) }, (_, i) => plus(start, i)), of: hour => hour.slice(0, 10) };
    const keys = [];
    for (let k = monday(start); k <= today; k = plus(k, 7)) keys.push(k);
    return { unit: 'week', keys, of: hour => monday(hour.slice(0, 10)) };
  }

  /* `most`: more days than this are drawn by the week. `day`: only that day of the owner's clock, null for the whole log; `split`: the bars by model or by work */
  function view(data, chosen, day, split, most = WEEKS_FROM) {
    const f = filterOf(chosen, day), { sessions, rows } = rowsOf(data), titles = data.titles || {};
    const time = { day, from: since(f.when[0], data.now) };
    const timed = rows.filter(r => inTime(r.hour, time));
    // what a filter leaves; the groups in `skip` are left out of it, for a list that offers them
    const left = (skip, from = timed) => from.filter(r => (skip.includes('model') || !f.model.length || f.model.includes(r.model)) && fits(r.s, f, skip, titles));
    const seen = left([]), total = sum(seen, r => r.tokens);
    const days = [...new Set(data.hours.map(h => h.slice(0, 10)))].sort();

    const facets = {};
    for (const g of GROUPS) {
      if (g === 'when' && day) continue;
      const pool = g === 'when' ? left([], rows) : left([g]);
      const of = g === 'model' ? r => r.model : r => r.s[g];
      const there = [...new Set((g === 'when' ? [] : timed).map(of))];
      const counted = key => { const from = g === 'when' && since(key, data.now); return many([...new Set(pool.filter(r => g === 'when' ? r.hour >= from : of(r) === key).map(r => r.s))]); };      // the time is worked out once, not for every row
      facets[g] = (g === 'when' ? KEYS.when : inOrder([...new Set([...there, ...f[g]])], KEYS[g])).map(key => ({ key, on: f[g].includes(key), ...(g === 'work' && key === 'unknown' ? { name: S.NO_TASK } : {}),
        count: counted(key) }));
    }

    const usd = costOf(seen), context = sum(seen, r => r.again + r.fresh);
    const kinds = ['again', 'fresh', 'output'].map(key => {
      const n = sum(seen, r => r[key]), money = usd == null ? null : sum(seen, r => r.usd ? r.usd[key] : 0);
      return { key, tokens: n, share: total ? n / total : 0, usd: money, cost: usd ? money / usd : 0 };
    });

    const parts = data.groups.map((key, i) => ({ key, name: MADE[key] || key, tokens: sum(seen, r => r.made[i]) }))
      .filter(m => m.tokens).map(m => ({ ...m, share: m.tokens / context })).sort((a, b) => b.tokens - a.tokens);
    const small = parts.filter(m => m.share < SMALL);
    const made = small.length < 2 ? parts : [...parts.filter(m => m.share >= SMALL), { key: 'rest', name: `${small.length} smaller parts`, parts: small,
      tokens: sum(small, m => m.tokens), share: sum(small, m => m.tokens) / context }];

    // what for: who started it, and for the autopilot which work. Whatever of it is chosen, the others stay beside it
    const purposes = [], forAll = left(['kind', 'work']), whole = sum(forAll, r => r.tokens);
    const kindRows = by(forAll, r => r.s.kind);
    const line = (key, list, pick, leaf) => {
      const on = ['kind', 'work'].every(g => f[g].length === pick[g].length && pick[g].every(k => f[g].includes(k)));
      purposes.push({ key, leaf, pick, on, tokens: sum(list, r => r.tokens), share: sum(list, r => r.tokens) / whole, usd: costOf(list) });
    };
    for (const kind of inOrder([...kindRows.keys()], KEYS.kind)) {
      const list = kindRows.get(kind);
      line(kind, list, { kind: [kind], work: [] }, kind !== 'phase');
      if (kind !== 'phase') continue;
      const works = by(list, r => r.s.work);
      for (const work of inOrder([...works.keys()], KEYS.work)) line(`phase/${work}`, works.get(work), { kind: ['phase'], work: [work] }, true);
    }

    const list = (group, of, more) => {
      const pool = left([group]), all = sum(pool, r => r.tokens);
      return [...by(pool, of)].map(([key, mine]) => ({ key, on: f[group].includes(key), tokens: sum(mine, r => r.tokens),
        share: sum(mine, r => r.tokens) / all, usd: costOf(mine), ...more(mine) }));
    };

    const { unit, keys, of } = frame(f, day, days[0] || dayOf(data.now), data.now, most);
    const boxes = by(seen, r => of(r.hour)), sides = split === 'work' ? r => r.s.work : r => r.model;
    const bars = keys.map(key => {
      const mine = boxes.get(key) || [], sorts = by(mine, sides);
      return { key, tokens: sum(mine, r => r.tokens), usd: costOf(mine),
        parts: inOrder([...sorts.keys()], KEYS[split === 'work' ? 'work' : 'model']).map(k => ({ key: k, name: NAME[k] || k, tokens: sum(sorts.get(k), r => r.tokens) })) };
    });

    const own = by(seen, r => r.s), entry = ([s, mine]) => ({ ...s, tokens: sum(mine, r => r.tokens), usd: costOf(mine),
      // with its helpers', as the tokens are
      models: [...by(mine, r => r.model)].map(([key, some]) => ({ key, tokens: sum(some, r => r.tokens) })).sort((a, b) => b.tokens - a.tokens) });
    const busiest = [...own].map(entry).sort((a, b) => b.tokens - a.tokens);
    const tasks = [...by(busiest.filter(s => s.story), s => s.story)].map(([story, mine]) => ({ story, sessions: many(mine),
      works: inOrder([...new Set(mine.map(s => s.work))], KEYS.work).map(k => ({ key: k, tokens: sum(mine.filter(s => s.work === k), s => s.tokens) })),
      tokens: sum(mine, s => s.tokens),
      usd: mine.some(s => s.usd != null) ? sum(mine, s => s.usd || 0) : null })).sort((a, b) => b.tokens - a.tokens);
    const unknown = seen.filter(r => !r.usd), helpers = sum(seen.filter(r => r.helper), r => r.tokens);

    const shown = [...new Set(bars.flatMap(b => b.parts.map(p => p.key)))];
    const v = {
      key: inOrder(shown, KEYS[split === 'work' ? 'work' : 'model']).map(k => ({ key: k, name: NAME[k] || k })),
      day: day || null, titles, unit, bars, now: data.now, total, usd, filtered: f.on, narrowed: false, facets, sessions: busiest, tasks,
      count: many(busiest), untasked: total - sum(tasks, t => t.tokens), kinds, made, context, purposes, helpers,
      models: list('model', r => r.model, mine => ({ versions: [...new Set(mine.map(r => r.version).filter(Boolean))].sort() })).sort((a, b) => b.tokens - a.tokens),
      accounts: list('account', r => r.s.account, () => ({})).sort((a, b) => a.key < b.key ? -1 : 1),
      unpriced: { tokens: sum(unknown, r => r.tokens), models: [...new Set(unknown.map(r => r.model))] },
      // the model and the account of a phase with no session are not known, so neither can be asked of it
      missing: f.model.length || f.account.length ? 0 : many(sessions.filter(s => !s.recorded && inTime(s.at, time) && fits(s, f, [], titles))),
      earlier: (day ? days.filter(d => d < day) : days).slice(-1)[0] || null, later: day ? days.find(d => d > day) || null : null,
    };
    v.show = v.count ? `Show ${some(v.count, 'session')}` : 'No session matches';
    v.headline = headline(v, f, { any: rows.length, total: sum(timed, r => r.tokens), first: days[0] });
    const t = data.collected_at && new Date(Date.parse(data.collected_at) + 330 * 60000);
    v.subLine = (total ? `${usd == null ? 'No price in the log' : dollars(usd) + ' at API prices'}. ${some(v.count, 'session')}${helpers ? `, with ${v.count === 1 ? 'its' : 'their'} helpers` : ''}.` : '')
      + (t ? ` Log read ${t.toUTCString().slice(0, 3)} ${t.toISOString().slice(11, 16)}.` : '');
    v.subLine = (f.story && titles[f.story] ? f.story + ' · ' : '') + v.subLine.trim();
    v.behind = data.collected_at && Date.parse(data.now) - Date.parse(data.collected_at) > 3600000 ? data.collected_at : null;
    return v;
  }

  /* a bar's name: "Tue 9 March", "Week of 28 December", "10:00 to 11:00" */
  function barName(v, b) {
    if (v.unit === 'hour') return `${v.day ? '' : weekday(b.key.slice(0, 10)) + ' '}${b.key.slice(11)}:00 to ${hourPlus(b.key, 1).slice(11)}:00`;
    return v.unit === 'week' ? `Week of ${date(b.key)}` : `${weekday(b.key)} ${date(b.key)}`;
  }
  function told(v, b) {
    const now = hourOf(v.now), today = now.slice(0, 10);
    const open = v.unit === 'hour' ? b.key === now : v.unit === 'week' ? b.key === monday(today) : b.key === today;
    const name = barName(v, b) + (open ? ', so far' : '');
    if (!b.tokens) return `${name}: no token.`;
    return `${name}: ${tokens(b.tokens)} tokens${b.usd == null ? '' : `, ${dollars(b.usd)}`}. ${b.parts.map(p => `${p.name} ${tokens(p.tokens)}`).join(', ')}.`;
  }

  /* at most five lines above nothing, at round figures */
  function axis(top) {
    let step = 1;
    for (let ten = 1; ; ten *= 10) {
      step = [1, 2, 5].map(k => k * ten).find(s => top / s <= 5);
      if (step) break;
    }
    const out = [];
    for (let at = 0; at <= top; at += step) out.push({ at, text: tokens(at).replace(/\.0(?=[MB])/, '') });
    return out;
  }

  const api = { cutName: S.cutName, upright, view, told, hour: hourOf, barName, axis, dollars, percent, tokens, monday, plus, WENT, WEEKS_FROM };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.CostLogic = api;
})(this);
