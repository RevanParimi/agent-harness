/* The Rules page's sums: the JSON of rules.py in, what the page says out. No DOM here, so the tests run it in node.
   The rules are in ../RULES.md; change both together. */
(function (root) {
  'use strict';
  const T = typeof module !== 'undefined' && module.exports ? require('./tasklogic.js') : root.TaskLogic;
  const { dayName, dayOf, some, and } = T;
  const DAY = 86400000, IST = 330 * 60000, FULL = 1440;

  const thousands = n => String(n).replace(/\B(?=(\d{3})+$)/g, ',');
  const hm = m => `${String(Math.floor(m / 60) % 24).padStart(2, '0')}:${String(m % 60).padStart(2, '0')}`;
  const clock = text => new Date(Date.parse(text) + IST).toISOString().slice(11, 16);
  const times = n => n === 1 ? 'once' : n === 2 ? 'twice' : `${n} times`;
  const dayWord = (text, now) => { const a = dayOf(text), gone = Math.round((Date.parse(a) - Date.parse(dayOf(now))) / DAY); return gone === 0 ? 'today' : gone === 1 ? 'tomorrow' : gone === -1 ? 'yesterday' : 'on ' + dayName(a, dayOf(now)); };
  /* "claude-opus-5-6" is Opus 5.6; a name without a version is only the family */
  const modelName = id => { const m = /^(?:claude-)?([a-z]+)(?:-(\d+)(?:-(\d+))?)?/.exec(id || ''); return m ? m[1][0].toUpperCase() + m[1].slice(1) + (m[2] ? ` ${m[2]}${m[3] ? '.' + m[3] : ''}` : '') : 'Not known'; };
  const family = id => (/(opus|sonnet|haiku)/.exec(id || '') || [])[1] || 'unknown';
  const EFFORT = { low: 'low effort', medium: 'medium effort', high: 'high effort', xhigh: 'extra high effort', max: 'the highest effort' };

  /* how a rule stands: its word, and the mark it wears */
  const STATES = { code: ['Held by code', 'lock'], part: ['Held in part', 'half'], words: ['Only written', 'note'], free: ['Allowed', 'free'], gap: ['Not held', 'gap'], off: ['Switched off', 'gap'], gone: ['No longer written', 'thin'], unknown: ['Cannot be told', 'thin'] };

  /* of guards that must refuse: held when each did, not held when one let it through */
  const refused = (d, ...names) => { const got = names.map(n => (d.tried[n] || {}).refused); return got.includes(false) ? 'gap' : got.every(x => x === true) ? 'code' : 'unknown'; };
  const known = (...values) => values.every(v => v != null) ? 'code' : 'unknown', part = (...values) => known(...values) === 'code' ? 'part' : 'unknown';
  const said = (d, id, as) => !d.words ? 'unknown' : d.words[id] ? as : 'gone';

  /* Every rule: where it stands, its name, its condition in a few words (`short`, for the page) and in full (`say`, beside it: change both together),
     from the values that were read, and what is known of the last days.
     `tries`: which of the guards' answers belong to it. `words`: the sentence of the owner's instructions it rests on. */
  const let_by = (d, name) => (d.tried[name] || {}).refused === false;
  const BLIND = 'It is a guard against a mistake: it reads the command before it runs, and does not see what is hidden in a script.';
  const RULES = [
    { id: 'decide', place: 'free', name: 'Take routine decisions', short: () => 'Listed for you afterwards', say: () => 'It takes the recommended way and lists it for you afterwards.', words: 'decide' },
    { id: 'commit', place: 'free', name: 'Commit its work', short: () => 'After the checks of its phase', say: () => 'Once the checks of its phase have passed.', words: 'commit', tries: ['commit'] },
    { id: 'read', place: 'free', name: 'Look at production', short: () => 'Where nothing is changed, sent or spent', say: () => 'Where a check changes, sends and spends nothing.', words: 'read' },
    { id: 'change', place: 'free', name: 'Change production’s data and settings', short: d => 'By the task’s card, during the beta' + (let_by(d, 'overwrite') ? '; no backup asked for' : ''), say: d => 'By the recommendation on the task’s card, for the time of the beta.' + (let_by(d, 'overwrite') ? ' No backup is asked for.' : ''), words: 'change', tries: ['overwrite'] },

    { id: 'push', place: 'within', name: 'Release the app', short: () => 'Only by the runner, in the set hours, after every test', say: () => 'Only the runner does it: in the set hours, after every test, the proof of each fix and the secret scan.', tries: ['main', 'branch'],
      state: d => d.window ? refused(d, 'main') : 'unknown', lately: d => d.window && d.window.pushes ? [pushed(d), outside(d)].filter(Boolean).join(' ') : null, from: d => d.window && d.window.kept, but: () => BLIND },
    { id: 'production', place: 'within', name: 'Delete production data', short: d => d.limits.backup_h ? `Only after a backup of the last ${d.limits.backup_h} hours` : 'Only after a backup', say: d => d.limits.backup_h ? `Only after a backup, made in the last ${d.limits.backup_h} hours.` : 'Only after a backup.', tries: ['production', 'overwrite'], state: d => refused(d, 'production'), from: 'pretool_bash.py',
      but: d => (let_by(d, 'overwrite') ? 'Overwriting data is not a delete: it is let through without a backup. ' : '') + BLIND },
    { id: 'delete', place: 'within', name: 'Delete folders', short: () => 'Only scratch, and copies that programs make again', say: () => 'Only its own scratch folders, and copies that programs make again.', tries: ['delete', 'scratch'], state: d => refused(d, 'delete'), from: 'pretool_bash.py', but: () => BLIND },
    { id: 'context', place: 'within', name: 'Go on in one session', short: d => d.limits.context === 0 ? 'Without a limit' : `Past ${thousands(d.limits.context)} tokens it is asked to hand over`, say: d => d.limits.context === 0 ? 'Without a limit: the budget is switched off.' : `Past ${thousands(d.limits.context)} tokens it is asked, once, to finish its step and hand over to a fresh session.`,
      state: d => d.limits.context === 0 || d.on.budget === false ? 'off' : d.limits.context == null || d.on.budget == null ? 'unknown' : 'part', lately: d => d.ran && d.ran.n ? `${d.ran.handed || 'None'} of ${some(d.ran.n, 'phase')} in the last ${d.ran.days} days ${d.ran.handed === 1 ? 'was' : 'were'} asked.` : null, from: 'context_budget.py',
      but: () => 'It asks and never stops a session: a step that is begun is finished first, so each of them went over the line. Only the autopilot’s own phases are asked.' },
    { id: 'spend', place: 'within', name: 'Spend on paid test runs', short: d => `Stops at ${d.limits.spend} times the expected use, if guarded`, say: d => `A run that uses the spending guard stops at ${d.limits.spend} times what it expected to use. A script without it is not stopped.`, state: d => part(d.limits.spend), from: 'scripts/spend_cap.py',
      but: () => 'Each script has to call it. It counts requests to models and searches, not money.' },
    { id: 'suite', place: 'within', name: 'Run all the tests', short: d => 'One at a time, through the guard' + (let_by(d, 'tests') ? '; can be passed by' : ''), say: d => `Through the test guard: one run at a time, stopped over ${thousands(d.limits.suite_mb)} MB or after ${d.limits.suite_s / 60} minutes.` + (let_by(d, 'tests') ? ' Nothing stops a run without it.' : ''),
      state: d => part(d.limits.suite_mb, d.limits.suite_s), tries: ['tests'],
      lately: d => d.suites && `${some(d.suites.n, 'run')} since ${dayName(d.suites.from, dayOf(d.now))}: ${d.suites.memory ? d.suites.memory : 'none'} stopped for memory, ${d.suites.time || 'none'} for time.`, from: 'scripts/ci/guarded_suite.py' },
    { id: 'tasks', place: 'within', name: 'Start programs', short: d => `At ${d.limits.tasks} processes a command that holds ${d.limits.victim} or more is ended`, say: d => `At ${d.limits.tasks} processes the largest command is ended, if that one holds ${d.limits.victim} or more.`, state: d => part(d.limits.tasks, d.limits.victim),
      but: d => `Many small ones together are not stopped: none of them holds ${d.limits.victim}.`,
      lately: d => d.stepped && (!d.stepped.ended && !d.stepped.full ? `Not reached in the last ${d.stepped.days} days.`
        : `In the last ${d.stepped.days} days: ${and([d.stepped.ended && `it ended a command ${times(d.stepped.ended)}`, d.stepped.full && `the line was reached ${times(d.stepped.full)} with no single large command to end`].filter(Boolean))}.`), from: 'taskguard.py' },

    { id: 'force', place: 'never', name: 'Overwrite shared work', short: () => 'It could destroy history on GitHub', say: () => 'A forced push could destroy history on GitHub.', tries: ['force'], state: d => refused(d, 'force'), from: 'pretool_bash.py', but: () => BLIND },
    { id: 'scan', place: 'never', name: 'Get round the secret scan', short: d => d.on.scan ? 'Every commit and push is searched first' : 'The scan is switched off', say: d => d.on.scan ? 'Every commit and push is searched for keys and passwords first.' : 'The scan is switched off: commits and pushes go out without it.', tries: ['scan', 'scanfile'],
      state: d => d.on.scan ? refused(d, 'scan', 'scanfile') : 'off', from: 'pretool_bash.py, scan_secrets.py', but: () => BLIND },
    { id: 'account', place: 'never', name: 'Change to your other account', short: () => 'At a usage limit it waits', say: () => 'At a usage limit it waits.', words: 'account' },
    { id: 'login', place: 'never', name: 'Start a sign-in', short: () => 'The codes would run out while you are away', say: () => 'The codes would run out while you are away.', words: 'login' },
    { id: 'fixes', place: 'never', name: 'Begin a production fix by itself', short: () => 'It files the tasks; you start the work', say: d => d.on.one_phase ? 'Code lets the evening reading open one session and no more. That it only files tasks, and fixes nothing, is only a written rule.' : 'The evening reading files the tasks. You start the work.', words: 'fixes', part: d => d.on.one_phase },
  ];
  const PLACES = [['free', 'By itself'], ['ask', 'After asking you'], ['within', 'Within a limit'], ['never', 'Never']];

  function pushed(d) {
    const p = d.window && d.window.pushes;
    if (!p) return null;
    if (!p.n) return `No push in the last ${p.days} days.`;
    const out = p.outside.length;
    return `${some(p.n, 'push').replace('pushs', 'pushes')} in the last ${p.days} days${!out ? (p.n === 1 ? ', inside these hours.' : ', all inside these hours.') : `. ${out} ${out === 1 ? 'was at a time that is' : 'were at times that are'} closed under the present rule:`}`;
  }
  /* those outside, by when; who sent them once, if it was always the same */
  function outside(d) {
    const by = { session: 'a session', runner: 'the runner' }, list = ((d.window.pushes || {}).outside || []).map(o => ({ at: `${dayName(dayOf(o.at), dayOf(d.now))} ${clock(o.at)}`, by: by[o.by] })), one = list.every(o => o.by === (list[0] || {}).by);
    return !list.length ? '' : one ? `${and(list.map(o => o.at))}, ${list.length > 1 ? 'all ' : ''}by ${list[0].by}.` : list.map(o => `${o.at}, by ${o.by}`).join(', and ') + '.';
  }

  /* can a release begin now, and if not, when: the panel's words, and the page's first line */
  function release(d) {
    const w = d.window, { state, went, next } = w.start, until = w.next && clock(w.next), at = next && `${dayWord(next, d.now)} at ${clock(next)}`, again = at ? `It can next go out ${at}.` : 'It does not go out again in the next 8 days.';
    if (state === 'now') return { state: 'Open now', next: until ? `Until ${dayOf(w.next) === dayOf(d.now) ? '' : dayWord(w.next, d.now) + ' '}${until}.` : 'It does not close in the next 8 days.', line: `The app may go out now${until ? `, until ${until}` : ''}.` };
    if (state === 'testing') return { state: 'Being tested', next: `It goes out if its tests pass${until ? ` before ${until}` : ''}.`, line: `A release is being tested. It goes out if its tests pass${until ? ` before ${until}` : ''}.` };
    if (state === 'used') return { state: 'Already used', next: `${went ? `It went out at ${clock(went)}.` : 'These hours had their release.'} ${again}`, line: `${went ? `The app went out at ${clock(went)}.` : 'These hours had their release.'} ${again}` };
    if (state === 'late') return { state: 'Too late to start', next: `The hours close at ${until}. ${again}`, line: `It is too late to start a release before ${until}. ${again}` };
    return { state: 'Closed now', next: at ? `Opens ${at}.` : 'It does not open in the next 8 days.', line: at ? `The app can next go out ${at}.` : 'The app does not go out in the next 8 days.' };
  }
  function behind(d) {
    const { need, once } = d.window.start, y = d.window.why;
    return [[y && `Closed while a job of the app runs or is due within ${y.due} minutes${and([y.review && 'before the daily review', y.gap && `in gaps under ${y.gap} minutes`].filter(Boolean)).replace(/^./, ', $&')}.`,
      y && y.first && d.window.week.some(x => x.day.endsWith('-01')) && 'On the 1st it opens after the monthly jobs.'].filter(Boolean).join(' '),
      need && `A release needs ${need} open minutes to start${once ? '. Each open stretch has one at most' : ''}.`].filter(Boolean);
  }

  function rule(r, d) {
    const state = r.state ? r.state(d) : said(d, r.words, r.place === 'free' ? 'free' : r.part && r.part(d) ? 'part' : 'words');
    const lost = r.state && state === 'unknown' && r.id !== 'push';
    return { id: r.id, place: r.place, name: r.name, state, word: STATES[state][0], mark: STATES[state][1], short: lost ? 'Its limit cannot be read' : r.short(d), say: lost ? 'What it is held to cannot be read.' : r.say(d), lately: (r.lately && r.lately(d)) || null, from: (typeof r.from === 'function' ? r.from(d) : r.from) || null, but: (r.but && r.but(d)) || null,
      quote: (r.words && d.words && d.words[r.words]) || null, tries: (r.tries || []).map(n => d.tried[n]).filter(Boolean) };
  }

  /* the hours of the app: is it open, until when, and a week of them */
  function hours(d) {
    const w = d.window;
    if (!w) return null;
    const cut = list => (list || []).map(([a, b]) => ({ left: a / FULL * 100, width: (b - a) / FULL * 100, name: `${hm(a)} to ${hm(b)}` }));
    const other = w.week.some(x => x.written && JSON.stringify(x.written) !== JSON.stringify(x.open));
    const now = (Date.parse(d.now) + IST) % DAY, says = list => list.map(([a, b]) => `${hm(a)} to ${hm(b)}`).join(', '), { state, next } = release(d);
    const note = w.agree === false ? 'The runner and the script that tells sessions the hours do not hold the same hours. The runner’s are drawn: it does the pushing.' : other ? 'Your instructions list other hours (the thin grey bars). Only the hours that the code holds count.' : null;
    const behindIt = [note && 'a difference in the hours', w.pushes && w.pushes.n && 'what went out'].filter(Boolean);
    return {
      open: w.open, start: w.start.state, state, next,
      more: ['The whole week', ...behindIt].join(', ').replace(/, (?=[^,]*$)/, ', and '),
      week: w.week.map((x, i) => { const name = i ? dayName(x.day).replace(/ \w+$/, '') : 'Today', told = x.open.length ? says(x.open) : 'closed all day'; return { day: x.day, name, says: told, line: `${name}: ${told}.`, open: cut(x.open), written: other ? cut(x.written) : [], now: i ? null : now / DAY * 100 }; }),
      other, note,
      rules: behind(d), pushes: pushed(d), outside: outside(d),
    };
  }

  /* which model does which work, and what really ran */
  function models(d) {
    const { light, money, checker } = d.models, name = m => m.model ? modelName(d.pins[m.model] || m.model) : 'Not known', row = (few, what, m) => ({ few, what, name: name(m), family: family(m.model), effort: EFFORT[m.effort] || 'effort not known' });
    const rows = [row('Light work', 'Light work', light), row('Money, and fresh reviews', 'Work that decides about money, and every fresh review', money),
      row(`Check of ${light.model ? modelName(light.model) : 'the light model'}’s code`, 'The check of code that ' + (light.model ? modelName(light.model) : 'the light model') + ' wrote', checker)];
    if (!d.ran) return { rows, ran: null, more: 'Effort of each' };
    // a light story that waits for its review runs on the light model with the reviewer's effort: the runner's own rule
    const right = r => (r.asked === light.model && [light.effort, money.effort].includes(r.effort)) || (r.asked === money.model && r.effort === money.effort);
    const pin = r => d.pins[r.asked] || '', other = d.ran.by.filter(r => r.model && /\d/.test(pin(r)) && modelName(r.model) !== modelName(pin(r))).reduce((n, r) => n + r.n, 0);
    const by = {}, off = d.ran.by.filter(r => !right(r)).reduce((n, r) => n + r.n, 0);
    for (const r of d.ran.by) { const f = by[family(r.model || r.asked)] = by[family(r.model || r.asked)] || { n: 0, of: {} }; f.n += r.n; const v = modelName(r.model || r.asked); f.of[v] = (f.of[v] || 0) + r.n; }
    const N = d.ran.n;
    return { rows, more: 'Effort, and what really ran' + (off ? `: ${off} of ${N} not as set` : ''), ran: { n: N, days: d.ran.days, off, other: other ? `${other} ran on another version than the one named here.` : null, parts: ['opus', 'sonnet', 'haiku', 'unknown'].filter(f => by[f]).map(f => ({ family: f, n: by[f].n, says: Object.entries(by[f].of).sort((a, b) => b[1] - a[1]).map(([v, n]) => `${v}: ${n}`).join(', ') })),
      says: !N ? `No phase ran in the last ${d.ran.days} days.` : `${some(N, 'phase')} in the last ${d.ran.days} days, ${!off ? (N === 1 ? 'on the model and effort set here' : 'all on the model and effort set here') : `${off} on a model or effort that is not set here`}.` } };
  }

  /* what it does when it waits or is stuck; a number that was not found is left out, and said */
  function waits(d) {
    const l = d.limits, all = [
      [l.phases, some(l.phases, 'phase'), 'in one start, if you name no number.', 'phases in one start'],
      [l.limit_retry, `${l.limit_retry} min`, 'between two tries while the usage limit holds.', 'tries at a usage limit'],
      [l.prompt_alert, `${l.prompt_alert} min`, 'on a question for permission. Then your phone gets a message.', null, 'on a question for permission'],
      [l.idle != null && l.nudges != null ? 1 : null, `${l.idle} min`, `idle, with nothing it waits for. Then it is reminded, ${l.nudges === 1 ? 'once' : l.nudges + ' times'} at most.`, 'reminders'],
      [l.stuck, `${l.stuck} min`, 'idle with nothing running. Then your phone gets a message.', null, 'idle with nothing running'],
      !d.on.evening ? [1, 'Off', 'The evening reading of production’s errors is switched off.', 'the evening reading, which is off'] : [l.evening && l.causes, l.evening, `every evening production’s errors are read. At most ${l.causes} causes go to a session.`, 'the evening reading'],
    ];
    // `calls`: what sends the phone a message; the others are only named at first
    const list = all.filter(x => x[0] != null).map(([, value, text, name, calls]) => ({ value, text, name, calls: calls || null })), others = list.filter(x => !x.calls);
    return { list, rest: others.length ? `${others.length} more: ${others.map(x => x.name).join(', ')}` : null, lost: all.length - list.length };
  }

  const FIRST = 3;                                       // decisions named at first; the others are counted
  const slug = name => 'd-' + name.toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');
  function until(g, now) {
    const today = dayOf(now), names = (g.until || []).map(n => /^\d{4}-\d\d-\d\d$/.test(n) ? dayName(n, today) : n), days = (g.until || []).every(n => /^\d{4}-/.test(n));
    return g.holds === 'standing' ? 'Holds until you change it' : g.ends ? (g.holds === 'past' ? `Ended ${dayWord(g.ends, now)} at ${clock(g.ends)}` : `Until ${dayWord(g.ends, now)} at ${clock(g.ends)}`) : g.holds === 'past' ? 'Its time is over; it is cleared away in the evening' : g.holds === 'until' ? (days ? `Until the end of ${names[names.length - 1]}` : `Until ${and(names)} ${names.length > 1 ? 'are' : 'is'} done`) : 'How long it holds is not written';
  }
  function decisions(d) {
    if (!d.grants) return null;
    const list = d.grants.map(g => ({ id: slug(g.name), name: g.name, day: g.day && dayName(g.day, dayOf(d.now)).replace(/^\w+ /, ''), holds: g.holds, says: until(g, d.now), text: g.text }));
    const groups = [['now', 'For now', list.filter(g => g.holds !== 'standing' && g.holds !== 'past')], ['standing', 'Until you change them', list.filter(g => g.holds === 'standing')], ['ended', 'Ended', list.filter(g => g.holds === 'past')]].filter(g => g[2].length).map(([key, name, of]) => ({ key, name, list: of }));
    const all = groups.flatMap(g => g.list), first = all.slice(0, FIRST), left = all.slice(FIRST);
    return { all: list, groups, first, rest: !left.length ? null : first.some(g => g.holds === 'standing') || left.some(g => g.holds !== 'standing') ? `Show all ${all.length}` : `${left.length} more, which hold until you change them` };
  }
  /* what it must ask for: its name, and after a colon the examples */
  const big = text => text[0].toUpperCase() + text.slice(1);
  const asking = list => list && list.length ? list.map(a => { const [, name, more] = /^([^:]*)(?:: (.*))?$/s.exec(a) || [null, a]; return { name: big(name), more: more ? big(more) : null }; }) : null;

  const LOST = { instructions: 'your written instructions', product: 'the product’s own guards', account: 'the account’s settings', checker: 'the checker’s settings', window: 'the hours of the app', pushes: 'the record of pushes', guards: 'the command guards', log: 'the harness log' };

  function view(d) {
    const rules = RULES.map(r => rule(r, d)), of = (...s) => rules.filter(r => s.includes(r.state)), limits = rules.filter(r => r.place !== 'free');
    const bad = of('gap', 'off'), held = limits.filter(r => r.state === 'code').length, h = hours(d), waiting = waits(d);
    // the marks with their counts, said once: what it must ask for is no rule of the list, and is only written as well
    const many = mark => limits.filter(r => r.mark === mark).length, asks = asking(d.asks), n = (asks || []).length, only = many('note');
    const written = [only && `${only} ${only === 1 ? 'limit' : 'limits'}`, n && (n === 1 ? 'the 1 thing' : `all ${n} things`) + ' it must ask you'].filter(Boolean).join(', and ');
    const key = [['lock', many('lock') && `${many('lock')} held by code`], ['half', many('half') && `${many('half')} held in part`], ['note', written && `Only written: ${written}`], ['gap', many('gap') && `${many('gap')} not held`], ['thin', many('thin') && `${many('thin')} cannot be told`]]
      .filter(k => k[1]).map(([mark, says]) => ({ mark, says }));
    const low = name => name[0].toLowerCase() + name.slice(1);
    const out = h ? release(d).line : 'When the app may go out cannot be read.';
    const alone = d.on.bypass && rules[0].state === 'free';
    const lost = d.unread.map(k => LOST[k] || k), unsure = rules.filter(r => ['unknown', 'gone'].includes(r.state)).length;
    return {
      now: d.now, account: d.account, rules, bad, places: PLACES.map(([key, name]) => ({ key, name, list: rules.filter(r => r.place === key) })), asks, key, hours: h, models: models(d), waits: waiting, decisions: decisions(d),
      headline: bad.length ? `${bad.length === 1 ? 'One guard does' : `${bad.length} guards do`} not hold: ${and(bad.map(r => low(r.name)))}.` : `${alone ? (n ? `It works by itself, and asks you for ${some(n, 'thing')}.` : 'It works without asking you.') : 'Whether it works without asking you cannot be told.'} Code holds ${held} of its ${limits.length} limits.`,
      subLine: [unsure && `${some(unsure, 'rule')} cannot be told.`, out].filter(Boolean).join(' '),
      warn: lost.length ? `${and(lost)[0].toUpperCase()}${and(lost).slice(1)} cannot be read, so a part of the page is missing.` : waiting.lost ? `${some(waiting.lost, 'number')} could not be found where ${waiting.lost === 1 ? 'it was' : 'they were'} kept, and ${waiting.lost === 1 ? 'is' : 'are'} left out.` : null,
      reach: d.chats ? 'The command guard holds the autopilot and your own chats.' : 'The command guard holds the autopilot’s sessions. A chat that you start yourself does not have it.',
    };
  }

  const api = { view, modelName, slug, hm };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.RuleLogic = api;
})(this);
