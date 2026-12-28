"""The app's shell (SCR-1): the list of pages, their addresses, the menu, the shared filter bar.

The list (ui/web/pages.js) is run in node; the menu and the addresses are driven in a browser, on an
invented log, where Playwright is installed.
"""
from __future__ import annotations

import json
import re
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from http.client import HTTPConnection
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ui"))
sys.path.insert(0, str(ROOT / "tests"))

import server  # noqa: E402
from test_ui_browser import MODULES, invented_log, playwright_here  # noqa: E402

PAGES = ROOT / "ui" / "web" / "pages.js"


def one_unbuilt(folder: Path):
    """The app as it is on the day a page is in the list and not built yet: every page is built now, and the next one will not be at first."""
    shutil.copytree(ROOT / "ui" / "web", folder / "web")
    pages = (folder / "web" / "pages.js").read_text()
    assert "wait: 'Reading the rules…', ready: true" in pages
    (folder / "web" / "pages.js").write_text(pages.replace("wait: 'Reading the rules…', ready: true", "wait: 'Reading the rules…'"))
    (folder / "web" / "rules.js").write_text("")
    return mock.patch.object(server, "HERE", folder)


RUN = ("const P = require(process.argv[1]);"
       "const [name, ...args] = JSON.parse(require('fs').readFileSync(0, 'utf8'));"
       "const got = typeof P[name] === 'function' ? P[name](...args) : P[name];"
       "process.stdout.write(JSON.stringify(got === undefined ? null : got))")


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Pages(unittest.TestCase):
    def call(self, name, *args):
        run = subprocess.run(["node", "-e", RUN, str(PAGES)], input=json.dumps([name, *args]), capture_output=True,
                             text=True, timeout=30)
        self.assertEqual(run.returncode, 0, run.stderr)
        return json.loads(run.stdout)

    def test_every_page_has_a_name_a_question_and_an_address_of_its_own(self):
        pages = self.call("list")
        self.assertEqual(pages[0]["id"], "tonight")
        self.assertEqual(len({p["id"] for p in pages}), len(pages))
        for p in pages:
            self.assertRegex(p["id"], r"^[a-z]+$")
            self.assertTrue(p["name"] and p["icon"], p["id"])
            self.assertTrue(p["question"].endswith("?"), p["id"])

    def test_an_address_names_its_page_also_behind_code_servers_proxy(self):
        for path, page in (("/", "tonight"), ("/proxy/8768/", "tonight"), ("/index.html", "tonight"),
                           ("/sessions", "sessions"), ("/proxy/8768/sessions", "sessions")):
            self.assertEqual(self.call("at", path)["id"], page, path)
        for path in ("/nothing", "/proxy/8768/night.py"):
            self.assertIsNone(self.call("at", path), path)

    def test_every_address_is_relative(self):
        self.assertEqual(self.call("href", "tonight"), "./")
        self.assertEqual(self.call("href", "sessions"), "sessions")
        self.assertEqual(self.call("href", "tonight", "2027-03-10"), "./?night=2027-03-10")
        self.assertEqual(self.call("href", "sessions", "2027-03-10"), "sessions?night=2027-03-10")
        self.assertEqual(self.call("href", "rules", "2027-03-10"), "rules")          # it has no nights

    def test_the_server_answers_exactly_the_listed_pages(self):
        self.assertEqual(set(server.PAGES), {p["id"] for p in self.call("list")} - {"tonight"})

    def test_a_phone_shows_the_first_four_and_keeps_the_rest_one_tap_away(self):
        pages = [{"id": n, "ready": n != "c"} for n in "abcdefg"]
        self.assertEqual(self.call("tabs", pages), ["a", "b", "d", "e"])
        self.assertEqual(self.call("tabs", pages[:2]), ["a", "b"])


