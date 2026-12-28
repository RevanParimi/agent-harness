/* The Alerts page's sums: the JSON of alerts.py in, what the page says out. No DOM here, so the tests run it in node.
   The rules are in ../RULES.md; change both together. */
(function (root) {
  'use strict';
  const T = typeof module !== 'undefined' && module.exports ? require('./tasklogic.js') : root.TaskLogic;
  const { dayName, dayOf, some, and } = T;
  const DAY = 86400000, IST = 330 * 60000;
  const SPAN = 28;                         // days in a strip and in the chart, at most
  const PROVEN = 3;                        // readings without it (alerts.py LATELY)
  const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
  const GROUPS = ['stands', 'lately'];

  /* where a problem stands: its name, and the mark it wears */
  const STANDS = {
    new: ['Not looked at yet', 'gap'], back: ['Came back', 'gap'], open: ['Not fixed', 'gap'], doing: ['Being fixed', 'open'], made: ['Fix not out yet', 'open'],
    out: ['Fix out, not proven', 'open'], fixed: ['Fixed', 'good'], closed: ['Closed without a task', 'thin'], unknown: ['Cannot be told', 'thin'],
  };
  const ALWAYS = ['new', 'open', 'doing', 'out', 'fixed'];                 // the way of a problem: also said when none is there
  const LATELY = { yes: 'In the last 3 readings', no: 'Not in the last 3', unknown: 'Cannot be told' };
  /* the list's own order: what is not fixed and still comes, before what is quiet */
  const LISTS = [
    ['new', 'Nobody has looked at these yet', p => p.state === 'new'],
    ['back', 'Came back', p => p.state === 'back'],
    ['coming', 'Not fixed, and seen in the last 3 readings', p => p.state === 'open' && p.lately === 'yes'],
    ['quiet', 'Not fixed, but not seen lately', p => p.state === 'open' && p.lately === 'no'],
    ['dark', 'Not fixed, and whether it still comes cannot be told', p => p.state === 'open' && p.lately === 'unknown'],
    ['doing', 'Being fixed', p => p.state === 'doing'],
    ['made', 'The fix is made, but not out yet', p => p.state === 'made'],
    ['out', 'The fix is out, but not proven yet', p => p.state === 'out'],
    ['fixed', 'Fixed', p => p.state === 'fixed'],
    ['closed', 'Closed, or not to be told', p => p.state === 'closed' || p.state === 'unknown'],
  ];

  const clock = text => new Date(Date.parse(text) + IST).toISOString().slice(11, 16);
  const long = day => `${+day.slice(8)} ${MONTHS[day.slice(5, 7) - 1]}`;
  const next = day => new Date(Date.parse(day) + DAY).toISOString().slice(0, 10);
  const moment = (text, now) => (dayOf(text) === dayOf(now) ? 'today at ' : dayName(dayOf(text), dayOf(now)) + ' ') + clock(text);
  const list = parts => parts.length < 2 ? parts.join('') : `${parts.slice(0, -1).join(', ')}, and ${parts[parts.length - 1]}`;
  const wordsOf = q => (q || '').toLowerCase().split(/\s+/).filter(Boolean);

  const when = (p, now) => { const last = dayName(p.last, dayOf(now)); const more = p.noted.length;
    return (p.seen.length === 1 ? `Seen in 1 reading: ${last}` : `Seen in ${p.seen.length} readings, the last ${last}`) + (more ? `. ${more === 1 ? 'A session' : 'Sessions'} noted it on ${some(more, 'more day')}` : ''); };

  /* is it fixed, in a sentence or two */
  function says(p, read, now) {
    const f = p.fix, name = day => dayName(day, dayOf(now));
    const newest = !!read.at && dayOf(read.at) === p.last, still = f && f.out && p.seen.includes(f.out);
    const told = p.noted.filter(d => d > p.last).pop();
    const silent = newest ? 'The newest reading saw it.' : p.lately === 'unknown' && p.quiet == null ? 'Whether it still happens cannot be told: only the app’s own list of errors named it, and that list leaves out what was marked once.'
      : !p.quiet ? `It was last seen on ${name(p.last)}.` : `The last ${p.quiet === 1 ? 'reading' : p.quiet + ' readings'} did not see it, ${told ? `but a session noted it on ${name(told)}.` : 'which does not make it fixed.'}`;
    if (p.state === 'new') return 'No session has looked at it yet.' + (read.waiting ? ' It is on the list that waits for the next one.' : '');
    if (p.state === 'unknown') return 'What became of it cannot be told: the record of it cannot be read.';
    if (p.state === 'closed') return 'It was closed on the list of findings, with no task named for it.';
    if (p.state === 'back' && !f) return `It was closed on the list of findings, but ${newest ? 'the newest reading saw it' : `it was seen again on ${name(p.last)}`}.`;
    if (p.state === 'open') {
      const before = !p.before.length ? '' : ` ${['An earlier fix', 'Two fixes', 'Three fixes'][p.before.length - 1] || p.before.length + ' fixes'} (${and(p.before.map(b => b.id))}) did not hold.`;
      return `It is not fixed.${before} ${f ? `The task ${f.id} is to do it, and has not begun.` : 'It stands on the list of findings, with no task of its own.'} ${silent}`;
    }
    if (p.state === 'doing') return `The task ${f.id} is at work on it now.`;
    if (p.state === 'made') return `Its fix (${f.id}) is made, but it has not gone out yet.`;
    const went = f.out && `went out on ${name(f.out)}`, n = f.after;
    const none = n === 1 ? 'the one reading since did not see' : `${n === 2 ? 'neither' : 'none'} of the ${n} readings since saw`;
    if (p.state === 'fixed') return `It is fixed. The fix (${f.id}) ${went}, ${f.live === 'seen' ? 'was seen working in production, ' : ''}and ${none} the fault again.`;
    if (p.state === 'back') {
      const times = f.again.length;
      return `Its fix (${f.id}) ${went || 'is done'}, but ` + (f.live === 'failed' ? 'its check in production failed.' : `it was seen again${times > 1 ? `: ${times} times since, the last` : ''} on ${name(f.again[times - 1])}.`);
    }
    const again = f.again.length, last = again && name(f.again[again - 1]);
    const since = !f.out ? '' : again ? ` It was seen ${again === 1 ? 'once' : `${again} times`} after that, ${again === 1 ? 'on' : 'the last on'} ${last}, and not in the ${p.quiet === 1 ? 'reading' : `${p.quiet} readings`} since.`
      : !n ? (still ? ' That day’s reading still saw it, and there was none since.' : ' There was no reading since.') : ` ${none[0].toUpperCase()}${none.slice(1)} it again.`;
    const live = f.live === 'waits' ? ' Its check in production is still to come.' : f.live === 'unknown' || f.live == null ? ' Whether it works in production is not on record.' : n && n < PROVEN ? ` It is called fixed after ${PROVEN}.` : '';
    return `Its fix (${f.id}) ${went || 'is done, but when it went out is not on record'}.${since}${told && f.out && told > f.out ? ` But a session noted it on ${name(told)}.` : ''}${live}`;
  }

  function headline(all, since) {
    const n = s => all.filter(p => s.includes(p.state)).length, N = all.length, be = k => k === 1 ? 'is' : 'are';
    if (!N) return `Nothing has broken since ${long(since)}.`;
    const lead = `${some(N, 'problem')} since ${long(since)}`, open = n(['open']), bare = all.filter(p => p.state === 'open' && !p.fix).length, fixed = n(['fixed']);
    const unkept = bare && (bare === open ? ` and ${open === 1 ? 'has' : 'have'} no task` : `, ${bare} of them with no task`);
    if (open === N && bare === N) return `${lead}: ${N === 1 ? 'it is not fixed, and has no task' : 'none is fixed, and none has a task'}.`;
    if (open === N) return `${lead}, and ${N === 1 ? 'it is not' : 'none is'} fixed${bare ? `: ${bare} ${bare === 1 ? 'has' : 'have'} no task` : ''}.`;
    if (fixed === N) return `${lead}, and ${N === 1 ? 'it is' : 'all are'} fixed.`;
    if (n(['unknown']) === N) return `${lead}. Whether ${N === 1 ? 'it is' : 'they are'} fixed cannot be told.`;
    const say = [[['new'], k => `${k} nobody has looked at yet`], [['back'], k => `${k} came back`], [['open'], k => `${k} ${be(k)} not fixed${unkept || ''}`], [['doing'], k => `${k} ${be(k)} being fixed`], [['made'], k => `${k} ${k === 1 ? 'has' : 'have'} a fix that is not out yet`],
      [['out'], k => `${k} ${k === 1 ? 'has' : 'have'} a fix not proven yet`], [['fixed'], k => `${k} ${be(k)} fixed`], [['closed'], k => `${k} ${k === 1 ? 'was' : 'were'} closed`], [['unknown'], k => `of ${k} it cannot be told`]];
    return `${lead}: ${list(say.map(([s, words]) => n(s) && words(n(s))).filter(Boolean))}.`;
  }

  /* of what is not fixed: has it a task, and does it still come */
  function openNote(open) {
    const n = open.length, bare = open.filter(p => !p.fix).length, still = open.filter(p => p.lately === 'yes').length;
    if (!n) return null;
    const seen = 'seen lately';
    if (n === 1) return (bare ? 'it has no task, ' : '') + (still ? '' : 'not ') + seen;
    return (!bare ? '' : bare === n ? 'none has a task, ' : `${bare} ${bare === 1 ? 'has' : 'have'} no task, `) + `${still === n ? 'all' : still || 'none'} ${seen}`;
  }

  function warning(read, unread, now) {
    const gone = read.at ? ` What broke after ${moment(read.at, now)} is not here.` : '';
    const lost = ['list', 'plan', 'fixes'].filter(k => unread.includes(k)).map(k => ({ list: 'the list of findings', plan: 'the planning file', fixes: 'the record of what went out' })[k]), names = and(lost);
    if (read.off) return 'The daily reading of production is switched off.' + gone;
    if (read.failed) return 'Production could not be read the last time it was tried.' + gone;
    if (read.late) return (read.at ? 'Today’s reading of production is missing.' : 'No reading of production is on record.') + gone;
    return lost.length ? `${names[0].toUpperCase()}${names.slice(1)} cannot be read, so of some it cannot be told whether they are fixed.` : null;
  }

  /* `chosen` is the app's filter, `day` the one day that is asked for */
  function view(data, chosen, day) {
    const c = chosen || {}, words = wordsOf(c.q), f = Object.fromEntries(GROUPS.map(g => [g, c[g] || []]));
    const read = new Set(data.days.map(d => d.day)), first = data.days.length ? data.days[0].day : null, last = first && data.days[data.days.length - 1].day;
    const span = [];
    for (let d = first; d && d <= last; d = next(d)) span.push(d);
    const shown = span.slice(-SPAN);
    const all = data.problems.map(p => {
      const on = new Set(p.seen), noted = new Set(p.noted), outs = new Set([p.fix, ...p.before].map(f => f && f.out));
      return { ...p, stands: p.state, strip: shown.map(d => ({ day: d, is: on.has(d) ? 'seen' : noted.has(d) ? 'noted' : read.has(d) ? 'not' : 'none', out: outs.has(d) })) };
    });
    const text = new Map(all.map(p => [p, [p.id, p.title, ...p.causes.map(c => c.name), p.fix && p.fix.id, p.fix && p.fix.title, p.entry && p.entry.what, ...(p.entry ? p.entry.notes : [])].join(' ').toLowerCase()]));
    const fits = (p, skip) => GROUPS.every(g => g === skip || !f[g].length || f[g].includes(p[g])) && words.every(w => text.get(p).includes(w)) && (!day || p.seen.includes(day));
    const seen = all.filter(p => fits(p)), pool = day ? all.filter(p => p.seen.includes(day)) : all, on = !!(words.length || GROUPS.some(g => f[g].length));
    const facets = {};
    for (const g of GROUPS) {
      const there = new Set([...pool.map(p => p[g]), ...f[g]]);
      facets[g] = Object.keys(g === 'stands' ? STANDS : LATELY).filter(k => there.has(k)).map(key => ({ key, on: f[g].includes(key), count: pool.filter(p => fits(p, g) && p[g] === key).length, name: (g === 'stands' ? STANDS[key][0] : LATELY[key]) }));
    }
    const often = (a, b) => b.seen.length - a.seen.length || (a.last < b.last ? 1 : a.last > b.last ? -1 : 0);
    const v = {
      now: data.now, all, time: shown, facets, filtered: on, narrowed: false, sessions: seen, find: 'Find a problem', to: '#problems', show: seen.length ? `Show ${some(seen.length, 'problem')}` : 'No problem matches',
      groups: LISTS.map(([key, name, is]) => ({ key, name, list: seen.filter(is).sort(often) })).filter(g => g.list.length).map(g => ({ ...g, level: STANDS[g.list[0].state][1] })),        // the mark it wears in the sum
      parts: Object.keys(STANDS).map(key => ({ key, name: STANDS[key][0], level: STANDS[key][1], on: f.stands.includes(key), sub: key === 'open' ? openNote(all.filter(p => p.state === 'open')) : null, count: all.filter(p => p.state === key).length })).filter(p => p.count || ALWAYS.includes(p.key)),
      bars: shown.map(d => { const here = all.filter(p => (!on || seen.includes(p)) && p.seen.includes(d)), fresh = here.filter(p => p.first === d).length; return { day: d, read: read.has(d), known: here.length - fresh, fresh }; }),
      noise: data.noise.map(x => ({ ...x, strip: shown.map(d => ({ day: d, is: x.seen.includes(d) ? 'seen' : read.has(d) ? 'not' : 'none', out: false })) })),
      warn: warning(data.read, data.unread, data.now),
      earlier: [...read].filter(d => !day || d < day).pop() || null, later: day ? [...read].find(d => d > day) || null : null,
    };
    if (!first) v.headline = 'Production has not been read yet.';
    else if (on) v.headline = seen.length ? `${seen.length} of ${some(pool.length, 'problem')} ${seen.length === 1 ? 'matches' : 'match'}.` : 'No problem matches.';
    else if (day) {
      const fresh = seen.filter(p => p.first === day).length, n = seen.length;
      v.headline = !read.has(day) ? `Production was not read on ${long(day)}.` : !n ? `Nothing was seen on ${long(day)}.`
        : `${some(n, 'problem')} ${n === 1 ? 'was' : 'were'} seen on ${long(day)}, ${!fresh ? (n === 1 ? 'and it was known already' : 'all known already') : fresh === n ? (n === 1 ? 'for the first time' : 'all for the first time') : `${fresh} of them for the first time`}.`;
    } else v.headline = headline(all, first);
    const r = data.read;
    v.subLine = r.at ? `Production was last read ${moment(r.at, data.now)}${r.next ? `, and next ${moment(r.next, data.now)}` : ''}.` : '';
    return v;
  }

  const api = { view, says, when, STANDS, long };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.AlertLogic = api;
})(this);
