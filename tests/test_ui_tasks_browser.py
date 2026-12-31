"""The Tasks page driven in a browser (SCR-6, EASE-4): the plan in one card, what waits as a line, its lists beside the page, one task on a screen of its own, the three lists, the filter, a phone's sheet, and Back.
An invented plan and log, the real server, headless Chromium. Skipped where Playwright is not installed.
"""
from __future__ import annotations

import contextlib
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ui"))
sys.path.insert(0, str(ROOT / "tests"))

import server  # noqa: E402
from test_ui_browser import MODULES, invented_log, playwright_here  # noqa: E402
from test_ui_plan import state, task  # noqa: E402

LONG = "Keeps `a/long/path/that/has/no/space/in/it/anywhere/at_all.py` as it is: "


def invented_plan(folder: Path) -> Path:
    """Every state and every reason to wait; 30 done tasks, one that failed live; 13 live checks, one of a task that is gone, 2 of them the owner's; one line of five that branches."""
    path = folder / "STATE.json"
    done = [task(f"OLD-{i}", "done", title=f"Finished part {i}", production_verification={"status": "failed" if i == 9 else ["verified", "pending_deployment", "not_applicable"][i % 3]}) for i in range(30)]
    path.write_text(json.dumps(state(
        task("WEB-1", "in_progress", title="Keep the menu from <b>jumping</b>", priority="P1", lane="decision path", origin="The owner, 9 Mar: 'it jumps'.",
             owner_decisions=["Blue, not red."], points=3),
        task("WEB-2", title="A blue button for the first page"),
        task("API-3", priority="P1", sequencing_note="When the browser is free. " + LONG * 3),
        task("WEB-4", "blocked", blocked_reason="Not before 11 Mar 2099 06:30 IST (the owner). " + LONG * 3),
        task("WEB-5", needs=["WEB-4"]), task("WEB-6", needs=["WEB-5"]), task("WEB-7", needs=["WEB-6", "API-9"]), task("WEB-8", needs=["WEB-4"]),
        task("API-9", "blocked", title="Which blue it is", blocked_reason="Waits for the owner's word on blue. " + LONG * 3),
        task("WEB-11", scope="paused"), task("WEB-12", scope="removed"), task("WEB-13", needs=["WEB-11", "WEB-12"]),
        task("WEB-14", "blocked", blocked_reason="The test failed twice."), task("WEB-15", comes_after=["WEB-1", "API-3"]),
        task("WEB-16", "blocked", title="A darker blue", blocked_reason="Waits for the owner's word. The owner deferred it on 3 March."), *done,
        next_task="WEB-1", next_phase="WEB-1 goes on, then API-3. " + LONG * 6,
        history=[{"date": f"2027-03-{9 - i // 2:02}", "event": f"WEB-1 part {12 - i}: <i>done</i>, handed over."} for i in range(12)],
        pending_production_checks=[{"id": f"OLD-{i}-W1", "story": f"OLD-{i}", "status": "pending", "check": f"Read page {i}.",
                                    "due_ist": f"after the deploy; deadline Mon {i + 1} Mar {2020 if i < 4 else 2099}"} for i in range(10)]
        + [{"id": "GONE-1-W1", "story": "GONE-1", "status": "pending", "check": "Look at the list. " + LONG * 6, "due_ist": "after the deploy"}]
        + [{"id": f"EYES-{i}", "story": "OLD-20", "status": "pending", "check": "Needs eyes, the owner: `the button` is blue.", "due_ist": f"deadline Mon 5 Mar {year}"} for i, year in ((1, 2099), (2, 2020))])))
    return path


