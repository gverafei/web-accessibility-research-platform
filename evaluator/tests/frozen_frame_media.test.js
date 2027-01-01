const test=require('node:test'),assert=require('node:assert/strict');
const {chromium}=require('playwright'),jpeg=require('jpeg-js');
const state=require('../frozen_frame_media');
const FRAME='https://player.example/embed/1?controls=0';
// A canvas stream is a decoded video without a recorded resource, like a streamed player.
const playing=`<body style="margin:0;background:#000"><video muted autoplay style="width:100%;height:100%;object-fit:fill"></video><script>
const c=document.createElement('canvas');c.width=160;c.height=90;const g=c.getContext('2d');
setInterval(()=>{g.fillStyle='#ff0000';g.fillRect(0,0,160,90);},20);document.querySelector('video').srcObject=c.captureStream(30);</script></body>`;
const blocked='<body style="margin:0;background:#000"><p>Player</p></body>';
const main=(before='')=>`<html><body style="margin:0">${before}<div style="position:relative;transition:all 2s"><iframe src="${FRAME}" style="width:800px;height:450px;border:0"></iframe>
<h1 style="position:absolute;top:100px;left:100px;margin:0;background:#00ff00;width:200px;height:100px">Title</h1></div><div style="height:3000px"></div></body></html>`;
async function open(browser,body,frameBody){
 const page=await browser.newPage({viewport:{width:1280,height:720}});
 await page.route('**/*',route=>route.fulfill({contentType:'text/html',body:route.request().url().startsWith('https://player.')?frameBody:body}));
 await page.goto('https://site.example/');return page;
}
const pixel=async(page,x,y)=>{const i=jpeg.decode(await page.screenshot({type:'jpeg',quality:100}),{useTArray:true}),at=(y*i.width+x)*4;return [...i.data.subarray(at,at+3)];};
const near=(a,b)=>a.every((v,i)=>Math.abs(v-b[i])<25);
async function withBrowser(run){
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',args:['--no-sandbox','--autoplay-policy=no-user-gesture-required']});
 try{await run(browser);}finally{await browser.close();}
}
const live=async browser=>{
 const page=await open(browser,main(),playing);
 await page.frames()[1].waitForFunction(()=>{const v=document.querySelector('video');return v.readyState>=2&&v.videoWidth>0;});
 await page.evaluate(()=>scrollTo(0,40));return page;
};
test('a streamed video missing from the replay is shown as acquired, under the page own overlays',()=>withBrowser(async browser=>{
 const page=await live(browser),html=await page.content(),reference=await state.capture(page);
 assert.equal(reference.records.length,1,JSON.stringify(reference.skipped));assert.equal(reference.records[0].ordinal,0);
 // The acquired page is left as it was.
 assert.equal(await page.content(),html);
 assert.deepEqual(await page.evaluate(()=>[scrollY,document.adoptedStyleSheets.length,getComputedStyle(document.querySelector('h1')).visibility,document.getAnimations().length]),[40,0,'visible',0]);
 // The title is not part of the picture.
 const image=jpeg.decode(Buffer.from(reference.records[0].data.split(',')[1],'base64'),{useTArray:true}),at=(150*image.width+150)*4;
 assert.ok(near([...image.data.subarray(at,at+3)],[255,0,0]));
 // A repair that moves the frame keeps its picture.
 const replay=await open(browser,main('<main><p>Added</p></main>'),blocked),before=await replay.content(),inner=await replay.frames()[1].content();
 assert.ok(near(await pixel(replay,600,300),[0,0,0]));
 const result=await state.restore(replay,reference);
 assert.deepEqual(result.results.map(r=>r.status),['picture_shown'],JSON.stringify(result));
 assert.ok(near(await pixel(replay,600,300),[255,0,0]));
 assert.ok(near(await pixel(replay,280,190),[0,255,0]),'the title stays above');
 assert.equal(await replay.content(),before);assert.equal(await replay.frames()[1].content(),inner);
}));
test('a replay that plays the video, another frame or no reference is left alone',()=>withBrowser(async browser=>{
 const page=await live(browser),reference=await state.capture(page);
 assert.deepEqual((await state.restore(page,reference)).results.map(r=>r.status),['video_present']);
 const other=await open(browser,main().replace('embed/1','embed/2'),blocked);
 assert.deepEqual((await state.restore(other,reference)).results.map(r=>r.status),['unmatched_reference']);
 assert.equal((await state.restore(other,null)).eligible,0);
 assert.deepEqual((await state.capture(other)).records,[]);
}));
