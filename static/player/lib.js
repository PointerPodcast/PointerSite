/* Pure logic shared by the player scripts: window.PPLib in the page, a module in the tests. */
(function () {
  'use strict';
  const RATES = [1, 1.25, 1.5, 2];

  function format(seconds) {
    seconds = Math.max(0, Math.floor(seconds || 0));
    const h = Math.floor(seconds / 3600), m = Math.floor(seconds / 60) % 60;
    const s = String(seconds % 60).padStart(2, '0');
    return h ? h + ':' + String(m).padStart(2, '0') + ':' + s : m + ':' + s;
  }

  function parseDuration(value) {
    if (!value) return 0;
    return String(value).split(':').reduce((total, part) => total * 60 + (parseFloat(part) || 0), 0);
  }

  /* The state saved in localStorage; anything missing or damaged falls back to the default. */
  function readStore(json) {
    let saved = null;
    try { saved = JSON.parse(json); } catch (e) {}
    saved = saved || {};
    const current = saved.current;
    const valid = current && ['url', 'src', 'title'].every(key => typeof current[key] === 'string');
    const positions = {};
    Object.entries(saved.positions || {}).forEach(([url, t]) => {
      if (Number.isFinite(t) && t >= 0) positions[url] = t;
    });
    return { current: valid ? current : null, positions, rate: RATES.includes(saved.rate) ? saved.rate : 1 };
  }

  /* Lower case, without accents or curly apostrophes: what a search compares. */
  const fold = s => s.normalize('NFD').replace(/\p{M}/gu, '').replace(/[’‘]/g, "'").toLowerCase();

  /* One folded string for the whole episode, with a map back to (line, character),
     so a phrase that runs across two lines is still found. */
  function buildIndex(segments) {
    let text = '';
    const seg = [], from = [], to = [];
    segments.forEach((s, i) => {
      if (i) { text += ' '; seg.push(-1); from.push(0); to.push(0); }
      let offset = 0;
      for (const ch of s.text) {
        const f = fold(ch);
        if (!f && offset) to[to.length - 1] = offset + ch.length; // an accent stays with its letter
        for (let k = 0; k < f.length; k++) { seg.push(i); from.push(offset); to.push(offset + ch.length); }
        text += f;
        offset += ch.length;
      }
    });
    return { text, seg, from, to };
  }

  /* Each match is a list of {line, from, to}: more than one entry when it spans lines. */
  function findMatches(index, query) {
    const needle = fold(query).replace(/\s+/g, ' ').trim();
    const matches = [];
    if (!needle) return matches;
    for (let at = index.text.indexOf(needle); at !== -1; at = index.text.indexOf(needle, at + needle.length)) {
      const parts = [];
      let part = null;
      for (let k = at; k < at + needle.length; k++) {
        const line = index.seg[k];
        if (line < 0) { part = null; continue; }
        if (!part) parts.push(part = { line, from: index.from[k], to: index.to[k] });
        else part.to = index.to[k];
      }
      matches.push(parts);
    }
    return matches;
  }

  /* Index of the last line that has started at time t; -1 before the first one. */
  function lineAt(segments, t) {
    let lo = 0, hi = segments.length - 1, found = -1;
    while (lo <= hi) {
      const mid = (lo + hi) >> 1;
      if (segments[mid].start <= t + 0.05) { found = mid; lo = mid + 1; } else hi = mid - 1;
    }
    return found;
  }

  /* The page a link leads to, if it can be shown without leaving this document; null otherwise. */
  function pageURL(href, base) {
    if (!href || href.startsWith('#')) return null;
    let url, here;
    try { here = new URL(base); url = new URL(href, here); } catch (e) { return null; }
    if (!/^https?:$/.test(url.protocol) || url.origin !== here.origin) return null;
    const extension = url.pathname.match(/\.([a-z0-9]{1,5})$/i);
    if (extension && extension[1].toLowerCase() !== 'html') return null; // feeds, images, files
    if (url.hash && url.pathname === here.pathname && url.search === here.search) return null;
    return url;
  }

  /* The same for a click: modified clicks, new tabs and downloads stay with the browser. */
  function clickURL(click, link, base) {
    if (click.defaultPrevented || click.button !== 0 ||
      click.metaKey || click.ctrlKey || click.shiftKey || click.altKey) return null;
    if (link.download || (link.target && link.target !== '_self')) return null;
    return pageURL(link.href, base);
  }

  const lib = { RATES, format, parseDuration, readStore, fold, buildIndex, findMatches, lineAt, pageURL, clickURL };
  if (typeof module === 'object' && module.exports) module.exports = lib;
  else window.PPLib = lib;
})();
