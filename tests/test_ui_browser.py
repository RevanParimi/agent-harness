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
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "ui"))

import agentlog  # noqa: E402
import server  # noqa: E402

# Playwright is not this repository's: it is borrowed from a project beside it that has it
MODULES = Path(os.environ.get("UI_NODE_MODULES", ROOT.parent / "StockAgent" / "node_modules"))

SCRIPT = r"""
const { chromium } = require('playwright');
const base = process.argv[1], out = {};
(async () => {
  const browser = await chromium.launch();
  const open = async (width, query) => {
    const p = await browser.newPage({ viewport: { width, height: 900 } });
    p.errors = [];
    p.on('pageerror', e => p.errors.push(String(e)));
    await p.goto(base + (query || ''));
    await p.waitForFunction(() => document.querySelector('h1').textContent !== 'Reading the night…');
    return p;
  };
  const text = (p, s) => p.locator(s).innerText();
  const settle = p => p.waitForTimeout(400);
  const focused = p => p.evaluate(() => document.activeElement.tagName);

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
  await p.locator('.dall').click(); await settle(p);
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
    await p.locator('#bar .fbtn').nth(menu).click();
    await p.locator('.pop:visible .opt', { hasText: value }).click();
    await p.keyboard.press('Escape');
  }
  await p.locator('.pf').click(); await settle(p);
  const all = p.locator('.chip', { hasText: 'Clear all' });
  out.hasClearAll = await all.count();
  if (out.hasClearAll) { await all.focus(); await p.keyboard.press('Enter'); await settle(p); }
  out.chips = await text(p, '.chips');
  out.afterChips = await focused(p);
  await browser.close();
  process.stdout.write(JSON.stringify(out));
})().catch(e => { console.error(e); process.exit(1); });
"""


def playwright_here() -> bool:
    return bool(shutil.which("node")) and (MODULES / "playwright").is_dir()


@unittest.skipUnless(playwright_here(), "node with Playwright is not installed")
class Browser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.tmp.cleanup)
        path = Path(cls.tmp.name) / "harness.db"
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
        db.commit()
        db.close()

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

    def test_the_page_raised_no_error(self):
        self.assertEqual(self.got["errors"], [])


if __name__ == "__main__":
    unittest.main()
