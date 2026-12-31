/* The app around the pages: the menu, the addresses, the phone's bar, the one filter bar and the glass.

   A page's own script says what it does, once:
     Shell.page('tonight', { open, close, changed, tick, key, resize, stays, night, kept })
   open(kept) it is entered, or its address changed: read the address and draw. It may give a promise. Reached by Back,
              it is given what kept() said when it was left.
   close()    it is left: drop what is still being read
   changed()  the filter changed
   tick()     a minute passed, or the window came back into view
   key(event) a key no menu took
   resize()   the window changed its size
   stays()    its own tab was tapped on another of its addresses: true, and said why, when that cannot be read now
   night(way) an arrow of the night in the header was tapped: 'earlier', 'later', or 'today' (the button beside it)
   kept(left) what of the page's own state Back should bring again: a small plain object. `left`: true when another page is gone to, so what is open
              may be in it as `open`; 'under' when what opens now has an address of its own: then what lay open before it may be; else Back only shuts what opens
   Only open() is needed. Moving between pages never loads the app again. */
(function (root) {
'use strict';
const { $, el, svg, button, tip, ist, filterBar } = Parts;
const { glass } = Glass;
const RELOAD_MS = 60000;
const PHONE = matchMedia('(max-width:760px),(max-height:500px) and (max-width:1000px)');     // also held sideways; the same words as in page.css
const pages = {};                          // what each page's script gave
let current = null;                        // the page on screen, from Pages.list
const own = () => (current && pages[current.id]) || {};

const filters = filterBar($('#bar'), () => own().changed && own().changed(), { dock: $('#dock'), lift, lower });

/* ---------- the menu, and the phone's bar ---------- */

const icon = d => { const s = svg('svg', { viewBox: '0 0 24 24', 'aria-hidden': 'true' }); svg('path', { d }, s); return s; };

function linkTo(page) {
  const a = el('a', 'pl');
  a.dataset.page = page.id;
  const n = el('b');
  n.hidden = true;
  a.append(icon(page.icon), page.name, n, el('small', 'pq', page.question));       // the question: on a phone's sheet of all pages
  a.addEventListener('click', e => {
    if (e.button || e.ctrlKey || e.metaKey || e.shiftKey || e.altKey) return;    // a new tab is the browser's
    e.preventDefault();
    go(page.id);
  });
  return a;
}

function buildMenu() {
  const later = $('#later-pages'), list = el('ul');
  for (const page of Pages.list) {
    if (page.ready) { $('#menu').append(linkTo(page)); continue; }
    const item = el('li', 'soon');
    item.dataset.page = page.id;
    item.append(page.name);
    list.append(item);
  }
  later.hidden = !list.children.length;
  later.append(el('p', 'mut', 'Not built yet'), list);
  // the customer's screens are no page of the harness: another look at another app, on an invented example
  const customer = el('a', 'aside-link', 'Customer screens');
  customer.href = 'customer';
  customer.append(el('small', '', 'an invented example'));
  $('#menu').after(customer);

  $('#menu').style.setProperty('--pages', $('#menu').children.length);       // on a low screen they share the room (page.css)
  for (const id of Pages.tabs()) $('#tabs').append(linkTo(Pages.find(id)));
  const more = button('', null, () => menu(!$('#side').classList.contains('open')));
  more.id = 'more';
  more.append(icon('M5 6h.01M12 6h.01M19 6h.01M5 12h.01M12 12h.01M19 12h.01M5 18h.01M12 18h.01M19 18h.01'), 'All pages');
  more.setAttribute('aria-expanded', false);
  more.setAttribute('aria-controls', 'side');
  $('#tabs').append(more);
}

/* On a phone "All pages" lifts the menu up as a sheet. */
function menu(open) {
  const side = $('#side');
  if (side.classList.contains('open') === open) return;
  side.classList.toggle('open', open);
  $('#more').setAttribute('aria-expanded', open);
  if (open) lift('menu', () => menu(false)); else lower('menu');
  (open ? side.querySelector('a') : $('#more')).focus({ preventScroll: true });
}

/* ---------- what lies over the page ----------
   One thing at a time: the menu, the filter, or what a page opened ("own", through `over`). On a phone the page behind
   it waits, a tap outside or Escape shuts it, and so does the phone's own Back: opening adds a step to the history,
   which goes again when it is shut another way. On a computer a page's own part opens beside it, and Back is Back.
   What opens in steps (a list, one of it, that one's own list) says how deep it is, and each level has its own step, added by
   the tap that opened it. Never add one while going Back: Chrome's own Back then passes over the whole page, out of the app. */
let layer = null;                          // { name, shut, step, address, depth }: step is true while the history holds its step
let leaving = false, waits = null;       // a step is being taken back (the browser does it a moment later), and what waits for that
let popping = false;                       // Back is shutting what lies over the page
const held = () => layer && layer.step ? (history.state && history.state.deep) || 1 : 0;      // how many steps the history holds for it

/* `deep`: how many steps lie on each other, so that shutting the last one takes them all back */
function step(address = '') {
  const s = history.state;
  history.replaceState({ ...s, y: scrollY, kept: own().kept && own().kept(address ? 'under' : false) }, '');
  history.pushState({ layer: true, address: !!address, deep: (s && s.layer ? s.deep : 0) + 1 }, '', address || location.href);
  layer.step = true;
  at = location.href;
}

/* What has an address of its own is a step on a computer too: Back leads from it to what was open before, and here again from
   where it led to. Came by its address, it is no step, as nothing lies before it. */
function steps() {
  if (!layer || leaving || popping) return;
  if (layer.address && new URL(layer.address, location.href).href !== location.href) step(layer.address);
  else if (layer.address && history.state && history.state.layer) layer.step = true;             // Back led here again
  else if (layer.address) { if (!layer.step && PHONE.matches && !(history.state && history.state.from)) step(); }      // opened from another page's own thing (`from`): Back leads there at once
  else if (!layer.step && history.state && history.state.layer && history.state.kept && history.state.kept.open) layer.step = true;    // so did it here, to what was left open
  else if (held() < layer.depth) { if (PHONE.matches) while (held() < layer.depth) step(); }
  else if (held() > layer.depth && !history.state.address) { leaving = true; history.go(layer.depth - held()); }      // a level was shut by its button
}

function lift(name, shut, address, depth = 1, wide = false) {
  layer = { name, shut, address, depth, wide, step: !!layer && layer.step };
  steps();
  hold();
}

function lower(name) {
  if (!layer || layer.name !== name) return;
  const was = layer;
  layer = null;
  hold();
  if (was.step) { leaving = true; history.go(-((history.state && history.state.deep) || 1)); }
}

/* `shut` is a page's own way to shut what it opened (one level of it; with `true` all of them), `address` the opened thing's own,
   `depth` its level, `wide`: it lies over the page on a computer too, which then waits behind it; without them the page is free again */
const over = (shut, address, depth, wide) => shut ? lift('own', shut, address, depth, wide) : lower('own');
/* the browser is at another address already: what is open is being left, not shut */
const left = () => location.href !== at;

function hold() {
  const wide = !!layer && layer.wide, behindIt = !!layer && (PHONE.matches || wide);
  $('#main').inert = $('#dock').inert = $('#stale').inert = behindIt;
  $('#tabs').inert = behindIt && layer.name !== 'menu';       // the menu opens above them, and "All pages" shuts it
  $('#side').inert = wide;
  $('#scrim').classList.toggle('wide', wide);
  $('#scrim').hidden = !behindIt;
}

/* What the thumb needs lies at the foot of a phone's screen: the night, the filter, what went wrong, the pages. */
function place() {
  const phone = PHONE.matches;
  if (layer && layer.name !== 'own') layer.shut();
  if (phone) { $('#dock').prepend($('#night'), $('#one')); $('#foot').prepend($('#stale')); }
  else { $('#when').append($('#night'), $('#one')); $('#bar').before($('#stale')); }
  filters.place(phone);
  hold();
}

function drawMenu() {
  for (const e of document.querySelectorAll('[data-page]')) {
    const here = e.dataset.page === current.id;
    if (e.tagName === 'A') { if (here) e.setAttribute('aria-current', 'page'); else e.removeAttribute('aria-current'); }
    e.classList.toggle('on', here);
  }
  $('#more').classList.toggle('on', !Pages.tabs().includes(current.id));
}

/* The night chosen on one page is the one the links to the others lead to. null: none. */
let carried = null;
function carry(night) {
  carried = night;
  for (const a of document.querySelectorAll('a.pl')) a.href = Pages.href(a.dataset.page, a.dataset.page === current.id ? null : night);
}

/* The night in the header, with its two arrows; `today` is the button beside it, `label` the words in place of a date.
   `unit` 'day' or 'week': the page goes by those, not by nights */
const dateOf = night => ist(night + 'T12:00:00+05:30', { day: 'numeric', month: 'long' });
function drawNight(night, { earlier, later, today, label, unit = 'night' } = {}) {
  const box = $('#night'), real = /^\d{4}-\d\d-\d\d$/.test(night || '') && !Number.isNaN(Date.parse(night));
  box.hidden = !real && !label;
  box.setAttribute('aria-label', unit[0].toUpperCase() + unit.slice(1));
  for (const way of ['earlier', 'later']) $('#' + way).setAttribute('aria-label', `${way === 'earlier' ? 'Earlier' : 'Later'} ${unit}`);
  const before = unit === 'day' ? ist(night + 'T12:00:00+05:30', { weekday: 'short' }) : unit === 'week' ? 'Week of' : 'Night of';
  if (real) box.querySelector('span').replaceChildren(el('small', '', before), ' ' + dateOf(night));   // two lines on a phone
  else if (label) box.querySelector('span').replaceChildren(label);
  $('#today').textContent = today || '';
  $('#today').hidden = !today;
  $('#earlier').disabled = !earlier;
  $('#later').disabled = !later;
  return real;
}

/* on the page, but not at its beginning (Tonight on an earlier night, one session): the phone's tab is then a way there, not where you are */
const away = is => { for (const a of document.querySelectorAll('a.pl')) a.classList.toggle('away', is && a.dataset.page === current.id); };

/* the count beside a page's name: what waits there. 0 or nothing known hides it */
function badge(id, n, where = '') {
  for (const b of document.querySelectorAll(`${where}a[data-page=${id}] b`)) {
    b.textContent = n || 0;
    b.hidden = !n;
  }
}

/* what waits on Tasks and Decisions, whichever night it is from; not known: no count. While Tasks is on screen its own reading of the plan is the newer one */
let told = null;
function asks(n) {
  told = n;
  if (n !== null) badge('tasks', n);
}
function open(around) {
  const o = (around && around.open) || {};
  badge('tasks', told ?? (o.words || 0) + (o.checks || 0));
  badge('decisions', o.recent || 0, '#side ');       // not in the phone's bar: a count that never goes there would hide Tonight's
}

const status = text => $('#run').replaceChildren(el('strong', '', text));

/* ---------- when what you see may not be so ----------
   One line at a time, the most pressing: it could not be read (offline, signed out, an error), the log itself is old,
   the app has changed since it was opened. */
const notes = { unread: null, behind: null, newer: null };
function note(kind, text, label, act) {
  notes[kind] = text ? { kind, text, label, act } : null;
  const say = Object.values(notes).find(Boolean), box = $('#stale');
  box.hidden = !say;
  if (!say) { box.replaceChildren(); return; }
  if (box.dataset.kind === say.kind && box.firstChild && box.firstChild.textContent === say.text) return;     // said once
  box.dataset.kind = say.kind;
  box.replaceChildren(el('p', '', say.text));
  if (say.label) box.append(button('', say.label, say.act));
}

const VERSION = $('meta[name=version]').content;
/* what the scripts here say of themselves: of which page's first piece they are, their version, and what each page reads first (ui/packs.py). With no
   connection the phone's own copy stands in, so it need not be the page or the version of the address */
const PIECE = root.Piece || { page: $('meta[name=page]').content, version: VERSION, reads: {} };
const PATIENCE_MS = 20000, FONT_MS = 2000;
const failure = (message, away) => Object.assign(new Error(message), { away });
const reload = () => location.reload();

/* The page's own first reading was asked for by the first words of index.html, while the scripts were still on their way. It is taken once,
   and only by who asks for the very same. */
function early(address) {
  const first = root.First;
  root.First = null;
  return first && first.address === address ? first.reply : null;
}

/* What a page reads beside what it shows: it is dropped when the page is left, so that the next one has the line to itself. */
let beside = new AbortController(), spare = null;
const aside = work => { spare = beside.signal; try { return work(); } finally { spare = null; } };
const patience = extra => extra && AbortSignal.any ? AbortSignal.any([extra, AbortSignal.timeout(PATIENCE_MS)]) : AbortSignal.timeout(PATIENCE_MS);

/* a page gone to before its script is here: its first reading is asked for beside the script, as the first page's is */
function ahead(page) {
  const [name, first] = (PIECE.reads[page.id] || '').split('?'), asks = location.search;
  if (!name || /[?&]session=/.test(asks)) return;
  const address = page === Pages.list[0] ? name + asks : first ? ask(name) : name;
  if (root.First && root.First.address === address) return;           // on its way already
  const mine = root.First = { address, extra: true, reply: aside(() => fetch(address, { cache: 'no-store', signal: patience(spare) })) };
  mine.reply.catch(() => { if (root.First === mine) root.First = null; });
}

/* Every page reads through this. With `send` it asks for something to be done (the server takes that from this page only). It gives the answer, or fails with words for the owner. `away`: nothing is wrong
   with the log, the phone just does not reach it. */
function read(address, send) {
  if (send) return answer(address, send);
  if (!going.has(address)) {
    const first = root.First, one = { extra: !!spare || !!(first && first.extra && first.address === address), done: answer(address) }, over = () => going.get(address) === one && going.delete(address);
    going.set(address, one);
    one.done.then(over, over);
  }
  return going.get(address).done;            // who asks for the same while it is on its way gets that one
}
const going = new Map();                  // `extra`: it is broken off when the page is left, so nobody may get it after that
async function answer(address, send) {
  const signal = patience(spare);
  let reply, text;
  try {
    reply = await (!send && early(address)) || await fetch(address, { cache: 'no-store', signal,
      ...(send && { method: 'POST', headers: { 'Content-Type': 'application/json', 'X-Harness-Page': current.id }, body: JSON.stringify(send) }) });
    text = await reply.text();               // it can break off half way too
  } catch (error) {
    throw failure(!navigator.onLine ? 'You are offline.' : error.name === 'TimeoutError' ? 'The harness does not answer.' : 'The harness cannot be reached.', 'reach');
  }
  let got = null;
  try { got = JSON.parse(text); } catch (error) { /* no answer of the harness */ }
  // code-server's login page answers in place of the harness
  if (reply.status === 401 || reply.status === 403 || (reply.ok && !got)) throw failure('You are signed out.', 'login');
  if (!got) throw failure('The harness does not answer.', 'reach');
  if (!reply.ok) throw failure(got.error || `The harness answered ${reply.status}.`);
  const version = reply.headers.get('X-Harness-App');
  note('newer', version && (version !== VERSION || version !== PIECE.version) ? 'The app has been updated.' : null, 'Load it', reload);
  return got;
}

/* "12:22", or on another day "Sun 9 Mar, 19:30" */
const when = text => {
  const day = t => ist(t, { weekday: 'short', day: 'numeric', month: 'short' });
  return (day(text) === day(Date.now()) ? '' : `${day(text)}, `) + ist(text, { hour: '2-digit', minute: '2-digit' });
};

/* The address of a page's reading. Cost's first answer serves for every address of its own (ui/packs.py). `log` is what the page holds, `seen` its mark: then only news is asked for. The first of a visit asks for what is shown at
   once; where its answer says `brief`, long words are still missing ("…"), and the page reads again with `later`. */
const ask = (name, log, seen) => name + (log && !log.brief ? '?seen=' + encodeURIComponent(seen || '') : log || (location.search && name !== 'cost.json') ? '' : '?first=1');
let stands = Promise.resolve();              // when the page on screen has read what it shows
function later(load) {
  const from = arrivals;
  stands.then(() => setTimeout(() => { if (from === arrivals) aside(load); }, 0));
}
/* What was asked of the words that such an answer lacks is not known yet: 'wait' while they are read, 'lost' when they did not come (the page's log then
   says so, `lost`), '' once all is here */
const missing = log => !log || !log.brief ? '' : log.lost ? 'lost' : 'wait';
/* A search before the words are here: no count is said, as it would be too low; if they do not come, what was found without them is told as that. Gives the
   view as it may be shown, and what stands in place of what it found, if that is not known yet */
function unsure(view, log) {
  const state = missing(log);
  if (state === 'wait') {
    headline('Still reading the words to search…', '');
    return [{ ...view, waits: true, show: 'Still reading…' }, el('p', 'none', 'The result comes as soon as all the words are here.')];
  }
  headline('Not every word could be searched.', `In what was read: ${view.headline}`);
  return [view, null];
}

/* a page's reading failed; `seen` is the time of the figures still on screen, `what` they are of. No error: all is well again */
function unread(error, seen, what = 'log') {
  if (!error) { note('unread'); return; }
  const again = async e => {
    const b = e.currentTarget;
    b.disabled = true;
    await tick();
    b.disabled = false;
  };
  note('unread', error.message + (seen ? ` This is the ${what} as of ${when(seen)}.` : ''),
    ...(error.away === 'login' ? ['Sign in', reload] : error.away === 'old' ? ['Load it', reload] : ['Try again', again]));
  $('#stale').classList.toggle('away', !!error.away);
}

/* the harness's log has not been read for a while; `at` is its last reading */
const behind = at => note('behind', at ? `The log was last read: ${when(at)}. What ran after that is missing.` : null);

/* The headline: one true sentence. Said again only when it changed, or a screen reader repeats it every minute. */
function headline(text, sub) {
  if ($('h1').textContent !== text) $('h1').textContent = text;
  $('#sub').textContent = sub || '';
}

/* until a page's first answer is drawn: one sentence, the same from the first moment on (ui/packs.py puts it there) */
const waiting = () => headline(current.wait);

/* ---------- where am I ---------- */

let at = null;                             // the address on screen
history.scrollRestoration = 'manual';      // the page is drawn after it is read, so the app puts it back itself

/* A new address, then what draws it. The place on the page that is left is kept with it, for Back, and so is what the
   page asks for. What lay over the page goes, and its step in the history becomes the new address. `instead`: the new
   address takes the place of this one. `state` stays with the new address (its `from`: the page it was opened from). `behind`: what lies
   over the page stays in the history as it is, steps and all, so that Back leads to it again: the page's `kept(true)` says what it was. */
function move(address, then, { instead, state = null, behind } = {}) {
  if (leaving) { waits = () => move(address, then, { instead, state, behind }); return; }
  if (instead) history.replaceState(history.state, '', address);
  else if (layer && layer.step && !layer.address && !behind) {
    if (held() > 1) { leaving = true; waits = () => move(address, then, { instead, state }); history.go(1 - held()); return; }     // only its first step becomes the address
    layer.step = false;
    layer.shut(true);
    history.replaceState(state, '', address);
  } else {
    if (layer) layer.step = false;         // what has an address stays behind, for Back
    history.replaceState({ ...history.state, y: scrollY, kept: own().kept && own().kept(true) }, '');
    history.pushState(state, '', address);
  }
  at = location.href;
  then();
}

const top = () => { scrollTo(0, 0); $('h1').focus({ preventScroll: true }); };
/* go to any address of the app, for example one session; Back leads here again */
const visit = (address, how) => move(address, () => { arrivals++; arrive(); top(); }, how);

function go(id) {
  const elsewhere = !current || current.id !== id;
  const to = new URL(Pages.href(id, elsewhere ? carried : null), location.href).href;
  if (to === location.href) { menu(false); top(); tick(); return; }       // here already: to its top, read again
  if (!elsewhere && own().stays && own().stays()) { menu(false); return; }       // it said why
  visit(to);
}

const title = text => { document.title = 'Harness · ' + text; };

let arrivals = 0;
function popped(e) {
  if (leaving) {                           // the step of what was shut is gone
    leaving = false;
    at = location.href;
    const then = waits;
    waits = null;
    if (then) then();
    else steps();                          // something else opened meanwhile
    return;
  }
  // Forward, to a step that is left of what was open: nothing opens, so it is no step any more
  if (!layer && e.state && e.state.layer && !e.state.address && !(location.href !== at && e.state.kept && e.state.kept.open)) history.replaceState({ ...e.state, layer: false, deep: 0 }, '');
  if (layer && layer.step && layer.address) { layer.step = false; layer.shut(); }
  else if (layer && layer.step) {
    layer.step = !!(e.state && e.state.layer);
    popping = true;
    for (let was = Infinity; layer && held() < layer.depth && layer.depth < was;) { was = layer.depth; layer.shut(); }      // one level, or more after a long press on Back
    popping = false;
    steps();
  }
  if (location.href !== at) back(e);
}
async function back(e) {
  const mine = ++arrivals;
  await arrive(e.state && e.state.kept);
  if (mine === arrivals && e.state && e.state.y) scrollTo(0, e.state.y);     // once the page is tall again
}

/* ---------- the scripts of the other pages ----------
   The first page comes with its own script and what that leans on (ui/packs.py). The others come once it stands, or at once when one of
   them is gone to before that. They are asked for by the name of the piece that is here, and run only beside one of their own version. */
let others = null, tries = 0;
function rest() {
  others = others || new Promise((done, fail) => {
    const script = document.createElement('script');
    let late = 0;
    // one that never answers keeps its address busy in the browser: a later try goes by another, or it would only wait behind it
    script.src = 'app.js?but=' + PIECE.page + (tries++ ? '&again=' + tries : '');
    script.onload = () => {
      clearTimeout(late);
      if (PIECE.whole) done(); else fail(failure('The app has been updated.', 'old'));
    };
    script.onerror = e => { clearTimeout(late); others = null; script.remove(); fail(failure(!navigator.onLine ? 'You are offline.' : e ? 'The harness cannot be reached.' : 'The harness does not answer.', 'reach')); };
    late = setTimeout(() => { script.onerror(); }, PATIENCE_MS);          // a line can also be lost without a word
    document.head.append(script);
  });
  return others;
}
/* a page whose script is not here yet: said, brought, then entered as any other */
let bringing = null;
async function bring(page, kept) {
  bringing = page;
  waiting();
  ahead(page);
  try {
    await rest();
    if (!pages[page.id]) throw failure('A part of the app is missing.', 'old');          // said, never waited for: nothing more will come
  } catch (error) {
    if (current !== page) return;
    bringing = root.First = null;          // what was read beside it is old by the next try
    headline(`${page.name} cannot be shown.`);
    unread(error);
    return;
  }
  if (current !== page) return;
  bringing = null;
  unread(null);
  if (own().open) return own().open(kept);
}

/* "busy" until the page has read what it shows, or has said that it could not. `done` is the promise of that */
let readings = 0;
function reading(done) {
  const mine = ++readings;
  $('#page').setAttribute('aria-busy', true);
  return stands = Promise.resolve(done).finally(() => { if (mine === readings) { $('#page').classList.remove('coming'); $('#page').setAttribute('aria-busy', false); } });
}

const arrive = kept => reading(enter(kept));

function enter(kept) {
  const next = Pages.at(location.pathname) || Pages.list[0];
  at = location.href;
  menu(false);
  if (current && current !== next) {
    if (own().close) own().close();
    beside.abort();
    bringing = root.First = null;          // the page left waits for no script any more, and what it asked for ahead is dropped with it
    for (const [address, one] of going) if (one.extra) going.delete(address);
    beside = new AbortController();
    tip(null);
    unread(null);
    behind(null);
    filters.hide();
    $('#page').textContent = '';
    $('#page').classList.add('coming');    // as at the first visit: an empty sheet would be pushed down by the headline
    over();
    for (const e of document.querySelectorAll('header [data-own],#dock [data-own],#detail')) e.hidden = true;
  }
  current = next;
  title(current.name);
  $('h1').classList.toggle('bare', !current.ready);     // no filters below to hold still
  drawMenu();
  carry(carried);
  away(false);
  if (!current.ready) notBuilt();
  const done = own().open ? own().open(kept) : current.ready && bring(current, kept);
  if (current !== Pages.list[0]) { const from = current; Promise.resolve(done).catch(() => {}).then(() => current === from && aside(pulse)); }       // after the page's own reading, which has the line to itself
  return done;
}

function notBuilt() {
  headline(`The ${current.name} page is not built yet.`, `It will answer: ${current.question}`);
  const p = el('section', 'p soon-page');
  p.append(el('p', '', 'It is left empty until it can show the harness’s own records.'),
    button('all', 'Go to Tonight', () => go(Pages.list[0].id)));
  $('#page').replaceChildren(p);
}

/* Away from Tonight, what waits for the owner and what runs still show in the menu. */
async function pulse() {
  const from = current;
  let got = null, why = '';
  try { got = await read('night.json'); } catch (error) { why = error.message; }
  if (current !== from) return;            // the page since opened says it itself
  badge('tonight', got && got.tonight_asks);
  if (got) open(got.around);
  status(got ? Logic.view(got).runLine : why);
}

// nothing is read while a page's script is on its way: its first reading, asked for beside it, would be taken for the other's and be asked for twice
function tick() {
  if (bringing && bringing === current) return null;
  const others = () => current && current !== Pages.list[0] && pulse();
  return current && current.ready && !own().open ? reading(bring(current)).then(others) : Promise.all([own().tick && own().tick(), others()]);       // the menu's reading after it, for the same reason
}

/* ---------- on the phone's home screen ---------- */

/* Android's browser offers it (`beforeinstallprompt`); an iPhone's never does, so there the way is said in words. */
let offer = null;
const OFFER_MS = 1500;                     // a browser that shows nothing never answers
function homeScreen() {
  const box = $('#home');
  if (matchMedia('(display-mode: standalone)').matches || navigator.standalone) return;       // it was opened from there
  const way = el('p', 'mut', navigator.standalone === false ? 'In Safari tap Share, then “Add to Home Screen”.'
    : 'Open the browser’s own menu, then “Add to Home screen”.');
  way.hidden = true;
  const add = button('add', 'Add to home screen', () => {
    if (offer) {                             // refused, or never shown: the words are still there
      const asked = offer.prompt();
      offer = null;
      const say = () => { way.hidden = false; add.setAttribute('aria-expanded', true); };
      const late = setTimeout(say, OFFER_MS);
      Promise.resolve(asked).then(got => { clearTimeout(late); if (!got || got.outcome !== 'accepted') say(); }, say);
      return;
    }
    way.hidden = !way.hidden;
    add.setAttribute('aria-expanded', !way.hidden);
    if (!way.hidden) way.scrollIntoView({ block: 'nearest' });
  });
  box.append(add, way);
  box.hidden = false;
  addEventListener('beforeinstallprompt', e => { e.preventDefault(); offer = e; });
  addEventListener('appinstalled', () => { box.hidden = true; });
}

function start() {
  $('#stale').hidden = true;               // the first words of index.html had given the scripts up
  buildMenu();
  homeScreen();
  place();
  $('#scrim').onclick = () => layer && layer.shut();
  for (const [button, way] of [['#earlier', 'earlier'], ['#later', 'later'], ['#today', 'today']]) $(button).onclick = () => own().night && own().night(way);
  PHONE.addEventListener('change', place);
  addEventListener('popstate', popped);
  if (history.state && history.state.layer && !history.state.address) { leaving = true; history.go(-(history.state.deep || 1)); }      // loaded again with something open that has no address
  // the end of the page stays clear of what lies at the foot, however tall that is
  new ResizeObserver(() => document.documentElement.style.setProperty('--foot', $('#foot').offsetHeight + 'px')).observe($('#foot'));
  // a click anywhere else shuts an open menu
  document.addEventListener('click', e => { if (!e.target.closest('.facet')) filters.closeMenus(); });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') {
      const menu = filters.closeMenus();
      if (menu) { menu.focus(); return; }
      if (layer) { layer.shut(); return; }
    }
    if (own().key) own().key(e);
  });
  let width = innerWidth, again = 0;
  addEventListener('resize', () => {
    if (own().resize) own().resize();
    // the glass is costly to draw: once, when the width has stopped changing
    if (innerWidth !== width) { width = innerWidth; clearTimeout(again); again = setTimeout(glass, 250); }
  });
  addEventListener('scroll', () => tip(null), { passive: true });
  setInterval(() => { if (!document.hidden) tick(); }, RELOAD_MS);
  document.addEventListener('visibilitychange', () => { if (!document.hidden) tick(); });
  for (const change of ['online', 'offline']) addEventListener(change, tick);
  const ready = Promise.race([document.fonts.load('500 14px F').catch(() => {}), new Promise(done => setTimeout(done, FONT_MS))]);        // the figures are measured with it, but no page waits for it for good
  // the page first, then the glass behind it: drawing the glass can take a second without a graphics chip
  // Nothing that can wait shares the line with what the page needs: the other pages' scripts come after it, and then the phone's own copy of
  // the app, so that it opens with no connection too (sw.js: the app's files, never the log)
  ready.then(() => arrive()).then(() => requestAnimationFrame(() => setTimeout(glass, 0))).then(() => rest().catch(() => {}))
    .then(() => { if (navigator.serviceWorker) navigator.serviceWorker.register('sw.js').catch(() => {}); });
}

root.Shell = { phone: () => PHONE.matches, away, page: (id, does) => { pages[id] = does; }, go, move, visit, carry, drawNight, dateOf, over, left, read, ask, later, missing, unsure, waiting, unread, behind, reading, filters, title, headline, badge, open, asks, status };
document.addEventListener('DOMContentLoaded', start);
})(this);
