"""The Health page driven in a browser (SCR-8): the limits, the bars by day and by hour, one day, the lists, a phone, and a log that is not there.
Invented logs, the real server, headless Chromium. Skipped where Playwright is not installed.
"""
from __future__ import annotations

import functools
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
sys.path.insert(0, str(ROOT / "ui"))
sys.path.insert(0, str(ROOT / "tests"))

import health  # noqa: E402
import server  # noqa: E402
from test_ui_browser import MODULES, playwright_here  # noqa: E402
from test_ui_health import NOW, RUNNER, put  # noqa: E402

LONG = "a/long/path/that/has/no/space/in/it/anywhere/at_all/and/goes/on.py"


def full_logs(folder: Path) -> health.Places:
    """The logs of test_ui_health, with more pushes than are shown at first, and a word on a deploy that looks like HTML."""
    more = "".join(f"2027-03-08 {h:02}:10 IST  push: full suite on f{h:06} before pushing {h} commit(s), in the clean copy\n2027-03-08 {h:02}:45 IST  pushed {h} commit(s) to main (f{h:06}); stayed behind: nothing\n" for h in range(10, 16))
    lines = RUNNER.splitlines(keepends=True)
    cut = next(i for i, x in enumerate(lines) if x.startswith("2027-03-09"))
    return put(folder, [("2027-03-08T03:00:00Z", f"- The 01:10 push <b>deployed</b>: {LONG}, /health 200."), ("2027-03-08T10:30:00Z", "- f000014: the deploy still reads WAITING.")], runner="".join(lines[:cut]) + more + "".join(lines[cut:]))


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
    if (change) await p.route('**/health.json*', async r => { const got = await (await r.fetch()).json(); await r.fulfill({ contentType: 'application/json', body: JSON.stringify(change(got) || got) }); });
    await p.goto(base + path);
    await ready(p);
    return p;
  };
  const text = async (p, s) => (await p.locator(s + ':visible').count()) ? (await p.locator(s + ':visible').first().innerText()).replace(/\s+/g, ' ').trim() : '';
  const texts = (p, s) => p.locator(s).evaluateAll(all => all.map(e => e.innerText.replace(/\s+/g, ' ').trim()));
  const click = async (p, s) => { await p.locator(s).first().click(); await ready(p); };
  const at = p => new URL(p.url()).pathname.slice(1) + new URL(p.url()).search;
  // nothing runs out over its panel, and the page is no wider than the window
  const fits = p => p.evaluate(() => [document.documentElement.scrollWidth <= innerWidth, ...[...document.querySelectorAll('#page .p')].filter(e => [...e.querySelectorAll('*')].some(x => x.getClientRects().length && x.getBoundingClientRect().right > e.getBoundingClientRect().right + 1)).map(e => e.id)]);
  const pressBar = (p, s, i) => p.locator(s).evaluate((e, i) => { const r = e.children[i].getBoundingClientRect(); return [(r.left + r.right) / 2, r.bottom - 6]; }, i);

  // 0. Tonight's "See the pushes" leads to them, the second time too, when Health is read already; and a new reading moves nothing
  out.led = [];
  for (const [w, h] of [[390, 844], [1440, 900]]) {
    const q = await open('cost', w, h), at = () => q.evaluate(() => { const r = document.querySelector('#pushes h2').getBoundingClientRect(); return { seen: r.top >= 0 && r.bottom < innerHeight, focus: document.activeElement === document.querySelector('#pushes h2'), y: scrollY, to: !!history.state.to }; });
    const go = async () => { await q.evaluate(() => Shell.visit('health', { state: { from: 'tonight', to: 'pushes' } })); await ready(q); await q.waitForTimeout(300); };
    await go(); out.led.push(await at());
    await q.goBack(); await ready(q); await go(); out.led.push(await at());
    await q.evaluate(() => { scrollTo(0, 0); dispatchEvent(new Event('online')); }); await q.waitForTimeout(500);
    out.led.push({ still: await q.evaluate(() => scrollY) });
    await q.context().close();
  }

  // 1. a computer, now
  let p = await open('health');
  out.head = [await text(p, 'h1'), await text(p, '#sub'), await p.title(), await p.locator('.fbtn:visible').count()];
  out.held = await texts(p, '#held .heldlist strong');
  out.code = await text(p, '#held code');
  out.limits = await texts(p, '#edge .lh');
  // what is drawn is what is written: the violet, the highest and the line, as parts of the whole track
  out.track = await p.locator('#edge .track').first().evaluate(t => { const w = t.getBoundingClientRect(), x = s => { const r = t.querySelector(s).getBoundingClientRect(); return [r.left, r.right].map(v => +((v - w.left) / w.width).toFixed(3)); }; return [x('.fill1')[1], x('.high1').reduce((a, b) => a + b) / 2, x('.line1')[0]].map(v => +v.toFixed(2)); });
  out.bars = await p.locator('#peaks .bars').evaluate(b => { const h = b.getBoundingClientRect().height; return [...b.children].map(x => +(x.querySelector('i').getBoundingClientRect().height / h).toFixed(2)); });
  out.budget = await p.locator('#peaks .budget').evaluate(b => +((b.parentElement.getBoundingClientRect().bottom - b.getBoundingClientRect().bottom) / b.parentElement.getBoundingClientRect().height).toFixed(2));
  out.marks = await texts(p, '#peaks .hbar b');
  out.hint = await text(p, '#peaks .told');
  out.since = await text(p, '#since');
  out.events = await texts(p, '#events .ev strong');
  out.counts = await texts(p, '#since dl div');
  out.unseen = await p.locator('#events .bd.you').count();
  out.pushes = [await p.locator('#pushes .pu').count(), await text(p, '[data-k="more:pushes"]'), await text(p, '.waits1'), await text(p, '#pushes > .mut')];
  out.wayOut = await text(p, '[data-k="way:rules"]');
  await click(p, '[data-k="more:pushes"]');
  out.more = [await p.locator('#pushes .pu').count(), await p.evaluate(() => document.activeElement.tagName)];
  out.deploys = (await texts(p, '#pushes .dep')).filter(t => !t.startsWith('No word'));
  out.html = await p.locator('#pushes .dep b').count();
  out.fits = [await fits(p)];

  // 2. processes, by hour; a bar read by the mouse; the choice is still there after a minute and after Back
  await click(p, '[data-k="Measure:tasks"]');
  await click(p, '[data-k="Time:hours"]');
  out.hours = [await text(p, '#peaks h2'), await p.locator('#peaks .hbar').count(), await text(p, '#peaks .told')];
  let [x, y] = await pressBar(p, '#peaks .bars', 95);
  await p.locator('#peaks').scrollIntoViewIfNeeded();
  [x, y] = await pressBar(p, '#peaks .bars', 95);
  await p.mouse.move(x, y);
  out.read = await text(p, '#peaks .told');
  await p.evaluate(() => dispatchEvent(new Event('online'))); await p.waitForTimeout(300);
  out.stays = await text(p, '#peaks h2');
  await p.mouse.move(5, 5);
  await click(p, '[data-k="Time:days"]');
  await p.locator('#peaks').scrollIntoViewIfNeeded();
  [x, y] = await pressBar(p, '#peaks .bars', 1);
  await p.mouse.click(x, y); await ready(p);
  out.day = [at(p), await text(p, 'h1'), await text(p, '#sub'), await p.title(), await text(p, '#night'), await texts(p, '#page .p h2')];
  out.dayTold = await texts(p, '.daypeak .told');
  out.fits.push(await fits(p));
  await p.goBack(); await ready(p);
  out.back = [at(p), await text(p, '#peaks h2')];

  // 3. the arrows: from now to today, back to now, and the first day has none before it
  await click(p, '#earlier');
  out.arrows = [at(p), await text(p, 'h1')];
  await click(p, '#later');
  out.arrows.push(at(p));
  await p.context().close();
  p = await open('health?day=2027-03-05');
  out.first = [await p.locator('#earlier').isDisabled(), await text(p, 'h1'), await texts(p, '.daypeak .much')];
  out.room = await p.evaluate(() => [...document.querySelectorAll('.plan8>.p')].map(e => [e.id, Math.round(e.getBoundingClientRect().width / e.parentElement.getBoundingClientRect().width * 100)]));
  await click(p, '#today');
  out.first.push(at(p));
  await p.context().close();
  p = await open('health?day=2020-01-01');
  out.far = [await text(p, 'h1'), await text(p, '#page .none')];
  await p.context().close();

  // marks of days next to each other, as high as the line and as each other, stay apart from each other and from the line's name
  p = await open('health', 360, 800, d => {
    const day = i => new Date(Date.parse('2027-03-10T06:00:00Z') - (29 - i) * 864e5).toISOString().replace('.000', '');
    d.days = [...Array(30)].map((_, i) => ({ day: day(i).slice(0, 10), memory: { peak: 3990, at: day(i), by: [] }, tasks: null, restarts: 0, kills: 0, paused: 0 }));
    d.events = [2, 3, 4, 5, 5, 6, 20, 22].map((i, n) => ({ at: day(i), kind: n === 4 ? 'killed' : 'restart', seen: true, gap_s: null })).reverse();
  });
  out.apart = await p.locator('#peaks').evaluate(e => { const r = [...e.querySelectorAll('.hbar b, .budget b')].map(b => { const g = document.createRange(); g.selectNodeContents(b); return g.getBoundingClientRect(); }); return [r.length, r.flatMap((a, i) => r.slice(i + 1).filter(b => a.left < b.right - 1 && b.left < a.right - 1 && a.top < b.bottom - 3 && b.top < a.bottom - 3)).length]; });
  out.key = await texts(p, '#peaks .marks span');
  await p.context().close();

  // 4. a phone: a tap says what a bar is, with the way to its day
  p = await open('health', 390, 844);
  out.order = await p.locator('#page .p').evaluateAll(all => all.map(e => e.id));
  await p.locator('#peaks').scrollIntoViewIfNeeded();
  const tap = async (s, i) => { await p.locator(s).evaluate(e => e.scrollIntoView({ block: 'center' })); const [a, b] = await pressBar(p, s, i); await p.touchscreen.tap(a, b); await p.waitForTimeout(80); };
  await tap('#peaks .bars', 4);
  out.tap = [at(p), await text(p, '#peaks .told'), await text(p, '#peaks .rest')];
  await click(p, '#peaks .rest');
  out.tapDay = at(p);
  await p.context().close();
  for (const [w, h] of [[360, 800], [768, 1024], [844, 390], [1024, 768]]) for (const path of ['health', 'health?day=2027-03-08']) {
    p = await open(path, w, h);
    out.fits.push(await fits(p));
    await p.context().close();
  }

  // 4b. a day over the warning line on which the monitor gave no warning: the bar crosses the line, and its mark stands on it
  for (const [w, h] of [[1440, 900], [360, 800]]) {
    p = await open('health', w, h, d => {
      const day = d.days.find(x => x.day === '2027-03-09');
      d.pauses = [];
      day.memory = { peak: 4151, at: '2027-03-09T12:13:05Z', by: [] };
      d.events = [{ kind: 'over', at: '2027-03-09T12:13:05Z', seen: true, memory: 4151, line: 4000, monitor: 3962, monitor_day: 3962, within_s: 60 }, ...d.events.filter(e => e.kind === 'restart')];
    });
    (out.over = out.over || []).push([await text(p, 'h1'), await p.locator('#peaks').evaluate(e => { const y = s => e.querySelector(s).getBoundingClientRect(), bar = [...e.querySelectorAll('.hbar')].find(b => b.textContent === '!'); return [bar.querySelector('i').getBoundingClientRect().top < y('.budget').bottom, bar.querySelector('b').getBoundingClientRect().bottom <= bar.querySelector('i').getBoundingClientRect().top + 3]; }),
      (await texts(p, '#peaks .marks span')).slice(1), await text(p, '#peaks .told'), (await texts(p, '#since dl div'))[2], (await texts(p, '#events .ev'))[0]]);
    out.fits.push(await fits(p));
    await p.context().close();
  }

  // 5. all is well; then the logs cannot be read, one after the other
  p = await open('health', 1440, 900, d => { d.events = d.events.filter(e => e.kind === 'restart'); d.pauses = []; });
  out.well = [await text(p, 'h1'), await p.locator('#held').count()];
  await p.route('**/health.json*', r => r.fulfill({ status: 503, contentType: 'application/json', body: '{"error":"The machine\'s logs cannot be read."}' }));
  await p.evaluate(() => dispatchEvent(new Event('online'))); await p.waitForTimeout(300);
  out.stale = [await text(p, '#stale p'), await p.locator('#edge').count()];
  await p.context().close();
  p = await open('health', 1440, 900, d => { Object.assign(d, { unread: ['memory', 'events', 'guard', 'runner', 'daily', 'deploys'].map(what => ({ what })), memory: null, tasks: null, disk: null, events: [], events_from: null, pauses: [], pushes: [], waiting: null, quarters: {} }); d.days = d.days.map(x => ({ ...x, memory: null, tasks: null, restarts: null, kills: null, paused: null })); });
  out.lost = [await text(p, 'h1'), await texts(p, '#page .p .mut')];
  out.fits.push(await fits(p));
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
        places = full_logs(Path(tmp.name))
        httpd = server.make_server(0, db=places.db, font=server.FONT, places=places)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            with mock.patch.object(health, "health_data", functools.partial(health.health_data, now=NOW)):
                run = subprocess.run(["node", "-e", SCRIPT, f"http://127.0.0.1:{httpd.server_address[1]}/"], capture_output=True, text=True,
                                     timeout=150, env={**os.environ, "NODE_PATH": str(MODULES)})
        finally:
            httpd.shutdown()
            httpd.server_close()
        if run.returncode:
            raise AssertionError(run.stderr[-2000:])
        cls.got = json.loads(run.stdout)

    def test_the_way_from_tonight_ends_at_the_pushes(self):
        for i in (0, 1, 3, 4):
            got = self.got["led"][i]
            self.assertEqual((got["seen"], got["focus"], got["to"]), (True, True, False), (i, got))
            self.assertGreater(got["y"], 0)
        self.assertEqual([self.got["led"][i]["still"] for i in (2, 5)], [0, 0])

    def test_the_headline_and_what_holds_the_autopilot(self):
        self.assertEqual(self.got["head"], ["The autopilot holds until you have seen this: a process was ended for want of memory, Tue 9 Mar, 11:30.", "Last reading 11:29. 3 days without a restart.", "Harness · Health", 0])
        self.assertEqual(self.got["held"], ["A process was ended for want of memory, Tue 9 Mar, 11:30"])
        self.assertEqual((self.got["code"], self.got["unseen"]), ("autopilot.sh seen", 1))   # close to the process limit with nothing refused is only a warning

    def test_the_limits_are_drawn_where_they_are(self):
        self.assertEqual(self.got["limits"][:2], ["Memory 1,000 of 7,629 MB", "Processes 250 of 1,000"])
        self.assertEqual(self.got["track"], [.13, .21, .52])

    def test_a_bar_is_as_high_as_its_day_and_the_line_lies_at_its_value(self):
        self.assertEqual(self.got["bars"], [round(v / 4000 / 1.06, 2) for v in (2157, 0, 0, 1300, 1500, 1600)])
        self.assertEqual(self.got["budget"], round(1 / 1.06, 2))
        self.assertEqual(self.got["marks"], ["↻", "!", "✕"])
        self.assertEqual(self.got["hint"], "Highest: 2,157 MB on Fri 5 Mar at 18:50.")

    def test_the_lists(self):
        self.assertIn("3 days", self.got["since"])
        self.assertEqual((len(self.got["events"]), self.got["counts"]), (4, ["ran out of memory once", "went over the memory line, warning given once", "went over the memory line, no warning given (since 8 Mar) never", "reached the process limit (since 8 Mar) never", "came close to it (since 8 Mar) once", "restarted once"]))
        self.assertEqual(self.got["wayOut"], "When the app may go out")
        self.assertEqual(self.got["pushes"][:3], [6, "Show the other 6", "6 commits wait for the next hours in which the app may go out, as of 01:10."])
        self.assertIn("For 2 of 8 pushes a session wrote down how it went: 1 came up, 1 had not when it was read.", self.got["pushes"][3])
        self.assertEqual(self.got["more"][0], 12)

    def test_what_a_session_wrote_is_put_there_as_text(self):
        self.assertEqual(self.got["deploys"], ["Deploy, as a session read it: “f000014: the deploy still reads WAITING.”",
                                               "Deploy came up: “The 01:10 push <b>deployed</b>: a/long/path/that/has/no/space/in/it/anywhere/at_all/and/goes/on.py, /health 200.”"])
        self.assertEqual(self.got["html"], 0)

    def test_the_other_measure_and_the_last_24_hours(self):
        self.assertEqual(self.got["hours"][:2], ["Processes, the last 24 hours", 96])
        self.assertEqual(self.got["hours"][2], "Highest: 700 processes, between Tue 9 Mar, 13:30 and 13:45.")
        self.assertEqual((self.got["read"], self.got["stays"]), ("11:30 to 11:45: no reading on record.", "Processes, the last 24 hours"))

    def test_a_bar_opens_its_day_and_back_brings_the_page_as_it_was(self):
        address, head, _, title, night, parts = self.got["day"]
        self.assertEqual((address, title), ("health?day=2027-03-09", "Harness · Health, 9 March"))
        self.assertEqual(head, "Tue 9 Mar: the machine ran out of memory once and a process was ended and came close to its process limit once.")
        self.assertIn("9 March", night)
        self.assertEqual(parts, ["Memory", "Processes", "What happened", "Pushes", "Waiting for the usage limit"])
        self.assertEqual(self.got["dayTold"][1], "Highest: 700 processes at 13:43. Largest then: a test browser (550), a test run (60) and the editor (34).")
        self.assertEqual(self.got["back"], ["health", "Processes, the highest of each day"])

    def test_a_day_without_its_readings_has_the_pushes_in_the_room_of_the_charts(self):
        self.assertEqual(self.got["room"], [["day-memory", 100], ["day-tasks", 100], ["pushes", 100]])

    def test_marks_never_run_into_each_other_nor_into_the_name_of_the_line(self):
        self.assertEqual(self.got["apart"], [8, 0])
        self.assertEqual(self.got["key"], ["Warning today: 4,000 MB", "↻Restarted", "✕Out of memory"])

    def test_a_day_over_the_line_with_no_warning_has_its_mark_and_its_words(self):
        for head, drawn, key, told, since, row in self.got["over"]:
            self.assertEqual(head, "The machine is all right now. In the last 24 hours it went over its memory warning line once (no warning was given).")
            self.assertEqual((drawn, key), ([True, True], ["↻Restarted", "!Over that day’s warning line"]))
            self.assertEqual(told, "Highest: 4,151 MB on Tue 9 Mar at 17:43, over the warning line; no warning was given.")
            self.assertEqual(since, "went over the memory line, no warning given (since 8 Mar) once")
            self.assertTrue(row.startswith("! Tue 9 Mar, 17:43 Memory went over the warning line; no warning was given 4,151 MB, over the line of 4,000 MB for less than a minute."), row)

    def test_the_arrows_go_from_now_to_today_and_back(self):
        self.assertEqual(self.got["arrows"], ["health?day=2027-03-10", "Today: no trouble of the machine on record.", "health"])
        self.assertEqual(self.got["first"], [True, "Fri 5 Mar: the log of the machine’s events begins later.", ["Highest: 2,157 MB at 18:50", "Not recorded"], "health"])
        self.assertEqual(self.got["far"], ["No log of the machine reaches 1 January.", "Another day, or now, is one tap away."])

    def test_a_phone_has_what_needs_the_owner_first_and_a_tap_leads_to_a_day(self):
        self.assertEqual(self.got["order"], ["held", "edge", "since", "peaks", "events", "pushes", "pauses"])
        self.assertEqual(self.got["tap"][0::2], ["health", "See this day"])
        self.assertTrue(self.got["tap"][1].startswith("Tue 9 Mar: 1,500 MB at 23:59. Largest then: Claude, Autopilot 7 (900 MB)"))
        self.assertEqual(self.got["tapDay"], "health?day=2027-03-09")

    def test_nothing_runs_out_of_its_panel_or_the_window(self):
        self.assertEqual(self.got["fits"], [[True]] * len(self.got["fits"]))

    def test_all_right_and_each_log_that_cannot_be_read(self):
        self.assertEqual(self.got["well"], ["The machine is all right.", 0])
        self.assertRegex(self.got["stale"][0], r"^The machine's logs cannot be read\. This is the page as of ")
        self.assertEqual(self.got["stale"][1], 1)
        self.assertEqual(self.got["lost"][0], "The machine’s own logs cannot be read, so this page cannot say that it is all right.")
        self.assertEqual(len(self.got["lost"][1]), 8)
        self.assertEqual(self.got["errors"], [])


if __name__ == "__main__":
    unittest.main()
