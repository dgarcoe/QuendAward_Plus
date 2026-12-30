const test = require('node:test');
const assert = require('node:assert/strict');
const check = require('../static/live-frequency.js');

test('optional kHz input preserves Hz precision in ADIF MHz', () => {
  assert.equal(check('', '20m', 'SSB').mhz, '');
  assert.equal(check('14250,125', '20m', 'SSB').mhz, '14.250125');
  assert.equal(check('14250.5', '20m', 'SSB').mhz, '14.250500');
  for (const f of ['0','14250.0001','14,250.5','NaN','1e4'])
    assert.equal(check(f,'20m','SSB').error,'format');
});
test('wrong band blocks, regional and mode warnings retain frequency', () => {
  assert.equal(check('7100','20m','SSB').error,'band');
  assert.equal(check('7250','40m','SSB').warning,'region');
  assert.equal(check('14069.999','20m','CW').warning,undefined);
  assert.deepEqual(check('14070','20m','CW'),{mhz:'14.070000',warning:'cw',hint:'14000–14070 kHz'});
  assert.equal(check('14020','20m','SSB').warning,'mode');
  assert.equal(check('145500','SAT','FM').warning,'unknown');
});
