/* The app's pages: the one list that the menu, the phone's bar, the addresses and the titles are made
   from. A page is in the menu as a link only when `ready` is true; the others are named as not built. `wait` is what stands
   there until its first answer is drawn, from the first moment on (ui/packs.py). One with
   `nights` can show a single night, and is reached with the night chosen on the page before it.
   Its address is its id, always relative: behind code-server the app lives at /proxy/<port>/.
   server.py answers the same ids (tests/test_ui_shell.py holds the two together). */
(function (root) {
  'use strict';

  const list = [
    { id: 'tonight', name: 'Tonight', wait: 'Reading the night…', ready: true, nights: true, question: 'What happened last night, and what needs me?',
      icon: 'M20 14.5A8 8 0 1 1 10 4a6.5 6.5 0 0 0 10 10.5z' },
    { id: 'sessions', name: 'Sessions', wait: 'Reading the sessions…', ready: true, nights: true, question: 'What did this session do, and why was it big?',
      icon: 'M4 6h10M4 12h16M9 18h11' },
    { id: 'cost', name: 'Cost', wait: 'Adding up the tokens…', ready: true, question: 'Where do the tokens go?', icon: 'M5 20V11M12 20V4M19 20V8' },
    { id: 'decisions', name: 'Decisions', wait: 'Reading the decisions…', ready: true, nights: true, question: 'What was decided for me, and what waits?',
      icon: 'M4 5h16v11h-8l-4 4v-4H4z' },
    { id: 'trends', name: 'Trends', wait: 'Comparing the weeks…', ready: true, question: 'Is it getting better?', icon: 'M3 17l6-6 4 4 8-9' },
    { id: 'points', name: 'Points', wait: 'Comparing the sizes…', ready: true, question: 'Do our points mean anything?', icon: 'M5 19h.01M10 19v-3M15 19v-6M20 19V6' },
    { id: 'estimate', name: 'Estimate', wait: 'Working it out…', ready: true, question: 'What will this take?', icon: 'M4 12h16M4 8v8M20 8v8M12 9v6' },
    { id: 'models', name: 'Models', wait: 'Comparing the models…', ready: true, question: 'Which model for which job?', icon: 'M12 4v16M8 20h8M5 7h14M5 7l-2.5 7h5zM19 7l-2.5 7h5z' },
    { id: 'record', name: 'Record', wait: 'Comparing the estimates…', ready: true, question: 'Can I trust the estimate?', icon: 'M20.5 10.5A9 9 0 1 1 13.5 3.1M16 12a4 4 0 1 1-4-4M12 12l8-8M17 4v3h3' },
    { id: 'tasks', name: 'Tasks', wait: 'Reading the plan…', ready: true, question: 'What comes next?', icon: 'M4 7l2 2 3-4M4 17l2 2 3-4M13 7h7M13 17h7' },
    { id: 'proof', name: 'Proof', wait: 'Reading the receipts…', ready: true, question: 'Can I trust this change?',
      icon: 'M12 3l8 3v6c0 4.5-3.2 7.7-8 9-4.8-1.3-8-4.5-8-9V6zM8.5 12l2.5 2.5 4.5-5' },
    { id: 'health', name: 'Health', wait: 'Reading the machine’s logs…', ready: true, question: 'Is the machine all right?', icon: 'M3 12h4l3-7 4 14 3-7h4' },
    { id: 'alerts', name: 'Alerts', wait: 'Reading what broke…', ready: true, question: 'What broke, and is it fixed?',
      icon: 'M6 17V11a6 6 0 0 1 12 0v6l2 1H4zM10 21h4' },
    { id: 'rules', name: 'Rules', wait: 'Reading the rules…', ready: true, question: 'What is it allowed to do?', icon: 'M4 8h9M19 8h1M16 5v6M4 16h1M11 16h9M8 13v6' },
  ];
  const TABS = 4;            // what fits beside "All pages" on the narrowest phone

  const find = id => list.find(p => p.id === id) || null;

  /* The page of an address: its last part, whatever stands before it. */
  function at(pathname) {
    const last = pathname.slice(pathname.lastIndexOf('/') + 1);
    return last === '' || last === 'index.html' ? list[0] : find(last);
  }

  const href = (id, night) => (id === list[0].id ? './' : id) + (night && find(id).nights ? '?night=' + night : '');

  /* The pages in a phone's bar: the first ones that work. */
  const tabs = (pages = list) => pages.filter(p => p.ready).slice(0, TABS).map(p => p.id);

  const api = { list, find, at, href, tabs };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.Pages = api;
})(this);
