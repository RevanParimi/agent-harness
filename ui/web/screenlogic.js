/* What one thing's own screen says at once and behind each press: the rows of plan.json, task.json and receipt.json in, words out. No DOM here,
   so the tests run it in node. The rules are in ../RULES.md; change both together. */
(function (root) {
  'use strict';
  const node = typeof module !== 'undefined' && module.exports;
  const T = node ? require('./tasklogic.js') : root.TaskLogic, P = node ? require('./prooflogic.js') : root.ProofLogic;
  const S = node ? require('./sessionlogic.js') : root.SessionLogic, D = node ? require('./decisionlogic.js') : root.DecisionLogic;
  const { plain, some, dayName, dayOf } = T, { begun } = D;
  const FIRST = 24;                        // words of a reason that stand there at once
  const HAND = ['in_progress', 'changes_requested', 'review_required'];

  /* the first sentence, or the first words of a long one */
  function first(text) {
    const all = begun(plain(text)).trim(), m = all.match(/^[\s\S]*?[.!?](?=\s+[A-Z“"'\d(]|$)/), one = m ? m[0] : all, words = one.split(/\s+/);
    return words.length <= FIRST ? one : words.slice(0, FIRST).join(' ').replace(/[\s,;:.]+$/, '') + '…';
  }
  const ends = text => /[.!?…]$/.test(text) ? text : text + '.';
  const low = text => text[0].toLowerCase() + text.slice(1);
  const begunIs = t => t.state === 'done' || HAND.includes(t.status);

  /* its receipt in a sentence, with what was done about a live check that failed */
  const trust = r => r && !r.error ? P.says(r) + (r.checks.live.state === 'failed' ? ' ' + P.followed(r) : '') : '';

  /* [where it stands, what it waits for or what comes next] */
  function stands(t, d, r, v) {
    const today = dayOf(v.now), check = d && d.checks.find(c => c.yours), left = d && d.checks.find(c => !c.yours);
    const asked = check && `Your check: ${first(check.check || 'what to look at is not recorded.')}`;
    if (t.state === 'waits') {
      const { kind, until } = t.why, why = T.why(t, v.all, v.now), reason = t.reason ? first(t.reason) : '';
      if (kind === 'run') return ['A background run is still going.', asked || `It is looked at again on ${dayName(dayOf(until), today)} ${T.clock(until)}.`];
      if (kind === 'you') return ['It waits for your word.', reason];
      if (kind === 'later') return ['You put it off.', asked || reason];
      if (kind === 'said') return [first(why), asked || ''];
      return [why, asked || reason];
    }
    if (t.state === 'aside') return ['It was set aside, so it is not in the order of work.', asked || (t.reason ? first(t.reason) : '')];
    if (t.state === 'next') return [v.expected === t.id ? 'It should come next.' : 'It can start now.', asked || ''];
    if (t.state === 'doing') {
      const said = t.ends ? `${dayName(dayOf(t.ends.at), today)} ${T.clock(t.ends.at)}: ${ends(first(T.how(t.ends.text)))}`
        : t.latest ? `${dayName(t.latest.date, today)}: ${ends(first(T.gist(t.latest.text, t.id)))}` : 'It is in progress; how far is not recorded.';
      const after = t.status === 'review_required' ? 'What comes now: its fresh review.' : t.status === 'changes_requested' ? 'After that: another fresh review.' : t.lane === 'decision' ? 'After that: its fresh review.' : 'After that: the next push.';
      return [said, asked || after];
    }
    const proof = trust(r) || 'It is done.';
    return [proof, asked || (left && left.last ? `Live check: last day ${left.last < today ? 'was ' : ''}${dayName(left.last, today)}.` : '')];
  }

  /* planned, built, reviewed, pushed, seen live. Of a task that is not finished what is out is "so far", never done. `wait`: its receipt is still being read */
  function steps(t, r, now) {
    const done = t.state === 'done', on = begunIs(t), out = (id, name, level, says = '') => ({ id, name, level, says });
    const AS = { good: 'ok', na: 'na', open: 'to', thin: 'thin', gap: 'gap' };
    const of = (id, name, key) => {
      if (key === 'review' && t.status === 'review_required') return out(id, name, 'is', 'comes now');
      if (key === 'review' && t.status === 'changes_requested') return out(id, name, 'gap', 'sent back');
      if (!on) return key === 'review' && t.lane === 'light' ? out(id, name, 'na', 'not needed') : out(id, name, 'to', 'to come');
      if (!r) return out(id, name, 'wait');
      if (r.error) return out(id, name, 'thin', 'not read');
      const c = r.checks[key], { level, short } = P.cell(key, c, now);
      if (!done && key === 'push' && (c.state === 'pushed' || c.state === 'part')) return out(id, name, 'is', 'so far');
      if (!done && level === 'thin') return out(id, name, 'to', 'to come');
      return out(id, name, AS[level], /^\d/.test(short) ? short : low(short));
    };
    return [t.state === 'aside' ? out('planned', 'Planned', 'na', 'set aside') : out('planned', 'Planned', 'ok'),
      done || t.status === 'review_required' ? out('built', 'Built', 'ok') : t.status === 'changes_requested' ? out('built', 'Built', 'is', 'being reworked') : on ? out('built', 'Built', 'is', 'under way') : out('built', 'Built', 'to', 'to come'),
      of('reviewed', 'Reviewed', 'review'), of('pushed', 'Pushed', 'push'), of('live', 'Seen live', 'live')];
  }

  /* one row for each part: its name, and in a few words what is in it. `empty`: there is nothing to open */
  function parts(t, d, r, v) {
    const row = (id, name, says, empty) => ({ id, name, says: says || 'Reading…', empty: !!empty }), on = begunIs(t), got = r && !r.error && r, lost = r && r.error;
    const out = [];
    if (!d) out.push(row('story', 'Its story'), row('yours', 'Your decisions'));
    else {
      const asked = d.origin || d.reason || d.note || (got && got.criteria.length), made = got && got.made;
      out.push(row('story', 'Its story', asked && made ? 'What was asked and what was done' : made ? 'What was done' : asked ? 'What was asked' : on && !r ? null : 'Nothing recorded', !asked && !made && (!on || r)));
      const n = d.decided.length, asks = (t.why && t.why.kind === 'you' ? 1 : 0) + d.checks.filter(c => c.yours).length;
      out.push(row('yours', 'Your decisions', asks ? `${asks} asked of you${n ? `, ${n} on record` : ''}` : n ? `${n} on record` : 'None recorded', !asks && !n));
    }
    // a live check that is still to come belongs to its proof, also before the task is begun
    const checks = d ? d.checks.filter(c => !c.yours).length : 0, tried = d && d.history.length;        // blocked or put back: it can have been worked on, and only Cost knows its sessions then
    out.push(!d || (on && !r) ? row('proof', 'Its proof') : lost ? row('proof', 'Its proof', lost) : !got ? row('proof', 'Its proof', checks ? 'A live check to come' : tried ? 'No receipt while it is not in hand' : 'Not begun', !checks)
      : row('proof', 'Its proof', { gap: `A gap: ${P.gapsOf(got).join(', and ')}`, doing: 'Not finished yet', whole: 'All on record', thin: 'A thin record', open: 'No gap so far, not all is there yet' }[got.state]));
    out.push(!d || (on && !r) ? row('runs', 'Its sessions and tokens') : lost ? row('runs', 'Its sessions and tokens', lost) : !got ? row('runs', 'Its sessions and tokens', tried ? 'If it had any, on the page Cost' : 'Not begun', !tried)
      : row('runs', 'Its sessions and tokens', got.sessions ? `${some(got.sessions, 'session')}, ${got.tokens == null ? 'tokens not on record' : S.tokens(got.tokens) + ' tokens'}` : 'None in the log', !got.sessions));
    if (!d) return [...out, row('around', 'What waits for it'), row('history', 'Its history')];
    const needs = d.waits_for.length, holds = d.holds.length, more = t.behind - holds, wait = n => `${n} ${n > 1 ? 'wait' : 'waits'} for it`;
    out.push(needs ? row('around', 'Before and after it', `${t.why && t.why.kind === 'turn' ? 'Comes after' : 'Needs'} ${some(needs, 'task')}${holds ? `, ${wait(holds)}` : ''}`)
      : row('around', 'What waits for it', holds ? some(holds, 'task') + (more > 0 ? `, and ${more} more behind ${holds > 1 ? 'them' : 'it'}` : '') : 'Nothing', !holds));
    const h = d.history, day = h.length && h[0].date ? dayName(h[0].date, dayOf(v.now)).replace(/^\w+ /, '') : '';
    out.push(row('history', 'Its history', h.length ? `${h.length} ${h.length > 1 ? 'entries' : 'entry'}${day ? `, ${h.length > 1 ? 'the last ' : ''}on ${day}` : ''}` : 'Nothing recorded', !h.length));
    return out;
  }

  /* `t` a task of the page's view, `d` task.json or null, `r` its receipt, { error } or null, `v` the view */
  function task(t, d, r, v) {
    if (!begunIs(t)) r = null;             // it has no receipt, which is no fault
    const [now, next] = stands(t, d, r, v), asks = t.why && t.why.kind === 'you' || !!d && d.checks.some(c => c.yours);
    const NAME = { decision: 'Decision path', light: 'Light' };
    return { badge: [{ done: 'done', doing: 'running' }[t.state] || (asks ? 'you' : ''), T.stateName(t)], title: plain(t.title), facts: [t.id, t.priority, d && d.points && some(d.points, 'point'), NAME[t.lane], t.state === 'done' && r && !r.error && (r.at ? `finished ${P.date(r.at, v.now)}` : 'no day on record')].filter(Boolean).join(' · '),
      now, next, asks: !!asks, steps: steps(t, r, v.now), parts: parts(t, d, r, v), begun: begunIs(t), trust: trust(r), whole: { reason: t.reason ? begun(plain(t.reason)) : null, how: t.ends ? T.how(t.ends.text) : null } };
  }

  /* the ones before and after it, in the order of the page */
  function beside(order, id) {
    const i = order.indexOf(id);
    return i < 0 ? [null, null] : [order[i - 1] || null, order[i + 1] || null];
  }

  const api = { task, beside, first };
  if (node) module.exports = api;
  else root.ScreenLogic = api;
})(this);
