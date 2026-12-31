"""The Proof page driven in a browser (SCR-7): the gaps, the four checks, the receipts, one receipt by a click and by its address, the filter, a phone's sheet, and Back.
Invented receipts of the real reading, the real server, headless Chromium. Skipped where Playwright is not installed.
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
sys.path.insert(0, str(ROOT / "ui"))
sys.path.insert(0, str(ROOT / "tests"))

import server  # noqa: E402
from test_ui_browser import MODULES, invented_log, playwright_here  # noqa: E402
from test_ui_plan import state, task  # noqa: E402
from test_ui_receipts import Repo  # noqa: E402

LIVE = ["verified", "pending_deployment", "not_applicable"]


def invented_product(folder: Path) -> Path:
    """A product's repository with its plan: 27 receipts, 3 with a gap, one still in progress; the newest with a proof of every kind."""
    repo = Repo(folder / "product")
    plan = repo.path / "docs" / "STATE.json"
    plan.parent.mkdir()
    old = [task(f"OLD-{i}", "done", title=f"Finished part {i}", lane="light", production_verification={"status": LIVE[i % 3], "evidence": "Read."}) for i in range(22)]
    plan.write_text(json.dumps(state(
        task("WEB-1", "done", title="Keep the menu from <b>jumping</b>", lane="decision path", priority="P1", story="docs/card.md", review_receipt="docs/review.md", origin="The owner: 'it jumps'.",
             production_verification={"status": "failed", "evidence": "It still <i>jumps</i>. Card WEB-2."}, owner_decisions=["Blue, not red."]),
        task("WEB-2", "done", title="The menu stands still", lane="light", production_verification={"status": "verified"}),
        task("WEB-3", "done", title="No review on record", lane="decision path"),
        task("WEB-4", "done", title="Its code came with no test", lane="light"),
        task("WEB-5", "in_progress", title="Half of a blue foot"), *old)))
    (repo.path / "docs" / "card.md").write_text("# WEB-1\n\n## Done when\n\n" + "".join(f"- Point {i} holds.\n" for i in range(5)))
    (repo.path / "docs" / "review.md").write_text("**Verdict: accepted.** Every point holds.")
    repo.commit("start")
    for i in range(22):
        repo.commit(f"OLD-{i}: part {i}", f"core/part{i}.py", f"tests/test_part{i}.py", at=f"2027-02-{i + 1 if i < 14 else 15 + (i - 14) // 2:02}T10:00:00Z")      # eight of them in one week
    repo.push("2027-02-25T10:00:00Z")
    for i in range(6):
        repo.commit(f"WEB-1: step {i} of the menu", "core/menu.py", "tests/test_menu.py", at=f"2027-03-0{i + 1}T10:00:00Z")
    repo.commit("WEB-2: still", "core/menu.py", "tests/test_menu.py", at="2027-03-07T10:00:00Z")
    repo.push("2027-03-08T10:00:00Z")
    repo.commit("WEB-3: words", "docs/words.md", at="2027-03-08T11:00:00Z")
    repo.commit("WEB-4: code alone", "core/foot.py", at="2027-03-09T10:00:00Z")
    return plan


