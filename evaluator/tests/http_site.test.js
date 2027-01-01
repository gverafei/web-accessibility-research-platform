'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),http=require('node:http');
test('a homepage served only over http opens',async()=>{
 const {chromium}=require('playwright');
 const server=http.createServer((_,r)=>r.end('<title>Universidad</title>')).listen(0,'127.0.0.1');
 await new Promise(r=>server.once('listening',r));
 // Local addresses are exempt from the https upgrade, so a public name is mapped to the local server.
 const {port}=server.address(),browser=await chromium.launch({executablePath:'/usr/bin/chromium',
  args:['--no-sandbox','--host-resolver-rules=MAP www.http-only.edu:80 127.0.0.1:'+port]});
 try{const page=await browser.newPage();const response=await page.goto('http://www.http-only.edu/',{timeout:15000});
  assert.equal(response.status(),200);assert.equal(await page.title(),'Universidad');
 }finally{await browser.close();server.close();}
});
test('the browser of the replay asks for an http page as it is written',async()=>{
 const {chromium}=require('playwright'),chrome=await require('chrome-launcher').launch({chromePath:'/usr/bin/chromium',chromeFlags:['--headless','--no-sandbox']});
 const browser=await chromium.connectOverCDP('http://127.0.0.1:'+chrome.port);
 try{const page=await(await browser.newContext()).newPage(),asked=[];
  const session=await page.context().newCDPSession(page);await session.send('Fetch.enable',{patterns:[{urlPattern:'*'}]});
  session.on('Fetch.requestPaused',e=>{asked.push(e.request.url);session.send('Fetch.failRequest',{requestId:e.requestId,errorReason:'BlockedByClient'}).catch(()=>{});});
  await page.goto('http://www.http-only.edu/').catch(()=>{});
  assert.deepEqual([...new Set(asked)],['http://www.http-only.edu/']);
 }finally{await browser.close();await chrome.kill();}
});
