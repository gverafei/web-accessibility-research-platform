'use strict';
const test = require('node:test');
const assert = require('node:assert/strict');
const { chromium } = require('playwright-core');
const { waitForDomStability } = require('../run_axe');

const policy = { dom_stability_timeout_ms: 2500, dom_stability_window_ms: 500 };

test('an endless animation is not a content change, arriving content is', async t => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || '/usr/bin/chromium-browser', args: ['--no-sandbox'] });
  t.after(() => browser.close());
  const page = await browser.newPage();
  await page.setContent('<main><p>Text</p><svg><path d="M0 0"/></svg></main>');
  await page.evaluate(() => {
    let n = 1;
    setInterval(() => {
      n *= 3;
      document.querySelector('svg').style.opacity = String(1 / n);
      document.querySelector('path').setAttribute('d', 'M0 0' + ' L1 1'.repeat(n % 7));
      document.querySelector('p').className = 'x'.repeat(n % 5);
    }, 20);
  });
  assert.equal((await waitForDomStability(page, policy)).stable, false);
  const animated = await waitForDomStability(page, policy, { contentOnly: true });
  assert.equal(animated.stable, true);
  assert.ok(animated.wait_ms < 1500);
  await page.evaluate(() => { let n = 0; setInterval(() => { document.querySelector('p').textContent += 'word '; }, 60); });
  assert.equal((await waitForDomStability(page, policy, { contentOnly: true })).stable, false);
});
