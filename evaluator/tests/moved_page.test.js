'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),http=require('node:http');
async function withPage(routes,work){
 const {chromium}=require('playwright'),server=http.createServer((request,response)=>routes(request.url,response)).listen(0,'127.0.0.1');
 await new Promise(resolve=>server.once('listening',resolve));
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',args:['--no-sandbox']});
 try{await work(await browser.newPage(),'http://127.0.0.1:'+server.address().port);}finally{await browser.close();server.closeAllConnections();server.close();}
}
const html=(response,body)=>{response.writeHead(200,{'content-type':'text/html'});response.end(body);};
test('a page that leaves for another address is prepared again there',()=>withPage(
 (url,response)=>html(response,url==='/'?'<script>setTimeout(()=>location="/new",300)</script>':'<title>new</title>'),
 async(page,origin)=>{
  const moves=require('../moved_page').follow(page),seen=[];await page.goto(origin+'/',{waitUntil:'domcontentloaded'});
  const title=await moves.settle(async()=>{await page.evaluate(()=>new Promise(resolve=>setTimeout(resolve,900)));return page.title();},async response=>seen.push(response.url()));
  assert.equal(title,'new');assert.deepEqual(seen,[origin+'/new']);
 }));
test('a page that loads again keeps the source of its last document',()=>{
 let visits=0;return withPage((url,response)=>html(response,visits++?'<title>home</title>':'<script>setTimeout(()=>location.reload(),200)</script>'),
 async(page,origin)=>{
  const moves=require('../moved_page').follow(page);let source=await(await page.goto(origin+'/',{waitUntil:'domcontentloaded'})).text();
  await moves.settle(()=>page.waitForTimeout(800),async response=>{source=await response.text();});
  assert.match(source,/home/);
 });
});
test('a failure on a page that did not move is reported',()=>withPage((url,response)=>html(response,'ok'),async(page,origin)=>{
 const moves=require('../moved_page').follow(page);await page.goto(origin+'/');
 await assert.rejects(moves.settle(async()=>{throw Error('own failure');},async()=>{}),/own failure/);
}));
