"""The Estimate page driven in a browser (SCR-12): the ranges as drawn, picking, a model never compared, a typed requirement, the address, a phone, and nothing to read.
An invented estimator folder, the real server, a stand-in for the model, headless Chromium. Skipped where Playwright is not installed.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "ui"), str(ROOT / "tests")]

import est_split  # noqa: E402
import server  # noqa: E402
from test_ui_browser import MODULES, playwright_here  # noqa: E402
from test_ui_estimate import STORIES, Box  # noqa: E402
from test_ui_points import Estimator  # noqa: E402
from test_ui_points_browser import full_points  # noqa: E402

LONG = "A <b>menu</b> in a/long/path/that/has/no/space/in/it/anywhere/at_all.py"


def full_estimate(folder: Path) -> Path:
    """The Points page's 73 tasks, eleven that wait in two lists, one with a name that has no space, prices, and no measured factor."""
    est = Estimator.__new__(Estimator)
    est.path, est.n, est.sizes = full_points(folder), 73, True
    box = Box(folder, est=est)
    box.state([{"id": f"WEB-{100 + i}", "title": LONG if i == 1 else f"The new part {i}", "status": "todo", "scope": "planned", "points": (1, 2, 3)[i % 3], "lane": "light"} for i in range(9)])
    box.tested("10 units, plain count")
    box.tested("10 units")
    return box.path


def slow_model(model, system, asked, read, tries):
    time.sleep(1.2)
    if "nothing usable" in asked:
        return None, {"units": .01}
    return est_split.stories_of(json.dumps(STORIES)), {"units": .01}


