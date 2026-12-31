/* The Models page's sums: the tries and the factors of models.py in, what the page says out. No DOM here, so the tests run it in node.
   The rules are in ../RULES.md; change both together. */
(function (root) {
  'use strict';
  const node = typeof module !== 'undefined' && module.exports;
  const S = node ? require('./sessionlogic.js') : root.SessionLogic, P = node ? require('./pointlogic.js') : root.PointLogic, E = node ? require('./estimatelogic.js') : root.EstimateLogic;
  const { tokens, date, dayOf } = S, { some, and, sized, JOB } = P;
  const FEW = 10;                          // tasks: with fewer than this est_factors.py calls every factor "too few to say"
  const MOST = 24;                         // times the tasks there are: as far as est_factors.py looks for how many it takes
  const THIN = .05;                        // draws without a passed result: with more than this its range is too narrow
  const CLOSE = .05;                       // so near to 1 a second figure is given, or a range could read "1.0" and still be clear
  const SMALL = 1.5;                       // our stories take so many times more before the tasks are called small
  const MOVED = .02;                       // a factor that a corrected grade changed by less is not listed
  const TO = { plan: 'to plan', build: 'to build', review: 'to review' };
  const MEANS = {
    plan: 'A plan passed when it held enough points of an answer key taken from the accepted work.',
    build: 'A build passed when the change’s own tests passed. The model never saw them.',
    review: 'A review passed when it named the one fault planted in the change.',
  };

  const cap = text => text[0].toUpperCase() + text.slice(1);
  const nameOf = key => cap(key);
  const full = id => { const [, family, ...version] = id.split('-'); return `${cap(family)} ${version.join('.')}`; };
  const jobOf = job => JOB[job] || cap(job), to = job => TO[job] || 'for ' + job;
  const num = v => v >= 9.95 ? String(Math.round(v)) : v.toFixed(v !== 1 && Math.abs(v - 1) < CLOSE ? 2 : 1);
  const times = v => num(v) + ' times';
  const bare = v => v < .995 ? v.toFixed(2) : E.num(v);
  const amount = (what, v) => what === 'hours' ? E.brief(v) : bare(v);
  const long = (what, v) => what === 'hours' ? E.brief(v) : `${bare(v)} units`;

  const factorOf = (model, what) => ((model.factors[what] || {}).now) || null;
  const told = f => !f || f.factor == null ? null : f.low > 1 ? 'more' : f.high < 1 ? 'less' : 'same';

  /* ---------- the headline ---------- */

  function headline(d, what) {
    const base = d.base && nameOf(d.base), parts = [], took = what === 'hours' ? ['took longer', 'took less time'] : ['used more', 'used fewer'];
    if (!d.jobs.length) return 'No model has been compared yet.';
    if (!base) return 'The tries are in, but the models are not compared yet.';
    let named = false;                     // the base is said once
    for (const { key } of d.models) {
      if (key === d.base) continue;
      const by = { more: [], less: [], same: [] };
      for (const j of d.jobs) {
        const f = j.models[key] && factorOf(j.models[key], what), says = told(f);
        if (says) by[says].push(`${to(j.job)} (${times(f.factor)})`);
      }
      const all = by.more.length + by.less.length + by.same.length, than = named ? '' : `${what === 'hours' ? '' : ' units'} than ${base}`, first = by.more.length ? 'more' : 'less';
      if (!all) { parts.push(`${nameOf(key)} could not be measured against ${named ? 'it' : base}.`); named = true; continue; }
      if (all === by.same.length) parts.push(`${nameOf(key)} cannot be told from ${named ? 'it' : base}.`);
      else {
        const only = by[first].length === 1 && by.same.length === all - 1 && all > 1 ? ' only' : '';
        parts.push(`${nameOf(key)} ${took[first === 'more' ? 0 : 1]}${than}${only} ${and(by[first])}${first === 'more' && by.less.length ? `, but ${what === 'hours' ? 'less time' : 'fewer'} ${and(by.less)}` : ''}.`);
      }
      named = true;
    }
    return (what === 'hours' ? 'By working time, ' : '') + parts.join(' ');
  }

  /* one job in a sentence: who used more, how many tries passed, and a task that a model never passed */
  function verdict(d, j, what) {
    const keys = d.models.map(m => m.key).filter(k => j.models[k]), of = says => keys.filter(k => k !== d.base && told(factorOf(j.models[k], what)) === says).map(nameOf);
    const more = of('more'), less = of('less'), same = of('same'), base = d.base && nameOf(d.base), time = what === 'hours', up = time ? 'took longer' : 'used more', down = time ? 'took less time' : 'used fewer', parts = [];
    if (same.length) parts.push(`No clear difference in ${time ? 'working time' : 'units'} between ${and([base, ...same])}`);
    if (more.length && !same.length && !less.length) parts.push(`${base} ${time ? 'was the fastest' : 'used the fewest units'}`);
    else {
      const than = parts.length ? '' : `${time ? '' : ' units'} than ${base}`;
      if (more.length) parts.push(`${and(more)} ${up}${than}`);
      if (less.length) parts.push(`${and(less)} ${down}${more.length ? '' : than}`);
    }
    const alike = new Set(keys.map(k => j.models[k].runs)).size === 1;
    if (keys.every(k => j.models[k].passed === j.models[k].runs)) parts.push('Every try passed');
    else parts.push(`Passed: ${keys.map(k => `${nameOf(k)} ${j.models[k].passed}${alike ? '' : ` of ${j.models[k].runs}`}`).join(', ')}${alike ? `, of ${j.models[keys[0]].runs}` : ''}`);
    for (const k of keys) {
      const never = neverOn(j, k);
      if (never.length) parts.push(`${nameOf(k)} never passed ${and(never)} task${never.length > 1 ? 's' : ''}`);
    }
    return parts.join('. ') + '.';
  }

  /* the tasks of a job that a model never passed: beside its figure, or that alone would suggest that paying more gets a pass */
  const neverOn = (j, key) => j.tasks.filter(t => t.models[key] && t.models[key].runs.every(r => !r.passed)).map(t => `the ${t.size}-point`);
  const tasksOf = d => { const all = d.jobs.flatMap(j => Object.values(j.models).flatMap(m => Object.values(m.factors).map(f => f.now && f.now.tasks))).filter(Boolean); return all.length ? Math.min(...all) : null; };
  /* a model that cost the most for every job, when every price is known */
  function dearest(d) {
    const all = d.jobs.map(j => Object.entries(j.models).map(([key, m]) => ({ key, dollars: m.dollars })));
    if (!all.length || all.some(j => j.length < 2 || j.some(m => m.dollars == null))) return null;
    const top = all.map(j => j.reduce((a, b) => b.dollars > a.dollars ? b : a).key);
    return top.every(k => k === top[0]) ? top[0] : null;
  }
  function subLine(d, what) {
    if (!d.jobs.length) return '';
    const held = tasksOf(d) || Math.min(...d.jobs.map(j => j.tasks.length)), tries = Math.max(...d.jobs.flatMap(j => j.tasks.flatMap(t => Object.values(t.models).map(m => m.runs.length))));
    const days = [...new Set([d.from, d.to].map(dayOf))], when = days.length < 2 || days[0].slice(0, 7) !== days[1].slice(0, 7) ? days.map(date).join(' to ') : `${+days[0].slice(8)} ${days[1] === next(days[0]) ? 'and' : 'to'} ${date(days[1])}`;
    return `${held < FEW ? 'A first reading, not proof: ' : ''}${held} small tasks for each job, ${tries} tries by each model, on ${when}.`
      + (d.newer ? ` ${some(d.newer, 'try').replace('trys', 'tries')} ${d.newer === 1 ? 'has' : 'have'} come since and ${d.newer === 1 ? 'is' : 'are'} not in the times yet.` : '')
      + (d.base && what !== 'hours' ? ` Units count work, not price${dearest(d) ? `: in dollars ${nameOf(dearest(d))} cost the most` : ''}.` : '');
  }
  const next = day => new Date(+new Date(day + 'T00:00:00Z') + 86400000).toISOString().slice(0, 10);

  /* ---------- the jobs: each model against the base, on one scale where twice is as far to the right as half is to the left ---------- */

  function scaleOf(d, what) {
    const all = d.jobs.flatMap(j => Object.values(j.models).map(m => factorOf(m, what)).filter(f => told(f)).flatMap(f => [f.low, f.high]));
    const low = Math.min(-1, ...all.map(Math.log2)) - .12, high = Math.max(1, ...all.map(Math.log2)) + .12, at = v => (Math.log2(v) - low) / (high - low), ticks = [];
    for (let p = Math.ceil(low); p <= high; p++) ticks.push({ at: at(2 ** p), text: p === -1 ? '½' : p === -2 ? '¼' : p < 0 ? `1/${2 ** -p}` : String(2 ** p) });
    return { at, one: at(1), ticks };
  }
  function rowOf(d, j, key, what, scale) {
    const m = j.models[key], never = neverOn(j, key);
    const f = factorOf(m, what), says = told(f), base = key === d.base, other = d.base && nameOf(d.base);
    return {
      key, name: nameOf(key), base, says: base ? 'base' : says || 'none',
      short: m.passed === m.runs ? '' : `${m.passed} of ${m.runs} passed${never.length && m.passed ? `, never ${and(never)} task${never.length > 1 ? 's' : ''}` : ''}`,
      tried: m.passed === m.runs ? `All ${m.runs} passed` : m.passed ? `${m.passed} of ${m.runs} passed` : `None of ${m.runs} passed`, tokens: `${tokens(m.tokens)} tokens a try`,
      big: base || !d.base ? m.result[what] == null ? 'No result' : long(what, m.result[what]) : says ? times(f.factor) : 'Not measured',
      range: says && !base ? `${num(f.low)} to ${num(f.high)}${f.undrawn > THIN ? ' or more' : ''}` : '',
      word: !d.base ? 'Not compared yet' : base ? 'The others are set against it' : { more: what === 'hours' ? `Longer than ${other}` : `More units than ${other}`, less: what === 'hours' ? `Shorter than ${other}` : `Fewer units than ${other}`, same: 'No clear difference' }[says] || 'Too little to say',
      at: base ? scale.one : says ? scale.at(f.factor) : null, from: says && !base ? scale.at(f.low) : null, to: says && !base ? scale.at(f.high) : null,
    };
  }

  /* ---------- the tasks of one job: every try ---------- */

  const stateOf = r => !r.passed ? 'failed' : r.graded ? 'passed' : 'righted';
  function tasksOn(d, what, j) {
    const rows = j.tasks.map(t => ({ id: t.id, name: t.title || t.id, size: sized(t.size),
      models: d.models.filter(m => t.models[m.key]).map(m => { const c = t.models[m.key]; return { key: m.key, name: nameOf(m.key), big: amount(what, c[what]), dots: c.runs.map(r => ({ value: r[what], state: stateOf(r), text: long(what, r[what]) })) }; }) }));
    const dots = rows.flatMap(r => r.models.flatMap(m => m.dots));
    return { rows, top: Math.max(...dots.map(x => x.value)),
      failed: dots.some(x => x.state === 'failed'), righted: dots.some(x => x.state === 'righted') };
  }

  /* ---------- how sure, and what it leaves open ---------- */

  function sureOf(d, what) {
    const others = d.models.filter(m => m.key !== d.base), cells = [];
    if (!d.base) return null;
    const rows = d.jobs.map(j => ({ name: jobOf(j.job), cells: others.map(m => {
      const e = j.models[m.key] && j.models[m.key].enough[what];
      if (!e) return '–';
      cells.push(e);
      return !e.tasks ? `over ${MOST * e.held}` : e.tasks[0] ? `${e.tasks[0] + 1} to ${e.tasks[1]}` : `${e.held} will do`;
    }) }));
    if (!cells.length) return null;
    const short = cells.filter(e => !e.tasks || e.tasks[0]), notes = [];
    const small = d.jobs.filter(j => j.story && j.models[d.base] && j.story[what] > SMALL * j.models[d.base][what]);
    if (small.length) {
      notes.push(`The tasks are small. A try took ${nameOf(d.base)} ${and(small.map((j, i) => `${i ? amount(what, j.models[d.base][what]) : long(what, j.models[d.base][what])} ${to(j.job)}`))}. The middle one of our finished tasks took ${and(small.map(j => `${amount(what, j.story[what])} ${to(j.job)}`))}.`);
    }
    // our own work at another effort than the tries: by its units, all of it or most of it
    const tried = d.effort.length === 1 ? d.effort[0] : null, at = new Map();
    for (const j of tried ? d.jobs : []) for (const [e, share] of Object.entries((j.story || {}).effort || {})) if (e !== tried && share > .5) (at.get(e) || at.set(e, []).get(e)).push({ job: jobOf(j.job).toLowerCase(), all: share > .995 });
    for (const [effort, jobs] of at) {
      const whole = jobs.filter(x => x.all).map(x => x.job), most = jobs.filter(x => !x.all).map(x => x.job);
      notes.push(cap(and([whole.length && `all our own ${and(whole)}`, most.length && `most of our ${whole.length ? '' : 'own '}${and(most)}`].filter(Boolean))) + ` ran at ${effort} effort, these tries at ${tried}. Whether the figures hold there is not measured.`);
    }
    const review = d.jobs.find(j => j.job === 'review');
    if (review && Object.values(review.models).every(m => m.passed === m.runs)) notes.push('Every model found every planted fault, so nothing here says which one finds the harder ones.');
    if (d.grader && d.jobs.some(j => j.job !== 'build')) notes.push(`${nameOf(d.grader)} graded the plans and reviews, without being told which model wrote them.${d.models.some(m => m.key === d.grader) ? ' It may still favour its own.' : ''}`);
    const never = Object.keys(JOB).filter(k => !d.jobs.some(j => j.job === k)).map(k => k === 'start' ? 'starting a session' : JOB[k].toLowerCase());
    if (never.length) notes.push(`Never compared: ${and(never)}.`);
    const held = cells.length - short.length;
    return { heads: others.map(m => nameOf(m.key)), rows, notes, says: `${held === cells.length ? 'Every' : held ? `${held} of the ${cells.length}` : 'No'} figure${held && held < cells.length ? 's rest' : ' rests'} on enough tasks${held ? ', and only for small tasks like these' : ''}`, text: `Tasks needed before a figure is right to within about 25%. There are ${Math.min(...cells.map(e => e.held))} for each job now.`
      + (short.length && short.every(e => !e.tries) ? ' Where more are needed, more tries of the same ones would not help enough.' : '') + (short.length < cells.length ? ' That holds only for tasks like these.' : '') };
  }

  /* ---------- the corrected grades, and the dollars ---------- */

  function gradesOf(d, what) {
    if (!d.grades.length) return null;
    const by = new Map(), n = d.grades.length;
    for (const g of d.grades) { const of = by.get(g.task) || by.set(g.task, new Map()).get(g.task); of.set(g.model, (of.get(g.model) || 0) + 1); }
    const title = id => (d.jobs.flatMap(j => j.tasks).find(t => t.id === id) || {}).title || id;
    const says = [...by].map(([task, of]) => `“${title(task)}” was first ${d.grades.find(g => g.task === task).passed ? 'failed' : 'passed'} ${and([...of].map(([m, k], i) => `for ${nameOf(m)} in ${i ? k : some(k, 'try').replace('trys', 'tries')}`))}.`).join(' ')
      + (d.grades.every(g => g.passed) ? ` Looked at again, ${n === 1 ? 'it counts' : 'they count'} as passed.` : ' Looked at again, the grade was turned.');
    const gains = d.jobs.flatMap(j => Object.entries(j.models).map(([key, m]) => ({ key, m, gain: m.passed - m.graded }))).sort((a, b) => b.gain - a.gain), [most, second] = gains;
    const rows = d.jobs.flatMap(j => d.models.filter(m => j.models[m.key]).map(m => {
      const f = j.models[m.key].factors[what], ok = f && f.now && f.graded && f.now.factor != null && f.graded.factor != null;
      return ok && Math.abs(f.now.factor - f.graded.factor) > MOVED * f.now.factor ? { key: m.key, name: `${nameOf(m.key)}, ${jobOf(j.job).toLowerCase()}`, was: times(f.graded.factor), now: times(f.now.factor) } : null;
    }).filter(Boolean));
    const helped = most.gain > 0 && (!second || most.gain > second.gain);
    return { title: `${some(n, 'grade')} corrected later`, says, rows, brief: helped ? `It helps ${nameOf(most.key)} most: ${most.m.passed} of ${most.m.runs} passed instead of ${most.m.graded}` : 'What was found, and which figures it moved',
      helps: helped ? `${d.corrected_by ? `A${/^[aeiou]/.test(d.corrected_by) ? 'n' : ''} ${nameOf(d.corrected_by)} session found this, and it` : 'This'} helps ${nameOf(most.key)} most: ${most.m.passed} of ${most.m.runs} passed instead of ${most.m.graded}.` : '' };
  }
  function moneyOf(d) {
    const all = d.jobs.map(j => ({ job: j.job, paid: d.models.map(m => ({ key: m.key, m: j.models[m.key], dollars: j.models[m.key] ? j.models[m.key].dollars : null })) }));
    if (!all.some(j => j.paid.some(p => p.dollars != null))) return null;
    const whole = all.every(j => j.paid.every(p => p.dollars != null)), least = all.map(j => ({ job: j.job, key: j.paid.reduce((a, b) => b.dollars < a.dollars ? b : a).key }));
    let says = '';
    if (whole && least.every(x => x.key === least[0].key)) {
      const most = all.filter(j => j.paid.every(p => p.key === least[0].key || p.m.result.units < j.paid.find(q => q.key === least[0].key).m.result.units)).map(j => to(j.job));
      says = `In dollars ${nameOf(least[0].key)} cost the least for every job${most.length ? `, though it took the most units ${and(most)}` : ''}.`;
    } else if (whole) says = `In dollars the cheapest was ${and(least.map(x => `${nameOf(x.key)} ${to(x.job)}`))}.`;
    const jump = d.models.filter(m => m.over).map(m => `${nameOf(m.key)}’s price is ${+m.over.times.toFixed(1)} times higher in calls above ${tokens(m.over.prompt)} tokens.${d.prompt > m.over.prompt ? ` A call in our own tasks reads ${tokens(d.prompt)} on average, so there it would cost more than this.` : ''}`).join(' ');
    const over = d.models.find(m => m.over), brief = !whole ? 'Not every price is known' : least.every(x => x.key === least[0].key) ? `${nameOf(least[0].key)} cost the least for every job${over && over.key === least[0].key ? `, but its price is ${+over.over.times.toFixed(1)} times higher in long calls` : ''}` : says.replace(/\.$/, '');
    return { says, jump, brief, heads: d.models.map(m => nameOf(m.key)), rows: all.map(j => ({ name: jobOf(j.job), cells: j.paid.map(p => p.dollars == null ? 'not priced' : '$' + p.dollars.toFixed(2)) })) };
  }

  /* what of a job is seen before it is unfolded: what the base took, and whether it passed; the others stand under it */
  function headOf(d, rows) {
    const b = rows.find(r => r.base);
    return !d.base ? 'Not compared yet' : b ? `${b.name} took ${b.big}${b.short ? `, ${b.short}` : ''}` : '';
  }

  /* the jobs where a model differs clearly from the base stand first; by units, so that the switch moves no job */
  const apart = (d, j) => d.models.some(m => d.base && m.key !== d.base && j.models[m.key] && ['more', 'less'].includes(told(factorOf(j.models[m.key], 'units'))));

  /* data: models.py's; what: units or hours */
  function view(d, what = 'units') {
    const { at, ...scale } = scaleOf(d, what);
    return {
      headline: headline(d, what), subLine: subLine(d, what), scale,
      jobs: [...d.jobs].sort((a, b) => apart(d, b) - apart(d, a)).map(j => {
        const rows = d.models.filter(m => j.models[m.key]).map(m => rowOf(d, j, m.key, what, { ...scale, at }));
        return { job: j.job, name: jobOf(j.job), head: headOf(d, rows), says: verdict(d, j, what), means: MEANS[j.job] || '', rows, tasks: tasksOn(d, what, j) };
      }), sure: sureOf(d, what), grades: gradesOf(d, what), money: moneyOf(d),
    };
  }

  /* ---------- one task ---------- */

  function judged(s) {
    if (!s) return '';
    if (s.tests) return s.failed ? `${s.failed} of ${s.tests} tests failed` : `All ${s.tests} tests passed`;
    if (s.of) return `${s.points} of ${s.of} points held, ${s.needed} needed`;
    return s.text ? cap(s.text) : '';
  }
  function one(d, id, what = 'units') {
    const j = d.jobs.find(j => j.tasks.some(t => t.id === id)), t = j && j.tasks.find(t => t.id === id);
    if (!t) return undefined;
    const why = [...new Set(d.grades.filter(g => g.task === id).map(g => g.why))], tried = tasksOn(d, what, j), its = tried.rows.find(r => r.id === id).models;
    const did = d.models.filter(m => t.models[m.key]).map(m => { const runs = t.models[m.key].runs; return { name: nameOf(m.key), all: runs.length, passed: runs.filter(r => r.passed).length }; }), of = did.reduce((n, x) => n + x.all, 0), good = did.reduce((n, x) => n + x.passed, 0);
    const by = new Map(), how = x => x.passed === x.all ? 'every try' : x.passed ? `${x.passed} of ${x.all}` : 'none';
    for (const x of did) by.set(how(x), [...(by.get(how(x)) || []), x.name]);
    const who = [...by].map(([much, names]) => `${and(names)} passed ${much}`);
    return {
      id, job: j.job, name: t.title || id, sub: [jobOf(j.job), sized(t.size), t.title && id].filter(Boolean).join(' · '), means: MEANS[j.job] || '', why, plot: its, top: tried.top,
      badge: good === of ? ['done', 'Every try passed'] : ['', `${good} of ${of} tries passed`],
      now: good === of ? 'Every model passed it every time.' : `${who.slice(0, -1).join(', ')}${who.length > 1 ? ', and ' : ''}${who[who.length - 1]}.`,
      models: d.models.filter(m => t.models[m.key]).map(m => {
        const c = t.models[m.key], f = c.factor[what];
        return { key: m.key, name: full(m.id), passed: `${c.runs.filter(r => r.passed).length} of ${c.runs.length} passed`, says: `${long(what, c[what])} a try${m.key !== d.base && d.base && f != null ? `, ${times(f)} ${nameOf(d.base)}` : ''}`,
          runs: c.runs.map(r => ({ n: `Try ${r.try}`, state: stateOf(r), word: { failed: 'Failed', passed: 'Passed', righted: 'Passed, grade corrected' }[stateOf(r)],
            text: `${long('units', r.units)} · ${E.brief(r.hours)} · ${tokens(r.tokens)} tokens · ${some(r.calls, 'call')}`, said: judged(r.said) + (r.kept ? `. Looked at again, and it stays ${r.passed ? 'passed' : 'failed'}` : '') })) };
      }),
    };
  }

  const api = { view, one, amount };
  if (node) module.exports = api;
  else root.ModelLogic = api;
})(this);
