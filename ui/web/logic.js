/* The Tonight page's sums: night.py's JSON in, what the page says out. No DOM here, so the tests
   run it in node. The rules are in ../RULES.md; change both together. */
(function (root) {
  'use strict';
  const BUDGET = 200;          // the context budget, in thousands of tokens
  const SLOTS = 15;            // points of a small chart
  const NUM = ['No', 'One', 'Two', 'Three', 'Four', 'Five', 'Six', 'Seven', 'Eight', 'Nine', 'Ten', 'Eleven', 'Twelve'];
  const num = n => NUM[n] || String(n);
  const REOPENS = ['back', 'failed', 'you'];
  const DAYS = ['Sun', 'Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat'];
  const FIGURE = { ctx: 'peak', cost: 'cost', tools: 'tools' };
  const GROUPS = ['work', 'result', 'model'];
  // always offered; others ("running", "not recorded") only when the night has one
  const ALWAYS = { work: ['build', 'review', 'care'], result: ['done', 'you', 'failed', 'back', 'handed'], model: ['opus', 'sonnet'] };

  const OLD = 60;              // minutes without a reading before the page says so: it is read every 30
  const HOUR_LEAST = 60;       // the chosen hours span at least this many minutes
  const dollars = v => '$' + v.toFixed(2);

  /* "18:00" is minute 0 */
  const hm = m => {
    const t = ((Math.round(m) + 18 * 60) % 1440 + 1440) % 1440;
    return String(t / 60 | 0).padStart(2, '0') + ':' + String(t % 60).padStart(2, '0');
  };
  const dur = m => {
    m = Math.round(m);
    const h = m / 60 | 0, r = m % 60;
    return h ? (r ? h + 'h ' + r + 'm' : h + 'h') : r + 'm';
  };

  /* "Thu 01:55", in IST */
  const clock = text => {
    const t = new Date(Date.parse(text) + 330 * 60000);
    return { day: DAYS[t.getUTCDay()], time: t.toISOString().slice(11, 16) };
  };

  /* what the chart draws for a session: a bar, a hollow one while it runs, or nothing at all.
     A figure that was not recorded is never drawn as if it were small. */
  const barOf = (s, measure) => {
    const value = s[FIGURE[measure]];
    return value != null ? { kind: 'value', value } : { kind: s.result === 'running' ? 'running' : 'none', value: null };
  };

  function session(s, now, span) {
    const clip = m => Math.max(0, Math.min(span, m));
    const calls = s.context || [];
    // no end recorded: a running one ends now, any other at its last call
    const end = s.end != null ? s.end : s.result === 'running' ? now : calls.length ? calls[calls.length - 1][0] : s.start;
    const t0 = clip(s.start), t1 = Math.max(t0, clip(end));
    return {
      id: s.id, story: s.story || null, step: s.step || null, work: s.work || 'unknown',
      model: s.model || 'unknown', result: s.result, finished: !!s.finished, note: s.note || null, ends: s.ends || null, asks: s.asks || null,
      t0, t1, minutes: t1 - t0,                          // inside the night: what is drawn and added up
      endAt: end, ran: Math.max(0, end - s.start),       // as it was: what is said
      paused: s.paused || 0, worked: Math.max(0, end - s.start - (s.paused || 0)),       // of that, waiting for the usage limit, and the rest
      cost: s.cost_usd == null ? null : s.cost_usd,
      peak: s.peak_context == null ? null : Math.round(s.peak_context / 1000),
      top: s.peak_context == null ? null : s.peak_context / 1000,   // unrounded, for "over the budget"
      did: s.done_items || [], toOpus: !!s.to_opus,
      tools: s.tool_calls == null ? null : s.tool_calls,
      context: calls.map(([m, size]) => [m, size / 1000]),
    };
  }

  /* A task is finished if a session finished it and none after that sent it back, failed or asked. */
  function isFinished(list) {
    let done = false;
    for (const s of list) {
      if (s.finished) done = true;
      else if (REOPENS.includes(s.result)) done = false;
    }
    return done;
  }

  /* "11h 2m, 9h 56m of it paused": how long a session was open */
  const ranFor = s => dur(s.ran) + (s.paused ? `, ${dur(s.paused)} of it paused` : '');

  /* what is left of a stretch of time when the pauses for the usage limit are taken out: nobody worked in those */
  function without(from, to, pauses) {
    let left = [{ from, to }];
    for (const p of pauses) left = left.flatMap(x => p.end <= x.from || p.start >= x.to ? [x]
      : [{ from: x.from, to: p.start }, { from: p.end, to: x.to }].filter(y => y.to > y.from));
    return left;
  }
  const istDay = at => new Date(Date.parse(at) + 19800000).toISOString().slice(0, 10);
  const length = parts => parts.reduce((a, p) => a + p.to - p.from, 0);

  function union(sessions) {
    let total = 0, upto = 0;
    for (const s of [...sessions].sort((a, b) => a.from - b.from)) {
      total += Math.max(0, s.to - Math.max(s.from, upto));
      upto = Math.max(upto, s.to);
    }
    return total;
  }

  /* what the viewer chose, with every part filled in */
  function filterOf(chosen, span) {
    const c = chosen || {};
    const a = Math.max(0, Math.min(span, c.a || 0));
    const b = Math.max(a, Math.min(span, c.b == null ? span : c.b));
    const f = { work: c.work || [], result: c.result || [], model: c.model || [], story: c.story || null,
      q: (c.q || '').trim().toLowerCase(), a, b, narrowed: a > 0 || b < span };
    f.on = !!(f.work.length || f.result.length || f.model.length || f.story || f.q || f.narrowed);
    return f;
  }

  /* did it run inside the chosen hours? One that took under a minute counts where it began. */
  const inHours = (s, f) => !f.narrowed || (s.t0 < f.b && (s.t1 > f.a || (s.t1 === s.t0 && s.t0 >= f.a)));

  function matches(s, f, skip) {
    for (const g of GROUPS) if (g !== skip && f[g].length && !f[g].includes(s[g])) return false;
    if (f.story && s.story !== f.story) return false;
    if (f.q && !`${s.story || ''} ${s.step || ''} ${s.note || ''}`.toLowerCase().includes(f.q)) return false;
    return inHours(s, f);
  }

  /* A session as it falls inside the chosen hours, with the parts of it that were work. One that the hours cut counts its share of the
     cost and the tool calls by the time it worked (the log holds only its totals), and the highest context seen inside. One that did
     nothing but wait has them where it began. */
  function cut(s, f, pauses) {
    const from = Math.max(s.t0, f.a), to = Math.max(from, Math.min(s.t1, f.b));
    const parts = without(from, to, pauses), whole = length(without(s.t0, s.t1, pauses)), minutes = length(parts);
    const share = !f.narrowed || !s.minutes ? 1 : whole ? minutes / whole : s.t0 >= f.a && s.t0 < f.b ? 1 : 0;
    if (share >= 1) return { ...s, from, to, parts, minutes, part: false };
    const inside = s.context.filter(([m]) => m >= f.a && m <= f.b).map(c => c[1]);
    const top = s.top == null || !inside.length ? null : Math.max(...inside);
    return { ...s, from, to, parts, part: true, minutes, wholeCost: s.cost,
      cost: s.cost == null ? null : s.cost * share,
      tools: s.tools == null ? null : Math.round(s.tools * share),
      top, peak: top == null ? null : Math.round(top) };
  }

  /* what a session's cost reads as; one the hours cut says its share and the whole */
  const costText = s => s.cost == null ? null : s.part ? `${dollars(s.cost)} of ${dollars(s.wholeCost)}` : dollars(s.cost);

  /* one end of the hours moved to a minute: still inside the night and an hour from the other.
     `b` null means "to the end of the night". */
  function hours(f, which, to, span) {
    let a = f.a || 0, b = f.b == null ? span : f.b;
    if (which === 'a') a = Math.max(0, Math.min(to, b - HOUR_LEAST));
    else b = Math.min(span, Math.max(to, a + HOUR_LEAST));
    return { a, b: b >= span ? null : b };
  }

  /* the session before or after the open one, among those in view; round at the ends */
  function step(v, id, k) {
    const list = [...v.sessions].sort((a, b) => a.t0 - b.t0);
    if (!list.length) return id;
    const at = list.findIndex(s => s.id === id);
    if (at >= 0) return list[(at + k + list.length) % list.length].id;
    const open = v.all.find(s => s.id === id), t = open ? open.t0 : 0;   // the open one is filtered out
    const next = k > 0 ? list.find(s => s.t0 > t) || list[0]
      : [...list].reverse().find(s => s.t0 < t) || list[list.length - 1];
    return next.id;
  }

  function filteredHeadline(v) {
    const n = v.sessions.length, t = v.tasks, done = v.finished;
    if (!n) return 'Nothing matches. Loosen a filter to see the night again.';
    const head = `${num(n)} session${n === 1 ? '' : 's'} in view.`;
    if (!t) return head;
    const by = v.going ? ' so far' : ' by morning';
    const all = num(t).toLowerCase();
    const tail = t === 1 ? (done ? `The task finished${by}.` : 'The task is not finished.')
      : done === t ? `${t === 2 ? 'Both' : 'All ' + all} tasks finished${by}.`
        : done ? `${num(done)} of ${all} tasks finished${by}.`
          : `None of the ${all} tasks finished${by}.`;
    return `${head} ${tail}`;
  }

  const plural = (n, word) => `${n.toLocaleString('en-US')} ${word}${n === 1 ? '' : 's'}`;

  /* how far out a task is, as its receipt has it; null: not on record */
  const reachOf = t => t.live === 'seen' ? 'Seen live' : t.live === 'failed' ? 'Live check failed' : t.live === 'repaired' ? 'Repaired since' : t.push === 'pushed' ? 'Out'
    : ['waits', 'part', 'branch'].includes(t.push) ? 'Not out yet' : null;

  /* the same for a task that this night left unfinished: what it reached came later, and "Out" alone would say that unfinished work went out */
  const LATER = { Out: 'Finished since, out', 'Seen live': 'Finished since, seen live', 'Live check failed': 'Finished since, live check failed', 'Repaired since': 'Finished and repaired since', 'Not out yet': 'Finished since, not out yet' };
  const sinceOf = t => t.done ? LATER[reachOf(t)] || 'Finished since' : 'Not finished yet' + (['pushed', 'part'].includes(t.push) ? ', part of it is out' : '');

  /* "Finished" is not "out": how many of the finished tasks are still to come to the live app. One that never runs there is not missed.
     null: there is nothing to say, or not of all of them */
  function outLine(done, tasks, commits) {
    const all = done.length, due = done.filter(i => tasks[i] && tasks[i].live !== 'unneeded' && reachOf(tasks[i]));
    const missing = due.filter(i => reachOf(tasks[i]) === 'Not out yet').length;
    if (!due.length || !missing && due.length < all) return null;
    if (!missing) return all === 1 ? 'It went out.' : all === 2 ? 'Both went out.' : `All ${num(all).toLowerCase()} went out.`;
    const of = num(all).toLowerCase();
    return (missing < all ? `${num(missing)} of the ${of} ${missing > 1 ? 'are' : 'is'} not in the live app yet.` : all === 1 ? 'It is not in the live app yet.'
      : `${all === 2 ? 'Neither' : 'None'} of the ${of} is in the live app yet.`) + (commits ? ` ${plural(commits, 'commit')} ${commits > 1 ? 'wait' : 'waits'}.` : '');
  }

  /* all that waits for the owner, whichever night it is from: the tasks and live checks as Tasks counts them, the questions as Decisions does */
  function stillOpen({ words, checks, recent }) {
    const plan = [words && `${plural(words, 'task')} ${words > 1 ? 'wait' : 'waits'} for your word`, checks && `${plural(checks, 'live check')} ${checks > 1 ? 'need' : 'needs'} you`].filter(Boolean).join(', ');
    return plan || recent ? { plan: plan || null, recent: recent ? plural(recent, 'recent question') : null, tasks: words + checks } : null;
  }

  /* the same for the headline, where "nothing" would be untrue while a task waits for their word. Of the live checks only those due within seven
     days (around.py): a sentence that is the same every morning is not read any more */
  function stillSays({ words, due }, now) {
    const say = (n, word) => `${num(n)} ${word}${n > 1 ? 's' : ''}`, today = istDay(now), away = due && Math.round((Date.parse(due.by) - Date.parse(today)) / 864e5);
    const day = due && new Date(due.by).toLocaleDateString('en-GB', { weekday: 'long', timeZone: 'UTC' }), one = due && due.count === 1;
    const check = due && `${say(due.count, 'live check')} ${away < 0 ? (one ? 'is past its day' : 'are past their day')
      : `${one ? 'is' : 'are'} due ${away === 0 ? 'today' : (one ? '' : 'by ') + (away === 1 ? 'tomorrow' : away === 7 ? 'next ' + day : one ? 'on ' + day : day)}`}`;
    const word = words && `${say(words, 'task')} ${words > 1 ? 'wait' : 'waits'} for your word`;
    return word && check ? `${word}, ${check[0].toLowerCase()}${check.slice(1)}.` : word || check ? `${word || check}.` : 'Nothing is due in the next seven days.';
  }

  /* "accepted if tonight's full suite passes", once it went out: nothing goes out before every test has passed */
  const met = (ends, t) => ends && t && t.push === 'pushed' ? ends.replace(/,? (?:if|once|when) [^,;]*\b(?:suite|tests?)\b[^,;]*$|, (?:the )?(?:full )?suite (?:is )?running$/i, '') : ends;

  /* questions of other sessions have no place on this page: then "nothing" is said of the autopilot only */
  const calm = v => v.open && v.open.words + v.open.checks ? (v.night === v.tonight ? stillSays(v.open, v.now) : `${v.elsewhere ? 'The autopilot' : 'It'} left no question open.`)
    : v.elsewhere ? 'The autopilot asks nothing new.' : 'Nothing new needs you.';

  const questionsSay = v => { const one = v.questions.length === 1; return v.tonight && v.night < v.tonight ? `question${one ? ' has' : 's have'} no answer on record` : `new question${one ? ' waits' : 's wait'} for you`; };

  function headline(v) {
    if (v.notBegun) return 'This night has not begun.';
    if (v.filtered && v.all.length) return filteredHeadline(v);
    const so = v.going ? ' so far' : '';
    const first = !v.sessions.length ? (v.going ? 'Nothing has run yet tonight.' : 'Nothing ran this night.')
      : v.finished ? `${num(v.finished)} task${v.finished === 1 ? '' : 's'} finished${so}.`
        : v.tasks ? `No task finished${so}.`
          : `${num(v.sessions.length)} session${v.sessions.length === 1 ? '' : 's'} ran${so}.`;
    const x = v.failed.length, q = v.questions.length;
    const failed = x ? `${num(x)} session${x === 1 ? '' : 's'} failed` : '';
    // "new": only questions asked on this night are counted. On an earlier night they are not new, and may be long over
    const asked = q ? `${num(q).toLowerCase()} ${questionsSay(v)}` : '';
    const second = x && q ? `${failed} and ${asked}.`
      : q ? `${asked[0].toUpperCase()}${asked.slice(1)}.`
        : x ? `${failed}. ${calm(v)}`
          : calm(v);
    return `${first} ${second}`;
  }

  function view(data, chosen) {
    const span = data.minutes;
    const read = Math.round((Date.parse(data.now) - Date.parse(data.from)) / 60000);
    const going = read >= 0 && read < span;
    const elapsed = going ? read : span;
    const around = data.around || { tasks: {}, commits: null, open: null };
    const all = data.sessions.map(s => session(s, Math.max(0, Math.min(span, read)), span)).map(s => ({ ...s, ends: met(s.ends, around.tasks[s.story]) }));
    const f = filterOf(chosen, span);
    const sessions = all.filter(s => matches(s, f)).map(s => cut(s, f, data.limits));
    // the chart draws every session of the hours, and fades the ones the filter leaves out
    const bars = all.filter(s => inHours(s, f)).map(s => ({ ...cut(s, f, data.limits), hit: matches(s, f) }));

    // a task is judged on all its sessions of the night, whichever of them are in view
    const byTask = new Map();
    for (const s of all) if (s.story) {
      if (!byTask.has(s.story)) byTask.set(s.story, []);
      byTask.get(s.story).push(s);
    }
    // the plan has the last word on "finished": a session filed under a task may have done another job, and ended well
    const isDone = id => isFinished(byTask.get(id)) && !(around.tasks[id] && around.tasks[id].done === false);
    const seen = [...new Set(sessions.map(s => s.story).filter(Boolean))];
    const tasks = seen.length, finished = seen.filter(story => isDone(story)).length;

    // "Needs you" and "Failed" come first, whatever the filter
    const questions = [...data.needs_you].sort((a, b) => b.asked_at.localeCompare(a.asked_at));
    const failed = all.filter(s => s.result === 'failed').sort((a, b) => b.t0 - a.t0);
    const runningAll = all.filter(s => s.result === 'running').length;
    const running = sessions.filter(s => s.result === 'running').length;
    const cost = sessions.reduce((a, s) => a + (s.cost || 0), 0);
    const uncosted = sessions.filter(s => s.cost == null && s.result !== 'running').length;
    const peaks = sessions.filter(s => s.peak != null).map(s => s.peak);
    const highest = peaks.length ? Math.max(...peaks) : null;
    // past the budget in tokens, not in the rounded thousands
    const over = sessions.filter(s => s.top > BUDGET).length;
    const busy = union(sessions.flatMap(s => s.parts));
    const hours = Math.max(0, Math.min(f.b, elapsed) - f.a);      // of the chosen hours, those gone
    // how long the autopilot waited for the usage limit: in all these hours, or, when only some sessions are looked at, while those were open
    const among = f.q || f.story || GROUPS.some(g => f[g].length) ? sessions : [{ from: f.a, to: f.a + hours }];
    const paused = union(data.limits.flatMap(p => among.map(s => ({ from: Math.max(p.start, s.from), to: Math.min(p.end, s.to) })).filter(x => x.to > x.from)));
    const reviews = sessions.filter(s => s.work === 'review' && (s.result === 'done' || s.result === 'back'));
    const accepted = reviews.filter(s => s.result === 'done').length;

    const slot = i => f.a + i * (f.b - f.a) / (SLOTS - 1);
    // each session's cost spread evenly over the time it worked: it stands still in a pause
    const costLine = Array.from({ length: SLOTS }, (_, i) => sessions.reduce((a, s) => {
      const share = s.minutes ? s.parts.reduce((t, p) => t + Math.max(0, Math.min(slot(i), p.to) - p.from), 0) / s.minutes : (slot(i) >= s.from ? 1 : 0);
      return a + (s.cost || 0) * share;
    }, 0));
    const half = (f.b - f.a) / (SLOTS - 1) / 2;
    const contextLine = Array.from({ length: SLOTS }, (_, i) => Math.max(0, ...sessions.flatMap(s =>
      s.context.filter(([m]) => m >= slot(i) - half && m < slot(i) + half && (!f.narrowed || (m >= f.a && m <= f.b))).map(c => c[1]))));

    const facets = {};
    for (const g of GROUPS) {
      const keys = [...new Set([...ALWAYS[g], ...all.map(s => s[g]), ...f[g]])];
      facets[g] = keys.map(key => ({ key, on: f[g].includes(key), count: all.filter(s => s[g] === key && matches(s, f, g)).length }));
    }

    const told = Object.entries(around.tasks), done = seen.filter(story => isDone(story)).sort();
    const v = {
      open: around.open, still: around.open && stillOpen(around.open), out: outLine(done, around.tasks, around.commits),
      titles: { ...around.names, ...Object.fromEntries(told.filter(([id, t]) => t.title && t.title !== id).map(([id, t]) => [id, t.title])) },
      reach: Object.fromEntries(told.map(([id, t]) => [id, !byTask.has(id) || isDone(id) ? reachOf(t) : sinceOf(t)]).filter(([, r]) => r)),
      elsewhere: data.elsewhere || 0, now: data.now,
      night: data.night, tonight: data.tonight || null, earlier: data.earlier || null,
      // tonight may have no session yet, and must still be one step away from an earlier night
      later: data.later || (data.tonight && data.night < data.tonight ? data.tonight : null),
      span, a: f.a, b: f.b, narrowed: f.narrowed, filtered: f.on,
      going, elapsed, notBegun: read < 0, all, sessions, bars, facets, tasks, finished, questions, failed, running, runningAll, cost, uncosted,
      done,
      notDone: seen.filter(story => !isDone(story)).sort(),
      // where, in minutes of the night, the log was last read: the page marks it while the night runs
      // (a reading from before the night began marks nothing, or the whole chart would be greyed)
      readAt: going && data.collected_at && Date.parse(data.collected_at) >= Date.parse(data.from)
        ? Math.min(read, Math.round((Date.parse(data.collected_at) - Date.parse(data.from)) / 60000)) : null,
      highest, over, busy, paused, reviews: { accepted, judged: reviews.length }, costLine, contextLine,
      rings: {
        finished: tasks ? finished / tasks : null,
        working: hours ? Math.min(1, busy / hours) : null,
        accepted: reviews.length ? accepted / reviews.length : null,
      },
      pushes: data.pushes, limits: data.limits,
    };
    // minutes of this night that no reading has covered: up to now, or, once it is over, counted from the reading too
    const unread = data.collected_at ? Math.round((Date.parse(data.now) - Date.parse(data.collected_at)) / 60000) : 0;
    const whole = data.collected_at && Date.parse(data.collected_at) >= Date.parse(data.from) + span * 60000;
    v.behind = read >= 0 && !whole && unread > OLD ? unread : null;
    v.headline = headline(v);
    // the log is read every half hour, so "running" is said as of that reading
    const read_at = data.collected_at ? clock(data.collected_at) : null;
    const some = n => `${n} session${n === 1 ? '' : 's'}`;
    const now = data.running_now ?? runningAll;          // of the whole log: chats too, and what began by day
    v.runLine = (now ? `${some(now)} running` : 'No session running') + (read_at ? ` at ${read_at.time}` : '');
    const work = `${some(sessions.length)}, ${dur(busy)} of work${paused ? `, ${dur(paused)} paused for the usage limit` : ''}${running ? `, ${running} still running` : ''}`;
    const shared = sessions.some(s => s.part) ? ' A session cut by the hours counts its share by time.' : '';
    v.subLine = (v.filtered && all.length ? (sessions.length ? `${work}, filtered.${shared}` : 'No session matches the filter.')
      : sessions.length ? `${work}.` : 'No session between 18:00 and 08:00.') + (read_at ? ` Log read ${read_at.day} ${read_at.time}.` : '');
    return v;
  }

  /* A label of this width at height y: the right end of the plot, else the left, else nowhere (null).
     `taken` holds the boxes already drawn, each [left, top, right, bottom]. */
  function labelSpot(taken, left, right, y, width) {
    const free = (a, b) => !taken.some(([l, t, r, d]) => l < b && r > a && t < y + 9 && d > y - 9);
    if (free(right - width, right)) return 'right';
    return free(left + 6, left + 6 + width) ? 'left' : null;
  }

  /* Which pushes have room for their count, written right of the arrow. `pushes` holds, from left to
     right, [x of the arrow, width of its count]. */
  const roomFor = pushes => pushes.map(([x, width], i) => i + 1 === pushes.length || pushes[i + 1][0] - x >= width + 14);

  /* How far apart the hours are written under the chart: an even step at which every label has room, so none is
     dropped and no gap looks like another. 24: the space between two, and the shift of the first one inwards. */
  const hoursApart = (length, width, label) => [30, 60, 120, 180, 360, 720].find(step =>
    step >= (length > 500 ? 120 : length > 240 ? 60 : 30) && step / length * width >= label + 24) || 720;

  /* a task inside a sentence: its title in quotes, cut at a word when it is long (the page has it whole elsewhere), or its id when the plan has no title for it */
  const NAME = 60, WHOLE = 70;             // up to this it stays whole: a cut that saves a word is not worth its dots
  const cutName = text => text.length <= WHOLE ? text : text.slice(0, NAME).replace(/[\s,:;.]+\S*$/, '').replace(/[,:;.]$/, '') + ' …';
  const quoted = (titles, id) => titles && titles[id] ? `“${cutName(titles[id])}”` : id;

  const api = { view, cutName, quoted, questionsSay, step, hours, ranFor, costText, barOf, hm, dur, labelSpot, roomFor, hoursApart, BUDGET };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.Logic = api;
})(this);
