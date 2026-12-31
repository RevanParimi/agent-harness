"""The Decisions page driven in a browser (SCR-4): what waits, the two lists, the search, the nights, a phone's sheet, and Back.
An invented log, the real server, headless Chromium. Skipped where Playwright is not installed.
"""
from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ui"))
sys.path.insert(0, str(ROOT / "tests"))

import agentlog  # noqa: E402
import server  # noqa: E402
from test_ui_browser import MODULES, playwright_here  # noqa: E402


def decided_log(folder: Path) -> Path:
    """Thirty phases on the nights of 1 to 30 March, each with two decisions; five questions, one of them settled, one old."""
    path = folder / "harness.db"
    db = sqlite3.connect(path)
    db.executescript(agentlog.TABLES)

    def add(table, **row):
        db.execute(f"INSERT INTO {table}({','.join(row)}) VALUES({','.join('?' * len(row))})", list(row.values()))

    def told(ident, ts, title, body, run=None):
        add("summaries", id=ident, ts=ts, title=title, story=title.split(" · ")[0], run_id=run, body=body)

    for i in range(1, 31):
        day = f"2025-03-{i:02}"
        add("phases", run_id=f"p{i}", session_id=f"s{i}", started=f"{day}T14:00:00Z", ended=f"{day}T14:30:00Z", status="DONE", model="opus", kind="story")
        add("sessions", session_id=f"s{i}", kind="phase", run_id=f"p{i}", started=f"{day}T14:00:00Z", ended=f"{day}T14:30:00Z", model="claude-opus-5-6",
            context_peak=90000, tool_calls=1, cost_usd=1)
        step = "review" if i % 5 == 0 else "build"
        body = f"**What I did**\n- Did it.\n| Task | Before |\n|---|---|\n| WEB-<i>{i}</i> | 6 of 20 |\n**Decisions I took**\n- Kept <b>part {i}</b> small: it is read often.\n- One page, not two.\n"
        if i == 30:
            body += "".join(f"- Extra choice {n}.\n" for n in range(1, 6))
        needs = {2: "- An old one?", 27: "- Shall the blue one stay?", 28: "- May <i>it</i> go live?\n- And when?", 29: "- Which colour?"}.get(i)
        told(f"t{i}", f"{day}T14:30:00Z", f"WEB-{i % 6 + 1 if i < 27 else i} · {step} · decision path · done", body + (f"**Needs you**\n{needs}\n" if needs else ""), f"p{i}")
    told("x1", "2025-03-30T15:00:00Z", "manual · the login · done", "- Did it. **Decisions I took** - left it alone. **Needs you** - may I sign in again? **Next** - WEB-9.")
    told("x2", "2025-03-30T16:00:00Z", "WEB-9 · build · light · done", "**Settles** WEB-29\n**Needs you**\n- Nothing.\n")
    add("meta", key="last_collect", value="2025-03-30T17:00:00Z")
    db.commit()
    db.close()
    return path


