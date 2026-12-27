"""The customer's home and "give it a goal" driven in a browser (CUS-3): their own words, the one question, what they add, the limits, what waits, a past receipt.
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

# a way to each state that home and the goal's screens can be in, by its own taps; "=" writes a goal, "+" adds a line
MINE = "Let people choose when they pick up"
SECOND = ["There is no backup", "See what it takes", "Start", "Home"]
# a red line from the log at Railway: from then on it is known that the emails do not go out
FAILS = ["Does something fail", "=ERROR email to a customer not sent", "Read these lines"]
# every goal that is left
ALL = ["When something fails", "See what it takes", "Keep it", "There is no backup", "See what it takes", "Keep it", "The order page is slow", "See what it takes", "Keep it"]
STATES = {
    "home": ("home", []),
    "nothing done yet": ("scan", ["Home"]),
    "empty field": ("home", ["Give it this goal"]),
    "at work, one waits": ("home", ["=" + MINE, "Give it this goal", "See what it takes", "Keep it", *SECOND]),
    "waits for a yes": ("home", [*SECOND, "Example: "]),
    "at the limit, writing": ("home", ["There is no backup", "See what it takes", "10M", "Start", "Home", "Example: ", "Write the next"]),
    "stopped": ("home", ["There is no backup", "See what it takes", "10M", "Start", "later", "Stop here", "Back to your app"]),
    "at work, emails broken": ("scan", [*FAILS, "There is no backup", "Start with", "See what it takes", "Start", "Home"]),
    "the emails watched": ("scan", ["Start with", "See what it takes", "Start", "later", "Put it live", "you allow it", "Home"]),
    "all goals taken": ("home", [*ALL, "=" + MINE + ", and " + "show it on every note " * 20, "Give it this goal", "See what it takes", "Keep it"]),
    "no goal left": ("home", [*ALL, "=" + MINE, "Give it this goal", "See what it takes", "Keep it", "=Gift cards", "Give it this goal"]),
    "past receipt": ("home", ["Make sure every order"]),
    "question": ("home", ["=Make it better", "Give it this goal"]),
    "goal with more": ("home", ["=Make it better", "Give it this goal", "Customers choose", "Add one", "+I see it on my own phone, also when the sun shines on it"]),
    "goal, adding": ("home", ["There is no backup", "Add one"]),
    "budget": ("home", ["=" + MINE, "Give it this goal", "See what it takes"]),
}

SCRIPT = r"""
const { chromium } = require('playwright');
const fs = require('fs');
const { base, check, sizes, states, mine, fails } = JSON.parse(fs.readFileSync(0, 'utf8'));
const out = { asked: [] }, errors = [];
(async () => {
  const browser = await chromium.launch({ args: ['--disable-3d-apis'] });
  const open = async (path, width = 1440, height = 900, more = {}) => {
    const c = await browser.newContext({ viewport: { width, height }, serviceWorkers: 'block', ...more });
    const p = await c.newPage();
    p.setDefaultTimeout(10000);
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
      else if (t[0] === '+') { await p.locator('#more').fill(t.slice(1)); await p.keyboard.press('Enter'); }
      else await p.locator('#screen button, #screen label.pick, #screen .lines summary', { hasText: t }).first().click();
    }
  };
  const focus = p => p.evaluate(() => { const a = document.activeElement; return a.id || a.dataset.add || a.tagName; });

  // 1. home: one true sentence, the map with the same numbers as the list, the month, what it did
  let p = await open('customer?step=home');
  out.home = [await text(p, '#screen h2'), await p.locator('.amap .n').allTextContents(), await p.locator('.picks .to i').allInnerTexts(), await text(p, '.meter'), await p.locator('.did button').count()];
  out.lit = await p.evaluate(() => document.querySelector('li.on .open').dataset.step);
  // nothing written: it says so at the field, which has the cursor
  await tap(p, 'Give it this goal');
  out.empty = [await step(p), await text(p, '.wrong'), await focus(p), await p.locator('.told-once').count()];
  // 2. their own words, as text; a line of their own on each list, one taken off again
  const words = mine + ' <b>cakes</b>';
  await tap(p, '=' + words, 'Give it this goal');
  out.goal = [await step(p), await p.locator('#words').inputValue(), await text(p, '#screen h2')];
  await tap(p, 'Add one'); out.adding = await focus(p);
  await tap(p, '+I see it on <i>my</i> phone'); out.added = [await focus(p), await p.locator('.own span').allInnerTexts(), await p.locator('.own i').count()];
  await p.locator('[data-add=leave]').click(); await tap(p, '+The words of the emails');
  await p.locator('[data-add=leave]').click(); await tap(p, '+A mistake');
  await p.locator('.drop[aria-label="Remove: A mistake"]').click();
  out.own = await p.locator('.own span').allInnerTexts();
  await p.reload(); out.reload = await p.locator('.own span').allInnerTexts();
  // 3. the limits: this goal's, the month's, and what stops it
  await tap(p, 'See what it takes');
  out.budget = [await text(p, '.for-goal'), await p.locator('.meter').innerText(), await text(p, '#screen .b')];
  await tap(p, '30M');
  out.thirty = [await p.locator('.meter').innerText(), await text(p, '#screen .b .marks')];
  // 4. kept for later, then beside another goal at work, then started at a tap
  await tap(p, 'Keep it for later');
  out.kept = [await step(p), await text(p, '.told-once'), await text(p, '.links .link-to')];
  await tap(p, 'There is no backup', 'See what it takes', 'Start', 'Home');
  out.busy = [await text(p, '#screen h2'), await p.locator('#words').count(), await text(p, '.links .link-to'), await p.locator('.part.change').count()];
  await tap(p, 'Example: ');
  out.asks = [await text(p, '.asks'), await text(p, '.foot')];
  await tap(p, 'Look at the change', 'Put it live', 'you allow it', 'Home', 'Example: ');
  out.proved = [await text(p, '.told-once'), await p.locator('.did button').count(), await p.locator('.dot.mended').count(), await text(p, '#screen h2')];
  await tap(p, 'Open and start', 'Start', 'later');
  out.approve = await text(p, '#screen .in');
  // 5. a past receipt, and Back
  await tap(p, 'Home', 'Back up the orders');
  out.past = [await step(p), await text(p, '#screen .in'), await text(p, '.foot')];
  await p.goBack(); out.back = [await step(p), await text(p, '.asks')];
  // 6. the question
  await p.goto(base + 'customer?step=signin'); await p.goto(base + 'customer?step=home&fresh');
  await tap(p, '=Make it better', 'Give it this goal');
  out.ask = [await step(p), await text(p, 'blockquote'), await p.locator('.picks .to').allInnerTexts(), await text(p, '#note')];
  await tap(p, 'None of these');
  out.other = [await step(p), await p.locator('#words').inputValue()];
  await tap(p, 'Go on', 'Customers choose');
  out.answer = [await step(p), await text(p, '#screen .fine'), await p.locator('#words').inputValue()];
  // 7. a month that is nearly used: what does not fit cannot be tapped
  await p.goto(base + 'customer?step=home&month');
  await p.evaluate(() => { const s = history.state || {}; const state = JSON.parse(JSON.stringify(Journey.opened('home', null).state)); state.log[0].used = 45; history.replaceState({ ...s, state }, ''); });
  await p.reload();
  await tap(p, 'There is no backup', 'See what it takes');
  out.tight = [await p.locator('.seg button').evaluateAll(all => all.map(b => b.disabled)), await text(p, '.told'), await p.locator('.foot .main').isDisabled()];
  await p.evaluate(() => { const s = history.state; s.state.log[0].used = 55; history.replaceState(s, ''); });
  await p.reload();
  out.none = [await text(p, '.told'), await p.locator('.foot .main').isDisabled()];
  // 7b. what the design review found: the strong button deals with what is broken, no typed word is lost, paid work goes only after a second tap
  const fresh = async (step, name) => { await p.goto(base + 'customer?step=signin'); await p.goto(base + 'customer?' + name + '&step=' + step); };
  const strong = () => text(p, '.foot .main');
  await fresh('scan', 'broken'); await tap(p, 'Home'); out.unsure = [await strong(), await text(p, '#screen h2'), await p.locator('#screen .bad').count()];
  await fresh('scan', 'broken2'); await tap(p, ...fails, 'Home');
  out.broken = [await strong()];
  await p.locator('#words').fill('Gift cards'); out.broken.push(await strong(), await focus(p));
  await p.locator('#words').fill(''); out.broken.push(await strong());
  await tap(p, 'Fix the order'); out.broken.push(await step(p), await p.locator('#words').inputValue());
  await fresh('scan', 'other'); await tap(p, ...fails, 'There is no backup', 'Start with', 'See what it takes', 'Start', 'Home');
  out.still = [await text(p, '#screen h2'), await p.evaluate(() => document.querySelector('.find .bad').getBoundingClientRect().bottom < document.querySelector('blockquote').getBoundingClientRect().top), await text(p, '#screen .b')];
  await fresh('home', 'typed'); await tap(p, '=Gift cards', 'There is no backup', 'Add one');
  await p.locator('#more').fill('Every Monday'); await p.locator('[data-add=leave]').click(); await p.locator('#more').fill('The menu');
  await tap(p, 'See what it takes'); out.flushed = await text(p, '#screen .b');
  await p.goBack(); out.again = await p.locator('.own span').allInnerTexts(); await tap(p, 'See what it takes'); out.again.push(await text(p, '#screen .b'));
  await tap(p, 'Keep it'); out.draft = await p.locator('#words').inputValue();
  await tap(p, 'Remove'); out.removed = [await p.locator('.links .link-to').count(), await text(p, '.told-once')];
  await tap(p, 'Put it back'); out.removed.push(await p.locator('.links .link-to').count(), await p.locator('.told-once').count());
  // a question about a goal keeps that goal's words beside it, also with the emails broken
  await fresh('scan', 'about'); await tap(p, ...fails, 'There is no backup', 'Start with', 'See what it takes', '10M', 'Start', 'Home', 'Example: ');
  out.about = [await p.evaluate(() => { const y = s => document.querySelector(s).getBoundingClientRect().top; return y('.asks') < y('blockquote') && y('blockquote') < y('.find .bad'); })];
  await tap(p, 'See what is left'); out.about.push(await text(p, 'blockquote'));
  await fresh('home', 'stop'); await tap(p, 'There is no backup', 'See what it takes', '10M', 'Start', 'later', 'Stop here', 'Back to your app');
  out.paid = [await p.locator('.link-to button', { hasText: 'Remove' }).count(), await p.locator('.link-to .delete').isVisible()];
  await p.locator('.link-to summary').click(); out.paid.push(await text(p, '.link-to .gone')); await p.locator('.link-to .delete').click();
  out.paid.push(await p.locator('.links .link-to').count(), await text(p, '#screen .meter'));
  const taken = states['all goals taken'][1];
  await fresh('home', 'taken'); await tap(p, ...taken);
  out.taken = [await strong(), await p.locator('#words').count(), await p.locator('.a .later').innerText(), await p.locator('.links .link-to').count()];
  out.order = await p.evaluate(() => document.querySelector('.a .later').getBoundingClientRect().top > [...document.querySelectorAll('.links .link-to')].at(-1).getBoundingClientRect().bottom);
  out.lines = await p.evaluate(() => Math.max(...[...document.querySelectorAll('.waiting b')].map(b => Math.round(b.clientHeight / parseFloat(getComputedStyle(b).lineHeight)))));
  await p.locator('.links .link-to').last().locator('button', { hasText: 'Open' }).click(); await tap(p, '10M', 'Start', 'later');
  out.cut = await p.evaluate(() => { const q = document.querySelector('blockquote p'); return [document.querySelector('#screen .in').dataset.step, Math.round(q.clientHeight / parseFloat(getComputedStyle(q).lineHeight)), q.scrollHeight > q.clientHeight]; });
  await p.goBack(); await p.goBack(); await p.goBack();
  await tap(p, '=Gift cards', 'Give it this goal'); out.end = [await step(p), await text(p, '#screen h2')];
  await p.context().close();

  // 8. at the size of a computer, on a low window too: two columns, the button seen, nothing outside
  out.full = [];
  p = await open('customer?size=full&step=home', 1280, 720);
  for (const [name, [first, taps]] of Object.entries(states)) for (const width of [1440, 960]) {
    await p.setViewportSize({ width, height: 800 });
    await p.goto(base + 'customer?size=full&' + (name + width).replace(/\W/g, '') + '&step=' + first); await tap(p, ...taps);
    out.full.push([name, width, await p.evaluate(() => {
      const box = s => { const e = document.querySelector(s); return e && e.getBoundingClientRect(); }, a = box('#screen .a'), b = box('#screen .b'), f = box('#screen .foot'), w = box('#screen');
      const wide = [...document.querySelectorAll('#screen *')].filter(e => e.getBoundingClientRect().right > w.right + 1).length;
      return { beside: b ? a.right <= b.left + 1 : null, under: f.top >= a.bottom - 1 && f.bottom <= w.bottom + 1, wide, page: document.documentElement.scrollWidth <= innerWidth };
    })]);
  }
  await p.context().close();

  // 9. a phone: home after the path, the button under the thumb, and the phone check in every state at every size
  const phone = { isMobile: true, hasTouch: true, deviceScaleFactor: 2 };
  p = await open('customer', 390, 844, phone);
  await p.locator('.open[data-step=home]').tap();
  out.phone = [await step(p), await p.evaluate(() => { const r = document.querySelector('#screen .main').getBoundingClientRect(); return r.top > innerHeight / 2 && r.bottom < innerHeight; })];
  // from far down the page an empty goal leads up to the field
  await p.waitForTimeout(560);          // a tap sooner than that after a screen came is held to be the second of two (customer.js, UNREAD)
  await p.evaluate(() => scrollTo(0, 9999)); await p.locator('#screen .main').tap();
  out.up = await p.evaluate(() => { const r = document.querySelector('#words').getBoundingClientRect(); return r.top >= 0 && r.bottom <= document.querySelector('.foot').getBoundingClientRect().top; });
  await p.context().close();
  const run = '(' + fs.readFileSync(check, 'utf8') + ')()';
  out.checks = [];
  // every state is walked to once; each size then opens it from the browser's history, as Back does
  p = await open('customer');
  const kept = [];
  for (const [name, [first, taps]] of Object.entries(states)) {
    await p.goto(base + 'customer?' + name.replace(/\W/g, '') + '&step=' + first); await tap(p, ...taps);
    kept.push([name, await step(p), await p.evaluate(() => history.state), taps.at(-1) === 'Add one']);
  }
  await p.context().close();
  const left = [...sizes], lane = async () => {
    while (left.length) {
      const [width, height, deviceScaleFactor] = left.shift(), p = await open('customer', width, height, { ...phone, deviceScaleFactor });
      for (const [name, step, state, adding] of kept) {
        await p.evaluate(([step, state]) => { history.replaceState(state, '', '?step=' + step); dispatchEvent(new PopStateEvent('popstate', { state })); scrollTo(0, 0); }, [step, state]);
        if (adding) await p.locator('[data-add=more]').click();
        await p.evaluate(() => document.querySelectorAll('details').forEach(d => { d.open = true; }));
        out.checks.push([width, height, name, await p.evaluate(() => document.querySelector('#screen .in').dataset.step) === step, (await p.evaluate(run)).faults]);
      }
      await p.context().close();
    }
  };
  await Promise.all([lane(), lane(), lane()]);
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
        given = {"base": f"http://127.0.0.1:{httpd.server_address[1]}/", "check": str(CHECK), "sizes": cls.sizes, "states": STATES, "mine": MINE, "fails": FAILS}
        try:
            run = subprocess.run(["node", "-e", SCRIPT], input=json.dumps(given), capture_output=True, text=True, timeout=420,
                                 env={**os.environ, "NODE_PATH": str(MODULES)})
        finally:
            httpd.shutdown()
            httpd.server_close()
        if run.returncode:
            raise AssertionError(run.stderr[-2000:])
        cls.got = json.loads(run.stdout)

    def test_home_says_how_the_app_is_and_what_it_did(self):
        title, on_map, listed, month, did = self.got["home"]
        self.assertEqual(title, "Your app runs. Three things could be better.")
        self.assertEqual((sorted(on_map), listed), (["1", "2", "3"], ["1", "2", "3"]))
        self.assertIn("13.2M of 60M tokens used", month)
        self.assertEqual((did, self.got["lit"]), (1, "home"))

    def test_an_empty_goal_is_asked_for_at_the_field(self):
        self.assertEqual(self.got["empty"], ["home", "Write what it should do first. One sentence is enough.", "words", 0])
        self.assertTrue(self.got["up"])

    def test_their_words_stay_text_and_theirs(self):
        self.assertEqual(self.got["goal"], ["goal", MINE + " <b>cakes</b>", "Did it understand you?"])
        self.assertEqual(self.got["added"], ["more", ["I see it on <i>my</i> phone"], 0])

    def test_what_they_add_stays_and_what_they_take_off_goes(self):
        self.assertEqual(self.got["adding"], "more")
        self.assertEqual(self.got["own"], ["I see it on <i>my</i> phone", "The words of the emails"])
        self.assertEqual(self.got["reload"], self.got["own"])

    def test_the_budget_shows_both_limits_and_what_stops_it(self):
        words, month, beside = self.got["budget"]
        self.assertEqual(words, f"“{MINE} <b>cakes</b>”")
        self.assertIn("13.2M of 60M tokens used, up to 33.2M with this goal", month)
        for told in ("When it reaches 20M", "The words of the emails", "Touch the live app: that needs your word"):
            self.assertIn(told, beside)
        self.assertIn("up to 43.2M", self.got["thirty"][0])
        self.assertIn("When it reaches 30M", self.got["thirty"][1])

    def test_a_goal_waits_until_it_is_started(self):
        step, told, card = self.got["kept"]
        self.assertEqual((step, told), ("home", "Kept for later. Nothing has started and nothing is used."))
        self.assertIn("Not started. Its limit is 30M.", card)
        title, fields, card, marked = self.got["busy"]
        self.assertEqual((title, fields, marked), ("It is working on your goal", 0, 1))
        self.assertNotIn("start", card.split("Not started")[1])          # nothing else can start now

    def test_home_leads_to_what_waits_and_tells_the_proof(self):
        self.assertIn("Ready. It waits for you.", self.got["asks"][0])
        self.assertEqual(self.got["asks"][1], "Look at the change")
        self.assertEqual(self.got["proved"], ["Live, and your app answers. On its own copy: 500 of 500 made-up orders came back.", 2, 2, "Your app runs. Two things could be better."])

    def test_what_they_asked_for_is_in_what_they_approve(self):
        for words in ("Also checked, as you asked", "I see it on <i>my</i> phone", "The words of the emails", MINE):
            self.assertIn(words, self.got["approve"])

    def test_a_past_receipt_and_back(self):
        step, words, foot = self.got["past"]
        self.assertEqual((step, foot.split("\n")[0]), ("receipt", "Back"))
        self.assertIn("Live since Thursday", words)
        self.assertNotIn("It may now", words)          # another goal waits: what it may do now is not this receipt's to say
        self.assertEqual(self.got["back"][0], "home")

    def test_one_question_then_a_goal_that_can_be_checked(self):
        step, words, answers, note = self.got["ask"]
        self.assertEqual((step, words), ("ask", "Make it better"))
        self.assertEqual(answers, ["I hear when something fails", "No order can get lost", "The order page opens faster", "Customers choose when they pick up"])
        self.assertIn("knows only these goals", note)
        self.assertEqual(self.got["other"], ["own", "Make it better"])
        self.assertEqual((self.got["answer"][0], self.got["answer"][2]), ("goal", "Let customers choose when they pick up their order."))
        self.assertIn("You wrote “Make it better”", self.got["answer"][1])

    def test_what_the_month_has_no_room_for_cannot_be_chosen(self):
        self.assertEqual((self.got["tight"][0], self.got["tight"][2]), ([False, True, True], False))
        self.assertIn("You have 15M left this month.", self.got["tight"][1])
        self.assertEqual(self.got["none"][1], True)
        self.assertIn("Nothing can start", self.got["none"][0])

    def test_the_strong_button_deals_with_what_is_broken_until_something_is_written(self):
        self.assertEqual(self.got["broken"], ["Fix the order emails", "Give it this goal", "words", "Fix the order emails", "goal", "Make sure every order gets its email, and show me if one fails."])
        self.assertEqual(self.got["unsure"], ["See to the order emails", "Your app runs, but order emails may not arrive.", 0])          # not known, so not red
        title, above, beside = self.got["still"]
        self.assertEqual((title, above), ("Order emails still do not go out. It is working on another goal.", True))
        self.assertIn("Nothing finished yet. One goal is at work.", beside)

    def test_no_word_they_typed_is_lost(self):
        for words in ("Done only when also, as you asked", "Every Monday", "The menu"):
            self.assertIn(words, self.got["flushed"])          # neither was added by its own button
        self.assertEqual(self.got["again"][:2], ["Every Monday", "The menu"])          # nor by Back
        self.assertIn("Every Monday", self.got["again"][2])
        self.assertEqual(self.got["draft"], "Gift cards")

    def test_a_question_about_a_goal_names_that_goal(self):
        self.assertEqual(self.got["about"], [True, "Back up the orders every night, and prove that a backup can be restored."])

    def test_a_goal_taken_off_can_be_put_back_and_paid_work_is_deleted_only_after_a_second_tap(self):
        self.assertEqual(self.got["removed"], [0, "Taken off your list.", 1, 0])
        remove, seen, words, cards, month = self.got["paid"]
        self.assertEqual((remove, seen, cards), (0, False, 0))
        self.assertIn("The 10M tokens stay used.", words)
        self.assertIn("23.2M of 60M", month)

    def test_with_every_goal_taken_home_is_still_home(self):
        self.assertEqual(self.got["taken"], ["Open the first one", 1, "Example: start again", 4])
        self.assertTrue(self.got["order"])          # the example’s button stands under what is the customer’s
        self.assertEqual(self.got["lines"], 3)          # a long goal is cut there
        self.assertEqual(self.got["cut"], ["limit", 3, True])          # and where it asks for more
        self.assertEqual(self.got["end"], ["ask", "The example ends here"])

    def test_at_the_size_of_a_computer(self):
        self.assertEqual(len(self.got["full"]), 2 * len(STATES))
        one = {"no goal left", "past receipt", "question", "at the limit, writing"}
        for name, width, f in self.got["full"]:
            with self.subTest(state=name, width=width):
                self.assertEqual(f, {"beside": None if name in one else True, "under": True, "wide": 0, "page": True})

    def test_a_phone_opens_home_from_the_path(self):
        self.assertEqual(self.got["phone"], ["home", True])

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
