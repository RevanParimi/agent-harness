/* The Decisions page's sums: the JSON of decisions.py in, what the page says out. No DOM here, so the tests run it in
   node. The rules are in ../RULES.md; change both together. */
(function (root) {
  'use strict';
  const S = typeof module !== 'undefined' && module.exports ? require('./sessionlogic.js') : root.SessionLogic;
  const { date, quoted } = S;
  const HOUR = 3600000, DAY = 24 * HOUR;
  const GROUPS = ['work', 'lane', 'kind', 'when'];
  const LANE = { decision: 'Money or access', light: 'Light work', unknown: 'Not named' };
  const WHEN = { d1: DAY, d7: 7 * DAY, d30: 30 * DAY };
  const LAST = { d1: 'the last 24 hours', d7: 'the last 7 days', d30: 'the last 30 days' };
  const STATES = ['open', 'beside', 'old', 'again', 'settled'];        // beside: asked in a chat about something else, and no answer either
  const STATE = { open: 'No answer on record', beside: 'From other chats', old: 'Older, no answer', again: 'Asked again', settled: 'No longer asked' };
  const LINE = 84, WHOLE = 60, TWO = 120;  // letters: the longest line of a decision, what is short enough to stand there as it is written, and what may where the line has no end of its own
  const LEAST = 3;                         // decisions of a task at first
  const WEEKS_FROM = 62;                   // more nights than this are drawn by the week
  const OUTSIDE = 'Outside the autopilot'; // chats and other sessions: their summaries do not say which
  const WORD = { took: 'decision', asks: 'question' };

  // the parts of a night's decisions: what decides about money (or who can read an account) first; work that names no lane; then the rest
  const RANK = ['Work that touches money or access', 'Other work', 'Light work and other chats'];
  const rank = e => e.lane === 'decision' ? 0 : e.lane === 'light' || e.beside ? 2 : 1;

  const LONG = { Mon: 'Monday', Tue: 'Tuesday', Wed: 'Wednesday', Thu: 'Thursday', Fri: 'Friday', Sat: 'Saturday', Sun: 'Sunday' };
  const NONE = n => `${n > 1 ? 'have' : 'has'} no answer on record`;
  const some = (n, word) => `${n ? n.toLocaleString('en-GB') : 'no'} ${word}${n > 1 ? 's' : ''}`;
  const big = text => text[0].toUpperCase() + text.slice(1);
  const WEEKDAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
  const utc = day => Date.parse(day + 'T00:00:00Z');
  const plus = (day, n) => new Date(utc(day) + n * DAY).toISOString().slice(0, 10);
  const weekday = day => WEEKDAYS[new Date(utc(day)).getUTCDay()];
  const monday = day => plus(day, -(new Date(utc(day)).getUTCDay() + 6) % 7);
  const clock = text => new Date(Date.parse(text) + 330 * 60000).toISOString().slice(11, 16);
  /* "Wed 10 Mar 20:00", on the owner's clock */
  const moment = text => { const d = S.dayOf(text), [n, month] = date(d).split(' '); return `${weekday(d)} ${n} ${month.slice(0, 3)} ${clock(text)}`; };
  /* the night that is now, with the day after it */
  const going = now => S.dayOf(new Date(Date.parse(now) - 18 * HOUR).toISOString());
  const wordsOf = q => (q || '').trim().toLowerCase().split(/\s+/).filter(Boolean);

  function filterOf(chosen, night) {
    const c = chosen || {}, f = { story: c.story || null, words: wordsOf(c.q) };
    for (const g of GROUPS) f[g] = c[g] || [];
    if (night) f.when = [];                // on one night "the last 7 days" says nothing: not offered, not applied
    f.picks = !!(f.story || f.words.length || f.work.length || f.lane.length || f.kind.length);
    f.on = f.picks || !!f.when.length;
    return f;
  }

  function fits(e, f, skip) {
    if (skip !== 'work' && f.work.length && !f.work.includes(e.work)) return false;
    if (skip !== 'lane' && f.lane.length && !f.lane.includes(e.lane)) return false;
    if (skip !== 'kind' && f.kind.length && !f.kind.includes(e.kind)) return false;
    if (skip !== 'when' && f.when.length && !f.when.some(k => e.age <= WHEN[k])) return false;
    return skip === 'story' || !f.story || e.story === f.story;
  }

  /* The texts of an entry that hold every word looked for; a word in the task's name or step counts for all of them.
     A question is one, whatever its lines: any of them brings the whole. */
  function found(e, what, words, titles) {
    const texts = what === 'took' ? e.took : e.asks ? e.asks.items : [];
    if (!words.length || !texts.length) return texts;
    const has = holds(e, words, titles);
    return what === 'took' ? texts.filter(has) : has(texts.join(' ')) ? texts : [];
  }
  function holds(e, words, titles) {
    const head = `${e.name} ${titles[e.story] || ''} ${e.step || ''} `.toLowerCase();
    return text => words.every(w => (head + text.toLowerCase()).includes(w));
  }

  function headline(v, f, all) {
    const { took, asked } = v, both = `${some(took, 'decision')}${v.drafted ? `, ${some(v.drafted, 'proposal')}` : ''} and ${some(asked, 'question')}`;
    if (!all.length) return 'The log holds no decision and no question yet.';
    const on = v.night ? ` on the night of ${date(v.night)}` : '';
    if (f.on && !took && !asked && v.drafted) return `No decision matches, but ${some(v.drafted, 'proposal')} ${v.drafted > 1 ? 'do' : 'does'}${on}.`;
    if (f.on && !took && !asked) return 'Nothing matches. Change the search or a filter to see the decisions again.';
    const last = f.when.length ? ` in ${LAST[f.when[0]]}` : '';
    if (f.picks) return f.story && !f.words.length && !f.work.length && !f.lane.length && !f.kind.length ? `${quoted(v.titles, f.story)}: ${both}${on || last}.` : `${big(both)} match${on || last}.`;
    if (f.when.length) return `${big(both)}${last}.`;
    if (v.night && !took && !asked) return `No decision and no question${on}${v.drafted ? `, but ${some(v.drafted, 'proposal')}` : ''}.`;
    const taken = `${big(some(took, 'decision'))} ${took > 1 ? 'were' : 'was'} taken for you`;
    if (!v.night) {
      const n = v.open.length, l = v.latest;
      return `${n ? `${some(n, 'recent question')} ${NONE(n)}` : 'No recent question waits for an answer'}. `
        + (!l.took ? 'No decision was recorded yet.' : `${big(some(l.took, 'decision'))} ${l.took > 1 ? 'were' : 'was'} taken for you ${l.night === going(v.now) ? `since ${LONG[weekday(l.night)]} evening` : `on the night of ${date(l.night)}`}.`);
    }
    const open = v.openHere, beside = v.besideHere, chats = `${beside} ${beside > 1 ? 'are' : 'is'} from other chats`;
    const became = asked === 1 ? (beside ? ', in another chat' : open ? `, and ${NONE(1)}` : ', and is no longer asked')
      : beside === asked ? ', all in other chats' : open === asked ? ': none has an answer on record'
      : open ? `: ${open} ${NONE(open)}${beside ? `, ${chats}` : ''}` : beside ? `: ${chats}, and no other waits for an answer` : ': none is asked any more';
    return `${taken}${on}. ` + (!asked ? 'No question was asked.' : `${big(some(asked, 'question'))} ${asked > 1 ? 'were' : 'was'} asked${became}.`);
  }

  /* `night`: only what belongs to it and the day after it, null for all; `what`: the list, 'took' or 'asks'; `state`: of the questions */
  function view(data, chosen, night, what, state) {
    const now = Date.parse(data.now), f = filterOf(chosen, night), titles = data.titles || {};
    const every = data.entries.map(e => ({ ...e, work: e.work || 'unknown', lane: e.lane || 'unknown', kind: e.kind || 'unknown', age: now - Date.parse(e.at),
      ...(e.beside && e.asks && ['open', 'old'].includes(e.asks.state) ? { asks: { ...e.asks, state: 'beside' } } : {}) }))
      .sort((a, b) => Date.parse(b.at) - Date.parse(a.at));
    const all = night ? every.filter(e => e.night === night) : every;
    const size = (e, w) => { const n = found(e, w, f.words, titles).length; return w === 'took' ? n : n && 1; };
    // proposals are shown with the decisions, and are not summed with them
    const taken = e => e.draft ? 0 : size(e, 'took');
    const listed = e => what === 'asks' && state !== 'all' && (!e.asks || e.asks.state !== state) ? 0 : size(e, what);
    // how many of the list on screen: a question counts only in the chosen state
    const mine = e => what === 'took' ? taken(e) : what === 'asks' && state !== 'all' && (!e.asks || e.asks.state !== state) ? 0 : size(e, what);
    const sum = (list, of) => list.reduce((a, e) => a + of(e), 0);
    const seen = all.filter(e => fits(e, f)), asked = seen.filter(e => size(e, 'asks'));

    const KEYS = { work: ['build', 'review', 'care', 'unknown'], lane: Object.keys(LANE), kind: ['phase', 'manual', 'unknown'], when: Object.keys(WHEN) }, facets = {};
    for (const g of GROUPS) {
      if (g === 'when' && night) continue;
      const there = new Set(all.map(e => e[g]));
      const keys = g === 'when' ? KEYS.when : [...new Set([...KEYS[g].filter(k => there.has(k)), ...f[g]])];
      const pool = all.filter(e => fits(e, f, g));
      facets[g] = keys.map(key => ({ key, on: f[g].includes(key), ...(g === 'lane' ? { name: LANE[key] } : g === 'kind' && key === 'manual' ? { name: OUTSIDE } : key === 'unknown' ? { name: 'Not recorded' } : {}),
        count: sum(pool.filter(e => g === 'when' ? e.age <= WHEN[key] : e[g] === key), mine) }));
    }

    // in a night of decisions the ranks go before the hour
    const order = what === 'took' ? (a, b) => (a.night < b.night) - (a.night > b.night) || rank(a) - rank(b) : () => 0;

    const v = {
      now: data.now, night: night || null, titles, what, state, all, every, facets, filtered: f.on, narrowed: false, words: f.words,
      took: sum(seen, taken), drafted: sum(seen, e => e.draft ? size(e, 'took') : 0), asked: asked.length,
      besideHere: asked.filter(e => e.asks.state === 'beside').length,
      openHere: asked.filter(e => ['open', 'old'].includes(e.asks.state)).length,
      // these two never follow a filter: what waits is said first, on every view of the page
      open: every.filter(e => e.asks && e.asks.state === 'open'),
      others: every.filter(e => e.asks && e.asks.state === 'beside'),      // the owner's chats about something else: told apart, counted apart
      old: every.filter(e => e.asks && e.asks.state === 'old').length,
      list: seen.filter(listed).sort(order).map(e => ({ ...e, texts: found(e, what, f.words, titles) })),
      states: ['all', ...STATES].map(key => ({ key, count: asked.filter(e => key === 'all' || e.asks.state === key).length })),
    };
    v.optional = v.open.filter(e => e.asks.optional).length;
    v.sessions = v.list;                   // what the filter bar asks for

    const nights = [...new Set(every.map(e => e.night))].sort();
    v.earlier = nights.filter(n => !night || n < night).pop() || null;       // from "every night" to the newest one
    v.later = night ? nights.find(n => n > night) || null : null;

    // every night keeps its bar: the filter changes its height, the chosen night only which one is lit
    const first = nights[0], last = nights[nights.length - 1], held = every.filter(e => fits(e, f));
    const n = nights.length ? Math.round((utc(last) - utc(first)) / DAY) + 1 : 0;
    v.unit = n > WEEKS_FROM ? 'week' : 'night';
    const start = v.unit === 'week' ? monday(first) : first, step = v.unit === 'week' ? 7 : 1;
    v.bars = [];
    for (let k = start, next; n && k <= last; k = next) {
      next = plus(k, step);                // once for a bar: asked for every summary it was the larger part of a tap on a slow phone
      const inside = held.filter(e => e.night >= k && e.night < next);
      v.bars.push({ key: k, count: sum(inside, mine), on: !!night && night >= k && night < next });
    }

    const l = nights.filter(n => every.some(e => e.night === n && e.took.length && !e.draft)).pop() || null;
    v.latest = { night: l, took: sum(every.filter(e => e.night === l && !e.draft), e => e.took.length) };

    const tasks = new Map();
    for (const e of all.filter(e => e.story && fits(e, f, 'story'))) { const c = mine(e); if (c) tasks.set(e.story, (tasks.get(e.story) || 0) + c); }
    v.tasks = [...tasks].map(([story, count]) => ({ story, count, on: story === f.story })).sort((a, b) => b.count - a.count || (a.story < b.story ? -1 : 1));

    const count = what === 'took' ? v.took : v.list.length;
    v.count = count;
    v.to = '#took';                        // where the phone's "Show 5 decisions" leads
    v.find = 'Task or word';
    v.show = count ? `Show ${some(count, WORD[what])}` : 'Nothing matches';
    v.headline = headline(v, f, every);
    const whole = sum(every, e => e.draft ? 0 : e.took.length);
    v.subLine = (f.story && titles[f.story] ? f.story + ' · ' : '') + (night ? 'The night and the day after it, until 18:00.' + (v.drafted ? ` ${big(some(v.drafted, 'proposal'))} ${v.drafted > 1 ? 'stand' : 'stands'} in the list too.` : '') : every.length ? `${big(some(whole, 'decision'))} since ${date(S.dayOf(every[every.length - 1].at))}, read from the summaries the sessions wrote.` : 'Read from the summaries the sessions wrote.')
      + (data.collected_at ? ` Log read ${weekday(S.dayOf(data.collected_at))} ${clock(data.collected_at)}.` : '');
    v.behind = data.collected_at && now - Date.parse(data.collected_at) > HOUR ? data.collected_at : null;
    return v;
  }

  /* the first `most` questions of the list, by night; each night says all it has */
  function nights(v, most) {
    const out = [];
    for (const e of v.list.slice(0, most)) {
      if (!out.length || out[out.length - 1].night !== e.night) out.push({ night: e.night, count: v.list.filter(x => x.night === e.night).length, list: [] });
      out[out.length - 1].list.push(e);
    }
    return out;
  }

  /* The decisions of the list by night, in the parts of a night, and in those by task: what several summaries of one task decided stands under its name once.
     A decision's `id` is its summary's with its place in it, whatever a search left out. What is only proposed stands apart from what is decided */
  function shelves(v) {
    const out = [];
    for (const e of v.list) {
      let g = out[out.length - 1];
      if (!g || g.night !== e.night) out.push(g = { key: 'n:' + e.night, night: e.night, count: 0, drafted: 0, money: 0, parts: [] });
      const r = rank(e);
      let p = g.parts[g.parts.length - 1];
      if (!p || p.rank !== r) g.parts.push(p = { key: `p:${e.night}:${r}`, rank: r, name: RANK[r], count: 0, drafted: 0, tasks: [], of: new Map() });
      const name = `${e.story || e.id}|${!!e.draft}`;
      let t = p.of.get(name);
      if (!t) { p.of.set(name, t = { key: `t:${e.night}:${r}:${name}`, story: e.story, name: inShort(e), draft: !!e.draft, at: e.at, items: [] }); p.tasks.push(t); }
      const has = v.words.length ? holds(e, v.words, v.titles) : null, n = e.draft ? 'drafted' : 'count';
      e.took.forEach((text, i) => { if (!has || has(text)) t.items.push({ id: `${e.id}.${i}`, text }); });
      p[n] += e.texts.length;
      g[n] += e.texts.length;
      if (!r && !e.draft) g.money += e.texts.length;
    }
    for (const g of out) for (const p of g.parts) delete p.of;
    return out;
  }
  const amount = g => [(g.count || !g.drafted) && some(g.count, 'decision'), g.drafted && some(g.drafted, 'proposal')].filter(Boolean).join(' and ');
  /* what a folded night says */
  const holding = (g, is) => amount(g) + (g.money && g.parts.length > 1 && !is ? `, money or access: ${g.money}` : '');

  /* how many of `n` are shown where `most` may be: a rest of one is no rest */
  const fit = (n, most) => n <= most + 1 ? n : most;
  /* What stands unfolded at first: from the newest night down, part by part, some of each task, until `lines` decisions are in sight. Of each such task: how many it shows.
     Light work stays a row where its night has other work too, so that it does not stand before what decides about money the night before.
     `every`: it was asked for, light work too; `whole`: so were these very decisions, and a task shows more than its first */
  function unfolded(groups, lines, every, whole) {
    const out = {};
    let left = lines;
    for (const g of groups) {
      if (left <= 0) break;
      out[g.key] = true;
      for (const p of g.parts) for (const t of p.tasks) {
        if (left <= 0 || (p.rank === 2 && g.parts.length > 1 && !every)) break;
        const n = fit(t.items.length, whole ? Math.max(left, LEAST) : LEAST);
        out[p.key] = true;
        out[t.key] = n;
        left -= n;
      }
    }
    return out;
  }

  /* a bar in words */
  function told(v, b) {
    const name = v.unit === 'week' ? `Week of ${date(b.key)}` : `Night of ${weekday(b.key)} ${date(b.key)}`;
    const now = going(v.now), open = v.unit === 'week' ? now >= b.key && now < plus(b.key, 7) : now === b.key;
    return `${name}: ${some(b.count, WORD[v.what])}${open ? ', so far' : ''}.`;
  }

  /* the log's own words, begun with a capital; a name ("run.sh", "xhigh-2") stays as it is written */
  const begun = text => /^[a-z]+(?= |[,:;]\s)/.test(text) ? big(text) : text;

  /* a chat's name in the list: its heading has said that these are other chats, so the title's own remark on that is left out */
  const inShort = e => begun(e.beside ? e.name.replace(/\s*\([^()]*\bnot an? [A-Z]\w+ task\)/, '') || e.name : e.name);

  /* what an entry is about, and which question a later summary closed, both by the plan's title where it has one */
  const TASK = /^[A-Z][A-Z0-9]*-\d+[A-Z]?$/;       // "Manual chat (account a)" is no task, and many a chat is called so
  const by = (e, titles) => e.asks.then.name === e.story && TASK.test(e.story) ? 'this task' : titles && titles[e.asks.then.name] ? `${quoted(titles, e.asks.then.name)} (${e.asks.then.name})` : e.asks.then.name;

  /* a question in one row: the first thing asked, whole, and how many more. A lead ("three choices at its top:") and a remark in brackets
     ask nothing, so the row does not spend its words on them; all of it stands beside the page. `optional`: the row says so by a mark of its own */
  function asking(items, optional) {
    const asks = items.filter(t => !/^[^?]*:$/.test(t) && !/^\([^()]*\)\.?$/.test(t)), list = asks.length ? asks : items;
    const first = (optional ? list[0].replace(/^optional[:,]\s+/i, '') : list[0]).replace(/^[^?:]*\b(?:choices?|questions?)\b[^?:]*:\s+(?=[^?]*\?)/i, ''), end = first.search(/\?(?=\s|$)/);
    return begun(end > 0 ? first.slice(0, end + 1) : first) + (list.length > 1 ? ` ·\u00a0and\u00a0${list.length - 1}\u00a0more` : '');
  }

  /* the highest bar in words; null: nothing to draw */
  function most(v) {
    const top = Math.max(0, ...v.bars.map(b => b.count)), ties = v.bars.filter(b => b.count === top);
    if (!top) return null;
    const [name, rest] = told(v, ties[0]).split(': ');
    return `The most: ${some(top, WORD[v.what])}, ${ties.length > 1 ? `on ${ties.length} ${v.unit}s` : name[0].toLowerCase() + name.slice(1) + (/so far/.test(rest) ? ', so far' : '')}.`;
  }

  /* A decision in one line, and what is left for the press: `says`, and `why`, the rest of it (null: the line is all of it). It ends where the reason begins: a colon,
     "because", ", as", ", since", ", so"; or with its first sentence. A few words before a colon are a label ("Left as limits:"), which alone says nothing. What follows a
     sentence can be another decision or a condition: `more` says so. A sentence that takes back the first ("It now …", "But …") is not cut off from it. Where no such place comes in
     time the text stands whole if two lines hold it, else it is broken off with "…" (`broken`), and `why` is the whole text. `asks`: it asks the owner to say something */
  const ENDS = /: (?=\S)|; |\. (?=["“`(A-Z\d])|,? because |, (?:as|since|so) /g;
  const NEXT = /; |\. (?=["“`(A-Z\d])/, BACK = /^(?:It now|But|Only|Except|Not)\b/, ASKS = /\b(?:say if|tell me if|your call|(?:needs|waits? for) your (?:word|OK))\b/i, RULE = /\bstanding rule\b/i, LEFT = /\b(?:not built|left)\b/i;
  const open = text => (text.match(/\(/g) || []).length > (text.match(/\)/g) || []).length || (text.match(/`/g) || []).length % 2 === 1 || (text.match(/"/g) || []).length % 2 === 1 || (text.match(/“/g) || []).length > (text.match(/”/g) || []).length;
  function gist(text) {
    const t = begun(text), bare = t.replace(/([^.])\.$/, '$1'), asks = ASKS.test(t) && !RULE.test(t), whole = { says: bare, why: null, more: false, broken: false, asks };
    if (t.length <= WHOLE) return whole;
    for (const m of t.matchAll(ENDS)) {
      const says = t.slice(0, m.index), colon = m[0][0] === ':', sentence = /^[;.]/.test(m[0]);
      if (m.index > LINE) break;
      if (says.split(' ').length < (colon ? 6 : 3) || open(says)) continue;
      const rest = t.slice(m.index).replace(/^[\s,;:.]+/, '');
      if (sentence && BACK.test(big(rest))) break;
      return { says, why: big(rest), more: sentence || (colon ? LEFT.test(says) : /: (?=\S)/.test(rest)) || NEXT.test(rest), broken: false, asks };
    }
    if (bare.length <= TWO) return whole;
    return { says: t.slice(0, LINE + 1).replace(/[\s,;:.(]*\s\S*$/, '') + '…', why: t, more: false, broken: true, asks };
  }

  /* one decision by its address; null: there is none such */
  function pick(v, id) {
    const at = id.lastIndexOf('.'), e = v.every.find(x => x.id === id.slice(0, at)), i = Number(id.slice(at + 1));
    return e && Number.isInteger(i) && e.took[i] !== undefined ? { e, i, text: e.took[i] } : null;
  }
  /* what stands on its own screen; `by`: who wrote it and which kind of work, in words */
  function one(v, id, by) {
    const { e, text } = pick(v, id), { says, why, broken, asks } = gist(text), n = e.took.length - 1, title = v.titles[e.story];
    return {
      badge: ['', e.draft ? 'Proposal' : 'Decision'], title: broken ? why : says, long: broken, now: (!broken && why) || (text.length <= WHOLE ? 'That is all that was written about it.' : ''), wants: asks && 'Asks you', quiet: broken || !why,
      facts: [title ? `${title} (${e.story})` : begun(e.name), e.step, moment(e.at), ...by].filter(Boolean).join(' · '),
      next: e.remark ? big(e.remark) + '.' : rank(e) ? '' : 'It belongs to work that touches money or access.', asks: false, steps: [],
      parts: [
        { id: 'beside', name: 'Decided with it', says: n ? `${n} more in the same summary` : 'Nothing else in that summary', empty: !n },
        e.asks ? { id: 'asks', name: 'What it asked you', says: STATE[e.asks.state] + (e.asks.optional ? ', optional' : '') } : { id: 'asks', name: 'What it asked you', says: asks ? 'Only in the decision above' : 'Nothing', empty: true },
        { id: 'summary', name: 'The whole summary', says: 'What the session wrote at its end' },
      ],
    };
  }

  /* the text in pieces, each with whether it was looked for */
  function marked(text, q) {
    const words = Array.isArray(q) ? q : wordsOf(q);
    if (!words.length) return [[text, false]];
    const any = new RegExp('(' + [...words].sort((a, b) => b.length - a.length).map(w => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')).join('|') + ')', 'gi');
    return text.split(any).map((part, i) => [part, i % 2 === 1]).filter(([part]) => part);
  }

  function became(e, titles) {
    const { state, then } = e.asks;
    if (state === 'open' || state === 'beside') return null;
    return state === 'old' ? 'No answer on record.' : `${state === 'again' ? 'Asked again' : then.named ? 'Settled' : 'Not asked again'} by ${by(e, titles)}, ${moment(then.at)}.`;
  }

  const api = { view, nights, shelves, unfolded, fit, amount, holding, gist, pick, one, inShort, asking, big, told, most, begun, marked, became, moment, weekday, STATES, STATE, LEAST };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.DecisionLogic = api;
})(this);
