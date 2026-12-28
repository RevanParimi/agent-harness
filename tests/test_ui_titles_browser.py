"""Sessions, Cost, Decisions and Trends in a browser: a task by its title, its id small after it, whole on a phone, and there from the first drawing (SCR-15).
An invented plan and log, the real server, headless Chromium. Skipped where Playwright is not installed.
"""
from __future__ import annotations

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ui"))
sys.path.insert(0, str(ROOT / "tests"))

import night  # noqa: E402
import server  # noqa: E402
from test_ui_browser import MODULES, playwright_here  # noqa: E402
from test_ui_cost_browser import cost_log  # noqa: E402
from test_ui_plan import state, task  # noqa: E402

LONG = "The words that let an announcement change the menu are read more exactly than before, <b>also</b> on a phone that is not very wide at all"
SHORT = "The menu jumps"

SCRIPT = r"""
const { chromium } = require('playwright');
const base = process.argv[1], ids = JSON.parse(process.argv[2]), out = {}, errors = [];
(async () => {
  const browser = await chromium.launch({ args: ['--disable-3d-apis'] });
  const ready = async p => { await p.waitForTimeout(80); await p.waitForSelector('#page[aria-busy=false]', { state: 'attached' }); };
  const open = async (path, width) => {
    const c = await browser.newContext({ viewport: { width, height: 800 }, isMobile: width < 1000, hasTouch: width < 1000, serviceWorkers: 'block' }), p = await c.newPage();
    p.setDefaultTimeout(15000);
    p.on('pageerror', e => errors.push(String(e)));
    // what stood in the headline and the first row at each change of the page
    await p.addInitScript(() => { window.drawn = []; new MutationObserver(() => { const e = document.querySelector('#page [data-k^="open:"],#page [data-k^="task:"]'); if (e) { const t = document.querySelector('#page .id') ? 'title' : 'id'; if (drawn.at(-1) !== t) drawn.push(t); } }).observe(document, { subtree: true, childList: true }); });
    await p.goto(base + path);
    await ready(p);
    return p;
  };
  const text = async (p, s) => (await p.locator(s).first().innerText()).replace(/\s+/g, ' ').trim();
  const pair = (p, s) => p.locator(s).first().evaluate(e => { const id = e.querySelector('.id'), t = e.textContent.replace(/\s+/g, ' ').trim();
    return id ? [t.slice(0, t.length - id.textContent.trim().length).trim(), id.textContent.replace(/\s+/g, ' ').trim(), parseFloat(getComputedStyle(id).fontSize) >= 13 && parseFloat(getComputedStyle(id).fontSize) < parseFloat(getComputedStyle(e).fontSize)] : [t]; });
  // nothing sticks out sideways, and every title with its id is seen whole
  const whole = p => p.evaluate(() => [document.documentElement.scrollWidth <= innerWidth || [...document.querySelectorAll('body *')].filter(e => e.getBoundingClientRect().right > innerWidth + 1).slice(0, 4).map(e => e.tagName + '.' + e.className + ':' + e.textContent.slice(0, 40)), [...document.querySelectorAll('#page .id')].filter(e => e.offsetParent).every(e => {
    // in a place too narrow for it an id still stands on one line
    const unbroken = e => { Object.assign(e.style, { display: 'inline-block', width: '1em' }); const n = e.querySelector('.nb').getClientRects().length; e.style.display = e.style.width = ''; return n === 1; };
    const r = e.getBoundingClientRect(); let box = e.parentElement; const all = [];
    while (box && box.id !== 'page') { if (getComputedStyle(box).overflow !== 'visible') all.push(box); box = box.parentElement; }
    return r.width > 0 && r.right <= innerWidth && unbroken(e) && all.every(b => b.getBoundingClientRect().bottom + 1 >= r.bottom); })]);
  out.sizes = {};
  for (const width of [360, 1440]) {
    const got = out.sizes[width] = {};
    const see = async (name, path, row) => { const p = await open(path, width); got[name] = { row: await pair(p, row), whole: await whole(p), drawn: await p.evaluate(() => drawn), h1: await text(p, 'h1'), sub: await text(p, '#sub'), title: await p.title() }; return p; };
    const rows = async p => Promise.all([ids.short, ids.long].map(id => p.locator('#page').evaluate((e, id) => [...e.querySelectorAll('.id')].filter(x => x.textContent.includes(id)).length, id)));
    let p = await see('sessions', 'sessions', `[data-k="open:${ids.longRun}"]`);
    got.sessions.rows = await rows(p);
    if (width > 1000) { await p.locator(`#list .ses:has([data-k="open:${ids.longRun}"])`).hover(); got.sessions.line = await p.locator(`[data-k="open:${ids.longRun}"]`).evaluate(e => [e, e.querySelector('.tt'), e.querySelector('.id')].map(x => getComputedStyle(x).textDecorationLine)); }
    p = await see('one', 'sessions?session=' + ids.longRun, '#did .whole');
    await p.context().close();
    p = await see('oneShort', 'sessions?session=' + ids.shortRun, 'h1');
    got.oneShort.whole2 = await p.locator('#did .whole').count();
    got.oneShort.same = await text(p, '[data-k=same]');
    await p.locator('[data-k=same]').click(); await ready(p);
    got.listed = { h1: await text(p, 'h1'), sub: await text(p, '#sub') };
    if (width === 360) got.chip = [await text(p, '.chip'), await p.locator('.chip').first().getAttribute('aria-label'), await p.locator('.chip').first().evaluate(e => e.getBoundingClientRect().width < 300)];
    await p.context().close();
    p = await see('cost', 'cost', `#most [data-k="task:${ids.long}"]`);
    await p.locator('[data-k="List:sessions"]').click(); await ready(p);
    // the name has the row's whole width on a phone, and the figures stand in columns
    got.costRow = await p.locator('#most .part').evaluateAll(all => { const left = (e, s) => Math.round(e.querySelector(s).getBoundingClientRect().left);
      return [Math.min(...all.map(e => e.querySelector('.name').getBoundingClientRect().width / e.getBoundingClientRect().width)), new Set(all.map(e => left(e, '.share') + ' ' + left(e, '.usd'))).size]; });
    got.costSession = await pair(p, `#most [data-k="open:${ids.longRun}"] .name`);
    await p.context().close();
    p = await see('costOne', 'cost?task=' + ids.short, 'h1');
    got.costOne.same = await text(p, '#most [data-k=same]');
    await p.context().close();
    p = await see('decisions', 'decisions', `#took [data-k="open:now-${ids.long}"]`);
    got.decisions.asks = await p.locator('#waits .tk .sub').evaluateAll(all => all.map(e => e.textContent.replace(/\s+/g, ' ')));
    got.decisions.tasks = await p.locator('#by .part .name').evaluateAll(all => all.map(e => e.textContent.replace(/\s+/g, ' ')));
    await p.locator('#waits .tk').first().click(); await ready(p);
    got.decisions.read = await pair(p, '#detail .ask1 h3');
    await p.locator('#detail .dx').click(); await ready(p);
    const search = async q => { if (width === 360) await p.evaluate(() => { const f = document.querySelector('.find'); f.closest('.fsheet').classList.add('open'); }); await p.locator('.find').fill(q); await ready(p); };
    await search('menu JUMPS');
    got.decisions.found = [await text(p, 'h1'), await p.locator('#took .open mark').evaluateAll(all => all.slice(0, 2).map(e => e.textContent))];
    await p.context().close();
    p = await see('trends', 'trends?week=2025-02-24', `#ended [data-k="task:${ids.long}"] .name`);
    await p.context().close();
  }
  out.errors = errors;
  process.stdout.write(JSON.stringify(out));
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
"""


