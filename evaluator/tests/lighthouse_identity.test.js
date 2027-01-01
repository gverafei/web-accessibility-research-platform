'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),http=require('node:http');
const profile=require('../desktop_profile'),{runLighthouseDirect}=require('../run_lighthouse_direct');

// Lighthouse builds its client hints for "Google Chrome on macOS" when it is given a user agent, so
// the declared browser contradicted itself and two sites refused it.
for(const [identity,language] of [['declared','en-US'],['declared-es','es-419'],['declared-pt','pt-BR'],['declared-fr','fr'],['declared-nl','nl']])
test('Lighthouse and Axe present the same browser to a site: '+identity,async()=>{
 const seen=[],told=[];
 const server=http.createServer((request,response)=>{if(request.url==='/')seen.push(request.headers);if(request.url.startsWith('/told'))told.push(request.url);response.setHeader('content-type','text/html');response.end('<!doctype html><html lang="en"><title>Page</title><script>fetch("/told?"+navigator.languages+"|"+navigator.language)</script><body><h1>Page</h1>');});
 await new Promise(done=>server.listen(0,'127.0.0.1',done));
 const url=`http://127.0.0.1:${server.address().port}/`;
 try{
  await profile.withViewport(profile.DEFAULT_VIEWPORT,async()=>{
   const browser=await require('playwright').chromium.launch({executablePath:'/usr/bin/chromium',args:['--no-sandbox',...profile.launchArgs()]});
   try{await (await (await browser.newContext(profile.contextOptions())).newPage()).goto(url,{waitUntil:'networkidle'});}finally{await browser.close();}
   const axe=seen.at(-1);await runLighthouseDirect(url);const lighthouse=seen.at(-1);
   assert.notEqual(axe,lighthouse);assert.match(axe['user-agent'],/automated academic research/);
   assert.ok(axe['accept-language'].startsWith(language),axe['accept-language']);assert.equal(told.length,2);assert.equal(told[1],told[0]);assert.match(told[0],new RegExp('[|]'+language+'$'));
   for(const name of ['accept-language','user-agent','sec-ch-ua','sec-ch-ua-mobile','sec-ch-ua-platform'])assert.equal(lighthouse[name],axe[name],name);
  },identity);
 }finally{server.close();}
});
