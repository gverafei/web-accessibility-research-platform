'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict'),crypto=require('node:crypto'),{chromium}=require('playwright');
const {bindObservations}=require('../taxonomy_supplement'),{collect}=require('../semantic_observations');
const sha=text=>crypto.createHash('sha256').update(text).digest('hex');
test('states read after a tolerated attribute change stay bound to the audited document',async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',args:['--no-sandbox','--disable-dev-shm-usage']});
 try{const page=await browser.newPage();await page.setContent('<div class="a b"><button aria-expanded="false">Menu</button></div>');
  const before=await page.content();
  assert.equal((await bindObservations(page,before,sha(before),await collect(page))).observed_document_sha256,undefined);
  await page.evaluate(()=>{document.querySelector('div').className='b a';});
  const observed=await collect(page),bound=await bindObservations(page,before,sha(before),observed);
  assert.equal(bound.document_sha256,sha(before));assert.equal(bound.observed_document_sha256,observed.document_sha256);
  assert.deepEqual(bound.elements,observed.elements);
  await page.evaluate(()=>document.body.append(document.createElement('p')));
  await assert.rejects(async()=>bindObservations(page,before,sha(before),await collect(page)),/changed frozen document/);
 }finally{await browser.close();}
});
