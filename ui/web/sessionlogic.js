/* The Sessions page's sums: the JSON of sessionlist.py in, what the page says out. No DOM here, so the tests run it
   in node. The rules are in ../RULES.md; change both together. */
(function (root) {
  'use strict';
  const L = typeof module !== 'undefined' && module.exports ? require('./logic.js') : root.Logic;
  const { dur, cutName, quoted } = L;
  const FEW = 11, FIRST = 24;             // words of what it did: on a row, and at once on its own screen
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

  /* the tokens of these together; null when none of them has any on record */
  const sum = sessions => sessions.reduce((a, s) => s.tokens == null ? a : (a || 0) + s.tokens, null);

  function headline(v, budget, f) {
    const n = v.sessions.length;
    if (!v.all.length) return v.night ? `No session began on the night of ${date(v.night)}.` : 'The log holds no session yet.';
    if (!n) return 'Nothing matches. Loosen a filter to see the sessions again.';
    const past = `the ${budget / 1000}K budget`;
    const alone = f.story && !f.q && !GROUPS.some(g => f[g].length);      // a task alone is named
    const where = alone ? ` of ${quoted(v.titles, f.story)}${v.night ? ` on the night of ${date(v.night)}` : ''}` : v.filtered ? (n === 1 ? ' matches' : ' match') : v.night ? ` on the night of ${date(v.night)}` : ` since ${date(dayOf(v.all.reduce((a, s) => s.at < a.at ? s : a).start))}`;
    const unknown = v.sessions.filter(s => s.peak == null).length;      // no size is not a small one
    const over = unknown === n ? (n === 1 ? 'Its size is not recorded' : 'Their sizes are not recorded')
      : !v.over ? `None went over ${past}${unknown ? `, ${unknown.toLocaleString('en-US')} not recorded` : ''}` : n === 1 ? `It went over ${past}`
      : v.over === n ? `All went over ${past}` : `${v.over.toLocaleString('en-US')} went over ${past}`;
    return `${some(n, 'session')}${where}. ${over}.`;
  }

  const scaleOf = (sessions, budget, order) => Math.max(budget * SCALE, ...(order === 'peak' ? sessions.map(s => s.peak || 0) : []));
  /* the same view in another order: nothing is counted again */
  const ordered = (v, budget, order) => ({ ...v, sessions: [...v.sessions].sort(ORDER[order] || ORDER.late), scale: scaleOf(v.sessions, budget, order) });

  /* it stopped for the owner, and that is over; one the log says nothing more about may still wait */
  const settled = s => !!s.asks && s.asks !== 'open';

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
    const total = sum(sessions);
    const nights = [...new Set(every.map(s => nightOf(s.start)).filter(Boolean))].sort();
    const v = {
      night: night || null, all, sessions, titles, facets, alone: !!f.story, filtered: f.on, narrowed: false, over, tokens: total, q: f.q,
      // the ends of a night that are no good ones, each to be asked for; over the whole log they are history
      ends: night && !f.result.length ? ['you', 'failed', 'back'].map(key => { const those = sessions.filter(s => s.result === key); return [key, those.length, key === 'you' && those.length > 0 && those.every(settled)]; }).filter(([, n]) => n) : [],
      // from "every night" the arrow leads to the newest one
      earlier: (night ? nights.filter(n => n < night) : nights).pop() || null,
      later: night ? nights.find(n => n > night) || null : null,
      // the scale of every bar in the list, whatever the filter; a bar longer than it is drawn as cut off
      // (except in the order of size itself, where the longest is what one looks for)
      scale: scaleOf(sessions, data.budget, order),
      sizes: facets.size.filter(o => o.key !== 'unknown' || o.count),
    };
    for (const [key] of SIZES) if (!v.sizes.some(o => o.key === key)) v.sizes.push({ key, on: false, count: 0 });
    v.sizes.sort((a, b) => 'smlxu'.indexOf(a.key[0]) - 'smlxu'.indexOf(b.key[0]));
    v.headline = headline(v, data.budget, f);
    const of = kind => sessions.filter(s => s.kind === kind).length, helpers = sessions.reduce((a, s) => a + s.helpers, 0);
    const kinds = [[of('phase'), n => `${n.toLocaleString('en-US')} by the autopilot`], [of('manual'), n => some(n, 'chat')], [of('bench'), n => some(n, 'bench trial')]]
      .filter(([n]) => n).map(([n, say]) => say(n));
    const t = data.collected_at && local(data.collected_at);
    v.subLine = (f.story && titles[f.story] ? f.story + ' · ' : '') + (sessions.length ? `${kinds.join(', ')}${helpers ? `, with ${some(helpers, 'helper')}` : ''}.${total == null ? '' : ` ${tokens(total)} tokens.`}` : '')
      + (t ? ` Log read ${t.toUTCString().slice(0, 3)} ${t.toISOString().slice(11, 16)}.` : '');
    v.behind = data.collected_at && now - Date.parse(data.collected_at) > HOUR ? data.collected_at : null;
    return v;
  }

  /* a text without its marks, cut at a word */
  const plain = text => (text || '').replace(/`|\*\*/g, '').replace(/\s+/g, ' ').trim();
  function few(text, most) {
    const words = plain(text).split(' ');
    return words.length <= most ? words.join(' ') : words.slice(0, most).join(' ').replace(/[\s,;:.]+$/, '') + '…';
  }
  /* its first sentence, or the beginning of a long one; a heading of a line of its own is none */
  function first(text, most) {
    const own = (text || '').split('\n').map(l => l.replace(/^\s*(?:[-*•]|\d+\.)\s+/, '').trim()), at = own.findIndex(l => /[.!?:]$|\s\S+\s\S+\s\S+\s/.test(l)), line = plain(own[Math.max(0, at)]);
    const m = line.match(/^.*?[.!?](?=\s+[A-Z“"'\d(]|$)/);
    return few(m ? m[0] : line, most);
  }
  const cap = text => text ? text[0].toUpperCase() + text.slice(1) : '';
  const UNNAMED = { manual: 'A chat with no words recorded', bench: 'A trial with no name in the log', subagent: 'A helper' }, KIND = { manual: 'Chat', bench: 'Bench trial', subagent: 'Helper' };
  const RUN = /^\d{4}-\d{4}-p\d+$/;          // a run's name in a task's place says nothing
  const called = s => s.story && s.step && RUN.test(s.story) ? cap(s.step) : s.story ? s.step ? `${s.story}, ${s.step}` : s.story : KIND[s.kind] ? s.text || UNNAMED[s.kind] : s.result === 'running' ? 'Running, named when it ends' : 'Task not recorded';

  /* what it did, under its task: that one's number, and what stands in brackets after it, are above already. The brackets stay where the sentence says little
     else, the number where "it" would not read well: it does after a verb, or at the beginning, and before a full stop or a place */
  function brief(text, story) {
    const id = story.replace(/[^\w-]/g, '\\$&'), own = new RegExp(`(^|\\s)${id}['’]s\\b`, 'g'), out = plain(text).replace(new RegExp(`\\s*\\(${id}\\)`), '').replace(new RegExp(`^${id}:\\s+`), '');
    const less = out.replace(new RegExp(`((?:^|\\s)${id})\\s+\\([^()]*\\)`), '$1');
    return cap((less.split(/[.:;](?:\s|$)/)[0].split(' ').length > 5 ? less : out)
      .replace(own, (all, gap, at, whole) => /\b(?:the|a|an|whole|this|story|task)$/i.test(whole.slice(0, at)) ? all : gap + 'its')
      .replace(new RegExp(`^${id}(?=\\s(?:is|was|has)\\b)`), 'It')
      .replace(new RegExp(`(\\b(?:\\w+ed|built|took|began|ran|wrote|read)\\s)${id}(?=[.:]|$|\\s\\(|\\s(?:in|on|from|at|with|as)\\b)`, 'i'), '$1it'));
  }

  /* where a search found a session by words that its row does not show: the few words around them, or null */
  function around(s, q, shown) {
    if (!q || shown.toLowerCase().includes(q)) return null;
    const text = plain(s.text), at = text.toLowerCase().indexOf(q);
    if (at < 0) return s.step && s.step.toLowerCase().includes(q) ? cap(s.step) : null;
    const before = text.slice(0, at).split(' '), rest = text.slice(at + q.length).split(' ');
    return (before.length > 5 ? '…' : '') + before.slice(-5).join(' ') + text.slice(at, at + q.length) + (rest.length > 6 ? rest.slice(0, 6).join(' ').replace(/[\s,;:.]+$/, '') + '…' : rest.join(' '));
  }

  /* a session's row: its name and a quieter line. `within`: its task is named above it, so the row says what it did */
  function line(s, titles, within) {
    const title = s.story && (titles || {})[s.story];
    if (within && !KIND[s.kind]) return s.text ? { name: few(brief(s.text, s.story), FEW), says: cap(s.step) } : { name: cap(s.step) || 'What it did is not recorded', says: '' };
    if (title) return { name: title, says: called(s) };
    if (s.kind === 'bench' && !s.story) return { name: few(called(s), FEW), says: [within ? '' : KIND.bench, cap(MODEL(s)), s.tokens == null ? '' : tokens(s.tokens) + ' tokens'].filter(Boolean).join(' · ') };
    if (KIND[s.kind] && !s.story) return { name: few(called(s), FEW), says: KIND[s.kind] };
    if (!s.story && s.text) return { name: few(s.text, FEW), says: called(s) };
    return { name: called(s), says: '' };
  }

  const MODEL = s => s.model && s.model !== 'unknown' ? s.model : '';
  const LAST = { done: 'completed', handed: 'handed over', running: 'running' };
  /* what a folded row says of its sessions, the newest first: how many, how the last ended, and each kind of end that is not a good one */
  function group(sessions) {
    const last = sessions[0].result || 'none', of = r => sessions.filter(s => s.result === r), marks = [], n = sessions.length;
    const you = of('you'), open = you.filter(s => !settled(s)).length, over = you.length - open;
    if (open) marks.push(['you', `${open} stopped for you`]);
    if (of('failed').length) marks.push(['failed', `${of('failed').length} failed`]);
    if (of('back').length) marks.push(['back', `${of('back').length} sent back`]);
    if (over) marks.push(['', `${over} stopped for you, settled`]);
    const trials = sessions[0].kind === 'bench', most = key => sessions.reduce((a, s) => s[key] == null ? a : Math.max(a || 0, s[key]), null);
    return { name: trials ? some(n, 'bench trial') : null, says: trials ? [...new Set(sessions.map(MODEL).filter(Boolean))].map(cap).join(', ') : some(n, 'session') + (LAST[last] ? `, the last ${LAST[last]}` : ''), marks, last, peak: most('peak'),
      tokens: sum(sessions) };
  }

  /* The list: the first `most` rows by the day they began; in another order there is one part with no day. A day's sessions of one task are one row, where its newest
     stands, and so are its bench trials; not where sizes are compared, nor of one task alone. `left` rows and `older` sessions are not shown. */
  function days(v, order, most) {
    const out = [], late = order === 'late';
    let rows = 0, shown = 0;
    for (const s of v.sessions) {
      const day = late ? dayOf(s.start) : null;
      let part = out[out.length - 1];
      if (!part || part.day !== day) out.push(part = { day, count: 0, tokens: null, rows: [] });
      part.count++;
      if (s.tokens != null) part.tokens = (part.tokens || 0) + s.tokens;
      const key = late && !v.alone && (s.kind === 'bench' ? 'trials' : s.story), there = key && part.rows.find(r => r.key === `${day} ${key}`);
      if (there) { there.sessions.push(s); continue; }
      part.rows.push({ key: key ? `${day} ${key}` : s.id, sessions: [s], n: rows++ });
    }
    for (const part of out) {
      part.rows = part.rows.filter(r => r.n < most);
      for (const r of part.rows) { delete r.n; shown += r.sessions.length; }
    }
    return { days: out.filter(p => p.rows.length), left: Math.max(0, rows - most), older: v.sessions.length - shown };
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

  /* how big it grew, and why: this session's figures, not its task's, as another of the same task can have gone past the budget */
  function sentence(d) {
    const self = SELF[d.kind] || SELF.phase, budget = d.budget;
    if (!d.has_session) return `${self} left no record of its size.`;
    if (d.peak == null) return `${self} made no call to a model.`;
    const going = d.result === 'running', over = d.peak - budget;
    const size = tokens(d.peak);
    const grew = over > 0 ? `${going ? 'has grown' : 'grew'} to ${size}, ${over < 1000 ? 'just' : tokens(over)} past the budget`
      : `${going ? 'is within' : 'stayed within'} the budget, at ${size}`;
    const top = d.filled[0], share = top ? top.tokens / d.peak : 0;
    const by = top ? ` ${FILL[top.key][1]} ${share > .5 ? 'filled most of it' : 'filled the largest part'}.` : '';
    return `${self} ${grew}.${by}`;
  }

  const ASKED = { open: 'It needs you', settled: 'It needed you, and that is settled', again: 'It needed you, and asked again later' };
  /* the one thing to know beside its size: what it asked of the owner, else what it did */
  function next(d) {
    const needs = d.needs_items || [], did = d.done_items || [];
    if (needs.length) return `${ASKED[d.asks] || 'It needed you'}: ${first(needs[0], FIRST - 4)}`;
    if (did.length) return first(did[0], FIRST);
    if (KIND[d.kind]) return '';
    if (d.last_answer) return `Its last answer: ${first(d.last_answer, FIRST - 3)}`;
    return d.result === 'running' ? 'It is still running. Its summary comes when it ends.' : 'No summary was recorded for this session.';
  }

  const EFFORT = { xhigh: 'very high' };
  const dayName = text => local(text).toUTCString().slice(0, 11).replace(',', '').replace(' 0', ' ');
  function facts(d) {
    const hour = text => local(text).toISOString().slice(11, 16), model = d.model && cap(d.model) + (d.version ? ' ' + d.version : '') + (d.effort ? ` at ${EFFORT[d.effort] || d.effort} effort` : '');
    const until = d.result === 'running' ? ', still running' : d.end ? ' to ' + (dayOf(d.end) === dayOf(d.start) ? '' : dayName(d.end) + ', ') + hour(d.end) : '';
    return [d.title && d.story, cap(d.step), model, d.account && `account ${d.account}`, `${dayName(d.start)}, ${hour(d.start)}${until}`].filter(Boolean).join(' · ');
  }

  /* the rows of its screen: the name of each part, and in a few words what is in it. `empty`: there is nothing to open */
  function sections(d) {
    const row = (id, name, says, empty) => ({ id, name, says, empty: !!empty }), points = (d.done_items || []).length, needs = (d.needs_items || []).length, told = (d.questions || []).filter(q => q.by !== 'system').length;
    const DID = { manual: ['What it began with', 'Your first words'], bench: ['What it was', 'A trial of a model'], subagent: ['What it was asked to do', 'And the session that started it'] }[d.kind];
    const did = DID ? row('did', ...DID) : row('did', d.result === 'running' ? 'What it did so far' : 'What it did', (points ? some(points, 'point') : d.last_answer ? 'Its last answer' : 'No summary') + (needs ? ', and what it asked of you' : ''));
    const lost = !d.has_session, no = (id, name) => row(id, name, 'Not recorded', true), asked = d.kind === 'manual' ? 'What you asked' : 'What it was told', helpers = d.helpers || [], m = minutes(d);
    if (lost) return [did, no('size', 'How it grew'), no('figures', 'Its figures'), no('tools', 'Its tools'), no('asked', asked), no('help', 'Its helpers')];
    return [did,
      (d.bars || []).length ? row('size', 'How it grew', `${some(d.calls, 'call')}, ${tokens(d.peak || 0)} at the highest`) : no('size', 'How it grew'),
      row('figures', 'Its figures', [d.tokens == null ? 'tokens not recorded' : tokens(d.tokens) + ' tokens', m == null ? '' : long(m)].filter(Boolean).join(', ')),
      (d.by_tool || []).length ? row('tools', 'Its tools', `${some(d.tools || 0, 'call')}${d.failed ? `, ${d.failed} failed` : ''}`) : row('tools', 'Its tools', 'None used', true),
      (d.questions || []).length ? row('asked', asked, told ? some(told, 'message') : 'Only notes of the system') : no('asked', asked),
      helpers.length ? row('help', 'Its helpers', `${some(helpers.length, 'helper')}, ${tokens(helpers.reduce((a, h) => a + (h.tokens || 0), 0))} tokens`) : row('help', 'Its helpers', 'None', true)];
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

  function one(d) {
    const m = minutes(d), max = Math.max(d.peak || 0, d.budget);
    return {
      title: d.title || few(called(d), FEW), facts: facts(d), now: sentence(d), next: next(d), asks: d.asks === 'open' && !!(d.needs_items || []).length, parts: sections(d), minutes: m, size: m == null ? null : long(m),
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

  const api = { cutName, quoted, wordsIn, line, brief, around, group, called, about, moment, told, toolLine, view, ordered, days, beside, one, steps, tokens, nightOf, dayOf, date, long, sizeOf, FAILED, NO_TASK };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.SessionLogic = api;
})(this);
