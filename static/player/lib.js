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

  const lib = { RATES, format, parseDuration, readStore };
  if (typeof module === 'object' && module.exports) module.exports = lib;
  else window.PPLib = lib;
})();
