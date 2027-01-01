'use strict';
// Letters that a script puts in blocks inside a styled paragraph (LayerSlider).
const test=require('node:test'),assert=require('node:assert/strict');
const {chromium}=require('playwright'),{materialize}=require('../cssom_snapshot'),{restore}=require('../nested_paragraphs');
test('blocks inside a paragraph return to it in the copy, and other paragraphs are untouched',async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',headless:true,args:['--no-sandbox']});
  try{
    const page=await browser.newPage();
    await page.setContent('<!doctype html><html><head><title>P</title></head><body><p id="a" style="color:rgb(255,0,0)"></p><p id="b">Plain</p><p id="c"></p><ul id="end"></ul></body></html>');
    await page.evaluate(()=>{for(const id of ['a','c']){const p=document.getElementById(id);for(const text of ['One','Two']){const block=document.createElement(id==='a'?'div':'p');block.textContent=text;p.append(block);}}});
    const shape=p=>p.evaluate(()=>[...document.body.children].map(e=>[e.id,e.textContent,e.children.length]));
    const color=p=>p.evaluate(()=>getComputedStyle(document.querySelector('#a div,#a~div')).color);
    const before=await shape(page),{html,evidence}=await materialize(page,await page.content());
    assert.equal(evidence.holding_paragraphs,2);
    const copy=await browser.newPage();await copy.setContent(html);
    assert.notDeepEqual(await shape(copy),before);
    const result=await restore(copy);
    assert.equal(result.restored,2);assert.equal(result.unmatched,0);
    assert.deepEqual(await shape(copy),before);assert.equal(await color(copy),'rgb(255, 0, 0)');
  }finally{await browser.close();}
});