SCRIPT = r"""
const { chromium } = require('playwright');
const base = process.argv[1], out = {}, errors = [];
(async () => {
  const browser = await chromium.launch({ args: ['--disable-3d-apis'] });
  const ready = async p => { await p.waitForTimeout(80); await p.waitForSelector('#page[aria-busy=false]', { state: 'attached' }); };
  const open = async (path, width = 1440, height = 900, change) => {
    const c = await browser.newContext({ viewport: { width, height }, isMobile: width < 1000, hasTouch: width < 1000, serviceWorkers: 'block' });
    const p = await c.newPage();
    p.setDefaultTimeout(8000);
    p.on('pageerror', e => errors.push(String(e)));
    p.on('console', m => m.type() === 'error' && !/outfit|503|404|ERR_FAILED/.test(m.location().url + m.text()) && errors.push(m.text()));
    // the invented weeks end on that day, whatever the day of the test
    await p.route('**/receipts.json*', change || (async r => r.fulfill({ json: { ...await (await r.fetch()).json(), now: '2027-03-10T06:00:00Z' } })));
    await p.goto(base + path);
    await ready(p);
    return p;
  };
  const clean = t => t.replace(/\u2060/g, '').replace(/\s+/g, ' ').trim();
  const text = async (p, s) => (await p.locator(s + ':visible').count()) ? clean(await p.locator(s + ':visible').first().innerText()) : '';
  const texts = async (p, s) => (await p.locator(s).evaluateAll(all => all.map(e => e.innerText))).map(clean);
  const click = async (p, s) => { await p.locator(s).first().click(); await ready(p); };
  const at = p => new URL(p.url()).pathname.slice(1) + new URL(p.url()).search;
  const focus = p => p.evaluate(() => document.activeElement.dataset.k || document.activeElement.tagName);
  const receipt = p => p.waitForSelector('#detail .srow');
  const press = async (p, id) => { await click(p, `[data-k="part:${id}"]`); return clean(await p.locator('#detail .sbody').innerText()); };
  const weeks = async p => (await p.locator('#receipts .fold').evaluateAll(all => all.map(h => [h.querySelector('b').innerText, h.querySelector('span').innerText, h.firstChild.getAttribute('aria-expanded')]))).map(w => w.map(clean));

  // 1. a computer
  let p = await open('proof');
  out.head = [await text(p, 'h1'), await text(p, '#sub')];
  out.gaps = await texts(p, '#gaps .name, #gaps .why');
  out.html = await p.locator('#page b:text("jumping")').count();
  out.sums = [await texts(p, '#checks4 h3'), await texts(p, '#checks4 .worst'), await p.locator('#checks4 .sum').count()];
  await click(p, '[data-k=sums]');
  out.sums.push(await p.locator('#checks4 .worst').count(), await p.locator('#checks4 .sum').count(), await focus(p));
  await click(p, '[data-k=sums]');
  out.weeks = await weeks(p);
  out.bar = await p.locator('[data-k="week:2027-03-08"] .meter').evaluate(m => [...m.children].map(i => i.className));
  out.rows = [await p.locator('#receipts .tk').count(), await p.locator('#receipts .tk .ck').evaluateAll(all => all.slice(0, 4).map(c => c.title)), await text(p, '#receipts .tk')];
  // each mark stands under its own column's head
  out.columns = await p.evaluate(() => { const middle = e => { const r = e.getBoundingClientRect(); return (r.left + r.right) / 2; }; const head = [...document.querySelectorAll('.rc.head span')].map(middle);
    return [head.length, [...document.querySelectorAll('.tk.rc')].every(r => [...r.querySelectorAll('.mk')].every((c, i) => Math.abs(middle(c) - head[i]) <= 2))]; });
  // a press unfolds a week under its row, the rest of it and the older weeks come when asked for
  await click(p, '[data-k="week:2027-02-15"]');
  out.unfolded = [await p.locator('#receipts .tk').count(), await focus(p)];
  await click(p, '[data-k="more:2027-02-15"]');
  await click(p, '[data-k="week:2027-03-08"]');
  out.unfolded.push(await p.locator('#receipts .tk').count(), (await weeks(p)).map(w => w[2]).join(' '));
  await click(p, '[data-k="week:2027-02-15"]');
  await click(p, '[data-k="week:2027-03-08"]');

  // 2. one receipt: what it says at once, its parts one at a time, on to the task that followed, and shut with the focus back
  await click(p, '[data-k="gap:WEB-1"]');
  await receipt(p);
  out.one = [await text(p, '#detail h2'), await text(p, '#detail .snow'), await text(p, '#detail .snext'), await texts(p, '#detail .srow'), await p.locator('#detail .srow .mk').evaluateAll(all => all.map(m => m.getAttribute('class'))), await text(p, '#detail .place')];
  out.live = await press(p, 'live');
  out.liveHtml = await p.locator('#detail i:text("jumps"), #detail h2 b').count();
  await press(p, 'asked');
  out.asked = [await p.locator('#detail .sbody li').count(), await text(p, '#detail .sbody .words'), await p.locator('#detail [aria-expanded=true]').count()];
  await press(p, 'push');
  out.commits = await texts(p, '#detail .record li .clamp');
  out.decided = await press(p, 'decided');
  out.made = await press(p, 'made');
  await press(p, 'live');
  await click(p, '[data-k="led:WEB-2"]');
  await receipt(p);
  out.hop = [await text(p, '#detail h2'), await text(p, '#detail .snow'), at(p), await text(p, '#detail .dx')];
  await p.goBack(); await ready(p); await receipt(p);
  out.hopBack = [await text(p, '#detail h2'), at(p), await p.locator('[data-k="part:live"]').getAttribute('aria-expanded')];
  // the arrows go from one gap to the next when it was opened from there; the part stays open
  out.turn = [await p.locator('[data-k="d:after"]').isDisabled()];
  await p.keyboard.press('ArrowLeft'); await ready(p); await receipt(p);
  out.turn.push(at(p), await p.locator('[data-k="part:live"]').getAttribute('aria-expanded'));
  await p.keyboard.press('ArrowRight'); await ready(p); await receipt(p);
  // to another page from a part, and back into it
  await click(p, '[data-k="led:WEB-2"]'); await receipt(p);
  await press(p, 'runs');
  await click(p, '[data-k="d:cost"]');
  out.toCost = [at(p), await p.locator('#detail').isHidden()];
  await p.goBack(); await ready(p); await receipt(p);
  out.costBack = [await text(p, '#detail h2'), at(p), await p.locator('[data-k="part:runs"]').getAttribute('aria-expanded'), await focus(p)];
  await p.reload(); await ready(p); await receipt(p);
  out.reload = [await text(p, '#detail h2'), at(p)];
  // shut, it leads to the one it was opened from, and that to the list
  await p.keyboard.press('Escape'); await p.waitForTimeout(300);
  out.steps = [await text(p, '#detail h2'), at(p)];
  await p.keyboard.press('Escape'); await p.waitForTimeout(300);
  out.shut = [await p.locator('#detail').isHidden(), at(p)];
  await click(p, '[data-k="week:2025-03-03"]');
  await click(p, '[data-k="receipt:WEB-1"]');
  await receipt(p);
  await p.keyboard.press('Escape'); await p.waitForTimeout(200);
  out.focus = [await focus(p), await p.title(), (await weeks(p)).map(w => w[2]).join(' ')];

  // 3. the filter, and Back from the tokens of one
  await p.fill('.find', 'part 1'); await ready(p);
  out.found = [await text(p, 'h1'), await p.locator('#gaps').count(), await p.locator('#receipts .tk').count()];
  out.matched = (await weeks(p)).map(w => w[1]);
  await p.fill('.find', 'nowhere'); await ready(p);
  out.none = [await text(p, 'h1'), await text(p, '.none')];
  await click(p, '.clear');
  // an answer of a check lists its receipts, and goes again
  await click(p, '[data-k=sums]');
  await click(p, '[data-k="sum:live:Failed"]');
  out.picked = [await text(p, 'h1'), await p.locator('#receipts .tk').count(), await focus(p), (await texts(p, '.fbtn')).filter(t => /:/.test(t))];
  await click(p, '[data-k="sum:live:Failed"]');
  out.unpicked = await p.locator('#receipts .tk').count();

  // 4. by its address: opened, and shut the address is the page's own; one that does not exist says so
  p = await open('proof?task=WEB-1');
  await receipt(p);
  out.address = [at(p), await text(p, '#detail h2')];
  await p.keyboard.press('Escape'); await ready(p);
  out.addressShut = [at(p), await p.locator('#detail').isHidden()];
  p = await open('proof?task=NOT-1');
  await p.waitForFunction(() => /no receipt/.test(document.querySelector('#detail').innerText));
  out.unknown = await text(p, '#detail .mut');
  p = await open('tasks');
  await click(p, '[data-k="List:done"]');
  await click(p, '[data-k="done:WEB-1"]');
  await click(p, '[data-k="part:proof"]');
  await p.waitForSelector('[data-k="d:proof"]');
  await click(p, '[data-k="d:proof"]');
  await receipt(p);
  out.fromTasks = [at(p), await text(p, '#detail .snow'), await text(p, '#detail .dx')];
  await click(p, '#detail .dx'); await p.waitForTimeout(200);
  out.fromTasks.push(at(p));

  // 5. a phone: every mark says its check; a receipt is a sheet that Back shuts, also when it came by its address
  p = await open('proof', 360, 800);
  out.phone = [(await texts(p, '#gaps .tk')).length, (await texts(p, '#receipts .ck')).slice(0, 4), await text(p, '.marks4'), await p.evaluate(() => document.documentElement.scrollWidth <= innerWidth)];
  await click(p, '[data-k="receipt:WEB-4"]');
  await receipt(p);
  out.sheet = await p.evaluate(() => [document.querySelector('#main').inert, document.querySelector('#detail').getBoundingClientRect().bottom === innerHeight]);
  await p.goBack(); await ready(p);
  out.back = [await p.locator('#detail').isHidden(), at(p)];
  // from one receipt to the next: Back leads to the first, then to the list; the way out leads to the list at once
  await click(p, '[data-k="gap:WEB-1"]'); await receipt(p); await press(p, 'live');
  await click(p, '[data-k="led:WEB-2"]'); await receipt(p);
  out.phoneHop = [await text(p, '#detail h2'), at(p)];
  await p.goBack(); await ready(p); await receipt(p);
  out.phoneHop.push(await text(p, '#detail h2'), at(p));
  await p.goBack(); await ready(p);
  out.phoneHop.push(await p.locator('#detail').isHidden(), at(p));
  await click(p, '[data-k="gap:WEB-1"]'); await receipt(p); await press(p, 'live');
  await click(p, '[data-k="led:WEB-2"]'); await receipt(p);
  await click(p, '#detail .dx'); await p.waitForTimeout(300);
  out.phoneUp = [await text(p, '#detail h2'), at(p)];
  await click(p, '#detail .dx'); await p.waitForTimeout(300);
  out.phoneOut = [await p.locator('#detail').isHidden(), at(p), await p.evaluate(() => document.querySelector('#main').inert)];
  // the four checks: one row under the receipts, all of them after a press, and one answer brings the list into view
  out.short = [await text(p, '#checks4'), await p.locator('#checks4 .four').count(), await p.evaluate(() => document.querySelector('#checks4').getBoundingClientRect().top > document.querySelector('#receipts').getBoundingClientRect().top)];
  await click(p, '[data-k=sums]');
  await click(p, '[data-k="sum:live:Failed"]');
  out.chips = [await texts(p, '.chip'), await p.evaluate(() => document.querySelector('#receipts .tk').getBoundingClientRect().bottom <= document.querySelector('#foot').getBoundingClientRect().top)];
  // on a low screen the list stands above what is looked at: it is brought there
  p = await open('proof', 360, 480);
  await click(p, '[data-k=sums]');
  await p.evaluate(() => scrollTo(0, document.documentElement.scrollHeight));
  await click(p, '[data-k="sum:review:Not needed"]');
  await p.waitForTimeout(200);
  out.brought = await p.evaluate(() => Math.round(document.querySelector('#receipts').getBoundingClientRect().top));
  p = await open('proof?task=WEB-1', 360, 800);
  await receipt(p);
  await p.goBack(); await p.waitForTimeout(300);
  out.backAddress = [await p.locator('#detail').isHidden(), at(p)];

  // 6. a tablet: a week's words have the whole width
  p = await open('proof', 768, 1024);
  out.tablet = await p.locator('#receipts .fold').evaluateAll(all => Math.max(...all.map(h => h.offsetHeight)));

  // 7. nothing begun, and records that cannot be read
  p = await open('proof', 390, 844, r => r.fulfill({ json: { now: '2027-03-10T06:00:00Z', seen: 'x', receipts: [] } }));
  out.empty = [await text(p, 'h1'), await text(p, '.none')];
  p = await open('proof', 390, 844, r => r.fulfill({ status: 503, json: { error: 'The receipts cannot be worked out.' } }));
  out.broken = [await text(p, 'h1'), await text(p, '#stale p')];
  out.errors = errors;
  console.log(JSON.stringify(out));
  await browser.close();
})().catch(e => { console.error(e); process.exit(1); });
"""


