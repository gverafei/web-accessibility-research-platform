const test = require('node:test');
const assert = require('node:assert/strict');
const {probe, probeScrolled, merge} = require('../text_legibility');

async function withPage(html, check) {
  const {chromium} = require('playwright');
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM_PATH || '/usr/bin/chromium',
    headless: true, args: ['--no-sandbox', '--disable-dev-shm-usage']});
  try {
    const page = await browser.newPage({viewport: {width: 1000, height: 700}});
    await page.setContent(html);
    await check(page);
  } finally {
    await browser.close();
  }
}
const repair = css => `<style data-warp-repair="true">${css}</style>`;
const GRADIENT = 'background-image:linear-gradient(#2d1b69,#3b1f8f)';

test('text darkened over a gradient is reported with both contrasts', () => withPage(
  `<head>${repair('#en{color:#222225!important}')}</head><body><div style="${GRADIENT};padding:40px"><span id="en" style="color:#fff">EN</span><span style="color:#fff">Other</span></div></body>`,
  async page => {
    const before = await page.content();
    const result = await probe(page);
    assert.equal(result.status, 'completed');
    assert.equal(result.changed, 1);
    assert.equal(result.worse.length, 1);
    assert.equal(result.worse[0].text, 'EN');
    assert.ok(result.worse[0].before.contrast > 9, JSON.stringify(result));
    assert.ok(result.worse[0].after.contrast < 2, JSON.stringify(result));
    // The measurement leaves the document, its style and the scroll position unchanged.
    assert.equal(await page.content(), before);
    assert.equal(await page.evaluate(() => getComputedStyle(document.querySelector('#en')).color), 'rgb(34, 34, 37)');
    assert.equal(await page.evaluate(() => document.adoptedStyleSheets.length), 0);
  }));

test('sound color and background repairs are admitted, below the fold too', () => withPage(
  `<head>${repair('.low{color:#555!important}.badge{background-color:#000!important}')}</head><body><p class="low" style="color:#aaa">Low</p><div style="height:2000px"></div><div style="background:#f5f5f6"><span class="badge" style="color:#fff">Shop</span></div></body>`,
  async page => {
    const result = await probe(page);
    assert.equal(result.measured, 2, JSON.stringify(result));
    assert.deepEqual(result.worse, []);
    assert.equal(await page.evaluate(() => scrollY), 0);
  }));

test('a lower contrast that still meets the requirement is not a loss of legibility', () => withPage(
  `<head>${repair('p{color:#444!important}')}</head><body><p style="color:#000">Text</p></body>`,
  async page => assert.deepEqual((await probe(page)).worse, [])));

test('pages without repair styles and exhausted budgets are not measured', async () => {
  await withPage('<p>Text</p>', async page => assert.equal((await probe(page)).status, 'not_applicable'));
  await withPage(`<head>${repair('p{color:red}')}</head><p>Text</p>`, async page =>
    assert.equal((await probe(page, {timeoutMs: 0})).status, 'skipped'));
});

test('a transparent overlay does not hide a loss and an opaque one does not invent it', () => withPage(
  `<head>${repair('span{color:#222225!important}')}</head><body>` +
  ['transparent', '#fff'].map(cover => `<div style="position:relative;${GRADIENT};padding:40px"><span style="color:#fff">${cover}</span><a href="/" style="position:absolute;inset:0;background:${cover}"></a></div>`).join('') + '</body>',
  async page => {
    const result = await probe(page);
    assert.equal(result.sampled, 2, JSON.stringify(result));
    assert.deepEqual(result.worse.map(item => item.text), ['transparent']);
  }));

test('a dimmed backdrop changes text and background alike, so it invents no loss and hides none', () => withPage(
  `<head>${repair('.ok{color:#5b5b60!important}.bad{color:#e8e8ee!important}.softer{color:#55515b!important}')}</head><body style="background:#fff"><p class="ok" style="color:#b5b3bc">Price</p>` +
  '<p class="softer" style="color:#363148">Total</p><p class="bad" style="color:#222">Name</p><p style="opacity:.9;color:#b5b3bc" class="ok">Faded</p><div style="position:fixed;inset:0;background:rgba(0,0,0,.5)"></div></body>',
  async page => {
    const result = await probe(page);
    assert.equal(result.measured, 4, JSON.stringify(result));
    assert.deepEqual(result.worse.map(item => item.text), ['Name'], JSON.stringify(result));
    assert.ok(result.worse[0].before.contrast > 14, JSON.stringify(result));
  }));

