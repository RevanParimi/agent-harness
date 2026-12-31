"""The Cost page driven in a browser (SCR-3): what it says, its bars as drawn, its choices, one day, and the ways on.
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
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ui"))
sys.path.insert(0, str(ROOT / "tests"))

import agentlog  # noqa: E402
import server  # noqa: E402
from test_ui_browser import MODULES, playwright_here  # noqa: E402

DAYS = [f"2025-03-{d:02}" for d in range(1, 10)]


def cost_log(folder: Path) -> Path:
    """Nine days of March: each has a build of 1M a day more, a review with a Sonnet helper, and on the 5th nothing."""
    path = folder / "harness.db"
    db = sqlite3.connect(path)
    db.executescript(agentlog.TABLES)
    db.executemany("INSERT INTO prices VALUES (?,?,?,?,?,?,?)", agentlog.PRICES)

    def add(table, **row):
        db.execute(f"INSERT INTO {table}({','.join(row)}) VALUES({','.join('?' * len(row))})", list(row.values()))

    def run(ident, day, hour, task, step, tokens, account):
        ts = f"{day}T{hour:02}:00:00Z"
        end = f"{day}T{hour:02}:30:00Z"
        add("phases", run_id=ident, session_id="s" + ident, started=ts, ended=end, status="DONE", model="opus", kind="story")
        add("sessions", session_id="s" + ident, kind="phase", run_id=ident, account=account, started=ts, ended=end, model="claude-opus-5-6",
            context_peak=90000, tool_calls=1, cost_usd=1, cache_read=tokens, output=9000)
        add("summaries", id=ident, ts=end, title=f"{task} · {step} · light · done", story=task, run_id=ident, body="**What I did**\n- Did <b>it</b>.\n")
        for n in range(1, 5):
            add("calls", session_id="s" + ident, call_id=f"c{n}", n=n, ts=f"{day}T{hour:02}:{n:02}:00Z", model="claude-opus-5-6", input=0, cache_write_5m=0,
                cache_write_1h=0, cache_read=tokens // 4, output=0)
        add("tools", session_id="s" + ident, tool_use_id="t", call_n=1, ts=ts, name="Read", out_chars=100)

    for i, day in enumerate(DAYS, start=1):
        if i == 5:
            continue
        run(f"b{i}", day, 6, f"WEB-{i}", "build", i * 1_000_000, "a")
        run(f"r{i}", day, 8, f"WEB-{i}", "review", 400_000, "b")
        add("sessions", session_id=f"h{i}", kind="subagent", parent_id=f"sr{i}", account="b", started=f"{day}T08:05:00Z", ended=f"{day}T08:09:00Z",
            model="claude-haiku-5-5" if i == 9 else "claude-sonnet-5-6", cache_read=600_000)
        add("calls", session_id=f"h{i}", call_id="c", n=1, ts=f"{day}T08:06:00Z", model="claude-haiku-5-5" if i == 9 else "claude-sonnet-5-6", input=0,
            cache_write_5m=0, cache_write_1h=0, cache_read=600_000, output=0)
    add("sessions", session_id="chat", kind="manual", account="a", started="2025-03-09T10:00:00Z", ended="2025-03-09T11:00:00Z", model="claude-opus-5-6", cost_usd=1)
    add("calls", session_id="chat", call_id="c", n=1, ts="2025-03-09T10:00:00Z", model="claude-opus-5-6", input=0, cache_write_5m=0, cache_write_1h=0,
        cache_read=2_000_000, output=100_000)
    add("qa", session_id="chat", n=1, asked_at="2025-03-09T10:00:00Z", asked_by="owner", question="<i>Why</i> is it slow?", answer="It is.", calls=1)
    # one by night, whose session was not found: Tonight names its task, and it adds no token here
    add("phases", run_id="n9", started="2025-03-09T13:00:00Z", ended="2025-03-09T13:30:00Z", status="DONE", model="opus", kind="story")
    add("summaries", id="n9", ts="2025-03-09T13:30:00Z", title="WEB-9 · build · light · done", story="WEB-9", run_id="n9", body="**What I did**\n- More.\n")
    add("meta", key="last_collect", value="2025-03-09T11:00:00Z")
    db.commit()
    db.close()
    return path


SCRIPT = r"""
const { chromium } = require('playwright');
const base = process.argv[1], out = {}, errors = [];
(async () => {
  const browser = await chromium.launch({ args: ['--disable-3d-apis'] });
  const ready = async p => { await p.waitForTimeout(80); await p.waitForSelector('#page[aria-busy=false]', { state: 'attached' }); };
  // the log says when it was: the app is told that it is now just after that
  const open = async (path, width = 1440, height = 900, change = x => x) => {
    const c = await browser.newContext({ viewport: { width, height }, isMobile: width < 1000, hasTouch: width < 1000, serviceWorkers: 'block' });
    const p = await c.newPage();
    p.setDefaultTimeout(20000);
    p.on('pageerror', e => errors.push(String(e)));
    p.on('console', m => m.type() === 'error' && !/outfit|503|ERR_FAILED/.test(m.location().url + m.text()) && errors.push(m.text()));
    await p.route('**/cost.json*', async r => {
      const got = await (await r.fetch({ url: r.request().url().replace('?first=1', '') })).json();          // the plain answer, whose rows can be changed; how the first one is packed: test_ui_speed
      got.now = '2025-03-09T11:05:00Z';
      await r.fulfill({ contentType: 'application/json', body: JSON.stringify(change(got)) });
    });
    await p.goto(base + path);
    await ready(p);
    return p;
  };
  const see = (p, s) => p.locator(s + ':visible').count();
  const text = async (p, s) => (await see(p, s)) ? (await p.locator(s + ':visible').first().innerText()).replace(/\s+/g, ' ') : '';
  const click = async (p, s, more) => { await p.locator(s, more).first().click(); await ready(p); };
  const at = p => new URL(p.url()).pathname.slice(1) + new URL(p.url()).search;
  const at_bar = async (p, i) => { const r = await p.locator('#days .bars i').nth(i).evaluate(e => { const a = e.getBoundingClientRect(), b = e.parentNode.getBoundingClientRect(); return [(a.left + a.right) / 2, b.bottom - 6]; }); return r; };

  const drawn = p => p.locator('#days .bars > i').evaluateAll(all => all.map(b => [b.getBoundingClientRect().height, ...[...b.children].map(u => u.getBoundingClientRect().height)]));

  // 1. a computer: what it says, and the bars as high as their figures
  let p = await open('cost');
  out.head = [await text(p, 'h1'), await text(p, '#sub')];
  out.order = await p.locator('#page h2:visible').evaluateAll(all => all.map(h => h.innerText));
  out.keyWork = await text(p, '#days .key');
  await click(p, '[data-k="Split by:model"]');
  out.key = await text(p, '#days .key');
  out.bars = await drawn(p);
  // one meaning for a colour: the lists wear the chart's
  const ink = (s, of = p) => of.locator(s).evaluateAll(all => all.map(e => getComputedStyle(e).backgroundColor));
  out.inks = [await ink('#days .key i'), await ink('#models .meter i')];
  await click(p, '[data-k="Split by:work"]');
  out.inks.push(await ink('#days .key i'), await ink('#for .leaf .meter i'), await ink('#for [data-k="for:phase"] .meter i'), await ink('#for [data-k="for:manual"] .meter i'));
  out.tracks = [...new Set(await p.locator('#for .meter').evaluateAll(all => all.map(e => Math.round(e.getBoundingClientRect().width))))].length;
  out.kinds = await p.locator('.kind').evaluateAll(all => all.map(k => k.innerText.replace(/\s+/g, ' ')));
  out.meters = await p.locator('#for .part').evaluateAll(all => all.map(e => [e.querySelector('.name').innerText, [...e.querySelectorAll('.meter i')].reduce((a, i) => a + i.getBoundingClientRect().width, 0) / e.querySelector('.meter').getBoundingClientRect().width]));
  out.markup = await p.locator('#page b b, #page i i:not(.bars i), #page h3 b').count();

  // 2. a mouse reads a bar, and its click opens the day; the arrows and Back
  let [x, y] = await at_bar(p, 3);
  await p.mouse.move(x, y);
  out.hover = await text(p, '.told');
  await p.mouse.click(x, y); await ready(p);
  out.day = [at(p), await text(p, 'h1'), await text(p, '#night span'), await text(p, '#days h2'), await p.locator('#days .bars > i').count(), await p.title()];
  await click(p, '#later');
  out.later = at(p);                       // the 5th had nothing: past it
  out.names = await p.locator('#later').getAttribute('aria-label');
  await click(p, '#today');
  out.every = [at(p), await text(p, '#night span')];
  await p.goBack(); await ready(p);
  out.back = at(p);
  await p.goto(base + 'cost'); await ready(p);
  [x, y] = await at_bar(p, 4);
  await p.mouse.move(x, y);
  out.nothing = await text(p, '.told');
  await p.mouse.click(x, y); await ready(p);
  out.nothingStays = at(p);

  // 3. choices: a part of a list, taken off again, and what the menus then say
  await click(p, '[data-k="for:phase/review"]');
  out.review = [await text(p, 'h1'), await p.locator('[data-k="for:phase/review"]').getAttribute('aria-pressed'), await see(p, '#for .part'), await p.evaluate(() => document.activeElement.dataset.k)];
  await click(p, '[data-k="for:manual"]');
  out.chat = [await text(p, 'h1'), await p.locator('[data-k="for:phase/review"]').getAttribute('aria-pressed')];
  await click(p, '[data-k="for:manual"]');
  out.off = await text(p, 'h1');
  await click(p, '[data-k="account:b"]');
  out.account = [await text(p, 'h1'), await text(p, '.fbtn.on')];
  await click(p, '.clear');

  // 4. a task narrows the page to it; its sessions, and one of them; Back brings the page as it was
  await click(p, '#most .part');
  out.taskAt = [at(p), await p.evaluate(() => scrollY)];
  out.task = [await text(p, 'h1'), await text(p, '#most h2'), await see(p, '#most .part'), await see(p, '#most .seg')];
  await click(p, '[data-k=same]');
  out.sessions = [at(p), await see(p, '#list .ses')];
  await p.goBack(); await ready(p);
  out.taskAgain = [at(p), await text(p, 'h1')];
  await p.goBack(); await ready(p);
  out.taskLeft = [at(p), await text(p, 'h1'), await p.evaluate(() => scrollY) > 100];
  await click(p, '#most .part');
  await p.reload(); await ready(p);
  out.taskLoaded = await text(p, 'h1');
  await click(p, '#earlier');
  out.taskDay = [at(p), await text(p, 'h1')];
  await click(p, '.clear');
  out.taskOff = [at(p), await text(p, 'h1')];
  await p.goto(base + 'cost'); await ready(p);
  await click(p, '[data-k="List:sessions"]');
  out.rows = [await see(p, '#most .part')];
  await click(p, '[data-k=more]');
  out.rows.push(await see(p, '#most .part'));
  out.first = await p.locator('#most .name').evaluateAll(all => all.map(e => e.innerText).find(t => t.includes('slow')));
  out.models = await p.locator('#most .part', { hasText: 'WEB-1, review' }).innerText();
  await click(p, '#most .part');
  out.opened = [at(p), await text(p, '#detail .dx')];
  await click(p, '#detail .dx');
  out.asLeft = [at(p), await see(p, '#most .part'), await p.locator('[data-k="List:sessions"]').getAttribute('aria-pressed')];
  await p.context().close();

  // a task chosen on Tonight comes along by way of Sessions, and into the address, so a new load keeps it
  p = await open('?night=2025-03-09');
  await click(p, '#names button', { hasText: 'WEB-9' });
  await click(p, '#side a[data-page=sessions]');
  out.brought = [await see(p, '#list .ses')];
  await click(p, '#side a[data-page=cost]');
  out.brought.push(at(p), await text(p, 'h1'));
  await p.goBack(); await ready(p);
  out.brought.push(at(p));
  await p.goForward(); await ready(p);
  await click(p, '#side a[data-page=cost]');
  out.brought.push(at(p), await text(p, 'h1'));
  await p.context().close();

  // 5. a phone: a row's detail has a line of its own;  a tap tells the bar and offers its day; the arrows are at the foot
  p = await open('cost', 390, 844);
  [x, y] = await at_bar(p, 3);
  await p.locator('#days .bars').scrollIntoViewIfNeeded();
  [x, y] = await at_bar(p, 3);
  await p.touchscreen.tap(x, y); await ready(p);
  out.tap = [at(p), await text(p, '.told'), await see(p, '[data-k=open-day]')];
  await click(p, '[data-k=open-day]');
  out.tapDay = [at(p), await p.locator('#dock #night span').innerText()];
  out.tabs = await p.locator('#tabs a.on').innerText();
  out.more = await p.locator('#most .part').first().evaluate(e => { const r = s => e.querySelector(s).getBoundingClientRect(); return r('.more').top >= r('b').bottom - 1 && r('.more').width > e.clientWidth * .8; });
  await p.context().close();

  // 6. nothing to show, and a log that cannot be read
  p = await open('cost?day=2025-03-05');
  out.empty = [await text(p, 'h1'), await see(p, '#page .p'), await see(p, '#earlier:not(:disabled)')];
  await p.context().close();
  p = await open('cost', 1440, 900, got => ({ ...got, rows: [], sessions: [], hours: [], models: [] }));
  out.bare = [await text(p, 'h1'), await see(p, '#page .p'), await see(p, '#bar')];
  await p.context().close();
  p = await open('cost');
  await p.route('**/cost.json*', r => r.fulfill({ status: 503, contentType: 'application/json', body: '{"error":"The harness log cannot be read."}' }));
  await p.evaluate(() => document.dispatchEvent(new Event('visibilitychange'))); await p.waitForTimeout(300);
  out.unread = [await text(p, '#stale'), await see(p, '#days')];
  await p.context().close();

  // 7. between phone and computer nothing runs past the side
  out.wide = [];
  for (const w of [360, 768, 1024, 1121]) {
    p = await open('cost', w, 800);
    out.wide.push(await p.evaluate(() => document.documentElement.scrollWidth - innerWidth));
    await p.context().close();
  }
  out.errors = errors;
  await browser.close();
  process.stdout.write(JSON.stringify(out));
})().catch(e => { console.error(e); process.exit(1); });
"""


@unittest.skipUnless(playwright_here(), "node with Playwright is not installed")
class Browser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        httpd = server.make_server(0, db=cost_log(Path(tmp.name)), font=server.FONT)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            run = subprocess.run(["node", "-e", SCRIPT, f"http://127.0.0.1:{httpd.server_address[1]}/"], capture_output=True, text=True,
                                 timeout=240, env={**os.environ, "NODE_PATH": str(MODULES)})
        finally:
            httpd.shutdown()
            httpd.server_close()
        if run.returncode:
            raise AssertionError(run.stderr[-2000:])
        cls.got = json.loads(run.stdout)

    def test_it_says_where_the_tokens_went_and_the_dollars_second(self):
        # builds 40M (45 less the 5th), reviews 8 x 1M, a chat of 2.1M
        self.assertEqual(self.got["head"][0], "50.1M tokens since 1 March. 80% went to building.")
        self.assertIn("at API prices. 17 sessions, with their helpers. Log read Sun 16:30.", self.got["head"][1])

    def test_the_bars_are_as_high_as_their_figures(self):
        want = [2, 3, 4, 5, 0, 7, 8, 9, 12.1]
        heights = [b[0] for b in self.got["bars"]]
        self.assertEqual(len(heights), 9)
        for height, tokens in zip(heights, want):
            self.assertAlmostEqual(height / heights[-1], tokens / 12.1, delta=.02)
        opus, sonnet = self.got["bars"][0][1:]                       # 1.4M and 0.6M
        self.assertAlmostEqual(opus / (opus + sonnet), .7, delta=.04)

    def test_the_parts_stand_in_the_order_of_the_question(self):
        self.assertEqual(self.got["order"], ["Day by day", "Which kind of token", "What the context was made of", "What for", "Which model",
                                             "Which account", "The tasks that took the most"])

    def test_the_bars_are_split_by_model_or_by_work_with_a_key(self):
        self.assertEqual(self.got["key"], "Opus Sonnet Haiku")
        self.assertEqual(self.got["keyWork"], "Build Review Chats, trials, no task")

    def test_each_kind_of_token_shows_its_share_of_both(self):
        self.assertEqual(len(self.got["kinds"]), 3)
        self.assertIn("50.0M", self.got["kinds"][0])
        self.assertIn("of the tokens", self.got["kinds"][0])
        self.assertIn("of the dollars", self.got["kinds"][2])

    def test_a_share_is_drawn_as_long_as_it_is(self):
        got = {name.split("\n")[0]: width for name, width in self.got["meters"]}
        self.assertAlmostEqual(got["Build"], 40 / 50.1, delta=.01)
        self.assertAlmostEqual(got["Autopilot"], 48 / 50.1, delta=.01)

    def test_text_of_the_log_is_shown_as_text(self):
        self.assertEqual(self.got["markup"], 0)
        self.assertIn("<i>Why</i> is it slow?", self.got["first"])

    def test_a_mouse_reads_a_bar_and_its_click_opens_the_day(self):
        self.assertEqual(self.got["hover"], "Tue 4 March: 5.0M tokens, $0.94. Build 4.0M, Review 1.0M.")
        self.assertEqual(self.got["day"], ["cost?day=2025-03-04", "5.0M tokens on 4 March. 80% went to building.", "Tue 4 March", "Hour by hour", 24,
                                           "Harness · Cost, 4 March"])

    def test_the_arrows_pass_a_day_with_nothing_and_every_day_is_one_tap_away(self):
        self.assertEqual((self.got["later"], self.got["names"]), ("cost?day=2025-03-06", "Later day"))
        self.assertEqual(self.got["every"], ["cost", "Every day"])
        self.assertEqual(self.got["back"], "cost?day=2025-03-06")

    def test_a_day_with_nothing_says_so_and_does_not_open(self):
        self.assertEqual((self.got["nothing"], self.got["nothingStays"]), ("Wed 5 March: no token.", "cost"))
        self.assertEqual(self.got["empty"], ["No token was used on 5 March.", 0, 1])

    def test_a_part_of_a_list_is_a_choice_and_the_others_stay(self):
        self.assertEqual(self.got["review"], ["8.0M tokens match, 16% of all.", "true", 4, "for:phase/review"])
        self.assertEqual(self.got["chat"], ["2.1M tokens match, 4% of all.", "false"])
        self.assertEqual(self.got["off"], self.got["head"][0])
        self.assertEqual(self.got["account"], ["8.0M tokens match, 16% of all.", "Account b"])

    def test_a_task_narrows_the_page_and_leads_to_its_sessions(self):
        self.assertEqual(self.got["task"], ["WEB-9 used 10.0M tokens, 20% of all.", "The sessions that took the most", 2, 0])
        self.assertEqual(self.got["sessions"], ["sessions", 3])

    def test_a_task_has_an_address_so_back_and_a_new_load_keep_the_place(self):
        self.assertEqual(self.got["taskAt"], ["cost?task=WEB-9", 0])
        self.assertEqual(self.got["taskAgain"], ["cost?task=WEB-9", "WEB-9 used 10.0M tokens, 20% of all."])
        self.assertEqual(self.got["taskLeft"], ["cost", self.got["head"][0], True])
        self.assertEqual(self.got["taskLoaded"], "WEB-9 used 10.0M tokens, 20% of all.")
        self.assertEqual(self.got["taskDay"], ["cost?day=2025-03-09&task=WEB-9", "WEB-9 used 10.0M tokens on 9 March, 83% of all in that time."])
        self.assertEqual(self.got["taskOff"], ["cost?day=2025-03-09", "12.1M tokens on 9 March. 74% went to building."])

    def test_a_task_chosen_on_another_page_comes_along_into_the_address(self):
        self.assertEqual(self.got["brought"], [1, "cost?task=WEB-9", "WEB-9 used 10.0M tokens, 20% of all.", "sessions?night=2025-03-09",
                                               "cost", self.got["head"][0]])

    def test_a_colour_means_the_same_in_the_chart_and_in_the_lists(self):
        models, in_list, works, leaves, autopilot, chats = self.got["inks"]
        self.assertEqual(models, in_list)
        self.assertEqual(works[:2], leaves)
        self.assertEqual(autopilot, leaves)
        self.assertEqual(chats, works[2:])
        self.assertEqual(self.got["tracks"], 1, "every bar of a list has the same length to fill")

    def test_a_session_names_every_model_in_its_tokens(self):
        self.assertIn("Sonnet\u00a0600K · Opus\u00a0400K", self.got["models"])
        self.assertTrue(self.got["more"])

    def test_a_session_opens_and_back_brings_the_page_as_it_was(self):
        self.assertEqual(self.got["rows"], [8, 17])
        self.assertEqual(self.got["opened"], ["sessions?session=b9", "Back"])
        self.assertEqual(self.got["asLeft"], ["cost", 17, "true"])

    def test_on_a_phone_a_tap_tells_the_bar_and_offers_its_day(self):
        self.assertEqual(self.got["tap"], ["cost", "Tue 4 March: 5.0M tokens, $0.94. Build 4.0M, Review 1.0M.", 1])
        self.assertEqual(self.got["tapDay"][0], "cost?day=2025-03-04")
        self.assertIn("4 March", self.got["tapDay"][1])
        self.assertEqual(self.got["tabs"], "Cost")

    def test_an_empty_log_and_one_that_cannot_be_read_say_so(self):
        self.assertEqual(self.got["bare"], ["The log holds no call to a model yet.", 0, 0])
        self.assertIn("The harness log cannot be read.", self.got["unread"][0])
        self.assertEqual(self.got["unread"][1], 1)

    def test_nothing_runs_past_the_side(self):
        self.assertLessEqual(max(self.got["wide"]), 0)

    def test_no_error_was_raised(self):
        self.assertEqual(self.got["errors"], [])


if __name__ == "__main__":
    unittest.main()
