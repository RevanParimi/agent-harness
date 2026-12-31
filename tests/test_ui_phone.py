"""The phone check (MOB-1): ui/phone_check.js finds each fault it promises to find, and the built pages pass it.

The same file is run by hand with the Chrome DevTools tool on real data (ui/PHONE-CHECK.md, which also
holds the sizes). Here: a planted fault for every rule, then every built page on an invented log.
"""
from __future__ import annotations

import contextlib
import functools
import json
import os
import re
import sqlite3
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "ui"))
sys.path.insert(0, str(ROOT / "tests"))

import health  # noqa: E402
import server  # noqa: E402
from test_ui_alerts_browser import full_triage  # noqa: E402
from test_ui_rules_browser import full_rules  # noqa: E402
from test_ui_browser import MODULES, playwright_here  # noqa: E402
from test_ui_sessions_browser import full_log  # noqa: E402
from test_ui_health import NOW  # noqa: E402
from test_ui_health_browser import full_logs  # noqa: E402
from test_ui_models import Compared  # noqa: E402
from test_ui_track_browser import full_track  # noqa: E402
from test_ui_tasks_browser import invented_plan  # noqa: E402

CHECK = ROOT / "ui" / "phone_check.js"
SIZE = re.compile(r"`(\d+)x(\d+)x(\d),mobile,touch(,landscape)?`")


def sizes() -> list[list[int]]:
    """The written check's own list, so the test and the hand run can never differ."""
    text = (ROOT / "ui" / "PHONE-CHECK.md").read_text()
    return [[int(w), int(h), int(d)] for w, h, d, _ in SIZE.findall(text)]