test('a loss names its background and whether a translucent element explains it', () => withPage(
  `<head>${repair('span{color:#1e3a8a!important}')}</head><body style="background:#fff"><p style="background:#2563eb;opacity:.6"><span style="color:#fff">2FA</span></p></body>`,
  async page => {
    const [loss] = (await probe(page)).worse;
    assert.equal(loss.faded, true);
    assert.match(loss.background, /^rgb\(\d+, \d+, \d+\)$/);
  }));

test('software WebGL is available to every stage', async () => {
  const {chromium} = require('playwright');
  const browser = await chromium.launch({executablePath: process.env.CHROMIUM_PATH || '/usr/bin/chromium',
    headless: true, args: ['--no-sandbox', '--disable-dev-shm-usage', ...require('../desktop_profile').browserArgs]});
  try {
    const page = await browser.newPage();
    assert.ok(await page.evaluate(() => Boolean(document.createElement('canvas').getContext('webgl'))));
  } finally {
    await browser.close();
  }
});

test('color transitions of the page are not measured halfway', () => withPage(
  `<head><style>a{transition:all 2s ease-in}</style>${repair('a{color:#0a62ab!important}')}</head><body><a href="/" style="color:#0e8ef7">930 48 55 22</a></body>`,
  async page => {
    const result = await probe(page);
    assert.equal(result.measured, 1, JSON.stringify(result));
    assert.deepEqual(result.worse, [], JSON.stringify(result));
  }));

// docker.com: transparent header over a dark hero, light once the page scrolls.
const HEADER = css => `<head><style>body{margin:0}header{position:fixed;top:0;left:0;right:0;padding:20px;color:#222}
  header.sticky{background:#fff}.hero{background:#0b1f4d;height:900px}.rest{height:3000px}</style>${repair(css)}</head>
  <body><header><nav><a id="menu">Products</a></nav></header><div class="hero"></div><div class="rest">Text</div>
  <script>addEventListener('scroll',()=>document.querySelector('header').classList.toggle('sticky',scrollY>50))</script></body>`;

test('a repair that is sound at the top and illegible after scrolling is reported', () => withPage(
  HEADER('#menu{color:#fff!important}'), async page => {
    const before = await page.content(), rest = await probe(page);
    assert.equal(rest.worse.length, 0, JSON.stringify(rest));
    const scrolled = await probeScrolled(page);
    assert.equal(scrolled.status, 'completed');
    assert.equal(scrolled.worse.length, 1, JSON.stringify(scrolled));
    const [item] = scrolled.worse;
    assert.equal(item.text, 'Products');
    assert.equal(item.scrolled, true);
    assert.ok(item.before.contrast > 10 && item.after.contrast < 1.2, JSON.stringify(item));
    assert.match(item.states[0].scrolled, /sticky/);
    assert.doesNotMatch(item.states[0].top, /sticky/);
    const merged = merge(rest, scrolled);
    assert.equal(merged.worse.length, 1);
    assert.equal(merged.scrolled.worse, 1);
    await page.waitForTimeout(100);
    assert.equal(await page.evaluate(() => scrollY), 0);
    assert.equal(await page.evaluate(() => document.adoptedStyleSheets.length), 0);
    assert.equal((await page.content()).replace(' class=""', ''), before);
  }));

test('a repair limited to the state at the top is admitted', () => withPage(
  HEADER('header:not(.sticky) #menu{color:#fff!important}'), async page => {
    const scrolled = await probeScrolled(page);
    assert.equal(scrolled.worse.length, 0, JSON.stringify(scrolled));
  }));

test('text that scrolls away, short pages and originals are left out', async () => {
  await withPage(`<head>${repair('p{color:#fff!important}')}</head><body style="height:4000px"><p>Gone</p></body>`, async page => {
    const scrolled = await probeScrolled(page);
    assert.equal(scrolled.changed, 0, JSON.stringify(scrolled));
  });
  await withPage(`<head>${repair('p{color:#fff!important}')}</head><body><p>Short</p></body>`, async page =>
    assert.equal((await probeScrolled(page)).status, 'not_applicable'));
  await withPage('<body style="height:4000px"><p>Original</p></body>', async page =>
    assert.equal((await probeScrolled(page)).status, 'not_applicable'));
});
