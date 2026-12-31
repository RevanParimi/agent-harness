/* How soon a slow phone shows something of use: `node ui/phone_speed.js` with a question on its standard input:
     { "base": "http://127.0.0.1:8771/", "pages": ["", "cost", ">cost", "cost>decisions"], "runs": 3, "second": false }
   The phone is Chrome's own "Slow 4G" (the DevTools preset's figures) on a processor 4 times slower than this machine's, 390 x 844,
   nothing kept from an earlier visit. Per page, in milliseconds from the tap: `paint` the first thing drawn, `useful` when the page has read what
   it shows and that is on the screen (its headline says it, and the first of the page is drawn), `done` when its first answer is drawn, `moved` how far the page moved while it came (layout shift; under 0.1 is still), `kb` what came over the
   line until then, `total` what came in all (the longer answer, the other scripts, the menu's reading).
   ">cost" is a tap on Cost the moment Tonight stands: `useful` counts from that tap. `second`: also the visit after it. tests/test_ui_speed.py runs the same file; ui/PHONE-CHECK.md says how by hand. */
'use strict';
const { chromium } = require('playwright');
const { base, pages, runs = 3, second = false, total = false, slow = 4 } = JSON.parse(require('fs').readFileSync(0, 'utf8'));
const LINE = { offline: false, latency: 562.5, downloadThroughput: 180000, uploadThroughput: 84375 };      // Slow 4G
const watch = () => {
  const seen = window.speed = { moved: 0, shifts: [] };
  new PerformanceObserver(list => {
    for (const e of list.getEntries()) if (!e.hadRecentInput) {
      seen.moved += e.value;
      seen.shifts.push([Math.round(e.startTime), +e.value.toFixed(3), e.sources.map(s => `${s.node && (s.node.id || s.node.className || s.node.parentNode && s.node.nodeName + ' in ' + s.node.parentNode.nodeName)} ${[s.previousRect, s.currentRect].map(r => [r.y, r.height].map(Math.round).join('+')).join(' to ')}`).join('; ')]);
    }
  }).observe({ type: 'layout-shift', buffered: true });
  let asked = false;
  const look = () => {
    const page = document.querySelector('#page');
    const head = document.querySelector('h1'), done = !!page && page.getAttribute('aria-busy') === 'false';
    const useful = done || !!document.querySelector('#detail .snow') || (page && page.innerText.length > 40 && head && !/…$/.test(head.textContent) && !document.querySelector('.was'));
    if (useful && !asked) { asked = true; requestAnimationFrame(() => setTimeout(() => { seen.useful = performance.now(); }, 0)); }       // drawn, not only written
    if (done) requestAnimationFrame(() => setTimeout(() => { seen.done = performance.now(); }, 0)); else requestAnimationFrame(look);
  };
  requestAnimationFrame(look);
};
const middle = list => list.sort((a, b) => a - b)[list.length >> 1];
(async () => {
  const browser = await chromium.launch({ args: ['--disable-3d-apis'] });
  const out = {};
  const visit = async (context, way) => {
    const [at, to] = way.split('>');
    const page = await context.newPage(), line = await context.newCDPSession(page);
    let bytes = 0;
    await line.send('Network.enable');
    await line.send('Network.emulateNetworkConditions', LINE);
    await line.send('Emulation.setCPUThrottlingRate', { rate: slow });
    line.on('Network.loadingFinished', e => { bytes += e.encodedDataLength; });
    await page.addInitScript(watch);
    await page.goto(base + at, { waitUntil: 'commit' });
    await page.waitForFunction(() => window.speed && window.speed.done, null, { timeout: 60000 });
    let kb = Math.round(bytes / 1024), tap = null;
    if (to) {
      const before = bytes;
      tap = await page.evaluate(to => new Promise(stood => {
        const from = performance.now(), h = document.querySelector('h1'), sheet = document.querySelector('#page');
        document.querySelector(`a.pl[data-page=${to}]`).click();
        const look = () => sheet.getAttribute('aria-busy') === 'false' && !/…$/.test(h.textContent) ? requestAnimationFrame(() => setTimeout(() => stood(performance.now() - from), 0)) : requestAnimationFrame(look);
        look();
      }), to);
      kb = Math.round((bytes - before) / 1024);
    }
    await page.waitForTimeout(600);                          // what moves the page just after
    const got = await page.evaluate(() => ({ ...window.speed, head: document.querySelector('h1').textContent,
      fault: (e => e && !e.hidden ? e.innerText : '')(document.querySelector('#stale')),
      paint: (performance.getEntriesByName('first-contentful-paint')[0] || {}).startTime,
      reads: performance.getEntriesByType('resource').filter(r => /json/.test(r.name)).map(r => [r.name.split('/').pop(), Math.round(r.startTime), Math.round(r.responseEnd)]) }));
    if (total) await page.waitForLoadState('networkidle');
    await page.close();
    return { ...got, ...(tap && { useful: tap }), kb, total: Math.round(bytes / 1024) };
  };
  for (const at of pages) {
    const all = { first: [], second: [] };
    for (let i = 0; i < runs; i++) {
      const context = await browser.newContext({ serviceWorkers: 'block', viewport: { width: 390, height: 844 }, deviceScaleFactor: 2, isMobile: true, hasTouch: true });
      all.first.push(await visit(context, at));
      if (second) all.second.push(await visit(context, at));
      await context.close();
    }
    const sum = list => ({ paint: Math.round(middle(list.map(x => x.paint))), useful: Math.round(middle(list.map(x => x.useful))), done: Math.round(middle(list.map(x => x.done))), all: list.map(x => Math.round(x.useful)), fault: list.map(x => x.fault).find(Boolean) || '',
      moved: +middle(list.map(x => x.moved)).toFixed(3), kb: list[0].kb, ...(total && { total: list[0].total }), shifts: list[0].shifts, reads: list[0].reads, head: list[0].head });
    out[at] = { ...sum(all.first), ...(second && { second: sum(all.second) }) };
    if (process.env.SAY) console.error(at || 'tonight', JSON.stringify(out[at]));
  }
  await browser.close();
  console.log(JSON.stringify(out));
})().catch(error => { console.error(error); process.exit(1); });
