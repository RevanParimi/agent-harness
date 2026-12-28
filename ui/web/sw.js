/* What lets the app open with no connection: the phone keeps the app's own files, and nothing else.
   Never the log: `night.json` and every other reading always comes from the machine, so nothing private stays on
   the phone, outside the login. tests/test_ui_phone_app.py holds this list and the server's together.

   The network always comes first; the kept copy is used only when there is no answer. The copy is changed as a
   whole, when every file of one version has arrived, so old and new files are never mixed. */
'use strict';
// all scripts in the two pieces of the first page (ui/packs.py). Its first piece stands in for any other page's; the page then asks for the second one that
// belongs to it, as the first says whose it is. Another page's second piece has no stand-in: a script would be missing, and the page would wait for good
const APP = ['./', 'page.css', 'app.js?page=tonight', 'app.js?but=tonight', 'customer', 'customer.css', 'app.js?page=customer', 'app.webmanifest',
  'icon-180.png', 'icon-192.png', 'icon-512.png', 'icon-512-full.png', 'outfit.woff2'];
const KEPT = 'harness-app';
const address = name => new URL(name, registration.scope).href;
const versionOf = reply => reply && reply.headers.get('X-Harness-App');

/* A login page answers 200 too: only an answer that names the app's version is the app's. */
async function keep() {
  const all = [];
  let version = null;
  // one after another, each read whole: beside what the page itself asks for, this never takes more than one of the few answers the server gives at once
  for (const name of APP) {
    const reply = await fetch(address(name), { cache: 'no-store' });
    version = version || versionOf(reply);
    if (!version || versionOf(reply) !== version) return;
    const headers = new Headers(reply.headers);
    for (const gone of ['Content-Encoding', 'Content-Length']) headers.delete(gone);          // it is kept unpacked
    if (reply.ok) all.push([name, new Response(await reply.arrayBuffer(), { headers })]);
    else if (name !== 'outfit.woff2') return;                 // the page does without the font
  }
  const box = await caches.open(KEPT);
  await Promise.all(all.map(([name, reply]) => box.put(address(name), reply)));
}

/* every address of the harness's own pages is one page; the customer's screens are another */
const pageOf = url => address(new URL(url).pathname.endsWith('/customer') ? 'customer' : './');
const standIn = url => url.replace(/&again=\d+$/, '').replace(/(\/app\.js\?page=)(?!customer$)\w+$/, '$1tonight');
const kept = async request => (await caches.open(KEPT)).match(request.mode === 'navigate' ? pageOf(request.url) : standIn(request.url));

async function answer(event) {
  const { request } = event;
  let reply = null;
  try { reply = await fetch(request); } catch (error) { /* no connection */ }
  if (reply && reply.status < 500) {
    if (request.mode === 'navigate' && versionOf(reply) && versionOf(reply) !== versionOf(await kept(request))) {
      event.waitUntil(keep().catch(() => {}));
    }
    return reply;
  }
  return await kept(request) || reply || Response.error();
}

addEventListener('install', event => { skipWaiting(); event.waitUntil(keep()); });
addEventListener('fetch', event => {
  const { request } = event;
  const app = request.mode === 'navigate' || APP.some(name => name !== './' && address(name) === standIn(request.url));
  if (request.method === 'GET' && app) event.respondWith(answer(event));
});
