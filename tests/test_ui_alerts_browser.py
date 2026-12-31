"""The Alerts page driven in a browser (SCR-9): the sums, the list with its strips, one problem, one day, the filter, a phone, and records that are not there.
Invented records, the real server, headless Chromium. Skipped where Playwright is not installed.
"""
from __future__ import annotations

import contextlib
import json
import os
import subprocess
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ui"))
sys.path.insert(0, str(ROOT / "tests"))

import alerts  # noqa: E402
import server  # noqa: E402
from test_ui_alerts import LIST, NOW, Triage  # noqa: E402
from test_ui_browser import MODULES, playwright_here  # noqa: E402
from test_ui_plan import task  # noqa: E402

LONG = "a/long/path/that/has/no/space/in/it/anywhere/at_all/and/goes/on.py"


class Full(Triage):
    """A triage folder with a problem in every place, and more of one kind than are shown at first."""
    def runTest(self):
        pass

    def fill(self):
        (self.plan.parent / "BACKLOG.md").write_text(LIST.replace("| B-2 |", "".join(
            f"| B-{n} | **Fault {n} is <b>bold</b> in {LONG}.** Its text. | Triage | It comes again |\n" for n in range(20, 28)) + "| B-2 |"))
        self.plan_is(task("WEB-6", "in_progress"), task("WEB-3", "done", production_verification={"status": "pending"}), task("WEB-8", "done", production_verification={"status": "verified"}))
        self.product.commit("WEB-3: the fix", "core/menu.py")
        self.product.push("2027-03-04T19:00:00Z", self.product.commit("WEB-8: the fix", "core/menu.py"))
        self.cause("a1", "B-1", "2027-03-02", "2027-03-04", "2027-03-09", "2027-03-10")
        self.cause("a2", "B-1", "2027-03-09", source="ops alert", label="job_crashed_menu (critical)")
        for n in range(20, 28):
            self.cause(f"b{n}", f"B-{n}", "2027-03-10")
        self.cause("c1", "B-5", "2027-03-02", "2027-03-03")
        self.cause("c2", "B-6", "2027-03-05")
        self.cause("c3", "WEB-3", "2027-03-02", "2027-03-03")
        self.cause("c4", "WEB-8", "2027-03-02")
        self.cause("c5", "", "2027-03-10", label="ERROR core.new_thing")
        for n in range(5):
            self.cause(f"d{n}", "noise", "2027-03-02", label=f"ERROR core.part_{n}")
        self.data()
        return alerts.Places(self.harness.path, self.plan, self.path)


@contextlib.contextmanager
def full_triage():
    """What the server answers for the page, whatever log it was started with: `with full_triage():`"""
    made = Full()
    made.setUp()
    places, real = made.fill(), alerts.alerts_data
    try:
        with mock.patch.object(alerts, "alerts_data", lambda _places, seen=None: real(places, now=NOW, seen=seen)):
            yield made
    finally:
        made.doCleanups()


