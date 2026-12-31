"""The Track record page driven in a browser (SCR-14): every mark in its place, both measures, where they landed, one story, the filter, a phone, nothing judged, nothing to read.
An invented estimator folder whose estimates est_record.py kept and closed, the real server, headless Chromium. Skipped where Playwright is not installed.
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
from test_ui_estimate import Box  # noqa: E402
from test_ui_estimate_browser import LONG, full_estimate  # noqa: E402
from test_ui_points import Estimator  # noqa: E402
from test_ui_track import CLOSED, finish, keep  # noqa: E402


def full_track(folder: Path, judged: bool = True) -> Path:
    """The Estimate page's folder, an estimate kept for its eleven that wait. Then four are finished (one far above its range, one below, two inside), one began, one left its list."""
    path = full_estimate(folder)
    box = Box.__new__(Box)
    box.folder, box.path, box.est = folder, path, Estimator.__new__(Estimator)
    box.est.path, box.est.n, box.est.sizes = path, 73, True
    with box.est.db() as db:
        db.execute("CREATE TABLE est6_runs(plain, size, measure, start, task, newest_known_end, use, real, base, low, mid, up)")
        db.executemany("INSERT INTO est6_runs VALUES(?, 10, 'units', 'x', 'y', 'z', NULL, ?, 1, 6, 10, 15)", [(plain, 4 + i / 8) for plain in (0, 1) for i in range(90)])
    keep(box)
    tasks = json.loads((folder / "repo" / "STATE.json").read_text())["tasks"]
    after = {"WEB-104": "in_progress", "WEB-105": "accepted"}
    if judged:
        with box.est.db() as db:
            middle = dict(db.execute("SELECT task, units_mid FROM est8_record"))
            hours = dict(db.execute("SELECT task, hours_mid FROM est8_record"))
        for task, times in (("WEB-100", 9), ("WEB-101", 1), ("WEB-102", .1), ("WEB-103", 1.5)):
            finish(box, task, middle[task] * times / .05, hours[task] * 1.2, jobs={"plan": middle[task] * 2, "build": middle[task] * (times * 20 - 2)})
            after[task] = "accepted"
        # a job's units are what its tokens weigh, so the parts add up
    box.state([{**t, "status": after.get(t["id"], t["status"])} for t in tasks])
    if judged:
        keep(box, CLOSED)
    return path


