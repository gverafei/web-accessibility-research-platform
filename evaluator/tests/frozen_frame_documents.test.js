'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path'),crypto=require('node:crypto');
const {find}=require('../frozen_frame_documents');
const recorded=(...urls)=>new Map(urls.map(url=>[url,{url,mime:'text/html; charset=utf-8'}]));
const player='https://player.example.test/embed/abc?autoplay=1&widgetid=1&vf=';

test('a missing frame document resolves to the only recording that differs in one counter',()=>{
 assert.equal(find(player+'1',recorded(player+'6')).url,player+'6');
 assert.equal(find(player+'6',recorded(player+'6')),null,'an exact recording needs no variant');
 assert.equal(find(player+'1',recorded(player+'5',player+'6')),null,'two candidates are ambiguous');
});

test('a random identifier of the load does not hide the recorded document',()=>{
 const form=(id,load)=>`https://forms.example.test/frame.html?form=${id}&load=${load}`,A='52d2bc73-ba22-4c37-8fa2-57f4a34b7412',B='170166fc-598f-4d50-b912-5db4e6d71076';
 assert.equal(find(form('a',B),recorded(form('a',A))).url,form('a',A));
 assert.equal(find(form('b',B),recorded(form('a',A))),null,'another form');
 assert.equal(find(form('a',B),recorded(form('a',A),form('a','62d2bc73-ba22-4c37-8fa2-57f4a34b7412'))),null,'two candidates are ambiguous');
 assert.equal(find(`https://a.test/f?id=${B}`,recorded(`https://a.test/f?id=${A}`)),null,'a lone identifier may name the document');
});

test('an empty question mark does not name another document',()=>{
 assert.equal(find('https://a.test/radio/unsa',recorded('https://a.test/radio/unsa?')).url,'https://a.test/radio/unsa?');
 assert.equal(find('https://a.test/radio/unsa',recorded('https://a.test/radio/other?')),null);
 assert.equal(find('https://a.test/radio/unsa',recorded('https://a.test/radio/unsa?id=1')),null);
});

test('another document, name, type or text value is never substituted',()=>{
 const other=url=>assert.equal(find(player+'1',recorded(url)),null,url);
 other('https://player.example.test/embed/xyz?autoplay=1&widgetid=1&vf=6');
 other('https://other.example.test/embed/abc?autoplay=1&widgetid=1&vf=6');
 other('https://player.example.test/embed/abc?autoplay=1&widgetid=2&vf=6');
 other('https://player.example.test/embed/abc?autoplay=1&widgetid=1&zz=6');
 other(player+'token');
 assert.equal(find('https://a.test/p?id=1',recorded('https://a.test/p?id=2')),null,'a lone value may name the document');
 assert.equal(find(player+'1',new Map([[player+'6',{url:player+'6',mime:'text/javascript'}]])),null);
});

test('same-site and cross-site frames replay the recorded document and record its use',async()=>{
 const evidence=require('../harness_evidence'),old=evidence.publicUrl;evidence.publicUrl=async value=>value;
 const root=fs.mkdtempSync('/results/frame-counter-');
 try{
  const own='https://example.com/panel?mode=card&n=';
  const asset=(url,color)=>{const body=Buffer.from('<!doctype html><html><body style="background:'+color+'"><p>Panel</p></body></html>');
   return {url,mime:'text/html',body:body.toString('base64'),sha256:crypto.createHash('sha256').update(body).digest('hex')};};
  const file=path.join(root,'manifest.json');
  fs.writeFileSync(file,JSON.stringify({version:require('../origin_snapshot').VERSION,origin:'https://example.com/',
   document:'<!doctype html><html lang="en"><head><title>Frames</title></head><body><main><h1>Frames</h1>'+
    '<iframe title="Own" src="'+own+'1"></iframe><iframe title="Player" src="'+player.replace(/&/g,'&amp;')+'1"></iframe></main></body></html>',
   assets:[asset(own+'4','green'),asset(player+'6','blue')],
   runtime_config:{enable_lazy_load_scroll:false,page_settle_delay_ms:1,dom_stability_window_ms:50,dom_stability_timeout_ms:2000}}));
  const result=await require('../origin_snapshot').run(file,path.join(root,'out'),true);
  assert.deepEqual(result.missing_resources.filter(url=>!url.endsWith('/favicon.ico')),[]);
  assert.deepEqual([...new Set(result.frame_document_choices.map(choice=>choice.recorded_url))].sort(),[own+'4',player+'6'].sort());
  assert.equal(result.live_network,false);
 }finally{evidence.publicUrl=old;fs.rmSync(root,{recursive:true,force:true});}
});