SCRIPT = r"""
const { chromium } = require('playwright');
const base = process.argv[1], out = {}, errors = [];
(async () => {
  const browser = await chromium.launch({ args: ['--disable-3d-apis'] });
  const ready = async p => { await p.waitForTimeout(80); await p.waitForSelector('#page[aria-busy=false]', { state: 'attached' }); };
  const open = async (path, width = 1440, height = 900, change) => {
    const c = await browser.newContext({ viewport: { width, height }, isMobile: width < 1000, hasTouch: width < 1000, serviceWorkers: 'block' });
    const p = await c.newPage();
    p.setDefaultTimeout(5000);
    p.on('pageerror', e => errors.push(String(e)));
    p.on('console', m => m.type() === 'error' && !/outfit|503|ERR_FAILED/.test(m.location().url + m.text()) && errors.push(m.text()));
    if (change) await p.route('**/alerts.json*', change);
    await p.goto(base + path);
    await ready(p);
    return p;
  };
  const clean = s => s.replace(/\u2060/g, '').replace(/\s+/g, ' ').trim();
  const text = async (p, s) => (await p.locator(s + ':visible').count()) ? clean(await p.locator(s + ':visible').first().innerText()) : '';
  const texts = async (p, s) => (await p.locator(s).evaluateAll(all => all.map(e => e.innerText))).map(clean);
  const click = async (p, s) => { await p.locator(s).first().click(); await ready(p); };
  const focus = p => p.evaluate(() => document.activeElement.dataset.k);
  const at = p => new URL(p.url()).pathname.slice(1) + new URL(p.url()).search;
  const fits = p => p.evaluate(() => [document.documentElement.scrollWidth <= innerWidth, ...[...document.querySelectorAll('#page .p')].filter(e => [...e.querySelectorAll('*')].some(x => x.getClientRects().length && x.getBoundingClientRect().right > e.getBoundingClientRect().right + 1)).map(e => e.id)]);
  const bar = (p, i) => p.locator('#found .bars').evaluate((e, i) => { const r = e.children[i].getBoundingClientRect(); return [(r.left + r.right) / 2, r.bottom - 6]; }, i);

  // 1. a computer, every day
  let p = await open('alerts');
  out.head = [await text(p, 'h1'), await text(p, '#sub'), await p.title(), await texts(p, '.fbtn:visible'), await p.locator('.range:visible').count()];
  // what is drawn is what is written: the parts of the bar, and the height of each day
  out.meter = await p.locator('#problems .meter').evaluate(m => [...m.children].map(i => [i.className, +(i.getBoundingClientRect().width / m.getBoundingClientRect().width).toFixed(2)]));
  out.bars = await p.locator('#found .bars').evaluate(b => { const h = b.getBoundingClientRect().height; return [...b.children].map(x => [x.className.includes('nil'), ...['fresh', 'known'].map(c => { const i = x.querySelector('.' + c); return i ? +(i.getBoundingClientRect().height / h).toFixed(2) : 0; })]); });
  out.axis = await texts(p, '#found .axis span');
  const groups = async p => (await p.locator('.agroup').evaluateAll(all => all.map(g => [g.querySelector('.fold').innerText, g.querySelector('.fold button').getAttribute('aria-expanded'), g.querySelectorAll('.tk').length]))).map(([t, ...x]) => [clean(t), ...x]);
  out.groups = await groups(p);
  out.html = [await p.locator('#problems .name b').count(), (await text(p, '[data-k="problem:B-26"] .name')).slice(0, 26)];
  await click(p, '[data-k="more:coming"]');
  out.more = [await p.locator('.agroup').nth(1).locator('.tk').count()];
  const strip = id => p.locator(`[data-k="problem:${id}"] .strip i`).evaluateAll(all => all.map(i => i.className).join(' '));
  // a press unfolds a group under its row, which keeps the focus; another shuts it
  await click(p, '[data-k="group:out"]');
  out.fold = [(await groups(p))[4], await focus(p)];
  await click(p, '[data-k="group:fixed"]');
  out.fold.push(await text(p, '.agroup:last-of-type .mut'));
  await click(p, '[data-k="group:fixed"]');
  await click(p, '[data-k="group:quiet"]');
  await click(p, '[data-k="group:new"]');
  out.fold.push((await groups(p)).map(g => g[1]).join(' '));
  out.strips = [await strip('B-1'), await strip('WEB-3')];
  out.row = [await text(p, '[data-k="problem:B-1"]'), await text(p, '[data-k="problem:WEB-3"] .sub')];
  out.noise = [await text(p, '#nofault'), await p.locator('#nofault .al.flat').count()];
  await click(p, '[data-k=noise]');
  out.noiseDays = [await p.locator('#nofault .strip:visible').count(), await p.locator('#nofault .strip').first().evaluate(s => s.getBoundingClientRect().width / s.children.length >= 7), await p.locator('#nofault .skey:visible').count()];
  out.sum = await text(p, '#problems .sum1');
  out.noise.push(await p.locator('#nofault .al.flat').count(), await p.locator('#nofault .al button').count());
  out.raw = (await p.locator('body').innerText()).includes('SECRET_ROW');
  out.fits = [await fits(p)];

  // 2. one problem, by the keyboard; its address, its notes, and the way back
  await p.locator('[data-k="problem:B-5"]').focus();
  await p.keyboard.press('Enter'); await ready(p);
  const parts = async p => (await texts(p, '#detail .srow'));
  const press = async (p, id) => { await click(p, `[data-k="part:${id}"]`); return clean(await p.locator('#detail .sbody').innerText()); };
  out.one = [at(p), await text(p, '#detail .bd'), await text(p, '#detail h2'), await text(p, '#detail .snow'), await text(p, '#detail .snext'), await parts(p), await p.title(), await p.locator('#detail .strip i').count(), await text(p, '#detail .dtop')];
  out.untaken = await press(p, 'fix');
  out.found = await press(p, 'found');
  out.open = [await p.locator('#detail [aria-expanded=true]').count(), await focus(p)];
  await p.keyboard.press('Escape'); await ready(p);
  out.shut = [at(p), await focus(p), (await groups(p)).map(g => g[1]).join(' ')];
  await click(p, '[data-k="problem:WEB-3"]');
  out.fix = [await text(p, '#detail .snow'), await text(p, '#detail .snext'), await p.locator('#detail .strip .out').count(), (await parts(p))[0]];
  await press(p, 'fix');
  await click(p, '#detail .go');
  await p.waitForSelector('#detail .snow');
  out.proof = [at(p), await text(p, '#detail .dx')];
  await click(p, '#detail .dx');
  await p.waitForTimeout(200);
  out.back = [at(p), await p.locator('#detail [aria-expanded=true]').count(), await focus(p)];
  // the one after it and the one before, by arrow and by key, in the order of the list: one Back
  await click(p, '[data-k="d:after"]');
  out.turn = [at(p)];
  await p.keyboard.press('ArrowLeft'); await ready(p); await p.keyboard.press('ArrowLeft'); await ready(p);
  out.turn.push(at(p));
  await p.goBack(); await ready(p);
  out.turn.push(at(p), await p.locator('#detail').isHidden());
  // one with no task yet begun leads to its own screen on Tasks
  p = await open('alerts?problem=B-1');
  await press(p, 'raised');
  out.direct = [await text(p, '#detail h2'), await texts(p, '#detail .record li')];
  await click(p, '#detail .dx');
  out.direct.push(at(p), await p.locator('#detail').isHidden());
  p = await open('alerts?problem=B-99');
  out.gone = await text(p, '#detail>.mut');

  // 3. the filter: from the sum, and from the search; it follows nobody to a day it does not fit
  p = await open('alerts');
  await p.evaluate(() => { Shell.filters.filter.stands = ['out']; }); await p.locator('.find').fill('title'); await ready(p);
  out.picked = [await text(p, 'h1'), await groups(p), await p.locator('#nofault').count()];
  await click(p, '.clear');
  // what a search found by words that its row does not show
  await p.locator('.find').fill('crashed'); await ready(p);
  out.hit = [await text(p, 'h1'), await text(p, '[data-k="problem:B-1"] .hit')];
  await p.locator('.find').fill('zebra'); await ready(p);
  out.none = [await text(p, 'h1'), await text(p, '.none')];
  await click(p, '.clear');

  // 4. a day: by a bar, by the arrows, and one with no reading
  let [x, y] = await bar(p, 1);
  await p.mouse.move(x, y);
  out.told = await text(p, '#found .told');
  await p.mouse.click(x, y); await ready(p);
  out.day = [at(p), await text(p, 'h1'), await p.title(), await text(p, '#night'), await texts(p, '.agroup h3'), await text(p, '#nofault'), await p.locator('#found').count(), (await groups(p)).map(g => g[1]).join(' ')];
  await click(p, '[data-k="problem:B-1"]');
  out.dayOne = at(p);
  await click(p, '#detail .dx');
  out.dayShut = at(p);
  await click(p, '#later');
  out.arrows = [at(p)];
  await click(p, '#today');
  out.arrows.push(at(p));
  // on a phone the way from a day to every day is on the page
  p = await open('alerts?day=2027-03-02', 390, 844);
  const wide = await p.locator('[data-k=everyday]').evaluate(b => [b.offsetWidth > innerWidth * .8, b.offsetHeight >= 40]);
  await click(p, '[data-k=everyday]');
  out.everyday = [at(p), await p.locator('[data-k=everyday]').count(), ...wide];
  p = await open('alerts?day=2027-03-06');
  out.unreadDay = [await text(p, 'h1'), await text(p, '.none')];

  p = await open('alerts', 1440, 900, changed(g => { g.problems.find(x => x.id === 'WEB-3').fix.again = ['2027-03-07']; }));
  out.note = [await text(p, '[data-k="group:out"] .sub')];
  await click(p, '[data-k="group:out"]');
  out.note.push(await text(p, '[data-k="problem:WEB-3"] .sub'));
  // the key of an opened problem shows the marks of its strip
  await click(p, '[data-k="problem:B-1"]');
  out.sameMark = await p.evaluate(() => ['.strip .noted', '.skey .noted'].map(s => getComputedStyle(document.querySelector('#detail ' + s)).backgroundImage)).then(([a, b]) => [a === b, a.includes('gradient')]);

  // 5. a phone and a tablet
  p = await open('alerts', 390, 844);
  out.phoneFold = [await p.locator('#found .bars').count(), await p.locator('#problems .strip:visible').count(), await p.locator('#problems .skey:visible').count()];
  out.order = await p.locator('#page .p').evaluateAll(all => all.sort((a, b) => a.getBoundingClientRect().top - b.getBoundingClientRect().top).map(e => e.id));
  out.phoneRow = await text(p, '[data-k="problem:B-1"]');
  await click(p, '[data-k=found]');
  await p.evaluate(() => document.querySelector('#found .bars').scrollIntoView({ block: 'center' }));
  [x, y] = await bar(p, 1);
  await p.touchscreen.tap(x, y);
  out.tap = [at(p), await text(p, '[data-k="open:day"]')];
  out.fits.push(await fits(p));
  await click(p, '[data-k="problem:B-26"]');
  out.whole = await p.locator('#detail').evaluate(d => { const r = d.getBoundingClientRect(); return [r.top, r.bottom === innerHeight, document.querySelector('#main').inert]; });
  out.fits.push(await p.locator('#detail').evaluate(d => [d.scrollWidth <= d.clientWidth]));
  // the way back stays over what runs under it, held sideways too
  p = await open('alerts?problem=B-1', 800, 290);
  out.over = await p.evaluate(() => { const d = document.querySelector('#detail'), bar = d.querySelector('.dtop'), s = d.querySelector('.strip'); d.scrollTop += s.getBoundingClientRect().top - bar.getBoundingClientRect().top - 4; const r = bar.getBoundingClientRect(), c = s.children[1].getBoundingClientRect(); return [c.bottom > r.top && c.top < r.bottom, bar.contains(document.elementFromPoint((c.left + c.right) / 2, Math.max(c.top, r.top) + 3))]; });
  for (const [w, h] of [[360, 800], [768, 1024], [844, 390]]) out.fits.push(await fits(await open('alerts', w, h)));

  // 6. the reading that is missing, and records that cannot be read
  const changed = f => async r => { const got = await (await r.fetch()).json(); f(got); await r.fulfill({ contentType: 'application/json', body: JSON.stringify(got) }); };
  p = await open('alerts', 1440, 900, changed(g => { g.read.late = true; }));
  out.late = await text(p, '.warn1');
  p = await open('alerts', 1440, 900, changed(g => { g.problems = []; g.noise = []; }));
  out.empty = [await text(p, 'h1'), await text(p, '.none'), await p.locator('.fbtn:visible').count()];
  p = await open('alerts', 1440, 900, r => r.fulfill({ status: 503, contentType: 'application/json', body: '{"error":"The daily reading of production cannot be read."}' }));
  out.lost = [await text(p, 'h1'), await text(p, '#stale p')];
  await browser.close();
  process.stdout.write(JSON.stringify({ ...out, errors }));
})().catch(e => { console.error(e); process.exit(1); });
"""