SCRIPT = r"""
const { chromium } = require('playwright');
const [base, early] = process.argv.slice(1), out = {}, errors = [];
(async () => {
  const browser = await chromium.launch({ args: ['--disable-3d-apis'] });
  const ready = async p => { await p.waitForTimeout(80); await p.waitForSelector('#page[aria-busy=false]', { state: 'attached' }); };
  const open = async (path, width = 1440, height = 900, answer) => {
    const c = await browser.newContext({ viewport: { width, height }, isMobile: width < 1000, hasTouch: width < 1000, serviceWorkers: 'block' });
    const p = await c.newPage();
    p.setDefaultTimeout(8000);
    p.on('pageerror', e => errors.push(String(e)));
    p.on('console', m => m.type() === 'error' && !/outfit|503/.test(m.location().url + m.text()) && errors.push(m.text()));
    if (answer) await p.route('**/record.json*', r => r.fulfill(answer));
    await p.goto(path.startsWith('http') ? path : base + path);
    await ready(p);
    return p;
  };
  const text = async (p, s) => (await p.locator(s).first().innerText()).replace(/\u2060/g, '').replace(/\s+/g, ' ').trim();
  const texts = (p, s) => p.locator(s).evaluateAll(all => all.map(e => e.innerText.replace(/\u2060/g, '').replace(/\s+/g, ' ').trim()));
  const at = p => p.url().slice(base.length);
  const marks = (p, s) => p.locator(s).evaluateAll(all => all.map(e => { const b = e.getBoundingClientRect(), of = q => { const m = e.querySelector(q), r = m && m.getBoundingClientRect(); return r && [(r.left - b.left) / b.width, (r.right - b.left) / b.width]; };
    return { band: of('.band'), mid: of('.mid'), dot: of('.dot'), edge: !!e.querySelector('.edge') }; }));

  // 1. a computer
  let p = await open('record');
  out.head = [await text(p, 'h1'), await text(p, '#sub'), await p.title(), await text(p, '.pl.on')];
  out.folded = { rows: await texts(p, '.fold button'), open: await p.locator('.fold button[aria-expanded=true]').count(), words: await p.evaluate(() => document.querySelector('#main').innerText.trim().split(/\s+/).length),
    dots: await p.locator('.tr-cloud .dot').count(), out: await p.locator('.tr-cloud .dot.out').count(), said: await p.locator('.tr-cloud').getAttribute('aria-label'), edge: await p.locator('.tr-cloud .dot.edge').count(), far: await texts(p, '.tr-cloud .far') };
  const cloud = await p.locator('.tr-cloud > .tr-plot').evaluate(b => { const r = b.getBoundingClientRect(), of = e => { const q = e.getBoundingClientRect(); return ((q.left + q.right) / 2 - r.left) / r.width; }; return { dots: [...b.querySelectorAll('.dot')].map(of), mid: of(b.querySelector('.mid')) }; });
  out.cloud = cloud;
  const all = async p => { for (let n; (n = await p.locator('#page .fold button[aria-expanded=false]').count());) await p.locator('#page .fold button[aria-expanded=false]').first().click(); };
  await all(p);
  out.dark = await p.locator('button.tr-row').evaluateAll(all => all.map(e => !!e.querySelector('.dot.out')));
  out.model = await p.evaluate(async () => { const d = await (await fetch('record.json')).json(), v = RecordLogic.view(d, {}, 'units'); return { top: v.top, rows: v.lands.flatMap(g => g.list).map(s => ({ id: s.id, ratio: s.ratio, from: s.from, to: s.to, landed: s.landed })) }; });
  out.drawn = await marks(p, 'button.tr-row .tr-plot');
  out.lines = await p.locator('button.tr-row .mid').evaluateAll(all => [...new Set(all.map(e => Math.round(e.getBoundingClientRect().left)))].length);
  out.rows = await texts(p, 'button.tr-row');
  out.html = await p.locator('.tr-row .name b').count();
  out.test = await texts(p, '#tr-more li');
  out.states = await p.locator('#tr-more li').evaluateAll(all => all.map(e => e.className));
  out.past = [await text(p, '#tr-more'), await p.locator('#tr-more .dot').count()];
  out.places = await p.evaluate(async () => { const r = RecordLogic.view(await (await fetch('record.json')).json(), {}, 'units').past, plot = document.querySelector('#tr-more .tr-strip .tr-plot'), b = plot.getBoundingClientRect(), of = e => { const q = e.getBoundingClientRect(); return [(q.left - b.left) / b.width, (q.right - b.left) / b.width]; };
    const at = x => (x - r.from) / (r.to - r.from), band = of(plot.querySelector('.band')); return { band: [band[0] - at(0), band[1] - at(2)], dots: Math.max(...[...plot.querySelectorAll('.dot')].map((d, i) => { const [a, z] = of(d); return Math.abs((a + z) / 2 - at(r.rows[0].places[i])); })) }; });
  out.groups = await texts(p, '#tr-open .fold');
  out.same = await texts(p, '#tr-open .fbody > .mut:has(a)');
  await p.locator('[data-k="d:why"]').click(); await ready(p);
  await p.locator('[data-k=trust]').click();
  out.why = [at(p), await text(p, '#es-more')];
  await p.locator('[data-k="to:record"]').click(); await ready(p);
  out.home = at(p);

  out.stubs = 0;

  // 2. where they landed, the hours, and the focus that stays
  out.fresh = await p.locator('.fold button[aria-expanded=true]').count();
  await p.locator('[data-k="land:under"]').click();
  out.under = [(await texts(p, 'button.tr-row')).length, await text(p, 'button.tr-row .name')];
  out.stays = [];
  for (const k of ['land:under', 'land:under', 'test', 'test', 'open:waits', 'open:waits']) { await p.locator(`[data-k="${k}"]`).click(); out.stays.push(await p.evaluate(() => document.activeElement.dataset.k)); }
  await p.locator('[data-k="Measure:hours"]').click(); await p.locator('#tr-list .fold button').first().click(); await p.locator('[data-k="Measure:hours"]').focus();
  out.hours = [await text(p, 'h1'), (await texts(p, 'button.tr-row')).length, await p.evaluate(() => document.activeElement.dataset.k)];
  await p.locator('[data-k="Measure:units"]').click();

  // 3. one story, its ways on and back
  await all(p);
  await p.locator('[data-k="story:WEB-100"]').click();
  out.story = [at(p), await text(p, '#detail'), await p.evaluate(() => document.activeElement.className)];
  await p.locator('[data-k="part:when"]').click(); out.story[1] += ' ' + await text(p, '#detail .sbody');
  await p.locator('[data-k="part:jobs"]').click();
  out.stubs = await p.locator('#detail .pt-jobs li').evaluateAll(all => all.filter(e => e.querySelector('b').textContent === 'none').map(e => e.querySelectorAll('.pt-meter i').length));
  out.big = await marks(p, '#detail .tr-plot');
  await p.locator('[data-k="d:cost"]').click(); await ready(p);
  out.cost = at(p);
  await p.goBack(); await ready(p);
  out.again = [at(p), await p.locator('#detail').isVisible()];
  out.partKept = [await p.locator('[data-k="part:jobs"]').getAttribute('aria-expanded'), await p.evaluate(() => document.activeElement.dataset.k)];
  await p.keyboard.press('Escape'); await p.waitForTimeout(100);
  out.shut = [at(p), await p.locator('#detail').isHidden()];
  out.stillOpen = await p.locator('.fold button[aria-expanded=false]').count();
  await p.locator('.tr-cell[data-k="story:WEB-106"]').click();
  out.waiting = await text(p, '#detail');
  out.place = await text(p, '#detail .place');
  await p.locator('[data-k="d:estimate"]').click(); await ready(p);
  out.anew = at(p);
  await p.context().close();

  // 4. the filter
  p = await open('record');
  await p.fill('.find', 'menu a/long'); await ready(p);
  out.found = await text(p, 'h1');
  await p.fill('.find', 'web-106'); await ready(p);
  out.none = [await text(p, 'h1'), await p.locator('#tr-past').count(), await p.locator('#tr-list').count()];
  await p.fill('.find', 'zzz'); await ready(p);
  out.nothing = [await text(p, 'h1'), await text(p, '#page .none')];
  await p.context().close();
  p = await open('record?story=NO-1');
  out.unknown = await text(p, '#detail');
  await p.context().close();

  // 5. a phone: the strip lies under its story, the sheet goes with Back
  for (const width of [390, 360]) {
    p = await open('record', width, 800);
    (out.wide = out.wide || []).push(await p.evaluate(() => document.documentElement.scrollWidth - innerWidth));
    await all(p);
    (out.under2 = out.under2 || []).push(await p.evaluate(() => { const r = document.querySelector('button.tr-row'), a = r.querySelector('.what').getBoundingClientRect(), s = r.querySelector('.tr-strip').getBoundingClientRect(); return s.top >= a.bottom - 1 && s.width > r.getBoundingClientRect().width - 30; }));
    if (width === 390) {
      await p.locator('[data-k="story:WEB-101"]').tap();
      out.sheet = [at(p), await p.locator('#detail').isVisible(), await p.evaluate(() => { const d = document.querySelector('#detail'); return d.scrollWidth - d.clientWidth; })];
      await p.goBack(); await p.waitForTimeout(100);
      out.back = [at(p), await p.locator('#detail').isHidden()];
    }
    await p.context().close();
  }

  // the filter's button when it leaves no judged story: to what is drawn
  p = await open('record', 390, 844);
  await p.locator('.pf').tap();
  await p.fill('.find', 'web-106');
  await p.locator('.fshow').tap(); await p.waitForTimeout(300);
  out.led = await p.evaluate(() => { const b = document.querySelector('#tr-open').getBoundingClientRect(); return b.top < innerHeight && b.bottom > 0; });
  await p.context().close();
  // a filter shows its finds, and only the rows that hold one
  p = await open('record');
  await p.fill('.find', 'web-101'); await ready(p);
  out.filtered = await p.locator('#tr-list .fold button').evaluateAll(all => all.map(b => [b.dataset.k, b.getAttribute('aria-expanded')]));
  await p.context().close();

  // 6. nothing judged yet: what past stories say stands first
  p = await open(early + 'record');
  out.early = [await text(p, 'h1'), await p.locator('#tr-past').count(), await p.locator('#tr-list').count(), await p.locator('#tr-past [data-k="Measure:hours"]').count(), (await texts(p, '#tr-open .fold'))];
  await p.locator('[data-k="Measure:hours"]').click();              // the hours were never tried here: the switch stays all the same
  out.stuck = await p.locator('[data-k="Measure:units"]').count();
  await p.context().close();

  // 7. it cannot be read, or holds nothing
  p = await open('record', 1440, 900, { status: 503, contentType: 'application/json', body: '{"error":"The estimator’s data cannot be read."}' });
  out.broken = [await text(p, 'h1'), await text(p, '#stale p'), await p.locator('#bar').isVisible()];
  await p.context().close();
  const line = { cases: 0, under: 0, tens: 0, tens_under: 0, lost: 0, ten: null };
  p = await open('record', 1440, 900, { contentType: 'application/json', body: JSON.stringify({ now: '2027-03-11T04:00:00Z', seen: 'x', filled_at: null, collected_at: null, cases: 10, ten: 10, method: 'x', use: null, under: .9, width: 1.5, kept: 0, stories: [], line: { units: line, hours: line }, past: [] }) });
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
            made = [server.make_server(0, db=Path(tmp) / "none.db", font=server.FONT, estimator=full_track(Path(tmp) / name, judged=name == "est")) for name in ("est", "early")]
            for httpd in made:
                threading.Thread(target=httpd.serve_forever, daemon=True).start()
            try:
                run = subprocess.run(["node", "-e", SCRIPT, *(f"http://127.0.0.1:{h.server_address[1]}/" for h in made)], capture_output=True, text=True, timeout=180, env={**os.environ, "NODE_PATH": str(MODULES)})
            finally:
                for httpd in made:
                    httpd.shutdown()
                    httpd.server_close()
        if run.returncode:
            raise AssertionError(run.stderr[-3000:])
        cls.got = json.loads(run.stdout)

    def test_it_answers_the_question_and_nothing_went_wrong_in_the_browser(self):
        head, sub, title, menu = self.got["head"]
        self.assertEqual(head, "Not yet: even ten tasks together have too wide a range to rely on.")
        self.assertTrue(sub.startswith("4 tasks are judged; the test takes at least 100. So far 2 used more than estimated, 1 less and 1 the same. Together they used"), sub)
        self.assertIn("From the log as of 11 March, 08:30. 1 more has finished or left its list since.", sub)
        self.assertEqual((title, menu), ("Harness · Track record", "Record"))
        self.assertEqual(self.got["errors"], [])

    def test_every_mark_stands_where_its_figure_is_and_the_middles_make_one_line(self):
        top = self.got["model"]["top"]
        self.assertEqual([r["id"] for r in self.got["model"]["rows"]], ["WEB-100", "WEB-102", "WEB-103", "WEB-101"])
        for row, seen in zip(self.got["model"]["rows"], self.got["drawn"], strict=True):
            self.assertAlmostEqual(seen["band"][0], row["from"] / top, delta=.005)
            self.assertAlmostEqual(seen["band"][1], row["to"] / top, delta=.005)
            self.assertAlmostEqual(sum(seen["mid"]) / 2, 1 / top, delta=.005)
            self.assertAlmostEqual(sum(seen["dot"]) / 2, min(1, row["ratio"] / top), delta=.005)
        self.assertEqual(([s["edge"] for s in self.got["drawn"]], self.got["lines"]), ([True, False, False, False], 1))

    def test_every_judged_task_is_a_dot_of_the_one_picture(self):
        got, cloud, top = self.got["folded"], self.got["cloud"], self.got["model"]["top"]
        self.assertEqual((got["dots"], got["out"]), (4, 2))
        self.assertTrue(got["said"].startswith("4 judged tasks, by what each used against its estimate. 2 of 4 landed inside their range"), got["said"])
        self.assertAlmostEqual(cloud["mid"], 1 / top, delta=.005)
        for at, row in zip(cloud["dots"], sorted(self.got["model"]["rows"], key=lambda r: r["ratio"]), strict=True):
            self.assertAlmostEqual(at, min(1, row["ratio"] / top), delta=.005)
        self.assertEqual((got["edge"], got["far"]), (1, ["up to 9.0 times"]))                       # nobody reads its place as its value
        self.assertLess(got["words"], 300)

    def test_dark_is_outside_the_range_in_the_rows_too(self):
        self.assertEqual(self.got["dark"], [r["landed"] != "inside" for r in self.got["model"]["rows"]])
        self.assertEqual(sum(self.got["dark"]), 2)

    def test_a_row_says_what_was_used_how_far_off_and_why(self):
        by = {r["id"]: t for r, t in zip(self.got["model"]["rows"], self.got["rows"], strict=True)}
        self.assertRegex(by["WEB-100"], r"^The new part 0 WEB-100 · 1 point .+ expected\. .+ 9\.0 times the .+ estimated$")
        self.assertRegex(by["WEB-102"], r"10% of the .+ estimated$")
        self.assertTrue(by["WEB-101"].endswith("as estimated"), by["WEB-101"])
        self.assertTrue(by["WEB-101"].startswith(LONG[:20]))
        self.assertEqual(self.got["html"], 0)

    def test_where_they_landed_are_rows_with_their_count(self):
        self.assertRegex(" | ".join(self.got["folded"]["rows"][:3]), r"^Above their range 9\.0 times the estimate 1 \| Below their range 10% of the estimate 1 \| Inside their range from .+ to 1\.5 times the estimate 2$")
        self.assertEqual((self.got["folded"]["open"], self.got["fresh"]), (0, 0))
        self.assertEqual(self.got["under"], [1, "The new part 2"])

    def test_a_press_on_a_row_keeps_the_keyboards_place(self):
        self.assertEqual(self.got["stays"], ["land:under", "land:under", "test", "test", "open:waits", "open:waits"])

    def test_the_hours_are_another_answer(self):
        head, rows, focus = self.got["hours"]
        self.assertEqual(head, "Too few to say: 4 tasks are judged; the test takes at least 100. So far all 4 took more than estimated.")
        self.assertEqual((rows, focus), (4, "Measure:hours"))

    def test_the_past_runs_stand_in_their_own_range(self):
        got = self.got["places"]
        self.assertTrue(max(map(abs, got["band"])) < .006 and got["dots"] < .006, got)

    def test_what_the_review_found(self):
        self.assertEqual(self.got["stubs"], [0, 0, 0])                     # checking, fixing, reviewing: nothing, so no bar
        self.assertTrue(self.got["led"])
        self.assertEqual(self.got["filtered"], [["land:inside", "true"]])

    def test_the_line_and_the_past(self):
        self.assertEqual(len(self.got["test"]), 2)
        self.assertIn("No group is full yet: 4 tasks are judged, and it takes 10 groups of ten.", self.got["test"][0])
        self.assertEqual(self.got["states"][0], "open")
        self.assertIn("Runs of 10 tasks Typically", self.got["past"][0])
        self.assertEqual(self.got["past"][1], 90)

    def test_what_is_not_judged_is_grouped(self):
        self.assertEqual(self.got["groups"], ["Finished or off its list 1", "Under way 1", "Waiting to begin 5"])

    def test_why_stories_of_every_size_have_one_estimate_and_the_way_there_and_back(self):
        self.assertEqual(self.got["same"], ["Every task counts the same for now, whatever its points: only the day of the estimate makes a difference. See why on the Estimate page"])
        address, said = self.got["why"]
        self.assertEqual((address, self.got["home"]), ("estimate", "record"))
        self.assertIn("With points only 4 could be tried so far; it takes 10. By lane only 4 could be tried so far; it takes 10.", said)
        self.assertIn("Tried on 10 March, on 38 finished tasks.", self.got["past"][0])

    def test_one_story_and_its_ways(self):
        address, text, focus = self.got["story"]
        self.assertEqual((address, focus), ("record?story=WEB-100", "dx"))
        self.assertEqual((self.got["partKept"], self.got["stillOpen"]), (["true", "d:cost"], 0))
        self.assertEqual(self.got["place"], "3 of 5")
        for said in ("Judged The new part 0", "9.0 times the", "That is above its range.", "Where it differed", "from 73 finished tasks", "See its sessions and tokens", "See its proof"):
            self.assertIn(said, text)
        self.assertEqual([m["edge"] for m in self.got["big"]], [True, False])
        self.assertEqual((self.got["cost"], self.got["again"], self.got["shut"]), ("cost?task=WEB-100", ["record?story=WEB-100", True], ["record", True]))

    def test_one_that_waits_shows_its_estimate_and_can_be_estimated_anew(self):
        self.assertIn("What is expected of each job", self.got["waiting"])
        self.assertIn("Not known yet", self.got["waiting"])
        self.assertEqual(self.got["anew"], "estimate?stories=WEB-106")

    def test_the_filter(self):
        self.assertRegex(self.got["found"], r"^WEB-101 used .+, as estimated\.$")
        self.assertRegex(self.got["none"][0], r"^WEB-106 is estimated at .+ and cannot be judged yet\.$")
        self.assertEqual(self.got["none"][1:], [1, 0])
        self.assertEqual(self.got["nothing"], ["Nothing matches. Loosen a filter to see the tasks again.", "No task fits what is chosen."])
        self.assertIn("No estimate was kept for NO-1.", self.got["unknown"])

    def test_a_phone(self):
        self.assertEqual((self.got["wide"], self.got["under2"]), ([0, 0], [True, True]))
        self.assertEqual((self.got["sheet"], self.got["back"]), (["record?story=WEB-101", True, 0], ["record", True]))

    def test_with_nothing_judged_the_past_stands_first(self):
        self.assertEqual(self.got["early"], ["Not yet: even ten tasks together have too wide a range to rely on.", 1, 0, 1, ["Finished or off its list 1", "Under way 1", "Waiting to begin 9"]])
        self.assertEqual(self.got["stuck"], 1)

    def test_data_that_cannot_be_read_or_is_empty_says_so(self):
        self.assertEqual(self.got["broken"], ["The track record cannot be shown.", "The estimator’s data cannot be read.", False])
        self.assertEqual(self.got["empty"], ["No estimate has been kept yet.", "It fills once a task that waits has an estimate.", False])


if __name__ == "__main__":
    unittest.main()
