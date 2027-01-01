'use strict';
const test = require('node:test'), assert = require('node:assert/strict'), http = require('node:http'), fs = require('node:fs'), os = require('node:os'), path = require('node:path');
const {runAxe} = require('../run_axe');
const {validateQualityPolicy} = require('../acquisition_quality');

const PAGES = {
  '/denied': [403, '<!doctype html><html lang="en"><title>Access denied</title><body><h1>Access denied</h1><p>Reference 18.2</p></body></html>'],
  '/broken': [500, '<!doctype html><html lang="en"><title>Maintenance</title><body><h1>We will be back soon</h1></body></html>'],
  '/empty': [200, '<!doctype html><html><title></title><body></body></html>'],
  '/home': [200, '<!doctype html><html lang="en"><title>Home</title><body><main><h1>Home</h1>' + '<p>Welcome to the site of the town.</p>'.repeat(12) + '</main></body></html>'],
};
async function visit(address, qualityPolicy) {
  const folder = fs.mkdtempSync(path.join(os.tmpdir(), 'blocked-')), screenshot = path.join(folder, 'page.jpg');
  const server = http.createServer((request, response) => {
    const [status, body] = PAGES[request.url] || [404, ''];
    response.writeHead(status, {'content-type': 'text/html'}); response.end(body);
  }).listen(0, '127.0.0.1');
  await new Promise(resolve => server.once('listening', resolve));
  try {
    const value = await runAxe(`http://127.0.0.1:${server.address().port}${address}`, screenshot, {qualityPolicy});
    return {value, kept: fs.existsSync(screenshot), size: fs.existsSync(screenshot) ? fs.statSync(screenshot).size : 0};
  } finally { server.close(); fs.rmSync(folder, {recursive: true, force: true}); }
}

test('blocked and empty pages are refused unless the evaluation keeps them', async () => {
  await assert.rejects(visit('/denied'), /security challenge/);
  await assert.rejects(visit('/denied', {keep_blocked_pages: false}), /security challenge/);
  await assert.rejects(visit('/broken'), /main-document HTTP 500 "Maintenance"/);
  await assert.rejects(visit('/empty'), /fewer than 10 HTML elements/);
});

test('a kept page has its capture and the reason, without audits', async () => {
  for (const [address, reason] of [['/denied', /security challenge/], ['/broken', /HTTP 500/], ['/empty', /fewer than 10 HTML elements/]]) {
    const {value, size} = await visit(address, {keep_blocked_pages: true});
    assert.match(value.blocked, reason);
    assert.ok(size > 0);
    assert.ok(value.acquisition.signals.includes('blocked_page'));
    assert.equal('summary' in value, false);
  }
});

test('the option changes nothing in an ordinary page', async () => {
  const [plain, kept] = [await visit('/home'), await visit('/home', {keep_blocked_pages: true})];
  assert.equal(kept.value.blocked, undefined);
  assert.deepEqual(kept.value.summary, plain.value.summary);
  assert.deepEqual(kept.value.acquisition, {...plain.value.acquisition, captured_url: kept.value.acquisition.captured_url});
});

test('pages outside the scope of the study are never kept', async () => {
  await assert.rejects(visit('/home', {keep_blocked_pages: true, excluded_hosts: ['127.0.0.1']}), /outside the prespecified content scope/);
  assert.throws(() => validateQualityPolicy({keep_blocked_pages: 'yes'}), /Invalid keep_blocked_pages/);
});
