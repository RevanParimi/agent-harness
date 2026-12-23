/* The app around the pages: the menu, the addresses, the phone's bar, the one filter bar and the glass.

   A page's own script says what it does, once:
     Shell.page('tonight', { open, close, changed, tick, key, resize })
   open()     it is entered, or its address changed: read the address and draw. It may give a promise.
   close()    it is left: drop what is still being read
   changed()  the filter changed
   tick()     a minute passed, or the window came back into view
   key(event) a key no menu took
   resize()   the window changed its size
   Only open() is needed. Moving between pages never loads the app again. */
(function (root) {
'use strict';
const { $, el, svg, button, tip, filterBar } = Parts;
const RELOAD_MS = 60000;
const PHONE = matchMedia('(max-width:760px),(max-height:500px) and (max-width:1000px)');     // also held sideways; the same words as in page.css
const pages = {};                          // what each page's script gave
let current = null;                        // the page on screen, from Pages.list
const own = () => (current && pages[current.id]) || {};

const filters = filterBar($('#bar'), () => own().changed && own().changed());

/* ---------- the menu, and the phone's bar ---------- */

const icon = d => { const s = svg('svg', { viewBox: '0 0 24 24', 'aria-hidden': 'true' }); svg('path', { d }, s); return s; };

function linkTo(page) {
  const a = el('a', 'pl');
  a.href = Pages.href(page.id);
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
  const more = button('', null, () => sheet(!$('#side').classList.contains('open')));
  more.id = 'more';
  more.append(icon('M5 6h.01M12 6h.01M19 6h.01M5 12h.01M12 12h.01M19 12h.01M5 18h.01M12 18h.01M19 18h.01'), 'All pages');
  more.setAttribute('aria-expanded', false);
  more.setAttribute('aria-controls', 'side');
  $('#tabs').append(more);
}

/* On a phone "All pages" lifts the menu up as a sheet; the page behind it waits. */
function sheet(open) {
  const side = $('#side'), was = side.classList.contains('open');
  if (open === was) return false;
  side.classList.toggle('open', open);
  hold();
  $('#more').setAttribute('aria-expanded', open);
  if (open) side.querySelector('a').focus({ preventScroll: true });
  else $('#more').focus({ preventScroll: true });
  return true;
}

/* A sheet over a phone's page: the page behind it waits, and a tap outside shuts it. `shut` is a page's own way to
   shut what it opened; without it the page is free again. On a computer it opens beside the page, which stays live. */
let shut = null;
function over(way) {
  shut = way || null;
  hold();
}
function hold() {
  const held = !!shut && PHONE.matches, waits = held || $('#side').classList.contains('open');
  $('#main').inert = waits;
  $('#tabs').inert = held;                 // the sheet lies over them
  $('#scrim').hidden = !waits;
}

function drawMenu() {
  for (const e of document.querySelectorAll('[data-page]')) {
    const here = e.dataset.page === current.id;
    if (e.tagName === 'A') { if (here) e.setAttribute('aria-current', 'page'); else e.removeAttribute('aria-current'); }
    e.classList.toggle('on', here);
  }
  $('#more').classList.toggle('on', !Pages.tabs().includes(current.id));
}

/* the count beside a page's name: what waits there. 0 or nothing known hides it */
function badge(id, n) {
  for (const b of document.querySelectorAll(`a[data-page=${id}] b`)) {
    b.textContent = n || 0;
    b.hidden = !n;
  }
}

const status = text => $('#run').replaceChildren(el('strong', '', text));

/* never let an old or empty page pass for a good one: say what failed. No text takes it away */
function stale(text) {
  $('#stale').textContent = text || '';
  $('#stale').hidden = !text;
}

/* The headline: one true sentence. Said again only when it changed, or a screen reader repeats it every minute. */
function headline(text, sub) {
  if ($('h1').textContent !== text) $('h1').textContent = text;
  $('#sub').textContent = sub || '';
}

/* ---------- where am I ---------- */

/* a new address; the place on the page that is left is kept with it, for Back */
function push(address) {
  history.replaceState({ y: scrollY }, '');
  history.pushState(null, '', address);
}

function go(id) {
  const to = new URL(Pages.href(id), location.href);
  if (to.href !== location.href) push(to);
  arrivals++;
  arrive();
  scrollTo(0, 0);
  $('h1').focus({ preventScroll: true });
}

const title = text => { document.title = 'Harness · ' + text; };

let arrivals = 0;
async function back(e) {
  const mine = ++arrivals;
  await arrive();
  if (mine === arrivals && e.state && e.state.y) scrollTo(0, e.state.y);     // once the page is tall again
}

/* "busy" until the page has read what it shows, or has said that it could not. `done` is the promise of that */
let readings = 0;
function reading(done) {
  const mine = ++readings;
  $('#page').setAttribute('aria-busy', true);
  return Promise.resolve(done).finally(() => { if (mine === readings) $('#page').setAttribute('aria-busy', false); });
}

const arrive = () => reading(enter());

function enter() {
  const next = Pages.at(location.pathname) || Pages.list[0];
  sheet(false);
  if (current && current !== next) {
    if (own().close) own().close();
    tip(null);
    stale();
    filters.hide();
    $('#page').textContent = '';
    over();
    for (const e of document.querySelectorAll('header [data-own],#detail')) e.hidden = true;
  }
  current = next;
  title(current.name);
  $('h1').classList.toggle('bare', !current.ready);     // no filters below to hold still
  drawMenu();
  if (!current.ready) notBuilt();
  if (current !== Pages.list[0]) pulse();
  return own().open && own().open();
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
  let got = null;
  try {
    const reply = await fetch('night.json', { cache: 'no-store' });
    if (reply.ok) got = await reply.json();
  } catch (error) { /* said below */ }
  if (current !== from) return;            // the page since opened says it itself
  badge('tonight', got && got.tonight_asks);
  status(got ? Logic.view(got).runLine : 'The log could not be read.');
}

const tick = () => {
  if (own().tick) own().tick();
  if (current && current !== Pages.list[0]) pulse();
};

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
  $('#scrim').onclick = () => { if (!sheet(false) && shut) shut(); };
  PHONE.addEventListener('change', () => { sheet(false); hold(); });
  addEventListener('popstate', back);
  // a click anywhere else shuts an open menu
  document.addEventListener('click', e => { if (!e.target.closest('.facet')) filters.closeMenus(); });
  document.addEventListener('keydown', e => {
    if (e.key === 'Escape') {
      const menu = filters.closeMenus();
      if (menu) { menu.focus(); return; }
      if (sheet(false)) return;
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
  const ready = document.fonts.load('500 14px F').catch(() => {});
  // the page first, then the glass behind it: drawing the glass can take a second without a graphics chip
  ready.then(arrive).then(() => requestAnimationFrame(() => setTimeout(glass, 0)));
}

root.Shell = { page: (id, does) => { pages[id] = does; }, go, push, over, reading, filters, title, headline, badge, status, stale };
document.addEventListener('DOMContentLoaded', start);
})(this);
