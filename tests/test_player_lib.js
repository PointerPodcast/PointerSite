// Run with: node --test tests/test_*.js
const test = require('node:test');
const assert = require('node:assert');
const lib = require('../static/player/lib.js');

test('format shows minutes and seconds, adding hours when needed', () => {
  assert.strictEqual(lib.format(0), '0:00');
  assert.strictEqual(lib.format(65.9), '1:05');
  assert.strictEqual(lib.format(3711), '1:01:51');
  assert.strictEqual(lib.format(-3), '0:00');
  assert.strictEqual(lib.format(NaN), '0:00');
});

test('parseDuration reads the front matter duration', () => {
  assert.strictEqual(lib.parseDuration('01:01:51'), 3711);
  assert.strictEqual(lib.parseDuration('45:10'), 2710);
  assert.strictEqual(lib.parseDuration(''), 0);
  assert.strictEqual(lib.parseDuration(undefined), 0);
});

test('readStore returns the saved player state', () => {
  const current = { url: '/p/a/', src: 'https://example.org/a.mp3', title: 'A' };
  const saved = JSON.stringify({ current, positions: { '/p/a/': 12.5 }, rate: 1.5 });
  assert.deepStrictEqual(lib.readStore(saved), { current, positions: { '/p/a/': 12.5 }, rate: 1.5 });
});

test('readStore ignores a missing or damaged state', () => {
  const empty = { current: null, positions: {}, rate: 1 };
  assert.deepStrictEqual(lib.readStore(null), empty);
  assert.deepStrictEqual(lib.readStore('{oops'), empty);
  assert.deepStrictEqual(lib.readStore('null'), empty);
  assert.deepStrictEqual(
    lib.readStore(JSON.stringify({ current: { url: 5 }, positions: { a: 'x', b: -1 }, rate: 7 })),
    empty);
});
