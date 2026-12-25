/* What lets the app open with no connection: the phone keeps the app's own files, and nothing else.
   Never the log: `night.json` and every other reading always comes from the machine, so nothing private stays on
   the phone, outside the login. tests/test_ui_phone_app.py holds this list and the server's together.

   The network always comes first; the kept copy is used only when there is no answer. The copy is changed as a
   whole, when every file of one version has arrived, so old and new files are never mixed. */
'use strict';
const APP = ['./', 'page.css', 'logic.js', 'pages.js', 'parts.js', 'glass.js', 'shell.js', 'tonight.js',
  'sessionlogic.js', 'sessions.js', 'costlogic.js', 'cost.js', 'decisionlogic.js', 'decisions.js', 'trendlogic.js', 'trends.js',
  'tasklogic.js', 'tasks.js', 'prooflogic.js', 'proof.js', 'healthlogic.js', 'health.js', 'alertlogic.js', 'alerts.js', 'rulelogic.js', 'rules.js', 'pointlogic.js', 'points.js', 'estimatelogic.js', 'estimate.js', 'modellogic.js', 'models.js', 'recordlogic.js', 'record.js', 'customer', 'customer.css', 'journey.js', 'customer.js', 'app.webmanifest',
  'icon-180.png', 'icon-192.png', 'icon-512.png', 'icon-512-full.png', 'outfit.woff2'];
const KEPT = 'harness-app';
const address = name => new URL(name, registration.scope).href;
const versionOf = reply => reply && reply.headers.get('X-Harness-App');

/* A login page answers 200 too: only an answer that names the app's version is the app's. */
async function keep() {
  const all = [];
  let version = null;
  // one after another, each read whole: the server answers one at a time, and an answer left unread would hold it
  for (const name of APP) {
    const reply = await fetch(address(name), { cache: 'no-store' });
    version = version || versionOf(reply);
    if (!version || versionOf(reply) !== version) return;
    if (reply.ok) all.push([name, new Response(await reply.arrayBuffer(), { headers: reply.headers })]);
    else if (name !== 'outfit.woff2') return;                 // the page does without the font
  }
  const box = await caches.open(KEPT);
  await Promise.all(all.map(([name, reply]) => box.put(address(name), reply)));
}

/* every address of the harness's own pages is one page; the customer's screens are another */
const pageOf = url => address(new URL(url).pathname.endsWith('/customer') ? 'customer' : './');
const kept = async request => (await caches.open(KEPT)).match(request.mode === 'navigate' ? pageOf(request.url) : request.url);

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
  const app = request.mode === 'navigate' || APP.some(name => name !== './' && address(name) === request.url);
  if (request.method === 'GET' && app) event.respondWith(answer(event));
});
