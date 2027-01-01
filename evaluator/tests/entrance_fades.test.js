const test=require('node:test'),assert=require('node:assert/strict');
const {chromium}=require('playwright'),measurement=require('../measurement_state');
const html=`<html><head><style>
 @keyframes enter{from{opacity:0}to{opacity:1}} @keyframes pulse{from{opacity:.4}to{opacity:.6}}
 .in{animation:enter .8s linear both} .later{animation:enter .3s linear .6s both}
 #endless{animation:pulse 1s linear infinite alternate} #long{animation:enter 60s linear both}
</style></head><body><p id="first">First section</p><p id="second">Second section</p>
<p id="endless">Endless</p><p id="long">Long</p></body></html>`;
const opened=async(browser,body=html)=>{
 const page=await (await browser.newContext({viewport:{width:1440,height:1000}})).newPage();await measurement.install(page);
 await page.route('https://fades.example/',route=>route.fulfill({contentType:'text/html',body}));
 await page.goto('https://fades.example/');return page;
};
const opacity=(page,id)=>page.evaluate(id=>Number(getComputedStyle(document.getElementById(id)).opacity),id);

test('sections that are still fading in are measured once they are visible',async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',headless:true,args:['--no-sandbox']});
 try{
  const page=await opened(browser);
  // Like a section reached by the capture traversal: the effect starts just before the freeze.
  await page.evaluate(()=>{document.querySelector('#first').className='in';document.querySelector('#second').className='later';});
  const started=Date.now(),state=await measurement.freeze(page);
  assert.equal(await opacity(page,'first'),1);assert.equal(await opacity(page,'second'),1);
  assert.equal(state.fades_awaited,2);assert.ok(Date.now()-started<4500);
  // Effects without a near end are frozen as they are, not waited for.
  assert.ok(await opacity(page,'endless')<.7);assert.ok(await opacity(page,'long')<.2);
  const raw=await new(require('@axe-core/playwright').default)({page}).withRules(['color-contrast']).analyze();
  const failing=raw.violations.flatMap(rule=>rule.nodes.flatMap(node=>node.target));
  assert.ok(!failing.includes('#first')&&!failing.includes('#second'));
 }finally{await browser.close();}
});

test('a page that keeps starting fades cannot hold the measurement',async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',headless:true,args:['--no-sandbox']});
 try{
  const page=await opened(browser,`<html><body><p id="a">Carousel</p><script>
   (function next(){document.querySelector('#a').animate([{opacity:0},{opacity:1}],200).onfinish=next;})();</script></body></html>`);
  const started=Date.now(),state=await measurement.freeze(page);
  assert.ok(Date.now()-started<6000);assert.ok(state.fade_wait_ms<3500);
 }finally{await browser.close();}
});

test('a heading that a script fades back in is frozen visible; an endless script fade cannot hold the measurement',async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',headless:true,args:['--no-sandbox']});
 // Like docker.com: inline opacity follows the scroll position with a delay.
 const body=endless=>`<html><body style="height:3000px;margin:0"><h1 id="hero" style="opacity:1">Heading</h1><script>
  let value=1,t=0;(function step(){const target=scrollY>50?0:1;value+=(target-value)*.06;
   if(Math.abs(target-value)<.001)value=target;document.querySelector('#hero').style.opacity=${endless?'.5+.4*Math.sin(t+=.1)':'value'};
   requestAnimationFrame(step);})();</script></body></html>`;
 try{
  const page=await opened(browser,body(false));
  await page.evaluate(()=>scrollTo(0,1500));await page.waitForFunction(()=>Number(document.querySelector('#hero').style.opacity)<.05);
  await page.evaluate(()=>scrollTo(0,0));
  const state=await measurement.freeze(page);
  assert.ok(await opacity(page,'hero')>.99,JSON.stringify(state));
  assert.equal(state.script_fades_awaited,1);assert.equal(state.script_fades_settled,true);
  const other=await opened(browser,body(true)),started=Date.now(),endless=await measurement.freeze(other);
  assert.equal(endless.script_fades_settled,false);assert.ok(Date.now()-started<6000);
 }finally{await browser.close();}
});
