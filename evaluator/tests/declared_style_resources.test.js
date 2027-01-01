const test=require('node:test'),assert=require('node:assert/strict');
const {complete,inDocument}=require('../declared_style_resources');
const css=(url,text)=>({url,mime:'text/css; charset=utf-8',body:Buffer.from(text).toString('base64')});
test('styles and fonts named by the page or by a saved style are recovered, also from a recovered style',async()=>{
 const web={'https://example.test/print.css':['text/css','@import "deep/more.css";'],'https://example.test/deep/more.css':['text/css','@font-face{src:url(../f/x.woff2)}'],
  'https://example.test/f/x.woff2':['font/woff2','x'],'https://cdn.example/f/a.woff':['application/octet-stream','a']};
 const assets=[css('https://cdn.example/s/main.css','@font-face{src:url("../f/a.woff2") format("woff2"),url(../f/a.woff?#iefix)}.b{background:url(p.png)}'),{url:'https://cdn.example/f/a.woff2',mime:'font/woff2',body:'YQ=='}],errors=[],calls=[];
 await complete('<link rel="stylesheet" media="print" href="/print.css"><link rel="canonical" href="/other">','https://example.test/',assets,errors,async url=>{
  calls.push(url);const [type,body]=web[url.replace(/\?$/,'')];return {status:200,headers:{'content-type':type},body:Buffer.from(body)};},async()=>{},()=>{});
 assert.deepEqual(errors,[]);assert.equal(assets.length,6);assert.equal(new Set(calls).size,calls.length);
 assert.ok(!calls.some(url=>/p\.png|other|a\.woff2/.test(url)));
});
test('an error page in place of a font or a private address is not saved',async()=>{
 const assets=[],errors=[];
 await complete('<link rel=preload as=font href="https://example.test/a.woff2"><link rel="stylesheet" href="https://example.test/go.css">','https://example.test/',assets,errors,
  async url=>url.endsWith('go.css')?{status:302,headers:{location:'http://127.0.0.1/x.css'},body:Buffer.alloc(0)}:{status:200,headers:{'content-type':'text/html'},body:Buffer.from('no')},
  async url=>{if(url.includes('127.0.0.1'))throw Error('Private address');},()=>{});
 assert.equal(assets.length,0);assert.equal(errors.length,2);
});
test('the base address of the document is used',()=>assert.deepEqual(inDocument('<base href="/root/"><link rel="stylesheet" href="a.css">','https://example.test/x/'),['https://example.test/root/a.css']));
