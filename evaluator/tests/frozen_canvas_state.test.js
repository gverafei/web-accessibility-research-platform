const test=require('node:test'),assert=require('node:assert/strict');
const {chromium}=require('playwright');
const page_html=color=>`<html><body><div><canvas width="20" height="10"></canvas></div><canvas width="0" height="0"></canvas>
<script>const c=document.querySelector('canvas').getContext('2d');c.fillStyle='${color}';c.fillRect(0,0,20,10);</script></body></html>`;
const pixel=page=>page.evaluate(()=>[...document.querySelector('canvas').getContext('2d').getImageData(5,5,1,1).data]);
test('observed canvas frame is recorded and repainted in another realm',async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',args:['--no-sandbox']});
 try{
  const state=require('../frozen_canvas_state');
  const live=await browser.newPage();await live.setContent(page_html('#ff0000'));
  const reference=await state.capture(live);
  assert.equal(reference.version,state.VERSION);assert.equal(reference.records.length,1);
  assert.deepEqual(reference.skipped,[{path:'html > body:nth-of-type(1) > canvas:nth-of-type(1)',reason:'empty'}]);
  const replay=await browser.newPage();await replay.setContent(page_html('#00ff00'));
  assert.deepEqual(await pixel(replay),[0,255,0,255]);
  const html=await replay.content();
  const result=await state.restore(replay,reference);
  assert.deepEqual(result.results.map(r=>r.status),['restored']);
  assert.deepEqual(await pixel(replay),[255,0,0,255]);
  assert.equal(await replay.content(),html);
 }finally{await browser.close();}
});
test('canvas of another size or a missing reference is not repainted',async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',args:['--no-sandbox']});
 try{
  const state=require('../frozen_canvas_state');
  const live=await browser.newPage();await live.setContent(page_html('#ff0000'));
  const reference=await state.capture(live);
  const replay=await browser.newPage();await replay.setContent(page_html('#00ff00').replace('width="20"','width="30"'));
  assert.deepEqual((await state.restore(replay,reference)).results.map(r=>r.status),['size_changed']);
  assert.deepEqual(await pixel(replay),[0,255,0,255]);
  assert.deepEqual(await state.restore(replay,null),{version:state.VERSION,eligible:0,results:[]});
 }finally{await browser.close();}
});
test('the empty canvas of a slide that was out of sight does not blank the slide of the copy',async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',args:['--no-sandbox']});
 try{
  const state=require('../frozen_canvas_state');
  for(const hidden of ['visibility:hidden','opacity:0']){
   const live=await browser.newPage();await live.setContent(page_html('transparent').replace('<div>',`<div style="${hidden}">`));
   const reference=await state.capture(live);
   assert.equal(reference.records.length,0);assert.equal(reference.skipped[0].reason,'hidden');
   const replay=await browser.newPage();await replay.setContent(page_html('#00ff00'));
   await state.restore(replay,reference);assert.deepEqual(await pixel(replay),[0,255,0,255]);
  }
 }finally{await browser.close();}
});
test('a canvas observed while its slide faded out does not erase the slide of the copy',async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',args:['--no-sandbox']});
 try{
  const state=require('../frozen_canvas_state');
  const live=await browser.newPage();await live.setContent(page_html('rgba(255,0,0,.1)'));
  const reference=await state.capture(live);assert.equal(reference.records.length,1);
  const replay=await browser.newPage();await replay.setContent(page_html('#00ff00'));
  assert.deepEqual((await state.restore(replay,reference)).results.map(r=>r.status),['faded_in_original']);
  assert.deepEqual(await pixel(replay),[0,255,0,255]);
 }finally{await browser.close();}
});
