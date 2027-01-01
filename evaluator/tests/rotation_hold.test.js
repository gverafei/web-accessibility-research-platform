const test = require('node:test');
const assert = require('node:assert/strict');
const { chromium } = require('playwright');
const measurement = require('../measurement_state');

// A banner that turns by itself in the two usual ways, and a notice that appears once.
const PAGE = `<p id="interval">0</p><p id="chain">0</p><p id="notice"></p><p id="fast">0</p><p id="session"></p><p id="cancelled"></p><script>
  const add=id=>{const e=document.getElementById(id);e.textContent=Number(e.textContent)+1;};
  setInterval(()=>add('interval'),2000);
  const next=()=>setTimeout(()=>{add('chain');next();},2000);next();
  setTimeout(name=>{document.getElementById('notice').textContent=name;},3000,'Shown');
  setInterval(()=>add('fast'),50);
  setTimeout(()=>{document.getElementById('session').textContent='Expired';},60000);
  const id=setTimeout(()=>{document.getElementById('cancelled').textContent='Ran';},2500);clearTimeout(id);
</script>`;
const texts = page => page.evaluate(() => Object.fromEntries([...document.querySelectorAll('p')].map(p => [p.id, p.textContent])));

async function open(options, check) {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || '/usr/bin/chromium', headless: true, args: ['--no-sandbox'] });
  try {
    const page = await browser.newPage();
    await measurement.install(page, options);
    await page.route('**/*', route => route.fulfill({ contentType: 'text/html', body: PAGE }));
    await page.goto('https://page.example/');
    await check(page);
  } finally { await browser.close(); }
}

test('in a replay the slide on screen does not depend on the seconds elapsed', async () => {
  for (const wait of [100, 2600]) await open({ holdRotations: true }, async page => {
    await page.waitForTimeout(wait);
    const evidence = await measurement.runHeldTimers(page);
    await page.waitForTimeout(wait);
    const { fast, ...rest } = await texts(page);
    assert.deepEqual(rest, { interval: '0', chain: '1', notice: 'Shown', session: '', cancelled: '' });
    assert.ok(Number(fast) > 0, 'short timers keep running');
    assert.deepEqual([evidence.timers_run, evidence.repeating_timers_held, evidence.longer_timers_held], [2, 1, 1]);
    await measurement.freeze(page);
  });
});

test('the live acquisition keeps every timer of the page', () => open(undefined, async page => {
  await page.waitForTimeout(2300);
  const now = await texts(page);
  assert.equal(now.interval, '1'); assert.equal(now.chain, '1');
  assert.equal(await page.evaluate(() => typeof window.__harnessRunHeldTimers), 'undefined');
}));

test('once frozen, an auditor can use long timers inside an embedded frame', async () => {
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || '/usr/bin/chromium', headless: true, args: ['--no-sandbox'] });
  try {
    const page = await browser.newPage();
    await measurement.install(page, { holdRotations: true });
    await page.route('**/*', route => route.fulfill({ contentType: 'text/html',
      body: route.request().url().endsWith('/frame') ? PAGE : '<iframe src="https://video.example/frame"></iframe>' }));
    await page.goto('https://page.example/');
    const frame = page.frames()[1];
    await measurement.runHeldTimers(page);
    await measurement.freeze(page);
    const waited = await frame.evaluate(() => Promise.race([
      new Promise(done => setTimeout(done, 2000, 'timer')), new Promise(done => requestAnimationFrame(function wait(at) {
        this.start ??= at; if (at - this.start > 4000) done('never'); else requestAnimationFrame(wait.bind(this)); }.bind({})))]));
    assert.equal(waited, 'timer');
    const { interval, chain } = await texts(frame);
    assert.deepEqual({ interval, chain }, { interval: '0', chain: '1' }, 'the slides stay where they were');
  } finally { await browser.close(); }
});

test('moving a slider during the capture does not start its rotation again', async () => {
  const slider = `<div id="track" style="width:200px;overflow:auto;white-space:nowrap"><i style="display:inline-block;width:600px;height:50px"></i></div><p id="turns">0</p>
    <script>const track=document.getElementById('track');track.addEventListener('scrollend',()=>setInterval(()=>{const e=document.getElementById('turns');e.textContent=Number(e.textContent)+1;},100));</script>`;
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || '/usr/bin/chromium', headless: true, args: ['--no-sandbox'] });
  try {
    const page = await browser.newPage();
    await measurement.install(page);
    await page.route('**/*', route => route.fulfill({ contentType: 'text/html', body: slider }));
    await page.goto('https://page.example/');
    await measurement.freeze(page);
    await page.evaluate(() => { document.getElementById('track').scrollLeft = 200; });
    await page.waitForTimeout(800);
    assert.equal(await page.locator('#turns').textContent(), '0');
  } finally { await browser.close(); }
});

test('a page that finishes loading after the freeze does not start its slider', async () => {
  const slider = `<p id="turns">0</p><script>addEventListener('load',()=>setInterval(()=>{const e=document.getElementById('turns');e.textContent=Number(e.textContent)+1;},100));</script><img src="/slow.png">`;
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || '/usr/bin/chromium', headless: true, args: ['--no-sandbox'] });
  try {
    const page = await browser.newPage();
    await measurement.install(page);
    let finish;
    const held = new Promise(resolve => { finish = resolve; });
    await page.route('**/*', async route => {
      if (route.request().url().endsWith('.png')) { await held; return route.abort(); }
      return route.fulfill({ contentType: 'text/html', body: slider });
    });
    await page.goto('https://page.example/', { waitUntil: 'domcontentloaded' });
    await measurement.freeze(page);
    assert.notEqual(await page.evaluate(() => document.readyState), 'complete');
    finish();
    await page.waitForFunction(() => document.readyState === 'complete');
    await page.waitForTimeout(800);
    assert.equal(await page.locator('#turns').textContent(), '0');
  } finally { await browser.close(); }
});

test('a page that replaces the scrolling functions is still measured without movement', async () => {
  const body = `<style>html{scroll-behavior:smooth}</style><div style="height:9000px"></div>
    <script>const scroll=window.scrollTo;window.scrollTo=function(to,top){scroll.call(window,typeof to==='object'?to.left:to,typeof to==='object'?to.top:top);};</script>`;
  const browser = await chromium.launch({ executablePath: process.env.CHROMIUM_PATH || '/usr/bin/chromium', headless: true, args: ['--no-sandbox'] });
  try {
    const page = await browser.newPage();
    await measurement.install(page);
    await page.route('**/*', route => route.fulfill({ contentType: 'text/html', body }));
    await page.goto('https://page.example/');
    await measurement.freeze(page);
    assert.equal(await page.evaluate(() => { scrollTo({ left: 0, top: 5000, behavior: 'instant' }); return scrollY; }), 5000);
  } finally { await browser.close(); }
});
