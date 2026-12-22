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

const lines = (...texts) => texts.map((text, i) => ({ start: i * 5, text }));
const find = (segments, query) => lib.findMatches(lib.buildIndex(segments), query);

test('fold ignores case, accents and curly apostrophes', () => {
  assert.strictEqual(lib.fold('Perché l’IA È così'), "perche l'ia e cosi");
});

test('search ignores accents and case, and returns positions in the original text', () => {
  assert.deepStrictEqual(find(lines('Ecco perché no', 'PERCHE sì'), 'perche'), [
    [{ line: 0, from: 5, to: 11 }],
    [{ line: 1, from: 0, to: 6 }]
  ]);
});

test('search finds a phrase that runs across two lines', () => {
  assert.deepStrictEqual(find(lines('ciao a', 'tutti voi'), '  a   tutti '), [
    [{ line: 0, from: 5, to: 6 }, { line: 1, from: 0, to: 5 }]
  ]);
});

test('search keeps a separate accent mark with its letter', () => {
  assert.deepStrictEqual(find(lines('cafe\u0301 ok'), 'cafe'), [[{ line: 0, from: 0, to: 5 }]]);
});

test('an empty search, or one that is not there, finds nothing', () => {
  assert.deepStrictEqual(find(lines('ciao'), '   '), []);
  assert.deepStrictEqual(find(lines('ciao'), 'xyz'), []);
});

test('lineAt returns the line being spoken', () => {
  const segments = [{ start: 1 }, { start: 5 }, { start: 9 }];
  assert.strictEqual(lib.lineAt(segments, 0), -1);
  assert.strictEqual(lib.lineAt(segments, 1), 0);
  assert.strictEqual(lib.lineAt(segments, 4.9), 0);
  assert.strictEqual(lib.lineAt(segments, 4.96), 1); // seeking can land just before
  assert.strictEqual(lib.lineAt(segments, 100), 2);
});

const here = 'https://example.org/p/uno/?x=1';
const page = href => { const url = lib.pageURL(href, here); return url && url.href; };

test('pageURL accepts pages of the same site', () => {
  assert.strictEqual(page('/p/due/'), 'https://example.org/p/due/');
  assert.strictEqual(page('https://example.org/guests/nome'), 'https://example.org/guests/nome');
  assert.strictEqual(page('../due/#note'), 'https://example.org/p/due/#note');
  assert.strictEqual(page('/vecchio.html'), 'https://example.org/vecchio.html');
  assert.strictEqual(page('/p/versione-2.0/'), 'https://example.org/p/versione-2.0/');
});

test('pageURL leaves other sites, schemes, feeds, files and anchors to the browser', () => {
  ['https://other.example/p/due/', 'http://example.org/p/due/', 'mailto:a@example.org', 'javascript:void(0)',
    '/index.xml', '/search/index.json', '/img/logo.PNG', '/episodio.mp3', '#note', '', null,
    '/p/uno/?x=1#note', 'https://exa mple/'].forEach(href => assert.strictEqual(page(href), null, String(href)));
});

const click = extra => Object.assign({ button: 0, defaultPrevented: false, metaKey: false, ctrlKey: false, shiftKey: false, altKey: false }, extra);
const link = extra => Object.assign({ href: '/p/due/', target: null, download: false }, extra);

test('clickURL follows a plain click', () => {
  assert.strictEqual(lib.clickURL(click(), link(), here).pathname, '/p/due/');
  assert.strictEqual(lib.clickURL(click(), link({ target: '_self' }), here).pathname, '/p/due/');
});

test('clickURL ignores modified clicks, new tabs and downloads', () => {
  [{ button: 1 }, { metaKey: true }, { ctrlKey: true }, { shiftKey: true }, { altKey: true }, { defaultPrevented: true }]
    .forEach(extra => assert.strictEqual(lib.clickURL(click(extra), link(), here), null, JSON.stringify(extra)));
  assert.strictEqual(lib.clickURL(click(), link({ target: '_blank' }), here), null);
  assert.strictEqual(lib.clickURL(click(), link({ download: true }), here), null);
});
