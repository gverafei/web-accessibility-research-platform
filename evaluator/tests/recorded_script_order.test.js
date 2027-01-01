'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const {lateScripts}=require('../recorded_script_order'),{VERSION,run}=require('../origin_snapshot');
const asset=(name,code,order)=>{const body=Buffer.from(code);
 return {url:'https://example.com/'+name,mime:'application/javascript',native_response_sequence:order,body:body.toString('base64'),sha256:crypto.createHash('sha256').update(body).digest('hex')};};
const late=(html,...list)=>[...lateScripts(html,new Map(list.map(a=>[a.url,a])),'https://example.com/')].map(u=>u.split('/').pop());
async function replay(document,assets){
 const root=fs.mkdtempSync('/results/order-'),evidence=require('../harness_evidence'),old=evidence.publicUrl;evidence.publicUrl=async u=>u;
 try{
  const file=path.join(root,'manifest.json');fs.writeFileSync(file,JSON.stringify({version:VERSION,origin:'https://example.com/',document,assets}));
  return await run(file,path.join(root,'out'),true);
 }finally{evidence.publicUrl=old;fs.rmSync(root,{recursive:true,force:true});}
}
const page=body=>`<!doctype html><html lang="en"><head><title>Order</title></head><body><main><h1>Loading</h1></main>${body}</body></html>`;
test('only scripts that arrived after all those of the document wait',()=>{
 const html='<script src="/a.js"></script><script defer src="/slider.js?x=1&amp;y=2"></script><script async src="/tag.js"></script>';
 const files=[asset('a.js','',1),asset('early.js','',2),asset('slider.js?x=1&y=2','',3),asset('tag.js','',4),asset('chat.js','',5)];
 assert.deepEqual(late(html,...files),['tag.js','chat.js']);
 assert.deepEqual(late('<!-- '+html+' --><p>No scripts</p>',...files),[]);
 assert.deepEqual(late(html+'<script type="module" src="/m.js"></script>',...files),[]);
});
test('a widget that arrived late in the original does not run before the slider of the page',async()=>{
 const heading='document.querySelector("h1").textContent';
 const result=await replay(page(`<script>const s=document.createElement('script');s.src='/widget.js';document.head.append(s)</script><script defer src="/slider.js"></script>`),
  [asset('slider.js',`const end=Date.now()+300;while(Date.now()<end);${heading}=window.widget?'Broken slider':'Slider ready'`,1),asset('widget.js',`window.widget=true;${heading}+=' and widget'`,2)]);
 assert.match(result.text,/Slider ready and widget/);
 assert.deepEqual({...result.script_order,version:undefined},{version:undefined,late_scripts:1,scripts_that_waited:1,limit_reached:false});
});
test('a late script that the reading needs is waited for once and still runs',async()=>{
 const result=await replay(page(`<script src="/own.js"></script><script>document.write('<scr'+'ipt src="/written.js"><\\/script>')</script><p>End</p>`),
  [asset('own.js','',1),asset('written.js','document.querySelector("h1").textContent="Written"',2)]);
 assert.match(result.text,/Written/);assert.equal(result.script_order.limit_reached,true);
});
