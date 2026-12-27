"""The screens that came with the list of tools (CUS-6), driven in a browser: the step for the key, whose account the code is in, what cannot be seen,
an undo by hand, and the page Connections. Every state of them passes the phone check at every size.
The real server, headless Chromium. Skipped where Playwright is not installed.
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

KEY, HOST, LONG = "sk-ant-example", "maria@crumb.example", "a.rather.long.name.of.a.person@the-bakery-on-the-corner.crumb.example"
LINKS = ["Settings", "Connections"]
THEIRS = ["It is in somebody else", "=https://github.com/maria/crumb-orders", "See whose it is"]
YES = ["Put it live", "you allow it"]
START = ["The order page is slow", "See what", "Start"]
REPORT = ["When something fails", "Start with", "See what", "Start", "later", *YES, "30 min later"]
OWNER = [*THEIRS, "=" + LONG, "Invite them", "they open the link", "Make them an owner", "they let it in"]
AWAY = ["Choose a repository", "you pick", "~", "Somewhere else", "Next: a key", "=" + KEY, "Use this key", "later", "Start with", "See what", "Start", "later"]
# every state of these screens, by its own taps; "=" writes, "~" opens what is folded away
STATES = {
    "a key": ("key", []),
    "no key written": ("key", ["Use this key"]),
    "a key that is not paid": ("key", ["=" + KEY, "~", "has no money"]),
    "a new key": ("home", [*LINKS, "Put in a new key"]),
    "where the code is": ("connect", THEIRS[:1]),
    "an address that is none": ("connect", [*THEIRS[:1], "=crumb", "See whose it is"]),
    "somebody's own account": ("connect", THEIRS),
    "an organisation": ("connect", [*THEIRS[:1], "=github.com/crumb/crumb-orders", "See whose it is"]),
    "they are invited": ("connect", [*THEIRS, "=" + LONG, "Invite them"]),
    "they are here": ("connect", [*THEIRS, "=" + LONG, "Invite them", "they open the link"]),
    "they own it too": ("connect", [*THEIRS, "=" + LONG, "Invite them", "they open the link", "Make them an owner"]),
    "they let it in": ("connect", OWNER),
    "only they can say yes": ("connect", [*OWNER, "Connect Railway", "you pick", "Next: a key", "=" + KEY, "Use this key", "later", "Start with", "See what", "Start", "later", "Ask them to"]),
    "the owner has answered": ("connect", ["Choose a repository", "~", "you are not the owner", "the owner says yes"]),
    "it runs elsewhere": ("connect", ["Choose a repository", "you pick", "~", "Amazon"]),
    "nothing goes live from here": ("connect", AWAY),
    "it is handed over": ("connect", [*AWAY, "I have handed it over"]),
    "the receipt of what was handed over": ("connect", [*AWAY, "I have handed it over", "Done on a copy"]),
    "the scan": ("scan", []),
    "lines that say nothing": ("scan", ["~", "=Listening on 8080", "Read these lines"]),
    "it is known to be broken": ("scan", ["~", "Example: a line to try", "Read these lines"]),
    "live, and not all seen": ("approve", [*YES, "30 min later"]),
    "they saw it work": ("approve", [*YES, "30 min later", "I ordered, and"]),
    "the report is live": ("scan", REPORT),
    "home, and it hears": ("scan", [*REPORT, "Choose what is next"]),
    "connections": ("home", [*LINKS, "Try now"]),
    "nothing is connected any more": ("home", [*LINKS, "~", "Railway:cut", "~", "Take the key away:cut", "~", "GitHub:cut"]),
    "the key is refused": ("home", [*LINKS, "~", "no longer takes the key"]),
    "home, the key is refused": ("home", [*LINKS, "~", "no longer takes the key", "Home"]),
    "home without a key": ("home", [*LINKS, "~", "Take the key away:cut", "Home"]),
    "a goal without a key": ("home", [*START, "Home", *LINKS, "~", "Take the key away:cut", "Home"]),
    "their limit is reached": ("home", [*START, "~", "your own limit at Anthropic"]),
    "undo by hand": ("home", ["Make sure every", "Undo this", "Undo it at", "~", "owner, so GitHub"]),
    "undo by hand, with a newer one": ("home", [*START, "later", *YES, "30 min later", "Choose what is next", "Make sure every", "Undo this"]),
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
      else if (t.endsWith(':cut')) await p.locator('#screen .link-to .gone', { hasText: t.slice(0, -4) }).locator('.delete').click();
      else await p.locator('#screen button, #screen label.pick', { hasText: t }).first().click();
    }
  };
  const focus = p => p.evaluate(() => { const a = document.activeElement; return a.id || a.tagName; });
  const fresh = async (p, step, name) => { await p.goto(base + 'customer?step=signin'); await p.goto(base + 'customer?' + name + '&step=' + step); };

  let p = await open('customer?step=key');
  // 1. the key: covered, never kept, wrong ones said at the field
  out.field = await p.locator('#words').evaluate(e => [e.type, e.autocomplete]);
  await tap(p, '=hello my secret', 'Use this key');
  out.odd = [await step(p), await text(p, '.wrong'), await focus(p), await p.locator('#words').inputValue()];
  await tap(p, '=sk-ant-my-secret', 'Use this key');
  out.on = [await step(p), await p.evaluate(() => JSON.stringify(history.state) + document.body.innerHTML + location.href)];
  // 2. whose account: the wrong address stays in the field; the person is asked in, and only they connect
  await fresh(p, 'connect', 'whose');
  await tap(p, 'It is in somebody else', '=crumb', 'See whose it is');
  out.bad = [await text(p, '.wrong'), await focus(p), await p.locator('#words').inputValue()];
  await tap(p, '=github.com/maria/crumb-orders', 'See whose it is'); out.person = [await text(p, '#screen h2'), await p.locator('#words').inputValue(), await text(p, '#screen .in')];
  await tap(p, '=maria@crumb.example', 'Invite them'); out.invited = [await step(p), await text(p, '.link-to'), await text(p, '.told-once')];
  await tap(p, 'they open the link', 'Make them an owner', 'they let it in'); out.letIn = await text(p, '.link-to');
  // 3. the scan says what it cannot see, and a line from the log makes it known
  await fresh(p, 'scan', 'lines');
  out.scan = [await text(p, '#screen h2'), await p.locator('.unseen').count(), await p.locator('#screen .bad').count()];
  await p.locator('.lines summary').click(); await tap(p, 'Read these lines'); out.noLines = [await text(p, '.wrong'), await focus(p)];
  await tap(p, 'Example: a line to try', 'Read these lines');
  out.known = [await text(p, '#screen h2'), await p.locator('#screen .bad').count(), await text(p, '.told-once'), await p.evaluate(() => JSON.stringify(history.state).includes('anna@'))];
  // 4. live: what is proved, what cannot be seen, and the way to see it
  await fresh(p, 'approve', 'live'); await tap(p, 'Put it live', 'you allow it'); out.watch = await text(p, '#screen .in');
  await tap(p, '30 min later'); out.receipt = await text(p, '#screen .in');
  out.sure = [await p.locator('.dot.unsure').count()]; await tap(p, 'I ordered, and'); out.sure.push(await p.locator('.dot.unsure').count(), await text(p, '#screen h2')); await p.goBack(); await tap(p, '30 min later');
  await tap(p, 'Let your app report it'); out.report = [await step(p), await p.locator('#words').inputValue()];
  await tap(p, 'See what', 'Start', 'later', 'Put it live', 'you allow it', '30 min later', 'Choose what is next');
  out.hears = [await text(p, '.live'), await p.locator('.unseen').count(), await text(p, '#screen h2')];
  // 5. Connections: three cards, try, a new key, and what is left to do there
  await fresh(p, 'home', 'links'); await tap(p, 'Settings', 'Connections');
  out.cards = await p.locator('.link-to').allInnerTexts();
  await p.locator('.link-to', { hasText: 'Railway' }).getByText('Try now').click();
  out.tried = [await text(p, '.told-once'), await p.locator('.link-to', { hasText: 'Railway' }).locator('.stands').innerText(), await p.locator('.link-to button:disabled').allInnerTexts()];
  await tap(p, 'Put in a new key', '=' + key, 'Use this key');
  out.newKey = [await step(p), await text(p, '.told-once'), await text(p, '.todo')];
  await tap(p, 'I have done it'); out.done = await p.locator('.todo').count();
  await tap(p, ...states['nothing is connected any more'][1].slice(2)); out.none = [await text(p, '#screen .in'), await p.locator('.todo').count()];
  // 6. a goal without a key stops, and goes on from there
  await fresh(p, 'home', 'stuck'); await tap(p, ...states['a goal without a key'][1]);
  out.stuck = [await text(p, '.asks'), await text(p, '.foot'), await text(p, '.meter')];
  await tap(p, 'See how far it is'); out.stuck.push(await text(p, '#screen .in')); await tap(p, 'Put in a key', '=' + key, 'Use this key'); out.goes = [await step(p), await text(p, '#screen h2'), await text(p, '.meter')];
  // 6b. where it cannot go live, and where somebody else has to say yes: no button promises what cannot be
  await fresh(p, 'connect', 'away'); await tap(p, ...states['nothing goes live from here'][1]); out.away = [await text(p, '#screen .in'), await text(p, '.foot'), await p.locator('.foot button:disabled').count()];
  await tap(p, 'I have handed it over'); out.away.push(await text(p, '.told-once'), await p.locator('.dot.unsure').count());
  await tap(p, 'Done on a copy'); out.kept = [await text(p, '#screen .in'), await p.locator('#screen .files').count()]; await tap(p, 'I ordered, and', 'Back'); out.kept.push(await p.locator('.dot.unsure').count());
  await fresh(p, 'connect', 'theirs'); await tap(p, ...states['only they can say yes'][1]); out.theirs = [await text(p, '.asks'), await text(p, '.foot'), await p.locator('.foot .main').count()];
  // read down first, then a tap: what it did comes into sight; asked once more it says that a second email went out
  out.once = await p.evaluate(async () => { const s = document.querySelector('.told-once').innerText; for (const e of [document.scrollingElement, document.querySelector('#screen .in')]) e.scrollTop = 500; document.querySelector('#screen .foot .quiet').click(); await new Promise(r => setTimeout(r, 200)); const t = document.querySelector('.told-once'), r = t.getBoundingClientRect(), b = document.querySelector('#screen .in').getBoundingClientRect(); return [s, t.innerText, r.top >= Math.max(0, b.top) && r.bottom <= innerHeight]; });
  await tap(p, '~', 'says yes'); out.once.push(await text(p, '#screen .in'));
  // 7. by hand, when the owner does not answer
  await fresh(p, 'home', 'hand'); await tap(p, 'Make sure every', 'Undo this'); out.hand = [await p.locator('.hand').evaluate(e => e.open)];
  await tap(p, 'Undo it at', '~', 'owner, so GitHub'); out.hand.push(await p.locator('.hand').evaluate(e => e.open), await text(p, '.hand')); out.waits = [await text(p, '#screen h2'), await text(p, '#screen .in'), await p.locator('.foot .main').count()];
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

    def test_the_key_is_covered_and_never_kept(self):
        self.assertEqual(self.got["field"], ["password", "off"])
        step, wrong, focus, value = self.got["odd"]
        self.assertEqual((step, focus, value), ("key", "words", ""))
        self.assertIn("sk-ant-", wrong)
        self.assertEqual(self.got["on"][0], "reading")
        self.assertNotIn("my-secret", self.got["on"][1])          # not in the history, the page or the address

    def test_only_the_person_whose_account_it_is_lets_it_in(self):
        wrong, focus, value = self.got["bad"]
        self.assertIn("github.com/name/repository", wrong)
        self.assertEqual((focus, value), ("words", "crumb"))          # what was typed can be put right
        title, email, words = self.got["person"]
        self.assertEqual((title, email), ("The code is in maria’s own account", ""))          # the address is not taken for the email
        self.assertIn("GitHub does not even let you ask there", words)
        self.assertEqual(self.got["invited"][0], "connect")
        self.assertIn(HOST, self.got["invited"][1])
        self.assertIn("Connected", self.got["letIn"])
        self.assertIn(HOST + " let it in", self.got["letIn"])

    def test_the_scan_shows_no_red_before_it_is_known(self):
        self.assertEqual(self.got["scan"], ["Order emails may not arrive. Three more things need care.", 1, 0])
        self.assertEqual(self.got["noLines"], ["Paste a line or two first.", "words"])
        title, red, told, kept = self.got["known"]
        self.assertIn("their emails do not go out", title)
        self.assertGreater(red, 0)
        self.assertIn("blanked out", told)
        self.assertFalse(kept)

    def test_a_change_is_live_and_says_what_it_cannot_see(self):
        self.assertIn("If it stops answering", self.got["watch"])
        for words in ("What it cannot see", "Order something yourself"):
            self.assertIn(words, self.got["watch"])
            self.assertIn(words, self.got["receipt"])
        for words in ("No new errors", "9 orders", "2 orders"):
            self.assertNotIn(words, self.got["watch"] + self.got["receipt"])
        self.assertEqual(self.got["report"], ["goal", "Let my app report its errors, so that I hear when something fails."])
        self.assertEqual(self.got["hears"], ["Last hour: 9 orders, 9 emails sent, no new errors", 0, "Your app works. Two things could be better."])

    def test_connections_says_for_each_what_it_allows_whether_it_works_and_who_connected_it(self):
        self.assertEqual(len(self.got["cards"]), 3)
        for card, words in zip(self.got["cards"], (("GitHub", "Read your code"), ("Railway", "See whether your app runs"), ("Anthropic", "Think with your key", "Put in a new key"))):
            for w in (*words, "Works", " at ", "Connected by you", "Try now"):
                self.assertIn(w, card)
        told, line, shut = self.got["tried"]
        self.assertIn("Railway answers", told)
        self.assertIn("Seen just now", line)
        self.assertEqual(shut, ["Tried just now"])

    def test_after_a_new_key_and_after_disconnecting_it_says_what_is_left_to_do_there(self):
        step, told, todo = self.got["newKey"]
        self.assertEqual(step, "links")
        self.assertIn("new key works", told)
        self.assertIn("old key still works there", todo)
        self.assertEqual(self.got["done"], 0)
        self.assertEqual(self.got["none"][1], 2)
        for words in ("Authorized apps", "API keys", "at GitHub nothing is left to do"):
            self.assertIn(words, self.got["none"][0])

    def test_a_goal_without_a_key_stops_and_goes_on_from_there(self):
        asks, foot, used, words = self.got["stuck"]
        self.assertIn("there is no key for the model", asks)
        self.assertEqual(foot.split("\n"), ["Put in a key", "See how far it is"])
        self.assertIn("Nothing is lost", words)
        self.assertNotIn("later", words)
        self.assertEqual(self.got["goes"], ["working", "It is working", used])

    def test_an_undo_that_cannot_wait_can_be_done_by_hand(self):
        before, after, words = self.got["hand"]
        self.assertEqual((before, after), (False, True))
        for w in ("Rollback", "the settings of that day", "The code at GitHub still has the change"):
            self.assertIn(w, words)

    def test_where_nothing_can_go_live_no_button_or_line_says_that_it_will(self):
        words, foot, shut, told, grey = self.got["away"]
        self.assertIn("Done on a copy. We cannot put it live.", words)
        self.assertIn("another place", words)
        for never in ("waits for you", "One tap for 30 minutes", "Your bill at Railway", "Railway asks you", "Somewhere else", "After your yes"):
            self.assertNotIn(never, words)
        self.assertEqual((foot.split("\n")[0], shut, grey), ("I have handed it over", 0, 1))
        self.assertIn("kept", told)
        words, files, grey = self.got["kept"]          # it can be opened again, and the customer can say that it works
        self.assertIn("What you could write to them", words)
        self.assertEqual((files, grey), (1, 0))

    def test_once_somebody_else_was_asked_it_says_so_and_does_not_ask_again(self):
        asks, foot, strong = self.got["theirs"]
        self.assertEqual((asks.startswith("Asked. It waits for " + LONG), strong), (True, 0))
        self.assertIn("We email you when they answer.", foot)
        first, again, seen, live = self.got["once"]
        self.assertIn("We sent them an email", first)
        self.assertEqual((again, seen), (f"We sent {LONG} another email. Nothing is live, and the change waits.", True))
        self.assertIn(f"After that {LONG} has to say yes at GitHub first", live)
        title, words, strong = self.got["waits"]
        self.assertEqual((title, strong), ("The undo waits for the owner of crumb-orders", 0))
        self.assertIn("From their yes at GitHub", words)
        self.assertNotIn("GitHub asks you again", words)

    def test_a_green_tick_only_for_what_somebody_has_seen_to_work(self):
        self.assertEqual(self.got["sure"], [1, 0, "Done, and it works"])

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
