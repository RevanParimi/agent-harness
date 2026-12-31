/* The phone check (PHONE-CHECK.md): does this page work under a thumb, at the size the screen has now?

   One function and nothing else in the file, so the same text runs in the Chrome DevTools tool
   (evaluate_script, sourcePath) and in the tests (tests/test_ui_phone.py). It opens what a thumb would open,
   one thing after another, looks at each, and shuts it again. It returns
     { page, screen, full, states, skipped, faults: [{ rule, where, what, state }], more }
   `where` is a tag, an id or a class, never a word from the log. An empty `faults` is a pass. `full` says
   whether the page had something to show. */
async () => {
  const TARGET = 40, TEXT = 13, FIELD = 16, MOST = 40;
  const W = document.documentElement.clientWidth, H = innerHeight, upright = H > W;
  // what the keyboard and the browser's own bars leave to see while typing (an allowance, not a measurement)
  const TYPING = H - (upright ? 380 : H < 320 ? 150 : H < 500 ? 210 : 430);
  const CONTROLS = 'a[href],button,input:not([type=hidden]),select,textarea,summary,[role=button],[role=tab],[role=link],[onclick],[tabindex="0"]';
  // the pages, the night, the filter, and the way out of whatever lies over the page
  const THUMB = '#tabs a,#tabs button,#night button,.pf,.fshow,.ffoot .clear,.dx,.dn,[data-thumb]';
  const FIELDS = 'textarea,select,[contenteditable=true],input:not([type=hidden]):not([type=range]):not([type=checkbox]):not([type=radio]):not([type=button]):not([type=submit])';

  const $ = s => document.querySelector(s);
  const shown = e => !!e && e.checkVisibility({ visibilityProperty: true }) && e.getClientRects().length > 0;
  const wait = ms => new Promise(done => setTimeout(done, ms));
  // the browser has drawn: a timer alone can come before it on a busy box, and what follows a size (the room for the foot) is then still the old one
  const settled = () => Promise.race([new Promise(done => requestAnimationFrame(() => requestAnimationFrame(done))), wait(1000)]);
  const cuts = (e, axis) => /hidden|clip/.test(style(e)['overflow' + axis]);
  const px = n => Math.round(n * 10) / 10;
  const styles = new WeakMap();            // each one is live: asked for once, always true
  const style = e => { let s = styles.get(e); if (!s) styles.set(e, s = getComputedStyle(e)); return s; };
  const up = function* (e) { for (let p = e; p; p = p.parentElement) yield p; };
  const rolls = (e, axis) => /auto|scroll/.test(style(e)['overflow' + axis]);
  /* the boxes that can cut `e`: a part that is fixed is in none, one placed freely only in a placed one */
  const around = e => {
    const out = [];
    let free = false;
    for (const p of up(e)) {
      const at = style(p).position;
      if (p !== e && !(free && at === 'static')) { out.push(p); free = false; }
      if (at === 'fixed') break;
      if (at === 'absolute') free = true;
    }
    return out.filter(p => p !== document.body && p !== document.documentElement);
  };
  // there for a screen reader only: a box of a pixel or two
  const unseenByEye = e => [...up(e)].some(p => cuts(p, 'X') && (p.offsetWidth <= 2 || p.offsetHeight <= 2) && p instanceof HTMLElement);
  const name = e => {
    const own = x => x.tagName.toLowerCase() + (x.id ? '#' + x.id : [...x.classList].map(c => '.' + c).join(''));
    const root = e.id ? null : e.parentElement && e.parentElement.closest('[id]');
    return (root ? '#' + root.id + ' ' : '') + own(e);
  };

  const faults = new Map(), states = [], skipped = [];
  let state = '';
  const fault = (rule, e, what) => {
    const where = typeof e === 'string' ? e : name(e), key = rule + where;
    if (faults.has(key)) faults.get(key).times++;
    else faults.set(key, { rule, where, what, state, times: 1 });
  };

  /* ---------- the rules ---------- */

  function sideways(root) {
    const over = document.documentElement.scrollWidth - W;
    let named = false;
    for (const e of root.querySelectorAll('*')) {
      if (!shown(e) || e.closest('svg') && e.tagName !== 'svg') continue;
      const r = e.getBoundingClientRect();
      if (r.width < 1 || r.right <= W + 1 && r.left >= -1) continue;
      // inside something that scrolls or cuts by itself, it moves nothing
      if ([...up(e.parentElement)].some(p => p !== document.body && p !== document.documentElement && style(p).overflowX !== 'visible')) continue;
      fault('sideways', e, `from ${px(r.left)} to ${px(r.right)} on a screen ${W} wide`);
      named = true;
    }
    if (over > 1 && !named) fault('sideways', 'the page', `${over} px wider than the screen`);
  }

  /* what takes a tap: the controls, and a part with the hand's pointer that is inside none */
  function controls(root) {
    const all = new Set(root.querySelectorAll(CONTROLS));
    for (const e of root.querySelectorAll('*')) {
      if (!all.has(e) && style(e).cursor === 'pointer' && style(e.parentElement).cursor !== 'pointer' && !e.parentElement.closest(CONTROLS)) all.add(e);
    }
    return [...all].filter(e => shown(e) && !e.closest('[inert]') && (style(e).pointerEvents !== 'none' || e.type === 'range') && !unseenByEye(e));
  }

  /* pictures and controls past the edge of a box that cuts: a thumb cannot scroll there (a script could) */
  function cut(root) {
    for (const e of [...root.querySelectorAll('svg,canvas,img'), ...controls(root)]) {
      if (!shown(e)) continue;
      const r = e.getBoundingClientRect();
      for (const p of around(e)) {
        if (rolls(p, 'X') || rolls(p, 'Y')) break;
        const c = p.getBoundingClientRect();
        const over = Math.max(cuts(p, 'X') ? Math.max(r.right - c.right, c.left - r.left) : 0, cuts(p, 'Y') ? Math.max(r.bottom - c.bottom, c.top - r.top) : 0);
        if (over > 1.5) { fault('cut', e, `${px(over)} px of it lie outside ${name(p)}`); break; }
      }
    }
  }

  function targets(root) {
    for (const e of controls(root)) {
      // the target is the whole of a card that opens (.tap), not the name inside it, and the label of a box to tick
      const whole = e.classList.contains('open') && e.closest('.tap') || /checkbox|radio/.test(e.type) && e.closest('label') || e;
      let r = whole.getBoundingClientRect();
      if (r.width < TARGET - .5 || r.height < TARGET - .5) fault('target', e, `${px(r.width)} by ${px(r.height)}`);
      if (e.disabled || style(e).pointerEvents === 'none') continue;
      e.scrollIntoView({ block: 'center', inline: 'center' });
      // a link over two lines is its longest line, not the box around both
      r = [...e.getClientRects()].reduce((a, b) => b.width > a.width ? b : a);
      // its middle, and a point towards each side; of a part as tall as the screen only the middle can be there
      for (const [across, down] of r.height > H / 2 ? [[.5, .5]] : [[.5, .5], [.2, .5], [.8, .5], [.5, .2], [.5, .8]]) {
        const hit = document.elementFromPoint(r.left + r.width * across, r.top + r.height * down);
        if (hit && whole.contains(hit)) continue;
        fault('covered', e, hit ? 'under ' + name(hit) : 'part of it cannot be brought onto the screen');
        break;
      }
    }
  }

  /* every piece of text: the element that holds it, and the boxes of its lines as far as they are seen */
  function pieces(root) {
    const all = document.createTreeWalker(root, NodeFilter.SHOW_TEXT), out = [];
    for (let n; (n = all.nextNode());) {
      const e = n.parentElement;
      if (!n.data.trim() || !e || /^(SCRIPT|STYLE)$/.test(e.tagName) || !shown(e) || e.closest('[inert]') || unseenByEye(e)) continue;
      const range = document.createRange();
      range.selectNodeContents(n);
      const holders = [e, ...around(e)].filter(p => style(p).overflow !== 'visible');
      const boxes = [];
      for (const q of range.getClientRects()) {
        let [l, t, r, b] = [q.left, q.top, q.right, q.bottom];
        for (const p of holders) {
          const c = p.getBoundingClientRect();
          // lines left out on purpose (a clamp) and a list that scrolls are no fault; a line cut in its width is
          if (cuts(p, 'X') && style(p).textOverflow !== 'ellipsis' && (r > c.right + 1 || l < c.left - 1)) fault('cut', e, `its words need ${px(Math.max(r - c.right, c.left - l))} px more`);
          const seen = (Math.min(b, c.bottom) - Math.max(t, c.top)) / (b - t);
          if (cuts(p, 'Y') && seen > .1 && seen < .8) fault('cut', e, `a line shows ${Math.round(seen * 100)}% of its height`);
          l = Math.max(l, c.left); t = Math.max(t, c.top); r = Math.min(r, c.right); b = Math.min(b, c.bottom);
        }
        if (r - l > 1 && b - t > 1) boxes.push([l, t, r, b]);
      }
      // what floats over the page is a layer of its own
      const layer = [...up(e)].find(p => /fixed|sticky/.test(style(p).position) || style(p).position === 'absolute' && style(p).zIndex !== 'auto') || null;
      out.push({ e, boxes, layer });
    }
    return out;
  }

  function text(root) {
    const all = pieces(root);
    for (const { e } of all) {
      let size = parseFloat(style(e).fontSize);
      if (e.ownerSVGElement) { const m = e.getScreenCTM(); size *= Math.min(Math.hypot(m.a, m.b), Math.hypot(m.c, m.d)); }
      if (size < TEXT - .05) fault('text', e, px(size) + ' px');
    }
    for (const e of [root, ...root.querySelectorAll('*')]) for (const part of ['::before', '::after']) {
      const s = getComputedStyle(e, part);
      if (/^"[^"]*[^\s"]/.test(s.content) && parseFloat(s.fontSize) < TEXT - .05 && shown(e)) fault('text', name(e) + part, px(parseFloat(s.fontSize)) + ' px');
    }
    for (let i = 0; i < all.length; i++) for (let j = i + 1; j < all.length; j++) {
      const a = all[i], b = all[j];
      if (a.e === b.e || a.layer !== b.layer) continue;
      // the boxes of two lines may meet by the space above and below the letters: that is no collision
      const hit = a.boxes.some(p => b.boxes.some(q => Math.min(p[2], q[2]) - Math.max(p[0], q[0]) > 2
        && Math.min(p[3], q[3]) - Math.max(p[1], q[1]) > .35 * Math.min(p[3] - p[1], q[3] - q[1])));
      if (hit) fault('collision', b.e, 'its words run into ' + name(a.e));
    }
  }

  /* text drawn on a canvas has no element: watch the canvases being drawn again */
  async function drawn() {
    const kind = CanvasRenderingContext2D.prototype, was = {};
    for (const f of ['fillText', 'strokeText']) {
      was[f] = kind[f];
      kind[f] = function (...given) {
        const c = this.canvas;
        if (shown(c)) {
          const size = parseFloat(this.font.match(/([\d.]+)px/)[1]) * this.getTransform().a * c.clientWidth / c.width;
          if (size < TEXT - .05) fault('drawn text', c, px(size) + ' px');
        }
        return was[f].apply(this, given);
      };
    }
    dispatchEvent(new Event('resize'));
    await wait(16);
    Object.assign(kind, was);
  }

  /* the browser scrolls the page to the field; what it cannot scroll must already be above the keyboard */
  function fields(root) {
    for (const e of root.querySelectorAll(FIELDS)) {
      if (!shown(e) || e.disabled || e.closest('[inert]')) continue;
      const size = parseFloat(style(e).fontSize);
      if (size < FIELD) fault('field', e, `${px(size)} px`);
      e.scrollIntoView({ block: 'center' });
      let r = e.getBoundingClientRect();
      scrollBy(0, r.top + r.height / 2 - TYPING / 2);
      r = e.getBoundingClientRect();
      const hit = document.elementFromPoint(r.left + r.width / 2, r.top + r.height / 2);
      if (r.top < 0 || r.bottom > TYPING) fault('keyboard', e, `from ${px(r.top)} to ${px(r.bottom)}, but typing leaves ${TYPING} px to see`);
      else if (hit && !e.contains(hit) && !hit.contains(e)) fault('keyboard', e, 'under ' + name(hit) + ' while typing');
    }
  }

  /* the last words of the page come clear of a bar that stays below */
  function end(root) {
    scrollTo(0, 1e6);
    let top = H, bar = null;
    for (const e of root.querySelectorAll('*')) {
      if (style(e).position !== 'fixed' || !shown(e) || e.getAttribute('aria-hidden') === 'true' || style(e).pointerEvents === 'none') continue;
      const r = e.getBoundingClientRect();
      if (r.width >= W * .6 && r.bottom >= H - 1 && r.top > H / 2 && r.top < top) { top = r.top; bar = e; }
    }
    if (bar) for (const { e, boxes, layer } of pieces(root)) if (!layer && boxes.some(b => b[3] > top + 1)) fault('end', e, 'under ' + name(bar) + ' at the end of the page');
    scrollTo(0, 0);
  }

  /* behind a sheet the page waits: nothing in it takes a tap */
  function behind(sheet) {
    const main = $('#main');
    if (!main || !shown($('#tabs'))) return;          // on a computer a session opens beside the night, which stays live
    for (const e of main.querySelectorAll(CONTROLS)) {
      if (!shown(e) || sheet.contains(e)) continue;
      const r = e.getBoundingClientRect(), hit = document.elementFromPoint(r.left + r.width / 2, r.top + Math.min(8, r.height / 2));
      if (hit && e.contains(hit)) fault('behind', e, 'still takes a tap while ' + name(sheet) + ' is open');
    }
  }

  function floating(root, bars) {
    let top = 0, bottom = 0;
    for (const e of root.querySelectorAll('*')) {
      const s = style(e);
      if (!/fixed|sticky/.test(s.position) || !shown(e) || s.pointerEvents === 'none' || e.getAttribute('aria-hidden') === 'true') continue;
      const r = e.getBoundingClientRect();
      if (r.height > H + 1 && !rolls(e, 'Y')) fault('too tall', e, `${px(r.height)} px on a screen ${H} high`);
      else if (r.width < W * .6) continue;          // beside the page, not over it
      else if (s.bottom !== 'auto' && (s.top === 'auto' || s.position === 'fixed' && r.top > H / 2)) bottom = Math.max(bottom, r.height);
      else top = Math.max(top, r.height);
    }
    if (bars && top + bottom > H / 2) fault('room', 'the page', `bars that stay take ${px(top + bottom)} of ${H} px`);
  }

  /* what is used most lies where the thumb of the hand that holds the phone comes: the lower half, held upright */
  function reach(root) {
    if (!upright || !shown($('#tabs'))) return;
    for (const e of root.querySelectorAll(THUMB)) {
      const r = e.getBoundingClientRect();
      if (shown(e) && !e.closest('[inert]') && r.top < H / 2) fault('reach', e, `at ${px(r.top)} on a screen ${H} high`);
    }
  }

  /* what a tap opens must show itself without a search: its beginning, on the screen and on top */
  function unseen(e) {
    const r = e.getBoundingClientRect(), hit = document.elementFromPoint(r.left + r.width / 2, r.top + Math.min(TARGET, r.height / 2));
    if (!hit || !e.contains(hit)) fault('unseen', e, hit ? 'opened under ' + name(hit) : `opened at ${px(r.top)} on a screen ${H} high`);
  }

  async function look(at, within, sheet) {
    const root = (within && $(within)) || document.body;
    state = at;
    states.push(at);
    await settled();
    if (within) unseen(root);
    if (sheet) behind(root);
    reach(root);
    cut(root);
    sideways(root);
    text(root);
    floating(root, !within);
    if (!within) end(root);
    await drawn();
    const parts = [root, ...root.querySelectorAll('*')], was = parts.map(e => [e.scrollLeft, e.scrollTop]);
    targets(root);
    fields(root);
    parts.forEach((e, i) => { if (e.scrollLeft !== was[i][0] || e.scrollTop !== was[i][1]) [e.scrollLeft, e.scrollTop] = was[i]; });
    if (document.activeElement && document.activeElement !== document.body) document.activeElement.blur();
    scrollTo(0, 0);
  }

  /* ---------- what a thumb would open ----------
     Each one: its name, how it opens (false: it is not here), how it shuts, and, when it lies over the page,
     the part to look at. A page with something of its own to open adds it under its id. */

  const press = s => { const e = $(s); if (!shown(e) || e.disabled) return false; e.click(); return true; };
  const phone = () => shown($('.pf'));      // there the filter is a sheet; elsewhere a bar with menus
  const filter = open => { const b = $('.pf'); if (phone() && (b.getAttribute('aria-expanded') === 'true') !== open) $(open ? '.pf' : '.fshow').click(); };
  const MENUS = [...document.querySelectorAll('.facet')].map(f => ({          // each by its own name, whatever its place
    name: f.querySelector('.fname').textContent + ' menu', within: '#bar .pop:not([hidden])', here: () => shown($('#bar')) && !phone() && shown(f.querySelector('.fbtn')),
    open: () => { f.querySelector('.fbtn').click(); }, shut: () => { f.querySelector('.fbtn').click(); },
  }));
  const SHELL = [
    ...MENUS,
    { name: 'the filter', within: '.fsheet', sheet: true, here: phone, open: () => filter(true), shut: () => filter(false) },
    { name: 'a filter on', here: () => shown($('#bar')),
      open: () => { const b = $('.pop .opt:not([hidden]):not(:disabled)'); if (!b) return false; b.click(); return true; },
      shut: () => $('.clear').click() },
    { name: 'the filter with a choice', within: '.fsheet', sheet: true, here: phone,
      open: () => { const b = $('.pop .opt:not([hidden]):not(:disabled)'); if (!b) return false; filter(true); b.click(); return true; },
      shut: () => { $('.clear').click(); filter(false); } },
    { name: 'what is chosen', here: () => shown($('.pf')),
      open: () => { const all = document.querySelectorAll('.pop .opt:not([hidden]):not(:disabled)'); if (!all.length) return false; all[0].click(); all[all.length - 1].click(); return true; },
      shut: () => $('.chips .chip').click() },
    { name: 'all pages', within: '#side', sheet: true, here: () => shown($('#more')), open: () => press('#more'), shut: () => press('#more') },
  ];
  const read = async () => { for (let left = 100; left > 0 && (left > 98 || $('#page[aria-busy=true]')); left--) await wait(50); };
  // one session on its own screen, one part of it open, and in that part what else opens; the one the tests know by its name goes first
  const lastBar = () => { const e = $('#grow .bars'); if (!shown(e)) return false; const r = e.getBoundingClientRect(); e.dispatchEvent(new MouseEvent('click', { bubbles: true, clientX: r.right - 4 })); return true; };
  const session = (name, part, then) => ({ name, within: '#detail', sheet: true, open: async () => {
    const b = $('[data-k="open:big"]') || $('#list a.ses');
    if (!b) return false;
    b.click();
    await wait(700);
    if ((!part || press(`[data-k="part:${part}"]`)) && (!then || then())) return true;
    press('#detail .dx');
    await wait(400);
    return false;
  }, shut: async () => { press('#detail .dx'); await wait(400); await read(); } });
  const ONE = [session('one session'), session('every point', 'did', () => press('#did [data-k^=fold]')), session('a bar of the chart', 'size', lastBar), session('its figures', 'figures'),
    session('the calls of one tool', 'tools', () => press('#tools .tool')), session('the calls that failed', 'tools', () => press('#steps [data-k="Calls:failed calls"]')),
    session('the notes of the system', 'asked', () => press('[data-k=noted]')), session('an answer', 'asked', () => press('#asked summary')), session('its helpers', 'help')];
  const tapBar = sel => { const e = $(sel); if (!shown(e)) return false; const r = [...e.children].find(b => b.firstElementChild && b.querySelector('i').offsetHeight).getBoundingClientRect(); e.dispatchEvent(new MouseEvent('click', { bubbles: true, clientX: (r.left + r.right) / 2 })); return true; };
  // the page first: until it has read, a phone's filter button is not there, and the check would take it for a computer
  const here = typeof Pages === 'object' ? Pages.at(location.pathname) : null;
  const reading = () => !!$('#page[aria-busy=true]');
  for (let left = typeof phoneCheckWait === 'number' ? phoneCheckWait : 10000; here && reading() && left > 0; left -= 100) await wait(100);
  // `full`: the page has something to show. Then every state in `must` has to open, or the check saw too little
  // a part of an open record; one with nothing in it does not open, and the record is shut again
  const part = async id => { for (let i = 0; i < 100 && !shown($('#detail .srow')); i++) await wait(50); if (press(`[data-k="part:${id}"]`)) return true; press('#detail .dx'); await wait(400); return false; };
  const OWN = {
    tonight: { full: () => shown($('#late')), must: [...(phone() ? ['the filter', 'the filter with a choice'] : ['Work menu', 'Result menu', 'Model menu']), 'a filter on', 'one session'], open: [
      { name: 'the questions', ...(phone() ? { within: '#detail', sheet: true } : {}), open: () => press('[data-k=questions]'), shut: () => press(phone() ? '#detail .dx' : '[data-k=questions]') },
      { name: 'every session', open: () => press('[data-k=sessions]'), shut: () => press('[data-k=sessions]') },
      { name: 'one session', within: '#detail', sheet: true, open: () => press('#late .open'), shut: () => press('#detail .dx') },
    ] },
    // a list, and one session at an address of its own: opened from the list here, or asked for directly
    cost: { full: () => shown($('#days')), must: [...(phone() ? ['the filter'] : ['Work menu', 'Account menu']), 'a filter on', 'a bar of the chart', 'the bars by model', 'the sessions that took the most'], open: [
      { name: 'a bar of the chart', open: () => { const e = $('#days .bars'), all = [...e.children], i = all.findIndex(b => b.children.length), r = all[i].getBoundingClientRect(); e.dispatchEvent(new MouseEvent('click', { bubbles: true, clientX: (r.left + r.right) / 2 })); return true; }, shut: () => {} },
      { name: 'the bars by model', open: () => press('[data-k="Split by:model"]'), shut: () => press('[data-k="Split by:work"]') },
      { name: 'the smaller parts', open: () => press('[data-k=parts]'), shut: () => press('[data-k=parts]') },
      { name: 'the sessions that took the most', open: () => press('[data-k="List:sessions"]'), shut: () => press('[data-k="List:tasks"]') },
      { name: 'one task', open: () => press('#most .part'), shut: () => $('.clear').click() },
    ] },
    // the bars and the tasks are rows on a phone, unfolded first
    decisions: { full: () => shown($('#took .one')), get must() { return [...(phone() ? ['the filter'] : ['Work menu', 'Lane menu', 'Started by menu']), 'a filter on', 'the open questions', ...($('#took .one') ? ['one decision', 'one decision: summary'] : []), ...($('#took .srow[aria-expanded=false]') ? ['an earlier night'] : []), 'the list of questions', 'a bar of the chart', 'one task']; }, open: [
      { name: 'the open questions', within: '#detail', sheet: true, open: () => press('[data-k=waits]'), shut: () => press('#detail .dx') },
      ...['', 'beside', 'summary'].map(id => ({ name: 'one decision' + (id && ': ' + id), within: '#detail', sheet: true, open: async () => { const b = $('#took .one'); if (!b) return false; b.click(); await wait(400); return !id || part(id); }, shut: async () => { press('#detail .dx'); await wait(400); } })),
      { name: 'an earlier night', open: () => press('#took .srow[aria-expanded=false]'), shut: () => {} },
      { name: 'the list of questions', open: () => press('[data-k="List:asks"]'), shut: () => press('[data-k="List:took"]') },
      { name: 'a bar of the chart', open: async () => { if (!$('#when1 .bars') && !press('[data-k=chart]')) return false; await wait(200); const e = $('#when1 .bars'), all = [...e.children], i = all.findIndex(b => b.offsetHeight), r = all[i].getBoundingClientRect(); e.dispatchEvent(new MouseEvent('click', { bubbles: true, clientX: (r.left + r.right) / 2 })); return true; }, shut: () => {} },
      { name: 'one task', open: async () => { if (!$('#by .part') && !press('[data-k=most]')) return false; await wait(200); return press('#by .part'); }, shut: () => $('.clear').click() },
    ] },
    proof: { full: () => shown($('#receipts .tk')), must: [...(phone() ? ['the filter'] : ['Proof menu', 'Priority menu', 'Lane menu', 'Time menu']), 'a filter on', 'a week', 'every answer of the checks', 'one receipt', 'one receipt: live'], open: [
      { name: 'one receipt', within: '#detail', sheet: true, open: async () => { const b = $('#receipts .tk'); if (!b) return false; b.click(); await wait(600); return true; }, shut: async () => { press('#detail .dx'); await wait(400); } },
      { name: 'every gap', open: () => press('[data-k=gaps]'), shut: () => press('[data-k=gaps]') },
      ...['live', 'tests', 'made', 'asked', 'runs'].map(id => ({ name: `one receipt: ${id}`, within: '#detail', sheet: true, open: async () => { const b = $('#gaps .tk, #receipts .tk'); if (!b) return false; b.click(); await wait(700); return part(id); }, shut: async () => { press('#detail .dx'); await wait(400); } })),
      { name: 'every answer of the checks', open: () => press('[data-k=sums]'), shut: () => press('[data-k=sums]') },
      { name: 'a week', open: () => press('[data-k^="week:"][aria-expanded=false]'), shut: () => {} },
      { name: 'more receipts', open: () => press('[data-k^="more:"]'), shut: () => {} },
      { name: 'the older weeks', open: () => press('[data-k=older]'), shut: () => {} },
    ] },
    tasks: { full: () => shown($('#now .tk')), must: [...(phone() ? ['the filter'] : ['Priority menu', 'Lane menu']), 'a filter on', 'one task', 'the live checks of a time', 'what waits for one thing', 'what was set aside', 'what is done'], open: [
      { name: 'one task', within: '#detail', sheet: true, open: async () => { const b = $('#now .tk'); if (!b) return false; b.click(); await wait(700); return true; }, shut: async () => { press('#detail .dx'); await wait(400); } },
      ...['story', 'proof', 'runs', 'history'].map(id => ({ name: `one task: ${id}`, within: '#detail', sheet: true, open: async () => { const b = $('#now .tk'); if (!b) return false; b.click(); await wait(700); return press(`[data-k="part:${id}"]`); }, shut: async () => { press('#detail .dx'); await wait(400); } })),
      { name: 'the whole note', within: '#detail', sheet: true, open: async () => { if (!press('[data-k=note]')) return false; await wait(400); return true; }, shut: () => press('#detail .dx') },
      { name: 'the live checks of a time', within: '#detail', sheet: true, open: async () => { if (!press('[data-k^="day:"]')) return false; await wait(400); return true; }, shut: () => press('#detail .dx') },
      { name: 'what waits for one thing', within: '#detail', sheet: true, open: async () => { if (!press('[data-k^="hold:"]')) return false; await wait(400); return true; }, shut: () => press('#detail .dx') },
      { name: 'what was set aside', open: () => press('[data-k="List:aside"]'), shut: () => press('[data-k="List:plan"]') },
      { name: 'what is done', open: () => press('[data-k="List:done"]'), shut: () => press('[data-k="List:plan"]') },
    ] },
    alerts: { full: () => shown($('#problems .tk')), must: [...(phone() ? ['the filter'] : ['Fixed? menu', 'Seen lately? menu']), 'a filter on', 'one problem', 'one problem: raised', ...(/[?&]day=/.test(location.search) ? [] : ['what is no fault', 'a bar of the chart'])], open: [
      { name: 'a bar of the chart', open: async () => { if (!$('#found .bars') && !press('[data-k=found]')) return false; await wait(300); return tapBar('#found .bars'); }, shut: () => tapBar('#found .bars') },
      { name: 'one problem', within: '#detail', sheet: true, open: async () => { const b = $('#problems .tk'); if (!b) return false; b.click(); await wait(400); return true; }, shut: async () => { press('#detail .dx'); await wait(400); } },
      ...['fix', 'found', 'raised'].map(id => ({ name: `one problem: ${id}`, within: '#detail', sheet: true, open: async () => { const b = $('#problems .tk'); if (!b) return false; b.click(); await wait(400); return part(id); }, shut: async () => { press('#detail .dx'); await wait(400); } })),
      { name: 'a folded group', open: () => press('#problems .fold button[aria-expanded=false]'), shut: () => {} },
      { name: 'what is no fault', open: () => press('[data-k=noise]'), shut: () => press('[data-k=noise]') },
    ] },
    points: { full: () => shown($('#pt-broke .tk')), must: [...(phone() ? ['the filter'] : ['Points menu', 'Model menu']), 'a filter on', 'the working time', 'a dot of the chart', 'one story'], open: [
      { name: 'the working time', open: () => press('[data-k="Measure:hours"]'), shut: () => press('[data-k="Measure:tokens"]') },
      { name: 'a dot of the chart', open: () => { const e = $('.pt-track'); if (!shown(e)) return false; const r = e.getBoundingClientRect(); e.dispatchEvent(new MouseEvent('click', { bubbles: true, clientX: r.left + r.width / 4, clientY: r.top + 20 })); return shown($('[data-k="open:dot"]')); }, shut: () => {} },
      { name: 'one story', within: '#detail', sheet: true, open: async () => { const b = $('#pt-broke .tk'); if (!b) return false; b.click(); await wait(400); return true; }, shut: () => press('#detail .dx') },
      { name: 'those that took far less', open: () => press('[data-k="List:under"]'), shut: () => press('[data-k="List:over"]') },
      { name: 'more stories', open: () => press('[data-k="more:broke"]'), shut: () => {} },
    ] },
    estimate: { full: () => shown($('#es-answer .big')), must: ['a list to pick from', 'a story taken off', 'a model that was never compared', 'how far to trust it', 'a requirement to type'], open: [
      { name: 'a list to pick from', open: () => press('#es-pick .fold button[aria-expanded=false]'), shut: () => {} },
      { name: 'how far to trust it', open: () => press('[data-k=trust]') && press('[data-k=how]') && press('[data-k=money]'), shut: () => press('[data-k=trust]') },
      { name: 'a story taken off', open: async () => { if (!press('.es-row')) return false; await wait(700); return true; }, shut: async () => { press('.es-row'); await wait(700); } },
      { name: 'every story of a list', open: () => press('[data-k^="more:"]'), shut: () => {} },
      { name: 'a model that was never compared', open: async () => { if (!$('[data-k="model:build"]')) press('[data-k=jobs]'); const b = $('[data-k="model:build"]'); if (!shown(b)) return false; b.value = b.options[b.options.length - 1].value; b.onchange(); await wait(700); return true; },
        shut: async () => { const b = $('[data-k="model:build"]'); b.value = ''; b.onchange(); await wait(700); } },
      { name: 'a requirement to type', open: async () => { if (!press('[data-k="Of:typed"]')) return false; await wait(400); return true; }, shut: async () => { press('[data-k="Of:waits"]'); await wait(700); } },
    ] },
    models: { full: () => shown($('#md-jobs .band')), must: ['the working time', 'a job unfolded', 'the rows beside it', 'one task', 'one task: a model'], open: [
      { name: 'the working time', open: () => press('[data-k="Measure:hours"]'), shut: () => press('[data-k="Measure:units"]') },
      { name: 'a job unfolded', open: () => press('[data-k="job:build"]'), shut: () => {} },
      { name: 'the rows beside it', open: () => ['sure', 'grades', 'counted', 'money'].filter(k => press(`[data-k=${k}]`)).length > 1, shut: () => press('[data-k=sure]') },
      { name: 'one task: a model', within: '#detail', sheet: true, open: async () => { const b = $('.md-task'); if (!b) return false; b.click(); await wait(400); return part('haiku'); }, shut: async () => { press('#detail .dx'); await wait(400); } },
      { name: 'one task', within: '#detail', sheet: true, open: async () => { const b = $('.md-task'); if (!b) return false; b.click(); await wait(400); return true; }, shut: () => press('#detail .dx') },
    ] },
    record: { full: () => shown($('#tr-list .tr-cloud, #tr-past')), must: [...(phone() ? ['the filter'] : ['Points menu', 'Lane menu']), 'a filter on', 'the working time', 'those above their range', 'those that wait', 'the line and the past', 'one story', 'one story: jobs'], open: [
      { name: 'the working time', open: () => press('[data-k="Measure:hours"]'), shut: () => press('[data-k="Measure:units"]') },
      { name: 'those above their range', open: () => press('[data-k="land:over"]'), shut: () => {} },
      { name: 'those that wait', open: () => press('[data-k="open:waits"]'), shut: () => {} },
      { name: 'the line and the past', open: () => press('[data-k=test]') && press('[data-k=how]') && (press('[data-k=past]') || !!$('#tr-past')), shut: () => press('[data-k=test]') },
      { name: 'one story: jobs', within: '#detail', sheet: true, open: async () => { const b = $('[data-k^="story:"]'); if (!b) return false; b.click(); await wait(400); return part('jobs'); }, shut: async () => { press('#detail .dx'); await wait(400); } },
      { name: 'one story', within: '#detail', sheet: true, open: async () => { const b = $('[data-k^="story:"]'); if (!b) return false; b.click(); await wait(400); return true; }, shut: () => press('#detail .dx') },
      { name: 'every one that waits', open: () => press('[data-k="more:waits"]'), shut: () => press('[data-k="more:waits"]') },
    ] },
    rules: { full: () => shown($('#may .tk')), must: ['one rule', 'the whole week', 'every decision'], open: [
      { name: 'one rule', within: '#detail', sheet: true, open: async () => { const b = $('#may .tk'); if (!b) return false; b.click(); await wait(400); return true; }, shut: () => press('#detail .dx') },
      { name: 'one that is only written', within: '#detail', sheet: true, open: async () => { if (!press('[data-k="rule:account"]')) return false; await wait(400); return true; }, shut: () => press('#detail .dx') },
      { name: 'the whole week', within: '#detail', sheet: true, open: async () => { if (!press('[data-k="rule:week"]')) return false; await wait(400); return true; }, shut: () => press('#detail .dx') },
      { name: 'every decision', within: '#detail', sheet: true, open: async () => { if (!press('[data-k="rule:yours"]')) return false; await wait(400); return true; }, shut: () => press('#detail .dx') },
    ] },
    health: /[?&]day=/.test(location.search) ? { full: () => shown($('#day-memory .bars')), must: ['a bar of the chart'], open: [
      { name: 'a bar of the chart', open: () => tapBar('#day-memory .bars'), shut: () => {} },
    ] } : { full: () => shown($('#edge .track')), must: ['a bar of the chart', 'the processes', 'the last 24 hours'], open: [
      { name: 'a bar of the chart', open: () => tapBar('#peaks .bars'), shut: () => tapBar('#peaks .bars') },
      { name: 'the processes', open: () => press('[data-k="Measure:tasks"]'), shut: () => press('[data-k="Measure:memory"]') },
      { name: 'the last 24 hours', open: () => press('[data-k="Time:hours"]'), shut: () => press('[data-k="Time:days"]') },
      { name: 'more pushes', open: () => press('[data-k="more:pushes"]'), shut: () => {} },
    ] },
    sessions: { full: () => shown($('#list .ses')), must: [...(phone() ? ['the filter'] : ['Work menu', 'Started by menu']), 'a filter on', 'the highest first', 'a folded row', 'one session'], open: [
      { name: 'the highest first', open: () => press('[data-k="Order:peak"]'), shut: () => press('[data-k="Order:late"]') },
      { name: 'a folded row', open: () => press('.grp[aria-expanded=false]'), shut: () => press('.grp[aria-expanded=true]') },
      { name: 'the sizes', open: () => press('[data-k=sizes]'), shut: () => press('[data-k=sizes]') },
      ...ONE,
    ] },
  };

  if (here && reading()) fault('not ready', 'the page', 'it is still reading');
  else if (here && shown($('#stale')) && !/behind|newer/.test($('#stale').dataset.kind)) fault('not ready', 'the page', 'it says that it could not read');
  const own = here && OWN[here.id], full = own ? own.full() : null;
  await look('as it opens');
  for (const one of here ? [...SHELL, ...(own ? own.open : [])] : []) {
    if (one.here && !one.here() || await one.open() === false) { filter(false); skipped.push(one.name); continue; }
    await look(one.name, one.within, one.sheet);
    await one.shut();
  }
  for (const must of full ? own.must : []) if (!states.includes(must)) fault('not opened', must, 'the page is full, but this did not open');
  if (document.activeElement !== document.body) document.activeElement.blur();
  scrollTo(0, 0);
  const all = [...faults.values()];
  return { page: here ? here.id : null, screen: `${W}x${H}`, full, states, skipped, faults: all.slice(0, MOST), more: Math.max(0, all.length - MOST) };
}