@unittest.skipUnless(playwright_here(), "Playwright is not installed")
class Driven(unittest.TestCase):
    maxDiff = None

    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        httpd = server.make_server(0, db=invented_log(folder), plan_file=invented_product(folder))
        thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        cls.addClassCleanup(httpd.server_close)
        cls.addClassCleanup(httpd.shutdown)
        run = subprocess.run(["node", "-e", SCRIPT, f"http://127.0.0.1:{httpd.server_address[1]}/"], capture_output=True, text=True, timeout=240, env={**os.environ, "NODE_PATH": str(MODULES)})
        if run.returncode:
            raise AssertionError(run.stderr[-3000:])
        cls.got = json.loads(run.stdout)

    def test_what_is_wrong_stands_first(self):
        self.assertTrue(self.got["head"][0].startswith("3 of 26 finished tasks have a gap in their proof."), self.got["head"])
        self.assertEqual(self.got["gaps"], ["Its code came with no test", "No test came with its code.", "No review on record", "It is on the decision path and no review is on record.",
                                            "Keep the menu from <b>jumping</b>", "Its live check failed. It went to WEB-2 (done and seen working)."])
        self.assertEqual(self.got["html"], 0)

    def test_the_four_checks(self):
        names, worst, answers, *opened = self.got["sums"]
        self.assertEqual((names, len(worst), answers), (["Tests", "Review", "Pushed", "Seen live"], 4, 0))
        self.assertEqual((worst[0], worst[3]), ("No test 1", "Failed 1"))
        self.assertEqual(opened[0], 0)
        self.assertGreater(opened[1], 4)
        self.assertEqual(opened[2], "sums")

    def test_the_receipts_are_folded_by_week_and_the_newest_stands_open(self):
        weeks = self.got["weeks"]
        self.assertEqual([w[0] for w in weeks], ["Not finished yet", "This week", "15 to 21 February", "8 to 14 February", "1 to 7 February", "3 to 9 March 2025"])
        self.assertEqual([w[2] for w in weeks], ["false", "true", "false", "false", "false", "false"])
        self.assertEqual(weeks[1][1], "2 finished · 2 with a gap")
        self.assertEqual(self.got["bar"], ["gap"])

    def test_a_receipt_is_a_name_and_four_marks_that_can_be_heard(self):
        count, marks, said = self.got["rows"]
        self.assertEqual((count, len(marks)), (2, 4))
        self.assertEqual([m.split(":")[0] for m in marks], ["Tests", "Review", "Pushed", "Seen live"])
        self.assertTrue(all(m in said for m in marks), said)
        self.assertEqual(self.got["columns"], [4, True])

    def test_a_press_unfolds_a_week(self):
        self.assertEqual(self.got["unfolded"], [8, "week:2027-02-15", 8, "false false true false false false"])

    def test_one_receipt(self):
        title, now, then, rows, marks, place = self.got["one"]
        self.assertEqual((title, now, then), ("Keep the menu from <b>jumping</b>", "It has a gap: its live check failed.", "It went to WEB-2, which is done and seen working."))
        self.assertEqual(rows, ["Seen live Failed", "Tests Not on record", "Review Accepted", "Pushed 8 Mar", "What was done last No session sums up the whole", "What it had to do 5 points, and where it came from",
                                "Sessions and tokens 4 sessions, tokens not on record", "Your decisions 1 on record"])
        self.assertEqual((marks, place), (["mk gap", "mk thin", "mk good", "mk good"], "3 of 3"))
        self.assertIn("It still <i>jumps</i>.", self.got["live"])
        self.assertEqual(self.got["liveHtml"], 0)
        self.assertEqual(self.got["asked"], [5, "The owner: 'it jumps'.", 1])
        self.assertEqual(self.got["commits"], [f"WEB-1: step {i} of the menu" for i in (5, 4, 3)])
        self.assertEqual(self.got["decided"], "Blue, not red.")
        self.assertIn("Did the thing.", self.got["made"])

    def test_from_one_to_the_next_and_back(self):
        self.assertEqual(self.got["hop"], ["The menu stands still", "The record is thin: no run of its tests is on record.", "proof?task=WEB-2", "Back to WEB-1"])
        self.assertEqual(self.got["hopBack"], ["Keep the menu from <b>jumping</b>", "proof?task=WEB-1", "true"])
        self.assertEqual(self.got["turn"], [True, "proof?task=WEB-3", "true"])
        self.assertEqual(self.got["toCost"], ["cost?task=WEB-2", True])
        self.assertEqual(self.got["costBack"], ["The menu stands still", "proof?task=WEB-2", "true", "d:cost"])
        self.assertEqual(self.got["reload"], ["The menu stands still", "proof?task=WEB-2"])
        self.assertEqual((self.got["steps"], self.got["shut"]), (["Keep the menu from <b>jumping</b>", "proof?task=WEB-1"], [True, "proof"]))
        self.assertEqual(self.got["focus"][:2], ["receipt:WEB-1", "Harness · Proof"])

    def test_the_filter(self):
        self.assertEqual(self.got["found"], ["12 receipts match. 5 have something still to come.", 0, 12])
        self.assertEqual(self.got["none"], ["Nothing matches. Change the search or the filter to see the receipts again.", "No receipt here."])

    def test_a_filter_says_how_many_of_a_week_match(self):
        self.assertTrue(self.got["matched"])
        self.assertTrue(all("match" in t or "the one there is" in t for t in self.got["matched"]), self.got["matched"])
        self.assertLess(self.got["tablet"], 90)

    def test_an_answer_of_a_check_lists_its_receipts(self):
        self.assertEqual((self.got["picked"], self.got["unpicked"]), (["1 receipt matches. It has a gap.", 1, "sum:live:Failed", ["Seen live: Failed"]], 2))

    def test_a_receipt_has_an_address(self):
        self.assertEqual(self.got["address"], ["proof?task=WEB-1", "Keep the menu from <b>jumping</b>"])
        self.assertEqual(self.got["addressShut"], ["proof", True])
        self.assertEqual(self.got["unknown"], "This task has no receipt: it is not in the planning file, or not begun.")
        self.assertEqual(self.got["fromTasks"], ["proof?task=WEB-1", "It has a gap: its live check failed.", "Back to the task", "tasks?task=WEB-1"])

    def test_a_phone(self):
        self.assertEqual(self.got["phone"], [3, ["Tests: No test.", "Review: Not needed.", "Pushed: Waits.", "Seen live: Not on record."], "Marks: tests, review, pushed, seen live.", True])
        self.assertEqual(self.got["sheet"], [True, True])
        self.assertEqual(self.got["phoneHop"], ["The menu stands still", "proof?task=WEB-2", "Keep the menu from <b>jumping</b>", "proof?task=WEB-1", True, "proof"])
        self.assertEqual(self.got["phoneUp"], ["Keep the menu from <b>jumping</b>", "proof?task=WEB-1"])
        self.assertEqual(self.got["phoneOut"], [True, "proof", False])
        self.assertEqual(self.got["short"], ["How each check came out", 0, True])
        self.assertTrue(-5 <= self.got["brought"] <= 60, self.got["brought"])
        self.assertEqual(self.got["chips"], [["Seen live: Failed ×"], True])
        self.assertEqual((self.got["back"], self.got["backAddress"]), ([True, "proof"], [True, "proof"]))

    def test_empty_and_broken(self):
        self.assertEqual(self.got["empty"], ["No task has a receipt yet.", "The first one comes with the first task that is begun."])
        self.assertEqual(self.got["broken"], ["The receipts cannot be shown.", "The receipts cannot be worked out."])
        self.assertEqual(self.got["errors"], [])


if __name__ == "__main__":
    unittest.main()
