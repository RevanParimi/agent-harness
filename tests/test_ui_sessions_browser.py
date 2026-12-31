"""The Sessions page driven in a browser (SCR-2): the list, one session, the ways between them, the carried night.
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
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ui"))
sys.path.insert(0, str(ROOT / "tests"))

import server  # noqa: E402
from test_ui_browser import MODULES, invented_log, playwright_here  # noqa: E402


def full_log(folder: Path) -> Path:
    """The invented log, with a session that says all there is to say (`big`), and enough others for a second page."""
    path = invented_log(folder)
    db = sqlite3.connect(path)

    def add(table, **row):
        db.execute(f"INSERT INTO {table}({','.join(row)}) VALUES({','.join('?' * len(row))})", list(row.values()))

    at = lambda minute: (datetime(2025, 3, 9, 15, 0) + timedelta(minutes=minute)).strftime("%Y-%m-%dT%H:%M:%SZ")
    add("phases", run_id="big", session_id="sbig", started=at(0), ended=at(70), status="DONE", model="opus", kind="story")
    add("sessions", session_id="sbig", kind="phase", run_id="big", account="b", effort="high", started=at(0), ended=at(70),
        model="claude-opus-5-6", cost_usd=9.5, context_first=40000, context_peak=360000, tool_calls=66, tool_errors=1,
        input=100, cache_read=9000000, output=64000)
    add("summaries", id="big", ts=at(70), title="WEB-7 · implement · light · done", story="WEB-7", run_id="big",
        body="**What I did**\n" + "".join(f"- Thing {n}, told at some length so that it takes more than one line on a phone.\n" for n in range(1, 6))
        + "**Needs you**\n- Choose one of the two layouts.\n")
    for n in range(1, 66):
        add("calls", session_id="sbig", call_id=f"c{n}", n=n, ts=at(n), input=2, output=1000, cache_read=40000 + (n - 1) * 5000 - 2)
        name = ("Bash", "Read", "mcp__chrome-devtools__take_screenshot", "Grep", "Edit", "Write", "WebFetch")[n % 7]
        add("tools", session_id="sbig", tool_use_id=f"t{n}", call_n=n, ts=at(n), name=name, out_chars=9000, error=n == 14, seconds=n,
            note="Look at the plan <b>now</b>" if n % 2 else None,
            target="/home/someone/a/rather/long/folder/that/does/not/fit/on/a/phone/plan_of_the_week.py")
    for n, (by, text) in enumerate([("runner", "continue"), ("system", "<task-notification> done"), ("owner", "Why is it so big? " * 20)], start=1):
        add("qa", session_id="sbig", n=n, asked_at=at(n * 10), asked_by=by, question=text, answer="Because it read much.\nThen more.",
            calls=(20, 20, 25)[n - 1])
    add("sessions", session_id="sbig.h", kind="subagent", parent_id="sbig", started=at(5), ended=at(9), model="claude-haiku-5-5",
        context_peak=70000, tool_calls=4, input=5000)
    add("tools", session_id="sbig", tool_use_id="ta", call_n=5, ts=at(5), name="Agent", out_chars=0, note="Fresh review")
    # a review that was sent back, and why only in its fourth point
    db.execute("UPDATE summaries SET title = 'WEB-2 · fresh review · light · sent back', body = ? WHERE run_id = '8-2'",
               ("**What I did**\n- Reviewed WEB-2 (the foot) as one who wrote none of it, line by line and twice, and it keeps no true news.\n- Read it.\n- Ran it.\n- The filter deletes too much.\n",))
    # a phase by day with no summary, and a last answer with a space at the end of its lines
    add("phases", run_id="mute", session_id="smute", started="2025-02-02T06:00:00Z", ended="2025-02-02T07:00:00Z", status="DONE", model="opus", kind="story")
    add("sessions", session_id="smute", kind="phase", run_id="mute", started="2025-02-02T06:00:00Z", ended="2025-02-02T07:00:00Z",
        model="claude-opus-5-6", context_peak=80000, input=1000, tool_calls=1, cost_usd=1)
    add("qa", session_id="smute", n=1, asked_at="2025-02-02T06:00:00Z", asked_by="runner", question="continue", calls=1,
        answer="### What I did\n\n" + "- A thing that is told in as many words as it takes to fill two lines and more.                              \n" * 12)
    # by day, so on no night: 39 chats, of 90K and one of 250K
    for n in range(39):
        add("sessions", session_id=f"chat{n}", kind="manual", started=f"2025-02-{1 + n % 20:02}T06:{n:02}:00Z", ended=f"2025-02-{1 + n % 20:02}T07:{n:02}:00Z",
            model="claude-opus-5-6", context_peak=250000 if n == 3 else 90000, input=1000, tool_calls=1, cost_usd=1)
        add("qa", session_id=f"chat{n}", n=1, asked_at="2025-02-01T06:00:00Z", asked_by="owner", question=f"Question {n}?", answer="Yes.", calls=1)
    db.commit()
    db.close()
    return path


SCRIPT = r"""
const { chromium } = require('playwright');
const base = process.argv[1], out = {}, errors = [];
(async () => {
  const browser = await chromium.launch({ args: ['--disable-3d-apis'] });
  const ready = async p => { await p.waitForTimeout(80); await p.waitForSelector('#page[aria-busy=false]', { state: 'attached' }); };
  const open = async (path, width = 1440, height = 900) => {
    const c = await browser.newContext({ viewport: { width, height }, isMobile: width < 1000, hasTouch: width < 1000, serviceWorkers: 'block' });
    const p = await c.newPage();
    p.setDefaultTimeout(20000);
    p.on('pageerror', e => errors.push(String(e)));
    p.on('console', m => m.type() === 'error' && !/outfit|404|ERR_FAILED/.test(m.location().url + m.text()) && errors.push(m.text()));
    await p.goto(base + path);
    await ready(p);
    return p;
  };
  const see = (p, s) => p.locator(s + ':visible').count();
  const text = async (p, s) => (await see(p, s)) ? (await p.locator(s + ':visible').first().innerText()).replace(/\s+/g, ' ') : '';
  const click = async (p, s, more) => { await p.locator(s, more).first().click(); await ready(p); };
  const at = p => new URL(p.url()).pathname.slice(1) + new URL(p.url()).search;
  const links = p => p.locator('#side a.pl').evaluateAll(all => all.map(a => a.getAttribute('href')));

  const ses = '#list a.ses', all = '#list .ses', dx = '#detail .dx';
  const part = async (p, id) => { await p.locator(`[data-k="part:${id}"]`).click(); await p.waitForTimeout(80); };
  const now = p => text(p, '#detail .snow');

  // four walks through the app, side by side: each has a browser window of its own
  const walks = [async () => {
  // 1. the list: what it says, its sizes as drawn, a folded row, more of it, its order
  let p = await open('sessions');
  out.head = await text(p, 'h1');
  out.rows = [await see(p, all)];
  out.lines = await p.locator(all).evaluateAll(rows => rows.slice(2, 5).map(r => [...r.children].map(e => e.innerText.replace(/\s+/g, ' ').trim())));
  const grp = '[data-k="fold:2025-03-09 WEB-1"]';
  await click(p, grp);
  out.unfolded = [await p.locator(grp).getAttribute('aria-expanded'), await see(p, '.inside .ses'), await text(p, '.inside .ses'), await p.evaluate(() => document.activeElement.dataset.k)];
  await p.locator('.inside .ses').nth(1).click(); await ready(p);
  const deep = at(p);
  await p.goBack(); await ready(p);
  out.foldedBack = [deep, at(p), await see(p, '.inside .ses'), await p.evaluate(() => document.activeElement.dataset.k)];
  await click(p, grp);
  out.unfolded.push(await see(p, '.inside'));
  out.bars = await p.locator('.col').evaluateAll(all => all.map(c => [+c.querySelector('b').textContent, c.querySelector('i').getBoundingClientRect().height]));
  out.oneSize = await (async () => { await click(p, '.col:has-text("200 to")'); const got = [await see(p, all), await text(p, 'h1'), await text(p, '.fbtn.on')]; await click(p, '.clear'); return got; })();
  out.more = await text(p, '[data-k=more]');
  await click(p, '[data-k=more]'); out.rows.push(await see(p, all));
  await click(p, '[data-k=more]'); out.rows.push(await see(p, all));
  await click(p, '[data-k="Order:peak"]');
  out.first = [await text(p, all), await see(p, '#list .grp')];
  out.level = await p.locator('#list .ses .lvl').first().evaluate(e => [...e.children].map(i => i.getBoundingClientRect().width / e.getBoundingClientRect().width));
  await click(p, '[data-k="Order:tokens"]');
  out.tokens = [await see(p, '#list .sesh'), await text(p, '#list .size'), await see(p, '#list .lvl')];

  // 2. Back brings the list as it was: its order, how much of it, and the place
  await click(p, '[data-k="Order:late"]'); await click(p, '[data-k=more]'); await click(p, '[data-k=more]');
  await p.locator(all).nth(38).scrollIntoViewIfNeeded(); await p.waitForTimeout(100);
  const y = await p.evaluate(() => scrollY), id = await p.locator(all).nth(38).getAttribute('href');
  await p.locator(all).nth(38).click(); await ready(p);
  out.opened = [at(p) === id, y > 500, await p.evaluate(() => document.querySelector('#main').inert)];
  await click(p, dx); await p.waitForTimeout(150);
  out.place = [Math.abs(await p.evaluate(() => scrollY) - y) < 60, at(p), await see(p, all), await see(p, '#detail')];
  await click(p, '[data-k="Order:peak"]'); await click(p, ses); await p.goBack(); await ready(p);
  out.order = await p.locator('[data-k="Order:peak"]').getAttribute('aria-pressed');

  // 3. one session: what it says at once, its parts, one open at a time, choosing a tool, the failed calls
  await click(p, ses);
  const mute = await open('sessions?session=mute');
  await part(mute, 'did');
  out.last = [await text(mute, '#did h2'), await text(mute, '#did .last'), await mute.evaluate(() => {
    // its words, line by line, against the box that cuts them
    const box = document.querySelector('#did .last'), range = document.createRange(), right = box.getBoundingClientRect().right;
    range.selectNodeContents(box);
    return Math.max(...[...range.getClientRects()].map(r => r.right)) <= right + 1;
  }), await mute.locator('#did .last').evaluate(e => e.offsetHeight)];
  await mute.locator('#did [data-k="fold:last"]').click();
  out.last.push(await mute.locator('#did .last').evaluate(e => e.offsetHeight), await text(mute, '#detail .snext'));
  await mute.context().close();
  out.one = [at(p), await text(p, '#detail h2'), await text(p, '#detail .shead > .mut'), await now(p), await text(p, '#detail .snext'), await p.title()];
  out.atOnce = (await p.locator('#detail').innerText()).split(/\s+/).length;
  out.parts = await p.locator('#detail .srow').evaluateAll(all => all.map(b => b.innerText.replace(/\s+/g, ' ')));
  await part(p, 'size'); out.fill = await text(p, '#fill');
  const box = await p.locator('#grow .bars').boundingBox();
  await p.mouse.move(box.x + box.width - 3, box.y + 60); await p.waitForTimeout(60);
  out.told = await text(p, '.told');
  await part(p, 'tools'); out.oneOpen = await p.locator('#detail [aria-expanded=true]').count();
  out.tools = await p.locator('#tools .tool').count();
  await click(p, '#tools .tool', { hasText: 'take screenshot' });
  out.chosen = [await text(p, '#steps h2'), await see(p, '#steps li')];
  await click(p, '#steps button', { hasText: 'failed' });
  out.failed = [await text(p, '#steps h2'), await see(p, '#steps li')];
  out.markup = await p.locator('#detail b b, #detail p b').count();
  await part(p, 'did');
  out.needs = [await text(p, '#did .open-ask'), await text(p, '#did .points')];
  await p.locator('#did [data-k="fold:did"]').click();
  out.points = await p.locator('#did .points').last().locator('li').count();
  await part(p, 'asked');
  await p.locator('#asked summary').last().click();
  out.answer = await text(p, '#asked details[open] .ans');
  // drawn again by its minute, what is open stays open
  await p.evaluate(() => { document.dispatchEvent(new Event('visibilitychange')); }); await p.waitForTimeout(200);
  out.stillOpen = await p.locator('#asked details[open]').count();
  // loaded again it is open again, with its parts shut
  await p.reload(); await ready(p);
  out.reload = [at(p), await text(p, '#detail h2'), await p.locator('#detail [aria-expanded=true]').count(), await see(p, all)];

  // 4. a helper opens as a session, leads to the one that started it, and Back to where it was opened
  await part(p, 'help'); await click(p, '#help .tool');
  out.helper = [await text(p, '#detail h2'), await now(p), await text(p, dx)];
  await part(p, 'did'); await click(p, '[data-k=up]');
  out.parent = [at(p), await now(p)];
  await click(p, dx); await click(p, dx);
  out.upAgain = [at(p), await p.locator('[data-k="part:help"]').getAttribute('aria-expanded'), await p.evaluate(() => document.activeElement.dataset.k)];

  // a search says where it found what the row does not show, and unfolds the row it lies in; shut there it stays shut
  await p.goto(base + 'sessions'); await ready(p);
  await p.locator('.find').fill('true news'); await ready(p);
  out.hit = [await see(p, all), await text(p, '#list .hit')];
  await p.locator('.find').fill('did the thing'); await ready(p);
  out.hits = [await p.locator('#list .grp').first().getAttribute('aria-expanded'), await see(p, '.inside .ses')];
  await click(p, '#list .grp'); out.hits.push(await p.locator('#list .grp').first().getAttribute('aria-expanded'));
  // a window that turns narrow and wide again leaves it open, though the page of tasks, which has such a screen too, is loaded beside this one
  await p.goto(base + 'sessions?session=big'); await ready(p); await p.waitForFunction(() => window.ScreenLogic && document.querySelector('script[src*="app.js"]'));
  await p.waitForTimeout(400);
  out.turned = [];
  for (const width of [900, 1440]) { await p.setViewportSize({ width, height: 900 }); await p.waitForTimeout(150); out.turned.push(await see(p, '#detail'), await p.locator('#detail.beside').count()); }
  // sent back, it says at once why, until something else is pressed; and it does not open the next one's
  await p.goto(base + 'sessions?night=2025-03-08'); await ready(p);
  out.end = [await text(p, '#out')];
  await click(p, '#out button'); out.end.push(await see(p, all), await see(p, '#out'), await text(p, '.fbtn.on'));
  await click(p, ses);
  out.why = [await p.locator('[data-k="part:did"]').getAttribute('aria-expanded'), await text(p, '#did .points')];
  await p.goto(base + 'sessions?session=8-2'); await ready(p);
  await click(p, '[data-k="d:before"]'); out.why.push(await p.locator('#detail [aria-expanded=true]').count());
  // a part one opened oneself is open in the next one too
  await part(p, 'figures'); await click(p, '[data-k="d:before"]');
  out.stays = [at(p) !== 'sessions?session=8-2', await p.locator('[data-k="part:figures"]').getAttribute('aria-expanded')];

  // 5. the arrows go through the list as filtered, in time, and take one step of the history together
  await p.goto(base + 'sessions'); await ready(p);
  await p.locator('.find').fill('question 1?'); await ready(p);
  await p.locator('.find').fill('question 1'); await ready(p);
  out.found = await see(p, all);
  await click(p, ses);
  const first = at(p);
  out.ends = [await p.locator('[data-k="d:after"]').isDisabled()];
  await p.keyboard.press('ArrowLeft'); await ready(p);
  await click(p, '[data-k="d:before"]');
  out.ends.push(at(p) !== first);
  await p.goBack(); await ready(p);
  out.afterArrows = [at(p), await see(p, all)];
  await click(p, '.clear');
  await p.close();
  }, async () => {
  // 6. the night: chosen on Tonight, it leads to that night's sessions, and back; a session opened there keeps it
  let p = await open('?night=2025-03-09');
  out.carried = await links(p);
  await click(p, '#side a[data-page=sessions]');
  out.night = [at(p), await text(p, 'h1'), await text(p, '#night'), await links(p)];
  await click(p, ses);
  const behind = await text(p, 'h1');
  await click(p, dx);
  out.nightKept = [behind === out.night[1], at(p), await text(p, '#night')];
  // a newer log that comes while a session is open draws the list behind it, still of that night
  await click(p, ses);
  await p.route('**/sessions.json*', async r => { const got = await (await r.fetch({ url: base + 'sessions.json' })).json(); await r.fulfill({ json: { ...got, collected_at: '2026-12-30T12:59:00Z' } }); });
  await p.evaluate(() => { document.dispatchEvent(new Event('visibilitychange')); }); await p.waitForTimeout(400);
  out.nightBehind = [/Log read Wed 18:29/.test(await p.locator('#sub').textContent()), (await p.locator('h1').textContent()) === out.night[1], await see(p, '#detail')];
  await p.unroute('**/sessions.json*');
  await click(p, dx); await p.waitForTimeout(150); out.nightBehind.push(at(p));
  await click(p, '#earlier');
  out.earlier = at(p);
  await click(p, '#later'); await click(p, '#later'); await click(p, '#later');
  out.every = [at(p), await text(p, '#night'), await links(p)];
  // from Tonight's panel to the whole session, and back to the night
  await p.goto(base + '?night=2025-03-09'); await ready(p);
  await click(p, '[data-k=sessions]');
  await click(p, '#late .s', { hasText: 'WEB-7' });
  await click(p, '[data-k="d:whole"]');
  out.whole = [at(p), await text(p, dx), await now(p)];
  await click(p, dx); await p.waitForTimeout(150); await ready(p);
  out.backToNight = [at(p), await see(p, '#late .s')];
  await p.close();
  }, async () => {
  // 7. asked for directly, and one that is not there
  let p = await open('sessions?session=big');
  out.direct = await text(p, dx);
  await click(p, dx);
  out.directBack = [at(p), await see(p, all), await see(p, '#detail')];
  // every session of its task, from there
  await p.goto(base + 'sessions?session=9-0'); await ready(p);
  await part(p, 'did'); await click(p, '[data-k=same]');
  out.same = [at(p), await see(p, '#detail'), await see(p, all), await see(p, '#list .grp'), await text(p, all)];
  await p.goto(base + 'sessions?session=nobody'); await ready(p);
  out.nobody = [await text(p, '#detail'), await text(p, 'h1')];
  await click(p, dx);
  out.nobodyLeft = [await see(p, all), await see(p, '#stale'), at(p)];
  // no figures for a phase without a session, said and not guessed
  await p.goto(base + 'sessions?session=now-0'); await ready(p);
  out.noRecord = [await now(p), await p.locator('#detail .srow.none1').evaluateAll(all => all.map(b => b.innerText.replace(/\s+/g, ' ')))];
  // words from the search that match nothing
  await p.goto(base + 'sessions'); await ready(p);
  await p.locator('.find').fill('zzz'); await ready(p);
  out.nothing = [await text(p, 'h1'), await text(p, '#list .none')];
  await p.close();
  }, async () => {
  // 8. a phone: the same, under the thumb
  let p = await open('sessions', 390, 844);
  out.phoneSizes = [await see(p, '.col')];
  await click(p, '[data-k=sizes]');
  out.phoneBars = await p.locator('.col').evaluateAll(all => all.map(c => [+c.querySelector('b').textContent, c.querySelector('i').getBoundingClientRect().height]));
  await click(p, '[data-k=sizes]'); out.phoneSizes.push(await see(p, '.col'));
  await click(p, ses);
  out.phoneWays = await p.locator('#detail .dtop button').evaluateAll(all => all.map(b => b.getBoundingClientRect().top > innerHeight / 2));
  await p.evaluate(() => history.back()); await p.waitForTimeout(200); await ready(p);
  out.phoneList = [at(p), await see(p, '#detail')];
  await p.goto(base + 'sessions?session=big'); await ready(p);
  await part(p, 'tools');
  await p.locator('#tools .tool').first().click(); await p.waitForTimeout(150);
  out.phoneSteps = await p.evaluate(() => { const r = document.querySelector('#steps').getBoundingClientRect(); return r.top >= -1 && r.top < innerHeight / 2; });
  await p.evaluate(() => history.back()); await p.waitForTimeout(200); await ready(p);
  out.phoneDirect = [at(p), await see(p, '#detail'), await see(p, all)];
  await p.goto(base + 'sessions?session=big'); await ready(p);
  await click(p, dx); await p.waitForTimeout(200);
  out.phoneLeft = [at(p), await see(p, '#detail')];
  await p.reload(); await ready(p); out.phoneLeft.push(at(p), await see(p, '#detail'));
  // from tonight's sheet on a phone, Back lands on the night and not on an empty step
  await p.goto(base + '?night=2025-03-09'); await ready(p);
  await click(p, '#late .open'); await click(p, '[data-k="d:whole"]');
  await p.evaluate(() => history.back()); await p.waitForTimeout(150); await ready(p);
  out.phoneBack = [at(p), await see(p, '#detail'), await p.evaluate(() => document.querySelector('#main').inert)];
  // offline: the list read before is still there, and the line says why it is old; a session read before opens, one never read says it
  await p.goto(base + 'sessions'); await ready(p);
  await click(p, '[data-k="open:big"]'); await click(p, dx);
  await p.route('**/*.json*', r => r.abort());
  await p.evaluate(() => { document.dispatchEvent(new Event('visibilitychange')); }); await p.waitForTimeout(200);
  out.offline = [await see(p, all), await text(p, '#stale p')];
  await click(p, '[data-k="open:big"]'); out.offline.push(await now(p)); await click(p, dx);
  await click(p, '[data-k="open:9-2"]'); out.offline.push(await text(p, '#detail .dtop + .mut, #detail > .mut'));
  }];
  await Promise.all(walks.map(walk => walk()));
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
        httpd = server.make_server(0, db=full_log(Path(tmp.name)), font=server.FONT)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            run = subprocess.run(["node", "-e", SCRIPT, f"http://127.0.0.1:{httpd.server_address[1]}/"], capture_output=True, text=True,
                                 timeout=120, env={**os.environ, "NODE_PATH": str(MODULES)})
        finally:
            httpd.shutdown()
            httpd.server_close()
        if run.returncode:
            raise AssertionError(run.stderr[-2000:])
        cls.got = json.loads(run.stdout)

    def test_the_list_says_how_many_and_how_many_went_over(self):
        self.assertEqual(self.got["head"], "49 sessions since 1 February. 2 went over the 200K budget.")
        self.assertEqual(self.got["rows"], [14, 42, 47])                      # two of the 49 are folded into their task's row
        self.assertEqual(self.got["more"], "Show more: 33 older")

    def test_a_row_is_when_what_how_it_ended_and_how_big(self):
        self.assertEqual(self.got["lines"], [["20:30", "WEB-7, implement", "Completed", "360K past the budget"], ["20:10", "WEB-2, implement", "Completed", "90K"],
                                             ["19:10", "WEB-1", "2 sessions, the last completed", "90K"]])

    def test_a_folded_row_opens_its_sessions_and_back_finds_them_open(self):
        is_open, rows, one, focus, shut = self.got["unfolded"]
        self.assertEqual((is_open, rows, focus, shut), ("true", 2, "fold:2025-03-09 WEB-1", 0))
        self.assertTrue(one.startswith("19:10 "), one)
        self.assertEqual(self.got["foldedBack"], ["sessions?session=9-0", "sessions", 2, "open:9-0"])

    def test_the_bars_are_as_high_as_their_counts(self):
        self.assertEqual(self.got["phoneSizes"], [0, 0])                       # behind a press there
        for name in ("bars", "phoneBars"):
            bars = self.got[name]
            most, high = max(bars)
            self.assertEqual(sum(n for n, _ in bars), 49)
            for n, height in bars:
                self.assertAlmostEqual(height / high, n / most, delta=0.02, msg=f"{name} {bars}")

    def test_a_bar_of_the_sizes_is_a_filter(self):
        rows, head, menu = self.got["oneSize"]
        self.assertEqual((rows, menu), (1, "200 to 300K"))
        self.assertIn("1 session matches", head)

    def test_a_sessions_bar_is_split_at_the_budget(self):
        inside, past, _ = self.got["level"]
        self.assertAlmostEqual(inside, 0.4, delta=0.01)
        self.assertAlmostEqual(past, 160 / 500, delta=0.01)

    def test_in_the_other_orders_each_session_has_its_row_and_the_figure_of_the_order(self):
        self.assertTrue(self.got["first"][0].startswith("9 Mar, 20:30 WEB-7, implement"), self.got["first"])
        self.assertEqual(self.got["first"][1], 0)
        self.assertEqual(self.got["tokens"], [0, "9.1M", 0])

    def test_back_brings_the_list_as_it_was_left(self):
        self.assertEqual(self.got["opened"], [True, True, True])
        self.assertEqual(self.got["place"], [True, "sessions", 47, 0])
        self.assertEqual(self.got["order"], "true")

    def test_one_session_answers_at_once_how_big_and_what_it_asked(self):
        at, name, facts, now, asks, title = self.got["one"]
        self.assertEqual((at, name, title), ("sessions?session=big", "WEB-7, implement", "Harness · WEB-7, implement"))
        self.assertEqual(facts, "Implement · Opus 5.6 at high effort · account b · Sun 9 Mar, 20:30 to 21:40")
        self.assertRegex(now, "^This session grew to 360K, 160K past the budget. ")
        self.assertEqual(asks, "It needs you: Choose one of the two layouts.")
        self.assertLess(self.got["atOnce"], 120)

    def test_the_rest_lies_in_parts_of_which_one_is_open(self):
        self.assertEqual(self.got["parts"], ["What it did 5 points, and what it asked of you", "How it grew 65 calls, 360K at the highest", "Its figures 9.1M tokens, 1h 10m", "Its tools 66 calls, 1 failed",
                                             "What it was told 2 messages", "Its helpers 1 helper, 5K tokens"])
        self.assertEqual(self.got["oneOpen"], 1)
        self.assertRegex(self.got["fill"], "What it began with 40K ?11%")
        self.assertEqual(self.got["needs"], ["Needs you", "Choose one of the two layouts."])

    def test_its_address_opens_it_again(self):
        self.assertEqual(self.got["reload"], ["sessions?session=big", "WEB-7, implement", 0, 14])

    def test_a_tool_shows_its_calls_and_the_failed_ones_are_one_tap_away(self):
        self.assertEqual(self.got["tools"], 6)
        self.assertEqual(self.got["chosen"], ["The biggest calls of chrome-devtools: take screenshot", 6])
        self.assertEqual(self.got["failed"], ["The calls that failed", 1])

    def test_words_of_the_log_are_never_markup(self):
        self.assertEqual(self.got["markup"], 0)

    def test_what_is_folded_opens_and_stays_open(self):
        self.assertEqual(self.got["points"], 5)
        self.assertEqual(self.got["answer"], "Because it read much. Then more.")
        self.assertEqual(self.got["stillOpen"], 1)

    def test_a_phase_with_no_summary_shows_its_last_answer(self):
        head, words, inside, folded, whole, at_once = self.got["last"]
        self.assertEqual((head, inside), ("Its last answer", True))
        self.assertTrue(words.startswith("What I did - A thing that is told"), words)
        self.assertGreater(whole, folded * 2)
        self.assertRegex(at_once, "^Its last answer: A thing that is told")

    def test_a_bar_of_the_growth_tells_what_came_in(self):
        self.assertRegex(self.got["told"], r"^Calls? 6[45].*: 360K, up \d+K\. .* added (most of it|the largest part): \d+K\. The biggest single call: ")

    def test_a_helper_is_a_session_and_back_leads_through_what_was_opened(self):
        self.assertEqual(self.got["helper"], ["Fresh review", "This helper stayed within the budget, at 70K.", "Back to the session"])
        self.assertEqual(self.got["parent"][0], "sessions?session=big")
        self.assertIn("This session grew", self.got["parent"][1])
        self.assertEqual(self.got["upAgain"], ["sessions?session=big", "true", "help:sbig.h"])

    def test_a_search_shows_the_words_it_found_and_opens_the_row_they_are_in(self):
        self.assertEqual(self.got["hit"][0], 1)
        self.assertIn("true news", self.got["hit"][1])
        self.assertEqual(self.got["hits"], ["true", 4, "false"])

    def test_a_window_that_turns_keeps_the_session_open(self):
        self.assertEqual(self.got["turned"], [1, 0, 1, 1])

    def test_a_nights_bad_end_is_one_press_away_and_says_why(self):
        self.assertEqual(self.got["end"], ["1 sent back", 1, 0, "Sent back"])
        self.assertEqual(self.got["why"][0], "true")
        self.assertIn("The filter deletes too much.", self.got["why"][1])
        self.assertEqual(self.got["why"][2], 0)
        self.assertEqual(self.got["stays"], [True, "true"])

    def test_the_arrows_follow_the_filtered_list_and_one_back_leaves_them(self):
        self.assertEqual(self.got["found"], 11)                          # 1 and 10 to 19
        self.assertEqual(self.got["ends"], [True, True])
        self.assertEqual(self.got["afterArrows"], ["sessions", 11])

    def test_the_chosen_night_is_carried_between_the_pages(self):
        self.assertEqual(self.got["carried"], ["./", "sessions?night=2025-03-09", "cost", "decisions?night=2025-03-09", "trends", "points", "estimate", "models", "record", "tasks", "proof", "health", "alerts", "rules"])
        at, head, night, links = self.got["night"]
        self.assertEqual((at, night), ("sessions?night=2025-03-09", "‹ Night of 9 March ›"))
        self.assertIn("4 sessions on the night of 9 March.", head)
        self.assertEqual(links, ["./?night=2025-03-09", "sessions", "cost", "decisions?night=2025-03-09", "trends", "points", "estimate", "models", "record", "tasks", "proof", "health", "alerts", "rules"])
        self.assertEqual(self.got["nightKept"], [True, "sessions?night=2025-03-09", "‹ Night of 9 March ›"])
        self.assertEqual(self.got["nightBehind"], [True, True, 1, "sessions?night=2025-03-09"])
        self.assertEqual(self.got["earlier"], "sessions?night=2025-03-08")
        self.assertEqual(self.got["every"], ["sessions", "‹ Every night ›", ["./", "sessions", "cost", "decisions", "trends", "points", "estimate", "models", "record", "tasks", "proof", "health", "alerts", "rules"]])

    def test_tonights_panel_leads_to_the_whole_session_and_back(self):
        self.assertEqual(self.got["whole"][:2], ["sessions?session=big", "Back to the night"])
        self.assertIn("360K", self.got["whole"][2])
        self.assertEqual(self.got["backToNight"], ["?night=2025-03-09", 4])            # its list is still open

    def test_a_session_asked_for_directly_can_be_left(self):
        self.assertEqual(self.got["direct"], "Back to the sessions")
        self.assertEqual(self.got["directBack"], ["sessions", 14, 0])

    def test_all_sessions_of_its_task_stand_one_by_one(self):
        at, screen, rows, folded, first = self.got["same"]
        self.assertEqual((at, screen, rows, folded), ("sessions", 0, 4, 0))
        self.assertTrue(first.startswith("19:10 "), first)

    def test_a_session_that_is_not_there_is_said_and_can_be_left(self):
        self.assertIn("This session is not in the log.", self.got["nobody"][0])
        self.assertIn("49 sessions", self.got["nobody"][1])
        self.assertEqual(self.got["nobodyLeft"], [14, 0, "sessions"])

    def test_what_was_not_recorded_is_said(self):
        self.assertEqual(self.got["noRecord"], ["This session left no record of its size.", ["How it grew Not recorded", "Its figures Not recorded", "Its tools Not recorded", "What it was told Not recorded", "Its helpers Not recorded"]])

    def test_a_search_with_no_match_says_so(self):
        self.assertIn("Nothing matches", self.got["nothing"][0])
        self.assertIn("No session matches", self.got["nothing"][1])

    def test_a_phone_has_the_ways_under_the_thumb_and_back_shuts_it(self):
        self.assertEqual(self.got["phoneWays"], [True, True, True])
        self.assertEqual(self.got["phoneList"], ["sessions", 0])
        self.assertEqual(self.got["phoneDirect"], ["sessions", 0, 14])
        self.assertTrue(self.got["phoneSteps"])
        self.assertEqual(self.got["phoneLeft"], ["sessions", 0, "sessions", 0])           # by its button too, and for good

    def test_back_on_a_phone_lands_on_the_night(self):
        self.assertEqual(self.got["phoneBack"], ["?night=2025-03-09", 0, False])

    def test_with_no_connection_what_was_read_stays_and_the_line_says_why(self):
        rows, line, known, unknown = self.got["offline"]
        self.assertEqual(rows, 14)
        self.assertIn("cannot be reached", line)
        self.assertIn("360K", known)
        self.assertIn("cannot be reached", unknown)

    def test_no_error_was_raised(self):
        self.assertEqual(self.got["errors"], [])


if __name__ == "__main__":
    unittest.main()
