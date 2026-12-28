/* The Health page's sums: the JSON of health.py in, what the page says out. No DOM here, so the tests run it in node.
   The rules are in ../RULES.md; change both together. */
(function (root) {
  'use strict';
  const node = typeof module !== 'undefined' && module.exports;
  const S = node ? require('./sessionlogic.js') : root.SessionLogic, L = node ? require('./logic.js') : root.Logic;
  const { dayOf, date } = S, { dur } = L;
  const MIN = 60000, DAY = 86400000, IST = 330 * MIN;
  const SILENT = 5;                        // minutes without a sample; one is taken every minute
  const FULL = .9;                         // of the disk
  const SUITE = 90;                        // minutes: a push's tests that began longer ago do not run any more
  const NAMES = { memory: 'Memory', tasks: 'Processes', disk: 'Disk' };

  const some = (n, word, many) => `${n.toLocaleString('en-US')} ${n === 1 ? word : many || word + 's'}`;
  const num = n => n.toLocaleString('en-US');
  const clock = text => new Date(Date.parse(text) + IST).toISOString().slice(11, 16);
  const short = day => `${['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'][new Date(day + 'T00:00:00Z').getUTCDay()]} ${+day.slice(8)} ${date(day).split(' ')[1].slice(0, 3)}`;
  const and = list => list.length < 2 ? list.join('') : `${list.slice(0, -1).join(', ')} and ${list[list.length - 1]}`;
  const times = n => n === 1 ? 'once' : n === 2 ? 'twice' : `${n} times`;
  /* "13:43", and with its day when that is not today */
  const when = (text, now) => (dayOf(text) === dayOf(now) ? '' : short(dayOf(text)) + ', ') + clock(text);
  const amount = (key, n) => key === 'tasks' ? some(n, 'process', 'processes') : `${num(n)} MB`;

  /* ---------- events ---------- */

  const DID = {                            // in a sentence: "the machine …"
    restart: n => `restarted${n > 1 ? ' ' + times(n) : ''}`, limit: n => `reached its process limit ${times(n)}`, killed: n => `ran out of memory ${times(n)} and a process was ended`, memory: n => `passed its memory warning ${times(n)}`,
    stopped: n => `had a runaway command stopped${n > 1 ? ' ' + times(n) : ''}`, full: n => `came close to its process limit ${times(n)}`, over: n => `went over its memory warning line ${times(n)} (no warning was given)`,
  };
  const TITLE = { restart: 'The machine restarted', limit: 'The process limit was reached', killed: 'A process was ended for want of memory', memory: 'Memory passed the warning line', stopped: 'A runaway command was stopped',
    full: 'Close to the process limit', link: 'The link to the Claude app broke off', over: 'Memory went over the warning line; no warning was given' };
  function text(e, limit) {
    if (e.kind === 'restart') return `${e.gap_s != null ? `${num(e.memory)} MB were in use ${e.gap_s < 90 ? e.gap_s + ' seconds' : dur(Math.round(e.gap_s / 60))} before. ` : ''}The machine’s log does not say why.`;
    if (e.kind === 'memory') return e.memory == null ? '' : `${num(e.memory)} MB in use${e.line ? `; the line was at ${num(e.line)} MB` : ''}.`;
    if (e.kind === 'over') {
      const n = Math.ceil(e.within_s / 60), long = e.monitor != null && e.within_s && n <= 60 ? ` for less than ${n === 1 ? 'a minute' : n + ' minutes'}` : '', it = 'The check that gives warnings', day = e.monitor_day;
      return `${num(e.memory)} MB, over the line of ${num(e.line)} MB${long}. ${e.monitor != null ? e.monitor > e.line ? `${it} saw it too, and gave none.` : `${it} runs once a minute and saw ${num(e.monitor)} MB at most.`
        : day != null && day <= e.line ? `${it} saw ${num(day)} MB at most on that day.` : 'What the check that gives warnings saw then is no longer kept.'} This did not hold the autopilot.`;
    }
    if (e.kind === 'full') return `${e.tasks == null ? 'Many' : num(e.tasks)}${limit ? ` of ${num(limit)}` : ''} processes. ${e.warning ? 'No single command was large enough to stop, and nothing was refused: a warning only.' : 'The box refused to start something, so the autopilot ' + (e.seen ? 'held new work and pushes until this was seen.' : 'holds new work and pushes until this is seen.')}`;
    if (e.kind === 'limit') return `${some(e.refused, 'start')} of a process ${e.refused === 1 ? 'was' : 'were'} refused${e.before ? ' before the log of processes began' : ''}.`;
    if (e.kind === 'stopped') return e.tasks == null ? '' : `The machine had reached ${num(e.tasks)}${limit ? ` of ${num(limit)}` : ''} processes.`;
    if (e.kind === 'link') return 'It is account a’s link.';
    return '';
  }
  /* one after another of the same kind within ten minutes is one row */
  function rows(events, d) {
    const out = [];
    for (const e of events) {
      const last = out[out.length - 1];
      if (last && last.kind === e.kind && e.kind === 'link' && Date.parse(last.at) - Date.parse(e.at) < 10 * MIN) { last.n++; last.title = `${TITLE[e.kind]}, ${times(last.n)}`; last.at = e.at; continue; }
      out.push({ kind: e.kind, at: e.at, before: e.before, n: 1, seen: e.seen, title: TITLE[e.kind], text: text(e, d.tasks && d.tasks.limit), fault: e.kind !== 'link' });
    }
    return out.map(r => ({ ...r, when: r.before ? `${short(dayOf(r.at))}, before ${clock(r.at)}` : when(r.at, d.now) }));
  }
  const GRAVE = ['killed', 'limit', 'stopped', 'restart', 'full', 'memory', 'over'];         // the gravest first
  const MARKS = { memory: ['killed', 'restart', 'memory', 'over'], tasks: ['limit', 'stopped', 'restart', 'full'] };          // a chart has the marks of its own measure
  const PEAK = ', over the warning line; no warning was given';
  const peakOver = (events, top) => events.find(e => e.kind === 'over' && top && e.at === top.at);          // the event is the day's highest: told in one sentence
  const counted = events => GRAVE.map(k => [k, events.filter(e => e.kind === k).length]).filter(([, n]) => n).map(([k, n]) => DID[k](n));

  /* ---------- pushes ---------- */

  const HOW = { out: ['done', 'Went out'], failed: ['failed', 'A test failed'], closed: ['', 'Too late'], held: ['', 'Not started'], refused: ['failed', 'Not sent'], going: ['running', 'Being tested'], none: ['', 'Not recorded'] };
  const WHY = { failed: 'It stayed here, and goes out with a later one.', closed: 'The hours for it ended while the tests ran. It goes out with a later one.', refused: 'The runner could not send it.', going: 'It goes out once all tests have passed.', none: 'How it ended is not in the runner’s log.' };
  /* what has not gone out, and what it waits for: the runner's own newest word. Whether it could go out by now is the Rules page's to say */
  const waits = (w, now) => `${some(w.commits, 'commit')} ${w.commits === 1 ? 'waits' : 'wait'} ${{ code: 'for the next push of code: documents only', tests: 'for the machine: another run of the tests held it',
    hours: 'for the next hours in which the app may go out' }[w.why] || 'to go out'}, as of ${when(w.at, now)}.`;
  function pushed(p, newest, d) {
    const how = p.how || (newest && (Date.parse(d.now) - Date.parse(p.began)) / MIN <= SUITE ? 'going' : 'none');
    const took = p.at && p.at !== p.began ? Math.round((Date.parse(p.at) - Date.parse(p.began)) / MIN) : null;
    const why = p.why && p.why.replace(/;? *(next time|not pushed).*$/, '').replace(/\buncommitted (or untracked )?(changes|files) in the checkout/, 'unfinished files in the work folder');
    return { how, mark: HOW[how], at: p.at || p.began, when: when(p.at || p.began, d.now), sha: p.sha && p.sha.slice(0, 7), commits: p.commits, name: p.commits ? some(p.commits, 'commit') : 'A push',
      took, text: how === 'held' ? why && why[0].toUpperCase() + why.slice(1) + '.' : p.by === 'session' ? 'Sent by a session, not the autopilot.' : WHY[how] || '', left: p.behind ? +(/^\d+/.exec(p.behind) || [0])[0] : 0, deploy: p.deploy || null };
  }

  /* ---------- how far from the edge ---------- */

  /* the last 24 hours in quarters of an hour, the running one last: { from, v } */
  function latest(d, key) {
    const step = d.slot * MIN, end = Math.floor((Date.parse(d.now) + IST) / step), out = [];
    for (let i = end - DAY / step + 1; i <= end; i++) {
      const t = i * step, day = new Date(t).toISOString().slice(0, 10), q = d.quarters[day];
      out.push({ from: new Date(t - IST).toISOString(), v: q ? q[key][Math.round((t % DAY) / step)] : null });
    }
    return out;
  }

  function edges(d) {
    const out = [];
    for (const key of ['memory', 'tasks', 'disk']) {
      const now = d[key];
      if (!now) { out.push({ key, name: NAMES[key], says: 'Not recorded' }); continue; }
      const line = key === 'memory' ? now.warn : key === 'tasks' ? now.act : null;
      const top = now.limit || Math.max(now.used, line || 0) * 1.25;
      const e = { key, name: NAMES[key], used: now.used, limit: now.limit, share: now.used / top, line: line && line < top ? { v: line, share: line / top } : null,
        over: !silence(now, d) && line != null && now.used > line || key === 'disk' && now.used / top > FULL };
      if (key === 'disk') { const gb = n => (n / 1024).toFixed(n < 10240 ? 1 : 0); e.big = gb(now.used); e.of = `of ${gb(now.limit)} GB`; } else {
        e.big = num(now.used);
        e.of = [now.limit && `of ${num(now.limit)}`, key === 'memory' && 'MB'].filter(Boolean).join(' ');
        const high = now.high_24h;
        if (high) e.high = { v: high.v, share: high.v / top, said: `24-hour high: ${num(high.v)}, ${when(high.at, d.now)}` };
        if (key === 'memory' && now.all) { e.all = { v: now.all, share: Math.min(1, now.all / top) }; }
      }
      e.says = `${e.big} ${e.of}`.trim();
      const old = silence(now, d);
      if (old) e.old = `As of ${when(old, d.now)}: nothing newer was read`;
      out.push(e);
    }
    return out;
  }

  /* ---------- one day, or now ---------- */

  /* when its last sample was taken, if that is too long ago for a monitor that reads every minute */
  function silence(read, d) {
    const last = read && read.at, m = last ? (Date.parse(d.now) - Date.parse(last)) / MIN : null;
    return m != null && m > SILENT ? last : null;
  }

  function nowHeadline(d, v) {
    const lost = d.unread.map(u => u.what), quiet = silence(d.memory, d), still = silence(d.tasks, d), sorry = 'so this page cannot say that the machine is all right.';
    if (lost.includes('memory') || lost.includes('events')) return `The machine’s ${lost.includes('memory') && lost.includes('events') ? 'own logs' : lost.includes('memory') ? 'memory log' : 'log of events'} cannot be read, so this page cannot say that it is all right.`;
    const more = v.pausing ? ` The autopilot waits for the usage limit and tries again at ${clock(v.pausing.end)}.` : '';
    if (v.holds.length) {
      const [first] = v.holds;
      return (v.holds.length === 1 ? `The autopilot holds until you have seen this: ${first.title[0].toLowerCase() + first.title.slice(1)}, ${first.when}.` : `The autopilot holds until you have seen ${v.holds.length} events of the machine.`);
    }
    if (quiet) return `The machine’s monitor has been silent since ${when(quiet, d.now)}, so nobody knows whether it is all right.`;
    const near = v.edges.find(e => e.over);
    if (near) return (near.key === 'memory' ? `Memory is past its warning line now: ${near.says}.` : near.key === 'tasks' ? `The machine is close to its process limit now: ${near.says}.` : `The disk is almost full: ${near.says}.`) + more;
    if (!d.memory) return `The log of memory holds no reading, ${sorry}`;
    if (!d.tasks) return `The log of processes ${lost.includes('guard') ? 'cannot be read' : 'holds no reading'}, ${sorry}`;
    if (still) return `The process count has not been read since ${when(still, d.now)}, ${sorry}`;
    if (!d.disk) return `The disk cannot be read, ${sorry}`;
    const recent = counted(d.events.filter(e => Date.parse(d.now) - Date.parse(e.at) < DAY));
    const push = v.pushes[0], stuck = push && ['failed', 'refused'].includes(push.how) ? ' The last push did not go out.' : '';
    return (recent.length ? `The machine is all right now. In the last 24 hours it ${and(recent)}.` : 'The machine is all right.') + (more || stuck);
  }

  function sinceRestart(d) {
    const last = d.events.find(e => e.kind === 'restart');
    return last && { at: last.at, days: Math.floor((Date.parse(d.now) - Date.parse(last.at)) / DAY), hours: Math.floor((Date.parse(d.now) - Date.parse(last.at)) / (60 * MIN)), when: when(last.at, d.now) };
  }

  function view(d, day) {
    const all = d.days.map(x => x.day), today = dayOf(d.now), i = all.indexOf(day);
    const on = text => dayOf(text) === day;
    const pushes = d.pushes.map((p, n) => pushed(p, n === 0, d)), pauses = d.pauses.map(p => {
      const end = p.going ? d.now : p.end;
      return { ...p, minutes: Math.floor(Date.parse(end) / MIN) - Math.floor(Date.parse(p.start) / MIN), when: when(p.start, d.now), again: clock(p.end),
        until: (dayOf(p.end) === dayOf(p.start) ? '' : dayOf(p.end) === today ? 'today, ' : short(dayOf(p.end)) + ', ') + clock(p.end) };
    });
    const v = { day: day || null, now: d.now, today, edges: edges(d), events: rows(d.events, d), pushes, pauses, waiting: d.waiting, restart: sinceRestart(d), counts: Object.fromEntries(Object.keys(TITLE).map(k => [k, d.events.filter(e => e.kind === k).length])),
      holds: rows(d.events.filter(e => !e.seen), d), pausing: pauses.find(p => p.going) || null, unread: d.unread.map(u => u.what) };
    // the first day on which the process limit would have been noticed: the log is replaced every few weeks, its events stay
    v.watched = [d.tasks_from, ...d.events.filter(e => ['limit', 'full', 'stopped'].includes(e.kind)).map(e => e.at)].filter(Boolean).map(dayOf).sort()[0] || null;
    v.read = d.tasks_from ? dayOf(d.tasks_from) : null;           // since when the guard's readings are there, which tell of what the monitor missed
    v.deploys = { of: pushes.filter(p => p.how === 'out').length, known: pushes.filter(p => p.deploy).length, up: pushes.filter(p => p.deploy && p.deploy.good).length };
    if (!day) {
      Object.assign(v, { earlier: all[all.length - 1] || null, later: null, headline: nowHeadline(d, v) });
      const r = v.restart, last = d.memory && d.memory.at;
      v.subLine = [last && (!d.tasks || silence(d.tasks, d) ? `Memory was last read at ${when(last, d.now)}.` : `Last reading ${when(last, d.now)}.`), r && (r.days ? `${some(r.days, 'day')} without a restart.` : `It restarted at ${r.when}.`)].filter(Boolean).join(' ');
      v.series = Object.fromEntries(['memory', 'tasks'].map(key => [key, {
        hours: latest(d, key).map(x => ({ ...x, name: `${when(x.from, d.now)} to ${clock(new Date(Date.parse(x.from) + d.slot * MIN).toISOString())}` })),
        days: spread(d, key),
      }]));
      v.paused = d.days.filter(x => x.paused != null).map(x => ({ day: x.day, v: x.paused, name: x.day === today ? 'Today, so far' : short(x.day), n: d.pauses.filter(p => dayOf(p.start) === x.day).length }));
      return v;
    }
    v.earlier = i > 0 ? all[i - 1] : i < 0 && all.length && day > all[all.length - 1] ? all[all.length - 1] : null;
    v.later = i >= 0 && i < all.length - 1 ? all[i + 1] : null;
    v.one = i >= 0 ? d.days[i] : null;
    v.events = rows(d.events.filter(e => on(e.at)), d);
    v.pushes = pushes.filter(p => on(p.at));
    v.pauses = pauses.filter(p => on(p.start) || on(p.going ? d.now : p.end) && Date.parse(p.end) > Date.parse(day + 'T00:00:00+05:30'));
    v.series = Object.fromEntries(['memory', 'tasks'].map(key => [key, { hours: d.quarters[day] ? d.quarters[day][key].map((x, n) => {
      const at = m => `${String(Math.floor(m / 60) % 24).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`;
      return { v: x, name: `${at(n * d.slot)} to ${at((n + 1) * d.slot)}` };
    }) : [] }]));
    const own = d.events.filter(e => on(e.at)), title = day === today ? 'Today' : short(day), did = counted(own);
    // the day's highest was kept, its own reading was not: the chart is empty at that time
    v.gone = Object.fromEntries(['memory', 'tasks'].map(key => { const top = v.one && v.one[key], q = d.quarters[day]; return [key, !!top && (!q || q[key][Math.floor((Date.parse(top.at) - Date.parse(day + 'T00:00:00+05:30')) / (d.slot * MIN))] == null)]; }));
    v.over = v.one && peakOver(own, v.one.memory) ? PEAK : '';
    v.warned = (own.find(e => e.line) || { line: null }).line;           // the warning line that held on that day, where its event says it
    if (!v.one) { v.headline = `No log of the machine reaches ${date(day)}.`; v.subLine = ''; return v; }
    const known = v.one.restarts != null, out = v.pushes.filter(p => p.how === 'out').length;
    v.headline = did.length ? `${title}: the machine ${and(did)}.` : v.unread.includes('events') ? `${title}: the log of the machine’s events cannot be read.`
      : known ? `${title}: no trouble of the machine on record${v.unread.includes('guard') ? ', but the log of processes cannot be read' : !v.watched || day < v.watched ? '; the log of processes does not reach this day' : ''}.` : `${title}: the log of the machine’s events begins later.`;
    v.subLine = [v.one.paused ? `The usage limit held the autopilot for ${dur(v.one.paused)}.` : '', out ? `${some(out, 'push', 'pushes')} went out.` : ''].filter(Boolean).join(' ');
    return v;
  }

  /* the highest of each day, from the first day that has one */
  function spread(d, key) {
    const from = d.days.findIndex(x => x[key]);
    if (from < 0) return [];
    return d.days.slice(from).map(x => {
      const own = d.events.filter(e => e.kind !== 'link' && dayOf(e.at) === x.day), one = key === 'memory' && peakOver(own, x.memory), is = x.day === dayOf(d.now);
      const also = GRAVE.map(k => [k, own.filter(e => e.kind === k && e !== one)]).filter(([, l]) => l.length).map(([k, l]) => `${TITLE[k][0].toLowerCase() + TITLE[k].slice(1)} (${l.length > 1 ? times(l.length) : l[0].before ? 'before ' + clock(l[0].at) : clock(l[0].at)})`);
      return { day: x.day, v: x[key] ? x[key].peak : null, at: x[key] && x[key].at, by: x[key] ? x[key].by : [], name: is ? 'Today, so far' : short(x.day), on: is ? 'today' : `on ${short(x.day)}`,
        over: one ? PEAK : '', marks: own.map(e => e.kind).filter(k => MARKS[key].includes(k)).sort((a, b) => GRAVE.indexOf(a) - GRAVE.indexOf(b)), also: also.length ? `Also that day: ${and(also)}.` : '' };
    });
  }

  const api = { view, waits, amount, and, clock, short, some, num, times, when, dur, TITLE, NAMES };
  if (node) module.exports = api;
  else root.HealthLogic = api;
})(this);