def titled_log(folder: Path) -> tuple[Path, Path, dict]:
    """The Cost page's log, its two tasks with a title each, the long one from the plan and the short one from the list of the harness's own screens; each with a recent question and a decision."""
    (folder / "harness" / "logs").mkdir(parents=True)
    path = cost_log(folder / "harness" / "logs")
    db = sqlite3.connect(path)
    runs = {}
    for ident, story in db.execute("SELECT id, story FROM summaries ORDER BY ts"):
        runs.setdefault(story, ident)
    short, long = sorted(runs)[:2]
    db.execute("UPDATE sessions SET context_peak = cache_read / 4")       # as large as its calls say, or a bar of what filled it is longer than its line
    asked = datetime.now(timezone.utc) - timedelta(hours=1)
    for n, story in enumerate((short, long)):
        db.execute("INSERT INTO summaries(id, ts, title, story, body) VALUES (?,?,?,?,?)", (f"now-{story}", night.stamp(asked + timedelta(minutes=n)), f"{story} · implement · light · done", story,
                   "**Decisions I took**\n- Blue: it is calm.\n\n**Needs you**\n- Blue or green?\n"))
    db.commit()
    db.close()
    plan = folder / "STATE.json"
    plan.write_text(json.dumps(state(task(long, "done", title=LONG))))
    (folder / "harness-ui").mkdir()
    (folder / "harness-ui" / "TASKS.md").write_text(f"| ID | Name | Task | Status |\n|---|---|---|---|\n| {short} | {SHORT} | Build it | done |\n")
    return path, plan, {"short": short, "long": long, "shortRun": runs[short], "longRun": runs[long]}


