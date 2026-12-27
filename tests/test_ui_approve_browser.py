"""The question and what follows it driven in a browser (CUS-4): what a yes is given for, GitHub's page, sending back, refusing, undoing, and what broke.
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

LONG = "Say <b>sorry</b> in the email, and put this in it: https://example.org/a/very/long/address/that/has/no/space/in/it/anywhere?with=more " + "And please be friendly. " * 14
BACK, YES = ["Send it back", "=" + LONG, "Send it back", "later"], ["Put it live", "you allow it"]
# the emails are to be undone, with the backup live after them; and the emails undone, changed and live again
NEWER = ["There is no backup", "See what", "Start", "later", *YES, "30 min later", "Choose what is next", "Make sure every order", "Undo this"]
AGAIN = [*YES, "Undo now", "2 min later", "Say what was wrong", "=Two came", "Send it back", "later", *YES, "30 min later", "Choose what is next", "Undone, Wednesday"]
# every state these screens can be in, by its own taps; "=" writes, "~" opens what is folded away
STATES = {
    "the question": ("approve", []),
    "the question, a long goal of their own": ("goal", ["=" + LONG, "See what it takes", "Start", "later"]),
    "asked a second time": ("approve", BACK),
    "no right to write": ("approve", ["Put it live", "~", "owner, so GitHub"]),
    "Railway first": ("connect", ["Choose a repository", "you pick", "Go on with the code alone", "=sk-ant-example", "Use this key", "later", "Start with", "See what it takes", "Start", "later"]),
    "sending back": ("approve", ["Send it back"]),
    "sending back, nothing written": ("approve", ["Send it back", "Send it back"]),
    "sending back a second time": ("approve", [*BACK, "Send it back", "=" + LONG, "Changed after"]),
    "it works on the words": ("approve", BACK[:3]),
    "at GitHub": ("approve", ["Put it live"]),
    "being watched": ("approve", YES),
    "it broke": ("approve", [*YES, "~", "your app stops answering"]),
    "it puts that right": ("approve", [*YES, "~", "your app stops answering", "Let it put"]),
    "asked after it broke": ("approve", [*YES, "~", "your app stops answering", "Let it put", "later"]),
    "putting it back": ("approve", [*YES, "Undo now"]),
    "an undo that fails": ("approve", [*YES, "Undo now", "~", "old version does not start"]),
    "undone while it watched": ("approve", [*YES, "Undo now", "2 min later"]),
    "undone, and kept at home": ("approve", [*YES, "Undo now", "2 min later", "Back to your app"]),
    "the question about the database": ("scan", ["Home", "=Let people pick up at a time", "Give it", "See what", "Start", "later"]),
    "undo with something newer live": ("home", NEWER),
    "what was wrong": ("approve", [*YES, "Undo now", "2 min later", "Say what was wrong"]),
    "undo a past change": ("home", ["Make sure every order", "Undo this"]),
    "undo, the owner is asked": ("home", ["Make sure every order", "Undo this", "Undo it at", "~", "owner, so GitHub"]),
    "undo at GitHub": ("home", ["Make sure every order", "Undo this", "Undo it at"]),
    "a past change is undone": ("home", ["Make sure every order", "Undo this", "Undo it at", "you allow it", "2 min later"]),
    "testing before an undo": ("home", [*NEWER, "Undo it at", "you allow it"]),
    "tested, now put back": ("home", [*NEWER, "Undo it at", "you allow it", "10 min later"]),
    "a newer change needs it": ("home", [*NEWER, "Undo it at", "you allow it", "~", "newer change needs"]),
    "undone beside a newer one": ("home", [*NEWER, "Undo it at", "you allow it", "10 min later", "2 min later"]),
    "an old receipt, live again": ("approve", AGAIN),
    "what waits is checked once more": ("home", ["There is no backup", "See what", "Start", "later", "Home", "Make sure every order", "Undo this", "Undo it at", "you allow it", "2 min later", "Back", "See how far"]),
    "refused": ("approve", ["Send it back", "~", "Delete the change"]),
    "a refused one, later": ("approve", ["Send it back", "~", "Delete the change", "Make sure every order"]),
}
TWO = {"approve", "home"}          # these have two columns at the size of a computer

SCRIPT = r"""
const { chromium } = require('playwright');
const fs = require('fs');
const { base, check, sizes, states } = JSON.parse(fs.readFileSync(0, 'utf8'));
const out = { asked: [] }, errors = [];
(async () => {
  const browser = await chromium.launch({ args: ['--disable-3d-apis'] });
  const open = async (path, width = 1440, height = 900, more = {}) => {
    const c = await browser.newContext({ viewport: { width, height }, serviceWorkers: 'block', ...more });
    const p = await c.newPage();
    p.setDefaultTimeout(10000);
    p.setDefaultNavigationTimeout(30000);          // several pages load beside each other here, also on a busy box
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
      else await p.locator('#screen button, #screen label.pick', { hasText: t }).first().click();
    }
  };
  const focus = p => p.evaluate(() => { const a = document.activeElement; return a.id || a.type || a.tagName; });

  // 1. what a yes is given for: today and after, risk, undo, cost, and each line of "done when" with its proof
  let p = await open('customer?step=approve');
  out.question = await text(p, '#screen .in');
  out.foot = await text(p, '.foot');
  out.level = await p.locator('.level .on').count();
  out.files = [await p.locator('.files').isVisible()];
  await tap(p, '~'); out.files.push(await p.locator('.files li').count());
  // 2. sending back: nothing written is said at the field; the words and the ticks outlive "Not now", home and a new load
  await tap(p, 'Send it back', 'Send it back');
  out.empty = [await step(p), await text(p, '.wrong'), await focus(p), await p.locator('.told-once').count()];
  await tap(p, '=Say <b>sorry</b>', 'An email that fails');
  out.tick = [await focus(p), await p.locator('#words').inputValue(), await p.locator('.tick input').evaluateAll(all => all.map(i => i.checked))];
  await tap(p, 'Not now'); out.later = [await step(p), await text(p, '.foot .quiet')];
  await tap(p, 'Home', 'Look at the change', 'Go on with what you wrote'); await p.reload();
  out.kept = [await step(p), await p.locator('#words').inputValue(), await p.locator('.tick input').evaluateAll(all => all.map(i => i.checked))];
  await tap(p, 'Send it back');
  out.sent = [await step(p), await text(p, 'blockquote'), await p.locator('blockquote b').count()];
  await tap(p, 'later'); out.again = await text(p, '#screen .in');
  // 3. GitHub's own page, a no, then the yes; it breaks, is put back, put right, and asks again
  await tap(p, 'Put it live'); out.theirs = [await step(p), await text(p, '.top'), await p.locator('.top .logo, #screen .main').count()];
  await tap(p, '~', 'without allowing'); out.no = [await step(p), await text(p, '.told-once')];
  await tap(p, 'Put it live', 'you allow it'); out.watch = [await step(p), await text(p, '#screen .in')];
  await tap(p, '~', 'your app stops answering'); out.broke = [await step(p), await text(p, '#screen .in')];
  await tap(p, 'Let it put that right'); out.right = [await step(p), await text(p, '#screen .in')];
  await tap(p, 'later'); out.putRight = await text(p, '#screen .in');
  // 4. undone at one tap while it is watched, what was wrong, and Back
  await tap(p, 'Put it live', 'you allow it', 'Undo now'); out.undoing = [await step(p), await text(p, '#screen .in')]; await tap(p, '2 min later'); out.checked = await text(p, '#screen .marks'); await tap(p, 'Say what was wrong'); out.wrong = [await step(p), await text(p, '#screen h2'), await p.locator('.gone').count()];
  await tap(p, 'Not now'); out.wrong.push(await step(p), await text(p, '#screen h2'));
  await p.goBack(); out.wrong.push(await step(p));
  // 5. a past change is undone from home: what it mended is broken again
  await p.goto(base + 'customer?step=signin'); await p.goto(base + 'customer?step=home&past');
  await tap(p, 'Make sure every order', 'Undo this change'); out.undo = [await step(p), await text(p, '#screen .in')];
  await tap(p, 'Undo it at GitHub', 'you allow it', '2 min later'); out.undone = [await step(p), await text(p, '#screen h2'), await text(p, '.foot')];
  await tap(p, 'Back'); out.home = [await text(p, '#screen h2'), await text(p, '.did button'), await text(p, '.links .link-to')];
  out.waits = await p.evaluate(() => { const y = s => document.querySelector(s).getBoundingClientRect().top; return y('.links .link-to') < y('#words'); });
  out.strong = await text(p, '.foot .main');
  // 5b. with something newer live the test comes first, and a no names what stands in the way
  const fresh = async (step, name) => { await p.goto(base + 'customer?step=signin'); await p.goto(base + 'customer?' + name + '&step=' + step); };
  await fresh('home', 'newer'); await tap(p, ...states['testing before an undo'][1]); out.testing = await text(p, '#screen .in');
  await tap(p, '~', 'newer change needs'); out.stuck = [await step(p), await text(p, '.told-once')];
  await tap(p, 'Undo it at GitHub', 'you allow it', '10 min later'); out.tested = await text(p, '#screen .in');
  await tap(p, '2 min later'); out.beside = await text(p, '#screen .in');
  // 5c. undone, changed, live again: the old receipt says so, and home counts each token once
  await fresh('approve', 'again'); await tap(p, ...states['an old receipt, live again'][1]); out.old = await text(p, '#screen .in');
  await tap(p, 'See the one that is live'); out.old2 = await text(p, '#screen h2');
  await tap(p, 'Back'); out.sums = [await text(p, '#screen .meter'), await p.locator('.did small').allInnerTexts()];
  // 5d. an old receipt while its goal waits for a yes; and of two that wait, what is broken stands first and its button opens it
  await fresh('approve', 'waits'); await tap(p, ...states['an old receipt, live again'][1].slice(0, 8), 'Home', 'Undone, Wednesday'); out.oldWaits = await text(p, '#screen h2');
  await fresh('home', 'both'); await tap(p, ...states['undo with something newer live'][1].slice(0, -2), 'Back up the orders', 'Undo this', 'Undo it at', 'you allow it', '2 min later', 'Back', 'Make sure every order', 'Undo this', 'Undo it at', 'you allow it', '2 min later', 'Back');
  out.both = await p.locator('.links .link-to .waiting b').allInnerTexts();
  await p.locator('.links .link-to').first().locator('.quiet').first().click(); await p.goBack();
  await p.locator('.links .link-to').nth(1).locator('.quiet').first().click(); out.both.push(await text(p, '.tick'));
  // 6. refused: deleted only after a second tap
  await p.goto(base + 'customer?step=signin'); await p.goto(base + 'customer?step=approve&drop');
  await tap(p, 'Send it back'); out.drop = [await p.locator('.delete').isVisible()];
  await p.locator('.gone summary').click(); await tap(p, 'Delete the change');
  out.drop.push(await step(p), await text(p, '.told-once'), await text(p, '.did button'));
  // without Railway the yes begins there, and it says why
  await p.goto(base + 'customer?step=signin'); await p.goto(base + 'customer?step=connect&alone');
  await tap(p, ...states['Railway first'][1]); out.alone = [await text(p, '.foot .main'), await text(p, '.then li'), await p.locator('.then li').count()];
  await p.context().close();

  // 7. at the size of a computer; it runs beside the phones, in pages of its own
  out.full = [];
  const computer = async () => {
    const p = await open('customer?size=full&step=approve', 1280, 720);
    for (const [name, [first, taps]] of Object.entries(states)) for (const width of [1440, 960]) {
      await p.setViewportSize({ width, height: 900 });
      await p.goto(base + 'customer?size=full&' + (name + width).replace(/\W/g, '') + '&step=' + first); await tap(p, ...taps);
      out.full.push([name, width, await step(p), await p.evaluate(() => {
        const box = s => { const e = document.querySelector(s); return e && e.getBoundingClientRect(); }, a = box('#screen .a'), b = box('#screen .b'), f = box('#screen .foot'), w = box('#screen');
        const wide = [...document.querySelectorAll('#screen *')].filter(e => e.getBoundingClientRect().right > w.right + 1).length;
        return { beside: b ? a.right <= b.left + 1 : null, under: f.top >= a.bottom - 1 && f.bottom <= w.bottom + 1, wide, page: document.documentElement.scrollWidth <= innerWidth };
      })]);
    }
    await p.context().close();
  };

  // 8. a phone: what one decides on is seen before the first scroll, and the phone check in every state at every size
  const phone = { isMobile: true, hasTouch: true, deviceScaleFactor: 2 };
  p = await open('customer?step=approve', 390, 844, phone);
  out.first = []; out.long = [];
  const seen = () => p.evaluate(() => { const foot = document.querySelector('.foot').getBoundingClientRect().top; return [...document.querySelectorAll('.turn, .facts>div')].map(e => e.getBoundingClientRect().bottom <= foot); });
  // each of the four goals, and one in their own words that is long
  for (const goal of ['mail', 'backup', 'speed', 'pickup']) {
    await p.evaluate(goal => { const s = Journey.opened('approve', null).state; history.replaceState({ state: { ...s, goal } }, ''); }, goal);
    await p.reload(); await p.waitForSelector('#page[aria-busy=false]'); out.first.push([goal, await seen()]);
  }
  await p.evaluate(words => { const s = Journey.opened('approve', null).state; history.replaceState({ state: { ...s, words } }, ''); }, 'Make the emails arrive again. '.repeat(12));
  await p.reload(); await p.waitForSelector('#page[aria-busy=false]');
  const tall = () => p.evaluate(() => Math.round(document.querySelector('.asks h2').clientHeight / parseFloat(getComputedStyle(document.querySelector('.asks h2')).lineHeight)));
  out.long.push(await tall()); await p.locator('.asks .all-of-it').tap(); out.long.push(await tall(), await text(p, '.asks .all-of-it'));
  await p.context().close();
  const run = '(' + fs.readFileSync(check, 'utf8') + ')()', kept = [];
  out.checks = [];
  p = await open('customer');
  for (const [name, [first, taps]] of Object.entries(states)) {
    await p.goto(base + 'customer?' + name.replace(/\W/g, '') + '&step=' + first); await tap(p, ...taps);
    kept.push([name, await step(p), await p.evaluate(() => history.state)]);
  }
  await p.context().close();
  const left = [...sizes], lane = async () => {
    while (left.length) {
      const [width, height, deviceScaleFactor] = left.shift(), p = await open('customer', width, height, { ...phone, deviceScaleFactor });
      for (const [name, step, state] of kept) {
        await p.evaluate(([step, state]) => { history.replaceState(state, '', '?step=' + step); dispatchEvent(new PopStateEvent('popstate', { state })); scrollTo(0, 0); }, [step, state]);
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
        given = {"base": f"http://127.0.0.1:{httpd.server_address[1]}/", "check": str(CHECK), "sizes": cls.sizes, "states": STATES}
        try:
            run = subprocess.run(["node", "-e", SCRIPT], input=json.dumps(given), capture_output=True, text=True, timeout=420,
                                 env={**os.environ, "NODE_PATH": str(MODULES)})
        finally:
            httpd.shutdown()
            httpd.server_close()
        if run.returncode:
            raise AssertionError(run.stderr[-2000:])
        cls.got = json.loads(run.stdout)

    def test_the_question_says_what_a_yes_is_given_for(self):
        for words in ("The app calls an address that is closed.", "The email comes within a minute.", "At worst: an email comes twice", "One tap for 30 minutes", "After that GitHub asks you first", "13.2M of 20M tokens", "GitHub then lets it change anything in it",
                      "Your bill at Railway stays as it is.", "A test order got its email after 8 seconds", "We made one fail", "214 checks passed, 6 of them new", "GitHub asks you", "Prices, payments"):
            self.assertIn(words, self.got["question"])
        self.assertIn("Next, GitHub asks for your yes.", self.got["foot"])
        self.assertEqual((self.got["level"], self.got["files"]), (1, [False, 5]))

    def test_on_a_phone_what_one_decides_on_is_seen_before_the_first_scroll(self):
        for goal, seen in self.got["first"]:
            with self.subTest(goal):
                self.assertEqual(seen, [True] * 4)          # today and after, risk, undo, cost

    def test_a_long_goal_is_cut_and_shown_whole_at_a_tap(self):
        cut, whole, words = self.got["long"]
        self.assertEqual((cut, words), (3, "Show less"))
        self.assertGreater(whole, 5)

    def test_sending_back_needs_words_and_keeps_them(self):
        g = self.got
        self.assertEqual(g["empty"], ["sendback", "Write what should be different. One sentence is enough.", "words", 0])
        self.assertEqual(g["tick"], ["checkbox", "Say <b>sorry</b>", [False, True, False]])          # a tick takes no word away
        self.assertEqual(g["later"], ["approve", "Go on with what you wrote"])
        self.assertEqual(g["kept"], ["sendback", "Say <b>sorry</b>", [False, True, False]])

    def test_what_was_sent_is_text_and_comes_back_first(self):
        step, words, bold = self.got["sent"]
        self.assertEqual((step, bold), ("working", 0))
        self.assertIn("Say <b>sorry</b>", words)
        self.assertIn("About: An email that fails is tried three more times", words)
        again = self.got["again"]
        self.assertIn("Changed as you asked. It waits for you.", again)
        self.assertLess(again.index("You said"), again.index("After your yes"))
        self.assertNotIn("Changed after your words", again)          # their words stand there once
        self.assertIn("15.3M of 20M tokens", again)
        self.assertIn("What you sent back is now a check of its own", again)

    def test_github_asks_on_a_page_of_its_own_and_a_no_puts_nothing_live(self):
        self.assertEqual(self.got["theirs"], ["github-live", "GitHub’s own page", 0])
        self.assertEqual(self.got["no"][0], "approve")
        self.assertIn("Nothing went live", self.got["no"][1])

    def test_without_railway_the_yes_begins_there(self):
        button, first, steps = self.got["alone"]
        self.assertEqual((button, steps), ("Connect Railway first", 4))
        self.assertIn("nobody would notice if it stops", first)

    def test_what_breaks_is_put_back_and_put_right(self):
        step, words = self.got["watch"]
        self.assertEqual(step, "watching")
        self.assertRegex(words, r"Until \d\d:\d\d one tap takes it back")
        step, words = self.got["broke"]
        self.assertEqual(step, "receipt")
        for told in ("Something broke, so it put the old version back", "Your app did not answer any more.", "can put that right", "about 2.1M more"):
            self.assertIn(told, words)
        step, words = self.got["right"]
        self.assertEqual(step, "working")
        self.assertIn("It puts that right", words)
        self.assertNotIn("your words", words.lower())
        self.assertIn("Put right. It waits for you.", self.got["putRight"])
        self.assertIn("Starting your app with this change is now a check of its own.", self.got["putRight"])

    def test_after_an_undo_it_asks_what_was_wrong(self):
        self.assertEqual(self.got["wrong"], ["sendback", "Say what was wrong", 0, "receipt", "Undone. Your app is as it was.", "sendback"])

    def test_undoing_takes_two_minutes_and_is_checked(self):
        step, words = self.got["undoing"]
        self.assertEqual(step, "undoing")
        self.assertIn("Until then your customers still see the new one.", words)
        self.assertIn("Your app answers", self.got["checked"])

    def test_a_past_change_is_undone_with_a_new_yes(self):
        step, words = self.got["undo"]
        self.assertEqual(step, "undo")
        for told in ("so order emails may not arrive", "Emails that were sent stay sent.", "It uses no tokens", "GitHub asks you again"):
            self.assertIn(told, words)
        self.assertEqual(self.got["undone"], ["receipt", "Undone. Your app is as it was.", "Back"])
        self.assertEqual(self.got["home"][0], "Your app runs, but order emails may not arrive.")
        self.assertIn("Undone, Wednesday", self.got["home"][1])
        self.assertIn("What it did is kept.", self.got["home"][2])

    def test_what_waits_and_is_broken_stands_before_the_empty_field(self):
        self.assertEqual((self.got["waits"], self.got["strong"]), (True, "Say what was wrong with the emails"))

    def test_with_something_newer_live_it_tests_before_it_undoes(self):
        self.assertIn("First it tests your app without this change", self.got["testing"])
        self.assertIn("Nothing in your live app has changed yet.", self.got["testing"])
        step, told = self.got["stuck"]
        self.assertEqual(step, "undo")
        self.assertIn("“Back up the orders every night, and prove that a backup can be restored”, live since Thursday, needs this one", told)
        self.assertIn("Your app works without this change", self.got["tested"])
        self.assertIn("Undone. Everything else it did stays live.", self.got["beside"])
        self.assertIn("Your app answers", self.got["beside"])

    def test_an_old_receipt_says_that_it_is_live_again(self):
        self.assertIn("Undone on Wednesday. Live since Thursday.", self.got["old"])
        self.assertNotIn("Your app calls the closed address again", self.got["old"])
        self.assertEqual(self.got["old2"], "Live, and your app answers")
        month, lines = self.got["sums"]
        self.assertIn("15.3M of 60M", month)
        self.assertEqual(lines, ["Live, Thursday. 2.1M tokens more, 15.3M in all", "Undone, Wednesday. 13.2M tokens"])

    def test_of_what_waits_the_broken_one_comes_first(self):
        first, second, opened = self.got["both"]
        self.assertIn("Make sure every order gets its email", first)
        self.assertIn("Back up", second)
        self.assertIn("copied every night", opened)          # each card opens its own work
        self.assertEqual(self.got["oldWaits"], "Undone on Wednesday. It was changed, and waits for you.")

    def test_a_change_is_refused_after_a_second_tap(self):
        seen, step, told, line = self.got["drop"]
        self.assertEqual((seen, step), (False, "home"))
        self.assertIn("The 13.2M tokens stay used.", told)
        self.assertIn("Not put live, work deleted", line)

    def test_at_the_size_of_a_computer(self):
        self.assertEqual(len(self.got["full"]), 2 * len(STATES))
        for name, width, step, f in self.got["full"]:
            with self.subTest(state=name, width=width):
                self.assertEqual(f, {"beside": True if step in TWO else None, "under": True, "wide": 0, "page": True})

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
