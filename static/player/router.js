/* In-site navigation: fetch the next page and swap its content, so the <audio> element survives.
   Anything unexpected falls back to a normal page load.
   Plausible and Umami count a page view on pushState and popstate, so each navigation changes the URL once. */
(function () {
  'use strict';
  const TIMEOUT = 15000;
  const HEAD = 'meta[name="description"], meta[property^="og:"], meta[property^="article:"], ' +
    'meta[name^="twitter:"], link[rel="canonical"], link[rel="alternate"], link[rel="prev"], link[rel="next"]';
  const scrolls = new Map();
  const libraries = new Set(Array.from(document.scripts, s => s.src).filter(Boolean));
  let entry = (history.state && history.state.ppId) || 'start'; // of the current URL
  let shown = entry;                                           // of the content on screen
  let path = location.pathname;
  let request = 0;
  let pushed = false;
  let listeners = [];                  // added by page scripts, removed before the next page
  let swapping = Promise.resolve();    // one swap at a time

  history.replaceState(Object.assign({}, history.state, { ppId: entry }), '');

  /* The theme starts its own scripts on "load": swapping before that would run them twice. */
  const ready = new Promise(resolve => {
    if (document.readyState === 'complete') resolve();
    else window.addEventListener('load', () => setTimeout(resolve, 0));
  });
  const canSwap = () => document.readyState === 'complete' || PP.playing(PP.state.current);

  /* ---------- page scripts ---------- */

  /* Runs `task` noting what it attaches to window, document or a media query, so that it can be undone.
     "load" and "DOMContentLoaded" will not fire again: those handlers are called right after. */
  async function tracked(task) {
    const targets = [window, document, window.MediaQueryList && window.MediaQueryList.prototype].filter(Boolean);
    const own = targets.map(t => Object.getOwnPropertyDescriptor(t, 'addEventListener'));
    const waiting = [];
    targets.forEach(target => {
      const add = target.addEventListener;
      target.addEventListener = function (type, fn, options) {
        if (type === 'load' || type === 'DOMContentLoaded') { waiting.push([this || window, type, fn]); return; }
        add.call(this || window, type, fn, options);
        listeners.push([this || window, type, fn, options]);
      };
    });
    try {
      await task();
      while (waiting.length) {
        const [target, type, fn] = waiting.shift();
        try { (fn.handleEvent || fn).call(target, new Event(type)); } catch (e) { console.error(e); }
        await new Promise(resolve => setTimeout(resolve, 0)); // the theme defers its set-up once more
      }
    } finally {
      targets.forEach((target, i) => {
        if (own[i]) Object.defineProperty(target, 'addEventListener', own[i]);
        else delete target.addEventListener;
      });
    }
  }

  function runScript(old) {
    const script = document.createElement('script');
    for (const attr of old.attributes) script.setAttribute(attr.name, attr.value);
    const src = old.getAttribute('src');
    if (!src) {
      /* A block keeps let/const from colliding when the same inline script runs twice. */
      const plain = !old.type || /javascript/.test(old.type);
      script.textContent = plain ? '{\n' + old.textContent + '\n}' : old.textContent;
      return tracked(() => old.replaceWith(script));
    }
    const absolute = new URL(src, location.href);
    const library = absolute.origin !== location.origin;
    if (library) { // libraries load once, and keep whatever they set up
      if (libraries.has(absolute.href)) return Promise.resolve();
      libraries.add(absolute.href);
    }
    script.async = false;
    const load = () => new Promise(resolve => {
      script.onload = resolve;
      script.onerror = () => { libraries.delete(absolute.href); resolve(); };
      old.replaceWith(script);
    });
    return library ? load() : tracked(load);
  }

  /* ---------- swapping ---------- */

  function swapHead(doc) {
    document.title = doc.title;
    document.head.querySelectorAll(HEAD).forEach(node => node.remove());
    doc.head.querySelectorAll(HEAD).forEach(node => document.head.appendChild(document.importNode(node, true)));
  }

  async function swap(doc) {
    listeners.forEach(([target, type, fn, options]) => target.removeEventListener(type, fn, options));
    listeners = [];
    swapHead(doc);
    document.body.className = doc.body.className;
    const container = document.querySelector('.main-container');
    const next = doc.querySelector('.main-container');
    container.className = next.className;
    /* Content and sidebars; the player lives outside the container. */
    container.replaceChildren(...Array.from(next.childNodes, node => document.importNode(node, true)));

    for (const script of Array.from(container.querySelectorAll('script'))) await runScript(script);
    /* Theme behaviour (menu, dark mode toggle, gallery, tiles): the nodes above are all new. */
    await tracked(() => { try { if (window.Stack) window.Stack.init(); } catch (e) { console.error(e); } });
    if (window.DISQUS && document.getElementById('disqus_thread')) {
      window.DISQUS.reset({ reload: true, config: window.disqus_config });
    }
  }

  /* ---------- navigating ---------- */

  /* The focused link went away with the old page: move focus to the new content, as a page load would,
     so that screen readers announce it. Focus on a player control that is still there stays put. */
  function focusContent() {
    const active = document.activeElement;
    if (active && active !== document.body && active.getClientRects().length) return;
    const main = document.querySelector('.main-container main.main');
    main.tabIndex = -1;
    main.focus({ preventScroll: true });
  }

  async function fetchPage(url) {
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), TIMEOUT);
    try {
      const response = await fetch(url.href, { headers: { Accept: 'text/html' }, signal: controller.signal });
      if (!response.ok || !(response.headers.get('content-type') || '').includes('text/html')) return null;
      const doc = new DOMParser().parseFromString(await response.text(), 'text/html');
      return { doc, url: new URL(response.url || url.href) };
    } finally {
      clearTimeout(timer);
    }
  }

  /* Follows the redirect pages Hugo writes for aliases. Null if the result cannot be swapped in. */
  async function getPage(url) {
    let page = await fetchPage(url);
    const refresh = page && page.doc.querySelector('meta[http-equiv="refresh" i]');
    if (refresh) {
      const target = PPLib.pageURL((refresh.content.split(/url=/i)[1] || '').trim(), page.url.href);
      page = target && await fetchPage(target);
    }
    if (!page || !page.doc.querySelector('.main-container main.main')) return null;
    page.url.hash = url.hash;
    return page;
  }

  async function navigate(url, { push = true } = {}) {
    const id = ++request;
    const hardLoad = () => push ? location.assign(url.href) : location.reload();
    scrolls.set(shown, window.scrollY);
    if (!push) {
      entry = history.state && history.state.ppId;
      path = location.pathname;
    }
    document.documentElement.classList.add('pp-loading');
    try {
      await window.PPUI.closeLayers();
      const page = await getPage(url);
      await ready;
      await swapping;
      await window.PPUI.closeLayers(); // one may have been opened while loading
      if (id !== request) return;      // a newer navigation took over
      if (!page) return hardLoad();

      if (push) {
        history.scrollRestoration = 'manual';
        pushed = true;
        entry = 'e' + Date.now().toString(36) + id;
        if (page.url.href === location.href) history.replaceState({ ppId: entry }, '', page.url.href);
        else history.pushState({ ppId: entry }, '', page.url.href);
        path = location.pathname;
      }
      swapping = swap(page.doc);
      shown = entry;
      await swapping;
      if (id !== request) return;

      const anchor = url.hash && document.getElementById(decodeURIComponent(url.hash.slice(1)));
      const saved = push ? undefined : scrolls.get(entry);
      if (saved !== undefined) window.scrollTo(0, saved);
      else if (anchor) anchor.scrollIntoView();
      else window.scrollTo(0, 0);
      window.PPUI.showPage();
      if (push) focusContent();
    } catch (error) {
      console.error(error);
      swapping = Promise.resolve();
      if (id === request) hardLoad();
    } finally {
      if (id === request) document.documentElement.classList.remove('pp-loading');
    }
  }

  document.addEventListener('click', e => {
    const link = e.target.closest && e.target.closest('a[href]');
    if (!link || !canSwap()) return;
    const url = PPLib.clickURL(e, {
      href: link.getAttribute('href'),
      target: link.getAttribute('target'),
      download: link.hasAttribute('download')
    }, location.href);
    if (!url) return;
    e.preventDefault();
    navigate(url);
  });

  /* GET forms (the search box) would otherwise reload the page and stop the audio. */
  document.addEventListener('submit', e => {
    const form = e.target;
    const target = form.getAttribute('target');
    if (e.defaultPrevented || (form.getAttribute('method') || 'get').toLowerCase() !== 'get') return;
    if ((target && target !== '_self') || !canSwap()) return;
    const url = PPLib.pageURL(form.getAttribute('action') || location.pathname, location.href);
    if (!url) return;
    e.preventDefault();
    url.search = new URLSearchParams(new FormData(form)).toString();
    navigate(url);
  });

  window.addEventListener('popstate', () => {
    if (location.pathname === path) return; // an anchor, a search query or a closed layer
    navigate(new URL(location.href), { push: false });
  });

  /* A reload or a later visit gets the browser's own scroll restoration back. */
  window.addEventListener('pagehide', () => { history.scrollRestoration = 'auto'; });
  window.addEventListener('pageshow', e => { if (e.persisted && pushed) history.scrollRestoration = 'manual'; });
})();
