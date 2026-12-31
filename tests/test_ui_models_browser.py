"""The Models page driven in a browser (SCR-13): every mark in its place, both measures, the tasks of each job, one task, a phone, nothing compared, nothing to read.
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
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "ui"), str(ROOT / "tests")]

import models  # noqa: E402
import server  # noqa: E402
from test_ui_browser import MODULES, playwright_here  # noqa: E402
from test_ui_models import CARDS, WHY, Compared  # noqa: E402

SCRIPT = r"""
const { chromium } = require('playwright');
const [base, bare, empty] = process.argv.slice(1), out = {}, errors = [];
(async () => {
  const browser = await chromium.launch({ args: ['--disable-3d-apis'] });
  const ready = async p => { await p.waitForTimeout(80); await p.waitForSelector('#page[aria-busy=false]', { state: 'attached' }); };
  const open = async (path, width = 1440, height = 900, answer) => {
    const c = await browser.newContext({ viewport: { width, height }, isMobile: width < 1000, hasTouch: width < 1000, serviceWorkers: 'block' });
    const p = await c.newPage();
    p.setDefaultTimeout(8000);
    p.on('pageerror', e => errors.push(String(e)));
    p.on('console', m => m.type() === 'error' && !/outfit|503/.test(m.location().url + m.text()) && errors.push(m.text()));
    if (answer) await p.route('**/models.json*', r => r.fulfill(answer));
    await p.goto(path.startsWith('http') ? path : base + path);
    await ready(p);
    return p;
  };
  const text = async (p, s) => (await p.locator(s).first().innerText()).replace(/\s+/g, ' ').trim();
  const texts = (p, s) => p.locator(s).evaluateAll(all => all.map(e => e.innerText.replace(/\s+/g, ' ').trim()));
  const at = p => p.url().slice(base.length);
  const places = (p, rows, marks) => p.locator(rows).evaluateAll((all, marks) => all.map(e => { const plot = e.querySelector('.md-plot'), b = plot.getBoundingClientRect();
    return [...plot.querySelectorAll(marks)].map(m => { const r = m.getBoundingClientRect(); return [(r.left - b.left) / b.width, (r.right - b.left) / b.width]; }); }), marks);
  const model = (p, what) => p.evaluate(async what => ModelLogic.view(await (await fetch('models.json')).json(), what), what);

  // 1. a computer
  let p = await open('models');
  out.head = [await text(p, 'h1'), await text(p, '#sub'), await p.title(), await text(p, '.pl.on'), await p.locator('#bar').isVisible()];
  out.model = await model(p, 'units');
  const row = '#md-jobs .md-row:not(.md-axis)';
  out.folded = { rows: (await texts(p, row)).map(t => t.replace(/\u2060/g, '')), heads: await texts(p, '#md-jobs .fold'), more: await texts(p, '#md-more .fold'), axis: await p.locator('#md-jobs .md-axis').count(), ticks: await places(p, row, '.tick'), tasks: await p.locator('.md-task').count(), words: await p.evaluate(() => document.querySelector('#main').innerText.trim().split(/\s+/).length) };
  for (const j of ['plan', 'build', 'review']) await p.locator(`[data-k="job:${j}"]`).click();
  for (const k of ['sure', 'grades', 'money', 'counted']) await p.locator(`[data-k=${k}]`).click();
  out.drawn = { rows: await texts(p, row), bands: await places(p, row, '.band'), ticks: await places(p, row, '.tick'), lines: await places(p, row, 'u'), axis: await places(p, '#md-jobs .md-row.md-axis', 'span') };
  out.oneScale = await p.locator('#md-jobs .md-row.md-axis').count();
  out.straight = await p.locator('#md-jobs u').evaluateAll(all => [...new Set(all.map(e => Math.round(e.getBoundingClientRect().left)))].length);
  out.colours = await p.locator('#md-jobs .md-plot .band').evaluateAll(all => [...new Set(all.map(e => e.style.background))]);
  await p.locator('[data-k="job:plan"]').click(); await p.locator('[data-k="job:review"]').click();
  const tries = '.md-task .md-try';
  out.tries = { places: await places(p, tries, '.try'), marks: await p.locator(tries).evaluateAll(all => all.map(e => [...e.querySelectorAll('.try')].map(t => t.className.slice(4) + (getComputedStyle(t, '::before').backgroundColor === 'rgb(210, 51, 76)' ? '✕' : '')))), names: await texts(p, '.md-task .md-head'), html: await p.locator('.md-task b b').count(),
    said: await p.locator(tries + ' .md-plot').first().getAttribute('aria-label') };
  out.sure = out.grades = out.money = await text(p, '#md-more');

  // 2. the other measure and another job, the focus stays
  await p.locator('[data-k="Measure:hours"]').click();
  out.hours = [await text(p, 'h1'), await text(p, row + '.base .fig'), await text(p, '.md-try.md-axis'), await p.evaluate(() => document.activeElement.dataset.k)];
  await p.locator('[data-k="job:build"]').click(); await p.locator('[data-k="job:review"]').click();
  out.review = [(await texts(p, '.md-task .name'))[0], await p.locator('#md-jobs .cross').count(), await p.evaluate(() => document.activeElement.dataset.k)];
  await p.locator('[data-k="job:review"]').click(); await p.locator('[data-k="job:build"]').click();
  await p.locator('[data-k="Measure:units"]').click();

  // 3. one task, its address, shut and back; Back from another page brings the choice again
  await p.locator('[data-k="task:build-3"]').click();
  out.task = [at(p), await text(p, '#detail'), await p.evaluate(() => document.activeElement.className)];
  out.pic = [await p.locator('#detail .md-pic .md-try:not(.md-axis)').count(), await p.locator('#detail .md-pic .try').count()];
  for (const k of ['opus', 'haiku', 'why']) { await p.locator(`[data-k="part:${k}"]`).click(); out.task[1] += ' ' + await text(p, '#detail .sbody'); }
  await p.locator('[data-k="part:opus"]').click();
  await p.keyboard.press('ArrowRight'); await p.waitForTimeout(80);
  out.next = [at(p), await text(p, '#detail h2'), await p.locator('[data-k="part:opus"]').getAttribute('aria-expanded'), await text(p, '#detail .place')];
  await p.keyboard.press('ArrowLeft'); await p.waitForTimeout(80);
  await p.keyboard.press('Escape'); await p.waitForTimeout(100);
  out.shut = [at(p), await p.locator('#detail').isHidden(), await p.evaluate(() => document.activeElement.dataset.k)];
  await p.locator('[data-k="job:plan"]').click();
  await p.locator('[data-k="to:estimate"]').click(); await ready(p);
  out.on = at(p);
  await p.goBack(); await ready(p);
  out.kept = [at(p), await p.locator('[data-k="job:plan"]').getAttribute('aria-expanded')];
  await p.context().close();
  p = await open('models?task=build-5');
  out.direct = await text(p, '#detail h2');
  await p.context().close();
  p = await open('models?task=no-1');
  out.unknown = await text(p, '#detail');
  await p.context().close();

  // 4. a phone: the bar under its model, the whole width; the sheet goes with Back
  for (const width of [390, 360]) {
    p = await open('models', width, 800);
    (out.wide = out.wide || []).push(await p.evaluate(() => document.documentElement.scrollWidth - innerWidth));
    (out.under = out.under || []).push(await p.evaluate(() => { const r = document.querySelector('.md-row.more'), a = r.querySelector('.what').getBoundingClientRect(), s = r.querySelector('.md-plot').getBoundingClientRect(); return s.top >= a.bottom - 1 && s.width > r.getBoundingClientRect().width - 4; }));
    (out.scales = out.scales || []).push(await p.locator('#md-jobs .md-axis').evaluateAll(all => all.filter(e => e.offsetHeight).length));
    if (width === 390) {
      await p.locator('[data-k="job:build"]').tap();
      await p.locator('[data-k="task:build-1"]').tap();
      out.sheet = [at(p), await p.locator('#detail').isVisible(), await p.evaluate(() => { const d = document.querySelector('#detail'); return d.scrollWidth - d.clientWidth; })];
      await p.goBack(); await p.waitForTimeout(100);
      out.back = [at(p), await p.locator('#detail').isHidden()];
    }
    await p.context().close();
  }

  // 5. tries without factors, none at all, and what cannot be read
  p = await open(bare + 'models');
  out.bare = [await text(p, 'h1'), await p.locator('#md-jobs .band').count(), await p.locator('#md-jobs u').count(), await p.locator('#md-jobs .md-axis').count(), await p.locator('#md-jobs .md-row').count(), await p.locator('[data-k=sure]').count()];
  await p.context().close();
  p = await open(empty + 'models');
  out.empty = [await text(p, 'h1'), await text(p, '#page')];
  await p.context().close();
  p = await open('models', 1440, 900, { status: 503, contentType: 'application/json', body: '{"error":"The estimator’s data cannot be read."}' });
  out.broken = [await text(p, 'h1'), await text(p, '#stale p')];
  await browser.close();
  process.stdout.write(JSON.stringify({ ...out, errors }));
})().catch(e => { console.error(e); process.exit(1); });
"""


@unittest.skipUnless(playwright_here(), "Playwright is not installed")
class Driven(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp, mock.patch.object(models, "CARDS", CARDS):
            made = []
            for name, how in (("full", {}), ("bare", {"factors": False}), ("empty", {"tables": False})):
                folder = Path(tmp) / name
                folder.mkdir()
                made.append(server.make_server(0, db=Path(tmp) / "none.db", font=server.FONT, estimator=Compared(folder, **how).path))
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
        self.assertEqual(self.got["head"], ["Sonnet used more units than Opus only to review (1.3 times). Haiku used more to build (3.4 times) and to review (1.8 times), but fewer to plan (0.7 times).",
                                            "A first reading, not proof: 4 small tasks for each job, 3 tries by each model, on 9 and 10 March. Units count work, not price: in dollars Opus cost the most.", "Harness · Models", "Models", False])
        self.assertEqual(self.got["errors"], [])

    def test_every_bar_stands_where_its_figure_is_and_the_base_is_one_line(self):
        rows, drawn = [r for j in self.got["model"]["jobs"] for r in j["rows"]], self.got["drawn"]
        self.assertEqual((len(rows), len(drawn["rows"]), self.got["straight"]), (9, 9, 1))
        for r, bands, ticks, lines in zip(rows, drawn["bands"], drawn["ticks"], drawn["lines"], strict=True):
            self.assertAlmostEqual(sum(ticks[0]) / 2, r["at"], delta=.004)
            self.assertAlmostEqual(sum(lines[0]) / 2, self.got["model"]["scale"]["one"], delta=.004)
            if r["base"]:
                self.assertEqual(bands, [])
            else:
                self.assertAlmostEqual(bands[0][0], r["from"], delta=.004)
                self.assertAlmostEqual(bands[0][1], r["to"], delta=.004)
        for axis in drawn["axis"]:
            for tick, seen in zip(self.got["model"]["scale"]["ticks"], axis, strict=True):
                self.assertAlmostEqual(sum(seen) / 2, tick["at"], delta=.004)
        self.assertEqual(self.got["colours"], ["rgb(160, 139, 224)", "rgb(181, 118, 42)"])

    def test_a_row_says_how_many_passed_the_tokens_the_figure_and_what_it_means(self):
        self.assertEqual(self.got["drawn"]["rows"][3:6], ["Opus All 12 passed 404K tokens a try 0.33 units The others are set against it", "Sonnet All 12 passed 404K tokens a try 0.9 times 0.7 to 1.2 No clear difference",
                                                          "Haiku 9 of 12 passed 404K tokens a try 3.4 times 2.4 to 7.4 More units than Opus"])

    def test_a_job_is_a_picture_until_it_is_pressed(self):
        got = self.got["folded"]
        self.assertEqual(got["heads"], ["Planning Opus took 0.33 units", "Building Opus took 0.33 units", "Reviewing Opus took 0.33 units"])
        self.assertEqual((len(got["rows"]), got["tasks"]), (6, 0))
        self.assertEqual(got["rows"][3], "Haiku 9 of 12 passed, never the 5-point task 3.4 times More units than Opus")
        want = [r["at"] for j in self.got["model"]["jobs"] for r in j["rows"] if not r["base"]]
        for at, tick in zip(want, got["ticks"], strict=True):
            self.assertAlmostEqual(sum(tick[0]) / 2, at, delta=.004)
        self.assertEqual([m.split("?")[0].split(" Units")[0] for m in got["more"]][0], "How sure is this")
        self.assertEqual(len(got["more"]), 4)
        self.assertLess(got["words"], 260)

    def test_a_task_shows_every_try_at_once_and_the_arrows_stay_in_its_job(self):
        self.assertEqual(self.got["pic"], [3, 9])
        self.assertEqual(self.got["next"], ["models?task=build-5", "The build of a <b>part 5</b>", "true", "4 of 4"])

    def test_every_try_stands_at_its_value_and_wears_its_result(self):
        tasks, tries = self.got["model"]["jobs"][1]["tasks"], self.got["tries"]
        dots = [m["dots"] for r in tasks["rows"] for m in r["models"]]
        for want, seen, marks in zip(dots, tries["places"], tries["marks"], strict=True):
            for d, place, mark in zip(want, seen, marks, strict=True):
                self.assertAlmostEqual(sum(place) / 2, d["value"] / (tasks["top"] * 1.04), delta=.004)
                self.assertEqual(mark, d["state"] + ("✕" if d["state"] == "failed" else ""))
        self.assertEqual(tries["marks"][6:9], [["righted", "righted", "passed"], ["passed"] * 3, ["righted", "passed", "passed"]])
        self.assertEqual((tries["names"][0], tries["html"]), ("The build of a <b>part 1</b> 1 point", 0))
        self.assertEqual(tries["said"], "Opus: 0.11 units, passed; 0.12 units, passed; 0.13 units, passed")

    def test_the_panels_beside(self):
        self.assertIn("Building 7 to 8 over 96", self.got["sure"])
        self.assertIn("3 grades corrected later", self.got["grades"])
        self.assertIn("Sonnet, building 0.6 times 0.9 times", self.got["grades"])
        self.assertIn("Building $1.50 $0.61 $0.06", self.got["money"])

    def test_the_time_the_other_job_and_the_focus(self):
        head, first, axis, focus = self.got["hours"]
        self.assertTrue(head.startswith("By working time, "))
        self.assertEqual((first, focus), ("5 min The others are set against it", "Measure:hours"))
        self.assertRegex(axis, r"^0 2 min 4 min a try$")
        self.assertEqual(self.got["review"], ["The review of a <b>part 1</b>", 0, "job:review"])

    def test_one_task_its_address_and_the_way_back(self):
        at, text, focus = self.got["task"]
        self.assertEqual((at, focus), ("models?task=build-3", "dx"))
        for part in ("Building · 3 points · build-3", "Opus 5.6 3 of 3 passed · 0.36 units a try", "Try 1 Passed, grade corrected 0.33 units · 5 min · 404K tokens · 7 calls 2 of 34 tests failed", "0.90 units a try, 2.5 times Opus", WHY):
            self.assertIn(part, text)
        self.assertEqual(self.got["shut"], ["models", True, "task:build-3"])
        self.assertEqual((self.got["direct"], "no-1 is not among the tasks" in self.got["unknown"]), ("The build of a <b>part 5</b>", True))

    def test_back_from_another_page_brings_the_choice_again(self):
        self.assertEqual((self.got["on"], self.got["kept"]), ("estimate", ["models", "true"]))

    def test_on_a_phone_the_bar_lies_under_its_model_and_back_shuts_the_sheet(self):
        self.assertEqual((self.got["wide"], self.got["under"]), ([0, 0], [True, True]))
        self.assertEqual((self.got["scales"], self.got["oneScale"], self.got["folded"]["axis"]), ([3, 3], 3, 1))                    # each job its own scale on a phone and where it is unfolded; folded on a computer they share one
        self.assertEqual((self.got["sheet"], self.got["back"]), (["models?task=build-1", True, 0], ["models", True]))

    def test_tries_without_factors_none_at_all_and_nothing_to_read(self):
        self.assertEqual(self.got["bare"], ["The tries are in, but the models are not compared yet.", 0, 0, 0, 9, 0])
        self.assertEqual(self.got["empty"], ["No model has been compared yet.", "It fills once the same tasks have been done by more than one model."])
        self.assertEqual(self.got["broken"][0], "The models cannot be compared here.")
        self.assertIn("cannot be read", self.got["broken"][1])


if __name__ == "__main__":
    unittest.main()