SCRIPT = r"""
const { chromium } = require('playwright');
const base = process.argv[1], out = {}, errors = [];
(async () => {
  const browser = await chromium.launch({ args: ['--disable-3d-apis'] });
  const ready = async p => { await p.waitForTimeout(80); await p.waitForSelector('#page[aria-busy=false]', { state: 'attached' }); };
  const open = async (path, width = 1440, height = 900, change) => {
    const c = await browser.newContext({ viewport: { width, height }, isMobile: width < 1000, hasTouch: width < 1000, serviceWorkers: 'block' });
    const p = await c.newPage();
    p.setDefaultTimeout(5000);
    p.on('pageerror', e => errors.push(String(e)));
    p.on('console', m => m.type() === 'error' && !/outfit|503|ERR_FAILED/.test(m.location().url + m.text()) && errors.push(m.text()));
    if (change) await p.route('**/plan.json*', change);
    await p.goto(base + path);
    await ready(p);
    return p;
  };
  const text = async (p, s) => (await p.locator(s + ':visible').count()) ? (await p.locator(s + ':visible').first().innerText()).replace(/\u2060/g, '').replace(/\s+/g, ' ') : '';
  const texts = (p, s) => p.locator(s).evaluateAll(all => all.map(e => e.innerText.replace(/\s+/g, ' ').trim()));
  const click = async (p, s) => { await p.locator(s).first().click(); await ready(p); };
  const at = p => new URL(p.url()).pathname.slice(1) + new URL(p.url()).search;
  const focus = p => p.evaluate(() => document.activeElement.dataset.k || document.activeElement.tagName);
  const top = (p, s) => p.locator(s).first().evaluate(e => e.getBoundingClientRect().top + scrollY);

  // nothing in a row or a panel runs out over its panel, and the page is no wider than the window
  const fits = p => p.evaluate(() => [document.documentElement.scrollWidth <= innerWidth, ...[...document.querySelectorAll('#page .p')].filter(e => [...e.querySelectorAll('*')].some(x => x.getClientRects().length && x.getBoundingClientRect().right > e.getBoundingClientRect().right + 1)).map(e => e.id)]);

  // 1. a computer: the plan
  let p = await open('tasks');
  out.head = [await text(p, 'h1'), await text(p, '#sub')];
  out.lists = await texts(p, '#lists button');
  out.fits = [await fits(p)];
  out.yours = [await text(p, '#word h2'), await texts(p, '#word .tk')];
  out.now = await texts(p, '#now .name');
  out.far = await texts(p, '#now .line');
  out.html = await p.locator('#page b:text("jumping"), #page i:text("done")').count();
  out.first = [await text(p, '#next h2'), await text(p, '#next .name'), await text(p, '#next .sub')];
  out.others = [await text(p, '#ready h2'), await texts(p, '#ready .name')];
  out.arrows = await p.evaluate(() => [...document.querySelectorAll('#page .tk')].filter(b => getComputedStyle(b, '::after').content !== '"›"').length);
  // in no row does a text lie on another, or under the arrow
  out.over = [await p.evaluate(() => { const box = n => { const r = document.createRange(); r.selectNodeContents(n); const unseen = n.querySelector('.vh'); if (unseen) r.setEndBefore(unseen); return [...r.getClientRects()]; }; return [...document.querySelectorAll('#page .tk')].filter(b => { const all = [...b.querySelectorAll('.n,.name,.sub,.asks,.gist,.why')].filter(e => e.getClientRects().length && e.textContent && e.offsetWidth > 1).map(box), end = b.getBoundingClientRect().right - 26;
    return all.flat().some(r => r.right > end) || all.some((a, i) => all.slice(i + 1).flat().some(o => a.some(r => r.left < o.right - 1 && o.left < r.right - 1 && r.top < o.bottom - 6 && o.top < r.bottom - 6))); }).map(b => b.dataset.k); })];
  // the line of what the owner is asked is not cut by the style
  out.whole = await p.evaluate(() => [...document.querySelectorAll('#word .tk span')].filter(e => getComputedStyle(e).overflow !== 'visible' || e.scrollWidth > e.clientWidth + 1).length);
  out.same2 = await p.evaluate(() => new Set(['#now', '#next'].map(s => getComputedStyle(document.querySelector(s + ' .name')).fontSize)).size);
  out.kinds = await texts(p, '#waiting .num');
  await click(p, '[data-k=mine]');
  out.mine = [await text(p, '#detail h2'), await texts(p, '#detail .tk')];
  // from a task of the list Back leads to the list, at that row, and then to the page
  await click(p, '#detail [data-k="check:EYES-1:OLD-20"]');
  await p.waitForSelector('.screen .srow');
  out.inner = [await text(p, '#detail .dx'), await text(p, '#detail h2')];
  await click(p, '#detail .dx');
  out.inner.push(await text(p, '#detail h2'), await focus(p));
  await click(p, '#detail .dx');
  out.inner.push(await p.locator('#detail').isHidden(), await focus(p));
  await click(p, '[data-k="hold:date"]');
  out.held = await texts(p, '#detail .why');
  // each task of the line stands on it: the dot of one set in is further right, and the line meets the next row without a gap
  out.line = await p.locator('#detail .link').evaluateAll(all => all.map(r => {
    const dot = r.querySelector('.dot').getBoundingClientRect(), box = r.getBoundingClientRect(), d = r.querySelector('.down');
    return [r.dataset.k, Math.round(dot.left), !d || Math.abs(d.getBoundingClientRect().bottom - box.bottom) < 1, Math.round(box.top), Math.round(box.bottom)];
  }));
  await p.keyboard.press('Escape');
  out.checks = [await text(p, '#live .mut'), await texts(p, '#live .num')];
  await click(p, '[data-k=failed]');
  out.failed = await texts(p, '#detail .tk');
  await p.keyboard.press('Escape');
  await click(p, '[data-k=note]');
  out.note = [await text(p, '#detail h2'), (await text(p, '#detail .words')).length];
  await p.keyboard.press('Escape');
  await click(p, '[data-k="day:later"]');
  out.allChecks = [await text(p, '#detail h2'), await p.locator('#detail .tk').count()];

  // the menu's last entry is in sight on a computer, whatever runs
  out.menu = await p.evaluate(() => { document.querySelector('#run').innerHTML = '<strong>12 sessions running</strong>'; const a = document.querySelector('.aside-link').getBoundingClientRect(), r = document.querySelector('#run').getBoundingClientRect(); return a.bottom <= r.top + 1; });
  const gone = p.locator('[data-k="check:GONE-1-W1"]'), high = () => gone.evaluate(e => e.offsetHeight), before = await high();
  await gone.click();
  out.gone = [before < 110, await high() > before, await text(p, '#detail h2')];
  await p.keyboard.press('Escape');

  // 2. one task on its own screen over the page: at once what counts, the rest behind a press, one part at a time
  const stands = p => p.waitForFunction(() => document.querySelector('.screen .srow') && !/Reading…/.test(document.querySelector('#detail').innerText));
  const press = async (p, id) => { await p.locator(`[data-k="part:${id}"]`).click(); await p.waitForTimeout(60); };
  const bodies = p => p.locator('.sbody:not(.none2)').count();
  await click(p, '[data-k="now:WEB-1"]');
  await stands(p);
  // a mouse that opens a task gets no ring on the first button of what it opened
  out.ring = await p.evaluate(() => [document.activeElement.className, document.activeElement.matches(':focus-visible')]);
  out.task = [at(p), await text(p, '#detail h2'), await text(p, '.snow'), await text(p, '.snext'), await texts(p, '.steps li'), await texts(p, '.srow'), await bodies(p)];
  out.box = await p.evaluate(() => { const r = document.querySelector('#detail').getBoundingClientRect(), d = document.querySelector('#detail'); return [r.width > 900 && r.left > 100 && innerWidth - r.right > 100, d.scrollHeight <= d.clientHeight, document.querySelector('#main').inert, document.querySelector('#side').inert, document.querySelector('#scrim').checkVisibility()]; });
  const place = id => p.locator(`[data-k="part:${id}"]`).evaluate(e => Math.round(e.getBoundingClientRect().top)), stood = await place('history');
  await press(p, 'history');
  out.beside = [await place('history') === stood];
  out.parts = [[await bodies(p), await p.locator('#detail .record li').count()]];
  await p.locator('#detail [data-k="d:record"]').click();
  out.parts.push([await bodies(p), await p.locator('#detail .record li').count()]);
  // what is pressed stands beside the rows, and none of them moves; scrolled far down in a long one, the next opens at its beginning
  const lies = () => p.evaluate(() => { const b = document.querySelector('.sbody').getBoundingClientRect(), r = document.querySelector('.sparts').getBoundingClientRect(), t = document.querySelector('.dtop').getBoundingClientRect(); return [b.left > r.right, b.top >= t.bottom - 1]; });
  out.beside.push(...await lies());
  await p.locator('#detail').evaluate(e => { e.style.maxHeight = '300px'; });          // so low that the rows alone are longer than it
  await p.locator('#detail').evaluate(e => { e.scrollTop = 99999; });
  out.beside.push(await p.locator('#detail').evaluate(e => e.scrollTop > 0) && (await lies())[1]);
  await press(p, 'story');
  out.beside.push(...await lies());
  await p.locator('#detail').evaluate(e => { e.style.maxHeight = ''; });
  out.parts.push([await bodies(p), await texts(p, '.sbody h3')]);
  await press(p, 'yours');
  out.parts.push([await bodies(p), await texts(p, '.sbody h3'), await texts(p, '.sbody li')]);
  await press(p, 'yours');
  out.parts.push(await bodies(p));
  // a window made narrow draws it in one column, the open part under its row
  await press(p, 'around');
  await p.setViewportSize({ width: 900, height: 900 }); await p.waitForTimeout(150);
  out.narrow = await p.evaluate(() => [document.querySelector('#detail').classList.contains('beside'), !!document.querySelector('.spart .sbody')]);
  await p.setViewportSize({ width: 1440, height: 900 }); await p.waitForTimeout(150);
  out.narrow.push(await p.evaluate(() => !!document.querySelector('#detail.beside>.sbody .near')));
  await press(p, 'proof');
  out.proofPart = [await texts(p, '.sbody .proof h3 span'), await p.locator('.sbody .go').evaluateAll(all => all.map(a => a.getAttribute('href')))];
  out.taskHtml = await p.locator('#detail li i, #detail h2 b').count();
  // loaded again, the address opens it again; its way out then leads to the page
  await p.reload(); await ready(p); await stands(p);
  out.reload = [at(p), await text(p, '#detail h2')];
  // to another task and back, by the button and by the browser's own Back
  await press(p, 'around');
  await click(p, '#detail [data-k="near:WEB-15"]');
  await stands(p);
  out.hop = [at(p), await text(p, '#detail h2'), await text(p, '.snow'), await text(p, '#detail .dx')];
  await press(p, 'around');
  out.hop.push(await texts(p, '#detail .near .name'));
  await p.goBack(); await ready(p); await stands(p);
  out.hopBack = [at(p), await text(p, '#detail h2'), await texts(p, '.sbody h3'), await focus(p)];
  await p.goBack(); await ready(p);
  out.shut = [await p.locator('#detail').isHidden(), at(p), await focus(p), await p.evaluate(() => document.querySelector('#main').inert)];
  // the same by Escape, and by a press beside the window
  for (const way of [() => p.keyboard.press('Escape'), () => p.mouse.click(30, 450)]) {
    await click(p, '[data-k="now:WEB-1"]');
    await stands(p);
    await way(); await ready(p);
    out.shut.push(await p.locator('#detail').isHidden(), at(p), await focus(p));
  }
  // the next and the one before it: by arrow, by key; ten steps are one Back, and the open part stays open
  await click(p, '[data-k="now:WEB-1"]');
  await stands(p);
  await press(p, 'story');
  out.turn = [await p.locator('[data-k="d:before"]').isDisabled(), await p.locator('[data-k="d:after"]').getAttribute('aria-label')];
  await click(p, '[data-k="d:after"]'); await stands(p);
  out.turn.push(at(p), await text(p, '#detail h2'), await focus(p));
  await p.keyboard.press('ArrowRight'); await ready(p); await stands(p);
  out.turn.push(at(p));
  await p.keyboard.press('ArrowLeft'); await ready(p); await stands(p);
  await p.keyboard.press('ArrowLeft'); await ready(p); await stands(p);
  out.turn.push(at(p), await texts(p, '.srow[aria-expanded=true] b'), await focus(p));
  await p.goBack(); await ready(p);
  out.turn.push(await p.locator('#detail').isHidden(), at(p));

  // to a page it leads to, and Back to the part that was open
  await click(p, '[data-k="now:WEB-1"]');
  await stands(p);
  await press(p, 'runs');
  await click(p, '#detail .go[href^="cost"]');
  out.cost = at(p);
  await p.goBack(); await ready(p);
  await p.waitForSelector('#detail .go');
  out.costBack = [at(p), await text(p, 'h1') === out.head[0], await text(p, '#detail h2'), await focus(p), await p.locator('#detail .go[href^="cost"]').evaluate(e => { const r = e.getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; })];
  await click(p, '#detail .dx');
  out.costBack.push(await p.locator('#detail').isHidden(), await focus(p));
  // shut before the page is left, it stays shut; a list left open is open again
  await click(p, '#menu a[data-page=trends]');
  await p.goBack(); await ready(p);
  out.leftShut = [await p.locator('#detail').isHidden()];
  await click(p, '[data-k="hold:date"]');
  await click(p, '#menu a[data-page=trends]');
  await p.goBack(); await ready(p);
  out.leftShut.push(await text(p, '#detail h2'));
  await click(p, '#detail .dx');

  await click(p, '[data-k=mine]');
  await click(p, '[data-k="check:EYES-2:OLD-20"]');
  await stands(p);
  out.todo = [await text(p, '.snext'), (await texts(p, '.srow'))[1]];
  await press(p, 'yours');
  out.todo.push((await texts(p, '.sbody h3'))[0]);
  await p.keyboard.press('Escape'); await ready(p);
  await p.keyboard.press('Escape');

  // from a list of what waits its story is open at once, so its whole reason is two presses away; from the page itself nothing is
  out.why = [];
  for (const [list, id] of [['hold:date', 'waits:WEB-4'], ['hold:you', 'waits:API-9']]) {
    await click(p, `[data-k="${list}"]`);
    await click(p, `#detail [data-k="${id}"]`);
    await stands(p);
    out.why.push(await texts(p, '.srow[aria-expanded=true] b'), (await text(p, '.sbody')).includes('Keeps a/long/path'), (await texts(p, '.sbody h3'))[0]);
    await p.keyboard.press('Escape'); await ready(p);
    await p.keyboard.press('Escape');
  }
  // the owner's checks: how many end today, else the next last day
  const days = async (...last) => { const q = await open('tasks', 390, 844, async r => { const got = await r.fetch(), d = await got.json(), day = n => new Date(Date.parse(d.now) + 330 * 6e4 + n * 864e5).toISOString().slice(0, 10); d.checks.filter(c => c.yours).forEach((c, i) => { c.last = last[i] === null ? null : day(last[i]); }); await r.fulfill({ response: got, json: d }); }); const said = await text(q, '#word [data-k=mine] .asks'); await q.context().close(); return said; };
  out.days = [await days(0, 0), await days(-1, 0), (await days(9, 30)).replace(/\w+ \d+ \w+( \d+)?$/, 'DAY'), await days(null, null)];

  // 3. the other lists, more of them, and Back brings the list that was open
  await click(p, '[data-k="List:done"]');
  out.done = [await p.locator('.plain .tk').count(), (await texts(p, '.plain .tk')).slice(0, 2), await texts(p, '.plain .bd')];
  await click(p, '[data-k=mine]');
  out.mineFrom = [await p.locator('#lists [aria-pressed=true]').innerText(), await text(p, '#detail h2')];
  await p.keyboard.press('Escape');
  await click(p, '[data-k="List:done"]');
  await click(p, '[data-k=more]');
  out.more = [await p.locator('.plain .tk').count(), await p.locator('[data-k=more]').count()];
  await click(p, '#menu a[data-page=trends]');
  await p.goBack(); await ready(p);
  out.back = [at(p), await p.locator('.plain .tk').count()];
  await click(p, '[data-k="List:aside"]');
  out.aside = await texts(p, '.plain h2');
  await click(p, '[data-k="List:plan"]');

  // 4. the filter: a word, then a priority; what matches elsewhere is one tap away; the owner's stays in sight
  await p.fill('.find', 'finished old-7');
  await ready(p);
  out.elsewhere = [await text(p, 'h1'), await text(p, '.none'), await p.locator('#word').count()];
  await click(p, '[data-k=mine]');
  out.mineStill = await text(p, '#detail h2');
  await p.keyboard.press('Escape');
  await click(p, '[data-k=elsewhere]');
  out.there = await texts(p, '.plain .name');
  await click(p, '.clear');
  await click(p, '[data-k="List:plan"]');
  await p.locator('.fbtn', { hasText: 'Priority' }).click();
  await p.locator('.opt:visible', { hasText: 'P1' }).click(); await ready(p);
  out.prio = [await text(p, 'h1'), await texts(p, '#queue .name')];
  await click(p, '.clear');
  await p.fill('.find', 'web-7');
  await ready(p);
  out.chain = [await texts(p, '#waiting h3'), await texts(p, '#waiting .tk')];
  await click(p, '#waiting .tk');
  await stands(p);
  await press(p, 'around');
  out.chain.push(await texts(p, '#detail .words'));
  await p.keyboard.press('Escape'); await ready(p);
  await click(p, '.clear');
  await p.context().close();

  // 5. a task chosen on another page comes along, to the list it is in
  p = await open('sessions');
  await p.evaluate(() => { Shell.filters.filter.story = 'OLD-7'; Shell.go('tasks'); }); await ready(p); await ready(p);
  out.carried = [await text(p, 'h1'), await texts(p, '.plain .name')];
  await p.context().close();

  // 6. a phone: the order of the page; one task is a sheet that Back shuts
  p = await open('tasks', 390, 844);
  out.order = [];
  for (const s of ['#word', '#lists', '#next', '#now', '#ready', '#waiting', '#live']) out.order.push(await top(p, s));
  out.over.push(await p.evaluate(() => { const box = n => { const r = document.createRange(); r.selectNodeContents(n); const unseen = n.querySelector('.vh'); if (unseen) r.setEndBefore(unseen); return [...r.getClientRects()]; }; return [...document.querySelectorAll('#page .tk')].filter(b => { const all = [...b.querySelectorAll('.n,.name,.sub,.asks,.gist,.why')].filter(e => e.getClientRects().length && e.textContent && e.offsetWidth > 1).map(box), end = b.getBoundingClientRect().right - 26;
    return all.flat().some(r => r.right > end) || all.some((a, i) => all.slice(i + 1).flat().some(o => a.some(r => r.left < o.right - 1 && o.left < r.right - 1 && r.top < o.bottom - 6 && o.top < r.bottom - 6))); }).map(b => b.dataset.k); }));
  // in the list of what is in progress no text lies under the arrow
  await click(p, '[data-k="hold:date"]');
  out.under = await p.evaluate(() => [...document.querySelectorAll('#detail .tk.op')].filter(b => { const end = b.getBoundingClientRect().right - 24; return [...b.querySelectorAll('.name,.sub,.why,.said2')].some(n => { const r = document.createRange(); r.selectNodeContents(n); return [...r.getClientRects()].some(x => x.right > end); }); }).length);
  await click(p, '#detail .dx');
  const seenTitle = p => p.locator('#word .t').evaluate(e => e.offsetWidth > 1);
  out.title = await seenTitle(p);
  await click(p, '[data-k="next:API-3"]');
  await stands(p);
  out.sheet = [await text(p, '#detail h2'), await p.evaluate(() => document.querySelector('#main').inert), await p.evaluate(() => { const d = document.querySelector('#detail'), r = d.getBoundingClientRect(); return [r.top, r.left, r.width, r.height, d.scrollWidth <= d.clientWidth]; })];
  // a pressed row stays under the finger when the part above it shuts, and what it opened is in sight
  await press(p, 'story');
  const lie = () => p.locator('[data-k="part:around"]').evaluate(e => Math.round(e.getBoundingClientRect().top)), was = await lie();
  await press(p, 'around');
  out.held2 = [Math.abs(await lie() - was) <= 1 || await lie() < was, await p.locator('.sbody').evaluate(e => { const r = e.getBoundingClientRect(), f = document.querySelector('.dtop').getBoundingClientRect(); return r.top >= 0 && r.bottom <= f.top + 1; })];
  // on a short phone too, where the row stands at the foot
  await press(p, 'around');
  await p.setViewportSize({ width: 390, height: 520 });
  await press(p, 'around');
  out.held2.push(await p.locator('.sbody').evaluate(e => e.getBoundingClientRect().bottom <= document.querySelector('.dtop').getBoundingClientRect().top + 1));
  await p.setViewportSize({ width: 390, height: 844 });
  // a finger's swipe goes to the next one; one that goes down does not
  const swipe = (x1, y1, x2, y2) => p.evaluate(([x1, y1, x2, y2]) => { const d = document.querySelector('#detail'), t = (x, y) => new Touch({ identifier: 1, target: d, clientX: x, clientY: y });
    d.dispatchEvent(new TouchEvent('touchstart', { touches: [t(x1, y1)], changedTouches: [t(x1, y1)] })); d.dispatchEvent(new TouchEvent('touchend', { touches: [], changedTouches: [t(x2, y2)] })); }, [x1, y1, x2, y2]);
  out.swipe = [];
  for (const way of [[300, 300, 200, 600], [385, 300, 200, 300], [300, 300, 200, 310], [100, 300, 220, 310]]) { await swipe(...way); await ready(p); out.swipe.push(at(p)); }
  await stands(p);
  await p.goBack(); await ready(p); await p.waitForTimeout(200);
  out.sheetShut = [await p.locator('#detail').isHidden(), at(p), await focus(p)];
  await click(p, '[data-k=mine]');
  await click(p, '#detail [data-k="check:EYES-1:OLD-20"]');
  await stands(p);
  await p.goBack(); await ready(p); await p.waitForTimeout(200);
  out.levels = [await text(p, '#detail h2')];
  await p.goBack(); await p.waitForTimeout(200);
  out.levels.push(await p.locator('#detail').isHidden(), at(p));
  // from a task of a list to its tokens and back: the task, then the list, then the page, with no step added on the way
  await click(p, '[data-k=mine]');
  await click(p, '#detail [data-k="check:EYES-1:OLD-20"]');
  await stands(p);
  await press(p, 'proof');
  await click(p, '#detail .go[href^="proof"]');
  out.away = [at(p)];
  await p.evaluate(() => { window.added = 0; const was = history.pushState; history.pushState = function (...a) { window.added++; return was.apply(this, a); }; });
  await p.goBack(); await ready(p);
  await p.waitForSelector('#detail .go');
  out.away.push(await text(p, '#detail h2'), await p.evaluate(() => [history.state.deep, document.querySelector('#main').inert]));
  await p.goBack(); await p.waitForTimeout(200);
  out.away.push(await text(p, '#detail h2'));
  await p.goBack(); await p.waitForTimeout(200);
  out.away.push(await p.locator('#detail').isHidden(), at(p), await p.evaluate(() => window.added));
  // the same from its proof, once the receipt is there: one Back, and the receipt's own way out says so and does the same
  out.proof = [];
  for (const back of [() => p.goBack(), () => p.locator('#detail .dx').click()]) {
    await click(p, '[data-k="now:WEB-1"]');
    await stands(p);
    await press(p, 'proof');
    await click(p, '#detail .go[href^="proof"]');
    await p.waitForSelector('#detail.screen .snow'); await p.waitForTimeout(200);
    out.proof.push(at(p), await text(p, '#detail .dx'));
    await back(); await ready(p);
    await p.waitForSelector('#detail .go[href^="proof"]');
    out.proof.push(at(p), await text(p, '#detail h2'));
    await p.goBack(); await ready(p); await p.waitForTimeout(200);
    out.proof.push(await p.locator('#detail').isHidden());
  }
  // Forward leads to the task again, as it has an address, and one Back shuts it
  await p.goForward(); await ready(p); await p.waitForTimeout(200);
  out.on = [await p.locator('#detail').isHidden(), at(p)];
  await p.goBack(); await ready(p); await p.waitForTimeout(200);
  await click(p, '[data-k="next:API-3"]');
  await p.waitForSelector('#detail h2');
  await p.goBack(); await ready(p); await p.waitForTimeout(200);
  out.on.push(await p.locator('#detail').isHidden(), at(p));
  await click(p, '.pf');
  await p.fill('.find', 'blue');
  out.show = await text(p, '.fshow');
  out.title = [out.title, await seenTitle(p)];
  await p.context().close();
  // what was opened and shut again on a phone is not open when the page is come to again by Forward
  p = await open('sessions', 390, 844);
  await p.evaluate(() => Shell.go('tasks')); await ready(p);
  await click(p, '[data-k="next:API-3"]');
  await p.waitForSelector('#detail h2');
  await p.goBack(); await ready(p); await p.waitForTimeout(200);
  await p.goBack(); await ready(p);
  out.shutStays = [at(p)];
  await p.goForward(); await ready(p); await p.waitForTimeout(200);
  out.shutStays.push(at(p), await p.locator('#detail').isHidden());
  await p.context().close();
  // come by its address, on a phone and on a computer: the task, then the page; Back leads out of it. One that is not there says so
  out.shared = [];
  for (const [w, h] of [[390, 844], [1440, 900]]) {
    p = await open('tasks?task=WEB-1', w, h);
    await stands(p);
    out.shared.push([await text(p, '#detail h2'), await text(p, '#detail .dx')]);
    await click(p, '#detail .dx'); await p.waitForTimeout(200);
    out.shared.push([await p.locator('#detail').isHidden(), at(p), await p.locator('#queue').count()]);
    await p.context().close();
  }
  p = await open('tasks?task=NONE-1');
  out.shared.push(await text(p, '#detail .mut'));
  await p.context().close();
  // its receipt cannot be read: the task stands, and says so
  p = await open('tasks');
  await p.route('**/receipt.json*', r => r.fulfill({ status: 503, contentType: 'application/json', body: '{"error":"The receipt cannot be worked out."}' }));
  await click(p, '[data-k="now:WEB-1"]');
  await stands(p);
  out.unread = [await text(p, '.snow'), (await texts(p, '.steps li'))[3], (await texts(p, '.srow')).slice(2, 4)];
  await p.context().close();
  // what comes next is read without scrolling, on a small phone too
  out.fold = [];
  for (const [w, h] of [[390, 844], [360, 800]]) {
    p = await open('tasks', w, h);
    out.fold.push(await p.locator('#next .name').evaluate(e => Math.round(document.querySelector('#dock').getBoundingClientRect().top - e.getBoundingClientRect().bottom)));
    out.fits.push(await fits(p));
    await p.context().close();
  }
  // a task's name in the headline is never broken over two lines
  p = await open('sessions', 390, 844);
  await p.evaluate(() => { Shell.filters.filter.story = 'WEB-1'; Shell.go('tasks'); }); await ready(p); await ready(p);
  out.broken = await p.evaluate(() => {
    const words = document.querySelector('h1').firstChild, all = [...words.data.matchAll(/[A-Z]+\u2060-\u2060\d+/g)];
    return [all.length, [390, 368, 345, 330, 312, 300, 290].flatMap(w => {
      document.querySelector('h1').style.width = w - 36 + 'px';
      return all.filter(m => { const r = document.createRange(); r.setStart(words, m.index); r.setEnd(words, m.index + m[0].length); return new Set([...r.getClientRects()].map(b => Math.round(b.top))).size > 1; }).map(m => [w, m[0]]);
    })];
  });
  await p.context().close();

  // 7. a minute later: nothing new is not drawn again; a new file is
  let asked = 0;
  p = await open('tasks', 1440, 900, async r => { asked++; await r.continue(); });
  await p.evaluate(() => { document.querySelector('#queue').dataset.same = 'yes'; dispatchEvent(new Event('online')); });
  await p.waitForTimeout(400);
  out.same = [asked, await p.locator('#queue').getAttribute('data-same')];
  // then it cannot be read: what was read stays, and the page says of when it is
  await p.unroute('**/plan.json*');
  await p.route('**/plan.json*', r => r.fulfill({ status: 503, contentType: 'application/json', body: '{"error":"The planning file cannot be read."}' }));
  await p.evaluate(() => dispatchEvent(new Event('online')));
  await p.waitForTimeout(400);
  out.stale = [await text(p, '#stale p'), await p.locator('#queue').count()];
  await p.context().close();

  // many in progress: three, and the rest by one tap
  p = await open('tasks', 1440, 900, async r => { const got = await r.fetch(), d = await got.json(), t = d.tasks.find(t => t.id === 'WEB-1'); d.tasks.push(...[1, 2, 3, 4].map(n => ({ ...t, id: 'MORE-' + n, status: n < 3 ? 'review_required' : t.status }))); await r.fulfill({ response: got, json: d }); });
  out.many = [await p.locator('#now .tk').count(), await text(p, '#now .rest')];
  await click(p, '#now .rest');
  out.many.push(await p.locator('#detail .tk').count(), await text(p, '#now .mut'), await text(p, '#detail .mut'));
  await p.context().close();

  // many wait for the owner: three, and the rest by one press; the menu's number is this page's own, newer than the menu's reading, for as long as the page is open
  p = await open('tasks', 1440, 900, async r => { const got = await r.fetch(), d = await got.json(), t = d.tasks.find(t => t.id === 'API-9'); d.tasks.push(...[1, 2, 3, 4].map(n => ({ ...t, id: 'ASK-' + n }))); await r.fulfill({ response: got, json: d }); });
  const number = () => p.locator('#side a[data-page=tasks] b').evaluate(e => [e.textContent, e.hidden]);
  await p.waitForFunction(() => document.querySelector('#side a[data-page=decisions] b').textContent !== '0' || document.querySelector('#run').textContent);          // the menu's own reading is there
  out.asks = [await texts(p, '#word .tk .name'), await number(), await p.locator('#word').evaluate(e => e.getBoundingClientRect().height <= innerHeight / 3)];
  await p.evaluate(() => Shell.open({ open: { words: 1, checks: 2 } }));
  out.asks.push(await number());
  await click(p, '[data-k=asks]');
  out.asks.push(await text(p, '#detail h2'), await p.locator('#detail .tk').count(), (await texts(p, '#detail .tk'))[0]);
  await p.keyboard.press('Escape');
  await click(p, '#menu a[data-page=trends]');
  await p.evaluate(() => Shell.open({ open: { words: 1, checks: 2 } }));
  out.asks.push(await number());
  await p.context().close();

  // 8. an empty plan, nothing in progress, and a file that cannot be read
  const given = body => r => r.fulfill({ contentType: 'application/json', body: JSON.stringify({ now: '2027-03-10T06:00:00Z', changed_at: '2027-03-10T05:50:00Z', seen: 'x', said: null, next: null, checks: [], ...body }) });
  p = await open('tasks', 1440, 900, given({ tasks: [] }));
  out.empty = [await text(p, 'h1'), await text(p, '#page .none')];
  await p.context().close();
  const one = { id: 'A-1', title: 'One', status: 'done', scope: 'planned', state: 'done', why: null, needs: [], after: [], under: null, behind: 0 };
  p = await open('tasks', 1440, 900, given({ tasks: [one] }));
  out.allDone = [await text(p, 'h1'), await text(p, '.none')];
  await p.context().close();
  p = await open('tasks', 1440, 900, r => r.fulfill({ status: 503, contentType: 'application/json', body: '{"error":"The planning file cannot be read."}' }));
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
        folder = Path(tmp.name)
        log = invented_log(folder)
        with contextlib.closing(sqlite3.connect(log)) as db, db:
            db.execute("INSERT INTO summaries(id, ts, title, story, body) VALUES('far', '2099-03-10T06:00:00Z', 'WEB-1 · checks · light · in progress, <b>built</b>, review owed', 'WEB-1', '')")
        httpd = server.make_server(0, db=log, font=server.FONT, plan_file=invented_plan(folder))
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

    def test_the_headline_and_the_three_lists(self):
        self.assertEqual(self.got["head"][0], "1 task is in progress and 2 can start. 1 waits for your word, and 2 live checks need you.")
        self.assertTrue(self.got["head"][1].startswith("1 finished task failed its check in the live app. 45 tasks. Planning file changed "))
        self.assertEqual(self.got["lists"], ["13 open", "2 set aside", "30 done"])

    def test_what_is_in_progress_and_what_comes_next_stand_one_under_the_other_as_text(self):
        self.assertEqual((self.got["now"], self.got["same2"]), (["Keep the menu from <b>jumping</b>"], 1))
        self.assertEqual(self.got["far"], ["<b>built</b>, review owed."])
        self.assertEqual(self.got["first"], ["Should come next", "Title of API-3", "API-3"])
        self.assertEqual(self.got["others"], ["Can also start", ["A blue button for the first page"]])
        self.assertEqual(self.got["many"], [3, "All 5 in progress", 5, "2 wait for their fresh review.",
                                             "5 tasks. 2 wait for their fresh review. How far each is stands under it, in the words of its newest summary: the planning file has no field for it."])
        self.assertEqual(self.got["under"], 0)
        self.assertEqual((self.got["arrows"], self.got["over"]), (0, [[], []]))
        self.assertEqual((self.got["html"], self.got["taskHtml"]), (0, 0))
        self.assertTrue(min(self.got["fold"]) >= 0, self.got["fold"])           # how far above the bar of a phone it ends, in pixels

    def test_nothing_runs_out_over_its_panel(self):
        self.assertEqual(self.got["fits"], [[True]] * 3)

    def test_what_only_the_owner_can_do_is_said_first(self):
        self.assertEqual(self.got["yours"], ["Needs you", ["Which blue it is Your word on blue. API-9", "2 live checks for you 1 past its last day"]])
        self.assertEqual(self.got["whole"], 0)
        name = "Only you can make these checks"
        self.assertEqual(self.got["mine"], [name, ["Finished part 20 EYES-2 · Last day was Thu 5 Mar 2020", "Finished part 20 EYES-1 · Last day Thu 5 Mar 2099"]])
        self.assertEqual((self.got["mineFrom"], self.got["mineStill"]), (["30 done", name], name))

    def test_many_questions_are_three_and_the_rest_behind_a_press_and_the_menu_counts_what_the_page_does(self):
        self.assertEqual(self.got["asks"], [["Which blue it is"] * 3 + ["All 5 that wait for your word", "2 live checks for you"], ["7", False], True, ["7", False],
                                            "These wait for your word", 5, "Which blue it is Your word on blue. API-9", ["3", False]])

    def test_from_what_waits_a_task_opens_with_its_whole_reason(self):
        self.assertEqual(self.got["why"], [["Its story"], True, "Why it waits", ["Your decisions"], True, "What it asks of you"])

    def test_the_owners_checks_say_the_day_that_counts_also_on_a_phone(self):
        self.assertEqual(self.got["days"], ["2 end today", "1 past its last day, 1 ends today", "Next last day: DAY", "No last day is set"])

    def test_a_task_opened_from_a_list_leads_back_to_its_row(self):
        name = "Only you can make these checks"
        self.assertEqual(self.got["inner"], ["Back to the list", "Finished part 20", name, "check:EYES-1:OLD-20", True, "mine"])
        self.assertEqual(self.got["levels"], [name, True, "tasks"])             # a phone's Back goes the same way

    def test_the_owners_check_is_the_first_thing_in_its_task(self):
        self.assertEqual(self.got["todo"], ["Your check: Needs eyes, the owner: the button is blue.", "Your decisions 2 asked of you", "Your check, EYES-2"])
        self.assertTrue(self.got["menu"])
        self.assertEqual(self.got["title"], [False, True])            # a phone says "Needs you" when the headline does not

    def test_what_waits_stands_by_what_it_waits_for_and_a_set_day_says_why(self):
        self.assertEqual(self.got["kinds"], ["1 Your word Named above", "1 A set day Title of WEB-4 · 4 more behind it", "1 Its turn, in your order Title of WEB-15", "1 A task that was set aside Title of WEB-13",
                                             "1 Another reason Title of WEB-14", "1 You put it off A darker blue"])
        self.assertEqual(self.got["held"], ["Held until Wed 11 Mar 2099 06:30."])           # the first of the line; its whole reason is on its own screen

    def test_the_line_joins_what_waits_and_sets_the_side_way_in(self):
        rows = self.got["line"]
        self.assertEqual([r[0] for r in rows], [f"waits:WEB-{i}" for i in (4, 8, 5, 6, 7)])
        left = rows[0][1]
        self.assertEqual([r[1] - left for r in rows], [0, 22, 0, 0, 0])
        self.assertTrue(all(r[2] for r in rows))
        for a, b in zip(rows, rows[1:]):
            self.assertLessEqual(abs(a[4] - b[3]), 1)

    def test_the_live_checks_are_few_until_asked_for(self):
        self.assertEqual(self.got["checks"], ["The autopilot still has to make 11.", ["1 finished task failed its own", "4 Past their last day", "7 Later, or no day"]])
        self.assertEqual(self.got["allChecks"], ["Checks later, or no day", 7])
        self.assertEqual(self.got["failed"], ["Finished part 9 OLD-9 · P2 Live check failed"])
        self.assertEqual(self.got["note"][0], "The autopilot’s own note")
        self.assertGreater(self.got["note"][1], 300)
        self.assertEqual(self.got["gone"], [True, True, "Checks later, or no day"])        # cut at three lines, whole after a press, and no task opens

    def test_a_task_has_a_screen_that_says_at_once_what_counts_and_opens_one_part_at_a_time(self):
        name = "Keep the menu from <b>jumping</b>"
        where, title, now, then, steps, rows, bodies = self.got["task"]
        self.assertEqual((where, title, now, then, bodies), ("tasks?task=WEB-1", name, "Tue 10 Mar 2099 11:30: <b>built</b>, review owed.", "After that: its fresh review.", 0))
        self.assertEqual([s.split()[0] for s in steps], ["Planned", "Built", "Reviewed", "Pushed", "Seen"])
        year = "" if datetime.now(timezone(timedelta(hours=5, minutes=30))).year == 2027 else " 2027"              # said only when it is not this one
        self.assertEqual([rows[0], rows[1], rows[4], rows[5]], ["Its story What was done", "Your decisions 1 on record", "What waits for it 1 task", "Its history 12 entries, the last on 9 Mar" + year])
        self.assertEqual(self.got["box"], [True] * 5)             # over the page, whole without scrolling, the page and the menu wait behind it
        self.assertEqual(self.got["ring"], ["dx", False])
        self.assertEqual(self.got["parts"], [[1, 8], [1, 12], [1, ["What was done last", "How far it is, by its newest summary", "Where it came from"]], [1, ["What you decided"], ["Blue, not red."]], 0])
        self.assertEqual(self.got["beside"], [True, True, True, False, True, True])      # scrolled down, its beginning is out of sight, and the next one's is not
        self.assertEqual(self.got["narrow"], [False, True, True])
        self.assertEqual(self.got["proofPart"], [["Tests", "Review", "Pushed", "Seen live"], ["proof?task=WEB-1"]])

    def test_its_address_opens_it_again_and_back_shuts_it_on_a_computer_too(self):
        name = "Keep the menu from <b>jumping</b>"
        self.assertEqual(self.got["reload"], ["tasks?task=WEB-1", name])
        self.assertEqual(self.got["hop"], ["tasks?task=WEB-15", "Title of WEB-15", "Comes after WEB-1 and API-3, while one of them can run.", "Back to WEB-1", [name, "Title of API-3"]])
        self.assertEqual(self.got["hopBack"], ["tasks?task=WEB-1", name, ["These wait for it"], "near:WEB-15"])
        self.assertEqual(self.got["shut"], [True, "tasks", "now:WEB-1", False] + [True, "tasks", "now:WEB-1"] * 2)
        self.assertEqual(self.got["shared"], [[name, "Back to the tasks"], [True, "tasks", 1]] * 2 + ["“NONE-1” is not in the planning file."])

    def test_the_next_task_and_the_one_before_by_arrow_and_key(self):
        self.assertEqual(self.got["turn"], [True, "After it: Title of API-3", "tasks?task=API-3", "Title of API-3", "d:after", "tasks?task=WEB-2", "tasks?task=WEB-1", ["Its story"], "d:back", True, "tasks"])

    def test_from_a_task_to_its_tokens_and_back_to_the_part_that_was_open(self):
        self.assertEqual((self.got["cost"], self.got["costBack"]), ("cost?task=WEB-1", ["tasks?task=WEB-1", True, "Keep the menu from <b>jumping</b>", "d:cost", True, True, "now:WEB-1"]))
        self.assertEqual(self.got["leftShut"], [True, "Waits for: a set day"])

    def test_a_receipt_that_cannot_be_read_leaves_the_rest_standing(self):
        self.assertEqual(self.got["unread"], ["Tue 10 Mar 2099 11:30: <b>built</b>, review owed.", "Pushed not read", ["Its proof The receipt cannot be worked out.", "Its sessions and tokens The receipt cannot be worked out."]])

    def test_the_other_lists_and_back(self):
        self.assertEqual(self.got["done"], [20, ["Finished part 9 OLD-9 · P2 Live check failed", "Finished part 0 OLD-0 · P2 · Seen working live"], ["Live check failed"]])
        self.assertEqual((self.got["more"], self.got["back"]), ([30, 0], ["tasks", 30]))
        self.assertEqual(self.got["aside"], ["Paused1", "Dropped1"])

    def test_the_filter_and_where_else_it_matches(self):
        self.assertEqual(self.got["elsewhere"], ["No open task matches, but 1 that is done.", "No open task here. See the 1 done", 1])
        self.assertEqual(self.got["there"], ["Finished part 7"])
        self.assertEqual(self.got["prio"], ["2 open tasks match.", ["Keep the menu from <b>jumping</b>", "Title of API-3"]])
        kinds, rows, said = self.got["chain"]
        way = "Before it, in this order: WEB-4 (waits for its day), WEB-5, WEB-6 and API-9 (waits for your word)."
        self.assertEqual((kinds, rows), (["Another task"], ["Title of WEB-7 WEB-7 · P2 Needs WEB-6 and API-9."]))
        self.assertIn(way, said)
        self.assertEqual(self.got["carried"], ["OLD-7 is done.", ["Finished part 7"]])

    def test_a_phone_has_the_plan_in_order_and_one_task_in_a_sheet(self):
        self.assertEqual(self.got["order"], sorted(self.got["order"]))
        self.assertEqual(self.got["sheet"], ["Title of API-3", True, [0, 0, 390, 844, True]])          # the whole screen
        self.assertEqual(self.got["held2"], [True, True, True])
        self.assertEqual(self.got["swipe"], ["tasks?task=API-3", "tasks?task=API-3", "tasks?task=WEB-2", "tasks?task=API-3"])
        self.assertEqual(self.got["sheetShut"], [True, "tasks", "next:API-3"])
        self.assertEqual(self.got["show"], "Show 3 open tasks")

    def test_a_phones_back_from_a_tasks_tokens_goes_through_the_task_and_its_list(self):
        self.assertEqual(self.got["away"], ["proof?task=OLD-20", "Finished part 20", [2, True], "Only you can make these checks", True, "tasks", 0])
        name = "Keep the menu from <b>jumping</b>"
        self.assertEqual(self.got["proof"], ["proof?task=WEB-1", "Back to the task", "tasks?task=WEB-1", name, True] * 2)
        self.assertEqual(self.got["on"], [False, "tasks?task=WEB-1", True, "tasks"])
        self.assertEqual(self.got["shutStays"], ["sessions", "tasks", True])

    def test_a_tasks_name_in_the_headline_stays_on_one_line(self):
        self.assertEqual(self.got["broken"], [1, []])

    def test_it_is_drawn_again_only_when_the_plan_changed_and_says_when_it_cannot_be_read(self):
        self.assertEqual(self.got["same"], [2, "yes"])
        self.assertRegex(self.got["stale"][0], r"^The planning file cannot be read\. This is the plan as of \d\d:\d\d\.$")
        self.assertEqual(self.got["stale"][1], 1)

    def test_nothing_planned_nothing_open_and_nothing_read_each_say_so(self):
        self.assertEqual(self.got["empty"], ["The planning file holds no task.", "It fills with the first task that is planned."])
        self.assertEqual(self.got["allDone"][0], "Every planned task is done.")
        self.assertEqual(self.got["lost"], ["The plan cannot be shown.", "The planning file cannot be read."])
        self.assertEqual(self.got["errors"], [])


if __name__ == "__main__":
    unittest.main()
