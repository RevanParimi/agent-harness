"""The customer's journey driven in a browser (CUS-1): the straight way, the ways off it, Back, a new load, a phone, and that nothing is asked for.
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

STEPS = ["signin", "connect", "key", "reading", "scan", "goal", "budget", "working", "approve", "watching", "receipt"]
SUBS = ["github-in", "email", "mailed", "github-who", "github-code", "whose", "railway", "account", "limit", "sendback", "github-live", "undo", "undoing", "github-undo"]          # screens between, with an address of their own
ALLOW, PICK, RAILWAY = "Example: you allow it", "Example: you pick crumb-orders", "Connect Railway"
WAY = ["Continue with GitHub", ALLOW, "Choose a repository", PICK, RAILWAY, PICK, "Next: a key for the model", "=sk-ant-example", "Use this key", "6 min later", "Start with this one", "See what it takes", "Start",
       "2 h 11 min later", "Put it live", ALLOW, "30 min later"]
SEEN = ["github-in", "connect", "github-code", "connect", "railway", "connect", *STEPS[2:9], "github-live", *STEPS[9:]]
OF = {"github-in": "signin", "email": "signin", "mailed": "signin", "github-who": "connect", "github-code": "connect", "whose": "connect", "railway": "connect", "account": "connect", "limit": "working", "sendback": "approve", "github-live": "approve", "undo": "receipt", "undoing": "receipt", "github-undo": "receipt"}

SCRIPT = r"""
const { chromium } = require('playwright');
const fs = require('fs');
const { base, check, sizes, steps, subs, words: way } = JSON.parse(fs.readFileSync(0, 'utf8'));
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
    p.on('request', r => out.asked.push(r.method() + ' ' + r.url().replace(base, '').replace(/\?.*/, '')));
    await p.goto(base + path);
    await p.waitForSelector('#page[aria-busy=false]');
    return p;
  };
  const text = (p, s) => p.locator(s).first().innerText();
  const tap = (p, words) => p.locator('#screen .foot button', { hasText: words }).click();
  const key = async p => { await p.locator('#words').fill('sk-ant-example'); await tap(p, 'Use this key'); };
  const at = p => p.evaluate(() => [new URLSearchParams(location.search).get('step'), document.querySelector('#screen .in').dataset.step, document.querySelector('.open[aria-current]').dataset.step]);

  // 1. a computer: the path and the first screen beside each other; the straight way by the screen's own buttons
  let p = await open('customer');
  out.head = [await text(p, 'h1'), await text(p, '#sub')];
  out.first = await p.evaluate(() => [document.querySelector('#screen .in').dataset.step, document.querySelectorAll('#path li').length]);
  out.way = [];
  for (const words of way) {
    if (words[0] === '=') { await p.locator('#words').fill(words.slice(1)); continue; }
    await tap(p, words);
    out.way.push(await at(p));
  }
  out.receipt = await text(p, '#screen .in');
  out.focus = await p.evaluate(() => document.activeElement.tagName);
  out.whole = await p.evaluate(() => { const r = document.querySelector('#stage').getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight + 1; });
  await p.goBack(); out.back = await at(p);
  await p.goBack(); out.back2 = await at(p);

  // 2. a choice is still there after Back and after a new load
  await p.goto(base + 'customer?step=scan');
  await p.locator('.find').nth(2).click();
  await tap(p, 'Start with this one');
  await p.locator('#words').fill('Keep my orders safe <b>please</b>');
  await tap(p, 'See what it takes');
  await p.locator('.seg button', { hasText: '10M' }).click();
  out.low = await text(p, '.told');
  out.focusKept = await p.evaluate(() => document.activeElement.textContent);
  await p.reload();
  out.kept = [await p.locator('.seg [aria-pressed=true]').innerText(), await text(p, '.big')];
  out.own = await text(p, '#note');
  // 3. the limit is reached: it stops, asks, and goes on
  await tap(p, 'Start'); await tap(p, 'later');
  out.limit = [await at(p), await text(p, '.asks'), await text(p, '.meter')];
  out.allows = await text(p, '.foot button');
  await tap(p, 'Allow up to 20M');
  out.goesOn = [await text(p, '.meter'), await text(p, '.foot .later')];
  await tap(p, 'later');
  out.words = [await text(p, '.asks h2'), await p.locator('.asks b').count()];
  // 4. sent back in the customer's words, and undone
  await tap(p, 'Send it back');
  await p.locator('#words').fill('Keep the copies for 60 days');
  await tap(p, 'Send it back');
  out.sent = [await at(p), await text(p, 'blockquote')];
  await tap(p, 'later');
  out.again = [await text(p, '.asks'), await text(p, '.new'), await text(p, '#note')];
  await tap(p, 'Put it live'); await tap(p, 'you allow it'); await tap(p, 'Undo now'); await tap(p, '2 min later');
  out.undone = await text(p, '#screen .in');
  await tap(p, 'Back to your app');
  out.foundAgain = [(await at(p))[0], await p.locator('.picks .find').count(), await p.locator('.links .link-to').count()];
  // 5. a mended part stays mended on the map, and what is left is offered
  await p.goto(base + 'customer?step=receipt');
  await tap(p, 'Choose what is next');
  out.next = [await text(p, '#screen h2'), await p.locator('.picks .find').count(), await p.locator('.dot.mended').count()];
  // 6. without the cloud account
  await p.goto(base + 'customer?step=connect');
  await tap(p, 'Choose a repository'); await tap(p, 'you pick');
  await tap(p, 'Go on with the code alone'); await key(p); await tap(p, 'later');
  out.noCloud = [await p.locator('.find').count(), await text(p, '.hint')];
  await p.locator('.hint button').click(); await tap(p, 'you pick');
  out.withCloud = [await p.locator('.find').count(), await p.locator('.hint').count(), await text(p, '.told-once')];
  // 6b. signing in and connecting (CUS-2): no at GitHub, the email way, every way a repository can come, and the rights that follow
  const rights = () => p.evaluate(() => Object.fromEntries([...document.querySelectorAll('.when')].map(w => [w.classList[1].slice(3), [...w.querySelectorAll('summary>span')].map(e => e.firstChild.textContent)])));
  const other = async words => { await p.locator('.or summary').click(); await p.locator('.or button', { hasText: words }).click(); };          // what else can happen, folded away
  const told = () => text(p, '.told-once');
  await p.goto(base + 'customer');
  await tap(p, 'Continue with GitHub');
  out.theirs = [await text(p, '.top'), await p.locator('.top .logo').count(), await p.locator('#screen .main').count()];
  await other('without allowing');
  out.noIn = [(await at(p))[0], await told()];
  await tap(p, 'email link');
  out.stale = await p.locator('.told-once').count();
  await p.locator('#words').fill('hello@'); await p.keyboard.press('Enter');
  out.bad = [(await at(p))[0], await told(), await p.evaluate(() => { const a = document.activeElement; return [a.id, a.value, a.getAttribute('aria-invalid')]; })];
  await p.locator('#words').fill('anna@crumb.example'); await p.keyboard.press('Enter');
  out.mailed = [(await at(p))[0], await text(p, '.lead')];
  await other('too old'); out.old = [(await at(p))[0], await told(), await p.evaluate(() => document.activeElement.id)];
  await tap(p, 'open the link');
  out.me = [(await at(p))[0], await text(p, '.top .me'), await text(p, '.top span')];
  out.rights = [await rights()];
  await tap(p, 'Choose a repository'); out.who = [(await at(p))[0], await text(p, '#screen h2')]; await tap(p, 'you allow it'); await other('all your');          // who came by email says first who they are at GitHub
  out.all = [await p.locator('.foot .main').isDisabled(), await p.locator('.which label').allInnerTexts()];
  await p.locator('.which label', { hasText: 'recipes' }).click();
  out.all.push(await told());
  await p.locator('.which label', { hasText: 'crumb-orders' }).click();
  out.all.push(await text(p, '.link-to b'), (await rights()).now);
  await p.locator('.link-to button', { hasText: 'one only' }).click(); await other('not the owner');
  out.owned = [await text(p, '.link-to'), await p.locator('.foot .main').count()];
  await p.evaluate(() => { Object.defineProperty(navigator, 'clipboard', { value: { writeText: async t => { window.copied = t; } }, configurable: true }); });
  await p.locator('.ask summary').click(); await p.locator('.ask button').click(); await p.locator('.ask button', { hasText: 'Copied' }).waitFor();
  out.copied = await p.evaluate(() => window.copied === document.querySelector('.ask blockquote').textContent && window.copied.length > 50);
  await tap(p, 'owner says yes');
  out.answered = [await told(), await text(p, '.link-to .how')];
  await tap(p, 'Finish connecting');
  out.owner = [await told(), await text(p, '.link-to .how')];
  await tap(p, 'Connect Railway'); await other('without allowing');
  out.noCloudTold = await told();
  await tap(p, 'Connect Railway'); await tap(p, 'you pick');
  out.rights.push(await rights());
  await p.locator('.rights summary', { hasText: 'Read the code' }).click();
  out.right = await text(p, '.rights details[open]');
  const railway = p.locator('.link-to .gone', { hasText: 'Disconnect Railway' });
  await railway.locator('summary').click(); await railway.locator('.delete').click();
  out.offCloud = [await told(), await rights(), await p.locator('.rights details[open]').count(), await text(p, '.foot .main')];
  // approving without the cloud account asks for it, then comes back; the same address again would be a new load, which keeps the state
  await p.goto(base + 'customer');
  await p.goto(base + 'customer?step=connect');
  await tap(p, 'Choose a repository'); await tap(p, 'you pick'); await tap(p, 'Go on with the code alone'); await key(p); await tap(p, 'later'); await tap(p, 'Start with this one');
  await tap(p, 'See what it takes'); await tap(p, 'Start'); await tap(p, 'later'); await tap(p, 'Connect Railway first'); await tap(p, 'you pick');
  out.cameBack = [(await at(p))[0], await text(p, '.foot .main')];
  // the account: out, and gone only after a second tap
  await p.goto(base + 'customer');
  await p.goto(base + 'customer?step=connect');
  out.first = [out.first, await text(p, '.lead'), await text(p, '.link-to')];
  await p.locator('.top .me').click();
  out.account = [(await at(p))[0], await p.locator('.delete').isVisible()];
  await p.locator('.gone summary').click(); await p.locator('.delete').click();
  out.account.push((await at(p))[0], await told());
  await p.goBack(); out.afterGone = [(await at(p))[0], await text(p, '#screen h2')];
  await p.goto(base + 'customer');
  // the logo keeps its size beside a long address
  await tap(p, 'email link'); await p.locator('#words').fill('a.very.long.name.of.a.person.' .repeat(3) + 'x@crumb.example'); await tap(p, 'Send me'); await tap(p, 'open the link');
  out.logo = await p.evaluate(() => document.querySelector('.logo').getBoundingClientRect().width);
  // 6c. at the size of a computer: no path, two columns, everything inside, and it stays so from screen to screen
  await p.goto(base + 'customer?step=signin');
  await p.locator('#walk .size').click();
  const size = (on = p) => on.evaluate(() => {
    const box = s => { const e = document.querySelector(s); return e && e.getBoundingClientRect(); }, a = box('#screen .a'), b = box('#screen .b'), w = box('#screen'), f = box('#screen .foot');
    return { step: document.querySelector('#screen .in').dataset.step, path: document.querySelector('#map').checkVisibility(), beside: b ? a.right <= b.left + 1 : null, foot: f.top >= a.bottom - 1 && f.bottom <= w.bottom + 1, inside: document.documentElement.scrollWidth <= innerWidth, seen: f.bottom <= innerHeight };
  });
  out.full = [await size()];
  for (const words of way.slice(0, 7)) { await tap(p, words); out.full.push(await size()); }
  await p.goto(base + 'customer?size=full&step=connect'); await p.locator('.top .me').focus(); await p.keyboard.press('Tab'); await p.keyboard.press('Tab');
  out.tab = await p.evaluate(() => document.activeElement.className);          // past the one button in the card, and before the right side
  await p.goBack(); out.fullBack = (await size()).path;
  await p.locator('#walk .size').click();
  out.beside = (await size()).path;
  // every screen at three widths: it runs beside the phones below, in a page of its own
  out.fullAll = [];
  const computer = async () => {
    const p = await open('customer?size=full&step=signin');
    for (const width of [930, 1180, 1440]) {
      await p.setViewportSize({ width, height: 900 });
      for (const step of [...steps, ...subs]) { await p.goto(base + 'customer?size=full&step=' + step); out.fullAll.push([width, await size(p)]); }
    }
    await p.context().close();
  };
  await p.setViewportSize({ width: 1440, height: 900 });
  await p.goto(base + 'customer');
  // 7. a step of the path opens its screen; an address that is no step shows the path
  await p.locator('.open[data-step=approve]').click();
  out.jump = await at(p);
  await p.goto(base + 'customer?step=nothing');
  out.nothing = await p.evaluate(() => document.querySelector('#screen .in').dataset.step);
  // a tap on the path never shows a state that cannot be: the receipt of a change that went live, a limit that was enough
  await p.goto(base + 'customer');
  out.decides = await p.locator('#path .decides').allInnerTexts();
  await p.locator('.open[data-step=receipt]').click();
  out.jumpEnd = await text(p, '#screen h2');
  await p.goto(base + 'customer?step=budget');
  await p.locator('.seg button', { hasText: '10M' }).click();
  await p.locator('.open[data-step=watching]').click();
  await p.locator('#walk button[aria-label^=Next]').click();
  out.jumpLow = [await text(p, '#screen h2'), await text(p, '.facts')];
  // every screen keeps its button in sight on a low computer window
  await p.setViewportSize({ width: 1280, height: 720 });
  out.foot = [];
  for (const step of [...steps, ...subs]) {
    await p.goto(base + 'customer?step=' + step);
    out.foot.push(await p.evaluate(() => { const r = document.querySelector('#screen .foot').getBoundingClientRect(); return r.bottom <= innerHeight && document.querySelector('#screen .in').clientHeight > 260; }));
  }
  await p.close();

  // 8. a phone: the path is the page, a screen opens whole, and Back leads to the path where it was left
  const phone = { isMobile: true, hasTouch: true, deviceScaleFactor: 2 };
  p = await open('customer', 390, 844, phone);
  const seen = () => p.evaluate(() => [document.querySelector('#map').checkVisibility(), document.querySelector('#stage').checkVisibility()]);
  out.phone = [await seen()];
  await p.locator('.open[data-step=approve]').tap();
  const y = await p.evaluate(() => history.length);
  out.phone.push(await seen());
  out.thumb = await p.evaluate(() => { const r = document.querySelector('#screen .main').getBoundingClientRect(); return r.top > innerHeight / 2 && r.bottom < innerHeight; });
  await p.goBack();
  out.phone.push(await seen());
  out.place = await p.evaluate(() => scrollY);
  await p.locator('.open[data-step=approve]').tap();
  await p.locator('#walk .all').tap();
  out.phone.push(await seen());
  await p.context().close();

  // a long address in the customer's words stays inside every screen that repeats them
  p = await open('customer?step=goal', 360, 800, phone);
  const link = 'https://example.org/a/very/long/address/that/has/no/space/in/it/anywhere/at/all/index.html?with=more';
  const wide = async () => out.wide.push(await p.evaluate(() => [document.querySelector('#screen .in').dataset.step, document.documentElement.scrollWidth, Math.max(...[...document.querySelectorAll('#screen .in *')].map(e => Math.round(e.getBoundingClientRect().right)))]));
  out.wide = [];
  await p.locator('#words').fill(link);
  await tap(p, 'See what it takes'); await tap(p, 'Start'); await tap(p, 'later');
  for (const words of [link, 'And ' + link]) {
    await tap(p, 'Send it back'); await p.locator('#words').fill(words); await tap(p, 'Send it back'); await wide();
    await tap(p, 'later'); await wide();
  }
  out.both = await p.locator('.marks li', { hasText: 'after your words' }).count() + await p.locator('.new', { hasText: 'And ' + link }).count();
  const sides = () => p.evaluate(() => { const r = document.querySelector('#screen .asks').getBoundingClientRect(); return [Math.round(r.left), Math.round(innerWidth - r.right)]; });
  out.sides = await sides();
  await tap(p, 'Put it live'); await tap(p, 'you allow it'); await tap(p, 'later'); await wide();
  out.after = [await p.locator('.else').count()];
  await tap(p, 'Undo this change');
  out.after.push(await p.locator('.else').count());
  await p.context().close();

  // 9. the phone check, on the path and on every screen, at every size
  const run = '(' + fs.readFileSync(check, 'utf8') + ')()';
  out.checks = [];
  // several sizes beside each other in the one browser; each finding names its size
  const left = [...sizes], lane = async () => {
    while (left.length) {
      const [width, height, deviceScaleFactor] = left.shift(), p = await open('customer', width, height, { ...phone, deviceScaleFactor });
      for (const step of ['', ...steps, ...subs]) {
        if (step) { await p.goto(base + 'customer?step=' + step); await p.waitForSelector('#page[aria-busy=false]'); }
        out.checks.push([width, height, step, (await p.evaluate(run)).faults]);
        // the words of every right, and what else can happen, open
        if (['connect', 'key', 'whose', 'scan', 'undo', 'mailed', 'github-in', 'github-code', 'railway', 'account'].includes(step)) { await p.evaluate(() => document.querySelectorAll('details').forEach(d => { d.open = true; })); out.checks.push([width, height, step + ', all open', (await p.evaluate(run)).faults]); }
      }
      await p.context().close();
    }
  };
  await Promise.all([lane(), lane(), lane(), computer()]);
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
        httpd = server.make_server(0, db=Path(tmp.name) / "none.db", font=server.FONT)            # no log at all: the page needs none
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        given = {"base": f"http://127.0.0.1:{httpd.server_address[1]}/", "check": str(CHECK), "sizes": sizes(), "steps": STEPS, "subs": SUBS, "words": WAY}
        try:
            run = subprocess.run(["node", "-e", SCRIPT], input=json.dumps(given), capture_output=True, text=True, timeout=420,
                                 env={**os.environ, "NODE_PATH": str(MODULES)})
        finally:
            httpd.shutdown()
            httpd.server_close()
        if run.returncode:
            raise AssertionError(run.stderr[-2000:])
        cls.got = json.loads(run.stdout)

    def test_it_opens_with_the_whole_path_and_the_first_screen(self):
        g = self.got
        self.assertEqual(g["head"][0], "Eight screens and seven decisions, from sign-in to a first change that is proven")
        for words in ("needed for 18 min", "2 h 47 min alone", "made up, not measured"):
            self.assertIn(words, g["head"][1])
        self.assertEqual(g["first"][0], ["signin", 12])          # the eleven steps, and home after them

    def test_the_screens_own_buttons_lead_the_whole_way(self):
        self.assertEqual(self.got["way"], [[s, s, OF.get(s, s)] for s in SEEN])
        for words in ("Live, and your app answers", "A test order got its email after 8 seconds", "What it cannot see", "Live since 21:34", "13.2M of 20M", "Read only"):
            self.assertIn(words, self.got["receipt"])
        self.assertEqual((self.got["focus"], self.got["whole"]), ("H2", True))

    def test_back_goes_one_step_back_and_a_choice_stays(self):
        g = self.got
        self.assertEqual((g["back"][0], g["back2"][0]), ("watching", "github-live"))
        self.assertIn("probably stop at 10M", g["low"])
        self.assertEqual(g["focusKept"], "10Mabout $4")
        self.assertEqual(g["kept"], ["10M\nabout $4", "9 to 14M tokens"])
        self.assertIn("Your own words are carried along", g["own"])

    def test_the_limit_stops_the_work_and_asks(self):
        at, asks, used = self.got["limit"]
        self.assertEqual(at, ["limit", "limit", "working"])
        self.assertIn("It stopped at your limit, 10M", asks)
        self.assertIn("10M of 10M tokens used, about $4", used)
        self.assertEqual(self.got["allows"], "Allow up to 20M, about $9")          # the moment more is agreed to: with its price
        self.assertEqual(self.got["goesOn"], ["10.8M of 20M tokens used, about $5", "Example: 12 min later"])         # on from where it stopped

    def test_the_customers_words_are_text_and_come_back(self):
        g = self.got
        self.assertEqual(g["words"], ["Keep my orders safe <b>please</b>", 0])
        self.assertEqual(g["sent"], [["working"] * 3, "Keep the copies for 60 days"])
        self.assertIn("Changed as you asked", g["again"][0])
        self.assertIn("Keep the copies for 60 days", g["again"][1])
        self.assertIn("the change shown stays the example’s", g["again"][2])

    def test_undo_brings_the_app_back_and_nothing_counts_as_done(self):
        self.assertIn("Undone. Your app is as it was.", self.got["undone"])
        self.assertEqual(self.got["foundAgain"], ["home", 3, 1])          # what was undone waits on a card of its own

    def test_after_a_receipt_the_rest_is_offered(self):
        self.assertEqual(self.got["next"], ["Your app runs. Three things could be better.", 3, 1])

    def test_without_the_cloud_it_says_what_it_cannot_see(self):
        g = self.got
        self.assertEqual((g["noCloud"][0], g["withCloud"]), (4, [4, 0, "Railway is connected. It can see whether your app runs."]))          # the code is the same
        self.assertIn("cannot see whether your app runs", g["noCloud"][1])

    # ---- signing in and connecting (CUS-2) ----

    def test_another_companys_page_never_looks_like_ours(self):
        self.assertEqual(self.got["theirs"], ["GitHub’s own page", 0, 0])

    def test_a_no_leads_back_and_says_what_it_means(self):
        g = self.got
        self.assertEqual(g["noIn"], ["signin", "GitHub did not sign you in. Nothing was shared."])
        self.assertEqual(g["stale"], 0)          # said once
        self.assertIn("Railway was not connected", g["noCloudTold"])

    def test_connect_says_at_once_that_it_can_break_nothing_and_what_to_choose(self):
        _, lead, card = self.got["first"]
        self.assertIn("cannot change or break your app", lead)
        self.assertIn("Only select repositories", card)          # here, as the page it is needed on is not ours

    def test_an_account_can_be_deleted_after_a_second_tap(self):
        self.assertEqual(self.got["account"][:3], ["account", False, "signin"])
        self.assertIn("Your account is deleted", self.got["account"][3])
        self.assertEqual(self.got["afterGone"][0], "signin")          # Back opens nothing from before
        self.assertIn("Look after your app", self.got["afterGone"][1])

    def test_the_logo_keeps_its_size_and_the_keyboard_reaches_the_button_before_the_right_side(self):
        self.assertEqual((self.got["logo"], self.got["tab"]), (19, "main"))

    def test_the_email_way(self):
        g = self.got
        self.assertEqual((g["bad"][0], g["bad"][2]), ("email", ["words", "hello@", "true"]))
        self.assertIn("not a whole email address", g["bad"][1])
        self.assertEqual(g["mailed"][0], "mailed")
        self.assertIn("anna@crumb.example", g["mailed"][1])
        self.assertEqual((g["old"][0], g["old"][2]), ("mailed", "told"))
        self.assertIn("15 minutes old", g["old"][1])
        self.assertEqual(g["who"], ["github-who", "First GitHub asks who you are"])
        self.assertEqual(g["me"], ["connect", "Account", "Harness"])          # it knows no app yet

    def test_the_rights_move_as_they_are_given_and_taken(self):
        first, both = self.got["rights"]
        self.assertEqual(first["now"], [])
        self.assertEqual(first["connect"], ["Read the code of one repository", "See whether your app runs", "Think with your key, up to your limits"])
        self.assertEqual(both["now"], ["Read the code of crumb-orders", "See whether your app runs"])
        self.assertEqual(both["connect"], ["Think with your key, up to your limits"])
        self.assertEqual((first["never"], first["later"]), (both["never"], both["later"]))
        told, after, still_open, button = self.got["offCloud"]
        self.assertIn("Railway is disconnected", told)
        self.assertEqual((after["now"], after["connect"], still_open, button), (both["now"][:1], both["now"][1:] + both["connect"], 1, "Connect Railway"))
        for words in ("It can", "It cannot", "Contents: read-only", "It ends"):
            self.assertIn(words, self.got["right"])

    def test_every_way_a_repository_can_come(self):
        g = self.got
        self.assertEqual(g["all"], [True, ["crumb-orders", "crumb-website", "recipes", "old-shop"], "In this example the app is in crumb-orders. Choose that one.", "crumb-orders", ["Read the code of crumb-orders", "Open your other 3 repositories"]])
        self.assertIn("Waits for its owner", g["owned"][0])
        self.assertEqual((g["owned"][1], g["copied"]), (0, True))
        self.assertEqual(g["owner"], ["Connected. It can read crumb-orders now.", "Connected"])
        self.assertEqual(g["answered"], ["GitHub has answered: the owner said yes. One tap from you, and it is connected.", "Answered"])

    def test_approving_without_the_cloud_connects_it_and_comes_back(self):
        self.assertEqual(self.got["cameBack"], ["approve", "Put it live"])

    def test_at_the_size_of_a_computer_the_screen_stands_alone_in_two_columns(self):
        g = self.got
        self.assertEqual([f["step"] for f in g["full"]], ["signin", *SEEN[:7]])
        self.assertEqual([f["beside"] for f in g["full"]], [True if f["step"] in ("signin", "connect", "key") else None for f in g["full"]])
        self.assertEqual((g["fullBack"], g["beside"]), (False, True))
        self.assertEqual(len(g["fullAll"]), 75)
        for width, f in g["fullAll"]:
            with self.subTest(width=width, step=f["step"]):
                self.assertEqual((f["path"], f["foot"], f["inside"]), (False, True, True))
                if OF.get(f["step"], f["step"]) in ("signin", "connect") and width == 1440:
                    self.assertTrue(f["seen"], "the button is on the first screen")

    def test_the_path_names_every_decision(self):
        self.assertEqual(len(self.got["decides"]), 9)
        self.assertEqual([d for d in self.got["decides"] if not d.startswith("Decides: ")], ["Nothing to decide."])

    def test_a_tap_on_the_path_shows_what_can_be(self):
        self.assertEqual(self.got["jumpEnd"], "Live, and your app answers")
        self.assertEqual(self.got["jumpLow"][0], "Live, and your app answers")
        self.assertIn("13.2M of 20M", self.got["jumpLow"][1])

    def test_the_path_opens_any_step(self):
        self.assertEqual((self.got["jump"], self.got["nothing"]), (["approve"] * 3, "signin"))
        self.assertEqual(self.got["foot"], [True] * 25)

    def test_a_phone_shows_one_thing_at_a_time(self):
        self.assertEqual(self.got["phone"], [[True, False], [False, True], [True, False], [True, False]])
        self.assertTrue(self.got["thumb"])

    def test_a_long_address_in_the_customers_words_stays_on_the_screen(self):
        self.assertEqual([w[0] for w in self.got["wide"]], ["working", "approve", "working", "approve", "receipt"])
        for step, page, right in self.got["wide"]:
            self.assertEqual((page, right <= 360), (360, True), (step, right))

    def test_the_panel_that_waits_has_even_sides(self):
        self.assertEqual(self.got["sides"], [14, 14])

    def test_undo_is_offered_only_where_something_is_live(self):
        self.assertEqual(self.got["after"], [1, 0])

    def test_every_sending_back_keeps_its_words(self):
        self.assertEqual(self.got["both"], 2)          # the first in the list of what changed, the last beside what is new

    def test_every_screen_passes_the_phone_check_at_every_size(self):
        self.assertEqual(len(self.got["checks"]), 360)
        for width, height, step, faults in self.got["checks"]:
            with self.subTest(size=(width, height), step=step or "the path"):
                self.assertEqual(faults, [])

    def test_it_asks_for_its_own_files_and_nothing_else(self):
        own = {"GET " + n for n in ("customer", "customer.css", "app.js", "outfit.woff2", "icon-192.png")}
        self.assertLessEqual(set(self.got["asked"]), own)

    def test_no_error_was_raised(self):
        self.assertEqual(self.got["errors"], [])


if __name__ == "__main__":
    unittest.main()
