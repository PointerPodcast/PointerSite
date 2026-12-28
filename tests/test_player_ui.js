// Run with: node --test tests/test_*.js
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

/* Just enough of a page for ui.js to load and open the full-screen player. */
function element(children = {}) {
  return {
    hidden: true, dataset: {}, style: { setProperty() {} }, classList: { add() {}, remove() {}, toggle() {} },
    querySelector: s => children[s] || null,
    querySelectorAll: s => children[s] ? [children[s]] : [],
    getAttribute: () => null, setAttribute() {}, addEventListener() {}, contains: () => false,
    focus() {}, closest: () => null
  };
}

test('the full-screen player describes the cover of the episode it shows', () => {
  const art = element();
  const overlay = element({
    '[data-pp="art"]': art, '.pp-overlay__art': art,
    '[data-pp-action="tab-player"]': element(), '[data-pp-action="tab-tx"]': element(),
    '[data-pp-action="overlay-close"]': element()
  });
  const found = { '.pp-overlay': overlay, '.pp-mini': element(), '.pp-panel': element(), '.main-container': element() };
  const listeners = {};
  const context = {
    document: {
      documentElement: element(), querySelector: s => found[s] || null, querySelectorAll: () => [],
      addEventListener: (type, fn) => { listeners[type] = fn; }
    },
    window: { matchMedia: () => ({ matches: false }), addEventListener() {} },
    history: { state: null, pushState() {}, replaceState() {} },
    queueMicrotask,
    PP: { state: { current: null }, on() {} }
  };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../static/player/ui.js'), 'utf8'), context);

  const card = element();
  card.dataset = { ppScope: 'card', url: '/p/uno/', title: 'Pointer[1]: Uno', art: '/artworks/pp1.png' };
  const button = element();
  button.dataset = { ppAction: 'overlay' };
  button.closest = s => s === '[data-pp-action]' ? button : s === '[data-pp-scope]' ? card : null;
  context.PP.timeOf = context.PP.durationOf = () => 0;
  listeners.click({ target: button });

  assert.strictEqual(art.src, '/artworks/pp1.png');
  assert.strictEqual(art.alt, 'Copertina della puntata Pointer[1]: Uno');
});

test('each list card plays its own episode and says which one is playing', () => {
  const make = (url, title) => {
    const button = element();
    button.textContent = '';
    button.attributes = {};
    button.setAttribute = (name, value) => { button.attributes[name] = value; };
    const card = element({ '[data-pp-action="toggle"]': button, '[data-pp="listen"]': button });
    card.hidden = false;
    card.dataset = { ppScope: 'list', url, title, src: url + 'a.mp3' };
    button.dataset = { ppAction: 'toggle' };
    button.closest = s => s === '[data-pp-action]' ? button : s === '[data-pp-scope]' ? card : null;
    return { card, button };
  };
  const uno = make('/p/uno/', 'Uno'), due = make('/p/due/', 'Due');
  const found = { '.pp-overlay': element(), '.pp-mini': element(), '.pp-panel': element() };
  const listeners = {}, played = [], refreshed = [];
  let playing = null, onPlayer;
  const context = {
    document: {
      documentElement: element(), querySelector: s => found[s] || null,
      querySelectorAll: s => s.includes('data-pp-scope') ? [uno.card, due.card] : [],
      addEventListener: (type, fn) => { listeners[type] = fn; }
    },
    window: { matchMedia: () => ({ matches: false }), addEventListener() {} },
    history: { state: null }, queueMicrotask,
    PPLib: { format: String },
    PP: {
      state: { current: null }, audio: { readyState: 4 }, on: fn => { onPlayer = fn; },
      timeOf: () => 0, durationOf: () => 0, refresh: ep => refreshed.push(ep.url),
      playing: ep => ep.url === playing, isCurrent: ep => ep.url === playing,
      toggle: ep => { played.push(ep.src); playing = ep.url; onPlayer('play'); }
    }
  };
  vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../static/player/ui.js'), 'utf8'), context);
  assert.deepStrictEqual(refreshed, ['/p/uno/', '/p/due/']);

  listeners.click({ target: due.button });
  assert.deepStrictEqual(played, ['/p/due/a.mp3']);
  assert.strictEqual(due.button.textContent, 'Pausa');
  assert.strictEqual(due.button.attributes['aria-label'], 'Pausa “Due”');
  assert.strictEqual(uno.button.textContent, '▶\uFE0E Ascolta');
  assert.strictEqual(uno.button.attributes['aria-label'], 'Ascolta “Uno”');
});