GOOD = """<main><h1>Title</h1><p>Words of a good size.</p>
<button style="width:44px;height:44px">Go</button>
<input type="text" aria-label="Name" style="font-size:16px;height:44px">
<div style="overflow-x:auto;width:200px"><div style="width:900px;height:20px"></div></div></main>"""
# one planted fault for each rule; the name is the rule that must find it, and the only one that may
BAD = {
    "sideways": '<div style="width:500px;height:20px">wide</div>',
    "target": '<button style="width:44px;height:30px">Go</button>',
    "covered": '<div style="position:relative"><button style="width:60px;height:44px">Go</button>'
               '<div style="position:absolute;inset:0;background:#fff"></div></div>',
    "text": '<p style="font-size:12px">Small print</p>',
    "drawn text": '<canvas id="c" width="200" height="50" style="width:200px;height:50px"></canvas>'
                  '<script>addEventListener("resize",()=>{const g=document.querySelector("#c").getContext("2d");'
                  'g.font="11px sans-serif";g.fillText("tiny",5,20)})</script>',
    "field": '<input type="text" aria-label="Name" style="font-size:15px;height:44px">',
    "keyboard": '<div style="position:fixed;left:0;bottom:0"><input type="text" aria-label="Name" '
                'style="font-size:16px;height:44px"></div>',
    "too tall": '<div style="position:fixed;top:0;left:0;width:90px;height:1200px"></div>',
    "room": '<div style="height:2000px"><div style="position:sticky;top:0;height:460px;background:#eee"></div></div>',
    "collision": '<p style="height:20px;margin:0">First line</p><p style="margin:-14px 0 0">Second line</p>',
    "unseen": '<script>var Pages={at:()=>({id:"other"})}</script><button id="more" style="width:60px;height:44px" '
              'onclick="side.hidden=!side.hidden">All</button><div style="height:1500px"></div><div id="side" hidden>'
              '<p>Every page</p></div>',
    "cut": '<div style="width:80px;overflow:hidden;white-space:nowrap">A sentence with no room for its end</div>',
}
OTHER = '<script>var Pages={at:()=>({id:"other"})}</script>'
# faults of the same rules that a first version of the check let through (its review, 23 Dec 2026)
SUBTLE = [
    ("cut", "a picture pushed out of its box", '<div style="width:100px;overflow:hidden"><svg width="150" height="40" style="display:block"></svg></div>'),
    ("cut", "a button below the end of a box that does not scroll", '<div style="height:60px;overflow:hidden"><div style="height:80px"></div>'
     '<button style="width:60px;height:44px">Go</button></div>'),
    ("cut", "words cut by overflow: clip", '<div style="width:80px;overflow:clip;white-space:nowrap">A sentence with no room for its end</div>'),
    ("cut", "a line cut through its height", '<div style="height:10px;overflow:hidden;font-size:16px;line-height:20px">Half a line</div>'),
    ("covered", "a button under what its parent draws", '<style>#p{position:relative;width:60px}#p::after{content:"";position:absolute;inset:0;background:#fff}</style>'
     '<div id="p"><button style="width:60px;height:44px">Go</button></div>'),
    ("covered", "a button with one side covered", '<div style="position:relative;width:100px"><button style="width:100px;height:44px">Go</button>'
     '<div style="position:absolute;right:0;top:0;width:45px;height:44px;background:#fff"></div></div>'),
    ("target", "a small part that only looks like a control", '<div style="width:80px;height:20px;cursor:pointer">More</div>'),
    ("text", "small words from the style sheet", '<style>#p::before{content:"small print";font-size:9px}</style><p id="p">Words</p>'),
    ("text", "words in a shrunk picture", '<svg viewBox="0 0 300 60" width="100" height="20"><text x="5" y="40" font-size="16">Shrunk</text></svg>'),
    ("end", "the last words under the bar that stays", '<p style="height:1200px">First</p><p>Last words</p>'
     '<div style="position:fixed;left:0;right:0;bottom:0;height:60px;background:#eee"></div>'),
    ("behind", "a page still live behind its sheet", OTHER + '<div id="main"><button style="width:60px;height:44px">Go</button></div>'
     '<div id="side" hidden style="position:fixed;left:0;right:0;bottom:0;height:300px;background:#fff"><p>Every page</p></div>'
     '<nav id="tabs" style="position:fixed;bottom:300px"><button id="more" style="width:60px;height:44px" onclick="side.hidden=!side.hidden">All</button></nav>'),
    ("reach", "a way out at the top of the screen", OTHER + '<button class="dx" style="width:60px;height:44px">Back</button>'
     '<nav id="tabs" style="position:fixed;left:0;right:0;bottom:0"><button style="width:60px;height:44px">All</button></nav>'),
    ("not ready", "a page still reading", OTHER + '<script>var phoneCheckWait=200</script><div id="page" aria-busy="true"></div>'),
    ("not ready", "a page that could not read", OTHER + '<p id="stale" role="alert">Could not read.</p>'),
    ("not opened", "a full page whose parts did not open", '<script>var Pages={at:()=>({id:"tonight"})}</script><section id="late"><p>Sessions</p></section>'),
]
FINE = {
    "good": GOOD,
    # the bar grows as the check begins: the room below the last words follows when the browser draws, which on a busy box is later than a timer
    "a bar that has just grown": '<style>body{padding-bottom:var(--foot)}</style><p style="height:1200px">First</p><p>Last words</p>'
    '<div id="bar" style="position:fixed;left:0;right:0;bottom:0;height:60px;background:#eee"></div>'
    '<script>var Pages={at:()=>{bar.style.height="160px";const room=()=>document.body.style.setProperty("--foot",bar.offsetHeight+"px");'
    'requestAnimationFrame(()=>requestAnimationFrame(room));return null}}</script>',
    "small numbers in an enlarged picture": '<svg viewBox="0 0 100 40" width="300" height="120"><text x="5" y="20" font-size="8">Large</text></svg>',
    "a small part that takes no tap": '<button style="width:20px;height:20px;pointer-events:none;opacity:0">Go</button>',
    "words for a screen reader only": '<p>Seen</p><span style="position:absolute;width:1px;height:1px;overflow:hidden;white-space:nowrap">Not seen at all</span>',
    "a sheet that stays, written inside a box that cuts": '<div style="width:80px;height:20px;overflow:hidden"><div style="position:fixed;left:0;bottom:0;width:300px">'
    '<button style="width:200px;height:44px">A sentence that is longer than the box</button></div></div>',
    "a link over two lines": '<p style="width:200px;line-height:44px">Some words before it <a href="#x" style="display:inline;padding:12px 0">and a link that goes on</a></p>',
    "a card taller than the screen": '<div class="tap" style="cursor:pointer;height:1500px">Card</div>',
    "a box to tick inside its label": '<label style="display:flex;align-items:center;height:44px;width:200px"><input type="checkbox"> Tick</label>',
    "a list that scrolls": '<div style="height:60px;overflow:auto"><div style="height:80px"></div><button style="width:60px;height:44px">Go</button></div>',
}