SCRIPT = r"""
const { chromium } = require('playwright');
const base = process.argv[1], out = {}, errors = [];
(async () => {
  const browser = await chromium.launch({ args: ['--disable-3d-apis'] });
  const ready = async p => { await p.waitForTimeout(80); await p.waitForSelector('#page[aria-busy=false]', { state: 'attached' }); };
  const settled = async p => { await p.waitForTimeout(170); await p.waitForFunction(() => !document.querySelector('.es > .was') && !/Working/.test(document.querySelector('h1').textContent)); };
  const open = async (path, width = 1440, height = 900, answer) => {
    const c = await browser.newContext({ viewport: { width, height }, isMobile: width < 1000, hasTouch: width < 1000, serviceWorkers: 'block' });
    const p = await c.newPage();
    p.setDefaultTimeout(8000);
    p.on('pageerror', e => errors.push(String(e)));
    p.on('console', m => m.type() === 'error' && !/outfit|503|404|400/.test(m.location().url + m.text()) && errors.push(m.text()));
    for (const [where, how] of Object.entries(answer || {})) await p.route(where, r => r.fulfill(how));
    await p.goto(base + path);
    await ready(p);
    return p;
  };
  const text = async (p, s) => (await p.locator(s).first().innerText()).replace(/\u2060/g, '').replace(/\s+/g, ' ').trim();
  const texts = (p, s) => p.locator(s).evaluateAll(all => all.map(e => e.innerText.replace(/\u2060/g, '').replace(/\s+/g, ' ').trim()));
  const at = p => p.url().slice(base.length);
  const model = (p, address) => p.evaluate(a => fetch(a).then(r => r.json()), address);

  // 1. a computer: everything that waits, and each mark in its place
  let p = await open('estimate');
  out.all = { at: at(p), h1: await text(p, 'h1'), sub: await text(p, '#sub'), title: await p.title(), menu: await text(p, '.pl.on'), figures: (await model(p, 'estimate.json')).total };
  out.drawn = await p.locator('.es-plot').evaluateAll(all => all.map(b => { const r = b.getBoundingClientRect(), of = s => { const q = b.querySelector(s).getBoundingClientRect(); return [(q.left - r.left) / r.width, (q.right - r.left) / r.width]; }; return { half: of('.half'), typ: of('.typ') }; }));
  out.bigs = await texts(p, '.es-range .big');
  out.folded = { rows: await texts(p, '.fold button'), open: await p.locator('.fold button[aria-expanded=true]').count(), picks: await p.locator('.es-row').count(), words: await p.evaluate(() => document.querySelector('#main').innerText.trim().split(/\s+/).length) };
  out.answer = await text(p, '#es-answer');
  await p.locator('[data-k=jobs]').click(); await p.locator('[data-k=trust]').click(); await p.locator('[data-k=how]').click(); await p.locator('[data-k=money]').click();
  out.focus = await p.evaluate(() => document.activeElement.dataset.k);
  out.how = await text(p, '[data-k=how] >> xpath=../following-sibling::div[1]');
  await p.locator('[data-k="group:state"]').click(); await p.locator('[data-k="group:screens"]').click();
  out.jobs = await texts(p, '.es-list li .fig');
  out.rows = await p.locator('.es-row').count();
  out.html = await p.locator('.es-row .name b').count();
  out.order = await p.evaluate(() => ['#es-pick', '#es-answer', '#es-more'].map(s => { const b = document.querySelector(s).getBoundingClientRect(); return [Math.round(b.left), Math.round(b.top)]; }));
  out.money = (await text(p, '#es-more')).slice(-150);
  await p.locator('[data-k="to:models"]').click(); await ready(p); await p.goBack(); await ready(p); await settled(p);
  out.brought = await p.locator('.fold button[aria-expanded=true]').evaluateAll(all => all.map(b => b.dataset.k));

  // 2. picking: one off, a whole list off, the keyboard, a new load
  await p.locator('[data-k="more:state"]').click();
  out.more = await p.locator('.es-row').count();
  await p.locator('[data-k="pick:WEB-100"]').click(); await settled(p);
  out.off = [at(p), await text(p, 'h1'), await p.locator('[data-k="pick:WEB-100"]').getAttribute('aria-checked'), await p.evaluate(() => document.activeElement.dataset.k), (await model(p, 'estimate.json?' + at(p).split('?')[1])).total.units.mid];
  await p.locator('[data-k="more:state"]').click();                       // "Show fewer"
  out.fewer = [await p.locator('.es-row').count(), await text(p, '[data-k="more:state"]')];
  await p.locator('[data-k="more:state"]').click();
  await p.locator('[data-k="all:screens"]').click(); await settled(p);
  await p.locator('[data-k="every"]').click(); await settled(p);
  out.none = [at(p), await text(p, 'h1'), await p.locator('#es-answer').count()];
  await p.locator('[data-k="pick:WEB-101"]').focus();
  await p.keyboard.press('Space'); await settled(p);
  out.one = [at(p), await text(p, 'h1')];
  await p.reload(); await ready(p);
  out.reload = [at(p), await text(p, 'h1')];
  await p.goto(base + 'estimate?stories=WEB-108'); await ready(p);            // the last of its list
  out.last = [await p.locator('[data-k="pick:WEB-108"]').getAttribute('aria-checked'), await text(p, '[data-k="more:state"]'), await text(p, '#es-pick .ph')];
  await p.locator('[data-k="pick:WEB-108"]').click(); await settled(p);
  out.stays = await p.locator('[data-k="pick:WEB-108"]').getAttribute('aria-checked');
  await p.locator('[data-k="pick:WEB-108"]').click(); await settled(p);
  await p.locator('[data-k="Of:typed"]').click(); await p.locator('[data-k="Of:waits"]').click(); await settled(p);
  out.tabs = at(p);
  await p.locator('a.pl[data-page=estimate]').click(); await ready(p); await settled(p);
  out.home = [at(p), await text(p, 'h1')];
  // several quick taps are one question, and the last one counts
  let asked = 0; p.on('request', r => { if (/estimate\.json/.test(r.url())) asked++; });
  await p.locator('[data-k="group:state"]').click();
  for (const id of ['WEB-100', 'WEB-101', 'WEB-102', 'WEB-103']) await p.locator(`[data-k="pick:${id}"]`).click();
  await settled(p);
  out.quick = [asked, await text(p, 'h1')];

  // 3. a model for a job: never compared, so not measured; back again
  await p.goto(base + 'estimate'); await ready(p);
  out.shutAgain = await p.locator('[data-k="model:build"]').count();
  await p.locator('[data-k=jobs]').click();
  await p.locator('[data-k="model:build"]').focus(); await p.locator('[data-k="model:build"]').selectOption('claude-opus-5-6'); await settled(p);
  out.model = { at: at(p), h1: await text(p, 'h1'), sub: await text(p, '#sub'), row: await text(p, '.es-list li.unsure'), heads: await texts(p, '#es-answer h2'), every: await p.locator('[data-k="model:every"]').inputValue(), focus: await p.evaluate(() => document.activeElement.dataset.k) };
  await p.locator('[data-k="model:every"]').selectOption(''); await settled(p);
  out.unmodel = [at(p), await p.locator('.es-list li.unsure').count()];
  await p.goto(base + 'estimate?model=build:claude-opus-5-6'); await ready(p);
  out.modelOpen = [await p.locator('.es-list li.unsure').count(), await text(p, '[data-k=jobs]')];
  await p.goto(base + 'estimate'); await ready(p);

  // 4. what is typed: too short, split, a part left out, a new load, other words, no answer
  await p.locator('[data-k="Of:typed"]').click();
  out.typed = [at(p), await text(p, 'h1')];
  await p.fill('.es-field', 'Bread'); await p.locator('.es-go').click();
  out.short = await text(p, '.es-trouble');
  await p.fill('.es-field', 'Sell bread <i>online</i>, please.'); await p.locator('.es-go').click();
  await p.waitForFunction(() => /Splitting/.test(document.querySelector('h1').textContent));
  out.running = [await p.locator('.es-go').isDisabled(), await p.locator('.es-field').isDisabled()];
  await p.waitForSelector('[data-k="part:3"]'); await settled(p);
  out.split = { at: at(p), h1: await text(p, 'h1'), quote: await text(p, '.es-words'), rows: await texts(p, '.es-row'), trust: await (async () => { await p.locator('[data-k=trust]').click(); return text(p, '#es-more'); })(), own: (await model(p, 'estimate.json?planned=3')).total.units };
  out.ends = await p.locator('.es-track').evaluateAll(all => all.map(t => { const r = t.getBoundingClientRect(); return [...t.querySelectorAll('.es-ends span')].map(s => { const q = s.getBoundingClientRect(); return q.left >= r.left - 1 && q.right <= r.right + 1; }); }));
  await p.locator('[data-k="part:2"]').click(); await settled(p);
  out.part = [at(p).replace(/split=\w+/, 'split=ID'), await text(p, 'h1')];
  await p.reload(); await ready(p); await settled(p);
  await p.locator('[data-k="Of:waits"]').click(); await settled(p); await p.locator('[data-k="Of:typed"]').click(); await settled(p);
  out.partAgain = [await text(p, 'h1'), await p.locator('[data-k="part:2"]').getAttribute('aria-checked')];
  await p.locator('a.pl[data-page=points]').click(); await ready(p); await p.goBack(); await ready(p); await settled(p);
  out.back = await text(p, 'h1');
  out.held = await p.evaluate(async () => {                                 // words selected, then the page is drawn anew under them
    document.querySelector('[data-k="again"]').click();
    const old = document.activeElement; old.setSelectionRange(5, 10);
    for (let i = 0; i < 100 && old.isConnected; i++) await new Promise(done => setTimeout(done, 20));
    const now = document.activeElement;
    return [old.isConnected, now.tagName, now.selectionStart, now.selectionEnd];
  });
  out.again = [at(p), await p.inputValue('.es-field'), await p.evaluate(() => document.activeElement.tagName)];
  await p.fill('.es-field', 'There is nothing usable in this.'); await p.locator('.es-go').click();
  await p.waitForSelector('.es-trouble');
  out.failed = [await text(p, 'h1'), await text(p, '.es-trouble'), await p.inputValue('.es-field')];
  await p.goto(base + 'estimate?new=1&split=nope'); await ready(p);
  out.gone = [at(p), await text(p, '.es-trouble')];
  await p.context().close();

  // 5. a phone: the answer first, and in sight while one picks
  p = await open('estimate', 390, 844);
  out.wide = await p.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  out.phoneOrder = await p.evaluate(() => ['#es-answer', '#es-pick', '#es-more'].map(s => Math.round(document.querySelector(s).getBoundingClientRect().top)));
  out.noSum = await p.locator('.es-sum').count();
  await p.locator('[data-k="group:state"]').tap();
  await p.locator('[data-k="pick:WEB-101"]').scrollIntoViewIfNeeded();
  await p.evaluate(() => scrollBy(0, 200)); await p.waitForTimeout(100);
  await p.locator('[data-k="pick:WEB-104"]').tap(); await settled(p);
  out.sum = await p.evaluate(() => { const b = document.querySelector('.es-sum').getBoundingClientRect(); return { text: document.querySelector('.es-sum').innerText.replace(/\s+/g, ' ').trim(), clear: document.querySelector('#foot').getBoundingClientRect().top - b.bottom, top: b.top }; });
  out.sumSame = await text(p, 'h1');
  await p.context().close();

  // 6. nothing waits; the figures cannot be read; too few stories
  const json = body => ({ contentType: 'application/json', body: JSON.stringify(body) });
  const q = await (await fetch(base + 'queue.json')).json();
  p = await open('estimate', 1440, 900, { '**/queue.json*': json({ ...q, queue: [], split: null }) });
  out.empty = [await text(p, 'h1'), await text(p, '#page')];
  await p.context().close();
  p = await open('estimate', 1440, 900, { '**/queue.json*': { status: 503, ...json({ error: 'The estimator’s data cannot be read.' }) } });
  out.broken = [await text(p, 'h1'), await text(p, '#stale p')];
  await p.context().close();
  p = await open('estimate', 1440, 900, { '**/queue.json*': json(q), '**/estimate.json*': { status: 503, ...json({ error: 'The estimate cannot be worked out.' }) } });
  await p.locator('[data-k="group:state"]').click();
  out.half = [await text(p, 'h1'), await text(p, '#stale p'), await p.locator('.es-row').count()];
  await p.context().close();
  p = await open('estimate', 1440, 900, { '**/queue.json*': json(q), '**/estimate.json*': json({ ids: ['WEB-100'], gone: [], count: 1, cannot: '9 finished stories: too few to say' }) });
  out.few = [await text(p, 'h1'), await text(p, '#sub')];
  await browser.close();
  process.stdout.write(JSON.stringify({ ...out, errors }));
})().catch(e => { console.error(e); process.exit(1); });
"""


