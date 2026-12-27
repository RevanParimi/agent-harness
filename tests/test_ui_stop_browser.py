"""Five older points of the customer's screens (CUS-7), driven in a browser: work stopped by hand, dollars at the limits, a panel that waits for somebody
else, a second tap before Disconnect, and marks that are no buttons. Every state of them passes the phone check at every size.
The real server, headless Chromium. Skipped where Playwright is not installed. The numbers behind them: tests/test_ui_stop.py.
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
sys.path[:0] = [str(ROOT / "ui"), str(ROOT / "tests")]

import server  # noqa: E402
from test_ui_browser import MODULES, playwright_here  # noqa: E402

KEY = "sk-ant-example"
LONG = "A line of my own that is long enough to need a second row on a small phone, whatever its last word may be"
WORK = ["There is no backup", "See what it takes", "Start"]
STOP = [*WORK, "~", "Stop it now"]
SHORT = ["There is no backup", "See what it takes", "30M", "Start", "~", "Stop it now", "Back to your app", "Change the limit", "30M", "Set it to 30M", "Back to your app", "Let it go on"]
ASKED = ["Put it live", "~", "you are not the owner"]
# every state of these screens, by its own taps; "=" writes, "~" opens what is folded away, "!" takes what is left of the month
STATES = {
    "at work, stop open": ("home", [*WORK, "~"]),
    "stopped by hand": ("home", STOP),
    "home, one stopped": ("home", [*STOP, "Back to your app"]),
    "it goes on": ("home", [*STOP, "Let it go on from"]),
    "the month is short": ("home", SHORT),
    "the month is used up": ("home", [*SHORT, "!"]),
    "on as far as the month allows": ("home", [*SHORT, "Go on up to"]),
    "deleted after that": ("home", [*STOP, "Back to your app", "~", "Delete it now"]),
    "the receipt of what was deleted": ("home", [*STOP, "Back to your app", "~", "Delete it now", "Stopped by you"]),
    "a budget": ("home", WORK[:2]),
    "a budget beside another goal": ("home", [*WORK, "Home", "Write the next goal", "=My page is slow", "Go on", "See what it takes"]),
    "the owner is asked": ("approve", ASKED),
    "home, the owner is asked": ("approve", [*ASKED, "Home"]),
    "connected, both open": ("connect", ["Choose a repository", "you pick", "Connect Railway", "you pick", "~"]),
    "a goal with lines of their own": ("goal", ["+leave:" + LONG, "+more:Short"]),
}

SCRIPT = r"""
const { chromium } = require('playwright');
const fs = require('fs');
const { base, check, sizes, states, key } = JSON.parse(fs.readFileSync(0, 'utf8'));
const out = { asked: [], full: [], checks: [] }, errors = [];
(async () => {
  const browser = await chromium.launch({ args: ['--disable-3d-apis'] });
  const open = async (path, width = 1440, height = 900, more = {}) => {
    const c = await browser.newContext({ viewport: { width, height }, serviceWorkers: 'block', ...more });
    const p = await c.newPage();
    p.setDefaultTimeout(10000);
    p.setDefaultNavigationTimeout(30000);
    p.on('pageerror', e => errors.push(String(e)));
    p.on('console', m => m.type() === 'error' && !m.location().url.endsWith('outfit.woff2') && errors.push(m.text()));
    p.on('request', r => out.asked.push(r.url().replace(base, '').replace(/\?.*/, '')));
    await p.goto(base + path);
    await p.waitForSelector('#page[aria-busy=false]');
    return p;
  };
  const text = (p, s) => p.locator(s).first().innerText();
  const step = p => p.evaluate(() => document.querySelector('#screen .in').dataset.step);
  const tap = async (p, ...all) => {
    for (const t of all) {
      if (t[0] === '=') await p.locator('#words').fill(t.slice(1));
      else if (t === '~') await p.evaluate(() => document.querySelectorAll('#screen details').forEach(d => { d.open = true; }));
      else if (t === '!') await p.evaluate(() => { const h = structuredClone(history.state), s = h.state; s.log[0].used = +(s.month - s.halt).toFixed(1); history.replaceState(h, ''); dispatchEvent(new PopStateEvent('popstate', { state: h })); });
      else if (t[0] === '+') { const [, list, line] = /^\+(\w+):(.*)$/.exec(t); await p.locator(`[data-add=${list}]`).click(); await p.locator('#more').fill(line); await p.locator('.put').click(); }
      else if (t.endsWith(':cut')) await p.locator('#screen .link-to .gone', { hasText: t.slice(0, -4) }).locator('.delete').click();
      else await p.locator('#screen button, #screen label.pick', { hasText: t }).first().click();
    }
  };
  const focus = p => p.evaluate(() => { const a = document.activeElement; return a.id || a.tagName; });
  const fresh = async (p, step, name) => { await p.goto(base + 'customer?step=signin'); await p.goto(base + 'customer?' + name + '&step=' + step); };

  const press = (p, sel, t) => p.locator(sel, { hasText: t }).first().click(), used = p => text(p, '.meter');
  let p = await open('customer?step=home');
  // 1. stop: folded, the first tap changes nothing, the second says what was used; it goes on from there
  await tap(p, ...states['at work, stop open'][1].slice(0, 3));
  out.lines = await p.evaluate(() => [...document.querySelectorAll('.marks li')].map(e => getComputedStyle(e).backgroundColor));          // a line to come is no box
  out.shut = await p.locator('.stop').evaluate(e => [e.open, e.querySelector('.delete').checkVisibility()]);
  out.before = await used(p); await press(p, '.stop summary', 'Stop this work');
  out.first = [await step(p), await text(p, '.stop p')];
  await p.waitForTimeout(600); await press(p, '.stop .delete', 'Stop it now');
  out.stopped = [await step(p), await text(p, '#screen h2'), await text(p, '#screen .in'), await text(p, '.foot .main'), await text(p, '.foot .quiet')];
  await tap(p, 'Back to your app'); out.home = [await text(p, '.link-to')];
  await tap(p, 'Let it go on'); out.on = [await step(p), await text(p, '#screen h2'), await used(p)];
  // the month has not the room for all they had allowed: it asks, and says what it may do; left for later it is the same row
  await fresh(p, 'home', 'short'); await tap(p, ...states['the month is short'][1]);
  out.short = [await step(p), await text(p, '.asks'), await text(p, '#screen .in'), await p.locator('.foot button').allInnerTexts()];
  await tap(p, 'Go on up to'); out.short.push(await used(p)); await p.goBack(); await tap(p, '!');
  out.empty = [await text(p, '#screen .in'), await p.locator('.foot button').allInnerTexts()]; await tap(p, 'Leave it for later'); out.empty.push(await text(p, '.link-to'));
  // the emails, stopped: home's strong button says that it goes on
  await fresh(p, 'budget', 'mail'); await tap(p, 'Start', '~', 'Stop it now', 'Back to your app'); out.mail = await text(p, '.foot .main');
  // 2. each limit and the month with its dollars
  await fresh(p, 'home', 'money'); await tap(p, ...states['a budget'][1]);
  out.limits = await p.locator('.seg button').allInnerTexts(); out.month = await p.locator('.meter p').allInnerTexts();
  await press(p, '.seg button', '10M'); out.month.push(await text(p, '.meter p'));
  // 3. asked: no gradient, no strong button, also at home; before that both
  const panel = () => p.locator('.asks').evaluate(e => getComputedStyle(e).backgroundImage !== 'none');
  await fresh(p, 'approve', 'owner'); out.mine = [await panel(), await p.locator('.foot .main').count()];
  await tap(p, ...states['the owner is asked'][1]); out.waits = [await panel(), await p.locator('.foot .main').count(), await text(p, '.asks'), await p.locator('.foot button').allInnerTexts()];
  out.once = (await text(p, '#screen')).split('We email you when they answer').length - 1;
  await tap(p, 'Home'); out.waitsHome = [await panel(), await p.locator('.foot .main').count(), await text(p, '.asks'), await text(p, '.lead')];
  await tap(p, 'Look at the change', 'They said yes'); out.yes = await step(p);
  await tap(p, '~', 'You go back without'); out.no = [await text(p, '.told-once'), await text(p, '.asks'), await text(p, '#screen .in')];
  // 4. Disconnect: two taps for each
  await fresh(p, 'connect', 'cut'); await tap(p, ...states['connected, both open'][1].slice(0, 4));
  out.cut = [];
  for (const tool of ['Railway', 'GitHub']) {
    const card = p.locator('.link-to', { hasText: tool }).filter({ has: p.locator('.gone') });
    await card.locator('summary').click(); out.cut.push([await p.locator('.link-to.on').count(), await card.locator('.gone p').innerText()]);
    await p.waitForTimeout(600); await card.locator('.delete').click(); out.cut.push(await p.locator('.link-to.on').count(), await text(p, '.told-once'));
  }
  // 5. left alone: a lock and no cross; Remove is a word, and takes its own line only
  await fresh(p, 'goal', 'lines'); await tap(p, ...states['a goal with lines of their own'][1], '+leave:The logo');
  const marks = () => p.evaluate(() => { const at = t => [...document.querySelectorAll('.block')].find(b => b.querySelector('h3').textContent === t); return ['It leaves alone', 'It is done when'].map(t => [...new Set([...at(t).querySelectorAll('li>.ic path')].map(e => e.getAttribute('d')))]); });
  out.marks = await marks(); out.remove = await p.locator('.drop').allInnerTexts();
  await p.locator('.drop[aria-label="Remove: The logo"]').click(); out.kept = await p.locator('.own span').allInnerTexts();
  await p.context().close();

  const computer = async () => {
    const p = await open('customer?size=full&step=home', 1280, 720);
    for (const [name, [first, taps]] of Object.entries(states)) for (const width of [1440, 960]) {
      await p.setViewportSize({ width, height: 900 });
      await p.goto(base + 'customer?size=full&' + (name + width).replace(/\W/g, '') + '&step=' + first);
      try { await tap(p, ...taps); } catch (e) { errors.push(name + ', on a computer: ' + String(e).slice(0, 200)); }
      out.full.push([name, width, await p.evaluate(() => {
        const box = s => { const e = document.querySelector(s); return e && e.getBoundingClientRect(); }, a = box('#screen .a'), b = box('#screen .b'), f = box('#screen .foot'), w = box('#screen');
        return { beside: !b || a.right <= b.left + 1, under: f.top >= a.bottom - 1 && f.bottom <= w.bottom + 1, wide: [...document.querySelectorAll('#screen *')].filter(e => e.getBoundingClientRect().right > w.right + 1).length, page: document.documentElement.scrollWidth <= innerWidth };
      })]);
    }
    await p.context().close();
  };
  const phone = { isMobile: true, hasTouch: true, deviceScaleFactor: 2 }, run = '(' + fs.readFileSync(check, 'utf8') + ')()', kept = [];
  p = await open('customer');
  for (const [name, [first, taps]] of Object.entries(states)) {
    await p.goto(base + 'customer?' + name.replace(/\W/g, '') + '&step=' + first);
    try { await tap(p, ...taps); } catch (e) { errors.push(name + ': ' + String(e).slice(0, 200)); }
    kept.push([name, await step(p), await p.evaluate(() => history.state)]);
  }
  await p.context().close();
  const left = [...sizes], lane = async () => {
    while (left.length) {
      const [width, height, deviceScaleFactor] = left.shift(), p = await open('customer', width, height, { ...phone, deviceScaleFactor });
      for (const [name, step, state] of kept) {
        // from an empty page each time: a state older than the last change in the settings would be brought up to it, as Back does
        await p.evaluate(([step, state]) => { history.replaceState(null, '', '?step=signin'); dispatchEvent(new PopStateEvent('popstate', { state: null })); history.replaceState(state, '', '?step=' + step); dispatchEvent(new PopStateEvent('popstate', { state })); scrollTo(0, 0); }, [step, state]);
        await p.evaluate(() => document.querySelectorAll('details').forEach(d => { d.open = true; }));
        out.checks.push([width, height, name, await p.evaluate(() => document.querySelector('#screen .in').dataset.step) === step, (await p.evaluate(run)).faults]);
      }
      await p.context().close();
    }
  };
  await Promise.all([lane(), lane(), computer()]);
  out.errors = errors;
  await browser.close();
  process.stdout.write(JSON.stringify(out));
})().catch(e => { console.error(e); process.exit(1); });
"""


@unittest.skipUnless(playwright_here(), "node with Playwright is not installed")
class Browser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from test_ui_phone import CHECK, sizes
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        httpd = server.make_server(0, db=Path(tmp.name) / "none.db", font=server.FONT)
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        cls.sizes = sizes()
        given = {"base": f"http://127.0.0.1:{httpd.server_address[1]}/", "check": str(CHECK), "sizes": cls.sizes, "states": STATES, "key": KEY}
        try:
            run = subprocess.run(["node", "-e", SCRIPT], input=json.dumps(given), capture_output=True, text=True, timeout=420, env={**os.environ, "NODE_PATH": str(MODULES)})
        finally:
            httpd.shutdown()
            httpd.server_close()
        if run.returncode:
            raise AssertionError(run.stderr[-2000:])
        cls.got = json.loads(run.stdout)

    def test_work_is_stopped_only_at_the_second_tap_which_says_what_was_used(self):
        self.assertEqual(self.got["shut"], [False, False])
        self.assertEqual(set(self.got["lines"]), {"rgba(0, 0, 0, 0)"})
        used = self.got["before"].split(" of ")[0]
        step, words = self.got["first"]
        self.assertEqual(step, "working")
        for w in (f"It has used {used} tokens so far, about $", "You pay for those either way", "What it did is kept"):
            self.assertIn(w, words)
        step, title, words, main, quiet = self.got["stopped"]
        self.assertEqual((step, title, main, quiet), ("receipt", "You stopped it. Nothing went live.", "Back to your app", f"Let it go on from {used}"))
        self.assertIn(f"{used} of 20M tokens", words)
        self.assertIn(f"You stopped it at {used} of 20M. What it did is kept.", self.got["home"][0])

    def test_it_goes_on_from_where_it_was_stopped(self):
        step, title, now = self.got["on"]
        self.assertEqual((step, title), ("working", "It goes on where it stopped"))
        number = lambda words: float(words.split("M of ")[0])
        self.assertGreater(number(now), number(self.got["before"]))
        self.assertEqual(self.got["mail"], "Go on with the order emails")

    def test_a_short_month_never_lowers_the_limit_without_a_word(self):
        step, asks, words, foot, used = self.got["short"]
        self.assertEqual((step, asks.split("\n")[0]), ("limit", "Your month has room for 10M more"))
        self.assertIn("You stopped it at 6.8M. You had allowed 30M for this goal.", words)
        self.assertEqual(foot, ["Go on up to 16.8M", "Change the month’s limit", "Leave it for later"])
        self.assertIn("of 16.8M", used)
        words, foot, row = self.got["empty"]
        self.assertIn("Your month is used up", words)
        self.assertNotIn("stopped at your limit", words)
        self.assertEqual(foot, ["Change the month’s limit", "Leave it for later"])
        self.assertIn("You stopped it at 6.8M of 30M", row)

    def test_each_limit_and_the_month_have_their_dollars(self):
        self.assertEqual(self.got["limits"], ["10M\nabout $4", "20M\nabout $9", "30M\nabout $13"])
        first, second = self.got["month"]
        self.assertEqual(first, "13.2M of 60M tokens used, up to 33.2M with this goal. About $6 of $26, up to $14")
        self.assertEqual(second, "13.2M of 60M tokens used, up to 23.2M with this goal. About $6 of $26, up to $10")

    def test_what_waits_for_somebody_else_does_not_look_like_a_question_to_the_customer(self):
        self.assertEqual(self.got["mine"], [True, 1])
        gradient, strong, words, foot = self.got["waits"]
        self.assertEqual((gradient, strong), (False, 0))
        self.assertIn("Asked. It waits for the owner of crumb-orders.", words)
        self.assertEqual(foot[0], "They said yes: put it live")
        self.assertEqual(self.got["once"], 1)          # said once, not above and below
        gradient, strong, words, lead = self.got["waitsHome"]
        self.assertEqual((gradient, strong, lead), (False, 0, "Nothing is live yet. We email you when they answer."))
        self.assertIn("It waits for the owner", words)
        self.assertEqual(self.got["yes"], "github-live")
        told, panel, words = self.got["no"]          # a no at GitHub: both say whose turn it is
        self.assertIn("still waits for the owner of crumb-orders", told)
        self.assertIn("waits for the owner of crumb-orders", panel)
        self.assertIn("After that the owner has to say yes at GitHub", words)
        for never in ("GitHub asks you", "After your yes"):
            self.assertNotIn(never, words)

    def test_disconnect_takes_a_second_tap_and_says_what_goes_with_it(self):
        (railway, said), after, told, (github, says), last, tells = self.got["cut"]
        self.assertEqual((railway, after, github, last), (2, 1, 1, 0))
        self.assertIn("Authorized apps", said)
        self.assertIn("It has read nothing of it yet", says)
        self.assertEqual((said.split(",")[0], says.split(",")[0]), ("If you disconnect it",) * 2)          # not as if it were done
        self.assertEqual(tells, "GitHub is disconnected. It had read nothing.")
        self.assertIn("Railway still lists Harness", told)

    def test_what_it_leaves_alone_has_a_lock_and_remove_is_a_word(self):
        (alone,), (done,) = self.got["marks"]
        self.assertNotIn(alone, (done, "M7 7l10 10M17 7L7 17"))
        self.assertEqual(self.got["remove"], ["Remove"] * 3)
        self.assertEqual(self.got["kept"], ["Short", LONG])

    def test_at_the_size_of_a_computer(self):
        self.assertEqual(len(self.got["full"]), 2 * len(STATES))
        for name, width, f in self.got["full"]:
            with self.subTest(state=name, width=width):
                self.assertEqual(f, {"beside": True, "under": True, "wide": 0, "page": True})

    def test_every_state_passes_the_phone_check_at_every_size(self):
        self.assertEqual(len(self.got["checks"]), len(STATES) * len(self.sizes))
        for width, height, name, there, faults in self.got["checks"]:
            with self.subTest(size=(width, height), state=name):
                self.assertTrue(there)
                self.assertEqual(faults, [])

    def test_it_asks_for_its_own_files_and_raises_no_error(self):
        self.assertLessEqual(set(self.got["asked"]), {"customer", "customer.css", "logic.js", "parts.js", "glass.js", "journey.js", "customer.js", "outfit.woff2", "icon-192.png"})
        self.assertEqual(self.got["errors"], [])


if __name__ == "__main__":
    unittest.main()