SCRIPT = r"""
const { chromium } = require('playwright');
const fs = require('fs');
const { base, check, sizes, pages, planted } = JSON.parse(fs.readFileSync(0, 'utf8'));
const run = '(' + fs.readFileSync(check, 'utf8') + ')()';
(async () => {
  const browser = await chromium.launch({ args: ['--disable-3d-apis'] });
  const phone = ([width, height, deviceScaleFactor]) =>
    browser.newContext({ serviceWorkers: 'block', viewport: { width, height }, deviceScaleFactor, isMobile: true, hasTouch: true });
  const out = { planted: {}, pages: [], errors: [] };
  let c = await phone([390, 844, 2]);
  for (const [name, html] of planted) {
    const p = await c.newPage();
    await p.setContent('<!doctype html><meta name="viewport" content="width=device-width,initial-scale=1"><body style="margin:0">' + html);
    out.planted[name] = await p.evaluate(run);
    await p.close();
  }
  await c.close();
  const sized = async size => {
    const c = await phone(size);
    for (const at of pages) {
      const p = await c.newPage();
      p.on('pageerror', e => out.errors.push(String(e)));
      // tonight ends in every way a session can: the failed panel, the marks over the bars, the longest menu
      if (!at) await p.route('**/night.json*', async r => {
        const got = await (await r.fetch()).json();
        const one = { ...got.sessions[0], peak_context: 90000, cost_usd: 2, end: got.sessions[0].start + 40 };
        got.sessions.forEach(s => { s.story = 'evening triage'; });
        got.sessions.push(...['failed', 'you', 'back', 'handed'].map((result, i) => ({ ...one, id: 'x' + i, result, start: one.start + 60 * (i + 1), end: one.end + 60 * (i + 1) })));
        await r.fulfill({ contentType: 'application/json', body: JSON.stringify(got) });
      });
      await p.goto(base + at);
      await p.waitForSelector('#page[aria-busy=false]', { state: 'attached' });
      const busy = await p.locator('#page').getAttribute('aria-busy');
      const got = await p.evaluate(run);
      const after = await p.evaluate(() => [scrollY, document.querySelectorAll('.pop:not([hidden]),#side.open,.fsheet.open,#detail:not([hidden])').length]);
      // the figure and its small chart never touch, whatever the figure
      const gaps = await p.evaluate(() => [...document.querySelectorAll('.tile')].map(t => {
        const b = t.querySelector('.big'); b.textContent = '$148.77';
        const r = document.createRange(); r.selectNodeContents(b);
        const chart = t.querySelector('svg').getBoundingClientRect();
        return [chart.left - r.getBoundingClientRect().right, t.getBoundingClientRect().right - chart.right, chart.width];
      }));
      const rings = await p.evaluate(() => { const r = document.querySelector('#rings'); return r ? r.getBoundingClientRect().height / innerHeight : 0; });
      const layout = await p.evaluate(() => getComputedStyle(document.querySelector('#tabs')).display !== 'none');
      // a comma never starts a line: each one is on the line of the name before it
      const commas = await p.evaluate(() => {
        const box = document.querySelector('#names');
        // a line that just holds a name: there the comma after it has no room
        box.style.display = 'block';
        if (box.querySelector('button')) box.style.width = box.querySelector('button').getBoundingClientRect().width + 1 + 'px';
        const all = document.createTreeWalker(box, NodeFilter.SHOW_TEXT), tops = [];
        let last = null;
        for (let n; (n = all.nextNode());) {
          const r = document.createRange(); r.selectNodeContents(n); const q = r.getClientRects()[0];
          if (!q) continue;
          if (/^,/.test(n.data) && last !== null) tops.push(Math.abs(q.top - last));
          last = q.top;
        }
        return tops;
      });
      // the open filter at its fullest: no word in it breaks, and the hours can still be set
      let bar = null;
      if (layout && !at) {
        const all = p.locator('#names .nall');           // more than two tasks are one line, which opens them
        if (await all.count()) { await all.click(); await p.locator('#detail .tk').first().click(); } else await p.locator('#names button').first().click();
        await p.locator('.pf').click();
        await p.locator('.facet .opt:enabled').first().click();
        bar = await p.evaluate(() => ({ tall: Math.max(...[...document.querySelectorAll('.froll button')].filter(b => b.checkVisibility()).map(b => b.offsetHeight)),
          track: document.querySelector('.rt').offsetWidth, over: document.documentElement.scrollWidth - document.documentElement.clientWidth }));
      }
      // a session holds a phone's screen: nothing behind it takes a tap, and its way back shuts it
      let held = null;
      if (at.startsWith('?')) {
        await p.locator('#late .open').first().click();
        const inert = await p.evaluate(() => document.querySelector('#main').inert);
        if (layout) await p.locator('#detail .dx').tap(); else await p.touchscreen.tap(size[0] / 2, 8);
        held = [inert, await p.evaluate(() => [document.querySelector('#detail').hidden, document.querySelector('#main').inert])];
      }
      out.pages.push({ size, at, got, after, gaps, layout, commas, rings, held, busy, bar });
      await p.close();
    }
    await c.close();
  };
  const left = [...sizes], lane = async () => { while (left.length) await sized(left.shift()); };
  await Promise.all([lane(), lane(), lane(), lane()]);          // in one browser: the box allows no second
  // an answer that is slow, and one that fails: neither passes for a quiet night
  c = await phone([390, 844, 2]);
  for (const [name, answer] of [['slow', () => {}], ['lost', r => r.fulfill({ status: 503, contentType: 'application/json', body: '{"error":"x"}' })]]) {
    const p = await c.newPage();
    await p.addInitScript(() => { window.phoneCheckWait = 300; });
    await p.route('**/night.json*', answer);
    await p.goto(base);
    out[name] = await p.evaluate(run);
    await p.close();
  }
  // asked before the page has read, it waits, and still knows a phone from a computer
  {
    const p = await c.newPage();
    await p.route('**/night.json*', async r => { await new Promise(done => setTimeout(done, 500)); await r.continue(); });
    await p.goto(base + '?night=2025-03-09');
    out.early = await p.evaluate(run);
    await p.close();
  }
  // another night asked for with the arrow is "reading" too
  {
    const p = await c.newPage();
    await p.goto(base + '?night=2025-03-09');
    await p.waitForSelector('#page[aria-busy=false]');
    await p.route('**/night.json*', () => {});
    await p.locator('#earlier').click();
    out.arrow = await p.locator('#page').getAttribute('aria-busy');
  }
  await browser.close();
  process.stdout.write(JSON.stringify(out));
})().catch(e => { console.error(e); process.exit(1); });
"""