@unittest.skipUnless(playwright_here(), "node with Playwright is not installed")
class Titles(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        path, plan, cls.ids = titled_log(Path(tmp.name))
        httpd = server.make_server(0, db=path, font=server.FONT, plan_file=plan)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            run = subprocess.run(["node", "-e", SCRIPT, f"http://127.0.0.1:{httpd.server_address[1]}/", json.dumps(cls.ids)], capture_output=True, text=True, timeout=200,
                                 env={**os.environ, "NODE_PATH": str(MODULES)})
        finally:
            httpd.shutdown()
            httpd.server_close()
        if run.returncode:
            raise AssertionError(run.stderr[-2500:])
        cls.got = json.loads(run.stdout)

    def each(self):
        for width, got in self.got["sizes"].items():
            self.width = width
            yield got

    def test_a_row_says_the_title_whole_and_the_id_small_after_it(self):
        for got in self.each():
            for page in ("sessions", "cost", "decisions", "trends"):
                name, ident, small = got[page]["row"]
                self.assertTrue(name.startswith(LONG[:80]) and small, (page, got[page]["row"]))
                self.assertTrue(ident.startswith(self.ids["long"]), ident)
            self.assertEqual(got["costSession"][0], LONG)
            self.assertTrue(all(got["sessions"]["rows"]), got["sessions"]["rows"])

    def test_no_page_is_wider_than_the_screen_and_no_id_is_cut_off(self):
        for got in self.each():
            self.assertEqual({page: got[page]["whole"] for page in ("sessions", "one", "cost", "costOne", "decisions", "trends")},
                             dict.fromkeys(("sessions", "one", "cost", "costOne", "decisions", "trends"), [True, True]))

    def test_the_titles_are_there_at_the_first_drawing(self):
        for got in self.each():
            for page in ("sessions", "cost", "decisions", "trends"):
                self.assertEqual(got[page]["drawn"], ["title"], page)

    def test_one_session_is_named_and_a_long_title_stands_whole_in_it(self):
        for got in self.each():
            self.assertRegex(got["one"]["h1"], "^“The words that let an announcement change the menu are read …”: this session ")
            self.assertEqual(got["one"]["row"], [LONG, self.ids["long"], True])
            self.assertTrue(got["one"]["sub"].startswith(self.ids["long"] + " · "), got["one"]["sub"])
            self.assertRegex(got["oneShort"]["h1"], f"^“{SHORT}”: this session ")
            self.assertEqual("filled" in got["oneShort"]["h1"], self.width == "1440")
            self.assertEqual((got["oneShort"]["whole2"], got["oneShort"]["title"]), (0, "Harness · " + SHORT))
            self.assertRegex(got["oneShort"]["same"], r"^See all \d+ sessions of this task$")

    def test_a_task_chosen_is_named_in_the_headline_and_on_a_phone_in_the_filter(self):
        for got in self.each():
            self.assertRegex(got["listed"]["h1"], rf"^\d+ sessions of “{SHORT}”\. ")
            self.assertTrue(got["listed"]["sub"].startswith(self.ids["short"] + " · "))
            self.assertRegex(got["costOne"]["h1"], f"^“{SHORT}” used ")
            self.assertEqual((got["costOne"]["title"], got["costOne"]["same"]), (f"Harness · Cost, {SHORT}", "Open this task on the Sessions page"))
        text, label, fits = self.got["sizes"]["360"]["chip"]
        self.assertEqual((text, label, fits), (f"{SHORT} {self.ids['short']} ×", f"Remove {SHORT} {self.ids['short']}", True))

    def test_decisions_names_its_questions_its_tasks_and_what_a_search_found(self):
        for got in self.each():
            of = got["decisions"]
            self.assertIn(f"{SHORT} {self.ids['short']}", of["tasks"])
            self.assertEqual([a.split(" · ")[0] for a in of["asks"]], [f"{LONG} {self.ids['long']}", f"{SHORT} {self.ids['short']}"])
            self.assertEqual(of["read"][:2], [LONG, self.ids["long"]])
            self.assertEqual(of["found"][1], ["menu", "jumps"])

    def test_on_a_phone_a_name_on_cost_has_the_whole_width_and_the_figures_stand_in_columns(self):
        width, columns = self.got["sizes"]["360"]["costRow"]
        self.assertGreater(width, .9)
        self.assertEqual(columns, 1)

    def test_the_line_under_a_pointed_name_is_under_the_title_alone(self):
        self.assertEqual(self.got["sizes"]["1440"]["sessions"]["line"], ["none", "underline", "none"])

    def test_the_pages_raised_no_error(self):
        self.assertEqual(self.got["errors"], [])


if __name__ == "__main__":
    unittest.main()
