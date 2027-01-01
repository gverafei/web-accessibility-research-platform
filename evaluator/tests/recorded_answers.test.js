const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {chromium}=require('playwright');
const {collect,index}=require('../recorded_answers'),{VERSION,run}=require('../origin_snapshot');
const script=n=>`fetch("https://example.com/rpc",{method:"POST",body:JSON.stringify({area:${n},session:crypto.randomUUID()})}).then(r=>r.text()).then(t=>{document.querySelector("h1").textContent=t}).catch(()=>{document.querySelector("h1").textContent="empty map"})`;
const page=(n,frame)=>{const html=`<!doctype html><html lang="en"><head><title>Map</title></head><body><main><h1>Loading</h1></main><script>${script(n)}</script></body></html>`;
 return frame?`<!doctype html><html lang="en"><head><title>Map</title></head><body><main><p>Campus</p><iframe title="Map" srcdoc="${html.replace(/&/g,'&amp;').replace(/"/g,'&quot;')}"></iframe></main></body></html>`:html;};
async function recorded(){
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',args:['--no-sandbox']});
 try{
  const tab=await browser.newPage(),answers=collect(tab);
  await tab.route('**/*',route=>route.request().method()==='POST'?route.fulfill({contentType:'text/plain',body:'Campus of '+route.request().postData()}):route.fulfill({contentType:'text/html',body:page(14.25)}));
  await tab.goto('https://example.com/');await tab.waitForFunction(()=>document.querySelector('h1').textContent.startsWith('Campus'));
  return await answers.finish();
 }finally{await browser.close();}
}
async function replay(document,post_answers){
 const root=fs.mkdtempSync('/results/answers-'),evidence=require('../harness_evidence'),old=evidence.publicUrl;evidence.publicUrl=async u=>u;
 try{
  const file=path.join(root,'manifest.json');
  fs.writeFileSync(file,JSON.stringify({version:VERSION,origin:'https://example.com/',document,assets:[],post_answers}));
  return await run(file,path.join(root,'out'),true);
 }finally{evidence.publicUrl=old;fs.rmSync(root,{recursive:true,force:true});}
}
test('a widget that asks with POST receives in the replay what it received in the original',async()=>{
 const answers=await recorded();assert.equal(answers.length,1);
 const same=await replay(page(14.25),answers);assert.match(same.text,/Campus of \{"area":14\.25,/);assert.equal(same.live_network,false);
 // The position can change by a decimal between two loads.
 assert.match((await replay(page(14.26),answers)).text,/Campus of/);
 assert.match((await replay(page(14.25),[])).text,/empty map/);
});
test('also inside a frame',async()=>{
 const answers=await recorded(),frames=(await replay(page(14.25,true),answers));
 assert.equal(frames.recorded_answers.length,1);assert.equal(frames.blocked_operations.length,0);
});
test('another question is never answered, and repeated ones follow their order',()=>{
 const crypto=require('node:crypto'),sha=v=>crypto.createHash('sha256').update(v).digest('hex'),V=require('../recorded_answers').VERSION;
 const answer=(order,asked,text)=>({version:V,url:'https://example.com/rpc',order,request_sha256:sha(asked),request_shape:sha(asked.replace(/\d+/g,'0')),mime:'text/plain',headers:{},body:Buffer.from(text).toString('base64'),sha256:sha(text)});
 const known=index([answer(1,'zoom 14','first'),answer(2,'zoom 14','second'),answer(3,'zoom 10','far')]);
 const ask=(body,url='https://example.com/rpc')=>known.lookup(url,Buffer.from(body))?.body.toString();
 assert.deepEqual([ask('zoom 14'),ask('zoom 14'),ask('zoom 10')],['first','second','far']);
 assert.equal(ask('delete 14'),undefined);assert.equal(ask('zoom 14','https://example.com/other'),undefined);
 assert.throws(()=>index([{...answer(1,'a','b'),sha256:'0'.repeat(64)}]),/recorded answer/);
});

test('the permission that the browser asks before a POST to another site is the one the page had',async()=>{
 const api='https://api.example.net/list',sha=v=>require('node:crypto').createHash('sha256').update(v).digest('hex');
 const answer=headers=>[{version:require('../recorded_answers').VERSION,url:api,order:1,request_sha256:sha('{}'),request_shape:sha('{}'),mime:'text/plain',headers,body:Buffer.from('Four campuses').toString('base64'),sha256:sha('Four campuses')}];
 const html=`<!doctype html><html lang="en"><head><title>Form</title></head><body><main><h1>Loading</h1></main><script>fetch("${api}",{method:"POST",headers:{"content-type":"application/json"},body:"{}"}).then(r=>r.text()).then(t=>{document.querySelector("h1").textContent=t}).catch(()=>{document.querySelector("h1").textContent="no answer"})</script></body></html>`;
 const allowed=await replay(html,answer({'access-control-allow-origin':'https://example.com'}));
 assert.match(allowed.text,/Four campuses/);assert.equal(allowed.blocked_operations.length,0);
 assert.match((await replay(html,answer({'access-control-allow-origin':'https://other.example'}))).text,/no answer/);
 assert.match((await replay(html,answer({}))).text,/no answer/);
});
