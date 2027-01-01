const test = require('node:test');
const assert = require('node:assert/strict');
const {enrich} = require('../failure_styles');

test('frozen contrast feedback includes ancestor opacity without altering detector results', async () => {
  const {chromium} = require('playwright');
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM_PATH || '/usr/bin/chromium',
    headless: true, args: ['--no-sandbox', '--disable-dev-shm-usage']});
  try {
    const page = await browser.newPage();
    await page.setContent('<div style="opacity:.36"><button id="target" style="color:white;background:black">Play</button></div>');
    const raw = {violations: [{id: 'color-contrast', nodes: [{target: ['#target'],
      failureSummary: 'Contrast below 4.5:1', any: [{data: {contrastRatio: 3.25}}]},
      {target: ['#missing']}, {target: ['iframe', '#nested']}]}]};
    const before = await page.content();
    const originalData = JSON.stringify(raw.violations[0].nodes[0].any);
    const result = await enrich(page, raw);
    const node = result.violations[0].nodes[0];
    assert.equal(node.computed_style.opacity, '1');
    assert.equal(node.ancestor_styles[0].opacity, '0.36');
    assert.equal(JSON.stringify(node.any), originalData);
    assert.equal(await page.content(), before);
    assert.equal(await page.evaluate(() => scrollY), 0);
    assert.equal(result.violations[0].nodes[1].computed_style, undefined);
    assert.equal(result.violations[0].nodes[2].computed_style, undefined);
  } finally {
    await browser.close();
  }
});

test('IBM contrast findings carry the measured colors and keep their verdict', async () => {
  const {chromium} = require('playwright');
  const {enrichIbm} = require('../failure_styles');
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM_PATH || '/usr/bin/chromium',
    headless: true, args: ['--no-sandbox', '--disable-dev-shm-usage']});
  try {
    const page = await browser.newPage();
    await page.setContent('<body><div style="background:rgb(10,20,30)"><span style="color:rgb(40,50,60)">Text</span></div></body>');
    const item = (ruleId, dom, verdict = 'FAIL') => ({ruleId, value: ['VIOLATION', verdict], message: 'm', path: {dom}});
    const items = [item('text_contrast_sufficient', '/html[1]/body[1]/div[1]/span[1]'),
      item('text_contrast_sufficient', '/html[1]/body[1]/iframe[1]/html[1]/body[1]/p[1]'),
      item('svg_graphics_labelled', '/html[1]/body[1]/div[1]'),
      item('text_contrast_sufficient', '/html[1]/body[1]/div[1]', 'POTENTIAL')];
    const before = await page.content();
    await enrichIbm(page, items);
    assert.equal(items[0].computed_style.color, 'rgb(40, 50, 60)');
    assert.equal(items[0].ancestor_styles[0].background, 'rgb(10, 20, 30)');
    assert.deepEqual(items[0].value, ['VIOLATION', 'FAIL']);
    for (const other of items.slice(1)) assert.equal(other.computed_style, undefined);
    assert.equal(await page.content(), before);
    assert.equal(await enrichIbm(page, null), null);
  } finally {
    await browser.close();
  }
});
