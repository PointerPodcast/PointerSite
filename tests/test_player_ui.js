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
