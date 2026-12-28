"""What only a browser can show of the Tonight page (HARNESS-UI-1, slice 3): changing nights, a night
that rolls over, grabbing the hour sliders, the keys and the focus.

An invented log, the real server, headless Chromium. Skipped where Playwright is not installed.
"""
from __future__ import annotations

import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "ui"))

import agentlog  # noqa: E402
import night  # noqa: E402
import server  # noqa: E402

# Playwright is not this repository's: it is borrowed from a project beside it that has it
MODULES = Path(os.environ.get("UI_NODE_MODULES", ROOT.parent / "StockAgent" / "node_modules"))

SCRIPT = r"""
const { chromium } = require('playwright');
const base = process.argv[1], out = {};
(async () => {
  // without a graphics chip the glass takes seconds a page: it is drawn, and checked, on the last page only
  let browser = await chromium.launch({ args: ['--disable-3d-apis'] });
  const open = async (width, query) => {
    const p = await browser.newPage({ viewport: { width, height: 900 }, serviceWorkers: 'block' });
    p.errors = [];
    p.on('pageerror', e => p.errors.push(String(e)));
    await p.goto(base + (query || ''));
    await p.waitForFunction(() => document.querySelector('h1').textContent !== 'Reading the night…');
    return p;
  };
  const text = (p, s) => p.locator(s).innerText();
  const settle = p => p.waitForTimeout(400);
  const focused = p => p.evaluate(() => document.activeElement.tagName);

  // 0. a computer's menu shows every page whole above what runs, also on a low screen; one that is touched keeps its 40 px and scrolls
  out.menu = {};
  for (const [w, h, touch] of [[1440, 900], [1440, 789], [1366, 768], [1280, 720], [768, 1024, true], [1024, 768, true]]) {
    const c = await browser.newContext({ viewport: { width: w, height: h }, isMobile: !!touch, hasTouch: !!touch, serviceWorkers: 'block' }), m = await c.newPage();
    await m.goto(base); await m.waitForSelector('#page[aria-busy=false]', { state: 'attached' });
    out.menu[`${w}x${h}`] = await m.evaluate(() => {
      const box = e => e.getBoundingClientRect(), all = [...document.querySelectorAll('#menu a')], run = document.querySelector('#run'), rail = document.querySelector('#rail');
      run.replaceChildren(Object.assign(document.createElement('strong'), { textContent: '2 sessions running' }));
      const last = [...rail.querySelectorAll('a')].pop();
      const got = { whole: box(last).bottom <= box(run).top && box(run).bottom <= innerHeight, least: Math.min(...all.map(a => box(a).height)), n: all.length };
      rail.scrollTop = 9999;
      return { ...got, reached: box(last).bottom <= box(run).top + 1 };
    });
    await c.close();
  }

  // 1. a night that cannot be read: it is named, and the arrow back still works
  let p = await open(1440, '?night=2025-03-09');
  await p.route('**/night.json?night=2025-03-08', r => r.fulfill({ status: 503, contentType: 'application/json', body: '{"error":"The harness log cannot be read."}' }));
  await p.locator('#earlier').click(); await settle(p);
  out.failedLabel = await text(p, '#night span');
  out.failedWayBack = !(await p.locator('#later').isDisabled());
  if (out.failedWayBack) { await p.locator('#later').click(); await settle(p); }
  out.afterWayBack = await text(p, '#night span');
  await p.close();

  // 2. a page left open moves to the next night: a single chosen task does not go with it
  p = await open(1440, '?night=2025-03-09');
  await p.locator('#late .s', { hasText: 'WEB-1' }).first().click();
  await p.locator('[data-k="d:all"]').click(); await settle(p);
  out.oneTask = await text(p, '.clear');
  await p.route('**/night.json*', async r => {
    const got = await (await r.fetch()).json();
    got.night = '2025-03-10';
    got.sessions.forEach(s => s.story = 'API-9');
    await r.fulfill({ contentType: 'application/json', body: JSON.stringify(got) });
  });
  await p.evaluate(() => document.dispatchEvent(new Event('visibilitychange'))); await settle(p);
  out.rolled = await text(p, 'h1');
  await p.close();

  // 3. the keys: Alt+arrow is the browser's; "Clear" does not drop the focus
  p = await open(1440, '?night=2025-03-09');
  await p.locator('#late .s').first().click(); await settle(p);
  const title = await text(p, '#detail h2');
  await p.evaluate(() => {
    const e = new KeyboardEvent('keydown', { key: 'ArrowLeft', altKey: true, bubbles: true, cancelable: true });
    document.body.dispatchEvent(e);
    window.altTaken = e.defaultPrevented;
  });
  await settle(p);
  out.altTaken = await p.evaluate(() => window.altTaken);
  out.altStepped = (await text(p, '#detail h2')) !== title;
  await p.keyboard.press('Escape');
  await p.locator('.find').fill('web'); await settle(p);
  await p.locator('.clear').focus(); await p.keyboard.press('Enter'); await settle(p);
  out.afterClear = await focused(p);

  // 4. a finger 16 px from the middle of the "From" knob still takes it
  const knob = await p.locator('.rt').boundingBox();
  await p.mouse.move(knob.x + 20 + 16, knob.y + 20); await p.mouse.down();
  await p.mouse.move(knob.x + knob.width * .5, knob.y + 20, { steps: 6 }); await p.mouse.up(); await settle(p);
  out.draggedFrom = await p.locator('.range output').first().innerText();
  out.errors = p.errors;
  await p.close();

  // 5. on a phone, two filters clear in one tap, and the focus stays on a control
  p = await open(390, '?night=2025-03-09');
  await p.locator('.pf').click();
  for (const [menu, value] of [[0, 'Build'], [2, 'Sonnet']]) {
    await p.locator('.facet:not([hidden])').nth(menu).locator('.opt', { hasText: value }).click();
  }
  await p.locator('.fshow').click(); await settle(p);
  const all = p.locator('.chip', { hasText: 'Clear all' });
  out.hasClearAll = await all.count();
  if (out.hasClearAll) { await all.focus(); await p.keyboard.press('Enter'); await settle(p); }
  out.chips = await text(p, '.chips');
  out.afterChips = await focused(p);
  await p.close();

  // 6. what the design review asked for (slice 4), on a quiet earlier night
  const count = (p, s, o) => p.locator(s, o).count();
  const press = async (p, s, o) => { const t = p.locator(s, o); if (await t.count()) { await t.first().click(); await settle(p); return true; } return false; };
  const words = async (p, s) => (await count(p, s)) ? text(p, s + ' >> nth=0') : '';
  p = await open(1440, '?night=2025-03-09');
  out.calm = await count(p, '#you.calm');
  out.names = await words(p, '#names');
  await press(p, '#names button', { hasText: 'WEB-2' });
  out.afterName = await words(p, '.clear:visible');
  out.todayShown = await count(p, '#today:visible');
  await press(p, '#today:visible');
  out.afterToday = p.url();
  out.todayOnTonight = await count(p, '#today:visible');
  await p.close();

  // 7. a night with trouble: two failed, one question open, one settled
  const trouble = async width => {
    const p = await browser.newPage({ viewport: { width, height: 900 }, serviceWorkers: 'block' });
    p.errors = [];
    p.on('pageerror', e => p.errors.push(String(e)));
    await p.route('**/night.json*', async r => {
      const got = await (await r.fetch()).json();
      const [a, b, c] = got.sessions;
      Object.assign(a, { result: 'you', asks: 'settled', finished: false });
      Object.assign(b, { result: 'failed', finished: false });
      Object.assign(c, { result: 'failed', finished: false });
      got.needs_you = [{ story: 'WEB-2', id: c.id, asked_at: '2025-03-09T15:00:00Z', since: 4, items: ['Choose one.'] }];
      await r.fulfill({ contentType: 'application/json', body: JSON.stringify(got) });
    });
    await p.goto(base + '?night=2025-03-09');
    await p.waitForSelector('#you');
    return p;
  };
  p = await trouble(1440);
  out.loud = await count(p, '#you:not(.calm)');
  out.asked = await words(p, '#you');
  out.sideBadge = await words(p, '#side [data-page=tonight] b:visible');
  await press(p, '.all');
  out.settledBadges = await count(p, '#late .bd', { hasText: 'settled' });
  await press(p, '#you button');
  await press(p, '#asks button', { hasText: 'Open the session' });
  out.openedFromQuestion = await words(p, '#detail:visible h2');
  await press(p, '.dx');
  await press(p, '#bad button', { hasText: 'more' });
  out.moreFilter = await words(p, '.fbtn.on');
  out.troubleErrors = p.errors;

  // 8. between a phone and a computer, "Failed" still comes before the cost
  await p.close();
  await browser.close();
  browser = await chromium.launch();
  p = await trouble(1024);
  const y = async s => (await p.locator(s).first().boundingBox()).y;
  out.failedBeforeCost = (await y('#bad')) < (await y('.tile'));
  out.glass = await p.waitForFunction(() => document.querySelector('#glass').width === innerWidth, null, { timeout: 20000 }).then(() => true, () => false);
  out.glassErrors = p.errors;
  await browser.close();
  process.stdout.write(JSON.stringify(out));
})().catch(e => { console.error(e); process.exit(1); });
"""


