"""The customer's journey driven in a browser (CUS-1): the straight way, the ways off it, Back, a new load, a phone, and that nothing is asked for.
The real server, headless Chromium. Skipped where Playwright is not installed.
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
sys.path[:0] = [str(ROOT / "ui"), str(ROOT / "tests")]

import server  # noqa: E402
from test_ui_browser import MODULES, playwright_here  # noqa: E402

STEPS = ["signin", "connect", "reading", "scan", "goal", "budget", "working", "approve", "watching", "receipt"]

SCRIPT = r"""
const { chromium } = require('playwright');
const fs = require('fs');
const { base, check, sizes, steps } = JSON.parse(fs.readFileSync(0, 'utf8'));
const out = { asked: [] }, errors = [];
(async () => {
  const browser = await chromium.launch({ args: ['--disable-3d-apis'] });
  const open = async (path, width = 1440, height = 900, more = {}) => {
    const c = await browser.newContext({ viewport: { width, height }, serviceWorkers: 'block', ...more });
    const p = await c.newPage();
    p.on('pageerror', e => errors.push(String(e)));
    p.on('console', m => m.type() === 'error' && !m.location().url.endsWith('outfit.woff2') && errors.push(m.text()));
    p.on('request', r => out.asked.push(r.method() + ' ' + r.url().replace(base, '').replace(/\?.*/, '')));
    await p.goto(base + path);
    await p.waitForSelector('#page[aria-busy=false]');
    return p;
  };
  const text = (p, s) => p.locator(s).first().innerText();
  const tap = (p, words) => p.locator('#screen .foot button', { hasText: words }).click();
  const at = p => p.evaluate(() => [new URLSearchParams(location.search).get('step'), document.querySelector('#screen .in').dataset.step, document.querySelector('.open[aria-current]').dataset.step]);

  // 1. a computer: the path and the first screen beside each other; the straight way by the screen's own buttons
  let p = await open('customer');
  out.head = [await text(p, 'h1'), await text(p, '#sub')];
  out.first = await p.evaluate(() => [document.querySelector('#screen .in').dataset.step, document.querySelectorAll('#path li').length]);
  out.way = [];
  for (const words of ['Continue with GitHub', 'Read my app', '6 min later', 'Start with this one', 'See what it takes', 'Start', '2 h 11 min later', 'Put it live', '30 min later']) {
    await tap(p, words);
    out.way.push(await at(p));
  }
  out.receipt = await text(p, '#screen .in');
  out.focus = await p.evaluate(() => document.activeElement.tagName);
  out.whole = await p.evaluate(() => { const r = document.querySelector('#stage').getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight + 1; });
  await p.goBack(); out.back = await at(p);
  await p.goBack(); out.back2 = await at(p);

  // 2. a choice is still there after Back and after a new load
  await p.goto(base + 'customer?step=scan');
  await p.locator('.find').nth(1).click();
  await tap(p, 'Start with this one');
  await p.locator('#words').fill('Keep my orders safe <b>please</b>');
  await tap(p, 'See what it takes');
  await p.locator('.seg button', { hasText: '10M' }).click();
  out.low = await text(p, '.told');
  out.focusKept = await p.evaluate(() => document.activeElement.textContent);
  await p.reload();
  out.kept = [await p.locator('.seg [aria-pressed=true]').innerText(), await text(p, '.big')];
  out.own = await text(p, '#note');
  // 3. the limit is reached: it stops, asks, and goes on
  await tap(p, 'Start'); await tap(p, 'later');
  out.limit = [await at(p), await text(p, '.asks'), await text(p, '.meter')];
  await tap(p, 'Allow up to 20M');
  out.goesOn = [await text(p, '.meter'), await text(p, '.later')];
  await tap(p, 'later');
  out.words = [await text(p, '.asks h2'), await p.locator('.asks b').count()];
  // 4. sent back in the customer's words, and undone
  await tap(p, 'Send it back');
  out.empty = await p.locator('.foot .main').isDisabled();
  await p.locator('#words').fill('Keep the copies for 60 days');
  await tap(p, 'Send it back');
  out.sent = [await at(p), await text(p, 'blockquote')];
  await tap(p, 'later');
  out.again = [await text(p, '.asks'), await text(p, '.marks'), await text(p, '#note')];
  await tap(p, 'Put it live'); await tap(p, 'Undo now');
  out.undone = await text(p, '#screen .in');
  await tap(p, 'Back to what it found');
  out.foundAgain = await p.locator('.find').count();
  // 5. a mended part stays mended on the map, and what is left is offered
  await p.goto(base + 'customer?step=receipt');
  await tap(p, 'Choose what is next');
  out.next = [await text(p, '#screen h2'), await p.locator('.find').count(), await p.locator('.dot.mended').count()];
  // 6. without the cloud account
  await p.goto(base + 'customer?step=connect');
  await p.locator('.cloud input').uncheck();
  out.boxFocus = await p.evaluate(() => document.activeElement.type);
  await tap(p, 'Read my app'); await tap(p, 'later');
  out.noCloud = [await p.locator('.find').count(), await text(p, '.hint')];
  await p.locator('.hint button').click(); await tap(p, 'later');
  out.withCloud = await p.locator('.find').count();
  // 7. a step of the path opens its screen; an address that is no step shows the path
  await p.locator('.open[data-step=approve]').click();
  out.jump = await at(p);
  await p.goto(base + 'customer?step=nothing');
  out.nothing = await p.evaluate(() => document.querySelector('#screen .in').dataset.step);
  // a tap on the path never shows a state that cannot be: the receipt of a change that went live, a limit that was enough
  await p.goto(base + 'customer');
  out.decides = await p.locator('#path .decides').allInnerTexts();
  await p.locator('.open[data-step=receipt]').click();
  out.jumpEnd = await text(p, '#screen h2');
  await p.goto(base + 'customer?step=budget');
  await p.locator('.seg button', { hasText: '10M' }).click();
  await p.locator('.open[data-step=watching]').click();
  await p.locator('#walk button[aria-label^=Next]').click();
  out.jumpLow = [await text(p, '#screen h2'), await text(p, '.facts')];
  // every screen keeps its button in sight on a low computer window
  await p.setViewportSize({ width: 1280, height: 720 });
  out.foot = [];
  for (const step of [...steps, 'limit']) {
    await p.goto(base + 'customer?step=' + step);
    out.foot.push(await p.evaluate(() => { const r = document.querySelector('#screen .foot').getBoundingClientRect(); return r.bottom <= innerHeight && document.querySelector('#screen .in').clientHeight > 260; }));
  }
  await p.close();

  // 8. a phone: the path is the page, a screen opens whole, and Back leads to the path where it was left
  const phone = { isMobile: true, hasTouch: true, deviceScaleFactor: 2 };
  p = await open('customer', 390, 844, phone);
  const seen = () => p.evaluate(() => [document.querySelector('#map').checkVisibility(), document.querySelector('#stage').checkVisibility()]);
  out.phone = [await seen()];
  await p.locator('.open[data-step=approve]').tap();
  const y = await p.evaluate(() => history.length);
  out.phone.push(await seen());
  out.thumb = await p.evaluate(() => { const r = document.querySelector('#screen .main').getBoundingClientRect(); return r.top > innerHeight / 2 && r.bottom < innerHeight; });
  await p.goBack();
  out.phone.push(await seen());
  out.place = await p.evaluate(() => scrollY);
  await p.locator('.open[data-step=approve]').tap();
  await p.locator('#walk .all').tap();
  out.phone.push(await seen());
  await p.context().close();

  // a long address in the customer's words stays inside every screen that repeats them
  p = await open('customer?step=goal', 360, 800, phone);
  const link = 'https://example.org/a/very/long/address/that/has/no/space/in/it/anywhere/at/all/index.html?with=more';
  const wide = async () => out.wide.push(await p.evaluate(() => [document.querySelector('#screen .in').dataset.step, document.documentElement.scrollWidth, Math.max(...[...document.querySelectorAll('#screen .in *')].map(e => Math.round(e.getBoundingClientRect().right)))]));
  out.wide = [];
  await p.locator('#words').fill(link);
  await tap(p, 'See what it takes'); await tap(p, 'Start'); await tap(p, 'later');
  for (const words of [link, 'And ' + link]) {
    await tap(p, 'Send it back'); await p.locator('#words').fill(words); await tap(p, 'Send it back'); await wide();
    await tap(p, 'later'); await wide();
  }
  out.both = await p.locator('.marks li', { hasText: 'after your words' }).count();
  const sides = () => p.evaluate(() => { const r = document.querySelector('#screen .asks').getBoundingClientRect(); return [Math.round(r.left), Math.round(innerWidth - r.right)]; });
  out.sides = await sides();
  await tap(p, 'Put it live'); await tap(p, 'later'); await wide();
  out.after = [await p.locator('.else').count()];
  await tap(p, 'Undo this change');
  out.after.push(await p.locator('.else').count());
  await p.context().close();

  // 9. the phone check, on the path and on every screen, at every size
  const run = '(' + fs.readFileSync(check, 'utf8') + ')()';
  out.checks = [];
  // several sizes beside each other in the one browser; each finding names its size
  const left = [...sizes], lane = async () => {
    while (left.length) {
      const [width, height, deviceScaleFactor] = left.shift(), p = await open('customer', width, height, { ...phone, deviceScaleFactor });
      for (const step of ['', ...steps, 'limit']) {
        if (step) { await p.goto(base + 'customer?step=' + step); await p.waitForSelector('#page[aria-busy=false]'); }
        out.checks.push([width, height, step, (await p.evaluate(run)).faults]);
      }
      await p.context().close();
    }
  };
  await Promise.all([lane(), lane(), lane()]);
  out.errors = errors;
  await browser.close();
  process.stdout.write(JSON.stringify(out));
})().catch(e => { console.error(e); process.exit(1); });
"""


@unittest.skipUnless(playwright_here(), "node with Playwright is not installed")
class Browser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from test_ui_phone import CHECK, sizes
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        httpd = server.make_server(0, db=Path(tmp.name) / "none.db", font=server.FONT)            # no log at all: the page needs none
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        given = {"base": f"http://127.0.0.1:{httpd.server_address[1]}/", "check": str(CHECK), "sizes": sizes(), "steps": STEPS}
        try:
            run = subprocess.run(["node", "-e", SCRIPT], input=json.dumps(given), capture_output=True, text=True, timeout=240,
                                 env={**os.environ, "NODE_PATH": str(MODULES)})
        finally:
            httpd.shutdown()
            httpd.server_close()
        if run.returncode:
            raise AssertionError(run.stderr[-2000:])
        cls.got = json.loads(run.stdout)

    def test_it_opens_with_the_whole_path_and_the_first_screen(self):
        g = self.got
        self.assertEqual(g["head"][0], "Seven screens and six decisions, from sign-in to a first change that is proven")
        for words in ("needed for 12 min", "2 h 47 min alone", "made up, not measured"):
            self.assertIn(words, g["head"][1])
        self.assertEqual(g["first"], ["signin", 10])

    def test_the_screens_own_buttons_lead_the_whole_way(self):
        self.assertEqual(self.got["way"], [[s, s, s] for s in STEPS[1:]])
        for words in ("9 orders since, 9 emails arrived", "Live since 21:28", "13.2M of 20M", "Read only"):
            self.assertIn(words, self.got["receipt"])
        self.assertEqual((self.got["focus"], self.got["whole"]), ("H2", True))

    def test_back_goes_one_step_back_and_a_choice_stays(self):
        g = self.got
        self.assertEqual((g["back"][0], g["back2"][0]), ("watching", "approve"))
        self.assertIn("probably stop at 10M", g["low"])
        self.assertEqual(g["focusKept"], "10M")
        self.assertEqual(g["kept"], ["10M", "9 to 14M tokens"])
        self.assertIn("Your own words are carried along", g["own"])

    def test_the_limit_stops_the_work_and_asks(self):
        at, asks, used = self.got["limit"]
        self.assertEqual(at, ["limit", "limit", "working"])
        self.assertIn("It stopped at your limit, 10M", asks)
        self.assertIn("10M of 10M tokens used", used)
        self.assertEqual(self.got["goesOn"], ["10.8M of 20M tokens used", "Example: 12 min later"])         # on from where it stopped

    def test_the_customers_words_are_text_and_come_back(self):
        g = self.got
        self.assertEqual(g["words"], ["Keep my orders safe <b>please</b>", 0])
        self.assertTrue(g["empty"])
        self.assertEqual(g["sent"], [["working"] * 3, "Keep the copies for 60 days"])
        self.assertIn("Changed as you asked", g["again"][0])
        self.assertTrue(g["again"][1].startswith("Changed after your words: “Keep the copies for 60 days”"))
        self.assertIn("the change shown stays the example’s", g["again"][2])

    def test_undo_brings_the_app_back_and_nothing_counts_as_done(self):
        self.assertIn("Undone. Your app is as it was.", self.got["undone"])
        self.assertEqual(self.got["foundAgain"], 3)

    def test_after_a_receipt_the_rest_is_offered(self):
        self.assertEqual(self.got["next"], ["Two things need care.", 2, 1])

    def test_without_the_cloud_it_says_what_it_could_not_see(self):
        g = self.got
        self.assertEqual((g["boxFocus"], g["noCloud"][0], g["withCloud"]), ("checkbox", 2, 3))
        self.assertIn("could not see", g["noCloud"][1])

    def test_the_path_names_every_decision(self):
        self.assertEqual(len(self.got["decides"]), 7)
        self.assertEqual([d for d in self.got["decides"] if not d.startswith("Decides: ")], ["Nothing to decide."])

    def test_a_tap_on_the_path_shows_what_can_be(self):
        self.assertEqual(self.got["jumpEnd"], "Done, and it works")
        self.assertEqual(self.got["jumpLow"][0], "Done, and it works")
        self.assertIn("13.2M of 20M", self.got["jumpLow"][1])

    def test_the_path_opens_any_step(self):
        self.assertEqual((self.got["jump"], self.got["nothing"]), (["approve"] * 3, "signin"))
        self.assertEqual(self.got["foot"], [True] * 11)

    def test_a_phone_shows_one_thing_at_a_time(self):
        self.assertEqual(self.got["phone"], [[True, False], [False, True], [True, False], [True, False]])
        self.assertTrue(self.got["thumb"])

    def test_a_long_address_in_the_customers_words_stays_on_the_screen(self):
        self.assertEqual([w[0] for w in self.got["wide"]], ["working", "approve", "working", "approve", "receipt"])
        for step, page, right in self.got["wide"]:
            self.assertEqual((page, right <= 360), (360, True), (step, right))

    def test_the_panel_that_waits_has_even_sides(self):
        self.assertEqual(self.got["sides"], [14, 14])

    def test_undo_is_offered_only_where_something_is_live(self):
        self.assertEqual(self.got["after"], [1, 0])

    def test_every_sending_back_keeps_its_words(self):
        self.assertEqual(self.got["both"], 2)

    def test_every_screen_passes_the_phone_check_at_every_size(self):
        self.assertEqual(len(self.got["checks"]), 120)
        for width, height, step, faults in self.got["checks"]:
            with self.subTest(size=(width, height), step=step or "the path"):
                self.assertEqual(faults, [])

    def test_it_asks_for_its_own_files_and_nothing_else(self):
        own = {"GET " + n for n in ("customer", "customer.css", "logic.js", "parts.js", "glass.js", "journey.js", "customer.js", "outfit.woff2", "icon-192.png")}
        self.assertLessEqual(set(self.got["asked"]), own)

    def test_no_error_was_raised(self):
        self.assertEqual(self.got["errors"], [])


if __name__ == "__main__":
    unittest.main()
