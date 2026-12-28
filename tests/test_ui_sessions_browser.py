"""The Sessions page driven in a browser (SCR-2): the list, one session, the ways between them, the carried night.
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
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ui"))
sys.path.insert(0, str(ROOT / "tests"))

import server  # noqa: E402
from test_ui_browser import MODULES, invented_log, playwright_here  # noqa: E402


def full_log(folder: Path) -> Path:
    """The invented log, with a session that says all there is to say (`big`), and enough others for a second page."""
    path = invented_log(folder)
    db = sqlite3.connect(path)

    def add(table, **row):
        db.execute(f"INSERT INTO {table}({','.join(row)}) VALUES({','.join('?' * len(row))})", list(row.values()))

    at = lambda minute: (datetime(2025, 3, 9, 15, 0) + timedelta(minutes=minute)).strftime("%Y-%m-%dT%H:%M:%SZ")
    add("phases", run_id="big", session_id="sbig", started=at(0), ended=at(70), status="DONE", model="opus", kind="story")
    add("sessions", session_id="sbig", kind="phase", run_id="big", account="b", effort="high", started=at(0), ended=at(70),
        model="claude-opus-5-6", cost_usd=9.5, context_first=40000, context_peak=360000, tool_calls=66, tool_errors=1,
        input=100, cache_read=9000000, output=64000)
    add("summaries", id="big", ts=at(70), title="WEB-7 · implement · light · done", story="WEB-7", run_id="big",
        body="**What I did**\n" + "".join(f"- Thing {n}, told at some length so that it takes more than one line on a phone.\n" for n in range(1, 6))
        + "**Needs you**\n- Choose one of the two layouts.\n")
    for n in range(1, 66):
        add("calls", session_id="sbig", call_id=f"c{n}", n=n, ts=at(n), input=2, output=1000, cache_read=40000 + (n - 1) * 5000 - 2)
        name = ("Bash", "Read", "mcp__chrome-devtools__take_screenshot", "Grep", "Edit", "Write", "WebFetch")[n % 7]
        add("tools", session_id="sbig", tool_use_id=f"t{n}", call_n=n, ts=at(n), name=name, out_chars=9000, error=n == 14, seconds=n,
            note="Look at the plan <b>now</b>" if n % 2 else None,
            target="/home/someone/a/rather/long/folder/that/does/not/fit/on/a/phone/plan_of_the_week.py")
    for n, (by, text) in enumerate([("runner", "continue"), ("system", "<task-notification> done"), ("owner", "Why is it so big? " * 20)], start=1):
        add("qa", session_id="sbig", n=n, asked_at=at(n * 10), asked_by=by, question=text, answer="Because it read much.\nThen more.",
            calls=(20, 20, 25)[n - 1])
    add("sessions", session_id="sbig.h", kind="subagent", parent_id="sbig", started=at(5), ended=at(9), model="claude-haiku-5-5",
        context_peak=70000, tool_calls=4, input=5000)
    add("tools", session_id="sbig", tool_use_id="ta", call_n=5, ts=at(5), name="Agent", out_chars=0, note="Fresh review")
    # a phase by day with no summary, and a last answer with a space at the end of its lines
    add("phases", run_id="mute", session_id="smute", started="2025-02-02T06:00:00Z", ended="2025-02-02T07:00:00Z", status="DONE", model="opus", kind="story")
    add("sessions", session_id="smute", kind="phase", run_id="mute", started="2025-02-02T06:00:00Z", ended="2025-02-02T07:00:00Z",
        model="claude-opus-5-6", context_peak=80000, input=1000, tool_calls=1, cost_usd=1)
    add("qa", session_id="smute", n=1, asked_at="2025-02-02T06:00:00Z", asked_by="runner", question="continue", calls=1,
        answer="### What I did\n\n" + "- A thing that is told in as many words as it takes to fill two lines and more.                              \n" * 12)
    # by day, so on no night: 39 chats, of 90K and one of 250K
    for n in range(39):
        add("sessions", session_id=f"chat{n}", kind="manual", started=f"2025-02-{1 + n % 20:02}T06:{n:02}:00Z", ended=f"2025-02-{1 + n % 20:02}T07:{n:02}:00Z",
            model="claude-opus-5-6", context_peak=250000 if n == 3 else 90000, input=1000, tool_calls=1, cost_usd=1)
        add("qa", session_id=f"chat{n}", n=1, asked_at="2025-02-01T06:00:00Z", asked_by="owner", question=f"Question {n}?", answer="Yes.", calls=1)
    db.commit()
    db.close()
    return path


SCRIPT = r"""
const { chromium } = require('playwright');
const base = process.argv[1], out = {}, errors = [];
(async () => {
  const browser = await chromium.launch({ args: ['--disable-3d-apis'] });
  const ready = async p => { await p.waitForTimeout(80); await p.waitForSelector('#page[aria-busy=false]', { state: 'attached' }); };
  const open = async (path, width = 1440, height = 900) => {
    const c = await browser.newContext({ viewport: { width, height }, isMobile: width < 1000, hasTouch: width < 1000, serviceWorkers: 'block' });
    const p = await c.newPage();
    p.setDefaultTimeout(20000);
    p.on('pageerror', e => errors.push(String(e)));
    p.on('console', m => m.type() === 'error' && !/outfit|404|ERR_FAILED/.test(m.location().url + m.text()) && errors.push(m.text()));
    await p.goto(base + path);
    await ready(p);
    return p;
  };
  const see = (p, s) => p.locator(s + ':visible').count();
  const text = async (p, s) => (await see(p, s)) ? (await p.locator(s + ':visible').first().innerText()).replace(/\s+/g, ' ') : '';
  const click = async (p, s, more) => { await p.locator(s, more).first().click(); await ready(p); };
  const at = p => new URL(p.url()).pathname.slice(1) + new URL(p.url()).search;
  const links = p => p.locator('#side a.pl').evaluateAll(all => all.map(a => a.getAttribute('href')));

  // four walks through the app, side by side: each has a browser window of its own
  const walks = [async () => {
  // 1. the list: what it says, its sizes as drawn, more of it, its order
  let p = await open('sessions');
  out.head = await text(p, 'h1');
  out.rows = [await see(p, '#list .ses')];
  // the figures stand under their heads, and inside their row
  out.columns = await p.evaluate(() => { const right = e => { const r = document.createRange(); r.selectNodeContents(e); return Math.round(r.getBoundingClientRect().right); };
    const head = document.querySelector('.sesh .sum'), rows = [...document.querySelectorAll('#list .ses .sum')];
    return { head: right(head.lastElementChild), rows: [...new Set(rows.map(r => Math.round(r.getBoundingClientRect().right)))], edge: Math.round(document.querySelector('#list .ses').getBoundingClientRect().right) }; });
  out.bars = await p.locator('.col').evaluateAll(all => all.map(c => [+c.querySelector('b').textContent, c.querySelector('i').getBoundingClientRect().height]));
  out.oneSize = await (async () => { await click(p, '.col:has-text("200 to")'); const got = [await see(p, '#list .ses'), await text(p, 'h1'), await text(p, '.fbtn.on')]; await click(p, '.clear'); return got; })();
  await click(p, '[data-k=more]');
  out.rows.push(await see(p, '#list .ses'));
  await click(p, '[data-k="Order:peak"]');
  out.first = await text(p, '#list .ses .open');
  out.level = await p.locator('#list .ses .lvl').first().evaluate(e => [...e.children].map(i => i.getBoundingClientRect().width / e.getBoundingClientRect().width));

  // 2. Back brings the list as it was: its order, how much of it, and the place
  await click(p, '[data-k="Order:late"]'); await click(p, '[data-k=more]');
  await p.locator('#list .ses').nth(38).scrollIntoViewIfNeeded(); await p.waitForTimeout(100);
  const y = await p.evaluate(() => scrollY);
  await click(p, '#list .open');
  await p.goBack(); await ready(p);
  out.back = [await see(p, '#list .ses'), y > 500];
  await p.evaluate(y => scrollTo(0, y), y);
  const id = await p.locator('#list .ses .open').nth(38).getAttribute('href');
  await p.locator('#list .ses .open').nth(38).click(); await ready(p);
  out.opened = [at(p) === id, await p.evaluate(() => scrollY)];
  await click(p, '#leave');
  out.place = [Math.abs(await p.evaluate(() => scrollY) - y) < 60, at(p), await see(p, '#list .ses')];
  // the order too
  await click(p, '[data-k="Order:peak"]'); await click(p, '#list .open'); await p.goBack(); await ready(p);
  out.order = await p.locator('[data-k="Order:peak"]').getAttribute('aria-pressed');

  // 3. one session: what it says, its parts, choosing a tool, the failed calls
  await click(p, '#list .open');
  const mute = await open('sessions?session=mute');
  out.last = [await text(mute, '#did h2'), await text(mute, '#did .last'), await mute.evaluate(() => {
    // its words, line by line, against the box that cuts them
    const box = document.querySelector('#did .last'), range = document.createRange(), right = box.getBoundingClientRect().right;
    range.selectNodeContents(box);
    return Math.max(...[...range.getClientRects()].map(r => r.right)) <= right + 1;
  }), await mute.locator('#did .last').evaluate(e => e.offsetHeight)];
  await mute.locator('#did [data-k="fold:last"]').click();
  out.last.push(await mute.locator('#did .last').evaluate(e => e.offsetHeight));
  await mute.context().close();
  out.one = [at(p), await text(p, 'h1'), await text(p, '#sub')];
  out.panels = await p.locator('#page .p').evaluateAll(all => all.map(e => e.id));
  out.fill = await text(p, '#fill');
  out.tools = await p.locator('#tools .tool').count();
  await click(p, '#tools .tool', { hasText: 'take screenshot' });
  out.chosen = [await text(p, '#steps h2'), await see(p, '#steps li')];
  await click(p, '#steps button', { hasText: 'failed' });
  out.failed = [await text(p, '#steps h2'), await see(p, '#steps li')];
  out.markup = await p.locator('#page b b, #page p b').count();
  await p.locator('#did [data-k="fold:did"]').click();
  out.points = await p.locator('#did .points').last().locator('li').count();
  const box = await p.locator('#grow .bars').boundingBox();
  await p.mouse.move(box.x + box.width - 3, box.y + 60); await p.waitForTimeout(60);
  out.told = await text(p, '.told');
  await p.locator('#asked summary').last().click();
  out.answer = await text(p, '#asked details[open] .ans');
  // drawn again by its minute, what is open stays open
  await p.evaluate(() => { document.dispatchEvent(new Event('visibilitychange')); }); await p.waitForTimeout(200);
  out.stillOpen = await p.locator('#asked details[open]').count();

  // 4. a helper opens as a session, and leads to the one that started it
  await click(p, '#help .tool');
  out.helper = [await text(p, 'h1'), await text(p, '#did .said')];
  await click(p, '#did .rest');
  out.parent = await text(p, 'h1');

  // 5. the arrows go through the list as filtered, in time, and take one step of the history together
  await p.evaluate(() => Shell.go('sessions')); await ready(p);
  await p.locator('.find').fill('question 1?'); await ready(p);
  await p.locator('.find').fill('question 1'); await ready(p);
  out.found = await see(p, '#list .ses');
  await click(p, '#list .open');
  const first = at(p);
  out.ends = [await p.locator('#after').isDisabled()];
  await p.keyboard.press('ArrowLeft'); await ready(p);
  await click(p, '#before');
  out.ends.push(at(p) !== first);
  await p.goBack(); await ready(p);
  out.afterArrows = [at(p), await see(p, '#list .ses')];
  await click(p, '.clear');
  await p.close();
  }, async () => {
  // 6. the night: chosen on Tonight, it leads to that night's sessions, and back
  let p = await open('?night=2025-03-09');
  out.carried = await links(p);
  await click(p, '#side a[data-page=sessions]');
  out.night = [at(p), await text(p, 'h1'), await text(p, '#night'), await links(p)];
  await click(p, '#earlier');
  out.earlier = at(p);
  await click(p, '#later'); await click(p, '#later'); await click(p, '#later');
  out.every = [at(p), await text(p, '#night'), await links(p)];
  // from Tonight's panel to the whole session, and back to the night
  await p.goto(base + '?night=2025-03-09'); await ready(p);
  await click(p, '[data-k=sessions]');
  await click(p, '#late .s', { hasText: 'WEB-7' });
  await click(p, '[data-k="d:whole"]');
  out.whole = [at(p), await text(p, '#leave')];
  await click(p, '#leave');
  out.backToNight = [at(p), await see(p, '#late .s')];
  await p.close();
  }, async () => {
  // 7. asked for directly, and one that is not there
  let p = await open('sessions?session=big');
  out.direct = await text(p, '#leave');
  await click(p, '#leave');
  out.directBack = [at(p), await see(p, '#list .ses')];
  await p.goto(base + 'sessions?session=nobody'); await ready(p);
  out.nobody = [await text(p, 'h1'), await text(p, '#stale p'), await text(p, '#leave')];
  await click(p, '#leave');
  out.nobodyLeft = [await see(p, '#list .ses'), await see(p, '#stale')];
  // no figures for a phase without a session, said and not guessed
  await p.goto(base + 'sessions?session=now-0'); await ready(p);
  out.noRecord = [await text(p, 'h1'), await text(p, '#figures')];
  // words from the search that match nothing
  await p.goto(base + 'sessions'); await ready(p);
  await p.locator('.find').fill('zzz'); await ready(p);
  out.nothing = [await text(p, 'h1'), await text(p, '#list .none')];
  await p.close();
  }, async () => {
  // 8. a phone: the same, under the thumb
  let p = await open('sessions', 390, 844);
  out.phoneBars = await p.locator('.col').evaluateAll(all => all.map(c => [+c.querySelector('b').textContent, c.querySelector('i').getBoundingClientRect().height]));
  await click(p, '#list .open');
  out.phoneWays = await p.locator('#one button').evaluateAll(all => all.map(b => b.getBoundingClientRect().top > innerHeight / 2));
  out.phoneTab = await p.locator('#tabs .away').count();
  await click(p, '#tabs a[data-page=sessions]');
  out.phoneList = at(p);
  await p.goto(base + 'sessions?session=big'); await ready(p);
  out.phoneOrder = await p.locator('#page .p').evaluateAll(all => all.map(e => e.id));
  await p.locator('#tools .tool').first().click(); await p.waitForTimeout(150);
  out.phoneSteps = await p.evaluate(() => { const r = document.querySelector('#steps').getBoundingClientRect(); return r.top >= -1 && r.top < innerHeight / 2; });
  // from tonight's sheet on a phone, Back lands on the night and not on an empty step
  await p.goto(base + '?night=2025-03-09'); await ready(p);
  await click(p, '#late .open'); await click(p, '[data-k="d:whole"]');
  await p.evaluate(() => history.back()); await p.waitForTimeout(150); await ready(p);
  out.phoneBack = [at(p), await see(p, '#detail'), await p.evaluate(() => document.querySelector('#main').inert)];
  // offline: the list read before is still there, and the line says why it is old
  await p.goto(base + 'sessions'); await ready(p);
  await p.route('**/*.json*', r => r.abort());
  await p.evaluate(() => { document.dispatchEvent(new Event('visibilitychange')); }); await p.waitForTimeout(200);
  out.offline = [await see(p, '#list .ses'), await text(p, '#stale p')];
  }];
  await Promise.all(walks.map(walk => walk()));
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
        httpd = server.make_server(0, db=full_log(Path(tmp.name)), font=server.FONT)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            run = subprocess.run(["node", "-e", SCRIPT, f"http://127.0.0.1:{httpd.server_address[1]}/"], capture_output=True, text=True,
                                 timeout=120, env={**os.environ, "NODE_PATH": str(MODULES)})
        finally:
            httpd.shutdown()
            httpd.server_close()
        if run.returncode:
            raise AssertionError(run.stderr[-2000:])
        cls.got = json.loads(run.stdout)

    def test_the_figures_end_inside_their_row_and_under_their_heads(self):
        got = self.got["columns"]
        self.assertEqual(got["rows"], [got["head"]])
        self.assertLessEqual(got["head"], got["edge"])

    def test_the_list_says_how_many_and_how_many_went_over(self):
        self.assertEqual(self.got["head"], "49 sessions since 1 February. 2 went over the 200K budget.")
        self.assertEqual(self.got["rows"], [30, 49])
        self.assertEqual(self.got["first"], "WEB-7, implement")

    def test_the_bars_are_as_high_as_their_counts(self):
        for name in ("bars", "phoneBars"):
            bars = self.got[name]
            most, high = max(bars)
            self.assertEqual(sum(n for n, _ in bars), 49)
            for n, height in bars:
                self.assertAlmostEqual(height / high, n / most, delta=0.02, msg=f"{name} {bars}")

    def test_a_bar_of_the_sizes_is_a_filter(self):
        rows, head, menu = self.got["oneSize"]
        self.assertEqual((rows, menu), (1, "200 to 300K"))
        self.assertIn("1 session matches", head)

    def test_a_sessions_bar_is_split_at_the_budget(self):
        inside, past, _ = self.got["level"]
        self.assertAlmostEqual(inside, 0.4, delta=0.01)
        self.assertAlmostEqual(past, 160 / 500, delta=0.01)

    def test_back_brings_the_list_as_it_was_left(self):
        self.assertEqual(self.got["back"], [49, True])
        self.assertEqual(self.got["opened"], [True, 0])
        self.assertEqual(self.got["place"], [True, "sessions", 49])
        self.assertEqual(self.got["order"], "true")

    def test_one_session_answers_how_big_and_why(self):
        at, head, sub = self.got["one"]
        self.assertEqual(at, "sessions?session=big")
        self.assertIn("WEB-7: this session grew to 360K, 160K past the budget.", head)
        self.assertEqual(sub, "Implement · Opus 5.6 at high effort · account b · Sun 9 Mar, 20:30 to 21:40")
        self.assertEqual(set(self.got["panels"]), {"did", "grow", "steps", "figures", "fill", "tools", "help", "asked"})
        self.assertRegex(self.got["fill"], "What it began with 40K ?11%")

    def test_a_tool_shows_its_calls_and_the_failed_ones_are_one_tap_away(self):
        self.assertEqual(self.got["tools"], 6)
        self.assertEqual(self.got["chosen"], ["The biggest calls of chrome-devtools: take screenshot", 6])
        self.assertEqual(self.got["failed"], ["The calls that failed", 1])

    def test_words_of_the_log_are_never_markup(self):
        self.assertEqual(self.got["markup"], 0)

    def test_what_is_folded_opens_and_stays_open(self):
        self.assertEqual(self.got["points"], 5)
        self.assertEqual(self.got["answer"], "Because it read much. Then more.")
        self.assertEqual(self.got["stillOpen"], 1)

    def test_a_phase_with_no_summary_shows_its_last_answer(self):
        head, words, inside, folded, whole = self.got["last"]
        self.assertEqual((head, inside), ("Its last answer", True))
        self.assertTrue(words.startswith("What I did - A thing that is told"), words)
        self.assertGreater(whole, folded * 2)

    def test_a_bar_of_the_growth_tells_what_came_in(self):
        self.assertRegex(self.got["told"], r"^Calls? 6[45].*: 360K, up \d+K\. .* added (most of it|the largest part): \d+K\. The biggest single call: ")

    def test_a_helper_is_a_session_and_leads_to_the_one_that_started_it(self):
        self.assertIn("This helper stayed within the budget, at 70K.", self.got["helper"][0])
        self.assertEqual(self.got["helper"][1], "Fresh review")
        self.assertIn("WEB-7: this session grew", self.got["parent"])

    def test_the_arrows_follow_the_filtered_list_and_one_back_leaves_them(self):
        self.assertEqual(self.got["found"], 11)                          # 1 and 10 to 19
        self.assertEqual(self.got["ends"], [True, True])
        self.assertEqual(self.got["afterArrows"], ["sessions", 11])

    def test_the_chosen_night_is_carried_between_the_pages(self):
        self.assertEqual(self.got["carried"], ["./", "sessions?night=2025-03-09", "cost", "decisions?night=2025-03-09", "trends", "points", "estimate", "models", "record", "tasks", "proof", "health", "alerts", "rules"])
        at, head, night, links = self.got["night"]
        self.assertEqual((at, night), ("sessions?night=2025-03-09", "‹ Night of 9 March ›"))
        self.assertIn("4 sessions on the night of 9 March.", head)
        self.assertEqual(links, ["./?night=2025-03-09", "sessions", "cost", "decisions?night=2025-03-09", "trends", "points", "estimate", "models", "record", "tasks", "proof", "health", "alerts", "rules"])
        self.assertEqual(self.got["earlier"], "sessions?night=2025-03-08")
        self.assertEqual(self.got["every"], ["sessions", "‹ Every night ›", ["./", "sessions", "cost", "decisions", "trends", "points", "estimate", "models", "record", "tasks", "proof", "health", "alerts", "rules"]])

    def test_tonights_panel_leads_to_the_whole_session_and_back(self):
        self.assertEqual(self.got["whole"], ["sessions?session=big", "Back to the night"])
        self.assertEqual(self.got["backToNight"], ["?night=2025-03-09", 4])            # its list is still open

    def test_a_session_asked_for_directly_can_be_left(self):
        self.assertEqual(self.got["direct"], "All sessions")
        self.assertEqual(self.got["directBack"], ["sessions", 30])

    def test_a_session_that_is_not_there_is_said_and_can_be_left(self):
        head, line, way = self.got["nobody"]
        self.assertEqual((head, line, way), ("The session cannot be shown.", "This session is not in the log.", "All sessions"))
        self.assertEqual(self.got["nobodyLeft"], [30, 0])

    def test_what_was_not_recorded_is_said(self):
        self.assertEqual(self.got["noRecord"][0], "API-1: this session left no record of its size.")
        self.assertIn("The log has no session for this phase", self.got["noRecord"][1])

    def test_a_search_with_no_match_says_so(self):
        self.assertIn("Nothing matches", self.got["nothing"][0])
        self.assertIn("No session matches", self.got["nothing"][1])

    def test_a_phone_has_the_ways_under_the_thumb_and_the_answer_first(self):
        self.assertEqual(self.got["phoneWays"], [True, True, True])
        self.assertEqual((self.got["phoneTab"], self.got["phoneList"]), (1, "sessions"))
        self.assertEqual(self.got["phoneOrder"], ["did", "figures", "grow", "fill", "tools", "steps", "help", "asked"])
        self.assertTrue(self.got["phoneSteps"])

    def test_back_on_a_phone_lands_on_the_night(self):
        self.assertEqual(self.got["phoneBack"], ["?night=2025-03-09", 0, False])

    def test_with_no_connection_the_list_stays_and_the_line_says_why(self):
        self.assertEqual(self.got["offline"][0], 30)
        self.assertIn("cannot be reached", self.got["offline"][1])

    def test_no_error_was_raised(self):
        self.assertEqual(self.got["errors"], [])


if __name__ == "__main__":
    unittest.main()
