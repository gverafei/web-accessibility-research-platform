'use strict';
// A <form> inside a <table> (minhngoc.net.vn) owns controls that are not its
// descendants; serialization dropped that parser association, and two forms shared one id.
const test=require('node:test'),assert=require('node:assert/strict');
const {chromium}=require('playwright'),{materialize}=require('../cssom_snapshot'),{capture}=require('../native_control_state');
const page_html=`<!doctype html><html><body><table><tr><td>
<table><form id="q" action="/a"><tr><td><input name="day"><input type="submit" value="Go A"></td></tr></form></table>
<table><form id="q" action="/b"><tr><td><input name="day"><input type="submit" value="Go B"></td></tr></form></table>
</td></tr></table></body></html>`;
test('parser-associated form owners survive the snapshot and keep their signatures',async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',headless:true,args:['--no-sandbox']});
  try{
    const page=await browser.newPage();await page.setContent(page_html);
    assert.deepEqual(await page.evaluate(()=>[...document.forms].map(f=>[f.id,f.elements.length,f.querySelectorAll('input').length])),[['q',2,0],['q',2,0]]);
    const before=await capture(page);
    const {html,evidence}=await materialize(page,await page.content());
    assert.equal(evidence.form_owners,4);
    const replay=await browser.newPage({javaScriptEnabled:false});await replay.setContent(html);
    assert.deepEqual(await replay.evaluate(()=>[...document.querySelectorAll('input')].map(i=>i.form?.getAttribute('action'))),['/a','/a','/b','/b']);
    const after=await capture(replay);
    const key=r=>JSON.stringify([r.id,r.signature,r.state]);
    assert.deepEqual(after.records.map(key),before.records.map(key));
  }finally{await browser.close();}
});