@unittest.skipUnless(playwright_here(), "node with Playwright is not installed")
class Browser(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        with full_triage() as made:
            httpd = server.make_server(0, db=made.path, font=server.FONT, plan_file=made.plan)
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            try:
                run = subprocess.run(["node", "-e", SCRIPT, f"http://127.0.0.1:{httpd.server_address[1]}/"], capture_output=True, text=True, timeout=150,
                                     env={**os.environ, "NODE_PATH": str(MODULES)})
            finally:
                httpd.shutdown()
                httpd.server_close()
        if run.returncode:
            raise AssertionError(run.stderr[-2000:])
        cls.got = json.loads(run.stdout)

    def test_the_head_says_what_broke_and_whether_it_is_fixed(self):
        head, sub, title, menus, hours = self.got["head"]
        self.assertEqual(head, "10 of 14 problems still come: 1 nobody has looked at yet, and 9 are not fixed.")
        self.assertEqual(sub, "Production was last read Wed 10 Mar 18:30, and next today at 18:30.")
        self.assertEqual((title, menus, hours), ("Harness · Alerts", ["Fixed?", "Seen lately?"], 0))

    def test_the_sum_and_the_days_are_drawn_as_they_are_counted(self):
        for (level, wide), (want, n) in zip(self.got["meter"], (("gap", 1), ("gap", 9), ("gap", 1), ("open", 1), ("open", 1), ("good", 1)), strict=True):
            self.assertEqual(level, want)
            self.assertAlmostEqual(wide, n / 14, delta=.02)
        most = 10 * 1.08                                      # nine new and one known on the last day
        self.assertEqual(self.got["axis"], ["0", "2", "4", "6", "8", "10"])
        want = [(False, 0, 0), (False, 4, 0), (False, 0, 2), (False, 0, 1), (False, 1, 0), (True, 0, 0), (False, 0, 0), (False, 0, 0), (False, 0, 1), (False, 9, 1)]
        for got, (nil, fresh, known) in zip(self.got["bars"], want, strict=True):
            self.assertEqual(got[0], nil)
            self.assertAlmostEqual(got[1], fresh / most, delta=.02)
            self.assertAlmostEqual(got[2], known / most, delta=.02)

    def test_what_still_comes_stands_open_and_the_rest_is_one_row_with_its_count(self):
        self.assertEqual(self.got["groups"], [["Nobody has looked at these yet 1", "true", 1], ["Not fixed, and seen in the last 3 readings 9", "true", 6], ["Not fixed, but not seen lately 1", "false", 0],
                                              ["Being fixed 1", "false", 0], ["The fix is out, but not proven yet 1", "false", 0], ["Fixed 1", "false", 0]])
        self.assertEqual(self.got["more"], [9])
        self.assertEqual(self.got["fold"], [["The fix is out, but not proven yet 1", "true", 1], "group:out", "Fixed means: its check in production passed, and 3 readings since did not see it again.", "false true true false true false"])
        self.assertEqual(self.got["strips"], ["not seen not seen noted none noted not seen seen", "not seen seen not not out none not not not not"])
        self.assertEqual(self.got["row"], ['A cut answer reads as "all well" B-1 last 10 Mar', "WEB-3 · its task: Title of WEB-3"])

    def test_what_is_no_fault_is_one_row(self):
        self.assertEqual(self.got["noise"], ["Looked at, and no fix planned 5 kinds", 0, 5, 0])

    def test_a_folded_row_says_what_came_after_a_fix(self):
        self.assertEqual(self.got["note"], ["1 seen again after its fix", "WEB-3 · seen again after its fix · its task: Title of WEB-3"])
        self.assertEqual(self.got["sameMark"], [True, True])

    def test_what_is_no_fault_has_its_days_and_the_list_its_sum(self):
        self.assertEqual((self.got["noiseDays"], self.got["sum"]), ([5, True, 1], "11 of 14 are not fixed, and none of these has a task."))
        self.assertEqual(self.got["everyday"], ["alerts", 0, True, True])

    def test_stored_text_is_text_and_no_line_of_a_log_is_there(self):
        self.assertEqual(self.got["html"], [0, "Fault 26 is <b>bold</b> in"])
        self.assertFalse(self.got["raw"])

    def test_one_problem_answers_whether_it_is_fixed(self):
        self.assertEqual(self.got["one"], ["alerts?problem=B-5", "Not fixed", "The page opens slowly after a deploy", "It is not fixed.", "It stands on the list of findings, with no task of its own. The last 6 readings did not see it, which does not make it fixed.",
                                           ["It has no task yet How to have it done", "What a session wrote Last on 8 Mar", "What raised it Errors in the log of “menu”"], "Harness · The page opens slowly after a deploy", 10, "Back to the problems ‹ 11 of 14 ›"])
        self.assertEqual(self.got["untaken"], "It starts when it gets one. To have it done, ask for it by its name, B-5. The list’s own condition for a task, as written: WEB-5 is built")
        self.assertTrue(self.got["found"].startswith("The last of it, on 8 Mar Still slow once."), self.got["found"])
        self.assertIn("Written since, the newest first", self.got["found"])
        self.assertEqual(self.got["open"], [1, "part:found"])
        self.assertEqual(self.got["shut"], ["alerts", "problem:B-5", "false true true false true false"])
        self.assertEqual(self.got["direct"], ['A cut answer reads as "all well"', ["Errors in the log of “menu” on 4 days · last 10 Mar", "The job “menu” crashed on 1 day · last 9 Mar"], "alerts", True])
        self.assertEqual(self.got["gone"], "This problem is not on record. It may have been given to a task since.")

    def test_a_fix_leads_to_its_proof_and_back(self):
        self.assertEqual(self.got["fix"], ["Its fix (WEB-3) went out on Fri 5 Mar.", "None of the 4 readings since saw it again. Its check in production is still to come.", 1, "Its fix Title of WEB-3"])
        self.assertEqual((self.got["proof"], self.got["back"]), (["proof?task=WEB-3", "Back to the problem"], ["alerts?problem=WEB-3", 1, "d:fix:WEB-3"]))

    def test_the_arrows_go_through_the_list(self):
        self.assertEqual(self.got["turn"], ["alerts?problem=WEB-8", "alerts?problem=B-6", "alerts", True])

    def test_the_filter(self):
        self.assertEqual(self.got["picked"], ["1 of 14 problems matches.", [["The fix is out, but not proven yet 1", "true", 1]], 0])
        self.assertEqual(self.got["hit"], ["1 of 14 problems matches.", "The job “menu” crashed"])
        self.assertEqual(self.got["none"], ["No problem matches.", "No problem fits what is chosen."])

    def test_a_day_has_its_own_page(self):
        self.assertEqual(self.got["told"], "Tue 2 Mar: 4 problems seen, all for the first time.")
        address, head, title, night, groups, noise, sums, folds = self.got["day"]
        self.assertEqual((address, head, title, night), ("alerts?day=2027-03-02", "4 problems were seen on 2 March, all for the first time.", "Harness · Alerts, 2 March", "‹ Tue 2 March ›"))
        self.assertEqual((len(groups), noise, sums, folds), (4, "Looked at, and no fix planned 5 kinds", 0, "true true true true"))
        self.assertEqual((self.got["dayOne"], self.got["dayShut"]), ("alerts?day=2027-03-02&problem=B-1", "alerts?day=2027-03-02"))
        self.assertEqual(self.got["arrows"], ["alerts?day=2027-03-03", "alerts"])
        self.assertEqual(self.got["unreadDay"], ["Production was not read on 6 March.", "Another day, or every day, is one tap away."])

    def test_a_phone_has_the_problems_first_and_a_tap_reads_a_bar_out(self):
        self.assertEqual(self.got["order"], ["problems", "found", "nofault"])
        self.assertEqual((self.got["phoneFold"], self.got["phoneRow"]), ([0, 0, 0], 'A cut answer reads as "all well" B-1 · last seen 10 Mar'))
        self.assertEqual(self.got["tap"], ["alerts", "See this day"])
        self.assertEqual(self.got["whole"], [0, True, True])

    def test_the_way_back_is_never_painted_over(self):
        self.assertEqual(self.got["over"], [True, True])

    def test_nothing_runs_out_of_its_panel_or_the_window(self):
        self.assertEqual(self.got["fits"], [[True]] * 6)

    def test_what_is_missing_is_said(self):
        self.assertEqual(self.got["late"], "Today’s reading of production is missing. What broke after Wed 10 Mar 18:30 is not here.")
        self.assertEqual(self.got["empty"], ["Nothing has broken since 1 March.", "What the next readings find will stand here.", 0])
        self.assertEqual(self.got["lost"], ["What broke cannot be shown.", "The daily reading of production cannot be read."])
        self.assertEqual(self.got["errors"], [])


if __name__ == "__main__":
    unittest.main()
