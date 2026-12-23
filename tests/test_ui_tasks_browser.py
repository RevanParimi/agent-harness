"""The Tasks page driven in a browser (SCR-6): the plan, what waits as a line, one task, the three lists, the filter, a phone's sheet, and Back.
An invented plan and log, the real server, headless Chromium. Skipped where Playwright is not installed.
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
from test_ui_plan import state, task  # noqa: E402

LONG = "Keeps `a/long/path/that/has/no/space/in/it/anywhere/at_all.py` as it is: "


def invented_plan(folder: Path) -> Path:
    """Every state and every reason to wait; 30 done tasks, one that failed live; 13 live checks, one of a task that is gone, 2 of them the owner's; one line of five that branches."""
    path = folder / "STATE.json"
    done = [task(f"OLD-{i}", "done", title=f"Finished part {i}", production_verification={"status": "failed" if i == 9 else ["verified", "pending_deployment", "not_applicable"][i % 3]}) for i in range(30)]
    path.write_text(json.dumps(state(
        task("WEB-1", "in_progress", title="Keep the menu from <b>jumping</b>", priority="P1", lane="decision path", origin="The owner, 9 Mar: 'it jumps'.",
             owner_decisions=["Blue, not red."], points=3),
        task("WEB-2", title="A blue button for the first page"),
        task("API-3", priority="P1", sequencing_note="When the browser is free. " + LONG * 3),
        task("WEB-4", "blocked", blocked_reason="Not before 11 Mar 2099 06:30 IST (the owner). " + LONG * 3),
        task("WEB-5", needs=["WEB-4"]), task("WEB-6", needs=["WEB-5"]), task("WEB-7", needs=["WEB-6", "API-9"]), task("WEB-8", needs=["WEB-4"]),
        task("API-9", "blocked", title="Which blue it is", blocked_reason="Waits for the owner's word on blue. " + LONG * 3),
        task("WEB-11", scope="paused"), task("WEB-12", scope="removed"), task("WEB-13", needs=["WEB-11", "WEB-12"]),
        task("WEB-14", "blocked", blocked_reason="The test failed twice."), task("WEB-15", comes_after=["WEB-1", "API-3"]),
        task("WEB-16", "blocked", title="A darker blue", blocked_reason="Waits for the owner's word. The owner deferred it on 3 March."), *done,
        next_task="WEB-1", next_phase="WEB-1 goes on, then API-3. " + LONG * 6,
        history=[{"date": f"2027-03-{9 - i // 2:02}", "event": f"WEB-1 part {12 - i}: <i>done</i>, handed over."} for i in range(12)],
        pending_production_checks=[{"id": f"OLD-{i}-W1", "story": f"OLD-{i}", "status": "pending", "check": f"Read page {i}.",
                                    "due_ist": f"after the deploy; deadline Mon {i + 1} Mar {2020 if i < 4 else 2099}"} for i in range(10)]
        + [{"id": "GONE-1-W1", "story": "GONE-1", "status": "pending", "check": "Look at the list. " + LONG * 6, "due_ist": "after the deploy"}]
        + [{"id": f"EYES-{i}", "story": "OLD-20", "status": "pending", "check": "Needs eyes, the owner: `the button` is blue.", "due_ist": f"deadline Mon 5 Mar {year}"} for i, year in ((1, 2099), (2, 2020))])))
    return path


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
    if (change) await p.route('**/plan.json*', change);
    await p.goto(base + path);
    await ready(p);
    return p;
  };
  const text = async (p, s) => (await p.locator(s + ':visible').count()) ? (await p.locator(s + ':visible').first().innerText()).replace(/\u2060/g, '').replace(/\s+/g, ' ') : '';
  const texts = (p, s) => p.locator(s).evaluateAll(all => all.map(e => e.innerText.replace(/\s+/g, ' ').trim()));
  const click = async (p, s) => { await p.locator(s).first().click(); await ready(p); };
  const at = p => new URL(p.url()).pathname.slice(1) + new URL(p.url()).search;
  const focus = p => p.evaluate(() => document.activeElement.dataset.k || document.activeElement.tagName);
  const top = (p, s) => p.locator(s).first().evaluate(e => e.getBoundingClientRect().top + scrollY);

  // nothing in a row or a panel runs out over its panel, and the page is no wider than the window
  const fits = p => p.evaluate(() => [document.documentElement.scrollWidth <= innerWidth, ...[...document.querySelectorAll('#page .p')].filter(e => [...e.querySelectorAll('*')].some(x => x.getClientRects().length && x.getBoundingClientRect().right > e.getBoundingClientRect().right + 1)).map(e => e.id)]);

  // 1. a computer: the plan
  let p = await open('tasks');
  out.head = [await text(p, 'h1'), await text(p, '#sub')];
  out.lists = await texts(p, '#lists button');
  out.fits = [await fits(p)];
  // the groups of checks stand side by side, each a plain list
  out.groups = await p.locator('#live .hold').evaluateAll(all => [new Set(all.map(e => Math.round(e.getBoundingClientRect().top))).size, ...all.map(e => getComputedStyle(e).display + ' ' + getComputedStyle(e).backgroundColor)]);
  out.yours = [await text(p, '#word h2'), await texts(p, '#word .tk')];
  out.now = await texts(p, '#now .name');
  out.html = await p.locator('#page b:text("jumping"), #page i:text("done")').count();
  out.first = await text(p, '#now [data-k^=next] .sub');
  out.others = [await text(p, '#ready h2'), await texts(p, '#ready .name')];
  out.same2 = await p.locator('#now .name').evaluateAll(all => new Set(all.map(e => getComputedStyle(e).fontSize)).size);
  out.kinds = await texts(p, '#waiting .hold h3');
  out.held = await text(p, '#waiting .hold.date .why:nth-of-type(2n)') || (await texts(p, '#waiting .hold.date .why'))[1];
  out.mine = await texts(p, '#mine .tk');
  await click(p, '[data-k=mine]');
  out.toMine = [await focus(p), await p.locator('#mine').evaluate(e => { const r = e.getBoundingClientRect(); return r.top >= 0 && r.top < innerHeight; })];
  // each task of the line stands on it: the dot of one set in is further right, and the line meets the next row without a gap
  out.line = await p.locator('.hold.date .link').evaluateAll(all => all.map(r => {
    const dot = r.querySelector('.dot').getBoundingClientRect(), box = r.getBoundingClientRect(), d = r.querySelector('.down');
    return [r.dataset.k, Math.round(dot.left), !d || Math.abs(d.getBoundingClientRect().bottom - box.bottom) < 1, Math.round(box.top), Math.round(box.bottom)];
  }));
  out.checks = [await text(p, '#live .mut'), await texts(p, '#live h3'), await p.locator('#live .tk').count()];
  await click(p, '[data-k=checks]');
  out.allChecks = [await p.locator('#live .tk').count(), await focus(p)];

  const gone = p.locator('[data-k="check:GONE-1-W1"]'), high = () => gone.evaluate(e => e.offsetHeight), before = await high();
  await gone.click();
  out.gone = [before < 110, await high() > before, await p.locator('#detail').isHidden()];

  // 2. one task beside the page, from it to another, and shut with the focus back where it was
  await click(p, '[data-k="now:WEB-1"]');
  await p.waitForSelector('#detail h2');
  // a mouse that opens a task gets no ring on the first button of what it opened
  out.ring = await p.evaluate(() => [document.activeElement.className, document.activeElement.matches(':focus-visible')]);
  out.task = [await text(p, '#detail h2'), await texts(p, '#detail h3'), await p.locator('#detail .record li').count(), await p.locator('#detail .go').evaluateAll(all => all.map(a => a.getAttribute('href')))];
  out.taskHtml = await p.locator('#detail li i, #detail h2 b').count();
  await click(p, '#detail [data-k="near:WEB-15"]');
  await p.waitForSelector('#detail h2');
  out.hop = [await text(p, '#detail h2'), await text(p, '#detail .words'), await texts(p, '#detail .near .name')];
  await p.keyboard.press('Escape');
  out.shut = [await p.locator('#detail').isHidden(), await focus(p)];
  await click(p, '[data-k="now:WEB-1"]');
  await p.waitForSelector('#detail .go');
  await click(p, '#detail .go[href^="cost"]');
  out.cost = at(p);
  await p.goBack(); await ready(p);
  out.costBack = [at(p), await text(p, 'h1') === out.head[0]];

  await click(p, '[data-k="check:EYES-2:OLD-20"]');
  await p.waitForSelector('#detail h2');
  out.todo = await texts(p, '#detail h3');
  await p.keyboard.press('Escape');

  // 3. the other lists, more of them, and Back brings the list that was open
  await click(p, '[data-k="List:done"]');
  out.done = [await p.locator('.plain .tk').count(), (await texts(p, '.plain .tk')).slice(0, 2), await texts(p, '.plain .bd')];
  await click(p, '[data-k=mine]');
  out.mineFrom = [await p.locator('#lists [aria-pressed=true]').innerText(), await focus(p)];
  await click(p, '[data-k="List:done"]');
  await click(p, '[data-k=more]');
  out.more = [await p.locator('.plain .tk').count(), await p.locator('[data-k=more]').count()];
  await click(p, '#menu a[data-page=trends]');
  await p.goBack(); await ready(p);
  out.back = [at(p), await p.locator('.plain .tk').count()];
  await click(p, '[data-k="List:aside"]');
  out.aside = await texts(p, '.plain h2');
  await click(p, '[data-k="List:plan"]');

  // 4. the filter: a word, then a priority; what matches elsewhere is one tap away; the owner's stays in sight
  await p.fill('.find', 'finished old-7');
  await ready(p);
  out.elsewhere = [await text(p, 'h1'), await text(p, '.none'), await p.locator('#word').count()];
  await click(p, '[data-k=mine]');
  out.mineStill = await focus(p);
  await click(p, '[data-k=elsewhere]');
  out.there = await texts(p, '.plain .name');
  await click(p, '.clear');
  await click(p, '[data-k="List:plan"]');
  await p.locator('.fbtn', { hasText: 'Priority' }).click();
  await p.locator('.opt:visible', { hasText: 'P1' }).click(); await ready(p);
  out.mineLast = await p.evaluate(() => document.querySelector('.grid').lastElementChild.id);
  out.prio = [await text(p, 'h1'), await texts(p, '#now .name, #ready .name, #waiting .name')];
  await click(p, '.clear');
  await p.context().close();

  // 5. a task chosen on another page comes along, to the list it is in
  p = await open('sessions');
  await p.evaluate(() => { Shell.filters.filter.story = 'OLD-7'; Shell.go('tasks'); }); await ready(p); await ready(p);
  out.carried = [await text(p, 'h1'), await texts(p, '.plain .name')];
  await p.context().close();

  // 6. a phone: the order of the page; one task is a sheet that Back shuts
  p = await open('tasks', 390, 844);
  out.order = [];
  for (const s of ['#word', '#lists', '#now', '#ready', '#mine', '#live', '#waiting', '#noted']) out.order.push(await top(p, s));
  const seenTitle = p => p.locator('#word .t').evaluate(e => e.offsetWidth > 1);
  out.title = await seenTitle(p);
  await click(p, '[data-k="next:API-3"]');
  await p.waitForSelector('#detail h2');
  out.sheet = [await text(p, '#detail h2'), await p.evaluate(() => document.querySelector('#main').inert)];
  await p.goBack(); await p.waitForTimeout(200);
  out.sheetShut = [await p.locator('#detail').isHidden(), at(p), await focus(p)];
  await click(p, '.pf');
  await p.fill('.find', 'blue');
  out.show = await text(p, '.fshow');
  out.title = [out.title, await seenTitle(p)];
  await p.context().close();
  // what comes next is read without scrolling, on a small phone too
  out.fold = [];
  for (const [w, h] of [[390, 844], [360, 800]]) {
    p = await open('tasks', w, h);
    out.fold.push(await p.locator('#now [data-k^=next] .name').evaluate(e => e.getBoundingClientRect().bottom <= document.querySelector('#dock').getBoundingClientRect().top));
    out.fits.push(await fits(p));
    await p.context().close();
  }
  // a task's name in the headline is never broken over two lines
  p = await open('sessions', 390, 844);
  await p.evaluate(() => { Shell.filters.filter.story = 'WEB-1'; Shell.go('tasks'); }); await ready(p); await ready(p);
  out.broken = await p.evaluate(() => {
    const words = document.querySelector('h1').firstChild, all = [...words.data.matchAll(/[A-Z]+\u2060-\u2060\d+/g)];
    return [all.length, [390, 368, 345, 330, 312, 300, 290].flatMap(w => {
      document.querySelector('h1').style.width = w - 36 + 'px';
      return all.filter(m => { const r = document.createRange(); r.setStart(words, m.index); r.setEnd(words, m.index + m[0].length); return new Set([...r.getClientRects()].map(b => Math.round(b.top))).size > 1; }).map(m => [w, m[0]]);
    })];
  });
  await p.context().close();

  // 7. a minute later: nothing new is not drawn again; a new file is
  let asked = 0;
  p = await open('tasks', 1440, 900, async r => { asked++; await r.continue(); });
  await p.evaluate(() => { document.querySelector('#now').dataset.same = 'yes'; dispatchEvent(new Event('online')); });
  await p.waitForTimeout(400);
  out.same = [asked, await p.locator('#now').getAttribute('data-same')];
  // then it cannot be read: what was read stays, and the page says of when it is
  await p.unroute('**/plan.json*');
  await p.route('**/plan.json*', r => r.fulfill({ status: 503, contentType: 'application/json', body: '{"error":"The planning file cannot be read."}' }));
  await p.evaluate(() => dispatchEvent(new Event('online')));
  await p.waitForTimeout(400);
  out.stale = [await text(p, '#stale p'), await p.locator('#now').count()];
  await p.context().close();

  // 8. an empty plan, nothing in progress, and a file that cannot be read
  const given = body => r => r.fulfill({ contentType: 'application/json', body: JSON.stringify({ now: '2027-03-10T06:00:00Z', changed_at: '2027-03-10T05:50:00Z', seen: 'x', said: null, next: null, checks: [], ...body }) });
  p = await open('tasks', 1440, 900, given({ tasks: [] }));
  out.empty = [await text(p, 'h1'), await text(p, '#page .none')];
  await p.context().close();
  const one = { id: 'A-1', title: 'One', status: 'done', scope: 'planned', state: 'done', why: null, needs: [], after: [], under: null, behind: 0 };
  p = await open('tasks', 1440, 900, given({ tasks: [one] }));
  out.allDone = [await text(p, 'h1'), await text(p, '.none')];
  await p.context().close();
  p = await open('tasks', 1440, 900, r => r.fulfill({ status: 503, contentType: 'application/json', body: '{"error":"The planning file cannot be read."}' }));
  out.lost = [await text(p, 'h1'), await text(p, '#stale p')];
  await browser.close();
  out.errors = errors;
  process.stdout.write(JSON.stringify(out));
})().catch(e => { console.error(e); process.exit(1); });
"""


@unittest.skipUnless(playwright_here(), "node with Playwright is not installed")
class Browser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        httpd = server.make_server(0, db=invented_log(folder), font=server.FONT, plan_file=invented_plan(folder))
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            run = subprocess.run(["node", "-e", SCRIPT, f"http://127.0.0.1:{httpd.server_address[1]}/"], capture_output=True, text=True,
                                 timeout=150, env={**os.environ, "NODE_PATH": str(MODULES)})
        finally:
            httpd.shutdown()
            httpd.server_close()
        if run.returncode:
            raise AssertionError(run.stderr[-2000:])
        cls.got = json.loads(run.stdout)

    def test_the_headline_and_the_three_lists(self):
        self.assertEqual(self.got["head"][0], "1 task is in progress and 2 can start. 1 waits for your word, and 2 live checks need you.")
        self.assertTrue(self.got["head"][1].startswith("45 tasks. Planning file changed "))
        self.assertEqual(self.got["lists"], ["13 open", "2 set aside", "30 done"])

    def test_what_is_in_progress_and_what_comes_next_stand_side_by_side_as_text(self):
        self.assertEqual((self.got["now"], self.got["same2"]), (["Keep the menu from <b>jumping</b>", "Title of API-3"], 1))
        self.assertEqual(self.got["first"], "API-3 · P1 · named in the autopilot’s note")
        self.assertEqual(self.got["others"], ["Can also start", ["A blue button for the first page"]])
        self.assertEqual((self.got["html"], self.got["taskHtml"]), (0, 0))
        self.assertEqual(self.got["fold"], [True, True])

    def test_nothing_runs_out_over_its_panel(self):
        self.assertEqual(self.got["fits"], [[True]] * 3)
        self.assertEqual(self.got["groups"], [1] + ["block rgba(0, 0, 0, 0)"] * 2)

    def test_what_only_the_owner_can_do_is_said_first(self):
        self.assertEqual(self.got["yours"], ["Needs you", ["Which blue it is API-9 · Waits for the owner's word on blue. " + ("Keeps a/long/path/that/has/no/space/in/it/anywhere/at_all.py as it is: " * 3).strip(), "2 live checks for you 1 past its last day"]])
        self.assertEqual(self.got["mine"], ["Finished part 20 EYES-2 · Last day was Thu 5 Mar 2020", "Finished part 20 EYES-1 · Last day Thu 5 Mar 2099"])
        self.assertEqual(self.got["toMine"], ["check:EYES-2:OLD-20", True])
        self.assertEqual((self.got["mineFrom"], self.got["mineStill"]), (["13 open", "check:EYES-2:OLD-20"], "check:EYES-2:OLD-20"))

    def test_the_owners_check_is_the_first_thing_in_its_task(self):
        self.assertEqual(self.got["todo"][0], "Your check, EYES-2")
        self.assertEqual(self.got["title"], [False, True])            # a phone says "Needs you" when the headline does not

    def test_what_waits_stands_by_what_it_waits_for_and_a_set_day_says_why(self):
        self.assertEqual(self.got["kinds"], ["Your word", "A set day5", "Its turn, in your order", "A task that was set aside", "Another reason", "You put it off"])
        self.assertIn("Keeps a/long/path", self.got["held"])

    def test_the_line_joins_what_waits_and_sets_the_side_way_in(self):
        rows = self.got["line"]
        self.assertEqual([r[0] for r in rows], [f"waits:WEB-{i}" for i in (4, 8, 5, 6, 7)])
        left = rows[0][1]
        self.assertEqual([r[1] - left for r in rows], [0, 22, 0, 0, 0])
        self.assertTrue(all(r[2] for r in rows))
        for a, b in zip(rows, rows[1:]):
            self.assertLessEqual(abs(a[4] - b[3]), 1)

    def test_the_live_checks_are_few_until_asked_for(self):
        self.assertEqual(self.got["checks"], ["11 checks", ["Past their last day4", "Later, or no day7"], 9])
        self.assertEqual(self.got["allChecks"], [11, "checks"])
        self.assertEqual(self.got["gone"], [True, True, True])        # cut at three lines, whole after a press, and no task opens

    def test_one_task_is_read_beside_the_page_and_leads_to_the_next(self):
        name, parts, record, ways = self.got["task"]
        self.assertEqual((name, record, ways), ("Keep the menu from <b>jumping</b>", 8, ["proof?task=WEB-1", "cost?task=WEB-1"]))
        self.assertEqual(self.got["ring"], ["dx", False])
        self.assertEqual(parts, ["These wait for it", "Where it came from", "What you decided", "What the planning file recorded"])
        self.assertEqual(self.got["hop"], ["Title of WEB-15", "Comes after WEB-1 and API-3, while one of them can run.", ["Keep the menu from <b>jumping</b>", "Title of API-3"]])
        self.assertEqual(self.got["shut"], [True, "now:WEB-1"])
        self.assertEqual((self.got["cost"], self.got["costBack"]), ("cost?task=WEB-1", ["tasks", True]))

    def test_the_other_lists_and_back(self):
        self.assertEqual(self.got["done"], [20, ["Finished part 9 OLD-9 · P2 Live check failed", "Finished part 0 OLD-0 · P2 · Seen working live"], ["Live check failed"]])
        self.assertEqual((self.got["more"], self.got["back"]), ([30, 0], ["tasks", 30]))
        self.assertEqual(self.got["aside"], ["Paused1", "Dropped1"])

    def test_the_filter_and_where_else_it_matches(self):
        self.assertEqual(self.got["elsewhere"], ["No open task matches, but 1 that is done.", "No open task here. See the 1 done", 1])
        self.assertEqual(self.got["there"], ["Finished part 7"])
        self.assertEqual(self.got["prio"], ["2 open tasks match.", ["Keep the menu from <b>jumping</b>", "Title of API-3"]])
        self.assertEqual(self.got["mineLast"], "mine")          # not part of what matches, but the panel above leads to it
        self.assertEqual(self.got["carried"], ["OLD-7 is done.", ["Finished part 7"]])

    def test_a_phone_has_the_plan_in_order_and_one_task_in_a_sheet(self):
        self.assertEqual(self.got["order"], sorted(self.got["order"]))
        self.assertEqual(self.got["sheet"], ["Title of API-3", True])
        self.assertEqual(self.got["sheetShut"], [True, "tasks", "next:API-3"])
        self.assertEqual(self.got["show"], "Show 3 open tasks")

    def test_a_tasks_name_in_the_headline_stays_on_one_line(self):
        self.assertEqual(self.got["broken"], [1, []])

    def test_it_is_drawn_again_only_when_the_plan_changed_and_says_when_it_cannot_be_read(self):
        self.assertEqual(self.got["same"], [2, "yes"])
        self.assertRegex(self.got["stale"][0], r"^The planning file cannot be read\. This is the plan as of \d\d:\d\d\.$")
        self.assertEqual(self.got["stale"][1], 1)

    def test_nothing_planned_nothing_open_and_nothing_read_each_say_so(self):
        self.assertEqual(self.got["empty"], ["The planning file holds no task.", "It fills with the first task that is planned."])
        self.assertEqual(self.got["allDone"][0], "Every planned task is done.")
        self.assertEqual(self.got["lost"], ["The plan cannot be shown.", "The planning file cannot be read."])
        self.assertEqual(self.got["errors"], [])


if __name__ == "__main__":
    unittest.main()
