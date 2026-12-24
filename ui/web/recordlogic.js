/* The Track record page's sums: the estimates of track.py in, what the page says out. No DOM here, so the tests run it in node.
   Which estimate is judged is est_record.py's; here it is only put into words and places. The rules are in ../RULES.md; change both together. */
(function (root) {
  'use strict';
  const node = typeof module !== 'undefined' && module.exports;
  const S = node ? require('./sessionlogic.js') : root.SessionLogic, C = node ? require('./costlogic.js') : root.CostLogic;
  const P = node ? require('./pointlogic.js') : root.PointLogic, E = node ? require('./estimatelogic.js') : root.EstimateLogic;
  const { some, and, sized, JOB } = P, { percent } = C;
  const SAME = .05;                        // this near to the middle it came out as estimated
  const FAR = 4, AIR = 1.06;               // the scale follows a story up to this many times its middle; one past it stands at the edge
  const GROUPS = ['points', 'lane'], LANE = ['decision', 'light', 'unknown'];
  const WHAT = {
    units: { say: E.units, short: E.units, bare: E.num, range: E.unitRange, did: 'used', past: 'used more than' },
    hours: { say: E.hours, short: E.brief, bare: E.brief, range: E.hourRange, did: 'took', past: 'took longer than' },
  };
  const other = what => what === 'units' ? 'hours' : 'units';

  /* what became of a story whose estimate is not judged: its name, why, and the same for one story */
  const STANDS = {
    gone: ['Finished or off its list', 'Its use is read when the record is next filled.', 'It has finished or left its list since the record was last filled.'],
    begun: ['Under way', 'Judged once it is finished.', 'It is judged once it is finished.'],
    reopened: ['Opened again', 'Judged once it is finished again.', 'It was opened again, so it is judged once it is finished again.'],
    waits: ['Waiting to begin', 'Its estimate is fixed; it is judged once it is finished.', ''],
    late: ['Never judged: estimated too late', 'The estimate was made after the work had begun.', 'The estimate was made after the work had begun, so it proves nothing.'],
    partly: ['Never judged: partly done before', 'Part of the work was done before the estimate was made.', 'Part of the work was done before the estimate was made, so it proves nothing.'],
    unknown: ['Where it stands is not known', 'The lists of what waits cannot be read.', 'Where it stands cannot be read.'],
  };

  const date = text => S.date(S.dayOf(text));
  const clock = text => new Date(text).toLocaleTimeString('en-GB', { timeZone: 'Asia/Kolkata', hour: '2-digit', minute: '2-digit' });
  const moment = text => `${date(text)}, ${clock(text)}`;
  const nameOf = s => (s.title || s.id).replace(/`/g, '');
  const near = ratio => Math.abs(ratio - 1) <= SAME;
  const against = ratio => ratio < 1 ? `${percent(ratio)} of` : `${P.far(ratio)}`;
  const off = (ratio, middle) => near(ratio) ? 'as estimated' : `${against(ratio)} the ${middle} estimated`;
  const middleOf = (what, v) => WHAT[what].say(v).replace(/ units?$/, '');         // "3.5" beside other units, "2.0 hours"

  /* one judged story by one measure */
  function measured(s, what) {
    const e = s.estimate[what], used = s.used && s.used[what], ratio = used != null && e.mid ? used / e.mid : null;
    const landed = ratio == null || e.up == null || e.low == null ? null : used > e.up * (1 + 1e-9) ? 'over' : used < e.low * (1 - 1e-9) ? 'under' : 'inside';
    return { ...e, used, ratio, landed, from: e.low == null ? null : e.low / e.mid, to: e.up == null ? null : e.up / e.mid };
  }
  const miss = s => s.ratio > 0 ? Math.max(s.ratio, 1 / s.ratio) : Infinity;

  function jobsOf(s, what) {
    const of = (from, job) => ((from || {})[job] || {})[what] || 0;
    return Object.keys(JOB).map(job => ({ job, used: of(s.used && s.used.jobs, job), expected: of(s.estimate.jobs, job) })).filter(j => j.used || j.expected);
  }
  /* the job that lies farthest from what was expected of it, in the direction the story does */
  function why(s, what) {
    const { ratio, landed } = s, where = landed === 'over' ? 'Above its range. ' : landed === 'under' ? 'Below its range. ' : '', w = WHAT[what];
    if (near(ratio)) return '';
    const way = ratio > 1 ? 1 : -1, list = jobsOf(s, what);
    if (!list.length) return where.trim();
    const j = list.reduce((a, b) => (b.used - b.expected) * way > (a.used - a.expected) * way ? b : a), name = JOB[j.job];
    return where + (!j.used ? `No ${name.toLowerCase()}, ${w.short(j.expected)} expected.` : `${name} took ${w.short(j.used)}, ${j.expected ? w.bare(j.expected) : 'none'} expected.`);
  }

  /* how many came out below, above and as estimated: "3 used less than estimated, 2 more and 1 the same" */
  function came(list, what) {
    const n = list.length, less = list.filter(s => s.ratio < 1 && !near(s.ratio)).length, more = list.filter(s => s.ratio > 1 && !near(s.ratio)).length, did = WHAT[what].did;
    const parts = [[less, 'less'], [more, 'more'], [n - less - more, 'the same']].filter(([k]) => k).sort((a, b) => b[0] - a[0]);
    const first = word => word === 'the same' ? 'as much as estimated' : `${word} than estimated`;
    if (parts.length === 1) return `${n === 1 ? 'it' : n === 2 ? 'both' : `all ${n}`} ${did} ${first(parts[0][1])}`;
    return and([`${parts[0][0]} ${did} ${first(parts[0][1])}`, ...parts.slice(1).map(([k, word]) => `${k} ${word}`)]);
  }

  function headline(v, f, data, what) {
    const n = v.judged.length, line = data.line[what], w = WHAT[what];
    if (!data.stories.length) return 'No estimate has been kept yet.';
    if (!v.sessions.length) return 'Nothing matches. Loosen a filter to see the stories again.';
    if (f.on) {
      const [s] = v.sessions;
      if (v.sessions.length === 1) return n ? `${s.id} ${w.did} ${w.say(s.used[what])}, ${near(v.judged[0].ratio) ? 'as estimated' : `${against(v.judged[0].ratio)} the estimate`}.` : `${s.id} is estimated at ${w.say(s.estimate[what].mid)} and ${s.used ? 'is not judged' : 'cannot be judged yet'}.`;
      return n ? `Among these ${n === 1 ? 'only 1 story is judged:' : `${n} judged stories,`} ${came(v.judged, what)}.` : `None of these ${v.sessions.length} stories can be judged yet.`;
    }
    const all = data.stories.length;
    const wide = testOf(data, what).lines[1].state === 'not';        // more judged stories cannot mend that, so it is said first
    if (wide && line.passed == null) return `Not yet: the ranges are too wide to rely on. ${n ? `${n} of the ${data.cases} stories needed ${n === 1 ? 'is' : 'are'} judged.` : 'No estimate can be judged yet.'}`;
    if (!n) return `Too early to say: ${some(all, 'story')} ${all === 1 ? 'has an estimate, and it cannot' : 'have an estimate, and none can'} be judged yet.`;
    if (line.passed == null) return `Too few to say: ${n} judged, ${data.cases} needed. So far ${came(v.judged, what)}.`;
    const past = line.cases - line.under, stayed = `${line.under} of ${line.cases} stayed within their upper end`;
    if (!line.holds) return `No: ${past} of ${line.cases} ${w.past} the upper end of their estimate. The line is ${Math.round((1 - data.under) * 10)} in 10.`;
    return line.passed ? `Yes: ${stayed}, and that end is at most ${line.widest.toFixed(1)} times the middle.` : `Not yet: ${stayed}, but that end is up to ${line.widest.toFixed(1)} times the middle.`;
  }
  function subLine(v, f, data, what) {
    if (!data.stories.length) return 'Each story that waits gets one before its work begins.';
    const w = WHAT[what], n = v.judged.length, sum = key => v.judged.reduce((t, s) => t + s[key], 0), gone = v.sessions.filter(s => s.stands === 'gone').length, parts = [];
    if (n && !f.on && data.line[what].passed == null && testOf(data, what).lines[1].state === 'not') parts.push(`So far ${came(v.judged, what)}.`);
    if (!n && !f.on) parts.push(`${some(data.stories.length, 'story')} ${data.stories.length === 1 ? 'has' : 'have'} an estimate.`);
    const its = n > 1 ? v.sessions.filter(s => s.stands === 'judged').map(s => measured(s, other(what))).filter(m => m.ratio != null) : [], alike = n > 1 && its.length === n && came(its, what) === came(v.judged, what);
    if (alike && parts.length) parts[0] = parts[0].replace(/\.$/, `, by ${what === 'units' ? 'working time' : 'units'} as well.`);
    if (n > 1) {
      const used = sum('value'), mid = sum('mid');
      parts.push(`Together they ${w.did} ${w.say(used)}, ${off(used / mid, middleOf(what, mid))}.`);
      if (its.length && !alike) parts.push(`${what === 'units' ? 'By working time' : 'By units'}, ${came(its, other(what))}.`);
    }
    if (data.collected_at) parts.push(`From the log as of ${moment(data.collected_at)}.`);
    if (gone) parts.push(`${gone} ${n ? 'more' : 'of them'} ${gone === 1 ? 'has finished or left its list' : 'have finished or left their lists'} since.`);
    return parts.join(' ');
  }

  /* the line it has to pass, written before any estimate was judged (docs/ESTIMATOR.md) */
  function testOf(data, what) {
    const line = data.line[what], enough = line.passed != null, wide = enough ? line.widest : line.kept_widest, narrow = wide == null ? null : enough ? line.narrow : wide <= data.width + 1e-9;
    const w = WHAT[what], widest = narrow === false && data.stories.map(s => s.estimate[what]).find(e => e.up != null && Math.abs(e.up / e.mid - wide) < 1e-6);
    const example = widest ? `: an estimate of ${w.short(widest.mid)} may reach ${w.bare(widest.up)}, where ${w.bare(widest.mid * data.width)} is the most allowed` : '';
    const lines = [
      { state: !enough ? 'open' : line.holds ? 'met' : 'not', head: `At least ${Math.round(data.under * 10)} in 10 stay within their upper end`,
        text: enough ? `${line.under} of ${line.cases} did.` : `${line.cases ? `${line.under} of ${line.cases} so far` : 'None is judged yet'}. It takes ${data.cases} to say.` },
      { state: narrow == null ? 'open' : narrow ? 'met' : 'not', head: `The upper end is at most ${data.width} times the middle`, text: wide == null ? 'No estimate has a range yet.' : `It is up to ${wide.toFixed(1)} times${example}.` },
    ];
    const faults = [enough && !line.holds && 'too many went past the upper end', narrow === false && 'its ranges are too wide'].filter(Boolean);
    return { lines, says: enough ? (faults.length ? `It fails: ${and(faults).replace(' and ', ', and ')}.` : 'It passes.') : narrow === false ? 'It cannot pass as it is: its ranges are too wide.' : 'Too few to say yet.' };
  }

  function pastOf(data, what) {
    const rows = data.past.filter(p => p.measure === what);
    if (!rows.length) return null;
    const over = p => 1 - p.under, failed = rows.some(p => p.verdict === 'failed'), high = rows.some(p => over(p) > 1 - data.under + 1e-9);
    const middle = list => { const i = (list.length - 1) / 2; return (list[Math.floor(i)] + list[Math.ceil(i)]) / 2; };
    const too = testOf(data, what).lines[1].state === 'not' ? ' too' : '';
    const less = rows.every(p => p.used.filter(r => r < 1 && !near(r)).length > p.used.length / 2);
    return {
      says: rows.every(p => p.verdict === 'passed') ? 'It passed there.' : !failed ? 'Too few past runs to say.' : high ? 'It failed there: the real use was too often higher.' : `It failed there${too}: the ranges are too wide${less ? `, and most runs ${WHAT[what].did} less${what === 'hours' ? ' time' : ''} than estimated` : ''}.`,
      from: Math.min(-.15, ...rows.flatMap(p => p.places)) - .05, to: Math.max(2.15, ...rows.flatMap(p => p.places)) + .05,
      rows: rows.map(p => ({ of: p.of, name: `Runs of ${p.of} stories`, places: p.places, typical: near(middle(p.used)) ? 'as estimated' : `${against(middle(p.used))} the middle`,
        text: [p.verdict === 'too few to say' && 'Too few separate runs to say.', `${over(p) > 1e-9 ? `${percent(over(p))} passed their` : 'None passed its'} upper end, ${percent(p.places.filter(x => x < -1e-9).length / p.places.length)} came out below the lower one.`,
          `The upper end was up to ${p.widest.toFixed(1)} times the middle.`, `${p.verdict === 'too few to say' ? 'Only ' : ''}${p.separate} of the ${p.runs} runs are fully separate; the others share stories.`].filter(Boolean).join(' ') })),
    };
  }

  function openOf(list, what) {
    const w = WHAT[what];
    return Object.keys(STANDS).map(key => ({ key, name: STANDS[key][0], text: STANDS[key][1], stories: list.filter(s => s.stands === key).map(s => {
      const e = s.estimate[what];
      return { id: s.id, name: nameOf(s), sub: [s.title && s.id, s.size == null ? 'no size' : sized(s.size)].filter(Boolean).join(' · '), big: w.short(e.mid), range: e.up == null ? 'no range' : `${w.bare(e.low)} to ${w.bare(e.up)}` };
    }) })).filter(g => g.stories.length);
  }

  /* larger sizes estimated lower than a smaller one, by the newest estimate of each size, and why: a size with too few finished stories is
     estimated like any story, else the recent stories of the size say so. `points`: the Points page has something to show of it */
  function smallerOf(data, what) {
    const w = WHAT[what], by = new Map(), lower = (x, y) => y.mid < x.mid && w.bare(x.mid) !== w.bare(y.mid);
    for (const s of [...data.stories].sort((a, b) => a.estimate.made_at < b.estimate.made_at ? -1 : 1)) if (s.size != null && s.estimate.alike != null) by.set(s.size, { size: s.size, mid: s.estimate[what].mid, few: s.estimate.alike < data.few });
    const sizes = [...by.values()].sort((a, b) => a.size - b.size), under = x => sizes.filter(y => y.size > x.size && lower(x, y));
    const from = sizes.filter(x => under(x).length).sort((a, b) => b.mid - a.mid)[0];
    if (!from) return null;
    const list = under(from), few = [from, ...list].filter(x => x.few), recent = from.few ? [] : list.filter(x => !x.few);
    return { points: recent.length > 0, text: [`A larger story is not always estimated higher: ${and([from, ...list].map(x => `${sized(x.size)} at ${w.short(x.mid)}`)).replace(' and ', ', ')}.`,
      recent.length && `Recent stories count most, and recent ones of ${and(recent.map(x => sized(x.size)))} ${w.did} less${what === 'hours' ? ' time' : ''} than recent ones of ${sized(from.size)}.`,
      few.length && `Too few finished stories have ${and(few.map(x => sized(x.size)))}, so one of that size is estimated like any story.`].filter(Boolean).join(' ') };
  }

  /* data: track.py's; chosen: the app's filter; what: units or hours; land: which of the judged ones are listed */
  function view(data, chosen, what = 'units', land = 'all') {
    const c = chosen || {}, w = WHAT[what], f = { story: c.story || null, words: (c.q || '').trim().toLowerCase().split(/\s+/).filter(Boolean) };
    for (const g of GROUPS) f[g] = c[g] || [];
    f.on = !!(f.story || f.words.length || GROUPS.some(g => f[g].length));
    const key = (s, g) => String(g === 'lane' ? s.lane || 'unknown' : s.size);
    const fits = (s, skip) => GROUPS.every(g => g === skip || !f[g].length || f[g].includes(key(s, g))) && (!f.story || s.id === f.story) && f.words.every(x => `${s.id} ${s.title || ''}`.toLowerCase().includes(x));
    const facets = {};
    for (const g of GROUPS) {
      const there = new Set([...data.stories.filter(s => g === 'lane' || s.size != null).map(s => key(s, g)), ...f[g]]), keys = g === 'lane' ? LANE.filter(k => there.has(k)) : [...there].sort((a, b) => a - b);
      facets[g] = keys.map(k => ({ key: k, on: f[g].includes(k), count: data.stories.filter(s => key(s, g) === k && fits(s, g)).length, ...(g === 'points' ? { name: sized(+k) } : {}) }));
    }
    const seen = data.stories.filter(s => fits(s));
    const judge = list => list.filter(s => s.stands === 'judged').map(s => ({ ...s, ...measured(s, what) })).filter(s => s.ratio != null);
    const judged = judge(seen).map(s => ({ ...s, value: s.used, used: undefined, all: s })).sort((a, b) => miss(b) - miss(a) || (a.id < b.id ? -1 : 1));
    const every = judge(data.stories), top = Math.max(1, ...every.flatMap(s => [s.to || 0, s.ratio <= FAR ? s.ratio : 0])) * AIR;       // of all stories, so that a filter moves nothing
    const ranged = judged.filter(s => s.landed), tally = { all: judged.length, ...Object.fromEntries(['over', 'inside', 'under'].map(k => [k, ranged.filter(s => s.landed === k).length])) };
    const list = judged.filter(s => land === 'all' || s.landed === land).map(s => ({
      id: s.id, name: nameOf(s), sub: [s.title && s.id, s.size == null ? 'no size' : sized(s.size)].filter(Boolean).join(' · '), ratio: s.ratio, landed: s.landed, from: s.from, to: s.to, beyond: s.ratio > top,
      big: w.short(s.value), off: off(s.ratio, w.bare(s.mid)), why: why({ ...s, used: data.stories.find(x => x.id === s.id).used }, what),
    }));
    const v = { what, judged, sessions: seen, facets, filtered: f.on, narrowed: false, find: 'Task or word', to: '#tr-list', show: seen.length ? `Show ${some(seen.length, 'story')}` : 'No story matches',
      list, tally, top, tallyLine: ranged.length ? `${tally.inside} of ${ranged.length} landed inside ${ranged.length === 1 ? 'its' : 'their'} range${[[tally.over, 'above'], [tally.under, 'below']].filter(([k]) => k).map(([k, w]) => `, ${k} ${w}`).join('')}.` : '',
      test: testOf(data, what), past: pastOf(data, what), open: openOf(seen, what), smaller: smallerOf(data, what) };
    v.to = judged.length ? '#tr-list' : v.open.length ? '#tr-open' : null;
    v.headline = headline({ ...v, judged: judged.map(s => ({ ...s, used: { [what]: s.value } })) }, f, data, what);
    v.subLine = subLine(v, f, data, what);
    return v;
  }

  /* one story: both measures, the chosen one job by job, and when */
  function one(data, id, what = 'units') {
    const s = data.stories.find(s => s.id === id);
    if (!s) return null;
    const w = WHAT[what], m = measured(s, what), judged = s.stands === 'judged' && m.ratio != null, LAND = { over: ' That is above its range.', under: ' That is below its range.', inside: ' That is inside its range.' };
    const said = judged ? `It ${w.did} ${w.say(m.used)}, ${off(m.ratio, middleOf(what, m.mid))}.${LAND[m.landed] || ''}`
      : s.used ? `It ${w.did} ${w.say(m.used)}; the estimate said ${w.say(m.mid)}. ${STANDS[s.stands][2]}`
        : `It is estimated at ${w.say(m.mid)}${m.up == null ? '' : `, likely ${w.range(m).replace(/ units$/, '')}`}. ${STANDS[s.stands][2]}`;
    return {
      id: s.id, name: nameOf(s), titled: !!s.title, where: s.where, size: s.size, lane: s.lane, judged, stands: s.stands, state: judged ? 'Judged' : ['late', 'partly'].includes(s.stands) ? 'Not judged' : STANDS[s.stands][0], said: said.trim(),
      measures: ['units', 'hours'].map(k => { const x = measured(s, k), say = WHAT[k]; return { what: k, used: x.used == null ? null : say.say(x.used), estimate: say.say(x.mid), range: x.up == null ? null : say.range(x), ratio: x.ratio, from: x.from, to: x.to,
        top: Math.max(1, x.to || 0, Math.min(x.ratio || 0, FAR)) * AIR, beyond: x.ratio > Math.max(1, x.to || 0, FAR) * AIR }; }),
      jobs: jobsOf(s, what), when: `Estimated on ${moment(s.estimate.made_at)}, from ${some(s.estimate.known, 'finished story')}.` + (s.first ? ` Its work began on ${moment(s.first)} and ended on ${moment(s.last)}.` : ''),
      again: s.again.map(a => `${moment(a.made_at)}: ${w.say(a[what].mid)}${a.size == null ? '' : `, sized ${sized(a.size)}`}`),
    };
  }

  const amount = (what, v) => WHAT[what].short(v);
  const api = { view, one, amount };
  if (node) module.exports = api;
  else root.RecordLogic = api;
})(this);
