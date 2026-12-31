/* The Estimate page's words and choices: what waits and what it would take (estimates.py) in, what the page says out. No DOM here, so the
   tests run it in node. No figure is worked out here but shares and places on a scale. The rules are in ../RULES.md; change both together. */
(function (root) {
  'use strict';
  const node = typeof module !== 'undefined' && module.exports;
  const S = node ? require('./sessionlogic.js') : root.SessionLogic, C = node ? require('./costlogic.js') : root.CostLogic;
  const P = node ? require('./pointlogic.js') : root.PointLogic, R = node ? require('./rulelogic.js') : root.RuleLogic;
  const { cutName } = S, { some, and, sized } = P, { percent } = C, { modelName } = R;
  const JOBS = ['start', 'plan', 'build', 'check', 'fix', 'review'], JOB = P.JOB;
  const DOING = { start: 'starting the sessions', plan: 'planning', build: 'building', check: 'checking', fix: 'fixing', review: 'reviewing' };
  const FEW = 10;                          // cases, or runs that share no story: the estimator's own line
  const UNDER = .9, WIDE = 1.5;            // its pass line (docs/ESTIMATOR.md)
  const AIR = 1.08;                        // of the scale, past the upper end
  const START = { mode: 'waits', stories: null, models: {}, split: null, without: [] };       // stories null: all that wait

  /* ---------- the address holds what is chosen ---------- */

  function parse(search) {
    const p = new URLSearchParams(search), s = { ...START, models: {}, without: [] };
    for (const text of p.getAll('model')) { const [job, model] = text.split(':'); if (JOBS.includes(job) && model) s.models[job] = model; }
    if (p.get('new')) {
      s.mode = 'typed';
      s.split = p.get('split') || null;
      s.without = (p.get('without') || '').split(',').map(Number).filter(n => Number.isInteger(n) && n > 0);
    } else if (p.get('stories')) s.stories = p.get('stories') === 'none' ? [] : p.get('stories').split(',').filter(Boolean);
    return s;
  }
  function address(s) {
    const parts = s.mode === 'typed' ? ['new=1', s.split && 'split=' + encodeURIComponent(s.split), s.split && s.without.length && 'without=' + s.without.join(',')]
      : [s.stories && 'stories=' + (s.stories.map(encodeURIComponent).join(',') || 'none')];
    for (const job of JOBS) if (s.models[job]) parts.push(`model=${job}:${encodeURIComponent(s.models[job])}`);
    const said = parts.filter(Boolean).join('&');
    return 'estimate' + (said ? '?' + said : '');
  }
  const left = (s, split) => split && split.state === 'done' ? split.stories.map((x, i) => i + 1).filter(n => !s.without.includes(n)) : [];
  /* what the server is asked; null: there is nothing to ask yet */
  function question(q, s, split) {
    const p = new URLSearchParams();
    if (s.mode === 'typed') { const n = left(s, split).length; if (!n) return null; p.set('planned', n); }
    else if (!q.queue || !(s.stories || q.queue).length) return null;
    else if (s.stories) p.set('stories', s.stories.join(','));
    for (const job of JOBS) if (s.models[job]) p.append('model', `${job}:${s.models[job]}`);
    const said = p.toString().replace(/%2C/g, ',');
    return 'estimate.json' + (said ? '?' + said : '');
  }

  /* ---------- picking ---------- */

  const picked = (q, s) => s.stories || (q.queue || []).map(x => x.id);
  /* in the order of the lists; all of them is no choice at all */
  function pick(q, s, on) {
    const ids = q.queue.map(x => x.id).filter(id => on.has(id));
    return { ...s, stories: ids.length === q.queue.length ? null : ids };
  }
  function toggle(q, s, id) {
    const on = new Set(picked(q, s));
    if (!on.delete(id)) on.add(id);
    return pick(q, s, on);
  }
  /* a whole list on, or off when it is all on; without a name every list */
  function whole(q, s, where) {
    const on = new Set(picked(q, s)), its = q.queue.filter(x => !where || x.where === where).map(x => x.id), all = its.every(id => on.has(id));
    for (const id of its) if (all) on.delete(id); else on.add(id);
    return pick(q, s, on);
  }
  const without = (s, n) => ({ ...s, without: s.without.includes(n) ? s.without.filter(x => x !== n) : [...s.without, n].sort((a, b) => a - b) });

  /* of a list that is not opened: the first ones, and those picked, unless they are many; `seen` are the ones that stood there already */
  const SOME = 6;
  function shown(stories, seen) {
    const few = stories.filter(x => x.on).length <= SOME;
    return stories.filter((x, i) => i < SOME || (few && x.on) || seen.includes(x.id));
  }

  /* "lane2" is Lane 2; the planning file is the plan */
  const listName = w => w === 'state' ? 'The plan' : (w[0].toUpperCase() + w.slice(1)).replace(/[-_]/g, ' ').replace(/([a-z])(\d)/g, '$1 $2');
  function groups(q, s) {
    const on = new Set(picked(q, s)), out = [];
    for (const x of q.queue || []) {
      let g = out.find(g => g.where === x.where);
      if (!g) out.push(g = { where: x.where, name: listName(x.where), picked: 0, stories: [] });
      g.stories.push({ id: x.id, title: (x.title || x.id).replace(/`/g, ''), on: on.has(x.id),
        sub: [x.id, x.size == null ? 'no size' : sized(x.size), x.lane && (x.lane === 'decision' ? 'decision path' : x.lane), x.begun && 'partly done already'].filter(Boolean).join(' · ') });
      g.picked += on.has(x.id);
    }
    // folded, it says how many are picked; it stands open where that does not say which, and while there is all to pick
    for (const g of out) { const n = g.stories.length; g.says = n === 1 ? `Its one task is ${g.picked ? '' : 'not '}picked` : `${g.picked === n ? 'All' : `${g.picked || 'None'} of`} ${n} tasks picked`; g.open = !on.size || (g.picked > 0 && g.picked < n); }
    return out;
  }

  /* ---------- figures in words ---------- */

  const num = v => v < 9.95 ? v.toFixed(1) : String(Math.round(v));
  const one = v => num(v) === '1.0';
  const units = v => `${num(v)} unit${one(v) ? '' : 's'}`;
  const inMinutes = v => v * 60 < 59.5;
  const minutes = v => Math.max(1, Math.round(v * 60));
  const hours = v => inMinutes(v) ? `${minutes(v)} minute${minutes(v) === 1 ? '' : 's'}` : `${num(v)} hour${one(v) ? '' : 's'}`;
  const brief = v => !v ? 'none' : inMinutes(v) ? `${minutes(v)} min` : `${num(v)} h`;
  const dollars = v => '$' + (v < 9.95 ? v.toFixed(2) : Math.round(v).toLocaleString('en-US'));
  const unitRange = r => `${num(r.low)} to ${num(r.up)} units`;
  const hourRange = r => inMinutes(r.up) ? `${minutes(r.low)} to ${minutes(r.up)} minutes` : `${inMinutes(r.low) ? hours(r.low) : num(r.low)} to ${num(r.up)} hours`;

  /* with "Sonnet 5.6 building and Opus 5.6 fixing" */
  function chosen(models) {
    const jobs = JOBS.filter(j => models[j]), kinds = [...new Set(jobs.map(j => models[j]))];
    if (!jobs.length) return '';
    if (kinds.length === 1 && jobs.length === JOBS.length) return `${modelName(kinds[0])} for every job`;
    return and(kinds.map(m => `${modelName(m)} ${and(jobs.filter(j => models[j] === m).map(j => DOING[j]))}`));
  }

  const titled = (q, id) => { const x = (q.queue || []).find(x => x.id === id); return x && x.title && x.title !== id ? x.title.replace(/`/g, '') : null; };
  /* what the figure is of */
  function subject(q, s, e) {
    if (s.mode === 'typed') return 'what you typed';
    if (e.count === 1) { const title = titled(q, e.ids[0]); return title ? `“${cutName(title)}”` : e.ids[0]; }
    return s.stories ? `these ${e.count} tasks` : `the ${e.count} tasks not begun yet`;
  }
  const upper = text => text[0].toUpperCase() + text.slice(1);

  function nothing(q, s, split, e) {
    if (s.mode === 'typed') {
      if (!s.split || !split) return ['Say what you want, and see what it would take.', 'A model splits it into tasks. Past tasks then say what so many of them take.'];
      if (split.state === 'running') return ['Splitting it into tasks…', 'It goes on when you leave this page.'];
      if (split.state === 'failed') return ['The model gave no tasks that can be used.', 'Try again, or say it in other words.'];
      if (!left(s, split).length) return ['Pick the planned tasks you want an estimate of.', ''];
    } else {
      if (!q.queue) return ['The lists of what waits cannot be read.', q.split ? 'A new requirement can still be typed.' : ''];
      if (!q.queue.length) return ['Every task has begun, so there is nothing to estimate.', q.split ? 'A new requirement can be typed.' : ''];
      if (s.stories && !s.stories.length) return ['Pick the tasks you want an estimate of.', ''];
    }
    if (e && e.cannot) return ['No estimate can be made.', e.cannot.replace('finished stories', 'finished tasks').replace(/\.?$/, '.')];
    if (e && !e.count) return [`${and(e.gone)} no longer wait${e.gone.length === 1 ? 's' : ''}.`, `${e.gone.length === 1 ? 'It has begun, is' : 'They have begun, are'} done, or ${e.gone.length === 1 ? 'was' : 'were'} taken off ${e.gone.length === 1 ? 'its list' : 'their lists'}.`];
    return ['Working it out…', ''];
  }

  /* ---------- how far to trust it ---------- */

  /* which of a story's facts count, and why: the record's judged stories decide it, not this page (docs/ESTIMATOR.md) */
  const FACT = { size: ['points', 'them', 'With points'], lane: ['the lane', 'it', 'By lane'] };
  const compared = (group, p) => `ried on ${p.cases} judged tasks, an estimate with ${FACT[group][0]} was typically ${percent(p.with)} off, without ${FACT[group][1]} ${percent(p.plain)}`;
  function tried(group, p) {
    if (p.with == null) return `${FACT[group][2]} ${p.cases ? `only ${p.cases}` : 'none'} could be tried so far; it takes ${FEW}.`;
    return `T${compared(group, p)}${p.with < p.plain - 1e-9 ? ', but a larger task would come out below a smaller one' : ''}.`;
  }
  function counting(e) {
    const better = e.use && `t${compared(e.use, e.proof[e.use])}.`;
    if (e.use === 'size') return { href: 'points', text: `A task’s points count, its lane does not: ${better} ${newer(e.newer)}` + (e.thin.length ? ` There are too few finished tasks of ${and(e.thin.map(sized))}, so those count as any task, held between the sizes around them.` : '') };
    if (e.use === 'lane') return { href: 'record', text: `A task’s lane counts, its points do not: ${better}` };
    if (e.chosen) return { href: 'record', text: `${e.chosen === 'size' ? 'Points' : 'The lane'} would count, but a task is picked that has none. So every task counts the same here.` };
    return { href: 'record', text: `Every task counts the same, whatever its points or lane. ${tried('size', e.proof.size)} ${tried('lane', e.proof.lane)} Points or a lane count once they do better, and points only when no larger task comes out below a smaller one.` };
  }

  function trust(q, s, e) {
    const out = [], now = e.total || e.past_total, runs = u => `Its test on past runs of ${u.of} tasks failed`, far = r => (r.up / r.mid).toFixed(1), own = now.units.up == null ? '' : `Here the upper end is ${far(now.units)} times the middle for units${now.hours.up == null ? '' : ` and ${far(now.hours)} times for hours`}; the line we set is ${WIDE}. `;
    const u = e.tested.find(t => t.measure === 'units'), h = u && e.tested.find(t => t.measure === 'hours' && t.of === u.of), both = [u, h].filter(Boolean);
    if (!u) out.push({ head: 'This way of estimating was never tested here.', text: own + 'Nothing says how far off it is.' });
    else {
      const wide = both.some(t => t.verdict === 'failed' && t.widest > WIDE + 1e-9), high = both.some(t => t.verdict === 'failed' && t.under < UNDER - 1e-9), failed = both.some(t => t.verdict === 'failed'), passed = both.every(t => t.verdict === 'passed');
      const over = t => 1 - t.under, past = (t, short) => over(t) > 1e-9 ? `passed it in ${percent(over(t))} of the runs${over(t) > 1 - UNDER + 1e-9 ? `, and the line is ${percent(1 - UNDER)}` : ''}` : short ? 'never did' : 'never passed it';
      const real = !h ? `The real units ${past(u)}.` : over(u) <= 1e-9 && over(h) <= 1e-9 ? 'The real units never passed it, nor did the real hours.' : `The real units ${past(u)}. The real hours ${past(h, over(u) > 1e-9)}.`;
      const text = `${own}On ${u.runs} past runs of ${u.of} tasks${u.at ? `, tried on ${S.date(S.dayOf(u.at))},` : ''} it was up to ${u.widest.toFixed(1)} times for units${h ? ` and ${h.widest.toFixed(1)} times for hours` : ''}. ${real}`;
      const head = passed ? 'It passed its test on past tasks.' : !failed ? 'Too few past runs to say.' : high ? `${runs(u)}: the real use was too often higher.` : wide ? `${runs(u)}: their ranges were too wide.` : `${runs(u)}.`;
      out.push({ head, failed, text: text + (!passed && !failed ? ` Only ${u.separate} of those runs share no task with another.` : '') });
    }
    if (e.planned) out.push({ head: e.planned.passed ? 'How many tasks it becomes is the largest unknown.' : 'The number of tasks failed its test' + (out[0].failed ? ' too.' : '.'), text: `One planned task became ${num(e.planned.middle)} real ones in ${e.planned.cases} past requirements, from ${num(e.planned.low)} to ${num(e.planned.high)}. The range holds both bad cases together, so it is wide. Each planned task counts the same.` });
    else out.push({ head: 'What of a task counts', ...counting(e) });
    if (e.notes.length) out.push({ head: 'About the models chosen', text: e.notes.map(n => upper(n.replace(/claude-[a-z\d-]+/g, modelName)) + '.').join(' '), href: 'models' });
    if (e.shared.chats || e.shared.bench) out.push({ head: 'Not in it', text: `Chats that belong to no task took another ${percent(e.shared.chats)} lately, and test runs of models ${percent(e.shared.bench)}.` });
    return out;
  }

  /* the harder question, the Points page's: do the newest stories bear it out? */
  const NEWER = { better: 'helped', worse: 'made it worse', unsure: 'were no proven help' };
  function newer(n) {
    if (!n || !n.tokens || !n.hours) return 'Whether it holds for the newer ones is on the Points page.';
    const [a, b] = [NEWER[n.tokens.says], NEWER[n.hours.says]];
    return `On the newest ${n.tokens.newest} tasks, points ${a === b ? a : `${a} by tokens and ${b} by working time`}.`;
  }

  function held(e, r) {
    const n = e.count, runs = n === 1 ? 'Of the single past tasks' : `Of the past runs of ${n} tasks`;
    if (r.up == null) return `No range: there were only ${e.range.units.runs} past runs of ${n} tasks.`;
    if (e.planned) return `The range takes both together: how far past runs of ${n} tasks were off, and how many tasks a requirement became.`;
    const few = Math.min(e.range.units.separate, e.range.hours.separate);
    return `${runs}, 8 in 10 ended inside this range.` + (few < FEW ? ` But only ${few} of those runs share no task with another: too few to lean on.` : '');
  }

  /* ---------- the page ---------- */

  function rangeOf(title, r, say) {
    const top = (r.up == null ? r.mid : r.up) * AIR, small = say === hours && r.up != null;
    const bare = small && inMinutes(r.up) ? v => String(minutes(v)) : small && inMinutes(r.low) ? brief : num;
    return { title, about: MEANING[title], big: say(r.mid), top, mid: r.mid / top, low: r.low == null ? null : r.low / top, up: r.up == null ? null : r.up / top, from: r.low == null ? '' : bare(r.low), to: r.up == null ? '' : bare(r.up) };
  }

  /* a line for each family of models: "Opus 5.6 56%, 5.5 12%" */
  function mixed(past) {
    const by = {}, all = Object.values(past).reduce((n, x) => n + x, 0);
    for (const [id, share] of Object.entries(past)) {
      const [family, ...version] = modelName(id).split(' '), v = version.join(' ');
      by[family] = by[family] || {};
      by[family][v] = (by[family][v] || 0) + share;
    }
    const sum = o => Object.values(o).reduce((n, x) => n + x, 0);
    return Object.entries(by).sort((a, b) => sum(b[1]) - sum(a[1])).map(([family, o]) => `${family} ` + Object.entries(o).sort((a, b) => b[1] - a[1]).map(([v, x]) => `${v} ${percent(x / all)}`.trim()).join(', '));
  }
  function jobsOf(e, s) {
    const total = e.past_total.units.mid, rows = e.jobs.map(j => {
      const measured = j.units != null, few = [];
      if (measured && j.cases != null && j.cases < FEW) few.push(j.cases ? `Measured on ${some(j.cases, 'task')}: too few to lean on` : 'Measured on too few tasks to lean on');
      if (j.past_stories < FEW) few.push(`Only ${j.past_stories} past ${j.past_stories === 1 ? 'task' : 'tasks'} had it`);
      return { key: j.job, name: JOB[j.job], measured, value: j.past_units, units: measured ? num(j.units) : 'Not measured', hours: measured ? brief(j.hours) : '', choice: s.models[j.job] || '',
        sub: measured ? [...mixed(j.past_models), ...few].join('\n') : `${units(j.past_units)} and ${hours(j.past_hours)} with the models of the past` };
    });
    if (e.shared.units) rows.push({ key: null, name: 'Shared work', measured: true, value: e.shared.units, units: num(e.shared.units), hours: brief(e.shared.hours), choice: null, sub: 'Reading errors, watching, tasks never finished' });
    return rows.map(({ value, ...r }) => ({ ...r, share: value / total }));
  }

  function moneyOf(e, past) {
    const d = past ? e.past_dollars : e.dollars, by = past ? ' with the models of the past' : '';
    if (!e.priced) return { head: 'Not priced', text: 'There is no price list.' };
    if (!d) return { head: 'Not priced', text: e.no_price.length ? `There is no price for ${and(e.no_price.map(modelName))}.` : 'The price of this choice cannot be told.' };
    return { head: `About ${dollars(d.mid)}${by}`, text: `${d.up == null ? '' : `Likely ${dollars(d.low)} to ${dollars(d.up)}. `}At API prices: it measures use and is no bill.` };
  }

  /* so that one can check it: what a story takes on average here, and why the middle past story took less */
  function yardOf(q, e, t) {
    const p = q.typical, each = { units: t.units.mid / e.count, hours: t.hours.mid / e.count }, long = p ? ['units', 'hours'].filter(m => each[m] > 1.3 * p[m]) : [];
    const middle = p ? `The middle finished task took ${units(p.units)} and ${hours(p.hours)}` : '';
    if (e.count === 1) return [middle && middle + '.', e.shared.units > .05 && !e.planned && `${units(e.shared.units)} of this estimate ${one(e.shared.units) ? 'is' : 'are'} shared work, which the track record leaves out.`].filter(Boolean).join(' ');
    return `That is about ${units(each.units)} and ${hours(each.hours)} a task.` + (long.length && !e.planned ? ` ${middle}: a few long ones pull the average ${long.length === 1 ? `of the ${long[0]} ` : ''}up.` : '');
  }

  /* two figures a first reader would take for something else */
  const MEANING = { Units: '1 is as much as a million fresh input tokens', 'Working time': 'not the time until it is done' };
  const goneOf = e => e.gone.length ? `Left out: ${and(e.gone)} no longer wait${e.gone.length === 1 ? 's' : ''}.` : '';

  /* what each folded row says: what is in it, and first what changes how the answer is read */
  function foldsOf(e, t, jobs, tested, yard, money, by) {
    const most = jobs.reduce((a, b) => b.share > a.share ? b : a), open = jobs.filter(j => !j.measured).length, about = tested.find(x => x.href === 'models');
    return {
      jobs: (by ? upper(by) + '. ' : 'As in the past. ') + (open ? `${some(open, 'job')} ${open === 1 ? 'is' : 'are'} not measured.` : `${most.name} takes the most: ${most.units} of ${units(t.units.mid)}.`),
      trust: [...tested.slice(0, e.planned ? 2 : 1).map(x => x.failed ? 'Its test failed.' : x.head), (e.shared.chats || e.shared.bench) && 'Chats and model test runs are not in it.', about && 'There is a note on the models chosen.'].filter(Boolean).join(' '),
      how: e.count > 1 ? yard.split('. ')[0].replace('That is about', 'About').replace(/\.?$/, '.') : 'Units, working time, and a task of the past beside it.',
      money: money.head + '.',
    };
  }

  /* q: what can be picked; s: what is chosen; e: the estimate of it, or null; split: the typed requirement */
  function view(q, s, e, split) {
    const base = { groups: groups(q, s), ranges: [], jobs: [], trust: [], folds: null, gone: '', money: null, held: '', note: '', options: [['', 'As in the past'], ...q.models.map(m => [m, modelName(m)])] };
    const kinds = new Set(JOBS.map(j => s.models[j] || ''));
    base.every = kinds.size === 1 ? [...kinds][0] : null;
    base.left = left(s, split);
    base.picked = base.groups.reduce((n, g) => n + g.picked, 0);
    base.of = (q.queue || []).length;
    if (!e || !e.count || e.cannot || (s.mode === 'waits' && s.stories && !s.stories.length)) {
      const [headline, subLine] = nothing(q, s, split, e);
      return { ...base, headline, subLine };
    }
    const past = !e.total, t = e.total || e.past_total, by = chosen(s.models), who = subject(q, s, e), clock = q.collected_at && new Date(q.collected_at).toLocaleString('en-GB', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit' });
    const about = `about ${units(t.units.mid)} and ${hours(t.hours.mid)} of work`;
    const planned = s.mode === 'typed' ? `, as ${some(e.count, 'planned task')}` : '';
    const from = `From ${some(e.known, 'finished task')}${clock ? `, in the log as of ${S.date(S.dayOf(q.collected_at))}, ${clock}` : ''}.`;
    const named = s.mode === 'waits' && e.count === 1 && who[0] === '“' ? `${e.ids[0]}. ` : '';
    const ranges = [['Units', t.units, units], ['Working time', t.hours, hours]].map(([title, r, say]) => rangeOf(title, r, say));
    const jobs = jobsOf(e, s), tested = trust(q, s, e), yard = yardOf(q, e, t), money = moneyOf(e, past);
    return {
      ...base,
      headline: past ? `What ${who.replace('what you typed', 'you typed')} would take with ${by} is not measured.` : upper(`${by ? `with ${by}, ` : ''}${who} would take ${about}${planned}.`),
      subLine: named + (past ? `With the models of the past: ${about}. An estimate, not proven. ${from}` : `An estimate, not proven. ${from}`),
      ranges, short: ranges.map((r, i) => (i ? '' : 'About ') + r.big + (r.from ? ` (${r.from} to ${r.to})` : '')), yard, gone: goneOf(e), folds: foldsOf(e, t, jobs, tested, yard, money, by), title: 'What it would take' + (past ? ' with the models of the past' : ''),
      held: held(e, t.units), jobs, trust: tested, money, warn: tested[0].failed ? tested[0].head : '',
      note: [!e.compared && 'No two models have been compared on the same job yet. Choose another model and its job reads “Not measured”.', ...e.same_as.map(([a, b]) => `${modelName(a)} counts as ${modelName(b)}.`), 'Under each job: the models of the past.'].filter(Boolean).join(' '),
    };
  }

  const api = { START, JOBS, parse, address, question, toggle, whole, without, shown, view, units, hours, num, brief, unitRange, hourRange };
  if (node) module.exports = api;
  else root.EstimateLogic = api;
})(this);