@contextlib.contextmanager
def every_page(folder: Path):
    """The real server with an invented log, plan, box, triage and estimator, so that every page is full. Gives its address."""
    path = full_log(folder)
    with contextlib.closing(sqlite3.connect(path)) as db:            # a second and a third task that used tokens, for the Cost page's lists
        for sid, n in (("s9-1", 400_000), ("s9-2", 90_000)):
            db.execute("INSERT INTO calls(session_id, call_id, n, ts, model, input, cache_read, output) VALUES(?, 'c1', 1, '2025-03-09T14:00:00Z',"
                       " 'claude-sonnet-5-6', 2, ?, 900)", (sid, n))
        # decisions, open questions and an old one, short and long, for the Decisions page
        for i in range(9):
            db.execute("INSERT INTO summaries(id, ts, title, story, run_id, body) VALUES(?, ?, ?, ?, NULL, ?)", (
                f"d{i}", f"2025-03-0{i + 1}T14:00:00Z", f"WEB-{i % 7} · implement, a part with a rather long name · light · done", f"WEB-{i % 7}",
                "**Decisions I took**\n" + "- Kept `a/long/path/that/has/no/space/in/it/anywhere/at_all.py` as it is: nobody asked for more.\n" * (i + 1)
                + "**Needs you**\n- Which one of the two should it be, and by when?\n- Optional: read a/long/path/that/has/no/space/in/it/anywhere.md\n"))
        db.commit()
    httpd = server.make_server(0, db=path, font=server.FONT, plan_file=invented_plan(folder), places=full_logs(folder / "box"), estimator=Compared.beside(full_track(folder / "est")))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        with mock.patch.object(health, "health_data", functools.partial(health.health_data, now=NOW)), full_triage(), full_rules():       # its logs are of that day
            yield f"http://127.0.0.1:{httpd.server_address[1]}/"
    finally:
        httpd.shutdown()
        httpd.server_close()


