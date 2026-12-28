/* The Sessions page's sums: the JSON of sessionlist.py in, what the page says out. No DOM here, so the tests run it
   in node. The rules are in ../RULES.md; change both together. */
(function (root) {
  'use strict';
  const L = typeof module !== 'undefined' && module.exports ? require('./logic.js') : root.Logic;
  const { dur, cutName, quoted } = L;
  const HOUR = 3600000, DAY = 24 * HOUR;
  const GROUPS = ['work', 'result', 'model', 'kind', 'size', 'when'];
  // how high the context went; the budget (200K) lies between two of them
  const SIZES = [['s', 0], ['m', 100000], ['l', 200000], ['x', 300000]];
  const SCALE = 2.5;                       // budgets: one session of 830K would make all the others look alike
  const WHEN = { d1: DAY, d7: 7 * DAY, d30: 30 * DAY };
  const NO_TASK = 'Chats, trials, no task'; // the work of what has none: more than "not recorded" says
  const FAILED = 'failed calls';          // chosen in place of a tool

  const some = (n, word, many) => `${n.toLocaleString('en-US')} ${n === 1 ? word : many || word + 's'}`;

  /* tokens in words: 812, 45K, 14.2M, 1.3B */
  const tokens = n => {
    if (n < 1000) return String(Math.round(n));
    if (n < 999500) return Math.round(n / 1000) + 'K';
    const [k, unit] = n < 999.5e6 ? [n / 1e6, 'M'] : [n / 1e9, 'B'];
    return (k < 99.95 ? k.toFixed(1) : String(Math.round(k))) + unit;
  };

  const IST = 330 * 60000;
  const local = text => new Date(Date.parse(text) + IST);
  const dayOf = text => local(text).toISOString().slice(0, 10);
  /* the evening a moment's night began, or null between 08:00 and 18:00 */
  const nightOf = text => {
    const t = local(text), h = t.getUTCHours();
    return h >= 18 ? dayOf(text) : h < 8 ? new Date(+t - DAY).toISOString().slice(0, 10) : null;
  };
  const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
  const date = day => `${+day.slice(8)} ${MONTHS[+day.slice(5, 7) - 1]}`;

  /* past the budget by a rounded thousand or not at all: 200,000 is inside it */
  const sizeOf = peak => peak == null ? 'unknown' : [...SIZES].reverse().find(([, from]) => from ? peak > from : true)[0];

  /* From the minute it began in to the minute it ended in, as Tonight counts it: so it agrees with the times written */
  const minute = text => Math.floor(Date.parse(text) / 60000);
  const minutes = s => s.end ? Math.max(0, minute(s.end) - minute(s.start)) : null;

  /* a moment of a session: "09:11", and "1 Dec 09:11" when the session lies on more than one day */
  const moment = (d, text) => (d.end && dayOf(d.start) === dayOf(d.end) || !d.end && dayOf(d.start) === dayOf(d.now) ? '' : `${+dayOf(text).slice(8)} ${MONTHS[+dayOf(text).slice(5, 7) - 1].slice(0, 3)} `)
    + local(text).toISOString().slice(11, 16);

  /* "2h 5m", and in days once it lay open longer than one */
  const long = m => m < 1440 ? dur(m) : some(Math.round(m / 1440), 'day');

  function filterOf(chosen) {
    const c = chosen || {}, f = { story: c.story || null, q: (c.q || '').trim().toLowerCase() };
    for (const g of GROUPS) f[g] = c[g] || [];
    f.on = !!(f.story || f.q || GROUPS.some(g => f[g].length));
    return f;
  }

  /* the words by which a session is found: its task by id and by title, its step and what it did */
  const wordsIn = (s, titles) => `${s.story || ''} ${s.step || ''} ${s.text || ''} ${(titles || {})[s.story] || ''}`.toLowerCase();

  function matches(s, f, skip, titles) {
    for (const g of GROUPS) {
      if (g === skip || !f[g].length) continue;
      if (g === 'when' ? !f.when.some(k => s.age <= WHEN[k]) : !f[g].includes(s[g])) return false;
    }
    if (f.story && s.story !== f.story) return false;
    return !f.q || wordsIn(s, titles).includes(f.q);
  }

  const ORDER = {
    late: (a, b) => b.at - a.at,
    peak: (a, b) => (b.peak ?? -1) - (a.peak ?? -1) || b.at - a.at,
    tokens: (a, b) => (b.tokens ?? -1) - (a.tokens ?? -1) || b.at - a.at,
  };

  function headline(v, budget, f) {
    const n = v.sessions.length;
    if (!v.all.length) return v.night ? `No session began on the night of ${date(v.night)}.` : 'The log holds no session yet.';
    if (!n) return 'Nothing matches. Loosen a filter to see the sessions again.';
    const past = `the ${budget / 1000}K budget`;
    const alone = f.story && !f.q && !GROUPS.some(g => f[g].length);      // a task alone is named
    const where = alone ? ` of ${quoted(v.titles, f.story)}${v.night ? ` on the night of ${date(v.night)}` : ''}` : v.filtered ? (n === 1 ? ' matches' : ' match') : v.night ? ` on the night of ${date(v.night)}` : ` since ${date(dayOf(v.all.reduce((a, s) => s.at < a.at ? s : a).start))}`;
    const over = !v.over ? `None went over ${past}` : n === 1 ? `It went over ${past}`
      : v.over === n ? `All went over ${past}` : `${v.over.toLocaleString('en-US')} went over ${past}`;
    return `${some(n, 'session')}${where}. ${over}.`;
  }

  /* `night`: only the sessions that began on it (18:00 to 08:00), null for every session */
  function view(data, chosen, night, order) {
    const now = Date.parse(data.now), f = filterOf(chosen), titles = data.titles || {};
    // on one night "the last 7 days" says nothing: it is not offered, and not applied
    if (night) { f.when = []; f.on = !!(f.story || f.q || GROUPS.some(g => f[g].length)); }
    const every = data.sessions.map(s => ({ ...s, at: Date.parse(s.start), age: now - Date.parse(s.start), minutes: minutes(s),
      work: s.work || 'unknown', model: s.model || 'unknown', result: s.result || 'none', size: sizeOf(s.peak) }));
    const all = night ? every.filter(s => nightOf(s.start) === night) : every;
    const sessions = all.filter(s => matches(s, f, null, titles)).sort(ORDER[order] || ORDER.late);

    const facets = {};
    const KEYS = { result: ['done', 'you', 'failed', 'back', 'handed', 'running', 'none'], work: ['build', 'review', 'care', 'unknown'],
      model: ['opus', 'sonnet', 'haiku'], kind: ['phase', 'manual', 'bench'], size: [...SIZES.map(s => s[0]), 'unknown'], when: Object.keys(WHEN) };
    for (const g of GROUPS) {
      if (g === 'when' && night) continue;
      const there = new Set(all.map(s => s[g]));
      const keys = g === 'when' ? KEYS.when : [...new Set([...KEYS[g].filter(k => there.has(k) || f[g].includes(k)), ...there, ...f[g]])];
      facets[g] = keys.map(key => ({ key, on: f[g].includes(key), ...(g === 'work' && key === 'unknown' ? { name: NO_TASK } : {}), count: all.filter(s => (g === 'when' ? s.age <= WHEN[key] : s[g] === key) && matches(s, f, g, titles)).length }));
    }

    const over = sessions.filter(s => s.peak > data.budget).length;
    const total = sessions.reduce((a, s) => a + (s.tokens || 0), 0);
    const nights = [...new Set(every.map(s => nightOf(s.start)).filter(Boolean))].sort();
    const v = {
      night: night || null, all, sessions, titles, facets, filtered: f.on, narrowed: false, over, tokens: total,
      // from "every night" the arrow leads to the newest one
      earlier: (night ? nights.filter(n => n < night) : nights).pop() || null,
      later: night ? nights.find(n => n > night) || null : null,
      // the scale of every bar in the list, whatever the filter; a bar longer than it is drawn as cut off
      // (except in the order of size itself, where the longest is what one looks for)
      scale: Math.max(data.budget * SCALE, ...(order === 'peak' ? sessions.map(s => s.peak || 0) : [])),
      sizes: facets.size.filter(o => o.key !== 'unknown' || o.count),
    };
    for (const [key] of SIZES) if (!v.sizes.some(o => o.key === key)) v.sizes.push({ key, on: false, count: 0 });
    v.sizes.sort((a, b) => 'smlxu'.indexOf(a.key[0]) - 'smlxu'.indexOf(b.key[0]));
    v.headline = headline(v, data.budget, f);
    const of = kind => sessions.filter(s => s.kind === kind).length, helpers = sessions.reduce((a, s) => a + s.helpers, 0);
    const kinds = [[of('phase'), n => `${n.toLocaleString('en-US')} by the autopilot`], [of('manual'), n => some(n, 'chat')], [of('bench'), n => some(n, 'bench trial')]]
      .filter(([n]) => n).map(([n, say]) => say(n));
    const t = data.collected_at && local(data.collected_at);
    v.subLine = (f.story && titles[f.story] ? f.story + ' · ' : '') + (sessions.length ? `${kinds.join(', ')}${helpers ? `, with ${some(helpers, 'helper')}` : ''}. ${tokens(total)} tokens.` : '')
      + (t ? ` Log read ${t.toUTCString().slice(0, 3)} ${t.toISOString().slice(11, 16)}.` : '');
    v.behind = data.collected_at && now - Date.parse(data.collected_at) > HOUR ? data.collected_at : null;
    return v;
  }

  /* the first `most` of them by the day they began; in another order there is one group with no day */
  function days(v, order, most) {
    const shown = v.sessions.slice(0, most);
    if (order !== 'late') return [{ day: null, sessions: shown }];
    const out = [];
    for (const s of shown) {
      const day = dayOf(s.start);
      if (!out.length || out[out.length - 1].day !== day) {
        const whole = v.sessions.filter(x => dayOf(x.start) === day);
        out.push({ day, count: whole.length, tokens: whole.reduce((a, x) => a + (x.tokens || 0), 0), sessions: [] });
      }
      out[out.length - 1].sessions.push(s);
    }
    return out;
  }

  /* the session before (-1) or after (1) in time, among those of the list; null at its ends */
  function beside(v, id, k) {
    const list = [...v.sessions].sort((a, b) => a.at - b.at), i = list.findIndex(s => s.id === id);
    return i < 0 ? null : (list[i + k] || {}).id || null;
  }

  /* ---------- one session ---------- */

  const FILL = {
    start: ['What it began with', 'What it began with'], kept: ['Left after it was cut back', 'What was left after it was cut back'],
    read: ['Files it read', 'The files it read'], command: ['Output of commands', 'The output of commands'],
    search: ['Searches', 'Its searches'], web: ['Web pages', 'The web pages it read'], helper: ['Answers of helpers', 'The answers of its helpers'],
    edit: ['Answers to its edits', 'The answers to its edits'], guide: ['Guides and tools it loaded', 'The guides and tools it loaded'],
    browser: ['The browser', 'What the browser showed'], service: ['Connected services', 'The answers of connected services'],
    other: ['Other tools', 'Other tools'], own: ['Its own writing: thinking, commands, files', 'Its own writing'], message: ['Messages to it', 'The messages sent to it'],
  };
  const SELF = { phase: 'This session', manual: 'This chat', bench: 'This trial', subagent: 'This helper' };

  /* the figures are this session's, not its task's: another session of the same task can have gone past the budget. `short`: without what filled it */
  function sentence(d, short) {
    const self = SELF[d.kind] || SELF.phase, budget = d.budget;
    const who = d.story ? `${quoted({ [d.story]: d.title }, d.story)}: ${self[0].toLowerCase()}${self.slice(1)}` : self;
    if (!d.has_session) return `${who} left no record of its size.`;
    if (d.peak == null) return `${who} made no call to a model.`;
    const going = d.result === 'running', over = d.peak - budget;
    const size = tokens(d.peak);
    const grew = over > 0 ? `${going ? 'has grown' : 'grew'} to ${size}, ${over < 1000 ? 'just' : tokens(over)} past the budget`
      : `${going ? 'is within' : 'stayed within'} the budget, at ${size}`;
    const top = d.filled[0], share = top ? top.tokens / d.peak : 0;
    const by = top && !short ? ` ${FILL[top.key][1]} ${share > .5 ? 'filled most of it' : 'filled the largest part'}.` : '';
    return `${who} ${grew}.${by}`;
  }

  /* What one bar of the growth holds, in words: how high, how much came in, and what brought the most of it. */
  function told(d, b) {
    const which = b.n === b.last ? `Call ${b.n}` : `Calls ${b.n} to ${b.last}`;
    const up = b.cut ? ', and it was cut back here' : b.added >= 500 ? `, up ${tokens(b.added)}` : '';
    const out = [`${which}, ${moment(d, b.at)}: ${tokens(b.size)}${up}.`];
    if (b.lead && b.added >= 500) {
      const what = FILL[b.lead.key][1];
      out.push(b.lead.tokens > b.added / 2 ? `${what} added most of it: ${tokens(b.lead.tokens)}.` : `${what} added the largest part: ${tokens(b.lead.tokens)}.`);
    }
    if (b.top && b.top.tokens >= 500) out.push(`The biggest single call: ${b.top.tool}${b.top.what ? ` (${b.top.what})` : ''}, ${tokens(b.top.tokens)}.`);
    return out.join(' ');
  }

  /* A tool's calls, failures and time. One that reads or writes a file has no work of ten minutes: it waited, and the log does not say for what. */
  function toolLine(t) {
    const time = s => s < 60 ? s + 's' : long(s / 60);
    const waited = /^(Read|Edit|Write)$/.test(t.tool) && t.longest >= 600;
    return [some(t.calls, 'call'), t.failed ? `${t.failed} failed` : '', waited ? `one call took ${time(t.longest)}, probably waiting` : time(t.seconds)].filter(Boolean).join(' · ');
  }

  /* the parts, largest first; those under one part in a hundred are one line together, so the sum still holds */
  function parts(d) {
    const all = (d.filled || []).map(f => ({ ...f, name: FILL[f.key][0], share: f.tokens / d.peak }));
    const small = all.filter(f => f.share < .01);
    if (small.length < 2) return all;
    const tokens = small.reduce((a, f) => a + f.tokens, 0);
    return [...all.filter(f => f.share >= .01), { key: 'rest', name: `${small.length} smaller parts`, tokens, share: tokens / d.peak }];
  }

  function one(d, short) {
    const m = minutes(d), max = Math.max(d.peak || 0, d.budget);
    return {
      headline: sentence(d, short), minutes: m, size: m == null ? null : long(m),
      over: d.peak == null ? null : d.peak - d.budget,
      top: max * 1.06,
      filled: parts(d),
      // each bar as heights of the plot: the part inside the budget and the part past it
      bars: (d.bars || []).map(b => ({ ...b, inside: Math.min(b.size, d.budget) / (max * 1.06), past: Math.max(0, b.size - d.budget) / (max * 1.06) })),
      line: d.budget / (max * 1.06),
      asked: (d.questions || []).filter(q => q.by !== 'system'), noted: (d.questions || []).filter(q => q.by === 'system'),
    };
  }

  /* the calls to list: of one tool, those that failed, or the biggest of all */
  function steps(d, chosen, most) {
    const list = d.steps.filter(s => chosen === FAILED ? s.failed : (!chosen || s.tool === chosen) && (s.tokens > 0 || !!chosen));
    return (chosen === FAILED ? [...list].sort((a, b) => a.n - b.n) : list).slice(0, most);
  }

  /* what a call was about, in one line and a quieter second one: its own note, else a file by its name and folder */
  function about(s) {
    const path = /^\/[^\s]*\/[^\s/]+$/.test(s.target || '');
    if (s.note) return [s.note, s.target || null];
    return path ? [s.target.slice(s.target.lastIndexOf('/') + 1), s.target.slice(0, s.target.lastIndexOf('/'))] : [s.target || s.tool, null];
  }

  const api = { cutName, quoted, wordsIn, about, moment, told, toolLine, view, days, beside, one, steps, tokens, nightOf, dayOf, date, long, sizeOf, FAILED, NO_TASK };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.SessionLogic = api;
})(this);
