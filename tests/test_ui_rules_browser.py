"""The Rules page driven in a browser (SCR-10): the four columns, one rule, one decision, the lists beside the page, the hours, a phone, and files that are not there.
An invented harness, the real server, headless Chromium. Skipped where Playwright is not installed.
"""
from __future__ import annotations

import contextlib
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
sys.path[:0] = [str(ROOT / "ui"), str(ROOT / "tests")]

import rules  # noqa: E402
import server  # noqa: E402
from test_ui_browser import MODULES, playwright_here  # noqa: E402
from test_ui_rules import NOW, Harness  # noqa: E402


@contextlib.contextmanager
def full_rules():
    """What the server answers for the page, whatever log it was started with: `with full_rules():`"""
    with tempfile.TemporaryDirectory() as tmp:
        h = Harness(Path(tmp))
        h.phase("p1", "2027-03-05T03:00:00Z", handed=1)
        h.phase("p2", "2027-03-06T03:00:00Z", "opus", "xhigh", "claude-opus-5-6")
        h.change("../CLAUDE.md", "- **A night (", "".join(f"- **Rule {n} is <b>bold</b> in a/long/path/that/has/no/space/in/it/anywhere/at_all.py (9 Mar 2027):** its text. [standing]\n" for n in range(9)) + "- **A night (")
        real = rules.rules_data
        with mock.patch.object(rules, "rules_data", lambda _places, now=None: real(h.places(), NOW)):
            yield h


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
    p.on('console', m => m.type() === 'error' && !/outfit|503/.test(m.location().url + m.text()) && errors.push(m.text()));
    if (change) await p.route('**/rules.json*', change);
    await p.goto(base + path);
    await ready(p);
    return p;
  };
  const texts = (p, s) => p.locator(s).allInnerTexts();
  const head = p => p.locator('h1').innerText();

  let p = await open('rules');
  out.head = await head(p);
  out.menu = await p.locator('.pl.on').innerText();
  out.unbuilt = await p.locator('#later-pages').isVisible();
  out.columns = await p.evaluate(() => [...document.querySelectorAll('.mcol')].map(c => [c.querySelector('h3').textContent, c.querySelectorAll('.tk').length]));
  out.asks = await p.evaluate(() => [...document.querySelectorAll('.mcol.asked .what')].map(w => [...w.children].map(x => x.firstChild.textContent)));
  // a tap opens the rule and draws only what is beside the page
  await p.evaluate(() => { document.querySelector('#may').dataset.same = 'yes'; });
  await p.click('[data-k="rule:push"]');
  out.redrawn = [await p.locator('#may').getAttribute('data-same'), await p.locator('#page .tk.on').evaluateAll(all => all.map(e => e.dataset.k))];
  await p.click('#detail .dx');
  out.redrawn.push(await p.locator('#may').getAttribute('data-same'), await p.locator('#page .tk.on').count());
  out.over = [await p.evaluate(() => { const box = n => { const r = document.createRange(); r.selectNodeContents(n); const unseen = n.querySelector('.vh'); if (unseen) r.setEndBefore(unseen); return r.getBoundingClientRect(); }; return [...document.querySelectorAll('#page .tk')].filter(b => { const all = [...b.querySelectorAll('.n,.name,.sub,.asks,.gist,.why')].filter(e => e.getClientRects().length && e.textContent && e.offsetWidth > 1).map(box), end = b.getBoundingClientRect().right - 26;
    return all.some(r => r.right > end) || all.some((r, i) => all.slice(i + 1).some(o => r.left < o.right - 1 && o.left < r.right - 1 && r.top < o.bottom - 6 && o.top < r.bottom - 6)); }).map(b => b.dataset.k); })];
  // the four columns begin at one height, and the scale of the day stands over its bar
  out.level = [await p.evaluate(() => new Set([...document.querySelectorAll('.mcol h3')].map(e => Math.round(e.getBoundingClientRect().bottom))).size), await p.evaluate(() => { const y = s => document.querySelector(s).getBoundingClientRect(); return y('#hours .hx').bottom <= y('#hours .wt').top && y('#hours .wt').top - y('#hours .hx').bottom < 8; })];
  out.key = await texts(p, '#may .rkey > span');
  out.arrows = await p.evaluate(() => [...document.querySelectorAll('#page .tk')].filter(b => getComputedStyle(b, '::after').content !== '"›"').length);
  out.cut = await p.evaluate(() => [...document.querySelectorAll('#may .sub,#may .name,#page .rest')].filter(x => x.scrollWidth > x.clientWidth + 1 && getComputedStyle(x).overflow === 'hidden' || /…|\.\.\./.test(x.textContent)).length);
  out.bar = await p.locator('#bar').isVisible();
  out.card = await p.locator('#hours').innerText();
  out.marks = await p.evaluate(() => [...document.querySelectorAll('svg.rk')].map(m => { const r = m.getBoundingClientRect(), c = m.querySelector('circle').getBoundingClientRect(); return [m.getAttribute('class'), Math.round(r.width), Math.round(r.height), c.width > 17]; }));
  out.now = await p.evaluate(() => { const t = document.querySelector('.wt').getBoundingClientRect(), n = document.querySelector('.wn').getBoundingClientRect(); return (n.left + n.width / 2 - t.left) / t.width; });
  await p.locator('[data-k="rule:week"]').click();
  out.week = await p.evaluate(() => [...document.querySelectorAll('#detail .wd')].map(d => [d.querySelector('.wl').textContent, d.querySelectorAll('.wo').length, d.querySelectorAll('.ww').length, d.querySelectorAll('.wn').length]));
  out.figures = await texts(p, '#detail .wd .ws');
  out.weekText = await p.locator('#detail').innerText();
  await p.keyboard.press('Escape');
  out.bold = await p.locator('#yours b').count();
  await p.locator('[data-k="rule:force"]').click();
  out.rule = { at: p.url().split('/').pop(), text: await p.locator('#detail').innerText(), focus: await p.evaluate(() => document.activeElement.className) };
  await p.keyboard.press('Escape');
  out.shut = { hidden: await p.locator('#detail').isHidden(), focus: await p.evaluate(() => document.activeElement.dataset.k), at: p.url().split('/').pop() };
  await p.locator('[data-k="rule:account"]').click();
  out.written = await p.locator('#detail').innerText();
  await p.locator('#detail .dx').click();
  await p.locator('[data-k="rule:scan"]').click();
  out.scan = await texts(p, '#detail .tries li');
  await p.locator('#detail .dx').click();
  for (const id of ['asks:0', 'models', 'halts']) {
    await p.locator(`[data-k="rule:${id}"]`).click();
    out[id] = await p.locator('#detail').innerText();
    await p.locator('#detail .dx').click();
    await p.waitForTimeout(100);
    out[id + ':focus'] = await p.evaluate(() => document.activeElement.dataset.k);
  }
  out.first = await texts(p, '#yours .tk');
  await p.locator('[data-k="rule:yours"]').click();
  out.all = await p.locator('#detail .tk').count();
  out.bare = await p.evaluate(() => [...document.querySelectorAll('#detail .tk')].filter(b => !b.querySelector('.gist').textContent.trim()).length);
  out.boldAll = await p.locator('#detail b').count();
  const last = p.locator('#detail .tk').last(), lastKey = await last.getAttribute('data-k');
  await last.scrollIntoViewIfNeeded();
  const far = await p.evaluate(() => document.querySelector('#detail').scrollTop);
  await last.click();
  out.inner = [p.url().split('=').pop(), await p.locator('#detail .dx').innerText()];
  await p.locator('#detail .dx').click();
  await p.waitForTimeout(250);
  out.again = [p.url().split('/').pop(), await p.locator('#detail h2').innerText(), Math.abs(await p.evaluate(() => document.querySelector('#detail').scrollTop) - far) < 3, far > 0, await p.evaluate(() => document.activeElement.dataset.k) === lastKey];
  await p.locator('[data-k="in:d-beta-grant"]').click();
  out.decision = await p.locator('#detail').innerText();
  await p.context().close();

  p = await open('rules?rule=push');
  out.direct = await p.locator('#detail h2').innerText();
  out.when = await p.locator('#detail').innerText();
  await p.context().close();
  p = await open('rules?rule=nothing');
  out.nothing = await p.locator('#detail').innerText();
  await p.context().close();

  p = await open('rules', 390, 844);
  out.phone = await p.evaluate(() => ({ wide: document.documentElement.scrollWidth, small: [...document.querySelectorAll('#page button')].filter(b => b.offsetHeight < 40).length }));
  await p.locator('[data-k="rule:week"]').tap();
  out.scale = await p.locator('#detail .hx span').evaluateAll(all => all.map(e => [e.innerText, e.getBoundingClientRect().height < 24]));
  await p.goBack(); await p.waitForTimeout(200);
  out.over.push(await p.evaluate(() => { const box = n => { const r = document.createRange(); r.selectNodeContents(n); const unseen = n.querySelector('.vh'); if (unseen) r.setEndBefore(unseen); return r.getBoundingClientRect(); }; return [...document.querySelectorAll('#page .tk')].filter(b => { const all = [...b.querySelectorAll('.n,.name,.sub,.asks,.gist,.why')].filter(e => e.getClientRects().length && e.textContent && e.offsetWidth > 1).map(box), end = b.getBoundingClientRect().right - 26;
    return all.some(r => r.right > end) || all.some((r, i) => all.slice(i + 1).some(o => r.left < o.right - 1 && o.left < r.right - 1 && r.top < o.bottom - 6 && o.top < r.bottom - 6)); }).map(b => b.dataset.k); }));
  await p.locator('[data-k="rule:yours"]').tap();
  await p.locator('#detail .tk').first().tap();
  await p.goBack();
  await p.waitForTimeout(250);
  out.levels = [await p.locator('#detail h2').innerText()];
  await p.goBack();
  await p.waitForTimeout(250);
  out.levels.push(await p.locator('#detail').isHidden(), p.url().split('/').pop());
  await p.locator('[data-k="rule:scan"]').tap();
  out.sheet = [await p.locator('#detail').isVisible(), await p.locator('#scrim').isVisible()];
  await p.goBack();
  await p.waitForTimeout(100);
  out.back = await p.locator('#detail').isHidden();
  await p.context().close();

  const as = change => async route => { const reply = await route.fetch(), d = await reply.json(); change(d); await route.fulfill({ response: reply, json: d }); };
  p = await open('rules', 1440, 900, as(d => { d.tried.force.refused = false; d.window = null; d.grants = d.words = d.asks = null; d.ran = null; d.unread = ['window', 'instructions', 'log']; }));
  out.noAsk = await p.locator('.mcol.asked').innerText();
  out.broken = { head: await head(p), warn: await p.locator('.warn1').innerText(), bad: await texts(p, '#may .bad'), hours: await p.locator('#hours').innerText(), yours: await p.locator('#yours').innerText(), who: await p.locator('#who').innerText() };
  await p.context().close();
  p = await open('rules', 1440, 900, route => route.fulfill({ status: 503, contentType: 'application/json', body: '{"error":"The harness\'s rules cannot be read."}' }));
  out.lost = [await head(p), await p.locator('#stale').innerText()];
  await browser.close();
  process.stdout.write(JSON.stringify({ ...out, errors }));
})().catch(e => { console.error(e); process.exit(1); });
"""


@unittest.skipUnless(playwright_here(), "Playwright is not installed")
class Browser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        with full_rules() as h:
            httpd = server.make_server(0, db=h.path / "logs" / "harness.db")
            threading.Thread(target=httpd.serve_forever, daemon=True).start()
            try:
                run = subprocess.run(["node", "-e", SCRIPT, f"http://127.0.0.1:{httpd.server_address[1]}/"], capture_output=True, text=True, timeout=120, env={**os.environ, "NODE_PATH": str(MODULES)})
            finally:
                httpd.shutdown()
                httpd.server_close()
        if run.returncode:
            raise AssertionError(run.stderr[-2000:])
        cls.got = json.loads(run.stdout)

    def test_the_page_opens_from_the_menu_with_every_rule_in_its_place(self):
        g = self.got
        self.assertEqual((g["head"].replace("\n", " "), g["menu"], g["unbuilt"], g["bar"]), ("It works by itself, and asks you for 4 things. Code holds 5 of its 12 limits.", "Rules", False, False))
        self.assertEqual(g["columns"], [["By itself", 4], ["After asking you", 4], ["Within a limit", 7], ["Never", 5]])
        self.assertEqual(g["asks"], [["What only you can do", "Your mailbox, a login"], ["Jobs, messages to users"], ["Scope you set", "A story, changing their targets"], ["Anything that cannot be undone"]])
        self.assertEqual(g["key"], ["5 held by code", "5 held in part", "Only written: 2 limits, and all 4 things it must ask you"])
        self.assertEqual(g["redrawn"], ["yes", ["rule:push"], "yes", 0])
        self.assertEqual(g["scale"], [[x, True] for x in ("00", "06", "12", "18", "24")])
        self.assertEqual((g["over"], g["level"]), ([[], []], [1, True]))
        self.assertEqual((g["arrows"], g["cut"]), (0, 0))                 # every row that opens says so, and none of its words is cut

    def test_every_mark_is_drawn_whole(self):
        # no other page's style reaches a mark: the half-held one was a dot under Cost's `.part`
        marks = self.got["marks"]
        self.assertEqual([m for m in marks if m[1:] != [20, 20, True]], [])
        self.assertIn("rk half", [m[0] for m in marks])

    def test_the_hours_are_drawn_where_they_are(self):
        self.assertEqual([w[:3] for w in self.got["week"]], [["Today", 1, 2], ["Fri 12", 1, 2], ["Sat 13", 1, 1], ["Sun 14", 1, 1], ["Mon 15", 2, 3], ["Tue 16", 1, 2], ["Wed 17", 1, 2]])
        self.assertEqual([w[3] for w in self.got["week"]], [1, 0, 0, 0, 0, 0, 0])
        self.assertAlmostEqual(self.got["now"], 9.5 / 24, places=2)

    def test_every_day_has_its_hours_in_figures(self):
        g, usual = self.got, "00:10 to 06:20"
        self.assertEqual(g["figures"], [usual] * 4 + ["00:10 to 03:00, 04:00 to 06:20"] + [usual] * 2)
        for words in ("Closed now", "Opens tomorrow at 00:10.", "Today", usual, "The whole week, and a difference in the hours"):
            self.assertIn(words, g["card"])
        for words in ("In your instructions only", "Your instructions list other hours"):
            self.assertIn(words, g["weekText"])

    def test_what_is_named_on_the_page_is_told_in_full_beside_it(self):
        g = self.got
        for words in ("What only you can do: your mailbox, a login.", "Scope you set: a story, changing their targets.", "Only written, in your instructions"):
            self.assertIn(words, g["asks:0"])
        for words in ("Work that decides about money, and every fresh review", "extra high effort", "What really ran", "2 phases in the last 7 days"):
            self.assertIn(words, g["models"])
        for words in ("on a question for permission. Then your phone gets a message.", "between two tries while the usage limit holds."):
            self.assertIn(words, g["halts"])
        self.assertEqual([g[k + ":focus"] for k in ("asks:0", "models", "halts")], ["rule:asks:0", "rule:models", "rule:halts"])

    def test_the_rule_of_the_release_says_when(self):
        for words in ("The hours", "Closed now. Opens tomorrow at 00:10.", "Today: 00:10 to 06:20."):
            self.assertIn(words, self.got["when"])

    def test_one_rule_shows_the_guards_answer_and_shuts_again(self):
        g = self.got
        self.assertEqual((g["rule"]["at"], g["rule"]["focus"]), ("rules?rule=force", "dx"))
        for words in ("Held by code", "git push --force origin story/WEB-1", "It was refused.", "No: --force", "How often it refused something is not on record.", "Kept in pretool_bash.py"):
            self.assertIn(words, g["rule"]["text"])
        self.assertEqual(g["shut"], {"hidden": True, "focus": "rule:force", "at": "rules"})
        for words in ("Only written", "Never switch accounts on your own", "Under “Autopilot”", "No code checks it."):
            self.assertIn(words, g["written"])

    def test_a_decision_is_read_in_its_own_words(self):
        g = self.got
        self.assertEqual((len(g["first"]), g["all"], g["bare"]), (3, 17, 0))
        self.assertTrue(all(len(x.split("\n")) == 3 for x in g["first"]), g["first"])           # its name, how long it holds, and its words: never the title alone
        for words in ("Beta grant", "Holds until you change it.", "Goes ahead by the card's recommendation"):
            self.assertIn(words, self.got["decision"])
        self.assertEqual((g["bold"], g["boldAll"]), (0, 0))                             # what the file holds is text, never a tag

    def test_a_decision_opened_from_the_list_leads_back_to_its_place_there(self):
        g = self.got
        self.assertEqual(g["inner"][1], "Back to the list")
        self.assertEqual(g["again"], ["rules?rule=yours", "What you decided", True, True, True])
        self.assertEqual(g["levels"], ["What you decided", True, "rules"])

    def test_each_answer_of_the_guard_stands_with_its_command(self):
        self.assertEqual([("It was refused." in x, len(x.split("\n"))) for x in self.got["scan"]], [(True, 3), (True, 3)])

    def test_an_address_opens_its_rule_and_one_that_is_not_there_says_so(self):
        self.assertEqual(self.got["direct"], "Release the app")
        self.assertIn("This rule is not on record.", self.got["nothing"])

    def test_a_phone_has_it_whole_and_its_back_shuts_the_sheet(self):
        self.assertEqual((self.got["phone"], self.got["sheet"], self.got["back"]), ({"wide": 390, "small": 0}, [True, True], True))

    def test_what_does_not_hold_or_cannot_be_read_is_said(self):
        b = self.got["broken"]
        self.assertEqual(b["head"], "One guard does not hold: overwrite shared work.")
        self.assertIn("The hours of the app, your written instructions and the harness log cannot be read", b["warn"])
        self.assertIn("Not held", b["bad"])
        self.assertIn("The hours cannot be read.", b["hours"])
        self.assertIn("Your instructions cannot be read.", b["yours"])
        self.assertIn("What really ran cannot be read.", b["who"])
        self.assertIn("What it must ask you cannot be read.", self.got["noAsk"])
        self.assertEqual(self.got["lost"][0], "The rules cannot be shown.")
        self.assertIn("rules cannot be read", self.got["lost"][1])

    def test_no_error_was_raised(self):
        self.assertEqual(self.got["errors"], [])


if __name__ == "__main__":
    unittest.main()
