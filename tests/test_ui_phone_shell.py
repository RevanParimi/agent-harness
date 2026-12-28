"""The shell under a thumb (MOB-2): the foot of the screen, the filter's sheet, the phone's Back, and what the app
says when it is offline, signed out, old or updated. Driven in a browser, on an invented log.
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
from test_ui_browser import MODULES, invented_log, playwright_here  # noqa: E402
from test_ui_shell import one_unbuilt  # noqa: E402

SCRIPT = r"""
const { chromium } = require('playwright');
const base = process.argv[1], out = {}, errors = [];
const NIGHT = '?night=2025-03-09';
(async () => {
  const browser = await chromium.launch({ args: ['--disable-3d-apis'] });
  const settle = p => p.waitForTimeout(200);
  const ready = p => p.waitForFunction(() => document.querySelector('#page[aria-busy=false]') && document.querySelector('h1').textContent !== 'Reading the night…');
  const open = async (path, { width = 390, height = 844, sw = 'block' } = {}) => {
    const c = await browser.newContext({ viewport: { width, height }, isMobile: width < 1000, hasTouch: width < 1000, serviceWorkers: sw });
    const p = await c.newPage();
    p.setDefaultTimeout(6000);
    p.on('pageerror', e => errors.push(String(e)));
    await p.goto(base + path);
    await ready(p);
    return p;
  };
  const see = async (p, s) => (await p.locator(s + ':visible').count()) > 0;
  const text = async (p, s) => (await p.locator(s + ':visible').count()) ? p.locator(s + ':visible').first().innerText() : '';
  const back = async p => { await p.evaluate(() => history.back()); await settle(p); };
  const night = p => text(p, '#night span').then(t => t.replace(/\s+/g, ' '));
  const at = p => new URL(p.url()).pathname.slice(1) + new URL(p.url()).search;

  // 1. the phone's Back shuts what is open, each kind, and only then leaves the page
  let p = await open('rules');
  await p.evaluate(() => Shell.go('tonight')); await settle(p);
  await p.locator('#earlier').click(); await settle(p); await ready(p);
  const here = await at(p);
  out.back = {};
  for (const [name, button, part] of [['filter', '.pf', '.fsheet'], ['menu', '#more', '#side'], ['session', '#late .open', '#detail']]) {
    await p.locator(button).first().click(); await settle(p);
    const was = await see(p, part);
    await p.evaluate(() => { window.drawn = document.querySelector('#page').firstChild; });
    await back(p);
    out.back[name] = [was, await see(p, part), await at(p) === here, await p.evaluate(() => document.querySelector('#main').inert)];
  }
  // shut another way, its step in the history is gone: one Back leaves the page, not two
  out.shutOther = [];
  for (const [button, shut] of [['.pf', '.fshow'], ['#late .open', '.dx'], ['#more', '#more']]) {
    await p.locator(button).first().click(); await settle(p);
    await p.locator(shut).click(); await settle(p);
    out.shutOther.push(await p.evaluate(() => history.state && history.state.layer || false));
  }
  await p.locator('.pf').click(); await settle(p);
  await p.touchscreen.tap(195, 10); await settle(p);
  out.outside = [await see(p, '.fsheet'), await p.evaluate(() => document.activeElement.className)];
  await back(p); await ready(p);
  out.leaves = [here !== await at(p), await see(p, '.fsheet')];
  await back(p);
  out.leavesAgain = await text(p, 'h1');
  await p.context().close();

  // two in a row faster than the browser takes a step back, and a page chosen in the menu
  p = await open(NIGHT);
  await p.evaluate(() => { document.querySelector('.pf').click(); document.querySelector('.fshow').click(); document.querySelector('#more').click(); });
  await settle(p);
  out.quick = [await see(p, '#side'), await p.evaluate(() => history.state.layer === true)];
  await p.evaluate(() => Shell.go('rules')); await settle(p);
  out.fromMenu = [await at(p), await see(p, '#side')];
  await back(p); await ready(p);
  out.fromMenuBack = [await at(p), await see(p, '#side')];
  await p.evaluate(() => { document.querySelector('.pf').click(); document.querySelector('.fshow').click(); document.querySelector('#earlier').click(); });
  await settle(p); await ready(p);
  out.quickNight = [await at(p), await night(p)];
  await back(p); await ready(p);
  out.quickNightBack = await at(p);
  // loaded again with a sheet open: no sheet, and Back is not spent on it
  await p.locator('.pf').click(); await settle(p);
  await p.reload(); await ready(p); await settle(p);
  out.reloaded = [await see(p, '.fsheet'), await p.evaluate(() => !!(history.state && history.state.layer)), await at(p)];
  // the Tonight tab goes back to tonight from an earlier night, and on tonight to the top of the page
  await p.locator('#tabs a').first().click(); await settle(p); await ready(p);
  out.tab = [await at(p), await see(p, '#today')];
  await p.evaluate(() => scrollTo(0, 400));
  const steps = await p.evaluate(() => history.length);
  await p.locator('#tabs a').first().click(); await settle(p);
  out.tabAgain = [await p.evaluate(() => scrollY), await p.evaluate(() => history.length) - steps];
  await p.context().close();

  // 2. the filter's sheet: every choice at once, what it would show, and no keyboard until it is asked for
  p = await open(NIGHT);
  await p.locator('.pf').click(); await settle(p);
  out.sheet = await p.evaluate(() => ({ focus: document.activeElement.className, role: document.querySelector('.fsheet').getAttribute('role'),
    groups: [...document.querySelectorAll('.fsheet .fname')].filter(e => e.checkVisibility()).map(e => e.textContent),
    options: [...document.querySelectorAll('.fsheet .opt')].filter(e => e.checkVisibility()).length,
    dock: document.querySelector('#dock').inert }));
  out.show = [await text(p, '.fshow')];
  await p.locator('.opt', { hasText: 'Build' }).click();
  await p.locator('.find').fill('web-2'); await settle(p);
  out.show.push(await text(p, '.fshow'), await see(p, '.fsheet'));
  await p.locator('.find').fill('nothing such'); await settle(p);
  out.show.push(await text(p, '.fshow'));
  await p.locator('.find').fill('web-2');
  await p.locator('.fshow').click(); await settle(p);
  out.chosen = [await text(p, '.pf'), await p.locator('.pf').getAttribute('aria-label'), await p.locator('.chip').count()];
  await p.locator('.pf').click(); await settle(p);
  await p.locator('.clear').click(); await settle(p);
  out.cleared = [await p.evaluate(() => document.activeElement.className), await see(p, '.fsheet'), await text(p, '.fshow')];
  out.clearLow = [];
  for (const text of ['web-2', '']) {
    await p.locator('.find').fill(text); await settle(p);
    out.clearLow.push(await p.evaluate(() => { const e = document.querySelector('.clear'); return e.checkVisibility() && e.getBoundingClientRect().top > innerHeight * .8; }));
  }
  // turned from a phone into a computer and back, the choices move and stay
  await p.locator('.find').fill('web-2'); await settle(p);
  await p.setViewportSize({ width: 1440, height: 900 }); await settle(p);
  out.wide = [await see(p, '.fsheet .fbtn'), await p.locator('#bar .find').inputValue(), await see(p, 'header #night'), await see(p, '#foot'), await p.evaluate(() => document.querySelector('#main').inert)];
  await p.setViewportSize({ width: 390, height: 844 }); await settle(p);
  out.narrow = [await see(p, '#dock #night'), await text(p, '.pf')];
  await p.context().close();

  // 3. a computer: Back is Back, an open session takes no step in the history
  p = await open(NIGHT, { width: 1440, height: 900 });
  const before = await p.evaluate(() => history.length);
  await p.locator('#late .open').first().click(); await settle(p);
  out.pc = [await p.evaluate(() => history.length) - before, await see(p, '#home')];
  await p.keyboard.press('Escape'); await settle(p);
  out.pc.push(await see(p, '#detail'));
  await p.context().close();

  // the questions in full: a sheet on a phone, with Back and its way out like any other
  p = await open('');
  await p.locator('[data-k=questions]').click(); await settle(p);
  out.asks = [await text(p, '#detail h2'), await p.locator('#detail .q').count(), await see(p, '#asks'), await p.evaluate(() => document.activeElement.className)];
  await back(p);
  out.asksBack = [await see(p, '#detail'), await at(p), await p.evaluate(() => document.activeElement.dataset.k)];
  await p.locator('[data-k=questions]').click(); await settle(p);
  await p.locator('#detail .go').first().click(); await settle(p);
  out.asksSession = [await see(p, '#detail .q'), await see(p, '#detail .dnum')];
  await p.locator('.dx').click(); await settle(p);
  out.asksShut = [await see(p, '#detail'), await p.evaluate(() => document.activeElement.dataset.k)];
  out.tabHere = [await p.locator('#tabs a.away').count()];
  await p.locator('#earlier').click(); await settle(p); await ready(p);
  out.tabHere.push(await p.locator('#tabs a.away').count(), await p.locator('#side a.away').count());
  await p.context().close();

  // 4. five pages in the bar still have room, upright and sideways, and an iPhone's own bar covers nothing
  out.five = [];
  // the small old phone has no edges of its own
  for (const [width, height, side, low] of [[360, 800, 0, 34], [667, 375, 0, 0], [844, 390, 47, 21], [800, 290, 30, 21]]) {
    p = await open(NIGHT, { width, height });
    const cdp = await p.context().newCDPSession(p);
    await cdp.send('Emulation.setSafeAreaInsetsOverride', { insets: { left: side, right: side, bottom: low } });
    await settle(p);
    out.five.push(await p.evaluate(([edge, low]) => {
      const more = document.querySelector('#more');
      for (const page of Pages.list.slice(document.querySelectorAll('#tabs a').length, 4)) { const a = document.querySelector('#tabs a').cloneNode(true); a.lastElementChild.remove(); a.lastChild.textContent = page.name; more.before(a); }
      const all = [...document.querySelectorAll('#tabs>*,#dock button')].filter(e => e.checkVisibility()).map(e => ({ e, r: e.getBoundingClientRect() }));
      return { n: document.querySelectorAll('#tabs>*').length, cut: all.filter(({ e }) => e.scrollWidth > e.clientWidth + 1).length,
        low: Math.max(...all.map(({ r }) => r.bottom)) <= innerHeight - low, beside: Math.min(...all.map(({ r }) => r.left)) >= edge && Math.max(...all.map(({ r }) => r.right)) <= innerWidth - edge,
        least: Math.min(...all.map(({ r }) => r.height)), over: document.documentElement.scrollWidth - innerWidth };
    }, [side, low]));
    await p.context().close();
  }

  // 5. when what you see may not be so
  p = await open(NIGHT);
  const said = async () => [await text(p, '#stale p'), await text(p, '#stale button')];
  const again = async () => { await p.evaluate(() => document.dispatchEvent(new Event('visibilitychange'))); await settle(p); };
  await p.context().setOffline(true); await settle(p);
  for (let i = 0; i < 10 && !await see(p, '#stale'); i++) await again();        // the page's one question can get out just before the browser's line is cut
  out.offline = [...await said(), await p.locator('#stale').getAttribute('class'), await text(p, 'h1')];
  out.offlineLow = await p.evaluate(() => document.querySelector('#stale').getBoundingClientRect().top > innerHeight / 2);
  await p.locator('#stale button').click(); await settle(p);
  out.offlineTried = await said();
  // a night never read is not left for: the one on screen stays
  await p.locator('#earlier').click(); await settle(p);
  out.offlineUnread = [await night(p), (await said())[0], await see(p, '#page .grid')];
  await p.locator('#tabs a').first().click(); await settle(p);
  out.offlineTab = [await night(p), (await said())[0], await see(p, '#page .grid')];
  await p.context().setOffline(false); await settle(p);
  await p.locator('#earlier').click(); await settle(p); await ready(p);
  await p.context().setOffline(true); await settle(p);
  await p.locator('#later').click(); await settle(p); await ready(p);
  out.offlineRead = [await night(p), (await said())[0], await see(p, '#page .grid')];
  await back(p); await ready(p);
  out.offlineBack = [await night(p), await see(p, '#page .grid')];
  await back(p); await ready(p);
  await p.context().setOffline(false); await settle(p); await settle(p);
  out.online = await said();
  const answer = async (reply, act) => { await p.route('**/night.json*', r => r.fulfill(reply)); await again(); const got = await said(); await p.unroute('**/night.json*'); return got; };
  out.login = await answer({ status: 200, contentType: 'text/html', body: '<h1>Login</h1>' });
  out.login401 = await answer({ status: 401, contentType: 'application/json', body: '{"error":"Unauthorized"}' });
  out.down = await answer({ status: 502, contentType: 'text/plain', body: 'connect ECONNREFUSED' });
  out.broken = await answer({ status: 503, contentType: 'application/json', body: '{"error":"The harness log cannot be read."}' });
  out.brokenClass = await p.locator('#stale').getAttribute('class');
  await again();
  out.well = await said();
  const changed = change => p.route('**/night.json*', async r => {
    const reply = await r.fetch(), got = await reply.json();
    const headers = change(got, reply.headers());
    await r.fulfill({ status: 200, headers, contentType: 'application/json', body: JSON.stringify(got) });
  });
  await changed((got, h) => ({ ...h, 'x-harness-app': '0123456789ab' })); await again();
  await p.waitForSelector('#stale:not([hidden])');           // on a busy box it takes longer than a moment
  out.newer = await said();
  await p.unroute('**/night.json*');
  await changed((got, h) => { got.now = '2025-03-09T20:00:00Z'; got.collected_at = '2025-03-09T14:00:00Z'; return h; }); await again();
  out.behind = await said();
  await p.unroute('**/night.json*');
  await p.locator('#stale').evaluate(e => { window.kept = e; });
  await p.evaluate(() => Shell.go('rules')); await settle(p);
  out.elsewhere = await said();
  await p.context().close();

  // 6. with nothing to show, it says so and does not look like a quiet night
  const c = await browser.newContext({ viewport: { width: 390, height: 844 }, isMobile: true, hasTouch: true, serviceWorkers: 'allow' });
  p = await c.newPage();
  p.setDefaultTimeout(6000);
  p.on('pageerror', e => errors.push(String(e)));
  await p.goto(base + NIGHT); await ready(p);
  await p.evaluate(() => navigator.serviceWorker.ready);
  await p.waitForFunction(async () => (await (await caches.open('harness-app')).keys()).length > 10);
  out.kept = await p.evaluate(async () => (await Promise.all((await caches.keys()).map(async k => (await (await caches.open(k)).keys()).map(r => new URL(r.url)).map(u => u.pathname + u.search)))).flat());
  await c.setOffline(true);
  await p.goto(base + NIGHT); await ready(p);
  out.cold = [await text(p, 'h1'), ...await said(), await see(p, '#page .grid')];
  await p.goto(base + 'rules'); await settle(p);
  out.coldOther = await text(p, 'h1');
  await p.goto(base + 'customer?step=budget'); await ready(p);
  out.coldCustomer = [await p.title(), await text(p, '#screen h2')];
  await c.setOffline(false);
  await p.goto(base + NIGHT); await ready(p);
  out.warm = [await said(), await see(p, '#page .grid')];

  // 7. on the home screen: said in words where the browser does not offer it, and gone once opened from there
  await p.locator('#more').click(); await settle(p);
  await p.locator('#home button').click(); await settle(p);
  out.home = await text(p, '#home p');
  await p.locator('#home button').click(); await settle(p);          // the words are put away again
  const offered = outcome => p.evaluate(outcome => {
    const e = new Event('beforeinstallprompt', { cancelable: true });
    e.prompt = () => { window.asked = true; return outcome ? Promise.resolve({ outcome }) : new Promise(() => {}); };
    dispatchEvent(e);
  }, outcome);
  out.offer = [await see(p, '#home p')];
  for (const [outcome, wait] of [['accepted', 1700], ['dismissed', 100], [null, 1700]]) {
    await p.evaluate(() => { document.querySelector('#home p').hidden = true; });
    await offered(outcome);
    await p.locator('#home button').click(); await p.waitForTimeout(wait);
    out.offer.push(await see(p, '#home p'));
  }
  out.asked = await p.evaluate(() => window.asked === true);
  await p.evaluate(() => dispatchEvent(new Event('appinstalled')));
  out.installed = await see(p, '#home');
  await c.close();
  out.errors = errors;
  await browser.close();
  process.stdout.write(JSON.stringify(out));
})().catch(e => { console.error(e); process.exit(1); });
"""


@unittest.skipUnless(playwright_here(), "node with Playwright is not installed")
class Browser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        app = one_unbuilt(Path(tmp.name) / "app")
        app.start()
        cls.addClassCleanup(app.stop)
        httpd = server.make_server(0, db=invented_log(Path(tmp.name)), font=server.FONT)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            run = subprocess.run(["node", "-e", SCRIPT, f"http://127.0.0.1:{httpd.server_address[1]}/"],
                                 capture_output=True, text=True, timeout=150, env={**os.environ, "NODE_PATH": str(MODULES)})
        finally:
            httpd.shutdown()
            httpd.server_close()
        if run.returncode:
            raise AssertionError(run.stderr[-2000:])
        cls.got = json.loads(run.stdout)

    def test_the_phones_back_shuts_what_is_open_and_stays_on_the_page(self):
        for name, got in self.got["back"].items():
            self.assertEqual(got, [True, False, True, False], name)

    def test_shut_another_way_it_leaves_no_step_behind_for_back(self):
        self.assertEqual(self.got["shutOther"], [False, False, False])
        self.assertEqual(self.got["outside"], [False, "pf"])
        self.assertEqual(self.got["leaves"], [True, False])
        self.assertEqual(self.got["leavesAgain"], "The Rules page is not built yet.")

    def test_one_thing_after_another_faster_than_the_browser_steps_back(self):
        self.assertEqual(self.got["quick"], [True, True])
        self.assertEqual(self.got["quickNight"], ["?night=2025-03-08", "Night of 8 March"])
        self.assertEqual(self.got["quickNightBack"], "?night=2025-03-09")

    def test_a_page_chosen_in_the_menu_takes_the_menus_step(self):
        self.assertEqual(self.got["fromMenu"], ["rules", False])
        self.assertEqual(self.got["fromMenuBack"], ["?night=2025-03-09", False])

    def test_loaded_again_with_a_sheet_open_back_is_not_spent_on_it(self):
        self.assertEqual(self.got["reloaded"], [False, False, "?night=2025-03-09"])

    def test_the_tonight_tab_leads_to_tonight_and_then_to_the_top(self):
        self.assertEqual(self.got["tab"], ["", False])
        self.assertEqual(self.got["tabAgain"], [0, 0])

    def test_the_filter_is_one_sheet_with_every_choice_and_brings_no_keyboard(self):
        got = self.got["sheet"]
        self.assertEqual((got["focus"], got["role"], got["dock"]), ("fsheet open", "dialog", True))
        self.assertEqual(got["groups"], ["Work", "Result", "Model"])
        self.assertGreaterEqual(got["options"], 10)
        self.assertEqual(self.got["cleared"], ["fsheet open", True, "Show 3 sessions"])

    def test_its_button_says_what_it_would_show(self):
        self.assertEqual(self.got["show"], ["Show 3 sessions", "Show 1 session", True, "No session matches"])

    def test_the_filter_button_counts_what_is_chosen(self):
        self.assertEqual([self.got["chosen"][0].split(), *self.got["chosen"][1:]], [["Filter", "2"], "Filter, 2 chosen", 3])

    def test_the_choices_move_between_phone_and_computer_and_stay(self):
        self.assertEqual(self.got["wide"], [True, "web-2", True, False, False])
        self.assertEqual([self.got["narrow"][0], self.got["narrow"][1].split()], [True, ["Filter", "1"]])

    def test_on_a_computer_back_is_back(self):
        self.assertEqual(self.got["pc"], [0, False, False])

    def test_five_pages_fit_the_bar_and_the_phones_own_edges_cover_nothing(self):
        for got in self.got["five"]:
            self.assertEqual((got["n"], got["cut"], got["low"], got["beside"]), (5, 0, True, True), got)
            self.assertGreaterEqual(got["least"], 43.5)
            self.assertLessEqual(got["over"], 0)

    def test_offline_it_says_so_with_the_time_of_what_is_on_screen(self):
        text, button, kind, headline = self.got["offline"]
        self.assertRegex(text, r"^You are offline\. This is the log as of \d\d:\d\d\.$")
        self.assertEqual((button, kind), ("Try again", "away"))
        self.assertNotIn("cannot", headline)                        # the last good reading stays
        self.assertTrue(self.got["offlineLow"])
        self.assertEqual(self.got["offlineTried"], [text, "Try again"])
        self.assertEqual(self.got["online"], ["", ""])

    def test_a_night_already_read_is_still_there_offline_and_no_tap_loses_it(self):
        name, text, shown = self.got["offlineUnread"]
        self.assertEqual((name, shown), ("Night of 9 March", True))
        self.assertIn("The night of 8 March cannot be read now.", text)
        self.assertEqual((self.got["offlineTab"][0], self.got["offlineTab"][2]), ("Night of 9 March", True))
        self.assertIn("Tonight cannot be read now.", self.got["offlineTab"][1])
        self.assertEqual((self.got["offlineRead"][0], self.got["offlineRead"][2]), ("Night of 9 March", True))
        self.assertIn("This is the log as of", self.got["offlineRead"][1])
        self.assertEqual(self.got["offlineBack"], ["Night of 8 March", True])

    def test_the_questions_open_as_a_sheet_and_shut_like_one(self):
        self.assertEqual(self.got["asks"], ["Needs you", 2, False, "dx"])
        self.assertEqual(self.got["asksBack"], [False, "", "questions"])
        self.assertEqual(self.got["asksSession"], [False, True])
        self.assertEqual(self.got["asksShut"], [False, "questions"])

    def test_the_tonight_tab_is_not_filled_on_an_earlier_night(self):
        self.assertEqual(self.got["tabHere"], [0, 1, 1])

    def test_clear_lies_under_the_thumb_when_there_is_something_to_clear(self):
        self.assertEqual(self.got["clearLow"], [True, False])

    def test_signed_out_down_and_broken_are_three_different_things(self):
        for name in ("login", "login401"):
            self.assertRegex(self.got[name][0], r"^You are signed out\. ")
            self.assertEqual(self.got[name][1], "Sign in")
        self.assertRegex(self.got["down"][0], r"^The harness does not answer\. ")
        self.assertRegex(self.got["broken"][0], r"^The harness log cannot be read\. ")
        self.assertEqual(self.got["brokenClass"], "")               # red: the harness's own failure
        self.assertEqual(self.got["well"], ["", ""])

    def test_an_app_older_than_the_servers_says_so(self):
        self.assertEqual(self.got["newer"], ["The app has been updated.", "Load it"])

    def test_an_old_log_says_when_it_was_last_read_and_only_on_its_page(self):
        self.assertEqual(self.got["behind"], ["The log was last read: Sun 9 Mar, 19:30. What ran after that is missing.", ""])
        self.assertEqual(self.got["elsewhere"], ["", ""])

    def test_it_opens_with_no_connection_and_shows_no_night(self):
        headline, text, button, grid = self.got["cold"]
        self.assertEqual((headline, button), ("The night cannot be shown.", "Try again"))
        # the browser under test does not always say that it is offline
        self.assertIn(text, ("You are offline.", "The harness cannot be reached."))
        self.assertFalse(grid)
        self.assertEqual(self.got["coldOther"], "The Rules page is not built yet.")
        self.assertEqual(self.got["warm"], [["", ""], True])

    def test_with_no_connection_the_customers_screens_open_as_themselves(self):
        title, screen = self.got["coldCustomer"]
        self.assertIn("The customer’s journey", title)
        self.assertEqual(screen, "What may it use?")

    def test_no_reading_of_the_log_is_kept_on_the_phone(self):
        self.assertIn("/app.js?page=tonight", self.got["kept"])
        self.assertIn("/app.js?but=tonight", self.got["kept"])
        self.assertFalse([p for p in self.got["kept"] if "json" in p])

    def test_it_can_be_put_on_the_home_screen(self):
        self.assertIn("Add to Home screen", self.got["home"])
        self.assertTrue(self.got["asked"])
        # put away; then taken up, refused, and never answered: the words stand in for an offer that led nowhere
        self.assertEqual(self.got["offer"], [False, False, True, True])
        self.assertFalse(self.got["installed"])

    def test_no_error_was_raised(self):
        self.assertEqual(self.got["errors"], [])


if __name__ == "__main__":
    unittest.main()
