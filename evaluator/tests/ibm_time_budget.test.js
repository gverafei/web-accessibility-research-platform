'use strict';
// IBM runs only within the instrument time left (tradingview.com).
const test = require('node:test');
const assert = require('node:assert');
const ibm = require('../ibm_equal_access');

test('IBM is skipped, not run, when no instrument time remains', async () => {
  const page = {evaluate: () => { throw new Error('must not evaluate'); }};
  const result = await ibm.measure(page, 'wcag22aa', {timeoutMs: 0});
  assert.equal(result.raw, null);
  assert.match(result.summary.error, /no instrument time remaining/);
});

test('a hanging IBM check ends at its budget', async () => {
  const page = {evaluate: () => new Promise(() => {})};
  const started = Date.now();
  const result = await ibm.measure(page, 'wcag22aa', {timeoutMs: 200});
  assert.ok(Date.now() - started < 2000);
  assert.match(result.summary.error, /timeout after 200 ms/);
});
