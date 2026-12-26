"""The customer's screens by touch only (MOB-4): from signing in to the receipt with a finger, never a mouse.

Every tap is a real touch, after a real swipe where the target is not on the screen yet. Checked on the way: the target is large
enough and on top, a new screen starts at its top, two quick taps go one screen, a folded part opens where the eye can see it, and
a field and its button stay above the keyboard. The keyboard itself is only played: the window gets as much lower as Android's
Chrome makes it. An iPhone lays its keyboard over the page instead; that is not tested here.
Skipped where Playwright is not installed.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "ui"), str(ROOT / "tests")]

import server  # noqa: E402
from test_ui_browser import MODULES, playwright_here  # noqa: E402

ALLOW, PICK = "you allow it", "you pick crumb-orders"
GITHUB = ["Continue with GitHub", ALLOW]
EMAIL = ["Continue with an email link", "=anna@crumb.example", "Send me the link", "you open the link"]
# to the receipt; "=" types, "#" is a tap inside the screen, not on its foot
ON = ["Choose a repository", PICK, "Connect Railway", PICK, "Read my app", "6 min later", "Start with this one", "See what it takes", "Start", "2 h 11 min later"]
LIVE = ["Put it live", ALLOW, "30 min later"]
BACK = ["Send it back", "=Please keep the old words in the email", "#You get a message", "Send it back", "later"]
WALKS = {"github": [*GITHUB, *ON, *LIVE, "Choose what is next"], "email, sent back": [*EMAIL, *ON, *BACK, *LIVE]}
SIZES = [[390, 844], [360, 800], [800, 360]]
FOLDED = ["github-in", "mailed", "connect", "github-code", "railway", "account", "approve", "sendback", "github-live", "watching", "undoing", "github-undo", "home", "links"]
FIELDS = {"email": "#words", "home": "#words", "goal": "#words", "sendback": "#words", "invite": "#words", "own": "#words"}

SCRIPT = r"""
const { chromium } = require('playwright');
const fs = require('fs');
const { base, walks, sizes, folded, fields } = JSON.parse(fs.readFileSync(0, 'utf8'));
const out = { walks: {}, folded: {}, twice: {}, typing: {}, quick: {}, mouse: {} }, errors = [], pause = ms => new Promise(done => setTimeout(done, ms));
(async () => {
  const browser = await chromium.launch({ args: ['--disable-3d-apis'] });
  const opener = mine => async (path, [width, height], touch = true) => {
    const c = await browser.newContext({ viewport: { width, height }, serviceWorkers: 'block', ...(touch ? { isMobile: true, hasTouch: true, deviceScaleFactor: 1 } : {}) });
    mine.push(c);
    const p = await c.newPage();
    p.setDefaultTimeout(10000);
    p.setDefaultNavigationTimeout(30000);
    p.on('pageerror', e => errors.push(String(e)));
    await p.addInitScript(() => { window.kinds = []; addEventListener('pointerdown', e => kinds.push(e.pointerType), true); });
    await p.goto(base + path);
    await p.waitForSelector('#page[aria-busy=false]');
    p.cdp = await c.newCDPSession(p);
    return p;
  };
  const step = p => p.evaluate(() => document.querySelector('#screen .in').dataset.step);
  const still = p => p.evaluate(async () => { for (let y = -1, same = 0; same < 4;) { await new Promise(requestAnimationFrame); same = y === scrollY ? same + 1 : 0; y = scrollY; } });
  /* one finger, put down and drawn up the screen; a touch that stops a swipe is no tap, so it waits until all is still */
  const swipe = async (p, from, by) => {
    const touch = (type, y) => p.cdp.send('Input.dispatchTouchEvent', { type, touchPoints: y === undefined ? [] : [{ x: 60, y }] });
    await touch('touchStart', from);
    for (let i = 1; i <= 6; i++) { await touch('touchMove', Math.max(1, from - by * i / 6)); await pause(16); }
    await pause(60);          // held for a moment, so that it does not run on
    await touch('touchEnd');
    await still(p);
    await pause(60);
  };
  /* where a finger would touch it: swiped up to the foot's edge first where it is further down; what is wrong with the place */
  const reach = async (p, what) => {
    const at = () => what.evaluate(e => { const r = e.getBoundingClientRect(), f = document.querySelector('#screen .foot').getBoundingClientRect(); return { x: r.left, y: r.top, w: r.width, h: r.height, under: e.closest('.foot') ? 0 : r.bottom - Math.min(f.top, innerHeight), mid: innerHeight / 2, foot: Math.min(f.top, innerHeight) }; });
    let r = await at();
    for (let i = 0; i < 12 && r.under > 0; i++) {
      await swipe(p, r.mid + 120 < r.foot ? r.mid + 100 : r.foot - 12, Math.min(r.under + 30, r.mid));
      r = await at();
    }
    const x = r.x + r.w / 2, y = r.y + r.h / 2;
    const wrong = await what.evaluate((e, [x, y]) => { const hit = document.elementFromPoint(x, y); return !hit ? 'off the screen' : e.contains(hit) ? null : 'under ' + (hit.id || hit.className); }, [x, y]);
    return { x, y, wrong: wrong || (Math.min(r.w, r.h) < 40 ? `small: ${r.w}x${r.h}` : null) };
  };
  const find = (p, words) => words[0] === '#' ? p.locator('#screen .in label,#screen .in button', { hasText: words.slice(1) }).first() : p.locator('#screen .foot button', { hasText: words }).first();
  const jobs = [];

  // 1. from the first tap to the receipt
  for (const [name, way] of Object.entries(walks)) for (const size of sizes) jobs.push(async open => {
    const p = await open('customer?step=signin', size), got = { steps: [], wrong: [] };
    for (const words of way) {
      if (words[0] === '=') {
        const { x, y, wrong } = await reach(p, p.locator('#words'));
        if (wrong) got.wrong.push([words, wrong]);
        await p.touchscreen.tap(x, y);
        await p.keyboard.insertText(words.slice(1));
        continue;
      }
      await pause(560);                          // a person looks first
      const was = await step(p), { x, y, wrong } = await reach(p, find(p, words));
      if (wrong) got.wrong.push([words, wrong]);
      await p.touchscreen.tap(x, y);
      if (words[0] === '#') continue;
      await p.waitForFunction(s => document.querySelector('#screen .in').dataset.step !== s, was, { timeout: 5000 }).catch(() => got.wrong.push([words, 'nothing happened']));
      got.steps.push(await step(p));
      const top = await p.evaluate(() => { const r = document.querySelector('#screen h2').getBoundingClientRect(); return scrollY === 0 && r.top >= 0 && r.top < innerHeight / 2; });
      if (!top) got.wrong.push([words, 'does not start at its top']);
    }
    got.kinds = await p.evaluate(() => [...new Set(kinds)]);
    out.walks[name + ' ' + size[0]] = got;
  });

  // 2. every folded part, brought just above the foot and opened there: its first words are seen, and its own name still is
  for (const s of folded) for (const size of [sizes[0], sizes[2]]) jobs.push(async open => {
    const p = await open('customer?step=' + s, size), n = await p.locator('#screen summary').count(), wrong = [];
    for (let i = 0; i < n; i++) {
      const what = p.locator('#screen summary').nth(i), { x, y, wrong: hidden } = await reach(p, what);
      if (hidden) wrong.push([await what.innerText(), hidden]);
      await p.touchscreen.tap(x, y);
      await still(p);
      const bad = await what.evaluate(e => {
        const d = e.parentElement, foot = Math.min(innerHeight, document.querySelector('#screen .foot').getBoundingClientRect().top), a = e.getBoundingClientRect(), b = d.getBoundingClientRect();
        return !d.open ? 'did not open' : a.top < 0 ? 'its name is gone' : b.bottom > foot + 1 && a.top > 24 ? `${Math.round(b.bottom - foot)} px of it behind the foot, with room above` : null;
      });
      if (bad) wrong.push([await what.innerText(), bad]);
      await what.evaluate(e => { e.parentElement.open = false; });
    }
    out.folded[s + ' ' + size[0]] = { n, wrong };
  });

  // 3. two quick taps in one place go one screen, on every button of the way; a slow second one counts
  jobs.push(async open => {
    const p = await open('customer?step=signin', sizes[0]);
    out.twice.touch = [];
    for (const words of walks.github) {
      await pause(560);
      const { x, y } = await reach(p, find(p, words));
      await p.touchscreen.tap(x, y);
      await pause(120);
      await p.touchscreen.tap(x, y);
      await pause(60);
      out.twice.touch.push(await step(p));
    }
  });
  jobs.push(async open => {
    // a slow phone: the second finger is down before the next screen is drawn
    const p = await open('customer?step=connect', sizes[0]), { x, y } = await reach(p, find(p, 'Choose a repository'));
    await pause(560);
    await p.evaluate(() => document.querySelector('#screen .foot button').addEventListener('click', () => { for (const end = performance.now() + 400; performance.now() < end;); }, { capture: true }));
    const first = p.touchscreen.tap(x, y);
    await pause(100);
    await Promise.all([first, p.touchscreen.tap(x, y)]);
    await pause(300);
    out.twice.slow = await step(p);
    // after a tap outside the screen a key still counts at once
    await p.locator('#walk button').last().tap();
    await p.evaluate(() => document.querySelector('#screen .foot button').click());
    out.twice.key = await step(p);
  });
  jobs.push(async open => {
    // a tap that stays on its screen and changes the button under the finger: "Leave it at 60M" becomes "Back to settings"
    const p = await open('customer?step=usage', sizes[0]);
    await p.locator('#screen .seg button', { hasText: '90M' }).tap();
    await pause(560);
    const { x, y } = await reach(p, find(p, 'Leave it at'));
    await p.touchscreen.tap(x, y);
    await pause(120);
    out.quick.under = await p.evaluate(([x, y]) => document.elementFromPoint(x, y).textContent, [x, y]);
    await p.touchscreen.tap(x, y);
    await pause(60);
    out.quick.at = await step(p);
  });
  jobs.push(async open => {
    // with a mouse: a double click goes one screen, two clicks one after the other go two
    const p = await open('customer?step=connect', [1440, 900], false), b = await find(p, 'Choose a repository').boundingBox(), here = [b.x + b.width / 2, b.y + b.height / 2];
    await p.mouse.dblclick(...here);
    out.mouse.double = await step(p);
    out.mouse.under = await p.evaluate(([x, y]) => document.elementFromPoint(x, y).textContent, here);
    await p.mouse.click(...here);
    out.mouse.single = await step(p);
  });

  // 4. typing: the window gets lower as on Android, and the field and its button are both still there
  for (const [s, field] of Object.entries(fields)) for (const [[w, h], keys] of [[sizes[0], 380], [sizes[1], 380], [sizes[2], 210]]) jobs.push(async open => {
    const p = await open('customer?step=' + s, [w, h]), what = p.locator(field), { x, y, wrong } = await reach(p, what);
    await pause(560);
    await p.touchscreen.tap(x, y);
    await p.setViewportSize({ width: w, height: h - keys });
    await pause(150);
    await still(p);
    out.typing[s + ' ' + w] = await what.evaluate((e, wrong) => {
      const r = e.getBoundingClientRect(), b = document.querySelector('#screen .foot button').getBoundingClientRect(), f = document.querySelector('#screen .foot'), stays = getComputedStyle(f).position === 'sticky';
      return { wrong, on: document.activeElement === e, top: r.top, over: r.bottom - (stays ? f.getBoundingClientRect().top : innerHeight), button: stays ? b.bottom <= innerHeight && b.height >= 40 : null, key: e.enterKeyHint, tall: innerHeight };
    }, wrong);
  });
  jobs.push(async open => { const p = await open('customer', sizes[0]); out.meta = await p.locator('meta[name=viewport]').getAttribute('content'); });

  /* one that stops does not hide the others, and closes its page like the rest: pages left open took 587 of the box's 1,000 tasks */
  const run = async job => {
    const mine = [];
    try { await job(opener(mine)); } catch (e) { errors.push(String(e.stack).slice(0, 600)); } finally { for (const c of mine) await c.close().catch(e => errors.push(String(e))); }
  };
  const lane = async () => { while (jobs.length) await run(jobs.shift()); };
  await Promise.all([lane(), lane(), lane(), lane()]);          // pages of one browser: the box allows no second
  await browser.close();
  process.stdout.write(JSON.stringify({ ...out, errors }));
})().catch(e => { console.error(e); process.exit(1); });
"""


# a stand-in for Playwright whose every page fails as it loads; it counts how many stay open
NO_PAGE = """
let open = 0, most = 0;
const page = () => ({ setDefaultTimeout() {}, setDefaultNavigationTimeout() {}, on() {}, addInitScript: async () => {}, goto: async () => { throw new Error('planted'); } });
const context = async () => { most = Math.max(most, ++open); return { newPage: async () => page(), close: async () => { open--; } }; };
exports.chromium = { launch: async () => ({ newContext: context, close: async () => console.error(JSON.stringify({ most, left: open })) }) };
"""


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class NothingStaysOpen(unittest.TestCase):
    def test_a_case_that_fails_still_closes_its_page(self):
        """26 Dec 2026: failed cases left their pages open, 587 tasks of the box's 1,000, and the task guard ended the run. No browser is needed here."""
        with tempfile.TemporaryDirectory() as tmp:
            (Path(tmp) / "playwright.js").write_text(NO_PAGE)
            given = {"base": "http://127.0.0.1:9/", "walks": WALKS, "sizes": SIZES, "folded": FOLDED, "fields": FIELDS}
            r = subprocess.run(["node", "-e", SCRIPT], input=json.dumps(given), capture_output=True, text=True, timeout=60, env={**os.environ, "NODE_PATH": tmp})
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertGreater(len(json.loads(r.stdout)["errors"]), 40)          # every case failed, and each is told
        self.assertEqual(json.loads(r.stderr), {"most": 4, "left": 0})


