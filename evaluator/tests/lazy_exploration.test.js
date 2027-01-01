const test = require('node:test');
const assert = require('node:assert/strict');
const { chromium } = require('playwright');
const { explore, holdShown, awaitBusyRegions, signals } = require('../lazy_exploration');
const { watch } = require('../network_watch');

const policy = { max_scroll_steps: 4, scroll_step_px: 600, scroll_delay_ms: 100 };
const sections = count => Array.from({ length: count }, (_, i) =>
  `<section style="height:800px" data-n="${i}">Waiting</section>`).join('');
// What React and most lazy loaders do: fetch a section when it comes into view.
const lazy = root => `<script>const io=new IntersectionObserver(entries=>{for(const e of entries)if(e.isIntersecting){
  io.unobserve(e.target);fetch('/section/'+e.target.dataset.n).then(r=>r.text()).then(t=>{e.target.textContent=t});}},{root:${root}});
  for(const s of document.querySelectorAll('section'))io.observe(s);</script>`;

async function fixture(html, check, delay = 0) {
  const browser = await chromium.launch({
    executablePath: process.env.CHROMIUM_PATH || '/usr/bin/chromium', headless: true, args: ['--no-sandbox'],
  });
  try {
    const page = await browser.newPage({ viewport: { width: 1440, height: 1000 } });
    watch(page);
    await page.route('**/*', async route => {
      if (!route.request().url().includes('/section/')) return route.fulfill({ contentType: 'text/html', body: html });
      await new Promise(done => setTimeout(done, delay));
      return route.fulfill({ contentType: 'text/plain', body: 'Loaded' });
    });
    await page.goto('https://page.example/');
    await check(page);
  } finally { await browser.close(); }
}
const loaded = page => page.evaluate(() => [...document.querySelectorAll('section')].filter(s => s.textContent === 'Loaded').length);

test('no gesture is sent to an application that does not scroll', () => fixture(
  `<style>html,body{margin:0;height:100%;overflow:hidden}</style><main role="application" style="height:100%">Map</main>
   <script>window.zoom=5;window.wheels=0;addEventListener('wheel',()=>{zoom--;wheels++});</script>`, async page => {
    const report = await explore(page, policy);
    assert.equal(report.mode, 'none'); assert.equal(report.steps, 0);
    assert.deepEqual(await page.evaluate(() => [zoom, wheels, scrollY]), [5, 0, 0]);
    assert.deepEqual(signals(report), []);
  }));

test('a scrolling document is traversed to its end and returned to the top', () => fixture(
  `<body style="margin:0">${sections(8)}${lazy('null')}`, async page => {
    const report = await explore(page, policy);
    assert.equal(report.mode, 'document'); assert.equal(report.reached_end, true);
    assert.ok(report.steps > policy.max_scroll_steps, 'content present at the start is not cut by the step limit');
    assert.equal(await loaded(page), 8); assert.equal(await page.evaluate(() => scrollY), 0);
    assert.deepEqual(signals(report), []);
  }));

test('an application shell that scrolls inside an element is traversed', () => fixture(
  `<style>html,body{margin:0;height:100%;overflow:hidden}</style>
   <nav style="float:left;width:200px;height:100vh;overflow:auto"><div style="height:9000px">Menu</div></nav>
   <div id="root" style="height:100vh;overflow-y:auto">${sections(6)}</div>${lazy("document.querySelector('#root')")}`, async page => {
    const report = await explore(page, policy);
    assert.equal(report.mode, 'inner_container'); assert.equal(await loaded(page), 6);
    assert.deepEqual(await page.evaluate(() => [document.querySelector('#root').scrollTop, document.querySelector('nav').scrollTop]), [0, 0]);
    assert.equal(report.outside_screenshots_px, 3800);
    assert.deepEqual(signals(report), ['inner_scroll_content_outside_screenshots']);
  }));

test('a page locked by a cookie dialog is still traversed', () => fixture(
  `<body style="margin:0;overflow:hidden">${sections(5)}<div role="dialog" style="position:fixed;inset:20%">Cookies</div>${lazy('null')}`,
  async page => {
    const report = await explore(page, policy);
    assert.equal(report.mode, 'locked_document'); assert.equal(await loaded(page), 5);
    assert.equal(await page.evaluate(() => scrollY), 0);
    assert.deepEqual(signals(report), ['scroll_locked_by_dialog']);
  }));

test('each step waits for the content it requested', () => fixture(
  `<body style="margin:0">${sections(5)}${lazy('null')}`, async page => {
    const report = await explore(page, policy);
    assert.equal(await loaded(page), 5); assert.ok(report.pending_wait_ms > 500);
  }, 900));

test('an element under the pointer that takes the wheel does not stop the traversal', () => fixture(
  `<body style="margin:0"><div style="position:fixed;inset:0" id="map"></div>${sections(5)}${lazy('null')}
   <script>document.querySelector('#map').addEventListener('wheel',e=>e.preventDefault(),{passive:false})</script>`, async page => {
    const report = await explore(page, policy);
    assert.ok(report.wheel_captured > 0); assert.equal(report.reached_end, true); assert.equal(await loaded(page), 5);
  }));