@unittest.skipUnless(playwright_here(), "Playwright is not installed")
class Driven(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            httpd = server.make_server(0, db=Path(tmp) / "none.db", font=server.FONT, estimator=full_estimate(Path(tmp) / "est"), split_call=slow_model)
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            try:
                run = subprocess.run(["node", "-e", SCRIPT, f"http://127.0.0.1:{httpd.server_address[1]}/"], capture_output=True, text=True, timeout=180, env={**os.environ, "NODE_PATH": str(MODULES)})
            finally:
                httpd.shutdown()
                httpd.server_close()
        if run.returncode:
            raise AssertionError(run.stderr[-3000:])
        cls.got = json.loads(run.stdout)

    def test_it_opens_on_all_that_waits_and_nothing_went_wrong_in_the_browser(self):
        got = self.got["all"]
        self.assertRegex(got["h1"], r"^The 11 tasks not begun yet would take about \d+ units and \d+ hours of work\.$")
        self.assertRegex(got["sub"], r"^An estimate, not proven\. From 73 finished tasks, in the log as of 11 March, 08:30\.$")
        self.assertEqual((got["at"], got["title"], got["menu"], self.got["errors"]), ("estimate", "Harness · Estimate", "Estimate", []))
        self.assertIn(f"about {round(got['figures']['units']['mid'])} units", got["h1"])

    def test_every_mark_stands_where_its_figure_is(self):
        for measure, seen in zip(("units", "hours"), self.got["drawn"], strict=True):
            want = self.got["all"]["figures"][measure]
            top = want["up"] * 1.08
            self.assertAlmostEqual(seen["half"][0], want["low"] / top, delta=.005)
            self.assertAlmostEqual(seen["half"][1], want["up"] / top, delta=.005)
            self.assertAlmostEqual(sum(seen["typ"]) / 2, want["mid"] / top, delta=.005)

    def test_the_choice_stands_left_and_the_answer_right_and_dollars_come_last(self):
        pick, *rest = self.got["order"]
        self.assertTrue(all(pick[0] < x for x, _ in rest))
        self.assertEqual(pick[1], rest[0][1])
        self.assertEqual(sorted(y for _, y in rest), [y for _, y in rest])
        self.assertRegex(self.got["money"], r"In dollars About \$[\d,.]+\. Likely \$[\d,.]+ to \$[\d,.]+\. At API prices")

    def test_the_lists_are_short_at_first_and_text_is_text(self):
        self.assertEqual([r for r in self.got["folded"]["rows"] if "picked" in r], ["The plan All 9 tasks picked", "Screens All 2 tasks picked"])
        self.assertEqual((self.got["folded"]["open"], self.got["folded"]["picks"]), (0, 0))
        self.assertEqual((self.got["rows"], self.got["more"], self.got["html"]), (8, 11, 0))

    def test_the_answer_stands_alone_and_a_press_brings_the_rest(self):
        rows = [r for r in self.got["folded"]["rows"] if "picked" not in r]
        self.assertEqual([r.split("?")[0] for r in rows[:2]], ["How far can I trust it", "Which model does which job"])
        self.assertRegex(rows[0], r"Its test failed|Too few past runs")
        self.assertRegex(rows[3], r"^In dollars About \$[\d,.]+\.$")
        self.assertRegex(self.got["answer"], r"Units · 1 is as much as a million fresh input tokens .+ Working time · not the time until it is done ")
        self.assertRegex(self.got["answer"], r"Its test on past runs of \d+ tasks failed")
        self.assertLess(self.got["folded"]["words"], 250)
        self.assertEqual(self.got["focus"], "money")
        self.assertIn("1 unit costs as much as a million fresh input tokens.", self.got["how"])

    def test_back_brings_the_open_rows_and_a_new_visit_has_them_shut(self):
        self.assertEqual(self.got["brought"], ["group:state", "group:screens", "trust", "jobs", "how", "money"])
        self.assertEqual(self.got["shutAgain"], 0)

    def test_an_address_with_a_model_opens_the_jobs(self):
        n, said = self.got["modelOpen"]
        self.assertEqual(n, 1)
        self.assertIn("Opus 5.6 building. 1 job is not measured.", said)

    def test_a_story_taken_off_changes_the_answer_and_the_address_and_keeps_the_focus(self):
        at, head, checked, focus, mid = self.got["off"]
        self.assertTrue(at.startswith("estimate?stories=WEB-101,WEB-102"), at)
        self.assertIn(f"These 10 tasks would take about {round(mid)} units", head)
        self.assertEqual((checked, focus), ("false", "pick:WEB-100"))

    def test_none_one_and_a_new_load(self):
        self.assertEqual(self.got["none"], ["estimate?stories=none", "Pick the tasks you want an estimate of.", 0])
        self.assertEqual(self.got["one"][0], "estimate?stories=WEB-101")
        self.assertTrue(self.got["one"][1].startswith("“A <b>menu</b> in …” would take about "), self.got["one"])
        self.assertEqual(self.got["reload"], self.got["one"])
        self.assertEqual(self.got["home"], ["estimate", self.got["all"]["h1"]])

    def test_a_picked_story_is_in_sight_and_each_tab_keeps_its_choice(self):
        self.assertEqual(self.got["fewer"], [8, "Show the other 3, 3 picked"])
        self.assertEqual(self.got["last"], ["true", "Show the other 2", "What to estimate 1 of 11 Clear all"])
        self.assertEqual((self.got["stays"], self.got["tabs"]), ("false", "estimate?stories=WEB-108"))

    def test_quick_taps_are_one_question(self):
        self.assertLessEqual(self.got["quick"][0], 2)
        self.assertTrue(self.got["quick"][1].startswith("These 7 tasks"), self.got["quick"])

    def test_a_model_never_compared_reads_not_measured(self):
        got = self.got["model"]
        self.assertEqual((got["at"], got["every"], got["focus"]), ("estimate?model=build:claude-opus-5-6", "mixed", "model:build"))
        self.assertEqual(got["h1"], "What the 11 tasks not begun yet would take with Opus 5.6 building is not measured.")
        self.assertTrue(got["sub"].startswith("With the models of the past: about"), got["sub"])
        self.assertIn("Not measured", got["row"])
        self.assertEqual(got["heads"], ["What it would take with the models of the past"])
        self.assertEqual(self.got["unmodel"], ["estimate", 0])

    def test_a_requirement_is_typed_split_and_estimated(self):
        self.assertEqual(self.got["typed"], ["estimate?new=1", "Say what you want, and see what it would take."])
        self.assertEqual((self.got["short"], self.got["running"]), ("Say in a sentence or more what you want.", [True, True]))
        got = self.got["split"]
        self.assertRegex(got["h1"], r"^What you typed would take about [\d.]+ units and .* of work, as 3 planned tasks\.$")
        self.assertEqual((got["quote"], got["rows"]), ("Sell bread <i>online</i>, please.", [f"Part {i} It is built." for i in (1, 2, 3)]))
        self.assertIn("One planned task became 0.9 real ones in 14 past requirements", got["trust"])

    def test_the_ends_of_a_wide_range_stay_inside_their_panel(self):
        self.assertEqual(self.got["ends"], [[True, True], [True, True]])

    def test_a_planned_story_left_out_stays_out(self):
        at, head = self.got["part"]
        self.assertEqual(at, "estimate?new=1&split=ID&without=2")
        self.assertIn("as 2 planned tasks", head)
        self.assertEqual(self.got["partAgain"], [head, "false"])
        self.assertEqual(self.got["back"], head)

    def test_other_words_no_answer_and_a_split_that_is_gone(self):
        self.assertEqual(self.got["again"], ["estimate?new=1", "Sell bread <i>online</i>, please.", "TEXTAREA"])
        self.assertEqual(self.got["held"], [False, "TEXTAREA", 5, 10])
        self.assertEqual(self.got["failed"], ["The model gave no tasks that can be used.", "The model gave no tasks that can be used. Try again, or say it in other words.", "There is nothing usable in this."])
        self.assertEqual(self.got["gone"], ["estimate?new=1", "This split is no longer held. Split the requirement again."])

    def test_a_phone_has_the_answer_first_and_in_sight_while_one_picks(self):
        self.assertEqual((self.got["wide"], self.got["noSum"]), (0, 0))
        self.assertEqual(sorted(self.got["phoneOrder"]), self.got["phoneOrder"])
        got = self.got["sum"]
        self.assertTrue(got["clear"] >= 0 and got["top"] > 0, got)
        self.assertRegex(got["text"], r"^About \d+ units \([\d.]+ to \d+\) \d+ hours \([\d.]+ to \d+\)$")
        self.assertIn(got["text"].split(" units")[0].removeprefix("About ") + " units", self.got["sumSame"])

    def test_nothing_waits_nothing_can_be_read_and_too_few(self):
        self.assertEqual(self.got["empty"], ["Every task has begun, so there is nothing to estimate.", "What to estimate Every task has begun."])
        self.assertEqual(self.got["broken"], ["The estimate cannot be shown.", "The estimator’s data cannot be read."])
        self.assertEqual(self.got["half"], ["The estimate cannot be shown.", "The estimate cannot be worked out.", 6])
        self.assertEqual(self.got["few"], ["No estimate can be made.", "9 finished tasks: too few to say."])


if __name__ == "__main__":
    unittest.main()