SCRIPT = r"""
const { chromium } = require('playwright');
const base = process.argv[1], out = {}, errors = [];
(async () => {
  const browser = await chromium.launch({ args: ['--disable-3d-apis'] });
  const ready = async p => { await p.waitForTimeout(80); await p.waitForSelector('#page[aria-busy=false]', { state: 'attached' }); };
  const open = async (path, width = 1440, height = 900, change = x => x) => {
    const c = await browser.newContext({ viewport: { width, height }, isMobile: width < 1000, hasTouch: width < 1000, serviceWorkers: 'block' });
    const p = await c.newPage();
    p.setDefaultTimeout(15000);
    p.on('pageerror', e => errors.push(String(e)));
    p.on('console', m => m.type() === 'error' && !/outfit|503|ERR_FAILED/.test(m.location().url + m.text()) && errors.push(m.text()));
    // the log says when it was: the app is told that it is now just after that, and the questions are as old as they then were
    await p.route('**/decisions.json*', async r => {
      const got = await (await r.fetch()).json();
      got.now = '2025-03-30T17:05:00Z'; got.tonight = '2025-03-30';
      for (const e of got.entries || []) if (e.asks && e.asks.state === 'old' && e.at > '2025-03-23T17:05') e.asks.state = 'open';
      await r.fulfill({ contentType: 'application/json', body: JSON.stringify(change(got)) });
    });
    await p.goto(base + path);
    await ready(p);
    return p;
  };
  const text = async (p, s) => (await p.locator(s + ':visible').count()) ? (await p.locator(s + ':visible').first().innerText()).replace(/\s+/g, ' ') : '';
  const texts = (p, s) => p.locator(s).evaluateAll(all => all.map(e => e.innerText.replace(/\s+/g, ' ').trim()));
  const click = async (p, s) => { await p.locator(s).first().click(); await ready(p); };
  const at = p => new URL(p.url()).pathname.slice(1) + new URL(p.url()).search;

  // 1. a computer: what waits comes first
  let p = await open('decisions');
  out.head = await text(p, 'h1');
  out.over = [await p.evaluate(() => { const box = n => { const r = document.createRange(); r.selectNodeContents(n); const unseen = n.querySelector('.vh'); if (unseen) r.setEndBefore(unseen); return r.getBoundingClientRect(); }; return [...document.querySelectorAll('#page .tk')].filter(b => { const all = [...b.querySelectorAll('.n,.name,.sub,.asks,.gist,.why')].filter(e => e.getClientRects().length && e.textContent && e.offsetWidth > 1).map(box), end = b.getBoundingClientRect().right - 26;
    return all.some(r => r.right > end) || all.some((r, i) => all.slice(i + 1).some(o => r.left < o.right - 1 && o.left < r.right - 1 && r.top < o.bottom - 6 && o.top < r.bottom - 6)); }).map(b => b.dataset.k); })];
  out.rows = await texts(p, '#waits .asks2 .tk');
  out.arrows = await p.evaluate(() => [...document.querySelectorAll('#waits .asks2 .tk')].filter(b => getComputedStyle(b, '::after').content !== '"›"').length);
  out.html = await p.locator('#page i:not([style]):not(.past), #took .one b, #detail .said1 i').count();
  await click(p, '[data-k=waits]');
  out.cards = await texts(p, '#detail .ask1');
  out.redrawn = await p.evaluate(() => { document.querySelector('#took').dataset.same = 'yes'; return true; });
  await p.keyboard.press('Escape');
  out.focus = await p.evaluate(() => document.activeElement.dataset.k);
  // a row opens them at that one; a summary read from there leads back to them; and none of it draws the page again
  await p.setViewportSize({ width: 1440, height: 420 });
  await click(p, '[data-k="q:t27"]');
  out.atOne = await p.evaluate(() => { const d = document.querySelector('#detail'), last = d.querySelector('[data-id="t27"]').getBoundingClientRect(); return [d.scrollTop > 0, last.top >= 0 && last.bottom <= innerHeight + 1]; });
  await click(p, '#detail [data-k="ask:x1"]');
  await p.waitForSelector('#detail h3.open-ask');
  await click(p, '#detail .dx');
  out.atOne.push(await p.locator('#detail .ask1').count(), await p.evaluate(() => document.querySelector('#detail').scrollTop > 0), await p.evaluate(() => document.activeElement.dataset.k));
  await click(p, '#detail .dx');
  out.atOne.push(await p.locator('#detail').isHidden(), await p.evaluate(() => document.activeElement.dataset.k), await p.locator('#took').getAttribute('data-same'));
  await p.setViewportSize({ width: 1440, height: 900 });
  // the newest night stands unfolded, a line a decision; the others are rows with what they hold
  const lines = () => texts(p, '#took .one'), folds = () => texts(p, '#took .srow'), screen = async () => [await text(p, '#detail .bd'), await text(p, '#detail h2'), await text(p, '#detail .snow'), await text(p, '#detail .snext')];
  out.lines = [await folds(), await lines(), await texts(p, '#took h4'), await texts(p, '#took .whose .when')];
  await p.evaluate(() => { document.querySelector('#took [data-night="2025-03-30"]').dataset.same = 'yes'; });
  // a night unfolds where it stands, and alone is drawn again
  await click(p, '[data-k="n:2025-03-28"]');
  out.unfolded = [await p.locator('#took [data-night="2025-03-28"] .one').count(), await p.evaluate(() => document.activeElement.dataset.k), await p.locator('#took .day[data-same]').count(), await p.locator('[data-k="n:2025-03-28"]').getAttribute('aria-expanded')];
  await click(p, '[data-k="n:2025-03-28"]');
  out.unfolded.push(await p.locator('#took [data-night="2025-03-28"] .one').count());
  // the rest of a task's decisions, and folding them under its name
  await click(p, '[data-k^="more:t:2025-03-30:0"]');
  out.task1 = [await p.locator('#took [data-night="2025-03-30"] .one').count(), await p.evaluate(() => document.activeElement.dataset.k), await p.locator('[data-k^="more:t:2025-03-30:0"]').count()];
  await click(p, '[data-k^="t:2025-03-30:0"]');
  out.task1.push(await p.locator('#took [data-night="2025-03-30"] .one').count());
  await click(p, '[data-k^="t:2025-03-30:0"]');
  out.task1.push(await p.locator('#took [data-night="2025-03-30"] .one').count(), await texts(p, '#took [data-night="2025-03-30"] .one.bare'));
  // a press on a decision: its reason, on a screen of its own with an address; the page behind it is not drawn again
  await click(p, '[data-k="take:t30.0"]');
  out.one = [await screen(), at(p), await p.title(), await texts(p, '#detail .srow'), await text(p, '#detail .place')];
  await click(p, '#detail [data-k="part:beside"]');
  out.one.push(await texts(p, '#detail .sbody li'));
  await click(p, '#detail [data-k="part:summary"]');
  await p.waitForSelector('#detail .sbody h3');
  out.one.push(await texts(p, '#detail .sbody h3'), await texts(p, '#detail .sbody li'), await texts(p, '#detail .sbody dl'));
  await p.keyboard.press('ArrowRight'); await p.waitForTimeout(250);
  out.next = [await text(p, '#detail h2'), at(p), await text(p, '#detail .place'), await texts(p, '#detail .sbody h3')];
  await p.reload(); await ready(p);
  out.next.push(await text(p, '#detail h2'), await p.locator('#took .one').count());
  // to its session, and Back into it
  await click(p, '#detail [data-k="d:session"]');
  out.session = [at(p)];
  await p.goBack(); await ready(p);
  out.session.push(at(p), await text(p, '#detail h2'), await p.evaluate(() => document.activeElement.dataset.k));
  await click(p, '#detail .dx');
  out.session.push(at(p), await p.locator('#detail').isHidden());
  await click(p, '[data-k^="more:t:2025-03-30:0"]');
  await click(p, '[data-k="take:t30.3"]');
  await p.evaluate(() => { document.querySelector('#took').dataset.same = 'yes'; });
  await p.goBack(); await p.waitForTimeout(250);
  out.session.push(at(p), await p.locator('#detail').isHidden(), await p.evaluate(() => document.activeElement.dataset.k), await p.locator('#took').getAttribute('data-same'));
  // a chat's decision has no session: its summary is read in it
  await click(p, '[data-k="take:x1.0"]');
  out.chat = [await screen(), await p.locator('#detail [data-k="d:session"]').count()];
  await click(p, '#detail [data-k="part:asks"]');
  out.chat.push(await text(p, '#detail [data-k="part:asks"]'), await texts(p, '#detail .sbody li'));
  await p.keyboard.press('Escape'); await ready(p);
  await p.goto(base + 'decisions?decision=nobody.4'); await ready(p);
  out.wrong = [await text(p, '#detail'), await p.locator('#took .day').count()];
  await click(p, '#detail .dx'); await ready(p);
  out.wrong.push(at(p), await p.locator('#detail').isHidden());
  // more nights are put under the first ones
  out.nights = [await p.locator('#took .day').count(), await text(p, '[data-k=nights]')];
  await click(p, '[data-k=nights]');
  out.nights.push(await p.locator('#took .day').count(), await text(p, '[data-k=nights]'));
  await click(p, '[data-k=nights]');
  out.nights.push(await p.locator('#took .day').count(), await p.locator('[data-k=nights]').count(), await p.evaluate(() => document.activeElement.dataset.k));
  await click(p, '[data-k="n:2025-03-28"]');

  // 2. the bars are as high as their counts, and a click opens the night; Back brings the list as it was
  out.bars = await p.locator('#when1 .bars > i').evaluateAll(all => all.map(b => b.getBoundingClientRect().height));
  await p.locator('#when1 .bars').scrollIntoViewIfNeeded();
  const spot = await p.locator('#when1 .bars i').nth(28).evaluate(e => { const a = e.getBoundingClientRect(), b = e.parentNode.getBoundingClientRect(); return [(a.left + a.right) / 2, b.bottom - 4]; });
  await p.mouse.move(...spot);
  out.told = await text(p, '#when1 .told');
  await p.mouse.click(...spot);
  await ready(p);
  out.night = [at(p), await text(p, 'h1'), await p.locator('#took .one').count(), await p.locator('#took .srow').count(), await text(p, '#waits h2'), await text(p, '#night'), await p.locator('#waits .tk').count()];
  await click(p, '[data-k=waits]');
  out.unfold = await p.locator('#detail .ask1').count();
  await click(p, '#detail .dx');
  await p.goBack();
  await ready(p);
  out.back = [at(p), await p.locator('#took .day').count(), await p.locator('#took [data-night="2025-03-28"] .one').count()];

  // 3. the search marks what it found, in both lists
  await p.fill('.find', 'kept small');
  await ready(p);
  out.search = [await text(p, 'h1'), await p.locator('#took .one').first().locator('mark').allInnerTexts(), await text(p, '#took .one'), await p.locator('#took .one').count()];
  await p.fill('.find', 'web-30');
  await ready(p);
  out.wholeFound = [await p.locator('#took .one').count(), await p.locator('#took .whose .all, #took [data-k^="more:"]').count()];
  await p.fill('.find', 'blue');
  await click(p, '[data-k="List:asks"]');
  out.asks = [await texts(p, '#took .seg button'), await texts(p, '.dec h3'), await text(p, '#waits h2')];
  await click(p, '.clear');

  // 4. the questions by what became of them, and the older ones from the panel
  out.states = await texts(p, '.states button');
  await click(p, '[data-k="state:settled"]');
  out.settled = [await texts(p, '.dec h3'), await text(p, '.then')];
  await click(p, '[data-k=old]');
  out.old = [await texts(p, '.dec h3'), await text(p, '.dec .bd')];

  // 5. a task of the list at the side, and a decision's session and back
  await click(p, '[data-k="List:took"]');
  await click(p, '[data-k=most]');
  await click(p, '#by .part');
  out.task = [await text(p, 'h1'), await p.locator('#by .part').count(), await p.locator('#by .part').first().getAttribute('aria-pressed')];
  await click(p, '#by .part');
  out.untask = await text(p, 'h1');
  await p.context().close();

  // 6. the night of Tonight goes along
  p = await open('?night=2025-03-28');
  await click(p, '#menu a[data-page=decisions]');
  out.carried = at(p);
  await p.context().close();
  // and Tonight says that others asked, and leads to them
  p = await open('?night=2025-03-30');
  out.tonight = [await text(p, 'h1'), await text(p, '#you')];
  await click(p, '[data-k=elsewhere]');
  out.others = [at(p), await texts(p, '.dec h3')];
  await p.context().close();

  // 7. a phone: the open questions in a sheet, shut by Back; the filter's button in this page's words
  p = await open('decisions', 390, 844);
  out.over.push(await p.evaluate(() => { const box = n => { const r = document.createRange(); r.selectNodeContents(n); const unseen = n.querySelector('.vh'); if (unseen) r.setEndBefore(unseen); return r.getBoundingClientRect(); }; return [...document.querySelectorAll('#page .tk')].filter(b => { const all = [...b.querySelectorAll('.n,.name,.sub,.asks,.gist,.why')].filter(e => e.getClientRects().length && e.textContent && e.offsetWidth > 1).map(box), end = b.getBoundingClientRect().right - 26;
    return all.some(r => r.right > end) || all.some((r, i) => all.slice(i + 1).some(o => r.left < o.right - 1 && o.left < r.right - 1 && r.top < o.bottom - 6 && o.top < r.bottom - 6)); }).map(b => b.dataset.k); }));
  out.phoneCards = await p.locator('#waits .asks2 .tk').count();
  out.phonePanel = [await text(p, '#waits h2'), await p.locator('#waits .mut', { hasText: 'closes it' }).count()];
  await click(p, '[data-k=waits]');
  out.sheetRule = [await text(p, '#detail h2'), await p.locator('#detail .mut', { hasText: 'closes it' }).count()];
  out.sheet = [await p.locator('#detail .ask1').count(), await p.locator('#waits .asks2 .tk').count(), await p.evaluate(() => document.querySelector('#main').inert)];
  // a summary read from there leads back to the questions, by the phone's Back too
  await click(p, '#detail [data-k="ask:x1"]');
  await p.waitForSelector('#detail h2');
  out.deep = [await p.evaluate(() => history.state.deep)];
  await p.evaluate(() => { window.added = 0; const was = history.pushState; history.pushState = function (...a) { window.added++; return was.apply(this, a); }; });
  await p.goBack();
  await p.waitForTimeout(200);
  out.stillAsks = await p.locator('#detail .ask1').count();
  out.deep.push(await p.evaluate(() => history.state.deep), await p.evaluate(() => window.added));
  await p.goBack();
  await p.waitForTimeout(200);
  out.shut = [await p.locator('#detail').isHidden(), at(p), await p.evaluate(() => document.activeElement.dataset.k)];
  await click(p, '.pf');
  out.show = [await text(p, '.fshow'), await p.locator('.find').getAttribute('placeholder')];
  await p.fill('.find', 'part');
  await click(p, '.fshow');
  await p.waitForTimeout(200);
  out.led = await p.evaluate(() => { const r = document.querySelector('#took').getBoundingClientRect(); return [Math.round(r.top), document.querySelectorAll('#took .one').length]; });
  out.onPhone = [await p.locator('#when1 .bars').count(), await p.locator('#by .part').count()];
  await click(p, '[data-k=chart]');
  out.onPhone.push(await p.locator('#when1 .bars').count(), await p.locator('#took').count(), await p.evaluate(() => document.activeElement.dataset.k));
  await p.locator('.chip').first().click();
  const tap = await p.locator('#when1 .bars i').nth(4).evaluate(e => { e.scrollIntoView({ block: 'center' }); const a = e.getBoundingClientRect(); return [(a.left + a.right) / 2, a.bottom - 4]; });
  await p.touchscreen.tap(...tap);
  out.tapped = [await text(p, '#when1 .told'), at(p)];
  await click(p, '[data-k=see]');
  out.seen = at(p);
  // another page's search is for a task again
  await click(p, '#tabs a[data-page=sessions]');
  out.placeholder = await p.locator('.find').getAttribute('placeholder');
  await p.context().close();

  p = await open('decisions', 768, 1024);
  out.tablet = await p.locator('#waits .asks2 .tk').evaluateAll(all => [all.length, new Set(all.map(e => e.getBoundingClientRect().left)).size]);
  await p.context().close();

  // more than there is room for: four on a computer, three on a phone, and the heading says of how many
  const many = got => { if (!got.entries) return got; const q = got.entries.find(e => e.asks && e.asks.state === 'open'); return { ...got, entries: [...got.entries, ...Array.from({ length: 9 }, (_, n) => ({ ...q, id: 'm' + n }))] }; };
  p = await open('decisions', 390, 844, got => { if (got.entries) got.entries.find(e => e.asks && e.asks.state === 'open').beside = true; return got; });
  out.apart = [await text(p, '#waits h2'), await text(p, '[data-k=others]')];
  await click(p, '[data-k=others]');
  out.apart.push(await text(p, '#detail .apart'), await p.locator('#detail .ask1').count());
  await click(p, '#detail .dx');
  out.few = [await p.locator('#took .day').count(), await p.locator('#took .one').count()];
  await click(p, '[data-k="take:t30.1"]');
  out.phoneOne = [await text(p, '#detail h2'), at(p), await p.evaluate(() => { const r = document.querySelector('#detail').getBoundingClientRect(); return r.width === innerWidth && r.height === innerHeight; })];
  await p.goBack(); await p.waitForTimeout(250);
  out.phoneOne.push(at(p), await p.locator('#detail').isHidden());
  // a task chosen at the foot of a phone's page leads to its list
  await click(p, '[data-k=most]');
  await p.locator('[data-k^="task:"]').nth(1).scrollIntoViewIfNeeded();
  await click(p, '[data-k^="task:"] >> nth=1'); await ready(p);
  out.toList = await p.evaluate(() => { const y = document.querySelector('#took').getBoundingClientRect().top; return y > -5 && y < 200; });
  await p.context().close();
  out.many = [];
  for (const [w, h] of [[1440, 900], [390, 844]]) {
    p = await open('decisions', w, h, many);
    out.many.push([await text(p, '#waits h2'), await p.locator('#waits .asks2 .tk').count(), await text(p, '[data-k=waits]')]);
    await p.context().close();
  }

  // a night with every kind of work: what decides about money first, the later parts are rows; what is only proposed says so
  const lanes = got => { if (!got.entries) return got; const of = id => got.entries.find(e => e.id === id), to = (id, more) => Object.assign(of(id), { night: '2025-03-30' }, more), first = of('t30');
    to('t29', { lane: 'light' }); to('t28', { lane: 'light', at: '2025-03-29T13:00:00Z' }); to('x1', { beside: false }); of('t28').asks.optional = true; of('t28').asks.items = ['Optional: may <i>it</i> go live?', 'To know: it is slow.'];
    return { ...got, entries: [...got.entries, ...Array.from({ length: 4 }, (_, n) => ({ ...first, id: 'more' + n, story: n < 2 ? first.story : 'WEB-8', name: n < 2 ? first.name : 'WEB-8' })), { ...first, id: 'drafted', name: 'WEB-30', lane: null, asks: null, draft: true, remark: 'nothing is decided', took: ['Yes, but one thing. Say if not: it is a long way from the old hall to the new one, and back.'] }] }; };
  out.lanes = [];
  for (const [w, h] of [[1440, 900], [360, 800]]) {
    p = await open('decisions', w, h, lanes);
    const night = '#took [data-night="2025-03-30"]';
    const got = [await texts(p, night + ' .srow'), await p.locator(night + ' .one').count(), await texts(p, night + ' h4'), await text(p, night + ' .rest')];
    while (await p.locator(night + ' .rest').count()) await click(p, night + ' .rest');
    got.push(await p.locator(night + ' .one').count(), await p.evaluate(() => document.activeElement.dataset.k));
    await click(p, '[data-k="p:2025-03-30:0"]');
    got.push(await texts(p, night + ' .whose .bd'), await p.locator(night + ' .one').count());
    await click(p, '[data-k="p:2025-03-30:2"]');
    got.push(await texts(p, night + ' h4'), await p.locator('#took button').evaluateAll(all => all.filter(e => e.offsetHeight < 40).length), await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth));
    out.lanes.push(got);
    if (w > 1000) {
      await click(p, '[data-k="p:2025-03-30:1"]');
      out.asks = await text(p, '[data-k="take:drafted.0"]');
      await click(p, '[data-k="take:drafted.0"]');
      out.draft = await screen();
      out.place = await text(p, '#detail .place');
      await p.keyboard.press('Escape'); await ready(p);
      await click(p, '#menu a[data-page=trends]');
      await p.goBack(); await ready(p);
      out.kept1 = [await p.locator(night + ' .one').count(), await p.locator('[data-k="p:2025-03-30:0"]').getAttribute('aria-expanded')];
      out.optional = [await text(p, '#waits .mut'), await text(p, '[data-k="q:t28"]'), await p.locator('#waits .bd').count()];
      await click(p, '[data-k=waits]');
      out.optional.push(await texts(p, '#detail .ask1:has(.bd)'));
      await p.keyboard.press('Escape');
      await click(p, '[data-k="List:asks"]');
      out.optional.push(await texts(p, '.dec:has-text("WEB-28") .bd'));
      out.ask = await text(p, '.dec:has-text("WEB-28")');
      await click(p, '[data-k="open:x1"]');
      await p.waitForSelector('#detail h2');
      out.summary = [await text(p, '#detail h2'), await texts(p, '#detail h3'), await texts(p, '#detail li'), at(p)];
      await p.keyboard.press('Escape');
      out.summaryShut = [await p.locator('#detail').isHidden(), await p.evaluate(() => document.activeElement.dataset.k)];
    }
    await p.context().close();
  }

  // 8. nothing waits; an empty log; a log that cannot be read
  p = await open('decisions', 1440, 900, got => ({ ...got, entries: got.entries.filter(e => !e.asks) }));
  out.calm = [await text(p, 'h1'), await text(p, '#waits h2'), await p.locator('#waits button').count()];
  await click(p, '[data-k="List:asks"]');
  out.none = await text(p, '#took .none');
  await p.context().close();
  p = await open('decisions', 1440, 900, got => ({ ...got, entries: [] }));
  out.empty = [await text(p, 'h1'), await text(p, '#page .none')];
  await p.context().close();
  p = await (await browser.newContext({ serviceWorkers: 'block' })).newPage();
  await p.route('**/decisions.json*', r => r.fulfill({ status: 503, contentType: 'application/json', body: '{"error":"The harness log cannot be read."}' }));
  await p.goto(base + 'decisions');
  await ready(p);
  out.lost = [await text(p, 'h1'), await text(p, '#stale p')];
  await browser.close();
  out.errors = errors;
  process.stdout.write(JSON.stringify(out));
})().catch(e => { console.error(e); process.exit(1); });
"""


