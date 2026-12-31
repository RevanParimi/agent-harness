"""The Story points page driven in a browser (SCR-11): the dots as drawn, both measures, the list, one story, the filter, a phone, and nothing to read.
An invented estimator database, the real server, headless Chromium. Skipped where Playwright is not installed.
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
sys.path[:0] = [str(ROOT), str(ROOT / "ui"), str(ROOT / "tests")]

import server  # noqa: E402
from test_ui_browser import MODULES, playwright_here  # noqa: E402
from test_ui_points import Estimator  # noqa: E402

SPREAD = (.6, .8, .9, 1, 1, 1.1, 1.2, 1.5)


def full_points(folder: Path) -> Path:
    """73 stories: 1 point is small, 2 and 3 points took alike; two far out, one that took next to nothing, one of a rare size, one with no points."""
    folder.mkdir(exist_ok=True)
    est = Estimator(folder)
    for i in range(68):
        given, middle, hours = ((1, 10, 1), (2, 30, 2), (3, 32, 4))[i % 3]
        size = middle * SPREAD[i // 3 % 8]
        est.story(f"WEB-{i}", size, given, hours=hours * SPREAD[(i // 3 + 3) % 8], card=given, rated=[given, given if i % 2 else (2 if given == 1 else 3)],
                  title="A <b>menu</b> in a/long/path/that/has/no/space/in/it/anywhere/at_all.py" if i == 7 else None, model=f"claude-{'sonnet' if i % 4 == 0 else 'opus'}-5-6")
    est.story("API-90", 400, 3, hours=9, title="The large one", jobs={"plan": 10, "build": 90, "fix": 300}, points_now=5, risk="decision")
    est.story("API-91", 2, 3, hours=.2, jobs={"build": 2})
    est.story("API-93", 25, 1, title="A small one that grew", jobs={"build": 25})
    est.story("API-92", 70, 8)
    est.story("SCR-1", 70, None, track="screens")
    return est.path


SCRIPT = r"""
const { chromium } = require('playwright');
const base = process.argv[1], out = {}, errors = [];
(async () => {
  const browser = await chromium.launch({ args: ['--disable-3d-apis'] });
  const ready = async p => { await p.waitForTimeout(80); await p.waitForSelector('#page[aria-busy=false]', { state: 'attached' }); };
  const open = async (path, width = 1440, height = 900, answer) => {
    const c = await browser.newContext({ viewport: { width, height }, isMobile: width < 1000, hasTouch: width < 1000, serviceWorkers: 'block' });
    const p = await c.newPage();
    p.setDefaultTimeout(8000);
    p.on('pageerror', e => errors.push(String(e)));
    p.on('console', m => m.type() === 'error' && !/outfit|503/.test(m.location().url + m.text()) && errors.push(m.text()));
    if (answer) await p.route('**/points.json*', r => r.fulfill(answer));
    await p.goto(base + path);
    await ready(p);
    return p;
  };
  const text = async (p, s) => (await p.locator(s).first().innerText()).replace(/\u2060/g, '').replace(/\s+/g, ' ').trim();
  const texts = (p, s) => p.locator(s).evaluateAll(all => all.map(e => e.innerText.replace(/\u2060/g, '').replace(/\s+/g, ' ').trim()));
  const at = p => p.url().slice(base.length);
  const sides = p => p.evaluate(() => [...document.querySelectorAll('.pt-row')].map(r => {
    const b = r.querySelector('.pt-plot').getBoundingClientRect(), of = e => { const q = e.getBoundingClientRect(); return [(q.left - b.left) / b.width, (q.right - b.left) / b.width]; };
    return { half: of(r.querySelector('.half')), typ: of(r.querySelector('.typ')), dots: [...r.querySelectorAll('.dot')].map(d => { const [a, z] = of(d); return (a + z) / 2; }), more: (r.querySelector('.pt-more') || {}).textContent || '' };
  }));

  // 1. a computer: what it says, and every mark in its place
  let p = await open('points');
  const L = await p.evaluate(async () => { const d = await (await fetch('points.json')).json(), v = PointLogic.view(d, {}, 'tokens'); return { top: v.top, rows: v.rows.map(r => ({ low: r.low, high: r.high, typical: r.typical, dots: r.dots.map(d => d.value) })) }; });
  out.model = L;
  out.head = [await text(p, 'h1'), await text(p, '#sub'), await p.title(), await text(p, '.pl.on')];
  out.drawn = await sides(p);
  out.figs = await texts(p, '.pt-fig');
  out.pairs = await texts(p, '#pt-pairs li');
  out.fills = await p.locator('.pt-half i').evaluateAll(all => all.map(i => i.getBoundingClientRect().width / i.parentElement.getBoundingClientRect().width));
  out.foot = await text(p, '#pt-sizes .foot');
  out.list = await texts(p, '#pt-broke .tk');
  out.sides = await texts(p, '#pt-broke .seg button');
  out.why = await text(p, '#pt-broke .pt-why');
  out.better = [await text(p, '#pt-foretell'), await text(p, '#pt-rule')];

  // 2. a mouse on a dot names it, its click opens the story; the way back
  const dot = p.locator('.pt-row').nth(1).locator('.dot').last(), b = await dot.boundingBox();
  await p.mouse.move(b.x + b.width / 2, b.y + b.height / 2);
  out.tip = await text(p, '#tip');
  out.lit = await p.locator('.dot.on').count();
  const past = await p.locator('.pt-more').boundingBox();
  await p.mouse.move(past.x + 12, past.y + 8);
  out.past = await text(p, '#tip');
  await p.mouse.click(past.x + 12, past.y + 8);
  out.story = { at: await p.evaluate(root => location.href.slice(root.length), base), text: await text(p, '#detail'), focus: await p.evaluate(() => document.activeElement.className) };
  await p.keyboard.press('Escape');
  await p.waitForTimeout(100);
  out.shut = [at(p), await p.locator('#detail').isHidden()];
  await p.locator('[data-k="story:API-90"]').click();
  await p.locator('[data-k="d:cost"]').click(); await ready(p);
  out.cost = at(p);
  await p.goBack(); await ready(p);
  out.again = [at(p), await p.locator('#detail').isVisible()];
  await p.context().close();

  // 3. the hours, and the list of those that took less
  p = await open('points');
  await p.locator('[data-k="Measure:hours"]').click();
  out.hours = [await text(p, 'h1'), (await texts(p, '.pt-fig'))[1], await p.evaluate(() => document.activeElement.dataset.k)];
  await p.locator('[data-k="Measure:tokens"]').click();
  await p.locator('[data-k="List:under"]').click();
  out.under = await texts(p, '#pt-broke .tk');

  // 4. a size chosen from its row is the filter; a search; nothing
  await p.locator('[data-k="size:3"]').click();
  out.size = [await text(p, 'h1'), await p.locator('[data-k="size:3"]').getAttribute('aria-pressed'), (await texts(p, '.fbtn')).filter(Boolean)[0], await p.locator('.pt-row').count(), await text(p, '.pt-side')];
  await p.locator('[data-k="size:3"]').click();
  await p.fill('.find', 'menu a/long'); await ready(p);
  out.found = [await text(p, 'h1'), await p.locator('.pt-row').count(), await p.locator('#page b b, #page strong b').count()];
  out.offered = [await text(p, '#pt-sizes .told'), await p.locator('[data-k="open:dot"]').isVisible(), await text(p, '.pt-fig')];
  await p.locator('[data-k="List:over"]').click();
  await p.fill('.find', 'api-91'); await ready(p);
  out.turned = await texts(p, '#pt-broke .tk');
  await p.fill('.find', 'zzz'); await ready(p);
  out.nothing = [await text(p, 'h1'), await text(p, '#page')];
  await p.context().close();

  // 5. an address of one story, and of one that is not here
  p = await open('points?story=WEB-7');
  out.direct = [await text(p, '#detail h2'), await p.locator('#detail h2 b').count()];
  await p.context().close();
  p = await open('points?story=NO-1');
  out.unknown = await text(p, '#detail');
  await p.context().close();

  // 6. a phone: a tap names the dot and offers it, and its sheet goes with Back
  p = await open('points', 390, 844);
  out.wide = await p.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  await p.locator('.pt-row').nth(0).scrollIntoViewIfNeeded();
  const t = await p.locator('.pt-row').nth(0).locator('.dot').first().boundingBox();
  await p.touchscreen.tap(t.x + 4, t.y + 4);
  out.tap = [at(p), await text(p, '#pt-sizes .told'), await p.locator('[data-k="open:dot"]').isVisible()];
  out.reach = await p.evaluate(() => { const b = document.querySelector('[data-k="open:dot"]').getBoundingClientRect(), r = document.querySelector('.pt-row').getBoundingClientRect(); return { under: b.top - r.bottom, clear: document.querySelector('#foot').getBoundingClientRect().top - b.bottom }; });
  for (const y of [0, 260, 520]) {                 // wherever the last row stands on the screen
    await p.evaluate(y => { const r = document.querySelectorAll('.pt-row')[2]; scrollBy(0, r.getBoundingClientRect().top - y); }, y);
    const q = await p.locator('.pt-row').nth(2).locator('.dot').nth(3 + y / 130).boundingBox();
    await p.touchscreen.tap(q.x + 4, q.y + 4); await p.waitForTimeout(50);
    (out.seen = out.seen || []).push(await p.evaluate(() => { const b = document.querySelector('[data-k="open:dot"]').getBoundingClientRect(); return [document.querySelector('[data-k="open:dot"]').hidden, b.top, document.querySelector('#foot').getBoundingClientRect().top - b.bottom]; }));
  }
  await p.locator('[data-k="open:dot"]').tap();
  out.sheet = [at(p), await p.locator('#detail').isVisible()];
  await p.goBack(); await p.waitForTimeout(100);
  out.back = [at(p), await p.locator('#detail').isHidden()];
  await p.setViewportSize({ width: 360, height: 800 });
  out.lines = await p.locator('.pt-size .sub, .pt-fig .sub').evaluateAll(all => all.map(e => e.getClientRects().length));
  await p.context().close();

  // 7. it cannot be read, or holds nothing
  p = await open('points', 1440, 900, { status: 503, contentType: 'application/json', body: '{"error":"The estimator’s data cannot be read."}' });
  out.broken = [await text(p, 'h1'), await text(p, '#stale p'), await p.locator('#bar').isVisible()];
  await p.context().close();
  p = await open('points', 1440, 900, { contentType: 'application/json', body: JSON.stringify({ now: '2027-03-11T04:00:00Z', seen: 'x', filled_at: null, collected_at: null, stories: [], left: { late: 0, none: 0, steps: 0 }, foretell: { tokens: null, hours: null } }) });
  out.empty = [await text(p, 'h1'), await text(p, '#page'), await p.locator('#bar').isVisible()];
  await browser.close();
  process.stdout.write(JSON.stringify({ ...out, errors }));
})().catch(e => { console.error(e); process.exit(1); });
"""


@unittest.skipUnless(playwright_here(), "Playwright is not installed")
class Driven(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            httpd = server.make_server(0, db=Path(tmp) / "none.db", font=server.FONT, estimator=full_points(Path(tmp) / "est"))
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            try:
                run = subprocess.run(["node", "-e", SCRIPT, f"http://127.0.0.1:{httpd.server_address[1]}/"], capture_output=True, text=True, timeout=180, env={**os.environ, "NODE_PATH": str(MODULES)})
            finally:
                httpd.shutdown()
                httpd.server_close()
        if run.returncode:
            raise AssertionError(run.stderr[-3000:])
        cls.got = json.loads(run.stdout)

    def test_it_answers_the_question_and_nothing_went_wrong_in_the_browser(self):
        head, sub, title, menu = self.got["head"]
        self.assertEqual(head, "By tokens, our points only set 1-point tasks apart: 2 and 3 cannot be told from each other.")
        self.assertRegex(sub, r"^Of two tasks of different size, the larger took more tokens in \d\d of 100 pairs, and more working time in \d\d\. By chance it would be 50\. 72 finished tasks, from the log as of 11 March, 08:30\.$")
        self.assertEqual((title, menu), ("Harness · Points", "Points"))
        self.assertEqual(self.got["errors"], [])

    def test_every_mark_stands_where_its_figure_is(self):
        top = self.got["model"]["top"]
        for row, seen in zip(self.got["model"]["rows"], self.got["drawn"], strict=True):
            self.assertAlmostEqual(seen["half"][0], row["low"] / top, delta=.005)
            self.assertAlmostEqual(seen["half"][1], row["high"] / top, delta=.005)
            self.assertAlmostEqual(sum(seen["typ"]) / 2, row["typical"] / top, delta=.005)
            for x, value in zip(seen["dots"], row["dots"], strict=True):
                self.assertAlmostEqual(x, value / top, delta=.005)
        self.assertEqual([r["more"] for r in self.got["drawn"]], ["", "", "+1"])
        self.assertEqual(self.got["figs"], ["10.0M typical", "30.0M 3.0 times 1 point", "32.0M 3.2 times 1 point"])

    def test_the_pairs_and_their_bars(self):
        self.assertEqual([p.split()[0] + p.split()[2] for p in self.got["pairs"]], ["21", "32", "31"])
        self.assertTrue(self.got["pairs"][0].endswith("Clearly different") and self.got["pairs"][1].endswith("No clear difference"), self.got["pairs"])
        for said, width in zip(self.got["pairs"], self.got["fills"], strict=True):
            self.assertAlmostEqual(int(said.split(" of 100")[0].split()[-1]) / 100, width, delta=.01)

    def test_what_is_not_drawn_is_said(self):
        self.assertEqual(self.got["foot"], "Not drawn, as too few: 1 task of 8 points. Left out: 1 finished task that never had points.")

    def test_the_stories_that_broke_the_pattern_and_why(self):
        self.assertEqual(self.got["list"], ["The large one API-90 · 3 points Fixing took 300M, usually 6.4M. 400M 13 times the typical",
                                            "A small one that grew API-93 · 1 point Building took 25.0M, usually 5.0M. 25.0M 2.5 times the typical"])
        self.assertEqual(self.got["why"], "What went furthest past the usual: fixing in 1, building in 1.")
        self.assertEqual(self.got["sides"], ["Took far more (2)", "Took far less (1)"])
        self.assertEqual(self.got["under"], ["API-91 3 points Building took only 2.0M, usually 16.0M. 2.0M 6% of the typical"])

    def test_whether_they_help_and_the_written_rule(self):
        self.assertIn("Do they help to estimate? Knowing the points", self.got["better"][0])
        self.assertIn("Two models sized 68 tasks from the cards by one written rule", self.got["better"][1])

    def test_a_mouse_names_a_dot_and_past_the_edge_the_largest(self):
        self.assertRegex(self.got["tip"], r"^WEB-\d+ 45\.0M\. The work of WEB-\d+$")
        self.assertEqual((self.got["lit"], self.got["past"]), (1, "API-90 400M. The large one"))

    def test_one_story_opens_with_its_size_its_jobs_and_the_ways_on(self):
        got = self.got["story"]
        self.assertEqual((got["at"], got["focus"]), ("points?story=API-90", "dx"))
        for said in ("The large one", "Decision path · mostly Opus", "It took 400M, 13 times what is typical of its size.", "Its size was changed later: the plan now says 5 points.",
                     "Fixing 300M usually 6.4M", "Reviewing none usually 3.2M", "See its proof"):
            self.assertIn(said, got["text"])
        self.assertEqual(self.got["shut"], ["points", True])
        self.assertEqual((self.got["cost"], self.got["again"]), ("cost?task=API-90", ["points?story=API-90", True]))

    def test_the_hours_are_another_answer(self):
        head, fig, focus = self.got["hours"]
        self.assertEqual((head, fig, focus), ("By working time, our points mean something: each size took clearly more than the one below it.", "2.0 h 2.0 times 1 point", "Measure:hours"))

    def test_a_size_is_a_filter_and_the_other_sizes_stay(self):
        head, pressed, menu, rows, side = self.got["size"]
        self.assertTrue(head.startswith("A typical 3-point task took 32.0M tokens."), head)
        self.assertEqual((pressed, menu, rows), ("true", "3 points", 3))
        self.assertTrue(side.startswith("These two are always of all tasks."))

    def test_the_search_and_text_that_looks_like_html(self):
        self.assertEqual(self.got["found"], ["WEB-7 took 27.0M tokens, 90% of what is typical of 2 points.", 1, 0])
        self.assertTrue(self.got["offered"][0].startswith("WEB-7: 27.0M."), self.got["offered"])
        self.assertEqual(self.got["offered"][1:], [True, "27.0M the only one"])
        self.assertEqual([t.split()[0] for t in self.got["turned"]], ["API-91"])       # the list turns to the side that has it
        self.assertEqual(self.got["nothing"], ["Nothing matches. Loosen a filter to see the tasks again.", "No task fits what is chosen."])
        self.assertEqual(self.got["direct"], ["A <b>menu</b> in a/long/path/that/has/no/space/in/it/anywhere/at_all.py", 0])

    def test_a_story_that_is_not_here_is_said(self):
        self.assertIn("NO-1 is not among the finished tasks that had points before their work began.", self.got["unknown"])

    def test_a_phone_names_a_dot_and_offers_it(self):
        self.assertEqual(self.got["wide"], 0)
        self.assertEqual((self.got["tap"][0], self.got["tap"][2]), ("points", True))
        self.assertRegex(self.got["tap"][1], r"^WEB-\d+: 6\.0M\. The work of WEB-\d+$")
        self.assertTrue(0 <= self.got["reach"]["under"] < 90 and self.got["reach"]["clear"] >= 0, self.got["reach"])
        for hidden, top, clear in self.got["seen"]:                      # its name and the way there are never under the bar at the foot
            self.assertFalse(hidden)
            self.assertTrue(top >= 0 and clear >= 0, self.got["seen"])
        self.assertRegex(self.got["sheet"][0], r"^points\?story=WEB-\d+$")
        self.assertEqual((self.got["sheet"][1], self.got["back"]), (True, ["points", True]))
        self.assertEqual(set(self.got["lines"]), {1})                    # "48 stories" does not break in two on the smallest phone

    def test_data_that_cannot_be_read_or_is_empty_says_so(self):
        self.assertEqual(self.got["broken"], ["The points cannot be shown.", "The estimator’s data cannot be read.", False])
        self.assertEqual(self.got["empty"], ["No finished task has points yet.", "It fills once tasks with points have finished.", False])


if __name__ == "__main__":
    unittest.main()
