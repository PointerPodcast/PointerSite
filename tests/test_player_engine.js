// The player engine, run against a minimal fake page. Run with: node --test tests/test_*.js
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

const source = fs.readFileSync(path.join(__dirname, '../static/player/player.js'), 'utf8');
const episode = { url: '/p/a/', src: 'https://example.org/a.mp3', title: 'A', art: '/a.png', duration: '10:00' };

function start() {
  const handlers = {};
  const on = (type, fn) => (handlers[type] = handlers[type] || []).push(fn);
  const fire = type => (handlers[type] || []).forEach(fn => fn());
  const storage = new Map();
  const audio = {
    paused: true, ended: false, readyState: 0, currentTime: 0, duration: NaN, attributes: {},
    addEventListener: on,
    getAttribute(name) { return this.attributes[name] || null; },
    removeAttribute(name) { delete this.attributes[name]; },
    set src(value) { this.attributes.src = value; },
    load() {},
    play() { this.paused = false; return Promise.resolve(); },
    pause() { if (!this.paused) { this.paused = true; fire('pause'); } }
  };
  const window = { addEventListener: on };
  vm.runInNewContext(source, {
    window,
    document: { getElementById: () => audio },
    navigator: {},
    localStorage: { getItem: k => storage.get(k) || null, setItem: (k, v) => storage.set(k, v) },
    PPLib: require('../static/player/lib.js')
  });
  return { PP: window.PP, audio, fire, storage };
}

test('after a loading error the next press retries', () => {
  const { PP, audio, fire } = start();
  PP.toggle(episode);
  fire('error'); // Safari and Firefox leave paused === false here
  assert.strictEqual(audio.paused, true);
  PP.toggle(episode);
  assert.strictEqual(audio.paused, false);
  assert.strictEqual(PP.state.error, false);
});

test('closing a tab that is not playing leaves the saved state alone', () => {
  const { PP, fire, storage } = start();
  PP.play(episode);
  PP.audio.pause();
  storage.set('pp-player-v1', 'saved by another tab');
  fire('pagehide');
  assert.strictEqual(storage.get('pp-player-v1'), 'saved by another tab');
  PP.play(episode);
  fire('pagehide');
  assert.notStrictEqual(storage.get('pp-player-v1'), 'saved by another tab');
});
