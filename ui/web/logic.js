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
      model: s.model || 'unknown', result: s.result, finished: !!s.finished, note: s.note || null,
      t0, t1, minutes: t1 - t0,                          // inside the night: what is drawn and added up
      endAt: end, ran: Math.max(0, end - s.start),       // as it was: what is said
      cost: s.cost_usd == null ? null : s.cost_usd,
      peak: s.peak_context == null ? null : Math.round(s.peak_context / 1000),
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

  function union(sessions) {
    let total = 0, upto = 0;
    for (const s of [...sessions].sort((a, b) => a.t0 - b.t0)) {
      total += Math.max(0, s.t1 - Math.max(s.t0, upto));
      upto = Math.max(upto, s.t1);
    }
    return total;
  }

  function headline(v) {
    if (v.notBegun) return 'This night has not begun.';
    const so = v.going ? ' so far' : '';
    const first = !v.sessions.length ? (v.going ? 'Nothing has run yet tonight.' : 'Nothing ran this night.')
      : v.finished ? `${num(v.finished)} task${v.finished === 1 ? '' : 's'} finished${so}.`
        : v.tasks ? `No task finished${so}.`
          : `${num(v.sessions.length)} session${v.sessions.length === 1 ? '' : 's'} ran${so}.`;
    const x = v.failed.length, q = v.questions.length;
    const failed = x ? `${num(x)} session${x === 1 ? '' : 's'} failed` : '';
    // "new": only questions asked on this night are counted
    const asked = q ? `${num(q).toLowerCase()} new question${q === 1 ? ' waits' : 's wait'} for you` : '';
    const second = x && q ? `${failed} and ${asked}.`
      : q ? `${asked[0].toUpperCase()}${asked.slice(1)}.`
        : x ? `${failed}. Nothing new needs you.`
          : 'Nothing new needs you.';
    return `${first} ${second}`;
  }

  function view(data) {
    const span = data.minutes;
    const read = Math.round((Date.parse(data.now) - Date.parse(data.from)) / 60000);
    const going = read >= 0 && read < span;
    const elapsed = going ? read : span;
    const sessions = data.sessions.map(s => session(s, Math.max(0, Math.min(span, read)), span));

    const byTask = new Map();
    for (const s of sessions) if (s.story) {
      if (!byTask.has(s.story)) byTask.set(s.story, []);
      byTask.get(s.story).push(s);
    }
    const tasks = byTask.size, finished = [...byTask.values()].filter(isFinished).length;

    const questions = [...data.needs_you].sort((a, b) => b.asked_at.localeCompare(a.asked_at));
    const failed = sessions.filter(s => s.result === 'failed').sort((a, b) => b.t0 - a.t0);
    const running = sessions.filter(s => s.result === 'running').length;
    const cost = sessions.reduce((a, s) => a + (s.cost || 0), 0);
    const uncosted = sessions.filter(s => s.cost == null && s.result !== 'running').length;
    const peaks = sessions.filter(s => s.peak != null).map(s => s.peak);
    const highest = peaks.length ? Math.max(...peaks) : null;
    // past the budget in tokens, not in the rounded thousands
    const over = data.sessions.filter(s => s.peak_context > BUDGET * 1000).length;
    const busy = union(sessions);
    const reviews = sessions.filter(s => s.work === 'review' && (s.result === 'done' || s.result === 'back'));
    const accepted = reviews.filter(s => s.result === 'done').length;

    const slot = i => i * span / (SLOTS - 1);
    // each session's cost spread evenly over the time it ran
    const costLine = Array.from({ length: SLOTS }, (_, i) => sessions.reduce((a, s) => {
      const share = s.minutes ? Math.max(0, Math.min(slot(i), s.t1) - s.t0) / s.minutes : (slot(i) >= s.t0 ? 1 : 0);
      return a + (s.cost || 0) * share;
    }, 0));
    const half = span / (SLOTS - 1) / 2;
    const contextLine = Array.from({ length: SLOTS }, (_, i) => Math.max(0, ...sessions.flatMap(s =>
      s.context.filter(([m]) => m >= slot(i) - half && m < slot(i) + half).map(c => c[1]))));

    const v = {
      night: data.night, span, going, notBegun: read < 0, sessions, tasks, finished, questions, failed, running, cost, uncosted,
      highest, over, busy, reviews: { accepted, judged: reviews.length }, costLine, contextLine,
      rings: {
        finished: tasks ? finished / tasks : null,
        working: elapsed ? Math.min(1, busy / elapsed) : null,
        accepted: reviews.length ? accepted / reviews.length : null,
      },
      pushes: data.pushes, limits: data.limits,
    };
    v.headline = headline(v);
    // the log is read every half hour, so "running" is said as of that reading
    const read_at = data.collected_at ? clock(data.collected_at) : null;
    const some = n => `${n} session${n === 1 ? '' : 's'}`;
    v.runLine = (running ? `${some(running)} running` : 'No session running') + (read_at ? ` at ${read_at.time}` : '');
    v.subLine = (sessions.length ? `${some(sessions.length)}, ${dur(busy)} of work${running ? `, ${running} still running` : ''}.`
      : 'No session between 18:00 and 08:00.') + (read_at ? ` Log read ${read_at.day} ${read_at.time}.` : '');
    return v;
  }

  const api = { view, barOf, hm, dur, BUDGET };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.Logic = api;
})(this);
