"""The harness's pages on a phone (MOB-3): long tables are cards, charts can be read at 360 px, and what opens to be read fills the screen.

The real server on invented data, headless Chromium with a finger. `PARTS=slide,many` runs only those parts of the script, for a single test. Skipped where Playwright is not installed.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ui"))
sys.path.insert(0, str(ROOT / "tests"))

import server  # noqa: E402
from test_ui_browser import MODULES, playwright_here  # noqa: E402
from test_ui_phone import every_page  # noqa: E402
from test_ui_trends_browser import trends_log  # noqa: E402

SCRIPT = r"""
const { chromium } = require('playwright');
const base = process.argv[1], weeks = process.argv[2], out = {}, errors = [];
(async () => {
  const browser = await chromium.launch({ args: ['--disable-3d-apis'] });
  const open = async (path, width = 360, height = 800, answer) => {
    const phone = width < 1000;
    const c = await browser.newContext({ viewport: { width, height }, isMobile: phone, hasTouch: phone, serviceWorkers: 'block' });
    const p = await c.newPage();
    p.setDefaultTimeout(8000);
    p.setDefaultNavigationTimeout(30000);
    p.on('pageerror', e => errors.push(String(e)));
    if (answer) await p.route(answer[0], async r => r.fulfill({ json: answer[1](await (await r.fetch({ url: r.request().url().replace('?first=1', '') })).json()) || {} }));
    // the six invented weeks end on that day
    if (path.startsWith(weeks)) await p.route(u => /\/(sessions|cost|trends)\.json/.test(u.href), async r => r.fulfill({ json: { ...await (await r.fetch({ url: r.request().url().replace('?first=1', '') })).json(), now: '2025-04-09T09:05:00Z' } }));
    await p.goto(path.startsWith('http') ? path : base + path);
    await p.waitForSelector('#page[aria-busy=false]', { state: 'attached', timeout: 30000 });
    await p.waitForTimeout(150);
    return p;
  };
  const settle = p => p.waitForTimeout(250);
  const shut = p => p.context().close();
  // a finger put down on a box at `from`, moved to `to` (parts of its width), and lifted
  const slide = async (p, box, from, to) => {
    await p.locator(box).scrollIntoViewIfNeeded();
    await p.evaluate(s => document.querySelector(s).scrollIntoView({ block: 'center' }), box);
    const r = await p.locator(box).boundingBox(), cdp = await p.context().newCDPSession(p), y = r.y + r.height / 2;
    const at = x => [{ x: r.x + r.width * x, y }];
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchStart', touchPoints: at(from) });
    for (let k = 1; k <= 8; k++) await cdp.send('Input.dispatchTouchEvent', { type: 'touchMove', touchPoints: at(from + (to - from) * k / 8) });
    await cdp.send('Input.dispatchTouchEvent', { type: 'touchEnd', touchPoints: [] });
    await settle(p);
  };
  const screen = p => p.evaluate(() => {
    const d = document.querySelector('#detail'), r = d.getBoundingClientRect(), back = d.querySelector('.dx').getBoundingClientRect(), first = [...d.children].find(e => !e.matches('.dtop')).getBoundingClientRect();
    return { open: !d.hidden, top: r.top, left: r.left, over: innerHeight - r.bottom, wide: innerWidth - r.width, round: getComputedStyle(d).borderTopLeftRadius,
      back: back.bottom <= innerHeight && back.top > innerHeight / 2, first: first.top, held: document.querySelector('#main').inert };
  });

  const lines = e => { const r = document.createRange(); r.selectNodeContents(e); return new Set([...r.getClientRects()].map(q => Math.round(q.top))).size; };
  const parts = {
  names: async () => {
  // 1. the tasks under Tonight's headline: one line, which opens them; twelve tasks, one with a long name and three sessions
  const LONG = "the other lane (WEB-36, -26, -8, CLEAN-008), record and merge";
  const twelve = g => {
    const one = g.sessions[0], add = (id, story, more) => g.sessions.push({ ...one, id, story, result: 'done', finished: true, done_items: ['Built the first part of <b>it</b>, and wrote down why it is so and what comes after it.'], ...more });
    for (let i = 0; i < 9; i++) add('t' + i, 'API-' + (10 + i));
    for (let i = 0; i < 3; i++) add('l' + i, LONG, { result: 'handed', finished: false, step: 'part ' + i, start: one.start + 20 * i, end: one.start + 20 * i + 15, done_items: [['Read it.'], ['Wrote the rest.'], []][i] });
    return g;
  };
  let p = await open('?night=2025-03-09', 360, 800, ['**/night.json*', twelve]);
  const names = p.locator('#names'), rows = () => p.locator('#detail .tk').evaluateAll(all => all.map(b => ({ text: b.innerText.replace(/\s+/g, ' ').trim(), name: (b.querySelector('.name') || {}).textContent, tall: b.offsetHeight, cut: b.scrollHeight - b.offsetHeight, line: getComputedStyle(b.closest('.tkr') || b).borderTopWidth })));
  const now = async () => ({ hidden: await p.locator('#detail').isHidden(), title: await p.locator('#detail h2').first().innerText().catch(() => ''), back: await p.locator('#detail .dx').innerText().catch(() => ''), whole: await p.locator('#detail').evaluate(d => d.classList.contains('whole')), focus: await p.evaluate(() => document.activeElement.dataset.k || document.activeElement.tagName), url: p.url().split('/').pop(), filter: await p.locator('.chips').innerText() });
  // two tasks with titles from the plan, one longer than the screen: it wraps
  const few = g => { twelve(g); g.sessions = g.sessions.filter(x => ['t0', 't1'].includes(x.id));
    g.around = { commits: 0, open: { words: 0, checks: 0, recent: 0 }, tasks: { 'API-10': { title: 'A long title that the plan gives this task, much longer than a phone is wide' }, 'API-11': { title: 'A short one' } } }; return g; };
  out.titled = [];
  for (const w of [360, 768]) {
    const q = await open('?night=2025-03-09', w, 800, ['**/night.json*', few]);
    out.titled.push(await q.evaluate(() => { const nn = [...document.querySelectorAll('#names .nn')]; return { over: document.querySelector('#main').scrollWidth - innerWidth, ends: Math.max(...nn.map(n => n.getBoundingClientRect().right)) <= innerWidth,
      text: nn.map(n => n.textContent), id: parseFloat(getComputedStyle(nn[0].querySelector('.id')).fontSize) }; }));
    await shut(q);
  }
  out.names = { tall: (await names.boundingBox()).height, say: (await names.innerText()).trim() };
  out.inline = await (async () => { const q = await open('?night=2025-03-09', 1440, 900); const t = (await q.locator('#names').innerText()).replace(/\s+/g, ' ').trim(); await shut(q); return t; })();
  await names.locator('button').first().tap(); await settle(p);
  out.namesOpen = { ...await screen(p), rows: await rows(), heads: await p.locator('#detail h3').allInnerTexts() };
  // one session: it opens; its way back, or the phone's, leads to the tasks
  await p.locator('#detail .tk', { hasText: 'API-13' }).tap(); await settle(p);
  out.steps1 = [await now()];
  await p.locator('#detail .dx').tap(); await settle(p);
  out.steps1.push(await now());
  await p.locator('#detail .tk', { hasText: 'API-13' }).tap(); await settle(p);
  await p.goBack(); await settle(p);
  out.steps1.push(await now());
  // more than one: they are listed, and each opens
  await p.locator('#detail .tk', { hasText: 'other lane' }).tap(); await settle(p);
  out.steps3 = [{ ...await now(), rows: await rows() }];
  await p.locator('#detail .tk').nth(1).tap(); await settle(p);
  out.steps3.push(await now());
  for (let i = 0; i < 3; i++) { await p.goBack(); await settle(p); out.steps3.push(await now()); }
  await shut(p);
  },

  // the phone's own Back, level by level: every step was added by the tap that opened its level, none on the way back
  history: async () => {
  const p = await open('?night=2025-03-09', 360, 800, ['**/night.json*', g => {
    const one = g.sessions[0], add = (id, story, more) => g.sessions.push({ ...one, id, story, result: 'done', finished: true, ends: null, ...more });
    for (let i = 0; i < 9; i++) add('t' + i, 'API-' + (10 + i), i === 5 ? { ends: 'done (stopped, nothing built)' } : {});
    for (let i = 0; i < 3; i++) add('l' + i, 'API-70', { result: 'handed', finished: false, step: 'part ' + i, start: one.start + 20 * i, end: one.start + 20 * i + 15, ends: ['in progress', 'handed over', 'built, waits for its fresh review'][i] });
    add('z', 'API-71', { start: one.start + 200, end: one.start + 210 });
    g.needs_you = [{ story: 'API-70', id: 'l2', asked_at: '2025-03-09T15:00:00Z', since: 4, items: ['Choose one.', 'And another.'] }, { story: 'API-71', id: 'z', asked_at: '2025-03-09T15:10:00Z', since: 4, items: ['Choose two.'] }];
    return g;
  }]);
  const h = out.history = {};
  const see = () => p.evaluate(() => ({ title: document.querySelector('#detail').hidden ? null : document.querySelector('#detail h2').textContent, back: (document.querySelector('#detail .dx') || {}).textContent, deep: (history.state && history.state.layer && history.state.deep) || 0, added: window.added, left: !document.querySelector('#page') }));
  const tap = async s => { await p.locator(s).first().tap(); await settle(p); return see(); };
  const back = async (n = 1) => { await p.evaluate(k => history.go(-k), n); await settle(p); return see(); };
  await p.evaluate(() => { window.added = 0; const was = history.pushState; history.pushState = function (...a) { window.added++; return was.apply(this, a); }; });
  const down = async () => [await tap('#names .nall'), await tap('[data-k="task:API-70"]'), await tap('[data-k="in:l1"]')];
  h.down = await down();
  h.up = [await back(), await back(), await back()];
  // by the buttons on the screen, and the two ways mixed
  await down();
  h.buttons = [await tap('#detail .dx'), await tap('#detail .dx'), await tap('#detail .dx')];
  await down();
  h.mixed = [await tap('#detail .dx'), await back(), await tap('[data-k="task:API-70"]'), await back(), await back()];
  // a long press on Back takes all at once, and a step forward opens nothing
  await down();
  h.far = await back(3);
  await down();
  h.two = await back(2);
  h.forward = await back(-1);
  await back();
  // the arrows stay within the task, and end where it ends
  await down();
  const arrows = async () => [await p.locator('#detail p.mut').first().innerText(), await p.locator('[data-k="d:before"]').isDisabled(), await p.locator('[data-k="d:after"]').isDisabled(), await p.evaluate(() => document.activeElement.dataset.k)];
  h.arrows = [await arrows()];
  await tap('[data-k="d:after"]'); h.arrows.push(await arrows());
  await p.keyboard.press('ArrowRight'); await settle(p); h.arrows.push(await arrows());
  await tap('[data-k="d:before"]'); await tap('[data-k="d:before"]'); h.arrows.push(await arrows());
  h.all = [await p.locator('[data-k="d:all"]').count()];
  // loaded again three levels down: nothing is open, and no step is left over
  await p.reload(); await p.waitForSelector('#page[aria-busy=false]', { state: 'attached' }); await settle(p);
  h.reloaded = await see();
  // from the page itself: the way to all sessions of a task is its list
  await tap('[data-k=sessions]');
  await tap('[data-k="open:card:l1"]');
  h.direct = await see();
  h.all.push(await p.locator('[data-k="d:all"]').count());
  h.list = [await tap('[data-k="d:all"]'), await p.locator('#detail .tk').count(), await p.locator('.chips').innerText()];
  // another page from three levels down: Back leads from it to the night at once
  await tap('[data-k="in:l1"]');
  await p.evaluate(() => Shell.visit('rules')); await p.waitForTimeout(600);
  h.visited = [p.url().split('/').pop(), await see()];
  await back(); await p.waitForTimeout(400);
  h.returned = [p.url().split('/').pop(), await see()];
  // Forward finds the steps that were left of what was open: they open nothing, and what is opened there begins anew
  await back(-1); await p.waitForTimeout(400); await back(-1); await p.waitForTimeout(400);
  h.ahead = [p.url().split('/').pop(), await see(), await tap('#names .nall'), await tap('[data-k="task:API-70"]'), await tap('#detail .dx'), p.url().split('/').pop(), await tap('#detail .dx')];
  // a session opened from the questions: its task's list, not the questions again
  await tap('[data-k=questions]'); h.asked = [await see()];
  await tap('#detail [data-k="open:ask:l2"]'); await tap('[data-k="d:all"]'); h.asked.push(await see());
  await back(2); h.asked.push(await see());
  h.ends = await tap('#names .nall') && await p.locator('#detail .tk').evaluateAll(all => Object.fromEntries(all.map(b => [b.querySelector('.name').textContent, b.querySelector('.sub').textContent])));
  await shut(p);
  },

  full: async () => {
  let p;
  // 2. what opens to be read fills the screen, also held sideways; on a computer it stays beside the page
  out.full = {};
  for (const [name, path, one] of [['session', '?night=2025-03-09', '#late .open'], ['receipt', 'proof', '#receipts .tk'], ['problem', 'alerts', '#problems button.al']]) {
    for (const [w, h] of [[360, 800], [390, 844], [800, 360]]) {
      p = await open(path, w, h);
      await p.locator(one).first().tap(); await settle(p);
      out.full[name + ' ' + w] = await screen(p);
      if (w === 390) { await p.goBack(); await settle(p); out.full[name + ' back'] = await p.evaluate(() => document.querySelector('#detail').hidden); }
      await shut(p);
    }
  }
  p = await open('?night=2025-03-09', 1440, 900);
  await p.locator('#late .open').first().click(); await settle(p);
  out.beside = await p.evaluate(() => { const r = document.querySelector('#detail').getBoundingClientRect(); return [r.width, document.querySelector('#main').inert]; });
  await shut(p);
  },

  cards: async () => {
  // 3. a session's card has no empty line in it
  let p = await open('sessions');
  out.cards = await p.locator('#list .ses').evaluateAll(all => all.slice(0, 8).map(s => {      // from the words of one line to the words of the next
    const words = e => { const r = document.createRange(); r.selectNodeContents(e); return r.getBoundingClientRect(); };
    return words(s.querySelector('.who')).top - words(s.querySelector('.name')).bottom;
  }));
  await shut(p);
  },

  trends: async () => {
  let p;
  // 4. Trends: the comparison is cards, every week's name is whole, each small chart says its figures
  for (const width of [360, 390]) {
    p = await open(weeks + 'trends', width);
    out['trends' + width] = await p.evaluate(`(() => {
      const lines = ${lines}, rect = e => e.getBoundingClientRect(), table = document.querySelector('#against table');
      return {
        rows: [...table.querySelectorAll('tr')].filter(r => r.querySelector('th[scope=row]')).map(r => {
          const name = r.querySelector('th'), cells = [...r.querySelectorAll('td')];
          return { name: rect(name).width / rect(table).width, below: cells.every(c => rect(c).top >= rect(name).bottom - 1), said: cells.map(c => getComputedStyle(c, '::before').content) };
        }),
        roles: [table.getAttribute('role'), new Set([...table.querySelectorAll('tr')].map(r => r.getAttribute('role'))).size === 1],
        spans: document.querySelector('#against .spans') && document.querySelector('#against .spans').checkVisibility() ? document.querySelector('#against .spans').innerText : '',
        weeks: [...document.querySelectorAll('.weeks~.each')].map(f => [...f.children].map(lines)),
        minis: [...document.querySelectorAll('.like .mini')].map(m => ({
          bars: m.querySelectorAll('i:not(.nil)').length,
          said: [...m.querySelectorAll('b')].filter(b => b.checkVisibility()).map(b => { const r = document.createRange(); r.selectNodeContents(b); const q = r.getBoundingClientRect(), i = rect(b.parentElement.querySelector('i')); return { text: b.textContent, left: q.left, right: q.right, over: i.top - q.bottom, size: parseFloat(getComputedStyle(b).fontSize) }; }),
        })),
        ends: [...document.querySelectorAll('.like .from2')].filter(e => e.checkVisibility()).map(e => e.innerText.replace(/\\s+/g, ' ').trim()),
      };
    })()`);
    await shut(p);
  }
  p = await open(weeks + 'trends', 1440, 900);
  out.trendsWide = await p.evaluate(() => ({ minis: [...document.querySelectorAll('.like .mini b,.like .from2,#against .spans')].filter(b => b.checkVisibility()).length, table: getComputedStyle(document.querySelector('#against tr')).display }));
  await shut(p);
  },

  record: async () => {
  // 5. Track record: a story's name has the card's whole width and is not cut
  let p = await open('record');
  for (const b of await p.locator('#tr-list .fold button').all()) await b.click();
  out.record = await p.locator('button.tr-row').evaluateAll(all => all.map(r => {
    const wide = r.getBoundingClientRect(), name = r.querySelector('.name'), what = r.querySelector('.what').getBoundingClientRect(), fig = r.querySelector('.fig').getBoundingClientRect(), strip = r.querySelector('.tr-strip').getBoundingClientRect();
    return { wide: what.width / wide.width, cut: name.scrollHeight - name.clientHeight, order: fig.top >= what.bottom - 1 && strip.top >= fig.bottom - 1 };
  }));
  await shut(p);
  },

  models: async () => {
  // 6. Models: "a try" stays with its number
  let p = await open('models');
  for (const b of await p.locator('#md-jobs .fold button').all()) await b.click();
  out.tries = await p.evaluate(`(() => { const lines = ${lines}; return [...document.querySelectorAll('#md-jobs .md-facts span')].filter(s => /a try/.test(s.textContent) && !s.children.length).map(s => [s.textContent.trim(), lines(s)]); })()`);
  await shut(p);
  },

  slide: async () => {
  let p;
  // 7. a finger that slides along the bars reads them one after another, and the page does not think it a tap
  out.slide = {};
  for (const [name, path, box] of [['cost', 'cost', '#days .bars'], ['session', 'sessions?session=big', '#grow .bars'], ['health', 'health', '#peaks .bars'], ['trends', weeks + 'trends', '#per .bars']]) {
    p = await open(path);
    if (name === 'session') await p.locator('[data-k="part:size"]').click();
    const told = () => p.locator(box.split(' ')[0] + ' .told').first().innerText(), on = () => p.locator(box).evaluate(b => [...b.children].findIndex(x => x.classList.contains('on')));
    const before = await told(), hint = await p.locator(box.split(' ')[0] + ' .slide').isVisible();
    await slide(p, box, .15, .55);
    const n = await p.locator(box).evaluate(b => b.children.length);
    out.slide[name] = { before, after: await told(), on: await on(), want: Math.floor(.55 * n), pans: await p.locator(box).evaluate(b => getComputedStyle(b).touchAction), hint, still: await p.locator(box.split(' ')[0] + ' .slide').isVisible() };
    await shut(p);
  }
  },

  tremble: async () => {
  // a tap by a finger that trembles picks its bar, and a second one lets it go
  let p = await open('cost');
  const px = (await p.locator('#days .bars').boundingBox()).width, marked = () => p.locator('#days .bars .on').count();
  await slide(p, '#days .bars', .5, .5 + 4 / px);
  out.tremble = [await marked()];
  await slide(p, '#days .bars', .5, .5 + 4 / px);
  out.tremble.push(await marked());
  await shut(p);
  p = await open('cost', 1440, 900);
  out.wideHint = await p.locator('#days .slide').isVisible();
  await shut(p);
  },

  greys: async () => {
  let p = await open('cost', 360, 800, ['**/cost.json*', g => { g.sessions.push({ ...g.sessions[0], id: 'x1', kind: 'manual', story: 'WEB-1', work: 'outside', result: null }); g.rows.push([g.sessions.length - 1, ...g.rows[0].slice(1)]); g.sessions.push({ ...g.sessions[0], id: 'x2', kind: 'manual', story: null, work: null, result: null }); g.rows.push([g.sessions.length - 1, ...g.rows[0].slice(1)]); return g; }]);
  out.greys = await p.evaluate(() => Object.fromEntries([...document.querySelectorAll('#days .key span')].filter(s => /Beside|Chats/.test(s.textContent)).map(s => [/Beside/.test(s.textContent) ? 'outside' : 'unknown', s.querySelector('i').style.background])));
  await shut(p);
  },

  steps: async () => {
  // the calls of one session: the words over the whole width
  let p = await open('sessions?session=big');
  await p.locator('[data-k="part:size"]').click();
  out.fill = await p.locator('#fill dl>div').evaluateAll(all => all.filter(d => !/under/.test(d.textContent)).map(d => [parseFloat(d.querySelector('dd span').textContent), d.querySelector('.bar i').getBoundingClientRect().width / d.querySelector('.bar').getBoundingClientRect().width * 100]));
  await p.locator('[data-k="part:tools"]').click();
  out.steps = await p.locator('#steps li').evaluateAll(all => all.map(li => { const w = li.querySelector('div').getBoundingClientRect(), n = li.querySelector('strong').getBoundingClientRect(), r = document.createRange(), first = li.querySelector('p'); r.selectNodeContents(first); return [w.width / li.getBoundingClientRect().width, n.left - Math.max(...[...r.getClientRects()].map(q => q.right)), Math.abs(n.top - w.top) < 8]; }));
  await shut(p);
  },

  weekly: async () => {
  let p;
  // seven days or fewer: each is named, and no name runs into the next
  p = await open('cost', 360, 800, ['**/cost.json*', g => ({ ...g, now: new Date(Date.parse(g.hours[0].slice(0, 10) + 'T12:00:00Z') + 6 * 864e5).toISOString() })]);
  out.named = await p.locator('#days .each span').evaluateAll(all => { const at = all.map(e => { const r = document.createRange(); r.selectNodeContents(e); return r.getBoundingClientRect(); }); return [all.length, Math.min(...at.slice(1).map((q, i) => q.left - at[i].right))]; });
  await shut(p);
  // Cost over more days than a phone can show: the last 45 there, and it says so
  for (const days of [47, 80]) for (const [w, h] of [[360, 800], [1440, 900]]) {
    p = await open('cost', w, h, ['**/cost.json*', g => {
      const day = n => new Date(Date.parse(g.hours[0].slice(0, 10) + 'T12:00:00Z') + n * 864e5).toISOString();
      g.now = day(days);
      if (days === 47) { g.hours.push(day(46).slice(0, 13)); g.rows.push([g.rows[0][0], g.hours.length - 1, ...g.rows[0].slice(2)]); }       // used until yesterday; else long ago
      return g;
    }]);
    out[`long${days} ${w}`] = await p.evaluate(() => ({ title: document.querySelector('#days h2').innerText, n: document.querySelector('#days .bars').children.length, said: document.querySelector('#days').innerText, drawn: [...document.querySelectorAll('#days .bars i')].filter(i => i.offsetHeight).length, ends: document.querySelector('#days .ends').innerText.split('\n').length, h1: document.querySelector('h1').innerText }));
    await shut(p);
  }
  },

  many: async () => {
  let p;
  // 8. many days: never thinner bars than a phone can show
  const many = g => {
    const first = g.days[0], days = [], DAY = 864e5;
    for (let i = 80; i > 0; i--) days.push({ ...first, day: new Date(Date.parse(first.day + 'T12:00:00Z') - i * DAY).toISOString().slice(0, 10) });
    g.days = [...days, ...g.days];
    return g;
  };
  for (const [w, h] of [[360, 800], [1440, 900]]) {
    p = await open('health', w, h, ['**/health.json*', many]);
    out['many' + w] = await p.evaluate(() => ({ n: document.querySelector('#peaks .bars').children.length, step: document.querySelector('#peaks .bars').getBoundingClientRect().width / document.querySelector('#peaks .bars').children.length, said: document.querySelector('#peaks').innerText, ends: document.querySelector('#peaks .ends').innerText.split('\n') }));
    await shut(p);
  }
  },

  };
  // side by side, in one browser: the box allows no second
  const left = Object.keys(parts).filter(k => !process.env.PARTS || process.env.PARTS.split(',').includes(k));
  const lane = async () => { while (left.length) await parts[left.shift()](); };
  await Promise.all([lane(), lane()]);              // the server answers one at a time
  out.errors = errors;
  await browser.close();
  process.stdout.write(JSON.stringify(out));
})().catch(e => { console.error(e); process.exit(1); });
"""


@unittest.skipUnless(playwright_here(), "node with Playwright is not installed")
class PhonePages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        (Path(tmp.name) / "six").mkdir()
        six = server.make_server(0, db=trends_log(Path(tmp.name) / "six"), font=server.FONT)      # weeks enough for every chart of Trends
        threading.Thread(target=six.serve_forever, daemon=True).start()
        cls.addClassCleanup(six.server_close)
        cls.addClassCleanup(six.shutdown)
        with every_page(Path(tmp.name)) as base:
            run = subprocess.run(["node", "-e", SCRIPT, base, f"http://127.0.0.1:{six.server_address[1]}/"], capture_output=True, text=True, timeout=240, env={**os.environ, "NODE_PATH": str(MODULES)})
        if run.returncode:
            raise AssertionError(run.stderr[-2000:])
        cls.got = json.loads(run.stdout)

    def test_the_task_names_take_one_line_and_open_in_a_sheet(self):
        got, opened = self.got["names"], self.got["namesOpen"]
        self.assertLessEqual(got["tall"], 48)
        self.assertGreaterEqual(len(opened["rows"]), 12)
        self.assertTrue(got["say"].startswith(f"{len(opened['rows'])} tasks: "), got["say"])
        for name in self.got["inline"].replace("Not finished:", ",").replace("Finished:", ",").split(","):       # the tasks a computer lists by name
            if name.strip():
                self.assertIn(name.strip(), [row["name"] for row in opened["rows"]])
        self.assertEqual(opened["heads"], ["Finished", "Not finished"])
        self.assertTrue(opened["open"] and opened["held"])

    def test_a_long_title_wraps_when_only_a_few_tasks_are_named(self):
        for got in self.got["titled"]:
            self.assertEqual(got["text"], ["A long title that the plan gives this task, much longer than a phone is wide API-10", "A short one API-11"])
            self.assertTrue(got["ends"])
            self.assertLessEqual(got["over"], 0)
            self.assertGreaterEqual(got["id"], 13)

    def test_a_row_of_the_sheet_is_never_squashed_and_says_what_was_done(self):
        for row in self.got["namesOpen"]["rows"]:
            self.assertGreaterEqual(row["tall"], 44)
            self.assertLessEqual(row["cut"], 0, row["text"])
            self.assertEqual(row["line"], "1px")
        text = {row["name"]: row["text"] for row in self.got["namesOpen"]["rows"]}
        self.assertEqual(text["API-13"], "API-13 Built the first part of <b>it</b>, and wrote down why it is so and what comes after it. 1 session")
        long = next(t for name, t in text.items() if name.startswith("the other lane"))
        self.assertTrue(long.endswith("Wrote the rest. 3 sessions"), long)                   # its newest session that left word

    def test_a_task_with_one_session_opens_it_and_back_leads_to_the_tasks(self):
        first, *back = self.got["steps1"]
        self.assertTrue(first["title"].startswith("API-13"))
        self.assertEqual((first["whole"], first["back"]), (True, "Back to the tasks"))
        for one in back:
            self.assertEqual((one["hidden"], one["whole"], one["back"], one["focus"]), (False, False, "Back to the night", "task:API-13"))

    def test_a_task_with_more_lists_them_and_back_goes_one_step_at_a_time(self):
        its, one, again, tasks, night = self.got["steps3"]
        self.assertEqual((len(its["rows"]), its["back"], its["whole"]), (3, "Back to the tasks", False))
        self.assertTrue(its["title"].startswith("the other lane"))
        self.assertTrue(all(row["cut"] <= 0 for row in its["rows"]))
        self.assertEqual((one["whole"], one["back"]), (True, "Back to the task"))
        self.assertEqual((again["title"], again["focus"]), (its["title"], "in:l1"))
        self.assertTrue(tasks["title"].endswith("tasks"))
        self.assertEqual((night["hidden"], night["focus"], night["url"]), (True, "names", "?night=2025-03-09"))
        self.assertEqual({x["filter"] for x in self.got["steps3"]}, {night["filter"]})      # nothing was filtered on the way

    def test_the_phones_back_never_adds_a_step_so_the_browser_keeps_the_page(self):
        # Chrome's own Back passes over a page that adds a step without a tap: the second Back in a row would leave the harness
        h = self.got["history"]
        self.assertEqual([x["deep"] for x in h["down"]], [1, 2, 3])
        self.assertEqual([x["added"] for x in h["down"]], [1, 2, 3])                          # one a tap
        self.assertEqual([x["added"] for x in h["up"]], [3, 3, 3])
        self.assertEqual([x["deep"] for x in h["up"]], [2, 1, 0])
        self.assertEqual([x["title"] for x in h["up"]], [h["down"][1]["title"], h["down"][0]["title"], None])
        self.assertEqual([(x["title"], x["deep"]) for x in h["buttons"]], [(x["title"], x["deep"]) for x in h["up"]])      # the button on the screen does the same
        self.assertEqual(h["buttons"][-1]["added"], 6)
        self.assertEqual([x["deep"] for x in h["mixed"]], [2, 1, 2, 1, 0])
        self.assertEqual([x["added"] for x in h["mixed"]], [9, 9, 10, 10, 10])
        self.assertEqual((h["far"]["title"], h["far"]["deep"], h["far"]["added"]), (None, 0, 13))
        self.assertEqual((h["two"]["title"], h["two"]["deep"], h["two"]["added"]), (h["down"][0]["title"], 1, 16))
        self.assertEqual((h["forward"]["title"], h["forward"]["deep"], h["forward"]["added"]), (h["down"][0]["title"], 1, 16))

    def test_loaded_again_or_left_from_three_levels_down_no_step_is_left_over(self):
        h = self.got["history"]
        self.assertEqual((h["reloaded"]["title"], h["reloaded"]["deep"]), (None, 0))
        self.assertEqual((h["visited"][0], h["visited"][1]["deep"]), ("rules", 0))
        self.assertEqual((h["returned"][0], h["returned"][1]["title"], h["returned"][1]["deep"]), ("?night=2025-03-09", None, 0))

    def test_forward_opens_nothing_and_what_is_opened_there_begins_anew(self):
        night = "?night=2025-03-09"
        address, there, tasks, its, again, still, shut = self.got["history"]["ahead"]
        self.assertEqual((address, there["title"], there["deep"]), (night, None, 0))
        self.assertEqual([x["deep"] for x in (tasks, its, again, shut)], [1, 2, 1, 0])
        self.assertEqual((again["title"], still, shut["title"]), (tasks["title"], night, None))

    def test_from_a_question_the_way_to_all_sessions_leads_to_the_tasks_list(self):
        asks, its, shut = self.got["history"]["asked"]
        self.assertEqual((asks["title"], asks["deep"]), ("Needs you", 1))
        self.assertEqual((its["back"], its["deep"]), ("Back to the tasks", 2))
        self.assertNotEqual(its["title"], "Needs you")
        self.assertEqual((shut["title"], shut["deep"]), (None, 0))

    def test_the_arrows_stay_within_the_task_whose_list_was_open(self):
        first, last, still, start = self.got["history"]["arrows"]
        self.assertEqual(first[1:3], [False, False])
        self.assertEqual(last[1:3], [False, True])
        self.assertEqual((still[0], still[2]), (last[0], True))                               # the key does not leave it either
        self.assertEqual(start[1:3], [True, False])
        self.assertEqual({x[3] for x in (last, still, start)} - {"d:before", "d:after", "d:back"}, set())      # the focus is never lost with the arrow
        self.assertEqual(len({first[0], last[0], start[0]}), 3)

    def test_all_sessions_of_a_task_are_its_list_on_a_phone(self):
        h = self.got["history"]
        self.assertEqual(h["all"], [0, 1])                                                    # not offered by a session that came from that list
        self.assertEqual((h["direct"]["back"], h["direct"]["deep"]), ("Back to the night", 1))
        (list_, rows, chips) = h["list"]
        self.assertEqual((list_["title"], list_["back"], list_["deep"], rows), ("API-70", "Back to the tasks", 2, 3))
        self.assertNotIn("API-70", chips)

    def test_a_task_not_finished_says_how_far_it_is_and_a_finished_one_how_it_ended(self):
        ends = self.got["history"]["ends"]
        self.assertEqual(ends["API-70"], "3 sessions: built, waits for its fresh review")
        self.assertEqual(ends["API-15"], "1 session: done (stopped, nothing built)")
        self.assertEqual(ends["API-13"], "1 session")

    def test_what_opens_to_be_read_fills_a_phones_screen(self):
        for name in ("session", "receipt", "problem"):
            for width in (360, 390, 800):
                with self.subTest(name=name, width=width):
                    got = self.got["full"][f"{name} {width}"]
                    self.assertEqual((got["open"], got["top"], got["left"], got["over"], got["wide"], got["round"]), (True, 0, 0, 0, 0, "0px"))
                    self.assertTrue(got["back"] and got["held"])
                    self.assertGreaterEqual(got["first"], 12)
            self.assertTrue(self.got["full"][f"{name} back"], name)
        self.assertEqual(self.got["beside"], [460, False])

    def test_a_sessions_card_has_no_empty_line(self):
        self.assertTrue(self.got["cards"])
        for gap in self.got["cards"]:
            self.assertLess(gap, 10)

    def test_the_comparison_is_cards_on_a_phone(self):
        for width in (360, 390):
            got = self.got[f"trends{width}"]
            self.assertGreaterEqual(len(got["rows"]), 4)
            for row in got["rows"]:
                self.assertGreater(row["name"], .9)
                self.assertTrue(row["below"])
                self.assertEqual(row["said"], ['"Before"', '"Now"'])
            self.assertRegex(got["spans"], r"^Before: .+\d.*\. Now: .+ to today\.$")
            self.assertEqual(got["roles"], ["table", True])                           # drawn as cards, still a table to a screen reader
        self.assertEqual(self.got["trendsWide"], {"minis": 0, "table": "table-row"})

    def test_every_week_has_its_name_whole_and_alike(self):
        for width in (360, 390):
            for names in self.got[f"trends{width}"]["weeks"]:
                self.assertEqual(len(set(names)), 1, names)
                self.assertLessEqual(names[0], 2)

    def test_the_small_charts_say_their_figures(self):
        for width in (360, 390):
            got = self.got[f"trends{width}"]
            self.assertTrue(got["minis"])
            self.assertEqual(len(got["ends"]), len(got["minis"]))
            for mini in got["minis"]:
                self.assertEqual(len(mini["said"]), mini["bars"])
                for one in mini["said"]:
                    self.assertRegex(one["text"], r"^[\d.]+[KMB]$")
                    self.assertGreaterEqual(one["size"], 13)
                    self.assertGreaterEqual(one["over"], -2)
                for a, b in zip(mini["said"], mini["said"][1:]):
                    self.assertGreaterEqual(b["left"] - a["right"], 2)
            self.assertRegex(got["ends"][0], r"^\d+ [A-Z][a-z]{2} This week$")

    def test_a_storys_name_has_the_whole_width_and_is_not_cut(self):
        self.assertTrue(self.got["record"])
        for row in self.got["record"]:
            self.assertGreater(row["wide"], .9)
            self.assertLessEqual(row["cut"], 1)
            self.assertTrue(row["order"])

    def test_a_try_stays_with_its_number(self):
        self.assertTrue(self.got["tries"])
        for text, lines in self.got["tries"]:
            self.assertEqual(lines, 1, text)

    def test_a_finger_that_slides_reads_the_bars(self):
        for name in ("cost", "session", "health", "trends"):
            with self.subTest(name):
                got = self.got["slide"][name]
                self.assertNotEqual(got["before"], got["after"])
                self.assertLessEqual(abs(got["on"] - got["want"]), 1)
                self.assertEqual(got["pans"], "pan-y")
                if name != "session":                                                 # its own words say it
                    self.assertEqual((got["hint"], got["still"]), (True, False))      # said until it is used
        self.assertFalse(self.got["wideHint"])

    def test_a_finger_that_trembles_only_taps(self):
        self.assertEqual(self.got["tremble"], [1, 0])

    def test_the_calls_of_a_session_have_the_whole_width(self):
        self.assertTrue(self.got["steps"])
        for wide, room, level in self.got["steps"]:
            self.assertGreater(wide, .98)
            self.assertGreaterEqual(room, 4)
            self.assertTrue(level)

    def test_many_days_of_cost_are_cut_to_the_last_ones_on_a_phone_alone(self):
        self.assertEqual(self.got["named"][0], 7)
        self.assertGreaterEqual(self.got["named"][1], 4)
        for days, wide in ((47, ("Day by day", 48)), (80, ("Week by week", 12))):
            phone, computer = self.got[f"long{days} 360"], self.got[f"long{days} 1440"]
            self.assertEqual((phone["title"], phone["n"]), ("Day by day", 45))         # a day can still be read and opened
            # the invented tokens lie at the beginning: 80 days on, the last 45 hold none, so the days that do are drawn
            self.assertRegex(phone["said"], r"The last 45 of 48 days\. A wider screen shows them all\." if days == 47 else r"45 of 81 days, up to \d+ [A-Z][a-z]{2}\. A wider screen shows all of them by the week\.")
            self.assertGreater(phone["drawn"], 0)
            self.assertEqual(computer["title"], wide[0])
            self.assertNotIn("The last 45", computer["said"])
            self.assertEqual(phone["h1"], computer["h1"])                              # the whole time, on both
        self.assertEqual(self.got["long47 1440"]["n"], 48)

    def test_two_kinds_of_grey_can_be_told_apart(self):
        self.assertIn("gradient", self.got["greys"]["outside"])
        self.assertNotIn("gradient", self.got["greys"]["unknown"])

    def test_a_bar_is_as_long_as_its_share_says(self):
        self.assertTrue(self.got["fill"])
        for share, drawn in self.got["fill"]:
            self.assertLess(abs(share - drawn), 1.2)

    def test_many_days_are_cut_to_what_a_phone_can_show_and_it_says_so(self):
        phone, wide = self.got["many360"], self.got["many1440"]
        self.assertGreaterEqual(phone["step"], 5)
        self.assertEqual(phone["n"], 45)
        self.assertIn(f"The last 45 of {wide['n']} days", phone["said"])
        self.assertGreater(wide["n"], 80)
        self.assertNotIn("The last 45", wide["said"])
        self.assertEqual(phone["ends"][-1], "Today")

    def test_no_error_was_raised(self):
        self.assertEqual(self.got["errors"], [])


if __name__ == "__main__":
    unittest.main()
