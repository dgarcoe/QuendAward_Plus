const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { runInNewContext } = require('node:vm');
const script = readFileSync(require.resolve('../static/live-updates.js'), 'utf8');

function start(fetch) {
  const timers = new Map();
  const dialog = { open: false };
  const button = { disabled: false, dataset: {} };
  const matrix = {
    dataset: { liveUrl: '/quendaward/awards/1/state/' },
    innerHTML: 'original',
    querySelector: () => ({ scrollLeft: 0 }),
    querySelectorAll: () => [button],
    replaceChildren() {
      this.innerHTML = '';
    },
  };
  const document = {
    querySelector: (selector) => (selector === '[data-live-url]' ? matrix : null),
    getElementById: (id) => (id === 'action-confirm' ? dialog : {}),
    addEventListener() {},
  };
  runInNewContext(script, {
    window: { qaTranslate: (s) => s, addEventListener() {} },
    document,
    location: { origin: 'https://example.org' },
    fetch,
    AbortController,
    URL,
    setTimeout(fn, delay) {
      timers.set(fn, delay);
      return fn;
    },
    clearTimeout(fn) {
      timers.delete(fn);
    },
  });
  async function tick(delay) {
    await new Promise((resolve) => setImmediate(resolve));
    assert.deepEqual([...timers.values()], [delay]);
    const [fn] = timers.keys();
    timers.delete(fn);
    await fn();
  }
  return { matrix, dialog, button, tick, timers };
}

const updated = { ok: true, json: async () => ({ revision: '2', html: 'new' }) };

test('a response arriving during confirmation leaves the original form intact', async () => {
  const urls = [];
  const { matrix, dialog, tick } = start(async (url) => {
    urls.push(url);
    return updated;
  });
  dialog.open = true;
  await tick(1000);
  assert.equal(matrix.innerHTML, 'original');
  assert.equal(urls.length, 1);
  dialog.open = false;
  await tick(1000);
  assert.equal(matrix.innerHTML, 'new');
  await tick(1000);
  assert.equal(urls[2].searchParams.get('revision'), '2');
  assert.equal(urls[2].pathname, '/quendaward/awards/1/state/');
});

test('connection failures back off, recovery re-enables buttons and access loss stops polling', async () => {
  const responses = [{ status: 502 }, { status: 502 }, updated, { status: 403 }];
  const { matrix, button, tick, timers } = start(async () => responses.shift());
  await tick(2000);
  assert.equal(button.disabled, true);
  await tick(4000);
  assert.equal(button.disabled, false);
  await tick(1000);
  assert.equal(matrix.innerHTML, '');
  assert.equal(timers.size, 0);
});