class Written(unittest.TestCase):
    def test_the_written_check_names_four_widths_upright_and_sideways(self):
        got = sizes()
        upright = [(w, h) for w, h, _ in got if w < h]
        self.assertEqual([w for w, _ in upright], [360, 390, 430, 768])
        sideways = sorted((h, w) for w, h, _ in got if w > h)
        self.assertEqual(sideways, sorted([*upright, (375, 667), (290, 800)]))      # an old small phone; what a browser's bars leave of 360

    def test_every_rule_of_the_check_is_explained_in_the_written_check(self):
        text = (ROOT / "ui" / "PHONE-CHECK.md").read_text()
        for rule in {*BAD, *(rule for rule, _, _ in SUBTLE)}:
            self.assertIn(f"| {rule} |", text)


@unittest.skipUnless(playwright_here(), "node with Playwright is not installed")
class Browser(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        given = {"check": str(CHECK), "sizes": sizes(),
                 "pages": ["?night=2025-03-09", "", "rules", "cost", "trends", "trends?week=2025-03-09", "decisions", "decisions?night=2025-03-09", "tasks", "proof", "health", "health?day=2027-03-08", "alerts", "alerts?day=2027-03-10", "points", "estimate", "models", "record", "sessions"],      # one session, as one task, is looked at from its list: the check opens it there, part by part
                 "planted": [*FINE.items(), *BAD.items(), *((what, html) for _, what, html in SUBTLE)]}
        with every_page(Path(tmp.name)) as base:
            run = subprocess.run(["node", "-e", SCRIPT], input=json.dumps({"base": base, **given}), capture_output=True, text=True,
                                 timeout=420, env={**os.environ, "NODE_PATH": str(MODULES)})
        if run.returncode:
            raise AssertionError(run.stderr[-2000:])
        cls.got = json.loads(run.stdout)

    def test_a_good_page_has_no_fault(self):
        for name in FINE:
            with self.subTest(name):
                self.assertEqual(self.got["planted"][name]["faults"], [])

    def test_each_planted_fault_is_found_by_its_own_rule_and_no_other(self):
        for rule, name in [*((rule, rule) for rule in BAD), *((rule, what) for rule, what, _ in SUBTLE)]:
            with self.subTest(name):
                self.assertEqual({f["rule"] for f in self.got["planted"][name]["faults"]}, {rule})

    def test_every_page_passes_at_every_size(self):
        for one in self.got["pages"]:
            with self.subTest(size=one["size"], page=one["at"] or "tonight"):
                self.assertEqual(one["got"]["faults"], [])
                if one["at"].startswith(("health", "alerts", "rules", "points", "estimate", "models", "record")):
                    self.assertTrue(one["got"]["full"])

    def test_a_page_still_reading_or_unable_to_read_does_not_pass(self):
        self.assertEqual([f["what"] for f in self.got["slow"]["faults"]], ["it is still reading"])
        self.assertEqual([f["what"] for f in self.got["lost"]["faults"]], ["it says that it could not read"])
        for one in self.got["pages"]:
            self.assertEqual(one["busy"], "false")
        self.assertEqual(self.got["arrow"], "true")

    def test_a_check_begun_before_the_page_has_read_waits_for_it(self):
        self.assertEqual(self.got["early"]["faults"], [])
        self.assertIn("the filter", self.got["early"]["states"])

    def test_the_open_filter_breaks_no_word_and_its_hours_can_be_set(self):
        for one in self.got["pages"]:
            if one["bar"]:
                self.assertLessEqual(one["bar"]["tall"], 46, one["size"])
                self.assertLessEqual(one["bar"]["over"], 0, one["size"])
                self.assertGreaterEqual(one["bar"]["track"], 180, one["size"])

    def test_the_check_opened_what_a_thumb_would_open(self):
        for one in self.got["pages"]:
            if one["at"].startswith("?night"):
                states = one["got"]["states"]
                filters = ("the filter", "the filter with a choice") if one["layout"] else ("Work menu", "Result menu", "Model menu")
                for name in ("as it opens", *filters, "a filter on", "every session", "one session"):
                    self.assertIn(name, states, one["size"])
                self.assertEqual("all pages" in states, one["layout"], one["size"])
            elif not one["at"]:
                self.assertIn("the questions", one["got"]["states"])

    def test_the_check_opened_the_sessions_page_and_one_session(self):
        for one in self.got["pages"]:
            states = one["got"]["states"]
            if one["at"] == "sessions":
                for name in ("the filter" if one["layout"] else "Started by menu", "a filter on", "the highest first", "a folded row", "one session", "every point", "a bar of the chart", "its figures",
                             "the calls of one tool", "the calls that failed", "the notes of the system", "an answer", "its helpers", *(["the sizes"] if one["layout"] else [])):
                    self.assertIn(name, states, one["size"])

    def test_the_check_leaves_the_page_as_it_found_it(self):
        for one in self.got["pages"]:
            self.assertEqual(one["after"], [0, 0], one["size"])

    def test_a_phone_held_sideways_keeps_the_phones_layout_and_a_tablet_does_not(self):
        for one in self.got["pages"]:
            self.assertEqual(one["layout"], min(one["size"][:2]) < 500, one["size"])

    def test_a_figure_never_touches_its_small_chart_nor_pushes_it_out(self):
        for one in self.got["pages"]:
            for gap, inside, width in one["gaps"]:
                self.assertGreaterEqual(gap, 8, one["size"])
                self.assertGreaterEqual(inside, 0, one["size"])
                self.assertGreaterEqual(width, 80, one["size"])

    def test_an_open_session_holds_a_phones_screen_and_its_way_back_shuts_it(self):
        for one in self.got["pages"]:
            if one["held"]:
                self.assertEqual(one["held"], [True, [True, False]] if one["layout"] else [False, [False, False]], one["size"])

    def test_the_rings_never_fill_the_whole_screen(self):
        for one in self.got["pages"]:
            self.assertLess(one["rings"], 0.9, one["size"])

    def test_a_comma_between_two_tasks_never_starts_a_line(self):
        for one in self.got["pages"]:
            for moved in one["commas"]:
                self.assertLess(moved, 10, one["size"])

    def test_no_error_was_raised(self):
        self.assertEqual(self.got["errors"], [])


if __name__ == "__main__":
    unittest.main()
