const test=require('node:test'),assert=require('node:assert/strict'),{chromium}=require('playwright');
const {visibleEvidence}=require('../replay_admission');
test('visible evidence records how many blocks each group places side by side',async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROMIUM_PATH||'/usr/bin/chromium',headless:true,args:['--no-sandbox']});
 try{
  const page=await browser.newPage({viewport:{width:1920,height:1080}});
  const columns=async display=>{
   await page.setContent(`<style>.cards{display:${display};grid-template-columns:repeat(4,1fr)}.cards div{height:200px}</style><main><section class="b cards a">${'<div>Card</div>'.repeat(4)}</section></main>`);
   const evidence=await visibleEvidence(page);assert.equal(evidence.layout_version,'block-columns-v1');
   return evidence.layout.filter(row=>row.group.endsWith('section.a.b.cards'));
  };
  assert.deepEqual((await columns('grid')).map(r=>[r.items,r.columns]),[[4,4]]);
  assert.deepEqual((await columns('block')).map(r=>[r.items,r.columns]),[[4,1]]);
 }finally{await browser.close();}
});
