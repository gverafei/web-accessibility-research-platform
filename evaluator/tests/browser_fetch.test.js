'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),http=require('node:http');
const {chromium}=require('playwright-core');
const {get,INCOMPLETE_CHAIN}=require('../browser_fetch');
const collect=require('../native_resources').collect;
const evidence=require('../harness_evidence');

async function withServer(run){
 const seen=[],body=Buffer.alloc(300000,7);
 const server=http.createServer((request,response)=>{
  seen.push(request.url);const range=/^bytes=(\d+)-(\d+)$/.exec(request.headers.range||'');
  if(request.url==='/moved'){response.writeHead(302,{location:'/video.mp4'});return response.end();}
  if(!range){response.writeHead(200,{'content-type':'image/png'});return response.end(body);}
  const end=Math.min(Number(range[2]),body.length-1);
  response.writeHead(206,{'content-type':'video/mp4','content-range':`bytes ${range[1]}-${end}/${body.length}`});response.end(body.subarray(Number(range[1]),end+1));
 });
 await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',headless:true,args:['--no-sandbox','--disable-dev-shm-usage']});
 try{await run({context:await browser.newContext(),origin:'http://127.0.0.1:'+server.address().port,seen,body});}
 finally{await browser.close();server.close();}
}

test('the browser reads a file, a range and refuses what it cannot read whole',()=>withServer(async({context,origin,seen,body})=>{
 const whole=await get(context,origin+'/a.png');
 assert.equal(whole.status,200);assert.ok(whole.body.equals(body));assert.equal(whole.headers['content-type'],'image/png');
 const part=await get(context,origin+'/video.mp4',{headers:{Range:'bytes=0-999'}});
 assert.equal(part.status,206);assert.equal(part.body.length,1000);assert.equal(part.headers['content-range'],'bytes 0-999/300000');
 await assert.rejects(get(context,origin+'/a.png',{limit:1000}),/size limit/);
 await assert.rejects(get(context,origin+'/moved'),/redirect/);
 assert.ok(!seen.some(url=>url.includes('evidence_request')),'the helper document never reaches the site');
 assert.equal(context.pages().length,0);
}));

test('only an incomplete certificate chain sends the recovery to the browser',()=>withServer(async({context,origin,seen})=>{
 const old=evidence.publicUrl;evidence.publicUrl=async()=>{};
 try{
  for(const [reason,expected] of [['unable to verify the first certificate; if the root CA is installed locally',1],['certificate has expired',0],['connect ECONNREFUSED',0]]){
   assert.equal(INCOMPLETE_CHAIN.test(reason),Boolean(expected));seen.length=0;
   const page={on(){},off(){},url:()=>origin+'/',content:async()=>`<script>{"itemMediaSrc":"${origin}/card.png"}</script>`,
    context:()=>({newPage:()=>context.newPage(),request:{get:async()=>{throw Error('apiRequestContext.get: '+reason);}}})};
   const result=await collect(page).finish();
   assert.equal(result.assets.length,expected,reason);assert.equal(seen.length,expected,reason);
  }
 }finally{evidence.publicUrl=old;}
}));
