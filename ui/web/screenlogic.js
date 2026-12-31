/* What one thing's own screen says at once and behind each press: the rows of plan.json, task.json and receipt.json in, words out. No DOM here,
   so the tests run it in node. The rules are in ../RULES.md; change both together. */
(function (root) {
  'use strict';
  const node = typeof module !== 'undefined' && module.exports;
  const T = node ? require('./tasklogic.js') : root.TaskLogic, P = node ? require('./prooflogic.js') : root.ProofLogic;
  const S = node ? require('./sessionlogic.js') : root.SessionLogic, D = node ? require('./decisionlogic.js') : root.DecisionLogic;
  const { plain, some, dayName, dayOf } = T, { begun } = D;
  const FIRST = 24;                        // words of a reason that stand there at once
  const LINE = 10, ASK = 20, SEEN = 36;    // on a card of the page; there of what the owner is asked; and of what a failed check found, in its list
  const HAND = ['in_progress', 'changes_requested', 'review_required'];

  /* the first sentence, or the first words of a long one */
  function first(text, most = FIRST) {
    const all = begun(plain(text)).trim(), m = all.match(/^[\s\S]*?[.!?](?=\s+[A-Z“"'\d(]|$)/), one = m ? m[0] : all, words = one.split(/\s+/);
    return words.length <= most ? one : words.slice(0, most).join(' ').replace(/[\s,;:.]+$/, '') + '…';
  }
  /* a reason as the owner reads it at once: without what stands in brackets (names of files, branches) and without who said it and when */
  const lead = (text, most) => first(plain(text).replace(/^(?:the )?owner,? (?:on )?\d{1,2} [a-z]+(?: \d{4})?(?:(?<=\d):(?=\d\d)|[^:.()]|\([^()]*\))*: */i, '').replace(/\s*\([^()]*\)/g, ''), most);
  const CLOUD = /^(?:the )?owner,? (?:on )?(\d{1,2} [a-z]{3})[a-z]*(?: \d{4})?(?:(?<=\d):(?=\d\d)|[^:.()]|\([^()]*\))*: (?:a|the) [\w ]*cloud session builds/i;
  /* a cut line ends where a part of its sentence does, when five words are left; else not on a word that only leads to the next */
  function whole(text) {
    const part = text.replace(/,[^,]*…$/, '…');
    return !text.endsWith('…') ? text : part !== text && part.split(' ').length >= 5 ? part : text.replace(/(?: (?:the|an?|of|to|and|or|in|on|at|by|for|with|its?|not))+…$/i, '…');
  }
  const unbracketed = text => plain(text).replace(/\s*\([^()]*\)/g, '');
  /* what a live check found: the last entry of its record, and there from the words that say what was missed */
  function seen(text) {
    const last = unbracketed(text.split(' | ').pop().replace(/(\bfailed on [^().]*?) \(([^()]*)\)/i, '$1: $2')), missed = last.match(/(?<=^|[.;] )(?:(?:only|one) [^.;:]*missed\b|missed:)[\s\S]*/i), words = begun(missed ? missed[0] : last).trim().split(/\s+/);
    return words.length <= SEEN ? words.join(' ') : words.slice(0, SEEN).join(' ').replace(/[,;:.]+$/, '') + '…';
  }
  /* a reason can tell first what is done: then the part of it that says what it waits for */
  function because(text) {
    const parts = unbracketed(text).split(/(?<=[.;])\s+/), of = p => p.match(/\bwaits? (?:for|on) .*|\bnot before .*|\bno earlier than .*|[A-Z][\w-]* reads [^:]* from [a-z]{3} \d{1,2} [a-z]{3}\w*/i);
    const at = of(parts[0]) ? -1 : parts.findIndex(p => of(p));
    return at < 0 ? text : ends(begun(of(parts[at])[0].replace(/;$/, '')));
  }
  /* the day in the brackets of a question's first sentence, "(the page; the end is 11 Jan)"; one that says when the owner spoke is none */
  function byWhen(text) {
    const inside = (plain(text).match(/^(?:[^.()]|\([^()]*\))*/)[0].match(/\([^()]*\)/g) || []).filter(b => !/^\((?:the )?(?:owner|inbox)\b/i.test(b)).flatMap(b => b.slice(1, -1).split(/[;,]\s*/));
    const day = inside.find(p => /\b(?:ends?|until|by|before|deadline|last|due)\b/i.test(p) && /\b\d{1,2} (?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)/i.test(p));
    return day ? ' ' + ends(begun(day)) : '';
  }
  /* one line of a card: a text's first sentence up to its semicolon, without what stands in brackets, who said it and when, and in which branch or commit it lies */
  const line = (text, most = LINE) => ends(whole(lead(plain(text).replace(/\s*\([^()]*\)/g, '').replace(/^([^;]+);[\s\S]*$/, '$1')
    .replace(/(?: (?:in its own (?:copy|worktree) )?(?:on|at|in|from|to))? (?:origin\/)?(?:cloud|story)\/[\w.-]*\w/g, '').replace(/ (?=[0-9a-f]*\d)[0-9a-f]{7,40}\b/g, ''), most)));
  const cloudIs = t => t.state === 'waits' && t.why.kind === 'said' && CLOUD.test(t.reason || ''), elsewhere = t => builtIs(t) || cloudIs(t);          // worked on where this log and this copy see nothing of it
  const ends = text => /[.!?…]$/.test(text) ? text : text + '.';
  const low = text => text[0].toLowerCase() + text.slice(1);
  const inHand = t => t.state === 'done' || HAND.includes(t.status);
  /* a blocked task, or one put back, can have been worked on: then its receipt has something of it */
  const begunIs = (t, r) => inHand(t) || !!(r && r.begun);
  const builtIs = t => t.state === 'waits' && /^built\b(?! (?:in part|partly))/i.test(t.reason || '');          // the file's own words; its commits can lie where this copy has none
  /* a line can open with the run that wrote it, "Autopilot 1226-0121-p38 (Opus 5.6): "; what it is about begins after that */
  const bare = text => text.replace(/^autopilot \d{4}-\d{4}(?:-p\d+)?(?: \([^()]*\))?: */i, '');

  /* the newest line of its record that speaks of this task itself: [its day, in a few words], or null */
  function news(history, id, today) {
    for (const h of history) {
      const own = bare(mine(h.text, id).own);
      if (own.startsWith(id)) return `${h.date ? dayName(h.date, today).replace(/^\w+ /, '') + ': ' : ''}${ends(first(T.gist(own, id)))}`;
    }
    return '';
  }

  /* What a line of the record says of this task. The file writes the news of several tasks in one line; one that begins with another task shows
     the sentences that name this one first. { own, whole: null when that is all, about: the task it begins with } */
  function mine(text, id) {
    const all = plain(text), names = new RegExp('(?<![\\w-])' + id.replace(/[-]/g, '\\-') + '(?![\\w]|-\\w)'), said = all.split(/(?<=[.!?;])\s+(?=[A-Z“"'\d(])/);
    const about = bare(all).match(/^[A-Z][A-Z\d]*(?:-[A-Z\d]+)*-\d+(?![\w-])/);
    if (about ? about[0] === id : names.test(said[0])) return { own: all, whole: null, about: null };
    const own = said.filter(s => names.test(s)).join(' ').replace(/[;,]$/, '…');
    return own && own.length < .8 * all.length ? { own, whole: all, about: about && about[0] } : { own: all, whole: null, about: null };
  }

  /* its receipt in a sentence, with what was done about a live check that failed */
  const trust = r => r && !r.error ? P.says(r) + (r.checks.live.state === 'failed' ? ' ' + P.followed(r) : '') : '';

  /* what a finished task has come to, in one sentence: a gap first, for that is the owner's to know; how thin its record is stands with its proof */
  function came(r) {
    if (!r || r.error) return 'It is finished.';
    const { push, live } = r.checks, gaps = P.gapsOf(r);
    if (live.state === 'failed') return 'It is finished, but ' + low(trust(r).replace(/^It has a gap: /, ''));
    if (r.checks.review.state === 'missing' && gaps.length === 1) return 'It is finished, but no fresh review is on record.';
    if (gaps.length) return `It is finished, but ${gaps.join(', and ')}.`;
    if (push.state === 'waits' || push.state === 'part') return `It is finished, but ${push.state === 'part' ? 'a part of it is' : 'it is'} not out yet: that waits for the next push.`;
    if (push.state === 'branch') return 'It is finished, but still on a branch of its own.';
    return live.state === 'seen' || live.state === 'repaired' ? 'It is finished, and was seen working.' : live.state === 'waits' ? 'It is finished and out. It has not been looked at in the live app yet.' : 'It is finished.';
  }
  /* the one task it waits for, by its name */
  function named(t, v) {
    const ids = t.why.kind === 'turn' ? t.after : t.needs, on = ids.length === 1 && v.all.find(x => x.id === ids[0]);
    if (!on || !['turn', 'task'].includes(t.why.kind)) return null;
    const until = on.state === 'waits' && on.why.until, how = on.state === 'next' ? ', which can start now' : on.state === 'doing' ? ', which is in progress' : until ? `, which waits until ${dayName(dayOf(until), dayOf(v.now)).replace(/^\w+ /, '')}` : on.state === 'waits' ? ', which waits too' : '';
    return `It ${t.why.kind === 'turn' ? 'comes after' : 'waits for'} “${plain(on.title)}” (${on.id})${how}.`;
  }

  /* the newest summary says accepted, while the file still waits for the review: which of them is right is not known here */
  const differs = t => t.status === 'review_required' && !!t.ends && /^accepted\b(?! (?:if|once|when|after|as soon))/i.test(T.how(t.ends.text));

  /* [where it stands, what it waits for or what comes next] */
  function stands(t, d, r, v) {
    const today = dayOf(v.now), check = d && d.checks.find(c => c.yours), left = d && d.checks.find(c => !c.yours);
    const ask = check && `Your check: ${first(check.check || 'what to look at is not recorded.')}`;
    if (t.state === 'waits') {
      const { kind, until } = t.why, why = T.why(t, v.all, v.now), reason = t.reason ? lead(t.reason) : '', cloud = t.reason && t.reason.match(CLOUD);
      if (kind === 'run') { return [`A background run is going. Next look: ${dayName(dayOf(until), today)} ${T.clock(until)}.`, ask || news(d ? d.history : [], t.id, today)]; }
      if (kind === 'you') return ['It waits for your word.', T.with_done(reason, v.all, t.id) + byWhen(t.reason)];
      if (kind === 'later') return ['You put it off.', ask || reason];
      if (builtIs(t)) return [/\breview\b/i.test(t.reason) ? 'It is built. Its fresh review comes next.' : 'It is built.', ask || ''];
      if (kind === 'said' && cloud) return [`A cloud session is building it, since ${cloud[1]}.`, ask || ''];
      if (kind === 'said') return [t.reason ? lead(because(t.reason)) : first(why), ask || ''];
      const names = (kind === 'turn' ? t.after : t.needs).every(id => reason.includes(id));      // a reason that only names them again says nothing more
      return [named(t, v) || why, ask || ((kind === 'task' || kind === 'turn') && names ? '' : reason)];
    }
    if (t.state === 'aside') return [t.scope === 'removed' ? 'It was dropped, so it will not be built.' : 'It was set aside, so it is not in the order of work.', ask || (t.reason ? first(t.reason) : '')];
    if (t.state === 'next') return [v.expected === t.id ? 'It should come next.' : 'It can start now.', ask || (v.expected !== t.id ? '' : v.named ? 'The autopilot’s note names it.' : 'It is the first in the planning file that can start.')];
    if (t.state === 'doing') {
      const said = t.ends ? `${dayName(dayOf(t.ends.at), today)} ${T.clock(t.ends.at)}: ${ends(first(T.how(t.ends.text)))}`
        : t.latest ? `${dayName(t.latest.date, today)}: ${ends(first(T.gist(t.latest.text, t.id)))}` : 'It is in progress; how far is not recorded.';
      const after = differs(t) ? 'The planning file still waits for its fresh review.' : t.status === 'review_required' ? 'What comes now: its fresh review.' : t.status === 'changes_requested' ? 'After that: another fresh review.' : t.lane === 'decision' ? 'After that: its fresh review.' : 'After that: the next push.';
      return [said, ask || after];
    }
    return [came(r), ask || (left && left.last ? `Live check: last day ${left.last < today ? 'was ' : ''}${dayName(left.last, today)}.` : '')];
  }

  /* what the owner is asked, in words to them: "Waits for the owner to choose a blue" is "Choose a blue", and by when. A longer line than the others' */
  const asked = text => line(text.replace(/^[^.:]{1,60} (?:is|are) done\. (?=\w+ (?:for|at|on) )/i, '').replace(/\s*\([^()]*\)/g, '')
    .replace(/^waits? for the owner to (?=[a-z])/i, '').replace(/^waits? for the owner['’]s /i, 'your ')
    .replace(/^starts? at the owner['’]s word,? after they have /i, 'your word, after you have ').replace(/^starts? at the owner['’]s /i, 'your '), ASK) + byWhen(text);
  /* the one line of a task's card: what is asked, how far it is, or why it waits; '' when nothing is recorded */
  function card(t, v) {
    if (t.state === 'waits' && t.why.kind === 'run') return `Next look: ${dayName(dayOf(t.why.until), dayOf(v.now))} ${T.clock(t.why.until)}.`;
    if (t.state === 'waits') return ['you', 'later'].includes(t.why.kind) ? asked(t.reason || '') : elsewhere(t) ? stands(t, null, null, v)[0] : t.why.kind === 'said' ? line(because(t.reason || T.why(t, v.all, v.now))) : T.why(t, v.all, v.now);
    if (t.state === 'doing') return t.status !== 'in_progress' ? differs(t) ? 'Its last session says accepted; the plan waits for a review.' : ends(T.stateName(t)) : t.ends ? line(T.how(t.ends.text)) : t.latest ? line(T.gist(t.latest.text, t.id)) : '';
    return t.reason || t.note ? line(t.reason || t.note) : '';
  }

  /* planned, built, reviewed, pushed, seen live. Of a task that is not finished what is out is "so far", never done; one set aside has none to come. `wait`: its receipt is still being read */
  function steps(t, r, now, asks) {
    if (t.state === 'aside') return [];
    const done = t.state === 'done', on = begunIs(t, r), hand = inHand(t), built = builtIs(t), out = (id, name, level, says = '') => ({ id, name, level, says });
    const AS = { good: 'ok', na: 'na', open: 'to', thin: 'thin', gap: 'gap' };
    const of = (id, name, key) => {
      if (key === 'review' && t.status === 'review_required') return out(id, name, 'is', 'comes now');
      if (key === 'review' && t.status === 'changes_requested') return out(id, name, 'gap', 'sent back');
      if (key === 'live' && t.live === 'not_applicable') return out(id, name, 'na', 'not needed');
      if (key === 'review' && !done && asks && t.lane === 'light') return out(id, name, 'to', 'to come');
      if (!r) return out(id, name, 'wait');
      if (key === 'review' && built && !(on && !r.error && ['accepted', 'back'].includes(r.checks.review.state))) return out(id, name, 'is', 'comes next');
      if (!on && !r.error) return key === 'review' && t.lane === 'light' ? out(id, name, 'na', 'not needed') : out(id, name, 'to', 'to come');
      if (r.error) return out(id, name, 'thin', 'not read');
      const c = r.checks[key], { level, short } = P.cell(key, c, now);
      if (!done && key === 'push' && (c.state === 'pushed' || c.state === 'part')) return out(id, name, 'is', `part out${c.at ? ', ' + short : ''}`);
      if (!done && level === 'thin' && key !== 'review') return out(id, name, 'to', 'to come');
      return out(id, name, AS[level], /^\d/.test(short) ? short : low(short));
    };
    return [out('planned', 'Planned', 'ok'),
      done || built || t.status === 'review_required' ? out('built', 'Built', 'ok') : t.status === 'changes_requested' ? out('built', 'Built', 'is', 'being reworked') : hand || cloudIs(t) ? out('built', 'Built', 'is', 'under way') : !r ? out('built', 'Built', 'wait') : r.error ? out('built', 'Built', 'thin', 'not read') : on ? out('built', 'Built', 'is', 'begun') : out('built', 'Built', 'to', 'to come'),
      of('reviewed', 'Reviewed', 'review'), of('pushed', 'Pushed', 'push'), of('live', 'Seen live', 'live')];
  }

  /* one row for each part: its name, and in a few words what is in it. `empty`: there is nothing to open */
  function parts(t, d, r, v) {
    const row = (id, name, says, empty) => ({ id, name, says: says || 'Reading…', empty: !!empty }), on = begunIs(t, r), got = r && !r.error && r, lost = r && r.error;
    const out = [];
    if (!d) out.push(row('story', 'Its story'), row('yours', 'Your decisions'));
    else {
      const card = got && got.criteria.length, made = on && got && got.made, why = d.reason && t.state !== 'done' && !(t.why && t.why.kind === 'you'), from = d.origin || d.note;
      out.push(row('story', 'Its story', !r ? null : card && made ? 'What was asked and what was done' : made ? `What was done${why ? ' and why it waits' : ''}` : card ? `What it ${t.state === 'done' || t.state === 'aside' ? 'had' : 'has'} to do` : why ? `Why it waits${from ? ' and where it came from' : ''}` : from ? 'Where it came from' : 'Nothing recorded', !!r && !card && !made && !why && !from));
      const n = d.decided.length, asks = (t.why && t.why.kind === 'you' ? 1 : 0) + d.checks.filter(c => c.yours).length;
      out.push(row('yours', 'Your decisions', asks ? `${asks} asked of you${n ? `, ${n} on record` : ''}` : n ? `${n} on record` : 'None recorded', !asks && !n));
    }
    // a live check that is still to come belongs to its proof, also before the task is begun
    const checks = d ? d.checks.filter(c => !c.yours).length : 0, none = got && !on;
    out.push(!d || !r ? row('proof', 'Its proof') : lost ? row('proof', 'Its proof', lost) : none ? row('proof', 'Its proof', checks ? 'A live check to come' : elsewhere(t) ? 'Nothing on record here' : 'Not begun', !checks)
      : row('proof', 'Its proof', { gap: `A gap: ${P.gapsOf(got).join(', and ')}`, doing: 'Not finished yet', whole: 'All on record', thin: 'A thin record', open: 'No gap so far, not all is there yet' }[got.state]));
    out.push(!d || !r ? row('runs', 'Its sessions and tokens') : lost ? row('runs', 'Its sessions and tokens', lost) : none ? row('runs', 'Its sessions and tokens', elsewhere(t) ? 'None in the log' : 'Not begun', true)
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
    const fresh = /\bfresh review\b/i.test([t.title, ...(r && r.criteria || [])].join(' '));          // a light task whose own card asks for one
    const [now, next] = stands(t, d, r, v), asks = t.why && t.why.kind === 'you' || !!d && d.checks.some(c => c.yours);
    const NAME = { decision: 'Decision path', light: 'Light' };
    const said = builtIs(t) && /\breview\b/i.test(t.reason) ? 'Waits for its fresh review' : cloudIs(t) ? 'Being built elsewhere' : T.stateName(t);
    return { badge: [{ done: 'done', doing: 'running' }[t.state] || (asks ? 'you' : ''), said], title: plain(t.title), facts: [t.id, t.priority, d && d.points && some(d.points, 'point'), NAME[t.lane], t.state === 'doing' && t.id === v.active && 'the active task', t.state === 'done' && r && !r.error && (r.at ? `finished ${P.date(r.at, v.now)}` : 'no day on record')].filter(Boolean).join(' · '),
      now, next, asks: !!asks, steps: steps(t, r, v.now, fresh), parts: parts(t, d, r, v), begun: begunIs(t, r), hand: inHand(t), trust: trust(r), whole: { reason: t.reason ? begun(plain(t.reason)) : null, how: t.ends ? T.how(t.ends.text) : null } };
  }

  /* the ones before and after it, in the order of the page */
  function beside(order, id) {
    const i = order.indexOf(id);
    return i < 0 ? [null, null] : [order[i - 1] || null, order[i + 1] || null];
  }

  /* those that wait for what waits for it */
  function further(id, all) {
    const over = t => [...t.needs, ...t.after], waits = all.filter(t => t.state === 'waits'), found = new Set([id]);
    for (let n = 0; n !== found.size;) { n = found.size; for (const t of waits) if (over(t).some(i => found.has(i))) found.add(t.id); }
    return waits.filter(t => found.has(t.id) && t.id !== id && !over(t).includes(id));
  }

  const api = { task, card, seen, beside, first, mine, further };
  if (node) module.exports = api;
  else root.ScreenLogic = api;
})(this);