@unittest.skipUnless(playwright_here(), "Playwright is not installed")
class ByTouch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            httpd = server.make_server(0, db=Path(tmp) / "none.db", font=server.FONT, plan_file=Path(tmp) / "none.json")
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            try:
                given = {"base": f"http://127.0.0.1:{httpd.server_address[1]}/", "walks": WALKS, "sizes": SIZES, "folded": FOLDED, "fields": FIELDS}
                r = subprocess.run(["node", "-e", SCRIPT], input=json.dumps(given), capture_output=True, text=True, timeout=300, env={**os.environ, "NODE_PATH": str(MODULES)})
            finally:
                httpd.shutdown()
                httpd.server_close()
        if r.returncode:
            raise AssertionError(r.stderr)
        cls.got = json.loads(r.stdout)

    def test_the_whole_way_works_with_a_finger_alone(self):
        ways = {"github": "github-in connect github-code connect railway connect reading scan goal budget working approve github-live watching receipt home",
                "email, sent back": "email mailed connect github-code connect railway connect reading scan goal budget working approve sendback working approve github-live watching receipt"}
        self.assertEqual(len(self.got["walks"]), len(WALKS) * len(SIZES))
        for name, got in self.got["walks"].items():
            with self.subTest(name):
                self.assertEqual(got["wrong"], [])
                self.assertEqual(got["steps"], ways[name.rsplit(" ", 1)[0]].split())
                self.assertEqual(got["kinds"], ["touch"])

    def test_a_folded_part_opens_where_the_eye_can_see_it(self):
        for name, got in self.got["folded"].items():
            with self.subTest(name):
                self.assertGreater(got["n"], 0)
                self.assertEqual(got["wrong"], [])

    def test_two_quick_taps_go_one_screen(self):
        self.assertEqual(self.got["twice"]["touch"], self.got["walks"]["github 390"]["steps"])
        self.assertEqual(self.got["twice"]["slow"], "github-code")

    def test_a_press_without_a_finger_always_counts(self):
        self.assertEqual(self.got["twice"]["key"], "scan")

    def test_two_quick_taps_that_stay_on_a_screen_are_one_too(self):
        self.assertEqual(self.got["quick"], {"under": "Back to settings", "at": "usage"})

    def test_a_double_click_goes_one_screen_too_and_a_click_after_it_counts(self):
        self.assertEqual(self.got["mouse"], {"double": "github-code", "under": "Example: you pick crumb-orders", "single": "connect"})

    def test_the_field_and_its_button_stay_above_the_keyboard(self):
        self.assertIn("interactive-widget=resizes-content", self.got["meta"])
        self.assertEqual(len(self.got["typing"]), 3 * len(FIELDS))
        for name, got in self.got["typing"].items():
            with self.subTest(name):
                self.assertIsNone(got["wrong"])
                self.assertTrue(got["on"])
                self.assertGreaterEqual(got["top"], 0)
                self.assertLessEqual(got["over"], 0)
                if got["tall"] > 260:            # lower than that the button gives its room to the field, and comes with a swipe
                    self.assertTrue(got["button"])
                else:
                    self.assertIsNone(got["button"])

    def test_the_keyboards_own_key_says_what_it_does(self):
        for step, key in {"email": "send", "invite": "send"}.items():
            self.assertEqual(self.got["typing"][f"{step} 390"]["key"], key)

    def test_no_page_error(self):
        self.assertEqual(self.got["errors"], [])