def playwright_here() -> bool:
    return bool(shutil.which("node")) and (MODULES / "playwright").is_dir()


def invented_log(folder: Path) -> Path:
    path = folder / "harness.db"
    db = sqlite3.connect(path)
    db.executescript(agentlog.TABLES)

    def add(table, **row):
        db.execute(f"INSERT INTO {table}({','.join(row)}) VALUES({','.join('?' * len(row))})", list(row.values()))

    # two nights, three sessions each: 18:10, 19:10 and 20:10 IST
    for day in (8, 9):
        for n, task in enumerate(("WEB-1", "WEB-1", "WEB-2")):
            run = f"{day}-{n}"
            start = f"2025-03-0{day}T{12 + n}:40:00Z"
            end = f"2025-03-0{day}T{13 + n}:10:00Z"
            add("phases", run_id=run, session_id="s" + run, started=start, ended=end, status="DONE",
                model="sonnet", kind="story")
            add("sessions", session_id="s" + run, kind="phase", run_id=run, cost_usd=2.0, context_peak=90000,
                tool_calls=10)
            add("summaries", id=run, ts=end, title=f"{task} · implement · light · done", story=task, run_id=run,
                body="**What I did**\n- Did the thing.\n\n**Needs you**\n- Nothing.\n")
    # tonight, whenever this runs: two questions wait
    began = night.window(night.night_of(datetime.now(timezone.utc)))[0]
    for n, task in enumerate(("API-1", "API-2")):
        run, at = f"now-{n}", night.stamp(began + timedelta(minutes=n))
        add("phases", run_id=run, started=at, ended=at, status="DONE", model="sonnet", kind="story")
        add("summaries", id=run, ts=at, title=f"{task} · implement · light · done", story=task, run_id=run,
            body="**Needs you**\n- Choose one.\n")
    add("meta", key="last_collect", value=night.stamp(datetime.now(timezone.utc)))
    db.commit()
    db.close()
    return path


