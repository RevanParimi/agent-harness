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
    if (answer) await p.route(answer[0], async r => r.fulfill({ json: answer[1](await (await r.fetch()).json()) || {} }));
    // the six invented weeks end on that day
    if (path.startsWith(weeks)) await p.route(u => /\/(sessions|cost|trends)\.json/.test(u.href), async r => r.fulfill({ json: { ...await (await r.fetch()).json(), now: '2025-04-09T09:05:00Z' } }));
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
  // 1. the tasks under Tonight's headline: one line, which opens them
  let p = await open('?night=2025-03-09');
  const names = p.locator('#names');
  out.names = { tall: (await names.boundingBox()).height, say: (await names.innerText()).trim(), headline: await p.locator('h1').innerText() };
  out.inline = await (async () => { const q = await open('?night=2025-03-09', 1440, 900); const t = (await q.locator('#names').innerText()).replace(/\s+/g, ' ').trim(); await shut(q); return t; })();
  await names.locator('button').first().tap(); await settle(p);
  out.namesOpen = { ...await screen(p), rows: await p.locator('#detail .tk').evaluateAll(all => all.map(b => [b.innerText.replace(/\s+/g, ' ').trim(), b.getBoundingClientRect().height])), heads: await p.locator('#detail h3').allInnerTexts() };
  await p.locator('#detail .dx').tap(); await settle(p);
  out.namesShut = await p.evaluate(() => [document.querySelector('#detail').hidden, document.activeElement.closest('#names') !== null]);
  await names.locator('button').first().tap(); await settle(p);
  const chosen = (await p.locator('#detail .tk .name').first().innerText()).trim();
  await p.locator('#detail .tk').first().tap(); await settle(p);
  out.namesTo = { chosen, shut: await p.evaluate(() => document.querySelector('#detail').hidden), chips: await p.locator('.chips').innerText(), step: await p.evaluate(() => !!(history.state && history.state.layer)) };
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
    return words(s.querySelector('h3')).top - Math.max(...[...s.querySelectorAll('.when strong,.sum strong')].map(e => words(e).bottom));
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
  out.record = await p.locator('button.tr-row').evaluateAll(all => all.map(r => {
    const wide = r.getBoundingClientRect(), name = r.querySelector('.name'), what = r.querySelector('.what').getBoundingClientRect(), fig = r.querySelector('.fig').getBoundingClientRect(), strip = r.querySelector('.tr-strip').getBoundingClientRect();
    return { wide: what.width / wide.width, cut: name.scrollHeight - name.clientHeight, order: fig.top >= what.bottom - 1 && strip.top >= fig.bottom - 1 };
  }));
  await shut(p);
  },

  models: async () => {
  // 6. Models: "a try" stays with its number
  let p = await open('models');
  out.tries = await p.evaluate(`(() => { const lines = ${lines}; return [...document.querySelectorAll('#md-jobs .md-facts span')].filter(s => /a try/.test(s.textContent) && !s.children.length).map(s => [s.textContent.trim(), lines(s)]); })()`);
  await shut(p);
  },

  slide: async () => {
  let p;
  // 7. a finger that slides along the bars reads them one after another, and the page does not think it a tap
  out.slide = {};
  for (const [name, path, box] of [['cost', 'cost', '#days .bars'], ['session', 'sessions?session=big', '#grow .bars'], ['health', 'health', '#peaks .bars'], ['trends', weeks + 'trends', '#per .bars']]) {
    p = await open(path);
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

  steps: async () => {
  // the calls of one session: the words over the whole width
  let p = await open('sessions?session=big');
  out.steps = await p.locator('#steps li').evaluateAll(all => all.map(li => { const w = li.querySelector('div').getBoundingClientRect(), n = li.querySelector('strong').getBoundingClientRect(), r = document.createRange(), first = li.querySelector('p'); r.selectNodeContents(first); return [w.width / li.getBoundingClientRect().width, n.left - Math.max(...[...r.getClientRects()].map(q => q.right)), Math.abs(n.top - w.top) < 8]; }));
  await shut(p);
  },

  weekly: async () => {
  let p;
  // seven days or fewer: each is named, and no name runs into the next
  p = await open('cost', 360, 800, ['**/cost.json*', g => ({ ...g, now: new Date(Date.parse(g.hours[0].slice(0, 10) + 'T12:00:00Z') + 6 * 864e5).toISOString() })]);
  out.named = await p.locator('#days .each span').evaluateAll(all => { const at = all.map(e => { const r = document.createRange(); r.selectNodeContents(e); return r.getBoundingClientRect(); }); return [all.length, Math.min(...at.slice(1).map((q, i) => q.left - at[i].right))]; });
  await shut(p);
  // Cost over more days than a phone can show goes by the week there, and by the day on a computer
  for (const [w, h] of [[360, 800], [1440, 900]]) {
    p = await open('cost', w, h, ['**/cost.json*', g => ({ ...g, now: new Date(Date.parse(g.hours[0].slice(0, 10) + 'T12:00:00Z') + 47 * 864e5).toISOString() })]);
    out['weekly' + w] = await p.evaluate(`(() => { const lines = ${lines}; return { title: document.querySelector('#days h2').innerText, n: document.querySelector('#days .bars').children.length}; })()`);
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
        rows = [name for name, _ in opened["rows"]]
        self.assertEqual(got["say"].split(" ")[0], str(len(rows)))                    # it says how many there are
        self.assertGreaterEqual(len(rows), 3)
        for name in rows:                                                             # the same tasks as a computer lists
            self.assertIn(name.split(" ")[0], self.got["inline"])
        self.assertTrue(all(tall >= 44 for _, tall in opened["rows"]))
        self.assertTrue(set(opened["heads"]) <= {"Finished", "Not finished"} and opened["heads"])
        self.assertTrue(opened["open"] and opened["held"])

    def test_a_task_in_the_sheet_shows_only_its_sessions_and_the_way_back_works(self):
        self.assertEqual(self.got["namesShut"], [True, True])
        to = self.got["namesTo"]
        self.assertTrue(to["shut"])
        self.assertIn(to["chosen"], to["chips"])
        self.assertFalse(to["step"])                                                  # no step of the sheet is left for Back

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

    def test_many_days_of_cost_go_by_the_week_on_a_phone_alone(self):
        self.assertEqual(self.got["weekly360"]["title"], "Week by week")
        self.assertLessEqual(self.got["weekly360"]["n"], 8)
        self.assertEqual(self.got["named"][0], 7)
        self.assertGreaterEqual(self.got["named"][1], 4)
        self.assertEqual((self.got["weekly1440"]["title"], self.got["weekly1440"]["n"]), ("Day by day", 48))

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
