const { test } = require('node:test');
const assert = require('node:assert/strict');
const { readFileSync } = require('node:fs');
const { runInNewContext } = require('node:vm');
const script = readFileSync(require.resolve('../static/qsl-sections.js'), 'utf8');

function start(published, error = '') {
  const events = {};
  const enabled = { checked: published, addEventListener(name, fn) { events[name] = fn; } };
  const save = { dataset: { published: published ? '1' : '0', save: 'Save', publish: 'Publish', withdraw: 'Withdraw' } };
  const panels = ['front', 'back', 'public'].map(id => ({
    id, querySelector: () => error === id, contains: target => target.id === id,
  }));
  const buttons = panels.map(panel => ({
    getAttribute: () => panel.id,
    setAttribute(name, value) { this[name] = value; },
    addEventListener(name, fn) { this[name] = fn; },
  }));
  const nav = { hidden: true, querySelectorAll: () => buttons };
  const form = {
    elements: { enabled },
    querySelector: selector => selector === '.qsl-switch' ? nav : selector === ':invalid' ? form.invalid : save,
    addEventListener(name, fn) { events[name] = fn; },
  };
  const document = { getElementById: id => id === 'designer' ? form : panels.find(p => p.id === id) };
  runInNewContext(script, { document });
  return { nav, buttons, panels, form, enabled, save, events };
}

test('switching QSL sections keeps pending publication visible on the save action', () => {
  const { nav, panels, buttons, enabled, save, events } = start(false);
  assert.equal(nav.hidden, false);
  assert.deepEqual(panels.map(p => p.hidden), [false, true, true]);
  buttons[2].click();
  enabled.checked = true;
  events.change();
  buttons[1].click();
  assert.equal(save.textContent, 'Publish');
  assert.equal(buttons[1]['aria-pressed'], 'true');
  assert.deepEqual(panels.map(p => p.hidden), [true, false, true]);
  enabled.checked = false;
  events.change();
  assert.equal(save.textContent, 'Save');
});

test('server and native errors reveal the relevant QSL section and nested panel', () => {
  const { panels, form, events, enabled, save } = start(true, 'public');
  assert.equal(panels[2].hidden, false);
  enabled.checked = false;
  events.change();
  assert.equal(save.textContent, 'Withdraw');
  const details = { open: false };
  form.invalid = { id: 'back', closest: () => details };
  events.invalid({ target: form.invalid });
  assert.equal(panels[1].hidden, false);
  assert.equal(details.open, true);
});