@unittest.skipUnless(playwright_here(), "node with Playwright is not installed")
class Browser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        path = invented_log(Path(cls.tmp.name))
        httpd = server.make_server(0, db=path, font=Path(cls.tmp.name) / "no-font")
        thread = threading.Thread(target=httpd.serve_forever, daemon=True)
        thread.start()
        try:
            run = subprocess.run(["node", "-e", SCRIPT, f"http://127.0.0.1:{httpd.server_address[1]}/"],
                                 capture_output=True, text=True, timeout=120,
                                 env={**os.environ, "NODE_PATH": str(MODULES)})
        finally:
            httpd.shutdown()
            httpd.server_close()
        if run.returncode:
            raise AssertionError(run.stderr[-2000:])
        cls.got = json.loads(run.stdout)

    def test_a_night_that_cannot_be_read_is_named_and_can_be_left(self):
        self.assertEqual(self.got["failedLabel"], "Night of 8 March")
        self.assertTrue(self.got["failedWayBack"])
        self.assertEqual(self.got["afterWayBack"], "Night of 9 March")

    def test_a_single_chosen_task_does_not_follow_the_page_to_the_next_night(self):
        self.assertEqual(self.got["oneTask"], "Clear WEB-1")
        self.assertNotIn("Nothing matches", self.got["rolled"])

    def test_alt_and_an_arrow_is_left_to_the_browser(self):
        self.assertFalse(self.got["altTaken"])
        self.assertFalse(self.got["altStepped"])

    def test_clear_leaves_the_focus_on_a_control(self):
        self.assertNotEqual(self.got["afterClear"], "BODY")

    def test_an_hour_knob_is_forty_pixels_to_grab(self):
        self.assertNotEqual(self.got["draggedFrom"], "18:00")

    def test_a_phone_clears_every_filter_in_one_tap(self):
        self.assertEqual(self.got["hasClearAll"], 1)
        self.assertIn("Whole night, all work", self.got["chips"])
        self.assertNotEqual(self.got["afterChips"], "BODY")

    def test_a_computers_menu_shows_every_page_whole(self):
        for size, got in self.got["menu"].items():
            with self.subTest(size):
                touched = size == "1024x768"
                self.assertEqual((got["n"], got["reached"]), (len(server.PAGES) + 1, True))
                self.assertGreaterEqual(got["least"], 40 if touched or size == "768x1024" else 28)
                self.assertTrue(got["whole"] or touched, got)

    def test_the_page_raised_no_error(self):
        self.assertEqual(self.got["errors"], [])
        self.assertEqual(self.got["troubleErrors"], [])

    def test_the_needs_you_panel_is_quiet_when_nothing_needs_you(self):
        self.assertEqual(self.got["calm"], 1)
        self.assertEqual(self.got["loud"], 1)

    def test_the_tasks_are_named_and_a_name_shows_its_sessions(self):
        self.assertIn("Finished: WEB-1, WEB-2", " ".join(self.got["names"].split()).replace(" ,", ","))
        self.assertEqual(self.got["afterName"], "Clear WEB-2")

    def test_one_tap_goes_back_to_tonight_from_an_earlier_night(self):
        self.assertEqual(self.got["todayShown"], 1)
        self.assertNotIn("night=", self.got["afterToday"])
        self.assertEqual(self.got["todayOnTonight"], 0)

    def test_the_badge_beside_tonight_counts_tonight_even_when_opened_on_another_night(self):
        self.assertEqual(self.got["sideBadge"], "2")          # that night has one question of its own

    def test_a_settled_question_says_so(self):
        self.assertEqual(self.got["settledBadges"], 1)

    def test_a_question_says_when_it_was_asked_and_opens_its_session(self):
        self.assertIn("4 sessions have run since", self.got["asked"])
        self.assertIn("WEB-2", self.got["openedFromQuestion"])

    def test_the_other_failures_are_one_tap_away(self):
        self.assertEqual(self.got["moreFilter"], "Failed")

    def test_the_glass_is_drawn_behind_the_window(self):
        self.assertTrue(self.got["glass"])
        self.assertEqual(self.got["glassErrors"], [])

    def test_between_phone_and_computer_failed_comes_before_cost(self):
        self.assertTrue(self.got["failedBeforeCost"])


if __name__ == "__main__":
    unittest.main()
