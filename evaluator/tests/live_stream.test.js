'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),http=require('node:http');
const live=require('../live_stream');

test('only an endless audio or video response is taken for a live broadcast',()=>{
 const response=(mimeType,headers={},status=200)=>({status,mimeType,headers});
 assert.ok(live.isLive(response('audio/mpeg',{'Transfer-Encoding':'chunked'})));
 assert.ok(!live.isLive(response('text/html')));
 assert.ok(!live.isLive(response('video/mp4',{'Content-Length':'90000000'})));
 assert.ok(!live.isLive(response('video/mp4',{},206)));
});
test('the evidence of a page keeps a player that is on the air',async()=>{
 const {chromium}=require('playwright'),evidence=require('../harness_evidence'),original=evidence.publicUrl;evidence.publicUrl=async()=>{};
 const samples=8000*60,wav=Buffer.alloc(44+samples);wav.write('RIFF');wav.writeUInt32LE(0xffffffff,4);wav.write('WAVEfmt ',8);wav.writeUInt32LE(16,16);wav.writeUInt16LE(1,20);wav.writeUInt16LE(1,22);wav.writeUInt32LE(8000,24);wav.writeUInt32LE(8000,28);wav.writeUInt16LE(1,32);wav.writeUInt16LE(8,34);wav.write('data',36);wav.writeUInt32LE(0xffffffff,40);
 let requests=0;const server=http.createServer((request,response)=>{
  if(request.url==='/'){response.writeHead(200,{'content-type':'text/html'});return response.end('<audio controls src="/radio"></audio>');}
  // The address works only once, as the signed one of unacar.mx.
  if(++requests>1){response.writeHead(401);return response.end();}
  response.writeHead(200,{'content-type':'audio/wav'});response.write(wav);
 });
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',args:['--no-sandbox']});
 try{
  const page=await browser.newPage(),origin='http://127.0.0.1:'+server.address().port,collector=require('../native_resources').collect(page);await collector.ready;
  await page.goto(origin,{waitUntil:'domcontentloaded'});await page.waitForFunction(()=>document.querySelector('audio').readyState>=2);
  const {assets}=await collector.finish();
  const radio=assets.find(a=>a.url===origin+'/radio');
  assert.ok(radio,'the broadcast is part of the evidence');assert.ok(radio.media_capture.bytes>=100000);assert.equal(radio.media_capture.complete,false);
 }finally{evidence.publicUrl=original;await browser.close();server.closeAllConnections();server.close();}
});
