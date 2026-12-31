/* The Tasks page's sums: the JSON of plan.py in, what the page says out. No DOM here, so the tests run it in node.
   The rules are in ../RULES.md; change both together. */
(function (root) {
  'use strict';
  const D = typeof module !== 'undefined' && module.exports ? require('./decisionlogic.js') : root.DecisionLogic;
  const { weekday, begun } = D;
  const DAY = 86400000, IST = 330 * 60000;
  const GROUPS = ['prio', 'lane'];
  const SOON = 7;                          // days
  const KINDS = ['you', 'date', 'turn', 'run', 'task', 'stuck', 'said', 'later'];        // what a task can wait for, in the order it is shown
  const SCOPES = { paused: 'Paused', stretch: 'Stretch', removed: 'Dropped' };
  const WAITS = { you: 'Waits for your word', later: 'You put it off', date: 'Waits for its day', past: 'Marked as blocked', turn: 'Waits for its turn', run: 'Waits for a background run',
    task: 'Waits for another task', stuck: 'Waits for one set aside', said: 'Marked as blocked' };
  const HAND = { in_progress: 'In progress', changes_requested: 'Sent back, being reworked', review_required: 'Waits for its fresh review' };
  const PLACE = { doing: 'plan', next: 'plan', waits: 'plan', aside: 'aside', done: 'done' };

  const dayOf = text => new Date(Date.parse(text) + IST).toISOString().slice(0, 10);
  const clock = text => new Date(Date.parse(text) + IST).toISOString().slice(11, 16);
  const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
  /* "Thu 11 Mar", with its year when that is not this one */
  const dayName = (day, now) => `${weekday(day)} ${+day.slice(8)} ${MONTHS[day.slice(5, 7) - 1]}` + (now && day.slice(0, 4) !== now.slice(0, 4) ? ' ' + day.slice(0, 4) : '');
  const and = list => list.length < 2 ? list.join('') : `${list.slice(0, -1).join(', ')} and ${list[list.length - 1]}`;
  const some = (n, word) => `${n.toLocaleString('en-US')} ${word}${n === 1 ? '' : 's'}`;
  const wordsOf = q => (q || '').trim().toLowerCase().split(/\s+/).filter(Boolean);

  const STATUS = { in_progress: 'in progress', review_required: 'waiting for its review', changes_requested: 'sent back' };
  /* the file's own words without the marks of code, and a status as this page calls it */
  const plain = text => (text || '').replace(/`/g, '').replace(/(?<![\w/])(in_progress|review_required|changes_requested)(?![\w/])/g, w => STATUS[w]);

  /* a line of the record without the name and the run it opens with, which the page says already */
  const gist = (text, id) => {
    const m = text.startsWith(id + ' ') && text.slice(id.length).match(/^[^:(]{0,40}\(autopilot [^)]*\): (?=\S)/);
    return begun(plain(m ? text.slice(id.length + m[0].length) : text));
  };

  const scopeName = scope => SCOPES[scope] || 'Not planned';
  const stateName = t => t.state === 'doing' ? HAND[t.status] || HAND.in_progress : t.state === 'next' ? 'Can start now' : t.state === 'done' ? 'Done'
    : t.state === 'aside' ? scopeName(t.scope) : t.why ? WAITS[t.why.kind] : 'Waits';
  const TO_COME = 'Live check to come';
  const live = status => ({ verified: 'Seen working live', passed: 'Seen working live', failed: 'Live check failed', not_started: TO_COME })[status]
    || (/^pending/.test(status || '') ? TO_COME : null);

  /* why a task waits, in a sentence */
  function why(t, all, now) {
    const of = all instanceof Map ? all : new Map(all.map(t => [t.id, t]));
    const { kind, until } = t.why, today = dayOf(now);
    const day = until && dayName(dayOf(until), today), at = until && clock(until);
    if (kind === 'date') return `Held until ${day}${at === '00:00' ? '' : ' ' + at}.`;
    if (kind === 'past') return `Its day has come (${day}${at === '00:00' ? '' : ' ' + at}), but it is still marked as blocked.`;
    if (kind === 'run') return `A background run is still going; it is looked at again on ${day} ${at}.`;
    if (kind === 'turn') return `Comes after ${and(t.after)}, while ${t.after.length > 1 ? 'one of them' : 'that'} can run.`;
    if (kind === 'stuck') return `Needs ${and(t.needs.map(i => { const n = of.get(i); return `${i}${!n ? ' (not in the file)' : n.state === 'aside' ? ` (${scopeName(n.scope).toLowerCase()})` : ''}`; }))}.`;
    if (kind === 'task') {
      const n = t.needs.length === 1 && of.get(t.needs[0]);
      return `Needs ${and(t.needs)}${n && n.state === 'next' ? ', which can start now' : n && n.state === 'doing' ? ', which is in progress' : ''}.`;
    }
    return t.reason ? begun(plain(t.reason)) : 'It is marked as blocked, with no reason recorded.';
  }

  /* All that has to come before a task, the first to come first: said when its own reason names only a part of it. */
  function way(all, id) {
    const of = all instanceof Map ? all : new Map(all.map(t => [t.id, t])), before = i => { const t = of.get(i); return t && t.state === 'waits' ? [...t.needs, ...t.after] : []; };
    const seen = new Set([id]), list = [];
    const walk = i => { for (const n of before(i)) if (!seen.has(n)) { seen.add(n); walk(n); list.push(n); } };
    walk(id);
    if (list.length <= new Set(before(id)).size) return null;
    const is = i => { const t = of.get(i), said = !t ? 'not in the file' : t.state === 'waits' && ['task', 'turn', 'stuck'].includes(t.why.kind) ? '' : stateName(t); return said ? `${i} (${said[0].toLowerCase()}${said.slice(1)})` : i; };
    return `Before it, in this order: ${and(list.map(is))}.`;
  }

  /* The line beside the rows of one root: `up` it comes from the row above, `down` it goes on below; `past` are the lines further out
     that go by this row, and `set` that it hangs from the nearest of them. */
  function drawn(rows) {
    const goes = (i, level) => {
      const n = rows.slice(i + 1).find(r => r.level <= level || (r.level === level + 1 && r.set));
      return !!n && (n.level === level ? !n.set : n.level === level + 1);
    };
    return rows.map((r, i) => ({ ...r, up: !r.first && !r.set, down: goes(i, r.level), past: [...Array(r.level).keys()].filter(l => goes(i, l)) }));
  }

  /* What waits, each under what it waits for. The way with the most behind it goes straight on; the others are set in, before it. */
  function hang(waiting, of, now, checks, filtered) {
    // what the sentence does not say: a set day's reason, the note on a place in the order, the check that is still to come
    const more = (t, first) => {
      const check = t.why.kind === 'said' && checks.find(c => c.task === t.id);
      const text = t.why.kind === 'date' ? t.reason : t.why.kind === 'turn' && first ? t.note : check ? `Its live check ${check.id} is still to be made.` : null;
      return text ? begun(plain(text)) : null;
    };
    const kids = new Map(), inside = new Set(waiting.map(t => t.id)), roots = [];
    for (const t of waiting) {
      if (t.under && inside.has(t.under)) kids.set(t.under, [...(kids.get(t.under) || []), t]); else roots.push(t);
    }
    const groups = new Map();
    const walk = (t, level, above, rows, set) => {
      const all = [...t.needs, ...t.after], shown = [...above, t.id];
      // a need that the line above it does not show; the first of a line says all of them in its sentence
      rows.push({ task: t, level, first: !above.length, set: !!set, why: why(t, of, now), more: more(t, !above.length), way: filtered && !above.length ? way(of, t.id) : null, also: above.length ? all.filter(i => !above.includes(i)) : [] });
      const mine = kids.get(t.id) || [], most = Math.max(...mine.map(k => k.behind));
      const on = mine.filter(k => k.behind === most).length === 1 ? mine.find(k => k.behind === most) : null;
      for (const k of mine) if (k !== on) walk(k, level + 1, shown, rows, true);
      if (on) walk(on, level, shown, rows);
    };
    for (const t of roots) {
      const kind = t.why.kind === 'past' ? 'date' : t.why.kind;
      if (!groups.has(kind)) groups.set(kind, []);
      const rows = [];
      walk(t, 0, [], rows);
      groups.get(kind).push(...drawn(rows));
    }
    return KINDS.filter(k => groups.has(k)).map(kind => { const rows = groups.get(kind), own = rows.filter(r => (r.task.why.kind === 'past' ? 'date' : r.task.why.kind) === kind).length, tail = rows.length - own;
      return { kind, rows, own, first: rows[0].task.title + (own > 1 ? `, and ${own - 1} more` : '') + (tail ? `; ${tail} ${tail > 1 ? 'wait' : 'waits'} behind ${own > 1 ? 'them' : 'it'}` : '') }; });
  }

  function headline(v, f, all) {
    if (!all.length) return 'The planning file holds no task.';
    if (f.on) {
      if (f.story && !f.words.length && !f.prio.length && !f.lane.length) {
        const t = all.find(t => t.id === f.story);
        if (!t) return `“${f.story}” is not in the planning file.`;
        const said = { doing: 'is in progress', next: v.expected === t.id ? 'should come next' : 'can start now', aside: 'was set aside', done: 'is done' }[t.state];
        return `${t.id} ${said || (t.why.kind === 'you' ? 'waits for your word' : 'waits')}.`;
      }
      const { plan, aside, done } = v.counts;
      const more = [aside && `${aside} that ${aside > 1 ? 'were' : 'was'} set aside`, done && `${done} that ${done > 1 ? 'are' : 'is'} done`].filter(Boolean);
      if (!plan && !more.length) return 'Nothing matches. Change the search or the filter to see the tasks again.';
      if (!plan) return `No open task matches, but ${and(more)}.`;
      return `${some(plan, 'open task')} ${plan > 1 ? 'match' : 'matches'}` + (more.length === 1 ? `, and ${more[0]}.` : more.length ? `, ${and(more)}.` : '.');
    }
    const doing = v.doing.length, next = v.next.length, n = v.waiting, tasks = v.yours.length, checks = v.checks.yours.length;
    const need = `${some(checks, 'live check')} ${checks > 1 ? 'need' : 'needs'} you`, word = `${tasks} ${tasks > 1 ? 'wait' : 'waits'} for your word`;
    const yours = tasks && checks ? ` ${word}, and ${need}.` : tasks ? ` ${word}.` : checks ? ` ${need}.` : ' Nothing needs you.';
    if (!doing && !next && !n) return 'Every planned task is done.' + (checks ? yours : '');
    if (!doing && !next) return `Nothing is in progress and nothing can start now. ${some(n, 'task')} ${n > 1 ? 'wait' : 'waits'}${!tasks ? '' : n === 1 ? ' for your word' : `, ${tasks} of them for your word`}.` + (checks ? ` ${need[0].toUpperCase() + need.slice(1)}.` : '');
    if (!doing) return `Nothing is in progress, and ${some(next, 'task')} can start.` + yours;
    return `${some(doing, 'task')} ${doing > 1 ? 'are' : 'is'} in progress` + (next ? ` and ${next} can start.` : '. Nothing else can start now.') + yours;
  }

  /* `what`: the list on screen, 'plan', 'aside' or 'done' */
  function view(data, chosen, what) {
    const c = chosen || {}, f = { story: c.story || null, words: wordsOf(c.q) };
    for (const g of GROUPS) f[g] = c[g] || [];
    f.on = !!(f.story || f.words.length || GROUPS.some(g => f[g].length));
    const all = data.tasks.map(t => ({ ...t, title: plain(t.title), prio: t.priority || 'unknown', lane: t.lane || 'unknown' })), of = new Map(all.map(t => [t.id, t]));
    // a check whose last day is over is not "to come"
    for (const t of all) {
      const past = data.checks.filter(k => k.task === t.id && k.last && k.last < dayOf(data.now)).map(k => k.last).sort()[0];
      const card = t.card && of.get(t.card);        // the card that took it over, done and seen working: no alarm any more
      t.repaired = !!card && card.state === 'done' && ['verified', 'passed'].includes(card.live);
      t.live_says = t.repaired ? `Live check failed, then repaired by ${t.card}` : live(t.live) === TO_COME && past ? `Live check not made by its last day, ${dayName(past, dayOf(data.now))}` : live(t.live);
    }
    const broken = t => t.state === 'done' && t.live === 'failed' && !t.repaired;
    const text = t => [t.id, t.title, t.reason, t.note].join(' ').toLowerCase();
    const fits = (t, skip) => GROUPS.every(g => g === skip || !f[g].length || f[g].includes(t[g])) && (!f.story || t.id === f.story)
      && (!f.words.length || f.words.every(w => text(t).includes(w)));
    const seen = all.filter(t => fits(t)), at = place => seen.filter(t => PLACE[t.state] === place);
    const expected = data.next ? data.next.id : null, today = dayOf(data.now);

    const facets = {};
    for (const g of GROUPS) {
      const pool = all.filter(t => PLACE[t.state] === what), there = new Set([...pool.map(t => t[g]), ...f[g]]);
      const keys = g === 'lane' ? ['decision', 'light', 'unknown'].filter(k => there.has(k)) : [...there].sort((a, b) => (a === 'unknown') - (b === 'unknown') || (a < b ? -1 : 1));
      facets[g] = keys.map(key => ({ key, on: f[g].includes(key), count: pool.filter(t => fits(t, g) && t[g] === key).length }));
    }

    const next = seen.filter(t => t.state === 'next'), waiting = seen.filter(t => t.state === 'waits');
    const v = {
      now: data.now, what, all, facets, filtered: f.on, narrowed: false, words: f.words, said: data.said, expected, named: !!data.next && data.next.named,
      active: data.active || null, doing: [...seen.filter(t => t.state === 'doing' && t.id === data.active), ...seen.filter(t => t.state === 'doing' && t.id !== data.active)], next, comes: next.find(t => t.id === expected) || null, others: next.filter(t => t.id !== expected),
      waiting: waiting.length, groups: hang(waiting, of, data.now, data.checks, f.on),
      failed: all.filter(broken), failedHere: seen.filter(broken).length, repaired: all.filter(t => t.state === 'done' && t.repaired),         // follows no filter either
      yours: all.filter(t => t.state === 'waits' && t.why.kind === 'you'),       // follows no filter: it is said on every view
      open: at('plan'), done: [...at('done').filter(broken), ...at('done').filter(t => !broken(t))],
      aside: [...new Set([...Object.keys(SCOPES), ...at('aside').map(t => t.scope)])].map(s => ({ name: scopeName(s), tasks: at('aside').filter(t => t.scope === s) })).filter(g => g.tasks.length),
      counts: Object.fromEntries(['plan', 'aside', 'done'].map(p => [p, at(p).length])),
    };
    const known = data.checks.map(k => {
      const left = k.last && (Date.parse(k.last) - Date.parse(today)) / DAY, when = !k.last ? 'none' : left < 0 ? 'past' : left <= SOON ? 'soon' : 'later';
      return { ...k, known: of.has(k.task), title: of.has(k.task) ? of.get(k.task).title : plain(k.check || k.task), when, says: !k.last ? (k.timed ? 'No fixed last day' : 'No last day recorded') : `Last day ${left < 0 ? 'was ' : ''}${dayName(k.last, today)}` };
    });
    // the owner's own follow no filter either; the others stand by their last day
    const list = known.filter(k => !k.yours && (of.has(k.task) ? fits(of.get(k.task)) : !f.on)), when = (...keys) => list.filter(k => keys.includes(k.when));
    v.checks = { yours: known.filter(k => k.yours), count: list.length,
      groups: [{ key: 'past', list: when('past') }, { key: 'soon', list: when('soon') }, { key: 'later', list: when('later', 'none') }].filter(g => g.list.length) };

    // the filter bar's own words
    const WORD = { plan: ['open task', ''], aside: ['task', ' set aside'], done: ['done task', ''] }, n = v.counts[what];
    v.sessions = at(what);
    v.find = 'Task or word';
    v.to = '#lists';
    v.show = n ? `Show ${some(n, WORD[what][0])}${WORD[what][1]}` : what === 'plan' ? 'No open task matches' : 'Nothing matches here';
    v.elsewhere = n ? null : ['plan', 'aside', 'done'].find(p => v.counts[p]) || null;

    v.headline = headline(v, f, all);
    // what was repaired is no alarm by itself, but it is of the same sum: Proof counts it too
    const mended = v.failed.length ? v.repaired.length : 0, bad = v.failed.length + mended, since = mended ? `, ${mended} ${mended > 1 ? 'are' : 'is'} repaired since` : '';
    v.subLine = (bad ? `${some(bad, 'finished task')} failed ${bad > 1 ? 'their' : 'its'} check in the live app${since}. ` : '') + (all.length ? `${some(all.length, 'task')}. ` : '') + `Planning file changed ${weekday(dayOf(data.changed_at))} ${clock(data.changed_at)}.` + (data.branch ? ` It is the copy of the branch ${data.branch}: main cannot be read.` : '');
    return v;
  }

  /* the words of a task that waits for the owner, with "(done)" after each task they name that is: the file's words do not say it, its list does */
  function with_done(text, all, id) {
    const done = new Set(all.filter(t => t.id !== id && t.state === 'done').map(t => t.id));
    return text.replace(/(?<![\w-])[A-Z][A-Z\d]*(?:-[A-Z\d]+)*-\d+(?![\w]|-\w|\.\w)/g, name => done.has(name) ? name + ' (done)' : name);
  }

  /* How far those in progress are. The file marks only what waits for its review or was sent back; what is built and waits for its tests it calls
     "in progress" too, and says so in no field. So nothing is summed: each row quotes its newest summary (`ends`), and the list says whose words they are. [what is marked, in few words or null; the whole] */
  function stages(doing) {
    const of = status => doing.filter(t => t.status === status).length, review = of('review_required'), back = of('changes_requested'), left = doing.length - review - back;
    const marked = [review && `${review} ${review > 1 ? 'wait for their' : 'waits for its'} fresh review`, back && `${back} ${back > 1 ? 'were' : 'was'} sent back`].filter(Boolean).join(', ') || null;
    const unsaid = doing.some(t => t.ends) ? 'how far each is stands under it, in the words of its newest summary: the planning file has no field for it.' : `the planning file does not say ${left > 1 ? 'which are built and wait' : 'whether it is built and waits'} for tests or a review.`;
    return [marked, [marked && marked + '.', left && (marked && !doing.some(t => t.ends) ? `Of the other ${left > 1 ? left : 'one'} ${unsaid}` : unsaid[0].toUpperCase() + unsaid.slice(1))].filter(Boolean).join(' ')];
  }

  /* how far a task is, as its newest summary's title ends; that it is in progress the page says already */
  const how = text => begun(plain(text.replace(/^in[ _]progress[,;:]\s+/i, '')));

  const api = { view, stages, how, clock, with_done, why, way, plain, gist, stateName, scopeName, live, dayName, dayOf, some, and };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.TaskLogic = api;
})(this);
