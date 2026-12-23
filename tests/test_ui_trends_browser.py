"""The Trends page driven in a browser (SCR-5): its bars as drawn, the comparison, one week, one kind of task, and the ways on.
An invented log, the real server, headless Chromium. Skipped where Playwright is not installed.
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
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ui"))
sys.path.insert(0, str(ROOT / "tests"))

import agentlog  # noqa: E402
import server  # noqa: E402
from test_ui_browser import MODULES, playwright_here  # noqa: E402

M = 1_000_000
# Mondays; the log was read on Wednesday 9 April 2025, so the last week is still going
WEEKS = [date(2025, 3, 3) + timedelta(days=7 * i) for i in range(6)]
SIZES = [[20, 21, 22], [40, 40, 40], [50, 52, 54], [30, 31, 32], [12, 13, 14], [8, 10, 12]]


def trends_log(folder: Path) -> Path:
    """Six weeks of three WEB tasks each; the reviews take 1M of a task; one sent back, three failed, more and more handed over."""
    path = folder / "harness.db"
    db = sqlite3.connect(path)
    db.executescript(agentlog.TABLES)

    def add(table, **row):
        db.execute(f"INSERT INTO {table}({','.join(row)}) VALUES({','.join('?' * len(row))})", list(row.values()))

    def run(ident, day, hour, task, step, state, tokens, status="DONE"):
        start, end = f"{day}T{hour:02}:00:00Z", f"{day}T{hour:02}:30:00Z"
        add("phases", run_id=ident, session_id="s" + ident, started=start, ended=end, status=status, model="opus", kind="story")
        add("sessions", session_id="s" + ident, kind="phase", run_id=ident, account="a", started=start, ended=end, model="claude-opus-5-6",
            context_peak=90000, tool_calls=1, cost_usd=1, cache_read=tokens)
        add("summaries", id=ident, ts=end, title=f"{task} · {step} · light · {state}", story=task, run_id=ident, body="**What I did**\n- Did <b>it</b>.\n")

    for w, monday in enumerate(WEEKS):
        for i, size in enumerate(SIZES[w]):
            day, task = monday + timedelta(days=min(i, 2)), f"WEB-{w}{i}"
            run(f"b{w}{i}", day, 4, task, "build", "waits for its fresh review", (size - 1) * M)
            run(f"r{w}{i}", day, 6, task, "review", "accepted", M)
        for i in range(w):
            run(f"h{w}{i}", monday, 8 + i, f"API-{w}{i}", "build", "handed over", M)
    run("back", WEEKS[0], 9, "API-90", "review", "sent back", M)
    run("f1", WEEKS[1], 10, "API-91", "build", "stuck", M, "BLOCKED")
    run("f2", WEEKS[2], 11, "API-92", "build", "stuck", M, "BLOCKED")
    run("f3", WEEKS[3], 12, "API-93", "build", "stuck", M, "BLOCKED")
    run("care", WEEKS[1], 11, "WEB-00-W1", "watch", "done", M)
    add("meta", key="last_collect", value="2025-04-09T09:00:00Z")
    db.commit()
    db.close()
    return path


SCRIPT = r"""
const { chromium } = require('playwright');
const base = process.argv[1], check = '(' + require('fs').readFileSync(process.argv[2], 'utf8') + ')()', out = {}, errors = [];
(async () => {
  const browser = await chromium.launch({ args: ['--disable-3d-apis'] });
  const ready = async p => { await p.waitForTimeout(80); await p.waitForSelector('#page[aria-busy=false]', { state: 'attached' }); };
  const open = async (path, width = 1440, height = 900, answer) => {
    const c = await browser.newContext({ viewport: { width, height }, isMobile: width < 1000, hasTouch: width < 1000, serviceWorkers: 'block' });
    const p = await c.newPage();
    p.setDefaultTimeout(10000);
    p.on('pageerror', e => errors.push(String(e)));
    p.on('console', m => m.type() === 'error' && !/outfit|503/.test(m.location().url + m.text()) && errors.push(m.text()));
    await p.route('**/sessions.json*', async r => {
      if (answer) return r.fulfill(answer);
      const got = await (await r.fetch()).json();
      got.now = '2025-04-09T09:05:00Z';
      await r.fulfill({ contentType: 'application/json', body: JSON.stringify(got) });
    });
    await p.goto(base + path);
    await ready(p);
    return p;
  };
  const see = (p, s) => p.locator(s + ':visible').count();
  const text = async (p, s) => (await see(p, s)) ? (await p.locator(s + ':visible').first().innerText()).replace(/\s+/g, ' ').trim() : '';
  const click = async (p, s) => { await p.locator(s).first().click(); await ready(p); };
  const at = p => new URL(p.url()).pathname.slice(1) + new URL(p.url()).search;
  const heights = (p, s) => p.locator(s + ' .wk > i').evaluateAll(all => all.map(b => b.getBoundingClientRect().height));
  const middle = (p, s, i) => p.locator(s + ' .wk').nth(i).evaluate(e => { e.scrollIntoView({ block: 'center' }); const a = e.getBoundingClientRect(); return [(a.left + a.right) / 2, a.bottom - 6]; });

  // 1. a computer: what it says, bars as high as their figures, the figure over its own bar
  let p = await open('trends');
  out.head = [await text(p, 'h1'), await text(p, '#sub'), await p.title()];
  out.bars = await heights(p, '#per');
  out.over = await p.locator('#per .wk').evaluateAll(all => all.map(w => [w.querySelector('b').innerText, Math.round(w.querySelector('i').getBoundingClientRect().top - w.querySelector('b').getBoundingClientRect().bottom)]));
  out.handed = await heights(p, '#handed');
  out.failed = await heights(p, '#failed');
  out.wide1 = await p.locator('#back').evaluate(e => e.querySelectorAll('.bars').length);
  out.table = await p.locator('#against tr').evaluateAll(all => all.map(r => r.innerText.replace(/\s+/g, ' ').trim()));
  out.order = await p.locator('#page h2:visible').evaluateAll(all => all.map(h => h.innerText));
  await click(p, '[data-k="Figure:average"]');
  out.average = [await heights(p, '#per'), await p.locator('#per .wk').nth(5).locator('u').evaluateAll(all => all.map(u => u.getBoundingClientRect().height)), await text(p, '#per .key')];
  await click(p, '[data-k="Figure:typical"]');

  // 2. a mouse on a week reads it under every chart; its click opens the week, the arrows and Back lead on
  let [x, y] = await middle(p, '#handed', 1);
  await p.mouse.move(x, y);
  out.hover = [await text(p, '#per .told'), await text(p, '#back'), await text(p, '#failed .told'), await text(p, '#handed .told')];
  await p.mouse.click(x, y); await ready(p);
  out.week = [at(p), await text(p, 'h1'), await text(p, '#night span'), await p.title(), await text(p, '#sums dl'), await text(p, '#l-failed'), await text(p, '#ended .foot')];
  out.tasks = await p.locator('#ended .part').evaluateAll(all => all.map(e => e.innerText.replace(/\s+/g, ' ')));
  await click(p, '#later');
  out.later = [at(p), await p.locator('#later').getAttribute('aria-label')];
  await click(p, '#today');
  out.every = [at(p), await text(p, '#night span')];
  await p.goBack(); await ready(p);
  out.back = at(p);
  await click(p, '#ended .part');
  out.task = at(p);
  await p.goBack(); await ready(p);
  out.asLeft = [at(p), await text(p, 'h1'), await see(p, '#ended .part')];
  await click(p, '#l-handed .tool');
  out.session = at(p);

  // 3. one kind of task: its row fills the search in, and takes it out again
  await p.goto(base + 'trends'); await ready(p);
  await click(p, '[data-k="kind:WEB"]');
  out.kind = [await text(p, 'h1'), await p.inputValue('.find'), await p.locator('[data-k="kind:WEB"]').getAttribute('aria-pressed'), await p.evaluate(() => document.activeElement.dataset.k)];
  await click(p, '[data-k="kind:WEB"]');
  out.kindOff = [await p.inputValue('.find'), await text(p, 'h1')];
  await p.fill('.find', 'zzz'); await ready(p);
  out.nothing = [await text(p, 'h1'), await text(p, '#page')];
  await p.context().close();

  // 4. a phone: a tap says what a week was and offers it
  p = await open('trends', 390, 844);
  out.wide = await p.evaluate(() => document.documentElement.scrollWidth - innerWidth);
  await p.locator('#failed .bars').scrollIntoViewIfNeeded();
  const box = await p.locator('#failed .wk').nth(1).boundingBox();
  await p.touchscreen.tap(box.x + box.width / 2, box.y + box.height - 8);
  out.tap = [at(p), await text(p, '#failed .told'), await see(p, '.tell .rest'), await see(p, '#failed .rest')];
  await click(p, '#failed .rest');
  out.tapped = at(p);
  await p.goBack(); await ready(p);
  await click(p, '[data-k="kind:WEB"]');
  out.top = await p.evaluate(() => scrollY);
  await p.context().close();

  // the phone check with six weeks of bars: on a tablet and a small phone their figures have little room
  out.check = [];
  for (const [w, h] of [[768, 1024], [360, 800]]) {
    p = await open('trends', w, h);
    out.mini = [...(out.mini || []), await p.locator('.mini i:not(.nil)').evaluateAll(all => Math.min(...all.map(i => i.getBoundingClientRect().width)))];
    out.check.push((await p.evaluate(check)).faults.map(f => f.rule + ' ' + f.where));
    await p.context().close();
  }

  // 5. the log cannot be read, or holds nothing
  p = await open('trends', 1440, 900, { status: 503, contentType: 'application/json', body: '{"error":"The harness log cannot be read."}' });
  out.broken = [await text(p, 'h1'), await text(p, '#stale p'), await see(p, '#bar')];
  await p.context().close();
  p = await open('trends', 1440, 900, { contentType: 'application/json', body: JSON.stringify({ now: '2025-04-09T09:05:00Z', collected_at: '2025-04-09T09:00:00Z', sessions: [] }) });
  out.empty = [await text(p, 'h1'), await text(p, '#page'), await see(p, '#bar')];
  await browser.close();
  console.log(JSON.stringify({ ...out, errors }));
})().catch(e => { console.error(e); process.exit(1); });
"""


@unittest.skipUnless(playwright_here(), "Playwright is not installed")
class Driven(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with tempfile.TemporaryDirectory() as tmp:
            httpd = server.make_server(0, db=trends_log(Path(tmp)), font=server.FONT)
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            try:
                run = subprocess.run(["node", "-e", SCRIPT, f"http://127.0.0.1:{httpd.server_address[1]}/", str(ROOT / "ui" / "phone_check.js")], capture_output=True, text=True, timeout=240,
                                     env={**os.environ, "NODE_PATH": str(MODULES)})
            finally:
                httpd.shutdown()
                httpd.server_close()
        if run.returncode:
            raise AssertionError(run.stderr[-3000:])
        cls.got = json.loads(run.stdout)

    def test_it_says_whether_it_got_better_and_nothing_went_wrong_in_the_browser(self):
        self.assertEqual(self.got["head"], ["A finished task takes 12.0M tokens, 71% less than in the two weeks before. WEB tasks alone show it too.",
                                            "18 finished tasks and 56 sessions of the autopilot since 3 March. Log read Wed 14:30.", "Harness · Trends"])
        self.assertEqual(self.got["errors"], [])
        self.assertEqual(self.got["order"], ["Tokens per finished task", "The last two weeks against the two before", "The same kind of task", "Sent back", "Failed", "Handed over"])

    def test_a_bar_is_as_high_as_its_figure_and_wears_it_on_top(self):
        most = self.got["bars"][2] / 52
        for height, typical in zip(self.got["bars"], (21, 40, 52, 31, 13, 10)):
            self.assertAlmostEqual(height / most, typical, delta=.5)
        self.assertEqual([t for t, _ in self.got["over"]], ["21M", "40M", "52M", "31M", "13M", "10M"])
        self.assertLessEqual(max(abs(gap) for _, gap in self.got["over"]), 6)

    def test_the_three_shares_stand_on_one_scale(self):
        # handed over: w of 6 + w and a failed one in the 2nd to 4th week, an upkeep one in the 2nd, a review more in the 1st
        shares = [0, 1 / 9, 2 / 9, 3 / 10, 4 / 10, 5 / 11]
        for height, share in zip(self.got["handed"], shares):
            self.assertAlmostEqual(height, share * self.got["handed"][5] / shares[5], delta=1)
        self.assertAlmostEqual(self.got["failed"][1], self.got["handed"][1], delta=.5)       # 1 of 9 each
        self.assertEqual(sum(h > 0 for h in self.got["failed"]), 3)

    def test_with_one_week_to_show_a_line_stands_in_place_of_a_chart(self):
        self.assertEqual(self.got["wide1"], 0)
        self.assertTrue(self.got["hover"][1].startswith("Sent back 1 of 19 reviews with a verdict In the week of 3 March."), self.got["hover"][1])

    def test_the_average_is_split_by_work(self):
        heights, parts, key = self.got["average"]
        self.assertAlmostEqual(parts[0] / sum(parts), .9, delta=.03)        # 10M, of which the review 1M
        self.assertEqual(key, "Build Review")

    def test_the_comparison_names_only_a_sure_change(self):
        rows = self.got["table"]
        self.assertEqual(rows[0], "17 to 30 Mar 31 Mar to today")
        self.assertEqual(rows[1], "Tokens, typical finished task 71% less 41.0M 12.0M")
        self.assertEqual(rows[2], "Sessions per finished task, average No clear change 2.0 2.0")
        self.assertEqual(rows[5], "Sessions that failed No clear change 11% 2 of 19 0% 0 of 21")

    def test_one_week_read_out_everywhere_and_opened(self):
        self.assertEqual([self.got["hover"][i] for i in (0, 2, 3)], ["Week of 10 March: 3 finished tasks, a typical one with 40.0M.", "Week of 10 March: 1 of 9 sessions.", "Week of 10 March: 1 of 9 sessions."])
        at, head, name, title, sums, failed, foot = self.got["week"]
        self.assertEqual((at, head, name, title), ("trends?week=2025-03-10", "3 tasks finished in the week of 10 March, a typical one with 40.0M tokens. One session failed.",
                                                   "Week of 10 March", "Harness · Trends, week of 10 March"))
        self.assertIn("1 of 9 sessions failed", sums)
        self.assertIn("API-91, build", failed)
        self.assertEqual(foot, "1 task of upkeep alone (watches, triage) is not counted here.")
        self.assertEqual(self.got["tasks"][0], "WEB-10 2 sessions · Build 39.0M · Review 1.0M 40.0M")

    def test_the_arrows_back_and_the_ways_on(self):
        self.assertEqual(self.got["later"], ["trends?week=2025-03-17", "Later week"])
        self.assertEqual((self.got["every"], self.got["back"]), (["trends", "Every week"], "trends?week=2025-03-17"))
        self.assertEqual(self.got["asLeft"], ["trends?week=2025-03-17", "3 tasks finished in the week of 17 March, a typical one with 52.0M tokens. One session failed.", 3])
        self.assertEqual((self.got["task"], self.got["session"]), ("cost?task=WEB-22", "sessions?session=h21"))

    def test_one_kind_of_task_is_a_filter_that_shows_and_clears(self):
        self.assertEqual(self.got["kind"], ["A finished WEB task takes 12.0M tokens, 71% less than in the two weeks before.", "WEB-", "true", "kind:WEB"])
        self.assertEqual(self.got["kindOff"], ["", self.got["head"][0]])
        self.assertEqual(self.got["nothing"], ["Nothing matches. Loosen a filter to see the weeks again.", "Clear a filter to see how it went."])

    def test_a_tap_on_a_phone_reads_a_week_and_offers_it_once(self):
        self.assertEqual(self.got["wide"], 0)
        self.assertEqual(self.got["tap"], ["trends", "Week of 10 March: 1 of 9 sessions.", 1, 1])
        self.assertEqual(self.got["tapped"], "trends?week=2025-03-10")
        self.assertEqual(self.got["top"], 0)                              # a kind chosen far down: its answer is the headline

    def test_the_figures_over_the_bars_have_room_on_a_tablet_and_a_small_phone(self):
        self.assertEqual(self.got["check"], [[], []])
        self.assertGreaterEqual(min(self.got["mini"]), 8)                 # and the small charts have bars to see

    def test_a_log_that_cannot_be_read_or_is_empty_says_so(self):
        self.assertEqual(self.got["broken"], ["The trends cannot be shown.", "The harness log cannot be read.", 0])
        self.assertEqual(self.got["empty"], ["The log holds no session of the autopilot yet.", "It fills with the first session of the autopilot.", 0])


if __name__ == "__main__":
    unittest.main()
