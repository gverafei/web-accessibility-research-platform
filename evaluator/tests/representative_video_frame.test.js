'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const {chromium}=require('playwright'),frames=require('../representative_video_frame'),pause=require('../native_media_pause');
const origin='https://video.example/';

// Records a clip: `blank` ms of black, then a drawing with several colours.
async function clip(page,blank,total){
 return Buffer.from(await page.evaluate(async({blank,total})=>{
  const canvas=document.createElement('canvas');canvas.width=320;canvas.height=180;const x=canvas.getContext('2d');
  const stream=canvas.captureStream(20),recorder=new MediaRecorder(stream,{mimeType:'video/webm;codecs=vp8'}),chunks=[];
  recorder.ondataavailable=e=>chunks.push(e.data);const stopped=new Promise(r=>recorder.onstop=r);
  const start=performance.now();recorder.start();
  for(let t=0;t<total;t=performance.now()-start){
   x.fillStyle='black';x.fillRect(0,0,320,180);
   if(t>=blank)['red','lime','blue','white'].forEach((c,i)=>{x.fillStyle=c;x.fillRect(i*80,0,80,180);});
   await new Promise(r=>setTimeout(r,40));
  }
  recorder.stop();await stopped;stream.getTracks().forEach(t=>t.stop());
  return [...new Uint8Array(await new Blob(chunks).arrayBuffer())];
 },{blank,total}));
}

test('a paused blank first frame moves to a frame with content; other videos stay',async()=>{
 const b=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',headless:true,args:['--no-sandbox']});
 try{
  const maker=await b.newPage();
  const bodies={fade:await clip(maker,700,1800),shown:await clip(maker,0,900),black:await clip(maker,9e9,1300)};
  const p=await b.newPage({viewport:{width:800,height:600}});await pause.install(p);
  await p.route(origin+'**',r=>{
   const name=new URL(r.request().url()).pathname.slice(1).replace('.webm','');
   if(!name)return r.fulfill({contentType:'text/html',body:'<body style="margin:0">'+Object.keys(bodies).map(n=>
    '<div style="height:700px"><video id="'+n+'" muted autoplay preload="auto" style="width:640px;height:360px" src="/'+n+'.webm"></video></div>').join('')+'</body>'});
   const reply=require('../frozen_media').response({mime:'video/webm',body:bodies[name],headers:{}},r.request().headers().range);
   return r.fulfill({status:reply.status,headers:reply.headers,body:reply.body});
  });
  await p.goto(origin);
  await p.evaluate(()=>Promise.all([...document.querySelectorAll('video')].map(v=>v.play().catch(()=>{}))));
  await p.waitForFunction(()=>[...document.querySelectorAll('video')].every(v=>v.readyState>=2&&v.paused));
  // MediaRecorder writes no duration; a real file has one.
  await p.evaluate(()=>document.querySelectorAll('video').forEach(v=>Object.defineProperty(v,'duration',{value:v.id==='black'?1.2:1.7})));
  const before=await p.content(),times=await p.$$eval('video',v=>v.map(e=>e.currentTime));
  const result=await frames.choose(p);
  const after=await p.$$eval('video',v=>v.map(e=>e.currentTime));
  const by=name=>result.videos.find(v=>v.src.endsWith(name+'.webm'));
  assert.ok(by('fade'),JSON.stringify(result));
  assert.ok(by('fade').initial_uniform_share>=0.9);assert.ok(by('fade').uniform_share<0.6);assert.equal(by('fade').placed,true);
  assert.ok(after[0]>=0.7,JSON.stringify(result));
  assert.equal(by('shown'),undefined);assert.equal(after[1],times[1]);
  assert.ok(Math.abs(after[2]-times[2])<=0.01,JSON.stringify({times,after,result}));
  assert.equal(await p.content(),before);assert.equal(await p.evaluate(()=>scrollY),0);
  assert.equal(await p.$$eval('video',v=>v.every(e=>e.paused)),true);
 }finally{await b.close();}
});