class Addresses(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.httpd = server.make_server(0, db=Path(tmp.name) / "none.db", font=Path(tmp.name) / "none")
        thread = threading.Thread(target=self.httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(self.httpd.server_close)
        self.addCleanup(self.httpd.shutdown)

    def get(self, path):
        conn = HTTPConnection("127.0.0.1", self.httpd.server_address[1], timeout=10)
        try:
            conn.request("GET", path)
            reply = conn.getresponse()
            return reply.status, reply.read()
        finally:
            conn.close()

    def test_every_page_address_brings_the_shell(self):
        # each names itself, its script and what it reads first (tests/test_ui_speed.py); all else is the same
        shell = lambda reply: (reply[0], re.sub(r'(?<=<meta name="(?:page)" content=")[^"]*|(?<=<meta name="first" content=")[^"]*|(?<=<title>)[^<]*|(?<=tabindex="-1">)[^<]*|(?<=app.js.page=)\w+', "", reply[1].decode()))
        home = shell(self.get("/"))
        for page in server.PAGES:
            self.assertEqual(shell(self.get("/" + page)), home, page)
        self.assertEqual(shell(self.get("/sessions?night=2027-03-10")), home)

    def test_an_address_that_is_no_page_is_not_found(self):
        for path in ("/nothing", "/sessions/", "/sessions/x", "/Sessions"):
            self.assertEqual(self.get(path)[0], 404, path)


SCRIPT = r"""
const { chromium } = require('playwright');
const base = process.argv[1], out = {}, errors = [];
(async () => {
  // the glass is drawn (slowly, without a graphics chip) in test_ui_browser; here it is left out
  const browser = await chromium.launch({ args: ['--disable-3d-apis'] });
  const settle = p => p.waitForTimeout(350);
  const open = async (width, path) => {
    const p = await browser.newPage({ viewport: { width, height: 844 }, hasTouch: width < 700, serviceWorkers: 'block' });
    p.on('pageerror', e => errors.push(String(e)));
    p.on('console', m => m.type() === 'error' && !m.location().url.endsWith('outfit.woff2') && errors.push(m.text()));
    await p.goto(base + path);
    await p.waitForFunction(() => !['', 'Reading the night…'].includes(document.querySelector('h1').textContent));
    return p;
  };
  const text = async (p, s) => (await p.locator(s).count()) ? p.locator(s).first().innerText() : '';
  const see = (p, s) => p.locator(s + ':visible').count();
  const current = p => p.locator('#side [aria-current=page]').evaluateAll(all => all.map(a => a.innerText.trim().replace(/\s*\d+$/, '')));
  const back = async p => { await p.goBack(); await settle(p); };

  // 1. a computer: the menu says where you are, and what is not built is said and is no link
  let p = await open(1440, '?night=2025-03-09');
  out.here = await current(p);
  out.customer = await p.locator('#side a:not(.pl)').evaluateAll(all => all.map(a => [a.getAttribute('href'), a.innerText.replace(/\s+/g, ' ')]));
  out.links = await p.locator('#side a.pl').evaluateAll(all => all.map(a => a.innerText.trim().replace(/\s*\d+$/, '')));
  out.later = await text(p, '#later-pages');
  out.laterLinks = await p.locator('#later-pages a, #later-pages button').count();
  out.tabsOnPc = await see(p, '#tabs');

  // 2. an address of a page that is not built yet: it says so, and leads back without a new load
  await p.close();
  p = await open(1440, 'rules?night=2025-03-09');
  out.unbuilt = await text(p, 'h1');
  out.unbuiltTitle = await p.title();
  out.unbuiltSub = await text(p, '#sub');
  out.unbuiltBar = await see(p, '#bar');
  out.unbuiltNight = await see(p, '#night');
  out.unbuiltHere = await p.locator('#side .soon.on').innerText();
  await p.evaluate(() => { window.sameLoad = true; });
  await p.locator('#side a').first().click(); await settle(p);
  out.sameLoad = await p.evaluate(() => window.sameLoad === true);
  out.home = [new URL(p.url()).pathname + new URL(p.url()).search, await p.title(), (await current(p))[0]];
  out.homeFocus = await p.evaluate(() => document.activeElement.tagName);
  await back(p);
  out.backTo = await text(p, 'h1');
  out.backSame = await p.evaluate(() => window.sameLoad === true);

  // 3. a night still being read when its page is left does not come back over the next page
  let free; const held = new Promise(r => { free = r; });
  await p.route('**/night.json*', async r => { await held; await r.continue().catch(() => {}); });
  await p.locator('#side a').first().click();
  await p.waitForTimeout(100);
  await back(p);
  free(); await settle(p); await settle(p);
  out.late = [await text(p, 'h1'), await see(p, '#page .tile'), await see(p, '#bar')];
  await p.close();

  // 4. the filter is the app's, not one page's: it is still on after a visit to another page
  p = await open(1440, '?night=2025-03-09');
  await p.locator('.find').fill('web-2'); await settle(p);
  out.filtered = await text(p, '#sub');
  await p.locator('#late .s').first().click(); await settle(p);
  out.sheetOpen = await see(p, '#detail');
  await p.evaluate(() => Shell.go('rules')); await settle(p);
  out.sheetLeft = await see(p, '#detail');
  await back(p);
  out.stillFiltered = [await text(p, '#sub'), await p.locator('.find').inputValue()];
  // a click meant for a new tab stays the browser's
  out.newTab = await p.evaluate(() => {
    const e = new MouseEvent('click', { ctrlKey: true, bubbles: true, cancelable: true });
    let taken; addEventListener('click', x => { taken = x.defaultPrevented; x.preventDefault(); }, { once: true });
    document.querySelector('#side a').dispatchEvent(e);
    return taken;
  });
  await p.close();

  // 5. a phone: the bar below, every page one tap away, nothing hidden behind it
  p = await open(390, '?night=2025-03-09');
  out.sideOnPhone = await see(p, '#side');
  out.tabs = await p.locator('#tabs > *').evaluateAll(all => all.map(a => a.innerText.trim().replace(/\s*\d+$/, '')));
  out.tabSizes = await p.locator('#tabs > *').evaluateAll(all => all.map(a => { const r = a.getBoundingClientRect(); return [r.width, r.height]; }));
  out.tabHere = await p.locator('#tabs [aria-current=page]').count();
  await p.evaluate(() => scrollTo(0, 1e6)); await settle(p);
  out.endClear = await p.evaluate(() => {
    const last = document.querySelector('#page .grid').getBoundingClientRect().bottom;
    return last <= document.querySelector('#tabs').getBoundingClientRect().top;
  });
  await p.locator('#more').click(); await settle(p);
  out.sheet = await text(p, '#side');
  const counts = () => p.evaluate(() => ['tasks', 'decisions'].map(id => [...document.querySelectorAll(`a[data-page=${id}] b`)].map(b => b.checkVisibility() ? b.textContent : '')).flat());
  out.counts = [await p.evaluate(() => Shell.open({ open: { words: 2, checks: 3, recent: 4 } })).then(counts), await p.evaluate(() => Shell.open(null)).then(counts)];
  out.sheetFocus = await p.evaluate(() => !!document.activeElement.closest('#side'));
  out.expanded = await p.locator('#more').getAttribute('aria-expanded');
  await p.keyboard.press('Escape'); await settle(p);
  out.sheetShut = [await see(p, '#side'), await p.evaluate(() => document.activeElement.id)];
  await p.locator('#more').click(); await settle(p);
  await p.mouse.click(200, 60); await settle(p);
  out.sheetShutOutside = await see(p, '#side');
  await p.locator('#more').click(); await settle(p);
  await p.locator('#side a').first().click(); await settle(p);
  out.sheetShutByGoing = await see(p, '#side');
  out.sideways = await p.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  // a session's own sheet covers the bar, so the two never fight for the thumb
  await p.locator('#late .s').first().click(); await settle(p);
  out.detailOnTop = await p.evaluate(() => {
    const r = document.querySelector('#tabs').getBoundingClientRect();
    return !!document.elementFromPoint(r.left + 20, r.top + 20).closest('#detail');
  });
  await p.close();
  // 6. between a phone and a computer the headline keeps its width, with the night chooser and "Tonight" beside or above it
  p = await open(820, '?night=2025-03-09');
  out.middle = [];
  for (const width of [820, 1024]) {
    await p.setViewportSize({ width, height: 900 }); await settle(p);
    out.middle.push(await p.evaluate(() => {
      const h1 = document.querySelector('h1'), was = h1.textContent;
      h1.textContent = 'Seven tasks finished. One session failed and two new questions wait for you.';
      const box = s => document.querySelector(s).getBoundingClientRect(), words = document.createRange();
      words.selectNodeContents(h1);
      const got = { lines: Math.round(words.getBoundingClientRect().height / parseFloat(getComputedStyle(h1).lineHeight)),
        inside: box('#when').right <= box('header').right + 1 };
      h1.textContent = was;
      return got;
    }));
  }
  await p.close();

  // 7. the menu and what runs stay in sight on a long page; Back returns to the same place; the title names the night
  p = await open(1440, '?night=2025-03-09');
  const inSight = s => p.evaluate(s => { const r = document.querySelector(s).getBoundingClientRect(); return r.height > 0 && r.top >= 0 && r.bottom <= innerHeight; }, s);
  out.sight = [await inSight('#run')];
  // a low window: what runs stays, and the last page can still be scrolled clear of it
  await p.setViewportSize({ width: 1440, height: 620 }); await settle(p);
  out.low = [await inSight('#run'), await p.evaluate(() => {
    const rail = document.querySelector('#rail'); rail.scrollTop = 9999;
    const last = [...rail.querySelectorAll('a')].pop().getBoundingClientRect(), run = document.querySelector('#run').getBoundingClientRect();
    rail.scrollTop = 0;
    return last.bottom <= run.top + 1; })];
  await p.setViewportSize({ width: 1440, height: 844 }); await settle(p);
  await p.evaluate(() => scrollTo(0, 260)); await settle(p);
  const y = await p.evaluate(() => scrollY);
  out.sight.push(y > 100, await inSight('#side a'), await inSight('#run'));
  out.nightTitle = await p.title();
  await p.evaluate(() => Shell.go('rules')); await settle(p);
  out.top = await p.evaluate(() => scrollY);
  await back(p);
  out.place = [y, await p.evaluate(() => scrollY)];
  out.soonIcons = await p.locator('.soon svg').count();
  await p.close();
  p = await open(390, 'rules');
  out.shortPageFills = await p.evaluate(() => document.querySelector('#page').getBoundingClientRect().bottom >= document.querySelector('#tabs').getBoundingClientRect().top);
  await p.close();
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

    def test_the_menu_says_where_you_are(self):
        self.assertEqual(self.got["here"], ["Tonight"])
        self.assertEqual(self.got["home"], ["/", "Harness · Tonight", "Tonight"])

    def test_the_menu_links_only_to_pages_that_work_and_names_the_rest(self):
        self.assertEqual(self.got["customer"], [["customer", "Customer screens an invented example"]])       # named as what it is, and no page of the harness
        self.assertEqual(self.got["links"], ["Tonight", "Sessions", "Cost", "Decisions", "Trends", "Points", "Estimate", "Models", "Record", "Tasks", "Proof", "Health", "Alerts"])
        self.assertIn("Not built yet", self.got["later"])
        self.assertIn("Rules", self.got["later"])
        self.assertEqual(self.got["laterLinks"], 0)

    def test_an_unbuilt_page_says_so_and_shows_no_figure(self):
        self.assertEqual(self.got["unbuilt"], "The Rules page is not built yet.")
        self.assertEqual(self.got["unbuiltTitle"], "Harness · Rules")
        self.assertIn("What is it allowed to do", self.got["unbuiltSub"])
        self.assertEqual((self.got["unbuiltBar"], self.got["unbuiltNight"]), (0, 0))
        self.assertIn("Rules", self.got["unbuiltHere"])

    def test_going_to_a_page_and_back_does_not_load_the_app_again(self):
        self.assertTrue(self.got["sameLoad"])
        self.assertTrue(self.got["backSame"])
        self.assertEqual(self.got["backTo"], "The Rules page is not built yet.")

    def test_the_focus_goes_to_the_new_pages_headline(self):
        self.assertEqual(self.got["homeFocus"], "H1")

    def test_a_late_answer_does_not_draw_over_the_next_page(self):
        self.assertEqual(self.got["late"], ["The Rules page is not built yet.", 0, 0])

    def test_the_filter_stays_from_page_to_page(self):
        self.assertIn("filtered", self.got["filtered"])
        self.assertIn("filtered", self.got["stillFiltered"][0])
        self.assertEqual(self.got["stillFiltered"][1], "web-2")

    def test_an_open_session_closes_with_its_page(self):
        self.assertEqual((self.got["sheetOpen"], self.got["sheetLeft"]), (1, 0))

    def test_a_click_for_a_new_tab_is_left_to_the_browser(self):
        self.assertFalse(self.got["newTab"])

    def test_a_phone_has_its_pages_below_and_a_computer_beside(self):
        self.assertEqual((self.got["tabsOnPc"], self.got["sideOnPhone"]), (0, 0))
        self.assertEqual(self.got["tabs"], ["Tonight", "Sessions", "Cost", "Decisions", "All pages"])
        self.assertEqual(self.got["tabHere"], 1)
        for width, height in self.got["tabSizes"]:
            self.assertGreaterEqual(min(width, height), 44)

    def test_the_bar_below_hides_nothing_and_nothing_scrolls_sideways(self):
        self.assertTrue(self.got["endClear"])
        self.assertTrue(self.got["shortPageFills"])
        self.assertLessEqual(self.got["sideways"], 0)

    def test_what_waits_is_counted_in_the_menu_and_not_in_the_phones_bar(self):
        self.assertEqual(self.got["counts"], [["5", "4", ""], ["", "", ""]])

    def test_all_pages_opens_the_menu_and_shuts_three_ways(self):
        self.assertIn("Not built yet", self.got["sheet"])
        self.assertIn("Where do the tokens go?", self.got["sheet"])
        self.assertTrue(self.got["sheetFocus"])
        self.assertEqual(self.got["expanded"], "true")
        self.assertEqual(self.got["sheetShut"], [0, "more"])
        self.assertEqual((self.got["sheetShutOutside"], self.got["sheetShutByGoing"]), (0, 0))

    def test_an_open_session_covers_the_bar(self):
        self.assertTrue(self.got["detailOnTop"])

    def test_between_phone_and_computer_the_headline_keeps_its_width(self):
        for got in self.got["middle"]:
            self.assertLessEqual(got["lines"], 3)
            self.assertTrue(got["inside"])

    def test_the_menu_and_what_runs_stay_in_sight_on_a_long_page(self):
        self.assertEqual(self.got["sight"], [True, True, True, True])
        self.assertEqual(self.got["low"], [True, True])

    def test_back_returns_to_the_same_place_on_the_page(self):
        self.assertEqual(self.got["top"], 0)
        self.assertEqual(self.got["place"][0], self.got["place"][1])

    def test_the_title_names_an_earlier_night(self):
        self.assertEqual(self.got["nightTitle"], "Harness · Night of 9 March")

    def test_only_a_page_that_works_has_an_icon(self):
        self.assertEqual(self.got["soonIcons"], 0)

    def test_no_error_was_raised(self):
        self.assertEqual(self.got["errors"], [])


if __name__ == "__main__":
    unittest.main()
