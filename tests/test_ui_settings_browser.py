"""The customer's settings driven in a browser (CUS-5): people and roles, connections and how they end, the month's limit, and the way there and back.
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

INES, LONG = "ines@crumb.example", "a.rather.long.name.of.a.person@the-bakery-on-the-corner.crumb.example"
PEOPLE = ["Settings", "People"]
ASK = [*PEOPLE, "Invite someone"]
TWO = {"settings", "links", "usage", "home", "budget"}          # with two columns on a computer


def here(mail, role):
    """Invited, come, and back at the list."""
    return ["Invite someone", role, "=" + mail, "Send the invitation", mail, "they open the link", "Back to people"]


TEAM = [*PEOPLE, *here(INES, "Can decide"), *here("noor@crumb.example", "Can suggest"), "Invite someone", "=" + LONG, "Send the invitation"]
BACKUP = ["There is no backup", "See what", "Start"]
# every state these screens can be in, by its own taps; "=" writes, "~" opens what is folded away
STATES = {
    "settings": ("home", ["Settings"]),
    "settings, after some changes": ("home", [*TEAM, "Back to settings"]),
    "only you": ("home", PEOPLE),
    "you": ("home", [*PEOPLE, "hello@"]),
    "a team": ("home", TEAM),
    "inviting": ("home", ASK),
    "inviting, no address": ("home", [*ASK, "=ines", "Send the invitation"]),
    "inviting, already here": ("home", [*PEOPLE, *here(INES, "Can look"), "Invite someone", "=" + INES, "Can decide", "Send the invitation"]),
    "not come yet": ("home", [*ASK, "=" + LONG, "Send the invitation", LONG]),
    "the link ran out": ("home", [*ASK, "=" + INES, "Send the invitation", INES, "~", "for 7 days"]),
    "somebody who decides": ("home", [*PEOPLE, *here(INES, "Can decide"), INES]),
    "to be an owner": ("home", [*PEOPLE, *here(LONG, "Can suggest"), LONG, "Owner"]),
    "a goal suggested": ("home", [*PEOPLE, *here(LONG, "Can suggest"), LONG, "~", "suggest a goal"]),
    "connections": ("home", ["Settings", "Connections"]),
    "connections, a goal at work": ("home", [*BACKUP, "Home", "Settings", "Connections"]),
    "connections while it watches": ("home", [*BACKUP, "later", "Put it live", "you allow it", "Home", "Settings", "Connections"]),
    "github is gone": ("home", ["Settings", "Connections", "~", "Disconnect it now"]),
    "home without the code": ("home", ["Settings", "Connections", "~", "Disconnect it now", "Home"]),
    "railway ended it": ("home", ["Settings", "Connections", "~", "Railway ends it"]),
    "home without railway": ("scan", ["Home", "Settings", "Connections", "~", "Railway ends it", "Home"]),
    "limits": ("home", ["Settings", "Limits"]),
    "limits, another one chosen": ("home", ["Settings", "Limits", "90M"]),
    "limits with a goal at work": ("home", [*BACKUP, "Home", "Settings", "Limits"]),
    "limits from the budget": ("home", ["There is no backup", "See what", "Change it"]),
    "limits, a goal that no longer fits": ("home", ["There is no backup", "See what", "Change it", "30M", "Set it to", "Back to this goal"]),
    "github is back, not read yet": ("home", [*PEOPLE, *here(LONG, "Can suggest"), LONG, "~", "suggest a goal", "Settings", "Connections", "~", "Disconnect it now", "Connect GitHub again", "Choose a repository", "you pick", "Home"]),
    "which one is your app": ("home", ["Settings", "Connections", "~", "Disconnect it now", "Connect GitHub again", "Choose a repository", "~", "all your repositories", "Home"]),
    "the owner of the repository is asked": ("home", ["Settings", "Connections", "~", "Disconnect it now", "Connect GitHub again", "Choose a repository", "~", "you are not the owner", "Home"]),
    "many changes": ("home", [*PEOPLE, *here(INES, "Can look"), *here("noor@crumb.example", "Can suggest"), *here("mo@crumb.example", "Can look"), *here("lea@crumb.example", "Can look"), "Back to settings", "~"]),
    "the account while it watches": ("home", [*BACKUP, "later", "Put it live", "you allow it", "Home", "Settings", "Your account", "~"]),
    "the account, with a team": ("home", [*TEAM, "Back to settings", "Your account"]),
}

SCRIPT = r"""
const { chromium } = require('playwright');
const fs = require('fs');
const { base, check, sizes, states, here } = JSON.parse(fs.readFileSync(0, 'utf8'));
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

  const fresh = async (step, name) => { await p.goto(base + 'customer?step=signin'); await p.goto(base + 'customer?' + name + '&step=' + step); };
  const INES = 'ines@crumb.example';

  // 1. the way there, and what each row says
  let p = await open('customer?step=home');
  out.me = await text(p, '.top .me');
  await tap(p, 'Settings');
  out.settings = [await step(p), await text(p, '#screen h2'), await p.locator('#screen .a .pick').allInnerTexts(), await text(p, '#screen .b'), await p.locator('#path li.on .open').innerText()];
  // 2. an invitation: a wrong address is said at the field and stays; the least right is chosen first
  await tap(p, 'People', 'Invite someone'); out.first = await p.locator('.role input').evaluateAll(all => all.map(i => i.checked));
  await tap(p, '=in<b>es', 'Send the invitation');
  out.bad = [await step(p), await text(p, '.wrong'), await focus(p), await p.locator('#words').inputValue(), await p.locator('.told-once').count(), await p.locator('#words').getAttribute('aria-invalid')];
  await tap(p, 'Can suggest'); out.typed = [await focus(p), await p.locator('#words').inputValue(), await p.locator('.role input').evaluateAll(all => all.map(i => i.checked))];
  await tap(p, '=' + INES); await p.locator('#words').press('Enter');
  out.sent = [await step(p), await text(p, '.told-once'), await p.locator('.someone').allInnerTexts()];
  await tap(p, INES); out.waits = [await text(p, '#screen h2'), await p.locator('.role').count(), await text(p, '.foot')];
  await tap(p, 'they open the link'); out.came = [await text(p, '.told-once'), await p.locator('.role').count()];
  // 3. a role is changed only when it is saved, and Back forgets the choice
  await tap(p, 'Can decide'); out.choose = [await text(p, '#screen h2'), await text(p, '.foot'), await text(p, '#screen .in')];
  await p.reload(); await p.waitForSelector('#page[aria-busy=false]'); out.reload = await text(p, '.foot .main');
  await tap(p, 'Let them decide'); out.saved = [await text(p, '#screen h2'), await text(p, '.foot')];
  // the band is as wide as the right: each step wider than the one below it
  await tap(p, 'Back to people'); out.bands = await p.locator('.ladder > li > i').evaluateAll(all => all.map(i => i.getBoundingClientRect().width));
  // 4. a suggestion waits at home with its name, and its receipt keeps it
  await tap(p, INES, '~', 'suggest a goal'); out.suggested = [await step(p), await text(p, '.told-once'), await text(p, '.links .link-to')];
  await tap(p, 'Open and start', 'Start', 'later', 'Put it live', 'you allow it', '30 min later'); out.receipt = await text(p, '#screen .in');
  // 5. taken away after a second tap; the settings tell what was changed
  await fresh('home', 'away'); await tap(p, ...states['a team'][1], INES); out.away = [await p.locator('.delete').isVisible()];
  await p.locator('.gone summary').click(); await tap(p, 'Take it away now'); out.away.push(await step(p), await text(p, '.told-once'), await p.locator('.someone').count());
  await tap(p, 'Back to settings'); out.acts = await p.locator('#screen .b li').allInnerTexts();
  // 6. the limit for a month, from the budget and back to the same goal
  await fresh('home', 'month'); await tap(p, 'There is no backup', 'See what', 'Change it');
  out.usage = [await text(p, '#screen h2'), await text(p, '#screen .in'), await text(p, '.foot')];
  await tap(p, '90M'); out.wish = [await text(p, '.told'), await text(p, '.foot'), await p.evaluate(() => document.activeElement.dataset.k)];
  await tap(p, 'Set it to'); out.month = [await text(p, '.told-once'), await text(p, '#screen h2'), await text(p, '#screen .meter')];
  await tap(p, 'Back to this goal'); out.budget = [await step(p), await text(p, '#screen .in')];
  await tap(p, 'Start', 'Home', 'Settings', 'Limits'); out.off = await p.locator('.seg button').evaluateAll(all => all.map(b => b.disabled));
  out.went = await p.locator('.went li').allInnerTexts();
  // a bar here has the scale of the month's own bar, and a number stands in its sentence
  out.bars = await p.evaluate(() => { const w = s => [...document.querySelectorAll(s)].map(e => e.getBoundingClientRect().width / e.parentElement.getBoundingClientRect().width); return [w('.in .meter .track i'), w('.went .track i')]; });
  out.inline = await p.evaluate(() => getComputedStyle(document.querySelector('.meter b')).display);
  // 7. GitHub is disconnected after a second tap: what goes with it is said before
  await tap(p, 'Home', 'Settings', 'Connections'); out.links = [await text(p, '#screen h2'), await p.locator('.delete').first().isVisible()];
  await p.locator('.gone summary').first().click(); out.links.push(await text(p, '.gone')); await tap(p, 'Disconnect it now');
  out.cut = [await step(p), await text(p, '#screen h2'), await text(p, '.told-once'), await text(p, '.foot')];
  await tap(p, 'Home'); out.blind = [await text(p, '#screen h2'), await p.locator('#words, .amap').count(), await p.locator('.did button').allInnerTexts(), await text(p, '.foot')];
  await p.reload(); await p.waitForSelector('#page[aria-busy=false]'); out.blind.push(await text(p, '#screen h2'));
  await tap(p, 'Ended with GitHub'); out.ended = await text(p, '#screen .in'); await tap(p, 'Back');
  await tap(p, 'Connect GitHub again', 'Choose a repository', 'you pick', 'Read my app', 'later'); out.again = [await step(p)]; await tap(p, 'Home'); out.again.push(await text(p, '#screen h2'));
  // 8. a connection that ended by itself stands first at home
  await fresh('scan', 'lost'); await tap(p, ...states['home without railway'][1]); out.lost = [await text(p, '.asks'), await text(p, '.foot .main'), await text(p, '#screen .in')];
  // while a change is watched nothing can be disconnected, and it says until when
  await fresh('home', 'watch'); await tap(p, ...states['connections while it watches'][1]); out.watch = [await text(p, '#screen .in'), await p.locator('.gone').count()];
  // 9. the account goes with its team in mind; Connect leads home again
  await fresh('home', 'gone'); await tap(p, ...states['the account, with a team'][1], '~'); out.lit = [await p.locator('#path li.on .open').innerText(), await text(p, '#walk')]; out.gone = await text(p, '.gone'); await tap(p, 'Back to settings'); out.back = [await step(p)];
  await tap(p, 'Home'); await p.locator('.open[data-step=connect]').click(); out.back.push(await text(p, '.top .me')); await tap(p, 'Home'); out.back.push(await step(p));
  // 9b. Back changes the screen, never what was done; a new load keeps that
  await fresh('home', 'back'); await tap(p, ...states['somebody who decides'][1], 'Owner', 'Make them an owner'); await p.locator('.gone summary').click(); await tap(p, 'Take it away now');
  await p.goBack(); out.gone2 = [await step(p), await p.locator('.someone').count()]; await p.reload(); await p.waitForSelector('#page[aria-busy=false]'); out.gone2.push(await p.locator('.someone').count());
  await fresh('home', 'backcut'); await tap(p, ...states['connections, a goal at work'][1]); await p.locator('.gone summary').first().click(); await tap(p, 'Disconnect it now');
  out.backCut = []; for (let i = 0; i < 4; i++) { await p.goBack(); out.backCut.push([await step(p), await text(p, '#screen h2')]); }
  await p.goForward(); out.backCut.push([await step(p), await text(p, '#screen h2')]);
  // the entry the visit began with, and a long way back past a reconnection; each on a page of its own, as a history holds 50 entries
  const drawn = q => q.waitForSelector('#page[aria-busy=false]');
  let q = await open('customer?step=home');
  await tap(q, 'Settings', ...here, 'Back to settings', 'Limits', '30M', 'Set it to', 'Back to settings', 'Connections'); await q.locator('.gone summary').first().click(); await tap(q, 'Disconnect it now');
  const wayBack = async n => { const was = await q.evaluate(() => history.length); await q.evaluate(d => { window.arrived = new Promise(ok => addEventListener('popstate', () => setTimeout(ok, 50), { once: true })); history.go(d); }, n - was); await q.evaluate(() => window.arrived); };
  const first = 2;          // about:blank is entry 1, the page 2
  await wayBack(first); out.began = [await step(q), await text(q, '#screen h2')]; await tap(q, 'Settings'); out.began.push(await q.locator('#screen .a .pick').allInnerTexts(), await q.locator('#screen .b li').count());
  await q.context().close();
  q = await open('customer?step=home');
  await tap(q, ...states['connections, a goal at work'][1]); await q.locator('.gone summary').first().click(); await tap(q, 'Disconnect it now', 'Connect GitHub again', 'Choose a repository', 'you pick', 'Read my app', 'later', 'Home');
  await wayBack(first + 4); out.long = [await step(q), await text(q, '#screen .in')];
  await q.reload(); await drawn(q); out.long.push(await text(q, '#screen .in'));
  await q.context().close();
  await fresh('home', 'backmonth'); await tap(p, ...states['limits, a goal that no longer fits'][1].slice(0, -1)); await p.goBack();
  out.backMonth = [await step(p), await text(p, '#screen .in')];
  await fresh('home', 'less'); await tap(p, ...states['limits, a goal that no longer fits'][1]); out.less = [await text(p, '.told-once'), await p.locator('.foot .main').isDisabled()];
  // 9c. one answer to "what may it do now", and no way out while a change is watched
  await fresh('home', 'now'); await tap(p, ...states['the account while it watches'][1]); out.watched = [await text(p, '.facts'), await p.locator('.delete').count(), await text(p, '.gone')];
  await fresh('home', 'blind'); await tap(p, ...states['github is back, not read yet'][1]); out.unread = [await text(p, '#screen .in'), await text(p, '.foot')];
  await fresh('home', 'which'); await tap(p, ...states['which one is your app'][1]); out.which = [await text(p, '.foot .main')]; await tap(p, 'Settings', 'Connections'); out.which.push(await text(p, '.link-to .how'), await text(p, '.foot .main'));
  await fresh('home', 'asked'); await tap(p, ...states['the owner of the repository is asked'][1]); out.askedOwner = await text(p, '#screen .in');
  await fresh('home', 'many'); await tap(p, ...states['many changes'][1].slice(0, -1)); out.many = [await p.locator('#screen .b > .block > .marks li').count(), await text(p, '.rest summary')];
  await p.context().close();

  // 10. at the size of a computer, in pages of its own
  out.full = [];
  const computer = async () => {
    const p = await open('customer?size=full&step=settings', 1280, 720);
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

  const phone = { isMobile: true, hasTouch: true, deviceScaleFactor: 2 };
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
        given = {"base": f"http://127.0.0.1:{httpd.server_address[1]}/", "check": str(CHECK), "sizes": cls.sizes, "states": STATES, "here": ["People", *here(INES, "Can decide")]}
        try:
            run = subprocess.run(["node", "-e", SCRIPT], input=json.dumps(given), capture_output=True, text=True, timeout=420,
                                 env={**os.environ, "NODE_PATH": str(MODULES)})
        finally:
            httpd.shutdown()
            httpd.server_close()
        if run.returncode:
            raise AssertionError(run.stderr[-2000:])
        cls.got = json.loads(run.stdout)

    def test_settings_open_from_home_and_say_how_things_stand(self):
        self.assertEqual(self.got["me"], "Settings")
        step, title, rows, changed, lit = self.got["settings"]
        self.assertEqual((step, title, lit), ("settings", "Only you decide, and it can only read", "Home"))
        self.assertEqual([r.split("\n") for r in rows], [["People", "Only you"], ["Connections", "GitHub and Railway. The key for the model works"], ["Limits and use", "13.2M of 60M tokens used this month, about $6 of $26"], ["Your account", "Signed in with GitHub"]])
        self.assertIn("Nothing yet", changed)

    def test_a_wrong_address_is_said_at_the_field_and_stays_there(self):
        self.assertEqual(self.got["first"], [False, False, True])          # the least right
        step, wrong, focus, value, top, invalid = self.got["bad"]
        self.assertEqual((step, focus, value, top, invalid), ("invite", "words", "in<b>es", 0, "true"))
        self.assertIn("not a whole email address", wrong)
        self.assertEqual(self.got["typed"], ["radio", "in<b>es", [False, True, False]])

    def test_an_invitation_waits_until_they_come(self):
        step, told, people = self.got["sent"]
        self.assertEqual(step, "people")
        self.assertIn("7 days", told)
        self.assertIn("not here yet", people[1])
        self.assertEqual(self.got["waits"][:2], [INES + " has not come yet", 3])          # an owner is made only of somebody who is here
        self.assertEqual(self.got["came"][1], 4)

    def test_a_role_is_changed_only_when_it_is_saved(self):
        title, foot, words = self.got["choose"]
        self.assertEqual(title, INES + " can suggest goals")
        self.assertIn("Let them decide", foot)
        self.assertIn("For anybody else GitHub asks the owner, each time", words)
        self.assertEqual(self.got["reload"], "Let them decide")
        self.assertEqual(self.got["saved"], [INES + " can decide", "Back to people"])

    def test_more_right_has_a_wider_band(self):
        bands = self.got["bands"]
        self.assertEqual(len(bands), 4)
        self.assertTrue(all(a > b + 5 for a, b in zip(bands, bands[1:])), bands)

    def test_a_suggestion_waits_and_keeps_its_name(self):
        step, told, card = self.got["suggested"]
        self.assertEqual(step, "home")
        self.assertIn(INES + " suggests a goal", told)
        self.assertIn("Suggested by " + INES, card)
        self.assertIn(INES + " asked, and you started it", self.got["receipt"])

    def test_access_goes_after_a_second_tap_and_the_settings_tell_it(self):
        self.assertEqual(self.got["away"][:2], [False, "people"])
        self.assertIn("can no longer open anything here", self.got["away"][2])
        self.assertEqual(self.got["away"][3], 3)
        self.assertIn("You took away the access of " + INES, self.got["acts"][0])          # the newest first

    def test_the_months_limit_is_changed_where_it_is_needed(self):
        title, words, foot = self.got["usage"]
        self.assertEqual(title, "At most 60M tokens a month for goals, about $26")
        self.assertIn("48M", words)
        self.assertEqual(foot, "Back to this goal")
        self.assertIn("$13 more than now", self.got["wish"][0])
        self.assertEqual(self.got["wish"][1].split("\n"), ["Set it to 90M", "Leave it at 60M"])
        self.assertEqual(self.got["wish"][2], "Limit for a month:90")
        self.assertIn("90M", self.got["month"][0])
        self.assertEqual(self.got["month"][1:], ["At most 90M tokens a month for goals, about $39", "13.2M of 90M tokens used, about $6 of $39"])
        self.assertEqual(self.got["budget"][0], "budget")
        self.assertIn("13.2M of 90M tokens used, up to 33.2M with this goal", self.got["budget"][1])

    def test_a_limit_below_what_was_allowed_cannot_be_chosen_and_the_bars_say_where_it_went(self):
        self.assertEqual(self.got["off"], [True, False, False, False])
        self.assertEqual([r.split("\n")[-1] for r in self.got["went"]], ["13.2M", "6.8M"])
        (whole,), parts = self.got["bars"]
        self.assertAlmostEqual(sum(parts), whole, places=2)
        self.assertEqual(self.got["inline"], "inline")

    def test_disconnecting_says_what_goes_with_it_first(self):
        title, shown, words = self.got["links"]
        self.assertEqual((title, shown), ("It can read your code, and change only its own copy", False))
        self.assertIn("the goal that is under way (6.8M tokens)", words)
        step, title, told, foot = self.got["cut"]
        self.assertEqual((step, title), ("links", "It cannot see your code"))
        self.assertIn("what it had read is deleted", told)
        self.assertIn("Connect GitHub again", foot)

    def test_home_without_the_code_shows_only_what_is_still_so(self):
        title, drawn, did, foot, after = self.got["blind"]
        self.assertEqual((title, drawn, foot, after), ("It can no longer see your app.", 0, "Connect GitHub again", title))
        self.assertIn("Ended with GitHub, work deleted, Thursday. 6.8M tokens", did[0])
        self.assertIn("6.8M of 20M tokens", self.got["ended"])
        self.assertEqual(self.got["again"], ["scan", "Your app runs. Three things could be better."])

    def test_a_connection_that_ended_is_the_first_thing_at_home(self):
        self.assertEqual([t for t in self.got["lost"][0].split("\n") if t], ["Railway no longer lets it in", "Connect it again?"])
        self.assertEqual(self.got["lost"][1], "Connect Railway again")
        self.assertIn("May be broken", self.got["lost"][2])
        self.assertNotIn("Broken now", self.got["lost"][2])
        self.assertEqual(self.got["lost"][2].count("Since Wednesday"), 1)

    def test_while_it_watches_only_the_key_can_go(self):
        self.assertIn("Right now it may change your app", self.got["watch"][0])
        self.assertIn("30 minutes at most", self.got["watch"][0])
        self.assertEqual(self.got["watch"][1], 1)          # the key alone: the watching needs none

    def test_deleting_the_account_names_who_loses_their_way_in(self):
        self.assertIn("Three other people lose their way in", self.got["gone"])
        self.assertEqual(self.got["lit"][0], "Home")
        self.assertNotIn("Screen 2", self.got["lit"][1])
        self.assertEqual(self.got["back"], ["settings", "Home", "home"])

    def test_back_changes_the_screen_and_never_what_was_done(self):
        self.assertEqual(self.got["gone2"], ["people", 1, 1])
        self.assertEqual(self.got["backCut"][:3], [["settings", "Only you decide, and it cannot see your code"], ["home", "It can no longer see your app."], ["home", "It can no longer see your app."]])
        self.assertTrue(all("no longer" in title or "cannot see" in title for _, title in self.got["backCut"]), self.got["backCut"])
        self.assertEqual(self.got["backMonth"][0], "budget")
        self.assertIn("of 30M tokens used", self.got["backMonth"][1])

    def test_the_first_entry_of_a_visit_knows_what_was_done_after_it(self):
        step, title, rows, changes = self.got["began"]
        self.assertEqual((step, title), ("home", "It can no longer see your app."))
        self.assertIn("You and one other", rows[0])
        self.assertIn("GitHub is not connected", rows[1])
        self.assertIn("of 30M", rows[2])
        self.assertEqual(changes, 4)          # invited, came, the month, GitHub

    def test_a_long_way_back_brings_no_deleted_work_back(self):
        self.assertEqual(self.got["long"][0], "home")
        for words in self.got["long"][1:]:
            self.assertNotIn("working on your goal", words)
            self.assertIn("Ended with GitHub, work deleted", words)

    def test_a_goal_that_no_longer_fits_the_month_gets_a_limit_that_does(self):
        self.assertEqual(self.got["less"], ["Your limit for this goal is now 10M, as 16.8M are left this month.", False])

    def test_the_account_says_what_it_may_do_now_and_stays_while_it_watches(self):
        facts, delete, words = self.got["watched"]
        self.assertIn("Put one change live", facts)
        self.assertEqual(delete, 0)
        self.assertIn("30 minutes at most", words)

    def test_connected_and_not_read_yet_is_not_called_disconnected(self):
        words, foot = self.got["unread"]
        self.assertIn("GitHub is connected again", words)
        self.assertNotIn("is disconnected", words)
        self.assertIn("Suggested by " + LONG, words)
        self.assertEqual(foot, "Let it read your app")
        self.assertIn("GitHub waits for an answer", self.got["askedOwner"])
        self.assertEqual(self.got["which"], ["Choose your app", "Choose one", "Choose your app"])

    def test_a_long_list_of_changes_says_that_there_are_more(self):
        self.assertEqual(self.got["many"], [6, "Show 2 more"])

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