test('an endless feed stops at the limit and is reported as incomplete', () => fixture(
  `<body style="margin:0"><main>${sections(2)}</main><script>addEventListener('scroll',()=>{
     if(scrollY+innerHeight>document.documentElement.scrollHeight-900)document.querySelector('main').insertAdjacentHTML('beforeend','<p style="height:3000px">More</p>')})</script>`,
  async page => {
    const report = await explore(page, policy);
    assert.equal(report.steps, policy.max_scroll_steps); assert.ok(report.unexplored_px > 0);
    assert.deepEqual(signals(report), ['exploration_incomplete']);
  }));

test('regions that say they are loading are awaited, and reported if they never finish', async () => {
  await fixture(`<div aria-busy="true" id="a">Loading</div><script>setTimeout(()=>a.setAttribute('aria-busy','false'),700)</script>`, async page => {
    assert.equal((await awaitBusyRegions(page)).remaining, 0);
  });
  await fixture('<div aria-busy="true">Loading</div>', async page => {
    const busy = await awaitBusyRegions(page, 500);
    assert.equal(busy.remaining, 1); assert.deepEqual(signals({}, busy), ['loading_regions_remaining']);
  });
});

test('quiet waits for requests made after the page was idle, not for long polling', () => fixture('<p>Page</p>', async page => {
  await page.waitForLoadState('networkidle');
  await page.evaluate(() => { fetch('/section/1').then(() => { window.arrived = true; }); });
  assert.equal((await watch(page).quiet({ quietMs: 200, limitMs: 5000 })).quiet, true);
  assert.equal(await page.evaluate(() => window.arrived), true);
}, 800));

// A section that shows itself when three quarters of it are on screen, one that takes a second to appear,
// a closed menu that never does, and a fixed layer that is not part of the page's flow.
test('a section that one step jumps over is given time to show itself, and a closed menu stays closed', () => fixture(
  `<style>.r{height:900px;opacity:0;transition:opacity .2s}.r.on{opacity:1}</style><body style="margin:0">
   <div style="height:1500px">Top</div><section class="r" id="tall">Tall</section><div style="height:700px"></div>
   <section class="r" id="late">Late</section><div style="height:2000px;position:relative">End
   <div id="menu" style="position:absolute;opacity:0;width:600px;height:400px">Menu</div></div>
   <div id="layer" style="position:fixed;inset:0;opacity:0;pointer-events:none">Layer</div>
   <script>new IntersectionObserver(e=>{for(const x of e)if(x.isIntersecting)setTimeout(()=>{const b=tall.getBoundingClientRect();
     if(b.top>=0&&b.bottom<=innerHeight)tall.className='r on'},90)},{threshold:[.5,.75,.9,1]}).observe(tall);
   let t;new IntersectionObserver(e=>{clearTimeout(t);if(e[0].isIntersecting)t=setTimeout(()=>{late.className='r on'},600)}).observe(late);</script>`,
  async page => {
    const report = await explore(page, policy);
    assert.deepEqual(await page.evaluate(() => ['tall', 'late', 'menu', 'layer'].map(id => getComputedStyle(document.getElementById(id)).opacity)), ['1', '1', '0', '0']);
    assert.ok(report.hidden_areas.hidden >= 2 && report.hidden_areas.hidden <= 3);
    assert.equal(report.hidden_areas.shown, report.hidden_areas.hidden - 1);
    assert.equal(await page.evaluate(() => scrollY), 0);
  }));

test('a section that hides again when the window goes back up is kept as its visitors see it, a slide is not', () => fixture(
  `<style>.r,.slide{opacity:0}.on{opacity:1}</style><body style="margin:0"><div style="height:3000px">Top</div>
   <section class="r" id="a" style="height:900px">Section</section><div style="height:900px">End</div>
   <div style="position:relative;height:400px"><div class="slide on" style="position:absolute;inset:0">1</div><div class="slide" id="s" style="position:absolute;inset:0">2</div></div>
   <script>addEventListener('scroll',()=>{const y=a.getBoundingClientRect().top;if(y<100&&y>-200)a.classList.add('on');else if(scrollY<500)a.classList.remove('on')})</script>`,
  async page => {
    const shown = () => page.evaluate(() => ['a', 's'].map(id => getComputedStyle(document.getElementById(id)).opacity));
    await explore(page, { ...policy, scroll_step_px: 1900 });
    assert.deepEqual(await shown(), ['0', '0']);
    assert.deepEqual(await holdShown(page), { held: 1, not_held: 0 });
    assert.deepEqual(await shown(), ['1', '0']);
  }));

test('sections that appear together are all kept', () => fixture(
  `<style>.r{height:300px;opacity:0}.on{opacity:1}</style><body style="margin:0"><div style="height:2500px">Top</div>
   ${'<section class="r">Section</section>'.repeat(5)}<div style="height:1500px">End</div>
   <script>addEventListener('scroll',()=>{for(const e of document.querySelectorAll('.r'))e.classList.toggle('on',e.getBoundingClientRect().top<innerHeight)})</script>`,
  async page => {
    const report = await explore(page, policy);
    assert.equal(report.hidden_areas.shown, 5);
    assert.equal((await holdShown(page)).held, 5);
  }));