@unittest.skipUnless(playwright_here(), "node with Playwright is not installed")
class Browser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        httpd = server.make_server(0, db=decided_log(Path(tmp.name)), font=server.FONT)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            run = subprocess.run(["node", "-e", SCRIPT, f"http://127.0.0.1:{httpd.server_address[1]}/"], capture_output=True, text=True,
                                 timeout=150, env={**os.environ, "NODE_PATH": str(MODULES)})
        finally:
            httpd.shutdown()
            httpd.server_close()
        if run.returncode:
            raise AssertionError(run.stderr[-2000:])
        cls.got = json.loads(run.stdout)

    def test_what_there_is_no_room_for_is_counted_and_the_rule_is_in_the_list(self):
        self.assertEqual(self.got["phonePanel"], ["3 recent questions with no answer on record", 0])
        self.assertEqual(self.got["sheetRule"], ["3 recent questions with no answer on record", 1])
        self.assertEqual(self.got["many"], [["The newest 4 of 12 recent questions", 4, "Read all 12 in full"], ["The newest 3 of 12 recent questions", 3, "Read all 12 in full"]])

    def test_the_open_questions_come_first_newest_first_and_as_text(self):
        self.assertEqual(self.got["head"], "3 recent questions have no answer on record. 8 decisions were taken for you since Sunday evening.")
        self.assertEqual(self.got["rows"], ["May I sign in again? The login · Sun 30 Mar 20:30", "May <i>it</i> go live? · and 1 more WEB-28 · Fri 28 Mar 20:00", "Shall the blue one stay? WEB-27 · Thu 27 Mar 20:00"])
        self.assertEqual((self.got["arrows"], self.got["over"]), (0, [[], []]))
        self.assertEqual(self.got["cards"], ["The login asked Sun 30 Mar 20:30 May I sign in again? Read the summary",
                                             "WEB-28 asked Fri 28 Mar 20:00 May <i>it</i> go live? And when? Open the session",
                                             "WEB-27 asked Thu 27 Mar 20:00 Shall the blue one stay? Open the session"])
        self.assertEqual(self.got["html"], 0)
        self.assertEqual(self.got["focus"], "waits")

    def test_a_question_opens_the_list_at_its_place_and_the_page_is_not_drawn_again(self):
        self.assertEqual(self.got["atOne"], [True, True, 3, True, "ask:x1", True, "q:t27", "yes"])

    def test_a_question_of_another_chat_stands_apart(self):
        self.assertEqual(self.got["apart"], ["2 recent questions with no answer on record", "1 from your other chats", "From your chats about other things: 1", 3])

    def test_the_newest_night_is_unfolded_a_line_a_decision(self):
        folds, lines, tasks, when = self.got["lines"]
        self.assertEqual(folds[:4], ["Night of Sun 30 Mar 8 decisions, money or access: 7", "Work that touches money or access 7 decisions", "Other work 1 decision", "Night of Sat 29 Mar 2 decisions"])
        self.assertEqual(lines, ["Kept <b>part 30</b> small: it is read often", "One page, not two", "Extra choice 1", "Left it alone", "Kept <b>part 29</b> small: it is read often", "One page, not two"])
        self.assertEqual((tasks, when), (["WEB-30 7", "The login", "WEB-29 2"], ["20:00", "20:30", "20:00"]))
        self.assertEqual(self.got["unfolded"], [2, "n:2025-03-28", 1, "true", 0])
        self.assertEqual(self.got["task1"], [8, "take:t30.3", 0, 1, 8, ["Kept <b>part 30</b> small: it is read often", "One page, not two", *(f"Extra choice {n}" for n in range(1, 6)), "Left it alone"]])
        self.assertEqual(self.got["nights"], [5, "Show 20 more of 25 earlier nights", 25, "Show the 5 earlier nights", 30, 0, "n:2025-03-05"])

    def test_a_press_opens_the_reason_at_an_address_of_its_own(self):
        said, at, title, rows, place, beside, heads, summary, table = self.got["one"]
        self.assertEqual(said, ["Decision", "Kept <b>part 30</b> small: it is read often", "", "It belongs to work that touches money or access."])
        self.assertEqual((at, title, place), ("decisions?decision=t30.0", "Harness · Kept <b>part 30</b> small: it is read often", "1 of 7"))       # of its part, not of the night
        self.assertEqual(rows, ["Decided with it 6 more in the same summary", "What it asked you Nothing", "The whole summary What the session wrote at its end"])
        self.assertEqual(beside, ["One page, not two.", *(f"Extra choice {n}." for n in range(1, 6))])
        self.assertEqual((heads, len(summary), table), (["What I did", "Decisions I took"], 8, ["Task WEB-<i>30</i> Before 6 of 20"]))
        # the next one keeps the part that is open, and a reload finds it again
        self.assertEqual(self.got["next"], ["One page, not two", "decisions?decision=t30.1", "2 of 7", ["What I did", "Decisions I took"], "One page, not two", 6])
        self.assertEqual(self.got["session"], ["sessions?session=p30", "decisions?decision=t30.1", "One page, not two", "d:session", "decisions", True, "decisions", True, "take:t30.3", "yes"])
        self.assertEqual(self.got["phoneOne"], ["One page, not two", "decisions?decision=t30.1", True, "decisions", True])

    def test_a_chats_decision_and_one_that_is_not_there(self):
        self.assertEqual(self.got["chat"], [["Decision", "Left it alone", "", ""], 0, "What it asked you No answer on record", ["May I sign in again?"]])
        self.assertIn("This decision is not on record.", self.got["wrong"][0])
        self.assertEqual(self.got["wrong"][1:], [5, "decisions", True])

    def test_on_a_phone_fewer_stand_there_and_the_bars_and_tasks_are_a_row_each(self):
        self.assertEqual((self.got["few"], self.got["toList"]), ([5, 6], True))
        self.assertEqual(self.got["onPhone"], [0, 0, 1, 1, "chart"])

    def test_a_night_has_the_work_about_money_first_and_its_later_parts_as_rows(self):
        rows = ["Night of Sun 30 Mar 40 decisions and 1 proposal, money or access: 35", "Work that touches money or access 35 decisions", "Other work 1 decision and 1 proposal", "Light work and other chats 4 decisions"]
        for got, first, more in zip(self.got["lanes"], (6, 6), ("18 more of this task", "10 of 18 more of this task")):
            self.assertEqual(got[:4], [rows, first, ["WEB-30 21", "WEB-8 14"], more])        # some of each task: the long one does not hide the next
            self.assertEqual((got[4], got[5].split(".")[0]), (35, "take:more3"))              # the first of what the last press brought has the keyboard's place
            self.assertEqual(got[6:8], [[], 0])
            self.assertEqual(got[8:], [["WEB-29 2", "WEB-28 2"], 0, True])
        self.assertEqual(self.got["asks"], "Yes, but one thing +\u00a0more Asks you".replace("\u00a0", " "))
        self.assertEqual(self.got["draft"], ["Proposal", "Yes, but one thing", "Say if not: it is a long way from the old hall to the new one, and back.", "Nothing is decided."])
        self.assertEqual((self.got["place"], self.got["kept1"]), ("2 of 2", [4, "false"]))               # Back brings it as it was left

    def test_an_optional_question_is_marked_wherever_it_stands(self):
        note, row, marks, cards, badges = self.got["optional"]
        self.assertEqual((note, row, marks), ("1 of the 3 is optional. Some may be answered already.", "May <i>it</i> go live? · and 1 more Optional WEB-28 · Sat 29 Mar 18:30", 1))
        self.assertEqual(cards, ["WEB-28 Optional asked Sat 29 Mar 18:30 Optional: may <i>it</i> go live? To know: it is slow. Open the session"])
        self.assertEqual(badges, ["No answer on record", "Optional"])
        self.assertEqual(self.got["ask"], "18:30 WEB-28, build No answer on record Optional Autopilot · Build Optional: may <i>it</i> go live? To know: it is slow.")

    def test_one_with_no_session_can_be_read_whole(self):
        self.assertEqual(self.got["summary"], ["The login", ["Decisions I took", "Needs you", "Next"],
                                               ["Did it.", "Left it alone.", "May I sign in again?", "WEB-9."], "decisions"])
        self.assertEqual(self.got["summaryShut"], [True, "open:x1"])

    def test_tonight_names_the_questions_it_leaves_out_and_leads_to_them(self):
        self.assertIn("The autopilot asks nothing new.", self.got["tonight"][0])
        self.assertIn("1 question from other sessions", self.got["tonight"][1])
        self.assertEqual(self.got["others"], ["decisions?night=2025-03-30", ["The login"]])

    def test_the_bars_are_as_high_as_their_counts(self):
        bars = self.got["bars"]
        self.assertEqual(len(bars), 30)
        for height in bars[:-1]:
            self.assertAlmostEqual(height / bars[-1], 2 / 8, delta=.02)

    def test_a_click_on_a_bar_opens_its_night_and_back_brings_the_list_as_it_was(self):
        self.assertEqual(self.got["told"], "Night of Sat 29 March: 2 decisions.")
        self.assertEqual(self.got["night"], ["decisions?night=2025-03-29",
                                             "2 decisions were taken for you on the night of 29 March. 1 question was asked, and is no longer asked.", 2, 0,
                                             "3 recent questions with no answer on record", "‹ Night of 29 March ›", 0])
        self.assertEqual(self.got["unfold"], 3)
        self.assertEqual(self.got["back"], ["decisions", 30, 2])

    def test_the_search_finds_and_marks(self):
        self.assertEqual(self.got["search"], ["30 decisions and no question match.", ["Kept", "small"], "Kept <b>part 30</b> small: it is read often.", 30])
        self.assertEqual(self.got["wholeFound"], [7, 0])              # after a search every match, whole and unfolded
        self.assertEqual(self.got["asks"], [["0 decisions", "1 question"], ["WEB-27, build"], "3 recent questions with no answer on record"])

    def test_the_questions_by_what_became_of_them(self):
        self.assertEqual(self.got["states"], ["All5", "No answer on record3", "Older, no answer1", "No longer asked1"])
        self.assertEqual(self.got["settled"], [["WEB-29, build"], "Settled by WEB-9, Sun 30 Mar 21:30."])
        self.assertEqual(self.got["old"], [["WEB-3, build"], "Older, no answer"])

    def test_a_task_is_chosen_and_let_go_and_a_session_leads_back(self):
        head, others, on = self.got["task"]
        self.assertRegex(head, r"^WEB-\d+: \d+ decisions and (no|1) question\.$")
        self.assertEqual((others, on), (6, "true"))
        self.assertEqual(self.got["untask"], self.got["head"])
        self.assertEqual(self.got["carried"], "decisions?night=2025-03-28")

    def test_on_a_phone_the_open_questions_are_a_sheet_that_back_shuts(self):
        self.assertEqual((self.got["phoneCards"], self.got["tablet"]), (3, [3, 2]))
        self.assertEqual(self.got["sheet"], [3, 3, True])
        self.assertEqual(self.got["deep"], [2, 1, 0])               # a step for each level, and none added on the way back
        self.assertEqual((self.got["stillAsks"], self.got["led"][1]), (3, 12))
        self.assertTrue(0 <= self.got["led"][0] <= 60, self.got["led"])
        self.assertEqual(self.got["shut"], [True, "decisions", "waits"])
        self.assertEqual(self.got["show"], ["Show 66 decisions", "Task or word"])
        self.assertEqual(self.got["placeholder"], "Find a task")

    def test_a_tap_on_a_bar_says_what_it_is_and_offers_the_night(self):
        self.assertEqual(self.got["tapped"], ["Night of Wed 5 March: 2 decisions.", "decisions"])
        self.assertEqual(self.got["seen"], "decisions?night=2025-03-05")

    def test_nothing_waiting_nothing_logged_and_nothing_read_each_say_so(self):
        self.assertEqual(self.got["calm"][1:], ["No recent question waits for an answer", 0])
        self.assertTrue(self.got["calm"][0].startswith("No recent question waits for an answer. "))
        self.assertEqual(self.got["none"], "No question here. There are decisions, one tap away.")
        self.assertEqual(self.got["empty"], ["The log holds no decision and no question yet.", "It fills with the first summary a session writes."])
        self.assertEqual(self.got["lost"], ["The decisions cannot be shown.", "The harness log cannot be read."])
        self.assertEqual(self.got["errors"], [])


if __name__ == "__main__":
    unittest.main()
