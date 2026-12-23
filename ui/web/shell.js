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
   kept()     what of the page's own state Back should bring again: a small plain object
   Only open() is needed. Moving between pages never loads the app again. */
(function (root) {
'use strict';
const { $, el, svg, button, tip, ist, filterBar } = Parts;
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
  a.append(icon(page.icon), page.name, n);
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
   which goes again when it is shut another way. On a computer a page's own part opens beside it, and Back is Back. */
let layer = null;                          // { name, shut, step, address }: step is true while the history holds its step
let leaving = false, waiting = null;       // a step is being taken back (the browser does it a moment later), and what waits for that

/* `deep`: how many steps lie on each other, so that shutting the last one takes them all back */
function step(address = '') {
  const s = history.state;
  history.replaceState({ ...s, y: scrollY, kept: own().kept && own().kept() }, '');
  history.pushState({ layer: true, address: !!address, deep: (s && s.layer ? s.deep : 0) + 1 }, '', address || location.href);
  layer.step = true;
  at = location.href;
}

/* What has an address of its own is a step on a computer too: Back leads from it to what was open before, and here again from
   where it led to. Came by its address, it is no step, as nothing lies before it. */
function steps() {
  if (!layer || leaving) return;
  if (layer.address && new URL(layer.address, location.href).href !== location.href) step(layer.address);
  else if (layer.address && history.state && history.state.layer) layer.step = true;             // Back led here again
  else if (!layer.step && PHONE.matches) step();
}

function lift(name, shut, address) {
  layer = { name, shut, address, step: !!layer && layer.step };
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

/* `shut` is a page's own way to shut what it opened, `address` the opened thing's own; without them the page is free again */
const over = (shut, address) => shut ? lift('own', shut, address) : lower('own');
/* the browser is at another address already: what is open is being left, not shut */
const left = () => location.href !== at;

function hold() {
  const waits = !!layer && PHONE.matches;
  $('#main').inert = $('#dock').inert = $('#stale').inert = waits;
  $('#tabs').inert = waits && layer.name !== 'menu';       // the menu opens above them, and "All pages" shuts it
  $('#scrim').hidden = !waits;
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
function badge(id, n) {
  for (const b of document.querySelectorAll(`a[data-page=${id}] b`)) {
    b.textContent = n || 0;
    b.hidden = !n;
  }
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
const PATIENCE_MS = 20000;
const failure = (message, away) => Object.assign(new Error(message), { away });
const reload = () => location.reload();

/* Every page reads through this. It gives the answer, or fails with words for the owner. `away`: nothing is wrong
   with the log, the phone just does not reach it. */
async function read(address) {
  let reply;
  try {
    reply = await fetch(address, { cache: 'no-store', signal: AbortSignal.timeout(PATIENCE_MS) });
  } catch (error) {
    throw failure(!navigator.onLine ? 'You are offline.' : error.name === 'TimeoutError' ? 'The harness does not answer.' : 'The harness cannot be reached.', 'reach');
  }
  const got = await reply.json().catch(() => null);
  // code-server's login page answers in place of the harness
  if (reply.status === 401 || reply.status === 403 || (reply.ok && !got)) throw failure('You are signed out.', 'login');
  if (!got) throw failure('The harness does not answer.', 'reach');
  if (!reply.ok) throw failure(got.error || `The harness answered ${reply.status}.`);
  const version = reply.headers.get('X-Harness-App');
  note('newer', version && version !== VERSION ? 'The app has been updated.' : null, 'Load it', reload);
  return got;
}

/* "12:22", or on another day "Sun 9 Mar, 19:30" */
const when = text => {
  const day = t => ist(t, { weekday: 'short', day: 'numeric', month: 'short' });
  return (day(text) === day(Date.now()) ? '' : `${day(text)}, `) + ist(text, { hour: '2-digit', minute: '2-digit' });
};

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
    ...(error.away === 'login' ? ['Sign in', reload] : ['Try again', again]));
  $('#stale').classList.toggle('away', !!error.away);
}

/* the harness's log has not been read for a while; `at` is its last reading */
const behind = at => note('behind', at ? `The log was last read: ${when(at)}. What ran after that is missing.` : null);

/* The headline: one true sentence. Said again only when it changed, or a screen reader repeats it every minute. */
function headline(text, sub) {
  if ($('h1').textContent !== text) $('h1').textContent = text;
  $('#sub').textContent = sub || '';
}

/* ---------- where am I ---------- */

let at = null;                             // the address on screen
history.scrollRestoration = 'manual';      // the page is drawn after it is read, so the app puts it back itself

/* A new address, then what draws it. The place on the page that is left is kept with it, for Back, and so is what the
   page asks for. What lay over the page goes, and its step in the history becomes the new address. `instead`: the new
   address takes the place of this one. `state` stays with the new address (its `from`: the page it was opened from). */
function move(address, then, { instead, state = null } = {}) {
  if (leaving) { waiting = () => move(address, then, { instead, state }); return; }
  if (instead) history.replaceState(history.state, '', address);
  else if (layer && layer.step && !layer.address) {
    layer.step = false;
    layer.shut();
    history.replaceState(state, '', address);
  } else {
    if (layer) layer.step = false;         // what has an address stays behind, for Back
    history.replaceState({ ...history.state, y: scrollY, kept: own().kept && own().kept() }, '');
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
    const then = waiting;
    waiting = null;
    if (then) then();
    else steps();                          // something else opened meanwhile
    return;
  }
  if (layer && layer.step) { layer.step = false; layer.shut(); }
  if (location.href !== at) back(e);
}
async function back(e) {
  const mine = ++arrivals;
  await arrive(e.state && e.state.kept);
  if (mine === arrivals && e.state && e.state.y) scrollTo(0, e.state.y);     // once the page is tall again
}

/* "busy" until the page has read what it shows, or has said that it could not. `done` is the promise of that */
let readings = 0;
function reading(done) {
  const mine = ++readings;
  $('#page').setAttribute('aria-busy', true);
  return Promise.resolve(done).finally(() => { if (mine === readings) $('#page').setAttribute('aria-busy', false); });
}

const arrive = kept => reading(enter(kept));

function enter(kept) {
  const next = Pages.at(location.pathname) || Pages.list[0];
  at = location.href;
  menu(false);
  if (current && current !== next) {
    if (own().close) own().close();
    tip(null);
    unread(null);
    behind(null);
    filters.hide();
    $('#page').textContent = '';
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
  const done = own().open && own().open(kept);
  if (current !== Pages.list[0]) pulse();                // after the page's own reading: the server answers one at a time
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
  status(got ? Logic.view(got).runLine : why);
}

const tick = () => Promise.all([own().tick && own().tick(), current && current !== Pages.list[0] && pulse()]);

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

/* The glass behind the window, from the locked design word for word: drawn once, then a still image. */
function glass(){const out=$('#glass'),c=document.createElement('canvas'),q=Math.min(1.5,devicePixelRatio||1),gl=c.getContext('webgl',{preserveDrawingBuffer:true});if(!gl)return;c.width=innerWidth*q;c.height=innerHeight*q;
 const fs=`precision highp float;uniform vec2 r;mat2 R(float a){float c=cos(a),s=sin(a);return mat2(c,-s,s,c);}
 float tor(vec3 p,float a,float b,float fl,float tw){float an=atan(p.z,p.x);vec2 q=vec2(length(p.xz)-a,p.y);q*=R(an*tw);q.x/=fl;float d=pow(pow(abs(q.x),2.6)+pow(abs(q.y),2.6),1./2.6)-b;return d*.5;}
 float map(vec3 p){vec3 a=p-vec3(.55,.62,0.);a.yz*=R(1.12);a.xy*=R(.35);float d=tor(a,1.18,.13,3.4,1.);vec3 b=p-vec3(-2.05,-.75,.2);b.yz*=R(.85);b.xy*=R(-.6);d=min(d,tor(b,1.05,.12,3.8,1.5));vec3 e=p-vec3(2.35,-.7,-.3);e.yz*=R(1.3);e.xy*=R(.9);return min(d,tor(e,.95,.12,3.6,1.));}
 vec3 nrm(vec3 p){vec2 e=vec2(.0015,0);return normalize(vec3(map(p+e.xyy)-map(p-e.xyy),map(p+e.yxy)-map(p-e.yxy),map(p+e.yyx)-map(p-e.yyx)));}
 vec3 bg(vec2 u){vec3 a=mix(vec3(.74,.50,.86),vec3(.66,.74,.93),smoothstep(-1.5,.5,u.x+u.y*.25));return mix(a,vec3(.75,.91,.90),smoothstep(.3,1.9,u.x-u.y*.3));}
 vec3 env(vec3 d){float t=d.y*.5+.5;vec3 c=mix(vec3(.40,.28,.88),vec3(.66,.48,.98),smoothstep(0.,.45,t));c=mix(c,vec3(.28,.84,.83),smoothstep(.38,.62,t+.16*sin(d.x*4.)));c=mix(c,vec3(.93,.80,.98),smoothstep(.66,.95,t));c+=smoothstep(.82,.97,sin(d.x*5.+d.y*7.+1.))*.45;return c;}
 void main(){vec3 s=vec3(0);for(int k=0;k<2;k++){vec2 f=gl_FragCoord.xy+vec2(float(k)*.5);vec2 u=(f*2.-r)/r.y;if(r.x<r.y)u=u*1.55+vec2(.86,-.50);vec3 ro=vec3(0,0,4.2),rd=normalize(vec3(u,-3.2));float t=2.,h=1.;for(int i=0;i<110;i++){h=map(ro+rd*t);if(h<.0012||t>7.5)break;t+=h;}vec3 c=bg(u);if(t<7.5){vec3 p=ro+rd*t,n=nrm(p),v=-rd;float fr=pow(1.-max(0.,dot(n,v)),2.4);vec3 e=env(reflect(rd,n));vec3 th=.5+.5*cos(6.283*(vec3(.80,.48,.22)+dot(n,v)*.85+p.x*.10));vec3 tr=bg(u+n.xy*.55);c=mix(tr*vec3(.88,.88,1.04),e,.46+.4*fr);c=mix(c,th*vec3(.86,.92,1.12)+.06,.24);vec3 l=normalize(vec3(-.4,.9,.7));c+=pow(max(0.,dot(reflect(-l,n),v)),48.)*.75;c+=fr*.30;c*=.90+.12*smoothstep(-.6,.7,n.y);}s+=c;}gl_FragColor=vec4(s/2.,1);}`;
 const sh=(t,x)=>{const o=gl.createShader(t);gl.shaderSource(o,x);gl.compileShader(o);if(!gl.getShaderParameter(o,gl.COMPILE_STATUS))console.error(gl.getShaderInfoLog(o));return o},P=gl.createProgram();gl.attachShader(P,sh(gl.VERTEX_SHADER,'attribute vec2 p;void main(){gl_Position=vec4(p,0,1);}'));gl.attachShader(P,sh(gl.FRAGMENT_SHADER,fs));gl.linkProgram(P);gl.useProgram(P);gl.bindBuffer(gl.ARRAY_BUFFER,gl.createBuffer());gl.bufferData(gl.ARRAY_BUFFER,new Float32Array([-1,-1,3,-1,-1,3]),gl.STATIC_DRAW);const l=gl.getAttribLocation(P,'p');gl.enableVertexAttribArray(l);gl.vertexAttribPointer(l,2,gl.FLOAT,false,0,0);gl.viewport(0,0,c.width,c.height);gl.uniform2f(gl.getUniformLocation(P,'r'),c.width,c.height);gl.drawArrays(gl.TRIANGLES,0,3);out.width=c.width;out.height=c.height;out.getContext('2d').drawImage(c,0,0);const x=gl.getExtension('WEBGL_lose_context');x&&x.loseContext()}

function start() {
  buildMenu();
  homeScreen();
  place();
  $('#scrim').onclick = () => layer && layer.shut();
  for (const [button, way] of [['#earlier', 'earlier'], ['#later', 'later'], ['#today', 'today']]) $(button).onclick = () => own().night && own().night(way);
  PHONE.addEventListener('change', place);
  addEventListener('popstate', popped);
  if (history.state && history.state.layer && !history.state.address) { leaving = true; history.back(); }      // loaded again with something open that has no address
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
  const ready = document.fonts.load('500 14px F').catch(() => {});
  // the page first, then the glass behind it: drawing the glass can take a second without a graphics chip
  ready.then(() => arrive()).then(() => requestAnimationFrame(() => setTimeout(glass, 0)));
  // so that it opens with no connection too (sw.js: the app's files, never the log)
  if (navigator.serviceWorker) navigator.serviceWorker.register('sw.js').catch(() => {});
}

root.Shell = { phone: () => PHONE.matches, away, page: (id, does) => { pages[id] = does; }, go, move, visit, carry, drawNight, dateOf, over, left, read, unread, behind, reading, filters, title, headline, badge, status };
document.addEventListener('DOMContentLoaded', start);
})(this);
